"""The lease test kit: the children, environment and tick counters the lease tests share (I1
plan Task 8; concurrency audit, "Fixture-scope and helper changes", item 1).

- `Child` is a `tests.support.lease_holder` process; `LockProbe` is this module run as a child
  (`python -m tests.support.lease_kit probe <lock path>`), which tries `worker.lock` every
  `PROBE_POLL_S` and says `miss` after each failed try, so a test counts its tries instead of
  waiting a fixed time (choice 5).
- `LeaseEnv` holds one corpus whose configuration carries the test timings of
  `tests/support/timing.py`, and every child, probe, lease and store a test makes; `close`
  resumes and stops each child's whole tree (`tests/support/procs.py`), releases each lease
  and closes each store.
- Negative checks count ticks: `LeaseEnv.wait_beats` counts heartbeats written to the
  registry row, `LockProbe.never_takes` counts the probe's failed tries, `WorkerSteps` counts
  the worker loop's passes over a corpus.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import psutil

from retrellysrag.model.ids import source_id
from retrellysrag.model.timefmt import parse_utc_text, utc_now
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.lease import AcquireResult, WorkerLease
from retrellysrag.storage.oslock import lock_for
from tests.support import timing
from tests.support.procs import (
    read_line,
    resume_tree,
    send_line,
    stop,
    suspend_outside_writes,
    wait_for,
)
from tests.support.procs import run_py as start_child
from tests.support.store_fixtures import make_registry

if TYPE_CHECKING:
    import pytest

WAIT_S = 30.0  # [CAL] the bound of a condition wait: hosted runners have 2 to 4 cores
PROBE_POLL_S = 0.05  # [CAL] the probe's interval between tries of `worker.lock`
PROBE_LIFE_S = 120.0  # a probe that never gets the lock ends itself after this long
DISK_IO_RETRY_S = 5.0  # [CAL] how long a registry read retries `disk I/O error` (`_connect`)


# --- children --------------------------------------------------------------------------------


class Child:
    """A `tests.support.lease_holder` process (see its docstring for the commands)."""

    def __init__(self, env: LeaseEnv, *flags: str) -> None:
        self.proc: subprocess.Popen[str] = start_child(
            "lease_holder", str(env.data_home), env.uid, *flags
        )
        env.children.append(self)
        self.registry_db = env.data_home / "registry.db"
        self.suspended = False
        assert read_line(self.proc) == "ready"

    def send(self, command: str) -> None:
        send_line(self.proc, command)

    def answer(self) -> dict:
        return json.loads(read_line(self.proc))

    def ask(self, command: str) -> dict:
        self.send(command)
        return self.answer()

    def suspend(self) -> None:
        """Suspend the whole tree (the venv launcher on Windows) outside any `registry.db` write.
        The heartbeat thread writes the registry each beat, and may be inside that write when
        the test has just read an answer (it starts before step 6, which can outlast a beat
        under load, and the suspend itself takes time on a loaded runner): a child stalled
        there keeps the registry's write lock, and a successor's step 5 ends in `STO_DB_BUSY`
        (CI, Windows Python 3.12). Its corpus writes are left as they are: a test may stall it
        inside one on purpose (STO-195 (b))."""
        suspend_outside_writes(self.proc.pid, [self.registry_db])
        self.suspended = True

    def resume(self) -> None:
        if self.suspended:
            resume_tree(self.proc.pid)
            self.suspended = False

    def kill(self) -> None:
        """Kill the whole tree; the operating system frees its `worker.lock`."""
        self.resume()
        stop(self.proc)

    def wait_until(self, command: str, field: str, value: object, timeout: float = WAIT_S) -> dict:
        """Ask `command` every 0.2 s until `field` equals `value` or `timeout` passes; return
        the last answer (the caller asserts on it)."""
        deadline = time.monotonic() + timeout
        while True:
            answer = self.ask(command)
            if answer[field] == value or time.monotonic() > deadline:
                return answer
            time.sleep(0.2)


class LockProbe:
    """This module as a child: it tries `worker.lock` every `PROBE_POLL_S`, says `miss` after
    each failed try and `held` once it has the lock, which it keeps until it is stopped."""

    def __init__(self, env: LeaseEnv) -> None:
        self.proc = start_child("lease_kit", "probe", str(env.lock_path))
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

    def misses(self) -> int:
        return self.lines.count("miss")

    def took(self) -> bool:
        return "held" in self.lines

    def never_takes(self, tries: int) -> None:
        """Wait until the probe has tried and failed `tries` more times; it must not get the
        lock meanwhile (a tick count, not a fixed time)."""
        target = self.misses() + tries
        wait_for(
            lambda: self.took() or self.misses() >= target or self.proc.poll() is not None,
            timeout=WAIT_S,
            what=f"{tries} failed tries of the lock probe",
        )
        assert not self.took(), "another process took worker.lock"
        assert self.proc.poll() is None, f"the lock probe ended: {self.proc.returncode}"

    def close(self) -> None:
        stop(self.proc)
        self.reader.join(10)


def _probe_main(lock_path: Path) -> None:
    lock = lock_for(lock_path)
    deadline = time.monotonic() + PROBE_LIFE_S
    while not lock.try_acquire():
        if time.monotonic() > deadline:
            raise SystemExit(f"lock not taken in {PROBE_LIFE_S} s")
        print("miss", flush=True)
        time.sleep(PROBE_POLL_S)
    print("held", flush=True)
    sys.stdin.read()
    lock.release()


# --- helpers ---------------------------------------------------------------------------------


def stop_heartbeat(lease: WorkerLease, uid: str) -> None:
    """Stall the heartbeat thread of a held lease (the test reaches into the lease)."""
    held = lease._held[uid]
    held.stop.set()
    assert held.thread is not None
    held.thread.join(10)
    assert not held.thread.is_alive()


def insert_source(store: SqliteCorpusStore, token: LeaseToken | None, uid: str, name: str) -> None:
    """A content write under `token`: one `sources` row `name` and an epoch bump."""
    with store.write(name="test.write", lease=token, content=True) as txn:
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (source_id(uid, name), name, utc_now()),
        )
        store.bump_epoch(txn, "document")


def age_s(text: str) -> float:
    """Seconds since a UTC text stamp of the registry, on the wall clock (as the lease reads it)."""
    return (datetime.now(UTC) - parse_utc_text(text)).total_seconds()


class WorkerSteps:
    """Counts the worker loop's passes over its corpora (`_Runner._step`): the tick a negative
    check of the worker waits on (choice 5). Installed with `monkeypatch`, so it is undone at
    the test's end."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from retrellysrag.storage import worker

        self.count = 0
        real = worker._Runner._step

        def counting(runner: object, state: object) -> object:
            try:
                return real(runner, state)  # type: ignore[arg-type]
            finally:
                self.count += 1

        monkeypatch.setattr(worker._Runner, "_step", counting)

    def wait(self, passes: int, timeout: float = WAIT_S) -> None:
        """Wait until the loop has made `passes` more passes."""
        target = self.count + passes
        wait_for(lambda: self.count >= target, timeout=timeout, what=f"{passes} worker passes")


