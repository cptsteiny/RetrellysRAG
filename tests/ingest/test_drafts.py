"""Chunk drafts and the packing helpers every chunker shares (plan choice 8; spec 03 section 11).

The tests count with a fake tokenizer that counts whitespace-separated words, so sizes add up
by hand, and with the `chars4` counter where characters matter. No tokenizer file is read.
"""

from __future__ import annotations

import dataclasses
import re
from array import array
from dataclasses import fields
from pathlib import Path

import pytest

import retrellysrag.ingest.drafts as drafts_module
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
    PlacementIndex,
    SplitterChoice,
    TablePlan,
    Unit,
    effective_splitter,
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


class Letters:
    """A sizing tokenizer that counts characters other than whitespace."""

    tokenizer_id = "letters"

    def count(self, text: str) -> int:
        return sum(len(w) for w in text.split())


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
    pieces = split_oversize(text, 0, len(text), WORDS, s)
    assert [p.token_count for p in pieces] == [10, 10, 10]
    assert all(text[p.start : p.end].strip() == text[p.start : p.end] for p in pieces)
    assert " ".join(text[p.start : p.end] for p in pieces) == text
    # A word over the maximum splits at characters (chars4: 16 tokens are 64 characters).
    c4 = _chars4(tmp_path)
    word = "x" * 200
    pieces = split_oversize(word, 0, len(word), c4, s)
    assert [p.end - p.start for p in pieces] == [40, 40, 40, 40, 40]
    assert all(p.token_count <= s.maximum and p.flags == () for p in pieces)
    # A single character that alone passes the maximum is a piece of its own, flagged.
    heavy = Heavy()
    pieces = split_oversize("abc", 0, 3, heavy, s)
    assert [(p.start, p.end, p.flags) for p in pieces] == [
        (0, 1, (FLAG_OVERSIZE,)),
        (1, 2, (FLAG_OVERSIZE,)),
        (2, 3, (FLAG_OVERSIZE,)),
    ]
    # Offsets are into the whole text, and the span's edges are trimmed.
    outer = "ab\n\n" + text + "\n\ncd"
    shifted = split_oversize(outer, 4, 4 + len(text), WORDS, s)
    assert [(p.start - 4, p.end - 4) for p in shifted] == [
        (p.start, p.end) for p in split_oversize(text, 0, len(text), WORDS, s)
    ]
    # Sentences are kept whole while they fit the target: 3 + 3 words, then 3 + 3, where words
    # packed to the target would cut the third sentence.
    text = "Aa bb cc. Dd ee ff. Gg hh ii. Jj kk ll."
    pieces = split_oversize(text, 0, len(text), WORDS, _settings(target=8, maximum=10))
    assert [text[p.start : p.end] for p in pieces] == ["Aa bb cc. Dd ee ff.", "Gg hh ii. Jj kk ll."]
    # The 20-word unit of the packing test splits at its sentences, five words each.
    sentences = " ".join(f"S{k}a s{k}b s{k}c s{k}d s{k}e." for k in range(4))
    pieces = split_oversize(sentences, 0, len(sentences), WORDS, s)
    assert [sentences[p.start : p.end] for p in pieces] == [
        "S0a s0b s0c s0d s0e. S1a s1b s1c s1d s1e.",
        "S2a s2b s2c s2d s2e. S3a s3b s3c s3d s3e.",
    ]


