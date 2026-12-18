"""Code chunking (M1 P2 Task 22; spec 03 section 12, ING-240 to ING-246, ING-113; spec 01
DAT-103, DAT-010).

Each test parses a fixture with the code parser in this process, assembles it, builds the
version's `PlacementIndex` in the source encoding and chunks the file block with `chunk_code`.
Sizes are counted with a tokenizer that counts whitespace-separated words, so they add up by
hand. No tokenizer file is read and nothing is downloaded.
"""

from __future__ import annotations

import codecs
import socket
import sys
from dataclasses import replace

import pytest

from retrellysrag.ingest.assemble import Assembled, assemble
from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.codechunk import (
    GENERATED_LINE_CHARS,
    GRAMMAR_EXTRA,
    SKIP_GENERATED,
    chunk_code,
    grammar_notice_message,
    missing_grammars,
    nested_unit,
    skip_reason,
    source_encoding,
)
from retrellysrag.ingest.drafts import ChunkDraft, ChunkSettings, PlacementIndex
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers import code as code_parser
from retrellysrag.ingest.parsers import parser_for


class Words:
    """A sizing tokenizer that counts whitespace-separated words."""

    tokenizer_id = "words"

    def count(self, text: str) -> int:
        return len(text.split())


WORDS = Words()


def _parse(language: str, data: bytes) -> ParseResult:
    options = ParseOptions()
    if f"code:{language}" in FORMATS:
        return parser_for(f"code:{language}", options).parse(data, options)
    return code_parser.create_parser(f"code:{language}").parse(data, options)


def _file_block(assembled: Assembled) -> Block:
    (root,) = [b for b in assembled.blocks if b.kind == "code" and not nested_unit(b)]
    return root


def _chunk(
    data: bytes,
    language: str = "python",
    *,
    target: int = 30,
    maximum: int = 50,
    minimum: int = 0,
    max_error_fraction: float = 0.3,
    rel_path: str | None = "src/m.py",
) -> tuple[list[ChunkDraft], Assembled, ParseResult]:
    result = _parse(language, data)
    assembled = assemble(result)
    index = PlacementIndex(assembled, encoding=source_encoding(assembled.blocks))
    settings = ChunkSettings(
        target=target,
        maximum=maximum,
        minimum=minimum,
        overlap=0,
        max_error_fraction=max_error_fraction,
    )
    drafts = chunk_code(
        _file_block(assembled), assembled.text, WORDS, settings, index=index, rel_path=rel_path
    )
    return drafts, assembled, result


def _check_spans(drafts: list[ChunkDraft], text: str) -> None:
    """DAT-010 for every draft, chunks in document order and never overlapping."""
    end = 0
    for d in drafts:
        assert text[d.char_start : d.char_end] == d.text
        assert d.text and not d.text[0].isspace() and not d.text[-1].isspace()
        assert d.char_start >= end
        end = d.char_end


# --- ING-240: definitions that fit the maximum are never split; small siblings merge ---------

