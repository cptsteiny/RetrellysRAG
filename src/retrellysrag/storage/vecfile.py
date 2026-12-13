"""Vector files and exact search (spec 02 section 8; M1 P1 plan Task 18).

One file holds one embedding space in one generation, `vectors/<fp>.<generation>.vec`: a
4,096-byte header, `capacity_rows` rows of `dim` float32 values, then `capacity_rows` signed
64-bit ids. Readers map it read-only (`numpy.memmap`, `mode="r"`); writers use ordinary file I/O
(`open(path, "r+b", buffering=0)`, `seek`, `write`), never the mapping. The file is derived:
SQLite holds the same vectors, and search confirms every candidate there (STO-117).

**Who writes (choice 2, STO-111, STO-343).** Only a lease holder that also holds `worker.lock`
writes a vector file. `publish`, `tombstone`, `rebuild` and the file removal of `delete_space`
first call `run_due_os_lock_hooks` on their own thread and write only when
`file_writes_allowed`; the checks of acquire step 6 (`vector_file_checks`,
`tombstone_stale_ids`, `sweep_leftovers`) need only `os_lock_held`, because they are what makes
writes allowed (R5-F8). Each **mutation step** (the rows, ids and counters of one append; one
tombstone; one rename; one unlink) runs as: `store.fence_check(lease)` outside the lock (the
verifier, which renews a stale heartbeat first, STO-198); the per-corpus file-write lock;
`os_lock_held(lease)` re-checked (false: nothing written, not an error); the seam
`_before_file_write()`; the mutation. `hold_writes_for_release`, appended to the lease's
`before_lock_release` at import, takes the same lock, so `worker.lock` is never freed while a
step runs. The lock is reentrant for its owning thread (R5-F6): a free that runs on a thread
that already holds it (a loss found by that thread's own write) does not deadlock. No step
calls into the lease other than `os_lock_held`, and none makes a database write while holding
the lock.

**Counters (STO-111).** Published last, in three writes: `seq + 1` at 160, the 32 bytes of
`row_count`, `live_count`, `high_water`, `epoch` at 128, `seq + 2` at 160. `read_counters`
accepts them only between two equal, even `seq` reads. An append syncs its rows and ids before
the first of those writes (torn appends, RF11-N1); a failed sync is an append's `OSError`.

**Error classes at the boundaries of this module.**

* Append or tombstone (`publish`, `tombstone`, the checks), `OSError` with `ENOSPC`: logged at
  error and swallowed; no counter is published, the delta serves, the next `publish` retries.
* Append or tombstone, any other `OSError` (EIO, a Windows lock violation): logged at error
  with corpus, fingerprint and errno; the rest of that call is skipped; a `seq` left odd makes
  the file unusable until the next `vector_file_checks` enqueues its rebuild.
* Any step, `LeaseLost` from `fence_check`: raised to the caller (give the lease up, STO-195).
* Any step, `os_lock_held` false at the re-check: nothing written, not an error; `rebuild`
  raises `FileWritesStopped` (the job is requeued with no failure counted, RR-5).
* `rebuild`, disk full: its own `.tmp` removed, `STO_DISK_FULL` raised (the job pauses).
* `rebuild`, any other error before the rename: its own `.tmp` removed (a mutation step), the
  error raised. After the rename (the swap): the file numbered above the current generation
  stays for `sweep_leftovers`; the error raised.
* A collector's unlink, `PermissionError` or other `OSError` (a Windows sharing error): kept,
  listed in `kept`, logged at warning, retried at the next sweep.
* `search_dense`, an unusable file (invalid header, odd `seq`, missing): the notice
  `STO_VECTOR_FILE_INVALID`, the SQLite rows scored (STO-125), one rebuild requested. The
  request (`request_rebuild_nowait`) is a no-wait write and never fails the search:
  `SQLITE_BUSY` or a held migration lock gives it up at debug, any other storage error at
  warning; the next search asks again (STO-055, STO-230).
* `search_dense`, a file whose counters are newer than the query's snapshot: the snapshot's
  SQLite rows scored (STO-125), no notice, no request (review R8-F4).
* The checks, a valid file ahead of SQLite after a crash (review R8-F3): the id sequence
  raised to its `high_water` (a fenced write; `LeaseLost` raised), the file made unusable
  (`seq` odd, a mutation step; an `OSError` logged at error), one rebuild enqueued.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import sqlite3
import struct
import threading
import time
import uuid
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import numpy as np

from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import canonical_json, new_id
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.records import CorpusRecord, EpochState
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage import lease as _lease_module
from retrellysrag.storage.corpus import LeaseLost, LeaseToken, ReadTxn, SqliteCorpusStore
from retrellysrag.storage.durable import fsync_dir, fsync_file, replace_with_retry
from retrellysrag.storage.jobs import PRIORITY_BACKGROUND, row_estimate
from retrellysrag.storage.lease import file_writes_allowed, os_lock_held, run_due_os_lock_hooks
from retrellysrag.storage.migrate import MigrationDeferred, Migrator
from retrellysrag.storage.protocols import DeleteSpaceReport, GenerationSweep, RebuildReport
from retrellysrag.storage.sqlite import is_disk_full, nowait_write, storage_error

log = logging.getLogger("retrellysrag.storage.vecfile")

__all__ = [
    "CACHE",
    "HEADER_BYTES",
    "MAGIC",
    "SEQ_TRIES",
    "Counters",
    "FileState",
    "FileWritesStopped",
    "MappedFile",
    "VecHeader",
    "VectorCheckReport",
    "VectorFileCache",
    "capacity_rows",
    "enqueue_rebuild",
    "file_state",
    "forget_corpus",
    "hold_writes_for_release",
    "ids_offset_for",
    "on_epoch_change",
    "pack_header",
    "read_counters",
    "sweep_below_current",
    "sweep_leftovers",
    "tombstone_stale_ids",
    "vec_file_name",
    "vector_file_checks",
    "write_lock",
]

HEADER_BYTES = 4096
MAGIC = b"RTRVEC01"
FORMAT_VERSION = 1
DTYPE_FLOAT32 = 1
FLAG_NORMALIZED = 1
SEQ_TRIES = 100  # STO-111 [CAL]
MIN_CAPACITY = 4096  # STO-112 [CAL]
STATIC_BYTES = 76
COUNTERS_OFFSET = 128
SEQ_OFFSET = 160
REBUILD_KIND = "rebuild_vector_file"
VECTORS_DIR = "vectors"

_STATIC = struct.Struct("<8sIIIIqqq16s8sI")  # bytes 0 to 75
_CRC = struct.Struct("<I")
_COUNTERS = struct.Struct("<qqqq")
_SEQ = struct.Struct("<q")
_FP_HEX = re.compile(r"[0-9a-f]{16}")
_VEC_NAME = re.compile(r"^(?P<fp>[^.]+)\.(?P<g>\d+)\.vec$")
_TMP_NAME = re.compile(r"^[^.]+\.\d+\.vec\..+\.tmp$")
_NUMPY_DTYPE = {"float16": "<f2", "float32": "<f4"}
_ID_BATCH = 500
_REPEATS = 3  # STO-117 step 5 [CAL]


class FileWritesStopped(Exception):
    """A rebuild attempt stopped because this process no longer holds `worker.lock` (RR-5).
    Internal: the job handler returns the job to `queued` with no failure counted."""


@dataclass(frozen=True)
class VecHeader:
    dim: int
    capacity_rows: int
    generation: int
    corpus_uid: str
    fingerprint: str
    ids_offset: int


@dataclass(frozen=True)
class Counters:
    row_count: int
    live_count: int
    high_water: int
    epoch: int
    seq: int


@dataclass(frozen=True)
class FileState:
    fingerprint: str
    file_name: str | None
    seq_odd: bool
    valid: bool


@dataclass(frozen=True)
class VectorCheckReport:
    enqueued: tuple[str, ...]
    tombstoned: int
    appended: int
    removed: tuple[str, ...]
    kept: tuple[str, ...]


@dataclass(frozen=True)
class _Space:
    fingerprint: str
    state: str
    dim: int
    db_dtype: str
    file_name: str | None
    file_generation: int


@dataclass(frozen=True)
class _OnDisk:
    header: VecHeader
    seq: int
    counters: Counters | None
    """None while `seq` is odd or the counters are out of range."""


# --- layout ----------------------------------------------------------------------------------


def vec_file_name(fingerprint: str, generation: int) -> str:
    """`<fp>.<generation>.vec` (STO-113)."""
    return f"{fingerprint}.{int(generation)}.vec"


def ids_offset_for(capacity: int, dim: int) -> int:
    """`4096 + capacity_rows * dim * 4`, rounded up to a multiple of 4,096."""
    raw = HEADER_BYTES + int(capacity) * int(dim) * 4
    return -(-raw // HEADER_BYTES) * HEADER_BYTES


def capacity_rows(live: int, wanting: int, headroom_pct: int) -> int:
    """STO-112: `ceil((live + wanting) * (1 + headroom_pct / 100))`, at least 4,096, in integers."""
    rows = max(0, int(live)) + max(0, int(wanting))
    return max(MIN_CAPACITY, -(-(rows * (100 + max(0, int(headroom_pct)))) // 100))


def _fingerprint_bytes(fingerprint: str) -> bytes:
    if not _FP_HEX.fullmatch(fingerprint):
        raise ValueError("a vector file needs a model fingerprint of 16 hex digits (MOD-240)")
    return bytes.fromhex(fingerprint)


def pack_header(header: VecHeader, counters: Counters) -> bytes:
    """The 4,096 header bytes of spec 02 section 8."""
    static = _STATIC.pack(
        MAGIC,
        FORMAT_VERSION,
        HEADER_BYTES,
        header.dim,
        DTYPE_FLOAT32,
        header.capacity_rows,
        header.generation,
        header.ids_offset,
        uuid.UUID(header.corpus_uid).bytes,
        _fingerprint_bytes(header.fingerprint),
        FLAG_NORMALIZED,
    )
    buf = bytearray(HEADER_BYTES)
    buf[:STATIC_BYTES] = static
    _CRC.pack_into(buf, STATIC_BYTES, zlib.crc32(static) & 0xFFFFFFFF)
    _COUNTERS.pack_into(
        buf,
        COUNTERS_OFFSET,
        counters.row_count,
        counters.live_count,
        counters.high_water,
        counters.epoch,
    )
    _SEQ.pack_into(buf, SEQ_OFFSET, counters.seq)
    return bytes(buf)


def _parse_header(buf: bytes, space: _Space, corpus_uid: str, file_size: int) -> VecHeader | None:
    """The header, or None on any mismatch with SQLite (STO-110)."""
    if len(buf) < HEADER_BYTES:
        return None
    (
        magic,
        version,
        header_bytes,
        dim,
        dtype,
        capacity,
        generation,
        ids_offset,
        uid_b,
        fp_b,
        flags,
    ) = _STATIC.unpack_from(buf, 0)
    (crc,) = _CRC.unpack_from(buf, STATIC_BYTES)
    try:
        want_uid = uuid.UUID(corpus_uid).bytes
        want_fp = _fingerprint_bytes(space.fingerprint)
    except ValueError:
        return None
    ok = (
        magic == MAGIC
        and version == FORMAT_VERSION
        and header_bytes == HEADER_BYTES
        and dtype == DTYPE_FLOAT32
        and dim == space.dim
        and capacity > 0
        and generation == space.file_generation
        and ids_offset == ids_offset_for(capacity, dim)
        and uid_b == want_uid
        and fp_b == want_fp
        and flags & FLAG_NORMALIZED
        and crc == zlib.crc32(bytes(buf[:STATIC_BYTES])) & 0xFFFFFFFF
        and file_size == ids_offset + capacity * 8
    )
    if not ok:
        return None
    return VecHeader(dim, capacity, generation, corpus_uid, space.fingerprint, ids_offset)


def _sane(header: VecHeader, counters: Counters) -> bool:
    return 0 <= counters.live_count <= counters.row_count <= header.capacity_rows


def read_counters(view: object, *, tries: int = SEQ_TRIES) -> Counters | None:
    """The counters by the seq protocol (STO-111): `seq`, the four counters, `seq` again; used
    only when both reads are equal and even. Up to `tries` attempts, then None (an unusable
    file). `view` is any buffer over the header (the mapping, or bytes)."""
    for _ in range(max(1, int(tries))):
        (first,) = _SEQ.unpack_from(view, SEQ_OFFSET)  # type: ignore[arg-type]
        if first % 2:
            continue
        row_count, live, high_water, epoch = _COUNTERS.unpack_from(view, COUNTERS_OFFSET)  # type: ignore[arg-type]
        (second,) = _SEQ.unpack_from(view, SEQ_OFFSET)  # type: ignore[arg-type]
        if first == second:
            return Counters(row_count, live, high_water, epoch, first)
    return None


def _read_on_disk(path: Path, space: _Space, corpus_uid: str) -> _OnDisk | None:
    """The header and counters by plain file reads (a writer, alone under `worker.lock`)."""
    try:
        with open(path, "rb") as fh:
            buf = fh.read(HEADER_BYTES)
            size = os.fstat(fh.fileno()).st_size
    except FileNotFoundError:
        return None
    except OSError as exc:
        log.warning(
            "vector file unreadable: corpus_uid=%s fingerprint=%s errno=%s",
            corpus_uid,
            space.fingerprint,
            exc.errno,
        )
        return None
    header = _parse_header(buf, space, corpus_uid, size)
    if header is None:
        return None
    (seq,) = _SEQ.unpack_from(buf, SEQ_OFFSET)
    counters = None
    if seq % 2 == 0:
        candidate = Counters(*_COUNTERS.unpack_from(buf, COUNTERS_OFFSET), seq)
        counters = candidate if _sane(header, candidate) else None
    return _OnDisk(header, seq, counters)


# --- file writes and seams -------------------------------------------------------------------


def _write_at(fh: BinaryIO, offset: int, data: bytes) -> None:
    """Write all of `data` at `offset` through the unbuffered handle (no `os.pwrite`: Windows)."""
    fh.seek(offset)
    view = memoryview(data)
    while view:
        n = fh.write(view)
        if not n:
            raise OSError(5, "short write")
        view = view[n:]


def _write_counters(fh: BinaryIO, seq: int, counters: Counters) -> None:
    """Publish the counters in three writes (STO-111). `seq` is the current, even value."""
    _write_at(fh, SEQ_OFFSET, _SEQ.pack(seq + 1))
    _write_at(
        fh,
        COUNTERS_OFFSET,
        _COUNTERS.pack(
            counters.row_count, counters.live_count, counters.high_water, counters.epoch
        ),
    )
    _write_at(fh, SEQ_OFFSET, _SEQ.pack(seq + 2))


def _before_file_write() -> None:
    """Seam: runs inside a mutation step, after the re-check, before the mutation (tests)."""


def _between_batches(path: Path, batch: int) -> None:
    """Seam: runs before each batch of a rebuild is written, before its re-check (tests)."""


# --- the write lock and the release hook (STO-343) -------------------------------------------

_write_locks: dict[str, threading.RLock] = {}
_write_locks_guard = threading.Lock()


def write_lock(corpus_uid: str) -> threading.RLock:
    """The per-corpus file-write lock of this process. Reentrant for its owning thread (R5-F6)."""
    with _write_locks_guard:
        found = _write_locks.get(corpus_uid)
        if found is None:
            found = _write_locks[corpus_uid] = threading.RLock()
        return found


@contextmanager
def hold_writes_for_release(token: LeaseToken) -> Iterator[None]:
    """The `before_lock_release` hook: `worker.lock` is freed only between mutation steps."""
    with write_lock(token.corpus_uid):
        yield


def _register_release_hook() -> None:
    hooks = _lease_module.before_lock_release
    hooks[:] = [
        h
        for h in hooks
        if not (
            getattr(h, "__module__", None) == __name__
            and getattr(h, "__name__", None) == "hold_writes_for_release"
        )
    ]
    hooks.append(hold_writes_for_release)


_register_release_hook()


@contextmanager
def _mutation_step(store: SqliteCorpusStore, lease: LeaseToken) -> Iterator[bool]:
    """One mutation step (STO-111): fence check outside the lock, then the lock, the re-check
    and the seam. Yields False, holding the lock, when this process no longer holds
    `worker.lock`: the caller writes nothing."""
    store.fence_check(lease)
    with write_lock(lease.corpus_uid):
        if not os_lock_held(lease):
            yield False
            return
        _before_file_write()
        yield True


# --- SQLite reads ----------------------------------------------------------------------------


def _cfg_int(store: SqliteCorpusStore, key: str, *, at_least: int | None = None) -> int:
    value = int(store._cfg.snapshot().get(key))  # type: ignore[arg-type]  # the store's own config
    return value if at_least is None else max(at_least, value)


def _space_row(txn: ReadTxn, fingerprint: str) -> _Space | None:
    rows = txn.query(
        "SELECT model_fingerprint, state, dim, db_dtype, file_name, file_generation"
        " FROM embedding_spaces WHERE model_fingerprint = ?",
        (fingerprint,),
    )
    if not rows:
        return None
    fp, state, dim, dtype, name, generation = rows[0]
    return _Space(str(fp), str(state), int(dim), str(dtype), name, int(generation))


def _all_spaces(txn: ReadTxn) -> list[_Space]:
    rows = txn.query(
        "SELECT model_fingerprint, state, dim, db_dtype, file_name, file_generation"
        " FROM embedding_spaces ORDER BY model_fingerprint"
    )
    return [_Space(str(r[0]), str(r[1]), int(r[2]), str(r[3]), r[4], int(r[5])) for r in rows]


def _live_count(txn: ReadTxn, fingerprint: str) -> int:
    return int(
        txn.query(
            "SELECT count(*) FROM embeddings INDEXED BY embeddings_live"
            " WHERE model_fingerprint = ? AND orphaned_at IS NULL",
            (fingerprint,),
        )[0][0]
    )


def _delta(txn: ReadTxn, fingerprint: str, after: int) -> list[tuple[int, int, bytes]]:
    """The non-orphan rows above `after`, by `embedding_id` (STO-120): (eid, index id, vector)."""
    return [
        (int(r[0]), int(r[1]), bytes(r[2]))
        for r in txn.query(
            "SELECT embedding_id, chunk_seq, vector FROM embeddings WHERE embedding_id > ?"
            " AND model_fingerprint = ? AND orphaned_at IS NULL ORDER BY embedding_id",
            (after, fingerprint),
        )
    ]


def _read_batch(
    txn: ReadTxn, fingerprint: str, after: int, upto: int, limit: int
) -> list[tuple[int, int, bytes]]:
    """One rebuild batch (STO-104): non-orphan rows with `after < embedding_id <= upto`."""
    return [
        (int(r[0]), int(r[1]), bytes(r[2]))
        for r in txn.query(
            "SELECT embedding_id, chunk_seq, vector FROM embeddings WHERE embedding_id > ?"
            " AND embedding_id <= ? AND model_fingerprint = ? AND orphaned_at IS NULL"
            " ORDER BY embedding_id LIMIT ?",
            (after, upto, fingerprint, limit),
        )
    ]


def _live_ids(txn: ReadTxn, fingerprint: str, ids: Iterable[int] | None) -> dict[int, int]:
    """index id -> `embedding_id` of its non-orphan row; every one when `ids` is None."""
    if ids is None:
        return {
            int(r[0]): int(r[1])
            for r in txn.query(
                "SELECT chunk_seq, embedding_id FROM embeddings INDEXED BY embeddings_live"
                " WHERE model_fingerprint = ? AND orphaned_at IS NULL",
                (fingerprint,),
            )
        }
    found: dict[int, int] = {}
    batch: list[int] = []
    for index_id in [*ids, None]:
        if index_id is not None:
            batch.append(int(index_id))
        if batch and (index_id is None or len(batch) == _ID_BATCH):
            for r in txn.query(
                "SELECT chunk_seq, embedding_id FROM embeddings WHERE model_fingerprint = ?"
                f" AND chunk_seq IN ({', '.join('?' * len(batch))}) AND orphaned_at IS NULL",
                (fingerprint, *batch),
            ):
                found[int(r[0])] = int(r[1])
            batch = []
    return found


def _to_f32(blobs: Sequence[bytes], db_dtype: str) -> np.ndarray:
    """`float32(stored value)` as an (n, dim) matrix (STO-100)."""
    flat = np.frombuffer(b"".join(blobs), dtype=_NUMPY_DTYPE[db_dtype]).astype("<f4")
    return flat.reshape(len(blobs), -1)


def _vectors_dir(store: SqliteCorpusStore) -> Path:
    return store.record.path / VECTORS_DIR


# --- rebuild jobs (TIR-028) ------------------------------------------------------------------

_PENDING_SQL = (
    "SELECT 1 FROM jobs WHERE kind = ? AND state IN ('queued', 'running', 'paused')"
    " AND json_extract(parameters_json, '$.fingerprint') = ? LIMIT 1"
)


def rebuild_pending(txn: ReadTxn, fingerprint: str) -> bool:
    """A `rebuild_vector_file` job for `fingerprint` is queued, running or paused."""
    return bool(txn.query(_PENDING_SQL, (REBUILD_KIND, fingerprint)))


def enqueue_rebuild(
    store: SqliteCorpusStore, fingerprint: str, *, compact: bool = False
) -> str | None:
    """One `rebuild_vector_file` job (cost class `free`, `PRIORITY_BACKGROUND`, the row estimate
    of the space's non-orphan rows in this transaction's snapshot) unless one for the
    fingerprint is queued, running or paused (STO-112); the job id, or None. The check and the
    insert are one transaction. Any process may call it (STO-160)."""
    batch = _cfg_int(store, "data.vectors.rebuild_batch_rows", at_least=1)
    with store.write(name="job.enqueue") as txn:
        if txn.query(_PENDING_SQL, (REBUILD_KIND, fingerprint)):
            return None
        rows = _live_count(txn, fingerprint)
        job_id = new_id("job")
        txn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, parameters_json, estimate_json,"
            " created_at, priority) VALUES (?, ?, 'free', 'queued', ?, ?, ?, ?)",
            (
                job_id,
                REBUILD_KIND,
                canonical_json({"fingerprint": fingerprint, "compact": bool(compact)}),
                canonical_json(row_estimate(rows, batch)),
                utc_now(),
                PRIORITY_BACKGROUND,
            ),
        )
    log.info(
        "job enqueued: corpus_uid=%s job_id=%s kind=%s compact=%s",
        store.record.corpus_uid,
        job_id,
        REBUILD_KIND,
        compact,
    )
    return job_id


_ENQUEUE_NOWAIT_SQL = (
    "INSERT INTO jobs (job_id, kind, cost_class, state, parameters_json, estimate_json,"
    " created_at, priority) SELECT ?, ?, 'free', 'queued', ?, ?, ?, ?"
    f" WHERE NOT EXISTS ({_PENDING_SQL})"
)


def _open_nowait(record: CorpusRecord, snapshot: ConfigSnapshot) -> sqlite3.Connection:
    """Seam: the no-wait write open of the query path (the query log's, STO-346): no
    migration, no wait on `migrate.lock`, one open attempt (budget 0), the schema version
    checked (STO-056)."""
    return Migrator("corpus").open_for_write(
        record.path / "corpus.db",
        snapshot,
        backup_dir=record.path / "migrations-backup",
        wait=False,
        migrate=False,
        budget_s=0,
    )


def request_rebuild_nowait(
    txn: ReadTxn, record: CorpusRecord, snapshot: ConfigSnapshot, fingerprint: str
) -> str | None:
    """A search's rebuild request (STO-110, STO-120): one `rebuild_vector_file` job, unless one
    is queued, running or paused, as one **no-wait write** (STO-055) so the query never waits
    for the lease holder (STO-230). The estimate counts the non-orphan rows in the caller's
    snapshot; the pending check and the insert are one statement. Returns the job id, or None.

    Error classes (the search answers from SQLite in every case; the next search asks again):
    `SQLITE_BUSY` or a held migration lock: given up silently (debug); any other storage error:
    given up, logged at warning."""
    uid = record.corpus_uid
    if rebuild_pending(txn, fingerprint):
        return None
    batch = max(1, int(snapshot.get("data.vectors.rebuild_batch_rows")))  # type: ignore[arg-type]
    job_id = new_id("job")
    params = (
        job_id,
        REBUILD_KIND,
        canonical_json({"fingerprint": fingerprint, "compact": False}),
        canonical_json(row_estimate(_live_count(txn, fingerprint), batch)),
        utc_now(),
        PRIORITY_BACKGROUND,
        REBUILD_KIND,
        fingerprint,
    )
    try:
        conn = _open_nowait(record, snapshot)
        try:
            before = conn.total_changes
            if not nowait_write(conn, _ENQUEUE_NOWAIT_SQL, params):
                log.debug(
                    "rebuild request from a search given up, the database is busy; asked again"
                    " at the next search: corpus_uid=%s fingerprint=%s",
                    uid,
                    fingerprint,
                )
                return None
            inserted = conn.total_changes > before
        finally:
            conn.close()
    except MigrationDeferred as exc:
        log.debug(
            "rebuild request from a search given up (%s); asked again at the next search:"
            " corpus_uid=%s",
            type(exc).__name__,
            uid,
        )
        return None
    except (RagError, sqlite3.Error, OSError) as exc:
        code = exc.code if isinstance(exc, RagError) else type(exc).__name__
        log.warning(
            "rebuild request from a search failed, asked again at the next search:"
            " corpus_uid=%s code=%s",
            uid,
            code,
        )
        return None
    if not inserted:
        return None
    log.info("job enqueued: corpus_uid=%s job_id=%s kind=%s", uid, job_id, REBUILD_KIND)
    return job_id


# --- the mapping cache (STO-116, STO-123) ----------------------------------------------------


@dataclass(eq=False)
class MappedFile:
    """One mapped generation file. `vectors` and `ids` are views of the mapping (no copy)."""

    corpus_uid: str
    fingerprint: str
    path: Path
    generation: int
    header: VecHeader
    mm: np.memmap
    vectors: np.ndarray
    ids: np.ndarray
    recheck: bool = False


class VectorFileCache:
    """One per process: at most `hardware.max_open_vector_files` mappings, least recently used
    unmapped first (STO-123). Dropping an entry drops this cache's references; the mapping and
    its handle close when the last search using it returns."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, str], MappedFile] = OrderedDict()

    def open_count(self) -> int:
        with self._lock:
            return len(self._entries)

    def peek(self, corpus_uid: str, fingerprint: str) -> MappedFile | None:
        with self._lock:
            return self._entries.get((corpus_uid, fingerprint))

    def acquire(
        self, corpus_uid: str, space: _Space, path: Path, *, limit: int
    ) -> MappedFile | None:
        """The mapping of `path` at the space's generation, mapped or reused; None when the file
        is missing or invalid (STO-110). A new generation replaces (closes) the old one."""
        key = (corpus_uid, space.fingerprint)
        with self._lock:
            entry = self._entries.get(key)
            if (
                entry is not None
                and entry.path == path
                and entry.generation == space.file_generation
            ):
                if not entry.recheck:
                    self._entries.move_to_end(key)
                    return entry
                if _read_on_disk(path, space, corpus_uid) is not None:
                    entry.recheck = False
                    self._entries.move_to_end(key)
                    return entry
            if entry is not None:
                del self._entries[key]  # another generation or path: close the old mapping
            on_disk = _read_on_disk(path, space, corpus_uid)
            if on_disk is None:
                return None
            header = on_disk.header
            try:
                mm = np.memmap(path, dtype=np.uint8, mode="r")
            except (OSError, ValueError):
                return None
            vector_bytes = header.capacity_rows * header.dim * 4
            vectors = mm[HEADER_BYTES : HEADER_BYTES + vector_bytes].view("<f4")
            vectors = vectors.reshape(header.capacity_rows, header.dim)
            ids = mm[header.ids_offset : header.ids_offset + header.capacity_rows * 8].view("<i8")
            entry = MappedFile(
                corpus_uid, space.fingerprint, path, header.generation, header, mm, vectors, ids
            )
            self._entries[key] = entry
            while len(self._entries) > max(1, int(limit)):
                self._entries.popitem(last=False)
            return entry

    def mark_recheck(self, corpus_uid: str) -> None:
        with self._lock:
            for (uid, _), entry in self._entries.items():
                if uid == corpus_uid:
                    entry.recheck = True

    def forget(self, corpus_uid: str, fingerprint: str | None = None) -> None:
        with self._lock:
            for key in [k for k in self._entries if k[0] == corpus_uid]:
                if fingerprint is None or key[1] == fingerprint:
                    del self._entries[key]

    def drop_path(self, path: Path) -> None:
        with self._lock:
            for key in [k for k, e in self._entries.items() if e.path == path]:
                del self._entries[key]

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


CACHE = VectorFileCache()


def on_epoch_change(corpus_uid: str, old: EpochState, new: EpochState) -> None:
    """`EpochWatch` callback (Task 23 registers it): every mapping of the corpus is rechecked
    against the space row at its next search. Opens and closes nothing (STO-153)."""
    CACHE.mark_recheck(corpus_uid)


def forget_corpus(corpus_uid: str) -> None:
    """Relocation (STO-155): drop every mapping of the corpus at once."""
    CACHE.forget(corpus_uid)


def usable_file(
    txn: ReadTxn, corpus_uid: str, vectors_dir: Path, space: _Space, *, limit: int
) -> tuple[MappedFile, Counters] | None:
    """The mapped file of the space and its counters, or None when it is unusable."""
    if space.file_name is None:
        return None
    entry = CACHE.acquire(corpus_uid, space, vectors_dir / space.file_name, limit=limit)
    if entry is None:
        return None
    counters = read_counters(entry.mm)
    if counters is None or not _sane(entry.header, counters):
        return None
    return entry, counters


# --- exact search (STO-117, STO-120, STO-121, STO-125) ---------------------------------------


def _top(scored: dict[int, float], k: int) -> list[tuple[int, float]]:
    ranked = sorted(scored.items(), key=lambda item: (-item[1], item[0]))
    return [(int(i), float(s)) for i, s in ranked[:k]]


def _keep_best(
    ids: np.ndarray, scores: np.ndarray, new_ids: np.ndarray, new_scores: np.ndarray, k: int
) -> tuple[np.ndarray, np.ndarray]:
    ids = np.concatenate([ids, new_ids])
    scores = np.concatenate([scores, new_scores])
    if len(scores) > k:
        keep = np.argpartition(scores, len(scores) - k)[len(scores) - k :]
        ids, scores = ids[keep], scores[keep]
    return ids, scores


def _sqlite_scan(
    txn: ReadTxn,
    space: _Space,
    q: np.ndarray,
    k: int,
    allowed: frozenset[int] | None,
    block: int,
) -> list[tuple[int, float]]:
    """STO-125: score the SQLite rows directly, `block` rows at a time."""
    best_ids = np.empty(0, dtype=np.int64)
    best_scores = np.empty(0, dtype=np.float32)
    after = 0
    while True:
        rows = txn.query(
            "SELECT embedding_id, chunk_seq, vector FROM embeddings WHERE embedding_id > ?"
            " AND model_fingerprint = ? AND orphaned_at IS NULL ORDER BY embedding_id LIMIT ?",
            (after, space.fingerprint, block),
        )
        if not rows:
            break
        after = int(rows[-1][0])
        kept = [r for r in rows if allowed is None or int(r[1]) in allowed]
        if kept:
            matrix = _to_f32([bytes(r[2]) for r in kept], space.db_dtype)
            ids = np.fromiter((int(r[1]) for r in kept), dtype=np.int64, count=len(kept))
            best_ids, best_scores = _keep_best(best_ids, best_scores, ids, matrix @ q, k)
        if len(rows) < block:
            break
    return _top({int(i): float(s) for i, s in zip(best_ids, best_scores, strict=True)}, k)


def _file_top(
    entry: MappedFile,
    rows: int,
    q: np.ndarray,
    want: int,
    allowed: np.ndarray | None,
    block: int,
) -> tuple[np.ndarray, np.ndarray, bool]:
    """The best `want` file rows (positions, scores) over the mapped float32 matrix, and
    whether every eligible row was taken. A tombstone (-1) or an id not in `allowed` scores
    minus infinity (STO-121 step 3)."""
    best_pos = np.empty(0, dtype=np.int64)
    best_scores = np.empty(0, dtype=np.float32)
    eligible = 0
    for start in range(0, rows, block):
        stop = min(rows, start + block)
        scores = np.asarray(entry.vectors[start:stop] @ q)
        ids = entry.ids[start:stop]
        bad = ids == -1
        if allowed is not None:
            bad |= ~np.isin(ids, allowed)
        good = (stop - start) - int(np.count_nonzero(bad))
        if good == 0:
            continue
        eligible += good
        scores[bad] = -np.inf
        take = min(want, good)
        idx = np.argpartition(scores, len(scores) - take)[len(scores) - take :]
        best_pos, best_scores = _keep_best(
            best_pos, best_scores, idx.astype(np.int64) + start, scores[idx], want
        )
    return best_pos, best_scores, eligible <= want


def _confirm(
    txn: ReadTxn,
    fingerprint: str,
    db_dtype: str,
    high_water: int,
    candidates: dict[int, float],
    q: np.ndarray,
) -> dict[int, float]:
    """STO-117: keep a file candidate only when its index id has a non-orphan row of the
    fingerprint whose `embedding_id` is at or below the file's `high_water` (above it, the
    delta holds the current vector, STO-109), and rescore it from that row."""
    if not candidates:
        return {}
    found: list[tuple[int, bytes]] = []
    ids = list(candidates)
    for start in range(0, len(ids), _ID_BATCH):
        batch = ids[start : start + _ID_BATCH]
        for index_id, embedding_id, vector in txn.query(
            "SELECT chunk_seq, embedding_id, vector FROM embeddings WHERE model_fingerprint = ?"
            f" AND chunk_seq IN ({', '.join('?' * len(batch))}) AND orphaned_at IS NULL",
            (fingerprint, *batch),
        ):
            if int(embedding_id) <= high_water:
                found.append((int(index_id), bytes(vector)))
    if not found:
        return {}
    scores = _to_f32([v for _, v in found], db_dtype) @ q
    return {index_id: float(s) for (index_id, _), s in zip(found, scores, strict=True)}


def search_dense(
    txn: ReadTxn,
    *,
    corpus_uid: str,
    corpus_id: str,
    vectors_dir: Path,
    fingerprint: str,
    query: bytes,
    k: int,
    allowed: frozenset[int] | None,
    notices: list[Notice] | None,
    block: int,
    scan_rows: int,
    delta_max: int,
    max_open: int,
    request_rebuild: Callable[[], None],
    snapshot_epoch: int,
) -> list[tuple[int, float]]:
    """Exact search of spec 02 section 8, steps 1 to 6, in the caller's read transaction.
    `snapshot_epoch` is the index epoch of that transaction (STO-152). A file whose counters
    were written at a later epoch has moved ahead of the snapshot (a publish or a tombstone
    after the query began): its rows no longer match the snapshot the candidates are confirmed
    against, so this query scores the snapshot's SQLite rows instead (STO-052, STO-117,
    STO-125; review R8-F4)."""
    space = _space_row(txn, fingerprint)
    if space is None or k <= 0:
        return []
    q = np.frombuffer(query, dtype="<f4")
    if q.size != space.dim:
        raise ValueError(f"the query has {q.size} values, not {space.dim}")
    if not np.all(np.isfinite(q)):
        raise ValueError("the query has a non-finite value")
    norm = np.float32(np.linalg.norm(q))
    if not np.isfinite(norm) or norm == 0:
        raise ValueError("the query has a zero norm")
    q = (q / norm).astype("<f4")
    if allowed is not None and not allowed:
        return []
    block = max(1, int(block))
    if space.file_name is None or _live_count(txn, fingerprint) < scan_rows:
        return _sqlite_scan(txn, space, q, k, allowed, block)
    found = usable_file(txn, corpus_uid, vectors_dir, space, limit=max_open)
    if found is None:
        if notices is not None:
            notices.append(make_notice("STO_VECTOR_FILE_INVALID", corpus=corpus_id))
        request_rebuild()
        return _sqlite_scan(txn, space, q, k, allowed, block)
    entry, counters = found
    if counters.epoch > snapshot_epoch:
        log.debug(
            "vector file ahead of the query's snapshot, SQLite rows scored: corpus_uid=%s"
            " fingerprint=%s",
            corpus_uid,
            fingerprint,
        )
        return _sqlite_scan(txn, space, q, k, allowed, block)
    delta_rows = _delta(txn, fingerprint, counters.high_water)
    if len(delta_rows) > delta_max:
        if notices is not None:
            notices.append(make_notice("STO_VECTOR_DELTA_LARGE", corpus=corpus_id))
        request_rebuild()
    delta: dict[int, float] = {}
    kept = [r for r in delta_rows if allowed is None or r[1] in allowed]
    for start in range(0, len(kept), block):
        part = kept[start : start + block]
        scores = _to_f32([r[2] for r in part], space.db_dtype) @ q
        delta.update({r[1]: float(s) for r, s in zip(part, scores, strict=True)})
    allowed_arr = None if allowed is None else np.fromiter(sorted(allowed), dtype=np.int64)
    want = 2 * k + 10  # STO-121 step 3 [CAL]
    for _ in range(1 + _REPEATS):
        positions, scores, every_row = _file_top(
            entry, counters.row_count, q, want, allowed_arr, block
        )
        candidates: dict[int, float] = {}
        for pos, score in zip(positions, scores, strict=True):
            index_id = int(entry.ids[int(pos)])
            candidates[index_id] = max(candidates.get(index_id, -np.inf), float(score))
        merged = _confirm(txn, fingerprint, space.db_dtype, counters.high_water, candidates, q)
        merged.update(delta)
        lowest = float(scores.min()) if len(scores) else -np.inf
        if every_row or sum(1 for s in merged.values() if s >= lowest) >= k:
            return _top(merged, k)
        want *= 2
    return _sqlite_scan(txn, space, q, k, allowed, block)


def file_counts(
    txn: ReadTxn, corpus_uid: str, vectors_dir: Path, fingerprint: str, *, limit: int
) -> tuple[int, int, int]:
    """(file rows, file live rows, `high_water`) of a usable file; zeros without one."""
    space = _space_row(txn, fingerprint)
    found = None if space is None else usable_file(txn, corpus_uid, vectors_dir, space, limit=limit)
    if found is None:
        return 0, 0, 0
    _, counters = found
    return counters.row_count, counters.live_count, counters.high_water


# --- writers: append and tombstone (STO-111, STO-115) ----------------------------------------


def _log_write_error(store: SqliteCorpusStore, fingerprint: str, what: str, exc: OSError) -> None:
    if is_disk_full(exc):
        log.error(
            "vector file %s failed, disk full; the delta serves and the next publish retries:"
            " corpus_uid=%s fingerprint=%s errno=%s",
            what,
            store.record.corpus_uid,
            fingerprint,
            exc.errno,
        )
    else:
        log.error(
            "vector file %s failed; the delta serves: corpus_uid=%s fingerprint=%s errno=%s",
            what,
            store.record.corpus_uid,
            fingerprint,
            exc.errno,
        )


def _append(
    store: SqliteCorpusStore, lease: LeaseToken, space: _Space, path: Path
) -> tuple[int, bool]:
    """Append the whole delta (STO-111, STO-120) as one mutation step. Returns (rows appended,
    whether the file had no room: then nothing is written, STO-112)."""
    uid = store.record.corpus_uid
    on_disk = _read_on_disk(path, space, uid)
    if on_disk is None or on_disk.counters is None:
        return 0, False
    with store.read() as txn:
        rows = _delta(txn, space.fingerprint, on_disk.counters.high_water)
        epoch = store.epoch(txn).epoch
    if not rows:
        return 0, False
    try:
        with _mutation_step(store, lease) as ok:
            if not ok:
                return 0, False
            current = _read_on_disk(path, space, uid)  # another thread may have appended
            if current is None or current.counters is None:
                return 0, False
            c = current.counters
            rows = [r for r in rows if r[0] > c.high_water]
            if not rows:
                return 0, False
            if c.row_count + len(rows) > current.header.capacity_rows:
                full = True
            else:
                full = False
                n = len(rows)
                matrix = _to_f32([r[2] for r in rows], space.db_dtype)
                ids = np.fromiter((r[1] for r in rows), dtype="<i8", count=n)
                with open(path, "r+b", buffering=0) as fh:
                    _write_at(fh, HEADER_BYTES + c.row_count * space.dim * 4, matrix.tobytes())
                    _write_at(fh, current.header.ids_offset + c.row_count * 8, ids.tobytes())
                    # RF11-N1 (spec 02, torn appends): the rows and ids are durable before the
                    # first counter write that publishes them, so a power cut never leaves
                    # counters over rows that read as zero. A failed sync raises `OSError`
                    # here: no counter is written and the delta serves the rows.
                    fsync_file(fh.fileno())
                    # RF11-N2: `epoch` was read before the lock; another thread's step may have
                    # written a later one since. The counters' epoch never moves back.
                    _write_counters(
                        fh,
                        c.seq,
                        Counters(
                            c.row_count + n,
                            c.live_count + n,
                            rows[-1][0],
                            max(c.epoch, epoch),
                            c.seq + 2,
                        ),
                    )
    except OSError as exc:
        _log_write_error(store, space.fingerprint, "append", exc)
        return 0, False
    if full:
        return 0, True
    return len(rows), False


def _stale_positions(
    ids: np.ndarray, live: dict[int, int], high_water: int, only: set[int] | None
) -> np.ndarray:
    """File rows to tombstone: every row of an id with no non-orphan row, or whose row is above
    `high_water` (in the delta); otherwise every row of the id but its last (a replaced vector
    appended again, STO-109)."""
    mask = ids != -1
    if only is not None:
        mask &= np.isin(ids, np.fromiter(only, dtype=np.int64, count=len(only)))
    positions = np.nonzero(mask)[0]
    if positions.size == 0:
        return positions
    values = ids[positions]
    order = np.lexsort((positions, values))
    values, positions = values[order], positions[order]
    last = np.ones(len(values), dtype=bool)
    last[:-1] = values[:-1] != values[1:]
    current = np.fromiter(
        (int(v) in live and live[int(v)] <= high_water for v in values),
        dtype=bool,
        count=len(values),
    )
    return np.sort(positions[~(last & current)])


def _tombstone(
    store: SqliteCorpusStore,
    lease: LeaseToken,
    space: _Space,
    path: Path,
    only: set[int] | None,
) -> int:
    """Tombstone stale rows (STO-115) as one mutation step; the count written."""
    uid = store.record.corpus_uid
    on_disk = _read_on_disk(path, space, uid)
    if on_disk is None or on_disk.counters is None or on_disk.counters.row_count == 0:
        return 0
    header, c = on_disk.header, on_disk.counters
    try:
        with open(path, "rb") as fh:
            fh.seek(header.ids_offset)
            ids = np.frombuffer(fh.read(c.row_count * 8), dtype="<i8")
    except OSError as exc:
        _log_write_error(store, space.fingerprint, "tombstone", exc)
        return 0
    wanted = None if only is None else {int(i) for i in ids if int(i) in only}
    if wanted is not None and not wanted:
        return 0
    with store.read() as txn:
        live = _live_ids(txn, space.fingerprint, wanted)
    stale = _stale_positions(ids, live, c.high_water, only)
    if stale.size == 0:
        return 0
    epoch = store.epoch().epoch
    try:
        with _mutation_step(store, lease) as ok:
            if not ok:
                return 0
            current = _read_on_disk(path, space, uid)
            if current is None or current.counters is None:
                return 0
            now = current.counters
            with open(path, "r+b", buffering=0) as fh:
                fh.seek(header.ids_offset)
                fresh = np.frombuffer(fh.read(now.row_count * 8), dtype="<i8")
                stale = stale[fresh[stale] == ids[stale]]  # rows still holding the stale id
                if stale.size == 0:
                    return 0
                for pos in stale:
                    _write_at(fh, header.ids_offset + int(pos) * 8, _SEQ.pack(-1))
                _write_counters(
                    fh,
                    now.seq,
                    Counters(
                        now.row_count,
                        now.live_count - int(stale.size),
                        now.high_water,
                        max(now.epoch, epoch),  # RF11-N2: never back, as in `_append`
                        now.seq + 2,
                    ),
                )
    except OSError as exc:
        _log_write_error(store, space.fingerprint, "tombstone", exc)
        return 0
    return int(stale.size)


def _over_compaction(on_disk: _OnDisk | None, pct: int) -> bool:
    if on_disk is None or on_disk.counters is None or on_disk.counters.row_count == 0:
        return False
    c = on_disk.counters
    return (c.row_count - c.live_count) * 100 > max(0, pct) * c.row_count


def _space_and_file(store: SqliteCorpusStore, fingerprint: str) -> tuple[_Space, Path] | None:
    with store.read() as txn:
        space = _space_row(txn, fingerprint)
    if space is None or space.file_name is None:
        return None
    return space, _vectors_dir(store) / space.file_name


def publish(store: SqliteCorpusStore, lease: LeaseToken, fingerprint: str) -> None:
    """Append the committed rows above the file's `high_water` (STO-111). Nothing is written
    unless writes are allowed, the file is valid and its `seq` even; a retired space's file is
    read-only (STO-118). One rebuild is enqueued when there is no file and the space has at
    least `sqlite_scan_rows` rows, or the append has no room (STO-112, STO-113)."""
    store.fence_check(lease)
    run_due_os_lock_hooks(lease)
    if not file_writes_allowed(lease):
        return
    with store.read() as txn:
        space = _space_row(txn, fingerprint)
        live = 0 if space is None else _live_count(txn, fingerprint)
    if space is None or space.state == "retired":
        return
    if space.file_name is None:
        if live > 0 and live >= _cfg_int(store, "data.vectors.sqlite_scan_rows"):
            enqueue_rebuild(store, fingerprint)
        return
    _, full = _append(store, lease, space, _vectors_dir(store) / space.file_name)
    if full:
        enqueue_rebuild(store, fingerprint)


def tombstone(
    store: SqliteCorpusStore, lease: LeaseToken, fingerprint: str, index_ids: Iterable[int]
) -> None:
    """Tombstone the file rows of `index_ids` after the commit that unindexed them (STO-115);
    one compacting rebuild is enqueued once tombstones pass `compact_tombstone_pct` (STO-114)."""
    wanted = {int(i) for i in index_ids}
    store.fence_check(lease)
    run_due_os_lock_hooks(lease)
    if not wanted or not file_writes_allowed(lease):
        return
    found = _space_and_file(store, fingerprint)
    if found is None or found[0].state == "retired":
        return
    space, path = found
    if _tombstone(store, lease, space, path, wanted) == 0:
        return
    pct = _cfg_int(store, "data.vectors.compact_tombstone_pct")
    if _over_compaction(_read_on_disk(path, space, store.record.corpus_uid), pct):
        enqueue_rebuild(store, fingerprint, compact=True)


def tombstone_stale_ids(store: SqliteCorpusStore, lease: LeaseToken, fingerprint: str) -> int:
    """STO-115 at lease start: tombstone ids the file holds without a current non-orphan row.
    For a holder that holds `worker.lock` (`os_lock_held`); otherwise 0 and nothing written."""
    if not os_lock_held(lease):
        return 0
    store.fence_check(lease)
    found = _space_and_file(store, fingerprint)
    if found is None:
        return 0
    return _tombstone(store, lease, found[0], found[1], None)


# --- rebuild (STO-113, STO-114) --------------------------------------------------------------


def _unlink_step(
    store: SqliteCorpusStore, lease: LeaseToken, path: Path
) -> tuple[bool, int] | None:
    """One unlink as a mutation step. (removed, bytes) or None when the lock is gone."""
    with _mutation_step(store, lease) as ok:
        if not ok:
            return None
        return _unlink(path)


def _unlink(path: Path) -> tuple[bool, int]:
    try:
        size = path.stat().st_size
        path.unlink()
    except FileNotFoundError:
        return True, 0
    except OSError as exc:  # a Windows sharing error: kept, retried at the next sweep
        log.warning("vector file kept, retried later: name=%s errno=%s", path.name, exc.errno)
        return False, 0
    return True, size


def _remove_own_tmp(store: SqliteCorpusStore, lease: LeaseToken, tmp: Path) -> None:
    """A failed attempt removes its own `.tmp` (a mutation step); without the lock or the lease
    the file is left to `sweep_leftovers`."""
    try:
        _unlink_step(store, lease, tmp)
    except LeaseLost:
        pass


def _swap(
    store: SqliteCorpusStore,
    lease: LeaseToken,
    fingerprint: str,
    name: str,
    generation: int,
    previous: int,
) -> None:
    """STO-113 step 5: one fenced write setting `file_name` and `file_generation`, raising the
    epoch with reason `generation`."""
    with store.write(name="vector.swap", lease=lease, exempt="swap") as txn:
        changed = txn.execute(
            "UPDATE embedding_spaces SET file_name = ?, file_generation = ?"
            " WHERE model_fingerprint = ? AND file_generation = ?",
            (name, generation, fingerprint, previous),
        )
        if changed != 1:
            raise RuntimeError("the space's file generation changed during the rebuild")
        store.bump_epoch(txn, "generation")


_rebuild_locks: dict[tuple[str, str], threading.Lock] = {}


def _rebuild_lock(corpus_uid: str, fingerprint: str) -> threading.Lock:
    """One lock per space in this process: its rebuilds run one at a time, so a second never
    reads the generation the first is about to make current and renames onto it (STO-116;
    review R8-F5). Other processes are excluded by `worker.lock` (STO-111)."""
    with _write_locks_guard:
        found = _rebuild_locks.get((corpus_uid, fingerprint))
        if found is None:
            found = _rebuild_locks[(corpus_uid, fingerprint)] = threading.Lock()
        return found


def rebuild(
    store: SqliteCorpusStore,
    lease: LeaseToken,
    fingerprint: str,
    *,
    wanting: Callable[[ReadTxn], int],
    compact: bool = False,
) -> RebuildReport:
    """Build generation `g + 1` from SQLite into this attempt's own `.tmp`, rename it, swap
    (STO-113). Raises `FileWritesStopped` when writes are not allowed or `worker.lock` is lost
    between batches or before the rename; the `.tmp` is then left for `sweep_leftovers`. A
    second rebuild of the same space in this process waits for the first (R8-F5)."""
    with _rebuild_lock(store.record.corpus_uid, fingerprint):
        return _rebuild(store, lease, fingerprint, wanting=wanting, compact=compact)


def _rebuild(
    store: SqliteCorpusStore,
    lease: LeaseToken,
    fingerprint: str,
    *,
    wanting: Callable[[ReadTxn], int],
    compact: bool,
) -> RebuildReport:
    started = time.monotonic()
    store.fence_check(lease)
    run_due_os_lock_hooks(lease)
    if not file_writes_allowed(lease):
        raise FileWritesStopped("this process does not hold worker.lock")
    batch_rows = _cfg_int(store, "data.vectors.rebuild_batch_rows", at_least=1)
    headroom = _cfg_int(store, "data.vectors.headroom_pct")
    with store.read() as txn:
        space = _space_row(txn, fingerprint)
        if space is None:
            raise ValueError("no embedding space has this fingerprint")
        live = _live_count(txn, fingerprint)
        pending = wanting(txn)
        high = int(
            txn.query(
                "SELECT COALESCE(max(embedding_id), 0) FROM embeddings WHERE model_fingerprint = ?",
                (fingerprint,),
            )[0][0]
        )
        epoch = store.epoch(txn).epoch
    _fingerprint_bytes(fingerprint)
    capacity = capacity_rows(live, pending, headroom)
    generation = space.file_generation + 1
    header = VecHeader(
        space.dim,
        capacity,
        generation,
        store.record.corpus_uid,
        fingerprint,
        ids_offset_for(capacity, space.dim),
    )
    vectors_dir = _vectors_dir(store)
    vectors_dir.mkdir(parents=True, exist_ok=True)
    final = vectors_dir / vec_file_name(fingerprint, generation)
    tmp = vectors_dir / f"{final.name}.{lease.generation}-{secrets.token_hex(4)}.tmp"
    fh: BinaryIO | None = None
    renamed = False
    written = 0
    try:
        fd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        fh = os.fdopen(fd, "r+b", buffering=0)
        fh.truncate(header.ids_offset + capacity * 8)
        after = 0
        batch_no = 0
        while True:
            with store.read() as txn:
                rows = _read_batch(txn, fingerprint, after, high, batch_rows)
            if not rows:
                break
            _between_batches(tmp, batch_no)
            if not os_lock_held(lease):
                raise FileWritesStopped("worker.lock was freed during the rebuild")
            if written + len(rows) > capacity:
                raise RuntimeError("more rows than the capacity computed for the rebuild")
            matrix = _to_f32([r[2] for r in rows], space.db_dtype)
            ids = np.fromiter((r[1] for r in rows), dtype="<i8", count=len(rows))
            _write_at(fh, HEADER_BYTES + written * space.dim * 4, matrix.tobytes())
            _write_at(fh, header.ids_offset + written * 8, ids.tobytes())
            written += len(rows)
            after = rows[-1][0]
            batch_no += 1
            if len(rows) < batch_rows:
                break
        _write_at(fh, 0, pack_header(header, Counters(written, written, high, epoch, 0)))
        fsync_file(fh.fileno())
        fh.close()
        fh = None
        with _mutation_step(store, lease) as ok:
            if not ok:
                raise FileWritesStopped("worker.lock was freed before the rename")
            replace_with_retry(tmp, final)
            renamed = True
        fsync_dir(vectors_dir)
        _swap(store, lease, fingerprint, final.name, generation, space.file_generation)
    except FileWritesStopped:
        if fh is not None:
            fh.close()
        log.warning(
            "vector file rebuild stopped without worker.lock: corpus_uid=%s fingerprint=%s",
            store.record.corpus_uid,
            fingerprint,
        )
        raise
    except BaseException as exc:
        if fh is not None:
            fh.close()
        if not renamed:
            _remove_own_tmp(store, lease, tmp)
        if isinstance(exc, OSError) and is_disk_full(exc):
            raise storage_error("STO_DISK_FULL") from exc
        raise
    log.info(
        "vector file rebuilt: corpus_uid=%s fingerprint=%s generation=%d rows=%d",
        store.record.corpus_uid,
        fingerprint,
        generation,
        written,
    )
    return RebuildReport(
        fingerprint=fingerprint,
        generation=generation,
        file_name=final.name,
        rows=written,
        live_rows=written,
        compacted=bool(compact),
        seconds=time.monotonic() - started,
    )


# --- collectors (STO-116) and delete_space (STO-107) -----------------------------------------


def _generations(store: SqliteCorpusStore) -> dict[str, int]:
    with store.read() as txn:
        return {
            str(r[0]): int(r[1])
            for r in txn.query("SELECT model_fingerprint, file_generation FROM embedding_spaces")
        }


def _listing(directory: Path) -> list[Path]:
    try:
        return sorted(p for p in directory.iterdir() if p.is_file())
    except FileNotFoundError:
        return []


def sweep_below_current(store: SqliteCorpusStore) -> GenerationSweep:
    """Delete, without `worker.lock`, each `*.vec` below its space's `file_generation` (read in
    a committed snapshot) and each `*.vec` of no space row (STO-116). Never a file at or above
    the current generation. A sharing error keeps the file (warning; retried next time)."""
    generations = _generations(store)
    removed: list[str] = []
    kept: list[str] = []
    freed = 0
    for path in _listing(_vectors_dir(store)):
        match = _VEC_NAME.match(path.name)
        if match is None:
            continue
        fp, generation = match.group("fp"), int(match.group("g"))
        if fp in generations and generation >= generations[fp]:
            continue
        CACHE.drop_path(path)
        ok, size = _unlink(path)
        (removed if ok else kept).append(path.name)
        freed += size
    return GenerationSweep(tuple(removed), tuple(kept), freed)


def sweep_leftovers(store: SqliteCorpusStore, lease: LeaseToken) -> GenerationSweep:
    """The lock holder's sweep (STO-116): files numbered above their space's current generation
    and every `*.vec.*.tmp` in `vectors/`, each removal a mutation step. Without `worker.lock`
    nothing is removed."""
    if not os_lock_held(lease):
        return GenerationSweep((), (), 0)
    store.fence_check(lease)
    generations = _generations(store)
    removed: list[str] = []
    kept: list[str] = []
    freed = 0
    for path in _listing(_vectors_dir(store)):
        match = _VEC_NAME.match(path.name)
        above = (
            match is not None
            and match.group("fp") in generations
            and int(match.group("g")) > generations[match.group("fp")]
        )
        if not above and not _TMP_NAME.match(path.name):
            continue
        result = _unlink_step(store, lease, path)
        if result is None:
            break  # the lock is gone: write nothing more
        ok, size = result
        (removed if ok else kept).append(path.name)
        freed += size
    return GenerationSweep(tuple(removed), tuple(kept), freed)


def delete_space(
    store: SqliteCorpusStore, lease: LeaseToken, fingerprint: str
) -> DeleteSpaceReport:
    """STO-107: refuse the `active` space; delete the rows in batches of `rebuild_batch_rows`
    (one fenced write each, epoch reason `space`), then the space row with its re-embed marks
    (spec 02 section 5, Re-embed marks) in one transaction, then its files when
    writes are allowed (otherwise a later `sweep_below_current` removes them). This schema has
    no `ann_indexes` table yet (M7)."""
    with store.read() as txn:
        space = _space_row(txn, fingerprint)
    if space is None:
        raise ValueError("no embedding space has this fingerprint")
    if space.state == "active":
        raise ValueError("the active embedding space cannot be deleted")
    batch = _cfg_int(store, "data.vectors.rebuild_batch_rows", at_least=1)
    deleted = 0
    while True:
        with store.write(name="vector.delete_space", lease=lease, content=True) as txn:
            rows = txn.query(
                "SELECT embedding_id FROM embeddings WHERE model_fingerprint = ?"
                " ORDER BY embedding_id LIMIT ?",
                (fingerprint, batch),
            )
            if rows:
                deleted += txn.execute(
                    "DELETE FROM embeddings WHERE model_fingerprint = ? AND embedding_id <= ?",
                    (fingerprint, int(rows[-1][0])),
                )
                store.bump_epoch(txn, "space")
        if len(rows) < batch:
            break
    with store.write(name="vector.delete_space", lease=lease, content=True) as txn:
        txn.execute("DELETE FROM reembed_marks WHERE model_fingerprint = ?", (fingerprint,))
        txn.execute("DELETE FROM embedding_spaces WHERE model_fingerprint = ?", (fingerprint,))
        store.bump_epoch(txn, "space")
    CACHE.forget(store.record.corpus_uid, fingerprint)
    removed: list[str] = []
    kept: list[str] = []
    run_due_os_lock_hooks(lease)
    if file_writes_allowed(lease):
        prefix = f"{fingerprint}."
        for path in _listing(_vectors_dir(store)):
            if not path.name.startswith(prefix):
                continue
            if not (_VEC_NAME.match(path.name) or _TMP_NAME.match(path.name)):
                continue
            result = _unlink_step(store, lease, path)
            if result is None:
                break
            (removed if result[0] else kept).append(path.name)
    return DeleteSpaceReport(fingerprint, deleted, tuple(removed), tuple(kept))


# --- acquire step 6 (STO-111, STO-115, STO-116) ----------------------------------------------


def file_state(store: SqliteCorpusStore, fingerprint: str) -> FileState:
    """Whether the space's file is valid and whether its `seq` is odd (committed snapshot)."""
    with store.read() as txn:
        space = _space_row(txn, fingerprint)
    if space is None or space.file_name is None:
        return FileState(fingerprint, None, False, False)
    on_disk = _read_on_disk(_vectors_dir(store) / space.file_name, space, store.record.corpus_uid)
    if on_disk is None:
        return FileState(fingerprint, space.file_name, False, False)
    odd = on_disk.seq % 2 == 1
    return FileState(fingerprint, space.file_name, odd, odd or on_disk.counters is not None)


def _raise_sequence(store: SqliteCorpusStore, lease: LeaseToken, high_water: int) -> bool:
    """The `embeddings` id sequence raised to at least the file's `high_water` (one fenced
    write, only when it is lower), so no `embedding_id` at or below `high_water` is given
    again after a power cut lost the commit that issued it (STO-120; review R8-F3)."""
    sql = "SELECT seq FROM sqlite_sequence WHERE name = 'embeddings'"
    with store.read() as txn:
        rows = txn.query(sql)
    if rows and int(rows[0][0]) >= high_water:
        return False
    with store.write(name="vector.sequence", lease=lease) as txn:
        rows = txn.query(sql)
        if rows and int(rows[0][0]) >= high_water:
            return False
        if rows:
            txn.execute(
                "UPDATE sqlite_sequence SET seq = ? WHERE name = 'embeddings'", (high_water,)
            )
        else:
            txn.execute(
                "INSERT INTO sqlite_sequence (name, seq) VALUES ('embeddings', ?)", (high_water,)
            )
    log.warning(
        "embedding id sequence below a vector file's high_water after a crash, raised:"
        " corpus_uid=%s high_water=%d",
        store.record.corpus_uid,
        high_water,
    )
    return True


def _ahead_of_sqlite(
    store: SqliteCorpusStore, space: _Space, path: Path, header: VecHeader, counters: Counters
) -> str | None:
    """Why a valid file is ahead of SQLite after a crash, or None (review R8-F3): its counters
    were written at an epoch SQLite no longer has (`epoch`), or a non-orphan row at or below its
    `high_water` is not among its ids (`rows`: a reused id, or ids lost from a torn append).
    Either way neither the file nor the delta (STO-120) would serve that row."""
    with store.read() as txn:
        epoch = store.epoch(txn).epoch
        live = [
            int(r[0])
            for r in txn.query(
                "SELECT chunk_seq FROM embeddings WHERE model_fingerprint = ?"
                " AND orphaned_at IS NULL AND embedding_id <= ?",
                (space.fingerprint, counters.high_water),
            )
        ]
    if counters.epoch > epoch:
        return "epoch"
    if not live:
        return None
    try:
        with open(path, "rb") as fh:
            fh.seek(header.ids_offset)
            ids = np.frombuffer(fh.read(counters.row_count * 8), dtype="<i8")
    except OSError as exc:
        log.warning(
            "vector file ids unreadable: corpus_uid=%s fingerprint=%s errno=%s",
            store.record.corpus_uid,
            space.fingerprint,
            exc.errno,
        )
        return None
    filed = ids[ids != -1]
    wanted = np.fromiter(live, dtype=np.int64, count=len(live))
    return None if bool(np.isin(wanted, filed).all()) else "rows"


def _invalidate(store: SqliteCorpusStore, lease: LeaseToken, space: _Space, path: Path) -> None:
    """Make the file unusable to every reader until its rebuild, as one mutation step: `seq`
    left odd, the state a crash between the publishing writes leaves (STO-111). Readers then
    score the SQLite rows (STO-125) and the next checks enqueue the rebuild again if needed."""
    try:
        with _mutation_step(store, lease) as ok:
            if not ok:
                return
            current = _read_on_disk(path, space, store.record.corpus_uid)
            if current is None or current.counters is None:
                return
            with open(path, "r+b", buffering=0) as fh:
                _write_at(fh, SEQ_OFFSET, _SEQ.pack(current.seq + 1))
    except OSError as exc:
        _log_write_error(store, space.fingerprint, "invalidation", exc)


def vector_file_checks(store: SqliteCorpusStore, lease: LeaseToken) -> VectorCheckReport:
    """The vector part of acquire step 6, run once when the holder first holds `worker.lock`
    (Task 21 registers it on `on_os_lock`). Per space with a file: an odd `seq` or an invalid
    header enqueues one rebuild; the id sequence is raised to the file's `high_water`; a file
    ahead of SQLite after a crash (`_ahead_of_sqlite`) is made unusable (`seq` odd) and one
    rebuild enqueued (R8-F3); stale ids are tombstoned; a compacting rebuild is enqueued past
    `compact_tombstone_pct`. Then `sweep_leftovers`, then the delta of each valid file with
    room is appended (a file without room is skipped and one rebuild enqueued). Needs
    `os_lock_held` only (R5-F8); without it nothing is written."""
    if not os_lock_held(lease):
        return VectorCheckReport((), 0, 0, (), ())
    store.fence_check(lease)
    pct = _cfg_int(store, "data.vectors.compact_tombstone_pct")
    uid = store.record.corpus_uid
    with store.read() as txn:
        spaces = [s for s in _all_spaces(txn) if s.file_name is not None and s.state != "retired"]
    enqueued: list[str] = []
    tombstoned = 0
    good: list[tuple[_Space, Path]] = []
    for space in spaces:
        path = _vectors_dir(store) / str(space.file_name)
        on_disk = _read_on_disk(path, space, uid)
        if on_disk is None or on_disk.counters is None:
            job = enqueue_rebuild(store, space.fingerprint)
            if job is not None:
                enqueued.append(job)
            continue
        _raise_sequence(store, lease, on_disk.counters.high_water)
        why = _ahead_of_sqlite(store, space, path, on_disk.header, on_disk.counters)
        if why is not None:
            log.warning(
                "vector file ahead of SQLite after a crash (%s), made unusable until rebuilt:"
                " corpus_uid=%s fingerprint=%s",
                why,
                uid,
                space.fingerprint,
            )
            _invalidate(store, lease, space, path)
            job = enqueue_rebuild(store, space.fingerprint)
            if job is not None:
                enqueued.append(job)
            continue
        tombstoned += _tombstone(store, lease, space, path, None)
        if _over_compaction(_read_on_disk(path, space, uid), pct):
            job = enqueue_rebuild(store, space.fingerprint, compact=True)
            if job is not None:
                enqueued.append(job)
        good.append((space, path))
    sweep = sweep_leftovers(store, lease)
    appended = 0
    for space, path in good:
        n, full = _append(store, lease, space, path)
        appended += n
        if full:
            job = enqueue_rebuild(store, space.fingerprint)
            if job is not None:
                enqueued.append(job)
    return VectorCheckReport(tuple(enqueued), tombstoned, appended, sweep.removed, sweep.kept)
