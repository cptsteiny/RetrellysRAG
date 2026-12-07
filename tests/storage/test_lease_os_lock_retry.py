"""The OS-lock retry of a holder without `worker.lock` (M1 P1 plan Task 8, choice 2).

STO-111 (SR-8, RR-4), STO-342, STO-343 (SR-23). A holder that took the lease without
`worker.lock` tries the lock at each heartbeat; once it has it, a conditional `holds_os_lock`
write records it, and the heartbeat thread only sets a due flag. The runner thread runs the
`on_os_lock` hooks (`run_due_os_lock_hooks`); `file_writes_allowed` follows their outcome.
Every path that frees `worker.lock` enters the `before_lock_release` hooks first.

C is a `WorkerLease` in this process with a stand-in `on_os_lock` hook that counts its calls
and records the thread each ran on. A stand-in runner thread calls
`run_due_os_lock_hooks(token)` every 0.2 s, as Task 21's worker does at its unit boundaries.
Process tests use `heartbeat_s = 1`, `lapse_s = 3`, `election_poll_s = 2`. A and the other
holders are `tests.support.lease_holder` children; `tests.support.lock_proc` children probe
`worker.lock` from outside. Every child's tree is resumed and stopped in a fixture's `finally`.
The module functions are reached as `lease_module.<name>`, so on the M0 lease each test fails
on its own.
"""

from __future__ import annotations

import errno
import json
import logging
import sqlite3
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import psutil
import pytest

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import source_id
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import AcquireResult, WorkerLease
from retrellysrag.storage.oslock import lock_for
from retrellysrag.storage.sqlite import storage_error
from retrellysrag.storage.worker import JobContext, JobHandler, JobOutcome, WorkerExit, run_worker
from tests.support.procs import read_line, resume_tree, send_line, stop, suspend_tree, wait_for
from tests.support.procs import run_py as start_child
from tests.support.store_fixtures import make_registry, settings_for

LOGGER = "retrellysrag.storage.lease"
HEARTBEAT_S = 1.0
LAPSE_S = 3.0
RUNNER = "test-runner"


# --- children --------------------------------------------------------------------------------


