"""Originals purge by a superseded holder (M1 P1 plan Task 22; spec 02 STO-143, STO-061,
STO-197, STO-198, STO-343; P1 plan choice 3).

Holder A's purge runs on its own thread with its own corpus store (a store belongs to the
thread that opened it). The test stops it deterministically at a seam: between its fence check
and its first move (a wrapper around A's own `fence_check`), or after its moves (`_after_move`).
A successor B is played by the main thread: it raises the corpus fence, as its acquire step 6
does, and writes with a token of the new generation. The lease verifier accepts every token
except in the heartbeat part, which uses a real `WorkerLease`; the fence decides every write.
Every thread is released and joined in `finally`.
"""

from __future__ import annotations

import io
import json
import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import to_utc_text
from retrellysrag.storage import durable
from retrellysrag.storage import lease as lease_module
from retrellysrag.storage import originals as originals_module
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.maintenance import Maintenance
from retrellysrag.storage.originals import DirOriginalsStore, PurgeReport, PutResult
from retrellysrag.storage.registry import SqliteRegistry
from tests.support import timing
from tests.support.originals_fixtures import add_version
from tests.support.procs import wait_for
from tests.support.store_fixtures import make_registry

WAIT_S = 20.0  # generous: hosted runners have 2 or 3 cores


@dataclass(frozen=True)
class Token:
    corpus_uid: str = "uid"
    holder_id: str = "holder"
    generation: int = 1


A = Token(holder_id="holder-a", generation=1)
B = Token(holder_id="holder-b", generation=2)


def _set_fence(store: SqliteCorpusStore, generation: int) -> None:
    """The corpus fence (STO-197) as a holder's acquire step 6 leaves it."""
    with store.write(name="test.fence") as txn:
        txn.execute(
            "UPDATE corpus_meta SET value = ? WHERE key = 'lease_generation'", (str(generation),)
        )


@dataclass
class Env:
    data_home: Path
    registry: SqliteRegistry
    cfg: object
    record: CorpusRecord
    store: SqliteCorpusStore
    originals: DirOriginalsStore
    stores: list[SqliteCorpusStore] = field(default_factory=list)

    @property
    def tmp(self) -> Path:
        return self.record.path / "tmp"

    def object_path(self, digest: str) -> Path:
        return self.record.path / "originals" / digest[:2] / digest

    def purge_files(self) -> list[Path]:
        if not self.tmp.is_dir():
            return []
        return sorted(p for p in self.tmp.iterdir() if p.name.startswith("purge-"))

    def put(self, data: bytes) -> PutResult:
        return self.originals.put(io.BytesIO(data))

    def stored_version(self, data: bytes, uri: str, token: Token = A) -> tuple[PutResult, str]:
        """Put `data`, add a version for `uri`, record it `stored`; returns (put, svid)."""
        put = self.put(data)
        with self.store.write(name="doc", lease=token, content=True) as txn:
            _, svid = add_version(txn, self.record.corpus_uid, uri, put.content_sha256, len(data))
            self.originals.record(txn, put, source_version_id=svid, has_secret=False)
            self.store.bump_epoch(txn, "document")
        return put, svid

    def rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def states(self) -> dict[str, str]:
        return dict(self.rows("SELECT source_version_id, original_state FROM source_versions"))

    def events(self) -> dict[str, dict]:
        rows = self.rows(
            "SELECT source_version_id, detail_json FROM ledger_events"
            " WHERE kind = 'original_purged'"
        )
        return {r[0]: json.loads(r[1]) for r in rows}

    def originals_rows(self) -> list[str]:
        return [r[0] for r in self.rows("SELECT content_sha256 FROM originals ORDER BY 1")]


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    with _open_env(data_home) as e:
        yield e


@contextmanager
def _open_env(data_home: Path, **overrides: object) -> Iterator[Env]:
    """The test corpus `alpha` with A as its holder; `overrides` are user config values."""
    set_lease_verifier(lambda token: True)
    reg, cfg = make_registry(data_home, **overrides)
    record = reg.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    _set_fence(store, A.generation)  # A is the holder
    e = Env(data_home, reg, cfg, record, store, DirOriginalsStore(store, record.path))
    try:
        yield e
    finally:
        for other in e.stores:
            other.close()
        store.close()
        set_lease_verifier(None)


class Holder:
    """Holder A's purge (or release) on its own thread, stopped at a seam.

    `at` is `"fence"` (just after A's own `fence_check` returns, before any move) or
    `"after_move"` (the `_after_move` seam). `reached` is set when A is there; A goes on when
    `go` is set."""

    def __init__(
        self,
        env: Env,
        at: str,
        call: Callable[[DirOriginalsStore], object],
    ) -> None:
        self.env = env
        self.at = at
        self.call = call
        self.reached = threading.Event()
        self.go = threading.Event()
        self.result: object = None
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, name="holder-a", daemon=True)

    def _stop_here(self) -> None:
        self.reached.set()
        assert self.go.wait(WAIT_S), "the test never released holder A"

    def _run(self) -> None:
        try:
            store = SqliteCorpusStore.open(self.env.record, "write", self.env.cfg)
        except BaseException as exc:  # noqa: BLE001
            self.error = exc
            self.reached.set()
            return
        try:
            originals = DirOriginalsStore(store, self.env.record.path)
            if self.at == "fence":
                real = store.fence_check

                def fence_then_stop(lease: object) -> None:
                    real(lease)  # type: ignore[arg-type]
                    self._stop_here()

                store.fence_check = fence_then_stop  # type: ignore[method-assign]
            else:
                originals._after_move = self._stop_here  # type: ignore[method-assign]
            self.result = self.call(originals)
        except BaseException as exc:  # noqa: BLE001
            self.error = exc
        finally:
            self.reached.set()
            store.close()

    def start(self) -> Holder:
        self.thread.start()
        assert self.reached.wait(WAIT_S), "holder A never reached its seam"
        assert self.error is None, self.error
        assert self.thread.is_alive(), "holder A finished without stopping at its seam"
        return self

    def finish(self) -> None:
        self.go.set()
        self.thread.join(WAIT_S)
        assert not self.thread.is_alive()

    def stop(self) -> None:
        self.go.set()
        self.thread.join(WAIT_S)


