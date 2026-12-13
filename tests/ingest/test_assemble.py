"""The assembler: extracted text, block offsets and line ranges (M1 P2 Task 15; spec 03
section 8.2, ING-110; spec 01 section 7.1, DAT-100, DAT-101, DAT-104, DAT-124)."""

from __future__ import annotations

import pytest

from retrellysrag.ingest.assemble import Assembled, assemble
from retrellysrag.ingest.blocks import Block, ParseResult, Region
from retrellysrag.storage.chunks import line_count_of


def _block(kind: str, text: str, **kw: object) -> Block:
    return Block(kind=kind, text=text, **kw)  # type: ignore[arg-type]


def _result(*blocks: Block, text: str | None = None) -> ParseResult:
    return ParseResult(blocks=tuple(blocks), text=text)


def _lines(done: Assembled) -> list[tuple[int | None, int | None]]:
    return [(b.line_start, b.line_end) for b in done.blocks]


def test_blocks_joined_by_blank_line_lists_and_rows_by_newline__ING_110() -> None:
    result = _result(
        _block("heading", "Title", level=1),
        _block("paragraph", "First paragraph."),
        _block("list_item", "one"),
        _block("list_item", "two"),
        _block("paragraph", "After the list."),
        _block("table", "| a | b |", table_id="t1"),
        _block("table", "| 1 | 2 |", table_id="t1"),
        _block("table", "| x |", table_id="t2"),
        _block("list_item", "alone"),
    )
    done = assemble(result)
    assert done.text == (
        "Title\n\nFirst paragraph.\n\none\ntwo\n\nAfter the list.\n\n"
        "| a | b |\n| 1 | 2 |\n\n| x |\n\nalone"
    )
    for b in done.blocks:
        assert done.text[b.char_start : b.char_end] == b.text  # type: ignore[misc]
    # Every line break is `\n` (DAT-101): a block's `\r\n` and `\r` become `\n`.
    crlf = assemble(_result(_block("paragraph", "a\r\nb\rc"), _block("paragraph", "d")))
    assert crlf.text == "a\nb\nc\n\nd"
    assert "\r" not in crlf.text
    assert crlf.blocks[0].text == "a\nb\nc"
    # An empty block adds no separator; it sits at the place where it was found.
    gap = assemble(
        _result(
            _block("paragraph", "x"), _block("figure", "", figure_id="f1"), _block("caption", "y")
        )
    )
    assert gap.text == "x\n\ny"
    assert (gap.blocks[1].char_start, gap.blocks[1].char_end) == (1, 1)
    # The parse result's other fields are untouched.
    assert done.blocks[0].level == 1 and done.blocks[5].table_id == "t1"


def test_table_blocks_without_table_id_are_not_rows_of_one_table__ING_110() -> None:
    """Only blocks of one table (the same `table_id`) are joined by `\n`; two table blocks with
    no `table_id` are two tables, a blank line apart (U6-F5 c)."""
    done = assemble(_result(_block("table", "| a |"), _block("table", "| b |")))
    assert done.text == "| a |\n\n| b |"
    mixed = assemble(_result(_block("table", "| a |", table_id="t1"), _block("table", "| b |")))
    assert mixed.text == "| a |\n\n| b |"


def _region(start: int, end: int, page: int = 1) -> Region:
    return Region(
        page=page,
        x0=0.0,
        y0=0.0,
        x1=1.0,
        y1=1.0,
        coord_origin="top_left",
        unit="pt",
        char_start=start,
        char_end=end,
    )


def test_region_ranges_follow_line_break_normalization__ING_110__ING_112() -> None:
    """A region's range covers the same characters of the block's text after the assembler
    turns `\r\n` and `\r` into `\n` (spec 03 section 8.2, `regions`; U6-F2)."""
    # After one `\r\n`.
    raw = "ab\r\ncd"
    done = assemble(_result(_block("paragraph", raw, regions=(_region(0, 2), _region(4, 6)))))
    block = done.blocks[0]
    assert block.text == "ab\ncd"
    assert [block.text[r.char_start : r.char_end] for r in block.regions] == ["ab", "cd"]  # type: ignore[misc]
    # After several, with a lone `\r` between them (it keeps its length), in a later block,
    # and a region that spans line breaks.
    raw = "one\r\ntwo\rthree\r\n\r\nfour five"
    words = {"one": (0, 3), "two": (5, 8), "three": (9, 14), "four": (18, 22), "five": (23, 27)}
    for word, (start, end) in words.items():
        assert raw[start:end] == word  # the ranges are right in the parser's text
    regions = (*(_region(s, e) for s, e in words.values()), _region(5, 22, page=2))
    assert raw[5:22] == "two\rthree\r\n\r\nfour"
    done = assemble(_result(_block("paragraph", "lead"), _block("paragraph", raw, regions=regions)))
    block = done.blocks[1]
    assert block.text == "one\ntwo\nthree\n\nfour five"
    covered = [block.text[r.char_start : r.char_end] for r in block.regions]  # type: ignore[misc]
    assert covered == [*words, "two\nthree\n\nfour"]
    # The region's other fields are kept; a region without a range keeps none.
    assert block.regions[5].page == 2
    open_region = Region(page=3, x0=0, y0=0, x1=1, y1=1, coord_origin="top_left", unit="pt")
    kept = assemble(_result(_block("paragraph", "a\r\nb", regions=(open_region,))))
    assert kept.blocks[0].regions == (open_region,)


