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
import io
import random
import string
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


def _with_context(done: Assembled, scan: Callable[[str], Sequence[ScanFinding]] = _scan) -> str:
    """The version's masked text as Task 27 builds it: the text's findings and those of each
    table's header rows read with its body rows (`tables.scan_with_table_context`)."""
    return mask_secrets(done.text, tables.scan_with_table_context(done.text, done.blocks, scan))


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
    return chunk_table(blocks, masked, WORDS, settings or _settings(), mask=_real_mask)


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


def test_header_context_reaches_every_row__SEC_060__ING_142() -> None:
    """Past the budget for single-row contexts (twice the table's text plus 64 Ki characters) the
    header is read with the remaining rows in groups, so a keyword in the last of 3,000 rows
    still masks the header's token. A row read in a group is no context for another row: a
    keyword-less token two rows before the keyword stays as the text has it. A row holding the
    allow marker (the row before the keyword's) is left out of the groups: on a group's line
    it would drop every finding of the line."""
    done = _long_header_csv(3000, keyword_row=2999, token2_row=2997, marker_row=2998)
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
        findings = tables.scan_with_table_context(done.text, done.blocks, _scan)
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
    than the text: when the row's masked text holds a `*`, each of its cells is starred whole;
    when it holds none, each cell is masked alone and as one line (its line breaks a space)."""
    grid = _grid([["k", "v"], ["api_key", TOKEN], ["password:\nhunter2hunter2", "z"]])
    rows = ["| k | v |", "| something | else **** |", "| other | text |"]
    block = Block(kind="table", text="\n".join(rows), table_id="t1", table=grid)
    done = assemble(ParseResult(blocks=(block,)))
    result = _chunk(done, done.text)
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
        # A quoted field with doubled quotes and a line break; the keyword on the record's
        # second line, so the text's own scan misses the token and the header context finds it.
        (
            [["k", "v"], [f'say "{TOKEN}"\nnext', "api_key"]],
            ['say "' + "*" * 24 + '"\nnext', "api_key"],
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
    result = chunk_table([block], '**,"**', WORDS, _settings(), mask=lambda t: t)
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
    result = chunk_table(blocks, text, WORDS, _settings(), mask=_real_mask)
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
        tables._masked(grid, done.blocks, done.text, lambda t: t, wide_columns=12)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 4 * 1024**2, peak


def test_a_record_read_many_ways_gives_up_early__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """A record of 2,000 empty fields whose text is all `*` can be read in as many ways as it
    has fields (each field plain, or quoted by two starred quotes). At most four readings are
    followed at once, so the work stays linear in the fields; past that the row has no place
    (its cells, empty, stay empty)."""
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
    stars = "*" * (2 * fields)
    block = Block(
        kind="table",
        text=stars,
        char_start=0,
        char_end=len(stars),
        table_id="t1",
        table=grid,
        native={"row_range": [1, 1]},
    )
    result = chunk_table([block], stars, WORDS, _settings(), mask=lambda t: t)
    assert all(c.text == "" for c in result.plan.grid.cells)
    assert calls[0] <= 2 * 4 * 2 * len(tables._CSV_DELIMITERS) + 16, calls[0]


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
