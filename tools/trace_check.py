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
"""

import argparse
import ast
import re
import sys
from collections.abc import Iterator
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


def pytest_files(tests_dir: Path) -> list[Path]:
    """The files pytest collects: `test_*.py` and `*_test.py`."""
    return sorted({*tests_dir.rglob("test_*.py"), *tests_dir.rglob("*_test.py")})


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
    args = parser.parse_args(argv)

    untested = sorted(milestone_ids(args.spec_dir, args.milestone) - named_ids(args.tests_dir))
    if untested:
        print(*untested, sep="\n")
        only_skipped = sorted(set(untested) & skipped_only_ids(args.tests_dir))
        if only_skipped:
            print("named only by skipped tests: " + ", ".join(only_skipped))
    print(f"untested: {len(untested)}")
    return 1 if untested and not args.report_only else 0


if __name__ == "__main__":
    sys.exit(main())
