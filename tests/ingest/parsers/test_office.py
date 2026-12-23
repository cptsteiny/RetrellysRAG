"""The Word, PowerPoint and Excel parsers (M1 P2 Task 18; spec 03 section 8.3, ING-095, ING-103,
ING-112, ING-147, ING-333; spec 01 section 7.2, DAT-003, DAT-120, DAT-121; spec 15 SEC-092).

Every fixture is built at test time by `tests/support/office_builder.py` (the parser libraries
plus raw XML parts); no binary file is committed. A test that asserts a text is absent first shows
that the fixture holds it (`_holds`), so an absence is never vacuous.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from retrellysrag.ingest import formats
from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, from_json, to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parse_pool import InlineParseRunner, ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError
from tests.support import office_builder as ob
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

FLAG = "hidden_text_dropped"


def _parse(format_id: str, data: bytes, **settings: object) -> ParseResult:
    options = ParseOptions(settings=settings)
    return parser_for(format_id, options).parse(data, options)


def _holds(data: bytes, marker: str) -> bool:
    """True when some member of the zip holds `marker`: the fixture really carries the text."""
    return any(marker.encode() in content for content in ob.members_of(data).values())


def _all_text(result: ParseResult) -> str:
    return "\n".join(b.text for b in result.blocks)


def _shape(result: ParseResult) -> list[tuple[str, str, int | None, tuple[str, ...] | None]]:
    return [(b.kind, b.text, b.level, b.heading_path) for b in result.blocks]


def _flags(block: Block) -> list[str]:
    value = block.native.get("flags", [])
    assert isinstance(value, list)
    return value


# --- Word --------------------------------------------------------------------------------------


def _docx_structure(doc: Any) -> None:
    doc.add_paragraph("Preamble text.")
    doc.add_heading("Intro", 1)
    doc.add_paragraph("Body one.")
    doc.add_heading("Details", 2)
    doc.add_paragraph("alpha", style="List Bullet")
    doc.add_paragraph("beta", style="List Bullet")
    table = doc.add_table(rows=3, cols=2)
    for r, row in enumerate([["Name", "Qty"], ["apple", "3"], ["pear", "5"]]):
        for c, text in enumerate(row):
            table.cell(r, c).text = text
    doc.add_heading("Closing", 1)
    doc.add_paragraph("Last words.")


def test_docx_headings_lists_tables_and_no_pages__DAT_120() -> None:
    result = _parse("docx", ob.docx_bytes(_docx_structure))
    table = "| Name | Qty |\n| apple | 3 |\n| pear | 5 |"
    assert _shape(result) == [
        ("paragraph", "Preamble text.", None, ()),
        ("heading", "Intro", 1, ("Intro",)),
        ("paragraph", "Body one.", None, ("Intro",)),
        ("heading", "Details", 2, ("Intro", "Details")),
        ("list_item", "alpha", None, ("Intro", "Details")),
        ("list_item", "beta", None, ("Intro", "Details")),
        ("table", table, None, ("Intro", "Details")),
        ("heading", "Closing", 1, ("Closing",)),
        ("paragraph", "Last words.", None, ("Closing",)),
    ]
    # The native address of a paragraph is its index among the body paragraphs (spec 01, 7.2).
    paragraphs = [b.native.get("paragraph") for b in result.blocks if b.kind != "table"]
    assert paragraphs == [0, 1, 2, 3, 4, 5, 6, 7]
    assert dict(result.blocks[6].native) == {"table": 0}
    grid = result.blocks[6].table
    assert grid is not None and (grid.rows, grid.columns, grid.header_rows) == (3, 2, 1)
    assert [(c.row, c.column, c.text, c.is_header) for c in grid.cells] == [
        (0, 0, "Name", True),
        (0, 1, "Qty", True),
        (1, 0, "apple", False),
        (1, 1, "3", False),
        (2, 0, "pear", False),
        (2, 1, "5", False),
    ]
    # A Word file stores no page (DAT-120): nothing is estimated, no region, no page count.
    for block in result.blocks:
        assert (block.page_start, block.page_end, block.page_label) == (None, None, None)
        assert block.regions == () and block.source_kind == "native_structure"
    assert result.page_count is None
    assert result.capabilities == formats.FORMATS["docx"].capabilities
    assert result.parse_status == "ok" and result.warnings == ()
    # The assembler builds the text; list items and a table's rows join by a line break.
    done = assemble(result)
    assert "alpha\nbeta" in done.text
    for block in done.blocks:
        assert done.text[block.char_start : block.char_end] == block.text


def test_docx_paragraph_styles_and_empty_paragraphs__ING_110() -> None:
    """A `Caption` style is a caption; an empty paragraph and an empty heading give no block and
    leave the heading path as it was; a heading's path holds its own text (ING-110, DAT-120)."""

    def fill(doc: Any) -> None:
        doc.add_heading("Top", 1)
        doc.add_paragraph("")
        doc.add_heading("", 2)
        doc.add_paragraph("Figure 1: a thing", style="Caption")
        doc.add_heading("Skips", 3)
        doc.add_paragraph("under three")
        doc.add_heading("Again", 1)

    result = _parse("docx", ob.docx_bytes(fill))
    assert _shape(result) == [
        ("heading", "Top", 1, ("Top",)),
        ("caption", "Figure 1: a thing", None, ("Top",)),
        ("heading", "Skips", 3, ("Top", "Skips")),
        ("paragraph", "under three", None, ("Top", "Skips")),
        ("heading", "Again", 1, ("Again",)),
    ]
    assert [b.native["paragraph"] for b in result.blocks] == [0, 3, 4, 5, 6]


def test_docx_table_spans_and_header_rows__ING_112() -> None:
    """Horizontal and vertical merges keep their span once in the grid and repeat their text in
    every position of the serialized row (ING-141's form); a row marked as a repeated header row
    is a header row."""

    def fill(doc: Any) -> None:
        table = doc.add_table(rows=3, cols=3)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Wide"
        table.cell(0, 2).text = "C"
        table.cell(1, 0).merge(table.cell(2, 0)).text = "Tall"
        for r, c, text in [(1, 1, "b1"), (1, 2, "c1"), (2, 1, "b2"), (2, 2, "c2")]:
            table.cell(r, c).text = text

    result = _parse("docx", ob.docx_bytes(fill))
    (block,) = result.blocks
    assert block.text == "| Wide | Wide | C |\n| Tall | b1 | c1 |\n| Tall | b2 | c2 |"
    grid = block.table
    assert grid is not None and (grid.rows, grid.columns) == (3, 3)
    spans = {(c.row, c.column): (c.row_span, c.col_span) for c in grid.cells}
    assert spans == {(0, 0): (1, 2), (0, 2): (1, 1), (1, 0): (2, 1), (1, 1): (1, 1),
                     (1, 2): (1, 1), (2, 1): (1, 1), (2, 2): (1, 1)}  # fmt: skip


def test_docx_header_rows_from_repeat_flag_and_table_look__ING_140() -> None:
    """Leading rows marked as repeated header rows are the header rows; with none marked, the
    table's `w:tblLook` first-row flag (its attribute, else the `w:val` mask) makes row 0 one."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def build(mutate: Any) -> bytes:
        def fill(doc: Any) -> None:
            table = doc.add_table(rows=4, cols=1)
            for r in range(4):
                table.cell(r, 0).text = f"r{r}"
            mutate(table)

        return ob.docx_bytes(fill)

    def mark(*rows: int) -> Any:
        def run(table: Any) -> None:
            for r in rows:
                tr = table.rows[r]._tr
                tr.get_or_add_trPr().append(parse_xml(f'<w:tblHeader xmlns:w="{ob.W_NS}"/>'))

        return run

    def look(**attributes: str) -> Any:
        def run(table: Any) -> None:
            element = table._tbl.tblPr.find(qn("w:tblLook"))
            for name in ("w:firstRow", "w:val"):
                element.attrib.pop(qn(name), None)
            for name, value in attributes.items():
                element.set(qn(f"w:{name}"), value)

        return run

    def headers(data: bytes) -> tuple[int, list[str]]:
        grid = _parse("docx", data).blocks[0].table
        assert grid is not None
        return grid.header_rows, [c.text for c in grid.cells if c.is_header]

    assert headers(build(mark(0, 1))) == (2, ["r0", "r1"])
    assert headers(build(mark(1))) == (1, ["r0"])  # no leading marked row: the look flag decides
    assert headers(build(lambda t: None)) == (1, ["r0"])
    assert headers(build(look(firstRow="1"))) == (1, ["r0"])
    assert headers(build(look(firstRow="0"))) == (0, [])
    assert headers(build(look(val="04A0"))) == (1, ["r0"])
    assert headers(build(look(val="0480"))) == (0, [])
    assert headers(build(look())) == (0, [])
    # A one-row table has no body for a header to head.
    single = ob.docx_bytes(lambda doc: doc.add_table(rows=1, cols=1).cell(0, 0).add_paragraph("x"))
    assert headers(single) == (0, [])


def test_docx_nested_table_is_flattened_into_its_cell__ING_112() -> None:
    def fill(doc: Any) -> None:
        outer = doc.add_table(rows=1, cols=2)
        outer.cell(0, 0).text = "outer"
        inner = outer.cell(0, 1).add_table(rows=1, cols=2)
        inner.cell(0, 0).text = "in1"
        inner.cell(0, 1).text = "in2"

    result = _parse("docx", ob.docx_bytes(fill))
    assert [(b.kind, b.text, b.table_id) for b in result.blocks] == [
        ("table", "| outer | in1 in2 |", "t1")
    ]


def test_docx_wide_table_uses_name_value_rows__ING_141() -> None:
    """More than `ingest.tables.wide_columns` columns serialize as `name: value` pairs, a pipe
    inside a cell is escaped and a line break inside a cell becomes one space."""

    def fill(doc: Any) -> None:
        table = doc.add_table(rows=2, cols=3)
        for c, text in enumerate(["a", "b", "c"]):
            table.cell(0, c).text = text
        table.cell(1, 0).text = "x|y"
        table.cell(1, 1).text = "two\nlines"
        table.cell(1, 2).text = "z"

    data = ob.docx_bytes(fill)
    narrow = _parse("docx", data)
    assert narrow.blocks[0].text == "| a | b | c |\n| x\\|y | two lines | z |"
    # Exactly `wide_columns` columns still use the pipe form (ING-141: "at most").
    assert _parse("docx", data, **{"ingest.tables.wide_columns": 3}).blocks[0].text == (
        narrow.blocks[0].text
    )
    wide = _parse("docx", data, **{"ingest.tables.wide_columns": 2})
    assert wide.blocks[0].text == "a: a; b: b; c: c\na: x\\|y; b: two lines; c: z"


def test_docx_hidden_runs_dropped_and_counted__ING_095() -> None:
    def fill(doc: Any) -> None:
        from docx.enum.style import WD_STYLE_TYPE

        ob.vanish_style(doc)
        hidden_para = doc.styles.add_style("Hidden Para", WD_STYLE_TYPE.PARAGRAPH)
        hidden_para.font.hidden = True
        doc.add_paragraph("Zero")
        gone = doc.add_paragraph()
        gone.add_run("SECRET-WHOLE").font.hidden = True
        doc.add_paragraph("One")
        doc.add_paragraph("Two")
        mixed = doc.add_paragraph("Alpha ")
        mixed.add_run("SECRET-RUN").font.hidden = True
        mixed.add_run(" omega")
        styled = doc.add_paragraph("Gamma ")
        styled.add_run("SECRET-CHARSTYLE", style="Hidden Text")
        by_style = doc.add_paragraph(style="Hidden Para")
        by_style.add_run("SECRET-PARASTYLE")
        by_style.add_run("shown").font.hidden = False  # an explicit false beats the style
        doc.add_paragraph("Delta")
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).paragraphs[0].add_run("SECRET-CELL").font.hidden = True
        table.cell(0, 0).paragraphs[0].add_run("cell text")
        table.cell(0, 1).text = "kept"

    data = ob.docx_bytes(fill)
    for marker in ("WHOLE", "RUN", "CHARSTYLE", "PARASTYLE", "CELL"):
        assert _holds(data, f"SECRET-{marker}")  # the fixture holds each hidden text
    result = _parse("docx", data)
    assert "SECRET" not in _all_text(result)
    assert "SECRET" not in assemble(result).text
    assert [b.text for b in result.blocks] == [
        "Zero",
        "One",
        "Two",
        "Alpha  omega",
        "Gamma",
        "shown",
        "Delta",
        "| cell text | kept |",
    ]
    # Five runs were dropped (whole paragraph, mixed run, character style, paragraph style, cell):
    # counted once each, in the result's warnings.
    assert result.warnings == ("hidden_dropped=5",)
    # A chunk is affected when its span holds the place where content was dropped (ING-095): the
    # block that lost a run, and, for a paragraph that vanished whole, both its neighbours.
    flagged = {b.text: _flags(b) for b in result.blocks}
    assert flagged == {
        "Zero": [FLAG],
        "One": [FLAG],
        "Two": [],
        "Alpha  omega": [FLAG],
        "Gamma": [FLAG],
        "shown": [FLAG],
        "Delta": [],
        "| cell text | kept |": [FLAG],
    }


def test_docx_hidden_paragraph_at_the_end_flags_the_last_block__ING_095() -> None:
    def fill(doc: Any) -> None:
        doc.add_paragraph("Only text")
        doc.add_paragraph().add_run("SECRET-LAST").font.hidden = True

    result = _parse("docx", ob.docx_bytes(fill))
    assert [(b.text, _flags(b)) for b in result.blocks] == [("Only text", [FLAG])]
    assert result.warnings == ("hidden_dropped=1",)


def test_docx_without_hidden_content_has_no_flag_and_no_warning__ING_095() -> None:
    result = _parse("docx", ob.docx_bytes(_docx_structure))
    assert all("flags" not in b.native for b in result.blocks)
    assert result.warnings == ()


def test_docx_tracked_insertions_read_and_deletions_dropped__ING_110() -> None:
    """Text inserted under change tracking is part of the document as it stands; deleted text and
    the `mc:Fallback` copy of a run are not read (nothing is read twice)."""
    from docx.oxml import parse_xml

    ns = (
        f'xmlns:w="{ob.W_NS}" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    )

    def fill(doc: Any) -> None:
        p = doc.add_paragraph("Start ")
        p._p.append(
            parse_xml(f'<w:ins {ns} w:id="1" w:author="a"><w:r><w:t>inserted</w:t></w:r></w:ins>')
        )
        p._p.append(
            parse_xml(
                f'<w:del {ns} w:id="2" w:author="a">'
                "<w:r><w:delText>DELETED-TEXT</w:delText></w:r>"
                "<w:r><w:t>DELETED-AS-T</w:t></w:r></w:del>"
            )
        )
        p._p.append(
            parse_xml(
                f'<w:moveFrom {ns} w:id="3" w:author="a">'
                "<w:r><w:t>MOVED-AWAY</w:t></w:r></w:moveFrom>"
            )
        )
        p._p.append(
            parse_xml(
                f'<mc:AlternateContent {ns}><mc:Choice Requires="x">'
                "<w:r><w:t> choice</w:t></w:r></mc:Choice><mc:Fallback>"
                "<w:r><w:t> FALLBACK-COPY</w:t></w:r></mc:Fallback></mc:AlternateContent>"
            )
        )

    data = ob.docx_bytes(fill)
    for marker in ("DELETED-TEXT", "DELETED-AS-T", "MOVED-AWAY", "FALLBACK-COPY"):
        assert _holds(data, marker)
    result = _parse("docx", data)
    assert [b.text for b in result.blocks] == ["Start inserted choice"]


def test_docx_content_control_blocks_are_read_in_order__ING_110() -> None:
    from docx.oxml import parse_xml

    def fill(doc: Any) -> None:
        doc.add_paragraph("Before")
        sdt = parse_xml(
            f'<w:sdt xmlns:w="{ob.W_NS}"><w:sdtContent>'
            "<w:p><w:r><w:t>Inside control</w:t></w:r></w:p></w:sdtContent></w:sdt>"
        )
        doc.element.body.insert(1, sdt)
        doc.add_paragraph("After")

    result = _parse("docx", ob.docx_bytes(fill))
    assert [b.text for b in result.blocks] == ["Before", "Inside control", "After"]
    assert [b.native["paragraph"] for b in result.blocks] == [0, 1, 2]


# --- PowerPoint --------------------------------------------------------------------------------


A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _pptx_deck(ids: dict[str, int] | None = None) -> bytes:
    from pptx.oxml import parse_xml
    from pptx.util import Inches

    ids = ids if ids is not None else {}

    def fill(prs: Any) -> None:
        s1 = prs.slides.add_slide(prs.slide_layouts[1])
        s1.shapes.title.text = "Quarterly plan"
        body = s1.placeholders[1]
        body.text_frame.text = "first point"
        second = body.text_frame.add_paragraph()
        second.text = "second point"
        second._p.get_or_add_pPr().append(  # an explicit bullet: the library has no API for it
            parse_xml(f'<a:buChar xmlns:a="{A_NS}" char="-"/>')
        )
        box = s1.shapes.add_textbox(Inches(1), Inches(4), Inches(3), Inches(1))
        box.text_frame.text = "Callout text"
        table_shape = s1.shapes.add_table(3, 2, Inches(1), Inches(5), Inches(4), Inches(1))
        grid = table_shape.table
        for r, row in enumerate([["Name", "Qty"], ["apple", "3"]]):
            for c, text in enumerate(row):
                grid.cell(r, c).text = text
        grid.cell(2, 0).merge(grid.cell(2, 1))
        grid.cell(2, 0).text = "total 8"
        s1.notes_slide.notes_text_frame.text = "Remember to mention costs"
        ids.update(
            title=s1.shapes.title.shape_id,
            body=body.shape_id,
            box=box.shape_id,
            table=table_shape.shape_id,
        )
        s2 = prs.slides.add_slide(prs.slide_layouts[5])
        s2.shapes.title.text = "Second slide"
        box2 = s2.shapes.add_textbox(Inches(1), Inches(3), Inches(3), Inches(1))
        box2.text_frame.text = "Line one\vline two"
        ids["box2"] = box2.shape_id
        group = s2.shapes.add_group_shape()
        grouped = group.shapes.add_textbox(Inches(1), Inches(5), Inches(3), Inches(1))
        grouped.text_frame.text = "Grouped text"
        ids["grouped"] = grouped.shape_id
        s3 = prs.slides.add_slide(prs.slide_layouts[6])
        orphan = s3.shapes.add_textbox(Inches(1), Inches(1), Inches(3), Inches(1))
        orphan.text_frame.text = "Orphan"

    return ob.pptx_bytes(fill)


def test_pptx_slide_title_shapes_notes_and_native_ids__DAT_121() -> None:
    ids: dict[str, int] = {}
    data = _pptx_deck(ids)
    result = _parse("pptx", data)
    table = "| Name | Qty |\n| apple | 3 |\n| total 8 | total 8 |"
    assert _shape(result) == [
        ("heading", "Quarterly plan", 1, ("Quarterly plan",)),
        ("paragraph", "first point", None, ("Quarterly plan",)),
        ("list_item", "second point", None, ("Quarterly plan",)),
        ("paragraph", "Callout text", None, ("Quarterly plan",)),
        ("table", table, None, ("Quarterly plan",)),
        ("paragraph", "Remember to mention costs", None, ("Quarterly plan",)),
        ("heading", "Second slide", 1, ("Second slide",)),
        ("paragraph", "Line one\nline two", None, ("Second slide",)),
        ("paragraph", "Grouped text", None, ("Second slide",)),
        ("paragraph", "Orphan", None, ()),
    ]
    natives = [dict(b.native) for b in result.blocks]
    assert natives == [
        {"slide": 1, "shape_id": ids["title"]},
        {"slide": 1, "shape_id": ids["body"]},
        {"slide": 1, "shape_id": ids["body"]},
        {"slide": 1, "shape_id": ids["box"]},
        {"slide": 1, "shape_id": ids["table"]},
        {"slide": 1, "notes": True},
        {"slide": 2, "shape_id": natives[6]["shape_id"]},
        {"slide": 2, "shape_id": ids["box2"]},
        {"slide": 2, "shape_id": ids["grouped"]},
        {"slide": 3, "shape_id": natives[9]["shape_id"]},
    ]
    # A slide has no page (DAT-121): its number is a native part and every page field is null.
    for block in result.blocks:
        assert (block.page_start, block.page_end, block.page_label) == (None, None, None)
    assert result.page_count is None
    assert result.capabilities == formats.FORMATS["pptx"].capabilities
    grid = result.blocks[4].table
    assert grid is not None and (grid.rows, grid.columns, grid.header_rows) == (3, 2, 1)
    merged = [c for c in grid.cells if c.text == "total 8"]
    assert [(c.row, c.column, c.col_span) for c in merged] == [(2, 0, 2)]
    assert [c.text for c in grid.cells if c.is_header] == ["Name", "Qty"]


# --- Excel -------------------------------------------------------------------------------------


def _xlsx_book() -> bytes:
    from openpyxl.worksheet.table import Table

    def fill(wb: Any) -> None:
        sales = wb.active
        sales.title = "Sales"
        for row in [
            ["Item", "Qty", "Price"],
            ["apple", 3, 1.5],
            ["pear", 5, 2],
            ["total", None, None],
        ]:
            sales.append(row)
        sales["B4"] = "=SUM(B2:B3)"
        sales["C4"] = "=C2*C3"
        stock = wb.create_sheet("Inventory")
        for row in [["SKU", "On hand", "Bin"], ["a-1", 10, "x"], ["b-2", 0, "y"]]:
            stock.append([None, *row])  # B1.. shifted to start at column B
        stock.insert_rows(1)  # the table starts at B2
        stock["F1"] = "note outside"
        stock.add_table(Table(displayName="Stock", ref="B2:D4"))
        wb.create_sheet("Empty")

    data = ob.xlsx_bytes(fill)
    return ob.set_cached_value(data, "xl/worksheets/sheet1.xml", "B4", "8.0")


def test_xlsx_sheet_without_named_table_is_one_table__ING_147() -> None:
    data = _xlsx_book()
    result = _parse("xlsx", data)
    assert _shape(result) == [
        ("heading", "Sales", 1, ("Sales",)),
        (
            "table",
            "| Item | Qty | Price |\n| apple | 3 | 1.5 |\n| pear | 5 | 2 |\n| total | 8 |  |",
            None,
            ("Sales",),
        ),
        ("heading", "Inventory", 1, ("Inventory",)),
        ("paragraph", "note outside", None, ("Inventory",)),
        (
            "table",
            "| SKU | On hand | Bin |\n| a-1 | 10 | x |\n| b-2 | 0 | y |",
            None,
            ("Inventory", "Stock"),
        ),
    ]
    sales, stock = result.blocks[1], result.blocks[4]
    # The used range is a table, the sheet name the first heading-path entry (ING-147); a named
    # table is its own table with its own range (spec 03 section 8.3).
    assert sales.native == {"sheet": "Sales", "cell_range": "A1:C4"}
    assert sales.table is not None and (sales.table.rows, sales.table.columns) == (4, 3)
    assert sales.table.header_rows == 0
    assert stock.native == {"sheet": "Inventory", "cell_range": "B2:D4", "table_name": "Stock"}
    assert stock.table is not None and stock.table.header_rows == 1
    assert [c.text for c in stock.table.cells if c.is_header] == ["SKU", "On hand", "Bin"]
    assert result.blocks[3].native == {"sheet": "Inventory", "cell_range": "F1"}
    assert result.blocks[0].native == {"sheet": "Sales"}
    # Cached values are read and no formula is run: the formula text never appears, and a formula
    # with no cached value is an empty cell (the last cell of the used range).
    assert _holds(data, "SUM(B2:B3)") and _holds(data, "C2*C3")
    assert "SUM" not in _all_text(result) and "=" not in _all_text(result)
    assert "Empty" not in _all_text(result)  # a sheet with no cell gives no block
    assert result.page_count is None
    assert result.capabilities == formats.FORMATS["xlsx"].capabilities
    for block in result.blocks:
        assert (block.page_start, block.page_end, block.page_label) == (None, None, None)


def test_xlsx_values_merged_cells_and_dates__ING_147() -> None:
    from datetime import date, datetime

    def fill(wb: Any) -> None:
        ws = wb.active
        ws.title = "M"
        ws["A1"] = "Wide"
        ws.merge_cells("A1:B1")
        ws["A2"] = datetime(2024, 3, 5, 0, 0)
        ws["B2"] = datetime(2024, 3, 5, 14, 30)
        ws["A3"] = True
        ws["B3"] = 2.0
        ws["C3"] = date(2024, 1, 2)
        ws["A4"] = 0.1
        ws["B4"] = "multi\nline"
        offset = wb.create_sheet("Offset")
        offset["C3"] = "x"  # the used range does not start at A1
        offset["D4"] = "y"

    result = _parse("xlsx", ob.xlsx_bytes(fill))
    shifted = result.blocks[3]
    assert shifted.text == "| x |  |\n|  | y |"
    assert shifted.native == {"sheet": "Offset", "cell_range": "C3:D4"}
    table = result.blocks[1]
    assert table.text == (
        "| Wide | Wide |  |\n"
        "| 2024-03-05 | 2024-03-05T14:30:00 |  |\n"
        "| TRUE | 2 | 2024-01-02 |\n"
        "| 0.1 | multi line |  |"
    )
    grid = table.table
    assert grid is not None
    assert [(c.row, c.column, c.col_span) for c in grid.cells if c.text == "Wide"] == [(0, 0, 2)]


# --- ids, determinism, shape -------------------------------------------------------------------


def test_table_and_figure_ids_in_reading_order__ING_112() -> None:
    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(png, "PNG")

    def fill(doc: Any) -> None:
        doc.add_paragraph("first")
        for n in (1, 2):
            table = doc.add_table(rows=1, cols=1)
            table.cell(0, 0).text = f"cell {n}"
            doc.add_paragraph(f"between {n}")
        png.seek(0)
        doc.add_picture(png)
        empty = doc.add_table(rows=1, cols=1)
        empty.cell(0, 0).text = "  "
        table = doc.add_table(rows=1, cols=1)
        table.cell(0, 0).text = "cell 3"

    docx = _parse("docx", ob.docx_bytes(fill))
    # Numbered from 1 in reading order; an empty table takes no number; a picture is not
    # ingested in the base install (ING-334), so no figure block or id.
    assert [(b.text, b.table_id) for b in docx.blocks if b.kind == "table"] == [
        ("| cell 1 |", "t1"),
        ("| cell 2 |", "t2"),
        ("| cell 3 |", "t3"),
    ]
    assert [b.native["table"] for b in docx.blocks if b.kind == "table"] == [0, 1, 3]
    assert all(b.figure_id is None and b.figure is None and b.kind != "figure" for b in docx.blocks)
    assert [b.table_id for b in docx.blocks if b.kind != "table"] == [None] * 3

    pptx = _parse("pptx", _pptx_deck())
    assert [b.table_id for b in pptx.blocks if b.kind == "table"] == ["t1"]
    xlsx = _parse("xlsx", _xlsx_book())
    assert [(b.native.get("sheet"), b.table_id) for b in xlsx.blocks if b.kind == "table"] == [
        ("Sales", "t1"),
        ("Inventory", "t2"),
    ]
    # Stable while the bytes and the parser version are unchanged (ING-105, spec 01 7.4).
    assert to_json(_parse("docx", ob.docx_bytes(fill))) == to_json(docx)


@pytest.mark.parametrize(
    ("format_id", "data"),
    [
        ("docx", lambda: ob.docx_bytes(_docx_structure)),
        ("pptx", _pptx_deck),
        ("xlsx", _xlsx_book),
    ],
)
def test_office_results_assemble_and_survive_the_json_round_trip__ING_110(
    format_id: str, data: Callable[[], bytes], tmp_path: Path
) -> None:
    path = tmp_path / f"file.{format_id}"
    path.write_bytes(data())
    options = ParseOptions()
    direct = _parse(format_id, path.read_bytes())
    through = InlineParseRunner().parse(format_id, path, options)
    assert to_json(through) == to_json(direct)
    assert from_json(json.loads(json.dumps(to_json(direct)))) == direct
    done = assemble(direct)
    assert len(done.blocks) == len(direct.blocks)
    for block in done.blocks:
        assert done.text[block.char_start : block.char_end] == block.text
        assert block.line_start is not None and block.line_end is not None


def test_office_parsers_declare_name_and_version_from_the_library__ING_100() -> None:
    import importlib.metadata

    for format_id, dist in [("docx", "python-docx"), ("pptx", "python-pptx"), ("xlsx", "openpyxl")]:
        parser = parser_for(format_id, ParseOptions())
        assert parser.name == dist
        # The library's version enters the fingerprint, so an upgrade marks documents stale; so
        # does the module's revision, 5 since FB-U16d changed what Office files give (ING-105).
        assert parser.version == f"11+{importlib.metadata.version(dist)}"
    assert parser_for("xlsx", ParseOptions()).name == parser_for("xlsx", ParseOptions()).name


@pytest.mark.slow
def test_parser_module_imports_no_office_library_at_load__ING_103() -> None:
    """The parent reads the parser's name and version without loading the third-party libraries:
    only `parse` imports them (the kickoff note on Task 15)."""
    from retrellysrag.ingest.parsers import office

    src = Path(office.__file__).resolve().parents[3]  # the tree under test (a scratch tree's too)
    code = (
        f"import sys; sys.path.insert(0, {str(src)!r})\n"
        "import retrellysrag.ingest.parsers as p, retrellysrag.ingest.formats as f\n"
        "o = f.ParseOptions()\n"
        "for fid in ('docx', 'pptx', 'xlsx'):\n"
        "    p.parser_for(fid, o)\n"
        "loaded = [m for m in ('docx', 'pptx', 'openpyxl', 'lxml') if m in sys.modules]\n"
        "print(loaded)\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


# --- ING-333: what is not read ----------------------------------------------------------------


def test_footnotes_text_boxes_comments_absent__ING_333() -> None:
    from docx.oxml import parse_xml

    markers = {
        "foot": "FOOTNOTE-TEXT-X",
        "box": "TEXTBOX-TEXT-X",
        "comment": "COMMENT-TEXT-X",
    }

    def fill(doc: Any) -> None:
        noted = doc.add_paragraph("Body with a note")
        noted._p.append(parse_xml(ob.footnote_reference_run()))
        boxed = doc.add_paragraph("Body with a box")
        ob.append_raw_run(boxed, ob.text_box_run(markers["box"]))
        commented = doc.add_paragraph("Body with a comment")
        doc.add_comment(runs=commented.runs, text=markers["comment"], author="Al", initials="A")
        doc.add_paragraph("Plain end")

    data = ob.add_footnote(ob.docx_bytes(fill), markers["foot"])
    for marker in markers.values():  # the fixture holds each text (the test is not vacuous)
        assert _holds(data, marker)
    names = set(ob.members_of(data))
    assert {"word/footnotes.xml", "word/comments.xml"} <= names
    result = _parse("docx", data)
    for marker in markers.values():
        assert marker not in _all_text(result)
        assert marker not in assemble(result).text
    assert [b.text for b in result.blocks] == [
        "Body with a note",
        "Body with a box",
        "Body with a comment",
        "Plain end",
    ]
    assert result.warnings == ()  # nothing dropped by ING-095: these are not hidden content


def test_comments_absent_from_pptx_and_xlsx_and_text_box_shapes_read__ING_333() -> None:
    """PowerPoint's legacy comments and Excel's cell comments and drawing text boxes are not read.
    A PowerPoint text box is a shape, and shape text is read (spec 03 section 8.3)."""
    from openpyxl.comments import Comment
    from pptx.util import Inches

    def fill_pptx(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = "T"
        slide.shapes.add_textbox(
            Inches(1), Inches(2), Inches(2), Inches(1)
        ).text_frame.text = "PPT-TEXTBOX-IS-READ"

    pptx = ob.add_ppt_comment(ob.pptx_bytes(fill_pptx), "PPT-COMMENT-X")
    assert _holds(pptx, "PPT-COMMENT-X")
    result = _parse("pptx", pptx)
    assert "PPT-COMMENT-X" not in _all_text(result)
    assert "PPT-TEXTBOX-IS-READ" in _all_text(result)

    def fill_xlsx(wb: Any) -> None:
        ws = wb.active
        ws["A1"] = "cell"
        ws["A1"].comment = Comment("XLSX-COMMENT-X", "Al")

    xlsx = ob.add_xlsx_text_box(ob.xlsx_bytes(fill_xlsx), "XLSX-TEXTBOX-X")
    assert _holds(xlsx, "XLSX-COMMENT-X") and _holds(xlsx, "XLSX-TEXTBOX-X")
    result = _parse("xlsx", xlsx)
    assert "XLSX-COMMENT-X" not in _all_text(result)
    assert "XLSX-TEXTBOX-X" not in _all_text(result)
    assert "cell" in _all_text(result)


def test_pptx_modern_threaded_comment_absent__ING_333() -> None:
    """PowerPoint's modern threaded comments (`ppt/comments/modernComment_*.xml`) are other parts
    and are not read (CH-137): the fixture holds one, its text is absent from the extracted text,
    and the slide's own shape text is still read."""
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = "T"
        slide.shapes.add_textbox(
            Inches(1), Inches(2), Inches(2), Inches(1)
        ).text_frame.text = "MODERN-SLIDE-TEXT-IS-READ"

    base = ob.pptx_bytes(fill)
    data = ob.add_modern_ppt_comment(base, "MODERN-COMMENT-X")
    members = ob.members_of(data)  # the fixture holds the comment (the test is not vacuous)
    assert (
        ob.MODERN_COMMENT_PART in members and b"MODERN-COMMENT-X" in members[ob.MODERN_COMMENT_PART]
    )
    assert not _holds(base, "MODERN-COMMENT-X")
    result = _parse("pptx", data)
    assert "MODERN-COMMENT-X" not in _all_text(result)
    assert "MODERN-COMMENT-X" not in assemble(result).text
    assert "MODERN-SLIDE-TEXT-IS-READ" in _all_text(result)
    assert _shape(result) == _shape(_parse("pptx", base))  # the comment changes nothing read


