"""The worker loop (M0 plan Task 19; spec 02 STO-166, STO-191, STO-231; master MST-020, MST-033).

Process tests use `data.worker.heartbeat_s = 1`, `lapse_s = 3` and `election_poll_s = 2`.
Tests that start worker processes or wait for the lease are marked `slow`.
"""

from __future__ import annotations

import ast
import json
import logging
import sqlite3
import subprocess
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage import worker as worker_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.jobs import SqliteJobQueue
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.sqlite import storage_error
from retrellysrag.storage.worker import (
    JobContext,
    JobHandler,
    JobOutcome,
    WorkerExit,
    run_worker,
)
from tests.support.job_kinds import exec_file, make_kinds, unit_key
from tests.support.procs import finish, read_line, resume_tree, run_py, stop, suspend_tree
from tests.support.store_fixtures import make_registry, settings_for

SRC = Path(__file__).resolve().parents[2] / "src"
FAST = {
    "data__worker__heartbeat_s": 1,
    "data__worker__lapse_s": 3,
    "data__worker__election_poll_s": 2,
}


def wait_for(predicate: Callable[[], bool], timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.1)


class Loop:
    """`run_worker` on a thread of the test process. `finish` stops it and returns its result."""

    def __init__(self, data_home: Path, kinds: Mapping[str, JobHandler], **kwargs: object) -> None:
        self.stop = threading.Event()
        self.result: WorkerExit | None = None
        self.error: BaseException | None = None
        settings = settings_for(data_home)

        def target() -> None:
            try:
                self.result = run_worker(
                    settings,
                    kinds=kinds,
                    stop=self.stop,
                    **kwargs,  # type: ignore[arg-type]
                )
            except BaseException as exc:  # noqa: BLE001
                self.error = exc

        self.thread = threading.Thread(target=target, name="test-worker")
        self.thread.start()

    def finish(self, timeout: float = 30) -> WorkerExit:
        self.stop.set()
        self.thread.join(timeout)
        assert not self.thread.is_alive(), "the worker loop did not end"
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


@dataclass
class Env:
    data_home: Path
    registry: object
    cfg: object
    records: dict[str, CorpusRecord]
    stores: dict[str, SqliteCorpusStore]
    queues: dict[str, SqliteJobQueue]
    procs: list[subprocess.Popen[str]] = field(default_factory=list)
    loops: list[Loop] = field(default_factory=list)

    def rows(self, name: str, sql: str, params: tuple = ()) -> list[tuple]:
        with self.stores[name].read() as txn:
            return txn.query(sql, params)

    def state(self, name: str, job_id: str) -> str:
        return self.queues[name].get(job_id).state

    def lease_rows(self) -> dict[str, tuple]:
        conn = sqlite3.connect(
            f"file:{(self.data_home / 'registry.db').as_posix()}?mode=ro", uri=True, timeout=30
        )
        try:
            found = conn.execute(
                "SELECT corpus_uid, holder_id, generation, holds_os_lock FROM worker_leases"
            ).fetchall()
        finally:
            conn.close()
        return {r[0]: r[1:] for r in found}

    def worker(self, *args: str) -> subprocess.Popen[str]:
        proc = run_py("worker_entry", "--data-home", str(self.data_home), *args)
        self.procs.append(proc)
        assert read_line(proc) == "started"
        return proc

    def close(self) -> None:
        for loop in self.loops:
            loop.stop.set()
        for loop in self.loops:
            loop.thread.join(30)
        stop(*self.procs)
        for store in self.stores.values():
            store.close()


@pytest.fixture
def make_env(data_home: Path) -> Iterator[Callable[..., Env]]:
    made: list[Env] = []

    def build(names: tuple[str, ...] = ("alpha",), **overrides: object) -> Env:
        registry, cfg = make_registry(data_home, **{**FAST, **overrides})
        records = {n: registry.create_corpus(n) for n in names}
        stores = {n: SqliteCorpusStore.open(r, "write", cfg) for n, r in records.items()}
        queues = {n: SqliteJobQueue(s, cfg) for n, s in stores.items()}
        env = Env(data_home, registry, cfg, records, stores, queues)
        made.append(env)
        return env

    try:
        yield build
    finally:
        for env in made:
            env.close()


def loop(env: Env, **kwargs: object) -> Loop:
    started = Loop(env.data_home, make_kinds(env.data_home), **kwargs)
    env.loops.append(started)
    return started


# --- RDM-103: crash recovery -----------------------------------------------------------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_crash_recovery_kill_mid_job__RDM_103__STO_166__MST_092(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    job = queue.enqueue("count_units", {"units": 10, "sleep_s": 0.3}, "free")
    first = env.worker("--corpus", "alpha", "--idle-exit", "never")
    wait_for(lambda: len(queue.done_units(job.job_id)) >= 3, 60, "three checkpoints")
    stop(first)  # kill the whole process tree: no release, no cleanup
    assert queue.get(job.job_id).state == "running"  # nobody has recovered it yet
    second = env.worker("--corpus", "alpha", "--idle-exit", "3")
    out, _ = finish(second, timeout=90)
    assert json.loads(out.strip().splitlines()[-1]) == {"reason": "idle", "jobs_run": 1}
    final = queue.get(job.job_id)
    assert final.state == "succeeded"
    assert final.crash_resumes == 1
    assert final.attempts == 2
    # Every unit committed exactly once (a second commit of a unit key is a primary-key error).
    committed = env.rows("alpha", "SELECT canonical_uri FROM sources")
    assert sorted(r[0] for r in committed) == [f"{job.job_id}:{unit_key(i)}" for i in range(10)]
    # The units that ran: all of them, and at most one twice (the one in flight when it died).
    ran = Counter(exec_file(env.data_home, job.job_id).read_text(encoding="utf-8").split())
    assert set(ran) == {unit_key(i) for i in range(10)}
    assert sum(1 for n in ran.values() if n == 2) <= 1
    assert all(n <= 2 for n in ran.values())
    report = env.rows(
        "alpha", "SELECT report_json FROM run_reports WHERE job_id = ?", (job.job_id,)
    )
    assert json.loads(report[0][0])["counts"] == {"units": 10}


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_job_survives_every_process_exit__MST_033(make_env: Callable[..., Env]) -> None:
    env = make_env()
    proc = run_py(
        "mp_child", "enqueue", str(env.data_home), "alpha", "count_units",
        json.dumps({"units": 3, "sleep_s": 0.1}), "free",
    )  # fmt: skip
    env.procs.append(proc)
    out, _ = finish(proc)
    job_id = json.loads(out.strip().splitlines()[-1])["job_id"]
    assert proc.poll() == 0  # every process that touched the job is gone
    assert env.state("alpha", job_id) == "queued"
    assert env.lease_rows() == {}
    # A worker started later runs it.
    worker = env.worker("--corpus", "alpha", "--idle-exit", "2")
    out, _ = finish(worker, timeout=90)
    assert json.loads(out.strip().splitlines()[-1])["jobs_run"] == 1
    assert env.state("alpha", job_id) == "succeeded"


