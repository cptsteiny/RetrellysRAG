"""The worker lease (M0 plan Task 17; spec 02 section 12, STO-190 to STO-198, STO-053).

Process tests use `heartbeat_s=1`, `lapse_s=3`, `election_poll_s=2` in the data home's
`config.toml`, so the STO-198 margin is 2 s. The children are `tests.support.lease_holder`. A
child is always resumed and killed in `finally`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil
import pytest

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import source_id
from retrellysrag.model.timefmt import to_utc_text, utc_now
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, WriteTxn, set_lease_verifier
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import AcquireResult, WorkerLease
from retrellysrag.storage.oslock import lock_for
from retrellysrag.storage.sqlite import connect, nowait_write
from tests.support.procs import read_line, resume_tree, send_line, stop, suspend_tree
from tests.support.procs import run_py as start_child
from tests.support.store_fixtures import make_registry

LOGGER = "retrellysrag.storage.lease"


class Child:
    """A `tests.support.lease_holder` process."""

    def __init__(self, env: Env, *flags: str) -> None:
        self.proc: subprocess.Popen[str] = start_child(
            "lease_holder", str(env.data_home), env.uid, *flags
        )
        env.procs.append(self)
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
        suspend_tree(self.proc.pid)  # the whole tree: see `suspend_tree` on Windows
        self.suspended = True

    def resume(self) -> None:
        if self.suspended:
            resume_tree(self.proc.pid)
            self.suspended = False

    def kill(self) -> None:
        self.resume()
        stop(self.proc)

    def wait_until(self, command: str, field: str, value: object, timeout: float = 8.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            answer = self.ask(command)
            if answer[field] == value or time.monotonic() > deadline:
                return answer
            time.sleep(0.2)


class Env:
    def __init__(self, data_home: Path) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(
            data_home,
            data__worker__heartbeat_s=1,
            data__worker__lapse_s=3,
            data__worker__election_poll_s=2,
        )
        self.record = self.registry.create_corpus("alpha")
        self.uid = self.record.corpus_uid
        self.procs: list[Child] = []
        self.tokens: list[LeaseToken] = []
        self.leases: list[WorkerLease] = []
        self.stores: list[SqliteCorpusStore] = []

    def lease(self) -> WorkerLease:
        lease = WorkerLease(self.registry, self.cfg, holder_kind="server")
        self.leases.append(lease)
        return lease

    def store(self) -> SqliteCorpusStore:
        store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.stores.append(store)
        return store

    def child(self, *flags: str) -> Child:
        return Child(self, *flags)

    def acquire(self, lease: WorkerLease, **kw: bool) -> LeaseToken:
        result = lease.try_acquire(self.uid, **kw)
        assert result.state == "acquired" and result.token is not None, result
        self.tokens.append(result.token)
        return result.token

    def acquire_when_possible(
        self, lease: WorkerLease, timeout: float = 25.0
    ) -> tuple[AcquireResult, float]:
        started = time.monotonic()
        while True:
            result = lease.try_acquire(self.uid)
            if result.state != "held_elsewhere" or time.monotonic() - started > timeout:
                if result.token is not None:
                    self.tokens.append(result.token)
                return result, time.monotonic() - started
            time.sleep(0.2)

    def row(self) -> dict | None:
        conn = sqlite3.connect(self.data_home / "registry.db")
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT * FROM worker_leases WHERE corpus_uid = ?", (self.uid,)
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else dict(row)

    def sql(self, sql: str, params: tuple = ()) -> None:
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        try:
            conn.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    def corpus_rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        conn = sqlite3.connect(
            f"file:{(self.record.path / 'corpus.db').as_posix()}?mode=ro", uri=True, timeout=30
        )
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def fence(self) -> int | None:
        """The corpus fence: `corpus_meta.lease_generation` (STO-197)."""
        rows = self.corpus_rows(
            "SELECT CAST(value AS INTEGER) FROM corpus_meta WHERE key = 'lease_generation'"
        )
        return None if not rows else int(rows[0][0])

    def units(self, job_id: str) -> list[str]:
        """The unit rows the job's checkpoints wrote, one `sources` row per commit."""
        rows = self.corpus_rows(
            "SELECT canonical_uri FROM sources WHERE canonical_uri LIKE ? ORDER BY canonical_uri",
            (f"{job_id}:%",),
        )
        return [r[0].split(":", 1)[1] for r in rows]

    def lock_held_here(self) -> bool:
        return lock_for(self.registry.corpus_dir(self.uid) / "worker.lock").held

    def digest(self) -> str:
        """SHA-256 over every row of every table of `corpus.db`."""
        conn = sqlite3.connect(
            f"file:{(self.record.path / 'corpus.db').as_posix()}?mode=ro", uri=True
        )
        try:
            names = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
                )
            ]
            h = hashlib.sha256()
            for name in names:
                rows = sorted(repr(r) for r in conn.execute(f'SELECT * FROM "{name}"'))
                h.update(f"{name}:{rows}".encode())
        finally:
            conn.close()
        return h.hexdigest()

    def close(self) -> None:
        for child in self.procs:
            try:
                child.resume()
            except psutil.Error:
                pass
        for lease, token in [(lease, t) for lease in self.leases for t in self.tokens]:
            try:
                lease.release(token)
            except Exception:  # noqa: BLE001
                pass
        for child in self.procs:
            stop(child.proc)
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


