"""The corpus store: one `corpus.db`, its transactions and its index epoch (spec 02).

* `SqliteCorpusStore.open` checks the directory (STO-234), then opens `corpus.db` through the
  `Migrator` (STO-250 to STO-253). A write store runs `BEGIN IMMEDIATE` transactions
  (STO-051); a read store runs one deferred transaction per query (STO-052).
* A write open also creates the corpus's `vectors/` and `evals/` through `private_dir`
  (SEC-220), so a registered corpus copied without them gets them at its first write open.
* The read path of an older database (spec 02 section 14, M1 P1 plan choice 4): before an
  ordinary read of a corpus whose `user_version` is below the code's, the store tries the
  migration without waiting for `migrate.lock`. A held lock is the retryable `STO_DB_BUSY`
  (`detail.reason = "migrating"`); a corpus file or directory that cannot be written (or a
  backup copy or journal that cannot be created, the source unchanged) is `STO_SCHEMA_TOO_NEW`;
  any other migration error is raised as it is. The registry's writability plays no part
  (STO-034). A report-only read (`migrate=False`) never migrates: an older corpus raises
  `MigrationPending` (RR-1).
* `bump_epoch` raises the index epoch inside the transaction of the change it reports
  (STO-151). A write transaction that changed a table queries can see, and did not raise the
  epoch, is rolled back with `RuntimeError("visible change without epoch raise")` (MST-123).
  The guard sees the tables a statement's text names and, through SQLite's authorizer, every
  table a trigger or a foreign-key action of the statement writes (STO-345, `_WriteWatch`).
* `wal_checkpoint` runs a passive or truncating WAL checkpoint without waiting for a reader
  (STO-231); the worker calls it after jobs, at idle and at release.
* A **lease-carrying write** (`write(lease=token)`: a claim, a checkpoint, the runner's job
  changes, every content write) first asks the verifier installed with `set_lease_verifier`
  whether this process holds the token, outside any transaction. The worker lease installs it;
  it also renews a lapsed heartbeat there (STO-198). Then, inside the `BEGIN IMMEDIATE`
  transaction, after the version check and before any other statement, it runs the **fence
  check** against `corpus_meta.lease_generation` (STO-197). A refusal rolls back, changes
  nothing, logs at warning with both generations, tells the handler installed with
  `set_lease_lost_handler` (the lease gives itself up, STO-195) and raises `LeaseLost`. A content
  write needs a lease; with no verifier installed every lease-carrying write is refused.
* Only a write that declares itself a document commit, a propagation or a swap (`exempt`) may
  run past the 1 s bound without a warning (STO-051).
* A read transaction on a store opened for writing runs with `query_only`, so it never writes.

A store belongs to one thread: the `sqlite3` connection refuses use from another.
"""

from __future__ import annotations

import errno
import logging
import math
import os
import re
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, Protocol

from retrellysrag.config.resolver import ConfigSnapshot
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, lookup, make_error
from retrellysrag.model.notices import Notice
from retrellysrag.model.records import CorpusMeta, CorpusRecord, EpochState
from retrellysrag.model.timefmt import utc_now
from retrellysrag.security.files import private_dir
from retrellysrag.storage.migrate import MigrationLockHeld, Migrator, probe_version
from retrellysrag.storage.paths import ensure_data_home
from retrellysrag.storage.sqlite import APPLICATION_ID, inspect_database, read_txn, write_txn

log = logging.getLogger("retrellysrag.storage.corpus")

__all__ = [
    "CORPUS_SUBDIRS",
    "FENCE_KEY",
    "VISIBLE_TABLES",
    "Exempt",
    "LeaseLost",
    "LeaseToken",
    "ReadTxn",
    "SqliteCorpusStore",
    "WriteTxn",
    "set_lease_lost_handler",
    "set_lease_verifier",
]

