"""The plain-text parser: `.txt`, `.log`, `.rst` and unknown-extension text (spec 03 section 8.3,
"Plain text, logs"; ING-023, ING-104, ING-110, ING-111; spec 01 DAT-126).

The extracted text is the decoded file text (`ingest.decode`: BOM, UTF-8, `charset-normalizer`)
with `\\r\\n` and `\\r` turned into `\\n`, so line numbers are the file's. One `paragraph` block
covers each run of non-blank lines, from the first character of its first line to the last
character of its last line; a blank line is empty or holds only whitespace. The count of
undecodable sequences replaced by U+FFFD is reported as the warning `decode_replaced=<n>`.
Secrets are masked later, on the extracted text (step 5, DAT-126).
"""

from __future__ import annotations

from dataclasses import dataclass

from retrellysrag.ingest.blocks import Block, ParseResult
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import ParseOptions

__all__ = ["TextParser", "create_parser"]


def _paragraphs(text: str) -> list[Block]:
    blocks: list[Block] = []
    start: int | None = None  # start of the current run of non-blank lines
    end = 0  # end of the last non-blank line seen
    pos = 0
    for line in text.split("\n"):
        line_end = pos + len(line)
        if line.strip():
            if start is None:
                start = pos
            end = line_end
        elif start is not None:
            blocks.append(
                Block(kind="paragraph", text=text[start:end], char_start=start, char_end=end)
            )
            start = None
        pos = line_end + 1
    if start is not None:
        blocks.append(Block(kind="paragraph", text=text[start:end], char_start=start, char_end=end))
    return blocks


@dataclass(frozen=True)
class TextParser:
    name: str = "text"
    version: str = "1"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        decoded, replaced = decode(data)
        text = decoded.replace("\r\n", "\n").replace("\r", "\n")
        return ParseResult(
            blocks=tuple(_paragraphs(text)),
            text=text,
            capabilities=frozenset({"has_char_offsets"}),
            warnings=(f"decode_replaced={replaced}",) if replaced else (),
        )


def create_parser(format_id: str) -> TextParser:
    return TextParser()
