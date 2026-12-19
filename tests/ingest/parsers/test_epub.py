"""The EPUB parser (M1 P2 Task 19; spec 03 section 8.3 "EPUB", ING-095, ING-103; spec 01 DAT-003,
DAT-121; spec 15 SEC-091, SEC-092).

Every fixture is written by `tests/support/epub_builder.py` at test time.
"""

from __future__ import annotations

import ast
import io
import sys
import zipfile
from pathlib import Path

import pytest

from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parse_pool import ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.model.errors import RagError
from tests.support.epub_builder import (
    Item,
    container_xml,
    corrupt_member,
    epub_bytes,
    opf_xml,
    xhtml,
    zip_of,
)
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

FLAG = "hidden_text_dropped"


def _parse(data: bytes, **settings: object) -> ParseResult:
    options = ParseOptions(settings=settings)
    result = parser_for("epub", options).parse(data, options)
    assert from_json(to_json(result)) == result
    return result


def _fails(data: bytes, **settings: object) -> RagError:
    with pytest.raises(RagError) as caught:
        _parse(data, **settings)
    assert caught.value.code == "ING_PARSE_FAILED"
    return caught.value


def _cause(error: RagError) -> object:
    assert error.detail is not None
    return error.detail["cause"]


def _flags(block: Block) -> list[str]:
    value = block.native.get("flags", [])
    assert isinstance(value, list)
    return value


CH1 = xhtml("<h1>One</h1><p>first chapter text</p><h2>Part</h2><p>in part</p>")
CH2 = xhtml("<p>second opens without a heading</p><h2>Deep</h2><p>deep text</p>")
CH3 = xhtml(
    "<h1>Three</h1><table><tr><th>k</th><th>v</th></tr><tr><td>a</td><td>1</td></tr></table>"
    "<nav><p>NAV-TEXT</p></nav>"
)


def _book() -> bytes:
    items = [
        Item("c3", "text/ch3.xhtml", CH3),
        Item("c1", "text/ch1.xhtml", CH1),
        Item("c2", "text/ch%202.xhtml", CH2),  # a percent-encoded href
        Item("cover", "images/cover.svg", b"<svg/>", media_type="image/svg+xml"),
        Item("end", "text/end.xhtml", xhtml("<p>endnotes</p>"), linear=False),
    ]
    return epub_bytes(items, spine=["c2", "cover", "c1", "c3", "end"])


# --- DAT-121: spine order and the native item ---------------------------------------------------


def test_epub_spine_order_and_native_item__DAT_121() -> None:
    result = _parse(_book())
    assert [(b.kind, b.text) for b in result.blocks] == [
        ("paragraph", "second opens without a heading"),
        ("heading", "Deep"),
        ("paragraph", "deep text"),
        ("heading", "One"),
        ("paragraph", "first chapter text"),
        ("heading", "Part"),
        ("paragraph", "in part"),
        ("heading", "Three"),
        ("table", "| k | v |\n| a | 1 |"),
        ("paragraph", "endnotes"),
    ]
    # The spine order, not the manifest's; the item is the archive path of the content document.
    assert [b.native["spine_item"] for b in result.blocks] == (
        ["OEBPS/text/ch 2.xhtml"] * 3
        + ["OEBPS/text/ch1.xhtml"] * 4
        + ["OEBPS/text/ch3.xhtml"] * 2
        + ["OEBPS/text/end.xhtml"]
    )
    # Each item is its own document: the heading path starts over, and the HTML parser's rules
    # (dom path, dropped `nav`) apply to every item.
    assert [b.heading_path for b in result.blocks] == [
        (),
        ("Deep",),
        ("Deep",),
        ("One",),
        ("One",),
        ("One", "Part"),
        ("One", "Part"),
        ("Three",),
        ("Three",),
        (),
    ]
    assert result.blocks[0].native["dom_path"] == "/html[1]/body[1]/p[1]"
    assert "NAV-TEXT" not in "\n".join(b.text for b in result.blocks)
    assert all(b.page_start is None for b in result.blocks)  # DAT-121: no page
    table = result.blocks[8]
    assert table.table_id == "t1" and table.table is not None  # numbered across the whole book
    assert result.capabilities == FORMATS["epub"].capabilities
    # The cover (an SVG) is not read; it is counted among the items not read.
    assert "spine_items_skipped=1" in result.warnings


