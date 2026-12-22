"""The parse child's answer bound (spec 03 ING-103; M1 P2 plan choice 4; U17-R1).

The child encodes its answer a piece at a time and counts the UTF-8 bytes as it goes: an answer
past `ANSWER_LIMIT_BYTES` is answered `ING_PARSE_FAILED`, cause `answer_too_large`, before the whole
string exists, so a small page whose blocks repeat a long heading cannot make the child build
hundreds of megabytes before the pool's memory limit ends it. These tests call the child's own
answer function in this process; no child is started. The tests at the end hold the budget's
give-back to the cost of what changed (U17-T1), its timing (U17-T4) and its sizes (U17-T3).
"""

from __future__ import annotations

import json
import random
import tracemalloc
from pathlib import Path

import pytest

from retrellysrag.ingest import blocks, parse_child, parse_pool
from retrellysrag.ingest.blocks import Block, ParseResult, to_json
from retrellysrag.ingest.formats import ParseOptions
from retrellysrag.ingest.parsers import parser_for

MIB = 1024 * 1024
TOO_LARGE = {
    "ok": False,
    "code": "ING_PARSE_FAILED",
    "exception": "RagError",
    "cause": "answer_too_large",
}


def _heading_page(tmp_path: Path) -> Path:
    """The re-review's probe (U17-R1): a 100,000-character `<h1>` and 4,000 tiny paragraphs,
    132 KB, whose answer repeats the heading in every block's path (about 402 MB of JSON)."""
    page = "<html><body><h1>" + "H" * 100_000 + "</h1>" + "<p>x</p>" * 4000 + "</body></html>"
    path = tmp_path / "page.html"
    path.write_text(page, encoding="utf-8")
    assert path.stat().st_size < 140_000
    return path


def _answer(
    format_id: str,
    path: Path,
    extra: dict[str, object] | None = None,
    **settings: object,
) -> bytes:
    body = parse_pool._encode_request(format_id, path, ParseOptions(settings=settings))
    return parse_child._answer(body, extra or {})  # type: ignore[arg-type]


def _traced_answer(format_id: str, path: Path, **settings: object) -> tuple[bytes, int]:
    tracemalloc.start()
    try:
        answer = _answer(format_id, path, **settings)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return answer, peak


def _rss_growth(format_id: str, path: Path, **settings: object) -> tuple[bytes, int]:
    """The answer and the most the process's resident set grew over it, sampled every 2 ms by a
    thread (tracemalloc does not see the C libraries' memory, nor would it see lists freed
    before a peak it missed)."""
    import threading

    import psutil

    me = psutil.Process()
    base = me.memory_info().rss
    top = [base]
    stop = threading.Event()

    def sample() -> None:
        while not stop.is_set():
            top[0] = max(top[0], me.memory_info().rss)
            stop.wait(0.002)

    sampler = threading.Thread(target=sample)
    sampler.start()
    try:
        answer = _answer(format_id, path, **settings)
    finally:
        stop.set()
        sampler.join()
    top[0] = max(top[0], me.memory_info().rss)
    return answer, top[0] - base


def _bounded(format_id: str, path: Path, limit: int, **settings: object) -> None:
    """The invariant of the owner's decision on U17-S1: the document fails `answer_too_large`,
    and the parse's memory stays within a small multiple of the output cap: traced (Python's
    allocations) under three times `limit`, the resident set's growth under four times it plus
    32 MiB (the C libraries' trees, which grow with the input)."""
    answer, grown = _rss_growth(format_id, path, **settings)  # first: no freed memory to reuse
    assert json.loads(answer) == TOO_LARGE
    assert grown < 4 * limit + 32 * MIB, f"RSS grew {grown / MIB:.0f} MiB"
    answer, peak = _traced_answer(format_id, path, **settings)
    assert json.loads(answer) == TOO_LARGE
    assert peak < 3 * limit, f"{peak / MIB:.0f} MiB traced, cap {limit / MIB:.0f} MiB"


