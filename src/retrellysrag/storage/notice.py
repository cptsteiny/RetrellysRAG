"""Epoch noticing and relocation (spec 02 STO-153 to STO-155; M1 P1 plan Task 23, choice 8).

* `EpochWatch`, one per process, keeps the last epoch state it saw per corpus. `check` reads
  the `index_epoch` row in the caller's read transaction (one primary-key lookup, STO-153)
  and compares it with that state, under a lock. First sight records the state and calls no
  `on_change` callback. A later epoch records it, then calls every `on_change` callback with
  `(corpus_uid, old, new)`, and the `graph_only` ones only when `graph_generation` changed
  (STO-154). An older epoch (a transaction that began before a newer one was checked) changes
  nothing. A state whose `last_reason` is `relocated`, at first sight or on a change, calls
  every `on_relocated` callback (STO-155). The watch starts no thread and never polls.
* `CorpusHandles` keeps the read stores of one process. `reading` takes a store of the
  corpus's current path, opens a read transaction, calls `watch.check` and yields the
  transaction. Its `on_relocated` callback re-reads the registry row; when the path differs,
  the current stores are retired (each closed when its reader leaves, so a query in flight
  finishes on the old files), the watch forgets the corpus, and later readings open the store
  at the new path. When the path is the same (a moved directory whose database carries
  `relocated` too) it does nothing. The reading that notices the relocation itself runs again,
  once, at the new path; so does a reading whose store was retired before its check, which
  then skips the check (the old database's epoch is not comparable with the new one's). The
  retired test, the check and a retirement are serialised by one lock per `CorpusHandles`.
* A `sqlite3` connection belongs to the thread that opened it and cannot be closed from
  another, and a read transaction does not nest. So the stores are kept per thread: a
  reading takes an idle store its own thread opened for the corpus's current path, or opens
  one. A retired store that is idle on another thread is closed by that thread at its next
  reading (of any corpus), at its `close()`, or when the thread ends.
* When a thread that keeps idle stores ends, they are closed on that thread as it ends (a
  per-thread finaliser in a `threading.local`, which CPython releases on the ending thread
  while its thread id is still its own), so no store outlives its thread and a later thread
  that gets the same id never inherits one (R10-N3). Limit: a living thread's idle stores
  are closed only by that thread (its next reading, its `close()`, or its end); `close()` on
  another thread cannot reach them.

Error classes at this boundary (plan Task 23, "Error boundary"):

* `last_reason = relocated`: reopen at the new path; the query in flight finishes on the old
  files (degrade nothing).
* A registry read failing inside the relocation callback: the current stores stay in use, a
  warning is logged, and the next reading of the corpus tries again.
* Opening the store (first use or at the new path) failing: that reading raises the open error
  as a first open would; the next one tries again.
* A callback raising any `Exception`: logged at warning with the corpus and the callback's
  name; the other callbacks still run and the watch state stays updated (a failing cache must
  not hide the change from the others).
"""

from __future__ import annotations

import logging
import os
import threading
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from retrellysrag.config.service import ConfigService
from retrellysrag.model.records import CorpusRecord, EpochState
from retrellysrag.storage.corpus import ReadTxn, SqliteCorpusStore
from retrellysrag.storage.registry import SqliteRegistry

log = logging.getLogger("retrellysrag.storage.notice")

__all__ = ["CorpusHandles", "EpochCallback", "EpochWatch", "RelocatedCallback"]

EpochCallback = Callable[[str, EpochState, EpochState], None]
RelocatedCallback = Callable[[str], None]

RELOCATED = "relocated"
_EPOCH_SQL = "SELECT epoch, changed_at, last_reason, graph_generation FROM index_epoch WHERE id = 1"


def _name(callback: object) -> str:
    """A callback's name for a log line: its qualified name, or its class's."""
    name = getattr(callback, "__qualname__", None) or getattr(callback, "__name__", None)
    return str(name) if name else type(callback).__qualname__


