"""Several processes on one data home (M0 plan Task 19; spec 02 STO-230, STO-233).

The STO-233 run here is 3 writers and 3 readers with 300 rows each. The 30,000-row form of
research 04 is a benchmark (Task 28), run only with the owner's permission.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.model.ids import source_id
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import SqliteJobQueue
from tests.support import timing
from tests.support.lease_kit import LeaseEnv, lease_env
from tests.support.procs import close_stdin, finish, read_line, run_py, stop, wait_for, write_locked
from tests.support.store_fixtures import make_corpus, make_registry

READS = 100  # reads each reader child makes
READERS_WAIT_S = 60.0  # [CAL] a reader the holder blocked is ended and reported as a failure


@pytest.fixture
def procs() -> Iterator[list[subprocess.Popen[str]]]:
    started: list[subprocess.Popen[str]] = []
    try:
        yield started
    finally:
        stop(*started)


def last_json(out: str) -> dict:
    return json.loads(out.strip().splitlines()[-1])


@pytest.fixture
def env(data_home: Path) -> Iterator[LeaseEnv]:
    yield from lease_env(data_home)


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_readers_not_blocked_by_holder__STO_230(env: LeaseEnv) -> None:
    """Readers finish while the lease holder keeps a corpus write transaction open (STO-230).
    A child acquires the lease, claims a job and holds the write transaction of one unit
    (`unit_hold`) until told to go; the test confirms the write lock is held, runs three reader
    processes to completion (every read answered, no error), confirms the lock is still held,
    and only then lets the unit commit, while the test process holds a read transaction open:
    the commit completes, that reader keeps its snapshot, and a new read sees the row. A reader
    the holder blocked could not finish, or would fail on the busy timeout, while the lock was
    held; a holder a reader blocked could not commit; the checks are those events, not a time. The
    longest read each reports (`max_ms`) is printed for diagnosis only: a descheduled reader on
    a loaded runner exceeds any bound a wall clock gives (CI run 48497913529)."""
    corpus_db = env.record.path / "corpus.db"
    job = SqliteJobQueue(env.store(), env.cfg).enqueue("t", {}, "free")
    holder = env.child()
    assert holder.ask("acquire")["state"] == "acquired"
    assert holder.ask("claim")["job_id"] == job.job_id
    holder.send("unit_hold u1")
    assert holder.answer() == {"holding": "u1"}  # inside the unit's corpus write transaction
    assert write_locked(corpus_db)

    readers = [
        run_py("mp_child", "read_corpus", str(env.data_home), "alpha", str(READS), "0.02")
        for _ in range(3)
    ]
    try:
        wait_for(
            lambda: all(r.poll() is not None for r in readers),
            timeout=READERS_WAIT_S,
            what="the readers to finish while the holder holds the write lock",
        )
        results = [last_json(finish(r)[0]) for r in readers]
    finally:
        stop(*readers)
    print(f"STO-230: longest reads {[r['max_ms'] for r in results]} ms (diagnostic only)")
    assert [r["errors"] for r in results] == [0, 0, 0]
    assert [r["reads"] for r in results] == [READS] * 3
    assert write_locked(corpus_db), "the holder's write transaction ended while the readers read"

    # The holder commits while a reader keeps its snapshot open: the commit completes, and the
    # open reader still sees the snapshot it started with. A rollback journal passes the part
    # above (a reader may share a RESERVED lock) but fails here: its commit waits for the
    # reader's SHARED lock and ends busy.
    unit_row = ("SELECT source_id FROM sources WHERE source_id = ?",
                (source_id(env.uid, f"{job.job_id}:u1"),))  # fmt: skip
    reader = SqliteCorpusStore.open(env.record, "read", env.cfg)
    try:
        with reader.read() as txn:
            assert txn.query(*unit_row) == []  # the held unit is not committed
            holder.send("go")  # the unit commits only now
            assert holder.answer() == {"result": "ok"}
            assert not write_locked(corpus_db)
            assert txn.query(*unit_row) == []  # the reader keeps its snapshot
        with reader.read() as txn:
            assert txn.query(*unit_row) != []  # a new read sees the commit
    finally:
        reader.close()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_concurrent_registry_and_job_writers__STO_233(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    registry, cfg = make_registry(data_home, **timing.worker_overrides())
    make_corpus(registry, "alpha")
    per_kind = 100  # 100 approvals, 100 job enqueues and 100 controls: 300 rows per writer
    readers = [run_py("mp_child", "read_mix", str(data_home), "alpha") for _ in range(3)]
    procs.extend(readers)
    for reader in readers:
        assert read_line(reader) == "ready"
    writers = [
        run_py("mp_child", "write_mix", str(data_home), "alpha", str(per_kind)) for _ in range(3)
    ]
    procs.extend(writers)
    started = time.monotonic()
    results = [last_json(finish(w, timeout=120)[0]) for w in writers]
    elapsed = time.monotonic() - started
    for reader in readers:
        close_stdin(reader)
    reads = [last_json(finish(r, timeout=60)[0]) for r in readers]
    print(f"STO-233: 3 writers and 3 readers, {3 * 3 * per_kind} rows in {elapsed:.1f} s, "
          f"reader reads {[r['reads'] for r in reads]}")  # fmt: skip
    assert [r["errors"] for r in results] == [0, 0, 0]
    assert [r["rows"] for r in results] == [3 * per_kind] * 3
    assert [r["errors"] for r in reads] == [0, 0, 0]
    assert all(r["reads"] > 0 for r in reads)
    conn = sqlite3.connect(f"file:{(data_home / 'registry.db').as_posix()}?mode=ro", uri=True)
    try:
        approvals = conn.execute("SELECT count(*) FROM pending_approvals").fetchone()[0]
    finally:
        conn.close()
    assert approvals == 3 * per_kind
    with SqliteCorpusStore.open(registry.get_corpus("alpha"), "read", cfg) as store:
        jobs = SqliteJobQueue(store, cfg).list()
    assert len(jobs) == 3 * per_kind
    assert {j.state for j in jobs} == {"paused"}  # every control request took effect