def test_child_answer_past_the_limit_fails_before_it_is_built__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the bound lowered to 4 MiB, the probe page (an answer of about 402 MB) is answered
    `answer_too_large` and the child's traced peak stays far below the full answer; the parent
    reads that answer as the parse failure it names."""
    path = _heading_page(tmp_path)
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", 4 * MIB)
    answer, peak = _traced_answer("html", path)
    assert json.loads(answer) == TOO_LARGE
    assert peak < 32 * MIB, f"{peak / MIB:.0f} MiB traced to refuse a 4 MiB answer"
    assert parse_pool._decode_answer(answer) == ("ING_PARSE_FAILED", "RagError", "answer_too_large")


def test_child_answer_bound_is_the_pools_and_holds_memory_at_it__ING_103(tmp_path: Path) -> None:
    """At the real bound (64 MiB, the pool's `ANSWER_LIMIT_BYTES`) the probe page fails
    `answer_too_large` with a traced peak near the bound, not near the 402 MB answer."""
    assert parse_child.ANSWER_LIMIT_BYTES == parse_pool.ANSWER_LIMIT_BYTES == 64 * MIB
    assert "answer_too_large" in parse_child.CHILD_CAUSES
    answer, peak = _traced_answer("html", _heading_page(tmp_path))
    assert json.loads(answer) == TOO_LARGE
    assert peak < 128 * MIB, f"{peak / MIB:.0f} MiB traced to refuse a 64 MiB answer"


class _Fixed:
    """A test parser that returns one result with text outside ASCII (bytes differ from
    characters)."""

    name = "fixed"
    version = "1"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        blocks = tuple(
            Block(kind="paragraph", text=f"é😀 {n}", heading_path=("Überschrift",))
            for n in range(50)
        )
        return ParseResult(blocks=blocks, warnings=("w=1",))


def test_child_answer_at_the_limit_is_sent_and_one_byte_over_fails__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bound counts UTF-8 bytes of the frame body: an answer of exactly the bound is sent
    unchanged (the same bytes as a one-shot encoding), one byte over is `answer_too_large`."""
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    extra: dict[str, object] = {"test:fixed": _Fixed()}
    whole = _answer("test:fixed", path, extra)
    payload = json.loads(whole)
    assert payload["ok"] is True
    assert whole == json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    assert len(whole) > len(whole.decode("utf-8")) + 100  # many characters of several bytes
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", len(whole))
    assert _answer("test:fixed", path, extra) == whole
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", len(whole) - 1)
    assert json.loads(_answer("test:fixed", path, extra)) == TOO_LARGE


# --- the per-document output budget (owner, U17-S1) ---------------------------------------------


def _wide_header_csv(tmp_path: Path, fields: int, records: int) -> Path:
    """The re-review's probe (U17-S1): a header of `fields` one-letter names and `records`
    one-field records. Every record block carries the header's names (`native.columns`), so the
    answer is fields x records names for a file of 2 x (fields + records) bytes."""
    path = tmp_path / "wide.csv"
    path.write_text(",".join("a" * fields) + "\n" + "b\n" * records, encoding="utf-8")
    return path


def test_csv_tables_off_wide_header_is_bounded__ING_103__ING_131(tmp_path: Path) -> None:
    """U17-S1's exit test at the real bound: the 64 KB file with tables off (16,000 names, 16,000
    records: 4 GiB and 25 s at f56fc90) fails `answer_too_large` with the parse's memory a small
    multiple of the 64 MiB cap, because each record block is charged its output, column names
    included, as the parser makes it."""
    path = _wide_header_csv(tmp_path, 16_000, 16_000)
    assert path.stat().st_size == 64_000
    _bounded("csv", path, parse_child.ANSWER_LIMIT_BYTES, **{"ingest.special.tables": False})


def test_heading_path_repeats_are_charged_as_blocks_are_made__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long heading over many small blocks: each block is charged its heading path as it is
    made, so the parse stops near the cap (lowered to 4 MiB here) instead of building every
    block (about 20 MiB) and its JSON copy first (76 MiB traced at f56fc90). Markdown makes its
    blocks the same way and fails at once, but its library's tokens grow with the input (40,000
    paragraphs take 54 MiB before the first block; FB-U17c report, N1), so only its failure is
    checked here."""
    limit = 4 * MIB
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", limit)
    page = tmp_path / "page.html"
    page.write_text(
        "<html><body><h1>" + "H" * 100_000 + "</h1>" + "<p>x</p>" * 40_000 + "</body></html>",
        encoding="utf-8",
    )
    _bounded("html", page, limit)
    note = tmp_path / "note.md"
    note.write_text("# " + "H" * 100_000 + "\n\n" + "x\n\n" * 4_000, encoding="utf-8")
    assert json.loads(_answer("markdown", note)) == TOO_LARGE


def test_epub_member_name_repeats_are_charged_as_blocks_are_made__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An EPUB whose one chapter has a 30,000-character member name (`native.spine_item` on
    every block) and 40,000 short paragraphs fails near the cap (lowered to 4 MiB)."""
    from tests.support.epub_builder import Item, epub_bytes, xhtml

    limit = 4 * MIB
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", limit)
    name = "n" * 30_000 + ".xhtml"
    rng = random.Random(17)  # words that do not compress past SEC-092's ratio
    body = "".join(f"<p>{rng.getrandbits(32):08x}</p>" for _ in range(40_000))
    book = epub_bytes([Item("c1", name, xhtml(body))])
    path = tmp_path / "book.epub"
    path.write_bytes(book)
    assert path.stat().st_size < 600_000
    _bounded("epub", path, limit)


