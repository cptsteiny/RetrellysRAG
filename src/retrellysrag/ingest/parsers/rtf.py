"""The RTF parser (spec 03 section 8.3 "RTF"; ING-103, ING-104, ING-110, ING-111; spec 01
DAT-126, section 7.2).

`striprtf` turns the file into plain text (destinations such as the font table and the info group
are dropped, `\\par` and `\\line` become `\\n`); `ParseResult.text` is that text with `\\n`
endings, and a `paragraph` block covers each run of non-blank lines, with offsets into it and
nothing else (the format has no page, region, heading or table). The format's title and author
are not among ING-170's sources, so none is given (DAT-003).

**Errors.** A file whose first characters are not `{\\rtf` is `ING_PARSE_FAILED` with
`detail.cause` `not_rtf`; `ValueError`, which `striprtf` raises for a code point outside Unicode,
is `malformed_rtf`. Any other exception keeps its own type, and the parse child then answers
`ING_PARSE_FAILED` without its text (ING-103). A file whose groups do not balance (the usual
sign of a truncated file) is read as far as the library reads it, with the warning
`rtf_unbalanced_groups`. Escaped braces, hex escapes and the raw bytes of `\\binN` are not
groups. Bytes the library's code page cannot decode become U+FFFD and join the count of
`decode_replaced=<n>` (ING-104).
"""

from __future__ import annotations

import importlib.metadata
import re
from dataclasses import dataclass

from retrellysrag.ingest.blocks import ParseResult
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers.text import _paragraphs
from retrellysrag.model.errors import RagError, make_error

__all__ = ["RtfParser", "create_parser"]

PARSER_REVISION = "1"
_HEADER = re.compile(r"\{\\rtf")
_WORD = re.compile(r"([A-Za-z]+)(-?\d+)?")


def _failed(cause: str) -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": cause})


def _balanced(text: str) -> bool:
    """True when every group closes and none closes twice."""
    depth = 0
    i, n = 0, len(text)
    while i < n:
        char = text[i]
        if char == "\\":
            if i + 1 >= n:
                break
            nxt = text[i + 1]
            word = _WORD.match(text, i + 1) if nxt.isascii() and nxt.isalpha() else None
            if word is None:
                i += 2  # an escaped character: \{ \} \\ \* \'
                continue
            i = word.end()
            if i < n and text[i] == " ":
                i += 1  # the delimiter that ends a control word
            if word.group(1) == "bin" and word.group(2) is not None:
                i += max(int(word.group(2)), 0)  # raw bytes: braces inside are data
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _library_version() -> str:
    try:
        return importlib.metadata.version("striprtf")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


@dataclass(frozen=True)
class RtfParser:
    name: str = "striprtf"
    version: str = f"{PARSER_REVISION}+{_library_version()}"

    def parse(self, data: bytes, options: ParseOptions) -> ParseResult:
        from striprtf.striprtf import rtf_to_text

        decoded, replaced = decode(data)
        if _HEADER.match(decoded.lstrip(" \t\r\n\f\v")) is None:
            raise _failed("not_rtf")
        try:
            plain = rtf_to_text(decoded, errors="replace")
        except ValueError:
            raise _failed("malformed_rtf") from None
        replaced += max(plain.count("�") - decoded.count("�"), 0)
        text = plain.replace("\r\n", "\n").replace("\r", "\n")
        warnings = [f"decode_replaced={replaced}"] if replaced else []
        if not _balanced(decoded):
            warnings.append("rtf_unbalanced_groups")
        return ParseResult(
            blocks=tuple(_paragraphs(text)),
            text=text,
            capabilities=FORMATS["rtf"].capabilities,
            warnings=tuple(warnings),
        )


def create_parser(format_id: str) -> RtfParser:
    if format_id != "rtf":
        raise LookupError(f"the rtf module has no parser for {format_id!r}")
    return RtfParser()
