"""Code chunking (spec 03 section 12, D-006; ING-240 to ING-246; spec 01 DAT-010, DAT-103).

It runs in the parent, on the blocks the code parser (`ingest.parsers.code`) returned from the
parse child, with the packing helpers and the sentence splitter of `ingest.drafts` (plan choice
8). The block contract it reads is defined here, beside the reader, and the parser writes it:

* A code file gives one **file block** (`code`, the whole text; `native` holds `language`,
  `encoding`, `units`, `error_fraction`, `grammar` and `generated`) and, nested in it, one
  **unit block** per syntax-tree unit (`native.unit`: `prelude`, `definition` or `statement`;
  a definition's `native.signature` is the character range of its signature). `nested_unit`
  tells the two apart: the structure chunker (spec 03 section 11, step 3) takes the file block
  as the code unit and leaves the unit blocks to `chunk_code`.
* `source_encoding` is the codec the caller builds the version's `PlacementIndex` with, so a
  piece cut inside a unit maps to the bytes of the original file (ING-242, DAT-103); None when
  the parser found no codec whose bytes round-trip, and then nothing inside a block is mapped
  (a byte range is exact or None, never wrong; U18-F2). The index is built from the version's
  assembled text **before masking**, since bytes are counted over the unmasked text
  (`PlacementIndex`, U18-R3); the chunks cut the masked text, whose offsets and lines are the
  same.

* **The wire form** (U18-F1). In the parse child a unit block would carry its own copy of its
  text, and nested units repeat it at every level, so the answer grew to 4 to 12 times the file.
  The parser therefore sends no unit blocks: the file block's `native.unit_table`
  (`unit_table`) holds each unit's offsets, kind, symbol, signature and byte range, packed as
  columns of small integers, and the parent rebuilds the unit blocks from it and the result's
  text (`expand_units`, called by `ingest.parse_pool` on every answer). After `expand_units` the
  blocks are as described above and the table is gone from `native`. The units must form a
  forest, as the parser writes them: siblings in order and not overlapping, each unit inside
  its parent, at most `MAX_NESTING` + 1 deep. That is checked on the offsets before any unit
  text is copied, so whatever a child sends, the texts rebuilt are at most `MAX_NESTING` + 1
  times the file and `chunk_code`'s walk of the tree is bounded likewise (U18-R2).

`chunk_code(block, text, tokens, settings, *, index, rel_path, section)` chunks one code block
of the version; `index` is the version's `PlacementIndex`, which holds the unit blocks:

1. A file block flagged `generated` is refused with `ValueError`: the document is skipped
   with `skip_reason`'s reason, never chunked (ING-245).
2. **Syntax mode**, when the file was parsed with its grammar and its error nodes cover at most
   `ingest.code.max_error_fraction` of its bytes (`ChunkSettings.max_error_fraction`; only a
   share above it falls back). The root's units are packed in order (step 5): a unit is added
   to the open chunk while the span stays at or below the target; a unit above the target and
   within the maximum stands alone, so nothing merges across a definition larger than the target
   and a definition that fits the maximum is never split (ING-240). A unit above the maximum is
   split (step 4): its members are packed the same way, the first member taking in the
   unit's start (its comments and signature) and the last its end (a closing brace); a unit
   with no member is split at line boundaries, the lines packed to the target and a line above
   the maximum cut by section 11 step 6 (`drafts.pack`, step 6).
3. **Fallback** (ING-243), for a file with no grammar (ING-246), an error-heavy file and a code
   block with no tree that passes the maximum: runs of non-blank lines packed to the target by
   section 11, steps 5 to 7 (`drafts.pack`); `symbol_path` null. A code block from another
   parser (a fenced block, a notebook cell) has no units and is one chunk when it fits the
   maximum (section 11, step 9).
4. **Emit.** Each chunk is an exact span of `text` with no whitespace at its edges (DAT-010);
   its placement is `drafts.placement_for` (lines; the symbol path of the innermost unit block
   holding it; the byte range of the original file), with `native` holding only `language`
   (ING-242). `heading_path` is empty (ING-244). The index header (ING-241, ING-244, TIR-027)
   is these lines, each left out when empty: `rel_path`, the symbol path, then the signature of
   every enclosing definition whose signature is not in the chunk's text, outermost first; so
   every piece of a split definition but the first carries the signatures, and a header is
   never part of `text`. None when no line remains.

Errors: `ValueError` for a caller's bug (a block that is not a code block or has no range; a
generated file; an index that does not hold the file's unit blocks), a per-document failure
(plan choice 15). Nothing here catches an exception.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

from retrellysrag.ingest.assemble import Assembled
from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.drafts import (
    ChunkDraft,
    ChunkSettings,
    PlacementIndex,
    Unit,
    pack,
    placement_for,
)
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.models.sizing import SizingTokenizer

__all__ = [
    "GENERATED_LINE_CHARS",
    "GRAMMAR_EXTRA",
    "GRAMMAR_MISSING_CODE",
    "MAX_NESTING",
    "SKIP_GENERATED",
    "SYNTAX_MAX_BYTES",
    "UnitRow",
    "UnitTableWriter",
    "chunk_code",
    "expand_units",
    "grammar_notice",
    "grammar_notice_message",
    "grammar_warning",
    "missing_grammars",
    "nested_unit",
    "skip_reason",
    "source_encoding",
    "unit_table",
]

GENERATED_LINE_CHARS: Final = 10_000  # ING-245 [CAL]: a longer line marks a generated file
# [CAL] (owner, U17-T2) a larger file is not parsed with its grammar and takes the fallback
# (ING-243): the syntax tree alone takes up to 145 bytes a byte of dense code and 545 for the
# densest measured, which no small multiple of the answer cap holds for a large file. Honest code
# at this size grew the parse 44 to 122 MiB, under a quarter of the 512 MiB memory room.
SYNTAX_MAX_BYTES: Final = 2 * 1024 * 1024
# Definitions nested deeper than this are statements (the parser's bound on the recursion of a
# hostile file); so units nest at most `MAX_NESTING` + 1 deep, which `expand_units` holds a
# child's table to (U18-R2).
MAX_NESTING: Final = 32  # [CAL]
SKIP_GENERATED: Final = "generated"  # ING-245's skip reason
GRAMMAR_EXTRA: Final = "codepack"  # the extra that adds grammars (spec 03 section 8.4)
GRAMMAR_MISSING_CODE: Final = "ING_GRAMMAR_MISSING"  # ING-246's notice (ING-352)

# Warnings of the code parser.
WARNING_GENERATED: Final = "generated"
WARNING_GRAMMAR_MISSING: Final = "grammar_missing"  # `grammar_missing=<language>`
WARNING_BYTES_UNAVAILABLE: Final = "byte_offsets_unavailable"
WARNING_SYNTAX_TOO_LARGE: Final = "syntax_too_large"  # over SYNTAX_MAX_BYTES: the fallback

# `native` keys of the file block and the unit blocks.
NATIVE_LANGUAGE: Final = "language"
NATIVE_ENCODING: Final = "encoding"
NATIVE_UNITS: Final = "units"
NATIVE_ERROR_FRACTION: Final = "error_fraction"
NATIVE_GRAMMAR: Final = "grammar"
NATIVE_GENERATED: Final = "generated"
NATIVE_UNIT: Final = "unit"
NATIVE_SIGNATURE: Final = "signature"
NATIVE_UNIT_TABLE: Final = "unit_table"  # the wire form of the unit blocks (U18-F1)
UNIT_PRELUDE: Final = "prelude"
UNIT_DEFINITION: Final = "definition"
UNIT_STATEMENT: Final = "statement"


def grammar_warning(language: str) -> str:
    """The parser's warning for a language whose grammar is missing (ING-246)."""
    return f"{WARNING_GRAMMAR_MISSING}={language}"


