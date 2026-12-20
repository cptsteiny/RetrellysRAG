"""The HTML parser and the shared safe `lxml` parsers (M1 P2 Task 19; spec 03 section 8.3 "HTML",
ING-095, ING-103, ING-104, ING-110, ING-112, ING-140; spec 01 DAT-003, DAT-121, section 7.2; spec
15 SEC-091).

Every fixture is HTML text written in the test. A test that asserts a text is absent first shows
that the fixture holds it (`_holds`), so an absence is never vacuous.
"""

from __future__ import annotations

import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parse_pool import InlineParseRunner, ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

FLAG = "hidden_text_dropped"


def _parse(data: bytes | str, **settings: object) -> ParseResult:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    options = ParseOptions(settings=settings)
    result = parser_for("html", options).parse(raw, options)
    # Whatever the parser returns crosses the parse boundary as JSON (ING-101).
    assert from_json(to_json(result)) == result
    return result


def _page(body: str, head: str = "") -> str:
    return f"<!DOCTYPE html><html><head><title>t</title>{head}</head><body>{body}</body></html>"


def _fails(data: bytes | str, **settings: object) -> RagError:
    with pytest.raises(RagError) as caught:
        _parse(data, **settings)
    assert caught.value.code == "ING_PARSE_FAILED"
    return caught.value


def _cause(error: RagError) -> object:
    assert error.detail is not None
    return error.detail["cause"]


def _shape(result: ParseResult) -> list[tuple[str, str, int | None, tuple[str, ...] | None]]:
    return [(b.kind, b.text, b.level, b.heading_path) for b in result.blocks]


def _all_text(result: ParseResult) -> str:
    return "\n".join(b.text for b in result.blocks)


def _flags(block: Block) -> list[str]:
    value = block.native.get("flags", [])
    assert isinstance(value, list)
    return value


def _holds(raw: str, marker: str) -> bool:
    return marker in raw


# --- ING-110: structure and dropped regions ------------------------------------------------------

STRUCTURE = """<!DOCTYPE html>
<html lang="en"><head><title>  Sample   Page </title></head>
<body>
<header><h1>SITE-HEADER</h1><p>HEADER-TEXT</p></header>
<nav><ul><li>NAV-ITEM</li></ul></nav>
<main>
<h1>Guide</h1>
<p>Intro with <b>bold</b>, <a href="u">a link</a> and
   wrapped    text &amp; an&nbsp;entity.</p>
<h2>Install</h2>
<p>Run it.<br>Second line.</p>
<ul><li>first<ul><li>nested</li></ul></li><li>second</li></ul>
<ol><li><p>one</p><p>one more</p></li></ol>
<pre class="x"><code class="language-python">def f():
    return 1
</code></pre>
<table><caption>Sizes</caption><thead><tr><th>Name</th><th>Qty</th></tr></thead>
<tbody><tr><td>apple</td><td>3</td></tr><tr><td colspan="2">wide</td></tr></tbody></table>
<h2>Usage</h2>
<div>Loose text in a div<p>para in div</p>tail text</div>
<figure><img src="a.png" alt="ALT-TEXT"><figcaption>A caption</figcaption></figure>
</main>
<aside>ASIDE-TEXT</aside>
<footer>FOOTER-TEXT</footer>
</body></html>
"""

TABLE_TEXT = "| Name | Qty |\n| apple | 3 |\n| wide | wide |"


def test_html_structure_and_dropped_regions__ING_110() -> None:
    for marker in ("SITE-HEADER", "HEADER-TEXT", "NAV-ITEM", "ASIDE-TEXT", "FOOTER-TEXT"):
        assert _holds(STRUCTURE, marker)  # the fixture holds each dropped region's text
    result = _parse(STRUCTURE)
    assert _shape(result) == [
        ("heading", "Guide", 1, ("Guide",)),
        ("paragraph", "Intro with bold, a link and wrapped text & an entity.", None, ("Guide",)),
        ("heading", "Install", 2, ("Guide", "Install")),
        ("paragraph", "Run it.\nSecond line.", None, ("Guide", "Install")),
        ("list_item", "first", None, ("Guide", "Install")),
        ("list_item", "nested", None, ("Guide", "Install")),
        ("list_item", "second", None, ("Guide", "Install")),
        ("list_item", "one", None, ("Guide", "Install")),
        ("paragraph", "one more", None, ("Guide", "Install")),
        ("code", "def f():\n    return 1", None, ("Guide", "Install")),
        ("table", TABLE_TEXT, None, ("Guide", "Install")),
        ("heading", "Usage", 2, ("Guide", "Usage")),
        ("paragraph", "Loose text in a div", None, ("Guide", "Usage")),
        ("paragraph", "para in div", None, ("Guide", "Usage")),
        ("paragraph", "tail text", None, ("Guide", "Usage")),
        ("caption", "A caption", None, ("Guide", "Usage")),
    ]
    text = _all_text(result)
    for marker in ("SITE-HEADER", "HEADER-TEXT", "NAV-ITEM", "ASIDE-TEXT", "FOOTER-TEXT"):
        assert marker not in text
    assert "ALT-TEXT" not in text  # pictures are not ingested (ING-334)
    assert result.capabilities == FORMATS["html"].capabilities
    assert all(b.source_kind == "native_structure" for b in result.blocks)
    assert all(b.page_start is None for b in result.blocks)  # DAT-121: no page
    code = result.blocks[9]
    assert code.code_language == "python"
    # Nothing was hidden, so nothing is counted or flagged.
    assert result.warnings == ()
    assert all("flags" not in b.native for b in result.blocks)


def test_html_result_assembles_with_offsets_and_lines__ING_110() -> None:
    result = _parse(STRUCTURE)
    done = assemble(result)
    for block in done.blocks:
        assert done.text[block.char_start : block.char_end] == block.text
        assert block.line_start is not None and block.line_end is not None
    # The assembler joins blocks by a blank line, list items and table rows by `\n`.
    assert "first\nnested\nsecond\none" in done.text
    assert done.text.startswith("Guide\n\nIntro with")


EXPECTED_PATHS = [
    "/html[1]/body[1]/main[1]/h1[1]",
    "/html[1]/body[1]/main[1]/p[1]",
    "/html[1]/body[1]/main[1]/h2[1]",
    "/html[1]/body[1]/main[1]/p[2]",
    "/html[1]/body[1]/main[1]/ul[1]/li[1]",
    "/html[1]/body[1]/main[1]/ul[1]/li[1]/ul[1]/li[1]",
    "/html[1]/body[1]/main[1]/ul[1]/li[2]",
    "/html[1]/body[1]/main[1]/ol[1]/li[1]/p[1]",
    "/html[1]/body[1]/main[1]/ol[1]/li[1]/p[2]",
    "/html[1]/body[1]/main[1]/pre[1]",
    "/html[1]/body[1]/main[1]/table[1]",
    "/html[1]/body[1]/main[1]/h2[2]",
    "/html[1]/body[1]/main[1]/div[1]",
    "/html[1]/body[1]/main[1]/div[1]/p[1]",
    "/html[1]/body[1]/main[1]/div[1]",
    "/html[1]/body[1]/main[1]/figure[1]/figcaption[1]",
]


def test_html_dom_path_addresses_the_element__ING_110() -> None:
    from lxml import etree

    result = _parse(STRUCTURE)
    paths = [b.native["dom_path"] for b in result.blocks]
    assert paths == EXPECTED_PATHS
    # The path is an XPath that finds, in the page as a parser reads it, the element that holds
    # the block's text: counting every sibling of the same name (the dropped ones too).
    tree = etree.fromstring(STRUCTURE.encode("utf-8"), etree.HTMLParser())
    for block in result.blocks:
        (found,) = tree.xpath(block.native["dom_path"])
        held = " ".join("".join(found.itertext()).split())
        first_word = block.text.replace("|", " ").split()[0]
        assert first_word in held, (block.native["dom_path"], block.text)


def test_html_dom_path_counts_dropped_siblings__ING_110() -> None:
    page = _page("<p>one</p><p hidden>two</p><nav></nav><p>three</p><div><p>four</p></div>")
    result = _parse(page)
    assert [(b.text, b.native["dom_path"]) for b in result.blocks] == [
        ("one", "/html[1]/body[1]/p[1]"),
        ("three", "/html[1]/body[1]/p[3]"),
        ("four", "/html[1]/body[1]/div[1]/p[1]"),
    ]


# --- ING-140, ING-112: tables --------------------------------------------------------------------


