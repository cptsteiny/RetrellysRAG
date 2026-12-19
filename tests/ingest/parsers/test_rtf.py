"""The RTF parser (M1 P2 Task 20; spec 03 section 8.3 "RTF", ING-103, ING-104, ING-110, ING-111;
spec 01 DAT-126).

`striprtf` gives plain text; paragraphs are split at blank lines and carry offsets into that text
and nothing else (the format has no page, region or heading). A file that is not RTF is a parse
failure; a file whose groups do not balance is still read, with a warning.
"""

from __future__ import annotations

import json

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import ParseResult, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError

U = "\\" + "u"  # a backslash and `u`, kept apart so no tool reads the pair as an escape


def _doc(*body: str) -> bytes:
    head = (
        "{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0 Arial;}}\r\n"
        "{\\info{\\title Hidden Title}{\\author Hidden Author}}\r\n"
    )
    return (head + "".join(body) + "}").encode("ascii")


def _parse(data: bytes) -> ParseResult:
    options = ParseOptions()
    result = parser_for("rtf", options).parse(data, options)
    assert from_json(to_json(result)) == result
    # The parse child writes UTF-8 without escapes (`parse_child._encode`): every text encodes.
    json.dumps(to_json(result), ensure_ascii=False).encode("utf-8")
    return result


def _fails(data: bytes) -> RagError:
    with pytest.raises(RagError) as caught:
        _parse(data)
    assert caught.value.code == "ING_PARSE_FAILED"
    return caught.value


def _cause(error: RagError) -> object:
    assert error.detail is not None
    return error.detail["cause"]


def test_rtf_paragraphs_offsets_only__DAT_126() -> None:
    data = _doc(
        "\\pard First paragraph line one.\\line line two.\\par\r\n",
        "\\pard Caf\\'e9 and euro " + U + "8364? done.\\par\r\n",
        "\\par\r\n",
        "\\pard Second {\\b bold} paragraph.\\par\r\n",
    )
    result = _parse(data)
    assert result.text == (
        "First paragraph line one.\nline two.\nCaf\u00e9 and euro \u20ac done.\n\n"
        "Second bold paragraph.\n"
    )
    assert [(b.kind, b.text) for b in result.blocks] == [
        ("paragraph", "First paragraph line one.\nline two.\nCaf\u00e9 and euro \u20ac done."),
        ("paragraph", "Second bold paragraph."),
    ]
    for b in result.blocks:
        assert result.text[b.char_start : b.char_end] == b.text  # type: ignore[index]
        assert b.source_kind == "native_structure" and b.page_start is None and not b.regions
    # Offsets only: no page, region, heading or table capability (spec 01 section 7.2).
    assert result.capabilities == {"has_char_offsets"}
    assert result.capabilities == FORMATS["rtf"].capabilities
    assert result.warnings == () and result.parse_status == "ok"
    done = assemble(result)  # the text is one the assembler accepts: `\n` only (DAT-101)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(1, 3), (5, 5)]
    # Destinations are not text: the font table and the info group are never read.
    assert "Arial" not in result.text and "Hidden" not in result.text
    # DAT-003: the format's title and author are not among ING-170's sources, so none is given.
    assert result.title is None and result.author is None and result.date_candidates == ()


def test_rtf_text_has_no_carriage_return_and_is_deterministic__DAT_101__ING_105() -> None:
    data = _doc("one\\par\r\ntwo\\par\r\n")
    first = _parse(data)
    assert first.text is not None and "\r" not in first.text
    assert to_json(first) == to_json(_parse(data))


def test_rtf_empty_body_gives_no_blocks__ING_110() -> None:
    result = _parse(_doc(""))
    assert result.text is not None and result.text.strip() == "" and result.blocks == ()


def test_not_rtf_is_a_parse_failure__ING_103() -> None:
    for data in (b"plain text, not rtf", b"", b"%PDF-1.4 ...", b"{\\notrtf1 hello}"):
        assert _cause(_fails(data)) == "not_rtf", data
    # Leading white space and a byte-order mark before the header are tolerated.
    assert _parse(b"\xef\xbb\xbf  \r\n{\\rtf1 ok\\par}").blocks


def test_rtf_with_unbalanced_groups_is_read_with_a_warning__ING_103() -> None:
    missing_close = _parse(b"{\\rtf1 {\\b bold text\\par second}")
    assert missing_close.text is not None and "bold text" in missing_close.text
    assert missing_close.warnings == ("rtf_unbalanced_groups",)
    # A group closed twice and one opened later are not balanced by their number alone.
    extra_close = _parse(b"{\\rtf1 kept}}{\\b x")
    assert extra_close.text is not None and "kept" in extra_close.text
    assert extra_close.warnings == ("rtf_unbalanced_groups",)
    # An escaped brace is a character, not a group.
    balanced = _parse(b"{\\rtf1 a \\{ literal {\\b x}\\par}")
    assert balanced.warnings == ()
    assert _parse(b"{\\rtf1 a \\} literal\\par}").warnings == ()


