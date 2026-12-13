"""Vector files and exact search (M1 P1 plan Task 18; spec 02 section 8).

STO-107, STO-110 to STO-117, STO-120 to STO-123, STO-125, STO-195, STO-198, STO-230, STO-288,
STO-343, TIR-028. Unless a test says otherwise: `data.vectors.sqlite_scan_rows = 0` (a file is
used), `dim = 32`, the space stores float16 (the default), the lease predicates of `vecfile`
report the lock held and the checks run (`Preds`), the corpus fence is at the token's
generation and an accepting verifier is installed. The brute-force reference is NumPy over
`float32(stored value)` of every non-orphan row, read straight from SQLite.

The STO-343 tests at the end use real `WorkerLease` holders (`heartbeat_s = 1`, `lapse_s = 3`):
`tests.support.vec_writer lease` children and a `WorkerLease` in this process. Every child tree
is stopped in a fixture's `finally`; waits are `wait_for` on a row or a child's line.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import math
import os
import signal
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import tracemalloc
import uuid
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage import vecfile
from retrellysrag.storage.corpus import (
    LeaseLost,
    SqliteCorpusStore,
    WriteTxn,
    set_lease_verifier,
)
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.jobs import PRIORITY_BACKGROUND, row_estimate
from retrellysrag.storage.migrate import MigrationLockHeld
from retrellysrag.storage.protocols import VectorRow
from retrellysrag.storage.registry import SqliteRegistry
from tests.storage.test_keyword import seed_version
from tests.support.lease_kit import WAIT_S, LeaseEnv, LockProbe, lease_env
from tests.support.maint_fixtures import Token
from tests.support.procs import (
    read_line,
    resume_tree,
    send_line,
    stop,
    suspend_outside_writes,
    wait_for,
)
from tests.support.procs import run_py as start_child
from tests.support.store_fixtures import make_corpus, make_registry

FP = "0123456789abcdef"  # a model fingerprint: 16 hex (MOD-240)
DIM = 32
FINGERPRINT_JSON = '{"model": "test-embedder", "dim": 32}'
VECLOG = "retrellysrag.storage.vecfile"
REAL_WRITE_AT = vecfile._write_at
REAL_CONFIRM = vecfile._confirm
INSERT_ROWS = 500  # rows per statement of `insert_vectors` (5 parameters each)
NO_WAIT_S = 2.0  # [CAL] "answers at once", against a 10 s busy timeout (STO-230)


# --- environment -----------------------------------------------------------------------------


class Preds:
    """Stand-ins for the lease predicates `vecfile` reads: the lock held and the checks run."""

    def __init__(self) -> None:
        self.held = True
        self.allowed = True
        self.hook_runs = 0

    def os_lock_held(self, token: object) -> bool:
        return self.held

    def file_writes_allowed(self, token: object) -> bool:
        return self.held and self.allowed

    def run_due_os_lock_hooks(self, token: object) -> bool:
        self.hook_runs += 1
        return self.file_writes_allowed(token)


class Env:
    def __init__(
        self, registry: SqliteRegistry, cfg: ConfigService, record: CorpusRecord, data_home: Path
    ) -> None:
        self.data_home = data_home
        self.registry = registry
        self.cfg = cfg
        self.record = record
        self.uid = record.corpus_uid
        self.store = SqliteCorpusStore.open(record, "write", cfg)
        self.index = SqliteVectorIndex(self.store, cfg, record.path)
        self.token = Token(self.uid, "holder", 1)
        with self.store.write(name="fence") as txn:
            txn.execute("UPDATE corpus_meta SET value = '1' WHERE key = 'lease_generation'")

    @property
    def vectors_dir(self) -> Path:
        return self.record.path / "vectors"

    def path(self, generation: int) -> Path:
        return self.vectors_dir / vecfile.vec_file_name(FP, generation)

    def set(self, key: str, value: object) -> None:
        self.cfg.write_user(key, value, actor="test")


@pytest.fixture(autouse=True)
def _accepting_verifier() -> None:
    """The tests write as the stand-in holder of `Env.token` (the storage conftest resets the
    verifier, the lost handler and the vector-file cache around each test)."""
    set_lease_verifier(lambda token: True)


@pytest.fixture
def preds(monkeypatch: pytest.MonkeyPatch) -> Preds:
    p = Preds()
    monkeypatch.setattr(vecfile, "os_lock_held", p.os_lock_held)
    monkeypatch.setattr(vecfile, "file_writes_allowed", p.file_writes_allowed)
    monkeypatch.setattr(vecfile, "run_due_os_lock_hooks", p.run_due_os_lock_hooks)
    return p


@pytest.fixture
def make(data_home: Path, preds: Preds) -> Iterator[Callable[..., Env]]:
    envs: list[Env] = []
    registry, cfg = make_registry(data_home, data__vectors__sqlite_scan_rows=0)

    def factory(corpus_id: str = "alpha", *, space: bool = True) -> Env:
        env = Env(registry, cfg, make_corpus(registry, corpus_id), data_home)
        envs.append(env)
        if space:
            make_space(env)
        return env

    yield factory
    for env in envs:
        env.store.close()


@pytest.fixture
def env(make: Callable[..., Env]) -> Env:
    return make()


@contextmanager
def write(store: SqliteCorpusStore, reason: str | None = "embeddings") -> Iterator[WriteTxn]:
    with store.write(name="test") as txn:
        yield txn
        if reason is not None:
            store.bump_epoch(txn, reason)


def make_space(env: Env) -> None:
    with write(env.store, "space") as txn:
        env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON)


def unit_rows(n: int, seed: int, dim: int = DIM) -> np.ndarray:
    rng = np.random.default_rng(seed)
    m = rng.standard_normal((n, dim)).astype("<f4")
    return (m / np.linalg.norm(m, axis=1, keepdims=True)).astype("<f4")


def sha(label: object) -> str:
    return hashlib.sha256(str(label).encode()).hexdigest()


def add(env: Env, ids: list[int], matrix: np.ndarray) -> list[int]:
    rows = [VectorRow(i, matrix[n].tobytes(), sha(i), False) for n, i in enumerate(ids)]
    with write(env.store) as txn:
        return env.index.add(txn, FP, rows)


def add_random(env: Env, ids: list[int], seed: int) -> np.ndarray:
    matrix = unit_rows(len(ids), seed)
    add(env, ids, matrix)
    return matrix


def orphan(env: Env, ids: list[int]) -> None:
    with write(env.store) as txn:
        env.index.orphan(txn, ids)


def insert_vectors(env: Env, matrix: np.ndarray, first_seq: int = 1) -> None:
    """Rows `first_seq`, `first_seq + 1`, ... of `matrix` (already in the space's storage
    dtype) straight into `embeddings`: multi-row `INSERT`s of `INSERT_ROWS` rows, through the
    store's own write (the fast path for many rows; a statement per row took seconds)."""
    values = "(?, ?, ?, ?, 0, ?)"
    with write(env.store) as txn:
        for start in range(0, len(matrix), INSERT_ROWS):
            part = matrix[start : start + INSERT_ROWS]
            params: list[object] = []
            for n, row in enumerate(part):
                seq = first_seq + start + n
                params += [FP, seq, row.tobytes(), "0" * 64, "2026-12-01T00:00:00.000Z"]
            txn.execute(
                "INSERT INTO embeddings (model_fingerprint, chunk_seq, vector, index_text_sha256,"
                f" truncated, embedded_at) VALUES {', '.join([values] * len(part))}",
                params,
            )


def stored(env: Env) -> tuple[np.ndarray, np.ndarray]:
    """(ids, float32 matrix) of the non-orphan rows, in `embedding_id` order."""
    with env.store.read() as txn:
        dtype = txn.query(
            "SELECT db_dtype FROM embedding_spaces WHERE model_fingerprint = ?", (FP,)
        )[0][0]
        rows = txn.query(
            "SELECT chunk_seq, vector FROM embeddings WHERE model_fingerprint = ?"
            " AND orphaned_at IS NULL ORDER BY embedding_id",
            (FP,),
        )
    np_dtype = "<f2" if dtype == "float16" else "<f4"
    ids = np.array([r[0] for r in rows], dtype=np.int64)
    if not rows:
        return ids, np.zeros((0, DIM), dtype="<f4")
    matrix = np.frombuffer(b"".join(r[1] for r in rows), dtype=np_dtype).astype("<f4")
    return ids, matrix.reshape(len(rows), -1)


def unit(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype="<f4")
    return (q / np.linalg.norm(q)).astype("<f4")


def brute(
    env: Env,
    q: np.ndarray,
    k: int,
    allowed: frozenset[int] | None = None,
    rows: tuple[np.ndarray, np.ndarray] | None = None,
) -> list[tuple[int, float]]:
    """The reference: NumPy over `stored(env)`, or over `rows` already read from it."""
    ids, matrix = stored(env) if rows is None else rows
    scores = matrix @ unit(q)
    order = [int(i) for i in np.argsort(-scores, kind="stable")]
    result = [(int(ids[i]), float(scores[i])) for i in order]
    if allowed is not None:
        result = [r for r in result if r[0] in allowed]
    return result[:k]


def search(
    env: Env,
    q: np.ndarray,
    k: int,
    allowed: frozenset[int] | None = None,
    notices: list | None = None,
) -> list[tuple[int, float]]:
    with env.store.read() as txn:
        return env.index.search_dense(txn, FP, unit(q).tobytes(), k, allowed, notices=notices)


def assert_exact(got: list[tuple[int, float]], want: list[tuple[int, float]]) -> None:
    assert [i for i, _ in got] == [i for i, _ in want]
    for (_, a), (_, b) in zip(got, want, strict=True):
        assert abs(a - b) <= 1e-5


def hdr(path: Path) -> dict[str, object]:
    """The header fields at the offsets of spec 02 section 8, parsed independently."""
    data = path.read_bytes()[:4096]
    u32 = lambda o: struct.unpack_from("<I", data, o)[0]  # noqa: E731
    i64 = lambda o: struct.unpack_from("<q", data, o)[0]  # noqa: E731
    return {
        "magic": data[0:8],
        "format_version": u32(8),
        "header_bytes": u32(12),
        "dim": u32(16),
        "dtype": u32(20),
        "capacity_rows": i64(24),
        "generation": i64(32),
        "ids_offset": i64(40),
        "corpus_uid": data[48:64],
        "fingerprint": data[64:72],
        "flags": u32(72),
        "static_crc32": u32(76),
        "row_count": i64(128),
        "live_count": i64(136),
        "high_water": i64(144),
        "epoch": i64(152),
        "seq": i64(160),
        "raw": data,
    }


def file_ids(path: Path) -> list[int]:
    h = hdr(path)
    data = path.read_bytes()
    start = int(h["ids_offset"])  # type: ignore[arg-type]
    n = int(h["row_count"])  # type: ignore[arg-type]
    return list(struct.unpack_from(f"<{n}q", data, start))


def file_rows(path: Path) -> np.ndarray:
    h = hdr(path)
    n, dim = int(h["row_count"]), int(h["dim"])  # type: ignore[arg-type]
    data = path.read_bytes()[4096 : 4096 + n * dim * 4]
    return np.frombuffer(data, dtype="<f4").reshape(n, dim)


def patch_header(path: Path, offset: int, data: bytes, *, fix_crc: bool = True) -> None:
    with open(path, "r+b") as fh:
        fh.seek(offset)
        fh.write(data)
        if fix_crc:
            fh.seek(0)
            static = fh.read(76)
            fh.seek(76)
            fh.write(struct.pack("<I", zlib.crc32(static) & 0xFFFFFFFF))


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rebuild_jobs(env: Env, states: tuple[str, ...] = ("queued",)) -> list[dict]:
    with env.store.read() as txn:
        rows = txn.query(
            "SELECT job_id, state, cost_class, priority, parameters_json, estimate_json"
            f" FROM jobs WHERE kind = 'rebuild_vector_file' AND state IN"
            f" ({', '.join('?' * len(states))}) ORDER BY created_at",
            states,
        )
    return [
        {
            "job_id": r[0],
            "state": r[1],
            "cost_class": r[2],
            "priority": r[3],
            "parameters": json.loads(r[4]),
            "estimate": None if r[5] is None else json.loads(r[5]),
        }
        for r in rows
    ]