# --- the environment -------------------------------------------------------------------------


class LeaseEnv:
    """One corpus `alpha` in `data_home`, configured with the test timings (`timing_changes`
    as in `timing.worker_overrides`), and everything a test starts in it."""

    def __init__(self, data_home: Path, **timing_changes: object) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(
            data_home, **timing.worker_overrides(**timing_changes)
        )
        self.record = self.registry.create_corpus("alpha")
        self.uid = self.record.corpus_uid
        self.lock_path = self.registry.corpus_dir(self.uid) / "worker.lock"
        self.children: list[Child] = []
        self.probes: list[LockProbe] = []
        self.leases: list[WorkerLease] = []
        self.held: list[tuple[WorkerLease, LeaseToken]] = []
        self.stores: list[SqliteCorpusStore] = []

    # making things

    def lease(self, hook: Callable[[LeaseToken], None] | None = None) -> WorkerLease:
        """A `WorkerLease` of this process; `hook` goes on its `on_os_lock` list."""
        lease = WorkerLease(self.registry, self.cfg, holder_kind="server")
        if hook is not None:
            lease.on_os_lock.append(hook)
        self.leases.append(lease)
        return lease

    def child(self, *flags: str) -> Child:
        return Child(self, *flags)

    def probe(self) -> LockProbe:
        return LockProbe(self)

    def store(self) -> SqliteCorpusStore:
        store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.stores.append(store)
        return store

    # the lease

    def keep(self, lease: WorkerLease, result: AcquireResult) -> LeaseToken:
        """Require an acquired `result`; its token is released at `close`."""
        assert result.state == "acquired" and result.token is not None, result
        self.held.append((lease, result.token))
        return result.token

    def acquire(self, lease: WorkerLease, **kw: bool) -> LeaseToken:
        return self.keep(lease, lease.try_acquire(self.uid, **kw))

    def acquire_when_possible(
        self, lease: WorkerLease, timeout: float = WAIT_S
    ) -> tuple[AcquireResult, float]:
        """Try every 0.2 s until the answer is not `held_elsewhere` or `timeout` passes; the
        result and the seconds it took."""
        started = time.monotonic()
        while True:
            result = lease.try_acquire(self.uid)
            if result.state != "held_elsewhere" or time.monotonic() - started > timeout:
                if result.token is not None:
                    self.held.append((lease, result.token))
                return result, time.monotonic() - started
            time.sleep(0.2)

    def stalled_owner(self) -> Child:
        """A child acquires (step 3: the next generation and `worker.lock`) and its tree is
        suspended."""
        a = self.child()
        assert a.ask("acquire")["state"] == "acquired"
        a.suspend()
        return a

    def take_over(self, lease: WorkerLease) -> LeaseToken:
        """Step 5 once the stalled owner's heartbeat lapses: the lease without the lock."""
        result, _ = self.acquire_when_possible(lease)
        assert result.state == "acquired" and result.token is not None, result
        row = self.row()
        assert (row["holder_id"], row["holds_os_lock"]) == (lease.holder_id, 0)
        assert lock_for(self.lock_path).held is False
        return result.token

    def late_take(self, a: Child) -> None:
        """Kill the stalled owner's tree; the successor's heartbeat then takes the lock and
        records it."""
        a.kill()
        wait_for(lambda: self.row()["holds_os_lock"] == 1, timeout=WAIT_S, what="holds_os_lock 1")

    # the registry

    def row_or_none(self) -> dict | None:
        conn = _connect(self.data_home / "registry.db")
        try:
            found = conn.execute(
                "SELECT * FROM worker_leases WHERE corpus_uid = ?", (self.uid,)
            ).fetchone()
        finally:
            conn.close()
        return None if found is None else dict(found)

    def row(self) -> dict:
        found = self.row_or_none()
        assert found is not None, "no worker_leases row"
        return found

    def sql(self, sql: str, params: tuple = ()) -> None:
        conn = _connect(self.data_home / "registry.db")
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

    def wait_beats(self, count: int) -> list[str]:
        """Wait until the row's `heartbeat_at` has changed `count` times (the heartbeat's
        tick); return the stamps seen, the first one before any change."""
        stamps = [self.row()["heartbeat_at"]]
        deadline = time.monotonic() + count * timing.HEARTBEAT_S + WAIT_S
        while len(stamps) <= count:
            assert time.monotonic() < deadline, f"fewer than {count} heartbeats: {stamps}"
            time.sleep(0.1)
            beat = self.row()["heartbeat_at"]
            if beat != stamps[-1]:
                stamps.append(beat)
        return stamps

    def wait_row_older(self, seconds: float, field: str = "heartbeat_at") -> None:
        """Wait until the row's `field` stamp is more than `seconds` old on the wall clock:
        the event a lapse or a margin is measured from (STO-190 step 5, STO-198)."""
        wait_for(
            lambda: age_s(self.row()[field]) > seconds,
            timeout=seconds + WAIT_S,
            what=f"the row's {field} to be older than {seconds} s",
        )

    # the corpus

    def corpus_rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        conn = _connect(self.record.path / "corpus.db", read_only=True)
        try:
            return [tuple(r) for r in conn.execute(sql, params).fetchall()]
        finally:
            conn.close()

    def fence(self) -> int | None:
        """The corpus fence: `corpus_meta.lease_generation` (STO-197)."""
        rows = self.corpus_rows(
            "SELECT CAST(value AS INTEGER) FROM corpus_meta WHERE key = 'lease_generation'"
        )
        return None if not rows else int(rows[0][0])

    def raise_fence(self, store: SqliteCorpusStore) -> None:
        """Raise the corpus fence by one, as a successor's step 6 would (STO-197)."""
        with store.write(name="test.fence") as txn:
            txn.execute(
                "UPDATE corpus_meta SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)"
                " WHERE key = 'lease_generation'"
            )

    def units(self, job_id: str) -> list[str]:
        """The unit rows the job's checkpoints wrote, one `sources` row per commit."""
        rows = self.corpus_rows(
            "SELECT canonical_uri FROM sources WHERE canonical_uri LIKE ? ORDER BY canonical_uri",
            (f"{job_id}:%",),
        )
        return [r[0].split(":", 1)[1] for r in rows]

    def lock_held_here(self) -> bool:
        return lock_for(self.lock_path).held

    def digest(self) -> str:
        """SHA-256 over every row of every table of `corpus.db`."""
        conn = _connect(self.record.path / "corpus.db", read_only=True)
        try:
            names = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
                )
            ]
            h = hashlib.sha256()
            for name in names:
                rows = sorted(repr(tuple(r)) for r in conn.execute(f'SELECT * FROM "{name}"'))
                h.update(f"{name}:{rows}".encode())
        finally:
            conn.close()
        return h.hexdigest()

    # the end

    def close(self) -> None:
        """Resume every child, release every lease kept, stop every child's tree and every
        probe, close every store."""
        for child in self.children:
            try:
                child.resume()
            except psutil.Error:
                pass
        for lease, token in self.held:
            try:
                lease.release(token)
            except Exception:  # noqa: BLE001 - cleanup: lost already, or the registry is gone
                pass
        for child in self.children:
            stop(child.proc)
        for probe in self.probes:
            probe.close()
        for store in self.stores:
            store.close()


