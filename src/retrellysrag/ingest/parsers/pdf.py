"""The base PDF parser: the text layer through `pypdfium2`, XMP through `pypdf` (spec 03
section 8.3, ING-112, ING-114, ING-115, ING-146, ING-153, ING-331; spec 01 section 7.2's "PDF,
text layer" row, DAT-003, DAT-102, DAT-122, DAT-123).

Both libraries are imported inside `parse`, which runs only in a parse child (ING-103).

**Lines.** Each page's characters are read from PDFium's text page in content order (ING-114
(7)): a line ends at a line break PDFium generates, or where a character's box sits outside the
current line's vertical range (PDFium joins a hyphenated line to the next without a break, and
marks the hyphen; the hyphen is kept as `-` here so that rule (2) decides). A line's box is the
union of its characters' loose boxes (font ascent to descent), in PDFium's page coordinates:
origin bottom-left, unit `pt`, never converted (ING-112). Its font size is the largest of its
characters'. Characters PDFium generates (spaces, breaks) have no box and no size.

**Pages without a text layer** (ING-115). A page with fewer than `ingest.ocr.min_chars_per_page`
(20 `[CAL]`) characters, white space not counted, and at least one image object has no text
layer: its few characters are not read. With any such page the warning
`no_text_layer_pages=<n>` gives the count; `parse_status` is `no_text` when nothing was read at
all and `partial` otherwise (ING-153, DAT-122). No OCR runs in the base install.

**Running headers and footers** (ING-114 (3), `ingest.pdf.strip_running_headers`, default on).
A line counts as in the top or bottom 8 % `[CAL]` of its page when its box's vertical middle is.
A text (white space collapsed) found there on at least 60 % `[CAL]` of the document's pages,
counted once a page, is dropped from every page where it is in either zone, when the document
has at least 5 pages `[CAL]`.

**Paragraphs** (ING-114 (1), (2)). Consecutive lines of one page join while the next line's box
starts lower on the page than the previous one's by less than 1.5 `[CAL]` times the previous
line's height (the advance from line to line; a line that moves up, as a new column does, starts
a new block), and while both lines are of one kind (body text, or headings of one level) and take
one heading path. Joined lines are separated by one space, except that a line ending in a
hyphen (`-`, U+2010 or a soft hyphen) before a lowercase letter joins without the hyphen. Each
line is one region of its block, with the range of the block's text it covers.

**Heading paths.** With an outline (ING-114 (4)), a block takes the path of the last outline
entry at or before it: entries in page order, and on one page by their destination's top
(`/XYZ` with a top, `/FitH`, `/FitBH`, `/FitR`), whether given as `/Dest` or by a `/GoTo`
action; an entry with no top on its page comes before every block of that page. A block is
after an entry on its page when its first line's bottom is not above the entry's top. The path
is the entry's title after the titles of its ancestors.
Outline paths are the format's structure: no `heading` blocks, and `heading_path_source` null.
A block before every entry has no path. Without an outline (ING-114 (5), (6); ING-331), the body
size is the font size (to 0.1 pt) carrying the most characters, the smaller on a tie; a line
whose size is at least `ingest.pdf.heading_size_ratio` (1.15 `[CAL]`) times the body size, of at
most 120 `[CAL]` characters and not ending in `.`, is a `heading`. Levels follow the distinct
heading sizes, largest first, at most four `[CAL]`: every smaller size is level 4. A heading's
path holds the headings above it of a smaller level and itself; a paragraph's holds the
headings above it. Every block with a heuristic path is marked `heading_path_source =
heuristic` (DAT-123); a block before the first heading has none.

**Tables** are read as paragraphs: no grid, no `table` block (ING-146).

**Pages** are 1-based physical indexes; a page's printed label (`/PageLabels`), when PDFium
gives one, is `page_label` (DAT-102). `page_count` is the document's page count.

**Metadata** (DAT-003). PDFium reads the Info dictionary (Title, Author, Subject, Keywords,
Creator, Producer, CreationDate, ModDate); each non-empty value is a property under its key.
`pypdf` reads the XMP packet's `dc:title`, `dc:creator`, `dc:description`, `dc:subject`,
`pdf:Keywords`, `pdf:Producer`, `xmp:CreatorTool`, `xmp:CreateDate` and `xmp:ModifyDate` from
every `rdf:Description`, each a property `xmp:<qualified name>` (a list for an `rdf:Seq` or
`rdf:Bag`). Title: the Info title, else `dc:title`. Author: the Info author, else the
`dc:creator` names joined by `; `. Dates: Info `CreationDate` and XMP `xmp:CreateDate` are
`embedded_created`, `ModDate` and `xmp:ModifyDate` `embedded_modified`, each with its text as
found and the key it was found in (spec 03 section 10.1). A value that is absent or blank is
null; nothing is guessed.

**Errors.** A file PDFium cannot open (truncated, a broken cross-reference table it cannot
repair, a password it needs) raises its `PdfiumError`, which the parse boundary makes that
document's `ING_PARSE_FAILED`, not retried (ING-103). An XMP packet `pypdf` cannot read
(`pypdf.errors.PyPdfError`, or its `DependencyError` for a cipher it has no library for) leaves
the XMP fields null with the warning `xmp_unreadable`; the text and the Info fields stand. Any
other error propagates.
"""

