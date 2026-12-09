"""The indexing entry point `index_changes` and the index text (M1 P1 Task 19).

TIR-025 to TIR-029, STO-283, MST-011, MST-064. Two kinds of index: recording fakes that satisfy
the `KeywordIndex` and `VectorIndex` protocols, and the real `SqliteKeywordIndex` and
`SqliteVectorIndex` of Tasks 16 and 17 over a corpus from `make_env`. Documents are seeded with
direct SQL for the source and version rows and with `ChunkRepo` and `ArtifactRepo` for the
chunks, placements and artifacts, inside the caller's write transaction, as ingestion does.
"""

from __future__ import annotations

import ast
import builtins
import hashlib
import io
import itertools
import json
import os
import pathlib
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

import retrellysrag.tiers.indexing as indexing_module
from retrellysrag.config.service import ConfigService
from retrellysrag.model.data import (
    Chunk,
    ChunkPlacement,
    DerivationLink,
    DerivedArtifact,
    ExtractedText,
    Generator,
)
from retrellysrag.model.ids import artifact_id as make_artifact_id
from retrellysrag.model.ids import chunk_id as make_chunk_id
from retrellysrag.model.ids import sha256_hex, source_id, source_version_id
from retrellysrag.storage import KeywordFields, KeywordIndex, VectorIndex, VectorRow
from retrellysrag.storage.artifacts import INDEX_ID_BASE, ArtifactRepo, input_fingerprint
from retrellysrag.storage.chunks import ChunkRepo, line_count_of
from retrellysrag.storage.corpus import (
    SqliteCorpusStore,
    WriteTxn,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.embeddings import INDEXABLE_ARTIFACT_KINDS as STORAGE_INDEXABLE
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.keyword import (
    REBUILD_STATE_KEY,
    KeywordOptions,
    SqliteKeywordIndex,
    create_rebuild_tables,
)
from retrellysrag.tiers import (
    AddedChunk,
    IndexDelta,
    IndexingContext,
    build_index_text,
    index_changes,
    index_text_sha256,
)
from retrellysrag.tiers.indexing import (
    EAGER_JOBS,
    INDEXABLE_ARTIFACT_KINDS,
    artifact_index_text,
    keyword_fields,
)
from tests.support import repo_parse
from tests.support.maint_fixtures import NOW, make_env

FP = "a" * 64
FP2 = "b" * 64
DIM = 8
FINGERPRINT_JSON = '{"model": "test-embedder", "dim": 8}'
GEN_FP = "g" * 64
WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)
COUNT_KEYS = {
    "keyword_added",
    "keyword_removed",
    "vectors_orphaned",
    "artifacts_indexed",
    "artifacts_removed",
    "wanting_vector",
    "keyword_replaced",  # FB-13a: rows replaced for `changed` (TIR-025)
    "reembed",  # FB-13a: ids listed in `reembed` (TIR-063)
}
TRANSACTION_WORDS = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "END")
_serial = itertools.count(1)


# --- environment ---------------------------------------------------------------------------------


@dataclass
class Env:
    cfg: ConfigService
    store: SqliteCorpusStore
    keyword: SqliteKeywordIndex
    vectors: SqliteVectorIndex

    def ctx(
        self,
        *,
        lexical: bool = True,
        dense: bool = True,
        fingerprint: str | None = FP,
        eager: frozenset[str] = frozenset(),
    ) -> IndexingContext:
        return IndexingContext(
            keyword=self.keyword,
            vectors=self.vectors,
            lexical=lexical,
            dense=dense,
            embed_fingerprint=fingerprint,
            eager=eager,
        )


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
        yield Env(cfg, store, SqliteKeywordIndex(), SqliteVectorIndex(store, cfg, record.path))
    finally:
        store.close()


@contextmanager
def write(store: SqliteCorpusStore, reason: str | None = "document") -> Iterator[WriteTxn]:
    """A write transaction that raises the epoch with `reason` once its body returns."""
    with store.write(name="test.indexing") as txn:
        yield txn
        if reason is not None:
            store.bump_epoch(txn, reason)


# --- seeding (inside the caller's transaction) ---------------------------------------------------


@dataclass(frozen=True)
class Piece:
    text: str
    heading: tuple[str, ...] = ()
    header: str | None = None


@dataclass(frozen=True)
class Doc:
    source_id: str
    version_id: str
    chunk_ids: list[str]
    seqs: list[int]
    spans: list[tuple[int, int]]


def sha(text: str) -> str:
    return sha256_hex(text.encode("utf-8"))