def missing_grammars(result: ParseResult) -> tuple[str, ...]:
    """The languages whose grammar the parse found missing, in order, each once (ING-246)."""
    prefix = f"{WARNING_GRAMMAR_MISSING}="
    found = (w[len(prefix) :] for w in result.warnings if w.startswith(prefix))
    return tuple(dict.fromkeys(found))


def grammar_notice(language: str) -> Notice:
    """ING-246's notice for `language`: the code `ING_GRAMMAR_MISSING`, its message naming the
    language and the extra that adds grammars (ING-352)."""
    return make_notice(GRAMMAR_MISSING_CODE, language=language, extra=GRAMMAR_EXTRA)


def grammar_notice_message(language: str) -> str:
    """The text of ING-246's notice for `language`, naming the extra that adds grammars."""
    return grammar_notice(language).message


def nested_unit(block: Block) -> bool:
    """Whether `block` is a unit block of a code file, part of its file block's code unit."""
    return block.kind == "code" and NATIVE_UNIT in block.native


def skip_reason(result: ParseResult) -> str | None:
    """`generated` when the code parser found the file generated or minified (ING-245)."""
    for b in result.blocks:
        if b.kind == "code" and b.native.get(NATIVE_GENERATED) is True:
            return SKIP_GENERATED
    return None


