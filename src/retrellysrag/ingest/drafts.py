"""Chunk drafts and the packing helpers every chunker shares (spec 03 sections 11 and 12; plan
choice 8).

The structure chunker (`ingest/chunker.py`), the code chunker (`ingest/codechunk.py`) and the
table packer (`ingest/tables.py`) all emit `ChunkDraft`s through this module, so every chunk
gets the same size rule, the same placement rule and the same identity inputs (MST-062, D-106).

What a draft holds and what the hand-off adds. A `ChunkDraft` holds every value of a chunk,
its placement and its regions that the chunker knows (`text`, the offsets, the heading path,
the block type, the index header, the token count, the placement fields, the flags and the
chunking section). The hand-off (`ingest/document.py`) adds what needs the source or the whole
version: `occurrence` (`occurrences`, D-106), `chunk_id`, the ordinal and the `parent`, `prev`
and `next` links (`links`, spec 03 section 11 step 10), and `native` with the flags merged in
(`native_of`, ING-143, ING-202).

Sizes are counted with the corpus's `SizingTokenizer` on the exact text span a chunk would hold
(ING-203: on `text` only), never by adding the counts of its parts, so no pack passes the
maximum as the tokenizer counts it (ING-202).

The helpers:

* `pack` (steps 5 and 7): units are added in order while the span stays at or below the
  target; a unit above the target but within the maximum stands alone; a unit above the maximum
  is split by `split_oversize` when it may be split, and is its own pack flagged `oversize`
  when it is `indivisible`. A final pack below the minimum merges into the pack before it when
  the result stays within the maximum. The caller passes one run of units of one section with
  no special unit in it (a chunk never spans two sections and never holds a special unit), so
  the tail rule never crosses a section.
* `split_oversize` (step 6): sentences (the built-in splitter, `ingest.sentences`), then
  whitespace, then characters; the pieces are packed to the target. With `overlap` above 0,
  whole sentences of a piece's end, up to `overlap` tokens and never the whole piece, repeat at
  the start of the next piece. Overlap happens here only, never in `pack`'s ordinary packing.
* `placement_for` (step 10): the lines, pages, regions and ids of a span of the extracted text.

Errors: `ChunkSettings` and `ChunkDraft` refuse inconsistent values with `ValueError`, a bug of
their caller (a per-document failure, choice 15). Nothing here catches an exception.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Final

from retrellysrag.ingest.assemble import Assembled, line_count
from retrellysrag.ingest.blocks import Block, Region, TableGrid
from retrellysrag.ingest.sentences import split_sentences
from retrellysrag.model.data import BlockType
from retrellysrag.models.sizing import SizingTokenizer

__all__ = [
    "FLAG_OVERSIZE",
    "FLAG_ROW_SPLIT",
    "SPLITTERS",
    "ChunkDraft",
    "ChunkPlan",
    "ChunkSettings",
    "Links",
    "Pack",
    "Piece",
    "PlacementDraft",
    "TablePlan",
    "Unit",
    "links",
    "native_of",
    "occurrences",
    "pack",
    "placement_for",
    "split_oversize",
]

FLAG_OVERSIZE: Final = "oversize"  # ING-202: an indivisible unit above the maximum
FLAG_ROW_SPLIT: Final = "row_split"  # ING-143: a table row split by the oversize rule
SPLITTERS: Final = ("builtin", "pysbd")  # `ingest.chunk.sentence_splitter`


@dataclass(frozen=True)
class ChunkSettings:
    """The effective chunk settings: `ingest.chunk.target_tokens`, `max_tokens`, `min_tokens`,
    `overlap_tokens`, `sentence_splitter`, `ingest.tables.wide_columns` and
    `ingest.code.max_error_fraction`. With the tokenizer id they are what `chunker_version`
    hashes (ING-207)."""

    target: int
    maximum: int
    minimum: int
    overlap: int
    splitter: str = "builtin"
    wide_columns: int = 12
    max_error_fraction: float = 0.3

    def __post_init__(self) -> None:
        # `0 <= overlap < target` below also keeps the target at 1 or more.
        if self.maximum < self.target:
            raise ValueError("the chunk maximum must be at least the target")
        if not 0 <= self.minimum <= self.target:
            raise ValueError("the chunk minimum must be between 0 and the target")
        if not 0 <= self.overlap < self.target:
            raise ValueError("the chunk overlap must be at least 0 and below the target")
        if self.splitter not in SPLITTERS:
            raise ValueError(f"the sentence splitter must be one of {', '.join(SPLITTERS)}")
        if self.wide_columns < 1:
            raise ValueError("wide_columns must be at least 1")
        if not 0.0 <= self.max_error_fraction <= 1.0:
            raise ValueError("max_error_fraction must be between 0 and 1")


@dataclass(frozen=True)
class PlacementDraft:
    """A chunk's placement fields (spec 01 section 2.3) and its regions. Region ranges are
    offsets into the extracted text (a block's regions count from the block's text). Lines are
    None only for a chunk of an empty extracted text (a figure with no text, DAT-104)."""

    line_start: int | None
    line_end: int | None
    page_start: int | None = None
    page_end: int | None = None
    page_label: str | None = None
    regions: tuple[Region, ...] = ()
    table_id: str | None = None
    figure_id: str | None = None
    cell_range: str | None = None
    symbol_path: str | None = None
    byte_start: int | None = None
    byte_end: int | None = None
    native: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ChunkDraft:
    """One chunk before identity (see the module docstring). `text` is the extracted text from
    `char_start` to `char_end` (DAT-010); `section` is the chunking section of step 2 (0 before
    the first heading); `flags` go to `native.flags`."""

    text: str
    char_start: int
    char_end: int
    heading_path: tuple[str, ...]
    block_type: BlockType
    index_header: str | None
    token_count: int
    placement: PlacementDraft
    flags: tuple[str, ...]
    section: int

    def __post_init__(self) -> None:
        if self.char_start < 0 or self.char_end - self.char_start != len(self.text):
            raise ValueError("a chunk draft's span does not hold its text (DAT-010)")


@dataclass(frozen=True)
class TablePlan:
    """A table of the version: its id, its cell grid (ING-140) and its summary text (ING-144).
    Its row-group chunks are the drafts of the plan whose placement names `table_id`."""

    table_id: str
    grid: TableGrid
    summary: str


@dataclass(frozen=True)
class ChunkPlan:
    """The drafts of one version in document order, and its tables."""

    drafts: tuple[ChunkDraft, ...]
    tables: tuple[TablePlan, ...]


@dataclass(frozen=True)
class Unit:
    """A packing unit: a span of the extracted text. An `indivisible` unit is never split."""

    start: int
    end: int
    indivisible: bool = False


@dataclass(frozen=True)
class Pack:
    """A packed span: units `first` to `last` (inclusive). `split` is true when the pack holds a
    piece of a unit `split_oversize` split; `flags` holds `oversize` for an indivisible unit
    above the maximum."""

    start: int
    end: int
    first: int
    last: int
    token_count: int
    split: bool = False
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Piece:
    """A piece of an oversize span. `flags` holds `oversize` only for a single character that
    alone passes the maximum."""

    start: int
    end: int
    token_count: int
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Links:
    """The structure links of a draft, as indexes into the drafts (step 10)."""

    parent: int | None
    prev: int | None
    next: int | None


# --- splitting (step 6) --------------------------------------------------------------------------


@dataclass(frozen=True)
class _Fragment:
    start: int
    end: int
    sentence: bool  # a whole sentence, which overlap may repeat


_WORD = re.compile(r"\S+")


def _trimmed(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _char_split(
    text: str, start: int, end: int, tokens: SizingTokenizer, target: int
) -> list[_Fragment]:
    """Pieces of `start:end` of at most `target` tokens each, cut between characters; a single
    character that alone passes the target is a piece of its own."""
    out: list[_Fragment] = []
    at = start
    while at < end:
        lo, hi = at + 1, end  # one character at least, even one that passes the target
        while lo < hi:  # the largest cut whose piece fits
            mid = (lo + hi + 1) // 2
            if tokens.count(text[at:mid]) <= target:
                lo = mid
            else:
                hi = mid - 1
        out.append(_Fragment(at, lo, sentence=False))
        at = lo
    return out


def _word_split(
    text: str, start: int, end: int, tokens: SizingTokenizer, settings: ChunkSettings
) -> list[_Fragment]:
    """A sentence above the maximum as groups of words packed to the target; a word above the
    maximum is cut between characters."""
    out: list[_Fragment] = []
    group: tuple[int, int] | None = None
    for m in _WORD.finditer(text, start, end):
        ws, we = m.start(), m.end()
        if tokens.count(text[ws:we]) > settings.maximum:
            if group is not None:
                out.append(_Fragment(*group, sentence=False))
                group = None
            out.extend(_char_split(text, ws, we, tokens, settings.target))
            continue
        if group is not None and tokens.count(text[group[0] : we]) <= settings.target:
            group = (group[0], we)
            continue
        if group is not None:
            out.append(_Fragment(*group, sentence=False))
        group = (ws, we)
    if group is not None:
        out.append(_Fragment(*group, sentence=False))
    return out


def _fragments(
    text: str,
    start: int,
    end: int,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    language: str | None,
) -> list[_Fragment]:
    # `pysbd` comes with the `[sentences]` extra, which this release does not ship; the
    # built-in splitter serves both names until it does.
    out: list[_Fragment] = []
    for s, e in split_sentences(text[start:end], language=language):
        a, b = _trimmed(text, start + s, start + e)
        if a == b:
            continue
        if tokens.count(text[a:b]) <= settings.maximum:
            out.append(_Fragment(a, b, sentence=True))
        else:
            out.extend(_word_split(text, a, b, tokens, settings))
    return out


def _overlap(
    text: str,
    previous: list[_Fragment],
    nxt: _Fragment,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
) -> list[_Fragment]:
    """The whole sentences at the end of the previous piece that repeat at the start of the
    next: at most `overlap` tokens, never the whole piece, and within the maximum together with
    the next piece's first fragment."""
    if settings.overlap == 0:
        return []
    tail: list[_Fragment] = []
    for k in range(1, len(previous)):
        candidate = previous[-k:]
        if not candidate[0].sentence:
            break
        if tokens.count(text[candidate[0].start : candidate[-1].end]) > settings.overlap:
            break
        tail = candidate
    while tail and tokens.count(text[tail[0].start : nxt.end]) > settings.maximum:
        tail = tail[1:]
    return list(tail)