def test_csv_tables_on_dense_grid_is_charged_as_cells_are_made__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With tables on, a dense CSV of empty fields (300 columns of 20-character names, 300
    records) keeps its grid: each cell is charged as it is made and each record block its
    column names, so the parse stops near the cap (lowered to 4 MiB) instead of building 90,000
    cells and their JSON copies."""
    limit = 4 * MIB
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", limit)
    path = tmp_path / "dense.csv"
    header = ",".join(f"column-name-{i:08d}" for i in range(300))
    path.write_text(header + "\n" + ("," * 299 + "\n") * 300, encoding="utf-8")
    _bounded("csv", path, limit)


def test_control_characters_are_counted_escaped_before_they_are_built__ING_103(
    tmp_path: Path,
) -> None:
    """U17-S4: a text file of 9.5 MiB of `\\x01` escapes to six times that. It fails
    `answer_too_large` with a traced peak under 96 MiB (191 MiB at f56fc90, where each
    escaped string was built before it was counted)."""
    path = tmp_path / "controls.txt"
    path.write_bytes(b"\x01" * (19 * MIB // 2))
    answer, peak = _traced_answer("text", path)
    assert json.loads(answer) == TOO_LARGE
    assert peak < 96 * MIB, f"{peak / MIB:.0f} MiB traced"


class _Prebuilt:
    """A test parser that returns a result made before the parse (so outside the budget): only
    the final encoding can bound it."""

    name = "prebuilt"
    version = "1"

    def __init__(self, result: ParseResult) -> None:
        self.result = result

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        return self.result


def test_encoder_counts_an_escaped_string_before_building_it__ING_103(tmp_path: Path) -> None:
    """The final encoding counts each piece's escaped size before it builds it: a result made
    outside the budget whose text, or whose one block's text, is 12 MiB of `\\x01` (72 MiB
    escaped) is refused with almost nothing traced; the escaped string never exists."""
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    controls = "\x01" * (12 * MIB)
    for result in (
        ParseResult(blocks=(), text=controls),
        ParseResult(blocks=(Block(kind="paragraph", text=controls),)),
    ):
        extra: dict[str, object] = {"test:prebuilt": _Prebuilt(result)}
        tracemalloc.start()
        try:
            answer = _answer("test:prebuilt", path, extra)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert json.loads(answer) == TOO_LARGE
        assert peak < 8 * MIB, f"{peak / MIB:.0f} MiB traced"


def _samples() -> list[tuple[str, bytes]]:
    """One small document of each kind the parsers read, with the fields that repeat (headings,
    tables, hidden text, front matter, member names, regions), escapes and text outside ASCII."""
    import io

    from tests.support.epub_builder import Item, epub_bytes, xhtml
    from tests.support.pdf_builder import Page, Text, build_pdf

    accents = 'é "quoted" \\ back\tslash \x01 \u2028 😀'
    printable = accents.replace("\x01", "")  # XML and Word refuse a control character
    html = (
        "<html><head><title>T</title><meta name='date' content='2024-01-02'></head><body>"
        f"<h1>Head {accents}</h1><p>one</p><h2>Sub</h2><ul><li>a</li><li>b</li></ul>"
        "<table><tr><th>k</th><th>v|w</th></tr><tr><td colspan=2>wide</td></tr></table>"
        "<p style='display:none'>hidden</p><pre class='language-py'>x = 1</pre></body></html>"
    )
    markdown = (
        f"---\ntitle: Note\ndate: 2024-01-02\n---\n# Head {accents}\n\npara\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n```py\nx = 1\n```\n"
    )
    docx = io.BytesIO()
    import docx as python_docx

    document = python_docx.Document()
    document.add_heading(f"Head {printable}", level=1)
    document.add_paragraph("body text")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(1, 1).text = "k", "v"
    document.save(docx)
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["name", "qty"])
    sheet.append(["apple", 3])
    xlsx = io.BytesIO()
    book.save(xlsx)
    pdf = build_pdf([Page(texts=[Text(72, 700, 12, "Hello PDF"), Text(72, 680, 12, "line")])])
    return [
        ("text", f"alpha {accents}\n\nbeta\n".encode()),
        ("html", html.encode()),
        ("markdown", markdown.encode()),
        ("csv", f"name,qty\napple,3\n{printable},4\n".encode()),
        ("json", json.dumps({"a": [1, 2.5, None, True], "b": accents, "n": 10**30}).encode()),
        ("yaml", b"a: 1\nb: [x, y]\nc: {d: 2.5e-10}\n"),
        ("xml", f"<root><t>{printable}</t><t>two</t></root>".encode()),
        ("rtf", b"{\\rtf1 Shown {\\v hidden} text\\par Second\\par}"),
        (
            "epub",
            epub_bytes([Item("c1", "chapter one.xhtml", xhtml(f"<h1>C {printable}</h1><p>x</p>"))]),
        ),
        ("code:python", b"import os\n\n\ndef f(x):\n    return x\n\n\nclass A:\n    pass\n"),
        ("docx", docx.getvalue()),
        ("xlsx", xlsx.getvalue()),
        ("pdf", pdf),
    ]


def _old_encoding(result: ParseResult) -> bytes:
    """The answer as FB-U17b sent it: `to_json`, then one `json.dumps`."""
    payload = {"ok": True, "result": to_json(result)}
    return json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")


def test_answer_under_the_cap_is_byte_identical_to_the_old_encoding__ING_103(
    tmp_path: Path,
) -> None:
    """A success under the cap is sent byte for byte as before (one `json.dumps` of `to_json`),
    for a document of every parser and for results with every field set; and while the parse
    runs, the budget's count of what is alive equals the result's encoded size, so nothing is
    charged twice (a block replaced, a table taken into its block) and nothing is left out."""
    for format_id, data in _samples():
        path = tmp_path / f"doc-{format_id.replace(':', '-')}"
        path.write_bytes(data)
        options = ParseOptions()
        with blocks.output_budget(64 * MIB) as budget:
            result = parser_for(format_id, options).parse(data, options)
            assert budget.used == blocks.json_size(result), format_id
        expected = _old_encoding(result)
        assert blocks.json_size(result) == len(expected) - len(_WRAPPER), format_id
        assert _answer(format_id, path) == expected, format_id
    for seed in range(60):
        result = _random_result(seed)
        extra: dict[str, object] = {"test:prebuilt": _Prebuilt(result)}
        path = tmp_path / "any.bin"
        path.write_bytes(b"x")
        expected = _old_encoding(result)
        assert blocks.json_size(result) == len(expected) - len(_WRAPPER), seed
        assert _answer("test:prebuilt", path, extra) == expected, seed


_WRAPPER = b'{"ok": true, "result": }'


def _random_text(rng: random.Random) -> str:
    alphabet = 'aZ09 "\\/\x00\x01\x08\x09\x0a\x0c\x0d\x1f\x7féü€\u2028\ufffd😀'
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 12)))


def _random_value(rng: random.Random, depth: int = 0) -> object:
    pick = rng.randint(0, 9 if depth < 3 else 6)
    if pick == 0:
        return None
    if pick == 1:
        return rng.choice([True, False])
    if pick == 2:
        return rng.choice([0, -1, 7, 10**18, -(10**40), 2**64])
    if pick == 3:
        return rng.choice([0.0, -0.0, 1.5, 5e-324, 1e16, -2.5e-8, 1e300, 0.1])
    if pick in (4, 5, 6):
        return _random_text(rng)
    if pick in (7, 8):
        items = [_random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))]
        return tuple(items) if rng.random() < 0.3 else items
    return {_random_text(rng): _random_value(rng, depth + 1) for _ in range(rng.randint(0, 4))}


def _random_result(seed: int) -> ParseResult:
    from retrellysrag.ingest.blocks import Figure, RawDate, Region, TableCell, TableGrid

    rng = random.Random(seed)
    made: list[Block] = []
    for n in range(rng.randint(0, 6)):
        grid = None
        if rng.random() < 0.3:
            cells = tuple(
                TableCell(r, c, _random_text(rng), 1, 1, r == 0, (0.0, 1.5, 2.0, 3.25))
                for r in range(2)
                for c in range(2)
            )
            grid = TableGrid(2, 2, 1, cells, rng.choice([None, _random_text(rng)]))
        made.append(
            Block(
                kind=rng.choice(blocks.BLOCK_KINDS),  # type: ignore[arg-type]
                text=_random_text(rng),
                level=rng.choice([None, 1, 6]),
                heading_path=rng.choice([None, (), (_random_text(rng), _random_text(rng))]),
                page_start=rng.choice([None, 1, 12345]),
                regions=tuple(
                    Region(1, 0.5, 1.0, 2.0, 1e-7, "top-left", "pt", 612.0, None, 0, 3)
                    for _ in range(rng.randint(0, 2))
                ),
                char_start=rng.choice([None, 0, 99]),
                table_id=f"t{n}" if grid else None,
                table=grid,
                figure=rng.choice([None, Figure(_random_text(rng), None, 2, (1.0, 2.0, 3.0, 4.0))]),
                native={_random_text(rng): _random_value(rng) for _ in range(rng.randint(0, 3))},
                ocr_confidence=rng.choice([None, 0.875]),
            )
        )
    return ParseResult(
        blocks=tuple(made),
        text=rng.choice([None, _random_text(rng)]),
        title=_random_text(rng),
        date_candidates=(RawDate("embedded_created", _random_text(rng), "meta:date"),),
        page_count=rng.choice([None, 3]),
        properties={"keywords": _random_value(rng), "n": [1, 2.0]},
        capabilities=frozenset(rng.sample(sorted(blocks.CAPABILITY_NAMES), 2)),
        warnings=(_random_text(rng),),
        parse_status=rng.choice(blocks.PARSE_STATUSES),  # type: ignore[arg-type]
    )


def test_answer_that_is_not_json_fails_as_before__ING_103(tmp_path: Path) -> None:
    """A result the old encoding refused is refused the same way, with the same exception type:
    a float that is not finite, a key that is not text, a value of another type, an integer of
    more digits than Python writes, a lone surrogate."""
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    bad: list[object] = [float("nan"), {1: "x"}, {"s": {1, 2}}, 10**5000, "\ud800"]
    for value in bad:
        result = ParseResult(blocks=(Block(kind="paragraph", text="t", native={"v": value}),))
        try:
            _old_encoding(result)
        except Exception as exc:
            expected = type(exc).__name__
        else:
            raise AssertionError(f"the old encoding took {value!r}")
        extra: dict[str, object] = {"test:prebuilt": _Prebuilt(result)}
        answer = json.loads(_answer("test:prebuilt", path, extra))
        assert answer == {
            "ok": False,
            "code": "ING_PARSE_FAILED",
            "exception": expected,
            "cause": "exception",
        }, value


class _Discarding:
    """Makes `count` blocks of 1 MiB of text one after another, keeping only the last."""

    name = "discarding"
    version = "1"

    def __init__(self, count: int) -> None:
        self.count = count

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        kept = None
        for n in range(self.count):
            kept = Block(kind="paragraph", text=str(n % 10) * MIB)
        return ParseResult(blocks=(kept,) if kept else ())


def test_budget_counts_what_the_parser_keeps_not_what_it_dropped__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A block the parser makes and drops gives its charge back: 64 blocks of 1 MiB made one
    after another under a 4 MiB cap give a 1 MiB answer, while 5 kept at once fail."""
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", 4 * MIB)
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    answer = json.loads(_answer("test:d", path, {"test:d": _Discarding(64)}))
    assert answer["ok"] is True and len(answer["result"]["blocks"]) == 1

    class _Keeping(_Discarding):
        def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
            made = tuple(Block(kind="paragraph", text="k" * MIB) for _ in range(self.count))
            return ParseResult(blocks=made)

    assert json.loads(_answer("test:k", path, {"test:k": _Keeping(5)})) == TOO_LARGE


