"""The worker lease: one holder per corpus, an OS lock plus a heartbeat row (spec 02 section 12).

* `try_acquire` follows the six steps of the acquire procedure (STO-190). The OS lock
  (`worker.lock`, only ever touched through `OsLock`, STO-193) shows at once that a holder
  exited. The `worker_leases` row carries identity and the heartbeat that shows a stalled one.
* Steps 3 and 5 read the corpus fence and the highest job generation first, and the new
  generation is 1 plus the greatest of those and the row's, so a lost or older registry never
  reissues a number (STO-196). Step 6 is part of the acquire: with the heartbeat running, one
  corpus transaction raises the fence and recovers older jobs (`requeue_orphaned`, STO-166,
  STO-197); a busy database is retried at each heartbeat interval. The `on_acquire` hooks run
  after it.
* A stalled holder is fenced, not killed: by the corpus fence inside each of its writes
  (STO-197). The generation only grows; a row is never deleted here (STO-196).
* `WorkerLease` installs the verifier of `corpus.py` (`set_lease_verifier`): a lease-carrying
  write passes only for a token this process holds, at its generation, not found lost. When
  this process's own last heartbeat is older than `lapse_s - heartbeat_s`, measured on the UTC
  wall clock, the verifier first runs the heartbeat update itself and refuses if it matches no
  row or fails (STO-198). When the last look at the registry row is old, it looks again, and a
  row whose heartbeat is that old is renewed, never taken as confirmation.
* `LeaseLost` found by any route (the heartbeat, the verifier, the fence, step 6) gives the
  lease up (STO-195): the lost flag, a warning, the heartbeat stopped, the Release registry
  update (which changes nothing when the row is no longer this process's) and `worker.lock`
  freed. The corpus store tells the lease of a fence refusal through `set_lease_lost_handler`.
  The heartbeat thread gives the lease up itself when no acquire or release is in progress,
  so an idle holder does not keep `worker.lock`; otherwise the next write or release does it.
* M1, STO-342: Release also writes `released_at`. At step 4 a released row (no holder) whose
  `released_at` is older than `lapse_s` goes to step 5, whose transaction re-reads it; a null
  `released_at` is never old (it may be a process that took the lock and has not written yet).
* M1, choice 2 of the P1 plan (STO-111, STO-343): only a holder that also holds
  `worker.lock` writes vector files. A holder that took the lease without it (step 5) tries
  the lock at each heartbeat, after a successful beat and under the lease's mutex taken
  without waiting. Once it has it, one conditional `holds_os_lock` write records it (zero rows
  is `LeaseLost`, SR-8), and the heartbeat thread only sets the per-corpus due flag. The
  runner thread runs the `on_os_lock` hooks through `run_due_os_lock_hooks` (RR-4); a holder
  that took the lock at step 3 runs them at step 6, after `on_acquire`. `os_lock_held`,
  `os_lock_checks_due` and `file_writes_allowed` answer for a token from a process-wide map.
* Every path that frees `worker.lock` (Release, the give-up of a lost lease from any thread,
  the give-up after `STO_DB_CORRUPT`, a heartbeat-time flag write that failed) goes through
  `_free_lock`: the hold is marked first, so `os_lock_held` is false from then on; then every
  `before_lock_release` hook is entered, the lock freed, and the hooks exited (SR-23). The two
  refusals inside steps 2 and 3, before any hold or token exists, free the lock directly.
* Every lease operation first calls `registry.require_version(REGISTRY_VERSION_NEEDED)`
  (SR-11), so an older registry is refused with `STO_SCHEMA_TOO_NEW`.

One `WorkerLease` belongs to one process (it owns the `holder_id`); many threads may call it.
That is a rule callers keep: `OsLock` is not reentrant and does not exclude two threads of one
process (spec 02 section 18, M0 lessons R-30), so the lease keeps its own mutex, and a lock this
process already holds through another hold is never taken over by the heartbeat.
The `data.worker.*` values are read once at construction (`takes_effect` is `restart`).
The heartbeat thread opens its own short registry connection for every beat; it never touches
a corpus store or queue, which belong to the thread that opened them.

Logging follows STO-289: info for acquired, released, taken over, yielded and the OS lock
taken at a heartbeat; warning for a lost lease and for a hook that failed. A line holds the
corpus uid, the holder id, generations and hook names, never a path.

Error classes at the boundaries this module adds (P1 plan, section "Error boundaries"):

* Step 4, a released row whose `released_at` is null or not older than `lapse_s`:
  `held_elsewhere`, retried at the next election poll.
* Heartbeat lock try, the lock not free or already held by this process: retry at the next
  heartbeat. The try (or the free of a lock just taken) raising `OSError`, `sqlite3.Error` or
  a `RagError`: logged at warning, a lock owned without a committed `holds_os_lock` is freed,
  the heartbeat goes on and the next beat tries again (R5-F2).
* Heartbeat flag write failing (`STO_DB_BUSY`, `STO_REGISTRY_READONLY`, `sqlite3.Error`,
  `OSError`): the lock is freed again; retry at the next heartbeat. Zero rows: `LeaseLost`, the
  lock is freed and the lease given up.
* An `on_os_lock` hook raising any other error: logged at warning; the lease is kept, writes
  stay disallowed, and the list runs again at the next runner call. `LeaseLost`: the lease is
  given up; from a runner call `LeaseLost` is raised to the caller, at a step-3 acquire (and
  from an `on_acquire` hook) `try_acquire` answers `held_elsewhere`, as step 6 does (R5-F1).
  `STO_DB_CORRUPT`: raised to the caller (halt); at step 3 the lease is given back first.
* A `before_lock_release` hook raising on entry or exit: logged at warning; `worker.lock` is
  freed anyway.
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
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import psutil

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import new_id
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text
from retrellysrag.storage.corpus import (
    FENCE_KEY,
    LeaseLost,
    SqliteCorpusStore,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import OsLock, lock_for
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.sqlite import connect, read_txn, storage_error, write_txn

log = logging.getLogger("retrellysrag.storage.lease")

__all__ = [
    "REGISTRY_VERSION_NEEDED",
    "AcquireResult",
    "LeaseLost",
    "LeaseStatus",
    "LeaseToken",
    "WorkerLease",
    "before_lock_release",
    "file_writes_allowed",
    "os_lock_checks_due",
    "os_lock_held",
    "run_due_os_lock_hooks",
]

REGISTRY_VERSION_NEEDED = 2
"""The registry version the lease needs: `worker_leases.released_at` (STO-342, SR-11)."""

WRITE_BOUND_S = 0.1  # STO-030 [CAL]
READ_BOUND_S = 2.0
RECHECK_AFTER_S = 0.5  # [CAL] the verifier trusts its last look at the row this long
JOIN_TIMEOUT_S = 5.0
GIVE_UP_SLICE_S = 0.1  # [CAL] the heartbeat's wait for the mutex to give a lost lease up (R10-N6)
HolderKind = Literal["server", "worker"]
_SELECT_ROW = (
    "SELECT holder_id, generation, heartbeat_at, holds_os_lock, yield_requested, released_at"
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
    released_at: str | None


def _wall_now() -> datetime:
    """The UTC wall clock: the clock of `heartbeat_at` and of the lapse test (STO-198)."""
    return datetime.now(UTC)


def _row(values: tuple | None) -> _Row | None:
    if values is None:
        return None
    holder, generation, beat, holds, yield_flag, released = values
    return _Row(holder, int(generation), beat, bool(holds), bool(yield_flag), released)


@dataclass(eq=False)
class _Held:
    """A lease this process holds. The flags below `beat_at` that the module functions read
    (`lost`, `released`, `dropped`, `has_lock`, `lock_confirmed`, `checks_due`, `files_ok`)
    change under `_holds_lock`."""

    token: LeaseToken
    lock: OsLock
    has_lock: bool
    """This hold owns `worker.lock` and `_free_lock` frees it: from step 3, or from the moment
    the heartbeat took the lock (before its `holds_os_lock` write)."""
    beat_at: datetime
    """The `heartbeat_at` this process last wrote successfully (UTC wall clock, STO-198)."""
    lock_confirmed: bool = False
    """`holds_os_lock = 1` is committed for this holder and generation: step 3's row, or the
    heartbeat's conditional write (SR-8). `os_lock_held` needs it with `has_lock`."""
    checks_due: bool = False
    """The per-corpus flag of STO-111: the `on_os_lock` hooks are due on the runner thread."""
    files_ok: bool = False
    """Every `on_os_lock` hook has returned since the lock was taken (`file_writes_allowed`)."""
    hooks_guard: threading.Lock = field(default_factory=threading.Lock)
    """Taken without waiting while the `on_os_lock` list runs: a second thread, or a hook
    that calls back, does not run the list again meanwhile."""
    stop: threading.Event = field(default_factory=threading.Event)
    releasing: threading.Event = field(default_factory=threading.Event)
    """Set by `_release_held` before it joins the heartbeat thread: that thread stops waiting
    for the mutex to give a lost lease up, since the release does it (R10-N6)."""
    thread: threading.Thread | None = None
    last_confirmed: float = field(default_factory=time.monotonic)
    yield_flag: bool = False
    lost: bool = False
    released: bool = False
    """Release has begun: `os_lock_held` is false from then on."""
    dropped: bool = False
    """The Release update ran and the file lock was given back; never twice (the `OsLock` of
    a path is shared by every hold of this process)."""


