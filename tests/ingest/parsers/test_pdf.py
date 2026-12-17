"""The base PDF parser (M1 P2 Task 17; spec 03 ING-112, ING-114, ING-115, ING-146, ING-153,
ING-331, ING-103; spec 01 DAT-003, DAT-102, DAT-122, DAT-123, section 7.2's PDF rows).

Every fixture is written by `tests/support/pdf_builder.py` at test time. Helvetica's loose line
box (PDFium's ascent and descent) is about 1.12 times the font size, so at 12 pt a line is about
13.4 pt high and ING-114's join limit is about 20.1 pt of advance from one line to the next.
"""

from __future__ import annotations

import ast
import io
import re
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, from_json, to_json
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parse_pool import InlineParseRunner, ParsePool
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.ingest.parsers import pdf as pdf_module
from retrellysrag.model.errors import RagError
from tests.support.pdf_builder import (
    Outline,
    Page,
    Text,
    broken_xref,
    build_pdf,
    text_lines,
    truncated,
    xmp_packet,
)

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
    assert (parser.name, parser.version) == ("pdf", "1")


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
    with ParsePool(workers=1, timeout_s=60.0, work_dir=work) as pool:
        with pytest.raises(RagError) as exc:
            pool.parse("pdf", tmp_path / "bad.pdf", ParseOptions())
        assert exc.value.code == "ING_PARSE_FAILED"
        assert exc.value.detail["exception"] == "PdfiumError"
        result = pool.parse("pdf", tmp_path / "good.pdf", ParseOptions())
    assert _texts(result) == [BODY] and result.blocks[0].regions
