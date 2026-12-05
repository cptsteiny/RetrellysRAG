"""The migration runner (MST-120, STO-250 to STO-255).

Migrations are numbered `NNNN_<name>.sql` scripts under `storage/migrations/<kind>/`, applied in
order, forward only. Each runs in one transaction that also sets `user_version`, writes its row
in `schema_migrations` and updates `<kind>_meta` (`schema_version`, `min_compatible_version`).
An applied script is never edited: its SHA-256 is compared with the recorded one on every
write-open. The hash is taken over the file with CRLF read as LF, so a Windows checkout with
converted line endings still matches.

What a script file must provide, so that the runner stays free of schema knowledge:

* the first comment lines hold `-- additive: true|false` (default false: not additive), for
  a script that mentions `chunk_fts`, `-- rebuilds: chunk_fts|none` (STO-255), and, for a
  script that rebuilds a table other tables reference, `-- foreign_keys: off` (STO-251): the
  runner then turns foreign keys off around the script's transaction and runs
  `PRAGMA foreign_key_check` before it commits (STO-253 step 4);
* the first script of a database creates `schema_migrations(version, name, script_sha256,
  applied_at, app_version)` and `<kind>_meta(key, value)`. The runner writes to them after the
  script body, inside the same transaction.

Only `.sql` scripts are supported in M0 (STO-251 also allows `.py`).

M1 (P1 Task 4) adds:

* for a corpus script that declares `-- rebuilds: chunk_fts`, in a run that did not start at
  version 0, the `corpus_meta` row `keyword_rebuild_pending` (the script's version) written in
  the script's own transaction, which also deletes any `keyword_rebuild` progress row and
  drops `chunk_fts_new` and `chunk_trgm_new` (STO-255, STO-283);
* `open_for_write(wait=False)`, the no-wait migration of the read path (spec 02 section 14):
  a held `migrate.lock` or in-process mutex raises `MigrationLockHeld` at once;
* `probe_version` and `open_for_read(migrate=False)`, the report-only read: it takes no lock,
  writes neither the database nor its `-wal` (the `-shm` index may change), and raises
  `MigrationPending` for an older database (RR-1);
* `open_for_write(wait=False, migrate=False, budget_s=...)`, the query-log open (Task 11,
  STO-346): it creates a missing or empty database at the code's version (no backup), raises
  `MigrationPending` for an older one instead of migrating it, and spends `budget_s` of retry
  time (0 on the query path, review R2-F2).

Fix batch FB-1 (reviews R1 and R2): the probe's connection retries as every other open does
(STO-341); `open_for_read` and `open_for_write` each spend one STO-341 budget over all their
opens (`OpenBudget`). Fix batch FB-5 (review FB1-F1): the probe no longer opens the `-shm`
read-only, which made other connections of the process read-only.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import random
import re
import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from retrellysrag import __version__
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.timefmt import utc_now
from retrellysrag.security.files import private_dir, private_file
from retrellysrag.storage.durable import (
    REPLACE_DELAY_RANGE_S,
    REPLACE_RETRIES,
    fsync_dir,
    fsync_file,
    replace_with_retry,
)
from retrellysrag.storage.oslock import lock_for, long_path
from retrellysrag.storage.sqlite import (
    APPLICATION_ID,
    REOPEN_BUDGET_S,
    DbKind,
    DbState,
    OpenBudget,
    connect,
    connection_path,
    inspect_database,
    is_disk_full,
    probe_through_wal,
    quick_check_ok,
    storage_error,
    translate,
)

log = logging.getLogger("retrellysrag.storage.migrate")

LOCK_TIMEOUT_S = 60.0  # STO-253 step 1 [CAL]
SPACE_FACTOR = 1.2  # STO-253 step 2 [CAL]

REBUILD_PENDING_KEY = "keyword_rebuild_pending"  # the `corpus_meta` row of STO-255
_REBUILD_PROGRESS_KEY = "keyword_rebuild"  # the progress row of a keyword rebuild (STO-283)
_REBUILD_TABLES = ("chunk_fts_new", "chunk_trgm_new")  # the tables a rebuild fills (STO-283)

_SQLITE_HEADER = b"SQLite format 3\x00"
_HEADER_SIZE = 100


class MigrationDeferred(Exception):
    """A migration this open may not run now. Internal to storage, never a tool result."""


class MigrationLockHeld(MigrationDeferred):
    """`migrate.lock` or its in-process mutex is held, by this process or another (the
    no-wait open of the read path, spec 02 section 14)."""


class MigrationPending(MigrationDeferred):
    """A report-only read (`migrate=False`) found a database older than the code (RR-1).

    Carries the found and expected versions. Never a catalogue code, as `LeaseLost` is not
    (STO-195); the caller reports the database as pending migration.
    """

    def __init__(self, found: int, expected: int) -> None:
        super().__init__(f"the database is at version {found}; the code expects {expected}")
        self.found = found
        self.expected = expected


_NAME_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
_ADDITIVE_RE = re.compile(r"^--\s*additive:\s*(true|false)\s*$", re.IGNORECASE)
_REBUILDS_RE = re.compile(r"^--\s*rebuilds:\s*(chunk_fts|none)\s*$", re.IGNORECASE)
_FK_OFF_RE = re.compile(r"^--\s*foreign_keys:\s*off\s*$", re.IGNORECASE)
_TOUCHES_FTS_RE = re.compile(r"\bchunk_fts", re.IGNORECASE)
_IGNORED_FILES = frozenset({"__init__.py", "__pycache__"})

# Seams the tests replace: the backup copy, a file removal and the retry delay (STO-140).
_unlink = os.unlink
_sleep = time.sleep


def _copy_database(source: sqlite3.Connection, target: sqlite3.Connection) -> None:
    """The SQLite backup interface (STO-253 step 3)."""
    source.backup(target)


_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_mutex = threading.Lock()


def _thread_lock(path: Path) -> threading.Lock:
    """`OsLock` does not exclude two threads of one process; this does."""
    key = str(Path(path).resolve())
    with _thread_locks_mutex:
        return _thread_locks.setdefault(key, threading.Lock())


def free_bytes(directory: Path) -> int:
    """Free space on the volume of `directory` (a seam the tests replace)."""
    return shutil.disk_usage(directory).free


def _default_dir(kind: DbKind) -> Path:
    return Path(__file__).resolve().parent / "migrations" / kind


def probe_version(path: Path, *, budget_s: float | OpenBudget = REOPEN_BUDGET_S) -> tuple[int, int]:
    """`(application_id, user_version)` of the database at `path`, taking no lock and writing
    nothing (the report-only read, spec 02 section 14).

    With no `-wal` file, or an empty one, the values are read from the database header
    (`user_version` bytes 60 to 63, `application_id` bytes 68 to 71, big-endian), which is then
    current. Otherwise a read-only connection (`mode=ro`, `query_only`) reads them through the
    existing `-wal` and `-shm`, changing neither the database nor the `-wal` (it may change the
    `-shm`, review FB1-F1); it retries a disk I/O or sharing error for up to `budget_s` and
    then raises `STO_DB_BUSY` (STO-341). A `-wal` whose `-shm` is missing, or a `-wal` or
    `-shm` that goes away during the probe, makes it read the header again: a version older
    than the `-wal`'s may be reported (pending), never a newer one.
    A missing, empty or foreign file is `STO_NOT_OUR_DB` (STO-250). Any other error (busy,
    damaged) is raised with its own code.
    """
    path = Path(path)
    header = _read_header(path)
    wal = Path(f"{path}-wal")
    try:
        wal_size = wal.stat().st_size
    except FileNotFoundError:
        wal_size = 0
    if wal_size > 0:
        found = probe_through_wal(path, budget_s=budget_s)
        if found is not None:
            return found
        header = _read_header(path)  # the `-wal` or `-shm` went away: the header is current
    return int.from_bytes(header[68:72], "big"), int.from_bytes(header[60:64], "big")


def _read_header(path: Path) -> bytes:
    """The 100-byte database header, or `STO_NOT_OUR_DB` for a missing, short or foreign
    file."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        raise storage_error("STO_NOT_OUR_DB", logger=log) from None
    if size < _HEADER_SIZE:
        raise storage_error("STO_NOT_OUR_DB", logger=log)
    with open(long_path(path), "rb") as handle:
        header = handle.read(_HEADER_SIZE)
    if len(header) < _HEADER_SIZE or not header.startswith(_SQLITE_HEADER):
        raise storage_error("STO_NOT_OUR_DB", logger=log)
    return header


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path
    sha256: str
    additive: bool
    rebuilds_fts: bool | None  # None: the script does not touch chunk_fts
    foreign_keys_off: bool = False  # `-- foreign_keys: off` (STO-251)


