"""SQLite connections, transactions and the file checks that come before them (spec 02).

The stdlib `sqlite3` module is imported only under `retrellysrag/storage/` (STO-004).

* `check_sqlite` requires SQLite 3.43 with FTS5 and `RETURNING` (STO-002).
* `connect` applies the settings table of spec 02 section 4 in one place (STO-050).
* `write_txn`, `read_txn` and `nowait_write` follow STO-051, STO-052, STO-055 and STO-056.
* Disk-full and corruption errors map to `STO_DISK_FULL` and `STO_DB_CORRUPT` (STO-288).

Logging follows STO-289: warnings and errors carry a code and a transaction or query name, never
a statement, its parameters or a path.
"""

from __future__ import annotations

import errno
import logging
import random
import sqlite3
import sys
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.security.files import private_file
from retrellysrag.storage.oslock import long_path

log = logging.getLogger("retrellysrag.storage.sqlite")

DbKind = Literal["corpus", "registry", "querylog"]

APPLICATION_ID: Mapping[DbKind, int] = {
    "corpus": 0x52545243,
    "registry": 0x52545247,
    "querylog": 0x5254524C,
}

MIN_SQLITE = (3, 43, 0)  # STO-002

# Fixed settings of spec 02 section 4 [CAL].
WAL_AUTOCHECKPOINT = 1000
JOURNAL_SIZE_LIMIT = 64 * 1024 * 1024
CACHE_SIZE_KIB = -65536  # a negative value is a size in KiB: 64 MiB

# STO-055 [CAL]: three retries after the timeout, each after a random delay.
BUSY_RETRIES = 3
BUSY_DELAY_RANGE_S = (0.05, 0.25)

_sleep = time.sleep

_SQLITE_BUSY = 5
_SQLITE_LOCKED = 6
_SQLITE_CORRUPT = 11
_SQLITE_FULL = 13
_SQLITE_NOTADB = 26

_SYNCHRONOUS = {"NORMAL": "NORMAL", "FULL": "FULL"}


# --- version and feature check (STO-002) ---------------------------------------------------


