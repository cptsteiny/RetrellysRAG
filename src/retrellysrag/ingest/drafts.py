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
* `split_oversize` (step 6): sentences (the built-in splitter, `ingest.sentences`, one rule set
  for every language, so no helper here takes a language: ING-172, ING-201, CH-097), then
  whitespace, then characters; the pieces are packed to the target. With `overlap` above 0,
  whole sentences of a piece's end, up to `overlap` tokens and never the whole piece, repeat at
  the start of the next piece. Overlap happens here only, never in `pack`'s ordinary packing.
* `effective_splitter` (step 6, ING-207): the splitter that runs for the one chosen; the
  caller builds `ChunkSettings` with it, so `chunker_version` hashes the splitter that cut the
  chunks, and adds ING-132's notice when the choice needs a missing extra.
* `PlacementIndex` and `placement_for` (step 10): the lines, pages, regions, ids, byte range and
  `native` of a span of the extracted text. The index is built once per version, in time
  linear in the text and n log n in the blocks; each placement then costs about the log of the
  block count plus the blocks it reports, so a version's placements are not quadratic
  (U14-F5). Nothing is cached at module level: the index holds the text only while its caller
  holds the index.

Errors: `ChunkSettings` and `ChunkDraft` refuse inconsistent values with `ValueError`, a bug of
their caller (a per-document failure, choice 15). Nothing here catches an exception.
"""

from __future__ import annotations

import re
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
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
    "PlacementIndex",
    "SplitterChoice",
    "TablePlan",
    "Unit",
    "effective_splitter",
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
# The splitters this installation can run: `pysbd` comes with the `[sentences]` extra (M7),
# which this release does not ship.
RUNNABLE_SPLITTERS: Final = ("builtin",)
SPLITTER_EXTRAS: Final = {"pysbd": "sentences"}


@dataclass(frozen=True)
class SplitterChoice:
    """The splitter that runs for a choice (`name`, what `ChunkSettings.splitter` holds and
    `chunker_version` hashes) and the extra the choice needed and did not find (ING-132: the
    caller adds the missing-extra notice and counts the document), None when nothing is
    missing."""

    name: str
    missing_extra: str | None


def effective_splitter(
    chosen: str, *, runnable: Collection[str] = RUNNABLE_SPLITTERS
) -> SplitterChoice:
    """The splitter that runs for `ingest.chunk.sentence_splitter = chosen` (spec 03 section 11
    step 6, CH-097): `chosen` when it can run here, else `builtin` with the extra it needs.
    Raises `ValueError` for a name that is not a splitter."""
    if chosen not in SPLITTERS:
        raise ValueError(f"the sentence splitter must be one of {', '.join(SPLITTERS)}")
    if chosen in runnable:
        return SplitterChoice(name=chosen, missing_extra=None)
    return SplitterChoice(name="builtin", missing_extra=SPLITTER_EXTRAS[chosen])


@dataclass(frozen=True)
class ChunkSettings:
    """The effective chunk settings: `ingest.chunk.target_tokens`, `max_tokens`, `min_tokens`,
    `overlap_tokens`, `sentence_splitter`, `ingest.tables.wide_columns` and
    `ingest.code.max_error_fraction`. With the tokenizer id they are what `chunker_version`
    hashes (ING-207). `splitter` is the splitter that runs (`effective_splitter`), so settings
    naming one this installation cannot run are refused. The guards are a bug check of the
    caller: the configuration refuses the same values (CFG-102, CFG-103, CH-097)."""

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
        if self.splitter not in RUNNABLE_SPLITTERS:
            raise ValueError(
                f"the sentence splitter must be one that runs here ({', '.join(RUNNABLE_SPLITTERS)}"
                "); resolve the setting with effective_splitter"
            )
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
    text: str, start: int, end: int, tokens: SizingTokenizer, settings: ChunkSettings
) -> list[_Fragment]:
    # `settings.splitter` is `builtin`, the only one that runs here (`RUNNABLE_SPLITTERS`).
    out: list[_Fragment] = []
    for s, e in split_sentences(text[start:end]):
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
) -> list[Piece]:
    """The span `start:end` of `text` cut by the oversize rule (step 6): at sentence boundaries,
    then whitespace, then characters, the pieces packed to the target, with overlap. Offsets
    are into `text`; each piece's edges are trimmed of whitespace."""
    frags = _fragments(text, start, end, tokens, settings)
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
) -> list[Pack]:
    """Pack one run of units of one section (see the module docstring). Step 7 applies to the
    run's last pack: the caller passes each run of text units between special units, or up
    to the section's end, so each run's small last chunk merges into the one before it
    (CH-097)."""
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
            for p in split_oversize(text, unit.start, unit.end, tokens, settings):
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


