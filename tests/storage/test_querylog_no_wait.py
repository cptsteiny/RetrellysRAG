"""The query-log open never waits during a migration (M1 P1 plan Task 11; STO-346, STO-271).

The query path takes the migrator's in-process mutex and `logs/migrate.lock` without waiting,
creates a missing log at the code's version, never migrates an older one, and drops the batch
(counted, with the notice `EVL_LOG_WRITE_FAILED`) when it cannot open. A process start migrates
(`migrate_query_log_at_start`). The open on the query path spends no retry time on a failing
open (review R2-F2: STO-271, a log failure never slows a query).
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from retrellysrag.model.errors import RagError, catalog, make_error
from retrellysrag.model.notices import NoticeLog
from retrellysrag.storage import sqlite as sq
from retrellysrag.storage.migrate import (
    MigrationLockHeld,
    MigrationPending,
    Migrator,
    _thread_lock,
)
from retrellysrag.storage.oslock import lock_for
from retrellysrag.storage.querylog import QueryLogWriter, migrate_query_log_at_start
from tests.support.db_fixtures import scripts, snapshot
from tests.support.procs import close_stdin, read_line, run_py, stop, wait_for

MARKER = "SECRET-QUERY-TEXT-narwhal-4419"
INSERT = "INSERT INTO querylog_meta (key, value) VALUES (?, ?)"
IOERR_FSTAT = 10 | (7 << 8)  # SQLITE_IOERR_FSTAT


def _log(data_home: Path) -> Path:
    return data_home / "logs" / "queries.db"


def _lock_path(data_home: Path) -> Path:
    return data_home / "logs" / "migrate.lock"


def _meta_keys(path: Path) -> set[str]:
    conn = sqlite3.connect(path)
    try:
        return {str(k) for (k,) in conn.execute("SELECT key FROM querylog_meta")}
    finally:
        conn.close()


def _user_version(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def _timed(call: Any, *args: Any) -> tuple[Any, float]:
    started = time.perf_counter()
    result = call(*args)
    return result, time.perf_counter() - started


def _backup_files(data_home: Path) -> list[str]:
    backups = data_home / "backups"
    return sorted(p.name for p in backups.iterdir()) if backups.exists() else []


@pytest.mark.process
def test_query_log_open_never_waits_on_another_process_lock__STO_346(data_home: Path) -> None:
    lock_path = _lock_path(data_home)
    lock_path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    child = run_py("lock_proc", "hold", str(lock_path))
    writer: QueryLogWriter | None = None
    try:
        assert read_line(child) == "held"
        writer, built = _timed(QueryLogWriter, _log(data_home), cfg)
        assert built < 2.0  # far under the 60 s wait of STO-253
        log = NoticeLog()

        first, took_first = _timed(writer.write_batch, INSERT, [("k1", "one")])
        notices = writer.take_notices()
        assert (first, writer.dropped) == (False, 1)
        assert took_first < 2.0
        assert [n.code for n in log.admit(notices)] == ["EVL_LOG_WRITE_FAILED"]

        second, took_second = _timed(writer.write_batch, INSERT, [("k2", "two")])
        notices = writer.take_notices()
        assert (second, writer.dropped) == (False, 2)
        assert took_second < 2.0
        assert [n.code for n in notices] == ["EVL_LOG_WRITE_FAILED"]
        assert log.admit(notices) == []  # once per session
        assert writer.take_notices() == ()  # nothing dropped since the last call

        assert child.poll() is None  # the other process still holds its lock

        close_stdin(child)

        def lock_is_free() -> bool:
            lock = lock_for(lock_path)
            if lock.try_acquire():
                lock.release()
                return True
            return False

        wait_for(lock_is_free, timeout=30, what="the child to release migrate.lock")
        assert writer.write_batch(INSERT, [("k3", "three")]) is True
        assert "k3" in _meta_keys(_log(data_home))
        assert writer.dropped == 2
    finally:
        if writer is not None:
            writer.close()
        stop(child)


def test_migration_on_another_thread_keeps_its_hold__STO_346(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    lock_path = _lock_path(data_home)
    inside = threading.Event()
    release = threading.Event()
    real_initialize = Migrator._initialize

    def slow_initialize(self: Migrator, target: Path) -> None:
        inside.set()
        assert release.wait(60)
        real_initialize(self, target)

    monkeypatch.setattr(Migrator, "_initialize", slow_initialize)
    errors: list[BaseException] = []

    def migrate() -> None:
        try:
            Migrator("querylog").open_for_write(path, cfg, backup_dir=data_home / "backups").close()
        except BaseException as exc:  # noqa: BLE001 - reported by the test
            errors.append(exc)

    thread = threading.Thread(target=migrate)
    thread.start()
    writer = None
    try:
        wait_for(inside.is_set, timeout=30, what="the migration to start")
        writer = QueryLogWriter(path, cfg)
        result, took = _timed(writer.write_batch, INSERT, [("k1", "one")])
        assert result is False and took < 2.0
        assert writer.dropped == 1
        assert [n.code for n in writer.take_notices()] == ["EVL_LOG_WRITE_FAILED"]
        # The open did not release a hold it did not take.
        assert _thread_lock(lock_path).locked()
        assert lock_for(lock_path).held
    finally:
        release.set()
        thread.join(60)
    assert not thread.is_alive() and errors == []
    try:
        assert not _thread_lock(lock_path).locked()
        assert not lock_for(lock_path).held
        assert writer is not None
        assert writer.write_batch(INSERT, [("k2", "two")]) is True
        assert "k2" in _meta_keys(path)
    finally:
        if writer is not None:
            writer.close()


def test_lock_held_by_this_process_counts_as_held__STO_346(data_home: Path) -> None:
    path = _log(data_home)
    lock_path = _lock_path(data_home)
    lock_path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    lock = lock_for(lock_path)
    assert lock.try_acquire()
    writer = None
    try:
        writer = QueryLogWriter(path, cfg)
        result, took = _timed(writer.write_batch, INSERT, [("k1", "one")])
        assert result is False and took < 2.0
        assert writer.dropped == 1
        assert lock.held  # the open did not release it
        assert not path.exists()
    finally:
        lock.release()
        if writer is not None:
            writer.close()
    writer2 = QueryLogWriter(path, cfg)
    try:
        assert writer2.write_batch(INSERT, [("k2", "two")]) is True
    finally:
        writer2.close()


def test_pending_migration_runs_at_start_never_on_query_path__STO_346(
    tmp_path: Path, data_home: Path
) -> None:
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    v1 = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001"))
    v2 = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001", "0002"))
    v1.open_for_write(path, cfg, backup_dir=data_home / "backups").close()
    assert _user_version(path) == 1

    writer = QueryLogWriter(path, cfg, migrator=v2)
    try:
        assert writer.write_batch(INSERT, [("k1", "one")]) is False
        assert writer.dropped == 1
        assert [n.code for n in writer.take_notices()] == ["EVL_LOG_WRITE_FAILED"]
        assert _user_version(path) == 1  # not migrated on the query path
        assert _backup_files(data_home) == []

        migrate_query_log_at_start(path, cfg, migrator=v2)
        assert _user_version(path) == 2
        assert _backup_files(data_home) == ["queries.db.v1.bak"]

        written: list[bool] = []
        thread = threading.Thread(
            target=lambda: written.append(writer.write_batch(INSERT, [("k2", "two")]))
        )
        thread.start()
        thread.join(60)
        assert written == [True]
        assert "k2" in _meta_keys(path)
    finally:
        writer.close()


def test_new_log_gets_every_script__STO_346(tmp_path: Path, data_home: Path) -> None:
    """SR-10: a missing log is created at the code's version, with no backup copy."""
    path = _log(data_home)
    cfg = snapshot(data_home)
    v2 = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001", "0002"))
    writer = QueryLogWriter(path, cfg, migrator=v2)
    try:
        assert writer.write_batch(INSERT, [("k1", "one")]) is True
        assert writer.dropped == 0
    finally:
        writer.close()
    assert _user_version(path) == 2
    conn = sqlite3.connect(path)
    try:
        names = {str(n) for (n,) in conn.execute("SELECT name FROM sqlite_master")}
        versions = [int(v) for (v,) in conn.execute("SELECT version FROM schema_migrations")]
    finally:
        conn.close()
    assert {"u", "querylog_meta"} <= names
    assert versions == [1, 2]
    assert "k1" in _meta_keys(path)
    assert _backup_files(data_home) == []