class Staged:
    """A holder's call on its own thread with its own store, stopped at each of `seams` in
    turn: `"fence"` (just after its own `fence_check` returns), `"before_move"` (the
    `_before_move` seam) and `"after_move"` (the `_after_move` seam). The test waits for a seam
    with `wait` and lets the holder go on with `go`; `stop` releases every seam and joins."""

    def __init__(
        self, env: Env, seams: tuple[str, ...], call: Callable[[DirOriginalsStore], object]
    ) -> None:
        self.env = env
        self.call = call
        self.seams = {s: (threading.Event(), threading.Event()) for s in seams}
        self.result: object = None
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, name="staged", daemon=True)

    def _stop_at(self, seam: str) -> None:
        reached, go = self.seams[seam]
        reached.set()
        assert go.wait(WAIT_S), f"the test never released the holder at {seam}"

    def _run(self) -> None:
        store: SqliteCorpusStore | None = None
        try:
            store = SqliteCorpusStore.open(self.env.record, "write", self.env.cfg)  # type: ignore[arg-type]
            originals = DirOriginalsStore(store, self.env.record.path)
            if "fence" in self.seams:
                real = store.fence_check

                def fence_then_stop(lease: object) -> None:
                    real(lease)  # type: ignore[arg-type]
                    self._stop_at("fence")

                store.fence_check = fence_then_stop  # type: ignore[method-assign]
            if "before_move" in self.seams:
                originals._before_move = lambda: self._stop_at("before_move")  # type: ignore[method-assign]
            if "after_move" in self.seams:
                originals._after_move = lambda: self._stop_at("after_move")  # type: ignore[method-assign]
            self.result = self.call(originals)
        except BaseException as exc:  # noqa: BLE001
            self.error = exc
        finally:
            for reached, _ in self.seams.values():
                reached.set()  # never leave the test waiting
            if store is not None:
                store.close()

    def start(self) -> Staged:
        self.thread.start()
        return self

    def wait(self, seam: str) -> None:
        assert self.seams[seam][0].wait(WAIT_S), f"the holder never reached {seam}"
        assert self.error is None, self.error
        assert self.thread.is_alive(), f"the holder finished without stopping at {seam}"

    def go(self, seam: str) -> None:
        self.seams[seam][1].set()

    def join(self) -> None:
        self.thread.join(WAIT_S)
        assert not self.thread.is_alive()

    def stop(self) -> None:
        for _, go in self.seams.values():
            go.set()
        self.thread.join(WAIT_S)


