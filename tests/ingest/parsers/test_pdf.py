"""The base PDF parser (M1 P2 Task 17; spec 03 ING-112, ING-114, ING-115, ING-146, ING-153,
ING-331, ING-103; spec 01 DAT-003, DAT-102, DAT-122, DAT-123, section 7.2's PDF rows).

Every fixture is written by `tests/support/pdf_builder.py` at test time. Helvetica's loose line
box (PDFium's ascent and descent) is about 1.12 times the font size, so at 12 pt a line is about
13.4 pt high and ING-114's join limit is about 20.1 pt of advance from one line to the next.
"""

from __future__ import annotations

import ast
import importlib.metadata
import io
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parse_pool import InlineParseRunner, ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.ingest.parsers import pdf as pdf_module
from retrellysrag.model.errors import RagError
from tests.support.pdf_builder import (
    PAGE_HEIGHT,
    PAGE_WIDTH,
    Outline,
    Page,
    Text,
    broken_xref,
    build_pdf,
    text_lines,
    truncated,
    xmp_packet,
)
from tests.support.timing import PARSE_GENEROUS_TIMEOUT_S

BODY = "The quarterly review covers revenue, costs and the outlook for the coming year in detail"


def _parse(data: bytes, **settings: object) -> ParseResult:
    options = ParseOptions(settings=settings)
    result = parser_for("pdf", options).parse(data, options)
    # Whatever the parser returns crosses the parse boundary as JSON (ING-101).
    assert from_json(to_json(result)) == result
    return result


def _opts(**settings: object) -> dict[str, object]:
    return {f"ingest.{k.replace('__', '.')}": v for k, v in settings.items()}


def _texts(result: ParseResult) -> list[str]:
    return [b.text for b in result.blocks]


def _block(result: ParseResult, start: str) -> Block:
    found = [b for b in result.blocks if b.text.startswith(start)]
    assert len(found) == 1, (start, _texts(result))
    return found[0]


# --- ING-114 (1) to (3): paragraphs, hyphens, running headers ------------------------------------


def test_paragraph_join_hyphenation_and_running_headers__ING_114() -> None:
    # (1) Lines 16.8 pt apart (1.4 x 12) join; 21.6 pt apart (1.8 x 12) do not. A limit of 2
    # line heights would join the second pair, one of 1.2 would split the first.
    near = text_lines(["alpha one", "alpha two"], top=700, leading=16.8)
    far = text_lines(["beta one", "beta two"], top=600, leading=21.6)
    # (2) A hyphen before a lowercase letter joins without the hyphen; before a capital it stays.
    hyph = text_lines(["the exam-", "ple shows it", "", "a Self-", "Driving car"], top=500)
    result = _parse(build_pdf([Page(texts=[*near, *far, *hyph])]))
    assert _texts(result) == [
        "alpha one alpha two",
        "beta one",
        "beta two",
        "the example shows it",
        "a Self- Driving car",
    ]
    assert {b.kind for b in result.blocks} == {"paragraph"}
    assert {b.source_kind for b in result.blocks} == {"text_layer"}

    # (3) Running headers and footers: 8 pages. Top 8 % of 792 pt is above 728.6 pt; a line
    # counts by its box's middle.
    def page(i: int) -> Page:
        runs = [Text(72, 700, 12, f"Body text of page number {i} {BODY}")]
        if i < 6:  # 6 of 8 pages: dropped
            runs += [Text(72, 760, 10, "Annual Report Header"), Text(72, 30, 10, "Confidential")]
        if i < 4:  # 4 of 8: kept
            runs.append(Text(300, 760, 10, "Draft copy"))
        if i < 6:  # 6 of 8 but its middle at about 9.4 % from the top: kept
            runs.append(Text(72, 715, 10, "Near the top"))
        return Page(texts=runs)

    eight = _parse(build_pdf([page(i) for i in range(8)]))
    text = "\n".join(_texts(eight))
    assert "Annual Report Header" not in text and "Confidential" not in text
    assert text.count("Draft copy") == 4
    assert text.count("Near the top") == 6
    assert text.count("Body text of page number") == 8
    # The setting off keeps them.
    kept = _parse(build_pdf([page(i) for i in range(8)]), **_opts(pdf__strip_running_headers=False))
    assert "\n".join(_texts(kept)).count("Annual Report Header") == 6

    # Below 5 pages nothing is dropped; at 5 pages, 3 of 5 is 60 %: dropped.
    def small(i: int, n_header: int) -> Page:
        runs = [Text(72, 700, 12, f"Page {i} {BODY}")]
        if i < n_header:
            runs.append(Text(72, 760, 10, "Small Header"))
        return Page(texts=runs)

    four = _parse(build_pdf([small(i, 4) for i in range(4)]))
    assert "\n".join(_texts(four)).count("Small Header") == 4
    five = _parse(build_pdf([small(i, 3) for i in range(5)]))
    assert "Small Header" not in "\n".join(_texts(five))
    five_two = _parse(build_pdf([small(i, 2) for i in range(5)]))
    assert "\n".join(_texts(five_two)).count("Small Header") == 2


# --- ING-114 (4): the outline --------------------------------------------------------------------


def test_outline_gives_heading_path__ING_114() -> None:
    pages = [
        Page(texts=[Text(72, 700, 12, "Preface before any outline entry")]),
        Page(
            texts=[
                Text(72, 600, 12, "Above the section destination"),
                Text(72, 380, 24, "Big type is no heading with an outline"),
                Text(72, 300, 12, "Below the section destination"),
            ]
        ),
        Page(
            texts=[
                Text(72, 700, 12, "Still in the section"),
                Text(72, 450, 12, "In chapter two"),
                Text(72, 250, 12, "In section two one"),
            ]
        ),
    ]
    outline = [
        Outline("Chapter 1", 1, None, (Outline("Section 1.1", 1, 400.0),)),
        # `/FitH` gives a top; `/FitR` gives its rectangle's top; a `/GoTo` action counts as a
        # destination.
        Outline(
            "Chapter 2",
            2,
            500.0,
            (Outline("Section 2.1", 2, 300.0, view="FitR", as_action=True),),
            view="FitH",
        ),
    ]
    result = _parse(build_pdf(pages, outline=outline))
    paths = {b.text: b.heading_path for b in result.blocks}
    assert paths == {
        "Preface before any outline entry": None,
        "Above the section destination": ("Chapter 1",),
        "Big type is no heading with an outline": ("Chapter 1", "Section 1.1"),
        "Below the section destination": ("Chapter 1", "Section 1.1"),
        "Still in the section": ("Chapter 1", "Section 1.1"),
        "In chapter two": ("Chapter 2",),
        "In section two one": ("Chapter 2", "Section 2.1"),
    }
    # An outline path is the format's structure, not a heuristic one (DAT-123).
    assert {b.kind for b in result.blocks} == {"paragraph"}
    assert {b.heading_path_source for b in result.blocks} == {None}


