"""Spec map check (RDM-001, RDM-002, RDM-006).

This is the script of spec 16 section 11.1, split into `check` and `main` with the
same output and exit status. It uses only the standard library.

Run from the repository root: `uv run python tools/spec_check.py [spec_dir]`.
"""

import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

ROADMAP_NAME = "16-roadmap.md"

_DEF_RX = re.compile(r"^\|\s*([A-Z]{3})-(\d{3})\s*\|")
_REF_RX = re.compile(
    r"\b(?:MST|DAT|STO|ING|TIR|QRY|ESC|COR|CFL|MOD|API|PLG|CFG|OPS|EVL|SEC|RDM)-\d{3}\b"
)
_RANGE_RX = re.compile(
    r"^\|\s*([A-Z]{3})\s*\|\s*(\d{3})\s*\|\s*(\d{3})\s*\|\s*(M[0-7]|not planned)\s*\|"
)


class MapRange(NamedTuple):
    prefix: str
    lo: int
    hi: int
    milestone: str


@dataclass
class SpecReport:
    defined: dict[str, tuple[str, int]] = field(default_factory=dict)
    duplicates: list[str] = field(default_factory=list)
    undefined: list[str] = field(default_factory=list)
    ranges: list[MapRange] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    per_milestone: dict[str, int] = field(default_factory=dict)
    placed: dict[str, str] = field(default_factory=dict)  # defined ID -> milestone

    @property
    def ok(self) -> bool:
        return not (self.duplicates or self.undefined or self.problems)


def check(spec_dir: Path) -> SpecReport:
    """Run the RDM-006 check on `spec_dir`. Raises FileNotFoundError when it has no specs."""
    specs = sorted(spec_dir.glob("[0-9]*.md"))
    if not specs:
        raise FileNotFoundError(spec_dir)
    report = SpecReport()
    lines: dict[Path, list[str]] = {}
    for f in specs:
        lines[f] = f.read_text(encoding="utf-8").splitlines()
        for line in lines[f]:
            if m := _DEF_RX.match(line):
                key = f"{m[1]}-{m[2]}"
                if key in report.defined:
                    report.duplicates.append(key)
                report.defined[key] = (m[1], int(m[2]))
    report.undefined = [
        f"{f.name}:{n} {ref}"
        for f in specs
        for n, line in enumerate(lines[f], 1)
        for ref in _REF_RX.findall(line)
        if ref not in report.defined
    ]

    roadmap = spec_dir / ROADMAP_NAME
    roadmap_lines = lines.get(roadmap)
    if roadmap_lines is None:
        roadmap_lines = roadmap.read_text(encoding="utf-8").splitlines()
    report.ranges = [
        MapRange(m[1], int(m[2]), int(m[3]), m[4])
        for line in roadmap_lines
        if (m := _RANGE_RX.match(line))
    ]
    placed: Counter[str] = Counter()
    for key, (p, n) in sorted(report.defined.items()):
        hits = [r for r in report.ranges if r.prefix == p and r.lo <= n <= r.hi]
        if len(hits) != 1:
            report.problems.append(f"{key} is in {len(hits)} ranges")
        else:
            placed[hits[0].milestone] += 1
            report.placed[key] = hits[0].milestone
    by_prefix: dict[str, list[MapRange]] = defaultdict(list)
    for r in report.ranges:
        by_prefix[r.prefix].append(r)
    for p, group in sorted(by_prefix.items()):
        s = sorted(group, key=lambda r: r.lo)
        if s[0].lo != 1:
            report.problems.append(f"{p} does not start at 001")
        if s[-1].hi != 999:
            report.problems.append(f"{p} does not end at 999")
        for i, r in enumerate(s):
            if r.lo > r.hi:
                report.problems.append(f"{p} {r.lo:03}-{r.hi:03} is reversed")
            if i and r.lo <= s[i - 1].hi:
                report.problems.append(f"{p} overlaps at {r.lo:03}")
            if i and r.lo > s[i - 1].hi + 1:
                report.problems.append(f"{p} has a gap before {r.lo:03}")
    report.per_milestone = dict(sorted(placed.items()))
    return report


def milestone_ids(spec_dir: Path, milestone: str) -> set[str]:
    """Every defined requirement ID that the map places in `milestone`."""
    report = check(spec_dir)
    return {key for key, m in report.placed.items() if m == milestone}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    spec_dir = Path(args[0]) if args else Path("docs/specs")
    try:
        r = check(spec_dir)
    except FileNotFoundError:
        raise SystemExit("Run from the repository root: docs/specs/ not found.") from None
    print(
        f"Defined: {len(r.defined)}; duplicates: {', '.join(r.duplicates)}; "
        f"undefined: {len(r.undefined)}"
    )
    if r.undefined:
        print(*r.undefined, sep="\n")
    print(f"Ranges: {len(r.ranges)}; problems: {len(r.problems)}")
    if r.problems:
        print(*r.problems, sep="\n")
    for milestone, count in r.per_milestone.items():
        print(f"{milestone}: {count}")
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
