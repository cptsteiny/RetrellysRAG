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
  piece cut inside a unit maps to the bytes of the original file (ING-242, DAT-103).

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
from retrellysrag.models.sizing import SizingTokenizer

__all__ = [
    "GENERATED_LINE_CHARS",
    "GRAMMAR_EXTRA",
    "SKIP_GENERATED",
    "chunk_code",
    "grammar_notice_message",
    "grammar_warning",
    "missing_grammars",
    "nested_unit",
    "skip_reason",
    "source_encoding",
]

GENERATED_LINE_CHARS: Final = 10_000  # ING-245 [CAL]: a longer line marks a generated file
SKIP_GENERATED: Final = "generated"  # ING-245's skip reason
GRAMMAR_EXTRA: Final = "codepack"  # the extra that adds grammars (spec 03 section 8.4)

# Warnings of the code parser.
WARNING_GENERATED: Final = "generated"
WARNING_GRAMMAR_MISSING: Final = "grammar_missing"  # `grammar_missing=<language>`
WARNING_BYTES_UNAVAILABLE: Final = "byte_offsets_unavailable"

# `native` keys of the file block and the unit blocks.
NATIVE_LANGUAGE: Final = "language"
NATIVE_ENCODING: Final = "encoding"
NATIVE_UNITS: Final = "units"
NATIVE_ERROR_FRACTION: Final = "error_fraction"
NATIVE_GRAMMAR: Final = "grammar"
NATIVE_GENERATED: Final = "generated"
NATIVE_UNIT: Final = "unit"
NATIVE_SIGNATURE: Final = "signature"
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


def grammar_notice_message(language: str) -> str:
    """The text of ING-246's notice for `language`, naming the extra that adds grammars."""
    return (
        f"No grammar for {language} is installed, so its files were chunked at blank lines "
        f"without symbols; the [{GRAMMAR_EXTRA}] extra adds grammars for more languages."
    )


def nested_unit(block: Block) -> bool:
    """Whether `block` is a unit block of a code file, part of its file block's code unit."""
    return block.kind == "code" and NATIVE_UNIT in block.native


def skip_reason(result: ParseResult) -> str | None:
    """`generated` when the code parser found the file generated or minified (ING-245)."""
    for b in result.blocks:
        if b.kind == "code" and b.native.get(NATIVE_GENERATED) is True:
            return SKIP_GENERATED
    return None


def source_encoding(blocks: Iterable[Block]) -> str:
    """The codec of the code file's bytes, for the version's `PlacementIndex`: the file block's
    `encoding`, else UTF-8."""
    for b in blocks:
        if b.kind == "code" and not nested_unit(b):
            codec = b.native.get(NATIVE_ENCODING)
            if isinstance(codec, str):
                return codec
    return "utf-8"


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
    version's (masked) extracted text; `index` its `PlacementIndex` in the source encoding
    (built from `block` alone when None, which serves a block with no unit blocks); `rel_path`
    the first line of each index header; `section` the chunking section the block lies in."""
    start, end = block.char_start, block.char_end
    if block.kind != "code" or start is None or end is None or not 0 <= start <= end <= len(text):
        raise ValueError("chunk_code takes a code block with a range inside the text")
    native = block.native
    if native.get(NATIVE_GENERATED) is True:
        raise ValueError("a generated file is skipped (ING-245), never chunked")
    if index is None:
        encoding = native.get(NATIVE_ENCODING)
        index = PlacementIndex(
            Assembled(text, (block,)), encoding=encoding if isinstance(encoding, str) else "utf-8"
        )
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
