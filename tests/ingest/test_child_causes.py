"""Every cause a parser raises crosses the parse child's boundary (U16-F9, U16-R5; ING-103).

A parser's `RagError` reaches the parent with its `detail["cause"]` only when that cause is on
`parse_child.CHILD_CAUSES`; any other crosses as `exception`, and the run report loses it. This
scan reads the source of every module under `src/retrellysrag/ingest/parsers/` (paths relative to
the repository root) and collects the causes it can see, so a parser that adds a cause and not
the list fails here.

**What the scan sees** (each form has a planted-file test below):

1. a string literal as the first argument, or the `cause=` keyword, of a call to a function named
   `_failed` (every parser module's own helper);
2. a string literal as the value of the key `"cause"` in a dict display (`make_error(...,
   detail={"cause": "..."})` written out);
3. an f-string whose only replacement field is an attribute named `reason` (the SEC-092 form
   `f"archive_{exc.reason}"`), expanded with every value of `security.zipcheck.Reason`;
4. a string literal returned by a function whose name ends in `_cause` (`office._damage_cause`,
   whose result is passed on as `_failed(cause)`).

**Known limits** (each has a test showing the scan does not see it): a cause held in a variable or
built at run time in any other way (a name passed to `_failed`, a concatenation, an f-string of
another form), a literal chosen by a conditional expression (`_failed("a" if x else "b")`), a
literal read from a mapping (`_failed(_CAUSES[kind])`), a cause raised through `getattr` or
another dynamic call, a cause merged in with `**detail`, and a cause raised outside
`ingest/parsers/` (a parser's helper in another package). No parser uses the conditional or the
mapping form (U16-S9); a parser that starts to must widen the scan with a planted test.
"""

from __future__ import annotations

import ast
import typing
from pathlib import Path

import pytest

from retrellysrag.ingest import parse_child
from retrellysrag.security import zipcheck

ROOT = Path(__file__).resolve().parents[2]
PARSERS = Path("src/retrellysrag/ingest/parsers")