def test_entities_in_office_parts_are_inert__SEC_091(tmp_path: Path) -> None:
    """An external entity naming a file and a nested (billion-laughs) entity in a part, and in the
    core properties, read no file and expand nothing: a member holding a DOCTYPE is refused,
    `malformed_xml`, before `libxml2` reads it (owner, 2026-12-21; U16-Y1)."""
    from pptx.util import Inches

    secret = tmp_path / "secret.txt"
    secret.write_text("FILE-MARKER-XYZ", encoding="utf-8")

    def doctype(root: str) -> str:
        return (
            f'<!DOCTYPE {root} [<!ENTITY xxe SYSTEM "{secret.as_uri()}"><!ENTITY a "AAAA">'
            '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
            '<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
        )

    def inject(part: str, root: str, data: bytes) -> bytes:
        def edit(members: dict[str, bytes]) -> None:
            text = members[part].decode("utf-8")
            at = text.index(f"<{root}")
            text = text[:at] + doctype(root) + text[at:]
            members[part] = text.replace("PLACE", "&xxe;|&c;").encode("utf-8")

        return ob.edit_zip(data, edit)

    def pptx_fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
        box.text_frame.text = "PLACE"

    core = {"title": "PLACE", "author": "PLACE"}
    files = [
        ("docx", "word/document.xml", "w:document", ob.docx_bytes(
            lambda doc: doc.add_paragraph("PLACE"), core=core)),
        ("pptx", "ppt/slides/slide1.xml", "p:sld", ob.pptx_bytes(pptx_fill, core=core)),
        ("xlsx", "xl/worksheets/sheet1.xml", "worksheet", ob.xlsx_bytes(
            lambda wb: wb.active.__setitem__("A1", "PLACE"), core=core)),
    ]  # fmt: skip
    for format_id, part, root, built in files:
        data = inject("docProps/core.xml", "cp:coreProperties", inject(part, root, built))
        assert b"SYSTEM" in ob.members_of(data)[part]  # the fixture carries the entity
        assert _cause(_fails(format_id, data)) == "malformed_xml", format_id  # owner, 2026-12-21


# --- DAT-003: core properties -----------------------------------------------------------------

CORE = {
    "title": "Annual Report",
    "author": "R. Writer",
    "subject": "Finance",
    "keywords": "k1, k2",
    "description": "A short description",
    "last_modified_by": "Editor",
    "category": "Reports",
    **ob.core_dates(),
}
EXPECTED_PROPERTIES = {
    "subject": "Finance",
    "keywords": "k1, k2",
    "description": "A short description",
    "last_modified_by": "Editor",
    "category": "Reports",
}


def _core_fixtures() -> list[tuple[str, bytes]]:
    return [
        ("docx", ob.docx_bytes(_docx_structure, core=CORE)),
        ("pptx", ob.pptx_bytes(lambda prs: None, core=CORE)),
        ("xlsx", ob.xlsx_bytes(lambda wb: None, core=CORE)),
    ]


def _core_value(data: bytes, tag: str) -> str:
    """The text of one element of `docProps/core.xml`, read from the file as written."""
    from lxml import etree

    root = etree.fromstring(ob.members_of(data)["docProps/core.xml"])
    (found,) = [e for e in root.iter() if isinstance(e.tag, str) and e.tag.endswith("}" + tag)]
    assert found.text
    return found.text


def test_core_properties_supply_title_author_dates__DAT_003() -> None:
    for format_id, data in _core_fixtures():
        result = _parse(format_id, data)
        assert result.title == "Annual Report", format_id
        assert result.author == "R. Writer", format_id
        created = _core_value(data, "created")
        modified = _core_value(data, "modified")
        assert created == "2024-03-05T10:00:00Z"
        assert result.date_candidates == (
            RawDate("embedded_created", created, "dcterms:created"),
            RawDate("embedded_modified", modified, "dcterms:modified"),
        ), format_id
        assert dict(result.properties) == EXPECTED_PROPERTIES, format_id
        # Every value the fixture supplies is not null (DAT-003).
        assert None not in (result.title, result.author)
        assert all(v is not None for v in result.properties.values())


def test_core_properties_empty_are_null_not_guessed__DAT_003() -> None:
    def fill(doc: Any) -> None:
        doc.add_paragraph("text")

    empty = {"title": "", "author": "", "subject": "", "keywords": ""}
    for format_id, data in [
        ("docx", ob.docx_bytes(fill, core=empty)),
        ("pptx", ob.pptx_bytes(lambda prs: None, core=empty)),
    ]:
        result = _parse(format_id, data)
        assert (result.title, result.author) == (None, None), format_id
        assert "subject" not in result.properties and "keywords" not in result.properties
    # No core part at all: the metadata could not be read, so it is null and nothing fails.

    def drop_core(members: dict[str, bytes]) -> None:
        members.pop("docProps/core.xml")
        rels = members["_rels/.rels"].decode()
        members["_rels/.rels"] = re.sub(
            r"<Relationship [^>]*core-properties[^>]*/>", "", rels
        ).encode()

    bare = ob.edit_zip(ob.docx_bytes(fill), drop_core)
    result = _parse("docx", bare)
    assert (result.title, result.author, result.date_candidates) == (None, None, ())
    assert [b.text for b in result.blocks] == ["text"]


# --- SEC-092, ING-103: archive limits and damaged files ---------------------------------------


def _fails(format_id: str, data: bytes, **settings: object) -> RagError:
    with pytest.raises(RagError) as caught:
        _parse(format_id, data, **settings)
    assert caught.value.code == "ING_PARSE_FAILED"
    return caught.value


def _cause(error: RagError) -> object:
    assert error.detail is not None
    return error.detail["cause"]


