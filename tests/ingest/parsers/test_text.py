"""The plain-text parser (M1 P2 Task 15; spec 03 section 8.3 "Plain text, logs", ING-110,
ING-111; spec 01 DAT-126)."""

from __future__ import annotations

import codecs

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for


def _parse(data: bytes):  # type: ignore[no-untyped-def]
    return parser_for("text", ParseOptions()).parse(data, ParseOptions())


def test_plain_text_paragraph_offsets__ING_110() -> None:
    parser = parser_for("text", ParseOptions())
    assert parser.name == "text" and parser.version
    data = b"First line\nsecond line\n\n\nThird para\n   \t\nlast\n"
    result = parser.parse(data, ParseOptions())
    assert result.text == data.decode()
    assert [b.text for b in result.blocks] == ["First line\nsecond line", "Third para", "last"]
    assert {b.kind for b in result.blocks} == {"paragraph"}
    for b in result.blocks:
        assert result.text[b.char_start : b.char_end] == b.text  # type: ignore[index]
        assert b.source_kind == "native_structure"
    # Lines are the file's (ING-111): the assembler keeps the parser's text and offsets.
    done = assemble(result)
    assert done.text == result.text
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(1, 2), (5, 5), (7, 7)]
    assert "has_char_offsets" in result.capabilities
    assert result.parse_status == "ok" and result.warnings == ()


def test_plain_text_keeps_file_text_with_newline_endings__ING_111__DAT_126() -> None:
    raw = "one\r\ntwo\rthree\n\r\nfour"
    result = _parse(codecs.BOM_UTF8 + raw.encode())
    # The BOM is dropped; `\r\n` and `\r` become `\n`; nothing else changes.
    assert result.text == "one\ntwo\nthree\n\nfour"
    assert [b.text for b in result.blocks] == ["one\ntwo\nthree", "four"]
    done = assemble(result)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(1, 3), (5, 5)]
    # Whitespace inside and around lines is the file's.
    spaced = _parse(b"  indented\ttab  \n\n trailing ")
    assert spaced.text == "  indented\ttab  \n\n trailing "
    assert [b.text for b in spaced.blocks] == ["  indented\ttab  ", " trailing "]


def test_plain_text_empty_whitespace_and_replacements__ING_104__ING_110() -> None:
    empty = _parse(b"")
    assert (empty.text, empty.blocks, empty.parse_status) == ("", (), "ok")
    blank = _parse(b" \n\t\n\n")
    assert blank.text == " \n\t\n\n" and blank.blocks == ()
    assert assemble(blank).line_count == 3
    # Undecodable bytes become U+FFFD and the count is reported (ING-104).
    bad = _parse(codecs.BOM_UTF8 + b"a\xffb")
    assert bad.text == "a\ufffdb"
    assert bad.warnings == ("decode_replaced=1",)
