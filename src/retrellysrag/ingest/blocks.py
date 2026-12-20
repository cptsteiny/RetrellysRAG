"""The neutral block model (spec 03 section 8.2) and its JSON form (ING-101).

Every parser returns a `ParseResult`: an ordered tuple of `Block`s, the optional extracted text,
document metadata, the capabilities it used and its warnings. Only the types of this module
cross the parser boundary (MST-041): `to_json` refuses any value that is not one of them or a
JSON value, and `from_json` checks the shape of what a parse child sends back, field by field,
before a caller sees it.

Fields a format cannot provide are null. `Block.line_start` and `line_end` are always assigned by
the assembler (`ingest.assemble`), never by a parser. A region's `char_start` and `char_end` are
the range of the block's own text that the box covers; when the assembler turns the text's
`\r\n` into `\n` it moves the range with it. `heading_path_source` is `heuristic` for a
heading path the PDF parser derived from font sizes (ING-114 (6), DAT-123) and null otherwise.

**The output budget** (ING-103; owner, U17-S1). While a parse runs inside `output_budget(limit)`
(the parse child opens one per request, at `ANSWER_LIMIT_BYTES`), every object of this module is
charged when it is made: its size in the answer's JSON (`json_size`, exact: escapes, UTF-8 and
every repeated field counted, a heading path or `native.columns` on every block that holds it),
less the charges of the parts it takes in that were still charged on their own (a table's cells,
a block's grid, a result's blocks), so each object in the answer is counted once for each place
it appears. An object that is dropped gives its charge back when it is freed. `superseded`
charges a replacement only the change (the old charge, less the changed fields' old sizes, plus
their new sizes), so a parser that sets one field of a large block again and again does not
measure the block again each time (U17-T1); it gives the old charge back once the replacement
exists (U17-T4). Past `limit` the object is not made: the parse
fails `ING_PARSE_FAILED`, cause `answer_too_large`, and so does every later charge in that
budget, so a parser that catches the error cannot go on building. The parse's memory therefore
follows what it keeps, not what its answer would repeat. Known limits: a part taken into an
object that is then dropped, while the part lives on, is uncounted until it is taken in again.

**The encoding** (`encode_json`) writes a result's JSON one block, then one field, at a time,
the same bytes as one `json.dumps` of `to_json`, and counts each piece's exact size, escapes
included, before it builds it: a piece that would pass the limit is never built.
"""

from __future__ import annotations

import io
import json
import math
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, fields, replace
from typing import Any, Literal, get_args

from retrellysrag.model.errors import RagError, make_error

__all__ = [
    "BLOCK_KINDS",
    "HEADING_PATH_SOURCES",
    "PARSE_STATUSES",
    "SOURCE_KINDS",
    "Block",
    "BlockKind",
    "HeadingPathSource",
    "Box",
    "Figure",
    "OutputBudget",
    "ParseResult",
    "ParseStatus",
    "RawDate",
    "Region",
    "SourceKind",
    "TableCell",
    "TableGrid",
    "encode_json",
    "from_json",
    "json_size",
    "output_budget",
    "superseded",
    "to_json",
]

BlockKind = Literal[
    "heading", "paragraph", "list_item", "code", "table", "figure", "caption", "formula"
]
SourceKind = Literal["text_layer", "ocr", "layout", "native_structure"]
ParseStatus = Literal["ok", "partial", "no_text"]
HeadingPathSource = Literal["heuristic"]
Box = tuple[float, float, float, float]

BLOCK_KINDS: tuple[str, ...] = get_args(BlockKind)
SOURCE_KINDS: tuple[str, ...] = get_args(SourceKind)
PARSE_STATUSES: tuple[str, ...] = get_args(ParseStatus)
HEADING_PATH_SOURCES: tuple[str, ...] = get_args(HeadingPathSource)


