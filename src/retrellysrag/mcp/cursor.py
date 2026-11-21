"""The opaque cursor of a paged tool (API-070).

Bytes: a version byte ``\\x01``, the tool name, ``\\x00``, the first 16 hex characters of the
SHA-256 of the call's other parameters, ``\\x00``, and the position as canonical JSON; the
whole in base64url without padding, at most 512 characters. A cursor is not signed: it ties a
position to one tool and one set of parameters, and is no access control.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping

from retrellysrag.model.errors import make_error
from retrellysrag.model.ids import canonical_json, sha256_hex

__all__ = ["CURSOR_MAX_CHARS", "decode_cursor", "encode_cursor"]

CURSOR_MAX_CHARS = 512
_VERSION = b"\x01"
_ALPHABET = re.compile(r"[A-Za-z0-9_-]+")
_HASH = re.compile(rb"[0-9a-f]{16}")


def _params_hash(params: Mapping[str, object]) -> str:
    rest = {k: v for k, v in params.items() if k != "cursor"}
    return sha256_hex(canonical_json(rest).encode("utf-8"))[:16]


def encode_cursor(tool: str, params: Mapping[str, object], position: object) -> str:
    """The cursor for ``position`` of this call. ``params`` may hold the old ``cursor``."""
    raw = (
        _VERSION
        + tool.encode("utf-8")
        + b"\x00"
        + _params_hash(params).encode("ascii")
        + b"\x00"
        + canonical_json(position).encode("utf-8")
    )
    text = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    if len(text) > CURSOR_MAX_CHARS:
        raise ValueError("cursor position is too large")
    return text


def decode_cursor(cursor: str, tool: str, params: Mapping[str, object]) -> object:
    """The position in ``cursor``; ``API_CURSOR_INVALID`` for any mismatch or damage."""
    try:
        return _decode(cursor, tool, params)
    except (ValueError, binascii.Error):
        raise make_error("API_CURSOR_INVALID") from None


def _decode(cursor: str, tool: str, params: Mapping[str, object]) -> object:
    if not isinstance(cursor, str) or len(cursor) > CURSOR_MAX_CHARS:
        raise ValueError("length")
    if _ALPHABET.fullmatch(cursor) is None:
        raise ValueError("alphabet")
    raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
    if raw[:1] != _VERSION:
        raise ValueError("version")
    name, hash16, position = raw[1:].split(b"\x00", 2)
    if name != tool.encode("utf-8") or _HASH.fullmatch(hash16) is None:
        raise ValueError("tool")
    if hash16.decode("ascii") != _params_hash(params):
        raise ValueError("parameters")
    return json.loads(position.decode("utf-8"))
