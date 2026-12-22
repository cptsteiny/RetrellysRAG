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
  Each cell's places are found in the unmasked version text and the cell takes its mask from
  the masked text there, so the stored grid never shows what the text hides; the summary is
  built from the masked grid and masked again as a whole (U18-F5, U18-S1; `_masked`).
  `support_indexes` names the drafts a table's summary links to (DAT-148).
* **The version text's scan** (`scan_with_table_context`, U18-D3, U18-T2, U18-T6): one
  `SecretPlaces` a secret, with every place it is masked: the text's findings, those of each
  table's header rows read with its body rows on one line, those of each body row read after a
  whole-word header keyword, and each cell's characters at every place it has once they are
  masked at one. Task 27 stores the secrets and masks the version text with their places.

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
import heapq
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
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

__all__ = [
    "SUMMARY_ROWS",
    "TABLES_KEY",
    "WIDE_COLUMNS",
    "SecretPlaces",
    "TableChunks",
    "cell_range",
    "chunk_table",
    "column_names",
    "masking_findings",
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
# A line's container markers before a quoted table row: any white space and `>`, repeated for a
# quote inside a quote. CommonMark allows up to three spaces before `>` past the content column of
# the list item that holds the quote, so a line may start with more (U18-AA1); in a table block a
# line whose first other character is `>` can only carry such markers, since a row starting with
# `>` would end the table as a block quote. The space after a marker is trimmed with the row.
_QUOTE = re.compile(r"(?:[ \t]*>)+")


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
    the block; a Markdown table's lines without its delimiter row and its block-quote markers
    (`_markdown_lines`)."""
    if len(blocks) > 1 or "row_range" in blocks[0].native:
        return [(b.char_start or 0, b.char_end or 0) for b in blocks]
    spans = _lines(text, blocks[0].char_start or 0, blocks[0].char_end or 0)
    found = _markdown_lines(text, spans, grid)
    return spans if found is None else found


def _delimiter_at(text: str, spans: list[tuple[int, int]], grid: TableGrid) -> bool:
    h = grid.header_rows
    return (
        len(spans) == grid.rows + 1
        and 0 < h < len(spans)
        and _DELIMITER.fullmatch(text[spans[h][0] : spans[h][1]]) is not None
    )


def _markdown_lines(
    text: str, spans: list[tuple[int, int]], grid: TableGrid
) -> list[tuple[int, int]] | None:
    """The rows of a Markdown table, one line each, its delimiter row left out; None when the
    lines are not one. A table in a block quote has each line after its quote markers (`>` and
    the white space before it, nested quotes, list-item indents), which the parser strips
    before it reads the table, so its rows are read past them (U18-Z2, U18-AA1)."""
    rows = []
    for a, b in spans:
        quote = _QUOTE.match(text, a, b)
        rows.append((a if quote is None else quote.end(), b))
    if not _delimiter_at(text, rows, grid):
        return None
    del rows[grid.header_rows]
    return rows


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
    found = _markdown_lines(text, spans, grid)
    return None if found is None else _Layout("markdown", found)


def _rows(blocks: Sequence[Block], text: str, grid: TableGrid) -> list[_Row]:
    rows: list[_Row] = []
    for i, (a, b) in enumerate(_spans(blocks, text, grid)):
        a, b = _trim(text, a, b)
        if a < b:
            rows.append(_Row(i, a, b))
    return rows


# --- the secret mask: cells follow the masked text (U18-F5, U18-R1, U18-S1, U18-D3, U18-T) ------

_BREAK_OR_PIPE = re.compile(_LINE_BREAKS.pattern + "|\\|")
_MASK_BATCH: Final = 1 << 20  # characters handed to the mask or the scan at once
_CONTEXT_SLACK: Final = 1 << 16  # [CAL] single-row header contexts cost at most 2 x tables + this
_GROUP_ROWS: Final = 4096  # [CAL] the least row text a grouped header context carries
# The delimiters the CSV parser chooses from (`parsers.csv.DELIMITERS`).
_CSV_DELIMITERS: Final = (",", "\t", ";", "|")
# What markdown-it's `mdTrim` strips from a table line and a cell (the parser's library).
_MD_TRIM: Final = frozenset(
    "\t\n\v\f\r \xa0   　  " + "".join(chr(c) for c in range(0x2000, 0x200B))
)
# The secret rules' keywords (`security/secret_rules.toml`, `keywords`: SEC-060's `secret.assigned`
# names), which the rules do not export; `test_header_keywords_are_the_rule_file_keywords__SEC_060`
# holds the copy to the file.
_KEYWORDS: Final = (
    "password",
    "passwd",
    "pwd",
    "secret",
    "api_key",
    "apikey",
    "token",
    "auth",
    "credential",
)
_CAMEL_BREAK = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NOT_WORD = re.compile(r"[^0-9a-z]+")
# What `security.secrets.mask` changes inside a finding: every character but `*` and `\n`.
_CHANGED = re.compile(r"[^*\n]+")
# A run of a cell's characters at one of its places: (text offset, cell index, index in the
# cell's text, length); the text offset and the index in the cell advance together.
_Seg = tuple[int, int, int, int]


@dataclass
class _Fit:
    """Where a row's cells stand in the unmasked text, once a matcher has read the row: every
    place of every cell as runs (`segments`, a wide row's column names included), and each
    cell's value on the row, from its first character to its last (`values`)."""

    segments: list[_Seg] = field(default_factory=list)
    values: dict[int, tuple[int, int]] = field(default_factory=dict)

    def char(self, p: int, i: int, j: int) -> None:
        """Cell `i`'s character `j` at text offset `p`, joined to the run it continues."""
        if self.segments:
            q, c, k, n = self.segments[-1]
            if c == i and q + n == p and k + n == j:
                self.segments[-1] = (q, c, k, n + 1)
                return
        self.segments.append((p, i, j, 1))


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
    """Walks the unmasked text `clear` from `at` to `end` against what a row's text must be: a
    literal (separator, number name) and a cell's text must stand there exactly; each cell's
    place is recorded in `fit` as runs (U18-W2: a run, not a tuple a character)."""

    def __init__(self, clear: str, at: int, end: int) -> None:
        self.clear, self.at, self.end = clear, at, end
        self.fit = _Fit()

    def literal(self, want: str) -> bool:
        if not self.clear.startswith(want, self.at, self.end):
            return False
        self.at += len(want)
        return True

    def cell(self, i: int, want: str, runs: list[tuple[int, int, int]], *, value: bool) -> bool:
        """Cell `i` written `want` (its line form, whose `runs` map it to the cell's text); a
        `value` place is the cell's own position, not its column's name."""
        at = self.at
        if not self.clear.startswith(want, at, self.end):
            return False
        for k, j, n in runs:
            self.fit.segments.append((at + k, i, j, n))
        if value and want:
            self.fit.values[i] = (at, at + len(want))
        self.at = at + len(want)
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
    """Each cell's text as a serialized row writes it (`_cell_line`), with the runs that map
    the line form back to the cell's text: (offset in the line, index in the cell, length)."""

    def __init__(self, grid: TableGrid) -> None:
        self.cells = grid.cells
        self._found: dict[int, tuple[str, list[tuple[int, int, int]]]] = {}

    def __call__(self, i: int) -> tuple[str, list[tuple[int, int, int]]]:
        found = self._found.get(i)
        if found is None:
            line, origin = _line_form(self.cells[i].text, pipes=True)
            runs: list[tuple[int, int, int]] = []
            if origin is None:
                runs = [(0, 0, len(line))] if line else []
            else:
                for k, j in enumerate(origin):
                    if runs and runs[-1][1] + runs[-1][2] == j:
                        runs[-1] = (runs[-1][0], runs[-1][1], runs[-1][2] + 1)
                    else:
                        runs.append((k, j, 1))
            found = self._found[i] = (line, runs)
        return found


def _serial_row(
    grid: TableGrid,
    clear: str,
    span: tuple[int, int],
    cells: list[int],
    names: list[int | str] | None,
    forms: _Forms,
) -> _Fit | None:
    """The row as `serialize_rows` writes it (the pipe form, or `name: value` with `names`),
    aligned with its line of the text; None when the line is not that row. The caller passes
    only a line at least as long as the row's separators (`_align_rows`), so the positions
    built never exceed the text."""
    a, b = span
    columns = max(0, grid.columns)
    positions = [-1] * columns
    for i in cells:  # a later cell over the same position wins, as in `_matrix`
        cell = grid.cells[i]
        for c in range(max(0, cell.column), min(columns, cell.column + cell.col_span)):
            positions[c] = i
    m = _Aligner(clear, a, b)
    if names is None and not m.literal("| "):
        return None
    for c, i in enumerate(positions):
        if c and not m.literal("; " if names is not None else " | "):
            return None
        if names is not None:
            name = names[c]
            ok = (
                m.literal(name)
                if isinstance(name, str)
                else m.cell(name, *forms(name), value=False)
            )
            if not ok or not m.literal(": "):
                return None
        if i >= 0 and not m.cell(i, *forms(i), value=True):
            return None
    if names is None and not m.literal(" |"):
        return None
    return m.fit if m.at == b else None


def _markdown_row(
    grid: TableGrid, clear: str, span: tuple[int, int], cells: list[int]
) -> _Fit | None:
    """The row's line split as markdown-it splits a table row (trimmed; `|` between cells, `\\|`
    a pipe inside one; an empty first and last piece dropped; each piece trimmed), each cell
    aligned with its piece; None when a cell's text is not its piece."""
    a, b = span
    while a < b and clear[a] in _MD_TRIM:
        a += 1
    while b > a and clear[b - 1] in _MD_TRIM:
        b -= 1
    pieces: list[list[int]] = [[]]
    escaped = False
    for t in range(a, b):
        ch = clear[t]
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
    fit = _Fit()
    for i in cells:
        cell = grid.cells[i]
        piece = pieces[cell.column] if 0 <= cell.column < len(pieces) else []
        lo, hi = 0, len(piece)
        while lo < hi and clear[piece[lo]] in _MD_TRIM:
            lo += 1
        while hi > lo and clear[piece[hi - 1]] in _MD_TRIM:
            hi -= 1
        if hi - lo != len(cell.text):
            return None
        for k, t in enumerate(piece[lo:hi]):
            if clear[t] != cell.text[k]:
                return None
            fit.char(t, i, k)
        if hi > lo:
            fit.values[i] = (piece[lo], piece[hi - 1] + 1)
    return fit


def _csv_field(
    clear: str, t: int, b: int, i: int, value: str, quoted: bool, fit: _Fit
) -> int | None:
    """Field `value` (cell `i`, -1 for a gap) at `t` of the unmasked text, written plain or
    quoted (`"` around it, `""` for a quote), its place added to `fit`: where it ends, or None
    when it is not there."""
    u = t
    if quoted:
        if t >= b or clear[t] != '"':
            return None
        u += 1
    first = u
    if not (quoted and '"' in value):  # the value stands as it is: one run
        if not clear.startswith(value, u, b):
            return None
        if value and i >= 0:
            fit.segments.append((u, i, 0, len(value)))
        u += len(value)
    else:
        for k, w in enumerate(value):
            for _ in range(2 if w == '"' else 1):
                if u >= b or clear[u] != w:
                    return None
                if i >= 0:
                    fit.char(u, i, k)
                u += 1
    if i >= 0 and u > first:
        fit.values[i] = (first, u)
    if quoted:
        if u >= b or clear[u] != '"':
            return None
        u += 1
    return u


def _record_row(
    grid: TableGrid, clear: str, span: tuple[int, int], cells: list[int]
) -> _Fit | None:
    """The record's fields (its cells by column, a gap an empty field) read in the unmasked text
    under each delimiter the CSV parser chooses from, the first that reads the whole record
    winning. A field is quoted when its text starts with `"` (the CSV dialect's rule), plain
    otherwise, so a delimiter has one reading and each field is read once: the cost is linear in
    the record (U18-T1, where a masked record read alone had readings that doubled every two
    columns). Every delimiter that reads the record puts each field at the same offsets, so the
    places do not depend on which wins. None when no delimiter reads it."""
    a, b = span
    by_column: dict[int, int] = {}
    for i in cells:
        by_column[grid.cells[i].column] = i
    last = max(by_column, default=-1)
    for d in _CSV_DELIMITERS:
        t = a
        fit = _Fit()
        for c in range(last + 1):
            if c:
                if t >= b or clear[t] != d:
                    break
                t += 1
            i = by_column.get(c, -1)
            value = grid.cells[i].text if i >= 0 else ""
            quoted = t < b and clear[t] == '"'
            found = _csv_field(clear, t, b, i, value, quoted, fit)
            if found is None:
                break
            t = found
        else:
            if t == b:
                return fit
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
    clear: str,
    *,
    wide_columns: int,
    want: Callable[[int, list[int], tuple[int, int]], bool] | None = None,
) -> Iterator[tuple[list[int], tuple[int, int], _Fit | None]]:
    """For each grid row (each one `want` accepts, given its index, cells and span): the cells
    covering it, its span, and where they stand in the unmasked text by the matcher of the
    layout's form (None: the text there is not the row)."""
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
        if want is not None and not want(r, found, span):
            continue
        if layout.form == "serial":
            if span[1] - span[0] < shortest:
                got = None
            else:
                if wide and names is None:
                    names = _name_sources(grid)
                got = _serial_row(grid, clear, span, found, names, forms)
        elif layout.form == "markdown":
            got = _markdown_row(grid, clear, span, found)
        else:
            got = _record_row(grid, clear, span, found)
        yield found, span, got


def _masked(
    grid: TableGrid,
    blocks: Sequence[Block],
    clear: str,
    masked: str,
    mask: Callable[[str], str],
    *,
    wide_columns: int,
) -> TableGrid:
    """`grid` with each cell masked as the masked version text masks it where the cell sits
    (U18-S1; owner's decision): a cell's characters are in clear only where they are in clear
    in the text. A cell has a place in every row line it covers (a merged cell in each position
    it spans) and, in the wide form, as the name of its column in every row; its places are
    found in the unmasked text `clear`, and a character the masked text hid (differs from
    `clear`) at any of its places is starred. A row whose text is not the row (`_layout`, the
    row matchers) gives its cells no place: when the masked text hid something in that row
    each of its cells is starred whole, otherwise each is masked alone and as one line by
    `mask` (a `*` the document holds is no mask, U18-T3). The caption, which no table's text
    holds, is masked alone and as its summary line."""
    cells = grid.cells
    caption = len(cells)
    starrer = _Starrer([c.text for c in cells] + [grid.caption or ""], mask)
    stars = starrer.starred
    whole: set[int] = set()
    alone: set[int] = set()

    def no_place(found: Sequence[int], spans: Sequence[tuple[int, int]]) -> None:
        if any(masked[a:b] != clear[a:b] for a, b in spans):
            whole.update(found)
        else:
            alone.update(found)

    size = sum((b.char_end or 0) - (b.char_start or 0) for b in blocks)
    layout = _placeable(grid, _layout(blocks, clear, grid), size)
    if layout is None:
        no_place(range(len(cells)), [(b.char_start or 0, b.char_end or 0) for b in blocks])
    else:
        for found, span, fit in _align_rows(grid, layout, clear, wide_columns=wide_columns):
            if fit is None:
                no_place(found, [span])
                continue
            for p, i, j, n in fit.segments:
                if masked[p : p + n] != clear[p : p + n]:
                    starred = stars.setdefault(i, set())
                    for k in range(n):
                        if masked[p + k] != clear[p + k]:
                            starred.add(j + k)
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


# --- the version text's scan: header rows read with their body rows (U18-D3, U18-T2) ------------


@dataclass(frozen=True)
class SecretPlaces:
    """One secret of a version's extracted text, as `scan_with_table_context` gives it: one
    finding row of ING-094 (`finding`: its rule and the earliest place a reading of the rules
    found it) and `places`, every span of the text masked for it (`finding`'s own span among
    them), in order. A cell that stands in the text at several places (a merged cell's rows, a
    wide table's column name on every row) is one secret of each rule that masked it, with a
    place at each; a place the rules left in clear may come before `finding`."""

    finding: ScanFinding
    places: tuple[tuple[int, int], ...]


def masking_findings(secrets: Sequence[SecretPlaces]) -> list[ScanFinding]:
    """The findings to mask the version text with (`security.secrets.mask`): every place of
    every secret, under the secret's rule."""
    return [ScanFinding(a, b, s.finding.rule_id) for s in secrets for a, b in s.places]


def _header_keyword(name: str) -> str | None:
    """The keyword of the secret rules (SEC-060) that a header cell's text holds as a whole word
    or as its whole name, else None (U18-T2; owner's decision). Words break at each character
    that is not an ASCII letter or digit and where a lower-case letter or a digit meets an
    upper-case letter, and are compared without case, so `api_key`, `API Key`, `apiKey`,
    `APIKEY`, `access_token`, `oauth2Token` and `Client Secret` hold one and `Author`, `tokens`
    and `Secretary` do not."""
    words = "_" + _NOT_WORD.sub("_", _CAMEL_BREAK.sub("_", name).lower()) + "_"
    return next((k for k in _KEYWORDS if f"_{k}_" in words), None)


@dataclass(frozen=True)
class _Keyed:
    """The columns whose header holds a keyword (U18-W4, owner): disjoint column ranges in order
    (`starts`, `ends`) and the keyword of each."""

    starts: list[int]
    ends: list[int]
    words: list[str]

    def word(self, column: int, span: int) -> str | None:
        """The keyword of a keyed column among `column` to `column + span - 1`, else None."""
        k = bisect.bisect_right(self.starts, column) - 1
        if k >= 0 and self.ends[k] > column:
            return self.words[k]
        k += 1
        if k < len(self.starts) and self.starts[k] < column + span:
            return self.words[k]
        return None


def _keyed_columns(grid: TableGrid, header: int) -> _Keyed | None:
    """The columns keyed by a header cell (one starting in the first `header` rows) that holds a
    keyword as a whole word or name: each such cell's columns, clipped to the grid, merged in
    column order (a column two of them cover takes the keyword of the one that starts first);
    None when there are none. The allow marker's own text (`retrellys:allow-secret`, which holds
    the word `secret`) is no keyword: the user's opt-out never keys a column (U18-Z3)."""
    columns = max(0, grid.columns)
    found: list[tuple[int, int, int, str]] = []  # (first column, cell, end column, keyword)
    for n, cell in enumerate(grid.cells):
        if cell.row < header:
            word = _header_keyword(cell.text.replace(ALLOW_MARKER, " "))  # U18-Z3
            lo, hi = max(0, cell.column), min(columns, cell.column + cell.col_span)
            if word is not None and lo < hi:
                found.append((lo, n, hi, word))
    if not found:
        return None
    keyed = _Keyed([], [], [])
    for lo, _, hi, word in sorted(found):
        end = keyed.ends[-1] if keyed.ends else 0
        if hi > end:
            keyed.starts.append(max(lo, end))
            keyed.ends.append(hi)
            keyed.words.append(word)
    return keyed


class _Contexts:
    """Context lines for the scan: a prefix, header rows, then body rows, one space between them
    (a line break inside a record read as a space, so lengths are kept). Lines are handed to the
    scan in batches; a finding in a part whose findings are kept becomes a finding at that
    part's place in the text, clipped to it (a finding that runs on into the next part, such as
    a private-key block whose `END` line is in a row, masks nothing beyond its part)."""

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
        self,
        head: Sequence[tuple[int, int]],
        rows: Sequence[tuple[int, int]],
        *,
        keep_rows: bool,
        prefix: str = "",
    ) -> None:
        """One line: `prefix`, the header rows (their findings kept), then `rows` (kept only
        with `keep_rows`)."""
        self._add(prefix)
        for n, span in enumerate(head):
            if n:
                self._add(" ")
            self._part(span, True)
        for n, span in enumerate(rows):
            if head or n:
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


