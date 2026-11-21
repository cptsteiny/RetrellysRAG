"""Review-register check (SEC-302).

Every direct dependency named in `pyproject.toml` (runtime, optional extras and dependency
groups) must have an entry in `supply-chain/register.toml` with every field filled in.
Run: `uv run python tools/supply_chain/register_check.py`.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _sc_common import DEFAULT_PYPROJECT, DEFAULT_REGISTER, load_toml, normalize_name  # noqa: E402

_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")

STRING_FIELDS = ("licence", "maintainer")
BOOL_FIELDS = ("release_history_checked", "runs_code_at_install")
REQUIRED_FIELDS = (*STRING_FIELDS, *BOOL_FIELDS, "size_bytes", "reviewed")


def requirement_name(requirement: str) -> str | None:
    match = _REQUIREMENT_NAME.match(requirement)
    return normalize_name(match.group(1)) if match else None


def direct_dependencies(pyproject: dict[str, Any]) -> list[str]:
    """Normalised names of the direct dependencies, in sorted order, without duplicates."""
    requirements: list[str] = list(pyproject.get("project", {}).get("dependencies", []))
    for extra in pyproject.get("project", {}).get("optional-dependencies", {}).values():
        requirements.extend(extra)
    for group in pyproject.get("dependency-groups", {}).values():
        requirements.extend(item for item in group if isinstance(item, str))
    names = {requirement_name(r) for r in requirements}
    return sorted(n for n in names if n)


def entry_problems(name: str, entry: dict[str, Any]) -> list[str]:
    problems = []
    for field in REQUIRED_FIELDS:
        if field not in entry:
            problems.append(f"{name}: missing field {field}")
    for field in STRING_FIELDS:
        value = entry.get(field)
        if field in entry and not (isinstance(value, str) and value.strip()):
            problems.append(f"{name}: field {field} must be a non-empty string")
    for field in BOOL_FIELDS:
        if field in entry and not isinstance(entry[field], bool):
            problems.append(f"{name}: field {field} must be true or false")
    size = entry.get("size_bytes")
    if "size_bytes" in entry and not (
        isinstance(size, int) and not isinstance(size, bool) and size >= 0
    ):
        problems.append(f"{name}: field size_bytes must be a whole number of bytes, zero or more")
    reviewed = entry.get("reviewed")
    if "reviewed" in entry and not (
        isinstance(reviewed, datetime.date) and not isinstance(reviewed, datetime.datetime)
    ):
        problems.append(f"{name}: field reviewed must be a date (YYYY-MM-DD)")
    return problems


def check(pyproject: dict[str, Any], register: dict[str, Any]) -> list[str]:
    entries = {normalize_name(name): entry for name, entry in register.items()}
    problems: list[str] = []
    for name in direct_dependencies(pyproject):
        if name not in entries:
            problems.append(f"missing entry: {name}")
        elif not isinstance(entries[name], dict):
            problems.append(f"{name}: entry must be a table")
        else:
            problems.extend(entry_problems(name, entries[name]))
    return problems


def unreviewed_entries(pyproject: dict[str, Any], register: dict[str, Any]) -> list[str]:
    """Direct dependencies whose entry says `release_history_checked = false`."""
    entries = {normalize_name(name): entry for name, entry in register.items()}
    return [
        name
        for name in direct_dependencies(pyproject)
        if isinstance(entries.get(name), dict)
        and entries[name].get("release_history_checked") is False
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the dependency review register.")
    parser.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    parser.add_argument("--register", type=Path, default=DEFAULT_REGISTER)
    args = parser.parse_args(argv)

    pyproject, register = load_toml(args.pyproject), load_toml(args.register)
    problems = check(pyproject, register)
    for problem in problems:
        print(problem)
    # SEC-302: a release history not yet read is allowed to pass CI but is never silent. The
    # owner reviews each entry before the M1 plan is approved (see register.toml).
    unreviewed = unreviewed_entries(pyproject, register)
    for name in unreviewed:
        print(f"unreviewed release history: {name}")
    print(
        f"register: {len(problems)} problems, {len(unreviewed)} release histories not yet reviewed"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
