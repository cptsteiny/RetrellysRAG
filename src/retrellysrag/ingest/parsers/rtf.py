"""The RTF parser (spec 03 section 8.3 "RTF"; ING-103, ING-104, ING-110, ING-111; spec 01
DAT-126, section 7.2).

`striprtf` turns the file into plain text (destinations such as the font table and the info group
are dropped, `\\par` and `\\line` become `\\n`); `ParseResult.text` is that text with `\\n`
endings, and a `paragraph` block covers each run of non-blank lines, with offsets into it and
nothing else (the format has no page, region, heading or table). The format's title and author
are not among ING-170's sources, so none is given (DAT-003).

**Hidden text** (ING-095; owner, U17-F12): text formatted hidden (`\\v`, ended by `\\v0`,
`\\plain` or the end of its group) is removed before the library reads the file, as Word's
hidden runs are. Each hidden run that held text counts once in the warning `hidden_dropped=<n>`,
and the paragraph that lost it carries `native.flags = ["hidden_text_dropped"]` (for a
paragraph that vanished whole, the paragraphs before and after it do). The file is read as the
library reads it (the same tokens; a group that starts a destination the library drops, such as
the style sheet, or a `\\*` group, is left alone and not counted). A file with no `\\v`
control word is passed to the library unchanged. A control word's parameter is at most 10
digits, as the library reads it (U17-F14).

**Errors.** A file whose first characters are not `{\\rtf` is `ING_PARSE_FAILED` with
`detail.cause` `not_rtf`; `ValueError`, which `striprtf` raises for a code point outside Unicode,
is `malformed_rtf`. Any other exception keeps its own type, and the parse child then answers
`ING_PARSE_FAILED` without its text (ING-103). A file whose groups do not balance (the usual
sign of a truncated file) is read as far as the library reads it, with the warning
`rtf_unbalanced_groups`. Escaped braces, hex escapes and the raw bytes of `\\binN` are not
groups, in the balance check and in the hidden-text walk (U17-R8); inside hidden text those bytes
are dropped with the run and count as its text (U17-S3). Control words are case-sensitive, as in
RTF: `\\BIN` is an unknown word, not `\\bin`. Bytes the library's code page
cannot decode become U+FFFD and join the count of `decode_replaced=<n>` (ING-104).
"""

from __future__ import annotations

import importlib.metadata
import re
from bisect import bisect_right
from dataclasses import dataclass

from retrellysrag.ingest.blocks import Block, ParseResult, superseded
from retrellysrag.ingest.decode import decode
from retrellysrag.ingest.formats import FORMATS, ParseOptions
from retrellysrag.ingest.parsers.text import _paragraphs
from retrellysrag.model.errors import RagError, make_error

__all__ = ["RtfParser", "create_parser"]

PARSER_REVISION = "4"
FLAG_HIDDEN = "hidden_text_dropped"  # ING-095
_HEADER = re.compile(r"\{\\rtf")
_WORD = re.compile(r"([A-Za-z]+)(-?\d{1,10})?")
# The library's own tokens (`striprtf.striprtf.PATTERN`): a control word with its parameter and
# delimiter, a hex escape, a control symbol, a brace, line breaks (ignored), any other character.
_TOKEN = re.compile(
    r"\\([a-z]{1,32})(-?\d{1,10})?[ ]?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|([\r\n]+)|(.)",
    re.IGNORECASE,
)
_HIDDEN_ON = re.compile(r"\\v(?![A-Za-z])")
# Control words and symbols that write a character the reader sees (dropped inside hidden text);
# the paragraph, line, row and cell breaks are kept, so the paragraphs keep their shape.
_TEXT_WORDS = frozenset(
    {
        "tab", "emdash", "endash", "emspace", "enspace", "qmspace", "bullet", "lquote", "rquote",
        "ldblquote", "rdblquote", "u",
    }
)  # fmt: skip
_TEXT_SYMBOLS = frozenset("~{}\\-_")
_BLANK_WORDS = frozenset({"tab", "emspace", "enspace", "qmspace"})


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


def _sentinel(text: str) -> str:
    """A private-use character the text does not hold, which marks where hidden text was; ""
    when the text holds every one (the runs are then dropped and counted, never flagged)."""
    held = set(text)
    for first, last in ((0xE000, 0xF8FF), (0xF0000, 0xFFFFD), (0x100000, 0x10FFFD)):
        for code in range(first, last + 1):
            if chr(code) not in held:
                return chr(code)
    return ""


