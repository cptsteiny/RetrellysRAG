"""The originals store: content-addressed files under `originals/` (spec 02 section 10).

* An object is the raw bytes at `originals/<first two hex>/<sha256>` (STO-003, STO-140). `put`
  writes to `tmp/` while hashing, flushes and syncs the file, replaces it into place with the
  file retry rule and syncs the fan-out directory, so a crash leaves no half-written object
  under its final name. An existing object is kept (DAT-051).
* The `originals` row and `original_state = 'stored'` are written by `record`, in the
  caller's document transaction, after the file exists (STO-061).
* `purge` (STO-143, P1 plan choice 3) is a content write of the lease holder. Under the
  per-corpus purge mutex of this process (SR-17) it (1) applies the heartbeat rule (STO-198)
  and reads the fence (STO-197) outside any write transaction, then runs `recover_moved`;
  (2) moves each object to `tmp/purge-<sha256>-<uuid7>.tmp` and sets its modification time to
  now; (3) in one fenced transaction deletes the rows, sets `original_state = 'purged'` and
  writes the `original_purged` events with the epoch raise; (4) after the commit deletes the
  moved files and removes empty fan-out directories. If the transaction is refused or fails,
  (5) each moved file goes back to its object path, or is dropped when an object is already
  there (a successor's `put` wrote the same bytes again), and the error is raised. A
  superseded holder therefore never deletes an object a successor references (STO-343).
* `release` is the per-version form (`release_originals`, SR-7): it purges the named versions
  only and moves an object only when no other version holds it as `stored`.
* `recover_moved` puts back each `tmp/purge-*` file whose content still has a `stored`
  version and deletes the others; `moved_pending` lists them, from the directory alone. Each
  file is decided inside a fenced write transaction, which holds the database write lock
  while it re-reads the versions and moves the file (R11-F3): a superseded holder gets
  `LeaseLost` and touches nothing, and no purge commits between that read and the move. A
  purge that finds an object missing at its path recovers that hash's moved files (another
  holder's move) and tries the move once more.

`record` runs inside the caller's transaction and the caller holds the lease for it. Because
`record` changes `source_versions`, a query-visible table, the caller's transaction must raise
the epoch (MST-123).

Error classes (P1 plan, section "Error boundaries"):

* `purge` and `release`: `LeaseLost` at the fence read stops before any file is touched;
  `LeaseLost` or any other error in the row transaction (`STO_DISK_FULL` among them) moves the
  files back (step 5) and is raised. A move that still fails after the file retry rule keeps
  the object and its row: reported `failed`. A moved file that cannot be deleted after the
  commit is left for `recover_moved` and not counted in `bytes_freed` (OPS-192).
* `recover_moved`: `LeaseLost` (from the fence read or a file's fenced transaction) and
  `STO_DB_CORRUPT` propagate. A raw `sqlite3` error is translated with the storage rules
  first (a busy read is not translated by the read transaction). Any other storage error of
  the fence read (`STO_DB_BUSY`) is logged at warning and touches nothing (returns 0); of a
  file's transaction, it is logged and the call stops there (files already done stay done).
  The call never makes the holder give up the lease for these. A file whose move back or
  deletion still fails after the file retry rule is logged at warning with its hash, left in
  place (still listed by `moved_pending`) and skipped.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import random
import re
import sqlite3
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Literal

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import uuid7
from retrellysrag.model.timefmt import utc_now
from retrellysrag.security.files import private_dir
from retrellysrag.storage.corpus import LeaseToken, ReadTxn, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.durable import (
    REPLACE_DELAY_RANGE_S,
    REPLACE_RETRIES,
    fsync_dir,
    fsync_file,
    replace_with_retry,
)
from retrellysrag.storage.sqlite import translate

if TYPE_CHECKING:
    from retrellysrag.storage.protocols import MovedObject

log = logging.getLogger("retrellysrag.storage.originals")

__all__ = ["PURGE_PREFIX", "DirOriginalsStore", "OriginalRecord", "PurgeReport", "PutResult"]

_CHUNK = 1 << 20
_HASH = re.compile(r"[0-9a-f]{64}")
_PURGE_EPOCH_REASON = "originals"  # STO-151

PURGE_PREFIX = "purge-"
"""The name prefix of an object moved aside by a purge, in the corpus's `tmp/` (STO-143).
`collect_tmp` skips these files whatever their age (STO-279, Task 21)."""
_MOVED_NAME = re.compile(PURGE_PREFIX + r"([0-9a-f]{64})-[0-9A-Za-z-]+\.tmp")

# A hard link is how a moved object goes back without replacing one already there. These
# errors mean the file system has none; the fallback is a check and a replace (see `_place`).
_NO_LINK = frozenset(
    {errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EXDEV, errno.EMLINK, errno.ENOSYS}
)

_mutexes: dict[str, threading.Lock] = {}
_mutexes_guard = threading.Lock()

_sleep = time.sleep


@dataclass(frozen=True)
class PutResult:
    content_sha256: str
    size_bytes: int
    existed: bool
    storage_ref: str


@dataclass(frozen=True)
class OriginalRecord:
    content_sha256: str
    size_bytes: int
    has_secret: bool
    storage_ref: str


@dataclass(frozen=True)
class PurgeReport:
    """What a purge or a release did (STO-143, OPS-192).

    `purged`: the content hashes whose `originals` rows the transaction deleted. `failed`: the
    hashes whose object could not be moved aside (file and row kept; for `release`, the named
    versions holding it stay `stored`). `bytes_freed`: the size of each object counted once,
    and only once its moved file is deleted (or found already gone); a moved file whose
    deletion failed waits for `recover_moved` and is listed by `moved_pending()`."""

    purged: tuple[str, ...]
    failed: tuple[str, ...]
    bytes_freed: int


def _purge_mutex(corpus_uid: str) -> threading.Lock:
    """The process's purge mutex of a corpus (SR-17), shared by `purge`, `release` and
    `recover_moved` of every `DirOriginalsStore` of that corpus in this process. It orders the
    threads of one process; the fence orders processes."""
    with _mutexes_guard:
        mutex = _mutexes.get(corpus_uid)
        if mutex is None:
            mutex = _mutexes[corpus_uid] = threading.Lock()
        return mutex


def _check_hash(content_sha256: str) -> str:
    if not _HASH.fullmatch(content_sha256):
        raise ValueError("a content hash is 64 lowercase hex characters")
    return content_sha256


def _write_chunk(handle: BinaryIO, data: bytes) -> None:
    handle.write(data)


def _unlink(path: Path) -> None:
    os.unlink(path)


def _delete_with_retry(path: Path) -> int:
    """Delete `path`, retrying a sharing error as STO-140 says; returns the bytes it held.

    A file that is already gone frees 0 bytes. Raises `OSError` when the retries run out.
    """
    for attempt in range(REPLACE_RETRIES + 1):
        try:
            size = path.stat().st_size
            _unlink(path)
            return size
        except FileNotFoundError:
            return 0
        except PermissionError:
            if attempt == REPLACE_RETRIES:
                raise
            _sleep(random.uniform(*REPLACE_DELAY_RANGE_S))
    return 0  # pragma: no cover


def _place(src: Path, dst: Path) -> None:
    """Move `src` to `dst`, never replacing a file already at `dst` (`FileExistsError`).

    Windows: `os.rename` refuses an existing target. POSIX: a hard link refuses one, then the
    moved name is removed. A file system without hard links falls back to a check and an
    `os.replace`; in that window a successor's `put` can only have written the same bytes (the
    path is the content's hash), so replacing them changes no content."""
    if os.name == "nt":
        os.rename(src, dst)
        return
    try:
        os.link(src, dst)
    except FileExistsError:
        raise
    except OSError as exc:
        if exc.errno not in _NO_LINK:
            raise
        if dst.exists():
            raise FileExistsError(errno.EEXIST, "an object is already there") from exc
        os.replace(src, dst)
        return
    _unlink(src)