# Tables whose rows a query can see (MST-123, STO-151). A write to one needs an epoch raise.
# `corpus_settings` is not one: only the keys its caller flags as affecting queries raise the
# epoch (CFG-038), so the caller decides (M1 P1 Task 6).
VISIBLE_TABLES: frozenset[str] = frozenset(
    {
        "sources",
        "source_versions",
        "extracted_texts",
        "chunks",
        "chunk_placements",
        "chunk_regions",
        "derived_artifacts",
        "derivation_links",
        # The cell grid citations and table chunks are read from (ING-140): the document
        # commit (`document`) and propagation (`propagation`) write them.
        "tables",
        "table_cells",
        # Keyword search reads them (STO-093, STO-094): the document commit (`document`), an
        # artifact turning valid or not (`artifact`), propagation, the keyword swap (`index`)
        # and orphan collection (`orphans`) write them.
        "chunk_fts",
        "chunk_trgm",
        # `state`, `file_name` and `file_generation` decide which vectors dense search reads:
        # a space created, activated or deleted (`space`), a generation swap (`generation`).
        "embedding_spaces",
        # Dense search and the delta read them (STO-120): embedding batches (`embeddings`),
        # orphaning in propagation (`propagation`), orphan collection (`orphans`).
        "embeddings",
    }
)

# Directories of a corpus that a write open creates when missing (SEC-220, spec 02 section 2).
CORPUS_SUBDIRS: tuple[str, ...] = ("vectors", "evals")

_UPGRADING_MESSAGE = "The corpus is being upgraded by another process; retry shortly."
_READ_ONLY_ERRNOS = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})
_SQLITE_READONLY = 8
_SQLITE_CANTOPEN = 14

WRITE_BOUND_S = 1.0  # STO-051 [CAL]

FENCE_KEY = "lease_generation"  # the `corpus_meta` row of the corpus fence (STO-197)
_FENCE_SQL = "SELECT 1 FROM corpus_meta WHERE key = ? AND CAST(value AS INTEGER) = ?"
_STORED_SQL = "SELECT value FROM corpus_meta WHERE key = ?"

Exempt = Literal["document", "propagation", "swap"]
"""The writes STO-051 lets run past the bound: the document commit, change propagation, and
the swaps of STO-113 and STO-283."""
_EXEMPT: frozenset[str] = frozenset({"document", "propagation", "swap"})

_WRITTEN_TABLE = re.compile(
    r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)"
    r"\s+(?:main\s*\.\s*)?[\"`\[]?(\w+)",
    re.IGNORECASE,
)


class LeaseLost(Exception):
    """A lease-carrying write was refused: this process does not hold the corpus's current
    lease (STO-195, STO-197). Internal to storage: never a catalogue code or a tool result."""


class LeaseToken(Protocol):
    """What a held lease shows (STO-193). Task 17's token satisfies this structurally."""

    @property
    def corpus_uid(self) -> str: ...

    @property
    def holder_id(self) -> str: ...

    @property
    def generation(self) -> int: ...


LeaseVerifier = Callable[[LeaseToken], bool]
LeaseLostHandler = Callable[[LeaseToken], None]

_lease_verifier: LeaseVerifier | None = None
_lease_lost_handler: LeaseLostHandler | None = None


def set_lease_verifier(verifier: LeaseVerifier | None) -> None:
    """Install the function that says whether a `LeaseToken` is still the held lease.

    Task 17 (the worker lease) calls this once at import with a verifier that checks the token
    against its own state (the held OS lock and the registry row's holder and generation).
    `None` removes it, after which every content write is refused.
    """
    global _lease_verifier
    _lease_verifier = verifier


def set_lease_lost_handler(handler: LeaseLostHandler | None) -> None:
    """Install the function told of a `LeaseLost` of a lease-carrying write, after its
    transaction rolled back. The worker lease installs one that gives the lease up (STO-195):
    it stops the heartbeat, runs the Release registry update and frees `worker.lock`."""
    global _lease_lost_handler
    _lease_lost_handler = handler


def _tell_lost(lease: LeaseToken) -> None:
    handler = _lease_lost_handler
    if handler is not None:
        handler(lease)