from __future__ import annotations

import io
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, Region
from retrellysrag.ingest.formats import FORMATS, ParseOptions

__all__ = ["PdfParser", "create_parser"]

STRIP_KEY = "ingest.pdf.strip_running_headers"
RATIO_KEY = "ingest.pdf.heading_size_ratio"
MIN_CHARS_KEY = "ingest.ocr.min_chars_per_page"

RATIO_DEFAULT = 1.15  # [CAL] ING-114 (5)
MIN_CHARS_DEFAULT = 20  # [CAL] ING-115
JOIN_GAP_LINES = 1.5  # [CAL] ING-114 (1): line heights
RUNNING_ZONE = 0.08  # [CAL] ING-114 (3): top or bottom share of the page
RUNNING_SHARE = 0.6  # [CAL] ING-114 (3): share of pages
RUNNING_MIN_PAGES = 5  # [CAL] ING-114 (3)
HEADING_MAX_CHARS = 120  # [CAL] ING-114 (5)
HEADING_LEVELS = 4  # [CAL] ING-114 (5)

_HYPHENS = ("-", "‐", "­")
_INFO_DATES = {"CreationDate": "embedded_created", "ModDate": "embedded_modified"}
_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
_XMP_FIELDS = (  # (qualified name, namespace, local name)
    ("dc:title", "http://purl.org/dc/elements/1.1/", "title"),
    ("dc:creator", "http://purl.org/dc/elements/1.1/", "creator"),
    ("dc:description", "http://purl.org/dc/elements/1.1/", "description"),
    ("dc:subject", "http://purl.org/dc/elements/1.1/", "subject"),
    ("pdf:Keywords", "http://ns.adobe.com/pdf/1.3/", "Keywords"),
    ("pdf:Producer", "http://ns.adobe.com/pdf/1.3/", "Producer"),
    ("xmp:CreatorTool", "http://ns.adobe.com/xap/1.0/", "CreatorTool"),
    ("xmp:CreateDate", "http://ns.adobe.com/xap/1.0/", "CreateDate"),
    ("xmp:ModifyDate", "http://ns.adobe.com/xap/1.0/", "ModifyDate"),
)
_XMP_DATES = {"xmp:CreateDate": "embedded_created", "xmp:ModifyDate": "embedded_modified"}


# --- settings ------------------------------------------------------------------------------------


def _bool(options: ParseOptions, key: str, default: bool) -> bool:
    value = options.get(key, default)
    return value if isinstance(value, bool) else default