def seed_doc(txn: WriteTxn, pieces: Sequence[Piece]) -> Doc:
    """A source, one current searchable version with extracted text, and one chunk per piece
    placed at its span of that text; the chunks' `indexed` flags are refreshed (DAT-012)."""
    n = next(_serial)
    uri = f"file:doc-{n}"
    sid = source_id("uid", uri)
    full = "\n".join(p.text for p in pieces)
    svid = source_version_id(sid, sha(f"{uri}#{full}"))
    txn.execute(
        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, current_version_id,"
        " first_seen_at) VALUES (?, ?, 'file', 'active', ?, ?)",
        (sid, uri, svid, NOW),
    )
    txn.execute(
        "INSERT INTO source_versions (source_version_id, source_id, content_sha256, size_bytes,"
        " status, ingest_state, ingested_at, original_state, searchable)"
        " VALUES (?, ?, ?, 1, 'current', 'recorded', ?, 'not_stored', 1)",
        (svid, sid, sha(full), NOW),
    )
    repo = ChunkRepo(txn)
    repo.put_text(ExtractedText(svid, full, sha(full), len(full), line_count_of(full)))
    chunk_ids: list[str] = []
    seqs: list[int] = []
    spans: list[tuple[int, int]] = []
    placements: list[ChunkPlacement] = []
    start = 0
    for ordinal, piece in enumerate(pieces):
        cid = make_chunk_id(sid, sha(piece.text), piece.heading, "1", ordinal)
        chunk = Chunk(
            chunk_id=cid,
            source_id=sid,
            text=piece.text,
            text_sha256=sha(piece.text),
            heading_path=piece.heading,
            occurrence=ordinal,
            block_type="paragraph",
            index_header=piece.header,
            chunker_name="test",
            chunker_version="1",
        )
        seqs.append(repo.upsert_chunk(chunk))
        end = start + len(piece.text)
        placements.append(
            ChunkPlacement(
                chunk_id=cid,
                source_version_id=svid,
                ordinal=ordinal,
                char_start=start,
                char_end=end,
                line_start=ordinal + 1,
                line_end=ordinal + 1,
                page_start=None,
                page_end=None,
                page_label=None,
                table_id=None,
                figure_id=None,
                cell_range=None,
                symbol_path=None,
                byte_start=None,
                byte_end=None,
                native=None,
                parent_chunk_id=None,
                prev_chunk_id=None,
                next_chunk_id=None,
            )
        )
        chunk_ids.append(cid)
        spans.append((start, end))
        start = end + 1
    repo.put_placements(placements)
    repo.refresh_indexed(seqs)
    return Doc(sid, svid, chunk_ids, seqs, spans)


def make_artifact(
    txn: WriteTxn,
    kind: str,
    chunk_ids: Sequence[str],
    text: str,
    *,
    item_key: str | None = None,
    generated_at: str = NOW,
) -> str:
    """A `valid` artifact with a `support` link to each chunk, stored by `ArtifactRepo`."""
    hashes = {
        cid: str(txn.query("SELECT text_sha256 FROM chunks WHERE chunk_id = ?", (cid,))[0][0])
        for cid in chunk_ids
    }
    aid = make_artifact_id(kind, set(chunk_ids), GEN_FP, item_key)
    links = tuple(
        DerivationLink(
            artifact_id=aid,
            input_kind="chunk",
            input_id=cid,
            input_hash=hashes[cid],
            role="support",
            support_start=None,
            support_end=None,
        )
        for cid in chunk_ids
    )
    uid = str(txn.query("SELECT value FROM corpus_meta WHERE key = 'corpus_uid'")[0][0])
    artifact = DerivedArtifact(
        artifact_id=aid,
        corpus_uid=uid,
        kind=kind,  # type: ignore[arg-type]
        text=text,
        text_sha256=sha(text),
        generator=Generator(
            generator_kind="algorithm",
            provider=None,
            model=None,
            model_version=None,
            prompt_sha256=None,
            parameters={},
            code_version="1",
            generator_fingerprint=GEN_FP,
        ),
        input_fingerprint=input_fingerprint(links, GEN_FP),
        status="valid",
        generated_at=generated_at,
        invalidated_at=None,
        invalid_reason=None,
    )
    ArtifactRepo(txn).create(artifact, links, item_key=item_key)
    return aid


def make_space(env: Env) -> None:
    with write(env.store, "space") as txn:
        env.vectors.ensure_space(txn, FP, DIM, FINGERPRINT_JSON)


def add_vectors(env: Env, index_ids: Sequence[int], fingerprint: str = FP) -> None:
    rows = [
        VectorRow(
            i, np.ones(DIM, dtype="<f4").tobytes(), hashlib.sha256(b"%d" % i).hexdigest(), False
        )
        for i in index_ids
    ]
    with write(env.store, "embeddings") as txn:
        env.vectors.add(txn, fingerprint, rows)


def live_vector_ids(env: Env, fingerprint: str = FP) -> set[int]:
    with env.store.read() as txn:
        return {
            int(r[0])
            for r in txn.query(
                "SELECT chunk_seq FROM embeddings WHERE model_fingerprint = ?"
                " AND orphaned_at IS NULL",
                (fingerprint,),
            )
        }


def rowids(store: SqliteCorpusStore, table: str = "chunk_fts") -> set[int]:
    with store.read() as txn:
        return {int(r[0]) for r in txn.query(f"SELECT id FROM {table}_docsize")}


def matches(store: SqliteCorpusStore, expression: str, table: str = "chunk_fts") -> set[int]:
    with store.read() as txn:
        return {
            int(r[0])
            for r in txn.query(f"SELECT rowid FROM {table} WHERE {table} MATCH ?", (expression,))
        }


def search(env: Env, expression: str) -> list[int]:
    with env.store.read() as txn:
        return [i for i, _ in env.keyword.search(txn, expression, weights=WEIGHTS, limit=50)]


def embedding_rows(store: SqliteCorpusStore) -> list[tuple]:
    with store.read() as txn:
        return txn.query(
            "SELECT embedding_id, model_fingerprint, chunk_seq, orphaned_at FROM embeddings"
            " ORDER BY embedding_id"
        )