def _keyword_lines(
    contexts: _Contexts,
    text: str,
    grid: TableGrid,
    rows: list[tuple[int, int]],
    keyed: _Keyed,
    layout: _Layout | None,
    *,
    wide_columns: int,
) -> None:
    """The header keyword's lines (U18-T2, U18-W4; owner): each cell of a keyed column is read on
    one line after its column's keyword and a space, and its findings are kept, so only that
    column's cells are masked through the keyword. Header rows are read too, so a lower header
    row's token under the keyword is masked even when the keyword's own row holds the allow
    marker (U18-Z5; read with the header otherwise). A row whose cells have no place (the table
    has no layout, or its row's text is not the row) is read whole after the table's first
    keyword, all its findings kept (the safe side, U18-W7). A row holding the allow marker
    (SEC-063) keeps its secrets in clear, as the user asked: its cells are not read, and read
    whole the marker on the line drops its findings."""
    first = keyed.words[0]

    def whole(span: tuple[int, int]) -> None:  # a marker on the row silences the line itself
        if span[0] < span[1]:
            contexts.line((), [span], keep_rows=True, prefix=first + " ")

    if layout is None:
        for span in rows:
            whole(span)
        return
    for cells, (a, b), fit in _align_rows(grid, layout, text, wide_columns=wide_columns):
        if a >= b or ALLOW_MARKER in text[a:b]:
            continue
        if fit is None:
            whole((a, b))
            continue
        for i in cells:
            cell = grid.cells[i]
            word = keyed.word(cell.column, cell.col_span)
            place = fit.values.get(i)
            if word is not None and place is not None:
                contexts.line((), [place], keep_rows=True, prefix=word + " ")


