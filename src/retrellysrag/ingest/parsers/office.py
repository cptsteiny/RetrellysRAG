"""The Word, PowerPoint and Excel parsers (spec 03 section 8.3; ING-095, ING-103, ING-112,
ING-147, ING-333; spec 01 section 7.2, DAT-003, DAT-120, DAT-121; spec 15 SEC-092).

One module serves `docx`, `pptx` and `xlsx` (`xlsm` is `xlsx`); `create_parser(format_id)` returns
the parser of one format. The third-party libraries (`python-docx`, `python-pptx`, `openpyxl`,
`lxml`) are imported inside `parse`, never at module level (the parent reads only the parser's name
and version, `ingest.parsers`); the version holds the installed library's version, so an upgrade
marks documents stale (ING-045).

**Safety.** The archive goes through `security.zipcheck.check_zip` first (SEC-092: total size,
expansion ratio, member names; the limits are `ingest.limits.max_archive_bytes` and
`.max_archive_ratio` in `ParseOptions`). Nothing in the file is executed: no macro (`keep_vba`
stays off), no formula (`openpyxl` reads the value Excel cached, `data_only=True`), no field, no
embedded object; no external link is followed and no sub-resource is fetched. The core-properties
part is read with the `lxml` options of SEC-091.

**Errors.** A file the libraries cannot open is `ING_PARSE_FAILED` with `detail.cause` from an
allow-list: `archive_total_size`, `archive_ratio`, `archive_member_name` (SEC-092), `not_a_zip`
(`zipfile.BadZipFile`, which an encrypted Office file also is: it is a compound file),
`malformed_xml` (`lxml.etree.XMLSyntaxError`, or the `xml.etree` `ParseError`) and `missing_part`
(a `KeyError` raised while the package is opened). The list guards the library's open call only;
any other exception keeps its own type, and the parse child then answers `ING_PARSE_FAILED`
without its text (ING-103).

**What is read** (ING-333). Word: the body in order, table cells included; headers, footers,
footnotes, endnotes and comments are other parts and are not read; a text box is a
`w:txbxContent` inside a run of its host paragraph and is skipped; deleted text and the
`mc:Fallback` copy of a run are skipped; inserted text is read. PowerPoint: the slide title, the
text of every shape (a text box is a shape), tables and the notes; comments are not read. Excel:
cached cell values; cell comments and the text boxes of a drawing are not read.

**Hidden content** (ING-095) is Word runs whose effective `w:vanish` is on (the run itself, else
its character style, else its paragraph style). Each dropped run that held text is counted in the
warning `hidden_dropped=<n>`, and the places it was dropped from carry
`native.flags = ["hidden_text_dropped"]`: the block that lost a run and, for a paragraph that
vanished whole, the blocks before and after it.

**Blocks.** The parser supplies no `text`: the assembler builds it (ING-110). A paragraph is a
`paragraph`, `list_item` (numbered or bulleted) or `caption`; `Heading N` styles give a `heading`
of level N. `heading_path` holds the enclosing headings and, on a heading, its own text; blocks
before any heading have an empty path. A table is one `table` block with its cell grid (ING-140),
its rows serialized one per line (ING-141) and a `table_id` `t<n>` in reading order from 1
(ING-112); a table with no text takes no number. Pictures and charts are not ingested in the base
install (ING-334): no `figure` block, no `figure_id`.

`native` holds the format's address (spec 01 section 7.2): Word `paragraph` (index among the body
paragraphs, from 0); PowerPoint `slide` (from 1), `shape_id` and `notes`; Excel `sheet`,
`cell_range` and, for a named table, `table_name`. No block has a page (DAT-120, DAT-121).
"""

from __future__ import annotations

import importlib.metadata
import io
import re
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, TableCell, TableGrid
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.zipcheck import ArchiveRefused, check_zip

if TYPE_CHECKING:
    from lxml.etree import _Element as Element

__all__ = ["OfficeParser", "create_parser"]

