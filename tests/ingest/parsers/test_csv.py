"""The CSV and TSV parser (M1 P2 Task 20; spec 03 section 8.3 "CSV, TSV", ING-103, ING-140,
ING-141; spec 01 DAT-126, section 7.2).

One table per file; each record is one `table` block holding the file's own text for it (a
record that a quoted field spreads over several lines is one block), so the extracted text is the
file's (DAT-126) and a record's lines are the file's. The first record is the header. The first
block carries the cell grid.
"""

from __future__ import annotations

import json

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import ParseResult, TableGrid, from_json, to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for


def _parse(data: str | bytes) -> ParseResult:
    raw = data.encode() if isinstance(data, str) else data
    options = ParseOptions()
    result = parser_for("csv", options).parse(raw, options)
    assert from_json(to_json(result)) == result
    # The parse child writes UTF-8 without escapes (`parse_child._encode`): every text encodes.
    json.dumps(to_json(result), ensure_ascii=False).encode("utf-8")
    done = assemble(result)
    assert done.text == result.text
    return result


def _grid(result: ParseResult) -> TableGrid:
    grid = result.blocks[0].table
    assert grid is not None
    return grid


def _rows(grid: TableGrid) -> list[list[str]]:
    out: list[list[str]] = [[] for _ in range(grid.rows)]
    for cell in sorted(grid.cells, key=lambda c: (c.row, c.column)):
        out[cell.row].append(cell.text)
    return out


CSV = 'name,qty,note\nA,1,"x, y"\nB,2,\n\nC,3,"two\nlines"\n'


def test_csv_one_table_records_and_native_rows__ING_140() -> None:
    result = _parse(CSV)
    assert result.text == CSV  # DAT-126: the file's text
    assert [(b.kind, b.text) for b in result.blocks] == [
        ("table", "name,qty,note"),
        ("table", 'A,1,"x, y"'),
        ("table", "B,2,"),
        ("table", 'C,3,"two\nlines"'),  # a record may span lines: one block
    ]
    assert {b.table_id for b in result.blocks} == {"t1"}  # one table
    assert [b.native["row_range"] for b in result.blocks] == [[1, 1], [2, 2], [3, 3], [4, 4]]
    for block in result.blocks:
        assert block.native["columns"] == ["name", "qty", "note"]
        assert result.text[block.char_start : block.char_end] == block.text  # type: ignore[index]
        assert block.heading_path is None and block.source_kind == "native_structure"
    # The cell grid (ING-140) is on the first block: fields unquoted, the header row flagged.
    assert [b.table is not None for b in result.blocks] == [True, False, False, False]
    grid = _grid(result)
    assert (grid.rows, grid.columns, grid.header_rows) == (4, 3, 1)
    assert _rows(grid) == [
        ["name", "qty", "note"],
        ["A", "1", "x, y"],
        ["B", "2", ""],
        ["C", "3", "two\nlines"],
    ]
    assert [c.is_header for c in grid.cells if c.column == 0] == [True, False, False, False]
    assert all(c.row_span == 1 and c.col_span == 1 for c in grid.cells)
    assert result.capabilities == {"has_char_offsets", "has_tables"}
    assert result.warnings == () and result.parse_status == "ok"
    done = assemble(result)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(1, 1), (2, 2), (3, 3), (5, 6)]


def test_csv_header_only_and_blank_lines__ING_140() -> None:
    only = _parse("a,b\n")
    assert [b.text for b in only.blocks] == ["a,b"] and _grid(only).rows == 1
    blank = _parse("\n  \na,b\n\n \t \n1,2\n\n")
    assert [b.text for b in blank.blocks] == ["a,b", "1,2"]
    assert [b.native["row_range"] for b in blank.blocks] == [[1, 1], [2, 2]]
    assert blank.text == "\n  \na,b\n\n \t \n1,2\n\n"
    whitespace = _parse(" \n\t\n")
    assert whitespace.blocks == () and whitespace.text == " \n\t\n"


