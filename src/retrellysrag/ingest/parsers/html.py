"""The HTML parser (spec 03 section 8.3 "HTML"; ING-095, ING-103, ING-104, ING-110, ING-112,
ING-140, ING-141; spec 01 DAT-003, DAT-121, section 7.2; spec 15 SEC-091; M1 P2 Task 19).

`lxml` reads the page through `ingest.parsers.safe_lxml` (the options of SEC-091, the limits that
fail a hostile page); it is imported inside functions, never at module level. The page is decoded
as ING-104 says, then parsed as UTF-8. The tree is read directly, with no wrapper library
(CH-128). No script runs and nothing is fetched (ING-074): an `img`, `link`,
`script src`, `iframe` or `base` is read as markup, never opened.

**Blocks.** The parser supplies no `text`: the assembler builds it (ING-110). In document order,
each with `heading_path` (the enclosing headings; on a heading, its own text):

* `h1` to `h6`: `heading`, `level` 1 to 6;
* `p`, `dt`, `summary`, `address`, `legend` and the text that stands loose in a container (a
  `div`, `section`, `td`-less `blockquote`, `body`...): `paragraph`. Text runs are white-space
  collapsed; `<br>` is a line break (`\\n`);
* `li`: `list_item`, one per item, a nested list's items after its parent's own text; a `p` or
  loose text in an item is its `list_item` first, then a `paragraph` for each further block;
  text standing in a list outside its items is a `paragraph` in its place (U17-F10);
* `pre`: `code`, its text as written (leading blank lines and trailing white space trimmed),
  `code_language` from a `language-<x>` or `lang-<x>` class on the `pre` or its first `code`;
* `figcaption`: `caption`; a picture is not ingested (no `figure` block, ING-334);
* `table`: one `table` block with its cell grid (ING-140: rows, columns, spans, header flag,
  caption), its rows serialized one per line by `ingest.tables.serialize_rows` (ING-141) and
  `table_id` `t<n>` in reading order from 1 (ING-112). With `ingest.special.tables` off
  (ING-131) the table's text is read as paragraphs: its caption, then one paragraph per row, the
  row's non-empty cells joined by a tab, no `table_id` and no grid, and the parser drops
  `has_tables` from the capabilities it used. A table with no text takes no number. A nested
  table is the text of its cell.
  Header rows are the leading rows that are in a `thead` or hold only `th` cells. Text and
  elements standing in a table, a table section or a row outside its cells are read before the
  table, in document order, where a browser shows them (foster parenting, U17-F10).

`nav`, `header`, `footer` and `aside` are dropped with what they hold (spec 03 8.3; not counted:
they are page furniture, not hidden). So are `head` (read for metadata only) and what a viewer
does not show as text: `svg`, `canvas`, `iframe`, `object`, `embed`, form controls (`select`,
`datalist`, `button`, `input`) and media. Everything else is content, a `noscript`, an element
hidden only by a CSS class rule and unknown elements included (ING-333 names these limits).

**Hidden content** (ING-095): `script`, `style`, `template`, comments, and an element with a
`hidden` attribute, an `aria-hidden="true"`, or an inline `style` whose last `display` is `none`,
last `visibility` `hidden`, last `font-size` or `opacity` zero, whose last `position` is
`absolute` or `fixed` with a last `left` or `top` at or below -`OFFSCREEN_PX` CSS pixels, or whose
last `text-indent` is at or below it (`px`; the absolute units `cm`, `mm`, `q`, `in`, `pt` and `pc`
at CSS's 96 px to the inch; `em` and `rem` at 16 px; a bare number as pixels; a number may have an
exponent, `-1e4px`; owner, U17-F12, narrowed by the coordinator, U17-R5 and U17-S5). Other units
(`%`, `vw`, `ch`...) are read. A negative `bottom` or `right`, and
any offset on a `relative` box, are read: that box can stand on the page (ING-333 names the
limit). `!important` is read; comments are taken out by a linear scan, one left open running to
the end of the style as CSS reads it (U17-R2). The element is dropped with its
descendants; a hidden `<body>` or `<html>` hides the whole page (U17-F11). Each dropped place that
held text is counted once in the warning `hidden_dropped=<n>`: an empty `script src=...` holds none.
A comment or hidden element standing directly in a table, a table section or a row counts too, and
flags the table block (U17-F9). Hidden content in `head` is neither read, counted nor flagged. A
block that lost text inside it carries `native.flags = ["hidden_text_dropped"]`; where a whole
region vanished between blocks (or a block's only text was hidden), the block before and the block
after carry it, as Task 18 does for Word.

**`native`** holds `dom_path`, the element's XPath in the page as parsed (local names in lower
case, every step with its 1-based index among the siblings of the same name, dropped and hidden
siblings counted: `/html[1]/body[1]/main[1]/p[2]`); loose text takes its container's path.

**Metadata** (DAT-003). `title` is `<title>`, else `og:title`; `author` is `<meta name=author>`;
`properties` holds `keywords` and `description` from the metas of those names; the dates are
`<meta property=article:published_time>` and `<meta name=date>` (`embedded_created`) and the JSON-LD
`datePublished` (`embedded_created`) and `dateModified` (`embedded_modified`) of any
`application/ld+json` script, in document order, `found_in` `meta:<key>` or `json-ld:<key>`. A
JSON-LD script that is not JSON is counted in the warning `json_ld_unreadable=<n>`.

**Bounded work** (ING-103, U17-F2, as U16-R1 for Office). Every block's characters count
against `MAX_DOCUMENT_CHARS` as it is added, a table's before its text is built: each cell's
text once for every position it fills, plus the separators and, in the wide form, the column
names `serialize_rows` writes in every row; a table's positions count against
`MAX_DOCUMENT_POSITIONS`, each cell's spanned positions as it is read whether tables are on or
off (U17-R7), and with tables on the positions no cell covers. The budget is the document's (an
EPUB's, across its pages).

**Errors.** `ING_PARSE_FAILED` with `detail.cause` from an allow-list: `resource_limit`,
`too_many_attributes` (`safe_lxml`), `table_too_large` (a table of more than `MAX_TABLE_CELLS`
positions, or whose spans cover more), `document_too_large` (over the document budget) and
`too_deep` (`RecursionError`). Any other exception
keeps its own type, and the parse child then answers `ING_PARSE_FAILED` without its text
(ING-103).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from retrellysrag.ingest.blocks import (
    Block,
    ParseResult,
    RawDate,
    TableCell,
    TableGrid,
    superseded,
)
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers import safe_lxml
from retrellysrag.ingest.tables import WIDE_COLUMNS, serialize_rows, tables_enabled
from retrellysrag.model.errors import RagError, make_error

if TYPE_CHECKING:
    from lxml.etree import _Element as Element

__all__ = [
    "FLAG_HIDDEN",
    "PARSER_REVISION",
    "Builder",
    "HtmlParser",
    "create_parser",
    "local_name",
    "read_page",
]

PARSER_REVISION = "4"  # the logic of this module (`epub` builds on it); lxml's version is added
FLAG_HIDDEN = "hidden_text_dropped"  # ING-095
# [CAL] ING-103: the most positions (rows x columns) one table may have, and the most its cells'
# spans may cover (counted with repeats). A table that size is a data dump; the cost of the
# serialized text and of the grid is linear in it.
MAX_TABLE_CELLS = 2**20
# [CAL] ING-103 (U17-F2, as U16-R1 for Office): the most characters one document may give, a
# table's counted before its text is built (a spanned cell's text once for every position it
# fills), and the most table positions. The parse answer is capped at 64 MiB and holds a
# table's text twice (block text and grid), so a quarter of the cap keeps a document under it;
# the positions are four tables at the table limit. Shared by every page of an EPUB.
MAX_DOCUMENT_CHARS = 2**24
MAX_DOCUMENT_POSITIONS = 2**22
# [CAL] ING-095 (owner, U17-F12; U17-R5): an `absolute` or `fixed` element whose `left` or `top`
# is this many CSS pixels or more to the negative side, or any element whose `text-indent` is, is
# off-screen, hidden.
OFFSCREEN_PX = 1000
_MAX_COLSPAN = 1000  # the HTML limits on `colspan` and `rowspan`
_MAX_ROWSPAN = 65534
_BREAK = ""  # stands for `<br>` while a run is collected
_SURROGATES = re.compile("[\ud800-\udfff]")
_LANGUAGE = re.compile(r"^(?:language|lang)-(.+)$")
_IMPORTANT = re.compile(r"!\s*important", re.IGNORECASE)

_REGIONS = frozenset({"nav", "header", "footer", "aside"})
_HIDDEN_TAGS = frozenset({"script", "style", "template"})
_SKIPPED = frozenset(
    {
        "head", "title", "meta", "link", "base", "svg", "canvas", "iframe", "object", "embed",
        "select", "datalist", "option", "optgroup", "button", "input", "img",
        "picture", "source", "track", "audio", "video", "map", "area", "param", "hr", "wbr",
    }
)  # fmt: skip
_INLINE = frozenset(
    {
        "a", "abbr", "acronym", "b", "bdi", "bdo", "big", "br", "cite", "code", "data", "del",
        "dfn", "em", "font", "i", "ins", "kbd", "label", "mark", "math", "nobr", "q", "s",
        "samp", "small", "span", "strike", "strong", "sub", "sup", "textarea", "time", "tt",
        "u", "var",
    }
)  # fmt: skip
_TEXT_BLOCKS = frozenset({"p", "dt", "summary", "address", "legend"})
_HEADINGS = {f"h{n}": n for n in range(1, 7)}
_LISTS = frozenset({"ul", "ol", "menu", "dir"})
_SECTIONS = frozenset({"thead", "tbody", "tfoot"})
_COLUMNS = frozenset({"colgroup", "col"})
_ZERO = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)(?:[a-z]+|%)?")
# A CSS length: a number, an exponent allowed (U17-S5), and a unit; the value is in lower case.
_LENGTH = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(px|em|rem|pt|pc|in|cm|mm|q)?")
# CSS pixels per unit: the absolute units at 96 px to the inch, `em` and `rem` at 16 px.
_PX_PER = {
    "px": 1.0,
    "em": 16.0,
    "rem": 16.0,
    "in": 96.0,
    "pt": 96 / 72,
    "pc": 96 / 6,
    "cm": 96 / 2.54,
    "mm": 96 / 25.4,
    "q": 96 / 101.6,
}
_POSITIONED = frozenset({"absolute", "fixed"})
_OFFSETS = ("left", "top")


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


def local_name(element: Element) -> str | None:
    """The lower-case local name of an element node, or None for a comment, an instruction or an
    entity reference."""
    tag = element.tag
    if not isinstance(tag, str):
        return None
    if tag[0] == "{":
        tag = tag.rsplit("}", 1)[1]
    return tag.lower()


def _offscreen(value: str) -> bool:
    """True for a length of `OFFSCREEN_PX` CSS pixels or more to the negative side."""
    match = _LENGTH.fullmatch(value)
    if match is None:
        return False
    return float(match.group(1)) * _PX_PER[match.group(2) or "px"] <= -OFFSCREEN_PX


def _without_comments(style: str) -> str:
    """`style` with its CSS comments taken out, by a linear scan (U17-R2): a comment runs from
    `/*` to the next `*/`, or to the end when none follows."""
    kept: list[str] = []
    pos = 0
    while True:
        start = style.find("/*", pos)
        if start < 0:
            kept.append(style[pos:])
            return "".join(kept)
        kept.append(style[pos:start])
        end = style.find("*/", start + 2)
        if end < 0:
            return "".join(kept)
        pos = end + 2


def _style_hides(style: str) -> bool:
    """True when the style's last declarations hide the element (ING-095): `display` `none`,
    `visibility` `hidden`, a zero `font-size` or `opacity`, an `absolute` or `fixed` position
    with `left` or `top` off the screen, or a `text-indent` off it (owner, U17-F12; U17-R5)."""
    last: dict[str, str] = {}
    for declaration in _without_comments(style).split(";"):
        name, sep, value = declaration.partition(":")
        if sep:
            last[name.strip().lower()] = _IMPORTANT.sub("", value).strip().lower()
    if last.get("display") == "none" or last.get("visibility") == "hidden":
        return True
    if any(_ZERO.fullmatch(last.get(key, "")) for key in ("font-size", "opacity")):
        return True
    if _offscreen(last.get("text-indent", "")):
        return True
    return last.get("position") in _POSITIONED and any(
        _offscreen(last.get(key, "")) for key in _OFFSETS
    )


def _hidden(element: Element, name: str) -> bool:
    if name in _HIDDEN_TAGS or element.get("hidden") is not None:
        return True
    if (element.get("aria-hidden") or "").strip().lower() == "true":
        return True
    style = element.get("style")
    return style is not None and _style_hides(style)


def _holds_text(element: Element) -> bool:
    return any(piece.strip() for piece in element.itertext())


def _normalize(pieces: Sequence[str]) -> str:
    """A run's text: white space collapsed within each line, lines at `<br>`, empty ones gone."""
    lines = (" ".join(part.split()) for part in "".join(pieces).split(_BREAK))
    return "\n".join(line for line in lines if line)


