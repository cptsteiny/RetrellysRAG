"""SQLite connections and transactions (M0 plan Task 12; STO-002, STO-050 to STO-056, STO-288,
STO-289). Every database lives under the `data_home` fixture path (a space and an `é`)."""

from __future__ import annotations

import errno
import logging
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.storage import sqlite as sq
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import (
    APPLICATION_ID,
    DbKind,
    check_sqlite,
    connect,
    nowait_write,
    read_txn,
    write_txn,
)
from tests.support.db_fixtures import scripts, snapshot

KINDS: tuple[DbKind, ...] = ("corpus", "registry", "querylog")
MACOS = sys.platform == "darwin"


def _db(data_home: Path, name: str = "x.db") -> Path:
    data_home.mkdir(parents=True, exist_ok=True)
    return data_home / name


def _table(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, body TEXT)")


def _count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT count(*) FROM t").fetchone()[0])


def _pragma(conn: sqlite3.Connection, name: str) -> Any:
    return conn.execute(f"PRAGMA {name}").fetchone()[0]


def test_sqlite_version_and_features_checked__STO_002(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    check_sqlite()
    cfg = snapshot(data_home)
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 40, 0))
    with pytest.raises(RagError) as info:
        check_sqlite()
    err = info.value
    assert err.code == "STO_SQLITE_UNSUITABLE"
    assert "3.40.0" in err.message
    assert err.retryable is False
    assert err.hint == "Use the uv-managed Python (STO-002)"  # the MST-051 hint of the spec
    # The same refusal stops a connection before any file is made.
    with pytest.raises(RagError) as refused:
        connect(_db(data_home), "corpus", mode="write", cfg=cfg)
    assert refused.value.code == "STO_SQLITE_UNSUITABLE"
    assert not _db(data_home).exists()


class _ProbeConn:
    """A stand-in for the in-memory probe connection: refuses statements containing `refuse`."""

    def __init__(self, refuse: str) -> None:
        self.refuse = refuse
        self.seen: list[str] = []

    def execute(self, sql: str) -> _ProbeConn:
        self.seen.append(sql)
        if self.refuse and self.refuse in sql.lower():
            raise sqlite3.OperationalError(f"no such feature: {self.refuse}")
        return self

    def fetchall(self) -> list[object]:
        return []

    def close(self) -> None:
        pass


