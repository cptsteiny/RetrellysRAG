"""Check a test run's JUnit files against the time budget (spec 16 RDM-224).

    uv run python tools/test_budget.py <junit-xml> [<junit-xml> ...] [--total-limit <s>]

Give the parallel run's file first and the serial pass's after it. The tool prints each
suite's total call-phase time and its ten slowest tests, read from the `suite` and `markers`
properties `tests/conftest.py` writes. It exits 1 when a test without the `slow` marker takes
more than `BUDGET_S` in its call phase (`junit_duration_report = "call"`), naming each, or
when the first file's wall time exceeds `--total-limit`; without the option it makes no
wall-time check. It exits 2 when a file is missing or unreadable, and 0 otherwise.
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

BUDGET_S = 2.0  # [CAL] RDM-224 (2)
SLOWEST = 10


@dataclass(frozen=True)
class Case:
    test_id: str
    seconds: float
    suite: str
    markers: frozenset[str]


class Unreadable(Exception):
    pass


def read(path: Path) -> tuple[float, list[Case]]:
    """The wall time and the test cases of one JUnit file."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise Unreadable(f"{path}: {exc}") from exc
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if root.tag not in ("testsuite", "testsuites"):
        raise Unreadable(f"{path}: not a JUnit file (root element <{root.tag}>)")
    try:
        wall = sum(float(s.get("time", "0")) for s in suites)
        cases = []
        for case in root.iter("testcase"):
            props = {p.get("name"): p.get("value") or "" for p in case.iter("property")}
            classname, name = case.get("classname", ""), case.get("name", "")
            cases.append(
                Case(
                    f"{classname}::{name}" if classname else name,
                    float(case.get("time", "0")),
                    props.get("suite") or "(no suite)",
                    frozenset(m for m in (props.get("markers") or "").split(",") if m),
                )
            )
    except ValueError as exc:
        raise Unreadable(f"{path}: {exc}") from exc
    return wall, cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="+", type=Path, help="JUnit XML files, parallel first")
    parser.add_argument(
        "--total-limit", type=float, help="the most seconds the first file's run may take"
    )
    args = parser.parse_args(argv)

    try:
        read_files = [read(path) for path in args.files]
    except Unreadable as exc:
        print(f"UNREADABLE {exc}")
        return 2

    by_suite: dict[str, list[Case]] = defaultdict(list)
    for _, cases in read_files:
        for case in cases:
            by_suite[case.suite].append(case)

    for suite in sorted(by_suite):
        cases = by_suite[suite]
        total = sum(c.seconds for c in cases)
        print(f"SUITE {suite} {total:.1f} s {len(cases)} tests")
    for suite in sorted(by_suite):
        slowest = sorted(by_suite[suite], key=lambda c: (-c.seconds, c.test_id))[:SLOWEST]
        for case in slowest:
            print(f"SLOW {suite} {case.seconds:.2f} s {case.test_id}")

    failed = False
    over = [
        case
        for _, cases in read_files
        for case in cases
        if case.seconds > BUDGET_S and "slow" not in case.markers
    ]
    for case in sorted(over, key=lambda c: (-c.seconds, c.test_id)):
        print(f"OVER BUDGET {case.seconds:.2f} s {case.test_id} ({case.suite})")
        failed = True
    print(f"{len(over)} unmarked tests over the {BUDGET_S} s budget")

    wall = read_files[0][0]
    if args.total_limit is None:
        print(f"WALL TIME {wall:.1f} s (no limit given)")
    elif wall > args.total_limit:
        print(f"WALL TIME {wall:.1f} s over the limit of {args.total_limit:.1f} s")
        failed = True
    else:
        print(f"WALL TIME {wall:.1f} s within the limit of {args.total_limit:.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
