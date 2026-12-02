"""Embeddings in SQLite: spaces, vectors, orphans, reuse and coverage (M1 P1 Task 17).

STO-100 to STO-109, STO-151. Chunks and artifacts are seeded with the direct-SQL helpers of the
keyword tests, so this file uses no repository of Tasks 13 to 15. NumPy is used here only to
build and decode the expected bytes (the Global Constraints allow it in this module's tests).
"""

from __future__ import annotations

import hashlib
import inspect
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from retrellysrag.config.service import ConfigService
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import (
    LeaseLost,
    SqliteCorpusStore,
    WriteTxn,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.embeddings import INDEXABLE_ARTIFACT_KINDS, SqliteVectorIndex
from retrellysrag.storage.protocols import StoredVector, VectorIndex, VectorRow
from retrellysrag.storage.registry import SqliteRegistry
from tests.storage.test_keyword import seed_artifact, seed_version
from tests.support.maint_fixtures import NOW, Token, make_env

FP = "a" * 64
FP2 = "b" * 64
DIM = 8
FINGERPRINT_JSON = '{"model": "test-embedder", "dim": 8}'


@dataclass
class Env:
    registry: SqliteRegistry
    cfg: ConfigService
    record: CorpusRecord
    store: SqliteCorpusStore
    index: SqliteVectorIndex


@pytest.fixture(autouse=True)
def _no_verifier() -> Iterator[None]:
    set_lease_verifier(None)
    set_lease_lost_handler(None)
    yield
    set_lease_verifier(None)
    set_lease_lost_handler(None)


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    registry, cfg, record, store = make_env(data_home)
    yield Env(registry, cfg, record, store, SqliteVectorIndex(store, cfg, record.path))
    store.close()


@contextmanager
def write(store: SqliteCorpusStore, reason: str | None = "embeddings") -> Iterator[WriteTxn]:
    with store.write(name="test") as txn:
        yield txn
        if reason is not None:
            store.bump_epoch(txn, reason)


def f32(values: list[float] | np.ndarray) -> bytes:
    return np.asarray(values, dtype="<f4").tobytes()


def sha(label: object) -> str:
    return hashlib.sha256(str(label).encode()).hexdigest()


def vrow(index_id: int, values: list[float], *, label: object = None, truncated: bool = False):  # type: ignore[no-untyped-def]
    return VectorRow(index_id, f32(values), sha(index_id if label is None else label), truncated)


def basis(n: int) -> list[float]:
    values = [0.0] * DIM
    values[n % DIM] = 1.0
    return values


def make_space(env: Env, fingerprint: str = FP) -> None:
    with write(env.store, "space") as txn:
        env.index.ensure_space(txn, fingerprint, DIM, FINGERPRINT_JSON)


def raw_rows(store: SqliteCorpusStore, index_id: int) -> list[tuple]:
    """(embedding_id, model_fingerprint, vector, index_text_sha256, truncated, orphaned_at)."""
    with store.read() as txn:
        return txn.query(
            "SELECT embedding_id, model_fingerprint, vector, index_text_sha256, truncated,"
            " orphaned_at FROM embeddings WHERE chunk_seq = ? ORDER BY embedding_id",
            (index_id,),
        )


def count_rows(store: SqliteCorpusStore) -> int:
    with store.read() as txn:
        return int(txn.query("SELECT count(*) FROM embeddings")[0][0])


def max_embedding_id(store: SqliteCorpusStore) -> int:
    with store.read() as txn:
        return int(txn.query("SELECT COALESCE(MAX(embedding_id), 0) FROM embeddings")[0][0])


def set_dtype(cfg: ConfigService, value: str) -> None:
    cfg.write_user("data.vectors.db_dtype", value, actor="test")


# --- STO-100 -----------------------------------------------------------------------------------


def test_vectors_normalized_then_cast__STO_100(env: Env) -> None:
    make_space(env)
    seqs = seed_version(env.store, [f"t{n}" for n in range(7)])[1]
    a, big, nan, inf, zero, later, tiny = seqs
    rejected: list[int] = []
    rows = [
        vrow(a, [3, 4] + [0] * (DIM - 2)),
        vrow(big, [1e5] * DIM),  # float16 overflows on 1e5: normalizing first keeps it finite
        vrow(nan, [float("nan")] + [1.0] * (DIM - 1)),
        vrow(inf, [float("inf")] + [1.0] * (DIM - 1)),
        vrow(zero, [0.0] * DIM),
        # non-zero, though its float32 squares underflow to 0: its norm is not zero (D-051)
        vrow(tiny, [1e-30] * DIM),
    ]
    with write(env.store) as txn:
        ids = env.index.add(txn, FP, rows, rejected=rejected)
    assert len(ids) == 3
    assert rejected == [nan, inf, zero]
    for absent in (nan, inf, zero):
        assert raw_rows(env.store, absent) == []
    stored_a = raw_rows(env.store, a)[0][2]
    assert stored_a == np.array([0.6, 0.8] + [0] * (DIM - 2), dtype="<f2").tobytes()
    stored_big = np.frombuffer(raw_rows(env.store, big)[0][2], dtype="<f2")
    assert np.all(np.isfinite(stored_big))
    assert stored_big.tobytes() == np.full(DIM, 1 / np.sqrt(DIM), dtype="<f2").tobytes()
    assert raw_rows(env.store, tiny)[0][2] == stored_big.tobytes()

    # the space keeps its db_dtype for life: a later configured value changes nothing
    set_dtype(env.cfg, "float32")
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(later, [3, 4] + [0] * (DIM - 2))])
        assert env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON).db_dtype == "float16"
    assert len(raw_rows(env.store, later)[0][2]) == 2 * DIM

    # a corpus whose space is created while the configured value is float32 stores float32
    beta = env.registry.create_corpus("beta")
    store = SqliteCorpusStore.open(beta, "write", env.cfg)
    try:
        index = SqliteVectorIndex(store, env.cfg, beta.path)
        (b,) = seed_version(store, ["beta text"])[1]
        with write(store, "space") as txn:
            assert index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON).db_dtype == "float32"
        with write(store) as txn:
            index.add(txn, FP, [vrow(b, [3, 4] + [0] * (DIM - 2))])
        expected = np.array([3, 4] + [0] * (DIM - 2), dtype="<f4")
        expected = expected / np.linalg.norm(expected)
        stored_b = np.frombuffer(raw_rows(store, b)[0][2], dtype="<f4")
        assert stored_b.dtype == np.dtype("<f4") and len(stored_b) == DIM
        assert np.allclose(stored_b, expected, rtol=0, atol=1e-7)
        set_dtype(env.cfg, "float16")
        with write(store) as txn:
            assert index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON).db_dtype == "float32"
    finally:
        store.close()