@dataclass(frozen=True)
class Region:
    """A box on a page; coordinates keep the parser's origin and unit (ING-112)."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    coord_origin: str
    unit: str
    page_width: float | None = None
    page_height: float | None = None
    char_start: int | None = None  # the range of the block's text the box covers
    char_end: int | None = None

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


@dataclass(frozen=True)
class TableCell:
    row: int
    column: int
    text: str
    row_span: int = 1
    col_span: int = 1
    is_header: bool = False
    box: Box | None = None

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


@dataclass(frozen=True)
class TableGrid:
    """The cell grid of a table (ING-140): its canonical form."""

    rows: int
    columns: int
    header_rows: int
    cells: tuple[TableCell, ...]
    caption: str | None = None

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


@dataclass(frozen=True)
class Figure:
    caption: str | None = None
    alt_text: str | None = None
    page: int | None = None
    box: Box | None = None
    image_ref: str | None = None

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


@dataclass(frozen=True)
class RawDate:
    """A date as a parser found it: the kind of spec 03 section 10.1, the text as found and the
    field it came from. The metadata step (Task 25) turns it into a date candidate."""

    kind: str
    raw_text: str
    found_in: str

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    text: str
    level: int | None = None
    heading_path: tuple[str, ...] | None = None
    heading_path_source: HeadingPathSource | None = None  # DAT-123
    page_start: int | None = None
    page_end: int | None = None
    page_label: str | None = None
    regions: tuple[Region, ...] = ()
    char_start: int | None = None
    char_end: int | None = None
    table_id: str | None = None
    table: TableGrid | None = None
    figure_id: str | None = None
    figure: Figure | None = None
    symbol_path: str | None = None
    byte_start: int | None = None
    byte_end: int | None = None
    code_language: str | None = None
    native: Mapping[str, object] = field(default_factory=dict)
    source_kind: SourceKind = "native_structure"
    ocr_confidence: float | None = None
    line_start: int | None = None  # assigned by the assembler
    line_end: int | None = None

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


@dataclass(frozen=True)
class ParseResult:
    blocks: tuple[Block, ...]
    text: str | None = None
    title: str | None = None
    author: str | None = None
    date_candidates: tuple[RawDate, ...] = ()
    page_count: int | None = None
    properties: Mapping[str, object] = field(default_factory=dict)
    capabilities: frozenset[str] = frozenset()
    warnings: tuple[str, ...] = ()
    parse_status: ParseStatus = "ok"

    def __post_init__(self) -> None:
        _charge(self)

    def __del__(self) -> None:
        _refund(self)


# --- the output budget (module docstring) -------------------------------------------------------


class OutputBudget:
    """One parse's output budget: `used` bytes of JSON charged to the objects alive, against
    `limit`; `tripped` once a charge passed it."""

    __slots__ = ("_pending", "_precharged", "limit", "tripped", "used")

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.used = 0
        self.tripped = False
        self._pending: dict[int, int] = {}  # id of a charged object not yet taken in -> size
        self._precharged = False  # `superseded` charges the object being made itself


_BUDGET: ContextVar[OutputBudget | None] = ContextVar("retrellysrag_output_budget", default=None)


def _too_large() -> RagError:
    return make_error("ING_PARSE_FAILED", detail={"cause": "answer_too_large"})


@contextmanager
def output_budget(limit: int) -> Iterator[OutputBudget]:
    """Charge the objects of this module made inside the block to a new budget of `limit` bytes
    (module docstring)."""
    budget = OutputBudget(limit)
    token = _BUDGET.set(budget)
    try:
        yield budget
    finally:
        _BUDGET.reset(token)


def _charge(obj: object) -> None:
    budget = _BUDGET.get()
    if budget is None:
        return
    if budget._precharged:
        budget._precharged = False
        return
    if budget.tripped:
        raise _too_large()
    pending = budget._pending
    taken: dict[int, int] = {}
    size = _object_size(obj, pending, taken)
    used = budget.used + size - sum(taken.values())
    if used > budget.limit:  # nothing is charged or taken in; the budget stays passed
        budget.tripped = True
        raise _too_large()
    for part in taken:
        del pending[part]
    budget.used = used
    pending[id(obj)] = size


def _refund(obj: object) -> None:
    try:
        budget = _BUDGET.get()
    except Exception:  # the interpreter is shutting down
        return
    if budget is not None:
        size = budget._pending.pop(id(obj), None)
        if size is not None:
            budget.used -= size


def superseded[T](old: T, **changes: Any) -> T:
    """`dataclasses.replace(old, **changes)` for an `old` the caller drops at once, the two never
    charged together (module docstring).

    While `old` is still charged on its own, the replacement's charge is the old charge less the
    changed fields' old sizes plus their new sizes: its other fields are the same objects, so
    the cost is that of the changed fields, never the whole block (U17-T1). A part still charged
    on its own in a changed field is taken in, as `_charge` does. The check comes before the
    replacement is made; the old charge is given back only once the replacement exists, so the
    count never falls below what is alive (U17-T4). From then until the caller drops `old`,
    `old` is alive and uncounted: one object of this module, whose parts the replacement shares
    (RTF's `_flagged` holds the old blocks until its new list is made). An `old` not charged on
    its own (made outside the budget, or taken in) gives a replacement charged in full."""
    budget = _BUDGET.get()
    old_size = None if budget is None else budget._pending.get(id(old))
    layout = _LAYOUT.get(type(old))
    if budget is None or old_size is None or layout is None or not set(changes) <= set(layout[0]):
        return replace(old, **changes)  # type: ignore[type-var]
    if budget.tripped:
        raise _too_large()
    pending = budget._pending
    taken: dict[int, int] = {}
    size = old_size
    for name, value in changes.items():
        size += _member_size(name, value, pending, taken)
        size -= _member_size(name, getattr(old, name), None, {})
    if budget.used + size - old_size - sum(taken.values()) > budget.limit:
        budget.tripped = True
        raise _too_large()
    budget._precharged = True
    try:
        new = replace(old, **changes)  # type: ignore[type-var]
    finally:
        budget._precharged = False
    for part in taken:
        del pending[part]
    del pending[id(old)]
    pending[id(new)] = size
    budget.used += size - old_size - sum(taken.values())
    return new


# --- sizes in the answer's JSON (`json.dumps(..., ensure_ascii=False)`, UTF-8) ------------------

_ESCAPED = re.compile(r'["\\\x00-\x1f]')
_SHORT_ESCAPES = '"\\\n\r\t\b\f'  # written as two characters
_LONG_ESCAPES = "".join(chr(c) for c in range(32) if chr(c) not in _SHORT_ESCAPES)  # \u00XX
_LONG = re.compile(f"[{re.escape(_LONG_ESCAPES)}]")
_CHUNK = 1 << 20  # the most characters encoded at once to count a text's UTF-8 bytes


def _text_size(text: str) -> int:
    """The bytes of `text` in the answer, without its quotes; counted, never built."""
    if text.isascii():
        size = len(text)
    elif len(text) <= _CHUNK:
        size = len(text.encode("utf-8", "surrogatepass"))
    else:
        size = sum(
            len(text[at : at + _CHUNK].encode("utf-8", "surrogatepass"))
            for at in range(0, len(text), _CHUNK)
        )
    if _ESCAPED.search(text) is not None:
        size += sum(text.count(c) for c in _SHORT_ESCAPES)
        if _LONG.search(text) is not None:
            size += 5 * sum(text.count(c) for c in _LONG_ESCAPES)
    return size


def _int_size(value: int) -> int:
    try:
        return len(int.__repr__(value))
    except ValueError:  # past Python's digit limit: the encoding refuses it
        return value.bit_length() * 3 // 10 + 2


def _list_size(items: list[Any] | tuple[Any, ...], item: Callable[[Any], int]) -> int:
    count = len(items)
    if count == 0:
        return 2
    try:
        joined = "".join(items)  # every item is text: count them at once
    except TypeError:
        return 2 * count + sum(item(v) for v in items)
    return 4 * count + _text_size(joined)


def _value_size(value: object) -> int:
    """A JSON value's size, as `_json_value` copies it; 0 for what it refuses."""
    if value is None:
        return 4
    if isinstance(value, str):
        return _text_size(value) + 2
    if isinstance(value, bool):
        return 4 if value else 5
    if isinstance(value, int):
        return _int_size(value)
    if isinstance(value, float):
        return len(float.__repr__(value)) if math.isfinite(value) else 0
    if isinstance(value, list | tuple):
        return _list_size(value, _value_size)
    if isinstance(value, Mapping):
        if not value:
            return 2
        return 2 * len(value) + sum(
            (_text_size(k) + 4 if isinstance(k, str) else 0) + _value_size(v)
            for k, v in value.items()
        )
    return 0


def _field_size(value: object, pending: dict[int, int] | None, taken: dict[int, int]) -> int:
    """A field's size, as `_plain` copies it. An object of this module still charged on its own
    (in `pending`) is taken in, once: it goes into `taken` with its charge."""
    if isinstance(value, _MODEL_TYPES):
        if pending is not None and id(value) not in taken:
            size = pending.get(id(value))
            if size is not None:
                taken[id(value)] = size
                return size
        return _object_size(value, None, taken)
    if isinstance(value, tuple):
        return _list_size(value, lambda v: _field_size(v, pending, taken))
    return _value_size(value)


def _member_size(
    name: str, value: object, pending: dict[int, int] | None, taken: dict[int, int]
) -> int:
    """One field's size in its object (a result's capabilities are written sorted)."""
    if name == "capabilities":
        return _list_size(sorted(value), _value_size)  # type: ignore[call-overload]
    return _field_size(value, pending, taken)


def _object_size(obj: object, pending: dict[int, int] | None, taken: dict[int, int]) -> int:
    layout = _LAYOUT.get(type(obj))
    names, overhead = layout if layout is not None else _layout(type(obj))
    size = overhead
    for name in names:
        size += _member_size(name, getattr(obj, name), pending, taken)
    return size


def json_size(obj: object) -> int:
    """The bytes `obj` (an object of this module, or a JSON value) takes in the answer's JSON,
    counted without building it; exact for every value `to_json` accepts."""
    if isinstance(obj, _MODEL_TYPES):
        return _object_size(obj, None, {})
    return _value_size(obj)


# --- the JSON form -------------------------------------------------------------------------------

# The capabilities of ING-100; `formats.CAPABILITIES` is this set.
CAPABILITY_NAMES: frozenset[str] = frozenset(
    {"has_page", "has_regions", "has_char_offsets", "has_tables", "has_headings"}
)

_MODEL_TYPES = (Region, TableCell, TableGrid, Figure, RawDate, Block, ParseResult)


def _layout(cls: type) -> tuple[tuple[str, ...], int]:
    """A class's field names and the bytes its JSON object takes beyond the values: braces,
    keys, `: ` and `, `."""
    names = tuple(f.name for f in fields(cls))
    return names, 2 + sum(len(name) + 4 for name in names) + 2 * (len(names) - 1)


_LAYOUT: dict[type, tuple[tuple[str, ...], int]] = {cls: _layout(cls) for cls in _MODEL_TYPES}


def _json_value(value: object, where: str) -> object:
    """A JSON value (null, boolean, integer, finite float, text, list, object with text keys),
    copied; anything else is refused."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{where}: a number that is not finite")
        return value
    if isinstance(value, list | tuple):
        return [_json_value(v, where) for v in value]
    if isinstance(value, Mapping):
        out: dict[str, object] = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError(f"{where}: an object key that is not text")
            out[k] = _json_value(v, where)
        return out
    raise ValueError(f"{where}: a value of type {type(value).__name__} is not a JSON value")


def _plain(obj: object, where: str) -> object:
    """A dataclass of this module as a JSON object, recursively."""
    if isinstance(obj, Region | TableCell | TableGrid | Figure | RawDate | Block):
        return {f.name: _plain(getattr(obj, f.name), f"{where}.{f.name}") for f in fields(obj)}
    if isinstance(obj, tuple) and not isinstance(obj, str):
        return [_plain(v, where) for v in obj]
    if isinstance(obj, Mapping):
        return _json_value(obj, where)
    return _json_value(obj, where)


def to_json(result: ParseResult) -> dict[str, object]:
    """`result` as a JSON object of JSON values only. Raises `ValueError` for a value that is not
    a JSON value (a third-party type, a float that is not finite, a key that is not text)."""
    out: dict[str, object] = {}
    for f in fields(result):
        value = getattr(result, f.name)
        if f.name == "capabilities":
            out[f.name] = [_json_value(name, "capabilities") for name in sorted(value)]
        else:
            out[f.name] = _plain(value, f.name)
    return out


def _dumps(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")


def encode_json(result: ParseResult, *, limit: int, head: bytes = b"", tail: bytes = b"") -> bytes:
    """`head`, the JSON of `to_json(result)` and `tail`, the same bytes as one `json.dumps`,
    written one block and one field at a time. Each piece's size is counted before it is built;
    past `limit` bytes in all, raises `RagError` `ING_PARSE_FAILED`, `answer_too_large`. A value
    that is not JSON raises what `to_json` or `json.dumps` raises (module docstring)."""
    out = io.BytesIO()
    size = 0

    def room(more: int) -> None:
        if size + more > limit:
            raise _too_large()

    def put(data: bytes) -> None:
        nonlocal size
        room(len(data))
        size += len(data)
        out.write(data)

    put(head + b"{")
    names = _LAYOUT[ParseResult][0]
    for at, name in enumerate(names):
        put(f'{", " if at else ""}"{name}": '.encode())
        value = getattr(result, name)
        if name == "blocks":
            put(b"[")
            for count, block in enumerate(value):
                if count:
                    put(b", ")
                room(_field_size(block, None, {}))
                put(_dumps(_plain(block, name)))
            put(b"]")
        elif name == "capabilities":
            names_used = [_json_value(n, name) for n in sorted(value)]
            room(_value_size(names_used))
            put(_dumps(names_used))
        else:
            room(_field_size(value, None, {}))
            put(_dumps(_plain(value, name)))
    put(b"}" + tail)
    return out.getvalue()


# Shape checks. Each returns the typed value or raises ValueError naming the field.

Check = Callable[[object, str], object]


def _int(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where}: expected an integer")
    return value


def _float(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{where}: expected a number")
    if not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number")
    return float(value)


def _str(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected text")
    return value


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{where}: expected a boolean")
    return value


def _opt(check: Check) -> Check:
    def run(value: object, where: str) -> object:
        return None if value is None else check(value, where)

    return run


def _seq(check: Check) -> Check:
    def run(value: object, where: str) -> tuple[object, ...]:
        if not isinstance(value, list):
            raise ValueError(f"{where}: expected a list")
        return tuple(check(v, f"{where}[{i}]") for i, v in enumerate(value))

    return run


def _one_of(choices: tuple[str, ...]) -> Check:
    def run(value: object, where: str) -> str:
        if value not in choices:
            raise ValueError(f"{where}: expected one of {', '.join(choices)}")
        return value  # type: ignore[return-value]

    return run


def _box(value: object, where: str) -> Box:
    items = _seq(_float)(value, where)
    if len(items) != 4:
        raise ValueError(f"{where}: expected four numbers")
    return items  # type: ignore[return-value]


def _object(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object")
    return _json_value(value, where)  # type: ignore[return-value]


def _record(cls: type, checks: Mapping[str, Check]) -> Check:
    def run(value: object, where: str) -> object:
        if not isinstance(value, dict):
            raise ValueError(f"{where}: expected an object")
        if set(value) != set(checks):
            raise ValueError(f"{where}: expected exactly the fields {sorted(checks)}")
        return cls(
            **{name: check(value[name], f"{where}.{name}") for name, check in checks.items()}
        )

    return run


_REGION = _record(
    Region,
    {
        "page": _int,
        "x0": _float,
        "y0": _float,
        "x1": _float,
        "y1": _float,
        "coord_origin": _str,
        "unit": _str,
        "page_width": _opt(_float),
        "page_height": _opt(_float),
        "char_start": _opt(_int),
        "char_end": _opt(_int),
    },
)
_CELL = _record(
    TableCell,
    {
        "row": _int,
        "column": _int,
        "text": _str,
        "row_span": _int,
        "col_span": _int,
        "is_header": _bool,
        "box": _opt(_box),
    },
)
_GRID = _record(
    TableGrid,
    {
        "rows": _int,
        "columns": _int,
        "header_rows": _int,
        "cells": _seq(_CELL),
        "caption": _opt(_str),
    },
)
_FIGURE = _record(
    Figure,
    {
        "caption": _opt(_str),
        "alt_text": _opt(_str),
        "page": _opt(_int),
        "box": _opt(_box),
        "image_ref": _opt(_str),
    },
)
_RAW_DATE = _record(RawDate, {"kind": _str, "raw_text": _str, "found_in": _str})
_BLOCK = _record(
    Block,
    {
        "kind": _one_of(BLOCK_KINDS),
        "text": _str,
        "level": _opt(_int),
        "heading_path": _opt(_seq(_str)),
        "heading_path_source": _opt(_one_of(HEADING_PATH_SOURCES)),
        "page_start": _opt(_int),
        "page_end": _opt(_int),
        "page_label": _opt(_str),
        "regions": _seq(_REGION),
        "char_start": _opt(_int),
        "char_end": _opt(_int),
        "table_id": _opt(_str),
        "table": _opt(_GRID),
        "figure_id": _opt(_str),
        "figure": _opt(_FIGURE),
        "symbol_path": _opt(_str),
        "byte_start": _opt(_int),
        "byte_end": _opt(_int),
        "code_language": _opt(_str),
        "native": _object,
        "source_kind": _one_of(SOURCE_KINDS),
        "ocr_confidence": _opt(_float),
        "line_start": _opt(_int),
        "line_end": _opt(_int),
    },
)


def _capabilities(value: object, where: str) -> frozenset[str]:
    names = _seq(_str)(value, where)
    unknown = set(names) - CAPABILITY_NAMES
    if unknown:
        raise ValueError(f"{where}: unknown capabilities {sorted(unknown)}")  # type: ignore[type-var]
    return frozenset(names)  # type: ignore[arg-type]


_RESULT = _record(
    ParseResult,
    {
        "blocks": _seq(_BLOCK),
        "text": _opt(_str),
        "title": _opt(_str),
        "author": _opt(_str),
        "date_candidates": _seq(_RAW_DATE),
        "page_count": _opt(_int),
        "properties": _object,
        "capabilities": _capabilities,
        "warnings": _seq(_str),
        "parse_status": _one_of(PARSE_STATUSES),
    },
)


def from_json(obj: object) -> ParseResult:
    """The `ParseResult` of a JSON object `to_json` wrote. Raises `ValueError` naming the first
    field whose shape is wrong: a missing or unknown field, a wrong type (a boolean is not an
    integer), an unknown block kind, source kind, status or capability."""
    return _RESULT(obj, "result")  # type: ignore[return-value]
