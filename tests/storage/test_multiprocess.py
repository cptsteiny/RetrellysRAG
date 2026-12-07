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

from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import SqliteJobQueue
from tests.support.procs import close_stdin, finish, read_line, run_py, stop
from tests.support.store_fixtures import make_registry

FAST = {
    "data__worker__heartbeat_s": 1,
    "data__worker__lapse_s": 3,
    "data__worker__election_poll_s": 2,
}


@pytest.fixture
def procs() -> Iterator[list[subprocess.Popen[str]]]:
    started: list[subprocess.Popen[str]] = []
    try:
        yield started
    finally:
        stop(*started)


def last_json(out: str) -> dict:
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.serial
@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_readers_not_blocked_by_holder__STO_230(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    registry, cfg = make_registry(data_home, **FAST)
    record = registry.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        queue = SqliteJobQueue(store, cfg)
        job = queue.enqueue("count_units", {"units": 80, "sleep_s": 0.1}, "free")
        holder = run_py("worker_entry", "--data-home", str(data_home), "--corpus", "alpha",
                        "--idle-exit", "never")  # fmt: skip
        procs.append(holder)
        assert read_line(holder) == "started"
        deadline = time.monotonic() + 60
        while len(queue.done_units(job.job_id)) < 2:  # the holder is writing
            assert time.monotonic() < deadline, "the holder did not start"
            time.sleep(0.1)
        readers = [
            run_py("mp_child", "read_corpus", str(data_home), "alpha", "100", "0.02")
            for _ in range(3)
        ]
        procs.extend(readers)
        results = [last_json(finish(r, timeout=90)[0]) for r in readers]
        for result in results:
            assert result["errors"] == 0
            assert result["reads"] == 100
            assert result["max_ms"] <= 100, f"a reader waited {result['max_ms']} ms"
        assert queue.get(job.job_id).state == "running"  # the holder was still writing
    finally:
        store.close()


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.timeout(150)
def test_concurrent_registry_and_job_writers__STO_233(
    data_home: Path, procs: list[subprocess.Popen[str]]
) -> None:
    registry, cfg = make_registry(data_home, **FAST)
    registry.create_corpus("alpha")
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