# --- ING-114 (5), (6); DAT-123: font-size headings -----------------------------------------------


def test_font_size_headings_without_outline__ING_114__DAT_123() -> None:
    long_heading = "H" * 120  # at most 120 characters: a heading
    too_long = "L" * 121
    runs = [
        Text(72, 1500, 12, f"Opening words {BODY}"),
        Text(72, 1450, 24, "Part One"),
        Text(72, 1400, 20, "Chapter Alpha"),
        Text(72, 1350, 12, f"Chapter text {BODY}"),
        Text(72, 1300, 16, "Section Beta"),
        Text(72, 1250, 14.4, "Topic Gamma"),  # 1.2 x the body size
        Text(72, 1200, 13.8, "Point Delta"),  # 1.15 x: a fifth size, still level 4
        Text(72, 1150, 12, f"Delta text {BODY}"),
        Text(72, 1100, 14.4, "Ends in a full stop."),
        Text(72, 1050, 13.6, "Just under the ratio"),
        Text(72, 1000, 14.4, long_heading),
        Text(72, 950, 14.4, too_long),
        Text(72, 900, 12, f"Closing text {BODY}"),
        Text(72, 850, 20, "Chapter Omega"),
        Text(72, 800, 12, f"Omega text {BODY}"),
    ]
    result = _parse(build_pdf([Page(texts=runs, width=1400, height=1600)]))
    by_text = {b.text: b for b in result.blocks}
    heads = [(b.text, b.level) for b in result.blocks if b.kind == "heading"]
    assert heads == [
        ("Part One", 1),
        ("Chapter Alpha", 2),
        ("Section Beta", 3),
        ("Topic Gamma", 4),
        ("Point Delta", 4),
        (long_heading, 4),
        ("Chapter Omega", 2),
    ]
    for text in ("Ends in a full stop.", "Just under the ratio", too_long):
        assert by_text[text].kind == "paragraph", text
    assert by_text[f"Opening words {BODY}"].heading_path is None
    assert by_text[f"Opening words {BODY}"].heading_path_source is None
    assert by_text[f"Chapter text {BODY}"].heading_path == ("Part One", "Chapter Alpha")
    assert by_text[f"Delta text {BODY}"].heading_path == (
        "Part One",
        "Chapter Alpha",
        "Section Beta",
        "Point Delta",
    )
    assert by_text[f"Omega text {BODY}"].heading_path == ("Part One", "Chapter Omega")
    assert by_text["Chapter Omega"].heading_path == ("Part One", "Chapter Omega")
    marked = [b for b in result.blocks if b.heading_path is not None]
    assert marked and {b.heading_path_source for b in marked} == {"heuristic"}
    # The ratio is the setting's: at 1.25 the 1.2 and 1.15 lines are body text.
    higher = _parse(
        build_pdf([Page(texts=runs, width=1400, height=1600)]),
        **_opts(pdf__heading_size_ratio=1.25),
    )
    kinds = {b.text: b.kind for b in higher.blocks}
    assert kinds["Topic Gamma"] == kinds["Point Delta"] == "paragraph"
    assert kinds["Section Beta"] == "heading"


# --- DAT-102 and ING-112: pages, labels and regions ----------------------------------------------


def test_pages_one_based_with_labels__DAT_102() -> None:
    pages = [Page(texts=[Text(72, 700, 12, f"Text on sheet {n}")]) for n in "abcd"]
    result = _parse(build_pdf(pages, page_labels=[(0, "/S /r"), (2, "/S /D /P (A-)")]))
    assert [(b.text, b.page_start, b.page_end, b.page_label) for b in result.blocks] == [
        ("Text on sheet a", 1, 1, "i"),
        ("Text on sheet b", 2, 2, "ii"),
        ("Text on sheet c", 3, 3, "A-1"),
        ("Text on sheet d", 4, 4, "A-2"),
    ]
    assert result.page_count == 4
    plain = _parse(build_pdf(pages[:2]))
    assert [(b.page_start, b.page_label) for b in plain.blocks] == [(1, None), (2, None)]
    assert plain.page_count == 2


def test_line_boxes_are_regions_in_pdfium_units__ING_112() -> None:
    runs = text_lines(["first line here", "second line"], top=700)
    result = _parse(build_pdf([Page(texts=runs)]))
    (block,) = result.blocks
    assert block.text == "first line here second line"
    assert len(block.regions) == 2
    for region, line, baseline in zip(
        block.regions, ("first line here", "second line"), (700.0, 685.6), strict=True
    ):
        assert (region.coord_origin, region.unit) == ("bottom-left", "pt")
        assert (region.page, region.page_width, region.page_height) == (1, 612.0, 792.0)
        # PDFium's own coordinates: the box holds the baseline measured from the bottom.
        # 12 pt Helvetica: the descent below the baseline, the ascent above it.
        assert 0 < baseline - region.y0 < 6 and 6 < region.y1 - baseline < 12
        assert region.x0 == pytest.approx(72.0, abs=0.5) and region.x1 > region.x0
        assert block.text[region.char_start : region.char_end] == line  # type: ignore[misc]
    # Capabilities are the format table's (spec 01 section 7.2).
    assert result.capabilities == FORMATS["pdf"].capabilities
    done = assemble(result)
    assert done.text == block.text and done.blocks[0].line_start == 1