class _Union:
    """Disjoint sets of finding indexes: the findings of one secret."""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def root(self, x: int) -> int:
        parent = self.parent
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(self, x: int, y: int) -> None:
        x, y = self.root(x), self.root(y)
        if x != y:
            self.parent[max(x, y)] = min(x, y)


def _hidden_runs(text: str, findings: Sequence[ScanFinding]) -> list[tuple[int, int]]:
    """The runs of the text that `security.secrets.mask(text, findings)` changes, in order:
    the findings' spans, merged, less each `*` and `\n` in them (the mask writes `*` for every
    other character, SEC-070). `findings` are in order of their starts."""
    runs: list[tuple[int, int]] = []
    lo = hi = -1
    for f in findings:
        if f.start > hi:
            if lo < hi:
                runs.extend(m.span() for m in _CHANGED.finditer(text, lo, hi))
            lo, hi = f.start, f.end
        else:
            hi = max(hi, f.end)
    if lo < hi:
        runs.extend(m.span() for m in _CHANGED.finditer(text, lo, hi))
    return runs


def _split(
    runs: list[tuple[int, int]], starts: list[int], p: int, n: int
) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """The text from `p` to `p + n` split into the parts inside `runs` (hidden) and the parts
    outside them (clear)."""
    hidden: list[tuple[int, int]] = []
    clear: list[tuple[int, int]] = []
    q, at = p + n, p
    k = max(0, bisect.bisect_right(starts, p) - 1)
    while k < len(runs) and runs[k][0] < q:
        lo, hi = max(runs[k][0], p), min(runs[k][1], q)
        if lo < hi:
            if at < lo:
                clear.append((at, lo))
            hidden.append((lo, hi))
            at = hi
        k += 1
    if at < q:
        clear.append((at, q))
    return hidden, clear