PARSER_REVISION = "1"  # the logic of this module; the library's version is added to it
MAX_ARCHIVE_BYTES = 1024**3  # [CAL] SEC-092: `ingest.limits.max_archive_bytes` when not set
MAX_ARCHIVE_RATIO = 100  # [CAL] SEC-092: `ingest.limits.max_archive_ratio` when not set
WIDE_COLUMNS = 12  # [CAL] ING-141: `ingest.tables.wide_columns` when not set
FLAG_HIDDEN = "hidden_text_dropped"  # ING-095

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_DC = "http://purl.org/dc/elements/1.1/"
_DCTERMS = "http://purl.org/dc/terms/"
_HEADING = re.compile(r"^Heading ([1-9])$")
_LINE_BREAKS = re.compile("[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]+")

# The library each format needs, by its distribution name (the parser's name and version).
_LIBRARY = {"docx": "python-docx", "pptx": "python-pptx", "xlsx": "openpyxl"}


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


# --- shared: the archive, the core properties, the serialized table ----------------------------


def _limit(options: ParseOptions, key: str, default: int) -> int:
    value = options.get(key, default)
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _check_archive(data: bytes, options: ParseOptions) -> zipfile.ZipFile:
    """The archive of `data` once SEC-092 allows it, and nothing else of it is trusted: the
    libraries reopen the bytes."""
    try:
        archive = check_zip(
            data,
            max_total_bytes=_limit(options, "ingest.limits.max_archive_bytes", MAX_ARCHIVE_BYTES),
            max_ratio=_limit(options, "ingest.limits.max_archive_ratio", MAX_ARCHIVE_RATIO),
        )
    except ArchiveRefused as exc:
        raise _failed(f"archive_{exc.reason}") from None
    except zipfile.BadZipFile:
        raise _failed("not_a_zip") from None
    return archive


def _xml_parser() -> Any:
    """The `lxml` options of SEC-091: no entity expansion, no network, no DTD, no huge tree."""
    from lxml import etree

    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, load_dtd=False)


def _damage_cause(exc: Exception) -> str | None:
    """The `detail.cause` of an error the libraries raise for a damaged package, or None for any
    other error (the allow-list of the module docstring)."""
    from xml.etree import ElementTree

    from docx.opc.exceptions import PackageNotFoundError as DocxPackageNotFound
    from lxml import etree
    from openpyxl.utils.exceptions import InvalidFileException
    from pptx.exc import PackageNotFoundError as PptxPackageNotFound

    if isinstance(exc, etree.XMLSyntaxError | ElementTree.ParseError):
        return "malformed_xml"
    if isinstance(exc, zipfile.BadZipFile | DocxPackageNotFound | PptxPackageNotFound):
        return "not_a_zip"
    if isinstance(exc, InvalidFileException):
        return "not_a_zip"
    if isinstance(exc, KeyError):
        return "missing_part"
    return None


def _open(opener: Any, data: bytes) -> Any:
    """`opener(BytesIO(data))`; an error the libraries raise for a damaged package is
    `ING_PARSE_FAILED`, any other error propagates."""
    try:
        return opener(io.BytesIO(data))
    except Exception as exc:
        cause = _damage_cause(exc)
        if cause is None:
            raise
        raise _failed(cause) from None


def _checked_core(data: bytes, options: ParseOptions) -> _Core:
    """SEC-092's check of the archive, then its core properties; the archive is closed."""
    archive = _check_archive(data, options)
    try:
        return _core(archive)
    finally:
        archive.close()


@dataclass(frozen=True)
class _Core:
    title: str | None = None
    author: str | None = None
    dates: tuple[RawDate, ...] = ()
    properties: Mapping[str, object] | None = None


def _core(archive: zipfile.ZipFile) -> _Core:
    """The core properties as the file states them (`docProps/core.xml`): the text of each
    element, null when the part or the element is absent or empty (DAT-003). A damaged part is a
    `malformed_xml` failure, as the libraries would also refuse the package."""
    from lxml import etree

    try:
        raw = archive.read("docProps/core.xml")
    except KeyError:
        return _Core()
    try:
        root = etree.fromstring(raw, _xml_parser())
    except etree.XMLSyntaxError:
        raise _failed("malformed_xml") from None

    def text(namespace: str, name: str) -> str | None:
        found = root.find(f"{{{namespace}}}{name}")
        value = (found.text or "").strip() if found is not None else ""
        return value or None

    dates = tuple(
        RawDate(kind, value, f"dcterms:{name}")
        for kind, name in (("embedded_created", "created"), ("embedded_modified", "modified"))
        if (value := text(_DCTERMS, name)) is not None
    )
    props: dict[str, object] = {}
    for key, namespace, name in (
        ("subject", _DC, "subject"),
        ("keywords", _CP, "keywords"),
        ("description", _DC, "description"),
        ("last_modified_by", _CP, "lastModifiedBy"),
        ("category", _CP, "category"),
    ):
        value = text(namespace, name)
        if value is not None:
            props[key] = value
    return _Core(text(_DC, "title"), text(_DC, "creator"), dates, props)


