"""Engine facade: call order, corpus resolution, gate, internal errors (M0 plan Task 22)."""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from pathlib import Path

import pytest

from retrellysrag.engine.facade import CallContext, Engine, HandlerContext, Outcome
from retrellysrag.engine.session import Session
from retrellysrag.mcp.envelope import outcome_to_wire
from retrellysrag.mcp.toolspec import Catalog
from retrellysrag.model.notices import make_notice
from tests.support import repo_parse
from tests.support.db_fixtures import config_service
from tests.support.engine_fixtures import (
    VALID_PARAMS,
    FakeConfirmer,
    cli_ctx,
    make_engine,
)
from tests.support.fixture_tools import FIXTURE_CATALOG
from tests.support.store_fixtures import make_corpus, make_registry, settings_for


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


def test_handler_context_carries_the_engine_call_config_and_notices__API_030(
    data_home: Path,
) -> None:
    """A handler sees the configuration the user file holds and its notices reach the outcome;
    a call that raises none returns the plain success shape (an empty notice tuple)."""
    config_service(data_home).write_user("data.tmp.max_age_hours", 7, actor="test")
    seen: list[object] = []
    raise_one = [False]
    raised = make_notice("STO_NO_WORKER", corpus="c0")

    def spy(params: dict, ctx: HandlerContext) -> dict:
        seen[:] = [ctx.engine, ctx.call, ctx.cfg.get("data.tmp.max_age_hours")]
        if raise_one[0]:
            ctx.notices.append(raised)
        return {"echo": {"count": 3}}

    tool = dataclasses.replace(FIXTURE_CATALOG.get("t_work"), handler=spy)
    engine = make_engine(data_home, Catalog([tool]))
    call = cli_ctx()
    plain = engine.call("t_work", None, call)
    assert plain.ok and plain.error is None and plain.notices == ()
    assert plain.result == {"echo": {"count": 3}}
    assert seen == [engine, call, 7]
    raise_one[0] = True
    with_notice = engine.call("t_work", None, call)
    assert with_notice.ok and with_notice.notices == (raised,)


def test_unknown_tool_is_internal_error__API_033(data_home: Path) -> None:
    assert _code(make_engine(data_home).call("nope", {}, cli_ctx())) == "API_INTERNAL_ERROR"


def test_the_engine_checks_schema_then_access_then_the_owner__API_017(data_home: Path) -> None:
    """The order the engine runs: schema, then access (corpus resolution), then the owner's own
    check. A schema error reveals nothing about any corpus. (`test_validate` holds the order of
    the schema checks among themselves.)"""
    engine = make_engine(data_home)
    ctx = cli_ctx()
    out = engine.call("t_echo", {"text": "x", "left": "l", "bogus": 1, "corpus": "ghost"}, ctx)
    assert _code(out) == "API_UNKNOWN_PARAMETER" and "ghost" not in out.error.message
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


def test_corpus_refs_resolve_through_the_registry_factory__API_122(data_home: Path) -> None:
    """The registry the factory builds is the one a corpus reference resolves in, and it is
    built once, on first need."""
    made: list[object] = []

    def factory():
        registry, _cfg = make_registry(data_home)
        make_corpus(registry, "ghost")
        made.append(registry)
        return registry

    engine = make_engine(data_home, registry_factory=factory)
    assert made == []
    params = {"text": "x", "left": "l", "corpus": "ghost"}
    assert engine.call("t_echo", params, cli_ctx()).ok
    assert _code(engine.call("t_echo", {**params, "corpus": "other"}, cli_ctx())) == (
        "COR_CORPUS_NOT_FOUND"
    )
    assert len(made) == 1 and engine.registry is made[0]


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


def test_a_passed_approval_store_takes_the_pending_record__PLG_313(data_home: Path) -> None:
    """D-102 a: the store the engine is given records the pending approval, and the registry is
    never opened for it. It is the seam's only test (the real store is
    `test_gated_call_without_confirmer_records_pending__PLG_313`): what the call returns is the
    id the store made, in the error and in the hint that names the command to run."""
    recorded: list[dict] = []

    class Store:
        def record_pending_approval(self, **kwargs: object) -> str:
            recorded.append(kwargs)
            return "ap_from_the_given_store"

    engine = make_engine(data_home, approvals=Store())
    out = engine.call("t_gate", {"target": "eta"}, cli_ctx())
    assert _code(out) == "OPS_APPROVAL_NEEDS_TERMINAL"
    assert out.error.detail == {"approval_id": "ap_from_the_given_store"}
    assert "retrellys approve ap_from_the_given_store" in out.error.hint
    assert [(r["kind"], r["tool"], r["requested_by"]) for r in recorded] == [
        ("tool_call", "t_gate", "cli")
    ]
    assert not (data_home / "registry.db").exists()  # the registry was not needed


def test_internal_error_is_logged_and_serving_continues__API_033(
    data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    engine = make_engine(data_home)
    with caplog.at_level("ERROR"):
        out = engine.call("t_fail", {"code": "STO_DB_BUSY", "crash": True}, cli_ctx())
    assert _code(out) == "API_INTERNAL_ERROR" and out.error.retryable is False
    assert any(r.levelname == "ERROR" and "t_fail" in r.getMessage() for r in caplog.records)
    assert all("fixture crash" not in r.getMessage() for r in caplog.records)
    # What goes over the wire carries no exception text either (STO-289, MST-100): an exception
    # message may hold document text. The whole serialised failure is searched, not one field.
    assert "fixture crash" not in repr(out.error)
    is_error, text = outcome_to_wire(out, Session())
    assert is_error is True and json.loads(text)["error"]["code"] == "API_INTERNAL_ERROR"
    assert "fixture crash" not in text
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

    for path in [
        *repo_parse.python_files(repo_parse.SRC / "engine", recursive=False),
        *repo_parse.python_files(repo_parse.SRC / "mcp", recursive=False),
    ]:
        for node in ast.walk(repo_parse.parsed(path)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] == "sqlite3" for n in names), path.name


# --- Review fixes (M0 review R2-F3, R2-F7) -------------------------------------------------------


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
