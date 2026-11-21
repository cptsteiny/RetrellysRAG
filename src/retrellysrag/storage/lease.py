"""The worker lease: one holder per corpus, an OS lock plus a heartbeat row (spec 02 section 12).

* `try_acquire` follows the six steps of the acquire procedure (STO-190). The OS lock
  (`worker.lock`, only ever touched through `OsLock`, STO-193) shows at once that a holder
  exited. The `worker_leases` row carries identity and the heartbeat that shows a stalled one.
* A stalled holder is fenced by the generation, not killed (STO-162, STO-195). The generation
  only grows; a row is never deleted here (STO-196).
* `WorkerLease` installs the verifier of `corpus.py` (`set_lease_verifier`): a content write
  passes only for a token this process holds, at its generation, whose heartbeat has not found
  the lease taken (STO-053). When the last look at the registry row is old, the verifier looks
  again before it answers.

One `WorkerLease` belongs to one process (it owns the `holder_id`); many threads may call it.
The `data.worker.*` values are read once at construction (`takes_effect` is `restart`).
The heartbeat thread opens its own short registry connection for every beat; it never touches
a corpus store or queue, which belong to the thread that opened them.

Logging follows STO-289: info for acquired, released, taken over and yielded; warning for a lost
lease. A line holds the corpus uid, the holder id and generations, never a path.
"""

from __future__ import annotations

import logging
import os
import socket
import sqlite3
import threading
import time
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import psutil

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import new_id
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text, utc_now
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import LeaseToken
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import OsLock, lock_for
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.sqlite import connect, read_txn, storage_error, write_txn

log = logging.getLogger("retrellysrag.storage.lease")

__all__ = ["AcquireResult", "LeaseLost", "LeaseStatus", "LeaseToken", "WorkerLease"]

WRITE_BOUND_S = 0.1  # STO-030 [CAL]
READ_BOUND_S = 2.0
RECHECK_AFTER_S = 0.5  # [CAL] the verifier trusts its last look at the row this long
JOIN_TIMEOUT_S = 5.0
HolderKind = Literal["server", "worker"]
_SELECT_ROW = (
    "SELECT holder_id, generation, heartbeat_at, holds_os_lock, yield_requested"
    " FROM worker_leases WHERE corpus_uid = ?"
)


@dataclass(frozen=True)
class AcquireResult:
    """`held`: this process already holds it. `acquired`: it does now. `held_elsewhere`: no."""

    state: Literal["held", "acquired", "held_elsewhere"]
    token: LeaseToken | None


@dataclass(frozen=True)
class LeaseStatus:
    """What storage shows of a corpus's lease (STO-194). `notices` holds `STO_NO_WORKER` when
    there is no row, no holder or a lapsed heartbeat."""

    corpus_uid: str
    holder_id: str | None
    generation: int
    heartbeat_age_s: float | None
    notices: tuple[Notice, ...]


@dataclass(frozen=True)
class _Row:
    holder_id: str | None
    generation: int
    heartbeat_at: str | None
    holds_os_lock: bool
    yield_requested: bool


def _row(values: tuple | None) -> _Row | None:
    if values is None:
        return None
    holder, generation, beat, holds, yield_flag = values
    return _Row(holder, int(generation), beat, bool(holds), bool(yield_flag))


@dataclass
class _Held:
    """A lease this process holds."""

    token: LeaseToken
    lock: OsLock
    holds_os_lock: bool
    stop: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    last_confirmed: float = field(default_factory=time.monotonic)
    yield_flag: bool = False
    lost: bool = False


_instances: weakref.WeakSet[WorkerLease] = weakref.WeakSet()


def _verify_any(token: object) -> bool:
    """The verifier installed in `corpus.py`: true if a `WorkerLease` of this process holds it."""
    return any(lease._verify(token) for lease in list(_instances))