def test_zip_bomb_and_malformed_office_fail__SEC_092(monkeypatch: pytest.MonkeyPatch) -> None:
    from retrellysrag.ingest.parsers import office
    from retrellysrag.security import zipcheck

    docx = ob.docx_bytes(_docx_structure)
    # The archive limits are read from the settings and applied through `check_zip` (SEC-092).
    seen: list[dict[str, object]] = []
    real = zipcheck.check_zip

    def spy(data: bytes, **kwargs: object) -> object:
        seen.append(kwargs)
        return real(data, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(office, "check_zip", spy)
    _parse(
        "docx",
        docx,
        **{"ingest.limits.max_archive_bytes": 5_000_000, "ingest.limits.max_archive_ratio": 77},
    )
    assert seen == [{"max_total_bytes": 5_000_000, "max_ratio": 77}]
    monkeypatch.undo()

    # Total size over the limit; the same file is fine under the default.
    assert (
        _cause(_fails("docx", docx, **{"ingest.limits.max_archive_bytes": 100}))
        == "archive_total_size"
    )
    assert _parse("docx", docx).blocks
    # Expansion ratio over the limit.
    bomb = ob.with_member(docx, "word/bomb.bin", b"\0" * (4 * 1024 * 1024))
    assert _cause(_fails("docx", bomb)) == "archive_ratio"
    assert _parse("docx", bomb, **{"ingest.limits.max_archive_ratio": 1_000_000}).blocks
    for format_id, data in [("pptx", _pptx_deck()), ("xlsx", _xlsx_book())]:
        assert (
            _cause(_fails(format_id, ob.with_member(data, "x/bomb.bin", b"\0" * 4_000_000)))
            == "archive_ratio"
        )
    # A member name that could leave the archive.
    evil = ob.with_member(docx, "../escape.xml", b"<x/>")
    assert _cause(_fails("docx", evil)) == "archive_member_name"
    # Not a zip at all (an encrypted Office file is a compound file, not a zip).
    assert _cause(_fails("docx", b"\xd0\xcf\x11\xe0" + b"\0" * 200)) == "not_a_zip"
    assert _cause(_fails("xlsx", b"")) == "not_a_zip"


def test_truncated_and_missing_parts_are_parse_failures__ING_103() -> None:
    docx = ob.docx_bytes(_docx_structure)
    pptx = _pptx_deck()
    xlsx = _xlsx_book()
    cases = [
        ("docx", ob.truncate_part(docx, "word/document.xml", 400)),
        ("pptx", ob.truncate_part(pptx, "ppt/slides/slide1.xml", 400)),
        ("xlsx", ob.truncate_part(xlsx, "xl/worksheets/sheet1.xml", 300)),
        ("docx", ob.truncate_part(docx, "docProps/core.xml", 100)),
    ]
    for format_id, data in cases:
        assert _cause(_fails(format_id, data)) == "malformed_xml", format_id
    for format_id, data, part in [
        ("docx", docx, "word/document.xml"),
        ("pptx", pptx, "ppt/presentation.xml"),
        ("xlsx", xlsx, "xl/workbook.xml"),
    ]:
        cut = ob.edit_zip(data, lambda m, part=part: m.pop(part))  # type: ignore[misc]
        assert _cause(_fails(format_id, cut)) == "missing_part", format_id


def test_unlisted_library_error_is_not_swallowed__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """The classifier maps an allow-list of what the libraries raise for a damaged file; any other
    error keeps its own type (the parse child then answers `ING_PARSE_FAILED`)."""
    import docx
    import pptx
    from openpyxl.utils import cell

    class Unexpected(RuntimeError):
        pass

    def boom(*args: object, **kwargs: object) -> object:
        raise Unexpected("unlisted")

    files = [
        ("docx", ob.docx_bytes(_docx_structure)),
        ("pptx", _pptx_deck()),
        ("xlsx", _xlsx_book()),
    ]
    monkeypatch.setattr(docx, "Document", boom)
    monkeypatch.setattr(pptx, "Presentation", boom)
    # The xlsx parser reads the parts itself and asks `openpyxl` only for pure functions of one
    # value, such as a cell's address, inside the classified call (FB-U16e).
    monkeypatch.setattr(cell, "coordinate_to_tuple", boom)
    for format_id, data in files:
        with pytest.raises(Unexpected):
            _parse(format_id, data)


def test_malformed_office_is_a_parse_failure_through_the_runner__ING_103(tmp_path: Path) -> None:
    path = tmp_path / "bad.docx"
    path.write_bytes(ob.truncate_part(ob.docx_bytes(_docx_structure), "word/document.xml", 400))
    with pytest.raises(RagError) as caught:
        InlineParseRunner().parse("docx", path, ParseOptions())
    assert caught.value.code == "ING_PARSE_FAILED"


@pytest.mark.slow
def test_office_formats_parse_in_the_real_pool_child__ING_103(tmp_path: Path) -> None:
    """The three parsers load by static import in a real parse child and answer what the parent
    would get in process; a zip bomb ends that document `ING_PARSE_FAILED` in the child."""
    files = {
        "docx": ob.docx_bytes(_docx_structure),
        "pptx": _pptx_deck(),
        "xlsx": _xlsx_book(),
    }
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    try:
        for format_id, data in files.items():
            path = tmp_path / f"file.{format_id}"
            path.write_bytes(data)
            got = pool.parse(format_id, path, ParseOptions())
            assert to_json(got) == to_json(_parse(format_id, data)), format_id
        bomb = tmp_path / "bomb.docx"
        bomb.write_bytes(ob.with_member(files["docx"], "word/bomb.bin", b"\0" * (4 * 1024 * 1024)))
        with pytest.raises(RagError) as caught:
            pool.parse("docx", bomb, ParseOptions())
        assert caught.value.code == "ING_PARSE_FAILED"
    finally:
        pool.close()


# --- FB-U16a: bounded work (U16-F2) ---------------------------------------------------------------

PEAK_BYTES = 100 * 1024 * 1024  # the exit test's bound on traced and on resident memory
CASE_SECONDS = 2.0  # the exit test's bound on one parse; the fixed parser takes milliseconds
FAR = "XFD1048576"  # the last cell of a sheet: 17,179,869,184 positions from A1


class _Overrun(BaseException):
    """The watchdog stopped a parse that went past the memory or time bound. A `BaseException`,
    so that no `except Exception` in a library swallows it."""


def _bounded(run: Callable[[], object]) -> tuple[object, int, float]:
    """`run()` under a watchdog: a thread polls the traced peak, the process's resident memory
    (RSS: `libxml2` allocates outside `tracemalloc`'s sight, U16-T2) and the time, and interrupts
    the parse (`_Overrun`) as soon as a bound is passed, and again at every poll until the parse
    has stopped, so a parser that iterates or allocates without bound fails the test instead of
    exhausting the machine. Returns the result (or the `RagError` raised), the larger of the
    traced peak and the growth of resident memory over its value at the start, and the time
    taken. Resident memory a worker freed earlier may be reused without growing, so the growth
    is a lower bound on what the parse held."""
    import _thread
    import signal
    import threading
    import time
    import tracemalloc

    import psutil

    process = psutil.Process()
    rss_start = process.memory_info().rss
    rss_peak = [rss_start]

    def interrupt(signum: int, frame: object) -> None:
        if not done.is_set():  # an interrupt delivered after the parse stopped is dropped
            raise _Overrun

    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    tracemalloc.reset_peak()
    done = threading.Event()
    previous = signal.signal(signal.SIGINT, interrupt)
    tripped: list[str] = []
    start = time.monotonic()

    def watch() -> None:
        while not done.wait(0.005):
            peak = tracemalloc.get_traced_memory()[1]
            rss_peak[0] = max(rss_peak[0], process.memory_info().rss)
            grown = rss_peak[0] - rss_start
            if max(peak, grown) > PEAK_BYTES or time.monotonic() - start > CASE_SECONDS:
                tripped.append(f"peak={peak} rss+={grown} after {time.monotonic() - start:.2f} s")
                _thread.interrupt_main(signal.SIGINT)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        try:
            outcome: object = run()
        except RagError as error:
            outcome = error
        elapsed = time.monotonic() - start
        rss_peak[0] = max(rss_peak[0], process.memory_info().rss)
        peak = max(tracemalloc.get_traced_memory()[1], rss_peak[0] - rss_start)
    except _Overrun:
        done.set()
        pytest.fail(f"the parse passed its bound: {tripped[:1]}")
    finally:
        done.set()
        watcher.join()
        time.sleep(0)  # a pending interrupt is delivered here, to the handler that drops it
        signal.signal(signal.SIGINT, previous)
        if not was_tracing:
            tracemalloc.stop()
    assert signal.getsignal(signal.SIGINT) is previous and tracemalloc.is_tracing() == was_tracing
    return outcome, peak, elapsed


def _xlsx_cells(cells: dict[str, object], extra: Callable[[Any], None] | None = None) -> bytes:
    def fill(wb: Any) -> None:
        ws = wb.active
        ws.title = "S"
        for ref, value in cells.items():
            ws[ref] = value
        if extra is not None:
            extra(ws)

    return ob.xlsx_bytes(fill)


SHEET = "xl/worksheets/sheet1.xml"


def _far_value() -> bytes:
    return _xlsx_cells({"A1": "a", FAR: "far"})


def _far_styled_cell() -> bytes:
    from openpyxl.styles import Font

    def style(ws: Any) -> None:
        ws[FAR].font = Font(bold=True)  # stored, styled, no value

    data = _xlsx_cells({"A1": "a", "B1": "b"}, style)
    assert f'<c r="{FAR}"' in ob.members_of(data)[SHEET].decode()
    return data


def _named_table(far_value: bool) -> bytes:
    from openpyxl.worksheet.table import Table

    def table(ws: Any) -> None:
        ws.add_table(Table(displayName="Big", ref="A1:B2"))

    cells: dict[str, object] = {"A1": "h1", "B1": "h2", "A2": "v1", "B2": "v2"}
    if far_value:
        cells[FAR] = "far"
    data = _xlsx_cells(cells, table)
    return ob.replace_all_in_part(data, "xl/tables/table1.xml", '"A1:B2"', f'"A1:{FAR}"')


def _huge_merge() -> bytes:
    data = _xlsx_cells({"A1": "x", "B2": "m", "A3": "end"}, lambda ws: ws.merge_cells("B2:C3"))
    return ob.replace_in_part(data, SHEET, 'ref="B2:C3"', f'ref="B2:{FAR}"')


def _huge_hyperlink() -> bytes:
    def link(ws: Any) -> None:
        ws["A1"].hyperlink = "http://example.invalid/"

    data = _xlsx_cells({"A1": "linked"}, link)
    return ob.replace_in_part(data, SHEET, 'ref="A1" r:id=', f'ref="A1:{FAR}" r:id=')


def _huge_comment() -> bytes:
    from openpyxl.comments import Comment

    def note(ws: Any) -> None:
        ws["A1"].comment = Comment("note", "x")

    data = _xlsx_cells({"A1": "noted"}, note)
    return ob.replace_in_part(data, "xl/comments/comment1.xml", 'ref="A1"', f'ref="A1:{FAR}"')


def _grid_span(span: int, keep_grid: bool) -> bytes:
    """A one-row Word table whose first cell states `w:gridSpan` `span`; `w:tblGrid` has two
    columns, or is removed."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "a"
        table.cell(0, 1).text = "b"
        tc = table.rows[0]._tr.tc_lst[0]
        tc.get_or_add_tcPr().append(parse_xml(f'<w:gridSpan xmlns:w="{ob.W_NS}" w:val="{span}"/>'))
        if not keep_grid:
            table._tbl.remove(table._tbl.find(qn("w:tblGrid")))

    return ob.docx_bytes(fill)


HUGE_SPAN = 20_000_000  # far above the cell limit; HEAD allocated 8 bytes for each position

# (format, builder, expected): a text the parse gives, the `detail.cause` it fails with, or the
# warning of a table dropped above the cell limit (U16-R6: the rest of the document is kept).
BOUNDED_CASES = {
    "xlsx_far_value": ("xlsx", _far_value, ("warning", "table_too_large=sheet:0/table:0")),
    "xlsx_far_styled_cell": ("xlsx", _far_styled_cell, ("text", "| a | b |")),
    "xlsx_huge_named_table_ref": (
        "xlsx",
        lambda: _named_table(False),
        ("text", "| h1 | h2 |\n| v1 | v2 |"),
    ),
    "xlsx_named_table_far_value": (
        "xlsx",
        lambda: _named_table(True),
        ("warning", "table_too_large=sheet:0/table:0"),
    ),
    "xlsx_huge_merge": ("xlsx", _huge_merge, ("text", "| x |  |\n|  | m |\n| end | m |")),
    "xlsx_huge_hyperlink_ref": ("xlsx", _huge_hyperlink, ("text", "| linked |")),
    "xlsx_huge_comment_ref": ("xlsx", _huge_comment, ("text", "| noted |")),
    "docx_grid_span_clipped": (
        "docx",
        lambda: _grid_span(HUGE_SPAN, True),
        ("text", "| a | a | b |"),
    ),
    "docx_grid_span_without_grid": (
        "docx",
        lambda: _grid_span(HUGE_SPAN, False),
        ("warning", "table_too_large=table:0"),
    ),
}


@pytest.mark.parametrize("case", list(BOUNDED_CASES))
def test_sparse_and_oversized_ranges_are_bounded__ING_103__SEC_092(case: str) -> None:
    """A few-kilobyte file states a range of up to 1.7 x 10^10 positions (a far value, a far
    styled cell, a huge named-table reference, merge, hyperlink or comment reference, a huge Word
    `w:gridSpan`). Only stored cells are read, ranges are clipped to the stored extent and to
    `w:tblGrid`, and a table or used range above the cell limit fails with its cause: each case
    finishes or fails within the memory and time bound (ING-103: never a hang; SEC-092's intent)."""
    format_id, build, (kind, expected) = BOUNDED_CASES[case]
    data = build()
    assert len(data) < 40 * 1024  # a small file (python-docx's own template is 36 KB)
    outcome, peak, elapsed = _bounded(lambda: _parse(format_id, data))
    assert peak < PEAK_BYTES and elapsed < CASE_SECONDS
    if kind == "cause":
        assert isinstance(outcome, RagError), outcome
        assert outcome.code == "ING_PARSE_FAILED" and _cause(outcome) == expected
    elif kind == "warning":
        assert isinstance(outcome, ParseResult), outcome
        assert expected in outcome.warnings
        assert not [b for b in outcome.blocks if b.kind == "table"]
    else:
        assert isinstance(outcome, ParseResult), outcome
        tables = [b for b in outcome.blocks if b.kind == "table"]
        assert [b.text for b in tables] == [expected]


def test_named_table_and_merge_are_clipped_to_the_stored_extent__ING_147() -> None:
    """The clipped range is the table's address, and a merge keeps its span inside it."""
    result, _, _ = _bounded(lambda: _parse("xlsx", _named_table(False)))
    assert isinstance(result, ParseResult)
    (table,) = [b for b in result.blocks if b.kind == "table"]
    assert table.native == {"sheet": "S", "cell_range": "A1:B2", "table_name": "Big"}
    assert table.table is not None and (table.table.rows, table.table.columns) == (2, 2)
    merged, _, _ = _bounded(lambda: _parse("xlsx", _huge_merge()))
    assert isinstance(merged, ParseResult)
    (grid_block,) = [b for b in merged.blocks if b.kind == "table"]
    assert grid_block.native == {"sheet": "S", "cell_range": "A1:B3"}
    grid = grid_block.table
    assert grid is not None
    assert [(c.row, c.column, c.row_span, c.col_span) for c in grid.cells if c.text == "m"] == [
        (1, 1, 2, 1)
    ]
    # A value stored inside a merge (not its first cell) is not a cell of its own: the merge's
    # text fills its positions, as Excel shows it.
    stored = ob.replace_in_part(
        _xlsx_cells({"A1": "w", "B1": "COVERED-VALUE", "A2": "z"}),
        SHEET,
        "</sheetData>",
        '</sheetData><mergeCells count="1"><mergeCell ref="A1:B1"/></mergeCells>',
    )
    assert _holds(stored, "COVERED-VALUE")
    (covered,) = [b for b in _parse("xlsx", stored).blocks if b.kind == "table"]
    assert covered.text == "| w | w |\n| z |  |"


def test_overlapping_spans_and_merges_count_against_the_limit__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spans that overlap cost work beyond the table's positions: the positions they cover,
    counted with repeats, are held to the same cell limit (lowered here to keep the file small)."""
    from pptx.util import Inches

    from retrellysrag.ingest.parsers import office

    def deck(overlap: bool) -> bytes:
        def fill(prs: Any) -> None:
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            shape = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(2), Inches(1))
            for r in range(2):
                for c in range(2):
                    cell = shape.table.cell(r, c)
                    cell.text = f"{r}{c}"
                    tc = cell._tc
                    if overlap:  # every cell claims the whole table
                        tc.set("rowSpan", "2")
                        tc.set("gridSpan", "2")

        return ob.pptx_bytes(fill)

    def sheet(merges: int) -> bytes:
        data = _xlsx_cells({"A1": "a", "C3": "c"}, lambda ws: ws.merge_cells("A1:B2"))
        # The same range stated again: merges that overlap (the library writes each range once).
        return ob.replace_in_part(
            data, SHEET, '<mergeCell ref="A1:B2"/>', '<mergeCell ref="A1:B2"/>' * merges
        )

    def tables(result: ParseResult) -> list[Block]:
        return [b for b in result.blocks if b.kind == "table"]

    monkeypatch.setattr(office, "MAX_TABLE_CELLS", 8)
    kept = _parse("pptx", deck(False))  # 4 positions, 4 covered
    assert len(tables(kept)) == 1 and kept.warnings == ()
    # 4 positions; clipped to the grid the spans cover 4 + 2 + 2 + 1 = 9: the table is dropped.
    dropped = _parse("pptx", deck(True))
    assert tables(dropped) == [] and dropped.warnings == ("table_too_large=table:0",)
    monkeypatch.setattr(office, "MAX_TABLE_CELLS", 12)
    kept = _parse("xlsx", sheet(3))  # 9 positions (A1:C3), 12 covered by merges
    assert len(tables(kept)) == 1 and kept.warnings == ()
    dropped = _parse("xlsx", sheet(4))  # 16 covered
    assert tables(dropped) == [] and dropped.warnings == ("table_too_large=sheet:0/table:0",)


# --- FB-U16a: content controls in tables (U16-F3) ---------------------------------------------


def _wrapped_table(wrapper: str) -> bytes:
    """A table with a plain row, a row wrapped in `wrapper`, and a row whose first cell is wrapped
    in `wrapper` and whose second cell holds a wrapped paragraph."""
    from docx.oxml import parse_xml

    ns = f'xmlns:w="{ob.W_NS}"'

    def wrap(inner: str, *, root: bool = False) -> str:
        declare = f" {ns}" if root else ""
        if wrapper == "sdt":
            return f"<w:sdt{declare}><w:sdtPr/><w:sdtContent>{inner}</w:sdtContent></w:sdt>"
        return f'<w:customXml{declare} w:element="field">{inner}</w:customXml>'

    def cell(text: str) -> str:
        return f"<w:tc><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"

    def fill(doc: Any) -> None:
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "plain-cell"
        table.cell(0, 1).text = "plain-cell-2"
        row = f"<w:tr>{cell('ROW-IN-' + wrapper)}{cell('row-two-b')}</w:tr>"
        table._tbl.append(parse_xml(wrap(row, root=True)))
        inside = f"<w:p><w:r><w:t>{wrapper.upper()}-IN-CELL</w:t></w:r></w:p>"
        third = f"<w:tr {ns}>{wrap(cell('CELL-IN-' + wrapper))}<w:tc>{wrap(inside)}</w:tc></w:tr>"
        table._tbl.append(parse_xml(third))

    return ob.docx_bytes(fill)


def test_docx_content_controls_in_tables_are_read__ING_110() -> None:
    """`w:sdt/w:sdtContent` and `w:customXml` are transparent around a row, around a cell and
    inside a cell: each text is in its row and column, and the grid has three rows."""
    for wrapper in ("sdt", "customXml"):
        data = _wrapped_table(wrapper)
        markers = [f"ROW-IN-{wrapper}", f"CELL-IN-{wrapper}", f"{wrapper.upper()}-IN-CELL"]
        for marker in markers:
            assert _holds(data, marker)
        (block,) = _parse("docx", data).blocks
        assert block.text == (
            "| plain-cell | plain-cell-2 |\n"
            f"| ROW-IN-{wrapper} | row-two-b |\n"
            f"| CELL-IN-{wrapper} | {wrapper.upper()}-IN-CELL |"
        ), wrapper
        grid = block.table
        assert grid is not None and (grid.rows, grid.columns) == (3, 2), wrapper
        placed = {c.text: (c.row, c.column) for c in grid.cells}
        assert [placed[m] for m in markers] == [(1, 0), (2, 0), (2, 1)], wrapper


def test_docx_content_control_and_custom_xml_blocks_in_the_body__ING_110() -> None:
    """A body-level `w:customXml` is as transparent as a body-level content control."""
    from docx.oxml import parse_xml

    def fill(doc: Any) -> None:
        doc.add_paragraph("Before")
        wrapped = parse_xml(
            f'<w:customXml xmlns:w="{ob.W_NS}" w:element="block">'
            "<w:p><w:r><w:t>Inside custom XML</w:t></w:r></w:p></w:customXml>"
        )
        doc.element.body.insert(1, wrapped)
        doc.add_paragraph("After")

    result = _parse("docx", ob.docx_bytes(fill))
    assert [b.text for b in result.blocks] == ["Before", "Inside custom XML", "After"]


# --- FB-U16a: hidden through the defaults and the table style (U16-F4, U16-F5 c) --------------


def test_docx_hidden_by_document_defaults_dropped__ING_095() -> None:
    """`w:vanish` in `w:docDefaults/w:rPrDefault` hides every run that does not say otherwise
    (after the run, its character style and its paragraph style); a run's explicit
    `w:val="0"` keeps it visible."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        defaults = doc.styles.element.find(qn("w:docDefaults"))
        rpr = defaults.find(f"{qn('w:rPrDefault')}/{qn('w:rPr')}")
        rpr.append(parse_xml(f'<w:vanish xmlns:w="{ob.W_NS}"/>'))
        doc.add_paragraph().add_run("Before").font.hidden = False
        doc.add_paragraph("HIDDEN-BY-DEFAULTS")
        doc.add_paragraph().add_run("After").font.hidden = False

    data = ob.docx_bytes(fill)
    assert _holds(data, "HIDDEN-BY-DEFAULTS")
    assert b"<w:vanish/>" in ob.members_of(data)["word/styles.xml"]
    result = _parse("docx", data)
    assert [(b.text, _flags(b)) for b in result.blocks] == [("Before", [FLAG]), ("After", [FLAG])]
    assert result.warnings == ("hidden_dropped=1",)
    # `w:val="0"` in the defaults states the text is shown.
    shown = ob.replace_in_part(data, "word/styles.xml", "<w:vanish/>", '<w:vanish w:val="0"/>')
    result = _parse("docx", shown)
    assert [b.text for b in result.blocks] == ["Before", "HIDDEN-BY-DEFAULTS", "After"]
    assert result.warnings == ()


def test_docx_hidden_by_table_style_dropped__ING_095() -> None:
    """A table style's `w:vanish` hides the runs of its table that do not say otherwise; it does
    not reach paragraphs outside the table."""
    from docx.enum.style import WD_STYLE_TYPE

    def fill(doc: Any) -> None:
        style = doc.styles.add_style("Hidden Table", WD_STYLE_TYPE.TABLE)
        style.font.hidden = True
        doc.add_paragraph("Outside")
        table = doc.add_table(rows=1, cols=2)
        table.style = "Hidden Table"
        table.cell(0, 0).text = "TABLE-STYLE-HIDDEN"
        table.cell(0, 1).paragraphs[0].add_run("seen").font.hidden = False

    data = ob.docx_bytes(fill)
    assert _holds(data, "TABLE-STYLE-HIDDEN")
    result = _parse("docx", data)
    assert [(b.text, _flags(b)) for b in result.blocks] == [
        ("Outside", []),
        ("|  | seen |", [FLAG]),
    ]
    assert result.warnings == ("hidden_dropped=1",)


def test_docx_table_of_only_hidden_text_is_counted_and_flags_neighbours__ING_095() -> None:
    def fill(doc: Any) -> None:
        doc.add_paragraph("Before")
        table = doc.add_table(rows=1, cols=1)
        table.cell(0, 0).paragraphs[0].add_run("SECRET-TABLE").font.hidden = True
        doc.add_paragraph("After")

    data = ob.docx_bytes(fill)
    assert _holds(data, "SECRET-TABLE")
    result = _parse("docx", data)
    assert [(b.kind, b.text, _flags(b)) for b in result.blocks] == [
        ("paragraph", "Before", [FLAG]),
        ("paragraph", "After", [FLAG]),
    ]
    assert result.warnings == ("hidden_dropped=1",)


# --- FB-U16a: an Excel table without a header row (U16-F5 d) ----------------------------------


def test_xlsx_named_table_without_header_row__ING_140() -> None:
    from openpyxl.worksheet.table import Table

    def table(ws: Any) -> None:
        ws.add_table(Table(displayName="NoHead", ref="A1:B2", headerRowCount=0))

    data = _xlsx_cells({"A1": "r1a", "B1": "r1b", "A2": "r2a", "B2": "r2b"}, table)
    assert b'headerRowCount="0"' in ob.members_of(data)["xl/tables/table1.xml"]
    (block,) = [b for b in _parse("xlsx", data).blocks if b.kind == "table"]
    assert block.table is not None and block.table.header_rows == 0
    assert not any(c.is_header for c in block.table.cells)


# --- FB-U16a: the core part named by the package relationship (U16-F6) ------------------------


def test_core_properties_found_through_the_package_relationship__DAT_003() -> None:
    """Open Packaging Conventions name the core-properties part through the package relationship
    (`_rels/.rels`); .NET's packaging library writes it under `package/services/...`."""
    moved = "package/services/metadata/core-properties/abc123.psmdcp"
    fixtures = _core_fixtures()
    cases = [(f, d, absolute) for (f, d), absolute in zip(fixtures, ("/", "", "/"), strict=True)]
    # Part names compare without regard to case: the relationship may name the part in another
    # case than the zip member (an `.xlsx`: the other libraries look the part up by exact name).
    cases.append(("xlsx", fixtures[2][1], "upper"))
    for format_id, data, form in cases:
        moved_data = ob.move_core_part(data, moved, absolute_target=form == "/")
        if form == "upper":
            moved_data = ob.replace_in_part(
                moved_data, "_rels/.rels", f'Target="{moved}"', f'Target="{moved.upper()}"'
            )
        assert "docProps/core.xml" not in ob.members_of(moved_data)
        assert b"Annual Report" in ob.members_of(moved_data)[moved]
        result = _parse(format_id, moved_data)
        assert (result.title, result.author) == ("Annual Report", "R. Writer"), format_id
        kinds = [d.kind for d in result.date_candidates]
        assert kinds == ["embedded_created", "embedded_modified"], format_id
        assert all(d.raw_text for d in result.date_candidates), format_id
        assert dict(result.properties) == EXPECTED_PROPERTIES, format_id


def test_core_properties_fall_back_to_the_usual_part_name__DAT_003() -> None:
    """With no core-properties relationship, `docProps/core.xml` is read; a relationship to a
    part the archive lacks falls back the same way (an `.xlsx`: `python-docx` and `python-pptx`
    refuse a package with a dangling relationship)."""

    def drop_relationship(members: dict[str, bytes]) -> None:
        rels = members["_rels/.rels"].decode()
        members["_rels/.rels"] = re.sub(
            r"<Relationship [^>]*core-properties[^>]*/>", "", rels
        ).encode()

    def dangling(members: dict[str, bytes]) -> None:
        rels = members["_rels/.rels"].decode()
        members["_rels/.rels"] = rels.replace("docProps/core.xml", "missing/core.xml").encode()

    cases = [
        ("docx", drop_relationship, ob.docx_bytes(_docx_structure, core=CORE)),
        ("xlsx", drop_relationship, ob.xlsx_bytes(lambda wb: None, core=CORE)),
        ("xlsx", dangling, ob.xlsx_bytes(lambda wb: None, core=CORE)),
    ]
    for format_id, edit, built in cases:
        data = ob.edit_zip(built, edit)
        assert "docProps/core.xml" in ob.members_of(data)
        assert b"core-properties" not in ob.members_of(data)["_rels/.rels"] or (
            b"missing/core.xml" in ob.members_of(data)["_rels/.rels"]
        )
        result = _parse(format_id, data)
        assert (result.title, result.author) == ("Annual Report", "R. Writer"), edit.__name__


# --- FB-U16a: Word headers, footers and endnotes (spec review p2-ch111-115 F8) ----------------


def test_word_headers_footers_and_endnotes_absent__ING_333() -> None:
    """Headers, footers and endnotes are other parts of a Word file and are not read."""
    from docx.oxml import parse_xml

    markers = {"header": "HEADER-TEXT-X", "footer": "FOOTER-TEXT-X", "end": "ENDNOTE-TEXT-X"}

    def fill(doc: Any) -> None:
        section = doc.sections[0]
        section.header.paragraphs[0].text = markers["header"]
        section.footer.paragraphs[0].text = markers["footer"]
        noted = doc.add_paragraph("Body with an endnote")
        noted._p.append(parse_xml(ob.endnote_reference_run()))
        doc.add_paragraph("Plain end")

    data = ob.add_endnote(ob.docx_bytes(fill), markers["end"])
    members = ob.members_of(data)
    parts = {"header": "word/header1.xml", "footer": "word/footer1.xml", "end": "word/endnotes.xml"}
    for key, part in parts.items():  # each part exists and holds its text
        assert markers[key].encode() in members[part], part
    result = _parse("docx", data)
    for marker in markers.values():
        assert marker not in _all_text(result)
        assert marker not in assemble(result).text
    assert [b.text for b in result.blocks] == ["Body with an endnote", "Plain end"]
    assert result.warnings == ()


# --- FB-U16a: hidden PowerPoint shapes and slides, very hidden sheets (U16-F10) ---------------


def test_pptx_and_xlsx_hidden_content_dropped_and_counted__ING_095() -> None:
    """A shape with `hidden="1"` (a group's members with it), a slide with `show="0"` (its notes
    too) and a sheet with `state="veryHidden"` are dropped, each counted once, and the blocks
    around the place they were dropped from carry the flag."""
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        one = prs.slides.add_slide(prs.slide_layouts[5])
        one.shapes.title.text = "Visible slide"
        box = one.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
        box.text_frame.text = "visible shape"
        secret = one.shapes.add_textbox(Inches(1), Inches(2), Inches(2), Inches(1))
        secret.text_frame.text = "HIDDEN-SHAPE-TEXT"
        secret._element.nvSpPr.cNvPr.set("hidden", "1")
        group = one.shapes.add_group_shape()
        member = group.shapes.add_textbox(Inches(1), Inches(3), Inches(2), Inches(1))
        member.text_frame.text = "HIDDEN-GROUP-TEXT"
        group._element.nvGrpSpPr.cNvPr.set("hidden", "1")
        after = one.shapes.add_textbox(Inches(1), Inches(4), Inches(2), Inches(1))
        after.text_frame.text = "after shape"
        two = prs.slides.add_slide(prs.slide_layouts[5])
        two.shapes.title.text = "HIDDEN-SLIDE-TITLE"
        two.shapes.add_textbox(
            Inches(1), Inches(1), Inches(2), Inches(1)
        ).text_frame.text = "HIDDEN-SLIDE-TEXT"
        two.notes_slide.notes_text_frame.text = "HIDDEN-SLIDE-NOTES"
        two._element.set("show", "0")
        three = prs.slides.add_slide(prs.slide_layouts[5])
        three.shapes.title.text = "Last slide"
        empty = three.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
        empty._element.nvSpPr.cNvPr.set("hidden", "1")  # hidden, but holds no text: not counted
        blank = prs.slides.add_slide(prs.slide_layouts[6])  # hidden, but holds no text
        blank._element.set("show", "0")
        four = prs.slides.add_slide(prs.slide_layouts[5])
        four.shapes.title.text = "HIDDEN-TITLE-TEXT"
        four.shapes.title._element.nvSpPr.cNvPr.set("hidden", "1")
        four.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1)).text_frame.text = "tail"

    deck = ob.pptx_bytes(fill)
    markers = ["HIDDEN-SHAPE-TEXT", "HIDDEN-GROUP-TEXT", "HIDDEN-SLIDE-TITLE"]
    markers += ["HIDDEN-SLIDE-TEXT", "HIDDEN-SLIDE-NOTES", "HIDDEN-TITLE-TEXT"]
    for marker in markers:
        assert _holds(deck, marker)
    result = _parse("pptx", deck)
    assert not any(m in _all_text(result) for m in markers)
    assert [(b.text, _flags(b)) for b in result.blocks] == [
        ("Visible slide", []),
        ("visible shape", [FLAG]),
        ("after shape", [FLAG]),
        ("Last slide", [FLAG]),
        ("tail", [FLAG]),
    ]
    assert [b.native.get("slide") for b in result.blocks] == [1, 1, 1, 3, 5]
    assert result.blocks[-1].heading_path == ()  # a hidden title gives no heading
    # The shape, the group, the slide and the hidden title; the empty hidden shape and the empty
    # hidden slide are not counted.
    assert result.warnings == ("hidden_dropped=4",)

    def book(wb: Any) -> None:
        first = wb.active
        first.title = "Visible"
        first["A1"] = "visible"
        secret = wb.create_sheet("Secret")
        secret["A1"] = "VERYHIDDEN-SHEET-TEXT"
        secret.sheet_state = "veryHidden"
        wb.create_sheet("After")["A1"] = "after"

    workbook = ob.xlsx_bytes(book)
    assert _holds(workbook, "VERYHIDDEN-SHEET-TEXT")
    sheets = _parse("xlsx", workbook)
    assert "VERYHIDDEN" not in _all_text(sheets) and "Secret" not in _all_text(sheets)
    assert [(b.text, _flags(b)) for b in sheets.blocks] == [
        ("Visible", []),
        ("| visible |", [FLAG]),
        ("After", [FLAG]),
        ("| after |", []),
    ]
    assert sheets.warnings == ("hidden_dropped=1",)


def test_xlsx_hidden_sheets_rows_and_columns_still_read__ING_095() -> None:
    """An ordinary hidden sheet, a hidden row and a hidden column are routine data (a lookup
    table) that a user can unhide from the menu: they are read, with no flag and no count."""

    def book(wb: Any) -> None:
        first = wb.active
        first.title = "Main"
        for ref, value in {"A1": "a", "B1": "HIDDEN-COLUMN", "A2": "HIDDEN-ROW", "B2": "d"}.items():
            first[ref] = value
        first.row_dimensions[2].hidden = True
        first.column_dimensions["B"].hidden = True
        lookup = wb.create_sheet("Lookup")
        lookup["A1"] = "HIDDEN-SHEET"
        lookup.sheet_state = "hidden"

    data = ob.xlsx_bytes(book)
    assert b'state="hidden"' in ob.members_of(data)["xl/workbook.xml"]
    result = _parse("xlsx", data)
    assert [b.text for b in result.blocks] == [
        "Main",
        "| a | HIDDEN-COLUMN |\n| HIDDEN-ROW | d |",
        "Lookup",
        "| HIDDEN-SHEET |",
    ]
    assert all("flags" not in b.native for b in result.blocks)
    assert result.warnings == ()


# --- Task 23: the shared serializer (U16 hand-off, Task 18 deviations 4 and 12) ----------------


def _table_blocks(result: ParseResult) -> list[Block]:
    blocks = [b for b in result.blocks if b.kind == "table"]
    assert blocks and all(b.table is not None for b in blocks)
    return blocks


def _wide_docx() -> bytes:
    def fill(doc: Any) -> None:
        table = doc.add_table(rows=3, cols=4)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Head|er"
        table.cell(0, 2).text = ""
        table.cell(0, 3).text = "D"
        for c, text in enumerate(["a", "x|y", "two\nlines", ""]):
            table.cell(1, c).text = text
        table.cell(2, 0).merge(table.cell(2, 3)).text = "all"

    return ob.docx_bytes(fill)


def _wide_pptx() -> bytes:
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        shape = slide.shapes.add_table(3, 4, Inches(1), Inches(2), Inches(6), Inches(2))
        table = shape.table
        table.cell(0, 0).merge(table.cell(0, 1))
        table.cell(0, 0).text = "Head|er"
        table.cell(0, 3).text = "D"
        for c, text in enumerate(["a", "x|y", "two\nlines", ""]):
            table.cell(1, c).text = text
        table.cell(2, 0).merge(table.cell(2, 3))
        table.cell(2, 0).text = "all"

    return ob.pptx_bytes(fill)


def test_office_table_text_is_the_shared_serializer__ING_141() -> None:
    """The text of every Office table block is `ingest.tables.serialize_rows` of its own grid,
    one row a line, in the pipe form and (with a lower `wide_columns`) the wide form: the parser
    has no serializer of its own (Task 18 deviation 4)."""
    from retrellysrag.ingest.tables import serialize_rows

    fixtures = {
        "docx": _wide_docx(),
        "pptx": _wide_pptx(),
        "xlsx": _xlsx_book(),
    }
    for format_id, data in fixtures.items():
        for wide in (12, 3):
            result = _parse(format_id, data, **{"ingest.tables.wide_columns": wide})
            for block in _table_blocks(result):
                assert block.table is not None
                assert block.text == "\n".join(serialize_rows(block.table, wide_columns=wide)), (
                    format_id,
                    wide,
                )
    # The fixtures reach both forms and the merged and escaped cells the rule names.
    pipe = _table_blocks(_parse("docx", _wide_docx()))[0].text
    assert pipe.splitlines()[0] == "| Head\\|er | Head\\|er |  | D |"
    assert pipe.splitlines()[1] == "| a | x\\|y | two lines |  |"
    wide_text = _table_blocks(_parse("docx", _wide_docx(), **{"ingest.tables.wide_columns": 3}))
    assert wide_text[0].text.splitlines()[2] == "Head\\|er: all; Head\\|er: all; 3: all; D: all"


# --- FB-U16c: the document budget (U16-R1) -------------------------------------------------------

LONG = "L" * 2000  # one cell's text; a span repeats it in every position it covers (ING-141)
SMALL_FILE = 64 * 1024  # each budget fixture is a small file


def _merge_with_long_text() -> bytes:
    """`A1` holds 2,000 characters and is merged over `A1:P65536`: 2**20 positions, which the cell
    limit allows, and about 2.1 x 10**9 characters of table text."""
    data = _xlsx_cells({"A1": LONG, "P65536": "end"}, lambda ws: ws.merge_cells("A1:B2"))
    return ob.replace_in_part(data, SHEET, 'ref="A1:B2"', 'ref="A1:P65536"')