# --- STO-101 -----------------------------------------------------------------------------------


def test_space_rows_and_first_space_active__STO_101(env: Env) -> None:
    # without the `space` raise the guard rolls the creation back
    with pytest.raises(RuntimeError, match="epoch"):
        with env.store.write(name="test") as txn:
            env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON)
    with env.store.read() as rtxn:
        assert rtxn.query("SELECT count(*) FROM embedding_spaces")[0][0] == 0

    with env.store.write(name="test") as txn:
        record = env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON)
        env.store.bump_epoch(txn, "space")
    assert env.store.epoch().last_reason == "space"
    assert record.model_fingerprint == FP and record.state == "active"
    assert record.dim == DIM and record.db_dtype == "float16"
    assert record.file_generation == 0 and record.file_name is None
    assert record.fingerprint_json == FINGERPRINT_JSON
    assert record.retired_at is None and record.created_at.endswith("Z")

    with write(env.store, None) as txn:  # an existing space: no change, so no raise needed
        assert env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON) == record
    with pytest.raises(ValueError, match="dim"):
        with write(env.store, None) as txn:
            env.index.ensure_space(txn, FP, DIM + 1, FINGERPRINT_JSON)
    with pytest.raises(RuntimeError, match="build_beside"):
        with write(env.store, "space") as txn:
            env.index.ensure_space(txn, FP2, DIM, FINGERPRINT_JSON)
    with env.store.read() as rtxn:
        assert rtxn.query("SELECT model_fingerprint, state FROM embedding_spaces") == [
            (FP, "active")
        ]


# --- STO-102 -----------------------------------------------------------------------------------