def added(doc: Doc, *indexes: int) -> list[AddedChunk]:
    picked = indexes or tuple(range(len(doc.chunk_ids)))
    return [AddedChunk(doc.chunk_ids[i], None) for i in picked]


def source_ast() -> ast.Module:
    return repo_parse.parsed(Path(indexing_module.__file__))


# --- recording fakes -----------------------------------------------------------------------------


def _stubs(protocol: type) -> dict[str, object]:
    """A method per public protocol member that fails the test when called."""

    def unexpected(name: str):  # type: ignore[no-untyped-def]
        def method(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise AssertionError(f"index_changes called {name}")

        return method

    return {
        name: unexpected(name)
        for name in dir(protocol)
        if not name.startswith("_") and callable(getattr(protocol, name))
    }


class RecordingKeyword(type("_KeywordStubs", (), _stubs(KeywordIndex))):  # type: ignore[misc]
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def add(self, txn, index_id, fields, *, table="live"):  # type: ignore[no-untyped-def]
        self.calls.append(("add", index_id, fields, table))

    def remove(self, txn, index_ids, *, table="live"):  # type: ignore[no-untyped-def]
        self.calls.append(("remove", sorted(index_ids), table))


class RecordingVectors(type("_VectorStubs", (), _stubs(VectorIndex))):  # type: ignore[misc]
    def __init__(self, have: dict[str, set[int]] | None = None) -> None:
        self.calls: list[tuple] = []
        self.have = have or {}

    def get_vectors(self, txn, fingerprint, index_ids):  # type: ignore[no-untyped-def]
        ids = list(index_ids)
        self.calls.append(("get_vectors", fingerprint, sorted(ids)))
        return {i: b"" for i in ids if i in self.have.get(fingerprint, set())}

    def orphan(self, txn, index_ids):  # type: ignore[no-untyped-def]
        ids = sorted(index_ids)
        self.calls.append(("orphan", ids))
        return len(ids)


def fake_ctx(
    keyword: RecordingKeyword,
    vectors: RecordingVectors,
    *,
    lexical: bool = True,
    dense: bool = True,
    fingerprint: str | None = FP,
    eager: frozenset[str] = frozenset(),
) -> IndexingContext:
    return IndexingContext(
        keyword=keyword,
        vectors=vectors,
        lexical=lexical,
        dense=dense,
        embed_fingerprint=fingerprint,
        eager=eager,
    )


# --- TIR-025 -------------------------------------------------------------------------------------


class RefusingTxn(WriteTxn):
    """A write transaction proxy whose statements refuse transaction control."""

    def __init__(self, inner: WriteTxn) -> None:  # no super().__init__: everything delegates
        self._inner = inner

    @staticmethod
    def _check(sql: str) -> None:
        if sql.lstrip().upper().startswith(TRANSACTION_WORDS):
            raise AssertionError(f"transaction control issued: {sql}")

    def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        self._check(sql)
        return self._inner.execute(sql, params)

    def query(self, sql: str, params: Sequence[object] = ()) -> list[tuple]:
        self._check(sql)
        return self._inner.query(sql, params)


def _refuse_file(*args: object, **kwargs: object) -> None:
    raise AssertionError("index_changes touched a file")


def test_index_changes_no_model_file_or_transaction__TIR_025(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_space(env)
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("alpha one"), Piece("beta two"), Piece("gamma three")])
        index_changes(txn, env.ctx(), added(doc, 2), [], [], [])
    add_vectors(env, [doc.seqs[2]])
    assert rowids(env.store) == {doc.seqs[2]}

    conn = env.store._connection()
    seen: list[str] = []
    with write(env.store) as txn:
        assert conn.in_transaction
        conn.set_trace_callback(seen.append)
        try:
            with monkeypatch.context() as m:
                for target, name in (
                    (builtins, "open"),
                    (io, "open"),
                    (os, "open"),
                    (pathlib.Path, "open"),
                    (pathlib.Path, "read_bytes"),
                    (pathlib.Path, "read_text"),
                ):
                    m.setattr(target, name, _refuse_file)
                delta = index_changes(txn, env.ctx(), added(doc, 0, 1), [doc.chunk_ids[2]], [], [])
        finally:
            conn.set_trace_callback(None)
        assert conn.in_transaction
    assert seen, "the trace callback recorded the call's statements"
    control = [s for s in seen if s.lstrip().upper().startswith(TRANSACTION_WORDS)]
    assert control == []
    assert rowids(env.store) == {doc.seqs[0], doc.seqs[1]}
    assert live_vector_ids(env) == set()
    assert isinstance(delta, IndexDelta)
    assert set(delta.counts) == COUNT_KEYS
    assert delta.counts["keyword_added"] == 2
    assert delta.counts["keyword_removed"] == 1
    assert delta.counts["vectors_orphaned"] == 1
    assert delta.counts["wanting_vector"] == 2

    # A proxy whose statements refuse transaction control: the call still succeeds.
    with write(env.store) as txn:
        index_changes(RefusingTxn(txn), env.ctx(), added(doc, 2), [doc.chunk_ids[1]], [], [])
    assert rowids(env.store) == {doc.seqs[0], doc.seqs[2]}

    banned_roots = {"socket", "urllib", "httpx", "subprocess"}
    banned_packages = {"retrellysrag.models", "retrellysrag.ingest"}
    for node in ast.walk(source_ast()):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            names = [base] + [f"{base}.{alias.name}" for alias in node.names]
        for name in names:
            assert name.split(".")[0] not in banned_roots, name
            assert not any(name == p or name.startswith(p + ".") for p in banned_packages), name


