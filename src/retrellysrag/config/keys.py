"""Configuration key syntax and the TOML and JSON value mapping (spec 12 CFG-040 to CFG-043).

A key is dot-separated segments. A segment is bare (``A-Za-z0-9_-``) or quoted with TOML
basic-string (``"..."``) or literal (``'...'``) syntax. The canonical form quotes a segment
only when it must. Values map between TOML and JSON as CFG-042 says: bool, integer, float,
string, array and table; a ``date`` is a TOML local date or the JSON string ``YYYY-MM-DD``;
null is never a value.
"""

from __future__ import annotations

import math
import re
import tomllib
from collections.abc import Mapping, MutableMapping, Sequence
from datetime import date, datetime, time
from typing import Literal

KeyType = Literal["bool", "int", "number", "text", "enum", "date", "list", "table"]

_BARE = re.compile(r"[A-Za-z0-9_-]+")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


class KeyValueError(ValueError):
    """A value does not fit a key type. ``expected`` says what would (CFG-121 ``detail``)."""

    def __init__(self, expected: str) -> None:
        super().__init__(expected)
        self.expected = expected


# --- Key syntax -----------------------------------------------------------------------------


def _quote(segment: str) -> str:
    out = []
    for ch in segment:
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def canonical_key(segments: Sequence[str]) -> str:
    """The canonical text of a key: a segment is quoted only when it holds a ``.`` or a
    character outside ``A-Za-z0-9_-`` (CFG-040)."""
    if not segments:
        raise ValueError("a key needs at least one segment")
    return ".".join(s if _BARE.fullmatch(s) else _quote(s) for s in segments)


def _decode_basic(token: str) -> str:
    # The TOML parser decodes the escapes, so a quoted segment means what a file says.
    try:
        doc = tomllib.loads(f"{token} = 0")
    except tomllib.TOMLDecodeError as exc:
        raise ValueError("invalid quoted key segment") from exc
    (decoded,) = doc
    return decoded


def parse_key(text: str) -> tuple[str, ...]:
    """Parse key text with the TOML key grammar (CFG-040). Raises ``ValueError``."""
    segments: list[str] = []
    i, n = 0, len(text)

    def skip_ws() -> None:
        nonlocal i
        while i < n and text[i] in " \t":
            i += 1

    while True:
        skip_ws()
        if i >= n:
            raise ValueError("empty key segment")
        ch = text[i]
        if ch in "\"'":
            j = i + 1
            while j < n and text[j] != ch:
                j += 2 if (ch == '"' and text[j] == "\\") else 1
            if j >= n:
                raise ValueError("unterminated quoted key segment")
            token = text[i : j + 1]
            if "\n" in token or "\r" in token:
                raise ValueError("a key segment cannot hold a line break")
            segments.append(token[1:-1] if ch == "'" else _decode_basic(token))
            i = j + 1
        else:
            m = _BARE.match(text, i)
            if m is None:
                raise ValueError("invalid key segment")
            segments.append(m.group())
            i = m.end()
        skip_ws()
        if i >= n:
            return tuple(segments)
        if text[i] != ".":
            raise ValueError("expected '.' between key segments")
        i += 1


def toml_get(doc: Mapping[str, object], segments: Sequence[str]) -> object:
    """The value at ``segments`` in a nested mapping, or ``None`` when absent (a layer holds
    no stored null, CFG-001)."""
    node: object = doc
    for seg in segments:
        if not isinstance(node, Mapping) or seg not in node:
            return None
        node = node[seg]
    return node


def toml_set(doc: MutableMapping[str, object], segments: Sequence[str], value: object) -> None:
    """Set the value at ``segments``, creating tables on the way. Raises ``ValueError`` when
    a segment on the way holds a value that is not a table."""
    node: MutableMapping[str, object] = doc
    for seg in segments[:-1]:
        child = node.get(seg)
        if child is None:
            node[seg] = {}
            child = node[seg]
        if not isinstance(child, MutableMapping):
            raise ValueError("a key on the path holds a value, not a table")
        node = child
    node[segments[-1]] = value


# --- Value mapping --------------------------------------------------------------------------


def to_json_value(value: object) -> object:
    """A stored (TOML-side) value as a JSON-side value (CFG-042). ``ValueError`` for null
    and for types a key cannot hold."""
    if value is None:
        raise ValueError("null is never a value")
    if isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, datetime | time):
        raise ValueError("only local dates are values")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): to_json_value(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [to_json_value(v) for v in value]
    raise ValueError("unsupported value type")


def _finite(value: float) -> bool:
    return math.isfinite(value)


def from_json_value(value: object, type_: KeyType) -> object:
    """A JSON-side value as the normalized value of a key of ``type_`` (CFG-042, CFG-101).

    Raises ``KeyValueError``. Types are strict: ``5.0`` is accepted for ``int`` and becomes
    ``5``; a string for an integer, a fractional float for an integer, a boolean for a
    number and null for anything are refused. List elements and table values are the
    registry's to check.
    """
    if type_ == "bool":
        if isinstance(value, bool):
            return value
        raise KeyValueError("boolean")
    if type_ == "int":
        if isinstance(value, bool):
            raise KeyValueError("integer")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and _finite(value) and value.is_integer():
            return int(value)
        raise KeyValueError("integer")
    if type_ == "number":
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise KeyValueError("finite number")
        if isinstance(value, float) and not _finite(value):
            raise KeyValueError("finite number")
        return value
    if type_ in ("text", "enum"):
        if isinstance(value, str):
            return value
        raise KeyValueError("text")
    if type_ == "date":
        if isinstance(value, datetime):
            raise KeyValueError("date YYYY-MM-DD")
        if isinstance(value, date):
            return value
        if isinstance(value, str) and _ISO_DATE.fullmatch(value):
            try:
                return date.fromisoformat(value)
            except ValueError:
                pass
        raise KeyValueError("date YYYY-MM-DD")
    if type_ == "list":
        if isinstance(value, list):
            return list(value)
        raise KeyValueError("list")
    if type_ == "table":
        if isinstance(value, Mapping):
            return dict(value)
        raise KeyValueError("table")
    raise ValueError(f"unknown key type {type_!r}")
