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
part is the one the package relationship in `_rels/.rels` names (type ending
`/metadata/core-properties`), else `docProps/core.xml`; it and the package relationships are read
with the `lxml` options of SEC-091.

**Bounded work** (ING-103, SEC-092's intent). A range the file states is never walked position by
position: an Excel sheet is read as the cells it stores (no merge, hyperlink or comment range is
expanded, as `openpyxl`'s own loader would), a used range and a named table's `ref` are clipped to
the extent of the stored cells that hold text, a merge to its table, and a Word `w:gridSpan` to the
columns of `w:tblGrid`. A worksheet part that several `<sheet>` entries name, and a table part
that several `<tablePart>` entries name, is read once (the first entry). Two limits:

- *A table* of more than `MAX_TABLE_CELLS` positions, or whose cells' spans (an Excel table's
  merges) cover more than that many positions counted with repeats (spans that overlap), is
  dropped with the warning `table_too_large=<name>` (the sheet's name for Excel, else the table's
  index among the document's tables in reading order, from 0); the rest of the document is read
  (U16-R6). A dropped table takes no table number.
- *The document*: every block is counted as it is added, before a table's text is built: its
  characters (a table's serialized text, ING-141, counted from its cells: a merged or spanned
  cell's text once for every position it fills) against `MAX_DOCUMENT_CHARS`, and a table's
  positions (rows x columns) against `MAX_DOCUMENT_POSITIONS`. Over either, the document fails
  `ING_PARSE_FAILED` with `detail.cause` `document_too_large` (U16-R1). Table text is built only
  once the whole document is within both, so a refused document builds none.

**Errors.** A file the libraries cannot open is `ING_PARSE_FAILED` with `detail.cause` from an
allow-list: `archive_total_size`, `archive_ratio`, `archive_member_name` (SEC-092), `not_a_zip`
(`zipfile.BadZipFile`, which an encrypted Office file also is: it is a compound file),
`malformed_xml` (`lxml.etree.XMLSyntaxError`, or the `xml.etree` `ParseError`) and `missing_part`
(a `KeyError` raised while the package is opened); the list guards the library's open call only,
and any other exception keeps its own type (the parse child then answers `ING_PARSE_FAILED`
without its text, ING-103). A document over its budget is `document_too_large` (above).

**What is read** (ING-333). Word: the body in order, table cells included; a content control
(`w:sdt`, its `w:sdtContent`) and a custom XML element (`w:customXml`) are transparent around
blocks, table rows, cells and the content of a cell; headers, footers, footnotes, endnotes and
comments are other parts and are not read; a text box is a `w:txbxContent` inside a run of its host
paragraph and is skipped; deleted text and the `mc:Fallback` copy of a run are skipped; inserted
text is read. PowerPoint: the slide title, the text of every shape (a text box is a shape), tables
and the notes; comments are not read. Excel: cached cell values; cell comments and the text boxes
of a drawing are not read.

**Hidden content** (ING-095) is Word runs whose effective `w:vanish` is on, PowerPoint shapes with
`hidden="1"` on their `p:cNvPr` (a hidden group with its members), PowerPoint slides with
`show="0"` (with their notes) and Excel sheets with `state="veryHidden"`. `w:vanish` is a toggle
property (ECMA-376 Part 1, 17.7.3): the run's own `w:vanish` decides when it states one; else on
in the document defaults (`w:docDefaults/w:rPrDefault`) is on; else the three style levels, the
table's, the paragraph style's and the character style's, each the first value its `basedOn`
chain states (off when none does), combine by XOR, so two levels that hide cancel. A table's
level is its style (else the document's default table style) with the conditional formats of
17.7.6 (`w:tblStylePr`) that apply to the cell, in the standard's order, a later one overriding
an earlier: the whole table, column bands, row bands (of the style's band sizes; a first or last
row or column the table's look formats is not banded), the first and last row, the first and last
column, the corner cells; each but the whole table only when the table's `w:tblLook` turns it on
(a table with no `w:tblLook` takes only the whole table's). Numbering's run properties are not
read. Ordinary hidden Excel sheets, rows and columns are read. Each dropped
run, shape, slide or sheet that held text is counted once in the warning `hidden_dropped=<n>`, and
the places it was dropped from carry `native.flags = ["hidden_text_dropped"]`: the block that lost
a run and, for a paragraph, table, shape, slide or sheet that vanished whole, the blocks before and
after it.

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
import posixpath
import re
import zipfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, TableCell, TableGrid
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.tables import WIDE_COLUMNS, serialize_rows, tables_enabled
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.zipcheck import ArchiveRefused, check_zip

if TYPE_CHECKING:
    from lxml.etree import _Element as Element

__all__ = ["OfficeParser", "create_parser"]

PARSER_REVISION = "4"  # the logic of this module; the library's version is added to it
MAX_ARCHIVE_BYTES = 1024**3  # [CAL] SEC-092: `ingest.limits.max_archive_bytes` when not set
MAX_ARCHIVE_RATIO = 100  # [CAL] SEC-092: `ingest.limits.max_archive_ratio` when not set
# [CAL] ING-103, SEC-092: the most positions (rows x columns) one table or used range may have,
# and the most its cells' spans may cover. 2**20 is Excel's row count in one column: a table that
# size is a data dump, not a document (measured: about 430 bytes and 17 microseconds a stored
# cell, so about 16 s and 0.45 GB dense), while a sparse range stated in a 5 KB file costs at most
# about 0.7 s, 27 MB and 5.6 million characters of table text. A code constant, not a setting.
MAX_TABLE_CELLS = 2**20
# [CAL] ING-103 (U16-R1): the most extracted characters one document may give. The parse answer
# is capped at 64 MiB (`parse_pool.ANSWER_LIMIT_BYTES`) and holds a table's text twice (the block
# text and the grid's cells) plus JSON's escapes, so a quarter of the cap keeps a document under
# it. Measured on one laptop: building 16 million characters of table text takes about 0.2 s and
# 30 to 60 MB of traced memory (more for many short rows).
MAX_DOCUMENT_CHARS = 2**24
# [CAL] ING-103 (U16-R1): the most table positions one document may give, four tables at the cell
# limit. Each position costs the serializer a cell of its row (measured: about 0.13 s and 17 MB
# for 2**20 empty positions); with `MAX_DOCUMENT_CHARS` it bounds what a few-kilobyte file makes.
MAX_DOCUMENT_POSITIONS = 2**22
FLAG_HIDDEN = "hidden_text_dropped"  # ING-095

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_PR = "http://schemas.openxmlformats.org/package/2006/relationships"
_SML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_PML = "http://schemas.openxmlformats.org/presentationml/2006/main"
_ON = frozenset({"1", "true", "on"})  # ST_OnOff values that mean on
_DC = "http://purl.org/dc/elements/1.1/"
_DCTERMS = "http://purl.org/dc/terms/"
_HEADING = re.compile(r"^Heading ([1-9])$")

# The library each format needs, by its distribution name (the parser's name and version).
_LIBRARY = {"docx": "python-docx", "pptx": "python-pptx", "xlsx": "openpyxl"}


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


def _too_large(positions: int) -> bool:
    """A table of more positions than `MAX_TABLE_CELLS` is dropped (ING-103, U16-R6)."""
    return positions > MAX_TABLE_CELLS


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


def _member(archive: zipfile.ZipFile, name: str) -> str | None:
    """The archive member of part name `name` (part names compare without regard to case)."""
    names = archive.namelist()
    if name in names:
        return name
    folded = name.casefold()
    return next((n for n in names if n.casefold() == folded), None)


def _core_part(archive: zipfile.ZipFile) -> str | None:
    """The core-properties part: the target of the package relationship whose type ends in
    `/metadata/core-properties` (Open Packaging Conventions), else `docProps/core.xml`; None when
    the archive holds neither. A damaged `_rels/.rels` is a `malformed_xml` failure."""
    from lxml import etree

    rels = _member(archive, "_rels/.rels")
    if rels is not None:
        try:
            root = etree.fromstring(archive.read(rels), _xml_parser())
        except etree.XMLSyntaxError:
            raise _failed("malformed_xml") from None
        for rel in root.iter(f"{{{_PR}}}Relationship"):
            if not (rel.get("Type") or "").endswith("/metadata/core-properties"):
                continue
            found = _member(archive, posixpath.normpath((rel.get("Target") or "").lstrip("/")))
            if found is not None:
                return found
    return _member(archive, "docProps/core.xml")


def _core(archive: zipfile.ZipFile) -> _Core:
    """The core properties as the file states them (the part `_core_part` names): the text of
    each element, null when the part or the element is absent or empty (DAT-003). A damaged part
    is a `malformed_xml` failure, as the libraries would also refuse the package."""
    from lxml import etree

    part = _core_part(archive)
    if part is None:
        return _Core()
    try:
        root = etree.fromstring(archive.read(part), _xml_parser())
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


def _covered(cell: TableCell, rows: int, columns: int) -> int:
    """The positions of the grid a cell's spans cover."""
    height = min(rows, cell.row + cell.row_span) - cell.row
    return max(0, height) * _width(cell, columns)


def _width(cell: TableCell, columns: int) -> int:
    return max(0, min(columns, cell.column + cell.col_span) - cell.column)


def _digits(n: int) -> int:
    """The digits of the numbers 1 to `n` written out."""
    total, low, width = 0, 1, 1
    while low <= n:
        total += (min(n, low * 10 - 1) - low + 1) * width
        low, width = low * 10, width + 1
    return total


def _cell_size(text: str) -> int:
    """At least the length of `text` written as a cell (a `|` gains a backslash; line breaks only
    shrink)."""
    return len(text) + text.count("|")


def _table_chars(
    rows: int, columns: int, header_rows: int, cells: Sequence[TableCell], wide: int
) -> int:
    """At least the length of the table's serialized text (`tables.serialize_rows` joined by line
    breaks, ING-141), counted from its cells without building it: each cell's text once for every
    position it covers (with repeats where spans overlap), plus the separators of every row; in
    the wide form the column names in every row (a name is its last header row's cell, else its
    number: both are counted). Exact for a narrow table whose cells hold no `|`, no line break and
    no overlapping spans."""
    values = sum(_covered(cell, rows, columns) * _cell_size(cell.text) for cell in cells)
    if columns > wide:
        names = _digits(columns)
        header = min(header_rows, rows)
        if header > 0:
            last = header - 1
            names += sum(
                _width(cell, columns) * _cell_size(cell.text)
                for cell in cells
                if cell.row <= last < cell.row + cell.row_span
            )
        per_row = names + 4 * columns  # `name: value` and `; ` between them
    else:
        per_row = 3 * columns + 1  # `| ` ... ` | ` ... ` |`
    return values + rows * per_row + max(rows - 1, 0)


class _Builder:
    """Collects the blocks of one document: heading path, table numbering, dropped content."""

    def __init__(self, options: ParseOptions) -> None:
        self.blocks: list[Block] = []
        self.wide = _wide_columns(options)
        self.tables_on = tables_enabled(options)  # ING-131
        self.tables = 0
        self.dropped = 0
        self.offered = 0  # every table offered, in reading order: a dropped table's index
        self.warnings: list[str] = []
        self.positions = 0  # the document budget's running totals (U16-R1)
        self.chars = 0
        self._pending: list[int] = []  # table blocks whose text is built in `finish`
        self._stack: list[tuple[int, str]] = []
        self._flag_next = False  # a paragraph vanished whole: the next block is flagged too

    def reset_path(self) -> None:
        self._stack.clear()

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(text for _, text in self._stack)

    def _charge(self, positions: int, chars: int) -> None:
        """Count a block against the document budget; over it, the document fails (U16-R1)."""
        self.positions += positions
        self.chars += chars
        if self.positions > MAX_DOCUMENT_POSITIONS or self.chars > MAX_DOCUMENT_CHARS:
            raise _failed("document_too_large")

    def drop_table(self, name: str) -> None:
        """A table above the cell limit: dropped, with its warning (U16-R6)."""
        self.warnings.append(f"table_too_large={name}")

    def add(self, block: Block, *, dropped: int = 0, cost: tuple[int, int] | None = None) -> None:
        """Append `block`, counted against the budget: `cost` (positions, characters) for a table
        whose text is not built yet, else the length of its text."""
        positions, chars = cost if cost is not None else (0, len(block.text))
        self._charge(positions, chars)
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
        name: str | None = None,
    ) -> None:
        """A `table` block; a table with no text takes no number and gives no block. A table above
        `MAX_TABLE_CELLS` positions, or whose spans cover more than that, is dropped with the
        warning `table_too_large=<name>` (`name`, else its index among the tables offered); its
        hidden runs still count (ING-103, U16-R6). With `ingest.special.tables` off (ING-131) the
        table is one paragraph block per row that has text, its cells in column order joined by
        a tab (a merged cell once, at its first position), with no table number and no grid;
        hidden text dropped from it flags the first of them. The table's text is built in
        `finish`, once the whole document is within its budget."""
        index = self.offered
        self.offered += 1
        if not any(cell.text.strip() for cell in cells):
            if dropped:
                self.vanished(dropped)
            return
        if _too_large(rows * columns) or _too_large(
            sum(_covered(cell, rows, columns) for cell in cells)
        ):
            self.dropped += dropped
            self.drop_table(str(index) if name is None else name)
            return
        if not self.tables_on:
            by_row: dict[int, list[str]] = {}
            for cell in sorted(cells, key=lambda c: (c.row, c.column)):
                if cell.text.strip():
                    by_row.setdefault(cell.row, []).append(cell.text.strip())
            for n, row in enumerate(by_row.values()):
                self.text("paragraph", "\t".join(row), native, dropped=dropped if n == 0 else 0)
            return
        chars = _table_chars(rows, columns, header_rows, cells, self.wide)
        self._charge(rows * columns, chars)  # before the table takes a number
        self.tables += 1
        grid = TableGrid(rows=rows, columns=columns, header_rows=header_rows, cells=tuple(cells))
        self._pending.append(len(self.blocks))
        self.add(
            Block(
                kind="table",
                text="",  # built in `finish`
                heading_path=self.path if path is None else path,
                table_id=f"t{self.tables}",
                table=grid,
                native=native,
            ),
            dropped=dropped,
            cost=(0, 0),
        )

    def finish(self) -> tuple[Block, ...]:
        """The blocks, each table's text built now that the document is within its budget."""
        blocks = list(self.blocks)
        for at in self._pending:
            grid = blocks[at].table
            assert grid is not None
            text = "\n".join(serialize_rows(grid, wide_columns=self.wide))
            blocks[at] = replace(blocks[at], text=text)
        return tuple(blocks)


def _result(
    format_id: str, builder: _Builder, core: _Core, extra_warnings: Sequence[str] = ()
) -> ParseResult:
    warnings = [*extra_warnings, *builder.warnings]
    if builder.dropped:
        warnings.append(f"hidden_dropped={builder.dropped}")
    return ParseResult(
        blocks=builder.finish(),
        title=core.title,
        author=core.author,
        date_candidates=core.dates,
        properties=dict(core.properties or {}),
        capabilities=FORMATS[format_id].capabilities
        - (frozenset() if builder.tables_on else {"has_tables"}),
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


def _unwrapped(parent: Element) -> Iterator[Element]:
    """The children of `parent`, with a content control (`w:sdt`, through its `w:sdtContent`) or a
    custom XML element (`w:customXml`) replaced by its own children: both are transparent around
    blocks, rows, cells and cell content."""
    for child in parent.iterchildren():
        if child.tag == _w("sdt"):
            for content in child.iterchildren(_w("sdtContent")):
                yield from _unwrapped(content)
        elif child.tag == _w("customXml"):
            yield from _unwrapped(child)
        else:
            yield child


def _unwrapped_tags(parent: Element, tag: str) -> list[Element]:
    return [child for child in _unwrapped(parent) if child.tag == _w(tag)]


def _style_numbered(style: Any) -> bool | None:
    seen = 0
    while style is not None and seen < 64:
        ppr = style.element.pPr
        if ppr is not None and ppr.numPr is not None and ppr.numPr.numId is not None:
            return ppr.numPr.numId.val != 0
        style = style.base_style
        seen += 1
    return None


def _vanish_in(parent: Element) -> bool | None:
    """The `w:vanish` of `parent`'s run properties (`w:rPr`), read as ST_OnOff; None when unset."""
    vanish = parent.find(f"{_w('rPr')}/{_w('vanish')}")
    if vanish is None:
        return None
    return (vanish.get(_w("val")) or "true").lower() in _ON


_LOOK_BITS = {  # `w:tblLook`'s attributes and their bits in its older `w:val` form
    "firstRow": 0x0020,
    "lastRow": 0x0040,
    "firstColumn": 0x0080,
    "lastColumn": 0x0100,
    "noHBand": 0x0200,
    "noVBand": 0x0400,
}


def _look(tbl: Element) -> dict[str, bool] | None:
    """The table's `w:tblLook`: each flag from its attribute, else from the bits of `w:val`, else
    off; None when the table has no `w:tblLook`."""
    look = tbl.find(f"{_w('tblPr')}/{_w('tblLook')}")
    if look is None:
        return None
    value = look.get(_w("val")) or ""
    bits = int(value, 16) if re.fullmatch(r"[0-9A-Fa-f]{1,8}", value) else 0
    flags: dict[str, bool] = {}
    for name, bit in _LOOK_BITS.items():
        stated = look.get(_w(name))
        flags[name] = stated.lower() in _ON if stated is not None else bool(bits & bit)
    return flags


# ECMA-376 Part 1, 17.7.6: the conditional formats of a table style, in the order they apply.
_CONDITIONS = (
    "wholeTable",
    "band1Vert",
    "band2Vert",
    "band1Horz",
    "band2Horz",
    "firstRow",
    "lastRow",
    "firstCol",
    "lastCol",
    "nwCell",
    "neCell",
    "swCell",
    "seCell",
)


def _chain(style: Any) -> list[Any]:
    """`style` and its base styles, nearest first (a cycle in `basedOn` stops at 64)."""
    out: list[Any] = []
    while style is not None and len(out) < 64:
        out.append(style)
        style = style.base_style
    return out


@dataclass(frozen=True)
class _TableStyle:
    """The `w:vanish` a table's style gives each of its cells (ECMA-376 Part 1, 17.7.6): the
    style's own, then the conditional formats that apply to the cell, in `_CONDITIONS` order, a
    later one that states `w:vanish` overriding. Each value is the first its `basedOn` chain
    states."""

    own: bool | None
    conditions: Mapping[str, bool]
    row_band: int
    col_band: int
    look: Mapping[str, bool] | None

    @classmethod
    def of(cls, style: Any, look: Mapping[str, bool] | None) -> _TableStyle:
        chain = _chain(style)
        conditions: dict[str, bool] = {}
        for kind in _CONDITIONS:
            for item in chain:
                stated = [
                    value
                    for part in item.element.findall(_w("tblStylePr"))
                    if part.get(_w("type")) == kind and (value := _vanish_in(part)) is not None
                ]
                if stated:
                    conditions[kind] = stated[0]
                    break

        def band(tag: str) -> int:
            for item in chain:
                found = item.element.find(f"{_w('tblPr')}/{_w(tag)}")
                value = found.get(_w("val")) if found is not None else None
                if value is not None and value.isdigit() and int(value) > 0:
                    return int(value)
            return 1

        own = _style_hidden(style) if style is not None else None
        return cls(own, conditions, band("tblStyleRowBandSize"), band("tblStyleColBandSize"), look)

    def hidden(self, row: int, rows: int, column: int, first: bool, last: bool) -> bool | None:
        """The style's `w:vanish` for the cell at `row` (of `rows`) and grid `column`, the first
        (`first`) or last (`last`) cell of its row; None when nothing states it."""
        value = self.own
        if not self.conditions:
            return value
        look = self.look or {}
        top, bottom = row == 0, row == rows - 1
        on = {
            "wholeTable": True,
            "firstRow": look.get("firstRow", False) and top,
            "lastRow": look.get("lastRow", False) and bottom,
            "firstCol": look.get("firstColumn", False) and first,
            "lastCol": look.get("lastColumn", False) and last,
        }
        on["nwCell"] = on["firstRow"] and on["firstCol"]
        on["neCell"] = on["firstRow"] and on["lastCol"]
        on["swCell"] = on["lastRow"] and on["firstCol"]
        on["seCell"] = on["lastRow"] and on["lastCol"]
        if self.look is not None and not look["noHBand"] and not (on["firstRow"] or on["lastRow"]):
            start = 1 if look["firstRow"] else 0
            band = (row - start) // self.row_band % 2
            on["band1Horz" if band == 0 else "band2Horz"] = True
        if self.look is not None and not look["noVBand"] and not (on["firstCol"] or on["lastCol"]):
            start = 1 if look["firstColumn"] else 0
            band = (column - start) // self.col_band % 2
            on["band1Vert" if band == 0 else "band2Vert"] = True
        for kind in _CONDITIONS:
            if on.get(kind) and kind in self.conditions:
                value = self.conditions[kind]
        return value


def _span(tc: Element) -> int:
    """The grid columns a Word cell states it spans (`w:gridSpan`), at least 1."""
    tcpr = tc.find(_w("tcPr"))
    span_el = tcpr.find(_w("gridSpan")) if tcpr is not None else None
    if span_el is None:
        return 1
    return max(1, int(span_el.get(_w("val"), "1")))


def _default_hidden(document: Any) -> bool | None:
    """The document defaults' `w:vanish` (`w:docDefaults/w:rPrDefault/w:rPr`), None when unset."""
    path = "/".join(_w(tag) for tag in ("docDefaults", "rPrDefault", "rPr", "vanish"))
    vanish = document.styles.element.find(path)
    if vanish is None:
        return None
    return (vanish.get(_w("val")) or "true").lower() in _ON


class _DocxReader:
    def __init__(self, document: Any, builder: _Builder) -> None:
        self.document = document
        self.builder = builder
        self.paragraph_index = 0
        self.table_index = 0
        self.default_hidden = _default_hidden(document)

    def read(self) -> None:
        self._block_level(self.document.element.body)

    def _block_level(self, parent: Element) -> None:
        for child in _unwrapped(parent):
            if child.tag == _w("p"):
                self._paragraph(child)
            elif child.tag == _w("tbl"):
                self._table(child)

    def _table_style(self, tbl: Element) -> _TableStyle:
        """The table's style (else the document's default table style) with its look."""
        from docx.enum.style import WD_STYLE_TYPE

        style_el = tbl.find(f"{_w('tblPr')}/{_w('tblStyle')}")
        style_id = style_el.get(_w("val")) if style_el is not None else None
        style = self.document.part.get_style(style_id, WD_STYLE_TYPE.TABLE)
        return _TableStyle.of(style, _look(tbl))

    def _paragraph_text(self, p: Element, table_hidden: bool | None = None) -> tuple[str, int, Any]:
        """The visible text of `p`, the count of hidden runs dropped, and its style. `w:vanish`
        is a toggle (ECMA-376 Part 1, 17.7.3): the run's own decides when it states one; else on
        in the document defaults is on; else the table level (`table_hidden`), the paragraph
        style and the character style combine by XOR."""
        from docx.text.paragraph import Paragraph
        from docx.text.run import Run

        paragraph = Paragraph(p, self.document)
        style = paragraph.style
        levels = bool(table_hidden) ^ bool(_style_hidden(style))
        parts: list[str] = []
        dropped = 0
        for r in _runs(p):
            run = Run(r, paragraph)
            text = run.text
            if not text:
                continue
            hidden = run.font.hidden
            if hidden is None:
                hidden = bool(self.default_hidden) or levels ^ bool(_style_hidden(run.style))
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

    def _cell_text(self, tc: Element, table_hidden: bool | None) -> tuple[str, int]:
        parts: list[str] = []
        dropped = 0
        for child in _unwrapped(tc):
            if child.tag == _w("p"):
                text, hidden, _ = self._paragraph_text(child, table_hidden)
                dropped += hidden
                if text.strip():
                    parts.append(text.strip())
            elif child.tag == _w("tbl"):  # a nested table is flattened into its cell
                nested_style = self._table_style(child)
                nested_rows = _unwrapped_tags(child, "tr")
                for r, row in enumerate(nested_rows):
                    tcs = _unwrapped_tags(row, "tc")
                    column = 0
                    for i, nested in enumerate(tcs):
                        level = nested_style.hidden(
                            r, len(nested_rows), column, i == 0, i == len(tcs) - 1
                        )
                        column += _span(nested)
                        text, hidden = self._cell_text(nested, level)
                        dropped += hidden
                        if text:
                            parts.append(text)
        return "\n".join(parts), dropped

    def _table(self, tbl: Element) -> None:
        table_index = self.table_index
        self.table_index += 1
        table_style = self._table_style(tbl)
        cells: list[TableCell] = []
        origins: dict[int, int] = {}  # column -> index into `cells` of the open vertical merge
        spans: dict[int, int] = {}  # index into `cells` -> row_span
        rows = _unwrapped_tags(tbl, "tr")
        # The grid's columns: a cell's span is clipped to them (a span stated beyond the grid
        # would otherwise size the table, ING-103); with no `w:tblGrid` the cell limit applies.
        grid_columns = len(tbl.findall(f"{_w('tblGrid')}/{_w('gridCol')}"))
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
            tcs = _unwrapped_tags(tr, "tc")
            for i, tc in enumerate(tcs):
                tcpr = tc.find(_w("tcPr"))
                span = _span(tc)
                if grid_columns:
                    span = min(span, max(1, grid_columns - column))
                merge = tcpr.find(_w("vMerge")) if tcpr is not None else None
                continues = merge is not None and merge.get(_w("val"), "continue") != "restart"
                if continues and column in origins:
                    spans[origins[column]] += 1
                else:
                    level = table_style.hidden(r, len(rows), column, i == 0, i == len(tcs) - 1)
                    text, hidden = self._cell_text(tc, level)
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
        look = _look(tbl)
        return look is not None and look["firstRow"]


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


def _hidden_shape(shape: Any) -> bool:
    """The shape is hidden: `hidden` on its `p:cNvPr` (in its non-visual properties) is on."""
    cnvpr = shape._element.find(f"./*/{{{_PML}}}cNvPr")  # the library has no property for it
    return cnvpr is not None and (cnvpr.get("hidden") or "").lower() in _ON


def _shapes(shapes: Any) -> Iterator[tuple[Any, bool]]:
    """Every shape in document order with whether it is hidden; a group's members follow the
    group (they are shapes too), except those of a hidden group, which is hidden as a whole."""
    for shape in shapes:
        if _hidden_shape(shape):
            yield shape, True
            continue
        yield shape, False
        members = getattr(shape, "shapes", None)
        if members is not None:
            yield from _shapes(members)


def _shape_has_text(shape: Any) -> bool:
    if getattr(shape, "has_table", False):
        return any(cell.text.strip() for row in shape.table.rows for cell in row.cells)
    if getattr(shape, "has_text_frame", False):
        return bool(shape.text_frame.text.strip())
    members = getattr(shape, "shapes", None)
    return members is not None and any(_shape_has_text(member) for member in members)


def _slide_has_text(slide: Any) -> bool:
    if any(_shape_has_text(shape) for shape in slide.shapes):
        return True
    frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    return frame is not None and bool(frame.text.strip())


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
        if (slide._element.get("show") or "1").lower() not in _ON:  # a hidden slide (ING-095)
            if _slide_has_text(slide):
                builder.vanished(1)
            continue
        title = slide.shapes.title
        if title is not None and _hidden_shape(title):
            title = None  # read below as a hidden shape
        title_text = _frame_text(title.text_frame.text) if title is not None else ""
        builder.reset_path()
        if title_text:
            builder.heading(title_text, 1, {"slide": number, "shape_id": title.shape_id})
        for shape, hidden in _shapes(slide.shapes):
            if hidden:  # a hidden shape or group (ING-095)
                if _shape_has_text(shape):
                    builder.vanished(1)
                continue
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


Box = tuple[int, int, int, int]  # min_row, min_col, max_row, max_col (from 1, inclusive)


@dataclass(frozen=True)
class _Sheet:
    """One worksheet as the file stores it: the cells that hold text, the merged ranges and the
    named tables (box, display name, header rows)."""

    title: str
    state: str
    values: Mapping[tuple[int, int], str]
    merges: Sequence[Box]
    tables: Sequence[tuple[Box, str, int]]


def _xlsx_table(raw: bytes) -> tuple[Box, str, int]:
    """A table part: its range, its display name and its header rows (0 or 1)."""
    from lxml import etree
    from openpyxl.utils import range_boundaries

    root = etree.fromstring(raw, _xml_parser())
    min_col, min_row, max_col, max_row = range_boundaries(root.get("ref") or "")
    header = 0 if (root.get("headerRowCount") or "1").strip() == "0" else 1
    return (min_row, min_col, max_row, max_col), root.get("displayName") or "", header


def _read_xlsx(stream: io.BytesIO) -> list[_Sheet]:
    """The workbook's worksheets as stored, through `openpyxl`'s reader. Each sheet's XML is
    parsed into the cells it stores; nothing is bound to a worksheet object, so no merge,
    hyperlink or comment range is expanded into cells (the library's own loader creates a cell
    for every position of each), and no drawing, chart or pivot table is loaded. Cached values
    only: no formula is evaluated, no macro and no external link is kept. A worksheet part or a
    table part is read once, for the first entry that names it (U16-R1)."""
    from openpyxl.packaging.relationship import RelationshipList, get_dependents, get_rels_path
    from openpyxl.reader.excel import ExcelReader
    from openpyxl.styles.stylesheet import apply_stylesheet
    from openpyxl.utils import range_boundaries
    from openpyxl.worksheet._reader import WorkSheetParser

    reader = ExcelReader(stream, read_only=False, keep_vba=False, data_only=True, keep_links=False)
    reader.read_manifest()
    reader.read_strings()
    reader.read_workbook()
    workbook = reader.wb
    apply_stylesheet(reader.archive, workbook)  # the date formats a cell's style may name
    sheets: list[_Sheet] = []
    read: set[str] = set()  # the worksheet and table parts read, by normalized part name
    for sheet, rel in reader.parser.find_sheets():
        if rel.target not in reader.valid_files or "chartsheet" in rel.Type:
            continue
        if _part_name(rel.target) in read:  # one part listed as several sheets
            continue
        read.add(_part_name(rel.target))
        rels_path = get_rels_path(rel.target)
        rels = (
            get_dependents(reader.archive, rels_path)
            if rels_path in reader.valid_files
            else RelationshipList()
        )
        values: dict[tuple[int, int], str] = {}
        with reader.archive.open(rel.target) as source:
            parser = WorkSheetParser(
                source,
                reader.shared_strings,
                data_only=True,
                epoch=workbook.epoch,
                date_formats=workbook._date_formats,
                timedelta_formats=workbook._timedelta_formats,
            )
            for _, row in parser.parse():
                for cell in row:
                    text = _cell_value(cell["value"])
                    if text.strip():
                        values[(cell["row"], cell["column"])] = text
        merges: list[Box] = []
        if parser.merged_cells is not None:
            for merged in parser.merged_cells.mergeCell:
                c0, r0, c1, r1 = range_boundaries(merged.ref)
                merges.append((r0, c0, r1, c1))
        tables: list[tuple[Box, str, int]] = []
        for part in parser.tables.tablePart:
            target = rels.get(part.id).Target
            if _part_name(target) in read:  # one table part listed again
                continue
            read.add(_part_name(target))
            tables.append(_xlsx_table(reader.archive.read(target)))
        state = str(sheet.state or "visible")
        sheets.append(_Sheet(str(sheet.name), state, values, merges, tables))
    reader.archive.close()
    return sheets


def _part_name(target: str) -> str:
    """A part name as the package compares it: no leading `/`, `.` and `..` resolved, any case."""
    return posixpath.normpath(target.lstrip("/")).casefold()


def _clip(box: Box, values: Mapping[tuple[int, int], str]) -> Box | None:
    """`box` with its far edges clipped to the cells inside it that hold text; None when none."""
    r0, c0, r1, c1 = box
    inside = [(r, c) for r, c in values if r0 <= r <= r1 and c0 <= c <= c1]
    if not inside:
        return None
    return r0, c0, max(r for r, _ in inside), max(c for _, c in inside)


def _xlsx_grid(
    values: Mapping[tuple[int, int], str],
    merges: Sequence[Box],
    box: Box,
    header_rows: int,
) -> tuple[int, int, list[TableCell]] | None:
    """The cells of the range `box`, built from the stored cells only: a merged range whose first
    cell lies in the range is one cell with its spans, clipped to the range, and a value it covers
    is not a cell of its own. No position is visited: the work is the stored cells plus the rows
    of the clipped merges, whose positions (counted with repeats, as overlapping merges repeat
    them) are held to `MAX_TABLE_CELLS` first: None when they pass it (the table is dropped). The
    table's own size is checked by `_Builder`."""
    import bisect

    r0, c0, r1, c1 = box
    clipped = [
        (mr0, mc0, min(mr1, r1), min(mc1, c1))
        for mr0, mc0, mr1, mc1 in merges
        if r0 <= mr0 <= r1 and c0 <= mc0 <= c1
    ]
    if _too_large(sum((b - a + 1) * (d - c + 1) for a, c, b, d in clipped)):
        return None
    spans = {(mr0, mc0): (mr1 - mr0 + 1, mc1 - mc0 + 1) for mr0, mc0, mr1, mc1 in clipped}
    places = {key for key in values if r0 <= key[0] <= r1 and c0 <= key[1] <= c1}
    places.update(spans)
    by_row: dict[int, list[int]] = {}
    for r, c in sorted(places):
        by_row.setdefault(r, []).append(c)
    covered: set[tuple[int, int]] = set()  # stored places a merge covers, not its first cell
    for mr0, mc0, mr1, mc1 in clipped:
        for r in range(mr0, mr1 + 1):
            cols = by_row.get(r, [])
            for c in cols[bisect.bisect_left(cols, mc0) : bisect.bisect_right(cols, mc1)]:
                if (r, c) != (mr0, mc0):
                    covered.add((r, c))
    cells: list[TableCell] = []
    for r, c in sorted(places - covered):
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
    from openpyxl.utils import get_column_letter

    core = _checked_core(data, options)
    sheets = _open(_read_xlsx, data)
    builder = _Builder(options)

    def ref(box: Box) -> str:
        r0, c0, r1, c1 = box
        first = f"{get_column_letter(c0)}{r0}"
        return first if (r0, c0) == (r1, c1) else f"{first}:{get_column_letter(c1)}{r1}"

    for sheet in sheets:
        values = sheet.values
        if not values:
            continue
        if sheet.state == "veryHidden":  # no menu shows it, only code (ING-095)
            builder.vanished(1)
            continue
        title = sheet.title
        builder.reset_path()
        builder.heading(title, 1, {"sheet": title})
        named = [(box, name, header) for box, name, header in sheet.tables]
        items: list[tuple[int, int, str, Any]] = []
        if not builder.tables_on:  # ING-131: every row is a paragraph, as outside a table
            by_row: dict[int, list[int]] = {}
            for r, c in values:
                by_row.setdefault(r, []).append(c)
            for r, cols in by_row.items():
                items.append((r, min(cols), "row", (r, sorted(cols))))
        elif named:
            inside = [box for box, _, _ in named]
            loose: dict[int, list[int]] = {}
            for r, c in values:
                if not any(a <= r <= c2 and b <= c <= d for a, b, c2, d in inside):
                    loose.setdefault(r, []).append(c)
            for r, cols in loose.items():
                items.append((r, min(cols), "row", (r, sorted(cols))))
            for box, name, header in named:
                clipped = _clip(box, values)
                if clipped is not None:  # a table with no text takes no number (ING-112)
                    items.append((box[0], box[1], "table", (clipped, name, header)))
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
            grid = _xlsx_grid(values, sheet.merges, box, header)
            if grid is None:
                builder.drop_table(title)
                continue
            rows_n, cols_n, cells = grid
            native: dict[str, object] = {"sheet": title, "cell_range": ref(box)}
            path = builder.path
            if name is not None:
                native["table_name"] = name
                path = (*path, name)
            builder.table(rows_n, cols_n, header, cells, native, path=path, name=title)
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