# --- STO-191: the loop -----------------------------------------------------------------------


@pytest.mark.process
def test_idle_loop_exits_and_returns__STO_191__MST_020(data_home: Path) -> None:
    make_registry(data_home, **FAST)
    started = time.monotonic()
    result = run_worker(settings_for(data_home), kinds=make_kinds(data_home), idle_exit_s=1)
    assert result == WorkerExit("idle", 0)
    assert 1 <= time.monotonic() - started < 15
    assert threading.active_count() >= 1 and not [
        t for t in threading.enumerate() if t.name.startswith("lease-heartbeat")
    ]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_worker_loop_competes_yields_and_idles__STO_191(make_env: Callable[..., Env]) -> None:
    env = make_env(("alpha", "beta"))
    # Jobs on two corpora: one loop takes both leases and gives both back at the end.
    jobs = {
        n: env.queues[n].enqueue("count_units", {"units": 2, "sleep_s": 0.1}, "free").job_id
        for n in env.queues
    }
    both = loop(env, idle_exit_s=None)
    wait_for(lambda: all(env.state(n, jobs[n]) == "succeeded" for n in jobs), 60, "both jobs")
    held = env.lease_rows()
    assert {uid for uid, row in held.items() if row[0] is not None} == {
        r.corpus_uid for r in env.records.values()
    }
    assert len({row[0] for row in held.values()}) == 1  # one holder id for the process
    assert both.finish() == WorkerExit("stopped", 2)
    assert all(row[0] is None for row in env.lease_rows().values())  # released, rows kept
    # `corpora=["alpha"]` competes for alpha only.
    again = {
        n: env.queues[n].enqueue("count_units", {"units": 1, "sleep_s": 0.1}, "free").job_id
        for n in env.queues
    }
    only = loop(env, corpora=["alpha"], idle_exit_s=None)
    wait_for(lambda: env.state("alpha", again["alpha"]) == "succeeded", 60, "alpha job")
    time.sleep(3.5)  # several election polls
    assert env.state("beta", again["beta"]) == "queued"
    only.finish()
    # Idle exit: with nothing to do the loop returns `idle` by itself.
    quiet = loop(env, idle_exit_s=1)
    quiet.thread.join(30)
    assert quiet.result == WorkerExit("idle", 1)
    assert env.state("beta", again["beta"]) == "succeeded"


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(180)
def test_yield_makes_holder_release_and_stay_away__STO_191(make_env: Callable[..., Env]) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    uid = env.records["alpha"].corpus_uid
    job = queue.enqueue("count_units", {"units": 40, "sleep_s": 0.3}, "free")
    holder = loop(env, corpora=["alpha"], idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(job.job_id)) >= 2, 60, "the holder at work")
    first_holder, first_generation = env.lease_rows()[uid][:2]
    # A second worker started with `--yield` asks for the lease.
    challenger = env.worker("--corpus", "alpha", "--idle-exit", "never", "--yield")
    # The holder's stay-away clock starts when it yields, so it is bounded below by the last
    # moment the first holder was still seen holding (not by when the challenger is stopped:
    # on a slow runner, seeing and stopping the challenger can take most of the 4 s).
    last_seen_first = time.monotonic()
    deadline = last_seen_first + 60
    while env.lease_rows()[uid][0] in (None, first_holder):
        if env.lease_rows()[uid][0] == first_holder:
            last_seen_first = time.monotonic()
        assert time.monotonic() < deadline, "timed out waiting for: the challenger holds"
        time.sleep(0.05)
    taken_generation = env.lease_rows()[uid][1]
    assert taken_generation > first_generation
    stop(challenger)  # the OS lock is free now; the first holder could take it back at once
    while env.lease_rows()[uid][1] == taken_generation:
        assert time.monotonic() < deadline + 30, "timed out waiting for: the holder returns"
        time.sleep(0.05)
    returned = time.monotonic()
    # It stays away for 2 * election_poll_s (4 s) after yielding; 0.5 s covers the polling.
    assert returned - last_seen_first >= 4.0 - 0.5
    wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 90, "the job")
    committed = env.rows("alpha", "SELECT canonical_uri FROM sources")
    assert len(committed) == 40 == len({r[0] for r in committed})
    holder.finish()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_run_report_same_in_process_and_worker_process__STO_191(
    make_env: Callable[..., Env],
) -> None:
    env = make_env(("alpha", "beta"))
    params = {"units": 3, "sleep_s": 0.05}
    in_process = env.queues["alpha"].enqueue("count_units", params, "free").job_id
    in_thread = loop(env, corpora=["alpha"], idle_exit_s=1)
    in_thread.thread.join(60)
    other = env.queues["beta"].enqueue("count_units", params, "free").job_id
    finish(env.worker("--corpus", "beta", "--idle-exit", "1"), timeout=60)

    def report(name: str, job_id: str) -> dict:
        found = env.rows(name, "SELECT report_json FROM run_reports WHERE job_id = ?", (job_id,))
        value = json.loads(found[0][0])
        for volatile in ("timings", "peak_memory_bytes"):
            value.pop(volatile)
        return value

    assert env.state("alpha", in_process) == env.state("beta", other) == "succeeded"
    assert report("alpha", in_process) == report("beta", other)
    assert set(json.loads(env.rows("alpha", "SELECT report_json FROM run_reports")[0][0])) >= {
        "counts", "timings", "tokens", "cost_usd", "dead_letters",
    }  # fmt: skip


