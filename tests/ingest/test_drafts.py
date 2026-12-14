"""Chunk drafts and the packing helpers every chunker shares (plan choice 8; spec 03 section 11).

The tests count with a fake tokenizer that counts whitespace-separated words, so sizes add up
by hand, and with the `chars4` counter where characters matter. No tokenizer file is read.
"""

from __future__ import annotations

import dataclasses
from dataclasses import fields
from pathlib import Path

import pytest

from retrellysrag.ingest.assemble import assemble
from retrellysrag.ingest.blocks import Block, ParseResult, Region
from retrellysrag.ingest.drafts import (
    FLAG_OVERSIZE,
    ChunkDraft,
    ChunkPlan,
    ChunkSettings,
    Links,
    Pack,
    PlacementDraft,
    TablePlan,
    Unit,
    links,
    native_of,
    occurrences,
    pack,
    placement_for,
    split_oversize,
)
from retrellysrag.ingest.sentences import split_sentences
from retrellysrag.model import data
from retrellysrag.model.ids import chunk_id, sha256_hex
from retrellysrag.models.sizing import SizingTokenizer, open_sizing_tokenizer


class Words:
    """A sizing tokenizer that counts whitespace-separated words."""

    tokenizer_id = "words"

    def count(self, text: str) -> int:
        return len(text.split())


WORDS = Words()


class Heavy:
    """A sizing tokenizer that counts 20 tokens per character."""

    tokenizer_id = "heavy"

    def count(self, text: str) -> int:
        return 20 * len(text)


def _chars4(tmp_path: Path) -> SizingTokenizer:
    return open_sizing_tokenizer("chars4", models_dir=tmp_path)


def _settings(**changes: object) -> ChunkSettings:
    base = dict(target=10, maximum=16, minimum=4, overlap=0, splitter="builtin")
    base.update(changes)
    return ChunkSettings(**base)  # type: ignore[arg-type]


def _paragraphs(sizes: list[int]) -> tuple[str, list[Unit]]:
    """A text of paragraphs of the given word counts, joined by a blank line, and one unit
    per paragraph."""
    paras = [" ".join(f"p{i}w{j}" for j in range(n)) for i, n in enumerate(sizes)]
    text = "\n\n".join(paras)
    units, at = [], 0
    for p in paras:
        units.append(Unit(at, at + len(p)))
        at += len(p) + 2
    return text, units


def _shape(packs: list[Pack]) -> list[tuple[int, int, int]]:
    return [(p.first, p.last, p.token_count) for p in packs]


def _check_packs(text: str, units: list[Unit], packs: list[Pack], s: ChunkSettings) -> None:
    for p in packs:
        assert p.token_count == WORDS.count(text[p.start : p.end])
        if FLAG_OVERSIZE in p.flags:
            assert p.first == p.last and units[p.first].indivisible
        else:
            assert p.token_count <= s.maximum
        if not p.split:
            assert (p.start, p.end) == (units[p.first].start, units[p.last].end)
    # In order, every unit covered, none twice (pieces of one split share their unit).
    assert [p.first for p in packs] == sorted(p.first for p in packs)
    covered = sorted({i for p in packs for i in range(p.first, p.last + 1)})
    assert covered == list(range(len(units)))


