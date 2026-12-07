"""Trace check (RDM-105): list the requirement IDs of a milestone that no test names.

An ID counts as named when a test that pytest collects and does not skip carries it: in the
test's function name as `XXX_NNN`, in its docstring (or its `Test*` class's docstring) as
`XXX-NNN`, or as a string argument of `pytest.mark.req(...)` on the test or its class. Tests
are the `test*` functions at module level and in `Test*` classes of `test_*.py` and `*_test.py`
files. A test does not count when it carries `skip` or an unconditional `xfail`, when its
module sets `pytestmark` to one of those, or when its first statement is `pytest.skip(...)`.
Helper functions, nested functions, module docstrings and comments do not count.

Run from the repository root:
`uv run python tools/trace_check.py --milestone M0 [--report-only]`.

With `--phase P<K>` (or `I1`) and `--phase-map <path>` the check lists the untested IDs of
one phase of a milestone, as the phase map's section 4 assigns them (RDM-105). A map with
problems is refused: each problem is printed and the exit status is 1, even with
`--report-only`.
"""

import argparse
import ast
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from spec_check import milestone_ids  # noqa: E402

_PREFIXES = "MST|DAT|STO|ING|TIR|QRY|ESC|COR|CFL|MOD|API|PLG|CFG|OPS|EVL|SEC|RDM"
_NAME_RX = re.compile(rf"(?<![A-Za-z0-9])({_PREFIXES})_(\d{{3}})(?!\d)")
_TEXT_RX = re.compile(rf"\b({_PREFIXES})-(\d{{3}})\b")

_FUNCTIONS = ast.FunctionDef | ast.AsyncFunctionDef


def _from_name(name: str) -> set[str]:
    return {f"{m[1]}-{m[2]}" for m in _NAME_RX.finditer(name)}


def _from_text(text: str) -> set[str]:
    return {f"{m[1]}-{m[2]}" for m in _TEXT_RX.finditer(text)}