# --- control, preemption and a lost lease at a checkpoint ------------------------------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_pause_resume_and_cancel_stop_at_a_checkpoint__STO_164__MST_092(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    job = queue.enqueue("count_units", {"units": 30, "sleep_s": 0.2}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(job.job_id)) >= 2, 60, "the job at work")
    queue.set_control(job.job_id, "pause")
    wait_for(lambda: env.state("alpha", job.job_id) == "paused", 30, "pause")
    kept = queue.done_units(job.job_id)
    assert kept  # the committed units stay
    queue.resume(job.job_id)
    wait_for(lambda: len(queue.done_units(job.job_id)) > len(kept), 30, "work after resume")
    queue.set_control(job.job_id, "cancel")
    wait_for(lambda: env.state("alpha", job.job_id) == "cancelled", 30, "cancel")
    running.finish()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_higher_priority_job_preempts_at_a_checkpoint__STO_165(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    low = queue.enqueue("count_units", {"units": 30, "sleep_s": 0.2}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(low.job_id)) >= 2, 60, "the low job at work")
    high = queue.enqueue("count_units", {"units": 1, "sleep_s": 0.0}, "free", priority=5)
    wait_for(lambda: env.state("alpha", high.job_id) == "succeeded", 30, "the high job")
    assert queue.get(low.job_id).crash_resumes == 0  # preemption is not a crash
    wait_for(lambda: env.state("alpha", low.job_id) == "succeeded", 60, "the low job resumes")
    running.finish()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_stalled_holder_stops_when_resumed__STO_195__MST_092(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    job = queue.enqueue("count_units", {"units": 14, "sleep_s": 0.3}, "free")
    stalled = env.worker("--corpus", "alpha", "--idle-exit", "never")
    wait_for(lambda: len(queue.done_units(job.job_id)) >= 2, 60, "the holder at work")
    suspend_tree(stalled.pid)
    try:
        successor = loop(env, corpora=["alpha"], idle_exit_s=None)
        wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 90, "the successor")
    finally:
        resume_tree(stalled.pid)
    time.sleep(3)  # the old holder finds the loss at its next checkpoint and writes nothing
    assert stalled.poll() is None
    committed = env.rows("alpha", "SELECT canonical_uri FROM sources")
    assert sorted(r[0] for r in committed) == [f"{job.job_id}:{unit_key(i)}" for i in range(14)]
    assert queue.get(job.job_id).crash_resumes == 1
    successor.finish()


# --- R1-F4, R1-F5, R1-F7, R1-F8, R3-F3: what the runner writes when a job leaves `running` ----


def disk_full_kinds(data_home: Path, seen: dict[str, bool]) -> Mapping[str, JobHandler]:
    """`make_kinds` plus `fills_disk`: two units; the write of the second hits a full disk the
    first time it runs (STO-288)."""

    def fills_disk(ctx: JobContext) -> JobOutcome:
        for number in range(2):
            key = unit_key(number)
            if ctx.done(key):
                continue

            def apply(txn: WriteTxn, key: str = key) -> None:
                if key == unit_key(1) and not seen.get("full"):
                    seen["full"] = True
                    raise make_error("STO_DISK_FULL")
                name = f"{ctx.job.job_id}:{key}"
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES (?, ?, 'file', 'active', ?)",
                    (source_id(ctx.job.corpus_uid, name), name, utc_now()),
                )

            ctx.checkpoint(key, {"unit": number}, apply, epoch_reason="document")
        return JobOutcome("succeeded", {}, {})

    return {**make_kinds(data_home), "fills_disk": fills_disk}


def unit_rows(env: Env, job_id: str) -> list[str]:
    rows = env.rows(
        "alpha", "SELECT canonical_uri FROM sources WHERE canonical_uri LIKE ?", (f"{job_id}:%",)
    )
    return sorted(r[0].split(":", 1)[1] for r in rows)