def _span_with_long_text() -> bytes:
    """One Word cell of 2,000 characters with `w:gridSpan` 2**20 and no `w:tblGrid`."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        table = doc.add_table(rows=1, cols=1)
        table.cell(0, 0).text = LONG
        tc = table.rows[0]._tr.tc_lst[0]
        tc.get_or_add_tcPr().append(parse_xml(f'<w:gridSpan xmlns:w="{ob.W_NS}" w:val="{2**20}"/>'))
        table._tbl.remove(table._tbl.find(qn("w:tblGrid")))

    return ob.docx_bytes(fill)


def _many_word_tables(count: int = 400, span: int = 2**16) -> bytes:
    """`count` one-cell Word tables, each spanning `span` columns (within the cell limit, so each
    table alone is allowed): together far more positions than a document may hold."""
    from docx.oxml import parse_xml

    table = (
        f'<w:tbl xmlns:w="{ob.W_NS}"><w:tblPr/><w:tr><w:tc><w:tcPr>'
        f'<w:gridSpan w:val="{span}"/></w:tcPr><w:p><w:r><w:t>a</w:t></w:r></w:p></w:tc></w:tr>'
        "</w:tbl>"
    )

    def fill(doc: Any) -> None:
        body = doc.element.body
        for _ in range(count):
            body.insert(len(body) - 1, parse_xml(table))  # before the section properties

    return ob.docx_bytes(fill)


def _sheet_listed_many_times() -> bytes:
    """One worksheet of 65,536 positions that `workbook.xml` lists 401 times."""
    return ob.repeat_sheet_entries(_xlsx_cells({"A1": "first", "P4096": "last"}), 400)


def _table_part_listed_many_times() -> bytes:
    """One named table of 65,536 positions that its sheet lists 401 times."""
    from openpyxl.worksheet.table import Table

    def table(ws: Any) -> None:
        ws.add_table(Table(displayName="T", ref="A1:B2"))

    data = _xlsx_cells({"A1": "h1", "B1": "h2", "A2": "v", "P4096": "last"}, table)
    data = ob.replace_all_in_part(data, "xl/tables/table1.xml", '"A1:B2"', '"A1:P4096"')
    return ob.repeat_table_parts(data, 400)


# (format, builder, expected): the `detail.cause` the parse fails with, or the table count of a
# document whose repeated part is read once.
BUDGET_CASES: dict[str, tuple[str, Callable[[], bytes], tuple[str, object]]] = {
    "xlsx_merge_with_long_text": ("xlsx", _merge_with_long_text, ("cause", "document_too_large")),
    "docx_span_with_long_text": ("docx", _span_with_long_text, ("cause", "document_too_large")),
    "docx_many_tables": ("docx", _many_word_tables, ("cause", "document_too_large")),
    "xlsx_sheet_listed_401_times": ("xlsx", _sheet_listed_many_times, ("tables", 1)),
    "xlsx_table_part_listed_401_times": ("xlsx", _table_part_listed_many_times, ("tables", 1)),
}


@pytest.mark.parametrize("case", list(BUDGET_CASES))
def test_document_budget_bounds_the_work_of_a_document__ING_103__SEC_092(case: str) -> None:
    """The work and the text of one Office document are bounded by document budgets, whatever
    its tables, sheets, merges and spans (U16-R1): a merged cell's or a span's text counted in
    every position it fills, many tables each within the cell limit, one worksheet part listed
    as many sheets and one table part listed many times (each read once). Each case finishes or
    fails `document_too_large` inside the memory and time bound."""
    format_id, build, (kind, expected) = BUDGET_CASES[case]
    data = build()
    assert len(data) < SMALL_FILE
    outcome, peak, elapsed = _bounded(lambda: _parse(format_id, data))
    assert peak < PEAK_BYTES and elapsed < CASE_SECONDS
    if kind == "cause":
        assert isinstance(outcome, RagError), outcome
        assert outcome.code == "ING_PARSE_FAILED" and _cause(outcome) == expected
        return
    assert isinstance(outcome, ParseResult), outcome
    tables = [b for b in outcome.blocks if b.kind == "table"]
    assert len(tables) == expected
    assert [b.text for b in outcome.blocks if b.kind == "heading"] == ["S"]
    assert "last" in tables[0].text


def test_document_budget_counts_every_block_and_table__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The character budget counts the text of every block (headings, paragraphs, list items,
    table text as serialized) and the position budget every table's rows x columns: a document
    exactly at either budget parses, one character or position over fails."""
    from retrellysrag.ingest.parsers import office

    budgets = (office.MAX_DOCUMENT_CHARS, office.MAX_DOCUMENT_POSITIONS)
    for format_id, data in (
        ("docx", ob.docx_bytes(_docx_structure)),
        ("pptx", _pptx_deck()),
        ("xlsx", _xlsx_book()),
    ):
        monkeypatch.setattr(office, "MAX_DOCUMENT_CHARS", budgets[0])
        monkeypatch.setattr(office, "MAX_DOCUMENT_POSITIONS", budgets[1])
        result = _parse(format_id, data)
        chars = sum(len(b.text) for b in result.blocks)
        positions = sum(b.table.rows * b.table.columns for b in result.blocks if b.table)
        assert positions and any(b.kind != "table" for b in result.blocks), format_id
        monkeypatch.setattr(office, "MAX_DOCUMENT_CHARS", chars)
        monkeypatch.setattr(office, "MAX_DOCUMENT_POSITIONS", positions)
        assert _parse(format_id, data).blocks == result.blocks, format_id
        monkeypatch.setattr(office, "MAX_DOCUMENT_CHARS", chars - 1)
        assert _cause(_fails(format_id, data)) == "document_too_large", format_id
        monkeypatch.setattr(office, "MAX_DOCUMENT_CHARS", chars)
        monkeypatch.setattr(office, "MAX_DOCUMENT_POSITIONS", positions - 1)
        assert _cause(_fails(format_id, data)) == "document_too_large", format_id


def test_document_budget_is_never_below_the_table_text__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A table's text is counted before it is built, so the count must never fall short of the
    text: wide (`name: value`) rows, an escaped pipe, a line break and spans that overlap. One
    character less than the text's length fails each of them."""
    from pptx.util import Inches

    from retrellysrag.ingest.parsers import office

    def overlapping(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        shape = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(2), Inches(1))
        for r in range(2):
            for c in range(2):
                cell = shape.table.cell(r, c)
                cell.text = f"cell {r}{c} | with a pipe"
                cell._tc.set("rowSpan", "2")
                cell._tc.set("gridSpan", "2")

    def wide(doc: Any) -> None:
        table = doc.add_table(rows=2, cols=3)
        for c, text in enumerate(["head a", "head|b", "head\nc"]):
            table.cell(0, c).text = text
        for c, text in enumerate(["x|y", "two\nlines", "z"]):
            table.cell(1, c).text = text

    def numbered(doc: Any) -> None:  # one row: no header row, so the names are the numbers
        table = doc.add_table(rows=1, cols=3)
        for c, text in enumerate(["x", "y", "z"]):
            table.cell(0, c).text = text

    for format_id, data, settings in (
        ("docx", ob.docx_bytes(numbered), {"ingest.tables.wide_columns": 2}),
        ("docx", ob.docx_bytes(wide), {"ingest.tables.wide_columns": 2}),
        ("docx", ob.docx_bytes(wide), {}),
        ("pptx", ob.pptx_bytes(overlapping), {}),
    ):
        result = _parse(format_id, data, **settings)
        assert [b.kind for b in result.blocks] == ["table"]
        monkeypatch.setattr(office, "MAX_DOCUMENT_CHARS", len(result.blocks[0].text) - 1)
        assert _cause(_fails(format_id, data, **settings)) == "document_too_large"
        monkeypatch.setattr(office, "MAX_DOCUMENT_CHARS", 2**24)


# --- FB-U16c: a table over the cell limit is dropped, the rest kept (U16-R6) --------------------


def test_table_over_the_cell_limit_is_dropped_and_the_rest_kept__ING_103() -> None:
    """A table above `MAX_TABLE_CELLS` positions is dropped with the warning
    `table_too_large=<position>`; every other sheet, table and paragraph of the document is read
    (U16-R6). The label is a position, never a sheet name, which is document text (U16-S7): Excel
    `sheet:<i>/table:<j>` (the sheet's place in the workbook and the table's among the sheet's
    tables, each from 0), Word `table:<n>` (`native.table`). Only the document budget fails a
    whole document."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def book(wb: Any) -> None:
        summary = wb.active
        summary.title = "Summary"
        summary["A1"] = "summary text"
        data = wb.create_sheet("Data")
        data["A1"] = "a"
        data[FAR] = "far"
        wb.create_sheet("Notes")["A1"] = "note text"

    result = _parse("xlsx", ob.xlsx_bytes(book))
    assert [(b.kind, b.text) for b in result.blocks] == [
        ("heading", "Summary"),
        ("table", "| summary text |"),
        ("heading", "Data"),
        ("heading", "Notes"),
        ("table", "| note text |"),
    ]
    assert result.warnings == ("table_too_large=sheet:1/table:0",)
    assert not any("Data" in warning for warning in result.warnings)

    def doc(document: Any) -> None:
        document.add_paragraph("Before")
        for text in ("dropped one", "kept one", "dropped two", "kept two"):
            table = document.add_table(rows=1, cols=1)
            table.cell(0, 0).text = text
            if text.startswith("dropped"):
                tc = table.rows[0]._tr.tc_lst[0]
                span = f'<w:gridSpan xmlns:w="{ob.W_NS}" w:val="{HUGE_SPAN}"/>'
                tc.get_or_add_tcPr().append(parse_xml(span))
                table._tbl.remove(table._tbl.find(qn("w:tblGrid")))
        document.add_paragraph("After")

    result = _parse("docx", ob.docx_bytes(doc))
    assert [(b.kind, b.text, b.table_id, b.native) for b in result.blocks] == [
        ("paragraph", "Before", None, {"paragraph": 0}),
        ("table", "| kept one |", "t1", {"table": 1}),
        ("table", "| kept two |", "t2", {"table": 3}),
        ("paragraph", "After", None, {"paragraph": 1}),
    ]
    assert result.warnings == ("table_too_large=table:0", "table_too_large=table:2")

    # Two named tables of one sheet, both over the limit: two warnings, told apart by position.
    from openpyxl.worksheet.table import Table

    def two_tables(ws: Any) -> None:
        ws.add_table(Table(displayName="First", ref="A1:A2"))
        ws.add_table(Table(displayName="Second", ref="C1:C2"))

    data = _xlsx_cells({"A1": "h1", "A2": "v1", "C1": "h2", "C2": "v2", FAR: "far"}, two_tables)
    data = ob.replace_all_in_part(data, "xl/tables/table1.xml", '"A1:A2"', f'"A1:{FAR}"')
    data = ob.replace_all_in_part(data, "xl/tables/table2.xml", '"C1:C2"', f'"C1:{FAR}"')
    result = _parse("xlsx", data)
    assert [b.kind for b in result.blocks] == ["heading"]
    assert result.warnings == (
        "table_too_large=sheet:0/table:0",
        "table_too_large=sheet:0/table:1",
    )


# --- FB-U16c: hidden text by table-style conditional formatting and the toggle rule (U16-R3) ----


def _table_style_doc(
    rows: list[list[str]],
    conditions: str,
    look: str | None,
    *,
    style_extra: str = "",
    base: str = "",
    base_extra: str = "",
) -> bytes:
    """`Before`, a table of `rows` in the table style `Cond` (whose conditional formats are the
    raw `w:tblStylePr` elements `conditions`, after `style_extra`, based on a style `Base` holding
    `base_extra` and then `base` when either is given), with the table's `w:tblLook` attributes
    `look` (none when None), then `After`."""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    ns = f'xmlns:w="{ob.W_NS}"'

    def fill(doc: Any) -> None:
        style = doc.styles.add_style("Cond", WD_STYLE_TYPE.TABLE)
        if base or base_extra:
            parent = doc.styles.add_style("Base", WD_STYLE_TYPE.TABLE)
            if base_extra:
                parent.element.append(parse_xml(base_extra.replace("<w:tblPr>", f"<w:tblPr {ns}>")))
            for xml in re.findall(r"<w:tblStylePr .*?</w:tblStylePr>", base):
                parent.element.append(
                    parse_xml(xml.replace("<w:tblStylePr ", f"<w:tblStylePr {ns} "))
                )
            style.base_style = parent
        if style_extra:
            style.element.append(parse_xml(style_extra.replace("<w:tblPr>", f"<w:tblPr {ns}>")))
        for xml in re.findall(r"<w:tblStylePr .*?</w:tblStylePr>", conditions):
            style.element.append(parse_xml(xml.replace("<w:tblStylePr ", f"<w:tblStylePr {ns} ")))
        doc.add_paragraph("Before")
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        table.style = "Cond"
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                table.cell(r, c).text = text
        tbl_pr = table._tbl.tblPr
        for old in tbl_pr.findall(qn("w:tblLook")):
            tbl_pr.remove(old)
        if look is not None:
            tbl_pr.append(parse_xml(f"<w:tblLook {ns} {look}/>"))
        doc.add_paragraph("After")

    return ob.docx_bytes(fill)


def _cond(kind: str, vanish: str = "<w:vanish/>") -> str:
    return f'<w:tblStylePr w:type="{kind}"><w:rPr>{vanish}</w:rPr></w:tblStylePr>'


TWO_BY_TWO = [["a", "b"], ["c", "d"]]
OFF = 'w:firstRow="0" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="1" w:noVBand="1"'

# (rows, conditional formats, tblLook attributes, extra style XML, base style XML) and the table
# text (None: every cell hidden, so the table vanishes and flags both neighbours) and the hidden
# count expected.
CONDITIONAL_CASES: dict[str, tuple[tuple[Any, ...], str | None, int]] = {
    "first_row_on": (
        ([["HIDDEN-FIRST-ROW"], ["body"]], _cond("firstRow"), 'w:firstRow="1" w:noHBand="1"'),
        "|  |\n| body |",
        1,
    ),
    "first_row_off": (
        ([["shown-first-row"], ["body"]], _cond("firstRow"), OFF),
        "| shown-first-row |\n| body |",
        0,
    ),
    "first_row_by_look_value": (
        ([["HIDDEN-FIRST-ROW"], ["body"]], _cond("firstRow"), 'w:val="0220"'),
        "|  |\n| body |",
        1,
    ),
    "last_row": (
        (TWO_BY_TWO, _cond("lastRow"), 'w:lastRow="1" w:noHBand="1" w:noVBand="1"'),
        "| a | b |\n|  |  |",
        2,
    ),
    "last_column": (
        (TWO_BY_TWO, _cond("lastCol"), 'w:lastColumn="1" w:noHBand="1" w:noVBand="1"'),
        "| a |  |\n| c |  |",
        2,
    ),
    "first_column": (
        (TWO_BY_TWO, _cond("firstCol"), 'w:firstColumn="1" w:noHBand="1" w:noVBand="1"'),
        "|  | b |\n|  | d |",
        2,
    ),
    "whole_table_then_first_row_shows": (
        (
            TWO_BY_TWO,
            _cond("wholeTable") + _cond("firstRow", '<w:vanish w:val="0"/>'),
            'w:firstRow="1" w:noHBand="1" w:noVBand="1"',
        ),
        "| a | b |\n|  |  |",
        2,
    ),
    "row_bands": (
        ([["r0"], ["r1"], ["r2"], ["r3"]], _cond("band1Horz"), 'w:firstRow="0" w:noHBand="0"'),
        "|  |\n| r1 |\n|  |\n| r3 |",
        2,
    ),
    "row_bands_after_the_first_row": (
        ([["r0"], ["r1"], ["r2"], ["r3"]], _cond("band1Horz"), 'w:firstRow="1" w:noHBand="0"'),
        "| r0 |\n|  |\n| r2 |\n|  |",
        2,
    ),
    "row_bands_off": (
        ([["r0"], ["r1"], ["r2"]], _cond("band1Horz"), 'w:firstRow="0" w:noHBand="1"'),
        "| r0 |\n| r1 |\n| r2 |",
        0,
    ),
    "row_bands_of_two": (
        (
            [["r0"], ["r1"], ["r2"], ["r3"]],
            _cond("band2Horz"),
            'w:firstRow="0" w:noHBand="0"',
            '<w:tblPr><w:tblStyleRowBandSize w:val="2"/></w:tblPr>',
        ),
        "| r0 |\n| r1 |\n|  |\n|  |",
        2,
    ),
    "column_bands": (
        ([["c0", "c1", "c2"]], _cond("band1Vert"), 'w:firstColumn="0" w:noVBand="0"'),
        "|  | c1 |  |",
        2,
    ),
    "corner_cell": (
        (TWO_BY_TWO, _cond("nwCell"), 'w:firstRow="1" w:firstColumn="1" w:noHBand="1"'),
        "|  | b |\n| c | d |",
        1,
    ),
    "corner_cell_needs_both": (
        (TWO_BY_TWO, _cond("nwCell"), 'w:firstRow="1" w:firstColumn="0" w:noHBand="1"'),
        "| a | b |\n| c | d |",
        0,
    ),
    "no_look_conditions_off": (
        (TWO_BY_TWO, _cond("firstRow") + _cond("band1Horz") + _cond("lastCol"), None),
        "| a | b |\n| c | d |",
        0,
    ),
    "no_look_whole_table_still_applies": (
        (TWO_BY_TWO, _cond("wholeTable"), None),
        None,
        4,
    ),
    "from_the_base_style": (
        (
            [["HIDDEN-FIRST-ROW"], ["body"]],
            "",
            'w:firstRow="1" w:noHBand="1"',
            "",
            _cond("firstRow"),
        ),
        "|  |\n| body |",
        1,
    ),
    # FB-U16d (U16-S6): each case below kills one fault the re-review planted.
    "column_bands_after_the_first_column": (  # Fa: bands counted from the column after it
        ([["c0", "c1", "c2", "c3"]], _cond("band1Vert"), 'w:firstColumn="1" w:noVBand="0"'),
        "| c0 |  | c2 |  |",
        2,
    ),
    "top_right_corner": (
        (
            TWO_BY_TWO,
            _cond("neCell"),
            'w:firstRow="1" w:lastColumn="1" w:noHBand="1" w:noVBand="1"',
        ),
        "| a |  |\n| c | d |",
        1,
    ),
    "top_right_corner_needs_the_last_column": (  # Fb: `neCell` needs `lastColumn` too
        (
            TWO_BY_TWO,
            _cond("neCell"),
            'w:firstRow="1" w:lastColumn="0" w:noHBand="1" w:noVBand="1"',
        ),
        "| a | b |\n| c | d |",
        0,
    ),
    "bottom_left_corner": (
        (
            TWO_BY_TWO,
            _cond("swCell"),
            'w:lastRow="1" w:firstColumn="1" w:noHBand="1" w:noVBand="1"',
        ),
        "| a | b |\n|  | d |",
        1,
    ),
    "last_row_not_banded": (  # Fj: a last row the look formats is not banded
        (
            [["r0"], ["r1"], ["r2"]],
            _cond("band1Horz"),
            'w:firstRow="0" w:lastRow="1" w:noHBand="0"',
        ),
        "|  |\n| r1 |\n| r2 |",
        1,
    ),
    "band_size_from_the_base_style": (  # Fl: the band size, too, is read along `basedOn`
        (
            [["r0"], ["r1"], ["r2"], ["r3"]],
            _cond("band2Horz"),
            'w:firstRow="0" w:noHBand="0"',
            "",
            "",
            '<w:tblPr><w:tblStyleRowBandSize w:val="2"/></w:tblPr>',
        ),
        "| r0 |\n| r1 |\n|  |\n|  |",
        2,
    ),
}


@pytest.mark.parametrize("case", list(CONDITIONAL_CASES))
def test_docx_hidden_by_conditional_table_style__ING_095(case: str) -> None:
    """ECMA-376 Part 1, 17.7.6 (table styles): a table style's conditional formatting
    (`w:tblStylePr`) applies its run properties to the cells its type names (whole table, column
    and row bands of the style's band size, first and last row, first and last column, the
    corner cells), in that order, a later format overriding an earlier one, each enabled by the
    table's `w:tblLook`. A run it hides is dropped and counted, and its table flagged (ING-095)."""
    (rows, conditions, look, *extra), text, hidden = CONDITIONAL_CASES[case]
    style_extra = extra[0] if extra else ""
    base = extra[1] if len(extra) > 1 else ""
    base_extra = extra[2] if len(extra) > 2 else ""
    data = _table_style_doc(
        rows, conditions, look, style_extra=style_extra, base=base, base_extra=base_extra
    )
    result = _parse("docx", data)
    blocks = [(b.kind, b.text, _flags(b)) for b in result.blocks]
    if text is None:
        assert blocks == [("paragraph", "Before", [FLAG]), ("paragraph", "After", [FLAG])], case
    else:
        assert blocks == [
            ("paragraph", "Before", []),
            ("table", text, [FLAG] if hidden else []),
            ("paragraph", "After", []),
        ], case
    assert result.warnings == ((f"hidden_dropped={hidden}",) if hidden else ()), case


def test_docx_vanish_is_a_toggle_across_style_levels__ING_095() -> None:
    """ECMA-376 Part 1, 17.7.3 (toggle properties) as Word applies it: `w:vanish` set in direct
    formatting is absolute; true in the document defaults is true; otherwise each style level
    takes the first value its `basedOn` chain states. A paragraph style that states a value sets
    the level to it, replacing the table style's level instead of toggling it ([MS-OI29500]
    2.1.258: "Word resets the value of the toggle property to the value specified by the
    paragraph style if a value is present"); the character style then toggles. So a character
    style's `w:val="0"` under a hidden paragraph style leaves the text hidden, a hidden paragraph
    and character style cancel, and in a hidden table a paragraph style's value decides."""
    from docx.enum.style import WD_STYLE_TYPE

    def fill(doc: Any) -> None:
        styles = doc.styles
        styles.add_style("HidePara", WD_STYLE_TYPE.PARAGRAPH).font.hidden = True
        styles.add_style("ShowPara", WD_STYLE_TYPE.PARAGRAPH).font.hidden = False
        child = styles.add_style("ChildPara", WD_STYLE_TYPE.PARAGRAPH)
        child.base_style = styles["HidePara"]
        child.font.hidden = False  # the first value on the chain: this level is off
        styles.add_style("ShowChar", WD_STYLE_TYPE.CHARACTER).font.hidden = False
        styles.add_style("HideChar", WD_STYLE_TYPE.CHARACTER).font.hidden = True
        styles.add_style("HideTable", WD_STYLE_TYPE.TABLE).font.hidden = True
        doc.add_paragraph("Visible start")
        doc.add_paragraph(style="HidePara").add_run("PARA-ON-CHAR-ZERO", style="ShowChar")
        doc.add_paragraph(style="HidePara").add_run("para-and-char-cancel", style="HideChar")
        doc.add_paragraph(style="ChildPara").add_run("CHILD-ZERO-CHAR-ON", style="HideChar")
        doc.add_paragraph(style="ChildPara").add_run("child-zero-shown")
        direct = doc.add_paragraph(style="HidePara").add_run("DIRECT-ON", style="HideChar")
        direct.font.hidden = True
        table = doc.add_table(rows=1, cols=5)
        table.style = "HideTable"
        cells = [table.cell(0, c).paragraphs[0] for c in range(5)]
        cells[0].style = "HidePara"  # (a) reset to on: hidden
        cells[0].add_run("TABLE-ON-PARA-ON-RESET")
        cells[1].style = "HidePara"  # (b) reset to on, the character style toggles: shown
        cells[1].add_run("table-para-reset-char-toggles", style="HideChar")
        cells[2].style = "ShowPara"  # (c) reset to off: shown
        cells[2].add_run("table-on-para-zero-shown")
        cells[3].style = "ShowPara"  # reset to off, the character style toggles: hidden
        cells[3].add_run("TABLE-PARA-ZERO-CHAR-ON", style="HideChar")
        cells[4].add_run("TABLE-ONLY")  # no paragraph style value: the table level stands
        doc.add_paragraph("Visible end")

    data = ob.docx_bytes(fill)
    for marker in (
        "PARA-ON-CHAR-ZERO",
        "CHILD-ZERO-CHAR-ON",
        "DIRECT-ON",
        "TABLE-ON-PARA-ON-RESET",
        "TABLE-PARA-ZERO-CHAR-ON",
        "TABLE-ONLY",
    ):
        assert _holds(data, marker)
    result = _parse("docx", data)
    assert [b.text for b in result.blocks] == [
        "Visible start",
        "para-and-char-cancel",
        "child-zero-shown",
        "|  | table-para-reset-char-toggles | table-on-para-zero-shown |  |  |",
        "Visible end",
    ]
    assert result.warnings == ("hidden_dropped=6",)


def test_docx_document_defaults_on_hide_whatever_the_styles__ING_095() -> None:
    """ECMA-376 Part 1, 17.7.3: when the document defaults set `w:vanish` on, the effective value
    is on unless direct formatting says otherwise; a style's `w:val="0"` does not show the text,
    and a style level that is on does not toggle it off (the defaults are absolute, not the base
    of the toggle)."""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        defaults = doc.styles.element.find(qn("w:docDefaults"))
        rpr = defaults.find(f"{qn('w:rPrDefault')}/{qn('w:rPr')}")
        rpr.append(parse_xml(f'<w:vanish xmlns:w="{ob.W_NS}"/>'))
        doc.styles.add_style("ShowChar", WD_STYLE_TYPE.CHARACTER).font.hidden = False
        doc.styles.add_style("HidePara", WD_STYLE_TYPE.PARAGRAPH).font.hidden = True
        doc.add_paragraph().add_run("Before").font.hidden = False
        doc.add_paragraph().add_run("STYLE-ZERO-UNDER-DEFAULTS", style="ShowChar")
        doc.add_paragraph(style="HidePara").add_run("DEFAULTS-AND-PARA-ON")
        doc.add_paragraph().add_run("After").font.hidden = False

    data = ob.docx_bytes(fill)
    assert _holds(data, "STYLE-ZERO-UNDER-DEFAULTS") and _holds(data, "DEFAULTS-AND-PARA-ON")
    result = _parse("docx", data)
    assert [b.text for b in result.blocks] == ["Before", "After"]
    assert result.warnings == ("hidden_dropped=2",)