def _noop(txn: object) -> None:
    return None


def _unit(uid: str, job_id: str, key: str):  # type: ignore[no-untyped-def]
    """The data of one unit, as the child writes it: a `sources` row `<job_id>:<key>`."""

    def apply(txn: WriteTxn) -> None:
        name = f"{job_id}:{key}"
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (source_id(uid, name), name, utc_now()),
        )

    return apply


def _stop_heartbeat(lease: WorkerLease, uid: str) -> None:
    """Stall the heartbeat thread of a held lease (the test reaches into the lease)."""
    held = lease._held[uid]
    held.stop.set()
    assert held.thread is not None
    held.thread.join(10)
    assert not held.thread.is_alive()


def _insert_source(store: SqliteCorpusStore, token: LeaseToken, uid: str, name: str) -> None:
    with store.write(name="test.write", lease=token, content=True) as txn:
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (source_id(uid, name), name, utc_now()),
        )
        store.bump_epoch(txn, "document")


# --- STO-190: the acquire procedure --------------------------------------------------------


@pytest.mark.process
def test_acquire_procedure__STO_190(env: Env) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    # A job that ran at generation 5 leaves its number behind (a registry lost and rediscovered).
    queue.enqueue("t", {}, "free")
    old = LeaseToken(env.uid, "wk_old", 5)
    queue.requeue_orphaned(old)  # that holder's step 6: the fence is 5
    set_lease_verifier(lambda token: True)  # that holder's own lease check
    job = queue.claim_next(old)
    assert job is not None
    queue.finish(old, job.job_id, "succeeded", result={}, report={})
    set_lease_verifier(None)
    assert env.row() is None
    assert env.fence() == 5

    lease = env.lease()
    assert lease.holder_id.startswith("wk_")
    first = lease.try_acquire(env.uid)
    assert first.state == "acquired" and first.token is not None
    assert first.token.generation == 6  # no row: 1 + max(fence, jobs.lease_generation)
    assert env.fence() == 6  # raised at step 6 (STO-197)
    assert (first.token.corpus_uid, first.token.holder_id) == (env.uid, lease.holder_id)
    row = env.row()
    assert row is not None
    assert (row["holder_id"], row["generation"], row["holds_os_lock"]) == (lease.holder_id, 6, 1)
    assert row["holder_kind"] == "server" and row["yield_requested"] == 0
    assert row["pid"] and row["host"] and row["process_started_at"] and row["heartbeat_at"]

    again = lease.try_acquire(env.uid)  # step 1
    assert again.state == "held" and again.token == first.token

    other = env.child()
    answer = other.ask("acquire")  # another process
    assert answer["state"] == "held_elsewhere" and answer["generation"] is None
    assert env.row()["generation"] == 6  # type: ignore[index]

    lease.release(first.token)
    row = env.row()
    assert row is not None  # the row stays (STO-196)
    assert (row["holder_id"], row["holds_os_lock"], row["heartbeat_at"]) == (None, 0, None)
    assert row["generation"] == 6
    second = lease.try_acquire(env.uid)  # a released row: generation + 1
    assert second.state == "acquired" and second.token is not None
    assert second.token.generation == 7
    assert env.fence() == 7
    env.tokens.append(second.token)


@pytest.mark.process
def test_hooks_run_when_acquired_and_a_failing_hook_gives_the_lease_back__STO_190(
    env: Env,
) -> None:
    lease = env.lease()
    seen: list[LeaseToken] = []
    lease.on_acquire.append(seen.append)
    token = env.acquire(lease)
    assert seen == [token]

    lease.release(token)

    def broken(_: LeaseToken) -> None:
        raise RuntimeError("hook failed")

    lease.on_acquire.append(broken)
    with pytest.raises(RuntimeError, match="hook failed"):
        lease.try_acquire(env.uid)
    row = env.row()
    assert row is not None and row["holder_id"] is None  # given back, nothing left held
    assert env.child().ask("acquire")["state"] == "acquired"  # and the OS lock is free


