"""Tables (M1 P2 Task 23; spec 03 section 9.2, ING-131, ING-140 to ING-144; master MST-066;
spec 01 DAT-148).

Sizes are counted with a tokenizer that counts whitespace-separated words, so a pack adds up by
hand. Hand-made grids carry the cases the spec names; the Office, Markdown and CSV parsers supply
the three real shapes of a table's text (one line per row; one more line for a delimiter row;
one block per record). No tokenizer file is read and nothing is downloaded.
"""

from __future__ import annotations

import time
import tracemalloc
from collections.abc import Sequence
from typing import Any

import pytest

from retrellysrag.ingest.assemble import Assembled, assemble
from retrellysrag.ingest.blocks import Block, ParseResult, TableCell, TableGrid
from retrellysrag.ingest.drafts import ChunkDraft, ChunkSettings, PlacementDraft, TablePlan
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.ingest.tables import (
    TABLES_KEY,
    TableChunks,
    cell_range,
    chunk_table,
    column_names,
    serialize_rows,
    sheet_origin,
    summary_text,
    support_indexes,
    tables_enabled,
)
from retrellysrag.security.secrets import load_rules
from retrellysrag.security.secrets import mask as mask_secrets
from retrellysrag.security.secrets import scan as scan_secrets
from tests.support import office_builder as ob


class Words:
    """A sizing tokenizer that counts whitespace-separated words."""

    tokenizer_id = "words"

    def count(self, text: str) -> int:
        return len(text.split())


WORDS = Words()


def _keep(text: str) -> str:
    """The mask of a text that holds no secret."""
    return text


def _settings(
    target: int = 12, maximum: int = 20, minimum: int = 6, wide_columns: int = 12
) -> ChunkSettings:
    return ChunkSettings(
        target=target, maximum=maximum, minimum=minimum, overlap=0, wide_columns=wide_columns
    )


def _grid(
    rows: Sequence[Sequence[str]], header_rows: int = 1, caption: str | None = None
) -> TableGrid:
    cells = tuple(
        TableCell(row=r, column=c, text=text, is_header=r < header_rows)
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    )
    columns = max((len(r) for r in rows), default=0)
    return TableGrid(
        rows=len(rows), columns=columns, header_rows=header_rows, cells=cells, caption=caption
    )


def _office_table(grid: TableGrid, table_id: str = "t1", wide: int = 12) -> Block:
    """A table block as the Office parsers write one: `serialize_rows`, one line a row."""
    return Block(
        kind="table",
        text="\n".join(serialize_rows(grid, wide_columns=wide)),
        heading_path=("Data",),
        table_id=table_id,
        table=grid,
    )


def _chunk(
    done: Assembled,
    settings: ChunkSettings | None = None,
    *,
    table_id: str = "t1",
    summary_rows: int = 3,
) -> TableChunks:
    blocks = [b for b in done.blocks if b.table_id == table_id]
    return chunk_table(
        blocks,
        done.text,
        WORDS,
        settings or _settings(),
        mask=_keep,
        unmasked=done.text,
        summary_rows=summary_rows,
        section=2,
    )


def _body(n: int) -> list[list[str]]:
    return [[str(i), f"n{i}"] for i in range(1, n + 1)]


def _version(grid: TableGrid) -> Assembled:
    intro = Block(kind="paragraph", text="Intro paragraph.", heading_path=("Data",))
    return assemble(ParseResult(blocks=(intro, _office_table(grid))))


# --- ING-140: the cell grid is kept ---------------------------------------------------------------


def test_cell_grid_kept_as_structure__ING_140() -> None:
    """The plan carries every cell's row, column, spans, text, header flag and box, and the
    table's shape and caption; a CSV table's grid comes from the block that has it."""
    cells = (
        TableCell(0, 0, "Region", row_span=1, col_span=2, is_header=True, box=(1.0, 2.0, 3.0, 4.0)),
        TableCell(0, 2, "Total", is_header=True, box=(5.0, 2.0, 6.0, 4.0)),
        TableCell(1, 0, "North", row_span=2, box=(1.0, 4.0, 2.0, 8.0)),
        TableCell(1, 1, "a|b", box=None),
        TableCell(1, 2, "9"),
        TableCell(2, 1, "c"),
        TableCell(2, 2, "10"),
    )
    grid = TableGrid(rows=3, columns=3, header_rows=1, cells=cells, caption="Totals")
    done = assemble(ParseResult(blocks=(_office_table(grid),)))
    plan = _chunk(done).plan
    assert plan.table_id == "t1"
    assert (plan.grid.rows, plan.grid.columns, plan.grid.header_rows) == (3, 3, 1)
    assert plan.grid.caption == "Totals"
    got = {
        (c.row, c.column): (c.text, c.row_span, c.col_span, c.is_header, c.box)
        for c in plan.grid.cells
    }
    assert got == {
        (0, 0): ("Region", 1, 2, True, (1.0, 2.0, 3.0, 4.0)),
        (0, 2): ("Total", 1, 1, True, (5.0, 2.0, 6.0, 4.0)),
        (1, 0): ("North", 2, 1, False, (1.0, 4.0, 2.0, 8.0)),
        (1, 1): ("a|b", 1, 1, False, None),
        (1, 2): ("9", 1, 1, False, None),
        (2, 1): ("c", 1, 1, False, None),
        (2, 2): ("10", 1, 1, False, None),
    }
    # The stored grid is the canonical form: the serialized text is not parsed back into it.
    assert plan.grid == grid


def test_grid_taken_from_the_first_block_that_has_one__ING_140() -> None:
    """A table of records has its grid on the first record; the others carry none."""
    text = "id,name\n1,a\n2,b\n"
    grid = _grid([["id", "name"], ["1", "a"], ["2", "b"]])
    blocks = (
        Block(kind="table", text="id,name", char_start=0, char_end=7, table_id="t1", table=grid),
        Block(kind="table", text="1,a", char_start=8, char_end=11, table_id="t1"),
        Block(kind="table", text="2,b", char_start=12, char_end=15, table_id="t1"),
    )
    plan = chunk_table(blocks, text, WORDS, _settings(), mask=_keep, unmasked=text).plan
    assert plan.grid == grid and plan.table_id == "t1"


# --- ING-141: the serial form ---------------------------------------------------------------------