def _wide_columns(options: ParseOptions) -> int:
    return max(1, _limit(options, "ingest.tables.wide_columns", WIDE_COLUMNS))


def _cell_line(text: str) -> str:
    """A cell inside a serialized row (ING-141): a line break is one space, `|` is `\\|`."""
    return _LINE_BREAKS.sub(" ", text).replace("|", "\\|")


def _matrix(rows: int, columns: int, cells: Sequence[TableCell]) -> list[list[str]]:
    """The text at every position of the grid: a merged cell repeats in each position it spans."""
    grid = [[""] * columns for _ in range(rows)]
    for cell in cells:
        for r in range(cell.row, min(rows, cell.row + cell.row_span)):
            for c in range(cell.column, min(columns, cell.column + cell.col_span)):
                grid[r][c] = cell.text
    return grid


def _serialize(grid: TableGrid, wide_columns: int) -> str:
    """The rows of `grid`, one per line (ING-141): `| a | b |` for at most `wide_columns`
    columns, `column: value; ...` for more, named by the last header row (else the column's
    number). Task 23's `ingest.tables` owns the canonical form; this is the one the parser needs
    before that module exists."""
    matrix = _matrix(grid.rows, grid.columns, grid.cells)
    names = (
        [_cell_line(t) or str(i + 1) for i, t in enumerate(matrix[grid.header_rows - 1])]
        if grid.header_rows
        else [str(i + 1) for i in range(grid.columns)]
    )
    lines: list[str] = []
    for row in matrix:
        cells = [_cell_line(t) for t in row]
        if grid.columns <= wide_columns:
            lines.append("| " + " | ".join(cells) + " |")
        else:
            lines.append("; ".join(f"{n}: {v}" for n, v in zip(names, cells, strict=True)))
    return "\n".join(lines)


class _Builder:
    """Collects the blocks of one document: heading path, table numbering, dropped content."""

    def __init__(self, options: ParseOptions) -> None:
        self.blocks: list[Block] = []
        self.wide = _wide_columns(options)
        self.tables = 0
        self.dropped = 0
        self._stack: list[tuple[int, str]] = []
        self._flag_next = False  # a paragraph vanished whole: the next block is flagged too

    def reset_path(self) -> None:
        self._stack.clear()

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(text for _, text in self._stack)

    def add(self, block: Block, *, dropped: int = 0) -> None:
        native = dict(block.native)
        if dropped or self._flag_next:
            native["flags"] = [FLAG_HIDDEN]
        self._flag_next = False
        self.dropped += dropped
        self.blocks.append(replace(block, native=native))

    def vanished(self, dropped: int) -> None:
        """A paragraph held only hidden text: both neighbours carry the flag."""
        self.dropped += dropped
        if self.blocks:
            last = self.blocks[-1]
            self.blocks[-1] = replace(last, native={**last.native, "flags": [FLAG_HIDDEN]})
        self._flag_next = True

    def heading(
        self, text: str, level: int, native: Mapping[str, object], dropped: int = 0
    ) -> None:
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, text))
        self.add(
            Block(kind="heading", text=text, level=level, heading_path=self.path, native=native),
            dropped=dropped,
        )

    def text(self, kind: Any, text: str, native: Mapping[str, object], dropped: int = 0) -> None:
        self.add(
            Block(kind=kind, text=text, heading_path=self.path, native=native), dropped=dropped
        )

    def table(
        self,
        rows: int,
        columns: int,
        header_rows: int,
        cells: Sequence[TableCell],
        native: Mapping[str, object],
        *,
        path: tuple[str, ...] | None = None,
        dropped: int = 0,
    ) -> None:
        """A `table` block; a table with no text takes no number and gives no block."""
        if not any(cell.text.strip() for cell in cells):
            if dropped:
                self.vanished(dropped)
            return
        self.tables += 1
        grid = TableGrid(rows=rows, columns=columns, header_rows=header_rows, cells=tuple(cells))
        self.add(
            Block(
                kind="table",
                text=_serialize(grid, self.wide),
                heading_path=self.path if path is None else path,
                table_id=f"t{self.tables}",
                table=grid,
                native=native,
            ),
            dropped=dropped,
        )


