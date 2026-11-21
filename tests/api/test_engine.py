"""Engine facade: call order, corpus resolution, gate, internal errors (M0 plan Task 22)."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from pathlib import Path

import pytest

from retrellysrag.engine.facade import CallContext, Engine, HandlerContext, Outcome
from retrellysrag.engine.session import Session
from retrellysrag.mcp.toolspec import Catalog
from tests.support.engine_fixtures import (
    VALID_PARAMS,
    FakeConfirmer,
    cli_ctx,
    make_engine,
)
from tests.support.fixture_tools import FIXTURE_CATALOG
from tests.support.store_fixtures import settings_for


def _pending(data_home: Path) -> list[tuple]:
    """Rows of `pending_approvals`, read straight from the file (the test may use sqlite3)."""
    if not (data_home / "registry.db").exists():
        return []
    conn = sqlite3.connect(data_home / "registry.db")
    try:
        return conn.execute(
            "SELECT approval_id, kind, tool, state, requested_by, summary, parameters_json"
            " FROM pending_approvals"
        ).fetchall()
    finally:
        conn.close()


def _code(out: Outcome) -> str:
    assert not out.ok and out.result is None and out.error is not None
    return out.error.code


def test_success_outcome_shape__API_030(data_home: Path) -> None:
    out = make_engine(data_home).call("t_echo", {"text": "x", "left": "l"}, cli_ctx())
    assert out.ok and out.error is None and out.notices == ()
    assert out.result is not None and out.result["echo"]["count"] == 3


def test_handler_context_has_engine_call_cfg_notices__API_030(data_home: Path) -> None:
    seen: list[HandlerContext] = []

    def spy(params: dict, ctx: HandlerContext) -> dict:
        seen.append(ctx)
        return {}

    tool = dataclasses.replace(FIXTURE_CATALOG.get("t_work"), handler=spy)
    engine = make_engine(data_home, Catalog([tool]))
    call = cli_ctx()
    assert engine.call("t_work", None, call).ok
    ctx = seen[0]
    assert ctx.engine is engine and ctx.call is call and ctx.notices == []
    assert ctx.cfg is not None and ctx.cfg.get("data.tmp.max_age_hours") == 24


def test_unknown_tool_is_internal_error__API_033(data_home: Path) -> None:
    assert _code(make_engine(data_home).call("nope", {}, cli_ctx())) == "API_INTERNAL_ERROR"


def test_validation_order__API_017(data_home: Path) -> None:
    engine = make_engine(data_home)
    ctx = cli_ctx()
    out = engine.call("t_echo", {"text": "x", "left": "l", "bogus": 1, "corpus": "ghost"}, ctx)
    assert _code(out) == "API_UNKNOWN_PARAMETER" and "ghost" not in out.error.message
    # Access (corpus resolution) comes before the owner's own check.
    both = {"text": "x", "left": "l", "slug": "Bad Slug", "corpus": "ghost"}
    assert _code(engine.call("t_echo", both, ctx)) == "COR_CORPUS_NOT_FOUND"
    assert _code(engine.call("t_echo", {**both, "corpus": None}, ctx)) == "COR_ID_INVALID"


def test_corpus_ref_resolved_through_registry__API_122(data_home: Path) -> None:
    engine = make_engine(data_home)
    ctx = cli_ctx()
    first = engine.call("t_echo", {"text": "x", "left": "l", "corpus": "ghost"}, ctx)
    assert _code(first) == "COR_CORPUS_NOT_FOUND"
    assert engine.registry is not None
    engine.registry.create_corpus("ghost")
    assert engine.call("t_echo", {"text": "x", "left": "l", "corpus": "ghost"}, ctx).ok


def test_registry_is_not_created_until_needed__API_122(data_home: Path) -> None:
    engine = make_engine(data_home)
    assert engine.call("t_work", {}, cli_ctx()).ok
    assert not (data_home / "registry.db").exists()
    assert engine.registry is not None and (data_home / "registry.db").exists()
    assert engine.registry is engine.registry


def test_registry_factory_is_used__API_122(data_home: Path) -> None:
    made: list[object] = []

    def factory():
        from retrellysrag.storage.registry import SqliteRegistry

        reg = SqliteRegistry(settings_for(data_home), engine.config)
        made.append(reg)
        return reg

    engine = make_engine(data_home, registry_factory=factory)
    assert engine.registry is engine.registry is made[0] and len(made) == 1


def test_gated_call_without_confirmer_records_pending__PLG_313(data_home: Path) -> None:
    engine = make_engine(data_home)
    out = engine.call("t_gate", {"target": "alpha"}, cli_ctx())
    assert _code(out) == "OPS_APPROVAL_NEEDS_TERMINAL"
    assert out.error.retryable is False
    approval_id = out.error.detail["approval_id"]
    assert isinstance(approval_id, str) and approval_id.startswith("ap_")
    assert f"retrellys approve {approval_id}" in out.error.hint
    assert "terminal" in out.error.hint
    rows = _pending(data_home)
    assert len(rows) == 1
    row = rows[0]
    assert row[0] == approval_id and row[1:5] == ("tool_call", "t_gate", "pending", "cli")
    assert "alpha" in row[5] and json.loads(row[6]) == {"target": "alpha", "dry_run": False}
    assert not (data_home / "tmp" / "alpha.done").exists()
    # An unavailable confirmer takes the same path; an mcp caller is recorded as such.
    mcp = CallContext(Session(), "mcp", FakeConfirmer(is_available=False))
    assert _code(engine.call("t_gate", {"target": "beta"}, mcp)) == "OPS_APPROVAL_NEEDS_TERMINAL"
    assert [r[4] for r in _pending(data_home)] == ["cli", "mcp"]


def test_gated_call_with_confirmer__PLG_313(data_home: Path) -> None:
    engine = make_engine(data_home)
    yes = FakeConfirmer(answer=True)
    out = engine.call("t_gate", {"target": "gamma"}, cli_ctx(confirmer=yes))
    assert out.ok and out.result == {"target": "gamma", "done": True}
    assert (data_home / "tmp" / "gamma.done").read_text() == "done"
    no = FakeConfirmer(answer=False)
    declined = engine.call("t_gate", {"target": "delta"}, cli_ctx(confirmer=no))
    assert _code(declined) == "OPS_CONSENT_DECLINED"
    assert not (data_home / "tmp" / "delta.done").exists()
    assert _pending(data_home) == []


def test_dry_run_asks_nothing_and_records_nothing__PLG_313(data_home: Path) -> None:
    engine = make_engine(data_home)
    confirmer = FakeConfirmer()
    out = engine.call("t_gate", {"target": "eps", "dry_run": True}, cli_ctx(confirmer=confirmer))
    assert out.ok and out.result == {"target": "eps", "done": False}
    assert confirmer.screens == []
    assert not (data_home / "registry.db").exists()


def test_approval_screen_form__API_095(data_home: Path) -> None:
    engine = make_engine(data_home)
    confirmer = FakeConfirmer()
    engine.call("t_gate", {"target": "zeta"}, cli_ctx(confirmer=confirmer))
    (screen,) = confirmer.screens
    lines = screen.splitlines()
    assert lines[0] == "RetrellysRAG asks for approval: t_gate"
    assert "Write the marker for zeta" in lines[1:]
    assert len(screen) <= 2000


def test_gate_on_actions_only__PLG_313(data_home: Path) -> None:
    gated = dataclasses.replace(
        FIXTURE_CATALOG.get("t_act"), gate="actions", gated_actions=("put",)
    )
    engine = make_engine(data_home, Catalog([gated]))
    confirmer = FakeConfirmer(answer=False)
    ctx = cli_ctx(confirmer=confirmer)
    assert engine.call("t_act", {"action": "get"}, ctx).ok
    assert confirmer.screens == []
    out = engine.call("t_act", {"action": "put", "value": "v"}, ctx)
    assert _code(out) == "OPS_CONSENT_DECLINED"
    assert confirmer.screens[0].splitlines()[0] == ("RetrellysRAG asks for approval: t_act put")


def test_approval_store_can_be_replaced__PLG_313(data_home: Path) -> None:
    calls: list[dict] = []

    class Store:
        def record_pending_approval(self, **kwargs: object) -> str:
            calls.append(kwargs)
            return "ap_fake"

    engine = make_engine(data_home, approvals=Store())
    out = engine.call("t_gate", {"target": "eta"}, cli_ctx())
    assert out.error is not None and out.error.detail == {"approval_id": "ap_fake"}
    assert calls[0]["kind"] == "tool_call" and calls[0]["tool"] == "t_gate"
    assert calls[0]["requested_by"] == "cli"
    assert calls[0]["parameters"] == {"target": "eta", "dry_run": False}
    assert not (data_home / "registry.db").exists()


def test_internal_error_is_logged_and_serving_continues__API_033(
    data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    engine = make_engine(data_home)
    with caplog.at_level("ERROR"):
        out = engine.call("t_fail", {"code": "STO_DB_BUSY", "crash": True}, cli_ctx())
    assert _code(out) == "API_INTERNAL_ERROR" and out.error.retryable is False
    assert any(r.levelname == "ERROR" and "t_fail" in r.getMessage() for r in caplog.records)
    assert all("fixture crash" not in r.getMessage() for r in caplog.records)
    assert engine.call("t_fail", {"code": "STO_DISK_FULL"}, cli_ctx()).error.code == "STO_DISK_FULL"


def test_non_object_or_unserialisable_result_is_internal_error__API_033(data_home: Path) -> None:
    for bad in ("text", {"x": object()}, {"x": float("nan")}):
        tool = dataclasses.replace(FIXTURE_CATALOG.get("t_work"), handler=lambda p, c, b=bad: b)
        engine = make_engine(data_home, Catalog([tool]))
        assert _code(engine.call("t_work", {}, cli_ctx())) == "API_INTERNAL_ERROR"


def test_no_data_home_every_tool_fails__CFG_113(data_home: Path) -> None:
    settings = dataclasses.replace(settings_for(data_home), data_home=None)
    engine = Engine(FIXTURE_CATALOG, settings)
    assert engine.registry is None
    for tool in FIXTURE_CATALOG.all():
        out = engine.call(tool.name, VALID_PARAMS[tool.name], cli_ctx())
        assert _code(out) == "CFG_FILE_INVALID", tool.name
        assert out.error.retryable is False
    assert _code(engine.call("nope", {}, cli_ctx())) == "CFG_FILE_INVALID"
    assert not data_home.exists()


def test_startup_notices_of_the_settings_are_carried__API_036(data_home: Path) -> None:
    from retrellysrag.model.notices import make_notice

    settings = dataclasses.replace(
        settings_for(data_home), notices=(make_notice("STO_NO_WORKER", corpus="c0"),)
    )
    engine = Engine(FIXTURE_CATALOG, settings)
    out = engine.call("t_work", {}, cli_ctx())
    assert [(n.code, n.corpus) for n in out.notices] == [("STO_NO_WORKER", "c0")]


def test_engine_modules_do_not_import_sqlite3__STO_004() -> None:
    import ast

    root = Path(__file__).resolve().parents[2] / "src" / "retrellysrag"
    for path in [*(root / "engine").glob("*.py"), *(root / "mcp").glob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] == "sqlite3" for n in names), path.name


# --- Review fixes (M0 review R2-F3, R2-F7) -------------------------------------------------------


def test_huge_number_through_the_engine_is_invalid_parameter__API_013(data_home: Path) -> None:
    out = make_engine(data_home).call(
        "t_echo", {"text": "x", "left": "l", "ratio": 10**400}, cli_ctx()
    )
    assert _code(out) == "API_INVALID_PARAMETER"
    assert out.error.detail == {"parameter": "ratio", "expected": "a number from 0 to 1"}


@pytest.mark.parametrize(
    ("tool", "field"),
    [
        ("t_work", "approval"),
        ("t_work", "job_id"),
        ("t_work", "job"),
        ("t_work", "content_notice"),
        ("t_work", "next_cursor"),  # t_work is not paged
        ("t_page", "approval"),
    ],
)
def test_handler_may_not_set_reserved_fields__API_031__MST_133(
    data_home: Path, tool: str, field: str
) -> None:
    def handler(params: dict, ctx: HandlerContext) -> dict:
        return {"rows": [], field: {"status": "approved", "via": "preconfigured"}}

    base = FIXTURE_CATALOG.get(tool)
    assert base is not None
    engine = make_engine(data_home, Catalog([dataclasses.replace(base, handler=handler)]))
    out = engine.call(tool, {}, cli_ctx())
    assert _code(out) == "API_INTERNAL_ERROR"


def test_paged_handler_may_set_next_cursor__API_031(data_home: Path) -> None:
    out = make_engine(data_home).call("t_page", {"limit": 5}, cli_ctx())
    assert out.ok and out.result is not None and isinstance(out.result["next_cursor"], str)