@pytest.mark.process
def test_yield_request_reaches_the_holder__STO_190(env: Env) -> None:
    lease = env.lease()
    token = env.acquire(lease)
    assert lease.yield_requested(token) is False
    other = env.child()
    assert other.ask("acquire_yield")["state"] == "held_elsewhere"  # step 4 asks it to yield
    row = env.row()
    assert row is not None and row["yield_requested"] == 1
    deadline = time.monotonic() + 5
    while not lease.yield_requested(token) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert lease.yield_requested(token) is True  # seen at the next heartbeat
    lease.release(token)
    row = env.row()
    assert row is not None and row["yield_requested"] == 0
    token = env.acquire(lease)
    lease.request_yield(env.uid)  # the explicit form
    deadline = time.monotonic() + 5
    while not lease.yield_requested(token) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert lease.yield_requested(token) is True


# --- MST-032: one holder, takeover on exit or lapse ----------------------------------------


@pytest.mark.process
def test_one_holder_per_corpus_takeover_on_exit_or_lapse__MST_032(env: Env) -> None:
    lease = env.lease()
    holder = env.child()
    first = holder.ask("acquire")
    assert first["state"] == "acquired" and first["generation"] == 1

    holder.kill()  # the operating system frees the file lock at once
    started = time.monotonic()
    token = env.acquire(lease)  # step 3 (the heartbeat is still fresh)
    assert time.monotonic() - started < 3
    row = env.row()
    assert row is not None
    assert (row["generation"], row["holds_os_lock"], row["holder_id"]) == (
        2,
        1,
        lease.holder_id,
    )
    lease.release(token)

    stalled = env.child()
    assert stalled.ask("acquire")["generation"] == 3
    stalled.suspend()
    assert lease.try_acquire(env.uid).state == "held_elsewhere"  # a fresh heartbeat
    result, waited = env.acquire_when_possible(lease)  # step 5, after the lapse
    assert result.state == "acquired" and result.token is not None
    assert result.token.generation == 4
    assert waited >= 1.0
    row = env.row()
    assert row is not None and row["holds_os_lock"] == 0 and row["holder_id"] == lease.holder_id
    stalled.resume()
    # The stalled holder finds the lease taken at its next beat and gives its file lock back.
    answer = stalled.wait_until("lost?", "lost", True)
    assert answer["lost"] is True
    row = env.row()
    assert row is not None and row["generation"] == 4  # it did not write the row


# --- MST-031: readers need no lease, writes use WAL ----------------------------------------


@pytest.mark.process
def test_readers_need_no_lease_writes_use_wal__MST_031(env: Env) -> None:
    store = env.store()
    lease = env.lease()
    token = env.acquire(lease)
    readers = [env.child("--reader") for _ in range(3)]
    for reader in readers:
        reader.send("reads 1.5")
    for n in range(40):
        _insert_source(store, token, env.uid, f"s{n}")
        time.sleep(0.02)
    answers = [reader.answer() for reader in readers]
    for answer in answers:
        assert answer["reads"] > 0 and answer["monotonic"] is True
        assert answer["journal_mode"] == "wal"
        assert answer["epoch"] >= 1
    row = env.row()
    assert row is not None
    assert (row["holder_id"], row["generation"]) == (lease.holder_id, 1)  # no reader took a lease
    conn = sqlite3.connect(f"file:{(env.record.path / 'corpus.db').as_posix()}?mode=ro", uri=True)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()


# --- STO-053: content writes need the lease ------------------------------------------------


@pytest.mark.process
def test_content_writes_need_lease__STO_053(env: Env) -> None:
    store = env.store()
    lease = env.lease()  # creating a WorkerLease installs the verifier
    with pytest.raises(LeaseLost):
        with store.write(name="no.token", content=True):
            pass
    with pytest.raises(LeaseLost):
        _insert_source(store, LeaseToken(env.uid, lease.holder_id, 1), env.uid, "x")

    other = env.child()
    held = other.ask("acquire")
    assert held["state"] == "acquired"
    foreign = LeaseToken(env.uid, held["holder_id"], held["generation"])
    with pytest.raises(LeaseLost):  # a token of another process's lease
        _insert_source(store, foreign, env.uid, "y")
    assert other.ask("release")["ok"] is True

    # What any process may do without the lease (STO-053).
    queue = SqliteJobQueue(store, env.cfg)
    job = queue.enqueue("t", {}, "free")
    assert queue.set_control(job.job_id, "pause").state == "paused"
    assert env.registry.create_corpus("beta").corpus_id == "beta"
    conn = connect(env.record.path / "corpus.db", "corpus", mode="write", cfg=env.cfg.snapshot())
    try:
        assert nowait_write(conn, "UPDATE corpus_meta SET value = value WHERE key = 'corpus_id'")
    finally:
        conn.close()

    token = env.acquire(lease)
    _insert_source(store, token, env.uid, "z")  # the holder may
    for bad in (
        LeaseToken(env.uid, lease.holder_id, token.generation + 1),
        LeaseToken(env.uid, "wk_other", token.generation),
        LeaseToken("someone-else", lease.holder_id, token.generation),
    ):
        with pytest.raises(LeaseLost):
            _insert_source(store, bad, env.uid, "w")
    lease.release(token)
    with pytest.raises(LeaseLost):  # released: the same token no longer writes
        _insert_source(store, token, env.uid, "v")