def _result(
    format_id: str, builder: _Builder, core: _Core, extra_warnings: Sequence[str] = ()
) -> ParseResult:
    warnings = list(extra_warnings)
    if builder.dropped:
        warnings.append(f"hidden_dropped={builder.dropped}")
    return ParseResult(
        blocks=tuple(builder.blocks),
        title=core.title,
        author=core.author,
        date_candidates=core.dates,
        properties=dict(core.properties or {}),
        capabilities=FORMATS[format_id].capabilities,
        warnings=tuple(warnings),
    )


# --- Word --------------------------------------------------------------------------------------


def _w(tag: str) -> str:
    return f"{{{_W}}}{tag}"


_SKIPPED_ANCESTORS = frozenset({_w("txbxContent"), _w("del"), _w("moveFrom"), f"{{{_MC}}}Fallback"})


def _runs(p: Element) -> Iterator[Element]:
    """The runs of a paragraph that are its text: those inside a text box, deleted or moved-from
    text and the fallback copy of an alternate are not (ING-333)."""
    for run in p.iter(_w("r")):
        if any(a.tag in _SKIPPED_ANCESTORS for a in _until(run, p)):
            continue
        yield run


def _until(node: Element, stop: Element) -> Iterator[Element]:
    for ancestor in node.iterancestors():
        if ancestor is stop:
            return
        yield ancestor


def _style_hidden(style: Any) -> bool | None:
    """A style's `w:vanish`, through its base styles; None when none says."""
    seen = 0
    while style is not None and seen < 64:  # a cycle in `basedOn` is a damaged file
        value = style.font.hidden
        if value is not None:
            return bool(value)
        style = style.base_style
        seen += 1
    return None


def _style_numbered(style: Any) -> bool | None:
    seen = 0
    while style is not None and seen < 64:
        ppr = style.element.pPr
        if ppr is not None and ppr.numPr is not None and ppr.numPr.numId is not None:
            return ppr.numPr.numId.val != 0
        style = style.base_style
        seen += 1
    return None


