"""The originals store: content-addressed files under `originals/` (spec 02 section 10).

* An object is the raw bytes at `originals/<first two hex>/<sha256>` (STO-003, STO-140). `put`
  writes to `tmp/` while hashing, flushes and syncs the file, replaces it into place with the
  file retry rule and syncs the fan-out directory, so a crash leaves no half-written object
  under its final name. An existing object is kept (DAT-051).
* The `originals` row and `original_state = 'stored'` are written by `record`, in the
  caller's document transaction, after the file exists (STO-061).
* `purge` is a content write of the lease holder (STO-143). It checks the lease, the heartbeat
  rule (STO-198) and the corpus fence (STO-197) outside any write transaction, deletes the
  files, then in one fenced transaction deletes the rows, sets the state and writes the
  `original_purged` events with the epoch raise; after the commit it removes empty fan-out
  directories. A file that fails to delete keeps its row. A crash or a lost lease between the
  deletes and the transaction leaves rows whose files are gone; running the purge again
  finishes them (STO-061). The pre-delete check narrows, but does not close, the window in
  which a holder that has just lost the lease deletes files (spec 02 open point 14).

`record` runs inside the caller's transaction and the caller holds the lease for it. Because
`record` changes `source_versions`, a query-visible table, the caller's transaction must raise
the epoch (MST-123).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from retrellysrag.model.ids import uuid7
from retrellysrag.model.timefmt import utc_now
from retrellysrag.security.files import private_dir
from retrellysrag.storage.corpus import LeaseToken, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.durable import (
    REPLACE_DELAY_RANGE_S,
    REPLACE_RETRIES,
    fsync_dir,
    fsync_file,
    replace_with_retry,
)
from retrellysrag.storage.sqlite import translate

log = logging.getLogger("retrellysrag.storage.originals")

__all__ = ["DirOriginalsStore", "OriginalRecord", "PurgeReport", "PutResult"]

_CHUNK = 1 << 20
_HASH = re.compile(r"[0-9a-f]{64}")
_PURGE_EPOCH_REASON = "originals"  # STO-151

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
    purged: tuple[str, ...]
    failed: tuple[str, ...]
    bytes_freed: int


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

    # --- purge -----------------------------------------------------------------------------

    def purge(
        self, content_hashes: Iterable[str], *, lease: LeaseToken | None = None
    ) -> PurgeReport:
        """Delete the objects, then their rows (STO-143). Needs the held worker lease, which
        is checked before any file is touched. Hashes with no `originals` row are ignored; with
        none to delete, nothing more is checked or written."""
        wanted = list(dict.fromkeys(_check_hash(h) for h in content_hashes))
        SqliteCorpusStore._verify_lease(lease)  # same package: refuse before reading
        assert lease is not None
        with self._store.read() as txn:
            known = {
                digest
                for digest in wanted
                if txn.query("SELECT 1 FROM originals WHERE content_sha256 = ?", (digest,))
            }
        if known:
            self._store.fence_check(lease)  # STO-197, STO-198: before any file is deleted
        freed: dict[str, int] = {}
        failed: list[str] = []
        for digest in wanted:
            if digest not in known:
                continue
            try:
                freed[digest] = _delete_with_retry(self._path(digest))
            except OSError:
                failed.append(digest)
                log.warning("an original could not be deleted; its row is kept")
        if freed:
            with self._store.write(name="originals_purge", lease=lease, content=True) as txn:
                self._purge_rows(txn, freed)
            self._remove_empty_fan_out(freed)
        total = sum(freed.values())
        log.info(
            "originals purged: %d objects, %d failed, %d bytes", len(freed), len(failed), total
        )
        return PurgeReport(tuple(freed), tuple(failed), total)

    def _purge_rows(self, txn: WriteTxn, freed: dict[str, int]) -> None:
        changed = False
        for digest, size in freed.items():
            versions = txn.query(
                "SELECT source_version_id, source_id FROM source_versions"
                " WHERE content_sha256 = ? AND original_state = 'stored'"
                " ORDER BY source_version_id",
                (digest,),
            )
            for version_id, source in versions:
                txn.execute(
                    "UPDATE source_versions SET original_state = 'purged'"
                    " WHERE source_version_id = ?",
                    (version_id,),
                )
                txn.execute(
                    "INSERT INTO ledger_events (event_id, at, source_id, source_version_id, kind,"
                    " detail_json) VALUES (?, ?, ?, ?, 'original_purged', ?)",
                    (
                        str(uuid7()),
                        utc_now(),
                        source,
                        version_id,
                        json.dumps({"content_sha256": digest, "bytes_freed": size}),
                    ),
                )
                changed = True
            txn.execute("DELETE FROM originals WHERE content_sha256 = ?", (digest,))
        if changed:
            self._store.bump_epoch(txn, _PURGE_EPOCH_REASON)

    def _remove_empty_fan_out(self, hashes: Iterable[str]) -> None:
        for prefix in {h[:2] for h in hashes}:
            try:
                (self._root / prefix).rmdir()
            except OSError:
                pass  # not empty, or already gone