_instances: weakref.WeakSet[WorkerLease] = weakref.WeakSet()

before_lock_release: list[Callable[[LeaseToken], AbstractContextManager[None]]] = []
"""Process-wide hooks entered, in order, before `worker.lock` is freed and exited after it
(STO-111, STO-343, SR-23). Each is called with the token of the hold whose lock is freed and
returns a context manager; Task 18's `vecfile` appends one at import that takes the per-corpus
file-write lock, so a free waits for the one mutation step a writer may be in. A hook that
raises on entry or exit is logged at warning, and the lock is freed anyway."""

_holds_lock = threading.Lock()
"""Guards `_holds` and the flags of every `_Held` the module functions read. Never held while
a hook runs or while the lock is freed, so a writer's re-check never waits on a free."""
_holds: dict[tuple[str, str, int], tuple[WorkerLease, _Held]] = {}
"""Every hold of this process by (corpus_uid, holder_id, generation), until it is dropped."""


def _token_key(token: object) -> tuple[str, str, int] | None:
    uid = getattr(token, "corpus_uid", None)
    holder = getattr(token, "holder_id", None)
    generation = getattr(token, "generation", None)
    if not isinstance(uid, str) or not isinstance(holder, str) or not isinstance(generation, int):
        return None
    return uid, holder, generation