def test_row_serialization_pipe_and_wide__ING_141() -> None:
    """At most `wide_columns` columns use pipes, more use `name: value;`; merged cells repeat in
    every position they span; `|` is escaped and a line break becomes one space."""
    twelve = _grid([[f"h{i}" for i in range(12)], [f"v{i}" for i in range(12)]])
    assert serialize_rows(twelve, wide_columns=12) == [
        "| " + " | ".join(f"h{i}" for i in range(12)) + " |",
        "| " + " | ".join(f"v{i}" for i in range(12)) + " |",
    ]
    thirteen = _grid([[f"h{i}" for i in range(13)], [f"v{i}" for i in range(13)]])
    assert serialize_rows(thirteen, wide_columns=12) == [
        "; ".join(f"h{i}: h{i}" for i in range(13)),
        "; ".join(f"h{i}: v{i}" for i in range(13)),
    ]
    # The setting moves the boundary.
    assert serialize_rows(twelve, wide_columns=11)[1].startswith("h0: v0; h1: v1")
    assert serialize_rows(thirteen, wide_columns=13)[1].startswith("| v0 | v1")

    merged = TableGrid(
        rows=3,
        columns=3,
        header_rows=1,
        cells=(
            TableCell(0, 0, "Wide", col_span=2, is_header=True),
            TableCell(0, 2, "C", is_header=True),
            TableCell(1, 0, "Tall", row_span=2),
            TableCell(1, 1, "b1"),
            TableCell(1, 2, "c1"),
            TableCell(2, 1, "b2"),
            TableCell(2, 2, "c2"),
        ),
    )
    assert serialize_rows(merged, wide_columns=12) == [
        "| Wide | Wide | C |",
        "| Tall | b1 | c1 |",
        "| Tall | b2 | c2 |",
    ]
    assert serialize_rows(merged, wide_columns=2)[1] == "Wide: Tall; Wide: b1; C: c1"

    messy = _grid([["a", "b"], ["x|y", "two\nlines"], ["p\r\nq", "r s"]])
    assert serialize_rows(messy, wide_columns=12) == [
        "| a | b |",
        "| x\\|y | two lines |",
        "| p q | r s |",
    ]
    for line in serialize_rows(messy, wide_columns=1):  # a row is one line in the wide form too
        assert "\n" not in line and "\r" not in line