def test_supplied_text_offsets_are_kept_and_checked__ING_110() -> None:
    text = "alpha\n\nbeta gamma\n"
    supplied = _result(
        _block("paragraph", "alpha", char_start=0, char_end=5),
        _block("paragraph", "beta gamma", char_start=7, char_end=17),
        text=text,
    )
    done = assemble(supplied)
    assert done.text == text
    assert [(b.char_start, b.char_end) for b in done.blocks] == [(0, 5), (7, 17)]
    # A block whose offsets do not hold its text, lie outside the text, or are missing, and a
    # supplied text with a line break other than `\n`, are refused.
    for bad in (
        _result(_block("paragraph", "alpha", char_start=1, char_end=6), text=text),
        _result(_block("paragraph", "", char_start=10, char_end=40), text=text),
        _result(_block("paragraph", "x", char_start=3, char_end=2), text=text),
        # Empty blocks outside the text, or with start after end: their slice is empty too, so
        # only the range check refuses them.
        _result(_block("paragraph", "", char_start=30, char_end=30), text=text),
        _result(_block("paragraph", "", char_start=5, char_end=4), text=text),
        _result(_block("paragraph", "alpha"), text=text),
        _result(_block("paragraph", "a", char_start=0, char_end=1), text="a\r\nb"),
        _result(_block("paragraph", "a", char_start=0, char_end=1), text="a\rb"),
    ):
        with pytest.raises(ValueError):
            assemble(bad)


def test_offsets_are_code_points__DAT_100() -> None:
    # Astral characters are one code point each, two UTF-16 units, four UTF-8 bytes.
    first, second = "\U0001f600 smile \U00010348", "e\u0301 and \U0001d11e clef"
    done = assemble(_result(_block("paragraph", first), _block("paragraph", second)))
    assert done.text == first + "\n\n" + second
    a, b = done.blocks
    assert (a.char_start, a.char_end) == (0, len(first)) == (0, 9)
    assert (b.char_start, b.char_end) == (11, 11 + len(second))
    for blk in done.blocks:
        assert done.text[blk.char_start : blk.char_end] == blk.text  # type: ignore[misc]
    # The same holds for offsets a parser supplies.
    text = "\U0001f600\n\U0001f601 x"
    supplied = assemble(
        _result(
            _block("paragraph", "\U0001f600", char_start=0, char_end=1),
            _block("paragraph", "\U0001f601 x", char_start=2, char_end=5),
            text=text,
        )
    )
    assert [(blk.char_start, blk.char_end) for blk in supplied.blocks] == [(0, 1), (2, 5)]


def test_lines_one_based_inclusive_with_only_newline__DAT_101() -> None:
    done = assemble(
        _result(
            _block("paragraph", "one\ntwo"),
            _block("list_item", "three"),
            _block("list_item", "four\nfive"),
            _block("paragraph", "six"),
        )
    )
    assert done.text == "one\ntwo\n\nthree\nfour\nfive\n\nsix"
    assert _lines(done) == [(1, 2), (4, 4), (5, 6), (8, 8)]
    # Only `\n` breaks a line: a vertical tab, form feed, U+2028 and U+0085 do not.
    others = "a\u000bb\u000cc\u2028d\u0085e"
    single = assemble(_result(_block("paragraph", others), _block("paragraph", "z")))
    assert single.text == others + "\n\nz"
    assert _lines(single) == [(1, 1), (3, 3)]
    # A block that ends with the text's final `\n` ends on the line that `\n` closes.
    supplied = assemble(
        _result(
            _block("paragraph", "a\n", char_start=0, char_end=2),
            _block("paragraph", "b\n", char_start=2, char_end=4),
            text="a\nb\n",
        )
    )
    assert _lines(supplied) == [(1, 1), (2, 2)]


@pytest.mark.parametrize(
    ("text", "count"), [("", 0), ("a", 1), ("a\nb", 2), ("a\nb\n", 2), ("\n", 1)]
)
def test_line_count_follows_dat_104_rule__DAT_104(text: str, count: int) -> None:
    blocks = (_block("paragraph", text, char_start=0, char_end=len(text)),)
    done = assemble(ParseResult(blocks=blocks, text=text))
    assert done.line_count == line_count_of(text) == count
    # No block names a line past the text's last line; the empty text has none to name.
    for b in done.blocks:
        if count == 0:
            assert (b.line_start, b.line_end) == (None, None)
        else:
            assert 1 <= b.line_start <= b.line_end <= count  # type: ignore[operator]
    # An empty block after a final `\n` names the last line, not one past it.
    tail = assemble(
        _result(
            _block("paragraph", "a\n", char_start=0, char_end=2),
            _block("figure", "", char_start=2, char_end=2),
            text="a\n",
        )
    )
    assert _lines(tail) == [(1, 1), (1, 1)]
    assert tail.line_count == 1


def test_converted_format_lines_refer_to_extracted_text__DAT_124() -> None:
    # A converted format (a Word-like result with no `text`) whose native address names the
    # original's position: lines are counted in the extracted text the assembler builds.
    result = _result(
        _block("heading", "Report", level=1, native={"paragraph_index": 40}),
        _block("paragraph", "Line one\nline two", native={"paragraph_index": 57}),
        _block("paragraph", "Closing", native={"paragraph_index": 90}),
    )
    done = assemble(result)
    assert done.text == "Report\n\nLine one\nline two\n\nClosing"
    assert _lines(done) == [(1, 1), (3, 4), (6, 6)]
    assert [b.native for b in done.blocks] == [b.native for b in result.blocks]
    assert done.line_count == 6
