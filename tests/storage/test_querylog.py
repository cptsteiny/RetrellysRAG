"""The query-log rules (M0 plan Task 13): writes, drops and purges of `logs/queries.db`.

The first migration creates no query-log table (spec 14 owns them), so each test makes a small
table of its own in the file with a separate connection.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from pathlib import Path

import pytest

from retrellysrag.storage.querylog import QueryLogWriter, purge_and_truncate
from retrellysrag.storage.sqlite import connect
from tests.support.db_fixtures import snapshot
from tests.support.schema_fixtures import tables

MARKER = "SECRET-QUERY-TEXT-quokka-7731"
INSERT = "INSERT INTO qlog (query_id, query_text) VALUES (?, ?)"


def _log_path(data_home: Path) -> Path:
    return data_home / "logs" / "queries.db"


def _make_table(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS qlog (query_id TEXT PRIMARY KEY, query_text TEXT)")
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def writer(data_home: Path):
    w = QueryLogWriter(_log_path(data_home), snapshot(data_home))
    _make_table(_log_path(data_home))
    yield w
    w.close()


def _count(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("SELECT count(*) FROM qlog").fetchone()[0])
    finally:
        conn.close()


def test_querylog_outside_corpus_no_fk__STO_270(data_home: Path) -> None:
    path = _log_path(data_home)
    w = QueryLogWriter(path, snapshot(data_home))
    try:
        assert path.is_file()
        assert path.parent == data_home / "logs"
        assert "corpora" not in path.relative_to(data_home).parts
        conn = sqlite3.connect(path)
        try:
            for table in tables(conn):
                assert conn.execute(f"PRAGMA foreign_key_list({table})").fetchall() == []
            assert conn.execute("PRAGMA application_id").fetchone()[0] == 0x5254524C
            assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2
            assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        finally:
            conn.close()
        # Deleting the file loses only history: the writer opens a fresh one.
        w.close()
        for suffix in ("", "-wal", "-shm"):
            Path(str(path) + suffix).unlink(missing_ok=True)
        w2 = QueryLogWriter(path, snapshot(data_home))
        try:
            assert path.is_file()
        finally:
            w2.close()
    finally:
        w.close()


def test_batch_is_written_in_one_transaction__STO_271(writer: QueryLogWriter, data_home: Path):
    path = _log_path(data_home)
    assert writer.write_batch(INSERT, [("q1", "first"), ("q2", "second")]) is True
    assert _count(path) == 2
    assert writer.dropped == 0
    # A failing row rolls the whole batch back and is dropped, never raised.
    assert writer.write_batch(INSERT, [("q3", "third"), ("q1", "duplicate key")]) is False
    assert _count(path) == 2
    assert writer.dropped == 1
    assert writer.write_batch("INSERT INTO no_such_table VALUES (1)", [()]) is False
    assert writer.dropped == 2
    assert writer.write_batch(INSERT, [("q4", "fourth")]) is True
    assert _count(path) == 3


def test_buffered_write_retry_then_drop__STO_271(
    writer: QueryLogWriter, data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = _log_path(data_home)
    blocker = sqlite3.connect(path, isolation_level=None)
    try:
        blocker.execute("BEGIN IMMEDIATE")
        started = time.perf_counter()
        with caplog.at_level(logging.WARNING, logger="retrellysrag.storage.querylog"):
            result = writer.write_batch(INSERT, [("q1", MARKER)])
        elapsed = time.perf_counter() - started
        assert result is False
        assert writer.dropped == 1
        # Two waits of the 250 ms busy timeout: the first try and the single retry.
        assert 0.4 <= elapsed < 5.0, elapsed
        assert blocker.in_transaction  # the other writer's lock was not touched
        text = "\n".join(r.getMessage() for r in caplog.records)
        assert "dropped" in text
        assert MARKER not in text and "INSERT" not in text  # STO-289: no statement, no values
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert _count(path) == 0
    # Once the lock is free the next batch goes through and nothing was left half done.
    assert writer.write_batch(INSERT, [("q2", "later")]) is True
    assert _count(path) == 1


def test_write_batch_never_raises_when_unopenable__STO_271(data_home: Path) -> None:
    blocked = data_home / "logs"
    blocked.parent.mkdir(parents=True, exist_ok=True)
    blocked.write_text("a file where the directory should be")
    w = QueryLogWriter(blocked / "queries.db", snapshot(data_home))
    try:
        assert w.write_batch(INSERT, [("q1", "x")]) is False
        assert w.dropped == 1
    finally:
        w.close()


def _connection(data_home: Path) -> sqlite3.Connection:
    return connect(_log_path(data_home), "querylog", mode="write", cfg=snapshot(data_home))


def _fill_and_checkpoint(writer: QueryLogWriter, data_home: Path) -> sqlite3.Connection:
    rows = [(f"q{i}", f"{MARKER} {i} " + "x" * 200) for i in range(300)]
    assert writer.write_batch(INSERT, rows)
    conn = _connection(data_home)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    return conn


def test_purge_vacuums_and_truncates__STO_272(writer: QueryLogWriter, data_home: Path) -> None:
    path = _log_path(data_home)
    conn = _fill_and_checkpoint(writer, data_home)
    try:
        assert MARKER.encode() in path.read_bytes()  # precondition: the text is in the file
        size_before = path.stat().st_size
        result = purge_and_truncate(
            conn, "DELETE FROM qlog WHERE query_text LIKE ?", (f"{MARKER}%",)
        )
        assert result.rows == 300
        assert result.wal_pending is False
        data = path.read_bytes()
        assert MARKER.encode() not in data
        wal = Path(str(path) + "-wal")
        assert not wal.exists() or wal.stat().st_size == 0
        assert path.stat().st_size < size_before  # incremental_vacuum returned the pages
        assert MARKER.encode() not in wal.read_bytes() if wal.exists() else True
        assert _count(path) == 0
    finally:
        conn.close()


def test_redaction_update_leaves_no_text__STO_272(writer: QueryLogWriter, data_home: Path) -> None:
    path = _log_path(data_home)
    conn = _fill_and_checkpoint(writer, data_home)
    try:
        result = purge_and_truncate(conn, "UPDATE qlog SET query_text = NULL")
        assert result.rows == 300 and result.wal_pending is False
        assert MARKER.encode() not in path.read_bytes()
        wal = Path(str(path) + "-wal")
        assert not wal.exists() or wal.stat().st_size == 0
        assert _count(path) == 300
    finally:
        conn.close()


def test_purge_with_a_reader_reports_wal_pending__STO_272(
    writer: QueryLogWriter, data_home: Path
) -> None:
    path = _log_path(data_home)
    conn = _fill_and_checkpoint(writer, data_home)
    reader = sqlite3.connect(path, isolation_level=None)
    try:
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM qlog").fetchone()[0] == 300  # a snapshot
        result = purge_and_truncate(conn, "DELETE FROM qlog")
        assert result.rows == 300
        assert result.wal_pending is True
        reader.execute("ROLLBACK")
        # The next tick retries and the WAL empties.
        retry = purge_and_truncate(conn, "DELETE FROM qlog WHERE 0")
        assert retry.rows == 0 and retry.wal_pending is False
        wal = Path(str(path) + "-wal")
        assert not wal.exists() or wal.stat().st_size == 0
        assert MARKER.encode() not in path.read_bytes()
    finally:
        reader.close()
        conn.close()
