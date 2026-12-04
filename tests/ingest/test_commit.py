"""Document commit (M1 P1 Task 20): `commit_version` and the transaction it runs in.

DAT-050 / STO-061 (a stored original only through `record`), DAT-073, DAT-147, DAT-160 to
DAT-162, DAT-280. Every operation runs inside the caller's write transaction over a real corpus
(`make_env`) with the real keyword and vector indexes (`commit_ctx`).
"""

from __future__ import annotations

import dataclasses
import io
import json
import logging
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.ingest import commit_version, regenerate_artifact
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.chunks import ChunkRepo
from retrellysrag.storage.corpus import (
    SqliteCorpusStore,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.documents import DocumentRepo
from retrellysrag.storage.originals import DirOriginalsStore
from retrellysrag.tiers import index_text_sha256
from tests.support.maint_fixtures import make_env
from tests.support.records import (
    FINGERPRINT,
    artifact,
    chunk_input,
    commit_ctx,
    doc,
    embed_all,
    index_text_of,
    run_commit,
    run_expire,
    run_remove,
    run_reprocess,
    seqs_of,
    with_now,
)

WAIT_S = 20.0


@dataclass
class Env:
    cfg: object
    record: CorpusRecord
    store: SqliteCorpusStore
    uid: str

    def rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)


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
        yield Env(cfg, record, store, record.corpus_uid)
    finally:
        store.close()


def epoch(env: Env) -> tuple[int, str]:
    state = env.store.epoch()
    return state.epoch, state.last_reason


def fts_rows(env: Env, seq: int) -> int:
    return len(env.rows("SELECT rowid FROM chunk_fts WHERE rowid = ?", (seq,)))


# --- DAT-161 -------------------------------------------------------------------------------------


def test_unchanged_sync_runs_nothing__DAT_161(env: Env) -> None:
    ctx = commit_ctx(env.store)
    d = doc(env.uid, "file:a.txt", [((), "alpha one"), ((), "alpha two")])
    first = run_commit(env.store, ctx, d)
    assert first.ledger_event_id is not None
    events = env.rows("SELECT event_id FROM ledger_events")
    before_epoch = epoch(env)

    with env.store.write(name="test.commit", exempt="document") as txn:
        changes = txn.query("SELECT total_changes()")[0][0]
        report = commit_version(txn, ctx, d)
        assert txn.query("SELECT total_changes()")[0][0] == changes

    assert report.ledger_event_id is None
    assert report.lost == () and report.staled == 0 and report.delta.wanting_vector == ()
    assert env.rows("SELECT event_id FROM ledger_events") == events
    assert epoch(env) == before_epoch


def test_known_version_not_current_is_refused__DAT_161(env: Env) -> None:
    ctx = commit_ctx(env.store)
    v1 = doc(env.uid, "file:a.txt", [((), "alpha one")])
    v2 = doc(env.uid, "file:a.txt", [((), "alpha two")])
    run_commit(env.store, ctx, v1)
    run_commit(env.store, ctx, v2)
    with pytest.raises(ValueError, match="reappear"):  # DAT-082 is P2's
        run_commit(env.store, ctx, v1)


# --- STO-061 (FB9-N3) ----------------------------------------------------------------------------


def test_commit_never_writes_a_stored_original__STO_061(env: Env) -> None:
    """A version reaches `stored` only through `OriginalsStore.record`, which checks the file."""
    ctx = commit_ctx(env.store)
    d = doc(env.uid, "file:a.txt", [((), "alpha one")])
    stored = dataclasses.replace(d, version=dataclasses.replace(d.version, original_state="stored"))
    with pytest.raises(ValueError, match="record"):
        run_commit(env.store, ctx, stored)
    assert env.rows("SELECT count(*) FROM source_versions") == [(0,)]

    originals = DirOriginalsStore(env.store, env.record.path)
    put = originals.put(io.BytesIO(d.text.text.encode("utf-8")))
    with env.store.write(name="test.commit", exempt="document") as txn:
        commit_version(txn, ctx, d)
        originals.record(txn, put, source_version_id=d.version.source_version_id, has_secret=False)
    assert env.rows("SELECT original_state FROM source_versions") == [("stored",)]


# --- DAT-162 -------------------------------------------------------------------------------------