def source_encoding(blocks: Iterable[Block]) -> str | None:
    """The codec of the code file's bytes, for the version's `PlacementIndex`: the file block's
    `encoding`; None when it has none (no codec round-trips its bytes) or there is no code file,
    so that nothing inside a block is mapped to a byte (U18-F2)."""
    for b in blocks:
        if b.kind == "code" and not nested_unit(b):
            codec = b.native.get(NATIVE_ENCODING)
            return codec if isinstance(codec, str) else None
    return None


# --- the wire form of the unit blocks (U18-F1) ---------------------------------------------------

_KIND_CODES: Final = {UNIT_PRELUDE: "p", UNIT_DEFINITION: "d", UNIT_STATEMENT: "s"}
_CODE_KINDS: Final = {v: k for k, v in _KIND_CODES.items()}
_TABLE_KEYS: Final = frozenset(
    {"kind", "start", "length", "symbol", "symbols", "signature", "byte_shift", "byte_extra"}
)


@dataclass(frozen=True)
class UnitRow:
    """One unit block of a code file, as the parser found it."""

    kind: str  # UNIT_PRELUDE, UNIT_DEFINITION or UNIT_STATEMENT
    start: int
    end: int
    symbol: str | None
    signature: tuple[int, int] | None  # a definition's only
    byte_start: int | None
    byte_end: int | None


class UnitTableWriter:
    """Builds a `native.unit_table` one row at a time (`add`), so the parser never holds its
    units as objects: only the table's columns grow (U17-T2). `table` gives the table
    `unit_table` describes."""

    def __init__(self) -> None:
        self._with_bytes: bool | None = None  # set by the first row
        self._symbols: dict[str, int] = {}
        self._kinds: list[str] = []
        self._starts: list[int] = []
        self._lengths: list[int] = []
        self._symbol_ids: list[int] = []
        self._signatures: list[int] = []
        self._shifts: list[int] = []
        self._extras: list[int] = []
        self._prev_start = self._prev_shift = 0

    def __len__(self) -> int:
        return len(self._kinds)

    def add(
        self,
        kind: str,
        start: int,
        end: int,
        symbol: str | None,
        signature: tuple[int, int] | None,
        byte_start: int | None,
        byte_end: int | None,
    ) -> None:
        """One row, in document order, each parent before its children."""
        if self._with_bytes is None:
            self._with_bytes = byte_start is not None
        with_bytes = self._with_bytes
        self._kinds.append(_KIND_CODES[kind])
        self._starts.append(start - self._prev_start)
        self._prev_start = start
        self._lengths.append(end - start)
        symbols = self._symbols
        self._symbol_ids.append(
            0 if symbol is None else symbols.setdefault(symbol, len(symbols) + 1)
        )
        if kind == UNIT_DEFINITION:
            sig = signature
            self._signatures += [0, 0] if sig is None else [sig[0] - start, sig[1] - sig[0]]
        if (byte_start is None) != (not with_bytes) or (byte_end is None) != (not with_bytes):
            raise ValueError("every unit has a byte range or none does")
        if byte_start is not None and byte_end is not None:
            shift = byte_start - start
            self._shifts.append(shift - self._prev_shift)
            self._prev_shift = shift
            self._extras.append((byte_end - byte_start) - (end - start))

    def table(self) -> dict[str, object]:
        with_bytes = bool(self._with_bytes)
        return {
            "kind": "".join(self._kinds),
            "start": self._starts,
            "length": self._lengths,
            "symbol": self._symbol_ids,
            "symbols": list(self._symbols),
            "signature": self._signatures,
            "byte_shift": self._shifts if with_bytes else None,
            "byte_extra": self._extras if with_bytes else None,
        }


def unit_table(rows: Sequence[UnitRow]) -> dict[str, object]:
    """The `native.unit_table` of a file block: `rows` (in document order, each parent before
    its children) as columns. `kind` is one letter a unit (`p`, `d`, `s`); `start` each unit's
    start less the one before's; `length` its length; `symbol` an index into `symbols` (0 for
    none); `signature` two numbers a definition, its offset from the unit's start and its length
    (0 for none); `byte_shift` the change, from the unit before, of byte start less character
    start, and `byte_extra` byte length less character length, both null when no unit has a
    byte range. Every row has a byte range or none does."""
    writer = UnitTableWriter()
    for r in rows:
        writer.add(r.kind, r.start, r.end, r.symbol, r.signature, r.byte_start, r.byte_end)
    return writer.table()


