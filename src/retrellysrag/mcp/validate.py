"""Parameter validation of one tool call (API-012 to API-018).

``validate_schema`` checks the schema rules in one pass and returns the typed parameters with
defaults applied; ``check_owner_params`` then runs the owner's checks of API-018. Neither looks
at a corpus or any store: access (spec 10 section 11) sits between the two in API-017, and a
schema error reveals nothing about any corpus. ``validate_params`` runs both.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Mapping
from datetime import date

from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.mcp.schema import (
    CURSOR_MAX_CHARS,
    DEFAULT_MAX_ITEMS,
    DEFAULT_MAX_STRING,
    SLUG_PATTERN,
    item_spec,
)
from retrellysrag.mcp.toolspec import ConfigDefault, ParamSpec, ToolSpec
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.timefmt import parse_utc_text

__all__ = ["check_owner_params", "validate_params", "validate_schema"]

_MAX_NAME_IN_MESSAGE = 100
_PATH_NAME = "named in detail.parameter"  # stands in for a name with a path separator
_SLUG = re.compile(SLUG_PATTERN)
_DATE = re.compile(r"\d{4}-\d\d-\d\d")

_ARTICLE = {
    "string": "a string",
    "integer": "an integer",
    "number": "a number",
    "boolean": "true or false",
    "list": "a list",
    "object": "an object",
    "date": "a date, YYYY-MM-DD",
    "timestamp": "a UTC timestamp, YYYY-MM-DDTHH:MM:SS.sssZ",
    "corpus_ref": "a corpus id (lower-case letters, digits and hyphens, at most 48 characters)",
    "slug": "a slug (lower-case letters, digits and hyphens, at most 48 characters)",
    "cursor": "the next_cursor of the previous page",
}


class _Invalid(Exception):
    def __init__(self, expected: str) -> None:
        super().__init__(expected)
        self.expected = expected


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def _range_text(p: ParamSpec) -> str:
    lo, hi = p.minimum, p.maximum
    if lo is not None and hi is not None:
        return f" from {_fmt(lo)} to {_fmt(hi)}"
    if lo is not None:
        return f" of at least {_fmt(lo)}"
    if hi is not None:
        return f" of at most {_fmt(hi)}"
    return ""


def _expected(p: ParamSpec) -> str:
    t = p.type
    if p.owner_code is not None:
        return f"{_ARTICLE.get(t, 'a string')}"
    if t == "enum":
        return "one of: " + ", ".join(p.enum or ())
    if t == "string":
        return f"a string of at most {p.max_length or DEFAULT_MAX_STRING} characters"
    if t in ("integer", "number"):
        return _ARTICLE[t] + _range_text(p)
    if t == "list":
        inner = item_spec(p)
        return (
            f"a list of at most {p.max_items or DEFAULT_MAX_ITEMS} items, each {_expected(inner)}"
        )
    if t == "object" and p.item_type is not None:
        return f"an object whose values are each {_expected(item_spec(p))}"
    if t == "cursor":
        return f"{_ARTICLE[t]} (at most {p.max_length or CURSOR_MAX_CHARS} characters)"
    return _ARTICLE[t]


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _check(p: ParamSpec, value: object) -> object:
    """The value as the parameter's type, or ``_Invalid``. An owner-checked row is typed loosely."""
    t = p.type
    loose = p.owner_code is not None
    if t == "boolean":
        if isinstance(value, bool):
            return value
    elif t == "integer":
        number: object = value
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            number = int(value)
        if _is_int(number):
            if not loose and not _in_range(p, number):  # type: ignore[arg-type]
                raise _Invalid(_expected(p))
            return number
    elif t == "number":
        if _is_int(value) or isinstance(value, float):
            try:
                finite = math.isfinite(float(value))  # type: ignore[arg-type]
            except OverflowError:  # an integer beyond the range of a float
                finite = False
            if finite:
                if not loose and not _in_range(p, value):  # type: ignore[arg-type]
                    raise _Invalid(_expected(p))
                return value
    elif t == "list":
        if isinstance(value, list):
            if not loose and len(value) > (p.max_items or DEFAULT_MAX_ITEMS):
                raise _Invalid(_expected(p))
            inner = item_spec(p)
            try:
                return [_check(inner, v) for v in value]
            except _Invalid:
                raise _Invalid(_expected(p)) from None
    elif t == "object":
        if isinstance(value, dict) and all(isinstance(k, str) for k in value):
            if p.item_type is None:
                return value
            inner = item_spec(p)
            try:
                return {k: _check(inner, v) for k, v in value.items()}
            except _Invalid:
                raise _Invalid(_expected(p)) from None
    elif isinstance(value, str):
        _check_text(p, value, loose)
        return value
    raise _Invalid(_expected(p))


def _in_range(p: ParamSpec, value: float) -> bool:
    return (p.minimum is None or value >= p.minimum) and (p.maximum is None or value <= p.maximum)


