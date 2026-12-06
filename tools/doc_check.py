"""Documentation checks: open items (RDM-220) and decision references (RDM-221).

`open-items` lists every open item, one line each, as `path:line: <kind>: <text>` and
exits 0. Kinds:

- `open-point`: a numbered item or table row under a level-2 "Open points" heading of
  a file in `docs/specs/` or `docs/plans/`, unless its text is "None.".
- `deferred`: a row of the "Deferred findings" table of a kickoff
  (`docs/prompts/kickoff-*.md`) whose outcome column does not start with "Fixed",
  "Settled", "Closed" or "Done" (bold allowed).

`decisions` checks each spec `docs/specs/[0-9]*.md`: its header row "Implements
decisions" names only `D-NNN` entries of `docs/decisions/decision-log.md` ("D-a to
D-b" names every number from a to b), and every `D-NNN` its body cites is named in
that row. The header (everything before the first level-2 heading), the "Open points"
section, block quotes and code blocks are not body. It prints one line per problem
and exits 1 if there is any, else 0.

It uses only the standard library. Run from the repository root:
`uv run python tools/doc_check.py open-items|decisions [--root .]`.
"""

import argparse
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

TEXT_WIDTH = 100
CLOSED_WORDS = ("Fixed", "Settled", "Closed", "Done")

_HEADING_RX = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_OPEN_POINTS_RX = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?Open points$", re.I)
_NUMBERED_RX = re.compile(r"^\d+[.)]\s+(.*)$")
_SEPARATOR_RX = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_DECISION_RX = re.compile(r"\bD-(\d{3})\b")
_RANGE_RX = re.compile(r"\bD-(\d{3})\s+to\s+D-(\d{3})\b")
_LOG_ROW_RX = re.compile(r"^\|\s*D-(\d{3})\s*\|")
_CLOSED_RX = re.compile(r"^(?:\*\*|__)?\s*(?:" + "|".join(CLOSED_WORDS) + r")\b", re.I)


@dataclass(frozen=True)
class Item:
    path: str
    line: int
    kind: str
    text: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.kind}: {self.text[:TEXT_WIDTH]}"


@dataclass(frozen=True)
class Problem:
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _outside_fences(lines: list[str]) -> Iterator[tuple[int, str]]:
    """(1-based line number, line) for every line that is not inside a fenced code block."""
    fence: str | None = None
    for number, line in enumerate(lines, 1):
        stripped = line.lstrip()
        if fence is None and stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            continue
        if fence is not None:
            if stripped.startswith(fence):
                fence = None
            continue
        yield number, line


def _heading(line: str) -> tuple[int, str] | None:
    if m := _HEADING_RX.match(line):
        return len(m[1]), m[2]
    return None


def _sections(lines: list[str], wanted) -> Iterator[tuple[int, str]]:
    """Lines (outside code) of every section whose heading satisfies `wanted(level, title)`.

    A section runs to the next heading of the same or a higher level.
    """
    level: int | None = None
    for number, line in _outside_fences(lines):
        if heading := _heading(line):
            if level is not None and heading[0] <= level:
                level = None
            if level is None and wanted(*heading):
                level = heading[0]
            continue
        if level is not None:
            yield number, line


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table_rows(section: list[tuple[int, str]]) -> Iterator[tuple[int, str, list[str] | None]]:
    """(number, line, header cells) for each data row of the tables in `section`."""
    header: list[str] | None = None
    previous: tuple[int, str] | None = None
    for number, line in section:
        if not line.lstrip().startswith("|"):
            header, previous = None, None
        elif _SEPARATOR_RX.match(line.strip()):
            header = _cells(previous[1]) if previous else []
        elif header is not None:
            yield number, line, header
        else:
            previous = (number, line)


def _is_open_points(level: int, title: str) -> bool:
    return level == 2 and bool(_OPEN_POINTS_RX.match(title))


def open_points(path: Path, root: Path) -> list[Item]:
    """Numbered items and table rows under the file's "Open points" headings (RDM-220)."""
    section = list(_sections(_read_lines(path), _is_open_points))
    rel = _relative(path, root)
    items = [
        Item(rel, number, "open-point", line.strip())
        for number, line in section
        if (m := _NUMBERED_RX.match(line)) and m[1].strip() != "None."
    ]
    items += [
        Item(rel, number, "open-point", line.strip())
        for number, line, _ in _table_rows(section)
        if "None." not in _cells(line)
    ]
    return sorted(items, key=lambda i: i.line)