def test_index_changes_inside_caller_transaction__TIR_025(env: Env) -> None:
    make_space(env)
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("delta one"), Piece("epsilon two"), Piece("zeta three")])
        index_changes(txn, env.ctx(), added(doc, 2), [], [], [])
    add_vectors(env, [doc.seqs[2]])
    fts_before = rowids(env.store)
    vectors_before = embedding_rows(env.store)
    epoch_before = env.store.epoch().epoch

    class CallerFailure(Exception):
        pass

    # A failure of the caller after the call: the work belongs to the caller's transaction.
    with pytest.raises(CallerFailure), write(env.store) as txn:
        index_changes(txn, env.ctx(), added(doc, 0, 1), [doc.chunk_ids[2]], [], [])
        raise CallerFailure
    assert rowids(env.store) == fts_before
    assert embedding_rows(env.store) == vectors_before

    # The call raises no epoch; a caller that commits without one is rolled back.
    with (
        pytest.raises(RuntimeError, match="visible change without epoch raise"),
        env.store.write(name="test.no_epoch") as txn,
    ):
        inside = env.store.epoch(txn).epoch
        index_changes(txn, env.ctx(), added(doc, 0, 1), [doc.chunk_ids[2]], [], [])
        assert env.store.epoch(txn).epoch == inside
        assert txn.epoch is None
    assert rowids(env.store) == fts_before
    assert embedding_rows(env.store) == vectors_before
    assert env.store.epoch().epoch == epoch_before

    # With the caller's own raise it commits, the epoch one higher.
    with env.store.write(name="test.with_epoch") as txn:
        index_changes(txn, env.ctx(), added(doc, 0, 1), [doc.chunk_ids[2]], [], [])
        env.store.bump_epoch(txn, "document")
    assert env.store.epoch().epoch == epoch_before + 1
    assert rowids(env.store) == {doc.seqs[0], doc.seqs[1]}
    assert live_vector_ids(env) == set()


def test_lexical_off_removes_but_adds_nothing__TIR_025(env: Env) -> None:
    keyword, vectors = RecordingKeyword(), RecordingVectors()
    assert isinstance(keyword, KeywordIndex)
    assert isinstance(vectors, VectorIndex)
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("eta"), Piece("theta"), Piece("iota")])
        table = make_artifact(txn, "table_summary", [doc.chunk_ids[0]], "a summary")
        gone = make_artifact(txn, "figure_description", [doc.chunk_ids[1]], "a figure")
        table_id = ArtifactRepo(txn).index_id(table)
        gone_id = ArtifactRepo(txn).index_id(gone)
        delta = index_changes(
            txn,
            fake_ctx(keyword, vectors, lexical=False, dense=False),
            added(doc, 0, 1),
            [doc.chunk_ids[2]],
            [table],
            [gone],
        )
    # No add while `index.lexical` is off; the removes always run, so no row outlives its entry.
    assert [c[0] for c in keyword.calls] == ["remove"]
    assert keyword.calls[0][1] == sorted([doc.seqs[2], gone_id])
    assert keyword.calls[0][2] == "live"
    assert ("orphan", sorted([doc.seqs[2], gone_id])) in vectors.calls
    assert not any(c[0] == "get_vectors" for c in vectors.calls)
    assert delta.wanting_vector == ()
    assert delta.jobs == ()
    assert dict(delta.counts) == {
        "keyword_added": 0,
        "keyword_removed": 2,
        "vectors_orphaned": 2,
        "artifacts_indexed": 1,
        "artifacts_removed": 1,
        "wanting_vector": 0,
        "keyword_replaced": 0,
        "reembed": 0,
    }
    assert table_id not in {c[1] for c in keyword.calls if c[0] == "add"}


def test_unknown_ids_raise_lookup_error__TIR_025(env: Env) -> None:
    keyword, vectors = RecordingKeyword(), RecordingVectors()
    ctx = fake_ctx(keyword, vectors)
    with write(env.store, None) as txn:
        with pytest.raises(LookupError):
            index_changes(txn, ctx, [AddedChunk("ch_unknown", None)], [], [], [])
        with pytest.raises(LookupError):
            index_changes(txn, ctx, [], ["ch_unknown"], [], [])
        with pytest.raises(LookupError):
            index_changes(txn, ctx, [], [], ["ar_unknown"], [])
        with pytest.raises(LookupError):
            index_changes(txn, ctx, [], [], [], ["ar_unknown"])
    assert keyword.calls == []


# --- TIR-026 -------------------------------------------------------------------------------------