def test_sqlite_features_checked_not_only_version__STO_002(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R3-F2: a new enough SQLite without FTS5 or `RETURNING` is refused too."""
    # The managed interpreter's SQLite has both features.
    assert sq._features_present.__wrapped__() is True
    # A build lacking either feature fails the probe.
    for refuse in ("fts5", "returning"):
        probe = _ProbeConn(refuse)
        fake = type("FakeSqlite3", (), {"connect": staticmethod(lambda _n, p=probe: p)})
        fake.Error = sqlite3.Error  # type: ignore[attr-defined]
        monkeypatch.setattr(sq, "sqlite3", fake)
        assert sq._features_present.__wrapped__() is False, refuse
        assert any(refuse in s.lower() for s in probe.seen)
        monkeypatch.undo()
    # And `check_sqlite` refuses a recent version when the probe fails.
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 50, 0))
    monkeypatch.setattr(sq, "_features_present", lambda: False)
    with pytest.raises(RagError) as info:
        check_sqlite()
    assert info.value.code == "STO_SQLITE_UNSUITABLE"
    assert "3.50.0" in info.value.message


@pytest.mark.parametrize("kind", KINDS)
def test_connection_settings_applied__STO_050(data_home: Path, kind: DbKind) -> None:
    cfg = snapshot(data_home)
    path = _db(data_home, f"{kind}.db")
    writer = connect(path, kind, mode="write", cfg=cfg)
    reader = connect(path, kind, mode="read", cfg=cfg)
    try:
        busy = 250 if kind == "querylog" else 30000
        secure_delete = 1 if kind == "querylog" else 2  # ON for the query log, else FAST
        for conn, query_only in ((writer, 0), (reader, 1)):
            assert _pragma(conn, "journal_mode") == "wal"
            assert _pragma(conn, "synchronous") == 1  # NORMAL
            assert _pragma(conn, "busy_timeout") == busy
            assert _pragma(conn, "foreign_keys") == 1
            assert _pragma(conn, "wal_autocheckpoint") == 1000
            assert _pragma(conn, "journal_size_limit") == 64 * 1024 * 1024
            assert _pragma(conn, "cache_size") == -65536
            assert _pragma(conn, "query_only") == query_only
            assert _pragma(conn, "secure_delete") == secure_delete
            assert _pragma(conn, "checkpoint_fullfsync") == (1 if MACOS else 0)
        assert writer.isolation_level is None
        assert set(APPLICATION_ID) == set(KINDS)
    finally:
        reader.close()
        writer.close()
    if kind == "corpus":  # the configurable settings follow the configuration
        custom = snapshot(
            data_home, data__sqlite__synchronous="FULL", data__sqlite__busy_timeout_ms=77
        )
        conn = connect(_db(data_home, "custom.db"), kind, mode="write", cfg=custom)
        try:
            assert _pragma(conn, "synchronous") == 2  # FULL
            assert _pragma(conn, "busy_timeout") == 77
        finally:
            conn.close()


def test_read_connection_does_not_create_file__STO_050(data_home: Path) -> None:
    cfg = snapshot(data_home)
    path = _db(data_home, "absent.db")
    with pytest.raises(FileNotFoundError):
        connect(path, "corpus", mode="read", cfg=cfg)
    assert not path.exists()


def test_write_transaction_rules__STO_051(
    data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cfg = snapshot(data_home, data__sqlite__busy_timeout_ms=50)
    path = _db(data_home)
    writer = connect(path, "corpus", mode="write", cfg=cfg)
    other = connect(path, "corpus", mode="write", cfg=cfg)
    reader = connect(path, "corpus", mode="read", cfg=cfg)
    try:
        _table(writer)
        # A write in a read transaction fails at once.
        with read_txn(reader, bound_s=5):
            with pytest.raises(sqlite3.OperationalError):
                reader.execute("INSERT INTO t(body) VALUES ('x')")
        # `write_txn` begins with BEGIN IMMEDIATE: the write lock is held before any statement.
        with write_txn(writer, name="lock-check", expected_version=0):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("BEGIN IMMEDIATE")
        assert not writer.in_transaction
        # One commit: the row is there, a failing body leaves nothing.
        with write_txn(writer, name="one", expected_version=0):
            writer.execute("INSERT INTO t(body) VALUES ('a')")
        with pytest.raises(ZeroDivisionError):
            with write_txn(writer, name="two", expected_version=0):
                writer.execute("INSERT INTO t(body) VALUES ('b')")
                1 / 0  # noqa: B018
        assert _count(writer) == 1
        # A slow write is logged at warning with its name; a quick one is not.
        with caplog.at_level(logging.WARNING):
            with write_txn(writer, name="quick-insert", bound_s=30, expected_version=0):
                writer.execute("INSERT INTO t(body) VALUES ('c')")
            assert "quick-insert" not in caplog.text
            with write_txn(writer, name="slow-insert", bound_s=0.01, expected_version=0):
                writer.execute("INSERT INTO t(body) VALUES ('d')")
                time.sleep(0.05)
        slow = [r for r in caplog.records if "slow-insert" in r.getMessage()]
        assert len(slow) == 1 and slow[0].levelno == logging.WARNING
        assert _count(writer) == 3
    finally:
        reader.close()
        other.close()
        writer.close()


def test_read_snapshot_and_bound__STO_052(
    data_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cfg = snapshot(data_home)
    path = _db(data_home)
    writer = connect(path, "corpus", mode="write", cfg=cfg)
    reader = connect(path, "corpus", mode="read", cfg=cfg)
    try:
        _table(writer)
        with read_txn(reader, query_id="q-1", bound_s=30):
            first = _count(reader)
            with write_txn(writer, name="between", expected_version=0):
                writer.execute("INSERT INTO t(body) VALUES ('new')")
            assert _count(reader) == first  # one snapshot
        assert _count(reader) == first + 1  # the next transaction sees the commit
        # A transaction over its bound is not aborted; the overrun is logged with the query id.
        with caplog.at_level(logging.WARNING):
            with read_txn(reader, query_id="q-slow-42", bound_s=0.01):
                time.sleep(0.05)
                assert _count(reader) == first + 1
        records = [r for r in caplog.records if "q-slow-42" in r.getMessage()]
        assert len(records) == 1 and records[0].levelno == logging.WARNING
        assert not reader.in_transaction
    finally:
        reader.close()
        writer.close()


def test_read_is_never_upgraded_to_write__STO_051(data_home: Path) -> None:
    cfg = snapshot(data_home)
    path = _db(data_home)
    first = connect(path, "corpus", mode="write", cfg=cfg)
    second = connect(path, "corpus", mode="write", cfg=cfg)
    try:
        _table(first)
        with pytest.raises(sqlite3.OperationalError):
            with read_txn(first, bound_s=30):
                _count(first)
                second.execute("INSERT INTO t(body) VALUES ('x')")
                started = time.perf_counter()
                try:
                    first.execute("INSERT INTO t(body) VALUES ('y')")  # BUSY_SNAPSHOT
                finally:
                    assert time.perf_counter() - started < 5  # at once, not after 30 s
    finally:
        second.close()
        first.close()


def test_busy_retry_and_nowait__STO_055(
    data_home: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    cfg = snapshot(data_home, data__sqlite__busy_timeout_ms=50)
    path = _db(data_home)
    holder = connect(path, "corpus", mode="write", cfg=cfg)
    waiter = connect(path, "corpus", mode="write", cfg=cfg)
    sleeps: list[float] = []
    real_sleep = time.sleep
    monkeypatch.setattr(sq, "_sleep", lambda s: (sleeps.append(s), real_sleep(0.001))[1])
    try:
        _table(holder)
        holder.execute("BEGIN IMMEDIATE")
        with caplog.at_level(logging.WARNING):
            with pytest.raises(RagError) as info:
                with write_txn(waiter, name="blocked", expected_version=0):
                    pass  # pragma: no cover
        assert info.value.code == "STO_DB_BUSY"
        assert info.value.retryable is True
        assert len(sleeps) == 3 and all(0.05 <= s <= 0.25 for s in sleeps)
        busy_logs = [r for r in caplog.records if "STO_DB_BUSY" in r.getMessage()]
        assert busy_logs and busy_logs[0].levelno == logging.WARNING
        # `-wal` and `-shm` are never deleted in response to BUSY.
        assert Path(str(path) + "-wal").exists() and Path(str(path) + "-shm").exists()
        # A no-wait write gives up at once and silently, and restores the timeout.
        started = time.perf_counter()
        assert nowait_write(waiter, "INSERT INTO t(body) VALUES (?)", ("x",)) is False
        assert time.perf_counter() - started < 0.04 + 1.0
        assert _pragma(waiter, "busy_timeout") == 50
        holder.execute("ROLLBACK")
        assert nowait_write(waiter, "INSERT INTO t(body) VALUES (?)", ("x",)) is True
        assert _count(waiter) == 1
    finally:
        waiter.close()
        holder.close()


def test_write_checks_schema_version__STO_056(data_home: Path) -> None:
    cfg = snapshot(data_home)
    conn = connect(_db(data_home), "corpus", mode="write", cfg=cfg)
    try:
        _table(conn)
        conn.execute("PRAGMA user_version = 3")
        with write_txn(conn, name="ok", expected_version=3):
            conn.execute("INSERT INTO t(body) VALUES ('a')")
        with pytest.raises(RagError) as info:
            with write_txn(conn, name="old-code", expected_version=2):
                conn.execute("INSERT INTO t(body) VALUES ('b')")  # pragma: no cover
        assert info.value.code == "STO_SCHEMA_TOO_NEW"
        assert info.value.retryable is False
        assert not conn.in_transaction
        # A version lower than the code expects is refused as well ("equals", STO-056).
        with pytest.raises(RagError) as info:
            with write_txn(conn, name="unmigrated", expected_version=4):
                conn.execute("INSERT INTO t(body) VALUES ('c')")  # pragma: no cover
        assert info.value.code == "STO_SCHEMA_TOO_NEW"
        assert _count(conn) == 1
    finally:
        conn.close()


class _Proxy:
    """Stands in for a connection and fails an INSERT the way a full disk does."""

    def __init__(self, conn: sqlite3.Connection, error: Exception) -> None:
        self._conn = conn
        self._error = error

    def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:
        if sql.lstrip().upper().startswith("INSERT"):
            raise self._error
        return self._conn.execute(sql, *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError("database or disk is full"),
        OSError(errno.ENOSPC, "No space left on device"),
    ],
    ids=["sqlite-full", "os-enospc"],
)
def test_disk_full_rolls_back__STO_288(data_home: Path, error: Exception) -> None:
    cfg = snapshot(data_home)
    conn = connect(_db(data_home), "corpus", mode="write", cfg=cfg)
    try:
        _table(conn)
        proxy: Any = _Proxy(conn, error)
        with pytest.raises(RagError) as info:
            with write_txn(proxy, name="fill", expected_version=0):
                conn.execute("DELETE FROM t")
                proxy.execute("INSERT INTO t(body) VALUES (?)", ("x",))
        assert info.value.code == "STO_DISK_FULL"
        assert info.value.retryable is True
        assert not conn.in_transaction
        assert _count(conn) == 0
    finally:
        conn.close()


def test_corrupt_file_is_refused_and_unchanged__STO_288(data_home: Path) -> None:
    cfg = snapshot(data_home)
    path = _db(data_home, "corrupt.db")
    path.write_bytes(os.urandom(8192))
    before = path.read_bytes()
    with pytest.raises(RagError) as info:
        connect(path, "corpus", mode="write", cfg=cfg)
    assert info.value.code == "STO_DB_CORRUPT"
    assert info.value.retryable is False
    with pytest.raises(RagError) as info:
        sq.inspect_database(path)
    assert info.value.code == "STO_DB_CORRUPT"
    assert path.read_bytes() == before
    assert not Path(str(path) + "-wal").exists()


def test_storage_error_logging__STO_289(
    data_home: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cfg = snapshot(data_home, data__sqlite__busy_timeout_ms=30)
    path = _db(data_home)
    secret = "param-secret-8841"
    holder = connect(path, "corpus", mode="write", cfg=cfg)
    other = connect(path, "corpus", mode="write", cfg=cfg)
    caplog.set_level(logging.DEBUG)
    try:
        _table(holder)
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(RagError):  # STO_DB_BUSY
            with write_txn(other, name="blocked", expected_version=0):
                pass  # pragma: no cover
        holder.execute("ROLLBACK")
        proxy: Any = _Proxy(other, sqlite3.OperationalError("database or disk is full"))
        with pytest.raises(RagError):  # STO_DISK_FULL
            with write_txn(proxy, name="fill", expected_version=0):
                proxy.execute("INSERT INTO t(body) VALUES (?)", (secret,))
        corrupt = _db(data_home, "bad.db")
        corrupt.write_bytes(os.urandom(4096))
        with pytest.raises(RagError):  # STO_DB_CORRUPT
            connect(corrupt, "corpus", mode="write", cfg=cfg)
        failing = Migrator("corpus", scripts(tmp_path, "migrations_failing"))
        with pytest.raises(RagError):  # STO_MIGRATION_FAILED
            failing.open_for_write(
                _db(data_home, "mig.db"), cfg, backup_dir=data_home / "migrations-backup"
            )
    finally:
        other.close()
        holder.close()
    levels = {}
    for record in caplog.records:
        for code in ("STO_DB_BUSY", "STO_DB_CORRUPT", "STO_DISK_FULL", "STO_MIGRATION_FAILED"):
            if code in record.getMessage():
                levels.setdefault(code, set()).add(record.levelno)
    assert levels == {
        "STO_DB_BUSY": {logging.WARNING},
        "STO_DB_CORRUPT": {logging.ERROR},
        "STO_DISK_FULL": {logging.ERROR},
        "STO_MIGRATION_FAILED": {logging.ERROR},
    }
    ours = [r for r in caplog.records if r.name.startswith("retrellysrag")]
    assert ours
    for record in ours:  # the `filelock` library's own debug lines name its lock file
        text = record.getMessage() + (record.exc_text or "")
        assert secret not in text
        assert "INSERT" not in text
        assert str(data_home) not in text


def test_quick_check_fails_only_on_damage__STO_253(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review S2-F1: a source that cannot be opened for the check is not called damaged."""
    good = tmp_path / "good.db"
    sqlite3.connect(good).close()
    assert sq.quick_check_ok(good) is True
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database file at all, just text" * 200)
    assert sq.quick_check_ok(bad) is False

    def cannot_open(*args: object, **kwargs: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("unable to open database file")

    monkeypatch.setattr(sq.sqlite3, "connect", cannot_open)
    assert sq.quick_check_ok(good) is True