def _secrets(
    text: str,
    found: set[ScanFinding],
    tables: Sequence[tuple[TableGrid, _Layout]],
    *,
    wide_columns: int,
) -> list[SecretPlaces]:
    """The findings grouped into secrets, each with every place it is masked (U18-T6).

    Findings of one rule that overlap are one secret. A table cell's character the findings mask
    at one of its places (a merged cell's positions, a wide table's names on every row) is the
    same character at each: the findings of one rule that mask it at any place are one secret
    (U18-W6: a rule's findings are never joined through another rule's), and each of its places
    the findings leave in clear is a place of that secret.

    Cost (U18-W1, U18-W2): the places are runs of a cell's characters, never one entry a
    character; the rows of a table are read only where the text hides something (and again,
    for the clear places, only where a hidden cell stands); and the findings are swept once
    over the hidden runs of every table in text order, each entering the sweep once. Time and
    memory are linear in the text plus the findings, the pairs of a hidden run and a finding
    over it, and the places they add."""
    findings = sorted(found, key=lambda f: (f.start, f.end, f.rule_id))
    n = len(findings)
    sets = _Union(n)
    runs_of: dict[str, tuple[int, int]] = {}  # rule: (first finding of the open run, its end)
    for k, f in enumerate(findings):
        open_run = runs_of.get(f.rule_id)
        if open_run is not None and f.start < open_run[1]:
            sets.join(open_run[0], k)
            runs_of[f.rule_id] = (open_run[0], max(open_run[1], f.end))
        else:
            runs_of[f.rule_id] = (k, f.end)
    runs = _hidden_runs(text, findings)
    starts = [a for a, _ in runs]

    def touched(span: tuple[int, int]) -> bool:
        k = bisect.bisect_right(starts, span[1] - 1) - 1
        return k >= 0 and runs[k][1] > span[0]

    # Every hidden run of every place of a cell: (text start, end, table, cell, index in cell).
    hidden: list[tuple[int, int, int, int, int]] = []
    targets: dict[int, set[int]] = {}  # the cells hidden somewhere, by table
    for t, (grid, layout) in enumerate(tables):
        rows = _align_rows(
            grid, layout, text, wide_columns=wide_columns, want=lambda _r, _c, s: touched(s)
        )
        for _, _, fit in rows:
            for p, i, j, length in fit.segments if fit else ():
                for x, y in _split(runs, starts, p, length)[0]:
                    hidden.append((x, y, t, i, j + x - p))
                    targets.setdefault(t, set()).add(i)
    # One sweep of the findings over the hidden runs, in text order (the tables are disjoint).
    hidden.sort()
    cover: dict[tuple[int, int, str], list[tuple[int, int, int]]] = {}
    active: list[tuple[int, int]] = []  # (end, finding) of the findings begun
    k = 0
    for x, y, t, i, j in hidden:
        while k < n and findings[k].start < y:
            heapq.heappush(active, (findings[k].end, k))
            k += 1
        while active and active[0][0] <= x:
            heapq.heappop(active)
        for end, f in active:
            lo, hi = max(findings[f].start, x), min(end, y)
            cover.setdefault((t, i, findings[f].rule_id), []).append((j + lo - x, j + hi - x, f))
    # A rule's findings over one cell's characters: those that share a character are joined.
    groups: dict[tuple[int, int], list[tuple[str, list[int], list[tuple[int, int]]]]] = {}
    for (t, i, rule), spans in cover.items():
        spans.sort()
        lows: list[int] = []
        parts: list[tuple[int, int]] = []  # (end, finding) of each group, by its start
        for lo, hi, f in spans:
            if parts and lo < parts[-1][0]:
                sets.join(parts[-1][1], f)
                parts[-1] = (max(parts[-1][0], hi), parts[-1][1])
            else:
                lows.append(lo)
                parts.append((hi, f))
        groups.setdefault((t, i), []).append((rule, lows, parts))
    # Each place a hidden cell's characters are left in clear: a place of each group over them.
    extra: list[tuple[int, str, int, int]] = []  # (finding, rule, start, end)
    for t, (grid, layout) in enumerate(tables):
        cells = targets.get(t)
        if not cells:
            continue
        named = grid.columns > wide_columns and not cells.isdisjoint(
            i for i in _name_sources(grid) if isinstance(i, int)
        )  # a header cell hidden as a column's name stands on every row
        rows = _align_rows(
            grid,
            layout,
            text,
            wide_columns=wide_columns,
            want=None if named else lambda _r, c, _s, cells=cells: any(i in cells for i in c),
        )
        for _, _, fit in rows:
            for p, i, j, length in fit.segments if fit else ():
                if i not in cells:
                    continue
                for x, y in _split(runs, starts, p, length)[1]:
                    c0, c1 = j + x - p, j + y - p
                    for rule, lows, parts in groups[(t, i)]:
                        g = max(0, bisect.bisect_right(lows, c0) - 1)
                        while g < len(lows) and lows[g] < c1:
                            lo, hi = max(lows[g], c0), min(parts[g][0], c1)
                            if lo < hi:
                                extra.append((parts[g][1], rule, x + lo - c0, x + hi - c0))
                            g += 1
    added: dict[tuple[int, str], list[tuple[int, int]]] = {}
    for f, rule, a, b in extra:
        added.setdefault((sets.root(f), rule), []).append((a, b))
    members: dict[tuple[int, str], list[int]] = {}
    for k, f in enumerate(findings):
        members.setdefault((sets.root(k), f.rule_id), []).append(k)
    out: list[SecretPlaces] = []
    for key, of_secret in members.items():
        places = {(findings[k].start, findings[k].end) for k in of_secret}
        merged: list[tuple[int, int]] = []
        for a, b in sorted(added.get(key, ())):  # a run of such characters is one place
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        places.update(merged)
        out.append(SecretPlaces(findings[of_secret[0]], tuple(sorted(places))))
    return sorted(out, key=lambda s: (s.finding.start, s.finding.end, s.finding.rule_id))


