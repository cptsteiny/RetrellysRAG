"""The code parser (M1 P2 Task 22; spec 03 section 12, ING-113, ING-240, ING-242, ING-243,
ING-245, ING-246; spec 01 DAT-103).

The parser runs in the parse child and returns, for a code file, one `code` block for the whole
file and one nested `code` block per syntax-tree unit (prelude, definition, statement) with its
symbol path, its signature range and its byte range in the original file. These tests call the
parser in this process (the pool's isolation is Task 16's); the JSON round trip of
`InlineParseRunner` is shown once.
"""

from __future__ import annotations

import codecs
import json
import sysconfig
from pathlib import Path

import pytest

from retrellysrag.ingest import decode as decode_module
from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, from_json, to_json
from retrellysrag.ingest.codechunk import (
    GENERATED_LINE_CHARS,
    SYNTAX_MAX_BYTES,
    WARNING_SYNTAX_TOO_LARGE,
    expand_units,
    missing_grammars,
    nested_unit,
    skip_reason,
    source_encoding,
)
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parse_pool import ANSWER_LIMIT_BYTES, InlineParseRunner, ParsePool
from retrellysrag.ingest.parsers import code as code_parser
from retrellysrag.ingest.parsers import parser_for
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S


def _parse(language: str, data: bytes) -> ParseResult:
    """The result the parent holds: the parser's answer with its unit blocks rebuilt."""
    options = ParseOptions()
    return expand_units(parser_for(f"code:{language}", options).parse(data, options))


def _units(result: ParseResult) -> list[Block]:
    return [b for b in result.blocks if nested_unit(b)]


def _root(result: ParseResult) -> Block:
    (root,) = [b for b in result.blocks if b.kind == "code" and not nested_unit(b)]
    return root