class Child:
    """A `tests.support.lease_holder` process."""

    def __init__(self, env: Env) -> None:
        self.proc: subprocess.Popen[str] = start_child("lease_holder", str(env.data_home), env.uid)
        env.children.append(self)
        self.suspended = False
        assert read_line(self.proc) == "ready"

    def ask(self, command: str) -> dict:
        send_line(self.proc, command)
        return json.loads(read_line(self.proc))

    def suspend(self) -> None:
        suspend_tree(self.proc.pid)  # the whole tree: the venv launcher on Windows
        self.suspended = True

    def resume(self) -> None:
        if self.suspended:
            resume_tree(self.proc.pid)
            self.suspended = False

    def kill(self) -> None:
        """Kill the whole tree; the operating system frees its `worker.lock`."""
        self.resume()
        stop(self.proc)

    def wait_until(self, command: str, field: str, value: object, timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            answer = self.ask(command)
            if answer[field] == value or time.monotonic() > deadline:
                return answer
            time.sleep(0.2)


class LockProbe:
    """A `tests.support.lock_proc hold` child: it waits up to 30 s for `worker.lock`, says
    `held` once it has it, and keeps it until it is stopped."""

    def __init__(self, env: Env) -> None:
        self.proc = start_child("lock_proc", "hold", str(env.lock_path))
        env.probes.append(self)
        self.lines: list[str] = []
        self.reader = threading.Thread(target=self._read, name="probe-reader", daemon=True)
        self.reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        try:
            for line in self.proc.stdout:
                self.lines.append(line.strip())
        except (OSError, ValueError):
            pass

    def took(self) -> bool:
        return "held" in self.lines

    def never_takes(self, seconds: float) -> None:
        """Poll every 0.2 s for `seconds`: the probe must not get the lock meanwhile."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            assert not self.took(), "another process took worker.lock"
            time.sleep(0.2)
        assert not self.took(), "another process took worker.lock"

    def close(self) -> None:
        stop(self.proc)
        self.reader.join(10)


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


class Env:
    def __init__(self, data_home: Path) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(
            data_home,
            data__worker__heartbeat_s=int(HEARTBEAT_S),
            data__worker__lapse_s=int(LAPSE_S),
            data__worker__election_poll_s=2,
        )
        self.record = self.registry.create_corpus("alpha")
        self.uid = self.record.corpus_uid
        self.lock_path = self.registry.corpus_dir(self.uid) / "worker.lock"
        self.children: list[Child] = []
        self.probes: list[LockProbe] = []
        self.runners: list[Runner] = []
        self.loops: list[Loop] = []
        self.stores: list[SqliteCorpusStore] = []
        self.held: list[tuple[WorkerLease, LeaseToken]] = []

    def lease(self, hook: StandInCheck | None = None) -> WorkerLease:
        lease = WorkerLease(self.registry, self.cfg, holder_kind="server")
        if hook is not None:
            lease.on_os_lock.append(hook)
        return lease

    def child(self) -> Child:
        return Child(self)

    def probe(self) -> LockProbe:
        return LockProbe(self)

    def runner(self, lease: WorkerLease, token: LeaseToken) -> Runner:
        runner = Runner(lease, token)
        self.runners.append(runner)
        return runner

    def store(self) -> SqliteCorpusStore:
        store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.stores.append(store)
        return store

    def loop(self, kinds: Mapping[str, JobHandler]) -> Loop:
        loop = Loop(self.data_home, kinds)
        self.loops.append(loop)
        return loop

    def acquire(self, lease: WorkerLease) -> LeaseToken:
        result = lease.try_acquire(self.uid)
        assert result.state == "acquired" and result.token is not None, result
        self.held.append((lease, result.token))
        return result.token

    def acquire_when_possible(self, lease: WorkerLease, timeout: float = 25.0) -> LeaseToken:
        deadline = time.monotonic() + timeout
        result = lease.try_acquire(self.uid)
        while result.state == "held_elsewhere" and time.monotonic() < deadline:
            time.sleep(0.2)
            result = lease.try_acquire(self.uid)
        assert result.state == "acquired" and result.token is not None, result
        self.held.append((lease, result.token))
        return result.token

    def stalled_owner(self) -> Child:
        """A acquires (step 3: generation n, `worker.lock`) and its tree is suspended."""
        a = self.child()
        assert a.ask("acquire")["state"] == "acquired"
        a.suspend()
        return a

    def take_over(self, lease: WorkerLease) -> LeaseToken:
        """Step 5 after the stalled owner's heartbeat lapses: the lease without the lock."""
        token = self.acquire_when_possible(lease)
        row = self.row()
        assert (row["holder_id"], row["holds_os_lock"]) == (lease.holder_id, 0)
        assert lock_for(self.lock_path).held is False
        return token

    def row(self) -> dict:
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            found = conn.execute(
                "SELECT * FROM worker_leases WHERE corpus_uid = ?", (self.uid,)
            ).fetchone()
        finally:
            conn.close()
        assert found is not None
        return dict(found)

    def sql(self, sql: str, params: tuple = ()) -> None:
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    def move_row(self, holder: str, generation: int, holds_os_lock: int | None = None) -> None:
        """Take the row away, as a successor's acquire would."""
        if holds_os_lock is None:
            self.sql(
                "UPDATE worker_leases SET holder_id = ?, generation = ?, heartbeat_at = ?"
                " WHERE corpus_uid = ?",
                (holder, generation, utc_now(), self.uid),
            )
        else:
            self.sql(
                "UPDATE worker_leases SET holder_id = ?, generation = ?, heartbeat_at = ?,"
                " holds_os_lock = ? WHERE corpus_uid = ?",
                (holder, generation, utc_now(), holds_os_lock, self.uid),
            )

    def raise_fence(self, store: SqliteCorpusStore) -> None:
        """Raise the corpus fence by one, as a successor's step 6 would (STO-197)."""
        with store.write(name="test.fence") as txn:
            txn.execute(
                "UPDATE corpus_meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)"
                " WHERE key = 'lease_generation'"
            )

    def wait_beats(self, count: int) -> None:
        """Wait until the row's `heartbeat_at` has changed `count` times."""
        seen = {self.row()["heartbeat_at"]}
        deadline = time.monotonic() + count * HEARTBEAT_S + 15
        while len(seen) <= count:
            assert time.monotonic() < deadline, f"fewer than {count} heartbeats"
            time.sleep(0.1)
            seen.add(self.row()["heartbeat_at"])

    def late_take(self, a: Child) -> None:
        """Kill the stalled owner's tree; C's heartbeat then takes the lock and records it."""
        a.kill()
        wait_for(lambda: self.row()["holds_os_lock"] == 1, timeout=15, what="holds_os_lock = 1")

    def close(self) -> None:
        for runner in self.runners:
            runner.close()
        for loop in self.loops:
            loop.stop.set()
        for loop in self.loops:
            loop.thread.join(30)
        for child in self.children:
            try:
                child.resume()
            except psutil.Error:
                pass
        for lease, token in self.held:
            try:
                lease.release(token)
            except Exception:  # noqa: BLE001
                pass
        for child in self.children:
            stop(child.proc)
        for probe in self.probes:
            probe.close()
        for store in self.stores:
            store.close()


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    e = Env(data_home)
    try:
        yield e
    finally:
        e.close()
        set_lease_verifier(None)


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


def _insert_source(store: SqliteCorpusStore, token: LeaseToken, uid: str, name: str) -> None:
    with store.write(name="test.write", lease=token, content=True) as txn:
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (source_id(uid, name), name, utc_now()),
        )
        store.bump_epoch(txn, "document")