class _DocxReader:
    def __init__(self, document: Any, builder: _Builder) -> None:
        self.document = document
        self.builder = builder
        self.paragraph_index = 0
        self.table_index = 0

    def read(self) -> None:
        self._block_level(self.document.element.body)

    def _block_level(self, parent: Element) -> None:
        for child in parent.iterchildren():
            if child.tag == _w("p"):
                self._paragraph(child)
            elif child.tag == _w("tbl"):
                self._table(child)
            elif child.tag == _w("sdt"):
                for content in child.iterchildren(_w("sdtContent")):
                    self._block_level(content)

    def _paragraph_text(self, p: Element) -> tuple[str, int, Any]:
        """The visible text of `p`, the count of hidden runs dropped, and its style."""
        from docx.text.paragraph import Paragraph
        from docx.text.run import Run

        paragraph = Paragraph(p, self.document)
        style = paragraph.style
        paragraph_hidden = _style_hidden(style)
        parts: list[str] = []
        dropped = 0
        for r in _runs(p):
            run = Run(r, paragraph)
            text = run.text
            if not text:
                continue
            hidden = run.font.hidden
            if hidden is None:
                hidden = _style_hidden(run.style)
            if hidden is None:
                hidden = paragraph_hidden
            if hidden:
                dropped += 1
            else:
                parts.append(text)
        return "".join(parts), dropped, style

    def _paragraph(self, p: Element) -> None:
        index = self.paragraph_index
        self.paragraph_index += 1
        text, dropped, style = self._paragraph_text(p)
        text = text.strip()
        if not text:
            if dropped:
                self.builder.vanished(dropped)
            return
        native = {"paragraph": index}
        name = style.name if style is not None else ""
        match = _HEADING.match(name or "")
        if match:
            self.builder.heading(text, int(match.group(1)), native, dropped)
            return
        kind = "caption" if name == "Caption" else "paragraph"
        if self._numbered(p, style):
            kind = "list_item"
        self.builder.text(kind, text, native, dropped)

    @staticmethod
    def _numbered(p: Element, style: Any) -> bool:
        ppr = p.pPr
        if ppr is not None and ppr.numPr is not None and ppr.numPr.numId is not None:
            return bool(ppr.numPr.numId.val != 0)
        return bool(_style_numbered(style))

    def _cell_text(self, tc: Element) -> tuple[str, int]:
        parts: list[str] = []
        dropped = 0
        for child in tc.iterchildren():
            if child.tag == _w("p"):
                text, hidden, _ = self._paragraph_text(child)
                dropped += hidden
                if text.strip():
                    parts.append(text.strip())
            elif child.tag == _w("tbl"):  # a nested table is flattened into its cell
                for row in child.iterchildren(_w("tr")):
                    for nested in row.iterchildren(_w("tc")):
                        text, hidden = self._cell_text(nested)
                        dropped += hidden
                        if text:
                            parts.append(text)
        return "\n".join(parts), dropped

    def _table(self, tbl: Element) -> None:
        table_index = self.table_index
        self.table_index += 1
        cells: list[TableCell] = []
        origins: dict[int, int] = {}  # column -> index into `cells` of the open vertical merge
        spans: dict[int, int] = {}  # index into `cells` -> row_span
        rows = tbl.findall(_w("tr"))
        columns = 0
        header_rows = 0
        counting_headers = True
        dropped = 0
        for r, tr in enumerate(rows):
            trpr = tr.find(_w("trPr"))
            is_header_row = trpr is not None and trpr.find(_w("tblHeader")) is not None
            if counting_headers and is_header_row:
                header_rows += 1
            else:
                counting_headers = False
            column = 0
            for tc in tr.findall(_w("tc")):
                tcpr = tc.find(_w("tcPr"))
                span_el = tcpr.find(_w("gridSpan")) if tcpr is not None else None
                span = max(1, int(span_el.get(_w("val"), "1"))) if span_el is not None else 1
                merge = tcpr.find(_w("vMerge")) if tcpr is not None else None
                continues = merge is not None and merge.get(_w("val"), "continue") != "restart"
                if continues and column in origins:
                    spans[origins[column]] += 1
                else:
                    text, hidden = self._cell_text(tc)
                    dropped += hidden
                    cells.append(TableCell(row=r, column=column, text=text, col_span=span))
                    spans[len(cells) - 1] = 1
                    if merge is not None:
                        origins[column] = len(cells) - 1
                    else:
                        origins.pop(column, None)
                column += span
            columns = max(columns, column)
        if header_rows == 0 and len(rows) > 1 and self._first_row_is_header(tbl):
            header_rows = 1
        final = tuple(
            TableCell(
                row=c.row,
                column=c.column,
                text=c.text,
                row_span=spans[i],
                col_span=c.col_span,
                is_header=c.row < header_rows,
            )
            for i, c in enumerate(cells)
        )
        self.builder.table(
            len(rows), columns, header_rows, final, {"table": table_index}, dropped=dropped
        )

    @staticmethod
    def _first_row_is_header(tbl: Element) -> bool:
        """`w:tblLook` states that the table's first row is special (a header row)."""
        look = tbl.find(f"{_w('tblPr')}/{_w('tblLook')}")
        if look is None:
            return False
        flag = look.get(_w("firstRow"))
        if flag is not None:
            return flag in ("1", "true", "on")
        value = look.get(_w("val"))
        return value is not None and bool(int(value, 16) & 0x0020)


def _parse_docx(data: bytes, options: ParseOptions) -> ParseResult:
    from docx import Document

    core = _checked_core(data, options)
    document = _open(Document, data)
    builder = _Builder(options)
    _DocxReader(document, builder).read()
    return _result("docx", builder, core)


# --- PowerPoint --------------------------------------------------------------------------------


def _frame_text(value: str) -> str:
    """A text frame's text: `python-pptx` writes a soft line break as a vertical tab."""
    return value.replace("\v", "\n").strip()