@pytest.mark.parametrize("reason", ["migration in progress", "migration pending"])
def test_drop_raises_the_notice_and_never_logs_values__STO_346(
    tmp_path: Path, data_home: Path, caplog: pytest.LogCaptureFixture, reason: str
) -> None:
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    lock = lock_for(_lock_path(data_home))
    migrator: Migrator | None = None
    if reason == "migration pending":
        old = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001"))
        old.open_for_write(path, cfg, backup_dir=data_home / "backups").close()
        migrator = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001", "0002"))
    else:
        assert lock.try_acquire()
    writer = QueryLogWriter(path, cfg, migrator=migrator)
    try:
        caplog.clear()  # the constructor's own warning is not the batch's
        with caplog.at_level(logging.DEBUG):
            assert writer.write_batch(INSERT, [(MARKER, MARKER)]) is False
        records = [r for r in caplog.records if r.name == "retrellysrag.storage.querylog"]
        assert [r.levelno for r in records] == [logging.WARNING]
        message = records[0].getMessage()
        assert f"query-log batch dropped ({reason})" in message
        assert "1 dropped" in message
        everything = "\n".join(r.getMessage() for r in caplog.records)
        assert MARKER not in everything and "INSERT" not in everything
        assert [n.code for n in writer.take_notices()] == ["EVL_LOG_WRITE_FAILED"]
    finally:
        writer.close()
        lock.release()


