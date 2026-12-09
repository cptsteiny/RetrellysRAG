"""Change propagation (M1 P1 Task 20; spec 01 section 9).

DAT-072, DAT-074 to DAT-077, DAT-141, DAT-143, DAT-160, DAT-163 to DAT-166, DAT-170, DAT-171,
STO-151; the review notes R3-F1 (tombstoned artifacts in step 6) and the Task 19 report's
index-header observation. Every operation runs in the caller's write transaction over a real
corpus with the real keyword and vector indexes.
"""

from __future__ import annotations

import dataclasses
import io
import json
import logging
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest

import retrellysrag.ingest.propagate as propagate_module
from retrellysrag.ingest import (
    CommitContext,
    PropagationReport,
    audit_lost,
    commit_version,
    expire_versions,
    history_unsearchable_handler,
    regenerate_artifact,
    release_originals,
    remove_source,
    reprocess_version,
    unsearch_superseded,
)
from retrellysrag.model.data import DocumentCommit
from retrellysrag.model.errors import make_error
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text
from retrellysrag.storage.artifacts import ArtifactRepo
from retrellysrag.storage.chunks import ChunkRepo, IndexedChange
from retrellysrag.storage.corpus import (
    LeaseLost,
    SqliteCorpusStore,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.documents import DocumentRepo
from retrellysrag.storage.jobs import SqliteJobQueue
from retrellysrag.storage.originals import DirOriginalsStore, PurgeReport
from retrellysrag.storage.worker import JobContext, JobOutcome, JobStopped, run_worker
from tests.support import repo_parse, timing
from tests.support.maint_fixtures import make_env
from tests.support.procs import read_line, run_py, stop, wait_for
from tests.support.records import (
    GENERATOR,
    NOW,
    artifact,
    chunk_input,
    commit_ctx,
    doc,
    embed_all,
    run_commit,
    run_expire,
    run_remove,
    run_reprocess,
    seqs_of,
    with_now,
)
from tests.support.store_fixtures import settings_for

WAIT_S = 20.0
WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)
DAY1 = "2026-11-21T10:00:00.000Z"
DAY2 = "2026-11-22T10:00:00.000Z"
LATER = "2026-12-30T10:00:00.000Z"


@dataclass(frozen=True)
class Token:
    corpus_uid: str = "uid"
    holder_id: str = "holder"
    generation: int = 1


@dataclass
class Env:
    data_home: Path
    cfg: object
    record: CorpusRecord
    store: SqliteCorpusStore
    uid: str

    def rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def seq(self, chunk_id: str) -> int:
        return seqs_of(self.store, [chunk_id])[chunk_id]

    def fts(self, index_id: int) -> bool:
        return bool(self.rows("SELECT rowid FROM chunk_fts WHERE rowid = ?", (index_id,)))

    def search(self, word: str, ctx: CommitContext) -> list[int]:
        with self.store.read() as txn:
            hits = ctx.indexing.keyword.search(txn, word, weights=WEIGHTS, limit=50)
        return [i for i, _ in hits]

    def orphaned(self, index_id: int) -> list[bool]:
        rows = self.rows(
            "SELECT orphaned_at IS NOT NULL FROM embeddings WHERE chunk_seq = ?", (index_id,)
        )
        return [bool(r[0]) for r in rows]

    def version(self, svid: str):  # type: ignore[no-untyped-def]
        with self.store.read() as txn:
            return DocumentRepo(txn).get_version(svid)

    def art(self, aid: str):  # type: ignore[no-untyped-def]
        with self.store.read() as txn:
            return ArtifactRepo(txn).get(aid)

    def epoch(self) -> tuple[int, str]:
        state = self.store.epoch()
        return state.epoch, state.last_reason


@pytest.fixture(autouse=True)
def _no_verifier() -> Iterator[None]:
    set_lease_verifier(None)
    set_lease_lost_handler(None)
    yield
    set_lease_verifier(None)
    set_lease_lost_handler(None)


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    _, cfg, record, store = make_env(data_home)
    try:
        yield Env(data_home, cfg, record, store, record.corpus_uid)
    finally:
        store.close()


def regen(env: Env, ctx: CommitContext, art, links, **kw) -> str:  # type: ignore[no-untyped-def]
    return regen_result(env, ctx, art, links, **kw).artifact_id


def regen_result(env: Env, ctx: CommitContext, art, links, **kw):  # type: ignore[no-untyped-def]
    with env.store.write(name="test.regen") as txn:
        return regenerate_artifact(txn, ctx, art, links, **kw)


def seed_source(env: Env, ctx: CommitContext, uri: str, *texts: str) -> DocumentCommit:
    d = doc(env.uid, uri, [((), t) for t in texts])
    report = run_commit(env.store, ctx, d)
    embed_all(env.store, ctx, report.delta)
    return d


# --- DAT-072 -------------------------------------------------------------------------------------


def test_unindexed_chunks_leave_indexes_on_supersession__DAT_072(env: Env) -> None:
    ctx = commit_ctx(env.store)
    v1 = seed_source(env, ctx, "file:a.txt", "alphaword shared", "bravoword only")
    a, b = (env.seq(c.chunk_id) for c in v1.chunks)
    assert env.search("bravoword", ctx) == [b]
    before = env.epoch()

    v2 = doc(env.uid, "file:a.txt", [((), "alphaword shared"), ((), "charlieword new")])
    report = run_commit(env.store, ctx, v2)
    c = env.seq(v2.chunks[1].chunk_id)

    assert env.search("bravoword", ctx) == []
    assert env.orphaned(b) == [True]
    assert env.search("alphaword", ctx) == [a]
    assert env.search("charlieword", ctx) == [c]
    assert env.orphaned(a) == [False]
    assert report.lost == (v1.chunks[1].chunk_id,) and report.unindexed == 1
    assert env.epoch() == (before[0] + 1, "document")


# --- DAT-074 -------------------------------------------------------------------------------------


class _Crash(BaseException):
    """Stands for a process dying inside the handler: no handler or loop catches it."""


def _run(env: Env, kinds: Mapping[str, object]) -> None:
    stop_event = threading.Event()
    timer = threading.Timer(120, stop_event.set)
    timer.start()
    try:
        run_worker(
            settings_for(env.data_home),
            kinds=kinds,
            idle_exit_s=timing.IDLE_EXIT_S,
            stop=stop_event,
        )  # type: ignore[arg-type]
    finally:
        timer.cancel()
    assert not stop_event.is_set(), "the worker loop did not go idle"


