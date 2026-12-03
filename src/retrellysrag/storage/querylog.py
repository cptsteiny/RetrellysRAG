"""The query-log database: buffered writes and purge (spec 02 section 15).

`logs/queries.db` is one WAL file for all corpora, outside every corpus directory, with no
foreign key to another database (STO-270). Spec 14 owns its tables; M0 creates only the meta
and migration tables, so these two helpers take the statement from the caller.

* `QueryLogWriter.write_batch` writes the entries of one query in one transaction with the
  short busy timeout `data.querylog.busy_timeout_ms`, retries once, and then drops the batch
  and counts the drop. It never raises and never logs a statement or a parameter (STO-271,
  STO-289).
* The writer's open never waits (STO-346): the mutex and `logs/migrate.lock` are tried once,
  with no retry time for a failing open (review R2-F2); a log that is held, pending a migration
  or unopenable drops the batch and raises the notice `EVL_LOG_WRITE_FAILED` (`take_notices`).
  A missing log is created at the code's version; an older one is migrated by
  `migrate_query_log_at_start`, which the engine and the server call at process start.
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
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.storage.migrate import MigrationLockHeld, MigrationPending, Migrator
from retrellysrag.storage.sqlite import _check_schema, _is_busy, _rollback, write_txn

log = logging.getLogger("retrellysrag.storage.querylog")

__all__ = ["PurgeResult", "QueryLogWriter", "migrate_query_log_at_start", "purge_and_truncate"]


def _expected_version() -> int:
    known = Migrator("querylog").known()
    return known[-1].version if known else 0


def _backup_dir(path: Path) -> Path:
    return path.parent.parent / "backups"


def migrate_query_log_at_start(
    path: Path, cfg: ConfigSnapshot, *, migrator: Migrator | None = None
) -> None:
    """Create or migrate the query log at process start (STO-346) and close the connection.

    The waiting open: up to 60 s for `migrate.lock` (STO-253), then the retry budget of
    STO-341. Its errors (`STO_DB_BUSY` after the wait, `STO_MIGRATION_*`) are raised to the
    caller, which logs them and starts without a query log; the writer then drops batches
    until a later open succeeds.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    (migrator or Migrator("querylog")).open_for_write(
        path, cfg, backup_dir=_backup_dir(path)
    ).close()


class QueryLogWriter:
    """Buffered, best-effort writer of query-log rows. A log failure never fails a query.

    Every connection (the constructor's and each thread's first) is opened on the query path:
    no wait for `migrate.lock`, no migration of a log that holds a schema, no retry time
    (STO-346, review R2-F2). Boundary classes: `MigrationLockHeld` and `MigrationPending`
    drop the batch (counted, notice, one warning line); any other open error drops it too
    and leaves the thread without a connection; the next batch opens again. Nothing is raised.
    """

    def __init__(
        self, path: Path, cfg: ConfigSnapshot, *, migrator: Migrator | None = None
    ) -> None:
        self._path = Path(path)
        self._cfg = cfg
        self._migrator = migrator or Migrator("querylog")
        known = self._migrator.known()
        self._expected = known[-1].version if known else 0
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._mutex = threading.Lock()
        self.dropped = 0
        self._unreported = False
        # Open now so the file exists; a failure here is the same as one at the first write
        # and loses no record, so it is neither counted nor noticed.
        try:
            self._connection()
        except Exception as exc:  # noqa: BLE001 - a log failure never reaches the caller
            log.warning("the query log is not open yet (%s)", self._why(exc))

    @staticmethod
    def _why(exc: Exception) -> str:
        if isinstance(exc, MigrationLockHeld):
            return "migration in progress"
        if isinstance(exc, MigrationPending):
            return "migration pending"
        return f"not open: {type(exc).__name__}"  # the class only, never the message (STO-289)

    def _connection(self) -> sqlite3.Connection:
        """This thread's write connection, opened on first use without waiting or migrating."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._migrator.open_for_write(
            self._path,
            self._cfg,
            backup_dir=_backup_dir(self._path),
            wait=False,
            migrate=False,
            budget_s=0,
        )
        self._local.conn = conn
        with self._mutex:
            self._connections.append(conn)
        return conn

    def _drop(self, why: str) -> bool:
        with self._mutex:
            self.dropped += 1
            self._unreported = True
            total = self.dropped
        log.warning("query-log batch dropped (%s); %d dropped so far", why, total)
        return False

    def take_notices(self) -> tuple[Notice, ...]:
        """`EVL_LOG_WRITE_FAILED` once after any drop since the last call, else nothing.
        The session's `NoticeLog` admits it once (EVL-003)."""
        with self._mutex:
            pending, self._unreported = self._unreported, False
        return (make_notice("EVL_LOG_WRITE_FAILED"),) if pending else ()

    def write_batch(self, sql: str, rows: Sequence[Sequence[object]]) -> bool:
        """Write `rows` with `sql` in one transaction. False when the batch was dropped."""
        try:
            conn = self._connection()
        except Exception as exc:  # noqa: BLE001 - a log failure never reaches the caller
            return self._drop(self._why(exc))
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
