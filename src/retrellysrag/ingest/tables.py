"""Tables (spec 03 section 9.2; ING-131, ING-140 to ING-144; master MST-066; spec 01 DAT-148).

A table is a cell grid (`TableGrid`, ING-140: the canonical form, stored by spec 02) and rows of
extracted text. This module owns four things:

* **The serial form** (`serialize_rows`, ING-141): one line per grid row, `| a | b |` for at most
  `wide_columns` columns and `name: value; name: value` for wider tables; a merged cell repeats
  its text in every position it spans, `|` inside a cell is `\\|` and a line break becomes one
  space, so a row is always one line. A column's name is its last header row's cell, else its
  1-based number (`column_names`). The Office parsers write their table blocks with it; CSV
  keeps its own text (DAT-126) and Markdown keeps the file's lines.
* **The summary** (`summary_text`, ING-144, MST-066): fixed text, built without a model, from
  the caption, the shape, the header and the first body rows in the serial form.
* **Row-group chunks** (`chunk_table`, ING-142, ING-143): the rows of one table pack into chunks
  up to the target with `ingest.drafts.pack`; the header rows are part of the first chunk's
  text and the index header of every later one; a row above the maximum is split by the
  oversize rule and flagged `row_split`. A chunk's `cell_range` names the rows it covers: an
  Excel table's in the sheet's own cells, from the table's origin in `native.cell_range`
  (`sheet_origin`), every other table's relative to the table, row 1 its first row (U18-F4).
  Each cell takes its mask from the masked version text where it sits, so the stored grid
  never shows what the text hides; the summary is built from the masked grid and masked again
  as a whole (U18-F5, U18-S1; `_masked`). `support_indexes` names the drafts a table's summary
  links to (DAT-148).
* **The version text's scan** (`scan_with_table_context`, U18-D3): the text's findings, those
  of each table's header rows read with its body rows on one line, and each cell's characters
  at every place it has once they are masked at one. Task 27 masks the version text with it.

Which text a row has. A chunk's `text` is an exact span of the version's extracted text
(DAT-010), so rows are found in the text the parsers produced, not rebuilt from the grid:

* a table in **one block** has one line of the block's text per grid row (the Office tables:
  `serialize_rows` joined by line breaks); a Markdown table has one more line, the delimiter
  row after its header rows (`|---|---|`), which belongs to no row and is skipped;
* a table in **several blocks** (CSV: one block per record, which may span lines) has one block
  per row, in order; a single block that carries `native.row_range` is one such record.

A block whose lines do not fit either form is read line by line, each non-blank line a row: the
chunks keep their exact spans, and `cell_range` counts those lines. Row spans lose their
leading and trailing whitespace; a blank row has no unit.

Sizes are counted by `ingest.drafts.pack` on the exact span (ING-202). Step 7's merge of a small
last chunk into the one before it is for runs of text chunks and does not apply to a table
(step 9: its rows pack to the target), so the minimum is set to 0 here.

`ingest.special.tables` off (ING-131): `tables_enabled` reads the toggle from `ParseOptions`; a
parser that honors it emits the table's text as paragraph blocks with no `table_id` and no grid
(the Office parsers do, and drop `has_tables` from the capabilities they used).

Errors: `ValueError` for a caller's bug (a block that is not a table block, a table with no grid
or id, a range outside the text, a mask that changes a text's length), a per-document failure
(plan choice 15). Nothing here catches an exception: an error the scan raises in
`scan_with_table_context` propagates, and the caller records it as a scan failure
(`ING_SCAN_FAILED`, ING-094), never storing the text unscanned.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Final, Literal

from retrellysrag.ingest.assemble import Assembled
from retrellysrag.ingest.blocks import Block, TableGrid
from retrellysrag.ingest.drafts import (
    FLAG_ROW_SPLIT,
    ChunkDraft,
    ChunkSettings,
    PlacementIndex,
    TablePlan,
    Unit,
    pack,
    placement_for,
)
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.models.sizing import SizingTokenizer
from retrellysrag.security.secrets import ALLOW_MARKER, ScanFinding
from retrellysrag.security.secrets import mask as mask_findings

__all__ = [
    "SUMMARY_ROWS",
    "TABLES_KEY",
    "WIDE_COLUMNS",
    "TableChunks",
    "cell_range",
    "chunk_table",
    "column_names",
    "scan_with_table_context",
    "serialize_rows",
    "sheet_origin",
    "summary_text",
    "support_indexes",
    "tables_enabled",
]

TABLES_KEY: Final = "ingest.special.tables"  # ING-131
WIDE_COLUMNS: Final = 12  # [CAL] ING-141: `ingest.tables.wide_columns` when not set
SUMMARY_ROWS: Final = 3  # [CAL] ING-144: `ingest.tables.summary_rows` when not set

_LINE_BREAKS = re.compile("[\r\n\v\f\x1c-\x1e\x85  ]+")
# The row under a Markdown table's header: cells of dashes with optional colons, between pipes.
_DELIMITER = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*")


def tables_enabled(options: ParseOptions) -> bool:
    """`ingest.special.tables` (ING-131): on unless the setting is the boolean `False`. A value
    of another type is not a toggle and leaves tables on, as the configuration default does."""
    return options.get(TABLES_KEY, True) is not False


# --- the serial form (ING-141) -------------------------------------------------------------------


def _cell_line(text: str) -> str:
    """A cell inside a serialized row: a line break is one space, `|` is `\\|`."""
    return _LINE_BREAKS.sub(" ", text).replace("|", "\\|")


def _matrix(grid: TableGrid, first: int = 0, stop: int | None = None) -> list[list[str]]:
    """The text at every position of the grid's rows `first` to `stop` (exclusive; all rows
    from `first` by default): a merged cell repeats in each position it spans, clipped to the
    grid. Only the rows asked for are built, so the cost is the stored cells plus those rows'
    positions, never the grid's rows times its widest row (U17-F3)."""
    rows, columns = max(0, grid.rows), max(0, grid.columns)
    lo = max(0, first)
    hi = rows if stop is None else max(lo, min(rows, stop))
    out = [[""] * columns for _ in range(hi - lo)]
    for cell in grid.cells:
        for r in range(max(lo, cell.row), min(hi, cell.row + cell.row_span)):
            for c in range(max(0, cell.column), min(columns, cell.column + cell.col_span)):
                out[r - lo][c] = cell.text
    return out


