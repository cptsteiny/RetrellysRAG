"""Licence scan of the installed environment (SEC-301, MST-022, ING-121, ING-122, D-045).

Reads each installed distribution's SPDX expression (`License-Expression`, else a `License`
field that is an SPDX expression, else the `License ::` classifiers) and checks it against
`supply-chain/policy.toml`. Run: `uv run python tools/supply_chain/licence_scan.py`.

Packages the lock names for another operating system (for example `pywin32`) are not
installed here and cannot be read; they are listed, and the scan on the system that
installs them covers them (CI runs on Windows, macOS and Linux).
"""

from __future__ import annotations

import argparse
import importlib.metadata
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _sc_common import (  # noqa: E402
    DEFAULT_LOCK,
    DEFAULT_POLICY,
    DEFAULT_RUNTIME_LOCK,
    load_toml,
    normalize_name,
    registry_packages,
)

__all__ = [
    "Finding",
    "Policy",
    "Verdict",
    "evaluate",
    "load_policy",
    "main",
    "normalize_name",
    "read_licence",
    "scan_environment",
]

MPL = "MPL-2.0"

# License classifiers that name one licence. "BSD License" is read as a BSD 2- or 3-clause
# licence, both of which SEC-301 allows.
CLASSIFIER_IDS: dict[str, str] = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: MIT No Attribution License (MIT-0)": "MIT-0",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: zlib/libpng License": "Zlib",
    "License :: CC0 1.0 Universal (CC0 1.0) Public Domain Dedication": "CC0-1.0",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": MPL,
}
# Classifiers that name no licence.
NEUTRAL_CLASSIFIERS = {"License :: OSI Approved", "License :: DFSG approved"}

_TOKEN = re.compile(r"\(|\)|[^\s()]+")
_ID_CHARS = re.compile(r"^[A-Za-z0-9.+-]+$")
_SHORT_SPDX = {"mit", "isc", "zlib", "0bsd"}


@dataclass(frozen=True)
class Policy:
    allow: frozenset[str]
    deny: frozenset[str]  # PEP 503 normalised names
    mpl_approved: dict[str, str]  # normalised name -> condition text


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str


@dataclass(frozen=True)
class Finding:
    name: str
    version: str
    ok: bool
    reason: str
    expression: str | None


def load_policy(path: Path | None = None) -> Policy:
    raw = load_toml(path or DEFAULT_POLICY)
    return Policy(
        allow=frozenset(raw["allow"]),
        deny=frozenset(normalize_name(n) for n in raw["deny"]),
        mpl_approved={normalize_name(n): text for n, text in raw["mpl_approved"].items()},
    )


# --- SPDX expressions ------------------------------------------------------------------------


class _ParseError(ValueError):
    pass


class _Parser:
    """`or := and (OR and)*`, `and := atom (AND atom)*`, `atom := ( or ) | ID [WITH ID]`."""

    def __init__(self, text: str) -> None:
        self.tokens = _TOKEN.findall(text)
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self) -> str:
        token = self.peek()
        if token is None:
            raise _ParseError("unexpected end of expression")
        self.pos += 1
        return token

    def parse(self) -> tuple:
        if not self.tokens:
            raise _ParseError("empty expression")
        tree = self.parse_or()
        if self.peek() is not None:
            raise _ParseError(f"unexpected {self.peek()!r}")
        return tree

    def parse_or(self) -> tuple:
        parts = [self.parse_and()]
        while (self.peek() or "").upper() == "OR":
            self.take()
            parts.append(self.parse_and())
        return parts[0] if len(parts) == 1 else ("or", parts)

    def parse_and(self) -> tuple:
        parts = [self.parse_atom()]
        while (self.peek() or "").upper() == "AND":
            self.take()
            parts.append(self.parse_atom())
        return parts[0] if len(parts) == 1 else ("and", parts)

    def parse_atom(self) -> tuple:
        token = self.take()
        if token == "(":
            tree = self.parse_or()
            if self.take() != ")":
                raise _ParseError("missing closing parenthesis")
            return tree
        if token == ")" or token.upper() in {"AND", "OR", "WITH"} or not _ID_CHARS.match(token):
            raise _ParseError(f"unexpected {token!r}")
        if (self.peek() or "").upper() == "WITH":
            self.take()
            exception = self.take()
            return ("id", token + " WITH " + exception)
        return ("id", token)


def parse_expression(text: str) -> tuple:
    return _Parser(text).parse()


def expression_ids(tree: tuple) -> list[str]:
    if tree[0] == "id":
        return [tree[1]]
    return [i for part in tree[1] for i in expression_ids(part)]


def looks_like_spdx(text: str) -> bool:
    """A `License` field counts as an expression when it parses and every identifier is
    SPDX-shaped (hyphenated, such as `GPL-3.0-only`, or one of the short SPDX names)."""
    text = text.strip()
    if not text or "\n" in text:
        return False
    try:
        tree = parse_expression(text)
    except _ParseError:
        return False
    for identifier in expression_ids(tree):
        base = identifier.split(" WITH ")[0].rstrip("+")
        if "-" not in base and base.lower() not in _SHORT_SPDX:
            return False
    return True