def _literal(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _reason_form(node: ast.AST) -> set[str]:
    """`f"<prefix>{<x>.reason}<suffix>"` expanded with every SEC-092 reason; else nothing."""
    if not isinstance(node, ast.JoinedStr):
        return set()
    fields = [v for v in node.values if isinstance(v, ast.FormattedValue)]
    if len(fields) != 1:
        return set()
    value = fields[0].value
    if not (isinstance(value, ast.Attribute) and value.attr == "reason"):
        return set()
    out: set[str] = set()
    for reason in typing.get_args(zipcheck.Reason):
        text = ""
        for part in node.values:
            text += reason if isinstance(part, ast.FormattedValue) else str(_literal(part))
        out.add(text)
    return out


def _cause_arguments(node: ast.Call) -> list[ast.AST]:
    name = node.func.id if isinstance(node.func, ast.Name) else None
    if isinstance(node.func, ast.Attribute):
        name = node.func.attr
    if name != "_failed":
        return []
    found: list[ast.AST] = list(node.args[:1])
    found += [k.value for k in node.keywords if k.arg == "cause"]
    return found


def causes_in(source: str) -> set[str]:
    """The causes the forms of the module docstring raise in `source`."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            for argument in _cause_arguments(node):
                if (text := _literal(argument)) is not None:
                    found.add(text)
                found |= _reason_form(argument)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if _literal(key) == "cause":
                    if (text := _literal(value)) is not None:
                        found.add(text)
                    found |= _reason_form(value)
        elif isinstance(node, ast.FunctionDef) and node.name.endswith("_cause"):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Return) and (text := _literal(inner.value)) is not None:
                    found.add(text)
    return found


def scan(root: Path, folder: Path = PARSERS) -> dict[str, set[str]]:
    """The causes each module under `root / folder` raises, by its path relative to `root`."""
    out: dict[str, set[str]] = {}
    for path in sorted((root / folder).rglob("*.py")):
        out[path.relative_to(root).as_posix()] = causes_in(path.read_text(encoding="utf-8"))
    return out


def unlisted(found: dict[str, set[str]]) -> dict[str, set[str]]:
    return {
        module: causes - parse_child.CHILD_CAUSES
        for module, causes in found.items()
        if causes - parse_child.CHILD_CAUSES
    }


def test_every_parser_cause_is_on_the_child_list__ING_103() -> None:
    """Every cause a parser module raises is on `CHILD_CAUSES`, so none crosses the child's
    boundary as `exception` (U16-R5)."""
    found = scan(ROOT)
    every = set().union(*found.values())
    # The scan is not vacuous: it sees each form in the real tree.
    assert {"table_too_large", "document_too_large", "password_required"} <= every  # literals
    assert {"archive_ratio", "archive_total_size", "archive_member_name"} <= every  # f-string
    assert {"missing_part"} <= every  # `office._damage_cause`
    assert "malformed_xml" in found[(PARSERS / "xml.py").as_posix()]  # a dict display
    assert unlisted(found) == {}


def _plant(tmp_path: Path, source: str) -> dict[str, set[str]]:
    folder = tmp_path / PARSERS
    folder.mkdir(parents=True)
    (folder / "planted.py").write_text(source, encoding="utf-8")
    return scan(tmp_path)


PLANTED_SEEN = {
    "failed_literal": 'raise _failed("planted_literal_cause")\n',
    "failed_keyword": 'raise _failed(cause="planted_keyword_cause")\n',
    "failed_method": 'raise self._failed("planted_method_cause")\n',
    "dict_display": (
        'raise make_error("ING_PARSE_FAILED", detail={"cause": "planted_dict_cause"})\n'
    ),
    "reason_form": 'raise _failed(f"planted_{exc.reason}")\n',
    "cause_function": (
        "def _planted_cause(exc):\n    if exc:\n        return 'planted_returned_cause'\n"
        "    return None\n"
    ),
}


@pytest.mark.parametrize("form", list(PLANTED_SEEN))
def test_scan_finds_an_unlisted_cause_in_each_form_it_reads__ING_103(
    tmp_path: Path, form: str
) -> None:
    """A planted parser module that raises a cause not on the list, in each form the scan reads,
    is found and fails the comparison."""
    found = _plant(tmp_path, PLANTED_SEEN[form])
    bad = unlisted(found)
    assert list(bad) == [(PARSERS / "planted.py").as_posix()], form
    (causes,) = bad.values()
    assert all(cause.startswith("planted_") for cause in causes), causes
    if form == "reason_form":
        assert causes == {f"planted_{r}" for r in typing.get_args(zipcheck.Reason)}


PLANTED_UNSEEN = {
    "variable": 'cause = "planted_variable_cause"\nraise _failed(cause)\n',
    "concatenation": 'raise _failed("planted_" + "joined_cause")\n',
    "other_f_string": 'raise _failed(f"planted_{kind}_cause")\n',
    "conditional": 'raise _failed("planted_one_cause" if nested else "planted_two_cause")\n',
    "mapping": (
        '_CAUSES = {KeyError: "planted_mapped_cause"}\nraise _failed(_CAUSES[type(exc)])\n'
    ),
    "dynamic_call": 'raise getattr(module, "_failed")("planted_dynamic_cause")\n',
    "merged_detail": (
        'extra = {"cause": name}\nraise make_error("ING_PARSE_FAILED", detail={**extra})\n'
    ),
}


@pytest.mark.parametrize("form", list(PLANTED_UNSEEN))
def test_scan_known_limits__ING_103(tmp_path: Path, form: str) -> None:
    """The forms the docstring lists as limits are not seen: a test that passed here would mean
    the docstring is out of date."""
    assert _plant(tmp_path, PLANTED_UNSEEN[form]) == {(PARSERS / "planted.py").as_posix(): set()}


def test_scan_reads_only_the_parsers_folder__ING_103(tmp_path: Path) -> None:
    """A cause raised by a module outside `ingest/parsers/` is not read (a known limit)."""
    other = tmp_path / "src/retrellysrag/ingest/helpers.py"
    other.parent.mkdir(parents=True)
    other.write_text('raise _failed("planted_elsewhere_cause")\n', encoding="utf-8")
    (tmp_path / PARSERS).mkdir(parents=True)
    assert scan(tmp_path) == {}