# Per grammar: a small definition (at most 6 words), and a large one of 40 to 45 words, above
# the target (30) and within the maximum (60); `wrap` puts them in a class where the language
# has no top-level functions. Together they pass the maximum, so a wrapping class is split.
SMALL: dict[str, str] = {
    "python": "def {n}():\n    return 1\n",
    "javascript": "function {n}() {{\n  return 1;\n}}\n",
    "typescript": "function {n}(): number {{\n  return 1;\n}}\n",
    "tsx": "function {n}() {{\n  return <b/>;\n}}\n",
    "java": "  int {n}() {{\n    return 1;\n  }}\n",
    "c": "int {n}(void) {{\n  return 1;\n}}\n",
    "cpp": "int {n}() {{\n  return 1;\n}}\n",
    "csharp": "  int {n}() {{\n    return 1;\n  }}\n",
    "go": "func {n}() int {{\n\treturn 1\n}}\n",
    "rust": "fn {n}() -> i32 {{\n    1\n}}\n",
    "ruby": "def {n}\n  1\nend\n",
    "php": "function {n}() {{\n  return 1;\n}}\n",
    "bash": "{n}() {{\n  echo 1\n}}\n",
    "sql": "SELECT {n} FROM t;\n",
    "kotlin": "fun {n}(): Int {{\n  return 1\n}}\n",
}
BIG_LINE: dict[str, str] = {
    "python": "    x = 1\n", "javascript": "  x = 1;\n", "typescript": "  x = 1;\n",
    "tsx": "  x = 1;\n", "java": "    x = 1;\n", "c": "  x = 1;\n", "cpp": "  x = 1;\n",
    "csharp": "    x = 1;\n", "go": "\tx = 1\n", "rust": "    x = 1;\n", "ruby": "  x = 1\n",
    "php": "  $x = 1;\n", "bash": "  x=1 y=2 z=3\n", "sql": "  a, b, c,\n",
    "kotlin": "  x = 1\n",
}  # fmt: skip
BIG_OPEN: dict[str, str] = {
    "python": "def big():\n", "javascript": "function big() {\n",
    "typescript": "function big(): void {\n", "tsx": "function big() {\n",
    "java": "  void big() {\n", "c": "void big(void) {\n", "cpp": "void big() {\n",
    "csharp": "  void big() {\n", "go": "func big() {\n", "rust": "fn big() {\n",
    "ruby": "def big\n", "php": "function big() {\n", "bash": "big() {\n",
    "sql": "SELECT\n", "kotlin": "fun big() {\n",
}  # fmt: skip
BIG_CLOSE: dict[str, str] = {
    "python": "",
    "ruby": "end\n",
    "java": "  }\n",
    "csharp": "  }\n",
    "sql": "  d FROM big;\n",
}
HEAD: dict[str, str] = {
    "php": "<?php\n",
    "go": "package p\n\n",
    "sql": "CREATE TABLE t (a int, b int, c int, d int);\n\n",  # the file passes the maximum
}
WRAP: dict[str, tuple[str, str]] = {
    "java": ("class T {\n", "}\n"),
    "csharp": ("class T {\n", "}\n"),
}


def _grammar_fixture(language: str) -> tuple[str, dict[str, str]]:
    """The fixture source and the text of each of its items: a, b, big, c, d."""
    items = {n: SMALL[language].format(n=n) for n in ("a", "b", "c", "d")}
    items["big"] = BIG_OPEN[language] + BIG_LINE[language] * 13 + BIG_CLOSE.get(language, "}\n")
    body = "\n".join(items[n] for n in ("a", "b", "big", "c", "d"))
    before, after = WRAP.get(language, ("", ""))
    return HEAD.get(language, "") + before + body + after, items


@pytest.mark.parametrize("language", sorted(SMALL))
def test_definitions_fitting_maximum_never_split__ING_240(language: str) -> None:
    source, items = _grammar_fixture(language)
    assert set(SMALL) == set(code_parser.BUNDLED_LANGUAGES)
    big_words = WORDS.count(items["big"])
    assert 30 < big_words <= 60, big_words  # above the target, within the maximum
    assert WORDS.count(items["a"] + items["b"] + items["big"]) <= 60  # one pack would fit
    if language in WRAP or language == "sql":
        assert WORDS.count(source) > 60  # the class (SQL: the prelude) is split
    drafts, assembled, result = _chunk(source.encode("utf-8"), language, maximum=60)
    assert result.warnings == ()
    text = assembled.text
    _check_spans(drafts, text)

    def holder(name: str) -> int:
        item = items[name].strip()
        start = text.index(item)
        end = start + len(item)
        found = [i for i, d in enumerate(drafts) if d.char_start <= start and end <= d.char_end]
        assert len(found) == 1, (name, [d.text for d in drafts])  # never split (ING-240)
        return found[0]

    a, b, big, c, d = (holder(n) for n in ("a", "b", "big", "c", "d"))
    # Small siblings merge (step 5); a definition above the target stands alone, so nothing
    # merges across it, although a, b and big together fit the maximum.
    assert a == b and c == d
    assert len({a, big, c}) == 3
    assert drafts[big].text == items["big"].strip()
    expected = {"java": "T.big", "csharp": "T.big", "sql": None}.get(language, "big")
    assert drafts[big].placement.symbol_path == expected
    assert drafts[big].token_count == big_words
    assert all(d.block_type == "code" for d in drafts)


