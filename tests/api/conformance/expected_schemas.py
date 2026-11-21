"""The ``inputSchema`` each fixture tool must list, written by hand (API-180).

These are the tables of ``tests/support/fixture_tools.py`` read as spec 10 section 3 asks:
``additionalProperties`` false, a 4,096-character string limit, a 1,000-item list limit, the
`Slug` pattern on a corpus reference, and no limit of any kind on an owner-checked parameter.
"""

from __future__ import annotations

_STRING = {"type": "string", "maxLength": 4096}
_SLUG_PATTERN = "^[a-z0-9][a-z0-9-]{0,47}$"

EXPECTED_INPUT_SCHEMAS: dict[str, dict] = {
    "t_echo": {
        "type": "object",
        "properties": {
            "text": _STRING,
            "count": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3},
            "age_hours": {"type": "integer"},
            "flag": {"type": "boolean", "default": False},
            "mode": {"type": "string", "enum": ["a", "b"], "default": "a"},
            "tags": {"type": "array", "items": _STRING, "maxItems": 1000},
            "options": {"type": "object"},
            "day": {"type": "string", "format": "date"},
            "left": _STRING,
            "right": _STRING,
            "slug": {"type": "string"},
            "corpus": {"type": "string", "pattern": _SLUG_PATTERN},
            "notice": {"type": "boolean", "default": False},
            "ratio": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["text"],
        "additionalProperties": False,
    },
    "t_page": {
        "type": "object",
        "properties": {
            "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            "cursor": {"type": "string", "maxLength": 512},
        },
        "additionalProperties": False,
    },
    "t_act": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["get", "put"]},
            "value": _STRING,
        },
        "required": ["action"],
        "additionalProperties": False,
    },
    "t_gate": {
        "type": "object",
        "properties": {
            "target": _STRING,
            "dry_run": {"type": "boolean", "default": False},
            "estimate_only": {"type": "boolean"},
            "inspect_only": {"type": "boolean"},
        },
        "required": ["target"],
        "additionalProperties": False,
    },
    "t_fail": {
        "type": "object",
        "properties": {
            "code": _STRING,
            "crash": {"type": "boolean", "default": False},
        },
        "required": ["code"],
        "additionalProperties": False,
    },
    "t_work": {"type": "object", "properties": {}, "additionalProperties": False},
}
