"""The conformance harness API-180 to API-182, run over a scripted client and the test tools.

Each part covers the tools, parameters, codes and branches the build includes (spec 10
section 18): in M0 that is the fixture catalog. M1 adds its tools to the same checks.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import jsonschema
from mcp import Client

from retrellysrag.mcp.codes import CODES as MCP_CODES
from retrellysrag.model.errors import lookup
from tests.api.conformance.expected_schemas import EXPECTED_INPUT_SCHEMAS
from tests.support.engine_fixtures import VALID_PARAMS, make_engine
from tests.support.fixture_tools import FIXTURE_CATALOG
from tests.support.mcp_client import call, scripted

ALL_TOOLSETS = {"query", "admin", "work"}
assert MCP_CODES  # the API codes are catalog entries


def _valid_params(tool: str) -> dict:
    """One valid call, with a dry run for the gated tool so nothing is asked or written."""
    return dict(VALID_PARAMS[tool])


_NOTICE_SCHEMA = {
    "type": "object",
    "properties": {
        "code": {"type": "string"},
        "message": {"type": "string"},
        "corpus": {"type": "string"},
    },
    "required": ["code", "message"],
    "additionalProperties": False,
}


def result_schema_with_reserved(tool_name: str) -> dict:
    """The tool's own result schema plus the reserved fields of API-031."""
    tool = FIXTURE_CATALOG.get(tool_name)
    assert tool is not None
    schema = copy.deepcopy(tool.result_schema) or {"type": "object", "properties": {}}
    schema.setdefault("type", "object")
    schema["additionalProperties"] = False
    properties = schema.setdefault("properties", {})
    properties["notices"] = {"type": "array", "items": _NOTICE_SCHEMA}
    required = set(schema.get("required", ())) | {"notices"}
    if tool.paged:
        properties["next_cursor"] = {"type": ["string", "null"]}
        required.add("next_cursor")
    schema["required"] = sorted(required)
    return schema


def _check_error_fields(body: dict, code: str) -> None:
    """The four MST-100 fields and the catalog's `retryable` value (API-032, API-182)."""
    assert set(body) == {"error", "notices"}
    error = body["error"]
    assert error["code"] == code
    assert {"code", "message", "retryable", "hint"} <= set(error)
    assert set(error) <= {"code", "message", "retryable", "hint", "detail"}
    assert isinstance(error["message"], str) and 0 < len(error["message"]) <= 300
    assert isinstance(error["hint"], str) and error["hint"]
    assert error["retryable"] is lookup(code).retryable


def test_schema_conformance__API_180(data_home: Path) -> None:
    engine = make_engine(data_home)

    async def script(client: Client) -> None:
        listed = {t.name: t for t in (await client.list_tools()).tools}
        assert set(listed) == set(EXPECTED_INPUT_SCHEMAS)
        for name, tool in listed.items():
            expected = EXPECTED_INPUT_SCHEMAS[name]
            assert tool.input_schema == expected, name
            jsonschema.Draft202012Validator.check_schema(tool.input_schema)
        # One valid call per parameter of each tool passes.
        for name in listed:
            base = _valid_params(name)
            failed, body, _ = await call(client, name, base)
            assert failed is (name == "t_fail"), (name, body)
        for param, value in {
            "text": "hello",
            "count": 4,
            "age_hours": 5,
            "flag": True,
            "mode": "b",
            "tags": ["a", "b"],
            "options": {"k": 1},
            "day": "2026-11-20",
            "slug": "good-slug",
            "notice": False,
            "ratio": 0.5,
        }.items():
            failed, body, _ = await call(client, "t_echo", {"text": "x", "left": "l", param: value})
            assert not failed, (param, body)
        failed, body, _ = await call(client, "t_echo", {"text": "x", "right": "r"})
        assert not failed, body
        failed, body, _ = await call(client, "t_page", {"limit": 5, "cursor": None})
        assert not failed and len(body["rows"]) == 5
        failed, body, _ = await call(client, "t_act", {"action": "put", "value": "v"})
        assert not failed and body["value"] == "v"
        for flag in ("dry_run", "estimate_only", "inspect_only"):
            failed, body, _ = await call(client, "t_gate", {"target": "t", flag: True})
            assert not failed and body["done"] is False, flag
        # An unknown parameter and a wrong type, for every tool.
        for name in listed:
            failed, body, _ = await call(client, name, {**_valid_params(name), "bogus": 1})
            assert failed
            _check_error_fields(body, "API_UNKNOWN_PARAMETER")
            assert body["error"]["detail"]["parameter"] == "bogus"
        wrong_types = {
            "t_echo": {"text": 5, "left": "l"},
            "t_page": {"limit": "ten"},
            "t_act": {"action": 3},
            "t_gate": {"target": "x", "dry_run": "yes"},
            "t_fail": {"code": 1},
        }
        for name, bad in wrong_types.items():
            failed, body, _ = await call(client, name, bad)
            assert failed
            _check_error_fields(body, "API_INVALID_PARAMETER")
            assert "parameter" in body["error"]["detail"]

    scripted(engine, ALL_TOOLSETS, script)