def test_statement_over_maximum_split_at_line_boundaries__ING_202() -> None:
    # A single statement above the maximum is split at line boundaries, the lines packed to the
    # target (step 6); no piece passes the maximum.
    rows = "".join(f"    {i}, {i}, {i},\n" for i in range(30))
    source = f"def f():\n    rows = [\n{rows}    ]\n    return rows\n"
    drafts, assembled, _ = _chunk(source.encode("utf-8"), target=10, maximum=20)
    _check_spans(drafts, assembled.text)
    assert len(drafts) > 5
    assert all(d.token_count <= 20 for d in drafts)
    for d in drafts:
        # every piece starts at the start of a line's content and ends at a line's end
        line_start = assembled.text.rfind("\n", 0, d.char_start) + 1
        assert not assembled.text[line_start : d.char_start].strip()
        assert d.char_end == len(assembled.text) or assembled.text[d.char_end] == "\n"
    assert all(d.placement.symbol_path == "f" for d in drafts)


# --- ING-241: a split definition's pieces carry the enclosing signatures --------------------

PY_CLASS = (
    "import os\n"
    "\n"
    "\n"
    "class Store(Base):\n"
    '    """Doc."""\n'
    "\n"
    "    # Loads a key.\n"
    "    def load(self, key):\n" + "        x = 1\n" * 12 + "\n"
    "    def save(self, key, value):\n" + "        y = 2\n" * 25 + "        return y\n"
)


def test_split_definition_pieces_carry_signature_header__ING_241() -> None:
    drafts, assembled, _ = _chunk(PY_CLASS.encode("utf-8"), target=30, maximum=50)
    text = assembled.text
    _check_spans(drafts, text)
    by_text = {d.text.splitlines()[0].strip(): d for d in drafts}
    # The class is split: its first piece holds its own signature in its text, and no header
    # repeats it.
    first = next(d for d in drafts if "class Store(Base):" in d.text)
    assert first.text.startswith("class Store(Base):")
    assert first.index_header == "src/m.py\nStore"
    # The next piece, `load` with the comment above it, carries the class signature.
    load = by_text["# Loads a key."]
    assert load.text.startswith("# Loads a key.\n    def load(self, key):")
    assert load.placement.symbol_path == "Store.load"
    assert load.index_header == "src/m.py\nStore.load\nclass Store(Base):"
    # `save` passes the maximum: split by its statements; its first piece holds its signature,
    # the later ones carry both enclosing signatures; no header is ever part of the text.
    saves = [d for d in drafts if d.placement.symbol_path == "Store.save"]
    assert len(saves) >= 2
    assert saves[0].text.startswith("def save(self, key, value):")
    assert saves[0].index_header == "src/m.py\nStore.save\nclass Store(Base):"
    for piece in saves[1:]:
        assert piece.index_header == (
            "src/m.py\nStore.save\nclass Store(Base):\ndef save(self, key, value):"
        )
        assert "def save" not in piece.text and "class Store" not in piece.text
    assert all(d.token_count <= 50 for d in drafts)


def test_brace_signature_runs_through_the_opening_of_the_body__ING_241() -> None:
    body = "".join(f"  const v{i} = {i};\n" for i in range(20))
    source = f"function outer(a, b) {{\n{body}}}\n"
    drafts, assembled, _ = _chunk(source.encode("utf-8"), "javascript", target=20, maximum=30)
    _check_spans(drafts, assembled.text)
    assert len(drafts) >= 3
    assert drafts[0].text.startswith("function outer(a, b) {")
    assert drafts[0].index_header == "src/m.py\nouter"
    for piece in drafts[1:]:
        assert piece.index_header == "src/m.py\nouter\nfunction outer(a, b) {"
    # The closing brace stays in the last piece.
    assert drafts[-1].text.endswith("}")


# --- ING-242, DAT-103: fields and ranges in the original encoding ----------------------------

PY = (
    "# A module.\n"
    "import os\n"
    "\n"
    "\n"
    "class Café:\n"
    '    """Un café noir."""\n'
    "\n"
    "    def prix(self):\n"
    '        return "é" * 2\n'
    "\n"
    "\n"
    "def résumé(x):\n"
    "    z = [\n"
    '        "é", "é",\n'
    '        "éé", "éé",\n'
    "    ]\n"
    "    return z\n"
)