def _names(grid: TableGrid) -> list[str]:
    """The column names: the last header row's cells (built alone), else the numbers."""
    header = min(grid.header_rows, max(0, grid.rows))
    if header <= 0:
        return [str(i + 1) for i in range(max(0, grid.columns) if grid.rows > 0 else 0)]
    (row,) = _matrix(grid, header - 1, header)
    return [_cell_line(t) or str(i + 1) for i, t in enumerate(row)]


def column_names(grid: TableGrid) -> list[str]:
    """The name of each column: the text of its cell in the last header row (written as a cell
    is, `\\|` for a pipe), else its 1-based number. An empty header cell has its number too."""
    return _names(grid)


def _serialized(grid: TableGrid, matrix: list[list[str]], *, wide_columns: int) -> list[str]:
    names = _names(grid) if grid.columns > wide_columns else []
    lines: list[str] = []
    for row in matrix:
        cells = [_cell_line(t) for t in row]
        if names:
            lines.append("; ".join(f"{n}: {v}" for n, v in zip(names, cells, strict=True)))
        else:
            lines.append("| " + " | ".join(cells) + " |")
    return lines


def serialize_rows(grid: TableGrid, *, wide_columns: int) -> list[str]:
    """The rows of `grid`, one line each (ING-141): `| a | b |` when the grid has at most
    `wide_columns` columns, `name: value; name: value` (names from `column_names`) when it has
    more. Header rows are rows like the others."""
    return _serialized(grid, _matrix(grid), wide_columns=wide_columns)


# --- the summary (ING-144, MST-066) --------------------------------------------------------------


def summary_text(grid: TableGrid, *, summary_rows: int, wide_columns: int) -> str:
    """The text of a table's summary (ING-144): the caption when there is one (its line breaks
    one space each); `Table: <rows> rows, <columns> columns.` with the grid's own counts; `Columns:
    ` and the names of `column_names` joined by `, `; then the first `summary_rows` body rows
    (the rows after the header rows) in the serial form, one line each. Lines are joined by a
    line break with none at the end. Nothing varies between calls: no model, no clock."""
    lines: list[str] = []
    caption = _LINE_BREAKS.sub(" ", grid.caption).strip() if grid.caption else ""
    if caption:
        lines.append(caption)
    lines.append(f"Table: {grid.rows} rows, {grid.columns} columns.")
    lines.append("Columns: " + ", ".join(_names(grid)))
    first = max(0, grid.header_rows)  # the body rows, and only the ones shown, are built
    body = _matrix(grid, first, first + max(0, summary_rows))
    lines.extend(_serialized(grid, body, wide_columns=wide_columns))
    return "\n".join(lines)


# --- row-group chunks (ING-142, ING-143) ---------------------------------------------------------


def _column_letters(number: int) -> str:
    letters = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def _column_number(letters: str) -> int:
    number = 0
    for ch in letters:
        number = number * 26 + ord(ch) - ord("A") + 1
    return number


# A sheet address as the Excel parser writes `native.cell_range`: `C5` or `C5:E11`.
_SHEET_RANGE = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,6})(?::[A-Z]{1,3}[1-9][0-9]{0,6})?")


def sheet_origin(block: Block) -> tuple[int, int] | None:
    """The sheet row and column (1-based) of a table's first cell, from the `native.cell_range`
    the Excel parser gives a table block (`C5:E11` gives (5, 3)); None for a table with no sheet
    address (every other format)."""
    found = block.native.get("cell_range")
    match = _SHEET_RANGE.fullmatch(found) if isinstance(found, str) else None
    if match is None:
        return None
    return int(match.group(2)), _column_number(match.group(1))


def cell_range(
    first_row: int, last_row: int, columns: int, *, origin: tuple[int, int] = (1, 1)
) -> str:
    """The cell range of whole rows `first_row` to `last_row` (1-based, inclusive) of a table of
    `columns` columns, in spreadsheet form. Table-relative (`A2:C5`, row 1 the table's first
    row) by default; with `origin`, the sheet row and column of the table's first cell, the
    sheet's own range (a table at C5 gives `C6:E9` for rows 2 to 5 of three columns)."""
    row0, col0 = origin
    first = _column_letters(col0)
    last = _column_letters(col0 + max(1, columns) - 1)
    return f"{first}{row0 + first_row - 1}:{last}{row0 + last_row - 1}"


@dataclass(frozen=True)
class TableChunks:
    """The row-group chunks of one table, in order, and its plan (grid and summary)."""

    drafts: tuple[ChunkDraft, ...]
    plan: TablePlan


@dataclass(frozen=True)
class _Row:
    index: int  # 0-based position among the table's rows
    start: int
    end: int


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


@dataclass(frozen=True)
class _Layout:
    """Where each grid row's text sits in the version text: `serial` (one block, one line a row,
    `serialize_rows`: the Office and HTML tables), `markdown` (one block, the file's lines, the
    delimiter row left out) or `records` (one block a row: CSV)."""

    form: Literal["serial", "markdown", "records"]
    spans: list[tuple[int, int]]


