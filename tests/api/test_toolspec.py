"""Tool specs, the catalog and generated input schemas (M0 plan Task 21; spec 10 section 3)."""

from __future__ import annotations

import re

import pytest

from retrellysrag.mcp.catalog import PRODUCTION_CATALOG
from retrellysrag.mcp.schema import input_schema
from retrellysrag.mcp.toolspec import Catalog, ParamSpec, ToolSpec
from retrellysrag.mcp.validate import validate_params
from retrellysrag.model.errors import RagError
from tests.api.conformance.expected_schemas import EXPECTED_INPUT_SCHEMAS
from tests.support.fixture_tools import FIXTURE_CATALOG

_SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")


def _tool(name: str):
    tool = FIXTURE_CATALOG.get(name)
    assert tool is not None
    return tool


def test_names_snake_case_and_enums__API_010() -> None:
    """Tool, parameter and result field names are snake_case; enumerated values use the master
    spelling (not necessarily snake_case), so each is a non-empty string, listed once."""
    assert FIXTURE_CATALOG.all()
    for tool in [*FIXTURE_CATALOG.all(), *PRODUCTION_CATALOG.all()]:
        assert _SNAKE.match(tool.name), tool.name
        for p in tool.params:
            assert _SNAKE.match(p.name), (tool.name, p.name)
            values = list(p.enum or ())
            assert all(isinstance(v, str) and v for v in values), (tool.name, p.name)
            assert len(set(values)) == len(values), (tool.name, p.name)
        for field in tool.result_schema.get("properties", {}):
            assert _SNAKE.match(field), (tool.name, field)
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


def test_input_schema_generated_from_table__API_011() -> None:
    """Every fixture tool's generated schema is the one stored for the conformance harness
    (`expected_schemas.py`, which `test_harness` compares over the wire and validates with
    `check_schema`)."""
    assert {t.name for t in FIXTURE_CATALOG.all()} == set(EXPECTED_INPUT_SCHEMAS)
    for tool in FIXTURE_CATALOG.all():
        assert input_schema(tool) == EXPECTED_INPUT_SCHEMAS[tool.name], tool.name
    # The owner-checked slug has no pattern, enumeration, range or length (API-018).
    assert set(input_schema(_tool("t_echo"))["properties"]["slug"]) == {"type"}