def read_licence(
    metadata: Mapping[str, str | None] | object, classifiers: Sequence[str]
) -> tuple[str | None, list[str]]:
    """Return `(expression, licence classifiers)` for one distribution.

    The expression comes from `License-Expression`, else from `License` when that field is an
    SPDX expression. With an expression the classifiers are not consulted and come back empty.
    """
    get = metadata.get  # type: ignore[attr-defined]
    expression = (get("License-Expression") or "").strip()
    if expression:
        return expression, []
    legacy = (get("License") or "").strip()
    if legacy and looks_like_spdx(legacy):
        return legacy, []
    return None, [c for c in classifiers if c.startswith("License ::")]


# --- verdicts --------------------------------------------------------------------------------


def _id_verdict(identifier: str, name: str, policy: Policy) -> str | None:
    """None when the identifier passes, else the reason it fails."""
    base = identifier.split(" WITH ")[0]
    stripped = base[:-1] if base.endswith("+") else base
    if "WITH" in identifier.upper().split():
        return f"{identifier} carries an exception clause and is not on the allow-list"
    allowed = {a.lower() for a in policy.allow}
    if stripped.lower() in allowed:
        return None
    if stripped.lower() == MPL.lower():
        if normalize_name(name) in policy.mpl_approved:
            return None
        return f"{MPL} is allowed only for the owner-approved packages"
    return f"{identifier} is not on the allow-list"


def _tree_verdict(tree: tuple, name: str, policy: Policy) -> list[str]:
    """The reasons a tree fails; an empty list means it passes."""
    kind = tree[0]
    if kind == "id":
        reason = _id_verdict(tree[1], name, policy)
        return [reason] if reason else []
    results = [_tree_verdict(part, name, policy) for part in tree[1]]
    if kind == "or":
        if any(not r for r in results):
            return []
        return [reason for r in results for reason in r]
    return [reason for r in results for reason in r]  # and


def evaluate(
    expression: str | None, classifiers: Sequence[str], name: str, policy: Policy
) -> Verdict:
    """Apply SEC-301 to one package."""
    if normalize_name(name) in policy.deny:
        return Verdict(False, f"denied: {name} is on the deny list")
    if expression and expression.strip():
        try:
            tree = parse_expression(expression)
        except _ParseError as error:
            return Verdict(False, f"unparsable licence expression {expression!r}: {error}")
        reasons = _tree_verdict(tree, name, policy)
        if reasons:
            return Verdict(False, "; ".join(dict.fromkeys(reasons)))
        return Verdict(True, f"expression {expression}")
    licence_classifiers = [
        c for c in classifiers if c.startswith("License ::") and c not in NEUTRAL_CLASSIFIERS
    ]
    if not licence_classifiers:
        return Verdict(False, "unknown: no licence expression and no licence classifier")
    reasons = []
    for classifier in licence_classifiers:
        identifier = CLASSIFIER_IDS.get(classifier)
        if identifier is None:
            reasons.append(f"classifier {classifier!r} is not on the allow-list")
            continue
        reason = _id_verdict(identifier, name, policy)
        if reason:
            reasons.append(reason)
    if reasons:
        return Verdict(False, "; ".join(dict.fromkeys(reasons)))
    return Verdict(True, "classifiers " + ", ".join(licence_classifiers))


def scan_environment(policy: Policy) -> list[Finding]:
    """Scan every installed distribution."""
    findings: dict[str, Finding] = {}
    nameless = 0
    for dist in importlib.metadata.distributions():
        metadata = dist.metadata
        name = metadata.get("Name")
        if not name:
            # A distribution with no name cannot be matched to the lock or the deny list.
            nameless += 1
            findings[f"<no name {nameless}>"] = Finding(
                f"<no name {nameless}>", dist.version, False, "no Name in its metadata", None
            )
            continue
        expression, classifiers = read_licence(metadata, metadata.get_all("Classifier") or [])
        verdict = evaluate(expression, classifiers, name, policy)
        key = normalize_name(name)
        if key in findings:  # the same name twice: keep the worse verdict, never hide a failure
            if findings[key].ok and not verdict.ok:
                findings[key] = Finding(name, dist.version, False, verdict.reason, expression)
            continue
        findings[key] = Finding(name, dist.version, verdict.ok, verdict.reason, expression)
    return sorted(findings.values(), key=lambda f: normalize_name(f.name))


def locked_names(lock_path: Path) -> list[str]:
    if not lock_path.exists():
        return []
    return sorted(normalize_name(p["name"]) for p in registry_packages(load_toml(lock_path)))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan installed licences against the policy.")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument(
        "--lock",
        type=Path,
        action="append",
        help="a lock whose packages are listed when not installed; repeat for several "
        "(default: the root lock and the runtime lock)",
    )
    args = parser.parse_args(argv)

    policy = load_policy(args.policy)
    findings = scan_environment(policy)
    failures = [f for f in findings if not f.ok]
    for finding in failures:
        print(f"FAIL {finding.name} {finding.version}: {finding.reason}")
    installed = {normalize_name(f.name) for f in findings}
    locked = {
        n for path in args.lock or [DEFAULT_LOCK, DEFAULT_RUNTIME_LOCK] for n in locked_names(path)
    }
    missing = sorted(n for n in locked if n not in installed)
    if missing:
        print(
            "locked but not installed on this system (scanned where they install): "
            + ", ".join(missing)
        )
    print(f"licence scan: {len(failures)} failures in {len(findings)} distributions")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