def _encoded(case: str) -> tuple[bytes, str]:
    if case == "utf8_bom_crlf":
        return codecs.BOM_UTF8 + PY.replace("\n", "\r\n").encode("utf-8"), "utf-8"
    if case == "latin1":
        return PY.encode("latin-1"), "latin-1"
    if case == "utf16_bom":
        return codecs.BOM_UTF16_LE + PY.encode("utf-16-le"), "utf-16-le"
    raise AssertionError(case)


@pytest.mark.parametrize("case", ["utf8_bom_crlf", "latin1", "utf16_bom"])
def test_code_chunk_fields_and_ranges__ING_242__DAT_103(case: str) -> None:
    data, codec = _encoded(case)
    drafts, assembled, _ = _chunk(data, target=3, maximum=6, rel_path="pkg/café.py")
    text = assembled.text
    used = _file_block(assembled).native["encoding"]
    if case == "latin1":
        # `charset-normalizer` may read a short Latin-1 file as another single-byte code page
        # (ING-104 is `ingest.decode`'s); the offsets count the bytes in the codec it chose.
        assert len("é".encode(used)) == 1
        codec = used

        def read(name: str) -> str:
            return name.encode("latin-1").decode(used)
    else:
        assert codecs.lookup(used).name == codecs.lookup(codec).name

        def read(name: str) -> str:
            return name

    assert text == read(PY)
    _check_spans(drafts, text)
    assert len(drafts) >= 6
    symbols = [d.placement.symbol_path for d in drafts]
    assert {None, read("Café"), read("Café.prix"), read("résumé")} <= set(symbols)
    for d in drafts:
        p = d.placement
        # Lines of the file (the parser's text keeps the file's lines, ING-111).
        assert p.line_start == text.count("\n", 0, d.char_start) + 1
        assert p.line_end == text.count("\n", 0, d.char_end - 1) + 1
        # Bytes of the original file in its encoding, BOM and `\r\n` allowed for (DAT-103).
        assert p.byte_start is not None and p.byte_end is not None, d.text
        original = data[p.byte_start : p.byte_end].decode(codec).replace("\r\n", "\n")
        assert original == d.text
        assert p.native == {"language": "python"}
        assert d.block_type == "code"
        assert d.index_header is not None and d.index_header.split("\n")[0] == "pkg/café.py"
        if p.symbol_path is not None:
            assert d.index_header.split("\n")[1] == p.symbol_path
    # A piece cut inside a statement, between two of its lines, still maps to its bytes.
    inner = [d for d in drafts if d.text.startswith(read('"éé"'))]
    assert inner and inner[0].placement.symbol_path == read("résumé")


def test_chunk_code_needs_the_version_index__ING_242() -> None:
    # The units are blocks of the version: a caller that builds an index without them would
    # get chunks with no structure, so the call refuses instead.
    result = _parse("python", PY.encode("utf-8"))
    assembled = assemble(result)
    root = _file_block(assembled)
    settings = ChunkSettings(target=3, maximum=6, minimum=0, overlap=0)
    alone = PlacementIndex(Assembled(assembled.text, (root,)))
    with pytest.raises(ValueError, match="units"):
        chunk_code(root, assembled.text, WORDS, settings, index=alone)
    with pytest.raises(ValueError, match="units"):
        chunk_code(root, assembled.text, WORDS, settings)


def test_code_block_without_a_tree_is_one_chunk_when_it_fits__ING_243() -> None:
    # A code block from another parser (a fenced block, a notebook cell) has no units: it is one
    # chunk when it fits the maximum (section 11 step 9), else the fallback packs it.
    code = "x = 1\ny = 2\n\nz = 3\nw = 4"
    text = "Intro.\n\n" + code
    block = Block("code", code, char_start=8, char_end=len(text), code_language="python")
    assembled = Assembled(text, (Block("paragraph", "Intro.", char_start=0, char_end=6), block))
    index = PlacementIndex(assembled)
    fits = ChunkSettings(target=3, maximum=12, minimum=0, overlap=0)
    drafts = chunk_code(block, text, WORDS, fits, index=index, section=2)
    assert [d.text for d in drafts] == [code]
    assert drafts[0].section == 2 and drafts[0].index_header is None
    assert drafts[0].placement.native == {"language": "python"}
    small = ChunkSettings(target=6, maximum=8, minimum=0, overlap=0)
    drafts = chunk_code(block, text, WORDS, small, index=index)
    assert [d.text for d in drafts] == ["x = 1\ny = 2", "z = 3\nw = 4"]
    assert all(d.placement.symbol_path is None for d in drafts)