class PlacementIndex:
    """What `placement_for` needs of one version, built once (U14-F5): the offsets of the
    text's line breaks, its line count, and the blocks sorted by start with a max-end tree over
    them, so the blocks overlapping a span are found in about log n steps per block found.

    `encoding` is the source's encoding (a codec with no byte-order mark, such as `utf-8` or
    `utf-16-le`), used to map a character inside a block to its byte (ING-242); None when it is
    unknown, and then only a block's edges have a byte (U18-F2).

    Build it from the version's assembled text and blocks **before masking**. A byte inside a
    block is counted over `assembled.text`, and masking (SEC-070: one `*` a code point, every
    `\\n` kept) keeps every character offset and line break but not the bytes: a masked `ä` is
    one UTF-8 byte, not two, and a shrink equal to a block's line breaks would pass for folded
    `\\r\\n`. Lines and character offsets are the same in the masked text, so the chunkers cut
    the masked text with this index (U18-R3)."""

    def __init__(self, assembled: Assembled, *, encoding: str | None = "utf-8") -> None:
        text = assembled.text
        self.text = text
        self.encoding = encoding
        self._newlines = [i for i, ch in enumerate(text) if ch == "\n"]
        self._lines = line_count(text)
        placed: list[tuple[int, int, int, Block]] = [
            (b.char_start, b.char_end, i, b)
            for i, b in enumerate(assembled.blocks)
            if b.char_start is not None and b.char_end is not None
        ]
        placed.sort(key=lambda t: (t[0], t[2]))
        self._starts = [s for s, _, _, _ in placed]
        self._ends = [e for _, e, _, _ in placed]
        self._order = [i for _, _, i, _ in placed]  # document position of each sorted block
        self._blocks = [b for _, _, _, b in placed]
        size = 1
        while size < len(placed):
            size *= 2
        tree = [-1] * (2 * size)  # tree[node]: the largest end below node; leaves from `size`
        for k, e in enumerate(self._ends):
            tree[size + k] = e
        for node in range(size - 1, 0, -1):
            tree[node] = max(tree[2 * node], tree[2 * node + 1])
        self._size, self._tree = size, tree
        self._empty: dict[int, list[int]] = {}
        for k, (s, e) in enumerate(zip(self._starts, self._ends, strict=True)):
            if s == e:
                self._empty.setdefault(s, []).append(k)
        self._bytes: array[int] | None = None  # bytes before each character, on first need
        self._cr_width = 1  # the bytes of `\r` in `encoding`, set with `_bytes`

    def _found(self, hi: int, above: int) -> list[int]:
        """The sorted blocks `k < hi` whose end is above `above`, in sorted order."""
        out: list[int] = []
        stack = [(1, 0, self._size)]
        while stack:
            node, lo, top = stack.pop()
            if lo >= hi or self._tree[node] <= above:
                continue
            if node >= self._size:
                out.append(node - self._size)
                continue
            mid = (lo + top) // 2
            stack.append((2 * node + 1, mid, top))
            stack.append((2 * node, lo, mid))
        return out

    @property
    def line_count(self) -> int:
        return self._lines

    def line_of(self, offset: int) -> int:
        """The line holding `offset`, as the assembler counts it: 1 plus the `\\n` before it,
        kept within the text's lines."""
        return min(1 + bisect_right(self._newlines, offset - 1), self._lines)

    def covered(self, start: int, end: int) -> list[Block]:
        """The blocks the span overlaps, in document order; for an empty span, the empty
        blocks at its place."""
        if start == end:
            found = self._empty.get(start, [])
        else:
            found = self._found(bisect_left(self._starts, end), start)
        return [self._blocks[k] for k in sorted(found, key=self._order.__getitem__)]

    def holder(self, start: int, end: int) -> Block | None:
        """The innermost block that holds the whole span (the shortest; of equal ones, the
        later in the document), or None."""
        found = self._found(bisect_right(self._starts, start), end - 1)
        if not found:
            return None
        k = min(found, key=lambda k: (self._ends[k] - self._starts[k], -self._order[k]))
        return self._blocks[k]

    def _byte_of(self, block: Block, offset: int) -> int | None:
        """The byte of the source at character `offset` of `block`, from the block's byte
        range: exact at its edges; inside it, only when the encoding is known and the block's
        byte length is its text's in `encoding`, with no line break folded or every one folded
        from `\\r\\n` (each then one `\\r` wider, in `encoding`). All or none: a block whose
        breaks are mixed gets no byte inside it, so a byte is exact or None (U18-F2, U18-F3)."""
        bs, be = block.byte_start, block.byte_end
        cs, ce = block.char_start, block.char_end
        if bs is None or be is None or cs is None or ce is None:
            return None
        if offset == cs:
            return bs
        if offset == ce:
            return be
        counts = self._byte_counts()
        if counts is None:
            return None
        breaks = bisect_left(self._newlines, ce) - bisect_left(self._newlines, cs)
        encoded = counts[ce] - counts[cs]
        if be - bs == encoded:
            step = 0
        elif breaks and be - bs == encoded + breaks * self._cr_width:
            step = self._cr_width
        else:
            return None
        before = bisect_left(self._newlines, offset) - bisect_left(self._newlines, cs)
        return bs + counts[offset] - counts[cs] + step * before

    def _byte_counts(self) -> array[int] | None:
        """The bytes of the text before each character in `encoding`, built once on first
        need; None when the encoding is unknown or the text cannot be encoded in it."""
        if self.encoding is None:
            return None
        if self._bytes is None:
            counts = array("q", [0])
            total = 0
            try:
                for ch in self.text:
                    total += len(ch.encode(self.encoding))
                    counts.append(total)
                self._cr_width = len("\r".encode(self.encoding))
            except (UnicodeEncodeError, LookupError):
                return None
            self._bytes = counts
        return self._bytes

    def byte_at(self, offset: int, *, edge: str) -> int | None:
        """The byte at `offset` from the innermost block with a byte range that holds it: a
        `start` edge in a block where a character follows it, an `end` edge where one
        precedes it."""
        if edge == "start":
            found = self._found(bisect_right(self._starts, offset), offset)
        else:
            found = self._found(bisect_left(self._starts, offset), offset - 1)
        found.sort(key=lambda k: (self._ends[k] - self._starts[k], -self._order[k]))
        for k in found:
            byte = self._byte_of(self._blocks[k], offset)
            if byte is not None:
                return byte
        return None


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