def test_delta_jobs_embed_and_eager_only__TIR_026(env: Env) -> None:
    make_space(env)
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("kappa"), Piece("lambda")])
        summary = make_artifact(txn, "table_summary", [doc.chunk_ids[0]], "mu summary")
        summary_id = ArtifactRepo(txn).index_id(summary)
    two = added(doc)

    def run(ctx: IndexingContext, chunks: Sequence[AddedChunk] = two, **kw: object) -> IndexDelta:
        with write(env.store) as txn:
            return index_changes(
                txn,
                ctx,
                chunks,
                list(kw.get("removed", [])),  # type: ignore[call-overload]
                list(kw.get("artifacts", [])),  # type: ignore[call-overload]
                [],
            )

    # Dense on with a fingerprint and two new chunks.
    delta = run(env.ctx())
    assert delta.jobs == ("embed",)
    assert delta.wanting_vector == tuple(doc.seqs)
    assert delta.counts["wanting_vector"] == 2

    # Dense off: no `embed`, nothing wanting.
    delta = run(env.ctx(dense=False))
    assert delta.jobs == ()
    assert delta.wanting_vector == ()

    # No embedder assigned yet: every added id wants one, chunks and an indexable artifact.
    delta = run(env.ctx(fingerprint=None), artifacts=[summary])
    assert delta.jobs == ("embed",)
    assert delta.wanting_vector == (*doc.seqs, summary_id)

    # Every added chunk already has a non-orphan vector for the fingerprint: no `embed`.
    add_vectors(env, doc.seqs)
    delta = run(env.ctx())
    assert delta.jobs == ()
    assert delta.wanting_vector == ()

    # A vector only under another fingerprint still wants one.
    delta = run(env.ctx(fingerprint=FP2))
    assert delta.jobs == ("embed",)
    assert delta.wanting_vector == tuple(doc.seqs)

    # An orphaned vector is no vector.
    with write(env.store, "embeddings") as txn:
        env.vectors.orphan(txn, [doc.seqs[1]])
    delta = run(env.ctx())
    assert delta.jobs == ("embed",)
    assert delta.wanting_vector == (doc.seqs[1],)

    # An eager switch adds its job after `embed`; the same switch lazy adds nothing.
    delta = run(env.ctx(eager=frozenset({"graph.entities"})))
    assert delta.jobs == ("embed", "graph_update")
    delta = run(env.ctx(eager=frozenset()))
    assert delta.jobs == ("embed",)
    add_vectors(env, [doc.seqs[1]])
    delta = run(env.ctx(eager=frozenset({"graph.entities"})))
    assert delta.jobs == ("graph_update",)

    # Several eager switches name their jobs in the order of EAGER_JOBS; a switch with no entry
    # names nothing.
    every = frozenset({"graph.llm_extraction", "graph.entities", "enrich.context_prefix"})
    delta = run(env.ctx(eager=every | {"index.dense"}))
    assert delta.jobs == ("prefix", "graph_update", "extract")
    assert EAGER_JOBS == {
        "enrich.context_prefix": "prefix",
        "graph.entities": "graph_update",
        "graph.llm_extraction": "extract",
    }

    # No added chunk: no eager job, even with an artifact added or a chunk removed.
    delta = run(env.ctx(eager=every), [], artifacts=[summary])
    assert delta.jobs == ("embed",)  # the artifact still wants a vector
    delta = run(env.ctx(eager=every, dense=False), [], removed=[doc.chunk_ids[0]])
    assert delta.jobs == ()


def test_wanting_is_what_the_vector_index_lacks__TIR_026(env: Env) -> None:
    keyword = RecordingKeyword()
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("nu"), Piece("xi"), Piece("omicron")])
        vectors = RecordingVectors({FP: {doc.seqs[1]}, FP2: {doc.seqs[0]}})
        delta = index_changes(
            txn, fake_ctx(keyword, vectors), list(reversed(added(doc))), [], [], []
        )
    # The corpus database holds no embedding at all: the answer can only come from the vector
    # index the context names. A vector of another fingerprint (FP2) does not count.
    assert embedding_rows(env.store) == []
    assert delta.wanting_vector == (doc.seqs[0], doc.seqs[2])  # id order, FP2's vector ignored
    assert delta.jobs == ("embed",)


# --- STO-283 -------------------------------------------------------------------------------------


def plant_rebuild_row(store: SqliteCorpusStore) -> None:
    value = {
        "chunk_seq_bound": 10,
        "artifact_seq_bound": 0,
        "options": {"split_identifiers": True, "trigram": False, "lexical": True},
        "covered_upto": 4,
    }
    with write(store, None) as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=True, trigram=False))
        txn.execute(
            "INSERT OR REPLACE INTO corpus_meta (key, value) VALUES (?, ?)",
            (REBUILD_STATE_KEY, json.dumps(value)),
        )


