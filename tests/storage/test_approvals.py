"""Pending-approval rules (M1 P1 plan Task 12; spec 02 STO-032, STO-034; OPS-083, OPS-084).

Every state change of `pending_approvals` is one compare-and-set; expiry is derived on read from
`requested_at` and the TTL, and an expired request cannot be approved or denied even while its
row still says `pending`. The race test runs two `tests.support.approval_proc` children.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text
from retrellysrag.storage.approvals import (
    REGISTRY_VERSION_NEEDED,
    ApprovalRow,
    decide,
    effective_state,
    expire,
    fail,
    finish,
    get_approval,
)
from retrellysrag.storage.registry import SqliteRegistry
from tests.support.procs import read_line, run_py, send_line, stop
from tests.support.store_fixtures import make_registry, read_only_file

TTL = 72


def _new(reg: SqliteRegistry, tool: str = "corpus_delete") -> str:
    return reg.record_pending_approval(
        kind="tool_call",
        tool=tool,
        parameters={"corpus": "é"},
        summary="Delete the corpus",
        requested_by="agent:a",
    )


def _row(reg: SqliteRegistry, approval_id: str) -> ApprovalRow:
    row = get_approval(reg, approval_id)
    assert row is not None
    return row


def _at(row: ApprovalRow, delta: timedelta) -> str:
    """`requested_at` of `row` moved by `delta`, as UTC text."""
    return to_utc_text(parse_utc_text(row.requested_at) + delta)


def _all_rows(db: Path) -> list[tuple]:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return conn.execute("SELECT * FROM pending_approvals ORDER BY approval_id").fetchall()
    finally:
        conn.close()


# --- compare-and-set across processes -----------------------------------------------------


@pytest.mark.process
def test_two_processes_approve_one_request_once__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    ids = [_new(reg, tool=f"t{i}") for i in range(20)]
    children = []
    try:
        for by in ("child-a", "child-b"):
            children.append(run_py("approval_proc", str(data_home), by, *ids))
        for child in children:
            assert read_line(child) == "ready"
        for child in children:
            send_line(child, "go")
        results = {}
        for by, child in zip(("child-a", "child-b"), children, strict=True):
            results[by] = json.loads(read_line(child))
            assert child.wait(timeout=60) == 0
    finally:
        stop(*children)
    for approval_id in ids:
        winners = [by for by in results if results[by][approval_id] is True]
        assert len(winners) == 1, (approval_id, results)
        row = _row(reg, approval_id)
        assert row.state == "approved"
        assert row.decided_by == winners[0]
        assert row.decided_at is not None
        parse_utc_text(row.decided_at)


# --- compare-and-set in one process -------------------------------------------------------


def test_decide_is_compare_and_set__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    first = _new(reg)
    now = _row(reg, first).requested_at
    assert decide(reg, first, to="approved", by="cli_approve", now=now, ttl_hours=TTL) is True
    approved = _row(reg, first)
    assert approved.state == "approved"
    assert approved.decided_by == "cli_approve" and approved.decided_at == now
    assert decide(reg, first, to="denied", by="other", now=now, ttl_hours=TTL) is False
    assert _row(reg, first) == approved

    assert decide(reg, "ap_unknown", to="approved", by="x", now=now, ttl_hours=TTL) is False
    assert get_approval(reg, "ap_unknown") is None

    second = _new(reg, tool="other")
    assert decide(reg, second, to="denied", by="cli_approve", now=now, ttl_hours=TTL) is True
    denied = _row(reg, second)
    assert denied.state == "denied"
    assert decide(reg, second, to="approved", by="other", now=now, ttl_hours=TTL) is False
    assert _row(reg, second) == denied


def test_pending_to_failed_reasons__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    for reason in ("job_cancelled", "job_gone", "corpus_deleted"):
        approval_id = _new(reg, tool=reason)
        assert fail(reg, approval_id, reason=reason, by="system:worker") is True
        row = _row(reg, approval_id)
        assert row.state == "failed"
        assert json.loads(row.result_json or "null") == {"reason": reason}
        assert row.decided_by == "system:worker" and row.decided_at is not None
        parse_utc_text(row.decided_at)
        assert fail(reg, approval_id, reason=reason, by="again") is False
        assert _row(reg, approval_id) == row

    approved_id = _new(reg, tool="approved")
    now = _row(reg, approved_id).requested_at
    assert decide(reg, approved_id, to="approved", by="cli_approve", now=now, ttl_hours=TTL)
    before = _row(reg, approved_id)
    assert fail(reg, approved_id, reason="job_gone", by="system:worker") is False
    assert _row(reg, approved_id) == before
    assert fail(reg, "ap_unknown", reason="job_gone", by="system:worker") is False


# --- expiry ---------------------------------------------------------------------------------


def test_expiry_derived_on_read__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    approval_id = _new(reg)
    row = _row(reg, approval_id)
    ms = timedelta(milliseconds=1)
    ttl = timedelta(hours=TTL)
    assert effective_state(row, now=_at(row, ttl - ms), ttl_hours=TTL) == "pending"
    assert effective_state(row, now=_at(row, ttl), ttl_hours=TTL) == "pending"
    assert effective_state(row, now=_at(row, ttl + ms), ttl_hours=TTL) == "expired"
    assert _row(reg, approval_id).state == "pending"

    # Only a pending row expires on read; a decided row keeps its state.
    assert decide(reg, approval_id, to="approved", by="cli", now=row.requested_at, ttl_hours=TTL)
    approved = _row(reg, approval_id)
    assert effective_state(approved, now=_at(row, ttl * 10), ttl_hours=TTL) == "approved"


def test_expired_request_cannot_be_approved__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    approval_id = _new(reg)
    row = _row(reg, approval_id)
    ttl = timedelta(hours=TTL)
    ms = timedelta(milliseconds=1)
    past = _at(row, ttl + ms)
    assert decide(reg, approval_id, to="approved", by="cli", now=past, ttl_hours=TTL) is False
    assert decide(reg, approval_id, to="denied", by="cli", now=past, ttl_hours=TTL) is False
    assert _row(reg, approval_id) == row

    # At exactly `requested_at + ttl` a request is still pending (OPS-084: expired is "past
    # its expires_at"), so `decide` agrees with `effective_state` and approves it (R5-F5).
    boundary_id = _new(reg, tool="boundary")
    boundary = _row(reg, boundary_id)
    at_expiry = _at(boundary, ttl)
    assert effective_state(boundary, now=at_expiry, ttl_hours=TTL) == "pending"
    assert decide(reg, boundary_id, to="approved", by="cli", now=at_expiry, ttl_hours=TTL)
    assert _row(reg, boundary_id).state == "approved"

    # expire refuses a request not yet past its expiry (the boundary instant included).
    for early in (_at(row, ttl - ms), _at(row, ttl)):
        assert expire(reg, approval_id, now=early, ttl_hours=TTL, by="startup") is False
        assert _row(reg, approval_id) == row
    assert expire(reg, approval_id, now=past, ttl_hours=TTL, by="system:startup") is True
    expired = _row(reg, approval_id)
    assert expired.state == "expired"
    assert expired.decided_by == "system:startup" and expired.decided_at == past
    assert expire(reg, approval_id, now=past, ttl_hours=TTL, by="again") is False
    assert decide(reg, approval_id, to="approved", by="cli", now=past, ttl_hours=TTL) is False
    assert _row(reg, approval_id) == expired

    # `now` and `ttl_hours` are required: no caller approves an expired request by omission.
    other = _new(reg, tool="other")
    before = _all_rows(data_home / "registry.db")
    with pytest.raises(TypeError):
        decide(reg, other, to="approved", by="cli", ttl_hours=TTL)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        decide(reg, other, to="approved", by="cli", now=past)  # type: ignore[call-arg]
    assert _all_rows(data_home / "registry.db") == before


def test_finish_moves_only_an_approved_request__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    approved_id = _new(reg, tool="a")
    now = _row(reg, approved_id).requested_at
    assert decide(reg, approved_id, to="approved", by="cli_approve", now=now, ttl_hours=TTL)
    result = {"deleted": "é", "bytes": 3}
    assert finish(reg, approved_id, to="done", result=result, by="cli_approve") is True
    done = _row(reg, approved_id)
    assert done.state == "done" and json.loads(done.result_json or "null") == result
    assert done.decided_by == "cli_approve"
    assert finish(reg, approved_id, to="failed", result={}, by="cli_approve") is False
    assert _row(reg, approved_id) == done

    failed_id = _new(reg, tool="f")
    assert decide(reg, failed_id, to="approved", by="cli_approve", now=now, ttl_hours=TTL)
    assert finish(reg, failed_id, to="failed", result={"error": "x"}, by="cli_approve") is True
    assert _row(reg, failed_id).state == "failed"

    pending_id = _new(reg, tool="p")
    pending = _row(reg, pending_id)
    assert finish(reg, pending_id, to="done", result={}, by="cli_approve") is False
    assert _row(reg, pending_id) == pending

    denied_id = _new(reg, tool="d")
    assert decide(reg, denied_id, to="denied", by="cli_approve", now=now, ttl_hours=TTL)
    denied = _row(reg, denied_id)
    assert finish(reg, denied_id, to="done", result={}, by="cli_approve") is False
    assert _row(reg, denied_id) == denied


def test_invalid_arguments_write_nothing__STO_032(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    approval_id = _new(reg)
    now = _row(reg, approval_id).requested_at
    db = data_home / "registry.db"
    before = _all_rows(db)
    calls = [
        lambda: decide(reg, approval_id, to="done", by="x", now=now, ttl_hours=TTL),  # type: ignore[arg-type]
        lambda: decide(reg, approval_id, to="approved", by="x", now="yesterday", ttl_hours=TTL),
        lambda: decide(reg, approval_id, to="approved", by="x", now=now, ttl_hours=-1),
        lambda: fail(reg, approval_id, reason="bored", by="x"),  # type: ignore[arg-type]
        lambda: expire(reg, approval_id, now="soon", ttl_hours=TTL, by="x"),
        lambda: finish(reg, approval_id, to="approved", result={}, by="x"),  # type: ignore[arg-type]
        lambda: finish(reg, approval_id, to="done", result={"x": object()}, by="x"),
    ]
    for call in calls:
        with pytest.raises(ValueError):
            call()
    assert _all_rows(db) == before


# --- error classes at the boundary ------------------------------------------------------------


@pytest.mark.skipif(
    sys.platform != "win32" and hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root ignores file modes",
)
def test_readonly_registry_refuses_approval_writes__STO_032__STO_034(data_home: Path) -> None:
    reg, _ = make_registry(data_home)
    pending_id = _new(reg, tool="p")
    approved_id = _new(reg, tool="a")
    now = _row(reg, approved_id).requested_at
    assert decide(reg, approved_id, to="approved", by="cli_approve", now=now, ttl_hours=TTL)
    db = data_home / "registry.db"
    before = _all_rows(db)
    far = _at(_row(reg, pending_id), timedelta(hours=TTL * 2))
    with read_only_file(db):
        ro, _ = make_registry(data_home)
        assert ro.readonly() is True
        calls = [
            lambda: decide(ro, pending_id, to="approved", by="x", now=now, ttl_hours=TTL),
            lambda: fail(ro, pending_id, reason="job_gone", by="x"),
            lambda: expire(ro, pending_id, now=far, ttl_hours=TTL, by="x"),
            lambda: finish(ro, approved_id, to="done", result={}, by="x"),
        ]
        for call in calls:
            with pytest.raises(RagError) as info:
                call()
            assert info.value.code == "STO_REGISTRY_READONLY"
        assert _row(ro, pending_id).state == "pending"
        assert _row(ro, approved_id).state == "approved"
    assert _all_rows(db) == before


def test_busy_registry_raises_retryable_and_a_retry_is_safe__STO_032(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`STO_DB_BUSY` after STO-055's retries is raised (retry class); the row is unchanged, and
    the same call run again once the lock frees decides it exactly once."""
    reg, _ = make_registry(data_home, data__sqlite__busy_timeout_ms=50)
    approval_id = _new(reg)
    now = _row(reg, approval_id).requested_at
    monkeypatch.setattr("retrellysrag.storage.sqlite._sleep", lambda _s: None)
    db = data_home / "registry.db"
    holder = sqlite3.connect(str(db), isolation_level=None, timeout=0)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(RagError) as info:
            decide(reg, approval_id, to="approved", by="cli", now=now, ttl_hours=TTL)
        assert info.value.code == "STO_DB_BUSY" and info.value.retryable is True
        holder.execute("ROLLBACK")
    finally:
        holder.close()
    assert _row(reg, approval_id).state == "pending"
    assert decide(reg, approval_id, to="approved", by="cli", now=now, ttl_hours=TTL) is True
    assert decide(reg, approval_id, to="approved", by="cli", now=now, ttl_hours=TTL) is False


