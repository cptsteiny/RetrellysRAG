"""SQLite connections, transactions and the file checks that come before them (spec 02).

The stdlib `sqlite3` module is imported only under `retrellysrag/storage/` (STO-004).

* `check_sqlite` requires SQLite 3.43 with FTS5 and `RETURNING` (STO-002).
* `connect` applies the settings table of spec 02 section 4 in one place (STO-050).
* `connect`, `inspect_database` and `probe_through_wal` retry an open that fails with a disk
  I/O error, or on Windows a sharing error, for up to 5 s, then raise `STO_DB_BUSY` (STO-341).
  Each takes a budget (`budget_s`, default 5 s): a number, or an `OpenBudget` that several
  opens of one logical open spend from together.
* `write_txn`, `read_txn` and `nowait_write` follow STO-051, STO-052, STO-055 and STO-056.
* Disk-full, corruption and read-only errors map to `STO_DISK_FULL`, `STO_DB_CORRUPT` and
  `STO_DB_READONLY` (STO-288). A read-only error is a fail, never a retry; its message names the
  file by its name (the first of the file, its `-wal` and its `-shm` that cannot be written,
  else a directory that cannot be written, else the file).
* `connect` in write mode makes read-only `-wal` and `-shm` files writable when the main file
  is (a read-only open leaves them with the main file's mode, STO-288).

Logging follows STO-289: warnings and errors carry a code and a transaction or query name, never
a statement, its parameters or a path.
"""

from __future__ import annotations

import errno
import logging
import os
import random
import sqlite3
import stat
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal

from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.model.errors import RagError, lookup, make_error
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

# STO-341 [CAL]: the first open after a crash retries a disk I/O or sharing error.
REOPEN_BUDGET_S = 5.0
REOPEN_DELAY_RANGE_S = (0.05, 0.2)

_sleep = time.sleep
_monotonic = time.monotonic
_WINDOWS = sys.platform == "win32"

_SQLITE_BUSY = 5
_SQLITE_LOCKED = 6
_SQLITE_READONLY = 8
_SQLITE_IOERR = 10
_SQLITE_CORRUPT = 11
_SQLITE_FULL = 13
_SQLITE_CANTOPEN = 14
_SQLITE_NOTADB = 26

# Windows `winerror` values of a file another process still holds (STO-341).
_ERROR_SHARING_VIOLATION = 32
_ERROR_LOCK_VIOLATION = 33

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


_SIBLINGS = ("-wal", "-shm")
_chmod = os.chmod  # a seam for tests: another owner's file cannot be changed


def make_siblings_writable(path: Path) -> None:
    """When `path` can be written, give its `-wal` and `-shm` files their write permission
    back (STO-288). A read-only open of a read-only database creates them with the main file's
    read-only mode, so once the main file is writable again SQLite cannot write them and every
    write fails. A file this process may not change (another owner) is left as it is: the write
    then fails with `STO_DB_READONLY` naming it. Nothing else about the files changes."""
    try:
        if not os.access(path, os.W_OK):
            return
        for suffix in _SIBLINGS:
            side = path.with_name(path.name + suffix)
            if side.exists() and not os.access(side, os.W_OK):
                _chmod(side, side.stat().st_mode | stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def connection_path(conn: sqlite3.Connection) -> Path | None:
    """The file of the main database of `conn`, or None (an in-memory database, an error)."""
    try:
        for _seq, name, file in conn.execute("PRAGMA database_list").fetchall():
            if name == "main" and file:
                return Path(file)
    except sqlite3.Error:
        pass
    return None


def _is_readonly(exc: BaseException) -> bool:
    if isinstance(exc, sqlite3.Error):
        if _base_code(exc) == _SQLITE_READONLY:
            return True
        return "attempt to write a readonly database" in str(exc).lower()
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
    "STO_DB_READONLY": logging.ERROR,
    "STO_MIGRATION_FAILED": logging.ERROR,
}


def storage_error(code: str, *, logger: logging.Logger | None = None, **fmt: object) -> RagError:
    """Build the error of `code` and log it at the level of STO-289 (code and message only)."""
    err = make_error(code, **fmt)
    level = _LOG_LEVEL.get(code)
    if level is not None:
        (logger or log).log(level, "%s: %s", err.code, err.message)
    return err