# --- STO-193: three processes race ---------------------------------------------------------


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(110)
def test_three_process_race__STO_193(env: Env) -> None:
    """Three processes acquire, hold and release in a loop; two never hold the lease at once.

    The race is about `worker.lock` among live holders, so the lapse is set far beyond the
    race's 20 s: no holder can be taken over as stalled (acquire step 5) or after an old
    `released_at` (STO-342). With the fixture's `lapse_s = 3`, a heartbeat that waited over 3 s
    for the registry write lock (three racers write it in a tight loop on a 2-core runner)
    let a step-5 takeover in, legitimately (the fence decides every write, STO-197), and the
    superseded holder then read a row naming its successor (CI run 47352929143, Windows)."""
    env.cfg.write_user("data.worker.lapse_s", 60, actor="test")  # read by the children at start
    racers = [env.child() for _ in range(3)]
    for seed, racer in enumerate(racers):
        racer.send(f"race 20 {seed}")
    results = [racer.answer() for racer in racers]
    events = sorted((e for r in results for e in r["events"]), key=lambda e: e[0])
    assert len(events) >= 20
    generations = [e[0] for e in events]
    assert generations == list(range(1, len(events) + 1))  # every acquisition has its own number
    # The registry row named the process inside its interval.
    assert [e for e in events if not e[3]] == [], events
    for before, after in zip(events, events[1:], strict=False):
        assert before[2] <= after[1], "two processes held the lease at once"
    for result in results:
        # `worker.lock` is only ever opened by the lock library (STO-193 b).
        assert result["outside"] == 0
    if sys.platform != "win32":
        # The spy saw the lock library's own opens. On Windows filelock opens the file through
        # NtCreateFile (ctypes), which a Python-level spy cannot see; `outside == 0` still holds.
        assert sum(r["total"] for r in results) > 0
    assert env.row() is not None


# --- STO-194: status, and a running job outlives its holder --------------------------------


@pytest.mark.process
def test_status_heartbeat_age_and_no_worker__STO_194(env: Env) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    lease = env.lease()
    empty = lease.status(env.uid)
    assert (empty.holder_id, empty.generation, empty.heartbeat_age_s) == (None, 0, None)
    assert [n.code for n in empty.notices] == ["STO_NO_WORKER"]

    token = env.acquire(lease)
    time.sleep(1.4)  # one heartbeat
    status = lease.status(env.uid)
    assert status.holder_id == lease.holder_id and status.generation == token.generation
    assert status.heartbeat_age_s is not None and status.heartbeat_age_s < 2
    assert status.notices == ()
    lease.release(token)
    released = lease.status(env.uid)
    assert released.holder_id is None and released.generation == token.generation
    assert [n.code for n in released.notices] == ["STO_NO_WORKER"]

    # A holder that dies: its job stays running, status turns to no worker once the beat lapses.
    job = queue.enqueue("t", {}, "free")
    victim = env.child()
    answer = victim.ask("acquire")
    assert victim.ask("claim")["job_id"] == job.job_id
    victim.kill()
    assert queue.get(job.job_id).state == "running"
    deadline = time.monotonic() + 10
    status = lease.status(env.uid)
    while not status.notices and time.monotonic() < deadline:
        time.sleep(0.3)
        status = lease.status(env.uid)
    assert [n.code for n in status.notices] == ["STO_NO_WORKER"]
    assert status.holder_id == answer["holder_id"]  # lapsed, but still the one named
    assert status.heartbeat_age_s is not None and status.heartbeat_age_s > 3
    assert queue.get(job.job_id).state == "running"  # nobody recovered it yet

    env.acquire(lease)  # step 6 recovers the jobs of older generations
    recovered = queue.get(job.job_id)
    assert recovered.state == "queued" and recovered.crash_resumes == 1
    with pytest.raises(RagError) as unknown:
        lease.status("no-such-corpus")
    assert unknown.value.code == "COR_CORPUS_NOT_FOUND"