# --- ING-115, ING-153, DAT-122: pages without a text layer ---------------------------------------


def test_page_without_text_layer_detected__ING_115() -> None:
    # Characters are counted without white space: 19 is under the default of 20, 20 is not.
    pages = [
        Page(texts=[Text(72, 700, 12, "abcdefghij klmnopqrs")], images=1),  # 19 and an image
        Page(texts=[Text(72, 700, 12, "abcdefghij klmnopqrst")], images=1),  # 20 and an image
        Page(texts=[Text(72, 700, 12, "short")]),  # few characters, no image: a text layer
    ]
    result = _parse(build_pdf(pages))
    assert _texts(result) == ["abcdefghij klmnopqrst", "short"]
    assert [b.page_start for b in result.blocks] == [2, 3]
    assert result.parse_status == "partial"
    assert "no_text_layer_pages=1" in result.warnings
    # The threshold is the setting's.
    lower = _parse(build_pdf(pages), **_opts(ocr__min_chars_per_page=19))
    assert _texts(lower) == ["abcdefghij klmnopqrs", "abcdefghij klmnopqrst", "short"]
    assert lower.parse_status == "ok"
    assert not any(w.startswith("no_text_layer_pages=") for w in lower.warnings)


def test_no_text_and_partial_status__ING_153__DAT_122() -> None:
    scanned = _parse(build_pdf([Page(images=1), Page(images=2)]))
    assert scanned.blocks == ()
    assert scanned.parse_status == "no_text"
    assert scanned.page_count == 2
    assert "no_text_layer_pages=2" in scanned.warnings
    assert assemble(scanned).text == ""
    mixed = _parse(
        build_pdf(
            [
                Page(images=1),
                Page(texts=[Text(72, 700, 12, f"A page with a text layer. {BODY}")]),
                Page(images=1),
            ]
        )
    )
    assert mixed.parse_status == "partial"
    assert "no_text_layer_pages=2" in mixed.warnings
    assert _texts(mixed) == [f"A page with a text layer. {BODY}"]
    # Every page read: ok, with no count.
    whole = _parse(build_pdf([Page(texts=[Text(72, 700, 12, BODY)], images=1)]))
    assert whole.parse_status == "ok"
    assert not any(w.startswith("no_text_layer_pages=") for w in whole.warnings)


# --- ING-146 and ING-331: known limits -----------------------------------------------------------


def test_pdf_tables_are_paragraphs__ING_146() -> None:
    xs = (72.0, 200.0, 328.0, 456.0)
    ys = (700.0, 680.0, 660.0, 640.0)
    rules = [(x, ys[-1], x, ys[0]) for x in xs] + [(xs[0], y, xs[-1], y) for y in ys]
    cells = [Text(80 + 128 * c, 686 - 20 * r, 10, f"r{r}c{c}") for r in range(3) for c in range(3)]
    result = _parse(build_pdf([Page(texts=cells, rules=rules)]))
    assert result.blocks and {b.kind for b in result.blocks} == {"paragraph"}
    assert all(b.table_id is None and b.table is None for b in result.blocks)
    text = " ".join(_texts(result))
    for r in range(3):
        for c in range(3):
            assert f"r{r}c{c}" in text
    assert "has_tables" not in result.capabilities


def test_known_limits_no_outline_and_no_scan__ING_331() -> None:
    pages = [
        Page(texts=[Text(72, 700, 18, "Heading From Size"), Text(72, 660, 12, BODY)]),
        Page(images=1),  # a scanned page: not read without the OCR extra
    ]
    result = _parse(build_pdf(pages))
    head = _block(result, "Heading From Size")
    body = _block(result, BODY)
    assert head.kind == "heading" and body.heading_path == ("Heading From Size",)
    assert body.heading_path_source == "heuristic"  # no outline: the heuristic (DAT-123)
    assert result.parse_status == "partial" and "no_text_layer_pages=1" in result.warnings
    assert all(b.page_start == 1 for b in result.blocks)


# --- DAT-003: Info and XMP -----------------------------------------------------------------------


def test_info_and_xmp_supply_title_author_dates__DAT_003() -> None:
    info = {
        "Title": "Quarterly Review",
        "Author": "Example Writer",
        "Subject": "Finance",
        "Keywords": "revenue, outlook",
        "Creator": "Example Editor",
        "Producer": "Example Producer",
        "CreationDate": "D:20240115103000Z",
        "ModDate": "D:20240201090000+01'00'",
    }
    xmp = xmp_packet(
        {"xmp:CreateDate": "2024-01-15T10:30:00Z", "xmp:ModifyDate": "2024-02-01T08:00:00Z"},
        title="Review in XMP",
        creators=["First Creator", "Second Creator"],
    )
    page = Page(texts=[Text(72, 700, 12, BODY)])
    both = _parse(build_pdf([page], info=info, xmp=xmp))
    assert both.title == "Quarterly Review"  # the Info title first (ING-170)
    assert both.author == "Example Writer"
    assert {(d.kind, d.raw_text, d.found_in) for d in both.date_candidates} == {
        ("embedded_created", "D:20240115103000Z", "CreationDate"),
        ("embedded_modified", "D:20240201090000+01'00'", "ModDate"),
        ("embedded_created", "2024-01-15T10:30:00Z", "xmp:CreateDate"),
        ("embedded_modified", "2024-02-01T08:00:00Z", "xmp:ModifyDate"),
    }
    for key, value in info.items():
        assert both.properties[key] == value, key
    assert both.properties["xmp:dc:title"] == "Review in XMP"
    assert both.properties["xmp:dc:creator"] == ["First Creator", "Second Creator"]
    # XMP alone supplies the title and author.
    xmp_only = _parse(build_pdf([page], xmp=xmp))
    assert xmp_only.title == "Review in XMP"
    assert xmp_only.author == "First Creator; Second Creator"
    assert {d.found_in for d in xmp_only.date_candidates} == {"xmp:CreateDate", "xmp:ModifyDate"}
    # Nothing supplied: null, not guessed.
    bare = _parse(build_pdf([page]))
    assert (bare.title, bare.author, bare.date_candidates) == (None, None, ())
    assert dict(bare.properties) == {}


