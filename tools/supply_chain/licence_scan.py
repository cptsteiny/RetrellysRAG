"""Licence scan of the installed environment (SEC-301, MST-022, ING-121, ING-122, D-045).

Reads each installed distribution's SPDX expression (`License-Expression`, else a `License`
field that is an SPDX expression, else the `License ::` classifiers) and checks it against
`supply-chain/policy.toml`. Run: `uv run python tools/supply_chain/licence_scan.py`.

A package that declares no expression and no licence classifier passes only through a reviewed
per-package override in `[licence_override]` of the policy (D-116, SEC-301). The override names
the version it was checked at and applies only while the installed version equals it; its
expression is checked against the allow-list like any other. A real expression is never
replaced by an override.

Packages the lock names for another operating system (for example `pywin32`) are not
installed here and cannot be read; they are listed, and the scan on the system that
installs them covers them (CI runs on Windows, macOS and Linux).

A package that no CI system installs (for example one reached only through the marker
`sys_platform == 'emscripten'`) is never scanned anywhere. It fails unless the reviewed list
`[licence_unscanned]` of `supply-chain/policy.toml` names it (R4-F11 a). `_sc_markers.py`
holds the rule that decides which packages a CI system installs.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.metadata
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _sc_common import (  # noqa: E402
    DEFAULT_LOCK,
    DEFAULT_POLICY,
    DEFAULT_RUNTIME_LOCK,
    PolicyError,
    load_toml,
    normalize_name,
    policy_date,
    policy_text,
    registry_packages,
)
from _sc_markers import ci_installed  # noqa: E402

__all__ = [
    "Finding",
    "Override",
    "Policy",
    "PolicyError",
    "Unscanned",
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
class Unscanned:
    """A reviewed entry for a locked package that no CI system installs."""

    reason: str
    reviewed: datetime.date
    licence: str | None  # an SPDX expression the reviewer read, checked against the allow-list


@dataclass(frozen=True)
class Override:
    """A reviewed licence expression for a package that declares none (D-116)."""

    version: str  # the version the reviewer read; the override applies only to it
    licence: str  # an SPDX expression the reviewer read, checked against the allow-list
    reason: str
    reviewed: datetime.date


@dataclass(frozen=True)
class BundledMpl:
    """An MPL-2.0 component inside a dependency's wheel (D-119): a crate, not a Python package."""

    wheel: str  # the PEP 503 normalised name of the package whose wheels bundle it
    licence: str
    condition: str


@dataclass(frozen=True)
class Policy:
    allow: frozenset[str]
    deny: frozenset[str]  # PEP 503 normalised names
    mpl_approved: dict[str, str]  # normalised name -> condition text
    mpl_bundled: dict[str, BundledMpl] = field(default_factory=dict)  # crate name -> entry
    unscanned: dict[str, Unscanned] = field(default_factory=dict)  # normalised name -> entry
    overrides: dict[str, Override] = field(default_factory=dict)  # normalised name -> entry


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


def _load_unscanned(raw: object) -> dict[str, Unscanned]:
    if not isinstance(raw, dict):
        raise PolicyError("licence_unscanned must be a table keyed by package name")
    entries = {}
    for name, entry in raw.items():
        where = f"licence_unscanned.{name}"
        licence = entry.get("licence") if isinstance(entry, dict) else None
        if licence is not None:
            licence = policy_text(entry, where, "licence")
        entries[normalize_name(name)] = Unscanned(
            reason=policy_text(entry, where, "reason"),
            reviewed=policy_date(entry.get("reviewed"), where, "reviewed"),
            licence=licence,
        )
    return entries


def _load_overrides(raw: object) -> dict[str, Override]:
    if not isinstance(raw, dict):
        raise PolicyError("licence_override must be a table keyed by package name")
    entries = {}
    for name, entry in raw.items():
        where = f"licence_override.{name}"
        reviewed = entry.get("reviewed") if isinstance(entry, dict) else None
        entries[normalize_name(name)] = Override(
            version=policy_text(entry, where, "version"),
            licence=policy_text(entry, where, "licence"),
            reason=policy_text(entry, where, "reason"),
            reviewed=policy_date(reviewed, where, "reviewed"),
        )
    return entries


def _load_mpl_bundled(raw: object) -> dict[str, BundledMpl]:
    if not isinstance(raw, dict):
        raise PolicyError("mpl_bundled must be a table keyed by component name")
    entries = {}
    for name, entry in raw.items():
        where = f"mpl_bundled.{name}"
        entries[normalize_name(name)] = BundledMpl(
            wheel=normalize_name(policy_text(entry, where, "wheel")),
            licence=policy_text(entry, where, "licence"),
            condition=policy_text(entry, where, "condition"),
        )
    return entries


