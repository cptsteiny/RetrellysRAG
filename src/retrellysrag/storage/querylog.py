"""The query-log database: buffered writes and purge (spec 02 section 15).

`logs/queries.db` is one WAL file for all corpora, outside every corpus directory, with no
foreign key to another database (STO-270). Spec 14 owns its tables; M0 creates only the meta
and migration tables, so these two helpers take the statement from the caller.

* `QueryLogWriter.write_batch` writes the entries of one query in one transaction with the
  short busy timeout `data.querylog.busy_timeout_ms`, retries once, and then drops the batch
  and counts the drop. It never raises and never logs a statement or a parameter (STO-271,
  STO-289).
* `purge_and_truncate` runs a retention, purge or redaction statement, returns the freed
  pages to the disk and truncates the WAL, so no deleted query text stays in the database file
  or in the WAL (STO-272).
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import _check_schema, _is_busy, _rollback, write_txn

log = logging.getLogger("retrellysrag.storage.querylog")

__all__ = ["PurgeResult", "QueryLogWriter", "purge_and_truncate"]


def _expected_version() -> int:
    known = Migrator("querylog").known()
    return known[-1].version if known else 0


class QueryLogWriter:
    """Buffered, best-effort writer of query-log rows. A log failure never fails a query."""

    def __init__(self, path: Path, cfg: ConfigSnapshot) -> None:
        self._path = Path(path)
        self._cfg = cfg
        self._expected = _expected_version()
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._mutex = threading.Lock()
        self.dropped = 0
        # Open now so the file exists; a failure here is the same as one at the first write.
        self._connection()

    def _connection(self) -> sqlite3.Connection | None:
        """This thread's write connection, opened (and migrated) on first use."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            backups = self._path.parent.parent / "backups"
            conn = Migrator("querylog").open_for_write(self._path, self._cfg, backup_dir=backups)
        except Exception as exc:  # noqa: BLE001 - a log failure never reaches the caller
            log.warning("the query log could not be opened (%s)", type(exc).__name__)
            return None
        self._local.conn = conn
        with self._mutex:
            self._connections.append(conn)
        return conn

    def _drop(self, why: str) -> bool:
        with self._mutex:
            self.dropped += 1
            total = self.dropped
        log.warning("a query-log batch was dropped (%s); %d dropped so far", why, total)
        return False

    def write_batch(self, sql: str, rows: Sequence[Sequence[object]]) -> bool:
        """Write `rows` with `sql` in one transaction. False when the batch was dropped."""
        conn = self._connection()
        if conn is None:
            return self._drop("not open")
        for attempt in (0, 1):
            try:
                conn.execute("BEGIN IMMEDIATE")
            except sqlite3.Error as exc:
                if _is_busy(exc) and attempt == 0:
                    continue  # one retry, after the busy timeout has run out once
                return self._drop("busy" if _is_busy(exc) else type(exc).__name__)
            try:
                _check_schema(conn, self._expected)
                conn.executemany(sql, rows)
                conn.execute("COMMIT")
                return True
            except Exception as exc:  # noqa: BLE001
                _rollback(conn)
                return self._drop(type(exc).__name__)
        return self._drop("busy")  # not reached; keeps the function total

    def close(self) -> None:
        """Close every connection this writer opened (needed before the file is deleted)."""
        with self._mutex:
            connections, self._connections = self._connections, []
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._local = threading.local()


@dataclass(frozen=True)
class PurgeResult:
    """What a purge did. `wal_pending` is true while the WAL could not be truncated."""

    rows: int
    wal_pending: bool


def purge_and_truncate(
    conn: sqlite3.Connection, delete_sql: str, params: Sequence[object] = ()
) -> PurgeResult:
    """Run `delete_sql` (a `DELETE`, or the `UPDATE` of a redaction), then
    `incremental_vacuum` and `wal_checkpoint(TRUNCATE)` (STO-272).

    The database must have been created with `auto_vacuum = INCREMENTAL` and be opened with
    `secure_delete = ON` (spec 02 section 4). A checkpoint blocked by a reader is not an error:
    the result says `wal_pending` and the caller retries at its next tick.
    """
    with write_txn(
        conn, name="querylog_purge", bound_s=3600.0, expected_version=_expected_version()
    ):
        rows = max(conn.execute(delete_sql, tuple(params)).rowcount, 0)
    conn.execute("PRAGMA incremental_vacuum").fetchall()
    try:
        busy = int(conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0])
    except sqlite3.OperationalError as exc:
        if not _is_busy(exc):
            raise
        busy = 1
    return PurgeResult(rows=rows, wal_pending=busy != 0)