def _put_back(moved: Path, final: Path) -> Literal["restored", "dropped", "gone"]:
    """Return a moved object to its path with the file retry rule (STO-140, STO-143).

    `restored`: moved back. `dropped`: an object was already there, so the moved copy was
    deleted (the object at the path wins). `gone`: the moved file no longer exists (another
    holder's `recover_moved` handled it). Raises `OSError` when the retries run out."""
    for attempt in range(REPLACE_RETRIES + 1):
        try:
            private_dir(final.parent)  # a later purge may have removed the fan-out directory
            _place(moved, final)
            return "restored"
        except FileExistsError:
            _delete_with_retry(moved)
            return "dropped"
        except FileNotFoundError:
            if not moved.exists():
                return "gone"
            raise
        except PermissionError:
            if attempt == REPLACE_RETRIES:
                raise
            _sleep(random.uniform(*REPLACE_DELAY_RANGE_S))
    return "gone"  # pragma: no cover


def _storage_error(
    exc: RagError | sqlite3.Error, *, path: Path | None = None, corpus_id: str | None = None
) -> RagError:
    """`exc` as a storage error: a `RagError` as it is, a raw `sqlite3` error translated with
    the storage rules (busy included); one they do not name is raised as it is. `path` and
    `corpus_id` name the database file in `STO_DB_READONLY` (STO-288)."""
    if isinstance(exc, RagError):
        return exc
    err = translate(exc, path=path, corpus_id=corpus_id)
    if err is None:
        raise exc
    return err