def _flags(value: object) -> list[str]:
    """The flags of a `native.flags` value: the texts of a list or a tuple (the in-process parse
    runner keeps Python types); anything else holds none."""
    if not isinstance(value, list | tuple):
        return []
    return [f for f in value if isinstance(f, str)]


def placement_for(index: PlacementIndex, start: int, end: int) -> PlacementDraft:
    """The placement of the span `start:end` of the extracted text (step 10).

    * Lines: of the span's first and last characters (none for an empty text, DAT-104).
    * Pages and regions: of the blocks it covers (regions clipped to the span, a region with no
      range kept as it is); `page_end` is the latest page of any covered block.
    * `table_id`, `figure_id`: the id every covered block shares.
    * `symbol_path` and `native`: of the innermost block holding the whole span (a method
      inside its class, U14-F4); with none, the symbol every covered block shares and the first
      covered block's `native`. `native.flags` is the union of every covered block's flags,
      in document order (ING-095, ING-152).
    * Byte range (ING-242): each edge's byte from the innermost block with a byte range that
      holds it, exact at block edges and mapped inside a block (`PlacementIndex._byte_of`);
      None for both ends when either cannot be found.

    `cell_range` is the table packer's to set."""
    if index.line_count == 0:
        first_line: int | None = None
        last_line: int | None = None
    else:
        first_line = index.line_of(start)
        last_line = index.line_of(end - 1) if end > start else first_line
    covered = index.covered(start, end)
    holder = index.holder(start, end)
    pages = [b.page_start for b in covered if b.page_start is not None]
    ends = [b.page_end if b.page_end is not None else b.page_start for b in covered]
    page_ends = [p for p in ends if p is not None]
    byte_start = index.byte_at(start, edge="start")
    byte_end = index.byte_at(end, edge="end")
    if byte_start is None or byte_end is None:
        byte_start = byte_end = None
    base = holder if holder is not None else (covered[0] if covered else None)
    native: dict[str, object] = dict(base.native) if base is not None else {}
    sources = covered if base is None or base in covered else [base, *covered]
    flags = list(dict.fromkeys(f for b in sources for f in _flags(b.native.get("flags"))))
    if flags:
        native["flags"] = flags
    if holder is not None:
        symbol_path = holder.symbol_path
    else:
        symbol_path = _one({b.symbol_path for b in covered})
    return PlacementDraft(
        line_start=first_line,
        line_end=last_line,
        page_start=min(pages) if pages else None,
        page_end=max(page_ends) if page_ends else None,
        page_label=covered[0].page_label if covered else None,
        regions=_regions(covered, start, end),
        table_id=_one({b.table_id for b in covered}),
        figure_id=_one({b.figure_id for b in covered}),
        symbol_path=symbol_path,
        byte_start=byte_start,
        byte_end=byte_end,
        native=native,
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
        kept = _flags(earlier)
        native["flags"] = list(dict.fromkeys([*kept, *draft.flags]))
    return native or None