class EpochWatch:
    """The process's view of each corpus's index epoch (STO-153). Thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, EpochState] = {}
        self._change: list[tuple[EpochCallback, bool]] = []
        self._relocated: list[RelocatedCallback] = []

    def on_change(self, callback: EpochCallback, *, graph_only: bool = False) -> None:
        """Call `callback(corpus_uid, old, new)` at each epoch change seen; with `graph_only`,
        only when the graph generation changed too (STO-154)."""
        with self._lock:
            self._change.append((callback, graph_only))

    def on_relocated(self, callback: RelocatedCallback) -> None:
        """Call `callback(corpus_uid)` when a seen state's `last_reason` is `relocated`."""
        with self._lock:
            self._relocated.append(callback)

    def forget(self, corpus_uid: str) -> None:
        """Drop the corpus's state: its next check is a first sight."""
        with self._lock:
            self._states.pop(corpus_uid, None)

    def check(self, corpus_uid: str, txn: ReadTxn) -> EpochState:
        """Read the epoch row in `txn` (one statement) and run the callbacks its change calls
        for. Returns the state `txn` sees."""
        row = txn.query(_EPOCH_SQL)[0]
        new = EpochState(int(row[0]), str(row[1]), str(row[2]), int(row[3]))
        with self._lock:
            old = self._states.get(corpus_uid)
            if old is None:
                self._states[corpus_uid] = new
                changes: list[EpochCallback] = []
            elif new.epoch > old.epoch:
                self._states[corpus_uid] = new
                graph = new.graph_generation != old.graph_generation
                changes = [cb for cb, graph_only in self._change if graph or not graph_only]
            else:
                return new  # no change, or an older snapshot: nothing moves back
            relocated = list(self._relocated) if new.last_reason == RELOCATED else []
        # Outside the lock: a callback may call `forget`.
        for callback in changes:
            self._run(callback, corpus_uid, old, new)
        for callback in relocated:
            self._run(callback, corpus_uid)
        return new

    @staticmethod
    def _run(callback: Callable[..., None], corpus_uid: str, *args: object) -> None:
        try:
            callback(corpus_uid, *args)
        except Exception as exc:  # noqa: BLE001 - one failing cache must not hide the change
            log.warning(
                "epoch callback failed: corpus_uid=%s callback=%s error=%s",
                corpus_uid,
                _name(callback),
                type(exc).__name__,
            )


def _open_store(record: CorpusRecord, cfg: ConfigService) -> SqliteCorpusStore:
    """Open a read store at `record.path` (a seam for the tests' open spy)."""
    return SqliteCorpusStore.open(record, "read", cfg)


@dataclass
class _Slot:
    """The stores of one corpus at one path."""

    record: CorpusRecord
    retired: bool = False
    readers: int = 0
    idle: dict[int, list[SqliteCorpusStore]] = field(default_factory=dict)  # by thread ident