def _piece(text: str, frags: list[_Fragment], tokens: SizingTokenizer, maximum: int) -> Piece:
    start, end = frags[0].start, frags[-1].end
    n = tokens.count(text[start:end])
    return Piece(start, end, n, (FLAG_OVERSIZE,) if n > maximum else ())


def split_oversize(
    text: str,
    start: int,
    end: int,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    *,
    language: str | None,
) -> list[Piece]:
    """The span `start:end` of `text` cut by the oversize rule (step 6): at sentence boundaries,
    then whitespace, then characters, the pieces packed to the target, with overlap. Offsets
    are into `text`; each piece's edges are trimmed of whitespace."""
    frags = _fragments(text, start, end, tokens, settings, language)
    pieces: list[Piece] = []
    current: list[_Fragment] = []
    for frag in frags:
        if current and tokens.count(text[current[0].start : frag.end]) > settings.target:
            pieces.append(_piece(text, current, tokens, settings.maximum))
            current = _overlap(text, current, frag, tokens, settings)
        current.append(frag)
    if current:
        pieces.append(_piece(text, current, tokens, settings.maximum))
    return pieces


# --- packing (steps 5 and 7) ---------------------------------------------------------------------


def pack(
    text: str,
    units: Sequence[Unit],
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    *,
    language: str | None = None,
) -> list[Pack]:
    """Pack one run of units of one section (see the module docstring)."""
    packs: list[Pack] = []
    open_: Pack | None = None
    for i, unit in enumerate(units):
        n = tokens.count(text[unit.start : unit.end])
        if n > settings.maximum:
            if open_ is not None:
                packs.append(open_)
                open_ = None
            if unit.indivisible:
                packs.append(Pack(unit.start, unit.end, i, i, n, flags=(FLAG_OVERSIZE,)))
                continue
            for p in split_oversize(
                text, unit.start, unit.end, tokens, settings, language=language
            ):
                packs.append(Pack(p.start, p.end, i, i, p.token_count, split=True, flags=p.flags))
            continue
        if open_ is not None:
            joined = tokens.count(text[open_.start : unit.end])
            if joined <= settings.target:
                open_ = replace(open_, end=unit.end, last=i, token_count=joined)
                continue
            packs.append(open_)
        open_ = Pack(unit.start, unit.end, i, i, n)
    if open_ is not None:
        packs.append(open_)
    if len(packs) >= 2 and packs[-1].token_count < settings.minimum:
        before, tail = packs[-2], packs[-1]
        merged = tokens.count(text[before.start : tail.end])
        if merged <= settings.maximum:
            packs[-2:] = [
                Pack(
                    before.start,
                    tail.end,
                    before.first,
                    tail.last,
                    merged,
                    split=before.split or tail.split,
                )
            ]
    return packs


