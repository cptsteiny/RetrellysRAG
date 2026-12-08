"""The index epoch (STO-150 to STO-152, MST-123), Task 14."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from retrellysrag.model.ids import source_id, source_version_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import SqliteCorpusStore
from tests.support.procs import read_line, run_py
from tests.support.store_fixtures import make_corpus, make_registry

NOW = "2026-11-20T10:00:00.000Z"
HASH = "a" * 64


@pytest.fixture
def setup(data_home: Path) -> Iterator[tuple[SqliteCorpusStore, CorpusRecord]]:
    reg, cfg = make_registry(data_home)
    record = make_corpus(reg, "alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield store, record
    finally:
        store.close()


def _insert_visible(txn, uid: str) -> None:  # type: ignore[no-untyped-def]
    """A source, a version, its text and one chunk with a placement."""
    sid = source_id(uid, "file:a")
    svid = source_version_id(sid, HASH)
    txn.execute(
        "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
        " VALUES (?, 'file:a', 'file', 'active', ?)",
        (sid, NOW),
    )
    txn.execute(
        "INSERT INTO source_versions (source_version_id, source_id, content_sha256, size_bytes,"
        " status, ingest_state, ingested_at, original_state)"
        " VALUES (?, ?, ?, 1, 'current', 'acquired', ?, 'not_stored')",
        (svid, sid, HASH, NOW),
    )
    txn.execute(
        "INSERT INTO extracted_texts (source_version_id, text_z, compression, text_sha256,"
        " char_count, line_count) VALUES (?, ?, 'zlib', ?, 1, 1)",
        (svid, b"x", HASH),
    )
    txn.execute(
        "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
        " block_type, chunker_name, chunker_version) VALUES (?, ?, 'x', ?, '[]', 0, 'paragraph',"
        " 'fixture', '1')",
        ("ch_" + "b" * 24, sid, HASH),
    )
    txn.execute(
        "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
        " char_end, line_start, line_end) SELECT ?, 0, chunk_seq, 0, 1, 1, 1 FROM chunks",
        (svid,),
    )


def test_epoch_starts_at_one_only_increases__STO_150(setup) -> None:  # type: ignore[no-untyped-def]
    store, _ = setup
    state = store.epoch()
    assert state.epoch == 1 and state.last_reason == "created" and state.graph_generation == 0
    last = 1
    for i in range(10):
        with store.write(name="bump") as txn:
            last = store.bump_epoch(txn, "document")
        assert last == 2 + i
    assert last == 11 and store.epoch().epoch == 11
    # Nothing in the public interface lowers it.
    assert not any(name in dir(store) for name in ("set_epoch", "lower_epoch", "reset_epoch"))

    with store.write(name="restore") as txn:
        assert store.set_epoch_above(txn, 40) == 41
    assert store.epoch().epoch == 41 and store.epoch().last_reason == "restore"
    with store.write(name="restore") as txn:
        assert store.set_epoch_above(txn, 5) == 42  # max(current, old) + 1
    assert store.epoch().epoch == 42


def test_bump_epoch_in_same_transaction__STO_151(
    setup,
    caplog: pytest.LogCaptureFixture,  # type: ignore[no-untyped-def]
) -> None:
    store, record = setup
    before = store.epoch()
    with caplog.at_level(logging.DEBUG, logger="retrellysrag.storage.corpus"):
        with store.write(name="doc") as txn:
            first = store.bump_epoch(txn, "document")
            second = store.bump_epoch(txn, "propagation")
            assert first == second == before.epoch + 1
            assert store.epoch(txn).last_reason == "document"
    after = store.epoch()
    assert after.epoch == before.epoch + 1 and after.last_reason == "document"
    assert after.changed_at >= before.changed_at and after.changed_at.endswith("Z")
    assert record.corpus_uid in caplog.text and "document" in caplog.text
    assert str(after.epoch) in caplog.text
    assert "propagation" not in caplog.text

    with store.read() as rtxn:
        with pytest.raises(TypeError):
            store.bump_epoch(rtxn, "document")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        store.bump_epoch(None, "document")  # type: ignore[arg-type]


@pytest.mark.process
def test_reader_sees_snapshot_epoch__STO_152(data_home: Path, setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.read() as rtxn:
        assert store.epoch(rtxn).epoch == 1
        proc = run_py("epoch_proc", "bump", str(data_home), "alpha", "document")
        try:
            assert read_line(proc) == "bumped 2"
            proc.wait(timeout=30)
        finally:
            if proc.poll() is None:
                proc.kill()
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream:
                    stream.close()
        assert store.epoch(rtxn).epoch == 1  # still the snapshot
    assert store.epoch().epoch == 2


def test_visible_change_raises_epoch__MST_123(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="doc") as txn:
        _insert_visible(txn, record.corpus_uid)
        store.bump_epoch(txn, "document")
    assert store.epoch().epoch == 2

    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="doc2") as txn:
            sid = source_id(record.corpus_uid, "file:b")
            txn.execute(
                "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
                " VALUES (?, 'file:b', 'file', 'active', ?)",
                (sid, NOW),
            )
    with store.read() as rtxn:
        assert rtxn.query("SELECT count(*) FROM sources") == [(1,)]
    assert store.epoch().epoch == 2

    # Updates and deletes of a visible table count too.
    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="upd") as txn:
            txn.execute("UPDATE sources SET status = 'removed'")
    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="del") as txn:
            txn.execute("DELETE FROM extracted_texts")
    with store.read() as rtxn:
        assert rtxn.query("SELECT status FROM sources") == [("active",)]

    # A statement that changes no row is not a visible change.
    with store.write(name="noop") as txn:
        txn.execute("UPDATE sources SET status = 'removed' WHERE source_id = 'none'")

    # A job-row write needs no raise and leaves the epoch unchanged.
    with store.write(name="job") as txn:
        txn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, created_at) VALUES (?, 'sync', 'free', ?)",
            ("job_" + "0" * 32, NOW),
        )
    assert store.epoch().epoch == 2

    from retrellysrag.storage.corpus import VISIBLE_TABLES

    assert {"sources", "source_versions", "extracted_texts", "chunks", "chunk_placements"} <= (
        VISIBLE_TABLES
    )
    assert "jobs" not in VISIBLE_TABLES and "ledger_events" not in VISIBLE_TABLES


def test_chunk_and_placement_are_visible__MST_123(setup) -> None:  # type: ignore[no-untyped-def]
    store, record = setup
    with store.write(name="doc") as txn:
        _insert_visible(txn, record.corpus_uid)
        store.bump_epoch(txn, "document")
    for table in ("chunk_placements", "chunks"):
        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name=table) as txn:
                txn.execute("PRAGMA defer_foreign_keys = ON")
                txn.execute(f"DELETE FROM {table}")  # noqa: S608
    with store.read() as rtxn:
        assert rtxn.query("SELECT count(*) FROM chunks") == [(1,)]
        assert rtxn.query("SELECT count(*) FROM chunk_placements") == [(1,)]
    assert store.epoch().epoch == 2