def _ints(value: object, size: int, what: str) -> list[int]:
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f"unit_table.{what}: expected a list of {size} integers")
    for v in value:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"unit_table.{what}: expected integers")
    return value


def _check_forest(ranges: Sequence[tuple[int, int]]) -> None:
    """Refuse (`ValueError`) unit ranges, in document order, that are not a forest at most
    `MAX_NESTING` + 1 deep: a unit inside the one before is its child (as `_tree` reads it);
    any other unit must start at or after the end of every open unit it leaves, so siblings
    are in order and do not overlap. One pass with a stack, no text touched (U18-R2)."""
    stack: list[tuple[int, int]] = []
    for start, end in ranges:
        while stack and not (stack[-1][0] <= start and end <= stack[-1][1]):
            if start < stack[-1][1]:
                raise ValueError("unit_table: units that overlap without nesting")
            stack.pop()
        stack.append((start, end))
        if len(stack) > MAX_NESTING + 1:
            raise ValueError(f"unit_table: units nested deeper than {MAX_NESTING + 1}")


def _unit_blocks(file_block: Block, table: object, text: str | None) -> list[Block]:
    """The unit blocks `table` describes, checked against the file block and the text; raises
    `ValueError` for a table of the wrong shape, with a range outside the file block, or whose
    units do not nest (`_check_forest`). Every check runs before the first unit text is
    copied."""
    if not isinstance(table, dict) or set(table) != _TABLE_KEYS:
        raise ValueError(f"unit_table: expected exactly the fields {sorted(_TABLE_KEYS)}")
    cs, ce = file_block.char_start, file_block.char_end
    if text is None or cs is None or ce is None or not 0 <= cs <= ce <= len(text):
        raise ValueError("unit_table: the file block has no range in the result's text")
    kinds = table["kind"]
    if not isinstance(kinds, str) or any(k not in _CODE_KINDS for k in kinds):
        raise ValueError("unit_table.kind: expected one of p, d, s a unit")
    n = len(kinds)
    starts = _ints(table["start"], n, "start")
    lengths = _ints(table["length"], n, "length")
    symbol_ids = _ints(table["symbol"], n, "symbol")
    signatures = _ints(table["signature"], 2 * kinds.count("d"), "signature")
    symbols = table["symbols"]
    if not isinstance(symbols, list) or not all(isinstance(x, str) for x in symbols):
        raise ValueError("unit_table.symbols: expected a list of texts")
    shifts, extras = table["byte_shift"], table["byte_extra"]
    with_bytes = shifts is not None or extras is not None
    bs, be = file_block.byte_start, file_block.byte_end
    if with_bytes:
        shifts = _ints(shifts, n, "byte_shift")
        extras = _ints(extras, n, "byte_extra")
        if bs is None or be is None:
            raise ValueError("unit_table: byte ranges in a file block that has none")
    units = file_block.native.get(NATIVE_UNITS)
    if units is not None and units != n:
        raise ValueError("unit_table: not the file block's number of units")
    language = file_block.native.get(NATIVE_LANGUAGE)
    rows: list[tuple[int, int, dict[str, object], int | None, int | None]] = []
    start = shift = 0
    defs = 0
    for i, code in enumerate(kinds):
        start += starts[i]
        end = start + lengths[i]
        if not cs <= start <= end <= ce:
            raise ValueError("unit_table: a unit outside the file block")
        if not 0 <= symbol_ids[i] <= len(symbols):
            raise ValueError("unit_table.symbol: an index outside `symbols`")
        kind = _CODE_KINDS[code]
        native: dict[str, object] = {NATIVE_LANGUAGE: language, NATIVE_UNIT: kind}
        if kind == UNIT_DEFINITION:
            offset, length = signatures[2 * defs], signatures[2 * defs + 1]
            defs += 1
            if offset < 0 or length < 0 or offset + length > end - start:
                raise ValueError("unit_table.signature: outside its unit")
            if length:
                native[NATIVE_SIGNATURE] = [start + offset, start + offset + length]
        byte_start = byte_end = None
        if with_bytes:
            shift += shifts[i]
            byte_start = start + shift
            byte_end = byte_start + (end - start) + extras[i]
            if not bs <= byte_start <= byte_end <= be:  # type: ignore[operator]
                raise ValueError("unit_table: a byte range outside the file block's")
        rows.append((start, end, native, byte_start, byte_end))
    _check_forest([(r[0], r[1]) for r in rows])
    return [
        Block(
            "code",
            text[start:end],
            char_start=start,
            char_end=end,
            symbol_path=symbols[symbol_ids[i] - 1] if symbol_ids[i] else None,
            byte_start=byte_start,
            byte_end=byte_end,
            code_language=file_block.code_language,
            native=native,
        )
        for i, (start, end, native, byte_start, byte_end) in enumerate(rows)
    ]


