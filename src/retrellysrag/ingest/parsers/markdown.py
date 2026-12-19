"""The Markdown parser (spec 03 section 8.3 "Markdown"; ING-110, ING-111, ING-140, ING-170,
ING-181, ING-183, section 10.1; spec 01 DAT-003, DAT-126, section 7.2).

`markdown-it-py` (CommonMark with pipe tables) reads the body; its line maps place each block in
the file. The extracted text is the decoded file text with `\\n` endings (`ParseResult.text`,
DAT-126), so every block's text is the file's own characters and its offsets slice to it (the
assembler refuses any other, ING-110). A block starts at its first non-blank character and ends
at its last (an indented code block keeps its whole lines).

Blocks, in file order, each with `heading_path` (the enclosing headings; on a heading, its own
text):

* front matter: when the first line is `---` and a later line is `---` (python-frontmatter's
  YAML boundary), the lines between and the fences are one `paragraph` block flagged
  `native.front_matter`. No closing fence means no front matter;
* `heading`: the heading's own text without its `#` marks or underline, `level` 1 to 6;
* `paragraph`; `list_item`: a list item's marker and first paragraph (a further paragraph, a
  nested list, a code block in the item are blocks of their own); `code`: a fenced or indented
  code block with its fences, `code_language` the first word of a fence's info string; an HTML
  block and a block quote's paragraphs are `paragraph`s;
* `table`: a pipe table. The block text is the file's lines of the table (never a rendering);
  `table_id` is `t<n>` in reading order, and `table` is the cell grid (ING-140), with the header
  row first. With `ingest.special.tables` off (ING-131, U17-F6) each row line of the table is a
  `paragraph` at its file offsets instead (the delimiter row stays in the text and is in no
  block), with no `table_id` and no grid, and `has_tables` is not among the capabilities used.
  A link reference definition and a thematic break are not blocks.

**Front matter** is read with `python-frontmatter`'s YAML handler. Its keys become
`ParseResult.properties` by their exact names (`version`, `project`, `tags`, `keywords`, and the
rest: the metadata step reads scope hints and tags from there, ING-181, ING-183). A property is
a JSON value: a date is its ISO text, a key is text, and a value that is not JSON (not a finite
number, binary, a set) or that would need more than `MAX_VALUE_NODES` nodes to copy (an alias
bomb: aliases are shared, so copying expands them) is dropped and counted in the warning
`front_matter_dropped=<n>`. `title` is the front matter's `title` when it is text or a number,
`author` its `author` (text, or a list of text joined with `, `); the dates are the `date`,
`created`, `updated` and `modified` keys whose value is text or a date (`RawDate` kind
`frontmatter`, `found_in` the key, `raw_text` as written: for a value YAML reads as a date, the
plain scalar's own text, after any anchor or tag, in the node PyYAML's composer gives the key it
keeps, the last of a repeated key (an alias gives the text of the value it names; a quoted or
block value gives its ISO text); U17-F4, U17-R4). Front matter that is not a mapping or
that the YAML library refuses is still a flagged block, with the warning
`front_matter_unreadable` and no property: the document is never failed for it.

`parse_text` is the parse of text already decoded and normalized (the notebook parser feeds a
cell to it, with the corpus's `tables` toggle).

**Version.** `<revision>+<markdown-it-py>+<python-frontmatter>+<PyYAML>`: PyYAML reads the front
matter for python-frontmatter, so its version moves the fingerprint too (U17-F15).
"""

from __future__ import annotations

import importlib.metadata
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from retrellysrag.ingest.blocks import Block, ParseResult, RawDate, TableCell, TableGrid
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.tables import tables_enabled

__all__ = [
    "MAX_TOTAL_NODES",
    "MAX_VALUE_NODES",
    "MarkdownParser",
    "create_parser",
    "parse_text",
]

PARSER_REVISION = "3"
MAX_VALUE_NODES = 10_000  # [CAL] nodes copied for one front matter value
MAX_TOTAL_NODES = 100_000  # [CAL] nodes copied for the whole front matter
_MAX_DEPTH = 8
_DATE_KEYS = ("date", "created", "updated", "modified")  # spec 03 section 10.1
_FENCE = re.compile(r"-{3,}[ \t]*")
_ATX_MARK = re.compile(r"[ \t>\-+*0-9.)]*#{1,6}[ \t]*")


class _Dropped(Exception):
    """A front matter value that cannot be a property (not JSON, or over its node budget)."""