def test_approvals_check_the_registry_version_first__STO_032__STO_253(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SR-11: every operation calls `require_version(REGISTRY_VERSION_NEEDED)` before it reads
    or writes; a refusal there leaves the table untouched."""
    reg, _ = make_registry(data_home)
    pending_id = _new(reg, tool="p")
    now = _row(reg, pending_id).requested_at
    db = data_home / "registry.db"
    before = _all_rows(db)
    assert REGISTRY_VERSION_NEEDED == 1
    seen: list[int] = []

    def refuse(needed: int) -> None:
        seen.append(needed)
        raise make_error("STO_SCHEMA_TOO_NEW")

    monkeypatch.setattr(reg, "require_version", refuse)
    far = _at(_row_unchecked(db, pending_id), timedelta(hours=TTL * 2))
    calls = [
        lambda: get_approval(reg, pending_id),
        lambda: decide(reg, pending_id, to="approved", by="x", now=now, ttl_hours=TTL),
        lambda: fail(reg, pending_id, reason="job_gone", by="x"),
        lambda: expire(reg, pending_id, now=far, ttl_hours=TTL, by="x"),
        lambda: finish(reg, pending_id, to="done", result={}, by="x"),
    ]
    for call in calls:
        with pytest.raises(RagError) as info:
            call()
        assert info.value.code == "STO_SCHEMA_TOO_NEW"
    assert seen == [REGISTRY_VERSION_NEEDED] * len(calls)
    assert _all_rows(db) == before


def _row_unchecked(db: Path, approval_id: str) -> ApprovalRow:
    """The row read straight from the file (the registry's own reads are refused here)."""
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        values = conn.execute(
            "SELECT approval_id, kind, tool, parameters_json, summary, requested_at,"
            " requested_by, state, decided_at, decided_by, result_json"
            " FROM pending_approvals WHERE approval_id = ?",
            (approval_id,),
        ).fetchone()
    finally:
        conn.close()
    return ApprovalRow(*values)
