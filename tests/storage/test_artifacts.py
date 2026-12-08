"""Derived artifacts: generator records, links, dependents, fingerprints, index ids (M1 P1 Task 15).

Chunks, versions and placements are seeded with direct SQL (`seed_chunks`), never through
`ChunkRepo`: `ArtifactRepo` reads the `chunks`, `chunk_placements` and `source_versions`
tables, not another repository. Every write runs inside `store.write(...)` with the matching
`bump_epoch`; a repository method never opens or commits a transaction.
"""

from __future__ import annotations

import ast
import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest

from retrellysrag.model.data import DerivationLink, DerivedArtifact, Generator
from retrellysrag.model.ids import artifact_id as make_artifact_id
from retrellysrag.model.ids import canonical_json, sha256_hex
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import artifacts as artifacts_module
from retrellysrag.storage.artifacts import (
    INDEX_ID_BASE,
    ArtifactRepo,
    index_id_of,
    input_fingerprint,
)
from retrellysrag.storage.corpus import ReadTxn, SqliteCorpusStore, WriteTxn
from tests.support.store_fixtures import make_corpus, make_registry

NOW = "2026-11-20T10:00:00.000Z"
LATER = "2026-11-21T10:00:00.000Z"
GEN_FP = "g" * 64


def sha(label: str) -> str:
    return sha256_hex(label.encode("utf-8"))


@pytest.fixture
def store(data_home: Path) -> Iterator[SqliteCorpusStore]:
    registry, cfg = make_registry(data_home)
    record: CorpusRecord = make_corpus(registry, "alpha")
    opened = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield opened
    finally:
        opened.close()


@contextmanager
def writing(store: SqliteCorpusStore, reason: str = "artifact") -> Iterator[WriteTxn]:
    """One write transaction with the epoch raised, as a caller of the repository does."""
    with store.write(name="test.artifacts") as txn:
        yield txn
        store.bump_epoch(txn, reason)


def seed_chunks(
    txn: WriteTxn, version_id: str, texts: Sequence[str], *, status: str = "current"
) -> list[str]:
    """Insert a source, one version with `status`, and a chunk and placement per text (ordinals
    in order). Returns the chunk ids."""
    source = "src_" + version_id
    txn.execute(
        "INSERT OR IGNORE INTO sources (source_id, canonical_uri, uri_kind, status,"
        " current_version_id, first_seen_at) VALUES (?, ?, 'file', 'active', ?, ?)",
        (source, "file:" + version_id, version_id, NOW),
    )
    txn.execute(
        "INSERT INTO source_versions (source_version_id, source_id, content_sha256, size_bytes,"
        " status, ingest_state, ingested_at, original_state) VALUES (?, ?, ?, 10, ?, 'recorded',"
        " ?, 'stored')",
        (version_id, source, sha(version_id), status, NOW),
    )
    chunk_ids: list[str] = []
    for ordinal, text in enumerate(texts):
        chunk_id = f"ch_{version_id}_{ordinal}"
        txn.execute(
            "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
            " block_type, chunker_name, chunker_version) VALUES (?, ?, ?, ?, '[]', 0, 'paragraph',"
            " 'test', '1')",
            (chunk_id, source, text, sha(text)),
        )
        seq = txn.query("SELECT chunk_seq FROM chunks WHERE chunk_id = ?", (chunk_id,))[0][0]
        txn.execute(
            "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
            " char_end, line_start, line_end) VALUES (?, ?, ?, 0, 1, 1, 1)",
            (version_id, ordinal, seq),
        )
        chunk_ids.append(chunk_id)
    return chunk_ids


def chunk_hash(txn: ReadTxn, chunk_id: str) -> str:
    return str(txn.query("SELECT text_sha256 FROM chunks WHERE chunk_id = ?", (chunk_id,))[0][0])


def corpus_uid(store: SqliteCorpusStore) -> str:
    return store.meta().corpus_uid


def generator(fingerprint: str = GEN_FP) -> Generator:
    return Generator(
        generator_kind="llm",
        provider="fake",
        model="fake-model",
        model_version="v1",
        prompt_sha256=sha("prompt"),
        parameters={"temperature": 0.0, "stop": ["é", "x"], "max_tokens": 256},
        code_version="0.1.0",
        generator_fingerprint=fingerprint,
    )