def _migrate_before_read(
    migrator: Migrator,
    db_path: Path,
    snapshot: ConfigSnapshot,
    backup_dir: Path,
    expected: int,
    corpus_uid: str,
) -> None:
    """The read path of an older corpus (spec 02 section 14, choice 4).

    Runs before every ordinary read open, so a corpus put back at an older version (a restore)
    is migrated again: there is no once-per-process memo (SR-12). Error classes:

    * The file or directory not writable: fail (this corpus), `STO_SCHEMA_TOO_NEW`.
    * The backup copy or the journal cannot be created for lack of permission, the source's
      version unchanged: fail (this corpus), `STO_SCHEMA_TOO_NEW`, one warning naming the cause.
    * `MigrationLockHeld` (the lock or the mutex held): retry, `STO_DB_BUSY` with
      `detail.reason = "migrating"`, at once.
    * `STO_MIGRATION_NO_SPACE`: retry after freeing space, raised as is.
    * `STO_MIGRATION_FAILED`, `STO_DB_CORRUPT` and anything else: halt, raised as is.

    The version probe: `STO_NOT_OUR_DB` (a missing or foreign file) falls through to the read
    open, which reports it as it always has (STO-250). Every other probe error is raised with
    its own code, never taken for "nothing to migrate": `STO_DB_BUSY` (retry; after STO-341's
    budget its `detail.reason` is `open_failed`), `STO_DB_CORRUPT` (halt) (reviews R1-F1,
    R2-F1).
    """
    try:
        app_id, found = probe_version(db_path)
    except RagError as exc:
        if exc.code != "STO_NOT_OUR_DB":
            raise
        return
    if app_id != APPLICATION_ID["corpus"] or found >= expected:
        return  # current, or newer (STO-252 decides)
    if not (os.access(db_path, os.W_OK) and os.access(db_path.parent, os.W_OK)):
        log.info(
            "older corpus cannot be migrated, read refused: corpus_uid=%s version=%d expected=%d",
            corpus_uid,
            found,
            expected,
        )
        raise make_error("STO_SCHEMA_TOO_NEW")
    log.info(
        "migrating an older corpus before a read: corpus_uid=%s from=%d to=%d",
        corpus_uid,
        found,
        expected,
    )
    try:
        migrator.open_for_write(db_path, snapshot, backup_dir=backup_dir, wait=False).close()
    except MigrationLockHeld:
        log.info("read refused while the corpus is being upgraded: corpus_uid=%s", corpus_uid)
        definition = lookup("STO_DB_BUSY")
        raise RagError(
            definition.code,
            _UPGRADING_MESSAGE,
            definition.retryable,
            definition.hint,
            {"reason": "migrating"},
        ) from None
    except (RagError, sqlite3.Error, OSError) as exc:
        cause = _read_only_cause(exc)
        if cause is None or not _version_unchanged(db_path, found):
            raise
        log.warning(
            "older corpus cannot be migrated (%s), read refused: corpus_uid=%s",
            type(cause).__name__,
            corpus_uid,
        )
        raise make_error("STO_SCHEMA_TOO_NEW") from exc


def _read_only_cause(exc: BaseException) -> BaseException | None:
    """The permission or read-only error behind a failed read-path migration, or None.

    A `RagError` counts as `STO_DB_READONLY` (a script's write refused as read-only, STO-288)
    or as `STO_MIGRATION_FAILED` wrapping such an error (the backup copy's failure); every
    other code (no space, corruption, busy) is not a permission matter.
    """
    seen: set[int] = set()
    pending: list[BaseException] = [exc]
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, RagError):
            if current.code == "STO_DB_READONLY":
                return current
            if current.code != "STO_MIGRATION_FAILED":
                return None
        elif isinstance(current, PermissionError):
            return current
        elif isinstance(current, sqlite3.Error):
            code = getattr(current, "sqlite_errorcode", None)
            text = str(current).lower()
            if (code is not None and int(code) & 0xFF in (_SQLITE_READONLY, _SQLITE_CANTOPEN)) or (
                "readonly" in text or "read-only" in text or "unable to open database" in text
            ):
                return current
        elif isinstance(current, OSError) and current.errno in _READ_ONLY_ERRNOS:
            return current
        for linked in (current.__cause__, current.__context__):
            if linked is not None:
                pending.append(linked)
    return None


def _version_unchanged(db_path: Path, found: int) -> bool:
    try:
        return inspect_database(db_path).user_version == found
    except (RagError, sqlite3.Error, OSError):
        return False


