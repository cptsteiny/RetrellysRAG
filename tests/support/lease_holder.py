"""Child process for the worker-lease tests (M0 plan Task 17).

    python -m tests.support.lease_holder <data_home> <corpus_uid> [--reader]

It prints `ready`, then answers one command per line on standard input with one JSON line.
`--reader` opens the corpus read-only and creates no `WorkerLease`. An acquire runs step 6
itself (the fence raise and the recovery of older jobs, STO-190, STO-197). At the end of
standard input the child releases what it holds and exits. Every open of `worker.lock` is
counted (STO-193 b): only the lock library may open that file.

A unit writes one `sources` row named `<job_id>:<key>` with its checkpoint, so a test can see
which process committed which unit.

| Command | Answer |
|---|---|
| `acquire` | `try_acquire`: `state`, `generation`, `holder_id` |
| `acquire_yield` | the same, with `request_yield=True` |
| `acquire_wait <s>` | `try_acquire` every 0.2 s until not `held_elsewhere` or `<s>` passes |
| `release` | `release` of the token held; `ok` |
| `claim` | `claim_next`: `job_id` or null |
| `unit <key>` | a checkpoint of the claimed job: `result` is `ok` or `LeaseLost` |
| `unit_hold <key>` | as `unit`; inside the transaction it says `holding`, waits for a line |
| `unit_gate <key>` | as `unit`; before `BEGIN IMMEDIATE` it says `gate`, waits for a line |
| `finish` | `finish` of the claimed job as `succeeded`: `result` is `ok` or `LeaseLost` |
| `stop_beat` | stops the heartbeat thread of the held lease; `ok` |
| `locked?` | `locked`: whether this process holds `worker.lock` |
| `write` | a content write: `result` is `ok` or `LeaseLost` |
| `yield?` | `yield_requested` of the token held |
| `lost?` | `lost` of the token; `threads` is the number of live heartbeat threads |
| `spy` | `total` and `outside` opens of `worker.lock` |
| `race <s> <seed>` | acquire, hold, release in a loop; `events` and the spy counts |
| `reads <s>` | read the epoch in a loop (the reader mode) |
"""

from __future__ import annotations

import builtins
import io
import json
import os
import random
import sqlite3
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

_SPY = {"total": 0, "outside": 0}
_real_os_open = os.open
_real_open = builtins.open


def _is_lock(path: object) -> bool:
    try:
        return os.path.basename(os.fspath(path)) == "worker.lock"  # type: ignore[arg-type]
    except TypeError:
        return False


def _spy_os_open(path, flags, *args, **kwargs):  # type: ignore[no-untyped-def]
    if _is_lock(path):
        _SPY["total"] += 1
        caller = sys._getframe(1).f_globals.get("__name__", "")
        if not caller.startswith("filelock"):
            _SPY["outside"] += 1
    return _real_os_open(path, flags, *args, **kwargs)


def _spy_open(file, *args, **kwargs):  # type: ignore[no-untyped-def]
    if _is_lock(file):
        _SPY["total"] += 1
        _SPY["outside"] += 1
    return _real_open(file, *args, **kwargs)


os.open = _spy_os_open  # type: ignore[assignment]
builtins.open = _spy_open  # type: ignore[assignment]
io.open = _spy_open  # type: ignore[assignment]

from retrellysrag.model.ids import source_id  # noqa: E402
from retrellysrag.model.timefmt import utc_now  # noqa: E402
from retrellysrag.storage import corpus as corpus_module  # noqa: E402
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, WriteTxn  # noqa: E402
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue  # noqa: E402
from retrellysrag.storage.lease import WorkerLease  # noqa: E402
from retrellysrag.storage.oslock import lock_for  # noqa: E402
from tests.support.store_fixtures import make_registry  # noqa: E402

_GATE = {"armed": False}
_real_write_txn = corpus_module.write_txn


