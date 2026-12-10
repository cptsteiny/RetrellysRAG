"""The OS-lock retry of a holder without `worker.lock` (M1 P1 plan Task 8, choice 2).

STO-111 (SR-8, RR-4), STO-342, STO-343 (SR-23). A holder that took the lease without
`worker.lock` tries the lock at each heartbeat; once it has it, a conditional `holds_os_lock`
write records it, and the heartbeat thread only sets a due flag. The runner thread runs the
`on_os_lock` hooks (`run_due_os_lock_hooks`); `file_writes_allowed` follows their outcome.
Every path that frees `worker.lock` enters the `before_lock_release` hooks first.

C is a `WorkerLease` in this process with a stand-in `on_os_lock` hook that counts its calls
and records the thread each ran on. A stand-in runner thread calls
`run_due_os_lock_hooks(token)` every 0.2 s, as Task 21's worker does at its unit boundaries.
The timings are those of `tests/support/timing.py`. A and the other holders are
`tests.support.lease_holder` children and the lock probes are `tests/support/lease_kit.py`
children, which try `worker.lock` from outside; the kit's environment resumes and stops every
child's tree in the fixture's `finally`. A negative check counts heartbeats or the probe's
failed tries, not seconds (I1 plan choice 5). The module functions are reached as
`lease_module.<name>`, so on the M0 lease each test fails on its own.
"""

from __future__ import annotations

import errno
import logging
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import psutil
import pytest

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import AcquireResult, WorkerLease
from retrellysrag.storage.oslock import lock_for
from retrellysrag.storage.sqlite import storage_error
from retrellysrag.storage.worker import JobContext, JobHandler, JobOutcome, WorkerExit, run_worker
from tests.support import lease_kit, timing
from tests.support.lease_kit import PROBE_POLL_S, WAIT_S, LeaseEnv, lease_env
from tests.support.lease_kit import insert_source as _insert_source
from tests.support.procs import resume_tree, stop, suspend_outside_writes, wait_for, write_locked
from tests.support.store_fixtures import settings_for

LOGGER = "retrellysrag.storage.lease"
RUNNER = "test-runner"
PROBE_TRIES = 10  # [CAL] failed tries of a lock probe that show the lock stays held
# Heartbeats a lockless holder is watched for while another process holds `worker.lock`: more
# than two lapses of its own beats, one lock try each (STO-111, U3a-F1).
LOCKLESS_BEATS = 2 * timing.LAPSE_FACTOR + 1
# Failed probe tries a blocked `before_lock_release` hook must keep the lock through: at
# least two heartbeats from the hook's entry, longer than one heartbeat plus the verifier's
# re-check, so a free path that waits for its hooks with a bound and then frees the lock
# anyway fails (STO-343, U3a-F2).
HOOK_HOLD_TRIES = round(2 * timing.HEARTBEAT_S / PROBE_POLL_S)


# --- stand-ins -------------------------------------------------------------------------------


class StandInCheck:
    """A stand-in `on_os_lock` hook (Task 21 registers `vector_file_checks` here). It records
    the thread of each call and what the two module functions said at it; it can fail its
    first `fail_first` calls, block on an event, or run an action."""

    def __init__(
        self,
        *,
        fail_first: int = 0,
        error: Callable[[], BaseException] = lambda: RuntimeError("check failed"),
        block: threading.Event | None = None,
        action: Callable[[LeaseToken], None] | None = None,
    ) -> None:
        self.threads: list[str] = []
        self.seen: list[tuple[bool, bool]] = []
        self.returned = 0
        self.fail_first = fail_first
        self.error = error
        self.block = block
        self.action = action

    @property
    def calls(self) -> int:
        return len(self.threads)

    def __call__(self, token: LeaseToken) -> None:
        self.threads.append(threading.current_thread().name)
        self.seen.append(
            (lease_module.os_lock_held(token), lease_module.file_writes_allowed(token))
        )
        if self.block is not None:
            assert self.block.wait(60), "the blocked check was never let go"
        if len(self.threads) <= self.fail_first:
            raise self.error()
        if self.action is not None:
            self.action(token)
        self.returned += 1


class Runner:
    """A stand-in runner thread. It calls `run_due_os_lock_hooks(token)` every 0.2 s while
    its gate is open; on `LeaseLost` it gives the lease up, as the worker's `_lost` does."""

    def __init__(self, lease: WorkerLease, token: LeaseToken) -> None:
        self.lease = lease
        self.token = token
        self.results: list[bool] = []
        self.errors: list[BaseException] = []
        self.stop = threading.Event()
        self.gate = threading.Event()
        self.gate.set()
        self.parked = threading.Event()
        self.thread = threading.Thread(target=self._loop, name=RUNNER, daemon=True)
        self.thread.start()

    def _loop(self) -> None:
        while not self.stop.wait(0.2):
            if not self.gate.is_set():
                self.parked.set()
                continue
            try:
                self.results.append(lease_module.run_due_os_lock_hooks(self.token))
            except LeaseLost as exc:
                self.errors.append(exc)
                self.lease.release(self.token)
                return
            except BaseException as exc:  # noqa: BLE001 - the test reads it
                self.errors.append(exc)
                return

    def pause(self) -> None:
        """Close the gate and wait until the runner has seen it closed."""
        self.parked.clear()
        self.gate.clear()
        assert self.parked.wait(10), "the runner did not park"

    def go(self) -> None:
        self.gate.set()

    def close(self) -> None:
        self.stop.set()
        self.thread.join(30)


