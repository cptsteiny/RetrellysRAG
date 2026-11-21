"""Tool specs, the catalog and generated input schemas (M0 plan Task 21; spec 10 section 3)."""

from __future__ import annotations

import re

import pytest

from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from retrellysrag.mcp.schema import input_schema
from retrellysrag.mcp.toolspec import Catalog, ParamSpec, ToolSpec
from retrellysrag.mcp.validate import validate_params
from retrellysrag.model.errors import RagError
from tests.support.fixture_tools import FIXTURE_CATALOG, FIXTURE_COMMANDS

_SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")


def _tool(name: str):
    tool = FIXTURE_CATALOG.get(name)
    assert tool is not None
    return tool


def test_names_snake_case_and_enums__API_010() -> None:
    assert FIXTURE_CATALOG.all()
    for tool in FIXTURE_CATALOG.all():
        assert _SNAKE.match(tool.name), tool.name
        for p in tool.params:
            assert _SNAKE.match(p.name), (tool.name, p.name)
            for value in p.enum or ():
                assert _SNAKE.match(value) or value, (tool.name, p.name, value)
    with pytest.raises(RagError) as exc:
        validate_params(_tool("t_echo"), {"text": "x", "left": "l", "Text": "x"}, None)
    assert exc.value.code == "API_UNKNOWN_PARAMETER"
    assert exc.value.detail["parameter"] == "Text"


def test_catalog_rejects_bad_or_duplicate_names__API_010() -> None:
    def handler(params: dict, ctx: object) -> dict:
        return {}

    good = ToolSpec("t_one", "query", "tests", (), handler)
    with pytest.raises(ValueError):
        Catalog([good, good])
    with pytest.raises(ValueError):
        Catalog([ToolSpec("TOne", "query", "tests", (), handler)])
    with pytest.raises(ValueError):
        Catalog([ToolSpec("t_one", "query", "tests", (ParamSpec("Bad", "string", "no"),), handler)])


def test_catalog_lookup_and_toolsets__API_010() -> None:
    assert FIXTURE_CATALOG.get("t_echo") is not None
    assert FIXTURE_CATALOG.get("nope") is None
    names = {t.name for t in FIXTURE_CATALOG.enabled(frozenset({"query"}))}
    assert names == {"t_echo", "t_page"}
    assert {t.name for t in FIXTURE_CATALOG.enabled(frozenset({"work"}))} == {"t_work"}
    both = {t.name for t in FIXTURE_CATALOG.enabled(frozenset({"query", "admin"}))}
    assert both == {"t_echo", "t_page", "t_act", "t_gate", "t_fail"}
    assert {t.name for t in FIXTURE_CATALOG.all()} == both | {"t_work"}
    assert PRODUCTION_CATALOG.all() == []  # empty in M0


def test_fixture_commands_name_fixture_tools__API_010() -> None:
    assert {command.tool for command in FIXTURE_COMMANDS} == {t.name for t in FIXTURE_CATALOG.all()}


def test_input_schema_generated_from_table__API_011() -> None:
    expected = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "maxLength": 4096},
            "count": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3},
            "age_hours": {"type": "integer"},
            "flag": {"type": "boolean", "default": False},
            "mode": {"type": "string", "enum": ["a", "b"], "default": "a"},
            "tags": {
                "type": "array",
                "items": {"type": "string", "maxLength": 4096},
                "maxItems": 1000,
            },
            "options": {"type": "object"},
            "day": {"type": "string", "format": "date"},
            "left": {"type": "string", "maxLength": 4096},
            "right": {"type": "string", "maxLength": 4096},
            "slug": {"type": "string"},
            "corpus": {"type": "string", "pattern": "^[a-z0-9][a-z0-9-]{0,47}$"},
            "notice": {"type": "boolean", "default": False},
            "ratio": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["text"],
        "additionalProperties": False,
    }
    assert input_schema(_tool("t_echo")) == expected
    # The owner-checked slug has no pattern, enumeration, range or length (API-018).
    assert set(expected["properties"]["slug"]) == {"type"}


def test_input_schema_other_fixture_tools__API_011() -> None:
    page = input_schema(_tool("t_page"))
    assert page["properties"]["limit"] == {
        "type": "integer",
        "minimum": 1,
        "maximum": 50,
        "default": 10,
    }
    assert page["properties"]["cursor"] == {"type": "string", "maxLength": 512}
    assert "required" not in page
    assert page["additionalProperties"] is False
    act = input_schema(_tool("t_act"))
    assert act["required"] == ["action"]
    assert act["properties"]["action"]["enum"] == ["get", "put"]
    assert input_schema(_tool("t_work")) == {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }


def test_input_schema_is_valid_json_schema__API_011() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    for tool in FIXTURE_CATALOG.all():
        jsonschema.Draft202012Validator.check_schema(input_schema(tool))