def _drop_hidden(text: str, sentinel: str) -> tuple[str, int]:
    """`text` with its hidden runs removed, a `sentinel` where each run that held text was, and
    the number of those runs. Read with the library's tokens and its destination rule; the data
    of `\\binN` is skipped (U17-R8)."""
    from striprtf.striprtf import destinations

    out: list[str] = []
    stack: list[tuple[bool, bool]] = []
    hidden = ignorable = False
    run_at: int | None = None  # the index in `out` reserved for the open run's sentinel
    run_text = False
    count = 0

    def close() -> None:
        nonlocal run_at, run_text, count
        if run_at is not None and run_text:
            out[run_at] = sentinel
            count += 1
        run_at, run_text = None, False

    pos, n = 0, len(text)
    while pos < n:
        token = _TOKEN.match(text, pos)
        assert (
            token is not None
        )  # `(.)` takes any character but a line break, which `[\r\n]+` takes
        pos = token.end()
        word, arg, hex_, symbol, brace, _, char = token.groups()
        if word == "bin" and arg is not None:
            # `\binN` (lower case only, as RTF and `_balanced` read it): the N characters after
            # it are data, never groups (U17-R8). In hidden text they are dropped with the run
            # and count as its text (U17-S3); elsewhere they are kept as they are.
            data_end = min(pos + max(int(arg), 0), n)
            if hidden and not ignorable:
                if run_at is None:
                    run_at = len(out)
                    out.append("")
                run_text = run_text or data_end > pos
            else:
                out.append(text[token.start() : data_end])
            pos = data_end
            if not hidden:
                close()
            continue
        drop = False
        visible = False
        if brace == "{":
            stack.append((hidden, ignorable))
        elif brace == "}":
            if stack:
                hidden, ignorable = stack.pop()
        elif word is not None:
            if word in destinations:
                ignorable = True
            elif not ignorable and word == "v":
                hidden = arg is None or int(arg) != 0
            elif not ignorable and word == "plain":
                hidden = False
            elif hidden and not ignorable and word in _TEXT_WORDS:
                drop, visible = True, word not in _BLANK_WORDS
        elif symbol is not None:
            if symbol == "*":
                ignorable = True
            elif hidden and not ignorable and symbol in _TEXT_SYMBOLS:
                drop, visible = True, True
        elif hex_ is not None or char is not None:
            if hidden and not ignorable:
                drop, visible = True, hex_ is not None or not char.isspace()
        if drop:
            if run_at is None:
                run_at = len(out)
                out.append("")
            run_text = run_text or visible
        else:
            out.append(token.group())
        if not hidden:
            close()
    close()
    return "".join(out), count


def _flagged(blocks: list[Block], marks: list[int]) -> list[Block]:
    """`blocks` with the flag of ING-095 on each block a mark falls in; a mark between blocks
    flags the block before and the block after it. `marks` are in order; the blocks too."""
    starts = [b.char_start or 0 for b in blocks]
    hit: set[int] = set()
    for mark in marks:
        at = bisect_right(starts, mark) - 1  # the last block starting at or before the mark
        if at >= 0 and mark <= (blocks[at].char_end or 0):
            hit.add(at)
        else:
            hit.update(i for i in (at, at + 1) if 0 <= i < len(blocks))
    return [
        superseded(b, native={**b.native, "flags": [FLAG_HIDDEN]}) if i in hit else b
        for i, b in enumerate(blocks)
    ]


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
        source, hidden, sentinel = decoded, 0, ""
        if _HIDDEN_ON.search(decoded):  # ING-095: hidden text is removed first
            sentinel = _sentinel(decoded)
            source, hidden = _drop_hidden(decoded, sentinel)
        try:
            plain = rtf_to_text(source, errors="replace")
        except ValueError:
            raise _failed("malformed_rtf") from None
        replaced += max(plain.count("\ufffd") - decoded.count("\ufffd"), 0)
        text = plain.replace("\r\n", "\n").replace("\r", "\n")
        marks: list[int] = []
        if sentinel:
            parts = text.split(sentinel)
            for part in parts[:-1]:
                marks.append((marks[-1] if marks else 0) + len(part))
            text = "".join(parts)
        warnings = [f"decode_replaced={replaced}"] if replaced else []
        if not _balanced(decoded):
            warnings.append("rtf_unbalanced_groups")
        if hidden:
            warnings.append(f"hidden_dropped={hidden}")
        return ParseResult(
            blocks=tuple(_flagged(_paragraphs(text), marks)),
            text=text,
            capabilities=FORMATS["rtf"].capabilities,
            warnings=tuple(warnings),
        )


def create_parser(format_id: str) -> RtfParser:
    if format_id != "rtf":
        raise LookupError(f"the rtf module has no parser for {format_id!r}")
    return RtfParser()
