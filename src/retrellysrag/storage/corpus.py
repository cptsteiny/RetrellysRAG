"""The corpus store: one `corpus.db`, its transactions and its index epoch (spec 02).

* `SqliteCorpusStore.open` checks the directory (STO-234), then opens `corpus.db` through the
  `Migrator` (STO-250 to STO-253). A write store runs `BEGIN IMMEDIATE` transactions
  (STO-051); a read store runs one deferred transaction per query (STO-052).
* `bump_epoch` raises the index epoch inside the transaction of the change it reports
  (STO-151). A write transaction that changed a table queries can see, and did not raise the
  epoch, is rolled back with `RuntimeError("visible change without epoch raise")` (MST-123).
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

import logging
import math
import re
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Literal, Protocol

from retrellysrag.config.service import ConfigService
from retrellysrag.model.notices import Notice
from retrellysrag.model.records import CorpusMeta, CorpusRecord, EpochState
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.paths import ensure_data_home
from retrellysrag.storage.sqlite import read_txn, write_txn

log = logging.getLogger("retrellysrag.storage.corpus")

__all__ = [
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
    }
)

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


def _written_tables(sql: str) -> set[str]:
    return {name.lower() for name in _WRITTEN_TABLE.findall(sql)}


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

    def __init__(self, conn: sqlite3.Connection) -> None:
        super().__init__(conn)
        self.visible_change = False
        self.epoch: int | None = None
        self.reason: str | None = None

    def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        tables = _written_tables(sql)
        before = self._conn.total_changes
        rowcount = super().execute(sql, params)
        if tables & VISIBLE_TABLES and self._conn.total_changes != before:
            self.visible_change = True
        return rowcount

    def query(self, sql: str, params: Sequence[object] = ()) -> list[tuple]:
        tables = _written_tables(sql)  # `UPDATE ... RETURNING` goes through here too
        before = self._conn.total_changes
        rows = super().query(sql, params)
        if tables & VISIBLE_TABLES and self._conn.total_changes != before:
            self.visible_change = True
        return rows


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

    # --- opening and closing ---------------------------------------------------------------

    @classmethod
    def open(
        cls, record: CorpusRecord, mode: Literal["read", "write"], cfg: ConfigService
    ) -> SqliteCorpusStore:
        """Open the corpus at `record.path`. Raises `FileNotFoundError` when the directory is
        gone (the registry marks such a corpus `missing`, STO-016)."""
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
        notices = list(check.notices)
        if mode == "write":
            conn = migrator.open_for_write(
                db_path, snapshot, backup_dir=record.path / "migrations-backup"
            )
        else:
            conn, more = migrator.open_for_read(db_path, snapshot)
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
            with write_txn(conn, name=name, bound_s=bound, expected_version=self._expected):
                txn = WriteTxn(conn)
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
