"""Advisory audit of the locked set against the OSV database (SEC-304).

Sends the name and version of each locked registry package to `api.osv.dev` (nothing else,
no personal data) and fails on an advisory that has a fixed version above the locked one and
is either high or critical severity, or unscored (no severity word and no CVSS v3 score; CVSS v4
is not scored). An unscored advisory passes only when a reviewed, unexpired entry of
`[advisory_ignore]` in `supply-chain/policy.toml` names it (R4-F10 a). A high advisory with no
fix, and an advisory whose fix is recorded only as a `versions` list or a `GIT` range (fix
status unknown), print a warning for a human and do not fail. Run:
`uv run python tools/supply_chain/advisory_audit.py` (needs network access).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import math
import re
import sys
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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

OSV_BASE = "https://api.osv.dev"
QUERY_BATCH_URL = f"{OSV_BASE}/v1/querybatch"
VULN_URL = f"{OSV_BASE}/v1/vulns/"
BATCH_SIZE = 500
BLOCKING = {"HIGH", "CRITICAL"}

Fetch = Callable[[str, dict], dict]


def default_fetch(url: str, payload: dict) -> dict:
    """POST `payload` as JSON when it is not empty, else GET `url`; return the JSON body."""
    headers = {"User-Agent": "supply-chain-advisory-audit", "Accept": "application/json"}
    data = None
    if payload:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 (fixed https host)
        return json.loads(response.read().decode("utf-8"))


# --- versions and scores ---------------------------------------------------------------------


def _release(version: str) -> tuple[int, ...]:
    match = re.match(r"^\s*v?(?:\d+!)?(\d+(?:\.\d+)*)", version)
    if not match:
        raise ValueError(version)
    parts = [int(p) for p in match.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def version_above(candidate: str, locked: str) -> bool:
    """Whether `candidate` is a higher release than `locked` (pre-release suffixes ignored)."""
    try:
        return _release(candidate) > _release(locked)
    except ValueError:
        return True  # an unreadable version is not ruled out


_CVSS3_WEIGHTS = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}


def _roundup(value: float) -> float:
    scaled = round(value * 100000)
    if scaled % 10000 == 0:
        return scaled / 100000.0
    return (math.floor(scaled / 10000) + 1) / 10.0


def cvss3_score(vector: str) -> float | None:
    """The CVSS v3.0 or v3.1 base score of a vector string; None for anything else."""
    if not re.match(r"^CVSS:3\.[01]/", vector):
        return None
    try:
        metrics = dict(part.split(":", 1) for part in vector.split("/")[1:])
        changed = {"U": False, "C": True}[metrics["S"]]
        privileges = {"N": 0.85, "L": 0.68 if changed else 0.62, "H": 0.5 if changed else 0.27}
        weights = {k: _CVSS3_WEIGHTS[k][metrics[k]] for k in _CVSS3_WEIGHTS}
        privilege = privileges[metrics["PR"]]
    except (KeyError, ValueError):
        return None
    iss = 1 - (1 - weights["C"]) * (1 - weights["I"]) * (1 - weights["A"])
    if changed:
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
    else:
        impact = 6.42 * iss
    exploitability = 8.22 * weights["AV"] * weights["AC"] * privilege * weights["UI"]
    if impact <= 0:
        return 0.0
    if changed:
        return _roundup(min(1.08 * (impact + exploitability), 10))
    return _roundup(min(impact + exploitability, 10))


def severity_of_score(score: float) -> str:
    if score >= 9.0:
        return "CRITICAL"
    if score >= 7.0:
        return "HIGH"
    if score >= 4.0:
        return "MODERATE"
    return "LOW"


# --- advisories ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Advisory:
    package: str
    version: str
    id: str
    summary: str
    severity: str  # CRITICAL, HIGH, MODERATE, LOW or UNKNOWN
    score: float | None
    fixed: str | None  # the lowest fixed version above the locked one
    fix_unknown: bool = False  # the fix is recorded only as a `versions` list or a GIT range
    ignored: str | None = None  # the reason of the reviewed ignore entry that covers it

    @property
    def unscored(self) -> bool:
        return self.severity == "UNKNOWN"

    @property
    def blocking(self) -> bool:
        if self.fixed is None:
            return False
        if self.unscored:
            return self.ignored is None  # R4-F10 a: an unscored advisory with a fix fails
        return self.severity in BLOCKING

    def line(self) -> str:
        head = f"{self.package}=={self.version} {self.id}"
        if self.blocking and self.unscored:
            return (
                f"FAIL {head} unscored (no severity word, no CVSS v3 score): fixed in "
                f"{self.fixed}; {self.summary}; upgrade, or add a reviewed [advisory_ignore] entry"
            )
        if self.blocking:
            return f"FAIL {head} {self.severity}: fixed in {self.fixed}; {self.summary}"
        if self.ignored is not None:
            return (
                f"IGNORED {head} unscored: fixed in {self.fixed}; reviewed ignore: "
                f"{self.ignored}; {self.summary}"
            )
        if self.fix_unknown and (self.unscored or self.severity in BLOCKING):
            return (
                f"WARN {head} {self.severity}: fix status unknown (fix recorded only as a "
                f"versions list or a GIT range); {self.summary}"
            )
        if self.unscored:
            return f"WARN {head} severity unknown (not scored), no fix available: {self.summary}"
        if self.severity in BLOCKING:
            return f"WARN {head} {self.severity}: no fix available; {self.summary}"
        return f"INFO {head} {self.severity}: {self.summary}"


_RANK = {"LOW": 0, "MODERATE": 1, "HIGH": 2, "CRITICAL": 3}


def _severity(vuln: dict[str, Any]) -> tuple[str, float | None]:
    label = str((vuln.get("database_specific") or {}).get("severity", "")).upper()
    if label == "MEDIUM":
        label = "MODERATE"
    score = None
    for entry in vuln.get("severity") or []:
        if str(entry.get("type", "")).startswith("CVSS_V3"):
            score = cvss3_score(str(entry.get("score", "")))
            if score is not None:
                break
    scored = severity_of_score(score) if score is not None else None
    labelled = label if label in _RANK else None
    best = max((x for x in (labelled, scored) if x), key=_RANK.__getitem__, default=None)
    return (best, score) if best else ("UNKNOWN", None)


def _fixed_version(vuln: dict[str, Any], package: str, locked: str) -> str | None:
    candidates: list[str] = []
    for affected in vuln.get("affected") or []:
        info = affected.get("package") or {}
        if info.get("ecosystem") != "PyPI" or normalize_name(info.get("name", "")) != package:
            continue
        for range_ in affected.get("ranges") or []:
            if range_.get("type") not in {"ECOSYSTEM", "SEMVER"}:
                continue
            for event in range_.get("events") or []:
                fixed = event.get("fixed")
                if fixed and version_above(fixed, locked):
                    candidates.append(fixed)
    if not candidates:
        return None
    try:
        return min(candidates, key=_release)
    except ValueError:
        return candidates[0]


def _fix_unknown(vuln: dict[str, Any], package: str) -> bool:
    """Whether the package's affected entries record a fix only as a `versions` list or a
    `GIT` range, so no fixed release can be read from them (R4-F10 c)."""
    seen_other = False
    for affected in vuln.get("affected") or []:
        info = affected.get("package") or {}
        if info.get("ecosystem") != "PyPI" or normalize_name(info.get("name", "")) != package:
            continue
        ranges = affected.get("ranges") or []
        if any(r.get("type") in {"ECOSYSTEM", "SEMVER"} for r in ranges):
            return False
        if affected.get("versions") or any(r.get("type") == "GIT" for r in ranges):
            seen_other = True
    return seen_other


def _query_ids(packages: Sequence[tuple[str, str]], fetch: Fetch) -> list[list[str]]:
    """For each package, the ids of the vulnerabilities OSV reports, following pages."""
    found: list[list[str]] = [[] for _ in packages]
    pending = [
        (i, {"package": {"name": name, "ecosystem": "PyPI"}, "version": version})
        for i, (name, version) in enumerate(packages)
    ]
    while pending:
        next_round = []
        for start in range(0, len(pending), BATCH_SIZE):
            chunk = pending[start : start + BATCH_SIZE]
            reply = fetch(QUERY_BATCH_URL, {"queries": [query for _, query in chunk]})
            results = reply.get("results") if isinstance(reply, dict) else None
            if not isinstance(results, list) or len(results) != len(chunk):
                raise ValueError(
                    f"the advisory database sent {len(chunk)} queries' worth of results "
                    f"as {str(reply)[:80]!r}: expected a 'results' list of {len(chunk)}"
                )
            for (index, query), result in zip(chunk, results, strict=True):
                found[index].extend(v["id"] for v in result.get("vulns") or [])
                token = result.get("next_page_token")
                if token:
                    next_round.append((index, {**query, "page_token": token}))
        pending = next_round
    return found


def audit(packages: Sequence[tuple[str, str]], fetch: Fetch) -> list[Advisory]:
    """Query OSV for each `(name, version)` and return every advisory found.

    `fetch(url, payload)` returns the decoded JSON body: a POST of `payload` when it is not
    empty, else a GET of `url`.
    """
    ids_per_package = _query_ids(packages, fetch)
    details: dict[str, dict[str, Any]] = {}
    advisories = []
    for (name, version), ids in zip(packages, ids_per_package, strict=True):
        for vuln_id in dict.fromkeys(ids):
            if vuln_id not in details:
                details[vuln_id] = fetch(VULN_URL + vuln_id, {})
            vuln = details[vuln_id]
            severity, score = _severity(vuln)
            fixed = _fixed_version(vuln, normalize_name(name), version)
            advisories.append(
                Advisory(
                    package=name,
                    version=version,
                    id=vuln_id,
                    summary=str(vuln.get("summary") or vuln.get("details") or "")[:120],
                    severity=severity,
                    score=score,
                    fixed=fixed,
                    fix_unknown=fixed is None and _fix_unknown(vuln, normalize_name(name)),
                )
            )
    return advisories


@dataclass(frozen=True)
class Ignore:
    """A reviewed entry of `[advisory_ignore]`: it covers one unscored advisory of one package."""

    package: str  # PEP 503 normalised
    reason: str
    reviewed: datetime.date
    expires: datetime.date  # the last day the entry applies

    def active(self, today: datetime.date) -> bool:
        return today <= self.expires


# The longest an [advisory_ignore] entry may stand before it is reviewed again [CAL].
IGNORE_MAX_DAYS = 365


def load_ignores(path: Path | None = None) -> dict[str, Ignore]:
    """The `[advisory_ignore]` table of the policy, keyed by advisory id.

    Raises `PolicyError` when an entry lacks `package`, `reason`, `reviewed` or `expires`.
    """
    raw = load_toml(path or DEFAULT_POLICY).get("advisory_ignore", {})
    if not isinstance(raw, dict):
        raise PolicyError("advisory_ignore must be a table keyed by advisory id")
    ignores = {}
    for vuln_id, entry in raw.items():
        where = f"advisory_ignore.{vuln_id}"
        reviewed = policy_date(entry.get("reviewed"), where, "reviewed")
        expires = policy_date(entry.get("expires"), where, "expires")
        # An entry is reviewed already and expires after its review, within the review's
        # lifetime (review strict-F3).
        if reviewed > datetime.date.today():
            raise PolicyError(f"{where}: reviewed is in the future")
        if not reviewed < expires <= reviewed + datetime.timedelta(days=IGNORE_MAX_DAYS):
            raise PolicyError(
                f"{where}: expires must fall after reviewed and within {IGNORE_MAX_DAYS} days of it"
            )
        ignores[vuln_id] = Ignore(
            package=normalize_name(policy_text(entry, where, "package")),
            reason=policy_text(entry, where, "reason"),
            reviewed=reviewed,
            expires=expires,
        )
    return ignores


def apply_ignores(
    advisories: Sequence[Advisory], ignores: dict[str, Ignore], today: datetime.date
) -> list[Advisory]:
    """Mark each unscored advisory that an unexpired entry names, for its own package.

    Only an unscored advisory can be ignored; a high or critical one with a fix always fails.
    """
    marked = []
    for advisory in advisories:
        entry = ignores.get(advisory.id)
        if (
            entry is not None
            and advisory.unscored
            and entry.package == normalize_name(advisory.package)
            and entry.active(today)
        ):
            advisory = dataclasses.replace(advisory, ignored=entry.reason)
        marked.append(advisory)
    return marked


def locked_packages(lock_paths: Sequence[Path] | Path) -> list[tuple[str, str]]:
    """`(name, version)` of every registry package of the locks, each pair once.

    The first-party wheel of the runtime lock is not a PyPI release and is not queried.
    """
    if isinstance(lock_paths, Path):
        lock_paths = [lock_paths]
    found = {
        (p["name"], p["version"]) for path in lock_paths for p in registry_packages(load_toml(path))
    }
    return sorted(found)


def main(
    argv: Sequence[str] | None = None,
    fetch: Fetch | None = None,
    today: datetime.date | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Audit the locked set against OSV.")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument(
        "--lock",
        type=Path,
        action="append",
        help="a lock to audit; repeat for several (default: the root lock and the runtime lock)",
    )
    args = parser.parse_args(argv)

    today = today or datetime.datetime.now(datetime.UTC).date()
    try:
        ignores = load_ignores(args.policy)
    except PolicyError as error:
        print(f"advisory audit: policy.toml: {error}")
        return 2
    for vuln_id, entry in sorted(ignores.items()):
        if not entry.active(today):
            print(
                f"note: [advisory_ignore] entry {vuln_id} ({entry.package}) expired on "
                f"{entry.expires} and no longer applies"
            )
    packages = locked_packages(args.lock or [DEFAULT_LOCK, DEFAULT_RUNTIME_LOCK])
    try:
        advisories = apply_ignores(audit(packages, fetch or default_fetch), ignores, today)
    except OSError as error:  # URLError, timeouts
        print(f"advisory audit: could not reach the advisory database: {error}")
        return 2
    except ValueError as error:  # a reply of the wrong shape must not read as "no advisories"
        print(f"advisory audit: unexpected reply from the advisory database: {error}")
        return 2
    for advisory in advisories:
        print(advisory.line())
    blocking = sum(a.blocking for a in advisories)
    print(
        f"advisory audit: queried {len(packages)} packages, "
        f"{len(advisories)} advisories, {blocking} blocking"
    )
    if any(a.line().startswith("WARN") for a in advisories):
        print(
            "advisory audit: WARN lines (high with no fix, fix status unknown, or unscored "
            "with no fix) need a human to read them"
        )
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
