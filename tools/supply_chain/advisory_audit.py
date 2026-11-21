"""Advisory audit of the locked set against the OSV database (SEC-304).

Sends the name and version of each locked registry package to `api.osv.dev` (nothing else,
no personal data) and fails on an advisory that is high or critical severity and has a fixed
version above the locked one. A high advisory with no fix, and an advisory whose severity
cannot be read, print a warning and do not fail. Run:
`uv run python tools/supply_chain/advisory_audit.py` (needs network access).
"""

from __future__ import annotations

import argparse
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
    DEFAULT_RUNTIME_LOCK,
    load_toml,
    normalize_name,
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

    @property
    def blocking(self) -> bool:
        return self.severity in BLOCKING and self.fixed is not None

    def line(self) -> str:
        head = f"{self.package}=={self.version} {self.id}"
        if self.blocking:
            return f"FAIL {head} {self.severity}: fixed in {self.fixed}; {self.summary}"
        if self.severity == "UNKNOWN":
            return f"WARN {head} severity unknown (not scored): {self.summary}"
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
            advisories.append(
                Advisory(
                    package=name,
                    version=version,
                    id=vuln_id,
                    summary=str(vuln.get("summary") or vuln.get("details") or "")[:120],
                    severity=severity,
                    score=score,
                    fixed=_fixed_version(vuln, normalize_name(name), version),
                )
            )
    return advisories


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


def main(argv: Sequence[str] | None = None, fetch: Fetch | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit the locked set against OSV.")
    parser.add_argument(
        "--lock",
        type=Path,
        action="append",
        help="a lock to audit; repeat for several (default: the root lock and the runtime lock)",
    )
    args = parser.parse_args(argv)

    packages = locked_packages(args.lock or [DEFAULT_LOCK, DEFAULT_RUNTIME_LOCK])
    try:
        advisories = audit(packages, fetch or default_fetch)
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
            "advisory audit: WARN lines (unscored, or high with no fix) need a human to read them"
        )
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