def _mark_name(node: ast.expr) -> str | None:
    """`skip` for `pytest.mark.skip`, `pytest.mark.skip(...)` or `mark.skip`; else None."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        base = node.value
        if (isinstance(base, ast.Attribute) and base.attr == "mark") or (
            isinstance(base, ast.Name) and base.id == "mark"
        ):
            return node.attr
    return None


def _is_unconditional_xfail(node: ast.expr) -> bool:
    """`xfail` with no condition, or with the literal condition `True`."""
    if not isinstance(node, ast.Call):
        return True
    if not node.args:
        return not any(k.arg == "condition" for k in node.keywords)
    first = node.args[0]
    return isinstance(first, ast.Constant) and first.value is True


def _skips(decorators: list[ast.expr]) -> bool:
    for decorator in decorators:
        name = _mark_name(decorator)
        if name == "skip" or (name == "xfail" and _is_unconditional_xfail(decorator)):
            return True
    return False


def _req_ids(decorators: list[ast.expr]) -> set[str]:
    found: set[str] = set()
    for decorator in decorators:
        if _mark_name(decorator) == "req" and isinstance(decorator, ast.Call):
            for arg in decorator.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found |= _from_text(arg.value)
    return found


def _skips_first(function: _FUNCTIONS) -> bool:
    """True when the body starts (after a docstring) with a call of `pytest.skip(...)`."""
    body = function.body
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    if not body or not isinstance(body[0], ast.Expr) or not isinstance(body[0].value, ast.Call):
        return False
    func = body[0].value.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "skip"
        and (isinstance(func.value, ast.Name) and func.value.id == "pytest")
    )


def _module_skips(tree: ast.Module) -> bool:
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
        ):
            values = (
                node.value.elts if isinstance(node.value, ast.List | ast.Tuple) else [node.value]
            )
            if _skips(list(values)):
                return True
    return False


def _function_ids(function: _FUNCTIONS, inherited: set[str]) -> set[str]:
    ids = _from_name(function.name) | _req_ids(function.decorator_list) | inherited
    doc = ast.get_docstring(function, clean=False)
    return ids | (_from_text(doc) if doc else set())


def _tests(tree: ast.Module) -> Iterator[tuple[str, set[str], bool]]:
    """(name, requirement IDs, skipped) of each test pytest collects in a module.

    A test is a module-level `test*` function or a `test*` method of a `Test*` class. A nested
    function or a helper is not one. `skipped` is true for `skip`, an unconditional `xfail`, a
    skipping `pytestmark` and a body that starts with `pytest.skip(...)`.
    """
    module_skipped = _module_skips(tree)
    for node in tree.body:
        if isinstance(node, _FUNCTIONS) and node.name.startswith("test"):
            skip = _skips(node.decorator_list) or _skips_first(node)
            yield node.name, _function_ids(node, set()), skip or module_skipped
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            class_skip = _skips(node.decorator_list)
            doc = ast.get_docstring(node, clean=False)
            shared = _req_ids(node.decorator_list) | (_from_text(doc) if doc else set())
            for item in node.body:
                if isinstance(item, _FUNCTIONS) and item.name.startswith("test"):
                    method_skip = _skips(item.decorator_list) or _skips_first(item)
                    yield (
                        f"{node.name}::{item.name}",
                        _function_ids(item, shared),
                        class_skip or method_skip or module_skipped,
                    )


_PROBE_PREFIX = "_review_"  # reviewer probe directories, never collected by a plain run


def suite_directories(tests_dir: Path) -> set[str] | None:
    """The directories named by `SUITE_TABLE` in `tests_dir/conftest.py` (rootdir-relative,
    for example `tests/config`), read without importing it; None without such a table."""
    conftest = tests_dir / "conftest.py"
    if not conftest.is_file():
        return None
    tree = ast.parse(conftest.read_text(encoding="utf-8"), filename=str(conftest))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]  # `SUITE_TABLE: dict[...] = {...}` (U2B-F3)
        else:
            targets = []
        if any(isinstance(t, ast.Name) and t.id == "SUITE_TABLE" for t in targets):
            table = ast.literal_eval(node.value)
            return {str(key) for key in table}
    return None


def pytest_files(tests_dir: Path) -> list[Path]:
    """The files pytest collects: `test_*.py` and `*_test.py`, outside the reviewer probe
    directories `_review_*` (CH-014) and, when `conftest.py` holds the suite table, only in a
    directory the table names; a file elsewhere is a collection error (RDM-222, U2-F8)."""
    listed = suite_directories(tests_dir)
    files = []
    for path in {*tests_dir.rglob("test_*.py"), *tests_dir.rglob("*_test.py")}:
        relative = path.parent.relative_to(tests_dir.parent)
        if any(part.startswith(_PROBE_PREFIX) for part in relative.parts):
            continue
        if listed is not None and relative.as_posix() not in listed:
            continue
        files.append(path)
    return sorted(files)


def collectable_tests(path: Path) -> list[tuple[str, bool]]:
    """(name, skipped) of each test in one file; `Class::method` for a method. A name defined
    twice appears twice."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [(name, skip) for name, _ids, skip in _tests(tree)]


def _collect(tests_dir: Path) -> tuple[set[str], set[str]]:
    """(IDs named by a test that runs, IDs named by skipped tests)."""
    runs: set[str] = set()
    skipped: set[str] = set()
    for path in pytest_files(tests_dir):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for _name, ids, skip in _tests(tree):
            (skipped if skip else runs).update(ids)
    return runs, skipped - runs


def named_ids(tests_dir: Path) -> set[str]:
    """IDs named by a collectable test that is not skipped."""
    return _collect(tests_dir)[0]


def skipped_only_ids(tests_dir: Path) -> set[str]:
    """IDs that only skipped (or expected-to-fail) tests carry."""
    return _collect(tests_dir)[1]


# --- the phase map (RDM-105, RDM-203) ----------------------------------------------------------

# P1 to P7, and the interim phase I1 between P1 and P2 (D-112).
PHASES = (*(f"P{k}" for k in range(1, 8)), "I1")
_ROW_HEADER = ["Phase", "Prefix", "From", "To", "IDs"]
_TOTALS_HEADER = ["Phase", "IDs"]


@dataclass(frozen=True)
class PhaseRow:
    phase: str
    prefix: str
    first: int
    last: int
    count: int

    @property
    def label(self) -> str:
        return f"{self.phase} {self.prefix} {self.first:03}-{self.last:03}"


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _number(cell: str) -> int:
    return int(cell.replace(",", ""))


def _section_four(map_text: str) -> list[str]:
    start = re.search(r"^## 4\.", map_text, re.M)
    if start is None:
        raise ValueError("the phase map has no section 4")
    end = re.search(r"^## ", map_text[start.end() :], re.M)
    body = map_text[start.end() : start.end() + end.start()] if end else map_text[start.end() :]
    return body.splitlines()