@pytest.mark.process
@pytest.mark.timeout(100)
def test_disk_full_pauses_the_job_until_resume__STO_288(make_env: Callable[..., Env]) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    seen: dict[str, bool] = {}
    job = queue.enqueue("fills_disk", {}, "free")
    running = Loop(env.data_home, disk_full_kinds(env.data_home, seen), idle_exit_s=None)
    env.loops.append(running)
    wait_for(lambda: env.state("alpha", job.job_id) == "paused", 30, "the disk pause")
    paused = queue.get(job.job_id)
    assert (paused.pause_reason, paused.control) == ("disk", "none")
    assert queue.done_units(job.job_id) == {unit_key(0)}  # the committed unit stays
    time.sleep(1.5)  # several ticks: it does not retry until `resume`
    still = queue.get(job.job_id)
    assert (still.state, still.attempts) == ("paused", 1)
    queue.resume(job.job_id)
    wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 30, "the resumed job")
    assert unit_rows(env, job.job_id) == [unit_key(0), unit_key(1)]  # each unit once
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_finish_error_is_retried_and_does_not_block_the_corpus__STO_168__STO_161(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    real = SqliteJobQueue.finish
    calls: list[str] = []

    def busy_once(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append(str(args[1]))
        if len(calls) == 1:
            raise make_error("STO_DB_BUSY")
        real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(SqliteJobQueue, "finish", busy_once)
    first = queue.enqueue("count_units", {"units": 1}, "free")
    second = queue.enqueue("count_units", {"units": 1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(
        lambda: {env.state("alpha", j.job_id) for j in (first, second)} == {"succeeded"},
        30,
        "both jobs",
    )
    assert calls[:2] == [first.job_id, first.job_id]  # the failed finish was retried
    done = queue.get(first.job_id)
    assert (done.attempts, done.crash_resumes) == (1, 0)
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_renewal_on_a_busy_registry_loses_the_lease_not_the_job__STO_198__STO_195(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1-F2: the STO-198 renewal of the worker thread meets `STO_DB_BUSY`. That is a lost
    lease: the job is left `running` for the next holder, which recovers it, and never `failed`."""
    env = make_env()
    queue = env.queues["alpha"]
    armed = {"on": False}
    seen: list[str] = []
    real_beat = WorkerLease._beat

    def beat(self: WorkerLease, held: object) -> bool:
        if armed["on"]:  # the heartbeat thread fails too, so the renewal is needed
            if threading.current_thread().name == "test-worker":
                armed["on"] = False
            raise make_error("STO_DB_BUSY")
        return real_beat(self, held)  # type: ignore[arg-type]

    monkeypatch.setattr(WorkerLease, "_beat", beat)

    def two_units(ctx: JobContext) -> JobOutcome:
        for number in range(2):
            key = unit_key(number)
            if ctx.done(key):
                continue
            if number == 1 and ctx.job.attempts == 1:
                later = datetime.now(UTC) + timedelta(seconds=30)  # past the 2 s margin
                monkeypatch.setattr(lease_module, "_wall_now", lambda at=later: at)
                armed["on"] = True

            def apply(txn: WriteTxn, key: str = key) -> None:
                name = f"{ctx.job.job_id}:{key}"
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES (?, ?, 'file', 'active', ?)",
                    (source_id(ctx.job.corpus_uid, name), name, utc_now()),
                )

            try:
                ctx.checkpoint(key, {"unit": number}, apply, epoch_reason="document")
            except LeaseLost:
                seen.append(f"lost:{ctx.job.attempts}")
                raise
            except RagError as exc:
                seen.append(exc.code)
                raise
        return JobOutcome("succeeded", {}, {})

    job = queue.enqueue("two_units", {}, "free")
    running = Loop(env.data_home, {"two_units": two_units}, idle_exit_s=None)
    env.loops.append(running)
    wait_for(lambda: env.state("alpha", job.job_id) in ("succeeded", "failed"), 60, "the job")
    running.finish()
    assert seen == ["lost:1"]  # the renewal raised `LeaseLost`, not the registry error
    done = queue.get(job.job_id)
    assert (done.state, done.error_code) == ("succeeded", None)
    assert done.crash_resumes == 1  # the next holder recovered it after the committed unit
    assert unit_rows(env, job.job_id) == [unit_key(0), unit_key(1)]  # each unit once


def _holder(env: Env, name: str = "alpha") -> str | None:
    return env.lease_rows()[env.records[name].corpus_uid][0]


@pytest.mark.process
@pytest.mark.timeout(100)
def test_corrupt_database_at_a_job_change_stops_the_corpus__STO_288(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """S1-F3: `STO_DB_CORRUPT` is not retried. The worker gives the lease up without writing
    to the corpus again, logs once, and does not come back to the corpus."""
    env = make_env()
    queue = env.queues["alpha"]
    calls: list[str] = []
    requeues: list[str] = []
    real_requeue = SqliteJobQueue.requeue

    def corrupt(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append(str(args[1]))
        raise storage_error("STO_DB_CORRUPT")

    def spy_requeue(self: SqliteJobQueue, lease: object, job_id: str) -> None:
        requeues.append(job_id)
        real_requeue(self, lease, job_id)  # type: ignore[arg-type]

    monkeypatch.setattr(SqliteJobQueue, "finish", corrupt)
    monkeypatch.setattr(SqliteJobQueue, "requeue", spy_requeue)
    caplog.set_level(logging.WARNING)
    job = queue.enqueue("count_units", {"units": 1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: bool(calls), 30, "the failed finish")
    wait_for(lambda: _holder(env) is None, 30, "the lease given up")

    def corrupt_lines() -> list[str]:
        return [
            r.getMessage()
            for r in caplog.records
            if "STO_DB_CORRUPT" in r.getMessage() and r.levelno >= logging.ERROR
        ]

    first = corrupt_lines()
    time.sleep(2.5)  # five ticks, more than one election poll
    assert calls == [job.job_id]  # tried once, never again
    assert requeues == []  # nothing more is written to a corrupt corpus
    assert corrupt_lines() == first  # logged once, not per tick
    assert len([m for m in first if "doctor" in m]) == 1
    assert _holder(env) is None  # it does not take the corpus back
    assert env.state("alpha", job.job_id) == "running"  # left for `doctor` and the next holder
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_disk_full_at_a_job_change_pauses_the_job_for_disk__STO_288(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1-F3: a `finish` that meets a full disk becomes a pause with `pause_reason = 'disk'`,
    which is not retried until `resume`."""
    env = make_env()
    queue = env.queues["alpha"]
    real = SqliteJobQueue.finish
    calls: list[tuple[str, str | None]] = []

    def full_once(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append((str(args[2]), kwargs.get("pause_reason")))  # type: ignore[arg-type]
        if len(calls) == 1:
            raise storage_error("STO_DISK_FULL")
        real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(SqliteJobQueue, "finish", full_once)
    job = queue.enqueue("count_units", {"units": 2}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: env.state("alpha", job.job_id) == "paused", 30, "the disk pause")
    assert calls == [("succeeded", None), ("paused", "disk")]
    paused = queue.get(job.job_id)
    assert (paused.pause_reason, paused.control) == ("disk", "none")
    time.sleep(1.5)  # several ticks: nothing is retried until `resume`
    assert len(calls) == 2 and queue.get(job.job_id).attempts == 1
    queue.resume(job.job_id)
    wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 30, "the resumed job")
    assert unit_rows(env, job.job_id) == [unit_key(0), unit_key(1)]  # each unit once
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """S1-F3: when even the disk pause cannot be written, it is tried again with a growing
    delay (from `election_poll_s`, 2 s here), not at every tick (0.5 s), the worker logs it
    once, and a yield request is honoured meanwhile."""
    env = make_env()
    queue = env.queues["alpha"]
    calls: list[float] = []

    def full(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append(time.monotonic())
        raise storage_error("STO_DISK_FULL")

    monkeypatch.setattr(SqliteJobQueue, "finish", full)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.worker")
    job = queue.enqueue("count_units", {"units": 1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: bool(calls), 30, "the failed finish")
    time.sleep(3.2)  # six ticks
    # The finish, the disk pause at once, one retry after 2 s; the next is due after 4 s more.
    assert len(calls) == 3, calls
    worker_lines = [r.getMessage() for r in caplog.records if job.job_id in r.getMessage()]
    assert len(worker_lines) == 1, worker_lines  # logged once
    holder = _holder(env)
    assert holder is not None
    conn = sqlite3.connect(env.data_home / "registry.db", timeout=30)
    try:
        conn.execute("UPDATE worker_leases SET yield_requested = 1")  # another process asks
        conn.commit()
    finally:
        conn.close()
    wait_for(lambda: _holder(env) is None, 10, "the yield")
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_readonly_inside_a_handler_fails_the_job_with_its_code__STO_288__STO_168(
    make_env: Callable[..., Env],
) -> None:
    """A handler that meets `STO_DB_READONLY` is not retried: its job fails with that code and
    the next job runs."""
    env = make_env()
    queue = env.queues["alpha"]
    attempts: list[int] = []

    def readonly(ctx: JobContext) -> JobOutcome:
        attempts.append(1)
        raise storage_error("STO_DB_READONLY")

    bad = queue.enqueue("readonly", {}, "free", priority=10)
    nxt = queue.enqueue("count_units", {"units": 1}, "free")
    running = Loop(
        env.data_home, {**make_kinds(env.data_home), "readonly": readonly}, idle_exit_s=None
    )
    wait_for(lambda: env.state("alpha", nxt.job_id) == "succeeded", 30, "the next job")
    failed = queue.get(bad.job_id)
    assert (failed.state, failed.error_code) == ("failed", "STO_DB_READONLY")
    assert attempts == [1]  # no retry
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_readonly_at_a_job_change_stays_pending_and_is_retried__STO_288(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job change that meets `STO_DB_READONLY` is not given up and not turned into a pause:
    the job stays `running`, the change is tried again at each tick, and it is written at the
    first tick after the file is writable."""
    env = make_env()
    queue = env.queues["alpha"]
    real = SqliteJobQueue.finish
    calls: list[str] = []
    writable = threading.Event()

    def readonly_until_writable(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append(str(args[2]))
        if not writable.is_set():
            raise storage_error("STO_DB_READONLY")
        real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(SqliteJobQueue, "finish", readonly_until_writable)
    job = queue.enqueue("count_units", {"units": 1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(calls) >= 3, 30, "three tries of the finish")
    assert env.state("alpha", job.job_id) == "running"  # not failed, not paused
    writable.set()
    wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 30, "the retried finish")
    assert set(calls) == {"succeeded"}  # the same change each time, never a pause
    assert queue.get(job.job_id).pause_reason is None
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_corrupt_database_inside_a_handler_stops_the_corpus__STO_288(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """S1R2-F1, F3: corruption met by the handler (a checkpoint or a read) halts the corpus as
    at a job change: no `finish(failed)`, no WAL checkpoint, one doctor line, and the next job
    is not claimed."""
    import retrellysrag.storage.worker as worker_mod

    env = make_env()
    queue = env.queues["alpha"]
    finishes: list[str] = []
    checkpoints: list[str] = []
    started: list[int] = []
    real_finish = SqliteJobQueue.finish
    real_ckpt = worker_mod._wal_checkpoint

    def spy_finish(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        finishes.append(str(args[1]))
        real_finish(self, *args, **kwargs)  # type: ignore[arg-type]

    def spy_ckpt(store: object, mode: str) -> bool:
        checkpoints.append(mode)
        return real_ckpt(store, mode)  # type: ignore[arg-type]

    def corrupt(ctx: JobContext) -> JobOutcome:
        started.append(len(checkpoints))
        raise storage_error("STO_DB_CORRUPT")

    monkeypatch.setattr(SqliteJobQueue, "finish", spy_finish)
    monkeypatch.setattr(worker_mod, "_wal_checkpoint", spy_ckpt)
    caplog.set_level(logging.WARNING)
    bad = queue.enqueue("corrupt", {}, "free", priority=10)
    nxt = queue.enqueue("count_units", {"units": 1}, "free")
    running = Loop(
        env.data_home, {**make_kinds(env.data_home), "corrupt": corrupt}, idle_exit_s=None
    )
    wait_for(lambda: bool(started), 30, "the corrupt job")
    wait_for(lambda: _holder(env) is None, 30, "the lease given up")
    time.sleep(2.5)  # five ticks, more than one election poll
    assert finishes == []  # nothing written to the corrupt corpus
    assert len(checkpoints) == started[0]  # no checkpoint after the halt
    doctor = [
        r.getMessage()
        for r in caplog.records
        if "STO_DB_CORRUPT" in r.getMessage() and "doctor" in r.getMessage()
    ]
    assert len(doctor) == 1, doctor
    assert env.state("alpha", bad.job_id) == "running"
    assert env.state("alpha", nxt.job_id) == "queued"
    assert _holder(env) is None
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_yield_with_a_pending_disk_pause_does_not_requeue__STO_288__STO_191(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1R2-F2: a disk pause that could not be written is not turned into a requeue when the
    lease is given back: the job does not run again until `resume` (or the next holder's
    recovery after a restart)."""
    env = make_env()
    queue = env.queues["alpha"]
    calls: list[float] = []
    requeues: list[str] = []
    real_requeue = SqliteJobQueue.requeue

    def full(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append(time.monotonic())
        raise storage_error("STO_DISK_FULL")

    def spy_requeue(self: SqliteJobQueue, lease: object, job_id: str) -> None:
        requeues.append(job_id)
        real_requeue(self, lease, job_id)  # type: ignore[arg-type]

    monkeypatch.setattr(SqliteJobQueue, "finish", full)
    monkeypatch.setattr(SqliteJobQueue, "requeue", spy_requeue)
    job = queue.enqueue("count_units", {"units": 1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(calls) >= 2, 30, "the failed finish and disk pause")
    conn = sqlite3.connect(env.data_home / "registry.db", timeout=30)
    try:
        conn.execute("UPDATE worker_leases SET yield_requested = 1")  # another process asks
        conn.commit()
    finally:
        conn.close()
    wait_for(lambda: _holder(env) is None, 10, "the yield")
    assert job.job_id not in requeues
    assert queue.get(job.job_id).attempts == 1
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_requeue_error_is_retried__STO_165(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    real = SqliteJobQueue.requeue
    calls: list[str] = []

    def busy_once(self: SqliteJobQueue, lease: object, job_id: str) -> None:
        calls.append(job_id)
        if len(calls) == 1:
            raise make_error("STO_DB_BUSY")
        real(self, lease, job_id)  # type: ignore[arg-type]

    monkeypatch.setattr(SqliteJobQueue, "requeue", busy_once)
    low = queue.enqueue("count_units", {"units": 20, "sleep_s": 0.1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(low.job_id)) >= 2, 30, "the low job at work")
    high = queue.enqueue("count_units", {"units": 1}, "free", priority=5)
    wait_for(lambda: env.state("alpha", high.job_id) == "succeeded", 30, "the high job")
    wait_for(lambda: env.state("alpha", low.job_id) == "succeeded", 60, "the low job")
    assert calls[:2] == [low.job_id, low.job_id]
    assert queue.get(low.job_id).crash_resumes == 0
    running.finish()


@pytest.mark.process
@pytest.mark.timeout(100)
def test_job_of_an_unknown_kind_stays_queued__STO_161(make_env: Callable[..., Env]) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    unknown = queue.enqueue("embed_v2", {}, "free", priority=5)
    known = queue.enqueue("count_units", {"units": 3, "sleep_s": 0.05}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: env.state("alpha", known.job_id) == "succeeded", 30, "the known job")
    time.sleep(1.0)
    left = queue.get(unknown.job_id)
    assert (left.state, left.attempts) == ("queued", 0)  # left for a process that knows it
    assert queue.get(known.job_id).attempts == 1  # and no preemption for it either
    running.finish()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_no_preemption_for_a_job_the_claim_cannot_take__STO_165(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    holder = run_py("slots_holder", str(env.data_home))
    env.procs.append(holder)
    assert read_line(holder).split() == ["ready", "0"]  # another process has the only slot
    low = queue.enqueue("count_units", {"units": 15, "sleep_s": 0.1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(low.job_id)) >= 2, 30, "the low job at work")
    heavy = queue.enqueue("count_units", {"units": 1}, "cpu-heavy", priority=10)
    wait_for(lambda: env.state("alpha", low.job_id) == "succeeded", 60, "the low job")
    assert queue.get(low.job_id).attempts == 1  # never preempted for a job it could not take
    assert queue.get(heavy.job_id).state == "queued"
    stop(holder)  # the slot is free now
    wait_for(lambda: env.state("alpha", heavy.job_id) == "succeeded", 30, "the heavy job")
    running.finish()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_cpu_heavy_slot_released_after_finish_pause_and_preemption__STO_163(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    running = loop(env, idle_exit_s=None)

    def heavy(units: int, **kw: object):  # type: ignore[no-untyped-def]
        return queue.enqueue("count_units", {"units": units, "sleep_s": 0.1}, "cpu-heavy", **kw)  # type: ignore[arg-type]

    def done(job_id: str) -> bool:
        return env.state("alpha", job_id) == "succeeded"

    # Finish: the slot of a finished job serves the next cpu-heavy job of the same process.
    a, b = heavy(1), heavy(1)
    wait_for(lambda: done(a.job_id) and done(b.job_id), 30, "two cpu-heavy jobs in a row")
    # Pause: a paused cpu-heavy job gives its slot to the next one.
    c = heavy(30)
    wait_for(lambda: len(queue.done_units(c.job_id)) >= 2, 30, "the long job at work")
    d = heavy(1)
    queue.set_control(c.job_id, "pause")
    wait_for(lambda: env.state("alpha", c.job_id) == "paused", 30, "the pause")
    wait_for(lambda: done(d.job_id), 30, "the job after the pause")
    # Preemption: a higher-priority cpu-heavy job takes the slot of the preempted one.
    queue.resume(c.job_id)
    progress = len(queue.done_units(c.job_id))
    wait_for(lambda: len(queue.done_units(c.job_id)) > progress, 30, "the long job resumed")
    e = heavy(1, priority=5)
    wait_for(lambda: done(e.job_id), 30, "the preempting job")
    wait_for(lambda: done(c.job_id), 60, "the preempted job")
    assert queue.get(c.job_id).crash_resumes == 0
    running.finish()


# --- STO-231: WAL checkpoints ----------------------------------------------------------------


class CheckpointLog:
    """Wraps `worker._wal_checkpoint` and records `(mode, completed)` and job starts."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.events: list[tuple[str, bool]] = []
        real = worker_module._wal_checkpoint

        def spy(store: SqliteCorpusStore, mode: str) -> bool:
            done = real(store, mode)  # type: ignore[arg-type]
            self.events.append((mode, done))
            return done

        monkeypatch.setattr(worker_module, "_wal_checkpoint", spy)

    def kinds(self, data_home: Path) -> Mapping[str, JobHandler]:
        real = make_kinds(data_home)["count_units"]

        def count_units(ctx: JobContext) -> JobOutcome:
            self.events.append(("job", True))
            return real(ctx)

        return {"count_units": count_units}

    def modes(self) -> list[str]:
        return [mode for mode, _ in self.events]


def wal_size(record: CorpusRecord) -> int:
    path = record.path / "corpus.db-wal"
    return path.stat().st_size if path.exists() else 0


@pytest.mark.process
def test_wal_checkpoint_after_each_job_at_idle_and_release__STO_231(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(data__sqlite__wal_truncate_bytes=10**9)
    queue = env.queues["alpha"]
    seen = CheckpointLog(monkeypatch)
    for _ in range(2):
        queue.enqueue("count_units", {"units": 2, "sleep_s": 0}, "free")
    started = Loop(env.data_home, seen.kinds(env.data_home), idle_exit_s=None)
    env.loops.append(started)
    wait_for(lambda: all(j.state == "succeeded" for j in queue.list()), 60, "both jobs")
    wait_for(lambda: ("TRUNCATE", True) in seen.events, 30, "the idle truncate")
    assert wal_size(env.records["alpha"]) == 0
    modes_before_release = list(seen.modes())
    # Each job is followed by a passive checkpoint, before the next job starts.
    jobs = [i for i, m in enumerate(modes_before_release) if m == "job"]
    assert len(jobs) == 2
    assert modes_before_release[jobs[1] - 1] == "PASSIVE"
    assert modes_before_release[jobs[1] + 1 :].count("PASSIVE") >= 1
    started.finish()
    assert seen.modes()[len(modes_before_release) :].count("TRUNCATE") >= 1  # at release
    assert wal_size(env.records["alpha"]) == 0


@pytest.mark.process
def test_wal_over_the_limit_is_truncated_between_jobs__STO_231(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(data__sqlite__wal_truncate_bytes=1)
    queue = env.queues["alpha"]
    seen = CheckpointLog(monkeypatch)
    for _ in range(2):
        queue.enqueue("count_units", {"units": 2, "sleep_s": 0}, "free")
    started = Loop(env.data_home, seen.kinds(env.data_home), idle_exit_s=None)
    env.loops.append(started)
    wait_for(lambda: all(j.state == "succeeded" for j in queue.list()), 60, "both jobs")
    started.finish()
    modes = seen.modes()
    second = [i for i, m in enumerate(modes) if m == "job"][1]
    assert "TRUNCATE" in modes[:second]  # the oversized WAL is truncated before job two starts


@pytest.mark.process
def test_blocked_truncate_is_retried_at_the_next_tick__STO_231(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(data__sqlite__wal_truncate_bytes=10**9)
    queue = env.queues["alpha"]
    seen = CheckpointLog(monkeypatch)
    record = env.records["alpha"]
    reader = SqliteCorpusStore.open(record, "read", env.cfg)  # type: ignore[arg-type]
    try:
        snapshot = reader.read()
        txn = snapshot.__enter__()
        txn.query("SELECT count(*) FROM sources")  # a snapshot older than the job's commits
        job = queue.enqueue("count_units", {"units": 3, "sleep_s": 0}, "free")
        started = Loop(env.data_home, seen.kinds(env.data_home), idle_exit_s=None)
        env.loops.append(started)
        wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 60, "the job")
        wait_for(lambda: ("TRUNCATE", False) in seen.events, 30, "a blocked truncate")
        assert wal_size(record) > 0
        snapshot.__exit__(None, None, None)  # the reader ends
        wait_for(lambda: ("TRUNCATE", True) in seen.events, 30, "the retry")
        wait_for(lambda: wal_size(record) == 0, 30, "an empty WAL")
        started.finish()
    finally:
        reader.close()


# --- MST-020: no daemon and no detached process ----------------------------------------------


# Calls that start another process. A module in `src/` may start none unless it is listed in
# `ALLOWED_LAUNCHES` with the reason the child cannot outlive the server (MST-020, R3-F15).
# Names are matched after resolving the module's imports, so `import subprocess as sp` with
# `sp.Popen`, and `from subprocess import run [as r]` with `run`, are found too (S1-F4).
LAUNCHERS = {
    "subprocess": {
        "Popen", "run", "call", "check_call", "check_output", "getoutput", "getstatusoutput",
    },
    "os": {"system", "popen", "posix_spawn", "posix_spawnp", "startfile", "fork", "forkpty"},
    "pty": {"spawn", "fork"},
}  # fmt: skip
# Packages whose submodules and contexts launch processes under these names (S1R2-F4).
PACKAGE_LAUNCHERS = {
    "multiprocessing": {"Process", "Pool", "Manager"},
    "asyncio": {"create_subprocess_exec", "create_subprocess_shell"},
    "concurrent": {"ProcessPoolExecutor"},
}
OS_PREFIXES = ("exec", "spawn")  # os.execv, os.execlp, os.spawnv, os.spawnlp, ...
DETACHING = {"os.fork", "os.forkpty", "os.setsid"}  # flagged wherever they are named
LOOP_LAUNCHES = {"subprocess_exec", "subprocess_shell"}  # methods of an asyncio event loop
BARE_LAUNCHES = {
    "Popen", "Process", "Pool", "Manager", "check_output", "check_call", "ProcessPoolExecutor",
}  # fmt: skip
ALLOWED_LAUNCHES: dict[str, str] = {}  # "path/in/src.py" -> why its child cannot outlive us


def _launcher(module: str, name: str) -> bool:
    """True when `module.name` starts a process."""
    if module == "os" and name.startswith(OS_PREFIXES):
        return True
    if name in PACKAGE_LAUNCHERS.get(module.split(".")[0], set()):
        return True  # also `multiprocessing.get_context(...).Pool`, `asyncio.subprocess...`
    return name in LAUNCHERS.get(module, set())


class _Imports:
    """What the names of one module stand for: `import a.b as c` binds `c` to `a.b`, `import
    a.b` binds `a` to `a`, `from a import b as c` binds `c` to `a.b`."""

    def __init__(self, tree: ast.AST) -> None:
        self.names: dict[str, str] = {}
        self.flagged: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname is not None:
                        self.names[alias.asname] = alias.name
                    else:
                        head = alias.name.split(".")[0]
                        self.names[head] = head
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for alias in node.names:
                    if alias.name == "*":
                        if (
                            node.module in LAUNCHERS
                            or node.module.split(".")[0] in PACKAGE_LAUNCHERS
                        ):
                            self.flagged.append(f"from {node.module} import *")
                        continue
                    full = f"{node.module}.{alias.name}"
                    self.names[alias.asname or alias.name] = full
                    if _launcher(node.module, alias.name) or full in DETACHING:
                        self.flagged.append(f"from {node.module} import {alias.name}")

    def qualified(self, node: ast.expr) -> str | None:
        """The dotted name `node` stands for, with imports resolved; a call in the chain is
        written `f()` (`multiprocessing.get_context()`). None when it is no name."""
        if isinstance(node, ast.Name):
            return self.names.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            base = self.qualified(node.value)
            return None if base is None else f"{base}.{node.attr}"
        if isinstance(node, ast.Call):
            base = self.qualified(node.func)
            return None if base is None else f"{base}()"
        return None


def _launch(node: ast.Call, imports: _Imports) -> str | None:
    func = node.func
    name = imports.qualified(func)
    if name is not None and "." in name:
        module, _, attr = name.rpartition(".")
        if _launcher(module, attr):  # `a.f().Process` is named `a.Process`
            return f"{module.split('.')[0]}.{attr}" if "()" in module else f"{module}.{attr}"
    if isinstance(func, ast.Attribute) and func.attr in LOOP_LAUNCHES:
        return f"loop.{func.attr}"
    if isinstance(func, ast.Name) and func.id not in imports.names and func.id in BARE_LAUNCHES:
        return func.id  # a name from a star import, or an import the scan cannot see
    return None


def violations(source: str) -> list[str]:
    """What the MST-020 scan flags in one module."""
    tree = ast.parse(source)
    imports = _Imports(tree)
    found: list[str] = list(imports.flagged)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name | ast.Attribute):
            if imports.qualified(node) in DETACHING:  # named at all, called or passed on
                found.append(str(imports.qualified(node)))
            name = node.id if isinstance(node, ast.Name) else node.attr
            if name == "DETACHED_PROCESS":
                found.append("DETACHED_PROCESS")
        if isinstance(node, ast.Call):
            launch = _launch(node, imports)
            if launch is not None and launch not in DETACHING:
                text = ast.unparse(node)
                worker = any(w in text for w in ("worker", "retrellysrag", "sys.executable"))
                found.append(f"{launch} of the worker" if worker else f"{launch}")
            keywords = {k.arg: k for k in node.keywords}
            if "start_new_session" in keywords:
                found.append("start_new_session")
            if "creationflags" in keywords and "DETACHED_PROCESS" in ast.unparse(node):
                found.append("creationflags")
            daemon = keywords.get("daemon")
            if daemon is not None and ast.unparse(daemon.value) != "False":
                name_kw = keywords.get("name")
                if name_kw is None or "heartbeat" not in ast.unparse(name_kw.value):
                    found.append("daemon thread")
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == "daemon":
                    found.append("daemon attribute")
    return found


def test_scan_flags_what_mst_020_forbids__MST_020() -> None:
    bad = (
        "import os, subprocess, threading\n"
        "os.fork()\nos.setsid()\n"
        "subprocess.Popen(['x'], start_new_session=True)\n"
        "subprocess.Popen(['x'], creationflags=subprocess.DETACHED_PROCESS)\n"
        "threading.Thread(target=f, daemon=True)\n"
        "t.daemon = True\n"
    )
    assert set(violations(bad)) == {
        "subprocess.Popen",
        "os.fork",
        "os.setsid",
        "start_new_session",
        "DETACHED_PROCESS",
        "creationflags",
        "daemon thread",
        "daemon attribute",
    }
    heartbeat = "threading.Thread(target=f, name=f'lease-heartbeat-{u}', daemon=True)"
    assert violations(heartbeat) == []
    # A plain child process outlives its parent on POSIX: any launch is flagged (R3-F15).
    launches = (
        "import os, subprocess, sys, multiprocessing\n"
        "subprocess.Popen([sys.executable, '-m', 'retrellysrag.storage.worker'])\n"
        "subprocess.run(['retrellys', 'worker'])\n"
        "subprocess.check_call(['git', 'status'])\n"
        "os.spawnv(os.P_NOWAIT, 'x', ['x'])\n"
        "os.execv('x', ['x'])\n"
        "multiprocessing.Process(target=f).start()\n"
    )
    assert violations(launches) == [
        "subprocess.Popen of the worker",
        "subprocess.run of the worker",
        "subprocess.check_call",
        "os.spawnv",
        "os.execv",
        "multiprocessing.Process",
    ]


# S1-F4: each form of a launch a module can write, as a planted module -> what must be flagged.
PLANTED = {
    "alias_popen.py": (
        "import subprocess as sp\nimport sys\n"
        "sp.Popen([sys.executable, '-m', 'retrellysrag.storage.worker'])\n",
        ["subprocess.Popen of the worker"],
    ),
    "from_run.py": (
        "from subprocess import run\nrun(['retrellys', 'worker'])\n",
        ["from subprocess import run", "subprocess.run of the worker"],
    ),
    "from_alias.py": (
        "from subprocess import call as c\nc(['x'])\n",
        ["from subprocess import call", "subprocess.call"],
    ),
    "star.py": ("from subprocess import *\nPopen(['x'])\n", ["from subprocess import *", "Popen"]),
    "os_system.py": ("import os\nos.system('retrellys worker')\n", ["os.system of the worker"]),
    "os_alias_exec.py": ("import os as o\no.execv('x', ['x'])\n", ["os.execv"]),
    "from_os_exec.py": (
        "from os import execlp\nexeclp('x', 'x')\n",
        ["from os import execlp", "os.execlp"],
    ),
    "os_spawn.py": ("import os\nos.spawnlp(os.P_NOWAIT, 'x', 'x')\n", ["os.spawnlp"]),
    "from_os_spawn.py": (
        "from os import posix_spawn\nposix_spawn('x', ['x'], {})\n",
        ["from os import posix_spawn", "os.posix_spawn"],
    ),
    "from_os_fork.py": ("from os import fork\nfork()\n", ["from os import fork", "os.fork"]),
    "asyncio_exec.py": (
        "import asyncio\nasyncio.create_subprocess_exec('x')\n",
        ["asyncio.create_subprocess_exec"],
    ),
    "asyncio_alias_shell.py": (
        "import asyncio as aio\naio.create_subprocess_shell('x')\n",
        ["asyncio.create_subprocess_shell"],
    ),
    "from_asyncio.py": (
        "from asyncio import create_subprocess_exec as cse\ncse('x')\n",
        ["from asyncio import create_subprocess_exec", "asyncio.create_subprocess_exec"],
    ),
    "loop_exec.py": ("loop.subprocess_exec(f, 'x')\n", ["loop.subprocess_exec"]),
    "mp_context.py": (
        "import multiprocessing\nmultiprocessing.get_context('spawn').Process(target=f)\n",
        ["multiprocessing.Process"],
    ),
    "mp_from.py": (
        "from multiprocessing import Process as P\nP(target=f)\n",
        ["from multiprocessing import Process", "multiprocessing.Process"],
    ),
    "pool.py": (
        "import concurrent.futures as cf\ncf.ProcessPoolExecutor()\n",
        ["concurrent.futures.ProcessPoolExecutor"],
    ),
    "mp_pool.py": ("import multiprocessing\nmultiprocessing.Pool(2)\n", ["multiprocessing.Pool"]),
    "mp_pool_from.py": (
        "from multiprocessing import Pool\nPool(2)\n",
        ["from multiprocessing import Pool", "multiprocessing.Pool"],
    ),
    "mp_ctx_pool.py": (
        "import multiprocessing as mp\nmp.get_context('spawn').Pool(2)\n",
        ["multiprocessing.Pool"],
    ),
    "mp_manager.py": (
        "import multiprocessing\nmultiprocessing.Manager()\n",
        ["multiprocessing.Manager"],
    ),
    "cf_process.py": (
        "from concurrent.futures.process import ProcessPoolExecutor\nProcessPoolExecutor()\n",
        [
            "from concurrent.futures.process import ProcessPoolExecutor",
            "concurrent.futures.process.ProcessPoolExecutor",
        ],
    ),
    "asyncio_sub.py": (
        "import asyncio.subprocess\nasyncio.subprocess.create_subprocess_exec('x')\n",
        ["asyncio.subprocess.create_subprocess_exec"],
    ),
    "clean.py": ("import os\nos.path.join('a', 'b')\nrun = 1\nrun\n", []),
}


def scan_tree(root: Path) -> dict[str, list[str]]:
    """The MST-020 scan of every module under `root`: relative path -> what it flags."""
    return {
        str(path.relative_to(root).as_posix()): violations(path.read_text(encoding="utf-8"))
        for path in sorted(root.rglob("*.py"))
    }


def test_scan_catches_aliased_and_imported_launches__MST_020(tmp_path: Path) -> None:
    for name, (source, _) in PLANTED.items():
        (tmp_path / name).write_text(source, encoding="utf-8")
    found = scan_tree(tmp_path)
    assert found == {name: expected for name, (_, expected) in PLANTED.items()}


def test_no_daemon_or_detached_process__MST_020() -> None:
    flagged = scan_tree(SRC)
    assert len(flagged) > 50 and "retrellysrag/storage/worker.py" in flagged  # it scanned
    found = {k: v for k, v in flagged.items() if v and k not in ALLOWED_LAUNCHES}
    assert found == {}
