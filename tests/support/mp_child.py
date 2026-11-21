"""Child processes of the multi-process storage tests (M0 plan Task 19).

    python -m tests.support.mp_child enqueue <data_home> <corpus_id> <kind> <params_json> <cost>
    python -m tests.support.mp_child read_corpus <data_home> <corpus_id> <reads> <pause_s>
    python -m tests.support.mp_child write_mix <data_home> <corpus_id> <per_kind>
    python -m tests.support.mp_child read_mix <data_home> <corpus_id>

Each prints `ready`, does its work and prints one JSON line. `read_mix` runs until its standard
input is closed.

* `enqueue`: one job, prints its id, ends (no process stays alive; MST-033).
* `read_corpus`: `reads` read transactions of a corpus, `pause_s` apart; prints `reads`, `max_ms`
  (the longest one, begin to last row) and `errors` (STO-230).
* `write_mix`: `per_kind` registry approvals, job enqueues and job controls; prints `rows`,
  `errors` and `seconds` (STO-233).
* `read_mix`: the registry list and the job list in a loop; prints `reads` and `errors`.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import SqliteJobQueue
from tests.support.store_fixtures import make_registry


def _say(**fields: object) -> None:
    print(json.dumps(fields), flush=True)


def _enqueue(data_home: Path, corpus_id: str, kind: str, params: str, cost: str) -> None:
    registry, cfg = make_registry(data_home)
    with SqliteCorpusStore.open(registry.get_corpus(corpus_id), "write", cfg) as store:
        job = SqliteJobQueue(store, cfg).enqueue(kind, json.loads(params), cost)  # type: ignore[arg-type]
    _say(job_id=job.job_id)


def _read_corpus(data_home: Path, corpus_id: str, reads: int, pause_s: float) -> None:
    registry, cfg = make_registry(data_home)
    errors = 0
    worst = 0.0
    with SqliteCorpusStore.open(registry.get_corpus(corpus_id), "read", cfg) as store:
        print("ready", flush=True)
        for _ in range(reads):
            started = time.perf_counter()
            try:
                with store.read() as txn:
                    txn.query("SELECT epoch FROM index_epoch WHERE id = 1")
                    txn.query("SELECT count(*) FROM sources")
                    txn.query("SELECT count(*) FROM jobs")
            except Exception:  # noqa: BLE001
                errors += 1
            worst = max(worst, time.perf_counter() - started)
            time.sleep(pause_s)
    _say(reads=reads, max_ms=round(worst * 1000, 2), errors=errors)


def _write_mix(data_home: Path, corpus_id: str, per_kind: int) -> None:
    registry, cfg = make_registry(data_home)
    rows = errors = 0
    started = time.perf_counter()
    with SqliteCorpusStore.open(registry.get_corpus(corpus_id), "write", cfg) as store:
        queue = SqliteJobQueue(store, cfg)
        print("ready", flush=True)
        for number in range(per_kind):
            try:
                registry.record_pending_approval(
                    kind="tool_call",
                    tool="test_tool",
                    parameters={"n": number},
                    summary="a test approval",
                    requested_by="test",
                )
                rows += 1
                job = queue.enqueue("count_units", {"units": 1}, "free")
                rows += 1
                queue.set_control(job.job_id, "pause")
                rows += 1
            except Exception:  # noqa: BLE001
                errors += 1
    _say(rows=rows, errors=errors, seconds=round(time.perf_counter() - started, 2))


def _read_mix(data_home: Path, corpus_id: str) -> None:
    registry, cfg = make_registry(data_home)
    done = threading.Event()
    reads = errors = 0

    def wait() -> None:
        sys.stdin.read()
        done.set()

    threading.Thread(target=wait, name="stdin-wait").start()
    with SqliteCorpusStore.open(registry.get_corpus(corpus_id), "read", cfg) as store:
        queue = SqliteJobQueue(store, cfg)
        print("ready", flush=True)
        while not done.is_set():
            try:
                registry.list_corpora()
                queue.list()
                reads += 1
            except Exception:  # noqa: BLE001
                errors += 1
            time.sleep(0.005)
    _say(reads=reads, errors=errors)


if __name__ == "__main__":
    mode, home, corpus, *rest = sys.argv[1:]
    if mode == "enqueue":
        _enqueue(Path(home), corpus, *rest)
    elif mode == "read_corpus":
        _read_corpus(Path(home), corpus, int(rest[0]), float(rest[1]))
    elif mode == "write_mix":
        _write_mix(Path(home), corpus, int(rest[0]))
    elif mode == "read_mix":
        _read_mix(Path(home), corpus)
    else:
        raise SystemExit(f"unknown mode {mode}")