# --- emit (step 10) ------------------------------------------------------------------------------


@lru_cache(maxsize=2)
def _newlines(text: str) -> tuple[int, ...]:
    return tuple(i for i, ch in enumerate(text) if ch == "\n")


def _line_of(text: str, offset: int) -> int:
    """The line holding `offset`, as the assembler counts it: 1 plus the `\\n` before it, kept
    within the text's lines."""
    return min(1 + bisect_right(_newlines(text), offset - 1), line_count(text))


def _covered(assembled: Assembled, start: int, end: int) -> list[Block]:
    if start == end:
        return [b for b in assembled.blocks if b.char_start == b.char_end == start]
    return [
        b
        for b in assembled.blocks
        if b.char_start is not None
        and b.char_end is not None
        and b.char_start < end
        and b.char_end > start
    ]


def _one(values: set[str | None]) -> str | None:
    return next(iter(values)) if len(values) == 1 else None


def _regions(blocks: list[Block], start: int, end: int) -> tuple[Region, ...]:
    out: list[Region] = []
    for b in blocks:
        base = b.char_start or 0
        for r in b.regions:
            if r.char_start is None or r.char_end is None:
                out.append(r)
                continue
            lo, hi = max(base + r.char_start, start), min(base + r.char_end, end)
            if lo < hi:
                out.append(replace(r, char_start=lo, char_end=hi))
    return tuple(out)