# --- front matter ------------------------------------------------------------------------------


def _front_matter(text: str) -> tuple[int, str] | None:
    """The end of the closing fence line and the text between the fences, or None."""
    first_end = text.find("\n")
    if first_end < 0 or not _FENCE.fullmatch(text[:first_end]):
        return None
    pos = first_end + 1
    while True:
        newline = text.find("\n", pos)
        end = len(text) if newline < 0 else newline
        if _FENCE.fullmatch(text[pos:end]):
            return end, text[first_end + 1 : pos]
        if newline < 0:
            return None
        pos = newline + 1


def _plain(value: object, left: list[int], depth: int = 0) -> object:
    """`value` as a JSON value, spending one unit of `left[0]` for each node visited; raises
    `_Dropped` for a value that is not JSON or that exhausts the budget."""
    left[0] -= 1
    if left[0] < 0 or depth > _MAX_DEPTH:
        raise _Dropped
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, str):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _Dropped
        return value
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, list | tuple):
        return [_plain(v, left, depth + 1) for v in value]
    if isinstance(value, dict):
        out: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str | int | float | bool | datetime | date) and key is not None:
                raise _Dropped
            text_key = _plain(key, left, depth + 1)
            out[str(text_key)] = _plain(item, left, depth + 1)
        return out
    raise _Dropped  # bytes, a set, any other object


@dataclass(frozen=True)
class _Front:
    properties: dict[str, object]
    title: str | None
    author: str | None
    dates: tuple[RawDate, ...]
    dropped: int


def _load_front(inner: str) -> Mapping[Any, Any] | None:
    """The front matter mapping (None for an empty one); raises ValueError when the text is not
    a mapping or the YAML library refuses it."""
    import yaml  # python-frontmatter's own dependency: the error classes of its YAML handler
    from frontmatter.default_handlers import YAMLHandler

    try:
        data = YAMLHandler().load(inner)
    except (yaml.YAMLError, ValueError, RecursionError, OverflowError):
        raise ValueError("unreadable") from None
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("not a mapping")
    return data


def _source_texts(inner: str) -> dict[str, str]:
    """The text of each top-level plain scalar value as written, by its key's text: the slice
    from the start of the scalar's own token (after any anchor or tag, U17-R4) to the end of the
    value node PyYAML's composer gives (linear, U17-F4). A repeated key gives the value the
    loader keeps, its last, whatever its style: a later quoted value gives no text. An alias gives
    the text of the value it names. Only called on text the loader has read."""
    import yaml
    from yaml.nodes import MappingNode, ScalarNode
    from yaml.tokens import ScalarToken

    root = yaml.compose(inner, Loader=yaml.SafeLoader)
    kept: dict[str, object] = {}
    if isinstance(root, MappingNode):
        for key, value in root.value:
            if isinstance(key, ScalarNode):
                kept[key.value] = value
    plain = [
        v for v in kept.values() if isinstance(v, ScalarNode) and not v.style
    ]  # the values that may give a text
    if not plain:
        return {}
    starts = {
        token.end_mark.index: token.start_mark.index
        for token in yaml.scan(inner, Loader=yaml.SafeLoader)
        if isinstance(token, ScalarToken) and token.plain
    }
    out: dict[str, str] = {}
    for name, value in kept.items():
        if isinstance(value, ScalarNode) and not value.style:
            end = value.end_mark.index
            start = starts.get(end)
            if start is not None:
                out[name] = inner[start:end]
    return out


def _read_front(inner: str) -> _Front:
    data = _load_front(inner) or {}
    properties: dict[str, object] = {}
    dropped = 0
    total = [MAX_TOTAL_NODES]
    for key, value in data.items():
        budget = max(min(MAX_VALUE_NODES, total[0]), 0)
        left = [budget]
        try:
            properties[str(_plain(key, [1]))] = _plain(value, left)
        except _Dropped:
            dropped += 1
        total[0] -= budget if left[0] < 0 else budget - left[0]
    return _Front(
        properties=properties,
        title=_title(data.get("title")),
        author=_author(data.get("author")),
        dates=_dates(inner, data),
        dropped=dropped,
    )


def _title(value: object) -> str | None:
    if isinstance(value, str):
        return value if value.strip() else None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return str(value)
    return None