def test_new_version_with_same_chunks_invalidates_nothing__DAT_162(env: Env) -> None:
    ctx = commit_ctx(env.store)
    blocks = [(("H",), "alpha first block"), (("H",), "beta second block")]
    v1 = doc(env.uid, "file:a.txt", blocks)
    r1 = run_commit(env.store, ctx, v1)
    embed_all(env.store, ctx, r1.delta)
    art, links = artifact(
        "entity", [chunk_input(v1, 0)], roles=["support"], text="an entity over alpha"
    )
    with env.store.write(name="test.regen") as txn:
        regenerate_artifact(txn, ctx, art, links)
    seqs = dict(seqs_of(env.store, [c.chunk_id for c in v1.chunks]))

    v2 = doc(env.uid, "file:a.txt", list(reversed(blocks)), separator="\n\n\n")
    assert v2.version.source_version_id != v1.version.source_version_id
    assert {c.chunk_id for c in v2.chunks} == {c.chunk_id for c in v1.chunks}
    r2 = run_commit(env.store, ctx, v2)

    assert r2.staled == r2.tombstoned == 0
    assert r2.lost == ()
    assert r2.delta.wanting_vector == ()
    assert "embed" not in r2.delta.jobs
    assert env.rows("SELECT count(*) FROM embeddings WHERE orphaned_at IS NOT NULL") == [(0,)]
    assert env.rows("SELECT status FROM derived_artifacts") == [("valid",)]
    assert dict(seqs_of(env.store, [c.chunk_id for c in v2.chunks])) == seqs


# --- DAT-160 -------------------------------------------------------------------------------------


def _state(store: SqliteCorpusStore) -> dict[str, object]:
    with store.read() as txn:
        q = txn.query
        return {
            "versions": q("SELECT source_version_id, status, searchable FROM source_versions"
                          " ORDER BY 1"),
            "placements": q("SELECT source_version_id, ordinal, chunk_seq FROM chunk_placements"
                            " ORDER BY 1, 2"),
            "fts": q("SELECT rowid FROM chunk_fts ORDER BY 1"),
            "orphans": q("SELECT chunk_seq, orphaned_at FROM embeddings ORDER BY 1"),
            "artifacts": q("SELECT artifact_id, status, text FROM derived_artifacts ORDER BY 1"),
            "chunks": q("SELECT chunk_seq, indexed FROM chunks ORDER BY 1"),
            "events": q("SELECT event_id FROM ledger_events ORDER BY 1"),
            "epoch": q("SELECT epoch, last_reason FROM index_epoch"),
        }  # fmt: skip