def _own_mutexes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give each thread its own purge mutex: each stands for another process (SR-17)."""
    mutexes = threading.local()

    def own_mutex(corpus_uid: str) -> threading.Lock:
        if not hasattr(mutexes, "lock"):
            mutexes.lock = threading.Lock()
        return mutexes.lock

    monkeypatch.setattr(originals_module, "_purge_mutex", own_mutex)


# --- STO-343: a stalled holder never deletes what a successor references -------------------


def test_stalled_purge_leaves_successor_object__STO_343__STO_143(env: Env) -> None:
    put, v1 = env.stored_version(b"original bytes", "file:a")
    digest = put.content_sha256
    holder = Holder(env, "fence", lambda o: o.purge([digest], lease=A))
    try:
        holder.start()  # A passed its fence check and stalls before its first move
        _set_fence(env.store, B.generation)  # B's acquire step 6
        again = env.put(b"original bytes")
        assert again.existed is True
        with env.store.write(name="doc", lease=B, content=True) as txn:
            _, v2 = add_version(txn, env.record.corpus_uid, "file:b", digest, len(b"x"))
            env.originals.record(txn, again, source_version_id=v2, has_secret=False)
            env.store.bump_epoch(txn, "document")
        holder.finish()
    finally:
        holder.stop()
    assert isinstance(holder.error, LeaseLost), holder.error
    assert env.object_path(digest).read_bytes() == b"original bytes"
    assert env.purge_files() == []
    assert env.originals_rows() == [digest]
    assert env.states() == {v1: "stored", v2: "stored"}
    assert env.events() == {}


@pytest.mark.parametrize("successor", ["put", "recover_moved"])
def test_successor_put_during_move_keeps_one_object__STO_343(
    env: Env, monkeypatch: pytest.MonkeyPatch, successor: str
) -> None:
    put, v1 = env.stored_version(b"original bytes", "file:a")
    digest = put.content_sha256
    if successor == "recover_moved":
        # B stands for another process, whose purge mutex is its own (SR-17): the mutex
        # orders the threads of one process only.
        _own_mutexes(monkeypatch)
    holder = Holder(env, "after_move", lambda o: o.purge([digest], lease=A))
    try:
        holder.start()  # A moved O aside and stalls before its row transaction
        assert not env.object_path(digest).exists()
        assert len(env.purge_files()) == 1
        _set_fence(env.store, B.generation)
        if successor == "put":
            again = env.put(b"original bytes")
            assert again.existed is False  # B finds O gone and writes it again
            successor_file = env.object_path(digest).stat().st_ino
            with env.store.write(name="doc", lease=B, content=True) as txn:
                _, v2 = add_version(txn, env.record.corpus_uid, "file:b", digest, 1)
                env.originals.record(txn, again, source_version_id=v2, has_secret=False)
                env.store.bump_epoch(txn, "document")
        else:
            assert env.originals.recover_moved(B) == 1  # B's acquire puts the object back
            assert env.purge_files() == []
        holder.finish()
    finally:
        holder.stop()
    # The refused transaction: only `LeaseLost`, never a `FileNotFoundError`.
    assert type(holder.error) is LeaseLost, holder.error
    if successor == "put":
        # A dropped its moved copy: the successor's file was never replaced (STO-343).
        assert env.object_path(digest).stat().st_ino == successor_file
    assert env.object_path(digest).read_bytes() == b"original bytes"
    assert env.purge_files() == []
    assert env.originals_rows() == [digest]
    assert env.states()[v1] == "stored"
    assert env.events() == {}


def test_purge_by_current_holder_completes__STO_143(env: Env) -> None:
    shared, v1 = env.stored_version(b"shared bytes", "file:a")
    with env.store.write(name="doc", lease=A, content=True) as txn:
        _, v2 = add_version(txn, env.record.corpus_uid, "file:b", shared.content_sha256, 1)
        env.originals.record(txn, shared, source_version_id=v2, has_secret=False)
        env.store.bump_epoch(txn, "document")
    epoch = env.store.epoch().epoch
    report = env.originals.purge([shared.content_sha256], lease=A)
    size = len(b"shared bytes")
    assert report.purged == (shared.content_sha256,) and report.failed == ()
    assert report.bytes_freed == size  # the object once, not once per version
    assert not env.object_path(shared.content_sha256).exists()
    assert not env.object_path(shared.content_sha256).parent.exists()  # empty fan-out removed
    assert env.purge_files() == []
    assert env.originals_rows() == []
    assert env.states() == {v1: "purged", v2: "purged"}
    events = env.events()
    assert events == {
        v1: {"content_sha256": shared.content_sha256, "bytes_freed": size},
        v2: {"content_sha256": shared.content_sha256, "bytes_freed": size},
    }
    assert env.store.epoch().epoch == epoch + 1


def test_moved_object_survives_collect_tmp_while_in_flight__STO_343__STO_279(env: Env) -> None:
    put, v1 = env.stored_version(b"two days old", "file:a")
    digest = put.content_sha256
    old = time.time() - 48 * 3600
    os.utime(env.object_path(digest), (old, old))
    holder = Holder(env, "after_move", lambda o: o.purge([digest], lease=A))
    try:
        holder.start()
        moved = env.purge_files()
        assert len(moved) == 1
        Maintenance(env.registry, env.cfg).collect_tmp(apply=True)  # type: ignore[arg-type]
        assert moved[0].read_bytes() == b"two days old"  # not collected by age
        holder.finish()
    finally:
        holder.stop()
    assert holder.error is None, holder.error
    assert env.purge_files() == [] and env.states() == {v1: "purged"}


# --- STO-061, STO-143: a crash between the move and the commit --------------------------------


def _crash_after_move(env: Env, digest: str) -> Path:
    """Leave a moved object as a holder killed between its move and its commit leaves it."""
    env.tmp.mkdir(exist_ok=True)
    moved = env.tmp / f"purge-{digest}-0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b.tmp"
    os.replace(env.object_path(digest), moved)
    return moved


def test_recover_moved_after_crash__STO_343__STO_061(env: Env) -> None:
    kept, v1 = env.stored_version(b"still stored", "file:a")
    gone, v2 = env.stored_version(b"no longer stored", "file:b")
    with env.store.write(name="test.purged", lease=A, content=True) as txn:
        txn.execute(
            "UPDATE source_versions SET original_state = 'purged' WHERE source_version_id = ?",
            (v2,),
        )
        txn.execute("DELETE FROM originals WHERE content_sha256 = ?", (gone.content_sha256,))
        env.store.bump_epoch(txn, "originals")
    moved_kept = _crash_after_move(env, kept.content_sha256)
    moved_gone = _crash_after_move(env, gone.content_sha256)
    other = env.tmp / "0190a1b2-0000-7000-8000-000000000000.tmp"  # a partial `put`
    other.write_bytes(b"partial")

    pending = {m.content_sha256: m for m in env.originals.moved_pending()}
    assert set(pending) == {kept.content_sha256, gone.content_sha256}
    assert pending[kept.content_sha256].size == len(b"still stored")
    assert 0 <= pending[kept.content_sha256].age_s < 600

    # With the fence above the token's generation: `LeaseLost`, and no file touched (SR-17).
    _set_fence(env.store, B.generation)
    with pytest.raises(LeaseLost):
        env.originals.recover_moved(A)
    assert moved_kept.exists() and moved_gone.exists() and other.exists()

    assert env.originals.recover_moved(B) == 1
    assert env.object_path(kept.content_sha256).read_bytes() == b"still stored"
    assert not moved_kept.exists() and not moved_gone.exists()
    assert not env.object_path(gone.content_sha256).exists()
    assert other.read_bytes() == b"partial"  # not a `purge-` file: never touched
    assert env.originals.moved_pending() == []
    assert env.originals_rows() == [kept.content_sha256]
    assert env.states() == {v1: "stored", v2: "purged"}


@pytest.mark.parametrize("held", [True, False], ids=["put_back", "deleted"])
def test_recover_moved_moves_under_the_write_lock__STO_143(
    env: Env, monkeypatch: pytest.MonkeyPatch, held: bool
) -> None:
    """FB9-F1 (R11-F3 fix 1): `recover_moved` re-reads whether a version holds the content as
    `stored` and moves (or deletes) the file inside one fenced write transaction, so no purge
    can commit between the read and the move. While the move (`_place`) or the delete
    (`_unlink`) is stalled, another connection cannot take the write lock (`BEGIN IMMEDIATE`
    with no wait fails)."""
    put, _ = env.stored_version(b"crash left", "file:a")
    digest = put.content_sha256
    moved = _crash_after_move(env, digest)
    if not held:
        with env.store.write(name="test.purged", lease=A, content=True) as txn:
            txn.execute("UPDATE source_versions SET original_state = 'purged'")
            txn.execute("DELETE FROM originals WHERE content_sha256 = ?", (digest,))
            env.store.bump_epoch(txn, "originals")
    reached, go = threading.Event(), threading.Event()
    name = "_place" if held else "_unlink"
    real = getattr(originals_module, name)

    def stall(*args: object) -> None:
        reached.set()
        assert go.wait(WAIT_S)
        real(*args)

    monkeypatch.setattr(originals_module, name, stall)
    out: list[object] = []

    def run() -> None:
        store = SqliteCorpusStore.open(env.record, "write", env.cfg)  # type: ignore[arg-type]
        try:
            out.append(DirOriginalsStore(store, env.record.path).recover_moved(A))
        except BaseException as exc:  # noqa: BLE001 - reported by the assertion below
            out.append(exc)
        finally:
            store.close()

    thread = threading.Thread(target=run)
    thread.start()
    try:
        assert reached.wait(WAIT_S), out
        other = sqlite3.connect(env.record.path / "corpus.db", isolation_level=None, timeout=0)
        try:
            with pytest.raises(sqlite3.OperationalError):
                other.execute("BEGIN IMMEDIATE")
        finally:
            other.close()
    finally:
        go.set()
        thread.join(WAIT_S)
    assert not thread.is_alive()
    assert out == [1 if held else 0]
    assert not moved.exists()
    assert env.object_path(digest).exists() is held


def test_moved_pending_lists_hash_size_and_age__STO_143(env: Env) -> None:
    put, _ = env.stored_version(b"moved aside", "file:a")
    moved = _crash_after_move(env, put.content_sha256)
    stamp = time.time() - 90
    os.utime(moved, (stamp, stamp))
    listing = sorted(p.name for p in env.tmp.iterdir())

    # A second store object, with no lease, while another thread holds the purge mutex.
    reader_store = SqliteCorpusStore.open(env.record, "read", env.cfg)  # type: ignore[arg-type]
    env.stores.append(reader_store)
    reader = DirOriginalsStore(reader_store, env.record.path)
    held, done = threading.Event(), threading.Event()

    def hold_mutex() -> None:
        with originals_module._purge_mutex(env.record.corpus_uid):
            held.set()
            done.wait(WAIT_S)

    holder = threading.Thread(target=hold_mutex, daemon=True)
    holder.start()
    try:
        assert held.wait(WAIT_S)
        started = time.monotonic()
        pending = reader.moved_pending()
        assert time.monotonic() - started < 5.0  # at once: no mutex, lock or lease
    finally:
        done.set()
        holder.join(WAIT_S)
    assert len(pending) == 1
    item = pending[0]
    assert item.content_sha256 == put.content_sha256
    assert item.size == len(b"moved aside")
    assert 90 <= item.age_s <= 100
    assert sorted(p.name for p in env.tmp.iterdir()) == listing  # nothing changed


# --- STO-143, SR-7: the per-version release ---------------------------------------------------


def test_release_originals_per_version__STO_143(env: Env) -> None:
    obj, v1 = env.stored_version(b"held twice", "file:a")
    with env.store.write(name="doc", lease=A, content=True) as txn:
        _, v2 = add_version(txn, env.record.corpus_uid, "file:b", obj.content_sha256, 1)
        env.originals.record(txn, obj, source_version_id=v2, has_secret=False)
        txn.execute(
            "UPDATE source_versions SET status = 'expired' WHERE source_version_id = ?", (v1,)
        )
        env.store.bump_epoch(txn, "document")
    size = len(b"held twice")
    at_move: list[list[Path]] = []
    env.originals._after_move = lambda: at_move.append(env.purge_files())  # type: ignore[method-assign]

    first = env.originals.release([v1], lease=A)
    assert at_move == [[]]  # an object another version holds is never moved aside
    assert first.bytes_freed == 0 and first.purged == () and first.failed == ()
    assert env.object_path(obj.content_sha256).read_bytes() == b"held twice"
    assert env.originals_rows() == [obj.content_sha256]
    assert env.states() == {v1: "purged", v2: "stored"}
    assert env.events() == {v1: {"content_sha256": obj.content_sha256, "bytes_freed": 0}}
    assert env.purge_files() == []

    with env.store.write(name="doc", lease=A, content=True) as txn:
        txn.execute(
            "UPDATE source_versions SET status = 'expired' WHERE source_version_id = ?", (v2,)
        )
        env.store.bump_epoch(txn, "document")
    second = env.originals.release([v2], lease=A)
    assert second.purged == (obj.content_sha256,) and second.bytes_freed == size
    assert not env.object_path(obj.content_sha256).exists()
    assert env.originals_rows() == []
    assert env.states() == {v1: "purged", v2: "purged"}
    assert env.events()[v2] == {"content_sha256": obj.content_sha256, "bytes_freed": size}
    assert env.purge_files() == []

    pair, v3 = env.stored_version(b"shared by two", "file:c")
    with env.store.write(name="doc", lease=A, content=True) as txn:
        _, v4 = add_version(txn, env.record.corpus_uid, "file:d", pair.content_sha256, 1)
        env.originals.record(txn, pair, source_version_id=v4, has_secret=False)
        env.store.bump_epoch(txn, "document")
    both = env.originals.release([v3, v4], lease=A)
    pair_size = len(b"shared by two")
    assert both.purged == (pair.content_sha256,) and both.bytes_freed == pair_size  # once
    events = env.events()
    assert (
        events[v3]
        == events[v4]
        == {"content_sha256": pair.content_sha256, "bytes_freed": pair_size}
    )
    assert not env.object_path(pair.content_sha256).exists()
    assert env.originals_rows() == []
    # Releasing again changes nothing and needs nothing.
    assert env.originals.release([v3, v4], lease=A).purged == ()


# --- STO-197, STO-198, SR-17: the fence read and the heartbeat rule before any move -----------


def test_purge_reads_fence_before_moving__STO_143__STO_197(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fence raised to a successor's generation before the purge starts: `LeaseLost`
    before any move, and nothing changes."""
    put, v1 = env.stored_version(b"fenced", "file:a")
    digest = put.content_sha256
    seams: list[str] = []
    monkeypatch.setattr(
        DirOriginalsStore, "_before_move", lambda self: seams.append("before"), raising=False
    )
    _set_fence(env.store, B.generation)
    with pytest.raises(LeaseLost):
        env.originals.purge([digest], lease=A)
    assert seams == [] and env.object_path(digest).exists() and env.purge_files() == []
    assert env.states() == {v1: "stored"}

    # The holder of the fence's generation purges it.
    _set_fence(env.store, A.generation)
    assert env.originals.purge([digest], lease=A).purged == (digest,)
    assert seams == ["before"] and env.states() == {v1: "purged"}