def test_dual_writes_while_keyword_rebuild_runs__STO_283(env: Env) -> None:
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece(f"word{n} chunk") for n in range(1, 13)])
        assert doc.seqs == list(range(1, 13))
        index_changes(txn, env.ctx(dense=False), added(doc, 1), [], [], [])  # chunk 2, live
    by_seq = dict(zip(doc.seqs, doc.chunk_ids, strict=True))

    plant_rebuild_row(env.store)
    with write(env.store, None) as txn:  # chunk 2's row as a unit would have written it
        env.keyword.add(txn, 2, KeywordFields("", "", "", "word2 chunk"), table="rebuild")
    assert rowids(env.store, "chunk_fts_new") == {2}

    def first_call(txn: WriteTxn) -> None:
        index_changes(
            txn,
            env.ctx(dense=False),
            [AddedChunk(by_seq[s], None) for s in (3, 12, 7)],
            [by_seq[2]],
            [],
            [],
        )

    epoch = env.store.epoch().epoch
    with write(env.store) as txn:
        first_call(txn)
    assert env.store.epoch().epoch == epoch + 1
    assert rowids(env.store, "chunk_fts_new") == {3, 12}  # 7 is between: left to the units
    assert rowids(env.store) == {3, 7, 12}

    # A changed prefix of chunk 3 replaces its row in the new tables too.
    with write(env.store) as txn:
        make_artifact(txn, "context_prefix", [by_seq[3]], "zebraprefix context")
        index_changes(txn, env.ctx(dense=False), [AddedChunk(by_seq[3], None)], [], [], [])
    assert rowids(env.store, "chunk_fts_new") == {3, 12}
    assert matches(env.store, "prefix : zebraprefix", "chunk_fts_new") == {3}
    assert matches(env.store, "prefix : zebraprefix") == {3}

    # With the row deleted, the same calls leave the new tables untouched.
    with write(env.store, None) as txn:
        txn.execute("DELETE FROM corpus_meta WHERE key = ?", (REBUILD_STATE_KEY,))
    with write(env.store) as txn:
        index_changes(txn, env.ctx(dense=False), [AddedChunk(by_seq[2], None)], [], [], [])
        first_call(txn)
        # Generated earlier than the zebra prefix, so it wins whatever the artifact ids are
        # (the earliest `generated_at` first, then the lowest `artifact_id`, TIR-027).
        make_artifact(
            txn,
            "context_prefix",
            [by_seq[3]],
            "yakprefix context",
            item_key="2",
            generated_at="2026-11-20T09:00:00.000Z",
        )
        index_changes(txn, env.ctx(dense=False), [AddedChunk(by_seq[3], None)], [], [], [])
    assert rowids(env.store, "chunk_fts_new") == {3, 12}
    assert matches(env.store, "prefix : yakprefix", "chunk_fts_new") == set()
    assert matches(env.store, "prefix : yakprefix") == {3}

    # The dual writes are the index's own: this module reads no rebuild state.
    for node in ast.walk(source_ast()):
        if isinstance(node, ast.Name | ast.alias | ast.Attribute):
            name = getattr(node, "id", None) or getattr(node, "name", None)
            name = name or getattr(node, "attr", None)
            assert name != "rebuild_state"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "keyword_rebuild" not in node.value


# --- TIR-027 -------------------------------------------------------------------------------------


def test_index_text_lines_and_hash__TIR_027() -> None:
    assert build_index_text(["A", "B"], "hdr", "pfx", "body") == "A > B\nhdr\npfx\n\nbody"
    assert build_index_text([], "hdr", None, "body") == "hdr\n\nbody"  # a code chunk
    assert build_index_text([], None, None, "body") == "body"
    assert build_index_text([], "", "", "body") == "body"
    assert build_index_text(["A"], None, "pfx", "body") == "A\npfx\n\nbody"
    text = build_index_text(["Größe", "Δ"], "ヘッダ", None, "naïve café")
    assert index_text_sha256(text) == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert index_text_sha256(text) != hashlib.sha256(text.encode("utf-16")).hexdigest()
    assert keyword_fields(["A", "B"], "hdr", "pfx", "body") == KeywordFields(
        heading="A > B", header="hdr", prefix="pfx", body="body"
    )
    assert keyword_fields([], None, None, "body") == KeywordFields("", "", "", "body")


# --- TIR-029 -------------------------------------------------------------------------------------


def test_table_summary_indexed_under_artifact_id__TIR_029(env: Env) -> None:
    make_space(env)
    assert frozenset({"table_summary", "figure_description"}) == INDEXABLE_ARTIFACT_KINDS
    assert frozenset(STORAGE_INDEXABLE) == INDEXABLE_ARTIFACT_KINDS
    with write(env.store) as txn:
        doc = seed_doc(
            txn, [Piece("intro text", ("Report", "Q3")), Piece("| a | b |", ("Report", "Q3"))]
        )
        summary = make_artifact(txn, "table_summary", [doc.chunk_ids[1]], "quokka totals rise")
        prefix = make_artifact(txn, "context_prefix", [doc.chunk_ids[0]], "walrus prefix")
        repo = ArtifactRepo(txn)
        summary_id = repo.index_id(summary)
        prefix_id = repo.index_id(prefix)
        delta = index_changes(txn, env.ctx(), added(doc), [], [summary, prefix], [])
    assert summary_id == INDEX_ID_BASE + (summary_id - INDEX_ID_BASE)
    assert summary_id - INDEX_ID_BASE >= 1
    assert search(env, "quokka") == [summary_id]
    assert matches(env.store, "heading : report") == {*doc.seqs, summary_id}
    assert matches(env.store, "body : quokka") == {summary_id}
    assert prefix_id not in rowids(env.store)  # a context prefix is skipped
    assert artifact_index_text(("Report", "Q3"), "quokka totals rise") == (
        "Report > Q3\n\nquokka totals rise"
    )
    assert artifact_index_text((), "quokka totals rise") == "quokka totals rise"
    assert summary_id in delta.wanting_vector
    assert prefix_id not in delta.wanting_vector
    assert delta.counts["artifacts_indexed"] == 1

    add_vectors(env, [summary_id])
    with write(env.store) as txn:
        removal = index_changes(txn, env.ctx(), [], [], [], [summary, prefix])
    assert summary_id not in rowids(env.store)
    assert search(env, "quokka") == []
    assert summary_id not in live_vector_ids(env)
    assert removal.counts["artifacts_removed"] == 1
    assert removal.counts["vectors_orphaned"] == 1
    assert removal.counts["keyword_removed"] == 1