def scan_with_table_context(
    text: str,
    blocks: Sequence[Block],
    scan: Callable[[str], Sequence[ScanFinding]],
    *,
    wide_columns: int = WIDE_COLUMNS,
) -> list[SecretPlaces]:
    """The secrets of a version's extracted text (ING-090, ING-094, U18-D3, U18-T6): one
    `SecretPlaces` a secret, its `finding` the row Task 27 stores (ING-094: counts follow the
    secrets, not a table's length) and its `places` every span of the text masked for it. Task
    27 masks the version text with `security.secrets.mask(text, masking_findings(secrets))` in
    place of `scan(text)` alone; `scan` is the corpus's scan (`security.secrets.scan` with its
    rules and the source's path), `wide_columns` the setting the parsers serialized with. The
    findings come from five readings:

    **The text.** `scan(text)`.

    **A record on one line (U18-W5).** The rules read a line, and a quoted CSV field may hold a
    line break, so one record can span lines. Each such record is read once more on one line
    (its line breaks spaces) and its findings are kept: the rules' own reading of the record,
    as they read a record on one line in the text.

    **Header context.** A token in a header cell whose keyword is in a body row only is no
    finding on either line. Each table's header rows are scanned on one line with its body rows
    (the header rows' texts, each followed by a space, then the rows' texts; a line break
    inside a CSV record read as a space), and only findings in the header rows are kept. While
    these lines cost at most one allowance for the whole text, twice the tables' text plus 64
    Ki characters (`[CAL]`, U18-T4), each holds one row; past it, the remaining rows go in
    groups of at least the header's length (and at least 4 Ki characters, `[CAL]`), one group
    a line. Every body row is context for the header. A row holding the allow marker (SEC-063)
    is left out, a body row and a header row alike (on a context line it would drop every
    finding); the marked line gives no finding, but a keyword on it still keys its columns
    (U18-Z5).

    **Header keyword (owner, U18-T2, U18-W4).** A header cell that holds a keyword of the
    secret rules as a whole word or as its whole name (`_header_keyword`: `api_key`, `API Key`,
    `token`, `password`, never `auth` in `Author`, never the allow marker's own text) keys its
    own columns: each cell in them, header rows included, is scanned on one line after that
    keyword and a space, and its findings are kept, so a column named `api_key` over a token
    masks the token in every row, and a commit hash in another column stays as the text's own
    scan leaves it. A row whose cells have no place is read whole after the keyword; a row
    holding the allow marker is not read (`_keyword_lines`). A Markdown table in a block quote
    is read past its quote markers, so its cells have places (U18-Z2).

    **Every place.** A cell stands in the text once for each position it spans and, in the wide
    form, as its column's name on every row; the rules may mask it at one place only. Each of
    its characters masked at one place is masked at all of them (a place of the same secret),
    so no chunk shows what another chunk hides, and the stored grid (`chunk_table`) matches
    the text at every place (`_secrets`).

    Cost (U18-W9, ING-103). The lines handed to the scan beyond the text cost at most: the
    multi-line records, once each (at most the tables' text); the header contexts, at most
    five times the tables' text plus 128 Ki characters; and the keyword lines, each cell's text
    in a keyed column plus `len(keyword) + 2` characters (12 for `credential`, the longest), or
    a row's text plus as much for a row with no place. A table of one-character cells under
    `credential` is the costliest: about 13 characters a row beside the row's own 2. A table
    whose text does not hold one place per grid row adds no header context and no place, and
    a table with no header row adds no context. The masked text keeps every offset (SEC-070),
    which the chunk spans rely on."""
    found = set(scan(text))
    groups: dict[str, list[Block]] = {}
    for b in blocks:
        if b.kind == "table" and b.table_id is not None:
            if b.char_start is not None and b.char_end is not None:
                groups.setdefault(b.table_id, []).append(b)
    contexts = _Contexts(text, scan, found)
    laid: list[tuple[list[Block], TableGrid, _Layout | None, list[tuple[int, int]], int]] = []
    for table in groups.values():
        grid = next((b.table for b in table if b.table is not None), None)
        if grid is None:
            continue
        if len(table) > 1 or "row_range" in table[0].native:  # records: one block a row
            for b in table:
                a, z = b.char_start or 0, b.char_end or 0
                if text.find("\n", a, z) >= 0:
                    contexts.line((), [(a, z)], keep_rows=True)
        layout = _layout(table, text, grid)
        spans = layout.spans if layout is not None else _spans(table, text, grid)
        laid.append((table, grid, layout, spans, sum(b - a for a, b in spans)))
    placed: list[tuple[TableGrid, _Layout]] = []
    budget = 2 * sum(size for _, _, layout, _, size in laid if layout is not None)
    budget += _CONTEXT_SLACK  # one allowance for the whole text
    spent = 0
    for _, grid, layout, spans, size in laid:
        h = min(max(0, grid.header_rows), len(spans))
        placeable = _placeable(grid, layout, size)
        if placeable is not None:
            placed.append((grid, placeable))
        head = spans[:h]
        if not head:
            continue
        keyed = _keyed_columns(grid, h)
        if keyed is not None:  # the allow marker on the header line allows that line only
            _keyword_lines(contexts, text, grid, spans, keyed, placeable, wide_columns=wide_columns)
        # A marked header row gives no finding (SEC-063) and is left out; the others are still
        # read with each body row (U18-Z5).
        head = [(a, b) for a, b in head if ALLOW_MARKER not in text[a:b]]
        if layout is None or not head:
            continue
        body = [(a, b) for a, b in spans[h:] if a < b and ALLOW_MARKER not in text[a:b]]
        head_size = sum(b - a for a, b in head) + len(head) - 1
        cap = max(head_size, _GROUP_ROWS)
        group: list[tuple[int, int]] = []
        group_size = 0
        for a, b in body:
            cost = head_size + 1 + b - a
            if not group and spent + cost <= budget:
                contexts.line(head, [(a, b)], keep_rows=False)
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
    return _secrets(text, found, placed, wide_columns=wide_columns)


