"""Code chunking (M1 P2 Task 22; spec 03 section 12, ING-240 to ING-246, ING-113; spec 01
DAT-103, DAT-010).

Each test parses a fixture with the code parser in this process, assembles it, builds the
version's `PlacementIndex` in the source encoding and chunks the file block with `chunk_code`.
Sizes are counted with a tokenizer that counts whitespace-separated words, so they add up by
hand. No tokenizer file is read and nothing is downloaded.
"""

from __future__ import annotations

import codecs
import json
import socket
import sys
import tracemalloc
from dataclasses import replace
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import Assembled, assemble
from retrellysrag.ingest.blocks import Block, ParseResult, to_json
from retrellysrag.ingest.codechunk import (
    GENERATED_LINE_CHARS,
    GRAMMAR_EXTRA,
    GRAMMAR_MISSING_CODE,
    SKIP_GENERATED,
    SYNTAX_MAX_BYTES,
    UNIT_STATEMENT,
    UnitRow,
    chunk_code,
    expand_units,
    grammar_notice,
    grammar_notice_message,
    missing_grammars,
    nested_unit,
    skip_reason,
    source_encoding,
    unit_table,
)
from retrellysrag.ingest.drafts import ChunkDraft, ChunkSettings, PlacementIndex
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers import code as code_parser
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import catalog
from tests.ingest.parsers.test_code import GRAMMAR_FIXTURES


class Words:
    """A sizing tokenizer that counts whitespace-separated words."""

    tokenizer_id = "words"

    def count(self, text: str) -> int:
        return len(text.split())


WORDS = Words()


def _parse(language: str, data: bytes) -> ParseResult:
    options = ParseOptions()
    if f"code:{language}" in FORMATS:
        return expand_units(parser_for(f"code:{language}", options).parse(data, options))
    return expand_units(code_parser.create_parser(f"code:{language}").parse(data, options))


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


# Root text a grammar places under no unit (U18-F6): a Java `;` before the first member, and Ruby
# data after `__END__`, which tree-sitter puts under no node.
UNCOVERED: dict[str, tuple[str, str]] = {
    "java_leading_semicolon": ("java", ";\nclass A {\n  int x;\n  void m() { x = 1; }\n}\n"),
    "ruby_end_data": ("ruby", "def f\n  1\nend\n__END__\ndata here\nmore data\n"),
}
COVERAGE_CASES = {
    **{f"fixture_{k}": (k, v[0]) for k, v in GRAMMAR_FIXTURES.items()},
    **{f"chunking_{k}": (k, _grammar_fixture(k)[0]) for k in SMALL},
    **UNCOVERED,
}


@pytest.mark.parametrize("case", sorted(COVERAGE_CASES))
def test_syntax_units_leave_no_text_uncovered__ING_240(case: str) -> None:
    """Every character of the text that is not whitespace lies in a root unit and in exactly one
    chunk, whatever the target: the root units tile the text (U18-F6; DAT-010, section 11)."""
    language, source = COVERAGE_CASES[case]
    for target, maximum in ((1, 2), (3, 5), (100, 200)):
        drafts, assembled, _ = _chunk(
            source.encode("utf-8"), language, target=target, maximum=maximum
        )
        text = assembled.text
        _check_spans(drafts, text)
        units = [b for b in assembled.blocks if nested_unit(b)]
        assert units, case
        roots = [
            b
            for b in units
            if not any(
                o is not b and o.char_start <= b.char_start and b.char_end <= o.char_end
                for o in units
            )
        ]
        in_root = [False] * len(text)
        for b in roots:
            for k in range(b.char_start, b.char_end):
                in_root[k] = True
        in_chunk = [0] * len(text)
        for d in drafts:
            for k in range(d.char_start, d.char_end):
                in_chunk[k] += 1
        for k, ch in enumerate(text):
            if not ch.isspace():
                assert in_root[k], (case, k, text[max(0, k - 10) : k + 10])
                assert in_chunk[k] == 1, (case, target, k, text[max(0, k - 10) : k + 10])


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
    if case == "utf16_bom_crlf":  # U18-F3: a statement split inside, every break two units
        return codecs.BOM_UTF16_LE + PY.replace("\n", "\r\n").encode("utf-16-le"), "utf-16-le"
    raise AssertionError(case)


@pytest.mark.parametrize("case", ["utf8_bom_crlf", "latin1", "utf16_bom", "utf16_bom_crlf"])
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


