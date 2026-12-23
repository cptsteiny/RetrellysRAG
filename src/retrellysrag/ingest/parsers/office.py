"""The Word, PowerPoint and Excel parsers (spec 03 section 8.3; ING-095, ING-103, ING-112,
ING-147, ING-333; spec 01 section 7.2, DAT-003, DAT-120, DAT-121; spec 15 SEC-092).

One module serves `docx`, `pptx` and `xlsx` (`xlsm` is `xlsx`); `create_parser(format_id)` returns
the parser of one format. The third-party libraries (`python-docx` and `python-pptx` open their
packages; `openpyxl` gives the Excel parser pure functions of one value: a date serial, a number
format, a cell address; `lxml` reads every part the parser reads itself) are imported inside
`parse`, never at module level (the parent reads only the parser's name and version,
`ingest.parsers`); the version holds the installed library's version, so an upgrade marks
documents stale (ING-045).

**Safety.** The archive goes through `security.zipcheck.check_zip` first (SEC-092: total size,
expansion ratio, member names; the limits are `ingest.limits.max_archive_bytes` and
`.max_archive_ratio` in `ParseOptions`). Nothing in the file is executed: no macro (`keep_vba`
stays off), no formula (a cell's value is the one Excel cached, its `<v>`), no field, no
embedded object; no external link is followed and no sub-resource is fetched. The core-properties
part is the one the package relationship in `_rels/.rels` names (type ending
`/metadata/core-properties`), else `docProps/core.xml`; every part the parser reads itself is read
with the `lxml` options of SEC-091. **No DTD** (SEC-091; owner, 2026-12-21; U16-Y1): every member
the parser or a library reads, `[Content_Types].xml` and the relationships parts included, is
scanned before `libxml2` reads it (`_check_prolog`): its prolog, decoded as `libxml2` would
decode it (a byte order mark, UTF-16 or UTF-32 found by its first characters, a declared
encoding), may hold only white space, the XML declaration, comments and processing
instructions before the root element. A DOCTYPE in any case, any other `<!`, a prolog that does
not start with `<`, an XML declaration that does not close within `_MAX_DECLARATION` characters,
and, on a member read byte by byte or after a UTF-8 byte order mark, a declared encoding off the
allow-list `_DECLARABLE` (UTF-8, US-ASCII and single-byte ASCII supersets; every multi-byte
encoding is off it, U16-Z1) fail `malformed_xml`: `libxml2` 2.12 and later read a member with a
UTF-8 byte order mark as UTF-8 whatever it declares, but older releases switched to the declared
encoding, so the scan does not rely on it (FB-S3). Office writes no DTD; without one every
entity is predefined or a character reference, which `libxml2` folds into the text, so no
entity-reference or declaration node exists for the count to miss.

**Bounded work** (ING-103, SEC-092's intent). Every step of a parse, inside the libraries
too, is bounded by a charge to one work counter (`_Work`), so the work and memory of a document are
bounded by `MAX_DOCUMENT_WORK` whatever the file's shape (owner, 2026-12-18 and 2026-12-19):

- *Parts are counted before a library builds them.* `python-docx` and `python-pptx` build into
  a tree each part they load whose content type their part factory maps to an XML part class
  (`PartFactory.part_type_for`), with `[Content_Types].xml` and every relationships part; any
  other part they keep as bytes. `python-docx`'s loader also tests each relationship against a
  list of the parts it visited. Before either opens a package, a package of more than
  `MAX_PACKAGE_PARTS` members is refused, and each member the library would build is read by a
  streaming pass (`lxml`'s `iterparse` with the options of SEC-091) that charges every element,
  comment, processing instruction and namespace declaration, frees each element once it ends,
  counts every node (each of those and each attribute; with no DTD these are all the nodes a
  tree holds) against `MAX_LIBRARY_NODES` and every relationship against `MAX_RELATIONSHIPS`,
  `[Content_Types].xml`'s entries as they are read, and refuses a relationships part that states
  one `Id` twice (`malformed_xml`); over a cap the document is `document_too_large`, before any
  tree is built (U16-V3, U16-V4, U16-X1, U16-Y4). The text of a tree is not counted: the parse
  process's memory limit bounds it. The core properties, the package relationships and every
  Excel part are read only by that streaming reader: Excel's content types, workbook,
  relationships, shared strings, styles, worksheets and table parts are read by the parser
  itself, not by `openpyxl` (whose row builder held a whole row, and every element it did not
  know, before the first charge: U16-T2). A worksheet row of more cells than a sheet has
  columns (`MAX_ROW_CELLS`, 16,384) is refused as it arrives.
- *Each part is read once into the parser's own records.* Word's styles part is indexed once:
  each style's children are walked once, charged, for its `basedOn`, name, own `w:vanish`,
  numbering, band sizes and conditional formats, and its chain, values and table rules are
  resolved once per style. A paragraph's, run's, table's, row's and cell's own properties are
  read by one charged walk of its children. A slide's shapes are read once into records (id,
  hidden, placeholder, text, table), the title among them; a notes part once however many slides
  name it. No library lookup runs per paragraph, run, table or shape (U16-T1):
  `tests/ingest/parsers/test_office_work.py` refuses an `lxml` search, a `python-docx` or
  `python-pptx` lookup property and a library import outside the listed entry points.
- *Every loop is charged* one step before each item (a member, relationship, part, element,
  style, step along a `basedOn` chain, conditional format, row, cell, merge, shape, slide, sheet,
  paragraph), and one step for every `_CHARS_PER_STEP` characters a step scans or copies; the
  same test fails on any loop it cannot see charged and lists what it cannot see.
- *A value is scanned where it is stated, not once per item that names it* (U16-V2): each Excel
  relationship is resolved once (its type searched, its target resolved and looked up, its part
  name normalized, one object for each name), and each `<sheet>` and `<tablePart>` entry reads
  that record. A library function whose work grows faster than its input is given only a
  bounded input (U16-V1): a number format code over `MAX_FORMAT_CODE` characters is neither a
  date nor a duration and never reaches `openpyxl`'s check, and a code that does is charged a
  step for each character.

A part is read once however often the file lists it: a worksheet part that several `<sheet>`
entries name, a table part that several `<tablePart>` entries name, a slide part that several
`p:sldId` entries name (the first entry). A range the file states is never walked position by
position: an Excel sheet is read as the cells it stores (no merge, hyperlink or comment range is
expanded), a used range and a named table's `ref` are clipped to the extent of the stored cells
that hold text, a merge to its table, and a Word `w:gridSpan` to the columns of `w:tblGrid`. One
element is built whole before it is charged (a start tag with its attributes and namespace
declarations, a text node up to `libxml2`'s 10 MB limit): that much is bounded by the part's
size, not by the counter. Three limits:

- *A table* of more than `MAX_TABLE_CELLS` positions, or whose cells' spans (an Excel table's
  merges) cover more than that many positions counted with repeats (spans that overlap), is
  dropped with the warning `table_too_large=<position>` and the rest of the document is read
  (U16-R6). The position is never document text (U16-S7): Excel `sheet:<i>/table:<j>` (the
  sheet's place among the workbook's `<sheet>` entries and the table's among the sheet's
  `<tablePart>` entries, the used range of a sheet with none being `table:0`), Word `table:<n>`
  (`native.table`), PowerPoint `table:<n>` (the table's place among the deck's tables read, in
  reading order); each from 0. An Excel table's size is checked before its grid is built, and a
  merge visits only the rows of its range that hold a stored cell (U16-S2). A dropped table takes
  no table number; its hidden runs count as a table that vanished whole.
- *The document's text*: every block is counted as it is added, before its text is built: its
  characters (a table's serialized text, ING-141, counted from its cells: a merged or spanned
  cell's text once for every position it fills; a row read as a paragraph from its cells'
  lengths) against `MAX_DOCUMENT_CHARS`, and a table's positions (rows x columns) against
  `MAX_DOCUMENT_POSITIONS`. Table text is built only once the whole document is within both, so
  a refused document builds none (U16-R1).
- *The document's work*, `MAX_DOCUMENT_WORK` steps, as above.

Over any document limit the document fails `ING_PARSE_FAILED` with `detail.cause`
`document_too_large`.

**Errors.** A file the libraries cannot open is `ING_PARSE_FAILED` with `detail.cause` from an
allow-list: `archive_total_size`, `archive_ratio`, `archive_member_name` (SEC-092), `not_a_zip`
(`zipfile.BadZipFile`, which an encrypted Office file also is: it is a compound file),
`malformed_xml` (`lxml.etree.XMLSyntaxError`, or the `xml.etree` `ParseError`; also a Word or
PowerPoint relationships part stating one `Id` twice) and `missing_part`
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
property (ECMA-376 Part 1, 17.7.3), read as Word reads it: the run's own `w:vanish` decides when it
states one; else on in the document defaults (`w:docDefaults/w:rPrDefault`) is on; else three
style levels, the table's, the paragraph style's and the character style's, each the first value
its `basedOn` chain states. A paragraph style that states a value sets the level to it, replacing
the table's level instead of toggling it ([MS-OI29500] 2.1.258); with none the table's level
stands (off outside a table). The character style then toggles that level (XOR), so a hidden
paragraph style and a hidden character style cancel. A table's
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

import contextlib
import importlib.metadata
import io
import posixpath
import re
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import IO, TYPE_CHECKING, Any

from retrellysrag.ingest.blocks import (
    Block,
    ParseResult,
    RawDate,
    TableCell,
    TableGrid,
    superseded,
)
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.tables import WIDE_COLUMNS, serialize_rows, tables_enabled
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.zipcheck import ArchiveRefused, check_zip

if TYPE_CHECKING:
    from lxml.etree import _Element as Element

__all__ = ["OfficeParser", "create_parser"]

PARSER_REVISION = "11"  # the logic of this module; the library's version is added to it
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
# [CAL] ING-103 (owner, 2026-12-18 and 2026-12-19): the most steps one document's parse may take
# (module docstring, `_Work`), every element of every part read counted. Large real-shaped
# documents stay at about a sixth of it or less (measured on one laptop, untraced, FB-U16e's
# report): a 40,000 x 26 sheet (1.04 million cells, the largest table the cell limit keeps) 10.4
# million steps in 6.7 s; ten sheets of 5,000 x 10, 5.1 million in 2.6 s; a 3,000-paragraph Word
# document with 50 tables, 0.34 million; a 200-slide deck, 0.15 million. A step cost 0.45 to 0.72
# microseconds with the libraries' own work included, so at those rates the limit holds a parse
# to under a minute, under the parse timeout.
MAX_DOCUMENT_WORK = 2**26
_CHARS_PER_STEP = 64  # the characters one step may scan or copy (a C loop over text)
# [LIT] ING-103 (U16-T2): Excel's columns, so the most cells one worksheet row can hold
# (Microsoft, "Excel specifications and limits": 16,384 columns). A row of more is refused.
MAX_ROW_CELLS = 16_384
# [CAL] ING-103 (U16-V4, U16-X1; owner, 2026-12-19 and 2026-12-20): the most nodes (elements,
# attributes, namespace declarations, comments and processing instructions) the members a Word or
# PowerPoint library builds into trees may hold, counted before it builds them. Measured on one
# laptop (FB-U16g's report), whole parses at the budget under the parse child's 64 MiB answer
# budget: empty elements 199 MiB, three attributes an element 313 MiB, namespace declarations 199
# MiB, comments 223 MiB, the most paragraphs the answer allows with attributes for the rest 393
# MiB; all under the parse process's limit (its memory at the request plus 512 MiB plus the
# input). Honest Word files in Word's own markup reach it at about 227 pages of dense tables (40 x
# 7 figures a page; 187 with run sizes), 2,660 pages of directly formatted prose, 6,280 of styled
# prose, each at 321 to 406 MiB; PowerPoint, 200 slides, 39,000 nodes.
MAX_LIBRARY_NODES = 1_500_000
# [CAL] ING-103 (U16-V3): the most members a Word or PowerPoint package may hold, and the most
# relationships its members may state. `python-docx`'s loader tests each relationship against a
# list of the parts it visited (about 7.5 ns a pair, measured) and holds about 1.2 KB for each
# relationship while it loads: at both caps about 1.5 s and 35 MB, from a file of over 1 MB (a
# member costs at least about 90 bytes of the zip's directories). A 200-slide deck holds 839
# members and 1,035 relationships; a deck reaches the member cap at about 2,000 slides.
MAX_PACKAGE_PARTS = 10_000
MAX_RELATIONSHIPS = 20_000
# [CAL] ING-103 (U16-V1): the longest number format code that is classified as a date or a
# duration; a longer one is neither, and `openpyxl` never sees it. Its check is quadratic in a
# code's length (measured: a code of 255 `[` 25 microseconds, of 1,024 250, of 100,000 1.7 s),
# so a classified code is charged a step for each of its characters. Real codes run to tens of
# characters (the longest of `openpyxl`'s built-in formats is 55).
MAX_FORMAT_CODE = 255
FLAG_HIDDEN = "hidden_text_dropped"  # ING-095

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_PR = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_SML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_PML = "http://schemas.openxmlformats.org/presentationml/2006/main"
_DML = "http://schemas.openxmlformats.org/drawingml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_ON = frozenset({"1", "true", "on"})  # ST_OnOff values that mean on
_DC = "http://purl.org/dc/elements/1.1/"
_DCTERMS = "http://purl.org/dc/terms/"
_HEADING = re.compile(r"^Heading ([1-9])$")
# The options of SEC-091 for every part the parser reads itself: no entity expansion, no
# network, no DTD, no huge tree (libxml2's limits stay).
_SEC_091 = {"resolve_entities": False, "no_network": True, "load_dtd": False, "huge_tree": False}

# The library each format needs, by its distribution name (the parser's name and version).
_LIBRARY = {"docx": "python-docx", "pptx": "python-pptx", "xlsx": "openpyxl"}


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


class _Work:
    """The work counter of one document (ING-103; owner, 2026-12-18): each step of every loop of
    this module, and each element of every part read, is charged before it is done, and a
    document past `MAX_DOCUMENT_WORK` steps fails `document_too_large`. `each` charges one step
    before it yields each item; `chars` charges the characters a step scans or copies."""

    __slots__ = ("done",)

    def __init__(self) -> None:
        self.done = 0

    def charge(self, steps: int = 1) -> None:
        self.done += steps
        if self.done > MAX_DOCUMENT_WORK:
            raise _failed("document_too_large")

    def each[T](self, items: Iterable[T]) -> Iterator[T]:
        for item in items:
            self.charge()
            yield item

    def chars(self, count: int) -> None:
        self.charge(count // _CHARS_PER_STEP)

    def strip(self, text: str) -> str:
        """`text.strip()`, charged for the characters it may copy."""
        self.chars(len(text))
        return text.strip()


def _too_large(positions: int) -> bool:
    """A table of more positions than `MAX_TABLE_CELLS` is dropped (ING-103, U16-R6)."""
    return positions > MAX_TABLE_CELLS


# --- the streaming reader: every element charged as it arrives, freed once it ends ------------


def _events(
    source: IO[bytes], work: _Work, *, declarations: bool = False
) -> Iterator[tuple[str, Any]]:
    """Each event of the XML in `source`, in document order: `start` and `end` of every element,
    `comment` and `pi`, and with `declarations` a `start-ns` for each namespace declaration (its
    `(prefix, uri)`, before the `start` of the element that declares it), read with the options of
    SEC-091, one step charged for each element (at its start), comment, processing instruction
    and declaration. Once the caller resumes after an end, a comment or a processing instruction,
    the node is cleared and unlinked from its parent, so the tree held is the open elements and
    the attributes they carry: memory does not grow with the part. An element's text is whole at
    its end, its attributes at its start. A malformed part raises `XMLSyntaxError`."""
    from lxml import etree

    kinds = ("start", "end", "comment", "pi", *(("start-ns",) if declarations else ()))
    for event, element in etree.iterparse(source, events=kinds, **_SEC_091):
        if event != "end":
            work.charge()
        yield event, element
        if event in ("start", "start-ns"):
            continue
        parent = element.getparent()
        if event == "end":
            element.clear()
        if parent is not None:
            parent.remove(element)


_RELATIONSHIP = f"{{{_PR}}}Relationship"


_CONTENT_TYPES = "[Content_Types].xml"
_CT_OVERRIDE = f"{{{_CT}}}Override"
_CT_ENTRIES = frozenset({_CT_OVERRIDE, f"{{{_CT}}}Default"})


def _built_types(format_id: str, work: _Work) -> frozenset[str]:
    """The content types whose parts `python-docx` (`docx`) or `python-pptx` (`pptx`) builds into
    a tree: those its part factory (`PartFactory.part_type_for`) maps to an XML part class. A
    part of any other content type the library keeps as bytes (Word's `stylesWithEffects`, its
    theme, custom XML, a picture)."""
    if format_id == "docx":
        from docx.opc.part import PartFactory as DocxFactory
        from docx.opc.part import XmlPart as DocxXmlPart

        registry: Mapping[str, type] = DocxFactory.part_type_for
        xml_part: type = DocxXmlPart
    else:
        from pptx.opc.package import PartFactory as PptxFactory
        from pptx.opc.package import XmlPart as PptxXmlPart

        registry = PptxFactory.part_type_for
        xml_part = PptxXmlPart
    return frozenset(
        content_type
        for content_type, part_class in work.each(registry.items())
        if issubclass(part_class, xml_part)
    )


def _built_by_library(
    name: str, overrides: Mapping[str, str], defaults: Mapping[str, str], built: frozenset[str]
) -> bool:
    """Whether the library builds the member `name` into a tree when it loads it:
    `[Content_Types].xml`, a relationships member, or a part whose content type (its override,
    else its extension's default, as the libraries look it up) is one it builds."""
    if name == _CONTENT_TYPES or name.lower().endswith(".rels"):
        return True
    partname = "/" + name.lower()
    content_type = overrides.get(partname)
    if content_type is None:
        content_type = defaults.get(_extension(partname))
    return content_type in built


def _lowered(text: str, work: _Work) -> str:
    """`text.lower()`, charged for the characters it copies."""
    work.chars(len(text))
    return text.lower()


def _extension(partname: str) -> str:
    """A part name's extension as the libraries read it (`PackURI.ext`): no dot, "" for none."""
    extension = posixpath.splitext(partname)[1]
    return extension[1:] if extension.startswith(".") else extension


class _PackageCount:
    """The nodes and relationships of a Word or PowerPoint package counted so far
    (`_count_parts`): past `MAX_LIBRARY_NODES` nodes or `MAX_RELATIONSHIPS` relationships the
    package fails `document_too_large`, as the node arrives."""

    __slots__ = ("nodes", "relationships")

    def __init__(self) -> None:
        self.nodes = 0
        self.relationships = 0

    def add(self, event: str, element: Any, ids: set[str], work: _Work) -> None:
        """Count one event of `_events` (an element at its start, an attribute, a namespace
        declaration, a comment, a processing instruction); `ids` holds the relationship ids the
        member has stated, and one stated twice fails `malformed_xml`."""
        if event == "end":
            return
        self.nodes += 1
        if event == "start":
            self.nodes += len(element.attrib)
            if element.tag == _RELATIONSHIP:
                self.relationships += 1
                if self.relationships > MAX_RELATIONSHIPS:
                    raise _failed("document_too_large")
                rel_id = element.get("Id") or ""
                work.chars(len(rel_id))  # hashed and compared once
                if rel_id in ids:
                    raise _failed("malformed_xml")
                ids.add(rel_id)
        if self.nodes > MAX_LIBRARY_NODES:
            raise _failed("document_too_large")


def _content_types(
    archive: zipfile.ZipFile, work: _Work, count: _PackageCount
) -> tuple[dict[str, str], dict[str, str]]:
    """`[Content_Types].xml`'s overrides by part name and defaults by extension, both lowered,
    as the libraries read them (the last of a name or an extension kept: both fill a dict in
    order), each node counted (`count`) as it is read. Only an entry that names a member of the
    package, or an extension one has, is kept, so the dicts hold at most a few entries a member
    (U16-Y4). Empty when the package has none (the library then refuses it); a damaged member is
    `malformed_xml`."""
    from lxml import etree

    overrides: dict[str, str] = {}
    defaults: dict[str, str] = {}
    names = set(work.each(archive.namelist()))
    if _CONTENT_TYPES not in names:
        return overrides, defaults
    parts = {_lowered("/" + name, work) for name in work.each(names)}
    extensions = {_extension(part) for part in work.each(parts)}
    ids: set[str] = set()
    depth = 0
    with _opened(archive, _CONTENT_TYPES, work) as source:
        try:
            for event, element in _events(source, work, declarations=True):
                count.add(event, element, ids, work)
                if event == "start":
                    depth += 1
                elif event == "end":
                    if depth == 2 and element.tag in _CT_ENTRIES:
                        override = element.tag == _CT_OVERRIDE
                        key = (element.get("PartName" if override else "Extension") or "").lower()
                        value = element.get("ContentType") or ""
                        work.chars(2 * len(key) + len(value))
                        if key in (parts if override else extensions):  # names a member
                            (overrides if override else defaults)[key] = value
                    depth -= 1
        except etree.XMLSyntaxError:
            raise _failed("malformed_xml") from None
    return overrides, defaults


def _count_parts(archive: zipfile.ZipFile, work: _Work, built: frozenset[str]) -> None:
    """Count the package before `python-docx` or `python-pptx` opens it (they parse each XML part
    they load whole into a tree, and `python-docx`'s loader is quadratic in relationships and
    parts: U16-V3, U16-V4). A package of more than `MAX_PACKAGE_PARTS` members fails
    `document_too_large` before any member is read. Then every member the library builds into a
    tree (`_built_by_library`: `[Content_Types].xml`, read first, every relationships member,
    every part of a content type in `built`) is streamed (`_events`, after the prolog scan of
    `_opened` refused any DOCTYPE), and every node of it, each element, attribute, namespace
    declaration, comment and processing instruction, is counted against `MAX_LIBRARY_NODES` and
    every relationship against `MAX_RELATIONSHIPS` (`_PackageCount`): over either the package
    fails `document_too_large`, before any tree is built (U16-X1; owner, 2026-12-20). With no
    DTD, every node `libxml2` builds is one `_events` reports (U16-Y1). A member the library keeps
    as bytes is not read. A counted member the streaming reader cannot read fails `malformed_xml`:
    the libraries parse a member whole, and read some forms the streaming reader does not (UTF-32
    with a byte order mark), so a member skipped here could be built uncounted (FB-U16h)."""
    from lxml import etree

    names = archive.namelist()
    if len(names) > MAX_PACKAGE_PARTS:
        raise _failed("document_too_large")
    count = _PackageCount()
    overrides, defaults = _content_types(archive, work, count)
    for name in work.each(names):
        work.chars(2 * len(name))  # lowered and looked up once
        if name == _CONTENT_TYPES or not _built_by_library(name, overrides, defaults, built):
            continue
        ids: set[str] = set()  # the relationship ids this member states
        with _opened(archive, name, work) as source:
            try:
                for event, element in _events(source, work, declarations=True):
                    count.add(event, element, ids, work)
            except etree.XMLSyntaxError:
                raise _failed("malformed_xml") from None


# [CAL] U16-Y1: the bytes the prolog scan reads at a time, and the longest XML declaration it
# reads (a real one is about 55 characters).
_PROLOG_CHUNK = 65_536
_MAX_DECLARATION = 1_024
# The first bytes of a member and the encoding `libxml2` reads it in (XML 1.0, appendix F): a
# byte order mark (skipped), else UTF-32 or UTF-16 found by the first characters `<` or `<?`; any
# other start is read as an encoding that writes markup as ASCII. Longest first. (`libxml2` reads
# no UTF-32 with a byte order mark; such a member starts with a byte that is not `<` and is
# refused.)
_SIGNATURES = (
    (b"\x00\x00\x00<", "utf-32-be", 0),
    (b"<\x00\x00\x00", "utf-32-le", 0),
    (b"\xef\xbb\xbf", "utf-8", 3),
    (b"\xfe\xff", "utf-16-be", 2),
    (b"\xff\xfe", "utf-16-le", 2),
    (b"\x00<\x00?", "utf-16-be", 0),
    (b"<\x00?\x00", "utf-16-le", 0),
)
# [CAL] U16-Z1: the encodings a member read byte by byte, or after a UTF-8 byte order mark (FB-S3),
# may declare, by their names with case, `-`, `_` and white space dropped. Each is UTF-8 or a
# single-byte ASCII superset in which, as `libxml2` decodes it (checked by
# `test_allowed_single_byte_encodings_read_one_byte_as_one_character__SEC_091`), every byte below
# 0x80 is that ASCII character and no byte combines with the next: the scan then reads the markup
# `libxml2` reads. UTF-8 qualifies as its multi-byte sequences use bytes from 0x80 only. Listed:
# US-ASCII, ISO-8859-1 to -16 (there is no -12), windows-1250 to -1257 but -1255, and the aliases
# of them `libxml2` accepts. Off the list: every multi-byte encoding (in JOHAB a lead byte takes
# `?`, `<` or `>` as its second byte; Shift_JIS, EUC, GB, Big5, ISO-2022 and UTF-7 likewise or by
# shift sequences) and windows-1255 and -1258, whose decoders compose a letter with a following
# mark. Office writes UTF-8 or UTF-16, which is found by its first characters.
_DECLARABLE = frozenset(
    {
        "UTF8",
        *("USASCII", "ASCII", "ANSIX3.41968", "ISO646US", "US"),
        *(f"ISO8859{n}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16)),
        *(f"LATIN{n}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 10)),
        *(f"L{n}" for n in (1, 2, 3, 4, 5, 6, 7, 8, 10)),
        *("CYRILLIC", "ARABIC", "GREEK", "HEBREW"),
        *("IBM819", "CP819", "ISOIR100", "CSISOLATIN1"),
        *(f"WINDOWS{n}" for n in (1250, 1251, 1252, 1253, 1254, 1256, 1257)),
        *(f"CP{n}" for n in (1250, 1251, 1252, 1253, 1254, 1256, 1257)),
    }
)
_NAME_SEPARATORS = re.compile(r"[-_\s]")


def _declared_encoding_allowed(encoding: str) -> bool:
    """Whether a member read byte by byte or after a UTF-8 byte order mark may declare
    `encoding` (`_DECLARABLE`)."""
    return _NAME_SEPARATORS.sub("", encoding).upper() in _DECLARABLE


_ENCODING = re.compile(r"""encoding\s*=\s*["']([^"']*)["']""")
_SPACE = " \t\r\n"


class _Prolog:
    """The text of a member from its start, decoded as `libxml2` would read it, held one chunk
    at a time: `text` is what is not yet scanned."""

    def __init__(self, source: IO[bytes], work: _Work) -> None:
        import codecs

        self.source = source
        self.work = work
        head = source.read(4)
        self.codec: str | None = None
        skip = 0
        for lead, codec, length in _SIGNATURES:
            if head.startswith(lead):
                self.codec, skip = codec, length
                break
        self.decoder = codecs.getincrementaldecoder(self.codec or "latin-1")()
        self.eof = False
        self.text = self._decode(head[skip:])

    def _decode(self, data: bytes, final: bool = False) -> str:
        try:
            return str(self.decoder.decode(data, final))
        except UnicodeDecodeError:
            raise _failed("malformed_xml") from None

    def more(self, keep: int) -> bool:
        """Read the next chunk, keeping the last `keep` characters of the text not scanned;
        False at the end of the member."""
        if self.eof:
            return False
        chunk = self.source.read(_PROLOG_CHUNK)
        self.work.chars(len(chunk))
        tail = self.text[len(self.text) - keep :] if keep else ""
        if not chunk:
            self.eof = True
            self.text = tail + self._decode(b"", final=True)
            return bool(self.text)
        self.text = tail + self._decode(chunk)
        return True

    def until(self, end: str, start: int) -> bool:
        """Drop the text through the first `end` at or after `start` (reading on as needed);
        False when the member ends first."""
        while True:
            self.work.charge()
            _, found, rest = self.text[start:].partition(end)
            if found:
                self.text = rest
                return True
            start = 0
            if not self.more(len(end) - 1):
                return False

    def ahead(self, count: int) -> str:
        """The next `count` characters not scanned (fewer at the end of the member)."""
        while len(self.text) < count and self.more(len(self.text)):
            self.work.charge()
        return self.text[:count]


def _check_prolog(source: IO[bytes], work: _Work) -> None:
    """Refuse a member that states a DTD, before `libxml2` reads it (owner, 2026-12-21; U16-Y1):
    its prolog is read in the encoding `libxml2` would use (`_Prolog`) up to the start of its
    root element, past white space, the XML declaration, comments and processing instructions;
    any other `<!` (a DOCTYPE, whatever its case) fails `malformed_xml`, as does a prolog that
    does not start with `<` (not XML, or an encoding `libxml2` would read some other way), an XML
    declaration that does not close within `_MAX_DECLARATION` characters, and, on a member read
    byte by byte or after a UTF-8 byte order mark, a declared encoding off the allow-list
    `_DECLARABLE` (U16-Z1: in JOHAB a lead byte takes `?` as its second byte, hiding an
    instruction's end from a byte-by-byte scan; FB-S3: a `libxml2` before 2.12 switched to the
    declared encoding after a UTF-8 byte order mark). A
    member that ends before its root is left to `libxml2`, which refuses it."""
    prolog = _Prolog(source, work)
    first = True
    while True:
        work.charge()
        stripped = prolog.text.lstrip(_SPACE)
        work.chars(len(prolog.text) - len(stripped))
        prolog.text = stripped
        if not stripped:
            if not prolog.more(0):
                return
            continue
        if stripped[0] != "<":
            raise _failed("malformed_xml")
        opening = prolog.ahead(6)
        if opening.startswith("<?"):
            if first and opening.startswith("<?xml") and opening[5:6] in ("", *_SPACE, "?"):
                declaration, found, _ = prolog.ahead(_MAX_DECLARATION).partition("?>")
                if not found:
                    raise _failed("malformed_xml")
                match = _ENCODING.search(declaration)
                if (
                    match is not None
                    and prolog.codec in (None, "utf-8")
                    and not _declared_encoding_allowed(match.group(1))
                ):
                    raise _failed("malformed_xml")
            if not prolog.until("?>", 2):
                return
        elif opening.startswith("<!--"):
            if not prolog.until("-->", 4):
                return
        elif opening.startswith("<!"):
            raise _failed("malformed_xml")  # a DOCTYPE, or a declaration outside any element
        else:
            return  # the root element's start tag: no DTD can follow it
        first = False


@contextlib.contextmanager
def _opened(archive: zipfile.ZipFile, name: str, work: _Work) -> Iterator[IO[bytes]]:
    """The member `name`, opened for `libxml2` once its prolog scan found no DTD
    (`_check_prolog`)."""
    with archive.open(name) as scanned:
        _check_prolog(scanned, work)
    with archive.open(name) as source:
        yield source


def _read_part(archive: zipfile.ZipFile, name: str, work: _Work) -> Iterator[tuple[str, Element]]:
    """The charged events of one member (`_events`), after its prolog scan (`_opened`); a
    malformed member is `malformed_xml`."""
    from lxml import etree

    with _opened(archive, name, work) as source:
        try:
            yield from _events(source, work)
        except etree.XMLSyntaxError:
            raise _failed("malformed_xml") from None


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


def _checked_core(
    data: bytes, options: ParseOptions, work: _Work, *, built: frozenset[str] | None
) -> _Core:
    """SEC-092's check of the archive, then its core properties, and with `built` (the content
    types the library builds into trees) the package counted before the library opens it
    (`_count_parts`); the archive is closed."""
    archive = _check_archive(data, options)
    try:
        core = _core(archive, work)
        if built is not None:
            _count_parts(archive, work, built)
        return core
    finally:
        archive.close()


@dataclass(frozen=True)
class _Core:
    doc_title: str | None = None
    author: str | None = None
    dates: tuple[RawDate, ...] = ()
    properties: Mapping[str, object] | None = None


class _Members:
    """The archive's member names, read once: a part name is found as written, else as the first
    member equal to it without regard to case (part names compare so)."""

    def __init__(self, archive: zipfile.ZipFile, work: _Work) -> None:
        self.exact: set[str] = set()
        self.folded: dict[str, str] = {}
        for name in work.each(archive.namelist()):
            self.exact.add(name)
            self.folded.setdefault(name.casefold(), name)

    def find_part(self, name: str) -> str | None:
        return name if name in self.exact else self.folded.get(name.casefold())


def _core_part(archive: zipfile.ZipFile, work: _Work) -> str | None:
    """The core-properties part: the target of the first package relationship whose type ends in
    `/metadata/core-properties` (Open Packaging Conventions) and that names a member, else
    `docProps/core.xml`; None when the archive holds neither. A damaged `_rels/.rels` is a
    `malformed_xml` failure (the whole part is read)."""
    members = _Members(archive, work)
    rels = members.find_part("_rels/.rels")
    found: str | None = None
    if rels is not None:
        for event, element in _read_part(archive, rels, work):
            if event != "end" or element.tag != f"{{{_PR}}}Relationship" or found is not None:
                continue
            if (element.get("Type") or "").endswith("/metadata/core-properties"):
                target = posixpath.normpath((element.get("Target") or "").lstrip("/"))
                found = members.find_part(target)
    return found if found is not None else members.find_part("docProps/core.xml")


_CORE_FIELDS = (
    (_DC, "title"),
    (_DC, "creator"),
    (_DCTERMS, "created"),
    (_DCTERMS, "modified"),
    (_DC, "subject"),
    (_CP, "keywords"),
    (_DC, "description"),
    (_CP, "lastModifiedBy"),
    (_CP, "category"),
)


def _core(archive: zipfile.ZipFile, work: _Work) -> _Core:
    """The core properties as the file states them (the part `_core_part` names): the text of
    the first child of the root with each name, null when the part or the element is absent or
    empty (DAT-003). A damaged part is a `malformed_xml` failure, as the libraries would also
    refuse the package."""
    part = _core_part(archive, work)
    if part is None:
        return _Core()
    wanted = {f"{{{namespace}}}{name}" for namespace, name in _CORE_FIELDS}
    values: dict[str, str] = {}
    depth = 0
    for event, element in _read_part(archive, part, work):
        if event == "start":
            depth += 1
        elif event == "end":
            if depth == 2 and element.tag in wanted and element.tag not in values:
                values[element.tag] = work.strip(element.text or "")
            depth -= 1

    def text(namespace: str, name: str) -> str | None:
        return values.get(f"{{{namespace}}}{name}") or None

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


def _digits(n: int, work: _Work) -> int:
    """The digits of the numbers 1 to `n` written out."""
    total, low, width = 0, 1, 1
    while low <= n:
        work.charge()
        total += (min(n, low * 10 - 1) - low + 1) * width
        low, width = low * 10, width + 1
    return total


def _cell_size(text: str, work: _Work) -> int:
    """At least the length of `text` written as a cell (a `|` gains a backslash; line breaks only
    shrink)."""
    work.chars(len(text))
    return len(text) + text.count("|")


def _table_chars(
    rows: int, columns: int, header_rows: int, cells: Sequence[TableCell], wide: int, work: _Work
) -> int:
    """At least the length of the table's serialized text (`tables.serialize_rows` joined by line
    breaks, ING-141), counted from its cells without building it: each cell's text once for every
    position it covers (with repeats where spans overlap), plus the separators of every row; in
    the wide form the column names in every row (a name is its last header row's cell, else its
    number: both are counted). Exact for a narrow table whose cells hold no `|`, no line break and
    no overlapping spans."""
    values = sum(
        _covered(cell, rows, columns) * _cell_size(cell.text, work) for cell in work.each(cells)
    )
    if columns > wide:
        names = _digits(columns, work)
        header = min(header_rows, rows)
        if header > 0:
            last = header - 1
            names += sum(
                _width(cell, columns) * _cell_size(cell.text, work)
                for cell in work.each(cells)
                if cell.row <= last < cell.row + cell.row_span
            )
        per_row = names + 4 * columns  # `name: value` and `; ` between them
    else:
        per_row = 3 * columns + 1  # `| ` ... ` | ` ... ` |`
    return values + rows * per_row + max(rows - 1, 0)


class _Builder:
    """Collects the blocks of one document: heading path, table numbering, dropped content, and
    the document's budgets and work counter."""

    def __init__(self, options: ParseOptions, work: _Work) -> None:
        self.work = work
        self.blocks: list[Block] = []
        self.wide = _wide_columns(options)
        self.tables_on = tables_enabled(options)  # ING-131
        self.table_count = 0
        self.dropped = 0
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
        return tuple(text for _, text in self.work.each(self._stack))

    def _charge(self, positions: int, chars: int) -> None:
        """Count a block against the document budget; over it, the document fails (U16-R1)."""
        self.positions += positions
        self.chars += chars
        if self.positions > MAX_DOCUMENT_POSITIONS or self.chars > MAX_DOCUMENT_CHARS:
            raise _failed("document_too_large")

    def drop_table(self, label: str, dropped: int = 0) -> None:
        """A table above the cell limit: dropped, with its warning (U16-R6); hidden runs it held
        count as for a table that vanished whole, both neighbours flagged (U16-S8)."""
        self.warnings.append(f"table_too_large={label}")
        if dropped:
            self.vanished(dropped)

    def add(self, block: Block, *, dropped: int = 0, cost: tuple[int, int] | None = None) -> None:
        """Append `block`, counted against the budget: `cost` (positions, characters) for a block
        counted before it was built, else the length of its text."""
        positions, chars = cost if cost is not None else (0, len(block.text))
        self._charge(positions, chars)
        native = dict(block.native)
        if dropped or self._flag_next:
            native["flags"] = [FLAG_HIDDEN]
        self._flag_next = False
        self.dropped += dropped
        self.blocks.append(superseded(block, native=native))  # charged once (U17-S1)

    def vanished(self, dropped: int) -> None:
        """A paragraph held only hidden text: both neighbours carry the flag."""
        self.dropped += dropped
        if self.blocks:
            last = self.blocks[-1]
            self.blocks[-1] = superseded(last, native={**last.native, "flags": [FLAG_HIDDEN]})
        self._flag_next = True

    def heading(
        self, text: str, level: int, native: Mapping[str, object], dropped: int = 0
    ) -> None:
        while self._stack and self._stack[-1][0] >= level:
            self.work.charge()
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

    def joined(
        self,
        kind: Any,
        parts: Sequence[str],
        separator: str,
        native: Mapping[str, object],
        dropped: int = 0,
    ) -> None:
        """A block whose text is `parts` joined by `separator`, counted against the budget and
        the work counter from the parts' lengths before it is built (U16-S3)."""
        size = sum(len(part) for part in self.work.each(parts))
        size += len(separator) * max(len(parts) - 1, 0)
        self._charge(0, size)
        self.work.chars(size)
        block = Block(kind=kind, text=separator.join(parts), heading_path=self.path, native=native)
        self.add(block, dropped=dropped, cost=(0, 0))

    def table(
        self,
        rows: int,
        columns: int,
        header_rows: int,
        cells: Sequence[TableCell],
        native: Mapping[str, object],
        *,
        label: str,
        path: tuple[str, ...] | None = None,
        dropped: int = 0,
    ) -> None:
        """A `table` block; a table with no text takes no number and gives no block. A table above
        `MAX_TABLE_CELLS` positions, or whose spans cover more than that, is dropped with the
        warning `table_too_large=<label>` (its position, module docstring); its hidden runs still
        count (ING-103, U16-R6, U16-S8). With `ingest.special.tables` off (ING-131) the table is
        one paragraph block per row that has text, its cells in column order joined by a tab (a
        merged cell once, at its first position), with no table number and no grid; hidden text
        dropped from it flags the first of them. The table's text is built in `finish`, once the
        whole document is within its budget."""
        if not any(self.work.strip(cell.text) for cell in self.work.each(cells)):
            if dropped:
                self.vanished(dropped)
            return
        if _too_large(rows * columns) or _too_large(
            sum(_covered(cell, rows, columns) for cell in self.work.each(cells))
        ):
            self.drop_table(label, dropped)
            return
        if not self.tables_on:
            by_row: dict[int, list[str]] = {}
            for cell in self.work.each(sorted(cells, key=lambda c: (c.row, c.column))):
                text = self.work.strip(cell.text)
                if text:
                    by_row.setdefault(cell.row, []).append(text)
            for n, row in enumerate(self.work.each(by_row.values())):
                self.joined("paragraph", row, "\t", native, dropped=dropped if n == 0 else 0)
            return
        chars = _table_chars(rows, columns, header_rows, cells, self.wide, self.work)
        self._charge(rows * columns, chars)  # before the table takes a number
        self.table_count += 1
        grid = TableGrid(rows=rows, columns=columns, header_rows=header_rows, cells=tuple(cells))
        self._pending.append(len(self.blocks))
        self.add(
            Block(
                kind="table",
                text="",  # built in `finish`
                heading_path=self.path if path is None else path,
                table_id=f"t{self.table_count}",
                table=grid,
                native=native,
            ),
            dropped=dropped,
            cost=(0, 0),
        )

    def finish(self) -> tuple[Block, ...]:
        """The blocks, each table's text built now that the document is within its budget."""
        blocks = self.blocks
        for at in self.work.each(self._pending):
            grid = blocks[at].table
            assert grid is not None
            text = "\n".join(serialize_rows(grid, wide_columns=self.wide))
            blocks[at] = superseded(blocks[at], text=text)  # charged once (U17-S1)
        self._pending.clear()
        return tuple(blocks)


def _result(
    format_id: str, builder: _Builder, core: _Core, extra_warnings: Sequence[str] = ()
) -> ParseResult:
    warnings = [*extra_warnings, *builder.warnings]
    if builder.dropped:
        warnings.append(f"hidden_dropped={builder.dropped}")
    return ParseResult(
        blocks=builder.finish(),
        title=core.doc_title,
        author=core.author,
        date_candidates=core.dates,
        properties=dict(core.properties or {}),
        capabilities=FORMATS[format_id].capabilities
        - (frozenset() if builder.tables_on else {"has_tables"}),
        warnings=tuple(warnings),
    )


# --- reading an element's own children once ---------------------------------------------------


def _firsts(parent: Element, tags: Iterable[str], work: _Work) -> dict[str, Element]:
    """The first child of `parent` with each tag of `tags`, in one charged pass over its
    children (as `lxml`'s `find` of each tag would find it)."""
    wanted = frozenset(tags)
    found: dict[str, Element] = {}
    for child in work.each(parent.iterchildren()):
        tag = child.tag
        if tag in wanted and tag not in found:
            found[tag] = child
    return found


def _first(parent: Element | None, tag: str, work: _Work) -> Element | None:
    return None if parent is None else _firsts(parent, (tag,), work).get(tag)


def _path(parent: Element, path: Sequence[str | None], work: _Work) -> Element | None:
    """The element `lxml`'s `find` of the path `path` (`a/b/c`; None is `*`, any element)
    finds: the first in document order, each step over the children of the step before, every
    child walked charged."""
    if not path:
        return parent
    for child in work.each(parent.iterchildren()):
        tag = child.tag
        if (path[0] is None and isinstance(tag, str)) or tag == path[0]:
            found = _path(child, path[1:], work)
            if found is not None:
                return found
    return None


# --- Word --------------------------------------------------------------------------------------


def _w(tag: str) -> str:
    return f"{{{_W}}}{tag}"


_SKIPPED = frozenset({_w("txbxContent"), _w("del"), _w("moveFrom"), f"{{{_MC}}}Fallback"})
# The children of a run that are its text, as `python-docx`'s `Run.text` reads them.
_RUN_TEXT = frozenset({_w("br"), _w("cr"), _w("noBreakHyphen"), _w("ptab"), _w("t"), _w("tab")})


def _runs(p: Element, work: _Work) -> Iterator[Element]:
    """The runs of a paragraph that are its text, in document order: those inside a text box,
    deleted or moved-from text and the fallback copy of an alternate are not (ING-333). A skipped
    element's subtree is not entered, and each element is visited once."""
    stack: list[Iterator[Element]] = [iter(p)]
    while stack:
        work.charge()
        child = next(stack[-1], None)
        if child is None:
            stack.pop()
            continue
        if child.tag in _SKIPPED:
            continue
        if child.tag == _w("r"):
            yield child
        stack.append(iter(child))


def _unwrapped(parent: Element, work: _Work) -> Iterator[Element]:
    """The children of `parent`, with a content control (`w:sdt`, through its `w:sdtContent`) or a
    custom XML element (`w:customXml`) replaced by its own children: both are transparent around
    blocks, rows, cells and cell content."""
    for child in work.each(parent.iterchildren()):
        if child.tag == _w("sdt"):
            for content in work.each(child.iterchildren()):
                if content.tag == _w("sdtContent"):
                    yield from _unwrapped(content, work)
        elif child.tag == _w("customXml"):
            yield from _unwrapped(child, work)
        else:
            yield child


def _unwrapped_tags(parent: Element, tag: str, work: _Work) -> list[Element]:
    return [child for child in work.each(_unwrapped(parent, work)) if child.tag == _w(tag)]


def _vanish_in(parent: Element, work: _Work) -> bool | None:
    """The `w:vanish` of `parent`'s run properties (`w:rPr/w:vanish`), read as ST_OnOff; None when
    unset."""
    vanish = _path(parent, (_w("rPr"), _w("vanish")), work)
    if vanish is None:
        return None
    return (vanish.get(_w("val")) or "true").lower() in _ON


_LOOK_BITS = (  # `w:tblLook`'s attributes and their bits in its older `w:val` form
    ("firstRow", 0x0020),
    ("lastRow", 0x0040),
    ("firstColumn", 0x0080),
    ("lastColumn", 0x0100),
    ("noHBand", 0x0200),
    ("noVBand", 0x0400),
)


def _look(tbl: Element, work: _Work) -> dict[str, bool] | None:
    """The table's `w:tblLook`: each flag from its attribute, else from the bits of `w:val`, else
    off; None when the table has no `w:tblLook`."""
    look = _path(tbl, (_w("tblPr"), _w("tblLook")), work)
    if look is None:
        return None
    value = look.get(_w("val")) or ""
    bits = int(value, 16) if re.fullmatch(r"[0-9A-Fa-f]{1,8}", value) else 0
    flags: dict[str, bool] = {}
    for name, bit in _LOOK_BITS:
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

_TableRules = tuple[bool | None, Mapping[str, bool], int, int]  # own, conditions, row/col band
_STYLE_PARTS = (_w("basedOn"), _w("name"), _w("rPr"), _w("pPr"))
_BANDS = (_w("tblStyleRowBandSize"), _w("tblStyleColBandSize"))


@dataclass(eq=False)
class _Style:
    """One `w:style`, its children walked once: the elements its values come from (each read
    when first needed, so a malformed value fails as `python-docx` would, only when used) and its
    conditional formats' `w:vanish` (the first each type states)."""

    kind: str | None
    based: str | None
    name_el: Any
    vanish_el: Any
    num_id_el: Any
    bands: tuple[str | None, str | None]
    parts: dict[str, bool]
    resolved: dict[str, Any] = field(default_factory=dict)  # values computed once


def _style_record(style: Element, work: _Work) -> _Style:
    """Walk `style`'s children once (charged) into its record."""
    own = _firsts(style, _STYLE_PARTS, work)
    based = own.get(_w("basedOn"))
    vanish = _first(own.get(_w("rPr")), _w("vanish"), work)
    num_id = _first(_first(own.get(_w("pPr")), _w("numPr"), work), _w("numId"), work)
    bands: dict[str, str | None] = {}
    parts: dict[str, bool] = {}
    for child in work.each(style.iterchildren()):
        if child.tag == _w("tblPr"):  # the first band size of the first `w:tblPr` stating one
            for setting in work.each(child.iterchildren()):
                if setting.tag in _BANDS and setting.tag not in bands:
                    bands[setting.tag] = setting.get(_w("val"))
        elif child.tag == _w("tblStylePr"):  # the first `w:vanish` each type states
            kind = child.get(_w("type")) or ""
            if kind not in parts and (value := _vanish_in(child, work)) is not None:
                parts[kind] = value
    return _Style(
        kind=style.get(_w("type")),
        based=based.get(_w("val")) if based is not None else None,
        name_el=own.get(_w("name")),
        vanish_el=vanish,
        num_id_el=num_id,
        bands=(bands.get(_BANDS[0]), bands.get(_BANDS[1])),
        parts=parts,
    )


def _docx_style_name(style: _Style | None) -> str:
    """The style's name as Word shows it (`python-docx`'s `BabelFish`), read once per style."""
    from docx.styles import BabelFish

    if style is None:
        return ""
    if "name" not in style.resolved:
        internal = style.name_el.val if style.name_el is not None else None
        style.resolved["name"] = BabelFish.internal2ui(internal) if internal is not None else ""
    return str(style.resolved["name"])


class _Styles:
    """Word's styles part, read once into records (`python-docx`'s own lookups walk every style,
    or a style's children, on each call: U16-S1, U16-T1). A style is found as `python-docx` finds
    it: by id and type (the first style of an id), else the type's default style (the last
    `w:default` of that type). Each style's `w:vanish` along its `basedOn` chain, its numbering
    and its table rules are resolved once per style (a cycle in `basedOn` is a damaged file: a
    chain stops at 64 styles)."""

    def __init__(self, styles: Element, work: _Work) -> None:
        self.work = work
        self.by_id: dict[str, _Style] = {}
        self.defaults: dict[str | None, _Style] = {}
        for element in work.each(styles.iterchildren()):
            if element.tag != _w("style"):
                continue
            style = _style_record(element, work)
            style_id = element.get(_w("styleId"))
            if style_id is not None:
                self.by_id.setdefault(style_id, style)  # the first of an id, as an XPath finds
            if (element.get(_w("default")) or "").lower() in _ON:
                self.defaults[style.kind] = style

    def lookup(self, style_id: str | None, kind: str) -> _Style | None:
        """The style of type `kind` with id `style_id`, else that type's default; None when the
        document has neither."""
        style = self.by_id.get(style_id) if style_id else None
        if style is None or style.kind != kind:
            return self.defaults.get(kind)
        return style

    def chain(self, style: _Style) -> list[_Style]:
        """`style` and its base styles, nearest first."""
        out: list[_Style] = []
        current: _Style | None = style
        while current is not None and len(out) < 64:
            self.work.charge()
            out.append(current)
            current = self.by_id.get(current.based) if current.based is not None else None
        return out

    def vanish(self, style: _Style | None) -> bool | None:
        """The style's `w:vanish`: the first value its `basedOn` chain states; None when none."""
        if style is None:
            return None
        if "vanish" not in style.resolved:
            value = None
            for item in self.work.each(self.chain(style)):
                if item.vanish_el is not None:
                    value = bool(item.vanish_el.val)  # ST_OnOff as `python-docx` reads it
                    break
            style.resolved["vanish"] = value
        return style.resolved["vanish"]  # type: ignore[no-any-return]

    def numbered(self, style: _Style | None) -> bool | None:
        """The numbering the style's `basedOn` chain first states (`w:numPr/w:numId`, 0 is none)."""
        if style is None:
            return None
        if "numbered" not in style.resolved:
            value = None
            for item in self.work.each(self.chain(style)):
                if item.num_id_el is not None:
                    value = item.num_id_el.val != 0
                    break
            style.resolved["numbered"] = value
        return style.resolved["numbered"]  # type: ignore[no-any-return]

    def table(self, style: _Style | None) -> _TableRules:
        """A table style's own `w:vanish`, its conditional formats' values (each the first its
        `basedOn` chain states) and its row and column band sizes (each the first its chain
        states, else 1), resolved once per style (U16-S1, U16-T1)."""
        if style is None:
            return None, {}, 1, 1
        if "table" not in style.resolved:
            chain = self.chain(style)
            conditions: dict[str, bool] = {}
            for item in self.work.each(reversed(chain)):  # the nearer style overrides
                conditions.update(item.parts)

            def band(index: int) -> int:
                for item in self.work.each(chain):
                    value = item.bands[index]
                    if value is not None and value.isdigit() and int(value) > 0:
                        return int(value)
                return 1

            style.resolved["table"] = (self.vanish(style), conditions, band(0), band(1))
        return style.resolved["table"]  # type: ignore[no-any-return]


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

    def vanish(self, row: int, rows: int, column: int, first: bool, last: bool) -> bool | None:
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


def _cell_props(tc: Element, work: _Work) -> tuple[int, Element | None]:
    """A Word cell's stated grid span (`w:gridSpan`, at least 1) and its `w:vMerge`, from one
    charged walk of its `w:tcPr`."""
    tcpr = _first(tc, _w("tcPr"), work)
    found = _firsts(tcpr, (_w("gridSpan"), _w("vMerge")), work) if tcpr is not None else {}
    span_el = found.get(_w("gridSpan"))
    span = 1 if span_el is None else max(1, int(span_el.get(_w("val"), "1")))
    return span, found.get(_w("vMerge"))


def _default_vanish(styles: Element, work: _Work) -> bool | None:
    """The document defaults' `w:vanish` (`w:docDefaults/w:rPrDefault/w:rPr`), None when unset."""
    path = tuple(_w(tag) for tag in ("docDefaults", "rPrDefault", "rPr", "vanish"))
    vanish = _path(styles, path, work)
    if vanish is None:
        return None
    return (vanish.get(_w("val")) or "true").lower() in _ON


class _DocxReader:
    def __init__(self, body: Element, styles: Element, builder: _Builder) -> None:
        self.body = body
        self.builder = builder
        self.work = builder.work
        self.styles = _Styles(styles, self.work)
        self.paragraph_index = 0
        self.table_index = 0
        self.default_vanish = _default_vanish(styles, self.work)

    def read(self) -> None:
        self._block_level(self.body)

    def _block_level(self, parent: Element) -> None:
        for child in self.work.each(_unwrapped(parent, self.work)):
            if child.tag == _w("p"):
                self._paragraph(child)
            elif child.tag == _w("tbl"):
                self._table(child)

    def _table_style(self, tbl: Element) -> _TableStyle:
        """The table's style (else the document's default table style) with its look."""
        style_el = _path(tbl, (_w("tblPr"), _w("tblStyle")), self.work)
        style_id = style_el.get(_w("val")) if style_el is not None else None
        style = self.styles.lookup(style_id, "table")
        return _TableStyle(*self.styles.table(style), _look(tbl, self.work))

    def _paragraph_props(self, p: Element) -> tuple[_Style | None, Element | None]:
        """The paragraph's style (its `w:pPr/w:pStyle`, as `python-docx` reads `p.style`) and its
        own `w:numPr/w:numId`, from one charged walk of its `w:pPr`."""
        ppr = _first(p, _w("pPr"), self.work)
        found = _firsts(ppr, (_w("pStyle"), _w("numPr")), self.work) if ppr is not None else {}
        style_el = found.get(_w("pStyle"))
        style_id = style_el.val if style_el is not None else None
        num_id = _first(found.get(_w("numPr")), _w("numId"), self.work)
        return self.styles.lookup(style_id, "paragraph"), num_id

    def _run(self, r: Element) -> tuple[str, Element | None]:
        """A run's text (`python-docx`'s `Run.text`: its `w:t`, tabs, breaks and hyphens in
        order) and its `w:rPr`, from one charged walk of its children."""
        pieces: list[str] = []
        rpr: Element | None = None
        for child in self.work.each(r.iterchildren()):
            if child.tag in _RUN_TEXT:
                pieces.append(str(child))
            elif child.tag == _w("rPr") and rpr is None:
                rpr = child
        self.work.chars(sum(len(piece) for piece in self.work.each(pieces)))
        return "".join(pieces), rpr

    def _paragraph_text(
        self, p: Element, table_vanish: bool | None = None
    ) -> tuple[str, int, _Style | None, Element | None]:
        """The visible text of `p`, the count of hidden runs dropped, its style and its own
        `w:numId`. `w:vanish` is a toggle (ECMA-376 Part 1, 17.7.3) read as Word reads it: the
        run's own decides when it states one; else on in the document defaults is on; else the
        paragraph style's value when it states one, replacing the table level (`table_vanish`)
        rather than toggling it ([MS-OI29500] 2.1.258), else the table level; and the character
        style toggles that (XOR)."""
        style, num_id = self._paragraph_props(p)
        stated = self.styles.vanish(style)
        level = bool(table_vanish) if stated is None else stated
        parts: list[str] = []
        size = 0
        dropped = 0
        for r in self.work.each(_runs(p, self.work)):
            text, rpr = self._run(r)
            if not text:
                continue
            found = _firsts(rpr, (_w("vanish"), _w("rStyle")), self.work) if rpr is not None else {}
            vanish_el = found.get(_w("vanish"))
            hidden = bool(vanish_el.val) if vanish_el is not None else None
            if hidden is None:
                char_el = found.get(_w("rStyle"))
                char_id = char_el.val if char_el is not None else None
                char = self.styles.vanish(self.styles.lookup(char_id, "character"))
                hidden = bool(self.default_vanish) or level ^ bool(char)
            if hidden:
                dropped += 1
            else:
                parts.append(text)
                size += len(text)
        self.work.chars(size)
        return "".join(parts), dropped, style, num_id

    def _paragraph(self, p: Element) -> None:
        index = self.paragraph_index
        self.paragraph_index += 1
        text, dropped, style, num_id = self._paragraph_text(p)
        text = self.work.strip(text)
        if not text:
            if dropped:
                self.builder.vanished(dropped)
            return
        native = {"paragraph": index}
        name = _docx_style_name(style)
        match = _HEADING.match(name)
        if match:
            self.builder.heading(text, int(match.group(1)), native, dropped)
            return
        kind = "caption" if name == "Caption" else "paragraph"
        if self._numbered(num_id, style):
            kind = "list_item"
        self.builder.text(kind, text, native, dropped)

    def _numbered(self, num_id: Element | None, style: _Style | None) -> bool:
        if num_id is not None:
            return bool(num_id.val != 0)
        return bool(self.styles.numbered(style))

    def _cell_text(self, tc: Element, table_vanish: bool | None) -> tuple[str, int]:
        parts: list[str] = []
        dropped = 0
        for child in self.work.each(_unwrapped(tc, self.work)):
            if child.tag == _w("p"):
                text, hidden, _, _ = self._paragraph_text(child, table_vanish)
                dropped += hidden
                text = self.work.strip(text)
                if text:
                    parts.append(text)
            elif child.tag == _w("tbl"):  # a nested table is flattened into its cell
                nested_style = self._table_style(child)
                nested_rows = _unwrapped_tags(child, "tr", self.work)
                for r, row in enumerate(self.work.each(nested_rows)):
                    tcs = _unwrapped_tags(row, "tc", self.work)
                    column = 0
                    for i, nested in enumerate(self.work.each(tcs)):
                        level = nested_style.vanish(
                            r, len(nested_rows), column, i == 0, i == len(tcs) - 1
                        )
                        column += _cell_props(nested, self.work)[0]
                        text, hidden = self._cell_text(nested, level)
                        dropped += hidden
                        if text:
                            parts.append(text)
        self.work.chars(sum(len(part) for part in self.work.each(parts)))
        return "\n".join(parts), dropped

    def _grid_columns(self, tbl: Element) -> int:
        """The columns `w:tblGrid` states (every `w:gridCol` of every `w:tblGrid`)."""
        count = 0
        for child in self.work.each(tbl.iterchildren()):
            if child.tag == _w("tblGrid"):
                for column in self.work.each(child.iterchildren()):
                    count += column.tag == _w("gridCol")
        return count

    def _table(self, tbl: Element) -> None:
        table_index = self.table_index
        self.table_index += 1
        table_style = self._table_style(tbl)
        cells: list[TableCell] = []
        origins: dict[int, int] = {}  # column -> index into `cells` of the open vertical merge
        spans: dict[int, int] = {}  # index into `cells` -> row_span
        rows = _unwrapped_tags(tbl, "tr", self.work)
        # The grid's columns: a cell's span is clipped to them (a span stated beyond the grid
        # would otherwise size the table, ING-103); with no `w:tblGrid` the cell limit applies.
        grid_columns = self._grid_columns(tbl)
        columns = 0
        header_rows = 0
        counting_headers = True
        dropped = 0
        for r, tr in enumerate(self.work.each(rows)):
            trpr = _first(tr, _w("trPr"), self.work)
            is_header_row = _first(trpr, _w("tblHeader"), self.work) is not None
            if counting_headers and is_header_row:
                header_rows += 1
            else:
                counting_headers = False
            column = 0
            tcs = _unwrapped_tags(tr, "tc", self.work)
            for i, tc in enumerate(self.work.each(tcs)):
                span, merge = _cell_props(tc, self.work)
                if grid_columns:
                    span = min(span, max(1, grid_columns - column))
                continues = merge is not None and merge.get(_w("val"), "continue") != "restart"
                if continues and column in origins:
                    spans[origins[column]] += 1
                else:
                    level = table_style.vanish(r, len(rows), column, i == 0, i == len(tcs) - 1)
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
        final = tuple(  # each cell given its row span and header flag, charged once (U17-S1)
            superseded(c, row_span=spans[i], is_header=c.row < header_rows)
            for i, c in enumerate(self.work.each(cells))
        )
        self.builder.table(
            len(rows),
            columns,
            header_rows,
            final,
            {"table": table_index},
            label=f"table:{table_index}",
            dropped=dropped,
        )

    def _first_row_is_header(self, tbl: Element) -> bool:
        """`w:tblLook` states that the table's first row is special (a header row)."""
        look = _look(tbl, self.work)
        return look is not None and look["firstRow"]


def _parse_docx(data: bytes, options: ParseOptions) -> ParseResult:
    from docx import Document

    work = _Work()
    core = _checked_core(data, options, work, built=_built_types("docx", work))
    document = _open(Document, data)
    builder = _Builder(options, work)
    _DocxReader(document.element.body, document.styles.element, builder).read()
    return _result("docx", builder, core)


# --- PowerPoint --------------------------------------------------------------------------------


def _p(tag: str) -> str:
    return f"{{{_PML}}}{tag}"


def _a(tag: str) -> str:
    return f"{{{_DML}}}{tag}"


# The children of `p:spTree` (and of a group) that are shapes, as `python-pptx` lists them.
_SHAPE_TAGS = frozenset(
    {_p("sp"), _p("grpSp"), _p("graphicFrame"), _p("cxnSp"), _p("pic"), _p("contentPart")}
)
_TABLE_URI = "http://schemas.openxmlformats.org/drawingml/2006/table"
_BULLETS = frozenset({"buChar", "buAutoNum", "buBlip"})  # by local name, in any namespace
_PARAGRAPH_CONTENT = frozenset({_a("r"), _a("br"), _a("fld")})
_ON_OFF = frozenset({"1", "true"})  # `xsd:boolean` values that mean true

_Paragraphs = list[tuple[str, bool]]  # a text frame: each paragraph's text and bullet


@dataclass(frozen=True)
class _PptxCell:
    text: str
    row_span: int
    col_span: int
    spanned: bool  # `hMerge` or `vMerge`: covered by another cell's span
    origin: bool  # the first cell of a merged range


@dataclass(frozen=True)
class _PptxTable:
    columns: int
    header: bool  # `a:tblPr/@firstRow`
    rows: list[list[_PptxCell]]


@dataclass(frozen=True)
class _PptxShape:
    """One shape element of a slide, read once (U16-T1): its id (`p:cNvPr/@id` of its first
    child), whether it is hidden, its placeholder index and type, and what it holds: a text frame
    (`p:sp`), a table (a `p:graphicFrame` of a table) or member shapes (`p:grpSp`)."""

    ident: int | None
    is_hidden: bool
    ph_idx: int | None  # None: not a placeholder
    ph_type: str | None
    frame: _Paragraphs | None
    grid: _PptxTable | None
    members: list[_PptxShape] | None


def _frame_text(value: str) -> str:
    """A text frame's text: a soft line break reads as a vertical tab, as `python-pptx` gives it."""
    return value.replace("\v", "\n").strip()


def _pptx_paragraphs(tx_body: Element, work: _Work) -> _Paragraphs:
    """The paragraphs of a text body (`a:p`), each its runs, fields and line breaks (a vertical
    tab) in order, and whether its `a:pPr` states a bullet, read in one charged walk."""
    out: _Paragraphs = []
    for paragraph in work.each(tx_body.iterchildren()):
        if paragraph.tag != _a("p"):
            continue
        pieces: list[str] = []
        bulleted = False
        ppr_seen = False
        for child in work.each(paragraph.iterchildren()):
            tag = child.tag
            if tag == _a("br"):
                pieces.append("\v")
            elif tag in _PARAGRAPH_CONTENT:  # a run or a field: its first `a:t`
                t = _first(child, _a("t"), work)
                pieces.append((t.text or "") if t is not None else "")
            elif tag == _a("pPr") and not ppr_seen:
                ppr_seen = True
                bulleted = any(
                    isinstance(item.tag, str) and item.tag.rsplit("}", 1)[-1] in _BULLETS
                    for item in work.each(child.iterchildren())
                )
        text = "".join(pieces)
        work.chars(len(text))
        out.append((text, bulleted))
    return out


def _frame_of(paragraphs: _Paragraphs, work: _Work) -> str:
    """A text frame's text as `python-pptx` gives it: its paragraphs joined by line breaks."""
    texts = [text for text, _ in work.each(paragraphs)]
    work.chars(sum(len(text) for text in work.each(texts)))
    return "\n".join(texts)


def _pptx_table(tbl: Element, work: _Work) -> _PptxTable:
    """A DrawingML table read once: its columns (`a:tblGrid/a:gridCol`), its first-row flag and
    each row's cells (`a:tr/a:tc`)."""
    found = _firsts(tbl, (_a("tblPr"), _a("tblGrid")), work)
    tbl_pr = found.get(_a("tblPr"))
    header = tbl_pr is not None and (tbl_pr.get("firstRow") or "") in _ON_OFF
    grid = found.get(_a("tblGrid"))
    columns = 0
    if grid is not None:
        columns = sum(1 for column in work.each(grid.iterchildren()) if column.tag == _a("gridCol"))
    rows: list[list[_PptxCell]] = []
    for tr in work.each(tbl.iterchildren()):
        if tr.tag != _a("tr"):
            continue
        cells: list[_PptxCell] = []
        for tc in work.each(tr.iterchildren()):
            if tc.tag != _a("tc"):
                continue
            body = _first(tc, _a("txBody"), work)
            text = _frame_of(_pptx_paragraphs(body, work), work) if body is not None else ""
            row_span, col_span = int(tc.get("rowSpan", "1")), int(tc.get("gridSpan", "1"))
            h_merge = (tc.get("hMerge") or "") in _ON_OFF
            v_merge = (tc.get("vMerge") or "") in _ON_OFF
            origin = (col_span > 1 and not v_merge) or (row_span > 1 and not h_merge)
            cells.append(_PptxCell(text, row_span, col_span, h_merge or v_merge, origin))
        rows.append(cells)
    return _PptxTable(columns, header, rows)


def _pptx_shape(element: Element, work: _Work) -> _PptxShape:
    """A shape element read into its record, every child it reads walked charged (`python-pptx`
    reads the shape's id and placeholder from its first child, `./*[1]`, and its hidden flag
    from the first `p:cNvPr` of any child, `./*/p:cNvPr`)."""
    nv: Element | None = None
    tx_body: Element | None = None
    graphic: Element | None = None
    member_elements: list[Element] = []
    for child in work.each(element.iterchildren()):
        tag = child.tag
        if nv is None and isinstance(tag, str):
            nv = child
        if tag == _p("txBody") and tx_body is None:
            tx_body = child
        elif tag == _a("graphic") and graphic is None:
            graphic = child
        elif tag in _SHAPE_TAGS:
            member_elements.append(child)
    c_nv_pr = _first(nv, _p("cNvPr"), work)
    hidden_el = _path(element, (None, _p("cNvPr")), work)
    ph = _path(nv, (_p("nvPr"), _p("ph")), work) if nv is not None else None
    tag = element.tag
    frame = None
    if tag == _p("sp"):
        frame = _pptx_paragraphs(tx_body, work) if tx_body is not None else []
    grid = None
    if tag == _p("graphicFrame") and graphic is not None:
        data = _first(graphic, _a("graphicData"), work)
        tbl = _first(data, _a("tbl"), work) if data is not None else None
        if data is not None and data.get("uri") == _TABLE_URI and tbl is not None:
            grid = _pptx_table(tbl, work)
    members = None
    if tag == _p("grpSp"):
        members = [_pptx_shape(member, work) for member in work.each(member_elements)]
    return _PptxShape(
        ident=int(c_nv_pr.get("id", "")) if c_nv_pr is not None else None,
        is_hidden=hidden_el is not None and (hidden_el.get("hidden") or "").lower() in _ON,
        ph_idx=int(ph.get("idx", "0")) if ph is not None else None,
        ph_type=(ph.get("type") or "obj") if ph is not None else None,
        frame=frame,
        grid=grid,
        members=members,
    )


def _shape_tree(part: Element, work: _Work) -> list[_PptxShape]:
    """The shapes of a slide or notes part (`p:cSld/p:spTree`), each read once, in order."""
    c_sld = _first(part, _p("cSld"), work)
    tree = _first(c_sld, _p("spTree"), work)
    if tree is None:
        return []
    return [
        _pptx_shape(child, work)
        for child in work.each(tree.iterchildren())
        if child.tag in _SHAPE_TAGS
    ]


def _walk_shapes(shapes: list[_PptxShape], work: _Work) -> Iterator[tuple[_PptxShape, bool]]:
    """Every shape in document order with whether it is hidden; a group's members follow the
    group (they are shapes too), except those of a hidden group, which is hidden as a whole."""
    for shape in work.each(shapes):
        if shape.is_hidden:
            yield shape, True
            continue
        yield shape, False
        if shape.members is not None:
            yield from _walk_shapes(shape.members, work)


def _shape_has_text(shape: _PptxShape, work: _Work) -> bool:
    if shape.grid is not None:
        return any(
            work.strip(cell.text) for row in work.each(shape.grid.rows) for cell in work.each(row)
        )
    if shape.frame is not None:
        return bool(work.strip(_frame_of(shape.frame, work)))
    return shape.members is not None and any(
        _shape_has_text(member, work) for member in work.each(shape.members)
    )


def _pptx_notes(slide: Any, work: _Work, read: dict[Any, _Paragraphs | None]) -> _Paragraphs | None:
    """The paragraphs of the slide's notes (the first body placeholder of its notes slide, as
    `python-pptx`'s `notes_text_frame` finds it), or None when it has none. A notes part is read
    once however many slides name it (`read`, by part)."""
    if not slide.has_notes_slide:
        return None
    notes = slide.notes_slide
    if notes.part not in read:
        body = None
        for shape in work.each(_shape_tree(notes._element, work)):
            if shape.ph_type == "body":
                body = shape
                break
        read[notes.part] = body.frame if body is not None else None
    return read[notes.part]


def _pptx_grid(
    builder: _Builder, grid: _PptxTable, native: Mapping[str, object], label: str
) -> None:
    work = builder.work
    cells: list[TableCell] = []
    header_rows = 1 if grid.header and len(grid.rows) > 1 else 0
    for r, row in enumerate(work.each(grid.rows)):
        # A row with fewer cells than the grid has columns fails (IndexError), as before.
        for c in work.each(range(grid.columns)):
            cell = row[c]
            if cell.spanned:
                continue
            cells.append(
                TableCell(
                    row=r,
                    column=c,
                    text=_frame_text(cell.text),
                    row_span=cell.row_span if cell.origin else 1,
                    col_span=cell.col_span if cell.origin else 1,
                    is_header=r < header_rows,
                )
            )
    builder.table(len(grid.rows), grid.columns, header_rows, cells, native, label=label)


def _add_paragraphs(
    builder: _Builder, paragraphs: _Paragraphs, native: Mapping[str, object]
) -> None:
    for raw, bulleted in builder.work.each(paragraphs):
        text = _frame_text(raw)
        if text:
            builder.text("list_item" if bulleted else "paragraph", text, native)


def _parse_pptx(data: bytes, options: ParseOptions) -> ParseResult:
    from pptx import Presentation

    work = _Work()
    core = _checked_core(data, options, work, built=_built_types("pptx", work))
    presentation = _open(Presentation, data)
    builder = _Builder(options, work)
    read: set[str] = set()  # the slide parts read, by part name (U16-S4)
    notes_read: dict[Any, _Paragraphs | None] = {}  # the notes parts read, by part
    tables = 0  # the tables read, in reading order: a dropped table's label
    for number, slide in enumerate(work.each(presentation.slides), start=1):
        part = _part_name(str(slide.part.partname))
        if part in read:  # one slide part listed again
            continue
        read.add(part)
        shapes = _shape_tree(slide._element, work)
        if (slide._element.get("show") or "1").lower() not in _ON:  # a hidden slide (ING-095)
            notes = _pptx_notes(slide, work, notes_read)
            if any(_shape_has_text(shape, work) for shape in work.each(shapes)) or (
                notes is not None and work.strip(_frame_of(notes, work))
            ):
                builder.vanished(1)
            continue
        # The title: the first placeholder of index 0 among the slide's shapes, as `python-pptx`
        # finds it; a hidden title is read below as a hidden shape.
        title = next((s for s in work.each(shapes) if s.ph_idx == 0), None)
        if title is not None and title.is_hidden:
            title = None
        title_text = _frame_text(_frame_of(title.frame, work)) if title and title.frame else ""
        builder.reset_path()
        if title_text and title is not None:
            builder.heading(title_text, 1, {"slide": number, "shape_id": title.ident})
        for shape, hidden in work.each(_walk_shapes(shapes, work)):
            if hidden:  # a hidden shape or group (ING-095)
                if _shape_has_text(shape, work):
                    builder.vanished(1)
                continue
            if title is not None and shape.ident == title.ident:
                continue
            native = {"slide": number, "shape_id": shape.ident}
            if shape.grid is not None:
                _pptx_grid(builder, shape.grid, native, f"table:{tables}")
                tables += 1
            elif shape.frame is not None:
                _add_paragraphs(builder, shape.frame, native)
        notes = _pptx_notes(slide, work, notes_read)
        if notes is not None:
            _add_paragraphs(builder, notes, {"slide": number, "notes": True})
    return _result("pptx", builder, core)


# --- Excel -------------------------------------------------------------------------------------
#
# Every Excel part is read by the streaming reader (`_read_part`), as `openpyxl`'s reader would
# read it with `data_only=True` (the cached value, never the formula), so the output of an honest
# workbook is the one `openpyxl` gave (FB-U16e's report lists the differences on malformed ones).


def _s(tag: str) -> str:
    return f"{{{_SML}}}{tag}"


# The content types of a workbook part, in the order `openpyxl` looks for them, and of the shared
# strings part.
_WORKBOOK_TYPES = (
    "application/vnd.ms-excel.template.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml",
    "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
)
_SHARED_STRINGS = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
_STYLES_PART = "xl/styles.xml"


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
    """One worksheet as the file stores it: its place among the workbook's `<sheet>` entries
    (from 0), the cells that hold text, the merged ranges and the named tables (box, display
    name, header rows) in the order the sheet lists them."""

    position: int
    name: str
    state: str
    values: Mapping[tuple[int, int], str]
    merges: Sequence[Box]
    named: Sequence[tuple[Box, str, int]]


def _xlsx_box(ref: str) -> Box:
    """A range reference (`A1:C3`) as (min_row, min_col, max_row, max_col)."""
    from openpyxl.utils.cell import range_boundaries

    min_col, min_row, max_col, max_row = range_boundaries(ref)
    return min_row, min_col, max_row, max_col


def _xlsx_epoch(date1904: bool) -> Any:
    from openpyxl.utils.datetime import CALENDAR_MAC_1904, WINDOWS_EPOCH

    return CALENDAR_MAC_1904 if date1904 else WINDOWS_EPOCH


@dataclass
class _Rich:
    """A string being read (`<si>`, or a cell's `<is>`): its plain `<t>` (the last) and each
    run's `<t>` (the last of each run), as `openpyxl`'s `Text.content` joins them."""

    plain: str | None = None
    pieces: list[str | None] = field(default_factory=list)
    run: str | None = None  # the `<t>` of the run being read

    def content(self, work: _Work) -> str:
        parts = [self.plain] if self.plain is not None else []
        parts += [text for text in work.each(self.pieces) if text is not None]
        work.chars(sum(len(part) for part in work.each(parts)))
        return "".join(parts)


def _rich_text(
    rich: _Rich, parent: str, grandparent: str | None, element: Element, work: _Work
) -> None:
    """Fold the end of `element` (under `parent`, itself under `grandparent`) into `rich`, the
    string being read: a `<t>` of the string itself or of one of its runs `<r>`."""
    tag = element.tag
    if tag == _s("t") and parent in (_s("si"), _s("is")):
        rich.plain = element.text
    elif tag == _s("t") and parent == _s("r") and grandparent in (_s("si"), _s("is")):
        rich.run = element.text
    elif tag == _s("r") and parent in (_s("si"), _s("is")):
        rich.pieces.append(rich.run)
        rich.run = None


def _xlsx_strings(archive: zipfile.ZipFile, part: str, work: _Work) -> list[str]:
    """The shared strings: each `<si>`'s text, `_x005F_` unescaped as `openpyxl` does."""
    strings: list[str] = []
    parents: list[str] = []
    rich: _Rich | None = None
    for event, element in _read_part(archive, part, work):
        if event == "start":
            if element.tag == _s("si"):
                rich = _Rich()
            parents.append(element.tag)
        elif event == "end":
            parents.pop()
            if element.tag == _s("si") and rich is not None:
                text = rich.content(work)
                work.chars(len(text))
                strings.append(text.replace("x005F_", ""))
                rich = None
            elif rich is not None and parents:
                grandparent = parents[-2] if len(parents) > 1 else None
                _rich_text(rich, parents[-1], grandparent, element, work)
    return strings


def _xlsx_date_styles(
    archive: zipfile.ZipFile, work: _Work
) -> tuple[set[int | str], set[int | str]]:
    """The cell styles (`cellXfs` indexes) whose number format is a date and a duration, from
    `xl/styles.xml` (none without it): a style's format is the workbook's own (`numFmts`, the
    last of an id) or a built-in one. Each format is classified once, charged a step for each
    character of its code (`openpyxl`'s check may scan the code once for each of its characters);
    a code longer than `MAX_FORMAT_CODE` is neither a date nor a duration and is not classified
    (U16-V1)."""
    from openpyxl.styles.numbers import builtin_format_code, is_date_format, is_timedelta_format

    if _STYLES_PART not in set(work.each(archive.namelist())):
        return set(), set()
    custom: dict[int, str] = {}
    pending_custom: dict[int, str] = {}
    xfs: list[int] = []
    pending_xfs: list[int] = []
    path: list[str] = []
    for event, element in _read_part(archive, _STYLES_PART, work):
        if event == "start":
            path.append(element.tag)
            if len(path) == 2 and element.tag == _s("numFmts"):
                pending_custom = {}
            elif len(path) == 2 and element.tag == _s("cellXfs"):
                pending_xfs = []
        elif event == "end":
            parent = path[-2] if len(path) == 3 else None
            if parent == _s("numFmts") and element.tag == _s("numFmt"):
                pending_custom[int(element.get("numFmtId", ""))] = element.get("formatCode") or ""
            elif parent == _s("cellXfs") and element.tag == _s("xf"):
                pending_xfs.append(int(element.get("numFmtId", "0")))
            elif len(path) == 2 and element.tag == _s("numFmts"):
                custom = pending_custom  # the last `numFmts` stands, as in `openpyxl`
            elif len(path) == 2 and element.tag == _s("cellXfs"):
                xfs = pending_xfs
            path.pop()
    dates: set[int | str] = set()
    durations: set[int | str] = set()
    kinds: dict[int, tuple[bool, bool]] = {}
    for index, format_id in enumerate(work.each(xfs)):
        if format_id not in kinds:
            code = custom[format_id] if format_id in custom else builtin_format_code(format_id)
            if code is not None and len(code) > MAX_FORMAT_CODE:
                kinds[format_id] = (False, False)
            else:
                work.charge(len(code or ""))
                kinds[format_id] = (is_date_format(code), is_timedelta_format(code))
        is_date, is_duration = kinds[format_id]
        if is_date:
            dates.add(index)
        if is_duration:
            durations.add(index)
    return dates, durations


@dataclass
class _Cells:
    """The reading state of one worksheet (`openpyxl`'s `WorkSheetParser` with `data_only`)."""

    strings: list[str]
    dates: set[int | str]
    durations: set[int | str]
    epoch: Any
    row: int = 0
    column: int = 0
    values: dict[tuple[int, int], str] = field(default_factory=dict)


def _xlsx_value(
    cells: _Cells, cell: Element, value: str | None, inline: str | None, work: _Work
) -> tuple[int, int, object]:
    """A cell's place and value as `openpyxl` reads them with `data_only`: its address `r` (else
    the row's number and the next column), its type `t`, its first `<v>` (or its `<is>` for an
    inline string) and its style's date format. The address and the value are charged for the
    characters they are scanned (a few times each)."""
    from openpyxl.utils.cell import coordinate_to_tuple
    from openpyxl.utils.datetime import from_excel, from_ISO8601

    data_type = cell.get("t", "n")
    coordinate = cell.get("r")
    style: str | int = cell.get("s", 0)
    style_id = int(style) if style else style  # "" stays "", which names no style
    work.chars(4 * (len(coordinate or "") + len(value or "")))
    if coordinate:
        row, cells.column = coordinate_to_tuple(coordinate)
    else:
        cells.column += 1
        row = cells.row
    place = (row, cells.column)
    if data_type == "inlineStr":
        return *place, inline
    if value is None:
        return *place, None
    if data_type == "n":
        number: float | int = (
            float(value) if "." in value or "E" in value or "e" in value else int(value)
        )
        if style_id not in cells.dates:
            return *place, number
        try:
            return *place, from_excel(number, cells.epoch, timedelta=style_id in cells.durations)
        except (OverflowError, ValueError):
            return *place, "#VALUE!"
    if data_type == "s":
        return *place, cells.strings[int(value)]
    if data_type == "b":
        return *place, bool(int(value))
    if data_type == "d":
        return *place, from_ISO8601(value)
    return *place, value


def _row_number(row: Element, cells: _Cells) -> None:
    """A row's number (`r`, else the next), as `openpyxl` reads it."""
    stated = row.get("r")
    if stated is None:
        cells.row += 1
    else:
        try:
            cells.row = int(stated)
        except ValueError:
            number = float(stated)
            if not number.is_integer():
                raise ValueError(f"{stated} is not a valid row number") from None
            cells.row = int(number)
    cells.column = 0


class _Frame:
    """An open element of a worksheet that the reader tracks: a row counts its cells; a cell
    holds its first `<v>` and its first `<is>`. Every other element shares `_PLAIN`."""

    __slots__ = ("count", "inline", "inline_seen", "role", "tag", "value", "value_seen")

    def __init__(self, tag: str, role: str) -> None:
        self.tag = tag
        self.role = role  # "row", "cell", "value", "inline" or "" (`_PLAIN`)
        self.count = 0  # a row's cells so far
        self.value: str | None = None
        self.value_seen = False
        self.inline: _Rich | None = None
        self.inline_seen = False


_PLAIN = _Frame("", "")


def _xlsx_sheet(
    archive: zipfile.ZipFile, part: str, cells: _Cells, work: _Work
) -> tuple[list[Box], list[str]]:
    """Read one worksheet as it arrives: every element charged (`_read_part`) and freed at its
    end, so neither a long row nor an element `openpyxl` would skip is held (U16-T2). A row is any
    `<row>`, its cells every element child, a cell's value its first `<v>` or its first `<is>`;
    `<mergeCells>` and `<tableParts>` are taken from their last occurrence. Fills `cells.values`
    with the cells that hold text; returns the merged ranges and the table parts' relationship
    ids. A row of more than `MAX_ROW_CELLS` cells is `document_too_large`."""
    row_tag, value_tag, inline_tag = _s("row"), _s("v"), _s("is")
    merge_tag, merges_tag = _s("mergeCell"), _s("mergeCells")
    table_tag, tables_tag = _s("tablePart"), _s("tableParts")
    merges: list[Box] = []
    table_ids: list[str] = []
    pending_merges: list[Box] = []
    pending_tables: list[str] = []
    tags: list[str] = []  # the open elements' tags
    stack: list[_Frame] = []  # the open elements' frames
    inline: _Rich | None = None  # the inline string being read
    for event, element in _read_part(archive, part, work):
        if event == "start":
            tag = element.tag
            parent = stack[-1] if stack else _PLAIN
            frame = _PLAIN
            if parent.role == "row":
                parent.count += 1
                if parent.count > MAX_ROW_CELLS:
                    raise _failed("document_too_large")
                frame = _Frame(tag, "cell")
            elif parent.role == "cell":
                if tag == value_tag and not parent.value_seen:
                    parent.value_seen = True
                    frame = _Frame(tag, "value")
                elif tag == inline_tag and not parent.inline_seen:
                    parent.inline_seen = True
                    frame = _Frame(tag, "inline")
                    inline = frame.inline = _Rich()
            if tag == row_tag:
                frame = _Frame(tag, "row")
                _row_number(element, cells)
            elif tag == merges_tag:
                pending_merges = []
            elif tag == tables_tag:
                pending_tables = []
            stack.append(frame)
            tags.append(tag)
            continue
        if event != "end":
            continue
        frame = stack.pop()
        tag = tags.pop()
        role = frame.role
        if role == "cell":
            text = frame.inline.content(work) if frame.inline is not None else None
            row, column, value = _xlsx_value(cells, element, frame.value, text, work)
            text = _cell_value(value)
            if work.strip(text):
                cells.values[(row, column)] = text
        elif role == "value":
            stack[-1].value = element.text or None
        elif role == "inline":
            stack[-1].inline = frame.inline
            inline = None
        elif inline is not None:  # inside an inline string
            _rich_text(inline, tags[-1], tags[-2] if len(tags) > 1 else None, element, work)
        elif tag == merge_tag and tags and tags[-1] == merges_tag:
            pending_merges.append(_xlsx_box(element.get("ref") or ""))
        elif tag == table_tag and tags and tags[-1] == tables_tag:
            pending_tables.append(element.get(f"{{{_REL}}}id") or "")
        elif tag == merges_tag:
            merges = pending_merges
        elif tag == tables_tag:
            table_ids = pending_tables
    return merges, table_ids


@dataclass(frozen=True)
class _Rel:
    """One relationship of an Excel part, resolved once however many entries name it (U16-V2):
    whether its type names a chartsheet, its target (the member name `openpyxl` resolves),
    whether the archive holds that member, and the target's part name as the package compares it
    (`_part_name`), one object for each name, so that finding a part already read compares no
    characters."""

    chartsheet: bool
    target: str
    present: bool
    part: str


def _xlsx_rels(
    archive: zipfile.ZipFile, source: str, valid: set[str], names: dict[str, str], work: _Work
) -> dict[str, _Rel]:
    """The relationships of the part `source` (`<folder>/_rels/<name>.rels`), by id (the last of
    an id), each resolved once into its record (`_Rel`): an internal target is resolved as
    `openpyxl` resolves it, from the package root after a leading `/`, else from the folder above
    the relationships' folder. `names` holds one object for each part name across the workbook's
    relationships. A relationship's type and target are charged once, for the characters they
    are scanned and copied. None of them when the part has no relationships part."""
    folder, name = posixpath.split(source)
    rels_part = posixpath.join(folder, "_rels", f"{name}.rels")
    if rels_part not in valid:
        return {}
    base = posixpath.split(posixpath.dirname(rels_part))[0]
    rels: dict[str, _Rel] = {}
    depth = 0
    for event, element in _read_part(archive, rels_part, work):
        if event == "start":
            depth += 1
        elif event == "end":
            if depth == 2 and element.tag == _RELATIONSHIP:
                rel_type = element.get("Type") or ""
                target = element.get("Target") or ""
                rel_id = element.get("Id") or ""
                # the type searched once; the target resolved, looked up and normalized a few
                # times; the id hashed once
                work.chars(len(rel_type) + 4 * len(target) + len(rel_id))
                if element.get("TargetMode") != "External":
                    if target.startswith("/"):
                        target = target[1:]
                    else:
                        target = posixpath.normpath(posixpath.join(base, target))
                part = _part_name(target)
                rels[rel_id] = _Rel(
                    chartsheet="chartsheet" in rel_type,
                    target=target,
                    present=target in valid,
                    part=names.setdefault(part, part),
                )
            depth -= 1
    return rels


def _xlsx_manifest(archive: zipfile.ZipFile, work: _Work) -> tuple[str, str | None]:
    """The workbook part and the shared strings part (or None), from `[Content_Types].xml` as
    `openpyxl` finds them: the first override of each type, else a default of a workbook type
    names `xl/workbook.xml`."""
    overrides: list[tuple[str, str]] = []
    defaults: set[str] = set()
    depth = 0
    for event, element in _read_part(archive, "[Content_Types].xml", work):
        if event == "start":
            depth += 1
        elif event == "end":
            if depth == 2 and element.tag == f"{{{_CT}}}Override":
                overrides.append((element.get("PartName") or "", element.get("ContentType") or ""))
            elif depth == 2 and element.tag == f"{{{_CT}}}Default":
                defaults.add(element.get("ContentType") or "")
            depth -= 1
    first: dict[str, str] = {}
    for name, content_type in work.each(overrides):
        first.setdefault(content_type, name)
    workbook = next((first[t] for t in _WORKBOOK_TYPES if t in first), None)
    if workbook is None:
        if not defaults & set(_WORKBOOK_TYPES):
            raise OSError("File contains no valid workbook part")  # as `openpyxl` refuses it
        workbook = "/xl/workbook.xml"
    strings = first.get(_SHARED_STRINGS)
    return workbook[1:], strings[1:] if strings is not None else None


def _xlsx_workbook(
    archive: zipfile.ZipFile, part: str, work: _Work
) -> tuple[bool, list[tuple[str, str, str]]]:
    """Whether the workbook counts dates from 1904 (`workbookPr/@date1904`), and its sheet
    entries (name, state, relationship id) in order, entries with no id left out (as `openpyxl`
    drops them)."""
    date1904 = False
    sheets: list[tuple[str, str, str]] = []
    pending: list[tuple[str, str, str]] = []
    depth = 0
    for event, element in _read_part(archive, part, work):
        if event == "start":
            depth += 1
            if depth == 2 and element.tag == _s("sheets"):
                pending = []
            elif depth == 2 and element.tag == _s("workbookPr"):
                stated = element.get("date1904")
                date1904 = stated is not None and stated not in ("false", "f", "0", "")
        elif event == "end":
            if depth == 3 and element.tag == _s("sheet"):
                rel_id = element.get(f"{{{_REL}}}id")
                if rel_id:
                    state = element.get("state") or "visible"
                    pending.append((element.get("name") or "", state, rel_id))
            elif depth == 2 and element.tag == _s("sheets"):
                sheets = pending  # the last `sheets` stands
            depth -= 1
    return date1904, sheets


def _xlsx_table(archive: zipfile.ZipFile, part: str, work: _Work) -> tuple[Box, str, int]:
    """A table part: its range, its display name and its header rows (0 or 1)."""
    attributes: dict[str, str] = {}
    for event, element in _read_part(archive, part, work):
        if event == "start" and not attributes:
            attributes = {
                "ref": element.get("ref") or "",
                "name": element.get("displayName") or "",
                "header": element.get("headerRowCount") or "1",
            }
    header = 0 if attributes["header"].strip() == "0" else 1
    return _xlsx_box(attributes["ref"]), attributes["name"], header


def _read_xlsx(stream: io.BytesIO, work: _Work) -> list[_Sheet]:
    """The workbook's worksheets as stored, read by the parser itself (`_xlsx_sheet` and the
    readers above; owner, 2026-12-19): the cells each sheet stores, its merged ranges and named
    tables; nothing is bound to a worksheet object, so no merge, hyperlink or comment range is
    expanded into cells, and no drawing, chart or pivot table is read. Cached values only: no
    formula is evaluated, no macro and no external link is kept. A worksheet part or a table part
    is read once, for the first entry that names it (U16-R1). A missing part is a `KeyError`
    (`missing_part`)."""
    with zipfile.ZipFile(stream) as archive:
        valid = set(work.each(archive.namelist()))
        workbook_part, strings_part = _xlsx_manifest(archive, work)
        strings = _xlsx_strings(archive, strings_part, work) if strings_part else []
        date1904, entries = _xlsx_workbook(archive, workbook_part, work)
        names: dict[str, str] = {}  # one object for each part name (`_Rel.part`)
        book_rels = _xlsx_rels(archive, workbook_part, valid, names, work)
        dates, durations = _xlsx_date_styles(archive, work)
        epoch = _xlsx_epoch(date1904)
        sheets: list[_Sheet] = []
        read: set[str] = set()  # the worksheet and table parts read, by `_Rel.part`
        for position, (name, state, rel_id) in enumerate(work.each(entries)):
            work.chars(len(rel_id))  # hashed and compared once
            rel = book_rels[rel_id]  # an unknown id is a KeyError: `missing_part`
            if not rel.present or rel.chartsheet:
                continue
            if rel.part in read:  # one part listed as several sheets
                continue
            read.add(rel.part)
            cells = _Cells(strings, dates, durations, epoch)
            merges, table_ids = _xlsx_sheet(archive, rel.target, cells, work)
            sheet_rels = _xlsx_rels(archive, rel.target, valid, names, work)
            named: list[tuple[Box, str, int]] = []
            for table_id in work.each(table_ids):
                work.chars(len(table_id))  # hashed and compared once
                table = sheet_rels[table_id]  # an unknown id is a KeyError
                if table.part in read:  # one table part listed again
                    continue
                read.add(table.part)
                named.append(_xlsx_table(archive, table.target, work))
            sheets.append(_Sheet(position, name, state, cells.values, merges, named))
    return sheets


def _part_name(target: str) -> str:
    """A part name as the package compares it: no leading `/`, `.` and `..` resolved, any case."""
    return posixpath.normpath(target.lstrip("/")).casefold()


def _clip(box: Box, values: Mapping[tuple[int, int], str], work: _Work) -> Box | None:
    """`box` with its far edges clipped to the cells inside it that hold text; None when none."""
    r0, c0, r1, c1 = box
    inside = [(r, c) for r, c in work.each(values) if r0 <= r <= r1 and c0 <= c <= c1]
    if not inside:
        return None
    return r0, c0, max(r for r, _ in work.each(inside)), max(c for _, c in work.each(inside))


def _xlsx_grid(
    values: Mapping[tuple[int, int], str],
    merges: Sequence[Box],
    box: Box,
    header_rows: int,
    work: _Work,
) -> tuple[int, int, list[TableCell]] | None:
    """The cells of the range `box`, built from the stored cells only: a merged range whose first
    cell lies in the range is one cell with its spans, clipped to the range, and a value it covers
    is not a cell of its own. No position is visited: the positions the clipped merges cover
    (counted with repeats, as overlapping merges repeat them) are held to `MAX_TABLE_CELLS` first,
    None when they pass it (the table is dropped), and a merge visits only the rows of its range
    that hold a stored cell (U16-S2). The table's own size is checked before this is called."""
    import bisect

    r0, c0, r1, c1 = box
    clipped = [
        (mr0, mc0, min(mr1, r1), min(mc1, c1))
        for mr0, mc0, mr1, mc1 in work.each(merges)
        if r0 <= mr0 <= r1 and c0 <= mc0 <= c1
    ]
    if _too_large(sum((b - a + 1) * (d - c + 1) for a, c, b, d in work.each(clipped))):
        return None
    spans = {
        (mr0, mc0): (mr1 - mr0 + 1, mc1 - mc0 + 1) for mr0, mc0, mr1, mc1 in work.each(clipped)
    }
    places = {key for key in work.each(values) if r0 <= key[0] <= r1 and c0 <= key[1] <= c1}
    places.update(spans)
    by_row: dict[int, list[int]] = {}
    for r, c in work.each(sorted(places)):
        by_row.setdefault(r, []).append(c)
    rows = sorted(by_row)
    covered: set[tuple[int, int]] = set()  # stored places a merge covers, not its first cell
    for mr0, mc0, mr1, mc1 in work.each(clipped):
        for i in work.each(range(bisect.bisect_left(rows, mr0), bisect.bisect_right(rows, mr1))):
            cols = by_row[rows[i]]
            for k in work.each(
                range(bisect.bisect_left(cols, mc0), bisect.bisect_right(cols, mc1))
            ):
                if (rows[i], cols[k]) != (mr0, mc0):
                    covered.add((rows[i], cols[k]))
    cells: list[TableCell] = []
    for r, c in work.each(sorted(places - covered)):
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
    from openpyxl.utils.cell import get_column_letter

    work = _Work()
    core = _checked_core(data, options, work, built=None)  # every part is streamed, charged
    sheets = _open(lambda stream: _read_xlsx(stream, work), data)
    builder = _Builder(options, work)

    def ref(box: Box) -> str:
        r0, c0, r1, c1 = box
        first = f"{get_column_letter(c0)}{r0}"
        return first if (r0, c0) == (r1, c1) else f"{first}:{get_column_letter(c1)}{r1}"

    for sheet in work.each(sheets):
        values = sheet.values
        if not values:
            continue
        if sheet.state == "veryHidden":  # no menu shows it, only code (ING-095)
            builder.vanished(1)
            continue
        name = sheet.name
        builder.reset_path()
        builder.heading(name, 1, {"sheet": name})
        named = list(work.each(sheet.named))
        # (row, column, kind, payload); a table's payload ends with its index on the sheet
        items: list[tuple[int, int, str, Any]] = []
        if not builder.tables_on:  # ING-131: every row is a paragraph, as outside a table
            by_row: dict[int, list[int]] = {}
            for r, c in work.each(values):
                by_row.setdefault(r, []).append(c)
            for r, cols in work.each(by_row.items()):
                items.append((r, min(cols), "row", (r, sorted(cols))))
        elif named:
            inside = [box for box, _, _ in work.each(named)]
            loose: dict[int, list[int]] = {}
            for r, c in work.each(values):
                if not any(a <= r <= c2 and b <= c <= d for a, b, c2, d in work.each(inside)):
                    loose.setdefault(r, []).append(c)
            for r, cols in work.each(loose.items()):
                items.append((r, min(cols), "row", (r, sorted(cols))))
            for index, (box, table_name, header) in enumerate(work.each(named)):
                clipped = _clip(box, values, work)
                if clipped is not None:  # a table with no text takes no number (ING-112)
                    items.append((box[0], box[1], "table", (clipped, table_name, header, index)))
        else:
            rows = [r for r, _ in work.each(values)]
            cols = [c for _, c in work.each(values)]
            box = (min(rows), min(cols), max(rows), max(cols))
            items.append((box[0], box[1], "table", (box, None, 0, 0)))
        for _, _, kind, payload in work.each(sorted(items, key=lambda item: (item[0], item[1]))):
            if kind == "row":
                r, cols_here = payload
                parts = [values[(r, c)] for c in work.each(cols_here)]
                address = ref((r, cols_here[0], r, cols_here[-1]))
                builder.joined("paragraph", parts, "\t", {"sheet": name, "cell_range": address})
                continue
            box, table_name, header, index = payload
            label = f"sheet:{sheet.position}/table:{index}"
            if _too_large((box[2] - box[0] + 1) * (box[3] - box[1] + 1)):
                builder.drop_table(label)  # before its grid is built (U16-S2)
                continue
            grid = _xlsx_grid(values, sheet.merges, box, header, work)
            if grid is None:
                builder.drop_table(label)
                continue
            rows_n, cols_n, cells = grid
            native: dict[str, object] = {"sheet": name, "cell_range": ref(box)}
            path = builder.path
            if table_name is not None:
                native["table_name"] = table_name
                path = (*path, table_name)
            builder.table(rows_n, cols_n, header, cells, native, path=path, label=label)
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