def _number(options: ParseOptions, key: str, default: float) -> float:
    value = options.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return default
    return float(value)


# --- reading the pages ---------------------------------------------------------------------------


@dataclass
class _Line:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float  # the largest font size of its characters, to 0.1 pt
    sizes: Counter[float]  # characters per font size, white space not counted

    @property
    def height(self) -> float:
        return self.y1 - self.y0


@dataclass
class _Page:
    number: int  # 1-based
    label: str | None
    width: float
    height: float
    lines: list[_Line]
    no_text_layer: bool = False  # ING-115


@dataclass
class _Building:
    chars: list[str] = field(default_factory=list)
    boxes: list[tuple[float, float, float, float]] = field(default_factory=list)
    sizes: Counter[float] = field(default_factory=Counter)
    low: float = float("inf")  # the vertical range of the boxes so far
    high: float = float("-inf")

    def add(self, ch: str, box: tuple[float, float, float, float] | None, size: float) -> None:
        self.chars.append(ch)
        if box is not None and not ch.isspace():
            self.boxes.append(box)
            self.sizes[round(size, 1)] += 1
            self.low = min(self.low, box[1])
            self.high = max(self.high, box[3])

    def finish(self) -> _Line | None:
        raw = "".join(self.chars)
        # Pair the UTF-16 surrogates PDFium can give for one character; a lone one is U+FFFD.
        text = raw.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").strip()
        if not text or not self.boxes:
            return None
        return _Line(
            text=text,
            x0=min(b[0] for b in self.boxes),
            y0=min(b[1] for b in self.boxes),
            x1=max(b[2] for b in self.boxes),
            y1=max(b[3] for b in self.boxes),
            size=max(self.sizes),
            sizes=self.sizes,
        )


def _char(code: int) -> str | None:
    """The character PDFium reports, or None for one that holds no text."""
    if code in (0x09, 0x0A, 0x0D):
        return " "
    if code < 0x20 or code in (0xFFFE, 0xFFFF) or code > 0x10FFFF:
        return None
    return chr(code)


def _read_lines(textpage: Any, raw: Any, ctypes: Any) -> tuple[list[_Line], int]:
    """The lines of one text page and its count of characters other than white space."""
    lines: list[_Line] = []
    building = _Building()
    chars = 0
    rect = raw.FS_RECTF()

    def close() -> None:
        nonlocal building
        line = building.finish()
        if line is not None:
            lines.append(line)
        building = _Building()

    for index in range(textpage.count_chars()):
        code = raw.FPDFText_GetUnicode(textpage, index)
        if raw.FPDFText_IsGenerated(textpage, index) == 1:
            if code in (0x0A, 0x0D):
                close()
            elif code == 0x20:
                building.chars.append(" ")
            continue
        ch = "-" if raw.FPDFText_IsHyphen(textpage, index) == 1 else _char(code)
        if ch is None:
            continue
        if not raw.FPDFText_GetLooseCharBox(textpage, index, ctypes.byref(rect)):
            building.chars.append(ch)
            continue
        box = (rect.left, rect.bottom, rect.right, rect.top)
        if building.boxes and not ch.isspace():
            middle = (box[1] + box[3]) / 2
            if not building.low <= middle <= building.high:  # a line PDFium did not break
                close()
        if not ch.isspace():
            chars += 1
        building.add(ch, box, raw.FPDFText_GetFontSize(textpage, index))
    close()
    return lines, chars


def _has_image(page: Any, raw: Any) -> bool:
    return any(True for _ in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]))


def _read_pages(doc: Any, raw: Any, ctypes: Any, min_chars: float) -> list[_Page]:
    pages: list[_Page] = []
    for index in range(len(doc)):
        page = doc[index]
        try:
            width, height = page.get_size()
            textpage = page.get_textpage()
            try:
                lines, chars = _read_lines(textpage, raw, ctypes)
            finally:
                textpage.close()
            # ING-115: few characters and an image object (looked for only then).
            no_text_layer = chars < min_chars and _has_image(page, raw)
        finally:
            page.close()
        label = doc.get_page_label(index) or None
        pages.append(_Page(index + 1, label, width, height, lines, no_text_layer))
    return pages


