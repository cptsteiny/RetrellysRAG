"""JSON Schema generated from a tool's parameter table (API-011, API-016, API-018).

The table is the only source of a parameter. A parameter with an ``owner_code`` is typed
loosely: its JSON type only, with no enumeration, range, pattern or length (API-018), so the
owner's check runs and returns its own code.
"""

from __future__ import annotations

from retrellysrag.mcp.toolspec import ConfigDefault, ParamSpec, ParamType, ToolSpec
from retrellysrag.model.ids import ID_PATTERNS

__all__ = [
    "CURSOR_MAX_CHARS",
    "DEFAULT_MAX_ITEMS",
    "DEFAULT_MAX_STRING",
    "SLUG_PATTERN",
    "input_schema",
    "item_spec",
    "json_type",
    "param_schema",
]

DEFAULT_MAX_STRING = 4096  # API-016 [CAL]
DEFAULT_MAX_ITEMS = 1000  # API-016 [CAL]
CURSOR_MAX_CHARS = 512  # spec 10 section 3.2 [CAL]
SLUG_PATTERN = "^" + ID_PATTERNS["corpus_id"].pattern + "$"  # the `Slug` rule, spec 10 section 3.2

_JSON_TYPE: dict[ParamType, str] = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "enum": "string",
    "list": "array",
    "object": "object",
    "date": "string",
    "timestamp": "string",
    "corpus_ref": "string",
    "slug": "string",
    "cursor": "string",
}


def json_type(t: ParamType) -> str:
    return _JSON_TYPE[t]


def item_spec(p: ParamSpec) -> ParamSpec:
    """The row that describes one item of a list parameter, or one value of an object."""
    return ParamSpec(
        p.name,
        p.item_type or "string",
        "no",
        enum=p.enum if p.item_type == "enum" else None,
        minimum=p.minimum,
        maximum=p.maximum,
        max_length=p.max_length,
        owner_code=p.owner_code,
    )


def _number(x: float) -> float:
    return int(x) if float(x).is_integer() else x


def param_schema(p: ParamSpec) -> dict:
    """The JSON Schema of one parameter."""
    schema: dict = {"type": json_type(p.type)}
    if p.owner_code is not None:
        if p.type == "list":
            schema["items"] = {"type": json_type(p.item_type or "string")}
        elif p.type == "object" and p.item_type is not None:
            schema["additionalProperties"] = {"type": json_type(p.item_type)}
    else:
        _limits(p, schema)
    if p.default is not None and not isinstance(p.default, ConfigDefault):
        schema["default"] = p.default
    return schema


def _limits(p: ParamSpec, schema: dict) -> None:
    t = p.type
    if t == "string":
        schema["maxLength"] = p.max_length or DEFAULT_MAX_STRING
    elif t in ("integer", "number"):
        if p.minimum is not None:
            schema["minimum"] = _number(p.minimum)
        if p.maximum is not None:
            schema["maximum"] = _number(p.maximum)
    elif t == "enum":
        schema["enum"] = list(p.enum or ())
    elif t == "list":
        schema["items"] = param_schema(item_spec(p))
        schema["maxItems"] = p.max_items or DEFAULT_MAX_ITEMS
    elif t == "object":
        if p.item_type is not None:
            schema["additionalProperties"] = param_schema(item_spec(p))
    elif t == "date":
        schema["format"] = "date"
    elif t == "timestamp":
        schema["format"] = "date-time"
    elif t in ("slug", "corpus_ref"):
        schema["pattern"] = SLUG_PATTERN
    elif t == "cursor":
        schema["maxLength"] = p.max_length or CURSOR_MAX_CHARS


def input_schema(tool: ToolSpec) -> dict:
    """The ``inputSchema`` of a tool: an object with ``additionalProperties`` false (API-011).

    ``required`` lists the parameters whose Req is ``yes``. A "one of" group and a "per action"
    parameter cannot be written in a flat schema; the server checks them (API-015).
    """
    schema: dict = {
        "type": "object",
        "properties": {p.name: param_schema(p) for p in tool.params},
    }
    required = [p.name for p in tool.params if p.required == "yes"]
    if required:  # an empty `required` list is invalid in older drafts
        schema["required"] = required
    schema["additionalProperties"] = False
    return schema