def test_epub_hrefs_resolve_against_the_package_folder__DAT_121() -> None:
    """A href climbs out of the package's folder with `..`, and one that climbs out of the
    archive names nothing (member names are never file system paths, SEC-092)."""
    items = [
        Item("a", "../text/a.xhtml", xhtml("<p>climbs</p>")),
        Item("b", "../../../outside.xhtml", None),
        Item("c", "./sub/../c.xhtml#frag", xhtml("<p>fragment</p>")),
    ]
    data = epub_bytes(items, opf_dir="OEBPS/opf")
    members = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert "OEBPS/text/a.xhtml" in members and "OEBPS/opf/c.xhtml" in members
    result = _parse(data)
    assert [(b.text, b.native["spine_item"]) for b in result.blocks] == [
        ("climbs", "OEBPS/text/a.xhtml"),
        ("fragment", "OEBPS/opf/c.xhtml"),
    ]
    assert "spine_items_skipped=1" in result.warnings


def test_epub_tables_off_reads_table_text_as_paragraphs__ING_131() -> None:
    on = _parse(_book())
    assert [b.table_id for b in on.blocks if b.kind == "table"] == ["t1"]
    off = _parse(_book(), **{"ingest.special.tables": False})
    assert [b.text for b in off.blocks if b.native["spine_item"].endswith("ch3.xhtml")] == [
        "Three",
        "k\tv",
        "a\t1",
    ]
    assert all(b.table_id is None and b.table is None for b in off.blocks)
    assert [b.kind for b in off.blocks].count("table") == 0


def test_epub_blocks_are_the_html_parsers_blocks__DAT_121() -> None:
    """The items go through the HTML parser: the same page as an HTML file gives the same blocks
    but for the item they came from."""
    from dataclasses import replace

    body = (
        "<h1>T</h1><p>one <b>two</b></p><ul><li>a</li><li>b</li></ul><pre>x\n y</pre>"
        "<p>h <span style='display:none'>H</span></p>"
    )
    book = epub_bytes([Item("c", "c.xhtml", xhtml(body))])
    html = parser_for("html", ParseOptions()).parse(
        f"<!DOCTYPE html><html><head><title>t</title></head><body>{body}</body></html>".encode(),
        ParseOptions(),
    )
    got = _parse(book).blocks
    assert len(got) == len(html.blocks) > 4
    for mine, theirs in zip(got, html.blocks, strict=True):
        stripped = {k: v for k, v in mine.native.items() if k != "spine_item"}
        assert replace(mine, native=stripped) == theirs