# --- FB-U16c: the default table style and content controls in nested tables (U16-R4) ----------


def test_docx_hidden_by_the_default_table_style__ING_095() -> None:
    """A table that names no style takes the document's default table style (`w:default="1"`);
    its `w:vanish` hides the table's text."""
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        default = next(
            s
            for s in doc.styles.element.findall(qn("w:style"))
            if s.get(qn("w:type")) == "table" and s.get(qn("w:default")) in ("1", "true")
        )
        doc.styles[default.find(qn("w:name")).get(qn("w:val"))].font.hidden = True
        doc.add_paragraph("Before")
        table = doc.add_table(rows=1, cols=1)
        table.cell(0, 0).text = "DEFAULT-TABLE-STYLE-HIDDEN"
        doc.add_paragraph("After")

    data = ob.docx_bytes(fill)
    assert _holds(data, "DEFAULT-TABLE-STYLE-HIDDEN")
    assert b"w:tblStyle " not in ob.members_of(data)["word/document.xml"]
    result = _parse("docx", data)
    assert [(b.text, _flags(b)) for b in result.blocks] == [("Before", [FLAG]), ("After", [FLAG])]
    assert result.warnings == ("hidden_dropped=1",)


def test_docx_content_controls_around_rows_of_a_nested_table__ING_110() -> None:
    """A content control (or custom XML) around a row or a cell of a nested table is as
    transparent as around the outer table's (U16-F3)."""
    from docx.oxml import parse_xml

    ns = f'xmlns:w="{ob.W_NS}"'

    def cell(text: str) -> str:
        return f"<w:tc><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"

    def fill(doc: Any) -> None:
        outer = doc.add_table(rows=1, cols=2)
        outer.cell(0, 0).text = "outer"
        inner = outer.cell(0, 1).add_table(rows=1, cols=1)
        inner.cell(0, 0).text = "inner-plain"
        inner._tbl.append(
            parse_xml(
                f"<w:sdt {ns}><w:sdtPr/><w:sdtContent><w:tr>{cell('NESTED-ROW-IN-SDT')}</w:tr>"
                "</w:sdtContent></w:sdt>"
            )
        )
        inner._tbl.append(
            parse_xml(
                f"<w:tr {ns}><w:customXml w:element='c'>{cell('NESTED-CELL-IN-XML')}"
                "</w:customXml></w:tr>"
            )
        )

    data = ob.docx_bytes(fill)
    assert _holds(data, "NESTED-ROW-IN-SDT") and _holds(data, "NESTED-CELL-IN-XML")
    (block,) = _parse("docx", data).blocks
    assert block.text == "| outer | inner-plain NESTED-ROW-IN-SDT NESTED-CELL-IN-XML |"


# --- FB-U16d: the work counter (U16-S1 to S4; owner, 2026-12-18) --------------------------------


def _style_with_many_parts(parts: int = 20_000, tables: int = 4_000) -> bytes:
    """U16-S1: one table style holding `parts` conditional formats (none states `w:vanish`) and
    `tables` empty tables in that style. Before FB-U16d every table re-read every part 13 times."""
    from docx.enum.style import WD_STYLE_TYPE

    def fill(doc: Any) -> None:
        doc.styles.add_style("Big", WD_STYLE_TYPE.TABLE)

    def edit(members: dict[str, bytes]) -> None:
        styles = members["word/styles.xml"].decode()
        at = styles.index('w:styleId="Big"')
        end = styles.index("</w:style>", at)
        many = '<w:tblStylePr w:type="seCell"/>' * parts
        members["word/styles.xml"] = (styles[:end] + many + styles[end:]).encode()
        body = members["word/document.xml"].decode()
        table = '<w:tbl><w:tblPr><w:tblStyle w:val="Big"/></w:tblPr></w:tbl>'
        at = body.rindex("<w:sectPr")
        members["word/document.xml"] = (body[:at] + table * tables + body[at:]).encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(fill), edit))


def _many_dropped_sheets(count: int = 110) -> bytes:
    """U16-S2: `count` sheets, each holding `A1`, `B1048576` and the merge `A1:A1048576` (2**20
    positions, so the merge alone is within the cell limit); each used range (2**21 positions) is
    dropped. Before FB-U16d each merge was walked row by row before its table was dropped."""

    def fill(wb: Any) -> None:
        for i in range(count):
            ws = wb.active if i == 0 else wb.create_sheet()
            ws.title = f"S{i}"
            ws["A1"] = "a"
            ws["B1048576"] = "b"
            ws.merge_cells("A1:A2")

    def edit(members: dict[str, bytes]) -> None:
        for name in list(members):
            if name.startswith("xl/worksheets/sheet"):
                text = members[name].decode()
                assert text.count('ref="A1:A2"') == 1
                members[name] = text.replace('ref="A1:A2"', 'ref="A1:A1048576"').encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.xlsx_bytes(fill), edit))


def _shared_string_row(beside_table: bool, length: int = 100_000, count: int = 2_000) -> bytes:
    """U16-S3: one shared string of `length` characters named by `count` cells of row 1, read as
    a paragraph row (tables off, or beside a named table). Before FB-U16d the row's text was
    joined, `count` x `length` characters, before the budget saw it."""
    from openpyxl.worksheet.table import Table

    def fill(wb: Any) -> None:
        ws = wb.active
        ws.title = "S"
        ws["A1"] = "row one"
        if beside_table:
            ws["A3"] = "head"
            ws["A4"] = "value"
            ws.add_table(Table(displayName="T", ref="A3:A4"))

    text = "L" * length
    data = ob.pad_to_ratio(ob.shared_string_row(ob.xlsx_bytes(fill), text, count))
    assert ob.members_of(data)["xl/sharedStrings.xml"].count(text.encode()) == 1
    return data


P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def _slide_listed_many_times(shapes: int = 1_500, listings: int = 1_500) -> bytes:
    """U16-S4: one slide with one text box and `shapes` empty ones, listed `listings` times in
    `p:sldIdLst`. Before FB-U16d each listing read the slide again."""
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1)).text = "ONLY-TEXT"

    def edit(members: dict[str, bytes]) -> None:
        empty = (
            '<p:sp><p:nvSpPr><p:cNvPr id="{}" name="e"/><p:cNvSpPr txBox="1"/><p:nvPr/>'
            "</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:p/></p:txBody></p:sp>"
        )
        slide = members["ppt/slides/slide1.xml"].decode()
        extra = "".join(empty.format(1000 + i) for i in range(shapes))
        members["ppt/slides/slide1.xml"] = slide.replace(
            "</p:spTree>", extra + "</p:spTree>"
        ).encode()
        deck = members["ppt/presentation.xml"].decode()
        (entry,) = re.findall(r"<p:sldId [^>]*/>", deck)
        rel = re.search(r'r:id="([^"]+)"', entry)
        assert rel is not None
        copies = "".join(
            f'<p:sldId id="{300 + i}" r:id="{rel.group(1)}"/>' for i in range(listings - 1)
        )
        members["ppt/presentation.xml"] = deck.replace(entry, entry + copies).encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.pptx_bytes(fill), edit))


def _wide_pptx_row(columns: int = 10_000) -> bytes:
    """A PowerPoint table of one row and `columns` cells (within the cell limit). Before FB-U16d
    each cell was fetched by index, and the library lists the row's cells again for each index:
    `columns` squared steps (found in FB-U16d: 27 s from a 47 KB file)."""
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        table = slide.shapes.add_table(1, 2, Inches(1), Inches(1), Inches(2), Inches(1)).table
        table.cell(0, 0).text = "x"

    def edit(members: dict[str, bytes]) -> None:
        slide = members["ppt/slides/slide1.xml"].decode()
        grid = re.search(r"<a:tblGrid>.*?</a:tblGrid>", slide)
        row = re.search(r"(<a:tr [^>]*>)(.*?)(</a:tr>)", slide)
        assert grid is not None and row is not None
        cell = (
            "<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>c</a:t></a:r></a:p>"
            "</a:txBody><a:tcPr/></a:tc>"
        )
        slide = slide.replace(
            grid.group(0), f"<a:tblGrid>{'<a:gridCol w="10"/>' * columns}</a:tblGrid>"
        )
        slide = slide.replace(row.group(0), row.group(1) + cell * columns + row.group(3))
        members["ppt/slides/slide1.xml"] = slide.encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.pptx_bytes(fill), edit))