def test_recover_moved_waits_for_a_purge_in_flight__STO_143(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The purge mutex (SR-17): a `recover_moved` on another thread of this process waits for a
    purge in flight, then finds nothing to put back."""
    put, v1 = env.stored_version(b"fenced", "file:a")
    digest = put.content_sha256
    seams: list[str] = []
    monkeypatch.setattr(
        DirOriginalsStore, "_before_move", lambda self: seams.append("before"), raising=False
    )
    real_mutex = originals_module._purge_mutex
    waiting = threading.Event()

    class Watched:
        def __init__(self, inner: threading.Lock) -> None:
            self.inner = inner

        def __enter__(self) -> None:
            if threading.current_thread().name == "recoverer":
                waiting.set()
            self.inner.acquire()

        def __exit__(self, *exc: object) -> None:
            self.inner.release()

    monkeypatch.setattr(originals_module, "_purge_mutex", lambda uid: Watched(real_mutex(uid)))
    holder = Holder(env, "after_move", lambda o: o.purge([digest], lease=A))
    recovered: list[object] = []

    def recover() -> None:
        s = SqliteCorpusStore.open(env.record, "write", env.cfg)  # type: ignore[arg-type]
        try:
            recovered.append(DirOriginalsStore(s, env.record.path).recover_moved(A))
        except BaseException as exc:  # noqa: BLE001
            recovered.append(exc)
        finally:
            s.close()

    recoverer = threading.Thread(target=recover, name="recoverer", daemon=True)
    try:
        holder.start()
        assert len(env.purge_files()) == 1
        recoverer.start()
        wait_for(waiting.is_set, timeout=WAIT_S, what="the recoverer at the purge mutex")
        assert recovered == [] and len(env.purge_files()) == 1  # it waits
        holder.finish()
        recoverer.join(WAIT_S)
        assert not recoverer.is_alive()
    finally:
        holder.stop()
        recoverer.join(WAIT_S)
    assert holder.error is None, holder.error
    assert recovered == [0]
    assert env.purge_files() == [] and not env.object_path(digest).exists()
    assert env.states() == {v1: "purged"}
    assert seams == ["before"]  # the purge in flight reached its move


@pytest.mark.process
def test_purge_renews_a_stale_heartbeat_before_moving__STO_198__STO_143(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """STO-198 with a real lease: a stale own heartbeat is renewed before any move when no
    successor exists, and refused with nothing moved once a successor holds the row."""
    seams: list[str] = []
    monkeypatch.setattr(
        DirOriginalsStore, "_before_move", lambda self: seams.append("before"), raising=False
    )
    with _open_env(data_home, **timing.worker_overrides()) as env:
        lease: WorkerLease | None = None
        token = None
        try:
            beta = env.registry.create_corpus("beta")
            lease = WorkerLease(env.registry, env.cfg, holder_kind="server")  # the real verifier
            result = lease.try_acquire(beta.corpus_uid)
            assert result.state == "acquired" and result.token is not None
            token = result.token
            held = lease._held[beta.corpus_uid]
            held.stop.set()  # stall the heartbeat thread
            assert held.thread is not None
            held.thread.join(WAIT_S)
            beta_store = SqliteCorpusStore.open(beta, "write", env.cfg)  # type: ignore[arg-type]
            env.stores.append(beta_store)
            beta_env = Env(
                data_home,
                env.registry,
                env.cfg,
                beta,
                beta_store,
                DirOriginalsStore(beta_store, beta.path),
            )
            first, w1 = beta_env.stored_version(b"renewed first", "file:x", token)  # type: ignore[arg-type]
            second, w2 = beta_env.stored_version(b"refused later", "file:y", token)  # type: ignore[arg-type]

            jump = datetime.now(UTC) + timedelta(seconds=100)  # past lapse_s - heartbeat_s
            monkeypatch.setattr(lease_module, "_wall_now", lambda: jump)
            report = beta_env.originals.purge([first.content_sha256], lease=token)
            assert report.purged == (first.content_sha256,)
            beat = _lease_row(data_home, beta.corpus_uid)
            assert beat[2] == to_utc_text(jump)  # renewed before the purge went on
            assert seams == ["before"]

            later = jump + timedelta(seconds=100)
            monkeypatch.setattr(lease_module, "_wall_now", lambda: later)
            _registry_sql(
                data_home,
                "UPDATE worker_leases SET holder_id = 'wk_successor', generation = ?,"
                " heartbeat_at = ? WHERE corpus_uid = ?",
                (token.generation + 1, to_utc_text(later), beta.corpus_uid),
            )
            with pytest.raises(LeaseLost):
                beta_env.originals.purge([second.content_sha256], lease=token)
            assert seams == ["before"]  # nothing reached the move
            assert beta_env.object_path(second.content_sha256).read_bytes() == b"refused later"
            assert beta_env.purge_files() == []
            assert beta_env.states() == {w1: "purged", w2: "stored"}
            assert lease.lost(token) is True
        finally:
            if lease is not None and token is not None:
                try:
                    lease.release(token)
                except Exception:  # noqa: BLE001
                    pass


def _lease_row(data_home: Path, uid: str) -> tuple:
    conn = sqlite3.connect(data_home / "registry.db", timeout=30)
    try:
        return conn.execute(
            "SELECT holder_id, generation, heartbeat_at FROM worker_leases WHERE corpus_uid = ?",
            (uid,),
        ).fetchone()
    finally:
        conn.close()


def _registry_sql(data_home: Path, sql: str, params: tuple) -> None:
    conn = sqlite3.connect(data_home / "registry.db", timeout=30)
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


# --- error classes at the purge and recover boundaries ----------------------------------------


def test_purge_error_classes__STO_143__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Disk full in the row transaction: handled as `LeaseLost` for the files (moved back) and
    re-raised. A sharing error in a move: retried, then the object is reported failed with its
    file and row. A moved file that cannot be deleted after the commit: left for
    `recover_moved`, not counted in `bytes_freed`, listed by `moved_pending`."""
    monkeypatch.setattr(durable, "_sleep", lambda seconds: None)
    monkeypatch.setattr(originals_module, "_sleep", lambda seconds: None)
    put, v1 = env.stored_version(b"disk full", "file:a")
    digest = put.content_sha256

    def full(**kwargs: object) -> None:
        raise make_error("STO_DISK_FULL")

    with monkeypatch.context() as patch:
        patch.setattr(env.store, "write", full)
        with pytest.raises(RagError) as info:
            env.originals.purge([digest], lease=A)
    assert info.value.code == "STO_DISK_FULL"
    assert env.object_path(digest).read_bytes() == b"disk full" and env.purge_files() == []
    assert env.originals_rows() == [digest] and env.states() == {v1: "stored"}

    stuck, v2 = env.stored_version(b"held open elsewhere", "file:b")
    stuck_path = env.object_path(stuck.content_sha256)
    real_replace = os.replace
    attempts: list[int] = []

    def sharing(src: object, dst: object) -> None:
        if Path(src) == stuck_path:  # type: ignore[arg-type]
            attempts.append(1)
            raise PermissionError("sharing violation")
        real_replace(src, dst)  # type: ignore[arg-type]

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", sharing)
        report = env.originals.purge([digest, stuck.content_sha256], lease=A)
    assert len(attempts) == durable.REPLACE_RETRIES + 1  # the file retry rule
    assert report.purged == (digest,) and report.failed == (stuck.content_sha256,)
    assert report.bytes_freed == len(b"disk full")
    assert stuck_path.read_bytes() == b"held open elsewhere"
    assert env.originals_rows() == [stuck.content_sha256]
    assert env.states() == {v1: "purged", v2: "stored"}

    real_unlink = originals_module._unlink

    def refuse_moved(path: Path) -> None:
        if path.name.startswith("purge-"):
            raise PermissionError("sharing violation")
        real_unlink(path)

    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.originals")
    caplog.clear()
    with monkeypatch.context() as patch:
        patch.setattr(originals_module, "_unlink", refuse_moved)
        report = env.originals.purge([stuck.content_sha256], lease=A)
    assert report.purged == (stuck.content_sha256,) and report.bytes_freed == 0
    assert env.originals_rows() == [] and env.states() == {v1: "purged", v2: "purged"}
    pending = env.originals.moved_pending()
    assert [m.content_sha256 for m in pending] == [stuck.content_sha256]
    warned = [
        r.getMessage()
        for r in caplog.records
        if r.name == "retrellysrag.storage.originals" and r.levelno == logging.WARNING
    ]
    assert warned == ["a moved original could not be deleted; recover_moved will"]
    # The next `recover_moved` deletes it: its content has no `stored` version.
    assert env.originals.recover_moved(A) == 0
    assert env.originals.moved_pending() == [] and not stuck_path.exists()


def test_recover_moved_error_classes__STO_143(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A file that still fails after the retry rule is logged with its hash, left and skipped;
    the call goes on. (The database errors are in the two `busy` tests below.)"""
    monkeypatch.setattr(durable, "_sleep", lambda seconds: None)
    monkeypatch.setattr(originals_module, "_sleep", lambda seconds: None)
    one, _ = env.stored_version(b"first object", "file:a")
    two, _ = env.stored_version(b"second object", "file:b")
    moved_one = _crash_after_move(env, one.content_sha256)
    _crash_after_move(env, two.content_sha256)

    real_place = originals_module._place

    def refuse_one(src: Path, dst: Path) -> None:
        if src == moved_one:
            raise PermissionError("sharing violation")
        real_place(src, dst)

    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.originals")
    with monkeypatch.context() as patch:
        patch.setattr(originals_module, "_place", refuse_one)
        assert env.originals.recover_moved(A) == 1
    assert moved_one.exists()  # left in place, still listed
    assert [m.content_sha256 for m in env.originals.moved_pending()] == [one.content_sha256]
    assert env.object_path(two.content_sha256).read_bytes() == b"second object"
    assert any(one.content_sha256 in r.getMessage() for r in caplog.records)
    assert env.originals.recover_moved(A) == 1  # the sharing error has cleared
    assert env.object_path(one.content_sha256).read_bytes() == b"first object"
    assert env.originals.moved_pending() == []


# --- R11-F2: the busy database at `recover_moved` (the real fence read and the real lock) ------


def _genuine_busy_error(db: Path) -> sqlite3.OperationalError:
    """A `SQLITE_BUSY` error as SQLite raises it: a second connection's write lock refused."""
    holder = sqlite3.connect(db, isolation_level=None, timeout=0)
    other = sqlite3.connect(db, isolation_level=None, timeout=0)
    try:
        holder.execute("BEGIN IMMEDIATE")
        try:
            other.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            return exc
        raise AssertionError("a second write lock was granted")
    finally:
        holder.execute("ROLLBACK")
        other.close()
        holder.close()


class _FenceReadFails:
    """The store's connection, except that the fence `SELECT` raises `error`.

    In WAL mode no lock held by another connection makes a read busy (a write lock does not
    block readers, and `locking_mode = EXCLUSIVE` cannot be taken while the store is open), so
    the fence read's busy error is raised by its statement on the real connection: the read
    transaction, `_fence`, `fence_check` and `recover_moved` all run as in production."""

    def __init__(self, real: sqlite3.Connection, error: sqlite3.Error) -> None:
        self._real = real
        self._error = error

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        if "CAST(value AS INTEGER) = ?" in sql:  # the fence read (STO-197)
            raise self._error
        return self._real.execute(sql, params)


def test_recover_moved_busy_fence_read_touches_nothing__STO_143(env: Env) -> None:
    put, _ = env.stored_version(b"moved by a crash", "file:a")
    moved = _crash_after_move(env, put.content_sha256)
    real = env.store._conn
    assert real is not None
    busy = _genuine_busy_error(env.record.path / "corpus.db")
    assert busy.sqlite_errorname == "SQLITE_BUSY"
    corrupt = sqlite3.DatabaseError("database disk image is malformed")
    try:
        env.store._conn = _FenceReadFails(real, busy)  # type: ignore[assignment]
        assert env.originals.recover_moved(A) == 0  # logged, nothing touched, lease kept
        assert moved.exists() and not env.object_path(put.content_sha256).exists()
        env.store._conn = _FenceReadFails(real, corrupt)  # type: ignore[assignment]
        with pytest.raises(RagError) as info:
            env.originals.recover_moved(A)
        assert info.value.code == "STO_DB_CORRUPT"
        assert moved.exists()
    finally:
        env.store._conn = real
    assert env.originals.recover_moved(A) == 1


def test_recover_moved_busy_write_lock_touches_nothing__STO_143(data_home: Path) -> None:
    """A put-back is decided under the database write lock (R11-F3). Another connection
    holding that lock, with the busy timeout short: `STO_DB_BUSY`, logged, nothing touched,
    0 returned, the lease kept."""
    with _open_env(data_home, data__sqlite__busy_timeout_ms=50) as env:
        put, _ = env.stored_version(b"moved by a crash", "file:a")
        moved = _crash_after_move(env, put.content_sha256)
        writer = sqlite3.connect(env.record.path / "corpus.db", isolation_level=None, timeout=0)
        try:
            writer.execute("BEGIN IMMEDIATE")
            assert env.originals.recover_moved(A) == 0
            assert moved.exists() and not env.object_path(put.content_sha256).exists()
        finally:
            writer.execute("ROLLBACK")
            writer.close()
        assert env.originals.recover_moved(A) == 1
        assert env.object_path(put.content_sha256).read_bytes() == b"moved by a crash"


# --- R11-F3: a superseded holder never puts back the current holder's purge ------------------


def test_superseded_recover_leaves_successor_purge__STO_143__STO_343(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A's `recover_moved` passed its fence read and stalls; B acquires and moves O aside for
    its purge; A goes on. A's put-back is decided in a fenced write transaction, so it gets
    `LeaseLost` and leaves B's moved file; B commits and frees O."""
    data = b"secret original"
    put, v1 = env.stored_version(data, "file:a")
    digest = put.content_sha256
    _own_mutexes(monkeypatch)
    a = Staged(env, ("fence",), lambda o: o.recover_moved(A))
    b = Staged(env, ("after_move",), lambda o: o.purge([digest], lease=B))
    try:
        a.start().wait("fence")
        _set_fence(env.store, B.generation)  # B acquires
        b.start().wait("after_move")  # B moved O aside, before its commit
        moved = env.purge_files()
        assert len(moved) == 1
        a.go("fence")
        a.join()
        assert moved[0].exists() and not env.object_path(digest).exists()  # A left it
        b.go("after_move")
        b.join()
    finally:
        a.stop()
        b.stop()
    assert type(a.error) is LeaseLost, a.error
    assert b.error is None, b.error
    assert b.result == PurgeReport((digest,), (), len(data))
    assert not env.object_path(digest).exists()
    assert env.purge_files() == []
    assert env.originals_rows() == [] and env.states() == {v1: "purged"}
    assert env.events() == {v1: {"content_sha256": digest, "bytes_freed": len(data)}}


def test_superseded_move_is_taken_by_successor_purge__STO_143__STO_343(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A's purge passed its fence read and stalls; B acquires, B's purge runs its
    `recover_moved` (nothing yet); then A moves O aside, before B's move. B finds O missing,
    puts A's moved file back through `recover_moved` and moves O itself; A's refused
    transaction finds its moved file gone. O is freed, never put back with no row."""
    data = b"secret original"
    put, v1 = env.stored_version(data, "file:a")
    digest = put.content_sha256
    _own_mutexes(monkeypatch)
    a = Staged(env, ("fence", "after_move"), lambda o: o.purge([digest], lease=A))
    b = Staged(env, ("before_move",), lambda o: o.purge([digest], lease=B))
    try:
        a.start().wait("fence")
        _set_fence(env.store, B.generation)  # B acquires
        b.start().wait("before_move")  # B read the fence and ran recover_moved
        a.go("fence")
        a.wait("after_move")  # A moved O aside
        assert len(env.purge_files()) == 1 and not env.object_path(digest).exists()
        b.go("before_move")
        b.join()
        a.go("after_move")
        a.join()
    finally:
        a.stop()
        b.stop()
    assert type(a.error) is LeaseLost, a.error
    assert b.error is None, b.error
    assert b.result == PurgeReport((digest,), (), len(data))
    assert not env.object_path(digest).exists()
    assert env.purge_files() == []
    assert env.originals_rows() == [] and env.states() == {v1: "purged"}
    assert env.events() == {v1: {"content_sha256": digest, "bytes_freed": len(data)}}


# --- R11-F1: the guards of choice 3, each with a test that fails without it ------------------


def test_release_rereads_holders_in_its_transaction__STO_143(env: Env) -> None:
    """A version takes O as `stored` after release's move, before its transaction (an
    in-process document commit whose `record` check ran before the move). The transaction
    re-reads the holders: v1 is `purged` with `bytes_freed` 0, O keeps its row and goes back
    to its path (step 4)."""
    put, v1 = env.stored_version(b"expiring", "file:a")
    digest = put.content_sha256
    added: list[str] = []

    def commit_new_version() -> None:
        assert env.purge_files() != []  # O is moved aside
        with env.store.write(name="doc", lease=A, content=True) as txn:
            _, v9 = add_version(txn, env.record.corpus_uid, "file:new", digest, 8)
            txn.execute(
                "UPDATE source_versions SET original_state = 'stored' WHERE source_version_id = ?",
                (v9,),
            )
            env.store.bump_epoch(txn, "document")
        added.append(v9)

    env.originals._after_move = commit_new_version  # type: ignore[method-assign]
    report = env.originals.release([v1], lease=A)
    (v9,) = added
    assert report == PurgeReport((), (), 0)
    assert env.states() == {v1: "purged", v9: "stored"}
    assert env.events() == {v1: {"content_sha256": digest, "bytes_freed": 0}}
    assert env.originals_rows() == [digest]
    assert env.object_path(digest).read_bytes() == b"expiring"
    assert env.purge_files() == []


def test_release_reads_fence_before_moving__STO_143__STO_197(env: Env) -> None:
    put, v1 = env.stored_version(b"to release", "file:a")
    seams: list[str] = []
    env.originals._before_move = lambda: seams.append("before")  # type: ignore[method-assign]
    _set_fence(env.store, B.generation)
    with pytest.raises(LeaseLost):
        env.originals.release([v1], lease=A)
    assert seams == []  # stopped before the move step
    assert env.purge_files() == []
    assert env.object_path(put.content_sha256).read_bytes() == b"to release"
    assert env.states() == {v1: "stored"} and env.events() == {}


@pytest.mark.parametrize("call", ["purge", "release"])
def test_purge_and_release_run_recover_moved_first__STO_143(env: Env, call: str) -> None:
    """A crash left O (being purged) and P (not) moved aside, both still `stored`. The purge
    or release runs `recover_moved` before its moves: P goes back to its path, and O is moved
    and freed with its size."""
    o_data, p_data = b"crash left", b"other object"
    o, v1 = env.stored_version(o_data, "file:a")
    p, v2 = env.stored_version(p_data, "file:b")
    _crash_after_move(env, o.content_sha256)
    _crash_after_move(env, p.content_sha256)
    if call == "purge":
        report = env.originals.purge([o.content_sha256], lease=A)
    else:
        report = env.originals.release([v1], lease=A)
    assert report == PurgeReport((o.content_sha256,), (), len(o_data))
    assert env.events() == {v1: {"content_sha256": o.content_sha256, "bytes_freed": len(o_data)}}
    assert env.object_path(p.content_sha256).read_bytes() == p_data
    assert not env.object_path(o.content_sha256).exists()
    assert env.purge_files() == []
    assert env.states() == {v1: "purged", v2: "stored"}


def test_release_failed_move_keeps_version_stored__STO_143(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """STO-143 (2): an object that cannot be moved keeps its file and its row; the named
    version holding it stays `stored` with no event, so the next expiry pass retries it."""
    monkeypatch.setattr(durable, "_sleep", lambda seconds: None)
    put, v1 = env.stored_version(b"held open", "file:a")
    path = env.object_path(put.content_sha256)
    real_replace = os.replace

    def sharing(src: object, dst: object) -> None:
        if Path(src) == path:  # type: ignore[arg-type]
            raise PermissionError("sharing violation")
        real_replace(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "replace", sharing)
    report = env.originals.release([v1], lease=A)
    assert report == PurgeReport((), (put.content_sha256,), 0)
    assert env.states() == {v1: "stored"} and env.events() == {}
    assert path.read_bytes() == b"held open"
    assert env.originals_rows() == [put.content_sha256]
    assert env.purge_files() == []