def chunk_table(
    blocks: Sequence[Block],
    text: str,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    *,
    mask: Callable[[str], str],
    unmasked: str,
    index: PlacementIndex | None = None,
    summary_rows: int = SUMMARY_ROWS,
    section: int = 0,
) -> TableChunks:
    """The row-group chunks and the plan of one table of the version.

    `blocks` are the table's blocks in order: one block, or a CSV table's records (the grid is
    on the first block that has one). `text` is the version's masked extracted text (masked
    with `masking_findings(scan_with_table_context(...))`), `unmasked` the same text before
    masking, `index` its `PlacementIndex` (built from `blocks` alone when None), `section` the
    chunking section the table lies in. Each cell of the plan's grid is masked as `text` masks
    it where the cell sits (`_masked`, U18-S1): its places are found in `unmasked` and its
    characters are in clear only where `text` leaves them as `unmasked` has them, so a `*` the
    document holds is not taken for a mask (U18-T3). Two texts of different lengths raise
    `ValueError`. `mask` is the version's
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
    if len(unmasked) != len(text):
        raise ValueError("chunk_table: the unmasked text differs in length from the masked text")
    plain = grid
    grid = _masked(plain, blocks, unmasked, text, mask, wide_columns=settings.wide_columns)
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
    rows = _rows(blocks, unmasked, grid)  # the layout of the unmasked text (U18-W8)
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