def test_find_and_copy_by_index_text_hash__STO_102(env: Env) -> None:
    make_space(env)
    a, b, c, d = seed_version(env.store, ["a", "b", "c", "d"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [1, 2, 3, 4, 5, 6, 7, 8], label="moved", truncated=True)])
        env.index.add(txn, FP, [vrow(c, basis(2), label="gone")])
    with env.store.read() as rtxn:
        stored = env.index.find_vector(rtxn, FP, sha("moved"))
        assert env.index.find_vector(rtxn, FP, sha("nothing")) is None
        assert env.index.find_vector(rtxn, FP2, sha("moved")) is None  # another space
    assert isinstance(stored, StoredVector)
    assert stored.index_id == a and not stored.orphaned
    assert stored.index_text_sha256 == sha("moved")
    raw_a = raw_rows(env.store, a)[0]
    assert stored.embedding_id == raw_a[0]
    assert stored.vector == np.frombuffer(raw_a[2], "<f2").astype("<f4").tobytes()

    with write(env.store) as txn:
        new_id = env.index.copy_vector(txn, stored, b)
    raw_b = raw_rows(env.store, b)
    assert len(raw_b) == 1 and raw_b[0][0] == new_id > raw_a[0]
    assert raw_b[0][1:5] == (FP, raw_a[2], sha("moved"), 1)  # same bytes, hash and truncation
    assert raw_b[0][5] is None

    # an orphan is found too
    with write(env.store) as txn:
        env.index.orphan(txn, [c])
    with env.store.read() as rtxn:
        orphan = env.index.find_vector(rtxn, FP, sha("gone"))
    assert orphan is not None and orphan.orphaned and orphan.index_id == c

    # a copy inside a write whose body raises leaves no row
    with pytest.raises(KeyError):
        with write(env.store) as txn:
            env.index.copy_vector(txn, stored, d)
            raise KeyError("body failed")
    assert raw_rows(env.store, d) == []


# --- STO-103 -----------------------------------------------------------------------------------


def test_orphaning_keeps_rows_for_reuse__STO_103(env: Env) -> None:
    make_space(env)
    with write(env.store, "space") as txn:  # a second space row (as M3's build_beside makes)
        txn.execute(
            "INSERT INTO embedding_spaces (model_fingerprint, state, dim, db_dtype,"
            " fingerprint_json, created_at) VALUES (?, 'building', ?, 'float32', '{}', ?)",
            (FP2, DIM, NOW),
        )
    a, b = seed_version(env.store, ["a", "b"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, basis(0)), vrow(b, basis(1))])
        env.index.add(txn, FP2, [vrow(a, basis(0))])
    with write(env.store, "propagation") as txn:
        assert env.index.orphan(txn, [a]) == 2  # every space
    assert [r[5] is not None for r in raw_rows(env.store, a)] == [True, True]
    with write(env.store, "propagation") as txn:
        assert env.index.orphan(txn, [a, 999_999]) == 0  # already orphaned; unknown id
    with env.store.read() as rtxn:
        assert set(env.index.get_vectors(rtxn, FP, [a, b])) == {b}
        assert env.index.coverage(rtxn, FP).with_vector == 1
        assert env.index.wanting(rtxn, FP, limit=10) == [a]  # still indexed: wanted again
        found = env.index.find_vector(rtxn, FP, sha(a))
    assert found is not None and found.orphaned and found.index_id == a


# --- STO-104 -----------------------------------------------------------------------------------