def readonly_file_label(path: Path | None, corpus_id: str | None = None) -> str:
    """The one file a refused write names (STO-288), by its name, never its path: the first of
    the database file, its `-wal` and its `-shm` that the process cannot write; when all three
    can be written or are absent, the directory that holds them if it cannot be written, else
    the database file. `corpus.db` and its siblings carry the corpus id when it is known.
    `a database file` when there is no path to look at."""
    if path is None:
        return "a database file"
    path = Path(path)
    chosen = path.name
    for suffix in ("", *_SIBLINGS):
        side = path.with_name(path.name + suffix)
        try:
            if side.exists() and not os.access(side, os.W_OK):
                chosen = side.name
                break
        except OSError:
            continue
    else:
        try:
            if not os.access(path.parent, os.W_OK | os.X_OK):
                chosen = f"directory {path.parent.name}"
        except OSError:
            pass
    if corpus_id and path.name == "corpus.db":
        return f"{chosen} of corpus {corpus_id}"
    return chosen


def translate(
    exc: BaseException,
    *,
    busy: bool = True,
    path: Path | None = None,
    corpus_id: str | None = None,
) -> RagError | None:
    """The storage error an exception stands for, or None for any other exception.

    `path` (the database file) and `corpus_id` only name the file in the message of
    `STO_DB_READONLY`."""
    if _is_full(exc):
        return storage_error("STO_DISK_FULL")
    if _is_corrupt(exc):
        return storage_error("STO_DB_CORRUPT")
    if _is_readonly(exc):
        return storage_error("STO_DB_READONLY", file=readonly_file_label(path, corpus_id))
    if busy and _is_busy(exc):
        return storage_error("STO_DB_BUSY")
    return None


# --- reopen after a crash (STO-341) ----------------------------------------------------------


def is_reopen_retryable(exc: BaseException) -> bool:
    """True for an open error that a killed process can leave for a few seconds (STO-341).

    A `sqlite3.Error` whose base result code is `SQLITE_IOERR`, or with no code a message that
    says `disk I/O error`; on Windows also `SQLITE_CANTOPEN` and an `OSError` whose `winerror`
    is a sharing or lock violation. Busy, corruption, not-a-database, disk full, a missing file
    and, on POSIX, `SQLITE_CANTOPEN` (a missing directory) are not retried here.
    """
    if isinstance(exc, sqlite3.Error):
        base = _base_code(exc)
        if base == _SQLITE_IOERR:
            return True
        if base == _SQLITE_CANTOPEN:
            return _WINDOWS
        return base is None and "disk i/o error" in str(exc).lower()
    if isinstance(exc, OSError):
        winerror = getattr(exc, "winerror", None)
        return _WINDOWS and winerror in (_ERROR_SHARING_VIOLATION, _ERROR_LOCK_VIOLATION)
    return False


_SQLITE_NAMES = {_SQLITE_IOERR: "SQLITE_IOERR", _SQLITE_CANTOPEN: "SQLITE_CANTOPEN"}


def _io_error_name(exc: BaseException) -> str:
    """The error's SQLite name or Windows error number, never its text (which may hold a
    path)."""
    if isinstance(exc, sqlite3.Error):
        name = getattr(exc, "sqlite_errorname", None)
        if isinstance(name, str) and name:
            return name
        base = _base_code(exc)
        if base in _SQLITE_NAMES:
            full = int(exc.sqlite_errorcode)
            return _SQLITE_NAMES[base] if full == base else f"{_SQLITE_NAMES[base]} {full}"
        return "disk I/O error"
    return f"WinError {getattr(exc, 'winerror', None)}"


class OpenBudget:
    """The retry time of STO-341 left to one logical open (review R2-F4).

    A database open that is several opens in a row (`inspect_database`, then `connect`) passes
    one `OpenBudget` to each, so together they retry for at most `seconds`, not that much
    each. Each retried open spends the time from its first attempt to its end; time between
    the opens (a lock wait, a migration) is not spent.
    """

    def __init__(self, seconds: float = REOPEN_BUDGET_S) -> None:
        self.remaining = max(0.0, float(seconds))


def _open_failed(exc: BaseException, kind: str, retries: int, elapsed: float) -> RagError:
    """`STO_DB_BUSY` after the budget of STO-341: the catalogue's code, retryable flag and hint,
    a message naming the I/O error, and `detail.reason = open_failed` so the worker can tell
    it from an ordinary busy database. Logged once at warning (STO-289), with no path."""
    name = _io_error_name(exc)
    entry = lookup("STO_DB_BUSY")
    message = (
        f"The database could not be opened: {name}, still failing after "
        f"{elapsed:.1f} s. Retry; if it persists, run `retrellys doctor`."
    )
    log.warning(
        "STO_DB_BUSY: database open failed after retries: kind=%s retries=%d error=%s",
        kind,
        retries,
        name,
    )
    return RagError(entry.code, message, entry.retryable, entry.hint, {"reason": "open_failed"})


