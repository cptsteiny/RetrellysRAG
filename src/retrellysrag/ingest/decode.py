"""Decoding a text file's bytes (spec 03 ING-104): the byte-order mark, then UTF-8, then
`charset-normalizer`. This module is the one wrapper of `charset-normalizer` (MST-041).

1. A byte-order mark (UTF-32 before UTF-16, whose mark is a prefix of UTF-32 LE's) chooses the
   codec, and the mark is dropped.
2. Otherwise bytes that are valid UTF-8 are UTF-8.
3. Otherwise the bytes are decoded as UTF-8 with replacement. That result is kept when its code
   points at or above U+0080, U+FFFD not counted, are more than its U+FFFD `[CAL]` (CH-085): a
   UTF-8 file with a stray byte keeps its text.
4. Otherwise, a tie included, `charset-normalizer`'s best guess decides. When it finds none
   (bytes that read as binary), the UTF-8 result of step 3 is kept.

Bytes the chosen codec cannot decode become U+FFFD, one per undecodable sequence (Python's
`replace` rule: for UTF-8, each maximal invalid subpart as the Unicode standard defines it), and
are counted; a U+FFFD the file itself holds is text and is not counted.
"""

from __future__ import annotations

import codecs
from contextvars import ContextVar

from charset_normalizer import from_bytes

__all__ = ["decode", "decode_with_codec"]

# UTF-32 LE's mark begins with UTF-16 LE's, so the longer marks are tried first.
_BOMS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)

_HANDLER = "retrellysrag.ingest.count_replace"
_count: ContextVar[list[int] | None] = ContextVar("retrellysrag_decode_count", default=None)


def _count_replace(exc: UnicodeError) -> tuple[str, int]:
    if not isinstance(exc, UnicodeDecodeError):
        raise exc
    tally = _count.get()
    if tally is not None:
        tally[0] += 1
    return "\ufffd", exc.end


codecs.register_error(_HANDLER, _count_replace)


def _decode_counted(data: bytes, codec: str) -> tuple[str, int]:
    tally = [0]
    token = _count.set(tally)
    try:
        text = data.decode(codec, errors=_HANDLER)
    finally:
        _count.reset(token)
    return text, tally[0]


def _guess_encoding(data: bytes) -> str | None:
    """`charset-normalizer`'s best encoding for `data`, or None when it finds none."""
    best = from_bytes(data).best()
    return None if best is None else best.encoding


def decode_with_codec(data: bytes) -> tuple[str, int, str]:
    """The text of `data`, the number of undecodable sequences replaced by U+FFFD, and the codec
    the text was decoded with (the byte-order mark's, `utf-8`, or `charset-normalizer`'s guess).
    The detector runs at most once (U18 reading 5)."""
    for bom, codec in _BOMS:
        if data.startswith(bom):
            return (*_decode_counted(data[len(bom) :], codec), codec)
    try:
        return data.decode("utf-8"), 0, "utf-8"
    except UnicodeDecodeError:
        pass
    text, replaced = _decode_counted(data, "utf-8")
    # Every U+FFFD of the result is weighed, one the file holds included (ING-104: "its U+FFFD
    # count"); only the replacements are counted.
    if sum(1 for ch in text if ch >= "\x80" and ch != "\ufffd") > text.count("\ufffd"):
        return text, replaced, "utf-8"
    guess = _guess_encoding(data)
    if guess is None:
        return text, replaced, "utf-8"
    return (*_decode_counted(data, guess), guess)


def decode(data: bytes) -> tuple[str, int]:
    """The text of `data` and the number of undecodable sequences replaced by U+FFFD."""
    text, replaced, _ = decode_with_codec(data)
    return text, replaced