def expand_units(result: ParseResult) -> ParseResult:
    """`result` with each code file block's `native.unit_table` rebuilt into its unit blocks,
    after the file block, and the table taken out of `native` (the wire form above). A result
    with no table is returned as it is. Raises `ValueError` for a table of the wrong shape (a
    malformed answer of the parse child)."""
    if not any(b.kind == "code" and NATIVE_UNIT_TABLE in b.native for b in result.blocks):
        return result
    blocks: list[Block] = []
    for b in result.blocks:
        if b.kind != "code" or NATIVE_UNIT_TABLE not in b.native:
            blocks.append(b)
            continue
        native = {k: v for k, v in b.native.items() if k != NATIVE_UNIT_TABLE}
        file_block = replace(b, native=native)
        blocks.append(file_block)
        blocks.extend(_unit_blocks(file_block, b.native[NATIVE_UNIT_TABLE], result.text))
    return replace(result, blocks=tuple(blocks))


# --- the unit tree -------------------------------------------------------------------------------


@dataclass
class _Node:
    start: int
    end: int
    definition: bool
    signature: tuple[int, int] | None
    children: list[_Node] = field(default_factory=list)


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    token_count: int
    flags: tuple[str, ...]
    enclosing: tuple[_Node, ...]  # the definitions that enclose it, outermost first


def _signature(block: Block) -> tuple[int, int] | None:
    value = block.native.get(NATIVE_SIGNATURE)
    if isinstance(value, list | tuple) and len(value) == 2:
        s, e = value
        if isinstance(s, int) and isinstance(e, int) and 0 <= s < e:
            return s, e
    return None


def _tree(units: Sequence[Block]) -> list[_Node]:
    """The unit blocks (in document order, each parent before its children) as a tree."""
    roots: list[_Node] = []
    stack: list[_Node] = []
    for b in units:
        assert b.char_start is not None and b.char_end is not None
        node = _Node(
            b.char_start,
            b.char_end,
            b.native.get(NATIVE_UNIT) == UNIT_DEFINITION,
            _signature(b),
        )
        while stack and not (stack[-1].start <= node.start and node.end <= stack[-1].end):
            stack.pop()
        (stack[-1].children if stack else roots).append(node)
        stack.append(node)
    return roots


# --- chunking ------------------------------------------------------------------------------------


class _Chunker:
    def __init__(self, text: str, tokens: SizingTokenizer, settings: ChunkSettings) -> None:
        self.text = text
        self.tokens = tokens
        self.settings = settings

    def count(self, start: int, end: int) -> int:
        return self.tokens.count(self.text[start:end])

    def packed(self, units: Sequence[Unit], enclosing: tuple[_Node, ...]) -> list[_Span]:
        return [
            _Span(p.start, p.end, p.token_count, p.flags, enclosing)
            for p in pack(self.text, units, self.tokens, self.settings)
        ]

    def runs(
        self, start: int, end: int, *, blank_lines: bool
    ) -> list[Unit]:  # lines, or runs of non-blank lines
        out: list[Unit] = []
        run: tuple[int, int] | None = None
        pos = start
        while pos < end:
            nl = self.text.find("\n", pos, end)
            line_end = end if nl < 0 else nl
            content = self.text[pos:line_end]
            if content.strip():
                s = pos + len(content) - len(content.lstrip())
                e = pos + len(content.rstrip())
                if blank_lines and run is not None:
                    run = (run[0], e)
                else:
                    if run is not None:
                        out.append(Unit(*run))
                    run = (s, e)
            elif run is not None:
                out.append(Unit(*run))
                run = None
            pos = line_end + 1
        if run is not None:
            out.append(Unit(*run))
        return out

    def emit(self, nodes: Sequence[_Node], enclosing: tuple[_Node, ...]) -> list[_Span]:
        """Step 5 over one container's units: a unit joins the open chunk while the span stays
        at or below the target, so a unit above the target stands alone; a unit above the
        maximum is split (step 4)."""
        target, maximum = self.settings.target, self.settings.maximum
        out: list[_Span] = []
        open_: _Span | None = None
        for node in nodes:
            n = self.count(node.start, node.end)
            if n > maximum:
                if open_ is not None:
                    out.append(open_)
                    open_ = None
                out.extend(self.split(node, enclosing))
            elif open_ is not None and (joined := self.count(open_.start, node.end)) <= target:
                open_ = replace(open_, end=node.end, token_count=joined)
            else:
                if open_ is not None:
                    out.append(open_)
                open_ = _Span(node.start, node.end, n, (), enclosing)
        if open_ is not None:
            out.append(open_)
        return out

    def split(self, node: _Node, enclosing: tuple[_Node, ...]) -> list[_Span]:
        inner = (*enclosing, node) if node.definition else enclosing
        if not node.children:  # step 6: at line boundaries, then section 11 step 6
            return self.packed(self.runs(node.start, node.end, blank_lines=False), inner)
        kids = list(node.children)
        kids[0] = replace(kids[0], start=node.start)
        kids[-1] = replace(kids[-1], end=node.end)
        return self.emit(kids, inner)