def _open_with_retry[T](
    open_once: Callable[[], T], kind: str, budget_s: float | OpenBudget = REOPEN_BUDGET_S
) -> T:
    """Run `open_once` until it succeeds, retrying the errors of `is_reopen_retryable` with a
    random delay in `REOPEN_DELAY_RANGE_S`. The next attempt is not started when it would
    start more than the budget after the first; then `STO_DB_BUSY` is raised with the last
    error as its cause. A budget of 0 is one attempt. Any other error is raised at once, as it
    is. An `OpenBudget` is charged with the time this call took."""
    budget = budget_s if isinstance(budget_s, OpenBudget) else OpenBudget(budget_s)
    limit = budget.remaining
    started = _monotonic()
    retries = 0
    try:
        while True:
            try:
                result = open_once()
            except Exception as exc:
                if not is_reopen_retryable(exc):
                    raise
                delay = random.uniform(*REOPEN_DELAY_RANGE_S)
                if _monotonic() + delay - started > limit:
                    raise _open_failed(exc, kind, retries, _monotonic() - started) from exc
                _sleep(delay)
                retries += 1
                continue
            if retries:
                log.info("database opened after retries: kind=%s retries=%d", kind, retries)
            return result
    finally:
        budget.remaining = max(0.0, limit - (_monotonic() - started))


def _translated(exc: BaseException, path: Path | None = None) -> RagError | None:
    """The storage error of an open's `exc` (STO-288), or None to raise it as it is. A
    retryable open error stays as it is, so `_open_with_retry` sees it."""
    if isinstance(exc, sqlite3.Error) and not is_reopen_retryable(exc):
        return translate(exc, path=path)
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
    path: Path,
    kind: DbKind,
    *,
    mode: Literal["read", "write"],
    cfg: ConfigSnapshot,
    budget_s: float | OpenBudget = REOPEN_BUDGET_S,
) -> sqlite3.Connection:
    """Open `path` with the settings of spec 02 section 4. Statements run in autocommit
    (`isolation_level=None`); transactions are explicit (`write_txn`, `read_txn`).

    A write connection creates the file when it is missing (through `private_file`). A read
    connection never creates it. Settings are read from `cfg` now and stay for the life of the
    connection (CFG-919).

    The open (the file creation, the connection and the settings, whose `journal_mode = WAL`
    is the first statement to touch the `-wal` and `-shm` files) is retried after a disk I/O
    or Windows sharing error for up to `budget_s` (default `REOPEN_BUDGET_S`; 0 is one
    attempt), then raises `STO_DB_BUSY` with `detail.reason = open_failed` (STO-341). A
    half-opened connection is closed before the next attempt.
    """
    check_sqlite()
    path = Path(path)
    busy_ms = _busy_timeout_ms(kind, cfg)

    def open_once() -> sqlite3.Connection:
        if mode == "write":
            private_file(path)
            make_siblings_writable(path)
        elif not path.exists():
            raise FileNotFoundError("database file does not exist")
        conn = sqlite3.connect(long_path(path), timeout=busy_ms / 1000, isolation_level=None)
        try:
            _apply_settings(conn, kind, mode, cfg)
        except BaseException as exc:
            conn.close()
            err = _translated(exc, path)
            if err is not None:
                raise err from exc
            raise
        return conn

    return _open_with_retry(open_once, kind, budget_s)


@dataclass(frozen=True)
class DbState:
    """What a database file says about itself before it is opened for use."""

    exists: bool
    application_id: int
    user_version: int
    has_tables: bool


def inspect_database(path: Path, *, budget_s: float | OpenBudget = REOPEN_BUDGET_S) -> DbState:
    """Read `application_id`, `user_version` and whether the file has tables.

    Nothing is written and the journal mode is not changed, so a foreign file stays as it was
    (STO-250). A missing or zero-length file is empty. A file that is not a database raises
    `STO_DB_CORRUPT` (STO-288).

    It is the first open of a database on every write-open path, so it retries as `connect`
    does, for up to `budget_s` (STO-341). The log names the kind from the file name
    (`corpus.db`, `registry.db`, `queries.db`), never the path.
    """
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return DbState(False, 0, 0, False)

    def open_once() -> DbState:
        conn = sqlite3.connect(long_path(path), isolation_level=None)
        try:
            conn.execute("PRAGMA query_only = ON")
            app_id = int(conn.execute("PRAGMA application_id").fetchone()[0])
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            tables = int(conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0])
        except sqlite3.Error as exc:
            err = _translated(exc, path)
            if err is not None:
                raise err from exc
            raise
        finally:
            conn.close()
        return DbState(True, app_id, version, tables > 0)

    return _open_with_retry(open_once, _KIND_BY_NAME.get(path.name, "database"), budget_s)