def _shapes(shapes: Any) -> Iterator[Any]:
    """Every shape in document order; a group's members follow the group (they are shapes too)."""
    for shape in shapes:
        yield shape
        members = getattr(shape, "shapes", None)
        if members is not None:
            yield from _shapes(members)


def _pptx_table(builder: _Builder, shape: Any, native: Mapping[str, object]) -> None:
    table = shape.table
    cells: list[TableCell] = []
    header_rows = 1 if table.first_row and len(table.rows) > 1 else 0
    for r, row in enumerate(table.rows):
        for c in range(len(table.columns)):
            cell = row.cells[c]
            if cell.is_spanned:
                continue
            cells.append(
                TableCell(
                    row=r,
                    column=c,
                    text=_frame_text(cell.text),
                    row_span=cell.span_height if cell.is_merge_origin else 1,
                    col_span=cell.span_width if cell.is_merge_origin else 1,
                    is_header=r < header_rows,
                )
            )
    builder.table(len(table.rows), len(table.columns), header_rows, cells, native)


_BULLETS = ("buChar", "buAutoNum", "buBlip")


def _bulleted(paragraph: Any) -> bool:
    ppr = paragraph._p.pPr  # the library has no property for an explicit bullet
    return ppr is not None and any(child.tag.rsplit("}", 1)[-1] in _BULLETS for child in ppr)


def _pptx_paragraphs(builder: _Builder, frame: Any, native: Mapping[str, object]) -> None:
    for paragraph in frame.paragraphs:
        text = _frame_text(paragraph.text)
        if text:
            builder.text("list_item" if _bulleted(paragraph) else "paragraph", text, native)


def _parse_pptx(data: bytes, options: ParseOptions) -> ParseResult:
    from pptx import Presentation

    core = _checked_core(data, options)
    presentation = _open(Presentation, data)
    builder = _Builder(options)
    for number, slide in enumerate(presentation.slides, start=1):
        title = slide.shapes.title
        title_text = _frame_text(title.text_frame.text) if title is not None else ""
        builder.reset_path()
        if title_text:
            builder.heading(title_text, 1, {"slide": number, "shape_id": title.shape_id})
        for shape in _shapes(slide.shapes):
            if title is not None and shape.shape_id == title.shape_id:
                continue
            native = {"slide": number, "shape_id": shape.shape_id}
            if shape.has_table:
                _pptx_table(builder, shape, native)
            elif shape.has_text_frame:
                _pptx_paragraphs(builder, shape.text_frame, native)
        if slide.has_notes_slide:
            frame = slide.notes_slide.notes_text_frame
            if frame is not None:
                _pptx_paragraphs(builder, frame, {"slide": number, "notes": True})
    return _result("pptx", builder, core)


# --- Excel -------------------------------------------------------------------------------------


def _cell_value(value: object) -> str:
    """The text of a cached cell value: what the cell holds, not how Excel formats it."""
    import datetime

    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time(0):
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, datetime.date | datetime.time):
        return value.isoformat()
    return str(value)


def _xlsx_grid(
    values: Mapping[tuple[int, int], str],
    merges: Sequence[tuple[int, int, int, int]],
    box: tuple[int, int, int, int],
    header_rows: int,
) -> tuple[int, int, list[TableCell]]:
    """The cells of the range `box` (min_row, min_col, max_row, max_col): a merged range is one
    cell with its spans, clipped to the range."""
    r0, c0, r1, c1 = box
    covered: set[tuple[int, int]] = set()
    spans: dict[tuple[int, int], tuple[int, int]] = {}
    for mr0, mc0, mr1, mc1 in merges:
        if r0 <= mr0 <= r1 and c0 <= mc0 <= c1:
            spans[(mr0, mc0)] = (min(mr1, r1) - mr0 + 1, min(mc1, c1) - mc0 + 1)
            covered.update(
                (r, c)
                for r in range(mr0, min(mr1, r1) + 1)
                for c in range(mc0, min(mc1, c1) + 1)
                if (r, c) != (mr0, mc0)
            )
    cells: list[TableCell] = []
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            if (r, c) in covered:
                continue
            row_span, col_span = spans.get((r, c), (1, 1))
            cells.append(
                TableCell(
                    row=r - r0,
                    column=c - c0,
                    text=values.get((r, c), ""),
                    row_span=row_span,
                    col_span=col_span,
                    is_header=r - r0 < header_rows,
                )
            )
    return r1 - r0 + 1, c1 - c0 + 1, cells


