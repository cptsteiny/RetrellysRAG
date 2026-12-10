"""A job that stays busy ends (spec 02 STO-347, D-110; M1 P1 plan Task 25 addendum).

A job's busy time is `jobs.busy_s`. Each busy requeue adds the run time of the run that ended
busy and the hold it sets; a committed unit sets it back to 0; nothing else changes it. A busy
requeue that brings it to `data.worker.max_busy_s` or more fails the job with `STO_DB_BUSY`
instead, in the same fenced write, unless a pending `cancel` or `pause` wins.

Error classes at the busy requeue (the runner's boundary for a handler's `STO_DB_BUSY`):
below the cap it is a retry (requeue with a hold); at or past the cap it is a fail
(`failed`, `STO_DB_BUSY`, run report, checkpoints kept, no dead letter); a pending control
still wins (cancel or pause). The open failure of STO-341, preemption, release, recovery, a
pause and a disk pause leave `busy_s` alone.

The worker tests run the real loop with the timings of `tests/support/timing.py` (election
poll 1 s, so a tick of `TICK_S`, 0.25 s) and `data.worker.max_busy_s = MAX_BUSY_S` (1, the
key's minimum). A handler that works `WORK_S` (0.2 s) before `STO_DB_BUSY` adds its run and a
hold of one tick plus the run, `STEP_S` (0.65 s) and a little more: the first busy requeue
stays below the cap and the second reaches it. A run that commits a unit writes inside the run,
which can wait behind another write on a loaded machine, so the test of the reset uses a wider
margin (`COMMIT_CAP_S`, `COMMIT_WORK_S`). The queue tests pass their own cap (`CAP`).
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from retrellysrag.storage.corpus import SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import JobRecord, LeaseToken, SqliteJobQueue
from retrellysrag.storage.sqlite import storage_error
from retrellysrag.storage.worker import JobContext, JobHandler, JobOutcome, JobStopped, run_worker
from tests.support import timing
from tests.support.lease_kit import WorkerSteps
from tests.support.procs import wait_for
from tests.support.schema_fixtures import open_db
from tests.support.store_fixtures import make_corpus, make_registry, settings_for
from tests.support.worker_kit import TICK_S

CAP = 2  # the `max_busy_s` the queue tests pass
MAX_BUSY_S = 1  # data.worker.max_busy_s of the worker tests: the key's minimum
WORK_S = 0.2  # how long a worker test's handler works before `STO_DB_BUSY`
STEP_S = TICK_S + 2 * WORK_S  # what one busy requeue adds at least: the run and its hold
assert STEP_S < MAX_BUSY_S <= 2 * STEP_S
# The test of the reset: a cap of 2 s and runs of 0.4 s [CAL], so one step stays almost a second
# below the cap and two would reach it.
COMMIT_CAP_S = 2
COMMIT_WORK_S = 0.4
COMMIT_STEP_S = TICK_S + 2 * COMMIT_WORK_S
assert COMMIT_STEP_S < COMMIT_CAP_S <= 2 * COMMIT_STEP_S
# A timed wait on Windows can end up to one timer tick (about 15.6 ms) before its duration, so
# each lower bound gives 50 ms [CAL].
TIMER_SLACK_S = 0.05


# --- shared set-up ----------------------------------------------------------------------------


class Env:
    def __init__(self, data_home: Path, **overrides: object) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(data_home, **timing.worker_overrides(), **overrides)
        self.record = make_corpus(self.registry, "alpha")
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.queue = SqliteJobQueue(self.store, self.cfg)

    def job(self, job_id: str) -> JobRecord:
        return self.queue.get(job_id)

    def rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def error_message(self, job_id: str) -> str | None:
        return self.rows("SELECT error_message FROM jobs WHERE job_id = ?", (job_id,))[0][0]

    def checkpoints(self, job_id: str) -> set[str]:
        rows = self.rows("SELECT unit_key FROM job_checkpoints WHERE job_id = ?", (job_id,))
        return {r[0] for r in rows}

    def has_report(self, job_id: str) -> bool:
        return bool(self.rows("SELECT 1 FROM run_reports WHERE job_id = ?", (job_id,)))

    def dead_letters(self) -> int:
        return int(self.rows("SELECT count(*) FROM dead_letters")[0][0])

    def close(self) -> None:
        self.store.close()


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    opened = Env(data_home, data__worker__max_busy_s=MAX_BUSY_S)
    try:
        yield opened
    finally:
        opened.close()


@contextmanager
def worker(env: Env, kinds: dict[str, JobHandler]) -> Iterator[threading.Event]:
    """The worker loop in a thread that never goes idle on its own; stopped, and joined, on exit
    (a hang ends the loop by its stop event, never the test run)."""
    stop = threading.Event()
    failure: list[BaseException] = []

    def body() -> None:
        try:
            run_worker(settings_for(env.data_home), kinds=kinds, idle_exit_s=None, stop=stop)
        except BaseException as exc:  # noqa: BLE001 - reported by the test
            failure.append(exc)

    thread = threading.Thread(target=body, name="test-worker", daemon=True)
    thread.start()
    try:
        yield stop
    finally:
        stop.set()
        thread.join(timeout=60)
    assert not thread.is_alive(), "the worker loop did not stop"
    assert not failure, failure


def wait_state(env: Env, job_id: str, *states: str, timeout: float = 30) -> JobRecord:
    wait_for(
        lambda: env.job(job_id).state in states,
        timeout=timeout,
        what=f"job {job_id} to reach {states}",
    )
    return env.job(job_id)


def busy_runs(  # type: ignore[no-untyped-def]
    seen: list[float],
    *,
    before: Callable[[JobContext, int], None] | None = None,
    work_s: float = WORK_S,
):
    """A handler that records `busy_s` as each run sees it, runs `before(ctx, run)`, works
    `work_s`, then raises `STO_DB_BUSY` (a handler's busy, not the open failure of STO-341)."""

    def handler(ctx: JobContext) -> JobOutcome:
        seen.append(ctx.job.busy_s)
        if before is not None:
            before(ctx, len(seen))
        threading.Event().wait(work_s)  # the run's own work, a duration
        raise storage_error("STO_DB_BUSY")

    return handler


# --- the worker loop (the spec's test) ------------------------------------------------------


@pytest.mark.process
def test_job_busy_every_run_fails_at_the_first_requeue_reaching_the_cap__STO_347(
    env: Env,
) -> None:
    """Every run raises `STO_DB_BUSY`: requeued while `busy_s` stays below the cap, `failed`
    with `STO_DB_BUSY` at the first busy requeue that reaches it, with a run report, its
    checkpoints kept, no dead letter and a message naming the busy seconds."""
    seen: list[float] = []

    def first_unit(ctx: JobContext, run: int) -> None:
        if not ctx.done("u1"):
            ctx.checkpoint("u1", {"unit": "u1"}, lambda txn: None)

    job = env.queue.enqueue("busy", {}, "free")
    with worker(env, {"busy": busy_runs(seen, before=first_unit)}):
        done = wait_state(env, job.job_id, "failed")
    assert done.error_code == "STO_DB_BUSY"
    # Run 1 starts at 0 and its requeue adds one step and more (below the cap); run 2's
    # requeue reaches the cap: no third run. Under load run 1 (with its checkpoint write) can
    # reach the cap alone, and its requeue fails the job (CI run 48482078613's sibling,
    # reproduced with a slow run 1); `busy_s >= MAX_BUSY_S` below still fails the mutant that
    # fails a job at its first busy requeue whatever the cap.
    assert len(seen) in (1, 2), seen
    assert seen[0] == 0
    if len(seen) == 2:
        assert STEP_S - TIMER_SLACK_S <= seen[1] < MAX_BUSY_S
    assert done.busy_s >= MAX_BUSY_S
    message = env.error_message(job.job_id)
    assert message is not None and "busy" in message
    assert f"{int(done.busy_s)} s" in message  # the busy seconds
    assert env.has_report(job.job_id)
    assert env.checkpoints(job.job_id) == {"u1"}  # kept (STO-162)
    assert env.dead_letters() == 0
    assert done.crash_resumes == 0


@pytest.mark.process
# slow: two busy runs of `COMMIT_STEP_S` (about 1.05 s each), the margin a run that writes needs.
@pytest.mark.slow
def test_job_that_commits_a_unit_between_busy_runs_is_not_failed__STO_347(data_home: Path) -> None:
    """A committed unit sets `busy_s` back to 0: three busy runs that each commit a unit stay
    below the cap, where without the reset the second requeue would reach it."""
    env = Env(data_home, data__worker__max_busy_s=COMMIT_CAP_S)
    seen: list[float] = []

    def handler(ctx: JobContext) -> JobOutcome:
        seen.append(ctx.job.busy_s)
        run = len(seen)
        if run == 3:
            return JobOutcome("succeeded", {"ok": True}, {})
        ctx.checkpoint(f"u{run}", {"unit": run}, lambda txn: None)
        assert ctx.queue.get(ctx.job.job_id).busy_s == 0  # the commit reset it
        threading.Event().wait(COMMIT_WORK_S)
        raise storage_error("STO_DB_BUSY")

    try:
        job = env.queue.enqueue("busy", {}, "free")
        with worker(env, {"busy": handler}):
            done = wait_state(env, job.job_id, "succeeded", "failed")
    finally:
        env.close()
    assert done.state == "succeeded", (done.error_code, seen)
    assert len(seen) == 3
    assert seen[0] == 0
    low = COMMIT_STEP_S - TIMER_SLACK_S
    assert all(low <= s < COMMIT_CAP_S for s in seen[1:]), seen  # one step, never two


@pytest.mark.process
def test_pause_and_resume_between_busy_runs_adds_and_resets_nothing__STO_347(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run 1 ends busy; run 2 is paused by its handler; the job stays paused a while and is
    resumed; run 3 sees the same `busy_s` as run 2 and its busy requeue reaches the cap."""
    seen: list[float] = []

    def pause_in_run_2(ctx: JobContext, run: int) -> None:
        if run == 2:
            ctx.queue.set_control(ctx.job.job_id, "pause")
            raise JobStopped("pause")

    steps = WorkerSteps(monkeypatch)
    job = env.queue.enqueue("busy", {}, "free")
    with worker(env, {"busy": busy_runs(seen, before=pause_in_run_2)}):
        paused = wait_state(env, job.job_id, "paused")
        assert paused.busy_s == seen[1]  # the pause added nothing
        # Time paused does not count: the job stays paused through a pass of the loop (an
        # exact equality, so any time added, per pass or by the clock, would show).
        steps.wait(1)
        assert env.job(job.job_id).busy_s == seen[1]
        env.queue.resume(job.job_id)
        done = wait_state(env, job.job_id, "failed")
    assert len(seen) == 3, seen
    assert seen[0] == 0 and STEP_S - TIMER_SLACK_S <= seen[1] < MAX_BUSY_S
    assert seen[2] == seen[1]  # neither reset nor grown by the pause and resume
    assert done.error_code == "STO_DB_BUSY" and done.busy_s >= MAX_BUSY_S


@pytest.mark.process
def test_pending_control_wins_at_the_capping_requeue__STO_347__STO_164(env: Env) -> None:
    """Run 2's busy requeue would reach the cap; a cancel requested during run 2 wins. (Both
    controls at the capping write itself: the queue test below.)"""
    seen: list[float] = []

    def request(ctx: JobContext, run: int) -> None:
        if run == 2:
            ctx.queue.set_control(ctx.job.job_id, "cancel")

    job = env.queue.enqueue("busy", {}, "free")
    with worker(env, {"busy": busy_runs(seen, before=request)}):
        done = wait_state(env, job.job_id, "cancelled", "paused", "failed")
    assert len(seen) == 2 and STEP_S - TIMER_SLACK_S <= seen[1] < MAX_BUSY_S, seen
    assert done.state == "cancelled"
    assert done.error_code is None


# --- the queue's fenced write (deterministic busy seconds) ----------------------------------


@pytest.fixture
def allow_all_leases() -> Iterator[None]:
    """A verifier that accepts every token, so only the SQL fence decides."""
    set_lease_verifier(lambda token: True)
    yield
    set_lease_verifier(None)


@pytest.fixture
def held(env: Env, allow_all_leases: None) -> LeaseToken:
    token = LeaseToken(env.record.corpus_uid, "wk_test", 1)
    env.queue.requeue_orphaned(token)  # acquire step 6: the fence at generation 1
    return token


def _claim(env: Env, token: LeaseToken, job_id: str) -> None:
    claimed = env.queue.claim_next(token)
    assert claimed is not None and claimed.job_id == job_id


def test_busy_requeue_adds_and_fails_at_the_cap__STO_347(env: Env, held: LeaseToken) -> None:
    job = env.queue.enqueue("k", {}, "free")
    _claim(env, held, job.job_id)
    env.queue.checkpoint(held, job.job_id, "u1", {}, lambda txn: None)
    env.queue.requeue(held, job.job_id, not_before=None, busy_s=1.25, max_busy_s=CAP)
    queued = env.job(job.job_id)
    assert (queued.state, queued.busy_s) == ("queued", 1.25)
    _claim(env, held, job.job_id)
    assert env.job(job.job_id).busy_s == 1.25  # a claim leaves it
    env.queue.requeue(held, job.job_id, busy_s=0.5, max_busy_s=CAP)
    queued = env.job(job.job_id)
    assert (queued.state, queued.busy_s) == ("queued", 1.75)  # still below
    _claim(env, held, job.job_id)
    env.queue.requeue(held, job.job_id, busy_s=0.25, max_busy_s=CAP)  # reaches 2 exactly
    failed = env.job(job.job_id)
    assert (failed.state, failed.error_code, failed.busy_s) == ("failed", "STO_DB_BUSY", 2.0)
    assert failed.finished_at is not None and failed.control == "none"
    message = env.error_message(job.job_id) or ""
    assert "2 s" in message
    assert "write lock" in message  # the STO_DB_BUSY hint; a failed job is final (spec 13)
    assert env.has_report(job.job_id)
    assert env.checkpoints(job.job_id) == {"u1"}
    assert env.dead_letters() == 0


def test_only_a_committed_unit_resets_busy_seconds__STO_347(env: Env, held: LeaseToken) -> None:
    """A committed unit sets `busy_s` to 0; a unit already done commits nothing and leaves it;
    preemption or release (a requeue without busy seconds), a pause and its resume, a crash
    recovery and the open-failure requeue leave it."""
    job = env.queue.enqueue("k", {}, "free")
    _claim(env, held, job.job_id)
    env.queue.requeue(held, job.job_id, busy_s=1.5, max_busy_s=CAP)

    def busy() -> float:
        return env.job(job.job_id).busy_s

    _claim(env, held, job.job_id)
    env.queue.requeue(held, job.job_id)  # preemption or release
    assert busy() == 1.5
    _claim(env, held, job.job_id)
    env.queue.set_control(job.job_id, "pause")
    env.queue.finish(held, job.job_id, "paused", result=None, report={})
    assert busy() == 1.5
    env.queue.resume(job.job_id)
    assert busy() == 1.5
    _claim(env, held, job.job_id)
    env.queue.finish(held, job.job_id, "paused", result=None, report={}, pause_reason="disk")
    assert busy() == 1.5  # a disk pause (STO-288)
    env.queue.resume(job.job_id)
    _claim(env, held, job.job_id)
    token_2 = LeaseToken(env.record.corpus_uid, "wk_test", 2)
    assert env.queue.requeue_orphaned(token_2) == [job.job_id]  # crash recovery
    assert busy() == 1.5
    _claim(env, token_2, job.job_id)
    assert env.queue.requeue_after_open_failure(token_2, job.job_id, message="m") == "queued"
    assert busy() == 1.5
    _claim(env, token_2, job.job_id)
    env.queue.checkpoint(token_2, job.job_id, "u1", {}, lambda txn: None)
    assert busy() == 0
    env.queue.requeue(token_2, job.job_id, busy_s=1.0, max_busy_s=CAP)
    _claim(env, token_2, job.job_id)
    env.queue.checkpoint(token_2, job.job_id, "u1", {}, lambda txn: None)  # already done
    assert busy() == 1.0


@pytest.mark.parametrize("control", ["cancel", "pause"])
def test_pending_control_wins_at_the_capping_write__STO_347__STO_164(
    env: Env, held: LeaseToken, control: str
) -> None:
    job = env.queue.enqueue("k", {}, "free")
    _claim(env, held, job.job_id)
    env.queue.requeue(held, job.job_id, busy_s=1.5, max_busy_s=CAP)
    _claim(env, held, job.job_id)
    env.queue.set_control(job.job_id, control)  # type: ignore[arg-type]
    env.queue.requeue(held, job.job_id, busy_s=1.0, max_busy_s=CAP)
    after = env.job(job.job_id)
    assert after.state == ("cancelled" if control == "cancel" else "paused")
    assert after.error_code is None
    assert after.busy_s == 1.5  # the control's write adds nothing
    assert after.not_before is None


def test_busy_requeue_is_fenced__STO_347__STO_197(env: Env, held: LeaseToken) -> None:
    """A holder that was taken over cannot fail the job by its busy requeue."""
    from retrellysrag.storage.jobs import LeaseLost

    job = env.queue.enqueue("k", {}, "free")
    _claim(env, held, job.job_id)
    env.queue.requeue(held, job.job_id, busy_s=1.5, max_busy_s=CAP)
    _claim(env, held, job.job_id)
    successor = LeaseToken(env.record.corpus_uid, "wk_other", 2)
    env.queue.requeue_orphaned(successor)
    with pytest.raises(LeaseLost):
        env.queue.requeue(held, job.job_id, busy_s=5.0, max_busy_s=CAP)
    after = env.job(job.job_id)
    assert (after.state, after.busy_s) == ("queued", 1.5)


# --- schema and key ---------------------------------------------------------------------------


def test_jobs_busy_s_column__STO_347(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        info = {str(r[1]): r for r in conn.execute("PRAGMA table_info(jobs)")}
        assert info["busy_s"][2].upper() == "REAL"
        assert info["busy_s"][3] == 1  # NOT NULL
        assert info["busy_s"][4] == "0"
        conn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, created_at)"
            " VALUES ('job_x', 'k', 'free', '2026-12-05T00:00:00.000Z')"
        )
        assert conn.execute("SELECT busy_s FROM jobs").fetchone()[0] == 0
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE jobs SET busy_s = NULL")
    finally:
        conn.close()


def test_max_busy_s_key_at_least_one__STO_347(data_home: Path) -> None:
    """The key refuses 0 and takes 1 (its default and the rest of its row are the config
    registry's own tests, from spec 12's table)."""
    from retrellysrag.config.registry import default_registry
    from retrellysrag.model.errors import RagError

    registry = default_registry()
    assert registry.validate("data.worker.max_busy_s", 1, "user") == 1
    with pytest.raises(RagError) as exc:
        registry.validate("data.worker.max_busy_s", 0, "user")
    assert exc.value.code == "CFG_VALUE_INVALID"


# --- review R12: the run time counts, the cap is read once, the report has timings ---------


def _report(env: Env, job_id: str) -> dict:
    import json

    rows = env.rows("SELECT report_json FROM run_reports WHERE job_id = ?", (job_id,))
    assert rows, f"no run report for {job_id}"
    return json.loads(rows[0][0])


RUN_WORK_S = 0.3  # how long the run of the R12-F1 test works before `STO_DB_BUSY`


@pytest.mark.process
def test_busy_seconds_add_the_run_and_the_hold__STO_347(data_home: Path) -> None:
    """R12-F1: a run that works `RUN_WORK_S` before `STO_DB_BUSY` adds the run and the hold
    (one tick plus the run): the next run sees at least `tick + 2 * RUN_WORK_S`. Counting
    only the hold gives about `tick + RUN_WORK_S`, only the tick about `tick`."""
    big = Env(data_home, data__worker__max_busy_s=100)
    seen: list[float] = []

    def handler(ctx: JobContext) -> JobOutcome:
        seen.append(ctx.job.busy_s)
        if len(seen) == 2:
            return JobOutcome("succeeded", {"ok": True}, {})
        threading.Event().wait(RUN_WORK_S)  # the run's own work, a duration
        raise storage_error("STO_DB_BUSY")

    try:
        job = big.queue.enqueue("busy", {}, "free")
        with worker(big, {"busy": handler}):
            done = wait_state(big, job.job_id, "succeeded", "failed")
        assert done.state == "succeeded", (done.error_code, seen)
        assert seen[0] == 0
        # Lower bound: tick + run + run (as hold). Upper bound: up to 1 s of overhead per run
        # on a slow runner, counted twice.
        low = TICK_S + 2 * RUN_WORK_S - TIMER_SLACK_S
        assert low <= seen[1] < TICK_S + 2 * (RUN_WORK_S + 1.0), seen
    finally:
        big.close()


@pytest.mark.process
def test_cap_is_read_when_the_loop_starts__STO_347(env: Env) -> None:
    """R12-F2: the cap (1) is raised to 100 in the user config during run 1; the loop keeps
    the cap it read at its start, so a busy requeue fails the job before run 3: after run 2,
    or after run 1 when that run alone reaches the cap (a loaded runner, CI run 48482078613).
    With the new cap the job would reach run 3 and succeed (the mutant that reads the cap at
    each requeue fails here, with or without a slow first run)."""
    seen: list[float] = []

    def handler(ctx: JobContext) -> JobOutcome:
        seen.append(ctx.job.busy_s)
        if len(seen) == 1:
            env.cfg.write_user("data.worker.max_busy_s", 100, actor="test")
            assert env.cfg.snapshot().get("data.worker.max_busy_s") == 100
        if len(seen) == 3:
            return JobOutcome("succeeded", {"ok": True}, {})
        threading.Event().wait(WORK_S)
        raise storage_error("STO_DB_BUSY")

    job = env.queue.enqueue("busy", {}, "free")
    with worker(env, {"busy": handler}):
        done = wait_state(env, job.job_id, "succeeded", "failed")
    assert done.state == "failed" and done.error_code == "STO_DB_BUSY", (done.state, seen)
    assert len(seen) in (1, 2), seen


@pytest.mark.process
@pytest.mark.parametrize("end", ["cap", "cancel"])
def test_busy_requeue_report_has_the_last_run_time__STO_347__STO_164__MST_093(
    env: Env, end: str
) -> None:
    """R12-F3: the run report written when a busy requeue ends the job carries
    `timings.run_s` of the run that ended busy, as a finished job's report does: when the cap
    fails the job (at run 2) and when a pending cancel wins (at run 1)."""
    seen: list[float] = []

    def in_the_last_run(ctx: JobContext, run: int) -> None:
        if end == "cancel":
            ctx.queue.set_control(ctx.job.job_id, "cancel")

    job = env.queue.enqueue("busy", {}, "free")
    handler = busy_runs(seen, before=in_the_last_run)
    with worker(env, {"busy": handler}):
        done = wait_state(env, job.job_id, "failed", "cancelled")
    if end == "cap":
        assert done.state == "failed" and done.error_code == "STO_DB_BUSY", (done, seen)
        assert len(seen) == 2, seen
    else:
        assert done.state == "cancelled" and len(seen) == 1, (done.state, seen)
    run_s = _report(env, job.job_id)["timings"].get("run_s")
    assert run_s is not None, _report(env, job.job_id)
    assert WORK_S - TIMER_SLACK_S <= run_s < WORK_S + 10


@pytest.mark.parametrize("control", ["none", "cancel"])
def test_busy_requeue_writes_the_given_report__STO_347__MST_093(
    env: Env, held: LeaseToken, control: str
) -> None:
    """The queue writes the report the worker passes, at the capping write and at a cancel."""
    job = env.queue.enqueue("k", {}, "free")
    _claim(env, held, job.job_id)
    if control == "cancel":
        env.queue.set_control(job.job_id, "cancel")
    report = {"timings": {"run_s": 0.75}}
    env.queue.requeue(held, job.job_id, busy_s=CAP, max_busy_s=CAP, report=report)
    after = env.job(job.job_id)
    assert after.state == ("cancelled" if control == "cancel" else "failed")
    assert _report(env, job.job_id)["timings"] == {"run_s": 0.75}