class ReleaseHook:
    """A stand-in `before_lock_release` hook (Task 18 registers the file-write lock here). It
    records, at entry, whether `os_lock_held(token)` is true and whether this process still
    holds `worker.lock`, and at exit whether it still holds it. It can block on entry and can
    raise on entry or exit."""

    def __init__(
        self,
        lock_path: Path,
        *,
        block: threading.Event | None = None,
        fail_on: str | None = None,
    ) -> None:
        self.lock_path = lock_path
        self.block = block
        self.fail_on = fail_on
        self.events: list[tuple] = []
        self.entered = threading.Event()

    def unblock(self) -> None:
        if self.block is not None:
            self.block.set()

    def __call__(self, token: LeaseToken) -> AbstractContextManager[None]:
        return self._hold(token)

    @contextmanager
    def _hold(self, token: LeaseToken) -> Iterator[None]:
        lock = lock_for(self.lock_path)
        self.events.append(("enter", lease_module.os_lock_held(token), lock.held))
        self.entered.set()
        if self.fail_on == "enter":
            raise RuntimeError("release hook failed on entry")
        if self.block is not None:
            assert self.block.wait(60), "the blocked release hook was never let go"
        try:
            yield
        finally:
            self.events.append(("exit", lock.held))
            if self.fail_on == "exit":
                raise RuntimeError("release hook failed on exit")


class Loop:
    """`run_worker` on a thread of this process (as in `tests/storage/test_worker.py`)."""

    def __init__(self, data_home: Path, kinds: Mapping[str, JobHandler]) -> None:
        self.stop = threading.Event()
        self.result: WorkerExit | None = None
        self.error: BaseException | None = None
        settings = settings_for(data_home)

        def target() -> None:
            try:
                self.result = run_worker(settings, kinds=kinds, stop=self.stop, idle_exit_s=None)
            except BaseException as exc:  # noqa: BLE001
                self.error = exc

        self.thread = threading.Thread(target=target, name="test-worker")
        self.thread.start()

    def finish(self) -> None:
        self.stop.set()
        self.thread.join(30)
        assert not self.thread.is_alive(), "the worker loop did not end"
        if self.error is not None:
            raise self.error


# --- environment -----------------------------------------------------------------------------


class Env(LeaseEnv):
    """The kit's environment, with this file's runner threads and worker loops."""

    def __init__(self, data_home: Path) -> None:
        super().__init__(data_home)
        self.runners: list[Runner] = []
        self.loops: list[Loop] = []

    def runner(self, lease: WorkerLease, token: LeaseToken) -> Runner:
        runner = Runner(lease, token)
        self.runners.append(runner)
        return runner

    def loop(self, kinds: Mapping[str, JobHandler]) -> Loop:
        loop = Loop(self.data_home, kinds)
        self.loops.append(loop)
        return loop

    def close(self) -> None:
        for runner in self.runners:
            runner.close()
        for loop in self.loops:
            loop.stop.set()
        for loop in self.loops:
            loop.thread.join(30)
        super().close()


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    yield from lease_env(data_home, Env)


@pytest.fixture
def release_hooks() -> Iterator[list[ReleaseHook]]:
    """Hooks a test puts on `before_lock_release`; let go and removed before `env` closes."""
    added: list[ReleaseHook] = []
    try:
        yield added
    finally:
        hooks = getattr(lease_module, "before_lock_release", [])
        for hook in added:
            hook.unblock()
            if hook in hooks:
                hooks.remove(hook)


def _install(added: list[ReleaseHook], hook: ReleaseHook) -> ReleaseHook:
    added.append(hook)
    lease_module.before_lock_release.append(hook)
    return hook


def _both(token: LeaseToken) -> tuple[bool, bool]:
    return lease_module.os_lock_held(token), lease_module.file_writes_allowed(token)


