"""Tables (spec 03 section 9.2; ING-131, ING-140 to ING-144; master MST-066; spec 01 DAT-148).

A table is a cell grid (`TableGrid`, ING-140: the canonical form, stored by spec 02) and rows of
extracted text. This module owns three things:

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
  oversize rule and flagged `row_split`. `support_indexes` names the drafts a table's summary
  links to (DAT-148).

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
or id, a range outside the text), a per-document failure (plan choice 15). Nothing here catches
an exception.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Final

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

__all__ = [
    "SUMMARY_ROWS",
    "TABLES_KEY",
    "WIDE_COLUMNS",
    "TableChunks",
    "cell_range",
    "chunk_table",
    "column_names",
    "serialize_rows",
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


def _matrix(grid: TableGrid) -> list[list[str]]:
    """The text at every position of the grid: a merged cell repeats in each position it spans,
    clipped to the grid."""
    rows, columns = max(0, grid.rows), max(0, grid.columns)
    out = [[""] * columns for _ in range(rows)]
    for cell in grid.cells:
        for r in range(max(0, cell.row), min(rows, cell.row + cell.row_span)):
            for c in range(max(0, cell.column), min(columns, cell.column + cell.col_span)):
                out[r][c] = cell.text
    return out


def _names(grid: TableGrid, matrix: list[list[str]]) -> list[str]:
    header = min(grid.header_rows, len(matrix))
    if header <= 0:
        return [str(i + 1) for i in range(len(matrix[0]) if matrix else 0)]
    return [_cell_line(t) or str(i + 1) for i, t in enumerate(matrix[header - 1])]


def column_names(grid: TableGrid) -> list[str]:
    """The name of each column: the text of its cell in the last header row (written as a cell
    is, `\\|` for a pipe), else its 1-based number. An empty header cell has its number too."""
    return _names(grid, _matrix(grid))


def serialize_rows(grid: TableGrid, *, wide_columns: int) -> list[str]:
    """The rows of `grid`, one line each (ING-141): `| a | b |` when the grid has at most
    `wide_columns` columns, `name: value; name: value` (names from `column_names`) when it has
    more. Header rows are rows like the others."""
    matrix = _matrix(grid)
    names = _names(grid, matrix)
    wide = grid.columns > wide_columns
    lines: list[str] = []
    for row in matrix:
        cells = [_cell_line(t) for t in row]
        if wide:
            lines.append("; ".join(f"{n}: {v}" for n, v in zip(names, cells, strict=True)))
        else:
            lines.append("| " + " | ".join(cells) + " |")
    return lines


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
    matrix = _matrix(grid)
    lines.append("Columns: " + ", ".join(_names(grid, matrix)))
    body = serialize_rows(grid, wide_columns=wide_columns)[max(0, grid.header_rows) :]
    lines.extend(body[: max(0, summary_rows)])
    return "\n".join(lines)


# --- row-group chunks (ING-142, ING-143) ---------------------------------------------------------


def _column_letters(number: int) -> str:
    letters = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def cell_range(first_row: int, last_row: int, columns: int) -> str:
    """The cell range of whole rows `first_row` to `last_row` (1-based, inclusive) of a table of
    `columns` columns, in spreadsheet form: `A2:C5`."""
    return f"A{first_row}:{_column_letters(max(1, columns))}{last_row}"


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


def _spans(blocks: Sequence[Block], text: str, grid: TableGrid) -> list[tuple[int, int]]:
    """The span of each row's text: one per block for a table of records, else one per line of
    the block, without a Markdown table's delimiter row."""
    if len(blocks) > 1 or "row_range" in blocks[0].native:
        return [(b.char_start or 0, b.char_end or 0) for b in blocks]
    block = blocks[0]
    start, end = block.char_start or 0, block.char_end or 0
    spans: list[tuple[int, int]] = []
    at = start
    while at <= end:
        found = text.find("\n", at, end)
        stop = end if found < 0 else found
        spans.append((at, stop))
        at = stop + 1
    h = grid.header_rows
    if (
        len(spans) == grid.rows + 1
        and 0 < h < len(spans)
        and _DELIMITER.fullmatch(text[spans[h][0] : spans[h][1]])
    ):
        del spans[h]
    return spans


def _rows(blocks: Sequence[Block], text: str, grid: TableGrid) -> list[_Row]:
    rows: list[_Row] = []
    for i, (a, b) in enumerate(_spans(blocks, text, grid)):
        a, b = _trim(text, a, b)
        if a < b:
            rows.append(_Row(i, a, b))
    return rows


def chunk_table(
    blocks: Sequence[Block],
    text: str,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    *,
    index: PlacementIndex | None = None,
    summary_rows: int = SUMMARY_ROWS,
    section: int = 0,
) -> TableChunks:
    """The row-group chunks and the plan of one table of the version.

    `blocks` are the table's blocks in order: one block, or a CSV table's records (the grid is
    on the first block that has one). `text` is the version's (masked) extracted text, `index`
    its `PlacementIndex` (built from `blocks` alone when None), `section` the chunking section
    the table lies in.

    Rows pack to `settings.target` (ING-142); the first chunk starts at the table's first row,
    so the header rows are in its text, and every later chunk has the header rows' text as its
    index header, never in `text`. Placement has `table_id` and `cell_range`, the rows the chunk
    covers (a table of records also has its `native.row_range` set to them). A row above the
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
    if index is None:
        index = PlacementIndex(Assembled(text, tuple(blocks)))
    plan = TablePlan(
        first.table_id,
        grid,
        summary_text(grid, summary_rows=summary_rows, wide_columns=settings.wide_columns),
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
        placement = replace(
            placement,
            table_id=first.table_id,
            cell_range=cell_range(covered[0].index + 1, covered[-1].index + 1, grid.columns),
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
