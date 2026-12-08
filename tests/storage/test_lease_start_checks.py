"""The checks of acquire step 6 that Task 21 registers (M1 P1 plan Task 21; spec 02 STO-097,
STO-111, STO-113, STO-115, STO-116, STO-143, STO-195, STO-255, STO-257, STO-279, STO-283,
STO-288, STO-343).

The checks run through a real `WorkerLease.try_acquire` with `register_lease_hooks` applied,
or through the worker loop, whose runner registers them where it builds its lease, with the
timings of `tests/support/timing.py`. Jobs run through the worker loop in this process. Every
child tree is stopped and every lease released in `finally`; waits are `wait_for` on a row, a
file or a child's line, and a negative check counts the worker loop's passes (I1 plan choice 5).
"""

from __future__ import annotations

import errno
import hashlib
import io
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from retrellysrag.engine.jobkinds import production_kinds
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import sha256_hex, uuid7
from retrellysrag.storage import maintenance as maintenance_module
from retrellysrag.storage import originals as originals_module
from retrellysrag.storage import rebuild as rebuild_module
from retrellysrag.storage import vecfile
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.jobs import PRIORITY_BACKGROUND, LeaseToken, SqliteJobQueue, row_estimate
from retrellysrag.storage.keyword import REBUILD_STATE_KEY, SqliteKeywordIndex
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.maintenance import Maintenance
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.originals import DirOriginalsStore
from retrellysrag.storage.protocols import VectorRow
from retrellysrag.storage.rebuild import (
    enqueue_collect_orphans,
    enqueue_keyword_rebuild,
    rebuild_keyword_index_job,
    register_lease_hooks,
)
from tests.storage.test_rebuild import (
    BASE,
    FP,
    WAIT_S,
    KEnv,
    block_text,
    job_of,
    migrations_with_rebuild,
    rowids,
    run_job,
    scored,
    spy_checkpoints,
    table_names,
    use_scripts,
    worker_run,
)
from tests.support import records, timing
from tests.support.lease_kit import WorkerSteps
from tests.support.originals_fixtures import add_version
from tests.support.procs import read_line, send_line, stop, suspend_tree, wait_for
from tests.support.procs import run_py as start_child
from tests.support.schema_fixtures import add_source, m0_scripts
from tests.tiers.test_indexing import make_artifact

REAL_PLACE = originals_module._place


@pytest.fixture(autouse=True)
def _clean_verifier() -> Iterator[None]:
    set_lease_verifier(lambda token: True)
    vecfile.CACHE.clear()
    yield
    vecfile.CACHE.clear()
    set_lease_verifier(None)


class LEnv(KEnv):
    """A corpus and a `WorkerLease` of this process with Task 21's hooks registered."""

    def __init__(self, data_home: Path, corpus_id: str = "alpha", **overrides: object) -> None:
        merged = {**timing.worker_overrides(), **overrides}
        super().__init__(data_home, corpus_id, **merged)
        self.leases: list[WorkerLease] = []
        self.tokens: list[tuple[WorkerLease, LeaseToken]] = []

    def lease(self, *, collect_tmp: bool = True) -> WorkerLease:
        lease = WorkerLease(self.registry, self.cfg, holder_kind="worker")
        if collect_tmp:  # M0's worker installs these first (STO-190 step 6)
            lease.on_acquire.append(Maintenance(self.registry, self.cfg).collect_tmp_hook)
        register_lease_hooks(lease, self.registry, self.cfg)
        self.leases.append(lease)
        return lease

    def acquire(self, lease: WorkerLease, corpus_uid: str | None = None) -> LeaseToken | None:
        result = lease.try_acquire(corpus_uid or self.uid)
        if result.token is not None:
            self.tokens.append((lease, result.token))
        return result.token

    def release_all(self) -> None:
        for lease, token in self.tokens:
            try:
                lease.release(token)
            except Exception:  # noqa: BLE001 - cleanup
                pass
        self.tokens.clear()

    def as_test_holder(self) -> None:
        """Write as the test's stand-in holder again: the token of the corpus's current fence,
        accepted by an accepting verifier (a `WorkerLease` installs the real one)."""
        fence = int(self.one("SELECT value FROM corpus_meta WHERE key = 'lease_generation'"))
        self.token = LeaseToken(self.uid, "holder", fence)
        set_lease_verifier(lambda token: True)

    def jobs(self, kind: str) -> list[tuple[str, str]]:
        return [
            (str(r[0]), str(r[1]))
            for r in self.rows(
                "SELECT job_id, state FROM jobs WHERE kind = ? ORDER BY created_at", (kind,)
            )
        ]

    def close(self) -> None:
        self.release_all()
        super().close()