def test_unreadable_xmp_leaves_its_fields_null_and_the_text_read__DAT_003() -> None:
    page = Page(texts=[Text(72, 700, 12, BODY)])
    broken = build_pdf([page], info={"Title": "Info Only"}, xmp="<x:xmpmeta><unclosed")
    result = _parse(broken)
    assert _texts(result) == [BODY]
    assert result.title == "Info Only" and result.author is None
    assert "xmp_unreadable" in result.warnings
    assert not any(k.startswith("xmp:") for k in result.properties)


def test_unlisted_metadata_error_is_not_swallowed__DAT_003(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pypdf

    def fail(*args: object, **kwargs: object) -> object:
        raise ZeroDivisionError("not a pypdf error")

    monkeypatch.setattr(pypdf, "PdfReader", fail)
    data = build_pdf([Page(texts=[Text(72, 700, 12, BODY)])], xmp=xmp_packet({}, title="T"))
    with pytest.raises(ZeroDivisionError):
        _parse(data)


def test_owner_password_only_pdf_is_read__ING_022(tmp_path: Path) -> None:
    """U11-F5, the parser's half: a PDF encrypted with an empty user password (an owner
    password only) opens and is read, revision 6 (AES-256) included."""
    pytest.importorskip("cryptography")  # pypdf needs it for AES; PDFium reads the text without it
    import pypdf

    plain = build_pdf(
        [Page(texts=[Text(72, 700, 12, BODY)])],
        info={"Title": "Locked Title"},
        xmp=xmp_packet({}, title="Locked XMP"),
    )
    for algorithm, revision in (("RC4-128", 3), ("AES-256", 6)):
        writer = pypdf.PdfWriter(clone_from=io.BytesIO(plain))
        writer.encrypt(user_password="", owner_password="owner-secret", algorithm=algorithm)
        out = io.BytesIO()
        writer.write(out)
        data = out.getvalue()
        assert re.search(rb"/R\s+%d\b" % revision, data), algorithm
        result = _parse(data)
        assert _texts(result) == [BODY], algorithm
        assert result.title == "Locked Title", algorithm
        assert result.properties["xmp:dc:title"] == "Locked XMP", algorithm


def test_parser_module_imports_its_libraries_only_inside_parse__ING_103() -> None:
    """The parent imports the module for its name and version; PDFium and pypdf load only in
    the parse child, inside `parse` (ING-103; plan, Task 15's note)."""
    tree = ast.parse(Path(pdf_module.__file__).read_text(encoding="utf-8"))
    top: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            top.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top.add(node.module.split(".")[0])
    assert top, "the scan found no import at all"
    assert not top & {"pypdfium2", "pypdf", "ctypes"}, top
    parser = parser_for("pdf", ParseOptions())
    # The library's version is part of the parser's (U16-F8): a PDFium update that reads text
    # otherwise marks every PDF's version stale (ING-105, ING-045).
    # The revision is 2: FB-U16c reads lines in the direction the text runs (U16-R2).
    assert (parser.name, parser.version) == ("pdf", f"2+{importlib.metadata.version('pypdfium2')}")


# --- ING-103: hostile input ----------------------------------------------------------------------


def test_malformed_pdf_is_a_parse_failure__ING_103(tmp_path: Path) -> None:
    good = build_pdf([Page(texts=[Text(72, 700, 12, BODY)])])
    runner = InlineParseRunner()
    for name, data in (
        ("truncated.pdf", truncated(good)),
        ("broken-xref.pdf", broken_xref(good)),
        ("header-only.pdf", b"%PDF-1.7\n"),
    ):
        # The parser itself raises; the parse boundary turns it into ING_PARSE_FAILED.
        with pytest.raises(Exception) as raised:
            parser_for("pdf", ParseOptions()).parse(data, ParseOptions())
        assert not isinstance(raised.value, RagError), name
        path = tmp_path / name
        path.write_bytes(data)
        with pytest.raises(RagError) as exc:
            runner.parse("pdf", path, ParseOptions())
        assert exc.value.code == "ING_PARSE_FAILED", name
        assert exc.value.detail["cause"] == "exception", name
    (tmp_path / "good.pdf").write_bytes(good)
    assert _texts(runner.parse("pdf", tmp_path / "good.pdf", ParseOptions())) == [BODY]


@pytest.mark.slow
def test_malformed_pdf_fails_in_the_parse_child_and_the_next_parses__ING_103(
    tmp_path: Path,
) -> None:
    """Through the real pool: the child, isolated (`-I`, scrubbed environment), loads PDFium,
    answers the damaged file with ING_PARSE_FAILED, and the next document parses."""
    good = build_pdf([Page(texts=[Text(72, 700, 12, BODY)])])
    (tmp_path / "bad.pdf").write_bytes(truncated(good))
    (tmp_path / "good.pdf").write_bytes(good)
    work = tmp_path / "work"
    work.mkdir()
    with ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=work) as pool:
        with pytest.raises(RagError) as exc:
            pool.parse("pdf", tmp_path / "bad.pdf", ParseOptions())
        assert exc.value.code == "ING_PARSE_FAILED"
        assert exc.value.detail["exception"] == "PdfiumError"
        result = pool.parse("pdf", tmp_path / "good.pdf", ParseOptions())
    assert _texts(result) == [BODY] and result.blocks[0].regions


# --- FB-U16b: rotated and offset pages (U16-F1) --------------------------------------------------

# (rotation, the media box's lower-left corner): turned pages, boxes away from the origin, both.
TURNED = [
    (90, (0.0, 0.0)),
    (180, (0.0, 0.0)),
    (270, (0.0, 0.0)),
    (0, (0.0, 792.0)),
    (0, (-40.0, 25.0)),
    (90, (-50.0, 300.0)),
    (270, (100.0, -200.0)),
]


def _boxes(result: ParseResult) -> list[tuple[float, ...]]:
    return [
        (r.x0, r.y0, r.x1, r.y1, r.page_width, r.page_height)
        for b in result.blocks
        for r in b.regions
    ]