def deferred_rows(path: Path, root: Path) -> list[Item]:
    """Rows of the kickoff's "Deferred findings" table that are not closed (RDM-220)."""
    section = list(
        _sections(_read_lines(path), lambda _level, title: title.lower() == "deferred findings")
    )
    rel = _relative(path, root)
    items = []
    for number, line, header in _table_rows(section):
        cells = _cells(line)
        names = [h.strip("*_ ").lower() for h in header or []]
        column = names.index("outcome") if "outcome" in names else len(cells) - 1
        outcome = cells[column] if column < len(cells) else ""
        if not _CLOSED_RX.match(outcome):
            items.append(Item(rel, number, "deferred", line.strip()))
    return items


def open_items(root: Path) -> list[Item]:
    """Every open item under `root` (RDM-220), by path and then line."""
    items: list[Item] = []
    for folder in ("docs/plans", "docs/specs"):
        for path in sorted((root / folder).glob("*.md")):
            items += open_points(path, root)
    for path in sorted((root / "docs/prompts").glob("kickoff-*.md")):
        items += deferred_rows(path, root)
    return sorted(items, key=lambda i: (i.path, i.line))


def logged_decisions(log: Path) -> set[int]:
    return {int(m[1]) for line in _read_lines(log) if (m := _LOG_ROW_RX.match(line))}


def named_decisions(cell: str) -> set[int]:
    """Decision numbers a header cell names, with "D-a to D-b" expanded."""
    named = {int(n) for n in _DECISION_RX.findall(cell)}
    for m in _RANGE_RX.finditer(cell):
        named |= set(range(int(m[1]), int(m[2]) + 1))
    return named


def spec_problems(path: Path, root: Path, logged: set[int]) -> list[Problem]:
    """RDM-221 problems of one spec."""
    lines = _read_lines(path)
    rel = _relative(path, root)
    header_end = next(
        (n for n, line in _outside_fences(lines) if (h := _heading(line)) and h[0] == 2),
        len(lines) + 1,
    )
    header_line = next(
        (
            n
            for n, line in enumerate(lines[: header_end - 1], 1)
            if _cells(line)[0].strip("*_ ").lower() == "implements decisions"
        ),
        None,
    )
    if header_line is None:
        return [Problem(rel, 1, 'no "Implements decisions" header row')]
    named = named_decisions(" ".join(_cells(lines[header_line - 1])[1:]))
    problems = [
        Problem(rel, header_line, f"header names D-{n:03}, which is not in the decision log")
        for n in sorted(named - logged)
    ]
    excluded = {n for n, _ in _sections(lines, _is_open_points)}
    first_cite: dict[int, int] = {}
    for number, line in _outside_fences(lines):
        if number < header_end or number in excluded or line.lstrip().startswith(">"):
            continue
        for n in _DECISION_RX.findall(line):
            first_cite.setdefault(int(n), number)
    problems += [
        Problem(rel, line, f"body cites D-{n:03}, which the header does not name")
        for n, line in sorted(first_cite.items(), key=lambda kv: (kv[1], kv[0]))
        if n not in named
    ]
    return sorted(problems, key=lambda p: p.line)


def decision_problems(root: Path) -> list[Problem]:
    """Every RDM-221 problem under `root`. Raises FileNotFoundError without a log or specs."""
    log = root / "docs/decisions/decision-log.md"
    specs = sorted((root / "docs/specs").glob("[0-9]*.md"))
    if not log.is_file() or not specs:
        raise FileNotFoundError(root)
    logged = logged_decisions(log)
    return [p for path in specs for p in spec_problems(path, root, logged)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("open-items", "decisions"))
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    root: Path = args.root
    if not (root / "docs").is_dir():
        print(f"No docs/ directory under {root}; run from the repository root.", file=sys.stderr)
        return 2
    if args.command == "open-items":
        for item in open_items(root):
            print(item)
        return 0
    try:
        problems = decision_problems(root)
    except FileNotFoundError:
        print(f"No decision log or specs under {root}.", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