class _Swallowing:
    """Makes a small result first, then catches every error while it makes large blocks, drops
    them and returns the small result."""

    name = "swallowing"
    version = "1"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        small = ParseResult(blocks=(Block(kind="paragraph", text="small"),))
        kept = []
        for _ in range(8):
            try:
                kept.append(Block(kind="paragraph", text="s" * MIB))
            except Exception:
                kept.clear()
        return small


def test_budget_failure_holds_when_a_parser_swallows_it__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The request fails `answer_too_large` even when the parser caught the error and returned a
    result it made before; and once a budget is passed, every later object fails too, even
    after the parser dropped what it held."""
    from retrellysrag.model.errors import RagError

    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", 4 * MIB)
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    assert json.loads(_answer("test:s", path, {"test:s": _Swallowing()})) == TOO_LARGE
    with blocks.output_budget(2 * MIB) as budget:
        held = [Block(kind="paragraph", text="h" * MIB)]
        with pytest.raises(RagError):
            held.append(Block(kind="paragraph", text="h" * MIB))
        held.clear()
        assert budget.used < MIB
        with pytest.raises(RagError) as caught:
            Block(kind="paragraph", text="tiny")
        assert caught.value.detail == {"cause": "answer_too_large"}


def test_superseded_block_is_not_charged_twice__ING_103() -> None:
    """`superseded` gives back the old block's charge before the new one is made, so a parser
    that sets a field of a large block (HTML's `native`, RTF's flags) stays within the cap; a
    plain `replace` while the old block is alive holds both."""
    import dataclasses

    from retrellysrag.model.errors import RagError

    with blocks.output_budget(3 * MIB) as budget:
        block = Block(kind="paragraph", text="b" * (2 * MIB))
        newer = blocks.superseded(block, native={"flags": ["x"]})
        assert budget.used == blocks.json_size(newer)
        del block
        assert budget.used == blocks.json_size(newer)
        with pytest.raises(RagError) as caught:
            dataclasses.replace(newer, native={})
        assert caught.value.detail == {"cause": "answer_too_large"}
        assert budget.tripped


def test_shared_parts_are_charged_once_for_each_place_they_appear__ING_103() -> None:
    """A part taken into its first block is charged with it; the same part in a second live
    block is charged again (the answer writes it twice); the same heading path on every block
    is charged on every block."""
    from retrellysrag.ingest.blocks import TableCell, TableGrid

    with blocks.output_budget(64 * MIB) as budget:
        cells = tuple(TableCell(0, c, "x" * 1000) for c in range(10))
        grid = TableGrid(rows=1, columns=10, header_rows=0, cells=cells)
        assert budget.used == blocks.json_size(grid)
        first = Block(kind="table", text="t", table=grid)
        assert budget.used == blocks.json_size(first)
        second = Block(kind="table", text="t", table=grid)
        assert budget.used == blocks.json_size(first) + blocks.json_size(second)
        path = ("h" * 10_000,)
        heads = [Block(kind="paragraph", text="p", heading_path=path) for _ in range(5)]
        assert budget.used == 2 * blocks.json_size(first) + 5 * blocks.json_size(heads[0])
        assert blocks.json_size(heads[0]) > 10_000


# --- U17-T1, T3 and T4: the cost and the timing of the give-back -------------------------------


def _spy_walks(monkeypatch: pytest.MonkeyPatch) -> tuple[list[str], list[int]]:
    """Record each object of the block model the budget measures (its type name) and the length
    of each text it measures."""
    walked: list[str] = []
    texts: list[int] = []
    object_size, text_size = blocks._object_size, blocks._text_size

    def spy_object(obj: object, pending: object, taken: object) -> int:
        walked.append(type(obj).__name__)
        return object_size(obj, pending, taken)  # type: ignore[arg-type]

    def spy_text(text: str) -> int:
        texts.append(len(text))
        return text_size(text)

    monkeypatch.setattr(blocks, "_object_size", spy_object)
    monkeypatch.setattr(blocks, "_text_size", spy_text)
    return walked, texts


def test_superseded_charges_only_the_change__ING_103(monkeypatch: pytest.MonkeyPatch) -> None:
    """U17-T1: `superseded` of a block still charged on its own charges the old charge, less the
    changed fields' old sizes, plus their new sizes. The fields it keeps (a table's cells, a long
    text) are the same objects and are not measured again, and the count stays exact; a part
    still charged on its own in a changed field is taken in once. A block made outside the
    budget is charged in full."""
    from retrellysrag.ingest.blocks import TableCell, TableGrid

    with blocks.output_budget(64 * MIB) as budget:
        cells = tuple(TableCell(r, 0, "c" * 100) for r in range(1000))
        grid = TableGrid(rows=1000, columns=1, header_rows=0, cells=cells)
        block = Block(kind="table", text="t" * MIB, table=grid)
        del cells, grid
        walked, texts = _spy_walks(monkeypatch)
        newer = blocks.superseded(block, native={"flags": ["x"]})
        del block
        assert walked == [] and all(n < 100 for n in texts), (walked[:3], texts[:3])
        monkeypatch.undo()
        assert budget.used == blocks.json_size(newer)
        walked, texts = _spy_walks(monkeypatch)
        newest = blocks.superseded(newer, text="u" * 10)
        del newer
        assert walked == [] and texts.count(MIB) <= 1, (walked[:3], texts)  # the old text, once
        monkeypatch.undo()
        assert budget.used == blocks.json_size(newest)
        cell = TableCell(0, 0, "z" * 1000)
        swapped = blocks.superseded(newest, table=TableGrid(1, 1, 0, (cell,)))
        del newest, cell
        assert budget.used == blocks.json_size(swapped)
    outside = Block(kind="paragraph", text="o" * 1000)
    with blocks.output_budget(64 * MIB) as budget:
        inside = blocks.superseded(outside, native={"k": "v"})
        assert budget.used == blocks.json_size(inside)


def test_superseded_gives_the_old_charge_back_after_the_replacement_exists__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U17-T4: while the replacement is being made the old block is still counted, so the count
    never falls below what is alive; once it exists, the old charge is given back."""
    seen: list[int] = []
    real = blocks.replace

    with blocks.output_budget(64 * MIB) as budget:

        def spy(obj: object, **changes: object) -> object:
            seen.append(budget.used)
            return real(obj, **changes)  # type: ignore[type-var]

        block = Block(kind="paragraph", text="b" * MIB)
        before = budget.used
        monkeypatch.setattr(blocks, "replace", spy)
        newer = blocks.superseded(block, native={"flags": ["x"]})
        assert seen == [before]
        del block
        assert budget.used == blocks.json_size(newer)