def probe_through_wal(
    path: Path, *, budget_s: float | OpenBudget = REOPEN_BUDGET_S
) -> tuple[int, int] | None:
    """`(application_id, user_version)` of `path` read through its existing `-wal` and `-shm`
    by a connection that writes neither the database nor the `-wal`: `mode=ro` and
    `query_only` (spec 02 section 14). It may change the `-shm`, a transient index SQLite
    rebuilds that holds no data: it takes a read mark there, and after a crash rebuilds it.

    It does not use `readonly_shm=1`. SQLite keeps one `-shm` mapping per file per process,
    and the first connection to open it decides whether it is read-only, so a probe with a
    read-only `-shm` made every connection opened beside it in this process read-only for its
    life: a write store's writes failed (review FB1-F1).

    `None` when the `-wal` or the `-shm` is missing, before or during the open, and the caller
    reads the header: a version older than the `-wal`'s may then be reported (pending), never a
    newer one. The open retries as `connect` does (STO-341); a damaged file is
    `STO_DB_CORRUPT`, a busy one `STO_DB_BUSY`.
    """
    path = Path(path)
    wal, shm = Path(f"{path}-wal"), Path(f"{path}-shm")
    uri = path.resolve().as_uri() + "?mode=ro"

    def present() -> bool:
        return wal.exists() and shm.exists()

    def open_once() -> tuple[int, int] | None:
        if not present():
            return None
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(uri, uri=True, isolation_level=None)
            conn.execute("PRAGMA query_only = ON").fetchall()
            app_id = int(conn.execute("PRAGMA application_id").fetchone()[0])
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        except sqlite3.Error as exc:
            # The `-wal` or `-shm` went away during the open (the last writer closed and
            # checkpointed): the caller reads the header, which is then current.
            if _base_code(exc) == _SQLITE_CANTOPEN and not present():
                return None
            err = _translated(exc, path)
            if err is not None:
                raise err from exc
            raise
        finally:
            if conn is not None:
                conn.close()
        return app_id, version

    return _open_with_retry(open_once, _KIND_BY_NAME.get(path.name, "database"), budget_s)


_KIND_BY_NAME: Mapping[str, str] = {
    "corpus.db": "corpus",
    "registry.db": "registry",
    "queries.db": "querylog",
}


# --- transactions (STO-051, STO-052, STO-055, STO-056) -----------------------------------------


def _rollback(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass  # SQLite already ended the transaction after a severe error


def _begin_immediate(conn: sqlite3.Connection, corpus_id: str | None = None) -> None:
    for attempt in range(BUSY_RETRIES + 1):
        try:
            conn.execute("BEGIN IMMEDIATE")
            return
        except sqlite3.Error as exc:
            if not _is_busy(exc):
                err = translate(exc, path=connection_path(conn), corpus_id=corpus_id)
                if err is not None:
                    raise err from exc
                raise
            if attempt == BUSY_RETRIES:
                raise storage_error("STO_DB_BUSY") from exc
            _sleep(random.uniform(*BUSY_DELAY_RANGE_S))


@contextmanager
def write_txn(
    conn: sqlite3.Connection,
    *,
    name: str,
    bound_s: float = 1.0,
    expected_version: int,
    corpus_id: str | None = None,
) -> Iterator[sqlite3.Connection]:
    """One write transaction: `BEGIN IMMEDIATE`, the body, one `COMMIT` (STO-051).

    The lock wait (the busy timeout and up to three retries, STO-055) is not counted against
    `bound_s`; a transaction that commits later is logged at warning with `name`. The schema
    version is checked first (STO-056). The `-wal` and `-shm` files are never touched. A write
    that SQLite refuses as read-only rolls back and raises `STO_DB_READONLY` (STO-288); the
    message names the file, with `corpus_id` for a corpus database.
    """
    if conn.in_transaction:
        raise RuntimeError("write_txn does not nest")
    _begin_immediate(conn, corpus_id)
    started = time.perf_counter()
    try:
        _check_schema(conn, expected_version)
        yield conn
        conn.execute("COMMIT")
    except BaseException as exc:
        _rollback(conn)
        err = None
        if isinstance(exc, sqlite3.Error | OSError):
            err = translate(exc, path=connection_path(conn), corpus_id=corpus_id)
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
        # A write inside a read transaction is refused by SQLite and is never a read-only file
        # (STO-051): it stays the raw error, not `STO_DB_READONLY`.
        err = None
        if isinstance(exc, sqlite3.Error | OSError) and not _is_readonly(exc):
            err = translate(exc, busy=False)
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
        err = translate(exc, path=connection_path(conn))
        if err is not None:
            raise err from exc
        raise
    finally:
        conn.execute(f"PRAGMA busy_timeout = {previous}").fetchall()
