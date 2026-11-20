"""Trace check (RDM-105): list the requirement IDs of a milestone that no test names.

An ID counts as named when it appears in a function name under `tests/` as `XXX_NNN`,
in a docstring as `XXX-NNN`, or as a string argument of `pytest.mark.req(...)`. An ID
that appears only in a comment does not count.

Run from the repository root:
`uv run python tools/trace_check.py --milestone M0 [--report-only]`.
"""

import argparse
import ast
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from spec_check import milestone_ids  # noqa: E402

_PREFIXES = "MST|DAT|STO|ING|TIR|QRY|ESC|COR|CFL|MOD|API|PLG|CFG|OPS|EVL|SEC|RDM"
_NAME_RX = re.compile(rf"(?<![A-Za-z0-9])({_PREFIXES})_(\d{{3}})(?!\d)")
_TEXT_RX = re.compile(rf"\b({_PREFIXES})-(\d{{3}})\b")


def _from_name(name: str) -> set[str]:
    return {f"{m[1]}-{m[2]}" for m in _NAME_RX.finditer(name)}


def _from_text(text: str) -> set[str]:
    return {f"{m[1]}-{m[2]}" for m in _TEXT_RX.finditer(text)}


def _is_req_marker(call: ast.Call) -> bool:
    f = call.func
    return (
        isinstance(f, ast.Attribute)
        and f.attr == "req"
        and (isinstance(f.value, ast.Attribute) and f.value.attr == "mark")
    )


def named_ids(tests_dir: Path) -> set[str]:
    """IDs named by function names, docstrings and `pytest.mark.req` markers."""
    found: set[str] = set()
    for path in sorted(tests_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                found |= _from_name(node.name)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                doc = ast.get_docstring(node, clean=False)
                if doc:
                    found |= _from_text(doc)
            if isinstance(node, ast.Call) and _is_req_marker(node):
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        found |= _from_text(arg.value)
    return found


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
    print(f"untested: {len(untested)}")
    return 1 if untested and not args.report_only else 0


if __name__ == "__main__":
    sys.exit(main())
