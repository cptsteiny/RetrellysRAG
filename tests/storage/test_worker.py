"""The worker loop (M0 plan Task 19; spec 02 STO-166, STO-191, STO-231; master MST-020, MST-033).

The tests take their timings from `tests/support/timing.py` (heartbeat 1 s, lapse 3 s,
election poll 1 s, so the loop ticks every `TICK_S`, 0.25 s) and the loop and environment from
`tests/support/worker_kit.py`. A negative check waits for passes of the loop (`WorkerSteps`)
or for an event the old holder makes, not for a fixed time (I1 plan choice 5). Tests that
wait a lapse, or run several jobs of many units, are marked `slow`.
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
from tests.support import timing
from tests.support.job_kinds import exec_file, make_kinds, unit_key
from tests.support.lease_kit import WorkerSteps
from tests.support.procs import finish, read_line, resume_tree, run_py, stop, suspend_tree
from tests.support.procs import wait_for as _wait_for
from tests.support.store_fixtures import make_registry, settings_for
from tests.support.worker_kit import POLL_PASSES, Loop, worker_env
from tests.support.worker_kit import WorkerEnv as Env

SRC = Path(__file__).resolve().parents[2] / "src"
IDLE = str(timing.IDLE_EXIT_S)  # `--idle-exit` of a worker process that may idle at once


def wait_for(predicate: Callable[[], bool], timeout: float, what: str) -> None:
    _wait_for(predicate, timeout=timeout, what=what)


@pytest.fixture
def make_env(data_home: Path) -> Iterator[Callable[..., Env]]:
    yield from worker_env(data_home)


def loop(env: Env, **kwargs: object) -> Loop:
    return env.loop(**kwargs)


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
    # The successor takes the dead holder's lease at once; it may idle only after it could
    # have tried again at the next poll (a lock the platform frees late).
    second = env.worker("--corpus", "alpha", "--idle-exit", str(timing.idle_exit_after(1)))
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
    worker = env.worker("--corpus", "alpha", "--idle-exit", IDLE)
    out, _ = finish(worker, timeout=90)
    assert json.loads(out.strip().splitlines()[-1])["jobs_run"] == 1
    assert env.state("alpha", job_id) == "succeeded"


# --- STO-191: the loop -----------------------------------------------------------------------


@pytest.mark.process
def test_idle_loop_exits_and_returns__STO_191__MST_020(data_home: Path) -> None:
    make_registry(data_home, **timing.worker_overrides())
    started = time.monotonic()
    result = run_worker(
        settings_for(data_home), kinds=make_kinds(data_home), idle_exit_s=timing.IDLE_EXIT_S
    )
    assert result == WorkerExit("idle", 0)
    assert timing.IDLE_EXIT_S <= time.monotonic() - started < 15
    assert not [t for t in threading.enumerate() if t.name.startswith("lease-heartbeat")]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_worker_loop_competes_yields_and_idles__STO_191(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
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
    steps = WorkerSteps(monkeypatch)
    only = loop(env, corpora=["alpha"], idle_exit_s=None)
    wait_for(lambda: env.state("alpha", again["alpha"]) == "succeeded", 60, "alpha job")
    steps.wait(2 * POLL_PASSES + 1)  # passes over alpha only, more than two election polls
    assert env.state("beta", again["beta"]) == "queued"
    only.finish()
    # Idle exit: with nothing to do the loop returns `idle` by itself.
    quiet = loop(env, idle_exit_s=timing.IDLE_EXIT_S)
    assert quiet.join() == WorkerExit("idle", 1)
    assert env.state("beta", again["beta"]) == "succeeded"


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(180)
def test_yield_makes_holder_release_and_stay_away__STO_191(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    uid = env.records["alpha"].corpus_uid
    # The holder thread's yield (when its release returns), its tries to acquire and its loop
    # passes (start, end), on the monotonic clock.
    yielded: list[float] = []
    tries: list[float] = []
    passes: list[tuple[float, float]] = []
    real_release, real_try = WorkerLease.release, WorkerLease.try_acquire
    real_step = worker_module._Runner._step

    def spy_release(self: WorkerLease, token, **kwargs):  # type: ignore[no-untyped-def]
        result = real_release(self, token, **kwargs)
        if threading.current_thread().name == "test-worker" and kwargs.get("yielded"):
            yielded.append(time.monotonic())
        return result

    def spy_step(runner, state):  # type: ignore[no-untyped-def]
        if threading.current_thread().name != "test-worker":
            return real_step(runner, state)
        start = time.monotonic()
        try:
            return real_step(runner, state)
        finally:
            passes.append((start, time.monotonic()))

    def spy_try(self: WorkerLease, corpus_uid: str, **kwargs):  # type: ignore[no-untyped-def]
        if threading.current_thread().name == "test-worker":
            tries.append(time.monotonic())
        return real_try(self, corpus_uid, **kwargs)

    monkeypatch.setattr(WorkerLease, "release", spy_release)
    monkeypatch.setattr(WorkerLease, "try_acquire", spy_try)
    monkeypatch.setattr(worker_module._Runner, "_step", spy_step)
    job = queue.enqueue("count_units", {"units": 40, "sleep_s": 0.2}, "free")
    holder = loop(env, corpora=["alpha"], idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(job.job_id)) >= 2, 60, "the holder at work")
    first_holder, first_generation = env.lease_rows()[uid][:2]
    # A second worker started with `--yield` asks for the lease.
    challenger = env.worker("--corpus", "alpha", "--idle-exit", "never", "--yield")
    wait_for(
        lambda: env.lease_rows()[uid][0] not in (None, first_holder), 60, "the challenger holds"
    )
    taken_generation = env.lease_rows()[uid][1]
    assert taken_generation > first_generation
    stop(challenger)  # the OS lock is free now; the first holder could take it back at once
    wait_for(lambda: env.lease_rows()[uid][1] != taken_generation, 30, "the holder returns")
    wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 90, "the job")
    holder.finish()
    committed = env.rows("alpha", "SELECT canonical_uri FROM sources")
    assert len(committed) == 40 == len({r[0] for r in committed})
    # STO-191: after yielding it does not re-acquire for 2 * election_poll_s, measured from
    # the yield (its release) to its next try, in seconds: the spec's bound.
    assert len(yielded) == 1, yielded
    after = [t - yielded[0] for t in tries if t > yielded[0]]
    assert after, "the holder never tried to take the lease back"
    stay_s = 2 * timing.ELECTION_POLL_S
    assert after[0] >= stay_s, after[:3]
    # And it tries at the first pass once the stay is over, counted in passes rather than
    # seconds so a loaded runner's slow passes cannot fail it (choice 5): no whole pass starts
    # after the stay (less a quarter poll for the clock reads around the release) and ends
    # before the try. A stay twice as long fails here (C3 CI, Windows).
    stay_end = yielded[0] + stay_s + timing.ELECTION_POLL_S / 4
    first_try = yielded[0] + after[0]
    idle = [(a - yielded[0], b - yielded[0]) for a, b in passes if a >= stay_end and b <= first_try]
    assert idle == [], f"passes after the stay that did not try: {idle}; try at {after[0]:.2f} s"


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_run_report_same_in_process_and_worker_process__STO_191(
    make_env: Callable[..., Env],
) -> None:
    env = make_env(("alpha", "beta"))
    params = {"units": 3, "sleep_s": 0.05}
    in_process = env.queues["alpha"].enqueue("count_units", params, "free").job_id
    in_thread = loop(env, corpora=["alpha"], idle_exit_s=timing.IDLE_EXIT_S)
    in_thread.join(60)
    other = env.queues["beta"].enqueue("count_units", params, "free").job_id
    finish(env.worker("--corpus", "beta", "--idle-exit", IDLE), timeout=60)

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
    low = queue.enqueue("count_units", {"units": 15, "sleep_s": 0.1}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: len(queue.done_units(low.job_id)) >= 2, 60, "the low job at work")
    high = queue.enqueue("count_units", {"units": 1, "sleep_s": 0.0}, "free", priority=5)
    wait_for(lambda: env.state("alpha", high.job_id) == "succeeded", 30, "the high job")
    assert queue.get(low.job_id).crash_resumes == 0  # preemption is not a crash
    wait_for(lambda: env.state("alpha", low.job_id) == "succeeded", 60, "the low job resumes")
    # The low job was requeued at a checkpoint and claimed again: a worker that let it run to
    # the end before the high job would claim it once.
    assert queue.get(low.job_id).attempts == 2
    running.finish()


STALL_UNITS = 5
STALL_UNIT_S = 0.5  # [CAL] the unit's sleep: the window in which the holder is suspended
STALL_FIRST = 2  # the unit at whose start the holder is first suspended
STALL_TRIES = 3  # suspends tried, at units 2, 3 and 4, before the test gives up (U3b-F2)
# A suspend can return before every thread has stopped (SIGSTOP; `NtSuspendProcess`), so a write
# may begin just after a clean probe: the probe is repeated after this settle and both must be
# clean (U3bB-F1). Not an assertion's wait; it stays well inside the unit's 0.5 s sleep.
STALL_SETTLE_S = 0.2  # [CAL]
TAKEOVER_S = 30.0  # [CAL] the successor holds the lease: a lapse (3 s) and a poll, many times
FINISH_S = 30.0  # [CAL] the successor ends the job: at most three units of 0.5 s


def busy_databases(env: Env, name: str) -> list[str]:
    """The databases of `env` a writer holds now: one `BEGIN IMMEDIATE` at busy timeout 0 on
    `registry.db` and on the corpus's `corpus.db`, rolled back at once. Only `SQLITE_BUSY`
    counts as busy; any other error is raised."""
    found: list[str] = []
    paths = {
        "registry.db": env.data_home / "registry.db",
        "corpus.db": env.records[name].path / "corpus.db",
    }
    for label, path in paths.items():
        conn = sqlite3.connect(path, timeout=0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ROLLBACK")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:
                raise
            found.append(label)
        finally:
            conn.close()
    return found


def suspend_between_writes(env: Env, proc: subprocess.Popen[str], job_id: str) -> int:
    """Suspend the holder `proc` at the start of a unit's sleep (the unit's key in the exec file)
    with no write open in either database. A holder suspended inside a write transaction (its
    unit's checkpoint, or the lease heartbeat's write to `registry.db`) would keep that
    database's write lock, and no successor could finish the job. So after each suspend both
    databases are probed twice, `STALL_SETTLE_S` apart; if one is busy the holder is resumed
    and suspended again at the next unit, `STALL_TRIES` times at most. Returns the unit it
    stays suspended in."""
    log = exec_file(env.data_home, job_id)
    tried: list[tuple[int, list[str]]] = []
    for number in range(STALL_FIRST, STALL_FIRST + STALL_TRIES):
        wait_for(
            lambda n=number: (
                log.exists() and unit_key(n) in log.read_text(encoding="utf-8").split()
            ),
            60,
            f"the holder to start unit {number}",
        )
        suspend_tree(proc.pid)
        try:
            busy = busy_databases(env, "alpha")
            if not busy:
                time.sleep(STALL_SETTLE_S)
                busy = busy_databases(env, "alpha")
        except BaseException:
            resume_tree(proc.pid)
            raise
        if not busy:
            return number
        tried.append((number, busy))
        resume_tree(proc.pid)
    raise AssertionError(
        "the holder was inside a write at every suspend (unit, busy databases): "
        + ", ".join(f"{n}: {' and '.join(b)}" for n, b in tried)
    )


def wait_or_explain(
    predicate: Callable[[], bool], timeout: float, what: str, explain: Callable[[], str]
) -> None:
    """`wait_for`, whose failure also says what the databases and the job show then."""
    try:
        wait_for(predicate, timeout, what)
    except AssertionError as exc:
        raise AssertionError(f"{exc}; {explain()}") from None


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_stalled_holder_stops_when_resumed__STO_195__MST_092(
    make_env: Callable[..., Env],
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    job = queue.enqueue("count_units", {"units": STALL_UNITS, "sleep_s": STALL_UNIT_S}, "free")
    # The old holder may idle once it has stopped: it is busy with the job until it is
    # suspended, and after the resume it has nothing left to do.
    stalled = env.worker("--corpus", "alpha", "--idle-exit", IDLE)
    unit = suspend_between_writes(env, stalled, job.job_id)
    old_holder = env.holder("alpha")

    def explain() -> str:
        try:
            busy = ", ".join(busy_databases(env, "alpha")) or "none"
        except sqlite3.Error as exc:
            busy = f"not probed ({exc})"
        return (
            f"suspended at unit {unit}; busy databases: {busy};"
            f" lease holder {env.holder('alpha')} (the stalled one: {old_holder});"
            f" job {env.state('alpha', job.job_id)},"
            f" units done {len(queue.done_units(job.job_id))} of {STALL_UNITS}"
        )

    try:
        successor = loop(env, corpora=["alpha"], idle_exit_s=None)
        wait_or_explain(
            lambda: env.holder("alpha") not in (None, old_holder),
            TAKEOVER_S,
            "the successor to take the lease the stalled holder let lapse",
            explain,
        )
        wait_or_explain(
            lambda: env.state("alpha", job.job_id) == "succeeded",
            FINISH_S,
            "the successor to finish the job",
            explain,
        )
    finally:
        resume_tree(stalled.pid)
    # The old holder finds the loss at its next checkpoint, stops the job and then ends by
    # itself: its clean exit is the event that shows it has finished (no fixed wait), and
    # nothing it could write is still to come.
    out, _ = finish(stalled, timeout=60)
    assert stalled.returncode == 0
    assert json.loads(out.strip().splitlines()[-1]) == {"reason": "idle", "jobs_run": 1}
    committed = env.rows("alpha", "SELECT canonical_uri FROM sources")
    expected = [f"{job.job_id}:{unit_key(i)}" for i in range(STALL_UNITS)]
    assert sorted(r[0] for r in committed) == expected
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
# slow: the check that nothing is retried until `resume` outlasts an election poll (the
# first delay of a disk retry), after one run and before another (about 2 s).
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_disk_full_pauses_the_job_until_resume__STO_288(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    seen: dict[str, bool] = {}
    steps = WorkerSteps(monkeypatch)
    job = queue.enqueue("fills_disk", {}, "free")
    running = env.loop(disk_full_kinds(env.data_home, seen), idle_exit_s=None)
    wait_for(lambda: env.state("alpha", job.job_id) == "paused", 30, "the disk pause")
    paused = queue.get(job.job_id)
    assert (paused.pause_reason, paused.control) == ("disk", "none")
    assert queue.done_units(job.job_id) == {unit_key(0)}  # the committed unit stays
    steps.wait(POLL_PASSES + 1)  # more than an election poll: no retry until `resume`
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


@pytest.mark.process
@pytest.mark.timeout(100)
@pytest.mark.parametrize("point", ["job_change", "handler"])
def test_corrupt_database_stops_the_corpus__STO_288(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    point: str,
) -> None:
    """S1-F3, S1R2-F1, F3: `STO_DB_CORRUPT` is not retried, whether a job change (`finish`)
    or the handler (a checkpoint or a read) meets it. The worker gives the lease up without
    writing to the corpus again (no `finish`, no requeue, no WAL checkpoint), logs one doctor
    line, leaves the job `running`, claims nothing more and does not come back to the corpus."""
    env = make_env()
    queue = env.queues["alpha"]
    finishes: list[str] = []
    requeues: list[str] = []
    checkpoints: list[str] = []
    at_halt: list[int] = []  # the WAL checkpoints run when the corruption was met
    real_finish, real_requeue = SqliteJobQueue.finish, SqliteJobQueue.requeue
    real_ckpt = worker_module._wal_checkpoint

    def spy_finish(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        finishes.append(str(args[1]))
        if point == "job_change":
            at_halt.append(len(checkpoints))
            raise storage_error("STO_DB_CORRUPT")
        real_finish(self, *args, **kwargs)  # type: ignore[arg-type]

    def spy_requeue(self: SqliteJobQueue, lease: object, job_id: str, **kwargs: object) -> None:
        requeues.append(job_id)
        real_requeue(self, lease, job_id, **kwargs)  # type: ignore[arg-type]

    def spy_ckpt(store: object, mode: str) -> bool:
        checkpoints.append(mode)
        return real_ckpt(store, mode)  # type: ignore[arg-type]

    def corrupt(ctx: JobContext) -> JobOutcome:
        at_halt.append(len(checkpoints))
        raise storage_error("STO_DB_CORRUPT")

    monkeypatch.setattr(SqliteJobQueue, "finish", spy_finish)
    monkeypatch.setattr(SqliteJobQueue, "requeue", spy_requeue)
    monkeypatch.setattr(worker_module, "_wal_checkpoint", spy_ckpt)
    steps = WorkerSteps(monkeypatch)
    caplog.set_level(logging.WARNING)
    kind = "corrupt" if point == "handler" else "count_units"
    bad = queue.enqueue(kind, {"units": 1}, "free", priority=10)
    nxt = queue.enqueue("count_units", {"units": 1}, "free")
    running = env.loop({**make_kinds(env.data_home), "corrupt": corrupt}, idle_exit_s=None)
    wait_for(lambda: bool(at_halt), 30, "the corrupt database met")
    wait_for(lambda: env.holder() is None, 30, "the lease given up")

    def corrupt_lines() -> list[str]:
        return [
            r.getMessage()
            for r in caplog.records
            if "STO_DB_CORRUPT" in r.getMessage() and r.levelno >= logging.ERROR
        ]

    first = corrupt_lines()
    steps.wait(POLL_PASSES + 1)  # more than an election poll of passes over the corpus
    assert finishes == ([bad.job_id] if point == "job_change" else [])  # tried once, never again
    assert requeues == []  # nothing more is written to a corrupt corpus
    assert len(checkpoints) == at_halt[0]  # no WAL checkpoint after the halt
    assert corrupt_lines() == first  # logged once, not per tick
    assert len([m for m in first if "doctor" in m]) == 1
    assert env.holder() is None  # it does not take the corpus back
    assert env.state("alpha", bad.job_id) == "running"  # left for `doctor` and the next holder
    assert env.state("alpha", nxt.job_id) == "queued"  # the next job is not claimed
    running.finish()


@pytest.mark.process
# slow: the check that nothing is retried until `resume` outlasts an election poll (the
# first delay of a disk retry), after one run and before another (about 2 s).
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_disk_full_at_a_job_change_pauses_the_job_for_disk__STO_288(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1-F3: a `finish` that meets a full disk becomes a pause with `pause_reason = 'disk'`,
    which is not retried until `resume`."""
    env = make_env()
    queue = env.queues["alpha"]
    steps = WorkerSteps(monkeypatch)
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
    steps.wait(POLL_PASSES + 1)  # more than an election poll: nothing retried until `resume`
    assert len(calls) == 2 and queue.get(job.job_id).attempts == 1
    queue.resume(job.job_id)
    wait_for(lambda: env.state("alpha", job.job_id) == "succeeded", 30, "the resumed job")
    assert unit_rows(env, job.job_id) == [unit_key(0), unit_key(1)]  # each unit once
    running.finish()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(100)