def test_history_searchable_keeps_superseded_indexed__DAT_074(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    off = commit_ctx(env.store)
    on = commit_ctx(env.store, history=True)
    # Source B is superseded while history is off; turning it on later changes nothing for it.
    seed_source(env, off, "file:b.txt", "bee one", "bee old")
    b2 = doc(env.uid, "file:b.txt", [((), "bee one")])
    run_commit(env.store, off, b2)
    b1_id = env.rows("SELECT source_version_id FROM source_versions WHERE status = 'superseded'")[
        0
    ][0]

    a1 = seed_source(env, on, "file:a.txt", "alpha kept", "bravoword only")
    b = env.seq(a1.chunks[1].chunk_id)
    run_commit(env.store, on, doc(env.uid, "file:a.txt", [((), "alpha kept")]))
    c1 = seed_source(env, on, "file:c.txt", "charlie kept", "charlie only")
    run_commit(env.store, on, doc(env.uid, "file:c.txt", [((), "charlie kept")]))

    a1_id, c1_id = a1.version.source_version_id, c1.version.source_version_id
    assert env.version(a1_id).searchable and env.version(a1_id).status == "superseded"
    assert env.fts(b) and env.search("bravoword", on) == [b]
    with env.store.read() as txn:
        assert ChunkRepo(txn).get_chunk(a1.chunks[1].chunk_id).indexed  # type: ignore[union-attr]
    assert env.orphaned(b) == [False]
    assert not env.version(b1_id).searchable

    # The job, run through the M0 worker; the first run dies after its first unit.
    calls: list[str] = []
    real = propagate_module.unsearch_superseded

    def counting(txn, ctx, source_id, **kw):  # type: ignore[no-untyped-def]
        calls.append(source_id)
        return real(txn, ctx, source_id, **kw)

    monkeypatch.setattr(propagate_module, "unsearch_superseded", counting)
    handler = history_unsearchable_handler(lambda jctx: commit_ctx(jctx.store))
    runs = {"n": 0}

    def crashing(jctx: JobContext) -> JobOutcome:
        runs["n"] += 1
        if runs["n"] == 1:
            real_checkpoint = jctx.checkpoint

            def once(*args, **kwargs):  # type: ignore[no-untyped-def]
                real_checkpoint(*args, **kwargs)
                raise _Crash()

            object.__setattr__(jctx, "checkpoint", once)
        return handler(jctx)

    queue = SqliteJobQueue(env.store, env.cfg)  # type: ignore[arg-type]
    job = queue.enqueue("history_unsearchable", {}, "free")
    with pytest.raises(_Crash):
        _run(env, {"history_unsearchable": crashing})
    assert len(calls) == 1
    first = calls[0]
    _run(env, {"history_unsearchable": crashing})

    assert queue.get(job.job_id).state == "succeeded"
    assert sorted(calls) == sorted([a1.source.source_id, c1.source.source_id])
    # The committed unit stays committed and is not run again. A done unit is not listed again
    # here (its versions are no longer searchable); the `ctx.done` skip itself is tested after a
    # real kill in `test_history_job_skips_done_unit_after_real_crash__DAT_074`.
    assert calls.count(first) == 1
    for svid in (a1_id, c1_id, b1_id):
        version = env.version(svid)
        assert version.status == "superseded" and not version.searchable
    assert not env.fts(b) and env.search("bravoword", on) == []
    assert env.orphaned(b) == [True]


def test_history_handler_lets_busy_propagate__DAT_074(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_handler_propagates(env, monkeypatch, make_error("STO_DB_BUSY"))


@pytest.mark.parametrize(
    "error",
    [
        make_error("STO_DISK_FULL"),
        make_error("STO_DB_CORRUPT"),
        LeaseLost("lost"),
        JobStopped("cancel"),
    ],
    ids=["disk_full_pause", "corrupt_halt", "lease_lost_stop", "job_stopped_stop"],
)
def test_history_handler_catches_nothing__DAT_074(
    env: Env, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    _assert_handler_propagates(env, monkeypatch, error)


class _FakeJobContext:
    """What the handler uses of `JobContext`: the store, the job, `done` and `checkpoint`."""

    def __init__(self, store: SqliteCorpusStore) -> None:
        self.store = store
        self.job = type("Job", (), {"job_id": "job_fake", "created_at": LATER})()
        self.units: list[str] = []

    def done(self, unit_key: str) -> bool:
        return unit_key in self.units

    def checkpoint(self, unit_key, progress, apply, *, epoch_reason=None, exempt=None):  # type: ignore[no-untyped-def]
        with self.store.write(name="test.checkpoint", exempt=exempt) as txn:
            apply(txn)
        self.units.append(unit_key)


def _assert_handler_propagates(
    env: Env, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    on = commit_ctx(env.store, history=True)
    seed_source(env, on, "file:a.txt", "alpha kept", "bravo only")
    run_commit(env.store, on, doc(env.uid, "file:a.txt", [((), "alpha kept")]))

    def raising(txn, ctx, source_id, **kw):  # type: ignore[no-untyped-def]
        raise error

    monkeypatch.setattr(propagate_module, "unsearch_superseded", raising)
    handler = history_unsearchable_handler(lambda jctx: commit_ctx(jctx.store))
    with pytest.raises(type(error)) as caught:
        handler(_FakeJobContext(env.store))  # type: ignore[arg-type]
    assert caught.value is error


def _settled(env: Env, job_id: str) -> bool:
    """The job row is readable (the first read after a killed writer may fail on Windows)."""
    try:
        SqliteJobQueue(env.store, env.cfg).get(job_id)  # type: ignore[arg-type]
    except Exception:  # noqa: BLE001
        return False
    return True


@pytest.mark.slow
@pytest.mark.timeout(150)
def test_history_job_skips_done_unit_after_real_crash__DAT_074(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review R9-F8: the `ctx.done` skip (STO-162) after a real kill. A child worker runs the
    job and is killed, tree and all, right after its first unit's checkpoint committed. The
    child's apply for that unit changes nothing (`tests.support.records history`), so the unit
    is still listed when the job resumes: only the done-unit record can make the successor skip
    it. Without that seam a done unit is never listed again (its versions are no longer
    searchable), and the skip could not be seen."""
    timing.apply_timings(env.cfg)  # type: ignore[arg-type]
    on = commit_ctx(env.store, history=True)
    a1 = seed_source(env, on, "file:a.txt", "alpha kept", "alphaword only")
    run_commit(env.store, on, doc(env.uid, "file:a.txt", [((), "alpha kept")]))
    c1 = seed_source(env, on, "file:c.txt", "charlie kept", "charlieword only")
    run_commit(env.store, on, doc(env.uid, "file:c.txt", [((), "charlie kept")]))
    first, second = sorted([a1.source.source_id, c1.source.source_id])
    version_of = {
        a1.source.source_id: a1.version.source_version_id,
        c1.source.source_id: c1.version.source_version_id,
    }
    queue = SqliteJobQueue(env.store, env.cfg)  # type: ignore[arg-type]
    job = queue.enqueue("history_unsearchable", {}, "free")

    child = run_py("records", "history", str(env.data_home))
    try:
        assert read_line(child) == f"committed {first}"
    finally:
        stop(child)  # killed, tree and all: no release, no requeue
    wait_for(lambda: _settled(env, job.job_id), timeout=WAIT_S, what="the job row")
    assert queue.get(job.job_id).state == "running"
    assert set(queue.done_units(job.job_id)) == {first}
    assert env.version(version_of[first]).searchable  # the seam: the unit changed nothing

    calls: list[str] = []
    real = propagate_module.unsearch_superseded

    def counting(txn, ctx, source_id, **kw):  # type: ignore[no-untyped-def]
        calls.append(source_id)
        return real(txn, ctx, source_id, **kw)

    monkeypatch.setattr(propagate_module, "unsearch_superseded", counting)
    handler = history_unsearchable_handler(lambda jctx: commit_ctx(jctx.store))
    stop_event = threading.Event()
    errors: list[BaseException] = []

    def target() -> None:
        try:
            run_worker(
                settings_for(env.data_home),
                kinds={"history_unsearchable": handler},
                idle_exit_s=None,
                stop=stop_event,
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=target, name="test-successor")
    thread.start()
    try:
        wait_for(
            lambda: queue.get(job.job_id).state == "succeeded",
            timeout=90,
            what="the successor to finish the job",
        )
    finally:
        stop_event.set()
        thread.join(60)
    assert not thread.is_alive() and errors == []

    final = queue.get(job.job_id)
    assert final.crash_resumes == 1
    assert calls == [second]  # the done unit, still listed, was skipped
    assert env.version(version_of[first]).searchable
    assert not env.version(version_of[second]).searchable
    report = env.rows("SELECT report_json FROM run_reports WHERE job_id = ?", (job.job_id,))
    counts = json.loads(report[0][0])["counts"]
    assert (counts["sources"], counts["skipped"]) == (1, 1)


def test_history_turned_on_again_keeps_later_versions_searchable__DAT_074(env: Env) -> None:
    """Review R9-F8's unverified case. History is turned off (the job is enqueued) and on again
    before the job runs. DAT-074: turning it on affects only versions superseded afterwards, so
    a version superseded after the job was enqueued stays searchable and indexed; the versions
    superseded before are still cleared, also when both belong to one source."""
    on = commit_ctx(env.store, history=True)
    a1 = seed_source(env, on, "file:a.txt", "alpha kept", "alphaoldword one")
    a2 = doc(env.uid, "file:a.txt", [((), "alpha kept"), ((), "alphanewword two")])
    embed_all(env.store, on, run_commit(env.store, on, a2).delta)  # a1 superseded, searchable

    queue = SqliteJobQueue(env.store, env.cfg)  # type: ignore[arg-type]
    job = queue.enqueue("history_unsearchable", {}, "free")  # history turned off
    # Turned on again: these supersessions come after the job was enqueued.
    later = with_now(on, to_utc_text(parse_utc_text(job.created_at) + timedelta(seconds=1)))
    run_commit(env.store, later, doc(env.uid, "file:a.txt", [((), "alpha kept")]))
    b1 = seed_source(env, later, "file:b.txt", "bravo kept", "bravoword old")
    run_commit(env.store, later, doc(env.uid, "file:b.txt", [((), "bravo kept")]))
    a2_new = env.seq(a2.chunks[1].chunk_id)
    a1_old = env.seq(a1.chunks[1].chunk_id)
    b_old = env.seq(b1.chunks[1].chunk_id)

    _run(env, {"history_unsearchable": history_unsearchable_handler(
        lambda jctx: commit_ctx(jctx.store))})  # fmt: skip

    assert queue.get(job.job_id).state == "succeeded"
    assert not env.version(a1.version.source_version_id).searchable
    assert env.search("alphaoldword", on) == [] and env.orphaned(a1_old) == [True]
    for svid in (a2.version.source_version_id, b1.version.source_version_id):
        version = env.version(svid)
        assert version.status == "superseded" and version.searchable, svid
    assert env.search("alphanewword", on) == [a2_new] and env.orphaned(a2_new) == [False]
    assert env.search("bravoword", on) == [b_old]


# --- DAT-075 -------------------------------------------------------------------------------------


def test_superseded_and_removed_keep_text_and_placements__DAT_075(env: Env) -> None:
    ctx = commit_ctx(env.store)
    v1 = seed_source(env, ctx, "file:a.txt", "alpha one", "alpha two")
    v2 = doc(env.uid, "file:a.txt", [((), "alpha one"), ((), "alpha three")])
    run_commit(env.store, ctx, v2)
    run_remove(env.store, ctx, v1.source.source_id)
    for d in (v1, v2):
        svid = d.version.source_version_id
        with env.store.read() as txn:
            repo = ChunkRepo(txn)
            text = repo.get_text(svid)
            placements = repo.placements(svid)
            assert text is not None and text.text == d.text.text
            assert placements == list(d.placements)
            for p in placements:  # DAT-010
                assert repo.get_chunk(p.chunk_id).text == text.text[p.char_start : p.char_end]  # type: ignore[union-attr]
    assert env.version(v1.version.source_version_id).status == "superseded"
    assert env.version(v2.version.source_version_id).status == "removed"


# --- DAT-076 -------------------------------------------------------------------------------------


def _history(env: Env, ctx: CommitContext, uri: str, stamps: list[str]) -> list[str]:
    """Versions 0..n of `uri`; version i is superseded at `stamps[i]`. Returns the ids."""
    ids = []
    for i in range(len(stamps) + 1):
        d = doc(env.uid, uri, [((), f"{uri} version {i}")])
        stamp = NOW if i == 0 else stamps[i - 1]
        run_commit(env.store, with_now(ctx, stamp), d)
        ids.append(d.version.source_version_id)
    return ids


def _statuses(env: Env, ids: list[str]) -> list[str]:
    return [env.version(i).status for i in ids]


def test_expiry_retention_rules__DAT_076(env: Env) -> None:
    base = commit_ctx(env.store)
    s1 = _history(env, base, "file:one.txt", [DAY1, DAY2, "2026-11-23T10:00:00.000Z",
                                              "2026-11-24T10:00:00.000Z"])  # fmt: skip
    ctx = with_now(base, LATER, retention_versions=2, retention_days=0)
    reports = run_expire(env.store, ctx, source_id(env.uid, "file:one.txt"), now=LATER)
    assert _statuses(env, s1) == ["expired", "expired", "superseded", "superseded", "current"]
    assert len(reports) == 2

    s2 = _history(env, base, "file:two.txt", ["2026-11-01T10:00:00.000Z",
                                              "2026-11-05T10:00:00.000Z",
                                              "2026-12-20T10:00:00.000Z"])  # fmt: skip
    ctx = with_now(base, LATER, retention_versions=0, retention_days=30)
    run_expire(env.store, ctx, source_id(env.uid, "file:two.txt"), now=LATER)
    assert _statuses(env, s2) == ["expired", "expired", "superseded", "current"]

    s3 = _history(env, base, "file:three.txt", ["2025-01-01T10:00:00.000Z", DAY1])
    ctx = with_now(base, LATER, retention_versions=0, retention_days=0)
    before = env.epoch()
    assert run_expire(env.store, ctx, source_id(env.uid, "file:three.txt"), now=LATER) == []
    assert _statuses(env, s3) == ["superseded", "superseded", "current"]
    assert env.epoch() == before


# --- DAT-077 -------------------------------------------------------------------------------------


def _stored_commit(env: Env, ctx: CommitContext, d: DocumentCommit, raw: bytes) -> None:
    originals = DirOriginalsStore(env.store, env.record.path)
    put = originals.put(io.BytesIO(raw))
    with env.store.write(name="test.commit", exempt="document") as txn:
        report = commit_version(txn, ctx, d)
        originals.record(txn, put, source_version_id=d.version.source_version_id, has_secret=False)
    embed_all(env.store, ctx, report.delta)


def _holder(env: Env) -> Token:
    set_lease_verifier(lambda token: True)
    with env.store.write(name="test.fence") as txn:
        txn.execute("UPDATE corpus_meta SET value = '1' WHERE key = 'lease_generation'")
    return Token(corpus_uid=env.uid)


def _kinds(env: Env, svid: str) -> list[str]:
    sql = "SELECT kind FROM ledger_events WHERE source_version_id = ? ORDER BY event_id"
    return [r[0] for r in env.rows(sql, (svid,))]


def _object(env: Env, digest: str) -> Path:
    return env.record.path / "originals" / digest[:2] / digest


def test_expiry_effects_and_original_release__DAT_077(env: Env) -> None:
    ctx = commit_ctx(env.store, history=True, retention_versions=0, retention_days=1)
    raw = b"unique bytes of version one"
    v1 = doc(
        env.uid,
        "file:a.txt",
        [((), "alpha kept"), ((), "xray only"), ((), "row one"), ((), "row two")],
        content=raw,
        tables=[2, 3],
        regions=True,
        secrets=[(0, 5)],
    )
    _stored_commit(env, ctx, v1, raw)
    x = env.seq(v1.chunks[1].chunk_id)
    kept = env.seq(v1.chunks[0].chunk_id)
    v2 = doc(env.uid, "file:a.txt", [((), "alpha kept")])
    run_commit(env.store, with_now(ctx, DAY1), v2)
    assert env.orphaned(x) == [False]  # history on: still indexed until expiry
    id1, sid = v1.version.source_version_id, v1.source.source_id

    reports = run_expire(env.store, ctx, sid, now=LATER)

    version = env.version(id1)
    assert version.status == "expired" and version.expired_at == LATER
    assert not version.searchable and version.original_state == "stored"
    with env.store.read() as txn:
        repo, docs = ChunkRepo(txn), DocumentRepo(txn)
        assert repo.placements(id1) == [] and repo.regions(id1) == []
        assert repo.tables(id1) == [] and repo.cells(id1, "t0") == []
        assert docs.secret_findings(id1) == [] and repo.get_text(id1) is None
        assert len(docs.date_candidates(id1)) == 1 and len(docs.origins(id1)) == 1
        assert repo.get_chunk(v1.chunks[1].chunk_id) is None  # no other retained placement
        assert repo.get_chunk(v1.chunks[0].chunk_id) is not None  # live in v2
    assert env.orphaned(x) == [True] and env.orphaned(kept) == [False]
    assert not env.fts(x)
    kinds = _kinds(env, id1)
    assert kinds == ["added", "superseded", "expired"]
    assert [r.releasable_versions for r in reports] == [(id1,)]

    token = _holder(env)
    originals = DirOriginalsStore(env.store, env.record.path)
    purge = release_originals(originals, reports, lease=token)  # type: ignore[arg-type]
    digest = v1.version.content_sha256
    assert purge.purged == (digest,) and purge.bytes_freed == len(raw)
    assert not _object(env, digest).exists()
    assert env.version(id1).original_state == "purged"
    events = env.rows(
        "SELECT kind, detail_json FROM ledger_events WHERE source_version_id = ? ORDER BY event_id",
        (id1,),
    )
    assert [k for k, _ in events] == ["added", "superseded", "expired", "original_purged"]
    assert json.loads(events[-1][1])["bytes_freed"] == len(raw)

    # The current version of another source shares the object: file and row stay.
    shared = b"bytes two sources share"
    c1 = doc(env.uid, "file:c.txt", [((), "charlie one")], content=shared)
    _stored_commit(env, ctx, c1, shared)
    run_commit(env.store, with_now(ctx, DAY1), doc(env.uid, "file:c.txt", [((), "charlie two")]))
    d1 = doc(env.uid, "file:d.txt", [((), "delta one")], content=shared)
    _stored_commit(env, ctx, d1, shared)
    reports = run_expire(env.store, ctx, c1.source.source_id, now=LATER)
    purge = release_originals(originals, reports, lease=token)  # type: ignore[arg-type]
    digest = c1.version.content_sha256
    assert purge.purged == () and purge.bytes_freed == 0
    assert _object(env, digest).exists()
    assert env.rows("SELECT content_sha256 FROM originals WHERE content_sha256 = ?", (digest,))
    assert env.version(c1.version.source_version_id).original_state == "purged"
    assert env.version(d1.version.source_version_id).original_state == "stored"
    last = env.rows(
        "SELECT kind, detail_json FROM ledger_events WHERE source_version_id = ?"
        " ORDER BY event_id DESC LIMIT 1",
        (c1.version.source_version_id,),
    )[0]
    assert last[0] == "original_purged" and json.loads(last[1])["bytes_freed"] == 0


def test_release_errors_propagate_and_keep_stored__DAT_077(env: Env) -> None:
    ctx = commit_ctx(env.store, retention_versions=0, retention_days=1)
    raw = b"bytes of the version"
    v1 = doc(env.uid, "file:a.txt", [((), "alpha one")], content=raw)
    _stored_commit(env, ctx, v1, raw)
    run_commit(env.store, with_now(ctx, DAY1), doc(env.uid, "file:a.txt", [((), "alpha two")]))
    reports = run_expire(env.store, ctx, v1.source.source_id, now=LATER)
    originals = DirOriginalsStore(env.store, env.record.path)

    set_lease_verifier(lambda token: False)  # the lease is not held: stop
    with pytest.raises(LeaseLost):
        release_originals(originals, reports, lease=Token(corpus_uid=env.uid))  # type: ignore[arg-type]
    assert env.version(v1.version.source_version_id).original_state == "stored"
    assert _object(env, v1.version.content_sha256).exists()

    class Corrupt:
        def release(self, ids, *, lease):  # type: ignore[no-untyped-def]
            raise make_error("STO_DB_CORRUPT")

    with pytest.raises(Exception) as caught:
        release_originals(Corrupt(), reports, lease=Token())  # type: ignore[arg-type]
    assert getattr(caught.value, "code", None) == "STO_DB_CORRUPT"

    calls: list[list[str]] = []

    class Recording:
        def release(self, ids, *, lease):  # type: ignore[no-untyped-def]
            calls.append(list(ids))
            return PurgeReport((), (), 0)

    nothing = PropagationReport((), 0, 0, 0, 0, (), None, reports[0].delta)
    assert release_originals(Recording(), [nothing], lease=Token()) == PurgeReport((), (), 0)  # type: ignore[arg-type]
    assert calls == []  # nothing to release: no call, no lease needed


@pytest.mark.slow
def test_expiry_release_resumed_after_crash__DAT_077(env: Env) -> None:
    ctx = commit_ctx(env.store, retention_versions=0, retention_days=1)
    raw = b"bytes released after a crash"
    v1 = doc(env.uid, "file:a.txt", [((), "alpha one")], content=raw)
    _stored_commit(env, ctx, v1, raw)
    run_commit(env.store, with_now(ctx, DAY1), doc(env.uid, "file:a.txt", [((), "alpha two")]))
    id1, sid = v1.version.source_version_id, v1.source.source_id

    child = run_py("records", "expire", str(env.data_home), env.uid, sid, LATER, "0", "1")
    try:
        line = read_line(child)
        assert line == "committed " + json.dumps([id1])
    finally:
        stop(child)  # killed, tree and all, before its release

    def settled() -> bool:  # the first read after a killed writer may fail on Windows
        try:
            return env.version(id1).status == "expired"
        except Exception:  # noqa: BLE001
            return False

    wait_for(settled, timeout=WAIT_S, what="the expired version to be readable")
    assert env.version(id1).original_state == "stored"
    assert _object(env, v1.version.content_sha256).exists()

    reports = run_expire(env.store, ctx, sid, now=LATER)  # expires nothing new
    assert [r.ledger_event_id for r in reports] == [None]
    assert [r.releasable_versions for r in reports] == [(id1,)]
    purge = release_originals(
        DirOriginalsStore(env.store, env.record.path),
        reports,
        lease=_holder(env),  # type: ignore[arg-type]
    )
    assert purge.purged == (v1.version.content_sha256,)
    assert env.version(id1).original_state == "purged"
    # Not an order: the `expired` event was written by the killed child, whose ids come from its
    # own clock state and sort apart from this process's (`uuid7` is increasing within one
    # process only), so `ORDER BY event_id` is not the order of events across the two.
    kinds = _kinds(env, id1)
    assert sorted(kinds) == sorted(["added", "superseded", "expired", "original_purged"]), kinds


# --- DAT-160, DAT-072 ----------------------------------------------------------------------------


def test_lost_chunk_removes_index_and_stales_dependents__DAT_160__DAT_072(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = commit_ctx(env.store)
    v1 = seed_source(env, ctx, "file:a.txt", "alpha kept", "bravoword lost")
    w = seed_source(env, ctx, "file:w.txt", "whiskey live")
    b = env.seq(v1.chunks[1].chunk_id)
    stale_art, stale_links = artifact(
        "entity", [chunk_input(v1, 1), chunk_input(w, 0)], roles=["support"] * 2, text="s"
    )
    gone_art, gone_links = artifact("entity", [chunk_input(v1, 1)], roles=["support"], text="g")
    stale_id = regen(env, ctx, stale_art, stale_links)
    gone_id = regen(env, ctx, gone_art, gone_links)

    def snapshot(store: SqliteCorpusStore) -> tuple:
        with store.read() as txn:
            return (
                txn.query("SELECT rowid FROM chunk_fts WHERE rowid = ?", (b,)),
                txn.query("SELECT orphaned_at IS NULL FROM embeddings WHERE chunk_seq = ?", (b,)),
                txn.query("SELECT artifact_id, status FROM derived_artifacts ORDER BY 1"),
            )

    before = snapshot(env.store)
    seen: list[tuple] = []
    inside, done = threading.Event(), threading.Event()
    real = DocumentRepo.append_event

    def pausing(self, event):  # type: ignore[no-untyped-def]
        if event.kind == "superseded":
            inside.set()
            assert done.wait(WAIT_S)
        return real(self, event)

    def reader() -> None:
        assert inside.wait(WAIT_S)
        other = SqliteCorpusStore.open(env.record, "read", env.cfg)  # type: ignore[arg-type]
        try:
            seen.append(snapshot(other))
        finally:
            other.close()
            done.set()

    monkeypatch.setattr(DocumentRepo, "append_event", pausing)
    thread = threading.Thread(target=reader)
    thread.start()
    try:
        run_commit(env.store, ctx, doc(env.uid, "file:a.txt", [((), "alpha kept")]))
    finally:
        inside.set()
        done.set()
        thread.join(WAIT_S)

    assert seen == [before]  # nothing in between was visible
    assert not env.fts(b) and env.orphaned(b) == [True]
    assert env.art(stale_id).status == "stale"
    assert env.art(gone_id).status == "tombstoned"


# --- DAT-163, DAT-164 ----------------------------------------------------------------------------


def _two_source_artifacts(env: Env, ctx: CommitContext) -> tuple[DocumentCommit, ...]:
    a = seed_source(env, ctx, "file:a.txt", "alpha chunk")
    b = seed_source(env, ctx, "file:b.txt", "bravo chunk")
    d = seed_source(env, ctx, "file:d.txt", "delta chunk")
    return a, b, d


def test_artifact_over_two_sources__DAT_163(env: Env) -> None:
    ctx = commit_ctx(env.store)
    a, b, _ = _two_source_artifacts(env, ctx)
    art, links = artifact(
        "table_summary", [chunk_input(a, 0), chunk_input(b, 0)], roles=["support"] * 2,
        text="summary over two sources",
    )  # fmt: skip
    aid = regen(env, ctx, art, links)

    run_remove(env.store, ctx, a.source.source_id)
    found = env.art(aid)
    assert found.status == "stale" and found.text == "summary over two sources"

    run_remove(env.store, ctx, b.source.source_id)
    found = env.art(aid)
    assert found.status == "tombstoned" and found.text is None
    assert found.artifact_id == aid and found.kind == "table_summary"
    assert found.generator == art.generator and found.input_fingerprint == art.input_fingerprint
    with env.store.read() as txn:
        assert ArtifactRepo(txn).links(aid) == sorted(
            links, key=lambda k: (k.input_id, k.input_kind, k.role)
        )


def test_stale_and_tombstoned_not_reported_valid__DAT_164(env: Env) -> None:
    ctx = commit_ctx(env.store)
    a, b, d = _two_source_artifacts(env, ctx)
    t1, l1 = artifact(
        "table_summary", [chunk_input(a, 0), chunk_input(b, 0)], roles=["support"] * 2,
        text="tangoword summary",
    )  # fmt: skip
    t2, l2 = artifact(
        "table_summary", [chunk_input(b, 0), chunk_input(d, 0)], roles=["support"] * 2,
        text="umbrellaword summary",
    )  # fmt: skip
    id1, id2 = regen(env, ctx, t1, l1), regen(env, ctx, t2, l2)
    with env.store.read() as txn:
        index1, index2 = ArtifactRepo(txn).index_id(id1), ArtifactRepo(txn).index_id(id2)
    assert env.search("tangoword", ctx) == [index1]

    def returnable(mode: str) -> dict[str, str]:
        with env.store.read() as txn:
            return ArtifactRepo(txn).returnable([id1, id2], stale_derived=mode)  # type: ignore[arg-type]

    run_remove(env.store, ctx, a.source.source_id)
    assert returnable("exclude") == {id2: "valid"}
    assert returnable("flag") == {id1: "stale", id2: "valid"}
    run_remove(env.store, ctx, b.source.source_id)
    assert returnable("exclude") == {}
    assert returnable("flag") == {id2: "stale"}  # the tombstoned one never
    assert env.search("tangoword", ctx) == [] and env.search("umbrellaword", ctx) == []
    assert not env.fts(index1) and not env.fts(index2)


# --- DAT-165 -------------------------------------------------------------------------------------


def test_regeneration_identity__DAT_165(env: Env) -> None:
    ctx = commit_ctx(env.store)
    a, b, d = _two_source_artifacts(env, ctx)
    art, links = artifact(
        "table_summary", [chunk_input(a, 0), chunk_input(b, 0)], roles=["support"] * 2,
        text="first text",
    )  # fmt: skip
    aid = regen(env, ctx, art, links)
    run_remove(env.store, ctx, a.source.source_id)
    old = env.art(aid)
    assert old.status == "stale"
    # Its lost input is placed in a current version again, so every input is live: over a lost
    # input the rewrite would not be `valid` (DAT-160, DAT-170; review R9-F4).
    readded = doc(env.uid, "file:a.txt", [((), "alpha chunk")], content=b"alpha again")
    run_commit(env.store, ctx, readded)
    assert env.art(aid).status == "stale"

    again, again_links = artifact(
        "table_summary", [chunk_input(a, 0), chunk_input(b, 0)], roles=["support"] * 2,
        text="second text", generated_at=DAY2,
    )  # fmt: skip
    before = env.epoch()
    assert regen(env, ctx, again, again_links) == aid
    new = env.art(aid)
    assert (new.text, new.status, new.generated_at) == ("second text", "valid", DAY2)
    assert new.text_sha256 == again.text_sha256 != old.text_sha256
    for field in ("artifact_id", "kind", "generator", "input_fingerprint", "artifact_seq"):
        assert getattr(new, field) == getattr(old, field)
    assert env.epoch() == (before[0] + 1, "artifact")
    assert env.search("second", ctx) == [_artifact_index(env, aid)]

    # A valid one is skipped: nothing written.
    with env.store.write(name="test.regen") as txn:
        changes = txn.query("SELECT total_changes()")[0][0]
        assert regenerate_artifact(txn, ctx, again, again_links).artifact_id == aid
        assert txn.query("SELECT total_changes()")[0][0] == changes
    assert env.epoch() == (before[0] + 1, "artifact")

    # Changed input: a new id, the old one tombstoned.
    changed, changed_links = artifact(
        "table_summary", [chunk_input(b, 0), chunk_input(d, 0)], roles=["support"] * 2,
        text="third text",
    )  # fmt: skip
    new_id = regen(env, ctx, changed, changed_links, replaces=aid)
    assert new_id != aid and env.art(new_id).status == "valid"
    assert env.art(aid).status == "tombstoned"
    assert env.search("second", ctx) == []

    # Changed generator: a new id too.
    gen2 = dataclasses.replace(changed.generator, generator_fingerprint="e" * 64)
    other, other_links = artifact(
        "table_summary", [chunk_input(b, 0), chunk_input(d, 0)], roles=["support"] * 2,
        text="fourth text", generator=gen2,
    )  # fmt: skip
    newest = regen(env, ctx, other, other_links, replaces=new_id)
    assert newest not in (aid, new_id) and env.art(new_id).status == "tombstoned"


def _artifact_index(env: Env, aid: str) -> int:
    with env.store.read() as txn:
        return ArtifactRepo(txn).index_id(aid)


def test_regeneration_returns_its_index_delta__TIR_026__DAT_165(env: Env) -> None:
    """Review R9-F6: the caller learns the `embed` job a regenerated indexable artifact needs."""
    ctx = commit_ctx(env.store)  # dense on
    a = seed_source(env, ctx, "file:a.txt", "alpha chunk")
    art, links = artifact(
        "table_summary", [chunk_input(a, 0)], roles=["support"], text="summaryword one"
    )
    made = regen_result(env, ctx, art, links)
    index = _artifact_index(env, made.artifact_id)
    assert made.status == "valid"
    assert made.delta.wanting_vector == (index,) and made.delta.jobs == ("embed",)

    skipped = regen_result(env, ctx, art, links)  # valid: written nothing, nothing to embed
    assert (skipped.artifact_id, skipped.status) == (made.artifact_id, "valid")
    assert skipped.delta.wanting_vector == () and skipped.delta.jobs == ()


def test_regeneration_after_support_lost_is_not_valid__DAT_160__DAT_165(env: Env) -> None:
    """Review R9-F4: a regeneration job reads its inputs, the source holding its only support is
    removed and committed, then the job's accepting transaction calls `regenerate_artifact`.
    Spec 01 section 9 step 6 gives the status (DAT-160: never `valid` with only lost support):
    no live `support` or `member` input, `tombstoned`; some, `stale` (a lost `context` input
    too). The same id is left as the propagation made it; a new id is created with that status.
    None is indexed, and the audit of the removal stays empty."""
    ctx = commit_ctx(env.store)
    x = seed_source(env, ctx, "file:x.txt", "xray chunk")
    y = seed_source(env, ctx, "file:y.txt", "yankee chunk")
    art, links = artifact(
        "table_summary", [chunk_input(x, 0)], roles=["support"], text="sameword first"
    )
    aid = regen(env, ctx, art, links)
    pair, pair_links = artifact(
        "table_summary", [chunk_input(x, 0), chunk_input(y, 0)], roles=["support"] * 2,
        text="pairword first",
    )  # fmt: skip
    pair_id = regen(env, ctx, pair, pair_links)
    # What the job read before the removal.
    pair_again, pair_again_links = artifact(
        "table_summary", [chunk_input(x, 0), chunk_input(y, 0)], roles=["support"] * 2,
        text="pairword again",
    )  # fmt: skip
    again, again_links = artifact(
        "table_summary", [chunk_input(x, 0)], roles=["support"], text="sameword again",
        generated_at=DAY2,
    )  # fmt: skip
    gen2 = dataclasses.replace(GENERATOR, generator_fingerprint="e" * 64)
    other, other_links = artifact(
        "table_summary", [chunk_input(x, 0)], roles=["support"], text="newgenword",
        generator=gen2,
    )  # fmt: skip
    mixed, mixed_links = artifact(
        "table_summary", [chunk_input(x, 0), chunk_input(y, 0)], roles=["support"] * 2,
        text="mixedword",
    )  # fmt: skip
    context, context_links = artifact(
        "table_summary", [chunk_input(y, 0), chunk_input(x, 0)], roles=["support", "context"],
        text="contextword", item_key="context",
    )  # fmt: skip

    removal = run_remove(env.store, ctx, x.source.source_id)
    assert env.art(aid).status == "tombstoned" and env.art(pair_id).status == "stale"

    # The same id: left tombstoned, nothing written, no epoch raise.
    before = env.epoch()
    with env.store.write(name="test.regen") as txn:
        changes = txn.query("SELECT total_changes()")[0][0]
        same = regenerate_artifact(txn, ctx, again, again_links)
        assert txn.query("SELECT total_changes()")[0][0] == changes
    assert (same.artifact_id, same.status) == (aid, "tombstoned")
    assert same.delta.wanting_vector == () and same.delta.jobs == ()
    assert env.art(aid).status == "tombstoned" and env.art(aid).text is None
    assert env.epoch() == before

    # The same id with support left: rewritten (DAT-165) with step 6's status, `stale`.
    rewritten = regen_result(env, ctx, pair_again, pair_again_links)
    assert (rewritten.artifact_id, rewritten.status) == (pair_id, "stale")
    assert rewritten.delta.wanting_vector == () and rewritten.delta.jobs == ()
    found = env.art(pair_id)
    assert (found.status, found.text, found.invalid_reason) == (
        "stale",
        "pairword again",
        "input_lost",
    )
    assert env.epoch() == (before[0] + 1, "artifact")

    # New ids over the lost chunk.
    created = {
        "tombstoned": regen_result(env, ctx, other, other_links),
        "stale": regen_result(env, ctx, mixed, mixed_links),
        "stale ": regen_result(env, ctx, context, context_links, item_key="context"),
    }
    for want, made in created.items():
        found = env.art(made.artifact_id)
        assert made.status == found.status == want.strip(), want
        assert found.invalid_reason == "input_lost" and found.invalidated_at == NOW
        assert made.delta.wanting_vector == () and made.delta.jobs == ()
        assert not env.fts(_artifact_index(env, made.artifact_id))
    assert env.art(created["tombstoned"].artifact_id).text is None
    assert env.art(created["stale"].artifact_id).text == "mixedword"
    assert env.art(created["stale "].artifact_id).text == "contextword"
    assert len({m.artifact_id for m in created.values()}) == 3
    for word in ("sameword", "pairword", "newgenword", "mixedword", "contextword"):
        assert env.search(word, ctx) == [], word
    with env.store.read() as txn:
        ids = [aid, pair_id, *(m.artifact_id for m in created.values())]
        assert ArtifactRepo(txn).returnable(ids, stale_derived="exclude") == {}
    assert _audit_after(env, removal) == []


# --- DAT-166 -------------------------------------------------------------------------------------


def test_reprocess_runs_full_propagation__DAT_166(env: Env) -> None:
    ctx = commit_ctx(env.store)
    blocks = [((), "alpha first"), ((), "bravo second")]
    v1 = doc(env.uid, "file:a.txt", blocks, secrets=[(0, 5)])
    r1 = run_commit(env.store, ctx, v1)
    embed_all(env.store, ctx, r1.delta)
    old_seqs = [env.seq(c.chunk_id) for c in v1.chunks]
    svid = v1.version.source_version_id
    before = env.epoch()

    v1b = doc(env.uid, "file:a.txt", blocks, chunker_version="2", secrets=[(6, 11)])
    assert v1b.version.source_version_id == svid
    report = run_reprocess(env.store, ctx, v1b)

    assert set(report.lost) == {c.chunk_id for c in v1.chunks}
    with env.store.read() as txn:
        repo, docs = ChunkRepo(txn), DocumentRepo(txn)
        for c in v1.chunks:
            assert repo.get_chunk(c.chunk_id) is None
        new_chunks = [repo.get_chunk(c.chunk_id) for c in v1b.chunks]
        assert all(c is not None and c.indexed for c in new_chunks)
        assert repo.placements(svid) == list(v1b.placements)
        assert docs.secret_findings(svid) == list(v1b.secret_findings)
        assert len(docs.date_candidates(svid)) == 2  # added, not replaced
        version = docs.get_version(svid)
    for seq in old_seqs:
        assert not env.fts(seq) and env.orphaned(seq) == [True]
    new_seqs = tuple(sorted(c.chunk_seq for c in new_chunks))  # type: ignore[union-attr]
    assert report.delta.wanting_vector == new_seqs
    assert all(env.fts(s) for s in new_seqs)
    assert version.status == "current" and version.searchable
    assert version.processing_fingerprint == v1b.version.processing_fingerprint
    detail = json.loads(env.rows(
        "SELECT detail_json FROM ledger_events WHERE kind = 'reprocessed'")[0][0])  # fmt: skip
    assert detail["processing_fingerprint_before"] == v1.version.processing_fingerprint
    assert detail["processing_fingerprint_after"] == v1b.version.processing_fingerprint
    assert detail["chunk_count_before"] == detail["chunk_count_after"] == 2
    assert env.epoch() == (before[0] + 1, "propagation")


def test_reprocess_with_changed_index_header_replaces_row__DAT_166__TIR_063(env: Env) -> None:
    """Spec 01 section 9 step 1 (a reprocess does the same for the chunks it keeps): the kept
    chunk's header is written in place, its keyword row is rebuilt from the new header, and it is
    listed for re-embedding, its vector not orphaned (review R9-F1; until FB-13a the old header,
    row and vector were kept)."""
    ctx = commit_ctx(env.store)
    v1 = doc(env.uid, "file:a.txt", [((), "alpha body", "oldheaderword")])
    r1 = run_commit(env.store, ctx, v1)
    embed_all(env.store, ctx, r1.delta)
    seq = env.seq(v1.chunks[0].chunk_id)

    v1b = doc(env.uid, "file:a.txt", [((), "alpha body", "newheaderword")], parser_version="2")
    assert v1b.chunks[0].chunk_id == v1.chunks[0].chunk_id
    report = run_reprocess(env.store, ctx, v1b)

    assert report.lost == () and report.delta.wanting_vector == ()
    assert report.delta.reembed == (seq,) and report.delta.jobs == ("embed",)
    with env.store.read() as txn:
        assert ChunkRepo(txn).get_chunk(v1.chunks[0].chunk_id).index_header == "newheaderword"  # type: ignore[union-attr]
    assert env.search("newheaderword", ctx) == [seq]
    assert env.search("oldheaderword", ctx) == []
    assert env.orphaned(seq) == [False]
    assert report.audit == () and _audit_after(env, report) == []


# --- DAT-141, DAT-143 ----------------------------------------------------------------------------


def test_context_input_lost_stales_with_support_left__DAT_141(env: Env) -> None:
    ctx = commit_ctx(env.store)
    a = seed_source(env, ctx, "file:a.txt", "alpha support")
    b = seed_source(env, ctx, "file:b.txt", "bravo context")
    d = seed_source(env, ctx, "file:d.txt", "delta context")
    art, links = artifact(
        "entity",
        [chunk_input(a, 0), chunk_input(b, 0), chunk_input(d, 0)],
        roles=["support", "context", "context"],
        text="e",
    )
    aid = regen(env, ctx, art, links)
    report = run_remove(env.store, ctx, b.source.source_id)
    first = env.art(aid)
    assert first.status == "stale" and first.text == "e"
    assert (report.staled, report.tombstoned) == (1, 0)

    # A second lost context input: still stale, not written again, not counted again.
    report = run_remove(env.store, with_now(ctx, DAY2), d.source.source_id)
    again = env.art(aid)
    assert again.status == "stale" and (report.staled, report.tombstoned) == (0, 0)
    assert (again.invalidated_at, again.invalid_reason) == (
        first.invalidated_at,
        first.invalid_reason,
    )


def test_closure_follows_artifact_dependents__DAT_143(env: Env) -> None:
    ctx = commit_ctx(env.store)
    x_doc = seed_source(env, ctx, "file:x.txt", "xray chunk")
    y_doc = seed_source(env, ctx, "file:y.txt", "yankee chunk")
    a1, l1 = artifact("entity", [chunk_input(x_doc, 0)], roles=["support"], text="a1")
    id1 = regen(env, ctx, a1, l1)
    a2, l2 = artifact("relation", [("artifact", id1, a1.text_sha256)], roles=["support"], text="a2")
    id2 = regen(env, ctx, a2, l2)
    a3, l3 = artifact(
        "relation", [("artifact", id1, a1.text_sha256), chunk_input(y_doc, 0)],
        roles=["support", "support"], text="a3",
    )  # fmt: skip
    id3 = regen(env, ctx, a3, l3)

    report = run_remove(env.store, ctx, x_doc.source.source_id)
    assert env.art(id1).status == "tombstoned"
    assert env.art(id2).status == "tombstoned"
    assert env.art(id3).status == "stale"
    assert (report.staled, report.tombstoned) == (1, 2)


# --- R3-F1: tombstoned artifacts in step 6 -------------------------------------------------------


def test_tombstoned_artifact_skipped_and_only_rewritten__DAT_164__DAT_165(env: Env) -> None:
    ctx = commit_ctx(env.store)
    a = seed_source(env, ctx, "file:a.txt", "alpha support")
    c = seed_source(env, ctx, "file:c.txt", "charlie context")
    art, links = artifact(
        "entity", [chunk_input(a, 0), chunk_input(c, 0)], roles=["support", "context"], text="e"
    )
    aid = regen(env, ctx, art, links)
    run_remove(env.store, ctx, a.source.source_id)
    assert env.art(aid).status == "tombstoned"
    first = env.art(aid)

    # The support chunk is live again (new content holding it), then the context input is lost.
    again = doc(env.uid, "file:a.txt", [((), "alpha support")], content=b"other bytes")
    run_commit(env.store, ctx, again)
    report = run_remove(env.store, ctx, c.source.source_id)
    found = env.art(aid)
    assert found.status == "tombstoned" and found.text is None
    assert (found.invalidated_at, found.invalid_reason) == (
        first.invalidated_at,
        first.invalid_reason,
    )
    assert (report.staled, report.tombstoned) == (0, 0)
    with env.store.read() as txn:
        assert ArtifactRepo(txn).returnable([aid], stale_derived="flag") == {}

    with pytest.raises(ValueError):  # `valid` needs text: only `rewrite` brings it back
        with env.store.write(name="test.valid") as txn:
            ArtifactRepo(txn).set_status(aid, "valid", at=NOW, reason=None)
    # Only a rewrite brings it back. Its context input is lost and its support live, so step 6
    # gives `stale`, not `valid` (DAT-160, DAT-170; review R9-F4).
    assert regen(env, ctx, art, links) == aid
    assert env.art(aid).status == "stale" and env.art(aid).text == "e"
    assert env.art(aid).invalid_reason == "input_lost"
    with env.store.read() as txn:
        assert ArtifactRepo(txn).returnable([aid], stale_derived="flag") == {aid: "stale"}


# --- DAT-171, DAT-170 ----------------------------------------------------------------------------


def _audit_after(env: Env, report: PropagationReport) -> list[str]:
    indexing = commit_ctx(env.store).indexing
    with env.store.read() as txn:
        return audit_lost(txn, report.lost, indexing=indexing, index_ids=report.lost_index_ids)


def test_audit_empty_after_each_operation__DAT_171(env: Env) -> None:
    ctx = commit_ctx(env.store, retention_versions=0, retention_days=1)
    v1 = seed_source(env, ctx, "file:a.txt", "alpha kept", "bravo lost")
    art, links = artifact("entity", [chunk_input(v1, 1)], roles=["support"], text="e")
    regen(env, ctx, art, links)

    sup = run_commit(
        env.store, with_now(ctx, DAY1), doc(env.uid, "file:a.txt", [((), "alpha kept")])
    )
    assert sup.lost and sup.audit == () and _audit_after(env, sup) == []
    rem = run_remove(env.store, ctx, v1.source.source_id)
    assert rem.lost and rem.audit == () and _audit_after(env, rem) == []
    expired = run_expire(env.store, ctx, v1.source.source_id, now=LATER)
    assert len(expired) == 2
    for report in expired:
        assert report.audit == () and _audit_after(env, report) == []


def test_audit_reports_without_rollback__DAT_170(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ctx = commit_ctx(env.store)
    v1 = seed_source(env, ctx, "file:a.txt", "alpha kept", "bravo lost")
    lost_id = v1.chunks[1].chunk_id
    real = propagate_module.index_changes

    def skipping(txn, ictx, added, removed, artifacts_added, artifacts_removed, **kw):  # type: ignore[no-untyped-def]
        kept = [r for r in removed if r != lost_id]
        return real(txn, ictx, added, kept, artifacts_added, artifacts_removed, **kw)

    monkeypatch.setattr(propagate_module, "index_changes", skipping)
    caplog.set_level(logging.ERROR, logger="retrellysrag.ingest.propagate")
    report = run_commit(env.store, ctx, doc(env.uid, "file:a.txt", [((), "alpha kept")]))

    assert report.audit and all(lost_id in p for p in report.audit)
    assert sorted(p.split(":")[0] for p in report.audit) == ["keyword", "vectors"]
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and lost_id in errors[0]
    assert env.version(v1.version.source_version_id).status == "superseded"  # committed
    assert _audit_after(env, report)  # the problem is really there

    # Under searchable history an indexed lost chunk's keyword row is not a problem.
    monkeypatch.setattr(propagate_module, "index_changes", real)
    on = commit_ctx(env.store, history=True)
    w = seed_source(env, on, "file:w.txt", "whiskey kept", "xray lost")
    report = run_commit(env.store, on, doc(env.uid, "file:w.txt", [((), "whiskey kept")]))
    x = env.seq(w.chunks[1].chunk_id)
    assert report.lost == (w.chunks[1].chunk_id,) and env.fts(x)
    assert report.audit == () and _audit_after(env, report) == []


def test_audit_decides_indexed_from_placements__DAT_170__DAT_012(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Review R9-F3: a defect that leaves `indexed = 1` on a lost chunk with no placement in a
    searchable version (here `refresh_indexed` writes nothing) also leaves its keyword row and
    live vector, because `index_changes` follows the same flag. The audit decides "no longer
    indexed" from placements (DAT-012), so it reports the rows, and the stale flag too."""
    ctx = commit_ctx(env.store)
    v1 = seed_source(env, ctx, "file:a.txt", "alpha kept", "bravo lost")
    lost_id = v1.chunks[1].chunk_id
    b = env.seq(lost_id)
    monkeypatch.setattr(ChunkRepo, "refresh_indexed", lambda self, seqs: IndexedChange((), ()))
    caplog.set_level(logging.ERROR, logger="retrellysrag.ingest.propagate")
    report = run_commit(env.store, ctx, doc(env.uid, "file:a.txt", [((), "alpha kept")]))

    assert report.lost == (lost_id,)
    with env.store.read() as txn:  # the defect: flag, keyword row and vector all kept
        assert ChunkRepo(txn).get_chunk(lost_id).indexed  # type: ignore[union-attr]
    assert env.fts(b) and env.orphaned(b) == [False]
    assert not env.version(v1.version.source_version_id).searchable

    kinds = sorted(p.split(":")[0] for p in report.audit)
    assert kinds == ["indexed flag", "keyword", "vectors"]
    assert all(lost_id in p for p in report.audit)
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and lost_id in errors[0]
    assert sorted(p.split(":")[0] for p in _audit_after(env, report)) == kinds


# --- STO-151 -------------------------------------------------------------------------------------


def _ops(env: Env, ctx: CommitContext, tag: str):  # type: ignore[no-untyped-def]
    """Each operation as (name, reason, setup, act); `tag` keeps the rows of two rounds apart."""

    def doc_of(name: str, *texts: str) -> DocumentCommit:
        return doc(env.uid, f"file:{tag}-{name}.txt", [((), f"{tag} {t}") for t in texts])

    def commit_setup() -> DocumentCommit:
        return doc_of("commit", "commit one")

    def remove_setup() -> str:
        d = doc_of("remove", "remove one")
        run_commit(env.store, ctx, d)
        return d.source.source_id

    def expire_setup() -> str:
        for i in range(3):
            stamp = f"2026-11-2{i}T10:00:00.000Z"
            run_commit(env.store, with_now(ctx, stamp), doc_of("expire", f"expire {i}"))
        return doc_of("expire").source.source_id

    def reprocess_setup() -> DocumentCommit:
        run_commit(env.store, ctx, doc_of("re", "re one"))
        return doc(env.uid, f"file:{tag}-re.txt", [((), f"{tag} re one")], chunker_version="9")

    def unsearch_setup() -> str:
        on = with_now(ctx, NOW, history_searchable=True)
        run_commit(env.store, on, doc_of("un", "un one", "un two"))
        run_commit(env.store, on, doc_of("un", "un one"))
        return doc_of("un").source.source_id

    def regen_setup():  # type: ignore[no-untyped-def]
        d = doc_of("art", "art chunk")
        run_commit(env.store, ctx, d)
        return artifact("table_summary", [chunk_input(d, 0)], roles=["support"], text="sum")

    expire_ctx = with_now(ctx, LATER, retention_versions=0, retention_days=1)
    return [
        ("commit_version", "document", commit_setup, lambda t, s: commit_version(t, ctx, s)),
        ("remove_source", "propagation", remove_setup,
         lambda t, s: remove_source(t, ctx, s, by_user=True)),
        ("expire_versions", "propagation", expire_setup,
         lambda t, s: expire_versions(t, expire_ctx, s, now=LATER)),
        ("reprocess_version", "propagation", reprocess_setup,
         lambda t, s: reprocess_version(t, ctx, s)),
        ("unsearch_superseded", "propagation", unsearch_setup,
         lambda t, s: unsearch_superseded(t, ctx, s)),
        ("regenerate_artifact", "artifact", regen_setup,
         lambda t, s: regenerate_artifact(t, ctx, s[0], s[1])),
    ]  # fmt: skip


def test_each_operation_raises_epoch_once__STO_151(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = commit_ctx(env.store)
    for name, reason, setup, act in _ops(env, ctx, "one"):
        subject = setup()
        before = env.epoch()
        with env.store.write(name="test.op", exempt="propagation") as txn:
            result = act(txn, subject)
        assert env.epoch() == (before[0] + 1, reason), name
        if name == "expire_versions":
            assert len(result) == 2  # two due versions, one raise

    # The same operations with `bump_epoch` doing nothing: the store's guard rolls each back.
    for name, _, setup, act in _ops(env, ctx, "two"):
        subject = setup()
        before = env.epoch()
        with monkeypatch.context() as patch:
            patch.setattr(env.store, "bump_epoch", lambda txn, reason: 0)
            with pytest.raises(RuntimeError, match="visible change without epoch raise"):
                with env.store.write(name="test.op", exempt="propagation") as txn:
                    act(txn, subject)
        assert env.epoch() == before, name


# --- FB-13a: a changed index header (TIR-063, STO-093; review R9-F1) -----------------------------


def test_kept_chunk_with_new_header_found_by_new_header__TIR_063__STO_093(env: Env) -> None:
    """A new version keeps a chunk (same `chunk_id`) with another index header, as a table's
    row group does when a header column is renamed (ING-142). The commit writes the header in
    place, the chunk's other columns unchanged; keyword search finds it by the new header and
    not the old one, in the commit's transaction and after it; it is in `reembed` with `embed`
    named, and its vector is not orphaned (TIR-063, STO-109)."""
    ctx = commit_ctx(env.store)
    v1 = doc(env.uid, "file:t.csv", [((), "row one", "oldhdr"), ((), "row two")])
    embed_all(env.store, ctx, run_commit(env.store, ctx, v1).delta)
    kept = v1.chunks[0].chunk_id
    seq = env.seq(kept)
    with env.store.read() as txn:
        before = ChunkRepo(txn).get_chunk(kept)
    vectors_before = env.rows("SELECT * FROM embeddings ORDER BY embedding_id")

    v2 = doc(env.uid, "file:t.csv", [((), "row one", "newhdr"), ((), "row three")])
    assert v2.chunks[0].chunk_id == kept
    assert v2.version.source_version_id != v1.version.source_version_id
    with env.store.write(name="test.commit", exempt="document") as txn:
        report = commit_version(txn, ctx, v2)
        inside = ctx.indexing.keyword.search(txn, "newhdr", weights=WEIGHTS, limit=5)
        assert [i for i, _ in inside] == [seq]
        assert ctx.indexing.keyword.search(txn, "oldhdr", weights=WEIGHTS, limit=5) == []

    assert env.search("newhdr", ctx) == [seq]
    assert env.search("oldhdr", ctx) == []
    with env.store.read() as txn:
        after = ChunkRepo(txn).get_chunk(kept)
    assert after == dataclasses.replace(before, index_header="newhdr")  # type: ignore[type-var]
    added_seq = env.seq(v2.chunks[1].chunk_id)
    assert report.delta.reembed == (seq,)
    assert report.delta.wanting_vector == (added_seq,)
    assert report.delta.jobs == ("embed",)
    assert env.rows("SELECT * FROM embeddings WHERE chunk_seq = ?", (seq,)) == [
        r for r in vectors_before if r[2] == seq
    ]  # the old vector still serves (STO-109)
    assert env.orphaned(seq) == [False]
    assert report.audit == () and _audit_after(env, report) == []

    # Dense off: the row follows, nothing is listed.
    off = with_now(ctx, DAY1, indexing=dataclasses.replace(ctx.indexing, dense=False))
    v3 = doc(env.uid, "file:t.csv", [((), "row one", "thirdhdr"), ((), "row four")])
    report = run_commit(env.store, off, v3)
    assert report.delta.reembed == () and "embed" not in report.delta.jobs
    assert env.search("thirdhdr", ctx) == [seq] and env.search("newhdr", ctx) == []


def test_unchanged_header_lists_nothing__DAT_162__TIR_063(env: Env) -> None:
    """A kept chunk with the same header is neither rewritten nor listed (DAT-162)."""
    ctx = commit_ctx(env.store)
    v1 = doc(env.uid, "file:u.txt", [((), "same body", "samehdr"), ((), "first")])
    embed_all(env.store, ctx, run_commit(env.store, ctx, v1).delta)
    v2 = doc(env.uid, "file:u.txt", [((), "same body", "samehdr"), ((), "second")])
    report = run_commit(env.store, ctx, v2)
    assert report.delta.reembed == ()
    assert report.delta.counts["keyword_replaced"] == 0


# --- FB-13a: a prefix that becomes or leaves `valid` (STO-093, TIR-063; review R9-F2) ------------


def test_prefix_becoming_or_leaving_valid_replaces_chunk_row__STO_093__TIR_063(
    env: Env,
) -> None:
    """Spec 01 section 9 step 6 and TIR-125 (a), the holder's own transactions: a prefix that
    becomes `valid` (regenerated, including one that replaces another) or leaves it (staled by
    propagation) rewrites its support chunk's keyword row from the prefix then `valid`, and
    lists the chunk for re-embedding, its vector kept serving."""
    ctx = commit_ctx(env.store)
    x = seed_source(env, ctx, "file:x.txt", "xray body")
    y = seed_source(env, ctx, "file:y.txt", "yankee body")
    z = seed_source(env, ctx, "file:z.txt", "zulu body")
    xs = env.seq(x.chunks[0].chunk_id)

    first, first_links = artifact(
        "context_prefix", [chunk_input(x, 0), chunk_input(y, 0)], roles=["support", "context"],
        text="prefixword one",
    )  # fmt: skip
    made = regen_result(env, ctx, first, first_links)
    assert made.status == "valid"
    assert env.search("prefixword", ctx) == [xs]
    assert made.delta.reembed == (xs,) and made.delta.jobs == ("embed",)

    # Its context chunk is lost: the prefix is `stale` and leaves the chunk's row.
    removal = run_remove(env.store, ctx, y.source.source_id)
    assert env.art(made.artifact_id).status == "stale"
    assert env.search("prefixword", ctx) == []
    assert env.search("xray", ctx) == [xs]
    assert removal.delta.reembed == (xs,) and "embed" in removal.delta.jobs
    assert env.orphaned(xs) == [False]
    assert removal.audit == () and _audit_after(env, removal) == []

    # Regenerated over another context chunk (a new id), replacing the stale one.
    second, second_links = artifact(
        "context_prefix", [chunk_input(x, 0), chunk_input(z, 0)], roles=["support", "context"],
        text="newprefixword two",
    )  # fmt: skip
    again = regen_result(env, ctx, second, second_links, replaces=made.artifact_id)
    assert again.status == "valid" and env.art(made.artifact_id).status == "tombstoned"
    assert env.search("newprefixword", ctx) == [xs]
    assert again.delta.reembed == (xs,)

    # A valid prefix replaced by another valid one: the row holds the new one only.
    gen2 = dataclasses.replace(GENERATOR, generator_fingerprint="e" * 64)
    third, third_links = artifact(
        "context_prefix", [chunk_input(x, 0), chunk_input(z, 0)], roles=["support", "context"],
        text="thirdprefixword", generator=gen2,
    )  # fmt: skip
    last = regen_result(env, ctx, third, third_links, replaces=again.artifact_id)
    assert env.art(again.artifact_id).status == "tombstoned"
    assert env.search("thirdprefixword", ctx) == [xs]
    assert env.search("newprefixword", ctx) == []
    assert last.delta.reembed == (xs,)

    # The support chunk itself is lost: removed from the indexes, nothing to re-embed.
    gone = run_remove(env.store, ctx, x.source.source_id)
    assert env.art(last.artifact_id).status == "tombstoned"
    assert gone.delta.reembed == () and not env.fts(xs)


# --- FB-13a: the audit and the history job through storage's interfaces (review R9-F7) ----------


class _RowsEverywhere:
    """A keyword or vector index of another backend that holds a row for every id."""

    def has_rows(self, txn, ids):  # type: ignore[no-untyped-def]
        return set(ids)

    def live_ids(self, txn, ids):  # type: ignore[no-untyped-def]
        return set(ids)


def test_audit_asks_the_index_protocols__DAT_170__MST_040(env: Env) -> None:
    """The audit finds index rows through `KeywordIndex.has_rows` and `VectorIndex.live_ids`,
    not by reading `chunk_fts` or `embeddings`, so another backend's rows are seen too."""
    ctx = commit_ctx(env.store)
    v1 = seed_source(env, ctx, "file:a.txt", "alpha kept", "bravo lost")
    lost_id = v1.chunks[1].chunk_id
    report = run_commit(env.store, ctx, doc(env.uid, "file:a.txt", [((), "alpha kept")]))
    assert report.lost == (lost_id,) and report.audit == ()
    other = dataclasses.replace(ctx.indexing, keyword=_RowsEverywhere(), vectors=_RowsEverywhere())
    with env.store.read() as txn:
        found = audit_lost(txn, report.lost, indexing=other, index_ids=report.lost_index_ids)
        assert audit_lost(txn, report.lost, indexing=ctx.indexing) == []
    assert sorted(p.split(":")[0] for p in found) == ["keyword", "vectors"]
    assert all(lost_id in p for p in found)


def test_ingest_reaches_storage_through_its_interfaces__MST_040() -> None:
    """No module of `ingest` runs SQL: every read and write goes through storage's repositories
    and the index protocols (review R9-F7, RF12-N3). A heuristic: no `.query(` or `.execute(`
    call and no SQL keyword at the start of a string."""
    import ast

    import retrellysrag.ingest as ingest_package

    root = Path(ingest_package.__file__).parent
    found: list[str] = []
    for path in repo_parse.python_files(root, recursive=False):
        for node in ast.walk(repo_parse.parsed(path)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("query", "execute", "executemany", "executescript"):
                    found.append(f"{path.name}:{node.lineno} .{node.func.attr}(")
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                head = node.value.lstrip().split(" ", 1)[0]
                if head in ("SELECT", "INSERT", "UPDATE", "DELETE", "WITH", "REPLACE"):
                    found.append(f"{path.name}:{node.lineno} {head}")
    assert found == []


def test_regeneration_result_exported__DAT_165(env: Env) -> None:
    """Review RF12-N3: `regenerate_artifact` returns a `Regeneration`, a public name, and its
    fields describe what the call did: the artifact's id and status, the one index delta."""
    import retrellysrag.ingest as ingest_package

    ctx = commit_ctx(env.store)
    a, b, _ = _two_source_artifacts(env, ctx)
    art, links = artifact(
        "table_summary", [chunk_input(a, 0), chunk_input(b, 0)], roles=["support"] * 2,
        text="exported word",
    )  # fmt: skip
    made = regen_result(env, ctx, art, links)
    assert "Regeneration" in ingest_package.__all__
    assert isinstance(made, ingest_package.Regeneration)
    assert (made.artifact_id, made.status) == (art.artifact_id, "valid")
    assert made.artifact_id == env.art(made.artifact_id).artifact_id
    assert env.search("exported", ctx) == [_artifact_index(env, made.artifact_id)]
    assert isinstance(made.delta.jobs, tuple) and made.delta.jobs != ()  # the embed job to enqueue


# --- FB-13a: rewrites and `_status_of_links` (reviews RF12-N1, RF12-N2) -------------------------


def test_tombstoned_artifact_rewritten_to_valid_when_inputs_live__DAT_165(env: Env) -> None:
    """RF12-N1: a tombstoned artifact whose inputs are all live again is rewritten (DAT-165:
    text, hash, `generated_at`, status) to `valid`, returned under `exclude` and indexed again."""
    ctx = commit_ctx(env.store)
    a = seed_source(env, ctx, "file:a.txt", "alpha support")
    art, links = artifact(
        "table_summary", [chunk_input(a, 0)], roles=["support"], text="summaryword first"
    )
    aid = regen(env, ctx, art, links)
    run_remove(env.store, ctx, a.source.source_id)
    assert env.art(aid).status == "tombstoned" and env.art(aid).text is None
    again = doc(env.uid, "file:a.txt", [((), "alpha support")], content=b"alpha bytes again")
    run_commit(env.store, ctx, again)  # the support chunk is live again
    assert env.art(aid).status == "tombstoned"

    rewritten, rewritten_links = artifact(
        "table_summary", [chunk_input(a, 0)], roles=["support"], text="summaryword back",
        generated_at=DAY2,
    )  # fmt: skip
    made = regen_result(env, ctx, rewritten, rewritten_links)
    assert (made.artifact_id, made.status) == (aid, "valid")
    found = env.art(aid)
    assert (found.status, found.text, found.generated_at) == ("valid", "summaryword back", DAY2)
    assert (found.invalidated_at, found.invalid_reason) == (None, None)
    with env.store.read() as txn:
        assert ArtifactRepo(txn).returnable([aid], stale_derived="exclude") == {aid: "valid"}
    assert env.search("summaryword", ctx) == [_artifact_index(env, aid)]


def _set_status(env: Env, artifact_id: str, status: str) -> None:
    """A constructed row: the status written directly, no propagation (RF12-N2)."""
    with env.store.write(name="test.status") as txn:
        ArtifactRepo(txn).set_status(artifact_id, status, at=DAY1, reason="input_changed")  # type: ignore[arg-type]
        env.store.bump_epoch(txn, "artifact")


def test_artifact_input_live_only_while_valid__DAT_160__DAT_165(env: Env) -> None:
    """RF12-N2, spec 01 section 9 step 6: an artifact input is live only while it is `valid`.
    Over a `stale` entity, a relation whose only grounding input it is is created `tombstoned`;
    with a live chunk support beside it, `stale`; never `valid`."""
    ctx = commit_ctx(env.store)
    x = seed_source(env, ctx, "file:x.txt", "xray chunk")
    entity, entity_links = artifact("entity", [chunk_input(x, 0)], roles=["support"], text="ent")
    eid = regen(env, ctx, entity, entity_links)
    _set_status(env, eid, "stale")
    member = ("artifact", eid, entity.text_sha256)

    only, only_links = artifact("relation", [member], roles=["member"], text="rel only")
    made = regen_result(env, ctx, only, only_links)
    assert made.status == env.art(made.artifact_id).status == "tombstoned"

    both, both_links = artifact(
        "relation", [member, chunk_input(x, 0)], roles=["member", "support"], text="rel both"
    )
    made = regen_result(env, ctx, both, both_links)
    assert made.status == env.art(made.artifact_id).status == "stale"


def test_stale_artifact_without_live_support_not_rewritten__DAT_160__DAT_165(env: Env) -> None:
    """RF12-N2: an existing `stale` artifact whose grounding inputs are none of them live is
    left as it is by a same-id regeneration (step 6 gives `tombstoned`; DAT-165 rewrites only
    toward a status the links allow): nothing is written, it is never made `valid`."""
    ctx = commit_ctx(env.store)
    x = seed_source(env, ctx, "file:x.txt", "xray chunk")
    entity, entity_links = artifact("entity", [chunk_input(x, 0)], roles=["support"], text="ent")
    eid = regen(env, ctx, entity, entity_links)
    member = ("artifact", eid, entity.text_sha256)
    rel, rel_links = artifact("relation", [member], roles=["support"], text="rel first")
    rid = regen(env, ctx, rel, rel_links)
    _set_status(env, eid, "stale")  # its only support is no longer live
    _set_status(env, rid, "stale")
    before = env.art(rid)

    again, again_links = artifact("relation", [member], roles=["support"], text="rel again")
    with env.store.write(name="test.regen") as txn:
        changes = txn.query("SELECT total_changes()")[0][0]
        made = regenerate_artifact(txn, ctx, again, again_links)
        assert txn.query("SELECT total_changes()")[0][0] == changes
    assert (made.artifact_id, made.status) == (rid, "stale")
    assert env.art(rid) == before
