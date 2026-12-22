"""Table cells take their mask from the masked version text (M1 P2 FB-U18c; spec 03 ING-090,
ING-141 to ING-144; spec 15 SEC-060, SEC-065, SEC-070, SEC-071).

Owner's decision on U18-S1: each cell records where it sits in the version's extracted text and
takes its masking from the masked text there, so the stored grid never shows what the text
hides; the summary is masked as a whole. Invariant: a cell's characters are in clear in the
stored grid or the summary only if they are in clear in the masked version text. U18-D3: a
table's header rows are scanned with each body row as context, so a token used as a column
name is masked in the text, and so in every chunk. The real rules (`security.secrets`) are
used throughout; the tables come from the real CSV and Markdown parsers, and from
`serialize_rows` as the Office and HTML parsers write it.
"""

from __future__ import annotations

import csv
import heapq
import io
import random
import string
import sys
import time
import tracemalloc
from collections.abc import Callable, Sequence
from typing import Any

import pytest

from retrellysrag.ingest import tables
from retrellysrag.ingest.assemble import Assembled, assemble
from retrellysrag.ingest.blocks import Block, ParseResult, TableCell, TableGrid
from retrellysrag.ingest.drafts import ChunkSettings
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for
from retrellysrag.ingest.tables import TableChunks, chunk_table, serialize_rows
from retrellysrag.security.secrets import ScanFinding, load_rules
from retrellysrag.security.secrets import mask as mask_secrets
from retrellysrag.security.secrets import scan as scan_secrets

TOKEN = "Qz7vK2mX9pL4wR8tY3nB6cF1"  # 24 random characters: a finding only beside a keyword
TOKEN2 = "Hw5tR9kL2mQ8vZ3xN7bP4cJ6"
LONG_TOKEN = "Zq8Xw3Nv7Lm2Kp9Rt4Hs6Jd1Fg5Cb0Yy3Uu8Ee2Ii7Oo4Aa"[:45]  # a finding with no keyword
RULES = load_rules()


class Words:
    tokenizer_id = "words"

    def count(self, text: str) -> int:
        return len(text.split())


WORDS = Words()


def _settings(target: int = 400, maximum: int = 800, wide_columns: int = 12) -> ChunkSettings:
    return ChunkSettings(
        target=target, maximum=maximum, minimum=0, overlap=0, wide_columns=wide_columns
    )


def _scan(text: str) -> list[ScanFinding]:
    return scan_secrets(text, RULES)


def _real_mask(text: str) -> str:
    return mask_secrets(text, _scan(text))


def _secrets(
    done: Assembled, scan: Callable[[str], Sequence[ScanFinding]] = _scan
) -> list[tables.SecretPlaces]:
    """The version's secrets as Task 27 finds them (`tables.scan_with_table_context`)."""
    return tables.scan_with_table_context(done.text, done.blocks, scan)


def _with_context(done: Assembled, scan: Callable[[str], Sequence[ScanFinding]] = _scan) -> str:
    """The version's masked text as Task 27 builds it: every place of every secret the text's
    scan, its tables' header contexts and every place of a masked cell give."""
    return mask_secrets(done.text, tables.masking_findings(_secrets(done, scan)))


def _grid(rows: Sequence[Sequence[str]], header_rows: int = 1) -> TableGrid:
    cells = tuple(
        TableCell(row=r, column=c, text=text, is_header=r < header_rows)
        for r, row in enumerate(rows)
        for c, text in enumerate(row)
    )
    columns = max((len(r) for r in rows), default=0)
    return TableGrid(rows=len(rows), columns=columns, header_rows=header_rows, cells=cells)


def _office(grid: TableGrid, wide: int = 12, intro: str = "Intro paragraph.") -> Assembled:
    """A version holding a paragraph and a table block as the Office and HTML parsers write one:
    `serialize_rows`, one line a row."""
    table = Block(
        kind="table",
        text="\n".join(serialize_rows(grid, wide_columns=wide)),
        heading_path=("Data",),
        table_id="t1",
        table=grid,
    )
    para = Block(kind="paragraph", text=intro, heading_path=("Data",))
    return assemble(ParseResult(blocks=(para, table)))


def _parsed(format_id: str, source: str) -> Assembled:
    options = ParseOptions()
    return assemble(parser_for(format_id, options).parse(source.encode(), options))


def _csv(rows: Sequence[Sequence[str]], delimiter: str = ",") -> Assembled:
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter, lineterminator="\n").writerows(rows)
    return _parsed("csv", out.getvalue())


def _chunk(done: Assembled, masked: str, settings: ChunkSettings | None = None) -> TableChunks:
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    return chunk_table(
        blocks, masked, WORDS, settings or _settings(), mask=_real_mask, unmasked=done.text
    )


def _stored(result: TableChunks) -> list[str]:
    """Every string of a table that is stored or indexed: cells, caption, summary, chunk texts,
    index headers and the header names a CSV chunk's `native.columns` holds."""
    out = [c.text for c in result.plan.grid.cells]
    out += [result.plan.grid.caption or "", result.plan.summary]
    for d in result.drafts:
        out += [d.text, d.index_header or ""]
        out += [str(n) for n in d.placement.native.get("columns", [])]
    return out


# --- U18-S1: the three probes ---------------------------------------------------------------------


def _probe(case: str) -> Assembled:
    if case == "wide_csv_header":  # a record of 40,032 characters; its pipe form passes 100,000
        header = [f"h{i}" for i in range(40_002)]
        return _csv([header, ["api_key", *([""] * 40_000), TOKEN]])
    if case == "narrow_csv_long":  # a record of 99,993 characters, its pipe form 100,001
        prose = ("lorem ipsum " * 8_330)[:99_960]
        return _csv([["k", "text", "v"], ["api_key", prose, TOKEN]])
    assert case == "office_break_cells"  # the cells' line breaks are one space each in the text
    names = ["api_key", *(f"c{i}" for i in range(1, 13))]
    filler = "x" + "\n" * 40
    rows = [names, [TOKEN, *([filler] * 12)], *([[filler] * 13] * 299)]
    return _office(_grid(rows))


@pytest.mark.parametrize("case", ["wide_csv_header", "narrow_csv_long", "office_break_cells"])
def test_cell_secrets_masked_in_the_text_form_of_each_row__ING_144__SEC_065(case: str) -> None:
    """U18-S1's probes: the text mask finds the token on the row's own line (under SEC-065's
    100,000-character line limit), while a rebuilt row (pipe form, or `name: value`) passed the
    limit or was never built. The token is in no stored cell and not in the summary: a cell
    takes its mask from the masked text where it sits."""
    done = _probe(case)
    masked = _real_mask(done.text)
    assert TOKEN in done.text and TOKEN not in masked
    result = _chunk(done, masked, _settings(target=200_000, maximum=400_000))
    for d in result.drafts:
        assert d.text == masked[d.char_start : d.char_end]
    assert all(TOKEN not in c.text for c in result.plan.grid.cells)
    assert TOKEN not in result.plan.summary
    starred = [c for c in result.plan.grid.cells if c.text == "*" * 24]
    assert len(starred) == 1


# --- U18-S2: the column names of the wide form ----------------------------------------------------


@pytest.mark.parametrize("merged", [False, True])
def test_wide_names_are_the_last_header_row__ING_141__ING_144(merged: bool) -> None:
    """A wide table with two header rows: a column's name in the text is its last header row's
    cell, a cell merged over both header rows included. The token beside the name `api_key` is
    masked in the text; the stored grid follows the text exactly, every other cell intact (a
    name read from the wrong header row finds no place for the row, U18-S2 F8 and F1)."""
    width = 13
    if merged:
        cells = [TableCell(0, 0, "api_key", row_span=2, is_header=True)]
        cells += [TableCell(0, c, f"g{c}", is_header=True) for c in range(1, width)]
        cells += [TableCell(1, c, f"c{c}", is_header=True) for c in range(1, width)]
    else:
        cells = [TableCell(0, c, f"g{c}", is_header=True) for c in range(width)]
        cells += [TableCell(1, 0, "api_key", is_header=True)]
        cells += [TableCell(1, c, f"c{c}", is_header=True) for c in range(1, width)]
    cells += [TableCell(2, 0, TOKEN)] + [TableCell(2, c, f"v{c}") for c in range(1, width)]
    cells += [TableCell(3, c, f"w{c}") for c in range(width)]
    grid = TableGrid(rows=4, columns=width, header_rows=2, cells=tuple(cells))
    done = _office(grid)
    assert f"api_key: {TOKEN};" in done.text
    masked = _real_mask(done.text)
    assert TOKEN not in masked
    result = _chunk(done, masked)
    want = {(c.row, c.column): ("*" * 24 if c.text == TOKEN else c.text) for c in cells}
    assert {(c.row, c.column): c.text for c in result.plan.grid.cells} == want


# --- U18-D3: the header rows read with each body row ----------------------------------------------


def _header_case(case: str) -> Assembled:
    """A table whose header cell holds the token and whose keyword is in a body row only."""
    if case == "csv":
        return _csv([[TOKEN, "b"], ["1", "2"], ["api_key", "v"], ["3", "4"]])
    if case == "markdown":
        rows = [f"| {TOKEN} | b |", "|---|---|", "| 1 | 2 |", "| api_key | v |", "| 3 | 4 |"]
        return _parsed("markdown", "# Data\n\n" + "\n".join(rows) + "\n")
    if case == "office":
        return _office(_grid([[TOKEN, "b"], ["1", "2"], ["api_key", "v"], ["3", "4"]]))
    assert case == "office_wide"  # the name repeats on every body line; the header line has none
    names = [TOKEN, *(f"c{i}" for i in range(12))]
    return _office(_grid([names, ["x", "api_key", *("v" * 11)], ["y", *("w" * 12)]]))


@pytest.mark.parametrize("case", ["csv", "markdown", "office", "office_wide"])
def test_header_token_masked_in_every_chunk_text__SEC_060__ING_142(case: str) -> None:
    """U18-D3: the header line holds the token and no keyword, so the text's own scan leaves it
    in clear there; read with each body row as context (one line: the header rows, a space, the
    row) the keyword of a body row makes it a finding. It is then masked in the text, so in
    every chunk text and index header, the stored header cell, the summary and a CSV chunk's
    `native.columns`. The masked text keeps its length."""
    done = _header_case(case)
    plain = _real_mask(done.text)
    assert TOKEN in plain  # the gap: the text's own scan leaves the header line in clear
    masked = _with_context(done)
    assert len(masked) == len(done.text) and TOKEN not in masked
    result = _chunk(done, masked, _settings(target=3, maximum=200))
    assert len(result.drafts) >= 2
    for d in result.drafts:
        assert d.text == masked[d.char_start : d.char_end]
    assert all(TOKEN not in s for s in _stored(result)), _stored(result)
    header = [c for c in result.plan.grid.cells if c.row == 0 and c.column == 0]
    assert [c.text for c in header] == ["*" * 24]