@contextmanager
def _gated_write_txn(conn: sqlite3.Connection, **kwargs: object) -> Iterator[sqlite3.Connection]:
    """`write_txn` of the corpus store, stopped once before `BEGIN IMMEDIATE` when armed."""
    if _GATE["armed"]:
        _GATE["armed"] = False
        print(json.dumps({"gate": True}), flush=True)
        sys.stdin.readline()
    with _real_write_txn(conn, **kwargs) as handle:  # type: ignore[arg-type]
        yield handle


corpus_module.write_txn = _gated_write_txn  # type: ignore[assignment]


def _say(**fields: object) -> None:
    print(json.dumps(fields), flush=True)


def _heartbeat_threads() -> int:
    return sum(
        1 for t in threading.enumerate() if t.name.startswith("lease-heartbeat") and t.is_alive()
    )


class Child:
    def __init__(self, data_home: Path, uid: str, *, reader: bool) -> None:
        self.registry, self.cfg = make_registry(data_home)
        self.uid = uid
        self.record = self.registry.get_corpus(uid)
        self.registry_db = data_home / "registry.db"
        self.reader = reader
        self.store = SqliteCorpusStore.open(self.record, "read" if reader else "write", self.cfg)
        self.queue = None if reader else SqliteJobQueue(self.store, self.cfg)
        self.lease: WorkerLease | None = None
        self.token: LeaseToken | None = None
        self.job_id: str | None = None
        self.writes = 0
        if not reader:
            self.lease = WorkerLease(self.registry, self.cfg, holder_kind="worker")

    def _acquire(self, *, request_yield: bool = False) -> dict:
        assert self.lease is not None
        result = self.lease.try_acquire(self.uid, request_yield=request_yield)
        if result.token is not None:
            self.token = result.token
        return {
            "state": result.state,
            "generation": None if result.token is None else result.token.generation,
            "holder_id": self.lease.holder_id,
        }

    def _row(self) -> tuple | None:
        conn = sqlite3.connect(f"file:{self.registry_db.as_posix()}?mode=ro", uri=True, timeout=30)
        try:
            return conn.execute(
                "SELECT holder_id, generation FROM worker_leases WHERE corpus_uid = ?",
                (self.uid,),
            ).fetchone()
        finally:
            conn.close()

    def race(self, seconds: float, seed: int) -> dict:
        assert self.lease is not None
        rng = random.Random(seed)
        events: list[list] = []
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            result = self.lease.try_acquire(self.uid)
            if result.state != "acquired" or result.token is None:
                time.sleep(rng.uniform(0.002, 0.02))
                continue
            token = result.token
            t_acquired = time.time_ns()  # after the acquire: inside the true holding interval
            row = self._row()
            consistent = row == (self.lease.holder_id, token.generation)
            # Now and then stay past a heartbeat so the thread has beaten while holding.
            time.sleep(1.1 if len(events) % 12 == 11 else rng.uniform(0.005, 0.08))
            t_released = time.time_ns()  # before the release
            self.lease.release(token)
            events.append([token.generation, t_acquired, t_released, consistent])
        return {"events": events, **_SPY}

    def reads(self, seconds: float) -> dict:
        deadline = time.monotonic() + seconds
        count, last, monotonic = 0, -1, True
        mode = None
        while time.monotonic() < deadline:
            with self.store.read() as txn:
                epoch = txn.query("SELECT epoch FROM index_epoch WHERE id = 1")[0][0]
                txn.query("SELECT count(*) FROM sources")
                mode = txn.query("PRAGMA journal_mode")[0][0]
            monotonic = monotonic and epoch >= last
            last = epoch
            count += 1
        return {"reads": count, "monotonic": monotonic, "journal_mode": mode, "epoch": last}

    def write(self) -> str:
        self.writes += 1
        name = f"{self.token.holder_id if self.token else 'none'}-{self.writes}"
        try:
            with self.store.write(name="test.write", lease=self.token, content=True) as txn:
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES (?, ?, 'file', 'active', ?)",
                    (source_id(self.uid, name), name, utc_now()),
                )
                self.store.bump_epoch(txn, "document")
        except LeaseLost:
            return "LeaseLost"
        return "ok"

    def unit(self, key: str, *, hold: bool = False) -> str:
        assert self.queue is not None and self.token is not None and self.job_id is not None
        name = f"{self.job_id}:{key}"

        def apply(txn: WriteTxn) -> None:
            txn.execute(
                "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
                " VALUES (?, ?, 'file', 'active', ?)",
                (source_id(self.uid, name), name, utc_now()),
            )
            if hold:  # stall inside the unit's write transaction
                _say(holding=key)
                sys.stdin.readline()

        try:
            self.queue.checkpoint(
                self.token, self.job_id, key, {"unit": key}, apply, epoch_reason="document"
            )
        except LeaseLost:
            return "LeaseLost"
        return "ok"

    def finish(self) -> str:
        assert self.queue is not None and self.token is not None and self.job_id is not None
        try:
            self.queue.finish(self.token, self.job_id, "succeeded", result={}, report={})
        except LeaseLost:
            return "LeaseLost"
        return "ok"

    def stop_beat(self) -> None:
        assert self.lease is not None
        held = self.lease._held[self.uid]  # a test reaches into the lease to stall its beat
        held.stop.set()
        if held.thread is not None:
            held.thread.join(10)

    def handle(self, line: str) -> bool:
        cmd, _, arg = line.partition(" ")
        lease = self.lease
        if cmd == "acquire":
            _say(**self._acquire())
        elif cmd == "acquire_yield":
            _say(**self._acquire(request_yield=True))
        elif cmd == "acquire_wait":
            deadline = time.monotonic() + float(arg)
            answer = self._acquire()
            while answer["state"] == "held_elsewhere" and time.monotonic() < deadline:
                time.sleep(0.2)
                answer = self._acquire()
            _say(**answer)
        elif cmd == "release":
            assert lease is not None and self.token is not None
            lease.release(self.token)
            _say(ok=True)
        elif cmd == "claim":
            assert self.queue is not None and self.token is not None
            job = self.queue.claim_next(self.token)
            self.job_id = None if job is None else job.job_id
            _say(job_id=self.job_id)
        elif cmd == "unit":
            _say(result=self.unit(arg))
        elif cmd == "unit_hold":
            _say(result=self.unit(arg, hold=True))
        elif cmd == "unit_gate":
            _GATE["armed"] = True
            _say(result=self.unit(arg))
        elif cmd == "finish":
            _say(result=self.finish())
        elif cmd == "stop_beat":
            self.stop_beat()
            _say(ok=True)
        elif cmd == "locked?":
            path = self.registry.corpus_dir(self.uid) / "worker.lock"
            _say(locked=lock_for(path).held)
        elif cmd == "write":
            _say(result=self.write())
        elif cmd == "yield?":
            assert lease is not None and self.token is not None
            _say(**{"yield": lease.yield_requested(self.token)})
        elif cmd == "lost?":
            assert lease is not None and self.token is not None
            _say(lost=lease.lost(self.token), threads=_heartbeat_threads())
        elif cmd == "spy":
            _say(**_SPY)
        elif cmd == "race":
            seconds, seed = arg.split()
            _say(**self.race(float(seconds), int(seed)))
        elif cmd == "reads":
            _say(**self.reads(float(arg)))
        elif cmd == "quit":
            return False
        else:
            _say(error=f"unknown command {cmd}")
        return True

    def close(self) -> None:
        if self.lease is not None and self.token is not None:
            try:
                self.lease.release(self.token)
            except Exception:  # noqa: BLE001
                pass
        self.store.close()


def main() -> None:
    data_home, uid = Path(sys.argv[1]), sys.argv[2]
    flags = set(sys.argv[3:])
    child = Child(data_home, uid, reader="--reader" in flags)
    print("ready", flush=True)
    try:
        for line in sys.stdin:
            if not child.handle(line.strip()):
                break
    finally:
        child.close()


if __name__ == "__main__":
    main()