def test_packing_fills_to_target_never_past_maximum__ING_202() -> None:
    s = _settings()
    # 4 + 5 fill the target (adding 3 passes it); 3 then 9 cannot share; a 20-word unit is
    # over the maximum and is split into pieces packed to the target; 6 + 2 end the run.
    sentences = " ".join(f"S{k}a s{k}b s{k}c s{k}d s{k}e." for k in range(4))
    text, units = _paragraphs([4, 5, 3, 9, 0, 6, 2])
    text = text.replace("\n\n\n\n", f"\n\n{sentences}\n\n")
    start4 = text.index("S0a")
    units[4] = Unit(start4, start4 + len(sentences))
    for i in (5, 6):
        units[i] = Unit(units[i].start + len(sentences), units[i].end + len(sentences))
    packs = pack(text, units, WORDS, s)
    assert _shape(packs) == [(0, 1, 9), (2, 2, 3), (3, 3, 9), (4, 4, 10), (4, 4, 10), (5, 6, 8)]
    assert [p.split for p in packs] == [False, False, False, True, True, False]
    assert all(p.flags == () for p in packs)
    _check_packs(text, units, packs, s)
    # Filled: no pack could take the next unit without passing the target.
    for p, q in zip(packs, packs[1:], strict=False):
        if not p.split and not q.split:
            assert WORDS.count(text[p.start : units[p.last + 1].end]) > s.target

    # A unit over the target but within the maximum stands alone.
    text, units = _paragraphs([3, 14, 3, 5])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 3), (1, 1, 14), (2, 3, 8)]

    # An indivisible unit over the maximum is its own pack, flagged oversize (ING-202).
    text, units = _paragraphs([3, 20, 6])
    units[1] = dataclasses.replace(units[1], indivisible=True)
    packs = pack(text, units, WORDS, s)
    assert _shape(packs) == [(0, 0, 3), (1, 1, 20), (2, 2, 6)]
    assert [p.flags for p in packs] == [(), (FLAG_OVERSIZE,), ()]
    _check_packs(text, units, packs, s)

    # A final pack under the minimum merges into the one before when within the maximum
    # (step 7); not when the merge would pass the maximum.
    text, units = _paragraphs([9, 9, 2])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 9), (1, 2, 11)]
    text, units = _paragraphs([9, 15, 2])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 9), (1, 1, 15), (2, 2, 2)]
    # A pack under the minimum that is not the last one stays (only a final tail merges).
    text, units = _paragraphs([9, 3, 9, 9])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 9), (1, 1, 3), (2, 2, 9), (3, 3, 9)]
    # One pack alone has nothing to merge into; no unit gives no pack.
    text, units = _paragraphs([2])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 2)]
    assert pack("", [], WORDS, s) == []


def test_oversize_split_sentence_then_whitespace_then_characters__ING_202(tmp_path: Path) -> None:
    s = _settings()
    # A sentence over the maximum splits at whitespace into pieces packed to the target.
    text = " ".join(f"w{j}" for j in range(30)) + "."
    pieces = split_oversize(text, 0, len(text), WORDS, s, language=None)
    assert [p.token_count for p in pieces] == [10, 10, 10]
    assert all(text[p.start : p.end].strip() == text[p.start : p.end] for p in pieces)
    assert " ".join(text[p.start : p.end] for p in pieces) == text
    # A word over the maximum splits at characters (chars4: 16 tokens are 64 characters).
    c4 = _chars4(tmp_path)
    word = "x" * 200
    pieces = split_oversize(word, 0, len(word), c4, s, language=None)
    assert [p.end - p.start for p in pieces] == [40, 40, 40, 40, 40]
    assert all(p.token_count <= s.maximum and p.flags == () for p in pieces)
    # A single character that alone passes the maximum is a piece of its own, flagged.
    heavy = Heavy()
    pieces = split_oversize("abc", 0, 3, heavy, s, language=None)
    assert [(p.start, p.end, p.flags) for p in pieces] == [
        (0, 1, (FLAG_OVERSIZE,)),
        (1, 2, (FLAG_OVERSIZE,)),
        (2, 3, (FLAG_OVERSIZE,)),
    ]
    # Offsets are into the whole text, and the span's edges are trimmed.
    outer = "ab\n\n" + text + "\n\ncd"
    shifted = split_oversize(outer, 4, 4 + len(text), WORDS, s, language=None)
    assert [(p.start - 4, p.end - 4) for p in shifted] == [
        (p.start, p.end) for p in split_oversize(text, 0, len(text), WORDS, s, language=None)
    ]
    # Sentences are kept whole while they fit the target: 3 + 3 words, then 3 + 3, where words
    # packed to the target would cut the third sentence.
    text = "Aa bb cc. Dd ee ff. Gg hh ii. Jj kk ll."
    pieces = split_oversize(
        text, 0, len(text), WORDS, _settings(target=8, maximum=10), language=None
    )
    assert [text[p.start : p.end] for p in pieces] == ["Aa bb cc. Dd ee ff.", "Gg hh ii. Jj kk ll."]
    # The 20-word unit of the packing test splits at its sentences, five words each.
    sentences = " ".join(f"S{k}a s{k}b s{k}c s{k}d s{k}e." for k in range(4))
    pieces = split_oversize(sentences, 0, len(sentences), WORDS, s, language=None)
    assert [sentences[p.start : p.end] for p in pieces] == [
        "S0a s0b s0c s0d s0e. S1a s1b s1c s1d s1e.",
        "S2a s2b s2c s2d s2e. S3a s3b s3c s3d s3e.",
    ]