@dataclass
class _Moved:
    """One object of a purge in flight: moved aside (`moved` set) or already gone (`None`)."""

    digest: str
    size: int
    moved: Path | None


class DirOriginalsStore:
    """`OriginalsStore` over a directory (spec 02 section 18)."""

    def __init__(self, store: SqliteCorpusStore, corpus_dir: Path) -> None:
        self._store = store
        self._dir = corpus_dir
        self._root = corpus_dir / "originals"

    # --- files -----------------------------------------------------------------------------

    def _ref(self, content_sha256: str) -> str:
        return f"originals/{content_sha256[:2]}/{content_sha256}"

    def _path(self, content_sha256: str) -> Path:
        _check_hash(content_sha256)
        return self._root / content_sha256[:2] / content_sha256

    def put(self, stream: BinaryIO) -> PutResult:
        """Store the bytes of `stream` (STO-140). Raises `STO_DISK_FULL` when the disk is full."""
        tmp_dir = private_dir(self._dir / "tmp")
        tmp = tmp_dir / f"{uuid7()}.tmp"
        try:
            try:
                digest, size = self._write_tmp(stream, tmp)
                final = self._path(digest)
                if final.exists():
                    _unlink(tmp)
                    return PutResult(digest, size, True, self._ref(digest))
                new_root = not self._root.is_dir()
                fan_out = private_dir(final.parent)
                replace_with_retry(tmp, final)
                fsync_dir(fan_out)
                if new_root:
                    fsync_dir(self._root)
                    fsync_dir(self._dir)
            except OSError as exc:
                err = translate(exc, busy=False)
                if err is not None:
                    raise err from exc
                raise
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return PutResult(digest, size, False, self._ref(digest))

    @staticmethod
    def _write_tmp(stream: BinaryIO, tmp: Path) -> tuple[str, int]:
        digest = hashlib.sha256()
        size = 0
        with tmp.open("xb") as handle:
            while chunk := stream.read(_CHUNK):
                digest.update(chunk)
                size += len(chunk)
                _write_chunk(handle, chunk)
            handle.flush()
            fsync_file(handle.fileno())
        return digest.hexdigest(), size

    def open(self, content_sha256: str) -> BinaryIO:
        """The object's bytes, open for reading. The caller closes it."""
        return self._path(content_sha256).open("rb")

    def exists(self, content_sha256: str) -> bool:
        return self._path(content_sha256).is_file()

    # --- rows ------------------------------------------------------------------------------

    def record(
        self, txn: WriteTxn, put: PutResult, *, source_version_id: str, has_secret: bool
    ) -> None:
        """Write the `originals` row and mark the version `stored`, after the file exists
        (STO-061). `originals.has_secret` is the OR over the versions using the object
        (STO-142)."""
        digest = _check_hash(put.content_sha256)
        if not self._path(digest).is_file():
            raise FileNotFoundError("the original's file does not exist")
        rows = txn.query(
            "SELECT content_sha256 FROM source_versions WHERE source_version_id = ?",
            (source_version_id,),
        )
        if not rows or rows[0][0] != digest:
            raise ValueError("no such source version holding these bytes")
        txn.execute(
            "INSERT INTO originals (content_sha256, size_bytes, stored_at, storage_ref, has_secret)"
            " VALUES (?, ?, ?, ?, 0) ON CONFLICT (content_sha256) DO NOTHING",
            (digest, put.size_bytes, utc_now(), put.storage_ref),
        )
        txn.execute(
            "UPDATE source_versions SET original_state = 'stored', original_has_secret = ?"
            " WHERE source_version_id = ?",
            (1 if has_secret else 0, source_version_id),
        )
        txn.execute(
            "UPDATE originals SET has_secret = EXISTS (SELECT 1 FROM source_versions"
            " WHERE content_sha256 = ? AND original_state = 'stored' AND original_has_secret = 1)"
            " WHERE content_sha256 = ?",
            (digest, digest),
        )

    def list(self, *, exclude_secret: bool) -> list[OriginalRecord]:
        """The stored objects, by hash; `exclude_secret` leaves flagged ones out (STO-142)."""
        sql = "SELECT content_sha256, size_bytes, has_secret, storage_ref FROM originals"
        if exclude_secret:
            sql += " WHERE has_secret = 0"
        with self._store.read() as txn:
            rows = txn.query(sql + " ORDER BY content_sha256")
        return [OriginalRecord(r[0], int(r[1]), bool(r[2]), r[3]) for r in rows]

    def usage(self) -> int:
        """Bytes stored, each object counted once."""
        with self._store.read() as txn:
            return int(txn.query("SELECT COALESCE(SUM(size_bytes), 0) FROM originals")[0][0])

    # --- purge and release (STO-143, choice 3) --------------------------------------------

    def _before_move(self) -> None:
        """Seam: after the fence read and `recover_moved`, before the first move (tests)."""

    def _after_move(self) -> None:
        """Seam: after the moves, before the row transaction (tests)."""

    def purge(
        self, content_hashes: Iterable[str], *, lease: LeaseToken | None = None
    ) -> PurgeReport:
        """Purge the objects and their rows (STO-143, steps 1 to 5). Needs the held worker
        lease, checked before any file is touched. Hashes with no `originals` row are ignored;
        with none to purge, nothing more is checked or written (no fence read, no
        `recover_moved`: the lease start and `collect_orphans` run it).
        Every version holding a purged object as `stored` becomes `purged`, with its own
        `original_purged` event."""
        wanted = list(dict.fromkeys(_check_hash(h) for h in content_hashes))
        SqliteCorpusStore._verify_lease(lease)  # same package: refuse before reading
        assert lease is not None
        with _purge_mutex(self._store.record.corpus_uid):
            with self._store.read() as txn:
                known = [
                    digest
                    for digest in wanted
                    if txn.query("SELECT 1 FROM originals WHERE content_sha256 = ?", (digest,))
                ]
            if not known:
                return PurgeReport((), (), 0)
            self._store.fence_check(lease)  # step 1: STO-197, STO-198
            self._recover(lease)
            return self._purge_steps(lease, known, versions=None)

    def release(self, source_version_ids: Iterable[str], *, lease: LeaseToken) -> PurgeReport:
        """`release_originals` (STO-143, SR-7): the per-version form of the purge. Each named
        version holding its original as `stored` becomes `purged` with its own event; an object
        is moved and deleted (with its `originals` row) only when no version outside the named
        ones holds it as `stored`, and otherwise keeps its file and row while the named
        versions' events carry `bytes_freed` 0. Versions not `stored` are ignored."""
        named = list(dict.fromkeys(str(v) for v in source_version_ids))
        SqliteCorpusStore._verify_lease(lease)
        with _purge_mutex(self._store.record.corpus_uid):
            with self._store.read() as txn:
                stored = self._stored_of(txn, named)
                if not stored:
                    return PurgeReport((), (), 0)
                freeable = [
                    digest
                    for digest in dict.fromkeys(stored.values())
                    if not self._held_elsewhere(txn, digest, named)
                ]
            self._store.fence_check(lease)  # step 1
            self._recover(lease)
            return self._purge_steps(lease, freeable, versions=named)

    def collect_unreferenced(
        self, content_hashes: Iterable[str], *, lease: LeaseToken
    ) -> tuple[dict[str, int], list[str]]:
        """Delete objects that have no `originals` row (`collect_orphans`, STO-282), with the
        purge's steps so that no file work runs inside a write transaction (STO-051, review
        R10-N4). Under the purge mutex: (1) the fence is read (`LeaseLost` before any file is
        touched); (2) each object is moved aside to `tmp/purge-<sha256>-<uuid7>.tmp` with the
        file retry rule, outside any transaction; (3) one short fenced write transaction, with
        no file work in it, re-reads which of the moved objects have a row now; (4) after the
        commit, those are put back and the others' moved files deleted with the file retry
        rule. If step 3 fails (`LeaseLost` among them), every moved file goes back first and
        the error is raised.

        Crash safety is the purge's (STO-143, STO-061): a crash between the move and the end
        of step 4 leaves a `tmp/purge-*` file, which `recover_moved` puts back when a version
        holds its content as `stored` and deletes otherwise; a successor's `put` that finds an
        object moved writes it again; and no row can point at a deleted file, because a file is
        deleted only after a committed transaction under the current fence found no row for
        it while the object was already off its path.

        Returns the bytes freed by hash, and the files kept, relative to the corpus directory:
        an object that could not be moved (still at its path) or a moved file that could not be
        deleted (left for `recover_moved`). Each kept file is logged once at warning."""
        wanted = list(dict.fromkeys(_check_hash(h) for h in content_hashes))
        freed: dict[str, int] = {}
        kept: list[str] = []
        if not wanted:
            return freed, kept
        with _purge_mutex(self._store.record.corpus_uid):
            self._store.fence_check(lease)  # (1)
            moved: dict[str, _Moved] = {}
            try:
                for digest in wanted:  # (2)
                    try:
                        item = self._try_move(digest)
                    except OSError as exc:
                        log.warning(
                            "an unreferenced original could not be deleted; it is kept: %s"
                            " errno=%s",
                            digest,
                            exc.errno,
                        )
                        kept.append(self._ref(digest))
                        continue
                    if item is not None:
                        moved[digest] = item
                self._after_move()
                if not moved:
                    return freed, kept
                with self._store.write(name="orphans.originals", lease=lease) as txn:  # (3)
                    held = {
                        digest
                        for digest in moved
                        if txn.query("SELECT 1 FROM originals WHERE content_sha256 = ?", (digest,))
                    }
            except BaseException:
                self._move_back(moved.values())
                raise
            self._move_back(m for d, m in moved.items() if d in held)  # (4)
            for digest, item in moved.items():
                if digest in held or item.moved is None:
                    continue
                try:
                    _delete_with_retry(item.moved)
                except OSError as exc:
                    log.warning(
                        "an unreferenced original could not be deleted; recover_moved will: %s"
                        " errno=%s",
                        digest,
                        exc.errno,
                    )
                    kept.append(f"tmp/{item.moved.name}")
                    continue
                freed[digest] = item.size
        return freed, kept

    def _purge_steps(
        self, lease: LeaseToken, digests: list[str], *, versions: list[str] | None
    ) -> PurgeReport:
        """Steps 2 to 5 for `digests` (to move) and, for a release, the named `versions`."""
        self._before_move()
        moved: dict[str, _Moved] = {}
        failed: list[str] = []
        try:
            for digest in digests:
                try:
                    moved[digest] = self._move_aside(digest, lease)
                except OSError:
                    failed.append(digest)
                    log.warning("an original could not be moved aside; it and its row are kept")
            self._after_move()
            if versions is None and not moved:
                deleted: set[str] = set()
            else:
                with self._store.write(name="originals_purge", lease=lease, content=True) as txn:
                    if versions is None:
                        deleted = self._purge_rows(txn, moved)
                    else:
                        deleted = self._release_rows(txn, versions, moved, set(failed))
        except BaseException:
            self._move_back(moved.values())  # step 5, then the error
            raise
        # Step 4. An object whose row stayed (another version took it as `stored` meanwhile)
        # goes back to its path.
        self._move_back(m for d, m in moved.items() if d not in deleted)
        freed = 0
        for digest in deleted:
            item = moved[digest]
            if item.moved is None:
                continue  # already gone before the move: nothing to free
            try:
                _delete_with_retry(item.moved)
            except OSError:
                log.warning("a moved original could not be deleted; recover_moved will")
                continue
            freed += item.size
        self._remove_empty_fan_out(deleted)
        purged = tuple(d for d in moved if d in deleted)
        log.info(
            "originals purged: %d objects, %d failed, %d bytes", len(purged), len(failed), freed
        )
        return PurgeReport(purged, tuple(failed), freed)

    def _move_aside(self, digest: str, lease: LeaseToken) -> _Moved:
        """Step 2: move the object to `tmp/purge-<sha256>-<uuid7>.tmp` with the file retry
        rule and set its modification time to now. An object already gone is `moved=None`.

        An object missing at its path may sit in another holder's moved file: a superseded
        holder that moved it after this purge's `recover_moved` would put it back after this
        purge's commit, with no row (R11-F3). So the moved files of this hash are recovered
        (put back under the fence, `_restore`) and the move is tried once more."""
        moved = self._try_move(digest)
        if moved is None:
            self._recover(lease, only=digest)
            moved = self._try_move(digest)
        return moved if moved is not None else _Moved(digest, 0, None)

    def _try_move(self, digest: str) -> _Moved | None:
        """One move of step 2; None when no object is at the path."""
        final = self._path(digest)
        try:
            size = final.stat().st_size
        except FileNotFoundError:
            return None
        target = private_dir(self._dir / "tmp") / f"{PURGE_PREFIX}{digest}-{uuid7()}.tmp"
        try:
            replace_with_retry(final, target)
        except FileNotFoundError:
            return None
        try:
            os.utime(target)  # the age `moved_pending()` reports starts at the move (RR-15)
        except OSError:
            log.warning("the time of a moved original could not be set")
        return _Moved(digest, size, target)

    def _move_back(self, items: Iterable[_Moved]) -> None:
        """Step 5 (and step 4 for an object still held): each moved file to its path, or
        dropped when an object is there. A file already gone counts as done; one that still
        fails is left for `recover_moved`."""
        for item in items:
            if item.moved is None:
                continue
            try:
                _put_back(item.moved, self._path(item.digest))
            except OSError:
                log.warning(
                    "a moved original could not be put back; recover_moved will: %s",
                    item.digest,
                )

    @staticmethod
    def _stored_of(txn: ReadTxn, versions: list[str]) -> dict[str, str]:
        """The named versions holding their original as `stored`: version id to hash."""
        out: dict[str, str] = {}
        for version in versions:
            rows = txn.query(
                "SELECT content_sha256 FROM source_versions"
                " WHERE source_version_id = ? AND original_state = 'stored'",
                (version,),
            )
            if rows:
                out[version] = rows[0][0]
        return out

    @staticmethod
    def _held_elsewhere(txn: ReadTxn, digest: str, named: list[str]) -> bool:
        """Does a version outside `named` hold `digest` as `stored` (STO-072)?"""
        marks = ",".join("?" * len(named))
        rows = txn.query(
            "SELECT 1 FROM source_versions WHERE content_sha256 = ? AND original_state ="
            f" 'stored' AND source_version_id NOT IN ({marks}) LIMIT 1",
            (digest, *named),
        )
        return bool(rows)

    def _event(self, txn: WriteTxn, source: str, version: str, digest: str, size: int) -> None:
        txn.execute(
            "UPDATE source_versions SET original_state = 'purged' WHERE source_version_id = ?",
            (version,),
        )
        txn.execute(
            "INSERT INTO ledger_events (event_id, at, source_id, source_version_id, kind,"
            " detail_json) VALUES (?, ?, ?, ?, 'original_purged', ?)",
            (
                str(uuid7()),
                utc_now(),
                source,
                version,
                json.dumps({"content_sha256": digest, "bytes_freed": size}),
            ),
        )

    def _purge_rows(self, txn: WriteTxn, moved: dict[str, _Moved]) -> set[str]:
        """Step 3 of `purge`: every `stored` version of each moved object becomes `purged`."""
        changed = False
        for digest, item in moved.items():
            versions = txn.query(
                "SELECT source_version_id, source_id FROM source_versions"
                " WHERE content_sha256 = ? AND original_state = 'stored'"
                " ORDER BY source_version_id",
                (digest,),
            )
            for version_id, source in versions:
                self._event(txn, source, version_id, digest, item.size)
                changed = True
            txn.execute("DELETE FROM originals WHERE content_sha256 = ?", (digest,))
        if changed:
            self._store.bump_epoch(txn, _PURGE_EPOCH_REASON)
        return set(moved)

    def _release_rows(
        self, txn: WriteTxn, versions: list[str], moved: dict[str, _Moved], failed: set[str]
    ) -> set[str]:
        """Step 3 of `release`, re-read inside the fenced transaction. A named version whose
        object could not be moved stays `stored`. Returns the hashes whose rows it deleted."""
        changed = False
        touched: set[str] = set()
        for version in versions:
            rows = txn.query(
                "SELECT source_id, content_sha256 FROM source_versions"
                " WHERE source_version_id = ? AND original_state = 'stored'",
                (version,),
            )
            if not rows or rows[0][1] in failed:
                continue
            source, digest = rows[0]
            free = digest in moved and not self._held_elsewhere(txn, digest, versions)
            self._event(txn, source, version, digest, moved[digest].size if free else 0)
            touched.add(digest)
            changed = True
        deleted: set[str] = set()
        for digest in touched:
            if self._held_elsewhere(txn, digest, versions):
                # STO-142: the flag is the OR over the versions still holding the object.
                txn.execute(
                    "UPDATE originals SET has_secret = EXISTS (SELECT 1 FROM source_versions"
                    " WHERE content_sha256 = ? AND original_state = 'stored'"
                    " AND original_has_secret = 1) WHERE content_sha256 = ?",
                    (digest, digest),
                )
                continue
            if digest in moved:
                txn.execute("DELETE FROM originals WHERE content_sha256 = ?", (digest,))
                deleted.add(digest)
        if changed:
            self._store.bump_epoch(txn, _PURGE_EPOCH_REASON)
        return deleted

    def _remove_empty_fan_out(self, hashes: Iterable[str]) -> None:
        for prefix in {h[:2] for h in hashes}:
            try:
                (self._root / prefix).rmdir()
            except OSError:
                pass  # not empty, or already gone

    # --- moved objects (STO-143) -----------------------------------------------------------

    def _moved_files(self) -> list[tuple[Path, str]]:
        """Every `tmp/purge-<sha256>-*.tmp` file with its hash, by name."""
        try:
            entries = list(os.scandir(self._dir / "tmp"))
        except FileNotFoundError:
            return []
        found = []
        for entry in entries:
            match = _MOVED_NAME.fullmatch(entry.name)
            if match is not None:
                found.append((Path(entry.path), match.group(1)))
        return sorted(found)

    def recover_moved(self, lease: LeaseToken) -> int:
        """Put back each moved object whose content still has a `stored` version and delete
        the others (STO-143). Reads the fence and applies the heartbeat rule first, under the
        purge mutex (SR-17); runs at each lease start before `collect_tmp` and inside
        `collect_orphans` (Task 21). Returns the number of files moved back."""
        with _purge_mutex(self._store.record.corpus_uid):
            try:
                self._store.fence_check(lease)
            except (RagError, sqlite3.Error) as exc:
                err = _storage_error(  # a raw busy error of the read is not translated
                    exc,
                    path=self._store.record.path / "corpus.db",
                    corpus_id=self._store.record.corpus_id,
                )
                if err.code == "STO_DB_CORRUPT":
                    if err is exc:
                        raise
                    raise err from exc
                log.warning("recover_moved skipped: the fence could not be read: %s", err.code)
                return 0
            return self._recover(lease)

    def _recover(self, lease: LeaseToken, only: str | None = None) -> int:
        """The body of `recover_moved`, after its fence read, under the purge mutex; `only`
        limits it to the moved files of one hash. Each file is decided in its own fenced write
        transaction (`_restore`)."""
        pending = [(p, d) for p, d in self._moved_files() if only is None or d == only]
        restored = 0
        for path, digest in pending:
            try:
                if self._restore(path, digest, lease) == "restored":
                    restored += 1
            except OSError:
                log.warning("a moved original could not be recovered; it is kept: %s", digest)
            except RagError as err:
                if err.code == "STO_DB_CORRUPT":
                    raise
                log.warning("recover_moved stopped: the database could not be used: %s", err.code)
                break
        if pending:
            log.info("moved originals recovered: %d put back of %d", restored, len(pending))
        return restored

    def _restore(
        self, path: Path, digest: str, lease: LeaseToken
    ) -> Literal["restored", "dropped", "gone", "deleted"]:
        """Put one moved file back, or delete it, deciding inside a fenced write transaction
        (R11-F3). The transaction holds the database write lock while it re-reads whether a
        version holds the content as `stored` and moves the file. A successor raises the fence
        before it moves anything aside, so a superseded holder gets `LeaseLost` here and
        touches nothing; a purge's row transaction cannot commit between this read and the
        move, so a file put back here always has a `stored` version at that moment, and a
        file whose rows a commit removed is deleted instead."""
        with self._store.write(name="originals_recover", lease=lease) as txn:
            held = txn.query(
                "SELECT 1 FROM source_versions WHERE content_sha256 = ?"
                " AND original_state = 'stored' LIMIT 1",
                (digest,),
            )
            if held:
                return _put_back(path, self._path(digest))
            _delete_with_retry(path)
            return "deleted"

    def moved_pending(self) -> list[MovedObject]:
        """Each `tmp/purge-*` file with its hash, size and age (now minus its modification
        time, set at the move). Reads the directory only: no lease, mutex or lock, and changes
        nothing, so any process may call it (STO-143, RR-9)."""
        from retrellysrag.storage.protocols import MovedObject  # protocols imports this module

        now = time.time()
        out: list[MovedObject] = []
        for path, digest in self._moved_files():
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            out.append(MovedObject(digest, info.st_size, max(0.0, now - info.st_mtime)))
        return out