def _inside_its_page(result: ParseResult) -> None:
    for block in result.blocks:
        for r in block.regions:
            assert r.page_width is not None and r.page_height is not None
            assert 0 <= r.x0 <= r.x1 <= r.page_width, (block.text, r)
            assert 0 <= r.y0 <= r.y1 <= r.page_height, (block.text, r)


def test_rotated_and_offset_pages_read_as_upright__ING_114__ING_112() -> None:
    """A page turned by `/Rotate`, or whose box does not start at `0 0`, reads as the upright
    page a viewer shows: its lines join into the same paragraph, its regions are the same boxes
    in the displayed page's frame (inside the stated page size), a repeated mid-page line is kept
    and a running header is dropped (U16-F1)."""
    runs = [
        *text_lines(["first line here", "second line"], top=700),
        Text(72, 400, 12, f"A later paragraph {BODY}"),
    ]
    upright = _parse(build_pdf([Page(texts=runs)]))
    assert _texts(upright) == ["first line here second line", f"A later paragraph {BODY}"]
    for rotate, origin in TURNED:
        turned = _parse(build_pdf([Page(texts=runs, rotate=rotate, origin=origin)]))
        case = (rotate, origin)
        assert _texts(turned) == _texts(upright), case
        assert [len(b.regions) for b in turned.blocks] == [2, 1], case
        for got, want in zip(_boxes(turned), _boxes(upright), strict=True):
            assert got == pytest.approx(want, abs=0.5), case
        assert {(r.page_width, r.page_height) for b in turned.blocks for r in b.regions} == {
            (PAGE_WIDTH, PAGE_HEIGHT)
        }, case
        _inside_its_page(turned)

    # Running headers: the zones are the displayed page's top and bottom 8 %.
    def page(i: int, rotate: int, origin: tuple[float, float]) -> Page:
        texts = [
            Text(72, 700, 12, f"Body text of page number {i} {BODY}"),
            Text(72, 400, 12, "Repeated mid-page note"),
        ]
        if i < 6:  # 6 of 8 pages
            texts += [Text(72, 760, 10, "Annual Report Header"), Text(72, 30, 10, "Confidential")]
        return Page(texts=texts, rotate=rotate, origin=origin)

    for rotate, origin in TURNED:
        result = _parse(build_pdf([page(i, rotate, origin) for i in range(8)]))
        text = "\n".join(_texts(result))
        case = (rotate, origin)
        assert text.count("Repeated mid-page note") == 8, case
        assert "Annual Report Header" not in text and "Confidential" not in text, case
        assert text.count("Body text of page number") == 8, case
        _inside_its_page(result)


def test_text_outside_the_page_box_keeps_its_region_on_the_page__ING_112() -> None:
    """A line drawn partly outside the page box (the crop of a viewer) still gives a region inside
    the stated page size."""
    runs = [Text(560, 785, 12, "edge words run off the page"), Text(72, 400, 12, BODY)]
    for rotate, origin in [(0, (0.0, 0.0)), *TURNED]:
        result = _parse(build_pdf([Page(texts=runs, rotate=rotate, origin=origin)]))
        assert "edge words run off the page" in "\n".join(_texts(result)), (rotate, origin)
        _inside_its_page(result)


def test_outline_positions_on_rotated_and_offset_pages__ING_114() -> None:
    """An outline destination's position is read in the displayed page's frame too: a block
    below an entry's top takes the entry's path, one above it the path before."""
    for rotate, origin in [(0, (0.0, 0.0)), *TURNED]:
        texts = [
            Text(72, 600, 12, "Above the section destination"),
            Text(72, 300, 12, "Below the section destination"),
            Text(72, 120, 12, "Below the fit rectangle"),
        ]
        children = [Outline("Section", 0, 400.0), Outline("Part", 0, 200.0, view="FitR")]
        want = {
            "Above the section destination": ("Chapter",),
            "Below the section destination": ("Chapter", "Section"),
            "Below the fit rectangle": ("Chapter", "Part"),
        }
        if rotate % 180 == 0:  # `/FitH` gives a top only where the page's top is a user top
            texts.append(Text(72, 500, 12, "Below the fit width"))
            children.insert(0, Outline("Width", 0, 550.0, view="FitH"))
            want["Below the fit width"] = ("Chapter", "Width")
        pages = [Page(texts=texts, rotate=rotate, origin=origin)]
        outline = [Outline("Chapter", 0, None, tuple(children))]
        result = _parse(build_pdf(pages, outline=outline))
        assert {b.text: b.heading_path for b in result.blocks} == want, (rotate, origin)


# --- FB-U16b: columns and running headers in the body (U16-F5 (a), (b)) ---------------------------


def test_a_line_that_moves_up_starts_a_new_paragraph__ING_114() -> None:
    """ING-114 (1) joins a line only when it is lower on the page than the one before; the top
    of a second column, above the first column's last line, starts a new paragraph (U16-F5 a)."""
    left = text_lines(["left column one", "left column two", "left column three"], top=700)
    right = [Text(320, t.y, t.size, t.text.replace("left", "right")) for t in left]
    result = _parse(build_pdf([Page(texts=[*left, *right])]))
    assert _texts(result) == [
        "left column one left column two left column three",
        "right column one right column two right column three",
    ]


def test_running_header_text_in_the_body_is_kept__ING_114() -> None:
    """A running header's text is dropped only where it stands in a zone: the same words in the
    body of the same pages stay (U16-F5 b)."""
    pages = [
        Page(
            texts=[
                Text(72, 760, 10, "Annual Report Header"),
                Text(72, 700, 12, f"Body text of page number {i} {BODY}"),
                Text(72, 400, 12, "Annual Report Header"),
            ]
        )
        for i in range(8)
    ]
    text = "\n".join(_texts(_parse(build_pdf(pages))))
    assert text.count("Annual Report Header") == 8
    assert text.count("Body text of page number") == 8


# --- FB-U16b: XMP with a filter pypdf cannot decode (U16-F7) ------------------------------------