def _live(held: _Held) -> bool:
    """Neither lost nor released nor given up. The caller holds `_holds_lock`."""
    return not (held.lost or held.released or held.dropped)


def _has_os_lock(held: _Held) -> bool:
    """Live, owns `worker.lock` and `holds_os_lock = 1` committed. Caller holds `_holds_lock`."""
    return _live(held) and held.has_lock and held.lock_confirmed


def _find(token: object) -> tuple[WorkerLease, _Held] | None:
    """The live hold of `token` in this process. The caller holds `_holds_lock`."""
    key = _token_key(token)
    found = None if key is None else _holds.get(key)
    if found is None or not _live(found[1]):
        return None
    return found


def _forget(held: _Held) -> None:
    key = _token_key(held.token)
    with _holds_lock:
        found = None if key is None else _holds.get(key)
        if found is not None and found[1] is held:
            del _holds[key]  # type: ignore[arg-type]


def _hook_name(hook: object) -> str:
    """A hook's name for a log line: its qualified name, or its class's."""
    name = getattr(hook, "__qualname__", None) or getattr(hook, "__name__", None)
    return str(name) if name else type(hook).__qualname__


def os_lock_held(token: LeaseToken) -> bool:
    """True when this process holds the lease of `token` (not lost, not released) and
    `worker.lock`, and `holds_os_lock = 1` is committed for it (STO-111). A vector-file writer
    re-checks this under its per-corpus file-write lock before each mutation step. It reads
    memory only: no registry access, no wait on a free in progress."""
    with _holds_lock:
        found = _find(token)
        return found is not None and _has_os_lock(found[1])


def os_lock_checks_due(token: LeaseToken) -> bool:
    """The per-corpus flag of STO-111: the heartbeat (or step 3) found `worker.lock` taken and
    the `on_os_lock` hooks have not yet all returned since."""
    with _holds_lock:
        found = _find(token)
        return found is not None and _has_os_lock(found[1]) and found[1].checks_due


def file_writes_allowed(token: LeaseToken) -> bool:
    """`os_lock_held(token)`, and every `on_os_lock` hook has returned without error since the
    lock was taken (choice 2). Vector files are written only while this is true, apart from
    the `on_os_lock` hooks themselves, which check `os_lock_held`."""
    with _holds_lock:
        found = _find(token)
        return found is not None and _has_os_lock(found[1]) and found[1].files_ok


def run_due_os_lock_hooks(token: LeaseToken) -> bool:
    """Called on the runner thread (RR-4): Task 21's worker before each claim and after each
    checkpoint, Task 18's write guard before its first vector-file write. When the due flag is
    set, runs the `on_os_lock` list of the holding `WorkerLease` in order on the calling
    thread, then clears the flag; returns `file_writes_allowed(token)`.

    A hook that raises is logged at warning; the rest of the list is not run and the flag stays
    set, so the whole list runs again at the next call. `LeaseLost` gives the lease up and is
    raised; `STO_DB_CORRUPT` is raised (the caller halts). A call made while another thread runs
    the list, or by a hook of the list, does not run it again and returns False."""
    with _holds_lock:
        found = _find(token)
    if found is None:
        return False
    lease, held = found
    if held.checks_due:
        lease._run_os_lock_hooks(held)
    return file_writes_allowed(token)


def _verify_any(token: object) -> bool:
    """The verifier installed in `corpus.py`: true if a `WorkerLease` of this process holds it."""
    return any(lease._verify(token) for lease in list(_instances))