def _overlaps(text: str, tokens: SizingTokenizer, s: ChunkSettings) -> list[str]:
    """The text each piece of `text` repeats from the piece before, checked to be whole
    sentences (from a sentence's start to a sentence's end) and never the whole piece."""
    sentences = [_trim(text, a, b) for a, b in split_sentences(text)]
    starts, ends = {a for a, _ in sentences}, {b for _, b in sentences}
    pieces = split_oversize(text, 0, len(text), tokens, s)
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
    _settings(target=16, maximum=16, minimum=16, overlap=15)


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
    index = PlacementIndex(assembled)
    b1, b2 = assembled.blocks[1], assembled.blocks[2]
    p = placement_for(index, b1.char_start, b2.char_end)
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
    p = placement_for(index, start, start + 4)
    assert (p.line_start, p.line_end) == (4, 4)
    assert [(r.char_start, r.char_end) for r in p.regions] == [(16, 20)]
    # A whole code block keeps its symbol and byte range; a piece of it keeps the symbol and
    # gets the bytes of its own characters (ING-242).
    code = assembled.blocks[3]
    p = placement_for(index, code.char_start, code.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("f", 40, 57)
    assert (p.line_start, p.line_end) == (8, 9)
    p = placement_for(index, code.char_start, code.char_start + 3)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("f", 40, 43)
    # Whole blocks of which only the last has a byte range give no byte range.
    p = placement_for(index, b2.char_start, code.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == (None, None, None)
    # The last line is the one holding the span's last character (here the blank line's `\n`).
    p = placement_for(index, 0, text.index("Line one"))
    assert (p.line_start, p.line_end) == (1, 2)
    assert (p.page_label, p.native, p.regions) == ("i", {}, ())
    p = placement_for(index, 0, len("Title"))
    assert (p.line_start, p.line_end) == (1, 1)
    # A figure with no text: the empty span at its place finds it; an empty text has no lines.
    figure = assemble(ParseResult(blocks=(Block("figure", "", figure_id="f1", page_start=3),)))
    p = placement_for(PlacementIndex(figure), 0, 0)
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
    assert placement_for(PlacementIndex(tables), 0, 11).table_id == "t1"
    assert placement_for(PlacementIndex(tables), 0, len(tables.text)).table_id is None


# --- FB-U14 -------------------------------------------------------------------------------------


def test_packing_bounds_are_inclusive__ING_202() -> None:
    """Each size rule at its exact bound (steps 5, 6 and 7; U14-F2): target 10, maximum 16,
    minimum 4."""
    s = _settings()
    # Step 5: units that land exactly on the target share a pack.
    text, units = _paragraphs([4, 6])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 1, 10)]
    # Step 6: a unit of exactly the maximum is not above it, so it stays whole, unsplit.
    text = "Aa bb cc dd. Ee ff gg hh. Ii jj kk ll. Mm nn oo pp."
    packs = pack(text, [Unit(0, len(text))], WORDS, s)
    assert [(p.start, p.end, p.token_count, p.split) for p in packs] == [(0, len(text), 16, False)]
    # Step 7, per run (CH-097): a run of exactly two packs merges its small tail.
    text, units = _paragraphs([9, 2])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 1, 11)]
    # A tail of exactly the minimum is not below it and stays.
    text, units = _paragraphs([9, 4])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 9), (1, 1, 4)]
    # A merge that lands exactly on the maximum is within it and happens.
    text, units = _paragraphs([13, 3])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 1, 16)]
    text, units = _paragraphs([14, 3])
    assert _shape(pack(text, units, WORDS, s)) == [(0, 0, 14), (1, 1, 3)]


def test_tail_merged_into_a_split_piece_keeps_split__ING_200() -> None:
    # A 20-word unit splits into two pieces of 10; the 2-word tail merges into the second piece,
    # whose start is the piece's, not its unit's, so the merged pack is still `split`.
    s = _settings()
    sentences = " ".join(f"S{k}a s{k}b s{k}c s{k}d s{k}e." for k in range(4))
    text = sentences + "\n\nt0 t1"
    units = [Unit(0, len(sentences)), Unit(len(sentences) + 2, len(text))]
    packs = pack(text, units, WORDS, s)
    assert _shape(packs) == [(0, 0, 10), (0, 1, 12)]
    assert [p.split for p in packs] == [True, True]
    assert packs[1].start == text.index("S2a") and packs[1].end == len(text)
    _check_packs(text, units, packs, s)


def test_overlap_never_repeats_a_word_group__ING_200() -> None:
    # The sentence `x..x cc.` is above the maximum: its 21-character word is cut at characters
    # (10, 10, 1) and `cc.` is a word group. The piece `x cc. Ok.` ends with that group and the
    # sentence `Ok.`; only the whole sentence repeats, never the group before it.
    text = "x" * 21 + " cc. Ok. Abcdefg."
    letters = Letters()
    s = _settings(overlap=9)
    pieces = split_oversize(text, 0, len(text), letters, s)
    assert [text[p.start : p.end] for p in pieces] == [
        "x" * 10,
        "x" * 10,
        "x cc. Ok.",
        "Ok. Abcdefg.",
    ]
    assert _overlaps(text, letters, s) == ["Ok."]