# --- the heartbeat-time lock take ------------------------------------------------------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343(
    env: Env,
) -> None:
    """Holds the former tests of audit items :615 (the heartbeat thread runs no hook while the
    flag is due) and :670 (no hook while another process holds the lock)."""
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    runner = env.runner(c, token)

    # More than two lapses of C's own heartbeats while A, stalled, still holds the lock: each
    # beat tries the lock and fails, yet C keeps the lease, no hook runs and nothing is
    # allowed. A lease that gives up after a bounded number of failed tries fails here
    # (STO-111: a stalled owner can stay stalled for any time, U3a-F1).
    seen = {env.row()["heartbeat_at"]}
    deadline = time.monotonic() + LOCKLESS_BEATS * timing.HEARTBEAT_S + WAIT_S
    while len(seen) <= LOCKLESS_BEATS:
        assert time.monotonic() < deadline
        row = env.row()
        seen.add(row["heartbeat_at"])
        assert (row["holder_id"], row["holds_os_lock"]) == (c.holder_id, 0)
        assert hook.calls == 0
        assert lease_module.os_lock_checks_due(token) is False
        assert _both(token) == (False, False)
        assert c.lost(token) is False
        time.sleep(0.2)
    assert runner.results and not any(runner.results) and not runner.errors

    runner.pause()  # so the due flag can be seen before the runner clears it
    env.late_take(a)
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=WAIT_S, what="the due flag")
    # Three heartbeats with the flag due and no runner call: the heartbeat thread runs no hook.
    seen = {env.row()["heartbeat_at"]}
    deadline = time.monotonic() + 3 * timing.HEARTBEAT_S + WAIT_S
    while len(seen) <= 3:
        assert time.monotonic() < deadline
        seen.add(env.row()["heartbeat_at"])
        assert hook.calls == 0
        assert lease_module.os_lock_checks_due(token) is True
        assert _both(token) == (True, False)
        time.sleep(0.2)
    runner.go()
    wait_for(lambda: hook.calls == 1, timeout=WAIT_S, what="the hook's call")
    wait_for(lambda: lease_module.file_writes_allowed(token), timeout=5, what="writes allowed")
    assert hook.threads == [RUNNER]  # on the runner thread, never the heartbeat thread
    assert hook.seen == [(True, False)]  # the lock was held; writes not yet allowed
    assert lease_module.os_lock_checks_due(token) is False
    assert _both(token) == (True, True)
    assert lock_for(env.lock_path).held is True

    probe = env.probe()
    env.wait_beats(3)
    assert hook.calls == 1  # three more heartbeats run it no more
    probe.never_takes(PROBE_TRIES)  # nobody else can take the lock
    runner.close()
    c.release(token)
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the freed lock")
    row = env.row()
    assert row["holder_id"] is None and row["holds_os_lock"] == 0
    assert _both(token) == (False, False)
    assert lease_module.os_lock_checks_due(token) is False


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_released_row_takeover_also_retries_the_lock__STO_342__STO_343(env: Env) -> None:
    a = env.stalled_owner()
    b = env.child()
    assert b.ask("acquire_wait 25")["state"] == "acquired"  # step 5, no lock
    assert b.ask("release")["ok"] is True  # B exits cleanly
    stop(b.proc)
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)  # the STO-342 path, once released_at is older than lapse_s
    assert token.generation == 3
    runner = env.runner(c, token)
    env.wait_beats(2)
    assert hook.calls == 0 and _both(token) == (False, False)

    runner.pause()
    a.resume()  # A finds the lease taken and gives the lock up (STO-195)
    assert a.wait_until("locked?", "locked", False)["locked"] is False
    wait_for(lambda: env.row()["holds_os_lock"] == 1, timeout=WAIT_S, what="holds_os_lock = 1")
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=WAIT_S, what="the due flag")
    assert hook.calls == 0
    runner.go()
    wait_for(lambda: hook.calls == 1, timeout=WAIT_S, what="the hook's call")
    wait_for(lambda: lease_module.file_writes_allowed(token), timeout=5, what="writes allowed")
    assert hook.threads == [RUNNER]
    env.wait_beats(2)
    assert hook.calls == 1
    row = env.row()
    assert (row["holder_id"], row["generation"], row["holds_os_lock"]) == (c.holder_id, 3, 1)


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111__STO_342(
    env: Env, release_hooks: list[ReleaseHook], monkeypatch: pytest.MonkeyPatch
) -> None:
    """SR-8: the `holds_os_lock` write is conditional on this holder and generation. The flag
    write that finds the lease taken changes no row, sets no due flag and runs no hook, and the
    lock just taken is freed through `before_lock_release` (holds the former test of audit
    item :807, whose row moved before the stalled owner died)."""
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    held = c._held[env.uid]  # the test reads the hold's due flag at the end
    real = c._mark_holds_os_lock
    moved: list[dict] = []

    def successor_first(t: LeaseToken) -> int:
        # The seam between the lock take and the flag write: D takes the lease (step 5,
        # without the lock) before C's write runs.
        env.move_row("wk_successor_d", token.generation + 5, holds_os_lock=0)
        moved.append(env.row())
        return real(t)

    monkeypatch.setattr(c, "_mark_holds_os_lock", successor_first)
    release = _install(release_hooks, ReleaseHook(env.lock_path))
    a.kill()  # C's next heartbeat takes the lock; the seam then moves the row
    wait_for(lambda: c.lost(token), timeout=WAIT_S, what="C's lease lost")
    assert moved, "the flag write was never tried"
    probe = env.probe()
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the freed lock")
    d_row = env.row()
    assert (d_row["holder_id"], d_row["generation"]) == ("wk_successor_d", token.generation + 5)
    assert d_row == moved[0]  # as D wrote it, holds_os_lock 0: C's late write changed no row
    assert release.events == [("enter", False, True), ("exit", False)]  # the lock went this way
    assert held.checks_due is False  # the due flag was never set
    assert hook.calls == 0
    assert _both(token) == (False, False)


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_holder_with_the_lock_runs_os_lock_hooks_once_at_acquire__STO_343(env: Env) -> None:
    order: list[tuple] = []
    c = env.lease()
    c.on_acquire.append(lambda t: order.append(("on_acquire", threading.current_thread().name)))

    def check(t: LeaseToken) -> None:
        order.append(
            (
                "on_os_lock",
                threading.current_thread().name,
                lease_module.os_lock_checks_due(t),
                *_both(t),
            )
        )

    c.on_os_lock.append(check)
    here = threading.current_thread().name
    token = env.acquire(c)  # step 3: the lock is free
    assert order == [("on_acquire", here), ("on_os_lock", here, True, True, False)]
    assert env.row()["holds_os_lock"] == 1
    assert _both(token) == (True, True)
    assert lease_module.os_lock_checks_due(token) is False
    assert lease_module.run_due_os_lock_hooks(token) is True  # nothing is due
    env.wait_beats(3)
    assert len(order) == 2  # three heartbeats later the hook has still run once


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_file_write_functions_follow_the_hook_outcome__STO_343(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    """After a heartbeat-time take the hook fails on its first run; and a token of another
    holder or generation gives False for both functions. (The former scenarios (a) and (e);
    (b) to (d) are the two tests below, split so a failure is local and xdist spreads them.)"""
    caplog.set_level(logging.WARNING, logger=LOGGER)
    a = env.stalled_owner()
    hook = StandInCheck(fail_first=1)
    c = env.lease(hook)
    token = env.take_over(c)
    env.late_take(a)
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=WAIT_S, what="the due flag")
    assert lease_module.run_due_os_lock_hooks(token) is False
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.name == LOGGER and r.levelno == logging.WARNING and "StandInCheck" in r.getMessage()
    ]
    assert len(warnings) == 1 and env.uid in warnings[0]
    assert _both(token) == (True, False)
    assert lease_module.os_lock_checks_due(token) is True
    assert c.lost(token) is False and env.row()["holder_id"] == c.holder_id
    assert lease_module.run_due_os_lock_hooks(token) is True  # the whole list again
    assert hook.calls == 2 and hook.returned == 1
    assert _both(token) == (True, True)
    assert lease_module.os_lock_checks_due(token) is False
    # A token of another holder or of an older generation gives False for both.
    for other in (
        LeaseToken(env.uid, "wk_other", token.generation),
        LeaseToken(env.uid, c.holder_id, token.generation - 1),
        LeaseToken("another-corpus", c.holder_id, token.generation),
    ):
        assert _both(other) == (False, False)
        assert lease_module.run_due_os_lock_hooks(other) is False
    c.release(token)
    assert _both(token) == (False, False)