def _table(lines: list[str], header: list[str]) -> list[list[str]]:
    """Body rows of the first table whose header cells are `header`, up to the next blank line."""
    for i, line in enumerate(lines):
        if line.startswith("|") and _cells(line) == header:
            rows = []
            for row in lines[i + 2 :]:
                if not row.strip():
                    break
                rows.append(_cells(row))
            return rows
    raise ValueError(f"the phase map has no table with the header {' | '.join(header)}")


def phase_rows(map_text: str) -> list[PhaseRow]:
    """Section 4's assignment table."""
    return [
        PhaseRow(c[0], c[1], _number(c[2]), _number(c[3]), _number(c[4]))
        for c in _table(_section_four(map_text), _ROW_HEADER)
    ]


def phase_totals(map_text: str) -> dict[str, int]:
    """Section 4's second table: P1 to P7, I1 and `Total`."""
    return {c[0]: _number(c[1]) for c in _table(_section_four(map_text), _TOTALS_HEADER)}


def row_ids(row: PhaseRow, ids: set[str]) -> set[str]:
    """IDs of `ids` with the row's prefix and a number from `first` to `last`."""
    return {
        i
        for i in ids
        if i.startswith(f"{row.prefix}-") and row.first <= int(i.split("-")[1]) <= row.last
    }


def phase_ids(map_text: str, ids: set[str], phase: str) -> set[str]:
    found: set[str] = set()
    for row in phase_rows(map_text):
        if row.phase == phase:
            found |= row_ids(row, ids)
    return found


def phase_map_problems(map_text: str, ids: set[str]) -> list[str]:
    """One line per way the map fails to give every ID of `ids` exactly one phase."""
    try:
        rows = phase_rows(map_text)
        totals = phase_totals(map_text)
    except ValueError as error:
        return [str(error)]
    problems: list[str] = []
    owners: dict[str, list[str]] = {}
    sums = dict.fromkeys(PHASES, 0)
    for row in rows:
        if row.phase not in PHASES:
            problems.append(f"{row.label}: the phase is not P1 to P7 or I1")
        else:
            sums[row.phase] += row.count
        if row.first > row.last:
            problems.append(f"{row.label}: From is above To")
            continue
        covered = row_ids(row, ids)
        if not covered:
            problems.append(f"{row.label}: covers no M1 ID")
            continue
        if row.count != len(covered):
            problems.append(f"{row.label}: count is {row.count}, the row covers {len(covered)}")
        for i in covered:
            owners.setdefault(i, []).append(row.label)
    problems += [f"{i} is in no phase" for i in sorted(ids - set(owners))]
    problems += [f"{i} is in more than one row" for i, o in sorted(owners.items()) if len(o) > 1]
    for phase in PHASES:
        if totals.get(phase) != sums[phase]:
            problems.append(f"totals {phase}: {totals.get(phase)}, the rows sum to {sums[phase]}")
    if totals.get("Total") != len(ids):
        problems.append(f"Total: {totals.get('Total')}, M1 has {len(ids)} IDs")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--milestone", required=True, choices=[f"M{i}" for i in range(8)])
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="print the list and exit 0 (CI while in progress)",
    )
    parser.add_argument("--spec-dir", type=Path, default=Path("docs/specs"))
    parser.add_argument("--tests-dir", type=Path, default=Path("tests"))
    parser.add_argument("--phase", choices=PHASES, help="list one phase's untested IDs")
    parser.add_argument("--phase-map", type=Path, help="the phase map holding the assignment")
    args = parser.parse_args(argv)
    if (args.phase is None) != (args.phase_map is None):
        parser.error("--phase and --phase-map are used together")

    ids = milestone_ids(args.spec_dir, args.milestone)
    if args.phase is not None:
        map_text = args.phase_map.read_text(encoding="utf-8")
        problems = phase_map_problems(map_text, ids)
        if problems:
            print(*problems, sep="\n")
            return 1
        ids = phase_ids(map_text, ids, args.phase)
    untested = sorted(ids - named_ids(args.tests_dir))
    if untested:
        print(*untested, sep="\n")
        only_skipped = sorted(set(untested) & skipped_only_ids(args.tests_dir))
        if only_skipped:
            print("named only by skipped tests: " + ", ".join(only_skipped))
    print(f"untested: {len(untested)}")
    return 1 if untested and not args.report_only else 0


if __name__ == "__main__":
    sys.exit(main())