def test_oversize_split_independent_of_language__ING_201() -> None:
    # One abbreviation list for every language (ING-172, CH-097): `Nr.` never ends a sentence,
    # whatever the document's detected language, and the chunk helpers take no language.
    text = "Siehe Nr. Fünf dort und hier. Das ist gut und wahr."
    s = _settings(target=4, maximum=6, minimum=0)
    pieces = split_oversize(text, 0, len(text), WORDS, s)
    assert [text[p.start : p.end] for p in pieces] == [
        "Siehe Nr. Fünf dort und hier.",
        "Das ist gut und wahr.",
    ]
    import inspect

    for helper in (split_oversize, pack):
        assert "language" not in inspect.signature(helper).parameters, helper


def test_effective_splitter_is_the_one_that_runs__ING_207__ING_132() -> None:
    # `pysbd` while its extra is absent runs the built-in splitter, so `chunker_version` hashes
    # `builtin`, and the choice names the missing extra for ING-132's notice (CH-097).
    assert effective_splitter("pysbd") == SplitterChoice(name="builtin", missing_extra="sentences")
    assert effective_splitter("builtin") == SplitterChoice(name="builtin", missing_extra=None)
    # With the extra installed (M7), `pysbd` runs and nothing is missing.
    assert effective_splitter("pysbd", runnable=("builtin", "pysbd")) == SplitterChoice(
        name="pysbd", missing_extra=None
    )
    with pytest.raises(ValueError):
        effective_splitter("nltk")
    # The settings Task 24 hashes are the same for both choices.
    chosen = _settings(splitter=effective_splitter("pysbd").name)
    assert chosen == _settings(splitter="builtin")
    # Settings that name a splitter that cannot run are refused: their hash would name a
    # splitter that did not cut the chunks.
    with pytest.raises(ValueError, match="splitter"):
        _settings(splitter="pysbd")


def test_flags_are_the_union_of_covered_blocks__ING_095__ING_202() -> None:
    assembled = assemble(
        ParseResult(
            blocks=(
                Block("paragraph", "One two", native={"paragraph": 1}),
                Block("paragraph", "Three four", native={"flags": ("low_ocr_confidence",)}),
                Block(
                    "paragraph",
                    "Five six",
                    native={"flags": ["hidden_text_dropped", "low_ocr_confidence"]},
                ),
            )
        )
    )
    index = PlacementIndex(assembled)
    b = assembled.blocks
    p = placement_for(index, b[0].char_start, b[2].char_end)
    assert p.native == {
        "paragraph": 1,
        "flags": ["low_ocr_confidence", "hidden_text_dropped"],
    }
    p = placement_for(index, b[0].char_start, b[0].char_end)
    assert p.native == {"paragraph": 1}
    # A tuple of flags is kept when a draft flag is merged (ING-143, ING-202).
    draft = _draft(
        "x",
        0,
        placement=PlacementDraft(
            line_start=1, line_end=1, native={"flags": ("low_ocr_confidence",)}
        ),
        flags=(FLAG_OVERSIZE,),
    )
    assert native_of(draft) == {"flags": ["low_ocr_confidence", FLAG_OVERSIZE]}


def test_page_end_is_the_latest_page__ING_200() -> None:
    assembled = assemble(
        ParseResult(
            blocks=(
                Block("paragraph", "Spans pages", page_start=1, page_end=3),
                Block("paragraph", "Inset", page_start=2, page_end=2),
            )
        )
    )
    p = placement_for(PlacementIndex(assembled), 0, len(assembled.text))
    assert (p.page_start, p.page_end) == (1, 3)


CLASS_TEXT = 'class A:\n    def f(self):\n        return "é"\n\ndef g():\n    pass\n'


def _code(crlf: bool) -> tuple[ParseResult, int, int]:
    """A code file with class `A`, its nested method `A.f` and a function `g`. The byte offset
    of a character counts `é` as two bytes and, with `crlf`, each line break as two."""
    text = CLASS_TEXT

    def at(i: int) -> int:
        before = text[:i]
        return len(before.encode("utf-8")) + (before.count("\n") if crlf else 0)

    a_end = text.index("\n\ndef g") + 1
    f_start = text.index("def f")
    g_start = text.index("def g")

    def block(start: int, end: int, symbol: str) -> Block:
        return Block(
            "code",
            text[start:end],
            char_start=start,
            char_end=end,
            symbol_path=symbol,
            byte_start=at(start),
            byte_end=at(end),
            native={"language": "python", "symbol": symbol},
        )

    blocks = (block(0, a_end, "A"), block(f_start, a_end, "A.f"), block(g_start, len(text), "g"))
    return ParseResult(blocks=blocks, text=text), at(0), at(len(text))