def test_html_table_grid_ids_and_spans__ING_140__ING_112() -> None:
    page = _page(
        "<p>before</p>"
        "<table><caption>Sizes</caption>"
        "<tr><th>Item</th><th colspan='2'>Amounts</th></tr>"
        "<tr><td rowspan='2'>apple</td><td>1</td><td>2</td></tr>"
        "<tr><td>3</td><td>4|5</td></tr></table>"
        "<table><tr><td></td></tr></table>"  # no text: no block, no number
        "<table><tr><td>solo</td></tr></table>"
        "<table><tr><td>outer<table><tr><td>INNER</td></tr></table></td></tr></table>"
    )
    result = _parse(page)
    tables = [b for b in result.blocks if b.kind == "table"]
    assert [t.table_id for t in tables] == ["t1", "t2", "t3"]  # reading order from 1 (ING-112)
    first = tables[0]
    assert first.text == (
        "| Item | Amounts | Amounts |\n| apple | 1 | 2 |\n| apple | 3 | 4\\|5 |"
    )  # merged cells repeat; `|` is escaped (ING-141)
    grid = first.table
    assert grid is not None
    assert (grid.rows, grid.columns, grid.header_rows, grid.caption) == (3, 3, 1, "Sizes")
    cells = {(c.row, c.column): c for c in grid.cells}
    assert [(c.row, c.column, c.text, c.row_span, c.col_span, c.is_header) for c in grid.cells] == [
        (0, 0, "Item", 1, 1, True),
        (0, 1, "Amounts", 1, 2, True),
        (1, 0, "apple", 2, 1, False),
        (1, 1, "1", 1, 1, False),
        (1, 2, "2", 1, 1, False),
        (2, 1, "3", 1, 1, False),  # the rowspan keeps column 0 of row 2
        (2, 2, "4|5", 1, 1, False),
    ]
    assert cells[(1, 0)].row_span == 2
    assert tables[1].text == "| solo |"
    assert "INNER" in tables[2].text  # a nested table is the text of its cell
    assert result.blocks[0].text == "before"
    # Header rows: the thead's rows, else the leading rows of header cells only.
    head = _parse(
        _page(
            "<table><thead><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></thead>"
            "<tbody><tr><td>e</td><td>f</td></tr></tbody></table>"
        )
    )
    assert head.blocks[0].table is not None and head.blocks[0].table.header_rows == 2
    plain = _parse(_page("<table><tr><td>a</td></tr><tr><td>b</td></tr></table>"))
    assert plain.blocks[0].table is not None and plain.blocks[0].table.header_rows == 0


def test_html_tables_off_reads_table_text_as_paragraphs__ING_131() -> None:
    page = _page(
        "<p>before</p>"
        "<table><caption>Sizes</caption>"
        "<tr><th>Item</th><th colspan='2'>Amounts</th></tr>"
        "<tr><td rowspan='2'>apple</td><td>1</td><td>2 <b hidden>CELL-HIDDEN</b></td></tr>"
        "<tr><td>3</td><td>4|5</td></tr></table>"
        "<table><tr><td></td></tr></table>"
        "<table><tr><td>solo</td></tr></table>"
        "<p>after</p>"
    )
    on = _parse(page)
    assert "has_tables" in on.capabilities and [b.kind for b in on.blocks].count("table") == 2
    for setting in (False,):
        off = _parse(page, **{"ingest.special.tables": setting})
        assert [(b.kind, b.text) for b in off.blocks] == [
            ("paragraph", "before"),
            ("paragraph", "Sizes"),
            ("paragraph", "Item\tAmounts"),
            ("paragraph", "apple\t1\t2"),
            ("paragraph", "3\t4|5"),
            ("paragraph", "solo"),
            ("paragraph", "after"),
        ]
        # No table id and no grid; the table's block-path is the table's; the capability is not
        # one the parse used.
        assert all(b.table_id is None and b.table is None for b in off.blocks)
        assert "has_tables" not in off.capabilities
        assert off.blocks[1].native["dom_path"] == "/html[1]/body[1]/table[1]"
        assert "hidden_dropped=1" in off.warnings
        assert [b.text for b in off.blocks if _flags(b) == [FLAG]] == ["Sizes"]
    # Any other value is not a toggle: tables stay on.
    for value in (True, "off", None):
        assert _parse(page, **{"ingest.special.tables": value}).capabilities == on.capabilities
    # A table of hidden text only vanishes whole, as with tables on: both neighbours are flagged.
    only = _parse(
        _page("<p>a</p><table><tr><td hidden>H</td></tr></table><p>b</p>"),
        **{"ingest.special.tables": False},
    )
    assert [(b.text, _flags(b)) for b in only.blocks] == [("a", [FLAG]), ("b", [FLAG])]


def test_html_wide_table_rows_use_column_names__ING_140() -> None:
    columns = 13
    head = "".join(f"<th>c{i}</th>" for i in range(columns))
    body = "".join(f"<td>v{i}</td>" for i in range(columns))
    result = _parse(_page(f"<table><tr>{head}</tr><tr>{body}</tr></table>"))
    lines = result.blocks[0].text.split("\n")
    assert lines[1].startswith("c0: v0; c1: v1;") and lines[1].endswith("c12: v12")
    # The corpus setting moves the limit.
    narrow = _parse(
        _page("<table><tr><td>a</td><td>b</td></tr></table>"), **{"ingest.tables.wide_columns": 1}
    )
    assert narrow.blocks[0].text == "1: a; 2: b"


# --- ING-095: hidden content ---------------------------------------------------------------------

HIDDEN_BODY = """
<p>A1 VISIBLE-ONE</p>
<script>SCRIPT-BETWEEN()</script>
<p>A2 VISIBLE-TWO</p>
<p>CLEAN-1</p>
<p>B1 with <span style="display:none">INLINE-HIDDEN</span> inside <b hidden>INLINE-ATTR</b> text</p>
<p>CLEAN-2</p>
<p>C0 BEFORE-STYLE</p>
<style>.c { color: red }  /* STYLE-TEXT */</style>
<p>C1 VISIBLE-AFTER-STYLE</p>
<p>CLEAN-3</p>
<p>D0 BEFORE-COMMENT</p>
<!-- COMMENT-BETWEEN -->
<p>D1 VISIBLE-AFTER-COMMENT</p>
<p>CLEAN-4</p>
<p>E0 BEFORE-DIV</p>
<div hidden><p>ATTR-HIDDEN</p><div><span>NESTED-HIDDEN</span></div></div>
<p>E1 VISIBLE-AFTER-DIV</p>
<p>CLEAN-5</p>
<p>F0 BEFORE-TWO</p>
<p style="color: red; Display : NONE !important">STYLE-P-HIDDEN</p>
<div style="VISIBILITY:Hidden">VIS-HIDDEN</div>
<p>F1 AFTER-TWO</p>
<p>CLEAN-6</p>
<div style="display:block">G1 BLOCK-VISIBLE</div>
<p style="visibility:visible">G2 VIS-VISIBLE</p>
<p style="color:red">G3 COLOR-VISIBLE</p>
<p class="hidden" title="display:none">G4 CLASS-VISIBLE display:none in text</p>
<p>H0 BEFORE-EMPTY</p>
<span style="display:none"></span><script src="x.js"></script>
<p>H1 AFTER-EMPTY</p>
"""
HIDDEN_MARKERS = [
    "SCRIPT-BETWEEN",
    "INLINE-HIDDEN",
    "INLINE-ATTR",
    "STYLE-TEXT",
    "COMMENT-BETWEEN",
    "ATTR-HIDDEN",
    "NESTED-HIDDEN",
    "STYLE-P-HIDDEN",
    "VIS-HIDDEN",
]
FLAGGED = ["A1", "A2", "B1", "C0", "C1", "D0", "D1", "E0", "E1", "F0", "F1"]


def _block_starting(result: ParseResult, prefix: str) -> Block:
    found = [b for b in result.blocks if b.text.startswith(prefix)]
    assert len(found) == 1, (prefix, [b.text for b in result.blocks])
    return found[0]


def test_html_hidden_content_dropped_and_counted__ING_095() -> None:
    page = _page(HIDDEN_BODY)
    for marker in HIDDEN_MARKERS:
        assert _holds(page, marker)
    result = _parse(page)
    text = _all_text(result)
    for marker in HIDDEN_MARKERS:
        assert marker not in text, marker
        assert marker not in assemble(result).text
    # Eight places held text: script, inline span, `hidden` b, style, comment, hidden div (its
    # hidden descendants count with it), hidden p, visibility div. An empty span and a script
    # with no text hold nothing and are not counted.
    assert "hidden_dropped=8" in result.warnings
    # Visible look-alikes stay.
    for kept in ("G1 BLOCK-VISIBLE", "G2 VIS-VISIBLE", "G3 COLOR-VISIBLE", "G4 CLASS-VISIBLE"):
        assert kept in text
    assert "display:none in text" in text
    # A chunk is affected where content was dropped: the block that lost a run, and for a region
    # that vanished whole the block before and the block after it.
    flagged = {b.text.split()[0] for b in result.blocks if _flags(b) == [FLAG]}
    assert flagged == set(FLAGGED)
    for block in result.blocks:
        assert _flags(block) in ([], [FLAG])
    assert _block_starting(result, "B1").text == "B1 with inside text"
    for clean in ("CLEAN-1", "CLEAN-2", "CLEAN-3", "CLEAN-4", "CLEAN-5", "CLEAN-6", "H0", "H1"):
        assert _flags(_block_starting(result, clean)) == [], clean