@pytest.mark.process
@pytest.mark.timeout(60)
def test_hook_failure_at_a_step_3_acquire__STO_343__STO_195(env: Env) -> None:
    """A hook that fails at a step-3 acquire keeps the lease and is retried by the runner. One
    that raises `LeaseLost` there gives the lease up, and the acquire answers `held_elsewhere`,
    as a `LeaseLost` of step 6 does (STO-195, R5-F1); the same for an `on_acquire` hook.
    `LeaseLost` never leaves `try_acquire`. (The former scenarios (b) and (c).)"""
    c = env.lease()
    hook_b = StandInCheck(fail_first=1)
    c.on_os_lock[:] = [hook_b]
    token_b = env.acquire(c)
    row = env.row()
    assert (row["holder_id"], row["holds_os_lock"]) == (c.holder_id, 1)
    assert lock_for(env.lock_path).held is True
    assert hook_b.calls == 1 and _both(token_b) == (True, False)
    assert lease_module.os_lock_checks_due(token_b) is True
    assert lease_module.run_due_os_lock_hooks(token_b) is True
    assert hook_b.calls == 2 and _both(token_b) == (True, True)
    c.release(token_b)

    for hooks in (c.on_os_lock, c.on_acquire):
        hooks[:] = [StandInCheck(fail_first=1, error=lambda: LeaseLost("fenced"))]
        assert c.try_acquire(env.uid) == AcquireResult("held_elsewhere", None)
        row = env.row()
        assert row["holder_id"] is None and row["holds_os_lock"] == 0
        assert lock_for(env.lock_path).held is False
        assert c._held.get(env.uid) is None
        hooks[:] = []


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_hook_whose_fenced_write_is_refused_gives_the_lease_up__STO_343__STO_195(
    env: Env,
) -> None:
    """A hook run by the runner after a heartbeat-time take, whose fenced write is refused:
    the runner sees `LeaseLost`, the lock is freed and the lease found lost. (The former
    scenario (d).)"""
    store = env.store()
    a = env.stalled_owner()

    def fenced_write(t: LeaseToken) -> None:
        # On the runner thread: a store of its own (a connection belongs to its thread).
        with SqliteCorpusStore.open(env.record, "write", env.cfg) as own:
            _insert_source(own, t, env.uid, f"check-{t.generation}")

    hook_d = StandInCheck(action=fenced_write)
    c = env.lease(hook_d)
    token_d = env.take_over(c)
    runner = env.runner(c, token_d)
    runner.pause()
    env.late_take(a)
    wait_for(lambda: lease_module.os_lock_checks_due(token_d), timeout=WAIT_S, what="the flag")
    env.raise_fence(store)  # a successor's raise: the hook's write is refused
    runner.go()
    wait_for(lambda: bool(runner.errors), timeout=WAIT_S, what="the runner's error")
    assert isinstance(runner.errors[0], LeaseLost)
    assert hook_d.calls == 1 and hook_d.returned == 0
    wait_for(lambda: not lock_for(env.lock_path).held, timeout=WAIT_S, what="the lock freed")
    probe = env.probe()
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the freed lock")
    assert c.lost(token_d) is True
    assert _both(token_d) == (False, False)  # a lease found lost
    assert lease_module.run_due_os_lock_hooks(token_d) is False


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While the runner's hook blocks, the heartbeat keeps its interval for more than a lapse:
    four beats are counted from the row, the lease stays held and writes stay disallowed. The
    heartbeat thread's own beats bound the interval: the mean wait from the end of one beat to
    the start of the next is under 1.5 heartbeats [CAL], so a heartbeat at twice its interval
    fails, and a beat's slow registry write on a loaded runner is not counted in it."""
    a = env.stalled_owner()
    gate = threading.Event()
    hook = StandInCheck(block=gate)
    c = env.lease(hook)
    # The heartbeat thread's beats of lease C (start, end), on the monotonic clock.
    spans: list[tuple[float, float]] = []
    real_beat = WorkerLease._beat

    def spy_beat(self: WorkerLease, held):  # type: ignore[no-untyped-def]
        if self is not c or not threading.current_thread().name.startswith("lease-heartbeat"):
            return real_beat(self, held)
        start = time.monotonic()
        try:
            return real_beat(self, held)
        finally:
            spans.append((start, time.monotonic()))

    monkeypatch.setattr(WorkerLease, "_beat", spy_beat)
    token = env.take_over(c)
    env.late_take(a)
    env.runner(c, token)
    wait_for(lambda: hook.calls == 1, timeout=WAIT_S, what="the slow hook to start")
    hook_started = time.monotonic()
    beats = [env.row()["heartbeat_at"]]
    deadline = time.monotonic() + 4 * timing.HEARTBEAT_S + WAIT_S
    while len(beats) <= 4:  # beats written while the hook runs
        assert time.monotonic() < deadline, beats
        beat = env.row()["heartbeat_at"]
        if beat != beats[-1]:
            beats.append(beat)
        assert c.lost(token) is False
        assert lease_module.file_writes_allowed(token) is False
        time.sleep(0.1)
    # Five beats of the heartbeat thread since the hook started (four waits), the hook still
    # blocked; the row's changes above may include a renewal by this thread (STO-198).
    wait_for(
        lambda: sum(1 for s in spans if s[0] >= hook_started) >= 5,
        timeout=5 * timing.HEARTBEAT_S + WAIT_S,
        what="five heartbeats while the hook runs",
    )
    assert hook.calls == 1 and hook.returned == 0  # the hook ran all along
    during = [s for s in spans if s[0] >= hook_started][:5]
    waits = [b[0] - a[1] for a, b in zip(during, during[1:], strict=False)]
    assert sum(waits) / len(waits) < 1.5 * timing.HEARTBEAT_S, (waits, beats)
    assert env.row()["holder_id"] == c.holder_id
    gate.set()
    wait_for(lambda: lease_module.file_writes_allowed(token), timeout=WAIT_S, what="writes allowed")
    assert hook.threads == [RUNNER]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