def _overlaps(text: str, tokens: SizingTokenizer, s: ChunkSettings) -> list[str]:
    """The text each piece of `text` repeats from the piece before, checked to be whole
    sentences (from a sentence's start to a sentence's end) and never the whole piece."""
    sentences = [_trim(text, a, b) for a, b in split_sentences(text, language=None)]
    starts, ends = {a for a, _ in sentences}, {b for _, b in sentences}
    pieces = split_oversize(text, 0, len(text), tokens, s, language=None)
    assert all(p.token_count <= s.maximum for p in pieces)
    assert pieces[0].start == 0 and pieces[-1].end == len(text)
    out = []
    for p, q in zip(pieces, pieces[1:], strict=False):
        assert q.start > p.start  # never the whole previous piece
        if q.start < p.end:
            assert q.start in starts and p.end in ends  # whole sentences only
            out.append(text[q.start : p.end])
    return out


def _trim(text: str, a: int, b: int) -> tuple[int, int]:
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return a, b


def test_overlap_bounded_by_setting__ING_200(tmp_path: Path) -> None:
    # Twelve sentences of three words; target 10, maximum 16.
    text = " ".join(f"A{k} b{k} c{k}." for k in range(12))
    assert _overlaps(text, WORDS, _settings(overlap=0)) == []
    assert _overlaps(text, WORDS, _settings(overlap=2)) == []  # no sentence fits 2 tokens
    three = _overlaps(text, WORDS, _settings(overlap=3))
    assert three and all(WORDS.count(o) == 3 for o in three)
    seven = _overlaps(text, WORDS, _settings(overlap=7))
    assert seven and all(WORDS.count(o) == 6 for o in seven)
    # A piece of one short sentence is never repeated whole.
    text = "Aa bb. Cc dd ee ff gg hh ii jj kk. Ll mm nn."
    assert _overlaps(text, WORDS, _settings(overlap=3)) == []
    # Overlap and the next sentence stay within the maximum: two 3-word sentences (6 tokens,
    # within the overlap of 7) do not repeat before a 14-word sentence.
    text = "Aa bb cc. Dd ee ff. Gg hh ii. " + " ".join(f"W{j}" for j in range(13)) + " end."
    assert _overlaps(text, WORDS, _settings(overlap=7)) == []
    # Only whole sentences repeat: the word `Bb`, all that fits of a sentence cut at a word
    # above the maximum, is not repeated (chars4).
    text = "Aaaa bbbb cccc. Bb " + "x" * 120
    assert _overlaps(text, _chars4(tmp_path), _settings(overlap=3)) == []
    # Overlap is inside oversize splits only: ordinary packing never repeats text.
    ptext, units = _paragraphs([4, 5, 3, 9, 6, 2])
    packs = pack(ptext, units, WORDS, _settings(overlap=7))
    assert all(q.start >= p.end for p, q in zip(packs, packs[1:], strict=False))


def _draft(text: str, start: int, **changes: object) -> ChunkDraft:
    base: dict[str, object] = dict(
        text=text,
        char_start=start,
        char_end=start + len(text),
        heading_path=("H",),
        block_type="paragraph",
        index_header=None,
        token_count=WORDS.count(text),
        placement=PlacementDraft(line_start=1, line_end=1),
        flags=(),
        section=0,
    )
    base.update(changes)
    return ChunkDraft(**base)  # type: ignore[arg-type]