class WorkerLease:
    """The worker lease of one process (`WorkerLease` Protocol of spec 02 section 18)."""

    def __init__(
        self, registry: SqliteRegistry, cfg: ConfigService, *, holder_kind: HolderKind
    ) -> None:
        if holder_kind not in ("server", "worker"):
            raise ValueError("holder_kind must be 'server' or 'worker'")
        self._registry = registry
        self._cfg = cfg
        self._kind: HolderKind = holder_kind
        snapshot = cfg.snapshot()
        self.heartbeat_s = max(float(snapshot.get("data.worker.heartbeat_s")), 0.01)  # type: ignore[arg-type]
        self.lapse_s = float(snapshot.get("data.worker.lapse_s"))  # type: ignore[arg-type]
        self.election_poll_s = float(snapshot.get("data.worker.election_poll_s"))  # type: ignore[arg-type]
        known = Migrator("registry").known()
        self._expected = known[-1].version if known else 0
        self._db = registry.data_home / "registry.db"
        self.holder_id: str = new_id("wk")
        self.on_acquire: list[Callable[[LeaseToken], None]] = []
        """Step 6 hooks, called in order with the new token: `requeue_orphaned`, `collect_tmp`,
        the first checkpoint. A hook that raises gives the lease back and re-raises."""
        self.on_release: list[Callable[[LeaseToken], None]] = []
        """Called with the token before it is released, while it is still valid: the holder sets
        its `running` jobs `queued` and truncates the WAL here (spec 02 'Release')."""
        self._host = socket.gethostname()
        self._pid = os.getpid()
        started = psutil.Process().create_time()
        self._started_at = to_utc_text(datetime.fromtimestamp(started, UTC))
        self._mutex = threading.RLock()
        self._flag_lock = threading.Lock()
        self._held: dict[str, _Held] = {}
        self._lost: set[tuple[str, int]] = set()
        _instances.add(self)
        set_lease_verifier(_verify_any)

    # --- registry access -------------------------------------------------------------------

    @contextmanager
    def _write(self, name: str) -> Iterator[sqlite3.Connection]:
        if self._registry.readonly():
            raise storage_error("STO_REGISTRY_READONLY", logger=log)
        conn = connect(self._db, "registry", mode="write", cfg=self._cfg.snapshot())
        try:
            with write_txn(conn, name=name, bound_s=WRITE_BOUND_S, expected_version=self._expected):
                yield conn
        finally:
            conn.close()

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self._db, "registry", mode="read", cfg=self._cfg.snapshot())
        try:
            with read_txn(conn, bound_s=READ_BOUND_S):
                yield conn
        finally:
            conn.close()

    def _read_row(self, corpus_uid: str) -> _Row | None:
        with self._read() as conn:
            return _row(conn.execute(_SELECT_ROW, (corpus_uid,)).fetchone())

    def _lapsed(self, beat: str | None) -> bool:
        if beat is None:
            return True
        age = (datetime.now(UTC) - parse_utc_text(beat)).total_seconds()
        return age > self.lapse_s

    def _max_job_generation(self, corpus_uid: str) -> int:
        record = self._registry.get_corpus(corpus_uid)
        with SqliteCorpusStore.open(record, "read", self._cfg) as store, store.read() as txn:
            return int(txn.query("SELECT COALESCE(MAX(lease_generation), 0) FROM jobs")[0][0])

    # --- acquire ---------------------------------------------------------------------------

    def try_acquire(self, corpus_uid: str, *, request_yield: bool = False) -> AcquireResult:
        """Steps 1 to 6 of spec 02 section 12. Never waits for another holder."""
        with self._mutex:
            held = self._held.get(corpus_uid)
            if held is not None:
                if not held.lost:
                    return AcquireResult("held", held.token)  # step 1
                self._drop(corpus_uid, held)
            taken = self._take(corpus_uid, request_yield)
            if taken is None:
                return AcquireResult("held_elsewhere", None)
            token, lock, holds_os_lock, old_generation = taken
            held = _Held(token, lock, holds_os_lock)
            self._held[corpus_uid] = held
            held.thread = threading.Thread(
                target=self._heartbeat_loop,
                args=(held,),
                name=f"lease-heartbeat-{corpus_uid}",
                daemon=True,
            )
            held.thread.start()
            if old_generation is None:
                log.info(
                    "lease acquired: corpus_uid=%s holder_id=%s generation=%d",
                    corpus_uid,
                    token.holder_id,
                    token.generation,
                )
            else:
                log.info(
                    "lease taken over: corpus_uid=%s holder_id=%s old_generation=%d generation=%d",
                    corpus_uid,
                    token.holder_id,
                    old_generation,
                    token.generation,
                )
            try:
                for hook in list(self.on_acquire):  # step 6
                    hook(token)
            except BaseException:
                self._release_held(held, hooks=False, yielded=False)
                raise
            return AcquireResult("acquired", token)

    def _take(
        self, corpus_uid: str, request_yield: bool
    ) -> tuple[LeaseToken, OsLock, bool, int | None] | None:
        """Steps 2 to 5. Returns the token, the lock, whether this process holds the OS lock and
        the generation taken over from (None when the row had no holder), or None."""
        lock = lock_for(self._registry.corpus_dir(corpus_uid) / "worker.lock")
        if lock.try_acquire():  # step 2
            try:
                outcome = self._take_with_lock(corpus_uid)  # step 3
            except BaseException:
                lock.release()
                raise
            if outcome is None:
                lock.release()
                return None
            generation, old = outcome
            return LeaseToken(corpus_uid, self.holder_id, generation), lock, True, old
        row = self._read_row(corpus_uid)  # step 4
        if row is not None and row.holder_id is not None and self._lapsed(row.heartbeat_at):
            outcome = self._take_lapsed(corpus_uid)  # step 5
            if outcome is not None:
                generation, old = outcome
                return LeaseToken(corpus_uid, self.holder_id, generation), lock, False, old
        if request_yield:
            self.request_yield(corpus_uid)
        return None

    def _write_holder(
        self,
        conn: sqlite3.Connection,
        corpus_uid: str,
        generation: int,
        holds: int,
        *,
        insert: bool,
    ) -> None:
        now = utc_now()
        values = (
            self.holder_id,
            self._pid,
            self._host,
            self._started_at,
            self._kind,
            generation,
            now,
            now,
            holds,
        )
        if insert:
            conn.execute(
                "INSERT INTO worker_leases (holder_id, pid, host, process_started_at,"
                " holder_kind, generation, acquired_at, heartbeat_at, holds_os_lock,"
                " yield_requested, corpus_uid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (*values, corpus_uid),
            )
        else:
            conn.execute(
                "UPDATE worker_leases SET holder_id = ?, pid = ?, host = ?,"
                " process_started_at = ?, holder_kind = ?, generation = ?, acquired_at = ?,"
                " heartbeat_at = ?, holds_os_lock = ?, yield_requested = 0 WHERE corpus_uid = ?",
                (*values, corpus_uid),
            )

    def _take_with_lock(self, corpus_uid: str) -> tuple[int, int | None] | None:
        """Step 3: this process holds the OS lock. Returns (new generation, old generation of a
        holder that was replaced or None), or None when a fresh holder without the lock exists."""
        jobs_max = (
            self._max_job_generation(corpus_uid) if self._read_row(corpus_uid) is None else None
        )
        with self._write("lease.acquire") as conn:
            row = _row(conn.execute(_SELECT_ROW, (corpus_uid,)).fetchone())
            if row is None:
                if jobs_max is None:  # the row went away since the look above
                    jobs_max = self._max_job_generation(corpus_uid)
                self._write_holder(conn, corpus_uid, 1 + jobs_max, 1, insert=True)
                return 1 + jobs_max, None
            free = row.holder_id is None or row.holds_os_lock or self._lapsed(row.heartbeat_at)
            if not free:
                return None  # a holder that took over from a stalled one: fresh, no lock
            self._write_holder(conn, corpus_uid, row.generation + 1, 1, insert=False)
            old = None if row.holder_id is None else row.generation
            return row.generation + 1, old

    def _take_lapsed(self, corpus_uid: str) -> tuple[int, int | None] | None:
        """Step 5: a holder keeps the OS lock but its heartbeat lapsed. Fence it by generation."""
        with self._write("lease.takeover") as conn:
            row = _row(conn.execute(_SELECT_ROW, (corpus_uid,)).fetchone())
            if row is None or row.holder_id is None or not self._lapsed(row.heartbeat_at):
                return None
            self._write_holder(conn, corpus_uid, row.generation + 1, 0, insert=False)
            return row.generation + 1, row.generation

    # --- heartbeat -------------------------------------------------------------------------

    def _beat(self, held: _Held) -> bool:
        """One heartbeat. False when the registry row no longer names this holder and generation."""
        token = held.token
        with self._write("lease.heartbeat") as conn:
            changed = conn.execute(
                "UPDATE worker_leases SET heartbeat_at = ? WHERE corpus_uid = ?"
                " AND holder_id = ? AND generation = ?",
                (utc_now(), token.corpus_uid, token.holder_id, token.generation),
            ).rowcount
            row = _row(conn.execute(_SELECT_ROW, (token.corpus_uid,)).fetchone())
        if changed == 0:
            return False
        held.last_confirmed = time.monotonic()
        held.yield_flag = row is not None and row.yield_requested
        return True

    def _heartbeat_loop(self, held: _Held) -> None:
        delay = self.heartbeat_s
        while not held.stop.wait(delay):
            try:
                alive = self._beat(held)
            except (RagError, sqlite3.Error, OSError) as exc:
                # A busy registry is retried within the interval (spec 02 'Heartbeat').
                code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                log.warning(
                    "lease heartbeat failed: corpus_uid=%s code=%s", held.token.corpus_uid, code
                )
                delay = min(self.heartbeat_s, 1.0)
                continue
            delay = self.heartbeat_s
            if not alive:
                self._mark_lost(held)
                return

    def _mark_lost(self, held: _Held) -> None:
        """The lease was taken: log, stop the heartbeat, give the file lock back (STO-195)."""
        with self._flag_lock:
            if held.lost:
                return
            held.lost = True
            self._lost.add((held.token.corpus_uid, held.token.generation))
        token = held.token
        log.warning(
            "lease lost: corpus_uid=%s holder_id=%s generation=%d",
            token.corpus_uid,
            token.holder_id,
            token.generation,
        )
        held.stop.set()
        # Never wait for the mutex here: `release` holds it while it joins this thread.
        if self._mutex.acquire(blocking=False):
            try:
                self._drop(token.corpus_uid, held)
            finally:
                self._mutex.release()

    def _drop(self, corpus_uid: str, held: _Held) -> None:
        """Forget a lost lease and free its file lock, if it is still the current one."""
        held.stop.set()
        if self._held.get(corpus_uid) is held:
            del self._held[corpus_uid]
            if held.holds_os_lock:
                held.lock.release()

    # --- the verifier ----------------------------------------------------------------------

    def _verify(self, token: object) -> bool:
        """STO-053: is `token` the lease this process holds, not found lost?"""
        uid = getattr(token, "corpus_uid", None)
        held = self._held.get(uid) if isinstance(uid, str) else None
        if held is None or held.lost:
            return False
        mine = held.token
        if (getattr(token, "holder_id", None), getattr(token, "generation", None)) != (
            mine.holder_id,
            mine.generation,
        ):
            return False
        age = time.monotonic() - held.last_confirmed
        if age > min(RECHECK_AFTER_S, self.heartbeat_s):
            try:
                row = self._read_row(mine.corpus_uid)
            except (RagError, sqlite3.Error, OSError):
                return age <= self.lapse_s  # cannot look: trust it until it could have lapsed
            if row is None or (row.holder_id, row.generation) != (mine.holder_id, mine.generation):
                self._mark_lost(held)
                return False
            held.last_confirmed = time.monotonic()
        return not held.lost

    # --- release ---------------------------------------------------------------------------

    def release(self, token: LeaseToken, *, yielded: bool = False) -> None:
        """Give the lease back (spec 02 'Release'). `on_release` hooks run first. The row keeps
        its generation. A release whose update matches no row (the lease was taken) changes
        nothing. `yielded` makes the log line say so (STO-191)."""
        with self._mutex:
            held = self._held.get(token.corpus_uid)
            if held is None or held.token != token:
                return
            self._release_held(held, hooks=True, yielded=yielded)

    def _release_held(self, held: _Held, *, hooks: bool, yielded: bool) -> None:
        token = held.token
        if hooks and not held.lost:
            for hook in list(self.on_release):
                try:
                    hook(token)
                except Exception as exc:  # noqa: BLE001 - the lease must still be given back
                    log.warning(
                        "lease release hook failed: corpus_uid=%s error=%s",
                        token.corpus_uid,
                        type(exc).__name__,
                    )
        held.stop.set()
        thread = held.thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(JOIN_TIMEOUT_S)
        changed = 1
        try:
            if not held.lost:
                with self._write("lease.release") as conn:
                    changed = conn.execute(
                        "UPDATE worker_leases SET holder_id = NULL, holds_os_lock = 0,"
                        " heartbeat_at = NULL, yield_requested = 0 WHERE corpus_uid = ?"
                        " AND holder_id = ? AND generation = ?",
                        (token.corpus_uid, token.holder_id, token.generation),
                    ).rowcount
        finally:
            if self._held.get(token.corpus_uid) is held:
                del self._held[token.corpus_uid]
            if held.holds_os_lock:
                held.lock.release()
        if changed == 0:
            self._mark_lost(held)
        elif not held.lost:
            log.info(
                "lease %s: corpus_uid=%s holder_id=%s generation=%d",
                "yielded" if yielded else "released",
                token.corpus_uid,
                token.holder_id,
                token.generation,
            )

    # --- yield, lost, status ---------------------------------------------------------------

    def request_yield(self, corpus_uid: str) -> None:
        """Ask the holder to release at its next checkpoint (STO-191)."""
        with self._write("lease.request_yield") as conn:
            conn.execute(
                "UPDATE worker_leases SET yield_requested = 1"
                " WHERE corpus_uid = ? AND holder_id IS NOT NULL",
                (corpus_uid,),
            )

    def yield_requested(self, token: LeaseToken) -> bool:
        """True when another process asked this holder to yield (seen at the last heartbeat)."""
        held = self._held.get(token.corpus_uid)
        return held is not None and held.token == token and not held.lost and held.yield_flag

    def lost(self, token: LeaseToken) -> bool:
        """True when the heartbeat (or a look at the row) found the lease taken."""
        return (token.corpus_uid, token.generation) in self._lost

    def status(self, corpus_uid: str) -> LeaseStatus:
        """STO-194: the holder, the generation and the heartbeat age, with `STO_NO_WORKER` when
        no worker is running (no row, a null holder or a lapsed heartbeat)."""
        with self._read() as conn:
            found = conn.execute(
                "SELECT c.corpus_id, l.holder_id, l.generation, l.heartbeat_at FROM corpora c"
                " LEFT JOIN worker_leases l ON l.corpus_uid = c.corpus_uid"
                " WHERE c.corpus_uid = ?",
                (corpus_uid,),
            ).fetchone()
        if found is None:
            raise make_error("COR_CORPUS_NOT_FOUND")
        corpus_id, holder, generation, beat = found
        age = None
        if beat is not None:
            age = max((datetime.now(UTC) - parse_utc_text(beat)).total_seconds(), 0.0)
        notices: tuple[Notice, ...] = ()
        if holder is None or age is None or age > self.lapse_s:
            notices = (make_notice("STO_NO_WORKER", corpus=corpus_id),)
        return LeaseStatus(corpus_uid, holder, int(generation or 0), age, notices)