def test_other_open_errors_drop_the_batch_and_retry_later__STO_346__STO_271(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Any other open error on the query path (here `STO_SCHEMA_TOO_NEW`) is a drop, never
    raised; the next batch tries the open again."""
    path = _log(data_home)
    cfg = snapshot(data_home)
    calls: list[int] = []
    real = Migrator.open_for_write

    def failing(self: Migrator, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        calls.append(1)
        if len(calls) <= 2:  # the constructor's open and the first batch's
            raise make_error("STO_SCHEMA_TOO_NEW")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Migrator, "open_for_write", failing)
    writer = QueryLogWriter(path, cfg)
    try:
        assert writer.write_batch(INSERT, [("k1", "one")]) is False
        assert writer.dropped == 1
        assert [n.code for n in writer.take_notices()] == ["EVL_LOG_WRITE_FAILED"]
        assert writer.write_batch(INSERT, [("k2", "two")]) is True
        assert len(calls) == 3
    finally:
        writer.close()


def test_open_for_write_pending_without_migrating__STO_346(tmp_path: Path, data_home: Path) -> None:
    """`open_for_write(wait=False, migrate=False)` on an older log raises `MigrationPending`
    and releases both holds it took."""
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    lock_path = _lock_path(data_home)
    old = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001"))
    old.open_for_write(path, cfg, backup_dir=data_home / "backups").close()
    migrator = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001", "0002"))
    with pytest.raises(MigrationPending) as info:
        migrator.open_for_write(
            path, cfg, backup_dir=data_home / "backups", wait=False, migrate=False
        )
    assert (info.value.found, info.value.expected) == (1, 2)
    assert not _thread_lock(lock_path).locked()
    assert not lock_for(lock_path).held
    assert _user_version(path) == 1
    assert _backup_files(data_home) == []


def test_open_for_write_mutex_held_without_migrating__STO_346(
    tmp_path: Path, data_home: Path
) -> None:
    """A mutex held by another thread is `MigrationLockHeld`, and stays held."""
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    cfg = snapshot(data_home)
    mutex = _thread_lock(_lock_path(data_home))
    migrator = Migrator("querylog", scripts(tmp_path, "migrations_basic", "0001", "0002"))
    assert mutex.acquire(blocking=False)
    try:
        with pytest.raises(MigrationLockHeld):
            migrator.open_for_write(
                path, cfg, backup_dir=data_home / "backups", wait=False, migrate=False
            )
        assert mutex.locked()
    finally:
        mutex.release()
    assert not path.exists()


def test_waiting_open_cannot_skip_migration__STO_346(data_home: Path) -> None:
    """`migrate=False` belongs to the no-wait open; with the waiting open it is a misuse."""
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    with pytest.raises(ValueError):
        Migrator("querylog").open_for_write(
            path, snapshot(data_home), backup_dir=data_home / "backups", migrate=False
        )


# --- no retry time on the query path (review R2-F2) ----------------------------------------


class _Clock:
    """`_monotonic` and `_sleep` of `storage.sqlite` together: a sleep advances the clock."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _io_error() -> sqlite3.OperationalError:
    exc = sqlite3.OperationalError("disk I/O error")
    exc.sqlite_errorcode = IOERR_FSTAT  # type: ignore[attr-defined]
    return exc


@pytest.fixture
def failing_opens(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    """Every file open of `storage.sqlite` raises a retryable disk I/O error; time is fake."""
    sq.check_sqlite()  # the feature probe opens ":memory:" once; do it before the patch
    clock = _Clock()
    monkeypatch.setattr(sq, "_sleep", clock.sleep)
    monkeypatch.setattr(sq, "_monotonic", clock.monotonic, raising=False)
    real = sqlite3.connect

    def fake(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if database != ":memory:":
            raise _io_error()
        return real(database, *args, **kwargs)

    monkeypatch.setattr(sq.sqlite3, "connect", fake)
    return clock


def test_query_log_open_never_sleeps_on_a_failing_open__STO_346__STO_271(
    data_home: Path, failing_opens: _Clock
) -> None:
    """R2-F2: the open on the query path has a retry budget of 0, so a log that cannot be
    opened costs one attempt and no sleep (STO-271: a log failure never slows a query)."""
    path = _log(data_home)
    cfg = snapshot(data_home)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * 4096)  # a file exists, so the first look opens it (and fails)

    writer = QueryLogWriter(path, cfg)
    try:
        assert writer.write_batch(INSERT, [("k1", "one")]) is False
        assert writer.write_batch(INSERT, [("k2", "two")]) is False
        assert writer.dropped == 2
        assert [n.code for n in writer.take_notices()] == ["EVL_LOG_WRITE_FAILED"]
    finally:
        writer.close()
    assert failing_opens.sleeps == []

    # The same failing open with the migrator's default budget does sleep: the check above
    # is not vacuous.
    with pytest.raises(RagError) as info:
        Migrator("querylog").open_for_write(path, cfg, backup_dir=data_home / "backups")
    assert info.value.code == "STO_DB_BUSY"
    assert sum(failing_opens.sleeps) > 4.0


def test_start_open_keeps_the_retry_budget_and_raises__STO_346__STO_341(
    data_home: Path, failing_opens: _Clock
) -> None:
    """Process start waits and retries as STO-341 says, and raises what the open raised."""
    path = _log(data_home)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x" * 4096)
    with pytest.raises(RagError) as info:
        migrate_query_log_at_start(path, snapshot(data_home))
    assert (info.value.code, info.value.detail) == ("STO_DB_BUSY", {"reason": "open_failed"})
    assert 4.0 < sum(failing_opens.sleeps) <= sq.REOPEN_BUDGET_S


# --- the code ------------------------------------------------------------------------------


def test_evl_log_write_failed_is_a_notice__STO_346() -> None:
    entry = catalog()["EVL_LOG_WRITE_FAILED"]
    assert entry.kind == "notice" and entry.retryable is False
    assert entry.message == (
        "The query log could not be written; records of some queries were dropped."
    )
    assert entry.hint == "Run doctor if this persists"