def test_draft_fields_complete__ING_200() -> None:
    # The values ING-207 hashes, besides the tokenizer id, which the tokenizer carries.
    names = {f.name for f in fields(ChunkSettings)}
    assert {"target", "maximum", "minimum", "overlap", "splitter", "max_error_fraction"} <= names
    assert "wide_columns" in names

    # Every column of a chunk, its placement and its regions comes from a draft, except what
    # the hand-off computes: identities, order, links and the stored sequence numbers.
    computed = {
        "chunk_id", "source_id", "source_version_id", "text_sha256", "occurrence", "ordinal",
        "chunker_name", "chunker_version", "indexed", "chunk_seq", "parent_chunk_id",
        "prev_chunk_id", "next_chunk_id", "region_no",
    }  # fmt: skip
    from_draft = {f.name for f in fields(ChunkDraft)} | {f.name for f in fields(PlacementDraft)}
    for record in (data.Chunk, data.ChunkPlacement):
        assert {f.name for f in fields(record)} - computed - from_draft == set(), record
    region_names = {f.name for f in fields(Region)}
    assert {f.name for f in fields(data.ChunkRegion)} - computed - region_names == set()
    assert {"drafts", "tables"} <= {f.name for f in fields(ChunkPlan)}
    assert {"table_id", "grid", "summary"} <= {f.name for f in fields(TablePlan)}

    # Built as the hand-off builds it, every record passes the model's checks.
    region = Region(1, 1.0, 2.0, 3.0, 4.0, "top-left", "pt", 612.0, 792.0, 0, 3)
    placement = PlacementDraft(
        line_start=2, line_end=2, page_start=1, page_end=1, page_label="i", regions=(region,),
        native={"paragraph": 4},
    )  # fmt: skip
    drafts = (
        _draft("abc", 0, placement=placement, flags=(FLAG_OVERSIZE,)),
        _draft("abc", 5, section=1, heading_path=("H",)),
    )
    occ, lk = occurrences(drafts), links(drafts)
    ids = []
    for d, o in zip(drafts, occ, strict=True):
        ids.append(chunk_id("src_x", sha256_hex(d.text.encode()), d.heading_path, "1.0+0", o))
    assert ids[0] != ids[1]  # the same text under the same heading path: occurrence 0 and 1
    for n, (d, o, link) in enumerate(zip(drafts, occ, lk, strict=True)):
        data.Chunk(
            chunk_id=ids[n], source_id="src_x", text=d.text,
            text_sha256=sha256_hex(d.text.encode()), heading_path=d.heading_path, occurrence=o,
            block_type=d.block_type, index_header=d.index_header, chunker_name="structure",
            chunker_version="1.0+0", token_count=d.token_count,
        )  # fmt: skip
        p = d.placement
        data.ChunkPlacement(
            chunk_id=ids[n], source_version_id="sv_x", ordinal=n, char_start=d.char_start,
            char_end=d.char_end, line_start=p.line_start, line_end=p.line_end,
            page_start=p.page_start, page_end=p.page_end, page_label=p.page_label,
            table_id=p.table_id, figure_id=p.figure_id, cell_range=p.cell_range,
            symbol_path=p.symbol_path, byte_start=p.byte_start, byte_end=p.byte_end,
            native=native_of(d),
            parent_chunk_id=None if link.parent is None else ids[link.parent],
            prev_chunk_id=None if link.prev is None else ids[link.prev],
            next_chunk_id=None if link.next is None else ids[link.next],
        )  # fmt: skip
    assert native_of(drafts[0]) == {"paragraph": 4, "flags": [FLAG_OVERSIZE]}
    assert native_of(drafts[1]) is None
    assert native_of(_draft("a", 0, flags=("row_split",))) == {"flags": ["row_split"]}


def test_draft_and_settings_refuse_inconsistent_values__ING_200() -> None:
    with pytest.raises(ValueError, match="span"):
        _draft("abc", 0, char_end=4)
    with pytest.raises(ValueError, match="span"):
        _draft("", -1, char_end=-1)
    _draft("", 3)  # a figure chunk may have empty text
    for bad in (
        dict(target=20, maximum=16),  # the target passes the maximum
        dict(minimum=11),  # the minimum passes the target
        dict(target=0, minimum=0),  # no positive target (the overlap rule refuses it)
        dict(overlap=-1),
        dict(overlap=10),  # overlap as large as the target leaves no new text per piece
        dict(splitter="nltk"),
        dict(max_error_fraction=1.5),
        dict(wide_columns=0),
    ):
        with pytest.raises(ValueError):
            _settings(**bad)
    _settings(minimum=0)
    _settings(target=16, maximum=16, minimum=16, overlap=15, splitter="pysbd")


def test_occurrences_and_links_follow_the_emit_rule__ING_200() -> None:
    t = PlacementDraft(line_start=1, line_end=1, table_id="t1")
    drafts = (
        _draft("x", 0, section=0),  # 0: first of section 0
        _draft("x", 2, section=1),  # 1: same text and heading path: occurrence 1
        _draft("x", 4, section=1, heading_path=("G",)),  # 2: another heading path: 0
        _draft("r1", 6, section=1, block_type="table", placement=t),  # 3: first row group
        _draft("r2", 9, section=1, block_type="table", placement=t),  # 4
        _draft("r3", 12, section=1, block_type="table", placement=t),  # 5
        _draft("x", 15, section=2, heading_path=("H", "I")),  # 6: a longer path: 0
        _draft("x", 17, section=2),  # 7: third under ("H",)
    )
    assert occurrences(drafts) == (0, 1, 0, 0, 0, 0, 0, 2)
    parents = [lk.parent for lk in links(drafts)]
    assert parents == [None, None, 1, 1, 3, 3, None, 6]
    assert [lk.prev for lk in links(drafts)] == [None, 0, 1, 2, 3, 4, 5, 6]
    assert [lk.next for lk in links(drafts)] == [1, 2, 3, 4, 5, 6, 7, None]
    assert links(()) == ()
    assert links((drafts[0],)) == (Links(parent=None, prev=None, next=None),)