def test_every_line_break_in_a_cell_is_one_space__ING_141() -> None:
    """A row is one line whatever the cell holds: every character `str.splitlines` breaks at
    (vertical tab, form feed, the separators 0x1C to 0x1E, NEL, U+2028, U+2029) is one space
    (U18-F7 A)."""
    breaks = ["\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]
    grid = _grid([["h"] * len(breaks), [f"a{b}b" for b in breaks]])
    for wide in (12, 1):
        lines = serialize_rows(grid, wide_columns=wide)
        assert len(lines) == 2
        for line in lines:
            assert len(line.splitlines()) == 1, repr(line)
    assert serialize_rows(grid, wide_columns=12)[1] == "| " + " | ".join(["a b"] * 8) + " |"


def test_a_span_past_the_grid_edge_is_clipped__ING_141() -> None:
    """A merged cell whose spans run past the grid's edge fills the positions inside the grid
    only (U18-F7 C)."""
    grid = TableGrid(
        rows=2,
        columns=2,
        header_rows=1,
        cells=(
            TableCell(0, 0, "h1", is_header=True),
            TableCell(0, 1, "h2", is_header=True),
            TableCell(1, 0, "Tall", row_span=5),
            TableCell(1, 1, "Wide", col_span=4),
        ),
    )
    assert serialize_rows(grid, wide_columns=12) == ["| h1 | h2 |", "| Tall | Wide |"]


def test_wide_form_names_columns_by_the_last_header_row__ING_141() -> None:
    """A column is named by its cell in the last header row, else by its 1-based number; an
    empty header cell has its number too."""
    two_headers = _grid([["Group", "Group", "Group"], ["a", "", "c"], ["1", "2", "3"]], 2)
    assert column_names(two_headers) == ["a", "2", "c"]
    assert serialize_rows(two_headers, wide_columns=2)[2] == "a: 1; 2: 2; c: 3"
    none = _grid([["1", "2", "3"], ["4", "5", "6"]], header_rows=0)
    assert column_names(none) == ["1", "2", "3"]
    assert serialize_rows(none, wide_columns=2) == ["1: 1; 2: 2; 3: 3", "1: 4; 2: 5; 3: 6"]
    assert serialize_rows(_grid([], header_rows=0), wide_columns=12) == []


# --- ING-142: row-group chunks --------------------------------------------------------------------


def test_row_groups_pack_and_header_as_index_header__ING_142() -> None:
    """Consecutive rows pack up to the target without splitting a row; the first chunk starts at
    the header rows, every later one carries them as its index header, never in its text; the
    last small group is not merged into the one before (a table is not a run of text, step 9)."""
    grid = _grid([["id", "name"], *_body(8)])  # header and each row are five words
    done = _version(grid)
    result = _chunk(done, _settings(target=12, maximum=20, minimum=6))
    lines = serialize_rows(grid, wide_columns=12)
    texts = [d.text for d in result.drafts]
    assert texts == [
        "\n".join(lines[0:2]),
        "\n".join(lines[2:4]),
        "\n".join(lines[4:6]),
        "\n".join(lines[6:8]),
        lines[8],  # five words, below the minimum of 6, and still its own chunk
    ]
    header = lines[0]
    assert [d.index_header for d in result.drafts] == [None, header, header, header, header]
    for d in result.drafts[1:]:
        assert header not in d.text  # the header is in index text only
    assert header in texts[0]
    assert [d.placement.cell_range for d in result.drafts] == [
        "A1:B2",
        "A3:B4",
        "A5:B6",
        "A7:B8",
        "A9:B9",
    ]
    for d in result.drafts:
        assert d.placement.table_id == "t1" and d.block_type == "table"
        assert d.heading_path == ("Data",) and d.section == 2 and d.flags == ()
        assert done.text[d.char_start : d.char_end] == d.text  # DAT-010
        assert d.token_count == len(d.text.split()) <= 12
    # Whole rows only, in order, each once.
    assert "\n".join(texts) == "\n".join(lines)
    # Lines: the table follows the intro paragraph and a blank line.
    assert (result.drafts[0].placement.line_start, result.drafts[-1].placement.line_end) == (3, 11)


def test_two_header_rows_and_no_header_rows__ING_142() -> None:
    grid = _grid([["Group", "Group"], ["id", "name"], *_body(4)], header_rows=2)
    done = _version(grid)
    result = _chunk(done, _settings(target=15, maximum=30, minimum=0))
    lines = serialize_rows(grid, wide_columns=12)
    assert result.drafts[0].text == "\n".join(lines[0:3])  # both header rows lead the text
    assert result.drafts[0].index_header is None
    assert result.drafts[1].index_header == "\n".join(lines[0:2])
    assert result.drafts[1].placement.cell_range == "A4:B6"
    bare = _grid(_body(6), header_rows=0)
    chunks = _chunk(_version(bare), _settings(target=10, maximum=20, minimum=0)).drafts
    assert len(chunks) == 3 and all(d.index_header is None for d in chunks)


def test_row_groups_of_an_office_table_follow_the_parsed_text__ING_142() -> None:
    """A real `.docx` table: the chunks are made of the lines the parser wrote."""

    def fill(doc: Any) -> None:
        doc.add_heading("Data", 1)
        table = doc.add_table(rows=6, cols=2)
        for r, row in enumerate([["id", "name"], *_body(5)]):
            for c, text in enumerate(row):
                table.cell(r, c).text = text

    options = ParseOptions()
    done = assemble(parser_for("docx", options).parse(ob.docx_bytes(fill), options))
    result = _chunk(done, _settings(target=12, maximum=20, minimum=0))
    (block,) = [b for b in done.blocks if b.kind == "table"]
    assert block.table is not None
    assert "\n".join(d.text for d in result.drafts) == "\n".join(
        serialize_rows(block.table, wide_columns=12)
    )
    assert len(result.drafts) == 3
    assert result.drafts[1].index_header == "| id | name |"
    assert result.drafts[0].heading_path == ("Data",)


def test_markdown_delimiter_row_belongs_to_no_row__ING_142() -> None:
    """A Markdown table's lines are the file's, with the delimiter row under the header. It stays
    in the text of a chunk that spans it, is not in the index header and takes no row number."""
    source = "# Data\n\n| id | name |\n|----|------|\n" + "".join(
        f"| {i}  | n{i}   |\n" for i in range(1, 6)
    )
    options = ParseOptions()
    done = assemble(parser_for("markdown", options).parse(source.encode(), options))
    lines = source.splitlines()
    (block,) = [b for b in done.blocks if b.kind == "table"]
    assert block.table is not None and block.table.rows == 6
    result = _chunk(done, _settings(target=12, maximum=20, minimum=0))
    assert (
        [d.text for d in result.drafts]
        == [
            "\n".join(lines[2:5]),  # header, delimiter, first row: eleven words
            "\n".join(lines[5:7]),
            "\n".join(lines[7:9]),
        ]
    )
    assert result.drafts[0].text.splitlines()[1] == "|----|------|"
    assert [d.index_header for d in result.drafts] == [None, "| id | name |", "| id | name |"]
    assert [d.placement.cell_range for d in result.drafts] == ["A1:B2", "A3:B4", "A5:B6"]
    # Where the delimiter ends a chunk's start it is not in the later chunk: a chunk that holds
    # only the header and a long first row has the rows after it start at their own line.
    alone = _chunk(done, _settings(target=6, maximum=20, minimum=0))
    assert alone.drafts[0].text == lines[2]
    assert alone.drafts[1].text == lines[4]  # the delimiter row is in no chunk
    assert alone.drafts[1].placement.cell_range == "A2:B2"


def test_csv_records_are_the_rows__ING_142() -> None:
    """A CSV table is one block per record, a record may span lines, and its text is the file's
    own (DAT-126): chunks are runs of records, `native.row_range` is the rows they cover."""
    source = 'id,name\n1,a\n2,b\n3,"two\nlines"\n4,d\n'
    options = ParseOptions()
    done = assemble(parser_for("csv", options).parse(source.encode(), options))
    assert done.text == source
    result = _chunk(done, _settings(target=3, maximum=10, minimum=0))
    assert [d.text for d in result.drafts] == ["id,name\n1,a\n2,b", '3,"two\nlines"\n4,d']
    assert [d.index_header for d in result.drafts] == [None, "id,name"]
    assert [d.placement.cell_range for d in result.drafts] == ["A1:B3", "A4:B5"]
    assert [d.placement.native.get("row_range") for d in result.drafts] == [[1, 3], [4, 5]]
    assert [(d.placement.line_start, d.placement.line_end) for d in result.drafts] == [
        (1, 3),
        (4, 6),
    ]
    # One record spanning lines is a single row.
    assert result.plan.summary.splitlines()[0] == "Table: 5 rows, 2 columns."


def test_text_that_is_not_one_line_a_row_is_read_by_line__ING_142() -> None:
    """A table block whose lines do not match the grid is read line by line: the spans stay
    exact, a blank line is no row and `cell_range` counts the lines."""
    grid = _grid([["a", "b"]])
    block = Block(kind="table", text="  l1 x\nl2 x  \n  \nl3 x", table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    result = _chunk(done, _settings(target=4, maximum=10, minimum=0))
    assert [d.text for d in result.drafts] == ["l1 x\nl2 x", "l3 x"]
    assert [d.placement.cell_range for d in result.drafts] == ["A1:B2", "A4:B4"]


def test_markdown_aligned_delimiter_row_belongs_to_no_row__ING_142() -> None:
    """A delimiter row with alignment colons (`|:---|---:|`) is a delimiter row too: it takes no
    row number, so the rows after it keep theirs (U18-F7 B)."""
    source = "| id | name |\n|:---|-----:|\n" + "".join(f"| {i} | n{i} |\n" for i in range(1, 5))
    options = ParseOptions()
    done = assemble(parser_for("markdown", options).parse(source.encode(), options))
    (block,) = [b for b in done.blocks if b.kind == "table"]
    assert block.table is not None and block.table.rows == 5
    result = _chunk(done, _settings(target=5, maximum=10, minimum=0))
    lines = source.splitlines()
    assert [d.text for d in result.drafts] == [lines[0], *lines[2:]]
    assert [d.placement.cell_range for d in result.drafts] == [
        "A1:B1",
        "A2:B2",
        "A3:B3",
        "A4:B4",
        "A5:B5",
    ]
    assert [d.index_header for d in result.drafts][1:] == ["| id | name |"] * 4


def _xlsx_table_at(ref: str | None) -> bytes:
    """A sheet `Data` with a header and six rows of three columns starting at C5, a named table
    over them when `ref` is given."""
    from openpyxl.worksheet.table import Table

    def fill(wb: Any) -> None:
        sheet = wb.active
        sheet.title = "Data"
        rows = [["Name", "Qty", "Note"], *[[f"r{i}", i, f"n{i}"] for i in range(1, 7)]]
        for r, row in enumerate(rows, start=5):
            for c, value in enumerate(row, start=3):
                sheet.cell(row=r, column=c, value=value)
        if ref is not None:
            sheet.add_table(Table(displayName="Rows", ref=ref))

    return ob.xlsx_bytes(fill)


@pytest.mark.parametrize("named", [True, False])
def test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142(named: bool) -> None:
    """An Excel table's row groups name the sheet's own cells of the rows they cover, offset from
    the table's origin in `native.cell_range` (U18-F4): a table at C5:E11 gives C5:E6, C7:E8,
    ...; a table of another format keeps the table-relative form (the tests above)."""
    options = ParseOptions()
    data = _xlsx_table_at("C5:E11" if named else None)
    done = assemble(parser_for("xlsx", options).parse(data, options))
    (block,) = [b for b in done.blocks if b.kind == "table"]
    assert block.native["cell_range"] == "C5:E11" and block.native["sheet"] == "Data"
    result = _chunk(done, _settings(target=14, maximum=20, minimum=0))
    lines = done.text[block.char_start : block.char_end].splitlines()
    assert len(lines) == 7
    assert [d.text for d in result.drafts] == [
        "\n".join(lines[0:2]),
        "\n".join(lines[2:4]),
        "\n".join(lines[4:6]),
        lines[6],
    ]
    assert [d.placement.cell_range for d in result.drafts] == [
        "C5:E6",
        "C7:E8",
        "C9:E10",
        "C11:E11",
    ]
    assert {d.placement.native["cell_range"] for d in result.drafts} == {"C5:E11"}


def test_a_line_under_the_header_that_is_not_a_delimiter_is_a_row__ING_142() -> None:
    """One line more than the grid has rows is a delimiter row only when it looks like one."""
    grid = _grid([["id", "name"], ["1", "a"]])
    text = "| id | name |\n| 1 | a |\n| 2 | b |"  # three lines, two rows
    done = assemble(
        ParseResult(blocks=(Block(kind="table", text=text, table_id="t1", table=grid),))
    )
    result = _chunk(done, _settings(target=5, maximum=10, minimum=0))
    assert [d.text for d in result.drafts] == text.splitlines()
    assert [d.placement.cell_range for d in result.drafts] == ["A1:B1", "A2:B2", "A3:B3"]


def test_a_single_record_that_spans_lines_is_one_row__ING_142() -> None:
    """A CSV block with `native.row_range` is a record, whatever its lines."""
    source = '"a\nb",c\n'
    options = ParseOptions()
    done = assemble(parser_for("csv", options).parse(source.encode(), options))
    (block,) = done.blocks
    assert block.native["row_range"] == [1, 1] and block.table is not None
    result = _chunk(done, _settings(target=5, maximum=10, minimum=0))
    assert [d.text for d in result.drafts] == ['"a\nb",c']
    assert result.drafts[0].placement.cell_range == "A1:B1"


# --- ING-143: an oversize row ---------------------------------------------------------------------


def test_oversize_row_split_flagged__ING_143() -> None:
    """A row above the maximum is split by the oversize rule and its pieces are flagged
    `row_split`; the neighbouring row groups are not, and each piece carries the header rows. A row
    above the target but within the maximum stands alone and is not flagged."""
    big = " ".join(f"w{i}" for i in range(30))
    grid = _grid(
        [["id", "name"], ["1", "a"], ["2", big], ["3", " ".join(["mid", *["m"] * 12])], ["4", "b"]]
    )
    done = _version(grid)
    result = _chunk(done, _settings(target=12, maximum=20, minimum=0))
    drafts = result.drafts
    lines = serialize_rows(grid, wide_columns=12)
    assert drafts[0].text == "\n".join(lines[0:2]) and drafts[0].flags == ()
    pieces = [d for d in drafts if "row_split" in d.flags]
    assert len(pieces) >= 3
    assert all(d.flags == ("row_split",) for d in pieces)
    assert all(d.token_count <= 12 for d in pieces)
    assert [d.text for d in pieces][0].startswith("| 2 | w0")
    assert " ".join(d.text for d in pieces).replace("|", " ").split() == (
        ["2", *[f"w{i}" for i in range(30)]]
    )
    assert {d.placement.cell_range for d in pieces} == {"A3:B3"}
    assert all(d.index_header == lines[0] for d in pieces)
    index = drafts.index(pieces[-1])
    # The row of 17 words is above the target and within the maximum: whole, own chunk, no flag.
    mid = drafts[index + 1]
    assert mid.text == lines[3] and mid.flags == () and mid.token_count == 17
    assert mid.placement.cell_range == "A4:B4"
    assert drafts[index + 2].text == lines[4] and drafts[index + 2].flags == ()
    for d in drafts:
        assert done.text[d.char_start : d.char_end] == d.text


# --- ING-144 and MST-066: the summary -------------------------------------------------------------


def test_summary_text_fixed_and_deterministic__ING_144__MST_066() -> None:
    """The caption line; `Table: 5 rows, 3 columns.`; `Columns: a, b, c`; the first three body
    rows in ING-141's form. The same table gives the same text, built with no model."""
    rows = [
        ["Region", "Q1", "Q2"],
        ["North", "10", "12"],
        ["South", "8", "9"],
        ["East", "7", "7"],
        ["West", "6", "5"],
    ]
    grid = _grid(rows, caption="Quarterly sales")
    expected = (
        "Quarterly sales\n"
        "Table: 5 rows, 3 columns.\n"
        "Columns: Region, Q1, Q2\n"
        "| North | 10 | 12 |\n"
        "| South | 8 | 9 |\n"
        "| East | 7 | 7 |"
    )
    assert summary_text(grid, summary_rows=3, wide_columns=12) == expected
    again = _grid([list(r) for r in rows], caption="Quarterly sales")  # a new object, same table
    assert summary_text(again, summary_rows=3, wide_columns=12) == expected
    # The plan's summary is this text, with the settings' own wide-column limit.
    done = assemble(ParseResult(blocks=(_office_table(grid),)))
    assert _chunk(done).plan.summary == expected
    assert _chunk(done, summary_rows=1).plan.summary.splitlines()[-1] == "| North | 10 | 12 |"
    assert _chunk(done, _settings(wide_columns=2)).plan.summary.splitlines()[3] == (
        "Region: North; Q1: 10; Q2: 12"
    )


def test_summary_text_edge_cases__ING_144() -> None:
    grid = _grid([["a", "b"], ["1", "2"]])
    # No caption: no caption line. Rows are the grid's total, a header row included.
    assert summary_text(grid, summary_rows=3, wide_columns=12) == (
        "Table: 2 rows, 2 columns.\nColumns: a, b\n| 1 | 2 |"
    )
    # Fewer body rows than asked for: all of them. None asked for: none.
    assert summary_text(grid, summary_rows=0, wide_columns=12) == (
        "Table: 2 rows, 2 columns.\nColumns: a, b"
    )
    # A caption spread over lines is one line; a blank caption is none.
    broken = _grid([["a"], ["1"]], caption="Two\nlines ")
    assert summary_text(broken, summary_rows=1, wide_columns=12).splitlines()[0] == "Two lines"
    blank = summary_text(_grid([["a"], ["1"]], caption="  "), summary_rows=1, wide_columns=12)
    assert blank.startswith("Table: 2 rows, 1 columns.")
    # A table with no header rows names its columns by number; its first rows are body rows.
    bare = _grid([["x", "y"], ["z", "w"]], header_rows=0)
    assert summary_text(bare, summary_rows=1, wide_columns=12) == (
        "Table: 2 rows, 2 columns.\nColumns: 1, 2\n| x | y |"
    )
    # A changed cell changes the summary: it is not a constant.
    other = _grid([["a", "b"], ["1", "3"]])
    assert summary_text(other, summary_rows=3, wide_columns=12) != summary_text(
        grid, summary_rows=3, wide_columns=12
    )


def test_summary_body_rows_follow_every_header_row__ING_144() -> None:
    """With two header rows the summary's body rows start at the third row: a second header row
    is not a body row (U18-F7 D)."""
    grid = _grid([["Group", "Group"], ["id", "name"], ["1", "a"], ["2", "b"]], header_rows=2)
    assert summary_text(grid, summary_rows=3, wide_columns=12) == (
        "Table: 4 rows, 2 columns.\nColumns: id, name\n| 1 | a |\n| 2 | b |"
    )


def _ragged_csv(width: int, records: int) -> tuple[str, TableGrid, list[Block]]:
    """U17-F3's probe shape, as the CSV parser gives it: a header of one field, one record of
    `width + 1` fields, then `records` records of one field. The grid is (records + 2) x
    (width + 1) positions while the file holds about `width + 2 * records` bytes; only the
    fields that exist are cells."""
    lines = ["h", "," * width, *(str(i % 10) for i in range(records))]
    text = "\n".join(lines) + "\n"
    cells = [TableCell(0, 0, "h", is_header=True)]
    cells += [TableCell(1, c, "") for c in range(width + 1)]
    cells += [TableCell(2 + i, 0, str(i % 10)) for i in range(records)]
    grid = TableGrid(rows=len(lines), columns=width + 1, header_rows=1, cells=tuple(cells))
    blocks: list[Block] = []
    at = 0
    for n, line in enumerate(lines):
        blocks.append(
            Block(
                kind="table",
                text=line,
                char_start=at,
                char_end=at + len(line),
                table_id="t1",
                table=grid if n == 0 else None,
                native={"row_range": [n + 1, n + 1]},
            )
        )
        at += len(line) + 1
    return text, grid, blocks


@pytest.mark.serial
def test_ragged_csv_grid_is_bounded__ING_103__ING_144() -> None:
    """The summary and the row groups cost the cells the grid stores, not its rows times its
    widest row (U17-F3): the review's 12 KB probe (4,002 x 4,001 positions) gives its summary in
    under 1 s with a traced peak under 50 MB, and its chunks likewise."""
    text, grid, blocks = _ragged_csv(4000, 4000)
    assert 12_000 <= len(text.encode()) <= 12_100
    assert (grid.rows, grid.columns) == (4002, 4001)
    began = time.perf_counter()
    summary = summary_text(grid, summary_rows=3, wide_columns=12)
    took = time.perf_counter() - began
    assert took < 1.0, took
    lines = summary.splitlines()
    assert lines[0] == "Table: 4002 rows, 4001 columns."
    assert lines[1] == "Columns: h, " + ", ".join(str(c) for c in range(2, 4002))
    empty = [f"{c}: " for c in range(2, 4002)]
    assert lines[2] == "; ".join(["h: ", *empty])
    assert lines[3] == "; ".join(["h: 0", *empty])
    assert lines[4] == "; ".join(["h: 1", *empty])
    tracemalloc.start()
    try:
        summary_text(grid, summary_rows=3, wide_columns=12)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()
        began = time.perf_counter()
        result = chunk_table(
            blocks, text, WORDS, _settings(target=200, maximum=400), mask=_keep, unmasked=text
        )
        chunk_took = time.perf_counter() - began
        _, chunk_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 50 * 1024**2, peak
    assert chunk_peak < 50 * 1024**2, chunk_peak
    assert chunk_took < 2.0, chunk_took  # traced, so slower than the summary alone
    assert result.plan.summary == summary
    assert "".join(d.text for d in result.drafts).replace("\n", "") == text.replace("\n", "")


def _star_secret(text: str) -> str:
    return text.replace("s3cr3t-token", "*" * len("s3cr3t-token"))


def test_secrets_in_cells_and_caption_are_masked_in_summary_and_grid__ING_144() -> None:
    """`chunk_table` applies the caller's mask to every cell text and the caption before the
    summary and the plan's grid are built (U18-F5; ING-090, SEC-071): a secret in a cell and in
    the caption is in no chunk text, index header, summary or stored cell. The chunk texts come
    from the version's masked text, as the caller passes it."""
    secret = "s3cr3t-token"
    grid = _grid(
        [["key", secret], ["1", f"a {secret} b"], ["2", "c"], ["3", "d"]],
        caption=f"Keys {secret}",
    )
    done = _version(grid)
    masked = _star_secret(done.text)
    assert secret in done.text and secret not in masked
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    result = chunk_table(
        blocks,
        masked,
        WORDS,
        _settings(target=8, maximum=20, minimum=0),
        mask=_star_secret,
        unmasked=done.text,
    )
    assert len(result.drafts) >= 2
    for d in result.drafts:
        assert secret not in d.text and secret not in (d.index_header or "")
    assert secret not in result.plan.summary
    assert result.plan.summary.splitlines()[0] == "Keys " + "*" * len(secret)
    plan_grid = result.plan.grid
    assert plan_grid.caption is not None and secret not in plan_grid.caption
    assert all(secret not in c.text for c in plan_grid.cells)
    assert {(c.row, c.column) for c in plan_grid.cells} == {(c.row, c.column) for c in grid.cells}
    assert [c.text for c in plan_grid.cells if c.row == 1] == ["1", "a ************ b"]
    # The mask and the unmasked text are required: a call that forgets one fails instead of
    # storing clear text.
    with pytest.raises(TypeError):
        chunk_table(blocks, masked, WORDS, _settings(), unmasked=done.text)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        chunk_table(blocks, masked, WORDS, _settings(), mask=_star_secret)  # type: ignore[call-arg]


def _real_mask(text: str, settings: dict[str, object] | None = None) -> str:
    """The version's mask as Task 27 builds it: the rules in force, scanned on the whole text."""
    return mask_secrets(text, scan_secrets(text, load_rules(settings)))


TOKEN = "Qz7vK2mX9pL4wR8tY3nB6cF1"  # 24 random characters: a finding only beside a keyword
PASSWORD = "hunter2hunter2"  # a finding only as `password: <value>` on one line


def _context_case(case: str) -> tuple[TableGrid, str, dict[tuple[int, int], str]]:
    """A grid whose secret the real rules find only in its row's context, not in a cell alone;
    the secret; and the masked text of the cells that hold it, by (row, column)."""
    names = ["password", *(f"c{i}" for i in range(12))]
    if case == "narrow_key_value":  # `| api_key | <token> |`: the keyword is the next cell
        grid = _grid([["name", "value"], ["api_key", TOKEN], ["user", "ann"]])
        return grid, TOKEN, {(1, 1): "*" * 24}
    if case == "wide_assigned":  # `password: <value>; c0: v; ...`: the name is the header's
        grid = _grid([names, [PASSWORD, *("v" * 12)], ["x", *("w" * 12)]])
        return grid, PASSWORD, {(1, 0): "*" * 14}
    if case == "wide_header_keyword":  # `api_key: <token>; ...`: the keyword is the header cell
        grid = _grid([["api_key", *names[1:]], [TOKEN, *("v" * 12)], ["x", *("w" * 12)]])
        return grid, TOKEN, {(1, 0): "*" * 24}
    if case == "wide_name_is_the_secret":  # the header cell is the token, a body cell the key
        grid = _grid([[TOKEN, *names[1:]], ["x", "api_key", *("v" * 11)]])
        return grid, TOKEN, {(0, 0): "*" * 24}
    if case == "break_in_cell":  # `password:\r\n<value>` is one line once the break is a space
        grid = _grid([["k", "v"], ["a", f"password:\r\n{PASSWORD}"], ["b", "c"]])
        return grid, PASSWORD, {(1, 1): "password:\r\n" + "*" * 14}
    if case == "pipe_in_cell":  # `x\|y <token>`: the escaped pipe shifts the cell's offsets
        grid = _grid([["k", "v"], ["api_key", f"x|y {TOKEN}"], ["b", "c"]])
        return grid, TOKEN, {(1, 1): "x|y " + "*" * 24}
    assert case == "caption_break"  # the caption's summary line joins its two lines
    return _grid([["k", "v"], ["a", "b"]], caption=f"api_key:\n{TOKEN}"), TOKEN, {}


@pytest.mark.parametrize(
    "case",
    [
        "narrow_key_value",
        "wide_assigned",
        "wide_header_keyword",
        "wide_name_is_the_secret",
        "break_in_cell",
        "pipe_in_cell",
        "caption_break",
    ],
)
def test_cell_secrets_masked_in_their_row_context__ING_144__SEC_071(case: str) -> None:
    """A secret the real rules (`security.secrets.scan` and `mask`) find in a row's text, but
    not in its cell alone, is in clear in no chunk text, index header, summary, stored cell or
    caption (U18-R1; ING-090, SEC-071, ING-140, ING-144): each cell takes its mask from the
    masked text where it sits (a header cell also as its column's name on every wide row), the
    caption is masked alone and as its summary line, and the finished summary is masked again.
    Only the secret's own characters are starred."""
    grid, secret, starred = _context_case(case)
    assert _real_mask(secret) == secret  # alone, it is no finding
    for cell in grid.cells:
        assert _real_mask(cell.text) == cell.text
    done = _version(grid)
    masked = _real_mask(done.text)
    if case != "caption_break":  # the Office block holds the rows; the text mask finds it there
        assert masked.count(secret) < done.text.count(secret)
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    result = chunk_table(
        blocks,
        masked,
        WORDS,
        _settings(target=8, maximum=40, minimum=0),
        mask=_real_mask,
        unmasked=done.text,
    )
    for d in result.drafts:
        assert d.text == masked[d.char_start : d.char_end]
    assert secret not in result.plan.summary, result.plan.summary
    assert all(secret not in c.text for c in result.plan.grid.cells), result.plan.grid.cells
    assert secret not in (result.plan.grid.caption or "")
    got = {(c.row, c.column): c.text for c in result.plan.grid.cells}
    want = {(c.row, c.column): starred.get((c.row, c.column), c.text) for c in grid.cells}
    assert got == want
    if case == "caption_break":
        assert result.plan.grid.caption == "api_key:\n" + "*" * 24


def _csv_table(lines: list[str], grid: TableGrid) -> tuple[str, list[Block]]:
    """The text and blocks the CSV parser gives a table: one block per record."""
    blocks = []
    at = 0
    for n, line in enumerate(lines):
        blocks.append(
            Block(
                kind="table",
                text=line,
                char_start=at,
                char_end=at + len(line),
                table_id="t1",
                table=grid if n == 0 else None,
                native={"row_range": [n + 1, n + 1]},
            )
        )
        at += len(line) + 1
    return "\n".join(lines) + "\n", blocks


def test_cell_secrets_masked_in_a_sparse_csv_grid__ING_144__SEC_071() -> None:
    """A CSV record's text is `api_key,<token>`; its grid has thousands of empty positions. The
    record's cells take their mask from the record's masked text, so the token is in no stored
    cell, summary or chunk text. The `name: value` form is no record's text: a value the rules
    find only beside its column name stays as the record's text has it, and the summary, which
    writes that form, is masked as a whole (U18-R1, U18-S1)."""
    width, records = 3000, 40
    lines = ["password,v", "," * width, "api_key," + TOKEN, PASSWORD + ",x"]
    lines += [f"r{i},x" for i in range(records)]
    cells = [TableCell(0, 0, "password", is_header=True), TableCell(0, 1, "v", is_header=True)]
    cells += [TableCell(1, c, "") for c in range(width + 1)]
    cells += [TableCell(2, 0, "api_key"), TableCell(2, 1, TOKEN)]
    cells += [TableCell(3, 0, PASSWORD), TableCell(3, 1, "x")]
    cells += [TableCell(4 + i, c, t) for i in range(records) for c, t in enumerate([f"r{i}", "x"])]
    grid = TableGrid(rows=len(lines), columns=width + 1, header_rows=1, cells=tuple(cells))
    text, blocks = _csv_table(lines, grid)
    masked = _real_mask(text)
    assert TOKEN in text and TOKEN not in masked and PASSWORD in masked
    result = chunk_table(
        blocks, masked, WORDS, _settings(target=200, maximum=400), mask=_real_mask, unmasked=text
    )
    assert all(TOKEN not in d.text for d in result.drafts)
    assert TOKEN not in result.plan.summary
    assert all(TOKEN not in c.text for c in result.plan.grid.cells)
    assert [c.text for c in result.plan.grid.cells if c.row == 2] == ["api_key", "*" * 24]
    summary = result.plan.summary.splitlines()
    assert summary[4].startswith("password: " + "*" * 14 + "; v: x; 3: ; "), summary[4][:60]
    assert [c.text for c in result.plan.grid.cells if c.row == 3] == [PASSWORD, "x"]


def test_cell_secrets_masked_in_the_exact_row_form__ING_144__SEC_063() -> None:
    """A table whose text is its serialized rows (an Office table), every empty position written:
    an extra rule (SEC-063) that reads two empty cells between a name and its value finds the
    value in the text, and so the cell, which takes its mask from there (U18-R1, U18-S1)."""
    rule = {"id": "x.gap", "regex": r"KEYNAME \|  \|  \| (?P<value>[a-z]{6,})", "group": "value"}
    settings: dict[str, object] = {"ingest.secrets.rules.extra": [rule]}

    def masker(text: str) -> str:
        return _real_mask(text, settings)

    grid = _grid([["a", "b", "c", "d"], ["KEYNAME", "", "", "qwertyuiop"], ["e", "f", "g", "h"]])
    done = _version(grid)
    masked = masker(done.text)
    assert "| KEYNAME |  |  | qwertyuiop |" in done.text and "qwertyuiop" not in masked
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    result = chunk_table(
        blocks, masked, WORDS, _settings(target=40, maximum=60), mask=masker, unmasked=done.text
    )
    assert [c.text for c in result.plan.grid.cells if c.row == 1] == ["KEYNAME", "", "", "*" * 10]


def test_a_cell_secret_on_a_long_row_is_masked_alone__ING_144__SEC_071() -> None:
    """A record of 80,000 characters holds a 45-character token the rules find with no keyword;
    its pipe form passes 100,000 characters, the longest line the entropy rule reads (SEC-065),
    so a rebuilt row would miss it; the cell takes its mask from the record's text, which has
    it masked (U18-R1, U18-S1)."""
    token = "Zq8Xw3Nv7Lm2Kp9Rt4Hs6Jd1Fg5Cb0Yy3Uu8Ee2Ii7Oo4Aa"[:45]
    fields = ["abc"] * 20_000 + [token]
    grid = TableGrid(
        rows=1,
        columns=len(fields),
        header_rows=0,
        cells=tuple(TableCell(0, c, t) for c, t in enumerate(fields)),
    )
    text, blocks = _csv_table([",".join(fields)], grid)
    masked = _real_mask(text)
    assert token in text and token not in masked
    pipe = "| " + " | ".join(fields) + " |"
    assert len(pipe) > 100_000 and token in _real_mask(pipe)  # the pipe form alone misses it
    result = chunk_table(
        blocks,
        masked,
        WORDS,
        _settings(target=50_000, maximum=60_000),
        mask=_real_mask,
        unmasked=text,
    )
    assert result.plan.grid.cells[-1].text == "*" * 45


def test_a_mask_that_changes_the_length_is_refused__ING_144() -> None:
    """The mask stars a secret one `*` per code point (SEC-070), so a starred character maps
    back to its text; a mask that changes a length (here the summary's) is a caller's bug
    (`ValueError`), never a summary or grid stored unmapped."""
    grid, _, _ = _context_case("narrow_key_value")
    done = _version(grid)
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    with pytest.raises(ValueError, match="length"):
        chunk_table(
            blocks,
            done.text,
            WORDS,
            _settings(),
            mask=lambda t: t.replace(TOKEN, "*"),
            unmasked=done.text,
        )


def test_an_unmasked_text_of_another_length_is_refused__ING_144() -> None:
    """A cell's characters are read in the unmasked text and starred where the masked text
    differs from it, offset for offset (SEC-070); two texts of different lengths are a caller's
    bug (`ValueError`), never a grid starred at the wrong offsets."""
    grid, _, _ = _context_case("narrow_key_value")
    done = _version(grid)
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    with pytest.raises(ValueError, match="length"):
        chunk_table(blocks, done.text, WORDS, _settings(), mask=_keep, unmasked=done.text + "x")


# --- DAT-148: the summary's support ---------------------------------------------------------------


def test_summary_support_links_every_row_group__DAT_148() -> None:
    """The drafts a summary supports are every row-group chunk of its own table and no other
    chunk; its text is in no chunk's text."""
    first = _grid([["id", "name"], *_body(7)], caption="First table")
    second = _grid([["k", "v"], *_body(3)], caption="Second table")
    blocks = (
        Block(kind="paragraph", text="Before.", heading_path=("Data",)),
        _office_table(first, "t1"),
        Block(kind="paragraph", text="Between.", heading_path=("Data",)),
        _office_table(second, "t2"),
    )
    done = assemble(ParseResult(blocks=blocks))
    one = _chunk(done, table_id="t1")
    two = _chunk(done, table_id="t2")
    assert len(one.drafts) >= 3 and len(two.drafts) >= 2
    paragraph = ChunkDraft(
        text="Between.",
        char_start=0,
        char_end=8,
        heading_path=("Data",),
        block_type="paragraph",
        index_header=None,
        token_count=1,
        placement=PlacementDraft(line_start=1, line_end=1),
        flags=(),
        section=0,
    )
    drafts = [paragraph, *one.drafts, paragraph, *two.drafts]
    assert support_indexes(one.plan, drafts) == tuple(range(1, 1 + len(one.drafts)))
    start = 2 + len(one.drafts)
    assert support_indexes(two.plan, drafts) == tuple(range(start, start + len(two.drafts)))
    for plan in (one.plan, two.plan):
        assert all(plan.summary not in d.text for d in drafts)
        assert all("Table: " not in d.text for d in drafts)
    assert isinstance(one.plan, TablePlan)
    # A table with no chunk (all its rows blank) has no support.
    assert support_indexes(one.plan, [paragraph]) == ()


# --- ING-131: tables off --------------------------------------------------------------------------


def test_tables_enabled_reads_the_toggle__ING_131() -> None:
    assert TABLES_KEY == "ingest.special.tables"
    assert tables_enabled(ParseOptions()) is True
    assert tables_enabled(ParseOptions(settings={TABLES_KEY: True})) is True
    assert tables_enabled(ParseOptions(settings={TABLES_KEY: False})) is False
    assert tables_enabled(ParseOptions(settings={"ingest.tables.wide_columns": 3})) is True


def _docx() -> bytes:
    def fill(doc: Any) -> None:
        doc.add_heading("Data", 1)
        doc.add_paragraph("Before the table.")
        table = doc.add_table(rows=3, cols=3)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Wide"
        table.cell(0, 2).text = "C"
        for r, row in enumerate([["a1", "b1", "c1"], ["a2", "", "c2"]], start=1):
            for c, text in enumerate(row):
                table.cell(r, c).text = text
        doc.add_paragraph("After the table.")

    return ob.docx_bytes(fill)


def _pptx() -> bytes:
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = "Plan"
        shape = slide.shapes.add_table(3, 3, Inches(1), Inches(2), Inches(5), Inches(2))
        table = shape.table
        table.cell(0, 0).merge(table.cell(0, 1))
        table.cell(0, 0).text = "Wide"
        table.cell(0, 2).text = "C"
        for r, row in enumerate([["a1", "b1", "c1"], ["a2", "", "c2"]], start=1):
            for c, text in enumerate(row):
                table.cell(r, c).text = text

    return ob.pptx_bytes(fill)


def _xlsx() -> bytes:
    def fill(wb: Any) -> None:
        sheet = wb.active
        sheet.title = "Data"
        sheet.append(["Wide", None, "C"])
        sheet.append(["a1", "b1", "c1"])
        sheet.append(["a2", None, "c2"])
        sheet.merge_cells("A1:B1")

    return ob.xlsx_bytes(fill)


def _xlsx_named() -> bytes:
    from openpyxl.worksheet.table import Table

    def fill(wb: Any) -> None:
        sheet = wb.active
        sheet.title = "Data"
        sheet.append(["Name", "Qty", "Note"])
        sheet.append(["a", 1, "x"])
        sheet.append(["b", 2, None])
        sheet["E1"] = "loose"
        sheet.add_table(Table(displayName="Rows", ref="A1:C3"))

    return ob.xlsx_bytes(fill)


FIXTURES = {"docx": _docx, "pptx": _pptx, "xlsx": _xlsx}
ROWS = ["Wide\tC", "a1\tb1\tc1", "a2\tc2"]  # a table read as paragraphs: one per row


@pytest.mark.parametrize("format_id", sorted(FIXTURES))
def test_tables_off_reads_as_paragraphs__ING_131(format_id: str) -> None:
    """With `ingest.special.tables` off a table is paragraphs: no `table` block, no table id, no
    grid, no `has_tables` among the capabilities used; the same file with the toggle on (or
    unset) has its table. The table's text is all still there, a merged cell once."""
    data = FIXTURES[format_id]()

    def parse(**settings: object) -> ParseResult:
        options = ParseOptions(settings=settings)
        return parser_for(format_id, options).parse(data, options)

    on = parse()
    assert [b.kind for b in on.blocks].count("table") == 1  # the fixture holds a table
    assert "has_tables" in on.capabilities
    assert [b.kind for b in parse(**{TABLES_KEY: True}).blocks] == [b.kind for b in on.blocks]

    off = parse(**{TABLES_KEY: False})
    assert all(b.kind != "table" for b in off.blocks)
    assert all(b.table is None and b.table_id is None for b in off.blocks)
    assert "has_tables" not in off.capabilities
    assert off.capabilities == on.capabilities - {"has_tables"}
    paragraphs = [b.text for b in off.blocks if b.kind == "paragraph" and "\t" in b.text]
    assert paragraphs == ROWS
    assemble(off)  # the blocks are well formed
    # Everything the table said is still in the text.
    text = "\n".join(b.text for b in off.blocks)
    for cell in ("Wide", "C", "a1", "b1", "c1", "a2", "c2"):
        assert cell in text
    assert text.count("Wide") == 1
    assert "|" not in text  # none of the table's serial form
    # The other content is as it was.
    others_on = [(b.kind, b.text) for b in on.blocks if b.kind not in ("table",)]
    others_off = [(b.kind, b.text) for b in off.blocks if "\t" not in b.text]
    assert others_off == others_on


def test_tables_off_keeps_hidden_text_dropped_and_flagged__ING_131() -> None:
    """Hidden text in a cell is dropped and counted as before, and the first paragraph the table
    gives carries the flag."""

    def fill(doc: Any) -> None:
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).paragraphs[0].add_run("SECRET-CELL").font.hidden = True
        table.cell(0, 0).paragraphs[0].add_run("shown")
        table.cell(0, 1).text = "kept"
        table.cell(1, 0).text = "x"
        table.cell(1, 1).text = "y"

    data = ob.docx_bytes(fill)
    options = ParseOptions(settings={TABLES_KEY: False})
    result = parser_for("docx", options).parse(data, options)
    assert any(b"SECRET-CELL" in content for content in ob.members_of(data).values())
    assert [b.text for b in result.blocks] == ["shown\tkept", "x\ty"]
    assert result.warnings == ("hidden_dropped=1",)
    assert result.blocks[0].native["flags"] == ["hidden_text_dropped"]
    assert "flags" not in result.blocks[1].native


def test_tables_off_xlsx_rows_keep_their_cell_addresses__ING_131() -> None:
    """A named Excel table read as paragraphs gives each row its own range and no table name,
    as rows outside a table have."""
    on = parser_for("xlsx", ParseOptions()).parse(_xlsx_named(), ParseOptions())
    assert [b.kind for b in on.blocks].count("table") == 1  # the fixture holds the named table
    options = ParseOptions(settings={TABLES_KEY: False})
    result = parser_for("xlsx", options).parse(_xlsx_named(), options)
    rows = [(b.kind, b.text, b.native.get("cell_range"), b.heading_path) for b in result.blocks]
    assert rows == [
        ("heading", "Data", None, ("Data",)),
        ("paragraph", "Name\tQty\tNote\tloose", "A1:E1", ("Data",)),
        ("paragraph", "a\t1\tx", "A2:C2", ("Data",)),
        ("paragraph", "b\t2", "A3:B3", ("Data",)),
    ]
    assert all("table_name" not in b.native for b in result.blocks)


# --- errors ---------------------------------------------------------------------------------------


def test_chunk_table_refuses_what_is_not_a_table__ING_140() -> None:
    grid = _grid([["a"], ["1"]])
    block = Block(kind="table", text="| a |\n| 1 |", table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    good = done.blocks[0]
    with pytest.raises(ValueError, match="table blocks"):
        chunk_table([], done.text, WORDS, _settings(), mask=_keep, unmasked=done.text)
    with pytest.raises(ValueError, match="table blocks"):
        chunk_table(
            [Block(kind="paragraph", text="x")], "x", WORDS, _settings(), mask=_keep, unmasked="x"
        )
    with pytest.raises(ValueError, match="grid"):
        chunk_table(
            [Block(kind="table", text="x", table_id="t1")],
            "x",
            WORDS,
            _settings(),
            mask=_keep,
            unmasked="x",
        )
    with pytest.raises(ValueError, match="grid"):
        chunk_table(
            [Block(kind="table", text="x", table=grid)],
            "x",
            WORDS,
            _settings(),
            mask=_keep,
            unmasked="x",
        )
    with pytest.raises(ValueError, match="range"):
        chunk_table([good], done.text[:3], WORDS, _settings(), mask=_keep, unmasked=done.text[:3])
    with pytest.raises(ValueError, match="range"):
        chunk_table(
            [Block(kind="table", text="", table_id="t1", table=grid)],
            "",
            WORDS,
            _settings(),
            mask=_keep,
            unmasked="",
        )


def test_cell_range_letters__ING_142() -> None:
    assert cell_range(2, 5, 3) == "A2:C5"
    assert cell_range(1, 1, 26) == "A1:Z1"
    assert cell_range(1, 9, 27) == "A1:AA9"
    assert cell_range(1, 1, 52) == "A1:AZ1"
    assert cell_range(1, 1, 53) == "A1:BA1"
    assert cell_range(1, 1, 0) == "A1:A1"
    # From a sheet origin: the sheet's own cells (U18-F4).
    assert cell_range(2, 5, 3, origin=(5, 3)) == "C6:E9"
    assert cell_range(1, 1, 2, origin=(1, 26)) == "Z1:AA1"


def test_sheet_origin_only_for_a_sheet_address__ING_142() -> None:
    def block(native: dict[str, object]) -> Block:
        return Block(kind="table", text="x", table_id="t1", native=native)

    assert sheet_origin(block({"sheet": "S", "cell_range": "C5:E11"})) == (5, 3)
    assert sheet_origin(block({"sheet": "S", "cell_range": "AB12"})) == (12, 28)
    for other in ({}, {"cell_range": 5}, {"cell_range": "5:7"}, {"cell_range": "c5:e11"}):
        assert sheet_origin(block(other)) is None