def _exact_or_none(drafts: list[ChunkDraft], data: bytes, codec: str, bom: int) -> int:
    """Each draft's byte range is None or slices the original bytes to its text; the number of
    drafts with a range."""
    exact = 0
    for d in drafts:
        p = d.placement
        assert (p.byte_start is None) == (p.byte_end is None), d.text
        if p.byte_start is None or p.byte_end is None:
            continue
        assert bom <= p.byte_start <= p.byte_end <= len(data), d.text
        original = data[p.byte_start : p.byte_end].decode(codec, errors="replace")
        assert original.replace("\r\n", "\n").replace("\r", "\n") == d.text, (d.text, original)
        exact += 1
    return exact


def _table_source(rows: int, head: str = "") -> str:
    body = "".join(f"    {i}, {i}, {i},\n" for i in range(rows))
    tail = "]\n\n\ndef g():\n    return 2\n"
    return f"{head}import os\n\n\ndef f():\n    return 1\n\n\nTABLE = [\n{body}{tail}"


@pytest.mark.parametrize("case", ["stray_byte_crlf", "utf16_mixed_endings", "no_grammar_no_index"])
def test_byte_ranges_exact_or_null_never_wrong__ING_113(case: str) -> None:
    """A chunk's byte range is exact or None, never wrong (ING-113, DAT-103; U18-F2).

    `stray_byte_crlf`: a UTF-8 file with one stray byte early (one U+FFFD, ING-104) and two
    `\r\n` late; no codec round-trips, so nothing inside the file is mapped.
    `utf16_mixed_endings`: UTF-16 LE with a byte-order mark and line breaks alternating `\r\n`
    and `\n`; a statement cut inside, whose breaks are neither all one width nor all the other,
    gets no range, and the edges of units stay exact. `no_grammar_no_index`: the stray-byte file
    in a language with no grammar, chunked with no index (`chunk_code` builds its own)."""
    if case == "no_grammar_no_index":
        paragraphs = [f"PARA-{i}. MOVE {i} TO X.\nDISPLAY X." for i in range(8)]
        text = "* Café crème, résumé: a \udcff stray byte.\n\n" + "\n\n".join(paragraphs) + "\n"
        data = text.encode("utf-8", errors="surrogateescape")
        data = data.replace(b"DISPLAY X.\n\nPARA-7", b"DISPLAY X.\r\n\r\nPARA-7")
        assert data.count(b"\r\n") == 2
        result = _parse("cobol", data)
        assembled = assemble(result)
        root = _file_block(assembled)
        assert root.native["encoding"] is None and root.native["units"] == 0
        settings = ChunkSettings(target=6, maximum=20, minimum=0, overlap=0)
        drafts = chunk_code(root, assembled.text, WORDS, settings)
        assert len(drafts) > 4
        _check_spans(drafts, assembled.text)
        _exact_or_none(drafts, data, "utf-8", 0)
        return
    if case == "stray_byte_crlf":
        source = _table_source(40, head="# Café crème, résumé: a \udcff stray byte.\n")
        data = source.encode("utf-8", errors="surrogateescape")
        data = data.replace(b"return 1\n", b"return 1\r\n")
        data = data.replace(b"return 2\n", b"return 2\r\n")
        assert data.count(b"\r\n") == 2 and b"\xff" in data
        drafts, assembled, _ = _chunk(data, target=3, maximum=6)
        assert "\ufffd" in assembled.text and _file_block(assembled).native["encoding"] is None
        _check_spans(drafts, assembled.text)
        assert len(drafts) > 8
        _exact_or_none(drafts, data, "utf-8", 0)
        return
    for rows in range(36, 46):
        text = _table_source(rows)
        lines = text.split("\n")
        mixed = "".join(
            line + ("\r\n" if i % 2 == 0 else "\n") for i, line in enumerate(lines[:-1])
        )
        data = codecs.BOM_UTF16_LE + mixed.encode("utf-16-le")
        drafts, assembled, _ = _chunk(data, target=3, maximum=6)
        assert assembled.text == text
        _check_spans(drafts, assembled.text)
        assert [d for d in drafts if d.text.startswith(f"{rows // 2}, ")], rows  # cut inside
        assert _exact_or_none(drafts, data, "utf-16-le", 2) >= 2, rows  # the units' edges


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