def _author(value: object) -> str | None:
    if isinstance(value, str):
        return value if value.strip() else None
    if isinstance(value, list):
        names = [v for v in value if isinstance(v, str) and v.strip()]
        return (", ".join(names)) if names else None
    return None


def _dates(inner: str, data: Mapping[Any, Any]) -> tuple[RawDate, ...]:
    out: list[RawDate] = []
    sources: dict[str, str] | None = None
    for key, value in data.items():
        if key not in _DATE_KEYS:
            continue
        if isinstance(value, str) and value.strip():
            raw = value.strip()
        elif isinstance(value, datetime | date):
            if sources is None:
                sources = _source_texts(inner)
            raw = sources.get(key) or value.isoformat()
        else:
            continue
        out.append(RawDate(kind="frontmatter", raw_text=raw, found_in=key))
    return tuple(out)


# --- the body ----------------------------------------------------------------------------------


class _Body:
    """Block texts and offsets of the body lines, which start at `base` of the whole text."""

    def __init__(self, text: str, base: int) -> None:
        self.text = text
        self.lines = text[base:].split("\n")
        self.starts: list[int] = []
        pos = base
        for line in self.lines:
            self.starts.append(pos)
            pos += len(line) + 1

    def span(self, first: int, last: int, *, whole_lines: bool = False) -> tuple[int, int] | None:
        """The offsets of lines `first` to `last` (inclusive; blank lines at the end are not part
        of the span), or None when they hold nothing."""
        last = min(last, len(self.lines) - 1)
        while last > first and not self.lines[last].strip():
            last -= 1
        if first > last or not self.lines[first].strip() and first == last:
            return None
        start = self.starts[first]
        if not whole_lines:
            line = self.lines[first]
            start += len(line) - len(line.lstrip(" \t"))
        end = self.starts[last] + len(self.lines[last])
        if not whole_lines:
            end = self.starts[last] + len(self.lines[last].rstrip(" \t"))
        return (start, end) if end > start else None


class _Builder:
    def __init__(self, body: _Body, *, tables: bool = True) -> None:
        self.body = body
        self.tables_on = tables  # ING-131
        self.blocks: list[Block] = []
        self.tables = 0
        self._stack: list[tuple[int, str]] = []

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(text for _, text in self._stack)

    def add(self, kind: Any, start: int, end: int, **fields: Any) -> None:
        fields.setdefault("heading_path", self.path)
        self.blocks.append(
            Block(
                kind=kind,
                text=self.body.text[start:end],
                char_start=start,
                char_end=end,
                **fields,
            )
        )

    def lines(self, kind: Any, first: int, last: int, **fields: Any) -> None:
        whole = fields.pop("whole_lines", False)
        span = self.body.span(first, last, whole_lines=whole)
        if span is not None:
            self.add(kind, *span, **fields)

    def heading(self, level: int, inline: Any) -> None:
        content: str = inline.content
        first, end_line = inline.map
        if not content.strip():
            return
        lines = self.body.lines
        marks = _ATX_MARK.match(lines[first])
        head, _, rest = content.partition("\n")
        found = lines[first].find(head, marks.end() if marks else 0)
        if found < 0:  # not where the library says: the line itself
            self.lines("heading", first, end_line - 1, level=level)
            return
        start = self.body.starts[first] + found
        if not rest:
            end = start + len(head)
        else:
            tail = content.rsplit("\n", 1)[1]
            end = self.body.starts[end_line - 1] + lines[end_line - 1].rfind(tail) + len(tail)
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, content))
        self.add("heading", start, end, level=level)

    def table(self, tokens: Sequence[Any], open_at: int) -> int:
        """The table whose `table_open` is `tokens[open_at]`; the index after its close."""
        first, end_line = tokens[open_at].map
        rows: list[list[tuple[str, bool]]] = []
        row_lines: list[tuple[int, int]] = []
        header = True
        header_rows = 0
        i = open_at + 1
        while tokens[i].type != "table_close":
            kind = tokens[i].type
            if kind == "thead_open":
                header = True
            elif kind == "tbody_open":
                header = False
            elif kind == "tr_open":
                rows.append([])
                if tokens[i].map is not None:
                    row_lines.append(tuple(tokens[i].map))
                header_rows += 1 if header else 0
            elif kind in ("th_open", "td_open"):
                rows[-1].append((tokens[i + 1].content, kind == "th_open"))
            i += 1
        columns = max((len(r) for r in rows), default=0)
        cells = tuple(
            TableCell(row=r, column=c, text=text, is_header=is_header)
            for r, row in enumerate(rows)
            for c, (text, is_header) in enumerate(row)
        )
        if not self.tables_on:  # ING-131: each row line is a paragraph (U17-F6)
            for row_first, row_end in row_lines:
                self.lines("paragraph", row_first, row_end - 1)
            return i + 1
        span = self.body.span(first, end_line - 1)
        if span is not None and cells:
            self.tables += 1
            grid = TableGrid(rows=len(rows), columns=columns, header_rows=header_rows, cells=cells)
            self.add("table", *span, table_id=f"t{self.tables}", table=grid, native={})
        return i + 1