def _check_text(p: ParamSpec, value: str, loose: bool) -> None:
    if loose:
        return
    t = p.type
    ok = True
    if t == "string":
        ok = len(value) <= (p.max_length or DEFAULT_MAX_STRING)
    elif t == "enum":
        ok = value in (p.enum or ())
    elif t == "cursor":
        ok = len(value) <= (p.max_length or CURSOR_MAX_CHARS)
    elif t in ("slug", "corpus_ref"):
        ok = _SLUG.fullmatch(value) is not None
    elif t == "date":
        ok = _DATE.fullmatch(value) is not None and _is_date(value)
    elif t == "timestamp":
        ok = _is_timestamp(value)
    if not ok:
        raise _Invalid(_expected(p))


def _is_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_timestamp(value: str) -> bool:
    try:
        parse_utc_text(value)
    except ValueError:
        return False
    return True


def _invalid(parameter: str, expected: str) -> RagError:
    shown = parameter if len(parameter) <= _MAX_NAME_IN_MESSAGE else parameter[:100] + "..."
    return make_error(
        "API_INVALID_PARAMETER",
        detail={"parameter": shown, "expected": expected},
        parameter=shown,
    )


def _has_default(p: ParamSpec) -> bool:
    return p.default is not None


def validate_schema(
    tool: ToolSpec, raw: Mapping[str, object] | None, cfg: ConfigSnapshot | None
) -> dict:
    """API-012 to API-016: unknown names, types, ranges, groups, per-action rules, defaults.

    A ``null`` value is an absent one (API-014). A default named by a configuration key is its
    effective value in ``cfg``; with no snapshot that parameter is left absent.
    """
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise _invalid("(arguments)", "an object of named parameters")
    names = {p.name for p in tool.params}
    for key in raw:
        if key not in names:
            shown = str(key)
            shown = shown if len(shown) <= _MAX_NAME_IN_MESSAGE else shown[:100] + "..."
            # A name that holds a path separator stays out of the message (API-012, API-034).
            named = _PATH_NAME if "/" in shown or "\\" in shown else shown
            raise make_error("API_UNKNOWN_PARAMETER", detail={"parameter": shown}, parameter=named)
    given = {k: v for k, v in raw.items() if v is not None}

    values: dict[str, object] = {}
    for p in tool.params:
        if p.name in given:
            try:
                values[p.name] = _check(p, given[p.name])
            except _Invalid as bad:
                raise _invalid(p.name, bad.expected) from None
        elif p.required == "yes":
            raise _invalid(p.name, _expected(p))

    _check_groups(tool, values)
    _check_actions(tool, values)

    out: dict[str, object] = {}
    for p in tool.params:
        if p.name in values:
            out[p.name] = values[p.name]
        elif _has_default(p) and not (p.group and _group_given(tool, p.group, values)):
            default = p.default
            if isinstance(default, ConfigDefault):
                if cfg is not None:
                    out[p.name] = cfg.get(default.key)
            else:
                out[p.name] = copy.deepcopy(default)
    return out


def _group_given(tool: ToolSpec, group: str, values: Mapping[str, object]) -> bool:
    return any(p.group == group and p.name in values for p in tool.params)


def _check_groups(tool: ToolSpec, values: Mapping[str, object]) -> None:
    seen: list[str] = []
    for p in tool.params:
        if p.group is not None and p.group not in seen:
            seen.append(p.group)
    for group in seen:
        members = [p for p in tool.params if p.group == group]
        count = sum(1 for p in members if p.name in values)
        label = "/".join(p.name for p in members)
        listed = ", ".join(p.name for p in members)
        one_of = any(p.required == "one of" for p in members)
        if count > 1:
            expected = f"exactly one of: {listed}" if one_of else f"at most one of: {listed}"
            raise _invalid(label, expected)
        if count == 0 and one_of and not any(_has_default(p) for p in members):
            raise _invalid(label, f"exactly one of: {listed}")


def _check_actions(tool: ToolSpec, values: Mapping[str, object]) -> None:
    action = values.get("action")
    if action is None:
        return
    for p in tool.params:
        if p.required != "per action" or p.actions is None:
            continue
        needed = ", ".join(p.actions)
        if action in p.actions:
            if p.name not in values:
                raise _invalid(p.name, f"required when action is one of: {needed}")
        elif p.name in values:
            raise _invalid(p.name, f"accepted only when action is one of: {needed}")


def check_owner_params(tool: ToolSpec, params: Mapping[str, object]) -> None:
    """API-018: the owner's check of each owner-checked parameter that is present.

    Raises the owner's code for the first bad value in table order.
    """
    for p in tool.params:
        if p.owner_code is None or p.owner_check is None or p.name not in params:
            continue
        if not p.owner_check(params[p.name]):
            raise make_error(p.owner_code)


def validate_params(
    tool: ToolSpec, raw: Mapping[str, object] | None, cfg: ConfigSnapshot | None
) -> dict:
    """Schema validation, then the owner's checks (API-012 to API-018)."""
    params = validate_schema(tool, raw, cfg)
    check_owner_params(tool, params)
    return params