def load_policy(path: Path | None = None) -> Policy:
    """Read the policy; raises `PolicyError` for an incomplete `[licence_unscanned]`,
    `[licence_override]` or `[mpl_bundled]` entry."""
    raw = load_toml(path or DEFAULT_POLICY)
    return Policy(
        allow=frozenset(raw["allow"]),
        deny=frozenset(normalize_name(n) for n in raw["deny"]),
        mpl_approved={normalize_name(n): text for n, text in raw["mpl_approved"].items()},
        mpl_bundled=_load_mpl_bundled(raw.get("mpl_bundled", {})),
        unscanned=_load_unscanned(raw.get("licence_unscanned", {})),
        overrides=_load_overrides(raw.get("licence_override", {})),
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


# --- a free-text License that contradicts the classifiers (R4-F11 c) -------------------------

# Licence families a text can name, found by pattern. A family named in the `License` text
# that no classifier names is a contradiction.
_FAMILIES: dict[str, re.Pattern[str]] = {
    "agpl": re.compile(r"\bAGPL|Affero", re.I),
    "lgpl": re.compile(r"\bLGPL|Lesser General Public", re.I),
    "gpl": re.compile(r"(?<![AL])\bGPL|(?<!Lesser )(?<!Affero )General Public License", re.I),
    "mpl": re.compile(r"\bMPL\b|Mozilla Public", re.I),
    "apache": re.compile(r"\bApache", re.I),
    "mit": re.compile(r"\bMIT\b"),
    "bsd": re.compile(r"\bBSD\b", re.I),
    "isc": re.compile(r"\bISC\b"),
    "psf": re.compile(r"Python Software Foundation|\bPSF\b", re.I),
    "zlib": re.compile(r"\bzlib\b", re.I),
    "cc0": re.compile(r"\bCC0\b"),
    "proprietary": re.compile(r"proprietary|non-?commercial|commercial use", re.I),
    "source-available": re.compile(r"\bSSPL\b|\bBUSL\b|Business Source|Commons Clause", re.I),
    "epl": re.compile(r"\bEPL\b|Eclipse Public", re.I),
    "eupl": re.compile(r"\bEUPL\b|European Union Public", re.I),
    "cddl": re.compile(r"\bCDDL\b|Common Development and Distribution", re.I),
    "elastic": re.compile(r"Elastic License|\bELv?2\b", re.I),
    "creative-commons": re.compile(r"Creative Commons|\bCC[- ]BY", re.I),
    "artistic": re.compile(r"\bArtistic\b", re.I),
}


def licence_families(text: str) -> set[str]:
    """The licence families a piece of text names (see `_FAMILIES`)."""
    return {family for family, pattern in _FAMILIES.items() if pattern.search(text)}


def text_contradiction(licence_text: str | None, classifiers: Sequence[str]) -> str | None:
    """A reason when a free-text `License` names a licence that no classifier names.

    `GPL` against an MIT classifier is a contradiction; `MIT License` against it is not, and
    text that names no known licence says nothing.
    """
    text = (licence_text or "").strip()
    if not text:
        return None
    named = licence_families(text)
    classified: set[str] = set()
    for classifier in classifiers:
        if classifier.startswith("License ::") and classifier not in NEUTRAL_CLASSIFIERS:
            classified |= licence_families(classifier)
    other = sorted(named - classified)
    if not classified or not other:  # with no classifier the caller reports that instead
        return None
    shown = " ".join(text.split())
    shown = shown if len(shown) <= 60 else shown[:57] + "..."
    return (
        f"unknown: the License field {shown!r} names {', '.join(other)}, which no licence "
        "classifier names"
    )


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
    expression: str | None,
    classifiers: Sequence[str],
    name: str,
    policy: Policy,
    licence_text: str | None = None,
    version: str | None = None,
) -> Verdict:
    """Apply SEC-301 to one package.

    `licence_text` is the free-text `License` field. It is consulted only when there is no
    expression: text that names a licence the classifiers do not is `unknown` and fails.
    `version` is the installed version: with no expression, a reviewed override of the policy
    stands in for the missing expression while the version equals the one it names (D-116).
    """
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
    override = policy.overrides.get(normalize_name(name))
    if override is not None:
        return _override_verdict(override, name, version, policy)
    contradiction = text_contradiction(licence_text, classifiers)
    if contradiction:
        return Verdict(False, contradiction)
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