def _span(value: str | None, limit: int) -> int:
    """A `colspan` or `rowspan` as HTML reads it: leading digits, at least 1, at most `limit`."""
    match = re.match(r"\s*(\d+)", value or "")
    return min(max(int(match.group(1)), 1), limit) if match else 1


def _serial_overhead(grid: TableGrid, *, wide: int) -> int:
    """The characters `serialize_rows` writes for `grid` beyond its cells' texts (counted with
    their escapes as the cells are read): `| ` and ` |` around each position and each row; in
    the wide form (more than `wide` columns) each column's name with `: ` and `; ` in every row.
    An upper bound, computed from the cells alone."""
    positions = grid.rows * grid.columns
    if grid.columns <= wide:
        return 3 * positions + 2 * grid.rows
    names = [len(str(c + 1)) for c in range(grid.columns)]
    last = grid.header_rows - 1
    for cell in grid.cells:
        if last >= 0 and cell.row <= last < cell.row + cell.row_span and cell.text:
            for c in range(cell.column, min(grid.columns, cell.column + cell.col_span)):
                names[c] = len(cell.text) + cell.text.count("|")
    return grid.rows * sum(n + 4 for n in names) + grid.rows


class Builder:
    """Collects the blocks of one or more pages: the heading path, the table numbers, the count of
    dropped places and the flags. `extra` is added to every block's `native` (EPUB's spine
    item)."""

    def __init__(self, options: ParseOptions) -> None:
        wide = options.get("ingest.tables.wide_columns", WIDE_COLUMNS)
        self.wide = (
            max(1, wide) if isinstance(wide, int) and not isinstance(wide, bool) else WIDE_COLUMNS
        )
        self.tables_on = tables_enabled(options)  # ING-131
        self.blocks: list[Block] = []
        self.tables = 0
        self.dropped = 0
        self.chars = 0  # the document budget's running totals (U17-F2)
        self.positions = 0
        self.extra: Mapping[str, object] = {}
        self._stack: list[tuple[int, str]] = []
        self._flag_next = False  # a region vanished: the next block carries the flag too

    def reset_path(self) -> None:
        self._stack.clear()
        self._flag_next = False

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(text for _, text in self._stack)

    def charge(self, positions: int, chars: int) -> None:
        """Count work against the document's budget; over it, the document fails
        `document_too_large` (U17-F2)."""
        self.positions += positions
        self.chars += chars
        if self.positions > MAX_DOCUMENT_POSITIONS or self.chars > MAX_DOCUMENT_CHARS:
            raise _failed("document_too_large")

    def add(self, block: Block, dom_path: str, dropped: int = 0, *, charged: bool = False) -> None:
        """Append `block`, its text counted against the budget unless the caller `charged` it
        already (a table, before its text was built)."""
        if not charged:
            self.charge(0, len(block.text))
        native: dict[str, object] = {"dom_path": dom_path, **self.extra}
        if dropped or self._flag_next:
            native["flags"] = [FLAG_HIDDEN]
        self._flag_next = False
        self.dropped += dropped
        self.blocks.append(superseded(block, native=native))  # charged once (U17-S1)

    def vanished(self, dropped: int) -> None:
        """A region held only hidden content: both neighbours carry the flag. A block that
        carries it already is left as it is (U17-T1)."""
        self.dropped += dropped
        if self.blocks and self.blocks[-1].native.get("flags") != [FLAG_HIDDEN]:
            last = self.blocks[-1]
            self.blocks[-1] = superseded(last, native={**last.native, "flags": [FLAG_HIDDEN]})
        self._flag_next = True

    def heading(self, text: str, level: int, dom_path: str, dropped: int) -> None:
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, text))
        self.add(
            Block(kind="heading", text=text, level=level, heading_path=self.path), dom_path, dropped
        )

    def text(
        self,
        kind: Any,
        text: str,
        dom_path: str,
        dropped: int,
        *,
        charged: bool = False,
        **fields: Any,
    ) -> None:
        self.add(
            Block(kind=kind, text=text, heading_path=self.path, **fields),
            dom_path,
            dropped,
            charged=charged,
        )