# --- MST-011 -------------------------------------------------------------------------------------


def test_one_chunk_universe__MST_011(env: Env) -> None:
    make_space(env)
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("pi rho", ("H",)), Piece("sigma tau", ("H",))])
        summary = make_artifact(txn, "table_summary", [doc.chunk_ids[1]], "upsilon summary")
        delta = index_changes(txn, env.ctx(), added(doc), [], [summary], [])
    ids = rowids(env.store) | set(delta.wanting_vector)
    assert len(ids) == 3
    resolved: dict[str, set[str]] = {"chunk": set(), "artifact": set()}
    with env.store.read() as txn:
        repo = ArtifactRepo(txn)
        for index_id in ids:
            kind, name = repo.resolve_index_id(index_id)
            resolved[kind].add(name)
        stored_chunks = {r[0] for r in txn.query("SELECT chunk_id FROM chunks")}
        stored_artifacts = {r[0] for r in txn.query("SELECT artifact_id FROM derived_artifacts")}
        placed = {p.chunk_id for p in ChunkRepo(txn).placements(doc.version_id)}
    assert resolved["chunk"] <= stored_chunks
    assert resolved["artifact"] <= stored_artifacts
    assert resolved["chunk"] == placed
    assert resolved["artifact"] == {summary}


# --- MST-064 -------------------------------------------------------------------------------------


def test_index_text_never_quoted__MST_064(env: Env) -> None:
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("the plain chunk body", ("Guide", "Setup"), "hdrword line")])
        make_artifact(txn, "context_prefix", doc.chunk_ids, "prefword context")
        index_changes(
            txn, env.ctx(dense=False), [AddedChunk(doc.chunk_ids[0], "hdrword line")], [], [], []
        )
    with env.store.read() as txn:
        repo = ChunkRepo(txn)
        chunk = repo.get_chunk(doc.chunk_ids[0])
        text = repo.get_text(doc.version_id)
    assert chunk is not None and text is not None
    start, end = doc.spans[0]
    assert chunk.text == text.text[start:end] == "the plain chunk body"  # DAT-010
    index_text = build_index_text(
        chunk.heading_path, "hdrword line", "prefword context", chunk.text
    )
    assert index_text == "Guide > Setup\nhdrword line\nprefword context\n\nthe plain chunk body"
    assert chunk.text != index_text
    assert search(env, "prefword") == [doc.seqs[0]]  # the prefix is indexed
    assert search(env, "hdrword") == [doc.seqs[0]]  # the header is indexed
    assert search(env, "setup") == [doc.seqs[0]]  # the heading path is indexed


def test_sqlite_error_from_an_index_propagates__TIR_025(env: Env) -> None:
    """No error is caught: the caller's transaction rolls back (plan, error boundary)."""

    class FailingKeyword(RecordingKeyword):
        def add(self, txn, index_id, fields, *, table="live"):  # type: ignore[no-untyped-def]
            raise sqlite3.OperationalError("disk I/O error")

    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("phi")])
    with pytest.raises(sqlite3.OperationalError), write(env.store) as txn:
        index_changes(txn, fake_ctx(FailingKeyword(), RecordingVectors()), added(doc), [], [], [])


# --- FB-13a: `changed` (TIR-025, TIR-026, TIR-063, STO-093, STO-283; review R9-F1) ----------------


def test_changed_chunk_row_replaced_and_listed_for_reembed__TIR_025__TIR_063(env: Env) -> None:
    """A kept chunk whose index header changed: its keyword row is rebuilt from the new index
    text in the caller's transaction, and with dense on it is listed in `reembed` and `embed` is
    named, its vector not orphaned (the old vector serves until the job replaces it, STO-109)."""
    make_space(env)
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("omega body", header="oldheaderword"), Piece("other body")])
        first = [AddedChunk(doc.chunk_ids[0], "oldheaderword"), AddedChunk(doc.chunk_ids[1], None)]
        index_changes(txn, env.ctx(), first, [], [], [])
    add_vectors(env, doc.seqs)
    vectors_before = embedding_rows(env.store)
    kept = doc.chunk_ids[0]

    with write(env.store) as txn:
        assert ChunkRepo(txn).set_index_header(kept, "newheaderword")
        delta = index_changes(
            txn, env.ctx(), [], [], [], [], changed=[AddedChunk(kept, "newheaderword")]
        )
        hits = env.keyword.search(txn, "newheaderword", weights=WEIGHTS, limit=5)
        assert [i for i, _ in hits] == [doc.seqs[0]]  # in the transaction already
    assert search(env, "newheaderword") == [doc.seqs[0]]
    assert search(env, "oldheaderword") == []
    assert search(env, "omega") == [doc.seqs[0]]  # the rest of the row is kept
    assert matches(env.store, "header : newheaderword") == {doc.seqs[0]}
    assert delta.reembed == (doc.seqs[0],)
    assert delta.wanting_vector == ()
    assert delta.jobs == ("embed",)  # named for the re-embed list alone (TIR-026)
    assert delta.counts["keyword_replaced"] == 1 and delta.counts["reembed"] == 1
    assert delta.counts["keyword_added"] == 0 and delta.counts["keyword_removed"] == 0
    assert embedding_rows(env.store) == vectors_before  # not orphaned, not replaced

    # Dense off: the row is replaced, nothing listed, nothing named.
    with write(env.store) as txn:
        ChunkRepo(txn).set_index_header(kept, "thirdheaderword")
        delta = index_changes(
            txn, env.ctx(dense=False), [], [], [], [], changed=[AddedChunk(kept, "thirdheaderword")]
        )
    assert (delta.reembed, delta.jobs) == ((), ())
    assert search(env, "thirdheaderword") == [doc.seqs[0]]
    assert search(env, "newheaderword") == []