def test_code_block_without_a_tree_is_trimmed__ING_243() -> None:
    """A code block with no tree whose range holds blank lines around the code (a fenced block,
    a notebook cell) gives one chunk of the code alone, no whitespace at its edges (DAT-010;
    U18-F8 K16)."""
    code = "\n\n  x = 1\ny = 2\n\n"
    text = "Intro.\n" + code + "Outro."
    start = len("Intro.\n")
    block = Block(
        "code", code, char_start=start, char_end=start + len(code), code_language="python"
    )
    paragraph = Block("paragraph", "Intro.", char_start=0, char_end=6)
    index = PlacementIndex(Assembled(text, (paragraph, block)))
    settings = ChunkSettings(target=3, maximum=12, minimum=0, overlap=0)
    drafts = chunk_code(block, text, WORDS, settings, index=index)
    assert [d.text for d in drafts] == ["x = 1\ny = 2"]
    _check_spans(drafts, text)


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


def test_missing_grammar_notice_carries_the_catalogue_code__ING_246(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The run's notice for a missing grammar has the code `ING_GRAMMAR_MISSING`, registered in
    the catalogue as a notice, and a message that names the language and the `[codepack]` extra
    (ING-246, ING-352, CH-139)."""
    monkeypatch.setitem(sys.modules, "tree_sitter_python", None)
    _, _, result = _chunk(PY_CLASS.encode("utf-8"), target=2, maximum=50)
    (language,) = missing_grammars(result)
    notice = grammar_notice(language)
    assert GRAMMAR_MISSING_CODE == "ING_GRAMMAR_MISSING" and notice.code == GRAMMAR_MISSING_CODE
    assert catalog()["ING_GRAMMAR_MISSING"].kind == "notice"
    assert notice.message == grammar_notice_message("python")
    assert "python" in notice.message and "[codepack]" in notice.message
    assert notice.to_wire() == {"code": "ING_GRAMMAR_MISSING", "message": notice.message}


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


# --- ING-103: the wire form of the unit blocks (U18-F1) --------------------------------------


def _wire(source: str = PY, data: bytes | None = None) -> ParseResult:
    """The parser's own answer, before the parent rebuilds its unit blocks."""
    options = ParseOptions()
    raw = source.encode("utf-8") if data is None else data
    return parser_for("code:python", options).parse(raw, options)


def test_unit_blocks_cross_as_a_table_and_are_rebuilt__ING_103() -> None:
    """The parser sends no unit block and no unit text: the file block's `unit_table` holds the
    units, and `expand_units` rebuilds them after the file block, the table taken out."""
    wire = _wire()
    (root,) = wire.blocks
    table = root.native["unit_table"]
    assert isinstance(table, dict) and not any(
        isinstance(v, str) and "\n" in v for v in table.values()
    )
    full = expand_units(wire)
    units = [b for b in full.blocks if nested_unit(b)]
    assert full.blocks[0].native == {k: v for k, v in root.native.items() if k != "unit_table"}
    assert len(units) == root.native["units"] == len(table["kind"])
    data = PY.encode("utf-8")
    for b in units:
        assert b.text == (full.text or "")[b.char_start : b.char_end]
        assert data[b.byte_start : b.byte_end].decode("utf-8") == b.text
    assert {"Café", "Café.prix", "résumé"} <= {b.symbol_path for b in units}
    assert expand_units(full) == full  # a result with no table is left as it is
    # Without byte ranges (no codec round-trips), the table says so and the units have none.
    stray = expand_units(_wire(data=PY.encode("utf-8").replace(b"# A module.", b"# A \xff.")))
    assert all(b.byte_start is None for b in stray.blocks if nested_unit(b))


def _broken(change: str) -> ParseResult:
    wire = _wire()
    (root,) = wire.blocks
    table = dict(root.native["unit_table"])  # type: ignore[arg-type]
    native = dict(root.native)
    n = len(table["kind"])
    if change == "missing_field":
        del table["symbols"]
    elif change == "unknown_kind":  # the definitions stay, so only the letter is wrong
        table["kind"] = table["kind"].replace("s", "x")
    elif change == "boolean_start":
        table["start"] = [True] * n
    elif change == "short_column":
        table["length"] = table["length"][:-1]
    elif change == "outside_file":  # with no byte range, so only the offsets are wrong
        table["start"] = [*table["start"][:-1], 10**6]
        table["byte_shift"] = table["byte_extra"] = None
    elif change == "symbol_index":
        table["symbol"] = [len(table["symbols"]) + 1] * n
    elif change == "signature_outside":
        table["signature"] = [0, 10**6] * table["kind"].count("d")
    elif change == "bytes_outside":
        table["byte_shift"] = [10**6] * n
    elif change == "bytes_without_file_range":
        return replace(wire, blocks=(replace(root, byte_start=None, byte_end=None),))
    elif change == "unit_count":
        native["units"] = n + 1
    elif change == "no_text":
        return replace(wire, text=None)
    native["unit_table"] = table
    return replace(wire, blocks=(replace(root, native=native),))


@pytest.mark.parametrize(
    "change",
    [
        "missing_field",
        "unknown_kind",
        "boolean_start",
        "short_column",
        "outside_file",
        "symbol_index",
        "signature_outside",
        "bytes_outside",
        "bytes_without_file_range",
        "unit_count",
        "no_text",
    ],
)
def test_unit_table_of_the_wrong_shape_is_refused__ING_103(change: str) -> None:
    """A table a child could send that does not describe units inside its file block is refused
    with `ValueError`, which the pool answers `malformed_answer`."""
    with pytest.raises(ValueError, match="unit_table"):
        expand_units(_broken(change))


def test_a_broken_unit_table_is_a_malformed_answer__ING_103() -> None:
    """The pool rebuilds the units while it decodes the child's answer, so a table of the wrong
    shape fails as the answer's own `ValueError` (`malformed_answer`), and a good one arrives
    with its unit blocks."""
    from retrellysrag.ingest import parse_pool

    def body(result: ParseResult) -> bytes:
        return json.dumps({"ok": True, "result": to_json(result)}).encode("utf-8")

    got = parse_pool._decode_answer(body(_wire()))
    assert isinstance(got, ParseResult)
    assert len([b for b in got.blocks if nested_unit(b)]) == got.blocks[0].native["units"]
    with pytest.raises(ValueError, match="unit_table"):
        parse_pool._decode_answer(body(_broken("outside_file")))


def _shifted_wire(prefix: str = "ab\n") -> ParseResult:
    """`_wire()` with a paragraph before the code file, so the file block starts at
    `len(prefix)`, not 0, and no byte ranges (the offsets alone are checked)."""
    wire = _wire()
    (root,) = wire.blocks
    shift = len(prefix)
    table = dict(root.native["unit_table"])  # type: ignore[arg-type]
    table["start"] = [table["start"][0] + shift, *table["start"][1:]]
    table["byte_shift"] = table["byte_extra"] = None
    native = {**root.native, "unit_table": table}
    paragraph = Block("paragraph", prefix.strip(), char_start=0, char_end=len(prefix.strip()))
    code = replace(
        root,
        char_start=(root.char_start or 0) + shift,
        char_end=(root.char_end or 0) + shift,
        native=native,
    )
    return replace(wire, text=prefix + (wire.text or ""), blocks=(paragraph, code))


def test_unit_and_byte_starts_before_the_file_block_are_refused__ING_103() -> None:
    """A unit that starts before its file block (the file block not at 0), and a unit whose
    byte range starts before the file block's, are refused as `ValueError` (U18-R4 faults (a)
    and (p))."""
    good = expand_units(_shifted_wire())
    units = [b for b in good.blocks if nested_unit(b)]
    assert units and min(b.char_start or 0 for b in units) >= 3
    for b in units:
        assert b.text == (good.text or "")[b.char_start : b.char_end]
    early = _shifted_wire()
    code = early.blocks[1]
    table = dict(code.native["unit_table"])  # type: ignore[arg-type]
    table["start"] = [table["start"][0] - 1, *table["start"][1:]]  # every unit one earlier
    early = replace(
        early, blocks=(early.blocks[0], replace(code, native={**code.native, "unit_table": table}))
    )
    with pytest.raises(ValueError, match="outside the file block"):
        expand_units(early)
    wire = _wire()
    (root,) = wire.blocks
    assert root.byte_start == 0
    table = dict(root.native["unit_table"])  # type: ignore[arg-type]
    table["byte_shift"] = [table["byte_shift"][0] - 1, *table["byte_shift"][1:]]
    bytes_early = replace(
        wire, blocks=(replace(root, native={**root.native, "unit_table": table}),)
    )
    with pytest.raises(ValueError, match="byte range outside"):
        expand_units(bytes_early)


def test_inline_runner_rebuilds_the_unit_blocks_as_the_pool_does__ING_103(tmp_path: Path) -> None:
    """`InlineParseRunner` gives a parsed code file its unit blocks, the same result the pool's
    decoding of the child's answer gives (U18-R4 fault (s))."""
    from retrellysrag.ingest import parse_pool

    path = tmp_path / "m.py"
    path.write_bytes(PY.encode("utf-8"))
    inline = parse_pool.InlineParseRunner().parse("code:python", path, ParseOptions())
    units = [b for b in inline.blocks if nested_unit(b)]
    assert units and len(units) == inline.blocks[0].native["units"]
    assert all("unit_table" not in b.native for b in inline.blocks)
    body = json.dumps({"ok": True, "result": to_json(_wire())}).encode("utf-8")
    assert inline == parse_pool._decode_answer(body)


# --- ING-103: a unit table that does not nest is refused (U18-R2) ----------------------------


def _synthetic(text: str, rows: list[UnitRow]) -> ParseResult:
    """A code file block over `text` whose `unit_table` holds `rows`, no byte ranges."""
    native = {
        "language": "python",
        "encoding": None,
        "units": len(rows),
        "error_fraction": 0.0,
        "grammar": "ok",
        "generated": False,
        "unit_table": unit_table(rows),
    }
    block = Block(
        "code", text, char_start=0, char_end=len(text), code_language="python", native=native
    )
    return ParseResult(blocks=(block,), text=text)


def _statement(start: int, end: int) -> UnitRow:
    return UnitRow(UNIT_STATEMENT, start, end, None, None, None, None)


def _nested(depth: int, size: int = 4) -> tuple[str, list[UnitRow]]:
    """`depth` units each inside the one before, every one `size` characters shorter."""
    text = "x" * (2 * size * depth + 2)
    return text, [_statement(size * i, len(text) - size * i) for i in range(depth)]


@pytest.mark.parametrize("change", ["crossing", "out_of_order", "too_deep", "whole_file_repeated"])
def test_unit_table_that_does_not_nest_is_refused__ING_103(change: str) -> None:
    """The units must form a forest, as the parser writes them: siblings in order and not
    overlapping, each unit inside its parent, at most `MAX_NESTING` + 1 deep. Any other table
    is refused as `ValueError` (the pool's `malformed_answer`), so the unit texts rebuilt are
    at most `MAX_NESTING` + 1 times the file (U18-R2)."""
    text = "a" * 100
    if change == "crossing":  # the second starts inside the first and ends after it
        rows = [_statement(0, 50), _statement(40, 60)]
    elif change == "out_of_order":  # a sibling before the one already placed
        rows = [_statement(50, 60), _statement(10, 20)]
    elif change == "too_deep":
        text, rows = _nested(code_parser.MAX_NESTING + 2)
    else:  # the same whole-file unit again and again
        rows = [_statement(0, len(text))] * (code_parser.MAX_NESTING + 2)
    with pytest.raises(ValueError, match="unit_table"):
        expand_units(_synthetic(text, rows))


def test_units_that_nest_within_the_bound_are_accepted__ING_103() -> None:
    """The bound is the parser's own: `MAX_NESTING` + 1 levels nest (siblings that touch, a
    child equal to its parent), and the rebuilt blocks are the table's ranges."""
    text, rows = _nested(code_parser.MAX_NESTING + 1)
    text += "zz"
    rows = [*rows, _statement(len(text) - 2, len(text))]  # a root sibling after the first
    rows[1] = replace(rows[1], start=rows[0].start, end=rows[0].end)  # a child equal to it
    got = expand_units(_synthetic(text, rows))
    units = [b for b in got.blocks if nested_unit(b)]
    assert [(b.char_start, b.char_end) for b in units] == [(r.start, r.end) for r in rows]
    touching = [_statement(0, 10), _statement(10, 20), _statement(20, 20)]
    assert len(expand_units(_synthetic("b" * 20, touching)).blocks) == 4


def test_a_table_of_repeated_whole_file_units_fails_before_any_text_is_built__ING_103() -> None:
    """The review's probe: a 100 KB file and 2,000 units each the whole file but one character
    (about 30 KB of table) is refused before any unit text is copied, with a traced peak of a
    few times the answer, not 2,000 copies of the file; 3,000 nested units (60 KB of text)
    likewise, before `chunk_code` could spend quadratic time on them (U18-R2)."""
    from retrellysrag.ingest import parse_pool

    text = ("y = 1\n" * 17_000)[:100_000]
    wide = _synthetic(text, [_statement(0, len(text) - 1)] * 2000)
    deep_text, deep_rows = _nested(3000, size=10)
    deep = _synthetic(deep_text, deep_rows)
    for probe in (wide, deep):
        body = json.dumps({"ok": True, "result": to_json(probe)}).encode("utf-8")
        tracemalloc.start()
        try:
            with pytest.raises(ValueError, match="unit_table"):
                parse_pool._decode_answer(body)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 20 * len(body), (peak, len(body))


# --- ING-113: byte ranges are counted over the unmasked text (U18-R3) ------------------------

# Seven line breaks inside `CONF` and seven non-ASCII characters in the masked password: the
# masked text is as many UTF-8 bytes shorter as a CRLF file of the statement would be longer.
MASKED_PY = (
    "import os\n\n\nCONF = {\n    'password': 'äöüßéàç12',\n"
    + "".join(f"    'k{i}': {i},\n" for i in range(5))
    + "}\n\n\ndef g():\n    return 2\n"
)
MASKED_COBOL = (
    "IDENTIFICATION DIVISION.\nPASSWORD: äöüßéàç12\n"
    + "".join(f"MOVE {i} TO X{i}.\n" for i in range(5))
    + "STOP RUN."
)


def _secret_mask(text: str) -> str:
    from retrellysrag.security.secrets import load_rules, mask, scan

    return mask(text, scan(text, load_rules()))


def test_byte_ranges_exact_after_masking__ING_113() -> None:
    """The version's `PlacementIndex` is built from the unmasked assembled text and the chunks
    cut the masked text: every byte range is exact or None and slices the original bytes to the
    unmasked text at the chunk's span (U18-R3). With no index, `chunk_code` has only the masked
    text and maps no byte inside the block, never a wrong one."""
    data = MASKED_PY.encode("utf-8")
    result = _parse("python", data)
    assembled = assemble(result)
    masked = _secret_mask(assembled.text)
    assert "äöüßéàç12" in assembled.text and "äöüßéàç12" not in masked
    assert len(masked) == len(assembled.text)
    conf = next(b for b in assembled.blocks if nested_unit(b) and b.text.startswith("CONF"))
    shrink = len(assembled.text.encode()) - len(masked.encode())
    assert shrink == conf.text.count("\n") == 7  # the probe's premise
    index = PlacementIndex(assembled, encoding=source_encoding(assembled.blocks))
    settings = ChunkSettings(target=2, maximum=3, minimum=0, overlap=0)
    drafts = chunk_code(_file_block(assembled), masked, WORDS, settings, index=index)
    assert len(drafts) > 6
    for d in drafts:
        p = d.placement
        assert p.byte_start is not None and p.byte_end is not None, d.text
        original = assembled.text[d.char_start : d.char_end]
        assert data[p.byte_start : p.byte_end].decode("utf-8") == original, d.text
    # No grammar, so no unit and no version index needed: the masked text alone.
    data = MASKED_COBOL.encode("utf-8")
    assembled = assemble(_parse("cobol", data))
    root = _file_block(assembled)
    masked = _secret_mask(assembled.text)
    assert len(assembled.text.encode()) - len(masked.encode()) == root.text.count("\n") == 7
    small = ChunkSettings(target=2, maximum=4, minimum=0, overlap=0)
    drafts = chunk_code(root, masked, WORDS, small)
    assert len(drafts) > 4
    for d in drafts:
        p = d.placement
        if p.byte_start is None or p.byte_end is None:
            assert p.byte_start is None and p.byte_end is None
            continue
        original = assembled.text[d.char_start : d.char_end]
        assert data[p.byte_start : p.byte_end].decode("utf-8") == original, d.text


def test_code_file_over_the_syntax_bound_is_chunked_by_the_fallback__ING_243() -> None:
    """A file over `SYNTAX_MAX_BYTES` has no units, so it is chunked by ING-243's fallback: runs
    of non-blank lines packed to the target, every chunk an exact span with no symbol path."""
    para = "def f(x):\n    return x + 1\n\n"
    data = (para * (SYNTAX_MAX_BYTES // len(para) + 1)).encode()
    assert len(data) > SYNTAX_MAX_BYTES
    drafts, assembled, result = _chunk(data, target=200, maximum=400)
    assert _file_block(assembled).native["units"] == 0
    assert drafts and all(d.placement.symbol_path is None for d in drafts)
    assert all(d.index_header == "src/m.py" for d in drafts)
    _check_spans(drafts, assembled.text)