@pytest.fixture
def make_lenv(data_home: Path) -> Iterator[Callable[..., LEnv]]:
    made: list[LEnv] = []

    def factory(corpus_id: str = "alpha", **overrides: object) -> LEnv:
        env = LEnv(data_home, corpus_id, **overrides)
        made.append(env)
        return env

    yield factory
    for env in made:
        env.close()


# --- STO-097, STO-255, STO-257, STO-283: keyword checks ---------------------------------------


@pytest.mark.process
def test_keyword_options_change_enqueues_one_rebuild__STO_097(
    make_lenv: Callable[..., LEnv],
) -> None:
    env = make_lenv()
    docs = env.seed(3, 10, table_docs=2)
    with env.store.write(name="test.prefix") as txn:
        make_artifact(txn, "context_prefix", [docs[2].chunks[0].chunk_id], "pfx")
        env.store.bump_epoch(txn, "artifact")
    assert json.loads(env.meta("keyword_options") or "{}") == {
        "split_identifiers": True,
        "trigram": False,
    }
    env.set("data.keyword.trigram", True)
    indexed = int(env.one("SELECT count(*) FROM chunks WHERE indexed = 1"))
    lease = env.lease()
    token = env.acquire(lease)
    assert token is not None
    (job,) = env.jobs("rebuild_keyword_index")
    record = job_of(env, job[0])
    assert (record.cost_class, record.priority, record.state) == (
        "free",
        PRIORITY_BACKGROUND,
        "queued",
    )
    assert record.estimate == row_estimate(indexed + 2, 10_000)  # the prefix is not counted
    lease.release(token)
    env.tokens.clear()
    token = env.acquire(lease)
    assert token is not None
    assert len(env.jobs("rebuild_keyword_index")) == 1
    # Until it runs, new rows follow the recorded options: no trigram row.
    env.seed(1, 3)
    assert "chunk_trgm" not in table_names(env.store)
    env.release_all()
    worker_run(env, idle_exit_s=timing.IDLE_EXIT_S)
    assert job_of(env, job[0]).state == "succeeded"
    assert "chunk_trgm" in table_names(env.store)
    with env.store.read() as txn:
        found = set(SqliteKeywordIndex().trigram_search(txn, "zqx", limit=100_000))
    assert found == {i for i in env.indexed_ids() if i < BASE}
    assert json.loads(env.meta("keyword_options") or "{}") == {
        "split_identifiers": True,
        "trigram": True,
    }
    assert env.store.epoch().last_reason == "index"