def test_propagation_is_one_transaction__DAT_160(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = commit_ctx(env.store)
    v1 = doc(env.uid, "file:a.txt", [((), "alpha kept"), ((), "beta lost")])
    r1 = run_commit(env.store, ctx, v1)
    embed_all(env.store, ctx, r1.delta)
    art, links = artifact("entity", [chunk_input(v1, 1)], roles=["support"], text="about beta")
    with env.store.write(name="test.regen") as txn:
        regenerate_artifact(txn, ctx, art, links)
    before = _state(env.store)

    inside = threading.Event()
    read_done = threading.Event()
    seen: dict[str, object] = {}
    real = DocumentRepo.append_event

    def failing(self, event):  # type: ignore[no-untyped-def]
        if event.kind != "superseded":
            return real(self, event)
        inside.set()
        assert read_done.wait(WAIT_S), "the reader did not read"
        raise RuntimeError("injected failure at step 10")

    def reader() -> None:
        assert inside.wait(WAIT_S)
        other = SqliteCorpusStore.open(env.record, "read", env.cfg)  # type: ignore[arg-type]
        try:
            seen.update(_state(other))
        finally:
            other.close()
            read_done.set()

    monkeypatch.setattr(DocumentRepo, "append_event", failing)
    thread = threading.Thread(target=reader)
    thread.start()
    try:
        v2 = doc(env.uid, "file:a.txt", [((), "alpha kept"), ((), "gamma new")])
        with pytest.raises(RuntimeError, match="injected"):
            run_commit(env.store, ctx, v2)
    finally:
        inside.set()
        read_done.set()
        thread.join(WAIT_S)
    assert seen == before  # a reader during the transaction sees the old state only
    assert _state(env.store) == before  # and the failure rolled every step back


# --- DAT-073 -------------------------------------------------------------------------------------


def _events(env: Env, sid: str) -> list[tuple[str, str, dict]]:
    return [
        (kind, svid, json.loads(detail))
        for kind, svid, detail in env.rows(
            "SELECT kind, source_version_id, detail_json FROM ledger_events WHERE source_id = ?"
            " ORDER BY event_id",
            (sid,),
        )
    ]


def test_ledger_event_per_status_change__DAT_073(env: Env) -> None:
    ctx = commit_ctx(env.store, retention_versions=0, retention_days=1)
    v1 = doc(env.uid, "file:a.txt", [((), "alpha one"), ((), "alpha two")])
    sid = v1.source.source_id
    id1 = v1.version.source_version_id
    r1 = run_commit(env.store, ctx, v1)
    assert _events(env, sid) == [("added", id1, _events(env, sid)[0][2])]
    assert _events(env, sid)[0][2]["chunk_count"] == 2
    assert r1.ledger_event_id == env.rows("SELECT event_id FROM ledger_events")[0][0]

    v2 = doc(env.uid, "file:a.txt", [((), "alpha one"), ((), "alpha three")])
    id2 = v2.version.source_version_id
    run_commit(env.store, with_now(ctx, "2026-11-21T10:00:00.000Z"), v2)
    events = _events(env, sid)
    assert [(k, v) for k, v, _ in events] == [("added", id1), ("added", id2), ("superseded", id1)]
    assert events[2][2]["replaced_by"] == id2
    assert {"artifacts_staled", "artifacts_tombstoned"} <= set(events[2][2])

    v3 = doc(env.uid, "file:a.txt", [((), "alpha one"), ((), "alpha three")], parser_version="2")
    assert v3.version.source_version_id == id2
    run_reprocess(env.store, ctx, v3)
    last = _events(env, sid)[-1]
    assert last[:2] == ("reprocessed", id2)
    assert last[2]["processing_fingerprint_before"] == v2.version.processing_fingerprint
    assert last[2]["processing_fingerprint_after"] == v3.version.processing_fingerprint

    run_remove(env.store, ctx, sid)
    assert _events(env, sid)[-1][:2] == ("removed", id2)

    run_expire(env.store, ctx, sid, now="2026-12-30T10:00:00.000Z")
    kinds = [(k, v) for k, v, _ in _events(env, sid)]
    assert sorted(kinds[5:]) == sorted([("expired", id1), ("expired", id2)])
    assert len(kinds) == 7  # no other event was written


# --- DAT-280 -------------------------------------------------------------------------------------


def test_commit_logs_without_text__DAT_280(env: Env, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    ctx = commit_ctx(env.store, retention_versions=0, retention_days=1)
    v1 = doc(
        env.uid,
        "file:zebrauri.txt",
        [((), "quokkatext one"), ((), "quokkatext two")],
        title="walrustitle",
    )
    sid = v1.source.source_id
    run_commit(env.store, ctx, v1)
    v2 = doc(env.uid, "file:zebrauri.txt", [((), "quokkatext one")], title="walrustitle")

    def lines() -> list[logging.LogRecord]:
        return [
            r for r in caplog.records
            if r.name == "retrellysrag.ingest.propagate" and r.levelno == logging.INFO
        ]  # fmt: skip

    for op in ("supersession", "removal", "expiry"):
        caplog.clear()
        if op == "supersession":
            run_commit(env.store, ctx, v2)
            ids = (v1.version.source_version_id, v2.version.source_version_id)
        elif op == "removal":
            run_remove(env.store, ctx, sid)
            ids = (v2.version.source_version_id,)
        else:
            run_expire(env.store, ctx, sid, now="2026-12-30T10:00:00.000Z")
            ids = (v1.version.source_version_id,)
        info = lines()
        assert len(info) == (2 if op == "expiry" else 1), op
        message = info[0].getMessage()
        for part in (sid, *ids, "staled=", "tombstoned=", "caches_purged=0", "duration_ms="):
            assert part in " ".join(r.getMessage() for r in info), (op, part)
        assert message.startswith("propagation")
        for record in caplog.records:
            text = record.getMessage()
            for marker in ("quokkatext", "walrustitle", "zebrauri"):
                assert marker not in text, (op, record.name)


# --- DAT-147 -------------------------------------------------------------------------------------


def test_index_entries_are_assets_removed_with_chunks__DAT_147(env: Env) -> None:
    ctx = commit_ctx(env.store)
    v1 = doc(env.uid, "file:a.txt", [((), "alpha kept"), ((), "xray lost")])
    r1 = run_commit(env.store, ctx, v1)
    embed_all(env.store, ctx, r1.delta)
    x = v1.chunks[1].chunk_id
    x_seq = seqs_of(env.store, [x])[x]
    x_hash = index_text_sha256(index_text_of(env.store, x_seq))
    assert fts_rows(env, x_seq) == 1

    run_commit(env.store, ctx, doc(env.uid, "file:a.txt", [((), "alpha kept")]))

    assert fts_rows(env, x_seq) == 0
    assert env.rows(
        "SELECT orphaned_at IS NOT NULL FROM embeddings WHERE chunk_seq = ?", (x_seq,)
    ) == [(1,)]
    vectors = ctx.indexing.vectors
    with env.store.read() as txn:
        assert vectors.get_vectors(txn, FINGERPRINT, [x_seq]) == {}
        found = vectors.find_vector(txn, FINGERPRINT, x_hash)
        assert ChunkRepo(txn).get_chunk(x) is not None  # still placed in the superseded version
    assert found is not None and found.index_id == x_seq and found.orphaned
    assert env.rows("SELECT count(*) FROM derived_artifacts") == [(0,)]