def _parse_xlsx(data: bytes, options: ParseOptions) -> ParseResult:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter, range_boundaries

    core = _checked_core(data, options)

    def opener(stream: io.BytesIO) -> Any:
        # Cached values only (no formula is evaluated); no macro, no external link is kept.
        return load_workbook(stream, data_only=True, keep_vba=False, keep_links=False)

    workbook = _open(opener, data)
    builder = _Builder(options)

    def ref(box: tuple[int, int, int, int]) -> str:
        r0, c0, r1, c1 = box
        first = f"{get_column_letter(c0)}{r0}"
        return first if (r0, c0) == (r1, c1) else f"{first}:{get_column_letter(c1)}{r1}"

    for sheet in workbook.worksheets:
        values: dict[tuple[int, int], str] = {}
        for row in sheet.iter_rows():
            for cell in row:
                text = _cell_value(cell.value)
                if text.strip():
                    values[(cell.row, cell.column)] = text
        if not values:
            continue
        merges = [(m.min_row, m.min_col, m.max_row, m.max_col) for m in sheet.merged_cells.ranges]
        title = str(sheet.title)
        builder.reset_path()
        builder.heading(title, 1, {"sheet": title})
        named: list[tuple[tuple[int, int, int, int], str, int]] = []
        for table in sheet.tables.values():
            min_col, min_row, max_col, max_row = range_boundaries(table.ref)
            header = 0 if table.headerRowCount == 0 else 1
            named.append(((min_row, min_col, max_row, max_col), str(table.displayName), header))
        items: list[tuple[int, int, str, Any]] = []
        if named:
            inside = [box for box, _, _ in named]
            loose: dict[int, list[int]] = {}
            for (r, c), _ in values.items():
                if not any(a <= r <= c2 and b <= c <= d for a, b, c2, d in inside):
                    loose.setdefault(r, []).append(c)
            for r, cols in loose.items():
                items.append((r, min(cols), "row", (r, sorted(cols))))
            for box, name, header in named:
                items.append((box[0], box[1], "table", (box, name, header)))
        else:
            rows = [r for r, _ in values]
            cols = [c for _, c in values]
            box = (min(rows), min(cols), max(rows), max(cols))
            items.append((box[0], box[1], "table", (box, None, 0)))
        for _, _, kind, payload in sorted(items, key=lambda item: (item[0], item[1])):
            if kind == "row":
                r, cols_here = payload
                text = "\t".join(values[(r, c)] for c in cols_here)
                address = ref((r, cols_here[0], r, cols_here[-1]))
                builder.text("paragraph", text, {"sheet": title, "cell_range": address})
                continue
            box, name, header = payload
            rows_n, cols_n, cells = _xlsx_grid(values, merges, box, header)
            native: dict[str, object] = {"sheet": title, "cell_range": ref(box)}
            path = builder.path
            if name is not None:
                native["table_name"] = name
                path = (*path, name)
            builder.table(rows_n, cols_n, header, cells, native, path=path)
    return _result("xlsx", builder, core)


# --- the parser --------------------------------------------------------------------------------

_PARSERS = {"docx": _parse_docx, "pptx": _parse_pptx, "xlsx": _parse_xlsx}


def _library_version(format_id: str) -> str:
    try:
        return importlib.metadata.version(_LIBRARY[format_id])
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


@dataclass(frozen=True)
class OfficeParser:
    """The base parser of one Office format. `name` is the library's, `version` this module's
    revision with the installed library's version."""

    format_id: str
    name: str
    version: str

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        return _PARSERS[self.format_id](data, options)


def create_parser(format_id: str) -> OfficeParser:
    if format_id not in _PARSERS:
        raise LookupError(f"the office module has no parser for {format_id!r}")
    return OfficeParser(
        format_id=format_id,
        name=_LIBRARY[format_id],
        version=f"{PARSER_REVISION}+{_library_version(format_id)}",
    )