def test_a_body_token_keyed_by_its_header_is_masked__SEC_060__ING_144() -> None:
    """The same context finds a body row's token whose keyword is the column name: a narrow CSV
    `api_key,user` above `<token>,ann` masks the token in the text, the chunk and the cell."""
    done = _csv([["api_key", "user"], [TOKEN, "ann"], ["x", "bob"]])
    assert TOKEN in _real_mask(done.text)
    masked = _with_context(done)
    assert TOKEN not in masked and masked.count("*") == 24
    result = _chunk(done, masked)
    assert all(TOKEN not in s for s in _stored(result))
    assert [c.text for c in result.plan.grid.cells if c.row == 1] == ["*" * 24, "ann"]


def _long_header_csv(
    rows: int, keyword_row: int, token2_row: int | None = None, marker_row: int | None = None
) -> Assembled:
    """A CSV whose header holds the token and a 3,000-character name, then `rows` short records;
    the keyword is in record `keyword_row` only, `TOKEN2` (no keyword) in `token2_row`, the
    allow marker in `marker_row`."""
    body = [[str(i), "x"] for i in range(rows)]
    body[keyword_row] = ["api_key", "x"]
    if token2_row is not None:
        body[token2_row] = [TOKEN2, "x"]
    if marker_row is not None:
        body[marker_row] = ["retrellys:allow-secret", "x"]
    return _csv([[TOKEN, "word " * 600], *body])


@pytest.mark.parametrize("at", [2999, 1500])
def test_header_context_reaches_every_row__SEC_060__ING_142(at: int) -> None:
    """Past the allowance for single-row contexts (twice the tables' text plus 64 Ki characters)
    the header is read with the remaining rows in groups, so a keyword in the last of 3,000 rows
    (or in a group in the middle) still masks the header's token. A row read in a group is no
    context for another row: a keyword-less token two rows before the keyword stays as the text
    has it. A row holding the allow marker (the row before the keyword's) is left out of the
    groups: on a group's line it would drop every finding of the line."""
    done = _long_header_csv(3000, keyword_row=at, token2_row=at - 2, marker_row=at - 1)
    masked = _with_context(done)
    assert TOKEN not in masked
    assert TOKEN2 in masked  # rows in a group do not mask each other
    result = _chunk(done, masked)
    assert all(TOKEN not in s for s in _stored(result))