def test_rtf_binary_run_does_not_count_braces__ING_103() -> None:
    """`\\binN` is followed by N raw bytes that may hold braces; they are not groups."""
    # (what `striprtf` reads of the binary data is its own: the check is of the groups.)
    data = b"{\\rtf1 before {\\*\\pict\\bin3 }}}} text\\par}"
    result = _parse(data)
    assert result.warnings == ()
    assert result.text is not None and "before" in result.text


def test_rtf_negative_binary_length_does_not_hang__ING_103() -> None:
    """`\\bin-20` asks to step back over the text: the group check never steps back, so it ends
    (U17-F5 e). Run in a thread so a hang fails the test instead of holding the run."""
    import threading

    from retrellysrag.ingest.parsers import rtf

    answer: list[bool] = []
    worker = threading.Thread(
        target=lambda: answer.append(rtf._balanced("{\\rtf1 \\bin-20 x}")), daemon=True
    )
    worker.start()
    worker.join(timeout=10)
    assert answer == [True]
    assert _parse(b"{\\rtf1 \\bin-20 x\\par}").text is not None


def test_rtf_long_control_word_parameter_is_read__ING_103() -> None:
    """A control word's parameter is at most 10 digits, as `striprtf` reads it: a `\\bin` with
    5,000 digits is read, never a `ValueError` past Python's integer-string limit (U17-F14)."""
    result = _parse(("{\\rtf1 a\\bin" + "9" * 5000 + " b}").encode())
    assert result.text is not None and result.text.startswith("a")


FLAG = "hidden_text_dropped"


def test_rtf_hidden_text_is_dropped_and_counted__ING_095() -> None:
    """Owner, U17-F12 option A: text formatted hidden (`\\v`, ended by `\\v0`, `\\plain` or the
    end of its group) is dropped, each hidden run that held text counted once in
    `hidden_dropped=<n>`, and the paragraph that lost it (or, for a paragraph that vanished
    whole, the paragraphs before and after) flagged `native.flags`. Hidden formatting inside a
    destination the library drops (a style sheet, `\\*`) is not counted."""
    data = _doc(
        "{\\stylesheet{\\cs15\\v STYLE-NAME;}}",
        "Para one {\\v HIDE-A} tail\\par\\par ",
        "{\\v HIDE-B}\\par\\par ",
        "Para three {\\vertalc VERT-SHOWN}\\par\\par ",
        "Para four \\v HIDE-C\\v0  shown {\\v\\plain PLAIN-SHOWN}\\par\\par ",
        "{\\*\\v DEST-HIDDEN}Clean end\\par",
    )
    result = _parse(data)
    assert result.text is not None
    for marker in ("HIDE-A", "HIDE-B", "HIDE-C", "STYLE-NAME", "DEST-HIDDEN"):
        assert marker not in result.text, marker
    assert "VERT-SHOWN" in result.text and "PLAIN-SHOWN" in result.text
    assert "hidden_dropped=3" in result.warnings
    flags = [(b.text.split()[1], b.native.get("flags")) for b in result.blocks]
    assert flags == [
        ("one", [FLAG]),
        ("three", [FLAG]),  # after the paragraph that vanished
        ("four", [FLAG]),
        ("end", None),
    ]
    done = assemble(result)
    assert done.text == result.text
    plain = _parse(_doc("Nothing hidden\\par"))
    assert not any(w.startswith("hidden_dropped") for w in plain.warnings)
    assert all("flags" not in b.native for b in plain.blocks)