def _trimmed(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def chunk_code(
    block: Block,
    text: str,
    tokens: SizingTokenizer,
    settings: ChunkSettings,
    *,
    index: PlacementIndex | None = None,
    rel_path: str | None = None,
    section: int = 0,
) -> list[ChunkDraft]:
    """The chunks of one code block of the version (see the module docstring). `text` is the
    version's masked extracted text; `index` its `PlacementIndex` in the source encoding, built
    from the unmasked assembled text (bytes are counted over it, U18-R3). With no `index` one is
    built from `block` alone, which serves a block with no unit blocks; having only the masked
    text, it maps a byte at the block's edges and none inside it (exact or None, never wrong).
    `rel_path` is the first line of each index header; `section` the chunking section the block
    lies in."""
    start, end = block.char_start, block.char_end
    if block.kind != "code" or start is None or end is None or not 0 <= start <= end <= len(text):
        raise ValueError("chunk_code takes a code block with a range inside the text")
    native = block.native
    if native.get(NATIVE_GENERATED) is True:
        raise ValueError("a generated file is skipped (ING-245), never chunked")
    if index is None:  # the masked text alone: no byte is counted over it (U18-R3)
        index = PlacementIndex(Assembled(text, (block,)), encoding=None)
    language = block.code_language or native.get(NATIVE_LANGUAGE)
    expected = native.get(NATIVE_UNITS)
    units = [
        b
        for b in index.covered(start, end)
        if nested_unit(b)
        and b.char_start is not None
        and b.char_end is not None
        and start <= b.char_start
        and b.char_end <= end
    ]
    if expected is not None and len(units) != expected:
        raise ValueError(
            f"the index holds {len(units)} of the file's {expected} units; build it from the "
            "version's assembled blocks"
        )
    chunker = _Chunker(text, tokens, settings)
    fraction = native.get(NATIVE_ERROR_FRACTION)
    syntax = (
        bool(units)
        and isinstance(fraction, int | float)
        and fraction <= settings.max_error_fraction
    )
    if syntax:
        spans = chunker.emit(_tree(units), ())
    else:
        s, e = _trimmed(text, start, end)
        n = chunker.count(s, e)
        if expected is None and s < e and n <= settings.maximum:
            spans = [_Span(s, e, n, (), ())]  # a code block with no tree (section 11 step 9)
        else:
            spans = chunker.packed(chunker.runs(start, end, blank_lines=True), ())
    out: list[ChunkDraft] = []
    for span in spans:
        placement = placement_for(index, span.start, span.end)
        symbol = placement.symbol_path if syntax else None
        placement = replace(
            placement,
            symbol_path=symbol,
            native={NATIVE_LANGUAGE: language} if isinstance(language, str) else {},
        )
        lines = [rel_path, symbol] + [
            text[a.signature[0] : a.signature[1]]
            for a in span.enclosing
            if a.signature is not None and a.signature[0] < span.start
        ]
        header = "\n".join(line for line in lines if line) or None
        out.append(
            ChunkDraft(
                text=text[span.start : span.end],
                char_start=span.start,
                char_end=span.end,
                heading_path=(),
                block_type="code",
                index_header=header,
                token_count=span.token_count,
                placement=placement,
                flags=span.flags,
                section=section,
            )
        )
    return out