def test_result_conformance__API_181(data_home: Path) -> None:
    engine = make_engine(data_home)

    async def script(client: Client) -> None:
        engine_registry = engine.registry
        assert engine_registry is not None
        engine_registry.create_corpus("c1")
        calls = [
            ("t_echo", {"text": "x", "left": "l"}),
            ("t_echo", {"text": "x", "right": "r", "tags": ["a"], "corpus": "c1", "notice": True}),
            ("t_page", {}),
            ("t_page", {"limit": 50}),
            ("t_act", {"action": "get"}),
            ("t_act", {"action": "put", "value": "v"}),
            ("t_gate", {"target": "t", "dry_run": True}),
            ("t_work", {}),
        ]
        seen_notice = False
        for name, params in calls:
            failed, body, text = await call(client, name, params)
            assert not failed, (name, body)
            jsonschema.validate(body, result_schema_with_reserved(name))
            assert "notices" in body
            assert text == json.dumps(body, separators=(",", ":"), ensure_ascii=False)  # compact
            seen_notice = seen_notice or bool(body["notices"])
        assert seen_notice
        # The cursor chain of a paged tool is part of the result contract.
        failed, first, _ = await call(client, "t_page", {"limit": 20})
        assert first["next_cursor"]
        failed, last, _ = await call(
            client, "t_page", {"limit": 20, "cursor": first["next_cursor"]}
        )
        assert not failed and last["next_cursor"] is None
        jsonschema.validate(last, result_schema_with_reserved("t_page"))

    scripted(engine, ALL_TOOLSETS, script)


def test_reserved_fields_are_not_tool_fields__API_181(data_home: Path) -> None:
    for tool in FIXTURE_CATALOG.all():
        properties = tool.result_schema.get("properties", {})
        assert not {"notices", "job_id", "job", "approval"} & set(properties), tool.name
        assert "next_cursor" not in properties or tool.paged


def test_error_conformance__API_182(data_home: Path) -> None:
    engine = make_engine(data_home)
    provoked: set[str] = set()

    async def expect(client: Client, tool: str, params: dict, code: str) -> None:
        failed, body, _ = await call(client, tool, params)
        assert failed, (tool, params)
        _check_error_fields(body, code)
        provoked.add(code)

    async def script(client: Client) -> None:
        # Every code in each fixture tool's block.
        foreign = "AQ"  # not a cursor of this tool
        await expect(client, "t_page", {"cursor": foreign}, "API_CURSOR_INVALID")
        # Owner-checked parameter and the corpus codes.
        echo = {"text": "x", "left": "l"}
        await expect(client, "t_echo", {**echo, "slug": "Bad Slug"}, "COR_ID_INVALID")
        await expect(client, "t_echo", {**echo, "corpus": "ghost"}, "COR_CORPUS_NOT_FOUND")
        # Injected faults.
        for code in (
            "COR_CORPUS_READ_ONLY",
            "STO_DB_BUSY",
            "STO_DISK_FULL",
            "STO_DB_CORRUPT",
            "STO_REGISTRY_READONLY",
            "API_INTERNAL_ERROR",
        ):
            await expect(client, "t_fail", {"code": code}, code)
        await expect(client, "t_fail", {"code": "STO_DB_BUSY", "crash": True}, "API_INTERNAL_ERROR")
        # Schema errors and the toolset code.
        await expect(client, "t_echo", {"text": "x"}, "API_INVALID_PARAMETER")
        await expect(client, "t_echo", {**echo, "bogus": 1}, "API_UNKNOWN_PARAMETER")

    scripted(engine, ALL_TOOLSETS, script)

    async def disabled(client: Client) -> None:
        await expect(client, "t_act", {"action": "get"}, "API_TOOL_NOT_ENABLED")

    scripted(engine, {"query"}, disabled)

    declared = {code for tool in FIXTURE_CATALOG.all() for code in tool.error_codes}
    assert declared <= provoked
    assert {"COR_ID_INVALID", "COR_CORPUS_NOT_FOUND", "COR_CORPUS_READ_ONLY"} <= provoked
    assert {"STO_DB_BUSY", "STO_DISK_FULL", "STO_DB_CORRUPT", "API_TOOL_NOT_ENABLED"} <= provoked