def test_placement_for_a_span__ING_200() -> None:
    region_a = Region(1, 0.0, 0.0, 9.0, 9.0, "top-left", "pt", 600.0, 800.0, 0, 8)
    region_b = Region(1, 0.0, 9.0, 9.0, 18.0, "top-left", "pt", 600.0, 800.0, 9, 17)
    region_c = Region(2, 1.0, 1.0, 5.0, 5.0, "top-left", "pt", 600.0, 800.0, None, None)
    assembled = assemble(
        ParseResult(
            blocks=(
                Block("heading", "Title", level=1, page_start=1, page_end=1, page_label="i"),
                Block(
                    "paragraph", "Line one\nline two", page_start=1, page_end=1,
                    page_label="i", regions=(region_a, region_b), native={"paragraph": 1},
                ),
                Block("paragraph", "Third", page_start=2, page_end=2, page_label="ii",
                      regions=(region_c,), native={"paragraph": 2}),
                Block("code", "def f():\n    pass", symbol_path="f", byte_start=40, byte_end=57),
            )
        )
    )  # fmt: skip
    text = assembled.text
    assert text == "Title\n\nLine one\nline two\n\nThird\n\ndef f():\n    pass"
    b1, b2 = assembled.blocks[1], assembled.blocks[2]
    p = placement_for(assembled, b1.char_start, b2.char_end)
    assert (p.line_start, p.line_end) == (3, 6)
    assert (p.page_start, p.page_end, p.page_label) == (1, 2, "i")
    # Box ranges move from the block's text to the extracted text; a box with no range keeps
    # none.
    assert [(r.char_start, r.char_end) for r in p.regions] == [(7, 15), (16, 24), (None, None)]
    assert [r.page for r in p.regions] == [1, 1, 2]
    assert p.native == {"paragraph": 1}
    assert (p.table_id, p.figure_id, p.symbol_path, p.byte_start, p.byte_end) == (None,) * 5
    # A piece of one block: its own lines, and only the boxes that cover part of it, clipped.
    start = text.index("line two")
    p = placement_for(assembled, start, start + 4)
    assert (p.line_start, p.line_end) == (4, 4)
    assert [(r.char_start, r.char_end) for r in p.regions] == [(16, 20)]
    # A whole code block keeps its symbol and byte range; a piece of it keeps only the symbol.
    code = assembled.blocks[3]
    p = placement_for(assembled, code.char_start, code.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("f", 40, 57)
    assert (p.line_start, p.line_end) == (8, 9)
    p = placement_for(assembled, code.char_start, code.char_start + 3)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("f", None, None)
    # Whole blocks of which only the last has a byte range give no byte range.
    p = placement_for(assembled, b2.char_start, code.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == (None, None, None)
    # The last line is the one holding the span's last character (here the blank line's `\n`).
    p = placement_for(assembled, 0, text.index("Line one"))
    assert (p.line_start, p.line_end) == (1, 2)
    assert (p.page_label, p.native, p.regions) == ("i", {}, ())
    p = placement_for(assembled, 0, len("Title"))
    assert (p.line_start, p.line_end) == (1, 1)
    # A figure with no text: the empty span at its place finds it; an empty text has no lines.
    figure = assemble(ParseResult(blocks=(Block("figure", "", figure_id="f1", page_start=3),)))
    p = placement_for(figure, 0, 0)
    assert (p.figure_id, p.page_start, p.page_end, p.line_start, p.line_end) == (
        "f1",
        3,
        3,
        None,
        None,
    )
    # Blocks of one table give its id; blocks of two tables or none give no id.
    tables = assemble(
        ParseResult(
            blocks=(
                Block("table", "| a |", table_id="t1"),
                Block("table", "| b |", table_id="t1"),
                Block("table", "| c |", table_id="t2"),
            )
        )
    )
    assert placement_for(tables, 0, 11).table_id == "t1"
    assert placement_for(tables, 0, len(tables.text)).table_id is None