def build(
    store: SqliteCorpusStore,
    inputs: Sequence[tuple[str, str, str]],
    *,
    kind: str = "table_summary",
    input_kind: str = "chunk",
    fingerprint: str = GEN_FP,
    item_key: str | None = None,
    text: str | None = "a summary",
    status: str = "valid",
) -> tuple[DerivedArtifact, tuple[DerivationLink, ...]]:
    """A consistent artifact and its links. `inputs` is (input_id, input_hash, role)."""
    ids = {i for i, _, _ in inputs}
    aid = make_artifact_id(kind, ids, fingerprint, item_key)
    links = tuple(
        DerivationLink(
            artifact_id=aid,
            input_kind=input_kind,  # type: ignore[arg-type]
            input_id=i,
            input_hash=h,
            role=r,  # type: ignore[arg-type]
            support_start=None,
            support_end=None,
        )
        for i, h, r in inputs
    )
    artifact = DerivedArtifact(
        artifact_id=aid,
        corpus_uid=corpus_uid(store),
        kind=kind,  # type: ignore[arg-type]
        text=text,
        text_sha256=sha(text or ""),
        generator=generator(fingerprint),
        input_fingerprint=input_fingerprint(links, fingerprint),
        status=status,  # type: ignore[arg-type]
        generated_at=NOW,
        invalidated_at=None,
        invalid_reason=None,
    )
    return artifact, links


def make_one(
    store: SqliteCorpusStore, chunk_ids: Sequence[str], **kwargs: object
) -> tuple[DerivedArtifact, tuple[DerivationLink, ...], int]:
    """Create an artifact with a `support` link to each chunk; returns it and its seq."""
    with store.read() as rtxn:
        inputs = [(c, chunk_hash(rtxn, c), "support") for c in chunk_ids]
    artifact, links = build(store, inputs, **kwargs)  # type: ignore[arg-type]
    with writing(store) as txn:
        seq = ArtifactRepo(txn).create(artifact, links)
    return artifact, links, seq


def rows(store: SqliteCorpusStore, sql: str, params: Sequence[object] = ()) -> list[tuple]:
    with store.read() as txn:
        return txn.query(sql, params)


def seq_high(store: SqliteCorpusStore) -> str:
    return str(rows(store, "SELECT value FROM corpus_meta WHERE key = 'artifact_seq_high'")[0][0])


class Boom(Exception):
    pass


# --- DAT-140 -----------------------------------------------------------------------------