def test_html_hidden_content_at_the_edges_and_inside_structures__ING_095() -> None:
    first = _parse(_page("<script>X-SCRIPT</script><p>FIRST</p><p>MID</p><script>Y</script>"))
    assert [(b.text, _flags(b)) for b in first.blocks] == [("FIRST", [FLAG]), ("MID", [FLAG])]
    assert "hidden_dropped=2" in first.warnings
    inside = _parse(
        _page(
            "<ul><li>one <i hidden>LI-HIDDEN</i></li><li>two</li></ul>"
            "<table><tr><td>cell <b style='display:none'>CELL-HIDDEN</b></td></tr></table>"
            "<h2 hidden>HEAD-HIDDEN</h2><h2>Shown</h2><p>after</p>"
        )
    )
    assert [(b.kind, b.text, _flags(b)) for b in inside.blocks] == [
        ("list_item", "one", [FLAG]),
        ("list_item", "two", []),
        ("table", "| cell |", [FLAG]),
        ("heading", "Shown", [FLAG]),  # the hidden heading vanished before it
        ("paragraph", "after", []),
    ]
    assert inside.blocks[3].heading_path == ("Shown",)  # the hidden heading is not in the path
    assert "hidden_dropped=3" in inside.warnings or "hidden_dropped=4" in inside.warnings
    assert "hidden_dropped=3" in inside.warnings  # li, cell, heading


def test_html_line_breaks_and_stray_items_in_loose_text__ING_110() -> None:
    result = _parse(
        _page("<div>one<br>two<br><br>three</div><div><li>stray</li><p>after</p></div>")
    )
    assert [(b.kind, b.text) for b in result.blocks] == [
        ("paragraph", "one\ntwo\nthree"),
        ("list_item", "stray"),
        ("paragraph", "after"),
    ]


def test_html_style_attribute_is_read_by_its_last_declaration__ING_095() -> None:
    hides = [
        "display:none",
        "display: block; display: none",
        "visibility:hidden;color:red",
        "color:red;visibility:visible;visibility:hidden",
        "DISPLAY:NONE!important",
        "/* x */ display:none",
    ]
    shows = [
        "display:none;display:block",
        "visibility:hidden;visibility:visible",
        "/* display:none */ color:red",
        "display:inline-block",
        "color:none",
        "visibility:collapse",
        "display",
    ]
    body = "".join(f'<p style="{s}">HIDE-{i}</p>' for i, s in enumerate(hides))
    body += "".join(f'<p style="{s}">SHOW-{i}</p>' for i, s in enumerate(shows))
    result = _parse(_page(body))
    assert [b.text for b in result.blocks] == [f"SHOW-{i}" for i in range(len(shows))]
    assert f"hidden_dropped={len(hides)}" in result.warnings


def test_html_recursion_past_the_limit_is_too_deep__ING_103() -> None:
    """A page the reader cannot walk within the interpreter's recursion limit is
    `ING_PARSE_FAILED`, `too_deep`, never a bare `RecursionError`."""
    import inspect

    page = _page("<div>" * 200 + "<p>x</p>" + "</div>" * 200)
    assert _parse(page).blocks
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack(0)) + 150)
    try:
        error = _fails(page)
    finally:
        sys.setrecursionlimit(limit)
    assert _cause(error) == "too_deep"
    assert sys.getrecursionlimit() == limit


def test_html_head_content_is_neither_counted_nor_flagged__ING_095() -> None:
    page = (
        "<html><head><title>T</title><style>HEAD-STYLE{}</style><script>HEAD-SCRIPT()</script>"
        "<!-- head comment --></head><body><p>ONLY</p></body></html>"
    )
    result = _parse(page)
    assert [(b.text, _flags(b)) for b in result.blocks] == [("ONLY", [])]
    assert not any(w.startswith("hidden_dropped") for w in result.warnings)


def _kinds_texts_flags(result: ParseResult) -> list[tuple[str, str, list[str]]]:
    return [(b.kind, b.text, _flags(b)) for b in result.blocks]


def test_html_hidden_rows_items_comments_and_captions_are_counted__ING_095() -> None:
    """Hidden content inside a table or a list is dropped, counted and flagged like hidden
    content in the flow (U17-F5 a to d)."""
    rows = (
        "<p>A</p><table><tr><td>c</td></tr><tr hidden><td>ROW-HIDDEN</td></tr></table><p>B</p>",
        "<p>A</p><table><tbody><tr><td>c</td></tr><tr style='display:none'><td>ROW-HIDDEN</td>"
        "</tr></tbody></table><p>B</p>",
    )
    for body in rows:
        assert _holds(body, "ROW-HIDDEN")
        result = _parse(_page(body))
        assert _kinds_texts_flags(result) == [
            ("paragraph", "A", []),
            ("table", "| c |", [FLAG]),
            ("paragraph", "B", []),
        ], body
        assert "hidden_dropped=1" in result.warnings, body
    item = _parse(
        _page("<p>A</p><ul><li>one</li><li style='display:none'>LI-HIDDEN</li><li>two</li></ul>")
    )
    assert _kinds_texts_flags(item) == [
        ("paragraph", "A", []),
        ("list_item", "one", [FLAG]),  # the item before and the item after the hidden one
        ("list_item", "two", [FLAG]),
    ]
    assert "hidden_dropped=1" in item.warnings
    comment = _parse(_page("<p>A</p><ul><!-- LIST-COMMENT --><li>one</li></ul><p>B</p>"))
    assert _kinds_texts_flags(comment) == [
        ("paragraph", "A", [FLAG]),
        ("list_item", "one", [FLAG]),
        ("paragraph", "B", []),
    ]
    assert "hidden_dropped=1" in comment.warnings
    for part in (
        "<caption hidden>CAP-HIDDEN</caption>",
        "<thead hidden><tr><th>H</th></tr></thead>",
    ):
        result = _parse(_page(f"<p>A</p><table>{part}<tr><td>c</td></tr></table>"))
        assert _kinds_texts_flags(result) == [("paragraph", "A", []), ("table", "| c |", [FLAG])]
        assert result.blocks[1].table is not None and result.blocks[1].table.caption is None
        assert "hidden_dropped=1" in result.warnings, part


def test_html_hidden_content_inside_table_structure_is_counted__ING_095() -> None:
    """A comment or a hidden element standing directly in a table, a table section or a row is
    counted, and the table carries the flag (U17-F9)."""
    body = (
        "<p>A</p><table><!-- INJECT --><tbody><!-- SECTION --><tr><!-- gap --><td>c</td>"
        "<script>ROW-SCRIPT()</script></tr><style>.x{} /* SEC-STYLE */</style></tbody></table>"
        "<p>B</p>"
    )
    for marker in ("INJECT", "SECTION", "gap", "ROW-SCRIPT", "SEC-STYLE"):
        assert _holds(body, marker)
    result = _parse(_page(body))
    assert _kinds_texts_flags(result) == [
        ("paragraph", "A", []),
        ("table", "| c |", [FLAG]),
        ("paragraph", "B", []),
    ]
    assert "hidden_dropped=5" in result.warnings


def test_html_loose_text_in_lists_and_tables_is_kept__ING_110() -> None:
    """Text standing in a list outside its items is read in place; text and elements standing in
    a table outside its cells are read before the table, where a browser shows them (foster
    parenting) (U17-F10)."""
    listed = _parse(_page("<ul>LOOSE<li>i</li>TAIL <b>bold</b></ul>"))
    assert [(b.kind, b.text) for b in listed.blocks] == [
        ("paragraph", "LOOSE"),
        ("list_item", "i"),
        ("paragraph", "TAIL bold"),
    ]
    tabled = _parse(
        _page(
            "<table>TT<tbody>SEC<tr>ROW<td>c</td>MID<div>IN-ROW</div></tr></tbody>"
            "<div>DIVINTABLE</div>END</table><p>after</p>"
        )
    )
    shape = [(b.kind, b.text) for b in tabled.blocks]
    assert shape[-2:] == [("table", "| c |"), ("paragraph", "after")]
    fostered = [text for kind, text in shape[:-2]]
    assert all(kind == "paragraph" for kind, _ in shape[:-2])
    assert " ".join(fostered).split() == ["TT", "SEC", "ROW", "MID", "IN-ROW", "DIVINTABLE", "END"]
    assert not any(w.startswith("hidden_dropped") for w in tabled.warnings)


def test_html_hidden_body_is_dropped_and_counted__ING_095() -> None:
    """`hidden`, `display:none` or `visibility:hidden` on `<body>` or `<html>` hides the page:
    nothing is read and the hidden place is counted (owner, U17-F11)."""
    for page in (
        "<html><head><title>t</title></head><body hidden><p>BODYHIDDEN</p></body></html>",
        "<html><body style='display:none'><p>BODYHIDDEN</p></body></html>",
        "<html style='visibility:hidden'><body><p>BODYHIDDEN</p></body></html>",
        "<html hidden><head><title>t</title></head><body><p>BODYHIDDEN</p></body></html>",
    ):
        assert _holds(page, "BODYHIDDEN")
        result = _parse(page)
        assert result.blocks == (), page
        assert "hidden_dropped=1" in result.warnings, page
    empty = _parse("<html><body hidden></body></html>")
    assert empty.blocks == () and not any(w.startswith("hidden_dropped") for w in empty.warnings)