class CorpusHandles:
    """The read stores of one process, reopened on relocation (STO-155)."""

    def __init__(self, registry: SqliteRegistry, cfg: ConfigService, watch: EpochWatch) -> None:
        self._registry = registry
        self._cfg = cfg
        self._watch = watch
        self._lock = threading.Lock()
        self._slots: dict[str, _Slot] = {}
        self._retired: list[_Slot] = []
        self._pending: set[str] = set()  # a relocation whose registry read failed
        # Serialises "is my slot retired?", the watch check and a retirement, so a reading on
        # a store retired before its check never records the old database's epoch after the
        # watch forgot the corpus (that epoch is not comparable with the new database's).
        self._check_lock = threading.RLock()
        self._local = threading.local()  # each thread's `_ThreadReaper`
        watch.on_relocated(self._relocated)

    @contextmanager
    def reading(self, corpus_uid: str, *, query_id: str | None = None) -> Iterator[ReadTxn]:
        """One read transaction on the corpus's current store, checked by the watch."""
        self._close_retired_idle()
        for attempt in (0, 1):
            if corpus_uid in self._pending:
                with self._check_lock:
                    self._relocate(corpus_uid)
            slot, store = self._take(corpus_uid)
            again = False
            try:
                with store.read(query_id=query_id) as txn:
                    with self._check_lock:
                        stale = slot.retired
                        if not stale:
                            self._watch.check(corpus_uid, txn)
                            stale = slot.retired  # retired by this check's relocation
                    if stale and attempt == 0:
                        again = True  # this query runs at the new path
                    else:
                        yield txn
            finally:
                self._give_back(slot, store)
            if not again:
                return

    def close(self) -> None:
        """Close the calling thread's stores. A store of another living thread cannot be closed
        here (`sqlite3` refuses); it stays until that thread calls `close()`, its next reading
        finds it retired, or the thread ends (the stores of an ended thread were closed as it
        ended). Slots left with no store are dropped, so a later reading re-reads the registry
        row."""
        self._close_thread(threading.get_ident(), drop_slots=True)

    def _close_thread(self, me: int, *, drop_slots: bool) -> None:
        """Close the idle stores of thread `me`, on that thread (`close()`, or its finaliser as
        it ends). Retired slots left with no store are forgotten; with `drop_slots` (`close()`)
        so are current ones."""
        with self._lock:
            slots = [*self._slots.values(), *self._retired]
            stores = [s for slot in slots for s in slot.idle.pop(me, [])]
            if drop_slots:
                for slot in slots:
                    if not slot.idle and slot.readers == 0:
                        slot.retired = True
                self._slots = {u: s for u, s in self._slots.items() if not s.retired}
            self._retired = [s for s in self._retired if s.idle or s.readers > 0]
        for store in stores:
            store.close()

    # --- internals -------------------------------------------------------------------------

    def _take(self, corpus_uid: str) -> tuple[_Slot, SqliteCorpusStore]:
        """The current slot of the corpus and an idle store of this thread, or a new one."""
        with self._lock:
            slot = self._slots.get(corpus_uid)
        if slot is None:
            record = self._registry.get_corpus(corpus_uid)
            with self._lock:
                slot = self._slots.setdefault(corpus_uid, _Slot(record))
        me = threading.get_ident()
        with self._lock:
            idle = slot.idle.get(me)
            store = idle.pop() if idle else None
            slot.readers += 1
        if store is None:
            try:
                store = _open_store(slot.record, self._cfg)
            except BaseException:
                with self._lock:
                    slot.readers -= 1
                raise
        return slot, store

    def _give_back(self, slot: _Slot, store: SqliteCorpusStore) -> None:
        """Count the reader out; a retired slot's store is closed, else kept for reuse."""
        with self._lock:
            slot.readers -= 1
            close = slot.retired
            if not close:
                slot.idle.setdefault(threading.get_ident(), []).append(store)
        if close:
            store.close()
        else:
            self._watch_thread_end()

    def _watch_thread_end(self) -> None:
        """Make sure this thread's idle stores are closed when it ends (R10-N3)."""
        if getattr(self._local, "reaper", None) is None:
            self._local.reaper = _ThreadReaper(weakref.ref(self), threading.get_ident())

    def _close_retired_idle(self) -> None:
        """Close this thread's idle stores of retired slots."""
        me = threading.get_ident()
        with self._lock:
            stores = [s for slot in self._retired for s in slot.idle.pop(me, [])]
            self._retired = [s for s in self._retired if s.idle or s.readers > 0]
        for store in stores:
            store.close()

    def _relocated(self, corpus_uid: str) -> None:
        """The watch saw `relocated` for the corpus (STO-155)."""
        self._relocate(corpus_uid)

    def _relocate(self, corpus_uid: str) -> None:
        try:
            record = self._registry.get_corpus(corpus_uid)
        except Exception as exc:  # noqa: BLE001 - keep the current store; retry next query
            with self._lock:
                self._pending.add(corpus_uid)
            log.warning(
                "relocation: registry read failed, keeping the current store: corpus_uid=%s"
                " error=%s",
                corpus_uid,
                type(exc).__name__,
            )
            return
        with self._lock:
            self._pending.discard(corpus_uid)
            slot = self._slots.get(corpus_uid)
            if slot is None or _same(slot.record.path, record.path):
                return
            slot.retired = True
            self._retired.append(slot)
            self._slots[corpus_uid] = _Slot(record)
        self._watch.forget(corpus_uid)
        log.info("corpus relocated, reopening at the registry's path: corpus_uid=%s", corpus_uid)
        self._close_retired_idle()


class _ThreadReaper:
    """Kept in a `threading.local` of one `CorpusHandles` for each thread that kept an idle
    store. CPython releases a thread's `threading.local` values on that thread as it ends, so
    `__del__` runs there, with the thread's own id, and may close its `sqlite3` connections
    (R10-N3). It holds the handles weakly and never raises."""

    def __init__(self, handles: weakref.ref[CorpusHandles], ident: int) -> None:
        self._handles = handles
        self._ident = ident

    def __del__(self) -> None:
        handles = self._handles()
        if handles is None or threading.get_ident() != self._ident:
            return  # gone already, or released elsewhere (never at a thread's end)
        try:
            handles._close_thread(self._ident, drop_slots=False)
        except Exception as exc:  # noqa: BLE001 - a finaliser must not raise
            log.warning("stores of an ended thread not closed: error=%s", type(exc).__name__)


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