class _DroppingParts:
    """Makes `count` table cells, then `count` regions, of 1 MiB each, one after another, and
    drops each before the next; returns a small result."""

    name = "dropping-parts"
    version = "1"

    def __init__(self, count: int) -> None:
        self.count = count

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        from retrellysrag.ingest.blocks import Region, TableCell

        for n in range(self.count):
            TableCell(0, n, "c" * MIB)
        for n in range(self.count):
            Region(n, 0.0, 0.0, 1.0, 1.0, "r" * MIB, "pt")
        return ParseResult(blocks=(Block(kind="paragraph", text="small"),))


def test_dropped_cells_and_regions_give_their_charge_back__ING_103(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U17-T3: a table cell or a region made and dropped before anything takes it in (HTML drops
    the cells of a table that holds only hidden content) gives its charge back, so 16 of each,
    1 MiB apiece, made one after another under a 4 MiB cap still give a small answer."""
    monkeypatch.setattr(parse_child, "ANSWER_LIMIT_BYTES", 4 * MIB)
    path = tmp_path / "any.bin"
    path.write_bytes(b"x")
    answer = json.loads(_answer("test:p", path, {"test:p": _DroppingParts(16)}))
    assert answer["ok"] is True, answer


def test_long_text_outside_ascii_is_counted_in_bytes__ING_103() -> None:
    """U17-T3: a text of more than a slice (1 MiB characters) outside ASCII is counted in its
    UTF-8 bytes, not its characters: its size is the encoder's exactly, and a block of 1.5
    million emoji (6 MiB) fails a 4 MiB budget before it is made."""
    from retrellysrag.model.errors import RagError

    for text in ("é" * 1_500_000, "😀" * 1_500_000, "a" + "é" * 1_200_000 + '"\x01'):
        result = ParseResult(blocks=(Block(kind="paragraph", text=text),), text=text)
        assert blocks.json_size(result) == len(_old_encoding(result)) - len(_WRAPPER)
    with blocks.output_budget(4 * MIB), pytest.raises(RagError) as caught:
        Block(kind="paragraph", text="😀" * 1_500_000)
    assert caught.value.detail == {"cause": "answer_too_large"}


def _hidden_after(big: str, hidden: int) -> bytes:
    return ("<html><body>" + big + "<p><b hidden>x</b></p>" * hidden + "</body></html>").encode()


@pytest.mark.slow
def test_html_hidden_regions_after_a_large_table_cost_linear_time__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U17-T1: the re-review's 2.3 MiB probe, a table of 50,000 rows of 4 cells and then 400
    paragraphs that hold only hidden content, parses with each of its 200,000 cells measured
    once. Before the fix every hidden paragraph superseded the table block again and measured
    all of it (119 s). A paragraph of a million characters is likewise measured as often after
    200 hidden paragraphs as after one."""
    table = "<table>" + "<tr><td>a</td><td>b</td><td>c</td><td>d</td></tr>" * 50_000 + "</table>"
    page = _hidden_after(table, 400)
    assert 2 * MIB < len(page) < 3 * MIB
    walked, texts = _spy_walks(monkeypatch)
    cells = [0]
    object_size = blocks._object_size

    def counting(obj: object, pending: object, taken: object) -> int:
        if type(obj).__name__ == "TableCell":
            cells[0] += 1
            if cells[0] > 200_000:
                raise AssertionError("a table cell was measured twice")
        return object_size(obj, pending, taken)  # type: ignore[arg-type]

    monkeypatch.setattr(blocks, "_object_size", counting)
    result = parse_child.run_request("html", page, ParseOptions(), {})
    assert cells[0] == 200_000
    assert result.blocks[0].native.get("flags") == ["hidden_text_dropped"]
    monkeypatch.undo()
    counts = []
    for hidden in (1, 200):
        walked, texts = _spy_walks(monkeypatch)
        result = parse_child.run_request(
            "html", _hidden_after("<p>" + "w" * MIB + "</p>", hidden), ParseOptions(), {}
        )
        monkeypatch.undo()
        assert result.blocks[0].native.get("flags") == ["hidden_text_dropped"]
        counts.append(texts.count(MIB))
    assert counts[0] == counts[1], counts


def test_office_hidden_paragraphs_after_a_long_one_cost_linear_time__ING_103(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """U17-T1, through `blocks.superseded` alone (the Office parser is not changed): a Word
    paragraph of a million characters, then paragraphs that hold only hidden runs; the long
    paragraph is measured as often after 100 hidden paragraphs as after one."""
    from tests.support import office_builder as ob

    long = "".join(random.Random(7).choices("abcdefghijklmnopqrstuvwxyz ", k=MIB))
    counts = []
    for hidden in (1, 100):

        def fill(doc: object, hidden: int = hidden) -> None:
            doc.add_paragraph(long)  # type: ignore[attr-defined]
            for _ in range(hidden):
                doc.add_paragraph().add_run("x").font.hidden = True  # type: ignore[attr-defined]

        data = ob.docx_bytes(fill)
        walked, texts = _spy_walks(monkeypatch)
        result = parse_child.run_request("docx", data, ParseOptions(), {})
        monkeypatch.undo()
        assert result.blocks[0].native.get("flags") == ["hidden_text_dropped"]
        counts.append(texts.count(MIB))
    assert counts[0] == counts[1], counts


def test_superseded_refuses_a_change_past_the_limit__ING_103() -> None:
    """U17-Y2: a replacement whose changed fields would pass the budget is not made: `superseded`
    raises `answer_too_large` before it builds it, nothing is charged, the old block keeps its
    charge and the budget stays passed."""
    from retrellysrag.model.errors import RagError

    with blocks.output_budget(2 * MIB) as budget:
        block = Block(kind="paragraph", text="b" * 1000)
        before = budget.used
        with pytest.raises(RagError) as caught:
            blocks.superseded(block, text="t" * (3 * MIB))
        assert caught.value.detail == {"cause": "answer_too_large"}
        assert budget.used == before == blocks.json_size(block)
        assert budget.tripped


def test_superseded_refuses_once_the_budget_is_passed__ING_103() -> None:
    """U17-Y2: once a charge has passed the budget, `superseded` refuses even a change that
    would fit, so a parser that catches `answer_too_large` cannot go on replacing blocks (the
    replacement's own charge is the one `superseded` makes, so this check is the only one)."""
    from retrellysrag.model.errors import RagError

    with blocks.output_budget(2 * MIB) as budget:
        block = Block(kind="paragraph", text="small")
        with pytest.raises(RagError):
            Block(kind="paragraph", text="x" * (3 * MIB))
        assert budget.tripped
        with pytest.raises(RagError) as caught:
            blocks.superseded(block, native={"flags": ["x"]})
        assert caught.value.detail == {"cause": "answer_too_large"}