def test_rtf_bin_data_is_skipped_in_hidden_and_visible_text__ING_095() -> None:
    """U17-R8: the N bytes after `\\binN` are data, not groups, in the hidden-text walk as in
    the balance check: a brace among them neither ends a hidden group early nor leaves a
    picture group open, so hidden text after a picture stays hidden. Inside hidden text the data
    is dropped with the run (U17-S3), and `bin` matches in lower case only."""
    in_hidden = b"{\\rtf1 A {\\v {\\pict\\bin1 }} SECRET-ONE} B\\par}"
    result = _parse(in_hidden)
    assert result.text is not None and "SECRET-ONE" not in result.text
    assert "hidden_dropped=1" in result.warnings
    after_visible = b"{\\rtf1 A {\\pict\\bin1 {}{\\v SECRET-TWO} B\\par}"
    result = _parse(after_visible)
    assert result.text is not None and "SECRET-TWO" not in result.text
    assert "hidden_dropped=1" in result.warnings
    data_in_hidden = b"{\\rtf1 A {\\v \\bin1 } SECRET-THREE} B\\par}"
    result = _parse(data_in_hidden)
    assert result.text is not None and "SECRET-THREE" not in result.text
    assert "hidden_dropped=1" in result.warnings
    # U17-S3: the data of a `\\binN` inside hidden text is dropped and counted with the run,
    # never handed to the library to print; a run of nothing but data is counted too.
    data_is_hidden = b"{\\rtf1 A {\\v\\bin6 SECRET} B\\par}"
    result = _parse(data_is_hidden)
    assert result.text is not None and "SECRET" not in result.text
    assert "hidden_dropped=1" in result.warnings
    assert [b.native.get("flags") for b in result.blocks] == [[FLAG]]
    # RTF's control words are case-sensitive: `\\BIN1` is an unknown word, so its `}` closes
    # the hidden group and the text after it is read, as `_balanced` and the library read it.
    upper = b"{\\rtf1 A {\\v\\BIN1 } SECRET B\\par}"
    result = _parse(upper)
    assert result.text is not None and "SECRET B" in result.text
    assert result.warnings == ()


def test_rtf_hidden_text_marks_survive_a_file_holding_private_use_characters__ING_095() -> None:
    """The mark of a hidden run is a private-use character the file does not hold: a file that
    holds every one of the Basic Multilingual Plane's still has its paragraphs flagged, and its
    own characters are kept."""
    held = "".join(chr(c) for c in range(0xE000, 0xF900))
    data = ("{\\rtf1 " + held + "\\par\\par Shown {\\v HIDE} end\\par}").encode()
    result = _parse(data)
    assert result.text is not None and held in result.text and "HIDE" not in result.text
    assert "hidden_dropped=1" in result.warnings
    assert [b.native.get("flags") for b in result.blocks] == [None, [FLAG]]


def test_rtf_decoding_counts_replaced_sequences__ING_104() -> None:
    # A double-byte code page given an incomplete lead byte: the library replaces it.
    result = _parse(b"{\\rtf1\\ansi\\ansicpg932 a\\'81 b\\par}")
    assert result.text is not None and "\ufffd" in result.text
    assert result.warnings == ("decode_replaced=1",)
    # Raw bytes of the file itself decode as every text format does (BOM, UTF-8).
    raw = _parse(b"\xef\xbb\xbf{\\rtf1 caf\xc3\xa9\\par}")
    assert raw.text == "caf\u00e9\n"
    # A U+FFFD the file holds is text and is not counted.
    held = _parse("{\\rtf1 x\ufffdy\\par}".encode())
    assert held.text == "x\ufffdy\n" and held.warnings == ()


def test_rtf_library_value_error_is_a_parse_failure__ING_103() -> None:
    """`striprtf` raises `ValueError` for a code point outside Unicode (a real input)."""
    error = _fails(("{\\rtf1 a " + U + "99999999 b}").encode())
    assert _cause(error) == "malformed_rtf"


def test_unlisted_library_error_is_not_swallowed__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """The classifier maps an allow-list of what the library raises for a damaged file; any other
    error keeps its own type (the parse child then answers `ING_PARSE_FAILED`)."""
    import striprtf.striprtf as library

    class Unexpected(RuntimeError):
        pass

    def boom(*args: object, **kwargs: object) -> str:
        raise Unexpected("unlisted")

    monkeypatch.setattr(library, "rtf_to_text", boom)
    with pytest.raises(Unexpected):
        _parse(_doc("x"))


def test_rtf_hex_escaped_line_breaks_become_newlines__DAT_101() -> None:
    """`\\'0d` and `\\'0a` are characters the library writes as is; the text keeps only `\\n`."""
    result = _parse(b"{\\rtf1 a\\'0d\\'0ab\\'0dc\\par}")
    assert result.text == "a\nb\nc\n"
    assert [b.text for b in result.blocks] == ["a\nb\nc"]


def test_rtf_flagged_paragraph_is_charged_once__ING_103() -> None:
    """Owner, U17-S1: a paragraph flagged after it was made (`blocks.superseded`) is charged to
    the parse's output budget once: a file of 2,000 short paragraphs that each lost hidden text
    parses under a budget a little over its answer's size, where holding each paragraph and its
    flagged copy at once would pass it."""
    from retrellysrag.ingest import blocks

    data = ("{\\rtf1 " + "p {\\v h} x\\par\\par " * 2000 + "}").encode()
    result = _parse(data)
    assert [b.native.get("flags") for b in result.blocks] == [[FLAG]] * 2000
    size = blocks.json_size(result)
    options = ParseOptions()
    with blocks.output_budget(size * 5 // 4) as budget:
        again = parser_for("rtf", options).parse(data, options)
        assert budget.used == blocks.json_size(again) == size
