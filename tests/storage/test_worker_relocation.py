"""The worker loop follows a relocation and counts only claimable kinds (M1 P1 fix batch
FB-14: review R10-F1 and R10-N1; spec 02 STO-155, STO-165, STO-191, STO-197).

The environment and loop are those of `tests/support/worker_kit.py`, with the timings of
`tests/support/timing.py` (`heartbeat_s = 1`, `lapse_s = 3`, `election_poll_s = 1`). A negative
check counts passes of the loop (`WorkerSteps`, I1 plan choice 5). The relocation copies the
corpus database with `copy_consistent` while the worker keeps its own store of the old
directory open, as P5's move does (OPS-161).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import to_utc_text
from retrellysrag.storage import worker as worker_module
from retrellysrag.storage.copy import CopyOptions, copy_consistent
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import PRIORITY_BACKGROUND, LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.sqlite import storage_error
from retrellysrag.storage.worker import JobContext, JobOutcome
from tests.support.lease_kit import WorkerSteps
from tests.support.procs import wait_for as _wait_for
from tests.support.store_fixtures import settings_for
from tests.support.worker_kit import POLL_PASSES, Loop, worker_env
from tests.support.worker_kit import WorkerEnv as Env

WORKER_THREAD = "test-worker"


DUE_S = 2.0  # [CAL] the copied job becomes due this long after it is enqueued, after the move


def wait_for(predicate: Callable[[], bool], timeout: float, what: str) -> None:
    _wait_for(predicate, timeout=timeout, what=what)


@pytest.fixture
def make_env(data_home: Path) -> Iterator[Callable[..., Env]]:
    """The worker kit's environment: corpora with a write store and a queue each."""
    yield from worker_env(data_home)


class StoreSpy:
    """Every corpus store the worker thread opens, to see which ones it closed."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.opened: list[SqliteCorpusStore] = []
        real = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

        def spy(cls: type[SqliteCorpusStore], *args: object, **kwargs: object) -> SqliteCorpusStore:
            store = real(cls, *args, **kwargs)
            if threading.current_thread().name == WORKER_THREAD:
                self.opened.append(store)
            return store

        monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(spy))

    def open_at(self, path: Path) -> list[SqliteCorpusStore]:
        return [
            s
            for s in self.opened
            if _same(s.record.path, path) and s._conn is not None  # noqa: SLF001
        ]


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def where_kinds(ran: list[Path]) -> dict[str, Callable[[JobContext], JobOutcome]]:
    """`where`: records the directory of the store it runs on and commits one unit there."""

    def where(ctx: JobContext) -> JobOutcome:
        ran.append(ctx.store.record.path)
        ctx.checkpoint("u1", {"unit": 1}, lambda txn: None)
        return JobOutcome("succeeded", {}, {})

    return {"where": where}


def acquire(lease: WorkerLease, uid: str, timeout: float = 30.0) -> LeaseToken:
    """The mover's lease: asks the worker to yield until it gets it."""
    deadline = time.monotonic() + timeout
    while True:
        result = lease.try_acquire(uid, request_yield=True)
        if result.token is not None:
            return result.token
        assert time.monotonic() < deadline, "the mover never got the lease"
        time.sleep(0.2)


def relocate(env: Env, name: str, target: Path) -> tuple[CorpusRecord, int]:
    """P5's move (OPS-161) in short: take the lease, copy the database to `target`, point the
    registry at it (`set_corpus_path` raises `relocated` in the old database last) and give
    the lease back. Returns the new record and the mover's generation."""
    record = env.records[name]
    mover = WorkerLease(env.registry, env.cfg, holder_kind="server")  # type: ignore[arg-type]
    token = acquire(mover, record.corpus_uid)
    try:
        copy_consistent(env.stores[name], target / "corpus.db", CopyOptions())
        out = env.registry.set_corpus_path(record.corpus_uid, target, lease=token)  # type: ignore[attr-defined]
    finally:
        mover.release(token)
    return out, token.generation