def _lines(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    at = start
    while at <= end:
        found = text.find("\n", at, end)
        stop = end if found < 0 else found
        spans.append((at, stop))
        at = stop + 1
    return spans


def _spans(blocks: Sequence[Block], text: str, grid: TableGrid) -> list[tuple[int, int]]:
    """The span of each row's text: one per block for a table of records, else one per line of
    the block, without a Markdown table's delimiter row."""
    if len(blocks) > 1 or "row_range" in blocks[0].native:
        return [(b.char_start or 0, b.char_end or 0) for b in blocks]
    spans = _lines(text, blocks[0].char_start or 0, blocks[0].char_end or 0)
    if _delimiter_at(text, spans, grid):
        del spans[grid.header_rows]
    return spans


def _delimiter_at(text: str, spans: list[tuple[int, int]], grid: TableGrid) -> bool:
    h = grid.header_rows
    return (
        len(spans) == grid.rows + 1
        and 0 < h < len(spans)
        and _DELIMITER.fullmatch(text[spans[h][0] : spans[h][1]]) is not None
    )


def _layout(blocks: Sequence[Block], text: str, grid: TableGrid) -> _Layout | None:
    """The span of every grid row's text, or None when the table's text does not hold one place
    per grid row (then no cell has a known place)."""
    rows = max(0, grid.rows)
    if len(blocks) > 1 or "row_range" in blocks[0].native:
        spans = [(b.char_start or 0, b.char_end or 0) for b in blocks]
        return _Layout("records", spans) if len(spans) == rows else None
    spans = _lines(text, blocks[0].char_start or 0, blocks[0].char_end or 0)
    if len(spans) == rows:
        return _Layout("serial", spans)
    if _delimiter_at(text, spans, grid):
        del spans[grid.header_rows]
        return _Layout("markdown", spans)
    return None


def _rows(blocks: Sequence[Block], text: str, grid: TableGrid) -> list[_Row]:
    rows: list[_Row] = []
    for i, (a, b) in enumerate(_spans(blocks, text, grid)):
        a, b = _trim(text, a, b)
        if a < b:
            rows.append(_Row(i, a, b))
    return rows


# --- the secret mask: cells follow the masked text (U18-F5, U18-R1, U18-S1, U18-D3) -------------

_BREAK_OR_PIPE = re.compile(_LINE_BREAKS.pattern + "|\\|")
_MASK_BATCH: Final = 1 << 20  # characters handed to the mask or the scan at once
_CONTEXT_SLACK: Final = 1 << 16  # [CAL] single-row header contexts cost at most 2 x table + this
_GROUP_ROWS: Final = 4096  # [CAL] the least row text a grouped header context carries
# The delimiters the CSV parser chooses from (`parsers.csv.DELIMITERS`).
_CSV_DELIMITERS: Final = (",", "\t", ";", "|")
# What markdown-it's `mdTrim` strips from a table line and a cell (the parser's library).
_MD_TRIM: Final = frozenset(
    "\t\n\v\f\r \xa0   　  " + "".join(chr(c) for c in range(0x2000, 0x200B))
)
# A cell character the masked text starred: (cell index, index in the cell's text, text offset).
_Stars = list[tuple[int, int, int]]
# Where cell characters asked for stand in the text: (text offset, cell index, index in the cell).
_Hits = list[tuple[int, int, int]]
_Targets = dict[int, set[int]]  # the characters asked for, by cell index


def _line_form(text: str, *, pipes: bool) -> tuple[str, list[int] | None]:
    """`text` as it stands in a serialized row (`_cell_line`; `|` kept when not `pipes`), and
    for each character of it the offset in `text` it comes from (the space a run of line breaks
    became comes from the run's first character; both characters of `\\|` from the `|`); None
    when the two are the same."""
    pattern = _BREAK_OR_PIPE if pipes else _LINE_BREAKS
    if pattern.search(text) is None:
        return text, None
    parts: list[str] = []
    origin: list[int] = []
    at = 0
    for m in pattern.finditer(text):
        parts.append(text[at : m.start()])
        origin.extend(range(at, m.start()))
        if m.group() == "|":
            parts.append("\\|")
            origin.extend((m.start(), m.start()))
        else:
            parts.append(" ")
            origin.append(m.start())
        at = m.end()
    parts.append(text[at:])
    origin.extend(range(at, len(text)))
    return "".join(parts), origin


def _checked(mask: Callable[[str], str], text: str) -> str:
    masked = mask(text)
    if len(masked) != len(text):
        raise ValueError("chunk_table: the mask changed the length of a text (SEC-070)")
    return masked


class _Starrer:
    """Collects texts to mask with the caller's mask (a cell alone and as one line, the caption
    alone and as its summary line), hands them over in batches, and records which characters of
    which text (a cell, or the caption as the last one) the mask starred. A starred character
    of a line form maps back through its origins (`_line_form`)."""

    def __init__(self, texts: Sequence[str], mask: Callable[[str], str]) -> None:
        self.texts = texts
        self.mask = mask
        self.starred: dict[int, set[int]] = {}
        self._parts: list[str] = []
        self._segments: list[tuple[int, int, int, list[int] | None]] = []
        self._size = 0

    def segment(self, i: int, *, alone: bool) -> None:
        """Text `i` as it is (`alone`, its line breaks kept), or as one line."""
        line, origin = (self.texts[i], None) if alone else _line_form(self.texts[i], pipes=False)
        self._segments.append((self._size, i, len(line), origin))
        self._parts.append(line + "\n")
        self._size += len(line) + 1
        if self._size >= _MASK_BATCH:
            self.flush()

    def flush(self) -> None:
        if not self._parts:
            return
        batch = "".join(self._parts)
        masked = _checked(self.mask, batch)
        for offset, i, length, origin in self._segments:
            got = masked[offset : offset + length]
            line = batch[offset : offset + length]
            if got == line:
                continue
            stars = self.starred.setdefault(i, set())
            for k in range(length):
                if got[k] != line[k]:
                    stars.add(k if origin is None else origin[k])
        self._parts, self._segments, self._size = [], [], 0


def _starred_text(text: str, stars: set[int] | None, *, whole: bool) -> str:
    """`text` with the characters in `stars` (or every one, `whole`) written `*`, every `\n`
    kept (SEC-070). A run of line breaks, one space in a serialized row, is starred at its first
    character: the rest are line breaks, which carry nothing."""
    if whole:
        return re.sub(r"[^\n]", "*", text)
    if not stars:
        return text
    chars = list(text)
    for j in stars:
        if chars[j] != "\n":
            chars[j] = "*"
    return "".join(chars)


class _Aligner:
    """Walks the masked text from `at` to `end` against what a row's text must be. A literal
    (separator, number name) matches a character as it is or a `*`; a cell's character matches
    itself or a `*`, which stars it. Any other character means the text is not this row. With
    `targets`, the text offsets of the cell characters asked for are collected too."""

    def __init__(self, masked: str, at: int, end: int, targets: _Targets | None) -> None:
        self.masked, self.at, self.end, self.targets = masked, at, end, targets
        self.stars: _Stars = []
        self.hits: _Hits = []

    def literal(self, want: str) -> bool:
        stop = self.at + len(want)
        if stop > self.end:
            return False
        got = self.masked[self.at : stop]
        if got != want and any(g != w and g != "*" for g, w in zip(got, want, strict=True)):
            return False
        self.at = stop
        return True

    def cell(self, i: int, want: str, origin: list[int] | None) -> bool:
        stop = self.at + len(want)
        if stop > self.end:
            return False
        got = self.masked[self.at : stop]
        if got != want:
            for k, (g, w) in enumerate(zip(got, want, strict=True)):
                if g == w:
                    continue
                if g != "*":
                    return False
                self.stars.append((i, k if origin is None else origin[k], self.at + k))
        wanted = None if self.targets is None else self.targets.get(i)
        if wanted:
            for k in range(len(want)):
                if (k if origin is None else origin[k]) in wanted:
                    self.hits.append((self.at + k, i, k if origin is None else origin[k]))
        self.at = stop
        return True


def _row_cost(grid: TableGrid) -> int:
    """The entries of `_cells_by_row`: each cell's rows, clipped to the grid."""
    rows, columns = max(0, grid.rows), max(0, grid.columns)
    total = 0
    for cell in grid.cells:
        if max(0, cell.column) < min(columns, cell.column + cell.col_span):
            total += max(0, min(rows, cell.row + cell.row_span) - max(0, cell.row))
    return total


def _cells_by_row(grid: TableGrid) -> dict[int, list[int]]:
    """For each grid row, the indexes of the cells that cover it, in the grid's order."""
    rows, columns = max(0, grid.rows), max(0, grid.columns)
    out: dict[int, list[int]] = {}
    for i, cell in enumerate(grid.cells):
        if max(0, cell.column) < min(columns, cell.column + cell.col_span):
            for r in range(max(0, cell.row), min(rows, cell.row + cell.row_span)):
                out.setdefault(r, []).append(i)
    return out


def _name_sources(grid: TableGrid) -> list[int | str]:
    """Each column's name as `column_names` gives it: the index of the last header row's cell
    that holds it, or the number written for a column with no header text."""
    columns = max(0, grid.columns)
    header = min(grid.header_rows, max(0, grid.rows))
    out: list[int | str] = [str(c + 1) for c in range(columns)]
    if header <= 0:
        return out
    for i, cell in enumerate(grid.cells):
        if cell.text and cell.row <= header - 1 < cell.row + cell.row_span:
            for c in range(max(0, cell.column), min(columns, cell.column + cell.col_span)):
                out[c] = i
    return out


class _Forms:
    """Each cell's text as a serialized row writes it (`_cell_line`), with its origins."""

    def __init__(self, grid: TableGrid) -> None:
        self.cells = grid.cells
        self._found: dict[int, tuple[str, list[int] | None]] = {}

    def __call__(self, i: int) -> tuple[str, list[int] | None]:
        found = self._found.get(i)
        if found is None:
            found = self._found[i] = _line_form(self.cells[i].text, pipes=True)
        return found


def _serial_row(
    grid: TableGrid,
    masked: str,
    span: tuple[int, int],
    cells: list[int],
    names: list[int | str] | None,
    forms: _Forms,
    targets: _Targets | None = None,
) -> tuple[_Stars, _Hits] | None:
    """The row as `serialize_rows` writes it (the pipe form, or `name: value` with `names`),
    aligned with its line of the masked text; None when the line is not that row. The caller
    passes only a line at least as long as the row's separators (`_align_rows`), so the
    positions built never exceed the text."""
    a, b = span
    columns = max(0, grid.columns)
    positions = [-1] * columns
    for i in cells:  # a later cell over the same position wins, as in `_matrix`
        cell = grid.cells[i]
        for c in range(max(0, cell.column), min(columns, cell.column + cell.col_span)):
            positions[c] = i
    m = _Aligner(masked, a, b, targets)
    if names is None and not m.literal("| "):
        return None
    for c, i in enumerate(positions):
        if c and not m.literal("; " if names is not None else " | "):
            return None
        if names is not None:
            name = names[c]
            ok = m.literal(name) if isinstance(name, str) else m.cell(name, *forms(name))
            if not ok or not m.literal(": "):
                return None
        if i >= 0 and not m.cell(i, *forms(i)):
            return None
    if names is None and not m.literal(" |"):
        return None
    return (m.stars, m.hits) if m.at == b else None


def _markdown_row(
    grid: TableGrid,
    masked: str,
    span: tuple[int, int],
    cells: list[int],
    targets: _Targets | None = None,
) -> tuple[_Stars, _Hits] | None:
    """The row's line split as markdown-it splits a table row (trimmed; `|` between cells, `\\|`
    a pipe inside one; an empty first and last piece dropped; each piece trimmed), each cell
    aligned with its piece; None when a cell's text is not its piece."""
    a, b = span
    while a < b and masked[a] in _MD_TRIM:
        a += 1
    while b > a and masked[b - 1] in _MD_TRIM:
        b -= 1
    pieces: list[list[int]] = [[]]
    escaped = False
    for t in range(a, b):
        ch = masked[t]
        if ch == "|" and not escaped:
            pieces.append([])
        else:
            if ch == "|":
                pieces[-1].pop()  # an escaped pipe: the backslash is dropped
            pieces[-1].append(t)
        escaped = ch == "\\"
    if pieces and not pieces[0]:
        pieces.pop(0)
    if pieces and not pieces[-1]:
        pieces.pop()
    stars: _Stars = []
    hits: _Hits = []
    for i in cells:
        cell = grid.cells[i]
        piece = pieces[cell.column] if 0 <= cell.column < len(pieces) else []
        lo, hi = 0, len(piece)
        while lo < hi and masked[piece[lo]] in _MD_TRIM:
            lo += 1
        while hi > lo and masked[piece[hi - 1]] in _MD_TRIM:
            hi -= 1
        if hi - lo != len(cell.text):
            return None
        wanted = None if targets is None else targets.get(i)
        for k, t in enumerate(piece[lo:hi]):
            if wanted and k in wanted:
                hits.append((t, i, k))
            g = masked[t]
            if g == cell.text[k]:
                continue
            if g != "*":
                return None
            stars.append((i, k, t))
    return stars, hits


def _csv_field(
    masked: str, t: int, b: int, i: int, value: str, quoted: bool, wanted: set[int] | None
) -> tuple[int, _Stars, _Hits] | None:
    """Field `value` (cell `i`, -1 for a gap) at `t`, written plain or quoted (`"` around it,
    `""` for a quote): where it ends, the characters the text starred, and where the characters
    in `wanted` stand; None when it is not there."""
    stars: _Stars = []
    hits: _Hits = []
    u = t
    if quoted:
        if t >= b or masked[t] not in '"*':
            return None
        u += 1
    for k, w in enumerate(value):
        for _ in range(2 if quoted and w == '"' else 1):
            if u >= b:
                return None
            if wanted and k in wanted:
                hits.append((u, i, k))
            g = masked[u]
            if g != w:
                if g != "*":
                    return None
                stars.append((i, k, u))
            u += 1
    if quoted:
        if u >= b or masked[u] not in '"*':
            return None
        u += 1
    return u, stars, hits


_RECORD_STATES: Final = 4  # alignments of a record followed at once before giving up


def _record_row(
    grid: TableGrid,
    masked: str,
    span: tuple[int, int],
    cells: list[int],
    targets: _Targets | None = None,
) -> tuple[_Stars, _Hits] | None:
    """The record's fields (its cells by column, a gap an empty field) aligned with its text
    under each delimiter the CSV parser chooses from. A field is quoted when its text starts with
    `"`, plain otherwise; a `*` where a field starts may be either, and a `*` where a delimiter
    or a quote stands is read as it. Every alignment that reaches the record's end is kept and
    their starred characters are joined, so the true one's are among them; None when none
    does, or when more than a few stay open at once."""
    a, b = span
    by_column: dict[int, int] = {}
    for i in cells:
        by_column[grid.cells[i].column] = i
    last = max(by_column, default=-1)
    for d in _CSV_DELIMITERS:
        states: dict[int, tuple[_Stars, _Hits]] = {a: ([], [])}
        for c in range(last + 1):
            i = by_column.get(c, -1)
            value = grid.cells[i].text if i >= 0 else ""
            wanted = None if targets is None or i < 0 else targets.get(i)
            following: dict[int, tuple[_Stars, _Hits]] = {}
            for t, (stars, hits) in states.items():
                if c:
                    if t >= b or masked[t] not in (d, "*"):
                        continue
                    t += 1
                first = masked[t] if t < b else ""
                ends: list[tuple[int, _Stars, _Hits]] = []
                for quoted in (False, True):
                    if (first == '"' and not quoted) or (first not in '"*' and quoted):
                        continue
                    found = _csv_field(masked, t, b, i, value, quoted, wanted)
                    if found is not None and (found[0] == b or masked[found[0]] in (d, "*")):
                        ends.append(found)
                for n, (end, more, at) in enumerate(ends):
                    # The lists of a state are extended in place by its one successor; a second
                    # successor, or two paths that meet, take copies (their stars are joined).
                    if end in following:
                        following[end][0].extend([*stars, *more])
                        following[end][1].extend([*hits, *at])
                        continue
                    base = (stars, hits) if n == 0 and len(ends) == 1 else (list(stars), list(hits))
                    base[0].extend(more)
                    base[1].extend(at)
                    following[end] = base
            states = following
            if not states or len(states) > _RECORD_STATES:
                break
        else:
            if b in states:
                return states[b]
    return None


def _placeable(grid: TableGrid, layout: _Layout | None, size: int) -> _Layout | None:
    """`layout` when its rows can be matched at a cost bounded by the table's text: a grid whose
    cells cover more row entries than twice the text plus a slack is not the text's table (each
    entry is at least one separator of a row's text)."""
    if layout is None or _row_cost(grid) > 2 * size + _CONTEXT_SLACK:
        return None
    return layout


def _align_rows(
    grid: TableGrid,
    layout: _Layout,
    masked: str,
    *,
    wide_columns: int,
    targets: _Targets | None = None,
) -> Iterator[tuple[list[int], tuple[int, int], tuple[_Stars, _Hits] | None]]:
    """For each grid row: the cells covering it, its span, and its alignment with the masked
    text by the matcher of the layout's form (None: the text there is not the row)."""
    by_row = _cells_by_row(grid)
    columns = max(0, grid.columns)
    wide = columns > wide_columns
    # A serialized row is at least its separators long (`| ` and ` | ` a column, or a name of
    # one character, `: ` and `; `); a shorter line is not the row, and nothing of a width the
    # text does not have is built for it (the names are built for the first line that fits).
    shortest = 5 * columns - 2 if wide else 3 * columns + 1
    names: list[int | str] | None = None
    forms = _Forms(grid)
    for r, span in enumerate(layout.spans):
        found = by_row.get(r, [])
        if layout.form == "serial":
            if span[1] - span[0] < shortest:
                got = None
            else:
                if wide and names is None:
                    names = _name_sources(grid)
                got = _serial_row(grid, masked, span, found, names, forms, targets)
        elif layout.form == "markdown":
            got = _markdown_row(grid, masked, span, found, targets)
        else:
            got = _record_row(grid, masked, span, found, targets)
        yield found, span, got


def _masked(
    grid: TableGrid,
    blocks: Sequence[Block],
    masked: str,
    mask: Callable[[str], str],
    *,
    wide_columns: int,
) -> TableGrid:
    """`grid` with each cell masked as the masked version text masks it where the cell sits
    (U18-S1; owner's decision): a cell's characters are in clear only where they are in clear
    in the text. A cell has a place in every row line it covers (a merged cell in each position
    it spans) and, in the wide form, as the name of its column in every row; a character the
    text starred at any of its places is starred. A row whose text is not the row (`_layout`,
    the row matchers) gives its cells no place: when its masked text holds a `*` each of its
    cells is starred whole, otherwise each is masked alone and as one line by `mask`. The
    caption, which no table's text holds, is masked alone and as its summary line."""
    cells = grid.cells
    caption = len(cells)
    starrer = _Starrer([c.text for c in cells] + [grid.caption or ""], mask)
    stars = starrer.starred
    whole: set[int] = set()
    alone: set[int] = set()

    def no_place(found: Sequence[int], text: str) -> None:
        if "*" in text:
            whole.update(found)
        else:
            alone.update(found)

    size = sum((b.char_end or 0) - (b.char_start or 0) for b in blocks)
    layout = _placeable(grid, _layout(blocks, masked, grid), size)
    if layout is None:
        no_place(range(len(cells)), "".join(masked[b.char_start : b.char_end] for b in blocks))
    else:
        for found, span, got in _align_rows(grid, layout, masked, wide_columns=wide_columns):
            if got is None:
                no_place(found, masked[span[0] : span[1]])
            else:
                for i, j, _ in got[0]:
                    stars.setdefault(i, set()).add(j)
    for i in sorted(alone - whole):
        if cells[i].text:
            starrer.segment(i, alone=True)
            starrer.segment(i, alone=False)
    if grid.caption:
        starrer.segment(caption, alone=True)
        starrer.segment(caption, alone=False)
    starrer.flush()
    return replace(
        grid,
        cells=tuple(
            replace(c, text=_starred_text(c.text, stars.get(i), whole=i in whole))
            for i, c in enumerate(cells)
        ),
        caption=None
        if grid.caption is None
        else _starred_text(grid.caption, stars.get(caption), whole=False),
    )


class _MaskedColumns:
    """A CSV block's `native.columns` (the header's field names) as the masked grid has them: a
    name that is not its header cell's text is starred whole. Built once a table."""

    def __init__(self, grid: TableGrid, masked: TableGrid) -> None:
        self.plain = {c.column: c.text for c in grid.cells if c.row == 0}
        self.starred = {c.column: c.text for c in masked.cells if c.row == 0}
        self._seen: dict[int, tuple[list, list]] = {}  # by the list's id, the list kept alive

    def __call__(self, names: object) -> object:
        if not isinstance(names, list):
            return names
        entry = self._seen.get(id(names))
        found = entry[1] if entry is not None and entry[0] is names else None
        if found is None:
            found = [
                self.starred[n]
                if self.plain.get(n) == name
                else _starred_text(str(name), None, whole=True)
                for n, name in enumerate(names)
            ]
            self._seen[id(names)] = (names, found)
        return list(found)


# --- the version text's scan: header rows read with their body rows (U18-D3) --------------------


class _Contexts:
    """Context lines for the scan: each a table's header rows, then body rows, one space between
    them (a line break inside a record read as a space, so lengths are kept). Lines are handed
    to the scan in batches; a finding in a part whose findings are kept becomes a finding at
    that part's place in the text, clipped to it."""

    def __init__(
        self, text: str, scan: Callable[[str], Sequence[ScanFinding]], found: set[ScanFinding]
    ) -> None:
        self.text, self.scan, self.found = text, scan, found
        self._pieces: list[str] = []
        self._kept: list[tuple[int, int, int]] = []  # offset in the batch, text start, length
        self._size = 0

    def _add(self, piece: str) -> None:
        self._pieces.append(piece)
        self._size += len(piece)

    def _part(self, span: tuple[int, int], keep: bool) -> None:
        a, b = span
        if keep:
            self._kept.append((self._size, a, b - a))
        self._add(self.text[a:b].replace("\n", " "))

    def line(
        self, head: Sequence[tuple[int, int]], rows: Sequence[tuple[int, int]], *, keep_rows: bool
    ) -> None:
        for n, span in enumerate(head):
            if n:
                self._add(" ")
            self._part(span, True)
        for span in rows:
            self._add(" ")
            self._part(span, keep_rows)
        self._add("\n")
        if self._size >= _MASK_BATCH:
            self.flush()

    def flush(self) -> None:
        if not self._pieces:
            return
        batch = "".join(self._pieces)
        starts = [k[0] for k in self._kept]
        for f in self.scan(batch):
            k = max(0, bisect.bisect_right(starts, f.start) - 1)
            while k < len(self._kept) and self._kept[k][0] < f.end:
                at, a, length = self._kept[k]
                lo, hi = max(f.start, at), min(f.end, at + length)
                if lo < hi:
                    self.found.add(ScanFinding(a + lo - at, a + hi - at, f.rule_id))
                k += 1
        self._pieces, self._kept, self._size = [], [], 0


def _every_place(
    text: str,
    found: set[ScanFinding],
    tables: Sequence[tuple[TableGrid, _Layout]],
    *,
    wide_columns: int,
) -> set[ScanFinding]:
    """Findings that mask each table cell's character at every place the cell has in the text
    once it is masked at one (a merged cell's positions, a wide table's names on every row): a
    finding at each such place, one character a finding run, under the rule that masked it."""
    ordered = sorted(found, key=lambda f: (f.start, f.end))
    merged: list[list] = []  # [start, end, rule of the first finding of the run]
    for f in ordered:
        if merged and f.start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], f.end)
        else:
            merged.append([f.start, f.end, f.rule_id])
    starts = [m[0] for m in merged]
    masked = mask_findings(text, ordered)
    out: set[ScanFinding] = set()
    for grid, layout in tables:
        rules: dict[tuple[int, int], str] = {}
        targets: _Targets = {}
        for _, _, got in _align_rows(grid, layout, masked, wide_columns=wide_columns):
            # A verified row differs from its cells only where the findings wrote `*`, so each
            # star lies in a run of findings; the run's first rule names the new finding.
            for i, j, p in got[0] if got else ():
                targets.setdefault(i, set()).add(j)
                rules.setdefault((i, j), merged[bisect.bisect_right(starts, p) - 1][2])
        if not targets:
            continue
        spots: list[tuple[int, str]] = []
        for _, _, got in _align_rows(
            grid, layout, masked, wide_columns=wide_columns, targets=targets
        ):
            spots += [(p, rules[(i, j)]) for p, i, j in (got[1] if got else ()) if masked[p] != "*"]
        spots.sort()
        k = 0
        while k < len(spots):
            start, rule = spots[k]
            end = start + 1
            while k + 1 < len(spots) and spots[k + 1] == (end, rule):
                k += 1
                end += 1
            out.add(ScanFinding(start, end, rule))
            k += 1
    return out