def test_embed_batch_is_one_fenced_transaction__STO_104(env: Env) -> None:
    make_space(env)
    seqs = seed_version(env.store, [f"t{n}" for n in range(12)])[1]
    with write(env.store, None) as txn:
        txn.execute("UPDATE corpus_meta SET value = '2' WHERE key = 'lease_generation'")
    set_lease_verifier(lambda token: True)

    with env.store.write(name="embed_batch", lease=Token(generation=2), content=True) as txn:
        env.index.add(txn, FP, [vrow(s, basis(s)) for s in seqs[0:3]])
        env.store.bump_epoch(txn, "embeddings")
    assert env.store.epoch().last_reason == "embeddings"
    assert all(len(raw_rows(env.store, s)) == 1 for s in seqs[0:3])

    def batch(index_ids: list[int], **write_kw: object) -> None:
        with env.store.write(name="embed_batch", **write_kw) as txn:  # type: ignore[arg-type]
            env.index.add(txn, FP, [vrow(s, basis(s)) for s in index_ids])
            env.store.bump_epoch(txn, "embeddings")

    before = count_rows(env.store)
    with pytest.raises(LeaseLost):
        batch(seqs[3:5], lease=None, content=True)
    with pytest.raises(LeaseLost):
        batch(seqs[3:5], lease=Token(generation=1), content=True)
    assert count_rows(env.store) == before

    bad = [vrow(seqs[5], basis(0)), vrow(seqs[6], basis(1))]
    bad.append(VectorRow(seqs[7], f32(basis(2))[:-4], sha("short"), False))
    with pytest.raises(ValueError, match=str(seqs[7])):
        with env.store.write(name="embed_batch", lease=Token(generation=2), content=True) as txn:
            env.index.add(txn, FP, bad)
            env.store.bump_epoch(txn, "embeddings")
    assert count_rows(env.store) == before

    with pytest.raises(RuntimeError, match="epoch"):
        with env.store.write(name="embed_batch", lease=Token(generation=2), content=True) as txn:
            env.index.add(txn, FP, [vrow(seqs[8], basis(0))])
    assert count_rows(env.store) == before


# --- STO-105 -----------------------------------------------------------------------------------

READ = sqlite3.SQLITE_READ


def test_coverage_and_wanting__STO_105(env: Env) -> None:
    make_space(env)
    indexed = seed_version(env.store, [f"t{n}" for n in range(10)])[1]
    (unindexed,) = seed_version(env.store, ["gone"], indexed=False)[1]
    embedded = [indexed[n] for n in (0, 2, 3, 5, 7, 9)]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(s, basis(s), truncated=n < 2) for n, s in enumerate(embedded)])
        env.index.add(txn, FP, [vrow(unindexed, basis(0))])
    with write(env.store, "propagation") as txn:
        env.index.orphan(txn, [unindexed])

    reads: list[tuple[str | None, str | None]] = []

    def authorizer(action: int, arg1: str | None, arg2: str | None, *_: object) -> int:
        if action == READ:
            reads.append((arg1, arg2))
        return sqlite3.SQLITE_OK

    statements: list[str] = []
    conn = env.store._connection()
    with env.store.read() as rtxn:
        conn.set_authorizer(authorizer)
        conn.set_trace_callback(statements.append)
        try:
            coverage = env.index.coverage(rtxn, FP)
            wanting = env.index.wanting(rtxn, FP, limit=10)
            first_two = env.index.wanting(rtxn, FP, limit=2)
        finally:
            conn.set_authorizer(None)
            conn.set_trace_callback(None)
    assert coverage.indexed == 10 and coverage.with_vector == 6
    assert coverage.truncated == 2 and coverage.share == pytest.approx(0.6)
    assert coverage.delta_rows == 6 and coverage.file_rows == 0 and coverage.file_live_rows == 0
    assert coverage.artifacts_indexed == 0 and coverage.artifacts_with_vector == 0
    missing = [indexed[n] for n in (1, 4, 6, 8)]
    assert wanting == missing and first_two == missing[:2]
    assert ("embeddings", "vector") not in reads
    assert any(table == "embeddings" for table, _ in reads)  # the check is not vacuous

    # "found by index with no read of `vector`": each `embeddings` access in the statements
    # `wanting` and `coverage` issue is answered from a covering index, so no table row (and
    # no vector page or overflow chain) is read (R6-F2). The authorizer above sees column
    # names only, not page reads.
    _assert_embeddings_covered(env.store, statements)


_EMBEDDINGS_ACCESS = re.compile(r"^(SEARCH|SCAN) (e|embeddings)\b")


def _assert_embeddings_covered(store: SqliteCorpusStore, statements: list[str]) -> None:
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    assert sum("FROM chunks" in s for s in selects) >= 2  # coverage and wanting, chunks
    assert sum("FROM derived_artifacts" in s for s in selects) >= 2  # and artifacts
    assert any(s.startswith("SELECT count(*), COALESCE(SUM(truncated)") for s in selects)
    with store.read() as rtxn:
        for sql in selects:
            if "embeddings" not in sql:
                continue
            plan = [str(r[3]) for r in rtxn.query(f"EXPLAIN QUERY PLAN {sql}")]
            accesses = [d for d in plan if _EMBEDDINGS_ACCESS.match(d)]
            assert accesses, (sql, plan)
            for detail in accesses:
                assert "USING COVERING INDEX embeddings_live " in detail, (sql, plan)