# --- ING-243: the fallback ------------------------------------------------------------------

ERROR_HEAVY = b"$$$$ $$$$ $$$$ $$$$\n$$$$ $$$$ $$$$ $$$$\n\ndef ok():\n    return 1\n\n$$ $$\n"


def test_fallback_for_error_heavy_and_unknown__ING_243() -> None:
    drafts, assembled, result = _chunk(ERROR_HEAVY, target=8, maximum=50)
    fraction = _file_block(assembled).native["error_fraction"]
    assert fraction > 0.3
    # Packed at blank-line boundaries to the target (section 11 steps 5 to 7); no symbol, even
    # for the part that parsed as a definition.
    assert [d.text for d in drafts] == [
        "$$$$ $$$$ $$$$ $$$$\n$$$$ $$$$ $$$$ $$$$",
        "def ok():\n    return 1\n\n$$ $$",
    ]
    assert all(d.placement.symbol_path is None for d in drafts)
    assert all(d.index_header == "src/m.py" for d in drafts)
    # The threshold is the setting, and only a share above it falls back.
    drafts, _, _ = _chunk(ERROR_HEAVY, target=4, maximum=50, max_error_fraction=fraction)
    assert [d.placement.symbol_path for d in drafts] == [None, "ok", None]
    assert drafts[1].index_header == "src/m.py\nok"
    drafts, _, _ = _chunk(ERROR_HEAVY, target=4, maximum=50, max_error_fraction=fraction - 0.01)
    assert len(drafts) == 3 and all(d.placement.symbol_path is None for d in drafts)
    # A language with no grammar: the fallback, with no symbol.
    cobol = b"IDENTIFICATION DIVISION.\nPROGRAM-ID. HELLO.\n\nPROCEDURE DIVISION.\n"
    drafts, assembled, result = _chunk(cobol, "cobol", target=3, maximum=50)
    assert [d.text for d in drafts] == [
        "IDENTIFICATION DIVISION.\nPROGRAM-ID. HELLO.",
        "PROCEDURE DIVISION.",
    ]
    assert all(d.placement.symbol_path is None for d in drafts)
    assert all(d.placement.native == {"language": "cobol"} for d in drafts)


def test_fallback_merges_a_small_tail__ING_243() -> None:
    # Step 7 holds in the fallback: a last pack below the minimum merges into the one before.
    source = b"a b c d e f\n\ng h i j k l\n\nm\n"
    drafts, _, _ = _chunk(source, "cobol", target=6, maximum=10, minimum=2)
    assert [d.text for d in drafts] == ["a b c d e f", "g h i j k l\n\nm"]


# --- ING-244: no heading path --------------------------------------------------------------


def test_code_heading_path_empty__ING_244() -> None:
    drafts, _, _ = _chunk(PY_CLASS.encode("utf-8"), target=30, maximum=50)
    assert drafts
    assert all(d.heading_path == () for d in drafts)
    # The retrieval context is the index header: relative path, symbol path, signature.
    assert {d.index_header.split("\n")[0] for d in drafts if d.index_header} == {"src/m.py"}
    # Without a path the header holds what remains, and nothing when nothing remains.
    drafts, _, _ = _chunk(b"x = 1\n", rel_path=None)
    assert [(d.text, d.index_header) for d in drafts] == [("x = 1", None)]


# --- ING-245: generated or minified files -----------------------------------------------------