@pytest.mark.parametrize("crlf", [False, True])
def test_code_placement_in_nested_blocks__ING_242(crlf: bool) -> None:
    result, _, _ = _code(crlf)
    assembled = assemble(result)
    index = PlacementIndex(assembled)
    a, f, g = assembled.blocks
    text = assembled.text
    # A chunk that is exactly the method: the innermost block's symbol, bytes and native.
    p = placement_for(index, f.char_start, f.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("A.f", f.byte_start, f.byte_end)
    assert p.native == {"language": "python", "symbol": "A.f"}
    # The whole class and the class line alone: the class.
    p = placement_for(index, a.char_start, a.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("A", a.byte_start, a.byte_end)
    p = placement_for(index, 0, len("class A:"))
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("A", 0, len("class A:"))
    # A piece of the method (a split statement, step 6): the bytes of its own characters.
    start = text.index('return "é"')
    end = start + len('return "é"')
    newlines = text[:start].count("\n") if crlf else 0
    expect_start = len(text[:start].encode("utf-8")) + newlines
    p = placement_for(index, start, end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("A.f", expect_start, expect_start + 11)
    # A piece that crosses a line break inside the method counts that break's bytes.
    p = placement_for(index, f.char_start, start)
    assert (p.byte_start, p.byte_end) == (f.byte_start, expect_start)
    # A span over the class and the function: no one symbol; the bytes of its edges.
    p = placement_for(index, a.char_start, g.char_end)
    assert (p.symbol_path, p.byte_start, p.byte_end) == (None, a.byte_start, g.byte_end)


def test_code_piece_bytes_need_a_consistent_block__ING_242() -> None:
    # A block whose byte length is not its text's in UTF-8 (with or without `\r\n`) cannot
    # map a character inside it to a byte: the piece gets no byte range (a range is both ends
    # or neither); the whole block still has its own. An encoding the parser names maps it.
    text = "é = 1\nb = 2"
    block = Block(
        "code", text, char_start=0, char_end=len(text), symbol_path="m", byte_start=0,
        byte_end=len(text.encode("latin-1")),
    )  # fmt: skip
    assembled = assemble(ParseResult(blocks=(block,), text=text))
    p = placement_for(PlacementIndex(assembled), 0, 5)
    assert (p.symbol_path, p.byte_start, p.byte_end) == ("m", None, None)
    p = placement_for(PlacementIndex(assembled), 0, len(text))
    assert (p.byte_start, p.byte_end) == (0, len(text))
    p = placement_for(PlacementIndex(assembled, encoding="latin-1"), 0, 5)
    assert (p.byte_start, p.byte_end) == (0, 5)


def _counted_scan(name: str):  # type: ignore[no-untyped-def]
    method = getattr(str, name)

    def scan(self: str, *args: object, **kwargs: object) -> object:
        _CountingText.reads += len(self)
        return method(self, *args, **kwargs)

    scan.__name__ = name
    return scan


# Every method and operator of `str` that can read the text (U14-S1): each call counts the whole
# text's length, an upper bound for a bounded call such as `count("\n", 0, offset)`.
_TEXT_SCANS = (
    *(name for name in dir(str) if not name.startswith("_") and name != "maketrans"),
    *("__contains__", "__iter__", "__str__", "__repr__", "__format__", "__add__", "__mul__"),
    *("__rmul__", "__mod__", "__rmod__", "__eq__", "__ne__", "__lt__", "__le__", "__gt__"),
    "__ge__",
)


class _CountingText(str):
    """A text that counts the characters a placement reads of it (U14-F5, U14-S1).

    A slice of a `str` subclass is a plain `str`, whose scans are free, so `__getitem__` counts
    the slice's length where it is cut: every scan of a prefix starts there. Every other method
    and operator that can read the text counts its whole length (`_TEXT_SCANS`). `re` is counted
    apart (`_CountingRe`, `_CountingPattern`), since it reads the buffer and calls no method.

    What it cannot see: a method called unbound on `str` (`str.count(text, "\n")`), a C
    function other than `re` that takes the buffer directly (`codecs`, `unicodedata`), and a
    pattern that `drafts` reaches through another module's name."""

    reads = 0
    __hash__ = str.__hash__

    def __getitem__(self, i):  # type: ignore[no-untyped-def]
        size = len(range(*i.indices(len(self)))) if isinstance(i, slice) else 1
        _CountingText.reads += size
        return str.__getitem__(self, i)


for _name in _TEXT_SCANS:
    setattr(_CountingText, _name, _counted_scan(_name))


def _count_texts(args: tuple[object, ...], kwargs: dict[str, object]) -> None:
    _CountingText.reads += sum(len(a) for a in (*args, *kwargs.values()) if isinstance(a, str))


class _CountingPattern:
    """A compiled pattern whose every call counts the length of each text it is given."""

    def __init__(self, pattern: re.Pattern[str]) -> None:
        self._pattern = pattern

    def __getattr__(self, name: str) -> object:
        attr = getattr(self._pattern, name)
        if not callable(attr):
            return attr

        def call(*args: object, **kwargs: object) -> object:
            _count_texts(args, kwargs)
            return attr(*args, **kwargs)

        return call


class _CountingRe:
    """The `re` module as `drafts` names it: each function counts the length of each text it is
    given, and `compile` gives a `_CountingPattern`."""

    def __getattr__(self, name: str) -> object:
        attr = getattr(re, name)
        if name == "compile":
            return lambda *args, **kwargs: _CountingPattern(re.compile(*args, **kwargs))
        if not callable(attr) or isinstance(attr, type):
            return attr

        def call(*args: object, **kwargs: object) -> object:
            _count_texts(args, kwargs)
            return attr(*args, **kwargs)

        return call


@dataclasses.dataclass(frozen=True)
class _CountingBlock(Block):
    """A block that counts the reads of its fields."""

    def __getattribute__(self, name: str) -> object:
        if not name.startswith("__"):
            _COUNTS["block_reads"] += 1
        return object.__getattribute__(self, name)


_COUNTS = {"block_reads": 0, "index_reads": 0}


class _CountingList(list):  # type: ignore[type-arg]
    """One of the index's own lists: counts each item its readers touch (U14-R2), and the whole
    length for a copy (`copy`, `+`, `*`; U14-T1). `bisect` reads a list subclass through
    `__getitem__`, so a binary search counts its steps. It cannot see `list(...)` or `[*xs]`
    called on it, which read it through the C iterator protocol of the base type."""

    def _add(self, n: int) -> None:
        _COUNTS["index_reads"] += n

    def __getitem__(self, i):  # type: ignore[no-untyped-def]
        self._add(len(range(*i.indices(len(self)))) if isinstance(i, slice) else 1)
        return super().__getitem__(i)

    def __iter__(self):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__iter__()

    def __reversed__(self):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__reversed__()

    def __contains__(self, item: object) -> bool:
        self._add(len(self))
        return super().__contains__(item)

    def index(self, *args):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().index(*args)

    def count(self, item: object) -> int:
        self._add(len(self))
        return super().count(item)

    def copy(self):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().copy()

    def __add__(self, other):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__add__(other)

    def __mul__(self, n):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__mul__(n)


class _CountingDict(dict):  # type: ignore[type-arg]
    """One of the index's own maps: a lookup is one read, a walk over it reads every entry."""

    def _walk(self) -> None:
        _COUNTS["index_reads"] += len(self)

    def __iter__(self):  # type: ignore[no-untyped-def]
        self._walk()
        return super().__iter__()

    def keys(self):  # type: ignore[no-untyped-def]
        self._walk()
        return super().keys()

    def values(self):  # type: ignore[no-untyped-def]
        self._walk()
        return super().values()

    def items(self):  # type: ignore[no-untyped-def]
        self._walk()
        return super().items()


class _CountingArray(array):  # type: ignore[type-arg]
    """One of the index's own arrays (the bytes before each character): counts as
    `_CountingList` does, and the whole length for a copy out of it through its methods and
    operators (U14-T1). It cannot see `bytes(...)` or `memoryview(...)` of it, which read its
    buffer directly."""

    def _add(self, n: int) -> None:
        _COUNTS["index_reads"] += n

    def __getitem__(self, i):  # type: ignore[no-untyped-def]
        self._add(len(range(*i.indices(len(self)))) if isinstance(i, slice) else 1)
        return super().__getitem__(i)

    def __iter__(self):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__iter__()

    def __contains__(self, item: object) -> bool:
        self._add(len(self))
        return super().__contains__(item)

    def index(self, *args):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().index(*args)

    def count(self, item: object) -> int:
        self._add(len(self))
        return super().count(item)

    def tolist(self):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().tolist()

    def __copy__(self):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__copy__()

    def __add__(self, other):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__add__(other)

    def __mul__(self, n):  # type: ignore[no-untyped-def]
        self._add(len(self))
        return super().__mul__(n)

    def tobytes(self) -> bytes:
        self._add(len(self))
        return super().tobytes()


def _counting_index(index: PlacementIndex) -> PlacementIndex:
    """Every list, map and array the index holds swapped for a counting one, whatever its name,
    so a placement that scans any of them is counted (U14-R2). The bytes before each character
    are built first, so their array is counted too (U14-S1)."""
    index._byte_counts()
    for name, value in list(vars(index).items()):
        if isinstance(value, dict):
            setattr(index, name, _CountingDict(value))
        elif isinstance(value, list):
            setattr(index, name, _CountingList(value))
        elif isinstance(value, array):
            setattr(index, name, _CountingArray(value.typecode, value))
    return index


def _placement_work(n: int, monkeypatch: pytest.MonkeyPatch) -> int:
    """Text characters read (by `str` methods, slices and `re`), block fields read and items of
    the index's own lists, maps and arrays read to place every block of an `n`-block version,
    and a piece inside each block, after its index is built. The blocks carry byte ranges, so
    each edge's byte is looked up. `drafts`'s `re` and its compiled patterns count the text
    they are given while the placements run, and are restored after."""
    blocks = tuple(Block("paragraph", f"Para {i} words here") for i in range(n))
    assembled = assemble(ParseResult(blocks=blocks))
    placed = tuple(
        dataclasses.replace(b, byte_start=b.char_start, byte_end=b.char_end)
        for b in assembled.blocks
    )
    counting = tuple(
        _CountingBlock(**{f.name: getattr(b, f.name) for f in fields(Block)}) for b in placed
    )
    spans = [(b.char_start, b.char_end) for b in placed]
    spans += [(s + 2, e - 2) for s, e in spans]  # type: ignore[operator]
    assembled = dataclasses.replace(assembled, text=_CountingText(assembled.text), blocks=counting)
    monkeypatch.setattr(_CountingText, "reads", 0)
    monkeypatch.setitem(_COUNTS, "block_reads", 0)
    monkeypatch.setitem(_COUNTS, "index_reads", 0)
    index = _counting_index(PlacementIndex(assembled))

    def total() -> int:
        return _CountingText.reads + _COUNTS["block_reads"] + _COUNTS["index_reads"]

    patterns = {k: v for k, v in vars(drafts_module).items() if isinstance(v, re.Pattern)}
    built = total()
    with monkeypatch.context() as patch:
        patch.setattr(drafts_module, "re", _CountingRe())
        for name, pattern in patterns.items():
            patch.setattr(drafts_module, name, _CountingPattern(pattern))
        for start, end in spans:
            p = placement_for(index, start, end)  # type: ignore[arg-type]
            assert p.byte_start == start and p.byte_end == end  # each edge's byte was found
        work = total() - built
    assert drafts_module.re is re  # the module's names are restored
    assert all(getattr(drafts_module, k) is v for k, v in patterns.items())
    return work


def test_placement_work_grows_linearly__ING_200(monkeypatch: pytest.MonkeyPatch) -> None:
    # Four times the blocks (and text) may cost about four times the work, never sixteen:
    # placements read neither the whole text nor every block per chunk (U14-F5).
    small = _placement_work(400, monkeypatch)
    large = _placement_work(1600, monkeypatch)
    assert small > 0
    assert large < 6 * small, (small, large)


def test_placement_keeps_no_text_after_the_call__ING_200() -> None:
    import gc
    import sys

    text = "".join(["Line one\n", "line two"])  # built at run time, so not interned
    before = sys.getrefcount(text)
    assembled = assemble(ParseResult(blocks=(), text=text))
    index = PlacementIndex(assembled)
    placement_for(index, 0, 4)
    del index, assembled
    gc.collect()
    assert sys.getrefcount(text) == before