# --- STO-106 -----------------------------------------------------------------------------------


def test_get_vectors_returns_float32_and_omits_missing__STO_106(env: Env) -> None:
    make_space(env)
    a, b, c = seed_version(env.store, ["a", "b", "c"])[1]
    values = [0.1, -0.2, 0.3, -0.4, 0.5, -0.6, 0.7, -0.8]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, values), vrow(b, basis(1))])
    with write(env.store, "propagation") as txn:
        env.index.orphan(txn, [b])
    before = count_rows(env.store)
    with env.store.read() as rtxn:
        found = env.index.get_vectors(rtxn, FP, [a, b, c, 424242])
        assert env.index.get_vectors(rtxn, FP2, [a]) == {}  # no such space
    assert set(found) == {a}  # an orphan and an id with no row are missing
    stored = raw_rows(env.store, a)[0][2]
    assert found[a] == np.frombuffer(stored, "<f2").astype("<f4").tobytes()
    assert np.allclose(
        np.frombuffer(found[a], "<f4"), np.asarray(values) / np.linalg.norm(values), atol=1e-3
    )
    assert count_rows(env.store) == before  # nothing embedded or computed for the missing


# --- STO-108 -----------------------------------------------------------------------------------


def test_artifact_index_ids__STO_108(env: Env) -> None:
    assert INDEXABLE_ARTIFACT_KINDS == ("table_summary", "figure_description")
    make_space(env)
    (chunk,) = seed_version(env.store, ["table text"])[1]
    art1 = seed_artifact(env.store, chunk)
    art2 = seed_artifact(env.store, chunk)
    assert art1 >= 2**62 and art2 == art1 + 1
    with write(env.store, "artifact") as txn:  # a valid artifact of a kind not indexed
        txn.execute(
            "INSERT INTO derived_artifacts (artifact_id, artifact_seq, kind, text, text_sha256,"
            " generator_kind, parameters_json, code_version, generator_fingerprint,"
            " input_fingerprint, status, generated_at) VALUES ('art_prefix', 999, "
            " 'context_prefix', 'p', ?, 'algorithm', '{}', '1', 'gf', 'if', 'valid', ?)",
            ("0" * 64, NOW),
        )
    with env.store.read() as rtxn:
        assert env.index.wanting(rtxn, FP, limit=10) == [chunk, art1, art2]
        assert env.index.wanting(rtxn, FP, limit=2) == [chunk, art1]

    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(art1, basis(3), label="summary")])
    with env.store.read() as rtxn:
        stored = env.index.find_vector(rtxn, FP, sha("summary"))
    assert stored is not None and stored.index_id == art1
    with write(env.store) as txn:
        env.index.copy_vector(txn, stored, art2)
    with env.store.read() as rtxn:
        vectors = env.index.get_vectors(rtxn, FP, [art1, art2])
        coverage = env.index.coverage(rtxn, FP)
        assert env.index.wanting(rtxn, FP, limit=10) == [chunk]
    assert vectors[art1] == vectors[art2] == f32(basis(3))
    assert coverage.indexed == 1 and coverage.with_vector == 0
    assert coverage.artifacts_indexed == 2 and coverage.artifacts_with_vector == 2
    assert coverage.delta_rows == 2

    # an artifact that stops being valid is orphaned like a chunk
    with write(env.store, "artifact") as txn:
        txn.execute(
            "UPDATE derived_artifacts SET status = 'stale', invalidated_at = ?"
            " WHERE artifact_seq = ?",
            (NOW, art1 - 2**62),
        )
        assert env.index.orphan(txn, [art1]) == 1
    with env.store.read() as rtxn:
        coverage = env.index.coverage(rtxn, FP)
        assert set(env.index.get_vectors(rtxn, FP, [art1, art2])) == {art2}
    assert coverage.artifacts_indexed == 1 and coverage.artifacts_with_vector == 1


# --- STO-103, STO-109 --------------------------------------------------------------------------