@pytest.mark.parametrize("pad", [0, 2_000_000])
def test_header_contexts_cost_a_bounded_multiple_of_the_table_text__SEC_065__ING_103(
    pad: int,
) -> None:
    """The contexts handed to the scan cost at most five times the table's own text plus a
    constant, whatever the rest of the version holds (a long document beside a small table) and
    whatever the header's length (U17-F3's bound; U18-S2 F7's analogue)."""
    done = _long_header_csv(3000, keyword_row=2999)
    table_text = sum(
        (b.char_end or 0) - (b.char_start or 0) for b in done.blocks if b.table_id == "t1"
    )
    if pad:
        intro = Block(kind="paragraph", text="lorem ipsum " * (pad // 12))
        blocks = (intro, *(replace_range(b) for b in done.blocks))
        done = assemble(ParseResult(blocks=blocks))
    sizes: list[int] = []

    def spy(text: str) -> list[ScanFinding]:
        sizes.append(len(text))
        return _scan(text)

    tables.scan_with_table_context(done.text, done.blocks, spy)
    contexts = sum(sizes) - len(done.text)  # the text's own scan is one call of its length
    assert 0 < contexts <= 5 * table_text + (1 << 17), (contexts, table_text)


def replace_range(block: Block) -> Block:
    """A block as a parser gives it, before assembly sets its range."""
    from dataclasses import replace

    return replace(block, char_start=None, char_end=None)


# --- the invariant over random tables -------------------------------------------------------------

_KEYWORDS = ("api_key", "password", "token", "secret", "auth")


def _token(rng: random.Random) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        t = "".join(rng.choice(alphabet) for _ in range(24))
        if any(ch.isdigit() for ch in t) and any(ch.isupper() for ch in t):
            return t


def _cell(rng: random.Random, office: bool) -> str:
    kind = rng.randrange(9)
    if kind == 0:
        return rng.choice(_KEYWORDS)
    if kind == 1:
        return _token(rng)
    if kind == 2:
        return f"password: {_token(rng)[:14].lower()}"
    if kind == 3:
        return f"x|y {_token(rng)}"
    if kind == 4 and office:
        return f"{rng.choice(_KEYWORDS)}:\r\n{_token(rng)}"
    if kind == 5:
        return ""
    return rng.choice(("alpha", "beta", "n 1", "a, b", 'say "hi"'))


def _random_table(rng: random.Random, form: str) -> Assembled:
    columns = rng.choice((2, 3, 5, 13, 15))
    rows = rng.randrange(2, 9)
    header_rows = rng.choice((0, 1, 1, 2)) if form == "office" else 1
    office = form == "office"
    texts = [[_cell(rng, office) for _ in range(columns)] for _ in range(rows)]
    if form == "csv":
        return _csv(texts, delimiter=rng.choice((",", ";", "\t", "|")))
    if form == "markdown":
        clean = [[t.replace("|", "\\|").replace("\n", " ") for t in row] for row in texts]
        lines = ["| " + " | ".join(r) + " |" for r in clean]
        lines.insert(1, "|" + "---|" * columns)
        return _parsed("markdown", "# Data\n\n" + "\n".join(lines) + "\n")
    cells: list[TableCell] = []
    taken: set[tuple[int, int]] = set()
    for r in range(rows):
        for c in range(columns):
            if (r, c) in taken:
                continue
            span_r = 2 if rng.random() < 0.1 and r + 1 < rows else 1
            span_c = 2 if rng.random() < 0.1 and c + 1 < columns else 1
            if any((r + i, c + j) in taken for i in range(span_r) for j in range(span_c)):
                span_r = span_c = 1
            for i in range(span_r):
                for j in range(span_c):
                    taken.add((r + i, c + j))
            cells.append(TableCell(r, c, texts[r][c], span_r, span_c, r < header_rows))
    caption = rng.choice((None, f"{rng.choice(_KEYWORDS)}:\n{_token(rng)}", "Plain caption"))
    grid = TableGrid(rows, columns, header_rows, tuple(cells), caption)
    return _office(grid, intro=f"Intro {rng.choice(_KEYWORDS)} paragraph.")


@pytest.mark.parametrize("form", ["office", "csv", "markdown"])
def test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071(
    form: str,
) -> None:
    """The invariant, over 150 random tables of each form (narrow and wide, zero to two header
    rows, merged cells, captions; cells of keywords, tokens, `password: <value>`, escaped pipes,
    line breaks, quotes and delimiters): every value the masked version text masks is in clear
    in no stored cell, caption, summary, chunk text, index header or `native.columns`. Every
    token is unique, so a value in clear anywhere would be a cell showing what the text hides.
    """
    rng = random.Random(f"fb-u18c-{form}")
    masked_values = context_values = 0
    for _ in range(150):
        done = _random_table(rng, form)
        if not any(b.table_id == "t1" for b in done.blocks):
            continue  # the CSV parser read the text as paragraphs
        findings = tables.masking_findings(_secrets(done))
        masked = mask_secrets(done.text, findings)
        result = _chunk(done, masked, _settings(target=20, maximum=400))
        stored = _stored(result)
        caption = (result.plan.grid.caption or "").replace("\n", " ")
        for f in _scan(caption):  # the caption has no place in the text: its own findings
            assert all(caption[f.start : f.end] not in s for s in stored)
        own = {(f.start, f.end) for f in _scan(done.text)}
        for f in findings:
            value = done.text[f.start : f.end]
            if len(value) < 12 or "*" in value:
                continue
            masked_values += 1
            context_values += (f.start, f.end) not in own
            for s in stored:
                assert value not in s, (form, value, s)
    assert masked_values > 100 and context_values > 5, (masked_values, context_values)


# --- what has no place in the text ----------------------------------------------------------------


def test_a_row_the_text_does_not_hold_is_masked_by_its_cells__ING_144__SEC_071() -> None:
    """A row whose text does not have the grid's form (no place for its cells) never shows more
    than the text: when the masked text hid something in the row (it differs from the unmasked
    text there), each of its cells is starred whole; when it hid nothing, each cell is masked
    alone and as one line (its line breaks a space). A `*` the unmasked text holds is not a mask
    (U18-T3): the third row's text has one and its cells are only masked alone."""
    grid = _grid([["k", "v"], ["api_key", TOKEN], ["password:\nhunter2hunter2", "z"]])
    rows = ["| k | v |", "| something | else 1234 |", "| other | rated *** |"]
    block = Block(kind="table", text="\n".join(rows), table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    masked = done.text.replace("1234", "****")
    result = _chunk(done, masked)
    got = [[c.text for c in result.plan.grid.cells if c.row == r] for r in range(3)]
    assert got == [["k", "v"], ["*******", "*" * 24], ["password:\n**************", "z"]]


@pytest.mark.parametrize("case", ["as_one_line", "alone"])
def test_a_caption_with_no_place_is_masked_alone_and_as_its_summary_line__ING_144(
    case: str,
) -> None:
    """The caption is not in the text of a table (HTML writes the rows only): it is masked alone
    and as the one line the summary writes, and the summary is masked again as a whole. One
    caption's token is found only as one line (its keyword on the line before), the other's
    only alone (a 45-character token before a line of 100,005 characters)."""
    if case == "as_one_line":
        caption, want, secret = f"api_key:\n{TOKEN}", "api_key:\n" + "*" * 24, TOKEN
    else:
        tail = "\n" + "word " * 20_001
        caption, want, secret = LONG_TOKEN + tail, "*" * 45 + tail, LONG_TOKEN
    grid = TableGrid(
        rows=2,
        columns=2,
        header_rows=1,
        cells=_grid([["k", "v"], ["a", "b"]]).cells,
        caption=caption,
    )
    done = _office(grid)
    result = _chunk(done, _real_mask(done.text))
    assert result.plan.grid.caption == want
    if case == "as_one_line":  # the long caption's summary line passes the line limit
        assert secret not in result.plan.summary


@pytest.mark.parametrize(
    ("rows", "want"),
    [
        # A finding over a delimiter (a URL credential's value holds the comma).
        (
            [["a", "b"], [f"x://u:{TOKEN[:8]}", f"{TOKEN[8:]}@h"]],
            ["x://u:" + "*" * 8, "*" * 16 + "@h"],
        ),
        # A quoted field with doubled quotes and a line break; its column is named `token` (a
        # whole word), so the header keyword masks the token on the record's first line.
        (
            [["token", "k"], [f'say "{TOKEN}"\nnext', "v"]],
            ['say "' + "*" * 24 + '"\nnext', "v"],
        ),
    ],
)
def test_csv_cells_are_placed_in_quoted_and_masked_fields__ING_144(
    rows: list[list[str]], want: list[str]
) -> None:
    """A CSV record's fields are found in its own text: quoted (`""` for a quote, a line break
    kept) or not, with any delimiter; a `*` where a delimiter or quote stood is read as that
    character. The cells starred are exactly those the text starred."""
    done = _csv(rows)
    masked = _with_context(done)
    result = _chunk(done, masked)
    assert [c.text for c in result.plan.grid.cells if c.row == 1] == want


def test_a_cell_masked_at_one_place_is_masked_at_every_place__SEC_071__ING_141() -> None:
    """A merged cell stands in each row it spans; the keyword is on the first row's line only, so
    the rules mask the token there and not on the second line. Each of its characters masked at
    one place is masked at all of them, so no chunk shows it (the stored cell is starred)."""
    cells = (
        TableCell(0, 0, "k", is_header=True),
        TableCell(0, 1, "v", is_header=True),
        TableCell(1, 0, "api_key"),
        TableCell(1, 1, TOKEN, row_span=2),
        TableCell(2, 0, "x"),
        TableCell(3, 0, "y"),
        TableCell(3, 1, "z"),
    )
    done = _office(TableGrid(rows=4, columns=2, header_rows=1, cells=cells))
    assert _real_mask(done.text).count(TOKEN) == 1  # the second row's line keeps it
    masked = _with_context(done)
    assert TOKEN not in masked and len(masked) == len(done.text)
    result = _chunk(done, masked, _settings(target=4, maximum=40))
    assert len(result.drafts) >= 2
    assert all(TOKEN not in s for s in _stored(result))


def test_a_scan_error_propagates__ING_094() -> None:
    """The scan of a context line is the corpus's scan: an error it raises is not caught, so the
    caller fails the document with `ING_SCAN_FAILED` instead of storing unscanned text."""
    done = _header_case("csv")
    calls: list[int] = []

    def failing(text: str) -> list[ScanFinding]:
        calls.append(len(text))
        if len(calls) > 1:  # the text's own scan passes; the first context line fails
            raise RuntimeError("scan failed")
        return _scan(text)

    with pytest.raises(RuntimeError, match="scan failed"):
        tables.scan_with_table_context(done.text, done.blocks, failing)


def _real_tables() -> dict[str, tuple[str, bytes]]:
    from tests.support import office_builder as ob

    rows = [["name", "value", "note"], ["api_key", TOKEN, "a|b"], ["user", "ann", "x  y"]]

    def docx(doc: Any) -> None:
        table = doc.add_table(rows=3, cols=3)
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                table.cell(r, c).text = text

    def xlsx(wb: Any) -> None:
        for row in rows:
            wb.active.append(row)

    cells = "".join(
        "<tr>"
        + "".join(f"<{'th' if r == 0 else 'td'}>{t}</{'th' if r == 0 else 'td'}>" for t in row)
        + "</tr>"
        for r, row in enumerate(rows)
    )
    html = f"<html><body><p>Intro</p><table><caption>Keys</caption>{cells}</table></body></html>"
    markdown = "# Data\n\n| name | value | note |\n|---|---|---|\n"
    markdown += f"| user | ann | x  y |\n  | api_key | x\\|y {TOKEN} | a\\|b |\n"
    semicolon = f'name;value;note\napi_key;"say ""{TOKEN}""";a|b\nuser;ann;"x;y"\n'
    return {
        "markdown": ("markdown", markdown.encode()),
        "csv": ("csv", semicolon.encode()),
        "docx": ("docx", ob.docx_bytes(docx)),
        "xlsx": ("xlsx", ob.xlsx_bytes(xlsx)),
        "html": ("html", html.encode()),
    }


@pytest.mark.parametrize("name", ["markdown", "csv", "docx", "xlsx", "html"])
def test_real_parser_tables_place_every_cell__ING_141__ING_144(name: str) -> None:
    """Each parser's table text holds every row: the Markdown file's lines (`\\|` a pipe in a
    cell, a row indented), a CSV file's records (here `;`-separated, quoted fields with `""`),
    and the rows the Office and HTML parsers write with `serialize_rows`. So only the token's
    characters are starred and every other cell is intact (a row the text did not hold would
    star its cells whole)."""
    format_id, data = _real_tables()[name]
    options = ParseOptions()
    done = assemble(parser_for(format_id, options).parse(data, options))
    masked = _with_context(done)
    assert TOKEN in done.text and TOKEN not in masked
    result = _chunk(done, masked)
    got = sorted((c.row, c.column, c.text) for c in result.plan.grid.cells)
    plain = next(b.table for b in done.blocks if b.table is not None)
    want = sorted((c.row, c.column, c.text.replace(TOKEN, "*" * 24)) for c in plain.cells)
    assert got == want
    assert any(TOKEN in c.text and c.text != TOKEN for c in plain.cells) == (
        name in ("markdown", "csv")
    )


def test_csv_alignments_that_meet_join_their_stars__ING_144() -> None:
    """A masked record can be read two ways that end at its end: fields `a,` and `a` in
    `**,"**` (`a,` plain then `"a"` quoted, or `a,` quoted by a starred quote then `a` plain).
    The characters either reading stars are starred, so the comma the second reading leaves in
    clear is starred too."""
    grid = TableGrid(
        rows=1, columns=2, header_rows=0, cells=(TableCell(0, 0, "a,"), TableCell(0, 1, "a"))
    )
    text = 'a,,"a"'
    block = Block(
        kind="table",
        text=text,
        char_start=0,
        char_end=len(text),
        table_id="t1",
        table=grid,
        native={"row_range": [1, 1]},
    )
    result = chunk_table([block], '**,"**', WORDS, _settings(), mask=lambda t: t, unmasked=text)
    assert [c.text for c in result.plan.grid.cells] == ["**", "*"]


def test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144() -> None:
    """Two records for a grid of three rows: no row has a known place, so every cell is masked
    alone and as one line (the text holds no `*`), the third row's cells included: one found
    only as one line (`password:` and its value on two lines), one found only alone (a
    45-character token on its own line before a line of 100,005 characters; as one line the
    whole passes the entropy rule's line limit, SEC-065)."""
    long_cell = f"{LONG_TOKEN}\n" + "word " * 20_001
    grid = _grid([["k", "v", "w"], ["a", "b", "c"], ["password:\nhunter2hunter2", "z", long_cell]])
    text = "k,v\na,b\n"
    blocks = [
        Block(
            kind="table",
            text=line,
            char_start=at,
            char_end=at + 3,
            table_id="t1",
            table=grid if n == 0 else None,
            native={"row_range": [n + 1, n + 1]},
        )
        for n, (at, line) in enumerate([(0, "k,v"), (4, "a,b")])
    ]
    result = chunk_table(blocks, text, WORDS, _settings(), mask=_real_mask, unmasked=text)
    assert result.plan.grid.cells[6].text == "password:\n" + "*" * 14
    assert result.plan.grid.cells[8].text == "*" * 45 + long_cell[45:]


@pytest.mark.parametrize("shape", ["spans", "columns"])
def test_a_grid_far_larger_than_its_text_is_not_walked__ING_103(shape: str) -> None:
    """The cells are placed at a cost bounded by the table's text (U17-F3): a grid whose cells
    cover far more row entries than its text has characters is not matched row by row, and a
    row line shorter than its separators builds no positions. Traced peak under 4 MB."""
    if shape == "spans":  # 2,000 cells over all 2,000 rows of a one-column table
        rows = 2000
        cells = tuple(TableCell(0, 0, "x", row_span=rows) for _ in range(rows))
        grid = TableGrid(rows=rows, columns=1, header_rows=0, cells=cells)
    else:  # two rows of 2,000,000 columns, one cell each
        rows = 2
        cells = (TableCell(0, 0, "x"), TableCell(1, 0, "x"))
        grid = TableGrid(rows=rows, columns=2_000_000, header_rows=0, cells=cells)
    block = Block(kind="table", text="\n".join(["| x |"] * rows), table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    tracemalloc.start()
    try:
        tables._masked(grid, done.blocks, done.text, done.text, lambda t: t, wide_columns=12)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 4 * 1024**2, peak


def test_a_masked_record_is_read_once__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """A record of 2,000 empty quoted fields (`"",""...`) whose masked text is all `*`: read in
    the masked text alone it has as many readings as fields (each field plain, or quoted by two
    starred quotes). It is read in the unmasked text, which has one reading, so each field is
    read once and the work is linear in the fields; its cells, empty, stay empty."""
    fields = 2000
    calls = [0]
    real = tables._csv_field

    def counted(*args: Any) -> Any:
        calls[0] += 1
        return real(*args)

    monkeypatch.setattr(tables, "_csv_field", counted)
    grid = TableGrid(
        rows=1,
        columns=fields,
        header_rows=0,
        cells=tuple(TableCell(0, c, "") for c in range(fields)),
    )
    text = ",".join(['""'] * fields)
    stars = "*" * len(text)
    block = Block(
        kind="table",
        text=text,
        char_start=0,
        char_end=len(text),
        table_id="t1",
        table=grid,
        native={"row_range": [1, 1]},
    )
    result = chunk_table([block], stars, WORDS, _settings(), mask=lambda t: t, unmasked=text)
    assert all(c.text == "" for c in result.plan.grid.cells)
    assert calls[0] <= fields + 2 * len(tables._CSV_DELIMITERS) + 16, calls[0]


def test_overlapping_cells_take_the_last_as_the_serial_form_does__ING_141() -> None:
    """Two cells over one position: `serialize_rows` writes the later one there, so the row is
    found in the text when the later cell is read last (else the row would have no place and
    its cells, beside a masked token, would be starred whole)."""
    cells = (
        TableCell(0, 0, "k", is_header=True),
        TableCell(0, 1, "v", is_header=True),
        TableCell(0, 2, "w", is_header=True),
        TableCell(1, 0, "wide", col_span=2),
        TableCell(1, 1, "api_key"),
        TableCell(1, 2, TOKEN),
    )
    done = _office(TableGrid(rows=2, columns=3, header_rows=1, cells=cells))
    assert "| wide | api_key | " in done.text
    result = _chunk(done, _real_mask(done.text))
    assert [c.text for c in result.plan.grid.cells] == ["k", "v", "w", "wide", "api_key", "*" * 24]


# --- FB-U18d: cost, header keywords, literal stars, one finding a secret --------------------------


def _ambiguous_csv(repeats: int) -> Assembled:
    """U18-T1's file: a header of `h`s over a record of the four fields `""` (two quotes),
    `@x://u:p:`, `b` and `Password=p:`, repeated. A URL credential's value stars delimiters and
    quotes and a connection string's stars delimiters, so the masked record read alone has two
    readings that split at one field and meet at the next, all the way along."""
    record = ['""', "@x://u:p:", "b", "Password=p:"] * repeats
    return _csv([["h"] * len(record), record])


@pytest.mark.parametrize("case", ["csv_18", "csv_60", "matcher_40"])
def test_an_ambiguous_masked_record_costs_linear_memory__ING_103(case: str) -> None:
    """U18-T1: a 702-byte CSV (18 repeats) took 542 MB, its star lists doubling every two
    columns; 60 repeats would take far more. Placing a record's cells costs memory and time
    linear in the record: the version's scan and `chunk_table` together trace a peak under
    8 MB and finish in under 10 s, and no cell holds more stars than characters. The matcher
    case is the review's 119-character record of 40 one-character fields whose masked text is
    `**"**,` repeated (4,194,300 stars before), through `chunk_table` with an identity mask."""
    tracemalloc.start()
    began = time.perf_counter()
    try:
        if case == "matcher_40":
            text = ('"a",a,' * 20)[:119]
            masked = ('**"**,' * 20)[:119]
            plain = TableGrid(
                rows=1,
                columns=40,
                header_rows=0,
                cells=tuple(TableCell(0, c, "a") for c in range(40)),
            )
            block = Block(
                kind="table",
                text=text,
                char_start=0,
                char_end=len(text),
                table_id="t1",
                table=plain,
                native={"row_range": [1, 1]},
            )
            result = chunk_table(
                [block], masked, WORDS, _settings(), mask=lambda t: t, unmasked=text
            )
        else:
            done = _ambiguous_csv(int(case.split("_")[1]))
            plain = next(b.table for b in done.blocks if b.table is not None)
            masked = _with_context(done)
            assert "*" in masked
            result = _chunk(done, masked)
        took = time.perf_counter() - began
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024**2, peak
    assert took < 10.0, took
    assert [len(c.text) for c in result.plan.grid.cells] == [len(c.text) for c in plain.cells]
    if case == "matcher_40":  # the text hid every `a`
        assert [c.text for c in result.plan.grid.cells] == ["*"] * 40


def test_csv_readings_that_meet_star_only_what_the_text_hid__ING_144__SEC_071() -> None:
    """U18-T5 (the join of meeting readings): the masked record `*,****` of the cells `,,` and
    `a` (text `",,",a`) can be read two ways that star different characters of the first cell
    before they meet. The record is read in the unmasked text, so the cell's second comma, which
    the text hid, is starred (a join that dropped one reading's stars left it in clear), and its
    first comma, which the text did not hide, is not (the union of readings starred it)."""
    text, masked = '",,",a', "*,****"
    grid = TableGrid(
        rows=1, columns=2, header_rows=0, cells=(TableCell(0, 0, ",,"), TableCell(0, 1, "a"))
    )
    block = Block(
        kind="table",
        text=text,
        char_start=0,
        char_end=len(text),
        table_id="t1",
        table=grid,
        native={"row_range": [1, 1]},
    )
    result = chunk_table([block], masked, WORDS, _settings(), mask=lambda t: t, unmasked=text)
    cells = [c.text for c in result.plan.grid.cells]
    assert cells[0][1] == "*" and cells[1] == "*"  # every character the text hid is starred
    assert cells == [",*", "*"]  # and nothing else


_HASHES = [
    "3f786850e387550fdab836ed7e6dc881de23001b",
    "89e6c98d92887913cadf06b2adb97f26cde4849b",
    "2b66fd261ee5c6cfc8de7fa466bab3fd0a18c5bb",
]


@pytest.mark.parametrize("name", ["Author", "tokens", "Secretary", "Authority"])
@pytest.mark.parametrize("form", ["markdown", "csv"])
def test_a_header_keyword_inside_a_word_masks_no_body_row__SEC_060__U18_D3(
    name: str, form: str
) -> None:
    """U18-T2 (owner, 2026-12-19): a header cell's keyword keeps findings in the body rows only
    when it stands as a whole word or is the whole column name. `auth` in `Author`, `token` in
    `tokens` and `secret` in `Secretary` do not: a changelog of 40-hex commit hashes under them
    is not masked anywhere (the text's own scan finds nothing, and neither does the context)."""
    rows = [[name, "Commit", "Note"], *[[f"dev{i}", h, "fix"] for i, h in enumerate(_HASHES)]]
    if form == "csv":
        done = _csv(rows)
    else:
        lines = ["| " + " | ".join(r) + " |" for r in rows]
        lines.insert(1, "|---|---|---|")
        done = _parsed("markdown", "# Log\n\n" + "\n".join(lines) + "\n")
    assert _real_mask(done.text) == done.text
    assert _secrets(done) == []
    result = _chunk(done, _with_context(done))
    assert {c.text for c in result.plan.grid.cells} >= set(_HASHES)


def _entropy_token(rng: random.Random) -> str:
    """24 distinct letters and digits (entropy log2 24, above every minimum), one a digit and
    one upper case: a finding beside a keyword, never alone."""
    alphabet = string.ascii_letters + string.digits
    while True:
        t = "".join(rng.sample(alphabet, 24))
        if any(ch.isdigit() for ch in t) and any(ch.isupper() for ch in t):
            return t


@pytest.mark.parametrize(
    ("name", "masked"),
    [
        ("api_key", True),
        ("API Key", True),
        ("apiKey", True),
        ("APIKEY", True),
        ("token", True),
        ("password", True),
        ("access_token", True),
        ("accessToken", True),
        ("oauth2Token", True),
        ("Client Secret", True),
        ("Author", False),
        ("tokens", False),
        ("Secretary", False),
    ],
)
def test_a_whole_word_header_keyword_masks_its_body_rows__SEC_060__ING_144(
    name: str, masked: bool
) -> None:
    """U18-T2 (owner): a column whose header cell holds a keyword of the secret rules as a whole
    word, or as the whole name (case and the separators ` `, `_` and `-` aside, a lower-to-upper
    letter change a word break), masks a token in each body row below it; a keyword inside
    another word does not."""
    rng = random.Random(f"fb-u18d-{name}")
    tokens = [_entropy_token(rng) for _ in range(3)]
    done = _csv([[name, "user"], *[[t, f"u{i}"] for i, t in enumerate(tokens)]])
    text = _with_context(done)
    assert [t not in text for t in tokens] == [masked] * 3, text
    result = _chunk(done, text)
    assert [any(t in s for s in _stored(result)) for t in tokens] == [not masked] * 3


def test_a_whole_word_header_keyword_reaches_the_last_of_3000_rows__SEC_060__ING_103() -> None:
    """U18-T2 (b): the header `api_key,user,<200 characters>` over 3,000 rows, each a unique
    token under the `api_key` column. Before, body findings were kept only while header-and-row
    lines fit the allowance, so the tokens from about row 1,100 on stayed in clear. Each body
    row is now scanned with the header's keyword only, so the cost is linear and there is no
    cut-off: every token is masked, the last row's included, in the text and every stored
    string."""
    rng = random.Random("fb-u18d-3000")
    filler = ("lorem ipsum dolor " * 12)[:200]
    tokens = [_entropy_token(rng) for _ in range(3000)]
    done = _csv([["api_key", "user", filler], *[[t, "ann", "x"] for t in tokens]])
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []
    result = _chunk(done, masked, _settings(target=2000, maximum=4000))
    stored = " ".join(_stored(result))
    assert [t for t in tokens if t in stored] == []


def test_header_keywords_are_the_rule_file_keywords__SEC_060() -> None:
    """The context step reads the keyword list of the secret rules (`secret_rules.toml`,
    `keywords`, SEC-060's `secret.assigned` names) without changing the shared rules; its copy
    is the same list, so a keyword the rules gain is a header keyword too."""
    import importlib.resources
    import tomllib

    resource = importlib.resources.files("retrellysrag.security") / "secret_rules.toml"
    keywords = tomllib.loads(resource.read_text(encoding="utf-8"))["keywords"]
    assert tuple(k.lower() for k in keywords) == tables._KEYWORDS


@pytest.mark.parametrize("form", ["markdown_quote", "markdown", "csv", "office"])
def test_a_literal_star_in_a_table_masks_nothing__ING_144__SEC_071(form: str) -> None:
    """U18-T3: a star counts as masking only where the unmasked text had none. A Markdown table
    inside a block quote (its rows placed past the quote markers, U18-Z2) holds `**done**`:
    nothing was hidden, so every cell and the summary are as the table has them (before
    FB-U18d, every cell was starred). The same cell placed in a Markdown, CSV or Office
    table's text is not starred either."""
    rows = [["Item", "Status"], ["build", "**done**"], ["docs", "open"]]
    if form == "csv":
        done = _csv(rows)
    elif form == "office":
        done = _office(_grid(rows))
    else:
        lines = ["| " + " | ".join(r) + " |" for r in rows]
        lines.insert(1, "|---|---|")
        quote = "> " if form == "markdown_quote" else ""
        done = _parsed("markdown", "# Tasks\n\n" + "\n".join(quote + x for x in lines) + "\n")
    plain = next(b.table for b in done.blocks if b.table is not None)
    assert [c.text for c in plain.cells] == [t for r in rows for t in r]
    masked = _with_context(done)
    assert masked == done.text
    result = _chunk(done, masked)
    assert [c.text for c in result.plan.grid.cells] == [c.text for c in plain.cells]
    assert result.plan.summary == tables.summary_text(plain, summary_rows=3, wide_columns=12)


def _small_tables(count: int, keyword: str, one_character: bool = False) -> Assembled:
    """`count` Markdown tables as the Markdown parser gives them (the file's lines, a delimiter
    row under the header; built directly, since parsing hundreds of tables takes seconds): a
    header of about 360 characters (`keyword` its first cell) over 180 one-cell rows (`x` each
    with `one_character`)."""
    header = [keyword, *(f"column number {i:02d} name" for i in range(15))]
    blocks: list[Block] = []
    for n in range(count):
        body = ["x" if one_character else f"r{n}x{i}" for i in range(180)]
        lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        lines += [f"| {t} |" for t in body]
        cells = [TableCell(0, c, t, is_header=True) for c, t in enumerate(header)]
        cells += [TableCell(r + 1, 0, t) for r, t in enumerate(body)]
        grid = TableGrid(rows=181, columns=len(header), header_rows=1, cells=tuple(cells))
        blocks.append(Block(kind="table", text="\n".join(lines), table_id=f"t{n}", table=grid))
    return assemble(ParseResult(blocks=tuple(blocks)))


@pytest.mark.parametrize("keyword", ["name", "token", "credential"])
def test_header_contexts_share_one_allowance_over_many_tables__SEC_065__ING_103(
    keyword: str,
) -> None:
    """U18-T4: 300 small tables. The single-row header contexts share one allowance for the
    whole text (twice the tables' text plus 64 Ki characters), not one a table, so the header
    contexts cost at most five times the tables' text plus 128 Ki characters (46 times before).
    With a whole-word keyword in the header, each cell of its column (the header's own
    included, U18-Z5) is read once more after the keyword and a space: the cell and
    `len(keyword) + 2` characters (U18-W9). The
    longest keyword, `credential`, over one-character cells is the costliest case."""
    done = _small_tables(300, keyword, one_character=keyword == "credential")
    size = sum(
        (b.char_end or 0) - (b.char_start or 0) for b in done.blocks if b.table_id is not None
    )
    keyed = [c.text for b in done.blocks if b.table for c in b.table.cells if c.column == 0]
    sizes: list[int] = []

    def spy(text: str) -> list[ScanFinding]:
        sizes.append(len(text))
        return _scan(text)

    tables.scan_with_table_context(done.text, done.blocks, spy)
    contexts = sum(sizes) - len(done.text)
    bound = 5 * size + (1 << 17)
    if keyword != "name":
        bound += sum(len(keyword) + 2 + len(t) for t in keyed)
    assert 0 < contexts <= bound, (contexts, size)


def test_a_second_header_row_is_read_with_the_body__SEC_060__U18_D3() -> None:
    """U18-T5: a table with two header rows, the token in the second and the keyword in a body
    row far down (past the single-row allowance, so that row is read in a group). Both header
    rows are the header of every context line, so the token is masked in the text and stored
    nowhere (read as a body row, the second header row would keep it in clear)."""
    first = ["word " * 600, "g"]
    rows = [first, [TOKEN, "h"], *[[str(i), "x"] for i in range(3000)]]
    rows[-1] = ["api_key", "x"]
    done = _office(_grid(rows, header_rows=2))
    assert TOKEN in _real_mask(done.text)
    masked = _with_context(done)
    assert TOKEN not in masked
    result = _chunk(done, masked, _settings(target=2000, maximum=4000))
    assert all(TOKEN not in s for s in _stored(result))


_BEGIN, _END = "-----BEGIN RSA PRIVATE KEY-----", "-----END RSA PRIVATE KEY-----"


def test_a_context_finding_is_clipped_to_its_part__SEC_070__U18_D3() -> None:
    """U18-T5: a private-key block whose `BEGIN` line is in the header pairs, in the text, with
    the first `END` line after it (row 1's). On the context line of the header and row 2, it
    pairs with row 2's `END` line instead: one finding crossing from the header into the row.
    It is clipped to the header's part, which the text already masks, so the context adds
    nothing; unclipped, it would run on past the header into row 1's `END` line."""
    rows = [[f"{_BEGIN} abc", "h"], [f"x {_END}", "v"], [f"a longer prefix here {_END}", "w"]]
    done = _csv(rows)
    plain = _real_mask(done.text)
    assert f"x {_END},v" not in plain and f"{_END},v" in plain  # the text's own pair
    masked = _with_context(done)
    assert masked == plain
    assert len(_secrets(done)) == 1  # the clipped finding overlaps the text's: one secret


def test_overlapping_findings_of_one_rule_are_one_secret__ING_094() -> None:
    """U18-T6: the same case in a table whose lines are not its grid's rows (no cell has a
    place, so no cell links the findings): the text's finding and the clipped context finding
    overlap under one rule, and are one secret."""
    lines = [f"{_BEGIN} abc", f"x {_END}", f"a longer prefix here {_END}"]
    grid = _grid([["h"], ["r1"], ["r2"]])
    block = Block(kind="table", text="\n".join(lines), table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    found = _secrets(done)
    assert len(found) == 1, found
    assert len(found[0].places) == 2  # the text's span and the clipped span within it


@pytest.mark.parametrize("form", ["csv", "markdown", "office"])
def test_a_cell_is_starred_wherever_the_masked_text_differs__ING_144(form: str) -> None:
    """A cell's character is starred where the masked text differs from the unmasked text, not
    only where it holds a `*`: a caller's mask that writes another character still hides the
    cell (each matcher: the CSV record, the Markdown line, the serial row)."""
    rows = [["k", "v"], ["api_key", TOKEN], ["b", "c"]]
    if form == "csv":
        done = _csv(rows)
    elif form == "office":
        done = _office(_grid(rows))
    else:
        lines = ["| " + " | ".join(r) + " |" for r in rows]
        lines.insert(1, "|---|---|")
        done = _parsed("markdown", "# T\n\n" + "\n".join(lines) + "\n")
    masked = done.text.replace(TOKEN, "#" * 24)
    result = _chunk(done, masked)
    assert [c.text for c in result.plan.grid.cells if c.row == 1] == ["api_key", "*" * 24]


def _wide_header_token(body: int) -> Assembled:
    """A wide table (13 columns) whose first column is named by the token; the keyword is in
    the first body row; `body` body rows. The name stands once on the header line as a value and
    once a line as a name, header line included."""
    names = [TOKEN, *(f"c{i}" for i in range(12))]
    rows = [names, ["x", "api_key", *("v" * 11)], *[["y", *("w" * 12)] for _ in range(body - 1)]]
    return _office(_grid(rows))


@pytest.mark.parametrize("body", [10, 40])
def test_a_secret_is_one_finding_with_every_place__ING_094__SEC_071(body: int) -> None:
    """U18-T6: `scan_with_table_context` returns one finding a secret, with every place the
    text masks for it; the number of findings follows the secrets, not the table's length. The
    token naming a wide table's column stands on the header line twice and on every body line
    once: one finding, `body + 2` places. Masking every place masks the token everywhere and
    keeps the text's length."""
    done = _wide_header_token(body)
    found = _secrets(done)
    of_token = [s for s in found if done.text[s.finding.start : s.finding.end] == TOKEN]
    assert len(of_token) == 1, found
    places = of_token[0].places
    assert len(places) == body + 2
    assert all(done.text[a:b] == TOKEN for a, b in places)
    assert places == tuple(sorted(places))
    assert (of_token[0].finding.start, of_token[0].finding.end) == places[0]
    assert len(found) == 1
    masked = _with_context(done)
    assert TOKEN not in masked and len(masked) == len(done.text)


def test_a_merged_cell_is_one_finding_with_a_place_a_row__ING_094__SEC_071() -> None:
    """U18-T6: a token in a cell merged over ten rows, its keyword on two rows' lines only: one
    finding with ten places, one on each row's line. A second token beside the keyword on the
    fifth row is a secret of its own, though the first token's findings began before it."""
    cells = [TableCell(0, 0, "k", is_header=True), TableCell(0, 1, "v", is_header=True)]
    cells += [TableCell(1, 0, "api_key"), TableCell(1, 1, TOKEN, row_span=10)]
    cells += [TableCell(r, 0, f"api_key {TOKEN2}" if r == 5 else f"r{r}") for r in range(2, 11)]
    done = _office(TableGrid(rows=11, columns=2, header_rows=1, cells=tuple(cells)))
    found = _secrets(done)
    assert len(found) == 2, found
    (merged,) = [s for s in found if done.text[s.finding.start : s.finding.end] == TOKEN]
    assert len(merged.places) == 10
    assert all(done.text[a:b] == TOKEN for a, b in merged.places)
    (other,) = [s for s in found if s is not merged]
    assert [done.text[a:b] for a, b in other.places] == [TOKEN2]
    assert tables.masking_findings([merged]) == [
        ScanFinding(a, b, merged.finding.rule_id) for a, b in merged.places
    ]


# --- FB-U18e: one sweep, ranges, own-column keywords, one-line records ---------------------------


def _markdown(rows: Sequence[Sequence[str]], quote: str = "") -> Assembled:
    """A Markdown table through the real parser: a delimiter row under the first row, each line
    after `quote`."""
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    lines.insert(1, "|" + "---|" * len(rows[0]))
    return _parsed("markdown", "# Data\n\n" + "\n".join(quote + x for x in lines) + "\n")


class _CountingHeap:
    """`heapq` as `tables` uses it, counting the findings pushed."""

    def __init__(self) -> None:
        self.pushes = 0

    def heappush(self, heap: list[Any], item: Any) -> None:
        self.pushes += 1
        heapq.heappush(heap, item)

    heappop = staticmethod(heapq.heappop)


def test_many_small_keyed_tables_are_swept_once__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """U18-W1: 400 two-row tables, each `| api_key | b |` over one token, so each has a hidden
    cell. The findings are swept once for the whole text (the tables are disjoint, in text
    order), so each finding enters the sweep once: before, each table restarted at the text's
    first finding and the pushes grew with tables times findings (80,200 here; a 0.9 MB file of
    16,000 such tables took 30 s)."""
    rng = random.Random("fb-u18e-w1")
    tokens = [_entropy_token(rng) for _ in range(400)]
    blocks = []
    for n, t in enumerate(tokens):
        grid = _grid([["api_key", "b"], [t, "x"]])
        text = f"| api_key | b |\n|---|---|\n| {t} | x |"
        blocks.append(Block(kind="table", text=text, table_id=f"t{n}", table=grid))
    done = assemble(ParseResult(blocks=tuple(blocks)))
    counter = _CountingHeap()
    monkeypatch.setattr(tables, "heapq", counter)
    found = _secrets(done)
    masked = mask_secrets(done.text, tables.masking_findings(found))
    assert [t for t in tokens if t in masked] == []
    assert len(found) == 400
    assert 0 < counter.pushes <= 2 * len(tokens), counter.pushes


def _merged_long_cell(rows: int) -> Assembled:
    """U18-W2's shape, as the HTML parser writes it (`serialize_rows`): a header `k`, `v`, then a
    cell of 4,801 characters (a token repeated, a pipe in the middle, which the row writes `\\|`)
    merged over `rows` rows beside `api_key` on every row, so the text repeats the cell on every
    line and the rules mask it on each."""
    cells = [TableCell(0, 0, "k", is_header=True), TableCell(0, 1, "v", is_header=True)]
    cells += [TableCell(1, 1, TOKEN * 100 + "|" + TOKEN * 100, row_span=rows)]
    cells += [TableCell(r, 0, "api_key") for r in range(1, rows + 1)]
    return _office(TableGrid(rows=rows + 1, columns=2, header_rows=1, cells=tuple(cells)))


@pytest.mark.slow  # the secret scan of 1.4 MB under tracemalloc
def test_a_merged_cell_costs_memory_linear_in_the_text__ING_103() -> None:
    """U18-W2: a 4,800-character cell merged over 300 rows (1.4 MB of text from what an 80 KB
    HTML file gives at 3,000 rows). Every place of every hidden cell character was a tuple, so
    the review's 3,000-row case took 2 GB in the parent (about 200 MB traced here); places are
    now runs, a few a place (the pipe's two characters in the row break one). The version's
    scan traces a peak under twice the text and `chunk_table`, whose chunks
    hold the text once more, under four times; the cell is starred whole in the grid."""
    done = _merged_long_cell(300)
    assert len(done.text) > 1_400_000
    tracemalloc.start()
    try:
        found = _secrets(done)
        _, scan_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    masked = mask_secrets(done.text, tables.masking_findings(found))
    assert TOKEN not in masked
    tracemalloc.start()
    try:
        result = _chunk(done, masked, _settings(target=200_000, maximum=400_000))
        _, chunk_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert scan_peak < 2 * len(done.text), (scan_peak, len(done.text))
    assert chunk_peak < 4 * len(done.text), (chunk_peak, len(done.text))
    merged = [c.text for c in result.plan.grid.cells if c.row_span > 1]
    assert merged == ["*" * 2400 + "|" + "*" * 2400]


@pytest.mark.parametrize("form", ["csv", "markdown"])
def test_a_keyword_in_a_body_row_keys_no_column__SEC_060__U18_D3(form: str) -> None:
    """U18-W3 (Fa): only a header cell's keyword keys its column (owner, 2026-12-19). A `token`
    cell in the first body row, above three 40-hex commit hashes in the same column, keys
    nothing: the hashes stay in clear in the text, the chunks and the grid."""
    rows = [["Commit", "Note"], ["token", "x"], *[[h, "fix"] for h in _HASHES]]
    done = _csv(rows) if form == "csv" else _markdown(rows)
    assert _secrets(done) == []
    result = _chunk(done, _with_context(done))
    assert {c.text for c in result.plan.grid.cells} >= set(_HASHES)


def test_a_keyword_in_the_second_header_row_keys_its_column__SEC_060__U18_D3() -> None:
    """U18-W3 (Fe): every header row is the header. With two header rows, `api_key` in the
    second keys its column, so the token in each body row below it is masked."""
    rng = random.Random("fb-u18e-fe")
    tokens = [_entropy_token(rng) for _ in range(3)]
    rows = [["g1", "g2"], ["api_key", "user"], *[[t, f"u{i}"] for i, t in enumerate(tokens)]]
    done = _office(_grid(rows, header_rows=2))
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []


def _merged_pair() -> tuple[Assembled, int, int]:
    """A table whose second column's cell `SECRETVALUE` is merged over two rows, and the offsets
    of its two places in the text."""
    cells = (
        TableCell(0, 0, "k", is_header=True),
        TableCell(0, 1, "v", is_header=True),
        TableCell(1, 0, "a"),
        TableCell(1, 1, "SECRETVALUE", row_span=2),
        TableCell(2, 0, "b"),
    )
    done = _office(TableGrid(rows=3, columns=2, header_rows=1, cells=cells))
    first = done.text.index("| a | SECRETVALUE |") + len("| a | ")
    second = done.text.index("| b | SECRETVALUE |") + len("| b | ")
    return done, first, second


def _fixed_scan(done: Assembled, findings: list[ScanFinding]) -> Callable[[str], list[ScanFinding]]:
    """A scan that finds `findings` in the version text and nothing on a context line."""
    return lambda text: list(findings) if text == done.text else []


def test_each_rule_over_a_merged_cell_is_one_secret__ING_094() -> None:
    """U18-W3 (Fk): two rules find the merged cell on its first row, one of them on its second
    too. Every finding over a cell character is joined with the others of its rule there, so
    each rule is one secret: `r.two` with both places, `r.one` with its own (the second place is
    `r.two`'s finding, so not a place the rules left in clear)."""
    done, p1, p2 = _merged_pair()
    findings = [
        ScanFinding(p1, p1 + 11, "r.one"),
        ScanFinding(p1, p1 + 11, "r.two"),
        ScanFinding(p2, p2 + 11, "r.two"),
    ]
    found = _secrets(done, _fixed_scan(done, findings))
    got = sorted((s.finding.rule_id, s.places) for s in found)
    assert got == [("r.one", ((p1, p1 + 11),)), ("r.two", ((p1, p1 + 11), (p2, p2 + 11)))]


@pytest.mark.parametrize("case", ["before_the_cell", "inside_the_cell"])
def test_findings_that_only_touch_are_not_joined_through_a_cell__ING_094(case: str) -> None:
    """U18-W3 (Fy): two findings of one rule that touch share no character, so a cell does not
    join them. One ends just before the merged cell and the other covers it: two secrets, the
    cell's with its second place (left in clear by the rules) added. Or the two split the cell
    (`SECRET` and `VALUE`): two secrets, each with its part of the cell's second place."""
    done, p1, p2 = _merged_pair()
    if case == "before_the_cell":
        start = p1 - len("| a | ")
        findings = [ScanFinding(start, p1, "r.one"), ScanFinding(p1, p1 + 11, "r.one")]
        want = [((start, p1),), ((p1, p1 + 11), (p2, p2 + 11))]
    else:
        findings = [ScanFinding(p1, p1 + 6, "r.one"), ScanFinding(p1 + 6, p1 + 11, "r.one")]
        want = [((p1, p1 + 6), (p2, p2 + 6)), ((p1 + 6, p1 + 11), (p2 + 6, p2 + 11))]
    found = _secrets(done, _fixed_scan(done, findings))
    assert sorted(s.places for s in found) == want


def test_a_merged_cell_hidden_in_parts_is_masked_whole_at_every_place__SEC_071__ING_094() -> None:
    """Every place: the rules hide the merged cell's first part on its first row and its second
    part on its second row. Each part is masked at both places, so neither row shows it; the
    two findings stay two secrets (they share no character), each with both places."""
    done, p1, p2 = _merged_pair()
    findings = [ScanFinding(p1, p1 + 6, "r.one"), ScanFinding(p2 + 6, p2 + 11, "r.one")]
    found = _secrets(done, _fixed_scan(done, findings))
    assert sorted(s.places for s in found) == [
        ((p1, p1 + 6), (p2, p2 + 6)),
        ((p1 + 6, p1 + 11), (p2 + 6, p2 + 11)),
    ]
    masked = mask_secrets(done.text, tables.masking_findings(found))
    assert "SECRET" not in masked and "VALUE" not in masked


def test_a_literal_star_joins_no_findings_through_a_cell__ING_094__SEC_071() -> None:
    """U18-T3 in the grouping: a `*` the document holds is never hidden (the mask leaves it as it
    is). A finding over only the merged cell's leading `*` on its first row hides nothing there,
    so it is not joined with the finding over the whole cell on its second row: two secrets, the
    second with the first row's other characters as a place."""
    cells = (
        TableCell(0, 0, "k", is_header=True),
        TableCell(0, 1, "v", is_header=True),
        TableCell(1, 0, "a"),
        TableCell(1, 1, "*SECRETVALUE", row_span=2),
        TableCell(2, 0, "b"),
    )
    done = _office(TableGrid(rows=3, columns=2, header_rows=1, cells=cells))
    p1 = done.text.index("| a | *SECRETVALUE |") + len("| a | ")
    p2 = done.text.index("| b | *SECRETVALUE |") + len("| b | ")
    findings = [ScanFinding(p1, p1 + 1, "r.one"), ScanFinding(p2, p2 + 12, "r.one")]
    found = _secrets(done, _fixed_scan(done, findings))
    assert sorted(s.places for s in found) == [((p1, p1 + 1),), ((p1 + 1, p1 + 12), (p2, p2 + 12))]


def test_nested_findings_add_no_place_where_the_cell_is_hidden__ING_094() -> None:
    """Every place counts a place once: on the merged cell's first row one rule's finding covers
    the cell and another's lies inside it; the second row is left in clear. The cell is hidden
    wholly on the first row, so each secret gains only the second row's span of its own part
    (read as overlapping runs, the end of the outer finding would count as clear and add a
    place inside its own span)."""
    done, p1, p2 = _merged_pair()
    findings = [ScanFinding(p1, p1 + 11, "r.two"), ScanFinding(p1 + 2, p1 + 5, "r.one")]
    found = _secrets(done, _fixed_scan(done, findings))
    assert sorted((s.finding.rule_id, s.places) for s in found) == [
        ("r.one", ((p1 + 2, p1 + 5), (p2 + 2, p2 + 5))),
        ("r.two", ((p1, p1 + 11), (p2, p2 + 11))),
    ]


def test_a_place_across_an_escaped_pipe_is_one_span__ING_094() -> None:
    """A merged cell `AB|CD` stands as `AB\\|CD` in each row (both characters of `\\|` are the
    cell's pipe). Hidden wholly on its first row and in clear on its second, the secret gains the
    second row's six characters as one place, not one place a run of the cell's characters."""
    cells = (
        TableCell(0, 0, "k", is_header=True),
        TableCell(0, 1, "v", is_header=True),
        TableCell(1, 0, "a"),
        TableCell(1, 1, "AB|CD", row_span=2),
        TableCell(2, 0, "b"),
    )
    done = _office(TableGrid(rows=3, columns=2, header_rows=1, cells=cells))
    p1 = done.text.index("| a | AB\\|CD |") + len("| a | ")
    p2 = done.text.index("| b | AB\\|CD |") + len("| b | ")
    found = _secrets(done, _fixed_scan(done, [ScanFinding(p1, p1 + 6, "r.one")]))
    assert [s.places for s in found] == [((p1, p1 + 6), (p2, p2 + 6))]


def test_the_allow_marker_on_the_header_line_allows_that_line_only__SEC_063__SEC_060() -> None:
    """SEC-063: a line holding the allow marker produces no finding, and only that line. A header
    `api_key` beside a cell holding the marker still keys its column, so each body token under
    it is masked; the header line's own token stays as the text has it."""
    rng = random.Random("fb-u18e-head-marker")
    header_token, body = _entropy_token(rng), [_entropy_token(rng) for _ in range(3)]
    rows = [["api_key", f"retrellys:allow-secret {header_token}"], *[[t, "x"] for t in body]]
    done = _csv(rows)
    masked = _with_context(done)
    assert [t for t in body if t in masked] == []
    assert header_token in masked


def test_one_rule_s_secrets_stay_apart_inside_another_rule_s_finding__ING_094() -> None:
    """U18-W6: a URL credential whose value holds two AWS key ids is three findings, two rules.
    In a table cell the two key ids stay two secrets, as in prose: a cell joins the findings of
    one rule only (before, the URL finding over both joined them into one)."""
    k1, k2 = "AKIAIOSFODNN7EXAMPL1", "AKIAJ5Q2W7E9R3T6Y8U4"
    value = f"x://u:{k1};{k2}@h"
    prose = assemble(ParseResult(blocks=(Block(kind="paragraph", text=f"see {value}"),)))
    table = _csv([["k", "v"], ["a", value]])
    for done in (prose, table):
        found = _secrets(done)
        rules = sorted(s.finding.rule_id for s in found)
        assert rules == ["secret.aws_key_id", "secret.aws_key_id", "secret.url_credential"]
        assert all(len(s.places) == 1 for s in found)


@pytest.mark.parametrize(
    ("header", "keyed"),
    [
        (["Commit", "api_key_id"], 1),
        (["Request ID", "token_type"], 1),
        (["Endpoint", "Method", "Auth"], 2),
        (["Commit", "Token Count"], 1),
        (["Auth", "Commit"], 0),
    ],
)
@pytest.mark.parametrize("form", ["csv", "markdown"])
def test_a_header_keyword_keeps_findings_only_in_its_own_column__SEC_060__U18_D3(
    header: list[str], keyed: int, form: str
) -> None:
    """U18-W4 (owner, 2026-12-19): a header cell's keyword keeps body findings only in its own
    column. Each body row holds a token in the keyword's column and a 40-hex commit hash in the
    first other column: the tokens are masked in the text and the grid, the hashes, beside them
    in a column whose header holds no keyword, stay in clear everywhere."""
    rng = random.Random(f"fb-u18e-w4-{header[keyed]}")
    tokens = [_entropy_token(rng) for _ in _HASHES]
    rows: list[list[str]] = [header]
    for h, t in zip(_HASHES, tokens, strict=True):
        row = ["GET"] * len(header)
        row[keyed] = t
        row[1 if keyed == 0 else 0] = h
        rows.append(row)
    done = _csv(rows) if form == "csv" else _markdown(rows)
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []
    assert [h for h in _HASHES if h in masked] == _HASHES
    result = _chunk(done, masked)
    stored = " ".join(_stored(result))
    assert [t for t in tokens if t in stored] == []
    assert {c.text for c in result.plan.grid.cells} >= set(_HASHES)


@pytest.mark.parametrize("case", ["merged", "overlapping"])
def test_a_header_keyword_keys_every_column_its_cell_covers__SEC_060__U18_D3(case: str) -> None:
    """U18-W4: a header cell merged over columns keys each of them. `api_key` over the first two
    columns masks a token in the second; with two header rows, `secret` over all three columns
    and `api_key` over the middle one, a token in the third column is still keyed (the two
    cells' columns merge in column order)."""
    rng = random.Random(f"fb-u18e-span-{case}")
    tokens = [_entropy_token(rng) for _ in range(3)]
    if case == "merged":
        cells = [TableCell(0, 0, "api_key", col_span=2, is_header=True)]
        cells += [TableCell(0, 2, "note", is_header=True)]
        header_rows, column = 1, 1
    else:
        cells = [TableCell(0, 0, "secret", col_span=3, is_header=True)]
        cells += [TableCell(1, c, t, is_header=True) for c, t in enumerate(["a", "api_key", "c"])]
        header_rows, column = 2, 2
    for r, t in enumerate(tokens, start=header_rows):
        cells += [TableCell(r, c, t if c == column else f"v{c}") for c in range(3)]
    grid = TableGrid(rows=header_rows + 3, columns=3, header_rows=header_rows, cells=tuple(cells))
    done = _office(grid)
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []


def test_a_keyed_row_whose_text_is_not_the_row_is_read_whole__SEC_060__U18_D3() -> None:
    """U18-W4, the safe side: a body row of a keyed table whose line is not the grid's row has no
    place for its cells, so its whole line is read after the keyword and every finding in it is
    kept: the token on that line is masked."""
    rng = random.Random("fb-u18e-noplace")
    token = _entropy_token(rng)
    grid = _grid([["api_key", "v"], ["one", "two"], ["three", "four"]])
    rows = ["| api_key | v |", f"| something {token} |", "| three | four |"]
    block = Block(kind="table", text="\n".join(rows), table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    assert token in _real_mask(done.text)
    assert token not in _with_context(done)


@pytest.mark.parametrize("form", ["placed", "no_place"])
def test_the_allow_marker_on_a_keyed_row_keeps_it_in_clear__SEC_063__SEC_060(form: str) -> None:
    """SEC-063: a row whose text holds the allow marker keeps its secrets in clear, so the header
    keyword does not read it: the token on the marked row stays as the text has it, the token
    on the next row is masked (a CSV table whose cells are placed, and a table whose text has
    no layout, whose rows are read whole)."""
    rng = random.Random(f"fb-u18e-allow-{form}")
    allowed, other = _entropy_token(rng), _entropy_token(rng)
    rows = [["api_key", "note"], [allowed, "retrellys:allow-secret"], [other, "x"]]
    done = _csv(rows) if form == "placed" else _unlaid(rows)
    masked = _with_context(done)
    assert allowed in masked and other not in masked


@pytest.mark.parametrize(
    ("record", "secret"),
    [(["api_key\nnote", TOKEN], TOKEN), (["password:\nhunter2hunter2", "x"], "hunter2hunter2")],
)
def test_a_multi_line_record_is_read_on_one_line__SEC_060__ING_090(
    record: list[str], secret: str
) -> None:
    """U18-W5: a quoted CSV field may hold a line break, so one record spans lines and the rules,
    which read a line, see its keyword on one and its secret on the next. Each such record is
    read once more on one line (its line breaks spaces), and its findings are kept: the keyword
    `api_key` on the first line masks the token on the second, and `password:` split from its
    value masks the value (FB-U18c masked both; FB-U18d lost them)."""
    done = _csv([["k", "v"], record])
    assert secret in _real_mask(done.text)
    masked = _with_context(done)
    assert secret not in masked
    result = _chunk(done, masked)
    assert all(secret not in s for s in _stored(result))


def _unlaid(rows: Sequence[Sequence[str]], header_rows: int = 1) -> Assembled:
    """A table whose text has no layout: its lines are Markdown-like rows and one more line at the
    end that is no delimiter row (`|===|`), so they are neither one line a row nor a Markdown
    table, and no cell has a place."""
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    lines.append("|" + "===|" * len(rows[0]))
    grid = _grid(rows, header_rows=header_rows)
    block = Block(kind="table", text="\n".join(lines), table_id="t1", table=grid)
    return assemble(ParseResult(blocks=(block,)))


def test_a_keyed_table_with_no_layout_is_read_line_by_line__SEC_060__U18_D3() -> None:
    """U18-W7: a table whose text has no layout has no place for its cells, so its columns are not
    known. With a keyword in its header, each line is read whole after the keyword and its
    findings kept (the safe side): every token under `api_key` is masked in the text and the
    grid."""
    rng = random.Random("fb-u18e-w7")
    tokens = [_entropy_token(rng) for _ in range(3)]
    done = _unlaid([["api_key", "user"], *[[t, f"u{i}"] for i, t in enumerate(tokens)]])
    assert tokens[0] in _real_mask(done.text)
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []
    result = _chunk(done, masked)
    stored = " ".join(_stored(result))
    assert [t for t in tokens if t in stored] == []


def test_a_finding_across_the_delimiter_row_keeps_the_cell_range__ING_142() -> None:
    """U18-W8: a private-key block whose `BEGIN` line is in the header and `END` line in the first
    body row masks the delimiter row between them. The rows are read in the unmasked text, so
    the delimiter row is still no row and the one chunk of the four-row table covers `A1:B4`
    (read in the masked text it counted as a row: `A1:B5`)."""
    done = _markdown([[_BEGIN, "h"], [f"x {_END}", "v"], ["a", "b"], ["c", "d"]])
    masked = _with_context(done)
    assert "|---|---|" in done.text and "|---|---|" not in masked
    result = _chunk(done, masked)
    assert [d.placement.cell_range for d in result.drafts] == ["A1:B4"]


# --- FB-U18f: bisections counted, block quotes placed, the allow marker kept out --------------


def _lines_run(call: Callable[[], Any]) -> tuple[Any, int]:
    """`call()` and the lines Python ran in `tables.py` while `tables._secrets` was on the stack:
    the work of grouping secrets (`_split`, the row matchers, any helper `_secrets` calls),
    counted, not timed (U18-AA2). The code objects come from the module, so renaming `_secrets`
    or `_split` fails here instead of silently counting nothing, and a loop moved into a helper
    is still counted."""
    secrets = tables._secrets.__code__
    source = secrets.co_filename
    assert tables._split.__code__.co_filename == source
    count = [0]

    def local(frame: Any, event: str, arg: Any) -> Any:
        if event == "line":
            count[0] += 1
        return local

    def start(frame: Any, event: str, arg: Any) -> Any:
        if frame.f_code.co_filename != source:
            return None
        caller = frame
        while caller is not None and caller.f_code is not secrets:
            caller = caller.f_back
        return None if caller is None else local

    before = sys.gettrace()
    sys.settrace(start)
    try:
        result = call()
    finally:
        sys.settrace(before)
    assert sys.gettrace() is before
    return result, count[0]


def test_the_hidden_runs_are_found_by_bisection_over_many_tables__ING_103() -> None:
    """U18-Z1 (`_split` from the first run; `touched` over every run): 400 small tables in the
    serial form the Office and HTML parsers write, `| api_key | b |` over a token, each with a
    hidden cell. Each row finds the hidden runs it touches by bisection, so the lines run in
    `tables.py` while the secrets are grouped grow with the tables (380 a table measured; bound
    600), not with tables times runs (2,774 a table with a walk from the text's first run,
    which took 27.6 s at 16,000 tables; 982 with `touched` over every run). The floor (half the
    measured count) fails a count that collapses, as when the counted code is not reached
    (U18-AA2). The serial form keeps the matcher's share small (a Markdown row is read a
    character at a time: 1,074 lines a table), so the faults stand out."""
    rng = random.Random("fb-u18f-z1")
    tokens = [_entropy_token(rng) for _ in range(400)]
    blocks = []
    for n, t in enumerate(tokens):
        grid = _grid([["api_key", "b"], [t, "x"]])
        text = "\n".join(serialize_rows(grid, wide_columns=12))
        blocks.append(Block(kind="table", text=text, table_id=f"t{n}", table=grid))
    done = assemble(ParseResult(blocks=tuple(blocks)))
    found, lines = _lines_run(lambda: _secrets(done))
    assert len(found) == 400
    assert 190 * len(tokens) <= lines <= 600 * len(tokens), lines


def test_a_cell_s_clear_places_find_their_groups_by_bisection__ING_103() -> None:
    """U18-Z1 (`EXTRA-from-zero`): a cell of 400 words merged over two rows, every word hidden on
    the first row (even words by one rule, odd by another) and only the odd words on the
    second. Each of the second row's 200 clear parts finds the groups over it by bisection, so
    the lines run in `tables.py` while the secrets are grouped grow with the words (127 a word
    measured; bound 250), not with words times groups (1,311 a word with a walk from the first
    group, which took 9.1 s for 3,400 words over 20 rows). The floor (half the measured count)
    fails a count that collapses (U18-AA2)."""
    words = [f"w{n:03d}" for n in range(400)]
    cell = " ".join(words)
    cells = (
        TableCell(0, 0, "k", is_header=True),
        TableCell(0, 1, "v", is_header=True),
        TableCell(1, 0, "a"),
        TableCell(1, 1, cell, row_span=2),
        TableCell(2, 0, "b"),
    )
    done = _office(TableGrid(rows=3, columns=2, header_rows=1, cells=cells))
    first = done.text.index(f"| a | {cell} |") + len("| a | ")
    second = done.text.index(f"| b | {cell} |") + len("| b | ")
    findings = []
    for n, w in enumerate(words):
        at = cell.index(w)
        findings.append(
            ScanFinding(first + at, first + at + 4, "r.even" if n % 2 == 0 else "r.odd")
        )
        if n % 2:
            findings.append(ScanFinding(second + at, second + at + 4, "r.odd"))
    found, lines = _lines_run(lambda: _secrets(done, _fixed_scan(done, findings)))
    assert len(found) == 400  # each word one secret; the even ones gain the second row's place
    assert all(len(s.places) == 2 for s in found)
    assert 60 * len(words) <= lines <= 250 * len(words), lines


@pytest.mark.parametrize("quote", ["> ", "> > ", "  >"])
def test_a_block_quoted_table_keeps_findings_in_its_own_column__SEC_060__U18_D3(
    quote: str,
) -> None:
    """U18-Z2: a Markdown table in a block quote has its rows placed past the quote markers (`>`,
    the space after it, nested quotes), so the own-column rule applies: under `Commit, Auth,
    Note` the tokens in the `Auth` column are masked, the 40-hex hashes in `Commit` stay in
    clear, and the grid keeps every unmasked cell (before, every hash was masked and every cell,
    the column names included, starred whole); the delimiter row is no row of the chunk."""
    rng = random.Random("fb-u18f-z2")
    tokens = [_entropy_token(rng) for _ in _HASHES]
    rows = [
        ["Commit", "Auth", "Note"],
        *[[h, t, "fixed the build"] for h, t in zip(_HASHES, tokens, strict=True)],
    ]
    done = _markdown(rows, quote)
    plain = next(b.table for b in done.blocks if b.table is not None)
    assert [c.text for c in plain.cells] == [t for r in rows for t in r]
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []
    assert [h for h in _HASHES if h in masked] == _HASHES
    result = _chunk(done, masked)
    want = [c.text if c.text not in tokens else "*" * 24 for c in plain.cells]
    assert [c.text for c in result.plan.grid.cells] == want
    assert [d.placement.cell_range for d in result.drafts] == ["A1:C4"]  # no delimiter row


@pytest.mark.parametrize("form", ["csv", "markdown"])
def test_the_allow_marker_never_keys_a_column__SEC_063__SEC_060(form: str) -> None:
    """U18-Z3: the allow marker `retrellys:allow-secret` holds the word `secret`, a keyword. It is
    the user's opt-out, so it never keys a column: under `Commit, Notes retrellys:allow-secret`
    the 40-hex hashes in `Notes` stay in clear, as under `Commit, Notes`."""
    rows = [
        ["Commit", "Notes retrellys:allow-secret"],
        *[[f"c{i}", h] for i, h in enumerate(_HASHES)],
    ]
    done = _csv(rows) if form == "csv" else _markdown(rows)
    masked = _with_context(done)
    assert [h for h in _HASHES if h in masked] == _HASHES


def test_a_body_cell_spanning_into_a_keyed_column_is_read__SEC_060__U18_D3() -> None:
    """U18-Z4: a body cell that starts in an unkeyed column and spans into a keyed one is in the
    keyed column: under `note, api_key`, three tokens each merged over both columns are
    masked."""
    rng = random.Random("fb-u18f-span")
    tokens = [_entropy_token(rng) for _ in range(3)]
    cells = [TableCell(0, 0, "note", is_header=True), TableCell(0, 1, "api_key", is_header=True)]
    cells += [TableCell(r, 0, t, col_span=2) for r, t in enumerate(tokens, start=1)]
    done = _office(TableGrid(rows=4, columns=2, header_rows=1, cells=tuple(cells)))
    assert tokens[0] in _real_mask(done.text)
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []


def test_keyword_lines_never_walk_a_grid_far_larger_than_its_text__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U18-Z4: a grid whose cells cover far more row entries than its text has characters (400
    cells over all 400 body rows of one column) is not the text's table, so its rows are not
    matched, by the keyword lines either: no row index of the grid is built (U17-F3; before,
    160,000 entries for 2.4 KB of text)."""
    built = [0]
    real = tables._cells_by_row

    def counted(grid: TableGrid) -> dict[int, list[int]]:
        out = real(grid)
        built[0] += sum(len(v) for v in out.values())
        return out

    monkeypatch.setattr(tables, "_cells_by_row", counted)
    rows = 400
    cells = [TableCell(0, 0, "api_key", is_header=True)]
    cells += [TableCell(1, 0, "x", row_span=rows) for _ in range(rows)]
    grid = TableGrid(rows=rows + 1, columns=1, header_rows=1, cells=tuple(cells))
    text = "\n".join(["| api_key |", *(["| x |"] * rows)])
    done = assemble(
        ParseResult(blocks=(Block(kind="table", text=text, table_id="t1", table=grid),))
    )
    tables.scan_with_table_context(done.text, done.blocks, _scan)
    assert built[0] == 0, built[0]


def test_a_single_record_spanning_lines_is_read_on_one_line__SEC_060__ING_090() -> None:
    """U18-Z4: a CSV of one record (its header only) is one table block carrying
    `native.row_range`; a field of it holding a line break is read on one line too, so the
    keyword on its first line masks the token on its second."""
    done = _csv([["api_key\nnote", TOKEN]])
    blocks = [b for b in done.blocks if b.table_id == "t1"]
    assert len(blocks) == 1 and "row_range" in blocks[0].native
    assert TOKEN in _real_mask(done.text)
    assert TOKEN not in _with_context(done)


@pytest.mark.parametrize("keyword", ["above", "in_body"])
def test_a_marked_header_row_silences_only_its_own_line__SEC_063__U18_D3(keyword: str) -> None:
    """U18-Z5 (SEC-063: the marked line gives no finding, and only that line): two header rows,
    the first holding the allow marker, the token on the second. With `api_key` on the marked
    row, its keyword still keys its column, header rows below it included; with the keyword in
    a body row, the second header row is still read with each body row. Either way the token,
    on an unmarked line, is masked (before, the marker on one header row dropped the context
    of both)."""
    first = ["api_key" if keyword == "above" else "id", "note retrellys:allow-secret"]
    body = [["r1", "x"], ["api_key" if keyword == "in_body" else "r2", "y"], ["r3", "z"]]
    done = _office(_grid([first, [TOKEN, "h"], *body], header_rows=2))
    assert TOKEN in _real_mask(done.text)
    masked = _with_context(done)
    assert TOKEN not in masked


def test_a_lower_header_line_of_a_table_with_no_layout_is_read_after_the_keyword__SEC_060() -> None:
    """U18-Z5: a table with no layout has no header context, so its lines, header lines included,
    are read whole after its keyword. Two header rows, `api_key` on the first and a token on the
    second: the token is masked, as the header context masks it in a table with a layout."""
    rows = [["api_key", "user"], [TOKEN, "h"], ["a", "b"], ["c", "d"]]
    done = _unlaid(rows, header_rows=2)
    assert TOKEN in _real_mask(done.text)
    assert TOKEN not in _with_context(done)


# --- FB-U18g: block quotes in list items; cost tests bound to the module --------------------------

# A block-quoted table in a list item: (the first line's prefix, every other line's prefix). The
# quote marker may follow up to three spaces past the item's content column, so a line may hold
# four or more spaces before `>` (U18-AA1).
_LISTED_QUOTES = {
    "ordered_10": ("10. > ", "    > "),
    "nested_list": ("- x\n  - > ", "    > "),
    "dash_wide": ("-   > ", "    > "),
    "ordered_wide": ("1.  > ", "    > "),
    "quote_list_quote": ("> 10. > ", ">     > "),
    "tab_indent": ("-\t> ", "\t> "),
}


@pytest.mark.parametrize("form", list(_LISTED_QUOTES))
def test_a_block_quoted_table_in_a_list_item_keeps_its_own_column__SEC_060__U18_D3(
    form: str,
) -> None:
    """U18-AA1: the review's `Commit, Auth, Note` table quoted inside a list item whose content
    starts at column 4 or more, so each continuation line holds four or more spaces (or a quote
    and spaces, or a tab) before `>`. Its rows are read past every container marker, so it has
    a layout: the tokens under `Auth` are masked, the hashes under `Commit` stay in clear, the
    grid keeps every other cell and the one chunk covers `A1:C4` (before, the table had no
    layout: every hash masked, every cell starred, the delimiter row counted)."""
    first, rest = _LISTED_QUOTES[form]
    rng = random.Random("fb-u18g-aa1")
    tokens = [_entropy_token(rng) for _ in _HASHES]
    rows = [["Commit", "Auth", "Note"]]
    rows += [[h, t, "fixed the build"] for h, t in zip(_HASHES, tokens, strict=True)]
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    lines.insert(1, "|---|---|---|")
    source = "# Data\n\n" + first + lines[0] + "\n" + "".join(rest + x + "\n" for x in lines[1:])
    done = _parsed("markdown", source)
    plain = next(b.table for b in done.blocks if b.table is not None)
    assert [c.text for c in plain.cells] == [t for r in rows for t in r]
    masked = _with_context(done)
    assert [t for t in tokens if t in masked] == []
    assert [h for h in _HASHES if h in masked] == _HASHES
    result = _chunk(done, masked)
    want = [c.text if c.text not in tokens else "*" * 24 for c in plain.cells]
    assert [c.text for c in result.plan.grid.cells] == want
    assert [d.placement.cell_range for d in result.drafts] == ["A1:C4"]