def scan_with_table_context(
    text: str,
    blocks: Sequence[Block],
    scan: Callable[[str], Sequence[ScanFinding]],
    *,
    wide_columns: int = WIDE_COLUMNS,
) -> list[ScanFinding]:
    """The findings of a version's extracted text (ING-090, U18-D3): `scan(text)`, those of each
    table's header rows read with its body rows as context, and each table cell's characters at
    every place the cell has once they are masked at one. Task 27 masks the version text with
    these (`security.secrets.mask`) in place of `scan(text)` alone; `scan` is the corpus's scan
    (`security.secrets.scan` with its rules and the source's path), `wide_columns` the setting
    the parsers serialized with.

    **Header context.** The rules read a line: a token in a header cell whose keyword is in a
    body row only (or the reverse, a column named `api_key` over a token) is no finding on
    either line. So each body row is scanned on one line with the header rows before it: the
    header rows' texts, each followed by a space, then the row's text (a line break inside a
    CSV record read as a space). A finding there is a finding at the same characters of the
    text, clipped to the header rows and the row. These lines cost the header's length once a
    row; while their total is at most twice the table's text plus 64 Ki characters (`[CAL]`)
    each holds one row and its findings in the row are kept too. Past that, the remaining rows
    go in groups of at least the header's length (and at least 4 Ki characters, `[CAL]`), one
    group a line, and only the findings in the header rows are kept (rows of a group are no
    context for each other). The whole costs at most about five times the table's text, and
    every body row is context for the header. A row holding the allow marker (SEC-063) is left
    out: its line would give no finding; a header holding it gives none.

    **Every place.** A cell stands in the text once for each position it spans and, in the wide
    form, as its column's name on every row; the rules may mask it at one place only (the row
    whose line holds the keyword). Each of its characters masked at one place is masked at all
    of them, so no chunk shows what another chunk hides, and the stored grid (`chunk_table`)
    matches the text at every place.

    A table whose text does not hold one place per grid row, and a table with no header row or
    no body row (for the context), adds nothing. The masked text keeps every offset (SEC-070),
    which the chunk spans rely on."""
    found = set(scan(text))
    groups: dict[str, list[Block]] = {}
    for b in blocks:
        if b.kind == "table" and b.table_id is not None:
            if b.char_start is not None and b.char_end is not None:
                groups.setdefault(b.table_id, []).append(b)
    contexts = _Contexts(text, scan, found)
    placed: list[tuple[TableGrid, _Layout]] = []
    for table in groups.values():
        grid = next((b.table for b in table if b.table is not None), None)
        layout = None if grid is None else _layout(table, text, grid)
        if grid is None or layout is None:
            continue
        size = sum(b - a for a, b in layout.spans)
        if _placeable(grid, layout, size) is not None:
            placed.append((grid, layout))
        h = min(max(0, grid.header_rows), len(layout.spans))
        head = layout.spans[:h]
        if not head or any(ALLOW_MARKER in text[a:b] for a, b in head):
            continue
        budget = 2 * size + _CONTEXT_SLACK
        head_size = sum(b - a for a, b in head) + h - 1
        cap = max(head_size, _GROUP_ROWS)
        spent = 0
        group: list[tuple[int, int]] = []
        group_size = 0
        for a, b in layout.spans[h:]:
            if a >= b or ALLOW_MARKER in text[a:b]:
                continue
            cost = head_size + 1 + b - a
            if not group and spent + cost <= budget:
                contexts.line(head, [(a, b)], keep_rows=True)
                spent += cost
                continue
            group.append((a, b))
            group_size += b - a + 1
            if group_size >= cap:
                contexts.line(head, group, keep_rows=False)
                group, group_size = [], 0
        if group:
            contexts.line(head, group, keep_rows=False)
    contexts.flush()
    if placed and found:
        found |= _every_place(text, found, placed, wide_columns=wide_columns)
    return sorted(found, key=lambda f: (f.start, f.end, f.rule_id))


