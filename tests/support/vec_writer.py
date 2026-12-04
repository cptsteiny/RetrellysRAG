"""Child process for the vector-file tests (M1 P1 plan Task 18).

    python -m tests.support.vec_writer append-loop <file> <n>
    python -m tests.support.vec_writer read-loop <file> <n>
    python -m tests.support.vec_writer hold <file>
    python -m tests.support.vec_writer publish-odd <data_home> <corpus_uid> <fingerprint>
    python -m tests.support.vec_writer lease <data_home> <corpus_uid> <fingerprint>

* `append-loop`: an in-place writer of the publish protocol (STO-111) on a file the test made
  (ids all -1). Publication `v` writes row `v-1` and id `v-1`, then `seq + 1`, the four counters
  all equal to `v`, `seq + 2`. Prints `done` at the end.
* `read-loop`: maps the file read-only and reads the counters through `read_counters` until it
  accepts `row_count = n`. Every accepted read must carry four equal counters, and id `v-1` read
  through the mapping must already be written. Prints one JSON line with the accepted and
  retried counts and the number of bad reads.
* `hold`: maps the file, prints `mapped <sha256 of the rows>`, and prints the digest again for
  each line read on standard input, until standard input closes.
* `publish-odd`: with the test's stand-in lease predicates (an accepting verifier, the
  predicates true), runs `publish` with `_write_counters` replaced: the first publishing write
  (`seq + 1`) is made, `odd` printed, and the child blocks on standard input (the test kills it).
* `lease`: a real `WorkerLease` holder. A reader thread reads standard input: `go` lets a stalled
  runner step go on; `lost?`, `write` and `renames?` are answered at once from that thread, so
  they are answered while the runner blocks; every other line is a runner command, run on the
  main thread. Each answer is one JSON line. On POSIX, SIGUSR1 writes every thread's stack to
  standard error (`faulthandler`), for the message of a test whose wait timed out.

| Runner command | Answer |
|---|---|
| `acquire` | `state`, `generation` |
| `commit <first id> <n> <seed>` | one fenced embeddings batch: `max_eid` |
| `orphan <id> ...` | one fenced write orphaning the ids: `orphaned` |
| `build` | `rebuild`: `generation` |
| `publish` | `publish`: `published` |
| `publish-stall` | `publish`, stalled at `_before_file_write` (`at_write`; waits for `go`) |
| `rebuild-stall` | `rebuild`, stalled before batch 2 (`between`: the `.tmp` path; waits for `go`) |

`publish-stall` ends with `appended`, the file's `high_water` after the publish;
`rebuild-stall` with `stopped` or `renamed`.

| Reader command | Answer |
|---|---|
| `lost?` | `lost`: the lease found lost |
| `write` | `write`: a fenced content write's result, `ok` or `LeaseLost` |
| `renames?` | `renames`: renames the spies saw |
"""

from __future__ import annotations

import faulthandler
import hashlib
import json
import os
import queue
import signal
import struct
import sys
import threading
from pathlib import Path

import numpy as np

from retrellysrag.model.ids import source_id
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage import vecfile
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.protocols import VectorRow
from tests.support.store_fixtures import make_registry

_OUT = threading.Lock()
DIM = 32


def _say(**fields: object) -> None:
    with _OUT:
        print(json.dumps(fields), flush=True)