def _script_hash(raw: bytes) -> str:
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def _bad_script(file_name: str, reason: str) -> RagError:
    return storage_error(
        "STO_MIGRATION_FAILED",
        logger=log,
        script=file_name,
        detail={"script": file_name, "reason": reason},
    )


def _parse_script(path: Path) -> Migration:
    match = _NAME_RE.match(path.name)
    assert match is not None
    raw = path.read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    additive = False
    rebuilds: bool | None = None
    fk_off = False
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("--"):
            break  # the header is the leading comment block
        m = _ADDITIVE_RE.match(stripped)
        if m:
            additive = m.group(1).lower() == "true"
        m = _REBUILDS_RE.match(stripped)
        if m:
            rebuilds = m.group(1).lower() == "chunk_fts"
        if _FK_OFF_RE.match(stripped):
            fk_off = True
    if rebuilds is None and _TOUCHES_FTS_RE.search(text):
        raise _bad_script(path.name, "touches chunk_fts without a '-- rebuilds:' header")
    return Migration(
        version=int(match.group(1)),
        name=match.group(2),
        path=path,
        sha256=_script_hash(raw),
        additive=additive,
        rebuilds_fts=rebuilds,
        foreign_keys_off=fk_off,
    )


def _sql_text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class Migrator:
    """Opens one kind of database, migrating it when it is opened for writing."""

    def __init__(self, kind: DbKind, scripts_dir: Path | None = None) -> None:
        self.kind: DbKind = kind
        self._dir = Path(scripts_dir) if scripts_dir is not None else _default_dir(kind)
        # Set by `open_for_write`: the scripts it applied, and those among them that asked for
        # a rebuild of `chunk_fts` (STO-255). The caller enqueues the job; nothing runs here.
        self.applied: list[Migration] = []
        self.pending_rebuilds: list[Migration] = []
        # The version the current run started from; a run from 0 (a new database) writes no
        # `keyword_rebuild_pending` (STO-255). Kept off `_apply_script`'s signature, which test
        # seams replace.
        self._run_from = 0

    # --- the scripts ---------------------------------------------------------------------

    def known(self) -> list[Migration]:
        """The scripts in order. Refuses a gap, a duplicate, a stray file or a script that
        touches `chunk_fts` without saying whether it rebuilds it."""
        if not self._dir.is_dir():
            return []
        found: list[Migration] = []
        for entry in sorted(self._dir.iterdir()):
            if entry.name in _IGNORED_FILES:
                continue
            if not entry.is_file() or not _NAME_RE.match(entry.name):
                raise _bad_script(entry.name, "not a numbered .sql script")
            found.append(_parse_script(entry))
        for index, migration in enumerate(found, start=1):
            if migration.version != index:
                raise _bad_script(migration.path.name, "numbering has a gap or a repeat")
        return found

    def _highest(self, known: list[Migration]) -> int:
        return known[-1].version if known else 0

    def current_version(self, path: Path) -> int:
        """`user_version` of the file; 0 when it is missing or empty."""
        return inspect_database(path).user_version

    # --- shared checks -------------------------------------------------------------------

    def _check_ours(self, state: DbState) -> None:
        """STO-250: our `application_id`, or an empty file."""
        if not state.exists:
            return
        expected = APPLICATION_ID[self.kind]
        if state.application_id == expected:
            return
        if state.application_id == 0 and not state.has_tables:
            return  # empty: it is initialized by a write-open
        raise storage_error("STO_NOT_OUR_DB", logger=log)

    # --- open for reading ----------------------------------------------------------------

    def open_for_read(
        self, path: Path, cfg: ConfigSnapshot, *, migrate: bool = True
    ) -> tuple[sqlite3.Connection, list[Notice]]:
        """A read-only connection. It never migrates and never writes (STO-252, STO-253).

        A database newer than the code opens with `STO_SCHEMA_NEWER_READONLY` when its
        `min_compatible_version` allows it, else raises `STO_SCHEMA_TOO_NEW`. A missing or empty
        file is not one of ours and is refused with `STO_NOT_OUR_DB`.

        `migrate=True` (an ordinary read): a database older than the code opens as it is; the
        caller that must not read an older schema migrates it first (the corpus store's read
        path, spec 02 section 14). `migrate=False` (a report-only read, RR-1): `probe_version`
        runs first, taking no lock; a database older than the code raises `MigrationPending`
        with nothing else read and no file created or changed.

        Its opens (the probe, `inspect_database`, `connect`) spend one STO-341 budget.
        """
        path = Path(path)
        highest = self._highest(self.known())
        budget = OpenBudget()
        if not migrate:
            app_id, version = probe_version(path, budget_s=budget)
            if app_id != APPLICATION_ID[self.kind]:
                raise storage_error("STO_NOT_OUR_DB", logger=log)
            if version < highest:
                raise MigrationPending(version, highest)
        state = inspect_database(path, budget_s=budget)
        if not state.exists or state.application_id != APPLICATION_ID[self.kind]:
            raise storage_error("STO_NOT_OUR_DB", logger=log)
        notices: list[Notice] = []
        conn = connect(path, self.kind, mode="read", cfg=cfg, budget_s=budget)
        if state.user_version > highest:
            try:
                compatible = self._min_compatible(conn)
            except BaseException:
                conn.close()
                raise
            if compatible is None or compatible > highest:
                conn.close()
                raise make_error("STO_SCHEMA_TOO_NEW")
            notices.append(make_notice("STO_SCHEMA_NEWER_READONLY"))
        return conn, notices

    def _min_compatible(self, conn: sqlite3.Connection) -> int | None:
        try:
            row = conn.execute(
                f"SELECT value FROM {self.kind}_meta WHERE key = 'min_compatible_version'"
            ).fetchone()
        except sqlite3.OperationalError:
            return None
        if row is None:
            return None
        try:
            return int(row[0])
        except (TypeError, ValueError):
            return None

    # --- open for writing ----------------------------------------------------------------

    def open_for_write(
        self,
        path: Path,
        cfg: ConfigSnapshot,
        *,
        backup_dir: Path,
        wait: bool = True,
        migrate: bool = True,
        budget_s: float = REOPEN_BUDGET_S,
    ) -> sqlite3.Connection:
        """A write connection on a database at the code's schema version (STO-250 to STO-253).

        An empty file is initialized, an older database is migrated after a copy in
        `backup_dir`, and a newer one is refused with `STO_SCHEMA_TOO_NEW` (a write needs the
        schema the code knows, STO-056).

        `wait=True` waits up to 60 s for `migrate.lock` (STO-253 step 1). `wait=False` (the read
        path, spec 02 section 14) never waits: a database that needs no work opens taking no
        lock; otherwise the in-process mutex is tried without blocking and, holding it, a
        `migrate.lock` this process already holds counts as held and is not touched, else it is
        tried once. Either held: `MigrationLockHeld`. Only holds this open took are released
        (`OsLock` is not reentrant, R-30).

        `migrate=False` (the query-log open, STO-346) belongs to the no-wait open and raises
        `ValueError` with `wait=True`. Holding the mutex and the lock, it re-reads the state:
        current, it opens; a missing or empty database (version 0) is created by applying every
        script from `0001`, with no backup copy; an older one releases both holds and raises
        `MigrationPending`; a migration runs at process start, never on this path.

        Its database opens (`inspect_database` and `connect`) spend one STO-341 budget of
        `budget_s` between them (review R2-F4); the lock wait and the migration itself spend
        none of it. The query path passes 0: one attempt per open, no sleep (review R2-F2).
        """
        if not migrate and wait:
            raise ValueError("migrate=False is for the no-wait open (wait=False)")
        path = Path(path)
        self.applied = []
        self.pending_rebuilds = []
        known = self.known()
        highest = self._highest(known)
        budget = OpenBudget(budget_s)
        state = self._state_for_write(path, highest, budget)
        if not self._needs_work(state, highest):
            return self._finish_open(path, cfg, known, state.user_version, budget)

        lock_path = path.parent / "migrate.lock"
        private_file(lock_path)
        if not wait:
            return self._migrate_without_waiting(
                path, cfg, known, highest, lock_path, backup_dir, budget, migrate
            )
        with _thread_lock(lock_path):
            lock = lock_for(lock_path)
            if not lock.acquire(LOCK_TIMEOUT_S):
                raise storage_error("STO_DB_BUSY", logger=log)
            try:
                # Another process may have migrated while this one waited (STO-253 step 1).
                state = self._state_for_write(path, highest, budget)
                if not self._needs_work(state, highest):
                    return self._finish_open(path, cfg, known, state.user_version, budget)
                return self._migrate(path, cfg, known, state, backup_dir, budget)
            finally:
                lock.release()

    def _migrate_without_waiting(
        self,
        path: Path,
        cfg: ConfigSnapshot,
        known: list[Migration],
        highest: int,
        lock_path: Path,
        backup_dir: Path,
        budget: OpenBudget,
        migrate: bool,
    ) -> sqlite3.Connection:
        mutex = _thread_lock(lock_path)
        if not mutex.acquire(blocking=False):
            raise MigrationLockHeld("another thread of this process is migrating")
        try:
            lock = lock_for(lock_path)
            if lock.held or not lock.try_acquire():
                raise MigrationLockHeld("migrate.lock is held")
            try:
                # Another process may have migrated since the first look (STO-253 step 1).
                state = self._state_for_write(path, highest, budget)
                if not self._needs_work(state, highest):
                    return self._finish_open(path, cfg, known, state.user_version, budget)
                if not migrate and state.user_version > 0:
                    raise MigrationPending(state.user_version, highest)  # STO-346
                return self._migrate(path, cfg, known, state, backup_dir, budget)
            finally:
                lock.release()
        finally:
            mutex.release()

    def _state_for_write(self, path: Path, highest: int, budget: OpenBudget) -> DbState:
        state = inspect_database(path, budget_s=budget)
        self._check_ours(state)
        if state.user_version > highest:
            raise make_error("STO_SCHEMA_TOO_NEW")
        return state

    def _needs_work(self, state: DbState, highest: int) -> bool:
        uninitialized = state.application_id != APPLICATION_ID[self.kind]
        return uninitialized or state.user_version < highest

    def _finish_open(
        self,
        path: Path,
        cfg: ConfigSnapshot,
        known: list[Migration],
        version: int,
        budget: OpenBudget,
    ) -> sqlite3.Connection:
        conn = connect(path, self.kind, mode="write", cfg=cfg, budget_s=budget)
        try:
            self._verify_hashes(conn, known, version)
        except BaseException:
            conn.close()
            raise
        return conn

    def _verify_hashes(
        self, conn: sqlite3.Connection, known: list[Migration], version: int
    ) -> None:
        """STO-251: an applied script is never edited."""
        if version == 0:
            return
        try:
            rows = conn.execute("SELECT version, script_sha256 FROM schema_migrations").fetchall()
        except sqlite3.OperationalError:
            return
        recorded = {int(v): h for v, h in rows}
        for migration in known:
            if migration.version > version:
                break
            have = recorded.get(migration.version)
            if have is not None and have != migration.sha256:
                raise _bad_script(migration.path.name, "an applied script was edited")

    # --- migrating -----------------------------------------------------------------------

    def _migrate(
        self,
        path: Path,
        cfg: ConfigSnapshot,
        known: list[Migration],
        state: DbState,
        backup_dir: Path,
        budget: OpenBudget,
    ) -> sqlite3.Connection:
        from_version = state.user_version
        pending = [m for m in known if m.version > from_version]
        if state.exists:
            size = path.stat().st_size
            wal = Path(str(path) + "-wal")
            if wal.exists():
                size += wal.stat().st_size
            if free_bytes(path.parent) < SPACE_FACTOR * size:
                raise storage_error("STO_MIGRATION_NO_SPACE", logger=log)
        if from_version > 0:
            self._backup(path, backup_dir, from_version)
        if state.application_id != APPLICATION_ID[self.kind]:
            self._initialize(path)
        conn = connect(path, self.kind, mode="write", cfg=cfg, budget_s=budget)
        try:
            self._verify_hashes(conn, known, from_version)
            self._run_from = from_version
            for migration in pending:
                self._apply_script(conn, migration)
                self.applied.append(migration)
                if migration.rebuilds_fts:
                    self.pending_rebuilds.append(migration)
        except BaseException:
            _close_after_failure(conn)
            raise
        log.info(
            "%s database migrated from version %d to %d (%d scripts)",
            self.kind,
            from_version,
            pending[-1].version if pending else from_version,
            len(pending),
        )
        if from_version > 0:
            self._rotate_backups(path, backup_dir, cfg)
        return conn

    def _initialize(self, path: Path) -> None:
        """Give an empty file its `application_id` and `auto_vacuum = INCREMENTAL` (STO-250).

        `auto_vacuum` must be set before the first table exists, so this runs before the
        connection that switches the file to WAL.
        """
        private_file(path)
        conn = sqlite3.connect(long_path(path), isolation_level=None)
        try:
            conn.execute("PRAGMA auto_vacuum = INCREMENTAL").fetchall()
            conn.execute(f"PRAGMA application_id = {APPLICATION_ID[self.kind]}").fetchall()
        except sqlite3.Error as exc:
            err = translate(exc, path=path)
            if err is not None:
                raise err from exc
            raise
        finally:
            conn.close()

    def _apply_script(self, conn: sqlite3.Connection, migration: Migration) -> None:
        """Run one script and its bookkeeping in one transaction (STO-253 step 4).

        For a script that declares `-- foreign_keys: off` the pragma is set before `BEGIN`
        (it has no effect inside a transaction), `PRAGMA foreign_key_check` runs before
        `COMMIT` and any violation rolls the script back, and foreign keys are on again
        afterwards, whatever the outcome.

        For a corpus script that declares `-- rebuilds: chunk_fts`, in a run that did not start
        at version 0 (a new corpus holds no chunk), the same transaction writes
        `keyword_rebuild_pending`, deletes any `keyword_rebuild` row and drops the tables a
        rebuild in progress was filling for the old schema (STO-255, STO-283).
        """
        body = migration.path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        meta = f"{self.kind}_meta"
        min_compat = (
            f"INSERT OR IGNORE INTO {meta}(key, value) VALUES "
            f"('min_compatible_version', '{migration.version}');"
            if migration.additive
            else f"INSERT OR REPLACE INTO {meta}(key, value) VALUES "
            f"('min_compatible_version', '{migration.version}');"
        )
        rebuild = ""
        if self.kind == "corpus" and migration.rebuilds_fts and self._run_from > 0:
            rebuild = (
                f"INSERT OR REPLACE INTO corpus_meta(key, value) VALUES "
                f"({_sql_text(REBUILD_PENDING_KEY)}, '{migration.version}');\n"
                f"DELETE FROM corpus_meta WHERE key = {_sql_text(_REBUILD_PROGRESS_KEY)};\n"
                + "".join(f"DROP TABLE IF EXISTS {table};\n" for table in _REBUILD_TABLES)
            )
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{body}\n;\n"
            f"{rebuild}"
            "INSERT INTO schema_migrations"
            "(version, name, script_sha256, applied_at, app_version) VALUES "
            f"({migration.version}, {_sql_text(migration.name)}, {_sql_text(migration.sha256)}, "
            f"{_sql_text(utc_now())}, {_sql_text(__version__)});\n"
            f"INSERT OR REPLACE INTO {meta}(key, value) VALUES "
            f"('schema_version', '{migration.version}');\n"
            f"{min_compat}\n"
            f"PRAGMA user_version = {migration.version};\n"
        )
        if not migration.foreign_keys_off:
            self._run_script(conn, migration, script + "COMMIT;")
            return
        try:
            conn.execute("PRAGMA foreign_keys = OFF").fetchall()
            self._run_script(conn, migration, script)  # the transaction stays open
            try:
                violation = conn.execute("PRAGMA foreign_key_check").fetchone()
            except sqlite3.Error as exc:
                raise _script_error(conn, migration, exc) from exc
            if violation is not None:
                _rollback_quietly(conn)
                table, rowid, parent = str(violation[0]), violation[1], str(violation[2])
                raise storage_error(
                    "STO_MIGRATION_FAILED",
                    logger=log,
                    script=(
                        f"{migration.path.name} (foreign key violation: {table} row {rowid} "
                        f"references a missing {parent} row)"
                    ),
                    detail={
                        "script": migration.path.name,
                        "reason": "foreign key violation",
                        "violation": {"table": table, "rowid": rowid, "parent": parent},
                    },
                )
            # `executescript` would commit the open transaction before running anything, so
            # the commit is a plain statement.
            try:
                conn.execute("COMMIT")
            except sqlite3.Error as exc:
                raise _script_error(conn, migration, exc) from exc
        finally:
            _rollback_quietly(conn)
            conn.execute("PRAGMA foreign_keys = ON").fetchall()

    def _run_script(self, conn: sqlite3.Connection, migration: Migration, script: str) -> None:
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            raise _script_error(conn, migration, exc) from exc

    # --- the copy before migrating (STO-253 step 3 and 5) ----------------------------------

    def _backup(self, path: Path, backup_dir: Path, from_version: int) -> Path:
        """Copy the database with the SQLite backup interface to `<name>.v<from>.bak`.

        The copy goes to `<final>.tmp`, which is first removed if an earlier attempt left it
        (a killed copy leaves a partial file), and is then synced and renamed (STO-253 step 3).
        An error is `STO_MIGRATION_NO_SPACE` on a full disk, `STO_DB_CORRUPT` only when a
        `quick_check` of the source then fails, and otherwise `STO_MIGRATION_FAILED` naming the
        backup file. The source is never changed, and a failed copy is not kept.
        """
        private_dir(backup_dir)
        final = backup_dir / f"{path.name}.v{from_version}.bak"
        temp = backup_dir / f"{final.name}.tmp"
        for leftover in _temp_files(temp):
            _remove_leftover(leftover)
        try:
            private_file(temp)
            source = sqlite3.connect(long_path(path), isolation_level=None)
            try:
                target = sqlite3.connect(long_path(temp), isolation_level=None)
                try:
                    _copy_database(source, target)
                finally:
                    target.close()
            finally:
                source.close()
            _flush_file(temp)
            replace_with_retry(temp, final)
            fsync_dir(backup_dir)
        except (sqlite3.Error, OSError) as exc:
            for partial in _temp_files(temp):
                with contextlib.suppress(OSError):
                    _unlink(partial)
            raise _backup_error(exc, path, final.name) from exc
        return final

    def _rotate_backups(self, path: Path, backup_dir: Path, cfg: ConfigSnapshot) -> None:
        """Keep the newest `data.migrations.keep_backups` copies (STO-253 step 5)."""
        keep = cfg.get("data.migrations.keep_backups")
        assert isinstance(keep, int) and not isinstance(keep, bool)
        pattern = re.compile(rf"^{re.escape(path.name)}\.v(\d+)\.bak$")
        copies: list[tuple[int, Path]] = []
        for entry in backup_dir.iterdir():
            m = pattern.match(entry.name)
            if m:
                copies.append((int(m.group(1)), entry))
        copies.sort(key=lambda item: item[0], reverse=True)
        for _, old in copies[keep:]:
            try:
                old.unlink()
            except OSError:
                log.warning("a migration copy could not be removed")


