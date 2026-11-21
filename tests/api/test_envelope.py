"""Result envelope, errors and notices on the wire (M0 plan Task 22; spec 10 section 4)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from retrellysrag.engine.facade import Engine
from retrellysrag.engine.session import Session
from retrellysrag.mcp.envelope import outcome_to_wire
from retrellysrag.mcp.toolspec import Catalog, ToolSpec
from retrellysrag.model.errors import lookup, make_error
from retrellysrag.model.notices import Notice, make_notice
from tests.support.engine_fixtures import VALID_PARAMS, cli_ctx, make_engine
from tests.support.fixture_tools import FIXTURE_CATALOG

RESERVED = {"notices", "next_cursor", "job_id", "job", "approval", "content_notice"}
FOUR = {"code", "message", "retryable", "hint"}


def _wire(engine: Engine, tool: str, params: dict, session: Session | None = None):
    session = session or Session()
    out = engine.call(tool, params, cli_ctx(session))
    is_error, text = outcome_to_wire(out, session)
    return is_error, text, json.loads(text)


def _with_handler(name: str, handler) -> Catalog:
    tools = [
        dataclasses.replace(t, handler=handler) if t.name == name else t
        for t in FIXTURE_CATALOG.all()
    ]
    return Catalog(tools)


def test_success_is_one_compact_text_block__API_030(data_home: Path) -> None:
    engine = make_engine(data_home)
    is_error, text, body = _wire(engine, "t_echo", {"text": "héllo", "left": "l"})
    assert is_error is False
    assert "\n" not in text and "  " not in text and ", " not in text and ": " not in text
    assert isinstance(body, dict) and body["echo"]["text"] == "héllo"
    assert "\\u00e9" not in text  # non-ASCII written as itself


def test_reserved_fields__API_031(data_home: Path) -> None:
    engine = make_engine(data_home)
    _, _, echo = _wire(engine, "t_echo", {"text": "x", "left": "l"})
    assert echo["notices"] == []
    _, _, last = _wire(engine, "t_page", {"limit": 50})
    assert last["next_cursor"] is None and last["notices"] == []
    _, _, first = _wire(engine, "t_page", {"limit": 10})
    assert isinstance(first["next_cursor"], str)
    # A paged tool whose handler forgot next_cursor still sends it, as null.
    catalog = _with_handler("t_page", lambda params, ctx: {"rows": []})
    _, _, body = _wire(make_engine(data_home, catalog), "t_page", {})
    assert body == {"rows": [], "next_cursor": None, "notices": []}
    # No fixture tool uses a reserved name for a parameter or a result field.
    for tool in FIXTURE_CATALOG.all():
        assert not RESERVED & {p.name for p in tool.params if p.name != "cursor"}, tool.name
        assert not RESERVED & set(tool.result_schema.get("properties", {})), tool.name


def test_reserved_name_in_a_result_is_an_internal_error__API_031(data_home: Path) -> None:
    catalog = _with_handler("t_work", lambda params, ctx: {"notices": [1]})
    out = make_engine(data_home, catalog).call("t_work", {}, cli_ctx())
    assert not out.ok and out.error is not None and out.error.code == "API_INTERNAL_ERROR"


def test_failure_envelope__API_032(data_home: Path) -> None:
    engine = make_engine(data_home)
    is_error, text, body = _wire(engine, "t_fail", {"code": "STO_DB_BUSY"})
    assert is_error is True
    assert "\n" not in text
    assert set(body) == {"error", "notices"} and body["notices"] == []
    assert set(body["error"]) == FOUR  # no detail when none is set
    assert body["error"]["code"] == "STO_DB_BUSY" and body["error"]["retryable"] is True
    _, _, bad = _wire(engine, "t_echo", {"text": "x", "left": "l", "count": 99})
    assert bad["error"]["detail"]["parameter"] == "count"
    assert set(bad["error"]) == FOUR | {"detail"}


def test_common_codes_available_to_every_tool__API_033(data_home: Path) -> None:
    common = [
        "API_INTERNAL_ERROR",
        "STO_DB_BUSY",
        "STO_DISK_FULL",
        "STO_DB_CORRUPT",
        "STO_REGISTRY_READONLY",
    ]
    for tool in FIXTURE_CATALOG.all():
        for code in common:

            def boom(params: dict, ctx: object, code: str = code) -> dict:
                raise make_error(code)

            catalog = _with_handler(tool.name, boom)
            is_error, _, body = _wire(
                make_engine(data_home, catalog), tool.name, VALID_PARAMS[tool.name]
            )
            assert is_error is True, (tool.name, code)
            assert set(body["error"]) == FOUR
            assert body["error"]["code"] == code
            assert body["error"]["retryable"] is lookup(code).retryable
    engine = make_engine(data_home)
    _, _, missing = _wire(engine, "t_echo", {"text": "x", "left": "l", "corpus": "nope"})
    assert missing["error"]["code"] == "COR_CORPUS_NOT_FOUND"
    foreign = engine.call("t_page", {"limit": 10}, cli_ctx()).result["next_cursor"]
    _, _, bad = _wire(engine, "t_page", {"limit": 3, "cursor": foreign})
    assert bad["error"]["code"] == "API_CURSOR_INVALID"


def test_messages_plain_and_bounded__API_034(data_home: Path) -> None:
    engine = make_engine(data_home)
    secret = "SECRET-QUERY-TEXT"
    calls = [
        ("t_echo", {"text": secret, "left": "l", "count": 99}),
        ("t_echo", {"text": secret, "left": "l", "bogus": secret}),
        ("t_echo", {"text": secret, "left": "l", "corpus": "nope"}),
        ("t_echo", {"text": secret, "left": "l", "slug": "Bad Slug"}),
        ("t_page", {"cursor": secret}),
        ("t_fail", {"code": "STO_DB_CORRUPT"}),
        ("t_fail", {"code": "STO_DISK_FULL", "crash": False}),
        ("t_fail", {"code": "STO_DB_BUSY", "crash": True}),
        ("t_gate", {"target": secret}),
        ("no_such_tool", {}),
    ]
    for tool, params in calls:
        is_error, text, body = _wire(engine, tool, params)
        assert is_error is True, (tool, params)
        error = body["error"]
        assert len(error["message"]) <= 300
        assert secret not in error["message"]
        assert str(data_home) not in text and "/" not in error["message"]
        assert "\\" not in error["message"]


def test_internal_error_keeps_serving__API_033(data_home: Path) -> None:
    engine = make_engine(data_home)
    is_error, text, body = _wire(engine, "t_fail", {"code": "STO_DB_BUSY", "crash": True})
    assert is_error is True and body["error"]["code"] == "API_INTERNAL_ERROR"
    assert body["error"]["retryable"] is False
    assert "fixture crash" not in text
    is_error, _, body = _wire(engine, "t_echo", {"text": "x", "left": "l"})
    assert is_error is False and body["echo"]["text"] == "x"


def test_long_error_message_is_cut_on_the_wire__API_034(data_home: Path) -> None:
    def boom(params: dict, ctx: object) -> dict:
        err = make_error("API_INTERNAL_ERROR")
        err.message = "m" * 900
        raise err

    _, _, body = _wire(make_engine(data_home, _with_handler("t_work", boom)), "t_work", {})
    assert len(body["error"]["message"]) == 300


def _notice_tool(*notices: Notice) -> ToolSpec:
    base = FIXTURE_CATALOG.get("t_work")
    assert base is not None

    def emit(params: dict, ctx) -> dict:
        ctx.notices.extend(notices)
        return {}

    return dataclasses.replace(base, name="t_note", handler=emit)


def test_notice_key_once_per_session_across_tools__API_036(data_home: Path) -> None:
    other = _notice_tool(make_notice("STO_NO_WORKER", corpus="c1"))
    engine = make_engine(data_home, Catalog([*FIXTURE_CATALOG.all(), other]))
    assert engine.registry is not None
    engine.registry.create_corpus("c1")
    engine.registry.create_corpus("c2")
    session = Session()
    echo = {"text": "x", "left": "l", "notice": True, "corpus": "c1"}

    def notes(tool: str, params: dict, session: Session = session) -> list[dict]:
        return _wire(engine, tool, params, session)[2]["notices"]

    first = notes("t_echo", echo)
    assert [(n["code"], n["corpus"]) for n in first] == [("STO_NO_WORKER", "c1")]
    assert set(first[0]) == {"code", "message", "corpus"}
    assert notes("t_echo", echo) == []
    assert notes("t_note", {}) == []  # same key from another tool
    assert [n["corpus"] for n in notes("t_echo", {**echo, "corpus": "c2"})] == ["c2"]
    # A new session sees it again.
    assert len(notes("t_echo", echo, Session())) == 1


def test_ruling_and_deprecation_notice_keys__API_036(data_home: Path) -> None:
    lapsed = [
        Notice("CFL_RULING_LAPSED", "Ruling one has lapsed.", "c1", key_extra="rl_1"),
        Notice("CFL_RULING_LAPSED", "Ruling two has lapsed.", "c1", key_extra="rl_2"),
        Notice("CFL_RULING_LAPSED", "Ruling one has lapsed.", "c1", key_extra="rl_1"),
    ]
    old_a = make_notice("API_DEPRECATED", key_extra="old_a", item="old_a", replacement="new_a")
    old_b = make_notice("API_DEPRECATED", key_extra="old_b", item="old_b", replacement="new_b")
    tool = _notice_tool(*lapsed, old_a, old_b, old_a)
    engine = make_engine(data_home, Catalog([tool]))
    session = Session()
    body = _wire(engine, "t_note", {}, session)[2]
    assert [n["message"] for n in body["notices"]] == [
        "Ruling one has lapsed.",
        "Ruling two has lapsed.",
        old_a.message,
        old_b.message,
    ]
    assert "key_extra" not in json.dumps(body)
    assert _wire(engine, "t_note", {}, session)[2]["notices"] == []
    assert lookup("API_DEPRECATED").kind == "notice"
    assert "old_a" in old_a.message and "new_a" in old_a.message


def test_notices_ride_on_failures__API_032(data_home: Path) -> None:
    note = make_notice("STO_NO_WORKER", corpus="c1")

    def boom(params: dict, ctx) -> dict:
        ctx.notices.append(note)
        raise make_error("STO_DB_BUSY")

    engine = make_engine(data_home, _with_handler("t_work", boom))
    body = _wire(engine, "t_work", {})[2]
    assert body["error"]["code"] == "STO_DB_BUSY"
    assert [n["code"] for n in body["notices"]] == ["STO_NO_WORKER"]


def test_fixture_results_fit_their_result_schemas__API_031(data_home: Path) -> None:
    import jsonschema

    engine = make_engine(data_home)
    for tool in FIXTURE_CATALOG.all():
        if tool.name == "t_fail":
            continue
        params = {**VALID_PARAMS[tool.name]}
        is_error, _, body = _wire(engine, tool.name, params)
        assert is_error is False, tool.name
        own = {k: v for k, v in body.items() if k not in {"notices", "next_cursor"}}
        jsonschema.validate(own, tool.result_schema)