# --- running headers and footers -----------------------------------------------------------------


def _in_zone(line: _Line, page: _Page) -> bool:
    middle = (line.y0 + line.y1) / 2
    return middle >= page.height * (1 - RUNNING_ZONE) or middle <= page.height * RUNNING_ZONE


def _key(text: str) -> str:
    return " ".join(text.split())


def _strip_running(pages: Sequence[_Page]) -> None:
    if len(pages) < RUNNING_MIN_PAGES:
        return
    seen: Counter[str] = Counter()
    for page in pages:
        seen.update({_key(line.text) for line in page.lines if _in_zone(line, page)})
    repeated = {text for text, count in seen.items() if count >= RUNNING_SHARE * len(pages)}
    if not repeated:
        return
    for page in pages:
        page.lines = [
            line
            for line in page.lines
            if not (_in_zone(line, page) and _key(line.text) in repeated)
        ]


# --- heading paths -------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Entry:
    path: tuple[str, ...]
    page: int  # 1-based
    top: float | None


def _dest_top(dest: Any, raw: Any, ctypes: Any) -> float | None:
    """The top a destination gives, when it gives one."""
    has_x, has_y, has_zoom = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
    x, y, zoom = raw.FS_FLOAT(), raw.FS_FLOAT(), raw.FS_FLOAT()
    if raw.FPDFDest_GetLocationInPage(
        dest,
        ctypes.byref(has_x),
        ctypes.byref(has_y),
        ctypes.byref(has_zoom),
        ctypes.byref(x),
        ctypes.byref(y),
        ctypes.byref(zoom),
    ):
        return float(y.value) if has_y.value else None
    count = ctypes.c_ulong()
    pos = (raw.FS_FLOAT * 4)()
    mode = raw.FPDFDest_GetView(dest, ctypes.byref(count), pos)
    if mode in (raw.PDFDEST_VIEW_FITH, raw.PDFDEST_VIEW_FITBH) and count.value >= 1:
        return float(pos[0])
    if mode == raw.PDFDEST_VIEW_FITR and count.value >= 4:
        return float(pos[3])
    return None


def _outline(doc: Any, raw: Any, ctypes: Any) -> list[_Entry]:
    """The outline entries that point at a page of the document, in tree order."""
    entries: list[_Entry] = []
    stack: list[str] = []
    for mark in doc.get_toc():
        del stack[mark.level :]
        stack.append(mark.get_title().strip())
        dest = raw.FPDFBookmark_GetDest(doc, mark)  # a `/GoTo` action's too (PDFium)
        if not dest:
            continue
        index = raw.FPDFDest_GetDestPageIndex(doc, dest)
        if not 0 <= index < len(doc):
            continue
        entries.append(_Entry(tuple(stack), index + 1, _dest_top(dest, raw, ctypes)))
    return entries


def _outline_paths(entries: Sequence[_Entry]) -> Callable[[int, _Line], tuple[str, ...] | None]:
    ordered = sorted(entries, key=lambda e: (e.page, float("-inf") if e.top is None else -e.top))
    keys = [(e.page, float("-inf") if e.top is None else -e.top) for e in ordered]

    def path(page: int, line: _Line) -> tuple[str, ...] | None:
        at = bisect_right(keys, (page, -line.y0))
        return ordered[at - 1].path if at else None

    return path


def _body_size(pages: Sequence[_Page]) -> float | None:
    total: Counter[float] = Counter()
    for page in pages:
        for line in page.lines:
            total.update(line.sizes)
    if not total:
        return None
    return min(total, key=lambda size: (-total[size], size))


