"""The CSV and TSV parser (spec 03 section 8.3 "CSV, TSV"; ING-103, ING-110, ING-111, ING-140,
ING-141; spec 01 DAT-126, section 7.2).

One table per file (`table_id` `t1`). `ParseResult.text` is the decoded file text with `\\n`
endings (CSV keeps its own text, ING-141, DAT-126). Each record is one `table` block holding the
file's lines of that record (a quoted field may spread a record over several lines); a blank line
is no record. The first record is the header (`header_rows` 1): the file does not say, and a
guess would be a made-up fact. The first block carries the cell grid (ING-140), fields unquoted;
every block has `native.row_range` (the record's number, the header being 1) and
`native.columns` (the header's field names). The delimiter is the one of `,`, tab, `;` and `|`
that splits the first records into the most equal runs of more than one field (a tie goes to
the one with more fields, then to the order given); a file with none is comma-separated.

A record with more or fewer fields than the header is kept as it is (the grid is as wide as the
widest record and holds only the fields that exist) and counted in the warning
`csv_ragged_rows=<n>`. A ragged file whose grid (records x widest record) would have more than
`MAX_EMPTY_POSITIONS` positions beyond the fields the file holds is not read as a table (a few
kilobytes could make a grid of millions of empty positions for the table summary and chunker
to walk, U17-F3): it is read as plain-text paragraphs with the warnings `csv_grid_too_sparse`
and `csv_not_parsed`. A dense file keeps its grid whatever its size.

With `ingest.special.tables` off (ING-131, U17-F6) each record is a `paragraph` block with the
same text, offsets and `native`, no `table_id` and no grid, and `has_tables` is not among the
capabilities used. A file the `csv` library refuses (`csv.Error`: an unterminated quote, text
after a closing quote, a field over the library's size limit, which this module reads and never
changes) is still text: it is read as plain-text paragraphs with the warning `csv_not_parsed`
and without a table (ING-103). Any other exception keeps its own type.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from retrellysrag.ingest.blocks import Block, ParseResult, TableCell, TableGrid
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers.text import _paragraphs
from retrellysrag.ingest.tables import tables_enabled

__all__ = ["CsvParser", "create_parser"]

PARSER_REVISION = "2"
DELIMITERS = (",", "\t", ";", "|")
# [CAL] ING-103 (U17-F3): the most positions a CSV grid may have beyond the fields the file
# holds (the cost of the table summary and chunker is in positions; a dense grid costs what its
# file does). The table limit of the HTML and Office parsers.
MAX_EMPTY_POSITIONS = 2**20
_SAMPLE_LINES = 30


def _delimiter(pieces: list[str]) -> str:
    import csv

    head = [p + "\n" for p in pieces[:_SAMPLE_LINES]]
    best, best_score = ",", (0, 0)
    for candidate in DELIMITERS:
        try:
            counts = [len(r) for r in csv.reader(head, delimiter=candidate) if r]
        except csv.Error:
            continue
        if not counts or counts[0] < 2:
            continue
        score = (sum(1 for c in counts if c == counts[0]), counts[0])
        if score > best_score:
            best, best_score = candidate, score
    return best


def _fallback(text: str, warnings: list[str]) -> ParseResult:
    caps = FORMATS["csv"].capabilities - {"has_tables"}
    return ParseResult(
        blocks=tuple(_paragraphs(text)),
        text=text,
        capabilities=caps,
        warnings=(*warnings, "csv_not_parsed"),
    )


def _record_block(
    text: str,
    starts: list[int],
    pieces: list[str],
    first: int,
    last: int,
    number: int,
    header: list[str],
    kind: Literal["table", "paragraph"],
    grid: TableGrid | None = None,
) -> Block:
    """The block of record `number` (lines `first` to `last`): a `table` block of `t1` (the first
    carries `grid`), or a `paragraph` with tables off."""
    start = starts[first]
    end = starts[last] + len(pieces[last])
    return Block(
        kind=kind,
        text=text[start:end],
        char_start=start,
        char_end=end,
        table_id="t1" if kind == "table" else None,
        table=grid if number == 1 else None,
        native={"row_range": [number, number], "columns": list(header)},
    )


def _parse_text(text: str, warnings: list[str], *, tables: bool = True) -> ParseResult:
    import csv

    pieces = text.split("\n")
    if pieces and pieces[-1] == "":
        pieces.pop()
    starts: list[int] = []
    pos = 0
    for piece in pieces:
        starts.append(pos)
        pos += len(piece) + 1
    reader = csv.reader((p + "\n" for p in pieces), delimiter=_delimiter(pieces), strict=True)
    records: list[tuple[list[str], int, int]] = []  # fields, first line, last line
    seen = 0
    try:
        for row in reader:
            first, seen = seen, reader.line_num
            if not row or (len(row) == 1 and not row[0].strip() and seen - first == 1):
                continue  # a blank line
            records.append((row, first, seen - 1))
    except csv.Error:
        return _fallback(text, warnings)
    if not records:
        return ParseResult(
            blocks=(),
            text=text,
            capabilities=FORMATS["csv"].capabilities - (frozenset() if tables else {"has_tables"}),
            warnings=tuple(warnings),
        )
    header = records[0][0]
    ragged = sum(1 for row, _, _ in records if len(row) != len(header))
    if ragged:
        warnings = [*warnings, f"csv_ragged_rows={ragged}"]
    if not tables:  # ING-131: each record is a paragraph
        return ParseResult(
            blocks=tuple(
                _record_block(text, starts, pieces, first, last, number, header, "paragraph")
                for number, (_, first, last) in enumerate(records, start=1)
            ),
            text=text,
            capabilities=FORMATS["csv"].capabilities - {"has_tables"},
            warnings=tuple(warnings),
        )
    columns = max(len(row) for row, _, _ in records)
    fields = sum(len(row) for row, _, _ in records)
    if len(records) * columns - fields > MAX_EMPTY_POSITIONS:
        return _fallback(text, [*warnings, "csv_grid_too_sparse"])
    cells = tuple(
        TableCell(row=r, column=c, text=value, is_header=r == 0)
        for r, (row, _, _) in enumerate(records)
        for c, value in enumerate(row)
    )
    grid = TableGrid(rows=len(records), columns=columns, header_rows=1, cells=cells)
    blocks = [
        _record_block(text, starts, pieces, first, last, number, header, "table", grid)
        for number, (_, first, last) in enumerate(records, start=1)
    ]
    return ParseResult(
        blocks=tuple(blocks),
        text=text,
        capabilities=FORMATS["csv"].capabilities,
        warnings=tuple(warnings),
    )


@dataclass(frozen=True)
class CsvParser:
    name: str = "csv"
    version: str = PARSER_REVISION

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        decoded, replaced = decode(data)
        text = decoded.replace("\r\n", "\n").replace("\r", "\n")
        return _parse_text(
            text,
            [f"decode_replaced={replaced}"] if replaced else [],
            tables=tables_enabled(options),
        )


def create_parser(format_id: str) -> CsvParser:
    if format_id != "csv":
        raise LookupError(f"the csv module has no parser for {format_id!r}")
    return CsvParser()