@dataclass
class _Run:
    """The inline content that has gathered between two blocks of a container."""

    pieces: list[str]
    dropped: int = 0


class _Reader:
    def __init__(self, builder: Builder) -> None:
        from lxml import etree

        self.b = builder
        self.etree = etree

    # --- text of inline content ------------------------------------------------------------------

    def _piece(self, pieces: list[str], text: str | None) -> None:
        if text:
            pieces.append(text.replace(_BREAK, "�") if _BREAK in text else text)

    def _entity(self, node: Element) -> str:
        import html.entities

        name = getattr(node, "name", None) or ""
        return html.entities.html5.get(f"{name};", "")

    def _collect(self, root: Element) -> tuple[list[str], int]:
        """The text of the content of `root` (not its tail) as pieces, with `_BREAK` for `<br>`,
        and the number of dropped places that held text. Block-level boundaries inside read as a
        space; hidden elements, comments and the skipped ones are left out. Iterative: the depth
        is the page's."""
        etree = self.etree
        pieces: list[str] = []
        dropped = 0
        self._piece(pieces, root.text)
        stack = [(root, iter(root))]
        while stack:
            element, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                if stack:  # `element` is a child of the frame below
                    if local_name(element) not in _INLINE:
                        pieces.append(" ")
                    self._piece(pieces, element.tail)
                continue
            name = local_name(child)
            if name is None:
                if child.tag is etree.Comment:
                    dropped += 1 if (child.text or "").strip() else 0
                elif child.tag is etree.Entity:
                    self._piece(pieces, self._entity(child))
                self._piece(pieces, child.tail)
            elif _hidden(child, name):
                dropped += 1 if _holds_text(child) else 0
                self._piece(pieces, child.tail)
            elif name in _SKIPPED or name in _REGIONS:
                self._piece(pieces, child.tail)
            elif name == "br":
                pieces.append(_BREAK)
                self._piece(pieces, child.tail)
            else:
                if name not in _INLINE:
                    pieces.append(" ")
                self._piece(pieces, child.text)
                stack.append((child, iter(child)))
        return pieces, dropped

    def _text_of(self, element: Element) -> tuple[str, int]:
        pieces, dropped = self._collect(element)
        return _normalize(pieces), dropped

    # --- blocks ----------------------------------------------------------------------------------

    def document(self, root: Element) -> None:
        name = local_name(root) or ""
        if name != "html":
            if _hidden(root, name):
                self._hidden_page(root)
            else:
                self._flow(root, f"/{name}[1]", "paragraph")
            return
        page_hidden = _hidden(root, name)  # ING-095: a hidden `<html>` hides its body (U17-F11)
        counters: dict[str, int] = {}
        for child in root:
            child_name = local_name(child)
            if child_name is None:
                continue
            counters[child_name] = counters.get(child_name, 0) + 1
            if child_name == "body":
                if page_hidden or _hidden(child, child_name):
                    self._hidden_page(child)
                else:
                    self._flow(child, f"/html[1]/body[{counters[child_name]}]", "paragraph")

    def _hidden_page(self, body: Element) -> None:
        """A hidden body: nothing is read, and it counts once when it held text."""
        if _holds_text(body):
            self.b.vanished(1)

    def _flush(self, run: _Run, kind: str, path: str) -> str:
        """The run as a block, or as the neighbours' flags when it holds only hidden content.
        Returns the kind of the next run's block."""
        text = _normalize(run.pieces)
        dropped = run.dropped
        run.pieces, run.dropped = [], 0
        if text:
            self.b.text(kind, text, path, dropped)
            return "paragraph"
        if dropped:
            self.b.vanished(dropped)
        return kind

    def _flow(self, element: Element, path: str, kind: str) -> None:
        """The children of a container: blocks, and the text between them as paragraphs (the
        first as `kind`)."""
        etree = self.etree
        run = _Run([])
        self._piece(run.pieces, element.text)
        counters: dict[str, int] = {}
        for child in element:
            name = local_name(child)
            if name is None:
                if child.tag is etree.Comment:
                    run.dropped += 1 if (child.text or "").strip() else 0
                elif child.tag is etree.Entity:
                    self._piece(run.pieces, self._entity(child))
                self._piece(run.pieces, child.tail)
                continue
            counters[name] = counters.get(name, 0) + 1
            step = f"{path}/{name}[{counters[name]}]"
            if _hidden(child, name):
                run.dropped += 1 if _holds_text(child) else 0
            elif name in _SKIPPED or name in _REGIONS:
                pass
            elif name == "br":
                run.pieces.append(_BREAK)
            elif name in _INLINE:
                pieces, dropped = self._collect(child)
                run.pieces.extend(pieces)
                run.dropped += dropped
            else:
                kind = self._flush(run, kind, path)
                before = len(self.b.blocks)
                self._block(child, name, step, kind)
                if len(self.b.blocks) > before:  # the first block of the container is taken
                    kind = "paragraph"
            self._piece(run.pieces, child.tail)
        self._flush(run, kind, path)

    def _block(self, element: Element, name: str, step: str, kind: str) -> None:
        """One block-level element; `kind` is the kind of a text block while the container's
        first block is not yet taken (`list_item` in an item)."""
        if name in _HEADINGS:
            text, dropped = self._text_of(element)
            if text:
                self.b.heading(text, _HEADINGS[name], step, dropped)
            elif dropped:
                self.b.vanished(dropped)
        elif name in _TEXT_BLOCKS or name == "figcaption":
            text, dropped = self._text_of(element)
            if text:
                self.b.text("caption" if name == "figcaption" else kind, text, step, dropped)
            elif dropped:
                self.b.vanished(dropped)
        elif name == "pre":
            self._code(element, step)
        elif name == "table":
            self._table(element, step)
        elif name in _LISTS:  # items, and text standing loose between them (U17-F10)
            self._flow(element, step, "paragraph")
        elif name == "li":
            self._flow(element, step, "list_item")
        else:
            self._flow(element, step, "paragraph" if name == "dd" else kind)

    def _code(self, element: Element, step: str) -> None:
        pieces, dropped = self._collect(element)
        text = "".join(pieces).replace(_BREAK, "\n").lstrip("\r\n").rstrip()
        language = None
        carriers = [element, *[c for c in element if local_name(c) == "code"][:1]]
        for carrier in carriers:
            for token in (carrier.get("class") or "").split():
                match = _LANGUAGE.match(token)
                if match and language is None:
                    language = match.group(1)
        if text.strip():
            self.b.text("code", text, step, dropped, code_language=language)
        elif dropped:
            self.b.vanished(dropped)

    def _loose(self, run: _Run, child: Element, name: str, step: str, path: str) -> None:
        """A child of a table, a table section or a row that is not part of the table's
        structure: read before the table, where a browser shows it (foster parenting, U17-F10)."""
        if name in _SKIPPED or name in _REGIONS:
            return
        if name == "br":
            run.pieces.append(_BREAK)
        elif name in _INLINE:
            pieces, dropped = self._collect(child)
            run.pieces.extend(pieces)
            run.dropped += dropped
        else:
            self._flush(run, "paragraph", path)
            self._block(child, name, step, "paragraph")

    def _table(self, element: Element, step: str) -> None:
        """A table: its rows, header rows and caption, then its block. A comment or a hidden
        element anywhere in its structure counts in the table's `dropped` (U17-F9); text and
        other elements standing in it outside its cells are read first, in document order
        (U17-F10). Two passes: the rows are found first (a row span is clipped to the rows
        that follow), then the table is read in order."""
        etree = self.etree
        rows: list[tuple[Element, bool, str]] = []
        caption: str | None = None
        dropped = 0
        # In document order: loose text, a loose element (with its step and container), a row.
        events: list[tuple[Any, ...]] = []

        def loose_text(text: str | None) -> None:
            if text:
                events.append(("text", " ", text))

        def other(child: Element) -> int:
            """A comment or an entity reference: the places it drops."""
            if child.tag is etree.Comment:
                return 1 if (child.text or "").strip() else 0
            if child.tag is etree.Entity:
                events.append(("text", self._entity(child)))
            return 0

        def group(parent: Element, in_head: bool, path: str) -> None:
            nonlocal dropped
            loose_text(parent.text)
            counters: dict[str, int] = {}
            for child in parent:
                name = local_name(child)
                if name is None:
                    dropped += other(child)
                else:
                    counters[name] = counters.get(name, 0) + 1
                    child_step = f"{path}/{name}[{counters[name]}]"
                    if _hidden(child, name):
                        dropped += 1 if _holds_text(child) else 0
                    elif name == "tr":
                        events.append(("row", len(rows)))
                        rows.append((child, in_head, child_step))
                    else:
                        events.append(("loose", child, name, child_step))
                loose_text(child.tail)

        loose_text(element.text)
        counters: dict[str, int] = {}
        for child in element:
            name = local_name(child)
            if name is None:
                dropped += other(child)
                loose_text(child.tail)
                continue
            counters[name] = counters.get(name, 0) + 1
            child_step = f"{step}/{name}[{counters[name]}]"
            if _hidden(child, name):
                dropped += 1 if _holds_text(child) else 0
            elif name == "caption" and caption is None:
                text, lost = self._text_of(child)
                caption, dropped = (text or None), dropped + lost
            elif name in _SECTIONS:
                group(child, name == "thead", child_step)
            elif name == "tr":
                events.append(("row", len(rows)))
                rows.append((child, False, child_step))
            elif name not in _COLUMNS:
                events.append(("loose", child, name, child_step))
            loose_text(child.tail)

        run = _Run([])  # the table's loose content, read before the table
        occupied: dict[int, set[int]] = {}
        cells: list[TableCell] = []
        covered = columns = 0
        header_rows = 0
        header_open = True
        for event in events:
            if event[0] == "text":
                run.pieces.extend(event[1:])
                continue
            if event[0] == "loose":
                run.pieces.append(" ")
                self._loose(run, *event[1:], step)
                continue
            r = event[1]
            tr, in_head, tr_step = rows[r]
            col = 0
            taken = occupied.pop(r, set())
            only_th = True
            count = 0
            run.pieces.append(" ")
            self._piece(run.pieces, tr.text)
            cell_counters: dict[str, int] = {}
            for cell in tr:
                run.pieces.append(" ")
                name = local_name(cell)
                if name is None:
                    dropped += 1 if cell.tag is etree.Comment and (cell.text or "").strip() else 0
                    if cell.tag is etree.Entity:
                        self._piece(run.pieces, self._entity(cell))
                    self._piece(run.pieces, cell.tail)
                    continue
                cell_counters[name] = cell_counters.get(name, 0) + 1
                if _hidden(cell, name):
                    dropped += 1 if _holds_text(cell) else 0
                    self._piece(run.pieces, cell.tail)
                    continue
                if name not in {"td", "th"}:
                    self._loose(run, cell, name, f"{tr_step}/{name}[{cell_counters[name]}]", step)
                    self._piece(run.pieces, cell.tail)
                    continue
                while col in taken:
                    col += 1
                width = _span(cell.get("colspan"), _MAX_COLSPAN)
                height = min(_span(cell.get("rowspan"), _MAX_ROWSPAN), len(rows) - r)
                covered += width * height
                if covered > MAX_TABLE_CELLS:
                    raise _failed("table_too_large")
                pieces, lost = self._collect(cell)
                dropped += lost
                text = _normalize(pieces).replace("\n", " ")
                # Its positions whether tables are on or off (U17-R7); with tables on, its text
                # once for every position it fills (U17-F2).
                chars = width * height * (len(text) + text.count("|")) if self.b.tables_on else 0
                self.b.charge(width * height, chars)
                cells.append(TableCell(r, col, text, height, width, is_header=name == "th"))
                for below in range(1, height):
                    occupied.setdefault(r + below, set()).update(range(col, col + width))
                col += width
                columns = max(columns, col)
                only_th = only_th and name == "th"
                count += 1
                self._piece(run.pieces, cell.tail)
            if header_open and (in_head or (count and only_th)):
                header_rows += 1
            else:
                header_open = False
        if len(rows) * columns > MAX_TABLE_CELLS:
            raise _failed("table_too_large")
        self._flush(run, "paragraph", step)
        if not any(cell.text for cell in cells):
            if dropped:
                self.b.vanished(dropped)
            return
        if not self.b.tables_on:  # ING-131: the table's text is read as ordinary paragraphs
            self._table_as_paragraphs(cells, caption, step, dropped)
            return
        grid = TableGrid(
            rows=len(rows),
            columns=columns,
            header_rows=header_rows,
            cells=tuple(cells),
            caption=caption,
        )
        # The rest of the serialized text's cost: positions no cell covers, the separators of
        # every position, and in the wide form each column's name in every row (ING-141).
        self.b.charge(
            max(0, len(rows) * columns - covered), _serial_overhead(grid, wide=self.b.wide)
        )
        self.b.tables += 1
        self.b.text(
            "table",
            "\n".join(serialize_rows(grid, wide_columns=self.b.wide)),
            step,
            dropped,
            charged=True,
            table_id=f"t{self.b.tables}",
            table=grid,
        )

    def _table_as_paragraphs(
        self, cells: Sequence[TableCell], caption: str | None, step: str, dropped: int
    ) -> None:
        """A table with `ingest.special.tables` off (ING-131): the caption, then one paragraph per
        row, the texts of the row's non-empty cells joined by a tab; no `table_id`, no grid. A
        merged cell is read once."""
        rows: dict[int, list[str]] = {}
        for cell in sorted(cells, key=lambda c: (c.row, c.column)):
            if cell.text.strip():
                rows.setdefault(cell.row, []).append(cell.text.strip())
        texts = ([caption] if caption else []) + ["\t".join(row) for row in rows.values()]
        for n, text in enumerate(texts):
            self.b.text("paragraph", text, step, dropped if n == 0 else 0)


