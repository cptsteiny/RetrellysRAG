"""The job queue: enqueue, claim, checkpoint, control, recovery, dead letters, reports (Task 16).

Lease-carrying writes ask the lease verifier of `corpus.py` (the worker lease installs the real
one). The fixture here installs one that says yes for every token, so what these tests check is
the fence in the SQL: the corpus fence `corpus_meta.lease_generation` (STO-197) and the job row
(`state = 'running' AND lease_generation = ?`, STO-162). `Env` becomes holder at generation 1
through `requeue_orphaned`, which is the step 6 transaction of an acquire (STO-190).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import sqlite3
import sys
import time
import types
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text, utc_now
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage import jobs as jobs_module
from retrellysrag.storage.corpus import SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import (
    JobFinal,
    JobNotFound,
    JobRecord,
    LeaseLost,
    LeaseToken,
    SqliteJobQueue,
    peak_memory_bytes,
)
from tests.support.store_fixtures import make_registry

JOB_ID = re.compile(r"^job_[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


@pytest.fixture(autouse=True)
def allow_all_leases() -> Iterator[None]:
    """A verifier that accepts every token, so only the SQL fence decides (see module doc)."""
    set_lease_verifier(lambda token: True)
    yield
    set_lease_verifier(None)


class Env:
    def __init__(self, data_home: Path, **overrides: object) -> None:
        self.registry, self.cfg = make_registry(data_home, **overrides)
        self.record: CorpusRecord = self.registry.create_corpus("alpha")
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.queue = SqliteJobQueue(self.store, self.cfg)
        self.uid = self.record.corpus_uid
        self.hold(1)

    def token(self, generation: int = 1, holder: str = "wk_test") -> LeaseToken:
        return LeaseToken(self.uid, holder, generation)

    def hold(self, generation: int) -> list[str]:
        """Become holder at `generation`: acquire step 6 (fence raise and recovery)."""
        return self.queue.requeue_orphaned(self.token(generation))

    def fence(self) -> int:
        rows = self.sql(
            "SELECT CAST(value AS INTEGER) FROM corpus_meta WHERE key = 'lease_generation'"
        )
        return int(rows[0][0])

    def digest(self) -> list[tuple]:
        """Every row of every table, to show a refused write changed nothing."""
        with self.store.read() as txn:
            names = [
                r[0]
                for r in txn.query(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                    " AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            return [(n, sorted(map(repr, txn.query(f'SELECT * FROM "{n}"')))) for n in names]

    def sql(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def exec(self, sql: str, params: tuple = ()) -> None:
        with self.store.write(name="test.sql") as txn:
            txn.execute(sql, params)

    def finish_ok(self, job: JobRecord, generation: int = 1) -> None:
        self.queue.finish(self.token(generation), job.job_id, "succeeded", result={}, report={})


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    e = Env(data_home)
    try:
        yield e
    finally:
        e.store.close()


def _env_with(data_home: Path, **overrides: object) -> Env:
    return Env(data_home, **overrides)


def _insert_source(txn, uid: str, name: str) -> None:  # type: ignore[no-untyped-def]
    txn.execute(
        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
        " VALUES (?, ?, 'file', 'active', ?)",
        (source_id(uid, name), name, utc_now()),
    )


# --- MST-090, MST-091 ----------------------------------------------------------------------


def test_job_record_fields__MST_090(env: Env) -> None:
    job = env.queue.enqueue(
        "ingest", {"path": "a"}, "free", priority=3, estimate={"units": 4}, requested_by="cli"
    )
    names = {f.name for f in dataclasses.fields(JobRecord)}
    assert {
        "job_id",
        "kind",
        "corpus_uid",
        "parameters",
        "cost_class",
        "state",
        "progress",
        "estimate",
        "result",
        "dead_letter_count",
    } <= names
    assert job.kind == "ingest"
    assert job.corpus_uid == env.uid
    assert job.parameters == {"path": "a"}
    assert job.cost_class == "free"
    assert job.state == "queued"
    assert job.progress is None
    assert job.estimate == {"units": 4}
    assert job.result is None
    assert job.dead_letter_count == 0
    assert job.priority == 3
    # The count is computed from the dead-letter rows of the job (STO-167).
    for subject in ("s1", "s2"):
        env.queue.record_failure(
            env.token(), kind="document", subject=subject, step="parse", error_code="X",
            message="m", job_id=job.job_id,
        )  # fmt: skip
    assert env.queue.get(job.job_id).dead_letter_count == 2


def test_job_states__MST_091(env: Env) -> None:
    states = ("queued", "running", "paused", "succeeded", "failed", "cancelled")
    for i, state in enumerate(states):
        env.exec(
            "INSERT INTO jobs (job_id, kind, cost_class, state, created_at)"
            " VALUES (?, 'k', 'free', ?, ?)",
            (f"job_x{i}", state, utc_now()),
        )
    with pytest.raises(sqlite3.IntegrityError):
        env.exec(
            "INSERT INTO jobs (job_id, kind, cost_class, state, created_at)"
            " VALUES ('job_bad', 'k', 'free', 'bogus', ?)",
            (utc_now(),),
        )
    assert {s for (s,) in env.sql("SELECT state FROM jobs")} == set(states)


# --- STO-160 -------------------------------------------------------------------------------


def test_enqueue__STO_160(env: Env) -> None:
    set_lease_verifier(None)  # enqueue and control need no lease (STO-053)
    job = env.queue.enqueue("ingest", {}, "free")
    assert JOB_ID.match(job.job_id)
    assert job.state == "queued"
    assert job.created_at.endswith("Z")
    assert env.queue.get(job.job_id) == job

    consent = env.queue.enqueue("embed", {}, "paid", needs_consent=True)
    assert consent.state == "paused"
    assert consent.pause_reason == "consent"
    set_lease_verifier(lambda token: True)  # the claim is a lease-carrying write (STO-197)
    first = env.queue.claim_next(env.token())
    assert first is not None
    assert first.job_id == job.job_id
    env.finish_ok(first)
    assert env.queue.claim_next(env.token()) is None  # paused jobs are not claimed
    resumed = env.queue.resume(consent.job_id)
    assert resumed.state == "queued"
    assert resumed.pause_reason is None


def test_enqueue_from_second_connection__STO_160(env: Env) -> None:
    other = SqliteCorpusStore.open(env.record, "write", env.cfg)
    try:
        job = SqliteJobQueue(other, env.cfg).enqueue("ingest", {}, "free")
    finally:
        other.close()
    assert env.queue.get(job.job_id).state == "queued"


# --- STO-161 -------------------------------------------------------------------------------


def test_claim_order_and_limit__STO_161(env: Env) -> None:
    a = env.queue.enqueue("k", {}, "free")
    b = env.queue.enqueue("k", {}, "free", priority=5)
    c = env.queue.enqueue("k", {}, "free")
    future = to_utc_text(parse_utc_text(utc_now()) + timedelta(hours=1))
    env.queue.enqueue("k", {}, "free", priority=9, not_before=future)

    env.hold(2)
    first = env.queue.claim_next(env.token(2, "wk_me"))
    assert first is not None
    assert first.job_id == b.job_id  # priority first
    assert first.state == "running"
    assert first.attempts == 1
    assert (first.lease_holder, first.lease_generation) == ("wk_me", 2)
    assert first.started_at is not None
    assert env.queue.claim_next(env.token(2)) is None  # max_running_jobs is 1
    env.finish_ok(first, 2)

    second = env.queue.claim_next(env.token(2))
    assert second is not None
    assert second.job_id == a.job_id  # then creation order
    env.finish_ok(second, 2)
    third = env.queue.claim_next(env.token(2))
    assert third is not None
    assert third.job_id == c.job_id
    env.finish_ok(third, 2)
    assert env.queue.claim_next(env.token(2)) is None  # the future job is skipped


def test_claim_respects_configured_limit__STO_161(data_home: Path) -> None:
    e = _env_with(data_home, data__worker__max_running_jobs=2)
    try:
        for _ in range(3):
            e.queue.enqueue("k", {}, "free")
        assert e.queue.claim_next(e.token()) is not None
        assert e.queue.claim_next(e.token()) is not None
        assert e.queue.claim_next(e.token()) is None
    finally:
        e.store.close()


def test_claim_can_skip_cpu_heavy__STO_161(env: Env) -> None:
    heavy = env.queue.enqueue("build", {}, "cpu-heavy", priority=5)
    light = env.queue.enqueue("k", {}, "free")
    got = env.queue.claim_next(env.token(), skip_cpu_heavy=True)
    assert got is not None
    assert got.job_id == light.job_id
    env.finish_ok(got)
    assert env.queue.claim_next(env.token(), skip_cpu_heavy=True) is None
    again = env.queue.claim_next(env.token())
    assert again is not None
    assert again.job_id == heavy.job_id


# --- STO-162, MST-092 ----------------------------------------------------------------------


def test_checkpoint_fenced_and_idempotent__STO_162(env: Env) -> None:
    env.queue.enqueue("ingest", {}, "free")
    env.hold(2)
    job = env.queue.claim_next(env.token(2))
    assert job is not None
    calls: list[str] = []

    def apply_named(name: str):  # type: ignore[no-untyped-def]
        def apply(txn) -> None:  # type: ignore[no-untyped-def]
            calls.append(name)
            _insert_source(txn, env.uid, name)

        return apply

    epoch_before = env.store.epoch().epoch
    # A stale generation raises LeaseLost, and the unit's data is not written.
    with pytest.raises(LeaseLost):
        env.queue.checkpoint(
            env.token(1), job.job_id, "u1", {"done": 1}, apply_named("f1"), epoch_reason="document"
        )
    assert calls == []
    assert env.sql("SELECT count(*) FROM sources") == [(0,)]
    assert env.sql("SELECT count(*) FROM job_checkpoints") == [(0,)]
    assert env.queue.get(job.job_id).progress is None

    env.queue.checkpoint(
        env.token(2), job.job_id, "u1", {"done": 1}, apply_named("f1"), epoch_reason="document"
    )
    assert calls == ["f1"]
    assert env.sql("SELECT count(*) FROM sources") == [(1,)]
    assert env.queue.done_units(job.job_id) == {"u1"}
    assert env.queue.get(job.job_id).progress == {"done": 1}
    assert env.store.epoch().epoch == epoch_before + 1

    # A repeated unit changes nothing: no apply, no progress, no epoch raise.
    env.queue.checkpoint(
        env.token(2), job.job_id, "u1", {"done": 99}, apply_named("f1b"), epoch_reason="document"
    )
    assert calls == ["f1"]
    assert env.queue.get(job.job_id).progress == {"done": 1}
    assert env.store.epoch().epoch == epoch_before + 1
    # ...but it still checks the fence.
    with pytest.raises(LeaseLost):
        env.queue.checkpoint(env.token(1), job.job_id, "u1", {}, apply_named("x"))

    # A failing apply rolls the whole unit back, including its checkpoint row.
    def broken(txn) -> None:  # type: ignore[no-untyped-def]
        _insert_source(txn, env.uid, "half")
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        env.queue.checkpoint(env.token(2), job.job_id, "u2", {"done": 2}, broken)
    assert env.queue.done_units(job.job_id) == {"u1"}
    assert env.sql("SELECT count(*) FROM sources") == [(1,)]


def test_checkpoint_needs_running_job_and_verified_lease__STO_162(env: Env) -> None:
    env.queue.enqueue("ingest", {}, "free")
    job = env.queue.claim_next(env.token())
    assert job is not None
    # The verifier of corpus.py refuses: the content write is refused with the same LeaseLost.
    set_lease_verifier(lambda token: False)
    with pytest.raises(LeaseLost):
        env.queue.checkpoint(env.token(), job.job_id, "u1", {}, lambda txn: None)
    set_lease_verifier(lambda token: True)
    env.finish_ok(job)
    # A job that left `running` fences the same token out.
    with pytest.raises(LeaseLost):
        env.queue.checkpoint(env.token(), job.job_id, "u2", {}, lambda txn: None)
    assert corpus_module.LeaseLost is LeaseLost


def test_checkpoints_deleted_on_success_kept_otherwise__STO_162(env: Env) -> None:
    env.queue.enqueue("a", {}, "free")
    ok = env.queue.claim_next(env.token())
    assert ok is not None
    env.queue.checkpoint(env.token(), ok.job_id, "u1", {}, lambda txn: None)
    env.queue.finish(env.token(), ok.job_id, "succeeded", result={"n": 1}, report={})
    assert env.queue.done_units(ok.job_id) == set()
    assert env.queue.get(ok.job_id).result == {"n": 1}

    env.queue.enqueue("b", {}, "free")
    bad = env.queue.claim_next(env.token())
    assert bad is not None
    env.queue.checkpoint(env.token(), bad.job_id, "u1", {}, lambda txn: None)
    env.queue.finish(
        env.token(), bad.job_id, "failed", result=None, report={}, error_code="STO_JOB_CRASH_LOOP"
    )
    assert env.queue.done_units(bad.job_id) == {"u1"}
    failed = env.queue.get(bad.job_id)
    assert failed.state == "failed"
    assert failed.error_code == "STO_JOB_CRASH_LOOP"
    assert failed.finished_at is not None


def test_checkpoint_per_unit__MST_092(env: Env) -> None:
    env.queue.enqueue("ingest", {}, "free")
    job = env.queue.claim_next(env.token())
    assert job is not None
    for unit in ("a", "b"):
        env.queue.checkpoint(env.token(), job.job_id, unit, {"unit": unit}, lambda txn: None)
    # Another process cancels while unit c is in progress; c never commits.
    env.queue.set_control(job.job_id, "cancel")
    assert env.queue.control_requested(job.job_id) == "cancel"
    env.queue.finish(env.token(), job.job_id, "cancelled", result=None, report={})
    assert env.queue.done_units(job.job_id) == {"a", "b"}
    assert env.queue.get(job.job_id).state == "cancelled"


# --- STO-164 -------------------------------------------------------------------------------


def test_pause_cancel_resume__STO_164(env: Env) -> None:
    queued = env.queue.enqueue("k", {}, "free")
    assert env.queue.set_control(queued.job_id, "pause").state == "paused"
    assert env.queue.resume(queued.job_id).state == "queued"
    cancelled = env.queue.set_control(queued.job_id, "cancel")
    assert cancelled.state == "cancelled"
    assert cancelled.finished_at is not None

    env.queue.enqueue("k", {}, "free")
    running = env.queue.claim_next(env.token())
    assert running is not None
    # A running job keeps running until the runner reads `control` at a checkpoint.
    after = env.queue.set_control(running.job_id, "pause")
    assert after.state == "running"
    assert after.control == "pause"
    assert env.queue.control_requested(running.job_id) == "pause"
    env.queue.checkpoint(env.token(), running.job_id, "u1", {}, lambda txn: None)
    env.queue.finish(env.token(), running.job_id, "paused", result=None, report={})
    paused = env.queue.get(running.job_id)
    assert (paused.state, paused.control, paused.finished_at) == ("paused", "none", None)
    assert paused.lease_holder is None
    assert env.queue.done_units(running.job_id) == {"u1"}  # kept for the resume
    assert env.queue.resume(running.job_id).state == "queued"
    again = env.queue.claim_next(env.token())
    assert again is not None
    assert again.job_id == running.job_id
    assert again.attempts == 2

    env.queue.set_control(again.job_id, "cancel")
    env.queue.finish(env.token(), again.job_id, "cancelled", result=None, report={})
    assert env.queue.get(again.job_id).state == "cancelled"


def test_cancel_of_paused_job_is_at_once__STO_164(env: Env) -> None:
    """D-058: a denied approval cancels the job waiting paused."""
    job = env.queue.enqueue("k", {}, "paid", needs_consent=True)
    assert env.queue.set_control(job.job_id, "cancel").state == "cancelled"


def test_finished_job_never_changes__STO_164(env: Env) -> None:
    ids = []
    for state in ("succeeded", "failed", "cancelled"):
        job = env.queue.enqueue("k", {}, "free")
        claimed = env.queue.claim_next(env.token())
        assert claimed is not None
        env.queue.finish(env.token(), claimed.job_id, state, result=None, report={})  # type: ignore[arg-type]
        ids.append(job.job_id)
    for job_id in ids:
        for control in ("pause", "cancel"):
            with pytest.raises(JobFinal):
                env.queue.set_control(job_id, control)  # type: ignore[arg-type]
        with pytest.raises(JobFinal):
            env.queue.resume(job_id)
    with pytest.raises(JobNotFound):
        env.queue.set_control("job_nope", "pause")


# --- STO-165 -------------------------------------------------------------------------------


def test_preemption__STO_165(env: Env) -> None:
    env.queue.enqueue("backfill", {}, "free", priority=-10)
    running = env.queue.claim_next(env.token())
    assert running is not None
    env.queue.enqueue("same", {}, "free", priority=-10)
    assert env.queue.should_preempt(env.token(), running) is False
    ingest = env.queue.enqueue("ingest", {}, "free", priority=0)
    assert env.queue.should_preempt(env.token(), running) is True

    env.exec("UPDATE jobs SET crash_resumes = 1 WHERE job_id = ?", (running.job_id,))
    env.queue.requeue(env.token(), running.job_id)
    back = env.queue.get(running.job_id)
    assert back.state == "queued"
    assert back.crash_resumes == 1  # untouched by preemption
    assert back.lease_holder is None
    assert back.lease_generation is None
    nxt = env.queue.claim_next(env.token())
    assert nxt is not None
    assert nxt.job_id == ingest.job_id
    with pytest.raises(LeaseLost):  # no longer running under that token
        env.queue.requeue(env.token(), running.job_id)


def test_no_preemption_below_the_running_limit__STO_165(data_home: Path) -> None:
    e = _env_with(data_home, data__worker__max_running_jobs=2)
    try:
        e.queue.enqueue("low", {}, "free", priority=-10)
        running = e.queue.claim_next(e.token())
        assert running is not None
        e.queue.enqueue("high", {}, "free", priority=0)
        assert e.queue.should_preempt(e.token(), running) is False  # a slot is free
    finally:
        e.store.close()


# --- STO-166 -------------------------------------------------------------------------------


def test_crash_recovery_requeue_and_loop_limit__STO_166(env: Env) -> None:
    env.queue.enqueue("k", {}, "free")
    job = env.queue.claim_next(env.token(1))
    assert job is not None
    env.queue.enqueue("other", {}, "free")
    # The fence is already at 1: a second step 6 at generation 1 has lost the lease (STO-195).
    with pytest.raises(LeaseLost):
        env.queue.requeue_orphaned(env.token(1))
    assert env.queue.get(job.job_id).state == "running"

    assert env.queue.requeue_orphaned(env.token(2)) == [job.job_id]
    back = env.queue.get(job.job_id)
    assert back.state == "queued"
    assert back.crash_resumes == 1
    assert back.lease_holder is None
    assert back.attempts == 1  # a claim counts attempts, recovery does not

    # The third recovery reaches max_crash_resumes (3) and fails the job.
    env.exec("UPDATE jobs SET crash_resumes = 2 WHERE job_id = ?", (job.job_id,))
    again = env.queue.claim_next(env.token(2))
    assert again is not None
    assert again.job_id == job.job_id
    assert env.queue.requeue_orphaned(env.token(3)) == [job.job_id]
    failed = env.queue.get(job.job_id)
    assert failed.state == "failed"
    assert failed.error_code == "STO_JOB_CRASH_LOOP"
    assert failed.crash_resumes == 3
    assert failed.finished_at is not None
    assert env.sql("SELECT count(*) FROM run_reports WHERE job_id = ?", (job.job_id,)) == [(1,)]


# --- STO-167 -------------------------------------------------------------------------------


def test_dead_letters_upsert_and_resolve__STO_167(env: Env) -> None:
    def fail(message: str, job_id: str = "job_1") -> None:
        env.queue.record_failure(
            env.token(),
            kind="document",
            subject="sv_1",
            step="parse",
            error_code="ING_PARSE",
            message=message,
            job_id=job_id,
            source_id="src_1",
        )

    fail("first")
    (first,) = env.sql("SELECT attempts, message, first_seen_at, last_seen_at FROM dead_letters")
    assert first[:2] == (1, "first")
    fail("second", "job_2")
    rows = env.sql(
        "SELECT attempts, message, first_seen_at, last_seen_at, job_id, state FROM dead_letters"
    )
    assert len(rows) == 1
    assert rows[0][0] == 2
    assert rows[0][1] == "second"
    assert rows[0][2] == first[2]
    assert rows[0][3] >= first[3]
    assert rows[0][4:] == ("job_2", "open")
    # Another step or kind is another row.
    env.queue.record_failure(
        env.token(), kind="document", subject="sv_1", step="chunk", error_code="E", message="m",
        job_id="job_2",
    )  # fmt: skip
    assert env.sql("SELECT count(*) FROM dead_letters") == [(2,)]

    env.queue.resolve_subject(env.token(), "document", "sv_1")
    assert {s for (s,) in env.sql("SELECT state FROM dead_letters")} == {"resolved"}
    # A failure after the resolution opens the row again, counting from one.
    fail("third")
    assert env.sql(
        "SELECT attempts, state FROM dead_letters WHERE subject = 'sv_1' AND step = 'parse'"
    ) == [(1, "open")]


def test_dead_letter_message_is_cut_to_the_limit__STO_167(env: Env) -> None:
    env.queue.record_failure(
        env.token(),
        kind="artifact",
        subject="a",
        step="s",
        error_code="E",
        message="x" * 1000,
        job_id="job_1",
    )
    ((length,),) = env.sql("SELECT length(message) FROM dead_letters")
    assert length == 300


# --- STO-168, MST-093 ----------------------------------------------------------------------


def test_run_report_and_retention__STO_168(env: Env) -> None:
    env.queue.enqueue("k", {}, "free")
    job = env.queue.claim_next(env.token())
    assert job is not None
    env.queue.finish(
        env.token(), job.job_id, "succeeded", result={"n": 1}, report={"counts": {"parse": 3}}
    )
    # The state and the report are in the same transaction: both are there, or neither.
    ((state, report_json),) = env.sql(
        "SELECT j.state, r.report_json FROM jobs j JOIN run_reports r USING (job_id)"
        " WHERE j.job_id = ?",
        (job.job_id,),
    )
    assert state == "succeeded"
    assert json.loads(report_json)["counts"] == {"parse": 3}

    # A report that cannot be stored (not JSON) leaves the job running.
    env.queue.enqueue("k2", {}, "free")
    other = env.queue.claim_next(env.token())
    assert other is not None
    with pytest.raises(TypeError):
        env.queue.finish(
            env.token(), other.job_id, "succeeded", result=None, report={"x": object()}
        )
    assert env.queue.get(other.job_id).state == "running"
    assert env.sql("SELECT count(*) FROM run_reports WHERE job_id = ?", (other.job_id,)) == [(0,)]


def test_purge_finished_keeps_failed_twice_as_long__STO_168(env: Env) -> None:
    now = parse_utc_text(utc_now())

    def ago(days: int) -> str:
        return to_utc_text(now - timedelta(days=days))

    rows = [
        ("job_ok_old", "succeeded", ago(31)),
        ("job_ok_new", "succeeded", ago(29)),
        ("job_bad_mid", "failed", ago(31)),
        ("job_bad_old", "failed", ago(61)),
        ("job_bad_new", "failed", ago(10)),
        ("job_cancel_old", "cancelled", ago(40)),
        ("job_paused", "paused", ago(90)),
    ]
    for job_id, state, finished in rows:
        env.exec(
            "INSERT INTO jobs (job_id, kind, cost_class, state, created_at, finished_at)"
            " VALUES (?, 'k', 'free', ?, ?, ?)",
            (job_id, state, ago(100), finished),
        )
        env.exec(
            "INSERT INTO run_reports (job_id, report_json, created_at) VALUES (?, '{}', ?)",
            (job_id, finished),
        )
        env.exec(
            "INSERT INTO job_checkpoints (job_id, unit_key, done_at) VALUES (?, 'u', ?)",
            (job_id, finished),
        )
    # The caller passes `now - retention_days`; failed jobs get retention_days more.
    removed = env.queue.purge_finished(ago(30))
    assert removed == 3
    left = {j for (j,) in env.sql("SELECT job_id FROM jobs")}
    assert left == {"job_ok_new", "job_bad_mid", "job_bad_new", "job_paused"}
    assert {j for (j,) in env.sql("SELECT job_id FROM run_reports")} == left
    assert {j for (j,) in env.sql("SELECT job_id FROM job_checkpoints")} == left


def test_final_state_writes_run_report__MST_093(env: Env) -> None:
    env.queue.enqueue("k", {}, "free")
    job = env.queue.claim_next(env.token())
    assert job is not None
    env.queue.record_failure(
        env.token(), kind="document", subject="sv_1", step="parse", error_code="ING_PARSE",
        message="bad", job_id=job.job_id,
    )  # fmt: skip
    env.queue.finish(
        env.token(),
        job.job_id,
        "succeeded",
        result={},
        report={
            "counts": {"parse": 2},
            "timings": {"parse_s": 1.5},
            "tokens": {"input": 10, "output": 5},
            "cost_usd": 0.25,
        },
    )
    ((report_json,),) = env.sql("SELECT report_json FROM run_reports")
    report = json.loads(report_json)
    assert {"counts", "timings", "tokens", "cost_usd", "peak_memory_bytes", "dead_letters"} <= set(
        report
    )
    assert report["counts"] == {"parse": 2}
    assert report["timings"] == {"parse_s": 1.5}
    assert report["tokens"] == {"input": 10, "output": 5}
    assert report["cost_usd"] == 0.25
    assert report["dead_letters"][0]["subject"] == "sv_1"
    assert report["dead_letters"][0]["step"] == "parse"
    assert report["peak_memory_bytes"] is None or report["peak_memory_bytes"] > 0


def test_report_defaults_when_the_runner_gives_none__MST_093(env: Env) -> None:
    env.queue.enqueue("k", {}, "free")
    job = env.queue.claim_next(env.token())
    assert job is not None
    env.queue.finish(env.token(), job.job_id, "failed", result=None, report={}, error_code="E_X")
    ((report_json,),) = env.sql("SELECT report_json FROM run_reports")
    report = json.loads(report_json)
    assert report["counts"] == {}
    assert report["timings"] == {}
    assert report["cost_usd"] == 0.0
    assert report["dead_letters"] == []


def test_peak_memory_units_per_platform__MST_093(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_resource = types.SimpleNamespace(
        RUSAGE_SELF=0, getrusage=lambda who: types.SimpleNamespace(ru_maxrss=2048)
    )
    monkeypatch.setitem(sys.modules, "resource", fake_resource)
    monkeypatch.setattr(jobs_module.sys, "platform", "linux")
    assert peak_memory_bytes() == 2048 * 1024  # Linux reports kilobytes
    monkeypatch.setattr(jobs_module.sys, "platform", "darwin")
    assert peak_memory_bytes() == 2048  # macOS reports bytes

    fake_psutil = types.SimpleNamespace(
        Process=lambda: types.SimpleNamespace(
            memory_info=lambda: types.SimpleNamespace(peak_wset=777)
        )
    )
    monkeypatch.setitem(sys.modules, "psutil", fake_psutil)
    monkeypatch.setattr(jobs_module.sys, "platform", "win32")
    assert peak_memory_bytes() == 777


def test_peak_memory_is_none_when_unavailable__MST_093(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(who: int) -> None:
        raise OSError("no")

    monkeypatch.setitem(
        sys.modules, "resource", types.SimpleNamespace(RUSAGE_SELF=0, getrusage=boom)
    )
    monkeypatch.setattr(jobs_module.sys, "platform", "linux")
    assert peak_memory_bytes() is None


# --- STO-197: the corpus fence ---------------------------------------------------------------


def test_each_lease_carrying_write_below_the_fence_changes_nothing__STO_197(env: Env) -> None:
    env.queue.enqueue("k", {}, "free")
    job = env.queue.claim_next(env.token(1))  # running under generation 1
    assert job is not None
    env.queue.checkpoint(env.token(1), job.job_id, "u1", {"n": 1}, lambda txn: None)
    env.queue.set_control(job.job_id, "pause")  # a request any process may write
    env.queue.enqueue("k", {}, "free", priority=5)
    for subject in ("open", "done"):  # dead letters of the holder (STO-167)
        env.queue.record_failure(
            env.token(1), kind="document", subject=subject, step="parse", error_code="E",
            message="m", job_id=job.job_id,
        )  # fmt: skip
    env.queue.resolve_subject(env.token(1), "document", "done")
    # A successor's step 6 raised the fence to 2; its recovery has not touched the job here,
    # so only the corpus fence can refuse the old holder.
    env.exec("UPDATE corpus_meta SET value = '2' WHERE key = 'lease_generation'")
    before = env.digest()
    stale = env.token(1)

    def content_write() -> None:
        with env.store.write(name="test.content", lease=stale, content=True) as txn:
            _insert_source(txn, env.uid, "late")
            env.store.bump_epoch(txn, "document")

    def finish(state: str, **kw: object):  # type: ignore[no-untyped-def]
        return lambda: env.queue.finish(stale, job.job_id, state, result=None, report={}, **kw)  # type: ignore[arg-type]

    writes = {
        "claim": lambda: env.queue.claim_next(stale),
        "checkpoint": lambda: env.queue.checkpoint(
            stale, job.job_id, "u2", {"n": 2}, lambda txn: _insert_source(txn, env.uid, "x")
        ),
        "finish succeeded": finish("succeeded"),
        "finish failed": finish("failed", error_code="STO_DB_BUSY"),
        "finish retried": finish("succeeded"),
        "cancel by the runner": finish("cancelled"),
        "pause by the runner": finish("paused"),
        "pause for disk": finish("paused", pause_reason="disk"),
        "requeue": lambda: env.queue.requeue(stale, job.job_id),
        "content write": content_write,
        # S1-F1: a late failure must not reopen a resolved row, nor a late success resolve one.
        "dead letter": lambda: env.queue.record_failure(
            stale,
            kind="document",
            subject="done",
            step="parse",
            error_code="E",
            message="late",
            job_id=job.job_id,
        ),
        "new dead letter": lambda: env.queue.record_failure(
            stale,
            kind="document",
            subject="new",
            step="parse",
            error_code="E",
            message="late",
            job_id=job.job_id,
        ),
        "resolve": lambda: env.queue.resolve_subject(stale, "document", "open"),
    }
    for name, write in writes.items():
        with pytest.raises(LeaseLost):
            write()
        assert env.digest() == before, name


def test_step_6_raises_the_fence_with_recovery__STO_197__STO_166(env: Env) -> None:
    assert env.fence() == 1  # `Env` became holder at generation 1
    env.queue.enqueue("k", {}, "free")
    assert env.hold(3) == []  # the fence only rises; numbers may be skipped
    assert env.fence() == 3
    claimed = env.queue.claim_next(env.token(3))
    assert claimed is not None
    before = env.digest()
    for generation in (2, 3):  # not above the stored one: this process lost the lease
        with pytest.raises(LeaseLost):
            env.hold(generation)
        assert env.digest() == before
    # A database without the row gets it at step 6, starting at the highest job generation.
    env.exec("DELETE FROM corpus_meta WHERE key = 'lease_generation'")
    with pytest.raises(LeaseLost):
        env.hold(3)  # the job holds 3: the row would start at 3, so nothing is kept
    assert env.sql("SELECT count(*) FROM corpus_meta WHERE key = 'lease_generation'") == [(0,)]
    assert env.hold(4) == [claimed.job_id]
    assert env.fence() == 4
    assert env.queue.get(claimed.job_id).state == "queued"


# --- R1-F7, R1-F8: the claim's filters and preemption -----------------------------------------


def test_claim_takes_only_handled_kinds__STO_161(env: Env) -> None:
    unknown = env.queue.enqueue("embed_v2", {}, "free", priority=5)
    known = env.queue.enqueue("ingest", {}, "free")
    assert env.queue.claim_next(env.token(), kinds=[]) is None  # an empty list claims nothing
    got = env.queue.claim_next(env.token(), kinds=["ingest", "other"])
    assert got is not None and got.job_id == known.job_id
    env.finish_ok(got)
    assert env.queue.claim_next(env.token(), kinds=("ingest",)) is None
    left = env.queue.get(unknown.job_id)
    assert (left.state, left.attempts) == ("queued", 0)


def test_preemption_only_for_a_job_the_next_claim_could_take__STO_165(env: Env) -> None:
    kinds = ["backfill", "build", "ingest"]
    env.queue.enqueue("backfill", {}, "free", priority=-10)
    running = env.queue.claim_next(env.token(), kinds=kinds)
    assert running is not None
    env.queue.enqueue("build", {}, "cpu-heavy", priority=5)
    # No machine-wide slot for the next claim: the cpu-heavy job could not be taken.
    assert not env.queue.should_preempt(env.token(), running, skip_cpu_heavy=True, kinds=kinds)
    assert env.queue.should_preempt(env.token(), running, skip_cpu_heavy=False, kinds=kinds)
    # A job of a kind this process has no handler for is no reason either.
    assert not env.queue.should_preempt(env.token(), running, kinds=["backfill"])
    assert not env.queue.should_preempt(env.token(), running, kinds=[])
    env.queue.enqueue("ingest", {}, "free", priority=1)
    assert env.queue.should_preempt(
        env.token(), running, skip_cpu_heavy=True, kinds=["backfill", "ingest"]
    )


# --- R1-F6: a pending control takes effect when a job returns to `queued` ---------------------


def test_pending_control_applies_on_recovery__STO_166__STO_164(data_home: Path) -> None:
    e = _env_with(data_home, data__worker__max_running_jobs=5)
    try:
        kinds = ["cancel", "pause", "cancel_limit", "pause_limit", "plain"]
        for kind in kinds:
            e.queue.enqueue(kind, {}, "free")
        jobs: dict[str, str] = {}
        for _ in kinds:
            claimed = e.queue.claim_next(e.token(1))
            assert claimed is not None
            jobs[claimed.kind] = claimed.job_id
        e.exec("UPDATE jobs SET crash_resumes = 2 WHERE kind IN ('cancel_limit', 'pause_limit')")
        for kind in kinds[:4]:
            e.queue.set_control(jobs[kind], "cancel" if kind.startswith("cancel") else "pause")
        assert sorted(e.hold(2)) == sorted(jobs.values())
        got = {kind: e.queue.get(job_id) for kind, job_id in jobs.items()}

        def view(kind: str) -> tuple:
            j = got[kind]
            return (j.state, j.control, j.pause_reason, j.error_code, j.crash_resumes)

        assert view("cancel") == ("cancelled", "none", None, None, 1)
        assert view("pause") == ("paused", "none", "deferred", None, 1)
        assert view("cancel_limit") == ("cancelled", "none", None, None, 3)  # cancel wins
        assert view("pause_limit") == ("failed", "none", None, "STO_JOB_CRASH_LOOP", 3)
        assert view("plain") == ("queued", "none", None, None, 1)
        assert got["pause"].lease_generation is None and got["pause"].finished_at is None
        assert got["cancel"].finished_at is not None
        reported = {r[0] for r in e.sql("SELECT job_id FROM run_reports")}
        assert reported == {jobs["cancel"], jobs["cancel_limit"], jobs["pause_limit"]}
        nxt = e.queue.claim_next(e.token(2))
        assert nxt is not None and nxt.job_id == jobs["plain"]  # the only claimable one
        assert e.queue.claim_next(e.token(2)) is None
    finally:
        e.store.close()


def test_pending_control_applies_on_requeue__STO_165__STO_164(env: Env) -> None:
    env.queue.enqueue("k", {}, "free")
    first = env.queue.claim_next(env.token())
    assert first is not None
    env.queue.set_control(first.job_id, "pause")
    env.queue.requeue(env.token(), first.job_id)  # preemption or release
    paused = env.queue.get(first.job_id)
    assert (paused.state, paused.control, paused.pause_reason) == ("paused", "none", "deferred")
    assert paused.lease_holder is None and paused.finished_at is None
    assert env.queue.claim_next(env.token()) is None  # a paused job is not claimed
    assert env.queue.resume(first.job_id).pause_reason is None
    again = env.queue.claim_next(env.token())
    assert again is not None and again.job_id == first.job_id
    env.queue.set_control(again.job_id, "cancel")
    env.queue.requeue(env.token(), again.job_id)
    cancelled = env.queue.get(again.job_id)
    assert (cancelled.state, cancelled.control, cancelled.pause_reason) == (
        "cancelled",
        "none",
        None,
    )
    assert cancelled.finished_at is not None
    assert env.sql("SELECT count(*) FROM run_reports WHERE job_id = ?", (first.job_id,)) == [(1,)]
    assert env.queue.claim_next(env.token()) is None


def test_pause_reason_lifecycle__STO_164(env: Env) -> None:
    def view(job_id: str) -> tuple:
        j = env.queue.get(job_id)
        return (j.state, j.control, j.pause_reason)

    queued = env.queue.enqueue("k", {}, "free")
    assert env.queue.set_control(queued.job_id, "pause").pause_reason == "deferred"  # OPS-015
    assert view(queued.job_id) == ("paused", "none", "deferred")
    assert view(env.queue.resume(queued.job_id).job_id) == ("queued", "none", None)

    job = env.queue.claim_next(env.token())
    assert job is not None
    env.queue.set_control(job.job_id, "pause")  # the reason is written with the request
    assert view(job.job_id) == ("running", "pause", "deferred")
    env.queue.resume(job.job_id)  # the request is withdrawn
    assert view(job.job_id) == ("running", "none", None)
    env.queue.set_control(job.job_id, "pause")
    env.queue.set_control(job.job_id, "cancel")  # a cancel replaces the pause request
    assert view(job.job_id) == ("running", "cancel", None)
    env.queue.set_control(job.job_id, "pause")  # and is never downgraded
    assert view(job.job_id) == ("running", "cancel", None)
    env.queue.finish(env.token(), job.job_id, "cancelled", result=None, report={})
    assert view(job.job_id) == ("cancelled", "none", None)

    # The runner applies a pause with the reason the request recorded; a disk pause says disk.
    other = env.queue.enqueue("k", {}, "free")
    assert env.queue.claim_next(env.token()) is not None
    env.queue.set_control(other.job_id, "pause")
    env.queue.finish(env.token(), other.job_id, "paused", result=None, report={})
    assert view(other.job_id) == ("paused", "none", "deferred")
    env.queue.resume(other.job_id)
    assert env.queue.claim_next(env.token()) is not None
    env.queue.finish(
        env.token(), other.job_id, "paused", result=None, report={}, pause_reason="disk"
    )
    assert view(other.job_id) == ("paused", "none", "disk")
    # A final state drops a pending request with its reason.
    env.queue.resume(other.job_id)
    assert env.queue.claim_next(env.token()) is not None
    env.queue.set_control(other.job_id, "pause")
    env.finish_ok(env.queue.get(other.job_id))
    assert view(other.job_id) == ("succeeded", "none", None)
    # A runner's pause with a cancel pending: the cancel wins.
    third = env.queue.enqueue("k", {}, "free")
    assert env.queue.claim_next(env.token()) is not None
    env.queue.set_control(third.job_id, "cancel")
    env.queue.finish(
        env.token(), third.job_id, "paused", result=None, report={}, pause_reason="disk"
    )
    assert view(third.job_id) == ("cancelled", "none", None)


# --- R1-F11: the write bound ------------------------------------------------------------------


def test_slow_checkpoint_is_warned_unless_declared__STO_051(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(corpus_module, "WRITE_BOUND_S", 0.05)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.sqlite")
    env.queue.enqueue("ingest", {}, "free")
    job = env.queue.claim_next(env.token())
    assert job is not None
    env.queue.checkpoint(env.token(), job.job_id, "u1", {}, lambda txn: time.sleep(0.1))
    assert any("job.checkpoint" in r.getMessage() for r in caplog.records)
    caplog.clear()
    env.queue.checkpoint(
        env.token(), job.job_id, "u2", {}, lambda txn: time.sleep(0.1), exempt="document"
    )
    assert not any("job.checkpoint" in r.getMessage() for r in caplog.records)