def live_count(env: Env) -> int:
    with env.store.read() as txn:
        return int(
            txn.query(
                "SELECT count(*) FROM embeddings WHERE model_fingerprint = ?"
                " AND orphaned_at IS NULL",
                (FP,),
            )[0][0]
        )


def max_eid(env: Env) -> int:
    with env.store.read() as txn:
        return int(txn.query("SELECT max(embedding_id) FROM embeddings")[0][0])


def space_row(env: Env) -> tuple:
    with env.store.read() as txn:
        return txn.query(
            "SELECT file_name, file_generation, state FROM embedding_spaces"
            " WHERE model_fingerprint = ?",
            (FP,),
        )[0]


def delta_rows(env: Env) -> int:
    with env.store.read() as txn:
        return env.index.coverage(txn, FP).delta_rows


def codes(notices: list) -> list[str]:
    return [n.code for n in notices]


# --- layout (STO-110) ------------------------------------------------------------------------


def test_header_layout__STO_110(env: Env) -> None:
    add_random(env, list(range(1, 51)), seed=1)
    report = env.index.rebuild(env.token, FP)
    path = env.path(1)
    assert report.generation == 1 and report.file_name == path.name == f"{FP}.1.vec"
    assert vecfile.vec_file_name(FP, 1) == f"{FP}.1.vec"
    h = hdr(path)
    capacity = 4096
    ids_offset = 4096 + capacity * DIM * 4
    ids_offset = -(-ids_offset // 4096) * 4096
    assert h["magic"] == b"RTRVEC01" == vecfile.MAGIC
    assert (h["format_version"], h["header_bytes"], h["dim"], h["dtype"]) == (1, 4096, DIM, 1)
    assert h["capacity_rows"] == capacity and h["generation"] == 1
    assert h["ids_offset"] == ids_offset and ids_offset % 4096 == 0
    assert h["corpus_uid"] == uuid.UUID(env.uid).bytes
    assert h["fingerprint"] == bytes.fromhex(FP)
    assert int(h["flags"]) & 1 == 1  # type: ignore[arg-type]
    raw = h["raw"]
    assert h["static_crc32"] == zlib.crc32(raw[0:76]) & 0xFFFFFFFF  # type: ignore[index]
    assert (h["row_count"], h["live_count"], h["high_water"]) == (50, 50, max_eid(env))
    assert h["epoch"] == env.store.epoch().epoch - 1  # counters written before the swap's raise
    assert int(h["seq"]) % 2 == 0  # type: ignore[arg-type]
    assert path.stat().st_size == ids_offset + capacity * 8
    assert space_row(env)[:2] == (path.name, 1)
    ids, matrix = stored(env)
    assert file_ids(path) == [int(i) for i in ids]
    assert file_rows(path).tobytes() == matrix.tobytes()


@pytest.mark.parametrize("damage", ["magic", "crc", "corpus_uid", "fingerprint", "generation"])
def test_invalid_header_falls_back_and_queues_one_rebuild__STO_110(env: Env, damage: str) -> None:
    add_random(env, list(range(1, 61)), seed=2)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    if damage == "magic":
        patch_header(path, 0, b"RTRVEC99")
    elif damage == "crc":
        patch_header(path, 76, b"\x00\x00\x00\x00", fix_crc=False)
    elif damage == "corpus_uid":
        patch_header(path, 48, uuid.uuid4().bytes)
    elif damage == "fingerprint":
        patch_header(path, 64, bytes.fromhex("fedcba9876543210"))
    else:
        patch_header(path, 32, struct.pack("<q", 7))
    vecfile.forget_corpus(env.uid)
    q = unit_rows(1, seed=99)[0]
    for _ in range(2):
        notices: list = []
        assert_exact(search(env, q, 10, notices=notices), brute(env, q, 10))
        assert "STO_VECTOR_FILE_INVALID" in codes(notices)
    jobs = rebuild_jobs(env)
    assert len(jobs) == 1
    (job,) = jobs
    assert job["cost_class"] == "free" and job["priority"] == -10 == PRIORITY_BACKGROUND
    assert job["parameters"] == {"fingerprint": FP, "compact": False}
    assert (
        job["estimate"] == row_estimate(60, 50000) == {"items": 1, "rows": 60, "basis": "row_count"}
    )
    assert vecfile.CACHE.open_count() == 0


@pytest.mark.parametrize(
    ("rows", "batch", "items"),
    [
        (0, 7, 0),
        (50, 7, 8),  # a last short batch counts
        (49, 7, 7),
        (10, 0, 10),  # a batch size of 0 reads as 1 (R1-F8)
    ],
)
def test_row_estimate_counts_batches__TIR_028(rows: int, batch: int, items: int) -> None:
    """A rebuild's estimate before it runs (TIR-028, STO-113): its rows and its units. The
    priority it is enqueued at is checked on the stored job (STO-110 and STO-114 tests)."""
    assert row_estimate(rows, batch) == {"items": items, "rows": rows, "basis": "row_count"}


# --- the seq protocol (STO-111) --------------------------------------------------------------


def blank_file(path: Path, capacity: int, dim: int = 4) -> None:
    """A valid-layout file with every id -1, for the counter probe."""
    header = vecfile.VecHeader(
        dim=dim,
        capacity_rows=capacity,
        generation=1,
        corpus_uid=str(uuid.uuid4()),
        fingerprint=FP,
        ids_offset=vecfile.ids_offset_for(capacity, dim),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(vecfile.pack_header(header, vecfile.Counters(0, 0, 0, 0, 0)))
        fh.truncate(header.ids_offset + capacity * 8)
        fh.seek(header.ids_offset)
        fh.write(struct.pack("<q", -1) * capacity)


@pytest.mark.process
@pytest.mark.slow
def test_seq_protocol_never_accepts_mixed_counters__STO_111(tmp_path: Path) -> None:
    n = 100_000
    path = tmp_path / "probe é.vec"
    blank_file(path, n)
    reader = start_child("vec_writer", "read-loop", str(path), str(n))
    writer = start_child("vec_writer", "append-loop", str(path), str(n))
    try:
        assert read_line(writer) == "done"
        result = json.loads(read_line(reader))
        # recorded in the CI log of every system (STO-111)
        print(f"seq protocol probe on {sys.platform}: {result}")
        logging.getLogger(__name__).warning("seq protocol probe on %s: %s", sys.platform, result)
        assert result["mixed"] == 0, result
        assert result["unwritten"] == 0, result
        assert result["accepted"] > 0
    finally:
        stop(reader, writer)


def test_read_counters_refuses_odd_and_unequal_seq__STO_111(tmp_path: Path) -> None:
    buf = bytearray(4096)
    struct.pack_into("<qqqq", buf, 128, 5, 5, 9, 3)
    struct.pack_into("<q", buf, 160, 4)
    assert vecfile.read_counters(memoryview(buf)) == vecfile.Counters(5, 5, 9, 3, 4)
    struct.pack_into("<q", buf, 160, 5)
    assert vecfile.read_counters(memoryview(buf), tries=100) is None
    assert vecfile.SEQ_TRIES == 100


@pytest.mark.process
def test_writer_killed_between_publishing_writes_leaves_seq_odd__STO_111(env: Env) -> None:
    add_random(env, list(range(1, 41)), seed=3)
    env.index.rebuild(env.token, FP)
    add_random(env, list(range(41, 46)), seed=4)
    q = unit_rows(1, seed=5)[0]
    search(env, q, 5)  # this process has the file mapped
    child = start_child("vec_writer", "publish-odd", str(env.data_home), env.uid, FP)
    try:
        assert read_line(child) == "odd"
    finally:
        stop(child)  # killed, tree and all, between the publishing writes
    path = env.path(1)
    assert int(hdr(path)["seq"]) % 2 == 1  # type: ignore[arg-type]
    mm = np.memmap(path, dtype=np.uint8, mode="r")
    try:
        assert vecfile.read_counters(mm, tries=100) is None
    finally:
        del mm
    notices: list = []
    assert_exact(search(env, q, 10, notices=notices), brute(env, q, 10))
    assert "STO_VECTOR_FILE_INVALID" in codes(notices)


# --- append errors (STO-111, STO-288) --------------------------------------------------------


class FailingWrites:
    """Replaces `vecfile._write_at`: raises `OSError(code)` on the calls `when` selects."""

    def __init__(self, code: int, when: Callable[[int, int, int], bool]) -> None:
        self.real = vecfile._write_at
        self.code = code
        self.when = when
        self.calls = 0
        self.seq_writes = 0

    def __call__(self, fh, offset: int, data: bytes) -> None:  # type: ignore[no-untyped-def]
        self.calls += 1
        if offset == vecfile.SEQ_OFFSET:
            self.seq_writes += 1
        if self.when(self.calls, offset, self.seq_writes):
            raise OSError(self.code, os.strerror(self.code))
        self.real(fh, offset, data)


def counters_of(path: Path) -> tuple:
    h = hdr(path)
    return (h["row_count"], h["live_count"], h["high_water"], h["epoch"], h["seq"])


def test_append_disk_full_retried_at_next_publish__STO_111__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    add_random(env, list(range(1, 21)), seed=6)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    before = counters_of(path)
    new = add_random(env, list(range(21, 26)), seed=7)
    monkeypatch.setattr(vecfile, "_write_at", FailingWrites(errno.ENOSPC, lambda n, o, s: n == 1))
    with caplog.at_level(logging.ERROR, logger=VECLOG):
        env.index.publish(env.token, FP)  # swallowed
    assert any(r.levelno == logging.ERROR for r in caplog.records)
    assert counters_of(path) == before
    assert live_count(env) == 25  # the batch stays committed
    q = new[2]
    assert_exact(search(env, q, 5), brute(env, q, 5))
    assert search(env, q, 1)[0][0] == 23  # served from the delta
    monkeypatch.setattr(vecfile, "_write_at", REAL_WRITE_AT)
    env.index.publish(env.token, FP)
    assert hdr(path)["row_count"] == 25
    assert delta_rows(env) == 0


def test_append_io_error_skips_the_publish__STO_111__STO_115(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    add_random(env, list(range(1, 21)), seed=8)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    before = counters_of(path)
    new = add_random(env, list(range(21, 26)), seed=9)
    # an EIO from the row write of an append
    monkeypatch.setattr(vecfile, "_write_at", FailingWrites(errno.EIO, lambda n, o, s: n == 1))
    with caplog.at_level(logging.ERROR, logger=VECLOG):
        env.index.publish(env.token, FP)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert env.uid in errors[0].getMessage() and f"errno={errno.EIO}" in errors[0].getMessage()
    assert counters_of(path) == before
    assert live_count(env) == 25
    assert_exact(search(env, new[0], 5), brute(env, new[0], 5))
    # an EIO from the `seq + 2` write leaves `seq` odd
    monkeypatch.setattr(vecfile, "_write_at", FailingWrites(errno.EIO, lambda n, o, s: s == 2))
    env.index.publish(env.token, FP)
    monkeypatch.setattr(vecfile, "_write_at", REAL_WRITE_AT)
    assert int(hdr(path)["seq"]) % 2 == 1  # type: ignore[arg-type]
    digest = file_sha(path)
    add_random(env, list(range(26, 28)), seed=10)
    orphan(env, [3])
    env.index.publish(env.token, FP)
    env.index.tombstone(env.token, FP, [3])
    assert file_sha(path) == digest  # an odd file is not written
    notices: list = []
    assert_exact(search(env, new[1], 5, notices=notices), brute(env, new[1], 5))
    assert "STO_VECTOR_FILE_INVALID" in codes(notices)
    for job in rebuild_jobs(env):  # the search's request; the checks then find it queued
        with env.store.write(name="test") as txn:
            txn.execute("UPDATE jobs SET state = 'cancelled' WHERE job_id = ?", (job["job_id"],))
    report = vecfile.vector_file_checks(env.store, env.token)
    assert len(report.enqueued) == 1 and len(rebuild_jobs(env)) == 1
    # the same from a tombstone's -1 write: live_count stays, confirmation drops the row
    env.index.rebuild(env.token, FP)
    path2 = env.path(2)
    before2 = counters_of(path2)
    ids, matrix = stored(env)
    target = int(ids[4])
    orphan(env, [target])
    ids_offset = int(hdr(path2)["ids_offset"])  # type: ignore[arg-type]
    monkeypatch.setattr(
        vecfile, "_write_at", FailingWrites(errno.EIO, lambda n, o, s: o >= ids_offset)
    )
    env.index.tombstone(env.token, FP, [target])
    monkeypatch.setattr(vecfile, "_write_at", REAL_WRITE_AT)
    assert counters_of(path2) == before2
    assert target in file_ids(path2)
    got = search(env, matrix[4], 5)
    assert target not in [i for i, _ in got]
    assert_exact(got, brute(env, matrix[4], 5))


def test_append_after_commit_and_counters_last__STO_111(env: Env) -> None:
    add_random(env, list(range(1, 11)), seed=11)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    before = hdr(path)
    other = SqliteCorpusStore.open(env.record, "write", env.cfg)
    try:
        other_index = SqliteVectorIndex(other, env.cfg, env.record.path)
        rows = [
            VectorRow(i, unit_rows(1, seed=i)[0].tobytes(), sha(i), False) for i in range(11, 16)
        ]
        with other.write(name="embed_batch") as txn:
            other_index.add(txn, FP, rows)
            other.bump_epoch(txn, "embeddings")
            env.index.publish(env.token, FP)  # before the commit: nothing to append
            assert hdr(path)["row_count"] == 10 and hdr(path)["seq"] == before["seq"]
    finally:
        other.close()
    env.index.publish(env.token, FP)
    after = hdr(path)
    assert after["row_count"] == after["live_count"] == 15
    assert after["high_water"] == max_eid(env)
    assert after["epoch"] == env.store.epoch().epoch
    assert after["seq"] == int(before["seq"]) + 2  # type: ignore[arg-type]
    assert file_ids(path)[10:] == [11, 12, 13, 14, 15]
    assert delta_rows(env) == 0


def test_append_syncs_rows_and_ids_before_its_counters__STO_111__STO_117(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF11-N1, spec 02 "Torn appends": the rows and ids of an append are durable before its
    first counter write, so a power cut never leaves published counters over rows that read as
    zero (scored 0, at or below `high_water`, served by neither the file nor the delta). With
    the file operations of an append recorded, its sync comes after the row and id writes and
    before the write at offset 160; a sync that raises leaves the counters as they were, the
    rows are served from the delta, and the lease-start checks find the file in step."""
    add_random(env, list(range(1, 21)), seed=131)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    before = counters_of(path)
    ids_offset = int(hdr(path)["ids_offset"])  # type: ignore[arg-type]
    new = add_random(env, list(range(21, 26)), seed=132)
    ops: list[tuple[str, int]] = []

    def write_at(fh, offset, data):  # type: ignore[no-untyped-def]
        ops.append(("write", offset))
        REAL_WRITE_AT(fh, offset, data)

    def sync(fd: int) -> None:
        ops.append(("sync", -1))

    monkeypatch.setattr(vecfile, "_write_at", write_at)
    monkeypatch.setattr(vecfile, "fsync_file", sync)
    env.index.publish(env.token, FP)
    assert hdr(path)["row_count"] == 25
    first_counter = ops.index(("write", vecfile.SEQ_OFFSET))
    rows_write = ops.index(("write", vecfile.HEADER_BYTES + 20 * DIM * 4))
    ids_write = ops.index(("write", ids_offset + 20 * 8))
    syncs = [i for i, op in enumerate(ops) if op[0] == "sync"]
    assert any(max(rows_write, ids_write) < i < first_counter for i in syncs), ops

    # A sync that fails ends the append with no counter written (an EIO, then a full disk).
    more = add_random(env, list(range(26, 31)), seed=133)
    before = counters_of(path)
    for code in (errno.EIO, errno.ENOSPC):
        ops.clear()

        def failing(fd: int, code: int = code) -> None:
            raise OSError(code, os.strerror(code))

        monkeypatch.setattr(vecfile, "fsync_file", failing)
        env.index.publish(env.token, FP)
        assert counters_of(path) == before
        assert ("write", vecfile.SEQ_OFFSET) not in ops and (
            "write",
            vecfile.COUNTERS_OFFSET,
        ) not in ops
    monkeypatch.setattr(vecfile, "_write_at", REAL_WRITE_AT)
    monkeypatch.setattr(vecfile, "fsync_file", sync)
    assert delta_rows(env) == 5
    for q in (more[0], more[4], new[2]):
        assert_exact(search(env, q, 5), brute(env, q, 5))
    assert search(env, more[2], 1)[0][0] == 28  # served from the delta
    vecfile.CACHE.clear()
    report = vecfile.vector_file_checks(env.store, env.token)
    assert report.enqueued == () and rebuild_jobs(env) == []
    assert hdr(path)["row_count"] == 30 and delta_rows(env) == 0  # the checks appended them


# --- capacity and rebuild (STO-112, STO-113, STO-114) ----------------------------------------


@pytest.mark.slow  # 2.08 s on a hosted Linux runner (RDM-224)
def test_capacity_fixed_and_next_generation_on_overflow__STO_112(env: Env) -> None:
    _, seqs = seed_version(env.store, [f"chunk {i}" for i in range(150)])
    add(env, seqs[:100], unit_rows(100, seed=12))  # 100 live, 50 wanting
    assert env.index.rebuild(env.token, FP).generation == 1
    assert hdr(env.path(1))["capacity_rows"] == 4096
    _, more = seed_version(env.store, [f"more {i}" for i in range(5850)], uri="file:b")
    add(env, more[:4900], unit_rows(4900, seed=13))  # 5,000 live, 1,000 wanting
    assert env.index.rebuild(env.token, FP).generation == 2
    path = env.path(2)
    assert hdr(path)["capacity_rows"] == math.ceil(6000 * 110 / 100) == 6600
    assert vecfile.capacity_rows(5000, 1000, 10) == 6600
    assert vecfile.capacity_rows(100, 50, 10) == 4096
    size = path.stat().st_size
    extra = [10_000_000 + i for i in range(1600)]
    add(env, extra, unit_rows(1600, seed=14))
    env.index.publish(env.token, FP)
    assert hdr(path)["row_count"] == 6600 and path.stat().st_size == size
    assert rebuild_jobs(env) == []
    add(env, [20_000_000], unit_rows(1, seed=15))
    before = counters_of(path)
    env.index.publish(env.token, FP)
    assert counters_of(path) == before  # the append would pass capacity: skipped
    env.index.publish(env.token, FP)
    assert len(rebuild_jobs(env)) == 1  # one job, not one per publish
    assert path.stat().st_size == size
    q = unit_rows(1, seed=15)[0]
    assert search(env, q, 1)[0][0] == 20_000_000  # the delta serves it


def test_rebuild_from_sqlite_reproduces_vectors__STO_113__STO_104(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    env.set("data.vectors.rebuild_batch_rows", 7)
    add_random(env, list(range(1, 51)), seed=16)
    order: list[str] = []
    reads: list[int] = []
    real_read, real_fsync, real_replace = (
        vecfile._read_batch,
        vecfile.fsync_file,
        vecfile.replace_with_retry,
    )

    def spy_read(*args, **kwargs):  # type: ignore[no-untyped-def]
        rows = real_read(*args, **kwargs)
        reads.append(len(rows))
        return rows

    def spy_fsync(fd: int) -> None:
        order.append("fsync")
        real_fsync(fd)

    def spy_replace(src: Path, dst: Path) -> None:
        order.append(f"rename {Path(dst).name}")
        real_replace(src, dst)

    monkeypatch.setattr(vecfile, "_read_batch", spy_read)
    monkeypatch.setattr(vecfile, "fsync_file", spy_fsync)
    monkeypatch.setattr(vecfile, "replace_with_retry", spy_replace)
    epoch = env.store.epoch().epoch
    report = env.index.rebuild(env.token, FP)
    assert len(reads) == math.ceil(50 / 7) and sum(reads) == 50
    assert order[0] == "fsync" and order[1] == f"rename {FP}.1.vec"
    state = env.store.epoch()
    assert state.epoch == epoch + 1 and state.last_reason == "generation"
    assert (report.rows, report.live_rows, report.compacted) == (50, 50, False)
    with env.store.read() as txn:
        blobs = txn.query(
            "SELECT vector FROM embeddings WHERE model_fingerprint = ? ORDER BY embedding_id",
            (FP,),
        )
    expected = np.frombuffer(b"".join(b[0] for b in blobs), dtype="<f2").astype("<f4")
    path1 = env.path(1)
    assert file_rows(path1).tobytes() == expected.tobytes()  # float32(stored float16), exactly
    digest = file_sha(path1)
    add_random(env, list(range(51, 61)), seed=17)
    env.index.rebuild(env.token, FP)
    assert file_sha(path1) == digest  # the old generation is untouched
    assert space_row(env)[:2] == (f"{FP}.2.vec", 2)
    # a rebuild that fails after its rename leaves a file above the current generation
    monkeypatch.setattr(vecfile, "fsync_dir", lambda path: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        env.index.rebuild(env.token, FP)
    assert env.path(3).exists() and space_row(env)[1] == 2
    q = unit_rows(1, seed=18)[0]
    assert_exact(search(env, q, 5), brute(env, q, 5))
    entry = vecfile.CACHE.peek(env.uid, FP)
    assert entry is not None and entry.generation == 2
    assert not list(env.vectors_dir.glob("*.tmp"))


def test_compaction_copies_live_rows__STO_114(env: Env) -> None:
    matrix = add_random(env, list(range(1, 41)), seed=19)
    env.index.rebuild(env.token, FP)
    q = matrix[0] + matrix[20]
    before = brute(env, q, 40)
    victims = list(range(11, 21))  # 25 % of the rows
    orphan(env, victims)
    env.index.tombstone(env.token, FP, victims)
    jobs = rebuild_jobs(env)
    assert len(jobs) == 1
    assert jobs[0]["parameters"] == {"fingerprint": FP, "compact": True}
    assert jobs[0]["cost_class"] == "free" and jobs[0]["priority"] == -10
    assert jobs[0]["estimate"] == row_estimate(30, 50000)
    report = env.index.rebuild(env.token, FP, compact=True)
    h = hdr(env.path(2))
    assert h["row_count"] == h["live_count"] == 30 == live_count(env)
    assert report.compacted is True and report.rows == 30
    assert_exact(search(env, q, 10), brute(env, q, 10))
    assert [i for i, _ in brute(env, q, 10)] == [i for i, _ in before if i not in victims][:10]


def test_tombstone_after_commit_and_stale_ids__STO_115(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    matrix = add_random(env, list(range(1, 21)), seed=20)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    before = hdr(path)
    env.index.tombstone(env.token, FP, [7])  # 7 still has its row: nothing to tombstone
    assert hdr(path)["live_count"] == 20 and hdr(path)["seq"] == before["seq"]
    orphan(env, [3, 4])
    env.index.tombstone(env.token, FP, [3, 4, 999])
    ids = file_ids(path)
    assert ids[2] == -1 and ids[3] == -1
    assert [i for i in ids if i != -1] == [i for i in range(1, 21) if i not in (3, 4)]
    after = hdr(path)
    assert after["live_count"] == 18 and after["row_count"] == 20
    assert int(after["seq"]) % 2 == 0 and after["seq"] == int(before["seq"]) + 2  # type: ignore[arg-type]
    monkeypatch.setattr(vecfile, "_confirm", lambda txn, fp, dtype, hw, cands, q: dict(cands))
    for victim in (3, 4):
        assert victim not in [i for i, _ in search(env, matrix[victim - 1], 20)]
    monkeypatch.setattr(vecfile, "_confirm", REAL_CONFIRM)
    orphan(env, [5, 6])  # a crash before `tombstone`
    assert vecfile.tombstone_stale_ids(env.store, env.token, FP) == 2
    ids = file_ids(path)
    assert ids[4] == -1 and ids[5] == -1 and hdr(path)["live_count"] == 16
    assert vecfile.tombstone_stale_ids(env.store, env.token, FP) == 0
    assert env.index.tombstone_stale(env.token, FP) == 0


@pytest.mark.process
def test_mapped_generation_unlink_by_platform__STO_116(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    add_random(env, list(range(1, 31)), seed=21)
    env.index.rebuild(env.token, FP)
    q = unit_rows(1, seed=22)[0]
    search(env, q, 3)  # this process maps generation 1 too
    path1 = env.path(1)
    holder = start_child("vec_writer", "hold", str(path1))
    try:
        first = read_line(holder)
        assert first.startswith("mapped ")
        digest = first.split()[1]
        add_random(env, list(range(31, 41)), seed=23)
        env.index.rebuild(env.token, FP)
        above = env.path(5)
        above.write_bytes(b"leftover")
        with caplog.at_level(logging.WARNING, logger=VECLOG):
            sweep = vecfile.sweep_below_current(env.store)
        assert above.exists() and above.name not in sweep.removed  # only sweep_leftovers does
        assert env.path(2).exists()
        if sys.platform == "win32":
            assert path1.name in sweep.kept and path1.exists()
            assert any(r.levelno == logging.WARNING for r in caplog.records)
        else:
            assert path1.name in sweep.removed and not path1.exists()
        send_line(holder, "again")
        assert read_line(holder) == f"digest {digest}"  # the reader keeps its pages
    finally:
        stop(holder)
    if sys.platform == "win32":
        sweep = vecfile.sweep_below_current(env.store)
        assert path1.name in sweep.removed and not path1.exists()
    assert_exact(search(env, q, 3), brute(env, q, 3))
    entry = vecfile.CACHE.peek(env.uid, FP)
    assert entry is not None and entry.generation == 2


def test_candidates_confirmed_and_rescored__STO_117(env: Env) -> None:
    matrix = add_random(env, list(range(1, 201)), seed=24)
    env.index.rebuild(env.token, FP)
    # orphaned, not tombstoned: dropped
    orphan(env, [10])
    assert 10 not in [i for i, _ in search(env, matrix[9], 10)]
    # the file ahead of SQLite (its row deleted): dropped
    with write(env.store) as txn:
        txn.execute("DELETE FROM embeddings WHERE chunk_seq = 20")
    assert 20 not in [i for i, _ in search(env, matrix[19], 10)]
    # a replaced vector in the delta: scored with the new value only
    new30 = unit_rows(1, seed=25)[0]
    add(env, [30], new30[None, :])
    got = search(env, new30, 10)
    assert got[0][0] == 30 and abs(got[0][1] - 1.0) < 1e-2
    hw = int(hdr(env.path(1))["high_water"])  # type: ignore[arg-type]
    with env.store.read() as txn:  # the file candidate of 30 is dropped: the delta holds 30
        kept = vecfile._confirm(txn, FP, "float16", hw, {30: 1.0, 31: 1.0}, unit(new30))
    assert set(kept) == {31}
    old = search(env, matrix[29], 200)
    assert [i for i, _ in old].count(30) == 1
    assert dict(old)[30] == pytest.approx(dict(brute(env, matrix[29], 200))[30], abs=1e-5)
    # two file rows for one id (a missed tombstone, then a publish): listed once, SQLite score
    new40 = unit_rows(1, seed=26)[0]
    add(env, [40], new40[None, :])
    env.index.publish(env.token, FP)
    assert file_ids(env.path(1)).count(40) == 2
    got = search(env, matrix[39], 200)
    assert [i for i, _ in got].count(40) == 1
    assert_exact(got, brute(env, matrix[39], 200))
    # 30 stale file rows above every live row, k = 10: still exact
    q = unit_rows(1, seed=27)[0]
    near = np.stack([unit(q + 0.01 * unit_rows(1, seed=100 + i)[0]) for i in range(30)])
    stale_ids = list(range(1000, 1030))
    add(env, stale_ids, near)
    env.index.publish(env.token, FP)
    orphan(env, stale_ids)
    assert_exact(search(env, q, 10), brute(env, q, 10))


def test_delta_scored_and_large_delta_notice__STO_120(env: Env) -> None:
    add_random(env, list(range(1, 21)), seed=28)
    env.index.rebuild(env.token, FP)
    new = add_random(env, [21, 22, 23], seed=29)
    for row in new:
        got = search(env, row, 5)
        assert_exact(got, brute(env, row, 5))
    env.set("data.vectors.delta_max_rows", 5)
    add_random(env, [24, 25, 26], seed=30)
    for _ in range(2):
        notices: list = []
        search(env, new[0], 5, notices=notices)
        assert "STO_VECTOR_DELTA_LARGE" in codes(notices)
    assert len(rebuild_jobs(env)) == 1
    top = max_eid(env)
    with write(env.store) as txn:  # as collection deletes the highest row
        txn.execute("DELETE FROM embeddings WHERE embedding_id = ?", (top,))
    fresh = add_random(env, [27], seed=31)
    assert max_eid(env) > top
    assert search(env, fresh[0], 1)[0][0] == 27


@pytest.mark.slow
def test_exact_search_equals_brute_force__STO_121(env: Env) -> None:
    n = 3000
    ids = list(range(1, n + 1))
    add_random(env, ids, seed=32)
    env.index.rebuild(env.token, FP)
    rng = np.random.default_rng(33)
    queries = unit_rows(25, seed=34)
    allowed = frozenset(int(i) for i in rng.choice(ids, size=n // 20, replace=False))

    def check(stage: str) -> None:
        rows = stored(env)  # read once per stage: the reference reads no table per query
        for q in queries:
            for k in (1, 10, 100):
                for subset in (None, allowed):
                    got = search(env, q, k, subset)
                    want = brute(env, q, k, subset, rows)
                    assert [i for i, _ in got] == [i for i, _ in want], (stage, k)
                    assert np.allclose([s for _, s in got], [s for _, s in want], atol=1e-5)

    check("built")
    add_random(env, list(range(n + 1, n + 501)), seed=35)
    check("delta")
    env.index.publish(env.token, FP)
    assert delta_rows(env) == 0
    check("published")
    gone = [int(i) for i in rng.choice(ids, size=300, replace=False)]
    orphan(env, gone)
    env.index.tombstone(env.token, FP, gone)
    check("tombstoned")
    env.index.rebuild(env.token, FP)
    assert space_row(env)[1] == 2
    check("swapped")
    small = frozenset(sorted(allowed - set(gone))[:5])
    got = search(env, queries[0], 10, small)
    assert {i for i, _ in got} == set(small) and len(got) == 5


def test_matrix_float32_never_converted_per_query__STO_122(env: Env) -> None:
    # The memory bound below scales with `n`: a per-query conversion of the matrix allocates
    # `n * dim * 4` bytes, ten times the bound, at any `n` (audit: 20,000 rows prove it).
    n, dim = 20_000, 64
    with write(env.store, "space") as txn:
        txn.execute("DELETE FROM embedding_spaces")
        env.index.ensure_space(txn, FP, dim, FINGERPRINT_JSON)
    insert_vectors(env, unit_rows(n, seed=36, dim=dim).astype("<f2"))
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    h = hdr(path)
    assert h["dtype"] == 1 and int(h["ids_offset"]) - 4096 >= n * dim * 4  # type: ignore[arg-type]
    q = unit_rows(1, seed=37, dim=dim)[0]
    with env.store.read() as txn:
        env.index.search_dense(txn, FP, q.tobytes(), 10)  # maps the file
    entry = vecfile.CACHE.peek(env.uid, FP)
    assert entry is not None and entry.vectors.dtype == np.dtype("<f4")
    assert entry.vectors.shape[1] == dim
    tracemalloc.start()
    try:
        with env.store.read() as txn:
            env.index.search_dense(txn, FP, q.tobytes(), 10)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 0.1 * n * dim * 4, peak
    patch_header(path, 20, struct.pack("<I", 2))
    vecfile.forget_corpus(env.uid)
    notices: list = []
    with env.store.read() as txn:
        env.index.search_dense(txn, FP, q.tobytes(), 10, notices=notices)
    assert "STO_VECTOR_FILE_INVALID" in codes(notices)


def test_open_vector_files_lru__STO_123(make: Callable[..., Env]) -> None:
    first = make("alpha")
    first.set("hardware.max_open_vector_files", 2)
    envs = [first, make("beta"), make("gamma")]
    for n, e in enumerate(envs):
        e.index = SqliteVectorIndex(e.store, e.cfg, e.record.path)  # read at construction
        add_random(e, list(range(1, 21)), seed=40 + n)
        e.index.rebuild(e.token, FP)
    q = unit_rows(1, seed=43)[0]
    for e in envs:
        search(e, q, 3)
    assert vecfile.CACHE.open_count() == 2
    assert vecfile.CACHE.peek(envs[0].uid, FP) is None
    search(envs[0], q, 3)
    assert vecfile.CACHE.peek(envs[0].uid, FP) is not None
    assert vecfile.CACHE.peek(envs[1].uid, FP) is None
    assert vecfile.CACHE.open_count() == 2


def test_sqlite_scan_without_usable_file__STO_125(env: Env) -> None:
    add_random(env, list(range(1, 3001)), seed=44)
    q = unit_rows(1, seed=45)[0]
    assert_exact(search(env, q, 10), brute(env, q, 10))  # no file
    assert vecfile.CACHE.open_count() == 0
    env.set("data.vectors.sqlite_scan_rows", 20000)
    env.index.publish(env.token, FP)
    assert rebuild_jobs(env) == []  # fewer rows than sqlite_scan_rows: no file wanted
    env.index.rebuild(env.token, FP)
    assert_exact(search(env, q, 10), brute(env, q, 10))
    assert vecfile.CACHE.open_count() == 0  # 3,000 rows: SQLite rows, nothing mapped
    env.set("data.vectors.sqlite_scan_rows", 0)
    with write(env.store, "space") as txn:
        txn.execute("UPDATE embedding_spaces SET file_name = NULL, file_generation = 0")
    env.index.publish(env.token, FP)
    assert len(rebuild_jobs(env)) == 1  # no file and enough rows: one rebuild (STO-113)


def test_batch_keys_zero_clamped_to_one__STO_113__STO_123(env: Env) -> None:
    env.set("data.vectors.rebuild_batch_rows", 0)
    env.set("data.vectors.search_block_rows", 0)
    env.set("hardware.max_open_vector_files", 0)
    env.index = SqliteVectorIndex(env.store, env.cfg, env.record.path)
    add_random(env, list(range(1, 11)), seed=46)
    assert env.index.rebuild(env.token, FP).rows == 10
    q = unit_rows(1, seed=47)[0]
    assert_exact(search(env, q, 3), brute(env, q, 3))
    assert vecfile.CACHE.open_count() == 1


def test_delete_space__STO_107(env: Env, preds: Preds) -> None:
    add_random(env, list(range(1, 21)), seed=48)
    env.index.rebuild(env.token, FP)
    with pytest.raises(ValueError):
        env.index.delete_space(env.token, FP)  # the active space
    env.set("data.vectors.rebuild_batch_rows", 7)
    add_random(env, list(range(21, 26)), seed=49)
    orphan(env, [21, 22])
    with write(env.store, "space") as txn:
        txn.execute(
            "UPDATE embedding_spaces SET state = 'retired', retired_at = '2026-12-01T00:00:00.000Z'"
        )
    epoch = env.store.epoch().epoch
    report = env.index.delete_space(env.token, FP)
    assert report.rows_deleted == 25
    assert report.files_removed == (f"{FP}.1.vec",) and report.files_kept == ()
    assert not env.path(1).exists()
    with env.store.read() as txn:
        assert txn.query("SELECT count(*) FROM embeddings")[0][0] == 0
        assert txn.query("SELECT count(*) FROM embedding_spaces")[0][0] == 0
    state = env.store.epoch()
    assert state.epoch == epoch + math.ceil(25 / 7) + 1 and state.last_reason == "space"
    # without worker.lock its rows and row go, its files stay for sweep_below_current
    make_space(env)
    add_random(env, list(range(1, 6)), seed=50)
    env.index.rebuild(env.token, FP)
    with write(env.store, "space") as txn:
        txn.execute("UPDATE embedding_spaces SET state = 'retired'")
    preds.held = False
    report = env.index.delete_space(env.token, FP)
    assert report.files_removed == () and env.path(1).exists()
    assert vecfile.sweep_below_current(env.store).removed == (f"{FP}.1.vec",)


def test_epoch_change_rechecks_and_forget_unmaps__STO_116__STO_123(
    make: Callable[..., Env],
) -> None:
    env, other_env = make("alpha"), make("beta")
    for n, e in enumerate((env, other_env)):
        add_random(e, list(range(1, 21)), seed=51 + n)
        e.index.rebuild(e.token, FP)
    q = unit_rows(1, seed=53)[0]
    search(env, q, 3)
    search(other_env, q, 3)
    first = vecfile.CACHE.peek(env.uid, FP)
    assert first is not None and first.generation == 1
    other_store = SqliteCorpusStore.open(env.record, "write", env.cfg)  # another connection
    try:
        old_epoch = env.store.epoch()
        SqliteVectorIndex(other_store, env.cfg, env.record.path).rebuild(env.token, FP)
        vecfile.on_epoch_change(env.uid, old_epoch, env.store.epoch())
    finally:
        other_store.close()
    assert_exact(search(env, q, 3), brute(env, q, 3))
    second = vecfile.CACHE.peek(env.uid, FP)
    assert second is not None and second.generation == 2 and second is not first
    assert vecfile.CACHE.open_count() == 2
    # an epoch change that did not change the generation keeps the mapping
    old_epoch = env.store.epoch()
    add_random(env, [50], seed=54)
    vecfile.on_epoch_change(env.uid, old_epoch, env.store.epoch())
    search(env, q, 3)
    assert vecfile.CACHE.peek(env.uid, FP) is second and vecfile.CACHE.open_count() == 2
    vecfile.forget_corpus(env.uid)
    assert vecfile.CACHE.peek(env.uid, FP) is None and vecfile.CACHE.open_count() == 1
    del first, second
    env.path(2).rename(env.path(2).with_suffix(".moved"))  # no handle left (Windows too)
    env.path(2).with_suffix(".moved").rename(env.path(2))
    assert vecfile.CACHE.peek(other_env.uid, FP) is not None
    search(env, q, 3)
    assert vecfile.CACHE.peek(env.uid, FP) is not None


def test_swap_without_epoch_raise_is_refused__STO_113(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_random(env, list(range(1, 11)), seed=55)
    monkeypatch.setattr(env.store, "bump_epoch", lambda txn, reason: 0)
    with pytest.raises(RuntimeError, match="epoch"):
        env.index.rebuild(env.token, FP)
    assert space_row(env)[:2] == (None, 0)


def test_vector_file_checks__STO_111__STO_115__STO_116(
    make: Callable[..., Env], preds: Preds
) -> None:
    env = make("alpha")
    add_random(env, list(range(1, 31)), seed=56)
    env.index.rebuild(env.token, FP)
    env.index.rebuild(env.token, FP)  # generation 2 is current, 1 below it
    path = env.path(2)
    above = env.path(4)
    above.write_bytes(b"leftover")
    tmp = env.vectors_dir / f"{FP}.3.vec.1-deadbeef.tmp"
    tmp.write_bytes(b"attempt")
    rows_before = file_rows(path).tobytes()
    orphan(env, [3, 4])  # stale ids
    add_random(env, list(range(31, 36)), seed=57)  # the delta
    # without worker.lock nothing is written
    preds.held = False
    digest = file_sha(path)
    report = vecfile.vector_file_checks(env.store, env.token)
    assert report == vecfile.VectorCheckReport((), 0, 0, (), ())
    assert file_sha(path) == digest and above.exists() and tmp.exists()
    # with os_lock_held but file writes not yet allowed (the checks are what allows them, R5-F8)
    preds.held, preds.allowed = True, False
    report = vecfile.vector_file_checks(env.store, env.token)
    assert report.tombstoned == 2 and report.appended == 5 and report.enqueued == ()
    assert set(report.removed) == {above.name, tmp.name}
    assert not above.exists() and not tmp.exists()
    assert env.path(1).exists()  # below the current generation: sweep_below_current's
    assert file_rows(path).tobytes()[: len(rows_before)] == rows_before
    ids = file_ids(path)
    assert ids[2] == ids[3] == -1 and ids[30:] == [31, 32, 33, 34, 35]
    assert delta_rows(env) == 0
    # an odd seq: one rebuild, no write
    patch_header(
        path, vecfile.SEQ_OFFSET, struct.pack("<q", int(hdr(path)["seq"]) + 1), fix_crc=False
    )  # type: ignore[arg-type]
    add_random(env, [36], seed=58)
    report = vecfile.vector_file_checks(env.store, env.token)
    assert len(report.enqueued) == 1 and report.appended == 0 and len(rebuild_jobs(env)) == 1
    # a file without room: skipped, one rebuild
    preds.allowed = True
    full = make("beta")
    insert_vectors(full, np.tile(unit_rows(50, seed=59).astype("<f2"), (82, 1))[:4096])
    full.set("data.vectors.headroom_pct", 0)
    full.index.rebuild(full.token, FP)
    assert hdr(full.path(1))["capacity_rows"] == 4096
    add_random(full, [5000], seed=59)
    before = counters_of(full.path(1))
    report = vecfile.vector_file_checks(full.store, full.token)
    assert report.appended == 0 and len(report.enqueued) == 1
    assert counters_of(full.path(1)) == before


def test_rebuild_stopped_without_the_lock_raises_file_writes_stopped__STO_113(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    env.set("data.vectors.rebuild_batch_rows", 7)
    add_random(env, list(range(1, 31)), seed=60)
    batches: list[int] = []
    real = vecfile._between_batches

    def counting(path: Path, batch: int) -> None:
        batches.append(batch)
        real(path, batch)

    monkeypatch.setattr(vecfile, "_between_batches", counting)
    monkeypatch.setattr(vecfile, "os_lock_held", lambda token: len(batches) < 2)
    with pytest.raises(vecfile.FileWritesStopped) as caught:
        env.index.rebuild(env.token, FP)
    assert not isinstance(caught.value, LeaseLost)
    (tmp,) = env.vectors_dir.glob("*.tmp")
    assert tmp.name.startswith(f"{FP}.1.vec.1-") and len(tmp.name.split("-")[-1]) == len(
        "01234567.tmp"
    )
    data = tmp.read_bytes()
    first_batch = data[4096 : 4096 + 7 * DIM * 4]
    assert any(first_batch) and not any(data[4096 + 7 * DIM * 4 : 4096 + 30 * DIM * 4])
    assert not env.path(1).exists() and space_row(env)[:2] == (None, 0)


# --- the write lock and the release hook (STO-343, R5-F6) ------------------------------------


def test_release_hook_registered_once__STO_343() -> None:
    hooks = [h for h in lease_module.before_lock_release if h is vecfile.hold_writes_for_release]
    assert len(hooks) == 1
    token = Token("some-uid")
    lock = vecfile.write_lock("some-uid")
    assert vecfile.write_lock("some-uid") is lock
    tries: list[bool] = []

    def try_lock() -> None:  # a file write step of another thread: can it take the lock now?
        got = lock.acquire(blocking=False)
        tries.append(got)
        if got:
            lock.release()

    def other_thread_tries() -> None:
        thread = threading.Thread(target=try_lock)
        thread.start()
        thread.join(10)
        assert not thread.is_alive()

    with vecfile.hold_writes_for_release(token):
        other_thread_tries()  # a step waits for the free to end: the lock is held
    other_thread_tries()  # and is free after it
    assert tries == [False, True]


def test_write_lock_reentrant_for_release_on_writer_thread__STO_343() -> None:
    """R5-F6: a free that runs on a thread already holding the file-write lock (a loss found
    by that thread's own write) must not deadlock in `hold_writes_for_release`."""
    token = Token("reentrant-uid")
    done = threading.Event()

    def writer() -> None:
        with vecfile.write_lock(token.corpus_uid):
            with vecfile.hold_writes_for_release(token):  # the hook, on the same thread
                done.set()

    thread = threading.Thread(target=writer, daemon=True)
    thread.start()
    thread.join(10)
    assert done.is_set() and not thread.is_alive()


def test_mutation_step_rechecks_under_the_write_lock__STO_343(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Writes allowed when the call began, `worker.lock` gone by the step: the re-check under
    the file-write lock writes nothing (publish, tombstone, the rename of a rebuild)."""
    add_random(env, list(range(1, 21)), seed=61)
    env.index.rebuild(env.token, FP)
    path = env.path(1)
    add_random(env, list(range(21, 26)), seed=62)
    orphan(env, [2])
    held = {"value": False}
    under_lock: list[bool] = []

    def recheck(token: object) -> bool:
        under_lock.append(vecfile.write_lock(env.uid)._is_owned())  # type: ignore[attr-defined]
        return held["value"]

    monkeypatch.setattr(vecfile, "os_lock_held", recheck)
    digest = file_sha(path)
    env.index.publish(env.token, FP)
    env.index.tombstone(env.token, FP, [2])
    assert file_sha(path) == digest and under_lock == [True, True]
    calls = {"n": 0}

    def until_rename(token: object) -> bool:
        calls["n"] += 1
        return not vecfile.write_lock(env.uid)._is_owned()  # type: ignore[attr-defined]

    monkeypatch.setattr(vecfile, "os_lock_held", until_rename)
    with pytest.raises(vecfile.FileWritesStopped):
        env.index.rebuild(env.token, FP)  # batches written, the rename refused
    assert not env.path(2).exists() and len(list(env.vectors_dir.glob("*.tmp"))) == 1
    assert space_row(env)[1] == 1


# --- review R8 (fix batch FB-11) -------------------------------------------------------------


def corrupt_file(env: Env, n: int, seed: int) -> None:
    """A built file whose magic is damaged: every search finds it unusable (STO-110)."""
    add_random(env, list(range(1, n + 1)), seed=seed)
    env.index.rebuild(env.token, FP)
    patch_header(env.path(1), 0, b"RTRVEC99")
    vecfile.forget_corpus(env.uid)


def raw_corpus(env: Env) -> sqlite3.Connection:
    """A plain connection to `corpus.db`, outside the store and its guards (simulations)."""
    return sqlite3.connect(env.record.path / "corpus.db", timeout=30, isolation_level=None)


class BusyTimeoutSpy:
    """A connection of the no-wait open (`vecfile._open_nowait`) that records the connection's
    `busy_timeout` when the request's write statement runs (STO-055: 0 for its statement)."""

    def __init__(self, conn: sqlite3.Connection, seen: list[int]) -> None:
        self._conn = conn
        self._seen = seen

    def execute(self, sql: str, params: object = ()) -> sqlite3.Cursor:
        if sql == vecfile._ENQUEUE_NOWAIT_SQL:  # noqa: SLF001 - the request's statement
            self._seen.append(int(self._conn.execute("PRAGMA busy_timeout").fetchone()[0]))
        return self._conn.execute(sql, params)  # type: ignore[arg-type]

    def __getattr__(self, name: str) -> object:
        return getattr(self._conn, name)


def test_search_rebuild_request_never_waits_for_a_writer__STO_230__STO_055(
    env: Env, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R8-F2: with the holder inside a write transaction, a search that finds its file
    unusable answers at once; its rebuild request is a no-wait write, given up silently on
    `SQLITE_BUSY` and made again by the next search. The busy timeout is ten seconds and the
    bound two, so a request that waits the busy timeout fails by eight seconds under any load
    (the bound was 0.5 s and the test `serial`). The bound alone lets a short wait through, so
    the spec's own observable is checked too (U3b-F3): `busy_timeout` is 0 when the request's
    statement runs."""
    env.set("data.sqlite.busy_timeout_ms", 10_000)
    timeouts: list[int] = []
    real_open = vecfile._open_nowait  # noqa: SLF001

    def spied_open(record: CorpusRecord, snapshot: object) -> object:
        return BusyTimeoutSpy(real_open(record, snapshot), timeouts)  # type: ignore[arg-type]

    monkeypatch.setattr(vecfile, "_open_nowait", spied_open)
    corrupt_file(env, 60, seed=110)
    q = unit_rows(1, seed=111)[0]
    want = brute(env, q, 10)
    holder = raw_corpus(env)
    try:
        holder.execute("BEGIN IMMEDIATE")
        notices: list = []
        with caplog.at_level(logging.DEBUG, logger=VECLOG):
            started = time.monotonic()
            got = search(env, q, 10, notices=notices)
            took = time.monotonic() - started
        holder.execute("ROLLBACK")
    finally:
        holder.close()
    assert took < NO_WAIT_S, f"the search waited {took:.2f} s for the writer"
    assert_exact(got, want)
    assert "STO_VECTOR_FILE_INVALID" in codes(notices)
    assert rebuild_jobs(env) == []  # the request was given up, not made
    busy = [r for r in caplog.records if r.name == VECLOG and "busy" in r.getMessage()]
    assert busy and all(r.levelno == logging.DEBUG for r in busy)
    assert_exact(search(env, q, 10), want)  # the next search asks again
    assert len(rebuild_jobs(env)) == 1
    assert timeouts == [0, 0]  # both requests ran their statement without a busy wait


@pytest.mark.parametrize("failure", ["corrupt", "migrating"])
def test_search_rebuild_request_failure_never_fails_the_search__STO_110__STO_055(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, failure: str
) -> None:
    """The request's error classes: a migration lock held (the no-wait open may not run now)
    is given up at debug like a busy database; any other storage error is logged at warning.
    Either way the search answers from SQLite and no job is written."""
    corrupt_file(env, 40, seed=112)
    q = unit_rows(1, seed=113)[0]

    def broken(record: object, snapshot: object) -> sqlite3.Connection:
        if failure == "corrupt":
            raise make_error("STO_DB_CORRUPT")
        raise MigrationLockHeld("migrate.lock is held")

    monkeypatch.setattr(vecfile, "_open_nowait", broken)
    notices: list = []
    with caplog.at_level(logging.DEBUG, logger=VECLOG):
        assert_exact(search(env, q, 10, notices=notices), brute(env, q, 10))
    assert "STO_VECTOR_FILE_INVALID" in codes(notices)
    assert rebuild_jobs(env) == []
    records = [r for r in caplog.records if r.name == VECLOG and "rebuild request" in r.message]
    level = logging.WARNING if failure == "corrupt" else logging.DEBUG
    assert records and all(r.levelno == level for r in records)


def sequence(env: Env) -> int:
    with env.store.read() as txn:
        rows = txn.query("SELECT seq FROM sqlite_sequence WHERE name = 'embeddings'")
    return int(rows[0][0]) if rows else 0


@pytest.mark.parametrize("crash", ["reused", "torn", "ahead"])
def test_checks_rebuild_a_file_ahead_of_sqlite_after_a_crash__STO_117__STO_120(
    env: Env, crash: str
) -> None:
    """R8-F3, a power cut under `synchronous = NORMAL` (simulated):

    * `reused`: the WAL tail (an embed commit and its id-sequence raise) is lost, the file's
      append of it kept; new chunks then reuse `embedding_id`s at or below `high_water`;
    * `torn`: the counters of an append reach the disk, its id pages do not (ids read 0);
    * `ahead`: as `reused`, the index epoch lost too, and no id reused yet.

    The lease-start checks raise the id sequence to at least `high_water`, find the file ahead
    of SQLite (a live row at or below `high_water` missing from its ids, or counters newer than
    SQLite's epoch), make it unusable to readers and queue one rebuild. Search stays exact
    throughout, then uses the rebuilt file."""
    add_random(env, list(range(1, 101)), seed=114)
    env.index.rebuild(env.token, FP)
    epoch_before = env.store.epoch().epoch
    add_random(env, list(range(101, 111)), seed=115)
    env.index.publish(env.token, FP)
    path = env.path(1)
    high_water = int(hdr(path)["high_water"])  # type: ignore[arg-type]
    assert hdr(path)["row_count"] == 110
    conn = raw_corpus(env)
    try:
        if crash in ("reused", "ahead"):
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM embeddings WHERE chunk_seq > 100")
            conn.execute(
                "UPDATE sqlite_sequence SET seq = ? WHERE name = 'embeddings'", (high_water - 10,)
            )
            if crash == "ahead":
                conn.execute("UPDATE index_epoch SET epoch = ? WHERE id = 1", (epoch_before,))
            conn.execute("COMMIT")
    finally:
        conn.close()
    if crash == "torn":
        ids_offset = int(hdr(path)["ids_offset"])  # type: ignore[arg-type]
        with open(path, "r+b") as fh:
            fh.seek(ids_offset + 100 * 8)
            fh.write(b"\x00" * 80)
    if crash == "reused":
        new = add_random(env, list(range(500, 510)), seed=116)  # ids at or below high_water
        assert max_eid(env) <= high_water
    vecfile.CACHE.clear()
    report = vecfile.vector_file_checks(env.store, env.token)
    assert len(report.enqueued) == 1 and len(rebuild_jobs(env)) == 1
    assert report.appended == 0
    assert sequence(env) >= high_water
    if crash != "reused":
        new = add_random(env, list(range(500, 510)), seed=116)
        with env.store.read() as txn:
            first = txn.query("SELECT min(embedding_id) FROM embeddings WHERE chunk_seq >= 500")
        assert int(first[0][0]) > high_water  # no id at or below high_water is given again
    probes = [new[0], new[5], unit_rows(1, seed=117)[0]]
    if crash == "torn":
        with env.store.read() as txn:
            row = txn.query(
                "SELECT vector FROM embeddings WHERE chunk_seq = 105 AND orphaned_at IS NULL"
            )[0][0]
        probes.append(np.frombuffer(row, dtype="<f2").astype("<f4"))
    for q in probes:
        notices: list = []
        assert_exact(search(env, q, 5, notices=notices), brute(env, q, 5))
        assert "STO_VECTOR_FILE_INVALID" in codes(notices)
    report = env.index.rebuild(env.token, FP)
    assert report.generation == 2 and report.rows == live_count(env)
    for q in probes:
        notices = []
        assert_exact(search(env, q, 5, notices=notices), brute(env, q, 5))
        assert notices == []


def test_checks_leave_a_file_in_step_with_sqlite_alone__STO_117__STO_115(env: Env) -> None:
    """Control for R8-F3: a file that matches SQLite (rows replaced and orphaned, a delta) is
    neither made unusable nor rebuilt, and the id sequence is not written."""
    add_random(env, list(range(1, 41)), seed=118)
    env.index.rebuild(env.token, FP)
    add_random(env, [3, 4], seed=119)  # STO-109 replace: delta rows, old file rows stale
    orphan(env, [7])
    env.index.publish(env.token, FP)
    add_random(env, list(range(41, 46)), seed=120)  # the delta
    seq_before = sequence(env)
    report = vecfile.vector_file_checks(env.store, env.token)
    assert report.enqueued == () and report.appended == 5 and rebuild_jobs(env) == []
    assert sequence(env) == seq_before
    q = unit_rows(1, seed=121)[0]
    notices: list = []
    assert_exact(search(env, q, 10, notices=notices), brute(env, q, 10))
    assert notices == []


def snapshot_brute(txn: object, q: np.ndarray, k: int) -> list[tuple[int, float]]:
    rows = txn.query(  # type: ignore[attr-defined]
        "SELECT chunk_seq, vector FROM embeddings WHERE model_fingerprint = ?"
        " AND orphaned_at IS NULL ORDER BY embedding_id",
        (FP,),
    )
    ids = np.array([r[0] for r in rows], dtype=np.int64)
    matrix = np.frombuffer(b"".join(r[1] for r in rows), dtype="<f2").astype("<f4")
    scores = matrix.reshape(len(rows), -1) @ unit(q)
    order = np.argsort(-scores, kind="stable")[:k]
    return [(int(ids[i]), float(scores[i])) for i in order]


@pytest.mark.parametrize("change", ["replace", "orphan"])
def test_search_keeps_its_snapshot_when_the_file_moves_ahead__STO_052__STO_117__STO_121(
    env: Env, change: str
) -> None:
    """R8-F4: a query's read transaction starts; another connection then replaces (STO-109) or
    orphans the snapshot's top hit, and the holder publishes and tombstones. The file now runs
    ahead of the query's snapshot; the search still returns the snapshot's exact top `k`."""
    add_random(env, list(range(1, 201)), seed=122)
    env.index.rebuild(env.token, FP)
    q = unit_rows(1, seed=123)[0]
    other = SqliteCorpusStore.open(env.record, "write", env.cfg)
    oidx = SqliteVectorIndex(other, env.cfg, env.record.path)
    try:
        with env.store.read() as txn:
            want = snapshot_brute(txn, q, 5)
            top = want[0][0]
            with other.write(name="test") as w:
                if change == "replace":
                    away = (-unit(q)).astype("<f4").tobytes()
                    oidx.add(w, FP, [VectorRow(top, away, sha("away"), False)])
                else:
                    oidx.orphan(w, [top])
                other.bump_epoch(w, "embeddings")
            oidx.publish(env.token, FP)
            oidx.tombstone(env.token, FP, [top])
            got = env.index.search_dense(txn, FP, unit(q).tobytes(), 5)
    finally:
        other.close()
    assert top in [i for i, _ in got]
    assert_exact(got, want)
    assert_exact(search(env, q, 5), brute(env, q, 5))  # the next snapshot: the file again


def test_counters_epoch_never_moves_back_between_two_writer_threads__STO_052__STO_117__STO_121(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF11-N2: thread X's `publish` reads its delta and epoch E, then waits for the file-write
    lock. Meanwhile another connection orphans the snapshot's top hit (E+1) and a tombstone
    writes the counters at E+1. X's append then must not write E back: a query whose snapshot
    is at E would take the file for current and miss its live top hit."""
    matrix = add_random(env, list(range(1, 201)), seed=128)
    env.index.rebuild(env.token, FP)
    add_random(env, list(range(201, 211)), seed=129)  # X's delta, committed at epoch E
    q = matrix[79]  # row 80 is in the file and is the top hit
    real_lock = vecfile.write_lock
    x_waits = threading.Event()

    def spy_lock(corpus_uid: str) -> threading.RLock:
        if threading.current_thread().name == "x":
            x_waits.set()  # X has read its delta and epoch; it now waits for the lock
        return real_lock(corpus_uid)

    monkeypatch.setattr(vecfile, "write_lock", spy_lock)
    errors: list[BaseException] = []

    def x_publish() -> None:
        store = SqliteCorpusStore.open(env.record, "write", env.cfg)
        try:
            SqliteVectorIndex(store, env.cfg, env.record.path).publish(env.token, FP)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            store.close()

    other = SqliteCorpusStore.open(env.record, "write", env.cfg)
    oidx = SqliteVectorIndex(other, env.cfg, env.record.path)
    x = threading.Thread(target=x_publish, name="x")
    try:
        with env.store.read() as txn:
            snapshot_epoch = env.store.epoch(txn).epoch
            with real_lock(env.uid):  # reentrant: this thread's tombstone passes, X waits
                x.start()
                assert x_waits.wait(30), "X never reached the file-write lock"
                want = snapshot_brute(txn, q, 5)
                assert want[0][0] == 80
                with other.write(name="test") as w:
                    oidx.orphan(w, [80])
                    other.bump_epoch(w, "embeddings")
                oidx.tombstone(env.token, FP, [80])
                assert hdr(env.path(1))["epoch"] == snapshot_epoch + 1
            x.join(30)
            assert not x.is_alive() and errors == []
            assert file_ids(env.path(1))[200:] == list(range(201, 211))  # X appended
            got = env.index.search_dense(txn, FP, unit(q).tobytes(), 5)
    finally:
        if x.is_alive():
            x.join(30)
        other.close()
    assert hdr(env.path(1))["epoch"] == snapshot_epoch + 1  # never back to E
    assert 80 in [i for i, _ in got]
    assert_exact(got, want)
    assert_exact(search(env, q, 5), brute(env, q, 5))


def test_tombstone_never_moves_the_counters_epoch_back__STO_052__STO_115__STO_121(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF11-N2, the mirror order: thread X's `tombstone` reads epoch E, then waits for the
    file-write lock while a publish appends rows committed at E+1 and writes the counters at
    E+1. X's tombstone must not write E back over them."""
    add_random(env, list(range(1, 201)), seed=130)
    env.index.rebuild(env.token, FP)
    orphan(env, [80])  # epoch E
    with env.store.read() as txn:
        epoch_e = env.store.epoch(txn).epoch
    real_lock = vecfile.write_lock
    x_waits = threading.Event()

    def spy_lock(corpus_uid: str) -> threading.RLock:
        if threading.current_thread().name == "x":
            x_waits.set()
        return real_lock(corpus_uid)

    monkeypatch.setattr(vecfile, "write_lock", spy_lock)
    errors: list[BaseException] = []

    def x_tombstone() -> None:
        store = SqliteCorpusStore.open(env.record, "write", env.cfg)
        try:
            SqliteVectorIndex(store, env.cfg, env.record.path).tombstone(env.token, FP, [80])
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            store.close()

    x = threading.Thread(target=x_tombstone, name="x")
    try:
        with real_lock(env.uid):  # reentrant: this thread's publish passes, X waits
            x.start()
            assert x_waits.wait(30), "X never reached the file-write lock"
            add_random(env, list(range(201, 211)), seed=131)  # epoch E+1
            env.index.publish(env.token, FP)
            assert hdr(env.path(1))["epoch"] == epoch_e + 1
        x.join(30)
        assert not x.is_alive() and errors == []
    finally:
        if x.is_alive():
            x.join(30)
    ids = file_ids(env.path(1))
    assert ids[79] == -1 and ids[200:] == list(range(201, 211))  # both steps wrote
    assert hdr(env.path(1))["epoch"] == epoch_e + 1  # never back to E
    q = unit_rows(1, seed=132)[0]
    assert_exact(search(env, q, 10), brute(env, q, 10))


def test_rebuilds_of_one_space_in_one_process_are_serialised__STO_116__STO_113(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R8-F5: a second rebuild of one space in this process waits for the first, so it never
    renames onto the generation the first has made current (STO-116)."""
    add_random(env, list(range(1, 61)), seed=124)
    env.index.rebuild(env.token, FP)  # generation 1
    env.set("data.vectors.rebuild_batch_rows", 7)
    gate, reached, second_waits = threading.Event(), threading.Event(), threading.Event()
    real = vecfile._between_batches
    real_rebuild_lock = vecfile._rebuild_lock

    class SpiedLock:
        """The space's rebuild lock: notes when the second rebuild finds it taken and waits."""

        def __init__(self, lock: threading.Lock) -> None:
            self.lock = lock

        def __enter__(self) -> None:
            if not self.lock.acquire(blocking=False):
                if threading.current_thread().name == "second":
                    second_waits.set()
                self.lock.acquire()

        def __exit__(self, *exc: object) -> None:
            self.lock.release()

    def seam(path: Path, batch: int) -> None:
        if threading.current_thread().name == "first" and batch == 0:
            reached.set()
            gate.wait(60)
        real(path, batch)

    monkeypatch.setattr(vecfile, "_between_batches", seam)
    monkeypatch.setattr(vecfile, "_rebuild_lock", lambda *key: SpiedLock(real_rebuild_lock(*key)))
    reports: dict[str, object] = {}
    errors: list[BaseException] = []
    second_done = threading.Event()

    def run(name: str) -> None:
        store = SqliteCorpusStore.open(env.record, "write", env.cfg)
        try:
            reports[name] = SqliteVectorIndex(store, env.cfg, env.record.path).rebuild(
                env.token, FP
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            store.close()
            if name == "second":
                second_done.set()

    first = threading.Thread(target=run, args=("first",), name="first")
    second = threading.Thread(target=run, args=("second",), name="second")
    first.start()
    try:
        assert reached.wait(30)
        add_random(env, list(range(61, 71)), seed=125)
        second.start()
        # The second waits for the first (an event, not a fixed wait): it found the space's
        # rebuild lock taken while the first is held at its first batch.
        assert second_waits.wait(30), "the second rebuild did not wait for the first"
        assert not second_done.is_set(), "the second rebuild ran beside the first"
    finally:
        gate.set()
        first.join(60)
        if second.is_alive() or second.ident is not None:
            second.join(60)
    assert errors == []
    assert reports["first"].generation == 2  # type: ignore[attr-defined]
    assert reports["second"].generation == 3  # type: ignore[attr-defined]
    assert space_row(env)[:2] == (f"{FP}.3.vec", 3)
    assert hdr(env.path(2))["row_count"] == 60 and file_ids(env.path(2)) == list(range(1, 61))
    assert file_ids(env.path(3)) == list(range(1, 71))
    q = unit_rows(1, seed=126)[0]
    assert_exact(search(env, q, 10), brute(env, q, 10))


@pytest.mark.parametrize("where", ["batch write", "fsync"])
def test_rebuild_disk_full_removes_tmp__STO_113__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """R8-F6: `ENOSPC` while a rebuild writes its `.tmp` (a batch, or the fsync before the
    rename) raises `STO_DISK_FULL` (the job pauses) and removes that `.tmp`; the space row and
    the current generation are untouched."""
    add_random(env, list(range(1, 61)), seed=127)
    env.index.rebuild(env.token, FP)
    env.set("data.vectors.rebuild_batch_rows", 7)
    digest = file_sha(env.path(1))
    if where == "batch write":
        calls = {"n": 0}

        def failing_write(fh, offset: int, data: bytes) -> None:  # type: ignore[no-untyped-def]
            calls["n"] += 1
            if calls["n"] == 3:  # the second batch's rows
                raise OSError(errno.ENOSPC, "No space left on device")
            REAL_WRITE_AT(fh, offset, data)

        monkeypatch.setattr(vecfile, "_write_at", failing_write)
    else:

        def failing_fsync(fd: int) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(vecfile, "fsync_file", failing_fsync)
    with pytest.raises(RagError) as caught:
        env.index.rebuild(env.token, FP)
    assert caught.value.code == "STO_DISK_FULL"
    assert isinstance(caught.value.__cause__, OSError)
    assert not list(env.vectors_dir.glob("*.tmp"))
    assert not env.path(2).exists()
    assert space_row(env)[:2] == (f"{FP}.1.vec", 1) and file_sha(env.path(1)) == digest


# --- the contract (search part) is bound in test_protocols.py --------------------------------


# --- STO-343 with real lease processes -------------------------------------------------------

PROBE_TRIES = 10  # [CAL] failed tries of a lock probe that show the lock stays held


class VecChild:
    """A `tests.support.vec_writer lease` process. A reader thread collects its lines; `take`
    returns the next unconsumed line that has a key. A second thread drains its standard
    error, so a child that logs never blocks on a full pipe, and `stderr_text` can show it."""

    def __init__(self, penv: ProcEnv) -> None:
        self.proc: subprocess.Popen[str] = start_child(
            "vec_writer", "lease", str(penv.data_home), penv.uid, FP
        )
        penv.children.append(self)
        self.registry_db = penv.data_home / "registry.db"
        self.suspended = False
        assert read_line(self.proc) == "ready"
        self.lines: list[dict] = []
        self.used: set[int] = set()
        self.cond = threading.Condition()
        self.errors: list[str] = []
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.err_reader = threading.Thread(target=self._read_err, daemon=True)
        self.err_reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        try:
            for raw in self.proc.stdout:
                with self.cond:
                    self.lines.append(json.loads(raw))
                    self.cond.notify_all()
        except (OSError, ValueError):
            pass

    def _read_err(self) -> None:
        assert self.proc.stderr is not None
        try:
            for raw in self.proc.stderr:
                self.errors.append(raw.rstrip("\n"))
        except (OSError, ValueError):
            pass

    def stderr_text(self) -> str:
        return "\n".join(self.errors)

    def thread_dump(self) -> str:
        """Every thread's stack in the child (`faulthandler` on SIGUSR1; POSIX only), for the
        message of a failed wait. Empty where the signal does not exist."""
        signum = getattr(signal, "SIGUSR1", None)
        if signum is None or self.proc.poll() is not None or self.suspended:
            return ""
        before = len(self.errors)
        os.kill(self.proc.pid, signum)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if any("most recent call first" in line for line in self.errors[before:]):
                time.sleep(0.5)  # the rest of the dump follows within the same write burst
                break
            time.sleep(0.1)
        return "\n".join(self.errors[before:])

    def take(self, key: str, timeout: float = 30.0) -> dict:
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                for n, line in enumerate(self.lines):
                    if n not in self.used and key in line:
                        self.used.add(n)
                        return line
                left = deadline - time.monotonic()
                if left <= 0 or self.proc.poll() is not None and not self.cond.wait(0.5):
                    if self.proc.poll() is not None:
                        self.err_reader.join(5)
                    raise AssertionError(f"no line with {key!r}: {self.lines} {self.stderr_text()}")
                self.cond.wait(min(left, 0.5))

    def ask(self, command: str, key: str, timeout: float = 30.0) -> dict:
        send_line(self.proc, command)
        return self.take(key, timeout)

    def suspend(self) -> None:
        """Outside any `registry.db` write of the lease heartbeat (`lease_kit.Child.suspend`)."""
        suspend_outside_writes(self.proc.pid, [self.registry_db])
        self.suspended = True

    def resume(self) -> None:
        if self.suspended:
            resume_tree(self.proc.pid)
            self.suspended = False

    def kill(self) -> None:
        self.resume()
        stop(self.proc)


class ProcEnv(LeaseEnv):
    """`LeaseEnv` (`tests/support/lease_kit.py`: one corpus with the test timings, its child
    trees, probes, kept leases and stores closed at the end) with a vector space, a write store
    `store` of this process (the attribute stands in for `LeaseEnv.store()`) and its index."""

    def __init__(self, data_home: Path) -> None:
        super().__init__(data_home)
        self.cfg.write_user("data.vectors.sqlite_scan_rows", 0, actor="test")
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)  # type: ignore[assignment,method-assign]
        self.stores.append(self.store)
        self.index = SqliteVectorIndex(self.store, self.cfg, self.record.path)
        with self.store.write(name="space") as txn:
            self.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON)
            self.store.bump_epoch(txn, "space")

    def commit(self, token: object, ids: list[int], seed: int) -> int:
        matrix = unit_rows(len(ids), seed)
        rows = [VectorRow(i, matrix[n].tobytes(), sha(i), False) for n, i in enumerate(ids)]
        with self.store.write(name="embed_batch", lease=token, content=True) as txn:  # type: ignore[arg-type]
            eids = self.index.add(txn, FP, rows)
            self.store.bump_epoch(txn, "embeddings")
        return max(eids)

    def orphan(self, token: object, ids: list[int]) -> None:
        with self.store.write(name="orphan", lease=token, content=True) as txn:  # type: ignore[arg-type]
            self.index.orphan(txn, ids)
            self.store.bump_epoch(txn, "embeddings")

    def file(self) -> Path:
        with self.store.read() as txn:
            name = txn.query(
                "SELECT file_name FROM embedding_spaces WHERE model_fingerprint = ?", (FP,)
            )[0][0]
        return self.record.path / "vectors" / name


@pytest.fixture
def penv(data_home: Path) -> Iterator[ProcEnv]:
    set_lease_verifier(None)  # real holders: the verifier is the leases' own
    yield from lease_env(data_home, ProcEnv)


def penv_brute(p: ProcEnv, q: np.ndarray, k: int) -> list[tuple[int, float]]:
    shim = type("Shim", (), {})()
    shim.store = p.store  # type: ignore[attr-defined]
    return brute(shim, q, k)  # type: ignore[arg-type]


def penv_search(p: ProcEnv, q: np.ndarray, k: int) -> list[tuple[int, float]]:
    with p.store.read() as txn:
        return p.index.search_dense(txn, FP, unit(q).tobytes(), k)


def a_builds_and_stalls(p: ProcEnv) -> VecChild:
    a = VecChild(p)
    answer = a.ask("acquire", "state")
    assert answer["state"] == "acquired"
    a.ask("commit 1 40 70", "max_eid")
    assert a.ask("build", "generation")["generation"] == 1
    return a


@pytest.mark.process
@pytest.mark.slow
def test_holder_without_os_lock_writes_no_file__STO_343__STO_230(
    penv: ProcEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(a) A holder that took the lease from a stalled owner (step 5) without `worker.lock`
    writes no file: its publish and tombstone change nothing, no check runs, and searches stay
    exact. (b) Once the owner dies, its heartbeat takes the lock and runs no check; its next
    file write runs the checks first, on the writing thread, then publishes (STO-111). One
    stalled owner and one lapse serve both parts (the former
    `test_holder_gets_lock_at_heartbeat_then_checks_then_publishes__STO_343__STO_111` is (b))."""
    a = a_builds_and_stalls(penv)
    path = penv.file()
    a.suspend()
    lease_b = penv.lease()
    events: list[tuple[str, str]] = []
    lease_b.on_os_lock.append(lambda t: events.append(("hook", threading.current_thread().name)))
    lease_b.on_os_lock.append(lambda t: vecfile.vector_file_checks(penv.store, t))
    real = vecfile._before_file_write

    def spy() -> None:
        events.append(("write", threading.current_thread().name))
        real()

    monkeypatch.setattr(vecfile, "_before_file_write", spy)
    token = penv.take_over(lease_b)  # step 5: the row is B's, `holds_os_lock` 0
    assert not lease_module.os_lock_held(token)
    # (a) Without the lock: nothing written, nothing checked.
    digest = file_sha(path)
    penv.commit(token, list(range(41, 51)), seed=71)
    penv.orphan(token, [5, 6])
    penv.index.publish(token, FP)
    penv.index.tombstone(token, FP, [5, 6])
    assert file_sha(path) == digest and events == []
    assert not list((penv.record.path / "vectors").glob("*.tmp"))
    for seed in (72, 73, 74):
        q = unit_rows(1, seed=seed)[0]
        assert_exact(penv_search(penv, q, 10), penv_brute(penv, q, 10))
    got = penv_search(penv, unit_rows(1, seed=75)[0], 60)
    assert not {5, 6} & {i for i, _ in got} and {41, 50} <= {i for i, _ in got}
    # (b) The owner dies: B's heartbeat takes the lock; B's next write checks, then publishes.
    penv.orphan(token, [7, 8])
    a.kill()
    wait_for(lambda: penv.row()["holds_os_lock"] == 1, timeout=WAIT_S, what="holds_os_lock 1")
    assert lease_module.os_lock_held(token) and lease_module.os_lock_checks_due(token)
    assert events == []  # the heartbeat thread ran no check
    me = threading.current_thread().name
    penv.index.publish(token, FP)
    assert events[0] == ("hook", me)
    assert events[1][0] == "write" and all(thread == me for _, thread in events)
    h = hdr(path)
    assert h["row_count"] == 50 and h["high_water"] == max_eid_p(penv)
    ids = file_ids(path)
    assert ids[40:] == list(range(41, 51))
    assert ids[4] == ids[5] == ids[6] == ids[7] == -1  # the stale-id check
    with penv.store.read() as txn:
        assert penv.index.coverage(txn, FP).delta_rows == 0
    q = unit_rows(1, seed=77)[0]
    assert_exact(penv_search(penv, q, 10), penv_brute(penv, q, 10))
    assert lease_module.file_writes_allowed(token)


def max_eid_p(p: ProcEnv) -> int:
    with p.store.read() as txn:
        return int(txn.query("SELECT max(embedding_id) FROM embeddings")[0][0])


@pytest.mark.process
@pytest.mark.slow
def test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195(penv: ProcEnv) -> None:
    a = VecChild(penv)
    assert a.ask("acquire", "state")["state"] == "acquired"
    a.ask("commit 1 30 80", "max_eid")
    a.ask("build", "generation")
    a_max = a.ask("commit 31 10 81", "max_eid")["max_eid"]
    send_line(a.proc, "publish-stall")
    a.take("at_write")
    path = penv.file()
    a.suspend()
    lease_b = penv.lease(lambda t: vecfile.vector_file_checks(penv.store, t))
    token = penv.take_over(lease_b)
    b_max = penv.commit(token, list(range(41, 51)), seed=82)
    penv.orphan(token, [35, 36])
    a.resume()
    wait_for(lambda: a.ask("lost?", "lost")["lost"] is True, timeout=30, what="A finds its loss")
    # A's free waits for the write lock A's runner holds: neither the probe nor B (trying at
    # each heartbeat) gets worker.lock meanwhile. Counted, not timed (I1 plan choice 5): three
    # of B's heartbeats, each a failed try of the lock, and `PROBE_TRIES` failed tries of the
    # probe.
    probe = LockProbe(penv)
    penv.wait_beats(3)
    probe.never_takes(PROBE_TRIES)
    assert not lease_module.os_lock_held(token)
    # The probe goes before A's append, so B is then the only process that tries the lock and
    # which of two contenders takes it is never a race the test depends on.
    probe.close()
    send_line(a.proc, "go")
    assert a.take("appended")["appended"] == a_max
    try:
        wait_for(
            lambda: lease_module.os_lock_held(token),
            timeout=30,
            what="B takes worker.lock after A's append",
        )
    except AssertionError as exc:
        err = a.stderr_text()  # before the dump, which A also writes to its stderr
        raise AssertionError(
            f"{exc}\nregistry row: {penv.row_or_none()}\nA's stderr:\n{err}"
            f"\nA's threads:\n{a.thread_dump()}"
        ) from exc
    assert a.ask("write", "write")["write"] == "LeaseLost"
    assert hdr(path)["row_count"] == 40  # B holds the lock; its hooks have not run yet
    for seed in (83, 84):
        q = unit_rows(1, seed=seed)[0]
        assert_exact(penv_search(penv, q, 10), penv_brute(penv, q, 10))
    assert lease_module.os_lock_checks_due(token)
    assert lease_module.run_due_os_lock_hooks(token)
    h = hdr(path)
    assert h["row_count"] == 50 and h["high_water"] == b_max
    assert file_ids(path)[40:] == list(range(41, 51))
    ids = file_ids(path)
    assert ids[34] == ids[35] == -1


@pytest.mark.process
@pytest.mark.slow  # waits one heartbeat for the lost hold: 1.7 to 1.9 s unloaded
def test_lock_not_freed_during_a_file_write__STO_343__STO_198(penv: ProcEnv) -> None:
    lease_a = penv.lease()
    token = penv.acquire(lease_a)
    assert lease_module.file_writes_allowed(token)
    penv.commit(token, list(range(1, 21)), seed=90)
    penv.index.rebuild(token, FP)
    path = penv.file()
    digest = file_sha(path)
    penv.commit(token, list(range(21, 26)), seed=91)
    inside = threading.Event()
    let_go = threading.Event()
    seen: list[bool] = []

    def stand_in() -> None:
        with vecfile.write_lock(penv.uid):
            seen.append(lease_module.os_lock_held(token))
            inside.set()
            let_go.wait(60)

    writer = threading.Thread(target=stand_in, name="stand-in-writer")
    writer.start()
    probe: LockProbe | None = None
    try:
        assert inside.wait(10) and seen == [True]
        penv.sql(  # a successor's acquire takes the row
            "UPDATE worker_leases SET holder_id = 'successor', generation = generation + 1"
            " WHERE corpus_uid = ?",
            (penv.uid,),
        )
        wait_for(
            lambda: not lease_module.os_lock_held(token),
            timeout=WAIT_S,
            what="the hold marked lost",
        )
        # The hold is lost but `worker.lock` is not freed while the step runs: the probe fails
        # `PROBE_TRIES` tries (counted, not timed).
        probe = LockProbe(penv)
        probe.never_takes(PROBE_TRIES)
        with pytest.raises(LeaseLost):
            penv.index.publish(token, FP)
        assert file_sha(path) == digest
    finally:
        let_go.set()
        writer.join(30)
    assert probe is not None
    wait_for(probe.took, timeout=WAIT_S, what="the probe takes worker.lock after the step")
    assert file_sha(path) == digest


@pytest.mark.process
def test_file_write_renews_a_stale_heartbeat_first__STO_198(penv: ProcEnv) -> None:
    """Task 8 deviation 9: `os_lock_held` reads memory only, so each file write first runs the
    verifier through `fence_check`, which renews a stale heartbeat and refuses a lost one."""
    lease_a = penv.lease()
    token = penv.acquire(lease_a)
    penv.commit(token, list(range(1, 11)), seed=92)
    penv.index.rebuild(token, FP)
    path = penv.file()
    held = lease_a._held[penv.uid]  # a test reaches in to stall the heartbeat
    held.stop.set()
    assert held.thread is not None
    held.thread.join(10)
    from datetime import timedelta

    held.beat_at = held.beat_at - timedelta(seconds=60)
    penv.commit(token, list(range(11, 16)), seed=93)  # this write renews first
    stale = held.beat_at
    held.beat_at = held.beat_at - timedelta(seconds=60)
    penv.index.publish(token, FP)
    assert held.beat_at > stale and hdr(path)["row_count"] == 15
    # renewal finds the row taken: no write
    penv.sql(  # a successor's acquire takes the row
        "UPDATE worker_leases SET holder_id = 'successor', generation = generation + 1"
        " WHERE corpus_uid = ?",
        (penv.uid,),
    )
    held.beat_at = held.beat_at - timedelta(seconds=60)
    digest = file_sha(path)
    with pytest.raises(LeaseLost):
        penv.index.tombstone(token, FP, [1])
    assert file_sha(path) == digest


@pytest.mark.process
@pytest.mark.slow
def test_stalled_rebuild_writes_nothing_after_losing_the_lock__STO_343__STO_113(
    penv: ProcEnv,
) -> None:
    penv.cfg.write_user("data.vectors.rebuild_batch_rows", 7, actor="test")
    variants = ["killed", "alive"] if sys.platform == "win32" else ["killed"]
    a = VecChild(penv)
    assert a.ask("acquire", "state")["state"] == "acquired"
    a.ask("commit 1 50 100", "max_eid")
    send_line(a.proc, "rebuild-stall")
    tmp = Path(a.take("between")["between"])
    assert tmp.name.startswith(f"{FP}.1.vec.") and tmp.name.endswith(".tmp")
    attempt = tmp.name[len(f"{FP}.1.vec.") : -len(".tmp")]
    generation, _, hex8 = attempt.partition("-")
    assert int(generation) >= 1 and len(hex8) == 8 and int(hex8, 16) >= 0
    digest = file_sha(tmp)
    a.suspend()
    lease_b = penv.lease(lambda t: vecfile.vector_file_checks(penv.store, t))
    token = penv.take_over(lease_b)
    penv.commit(token, list(range(51, 61)), seed=101)
    a.resume()
    wait_for(lambda: a.ask("lost?", "lost")["lost"] is True, timeout=30, what="A finds its loss")
    if "alive" in variants:
        # Windows: A alive and still stalled before batch 2, so its one handle on the `.tmp`
        # is open (STO-113 (1)); no `go` yet, because the stop closes that handle (STO-113 (2)).
        # B's checks keep A's file (a sharing error, one warning), so does B's own sweep, and
        # B's own rebuild succeeds under its own name. Then A goes on, finds the lock gone and
        # stops without a write, and the next sweep removes its file (R8-F1).
        wait_for(lambda: lease_module.os_lock_held(token), timeout=30, what="B takes the lock")
        assert lease_module.run_due_os_lock_hooks(token)  # the checks: A's file kept
        assert tmp.exists()
        sweep = vecfile.sweep_leftovers(penv.store, token)
        assert tmp.name in sweep.kept and tmp.exists()
        report = penv.index.rebuild(token, FP)
        send_line(a.proc, "go")
        assert a.take("stopped")["stopped"] is True
        assert file_sha(tmp) == digest
        assert a.ask("renames?", "renames")["renames"] == []
        assert a.proc.poll() is None  # A is alive; the stop closed its handle

        def swept() -> bool:
            return tmp.name in vecfile.sweep_leftovers(penv.store, token).removed

        wait_for(swept, timeout=15, what="the next sweep removes A's .tmp", interval=0.5)
        assert not tmp.exists()
        a.kill()
    else:
        send_line(a.proc, "go")
        assert a.take("stopped")["stopped"] is True
        assert file_sha(tmp) == digest
        assert a.ask("renames?", "renames")["renames"] == []
        assert not (penv.record.path / "vectors" / f"{FP}.1.vec").exists()
        a.kill()
        wait_for(lambda: lease_module.os_lock_held(token), timeout=30, what="B takes the lock")
        assert lease_module.run_due_os_lock_hooks(token)  # the checks remove A's .tmp
        assert not tmp.exists()
        report = penv.index.rebuild(token, FP)
    assert report.generation == 1
    path = penv.file()
    assert path.name == f"{FP}.1.vec"
    ids, matrix = stored_p(penv)
    assert file_ids(path) == [int(i) for i in ids]
    assert file_rows(path).tobytes() == matrix.tobytes()
    q = unit_rows(1, seed=102)[0]
    assert_exact(penv_search(penv, q, 10), penv_brute(penv, q, 10))


def stored_p(p: ProcEnv) -> tuple[np.ndarray, np.ndarray]:
    shim = type("Shim", (), {})()
    shim.store = p.store  # type: ignore[attr-defined]
    return stored(shim)  # type: ignore[arg-type]