def test_artifact_needs_generator_fingerprint_and_link__DAT_140(
    store: SqliteCorpusStore,
) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha text"])
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, chunk)
    artifact, links = build(store, [(chunk, digest, "support")])

    # no link at all
    with pytest.raises(ValueError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(artifact, ())
    assert rows(store, "SELECT count(*) FROM derived_artifacts") == [(0,)]
    assert seq_high(store) == "0"

    # a link naming another artifact
    other = replace(links[0], artifact_id="ar_" + "0" * 24)
    with pytest.raises(ValueError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(artifact, (other,))
    assert rows(store, "SELECT count(*) FROM derived_artifacts") == [(0,)]

    # a wrong input fingerprint
    with pytest.raises(ValueError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(replace(artifact, input_fingerprint="0" * 64), links)
    assert rows(store, "SELECT count(*) FROM derived_artifacts") == [(0,)]
    assert rows(store, "SELECT count(*) FROM derivation_links") == [(0,)]

    # a correct artifact: the generator record, fingerprint and links round-trip
    with writing(store) as txn:
        seq = ArtifactRepo(txn).create(artifact, links)
    assert seq == 1
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        got = repo.get(artifact.artifact_id)
        assert got == replace(artifact, artifact_seq=1)
        assert got is not None and got.generator == artifact.generator
        assert got.generator.parameters == {
            "temperature": 0.0,
            "stop": ["é", "x"],
            "max_tokens": 256,
        }
        assert got.input_fingerprint == input_fingerprint(links, GEN_FP)
        assert repo.links(artifact.artifact_id) == list(links)
        assert repo.get("ar_" + "f" * 24) is None
    stored = rows(
        store,
        "SELECT generator_kind, provider, model, model_version, prompt_sha256, parameters_json,"
        " code_version, generator_fingerprint FROM derived_artifacts",
    )
    assert stored == [
        (
            "llm",
            "fake",
            "fake-model",
            "v1",
            sha("prompt"),
            '{"max_tokens":256,"stop":["é","x"],"temperature":0.0}',
            "0.1.0",
            GEN_FP,
        )
    ]


def test_create_refuses_an_artifact_id_that_does_not_match__DAT_146(
    store: SqliteCorpusStore,
) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, chunk)
    artifact, links = build(store, [(chunk, digest, "support")], item_key="k1")
    # the same artifact built without its item key has another id
    wrong = replace(artifact, artifact_id=make_artifact_id("table_summary", {chunk}, GEN_FP, None))
    wrong_links = tuple(replace(link, artifact_id=wrong.artifact_id) for link in links)
    with pytest.raises(ValueError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(wrong, wrong_links, item_key="k1")
    assert rows(store, "SELECT count(*) FROM derived_artifacts") == [(0,)]
    # a correct call that names the item key is accepted
    with writing(store) as txn:
        ArtifactRepo(txn).create(artifact, links, item_key="k1")
    # an artifact built with another item key is refused when create is not told the key
    other, other_links = build(store, [(chunk, digest, "support")], item_key="k2")
    with pytest.raises(ValueError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(other, other_links)
    assert rows(store, "SELECT count(*) FROM derived_artifacts") == [(1,)]


# --- DAT-141, DAT-142 --------------------------------------------------------------------


def test_context_inputs_recorded_and_reach_dependents__DAT_141(
    store: SqliteCorpusStore,
) -> None:
    with writing(store, "document") as txn:
        support, context = seed_chunks(txn, "v1", ["the rows", "the heading context"])
    with store.read() as rtxn:
        inputs = [
            (support, chunk_hash(rtxn, support), "support"),
            (context, chunk_hash(rtxn, context), "context"),
        ]
    artifact, links = build(store, inputs)
    with writing(store) as txn:
        ArtifactRepo(txn).create(artifact, links)
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        roles = {link.input_id: link.role for link in repo.links(artifact.artifact_id)}
        assert roles == {support: "support", context: "context"}
        assert repo.dependents([("chunk", context)]) == [artifact.artifact_id]
        assert repo.dependents([("chunk", support)]) == [artifact.artifact_id]
        # the roles filter reaches only the first hop
        assert repo.dependents([("chunk", context)], roles=["support"]) == []
        assert repo.dependents([("chunk", context)], roles=["context"]) == [artifact.artifact_id]


def test_links_record_input_hash_without_cap__DAT_142(store: SqliteCorpusStore) -> None:
    texts = [f"row group {n}" for n in range(1000)]
    with writing(store, "document") as txn:
        chunk_ids = seed_chunks(txn, "v1", texts)
    artifact, _, _ = make_one(store, chunk_ids)
    with store.read() as rtxn:
        links = ArtifactRepo(rtxn).links(artifact.artifact_id)
    assert len(links) == 1000
    assert {link.input_id: link.input_hash for link in links} == {
        chunk_ids[n]: sha(texts[n]) for n in range(1000)
    }
    # a later change to an input's hash does not change the stored hash
    with writing(store, "document") as txn:
        txn.execute(
            "UPDATE chunks SET text_sha256 = ? WHERE chunk_id = ?", (sha("new"), chunk_ids[0])
        )
    with store.read() as rtxn:
        again = {
            link.input_id: link.input_hash
            for link in ArtifactRepo(rtxn).links(artifact.artifact_id)
        }
    assert again[chunk_ids[0]] == sha(texts[0])


# --- DAT-143 -----------------------------------------------------------------------------


def test_links_queryable_both_ways_transitively__DAT_143(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["a source chunk"])
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, chunk)
    a1, a1_links = build(store, [(chunk, digest, "support")], kind="entity", fingerprint="1" * 64)
    a2, a2_links = build(
        store,
        [(a1.artifact_id, a1.text_sha256, "support")],
        kind="relation",
        input_kind="artifact",
        fingerprint="2" * 64,
    )
    a3, a3_links = build(
        store,
        [(a2.artifact_id, a2.text_sha256, "support")],
        kind="community_report",
        input_kind="artifact",
        fingerprint="3" * 64,
    )
    with writing(store) as txn:
        repo = ArtifactRepo(txn)
        repo.create(a1, a1_links)
        repo.create(a2, a2_links)
        repo.create(a3, a3_links)
        # an extra link makes a cycle: A2 also names A3 as a context input
        txn.execute(
            "INSERT INTO derivation_links (artifact_id, input_kind, input_id, role, input_hash)"
            " VALUES (?, 'artifact', ?, 'context', ?)",
            (a2.artifact_id, a3.artifact_id, a3.text_sha256),
        )
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert {link.input_id for link in repo.links(a3.artifact_id)} == {a2.artifact_id}
        assert set(repo.dependents([("chunk", chunk)])) == {
            a1.artifact_id,
            a2.artifact_id,
            a3.artifact_id,
        }
        assert repo.dependents([("chunk", chunk)], transitive=False) == [a1.artifact_id]
        # an artifact as the input
        assert set(repo.dependents([("artifact", a1.artifact_id)])) == {
            a2.artifact_id,
            a3.artifact_id,
        }
        assert repo.dependents([]) == []
        assert repo.dependents([("chunk", "ch_unknown")]) == []


def test_dependents_of_many_inputs_in_one_call__DAT_143(store: SqliteCorpusStore) -> None:
    """A lost set can hold thousands of chunks: the query never nears the variable limit."""
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["only chunk"])
    artifact, _, _ = make_one(store, [chunk])
    inputs: list[tuple[str, str]] = [("chunk", f"ch_missing_{n}") for n in range(40000)]
    inputs.append(("chunk", chunk))
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).dependents(inputs) == [artifact.artifact_id]


# --- DAT-144 -----------------------------------------------------------------------------


def test_artifact_resolves_as_artifact_never_chunk__DAT_144(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        chunk_ids = seed_chunks(txn, "v1", ["row one", "row two"])
    before = rows(store, "SELECT chunk_seq, chunk_id, text FROM chunks ORDER BY chunk_seq")
    artifact, _, seq = make_one(store, chunk_ids)
    assert rows(store, "SELECT chunk_seq, chunk_id, text FROM chunks ORDER BY chunk_seq") == before
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert repo.index_id(artifact.artifact_id) == INDEX_ID_BASE + seq
        assert repo.resolve_index_id(INDEX_ID_BASE + seq) == ("artifact", artifact.artifact_id)
        chunk_seq = rtxn.query("SELECT chunk_seq FROM chunks WHERE chunk_id = ?", (chunk_ids[1],))
        assert repo.resolve_index_id(chunk_seq[0][0]) == ("chunk", chunk_ids[1])
        with pytest.raises(LookupError):
            repo.resolve_index_id(9999)  # no such chunk
        with pytest.raises(LookupError):
            repo.resolve_index_id(-1)  # the tombstone id resolves to nothing
        with pytest.raises(LookupError):
            repo.resolve_index_id(INDEX_ID_BASE + 99)  # no such artifact
        with pytest.raises(LookupError):
            repo.index_id("ar_" + "e" * 24)


# --- DAT-145 -----------------------------------------------------------------------------


def hand_fingerprint(pairs: Sequence[tuple[str, str]], generator_fp: str) -> str:
    text = json.dumps(
        ["input_fingerprint", [list(p) for p in pairs], generator_fp],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return sha256_hex(text.encode("utf-8"))


def link_of(input_id: str, input_hash: str, role: str = "support") -> DerivationLink:
    return DerivationLink(
        artifact_id="ar_x",
        input_kind="chunk",
        input_id=input_id,
        input_hash=input_hash,
        role=role,  # type: ignore[arg-type]
        support_start=None,
        support_end=None,
    )


def test_input_fingerprint_bytes_follow_d109__DAT_145() -> None:
    h1, h2 = "1" * 64, "2" * 64
    links = [link_of("b", h1), link_of("a", h2)]
    value = input_fingerprint(links, GEN_FP)
    assert value == hand_fingerprint([("a", h2), ("b", h1)], GEN_FP)
    assert len(value) == 64 and value == value.lower()
    # links in any order give the same value
    assert input_fingerprint(list(reversed(links)), GEN_FP) == value
    assert input_fingerprint(iter(links), GEN_FP) == value
    # the generator fingerprint is part of it
    assert input_fingerprint(links, "h" * 64) != value
    # one input linked in two roles appears twice, and differs from a single link
    twice = [link_of("a", h1, "support"), link_of("a", h1, "context")]
    assert input_fingerprint(twice, GEN_FP) == hand_fingerprint([("a", h1), ("a", h1)], GEN_FP)
    assert input_fingerprint(twice, GEN_FP) != input_fingerprint(twice[:1], GEN_FP)


def test_input_fingerprint_sorts_by_code_point__DAT_145() -> None:
    """D-109, SR-24: `input_id` then `input_hash`, comparing strings by Unicode code point."""
    h = "0" * 64
    links = [link_of("é1", h), link_of("a1", h), link_of("Z1", h)]
    assert input_fingerprint(links, GEN_FP) == hand_fingerprint(
        [("Z1", h), ("a1", h), ("é1", h)], GEN_FP
    )
    same_id = [link_of("k", "b" * 64), link_of("k", "a" * 64), link_of("k", "B" * 64)]
    assert input_fingerprint(same_id, GEN_FP) == hand_fingerprint(
        [("k", "B" * 64), ("k", "a" * 64), ("k", "b" * 64)], GEN_FP
    )
    # the canonical form of D-101 writes the characters themselves, not escapes
    assert "é" in canonical_json(["é"])


def test_input_fingerprint_recomputed_without_model__DAT_145(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        support, context = seed_chunks(txn, "v1", ["support text", "context text"])
    with store.read() as rtxn:
        inputs = [
            (support, chunk_hash(rtxn, support), "support"),
            (context, chunk_hash(rtxn, context), "context"),
            (context, chunk_hash(rtxn, context), "member"),
        ]
    artifact, links = build(store, inputs)
    with writing(store) as txn:
        ArtifactRepo(txn).create(artifact, links)
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert repo.recompute_input_fingerprint(artifact.artifact_id) == artifact.input_fingerprint
        assert repo.fingerprint_matches(artifact.artifact_id)
        assert repo.recompute_input_fingerprint("ar_" + "d" * 24) is None
        assert not repo.fingerprint_matches("ar_" + "d" * 24)
    # the input chunk's text changes: a mismatch, which means stale
    with writing(store, "document") as txn:
        txn.execute(
            "UPDATE chunks SET text_sha256 = ? WHERE chunk_id = ?", (sha("changed"), support)
        )
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert not repo.fingerprint_matches(artifact.artifact_id)
        recomputed = repo.recompute_input_fingerprint(artifact.artifact_id)
        assert recomputed is not None and recomputed != artifact.input_fingerprint
        assert recomputed == hand_fingerprint(
            sorted(
                [
                    (support, sha("changed")),
                    (context, sha("context text")),
                    (context, sha("context text")),
                ]
            ),
            GEN_FP,
        )
    # the input chunk is gone: nothing to recompute
    with writing(store, "document") as txn:
        txn.execute(
            "DELETE FROM chunk_placements WHERE chunk_seq IN"
            " (SELECT chunk_seq FROM chunks WHERE chunk_id = ?)",
            (context,),
        )
        txn.execute("DELETE FROM chunks WHERE chunk_id = ?", (context,))
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert repo.recompute_input_fingerprint(artifact.artifact_id) is None
        assert not repo.fingerprint_matches(artifact.artifact_id)


def test_artifact_input_fingerprint_follows_tombstones__DAT_145(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["base"])
    inner, inner_links, _ = make_one(store, [chunk], kind="entity", fingerprint="1" * 64)
    outer, outer_links = build(
        store,
        [(inner.artifact_id, inner.text_sha256, "support")],
        kind="relation",
        input_kind="artifact",
        fingerprint="2" * 64,
    )
    with writing(store) as txn:
        ArtifactRepo(txn).create(outer, outer_links)
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).fingerprint_matches(outer.artifact_id)
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(inner.artifact_id, "stale", at=LATER, reason="lost input")
    with store.read() as rtxn:  # a stale input still has its text and hash
        assert ArtifactRepo(rtxn).fingerprint_matches(outer.artifact_id)
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(inner.artifact_id, "tombstoned", at=LATER, reason="gone")
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).recompute_input_fingerprint(outer.artifact_id) is None


def test_artifacts_module_imports_no_model_or_chunk_repository__DAT_145() -> None:
    tree = ast.parse(Path(artifacts_module.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    banned = ("retrellysrag.models", "retrellysrag.tiers", "retrellysrag.storage.chunks")
    assert not [name for name in imported if name.startswith(banned)]
    assert not [name for name in imported if name.split(".")[0] in {"numpy", "httpx", "requests"}]


# --- DAT-146 -----------------------------------------------------------------------------


def test_artifact_id_never_changes__DAT_146(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    artifact, _, seq = make_one(store, [chunk])
    for column in ("artifact_id", "generator_fingerprint", "input_fingerprint", "artifact_seq"):
        with pytest.raises(sqlite3.IntegrityError):
            with writing(store) as txn:
                txn.execute(
                    f"UPDATE derived_artifacts SET {column} = ?",
                    ("zz" if column != "artifact_seq" else 77,),
                )
    with writing(store) as txn:
        repo = ArtifactRepo(txn)
        repo.set_status(artifact.artifact_id, "stale", at=LATER, reason="r")
        repo.rewrite(artifact.artifact_id, text="new", text_sha256=sha("new"), generated_at=LATER)
        repo.set_status(artifact.artifact_id, "tombstoned", at=LATER, reason="r")
    after = rows(
        store,
        "SELECT artifact_id, artifact_seq, kind, generator_kind, provider, model, model_version,"
        " prompt_sha256, parameters_json, code_version, generator_fingerprint, input_fingerprint"
        " FROM derived_artifacts",
    )
    assert after[0][0] == artifact.artifact_id and after[0][1] == seq
    assert after[0][10] == GEN_FP and after[0][11] == artifact.input_fingerprint


# --- STO-108 -----------------------------------------------------------------------------


def test_index_ids_and_seq_never_reused__STO_108(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        chunk_ids = seed_chunks(txn, "v1", ["one", "two", "three"])
    assert index_id_of(1) == 2**62 + 1 and INDEX_ID_BASE == 2**62
    first, _, seq1 = make_one(store, [chunk_ids[0]])
    second, _, seq2 = make_one(store, [chunk_ids[1]])
    assert (seq1, seq2) == (1, 2)
    assert seq_high(store) == "2"
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert repo.index_id(first.artifact_id) == 2**62 + 1
        assert repo.index_id(second.artifact_id) == 2**62 + 2

    # a failure after `create` leaves neither the row nor the raised high (SR-16)
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, chunk_ids[2])
    third, third_links = build(store, [(chunk_ids[2], digest, "support")])
    with pytest.raises(Boom):
        with writing(store) as txn:
            assert ArtifactRepo(txn).create(third, third_links) == 3
            raise Boom
    assert seq_high(store) == "2"
    assert rows(store, "SELECT count(*) FROM derived_artifacts") == [(2,)]
    assert rows(store, "SELECT count(*) FROM derivation_links") == [(2,)]

    # the row of seq 2 is deleted by SQL (a fixture edit): the next create gets seq 3
    with writing(store) as txn:
        txn.execute("DELETE FROM derivation_links WHERE artifact_id = ?", (second.artifact_id,))
        txn.execute("DELETE FROM derived_artifacts WHERE artifact_id = ?", (second.artifact_id,))
    with writing(store) as txn:
        assert ArtifactRepo(txn).create(third, third_links) == 3
    assert seq_high(store) == "3"
    # a deleted seq is never given again, even after the highest row is deleted
    with writing(store) as txn:
        txn.execute("DELETE FROM derivation_links WHERE artifact_id = ?", (third.artifact_id,))
        txn.execute("DELETE FROM derived_artifacts WHERE artifact_id = ?", (third.artifact_id,))
    with writing(store) as txn:
        assert ArtifactRepo(txn).create(third, third_links) == 4


def test_create_never_replaces_an_existing_artifact__DAT_146(store: SqliteCorpusStore) -> None:
    """R1-F4: `INSERT OR REPLACE` would bypass the trigger; a second create of an id fails and
    changes nothing."""
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    artifact, links, seq = make_one(store, [chunk])
    before = rows(store, "SELECT * FROM derived_artifacts")
    with pytest.raises(sqlite3.IntegrityError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(replace(artifact, text="other"), links)
    assert rows(store, "SELECT * FROM derived_artifacts") == before
    assert seq_high(store) == str(seq)
    source = Path(artifacts_module.__file__).read_text(encoding="utf-8").upper()
    assert "OR REPLACE" not in source and "REPLACE INTO" not in source
    assert "ON CONFLICT" not in source.replace("ON CONFLICT (KEY)", "")


def test_repository_leaves_the_transaction_to_its_caller__MST_041(
    store: SqliteCorpusStore,
) -> None:
    """A write that raises inside the caller's transaction is rolled back with it: the
    repository neither commits nor opens a transaction of its own."""
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    before = (rows(store, "SELECT * FROM derived_artifacts"), seq_high(store))
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, chunk)
    artifact, links = build(store, [(chunk, digest, "support")])
    with pytest.raises(KeyError):
        with writing(store) as txn:
            ArtifactRepo(txn).create(artifact, links)
            raise KeyError("the caller fails after the repository wrote")
    assert (rows(store, "SELECT * FROM derived_artifacts"), seq_high(store)) == before
    assert rows(store, "SELECT * FROM derivation_links") == []


def test_create_ignores_a_supplied_seq__STO_108(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, chunk)
    artifact, links = build(store, [(chunk, digest, "support")])
    with writing(store) as txn:
        assert ArtifactRepo(txn).create(replace(artifact, artifact_seq=500), links) == 1
    assert rows(store, "SELECT artifact_seq FROM derived_artifacts") == [(1,)]


# --- DAT-163, DAT-165 --------------------------------------------------------------------


def test_tombstone_erases_text_keeps_identity__DAT_163(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    artifact, links, seq = make_one(store, [chunk])
    with pytest.raises(ValueError):  # a valid artifact is skipped, never rewritten (DAT-165)
        with writing(store) as txn:
            ArtifactRepo(txn).rewrite(
                artifact.artifact_id, text="x", text_sha256=sha("x"), generated_at=LATER
            )
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(artifact.artifact_id, "tombstoned", at=LATER, reason="lost")
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        got = repo.get(artifact.artifact_id)
        assert got == replace(
            artifact,
            text=None,
            status="tombstoned",
            invalidated_at=LATER,
            invalid_reason="lost",
            artifact_seq=seq,
        )
        assert repo.links(artifact.artifact_id) == list(links)
    assert rows(store, "SELECT text FROM derived_artifacts") == [(None,)]
    with pytest.raises(LookupError):
        with writing(store) as txn:
            ArtifactRepo(txn).set_status("ar_" + "c" * 24, "stale", at=LATER, reason="r")


def test_status_changes_and_rewrite__DAT_165(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    artifact, _, _ = make_one(store, [chunk])
    aid = artifact.artifact_id
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(aid, "stale", at=LATER, reason="context lost")
    with store.read() as rtxn:
        got = ArtifactRepo(rtxn).get(aid)
    assert got is not None and got.status == "stale" and got.text == "a summary"
    assert (got.invalidated_at, got.invalid_reason) == (LATER, "context lost")
    # the same status twice: the repository leaves fixed columns out, so nothing aborts (R1-F4)
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(aid, "stale", at=LATER, reason="context lost")
    # back to valid clears the invalidation fields
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(aid, "valid", at=LATER, reason=None)
    with store.read() as rtxn:
        got = ArtifactRepo(rtxn).get(aid)
    assert got is not None and got.status == "valid"
    assert (got.invalidated_at, got.invalid_reason) == (None, None)
    # a tombstoned artifact has no text: it cannot become valid by a status change
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(aid, "tombstoned", at=LATER, reason="gone")
    with pytest.raises(ValueError):
        with writing(store) as txn:
            ArtifactRepo(txn).set_status(aid, "valid", at=LATER, reason=None)
    # rewrite sets text, hash, time and status, and nothing else
    with writing(store) as txn:
        ArtifactRepo(txn).rewrite(
            aid, text="regenerated", text_sha256=sha("regenerated"), generated_at=LATER
        )
    with store.read() as rtxn:
        got = ArtifactRepo(rtxn).get(aid)
    assert got is not None
    assert (got.text, got.text_sha256, got.generated_at, got.status) == (
        "regenerated",
        sha("regenerated"),
        LATER,
        "valid",
    )
    assert (got.invalidated_at, got.invalid_reason) == (None, None)
    assert (
        got.generator == artifact.generator and got.input_fingerprint == artifact.input_fingerprint
    )
    with pytest.raises(LookupError):
        with writing(store) as txn:
            ArtifactRepo(txn).rewrite(
                "ar_" + "c" * 24, text="x", text_sha256=sha("x"), generated_at=LATER
            )


# --- DAT-164 -----------------------------------------------------------------------------


def test_returnable_filters_by_status__DAT_164(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        chunk_ids = seed_chunks(txn, "v1", ["one", "two", "three"])
    valid, _, _ = make_one(store, [chunk_ids[0]])
    stale, _, _ = make_one(store, [chunk_ids[1]])
    dead, _, _ = make_one(store, [chunk_ids[2]])
    with writing(store) as txn:
        repo = ArtifactRepo(txn)
        repo.set_status(stale.artifact_id, "stale", at=LATER, reason="r")
        repo.set_status(dead.artifact_id, "tombstoned", at=LATER, reason="r")
    ids = [valid.artifact_id, stale.artifact_id, dead.artifact_id, "ar_" + "b" * 24]
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert repo.returnable(ids, stale_derived="exclude") == {valid.artifact_id: "valid"}
        assert repo.returnable(ids, stale_derived="flag") == {
            valid.artifact_id: "valid",
            stale.artifact_id: "stale",
        }
        assert repo.returnable([], stale_derived="flag") == {}
        with pytest.raises(ValueError):
            repo.returnable(ids, stale_derived="all")  # type: ignore[arg-type]


def test_tombstoned_changes_only_through_rewrite__DAT_164__DAT_165(
    store: SqliteCorpusStore,
) -> None:
    """A tombstoned artifact never turns `stale` or `valid` by a status change, so its erased
    text is never returned, even with `stale_derived = flag`; a second tombstone keeps the
    first's time and reason; `rewrite` is the only way back (R3-F1)."""
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    artifact, _, _ = make_one(store, [chunk])
    aid = artifact.artifact_id
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(aid, "tombstoned", at=NOW, reason="first loss")
    for status in ("stale", "valid"):
        with pytest.raises(ValueError, match="tombstoned"):
            with writing(store) as txn:
                ArtifactRepo(txn).set_status(aid, status, at=LATER, reason="again")  # type: ignore[arg-type]
        with store.read() as rtxn:
            repo = ArtifactRepo(rtxn)
            got = repo.get(aid)
            assert got is not None and (got.status, got.text) == ("tombstoned", None), status
            assert repo.returnable([aid], stale_derived="flag") == {}
            assert repo.returnable([aid], stale_derived="exclude") == {}
    # A second tombstone (a later propagation reaching it again) keeps the first record.
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(aid, "tombstoned", at=LATER, reason="second loss")
    with store.read() as rtxn:
        got = ArtifactRepo(rtxn).get(aid)
    assert got is not None and got.status == "tombstoned"
    assert (got.invalidated_at, got.invalid_reason) == (NOW, "first loss")
    # The way back is a regeneration (DAT-165).
    with writing(store) as txn:
        ArtifactRepo(txn).rewrite(aid, text="again", text_sha256=sha("again"), generated_at=LATER)
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).returnable([aid], stale_derived="exclude") == {aid: "valid"}


# --- TIR-029 -----------------------------------------------------------------------------


def test_valid_context_prefix_and_grounding_chunk__TIR_029(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        rows3 = seed_chunks(txn, "v2", ["row group 1", "row group 2", "row group 3"])
        old = seed_chunks(txn, "v1", ["old row group"], status="superseded")
        (lone,) = seed_chunks(txn, "v3", ["unrelated"])
    prefix, _, _ = make_one(store, [lone], kind="context_prefix", fingerprint="4" * 64)
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).valid_context_prefix(lone) == "a summary"
        assert ArtifactRepo(rtxn).valid_context_prefix(rows3[0]) is None
    # a stale prefix is not returned
    with writing(store) as txn:
        ArtifactRepo(txn).set_status(prefix.artifact_id, "stale", at=LATER, reason="r")
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).valid_context_prefix(lone) is None
    # of several valid prefixes the earliest `generated_at` wins, then the lowest
    # `artifact_id` (TIR-027, TIR-125); a context link does not count
    older, _, _ = make_one(store, [lone], kind="context_prefix", fingerprint="5" * 64, text="older")
    with store.read() as rtxn:
        digest = chunk_hash(rtxn, lone)
    newer, newer_links = build(
        store,
        [(lone, digest, "support")],
        kind="context_prefix",
        fingerprint="6" * 64,
        text="newer",
    )
    newer = replace(newer, generated_at=LATER)
    with writing(store) as txn:
        ArtifactRepo(txn).create(newer, newer_links)
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).valid_context_prefix(lone) == "older"
    assert older.status == "valid"
    tie, tie_links = build(
        store,
        [(lone, digest, "support")],
        kind="context_prefix",
        fingerprint="7" * 64,
        text="tie",
    )
    tie = replace(tie, generated_at=older.generated_at)
    with writing(store) as txn:
        ArtifactRepo(txn).create(tie, tie_links)
    expected = "older" if older.artifact_id < tie.artifact_id else "tie"
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).valid_context_prefix(lone) == expected

    # the grounding chunk of a table summary: lowest ordinal in the current version
    summary, _, _ = make_one(store, [rows3[2], rows3[1], rows3[0]])
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).grounding_chunk(summary.artifact_id) == rows3[0]
    # a chunk placed only in a superseded version is not grounding
    only_old, _, _ = make_one(store, old, fingerprint="7" * 64)
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).grounding_chunk(only_old.artifact_id) is None
        assert ArtifactRepo(rtxn).grounding_chunk("ar_" + "a" * 24) is None
    # a context link to an earlier chunk does not ground it
    with store.read() as rtxn:
        inputs = [
            (rows3[2], chunk_hash(rtxn, rows3[2]), "support"),
            (rows3[0], chunk_hash(rtxn, rows3[0]), "context"),
        ]
    mixed, mixed_links = build(store, inputs, fingerprint="8" * 64)
    with writing(store) as txn:
        ArtifactRepo(txn).create(mixed, mixed_links)
    with store.read() as rtxn:
        assert ArtifactRepo(rtxn).grounding_chunk(mixed.artifact_id) == rows3[2]


def test_repository_reads_over_a_read_transaction__DAT_143(store: SqliteCorpusStore) -> None:
    with writing(store, "document") as txn:
        (chunk,) = seed_chunks(txn, "v1", ["alpha"])
    artifact, _, _ = make_one(store, [chunk])
    with store.read() as rtxn:
        repo = ArtifactRepo(rtxn)
        assert repo.get(artifact.artifact_id) is not None
        assert repo.dependents([("chunk", chunk)]) == [artifact.artifact_id]