def _written_tables(sql: str) -> set[str]:
    return {name.lower() for name in _WRITTEN_TABLE.findall(sql)}


# The suffixes of FTS5's shadow tables. The authorizer reports writes to them when an FTS5
# table changes (STO-345).
_FTS5_SUFFIXES: tuple[str, ...] = ("_data", "_idx", "_content", "_docsize", "_config")
_WRITE_ACTIONS: frozenset[int] = frozenset(
    {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}
)
_REACH_ENTRIES_MAX = 4096  # [CAL] statement texts remembered per connection


def _virtual_table(name: str) -> str:
    """The table a written table name stands for: an FTS5 shadow table maps to its virtual
    table by removing exactly one of FTS5's suffixes (never by prefix), so `chunk_fts_new_data`
    is `chunk_fts_new`, not `chunk_fts`; any other name is itself."""
    for suffix in _FTS5_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            return name[: -len(suffix)]
    return name


class _WriteWatch:
    """The tables each statement of a write connection may write, triggers and foreign-key
    actions included (STO-345).

    SQLite's authorizer reports, when a statement is prepared, an insert, update or delete for
    its own table, for every table a trigger body writes and for the child table of a
    foreign-key action. A statement served from the statement cache is not prepared again and
    reports nothing, so the tables found for a text are kept per text; installing the
    authorizer again expires every prepared statement, so a text not seen before (or forgotten)
    is prepared again and reports. A schema change makes SQLite prepare again too.

    A report is merged into the text's entry, never replaces it (R7-F1): while a cached
    statement runs, SQLite may prepare other statements on the connection, and the authorizer
    then reports only those. FTS5 does this, preparing its shadow-table statements the first
    time it needs each one, so such a report is partial. A table found once stays in the
    entry; a trigger dropped by a later schema change therefore stays too, which can only
    over-report. The callback never denies; an exception inside it marks the statement as
    reaching every visible table, so a failure can only over-report.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._seen: set[str] = set()
        self._reached: dict[str, frozenset[str]] = {}
        conn.set_authorizer(self._authorize)

    def _authorize(
        self,
        action: int,
        arg1: str | None,
        arg2: str | None,
        db_name: str | None,
        source: str | None,
    ) -> int:
        try:
            if action in _WRITE_ACTIONS and arg1:
                name = arg1.lower()
                self._seen.add(name)
                self._seen.add(_virtual_table(name))
        except BaseException:  # noqa: BLE001 - never deny; over-report instead
            self._seen.update(VISIBLE_TABLES)
        return sqlite3.SQLITE_OK

    def before(self, sql: str) -> None:
        """Called before `sql` runs in a write transaction."""
        if sql not in self._reached:
            self._conn.set_authorizer(self._authorize)  # expires cached statements
        self._seen = set()

    def after(self, sql: str) -> frozenset[str]:
        """Called after `sql` ran; returns the tables found for it by the authorizer."""
        seen = frozenset(self._seen)
        stored = self._reached.get(sql)
        if stored is None:
            if len(self._reached) >= _REACH_ENTRIES_MAX:
                # A forgotten text counts as not seen, so its next run re-installs the
                # authorizer and reports again.
                self._reached.clear()
            self._reached[sql] = seen
        elif not seen <= stored:
            self._reached[sql] = stored | seen  # merged: a report may be partial (R7-F1)
        return self._reached[sql]

    def reach(self, sql: str) -> frozenset[str]:
        """The tables `sql` may write: those its text names and those the authorizer found."""
        return frozenset(_written_tables(sql)) | self._reached.get(sql, frozenset())


class ReadTxn:
    """The statements of one read transaction. Internal to `storage`."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        """Run one statement and return the number of rows it changed (-1 for a SELECT)."""
        cursor = self._conn.execute(sql, params)
        cursor.fetchall()
        return cursor.rowcount

    def query(self, sql: str, params: Sequence[object] = ()) -> list[tuple]:
        return [tuple(row) for row in self._conn.execute(sql, params).fetchall()]


class WriteTxn(ReadTxn):
    """The statements of one write transaction. Internal to `storage`.

    It remembers whether a statement changed a query-visible table, and the epoch the
    transaction raised, so the store can refuse a commit that did the first without the second.
    """

    def __init__(self, conn: sqlite3.Connection, watch: _WriteWatch | None = None) -> None:
        super().__init__(conn)
        self._watch = watch
        self.visible_change = False
        self.epoch: int | None = None
        self.reason: str | None = None

    def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        if self._watch is not None:
            self._watch.before(sql)
        before = self._conn.total_changes
        rowcount = super().execute(sql, params)
        self._note(sql, self._conn.total_changes - before, max(rowcount, 0))
        return rowcount

    def query(self, sql: str, params: Sequence[object] = ()) -> list[tuple]:
        # `UPDATE ... RETURNING` goes through here too; its own rows are the rows it returns.
        if self._watch is not None:
            self._watch.before(sql)
        before = self._conn.total_changes
        rows = super().query(sql, params)
        self._note(sql, self._conn.total_changes - before, len(rows))
        return rows

    def _note(self, sql: str, changed: int, own: int) -> None:
        """Mark a visible change (MST-123, STO-345): (a) a visible table the text names, and
        the statement changed rows; or (b) a visible table only a trigger or a foreign-key
        action reaches, and more rows changed than the statement's own. Rule (b) is
        conservative: any trigger or action that changed a row counts."""
        tables = _written_tables(sql)
        if tables & VISIBLE_TABLES and changed > 0:
            self.visible_change = True
            return
        if self._watch is None:
            return
        reached = self._watch.after(sql) - tables
        if reached & VISIBLE_TABLES and changed > own:
            self.visible_change = True


class SqliteCorpusStore:
    """`CorpusStore` over one `corpus.db` (spec 02 section 18)."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        record: CorpusRecord,
        mode: Literal["read", "write"],
        cfg: ConfigService,
        expected_version: int,
        notices: list[Notice],
    ) -> None:
        self._conn: sqlite3.Connection | None = conn
        self.record = record
        self.mode = mode
        self._cfg = cfg
        self._expected = expected_version
        self.notices = notices
        self._uid = record.corpus_uid
        # The write connection's guard; installed after the migrator's statements (STO-345).
        self._watch: _WriteWatch | None = _WriteWatch(conn) if mode == "write" else None

    # --- opening and closing ---------------------------------------------------------------

    @classmethod
    def open(
        cls,
        record: CorpusRecord,
        mode: Literal["read", "write"],
        cfg: ConfigService,
        *,
        migrate: bool = True,
    ) -> SqliteCorpusStore:
        """Open the corpus at `record.path`. Raises `FileNotFoundError` when the directory is
        gone (the registry marks such a corpus `missing`, STO-016).

        Write mode always migrates (STO-253) and ignores `migrate`. Read mode with
        `migrate=True` (an ordinary read) migrates an older corpus first, without waiting (spec
        02 section 14); with `migrate=False` (a report-only read: `status`, the session-start
        hook, `doctor` without `--apply`) it raises `MigrationPending` for an older corpus and
        takes no lock and writes nothing.
        """
        snapshot = cfg.snapshot()
        if not record.path.is_dir():
            raise FileNotFoundError("the corpus directory does not exist")
        check = ensure_data_home(
            record.path, allow_unsafe=bool(snapshot.get("data.allow_unsafe_paths"))
        )
        migrator = Migrator("corpus")
        known = migrator.known()
        expected = known[-1].version if known else 0
        db_path = record.path / "corpus.db"
        backup_dir = record.path / "migrations-backup"
        notices = list(check.notices)
        if mode == "write":
            for name in CORPUS_SUBDIRS:
                private_dir(record.path / name)
            conn = migrator.open_for_write(db_path, snapshot, backup_dir=backup_dir)
        else:
            if migrate:
                _migrate_before_read(
                    migrator, db_path, snapshot, backup_dir, expected, record.corpus_uid
                )
            conn, more = migrator.open_for_read(db_path, snapshot, migrate=migrate)
            notices.extend(more)
        return cls(conn, record, mode, cfg, expected, notices)

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            conn.close()

    def __enter__(self) -> SqliteCorpusStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("the corpus store is closed")
        return self._conn

    def wal_checkpoint(self, mode: Literal["PASSIVE", "TRUNCATE"]) -> bool:
        """Run `wal_checkpoint(mode)` on the store's connection without waiting for a reader
        (`busy_timeout` 0 around it; STO-231, R-54). True only when it completed: SQLite
        reports it not blocked and every frame in the WAL copied (`log` equals `checkpointed`;
        a PASSIVE checkpoint is never "blocked" but stops at a reader's snapshot, R7-N2). False
        when a reader or a writer blocked it or left frames behind (retry at the next tick),
        when SQLite refused, or inside a transaction."""
        if mode not in ("PASSIVE", "TRUNCATE"):
            raise ValueError("mode is 'PASSIVE' or 'TRUNCATE'")
        conn = self._connection()
        if conn.in_transaction:
            return False
        try:
            old = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
            conn.execute("PRAGMA busy_timeout = 0").fetchall()
        except sqlite3.Error:
            return False
        try:
            busy, frames, copied = (
                int(v) for v in conn.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
            )
        except sqlite3.Error:
            return False
        finally:
            conn.execute(f"PRAGMA busy_timeout = {old}").fetchall()
        return busy == 0 and frames == copied

    # --- transactions ----------------------------------------------------------------------

    @contextmanager
    def read(self, *, query_id: str | None = None) -> Iterator[ReadTxn]:
        """One read transaction: every statement sees one snapshot (STO-052). On a store opened
        for writing the connection is `query_only` for the transaction, so a statement that
        writes fails at once and the transaction is never upgraded to a write (STO-051)."""
        bound = float(self._cfg.snapshot().get("data.sqlite.read_txn_max_s"))  # type: ignore[arg-type]
        conn = self._connection()
        guard = self.mode == "write"
        if guard:
            conn.execute("PRAGMA query_only = ON").fetchall()
        try:
            with read_txn(conn, query_id=query_id, bound_s=bound):
                yield ReadTxn(conn)
        finally:
            if guard:
                conn.execute("PRAGMA query_only = OFF").fetchall()

    @contextmanager
    def write(
        self,
        *,
        name: str,
        lease: LeaseToken | None = None,
        content: bool = False,
        exempt: Exempt | None = None,
    ) -> Iterator[WriteTxn]:
        """One write transaction (STO-051).

        With `lease` it is a lease-carrying write: the lease check runs first, outside the
        transaction, and the fence check runs first inside it (STO-197, STO-198). A content
        write needs a lease (STO-053). `exempt` declares a document commit, a propagation or a
        swap, the only writes allowed past the bound (STO-051). The transaction commits only if
        the body returns; a visible change without `bump_epoch` rolls it back with
        `RuntimeError` (MST-123, STO-151).
        """
        if self.mode != "write":
            raise RuntimeError("the corpus store was opened for reading")
        if exempt is not None and exempt not in _EXEMPT:
            raise ValueError("exempt is 'document', 'propagation' or 'swap'")
        conn = self._connection()
        if content and lease is None:
            raise LeaseLost("a content write needs a held lease")
        bound = math.inf if exempt is not None else WRITE_BOUND_S
        try:
            if lease is not None:
                self._verify_lease(lease)
            with write_txn(
                conn,
                name=name,
                bound_s=bound,
                expected_version=self._expected,
                corpus_id=self.record.corpus_id,
            ):
                txn = WriteTxn(conn, self._watch)
                if lease is not None:
                    self._fence(conn, lease, name)
                yield txn
                if txn.visible_change and txn.epoch is None:
                    raise RuntimeError("visible change without epoch raise")
        except LeaseLost:
            if lease is not None:
                _tell_lost(lease)
            raise

    def fence_check(self, lease: LeaseToken) -> None:
        """The lease check (STO-198) and the fence check (STO-197) outside any write
        transaction, for work outside the database that a holder must not start once a
        successor holds the corpus (an originals purge, STO-143). It narrows the window; the
        fenced write transaction that follows still decides."""
        conn = self._connection()
        try:
            self._verify_lease(lease)
            with read_txn(conn, bound_s=WRITE_BOUND_S):
                self._fence(conn, lease, "fence_check")
        except LeaseLost:
            _tell_lost(lease)
            raise

    def _fence(self, conn: sqlite3.Connection, lease: LeaseToken, name: str) -> None:
        """STO-197: the stored lease generation must be the write's, else `LeaseLost`."""
        generation = int(lease.generation)
        if conn.execute(_FENCE_SQL, (FENCE_KEY, generation)).fetchone() is not None:
            return
        row = conn.execute(_STORED_SQL, (FENCE_KEY,)).fetchone()
        log.warning(
            "fenced write refused: corpus_uid=%s write=%s generation=%d stored=%s",
            self._uid,
            name,
            generation,
            "none" if row is None else row[0],
        )
        raise LeaseLost("the corpus fence holds another generation")

    @staticmethod
    def _verify_lease(lease: LeaseToken | None) -> None:
        """Ask the installed verifier whether this process holds `lease` (STO-053, STO-198).
        Runs outside any write transaction; the verifier may renew a lapsed heartbeat."""
        verifier = _lease_verifier
        if lease is None:
            raise LeaseLost("a content write needs a held lease")
        if verifier is None or not verifier(lease):
            raise LeaseLost("the lease is not held")

    # --- meta and epoch --------------------------------------------------------------------

    def meta(self) -> CorpusMeta:
        rows = dict(self._connection().execute("SELECT key, value FROM corpus_meta").fetchall())
        return CorpusMeta(
            corpus_uid=str(rows["corpus_uid"]),
            corpus_id=str(rows["corpus_id"]),
            schema_version=int(rows["schema_version"]),
            min_compatible_version=int(rows["min_compatible_version"]),
            created_at=str(rows["created_at"]),
        )

    def epoch(self, txn: ReadTxn | WriteTxn | None = None) -> EpochState:
        """The `index_epoch` row. Inside a transaction it is that transaction's snapshot
        (STO-152); without one it is a single read of the latest committed state."""
        sql = (
            "SELECT epoch, changed_at, last_reason, graph_generation FROM index_epoch WHERE id = 1"
        )
        if txn is not None:
            row = txn.query(sql)[0]
        else:
            row = tuple(self._connection().execute(sql).fetchone())
        return EpochState(int(row[0]), str(row[1]), str(row[2]), int(row[3]))

    def bump_epoch(self, txn: WriteTxn, reason: str) -> int:
        """Raise the epoch inside `txn`. The second call in one transaction returns the same
        number and keeps the first reason (STO-151)."""
        if not isinstance(txn, WriteTxn):
            raise TypeError("bump_epoch needs the transaction of a write()")
        if txn.epoch is not None:
            return txn.epoch
        rows = txn.query(
            "UPDATE index_epoch SET epoch = epoch + 1, changed_at = ?, last_reason = ?"
            " WHERE id = 1 RETURNING epoch",
            (utc_now(), reason),
        )
        txn.epoch, txn.reason = int(rows[0][0]), reason
        log.debug("epoch raised: corpus_uid=%s epoch=%d reason=%s", self._uid, txn.epoch, reason)
        return txn.epoch

    def set_epoch_above(self, txn: WriteTxn, old_epoch: int) -> int:
        """Restore and import (STO-150): the epoch becomes `max(current, old_epoch) + 1`, with
        reason `restore`. Spec 13 passes the epoch the corpus held on this machine."""
        if not isinstance(txn, WriteTxn):
            raise TypeError("set_epoch_above needs the transaction of a write()")
        if txn.epoch is not None:
            current = txn.epoch
            target = max(current, old_epoch + 1)
            if target != current:
                txn.execute("UPDATE index_epoch SET epoch = ? WHERE id = 1", (target,))
                txn.epoch = target
            return txn.epoch
        current = self.epoch(txn).epoch
        rows = txn.query(
            "UPDATE index_epoch SET epoch = ?, changed_at = ?, last_reason = 'restore'"
            " WHERE id = 1 RETURNING epoch",
            (max(current, old_epoch) + 1, utc_now()),
        )
        txn.epoch, txn.reason = int(rows[0][0]), "restore"
        log.debug("epoch raised: corpus_uid=%s epoch=%d reason=restore", self._uid, txn.epoch)
        return txn.epoch