def _heading_levels(pages: Sequence[_Page], ratio: float) -> dict[int, int]:
    """The heading level of each heading line, by `id` (ING-114 (5))."""
    body = _body_size(pages)
    if body is None:
        return {}
    heads = [
        line
        for page in pages
        for line in page.lines
        if line.size >= ratio * body - 1e-9
        and len(line.text) <= HEADING_MAX_CHARS
        and not line.text.endswith(".")
    ]
    sizes = sorted({line.size for line in heads}, reverse=True)
    rank = {size: min(i + 1, HEADING_LEVELS) for i, size in enumerate(sizes)}
    return {id(line): rank[line.size] for line in heads}


# --- blocks --------------------------------------------------------------------------------------


def _joins(prev: _Line, line: _Line) -> bool:
    advance = prev.y0 - line.y0
    return 0 < advance < JOIN_GAP_LINES * prev.height


def _join(lines: Sequence[_Line]) -> tuple[str, list[tuple[int, int]]]:
    """The block text of `lines` and the range each line covers in it (ING-114 (1), (2))."""
    text = ""
    spans: list[tuple[int, int]] = []
    for line in lines:
        if text.endswith(_HYPHENS) and line.text[:1].islower():
            text = text[:-1]
            spans[-1] = (spans[-1][0], len(text))
        elif text:
            text += " "
        spans.append((len(text), len(text) + len(line.text)))
        text += line.text
    return text, spans


def _block(
    lines: Sequence[_Line],
    joined: tuple[str, list[tuple[int, int]]],
    page: _Page,
    level: int | None,
    path: tuple[str, ...] | None,
    heuristic: bool,
) -> Block:
    text, spans = joined
    regions = tuple(
        Region(
            page=page.number,
            x0=line.x0,
            y0=line.y0,
            x1=line.x1,
            y1=line.y1,
            coord_origin="bottom-left",
            unit="pt",
            page_width=float(page.width),
            page_height=float(page.height),
            char_start=start,
            char_end=end,
        )
        for line, (start, end) in zip(lines, spans, strict=True)
    )
    return Block(
        kind="heading" if level is not None else "paragraph",
        text=text,
        level=level,
        heading_path=path,
        heading_path_source="heuristic" if heuristic and path is not None else None,
        page_start=page.number,
        page_end=page.number,
        page_label=page.label,
        regions=regions,
        source_kind="text_layer",
    )


def _blocks(pages: Sequence[_Page], entries: Sequence[_Entry], ratio: float) -> list[Block]:
    """The blocks of every page. With an outline each block takes the outline's path; without
    one, the font-size headings give the paths (module docstring)."""
    out: list[Block] = []
    outline_path = _outline_paths(entries) if entries else None
    levels = {} if entries else _heading_levels(pages, ratio)
    stack: list[tuple[int, str]] = []  # the heuristic headings above, (level, text)

    def flush(
        group: list[_Line], page: _Page, level: int | None, path: tuple[str, ...] | None
    ) -> None:
        joined = _join(group)
        if outline_path is not None:
            out.append(_block(group, joined, page, level, path, heuristic=False))
            return
        if level is not None:
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, joined[0]))
        path = tuple(text for _, text in stack) or None
        out.append(_block(group, joined, page, level, path, heuristic=True))

    for page in pages:
        group: list[_Line] = []
        level: int | None = None
        path: tuple[str, ...] | None = None
        for line in page.lines:
            line_level = levels.get(id(line))
            line_path = outline_path(page.number, line) if outline_path is not None else None
            if group and (line_level, line_path) == (level, path) and _joins(group[-1], line):
                group.append(line)
                continue
            if group:
                flush(group, page, level, path)
            group, level, path = [line], line_level, line_path
        if group:
            flush(group, page, level, path)
    return out


# --- metadata ------------------------------------------------------------------------------------


def _node_text(node: Any) -> str:
    return "".join(
        c.data for c in node.childNodes if c.nodeType in (c.TEXT_NODE, c.CDATA_SECTION_NODE)
    )