def lease_generation(env: Env, uid: str) -> int:
    return int(env.lease_rows()[uid][1])


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_worker_runs_a_job_enqueued_at_the_new_path__STO_155__STO_191(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10-F1 (1): after a relocation the worker serves the corpus at its new path. A job
    enqueued at the new path runs there, and the worker's store of the old path is closed."""
    env = make_env()
    spy = StoreSpy(monkeypatch)
    ran: list[Path] = []
    a = env.records["alpha"].path
    first = env.queues["alpha"].enqueue("where", {}, "free")
    running = Loop(env.data_home, where_kinds(ran), idle_exit_s=None)
    env.loops.append(running)
    wait_for(lambda: env.state("alpha", first.job_id) == "succeeded", 30, "the first job at A")
    assert ran == [a]
    assert spy.open_at(a)  # the worker keeps a store of A open (and the lease, idle)

    b = env.data_home / "corpora" / "alpha.moved"
    record_b, _ = relocate(env, "alpha", b)
    store_b = SqliteCorpusStore.open(record_b, "write", env.cfg)  # type: ignore[arg-type]
    try:
        queue_b = SqliteJobQueue(store_b, env.cfg)  # type: ignore[arg-type]
        job = queue_b.enqueue("where", {}, "free")
        wait_for(lambda: queue_b.get(job.job_id).state == "succeeded", 30, "the job enqueued at B")
        assert [_same(p, b) for p in ran] == [False, True]
        assert spy.open_at(a) == []  # every store of the old path is closed
        assert spy.open_at(b)  # and the worker serves B
    finally:
        running.finish()
        store_b.close()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_worker_follows_relocation_without_lease_churn__STO_155__STO_197(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R10-F1 (2): a job queued at A that becomes due after the relocation is run at B (it was
    copied there). The worker takes the lease once, at B, and keeps it: no claim is refused by
    A's fence and the generation stops rising. A is never written again."""
    caplog.set_level(logging.WARNING)
    env = make_env()
    spy = StoreSpy(monkeypatch)
    ran: list[Path] = []
    a = env.records["alpha"].path
    steps = WorkerSteps(monkeypatch)
    running = Loop(env.data_home, where_kinds(ran), idle_exit_s=None)
    env.loops.append(running)
    wait_for(lambda: spy.open_at(a) != [], 30, "the worker to open A")
    due = to_utc_text(datetime.now(UTC) + timedelta(seconds=DUE_S))
    job = env.queues["alpha"].enqueue("where", {}, "free", not_before=due)

    b = env.data_home / "corpora" / "alpha.moved"
    record_b, mover_generation = relocate(env, "alpha", b)
    store_b = SqliteCorpusStore.open(record_b, "write", env.cfg)  # type: ignore[arg-type]
    try:
        queue_b = SqliteJobQueue(store_b, env.cfg)  # type: ignore[arg-type]
        wait_for(
            lambda: queue_b.get(job.job_id).state == "succeeded", 40, "the copied job to run at B"
        )
        assert len(ran) == 1 and _same(ran[0], b)
        generation = lease_generation(env, record_b.corpus_uid)
        assert generation == mover_generation + 1  # one acquisition, at B
        steps.wait(2 * POLL_PASSES + 1)  # more than two election polls: a churn raises it
        assert lease_generation(env, record_b.corpus_uid) == generation
        assert env.queues["alpha"].get(job.job_id).state == "queued"  # A was not written
        refused = [r for r in caplog.records if "fenced write refused" in r.getMessage()]
        assert refused == []
        assert spy.open_at(a) == []
    finally:
        running.finish()
        store_b.close()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_preemption_counts_only_kinds_the_claim_takes__STO_165__STO_111(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10-N1: while file writes are not allowed the claim leaves `rebuild_vector_file` out, so
    a queued vector job of higher priority does not preempt a running job; once file writes
    are allowed (worker.lock taken mid-job) the next checkpoint counts it."""
    env = make_env()
    allowed = [False]
    monkeypatch.setattr(worker_module, "file_writes_allowed", lambda token: allowed[0])
    reasons: list[str | None] = []

    def low(ctx: JobContext) -> JobOutcome:
        reasons.append(ctx.stop_reason())
        allowed[0] = True  # the heartbeat took worker.lock and the checks ran
        reasons.append(ctx.stop_reason())
        return JobOutcome("succeeded", {}, {})

    def vector(ctx: JobContext) -> JobOutcome:
        return JobOutcome("succeeded", {}, {})

    queue = env.queues["alpha"]
    queue.enqueue("rebuild_vector_file", {}, "free", priority=PRIORITY_BACKGROUND)
    job = queue.enqueue("low", {}, "free", priority=PRIORITY_BACKGROUND - 10)
    running = Loop(env.data_home, {"low": low, "rebuild_vector_file": vector}, idle_exit_s=None)
    env.loops.append(running)
    try:
        wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 30, "the low job")
    finally:
        running.finish()
    assert reasons == [None, "preempt"]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_open_failure_at_the_new_path_is_retried__STO_155__STO_341(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Error class of the relocation (R10-F1): an open at the new path that fails is a retry.
    The old store is closed anyway, the corpus leaves the loop's table, and the next refresh
    opens it at the new path, where the job runs."""
    env = make_env()
    spy = StoreSpy(monkeypatch)
    ran: list[Path] = []
    a = env.records["alpha"].path
    b = env.data_home / "corpora" / "alpha.moved"
    failures = [0]
    spied_open = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

    def failing_at_b(
        cls: type[SqliteCorpusStore], record: CorpusRecord, *args: object, **kw: object
    ) -> SqliteCorpusStore:
        if (
            threading.current_thread().name == WORKER_THREAD
            and _same(record.path, b)
            and failures[0] < 2
        ):
            failures[0] += 1
            raise storage_error("STO_DB_BUSY", reason="open_failed")
        return spied_open(cls, record, *args, **kw)

    monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(failing_at_b))
    running = Loop(env.data_home, where_kinds(ran), idle_exit_s=None)
    env.loops.append(running)
    wait_for(lambda: spy.open_at(a) != [], 30, "the worker to open A")
    record_b, _ = relocate(env, "alpha", b)
    store_b = SqliteCorpusStore.open(record_b, "write", env.cfg)  # type: ignore[arg-type]
    try:
        queue_b = SqliteJobQueue(store_b, env.cfg)  # type: ignore[arg-type]
        job = queue_b.enqueue("where", {}, "free")
        wait_for(lambda: queue_b.get(job.job_id).state == "succeeded", 40, "the job at B")
        assert failures[0] == 2
        assert len(ran) == 1 and _same(ran[0], b)
        assert spy.open_at(a) == []
    finally:
        running.finish()
        store_b.close()


@pytest.mark.process
@pytest.mark.timeout(60)
def test_halted_corpus_stays_halted_at_relocation__STO_155__STO_288(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Error class of the relocation (R10-F1): a corpus halted for `STO_DB_CORRUPT` stays left
    alone until the process restarts (STO-288); its old store is closed, nothing is opened at
    the new path, and no lease is taken."""
    env = make_env()
    runner = worker_module._Runner(  # noqa: SLF001 - one refresh of the loop, no thread
        settings_for(env.data_home), where_kinds([]), None, None, False, threading.Event()
    )
    try:
        runner._refresh(0.0)  # noqa: SLF001
        state = runner.corpora[env.records["alpha"].corpus_uid]
        old = state.store
        state.halted = True
        b = env.data_home / "corpora" / "alpha.moved"
        record_b, _ = relocate(env, "alpha", b)
        opened: list[Path] = []
        real = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

        def spy(
            cls: type[SqliteCorpusStore], record: CorpusRecord, *a: object, **k: object
        ) -> SqliteCorpusStore:
            opened.append(record.path)
            return real(cls, record, *a, **k)

        monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(spy))
        runner._refresh(1e12)  # noqa: SLF001
        assert old._conn is None  # noqa: SLF001
        assert state.halted and _same(state.record.path, record_b.path)
        assert opened == []
        assert runner._step(state) == "none"  # noqa: SLF001
        assert env.lease_rows()[record_b.corpus_uid][0] is None  # no holder
    finally:
        runner.close()


@pytest.mark.process
@pytest.mark.timeout(60)
def test_acquire_follows_a_relocation_the_refresh_missed__STO_155(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """U3b-F1, R10-F1: a relocation that lands between the loop's refresh and its next acquire.
    `_acquire` re-reads the registry row and follows the move instead of taking the lease for
    the old database: no `try_acquire` while the corpus is still served at A, no claim refused
    by a fence, and the next step takes the lease once and runs the due job at B. The loop is
    driven by hand (`_refresh` once, then `_step`), so no refresh can follow the move first."""
    caplog.set_level(logging.WARNING)
    env = make_env()
    ran: list[Path] = []
    runner = worker_module._Runner(  # noqa: SLF001 - the loop's steps, no thread
        settings_for(env.data_home), where_kinds(ran), None, None, False, threading.Event()
    )
    tried_at: list[Path] = []
    real_try = runner.lease.try_acquire

    def spy_try(corpus_uid: str, **kwargs: object) -> object:
        tried_at.append(runner.corpora[corpus_uid].record.path)
        return real_try(corpus_uid, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(runner.lease, "try_acquire", spy_try)
    try:
        runner._refresh(0.0)  # noqa: SLF001 - the corpus is served at A
        uid = env.records["alpha"].corpus_uid
        state = runner.corpora[uid]
        a = state.record.path
        job = env.queues["alpha"].enqueue("where", {}, "free")  # due at once, copied to B
        b = env.data_home / "corpora" / "alpha.moved"
        record_b, mover_generation = relocate(env, "alpha", b)

        assert runner._step(state) == "none"  # noqa: SLF001 - follows the move, takes nothing
        assert tried_at == []  # no lease taken for the database the registry no longer names
        assert state.token is None and _same(state.record.path, b)
        assert runner._step(state) == "ran"  # noqa: SLF001 - the lease at B, the job at B
        assert [_same(p, b) for p in tried_at] == [True]
        assert len(ran) == 1 and _same(ran[0], b)
        assert lease_generation(env, uid) == mover_generation + 1  # one acquisition
        refused = [r for r in caplog.records if "fenced write refused" in r.getMessage()]
        assert refused == []
        store_b = SqliteCorpusStore.open(record_b, "write", env.cfg)  # type: ignore[arg-type]
        try:
            assert SqliteJobQueue(store_b, env.cfg).get(job.job_id).state == "succeeded"  # type: ignore[arg-type]
        finally:
            store_b.close()
        assert env.queues["alpha"].get(job.job_id).state == "queued"  # A was not written
        assert not _same(a, b)
    finally:
        runner.close()