def _lost_any(token: object) -> None:
    """The handler installed in `corpus.py`: a fence refusal gives the matching lease up."""
    for lease in list(_instances):
        lease._on_lost(token)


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
        # STO-198: a holder whose own last heartbeat is older than this renews before writing.
        self.margin_s = self.lapse_s - self.heartbeat_s
        known = Migrator("registry").known()
        self._expected = known[-1].version if known else 0
        self._db = registry.data_home / "registry.db"
        self.holder_id: str = new_id("wk")
        self.on_acquire: list[Callable[[LeaseToken], None]] = []
        """Step 6 hooks, called in order with the new token after the fence raise and the
        recovery have committed: `collect_tmp`, the first checkpoint. A hook that raises gives
        the lease back and re-raises, except `LeaseLost`: the lease is given up and
        `try_acquire` answers `held_elsewhere` (STO-195)."""
        self.on_release: list[Callable[[LeaseToken], None]] = []
        """Called with the token before it is released, while it is still valid: the holder sets
        its `running` jobs `queued` and truncates the WAL here (spec 02 'Release')."""
        self.on_os_lock: list[Callable[[LeaseToken], None]] = []
        """Called in order with the token once this process holds `worker.lock` for the lease
        (choice 2, STO-111): at step 6 after `on_acquire` for a step-3 holder, else on the
        runner thread through `run_due_os_lock_hooks` after the heartbeat took the lock. Task
        21 adds the vector-file checks. A hook that raises keeps the lease (logged; retried at
        the next runner call); only `LeaseLost` and `STO_DB_CORRUPT` propagate."""
        self._host = socket.gethostname()
        self._pid = os.getpid()
        started = psutil.Process().create_time()
        self._started_at = to_utc_text(datetime.fromtimestamp(started, UTC))
        self._mutex = threading.RLock()
        self._held: dict[str, _Held] = {}
        self._lost: set[tuple[str, int]] = set()
        _instances.add(self)
        set_lease_verifier(_verify_any)
        set_lease_lost_handler(_lost_any)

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

    @staticmethod
    def _age(beat: datetime | str | None) -> float:
        """Seconds since `beat` on the UTC wall clock; infinite for no beat."""
        if beat is None:
            return float("inf")
        if isinstance(beat, str):
            beat = parse_utc_text(beat)
        return (_wall_now() - beat).total_seconds()

    def _lapsed(self, beat: str | None) -> bool:
        return self._age(beat) > self.lapse_s

    def _corpus_values(self, corpus_uid: str) -> tuple[int, int]:
        """The stored corpus fence (0 without the row) and the highest `jobs.lease_generation`
        (0 if none), read in one read transaction before the registry transaction of step 3 or
        5. An error is raised as it is; the caller then writes nothing to the registry."""
        record = self._registry.get_corpus(corpus_uid)
        with SqliteCorpusStore.open(record, "read", self._cfg) as store, store.read() as txn:
            fence = txn.query(
                "SELECT COALESCE(MAX(CAST(value AS INTEGER)), 0) FROM corpus_meta WHERE key = ?",
                (FENCE_KEY,),
            )[0][0]
            top = txn.query("SELECT COALESCE(MAX(lease_generation), 0) FROM jobs")[0][0]
        return int(fence), int(top)

    # --- acquire ---------------------------------------------------------------------------

    def try_acquire(self, corpus_uid: str, *, request_yield: bool = False) -> AcquireResult:
        """Steps 1 to 6 of spec 02 section 12. Never waits for another holder."""
        self._registry.require_version(REGISTRY_VERSION_NEEDED)
        with self._mutex:
            held = self._held.get(corpus_uid)
            if held is not None:
                if not held.lost:
                    return AcquireResult("held", held.token)  # step 1
                self._drop(held)
            taken = self._take(corpus_uid, request_yield)
            if taken is None:
                return AcquireResult("held_elsewhere", None)
            token, lock, has_lock, old_generation, beat_at = taken
            held = _Held(token, lock, has_lock, beat_at, lock_confirmed=has_lock)
            self._held[corpus_uid] = held
            key = _token_key(token)
            assert key is not None
            with _holds_lock:
                _holds[key] = (self, held)
            # Step 6: the heartbeat first, so the lease cannot lapse while the corpus
            # transaction waits; then the fence raise and recovery.
            held.thread = threading.Thread(
                target=self._heartbeat_loop,
                args=(held,),
                name=f"lease-heartbeat-{corpus_uid}",
                daemon=True,
            )
            held.thread.start()
            try:
                self._become_holder(held)
            except LeaseLost:
                self._mark_lost(held)  # STO-195: a later holder's fence is already in place
                return AcquireResult("held_elsewhere", None)
            except BaseException:
                self._release_held(held, hooks=False, yielded=False)
                raise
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
                for hook in list(self.on_acquire):  # the rest of step 6
                    hook(token)
            except LeaseLost:
                # A hook's write met a later holder's fence (STO-195): give the lease up
                # through `_free_lock` and answer as a `LeaseLost` of step 6 does.
                self._mark_lost(held)
                return AcquireResult("held_elsewhere", None)
            except BaseException:
                self._release_held(held, hooks=False, yielded=False)
                raise
            if held.has_lock:  # step 3 took worker.lock: the OS-lock hooks run here
                with _holds_lock:
                    held.checks_due = True
                try:
                    self._run_os_lock_hooks(held)
                except LeaseLost:
                    self._mark_lost(held)  # given up already (STO-195); a no-op then
                    return AcquireResult("held_elsewhere", None)
                except BaseException:  # STO_DB_CORRUPT: give the lease back, as for on_acquire
                    self._release_held(held, hooks=False, yielded=False)
                    raise
            return AcquireResult("acquired", token)

    def _run_os_lock_hooks(self, held: _Held) -> None:
        """Run the `on_os_lock` list for `held` when its due flag is set (choice 2, RR-4).

        When every hook returns, `file_writes_allowed` becomes true and the flag is cleared.
        A hook that raises is logged at warning with its name and the corpus; the rest of the
        list is not run, the flag stays set and writes stay disallowed: a vector-file check
        never stops the corpus's other jobs. `LeaseLost` gives the lease up (STO-195) and is
        raised; `STO_DB_CORRUPT` is raised (the caller gives the lease up and halts, STO-288).
        """
        if not held.hooks_guard.acquire(blocking=False):
            return  # another thread runs the list now, or a hook of the list called back
        try:
            with _holds_lock:
                due = _has_os_lock(held) and held.checks_due
            if not due:
                return
            token = held.token
            for hook in list(self.on_os_lock):
                try:
                    hook(token)
                except LeaseLost:
                    self._mark_lost(held)
                    raise
                except Exception as exc:  # noqa: BLE001 - classified below
                    if isinstance(exc, RagError) and exc.code == "STO_DB_CORRUPT":
                        raise
                    code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                    log.warning(
                        "os lock hook failed, retried at the next runner call:"
                        " corpus_uid=%s generation=%d hook=%s code=%s",
                        token.corpus_uid,
                        token.generation,
                        _hook_name(hook),
                        code,
                    )
                    return
            with _holds_lock:
                if _has_os_lock(held):
                    held.files_ok = True
                    held.checks_due = False
        finally:
            held.hooks_guard.release()

    def _become_holder(self, held: _Held) -> None:
        """Step 6: in one corpus transaction raise the fence to the new generation and recover
        the jobs of older ones (`requeue_orphaned`, STO-166, STO-197). `STO_DB_BUSY` is retried
        at each heartbeat interval while the lease is not lost; `LeaseLost` means the fence is
        already at this generation or above."""
        token = held.token
        record = self._registry.get_corpus(token.corpus_uid)
        with SqliteCorpusStore.open(record, "write", self._cfg) as store:
            queue = SqliteJobQueue(store, self._cfg)
            while True:
                try:
                    queue.requeue_orphaned(token)
                    return
                except RagError as exc:
                    if exc.code != "STO_DB_BUSY":
                        raise
                if held.stop.wait(self.heartbeat_s) or held.lost:
                    raise LeaseLost("the lease was lost before step 6 committed")

    def _take(
        self, corpus_uid: str, request_yield: bool
    ) -> tuple[LeaseToken, OsLock, bool, int | None, datetime] | None:
        """Steps 2 to 5. Returns the token, the lock, whether this process holds the OS lock,
        the generation taken over from (None when the row had no holder) and the heartbeat
        written, or None."""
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
            generation, old, beat = outcome
            return LeaseToken(corpus_uid, self.holder_id, generation), lock, True, old, beat
        row = self._read_row(corpus_uid)  # step 4
        if row is not None and self._takeable(row):
            outcome = self._take_lapsed(corpus_uid)  # step 5
            if outcome is not None:
                generation, old, beat = outcome
                return LeaseToken(corpus_uid, self.holder_id, generation), lock, False, old, beat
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
    ) -> datetime:
        stamp = _wall_now()
        now = to_utc_text(stamp)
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
        return parse_utc_text(now)

    def _take_with_lock(self, corpus_uid: str) -> tuple[int, int | None, datetime] | None:
        """Step 3: this process holds the OS lock. Returns (new generation, old generation of a
        holder that was replaced or None, heartbeat written), or None when a fresh holder
        without the lock exists. The new generation is 1 plus the greatest of the row's, the
        stored fence and the highest job's (STO-196)."""
        fence, jobs_max = self._corpus_values(corpus_uid)
        with self._write("lease.acquire") as conn:
            row = _row(conn.execute(_SELECT_ROW, (corpus_uid,)).fetchone())
            if row is None:
                generation = 1 + max(fence, jobs_max)
                beat = self._write_holder(conn, corpus_uid, generation, 1, insert=True)
                return generation, None, beat
            free = row.holder_id is None or row.holds_os_lock or self._lapsed(row.heartbeat_at)
            if not free:
                return None  # a holder that took over from a stalled one: fresh, no lock
            generation = 1 + max(row.generation, fence, jobs_max)
            beat = self._write_holder(conn, corpus_uid, generation, 1, insert=False)
            old = None if row.holder_id is None else row.generation
            return generation, old, beat

    def _takeable(self, row: _Row) -> bool:
        """Steps 4 and 5 while another process holds `worker.lock`: the holder's heartbeat
        lapsed (M0), or the row is released (no holder) and its `released_at` is older than
        `lapse_s` (STO-342: a successor without the lock exited cleanly while the stalled lock
        owner lives). A released row whose `released_at` is null or recent is not: it may be a
        process that has just taken the lock and not yet written the row."""
        if row.holder_id is not None:
            return self._lapsed(row.heartbeat_at)
        return row.released_at is not None and self._lapsed(row.released_at)

    def _take_lapsed(self, corpus_uid: str) -> tuple[int, int | None, datetime] | None:
        """Step 5: a holder keeps the OS lock but its heartbeat lapsed, or a released row is
        older than `lapse_s` (STO-342); both re-read inside the transaction. The stalled lock
        owner is fenced by the corpus fence the new holder raises at step 6 (STO-197), not
        killed. The new holder does not hold `worker.lock` (`holds_os_lock = 0`)."""
        fence, jobs_max = self._corpus_values(corpus_uid)
        with self._write("lease.takeover") as conn:
            row = _row(conn.execute(_SELECT_ROW, (corpus_uid,)).fetchone())
            if row is None or not self._takeable(row):
                return None
            generation = 1 + max(row.generation, fence, jobs_max)
            beat = self._write_holder(conn, corpus_uid, generation, 0, insert=False)
            return generation, row.generation, beat

    # --- heartbeat -------------------------------------------------------------------------

    def _beat(self, held: _Held) -> bool:
        """One heartbeat. False when the registry row no longer names this holder and generation."""
        token = held.token
        stamp = to_utc_text(_wall_now())
        with self._write("lease.heartbeat") as conn:
            changed = conn.execute(
                "UPDATE worker_leases SET heartbeat_at = ? WHERE corpus_uid = ?"
                " AND holder_id = ? AND generation = ?",
                (stamp, token.corpus_uid, token.holder_id, token.generation),
            ).rowcount
            row = _row(conn.execute(_SELECT_ROW, (token.corpus_uid,)).fetchone())
        if changed == 0:
            return False
        held.beat_at = parse_utc_text(stamp)
        held.last_confirmed = time.monotonic()
        held.yield_flag = row is not None and row.yield_requested
        return True

    def _heartbeat_loop(self, held: _Held) -> None:
        try:
            self._beat_until_stopped(held)
        finally:
            # R5-F4: a loss found by another thread while this thread held the mutex (after
            # the `holds_os_lock` write was confirmed, say) could not be given up by that
            # thread. With the mutex free again, this thread gives it up itself, so an idle
            # holder does not keep `worker.lock`. R10-N6: while another thread holds the
            # mutex (an acquire of another corpus of this lease, whose step 6 may wait on a
            # busy database), this thread keeps trying until the hold is dropped or a release
            # of it begins, instead of leaving `worker.lock` held until the next call into
            # the lease.
            if held.lost:
                try:
                    self._mark_lost(held)
                    self._give_up_when_free(held)
                except (RagError, sqlite3.Error, OSError) as exc:
                    code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                    log.warning(
                        "lost lease not given up by the heartbeat: corpus_uid=%s code=%s",
                        held.token.corpus_uid,
                        code,
                    )

    def _give_up_when_free(self, held: _Held) -> None:
        """Wait for the mutex in short slices and give the lost `held` up (`_drop`) once it is
        free (R10-N6, STO-195). Ends when the hold is dropped, by this thread or another, or
        when a release of it begins: `release` holds the mutex while it joins this thread and
        does the give-up itself, so it waits at most one slice."""
        while True:
            with _holds_lock:
                dropped = held.dropped
            if dropped or held.releasing.is_set():
                return
            if self._mutex.acquire(timeout=GIVE_UP_SLICE_S):
                try:
                    self._drop(held)  # a no-op when the hold was dropped meanwhile
                finally:
                    self._mutex.release()
                return

    def _beat_until_stopped(self, held: _Held) -> None:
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
            if not held.has_lock:
                try:
                    self._take_lock_late(held)
                except (RagError, sqlite3.Error, OSError) as exc:
                    # R5-F2: an open or lock error (`EMFILE` under a low open-file limit, STO-235)
                    # never ends the heartbeat; a lock just taken was freed again; the next
                    # beat tries again.
                    code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                    log.warning(
                        "os lock try failed, tried again at the next heartbeat:"
                        " corpus_uid=%s generation=%d code=%s",
                        held.token.corpus_uid,
                        held.token.generation,
                        code,
                    )
                if held.lost:
                    return

    def _take_lock_late(self, held: _Held) -> None:
        """Choice 2 (STO-111): a holder without `worker.lock` tries it at each heartbeat,
        without waiting, under the lease's mutex taken without waiting (a busy mutex skips
        this beat: the heartbeat thread never waits for it). A lock this process already holds
        through another hold is never taken over (`OsLock` is shared and not reentrant, R-30).

        Once taken, one conditional registry write sets `holds_os_lock = 1` for this holder and
        generation (SR-8). It fails: the lock is freed again (the row and the lock agree) and
        the try repeats at the next beat. Zero rows: the lease was taken, `LeaseLost`
        (STO-195), and giving it up frees the lock. One row: `os_lock_held` becomes true and
        the due flag is set; the heartbeat thread runs no hook (RR-4)."""
        if not self._mutex.acquire(blocking=False):
            return
        try:
            with _holds_lock:
                live = _live(held) and not held.has_lock
            if not live or held.stop.is_set() or self._held.get(held.token.corpus_uid) is not held:
                return
            lock = held.lock
            if lock.held or not lock.try_acquire():
                return
            with _holds_lock:
                held.has_lock = True
            token = held.token
            try:
                changed = self._mark_holds_os_lock(token)
            except (RagError, sqlite3.Error, OSError) as exc:
                code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                log.warning(
                    "os lock flag write failed, the lock is freed and tried again:"
                    " corpus_uid=%s generation=%d code=%s",
                    token.corpus_uid,
                    token.generation,
                    code,
                )
                self._free_lock(held)
                return
            if changed == 0:
                self._mark_lost(held)  # this thread owns the mutex: it gives the lease up now
                return
            with _holds_lock:
                confirmed = _live(held)
                if confirmed:
                    held.lock_confirmed = True
                    held.checks_due = True
            if not confirmed:
                # Found lost by another thread meanwhile, which could not take the mutex.
                self._drop(held)
                return
            log.info(
                "os lock taken: corpus_uid=%s holder_id=%s generation=%d",
                token.corpus_uid,
                token.holder_id,
                token.generation,
            )
        except (RagError, sqlite3.Error, OSError):
            # R5-F2: the lock try, or a free of the lock just taken, raised. A lock this hold
            # owns without a committed `holds_os_lock` is freed (once more) before the error
            # goes to the heartbeat loop, which logs it and tries again at the next beat.
            with _holds_lock:
                unconfirmed = held.has_lock and not held.lock_confirmed
            if unconfirmed:
                self._free_lock(held)
            raise
        finally:
            self._mutex.release()

    def _mark_holds_os_lock(self, token: LeaseToken) -> int:
        """`UPDATE worker_leases SET holds_os_lock = 1` for this holder and generation only:
        the registry's fence, which changes nothing once the lease was taken (SR-8)."""
        with self._write("lease.os_lock") as conn:
            return conn.execute(
                "UPDATE worker_leases SET holds_os_lock = 1 WHERE corpus_uid = ?"
                " AND holder_id = ? AND generation = ?",
                (token.corpus_uid, token.holder_id, token.generation),
            ).rowcount

    def _mark_lost(self, held: _Held) -> None:
        """`LeaseLost` by any route (STO-195): set the lost flag and log once, stop the
        heartbeat, then give the lease up unless an acquire or release of another thread is in
        progress (that one, or the next write or release, does it)."""
        with _holds_lock:
            first = not held.lost
            if first:
                held.lost = True  # os_lock_held is false from here on
                self._lost.add((held.token.corpus_uid, held.token.generation))
        token = held.token
        if first:
            log.warning(
                "lease lost: corpus_uid=%s holder_id=%s generation=%d",
                token.corpus_uid,
                token.holder_id,
                token.generation,
            )
        held.stop.set()
        # Never wait for the mutex here: `release` holds it while it joins the heartbeat thread.
        if self._mutex.acquire(blocking=False):
            try:
                self._drop(held)
            finally:
                self._mutex.release()

    def _release_row(self, token: LeaseToken) -> int:
        """The Release registry update, with `released_at` on the UTC wall clock (STO-342,
        STO-198); 0 rows, and nothing written, when the row is no longer this holder's."""
        with self._write("lease.release") as conn:
            return conn.execute(
                "UPDATE worker_leases SET holder_id = NULL, holds_os_lock = 0,"
                " heartbeat_at = NULL, yield_requested = 0, released_at = ?"
                " WHERE corpus_uid = ? AND holder_id = ? AND generation = ?",
                (
                    to_utc_text(_wall_now()),
                    token.corpus_uid,
                    token.holder_id,
                    token.generation,
                ),
            ).rowcount

    def _drop(self, held: _Held) -> None:
        """Give a lost lease up (STO-195): the Release registry update, then forget it and free
        its file lock through `_free_lock`. Runs once per hold; the caller holds the mutex."""
        with _holds_lock:
            if held.dropped:
                return
            held.dropped = True  # with `lost`: the mark, os_lock_held is false from here on
            held.files_ok = False
        held.stop.set()
        token = held.token
        try:
            self._release_row(token)
        except (RagError, sqlite3.Error, OSError) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            log.warning(
                "lease release update failed: corpus_uid=%s code=%s", token.corpus_uid, code
            )
        finally:
            if self._held.get(token.corpus_uid) is held:
                del self._held[token.corpus_uid]
            try:
                self._free_lock(held)
            finally:
                _forget(held)

    def _free_lock(self, held: _Held) -> None:
        """The one path that frees `worker.lock` for a hold (STO-111, STO-343, SR-23).

        The caller has marked the hold lost or released (or it never had `holds_os_lock`
        committed); this clears `lock_confirmed` too, so `os_lock_held` is false before any
        hook runs. Then every `before_lock_release` hook is entered, the lock is freed, and the
        hooks are exited in reverse order. Task 18's hook takes the per-corpus file-write lock,
        so a free waits at most for the one mutation step a writer is in, and a writer that
        enters after the mark finds `os_lock_held` false. `_holds_lock` is not held meanwhile.
        A hook that raises on entry or exit is logged at warning; the lock is freed anyway. A
        hold that does not own the lock frees nothing and runs no hook."""
        with _holds_lock:
            held.lock_confirmed = False
            held.files_ok = False
            owned = held.has_lock
        if not owned:
            return
        token = held.token
        entered: list[tuple[object, AbstractContextManager[None]]] = []
        for hook in list(before_lock_release):
            try:
                manager = hook(token)
                manager.__enter__()
            except Exception as exc:  # noqa: BLE001 - a failing hook never keeps the lock
                log.warning(
                    "before_lock_release hook failed on entry: corpus_uid=%s hook=%s error=%s",
                    token.corpus_uid,
                    _hook_name(hook),
                    type(exc).__name__,
                )
                continue
            entered.append((hook, manager))
        try:
            held.lock.release()
            with _holds_lock:
                held.has_lock = False
        finally:
            for hook, manager in reversed(entered):
                try:
                    manager.__exit__(None, None, None)
                except Exception as exc:  # noqa: BLE001
                    log.warning(
                        "before_lock_release hook failed on exit: corpus_uid=%s hook=%s error=%s",
                        token.corpus_uid,
                        _hook_name(hook),
                        type(exc).__name__,
                    )

    def _on_lost(self, token: object) -> None:
        """A fence refusal of a write under `token`: give the lease up if it is this one."""
        uid = getattr(token, "corpus_uid", None)
        held = self._held.get(uid) if isinstance(uid, str) else None
        if held is None:
            return
        mine = held.token
        if (getattr(token, "holder_id", None), getattr(token, "generation", None)) == (
            mine.holder_id,
            mine.generation,
        ):
            self._mark_lost(held)

    # --- the verifier ----------------------------------------------------------------------

    def _verify(self, token: object) -> bool:
        """STO-053, STO-198: is `token` the lease this process holds, not found lost, with a
        heartbeat younger than the margin? Runs in the writing thread, outside any write
        transaction. A lapsed heartbeat is renewed here first; a renewal that matches no row
        marks the lease lost, and so does a renewal that fails with a registry error."""
        uid = getattr(token, "corpus_uid", None)
        held = self._held.get(uid) if isinstance(uid, str) else None
        if held is None or held.lost:
            if held is not None:
                self._mark_lost(held)  # give it up now if the heartbeat thread could not
            return False
        mine = held.token
        if (getattr(token, "holder_id", None), getattr(token, "generation", None)) != (
            mine.holder_id,
            mine.generation,
        ):
            return False
        if self._age(held.beat_at) > self.margin_s:
            return self._renew(held)
        if time.monotonic() - held.last_confirmed > min(RECHECK_AFTER_S, self.heartbeat_s):
            try:
                row = self._read_row(mine.corpus_uid)
            except (RagError, sqlite3.Error, OSError):
                return not held.lost  # cannot look; its own heartbeat is within the margin
            if row is None or (row.holder_id, row.generation) != (mine.holder_id, mine.generation):
                self._mark_lost(held)
                return False
            if self._age(row.heartbeat_at) > self.margin_s:
                return self._renew(held)  # a row this old is never confirmation (STO-198)
            held.last_confirmed = time.monotonic()
        return not held.lost

    def _renew(self, held: _Held) -> bool:
        """STO-198: the heartbeat update, run by the writing thread itself. It proceeds only if
        the update matches its row; an update that matches no row, or that fails (a busy or
        read-only registry, any other error), could not confirm the lease, so the lease is
        lost and given up (STO-195) and the write raises `LeaseLost`."""
        try:
            renewed = self._beat(held)
        except (RagError, sqlite3.Error, OSError) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            log.warning(
                "lease renewal failed: corpus_uid=%s generation=%d code=%s",
                held.token.corpus_uid,
                held.token.generation,
                code,
            )
            renewed = False
        if renewed:
            return not held.lost
        self._mark_lost(held)
        return False

    # --- release ---------------------------------------------------------------------------

    def release(self, token: LeaseToken, *, yielded: bool = False) -> None:
        """Give the lease back (spec 02 'Release'). `on_release` hooks run first. The row keeps
        its generation. A release whose update matches no row (the lease was taken) changes
        nothing. `yielded` makes the log line say so (STO-191)."""
        self._registry.require_version(REGISTRY_VERSION_NEEDED)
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
        held.releasing.set()  # a heartbeat waiting to give a lost lease up stops (R10-N6)
        thread = held.thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(JOIN_TIMEOUT_S)
        with _holds_lock:
            already = held.dropped
            if not already:
                held.dropped = True
                held.released = True  # the mark: os_lock_held is false from here on
                held.files_ok = False
        if already:
            return  # a hook met the fence and the lease was given up already (STO-195)
        changed = 0
        try:
            changed = self._release_row(token)  # also when lost: it then changes nothing
        finally:
            if self._held.get(token.corpus_uid) is held:
                del self._held[token.corpus_uid]
            try:
                self._free_lock(held)
            finally:
                _forget(held)
        if changed == 0 and not held.lost:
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
        self._registry.require_version(REGISTRY_VERSION_NEEDED)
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
        self._registry.require_version(REGISTRY_VERSION_NEEDED)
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
            age = max(self._age(beat), 0.0)
        notices: tuple[Notice, ...] = ()
        if holder is None or age is None or age > self.lapse_s:
            notices = (make_notice("STO_NO_WORKER", corpus=corpus_id),)
        return LeaseStatus(corpus_uid, holder, int(generation or 0), age, notices)