def test_epub_reads_no_library_but_zipfile_and_lxml__DAT_121() -> None:
    from retrellysrag.ingest.parsers import epub

    _parse(_book())
    assert "ebooklib" not in sys.modules
    tree = ast.parse(Path(epub.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0
    }
    assert "ebooklib" not in imported


def test_epub_unreadable_spine_items_are_counted_not_fatal__DAT_121() -> None:
    items = [Item("a", "a.xhtml", xhtml("<p>kept</p>")), Item("b", "b.xhtml", xhtml("<p>gone</p>"))]
    data = epub_bytes(items, spine=["a", "nope", "b"])  # `nope` is in no manifest entry
    members = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            if info.filename != "OEBPS/b.xhtml":  # the member of `b` is missing
                members[info.filename] = archive.read(info.filename)
    result = _parse(zip_of(members))
    assert [b.text for b in result.blocks] == ["kept"]
    assert "spine_items_skipped=2" in result.warnings


# --- DAT-003: package metadata --------------------------------------------------------------------


def test_epub_package_metadata_supplies_title_author_dates__DAT_003() -> None:
    metadata = (
        "<dc:title>The Book</dc:title><dc:creator>First Author</dc:creator>"
        "<dc:creator>Second Author</dc:creator><dc:date>2021-05-06</dc:date>"
        "<dc:subject>history</dc:subject><dc:subject>maps</dc:subject>"
        '<dc:date xmlns:opf="http://www.idpf.org/2007/opf" opf:event="modification">'
        "2021-06-07</dc:date>"
        '<meta xmlns="http://www.idpf.org/2007/opf" property="dcterms:modified">'
        "2022-07-08T00:00:00Z</meta>"
    )
    data = epub_bytes([Item("c", "c.xhtml", xhtml("<p>x</p>"))], metadata=metadata)
    result = _parse(data)
    assert result.title == "The Book"
    assert result.author == "First Author, Second Author"
    assert result.date_candidates == (
        RawDate("embedded_created", "2021-05-06", "dc:date"),
        RawDate("embedded_modified", "2021-06-07", "dc:date"),
        RawDate("embedded_modified", "2022-07-08T00:00:00Z", "dcterms:modified"),
    )
    assert dict(result.properties) == {"keywords": ["history", "maps"]}
    bare = _parse(epub_bytes([Item("c", "c.xhtml", xhtml("<p>x</p>"))], metadata=""))
    assert (bare.title, bare.author, bare.date_candidates, dict(bare.properties)) == (
        None,
        None,
        (),
        {},
    )


# --- ING-095: hidden content ----------------------------------------------------------------------


def test_epub_hidden_content_dropped_and_counted_across_items__ING_095() -> None:
    items = [
        Item("a", "a.xhtml", xhtml("<p>A-BEFORE</p><p hidden='hidden'>A-HIDDEN</p><p>A-AFTER</p>")),
        Item("b", "b.xhtml", xhtml("<p>B-CLEAN</p><script>B-SCRIPT()</script>")),
    ]
    data = epub_bytes(items)
    result = _parse(data)
    text = "\n".join(b.text for b in result.blocks)
    assert "A-HIDDEN" not in text and "B-SCRIPT" not in text
    assert "hidden_dropped=2" in result.warnings
    flagged = {b.text for b in result.blocks if _flags(b) == [FLAG]}
    assert flagged == {"A-BEFORE", "A-AFTER", "B-CLEAN"}


# --- ING-103, SEC-092: bounded work -----------------------------------------------------------


def _count_xml_parses(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    from retrellysrag.ingest.parsers import safe_lxml

    calls: list[int] = []
    real = safe_lxml.parse_xml

    def spy(*args: object, **kwargs: object) -> object:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(safe_lxml, "parse_xml", spy)
    return calls


def test_epub_repeated_spine_entries_are_read_once__ING_103__SEC_092(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each archive member is read at most once: a spine entry, or a manifest item, naming a
    member already read is skipped and counted in `spine_items_skipped` (U17-F1). The proof is a
    count of member parses, not a clock."""
    chapter = xhtml("".join(f"<p>para {i}</p>" for i in range(50)))
    repeated = epub_bytes([Item("c", "c.xhtml", chapter)], spine=["c"] * 1000)
    assert len(repeated) < 30_000  # a few kilobytes name the member a thousand times
    calls = _count_xml_parses(monkeypatch)
    result = _parse(repeated)
    assert [b.text for b in result.blocks] == [f"para {i}" for i in range(50)]
    assert "spine_items_skipped=999" in result.warnings
    assert len(calls) == 3  # the container, the package and the chapter, once
    # Many manifest items naming one member.
    items = [Item(f"i{n}", "c.xhtml", None) for n in range(100)]
    opf = opf_xml(items)
    aliased = epub_bytes([Item("c", "c.xhtml", chapter)], opf=opf)
    calls.clear()
    again = _parse(aliased)
    assert [b.text for b in again.blocks] == [f"para {i}" for i in range(50)]
    assert "spine_items_skipped=99" in again.warnings
    assert len(calls) == 3


def test_epub_document_budget_spans_items__ING_103() -> None:
    """The document budget of the HTML reader (`MAX_DOCUMENT_POSITIONS`,
    `MAX_DOCUMENT_CHARS`) is the whole book's, not one item's (U17-F1, U17-F2)."""
    table = xhtml("<table>" + '<tr><td colspan="1000">x</td></tr>' * 1048 + "</table>")
    items = [Item(f"c{n}", f"c{n}.xhtml", table) for n in range(6)]
    ratio = {"ingest.limits.max_archive_ratio": 1_000_000}  # the repeated rows compress well
    assert _cause(_fails(epub_bytes(items), **ratio)) == "document_too_large"
    assert _parse(epub_bytes(items[:1]), **ratio).blocks[0].table_id == "t1"


def test_epub_capabilities_follow_the_tables_toggle__ING_131__ING_130() -> None:
    """EPUB gives tables through the HTML reader, so its capabilities hold `has_tables` with the
    toggle on and not with it off, and the table options enter its fingerprint (U17-F7)."""
    from retrellysrag.ingest.fingerprint import options_for
    from retrellysrag.ingest.formats import IngestSettings

    assert "has_tables" in FORMATS["epub"].capabilities
    on = _parse(_book())
    assert "has_tables" in on.capabilities
    off = _parse(_book(), **{"ingest.special.tables": False})
    assert off.capabilities == on.capabilities - {"has_tables"}
    used = options_for("epub", on.capabilities, IngestSettings(values={}))
    assert {"ingest.tables.wide_columns", "ingest.tables.summary_rows"} <= set(used)
    assert "ingest.tables.wide_columns" not in options_for(
        "epub", off.capabilities, IngestSettings(values={})
    )


# --- SEC-092: the archive -------------------------------------------------------------------------


def test_epub_zip_bomb_and_malformed_fail__SEC_092(monkeypatch: pytest.MonkeyPatch) -> None:
    from retrellysrag.ingest.parsers import epub
    from retrellysrag.security import zipcheck

    data = _book()
    seen: list[dict[str, object]] = []
    real = zipcheck.check_zip

    def spy(raw: bytes, **kwargs: object) -> object:
        seen.append(kwargs)
        return real(raw, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(epub, "check_zip", spy)
    _parse(
        data,
        **{"ingest.limits.max_archive_bytes": 5_000_000, "ingest.limits.max_archive_ratio": 77},
    )
    assert seen == [{"max_total_bytes": 5_000_000, "max_ratio": 77}]
    monkeypatch.undo()

    assert _cause(_fails(data, **{"ingest.limits.max_archive_bytes": 100})) == "archive_total_size"
    assert _parse(data).blocks
    bomb = epub_bytes(
        [Item("c", "c.xhtml", xhtml("<p>x</p>"))], extra={"OEBPS/bomb.bin": b"\0" * 4_000_000}
    )
    assert _cause(_fails(bomb)) == "archive_ratio"
    assert _parse(bomb, **{"ingest.limits.max_archive_ratio": 1_000_000}).blocks
    evil = epub_bytes([Item("c", "c.xhtml", xhtml("<p>x</p>"))], extra={"../escape.xml": b"<x/>"})
    assert _cause(_fails(evil)) == "archive_member_name"
    assert _cause(_fails(b"not a zip at all" * 20)) == "not_a_zip"
    assert _cause(_fails(b"")) == "not_a_zip"


def test_epub_malformed_parts_are_parse_failures__ING_103() -> None:
    good = xhtml("<p>fine</p>")
    item = Item("c", "c.xhtml", good)
    cases = {
        "malformed xhtml member": epub_bytes([Item("c", "c.xhtml", good[:-30])]),
        "mismatched xhtml": epub_bytes([Item("c", "c.xhtml", xhtml("<p>a</div>"))]),
        "malformed package": epub_bytes([item], opf=opf_xml([item])[:-25]),
        "malformed container": epub_bytes(
            [item], container=container_xml("OEBPS/content.opf")[:-20]
        ),
    }
    for name, data in cases.items():
        assert _cause(_fails(data)) == "malformed_xml", name
    members = {
        "no container": {"mimetype": b"application/epub+zip"},
        "container names no package": {
            "META-INF/container.xml": (
                b'<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                b"<rootfiles/></container>"
            )
        },
        "package missing": {"META-INF/container.xml": container_xml("OEBPS/none.opf").encode()},
    }
    for name, parts in members.items():
        assert _cause(_fails(zip_of(parts))) == "missing_part", name


def test_epub_damaged_member_is_a_parse_failure__ING_103() -> None:
    body = "".join(f"<p>paragraph number {i} of the damaged chapter</p>" for i in range(200))
    data = epub_bytes([Item("c", "c.xhtml", xhtml(body))])
    assert len(_parse(data).blocks) == 200
    assert _cause(_fails(corrupt_member(data, "OEBPS/c.xhtml"))) == "not_a_zip"
    assert _cause(_fails(corrupt_member(data, "OEBPS/content.opf"))) == "not_a_zip"


def test_epub_deep_xhtml_is_a_parse_failure__ING_103() -> None:
    deep = xhtml("<div>" * 300 + "<p>x</p>" + "</div>" * 300)
    assert _cause(_fails(epub_bytes([Item("c", "c.xhtml", deep)]))) == "malformed_xml"
    ok = xhtml("<div>" * 200 + "<p>x</p>" + "</div>" * 200)
    assert [b.text for b in _parse(epub_bytes([Item("c", "c.xhtml", ok)])).blocks] == ["x"]


# --- SEC-091 --------------------------------------------------------------------------------------


def test_epub_billion_laughs_and_external_entity_inert__SEC_091(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("FILE-MARKER-XYZ", encoding="utf-8")
    levels = '<!ENTITY l0 "AAAAAAAAAA">' + "".join(
        f'<!ENTITY l{i} "{f"&l{i - 1};" * 10}">' for i in range(1, 10)
    )
    xxe = (
        f'<!DOCTYPE html [<!ENTITY xxe SYSTEM "{secret.as_uri()}">]>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>start &xxe; end</p></body></html>'
    )
    laughs = (
        f"<!DOCTYPE html [{levels}]>"
        '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>x &l9; y</p></body></html>'
    )
    package_laughs = (
        opf_xml([Item("c", "c.xhtml", "")])
        .replace("<package", f"<!DOCTYPE package [{levels}]><package", 1)
        .replace("Sample Book", "&l9;")
    )
    for name, member in [("xxe", xxe), ("laughs", laughs)]:
        data = epub_bytes([Item("c", "c.xhtml", member)])
        try:
            result = _parse(data)
        except RagError as error:
            assert error.code == "ING_PARSE_FAILED", name
            continue
        text = "\n".join(b.text for b in result.blocks)
        assert "FILE-MARKER-XYZ" not in text, name
        assert "AAAAAAAAAA" not in text, name
        assert len(text) < 1000, name
    try:
        result = _parse(epub_bytes([Item("c", "c.xhtml", xhtml("<p>x</p>"))], opf=package_laughs))
    except RagError as error:
        assert error.code == "ING_PARSE_FAILED"
    else:
        assert "AAAAAAAAAA" not in (result.title or "")
        assert len(result.title or "") < 1000
    # The container document too.
    container = container_xml("OEBPS/content.opf").replace(
        "<container", f"<!DOCTYPE container [{levels}]><container", 1
    )
    try:
        _parse(epub_bytes([Item("c", "c.xhtml", xhtml("<p>x</p>"))], container=container))
    except RagError as error:
        assert error.code == "ING_PARSE_FAILED"


def test_epub_external_entity_file_is_not_read__SEC_091(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("FILE-MARKER-XYZ", encoding="utf-8")
    page = (
        f'<!DOCTYPE html [<!ENTITY xxe SYSTEM "{secret.as_uri()}">]>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>start &xxe; end</p></body></html>'
    )
    assert "SYSTEM" in page
    result = _parse(epub_bytes([Item("c", "c.xhtml", page)]))
    # The entity is a reference left unexpanded: the page reads as if it were absent.
    assert [b.text for b in result.blocks] == ["start end"]


def test_epub_html_entities_of_the_xhtml_doctype_read_as_characters__DAT_121() -> None:
    page = (
        '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
        '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">'
        '<html xmlns="http://www.w3.org/1999/xhtml">'
        "<body><p>a&nbsp;b&copy; &amp; c</p></body></html>"
    )
    result = _parse(epub_bytes([Item("c", "c.xhtml", page)]))
    assert [b.text for b in result.blocks] == ["a b© & c"]


def test_epub_parse_opens_no_connection__SEC_091(no_network: list[object]) -> None:
    page = (
        '<!DOCTYPE html SYSTEM "http://127.0.0.1:9/x.dtd">'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head>'
        '<link rel="stylesheet" href="http://127.0.0.1:9/a.css"/></head><body>'
        '<p>text <img src="http://127.0.0.1:9/a.png" alt="x"/></p></body></html>'
    )
    result = _parse(epub_bytes([Item("c", "c.xhtml", page)]))
    assert [b.text for b in result.blocks] == ["text"]
    assert no_network == []


@pytest.mark.slow
def test_epub_parses_in_the_real_pool_child__ING_103(tmp_path: Path) -> None:
    good = tmp_path / "book.epub"
    good.write_bytes(_book())
    bomb = tmp_path / "bomb.epub"
    bomb.write_bytes(
        epub_bytes(
            [Item("c", "c.xhtml", xhtml("<p>x</p>"))], extra={"OEBPS/bomb.bin": b"\0" * 4_000_000}
        )
    )
    pool = ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=tmp_path / "work")
    try:
        got = pool.parse("epub", good, ParseOptions())
        assert to_json(got) == to_json(_parse(_book()))
        with pytest.raises(RagError) as caught:
            pool.parse("epub", bomb, ParseOptions())
        assert caught.value.code == "ING_PARSE_FAILED"
        assert pool.parse("epub", good, ParseOptions()).blocks == got.blocks
    finally:
        pool.close()