def _vectors(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    m = rng.standard_normal((n, DIM)).astype("<f4")
    return (m / np.linalg.norm(m, axis=1, keepdims=True)).astype("<f4")


# --- the seq protocol ------------------------------------------------------------------------


def append_loop(path: Path, n: int) -> None:
    with open(path, "r+b", buffering=0) as fh:
        header = fh.read(vecfile.HEADER_BYTES)
        dim, cap = struct.unpack_from("<I", header, 16)[0], struct.unpack_from("<q", header, 24)[0]
        ids_offset = struct.unpack_from("<q", header, 40)[0]
        assert cap >= n
        seq = struct.unpack_from("<q", header, 160)[0]
        row = np.zeros(dim, dtype="<f4")
        for v in range(1, n + 1):
            row[0] = float(v)
            vecfile._write_at(fh, vecfile.HEADER_BYTES + (v - 1) * dim * 4, row.tobytes())
            vecfile._write_at(fh, ids_offset + (v - 1) * 8, struct.pack("<q", v - 1))
            vecfile._write_counters(fh, seq, vecfile.Counters(v, v, v, v, seq + 2))
            seq += 2
    print("done", flush=True)


def read_loop(path: Path, n: int) -> None:
    mm = np.memmap(path, dtype=np.uint8, mode="r")
    ids_offset = struct.unpack_from("<q", mm, 40)[0]
    cap = struct.unpack_from("<q", mm, 24)[0]
    ids = mm[ids_offset : ids_offset + cap * 8].view("<i8")
    accepted = retried = mixed = unwritten = 0
    while True:
        counters = vecfile.read_counters(mm, tries=1)
        if counters is None:
            retried += 1
            continue
        accepted += 1
        v = counters.row_count
        if len({counters.row_count, counters.live_count, counters.high_water, counters.epoch}) != 1:
            mixed += 1
        if v > 0 and int(ids[v - 1]) != v - 1:
            unwritten += 1
        if v >= n:
            break
    print(
        json.dumps(
            {"accepted": accepted, "retried": retried, "mixed": mixed, "unwritten": unwritten}
        ),
        flush=True,
    )


def hold(path: Path) -> None:
    mm = np.memmap(path, dtype=np.uint8, mode="r")

    def digest() -> str:
        return hashlib.sha256(bytes(mm[vecfile.HEADER_BYTES :])).hexdigest()

    print(f"mapped {digest()}", flush=True)
    for _ in sys.stdin:
        print(f"digest {digest()}", flush=True)


# --- publish-odd -----------------------------------------------------------------------------


class _Token:
    def __init__(self, corpus_uid: str, generation: int) -> None:
        self.corpus_uid = corpus_uid
        self.holder_id = "child"
        self.generation = generation


def publish_odd(data_home: Path, uid: str, fp: str) -> None:
    registry, cfg = make_registry(data_home)
    record = registry.get_corpus(uid)
    store = SqliteCorpusStore.open(record, "write", cfg)
    index = SqliteVectorIndex(store, cfg, record.path)
    set_lease_verifier(lambda token: True)
    vecfile.os_lock_held = lambda token: True  # type: ignore[assignment]
    vecfile.file_writes_allowed = lambda token: True  # type: ignore[assignment]
    vecfile.run_due_os_lock_hooks = lambda token: True  # type: ignore[assignment]

    def stalled(fh, seq, counters):  # type: ignore[no-untyped-def]
        vecfile._write_at(fh, vecfile.SEQ_OFFSET, struct.pack("<q", seq + 1))
        print("odd", flush=True)
        sys.stdin.readline()

    vecfile._write_counters = stalled  # type: ignore[assignment]
    with store.read() as txn:
        generation = int(
            txn.query("SELECT value FROM corpus_meta WHERE key = 'lease_generation'")[0][0]
        )
    index.publish(_Token(uid, generation), fp)


# --- lease -----------------------------------------------------------------------------------


class LeaseChild:
    def __init__(self, data_home: Path, uid: str, fp: str) -> None:
        from retrellysrag.storage.lease import WorkerLease

        self.registry, self.cfg = make_registry(data_home)
        self.uid = uid
        self.fp = fp
        self.record = self.registry.get_corpus(uid)
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.index = SqliteVectorIndex(self.store, self.cfg, self.record.path)
        self.lease = WorkerLease(self.registry, self.cfg, holder_kind="worker")
        self.token = None
        self.go = threading.Event()
        self.commands: queue.Queue[str | None] = queue.Queue()
        self.renames: list[str] = []
        self.reader_store: SqliteCorpusStore | None = None
        self.writes = 0
        self._spy_renames()

    def _spy_renames(self) -> None:
        real_replace = os.replace
        real_retry = vecfile.replace_with_retry

        def spy_replace(src, dst, *args, **kwargs):  # type: ignore[no-untyped-def]
            self.renames.append(os.fspath(dst))
            return real_replace(src, dst, *args, **kwargs)

        def spy_retry(src, dst):  # type: ignore[no-untyped-def]
            self.renames.append(os.fspath(dst))
            return real_retry(src, dst)

        os.replace = spy_replace  # type: ignore[assignment]
        vecfile.replace_with_retry = spy_retry  # type: ignore[assignment]

    # reader thread
    def read_stdin(self) -> None:
        for raw in sys.stdin:
            line = raw.strip()
            if line == "go":
                self.go.set()
            elif line == "lost?":
                _say(lost=self.token is not None and self.lease.lost(self.token))
            elif line == "write":
                _say(write=self.write())
            elif line == "renames?":
                _say(renames=list(self.renames))
            elif line:
                self.commands.put(line)
        self.commands.put(None)

    def write(self) -> str:
        if self.reader_store is None:
            self.reader_store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.writes += 1
        name = f"child-write-{self.writes}"
        try:
            with self.reader_store.write(name="test.write", lease=self.token, content=True) as txn:
                txn.execute(
                    "INSERT INTO sources (source_id, canonical_uri, uri_kind, status,"
                    " first_seen_at) VALUES (?, ?, 'file', 'active', ?)",
                    (source_id(self.uid, name), name, utc_now()),
                )
                self.reader_store.bump_epoch(txn, "document")
        except LeaseLost:
            return "LeaseLost"
        return "ok"

    # runner (main thread)
    def run(self, line: str) -> None:
        cmd, *args = line.split()
        if cmd == "acquire":
            result = self.lease.try_acquire(self.uid)
            if result.token is not None:
                self.token = result.token
            _say(
                state=result.state,
                generation=None if result.token is None else result.token.generation,
            )
        elif cmd == "commit":
            first, n, seed = (int(a) for a in args)
            m = _vectors(n, seed)
            rows = [
                VectorRow(
                    first + i,
                    m[i].tobytes(),
                    hashlib.sha256(f"{first + i}".encode()).hexdigest(),
                    False,
                )
                for i in range(n)
            ]
            with self.store.write(name="embed_batch", lease=self.token, content=True) as txn:
                eids = self.index.add(txn, self.fp, rows)
                self.store.bump_epoch(txn, "embeddings")
            _say(max_eid=max(eids))
        elif cmd == "orphan":
            ids = [int(a) for a in args]
            with self.store.write(name="orphan", lease=self.token, content=True) as txn:
                count = self.index.orphan(txn, ids)
                self.store.bump_epoch(txn, "embeddings")
            _say(orphaned=count)
        elif cmd == "build":
            report = self.index.rebuild(self.token, self.fp)  # type: ignore[arg-type]
            _say(generation=report.generation)
        elif cmd == "publish":
            self.index.publish(self.token, self.fp)  # type: ignore[arg-type]
            _say(published=True)
        elif cmd == "publish-stall":
            self.publish_stall()
        elif cmd == "rebuild-stall":
            self.rebuild_stall()
        else:
            _say(error=f"unknown command {cmd}")

    def publish_stall(self) -> None:
        real = vecfile._before_file_write
        state = {"stalled": False}

        def stall() -> None:
            if not state["stalled"]:
                state["stalled"] = True
                _say(at_write=True)
                self.go.wait()
            real()

        vecfile._before_file_write = stall  # type: ignore[assignment]
        try:
            self.index.publish(self.token, self.fp)  # type: ignore[arg-type]
        finally:
            vecfile._before_file_write = real  # type: ignore[assignment]
        with self.store.read() as txn:
            name = txn.query(
                "SELECT file_name FROM embedding_spaces WHERE model_fingerprint = ?", (self.fp,)
            )[0][0]
        data = (self.record.path / "vectors" / name).read_bytes()[: vecfile.HEADER_BYTES]
        _say(appended=struct.unpack_from("<q", data, 144)[0])

    def rebuild_stall(self) -> None:
        real = vecfile._between_batches

        def between(path: Path, batch: int) -> None:
            if batch == 1:
                _say(between=str(path))
                self.go.wait()
            real(path, batch)

        vecfile._between_batches = between  # type: ignore[assignment]
        try:
            self.index.rebuild(self.token, self.fp)  # type: ignore[arg-type]
        except vecfile.FileWritesStopped:
            _say(stopped=True)
            return
        finally:
            vecfile._between_batches = real  # type: ignore[assignment]
        _say(renamed=True)


def lease_main(data_home: Path, uid: str, fp: str) -> None:
    # A test whose wait on this child times out sends SIGUSR1 for every thread's stack (POSIX).
    if hasattr(faulthandler, "register") and hasattr(signal, "SIGUSR1"):
        faulthandler.register(signal.SIGUSR1, file=sys.stderr, all_threads=True)
    child = LeaseChild(data_home, uid, fp)
    reader = threading.Thread(target=child.read_stdin, name="vec-writer-reader", daemon=True)
    reader.start()
    print("ready", flush=True)
    while True:
        line = child.commands.get()
        if line is None:
            break
        child.run(line)
    if child.token is not None:
        try:
            child.lease.release(child.token)
        except Exception:  # noqa: BLE001
            pass


def main(argv: list[str]) -> None:
    command = argv[0]
    if command == "append-loop":
        append_loop(Path(argv[1]), int(argv[2]))
    elif command == "read-loop":
        read_loop(Path(argv[1]), int(argv[2]))
    elif command == "hold":
        hold(Path(argv[1]))
    elif command == "publish-odd":
        publish_odd(Path(argv[1]), argv[2], argv[3])
    elif command == "lease":
        lease_main(Path(argv[1]), argv[2], argv[3])
    else:
        raise SystemExit(f"unknown command {command}")


if __name__ == "__main__":
    main(sys.argv[1:])