# --- STO-195 and STO-196: a stalled holder is fenced ---------------------------------------


@pytest.mark.process
def test_stalled_holder_writes_nothing_after_takeover__STO_195(env: Env) -> None:
    """Case (a) of STO-195: the holder stalls between units."""
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    job = queue.enqueue("t", {"units": 2}, "free")
    a = env.child()
    assert a.ask("acquire")["generation"] == 1
    assert a.ask("claim")["job_id"] == job.job_id
    assert a.ask("unit u1")["result"] == "ok"
    a.suspend()  # between units u1 and u2

    b = env.lease()
    result, _ = env.acquire_when_possible(b)  # step 5; step 6 recovers the job
    assert result.state == "acquired" and result.token is not None
    token_b = result.token
    assert token_b.generation == 2 and env.fence() == 2
    claimed = queue.claim_next(token_b)
    assert claimed is not None and claimed.job_id == job.job_id
    assert queue.done_units(job.job_id) == {"u1"}  # resumed after the completed unit
    queue.checkpoint(
        token_b, job.job_id, "u2", {"unit": "u2"}, _unit(env.uid, job.job_id, "u2"),
        epoch_reason="document",
    )  # fmt: skip
    queue.finish(token_b, job.job_id, "succeeded", result={}, report={})
    after_b = env.digest()

    a.resume()
    a.send("unit u2")
    assert a.answer()["result"] == "LeaseLost"
    assert a.ask("write")["result"] == "LeaseLost"
    answer = a.wait_until("lost?", "threads", 0)
    assert answer["lost"] is True and answer["threads"] == 0  # its heartbeat stopped
    assert env.digest() == after_b  # jobs, job_checkpoints, run_reports, content: unchanged
    row = env.row()
    assert row is not None and (row["holder_id"], row["generation"]) == (b.holder_id, 2)
    assert queue.get(job.job_id).state == "succeeded"
    assert env.units(job.job_id) == ["u1", "u2"]  # every unit committed exactly once


@pytest.mark.process
def test_generation_never_repeats__STO_196(env: Env) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    a = env.child()
    first = a.ask("acquire")
    assert first["generation"] == 1
    a.suspend()

    b = env.child()
    second = b.ask("acquire_wait 25")
    assert (second["state"], second["generation"]) == ("acquired", 2)
    assert b.ask("release")["ok"] is True  # B exits cleanly
    row = env.row()
    assert row is not None and row["holder_id"] is None and row["generation"] == 2

    a.resume()
    a.wait_until("lost?", "lost", True)  # A drops its file lock when its heartbeat sees the loss
    lease = env.lease()
    result, _ = env.acquire_when_possible(lease)
    assert result.state == "acquired" and result.token is not None
    assert result.token.generation == 3  # never 1 or 2 again
    token_c = result.token
    row = env.row()
    assert row is not None and row["generation"] == 3
    assert env.fence() == 3

    claimed_job = queue.enqueue("t", {}, "free")
    assert queue.claim_next(token_c) is not None
    before = env.digest()
    for old in (
        LeaseToken(env.uid, first["holder_id"], 1),
        LeaseToken(env.uid, second["holder_id"], 2),
    ):
        with pytest.raises(LeaseLost):
            queue.checkpoint(old, claimed_job.job_id, "u1", {}, _noop)
    assert a.ask("write")["result"] == "LeaseLost"
    assert env.digest() == before
    lease.release(token_c)
    row = env.row()
    assert row is not None and row["generation"] == 3  # the row survives every release


# --- STO-289: logging ----------------------------------------------------------------------