def placement_for(assembled: Assembled, start: int, end: int) -> PlacementDraft:
    """The placement of the span `start:end` of the extracted text (step 10): its lines, the
    pages and regions of the blocks it covers (regions clipped to the span, a region with no
    range kept as it is), a table, figure or symbol id shared by every covered block, the byte
    range when the span is exactly whole code blocks, and the first covered block's `native`.
    `cell_range` is the table packer's to set."""
    text = assembled.text
    if line_count(text) == 0:
        first_line: int | None = None
        last_line: int | None = None
    else:
        first_line = _line_of(text, start)
        last_line = _line_of(text, end - 1) if end > start else first_line
    covered = _covered(assembled, start, end)
    pages = [b.page_start for b in covered if b.page_start is not None]
    ends = [b.page_end if b.page_end is not None else b.page_start for b in covered]
    page_ends = [p for p in ends if p is not None]
    whole = bool(covered) and covered[0].char_start == start and covered[-1].char_end == end
    byte_start = covered[0].byte_start if whole else None
    byte_end = covered[-1].byte_end if whole else None
    if byte_start is None or byte_end is None:
        byte_start = byte_end = None
    return PlacementDraft(
        line_start=first_line,
        line_end=last_line,
        page_start=min(pages) if pages else None,
        page_end=max(page_ends) if page_ends else None,
        page_label=covered[0].page_label if covered else None,
        regions=_regions(covered, start, end),
        table_id=_one({b.table_id for b in covered}),
        figure_id=_one({b.figure_id for b in covered}),
        symbol_path=_one({b.symbol_path for b in covered}),
        byte_start=byte_start,
        byte_end=byte_end,
        native=dict(covered[0].native) if covered else {},
    )


def occurrences(drafts: Sequence[ChunkDraft]) -> tuple[int, ...]:
    """Each draft's occurrence number: the earlier drafts of the source with the same text under
    the same heading path (master section 5, D-104, D-106)."""
    seen: Counter[tuple[str, tuple[str, ...]]] = Counter()
    out: list[int] = []
    for d in drafts:
        key = (d.text, d.heading_path)
        out.append(seen[key])
        seen[key] += 1
    return tuple(out)


def links(drafts: Sequence[ChunkDraft]) -> tuple[Links, ...]:
    """`prev` and `next` in document order; `parent` the first draft of the draft's section
    (None on that draft), or for a row-group draft after a table's first, that first one."""
    section_first: dict[int, int] = {}
    table_first: dict[str, int] = {}
    out: list[Links] = []
    last = len(drafts) - 1
    for i, d in enumerate(drafts):
        first = section_first.setdefault(d.section, i)
        table = d.placement.table_id if d.block_type == "table" else None
        if table is not None and table in table_first:
            parent: int | None = table_first[table]
        else:
            parent = None if first == i else first
            if table is not None:
                table_first[table] = i
        out.append(
            Links(parent=parent, prev=i - 1 if i else None, next=i + 1 if i < last else None)
        )
    return tuple(out)


def native_of(draft: ChunkDraft) -> Mapping[str, object] | None:
    """The placement's `native` with the draft's flags as `flags` (ING-143, ING-202); None when
    both are empty."""
    native = dict(draft.placement.native)
    if draft.flags:
        earlier = native.get("flags")
        kept = list(earlier) if isinstance(earlier, list) else []
        native["flags"] = list(dict.fromkeys([*kept, *draft.flags]))
    return native or None