@cache
def _features_present() -> bool:
    """FTS5 and `RETURNING` work in this SQLite library (probed once on an in-memory database)."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE probe_fts USING fts5(body)")
        conn.execute("CREATE TABLE probe_t(a INTEGER)")
        conn.execute("INSERT INTO probe_t(a) VALUES (1) RETURNING a").fetchall()
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return True


def check_sqlite() -> None:
    """Raise `STO_SQLITE_UNSUITABLE` below SQLite 3.43 or without FTS5 or `RETURNING`."""
    info = tuple(sqlite3.sqlite_version_info)
    found = ".".join(str(part) for part in info)
    if info < MIN_SQLITE or not _features_present():
        raise make_error("STO_SQLITE_UNSUITABLE", found=found)


# --- error mapping (STO-288, STO-289) -------------------------------------------------------


def _base_code(exc: BaseException) -> int | None:
    code = getattr(exc, "sqlite_errorcode", None)
    return None if code is None else int(code) & 0xFF


def _is_busy(exc: BaseException) -> bool:
    if isinstance(exc, sqlite3.Error):
        if _base_code(exc) in (_SQLITE_BUSY, _SQLITE_LOCKED):
            return True
        text = str(exc).lower()
        return "database is locked" in text or "database table is locked" in text
    return False


def _is_full(exc: BaseException) -> bool:
    if isinstance(exc, OSError) and not isinstance(exc, sqlite3.Error):
        return exc.errno == errno.ENOSPC
    if isinstance(exc, sqlite3.Error):
        return _base_code(exc) == _SQLITE_FULL or "database or disk is full" in str(exc).lower()
    return False


def _is_corrupt(exc: BaseException) -> bool:
    if isinstance(exc, sqlite3.Error):
        if _base_code(exc) in (_SQLITE_CORRUPT, _SQLITE_NOTADB):
            return True
        text = str(exc).lower()
        return "file is not a database" in text or "database disk image is malformed" in text
    return False


def is_disk_full(exc: BaseException) -> bool:
    """True for `SQLITE_FULL` or an operating-system out-of-space error (STO-288)."""
    return _is_full(exc)


def quick_check_ok(path: Path) -> bool:
    """`PRAGMA quick_check` of `path` reads `ok` (STO-253 step 3). Nothing is written.

    Only a file SQLite reports as damaged or not a database fails the check. Any other error
    (busy, locked, cannot open, review S2-F1) says nothing about damage and passes, so the
    caller reports the copy failure instead of telling the person to restore.
    """
    try:
        conn = sqlite3.connect(long_path(Path(path)), isolation_level=None)
        try:
            conn.execute("PRAGMA query_only = ON")
            rows = conn.execute("PRAGMA quick_check").fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return not _is_corrupt(exc)
    return rows == [("ok",)]


_LOG_LEVEL = {
    "STO_DB_BUSY": logging.WARNING,
    "STO_DB_CORRUPT": logging.ERROR,
    "STO_DISK_FULL": logging.ERROR,
    "STO_MIGRATION_FAILED": logging.ERROR,
}


def storage_error(code: str, *, logger: logging.Logger | None = None, **fmt: object) -> RagError:
    """Build the error of `code` and log it at the level of STO-289 (code and message only)."""
    err = make_error(code, **fmt)
    level = _LOG_LEVEL.get(code)
    if level is not None:
        (logger or log).log(level, "%s: %s", err.code, err.message)
    return err


def translate(exc: BaseException, *, busy: bool = True) -> RagError | None:
    """The storage error an exception stands for, or None for any other exception."""
    if _is_full(exc):
        return storage_error("STO_DISK_FULL")
    if _is_corrupt(exc):
        return storage_error("STO_DB_CORRUPT")
    if busy and _is_busy(exc):
        return storage_error("STO_DB_BUSY")
    return None


# --- connections (STO-050) -------------------------------------------------------------------


def _pragma(conn: sqlite3.Connection, text: str) -> None:
    conn.execute(f"PRAGMA {text}").fetchall()


def _busy_timeout_ms(kind: DbKind, cfg: ConfigSnapshot) -> int:
    key = "data.querylog.busy_timeout_ms" if kind == "querylog" else "data.sqlite.busy_timeout_ms"
    value = cfg.get(key)
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


def _apply_settings(
    conn: sqlite3.Connection, kind: DbKind, mode: Literal["read", "write"], cfg: ConfigSnapshot
) -> None:
    """The one place that sets the pragmas of spec 02 section 4 (STO-050)."""
    _pragma(conn, f"busy_timeout = {_busy_timeout_ms(kind, cfg)}")
    if mode == "write":
        # Persistent. A reader leaves the journal mode as it finds it.
        _pragma(conn, "journal_mode = WAL")
    synchronous = str(cfg.get("data.sqlite.synchronous"))
    _pragma(conn, f"synchronous = {_SYNCHRONOUS[synchronous]}")
    _pragma(conn, "foreign_keys = ON")
    _pragma(conn, f"wal_autocheckpoint = {WAL_AUTOCHECKPOINT}")
    _pragma(conn, f"journal_size_limit = {JOURNAL_SIZE_LIMIT}")
    _pragma(conn, f"cache_size = {CACHE_SIZE_KIB}")
    _pragma(conn, "secure_delete = " + ("ON" if kind == "querylog" else "FAST"))
    if sys.platform == "darwin":
        # macOS audit T2: a checkpoint flushes the drive cache, as `F_FULLFSYNC` does.
        _pragma(conn, "checkpoint_fullfsync = ON")
    if mode == "read":
        _pragma(conn, "query_only = ON")


def connect(
    path: Path, kind: DbKind, *, mode: Literal["read", "write"], cfg: ConfigSnapshot
) -> sqlite3.Connection:
    """Open `path` with the settings of spec 02 section 4. Statements run in autocommit
    (`isolation_level=None`); transactions are explicit (`write_txn`, `read_txn`).

    A write connection creates the file when it is missing (through `private_file`). A read
    connection never creates it. Settings are read from `cfg` now and stay for the life of the
    connection (CFG-919).
    """
    check_sqlite()
    path = Path(path)
    if mode == "write":
        private_file(path)
    elif not path.exists():
        raise FileNotFoundError("database file does not exist")
    busy_ms = _busy_timeout_ms(kind, cfg)
    conn = sqlite3.connect(long_path(path), timeout=busy_ms / 1000, isolation_level=None)
    try:
        _apply_settings(conn, kind, mode, cfg)
    except BaseException as exc:
        conn.close()
        err = translate(exc) if isinstance(exc, sqlite3.Error) else None
        if err is not None:
            raise err from exc
        raise
    return conn


@dataclass(frozen=True)
class DbState:
    """What a database file says about itself before it is opened for use."""

    exists: bool
    application_id: int
    user_version: int
    has_tables: bool


def inspect_database(path: Path) -> DbState:
    """Read `application_id`, `user_version` and whether the file has tables.

    Nothing is written and the journal mode is not changed, so a foreign file stays as it was
    (STO-250). A missing or zero-length file is empty. A file that is not a database raises
    `STO_DB_CORRUPT` (STO-288).
    """
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return DbState(False, 0, 0, False)
    conn = sqlite3.connect(long_path(path), isolation_level=None)
    try:
        conn.execute("PRAGMA query_only = ON")
        app_id = int(conn.execute("PRAGMA application_id").fetchone()[0])
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        tables = int(conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0])
    except sqlite3.Error as exc:
        err = translate(exc)
        if err is not None:
            raise err from exc
        raise
    finally:
        conn.close()
    return DbState(True, app_id, version, tables > 0)


# --- transactions (STO-051, STO-052, STO-055, STO-056) -----------------------------------------


def _rollback(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass  # SQLite already ended the transaction after a severe error


def _begin_immediate(conn: sqlite3.Connection) -> None:
    for attempt in range(BUSY_RETRIES + 1):
        try:
            conn.execute("BEGIN IMMEDIATE")
            return
        except sqlite3.Error as exc:
            if not _is_busy(exc):
                err = translate(exc)
                if err is not None:
                    raise err from exc
                raise
            if attempt == BUSY_RETRIES:
                raise storage_error("STO_DB_BUSY") from exc
            _sleep(random.uniform(*BUSY_DELAY_RANGE_S))


@contextmanager
def write_txn(
    conn: sqlite3.Connection, *, name: str, bound_s: float = 1.0, expected_version: int
) -> Iterator[sqlite3.Connection]:
    """One write transaction: `BEGIN IMMEDIATE`, the body, one `COMMIT` (STO-051).

    The lock wait (the busy timeout and up to three retries, STO-055) is not counted against
    `bound_s`; a transaction that commits later is logged at warning with `name`. The schema
    version is checked first (STO-056). The `-wal` and `-shm` files are never touched.
    """
    if conn.in_transaction:
        raise RuntimeError("write_txn does not nest")
    _begin_immediate(conn)
    started = time.perf_counter()
    try:
        _check_schema(conn, expected_version)
        yield conn
        conn.execute("COMMIT")
    except BaseException as exc:
        _rollback(conn)
        err = translate(exc) if isinstance(exc, sqlite3.Error | OSError) else None
        if err is not None:
            raise err from exc
        raise
    elapsed = time.perf_counter() - started
    if elapsed > bound_s:
        log.warning(
            "write transaction %s took %.2f s, over its bound of %.2f s", name, elapsed, bound_s
        )


def _check_schema(conn: sqlite3.Connection, expected_version: int) -> None:
    found = int(conn.execute("PRAGMA user_version").fetchone()[0])
    # STO-056: the version must equal what the code expects. A lower version means the
    # migrations did not run on this connection, so writing is refused too.
    if found != expected_version:
        raise make_error("STO_SCHEMA_TOO_NEW")


@contextmanager
def read_txn(
    conn: sqlite3.Connection, *, query_id: str | None = None, bound_s: float
) -> Iterator[sqlite3.Connection]:
    """One deferred read transaction, so every SELECT sees one snapshot (STO-052).

    A transaction that outlasts `bound_s` is not aborted; the overrun is logged at warning with
    the query id. A write inside it is never upgraded: SQLite refuses it at once.
    """
    if conn.in_transaction:
        raise RuntimeError("read_txn does not nest")
    conn.execute("BEGIN DEFERRED")
    started = time.perf_counter()
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException as exc:
        _rollback(conn)
        err = translate(exc, busy=False) if isinstance(exc, sqlite3.Error | OSError) else None
        if err is not None:
            raise err from exc
        raise
    elapsed = time.perf_counter() - started
    if elapsed > bound_s:
        log.warning(
            "read transaction of query %s took %.2f s, over its bound of %.2f s",
            query_id or "-",
            elapsed,
            bound_s,
        )


def nowait_write(conn: sqlite3.Connection, sql: str, params: Sequence[object] = ()) -> bool:
    """Run one write statement with `busy_timeout` 0. False when the database is busy (STO-055)."""
    previous = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
    conn.execute("PRAGMA busy_timeout = 0").fetchall()
    try:
        conn.execute(sql, params)
        return True
    except sqlite3.Error as exc:
        if _is_busy(exc):
            return False
        err = translate(exc)
        if err is not None:
            raise err from exc
        raise
    finally:
        conn.execute(f"PRAGMA busy_timeout = {previous}").fetchall()