def read_page(root: Element, builder: Builder) -> None:
    """Add the blocks of the page `root` to `builder` (the HTML parser and `epub` use it; `epub`
    reads XHTML through the XML parser, so every name is read by its local name)."""
    _Reader(builder).document(root)


# --- metadata ------------------------------------------------------------------------------------


@dataclass
class _Meta:
    title: str | None = None
    author: str | None = None
    dates: list[RawDate] | None = None
    properties: dict[str, object] | None = None
    unreadable: int = 0


def _collapsed(value: str | None) -> str | None:
    return " ".join((value or "").split()) or None


def _json_ld_dates(text: str) -> list[RawDate] | None:
    """The dates a JSON-LD script gives, in document order, or None when it is not JSON."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    found: list[RawDate] = []
    stack: list[object] = [data]
    seen = 0
    while stack and seen < 100_000:
        node = stack.pop()
        seen += 1
        if isinstance(node, dict):
            for key, kind in (
                ("datePublished", "embedded_created"),
                ("dateModified", "embedded_modified"),
            ):
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    found.append(RawDate(kind, value.strip(), f"json-ld:{key}"))
            stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))
    return found


def _metadata(root: Element) -> _Meta:
    meta = _Meta(dates=[], properties={})
    assert meta.dates is not None and meta.properties is not None
    og_title = None
    for element in root.iter():
        name = local_name(element)
        if name == "title" and meta.title is None:
            parent = element.getparent()
            if parent is not None and local_name(parent) == "head":
                meta.title = _collapsed("".join(element.itertext()))
        elif name == "meta":
            key = (element.get("name") or "").strip().lower()
            prop = (element.get("property") or "").strip().lower()
            content = _collapsed(element.get("content"))
            if content is None:
                continue
            if prop == "og:title" and og_title is None:
                og_title = content
            elif key == "author" and meta.author is None:
                meta.author = content
            elif key in {"keywords", "description"}:
                meta.properties.setdefault(key, content)
            elif prop == "article:published_time":
                meta.dates.append(RawDate("embedded_created", content, f"meta:{prop}"))
            elif key == "date":
                meta.dates.append(RawDate("embedded_created", content, "meta:date"))
        elif name == "script" and (element.get("type") or "").strip().lower() == (
            "application/ld+json"
        ):
            found = _json_ld_dates("".join(element.itertext()))
            if found is None:
                meta.unreadable += 1
            else:
                meta.dates.extend(found)
    meta.title = meta.title or og_title
    return meta


# --- the parser ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class HtmlParser:
    name: str
    version: str

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        decoded, replaced = decode(data)
        text = _SURROGATES.sub("�", decoded)
        builder = Builder(options)
        meta = _Meta(dates=[], properties={})
        try:
            root = safe_lxml.parse_html(text)
            if root is not None:
                read_page(root, builder)
                meta = _metadata(root)
        except RecursionError:
            raise _failed("too_deep") from None
        warnings: list[str] = []
        if replaced:
            warnings.append(f"decode_replaced={replaced}")
        if builder.dropped:
            warnings.append(f"hidden_dropped={builder.dropped}")
        if meta.unreadable:
            warnings.append(f"json_ld_unreadable={meta.unreadable}")
        return ParseResult(
            blocks=tuple(builder.blocks),
            title=meta.title,
            author=meta.author,
            date_candidates=tuple(meta.dates or ()),
            properties=dict(meta.properties or {}),
            capabilities=FORMATS["html"].capabilities
            - (frozenset() if builder.tables_on else {"has_tables"}),
            warnings=tuple(warnings),
        )


def create_parser(format_id: str) -> HtmlParser:
    if format_id != "html":
        raise LookupError(f"the html module has no parser for {format_id!r}")
    return HtmlParser("lxml", f"{PARSER_REVISION}+{safe_lxml.lxml_version()}")