def test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191(
    make_env: Callable[..., Env],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """S1-F3, S1R2-F2: when even the disk pause cannot be written, it is tried again after
    `election_poll_s`, then after twice as long each time, not at every tick; the worker logs
    it once; a yield request is honoured meanwhile, and the pending disk pause is not turned
    into a requeue when the lease is given back (the job does not run again until `resume`).
    Slow by design: the backoff's own intervals, one poll and then two."""
    env = make_env()
    queue = env.queues["alpha"]
    uid = env.records["alpha"].corpus_uid
    calls: list[float] = []
    requeues: list[str] = []
    # The loop's passes over alpha (start, end), on the monotonic clock.
    passes: list[tuple[float, float]] = []
    real_requeue = SqliteJobQueue.requeue
    real_step = worker_module._Runner._step

    def full(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        calls.append(time.monotonic())
        raise storage_error("STO_DISK_FULL")

    def spy_requeue(self: SqliteJobQueue, lease: object, job_id: str, **kwargs: object) -> None:
        requeues.append(job_id)
        real_requeue(self, lease, job_id, **kwargs)  # type: ignore[arg-type]

    def spy_step(runner, state):  # type: ignore[no-untyped-def]
        if state.record.corpus_uid != uid:
            return real_step(runner, state)
        start = time.monotonic()
        try:
            return real_step(runner, state)
        finally:
            passes.append((start, time.monotonic()))

    monkeypatch.setattr(SqliteJobQueue, "finish", full)
    monkeypatch.setattr(SqliteJobQueue, "requeue", spy_requeue)
    monkeypatch.setattr(worker_module._Runner, "_step", spy_step)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.worker")
    job = queue.enqueue("count_units", {"units": 1}, "free")
    running = loop(env, idle_exit_s=None)
    # The finish, the disk pause at once, a retry one poll later, the next two polls after it.
    wait_for(lambda: len(calls) >= 4, 30, "the second retry of the disk pause")
    poll = timing.ELECTION_POLL_S
    gaps = [b - a for a, b in zip(calls, calls[1:], strict=False)]
    # The disk pause is tried at once: in the same job change as the finish, with no pass, tick
    # or write between the two tries, so a loaded runner's slow passes are not in this gap.
    assert gaps[0] < poll, gaps
    # STO-288: each retry waits its stated interval, one poll and then two, measured between
    # the tries in seconds: a retry at every tick (0.25 s) fails here.
    assert gaps[1] >= poll and gaps[2] >= 2 * poll, gaps
    # And each retry comes at the first pass once its interval is over, counted in passes
    # rather than seconds so a loaded runner's slow passes cannot fail it (choice 5): no whole
    # pass starts after the interval (plus a quarter poll for the clock reads around the
    # failed write) and ends before the retry. A backoff twice as long fails here (CI run
    # 48483289713, Windows).
    seen = list(passes)
    for i, interval in ((1, poll), (2, 2 * poll)):
        due = calls[i] + interval + poll / 4
        idle = [(a - calls[i], b - calls[i]) for a, b in seen if a >= due and b <= calls[i + 1]]
        assert idle == [], f"passes after interval {i} that did not retry: {idle}; gaps {gaps}"
    worker_lines = [r.getMessage() for r in caplog.records if job.job_id in r.getMessage()]
    assert len(worker_lines) == 1, worker_lines  # logged once
    assert env.holder() is not None
    env.ask_yield()  # another process asks
    wait_for(lambda: env.holder() is None, 10, "the yield")
    assert job.job_id not in requeues  # the pending disk pause is not a requeue
    assert queue.get(job.job_id).attempts == 1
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
    low = queue.enqueue("count_units", {"units": 10, "sleep_s": 0.1}, "free")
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
def test_job_of_an_unknown_kind_stays_queued__STO_161(
    make_env: Callable[..., Env], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    queue = env.queues["alpha"]
    steps = WorkerSteps(monkeypatch)
    unknown = queue.enqueue("embed_v2", {}, "free", priority=5)
    known = queue.enqueue("count_units", {"units": 3, "sleep_s": 0.05}, "free")
    running = loop(env, idle_exit_s=None)
    wait_for(lambda: env.state("alpha", known.job_id) == "succeeded", 30, "the known job")
    steps.wait(POLL_PASSES)  # passes that would claim it, were it claimable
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
    c = heavy(20)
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
# "path/in/src.py" -> why its child cannot outlive us (M1 P2 plan choices 4 and 10)
ALLOWED_LAUNCHES: dict[str, str] = {
    "retrellysrag/ingest/parse_pool.py": (
        "parser children read requests on stdin and exit when it closes, carry their own "
        "watchdog, and are killed tree and all (security.subproc.kill_tree) on a timeout, on "
        "replacement and when the pool closes; on Windows a kill-on-close job object holds them"
    ),
    "retrellysrag/security/gitcmd.py": (
        "run_git waits for its git call to end and, on its timeout, kills the call's process "
        "tree (security.subproc.kill_tree) before returning"
    ),
}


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
