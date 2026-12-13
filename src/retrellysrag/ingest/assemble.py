"""The assembler: one extracted text, every block with its character and line ranges (spec 03
ING-110; spec 01 DAT-100, DAT-101, DAT-104, DAT-124).

When a parser supplies `ParseResult.text`, its blocks carry offsets into it; the assembler keeps
the text and checks that each block's offsets hold exactly the block's text. Otherwise the
assembler builds the text: block texts joined by a blank line, except consecutive list items and
consecutive blocks of one table (the same `table_id`), joined by `\\n`. A block's `\\r\\n` and `\\r`
become `\\n`, so `\\n` is the only line break (DAT-101), and its regions' character ranges move
with the text, covering the same characters. A block with empty text adds no separator: it
takes the zero-width range where the text stood when it came.

Offsets count code points from 0, end exclusive (DAT-100). Lines are 1-based and inclusive: a
block starts on the line holding its first character and ends on the line holding its last; an
empty block's lines are those of its position. Only `\\n` breaks a line. A line number never
exceeds the text's `line_count` (DAT-104), so a zero-width block after a final `\\n` names the
last line; the empty text has no lines, and its blocks have none.

For converted formats the lines so counted refer to the extracted text, not to the original
file (DAT-124); for the formats whose parser supplies the file's text they are the file's.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace

from retrellysrag.ingest.blocks import Block, ParseResult

__all__ = ["Assembled", "assemble", "line_count"]


@dataclass(frozen=True)
class Assembled:
    """The extracted text and every block with its char and line ranges."""

    text: str
    blocks: tuple[Block, ...]

    @property
    def line_count(self) -> int:
        return line_count(self.text)


def line_count(text: str) -> int:
    """DAT-104: 0 for the empty text; else one more than the `\\n` count, except that a final
    `\\n` ends a line and opens none."""
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def _normalize(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_block(block: Block) -> Block:
    """The block with its text's `\r\n` and `\r` turned into `\n`, and each region's range
    moved to the same characters of the new text: an offset loses one for each `\r\n` whose
    `\n` lies before it (a lone `\r` keeps its length)."""
    text = _normalize(block.text)
    if text == block.text:
        return block
    if not block.regions:
        return replace(block, text=text)
    # The old index of each `\n` that a `\r\n` loses.
    dropped = [i + 1 for i in range(len(block.text) - 1) if block.text[i : i + 2] == "\r\n"]

    def moved(offset: int | None) -> int | None:
        return None if offset is None else offset - bisect_left(dropped, offset)

    regions = tuple(
        replace(r, char_start=moved(r.char_start), char_end=moved(r.char_end))
        for r in block.regions
    )
    return replace(block, text=text, regions=regions)


def _joined_by_newline(prev: Block, block: Block) -> bool:
    if prev.kind == "list_item" and block.kind == "list_item":
        return True
    return (
        prev.kind == "table"
        and block.kind == "table"
        and prev.table_id is not None
        and prev.table_id == block.table_id
    )


def _build(result: ParseResult) -> tuple[str, list[Block]]:
    parts: list[str] = []
    length = 0
    placed: list[Block] = []
    prev: Block | None = None  # the last block with text
    for block in map(_normalize_block, result.blocks):
        text = block.text
        if not text:
            placed.append(replace(block, text="", char_start=length, char_end=length))
            continue
        if prev is not None:
            sep = "\n" if _joined_by_newline(prev, block) else "\n\n"
            parts.append(sep)
            length += len(sep)
        placed.append(replace(block, text=text, char_start=length, char_end=length + len(text)))
        parts.append(text)
        length += len(text)
        prev = block
    return "".join(parts), placed


def _check_supplied(result: ParseResult, text: str) -> list[Block]:
    if "\r" in text:
        raise ValueError("the supplied text holds a line break other than \\n (DAT-101)")
    for i, block in enumerate(result.blocks):
        start, end = block.char_start, block.char_end
        if start is None or end is None:
            raise ValueError(f"block {i}: no offsets into the supplied text (ING-110)")
        if not 0 <= start <= end <= len(text):
            raise ValueError(f"block {i}: offsets outside the supplied text")
        if text[start:end] != block.text:
            raise ValueError(f"block {i}: its offsets do not hold its text")
    return list(result.blocks)


def assemble(result: ParseResult) -> Assembled:
    """The extracted text of `result` and its blocks with char and line ranges (ING-110).

    Raises `ValueError` when a parser supplies text and a block's offsets are missing, outside
    the text or do not hold the block's text, or the text holds a `\\r`."""
    if result.text is not None:
        text = result.text
        blocks = _check_supplied(result, text)
    else:
        text, blocks = _build(result)
    newlines = [i for i, ch in enumerate(text) if ch == "\n"]
    last = line_count(text)

    def line_of(offset: int) -> int:
        # 1 + the number of `\n` strictly before `offset`, kept within the text's lines.
        return min(1 + bisect_right(newlines, offset - 1), last)

    out: list[Block] = []
    for block in blocks:
        start, end = block.char_start, block.char_end
        assert start is not None and end is not None
        if last == 0:
            out.append(replace(block, line_start=None, line_end=None))
            continue
        first = line_of(start)
        final = line_of(end - 1) if end > start else first
        out.append(replace(block, line_start=first, line_end=final))
    return Assembled(text=text, blocks=tuple(out))