def _walk(tokens: Sequence[Any], builder: _Builder) -> None:
    i = 0
    while i < len(tokens):
        token = tokens[i]
        kind = token.type
        if kind == "heading_open":
            builder.heading(int(token.tag[1:]), tokens[i + 1])
            i += 3
        elif kind == "list_item_open" and tokens[i + 1].type == "paragraph_open":
            # The item's marker and first paragraph are one block; its other children follow.
            builder.lines("list_item", token.map[0], tokens[i + 1].map[1] - 1)
            i += 4
        elif kind == "paragraph_open":
            builder.lines("paragraph", token.map[0], token.map[1] - 1)
            i += 3
        elif kind == "fence":
            info = token.info.strip().split()
            builder.lines(
                "code",
                token.map[0],
                token.map[1] - 1,
                code_language=info[0] if info else None,
            )
            i += 1
        elif kind == "code_block":
            builder.lines("code", token.map[0], token.map[1] - 1, whole_lines=True)
            i += 1
        elif kind == "html_block":
            builder.lines("paragraph", token.map[0], token.map[1] - 1)
            i += 1
        elif kind == "table_open":
            i = builder.table(tokens, i)
        else:
            i += 1


def parse_text(text: str, *, warnings: Sequence[str] = (), tables: bool = True) -> ParseResult:
    """The parse of `text`, already decoded with `\\n` endings only; `warnings` come first in the
    result's. `tables` is the corpus's `ingest.special.tables` (ING-131): off, a pipe table's
    rows are paragraphs."""
    from markdown_it import MarkdownIt

    front = _front_matter(text)
    notes = list(warnings)
    blocks: list[Block] = []
    title = author = None
    dates: tuple[RawDate, ...] = ()
    properties: dict[str, object] = {}
    base = 0
    if front is not None:
        end, inner = front
        blocks.append(
            Block(
                kind="paragraph",
                text=text[:end],
                heading_path=(),
                char_start=0,
                char_end=end,
                native={"front_matter": True},
            )
        )
        base = min(end + 1, len(text))
        try:
            read = _read_front(inner)
        except ValueError:
            notes.append("front_matter_unreadable")
        else:
            properties, title, author, dates = read.properties, read.title, read.author, read.dates
            if read.dropped:
                notes.append(f"front_matter_dropped={read.dropped}")
    body = _Body(text, base)
    builder = _Builder(body, tables=tables)
    md = MarkdownIt("commonmark").enable("table")
    _walk(md.parse(text[base:]), builder)
    return ParseResult(
        blocks=(*blocks, *builder.blocks),
        text=text,
        title=title,
        author=author,
        date_candidates=dates,
        properties=properties,
        capabilities=FORMATS["markdown"].capabilities - (frozenset() if tables else {"has_tables"}),
        warnings=tuple(notes),
    )


def _library_version(dist: str) -> str:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


@dataclass(frozen=True)
class MarkdownParser:
    """The base parser of `markdown`: `name` is the Markdown library's, `version` this module's
    revision with the installed versions of it, of the front matter library and of the YAML
    library that reads the front matter (U17-F15)."""

    name: str = "markdown-it-py"
    version: str = (
        f"{PARSER_REVISION}+{_library_version('markdown-it-py')}"
        f"+{_library_version('python-frontmatter')}+{_library_version('pyyaml')}"
    )

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        decoded, replaced = decode(data)
        text = decoded.replace("\r\n", "\n").replace("\r", "\n")
        return parse_text(
            text,
            warnings=(f"decode_replaced={replaced}",) if replaced else (),
            tables=tables_enabled(options),
        )


def create_parser(format_id: str) -> MarkdownParser:
    if format_id != "markdown":
        raise LookupError(f"the markdown module has no parser for {format_id!r}")
    return MarkdownParser()
