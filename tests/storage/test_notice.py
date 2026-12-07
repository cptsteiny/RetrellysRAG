"""Epoch noticing and relocation (M1 P1 plan Task 23; STO-153, STO-154, STO-155).

Epoch raises come from `tests.support.epoch_proc bump` (another process) or a second store in
this process. The graph counter is raised by a test `UPDATE index_epoch SET graph_generation =
graph_generation + 1` inside a write that also calls `bump_epoch` (the graph tables are M5).
Every store and copy is closed before a directory is copied or moved (Windows), and the lease
of each relocation test is released in a `finally`.
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import stat
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord, EpochState
from retrellysrag.storage import notice, vecfile
from retrellysrag.storage.corpus import (
    LeaseLost,
    ReadTxn,
    SqliteCorpusStore,
    WriteTxn,
    set_lease_verifier,
)
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.notice import CorpusHandles, EpochWatch
from retrellysrag.storage.registry import SqliteRegistry
from tests.support.procs import read_line, run_py
from tests.support.store_fixtures import make_registry, read_only_file

NOW = "2026-12-01T10:00:00.000Z"
FP = "f" * 64
EPOCH_SQL = "SELECT epoch, changed_at, last_reason, graph_generation FROM index_epoch WHERE id = 1"


class Env:
    def __init__(self, data_home: Path) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(data_home)
        self.record = self.registry.create_corpus("alpha")
        self.uid = self.record.corpus_uid
        self.stores: list[SqliteCorpusStore] = []
        self.held: list[tuple[WorkerLease, object]] = []

    def store(self, mode: str = "read", record: CorpusRecord | None = None) -> SqliteCorpusStore:
        s = SqliteCorpusStore.open(record or self.record, mode, self.cfg)  # type: ignore[arg-type]
        self.stores.append(s)
        return s

    def lease(self, registry: SqliteRegistry | None = None) -> tuple[WorkerLease, object]:
        lease = WorkerLease(registry or self.registry, self.cfg, holder_kind="server")
        result = lease.try_acquire(self.uid)
        assert result.state == "acquired" and result.token is not None, result
        self.held.append((lease, result.token))
        return lease, result.token

    def close(self) -> None:
        for lease, token in self.held:
            try:
                lease.release(token)  # type: ignore[arg-type]
            except Exception:  # noqa: BLE001
                pass
        for s in self.stores:
            s.close()


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    e = Env(data_home)
    try:
        yield e
    finally:
        e.close()
        set_lease_verifier(None)


def _bump(store: SqliteCorpusStore, reason: str, *, graph: bool = False) -> int:
    with store.write(name="test_bump") as txn:
        epoch = store.bump_epoch(txn, reason)
        if graph:
            txn.execute("UPDATE index_epoch SET graph_generation = graph_generation + 1")
    return epoch


def _add_source(store: SqliteCorpusStore, uri: str) -> None:
    with store.write(name="test_source") as txn:
        txn.execute(
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            " VALUES (?, ?, 'file', 'active', ?)",
            (source_id(store.record.corpus_uid, uri), uri, NOW),
        )
        store.bump_epoch(txn, "document")


def _raw_epoch(directory: Path) -> EpochState:
    conn = sqlite3.connect(f"file:{(directory / 'corpus.db').as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute(EPOCH_SQL).fetchone()
    finally:
        conn.close()
    return EpochState(int(row[0]), str(row[1]), str(row[2]), int(row[3]))


def _writable_again(db: Path) -> None:
    """A read-only open leaves `-wal` and `-shm` with the file's read-only mode; give them
    write permission back so the registry can be written again after the window."""
    for suffix in ("-wal", "-shm"):
        side = db.with_name(db.name + suffix)
        if side.exists():
            os.chmod(side, side.stat().st_mode | stat.S_IWRITE | stat.S_IREAD)


def _sources(txn: ReadTxn) -> list[str]:
    return [str(r[0]) for r in txn.query("SELECT canonical_uri FROM sources ORDER BY 1")]


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, EpochState, EpochState]] = []

    def __call__(self, uid: str, old: EpochState, new: EpochState) -> None:
        self.calls.append((uid, old, new))


# --- STO-153, STO-154: noticing ------------------------------------------------------------


@pytest.mark.process
def test_epoch_change_runs_drop_callbacks__STO_153(env: Env) -> None:
    threads_before = set(threading.enumerate())
    watch = EpochWatch()
    recorder = Recorder()
    watch.on_change(recorder)
    store = env.store()

    def check() -> EpochState:
        statements: list[str] = []
        with store.read() as txn:
            txn._conn.set_trace_callback(statements.append)
            try:
                state = watch.check(env.uid, txn)
            finally:
                txn._conn.set_trace_callback(None)
        assert len(statements) == 1, statements  # one primary-key lookup
        assert "index_epoch" in statements[0]
        return state

    first = check()
    assert first.epoch == 1 and recorder.calls == []  # first sight calls nothing
    assert check() == first and recorder.calls == []  # no change, nothing
    proc = run_py("epoch_proc", "bump", str(env.data_home), "alpha", "document")
    try:
        assert read_line(proc) == "bumped 2"
        proc.wait(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
    third = check()
    assert third.epoch == 2 and third.last_reason == "document"
    assert recorder.calls == [(env.uid, first, third)]
    check()
    assert len(recorder.calls) == 1
    # No thread, no polling: no thread started during the test is still running. A baseline
    # set, not a count, so a daemon thread of an earlier test that ends meanwhile cannot
    # disturb it.
    started = [t for t in threading.enumerate() if t not in threads_before and t.is_alive()]
    assert started == []


def test_graph_derived_state_dropped_only_on_graph_change__STO_153(env: Env) -> None:
    watch = EpochWatch()
    every, graph = Recorder(), Recorder()
    watch.on_change(every)
    watch.on_change(graph, graph_only=True)
    reader, writer = env.store(), env.store("write")
    with reader.read() as txn:
        watch.check(env.uid, txn)
    _bump(writer, "embeddings")
    with reader.read() as txn:
        watch.check(env.uid, txn)
    assert len(every.calls) == 1 and graph.calls == []
    _bump(writer, "graph", graph=True)
    with reader.read() as txn:
        new = watch.check(env.uid, txn)
    assert new.graph_generation == 1
    assert len(every.calls) == 2 and len(graph.calls) == 1
    assert graph.calls[0][1].graph_generation == 0 and graph.calls[0][2] == new


def test_an_older_snapshot_does_not_move_the_watch_back__STO_153(env: Env) -> None:
    watch = EpochWatch()
    recorder = Recorder()
    watch.on_change(recorder)
    old_reader, reader, writer = env.store(), env.store(), env.store("write")
    with reader.read() as txn:
        watch.check(env.uid, txn)
    with old_reader.read() as old_txn:
        old_txn.query("SELECT 1 FROM index_epoch")  # the snapshot starts here
        _bump(writer, "document")
        with reader.read() as txn:
            newer = watch.check(env.uid, txn)
        assert newer.epoch == 2 and len(recorder.calls) == 1
        older = watch.check(env.uid, old_txn)  # checked after the newer one
        assert older.epoch == 1
        assert len(recorder.calls) == 1
    with reader.read() as txn:
        assert watch.check(env.uid, txn).epoch == 2
    assert len(recorder.calls) == 1  # the stored state did not go back


class StandInHolder:
    """Plugs in the way Task 18's holder does: mark on change, verify the space row's
    `file_generation` on next use, remap only when it differs."""

    def __init__(self) -> None:
        self.marked: set[str] = set()
        self.mapping: object | None = None
        self.generation: int | None = None

    def on_epoch_change(self, uid: str, old: EpochState, new: EpochState) -> None:
        self.marked.add(uid)

    def use(self, uid: str, txn: ReadTxn) -> object:
        if self.mapping is None or uid in self.marked:
            self.marked.discard(uid)
            (generation,) = txn.query(
                "SELECT file_generation FROM embedding_spaces WHERE model_fingerprint = ?",
                (FP,),
            )[0]
            if self.mapping is None or generation != self.generation:
                self.mapping, self.generation = object(), int(generation)
        return self.mapping


def test_mapped_generation_stand_in_drops_only_on_generation_change__STO_153(env: Env) -> None:
    watch = EpochWatch()
    holder = StandInHolder()
    watch.on_change(holder.on_epoch_change)
    reader, writer = env.store(), env.store("write")
    with writer.write(name="space") as txn:
        txn.execute(
            "INSERT INTO embedding_spaces (model_fingerprint, state, dim, db_dtype,"
            " fingerprint_json, file_name, file_generation, created_at)"
            " VALUES (?, 'active', 4, 'float32', '{}', ?, 1, ?)",
            (FP, f"{FP}.1.vec", NOW),
        )
        writer.bump_epoch(txn, "space")

    def use() -> object:
        with reader.read() as txn:
            watch.check(env.uid, txn)
            return holder.use(env.uid, txn)

    first = use()
    with writer.write(name="batch") as txn:
        txn.execute(
            "INSERT INTO embeddings (model_fingerprint, chunk_seq, vector, index_text_sha256,"
            " embedded_at) VALUES (?, 1, ?, ?, ?)",
            (FP, b"\0" * 16, "a" * 64, NOW),
        )
        writer.bump_epoch(txn, "embeddings")
    assert use() is first  # an embeddings batch keeps the mapping
    with writer.write(name="swap") as txn:
        txn.execute(
            "UPDATE embedding_spaces SET file_generation = 2, file_name = ?"
            " WHERE model_fingerprint = ?",
            (f"{FP}.2.vec", FP),
        )
        writer.bump_epoch(txn, "generation")
    second = use()
    assert second is not first and holder.generation == 2
    assert use() is second


def test_failing_callback_does_not_hide_the_change__STO_153(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    watch = EpochWatch()

    def failing_drop(uid: str, old: EpochState, new: EpochState) -> None:
        raise ValueError("cache broke")

    recorder = Recorder()
    watch.on_change(failing_drop)
    watch.on_change(recorder)
    reader, writer = env.store(), env.store("write")
    with reader.read() as txn:
        watch.check(env.uid, txn)
    _bump(writer, "document")
    with caplog.at_level(logging.WARNING, logger="retrellysrag.storage.notice"):
        with reader.read() as txn:
            watch.check(env.uid, txn)
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert env.uid in warnings[0].getMessage()
        assert "failing_drop" in warnings[0].getMessage()
        assert len(recorder.calls) == 1  # the second callback still ran
        with reader.read() as txn:
            watch.check(env.uid, txn)
        assert len(recorder.calls) == 1  # the state was updated: nothing the next time
        assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


# --- STO-155: set_corpus_path --------------------------------------------------------------


@pytest.mark.process
def test_set_corpus_path_raises_relocated_last__STO_155(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = env.record.path
    seen_at_raise: list[tuple[str, Path]] = []
    real_bump = SqliteCorpusStore.bump_epoch

    def spy_bump(self: SqliteCorpusStore, txn: WriteTxn, reason: str) -> int:
        # What another process re-reading the registry would find when it sees this raise.
        seen_at_raise.append((reason, make_registry(env.data_home)[0].corpus_dir(env.uid)))
        return real_bump(self, txn, reason)

    monkeypatch.setattr(SqliteCorpusStore, "bump_epoch", spy_bump)
    b = env.data_home / "corpora" / "alpha.r1"
    shutil.copytree(a, b)  # no store open
    lease, stale = env.lease()
    lease.release(stale)  # type: ignore[arg-type]
    _, token = env.lease()
    assert token.generation == stale.generation + 1  # type: ignore[attr-defined]
    epoch_before = _raw_epoch(a)
    b_bytes = (b / "corpus.db").read_bytes()

    # A stale lease: LeaseLost before anything is written.
    with pytest.raises(LeaseLost):
        env.registry.set_corpus_path(env.uid, b, lease=stale)  # type: ignore[arg-type]
    assert env.registry.get_corpus(env.uid).path == a
    assert _raw_epoch(a) == epoch_before

    # A directory holding another corpus, or none: STO_NOT_OUR_DB, nothing changes.
    other = env.registry.create_corpus("beta")
    for wrong in (other.path, env.data_home / "corpora" / "nothing-here"):
        with pytest.raises(RagError) as exc_info:
            env.registry.set_corpus_path(env.uid, wrong, lease=token)  # type: ignore[arg-type]
        assert exc_info.value.code == "STO_NOT_OUR_DB"
    assert env.registry.get_corpus(env.uid).path == a
    assert _raw_epoch(a) == epoch_before

    # The lease is required.
    with pytest.raises(TypeError):
        env.registry.set_corpus_path(env.uid, b)  # type: ignore[call-arg]

    # A read-only registry refuses.
    if not (os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() == 0):
        with read_only_file(env.data_home / "registry.db"):
            ro, _ = make_registry(env.data_home)
            with pytest.raises(RagError) as exc_info:
                ro.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
            assert exc_info.value.code == "STO_REGISTRY_READONLY"
        _writable_again(env.data_home / "registry.db")
        assert env.registry.get_corpus(env.uid).path == a
        assert _raw_epoch(a) == epoch_before

    out = env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
    assert out.path == Path(os.path.abspath(b)) and out.location_kind == "home"
    assert out.corpus_uid == env.uid and out.corpus_id == "alpha"
    row = env.registry.get_corpus(env.uid)
    assert row.path == out.path and row.location_kind == "home"
    after = _raw_epoch(a)
    assert after.epoch == epoch_before.epoch + 1
    assert after.last_reason == "relocated"
    assert after.graph_generation == epoch_before.graph_generation
    assert (b / "corpus.db").read_bytes() == b_bytes  # nothing written to the new database
    assert a.is_dir()  # the old directory stays
    # The raise is the last write: the registry already named B when it was made.
    assert seen_at_raise == [("relocated", out.path)]


# --- STO-155: a process reopens at the new path --------------------------------------------


def _copy_with_extra_source(env: Env, target: Path) -> CorpusRecord:
    """A has one source; B is a copy of A with one more (every store closed)."""
    writer = SqliteCorpusStore.open(env.record, "write", env.cfg)
    try:
        _add_source(writer, "file:one")
    finally:
        writer.close()
    shutil.copytree(env.record.path, target)
    record_b = replace(env.record, path=target)
    writer = SqliteCorpusStore.open(record_b, "write", env.cfg)
    try:
        _add_source(writer, "file:two")
    finally:
        writer.close()
    return record_b


class OpenSpy:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.opened: list[SqliteCorpusStore] = []
        real = notice._open_store

        def spy(record: CorpusRecord, cfg: ConfigService) -> SqliteCorpusStore:
            store = real(record, cfg)
            self.opened.append(store)
            return store

        monkeypatch.setattr(notice, "_open_store", spy)


@pytest.mark.process
def test_process_reopens_at_new_path_after_relocation__STO_155(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = env.record.path
    b = tmp_path / "elsewhere" / "alpha"
    _copy_with_extra_source(env, b)
    spy = OpenSpy(monkeypatch)
    watch = EpochWatch()
    told: list[str] = []
    watch.on_relocated(told.append)
    handles = CorpusHandles(env.registry, env.cfg, watch)
    try:
        with handles.reading(env.uid) as in_flight:
            assert _sources(in_flight) == ["file:one"]
            assert len(spy.opened) == 1
            old_store = spy.opened[0]
            assert old_store.record.path == a
            # Another process relocates the corpus, holding the lease.
            other, _ = make_registry(env.data_home)
            _, token = env.lease(other)
            out = other.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
            assert out.location_kind == "external"
            assert _sources(in_flight) == ["file:one"]  # the query in flight stays on A
            with handles.reading(env.uid) as txn:
                assert _sources(txn) == ["file:one", "file:two"]  # B
            assert spy.opened[-1].record.path == Path(os.path.abspath(b))
            assert told == [env.uid]
            assert old_store._conn is not None  # its reader has not left
            assert _sources(in_flight) == ["file:one"]
        assert old_store._conn is None  # closed once the in-flight query left
        opened = len(spy.opened)
        for _ in range(3):
            with handles.reading(env.uid) as txn:
                assert _sources(txn) == ["file:one", "file:two"]
        assert len(spy.opened) == opened  # B reopens nothing
        assert told == [env.uid]
        assert all(s._conn is None for s in spy.opened if s.record.path == a)
    finally:
        handles.close()
    assert all(s._conn is None for s in spy.opened)


@pytest.mark.process
def test_moved_directory_carrying_relocated_does_not_loop__STO_155(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = env.record.path
    b = env.data_home / "corpora" / "alpha-moved"
    spy = OpenSpy(monkeypatch)
    watch = EpochWatch()
    told: list[str] = []
    watch.on_relocated(told.append)
    handles = CorpusHandles(env.registry, env.cfg, watch)
    try:
        with handles.reading(env.uid) as txn:
            assert watch.check(env.uid, txn).last_reason == "created"
        handles.close()  # nothing of A stays open while it is moved (Windows)
        shutil.copytree(a, b)
        lease, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        lease.release(token)  # type: ignore[arg-type]
        env.held.clear()
        shutil.rmtree(b)
        shutil.move(str(a), str(b))  # B's database now reads `relocated` as its last reason
        assert _raw_epoch(b).last_reason == "relocated"
        before = len(spy.opened)
        for _ in range(3):
            with handles.reading(env.uid) as txn:
                assert watch.check(env.uid, txn).last_reason == "relocated"
        assert len(spy.opened) == before + 1  # one open at B, then nothing
        assert spy.opened[-1].record.path == Path(os.path.abspath(b))
        assert told == [env.uid]
    finally:
        handles.close()
    # First sight of a database carrying `relocated`, in a fresh process state: one open.
    fresh_watch = EpochWatch()
    fresh = CorpusHandles(env.registry, env.cfg, fresh_watch)
    try:
        before = len(spy.opened)
        for _ in range(3):
            with fresh.reading(env.uid):
                pass
        assert len(spy.opened) == before + 1
    finally:
        fresh.close()


@pytest.mark.process
def test_stores_are_per_thread_and_retired_ones_close_on_their_thread__STO_155(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = tmp_path / "elsewhere" / "alpha"
    _copy_with_extra_source(env, b)
    spy = OpenSpy(monkeypatch)
    watch = EpochWatch()
    handles = CorpusHandles(env.registry, env.cfg, watch)

    def query() -> list[str]:
        with handles.reading(env.uid) as txn:
            return _sources(txn)

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        assert pool.submit(query).result(timeout=60) == ["file:one"]
        assert query() == ["file:one"]
        assert len(spy.opened) == 2  # one store per thread
        worker_store = spy.opened[0]
        lease, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        assert query() == ["file:one", "file:two"]  # this thread notices and reopens
        assert worker_store._conn is not None  # idle on the other thread
        assert pool.submit(query).result(timeout=60) == ["file:one", "file:two"]
        assert worker_store._conn is None  # closed by its own thread at its next query
    finally:
        pool.submit(handles.close).result(timeout=60)
        pool.shutdown(wait=True)
        handles.close()
    assert all(s._conn is None for s in spy.opened)


# --- error boundary ------------------------------------------------------------------------


def _relocated_env(env: Env, tmp_path: Path) -> tuple[Path, CorpusHandles, list[str]]:
    b = tmp_path / "elsewhere" / "alpha"
    _copy_with_extra_source(env, b)
    watch = EpochWatch()
    told: list[str] = []
    watch.on_relocated(told.append)
    return b, CorpusHandles(env.registry, env.cfg, watch), told


@pytest.mark.process
def test_registry_read_failure_keeps_the_store_and_retries__STO_155(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    b, handles, told = _relocated_env(env, tmp_path)
    try:
        with handles.reading(env.uid) as txn:
            assert _sources(txn) == ["file:one"]
        _, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        real = env.registry.get_corpus

        def busy(key: str) -> CorpusRecord:
            raise make_error("STO_DB_BUSY")

        monkeypatch.setattr(env.registry, "get_corpus", busy)
        with caplog.at_level(logging.WARNING, logger="retrellysrag.storage.notice"):
            with handles.reading(env.uid) as txn:
                assert _sources(txn) == ["file:one"]  # the current store stays in use
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1 and env.uid in warnings[0].getMessage()
        assert told == [env.uid]
        monkeypatch.setattr(env.registry, "get_corpus", real)
        with handles.reading(env.uid) as txn:  # the next query tries again
            assert _sources(txn) == ["file:one", "file:two"]
    finally:
        handles.close()


@pytest.mark.process
def test_open_failure_at_new_path_raises_then_retries__STO_155(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    b, handles, _ = _relocated_env(env, tmp_path)
    real = notice._open_store
    failures: list[Path] = []

    def flaky(record: CorpusRecord, cfg: ConfigService) -> SqliteCorpusStore:
        if record.path != env.record.path and not failures:
            failures.append(record.path)
            raise make_error("STO_DB_BUSY")
        return real(record, cfg)

    monkeypatch.setattr(notice, "_open_store", flaky)
    try:
        with handles.reading(env.uid) as txn:
            assert _sources(txn) == ["file:one"]
        _, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        with pytest.raises(RagError) as exc_info:
            with handles.reading(env.uid):
                pytest.fail("the reading must raise the open error")
        assert exc_info.value.code == "STO_DB_BUSY"
        assert failures == [Path(os.path.abspath(b))]
        with handles.reading(env.uid) as txn:  # the next query opens it
            assert _sources(txn) == ["file:one", "file:two"]
    finally:
        handles.close()


@pytest.mark.process
def test_vector_file_holder_plugs_into_the_watch__STO_153(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The engine's wiring of Task 18's holder: `on_epoch_change` marks the corpus for a
    recheck at each change; `forget_corpus` drops its mappings on relocation."""
    marked: list[str] = []
    forgotten: list[str] = []
    monkeypatch.setattr(vecfile.CACHE, "mark_recheck", marked.append)
    monkeypatch.setattr(vecfile.CACHE, "forget", lambda uid, fp=None: forgotten.append(uid))
    b = tmp_path / "elsewhere" / "alpha"
    _copy_with_extra_source(env, b)
    watch = EpochWatch()
    watch.on_change(vecfile.on_epoch_change)
    watch.on_relocated(vecfile.forget_corpus)
    handles = CorpusHandles(env.registry, env.cfg, watch)
    writer = env.store("write")
    try:
        with handles.reading(env.uid):
            pass
        assert marked == [] and forgotten == []
        _bump(writer, "embeddings")
        with handles.reading(env.uid):
            pass
        assert marked == [env.uid] and forgotten == []
        _, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        with handles.reading(env.uid):
            pass
        assert forgotten == [env.uid] and marked == [env.uid, env.uid]
    finally:
        handles.close()


