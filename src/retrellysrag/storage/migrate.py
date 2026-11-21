"""The migration runner (MST-120, STO-250 to STO-255).

Migrations are numbered `NNNN_<name>.sql` scripts under `storage/migrations/<kind>/`, applied in
order, forward only. Each runs in one transaction that also sets `user_version`, writes its row
in `schema_migrations` and updates `<kind>_meta` (`schema_version`, `min_compatible_version`).
An applied script is never edited: its SHA-256 is compared with the recorded one on every
write-open. The hash is taken over the file with CRLF read as LF, so a Windows checkout with
converted line endings still matches.

What a script file must provide, so that the runner stays free of schema knowledge:

* the first comment lines hold `-- additive: true|false` (default false: not additive) and, for
  a script that mentions `chunk_fts`, `-- rebuilds: chunk_fts|none` (STO-255);
* the first script of a database creates `schema_migrations(version, name, script_sha256,
  applied_at, app_version)` and `<kind>_meta(key, value)`. The runner writes to them after the
  script body, inside the same transaction.

Only `.sql` scripts are supported in M0 (STO-251 also allows `.py`).
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from retrellysrag import __version__
from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.timefmt import utc_now
from retrellysrag.security.files import private_dir, private_file
from retrellysrag.storage.durable import fsync_dir, fsync_file, replace_with_retry
from retrellysrag.storage.oslock import lock_for, long_path
from retrellysrag.storage.sqlite import (
    APPLICATION_ID,
    DbKind,
    DbState,
    connect,
    inspect_database,
    storage_error,
    translate,
)

log = logging.getLogger("retrellysrag.storage.migrate")

LOCK_TIMEOUT_S = 60.0  # STO-253 step 1 [CAL]
SPACE_FACTOR = 1.2  # STO-253 step 2 [CAL]

_NAME_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
_ADDITIVE_RE = re.compile(r"^--\s*additive:\s*(true|false)\s*$", re.IGNORECASE)
_REBUILDS_RE = re.compile(r"^--\s*rebuilds:\s*(chunk_fts|none)\s*$", re.IGNORECASE)
_TOUCHES_FTS_RE = re.compile(r"\bchunk_fts", re.IGNORECASE)
_IGNORED_FILES = frozenset({"__init__.py", "__pycache__"})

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


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path
    sha256: str
    additive: bool
    rebuilds_fts: bool | None  # None: the script does not touch chunk_fts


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
    if rebuilds is None and _TOUCHES_FTS_RE.search(text):
        raise _bad_script(path.name, "touches chunk_fts without a '-- rebuilds:' header")
    return Migration(
        version=int(match.group(1)),
        name=match.group(2),
        path=path,
        sha256=_script_hash(raw),
        additive=additive,
        rebuilds_fts=rebuilds,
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
        self, path: Path, cfg: ConfigSnapshot
    ) -> tuple[sqlite3.Connection, list[Notice]]:
        """A read-only connection. Never migrates, never writes (STO-252, STO-253).

        A database newer than the code opens with `STO_SCHEMA_NEWER_READONLY` when its
        `min_compatible_version` allows it, else raises `STO_SCHEMA_TOO_NEW`. A database older
        than the code opens as it is (it needs a write-open to migrate). A missing or empty file
        is not one of ours and is refused with `STO_NOT_OUR_DB`.
        """
        path = Path(path)
        highest = self._highest(self.known())
        state = inspect_database(path)
        if not state.exists or state.application_id != APPLICATION_ID[self.kind]:
            raise storage_error("STO_NOT_OUR_DB", logger=log)
        notices: list[Notice] = []
        conn = connect(path, self.kind, mode="read", cfg=cfg)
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
        self, path: Path, cfg: ConfigSnapshot, *, backup_dir: Path
    ) -> sqlite3.Connection:
        """A write connection on a database at the code's schema version (STO-250 to STO-253).

        An empty file is initialized, an older database is migrated after a copy in
        `backup_dir`, and a newer one is refused with `STO_SCHEMA_TOO_NEW` (a write needs the
        schema the code knows, STO-056).
        """
        path = Path(path)
        self.applied = []
        self.pending_rebuilds = []
        known = self.known()
        highest = self._highest(known)
        state = self._state_for_write(path, highest)
        if not self._needs_work(state, highest):
            return self._finish_open(path, cfg, known, state.user_version)

        lock_path = path.parent / "migrate.lock"
        private_file(lock_path)
        with _thread_lock(lock_path):
            lock = lock_for(lock_path)
            if not lock.acquire(LOCK_TIMEOUT_S):
                raise storage_error("STO_DB_BUSY", logger=log)
            try:
                # Another process may have migrated while this one waited (STO-253 step 1).
                state = self._state_for_write(path, highest)
                if not self._needs_work(state, highest):
                    return self._finish_open(path, cfg, known, state.user_version)
                return self._migrate(path, cfg, known, state, backup_dir)
            finally:
                lock.release()

    def _state_for_write(self, path: Path, highest: int) -> DbState:
        state = inspect_database(path)
        self._check_ours(state)
        if state.user_version > highest:
            raise make_error("STO_SCHEMA_TOO_NEW")
        return state

    def _needs_work(self, state: DbState, highest: int) -> bool:
        uninitialized = state.application_id != APPLICATION_ID[self.kind]
        return uninitialized or state.user_version < highest

    def _finish_open(
        self, path: Path, cfg: ConfigSnapshot, known: list[Migration], version: int
    ) -> sqlite3.Connection:
        conn = connect(path, self.kind, mode="write", cfg=cfg)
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
        conn = connect(path, self.kind, mode="write", cfg=cfg)
        try:
            self._verify_hashes(conn, known, from_version)
            for migration in pending:
                self._apply_script(conn, migration)
                self.applied.append(migration)
                if migration.rebuilds_fts:
                    self.pending_rebuilds.append(migration)
        except BaseException:
            conn.close()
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
            err = translate(exc)
            if err is not None:
                raise err from exc
            raise
        finally:
            conn.close()

    def _apply_script(self, conn: sqlite3.Connection, migration: Migration) -> None:
        """Run one script and its bookkeeping in one transaction (STO-253 step 4)."""
        body = migration.path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        meta = f"{self.kind}_meta"
        min_compat = (
            f"INSERT OR IGNORE INTO {meta}(key, value) VALUES "
            f"('min_compatible_version', '{migration.version}');"
            if migration.additive
            else f"INSERT OR REPLACE INTO {meta}(key, value) VALUES "
            f"('min_compatible_version', '{migration.version}');"
        )
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{body}\n;\n"
            "INSERT INTO schema_migrations"
            "(version, name, script_sha256, applied_at, app_version) VALUES "
            f"({migration.version}, {_sql_text(migration.name)}, {_sql_text(migration.sha256)}, "
            f"{_sql_text(utc_now())}, {_sql_text(__version__)});\n"
            f"INSERT OR REPLACE INTO {meta}(key, value) VALUES "
            f"('schema_version', '{migration.version}');\n"
            f"{min_compat}\n"
            f"PRAGMA user_version = {migration.version};\n"
            "COMMIT;"
        )
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            err = translate(exc, busy=False)
            if err is not None and err.code == "STO_DISK_FULL":
                raise err from exc
            raise _bad_script(migration.path.name, type(exc).__name__) from exc

    # --- the copy before migrating (STO-253 step 3 and 5) ----------------------------------

    def _backup(self, path: Path, backup_dir: Path, from_version: int) -> Path:
        """Copy the database with the SQLite backup interface to `<name>.v<from>.bak`."""
        private_dir(backup_dir)
        final = backup_dir / f"{path.name}.v{from_version}.bak"
        temp = backup_dir / f"{final.name}.tmp"
        private_file(temp)
        source = sqlite3.connect(long_path(path), isolation_level=None)
        target = sqlite3.connect(long_path(temp), isolation_level=None)
        try:
            source.backup(target)
        except sqlite3.Error as exc:
            err = translate(exc)
            if err is not None:
                raise err from exc
            raise
        finally:
            target.close()
            source.close()
        _flush_file(temp)
        replace_with_retry(temp, final)
        fsync_dir(backup_dir)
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