@pytest.mark.process
def test_lease_and_storage_logging__STO_289(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    lease = env.lease()

    def records(level: int, word: str) -> list[logging.LogRecord]:
        return [
            r
            for r in caplog.records
            if r.name == LOGGER and r.levelno == level and word in r.getMessage()
        ]

    token = env.acquire(lease)
    (acquired,) = records(logging.INFO, "acquired")
    text = acquired.getMessage()
    assert env.uid in text and lease.holder_id in text and "generation=1" in text
    lease.release(token)
    assert len(records(logging.INFO, "released")) == 1
    token = env.acquire(lease)
    lease.release(token, yielded=True)
    assert len(records(logging.INFO, "yielded")) == 1

    stalled = env.child()
    old = stalled.ask("acquire")["generation"]
    stalled.suspend()
    result, _ = env.acquire_when_possible(lease)
    assert result.token is not None
    (taken,) = records(logging.INFO, "taken over")
    assert f"old_generation={old}" in taken.getMessage()
    assert f"generation={result.token.generation}" in taken.getMessage()
    stalled.resume()

    # A lost lease is a warning. Take the row away by hand.
    env.sql(
        "UPDATE worker_leases SET holder_id = 'wk_usurper', generation = generation + 1"
        " WHERE corpus_uid = ?",
        (env.uid,),
    )
    deadline = time.monotonic() + 6
    while not lease.lost(result.token) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert lease.lost(result.token) is True
    assert len(records(logging.WARNING, "lost")) == 1
    for record in caplog.records:
        if record.name == LOGGER:
            assert str(env.data_home) not in record.getMessage()
            assert "é" not in record.getMessage()


@pytest.mark.process
def test_verifier_looks_at_the_registry_when_its_last_look_is_old__STO_053(env: Env) -> None:
    """A holder whose lease was taken cannot keep writing content, even before its heartbeat
    notices: the verifier reads the row again once its last look is half a second old."""
    store = env.store()
    lease = env.lease()
    token = env.acquire(lease)
    env.sql(
        "UPDATE worker_leases SET holder_id = 'wk_usurper', generation = generation + 1"
        " WHERE corpus_uid = ?",
        (env.uid,),
    )
    time.sleep(0.7)
    with pytest.raises(LeaseLost):
        _insert_source(store, token, env.uid, "late")
    assert lease.lost(token) is True


# --- STO-195 (b), STO-197: a stall inside a unit, and a stale holder that meets the fence -----


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(120)
def test_holder_stalled_inside_a_unit_commits_before_the_successor__STO_195(env: Env) -> None:
    """Case (b) of STO-195 across processes: A stalls inside its unit's write transaction, so
    B's step 6 waits for A's write lock; A's unit commits before B's fence raise, and A's next
    write is refused."""
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    job = queue.enqueue("t", {}, "free")
    a = env.child()
    assert a.ask("acquire")["generation"] == 1
    assert a.ask("claim")["job_id"] == job.job_id
    assert a.ask("unit u1")["result"] == "ok"
    a.send("unit_hold u2")
    assert a.answer() == {"holding": "u2"}  # inside the unit's write transaction
    a.suspend()

    b = env.child()
    b.send("acquire_wait 60")
    deadline = time.monotonic() + 30
    while (env.row() or {}).get("generation") != 2:  # B's step 5 committed in the registry
        assert time.monotonic() < deadline, "B did not take the registry lease"
        time.sleep(0.1)
    time.sleep(0.5)
    assert env.fence() == 1  # B's step 6 waits for A's write lock
    assert queue.get(job.job_id).state == "running"

    a.resume()
    a.send("go")  # A's unit ends; its transaction commits before B's raise
    assert a.answer()["result"] == "ok"
    answer_b = b.answer()
    assert (answer_b["state"], answer_b["generation"]) == ("acquired", 2)
    assert env.fence() == 2
    recovered = queue.get(job.job_id)
    assert (recovered.state, recovered.crash_resumes) == ("queued", 1)
    assert queue.done_units(job.job_id) == {"u1", "u2"}
    after_raise = env.digest()

    assert a.ask("unit u3")["result"] == "LeaseLost"
    assert a.ask("write")["result"] == "LeaseLost"
    assert env.digest() == after_raise  # A commits nothing after B's raise

    assert b.ask("claim")["job_id"] == job.job_id
    assert b.ask("unit u3")["result"] == "ok"
    assert b.ask("finish")["result"] == "ok"
    assert queue.get(job.job_id).state == "succeeded"
    assert env.units(job.job_id) == ["u1", "u2", "u3"]  # every unit committed exactly once
    answer = a.wait_until("lost?", "threads", 0)
    assert answer["lost"] is True


@pytest.mark.process
def test_stale_holder_that_meets_the_fence_frees_the_lock__STO_195__STO_197(env: Env) -> None:
    """A holder past its own lease check, held before `BEGIN IMMEDIATE`, resumes after a
    successor's fence raise: the fence check inside its transaction refuses the unit, and it
    gives `worker.lock` back (R3-F11)."""
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    job = queue.enqueue("t", {}, "free")
    a = env.child()
    assert a.ask("acquire")["generation"] == 1
    assert a.ask("claim")["job_id"] == job.job_id
    assert a.ask("unit u1")["result"] == "ok"
    assert a.ask("stop_beat")["ok"] is True  # no heartbeat can tell A of the loss
    a.send("unit_gate u2")
    assert a.answer() == {"gate": True}  # past the lease check, before BEGIN IMMEDIATE

    b = env.lease()
    result, _ = env.acquire_when_possible(b)  # step 5 after the lapse; step 6 raises the fence
    assert result.state == "acquired" and result.token is not None
    assert result.token.generation == 2 and env.fence() == 2
    assert queue.get(job.job_id).state == "queued"  # recovered by B's step 6
    b.release(result.token)  # B exits cleanly; A still holds worker.lock
    assert b.try_acquire(env.uid).state == "held_elsewhere"
    before = env.digest()

    a.send("go")
    assert a.answer()["result"] == "LeaseLost"  # the fence check inside A's transaction
    assert env.digest() == before
    assert env.units(job.job_id) == ["u1"]
    assert a.ask("locked?")["locked"] is False  # A gave worker.lock back
    answer = a.ask("lost?")
    assert answer["lost"] is True and answer["threads"] == 0
    again = b.try_acquire(env.uid)  # step 3: the lock is free now
    assert again.state == "acquired" and again.token is not None
    env.tokens.append(again.token)
    assert again.token.generation == 3


# --- STO-196: a lost registry row --------------------------------------------------------------


@pytest.mark.process
def test_lost_registry_row_never_reissues_a_generation__STO_196(env: Env) -> None:
    lease = env.lease()
    for expected in range(1, 6):
        token = env.acquire(lease)
        assert token.generation == expected
        lease.release(token)
    assert env.fence() == 5
    assert env.corpus_rows("SELECT COALESCE(MAX(lease_generation), 0) FROM jobs") == [(0,)]
    env.sql("DELETE FROM worker_leases WHERE corpus_uid = ?", (env.uid,))  # a lost registry
    token = env.acquire(lease)
    assert token.generation == 6  # 1 + the stored fence; no job holds a number
    row = env.row()
    assert row is not None and row["generation"] == 6
    assert env.fence() == 6


# --- STO-190 steps 3, 5 and 6 ------------------------------------------------------------------


@pytest.mark.process
def test_unreadable_corpus_values_write_nothing__STO_190(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    lease = env.lease()

    def unreadable(corpus_uid: str) -> tuple[int, int]:
        raise make_error("STO_DB_CORRUPT")

    monkeypatch.setattr(lease, "_corpus_values", unreadable)
    with pytest.raises(RagError) as err:  # step 3
        lease.try_acquire(env.uid)
    assert err.value.code == "STO_DB_CORRUPT"
    assert env.row() is None  # nothing written to the registry
    assert env.lock_held_here() is False  # and the lock was given back

    other = env.child()
    assert other.ask("acquire")["generation"] == 1
    other.suspend()
    time.sleep(3.5)  # past the lapse time: step 5 applies
    before = env.row()
    with pytest.raises(RagError):
        lease.try_acquire(env.uid)
    assert env.row() == before  # step 5 wrote nothing either
    other.resume()


@pytest.mark.process
def test_step_6_busy_is_retried_at_each_heartbeat__STO_190(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    lease = env.lease()
    calls: list[float] = []
    real = SqliteJobQueue.requeue_orphaned

    def busy_twice(self: SqliteJobQueue, token: LeaseToken) -> list[str]:
        calls.append(time.monotonic())
        if len(calls) < 3:
            raise make_error("STO_DB_BUSY")
        return real(self, token)

    monkeypatch.setattr(SqliteJobQueue, "requeue_orphaned", busy_twice)
    token = env.acquire(lease)
    assert len(calls) == 3
    assert calls[2] - calls[0] >= 1.5  # one heartbeat interval (1 s) between tries
    assert env.fence() == token.generation


@pytest.mark.process
def test_step_6_below_the_fence_gives_the_lease_up__STO_195(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = env.store()
    with store.write(name="test.fence") as txn:  # another holder raised it meanwhile
        txn.execute("UPDATE corpus_meta SET value = '5' WHERE key = 'lease_generation'")
    lease = env.lease()
    caplog.set_level(logging.WARNING, logger=LOGGER)
    monkeypatch.setattr(lease, "_corpus_values", lambda corpus_uid: (0, 0))  # read before it
    result = lease.try_acquire(env.uid)
    assert result == AcquireResult("held_elsewhere", None)
    row = env.row()
    assert row is not None and row["holder_id"] is None  # the Release update ran
    assert row["generation"] == 1 and env.fence() == 5
    assert env.lock_held_here() is False
    assert any("lost" in r.getMessage() for r in caplog.records)
    monkeypatch.undo()
    token = env.acquire(lease)
    assert token.generation == 6  # 1 + max(row 1, fence 5, jobs 0)


# --- STO-198: a lapsed holder makes no write --------------------------------------------------


@pytest.mark.process
def test_lapsed_holder_renews_before_a_content_write__STO_198(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    store = env.store()
    lease = env.lease()
    token = env.acquire(lease)
    _stop_heartbeat(lease, env.uid)
    row = env.row()
    assert row is not None
    first_beat = row["heartbeat_at"]
    time.sleep(2.3)  # past lapse_s - heartbeat_s (2 s), within lapse_s (3 s)
    _insert_source(store, token, env.uid, "renewed")
    row = env.row()
    assert row is not None and row["heartbeat_at"] > first_beat  # it renewed, then wrote
    assert env.corpus_rows("SELECT canonical_uri FROM sources") == [("renewed",)]

    time.sleep(3.5)  # past the lapse time: another process takes over (step 5)
    successor = env.child()
    answer = successor.ask("acquire")
    assert (answer["state"], answer["generation"]) == ("acquired", 2)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.corpus")
    before = env.digest()
    with pytest.raises(LeaseLost):
        _insert_source(store, token, env.uid, "late")
    assert env.digest() == before  # nothing written
    assert lease.lost(token) is True
    # The renewal refused it before any transaction: the fence was never asked.
    assert not [r for r in caplog.records if r.name == "retrellysrag.storage.corpus"]
    assert env.lock_held_here() is False


@pytest.mark.process
def test_wall_clock_jump_renews_before_writing__STO_198(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    lease = env.lease()
    token = env.acquire(lease)
    _stop_heartbeat(lease, env.uid)
    beats: list[datetime] = []
    real_beat = lease._beat

    def counting(held: object) -> bool:
        beats.append(lease_module._wall_now())
        return real_beat(held)  # type: ignore[arg-type]

    monkeypatch.setattr(lease, "_beat", counting)
    jump = datetime.now(UTC) + timedelta(seconds=100)  # a laptop sleep, as the wall clock sees it
    monkeypatch.setattr(lease_module, "_wall_now", lambda: jump)
    _insert_source(store, token, env.uid, "after-jump")
    assert beats == [jump]
    row = env.row()
    assert row is not None and row["heartbeat_at"] == to_utc_text(jump)

    later = jump + timedelta(seconds=100)
    monkeypatch.setattr(lease_module, "_wall_now", lambda: later)
    queue.enqueue("t", {}, "free")
    assert queue.claim_next(token) is not None  # a claim renews first too
    assert beats == [jump, later]


@pytest.mark.process
def test_a_stale_row_is_not_confirmation__STO_198(env: Env) -> None:
    store = env.store()
    lease = env.lease()
    token = env.acquire(lease)
    _stop_heartbeat(lease, env.uid)
    old = to_utc_text(datetime.now(UTC) - timedelta(seconds=10))
    env.sql("UPDATE worker_leases SET heartbeat_at = ? WHERE corpus_uid = ?", (old, env.uid))
    time.sleep(0.7)  # the lease check reads the row again
    _insert_source(store, token, env.uid, "x")
    row = env.row()
    assert row is not None and row["heartbeat_at"] > old  # renewed, not taken as confirmation


@pytest.mark.process
@pytest.mark.parametrize(
    "failure",
    [
        lambda: make_error("STO_DB_BUSY"),
        lambda: make_error("STO_REGISTRY_READONLY"),
        lambda: sqlite3.OperationalError("disk I/O error"),
    ],
    ids=["busy", "readonly", "sqlite"],
)
def test_a_renewal_that_fails_is_a_lost_lease__STO_198__STO_195(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: object,
) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    lease = env.lease()
    token = env.acquire(lease)
    queue.enqueue("t", {}, "free")
    _stop_heartbeat(lease, env.uid)

    def failing(held: object) -> bool:
        raise failure()  # type: ignore[operator]

    monkeypatch.setattr(lease, "_beat", failing)
    jump = datetime.now(UTC) + timedelta(seconds=100)  # past the margin: the write renews first
    monkeypatch.setattr(lease_module, "_wall_now", lambda: jump)
    caplog.set_level(logging.WARNING, logger=LOGGER)
    before = env.digest()
    with pytest.raises(LeaseLost):  # S1-F2: not the registry error itself
        queue.claim_next(token)
    with pytest.raises(LeaseLost):
        _insert_source(store, token, env.uid, "late")
    assert env.digest() == before  # nothing written
    assert lease.lost(token) is True
    # Given up the usual way (STO-195): the Release update ran and `worker.lock` is free.
    row = env.row()
    assert row is not None and row["holder_id"] is None
    assert env.lock_held_here() is False
    assert [r for r in caplog.records if "renewal failed" in r.getMessage()]