def test_tsv_and_other_delimiters_are_detected__ING_140() -> None:
    tsv = _parse("id\tname, full\tqty\n1\tAda, Lovelace\t2\n")
    assert _rows(_grid(tsv)) == [["id", "name, full", "qty"], ["1", "Ada, Lovelace", "2"]]
    assert tsv.blocks[0].native["columns"] == ["id", "name, full", "qty"]
    semi = _parse("a;b;c\n1,5;2;3\n")
    assert _rows(_grid(semi)) == [["a", "b", "c"], ["1,5", "2", "3"]]
    pipe = _parse("a|b\n1|2\n")
    assert _rows(_grid(pipe)) == [["a", "b"], ["1", "2"]]
    # A delimiter inside quotes does not choose the delimiter.
    quoted = _parse('"a;b";"c;d"\n"1;2";"3;4"\n')
    assert _rows(_grid(quoted)) == [["a;b", "c;d"], ["1;2", "3;4"]]
    # One column, or no delimiter at all: the comma, one field per record.
    single = _parse("name\nAda\nBo\n")
    assert _rows(_grid(single)) == [["name"], ["Ada"], ["Bo"]]


def test_csv_text_and_lines_are_the_files__DAT_126() -> None:
    result = _parse(b'\xef\xbb\xbfa,b\r\n1,"x\r\ny"\r2,3\r\n')
    assert result.text == 'a,b\n1,"x\ny"\n2,3\n'
    assert [b.text for b in result.blocks] == ["a,b", '1,"x\ny"', "2,3"]
    assert _rows(_grid(result))[1] == ["1", "x\ny"]
    done = assemble(result)
    assert [(b.line_start, b.line_end) for b in done.blocks] == [(1, 1), (2, 3), (4, 4)]


def test_csv_ragged_rows_are_kept_and_counted__ING_103() -> None:
    result = _parse("a,b,c\n1,2\n3,4,5,6\n7,8,9\n")
    assert result.warnings == ("csv_ragged_rows=2",)
    grid = _grid(result)
    # The grid is as wide as the widest record; a short record has the cells it has, a long one
    # the cells past the header: nothing is made up (DAT-003).
    assert (grid.rows, grid.columns) == (4, 4)
    assert _rows(grid) == [["a", "b", "c"], ["1", "2"], ["3", "4", "5", "6"], ["7", "8", "9"]]
    assert [b.text for b in result.blocks] == ["a,b,c", "1,2", "3,4,5,6", "7,8,9"]
    assert result.blocks[1].native["columns"] == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("data", "why"),
    [
        ('a,b\n"x,1\ny,2\n', "an unterminated quote"),
        ('a,b\n"x"y,2\n', "text after a closing quote"),
        ("a,b\n" + "x" * 140_000 + ",2\n", "a field over the library's size limit"),
    ],
)
def test_malformed_csv_falls_back_to_paragraphs__ING_103(data: str, why: str) -> None:
    """The library refuses these files (a real `csv.Error`); the file is still text, so it is read
    as plain text paragraphs, with a warning, and never fails the document."""
    result = _parse(data)
    assert result.warnings == ("csv_not_parsed",), why
    assert result.text == data
    assert result.blocks and {b.kind for b in result.blocks} == {"paragraph"}
    assert all(b.table_id is None and b.table is None for b in result.blocks)
    assert "has_tables" not in result.capabilities and "has_char_offsets" in result.capabilities


def test_unlisted_library_error_is_not_swallowed__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only `csv.Error` means a file the library refuses; any other error keeps its type."""
    import csv

    class Unexpected(RuntimeError):
        pass

    def boom(*args: object, **kwargs: object) -> object:
        raise Unexpected("unlisted")

    monkeypatch.setattr(csv, "reader", boom)
    with pytest.raises(Unexpected):
        _parse("a,b\n1,2\n")


def test_csv_decoding_counts_replaced_sequences__ING_104() -> None:
    result = _parse(b"a,b\n1,caf\xc3\xa9 caf\xc3\xa9 \xff\n")
    assert result.warnings == ("decode_replaced=1",)
    assert _rows(_grid(result))[1] == [
        "1",
        "caf" + chr(0xE9) + " caf" + chr(0xE9) + " " + chr(0xFFFD),
    ]


def test_csv_does_not_change_the_field_size_limit__ING_103() -> None:
    """The library's limit is process-wide state; the parser reads it and never sets it."""
    import csv

    before = csv.field_size_limit()
    _parse("a,b\n1,2\n")
    assert csv.field_size_limit() == before


def test_csv_records_in_document_order_with_offsets__ING_110() -> None:
    result = _parse(CSV)
    starts = [b.char_start for b in result.blocks]
    assert starts == sorted(starts) and len(set(starts)) == len(starts)
