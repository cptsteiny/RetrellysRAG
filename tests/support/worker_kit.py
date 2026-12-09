"""The worker test kit: the loop on a thread, the environment of the worker tests and the
worker's tick at the test timings (I1 plan Task 9; concurrency audit, "Fixture-scope and
helper changes", items 1 and 5).

- `Loop` runs `run_worker` on a thread of the test process; `finish` stops and joins it.
- `WorkerEnv` holds corpora configured with the test timings of `tests/support/timing.py`,
  a write store and a job queue for each, and every loop and child process a test starts;
  `worker_env` is the body of a `make_env` fixture that closes them all.
- `TICK_S` is the loop's tick at the test election poll; `POLL_PASSES` is the number of
  passes that cover one election poll. A negative check of the worker waits for passes of the
  loop (`tests.support.lease_kit.WorkerSteps`), not for seconds (choice 5).
"""

from __future__ import annotations

import sqlite3
import subprocess
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import worker as worker_module
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import SqliteJobQueue
from retrellysrag.storage.worker import JobHandler, WorkerExit, run_worker
from tests.support import timing
from tests.support.job_kinds import make_kinds
from tests.support.procs import read_line, run_py, stop
from tests.support.store_fixtures import make_corpus, make_registry, settings_for

# The worker's tick (`_Runner.tick_s`) at the test election poll: a quarter of the poll,
# within the worker's own bounds.
TICK_S = min(max(timing.ELECTION_POLL_S / 4, worker_module.MIN_TICK_S), worker_module.MAX_TICK_S)
POLL_PASSES = round(timing.ELECTION_POLL_S / TICK_S)  # passes of the loop in one election poll
JOIN_S = 30.0  # [CAL] how long `finish` waits for the loop to end


class Loop:
    """`run_worker` on a thread of the test process, named `test-worker`. `finish` stops it
    and returns its result (or raises the error the loop raised)."""

    def __init__(self, data_home: Path, kinds: Mapping[str, JobHandler], **kwargs: object) -> None:
        self.stop = threading.Event()
        self.result: WorkerExit | None = None
        self.error: BaseException | None = None
        settings = settings_for(data_home)

        def target() -> None:
            try:
                self.result = run_worker(
                    settings,
                    kinds=kinds,
                    stop=self.stop,
                    **kwargs,  # type: ignore[arg-type]
                )
            except BaseException as exc:  # noqa: BLE001 - raised again by `finish`
                self.error = exc

        self.thread = threading.Thread(target=target, name="test-worker")
        self.thread.start()

    def finish(self, timeout: float = JOIN_S) -> WorkerExit:
        self.stop.set()
        return self.join(timeout)

    def join(self, timeout: float = JOIN_S) -> WorkerExit:
        """Wait for the loop to end by itself (idle exit) or by `stop`."""
        self.thread.join(timeout)
        assert not self.thread.is_alive(), "the worker loop did not end"
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


@dataclass
class WorkerEnv:
    data_home: Path
    registry: object
    cfg: object
    records: dict[str, CorpusRecord]
    stores: dict[str, SqliteCorpusStore]
    queues: dict[str, SqliteJobQueue]
    procs: list[subprocess.Popen[str]] = field(default_factory=list)
    loops: list[Loop] = field(default_factory=list)

    def rows(self, name: str, sql: str, params: tuple = ()) -> list[tuple]:
        with self.stores[name].read() as txn:
            return txn.query(sql, params)

    def state(self, name: str, job_id: str) -> str:
        return self.queues[name].get(job_id).state

    def lease_rows(self) -> dict[str, tuple]:
        conn = sqlite3.connect(
            f"file:{(self.data_home / 'registry.db').as_posix()}?mode=ro", uri=True, timeout=30
        )
        try:
            found = conn.execute(
                "SELECT corpus_uid, holder_id, generation, holds_os_lock FROM worker_leases"
            ).fetchall()
        finally:
            conn.close()
        return {r[0]: r[1:] for r in found}

    def holder(self, name: str = "alpha") -> str | None:
        """The holder id of the corpus's lease row (None when nobody holds it)."""
        return self.lease_rows()[self.records[name].corpus_uid][0]

    def ask_yield(self) -> None:
        """Another process asks the holder to yield (`yield_requested`, STO-191)."""
        conn = sqlite3.connect(self.data_home / "registry.db", timeout=30)
        try:
            conn.execute("UPDATE worker_leases SET yield_requested = 1")
            conn.commit()
        finally:
            conn.close()

    def worker(self, *args: str) -> subprocess.Popen[str]:
        """A `tests.support.worker_entry` process on this data home."""
        proc = run_py("worker_entry", "--data-home", str(self.data_home), *args)
        self.procs.append(proc)
        assert read_line(proc) == "started"
        return proc

    def loop(self, kinds: Mapping[str, JobHandler] | None = None, **kwargs: object) -> Loop:
        """The loop on a thread with `kinds` (the test kinds of `job_kinds` by default)."""
        started = Loop(self.data_home, kinds or make_kinds(self.data_home), **kwargs)
        self.loops.append(started)
        return started

    def close(self) -> None:
        for loop in self.loops:
            loop.stop.set()
        for loop in self.loops:
            loop.thread.join(JOIN_S)
        stop(*self.procs)
        for store in self.stores.values():
            store.close()


def worker_env(data_home: Path) -> Iterator[Callable[..., WorkerEnv]]:
    """The body of a `make_env` fixture: `build(names, **overrides)` makes the corpora `names`
    with the test timings and the user values `overrides` (`__` for `.`); every environment is
    closed when the test ends."""
    made: list[WorkerEnv] = []

    def build(names: tuple[str, ...] = ("alpha",), **overrides: object) -> WorkerEnv:
        registry, cfg = make_registry(data_home, **timing.worker_overrides(), **overrides)
        records = {n: make_corpus(registry, n) for n in names}
        stores = {n: SqliteCorpusStore.open(r, "write", cfg) for n, r in records.items()}
        queues = {n: SqliteJobQueue(s, cfg) for n, s in stores.items()}
        env = WorkerEnv(data_home, registry, cfg, records, stores, queues)
        made.append(env)
        return env

    try:
        yield build
    finally:
        for env in made:
            env.close()