def _override_verdict(
    override: Override, name: str, version: str | None, policy: Policy
) -> Verdict:
    if version != override.version:
        return Verdict(
            False,
            "unknown: no licence expression, and the reviewed override of the policy names "
            f"version {override.version}, not {version or 'an unread version'}; review it again",
        )
    try:
        tree = parse_expression(override.licence)
    except _ParseError as error:
        return Verdict(False, f"unparsable override expression {override.licence!r}: {error}")
    reasons = _tree_verdict(tree, name, policy)
    if reasons:
        return Verdict(False, "override " + "; ".join(dict.fromkeys(reasons)))
    return Verdict(
        True, f"reviewed override {override.licence} (checked at version {override.version})"
    )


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
        verdict = evaluate(
            expression,
            classifiers,
            name,
            policy,
            licence_text=metadata.get("License"),
            version=dist.version,
        )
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


def installed_by_no_ci_system(lock_paths: Sequence[Path]) -> tuple[list[str], list[str]]:
    """`(names, unreadable markers)`: locked registry packages that no CI system installs.

    A package counts as installed when the FIRST lock (the project CI syncs) reaches it on any CI
    system (`_sc_markers`). Other locks, such as the plugin's runtime lock, which no CI test job
    installs, add the packages they name but reach nothing (review strict-F1).
    """
    reached: set[str] = set()
    unreadable: list[str] = []
    locked: set[str] = set()
    for index, path in enumerate(lock_paths):
        if not path.exists():
            continue
        lock = load_toml(path)
        if index == 0:
            names, bad = ci_installed(lock)
            reached |= names
            unreadable += [m for m in bad if m not in unreadable]
        locked |= {normalize_name(p["name"]) for p in registry_packages(lock)}
    return sorted(locked - reached), unreadable


def check_unscanned(
    names: Sequence[str], locked: Sequence[str], policy: Policy
) -> tuple[list[str], list[str]]:
    """`(failures, notes)` for the packages no CI system installs.

    A name needs a `[licence_unscanned]` entry; an entry that records a licence is checked
    against the allow-list. An entry for a package that is no longer in that state is a note.
    """
    failures, notes = [], []
    for name in names:
        entry = policy.unscanned.get(name)
        if entry is None:
            failures.append(
                f"FAIL {name}: locked, but installed by no CI system, so nothing scans its "
                "licence; read it and add a reviewed [licence_unscanned] entry to "
                "supply-chain/policy.toml"
            )
            continue
        verdict = (
            evaluate(entry.licence, [], name, policy)
            if entry.licence
            else Verdict(True, "licence not read offline; the reviewed entry stands in")
        )
        if not verdict.ok:
            failures.append(
                f"FAIL {name}: reviewed {entry.reviewed} as {entry.licence}: {verdict.reason}"
            )
            continue
        notes.append(
            f"installed by no CI system, reviewed {entry.reviewed}: {name} ({entry.reason}; "
            f"{verdict.reason})"
        )
    for name in sorted(set(policy.unscanned) - set(names)):
        where = "no longer in the lock" if name not in locked else "now installed by a CI system"
        notes.append(f"stale [licence_unscanned] entry {name}: {where}; remove it")
    return failures, notes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan installed licences against the policy.")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument(
        "--lock",
        type=Path,
        action="append",
        help="a lock whose packages are checked against this system and the CI systems; "
        "repeat for several (default: the root lock and the runtime lock)",
    )
    args = parser.parse_args(argv)

    try:
        policy = load_policy(args.policy)
    except PolicyError as error:
        print(f"licence scan: policy.toml: {error}")
        return 2
    findings = scan_environment(policy)
    failures = [f for f in findings if not f.ok]
    for finding in failures:
        print(f"FAIL {finding.name} {finding.version}: {finding.reason}")
    installed = {normalize_name(f.name) for f in findings}
    lock_paths = args.lock or [DEFAULT_LOCK, DEFAULT_RUNTIME_LOCK]
    locked = {n for path in lock_paths for n in locked_names(path)}
    missing = sorted(n for n in locked if n not in installed)
    unscanned, unreadable = installed_by_no_ci_system(lock_paths)
    reached_elsewhere = [n for n in missing if n not in unscanned]
    if reached_elsewhere:
        print(
            "locked but not installed on this system (scanned where they install): "
            + ", ".join(reached_elsewhere)
        )
    for marker in unreadable:
        print(
            f"note: marker {marker!r} could not be read; the packages behind it count as unscanned"
        )
    problems, notes = check_unscanned(unscanned, sorted(locked), policy)
    for line in problems:
        print(line)
    for note in notes:
        print(note)
    print(
        f"licence scan: {len(failures) + len(problems)} failures in {len(findings)} distributions"
        f" and {len(unscanned)} packages no CI system installs"
    )
    return 1 if failures or problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