EXTRA_HIDING = """
<p>K0 BEFORE</p>
<div aria-hidden="true"><p>ARIA-HIDDEN</p></div>
<p aria-hidden=" TRUE ">ARIA-UPPER</p>
<p style="font-size:0">ZERO-SIZE</p>
<p style="font-size: 0px">ZERO-PX</p>
<p style="font-size:.0em !important">ZERO-EM</p>
<p style="opacity:0">OPA-ZERO</p>
<p style="opacity: 0.0">OPA-DOT</p>
<p style="opacity:0%">OPA-PCT</p>
<p style="position:absolute;left:-9999px">OFF-LEFT</p>
<p style="position: fixed; top: -5000px">OFF-TOP</p>
<template><p>TEMPLATE-TEXT</p></template>
<p>K1 AFTER</p>
<p aria-hidden="false">KEEP-ARIA-FALSE</p>
<p style="font-size:0.5em">KEEP-HALF</p>
<p style="font-size:10px">KEEP-TEN</p>
<p style="opacity:0.5">KEEP-OPA</p>
<p style="position:absolute;left:-10px">KEEP-NEAR</p>
<p style="position:relative;right:-2000px">KEEP-REL-RIGHT</p>
<p style="left:-9999px">KEEP-STATIC</p>
<p style="position:absolute;left:-9999px;position:static">KEEP-LAST-STATIC</p>
<style>.h { display: none }</style>
<p class="h">KEEP-CLASS-RULE</p>
<noscript><p>KEEP-NOSCRIPT</p></noscript>
"""
EXTRA_HIDDEN = [
    "ARIA-HIDDEN", "ARIA-UPPER", "ZERO-SIZE", "ZERO-PX", "ZERO-EM", "OPA-ZERO", "OPA-DOT",
    "OPA-PCT", "OFF-LEFT", "OFF-TOP", "TEMPLATE-TEXT",
]  # fmt: skip


def test_html_extra_hiding_routes_dropped_and_counted__ING_095() -> None:
    """Owner, U17-F12 option A: an `aria-hidden="true"` subtree, an inline `font-size` or
    `opacity` of zero and off-screen positioning (`absolute` or `fixed` with `left` or `top` at
    -`OFFSCREEN_PX` or past; a `relative` box is read, U17-R5) are hidden content, and so is a
    `<template>`. A CSS class rule and `<noscript>` are read (ING-333 names them)."""
    from retrellysrag.ingest.parsers import html

    for marker in EXTRA_HIDDEN:
        assert _holds(EXTRA_HIDING, marker)
    result = _parse(_page(EXTRA_HIDING))
    text = _all_text(result)
    for marker in EXTRA_HIDDEN:
        assert marker not in text, marker
    # Each hidden place counts once; the `<style>` element counts too.
    assert f"hidden_dropped={len(EXTRA_HIDDEN) + 1}" in result.warnings
    assert [b.text for b in result.blocks] == [
        "K0 BEFORE",
        "K1 AFTER",
        "KEEP-ARIA-FALSE",
        "KEEP-HALF",
        "KEEP-TEN",
        "KEEP-OPA",
        "KEEP-NEAR",
        "KEEP-REL-RIGHT",
        "KEEP-STATIC",
        "KEEP-LAST-STATIC",
        "KEEP-CLASS-RULE",
        "KEEP-NOSCRIPT",
    ]
    assert _flags(result.blocks[0]) == [FLAG] and _flags(result.blocks[1]) == [FLAG]
    assert html.OFFSCREEN_PX == 1000  # [CAL]


# The off-screen rule (U17-R5): `absolute` or `fixed` with `left` or `top` at or below
# -OFFSCREEN_PX CSS pixels, or a `text-indent` at or below it; each style and whether it hides.
OFFSCREEN_CASES = [
    ("position:absolute;left:-1000px", True),  # exactly the limit (U17-R6 R-a)
    ("position:absolute;left:-999px", False),
    ("position:absolute;top:-2000px", True),
    ("position:fixed;left:-1000px", True),
    ("position:fixed;top:-5000px", True),
    ("position:absolute;left:-70em", True),  # 1,120 px (R-b)
    ("position:absolute;left:-60em", False),  # 960 px
    ("position:absolute;top:-63rem", True),  # 1,008 px
    ("position:absolute;left:-800pt", True),  # 1,067 px (R-d)
    ("position:absolute;left:-700pt", False),  # 933 px
    ("position:absolute;left:-1000", True),  # a bare number as pixels
    ("text-indent:-1000px", True),
    ("text-indent: -9999px; position: static", True),
    ("text-indent:-70em", True),
    ("text-indent:-999px", False),
    ("text-indent:-50%", False),
    ("position:absolute;bottom:-1200px", False),  # moved down, into the page
    ("position:absolute;right:-5000px", False),
    ("position:fixed;bottom:-5000px", False),  # R-c: a negative bottom is read
    ("position:fixed;right:-5000px", False),
    ("position:relative;top:-1000px", False),  # moved from where it stands
    ("position:relative;left:-5000px", False),
    ("position:relative;bottom:-1000px", False),
    ("left:-5000px;top:-5000px", False),  # no position
    ("position:absolute;left:5000px", False),
    ("position:absolute;left:-50%", False),
    # U17-S5: exponent forms and the absolute units at CSS's 96 px to the inch
    ("position:absolute;left:-1e4px", True),
    ("position:absolute;left:-1E3PX", True),  # exactly the limit, upper case
    ("position:absolute;top:-1e+4px", True),
    ("position:absolute;left:-9.99e2px", False),
    ("position:absolute;left:-1e4", True),  # a bare number with an exponent, as pixels
    ("position:absolute;left:-1e4em", True),
    ("position:absolute;left:-30cm", True),  # 1,134 px
    ("position:absolute;left:-26cm", False),  # 983 px
    ("position:absolute;left:-265mm", True),  # 1,002 px
    ("position:absolute;left:-264mm", False),  # 998 px
    ("position:absolute;left:-11in", True),  # 1,056 px
    ("position:absolute;left:-10in", False),  # 960 px
    ("position:absolute;left:-63pc", True),  # 1,008 px
    ("position:absolute;left:-62pc", False),  # 992 px
    ("position:absolute;left:-1059q", True),  # 1,000.6 px
    ("position:absolute;left:-1058q", False),  # 999.7 px
    ("position:absolute;left:-750pt", True),  # exactly 1,000 px
    ("text-indent:-30cm", True),
    ("text-indent:-1e4px", True),
    ("position:absolute;left:-1e4vw", False),  # a viewport unit is not converted
]


def test_html_offscreen_is_left_or_top_of_an_absolute_or_fixed_box__ING_095() -> None:
    """Coordinator decision on U17-R5 (narrowing owner option A, U17-F12): off-screen means
    `position` `absolute` or `fixed` with `left` or `top` at or below -`OFFSCREEN_PX` CSS pixels
    (`px`; the absolute units `cm`, `mm`, `q`, `in`, `pt` and `pc` at 96 px to the inch; `em`
    and `rem` at 16; a bare number as pixels; any of them with an exponent, U17-S5), or a
    `text-indent` at or below it. A negative `bottom` or `right`, any offset on a `relative`
    box, an offset without a position, a positive offset, a percentage and a viewport unit are
    read: that text can be on the page."""
    body = "".join(
        f'<p style="{style}">M{n}</p><p>SEP{n}</p>' for n, (style, _) in enumerate(OFFSCREEN_CASES)
    )
    result = _parse(_page(body))
    texts = [b.text for b in result.blocks]
    hidden = [f"M{n}" for n, (_, hides) in enumerate(OFFSCREEN_CASES) if hides]
    kept = [f"M{n}" for n, (_, hides) in enumerate(OFFSCREEN_CASES) if not hides]
    assert [t for t in texts if t.startswith("M")] == kept
    for marker in hidden:
        assert marker not in texts, (marker, OFFSCREEN_CASES[int(marker[1:])][0])
    assert f"hidden_dropped={len(hidden)}" in result.warnings


def test_html_unterminated_css_comment_is_linear__ING_103__ING_095() -> None:
    """U17-R2: comments leave an inline style by a linear scan. A 210 KB `style` of `/* ` with
    no `*/` (the backtracking expression took about 25 s) is read at once and its paragraph kept;
    an unterminated comment runs to the end of the value, as CSS reads it."""
    import time

    style = "/* " * 70_000
    start = time.perf_counter()
    result = _parse(_page(f'<p style="{style}">KEPT</p>'))
    assert time.perf_counter() - start < 2.0
    assert [b.text for b in result.blocks] == ["KEPT"]
    hides = {
        "display:/* a comment */none": True,
        "display:none /* open to the end": True,
        "display:none; /* open: display:block": True,  # the rest is comment
        "/* display:none */ color:red": False,
        "color:red; /* display:none */": False,
        "display:none; /* a */ display:block": False,
        "display:none; /* a */ display:block; /* b": False,
        "display:none; /*/ display:block": True,  # U17-S2 S-o: `/*/` opens, never closes
    }
    body = "".join(f'<p style="{s}">S{n}</p>' for n, s in enumerate(hides))
    texts = [b.text for b in _parse(_page(body)).blocks]
    assert texts == [f"S{n}" for n, s in enumerate(hides) if not hides[s]]