def chunk_table(
    blocks: Sequence[Block],
    text: str,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    *,
    mask: Callable[[str], str],
    index: PlacementIndex | None = None,
    summary_rows: int = SUMMARY_ROWS,
    section: int = 0,
) -> TableChunks:
    """The row-group chunks and the plan of one table of the version.

    `blocks` are the table's blocks in order: one block, or a CSV table's records (the grid is
    on the first block that has one). `text` is the version's masked extracted text (masked
    with `scan_with_table_context`'s findings), `index` its `PlacementIndex` (built from
    `blocks` alone when None), `section` the chunking section the table lies in. Each cell of
    the plan's grid is masked as `text` masks it where the cell sits (`_masked`, U18-S1): its
    characters are in clear only where they are in clear in `text`. `mask` is the version's
    secret mask (ING-090, SEC-071), which stars a secret one `*` a code point (SEC-070); it
    masks the caption (no table's text holds it) alone and as its summary line, a cell with no
    place in `text` whose row holds no `*` alone and as one line, and the finished summary as
    a whole. A mask that changes a text's length raises `ValueError`. A CSV chunk's
    `native.columns` holds the header names as the masked grid has them.

    Rows pack to `settings.target` (ING-142); the first chunk starts at the table's first row,
    so the header rows are in its text, and every later chunk has the header rows' text as its
    index header, never in `text`. Placement has `table_id` and `cell_range`, the rows the chunk
    covers: for an Excel table (a `native.cell_range` sheet address on its block) the sheet's own
    range of those rows, offset from the table's first cell; for every other table
    table-relative, row 1 its first row (U18-F4). A table of records also has its
    `native.row_range` set to them. A row above the
    maximum is split by the oversize rule and each piece is flagged `row_split` (ING-143); a
    piece that is still above the maximum also carries `oversize` (ING-202)."""
    if not blocks or any(b.kind != "table" for b in blocks):
        raise ValueError("chunk_table takes the table blocks of one table")
    first = blocks[0]
    grid = next((b.table for b in blocks if b.table is not None), None)
    if grid is None or first.table_id is None:
        raise ValueError("a table block carries its cell grid and its table id")
    for b in blocks:
        if b.char_start is None or b.char_end is None or not 0 <= b.char_start <= b.char_end:
            raise ValueError("chunk_table takes table blocks with a range inside the text")
        if b.char_end > len(text):
            raise ValueError("chunk_table takes table blocks with a range inside the text")
    plain = grid
    grid = _masked(plain, blocks, text, mask, wide_columns=settings.wide_columns)
    columns = _MaskedColumns(plain, grid)
    if index is None:
        index = PlacementIndex(Assembled(text, tuple(blocks)))
    origin = sheet_origin(first) or (1, 1)
    plan = TablePlan(
        first.table_id,
        grid,
        _checked(
            mask, summary_text(grid, summary_rows=summary_rows, wide_columns=settings.wide_columns)
        ),
    )
    rows = _rows(blocks, text, grid)
    header = [r for r in rows if r.index < grid.header_rows]
    index_header = "\n".join(text[r.start : r.end] for r in header) or None
    packs = pack(
        text,
        [Unit(r.start, r.end) for r in rows],
        tokens,
        replace(settings, minimum=0),
    )
    drafts: list[ChunkDraft] = []
    for n, p in enumerate(packs):
        covered = rows[p.first : p.last + 1]
        placement = placement_for(index, p.start, p.end)
        native = dict(placement.native)
        if "row_range" in native:
            native["row_range"] = [covered[0].index + 1, covered[-1].index + 1]
        if "columns" in native:
            native["columns"] = columns(native["columns"])
        placement = replace(
            placement,
            table_id=first.table_id,
            cell_range=cell_range(
                covered[0].index + 1, covered[-1].index + 1, grid.columns, origin=origin
            ),
            native=native,
        )
        flags = ((FLAG_ROW_SPLIT,) if p.split else ()) + p.flags
        drafts.append(
            ChunkDraft(
                text=text[p.start : p.end],
                char_start=p.start,
                char_end=p.end,
                heading_path=first.heading_path or (),
                block_type="table",
                index_header=None if n == 0 else index_header,
                token_count=p.token_count,
                placement=placement,
                flags=flags,
                section=section,
            )
        )
    return TableChunks(tuple(drafts), plan)


def support_indexes(plan: TablePlan, drafts: Sequence[ChunkDraft]) -> tuple[int, ...]:
    """The indexes of the drafts that are `plan`'s row-group chunks, in order: the chunks its
    summary has a `support` link to (DAT-148). A draft is one when its placement names the plan's
    `table_id`; no other chunk has one."""
    return tuple(i for i, d in enumerate(drafts) if d.placement.table_id == plan.table_id)