def _normal(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


PY = (
    "# A module.\n"
    "import os\n"
    "\n"
    "\n"
    "class Café:\n"
    '    """Un café crème."""\n'
    "\n"
    "    def prix(self):\n"
    '        return "é" * 2\n'
    "\n"
    "\n"
    "def résumé(x):\n"
    "    y = x\n"
    "    return y\n"
)


def _encoded(case: str) -> tuple[bytes, str, int]:
    """The fixture's bytes, the codec its body is in and the length of its byte-order mark."""
    if case == "utf8_bom_crlf":
        return codecs.BOM_UTF8 + PY.replace("\n", "\r\n").encode("utf-8"), "utf-8", 3
    if case == "latin1":
        return PY.encode("latin-1"), "latin-1", 0
    if case == "utf16_bom":
        return codecs.BOM_UTF16_LE + PY.encode("utf-16-le"), "utf-16-le", 2
    if case == "mixed_endings":
        lines = PY.split("\n")
        body = "".join(
            line + ("\r\n" if i % 3 == 0 else "\r" if i % 3 == 1 else "\n")
            for i, line in enumerate(lines[:-1])
        )
        return body.encode("utf-8"), "utf-8", 0
    raise AssertionError(case)


@pytest.mark.parametrize("case", ["utf8_bom_crlf", "latin1", "utf16_bom", "mixed_endings"])
def test_code_byte_offsets_survive_bom_and_crlf__ING_113(case: str) -> None:
    data, codec, bom = _encoded(case)
    result = _parse("python", data)
    root = _root(result)
    assert result.text == _normal(PY) or case == "mixed_endings"
    assert result.text == _normal(data[bom:].decode(codec))
    # The file block covers the whole file after the byte-order mark.
    assert (root.byte_start, root.byte_end) == (bom, len(data))
    assert root.native["encoding"] is not None
    units = _units(result)
    assert len(units) >= 6  # prelude, the class, its docstring and method, the function...
    for b in units:
        assert b.byte_start is not None and b.byte_end is not None, b.text
        # The bytes of the original file, in its own encoding, hold the unit's text (DAT-103).
        original = data[b.byte_start : b.byte_end].decode(codec)
        assert _normal(original) == b.text, (b.text, original)
    # Non-ASCII names and texts: a unit whose offsets were counted in characters, or in the
    # UTF-8 of the normalized text, would not slice the original bytes.
    names = {b.symbol_path for b in units}
    assert {"Café", "Café.prix", "résumé"} <= names


def test_byte_offsets_withheld_when_the_bytes_do_not_round_trip__ING_113() -> None:
    # A UTF-8 file with one stray byte keeps its text with a U+FFFD (ING-104); its encoded
    # length no longer matches the original, so the units get no byte range rather than a wrong
    # one, and the file block keeps its exact range.
    data = PY.encode("utf-8").replace(b"# A module.", b"# A \xff module.")
    result = _parse("python", data)
    assert "\ufffd" in (result.text or "")
    root = _root(result)
    assert (root.byte_start, root.byte_end) == (0, len(data))
    units = _units(result)
    assert units and all(b.byte_start is None and b.byte_end is None for b in units)
    assert "byte_offsets_unavailable" in result.warnings


# One fixture per bundled grammar: the definitions each gives and their symbol paths.
GRAMMAR_FIXTURES: dict[str, tuple[str, set[str]]] = {
    "python": ("import os\n\ndef f(x):\n    return x\n\nclass A:\n    def m(self):\n"
               "        pass\n", {"f", "A", "A.m"}),
    "javascript": ('import x from "y";\nfunction f(a) {\n  return a;\n}\nclass A {\n'
                   "  m() { return 1; }\n}\nexport function g() {}\n", {"f", "A", "A.m", "g"}),
    "typescript": ("interface I { a: number }\nclass A {\n  m(): void {}\n}\n"
                   "export class B {}\n", {"I", "A", "A.m", "B"}),
    "tsx": ("function f() {\n  return <div>x</div>;\n}\nclass A {\n  m() { return 1; }\n}\n",
            {"f", "A", "A.m"}),
    "java": ("package p;\nimport q;\n/** doc */\npublic class A {\n  int x;\n"
             "  void m() { int y = 1; }\n}\n", {"A", "A.m"}),
    "c": ("#include <x.h>\nstruct S { int a; };\nint f(int x) {\n  return x;\n}\n",
          {"S", "f"}),
    "cpp": ("#include <x>\nnamespace n {\nclass A {\n public:\n  void m() {}\n};\n}\n"
            "template<class T> T g(T t) { return t; }\n", {"n", "n.A", "n.A.m", "g"}),
    "csharp": ("using X;\nnamespace N {\n  class A {\n    void M() { }\n  }\n}\n",
               {"N", "N.A", "N.A.M"}),
    "go": ('package p\nimport "x"\ntype S struct { a int }\nfunc (s *S) M() int {\n'
           "\treturn 1\n}\nfunc F() {}\n", {"S", "M", "F"}),
    "rust": ("use x;\n#[derive(Debug)]\nstruct S { a: i32 }\nimpl S {\n    fn m(&self) {}\n}\n"
             "fn f() {}\n", {"S", "S.m", "f"}),
    "ruby": ('require "x"\nclass A\n  def m\n    1\n  end\nend\nmodule M; end\n',
             {"A", "A.m", "M"}),
    "php": ("<?php\nnamespace N;\nclass A {\n  function m() { return 1; }\n}\n"
            "function f() {}\n", {"A", "A.m", "f"}),
    "bash": ("#!/bin/sh\nx=1\nf() {\n  echo hi\n}\n", {"f"}),
    "sql": ("CREATE TABLE t (a int);\nSELECT * FROM t;\n", set()),
    "kotlin": ("package p\nimport q\nclass A {\n  fun m() { }\n}\nfun f() = 1\nobject O {}\n",
               {"A", "A.m", "f", "O"}),
}  # fmt: skip


EXACT_UNITS: dict[str, dict[str, str]] = {
    "c": {"S": "struct S { int a; };", "f": "int f(int x) {\n  return x;\n}"},
    "java": {"A.m": "void m() { int y = 1; }"},
    "cpp": {"n.A": "class A {\n public:\n  void m() {}\n};"},
    "rust": {"S.m": "fn m(&self) {}"},
}


def test_fixture_table_covers_every_bundled_grammar__ING_246() -> None:
    assert set(GRAMMAR_FIXTURES) == set(code_parser.BUNDLED_LANGUAGES)
    assert len(code_parser.BUNDLED_LANGUAGES) == 15


@pytest.mark.parametrize("language", sorted(GRAMMAR_FIXTURES))
def test_each_bundled_grammar_parses_into_units__ING_242(language: str) -> None:
    source, definitions = GRAMMAR_FIXTURES[language]
    data = source.encode("utf-8")
    result = _parse(language, data)
    assert result.warnings == ()
    root = _root(result)
    assert root.code_language == language
    assert root.native["language"] == language
    assert root.native["grammar"] == "ok"
    assert root.native["error_fraction"] == 0.0
    units = _units(result)
    assert root.native["units"] == len(units)
    found = {b.symbol_path for b in units if b.native["unit"] == "definition"}
    assert found == definitions
    for b in units:
        assert b.code_language == language and b.native["language"] == language
        assert data[b.byte_start : b.byte_end].decode("utf-8") == b.text
        assert b.native["unit"] in {"prelude", "definition", "statement"}
        if b.native["unit"] == "definition":
            start, end = b.native["signature"]
            assert b.char_start <= start < end <= b.char_end  # the signature lies in the unit
    # Every block's offsets hold its text, so the assembler takes the result.
    assemble(result)
    # A token after a unit that is not whitespace joins it (C's `;` after a struct); a body's
    # closing delimiter stays with the body, not with its last member.
    texts = {b.symbol_path: b.text for b in units if b.native["unit"] == "definition"}
    for symbol, exact in EXACT_UNITS.get(language, {}).items():
        assert texts[symbol] == exact, (symbol, texts[symbol])
    # Statements outside any definition carry no symbol; inside one, the definition's path.
    if language == "sql":
        assert {b.native["unit"] for b in units} == {"prelude", "statement"}


def test_comments_decorators_and_prelude_belong_to_their_unit__ING_240() -> None:
    source = (
        "import os\n"
        "import sys  # trailing\n"
        "\n"
        "# Loose comment, a blank line above f.\n"
        "\n"
        "# About f.\n"
        "@decorate\n"
        "def f():\n"
        "    return 1\n"
        "x = 2  # about x, not g\n"
        "def g():\n"
        "    pass\n"
    )
    result = _parse("python", source.encode("utf-8"))
    top = {b.native["unit"]: b for b in _units(result) if b.symbol_path in (None, "f", "g")}
    by_symbol = {b.symbol_path: b for b in _units(result) if b.native["unit"] == "definition"}
    # The comment directly above and the decorator belong to f; the loose one does not.
    assert by_symbol["f"].text.startswith("# About f.\n@decorate\ndef f():")
    assert "Loose" not in by_symbol["f"].text
    # A comment that ends a statement's line is not above the next definition.
    assert by_symbol["g"].text.startswith("def g():")
    # Imports before the first definition form one prelude unit; the loose comment, separated
    # from f by a blank line, stays outside f.
    prelude = top["prelude"]
    assert prelude.text.startswith("import os\nimport sys  # trailing")
    # The signature of f starts at `def`, after its comment and decorator.
    start, end = by_symbol["f"].native["signature"]
    assert (result.text or "")[start:end] == "def f():"


def test_deep_nesting_parses_without_failure__ING_243() -> None:
    depth = code_parser.MAX_NESTING + 8
    lines = [f"{'    ' * i}def f{i}():" for i in range(depth)] + [f"{'    ' * depth}return 1"]
    data = ("\n".join(lines) + "\n").encode("utf-8")
    result = _parse("python", data)
    definitions = [b for b in _units(result) if b.native["unit"] == "definition"]
    # Definitions deeper than the bound are units no more: the parse still succeeds.
    assert len(definitions) == code_parser.MAX_NESTING
    assemble(result)


def test_unparsable_code_falls_back__ING_243(tmp_path: Path) -> None:
    # Java source given to the Python grammar: mostly error nodes. The parse succeeds (never a
    # failure), reports its error share, and the JSON round trip of the parse child keeps it.
    data = b"public class A { void m() { int x = 1; } }\n" * 3 + b"{{{{ ]]]] ;;;; ((((\n"
    path = tmp_path / "a.py"
    path.write_bytes(data)
    result = InlineParseRunner().parse("code:python", path, ParseOptions())
    root = _root(result)
    assert root.native["error_fraction"] > 0.3
    assert from_json(json.loads(json.dumps(to_json(result)))) == result
    assert source_encoding(assemble(result).blocks) == "utf-8"


def test_unknown_language_is_parsed_without_a_grammar__ING_243() -> None:
    parser = code_parser.create_parser("code:cobol")
    result = parser.parse(b"IDENTIFICATION DIVISION.\nPROGRAM-ID. HELLO.\n", ParseOptions())
    root = _root(result)
    assert root.native["grammar"] == "missing"
    assert _units(result) == []
    assert "grammar_missing=cobol" in result.warnings


@pytest.mark.slow
def test_grammars_load_in_the_real_pool_child__ING_246(tmp_path: Path) -> None:
    """Every bundled grammar loads by static import in a real parse child (`python -I`, the
    scrubbed environment) and answers what the parser gives in this process."""
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    try:
        for language, (source, _) in sorted(GRAMMAR_FIXTURES.items()):
            data = source.encode("utf-8")
            path = tmp_path / f"file-{language}"
            path.write_bytes(data)
            got = pool.parse(f"code:{language}", path, ParseOptions())
            assert to_json(got) == to_json(_parse(language, data)), language
            assert _root(got).native["grammar"] == "ok", language
    finally:
        pool.close()


# --- ING-103: the answer stays within a small multiple of the input (U18-F1) ----------------


def _answer_bytes(result: ParseResult) -> int:
    """The size of the parse child's answer for `result`, encoded as the child encodes it."""
    payload = {"ok": True, "result": to_json(result)}
    return len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _largest_python_files() -> list[Path]:
    """The six largest `.py` files of this package and the six of the standard library (outside
    its tests and any installed package): real code of many shapes, on every system."""
    package = Path(code_parser.__file__).resolve().parents[2]
    stdlib = Path(sysconfig.get_paths()["stdlib"])
    skip = {"site-packages", "dist-packages", "test", "tests"}
    out: list[Path] = []
    for root in (package, stdlib):
        found = [p for p in root.rglob("*.py") if not skip & set(p.relative_to(root).parts)]
        out += sorted(found, key=lambda p: p.stat().st_size, reverse=True)[:6]
    return out


@pytest.mark.slow
def test_code_answer_within_three_times_the_input__ING_103() -> None:
    """A unit block does not carry its own copy of its text across the child boundary: the
    answer for real Python files is at most three times the file (U18-F1; it was 4 to 12
    times)."""
    files = _largest_python_files()
    assert len(files) == 12
    for path in files:
        data = path.read_bytes()
        result = parser_for("code:python", ParseOptions()).parse(data, ParseOptions())
        assert _root(result).native["units"] > 0
        assert _answer_bytes(result) <= 3 * len(data), (path.name, _answer_bytes(result))


SQL_ROW = "INSERT INTO public.items VALUES ({i}, 'item {i}', 'a short note', {i}.5, true);\n"


def _sql_dump(size: int) -> tuple[bytes, list[str]]:
    """A dump of one `INSERT` a line, then one comment line that brings it to exactly `size`
    bytes; and its rows."""
    rows: list[str] = []
    total = i = 0
    while total + len(SQL_ROW.format(i=i)) + 4 <= size:
        rows.append(SQL_ROW.format(i=i))
        total += len(rows[-1])
        i += 1
    pad = "--" + "x" * (size - total - 3) + "\n"
    data = ("".join(rows) + pad).encode("utf-8")
    assert len(data) == size
    return data, rows


def _pooled(tmp_path: Path, data: bytes) -> ParseResult:
    """`data` parsed as `code:sql` in a real pool child. The child is started through
    `parse_fakes.py`, which runs the production loop and parsers of this test's own tree (a
    scratch worktree's too; `python -I -m` would import the installed tree)."""
    from tests.support import parse_fakes

    path = tmp_path / "dump.sql"
    path.write_bytes(data)
    pool = ParsePool(
        workers=1,
        timeout_s=PARSE_GENEROUS_TIMEOUT_S,
        work_dir=tmp_path / "work",
        _test_parser_files=[parse_fakes.THIS_FILE],
    )
    try:
        return pool.parse("code:sql", path, ParseOptions())
    finally:
        pool.close()


@pytest.mark.slow
def test_large_code_file_parses_within_the_answer_bound__ING_103(tmp_path: Path) -> None:
    """A 20 MiB SQL file of short statements (a dump with one row a statement) parses through
    the real pool, within its answer bound (64 MiB) and its memory limit: past the syntax bound
    it is not parsed with its grammar but read for the fallback (ING-243), so it has no unit
    blocks and the warning `syntax_too_large` (owner, U17-T2; its tree alone would be about
    850 MiB). It failed `answer_too_large` from about 7.8 MB before the wire form (U18-F1)."""
    data, _ = _sql_dump(20 * 1024 * 1024)
    result = _pooled(tmp_path, data)
    assert result.text is not None and len(result.text) == len(data)
    root = _root(result)
    assert (root.char_start, root.char_end) == (0, len(data))
    assert (root.byte_start, root.byte_end) == (0, len(data))
    assert root.native["units"] == 0 and root.native["grammar"] is None
    assert root.native["error_fraction"] is None and "unit_table" not in root.native
    assert _units(result) == [] and WARNING_SYNTAX_TOO_LARGE in result.warnings
    assert ANSWER_LIMIT_BYTES == 64 * 1024**2


@pytest.mark.slow
def test_code_file_at_the_syntax_bound_is_parsed_into_units__ING_243__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file of exactly `SYNTAX_MAX_BYTES` (2 MiB) is parsed with its grammar into its units
    through the real pool, each with its text and its byte range, and stays well under the
    memory limit: it parses with half the room (an honest dump at the bound grows about 100 MiB;
    the room is 512 MiB)."""
    from retrellysrag.ingest import parse_pool

    monkeypatch.setattr(parse_pool, "PARSE_MEMORY_BYTES", parse_pool.PARSE_MEMORY_BYTES // 2)
    data, rows = _sql_dump(SYNTAX_MAX_BYTES)
    result = _pooled(tmp_path, data)
    assert result.text is not None and len(result.text) == len(data)
    assert WARNING_SYNTAX_TOO_LARGE not in result.warnings
    units = _units(result)
    statements = [b for b in units if b.native["unit"] == "statement"]
    assert len(statements) == len(rows) + 1  # and the comment line
    assert _root(result).native["units"] == len(units) == len(rows) + 2  # and the prelude
    assert _root(result).native["grammar"] == "ok"
    for k in (0, len(rows) // 2, len(rows) - 1):
        b = statements[k]
        assert b.text == rows[k].rstrip("\n")
        assert data[b.byte_start : b.byte_end].decode("utf-8") == b.text


def test_minified_file_over_the_syntax_bound_is_skipped_as_generated__ING_245() -> None:
    """U17-Y3: the generated check comes before the syntax bound. A minified bundle over 2 MiB
    (lines far past `GENERATED_LINE_CHARS`) is flagged `generated` for the caller to skip
    (ING-245), not read for the fallback."""
    line = "var a=1;" * (GENERATED_LINE_CHARS // 4)
    data = ((line + "\n") * (SYNTAX_MAX_BYTES // len(line) + 1)).encode()
    assert len(data) > SYNTAX_MAX_BYTES
    result = _parse("javascript", data)
    assert _root(result).native["generated"] is True
    assert result.warnings == ("generated",)
    assert skip_reason(result) == "generated"


def test_file_over_the_syntax_bound_with_no_grammar_gives_the_notice__ING_246() -> None:
    """U17-Y3: the missing-grammar check comes before the syntax bound. A file over 2 MiB in a
    language with no bundled grammar still gives `grammar_missing=<language>`, from which the
    ING-246 notice is built, and `grammar` is `missing`."""
    data = b"       DISPLAY 'HELLO'.\n" * (SYNTAX_MAX_BYTES // 24 + 1)
    assert len(data) > SYNTAX_MAX_BYTES
    options = ParseOptions()
    result = expand_units(code_parser.create_parser("code:cobol").parse(data, options))
    assert result.warnings == ("grammar_missing=cobol",)
    assert missing_grammars(result) == ("cobol",)
    assert _root(result).native["grammar"] == "missing"


def test_code_file_just_over_the_syntax_bound_takes_the_fallback__ING_243__ING_103() -> None:
    """One byte over `SYNTAX_MAX_BYTES` the grammar is not run: the file block holds the whole
    text with its exact ranges and no units, `grammar` and `error_fraction` are null (not
    tried), and the warning `syntax_too_large` says why (ING-243's fallback chunks it)."""
    data, _ = _sql_dump(SYNTAX_MAX_BYTES + 1)
    result = _parse("sql", data)
    root = _root(result)
    assert root.text == data.decode("utf-8") and (root.byte_start, root.byte_end) == (0, len(data))
    assert root.native["units"] == 0 and _units(result) == []
    assert root.native["grammar"] is None and root.native["error_fraction"] is None
    assert root.native["generated"] is False
    assert result.warnings == (WARNING_SYNTAX_TOO_LARGE,)


# --- ING-104: one encoding detection per file (U18 reading 5) --------------------------------


def test_code_parser_detects_the_encoding_once__ING_104(monkeypatch: pytest.MonkeyPatch) -> None:
    """The code parser takes the codec `ingest.decode` chose: `charset-normalizer` runs once for
    a file that is not UTF-8, and the byte offsets count bytes in that codec."""
    calls: list[bytes] = []
    real = decode_module._guess_encoding

    def spy(data: bytes) -> str | None:
        calls.append(data)
        return real(data)

    monkeypatch.setattr(decode_module, "_guess_encoding", spy)
    data = PY.encode("latin-1")
    result = _parse("python", data)
    assert len(calls) == 1
    codec = _root(result).native["encoding"]
    assert isinstance(codec, str) and len("é".encode(codec)) == 1
    for b in _units(result):
        assert b.byte_start is not None and b.byte_end is not None
        assert data[b.byte_start : b.byte_end].decode(codec) == b.text
    # A UTF-8 file asks no detector.
    calls.clear()
    _parse("python", PY.encode("utf-8"))
    assert calls == []


# --- ING-245, ING-243: guards of the parser (U18-F8) -----------------------------------------


def test_cr_only_file_of_short_lines_is_not_generated__ING_245() -> None:
    """Line lengths are counted on the text with every line break folded: a file with `\r`
    endings and short lines, longer than the limit in all, is parsed, not flagged (U18-F8 K12)."""
    data = b"x = 1\r" * (GENERATED_LINE_CHARS // 6 + 10)
    assert len(data) > GENERATED_LINE_CHARS
    result = _parse("python", data)
    assert skip_reason(result) is None and "generated" not in result.warnings
    assert len(_units(result)) > 1


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("bash", "#!/bin/sh\nx=1\n;f() {\n  echo hi\n}\n"),
        ("bash", "#!/bin/sh\nx=1\nf() {\n  echo hi\n;}\n"),
        ("kotlin", "fun a(): Int {\n  return 1\n]}\n\nfun c(): Int {\n  return 1\n}\n"),
    ],
)
def test_zero_width_nodes_give_no_unit__ING_243(language: str, source: str) -> None:
    """A tree with a zero-width node among a container's children (an empty command, a missing
    identifier), its error share under the limit, gives no empty unit (U18-F8 K11)."""
    result = _parse(language, source.encode("utf-8"))
    root = _root(result)
    assert root.native["grammar"] == "ok" and root.native["error_fraction"] <= 0.3
    units = _units(result)
    assert units
    for b in units:
        assert b.char_start is not None and b.char_end is not None
        assert b.char_start < b.char_end and b.text.strip(), b


@pytest.mark.slow
def test_code_parser_holds_little_beyond_its_syntax_tree__ING_103() -> None:
    """U17-T2: the parser writes its unit table while it walks the tree, so besides the syntax
    tree (which `tree-sitter` builds through Python's allocator, about 150 bytes a byte of this
    file) it holds the text, the table's columns and a few arrays: about 17 bytes a byte of a
    file of 100,000 one-line statements, bounded at 24 (a list of the root's children alone
    adds about 11). Building the unit tree, then a row list, then the columns took about 137
    bytes a byte."""
    import tracemalloc

    import tree_sitter
    import tree_sitter_python

    data = b"x = 1\n" * 100_000
    parser = parser_for("code:python", ParseOptions())
    parser.parse(b"x = 1\n", ParseOptions())  # the grammar is loaded before the count
    tracemalloc.start(1)
    try:
        tree = tree_sitter.Parser(tree_sitter.Language(tree_sitter_python.language())).parse(data)
        tree_bytes = tracemalloc.get_traced_memory()[0]
        del tree
        tracemalloc.reset_peak()
        base = tracemalloc.get_traced_memory()[0]
        result = parser.parse(data, ParseOptions())
        peak = tracemalloc.get_traced_memory()[1] - base
    finally:
        tracemalloc.stop()
    assert result.blocks[0].native["units"] == 100_001  # the prelude and its statements
    assert tree_bytes > 100 * len(data)  # the tree is what it was measured to be
    assert peak - tree_bytes < 24 * len(data), f"{(peak - tree_bytes) / len(data):.0f} a byte"