@pytest.mark.parametrize(
    "failure",
    [
        lambda: make_error("STO_DB_BUSY"),
        lambda: make_error("STO_REGISTRY_READONLY"),
        lambda: sqlite3.OperationalError("disk I/O error"),
    ],
    ids=["busy", "readonly", "sqlite"],
)
def test_flag_write_failure_frees_the_lock_and_retries__STO_111(
    env: Env,
    release_hooks: list[ReleaseHook],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: Callable[[], BaseException],
) -> None:
    """The heartbeat's `holds_os_lock` write fails: the lock just taken is freed again (the
    row and the lock agree), the lease is kept, and the next heartbeat tries again."""
    caplog.set_level(logging.WARNING, logger=LOGGER)
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    real = c._mark_holds_os_lock
    calls: list[tuple[bool, int]] = []  # (this process holds worker.lock, row's holds_os_lock)

    def fail_first(t: LeaseToken) -> int:
        calls.append((lock_for(env.lock_path).held, env.row()["holds_os_lock"]))
        if len(calls) == 1:
            raise failure()
        return real(t)

    monkeypatch.setattr(c, "_mark_holds_os_lock", fail_first)
    freed = _install(release_hooks, ReleaseHook(env.lock_path))
    env.late_take(a)
    assert calls == [(True, 0), (True, 0)]  # taken, refused, freed, taken again a beat later
    assert freed.events == [("enter", False, True), ("exit", False)]  # freed through the path
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=WAIT_S, what="the due flag")
    assert c.lost(token) is False and env.row()["holder_id"] == c.holder_id
    failed = [r.getMessage() for r in caplog.records if "flag write failed" in r.getMessage()]
    assert len(failed) == 1 and env.uid in failed[0]
    assert hook.calls == 0
    assert lease_module.run_due_os_lock_hooks(token) is True


@pytest.mark.process
@pytest.mark.timeout(60)
def test_os_lock_hook_corrupt_database_is_raised__STO_343(env: Env) -> None:
    """`STO_DB_CORRUPT` from an `on_os_lock` hook is not a check failure: at a step-3 acquire
    the lease is given back and the error raised (as for `on_acquire`); from a runner call it
    is raised to the runner, which halts the corpus (STO-288), and the flag stays set."""
    c = env.lease()
    c.on_os_lock.append(StandInCheck(fail_first=1, error=lambda: storage_error("STO_DB_CORRUPT")))
    with pytest.raises(RagError) as info:
        c.try_acquire(env.uid)
    assert info.value.code == "STO_DB_CORRUPT"
    row = env.row()
    assert row["holder_id"] is None and row["holds_os_lock"] == 0
    assert lock_for(env.lock_path).held is False

    hook = StandInCheck(
        fail_first=2,
        error=lambda: (
            RuntimeError("check failed") if hook.calls == 1 else storage_error("STO_DB_CORRUPT")
        ),
    )
    c.on_os_lock[:] = [hook]
    token = env.acquire(c)  # the first run fails as an ordinary check: the lease is kept
    assert lease_module.os_lock_checks_due(token) is True
    with pytest.raises(RagError) as info:
        lease_module.run_due_os_lock_hooks(token)
    assert info.value.code == "STO_DB_CORRUPT"
    assert lease_module.os_lock_checks_due(token) is True
    assert _both(token) == (True, False)