@pytest.mark.process
def test_migration_rebuild_enqueued_never_run_in_open__STO_255(
    make_lenv: Callable[..., LEnv], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env = make_lenv()
    env.seed(2, 10)
    before = {e: scored(env.store, e) for e in ("common", "w3", "tok4")}
    env.store.close()
    use_scripts(monkeypatch, migrations_with_rebuild(tmp_path))
    env.store = SqliteCorpusStore.open(env.record, "write", env.cfg)
    env.queue = SqliteJobQueue(env.store, env.cfg)
    assert env.meta("keyword_rebuild_pending") == "3"
    assert int(env.one("SELECT count(*) FROM chunk_fts")) == 0
    with env.store.read() as txn:
        assert SqliteKeywordIndex().available(txn) is False
    assert env.jobs("rebuild_keyword_index") == []  # nothing runs in the open
    token = env.acquire(env.lease())
    assert token is not None
    assert len(env.jobs("rebuild_keyword_index")) == 1
    env.release_all()
    worker_run(env, idle_exit_s=timing.IDLE_EXIT_S)
    assert env.meta("keyword_rebuild_pending") is None
    with env.store.read() as txn:
        assert SqliteKeywordIndex().available(txn) is True
    for expression, want in before.items():
        assert scored(env.store, expression) == want


def _v1_corpus_with_chunks(env: LEnv, tmp_path: Path, count: int) -> None:
    """An M0 (version 1) corpus directory holding `count` indexed chunks, not registered."""
    directory = tmp_path / "older corpus"
    directory.mkdir()
    conn = Migrator("corpus", m0_scripts("corpus", tmp_path / "m0")).open_for_write(
        directory / "corpus.db", env.cfg.snapshot(), backup_dir=directory / "migrations-backup"
    )
    try:
        conn.executemany(
            "INSERT INTO corpus_meta (key, value) VALUES (?, ?)",
            [("corpus_uid", str(uuid7())), ("corpus_id", "older"), ("created_at", records.NOW)],
        )
        sid, _ = add_source(conn)
        for n in range(count):
            conn.execute(
                "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
                " occurrence, block_type, chunker_name, chunker_version, indexed) VALUES"
                " (?, ?, ?, ?, '[]', 0, 'paragraph', 'c', '1', 1)",
                (f"ch_{n}", sid, block_text(n), sha256_hex(block_text(n).encode())),
            )
    finally:
        conn.close()


@pytest.mark.process
@pytest.mark.slow
def test_m1_migration_rebuild_indexes_every_chunk__STO_257(
    make_lenv: Callable[..., LEnv], tmp_path: Path
) -> None:
    env = make_lenv()
    _v1_corpus_with_chunks(env, tmp_path, 25)
    older = env.registry.register(tmp_path / "older corpus")
    lease = env.lease()
    token = env.acquire(lease, older.corpus_uid)  # the open migrates (Task 4 writes the row)
    assert token is not None
    store = SqliteCorpusStore.open(older, "write", env.cfg)
    try:
        jobs = store_jobs(store, "rebuild_keyword_index")
        assert len(jobs) == 1
        lease.release(token)
        env.tokens.clear()
        worker_run(env, idle_exit_s=timing.IDLE_EXIT_S)
        assert store_jobs(store, "rebuild_keyword_index")[0][1] == "succeeded"
        with store.read() as txn:
            indexed = {
                int(r[0]) for r in txn.query("SELECT chunk_seq FROM chunks WHERE indexed = 1")
            }
            assert len(indexed) == 25
            assert (
                txn.query("SELECT value FROM corpus_meta WHERE key = 'keyword_rebuild_pending'")
                == []
            )
        assert rowids(store) == indexed
    finally:
        store.close()

    # A corpus created new enqueues none at acquire.
    fresh = make_lenv("fresh")
    token = fresh.acquire(fresh.lease())
    assert token is not None and fresh.jobs("rebuild_keyword_index") == []
    fresh.release_all()

    # A corpus whose `keyword_options` row was deleted gets one; after it the row is back.
    with fresh.store.write(name="test.delete") as txn:
        txn.execute("DELETE FROM corpus_meta WHERE key = 'keyword_options'")
    token = fresh.acquire(fresh.lease())
    assert token is not None and len(fresh.jobs("rebuild_keyword_index")) == 1
    fresh.release_all()
    worker_run(fresh, idle_exit_s=timing.IDLE_EXIT_S)
    assert json.loads(fresh.meta("keyword_options") or "{}") == {
        "split_identifiers": True,
        "trigram": False,
    }


def store_jobs(store: SqliteCorpusStore, kind: str) -> list[tuple[str, str]]:
    with store.read() as txn:
        return [
            (str(r[0]), str(r[1]))
            for r in txn.query("SELECT job_id, state FROM jobs WHERE kind = ?", (kind,))
        ]


@pytest.mark.process
def test_failed_or_cancelled_rebuild_is_reenqueued_at_acquire__STO_283(
    make_lenv: Callable[..., LEnv],
) -> None:
    env = make_lenv(data__keyword__rebuild_batch_ids=5)
    env.seed(2, 10)
    for end in ("cancelled", "failed"):
        env.as_test_holder()
        first = enqueue_keyword_rebuild(env.store, env.queue)
        assert first is not None
        assert (
            run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index", stop_after=2) is None
        )
        assert env.meta(REBUILD_STATE_KEY) is not None and "chunk_fts_new" in table_names(env.store)
        if end == "cancelled":
            env.queue.set_control(first, "cancel")
        else:
            job = env.queue.claim_next(env.token, kinds=("rebuild_keyword_index",))
            assert job is not None
            env.queue.finish(env.token, job.job_id, "failed", result=None, report={})
        assert job_of(env, first).state == end
        lease = env.lease()
        token = env.acquire(lease)
        assert token is not None
        pending = [j for j, s in env.jobs("rebuild_keyword_index") if s == "queued"]
        assert len(pending) == 1
        lease.release(token)
        env.tokens.clear()
        token = env.acquire(lease)  # the second acquire adds none
        assert token is not None
        assert len([j for j, s in env.jobs("rebuild_keyword_index") if s == "queued"]) == 1
        env.release_all()
        # The new job starts over: its first unit rewrites the row (covered_upto 0).
        firsts: list[int] = []

        def after(_key: str, firsts: list[int] = firsts) -> None:
            raw = env.meta(REBUILD_STATE_KEY)
            if raw is not None and not firsts:
                firsts.append(json.loads(raw)["covered_upto"])

        env.as_test_holder()
        with spy_checkpoints(env.queue, after):
            outcome = run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
        assert outcome is not None and outcome.state == "succeeded"
        assert firsts == [0]
        ids = [int(r[0]) for r in env.rows("SELECT rowid FROM chunk_fts")]
        assert len(ids) == len(set(ids)) and set(ids) == env.indexed_ids()


# --- STO-111, STO-113, STO-115, STO-116: vector checks on `on_os_lock` --------------------------


def _space_file(env: LEnv, monkeypatch: pytest.MonkeyPatch, n: int) -> SqliteVectorIndex:
    """A space with `n` rows and a vector file built with stand-in lease predicates."""
    with monkeypatch.context() as patch:
        for name in ("os_lock_held", "file_writes_allowed", "run_due_os_lock_hooks"):
            patch.setattr(vecfile, name, lambda token: True)
        index = SqliteVectorIndex(env.store, env.cfg, env.record.path)
        with env.store.write(name="test.space") as txn:
            index.ensure_space(txn, FP, records.DIM, records.FINGERPRINT_JSON)
            env.store.bump_epoch(txn, "space")
        add_rows(env, index, range(1, n + 1))
        index.rebuild(env.token, FP)
    return index


def add_rows(
    env: KEnv,
    index: SqliteVectorIndex,
    ids: range,
    lease: LeaseToken | None = None,
    dim: int = records.DIM,
) -> None:
    with env.store.write(name="test.vectors", lease=lease, content=lease is not None) as txn:
        index.add(
            txn,
            FP,
            [VectorRow(i, records.vector(i, dim), sha256_hex(str(i).encode()), False) for i in ids],
        )
        env.store.bump_epoch(txn, "embeddings")


def _query() -> bytes:
    return records.vector(424242)


@pytest.mark.process
def test_odd_seq_file_rebuilt_when_lock_held__STO_111__STO_113(
    make_lenv: Callable[..., LEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_lenv(data__vectors__sqlite_scan_rows=0)
    index = _space_file(env, monkeypatch, 30)
    add_rows(env, index, range(31, 36))
    first_name = str(env.one("SELECT file_name FROM embedding_spaces"))
    child = start_child("vec_writer", "publish-odd", str(env.data_home), env.uid, FP)
    try:
        assert read_line(child) == "odd"
    finally:
        stop(child)
    assert vecfile.file_state(env.store, FP).seq_odd is True
    lease = env.lease()
    token = env.acquire(lease)  # step 3 takes worker.lock: `on_os_lock` runs here
    assert token is not None
    assert [s for _, s in env.jobs("rebuild_vector_file")] == ["queued"]
    notices: list = []
    with env.store.read() as txn:
        got = index.search_dense(txn, FP, _query(), 5, None, notices=notices)
    assert any(n.code == "STO_VECTOR_FILE_INVALID" for n in notices)
    assert len(got) == 5  # the SQLite rows serve
    env.release_all()
    worker_run(env, idle_exit_s=timing.IDLE_EXIT_S)
    assert [s for _, s in env.jobs("rebuild_vector_file")] == ["succeeded"]
    name = str(env.one("SELECT file_name FROM embedding_spaces"))
    assert name != first_name
    vecfile.CACHE.clear()
    notices = []
    with env.store.read() as txn:
        again = index.search_dense(txn, FP, _query(), 5, None, notices=notices)
        coverage = index.coverage(txn, FP)
    assert notices == [] and coverage.file_rows > 0
    assert [i for i, _ in again] == [i for i, _ in got]


@pytest.mark.process
@pytest.mark.slow
def test_checks_wait_for_the_os_lock__STO_115__STO_116(
    make_lenv: Callable[..., LEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_lenv(data__vectors__sqlite_scan_rows=0)
    index = SqliteVectorIndex(env.store, env.cfg, env.record.path)
    with env.store.write(name="test.space") as txn:  # the dimension of `vec_writer`'s rows
        index.ensure_space(txn, FP, 32, '{"model": "test-embedder", "dim": 32}')
        env.store.bump_epoch(txn, "space")
    vectors = env.record.path / "vectors"
    holder_a = start_child("vec_writer", "lease", str(env.data_home), env.uid, FP)
    holds: list = []
    stop_event = threading.Event()
    worker: threading.Thread | None = None
    try:
        assert read_line(holder_a) == "ready"
        send_line(holder_a, "acquire")
        assert '"acquired"' in read_line(holder_a)
        send_line(holder_a, "commit 1 20 1")
        assert "max_eid" in read_line(holder_a)
        send_line(holder_a, "build")
        assert "generation" in read_line(holder_a)
        send_line(holder_a, "orphan 3 4")  # stale ids: orphaned rows still in the file
        assert "orphaned" in read_line(holder_a)
        current = vectors / vecfile.vec_file_name(FP, 1)
        assert current.exists()
        leftover = vectors / vecfile.vec_file_name(FP, 5)
        shutil.copyfile(current, leftover)
        tmp_left = vectors / f"{vecfile.vec_file_name(FP, 2)}.9-deadbeef.tmp"
        tmp_left.write_bytes(b"partial")
        digest = hashlib.sha256(current.read_bytes()).hexdigest()
        suspend_tree(holder_a.pid)

        job_id = vecfile.enqueue_rebuild(env.store, FP)
        assert job_id is not None
        order: list[str] = []
        threads: list[str] = []
        after_checks: dict[str, object] = {}
        real_checks = vecfile.vector_file_checks

        def spy_checks(store, lease):  # type: ignore[no-untyped-def]
            threads.append(threading.current_thread().name)
            report = real_checks(store, lease)
            order.append("checks")
            after_checks["leftover"] = leftover.exists()
            after_checks["tmp"] = tmp_left.exists()
            with store.read() as txn:
                after_checks["delta"] = (
                    SqliteVectorIndex(store, env.cfg, env.record.path).coverage(txn, FP).delta_rows
                )
            return report

        monkeypatch.setattr(vecfile, "vector_file_checks", spy_checks)
        kinds = production_kinds()
        real_rebuild = kinds["rebuild_vector_file"]

        def spy_rebuild(ctx):  # type: ignore[no-untyped-def]
            order.append("rebuild")
            return real_rebuild(ctx)

        kinds["rebuild_vector_file"] = spy_rebuild
        steps = WorkerSteps(monkeypatch)
        worker = threading.Thread(
            target=worker_run,
            args=(env, kinds),
            kwargs={"idle_exit_s": None, "stop": stop_event},
            name="worker-runner",
        )
        worker.start()
        # B takes the lease at step 5, without worker.lock, once A's heartbeat lapses. The
        # corpus fence is raised only at step 6, so wait for it too before writing as B: a
        # real holder gets its token only after step 6 commits (RF14 flake verdict).
        seen: dict[str, tuple[str | None, int, int]] = {}

        def b_holds_and_fenced() -> bool:
            row = holder_row(env)
            seen["row"] = row
            return (
                row[0] not in (None, "")
                and row[2] == 0
                and row[1] > 1
                and env.meta("lease_generation") == str(row[1])
            )

        wait_for(
            b_holds_and_fenced,
            timeout=WAIT_S,
            what="B to hold the lease without worker.lock, with the corpus fence raised",
        )
        holder, generation, _ = seen["row"]
        b_token = LeaseToken(env.uid, holder, generation)
        add_rows(env, index, range(21, 26), lease=b_token, dim=32)
        steps.wait(2)  # two worker passes with the rebuild job due and no worker.lock
        assert hashlib.sha256(current.read_bytes()).hexdigest() == digest
        assert leftover.exists() and tmp_left.exists()
        assert job_of(env, job_id).state == "queued" and order == []
        if os.name == "nt":
            hold = start_child("vec_writer", "hold", str(leftover))
            holds.append(hold)
            assert read_line(hold).startswith("mapped")
        stop(holder_a)  # A's tree is killed: B's heartbeat takes worker.lock
        wait_for(lambda: "rebuild" in order, timeout=WAIT_S, what="the rebuild to be claimed")
        assert order[:2] == ["checks", "rebuild"]
        assert threads == ["worker-runner"]
        assert after_checks["tmp"] is False
        assert after_checks["leftover"] is (os.name == "nt")
        assert after_checks["delta"] == 0
        wait_for(
            lambda: job_of(env, job_id).state == "succeeded",
            timeout=WAIT_S,
            what="the rebuild to finish",
        )
    finally:
        stop_event.set()
        if worker is not None:
            worker.join(WAIT_S)
        stop(holder_a, *holds)
    if os.name == "nt":
        # Kept while mapped; removed at the next check after the child stops.
        assert leftover.exists()
        token = env.acquire(env.lease())
        assert token is not None
        assert not leftover.exists()


def holder_row(env: LEnv) -> tuple[str | None, int, int]:
    conn = sqlite3.connect(env.data_home / "registry.db", timeout=30)
    try:
        row = conn.execute(
            "SELECT holder_id, generation, holds_os_lock FROM worker_leases WHERE corpus_uid = ?",
            (env.uid,),
        ).fetchone()
    finally:
        conn.close()
    return (None, 0, 0) if row is None else (row[0], int(row[1]), int(row[2]))


# --- STO-288, STO-195: hook errors ------------------------------------------------------------


def _moved_object(env: LEnv) -> tuple[str, bytes, Path, Path]:
    """A stored object O whose holder was killed after moving it aside: (hash, bytes, object
    path, the `purge-` file)."""
    env.as_test_holder()
    data = b"the original bytes of O"
    originals = DirOriginalsStore(env.store, env.record.path)
    put = originals.put(io.BytesIO(data))
    with env.store.write(name="doc", lease=env.token, content=True) as txn:
        _, svid = add_version(txn, env.uid, "file:o", put.content_sha256, len(data))
        originals.record(txn, put, source_version_id=svid, has_secret=False)
        env.store.bump_epoch(txn, "document")
    digest = put.content_sha256
    path = env.record.path / "originals" / digest[:2] / digest
    moved = env.record.path / "tmp" / f"purge-{digest}-{uuid7()}.tmp"
    moved.parent.mkdir(parents=True, exist_ok=True)
    os.replace(path, moved)
    return digest, data, path, moved


@pytest.mark.process
def test_hook_errors__STO_288(
    make_lenv: Callable[..., LEnv],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    env = make_lenv()
    env.seed(1, 3)
    ran: list[str] = []
    real_recover = Maintenance.recover_moved_hook
    real_vector = Maintenance.vector_file_checks
    real_keyword = rebuild_module.keyword_checks

    def recover(self, token):  # type: ignore[no-untyped-def]
        ran.append("recover")
        return real_recover(self, token)

    def vector(self, token):  # type: ignore[no-untyped-def]
        ran.append("vector")
        return real_vector(self, token)

    monkeypatch.setattr(Maintenance, "recover_moved_hook", recover)
    monkeypatch.setattr(Maintenance, "vector_file_checks", vector)
    caplog.set_level(logging.WARNING)

    # STO_DB_BUSY from the keyword check: logged; recover_moved and the vector checks run.
    def busy_keyword(store, queue, cfg):  # type: ignore[no-untyped-def]
        ran.append("keyword")
        raise make_error("STO_DB_BUSY")

    monkeypatch.setattr(rebuild_module, "keyword_checks", busy_keyword)
    lease = env.lease()
    token = env.acquire(lease)
    assert token is not None and not lease.lost(token)
    assert ran == ["recover", "keyword", "vector"]
    assert "STO_DB_BUSY" in caplog.text
    env.release_all()

    # STO_DB_BUSY from recover_moved: the keyword and vector checks still run.
    ran.clear()
    monkeypatch.setattr(rebuild_module, "keyword_checks", real_keyword)

    def busy_recover(self, token):  # type: ignore[no-untyped-def]
        ran.append("recover")
        raise make_error("STO_DB_BUSY")

    monkeypatch.setattr(Maintenance, "recover_moved_hook", busy_recover)
    lease = env.lease()
    token = env.acquire(lease)
    assert token is not None
    assert ran == ["recover", "vector"]
    env.release_all()
    monkeypatch.setattr(Maintenance, "recover_moved_hook", recover)

    # STO_DB_CORRUPT from a hook: the lease is given up and the error raised (the worker halts).
    def corrupt(store, queue, cfg):  # type: ignore[no-untyped-def]
        raise make_error("STO_DB_CORRUPT")

    monkeypatch.setattr(rebuild_module, "keyword_checks", corrupt)
    lease = env.lease()
    with pytest.raises(RagError) as info:
        lease.try_acquire(env.uid)
    assert info.value.code == "STO_DB_CORRUPT"
    assert holder_row(env)[0] is None  # given up: the Release registry update
    monkeypatch.setattr(rebuild_module, "keyword_checks", real_keyword)
    other = env.lease()
    assert env.acquire(other) is not None  # worker.lock is free again
    env.release_all()

    # A pending `purge-` file whose move back fails every time.
    digest, data, path, moved = _moved_object(env)
    handle = None
    if os.name == "nt":
        handle = open(moved, "rb")  # noqa: SIM115 - a real sharing error
    else:
        failures = [0]

        def failing(src: Path, dst: Path) -> None:
            failures[0] += 1
            if failures[0] <= 6:  # the first recovery: a sharing error, retried 5 times
                exc = PermissionError(errno.EACCES, "used by another process")
                exc.winerror = 32  # type: ignore[attr-defined]
                raise exc
            raise OSError(errno.EIO, "I/O error")

        monkeypatch.setattr(originals_module, "_place", failing)
    monkeypatch.setattr(originals_module, "_sleep", lambda s: None)
    try:
        for _ in range(2):
            caplog.clear()
            lease = env.lease()
            token = env.acquire(lease)
            assert token is not None and not lease.lost(token)
            warnings = [
                r
                for r in caplog.records
                if r.levelno == logging.WARNING and digest in r.getMessage()
            ]
            assert len(warnings) == 1
            assert moved.exists() and not path.exists()
            found = {
                f.name
                for f in Maintenance(env.registry, env.cfg).check_corpus(env.uid, "full").findings
            }
            assert "moved_original_pending" in found
            dry = Maintenance(env.registry, env.cfg).collect_orphans(env.uid, lease=token)
            assert dry.applied is False and moved.exists()
            env.release_all()
    finally:
        if handle is not None:
            handle.close()
    monkeypatch.setattr(originals_module, "_place", REAL_PLACE)
    token = env.acquire(env.lease())
    assert token is not None
    assert path.read_bytes() == data and not moved.exists()


@pytest.mark.process
def test_lease_lost_in_a_hook_gives_the_lease_up__STO_195(
    make_lenv: Callable[..., LEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Task 8 deviation 1 (R5-F1): a `LeaseLost` from a registered hook, at a step-3 acquire,
    gives the lease up and `try_acquire` answers `held_elsewhere`; the worker loop goes on."""
    env = make_lenv()
    env.seed(1, 3)

    def lost_keyword(store, queue, cfg):  # type: ignore[no-untyped-def]
        raise LeaseLost("fenced during keyword_checks")

    monkeypatch.setattr(rebuild_module, "keyword_checks", lost_keyword)
    lease = env.lease()
    result = lease.try_acquire(env.uid)
    assert result.state == "held_elsewhere" and result.token is None
    assert holder_row(env)[0] is None
    monkeypatch.undo()

    def lost_vector(store, lease):  # type: ignore[no-untyped-def]
        raise LeaseLost("fenced during vector_file_checks")

    monkeypatch.setattr(vecfile, "vector_file_checks", lost_vector)
    lease = env.lease()
    result = lease.try_acquire(env.uid)
    assert result.state == "held_elsewhere" and result.token is None
    monkeypatch.undo()
    assert env.acquire(env.lease()) is not None  # worker.lock was freed
    env.release_all()

    # The worker: a lost lease in a hook at its acquire, then the job runs at a later acquire.
    calls = [0]

    def lost_once(store, queue, cfg):  # type: ignore[no-untyped-def]
        calls[0] += 1
        if calls[0] == 1:
            raise LeaseLost("fenced during keyword_checks")
        return real_keyword(store, queue, cfg)

    real_keyword = rebuild_module.keyword_checks
    monkeypatch.setattr(rebuild_module, "keyword_checks", lost_once)
    job_id = enqueue_collect_orphans(env.store, env.queue)
    assert job_id is not None
    stop_event = threading.Event()
    errors: list[BaseException] = []

    def serve() -> None:
        try:
            worker_run(env, idle_exit_s=None, stop=stop_event)
        except BaseException as exc:  # noqa: BLE001 - the test reads it
            errors.append(exc)

    runner = threading.Thread(target=serve, name="worker-runner")
    runner.start()
    try:
        wait_for(
            lambda: job_of(env, job_id).state == "succeeded" or not runner.is_alive(),
            timeout=WAIT_S,
            what="the job run at a later acquire",
        )
    finally:
        stop_event.set()
        runner.join(WAIT_S)
    assert errors == []  # the loop raised nothing and went on
    assert calls[0] >= 2
    assert job_of(env, job_id).state == "succeeded"


@pytest.mark.process
def test_worker_registers_the_hooks__STO_190(
    make_lenv: Callable[..., LEnv],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The worker's runner registers the lease-start checks where it builds its lease: a
    keyword options change is noticed at the worker's own acquire, and `STO_DB_CORRUPT` from a
    hook halts the corpus."""
    env = make_lenv()
    env.seed(1, 3)
    env.set("data.keyword.trigram", True)
    orphans = enqueue_collect_orphans(env.store, env.queue)
    assert orphans is not None
    worker_run(env, idle_exit_s=timing.IDLE_EXIT_S)
    assert job_of(env, orphans).state == "succeeded"
    assert [s for _, s in env.jobs("rebuild_keyword_index")] == ["succeeded"]
    assert "chunk_trgm" in table_names(env.store)

    def corrupt(store, queue, cfg):  # type: ignore[no-untyped-def]
        raise make_error("STO_DB_CORRUPT")

    monkeypatch.setattr(rebuild_module, "keyword_checks", corrupt)
    again = enqueue_collect_orphans(env.store, env.queue)
    caplog.set_level(logging.ERROR, logger="retrellysrag.storage.worker")
    worker_run(env, idle_exit_s=timing.IDLE_EXIT_S)
    assert "corpus database corrupt" in caplog.text
    assert job_of(env, str(again)).state == "queued"


# --- STO-343, STO-279: a moved original after a day ---------------------------------------------


class _FakeTime:
    """`time` for `maintenance.collect_tmp`: the wall clock 25 hours ahead."""

    def __init__(self) -> None:
        self._real = time

    def time(self) -> float:
        return self._real.time() + 25 * 3600

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


def _purge_killed_after_move(env: LEnv, data: bytes, uri: str) -> tuple[str, Path, Path]:
    """Holder HA (a child) of `env`'s corpus purges O and is killed after `moved`."""
    env.as_test_holder()
    originals = DirOriginalsStore(env.store, env.record.path)
    put = originals.put(io.BytesIO(data))
    with env.store.write(name="doc", lease=env.token, content=True) as txn:
        _, svid = add_version(txn, env.uid, uri, put.content_sha256, len(data))
        originals.record(txn, put, source_version_id=svid, has_secret=False)
        env.store.bump_epoch(txn, "document")
    digest = put.content_sha256
    child = start_child("rebuild_child", "purge-hold", str(env.data_home), env.uid, digest)
    try:
        assert read_line(child) == "moved"
    finally:
        stop(child)
    path = env.record.path / "originals" / digest[:2] / digest
    (moved,) = [p for p in (env.record.path / "tmp").iterdir() if p.name.startswith("purge-")]
    assert not path.exists()
    state = env.one(
        "SELECT original_state FROM source_versions WHERE content_sha256 = ?", (digest,)
    )
    assert state == "stored"
    return digest, path, moved


@pytest.mark.process
def test_moved_original_restored_after_a_day__STO_343__STO_279(
    make_lenv: Callable[..., LEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    a = make_lenv("a")
    b = make_lenv("b")
    data = b"object O"
    digest, path, moved = _purge_killed_after_move(a, data, "file:o")
    monkeypatch.setattr(maintenance_module, "time", _FakeTime())
    plain_a = a.record.path / "tmp" / "upload-a.tmp"
    plain_a.write_bytes(b"x")
    maint = Maintenance(a.registry, a.cfg)

    # (1) A lease start of B: M0's `collect_tmp` runs over every corpus's `tmp/`.
    token = b.acquire(b.lease())
    assert token is not None
    assert moved.exists() and not plain_a.exists()
    found = {f.name for f in maint.check_corpus(a.uid, "full").findings}
    assert "moved_original_pending" in found
    b.release_all()

    # (2) A lease start of A: `recover_moved` is the first hook, before `collect_tmp`.
    plain_a.write_bytes(b"x")
    lease = a.lease()
    names = [getattr(h, "__name__", "") or type(h).__name__ for h in lease.on_acquire]
    assert "recover_moved" in names[0] and "collect_tmp" in names[1]
    token = a.acquire(lease)
    assert token is not None
    assert path.read_bytes() == data and not moved.exists() and not plain_a.exists()
    assert "moved_original_pending" not in {
        f.name for f in maint.check_corpus(a.uid, "full").findings
    }
    a.release_all()

    # (3) The same state, then `collect_orphans(apply=True)` instead of a lease start.
    c = make_lenv("c")
    digest_c, path_c, moved_c = _purge_killed_after_move(c, b"object P", "file:p")
    plain_c = c.record.path / "tmp" / "upload-c.tmp"
    plain_c.write_bytes(b"x")
    bare = WorkerLease(c.registry, c.cfg, holder_kind="worker")  # no hooks
    c.leases.append(bare)
    token = c.acquire(bare)
    assert token is not None and moved_c.exists()
    report = Maintenance(c.registry, c.cfg).collect_orphans(c.uid, lease=token, apply=True)
    assert report.applied
    assert path_c.read_bytes() == b"object P" and not moved_c.exists() and not plain_c.exists()
    del digest, digest_c