def _connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open `path` and run a first statement on it. On Windows the first open after a killed
    process can fail with `disk I/O error` (testing rules, "Three systems"; the product's own
    retry is STO-341), and the kit reads the registry right after it kills a child
    (`late_take`): that error alone is retried every 0.1 s for `DISK_IO_RETRY_S`; any other
    error, and that one past the budget, goes to the test (U3a-F9)."""
    deadline = time.monotonic() + DISK_IO_RETRY_S
    while True:
        conn: sqlite3.Connection | None = None
        try:
            if read_only:
                conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
            else:
                conn = sqlite3.connect(path, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA schema_version").fetchone()
            return conn
        except sqlite3.OperationalError as exc:
            if conn is not None:
                conn.close()
            if not str(exc).startswith("disk I/O error") or time.monotonic() > deadline:
                raise
        time.sleep(0.1)


def lease_env[E: LeaseEnv](
    data_home: Path,
    env_class: type[E] = LeaseEnv,  # type: ignore[assignment]
    **timing_changes: object,
) -> Iterator[E]:
    """The body of a test module's `env` fixture: an `env_class` (a `LeaseEnv`), closed and the
    process-wide lease verifier reset at the end."""
    from retrellysrag.storage.corpus import set_lease_verifier

    env = env_class(data_home, **timing_changes)
    try:
        yield env
    finally:
        env.close()
        set_lease_verifier(None)


if __name__ == "__main__":
    if sys.argv[1:2] != ["probe"] or len(sys.argv) != 3:
        raise SystemExit("usage: python -m tests.support.lease_kit probe <lock path>")
    _probe_main(Path(sys.argv[2]))
