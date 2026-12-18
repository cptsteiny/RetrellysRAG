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


@pytest.mark.slow
def test_parser_modules_import_no_lxml_at_load__ING_103() -> None:
    """The parent reads a parser's name and version without loading `lxml` (or `bs4`): only
    `parse` imports it (the kickoff note on Task 15)."""
    from retrellysrag.ingest.parsers import html

    src = Path(html.__file__).resolve().parents[3]  # the tree under test (a scratch tree's too)
    code = (
        f"import sys; sys.path.insert(0, {str(src)!r})\n"
        "import retrellysrag.ingest.parsers as p, retrellysrag.ingest.formats as f\n"
        "o = f.ParseOptions()\n"
        "for fid in ('html', 'xml', 'epub'):\n"
        "    p.parser_for(fid, o)\n"
        "loaded = [m for m in ('lxml', 'bs4') if m in sys.modules]\n"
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