def test_xmp_with_unsupported_filter_is_unreadable__DAT_003() -> None:
    page = Page(texts=[Text(72, 700, 12, "Readable body text")])
    good = build_pdf([page], info={"Title": "Info Title"}, xmp=xmp_packet({}, title="X"))
    assert good.count(b"/Subtype /XML") == 1
    data = good.replace(b"/Subtype /XML", b"/Filter /XYZQ")  # same length: offsets hold
    result = _parse(data)
    assert _texts(result) == ["Readable body text"]
    assert result.title == "Info Title"
    assert "xmp_unreadable" in result.warnings
    assert not any(k.startswith("xmp:") for k in result.properties)


def test_unlisted_not_implemented_error_is_not_swallowed__DAT_003(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only `pypdf`'s own "not supported" errors mean an unreadable packet; another
    `NotImplementedError` propagates."""
    import pypdf

    def fail(*args: object, **kwargs: object) -> object:
        raise NotImplementedError("a method nobody wrote")

    monkeypatch.setattr(pypdf, "PdfReader", fail)
    data = build_pdf([Page(texts=[Text(72, 700, 12, BODY)])], xmp=xmp_packet({}, title="T"))
    with pytest.raises(NotImplementedError):
        _parse(data)


# --- FB-U16b: a password PDFium needs (revision 6 included) --------------------------------------


def _encrypted(plain: bytes, user: str, algorithm: str) -> bytes:
    import pypdf

    writer = pypdf.PdfWriter(clone_from=io.BytesIO(plain))
    writer.encrypt(user_password=user, owner_password="owner-secret", algorithm=algorithm)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_user_password_pdf_is_file_encrypted__ING_022(tmp_path: Path) -> None:
    """A PDF PDFium cannot open without a user password raises `ING_FILE_ENCRYPTED`, which the
    run records as skipped `encrypted` (ING-022); revision 6 (AES-256) reaches the parser since
    sniffing cannot check it. A damaged file is still a parse failure."""
    pytest.importorskip("cryptography")  # pypdf needs it to write AES
    plain = build_pdf([Page(texts=[Text(72, 700, 12, BODY)])])
    for algorithm, revision in (("AES-256", 6), ("RC4-128", 3)):
        data = _encrypted(plain, "user-secret", algorithm)
        assert re.search(rb"/R\s+%d\b" % revision, data), algorithm
        with pytest.raises(RagError) as caught:
            parser_for("pdf", ParseOptions()).parse(data, ParseOptions())
        assert caught.value.code == "ING_FILE_ENCRYPTED", algorithm
        path = tmp_path / f"{revision}.pdf"
        path.write_bytes(data)
        with pytest.raises(RagError) as inline:
            InlineParseRunner().parse("pdf", path, ParseOptions())
        assert inline.value.code == "ING_FILE_ENCRYPTED", algorithm
        assert inline.value.detail == {
            "format_id": "pdf",
            "cause": "password_required",
            "exception": "RagError",
        }
    with pytest.raises(Exception) as damaged:
        parser_for("pdf", ParseOptions()).parse(truncated(plain), ParseOptions())
    assert not isinstance(damaged.value, RagError)


@pytest.mark.slow
def test_revision_6_pdfs_through_the_parse_child__ING_022__ING_103(tmp_path: Path) -> None:
    """Through the real pool: a revision 6 PDF with a user password ends `ING_FILE_ENCRYPTED`
    (the code crosses the child boundary with its cause); one with an owner password only
    parses."""
    pytest.importorskip("cryptography")
    plain = build_pdf([Page(texts=[Text(72, 700, 12, BODY)])], info={"Title": "Locked Title"})
    (tmp_path / "user.pdf").write_bytes(_encrypted(plain, "user-secret", "AES-256"))
    (tmp_path / "owner.pdf").write_bytes(_encrypted(plain, "", "AES-256"))
    work = tmp_path / "work"
    work.mkdir()
    with ParsePool(workers=1, timeout_s=PARSE_GENEROUS_TIMEOUT_S, work_dir=work) as pool:
        with pytest.raises(RagError) as exc:
            pool.parse("pdf", tmp_path / "user.pdf", ParseOptions())
        assert exc.value.code == "ING_FILE_ENCRYPTED"
        assert exc.value.detail == {
            "format_id": "pdf",
            "cause": "password_required",
            "exception": "RagError",
        }
        result = pool.parse("pdf", tmp_path / "owner.pdf", ParseOptions())
    assert _texts(result) == [BODY] and result.title == "Locked Title"


# --- FB-U16c: lines in the direction the text runs (U16-R2) ---------------------------------------


def _edited(data: bytes, edit: Callable[[Any], None]) -> bytes:
    """`data` rewritten by `pypdf` with `edit` applied to every page (outline and all kept)."""
    import pypdf

    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(data)))
    for page in writer.pages:
        edit(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _turned_after(data: bytes, rotate: int) -> bytes:
    """`data` with `/Rotate` set after the page was drawn (`pypdf`'s `page.rotate`, as a viewer's
    rotate command saves it): the content stays upright in user space, so on the displayed page
    the text runs along a side."""
    return _edited(data, lambda page: page.rotate(rotate))


def _line_regions(result: ParseResult) -> dict[str, tuple[float, ...]]:
    """Each line's text (its region's range of its block's text) and its region's box and page
    size."""
    return {
        block.text[r.char_start : r.char_end]: (r.x0, r.y0, r.x1, r.y1, r.page_width, r.page_height)
        for block in result.blocks
        for r in block.regions
    }


def _shown(box: tuple[float, ...], rotate: int) -> tuple[float, ...]:
    """A user-space box of a `PAGE_WIDTH` x `PAGE_HEIGHT` box at `0 0`, as the page turned
    clockwise by `rotate` displays it."""
    x0, y0, x1, y1 = box
    w, h = PAGE_WIDTH, PAGE_HEIGHT
    return {
        0: (x0, y0, x1, y1),
        90: (y0, w - x1, y1, w - x0),
        180: (w - x1, h - y1, w - x0, h - y0),
        270: (h - y1, x0, h - y0, x1),
    }[rotate]


def test_sideways_text_on_a_rotated_page_keeps_its_lines__ING_114() -> None:
    """Lines form in the direction the text runs, taken from the characters' own baseline, not
    from `/Rotate` (U16-R2): a page drawn upright and then turned by `/Rotate` (the review's
    `page.rotate(90)` probe) reads as the upright page, with its regions in the displayed page's
    frame; its running header is dropped and its outline positions hold."""
    runs = [
        *text_lines(["first line here", "second line"], top=700),
        Text(72, 400, 12, "Searchable paragraph words"),
    ]
    plain = build_pdf([Page(texts=runs)])
    upright = _parse(plain)
    assert _texts(upright) == ["first line here second line", "Searchable paragraph words"]
    want = _line_regions(upright)
    assert sorted(want) == sorted(["first line here", "second line", "Searchable paragraph words"])
    for rotate in (90, 180, 270):
        turned = _parse(_turned_after(plain, rotate))
        # Every line whole, and the paragraph's own line one block. Whether the first two lines
        # join depends on the order PDFium gives them (ING-114 (7)): on a page turned 90 degrees
        # it gives the lower line first, which moves up to the next and so starts a block.
        assert "Searchable paragraph words" in _texts(turned), rotate
        got = _line_regions(turned)
        assert sorted(got) == sorted(want), rotate
        size = (PAGE_HEIGHT, PAGE_WIDTH) if rotate % 180 else (PAGE_WIDTH, PAGE_HEIGHT)
        for line, region in got.items():
            box = want[line]
            assert region[:4] == pytest.approx(_shown(box[:4], rotate), abs=0.5), (rotate, line)
            assert region[4:] == size, (rotate, line)
        _inside_its_page(turned)

    # The zones are the top and bottom of the page as its text reads.
    # "Repeated upper note" is in the top 8 % of the displayed page's height (612 pt) but not of
    # the page as its text reads (792 pt): it stays.
    def page(i: int) -> Page:
        texts = [
            Text(72, 700, 12, f"Body text of page number {i} {BODY}"),
            Text(72, 400, 12, "Repeated mid-page note"),
            Text(72, 600, 12, "Repeated upper note"),
        ]
        if i < 6:  # 6 of 8 pages
            texts += [Text(72, 760, 10, "Annual Report Header"), Text(72, 30, 10, "Confidential")]
        return Page(texts=texts)

    for rotate in (90, 270):
        result = _parse(_turned_after(build_pdf([page(i) for i in range(8)]), rotate))
        text = "\n".join(_texts(result))
        assert text.count("Repeated mid-page note") == 8, rotate
        assert text.count("Repeated upper note") == 8, rotate
        assert "Annual Report Header" not in text and "Confidential" not in text, rotate
        assert text.count("Body text of page number") == 8, rotate

    # Outline destinations are read in the frame the text reads in.
    texts = [
        Text(72, 600, 12, "Above the section destination"),
        Text(72, 300, 12, "Below the section destination"),
    ]
    outline = [Outline("Chapter", 0, None, (Outline("Section", 0, 400.0),))]
    want_paths = {
        "Above the section destination": ("Chapter",),
        "Below the section destination": ("Chapter", "Section"),
    }
    marked = build_pdf([Page(texts=texts)], outline=outline)
    for rotate in (0, 90, 270):
        result = _parse(_turned_after(marked, rotate) if rotate else marked)
        assert {b.text: b.heading_path for b in result.blocks} == want_paths, rotate


def test_text_turned_on_an_upright_page_keeps_its_lines__ING_114() -> None:
    """Text set sideways or upside down on an upright page (a turned table, a spine label) forms
    its own lines in its own direction; lines of different directions never join."""
    texts = [
        Text(72, 700, 12, "Upright body text of the page"),
        Text(500, 100, 12, "Sideways caption going up", angle=90),
        Text(514, 100, 12, "and its second line", angle=90),
        Text(100, 600, 12, "Sideways label going down", angle=270),
        Text(400, 300, 12, "Upside down words", angle=180),
    ]
    result = _parse(build_pdf([Page(texts=texts)]))
    assert sorted(_texts(result)) == sorted(
        [
            "Upright body text of the page",
            "Sideways caption going up and its second line",
            "Sideways label going down",
            "Upside down words",
        ]
    )
    _inside_its_page(result)
    caption = _block(result, "Sideways caption")
    assert len(caption.regions) == 2
    for region in caption.regions:  # a line going up is a tall, narrow box on the page
        assert region.y1 - region.y0 > 3 * (region.x1 - region.x0), region

    # A sideways line right after an upright one in content order, placed so that in its own
    # frame its box's middle lies in the upright line's vertical range and its bottom just below
    # it: it neither continues the upright line nor joins its paragraph.
    beside = [
        Text(72, 400, 12, "Upright words here"),
        Text(216, 100, 12, "Sideways tag", angle=90),
    ]
    assert _texts(_parse(build_pdf([Page(texts=beside)]))) == ["Upright words here", "Sideways tag"]


def test_crop_box_inverted_box_and_odd_rotations_read_as_upright__ING_114__ING_112() -> None:
    """The remaining U16-F1 cases: a CropBox inside the media box (regions relative to it, its
    size the page's), an inverted MediaBox, and a `/Rotate` that is not 0 to 270 (PDFium reduces
    450 to 90, -90 to 270 and 45 to 0); each reads as the upright page."""
    from pypdf.generic import ArrayObject, NameObject, NumberObject

    runs = [*text_lines(["first line here", "second line"], top=700), Text(72, 400, 12, BODY)]
    upright = _parse(build_pdf([Page(texts=runs)]))

    def numbers(*values: int) -> ArrayObject:
        return ArrayObject([NumberObject(v) for v in values])

    def crop(page: Any) -> None:
        page[NameObject("/CropBox")] = numbers(50, 100, 562, 742)

    cropped = _parse(_edited(build_pdf([Page(texts=runs)]), crop))
    assert _texts(cropped) == _texts(upright)
    for got, want in zip(_boxes(cropped), _boxes(upright), strict=True):
        shifted = (want[0] - 50, want[1] - 100, want[2] - 50, want[3] - 100, 512.0, 642.0)
        assert got == pytest.approx(shifted, abs=0.5)

    def crop_turned(page: Any) -> None:  # the user-space box is 792 x 612 on a page turned 90
        page[NameObject("/CropBox")] = numbers(100, 50, 742, 562)

    turned_crop = _parse(_edited(build_pdf([Page(texts=runs, rotate=90)]), crop_turned))
    assert _texts(turned_crop) == _texts(upright)
    assert {(r.page_width, r.page_height) for b in turned_crop.blocks for r in b.regions} == {
        (512.0, 642.0)
    }
    _inside_its_page(turned_crop)

    def invert(page: Any) -> None:
        page[NameObject("/MediaBox")] = numbers(612, 792, 0, 0)

    def same_boxes(result: ParseResult, case: object) -> None:
        got, want = _boxes(result), _boxes(upright)
        assert len(got) == len(want), case
        for g, w in zip(got, want, strict=True):
            assert g == pytest.approx(w, abs=0.5), case

    inverted = _parse(_edited(build_pdf([Page(texts=runs)]), invert))
    same_boxes(inverted, "inverted")
    for drawn, stated in ((90, 450), (270, -90), (0, 45)):

        def rotate(page: Any, stated: int = stated) -> None:
            page[NameObject("/Rotate")] = NumberObject(stated)

        odd = _parse(_edited(build_pdf([Page(texts=runs, rotate=drawn)]), rotate))
        assert _texts(odd) == _texts(upright), stated
        same_boxes(odd, stated)


def test_a_change_of_direction_ends_the_line__ING_114() -> None:
    """A character whose baseline runs another way starts a new line even when PDFium generates
    no break before it and its box, read in its own frame, lies in the open line's height. PDFium
    breaks every such case the builder can draw, so this feeds `_read_lines` a character stream
    directly (a fake of the four PDFium calls it makes): two upright characters, then one turned
    90 degrees counter-clockwise (PDFium's angle 3/2 pi, measured clockwise)."""
    import math
    from types import SimpleNamespace

    # (code, user-space loose box, PDFium angle)
    stream = [
        (ord("a"), (72.0, 397.0, 79.0, 411.0), 0.0),
        (ord("b"), (79.0, 397.0, 86.0, 411.0), 0.0),
        (ord("c"), (205.0, 100.0, 219.0, 107.0), 1.5 * math.pi),  # 393 to 407 in its frame
    ]

    def box(_page: object, index: int, rect: SimpleNamespace) -> int:
        rect.left, rect.bottom, rect.right, rect.top = stream[index][1]
        return 1

    raw = SimpleNamespace(
        FS_RECTF=SimpleNamespace,
        FPDFText_GetUnicode=lambda _p, i: stream[i][0],
        FPDFText_IsGenerated=lambda _p, i: 0,
        FPDFText_IsHyphen=lambda _p, i: 0,
        FPDFText_GetLooseCharBox=box,
        FPDFText_GetCharAngle=lambda _p, i: stream[i][2],
        FPDFText_GetFontSize=lambda _p, i: 12.0,
    )
    textpage = SimpleNamespace(count_chars=lambda: len(stream))
    frame = pdf_module._Frame(0.0, 0.0, PAGE_WIDTH, PAGE_HEIGHT, 0)
    lines, chars, reading = pdf_module._read_lines(
        textpage, raw, SimpleNamespace(byref=lambda x: x), frame
    )
    assert [(line.text, line.frame.rotation) for line in lines] == [("ab", 0), ("c", 90)]
    assert chars == 3 and reading.rotation == 0


def _fake_lines(
    stream: list[tuple[int, tuple[float, float, float, float], float]], rotation: int
) -> tuple[list[Any], int, Any]:
    """`_read_lines` over a fake of the PDFium calls it makes, for a page displayed turned by
    `rotation`: each entry is (code, user-space loose box, PDFium angle)."""
    from types import SimpleNamespace

    def box(_page: object, index: int, rect: SimpleNamespace) -> int:
        rect.left, rect.bottom, rect.right, rect.top = stream[index][1]
        return 1

    raw = SimpleNamespace(
        FS_RECTF=SimpleNamespace,
        FPDFText_GetUnicode=lambda _p, i: stream[i][0],
        FPDFText_IsGenerated=lambda _p, i: 0,
        FPDFText_IsHyphen=lambda _p, i: 0,
        FPDFText_GetLooseCharBox=box,
        FPDFText_GetCharAngle=lambda _p, i: stream[i][2],
        FPDFText_GetFontSize=lambda _p, i: 12.0,
    )
    textpage = SimpleNamespace(count_chars=lambda: len(stream))
    frame = pdf_module._Frame(0.0, 0.0, PAGE_WIDTH, PAGE_HEIGHT, rotation)
    return pdf_module._read_lines(textpage, raw, SimpleNamespace(byref=lambda x: x), frame)


def test_reading_frame_ties_and_missing_angles_take_the_displayed_frame__ING_114() -> None:
    """Two rules of the reading frame (module docstring, U16-S6 faults Fo and Fp): when two
    directions carry equally many of a page's characters, the page's reading frame is the
    displayed frame's when it is one of them, not the smaller turn; and a character whose angle
    PDFium cannot give (a negative angle) is read in the displayed frame, not the unturned page."""
    import math

    # On a page displayed turned 90 degrees: one upright character, one turned 90 degrees.
    tie = [
        (ord("a"), (72.0, 397.0, 79.0, 411.0), 0.0),
        (ord("b"), (300.0, 100.0, 314.0, 107.0), 1.5 * math.pi),
    ]
    _, chars, reading = _fake_lines(tie, 90)
    assert chars == 2 and reading.rotation == 90
    # The same page, one character with no angle: its line is in the displayed frame.
    unknown = [(ord("c"), (72.0, 397.0, 79.0, 411.0), -1.0)]
    lines, chars, reading = _fake_lines(unknown, 90)
    assert [(line.text, line.frame.rotation) for line in lines] == [("c", 90)]
    assert chars == 1 and reading.rotation == 90
