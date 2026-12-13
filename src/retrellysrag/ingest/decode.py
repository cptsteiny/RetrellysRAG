"""Decoding a text file's bytes (spec 03 ING-104): the byte-order mark, then UTF-8, then
`charset-normalizer`. This module is the one wrapper of `charset-normalizer` (MST-041).

1. A byte-order mark (UTF-32 before UTF-16, whose mark is a prefix of UTF-32 LE's) chooses the
   codec, and the mark is dropped.
2. Otherwise bytes that are valid UTF-8 are UTF-8.
3. Otherwise `charset-normalizer`'s best guess decides. When it finds none (bytes that read as
   binary), UTF-8 is used.

Bytes the chosen codec cannot decode become U+FFFD, one per undecodable sequence (Python's
`replace` rule), and are counted; a U+FFFD the file itself holds is text and is not counted.
"""

from __future__ import annotations

import codecs
from contextvars import ContextVar

from charset_normalizer import from_bytes

__all__ = ["decode"]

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


def decode(data: bytes) -> tuple[str, int]:
    """The text of `data` and the number of undecodable sequences replaced by U+FFFD."""
    for bom, codec in _BOMS:
        if data.startswith(bom):
            return _decode_counted(data[len(bom) :], codec)
    try:
        return data.decode("utf-8"), 0
    except UnicodeDecodeError:
        pass
    return _decode_counted(data, _guess_encoding(data) or "utf-8")