@pytest.mark.process
def test_a_reading_on_a_store_retired_before_its_check_does_not_record_it__STO_155(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reading takes a store of A; before its check, another reading notices the relocation
    and records B's state. The first must not record A's (higher) epoch over B's, or B's
    next raises would look older and call nothing."""
    b, handles, _ = _relocated_env(env, tmp_path)
    writer_a = env.store("write")
    for _ in range(5):
        _bump(writer_a, "document")  # A's epoch now well above B's
    watch = handles._watch
    changes = Recorder()
    watch.on_change(changes)
    try:
        with handles.reading(env.uid) as txn:
            assert _sources(txn) == ["file:one"]
        _, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        real_take = handles._take
        inner: list[list[str]] = []

        def take_then_race(uid: str):  # type: ignore[no-untyped-def]
            taken = real_take(uid)
            if not inner:
                inner.append([])  # once: another reading notices the relocation first
                with handles.reading(uid) as txn:
                    inner[0] = _sources(txn)
            return taken

        monkeypatch.setattr(handles, "_take", take_then_race)
        with handles.reading(env.uid) as txn:
            assert _sources(txn) == ["file:one", "file:two"]  # ran again at B
        assert inner == [["file:one", "file:two"]]
        monkeypatch.setattr(handles, "_take", real_take)
        before = len(changes.calls)
        writer_b = env.store("write", replace(env.record, path=Path(os.path.abspath(b))))
        _bump(writer_b, "document")
        with handles.reading(env.uid):
            pass
        assert len(changes.calls) == before + 1  # B's raise is seen
        assert changes.calls[-1][2].epoch == _raw_epoch(b).epoch
    finally:
        handles.close()


# --- STO-155: stores of threads that ended (review R10-N3) ---------------------------------


def _read_on_a_thread(handles: CorpusHandles, uid: str) -> list[str]:
    out: list[list[str]] = []

    def query() -> None:
        with handles.reading(uid) as txn:
            out.append(_sources(txn))

    thread = threading.Thread(target=query, name="short-lived-reader")
    thread.start()
    thread.join(60)
    assert not thread.is_alive()
    return out[0]


def _wait_closed(stores: list[SqliteCorpusStore], timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while any(s._conn is not None for s in stores):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


@pytest.mark.process
def test_close_reaches_the_stores_of_threads_that_ended__STO_155(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10-N3: a store left idle by a thread that has ended is closed: no connection of it
    outlives `close()`, and a later thread never reuses it (the old `-wal` and `-shm` and, on
    Windows, the directory are free)."""
    b = tmp_path / "elsewhere" / "alpha"
    _copy_with_extra_source(env, b)
    spy = OpenSpy(monkeypatch)
    handles = CorpusHandles(env.registry, env.cfg, EpochWatch())
    try:
        assert _read_on_a_thread(handles, env.uid) == ["file:one"]
        assert len(spy.opened) == 1
        first = spy.opened[0]
        handles.close()  # on this thread, which never read
        assert _wait_closed([first]), "the ended thread's store is still open"

        # A store retired by a relocation while its thread is gone is closed too.
        assert _read_on_a_thread(handles, env.uid) == ["file:one"]
        second = spy.opened[-1]
        assert second is not first
        lease, token = env.lease()
        env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        with handles.reading(env.uid) as txn:  # this thread notices and reopens at B
            assert _sources(txn) == ["file:one", "file:two"]
        assert _wait_closed([second]), "the retired store of the ended thread is still open"
    finally:
        handles.close()
    assert _wait_closed(spy.opened)


# --- STO-155: a failed last step of set_corpus_path is repairable (review R10-N2) -----------


@pytest.mark.process
def test_set_corpus_path_retry_raises_relocated_on_the_old_path__STO_155(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10-N2: when the `relocated` raise on A fails after the registry already names B, the
    caller's retry with `previous_path=A` raises it on A (and writes nothing else), so a reader
    that has A open notices and reopens at B."""
    a = env.record.path
    b = env.data_home / "corpora" / "alpha.r1"
    shutil.copytree(a, b)  # no store open
    b_bytes = (b / "corpus.db").read_bytes()
    watch = EpochWatch()
    handles = CorpusHandles(env.registry, env.cfg, watch)
    real_bump = SqliteCorpusStore.bump_epoch
    failed: list[str] = []

    def failing_once(self: SqliteCorpusStore, txn: WriteTxn, reason: str) -> int:
        if reason == "relocated" and not failed:
            failed.append(reason)
            raise make_error("STO_DISK_FULL")  # the old database cannot be written now
        return real_bump(self, txn, reason)

    try:
        with handles.reading(env.uid) as txn:
            assert watch.check(env.uid, txn).last_reason == "created"
        _, token = env.lease()
        monkeypatch.setattr(SqliteCorpusStore, "bump_epoch", failing_once)
        with pytest.raises(RagError) as exc_info:
            env.registry.set_corpus_path(env.uid, b, lease=token)  # type: ignore[arg-type]
        assert exc_info.value.code == "STO_DISK_FULL"
        assert env.registry.get_corpus(env.uid).path == Path(os.path.abspath(b))
        before = _raw_epoch(a)
        assert before.last_reason != "relocated"

        # Misuse is refused before anything is written.
        other = env.registry.create_corpus("beta")
        with pytest.raises(RagError) as wrong:
            env.registry.set_corpus_path(env.uid, b, lease=token, previous_path=other.path)  # type: ignore[arg-type]
        assert wrong.value.code == "STO_NOT_OUR_DB"
        with pytest.raises(ValueError):
            env.registry.set_corpus_path(env.uid, b, lease=token, previous_path=b)  # type: ignore[arg-type]
        assert _raw_epoch(a) == before

        out = env.registry.set_corpus_path(env.uid, b, lease=token, previous_path=a)  # type: ignore[arg-type]
        assert out.path == Path(os.path.abspath(b))
        after = _raw_epoch(a)
        assert after.last_reason == "relocated" and after.epoch == before.epoch + 1
        assert (b / "corpus.db").read_bytes() == b_bytes  # nothing written to B
        assert env.registry.get_corpus(env.uid).path == out.path

        with handles.reading(env.uid) as txn:  # the reader of A notices and reopens at B
            assert txn.query("SELECT 1")  # runs at B
        with handles.reading(env.uid) as txn:
            state = watch.check(env.uid, txn)
        assert state == _raw_epoch(b)
    finally:
        handles.close()