def _both(token: LeaseToken) -> tuple[bool, bool]:
    return lease_module.os_lock_held(token), lease_module.file_writes_allowed(token)


# --- the heartbeat-time lock take ------------------------------------------------------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343(
    env: Env,
) -> None:
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    runner = env.runner(c, token)

    seen = {env.row()["heartbeat_at"]}
    deadline = time.monotonic() + 3 * HEARTBEAT_S + 15
    while len(seen) <= 3:  # three heartbeats while A, stalled, still holds the lock
        assert time.monotonic() < deadline
        row = env.row()
        seen.add(row["heartbeat_at"])
        assert row["holds_os_lock"] == 0 and hook.calls == 0
        assert lease_module.os_lock_checks_due(token) is False
        assert _both(token) == (False, False)
        time.sleep(0.2)
    assert runner.results and not any(runner.results) and not runner.errors

    runner.pause()  # so the due flag can be seen before the runner clears it
    env.late_take(a)
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")
    assert hook.calls == 0  # the heartbeat thread runs no hook
    assert _both(token) == (True, False)
    runner.go()
    wait_for(lambda: hook.calls == 1, timeout=15, what="the hook's call")
    wait_for(lambda: lease_module.file_writes_allowed(token), timeout=5, what="writes allowed")
    assert hook.threads == [RUNNER]  # on the runner thread, never the heartbeat thread
    assert hook.seen == [(True, False)]  # the lock was held; writes not yet allowed
    assert lease_module.os_lock_checks_due(token) is False
    assert _both(token) == (True, True)
    assert lock_for(env.lock_path).held is True

    probe = env.probe()
    env.wait_beats(10)
    assert hook.calls == 1  # ten more heartbeats run it no more
    assert not probe.took()  # nobody else can take the lock
    runner.close()
    c.release(token)
    wait_for(probe.took, timeout=15, what="the probe to take the freed lock")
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
    wait_for(lambda: env.row()["holds_os_lock"] == 1, timeout=15, what="holds_os_lock = 1")
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")
    assert hook.calls == 0
    runner.go()
    wait_for(lambda: hook.calls == 1, timeout=15, what="the hook's call")
    wait_for(lambda: lease_module.file_writes_allowed(token), timeout=5, what="writes allowed")
    assert hook.threads == [RUNNER]
    env.wait_beats(2)
    assert hook.calls == 1
    row = env.row()
    assert (row["holder_id"], row["generation"], row["holds_os_lock"]) == (c.holder_id, 3, 1)


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111(
    env: Env, release_hooks: list[ReleaseHook], monkeypatch: pytest.MonkeyPatch
) -> None:
    """SR-8: the `holds_os_lock` write is conditional on this holder and generation."""
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    held = c._held[env.uid]  # the test reads the hold's due flag at the end
    real = c._mark_holds_os_lock
    moved: list[int] = []

    def successor_first(t: LeaseToken) -> int:
        # The seam between the lock take and the flag write: D takes the lease (step 5,
        # without the lock) before C's write runs.
        moved.append(token.generation + 5)
        env.move_row("wk_successor_d", token.generation + 5, holds_os_lock=0)
        return real(t)

    monkeypatch.setattr(c, "_mark_holds_os_lock", successor_first)
    release = _install(release_hooks, ReleaseHook(env.lock_path))
    a.kill()  # C's next heartbeat takes the lock; the seam then moves the row
    wait_for(lambda: c.lost(token), timeout=15, what="C's lease lost")
    assert moved, "the flag write was never tried"
    probe = env.probe()
    wait_for(probe.took, timeout=15, what="the probe to take the freed lock")
    d_row = env.row()
    assert (d_row["holder_id"], d_row["generation"]) == ("wk_successor_d", token.generation + 5)
    assert d_row["holds_os_lock"] == 0  # as D wrote it: C's late write changed no row
    assert release.events == [("enter", False, True), ("exit", False)]  # the lock went this way
    assert held.checks_due is False  # the due flag was never set
    assert hook.calls == 0
    assert _both(token) == (False, False)


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_heartbeat_thread_runs_no_file_check__STO_111(env: Env) -> None:
    """RR-4: the heartbeat thread takes the lock and sets the flag; only a runner call runs
    the hooks."""
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    env.late_take(a)
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")
    seen = {env.row()["heartbeat_at"]}
    deadline = time.monotonic() + 3 * HEARTBEAT_S + 15
    while len(seen) <= 3:  # 3 * heartbeat_s with no runner call
        assert time.monotonic() < deadline
        seen.add(env.row()["heartbeat_at"])
        assert hook.calls == 0
        assert lease_module.os_lock_checks_due(token) is True
        assert _both(token) == (True, False)
        time.sleep(0.2)
    assert lease_module.run_due_os_lock_hooks(token) is True
    assert hook.threads == [threading.current_thread().name]
    assert lease_module.os_lock_checks_due(token) is False
    assert _both(token) == (True, True)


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
    env.wait_beats(10)
    assert len(order) == 2  # ten heartbeats later the hook has still run once


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_hooks_never_run_while_another_process_holds_the_lock__STO_343(env: Env) -> None:
    env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    runner = env.runner(c, token)
    deadline = time.monotonic() + 3 * LAPSE_S
    while time.monotonic() < deadline:
        row = env.row()
        assert (row["holder_id"], row["holds_os_lock"]) == (c.holder_id, 0)
        assert hook.calls == 0 and _both(token) == (False, False)
        assert c.lost(token) is False  # C's own heartbeat keeps the lease fresh
        time.sleep(0.2)
    assert runner.results and not any(runner.results) and not runner.errors


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(180)
def test_file_write_functions_follow_the_hook_outcome__STO_343(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=LOGGER)
    # (a) After a heartbeat-time take, the hook fails on its first run.
    a = env.stalled_owner()
    hook = StandInCheck(fail_first=1)
    c = env.lease(hook)
    token = env.take_over(c)
    env.late_take(a)
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")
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
    # (e) A token of another holder or of an older generation gives False for both.
    for other in (
        LeaseToken(env.uid, "wk_other", token.generation),
        LeaseToken(env.uid, c.holder_id, token.generation - 1),
        LeaseToken("another-corpus", c.holder_id, token.generation),
    ):
        assert _both(other) == (False, False)
        assert lease_module.run_due_os_lock_hooks(other) is False
    c.release(token)
    assert _both(token) == (False, False)

    # (b) A hook that fails at a step-3 acquire keeps the lease and is retried by the runner.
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

    # (c) One that raises `LeaseLost` at a step-3 acquire gives the lease up, and the acquire
    # answers `held_elsewhere`, as a `LeaseLost` of step 6 does (STO-195, R5-F1); the same for
    # an `on_acquire` hook. `LeaseLost` never leaves `try_acquire`.
    for hooks in (c.on_os_lock, c.on_acquire):
        hooks[:] = [StandInCheck(fail_first=1, error=lambda: LeaseLost("fenced"))]
        assert c.try_acquire(env.uid) == AcquireResult("held_elsewhere", None)
        row = env.row()
        assert row["holder_id"] is None and row["holds_os_lock"] == 0
        assert lock_for(env.lock_path).held is False
        assert c._held.get(env.uid) is None
        hooks[:] = []

    # (d) A hook run by the runner after a heartbeat-time take, whose fenced write is refused.
    store = env.store()
    a2 = env.stalled_owner()

    def fenced_write(t: LeaseToken) -> None:
        # On the runner thread: a store of its own (a connection belongs to its thread).
        with SqliteCorpusStore.open(env.record, "write", env.cfg) as own:
            _insert_source(own, t, env.uid, f"check-{t.generation}")

    hook_d = StandInCheck(action=fenced_write)
    c.on_os_lock[:] = [hook_d]
    token_d = env.take_over(c)
    runner = env.runner(c, token_d)
    runner.pause()
    env.late_take(a2)
    wait_for(lambda: lease_module.os_lock_checks_due(token_d), timeout=15, what="the flag")
    env.raise_fence(store)  # a successor's raise: the hook's write is refused
    runner.go()
    wait_for(lambda: bool(runner.errors), timeout=15, what="the runner's error")
    assert isinstance(runner.errors[0], LeaseLost)
    assert hook_d.calls == 1 and hook_d.returned == 0
    wait_for(lambda: not lock_for(env.lock_path).held, timeout=15, what="the lock freed")
    probe = env.probe()
    wait_for(probe.took, timeout=15, what="the probe to take the freed lock")
    assert c.lost(token_d) is True
    assert _both(token_d) == (False, False)  # a lease found lost
    assert lease_module.run_due_os_lock_hooks(token_d) is False


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343(env: Env) -> None:
    a = env.stalled_owner()
    gate = threading.Event()
    hook = StandInCheck(block=gate)
    c = env.lease(hook)
    token = env.take_over(c)
    env.late_take(a)
    env.runner(c, token)
    wait_for(lambda: hook.calls == 1, timeout=15, what="the slow hook to start")
    beats = [env.row()["heartbeat_at"]]
    deadline = time.monotonic() + 2 * LAPSE_S
    while time.monotonic() < deadline:
        beat = env.row()["heartbeat_at"]
        if beat != beats[-1]:
            beats.append(beat)
        assert c.lost(token) is False
        assert lease_module.file_writes_allowed(token) is False
        time.sleep(0.1)
    assert len(beats) >= 4, beats  # it kept its 1 s interval while the hook ran (6 s)
    assert env.row()["holder_id"] == c.holder_id
    gate.set()
    wait_for(lambda: lease_module.file_writes_allowed(token), timeout=15, what="writes allowed")
    assert hook.threads == [RUNNER]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342(env: Env) -> None:
    a = env.stalled_owner()
    hook = StandInCheck()
    c = env.lease(hook)
    token = env.take_over(c)
    env.runner(c, token)
    env.move_row("wk_successor", token.generation + 1, holds_os_lock=0)
    moved = env.row()
    a.kill()
    wait_for(lambda: c.lost(token), timeout=15, what="C's lease lost")
    wait_for(lambda: not lock_for(env.lock_path).held, timeout=15, what="the lock freed")
    probe = env.probe()
    wait_for(probe.took, timeout=15, what="the probe to take the lock")
    assert hook.calls == 0
    assert env.row() == moved  # unchanged by C
    assert _both(token) == (False, False)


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
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")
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
@pytest.mark.timeout(240)
def test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343(
    env: Env, release_hooks: list[ReleaseHook], caplog: pytest.LogCaptureFixture
) -> None:
    c = env.lease()

    # (1) The heartbeat finds the row taken and gives the lease up (`_drop`).
    token = env.acquire(c)
    probe = env.probe()
    probe.never_takes(1.5)  # it has started and waits for the lock C holds
    gate = threading.Event()
    hook = _install(release_hooks, ReleaseHook(env.lock_path, block=gate))
    env.move_row("wk_successor", token.generation + 1)
    wait_for(hook.entered.is_set, timeout=15, what="the hook entered")
    assert lease_module.os_lock_held(token) is False  # marked before the hook
    assert hook.events == [("enter", False, True)]
    probe.never_takes(3 * HEARTBEAT_S)
    assert lock_for(env.lock_path).held is True
    gate.set()
    wait_for(probe.took, timeout=15, what="the probe to take the lock")
    wait_for(lambda: len(hook.events) == 2, timeout=5, what="the hook's exit")
    assert hook.events[1] == ("exit", False)
    assert c.lost(token) is True
    probe.close()
    lease_module.before_lock_release.remove(hook)

    # (2) The same through `release()` (on a helper thread, since the hook blocks it).
    gate2 = threading.Event()
    hook2 = _install(release_hooks, ReleaseHook(env.lock_path, block=gate2))
    token2 = env.acquire(c)
    probe2 = env.probe()
    probe2.never_takes(1.5)
    releaser = threading.Thread(target=c.release, args=(token2,), name="test-release")
    releaser.start()
    wait_for(hook2.entered.is_set, timeout=15, what="the hook entered")
    assert lease_module.os_lock_held(token2) is False
    assert hook2.events == [("enter", False, True)]
    probe2.never_takes(3 * HEARTBEAT_S)
    gate2.set()
    releaser.join(15)
    assert not releaser.is_alive()
    wait_for(probe2.took, timeout=15, what="the probe to take the lock")
    assert hook2.events[1] == ("exit", False)
    row = env.row()
    assert row["holder_id"] is None and row["released_at"] is not None
    probe2.close()
    lease_module.before_lock_release.remove(hook2)

    # (3) A hook that raises on entry, or on exit: one warning names it; the lock is freed.
    caplog.set_level(logging.WARNING, logger=LOGGER)
    for fail_on in ("enter", "exit"):
        caplog.clear()
        failing = _install(release_hooks, ReleaseHook(env.lock_path, fail_on=fail_on))
        token3 = env.acquire(c)
        probe3 = env.probe()
        probe3.never_takes(1.0)
        c.release(token3)
        warnings = [
            r.getMessage()
            for r in caplog.records
            if r.name == LOGGER and r.levelno == logging.WARNING and "ReleaseHook" in r.getMessage()
        ]
        assert len(warnings) == 1 and env.uid in warnings[0], warnings
        assert lock_for(env.lock_path).held is False
        wait_for(probe3.took, timeout=15, what="the probe to take the lock")
        probe3.close()
        lease_module.before_lock_release.remove(failing)

    # (4) The give-up after STO_DB_CORRUPT (the worker's `_halt`), and the give-up of a lost
    # lease found by a fenced write: mark, hook entered, lock freed, hook exited.
    halt = _install(release_hooks, ReleaseHook(env.lock_path))
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    started: list[str] = []

    def corrupt(ctx: JobContext) -> JobOutcome:
        started.append(ctx.job.job_id)
        raise storage_error("STO_DB_CORRUPT")

    job = queue.enqueue("corrupt", {}, "free")
    worker = env.loop({"corrupt": corrupt})
    wait_for(lambda: len(halt.events) >= 2, timeout=30, what="the halt's release")
    assert started == [job.job_id]
    assert halt.events == [("enter", False, True), ("exit", False)]
    worker.finish()
    lease_module.before_lock_release.remove(halt)

    fenced = _install(release_hooks, ReleaseHook(env.lock_path))
    token5 = env.acquire(c)
    env.raise_fence(store)
    with pytest.raises(LeaseLost):
        _insert_source(store, token5, env.uid, "after-the-raise")
    wait_for(lambda: len(fenced.events) >= 2, timeout=15, what="the give-up's release")
    assert fenced.events == [("enter", False, True), ("exit", False)]
    assert lock_for(env.lock_path).held is False
    assert c.lost(token5) is True


# --- fix batch FB-6 (review R5) --------------------------------------------------------------


@pytest.mark.process
@pytest.mark.slow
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
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")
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
    wait_for(lambda: lease_module.os_lock_checks_due(token), timeout=15, what="the due flag")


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
    wait_for(lambda: bool(inside), timeout=15, what="the lock taken at a heartbeat")
    assert not finders[0].is_alive() and inside == [True]
    wait_for(lambda: not lock.held, timeout=5, what="worker.lock freed")
    probe = env.probe()
    wait_for(probe.took, timeout=15, what="the probe to take the freed lock")
    assert freed.events == [("enter", False, True), ("exit", False)]
    assert held.thread is not None
    held.thread.join(10)
    assert not held.thread.is_alive()
    assert c.lost(token) is True and c._held.get(env.uid) is None
    row = env.row()
    assert row["holder_id"] is None and row["holds_os_lock"] == 0
    assert _both(token) == (False, False)