def test_reindexed_chunk_replaces_its_orphan_row__STO_103__STO_109(env: Env) -> None:
    make_space(env)
    seqs = seed_version(env.store, [f"t{n}" for n in range(6)])[1]
    five = seqs[5]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(s, basis(s)) for s in seqs])
    with write(env.store, "propagation") as txn:
        env.index.orphan(txn, [five])
    highest = max_embedding_id(env.store)
    with write(env.store) as txn:  # indexed again: no unique-constraint error
        (new_id,) = env.index.add(txn, FP, [vrow(five, basis(2), label="again")])
    rows = raw_rows(env.store, five)
    assert len(rows) == 1 and rows[0][0] == new_id > highest and rows[0][5] is None
    assert rows[0][3] == sha("again")

    # copy_vector of a chunk's own orphan back to it: same bytes, a new id
    with write(env.store, "propagation") as txn:
        env.index.orphan(txn, [five])
    with env.store.read() as rtxn:
        stored = env.index.find_vector(rtxn, FP, sha("again"))
    assert stored is not None and stored.orphaned and stored.index_id == five
    highest = max_embedding_id(env.store)
    with write(env.store) as txn:
        copied = env.index.copy_vector(txn, stored, five)
    rows_after = raw_rows(env.store, five)
    assert len(rows_after) == 1 and rows_after[0][0] == copied > highest
    assert rows_after[0][2] == rows[0][2] and rows_after[0][5] is None


def test_add_replaces_and_old_vector_serves_until_commit__STO_109(env: Env) -> None:
    make_space(env)
    seqs = seed_version(env.store, [f"t{n}" for n in range(8)])[1]
    seven = seqs[7]
    with write(env.store) as txn:
        (old_id,) = env.index.add(txn, FP, [vrow(seven, basis(0))])
    reader = SqliteCorpusStore.open(env.record, "read", env.cfg)
    try:
        with reader.read() as rtxn:
            assert env.index.get_vectors(rtxn, FP, [seven])[seven] == f32(basis(0))
            with write(env.store) as txn:
                (new_id,) = env.index.add(txn, FP, [vrow(seven, basis(5))])
                # not committed yet: the reader's snapshot still serves the old vector
                assert env.index.get_vectors(rtxn, FP, [seven])[seven] == f32(basis(0))
            assert env.index.get_vectors(rtxn, FP, [seven])[seven] == f32(basis(0))
        with reader.read() as rtxn:
            assert env.index.get_vectors(rtxn, FP, [seven])[seven] == f32(basis(5))
    finally:
        reader.close()
    rows = raw_rows(env.store, seven)
    assert [r[0] for r in rows] == [new_id] and new_id > old_id and rows[0][5] is None


# --- review R6 (fix batch FB-3) --------------------------------------------------------------


def test_protocol_add_and_ensure_space_keywords__STO_100__STO_101() -> None:
    """`rejected` (R6-F1) and `created` (R6-F5) are on the protocol, keyword-only, default None,
    so a caller holding a `VectorIndex` can use them (STO-004, MST-040)."""
    for cls in (VectorIndex, SqliteVectorIndex):
        for method, keyword in (("add", "rejected"), ("ensure_space", "created")):
            parameter = inspect.signature(getattr(cls, method)).parameters[keyword]
            assert parameter.kind is inspect.Parameter.KEYWORD_ONLY, (cls, method)
            assert parameter.default is None, (cls, method)