def test_minified_file_skipped_generated__ING_245() -> None:
    long_line = "x = '" + "a" * (GENERATED_LINE_CHARS - 5) + "'"
    assert len(long_line) == GENERATED_LINE_CHARS + 1
    result = _parse("javascript", f"var a = 1;\n{long_line}\n".encode())
    assert skip_reason(result) == SKIP_GENERATED == "generated"
    assert "generated" in result.warnings
    assembled = assemble(result)
    root = _file_block(assembled)
    assert [b for b in assembled.blocks if nested_unit(b)] == []
    settings = ChunkSettings(target=30, maximum=50, minimum=0, overlap=0)
    with pytest.raises(ValueError, match="generated"):
        chunk_code(root, assembled.text, WORDS, settings)
    # A line of exactly the limit is not generated; the limit counts characters, not bytes.
    at_limit = "x = '" + "a" * (GENERATED_LINE_CHARS - 6) + "'"
    assert len(at_limit) == GENERATED_LINE_CHARS
    wide = "x = '" + "é" * (GENERATED_LINE_CHARS - 6) + "'"
    for line in (at_limit, wide):
        result = _parse("javascript", f"var a = 1;\n{line}\n".encode())
        assert skip_reason(result) is None
        assert "generated" not in result.warnings
    # Only the code parser's verdict skips: another result is never skipped as generated.
    assert skip_reason(ParseResult(blocks=(), text=long_line)) is None


# --- ING-246: a missing grammar falls back with a notice, nothing downloaded -----------------


def test_missing_grammar_falls_back_with_notice__ING_246(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[object] = []

    def refuse(*args: object, **kwargs: object) -> None:
        attempts.append(args)
        raise AssertionError("a network call was attempted")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setitem(sys.modules, "tree_sitter_python", None)  # the grammar cannot import
    drafts, assembled, result = _chunk(PY_CLASS.encode("utf-8"), target=2, maximum=50)
    assert attempts == []
    assert missing_grammars(result) == ("python",)
    assert "grammar_missing=python" in result.warnings
    message = grammar_notice_message("python")
    assert "python" in message and f"[{GRAMMAR_EXTRA}]" in message and GRAMMAR_EXTRA == "codepack"
    root = _file_block(assembled)
    assert root.native["grammar"] == "missing"
    assert [b for b in assembled.blocks if nested_unit(b)] == []
    # The fallback: blank-line packing, no symbol.
    assert drafts and all(d.placement.symbol_path is None for d in drafts)
    assert drafts[0].text == "import os"
    # Another grammar still loads.
    assert missing_grammars(_parse("go", b"package p\nfunc F() {}\n")) == ()


def test_notice_only_for_missing_grammars__ING_246() -> None:
    result = _parse("python", b"x = 1\n")
    assert missing_grammars(result) == ()
    other = replace(result, warnings=("decode_replaced=1",))
    assert missing_grammars(other) == ()


# Per language: a function whose body holds statements of three lines and six words each.
WHOLE: dict[str, tuple[str, str, str]] = {
    "python": ("def outer():\n", "    if a{i}:\n        b = 1\n        c = 2\n", ""),
    "go": ("func outer() {\n", "\tif a{i} {\n\t\tb = 1\n\t}\n", "}\n"),
    "rust": ("fn outer() {\n", "    if a{i} {\n        b(1); c(2);\n    }\n", "}\n"),
    "kotlin": ("fun outer() {\n", "  if (a{i}) {\n    b = 1\n  }\n", "}\n"),
    "javascript": ("function outer() {\n", "  if (a{i}) {\n    b = 1;\n  }\n", "}\n"),
}


@pytest.mark.parametrize("language", sorted(WHOLE))
def test_members_of_a_split_body_stay_whole__ING_240(language: str) -> None:
    # A function above the maximum is split by its statements (step 4): each statement that fits
    # stays whole, where packing its lines would cut statements apart.
    head, statement, tail = WHOLE[language]
    statements = [statement.replace("{i}", str(i)) for i in range(8)]
    words = WORDS.count(statements[0])
    source = head + "".join(statements) + tail
    drafts, assembled, result = _chunk(source.encode("utf-8"), language, target=10, maximum=20)
    assert result.warnings == ()
    text = assembled.text
    _check_spans(drafts, text)
    assert 10 < 2 * words and words <= 10  # one statement per chunk, but lines would pack more
    for i, item in enumerate(statements):
        start = text.index(item.strip())
        end = start + len(item.strip())
        holders = [d for d in drafts if d.char_start <= start and end <= d.char_end]
        assert len(holders) == 1, (i, [d.text for d in drafts])
    assert all(d.placement.symbol_path == "outer" for d in drafts)
