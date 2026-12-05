"""A consistent point-in-time copy of one corpus database (STO-300).

`copy_consistent` writes `VACUUM INTO` a new file while other processes keep writing. The copy
holds the database only: vector files are rebuilt (STO-284) and the caller copies originals and
crops. `result_cache` and `llm_cache` are left empty, because a cached entry may hold text
drawn from another corpus (QRY-184). The copy is changed after it is written, never the source.
A copy that fails is removed.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from retrellysrag.security.files import private_dir
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.oslock import long_path
from retrellysrag.storage.sqlite import storage_error, translate

log = logging.getLogger("retrellysrag.storage.copy")

__all__ = ["CopyOptions", "CopyResult", "copy_consistent"]

ALWAYS_EMPTY = ("result_cache", "llm_cache")  # STO-300, QRY-184
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class CopyOptions:
    """`empty_tables`: tables to empty in the copy. `reset_runtime_state`: `running` jobs
    become `queued` without a lease, and `job_checkpoints` is emptied."""

    empty_tables: tuple[str, ...] = ()
    reset_runtime_state: bool = False


@dataclass(frozen=True)
class CopyResult:
    """The copy's `index_epoch` (read from the copy), its size in bytes and the time taken."""

    index_epoch: int
    size_bytes: int
    seconds: float


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {
        str(r[0])
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }


def copy_consistent(store: SqliteCorpusStore, dest: Path, options: CopyOptions) -> CopyResult:
    """Copy the corpus database of `store` to the new file `dest`.

    Raises `FileExistsError` when `dest` exists and `ValueError` for an `empty_tables` name that
    is not a table of the database (nothing is written then).
    """
    started = time.perf_counter()
    dest = Path(dest)
    if dest.exists():
        raise FileExistsError("the destination of a copy must not exist")
    source = store._connection()  # noqa: SLF001 - same package
    wanted = tuple(dict.fromkeys(options.empty_tables))
    present = _tables(source)
    for name in wanted:
        if not _NAME.fullmatch(name) or name not in present:
            raise ValueError("empty_tables names a table that does not exist")
    private_dir(dest.parent)
    try:
        try:
            # Its own read snapshot: SQLite takes it for the statement, so a writer is not
            # stopped and the copy shows one commit point.
            source.execute("VACUUM INTO ?", (long_path(dest),))
        except sqlite3.Error as exc:
            err = translate(exc, busy=False, path=dest)  # the file written
            if err is not None:
                raise err from exc
            raise
        epoch = _finish(dest, wanted, options.reset_runtime_state)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    result = CopyResult(epoch, dest.stat().st_size, time.perf_counter() - started)
    log.info(
        "corpus copied: corpus_uid=%s epoch=%d bytes=%d", store.record.corpus_uid, epoch,
        result.size_bytes,
    )  # fmt: skip
    return result


def _finish(dest: Path, empty: tuple[str, ...], reset: bool) -> int:
    """Empty the tables the copy must not carry; return the copy's epoch."""
    conn = sqlite3.connect(long_path(dest), isolation_level=None)
    try:
        present = _tables(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for name in (*ALWAYS_EMPTY, *empty):
                if name in present:
                    conn.execute(f'DELETE FROM "{name}"')  # noqa: S608 - a checked identifier
            if reset:
                conn.execute(
                    "UPDATE jobs SET state = 'queued', lease_holder = NULL,"
                    " lease_generation = NULL, control = 'none' WHERE state = 'running'"
                )
                conn.execute("DELETE FROM job_checkpoints")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        row = conn.execute("SELECT epoch FROM index_epoch WHERE id = 1").fetchone()
        if row is None:
            raise storage_error("STO_DB_CORRUPT", logger=log)
        return int(row[0])
    finally:
        conn.close()
