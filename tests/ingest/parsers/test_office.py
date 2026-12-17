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
        # The library's version enters the fingerprint, so an upgrade marks documents stale.
        assert importlib.metadata.version(dist) in parser.version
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


def test_entities_in_office_parts_are_inert__SEC_091(tmp_path: Path) -> None:
    """An external entity naming a file and a nested (billion-laughs) entity in a part, and in the
    core properties, read no file and expand nothing: the file is a parse failure or its text is
    empty, and in no case holds the file's marker or an expansion."""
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
        try:
            result = _parse(format_id, data)
        except RagError as error:
            assert error.code == "ING_PARSE_FAILED", format_id
            continue
        seen = [_all_text(result), result.title or "", result.author or ""]
        assert not any("FILE-MARKER-XYZ" in t or "AAAA" in t for t in seen), format_id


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
    import openpyxl
    import pptx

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
    monkeypatch.setattr(openpyxl, "load_workbook", boom)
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