def test_html_title_is_read_from_head_only__DAT_003() -> None:
    """`title` is the head's `<title>`: an `<svg><title>` in the body is not the page's title
    (U17-F5 f)."""
    page = "<html><head></head><body><svg><title>SVG-TITLE</title></svg><p>x</p></body></html>"
    assert _holds(page, "SVG-TITLE")
    assert _parse(page).title is None
    with_og = page.replace("<head>", '<head><meta property="og:title" content="OG">')
    assert _parse(with_og).title == "OG"


# --- SEC-091: entities and the network -----------------------------------------------------------


def test_html_billion_laughs_and_external_entity_inert__SEC_091(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("FILE-MARKER-XYZ", encoding="utf-8")
    levels = "".join(
        f'<!ENTITY l{i} "{f"&l{i - 1};" * 10}">' if i else '<!ENTITY l0 "AAAAAAAAAA">'
        for i in range(10)
    )
    page = (
        f'<!DOCTYPE html [<!ENTITY xxe SYSTEM "{secret.as_uri()}">{levels}]>'
        "<html><body><p>start &xxe; middle &l9; end</p></body></html>"
    )
    assert _holds(page, "SYSTEM") and "&l9;" in page
    try:
        result = _parse(page)
    except RagError as error:
        assert error.code == "ING_PARSE_FAILED"
        return
    text = _all_text(result)
    assert "FILE-MARKER-XYZ" not in text
    assert "AAAAAAAAAA" not in text  # the first level's own value never appears expanded
    assert len(text) < len(page)  # no expansion beyond the input


def test_html_parse_opens_no_connection__SEC_091(no_network: list[object]) -> None:
    page = (
        '<!DOCTYPE html SYSTEM "http://127.0.0.1:9/x.dtd"><html><head>'
        '<base href="http://127.0.0.1:9/"><link rel="stylesheet" href="http://127.0.0.1:9/a.css">'
        '<script src="http://127.0.0.1:9/a.js"></script>'
        '<meta http-equiv="refresh" content="0;url=http://127.0.0.1:9/next"></head><body>'
        '<p>TEXT <img src="http://127.0.0.1:9/a.png" alt="x"> <a href="http://127.0.0.1:9/">l</a>'
        '</p><iframe src="http://127.0.0.1:9/f"></iframe>'
        '<object data="http://127.0.0.1:9/o"></object>'
        '<video src="http://127.0.0.1:9/v"></video></body></html>'
    )
    result = _parse(page)
    assert [b.text for b in result.blocks] == ["TEXT l"]
    assert no_network == []


def test_safe_parsers_use_the_sec_091_options__SEC_091(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every `lxml` parser the three parsers build has the options of SEC-091: no entity
    resolution, no network, no DTD, no huge tree."""
    from lxml import etree

    from tests.support.epub_builder import Item, epub_bytes, xhtml

    built: list[tuple[str, dict[str, object]]] = []

    class XmlSpy(etree.XMLParser):  # type: ignore[misc]
        def __init__(self, **kwargs: object) -> None:
            built.append(("xml", kwargs))
            super().__init__(**kwargs)

    class HtmlSpy(etree.HTMLParser):  # type: ignore[misc]
        def __init__(self, **kwargs: object) -> None:
            built.append(("html", kwargs))
            super().__init__(**kwargs)

    monkeypatch.setattr(etree, "XMLParser", XmlSpy)
    monkeypatch.setattr(etree, "HTMLParser", HtmlSpy)
    _parse(_page("<p>x</p>"))
    for format_id, data in [
        ("xml", b"<r><a>x</a></r>"),
        ("epub", epub_bytes([Item("c", "c.xhtml", xhtml("<p>x</p>"))])),
    ]:
        options = ParseOptions()
        parser_for(format_id, options).parse(data, options)
    kinds = {kind for kind, _ in built}
    assert kinds == {"xml", "html"}
    for kind, kwargs in built:
        assert kwargs["no_network"] is True, kind
        assert kwargs["huge_tree"] is False, kind
        if kind == "xml":
            assert kwargs["resolve_entities"] is False
            assert kwargs["load_dtd"] is False
    assert sum(1 for kind, _ in built if kind == "xml") >= 3  # xml, container, package, item


# --- DAT-003: metadata ---------------------------------------------------------------------------

META_HEAD = """
<title>  Sample   Page </title>
<meta name="author" content="A. Writer">
<meta name="keywords" content="alpha, beta">
<meta name="description" content="A short description">
<meta property="og:title" content="OG Title">
<meta property="article:published_time" content="2024-03-05T10:00:00Z">
<meta name="date" content="2024-03-06">
<script type="application/ld+json">
{"@context": "https://schema.org", "@graph": [
  {"@type": "Article", "datePublished": "2024-03-04", "dateModified": "2024-03-07"},
  {"@type": "Person", "name": "JSON Author", "datePublished": 5}]}
</script>
"""


def test_meta_and_json_ld_dates_supplied__DAT_003() -> None:
    page = f"<!DOCTYPE html><html><head>{META_HEAD}</head><body><p>Body</p></body></html>"
    result = _parse(page)
    assert result.title == "Sample Page"
    assert result.author == "A. Writer"
    assert result.date_candidates == (
        RawDate("embedded_created", "2024-03-05T10:00:00Z", "meta:article:published_time"),
        RawDate("embedded_created", "2024-03-06", "meta:date"),
        RawDate("embedded_created", "2024-03-04", "json-ld:datePublished"),
        RawDate("embedded_modified", "2024-03-07", "json-ld:dateModified"),
    )
    assert dict(result.properties) == {
        "keywords": "alpha, beta",
        "description": "A short description",
    }
    assert [b.text for b in result.blocks] == ["Body"]
    # Every value the fixture supplies is not null; one it lacks is null (never guessed).
    bare = _parse(_page("<p>x</p>"))
    assert (bare.author, bare.date_candidates, dict(bare.properties)) == (None, (), {})


def test_title_falls_back_to_og_title_and_json_ld_may_be_unreadable__DAT_003() -> None:
    page = (
        "<html><head><title>   </title>"
        '<meta property="og:title" content="  OG   Title ">'
        '<script type="application/ld+json">{"datePublished": </script>'
        '<script type="application/ld+json">{"dateModified": "2024-01-02"}</script>'
        "</head><body><p>x</p></body></html>"
    )
    result = _parse(page)
    assert result.title == "OG Title"
    assert result.date_candidates == (
        RawDate("embedded_modified", "2024-01-02", "json-ld:dateModified"),
    )
    assert "json_ld_unreadable=1" in result.warnings
    none = _parse("<html><head><title></title></head><body><p>x</p></body></html>")
    assert none.title is None


# --- ING-103: hostile and damaged inputs ---------------------------------------------------------


def test_html_deep_nesting_is_bounded_and_deep_pages_still_read__ING_103() -> None:
    deep = _parse(_page("<div>" * 240 + "<p>DEEP</p>" + "</div>" * 240))
    assert [b.text for b in deep.blocks] == ["DEEP"]
    error = _fails(_page("<div>" * 300 + "<p>TOO-DEEP</p>" + "</div>" * 300))
    assert _cause(error) == "resource_limit"  # never a silently cut document


def test_html_text_node_over_the_library_limit_fails_not_truncates__ING_103() -> None:
    page = _page("<p>keep</p><p>" + "x" * (11 * 1024 * 1024) + "</p><p>after</p>")
    assert _cause(_fails(page)) == "resource_limit"


def _tag_with_attributes(count: int, *, glue: str = " ") -> str:
    return "<div " + glue.join(f'a{i}="1"' for i in range(count)) + ">ATTR-TEXT</div>"


def test_html_attribute_bomb_is_refused_before_the_parser__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """libxml2's HTML parser takes time quadratic in a tag's attributes (100,000 take 14 s), so a
    tag over `MAX_ATTRIBUTES` is refused before `lxml` sees the page. The proof is a count of
    parser calls, not a clock."""
    from lxml import etree

    from retrellysrag.ingest.parsers import safe_lxml

    limit = safe_lxml.MAX_ATTRIBUTES
    assert limit == 1000  # [CAL]: far above any page, and a tag that size parses in a millisecond
    assert _parse(_page(_tag_with_attributes(limit))).blocks  # at the limit: read
    called: list[int] = []
    real = etree.fromstring

    def spy(*args: object, **kwargs: object) -> object:
        called.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(etree, "fromstring", spy)
    forms = {
        "spaced": _tag_with_attributes(limit + 1),
        "no whitespace between quoted values": _tag_with_attributes(limit + 1, glue=""),
        "valueless": "<div " + " ".join(f"v{i}" for i in range(limit + 1)) + ">ATTR-TEXT</div>",
        "after a quoted >": '<div title=">" '
        + " ".join(f"b{i}=1" for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
        "single quotes and newlines": "<div\n"
        + "\n".join(f"c{i}='x y'" for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
        # libxml2 2.14 reads each of these as a separate attribute, as HTML5 does (U17-F8).
        "separated by /": "<div "
        + "/".join(f"s{i}" for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
        "/ and space mixed": "<div "
        + "".join(f"m{i}/ " if i % 2 else f"m{i} /" for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
        "a < inside each name": "<div "
        + " ".join(f"l{i}<" for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
        "a quote inside each name": "<div "
        + " ".join(f'q"{i}' for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
        "names that start with =": "<div "
        + " ".join(f"==e{i}" for i in range(limit + 1))
        + ">ATTR-TEXT</div>",
    }
    for name, tag in forms.items():
        called.clear()
        error = _fails(_page(tag))
        assert _cause(error) == "too_many_attributes", name
        assert called == [], name
    # Many tags with few attributes each are fine, and a tag of one huge value is not an
    # attribute bomb.
    assert _parse(_page("<p a=1 b=2>x</p>" * 3000)).blocks
    assert _parse(_page(f'<p title="{"y " * 200_000}">x</p>')).blocks
    # A quote left open runs to the end of the page as one value (libxml2 keeps nothing after
    # it): its words are not attributes.
    open_quote = _page('<p>kept</p><p title="' + " ".join(f"w{i}" for i in range(5000)))
    assert [b.text for b in _parse(open_quote).blocks] == ["kept"]


def test_html_long_start_tag_is_refused_as_a_backstop__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whatever separates a tag's attributes, a start tag with more than `MAX_START_TAG_CHARS`
    characters outside its quoted values is refused before `lxml` sees the page (U17-F8): no
    unforeseen separator lets more than that reach the parser's quadratic attribute check."""
    from lxml import etree

    from retrellysrag.ingest.parsers import safe_lxml

    limit = 16_384
    called: list[int] = []
    real = etree.fromstring

    def spy(*args: object, **kwargs: object) -> object:
        called.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(etree, "fromstring", spy)
    # One name of `limit` characters: few attributes, so only the size backstop sees it.
    over = "<p " + "n" * limit + ">TAG-TEXT</p>"
    assert _cause(_fails(_page(over))) == "too_many_attributes"
    assert called == []
    at = "<p " + "n" * (limit - 2) + ">TAG-TEXT</p>"  # `p `, the name: `limit` characters
    assert [b.text for b in _parse(_page(at)).blocks] == ["TAG-TEXT"]
    # Quoted values do not count, however long.
    quoted = '<p data-x="' + "v" * (4 * limit) + "\" title='" + "w" * (4 * limit) + "'>TAG-TEXT</p>"
    assert [b.text for b in _parse(_page(quoted)).blocks] == ["TAG-TEXT"]
    assert safe_lxml.MAX_START_TAG_CHARS == limit  # [CAL]


RAW_TEXT_ELEMENTS = ("script", "style", "xmp", "iframe", "noembed", "noframes", "textarea", "title")


def _spy_parser(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Counts the calls of `lxml`'s parse entry point."""
    from lxml import etree

    called: list[int] = []
    real = etree.fromstring

    def spy(*args: object, **kwargs: object) -> object:
        called.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(etree, "fromstring", spy)
    return called


def _libxml2_reads_a_bomb(page: str) -> bool:
    """True when libxml2 itself builds an element with more than `MAX_ATTRIBUTES` attributes
    from `page`: the bomb is a real start tag, not text."""
    from lxml import etree

    from retrellysrag.ingest.parsers import safe_lxml

    root = etree.fromstring(page.encode("utf-8"), safe_lxml.html_parser())  # type: ignore[arg-type]
    return root is not None and any(
        len(e.attrib) > safe_lxml.MAX_ATTRIBUTES for e in root.iter() if isinstance(e.tag, str)
    )


def _bomb() -> str:
    from retrellysrag.ingest.parsers import safe_lxml

    words = " ".join(f"w{i}" for i in range(safe_lxml.MAX_ATTRIBUTES + 1))
    return f"<div {words}>BOMB</div>"


def test_html_prescan_skips_raw_text_bodies__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """U17-R3: libxml2 reads the body of `script`, `style`, `xmp`, `iframe`, `noembed`,
    `noframes`, `textarea` and `title` as text, so a `<` and a letter there is no start tag and a
    valid page is read; a bomb after the body, or after such a tag closed by `/>` (libxml2 then
    reads no body), is still refused before `lxml` sees the page."""
    array = ", ".join(str(i) for i in range(2000))
    probe = (
        "<p>Visible text</p><script>for(var i=0;i<n;i++){} var d=["
        + array
        + "];</script><p>after</p>"
    )
    assert [b.text for b in _parse(probe).blocks] == ["Visible text", "after"]
    rules = " ".join(f".c{i} {{ color: red }}" for i in range(1500))
    assert [
        b.text for b in _parse(_page(f"<style>/* a<b */ {rules}</style><p>styled</p>")).blocks
    ] == ["styled"]
    bomb = _bomb()
    for name in RAW_TEXT_ELEMENTS:
        for close in (f"</{name}>", f"</{name.upper()} >", f"</{name}/>", f"</{name}\tx='>'>"):
            page = _page(f"<p>before</p><{name}>x{bomb}{close}<p>after</p>")
            assert not _libxml2_reads_a_bomb(page), (name, close)
            texts = [b.text for b in _parse(page).blocks]
            assert texts[0] == "before" and texts[-1] == "after", (name, close)
    called = _spy_parser(monkeypatch)
    refused = [f"<{name}>i<n</{name}>{bomb}" for name in RAW_TEXT_ELEMENTS]
    refused += [f"<{name}/>{bomb}</{name}>" for name in (*RAW_TEXT_ELEMENTS, "plaintext")]
    refused += [f"<{name} a='1'/>{bomb}</{name}>" for name in RAW_TEXT_ELEMENTS]
    refused += [f"<SCRIPT>x</Script\n>{bomb}", f"<style>a</style a='<b'>{bomb}"]
    monkeypatch.undo()
    for page in refused:
        assert _libxml2_reads_a_bomb(_page(page)), page
    called = _spy_parser(monkeypatch)
    for page in refused:
        assert _cause(_fails(_page(page))) == "too_many_attributes", page
    assert called == []


# Pages where the pre-scan must follow libxml2's tokenizer (HTML5, libxml2 2.14) to see the bomb
# as the start tag libxml2 reads: before FB-U17b a quote in a comment, a raw-text body, a doctype,
# a bogus comment or a tag name with a character Python counts as white space (libxml2 does not)
# opened a "quoted value" that hid the bomb from the count.
TOKENIZER_REFUSED = {
    "a quote in a comment": '<!-- <a b=" -->{bomb}"',
    "a quote in a script": '<script>x<a b="</script>{bomb}"',
    "a quote in a doctype": '<!DOCTYPE html <a b=">{bomb}"',
    "a quote in an instruction": '<?x <a b=">{bomb}"',
    "a quote in a CDATA section": '<![CDATA[ <a b=" ]]>{bomb}"',
    "a quote in a bogus end tag": '</1 <a b=">{bomb}"',
    "an end tag whose value holds a comment opener": '<p>t</p a="<!--">{bomb}-->',
    "a comment ended by --!>": "<!-- x --!>{bomb}-->",
    "a quote in a comment holding >": '<!-- a > b <a c=" -->{bomb}"',
    "a comment ended at once": "<!-->{bomb}-->",
    "a comment ended at once by a dash": "<!--->{bomb}-->",
    "a vertical tab in a tag name": '<p\x0ba="x>{bomb}"',
    "a no-break space in a tag name": '<p\xa0a="x>{bomb}"',
    "a script that leaves its double escape": '<script><!--<script></script><a b="</script>{bomb}"',
    "a script whose escape ends": "<script><!-- x -->y</script>{bomb}",
    "a script with an unknown inner tag": "<script><!--<scripts>x</script>{bomb}",
    # U17-S2: `/` ends a raw-text element's end-tag name (faults S-f and S-h let these through)
    "a script closed by </script/>": "<script>x</script/>{bomb}",
    "a style closed by </style/>": "<style>x</style/>{bomb}",
}
# Pages where libxml2 reads the bomb as text, and so does the pre-scan.
TOKENIZER_READ = {
    "in a comment": "<p>kept</p><!-- {bomb} -->",
    "in a comment with a dash run": "<p>kept</p><!-- a - b -- c ---{bomb}--->",
    "in a script": "<p>kept</p><script>{bomb}</script>",
    "in a double-escaped script": "<p>kept</p><script><!--<script>{bomb}</script>--></script>",
    "after a double-escaped end": "<p>kept</p><script><!--<script></script>{bomb}</script>",
    "after one dash and >": "<p>kept</p><script><!-- -><script></script>{bomb}</script>",
    "in a quoted value": '<p title="{bomb}">kept</p>',
    "in an end tag's value": '<p>kept</p a="{bomb}">',
    "in an unclosed script": "<p>kept</p><script>x</scriptx>{bomb}",
    # U17-S2: the bomb stands in one attribute's value; each form once refused under a fault
    "after an escape that ends at once": (
        '<p>kept</p><script><!---><script></script><a b="</script>{bomb}">'
    ),  # S-e: the dashes of `<!--` count towards `-->`
    "after a double escape ended by -->": (
        '<p>kept</p><script><!--<script>--></script><a b="</script>{bomb}">'
    ),  # S-m: `-->` ends a double escape too
    "in a plaintext body": "<p>kept</p><plaintext>{bomb}",  # S-g: text to the end
    "after a form feed in a tag": '<p>kept</p><p\x0ca="x>{bomb}">',  # S-s: HTML5 white space
}


def test_html_prescan_follows_the_tokenizer_states__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pre-scan reads comments (`-->`, `--!>`, `<!-->`), doctypes and bogus comments (to the
    first `>`), end tags with their attributes, raw-text bodies, the script escape states and
    HTML5's white space (tab, line feed, form feed, carriage return, space) as libxml2 2.14 does:
    a bomb libxml2 reads as a start tag is refused before `lxml` sees it, one it reads as text is
    read."""
    bomb = _bomb()
    for name, form in TOKENIZER_REFUSED.items():
        assert _libxml2_reads_a_bomb(_page(form.format(bomb=bomb))), name
    for name, form in TOKENIZER_READ.items():
        assert not _libxml2_reads_a_bomb(_page(form.format(bomb=bomb))), name
    for name, form in TOKENIZER_READ.items():
        assert "kept" in _all_text(_parse(_page(form.format(bomb=bomb)))), name
    called = _spy_parser(monkeypatch)
    for name, form in TOKENIZER_REFUSED.items():
        assert _cause(_fails(_page(form.format(bomb=bomb)))) == "too_many_attributes", name
    assert called == []


# Pieces the differential check below joins at random around a bomb.
TOKEN_PIECES = (
    "<script>", "</script>", "<style>", "</style>", "<title>", "</title>", "<textarea>",
    "</textarea>", "<script/>", "<!--", "-->", "--!>", "<!-->", "<!", ">", "<?", "</", "</p ",
    '"', "'", "<a b=", "<p\x0b", "<p ", "-", "--", "<", "/", "x", " ", "\n", "=", "<!DOCTYPE ",
    "<![CDATA[", "]]>", "</scriptx>", "<xmp>", "</xmp>", "<iframe>", "</iframe>",
)  # fmt: skip


def test_html_prescan_agrees_with_libxml2_on_random_pages__ING_103() -> None:
    """A seeded differential check: on 400 random pages built from comment, script, quote and
    tag pieces around one bomb, the pre-scan refuses exactly the pages in which libxml2 builds an
    element with more than `MAX_ATTRIBUTES` attributes."""
    import random

    from retrellysrag.ingest.parsers import safe_lxml

    rng = random.Random(20261218)
    bomb = _bomb()
    disagreements = []
    for _ in range(400):
        before = "".join(rng.choice(TOKEN_PIECES) for _ in range(rng.randint(0, 8)))
        after = "".join(rng.choice(TOKEN_PIECES) for _ in range(rng.randint(0, 4)))
        page = f"<body><p>t</p>{before}{bomb}{after}</body>"
        try:
            safe_lxml.parse_html(page)
            refused = False
        except RagError as error:
            refused = _cause(error) == "too_many_attributes"
        if refused != _libxml2_reads_a_bomb(page):
            disagreements.append(page[:200])
    assert disagreements == []


def test_html_table_over_the_position_limit_fails__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from retrellysrag.ingest.parsers import html

    built: list[int] = []

    class Counting(html.TableCell):  # type: ignore[misc]
        def __init__(self, *args: object, **kwargs: object) -> None:
            built.append(1)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(html, "TableCell", Counting)
    cells = 3000
    wide = "<table><tr>" + '<td colspan="1000">x</td>' * cells + "</tr></table>"
    assert _cause(_fails(_page(wide))) == "table_too_large"
    # The spans are counted as they are met: the table is refused at the cell that passes the
    # limit (1,049 cells of 1,000 positions), not after every cell was read and placed.
    assert 0 < len(built) < 1100
    monkeypatch.undo()
    tall = (
        '<table><tr><td rowspan="65534" colspan="1000">x</td></tr>'
        + "<tr><td>y</td></tr>" * 2000
        + "</table>"
    )
    assert _cause(_fails(_page(tall))) == "table_too_large"
    # Few cells but a big matrix: one wide cell, then many one-cell rows.
    sparse = '<table><tr><td colspan="1000">x</td></tr>' + "<tr><td>y</td></tr>" * 1100 + "</table>"
    assert _cause(_fails(_page(sparse))) == "table_too_large"
    small = '<table><tr><td rowspan="65534" colspan="3">x</td></tr><tr><td>y</td></tr></table>'
    assert _parse(_page(small)).blocks[0].table is not None


def _serialize_spy(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    from retrellysrag.ingest.parsers import html

    built: list[int] = []
    real = html.serialize_rows

    def spy(grid: object, **kwargs: object) -> list[str]:
        built.append(1)
        return real(grid, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(html, "serialize_rows", spy)
    return built


def test_html_spanned_cell_and_many_tables_are_bounded__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A spanned cell's text counts once for every position it fills, and every table's
    positions count, against a budget for the whole document (`MAX_DOCUMENT_CHARS`,
    `MAX_DOCUMENT_POSITIONS`); over it the document fails `document_too_large` before the
    table's text is built (U17-F2, as U16-R1 for Office)."""
    from retrellysrag.ingest.parsers import html

    built = _serialize_spy(monkeypatch)
    # 9 KB: one cell of 2,000 characters over 1,000 x 1,000 positions (under the table limit)
    # would be 2 x 10**9 characters of table text.
    spanned = (
        '<table><tr><td colspan="1000" rowspan="1000">'
        + "x" * 2000
        + "</td></tr>"
        + "<tr></tr>" * 999
        + "</table>"
    )
    assert _cause(_fails(_page(spanned))) == "document_too_large"
    assert built == []
    # Fifty tables, each just under the table limit in positions: the document's budget stops
    # them within the first five.
    one = "<table>" + '<tr><td colspan="1000">x</td></tr>' * 1048
    assert 1000 * 1048 <= html.MAX_TABLE_CELLS
    assert _cause(_fails(_page((one + "</table>") * 50))) == "document_too_large"
    assert len(built) <= 4
    # Under both: read.
    built.clear()
    small = "<table>" + '<tr><td colspan="1000">x</td></tr>' * 100 + "</table>"
    assert _parse(_page(small * 2)).blocks[1].table_id == "t2"
    assert len(built) == 2
    assert (html.MAX_DOCUMENT_CHARS, html.MAX_DOCUMENT_POSITIONS) == (2**24, 2**22)  # [CAL]


def test_html_document_characters_are_budgeted__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every block's characters count against the document's budget, text blocks included."""
    from retrellysrag.ingest.parsers import html

    page = _page("<p>" + "a" * 30 + "</p><p>" + "b" * 30 + "</p>")
    monkeypatch.setattr(html, "MAX_DOCUMENT_CHARS", 60)
    assert len(_parse(page).blocks) == 2
    monkeypatch.setattr(html, "MAX_DOCUMENT_CHARS", 59)
    assert _cause(_fails(page)) == "document_too_large"
    monkeypatch.setattr(html, "MAX_DOCUMENT_CHARS", 2**24)
    monkeypatch.setattr(html, "MAX_DOCUMENT_POSITIONS", 5)
    table = _page("<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>d</td></tr></table>")
    assert _cause(_fails(table)) == "document_too_large"  # 2 rows x 3 columns
    monkeypatch.setattr(html, "MAX_DOCUMENT_POSITIONS", 6)
    assert _parse(table).blocks[0].table is not None
    # A table's cost, counted before its text is built, is at least the text it gives: a
    # spanned cell counts once for every position, the separators count too.
    monkeypatch.setattr(html, "MAX_DOCUMENT_POSITIONS", 2**22)
    spanned = _page('<table><tr><td colspan="4">abcdefghij</td></tr></table>')
    serialized = _parse(spanned).blocks[0].text
    assert serialized.count("abcdefghij") == 4
    monkeypatch.setattr(html, "MAX_DOCUMENT_CHARS", len(serialized) - 1)
    assert _cause(_fails(spanned)) == "document_too_large"
    monkeypatch.setattr(html, "MAX_DOCUMENT_CHARS", 2 * len(serialized))
    assert _parse(spanned).blocks[0].text == serialized


def test_html_skipped_and_region_elements_standing_in_a_table_are_not_read__ING_110() -> None:
    """U17-R6 R-i: a `nav` or an `svg` standing in a table or a row outside its cells is dropped
    as it is elsewhere (spec 03 8.3), not read as the table's loose content."""
    page = _page(
        "<table><nav>NAV-IN-TABLE</nav><svg><text>SVG-IN-TABLE</text></svg>"
        "<tr><aside>ASIDE-IN-ROW</aside><td>c</td></tr></table>"
    )
    for marker in ("NAV-IN-TABLE", "SVG-IN-TABLE", "ASIDE-IN-ROW"):
        assert _holds(page, marker)
    result = _parse(page)
    text = _all_text(result)
    for marker in ("NAV-IN-TABLE", "SVG-IN-TABLE", "ASIDE-IN-ROW"):
        assert marker not in text, marker
    assert [b.kind for b in result.blocks] == ["table"]


def test_html_table_budget_counts_the_escapes_of_its_cells__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U17-R6 R-m: a cell's `|` is written escaped (`\\|`), so a table of cells full of `|`
    serializes to more than its cells hold; with the budget one character under its serialized
    text, the document fails `document_too_large`."""
    from retrellysrag.ingest.parsers import html

    cells = "".join(f"<td>{'|' * 50}</td>" for _ in range(4))
    page = _page(f"<table><tr>{cells}</tr><tr>{cells}</tr></table>")
    (table,) = [b for b in _parse(page).blocks if b.kind == "table"]
    assert len(table.text) > 2 * 8 * 50  # every `|` written as two characters
    monkeypatch.setattr(html, "MAX_DOCUMENT_CHARS", len(table.text) - 1)
    assert _cause(_fails(page)) == "document_too_large"


def test_html_table_positions_count_with_tables_off__ING_103() -> None:
    """U17-R7: a table's positions count against the document whether tables are on or off, so
    ten tables of one cell spanning 1,000 x 1,000 positions (about 4 KB each) fail
    `document_too_large` with tables off too; four such tables (4,000,000 positions, under
    `MAX_DOCUMENT_POSITIONS`) are read as paragraphs."""
    table = "<table><tr><td colspan=1000 rowspan=1000>x</td></tr>" + "<tr></tr>" * 999 + "</table>"
    off = {"ingest.special.tables": False}
    assert _cause(_fails(_page(table * 10), **off)) == "document_too_large"
    assert _cause(_fails(_page(table * 10))) == "document_too_large"
    result = _parse(_page(table * 4), **off)
    assert [(b.kind, b.text) for b in result.blocks] == [("paragraph", "x")] * 4


def test_html_bytes_decode_as_ingestion_decodes__ING_104() -> None:
    body = "<p>naïve café ☕</p>"
    expect = ["naïve café ☕"]
    page = _page(body)
    assert [b.text for b in _parse(page.encode("utf-8-sig")).blocks] == expect
    assert [b.text for b in _parse(page.encode("utf-16")).blocks] == expect
    stray = _parse(_page("<p>stray \xff byte and more text of the page</p>").encode("latin-1"))
    assert stray.blocks  # undecodable bytes are replaced and counted, never a failure
    # A stray byte in text that is otherwise UTF-8 keeps the text and is counted (CH-085).
    broken = (
        _page("<p>" + "é" * 20 + " one-stray-byte</p>").encode("utf-8").replace(b"one", b"o\xff")
    )
    result = _parse(broken)
    assert result.blocks[0].text.startswith("é" * 20)
    assert any(w.startswith("decode_replaced=") for w in result.warnings)


def test_html_lone_surrogate_from_a_decoder_is_replaced__ING_104(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from retrellysrag.ingest.parsers import html

    monkeypatch.setattr(html, "decode", lambda data: ("<p>a\ud800b</p>", 0))
    assert [b.text for b in _parse("<p>x</p>").blocks] == ["a\ufffdb"]


def test_empty_and_textless_pages_have_no_blocks__ING_103() -> None:
    for page in ("", "   \n", "<html></html>", "<html><body><div> </div></body></html>"):
        result = _parse(page)
        assert result.blocks == ()
        assert result.title is None


# --- ING-100: name, version, and what loads ------------------------------------------------------


def test_html_xml_epub_declare_name_and_version_from_lxml__ING_100() -> None:
    for format_id in ("html", "xml", "epub"):
        parser = parser_for(format_id, ParseOptions())
        assert parser.name == "lxml"
        # The library's version enters the fingerprint, so an upgrade marks documents stale.
        assert parser.version.endswith(f"+{importlib.metadata.version('lxml')}"), format_id
        assert parser.version.split("+")[0].isdigit() or "." in parser.version.split("+")[0]


def test_html_xml_epub_version_falls_back_to_unknown__ING_105(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing package record for `lxml` gives the version `<revision>+unknown`, as for every
    other parser, never an exception (ING-105; spec 03 review F11)."""
    from retrellysrag.ingest.parsers import epub, html, xml

    real = importlib.metadata.version

    def missing(dist: str) -> str:
        if dist == "lxml":
            raise importlib.metadata.PackageNotFoundError(dist)
        return real(dist)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    for module, format_id in ((html, "html"), (xml, "xml"), (epub, "epub")):
        parser = module.create_parser(format_id)
        assert parser.version.endswith("+unknown"), format_id
        assert parser.version.split("+")[0] == module.PARSER_REVISION, format_id


@pytest.mark.slow
def test_parser_modules_import_no_lxml_at_load__ING_103() -> None:
    """The parent reads a parser's name and version without loading `lxml`: only `parse`
    imports it (the kickoff note on Task 15)."""
    from retrellysrag.ingest.parsers import html

    src = Path(html.__file__).resolve().parents[3]  # the tree under test (a scratch tree's too)
    code = (
        f"import sys; sys.path.insert(0, {str(src)!r})\n"
        "import retrellysrag.ingest.parsers as p, retrellysrag.ingest.formats as f\n"
        "o = f.ParseOptions()\n"
        "for fid in ('html', 'xml', 'epub'):\n"
        "    p.parser_for(fid, o)\n"
        "loaded = [m for m in ('lxml',) if m in sys.modules]\n"
        "print(loaded)\n"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120, check=False
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


def test_hostile_html_is_a_parse_failure_through_the_runner__ING_103(tmp_path: Path) -> None:
    path = tmp_path / "deep.html"
    path.write_bytes(_page("<div>" * 300).encode("utf-8"))
    with pytest.raises(RagError) as caught:
        InlineParseRunner().parse("html", path, ParseOptions())
    assert caught.value.code == "ING_PARSE_FAILED"


@pytest.mark.slow
def test_html_parses_in_the_real_pool_child__ING_103(tmp_path: Path) -> None:
    """The parser loads by static import in a real parse child and answers what the parent would
    get in process; a hostile page ends that document `ING_PARSE_FAILED` and the pool goes on."""
    good = tmp_path / "page.html"
    good.write_text(STRUCTURE, encoding="utf-8")
    bad = tmp_path / "deep.html"
    bad.write_text(_page("<div>" * 300), encoding="utf-8")
    bomb = tmp_path / "attrs.html"
    bomb.write_text(_page(_tag_with_attributes(5000)), encoding="utf-8")
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    try:
        got = pool.parse("html", good, ParseOptions())
        assert json.dumps(to_json(got), sort_keys=True) == json.dumps(
            to_json(_parse(STRUCTURE)), sort_keys=True
        )
        for path in (bad, bomb):
            with pytest.raises(RagError) as caught:
                pool.parse("html", path, ParseOptions())
            assert caught.value.code == "ING_PARSE_FAILED"
        again = pool.parse("html", good, ParseOptions())
        assert again.blocks == got.blocks
    finally:
        pool.close()


def test_html_blocks_are_charged_once_as_they_are_built__ING_103() -> None:
    """Owner, U17-S1: the parser charges each block to the parse's output budget once, even
    while it sets the block's `native` or flags it (`blocks.superseded`): a page whose table
    block is most of the answer parses under a budget a little over the answer's size, where
    holding the old and the new block at once would pass it."""
    from retrellysrag.ingest import blocks

    rows = "".join(f"<tr><td>cell {r} {'w' * 40}</td><td>{r}</td></tr>" for r in range(3000))
    page = _page(f"<p>before</p><table>{rows}</table><div><p hidden>gone</p></div><p>after</p>")
    result = _parse(page)
    assert _flags(result.blocks[1]) == [FLAG]  # the table block was flagged after it was made
    size = blocks.json_size(result)
    options = ParseOptions()
    with blocks.output_budget(size * 5 // 4) as budget:
        again = parser_for("html", options).parse(page.encode(), options)
        assert budget.used == blocks.json_size(again) == size


def test_html_vanished_leaves_a_flagged_block_alone__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U17-T1: a region that holds only hidden content flags the block before it once; when that
    block already carries the flag, later such regions make no new block (the replacement would
    be equal), so their cost does not grow with the block."""
    from retrellysrag.ingest.parsers import html

    made: list[int] = []
    real = html.superseded

    def counting(old: Block, **changes: object) -> Block:
        made.append(1)
        return real(old, **changes)

    monkeypatch.setattr(html, "superseded", counting)
    counts = []
    for hidden in (1, 40):
        made.clear()
        result = _parse(_page("<p>kept</p>" + "<p><b hidden>x</b></p>" * hidden))
        assert [(b.text, _flags(b)) for b in result.blocks] == [("kept", [FLAG])]
        counts.append(len(made))
    assert counts[0] == counts[1], counts