def _flush_file(path: Path) -> None:
    fd = os.open(path, os.O_RDWR)
    try:
        fsync_file(fd)
    finally:
        os.close(fd)


def _close_after_failure(conn: sqlite3.Connection) -> None:
    """Close the migration connection after a failed script or check (a seam for tests)."""
    conn.close()


def _script_error(conn: sqlite3.Connection, migration: Migration, exc: sqlite3.Error) -> RagError:
    """Roll a failed script back: `STO_DISK_FULL` on a full disk, `STO_DB_READONLY` naming the
    file when SQLite refused the write as read-only (STO-288: the script is not at fault),
    else `STO_MIGRATION_FAILED`."""
    _rollback_quietly(conn)
    err = translate(exc, busy=False, path=connection_path(conn), corpus_id=_corpus_id_of(conn))
    if err is not None and err.code in ("STO_DISK_FULL", "STO_DB_READONLY"):
        return err
    return _bad_script(migration.path.name, type(exc).__name__)


def _corpus_id_of(conn: sqlite3.Connection) -> str | None:
    """The `corpus_id` of a corpus database, for a message; None for another database or when
    it cannot be read."""
    try:
        row = conn.execute("SELECT value FROM corpus_meta WHERE key = 'corpus_id'").fetchone()
    except sqlite3.Error:
        return None
    return None if row is None else str(row[0])