# --- every path that frees worker.lock (SR-23) -----------------------------------------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343(
    env: Env, release_hooks: list[ReleaseHook]
) -> None:
    """The heartbeat finds the row taken and gives the lease up (`_drop`): the hold is marked,
    the hook entered with the lock still held, and the lock freed only once the hook exits.
    (The former scenario (1); (2) to (4) are the three tests below.)"""
    c = env.lease()
    token = env.acquire(c)
    probe = env.probe()
    probe.never_takes(3)  # it has started and waits for the lock C holds
    gate = threading.Event()
    hook = _install(release_hooks, ReleaseHook(env.lock_path, block=gate))
    env.move_row("wk_successor", token.generation + 1)
    wait_for(hook.entered.is_set, timeout=WAIT_S, what="the hook entered")
    assert lease_module.os_lock_held(token) is False  # marked before the hook
    assert hook.events == [("enter", False, True)]
    probe.never_takes(HOOK_HOLD_TRIES)
    assert lock_for(env.lock_path).held is True
    gate.set()
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the lock")
    wait_for(lambda: len(hook.events) == 2, timeout=5, what="the hook's exit")
    assert hook.events[1] == ("exit", False)
    assert c.lost(token) is True


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_release_holds_the_lock_until_the_hook_exits__STO_343(
    env: Env, release_hooks: list[ReleaseHook]
) -> None:
    """The same through `release()`, on a helper thread, since the hook blocks it. (The former
    scenario (2).)"""
    c = env.lease()
    gate = threading.Event()
    hook = _install(release_hooks, ReleaseHook(env.lock_path, block=gate))
    token = env.acquire(c)
    probe = env.probe()
    probe.never_takes(3)
    releaser = threading.Thread(target=c.release, args=(token,), name="test-release")
    releaser.start()
    try:
        wait_for(hook.entered.is_set, timeout=WAIT_S, what="the hook entered")
        assert lease_module.os_lock_held(token) is False
        assert hook.events == [("enter", False, True)]
        probe.never_takes(HOOK_HOLD_TRIES)
    finally:
        gate.set()
        releaser.join(WAIT_S)
    assert not releaser.is_alive()
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the lock")
    assert hook.events[1] == ("exit", False)
    row = env.row()
    assert row["holder_id"] is None and row["released_at"] is not None


@pytest.mark.process
@pytest.mark.timeout(120)
@pytest.mark.parametrize("fail_on", ["enter", "exit"])
def test_failing_release_hook_still_frees_the_lock__STO_343(
    env: Env,
    release_hooks: list[ReleaseHook],
    caplog: pytest.LogCaptureFixture,
    fail_on: str,
) -> None:
    """A hook that raises on entry, or on exit: one warning names it; the lock is freed. (The
    former scenario (3).)"""
    caplog.set_level(logging.WARNING, logger=LOGGER)
    c = env.lease()
    _install(release_hooks, ReleaseHook(env.lock_path, fail_on=fail_on))
    token = env.acquire(c)
    probe = env.probe()
    probe.never_takes(3)
    c.release(token)
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.name == LOGGER and r.levelno == logging.WARNING and "ReleaseHook" in r.getMessage()
    ]
    assert len(warnings) == 1 and env.uid in warnings[0], warnings
    assert lock_for(env.lock_path).held is False
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the lock")


@pytest.mark.process
@pytest.mark.timeout(120)
def test_halt_and_fenced_give_up_go_through_the_release_hooks__STO_343(
    env: Env, release_hooks: list[ReleaseHook]
) -> None:
    """The give-up after STO_DB_CORRUPT (the worker's `_halt`), and the give-up of a lost
    lease found by a fenced write: mark, hook entered, lock freed, hook exited. (The former
    scenario (4).)"""
    c = env.lease()
    halt = _install(release_hooks, ReleaseHook(env.lock_path))
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    started: list[str] = []

    def corrupt(ctx: JobContext) -> JobOutcome:
        started.append(ctx.job.job_id)
        raise storage_error("STO_DB_CORRUPT")

    job = queue.enqueue("corrupt", {}, "free")
    worker = env.loop({"corrupt": corrupt})
    wait_for(lambda: len(halt.events) >= 2, timeout=WAIT_S, what="the halt's release")
    assert started == [job.job_id]
    assert halt.events == [("enter", False, True), ("exit", False)]
    worker.finish()
    lease_module.before_lock_release.remove(halt)

    fenced = _install(release_hooks, ReleaseHook(env.lock_path))
    token = env.acquire(c)
    env.raise_fence(store)
    with pytest.raises(LeaseLost):
        _insert_source(store, token, env.uid, "after-the-raise")
    wait_for(lambda: len(fenced.events) >= 2, timeout=WAIT_S, what="the give-up's release")
    assert fenced.events == [("enter", False, True), ("exit", False)]
    assert lock_for(env.lock_path).held is False
    assert c.lost(token) is True


# --- fix batch FB-6 (review R5) --------------------------------------------------------------