def test_rejected_reembed_orphans_the_old_row__STO_100__STO_109(env: Env) -> None:
    """STO-100 "the chunk gets no row": a refused re-embed orphans the id's non-orphan row of
    that space in the same call, so the id is wanting again and no live row keeps the stale
    hash; another space's row and a row already orphaned are left alone (R6-F3)."""
    make_space(env)
    with write(env.store, "space") as txn:  # a second space row (as M3's build_beside makes)
        txn.execute(
            "INSERT INTO embedding_spaces (model_fingerprint, state, dim, db_dtype,"
            " fingerprint_json, created_at) VALUES (?, 'building', ?, 'float32', '{}', ?)",
            (FP2, DIM, NOW),
        )
    a, b, fresh = seed_version(env.store, ["a", "b", "fresh"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, basis(0), label="old"), vrow(b, basis(1))])
        env.index.add(txn, FP2, [vrow(a, basis(0), label="old")])
    (old_id, *_rest) = raw_rows(env.store, a)[0]

    rejected: list[int] = []
    with write(env.store) as txn:
        ids = env.index.add(
            txn,
            FP,
            [vrow(a, [float("nan")] + [1.0] * (DIM - 1), label="new"), vrow(fresh, [0.0] * DIM)],
            rejected=rejected,
        )
    assert ids == [] and rejected == [a, fresh]
    by_space = {r[1]: r for r in raw_rows(env.store, a)}
    assert by_space[FP][0] == old_id and by_space[FP][3] == sha("old")
    assert by_space[FP][5] is not None  # orphaned in the same call
    assert by_space[FP2][5] is None  # another space is not touched
    assert raw_rows(env.store, fresh) == []  # nothing to orphan: no row at all
    with env.store.read() as rtxn:
        assert env.index.wanting(rtxn, FP, limit=10) == [a, fresh]
        assert env.index.coverage(rtxn, FP).with_vector == 1
        assert set(env.index.get_vectors(rtxn, FP, [a, b])) == {b}
        assert set(env.index.get_vectors(rtxn, FP2, [a])) == {a}
        stale = env.index.find_vector(rtxn, FP, sha("old"))
    assert stale is not None and stale.orphaned  # reusable by its own hash, not serving
    orphaned_at = by_space[FP][5]

    # a second refusal leaves the orphan as it is (first `orphaned_at` kept)
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(a, [0.0] * DIM, label="new")], rejected=rejected)
    assert [r[5] for r in raw_rows(env.store, a) if r[1] == FP] == [orphaned_at]


def test_duplicate_index_id_in_a_batch_refused__STO_109(env: Env) -> None:
    """A batch naming one index id twice raises `ValueError` before any write; `rejected` is
    left untouched (R6-F4)."""
    make_space(env)
    a, b = seed_version(env.store, ["a", "b"])[1]
    with write(env.store) as txn:
        env.index.add(txn, FP, [vrow(b, basis(1))])
    before = raw_rows(env.store, b)
    rejected: list[int] = []
    with env.store.write(name="test") as txn:  # no epoch raise needed: nothing is written
        with pytest.raises(ValueError, match=f"index id {a}"):
            env.index.add(
                txn,
                FP,
                [vrow(a, basis(0)), vrow(b, [0.0] * DIM), vrow(a, basis(2))],
                rejected=rejected,
            )
        assert txn.query("SELECT count(*) FROM embeddings")[0][0] == 1
    assert rejected == []
    assert raw_rows(env.store, a) == [] and raw_rows(env.store, b) == before


def _embed_batch(env: Env, rows: list[VectorRow]) -> None:
    """The caller pattern of P3's embed job: the space is ensured in the batch's transaction,
    and the epoch is raised with `space` exactly when that call created it, else `embeddings`
    (STO-151: one raise, with the reason of the first change; SR-19)."""
    with env.store.write(name="embed_batch") as txn:
        created: list[str] = []
        env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON, created=created)
        env.index.add(txn, FP, rows)
        env.store.bump_epoch(txn, "space" if created else "embeddings")


def test_caller_raises_space_exactly_when_created__STO_101__STO_151(env: Env) -> None:
    a, b = seed_version(env.store, ["a", "b"])[1]
    start = env.store.epoch().epoch

    _embed_batch(env, [vrow(a, basis(0))])
    first = env.store.epoch()
    assert first.epoch == start + 1 and first.last_reason == "space"

    _embed_batch(env, [vrow(b, basis(1))])
    second = env.store.epoch()
    assert second.epoch == start + 2 and second.last_reason == "embeddings"

    # an existing space with nothing else written: nothing created, no raise, the write commits
    created: list[str] = []
    with env.store.write(name="test") as txn:
        record = env.index.ensure_space(txn, FP, DIM, FINGERPRINT_JSON, created=created)
    assert created == [] and record.state == "active"
    assert env.store.epoch().epoch == start + 2

    # a refused creation (a second fingerprint while one is active) reports nothing
    with pytest.raises(RuntimeError, match="build_beside"):
        with env.store.write(name="test") as txn:
            env.index.ensure_space(txn, FP2, DIM, FINGERPRINT_JSON, created=created)
    assert created == []
