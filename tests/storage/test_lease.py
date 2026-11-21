"""The worker lease (M0 plan Task 17; spec 02 section 12, STO-190 to STO-196, STO-053).

Process tests use `heartbeat_s=1`, `lapse_s=3`, `election_poll_s=2` in the data home's
`config.toml`. The children are `tests.support.lease_holder`. A child is always resumed and
killed in `finally`.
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
from pathlib import Path

import psutil
import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import source_id
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import AcquireResult, WorkerLease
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


def _insert_source(store: SqliteCorpusStore, token: LeaseToken, uid: str, name: str) -> None:
    with store.write(name="test.write", lease=token, content=True) as txn:
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (source_id(uid, name), name, utc_now()),
        )
        store.bump_epoch(txn, "document")


# --- STO-190: the acquire procedure --------------------------------------------------------


def test_acquire_procedure__STO_190(env: Env) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    # A job that ran at generation 5 leaves its number behind (a registry lost and rediscovered).
    queue.enqueue("t", {}, "free")
    old = LeaseToken(env.uid, "wk_old", 5)
    job = queue.claim_next(old)
    assert job is not None
    queue.finish(old, job.job_id, "succeeded", result={}, report={})
    assert env.row() is None

    lease = env.lease()
    assert lease.holder_id.startswith("wk_")
    first = lease.try_acquire(env.uid)
    assert first.state == "acquired" and first.token is not None
    assert first.token.generation == 6  # no row: 1 + max(jobs.lease_generation)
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
    env.tokens.append(second.token)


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


@pytest.mark.slow
@pytest.mark.timeout(110)
def test_three_process_race__STO_193(env: Env) -> None:
    racers = [env.child() for _ in range(3)]
    for seed, racer in enumerate(racers):
        racer.send(f"race 20 {seed}")
    results = [racer.answer() for racer in racers]
    events = sorted((e for r in results for e in r["events"]), key=lambda e: e[0])
    assert len(events) >= 20
    generations = [e[0] for e in events]
    assert generations == list(range(1, len(events) + 1))  # every acquisition has its own number
    assert all(e[3] for e in events)  # the registry row named the process inside its interval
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

    lease.on_acquire.append(queue.requeue_orphaned)
    env.acquire(lease)
    recovered = queue.get(job.job_id)
    assert recovered.state == "queued" and recovered.crash_resumes == 1
    with pytest.raises(RagError) as unknown:
        lease.status("no-such-corpus")
    assert unknown.value.code == "COR_CORPUS_NOT_FOUND"


# --- STO-195 and STO-196: a stalled holder is fenced ---------------------------------------


def test_stalled_holder_writes_nothing_after_takeover__STO_195(env: Env) -> None:
    store = env.store()
    queue = SqliteJobQueue(store, env.cfg)
    job = queue.enqueue("t", {"units": 2}, "free")
    a = env.child()
    assert a.ask("acquire")["generation"] == 1
    assert a.ask("claim")["job_id"] == job.job_id
    assert a.ask("unit u1")["result"] == "ok"
    a.suspend()  # in the middle of unit u2

    b = env.lease()
    b.on_acquire.append(queue.requeue_orphaned)
    result, _ = env.acquire_when_possible(b)
    assert result.state == "acquired" and result.token is not None
    token_b = result.token
    assert token_b.generation == 2
    claimed = queue.claim_next(token_b)
    assert claimed is not None and claimed.job_id == job.job_id
    assert queue.done_units(job.job_id) == {"u1"}  # resumed after the completed unit
    queue.checkpoint(token_b, job.job_id, "u2", {"unit": "u2"}, _noop)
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