def test_changed_goes_through_remove_then_add__TIR_025(env: Env) -> None:
    """`changed` replaces a row through `KeywordIndex.remove` then `add`; a chunk that is not
    indexed, or that is also added or removed in the call, is not replaced or listed again; an
    unknown id is a `LookupError` before any write; eager switches name nothing for it."""
    keyword, vectors = RecordingKeyword(), RecordingVectors()
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece("rho", header="h1"), Piece("sigma"), Piece("tau")])
        txn.execute("UPDATE chunks SET indexed = 0 WHERE chunk_seq = ?", (doc.seqs[2],))
        every = frozenset(EAGER_JOBS)
        delta = index_changes(
            txn,
            fake_ctx(keyword, vectors, eager=every),
            [],
            [],
            [],
            [],
            changed=[
                AddedChunk(doc.chunk_ids[0], "h2"),
                AddedChunk(doc.chunk_ids[0], "h2"),  # named twice: replaced once
                AddedChunk(doc.chunk_ids[2], "h3"),  # not indexed: skipped
            ],
        )
        fields = keyword_fields((), "h2", None, "rho")
        assert keyword.calls == [
            ("remove", [doc.seqs[0]], "live"),
            ("add", doc.seqs[0], fields, "live"),
        ]
        assert delta.reembed == (doc.seqs[0],)
        assert delta.jobs == ("embed",)  # no eager job: nothing was added
        assert not any(c[0] == "orphan" and c[1] for c in vectors.calls)

        # Also added or removed in the same call: the add or the remove stands alone.
        keyword.calls.clear()
        delta = index_changes(
            txn,
            fake_ctx(keyword, vectors),
            [AddedChunk(doc.chunk_ids[1], None)],
            [doc.chunk_ids[0]],
            [],
            [],
            changed=[AddedChunk(doc.chunk_ids[0], "h2"), AddedChunk(doc.chunk_ids[1], None)],
        )
        assert [c[0] for c in keyword.calls] == ["add", "remove"]
        assert delta.reembed == ()

        # Lexical off: the old row is removed (so no row with the old header outlives the
        # change, TIR-063, STO-093) and nothing is added; still listed with dense on.
        keyword.calls.clear()
        delta = index_changes(
            txn,
            fake_ctx(keyword, vectors, lexical=False),
            [],
            [],
            [],
            [],
            changed=[AddedChunk(doc.chunk_ids[0], "h4")],
        )
        assert [c[0] for c in keyword.calls] == ["remove"]
        assert delta.reembed == (doc.seqs[0],) and delta.jobs == ("embed",)

        keyword.calls.clear()
        with pytest.raises(LookupError):
            index_changes(
                txn,
                fake_ctx(keyword, vectors),
                [AddedChunk(doc.chunk_ids[1], None)],
                [],
                [],
                [],
                changed=[AddedChunk("ch_unknown", None)],
            )
        assert keyword.calls == []


def test_changed_follows_a_running_keyword_rebuild__STO_283(env: Env) -> None:
    """The replacement goes through `remove` and `add`, so a rebuild's new tables follow it for
    an id the rebuild has covered, and are left alone for one it has not reached."""
    with write(env.store) as txn:
        doc = seed_doc(txn, [Piece(f"word{n} chunk", header="oldhdr") for n in range(1, 13)])
        index_changes(
            txn, env.ctx(dense=False), [AddedChunk(c, "oldhdr") for c in doc.chunk_ids], [], [], []
        )
    by_seq = dict(zip(doc.seqs, doc.chunk_ids, strict=True))
    plant_rebuild_row(env.store)  # covered up to 4, bound 10
    with write(env.store, None) as txn:  # chunk 3's row as a unit would have written it
        env.keyword.add(txn, 3, KeywordFields("", "oldhdr", "", "word3 chunk"), table="rebuild")
    with write(env.store) as txn:
        repo = ChunkRepo(txn)
        for seq in (3, 7):
            repo.set_index_header(by_seq[seq], "newhdr")
        index_changes(
            txn,
            env.ctx(dense=False),
            [],
            [],
            [],
            [],
            changed=[AddedChunk(by_seq[3], "newhdr"), AddedChunk(by_seq[7], "newhdr")],
        )
    assert matches(env.store, "header : newhdr") == {3, 7}
    assert matches(env.store, "header : newhdr", "chunk_fts_new") == {3}
    assert matches(env.store, "header : oldhdr", "chunk_fts_new") == set()
    assert rowids(env.store, "chunk_fts_new") == {3}  # 7 is left to the rebuild's units
