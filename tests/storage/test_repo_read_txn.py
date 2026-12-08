"""A repository write method refuses a read transaction (STO-051), for every repository.

`ChunkRepo`, `DocumentRepo` and `ArtifactRepo` each raise `TypeError` before any statement when
a write method is called over `store.read()`. One parametrized test holds the three, so a fourth
repository is one more case and a failing case names its repository. Each call passes real,
valid arguments (read back from the seeded rows), so a method that lost its guard does not fail
with the `TypeError` of a bad argument: it raises something else or succeeds, and the test
fails.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from retrellysrag.model.data import ChunkRegion, TableCell, TableRecord
from retrellysrag.storage.artifacts import ArtifactRepo
from retrellysrag.storage.chunks import ChunkRepo
from retrellysrag.storage.corpus import SqliteCorpusStore, WriteTxn
from retrellysrag.storage.documents import DocumentRepo
from tests.support.maint_fixtures import NOW, make_env, seed_document, table_counts

Calls = list[Callable[[], object]]


def _rows(txn: WriteTxn, table: str, columns: str, rows: list[tuple]) -> None:
    marks = ", ".join("?" for _ in rows[0])
    for row in rows:
        txn.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", row)  # noqa: S608


def _chunk_calls(store: SqliteCorpusStore, uid: str) -> tuple[Callable, Calls, Callable]:
    sid, svid = seed_document(store, uid)
    table = TableRecord(svid, "t1", 1, 1, 1, 1.0, 2.0, 3.0, 4.0, "top-left", "pt", "cap")
    cell = TableCell(svid, "t1", 0, 0, 1, 1, "a", "none", None, None, None, None, None)
    with store.write(name="seed") as txn:
        ChunkRepo(txn).put_tables([table], [cell])
        store.bump_epoch(txn, "document")
    with store.read() as rtxn:
        repo = ChunkRepo(rtxn)
        text, placements = repo.get_text(svid), repo.placements(svid)
        chunk = repo.get_chunk(placements[0].chunk_id)
        seq = repo.chunk_seqs([placements[0].chunk_id])[placements[0].chunk_id]
    assert text is not None and chunk is not None
    region = ChunkRegion(
        chunk.chunk_id, svid, 0, 1, 0.0, 0.0, 1.0, 1.0, "top-left", "pt", 1.0, 1.0, None, None, 0
    )

    def calls(repo: ChunkRepo) -> Calls:
        return [
            lambda: repo.put_text(text),
            lambda: repo.delete_text(svid),
            lambda: repo.upsert_chunk(chunk),
            lambda: repo.put_placements(placements),
            lambda: repo.delete_placements(svid),
            lambda: repo.put_regions([region]),
            lambda: repo.put_tables([table], [cell]),
            lambda: repo.delete_tables(svid),
            lambda: repo.refresh_indexed([seq]),
            lambda: repo.delete_chunks([seq]),
        ]

    def read(repo: ChunkRepo) -> bool:
        return repo.get_text(svid) == text and len(repo.placements(svid)) == len(placements)

    return ChunkRepo, calls, read


def _document_calls(store: SqliteCorpusStore, uid: str) -> tuple[Callable, Calls, Callable]:
    sid, svid = seed_document(store, uid)
    with store.write(name="seed") as txn:
        _rows(
            txn,
            "ledger_events",
            "event_id, at, source_id, source_version_id, kind",
            [("ev_1", NOW, sid, svid, "added")],
        )
        _rows(
            txn,
            "origin_records",
            "origin_id, source_id, source_version_id, acquired_at, acquired_on_host",
            [("rec_1", sid, svid, NOW, "host")],
        )
        _rows(
            txn,
            "date_candidates",
            "candidate_id, source_version_id, kind, value, precision, found_in, confidence,"
            " extractor",
            [("dc_1", svid, "frontmatter", "2026-01-02", "day", "front matter", 0.9, "fm")],
        )
        _rows(
            txn,
            "secret_findings",
            "source_version_id, rule_id, rules_version, char_start, char_end, line_start, line_end",
            [(svid, "aws", "r1", 1, 9, 1, 1)],
        )
        store.bump_epoch(txn, "document")
    with store.read() as rtxn:
        repo = DocumentRepo(rtxn)
        source, version = repo.get_source(sid), repo.get_version(svid)
        event, origin = repo.events(sid)[0], repo.origins(svid)[0]
        candidates = repo.date_candidates(svid)
    assert source is not None and version is not None

    def calls(repo: DocumentRepo) -> Calls:
        return [
            lambda: repo.add_source(source),
            lambda: repo.update_source(sid, {"title": "x"}),
            lambda: repo.add_version(version),
            lambda: repo.update_version(svid, {"status": "removed"}),
            lambda: repo.append_event(event),
            lambda: repo.add_origin(origin),
            lambda: repo.add_date_candidates(candidates),
            lambda: repo.replace_secret_findings(svid, []),
            lambda: repo.delete_secret_findings(svid),
        ]

    def read(repo: DocumentRepo) -> bool:
        return repo.get_source(sid) == source and repo.get_version(svid) == version

    return DocumentRepo, calls, read


def _artifact_calls(store: SqliteCorpusStore, uid: str) -> tuple[Callable, Calls, Callable]:
    seed_document(store, uid)
    with store.write(name="seed") as txn:
        _rows(
            txn,
            "derived_artifacts",
            "artifact_id, artifact_seq, kind, text, text_sha256, generator_kind, parameters_json,"
            " code_version, generator_fingerprint, input_fingerprint, status, generated_at",
            [
                (
                    "ar_1",
                    1,
                    "table_summary",
                    "x",
                    "0" * 64,
                    "algorithm",
                    "{}",
                    "1",
                    "g",
                    "i",
                    "valid",
                    NOW,
                )
            ],
        )
        store.bump_epoch(txn, "artifact")
    with store.read() as rtxn:
        artifact, links = ArtifactRepo(rtxn).get("ar_1"), ArtifactRepo(rtxn).links("ar_1")
    assert artifact is not None

    def calls(repo: ArtifactRepo) -> Calls:
        return [
            lambda: repo.create(artifact, tuple(links)),
            lambda: repo.set_status("ar_1", "tombstoned", at=NOW, reason="lost"),
            lambda: repo.rewrite("ar_1", text="y", text_sha256="1" * 64, generated_at=NOW),
        ]

    def read(repo: ArtifactRepo) -> bool:
        return repo.get("ar_1") == artifact

    return ArtifactRepo, calls, read


CASES = {"chunks": _chunk_calls, "documents": _document_calls, "artifacts": _artifact_calls}


@pytest.mark.parametrize("name", CASES)
def test_write_with_read_txn_refused__STO_051(name: str, tmp_path: Path) -> None:
    _, _, record, store = make_env(tmp_path / "home")
    try:
        repo_class, make_calls, read = CASES[name](store, record.corpus_uid)
        before = table_counts(store)
        with store.read() as rtxn:
            repo = repo_class(rtxn)
            for call in make_calls(repo):
                with pytest.raises(TypeError, match="needs the transaction of a write"):
                    call()
            assert read(repo)  # reads work on a read transaction
        assert table_counts(store) == before  # the refused calls wrote nothing
    finally:
        store.close()