def _rollback_quietly(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass  # SQLite already ended the transaction after a severe error


def _temp_files(temp: Path) -> list[Path]:
    """The temporary copy and the journal SQLite may leave beside it."""
    return [temp, temp.with_name(temp.name + "-journal")]


def _backup_failed(name: str, reason: str) -> RagError:
    return storage_error(
        "STO_MIGRATION_FAILED",
        logger=log,
        script=f"backup to {name}",
        detail={"backup": name, "reason": reason},
    )


def _backup_error(exc: BaseException, source: Path, name: str) -> RagError:
    """STO-253 step 3: SQLite's backup errors do not say which side failed."""
    if is_disk_full(exc):
        return storage_error("STO_MIGRATION_NO_SPACE", logger=log)
    if not quick_check_ok(source):
        return storage_error("STO_DB_CORRUPT", logger=log)
    return _backup_failed(name, type(exc).__name__)


def _remove_leftover(path: Path) -> None:
    """Remove a file an earlier attempt left, with the file retry rule (STO-140).

    A file that still cannot be removed is `STO_MIGRATION_FAILED` naming it.
    """
    for attempt in range(REPLACE_RETRIES + 1):
        try:
            _unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt < REPLACE_RETRIES:
                _sleep(random.uniform(*REPLACE_DELAY_RANGE_S))
                continue
        except OSError:
            pass
        break
    log.warning("a leftover temporary migration copy could not be removed")
    raise _backup_failed(path.name, "a leftover temporary file could not be removed")