def _many_styles_and_paragraphs(styles: int = 4_000, paragraphs: int = 4_000) -> bytes:
    """`styles` paragraph styles and `paragraphs` one-run paragraphs that name none. Before
    FB-U16d each paragraph's and each run's style was looked up through `python-docx`, which
    walks every style to find a type's default: `styles` x `paragraphs` steps (found in FB-U16d:
    over 150 s from a 96 KB file at 10,000 each)."""

    def edit(members: dict[str, bytes]) -> None:
        sheet = members["word/styles.xml"].decode()
        extra = "".join(
            f'<w:style w:type="paragraph" w:styleId="X{i}"><w:name w:val="x{i}"/></w:style>'
            for i in range(styles)
        )
        members["word/styles.xml"] = sheet.replace("</w:styles>", extra + "</w:styles>").encode()
        body = members["word/document.xml"].decode()
        at = body.rindex("<w:sectPr")
        many = "<w:p><w:r><w:t>p</w:t></w:r></w:p>" * paragraphs
        members["word/document.xml"] = (body[:at] + many + body[at:]).encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _expect_wide_row(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    (table,) = outcome.blocks
    assert table.table is not None and table.table.columns == 10_000


def _expect_paragraphs(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    assert [b.text for b in outcome.blocks] == ["p"] * 4_000


def _expect_document_too_large(outcome: object) -> None:
    assert isinstance(outcome, RagError), outcome
    assert outcome.code == "ING_PARSE_FAILED" and _cause(outcome) == "document_too_large"


def _expect_style_parts(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    assert [b for b in outcome.blocks if b.kind == "table"] == []


def _expect_dropped_sheets(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    assert [b.text for b in outcome.blocks] == [f"S{i}" for i in range(110)]
    assert outcome.warnings == tuple(f"table_too_large=sheet:{i}/table:0" for i in range(110))


def _expect_slide_once(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    assert [(b.text, b.native["slide"]) for b in outcome.blocks] == [("ONLY-TEXT", 1)]


# (format, builder, settings, check of the outcome): the four probes of the re-review of FB-U16c.
WORK_CASES: dict[
    str, tuple[str, Callable[[], bytes], dict[str, object], Callable[[object], None]]
] = {
    "docx_table_style_with_many_parts": ("docx", _style_with_many_parts, {}, _expect_style_parts),
    "xlsx_many_dropped_sheets": ("xlsx", _many_dropped_sheets, {}, _expect_dropped_sheets),
    "xlsx_shared_string_row_tables_off": (
        "xlsx",
        lambda: _shared_string_row(False),
        {"ingest.special.tables": False},
        _expect_document_too_large,
    ),
    "xlsx_shared_string_row_beside_named_table": (
        "xlsx",
        lambda: _shared_string_row(True),
        {},
        _expect_document_too_large,
    ),
    "pptx_slide_listed_many_times": ("pptx", _slide_listed_many_times, {}, _expect_slide_once),
    # Two routes FB-U16d found in the libraries' own lookups.
    "pptx_wide_table_row": ("pptx", _wide_pptx_row, {}, _expect_wide_row),
    "docx_many_styles_many_paragraphs": (
        "docx",
        _many_styles_and_paragraphs,
        {},
        _expect_paragraphs,
    ),
}


@pytest.mark.parametrize("case", list(WORK_CASES))
def test_office_work_is_bounded_whatever_the_file_repeats__ING_103__SEC_092(case: str) -> None:
    """The time and memory of an Office parse are bounded by a constant times the file's size
    plus the document's work limit (owner, 2026-12-18): a table style's conditional formats are
    read once per style, a table over the cell limit is dropped before its merges are walked, a
    row's text is counted before it is joined, and a slide part listed many times is read once.
    Each probe, a file under 64 KB that SEC-092 allows, finishes or fails `document_too_large`
    inside the 2 s and 100 MB watchdog."""
    from retrellysrag.security.zipcheck import check_zip

    format_id, build, settings, check = WORK_CASES[case]
    data = build()
    assert len(data) < SMALL_FILE
    check_zip(data, max_total_bytes=1024**3, max_ratio=100).close()  # not refused as a bomb
    outcome, peak, elapsed = _bounded(lambda: _parse(format_id, data, **settings))
    assert peak < PEAK_BYTES and elapsed < CASE_SECONDS
    check(outcome)


# (format, builder with fewer repeats, settings, limit): the work each probe's loop is charged
# goes past `limit`, which the rest of the document stays well under.
WORK_LIMIT_CASES: dict[str, tuple[str, Callable[[], bytes], dict[str, object], int]] = {
    "style_parts": ("docx", lambda: _style_with_many_parts(4_000, 2), {}, 3_000),
    "sheet_cells": ("xlsx", lambda: _shared_string_row(False, 10, 3_000), {}, 2_000),
    "slide_shapes": ("pptx", lambda: _slide_listed_many_times(3_000, 1), {}, 2_000),
    "slide_listings": ("pptx", lambda: _slide_listed_many_times(1, 3_000), {}, 2_000),
}


@pytest.mark.parametrize("case", list(WORK_LIMIT_CASES))
def test_office_work_counter_fails_a_document_over_the_limit__ING_103(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each step of each loop is charged to the document's work counter before it is done: a
    document whose loops take more steps than `MAX_DOCUMENT_WORK` fails `ING_PARSE_FAILED` with
    `detail.cause` `document_too_large`, and the same document parses at the real limit. The
    limit is lowered here so that a small file shows it (the parts of a table style, the cells of
    a sheet, the shapes of a slide, the entries of `p:sldIdLst`)."""
    from retrellysrag.ingest.parsers import office

    format_id, build, settings, limit = WORK_LIMIT_CASES[case]
    data = build()
    assert isinstance(_parse(format_id, data, **settings), ParseResult)
    monkeypatch.setattr(office, "MAX_DOCUMENT_WORK", limit)
    assert _cause(_fails(format_id, data, **settings)) == "document_too_large"


# --- FB-U16d: the faults the re-review planted (U16-S6) and a dropped table's hidden run (S8) ----


def test_docx_nested_table_takes_its_own_conditional_formats__ING_095() -> None:
    """A table nested in a cell is read with its own style's conditional formats (ECMA-376 Part 1,
    17.7.6), as the outer table is: its first row's run is hidden by a `firstRow` part (fault Fe
    of U16-S6 read only the nested style's own run properties)."""
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        style = doc.styles.add_style("Cond", WD_STYLE_TYPE.TABLE)
        style.element.append(
            parse_xml(
                _cond("firstRow").replace("<w:tblStylePr ", f'<w:tblStylePr xmlns:w="{ob.W_NS}" ')
            )
        )
        outer = doc.add_table(rows=1, cols=2)
        outer.cell(0, 0).text = "outer"
        inner = outer.cell(0, 1).add_table(rows=2, cols=1)
        inner.style = "Cond"
        inner.cell(0, 0).text = "NESTED-FIRST-ROW"
        inner.cell(1, 0).text = "nested-body"
        tbl_pr = inner._tbl.tblPr
        for old in tbl_pr.findall(qn("w:tblLook")):
            tbl_pr.remove(old)
        tbl_pr.append(parse_xml(f'<w:tblLook xmlns:w="{ob.W_NS}" w:firstRow="1" w:noHBand="1"/>'))

    data = ob.docx_bytes(fill)
    assert _holds(data, "NESTED-FIRST-ROW")
    result = _parse("docx", data)
    assert [(b.text, _flags(b)) for b in result.blocks] == [("| outer | nested-body |", [FLAG])]
    assert result.warnings == ("hidden_dropped=1",)


def test_dropped_table_counts_its_hidden_runs_and_flags_its_neighbours__ING_095__ING_103() -> None:
    """A Word table over the cell limit that holds a hidden run is dropped; the run is counted
    once in `hidden_dropped` and the blocks before and after the table carry the flag, as for a
    table that vanished whole (U16-S6 fault Fc, U16-S8)."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    def fill(doc: Any) -> None:
        ob.vanish_style(doc)
        doc.add_paragraph("Before")
        table = doc.add_table(rows=1, cols=1)
        cell = table.cell(0, 0).paragraphs[0]
        cell.add_run("visible part ")
        cell.add_run("HIDDEN-IN-DROPPED", style="Hidden Text")
        tc = table.rows[0]._tr.tc_lst[0]
        span = f'<w:gridSpan xmlns:w="{ob.W_NS}" w:val="{HUGE_SPAN}"/>'
        tc.get_or_add_tcPr().append(parse_xml(span))
        table._tbl.remove(table._tbl.find(qn("w:tblGrid")))
        doc.add_paragraph("After")

    data = ob.docx_bytes(fill)
    assert _holds(data, "HIDDEN-IN-DROPPED")
    result = _parse("docx", data)
    assert [(b.text, _flags(b)) for b in result.blocks] == [("Before", [FLAG]), ("After", [FLAG])]
    assert result.warnings == ("table_too_large=table:0", "hidden_dropped=1")


def test_dropped_table_label_counts_an_empty_table_before_it__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dropped table's label is its own position: in Word its `native.table`, in PowerPoint its
    index among the deck's tables, each from 0, an empty table before it counted (U16-S6 fault
    Fg)."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from pptx.util import Inches

    from retrellysrag.ingest.parsers import office

    def doc(document: Any) -> None:
        document.add_table(rows=1, cols=1)  # empty: no block, but a table of the document
        table = document.add_table(rows=1, cols=1)
        table.cell(0, 0).text = "dropped"
        tc = table.rows[0]._tr.tc_lst[0]
        tc.get_or_add_tcPr().append(
            parse_xml(f'<w:gridSpan xmlns:w="{ob.W_NS}" w:val="{HUGE_SPAN}"/>')
        )
        table._tbl.remove(table._tbl.find(qn("w:tblGrid")))
        kept = document.add_table(rows=1, cols=1)
        kept.cell(0, 0).text = "kept"

    result = _parse("docx", ob.docx_bytes(doc))
    assert [(b.text, b.native) for b in result.blocks] == [("| kept |", {"table": 2})]
    assert result.warnings == ("table_too_large=table:1",)

    def deck(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_table(1, 1, Inches(1), Inches(1), Inches(1), Inches(1))  # empty
        big = slide.shapes.add_table(3, 3, Inches(1), Inches(3), Inches(3), Inches(1)).table
        for r in range(3):
            for c in range(3):
                big.cell(r, c).text = f"{r}{c}"

    monkeypatch.setattr(office, "MAX_TABLE_CELLS", 8)
    result = _parse("pptx", ob.pptx_bytes(deck))
    assert [b.kind for b in result.blocks] == []
    assert result.warnings == ("table_too_large=table:1",)


def test_xlsx_table_over_the_cell_limit_is_dropped_before_its_grid_is_built__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An Excel table whose range is over the cell limit is dropped before its cells and merges
    are built into a grid (U16-S2): a sheet of 1,300,000 stored cells otherwise costs twice the
    time and memory before it is dropped (FB-U16d's measurement)."""
    from retrellysrag.ingest.parsers import office

    built: list[object] = []
    real = office._xlsx_grid

    def spy(*args: Any) -> object:
        built.append(args[2])
        return real(*args)

    monkeypatch.setattr(office, "_xlsx_grid", spy)
    result = _parse("xlsx", _far_value())
    assert result.warnings == ("table_too_large=sheet:0/table:0",)
    assert built == []
    kept = _parse("xlsx", _xlsx_cells({"A1": "a", "B2": "b"}))
    assert [b.kind for b in kept.blocks] == ["heading", "table"] and built == [(1, 1, 2, 2)]


# --- FB-U16e: each part read once into the parser's own indexes, Excel rows read by our own
# streaming reader (U16-T1, U16-T2; owner, 2026-12-19) -------------------------------------------


def _docx_with(styles: str, body: str) -> bytes:
    """A `.docx` whose styles part gains `styles` and whose body gains `body` (raw WordprocessingML,
    the `w` prefix bound), padded under SEC-092's ratio."""

    def edit(members: dict[str, bytes]) -> None:
        sheet = members["word/styles.xml"].decode()
        members["word/styles.xml"] = sheet.replace("</w:styles>", styles + "</w:styles>").encode()
        document = members["word/document.xml"].decode()
        at = document.rindex("<w:sectPr")
        members["word/document.xml"] = (document[:at] + body + document[at:]).encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _table_style_cycle(children: int = 100_000, tables: int = 2_000) -> bytes:
    """U16-T1 (a): a table style with `children` unknown children before a `w:basedOn` naming
    itself (a cycle: its chain is the style 64 times) and `tables` empty tables in it. At 5f723f6
    each table scanned the style's children about 192 times: 101 s from a 40 KB file."""
    style = (
        '<w:style w:type="table" w:styleId="Big"><w:name w:val="big"/>'
        + "<w:x/>" * children
        + '<w:basedOn w:val="Big"/></w:style>'
    )
    table = '<w:tbl><w:tblPr><w:tblStyle w:val="Big"/></w:tblPr></w:tbl>'
    return _docx_with(style, table * tables)


def _derived_styles_over_a_heavy_base(children: int = 100_000, styles: int = 300) -> bytes:
    """U16-T1 (b): `styles` paragraph styles based on one style with `children` unknown children
    and a `basedOn` cycle, each used by one paragraph. At 5f723f6 each style's chain scanned the
    base's children at every step: 19 s from 41 KB."""
    base = (
        '<w:style w:type="paragraph" w:styleId="Base"><w:name w:val="base"/>'
        + "<w:x/>" * children
        + '<w:basedOn w:val="Base"/></w:style>'
    )
    derived = "".join(
        f'<w:style w:type="paragraph" w:styleId="D{i}"><w:name w:val="d{i}"/>'
        '<w:basedOn w:val="Base"/></w:style>'
        for i in range(styles)
    )
    body = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="D{i}"/></w:pPr><w:r><w:t>p{i}</w:t></w:r></w:p>'
        for i in range(styles)
    )
    return _docx_with(base + derived, body)


def _style_name_after_many_children(children: int = 300_000, paragraphs: int = 6_000) -> bytes:
    """U16-T1 (c): one paragraph style whose `w:name` follows `children` unknown children, used by
    `paragraphs` paragraphs. At 5f723f6 `python-docx`'s `name_val` scanned them for every
    paragraph (7.8 s from 115 KB at a million children; sized here under 64 KB)."""
    style = (
        '<w:style w:type="paragraph" w:styleId="Late">'
        + "<w:x/>" * children
        + '<w:name w:val="late"/></w:style>'
    )
    paragraph = '<w:p><w:pPr><w:pStyle w:val="Late"/></w:pPr><w:r><w:t>q</w:t></w:r></w:p>'
    return _docx_with(style, paragraph * paragraphs)


def _title_id_after_many_children(children: int = 250_000, shapes: int = 10_000) -> bytes:
    """U16-T1 (d): a slide whose title's `p:nvSpPr` holds `children` unknown children before its
    `p:cNvPr`, and `shapes` empty shapes. At 5f723f6 the title's id was looked up for every shape
    (27 s from 126 KB at a million children; sized here under 64 KB)."""

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[5])  # "Title Only"
        slide.shapes.title.text = "TITLE-TEXT"

    def edit(members: dict[str, bytes]) -> None:
        slide = members["ppt/slides/slide1.xml"].decode()
        assert slide.count("<p:nvSpPr>") == 1  # the title is the slide's only shape
        slide = slide.replace("<p:nvSpPr>", "<p:nvSpPr>" + "<p:x/>" * children)
        empty = (
            '<p:sp><p:nvSpPr><p:cNvPr id="{}" name="e"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            "<p:spPr/></p:sp>"
        )
        extra = "".join(empty.format(1000 + i) for i in range(shapes))
        members["ppt/slides/slide1.xml"] = slide.replace(
            "</p:spTree>", extra + "</p:spTree>"
        ).encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.pptx_bytes(fill), edit))


def _xlsx_sheet_edit(old: str, new: str) -> bytes:
    """A one-sheet workbook holding `a` in A1, with `old` replaced by `new` in its sheet."""
    data = _xlsx_cells({"A1": "a"})
    return ob.pad_to_ratio(ob.replace_in_part(data, SHEET, old, new))


def _xlsx_row_of_empty_cells(cells: int) -> bytes:
    """U16-T2: row 2 holds `cells` empty cells `<c/>`. At 5f723f6 `openpyxl` built every cell of
    the row before the first charge: 306 MB traced from 62 KB (a million), 1.41 GB resident from
    231 KB (four million)."""
    return _xlsx_sheet_edit("</sheetData>", '<row r="2">' + "<c/>" * cells + "</row></sheetData>")


def _xlsx_unknown_elements(count: int = 1_000_000) -> bytes:
    """U16-T2: `count` unknown elements after the sheet's data, which `openpyxl` neither charged
    nor freed (81.9 MB traced from 62 KB at 5f723f6)."""
    return _xlsx_sheet_edit("</worksheet>", "<x/>" * count + "</worksheet>")


def _expect_texts(*texts: str) -> Callable[[object], None]:
    def check(outcome: object) -> None:
        assert isinstance(outcome, ParseResult), outcome
        assert [b.text for b in outcome.blocks] == list(texts)

    return check


def _expect_derived_paragraphs(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    assert [(b.kind, b.text) for b in outcome.blocks] == [
        ("paragraph", f"p{i}") for i in range(300)
    ]


def _expect_title(outcome: object) -> None:
    assert isinstance(outcome, ParseResult), outcome
    assert [(b.kind, b.text, b.native.get("slide")) for b in outcome.blocks] == [
        ("heading", "TITLE-TEXT", 1)
    ]


# (format, builder, file-size bound, check): the probes of U16-T1 and U16-T2. Every file passes
# SEC-092 at the default limits; each finishes or fails `document_too_large` inside the 2 s and
# 100 MB watchdog, resident memory included. The four-million-cell row is the review's 231 KB file.
INDEX_CASES: dict[str, tuple[str, Callable[[], bytes], int, Callable[[object], None]]] = {
    "docx_table_style_cycle_with_many_children": (
        "docx",
        _table_style_cycle,
        SMALL_FILE,
        _expect_style_parts,
    ),
    "docx_derived_styles_over_a_heavy_base": (
        "docx",
        _derived_styles_over_a_heavy_base,
        SMALL_FILE,
        _expect_derived_paragraphs,
    ),
    "docx_paragraph_style_name_after_many_children": (
        "docx",
        _style_name_after_many_children,
        SMALL_FILE,
        _expect_texts(*["q"] * 6_000),
    ),
    "pptx_title_id_after_many_children": (
        "pptx",
        _title_id_after_many_children,
        SMALL_FILE,
        _expect_title,
    ),
    "xlsx_row_of_a_million_empty_cells": (
        "xlsx",
        lambda: _xlsx_row_of_empty_cells(1_000_000),
        SMALL_FILE,
        _expect_document_too_large,
    ),
    "xlsx_row_of_four_million_empty_cells": (
        "xlsx",
        lambda: _xlsx_row_of_empty_cells(4_000_000),
        256 * 1024,
        _expect_document_too_large,
    ),
    "xlsx_sheet_of_a_million_unknown_elements": (
        "xlsx",
        _xlsx_unknown_elements,
        SMALL_FILE,
        _expect_texts("S", "| a |"),
    ),
}


# The probe's child: it loads the parser and the libraries (a small file of the format parsed
# first), then parses the probe under a watchdog thread that polls the process's resident memory
# and the time and ends the process at once past either bound, then parses it again with
# `tracemalloc` on for the traced peak (tracing slows a parse several times, so that pass has a
# looser time bound). It prints one JSON line.
_PROBE_CHILD = """
import json, os, sys, threading, time, tracemalloc
sys.path.insert(0, sys.argv[1])
import psutil
from retrellysrag.ingest.blocks import to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError

format_id, path, warm = sys.argv[2], sys.argv[3], sys.argv[4]
limit_bytes, limit_s = int(sys.argv[5]), float(sys.argv[6])
options = ParseOptions()
parser = parser_for(format_id, options)


def parse(data):
    try:
        return {"result": to_json(parser.parse(data, options))}
    except RagError as error:
        return {"error": error.code, "detail": error.detail}


with open(warm, "rb") as handle:
    parse(handle.read())
with open(path, "rb") as handle:
    data = handle.read()
process = psutil.Process()
start_rss = process.memory_info().rss
peak = [start_rss]
bound = [limit_s, time.monotonic()]
done = threading.Event()


def watch():
    while not done.wait(0.005):
        peak[0] = max(peak[0], process.memory_info().rss)
        seconds = time.monotonic() - bound[1]
        if peak[0] - start_rss > limit_bytes or seconds > bound[0]:
            line = {"overrun": True, "rss": peak[0] - start_rss, "seconds": seconds}
            print(json.dumps(line), flush=True)
            os._exit(3)


threading.Thread(target=watch, daemon=True).start()
outcome = parse(data)
seconds = time.monotonic() - bound[1]
rss = max(peak[0], process.memory_info().rss) - start_rss
tracemalloc.start()
bound[:] = [20 * limit_s, time.monotonic()]
parse(data)
traced = tracemalloc.get_traced_memory()[1]
done.set()
line = {"overrun": False, "seconds": seconds, "rss": rss, "traced": traced, "outcome": outcome}
print(json.dumps(line), flush=True)
"""

_WARM = {
    "docx": lambda: ob.docx_bytes(lambda doc: doc.add_paragraph("warm")),
    "pptx": lambda: ob.pptx_bytes(lambda prs: prs.slides.add_slide(prs.slide_layouts[5])),
    "xlsx": lambda: _xlsx_cells({"A1": "warm"}),
}


def _bounded_in_child(
    format_id: str, data: bytes, work_dir: Path, *, seconds: float = CASE_SECONDS
) -> tuple[object, int, float]:
    """Parse `data` in a fresh Python process (`_PROBE_CHILD`), so that resident memory is
    measured from a known start: memory a test worker freed earlier would be reused without
    growing. Fails the test when the parse passes `PEAK_BYTES` of resident memory or `seconds`
    (`CASE_SECONDS` unless a case states its own). Returns the outcome (a `ParseResult` or the
    `RagError`), the larger of the resident growth and the traced peak, and the time taken
    (untraced)."""
    from retrellysrag.ingest.blocks import from_json
    from retrellysrag.ingest.parsers import office
    from retrellysrag.model.errors import make_error
    from tests.support.procs import stop

    src = Path(office.__file__).resolve().parents[3]  # the tree under test (a scratch tree's too)
    probe, warm = work_dir / f"probe.{format_id}", work_dir / f"warm.{format_id}"
    probe.write_bytes(data)
    warm.write_bytes(_WARM[format_id]())
    args = [str(src), format_id, str(probe), str(warm), str(PEAK_BYTES), str(seconds)]
    child = subprocess.Popen(
        [sys.executable, "-I", "-c", _PROBE_CHILD, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        out, err = child.communicate(timeout=PARSE_GENEROUS_TIMEOUT_S)
    finally:
        stop(child)
    lines = out.strip().splitlines()
    assert lines, f"the probe's child printed nothing (exit {child.returncode}): {err}"
    report = json.loads(lines[-1])
    assert not report["overrun"], f"the parse passed its bound: {report}"
    assert child.returncode == 0, err
    found = report["outcome"]
    if "result" in found:
        outcome: object = from_json(found["result"])
    else:
        outcome = make_error(found["error"], detail=found["detail"])
    return outcome, max(report["rss"], report["traced"]), report["seconds"]


@pytest.mark.slow  # each starts a Python process and builds a file of up to 4 million elements
@pytest.mark.parametrize("case", list(INDEX_CASES))
def test_office_parts_are_read_once_into_the_parsers_indexes__ING_103__SEC_092(
    case: str, tmp_path: Path
) -> None:
    """Every step of an Office parse, inside the libraries too, is bounded by a charge (owner,
    2026-12-19): a style's chain, conditional formats, name and values, and a slide title's id
    are read once into the parser's own indexes, never looked up again per table, paragraph or
    shape; a worksheet's rows are read by the parser's own streaming reader, which charges each
    cell and every other element as it arrives, frees it, and refuses a row of more cells than a
    sheet has columns. Each probe finishes or fails within 2 s and 100 MB of resident memory in
    a fresh process (`libxml2`'s memory is invisible to `tracemalloc`), and within 100 MB traced
    (U16-T1, U16-T2)."""
    from retrellysrag.security.zipcheck import check_zip

    format_id, build, size, check = INDEX_CASES[case]
    data = build()
    assert len(data) < size
    check_zip(data, max_total_bytes=1024**3, max_ratio=100).close()  # not refused as a bomb
    outcome, peak, elapsed = _bounded_in_child(format_id, data, tmp_path)
    assert peak < PEAK_BYTES and elapsed < CASE_SECONDS
    check(outcome)


def _unknown_in_part(format_id: str, count: int) -> bytes:
    """A document with `count` unknown elements in a part the parser itself never walks (a
    PowerPoint slide layout) or in the Word body (walked only after `python-docx` built it)."""
    if format_id == "docx":
        return _docx_with("", "<w:x/>" * count)

    def edit(members: dict[str, bytes]) -> None:
        layout = members["ppt/slideLayouts/slideLayout1.xml"].decode()
        at = layout.rindex("</p:sldLayout>")
        members["ppt/slideLayouts/slideLayout1.xml"] = (
            layout[:at] + "<p:x/>" * count + layout[at:]
        ).encode()

    return ob.pad_to_ratio(ob.edit_zip(ob.pptx_bytes(lambda prs: None), edit))


@pytest.mark.parametrize("format_id", ["docx", "pptx"])
def test_office_parts_are_counted_before_a_library_builds_them__ING_103(
    format_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`python-docx` and `python-pptx` build every XML part of the package into a tree when they
    open it. Each element of each part is charged first, by a pass that holds no tree, so a
    package whose parts hold more elements than the work limit fails `document_too_large` before
    the library builds anything (owner, 2026-12-19: every step, inside the libraries too)."""
    import docx
    import pptx

    from retrellysrag.ingest.parsers import office

    data = _unknown_in_part(format_id, 20_000)
    assert isinstance(_parse(format_id, data), ParseResult)
    opened: list[str] = []
    for module, name in ((docx, "Document"), (pptx, "Presentation")):
        real = getattr(module, name)

        def spy(*args: Any, _real: Any = real, _name: str = name) -> Any:
            opened.append(_name)
            return _real(*args)

        monkeypatch.setattr(module, name, spy)
    monkeypatch.setattr(office, "MAX_DOCUMENT_WORK", 15_000)
    assert _cause(_fails(format_id, data)) == "document_too_large"
    assert opened == []


def test_office_characters_are_charged_to_the_work_counter__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A step that scans or copies text is charged one step for every 64 characters: a long shared
    string read in many cells fails the work limit although its cells and rows are few (U16-T4,
    fault X1: with characters uncharged it parses)."""
    from retrellysrag.ingest.parsers import office

    data = _shared_string_row(False, length=64_000, count=100)
    result = _parse("xlsx", data)
    assert [b.kind for b in result.blocks] == ["heading", "table"]
    monkeypatch.setattr(office, "MAX_DOCUMENT_WORK", 100_000)  # well above the cells and rows
    assert _cause(_fails("xlsx", data)) == "document_too_large"


def _style_xml(style_type: str, style_id: str, name: str, extra: str = "") -> str:
    return (
        f'<w:style w:type="{style_type}" w:styleId="{style_id}"{extra}>'
        f'<w:name w:val="{name}"/></w:style>'
    )


def _styled(style_id: str, text: str) -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{style_id}"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'


def test_docx_style_lookup_is_python_docx_s__ING_110() -> None:
    """Word's styles are indexed once, and a style is found as `python-docx` finds it (U16-T4,
    faults X2 to X4): by id and type, else the type's default; the first style of a repeated id;
    the last default style of a type. `python-docx` itself is the oracle for the style names."""
    from docx import Document

    by_type = _docx_with(
        _style_xml("character", "CharHead", "heading 1")
        + _style_xml("paragraph", "Dup", "heading 1")
        + _style_xml("paragraph", "Dup", "heading 3"),
        _styled("CharHead", "TYPE-CHECKED") + _styled("Dup", "FIRST-OF-ID"),
    )
    defaults = _docx_with(
        _style_xml("paragraph", "LastDefault", "heading 2", ' w:default="1"'),
        "<w:p><w:r><w:t>NO-STYLE</w:t></w:r></w:p>",
    )
    for data, expected in [
        (by_type, [("paragraph", "TYPE-CHECKED", None), ("heading", "FIRST-OF-ID", 1)]),
        (defaults, [("heading", "NO-STYLE", 2)]),
    ]:
        oracle = [p.style.name for p in Document(io.BytesIO(data)).paragraphs if p.text]
        assert [name.lower() for name in oracle] == [
            "normal" if kind == "paragraph" else f"heading {level}" for kind, _, level in expected
        ]
        assert [(b.kind, b.text, b.level) for b in _parse("docx", data).blocks] == expected


def test_docx_basedon_cycle_stops_at_the_chain_limit__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A `basedOn` cycle is a damaged file, not a hang: a chain stops at 64 styles, so a document
    whose two styles name each other parses in a few hundred steps more than its package costs
    (about 17,000 steps, most of them the parts of `python-docx`'s template it builds, counted
    before it opens them; U16-T4, fault X15: without the cap the chain runs to the work limit)."""
    from retrellysrag.ingest.parsers import office

    styles = (
        '<w:style w:type="paragraph" w:styleId="A"><w:name w:val="a"/><w:basedOn w:val="B"/>'
        '</w:style><w:style w:type="paragraph" w:styleId="B"><w:name w:val="b"/>'
        '<w:basedOn w:val="A"/></w:style>'
    )
    data = _docx_with(styles, _styled("A", "CYCLE") + _styled("B", "OTHER"))
    monkeypatch.setattr(office, "MAX_DOCUMENT_WORK", 50_000)
    assert [b.text for b in _parse("docx", data).blocks] == ["CYCLE", "OTHER"]


def test_xlsx_unknown_table_relationship_is_a_missing_part__ING_103() -> None:
    """A `tablePart` whose relationship id the sheet's relationships do not hold is a damaged
    package: `missing_part`, not an unlisted error (U16-T4, fault X8)."""
    from openpyxl.worksheet.table import Table

    def table(ws: Any) -> None:
        ws.add_table(Table(displayName="T", ref="A1:A2"))

    data = _xlsx_cells({"A1": "h", "A2": "v"}, table)
    sheet = ob.members_of(data)[SHEET].decode()
    (rel_id,) = re.findall(r'<tablePart [^>]*r:id="([^"]+)"', sheet)
    broken = ob.replace_in_part(data, SHEET, f'r:id="{rel_id}"', 'r:id="rIdUnknown"')
    assert _cause(_fails("xlsx", broken)) == "missing_part"


def test_core_part_name_found_exactly_before_any_case_variant__DAT_003() -> None:
    """A part name is found as written before a member equal to it only without regard to case:
    an archive holding `docProps/core.xml` and, listed first, `docProps/CORE.XML` reads the part
    its relationship names (U16-T4, fault X9)."""
    data = ob.xlsx_bytes(lambda wb: None, core={"title": "EXACT-PART"})
    members = ob.members_of(data)
    variant = members["docProps/core.xml"].replace(b"EXACT-PART", b"FOLDED-PART")
    reordered: dict[str, bytes] = {}
    for name, content in members.items():
        if name == "docProps/core.xml":
            reordered["docProps/CORE.XML"] = variant
        reordered[name] = content
    both = ob.zip_of(reordered)
    names = list(ob.members_of(both))
    assert names.index("docProps/CORE.XML") < names.index("docProps/core.xml")
    assert _parse("xlsx", both).title == "EXACT-PART"


def _office_table_then_hidden(format_id: str) -> bytes:
    """A document whose table of short cells is most of its answer (a grid's cells cost far more
    than their serialized text), followed by content that vanished whole, which flags the table
    block after it was made: a hidden Word paragraph, a very hidden Excel sheet."""
    if format_id == "docx":

        def fill(doc: Any) -> None:
            ob.vanish_style(doc)
            doc.add_paragraph("before")
            table = doc.add_table(rows=400, cols=5)
            for row in table.rows:
                for cell in row.cells:
                    cell.text = "x"
            doc.add_paragraph().add_run("GONE", style="Hidden Text")
            doc.add_paragraph("after")

        return ob.docx_bytes(fill)

    def book(wb: Any) -> None:
        ws = wb.active
        ws.title = "S"
        for r in range(1, 401):
            for c in range(1, 6):
                ws.cell(r, c).value = "x"
        hidden = wb.create_sheet("H")
        hidden["A1"] = "GONE"
        hidden.sheet_state = "veryHidden"

    return ob.xlsx_bytes(book)


@pytest.mark.parametrize("format_id", ["docx", "xlsx"])
def test_office_blocks_are_charged_once_as_they_are_built__ING_103(format_id: str) -> None:
    """Owner, U17-S1: the parser charges each block to the parse's output budget once, even while
    it sets a block's `native`, flags it, or builds a table's text into it (`blocks.superseded`):
    a document whose table block is most of the answer parses under a budget a little over the
    answer's size, where holding the old and the new block at once would pass it."""
    from retrellysrag.ingest import blocks

    data = _office_table_then_hidden(format_id)
    result = _parse(format_id, data)
    (table,) = [b for b in result.blocks if b.kind == "table"]
    assert _flags(table) == [FLAG]  # the table block was flagged after it was made
    size = blocks.json_size(result)
    assert blocks.json_size(table) > size * 3 // 4  # most of the answer
    options = ParseOptions()
    with blocks.output_budget(size * 5 // 4) as budget:
        again = parser_for(format_id, options).parse(data, options)
        assert budget.used == blocks.json_size(again) == size


# --- FB-U16f: library work bounded by what it is charged; the package's caps and node budget;
# the behaviour of the parser's own readers (U16-V1 to V9; owner, 2026-12-19) ----------------------

REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_RELATIONSHIP = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
WORKBOOK_RELS = "xl/_rels/workbook.xml.rels"


def _xlsx_members_edit(edit: Callable[[dict[str, bytes]], None]) -> bytes:
    """A one-sheet workbook (`S`, `a` in A1) with its members edited, padded under SEC-092."""
    return ob.pad_to_ratio(ob.edit_zip(_xlsx_cells({"A1": "a"}), edit))


def _replace_member(members: dict[str, bytes], name: str, old: str, new: str) -> None:
    text = members[name].decode()
    assert old in text, (name, old)
    members[name] = text.replace(old, new, 1).encode()


def _number_formats(codes: list[str]) -> Callable[[dict[str, bytes]], None]:
    """An edit giving the workbook one custom number format per code (ids from 200) and one cell
    style per format, after the default style."""
    from xml.sax.saxutils import quoteattr

    def edit(members: dict[str, bytes]) -> None:
        formats = "".join(
            f"<numFmt numFmtId={quoteattr(str(200 + i))} formatCode={quoteattr(code)}/>"
            for i, code in enumerate(codes)
        )
        styles = "".join(
            f'<xf numFmtId="{200 + i}" fontId="0" fillId="0" borderId="0"/>'
            for i in range(len(codes))
        )
        _replace_member(
            members,
            "xl/styles.xml",
            '<numFmts count="0"/>',
            f'<numFmts count="{len(codes)}">{formats}</numFmts>',
        )
        _replace_member(members, "xl/styles.xml", "</cellXfs>", f"{styles}</cellXfs>")

    return edit


def _long_number_format_code(length: int = 1_000_000) -> bytes:
    """U16-V1: one number format code of `length` `[` and a cell style naming it. `openpyxl`'s
    `is_date_format` is quadratic in a code's length: 64 s from 12 KB at 600,000 (4b80c43)."""
    return _xlsx_members_edit(_number_formats(["[" * length]))


def _sheet_entries(rel_ids: list[str], entries: int, names: list[str] | None = None) -> str:
    """`entries` `<sheet>` entries naming `rel_ids` in turn (each named `S`, or by `names`)."""
    entry = '<sheet xmlns:r="{ns}" name="{name}" sheetId="1" r:id="{rid}"/>'
    return "".join(
        entry.format(
            ns=REL_NS,
            name=names[i % len(names)] if names else "S",
            rid=rel_ids[i % len(rel_ids)],
        )
        for i in range(entries)
    )


def _long_relationship_type(length: int = 2_000_000, entries: int = 16_000) -> bytes:
    """U16-V2: a workbook relationship whose `Type` is `length` characters `t`, naming the real
    sheet part, and `entries` `<sheet>` entries naming it. At 4b80c43 each entry searched the
    type for `chartsheet`: 10.7 s from 67 KB (3,000,000 x 20,000)."""

    def edit(members: dict[str, bytes]) -> None:
        rel = f'<Relationship Id="big" Type="{"t" * length}" Target="/{SHEET}"/>'
        _replace_member(members, WORKBOOK_RELS, "</Relationships>", rel + "</Relationships>")
        _replace_member(
            members, "xl/workbook.xml", "</sheets>", _sheet_entries(["big"], entries) + "</sheets>"
        )

    return _xlsx_members_edit(edit)


def _long_sheet_part_name(length: int = 60_000, entries: int = 60_000) -> bytes:
    """U16-V2: the sheet part renamed to a member name of `length` characters, named by two
    relationships, and `entries` `<sheet>` entries naming the two in turn. At 4b80c43 each entry
    normalized the target's name again (3.8 s from 226 KB); resolved once per relationship, two
    equal names must still be one object, or each entry compares them character by character.
    (`python-pptx` renames every slide part `slide<n>.xml` when its slides are read, so a slide
    part's name is never long.)"""
    name = "xl/worksheets/" + "n" * length + ".xml"

    def edit(members: dict[str, bytes]) -> None:
        members[name] = members.pop(SHEET)
        _replace_member(members, "[Content_Types].xml", f"/{SHEET}", f"/{name}")
        _replace_member(members, WORKBOOK_RELS, f"/{SHEET}", f"/{name}")
        second = f'<Relationship Id="again" Type="{ob.REL_WORKSHEET}" Target="/{name}"/>'
        _replace_member(members, WORKBOOK_RELS, "</Relationships>", second + "</Relationships>")
        _replace_member(
            members,
            "xl/workbook.xml",
            "</sheets>",
            _sheet_entries(["again", "rId1"], entries) + "</sheets>",
        )

    return _xlsx_members_edit(edit)


def _docx_relationships(parts: int, rels: int, *, distinct: bool) -> bytes:
    """U16-V3: `parts` empty parts `<n>.b` named by the document's relationships, then `rels`
    relationships to the last of them (each its own `Id`, or all one `Id`). At 4b80c43
    `python-docx`'s loader tested each relationship against the list of parts it visited: 16 s
    and 1.2 GB from 1 MB (5,000 x 1,000,000, one `Id`)."""
    rels_part = "word/_rels/document.xml.rels"

    def edit(members: dict[str, bytes]) -> None:
        _replace_member(
            members,
            "[Content_Types].xml",
            "<Default ",
            '<Default Extension="b" ContentType="x/b"/><Default ',
        )
        extra = "".join(f'<Relationship Id="p{i}" Type="x" Target="{i}.b"/>' for i in range(parts))
        last = f"{parts - 1}.b"
        if distinct:
            extra += "".join(
                f'<Relationship Id="q{i}" Type="x" Target="{last}"/>' for i in range(rels)
            )
        else:
            extra += f'<Relationship Id="q" Type="x" Target="{last}"/>' * rels
        _replace_member(members, rels_part, "</Relationships>", extra + "</Relationships>")
        for i in range(parts):
            members[f"word/{i}.b"] = b""

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _docx_attributes(elements: int = 500_000) -> bytes:
    """U16-V4: `elements` empty elements of three attributes each in the Word body. Attributes
    cost `python-docx` about 230 bytes resident each: 208 MB from 111 KB at 4b80c43 (250,000)."""
    return _docx_with("", '<w:x a="" b="" c=""/>' * elements)


def _with_doctype(members: dict[str, bytes], part: str, root: str, subset: str) -> None:
    """`members[part]` with `<!DOCTYPE <root> [<subset>]>` before its root element."""
    text = members[part].decode()
    at = text.index(f"<{root}")
    members[part] = (text[:at] + f"<!DOCTYPE {root} [{subset}]>" + text[at:]).encode()


def _docx_entity_references(references: int = 1_000_000) -> bytes:
    """U16-Y1: a DTD declaring `e`, and one Word text of `&e;x` repeated: each reference is a node
    no event reports (273 MiB from 93 KB at c2050e4). A DOCTYPE is now refused before `libxml2`
    reads it."""

    def edit(members: dict[str, bytes]) -> None:
        body = "<w:p><w:r><w:t>" + "&e;x" * references + "</w:t></w:r></w:p>"
        _replace_member(members, "word/document.xml", "<w:sectPr", body + "<w:sectPr")
        _with_doctype(members, "word/document.xml", "w:document", '<!ENTITY e "">')

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _xlsx_entity_references(references: int = 1_000_000) -> bytes:
    """U16-Y1, Excel: the same references in one element of the sheet, which the streaming reader
    holds until its end (782 MiB from 175 KB at c2050e4, 3,000,000 references)."""

    def edit(members: dict[str, bytes]) -> None:
        bulk = "<x>" + "&e;x" * references + "</x>"
        _replace_member(members, SHEET, "</worksheet>", bulk + "</worksheet>")
        _with_doctype(members, SHEET, "worksheet", '<!ENTITY e "">')

    return _xlsx_members_edit(edit)


def _docx_johab_references(references: int = 1_000_000) -> bytes:
    """U16-Z1: the Word body declared in JOHAB, an instruction whose `?>` the scan reads but
    `libxml2` reads as part of a character (`\\xd9?`), then a DOCTYPE and `&e;x` repeated:
    261 MiB from 93 KB at a5882fe, the scan passing it."""

    def edit(members: dict[str, bytes]) -> None:
        text = members["word/document.xml"].decode()
        text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)
        root = text[: text.index(">", text.index("<w:document")) + 1]
        body = "<w:p><w:r><w:t>" + "&e;x" * references + "</w:t></w:r></w:p>"
        text = text.replace("<w:sectPr", body + "<w:sectPr", 1)
        members["word/document.xml"] = (
            _declaration("JOHAB").encode()
            + b"<?a \xd9?>"
            + root.encode()
            + b'?><!DOCTYPE w:document [<!ENTITY e "">]>'
            + text.encode()
        )

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _docx_dtd_declarations(declarations: int = 150_000) -> bytes:
    """U16-Y1: `declarations` distinct `ATTLIST` declarations in the Word body's internal subset,
    each built into the DTD (350 MiB from 828 KB at c2050e4, 300,000)."""

    def edit(members: dict[str, bytes]) -> None:
        subset = "".join(f'<!ATTLIST w{i} a CDATA "">' for i in range(declarations))
        _with_doctype(members, "word/document.xml", "w:document", subset)

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _content_types_overrides(overrides: int = 600_000) -> bytes:
    """U16-Y4: `[Content_Types].xml` of `overrides` distinct overrides (three nodes each, so over
    the budget), read into dicts before the count at c2050e4 (394 MiB at 3,000,000)."""

    def edit(members: dict[str, bytes]) -> None:
        extra = "".join(f'<Override PartName="/{i}" ContentType="a"/>' for i in range(overrides))
        _replace_member(members, "[Content_Types].xml", "</Types>", extra + "</Types>")

    return ob.pad_to_ratio(ob.edit_zip(ob.docx_bytes(lambda doc: None), edit))


def _expect_malformed(outcome: object) -> None:
    assert isinstance(outcome, RagError), outcome
    assert outcome.code == "ING_PARSE_FAILED" and _cause(outcome) == "malformed_xml"


def _namespace_declarations(format_id: str, elements: int = 1_000, each: int = 2_000) -> bytes:
    """U16-X1: `elements` empty elements of `each` namespace declarations in a part the library
    builds (the Word body, a PowerPoint slide layout). A declaration is a node the library
    builds: 252 MB from 651 KB at 20b9622, where the count saw one node an element."""
    declarations = " ".join(f'xmlns:p{i}="u"' for i in range(each))
    element = f"<w:x {declarations}/>" if format_id == "docx" else f"<p:x {declarations}/>"
    if format_id == "docx":
        return _docx_with("", element * elements)

    def edit(members: dict[str, bytes]) -> None:
        layout = "ppt/slideLayouts/slideLayout1.xml"
        _replace_member(members, layout, "</p:sldLayout>", element * elements + "</p:sldLayout>")

    return ob.pad_to_ratio(ob.edit_zip(ob.pptx_bytes(lambda prs: None), edit))


def _expect_cause(cause: str) -> Callable[[object], None]:
    def check(outcome: object) -> None:
        assert isinstance(outcome, RagError), outcome
        assert outcome.code == "ING_PARSE_FAILED" and _cause(outcome) == cause

    return check


# (format, builder, file-size bound, check): the probes of the re-review of FB-U16e. Every file
# passes SEC-092 at the default limits; each finishes, or fails with its cause, inside the 2 s and
# 100 MB watchdog of `_bounded_in_child`, resident memory included.
LIBRARY_CASES: dict[str, tuple[str, Callable[[], bytes], int, Callable[[object], None]]] = {
    "xlsx_long_number_format_code": (
        "xlsx",
        _long_number_format_code,
        SMALL_FILE,
        _expect_texts("S", "| a |"),
    ),
    "xlsx_sheet_entries_naming_a_long_relationship_type": (
        "xlsx",
        _long_relationship_type,
        SMALL_FILE,
        _expect_texts("S", "| a |"),
    ),
    "xlsx_sheet_entries_naming_a_long_part_name": (
        "xlsx",
        _long_sheet_part_name,
        256 * 1024,
        _expect_texts("S", "| a |"),
    ),
    "docx_relationships_to_many_parts": (
        "docx",
        lambda: _docx_relationships(300, 22_000, distinct=True),
        128 * 1024,
        _expect_document_too_large,
    ),
    "docx_one_relationship_id_repeated": (
        "docx",
        lambda: _docx_relationships(300, 90_000, distinct=False),
        128 * 1024,
        _expect_cause("malformed_xml"),
    ),
    "docx_two_million_empty_elements": (
        "docx",
        lambda: _unknown_in_part("docx", 2_000_000),
        256 * 1024,
        _expect_document_too_large,
    ),
    "pptx_two_million_empty_elements": (
        "pptx",
        lambda: _unknown_in_part("pptx", 2_000_000),
        256 * 1024,
        _expect_document_too_large,
    ),
    "docx_elements_of_many_attributes": (
        "docx",
        _docx_attributes,
        256 * 1024,
        _expect_document_too_large,
    ),
    "docx_namespace_declarations": (
        "docx",
        lambda: _namespace_declarations("docx"),
        1024 * 1024,
        _expect_document_too_large,
    ),
    "pptx_namespace_declarations": (
        "pptx",
        lambda: _namespace_declarations("pptx"),
        1024 * 1024,
        _expect_document_too_large,
    ),
    "docx_entity_references": ("docx", _docx_entity_references, 128 * 1024, _expect_malformed),
    "xlsx_entity_references": ("xlsx", _xlsx_entity_references, 128 * 1024, _expect_malformed),
    "docx_dtd_declarations": ("docx", _docx_dtd_declarations, 512 * 1024, _expect_malformed),
    "docx_johab_hides_a_pi_end": ("docx", _docx_johab_references, 128 * 1024, _expect_malformed),
    "docx_content_types_overrides": (
        "docx",
        _content_types_overrides,
        2 * 1024 * 1024,
        _expect_document_too_large,
    ),
}


# The cases whose power is memory: they stream 1.5 million events through Python before the
# refusal (0.75 s on a fast core; 2.1 s on this machine's efficiency cores, U16-Y2), so they get
# a time bound with room for a slow runner. Fault N2 (declarations uncounted) and the red run at
# 4b80c43 overran the memory bound, which stays.
SLOW_CASE_SECONDS = {"docx_two_million_empty_elements": 8.0, "pptx_two_million_empty_elements": 8.0}


@pytest.mark.slow  # each starts a Python process
@pytest.mark.parametrize("case", list(LIBRARY_CASES))
def test_office_library_work_is_bounded_by_its_charge__ING_103__SEC_092(
    case: str, tmp_path: Path
) -> None:
    """Every step of an Office parse, inside a library too, costs at most a constant times what
    it is charged, and memory is bounded before a library builds a tree (owner, 2026-12-19, the
    audit of the re-review of FB-U16e): a number format code over `MAX_FORMAT_CODE` characters is
    not classified (U16-V1); each relationship is resolved once, its type searched and its part
    name normalized once, equal names one object (U16-V2); a Word or PowerPoint package over the
    member or relationship cap, or repeating a relationship `Id`, is refused before
    `python-docx` opens it (U16-V3); and one whose XML members hold more nodes (attributes
    included) than `MAX_LIBRARY_NODES` fails `document_too_large` before a library builds them
    (U16-V4). Each probe finishes or fails within 2 s and 100 MB in a fresh process."""
    from retrellysrag.security.zipcheck import check_zip

    format_id, build, size, check = LIBRARY_CASES[case]
    data = build()
    assert len(data) < size
    check_zip(data, max_total_bytes=1024**3, max_ratio=100).close()  # not refused as a bomb
    seconds = SLOW_CASE_SECONDS.get(case, CASE_SECONDS)
    outcome, peak, elapsed = _bounded_in_child(format_id, data, tmp_path, seconds=seconds)
    assert peak < PEAK_BYTES and elapsed < seconds
    check(outcome)


def _library_members(format_id: str, data: bytes) -> set[str]:
    """The members `python-docx` or `python-pptx` builds into a tree when it opens `data`, as the
    library itself reports them (the oracle of what `_count_parts` counts): `[Content_Types].xml`,
    the relationships member of the package and of every part it loads, and every part it loads
    as an XML part (any other part it keeps as bytes)."""
    import posixpath

    if format_id == "docx":
        import docx
        from docx.opc.part import XmlPart as DocxXmlPart

        package: Any = docx.Document(io.BytesIO(data)).part.package
        xml_part: type = DocxXmlPart
    else:
        import pptx
        from pptx.opc.package import XmlPart as PptxXmlPart

        package = pptx.Presentation(io.BytesIO(data)).part.package
        xml_part = PptxXmlPart
    built = {"[Content_Types].xml", "_rels/.rels"}
    for part in package.iter_parts():
        member = str(part.partname)[1:]
        folder, base = posixpath.split(member)
        built.add(posixpath.join(folder, "_rels", f"{base}.rels"))
        if isinstance(part, xml_part):
            built.add(member)
    return built & set(ob.members_of(data))


def _package_counts(format_id: str, data: bytes) -> tuple[int, int, int]:
    """The test's own count of what a package holds: its members, the relationships the members
    the library builds state, and the nodes of those members (elements, comments, processing
    instructions, attributes and namespace declarations)."""
    from lxml import etree

    nodes = relationships = 0
    members = ob.members_of(data)
    for name in _library_members(format_id, data):
        events = etree.iterparse(
            io.BytesIO(members[name]),
            events=("start", "comment", "pi", "start-ns"),
            resolve_entities=False,
        )
        for event, element in events:
            nodes += 1
            if event == "start":
                nodes += len(element.attrib)
                relationships += element.tag == PACKAGE_RELATIONSHIP
    return len(members), relationships, nodes


def _spy_opens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record each call of `python-docx`'s `Document` and `python-pptx`'s `Presentation`."""
    import docx
    import pptx

    opened: list[str] = []
    for module, name in ((docx, "Document"), (pptx, "Presentation")):
        real = getattr(module, name)

        def spy(*args: Any, _real: Any = real, _name: str = name) -> Any:
            opened.append(_name)
            return _real(*args)

        monkeypatch.setattr(module, name, spy)
    return opened


def _one_more_member(format_id: str, data: bytes) -> bytes:
    return ob.with_member(data, f"{'word' if format_id == 'docx' else 'ppt'}/extra.bin", b"x")


def _one_more_relationship(format_id: str, data: bytes) -> bytes:
    part = "word/_rels/document.xml.rels" if format_id == "docx" else "_rels/.rels"
    rel = f'<Relationship Id="zExtra" Type="x" Target="{REL_NS}" TargetMode="External"/>'
    return ob.replace_in_part(data, part, "</Relationships>", rel + "</Relationships>")


def _main_part(format_id: str) -> tuple[str, str]:
    """The main part of a package (a part the library builds) and its root's start tag."""
    if format_id == "docx":
        return "word/document.xml", "<w:document "
    return "ppt/presentation.xml", "<p:presentation "


def _in_main_part(content: str) -> Callable[[str, bytes], bytes]:
    """An edit adding `content` at the end of the main part's root."""

    def grow(format_id: str, data: bytes) -> bytes:
        part, start = _main_part(format_id)
        end = "</" + start[1:].strip() + ">"
        return ob.edit_zip(data, lambda m: _replace_member(m, part, end, content + end))

    return grow


def _on_main_root(attribute: str) -> Callable[[str, bytes], bytes]:
    """An edit adding `attribute` (an attribute or a namespace declaration) to the main part's
    root."""

    def grow(format_id: str, data: bytes) -> bytes:
        part, start = _main_part(format_id)
        return ob.edit_zip(data, lambda m: _replace_member(m, part, start, f"{start}{attribute} "))

    return grow


# (cap, its index in `_package_counts`, the edit adding one): each cap pinned at its boundary.
PACKAGE_CAPS = {
    "members": ("MAX_PACKAGE_PARTS", 0, _one_more_member),
    "relationships": ("MAX_RELATIONSHIPS", 1, _one_more_relationship),
    "nodes_an_element": ("MAX_LIBRARY_NODES", 2, _in_main_part("<x/>")),
    "nodes_an_attribute": ("MAX_LIBRARY_NODES", 2, _on_main_root('extra=""')),
    "nodes_a_namespace_declaration": ("MAX_LIBRARY_NODES", 2, _on_main_root('xmlns:zz="urn:z"')),
    "nodes_a_comment": ("MAX_LIBRARY_NODES", 2, _in_main_part("<!---->")),
    "nodes_a_processing_instruction": ("MAX_LIBRARY_NODES", 2, _in_main_part("<?a?>")),
}


@pytest.mark.parametrize("format_id", ["docx", "pptx"])
@pytest.mark.parametrize("cap", list(PACKAGE_CAPS))
def test_office_package_caps_are_counted_before_a_library_opens_it__ING_103(
    cap: str, format_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Word or PowerPoint package holding as many members, relationships or nodes as a cap
    allows is read; one more fails `document_too_large` before `python-docx` or `python-pptx`
    opens it (U16-V3, U16-V4). A node is an element, an attribute, a namespace declaration, a
    comment or a processing instruction of a part the library builds (U16-X1, U16-X2; owner,
    2026-12-20). The caps are lowered to the package's own counts, made by the test's own reader
    over the members the library itself reports building (`_library_members`)."""
    from retrellysrag.ingest.parsers import office

    name, index, grow = PACKAGE_CAPS[cap]
    data = _wide_docx() if format_id == "docx" else _wide_pptx()
    monkeypatch.setattr(office, name, _package_counts(format_id, data)[index])
    assert isinstance(_parse(format_id, data), ParseResult)  # at the cap: read
    bigger = grow(format_id, data)
    assert _package_counts(format_id, bigger)[index] == _package_counts(format_id, data)[index] + 1
    opened = _spy_opens(monkeypatch)
    assert _cause(_fails(format_id, bigger)) == "document_too_large"
    assert opened == []


@pytest.mark.parametrize("format_id", ["docx", "pptx"])
def test_office_repeated_relationship_id_is_refused_before_the_library__ING_103(
    format_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relationships part stating one `Id` twice breaks the `Id`'s uniqueness (an `xsd:ID`
    in the Open Packaging Conventions' schema) and is refused as `malformed_xml` before the
    library opens it (U16-V3); the package with that relationship stated once is read."""
    data = _wide_docx() if format_id == "docx" else _wide_pptx()
    part = "word/_rels/document.xml.rels" if format_id == "docx" else "_rels/.rels"

    def link(rel_id: str) -> str:
        return f'<Relationship Id="{rel_id}" Type="x" Target="{REL_NS}" TargetMode="External"/>'

    fine = ob.replace_in_part(data, part, "</Relationships>", link("zA") + "</Relationships>")
    assert isinstance(_parse(format_id, fine), ParseResult)
    repeated = ob.replace_in_part(fine, part, "</Relationships>", link("zA") + "</Relationships>")
    opened = _spy_opens(monkeypatch)
    assert _cause(_fails(format_id, repeated)) == "malformed_xml"
    assert opened == []


def _date_cell_with_code(code: str) -> bytes:
    """A workbook whose A1 holds 45000 in a cell style of the number format `code`."""

    def edit(members: dict[str, bytes]) -> None:
        _number_formats([code])(members)
        _replace_member(
            members,
            SHEET,
            '<c r="A1" t="inlineStr"><is><t>a</t></is></c>',
            '<c r="A1" s="1"><v>45000</v></c>',
        )

    return ob.edit_zip(_xlsx_cells({"A1": "a"}), edit)


def test_xlsx_number_format_code_over_the_bound_is_not_classified__ING_103() -> None:
    """A date format code of `MAX_FORMAT_CODE` characters makes a date (`openpyxl` agrees); one
    character more and the code is not classified, so the cell keeps its number (U16-V1: the
    bound is checked before `openpyxl` sees the code)."""
    from openpyxl.styles.numbers import is_date_format

    from retrellysrag.ingest.parsers import office

    def code(length: int) -> str:
        return "yyyy-mm-dd" + '"' + "x" * (length - 12) + '"'

    at, over = code(office.MAX_FORMAT_CODE), code(office.MAX_FORMAT_CODE + 1)
    assert len(at) == office.MAX_FORMAT_CODE and is_date_format(at) and is_date_format(over)
    assert _expect_texts("S", "| 2023-03-15 |")(_parse("xlsx", _date_cell_with_code(at))) is None
    assert _expect_texts("S", "| 45000 |")(_parse("xlsx", _date_cell_with_code(over))) is None


def _work_of(format_id: str, data: bytes, monkeypatch: pytest.MonkeyPatch) -> int:
    """The steps one parse charges, read from its work counter."""
    from retrellysrag.ingest.parsers import office

    counters: list[Any] = []

    class Recording(office._Work):
        def __init__(self) -> None:
            super().__init__()
            counters.append(self)

    with monkeypatch.context() as patch:
        patch.setattr(office, "_Work", Recording)
        _parse(format_id, data)
    (counter,) = counters
    return int(counter.done)


def test_xlsx_number_format_code_is_charged_for_each_character__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`openpyxl`'s check of a code may scan it once for each of its characters, so a code it
    classifies is charged one step per character, not one per 64 (U16-V1): 100 distinct codes
    of 255 characters cost at least 25,000 steps more than 100 codes of 4."""

    def book(length: int) -> bytes:
        codes = [f"{i:03d}" + "0" * (length - 3) for i in range(100)]
        return ob.edit_zip(_xlsx_cells({"A1": "a"}), _number_formats(codes))

    short, long = _work_of("xlsx", book(4), monkeypatch), _work_of("xlsx", book(255), monkeypatch)
    assert long - short >= 100 * 250


def test_xlsx_relationship_type_is_charged_once__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A relationship's type is scanned once, where it is stated, and charged once for its
    characters (U16-V2): a type of 640,000 characters named by 1,000 `<sheet>` entries costs at
    least the 10,000 steps of its characters and far less than once per entry."""
    long = _work_of("xlsx", _long_relationship_type(640_000, 1_000), monkeypatch)
    short = _work_of("xlsx", _long_relationship_type(0, 1_000), monkeypatch)
    assert 640_000 // 64 <= long - short < 2 * 640_000 // 64


def test_xlsx_part_already_read_is_found_without_comparing_names__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two relationships naming one part share one part-name object, so finding the part already
    read compares no names (U16-V2: otherwise every entry compares two equal names character by
    character, a scan no step charges). Each part name is counted when it is compared: 1,000
    entries naming the two relationships in turn compare a handful of names, not one per entry."""
    from retrellysrag.ingest.parsers import office

    compared = [0]

    class Counted(str):
        __hash__ = str.__hash__

        def __eq__(self, other: object) -> bool:
            compared[0] += 1
            return str.__eq__(self, other)

    real = office._part_name
    monkeypatch.setattr(office, "_part_name", lambda target: Counted(real(target)))
    data = _long_sheet_part_name(length=10, entries=1_000)
    assert _expect_texts("S", "| a |")(_parse("xlsx", data)) is None
    assert compared[0] < 10


def test_xlsx_cell_value_is_charged_for_its_characters__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cell's value is charged for the characters read to type and convert it, even when the
    text it gives is short: 100 numbers of 6,402 characters cost at least 10,000 steps more than
    100 numbers of 2 (a step for every 64 characters)."""

    def book(digits: int) -> bytes:
        rows = "".join(
            f'<row r="{r}"><c r="A{r}"><v>1.{"1" * digits}</v></c></row>' for r in range(1, 101)
        )

        def edit(members: dict[str, bytes]) -> None:
            sheet = members[SHEET].decode()
            members[SHEET] = re.sub(
                r"<sheetData>.*</sheetData>", f"<sheetData>{rows}</sheetData>", sheet
            ).encode()

        return ob.pad_to_ratio(ob.edit_zip(_xlsx_cells({"A1": "a"}), edit))

    long, short = _work_of("xlsx", book(6_400), monkeypatch), _work_of("xlsx", book(0), monkeypatch)
    assert long - short >= 100 * 6_400 // 64


def test_xlsx_sheet_relationship_resolved_once_still_skips_and_reads__ING_147() -> None:
    """Each workbook relationship is resolved once (U16-V2) and read as before: an entry whose
    relationship names a missing member is skipped, an entry naming a chartsheet relationship is
    skipped, and a part two relationships name (one through `./` and `..`) is read once, for the
    first entry."""

    def edit(members: dict[str, bytes]) -> None:
        rels = (
            f'<Relationship Id="gone" Type="{ob.REL_WORKSHEET}" Target="worksheets/none.xml"/>'
            f'<Relationship Id="chart" Type="{REL_NS}/chartsheet" Target="/{SHEET}"/>'
            f'<Relationship Id="same" Type="{ob.REL_WORKSHEET}" '
            'Target="./worksheets/../worksheets/sheet1.xml"/>'
        )
        _replace_member(members, WORKBOOK_RELS, "</Relationships>", rels + "</Relationships>")
        names = ["GONE", "CHART", "SAME"]
        entries = _sheet_entries(["gone", "chart", "same"], 3, names)
        _replace_member(members, "xl/workbook.xml", "<sheets>", "<sheets>" + entries)

    assert _expect_texts("SAME", "| a |")(_parse("xlsx", _xlsx_members_edit(edit))) is None


# --- U16-V5: the readers that replaced the libraries keep the text honest documents carry ----


def _oracle_cells(data: bytes) -> dict[str, object]:
    """`openpyxl`'s cached values of the first sheet, by cell address (the oracle)."""
    import openpyxl

    sheet = openpyxl.load_workbook(io.BytesIO(data), data_only=True).worksheets[0]
    return {c.coordinate: c.value for row in sheet.iter_rows() for c in row if c.value is not None}


def _shared_strings(items: list[str], doctype: str = "") -> bytes:
    """A workbook (`S`) whose shared strings part holds one `<si>` of each raw content of
    `items`, `doctype` before its root, and whose cells A1, A2, ... name them in turn (`openpyxl`
    writes inline strings, so the part is written here)."""
    strings = "".join(f"<si>{item}</si>" for item in items)
    part = f'{doctype}<sst xmlns="{ob.SML_NS}" count="{len(items)}">{strings}</sst>'
    data = ob.add_part(
        _xlsx_cells({"A1": "a"}),
        "xl/sharedStrings.xml",
        part,
        content_type=ob.CT_SHARED_STRINGS,
        relationship_type=ob.REL_SHARED_STRINGS,
        relationships_part=WORKBOOK_RELS,
        target="sharedStrings.xml",
    )
    rows = "".join(
        f'<row r="{i}"><c r="A{i}" t="s"><v>{i - 1}</v></c></row>' for i in range(1, len(items) + 1)
    )

    def edit(members: dict[str, bytes]) -> None:
        sheet = members[SHEET].decode()
        members[SHEET] = re.sub(
            r"<sheetData>.*</sheetData>", f"<sheetData>{rows}</sheetData>", sheet
        ).encode()

    return ob.edit_zip(data, edit)


def test_xlsx_shared_string_runs_and_escapes_as_openpyxl_reads_them__ING_333() -> None:
    """A shared string of formatted runs is the text of its runs in order, after its plain `<t>`
    (faults F18, runs dropped); `_x005F_` is removed as `openpyxl` removes it (fault F20)."""
    data = _shared_strings(
        ["<t>lead </t><r><t>ab</t></r><r><rPr><b/></rPr><t>cd</t></r>", "<t>_x005F_x000D_ done</t>"]
    )
    assert _oracle_cells(data) == {"A1": "lead abcd", "A2": "_x000D_ done"}
    assert _expect_texts("S", "| lead abcd |\n| _x000D_ done |")(_parse("xlsx", data)) is None


def test_xlsx_rows_and_cells_without_an_address__ING_333() -> None:
    """A row with no `r` is the row after the one before, a cell with no `r` the column after the
    one before, as `openpyxl` reads them (faults F16 and F17)."""
    rows = (
        '<sheetData><row r="2"><c r="B2" t="inlineStr"><is><t>b2</t></is></c>'
        '<c t="inlineStr"><is><t>c2</t></is></c></row>'
        '<row><c t="inlineStr"><is><t>a3</t></is></c></row></sheetData>'
    )

    def edit(members: dict[str, bytes]) -> None:
        sheet = members[SHEET].decode()
        members[SHEET] = re.sub(r"<sheetData>.*</sheetData>", rows, sheet).encode()

    data = ob.edit_zip(_xlsx_cells({"A1": "a"}), edit)
    assert _oracle_cells(data) == {"B2": "b2", "C2": "c2", "A3": "a3"}
    result = _parse("xlsx", data)
    (table,) = [b for b in result.blocks if b.kind == "table"]
    assert table.native["cell_range"] == "A2:C3"
    assert table.text == "|  | b2 | c2 |\n| a3 |  |  |"


def test_xlsx_dates_counted_from_1904__ING_333() -> None:
    """A workbook that counts dates from 1904 (`date1904="1"`, as Excel and `openpyxl` write it)
    reads its date cells from that epoch (fault F19)."""
    import datetime

    from openpyxl.utils.datetime import CALENDAR_MAC_1904

    def fill(wb: Any) -> None:
        wb.epoch = CALENDAR_MAC_1904
        wb.active.title = "S"
        wb.active["A1"] = datetime.datetime(2020, 1, 1)

    data = ob.xlsx_bytes(fill)
    assert b'date1904="1"' in ob.members_of(data)["xl/workbook.xml"]
    assert _oracle_cells(data) == {"A1": datetime.datetime(2020, 1, 1)}
    assert _expect_texts("S", "| 2020-01-01 |")(_parse("xlsx", data)) is None


def test_docx_run_tab_and_a_paragraph_s_own_numbering__ING_333() -> None:
    """A run's `w:tab` is a tab in its text, as `python-docx` reads it (fault W1); a paragraph
    numbered by its own `w:numPr` (Word's list on `List Paragraph`) is a list item (fault W9)."""
    from docx import Document
    from docx.oxml import parse_xml

    def fill(doc: Any) -> None:
        doc.add_paragraph().add_run("left\tright")
        item = doc.add_paragraph("ITEM", style="List Paragraph")
        item._p.get_or_add_pPr().append(
            parse_xml(
                f'<w:numPr xmlns:w="{ob.W_NS}"><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
            )
        )

    data = ob.docx_bytes(fill)
    oracle = [p.text for p in Document(io.BytesIO(data)).paragraphs]
    assert oracle == ["left\tright", "ITEM"]
    blocks = [(b.kind, b.text) for b in _parse("docx", data).blocks]
    assert blocks == [("paragraph", "left\tright"), ("list_item", "ITEM")]


def test_pptx_field_text_is_read__ING_333() -> None:
    """A field (`a:fld`: a slide number, a date) is text of its paragraph, as `python-pptx`
    reads it (fault W11)."""
    from pptx import Presentation
    from pptx.oxml import parse_xml
    from pptx.util import Inches

    def fill(prs: Any) -> None:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
        box.text_frame.text = "Slide "
        paragraph = box.text_frame.paragraphs[0]._p
        field = (
            f'<a:fld xmlns:a="{A_NS}" id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" '
            'type="slidenum"><a:t>7</a:t></a:fld>'
        )
        paragraph.append(parse_xml(field))

    data = ob.pptx_bytes(fill)
    (shape,) = Presentation(io.BytesIO(data)).slides[0].shapes
    assert shape.text_frame.text == "Slide 7"
    assert [b.text for b in _parse("pptx", data).blocks] == ["Slide 7"]


# --- U16-V6, V8, V9 ----------------------------------------------------------------------------


def _utf32_body(members: dict[str, bytes]) -> None:
    """The Word body written in UTF-32 with a byte order mark, 5,000 elements in it: `lxml`'s
    streaming reader cannot read that form, `python-docx`'s parser can."""
    text = members["word/document.xml"].decode()
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text).replace(
        "<w:sectPr", "<w:x/>" * 5_000 + "<w:sectPr"
    )
    members["word/document.xml"] = b"\xff\xfe\x00\x00" + text.encode("utf-32-le")


def _unread_member_not_xml(format_id: str) -> Callable[[dict[str, bytes]], None]:
    """A member no relationship names, typed as one the library builds, that is not well-formed
    XML (so the library never loads it)."""
    types = {
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml",
    }

    def edit(members: dict[str, bytes]) -> None:
        name = f"{'word' if format_id == 'docx' else 'ppt'}/first.xml"
        members[name] = b"<x><y></x>"
        override = f'<Override PartName="/{name}" ContentType="{types[format_id]}"/>'
        _replace_member(members, "[Content_Types].xml", "</Types>", override + "</Types>")

    return edit


UNREADABLE_MEMBERS = {
    "docx_body_in_utf32": ("docx", _utf32_body),
    "docx_member_not_well_formed": ("docx", _unread_member_not_xml("docx")),
    "pptx_member_not_well_formed": ("pptx", _unread_member_not_xml("pptx")),
}


@pytest.mark.parametrize("case", list(UNREADABLE_MEMBERS))
def test_office_counted_member_the_streaming_reader_cannot_read_is_refused__ING_103(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A member the library would build that the counting pass's streaming reader cannot read
    fails `malformed_xml` before the library opens the package: `python-docx` reads a body in
    UTF-32 with a byte order mark, which `lxml`'s streaming reader does not, so a member skipped
    by the count could be built uncounted (FB-U16h; at c2050e4 the body parsed, 200,000 elements
    built, none counted)."""
    format_id, edit = UNREADABLE_MEMBERS[case]
    data = ob.edit_zip(_wide_docx() if format_id == "docx" else _wide_pptx(), edit)
    opened = _spy_opens(monkeypatch)
    assert _cause(_fails(format_id, data)) == "malformed_xml"
    assert opened == []


# Members the scan cannot read as markup in any encoding it knows, a DOCTYPE in each: UTF-32
# with a byte order mark (read by `python-docx`'s parser, not by the scan's table) and EBCDIC.
UNKNOWN_STARTS: dict[str, bytes] = {
    "utf32le_bom": b"\xff\xfe\x00\x00" + '<!DOCTYPE r [<!ENTITY e "E">]><r/>'.encode("utf-32-le"),
    "utf32be_bom": b"\x00\x00\xfe\xff" + '<!DOCTYPE r [<!ENTITY e "E">]><r/>'.encode("utf-32-be"),
    "ebcdic": '<!DOCTYPE r [<!ENTITY e "E">]><r/>'.encode("cp037"),
}


@pytest.mark.parametrize("case", list(UNKNOWN_STARTS))
def test_prolog_scan_refuses_a_start_it_cannot_read__SEC_091(case: str) -> None:
    """The prolog scan refuses a member whose first character, in the encoding it found, is not
    `<`: an encoding it does not know could hide a DOCTYPE from it (fault D3; `python-docx`
    reads UTF-32 with a byte order mark and builds its DTD)."""
    import io as io_module

    from retrellysrag.ingest.parsers import office

    with pytest.raises(RagError) as caught:
        office._check_prolog(io_module.BytesIO(UNKNOWN_STARTS[case]), office._Work())
    assert _cause(caught.value) == "malformed_xml"


BULK = 5_000  # the elements each case adds to one member


def _noise() -> str:
    """A comment of fixed random digits: a member `pad_to_ratio` does not pad (it pads `.xml`
    and `.rels`) stays under SEC-092's ratio."""
    import random

    rng = random.Random(0)
    return "<!--" + "".join(rng.choice("0123456789abcdef") for _ in range(2_000)) + "-->"


def _bulk_in(part: str, end: str) -> Callable[[dict[str, bytes]], None]:
    return lambda members: _replace_member(members, part, end, "<x/>" * BULK + end)


def _xml_as_png(members: dict[str, bytes]) -> None:
    """A PowerPoint member typed `image/png`, a type `python-pptx` registers to a part class it
    keeps as bytes, whose bytes are XML."""
    members["ppt/media/fake.png"] = ("<x>" + "<x/>" * BULK + _noise() + "</x>").encode()
    override = '<Override PartName="/ppt/media/fake.png" ContentType="image/png"/>'
    _replace_member(members, "[Content_Types].xml", "</Types>", override + "</Types>")


def _header_by_extension(members: dict[str, bytes]) -> None:
    """A Word header the document names, its content type given by its extension's default."""
    header_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"
    members["word/extra.hdr"] = (
        f'<w:hdr xmlns:w="{ob.W_NS}"><w:p/>' + "<w:x/>" * BULK + _noise() + "</w:hdr>"
    ).encode()
    default = f'<Default Extension="hdr" ContentType="{header_type}"/>'
    _replace_member(members, "[Content_Types].xml", "<Default ", default + "<Default ")
    rel = f'<Relationship Id="zHdr" Type="{REL_NS}/header" Target="extra.hdr"/>'
    rels = "word/_rels/document.xml.rels"
    _replace_member(members, rels, "</Relationships>", rel + "</Relationships>")


def _document_typed_twice(members: dict[str, bytes]) -> None:
    """The document part's elements, with a first override typing it as plain XML (a type the
    library keeps as bytes) before its real one: the libraries keep the last override of a
    part name."""
    _bulk_in("word/document.xml", "</w:document>")(members)
    plain = '<Override PartName="/word/document.xml" ContentType="application/xml"/>'
    _replace_member(members, "[Content_Types].xml", "<Override ", plain + "<Override ")


def _document_override_in_capitals(members: dict[str, bytes]) -> None:
    """The document part's elements, its override's part name written in capitals: both
    libraries compare part names without case (U16-Y3, fault L3)."""
    _bulk_in("word/document.xml", "</w:document>")(members)
    _replace_member(
        members,
        "[Content_Types].xml",
        'PartName="/word/document.xml"',
        'PartName="/WORD/DOCUMENT.XML"',
    )


def _header_by_extension_in_capitals(members: dict[str, bytes]) -> None:
    """`_header_by_extension` with the default's extension written in capitals."""
    _header_by_extension(members)
    _replace_member(members, "[Content_Types].xml", 'Extension="hdr"', 'Extension="HDR"')


# (format, edit, member, whether the library builds it): elements added to one member.
COUNTED_SET_CASES: dict[str, tuple[str, Callable[[dict[str, bytes]], None], str, bool]] = {
    "docx_part_kept_as_bytes": (
        "docx",
        _bulk_in("word/stylesWithEffects.xml", "</w:styles>"),
        "word/stylesWithEffects.xml",
        False,
    ),
    "pptx_xml_in_a_part_class_kept_as_bytes": (
        "pptx",
        _xml_as_png,
        "ppt/media/fake.png",
        False,
    ),
    "docx_part_built_by_its_override": (
        "docx",
        _bulk_in("word/document.xml", "</w:document>"),
        "word/document.xml",
        True,
    ),
    "docx_part_built_by_its_extension": ("docx", _header_by_extension, "word/extra.hdr", True),
    "docx_part_built_by_its_override_in_capitals": (
        "docx",
        _document_override_in_capitals,
        "word/document.xml",
        True,
    ),
    "docx_part_built_by_its_extension_in_capitals": (
        "docx",
        _header_by_extension_in_capitals,
        "word/extra.hdr",
        True,
    ),
    "docx_part_built_by_its_last_override": (
        "docx",
        _document_typed_twice,
        "word/document.xml",
        True,
    ),
}


@pytest.mark.parametrize("case", list(COUNTED_SET_CASES))
def test_office_only_parts_the_library_builds_are_counted__ING_103(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the members a library builds into a tree count against the node budget (owner,
    2026-12-20; U16-X3 (b)): `[Content_Types].xml`, every relationships member, and each part
    whose content type (its override, else its extension's default) the library's part factory
    maps to an XML part class. 5,000 elements in a member the library keeps as bytes leave a
    budget of the package's built nodes plus 100 untouched; in a member it builds they pass it.
    The library itself reports which members it builds (`_library_members`)."""
    from retrellysrag.ingest.parsers import office

    format_id, edit, member, built = COUNTED_SET_CASES[case]
    data = _wide_docx() if format_id == "docx" else _wide_pptx()
    grown = ob.pad_to_ratio(ob.edit_zip(data, edit))
    assert (member in _library_members(format_id, grown)) is built
    monkeypatch.setattr(office, "MAX_LIBRARY_NODES", _package_counts(format_id, data)[2] + 100)
    assert isinstance(_parse(format_id, data), ParseResult)
    if built:
        assert _cause(_fails(format_id, grown)) == "document_too_large"
    else:
        assert isinstance(_parse(format_id, grown), ParseResult)


def test_xlsx_rich_string_join_is_charged_for_its_copy__ING_103() -> None:
    """Joining a string's runs copies their text, and the copy is charged a step for every 64
    characters (U16-X4, rebuilt without a DTD: no entity reference can split a text now that a
    DOCTYPE is refused): 1,000 runs of 640 characters cost at least 10,000 steps (fault G5)."""
    from retrellysrag.ingest.parsers import office

    work = office._Work()
    text = office._Rich(pieces=["x" * 640] * 1_000).content(work)
    assert len(text) == 640_000
    assert work.done >= 640_000 // 64


def test_comments_and_processing_instructions_are_charged__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The streaming reader charges a step for each comment and processing instruction, as for
    an element (U16-V6, fault F12): a sheet of 20,000 of them fails a work limit its cells and
    rows are far below."""
    from retrellysrag.ingest.parsers import office

    clean = _xlsx_cells({"A1": "a"})
    noise = "</sheetData>" + "<!--c--><?p?>" * 10_000
    noisy = ob.pad_to_ratio(ob.replace_in_part(clean, SHEET, "</sheetData>", noise))
    monkeypatch.setattr(office, "MAX_DOCUMENT_WORK", 15_000)
    assert _expect_texts("S", "| a |")(_parse("xlsx", clean)) is None
    assert _cause(_fails("xlsx", noisy)) == "document_too_large"


def test_xlsx_row_of_every_column_is_read_and_one_more_refused__ING_103() -> None:
    """A row of Excel's 16,384 columns is read; a row of 16,385 cells is `document_too_large`
    (U16-V8, fault F3: `>=` refused the full row)."""
    from retrellysrag.ingest.parsers import office

    full = _xlsx_row_of_empty_cells(office.MAX_ROW_CELLS)
    assert _expect_texts("S", "| a |")(_parse("xlsx", full)) is None
    over = _xlsx_row_of_empty_cells(office.MAX_ROW_CELLS + 1)
    assert _cause(_fails("xlsx", over)) == "document_too_large"


# --- U16-Y1: a DOCTYPE is refused in every Office member before libxml2 reads it (owner,
# 2026-12-21) -------------------------------------------------------------------------------------

DOCTYPE = '<!DOCTYPE {root} [<!ENTITY e "E">]>'


def _declaration(encoding: str) -> str:
    return f'<?xml version="1.0" encoding="{encoding}"?>'


# A comment whose `-->` starts on the last byte of the scan's third chunk (the scan reads 4
# bytes, then chunks of `_PROLOG_CHUNK`): its end is split across two chunks.
_COMMENT_TO_BOUNDARY = 4 + 3 * 65_536 - 1 - 4


# How a member's XML is written as bytes: each of the forms `libxml2` reads (a byte order mark,
# UTF-16 and UTF-32 found by their first characters, a declared encoding) and the forms around a
# DOCTYPE (comments and a processing instruction before it, a comment longer than the scan's
# chunk, the keyword in lower case).
ENCODED_FORMS: dict[str, Callable[[str, str], bytes]] = {
    "utf8": lambda head, body: (head + body).encode(),
    "utf8_bom": lambda head, body: b"\xef\xbb\xbf" + (head + body).encode(),
    # FB-S3: a UTF-8 byte order mark with the declaration Office writes (an allowed name).
    "utf8_bom_declared": lambda head, body: (
        b"\xef\xbb\xbf" + (_declaration("UTF-8") + head + body).encode()
    ),
    "utf16le_bom": lambda head, body: b"\xff\xfe" + (head + body).encode("utf-16-le"),
    "utf16be_bom": lambda head, body: b"\xfe\xff" + (head + body).encode("utf-16-be"),
    "utf16le_declared": lambda head, body: (_declaration("UTF-16") + head + body).encode(
        "utf-16-le"
    ),
    "utf16be_declared": lambda head, body: (_declaration("UTF-16") + head + body).encode(
        "utf-16-be"
    ),
    "utf32le_declared": lambda head, body: (_declaration("UTF-32") + head + body).encode(
        "utf-32-le"
    ),
    "utf32be_declared": lambda head, body: (_declaration("UTF-32") + head + body).encode(
        "utf-32-be"
    ),
    "latin1_declared": lambda head, body: (_declaration("ISO-8859-1") + head + body).encode(
        "latin-1"
    ),
    "comment_and_pi_first": lambda head, body: (
        _declaration("UTF-8") + "<!-- first -->\n<?app note?>" + head + body
    ).encode(),
    "comment_across_chunks": lambda head, body: (
        "<!--" + "c" * _COMMENT_TO_BOUNDARY + "-->" + head + body
    ).encode(),
}


@pytest.mark.parametrize("form", list(ENCODED_FORMS))
def test_doctype_is_refused_in_every_encoding_before_libxml2_reads_it__SEC_091(form: str) -> None:
    """A worksheet written in each form `libxml2` reads parses; the same worksheet with a DOCTYPE
    before its root fails `malformed_xml` (owner, 2026-12-21; U16-Y1): the parser scans each
    member's prolog in the encoding `libxml2` would use and refuses any `<!` that does not open a
    comment. Each form pins one branch of the scan both ways."""
    from retrellysrag.ingest.parsers import office

    assert office._PROLOG_CHUNK == 65_536  # `_COMMENT_TO_BOUNDARY` is computed from it
    text = ob.members_of(_xlsx_cells({"A1": "a"}))[SHEET].decode()
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)

    def with_sheet(head: str) -> bytes:
        def edit(members: dict[str, bytes]) -> None:
            members[SHEET] = ENCODED_FORMS[form](head, body)

        return ob.pad_to_ratio(ob.edit_zip(_xlsx_cells({"A1": "a"}), edit))

    assert _expect_texts("S", "| a |")(_parse("xlsx", with_sheet(""))) is None
    assert _cause(_fails("xlsx", with_sheet(DOCTYPE.format(root="worksheet")))) == "malformed_xml"


# Members holding a DOCTYPE the parser refuses outright: a declared encoding that does not write
# markup as ASCII (UTF-7, which `libxml2` decodes, so a DOCTYPE could hide in it), the keyword in
# lower case, and a text before the root (not XML, or an encoding the scan does not know).
REFUSED_PROLOGS: dict[str, bytes] = {
    "utf7_declared": _declaration("UTF-7").encode() + "<worksheet/>".encode("utf-7"),
    "unknown_declared_encoding": _declaration("X-NO-SUCH").encode() + b"<worksheet/>",
    "doctype_in_lower_case": b"<!doctype worksheet><worksheet/>",
    "cdata_before_the_root": b"<![CDATA[x]]><worksheet/>",
    "text_before_the_root": b"x<worksheet/>",
    # U16-Z1: in JOHAB the lead byte 0xD9 takes `?` as its second byte, so the instruction's end
    # the scan would see is inside a character for `libxml2`, which then reads the DOCTYPE.
    "johab_hides_a_pi_end": _declaration("JOHAB").encode()
    + b"<?a \xd9?><worksheet>?>"
    + b'<!DOCTYPE worksheet [<!ENTITY e "">]><worksheet>&e;x</worksheet>',
    # U16-Z3: the XML grammar writes the declaration's `=` with white space around it (`Eq`) and
    # either quote; `libxml2` honours both, so the scan's regex must find the JOHAB name in both.
    "johab_declared_in_single_quotes": b"<?xml version='1.0' encoding='JOHAB'?>"
    + b"<?a \xd9?><worksheet>?>"
    + b'<!DOCTYPE worksheet [<!ENTITY e "">]><worksheet>&e;x</worksheet>',
    "johab_declared_with_spaces_around_equals": b'<?xml version="1.0" encoding = "JOHAB"?>'
    + b"<?a \xd9?><worksheet>?>"
    + b'<!DOCTYPE worksheet [<!ENTITY e "">]><worksheet>&e;x</worksheet>',
    # FB-S3 (pass-2 review F9): after a UTF-8 byte order mark the declared encoding is checked
    # against the allow-list too, so the scan does not rely on `libxml2` ignoring a multi-byte
    # declaration there (releases before 2.12 switched to it).
    "utf8_bom_johab_declared": b"\xef\xbb\xbf" + _declaration("JOHAB").encode() + b"<worksheet/>",
    "utf8_bom_utf7_declared": b"\xef\xbb\xbf" + _declaration("UTF-7").encode() + b"<worksheet/>",
    # U16-Z2, fault Fc: a declaration that does not close inside the scan's limit; with its
    # encoding (UTF-7) past the limit, the scan would read the member as ASCII and end an
    # instruction at a literal `?>` that `libxml2`, reading UTF-7, reads as text.
    "declaration_longer_than_read": (
        b'<?xml version="1.0"' + b" " * 2_000 + b'encoding="UTF-7"?>'
        b"<?a +AD8APg-+ADw-!DOCTYPE r +AFs-+ADw-!ENTITY h +ACI-?><r>+ACI-+AD4-"
        b"+ADw-!ENTITY e +ACI-E+ACI-+AD4-+AF0-+AD4-<r>&e;x</r>"
    ),
}


@pytest.mark.parametrize("case", list(REFUSED_PROLOGS))
def test_prologs_the_scan_cannot_read_as_ascii_markup_are_refused__SEC_091(case: str) -> None:
    """A worksheet whose prolog the scan cannot read as markup, or that opens a declaration other
    than a comment, fails `malformed_xml` before `libxml2` reads it (owner, 2026-12-21)."""
    data = ob.edit_zip(
        _xlsx_cells({"A1": "a"}), lambda members: members.__setitem__(SHEET, REFUSED_PROLOGS[case])
    )
    assert _cause(_fails("xlsx", data)) == "malformed_xml"


# (format, member, root element): a member of each kind the parser or a library reads.
DOCTYPE_MEMBERS = {
    "docx_content_types": ("docx", "[Content_Types].xml", "Types"),
    "docx_package_relationships": ("docx", "_rels/.rels", "Relationships"),
    "docx_document_relationships": ("docx", "word/_rels/document.xml.rels", "Relationships"),
    "docx_document": ("docx", "word/document.xml", "w:document"),
    "docx_core_properties": ("docx", "docProps/core.xml", "cp:coreProperties"),
    "pptx_content_types": ("pptx", "[Content_Types].xml", "Types"),
    "pptx_slide_layout": ("pptx", "ppt/slideLayouts/slideLayout1.xml", "p:sldLayout"),
    "xlsx_content_types": ("xlsx", "[Content_Types].xml", "Types"),
    "xlsx_workbook": ("xlsx", "xl/workbook.xml", "workbook"),
    "xlsx_workbook_relationships": ("xlsx", WORKBOOK_RELS, "Relationships"),
    "xlsx_styles": ("xlsx", "xl/styles.xml", "styleSheet"),
    "xlsx_core_properties": ("xlsx", "docProps/core.xml", "cp:coreProperties"),
}


@pytest.mark.parametrize("case", list(DOCTYPE_MEMBERS))
def test_doctype_is_refused_in_every_member__SEC_091(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A DOCTYPE in any member the parser or a library reads, `[Content_Types].xml` and the
    relationships members included, fails `malformed_xml`, and a Word or PowerPoint package is
    refused before the library opens it (owner, 2026-12-21; U16-Y1)."""
    format_id, member, root = DOCTYPE_MEMBERS[case]
    base = {"docx": _wide_docx, "pptx": _wide_pptx, "xlsx": lambda: _xlsx_cells({"A1": "a"})}
    data = ob.edit_zip(base[format_id](), lambda m: _with_doctype(m, member, root, ""))
    opened = _spy_opens(monkeypatch)
    assert _cause(_fails(format_id, data)) == "malformed_xml"
    assert opened == []


# --- U16-Z1: the encodings a member read byte by byte may declare (an allow-list) -----------------

# Each single-byte encoding the allow-list holds, by the name `libxml2` reads it under, with the
# aliases of it `libxml2` accepts (each checked here).
ALLOWED_SINGLE_BYTE: dict[str, tuple[str, ...]] = {
    "US-ASCII": ("us-ascii", "ASCII", "ANSI_X3.4-1968", "ISO646-US", "US"),
    "ISO-8859-1": ("ISO8859-1", "ISO_8859-1", "latin1", "L1", "IBM819", "CP819", "ISO-IR-100",
                   "CSISOLATIN1"),
    "ISO-8859-2": ("ISO_8859-2", "LATIN2", "L2"),
    "ISO-8859-3": ("ISO8859-3", "LATIN3", "L3"),
    "ISO-8859-4": ("ISO8859-4", "LATIN4", "L4"),
    "ISO-8859-5": ("ISO8859-5", "CYRILLIC"),
    "ISO-8859-6": ("ISO8859-6", "ARABIC"),
    "ISO-8859-7": ("ISO8859-7", "GREEK"),
    "ISO-8859-8": ("ISO8859-8", "HEBREW"),
    "ISO-8859-9": ("ISO8859-9", "LATIN5", "L5"),
    "ISO-8859-10": ("ISO8859-10", "LATIN6", "L6"),
    "ISO-8859-11": ("ISO8859-11",),
    "ISO-8859-13": ("ISO8859-13", "LATIN7", "L7"),
    "ISO-8859-14": ("ISO8859-14", "LATIN8", "L8"),
    "ISO-8859-15": ("ISO8859-15", "iso-8859-15"),
    "ISO-8859-16": ("ISO8859-16", "LATIN10", "L10"),
    "windows-1250": ("CP1250", "WINDOWS-1250"),
    "windows-1251": ("CP1251",),
    "windows-1252": ("CP1252", "cp1252"),
    "windows-1253": ("CP1253",),
    "windows-1254": ("CP1254",),
    "windows-1256": ("CP1256",),
    "windows-1257": ("CP1257",),
}  # fmt: skip


@pytest.mark.parametrize("encoding", list(ALLOWED_SINGLE_BYTE))
def test_allowed_single_byte_encodings_read_one_byte_as_one_character__SEC_091(
    encoding: str,
) -> None:
    """Each single-byte encoding on the allow-list, as `libxml2` decodes it (the decoding that
    matters, not Python's): every byte below 0x80 is that ASCII character, and no byte combines
    with the next into one character, so the scan, reading the member byte by byte, sees the
    markup `libxml2` sees (U16-Z1). Each alias is accepted by `libxml2` and by the allow-list."""
    from lxml import etree

    from retrellysrag.ingest.parsers import office

    def text(name: str, body: bytes) -> str | None:
        head = f'<?xml version="1.0" encoding="{name}"?><r>'.encode()
        try:
            return str(etree.fromstring(head + body + b"</r>").text or "")
        except etree.XMLSyntaxError:
            return None

    for byte in range(0x20, 0x80):
        if chr(byte) not in "<&":
            assert text(encoding, bytes([byte])) == chr(byte)
    defined = [b for b in range(0x80, 0x100) if text(encoding, bytes([b])) is not None]
    assert defined == [] if encoding == "US-ASCII" else len(defined) >= 80  # 7 bits, or 8
    for first in defined:
        pairs = b"".join(bytes([first, second]) + b"?" for second in [*defined, *b"a->"])
        assert len(text(encoding, pairs) or "") == 3 * (len(defined) + 3)
    for name in (encoding, *ALLOWED_SINGLE_BYTE[encoding]):
        assert text(name, b"x") == "x", name
        assert office._declared_encoding_allowed(name), name


@pytest.mark.parametrize("encoding", ["UTF-8", "utf8", "US-ASCII", "ISO-8859-1", "windows-1252"])
def test_an_allowed_declared_encoding_reads_and_a_doctype_in_it_is_refused__SEC_091(
    encoding: str,
) -> None:
    """A worksheet declared in an encoding on the allow-list parses, and the same worksheet with a
    DOCTYPE is refused (U16-Z1)."""
    text = ob.members_of(_xlsx_cells({"A1": "a"}))[SHEET].decode()
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)

    def with_sheet(head: str) -> bytes:
        member = (_declaration(encoding) + head + body).encode("ascii")
        return ob.edit_zip(_xlsx_cells({"A1": "a"}), lambda m: m.__setitem__(SHEET, member))

    assert _expect_texts("S", "| a |")(_parse("xlsx", with_sheet(""))) is None
    assert _cause(_fails("xlsx", with_sheet(DOCTYPE.format(root="worksheet")))) == "malformed_xml"


# Declared encodings refused on a member read byte by byte: every multi-byte one (a lead byte can
# take a markup character as its second byte, or a shift sequence changes what bytes mean), the
# single-byte ones whose decoders compose a letter with a following mark (windows-1255 and -1258,
# measured in `libxml2`), and UTF-16 or UTF-32 named on bytes that are not.
REFUSED_ENCODINGS = (
    "JOHAB", "CP1361", "UHC", "CP949", "Shift_JIS", "SJIS", "CP932", "EUC-JP", "EUC-KR",
    "EUC-CN", "EUC-TW", "GB2312", "GBK", "GB18030", "Big5", "Big5-HKSCS", "ISO-2022-JP",
    "ISO-2022-KR", "ISO-2022-CN", "HZ-GB-2312", "UTF-7", "windows-1255", "windows-1258", "CP1258",
    "UTF-16", "UTF-32", "ISO-10646-UCS-2", "ISO-8859-12", "TIS-620", "KOI8-R",
)  # fmt: skip


@pytest.mark.parametrize("encoding", REFUSED_ENCODINGS)
def test_a_declared_encoding_off_the_allow_list_is_refused__SEC_091(encoding: str) -> None:
    """A worksheet of ASCII bytes declaring an encoding off the allow-list fails `malformed_xml`
    before `libxml2` reads it, whatever that encoding would make of the bytes (U16-Z1)."""
    from retrellysrag.ingest.parsers import office

    member = _declaration(encoding).encode() + b'<worksheet xmlns="x"/>'
    data = ob.edit_zip(_xlsx_cells({"A1": "a"}), lambda m: m.__setitem__(SHEET, member))
    assert _cause(_fails("xlsx", data)) == "malformed_xml"
    assert not office._declared_encoding_allowed(encoding)


def test_prolog_scan_charges_the_characters_it_reads__ING_103() -> None:
    """The scan charges a step for every 64 characters it reads, chunk by chunk (U16-Z2, fault
    Fa): a comment of 1,000,000 characters before the root costs at least 15,625 steps."""
    import io as io_module

    from retrellysrag.ingest.parsers import office

    work = office._Work()
    office._check_prolog(io_module.BytesIO(b"<!--" + b"c" * 1_000_000 + b"--><r/>"), work)
    assert work.done >= 1_000_000 // 64