def _xmp_value(desc: Any, namespace: str, name: str) -> str | list[str] | None:
    attr = desc.getAttributeNodeNS(namespace, name)
    if attr is not None:
        return str(attr.value)
    for element in desc.getElementsByTagNameNS(namespace, name):
        for kind in ("Alt", "Seq", "Bag"):
            for container in element.getElementsByTagNameNS(_RDF, kind):
                items = [_node_text(li) for li in container.getElementsByTagNameNS(_RDF, "li")]
                if kind == "Alt":
                    for li in container.getElementsByTagNameNS(_RDF, "li"):
                        if li.getAttribute("xml:lang") == "x-default":
                            return _node_text(li)
                    return items[0] if items else None
                return items
        return _node_text(element)
    return None


def _read_xmp(data: bytes) -> tuple[dict[str, str | list[str]], bool]:
    """The XMP properties and whether the packet could be read."""
    import pypdf
    from pypdf.errors import DependencyError, PyPdfError

    found: dict[str, str | list[str]] = {}
    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
        packet = reader.xmp_metadata
        if packet is None:
            return found, True
        for desc in packet.rdf_root.getElementsByTagNameNS(_RDF, "Description"):
            for qualified, namespace, name in _XMP_FIELDS:
                if qualified in found:
                    continue
                value = _xmp_value(desc, namespace, name)
                if isinstance(value, str):
                    value = value.strip()
                elif isinstance(value, list):
                    value = [v.strip() for v in value if v.strip()]
                if value:
                    found[qualified] = value
    except (PyPdfError, DependencyError):
        return {}, False
    return found, True


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


# --- the parser ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class PdfParser:
    name: str = "pdf"
    version: str = "1"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        import ctypes

        import pypdfium2 as pdfium
        import pypdfium2.raw as raw

        min_chars = _number(options, MIN_CHARS_KEY, MIN_CHARS_DEFAULT)
        doc = pdfium.PdfDocument(data)
        try:
            pages = _read_pages(doc, raw, ctypes, min_chars)
            entries = _outline(doc, raw, ctypes)
            info = {k: v for k, v in doc.get_metadata_dict().items() if v and v.strip()}
        finally:
            doc.close()
        unread = 0
        for page in pages:
            if page.no_text_layer:
                page.lines = []
                unread += 1
        if _bool(options, STRIP_KEY, True):
            _strip_running(pages)
        blocks = _blocks(pages, entries, _number(options, RATIO_KEY, RATIO_DEFAULT))
        xmp, xmp_read = _read_xmp(data)

        warnings: list[str] = []
        if unread:
            warnings.append(f"no_text_layer_pages={unread}")
        if not xmp_read:
            warnings.append("xmp_unreadable")
        status = "ok" if not unread else ("partial" if blocks else "no_text")

        properties: dict[str, object] = dict(info)
        properties.update({f"xmp:{k}": v for k, v in xmp.items()})
        dates = [
            RawDate(kind=kind, raw_text=info[key], found_in=key)
            for key, kind in _INFO_DATES.items()
            if key in info
        ]
        dates += [
            RawDate(kind=kind, raw_text=xmp_value, found_in=key)
            for key, kind in _XMP_DATES.items()
            if isinstance(xmp_value := xmp.get(key), str)
        ]
        creators = xmp.get("dc:creator")
        if isinstance(creators, str):
            creators = [creators]
        return ParseResult(
            blocks=tuple(blocks),
            title=_text(info.get("Title")) or _text(xmp.get("dc:title")),
            author=_text(info.get("Author")) or ("; ".join(creators) if creators else None),
            date_candidates=tuple(dates),
            page_count=len(pages),
            properties=properties,
            capabilities=FORMATS["pdf"].capabilities,
            warnings=tuple(warnings),
            parse_status=status,
        )


def create_parser(format_id: str) -> PdfParser:
    return PdfParser()