@pytest.mark.process
@pytest.mark.timeout(150)
@pytest.mark.parametrize("hooks", ["on_os_lock", "on_acquire"])
def test_lease_lost_from_an_acquire_hook_keeps_the_worker_running__STO_195(
    env: Env, monkeypatch: pytest.MonkeyPatch, hooks: str
) -> None:
    """R5-F1: an `on_os_lock` hook at a step-3 acquire (Task 21's `vector_file_checks`) or an
    `on_acquire` hook meets a successor's fence. The lease is given up and `try_acquire`
    answers `held_elsewhere`, so `run_worker` keeps running and serves the corpus at a later
    acquire."""
    fenced = StandInCheck(fail_first=1, error=lambda: LeaseLost("fenced during the hook"))
    real_init = WorkerLease.__init__

    def with_hook(self: WorkerLease, *args: object, **kwargs: object) -> None:
        real_init(self, *args, **kwargs)  # type: ignore[arg-type]
        getattr(self, hooks).append(fenced)

    monkeypatch.setattr(WorkerLease, "__init__", with_hook)
    store = env.store()
    ran: list[str] = []

    def record(ctx: JobContext) -> JobOutcome:
        ran.append(ctx.job.job_id)
        return JobOutcome("succeeded", {}, {})

    job = SqliteJobQueue(store, env.cfg).enqueue("record", {}, "free")
    worker = env.loop({"record": record})
    wait_for(
        lambda: bool(ran) or worker.error is not None or not worker.thread.is_alive(),
        timeout=60,
        what="the job run, or the worker loop ended",
    )
    assert worker.error is None, repr(worker.error)
    assert worker.thread.is_alive()
    assert ran == [job.job_id]  # served at the acquire after the one whose hook was fenced
    assert fenced.calls == 2 and fenced.returned == 1
    worker.finish()
    assert worker.result is not None and worker.result.reason == "stopped"


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_lock_try_error_keeps_the_heartbeat_and_retries__STO_111(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """R5-F2: `worker.lock`'s try at a heartbeat raises `OSError` (`EMFILE` under a low
    open-file limit). The heartbeat loop logs it at warning and keeps beating; the next beat
    tries again, and takes the lock once it is free."""
    caplog.set_level(logging.WARNING, logger=LOGGER)
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    held = c._held[env.uid]
    lock = lock_for(env.lock_path)
    real = lock.try_acquire
    tries: list[float] = []
    failing = threading.Event()
    failing.set()

    def emfile() -> bool:
        tries.append(time.monotonic())
        if failing.is_set():
            raise OSError(errno.EMFILE, "Too many open files")
        return real()

    monkeypatch.setattr(lock, "try_acquire", emfile)
    wait_for(lambda: len(tries) >= 3, timeout=20, what="three lock tries, one per heartbeat")
    assert held.thread is not None and held.thread.is_alive()
    env.wait_beats(2)  # the heartbeat keeps its interval
    assert c.lost(token) is False and env.row()["holder_id"] == c.holder_id
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.name == LOGGER and r.levelno == logging.WARNING and "lock try failed" in r.getMessage()
    ]
    assert warnings and env.uid in warnings[0] and "OSError" in warnings[0]
    assert lock.held is False and _both(token) == (False, False)

    failing.clear()
    env.late_take(a)  # a later beat takes the lock and records it
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=WAIT_S, what="the due flag")
    assert lease_module.run_due_os_lock_hooks(token) is True
    assert hook.calls == 1 and _both(token) == (True, True)


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_lock_error_after_the_take_frees_the_lock_and_retries__STO_111(
    env: Env,
    release_hooks: list[ReleaseHook],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """R5-F2: an `OSError` after the heartbeat took the lock (here the free after a failed flag
    write fails once) never ends the heartbeat: the lock just taken is freed again through
    `before_lock_release`, and the next beat takes it and records it."""
    caplog.set_level(logging.WARNING, logger=LOGGER)
    a = env.stalled_owner()
    c = env.lease(StandInCheck())
    token = env.take_over(c)
    held = c._held[env.uid]
    real_flag = c._mark_holds_os_lock
    flags: list[int] = []

    def busy_first(t: LeaseToken) -> int:
        flags.append(env.row()["holds_os_lock"])
        if len(flags) == 1:
            raise make_error("STO_DB_BUSY")
        return real_flag(t)

    lock = lock_for(env.lock_path)
    real_release = lock.release
    releases: list[bool] = []

    def fail_once() -> None:
        releases.append(lock.held)
        if len(releases) == 1:
            raise OSError(errno.EIO, "Input/output error")
        real_release()

    monkeypatch.setattr(c, "_mark_holds_os_lock", busy_first)
    monkeypatch.setattr(lock, "release", fail_once)
    freed = _install(release_hooks, ReleaseHook(env.lock_path))
    env.late_take(a)
    assert flags == [0, 0]  # refused once, then written a beat later
    assert releases == [True, True]  # the failed free, then the free that worked
    assert freed.events == [
        ("enter", False, True),
        ("exit", True),
        ("enter", False, True),
        ("exit", False),
    ]
    assert held.thread is not None and held.thread.is_alive()
    assert c.lost(token) is False and env.row()["holder_id"] == c.holder_id
    failed = [r.getMessage() for r in caplog.records if "lock try failed" in r.getMessage()]
    assert len(failed) == 1 and env.uid in failed[0]
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=WAIT_S, what="the due flag")


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_loss_found_just_after_the_flag_write_still_frees_the_lock__STO_195(
    env: Env, release_hooks: list[ReleaseHook], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5-F4: the heartbeat took the lock and `holds_os_lock = 1` is confirmed; before it lets
    the lease's mutex go, a writer thread finds the lease lost (the verifier or the fence
    handler). That thread cannot take the mutex and so gives nothing up; the heartbeat thread
    then gives the lease up itself, so an idle holder does not keep `worker.lock`."""
    a = env.stalled_owner()
    c = env.lease(StandInCheck())
    token = env.take_over(c)
    held = c._held[env.uid]
    lock = lock_for(env.lock_path)
    real_info = lease_module.log.info
    finders: list[threading.Thread] = []
    inside: list[bool] = []

    def seam(msg: str, *args: object, **kwargs: object) -> None:
        real_info(msg, *args, **kwargs)  # type: ignore[arg-type]
        if msg.startswith("os lock taken") and not finders:
            # Inside the heartbeat's mutex, after the flag write is confirmed.
            finder = threading.Thread(target=c._mark_lost, args=(held,), name="test-finder")
            finders.append(finder)
            finder.start()
            finder.join(10)
            inside.append(lock.held)  # the finder could not give the lock up

    monkeypatch.setattr(lease_module.log, "info", seam)
    freed = _install(release_hooks, ReleaseHook(env.lock_path))
    a.kill()
    wait_for(lambda: bool(inside), timeout=WAIT_S, what="the lock taken at a heartbeat")
    assert not finders[0].is_alive() and inside == [True]
    wait_for(lambda: not lock.held, timeout=5, what="worker.lock freed")
    probe = env.probe()
    wait_for(probe.took, timeout=WAIT_S, what="the probe to take the freed lock")
    assert freed.events == [("enter", False, True), ("exit", False)]
    assert held.thread is not None
    held.thread.join(10)
    assert not held.thread.is_alive()
    assert c.lost(token) is True and c._held.get(env.uid) is None
    row = env.row()
    assert row["holder_id"] is None and row["holds_os_lock"] == 0
    assert _both(token) == (False, False)


# --- the kit's registry read after a kill (U3a-F9) -------------------------------------------


class _IoErrors:
    """A stand-in `sqlite3.connect` that fails the next `fail` opens of `registry.db` with
    `error`, at the open (`where="open"`) or at the first statement on the new connection
    (`where="statement"`), and counts the opens."""

    def __init__(self, error: str, fail: int, where: str) -> None:
        self.real = sqlite3.connect
        self.error = error
        self.fail = fail
        self.where = where
        self.opens = 0

    def __call__(self, database: object, *args: object, **kw: object) -> sqlite3.Connection:
        if "registry.db" not in str(database):
            return self.real(database, *args, **kw)  # type: ignore[arg-type]
        self.opens += 1
        failing = self.opens <= self.fail
        if failing and self.where == "open":
            raise sqlite3.OperationalError(self.error)
        if not failing:
            return self.real(database, *args, **kw)  # type: ignore[arg-type]
        error = self.error

        class FirstStatementFails(sqlite3.Connection):
            def execute(self, *a: object, **k: object) -> sqlite3.Cursor:
                raise sqlite3.OperationalError(error)

        return self.real(database, *args, factory=FirstStatementFails, **kw)  # type: ignore[arg-type]


@pytest.mark.timeout(60)  # the budget mutant would retry for ever
@pytest.mark.parametrize("where", ["open", "statement"])
def test_kit_registry_read_retries_a_disk_io_error_after_a_kill__STO_342(
    env: Env, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """The kit reads the registry right after it kills a child (`late_take`); on Windows the
    first open after a killed process can fail with `disk I/O error` (testing rules, "Three
    systems"). The kit retries that error alone, for a few seconds; any other error goes to
    the test at once."""
    once = _IoErrors("disk I/O error", fail=1, where=where)
    monkeypatch.setattr(sqlite3, "connect", once)
    assert env.row_or_none() is None  # no lease row yet: the read itself succeeded
    assert once.opens == 2

    other = _IoErrors("unable to open database file", fail=1, where=where)
    monkeypatch.setattr(sqlite3, "connect", other)
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):
        env.row_or_none()
    assert other.opens == 1  # not retried

    monkeypatch.setattr(lease_kit, "DISK_IO_RETRY_S", 0.3)
    always = _IoErrors("disk I/O error", fail=1000, where=where)
    monkeypatch.setattr(sqlite3, "connect", always)
    started = time.monotonic()
    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        env.row_or_none()
    assert 1 < always.opens and time.monotonic() - started < WAIT_S  # tried again, then gave up


# --- the kit's suspend of a stalled owner (CI, Windows Python 3.12) ---------------------------


def _stopped(pid: int) -> list[bool]:
    root = psutil.Process(pid)
    return [p.status() == psutil.STATUS_STOPPED for p in (root, *root.children(recursive=True))]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_kit_suspends_a_child_only_outside_a_write__STO_342(env: Env) -> None:
    """The kit suspends a stalled owner only while it holds no write lock of the databases
    named. A child suspended inside a write transaction keeps that lock: with `registry.db`
    the successor's step-5 write (STO-190, STO-342) waits out the busy budget and ends in
    `STO_DB_BUSY`, as it did in CI when the suspend landed inside a heartbeat write. A child
    that stays inside a write is resumed and the suspend refused; once it has committed, the
    suspend is accepted and the database is free."""
    corpus_db = env.record.path / "corpus.db"
    job = SqliteJobQueue(env.store(), env.cfg).enqueue("t", {}, "free")
    a = env.child()
    assert a.ask("acquire")["state"] == "acquired"
    assert a.ask("claim")["job_id"] == job.job_id
    a.send("unit_hold u1")
    assert a.answer() == {"holding": "u1"}  # inside the unit's corpus write transaction
    assert write_locked(corpus_db)

    with pytest.raises(AssertionError, match="inside a write"):
        suspend_outside_writes(a.proc.pid, [corpus_db])
    wait_for(lambda: not any(_stopped(a.proc.pid)), timeout=WAIT_S, what="the child resumed")
    a.send("go")  # the unit commits: the child was left running
    assert a.answer() == {"result": "ok"}

    suspend_outside_writes(a.proc.pid, [corpus_db])
    try:
        if sys.platform != "win32":
            # psutil reads "stopped" on Windows from thread wait reasons, and a suspended
            # thread already blocked in a kernel wait (the child's stdin read) can still
            # report another reason, so the status cannot confirm a suspend there (CI run
            # 48479552714 read [True, False] right after a suspend that returned).
            assert all(_stopped(a.proc.pid))
        assert not write_locked(corpus_db)
    finally:
        resume_tree(a.proc.pid)
