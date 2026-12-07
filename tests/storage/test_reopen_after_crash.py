"""Reopen after a crash on Windows (M1 P1 plan Task 7; STO-341, with the STO-166 part).

Unit tests patch `sqlite3.connect` as `storage.sqlite` sees it (only for files, never for the
in-memory probe of `check_sqlite`), `private_file`, and the `_sleep` and `_monotonic` seams
(a fake clock that advances by each sleep), so they wait for nothing. The platform branches of
the retry rule run on every system: once with the real platform, once with the module's
`_WINDOWS` switch set the other way. The kill test runs a real writer process and kills it.
"""

from __future__ import annotations

import errno
import logging
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.storage import sqlite as sq
from retrellysrag.storage.corpus import SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.jobs import LeaseLost, LeaseToken, SqliteJobQueue
from retrellysrag.storage.migrate import Migrator
from tests.support.db_fixtures import snapshot
from tests.support.procs import read_line, run_py, stop, wait_for
from tests.support.store_fixtures import make_registry

WINDOWS = sys.platform == "win32"
LOGGER = "retrellysrag.storage.sqlite"
IOERR_FSTAT = 10 | (7 << 8)  # SQLITE_IOERR_FSTAT
NOW = "2026-11-30T10:00:00.000Z"


# --- helpers -------------------------------------------------------------------------------


class FakeClock:
    """`_monotonic` and `_sleep` together: each sleep advances the clock by its length."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    sq.check_sqlite()  # the feature probe opens ":memory:" once; do it before any patch
    fake = FakeClock()
    monkeypatch.setattr(sq, "_sleep", fake.sleep)
    monkeypatch.setattr(sq, "_monotonic", fake.monotonic, raising=False)
    return fake


def _io_error(*, with_code: bool = True) -> sqlite3.OperationalError:
    exc = sqlite3.OperationalError("disk I/O error")
    if with_code:
        exc.sqlite_errorcode = IOERR_FSTAT  # type: ignore[attr-defined]
    return exc


def _sqlite_error(cls: type[sqlite3.Error], text: str, code: int) -> sqlite3.Error:
    exc = cls(text)
    exc.sqlite_errorcode = code  # type: ignore[attr-defined]
    return exc


def _sharing_error() -> PermissionError:
    """What Windows raises for a file another process holds open (ERROR_SHARING_VIOLATION)."""
    exc = PermissionError(errno.EACCES, "The process cannot access the file")
    exc.winerror = 32  # type: ignore[attr-defined]
    return exc


def _patch_connect(
    monkeypatch: pytest.MonkeyPatch,
    errors: list[BaseException],
    factory: type[sqlite3.Connection] | None = None,
) -> list[str]:
    """`sqlite3.connect` raises the queued errors in turn for file databases, then opens."""
    real = sqlite3.connect
    calls: list[str] = []

    def fake(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if database != ":memory:":
            calls.append(str(database))
            if errors:
                raise errors.pop(0)
            if factory is not None:
                kwargs["factory"] = factory
        return real(database, *args, **kwargs)

    monkeypatch.setattr(sq.sqlite3, "connect", fake)
    return calls


def _flaky_settings(
    error: Callable[[], BaseException], times: int, statement: str = "journal_mode = WAL"
) -> type[sqlite3.Connection]:
    """A connection class whose `PRAGMA <statement>` (default `journal_mode = WAL`) raises
    `error()` `times` times (over all its instances); every instance records whether it was
    closed."""

    class Flaky(sqlite3.Connection):
        remaining = times
        instances: list[Flaky] = []

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.closed = False
            Flaky.instances.append(self)

        def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:  # type: ignore[override]
            if statement in sql and Flaky.remaining > 0:
                Flaky.remaining -= 1
                raise error()
            return super().execute(sql, *args)

        def close(self) -> None:
            self.closed = True
            super().close()

    return Flaky


def _db(data_home: Path) -> Path:
    data_home.mkdir(parents=True, exist_ok=True)
    return data_home / "corpus.db"


def _sto_records(caplog: pytest.LogCaptureFixture, level: int) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == LOGGER and r.levelno == level]


def _assert_pathless(text: str, data_home: Path) -> None:
    assert str(data_home) not in text
    assert "data home" not in text
    assert "/" not in text and "\\" not in text


# --- the retry of STO-341 ------------------------------------------------------------------


@pytest.mark.parametrize("with_code", [True, False], ids=["errorcode", "message-only"])
def test_open_retries_a_disk_io_error__STO_341(
    data_home: Path,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    with_code: bool,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)
    cfg = snapshot(data_home)
    calls = _patch_connect(monkeypatch, [_io_error(with_code=with_code) for _ in range(3)])
    conn = sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()
    assert len(calls) == 4
    assert len(clock.sleeps) == 3
    assert all(0.05 <= s <= 0.2 for s in clock.sleeps)
    # One info line with the kind and the retry count, and no path (STO-289).
    infos = [r for r in _sto_records(caplog, logging.INFO) if "retries" in r.getMessage()]
    assert len(infos) == 1
    assert "corpus" in infos[0].getMessage() and "3" in infos[0].getMessage()
    _assert_pathless(infos[0].getMessage(), data_home)
    assert not _sto_records(caplog, logging.WARNING)


def test_open_gives_up_after_the_budget__STO_341(
    data_home: Path,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)
    cfg = snapshot(data_home)
    path = _db(data_home)

    class Always(list[BaseException]):
        def __bool__(self) -> bool:
            return True

        def pop(self, index: Any = -1) -> BaseException:  # type: ignore[override]
            return _io_error()

    _patch_connect(monkeypatch, Always())
    with pytest.raises(RagError) as info:
        sq.connect(path, "registry", mode="write", cfg=cfg)
    err = info.value
    assert err.code == "STO_DB_BUSY"
    assert err.retryable is True
    assert err.detail == {"reason": "open_failed"}
    assert isinstance(err.__cause__, sqlite3.OperationalError)
    assert "SQLITE_IOERR" in err.message
    assert "doctor" in err.message
    assert len(err.message) <= 300
    _assert_pathless(err.message, data_home)
    # The budget: every sleep in range, the total at most 5 s and the next delay would pass it.
    assert all(0.05 <= s <= 0.2 for s in clock.sleeps)
    assert 4.8 < sum(clock.sleeps) <= sq.REOPEN_BUDGET_S == 5.0
    warnings = _sto_records(caplog, logging.WARNING)
    assert len(warnings) == 1
    text = warnings[0].getMessage()
    assert "registry" in text and str(len(clock.sleeps)) in text
    _assert_pathless(text, data_home)

    # A sharing error held for good: on Windows it is retried and given up the same way; on
    # POSIX there is no sharing error and a permission error is raised at once.
    clock.sleeps.clear()
    caplog.clear()
    monkeypatch.setattr(sq.sqlite3, "connect", sqlite3.connect)

    def held(path: Path) -> Path:
        raise _sharing_error()

    monkeypatch.setattr(sq, "private_file", held)
    if WINDOWS:
        with pytest.raises(RagError) as info:
            sq.connect(path, "corpus", mode="write", cfg=cfg)
        assert info.value.code == "STO_DB_BUSY"
        assert info.value.detail == {"reason": "open_failed"}
        assert "32" in info.value.message
        assert isinstance(info.value.__cause__, PermissionError)
        assert 4.8 < sum(clock.sleeps) <= 5.0
        assert len(_sto_records(caplog, logging.WARNING)) == 1
    else:
        with pytest.raises(PermissionError):
            sq.connect(path, "corpus", mode="write", cfg=cfg)
        assert clock.sleeps == []


def test_retry_covers_the_first_settings_statement__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = snapshot(data_home)
    flaky = _flaky_settings(_io_error, times=1)
    calls = _patch_connect(monkeypatch, [], factory=flaky)
    conn = sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
    try:
        assert len(calls) == 2
        assert len(flaky.instances) == 2
        first, second = flaky.instances  # type: ignore[misc]
        assert first.closed is True  # the half-opened connection is closed before the retry
        assert conn is second and second.closed is False
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()
    assert len(clock.sleeps) == 1


def test_inspect_database_retries_too__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry, _cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    path = record.path / "corpus.db"
    expected = sq.inspect_database(path)
    assert expected.exists and expected.application_id == sq.APPLICATION_ID["corpus"]

    calls = _patch_connect(monkeypatch, [_io_error(), _io_error()])
    assert sq.inspect_database(path) == expected
    assert len(calls) == 3
    assert len(clock.sleeps) == 2


NOT_RETRIED = {
    "corrupt": (sqlite3.DatabaseError, "file is not a database", 26, "STO_DB_CORRUPT"),
    "full": (sqlite3.OperationalError, "database or disk is full", 13, "STO_DISK_FULL"),
    "busy": (sqlite3.OperationalError, "database is locked", 5, "STO_DB_BUSY"),
}


@pytest.mark.parametrize("case", sorted(NOT_RETRIED))
def test_other_errors_are_not_retried__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    cls, text, sqlite_code, code = NOT_RETRIED[case]
    cfg = snapshot(data_home)
    flaky = _flaky_settings(lambda: _sqlite_error(cls, text, sqlite_code), times=1)
    calls = _patch_connect(monkeypatch, [], factory=flaky)
    with pytest.raises(RagError) as info:
        sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
    assert info.value.code == code
    assert info.value.detail.get("reason") != "open_failed"
    assert len(calls) == 1
    assert clock.sleeps == []
    assert flaky.instances[0].closed is True  # type: ignore[attr-defined]


@pytest.mark.parametrize("windows", [WINDOWS, not WINDOWS], ids=["this-platform", "other"])
def test_cantopen_is_retried_on_windows_only__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch, windows: bool
) -> None:
    monkeypatch.setattr(sq, "_WINDOWS", windows, raising=False)
    cfg = snapshot(data_home)
    cantopen = _sqlite_error(sqlite3.OperationalError, "unable to open database file", 14)
    calls = _patch_connect(monkeypatch, [cantopen])
    if windows:
        conn = sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
        conn.close()
        assert len(calls) == 2
        assert len(clock.sleeps) == 1
    else:
        # On POSIX a missing directory is not transient: raised at once, as in M0.
        with pytest.raises(sqlite3.OperationalError):
            sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
        assert len(calls) == 1
        assert clock.sleeps == []


@pytest.mark.parametrize("windows", [WINDOWS, not WINDOWS], ids=["this-platform", "other"])
def test_sharing_violation_is_retried_on_windows__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch, windows: bool
) -> None:
    monkeypatch.setattr(sq, "_WINDOWS", windows, raising=False)
    cfg = snapshot(data_home)
    real_private_file = sq.private_file
    raised: list[int] = []

    def held_twice(path: Path) -> Path:
        if len(raised) < 2:
            raised.append(1)
            raise _sharing_error()
        return real_private_file(path)

    monkeypatch.setattr(sq, "private_file", held_twice)
    if windows:
        conn = sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
        conn.close()
        assert len(raised) == 2
        assert len(clock.sleeps) == 2
    else:
        # No sharing error exists on POSIX, and a permission error is not transient.
        with pytest.raises(PermissionError):
            sq.connect(_db(data_home), "corpus", mode="write", cfg=cfg)
        assert len(raised) == 1
        assert clock.sleeps == []


@pytest.mark.parametrize("windows", [True, False], ids=["windows", "posix"])
def test_retryable_classes__STO_341(monkeypatch: pytest.MonkeyPatch, windows: bool) -> None:
    monkeypatch.setattr(sq, "_WINDOWS", windows, raising=False)
    retryable = sq.is_reopen_retryable
    assert retryable(_io_error()) is True
    assert retryable(_io_error(with_code=False)) is True
    assert retryable(_sqlite_error(sqlite3.OperationalError, "x", 10 | (13 << 8))) is True
    cantopen = _sqlite_error(sqlite3.OperationalError, "unable to open database file", 14)
    assert retryable(cantopen) is windows
    assert retryable(_sharing_error()) is windows
    lock_violation = PermissionError(errno.EACCES, "lock violation")
    lock_violation.winerror = 33  # type: ignore[attr-defined]
    assert retryable(lock_violation) is windows
    denied = PermissionError(errno.EACCES, "denied")
    denied.winerror = 5  # type: ignore[attr-defined]
    assert retryable(denied) is False
    assert retryable(PermissionError(errno.EACCES, "denied")) is False
    assert retryable(FileNotFoundError(errno.ENOENT, "missing")) is False
    assert retryable(_sqlite_error(sqlite3.OperationalError, "database is locked", 5)) is False
    assert retryable(_sqlite_error(sqlite3.DatabaseError, "file is not a database", 26)) is False
    assert retryable(_sqlite_error(sqlite3.DatabaseError, "malformed", 11)) is False
    assert retryable(_sqlite_error(sqlite3.OperationalError, "disk is full", 13)) is False
    assert retryable(ValueError("x")) is False


# --- the read open, the budget parameter and one budget per open (FB-1) --------------------


class _AlwaysFails(list[BaseException]):
    """A queue for `_patch_connect` that never runs out of disk I/O errors."""

    def __bool__(self) -> bool:
        return True

    def pop(self, index: Any = -1) -> BaseException:  # type: ignore[override]
        return _io_error()


def _corpus_with_wal(data_home: Path) -> tuple[Any, Any, SqliteCorpusStore, Path]:
    """A corpus held open by a write store with one committed write, so its `-wal` is not
    empty and the read open's version probe reads through it."""
    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = record.path / "corpus.db"
    writer = SqliteCorpusStore.open(record, "write", cfg)
    with writer.write(name="probe-wal") as txn:
        txn.execute("INSERT INTO corpus_meta (key, value) VALUES ('probe', '1')")
    assert Path(f"{db}-wal").stat().st_size > 0
    return record, cfg, writer, db


@pytest.mark.parametrize("migrate", [True, False], ids=["ordinary", "report-only"])
def test_read_open_after_a_crash_retries_the_probe__STO_341__STO_253(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch, migrate: bool
) -> None:
    record, cfg, writer, _db_path = _corpus_with_wal(data_home)
    try:
        calls = _patch_connect(monkeypatch, [_io_error()])
        store = SqliteCorpusStore.open(record, "read", cfg, migrate=migrate)
        try:
            with store.read() as txn:
                rows = txn.query("SELECT value FROM corpus_meta WHERE key = 'probe'")
            assert rows == [("1",)]
        finally:
            store.close()
    finally:
        writer.close()
    assert len(clock.sleeps) == 1
    # The first open is the probe: read-only. It does not ask for a read-only `-shm`, which
    # would make a connection opened beside it in this process read-only too (FB1-F1).
    assert "mode=ro" in calls[0] and "readonly_shm" not in calls[0]
    assert len(calls) >= 3  # the probe twice, then the read open itself


@pytest.mark.parametrize("migrate", [True, False], ids=["ordinary", "report-only"])
def test_read_open_gives_up_after_the_budget__STO_341__STO_253(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch, migrate: bool
) -> None:
    record, cfg, writer, _db_path = _corpus_with_wal(data_home)
    try:
        _patch_connect(monkeypatch, _AlwaysFails())
        with pytest.raises(RagError) as info:
            SqliteCorpusStore.open(record, "read", cfg, migrate=migrate)
    finally:
        monkeypatch.undo()
        writer.close()
    assert info.value.code == "STO_DB_BUSY"
    assert info.value.retryable is True
    assert info.value.detail == {"reason": "open_failed"}
    assert isinstance(info.value.__cause__, sqlite3.OperationalError)
    _assert_pathless(info.value.message, data_home)
    assert 4.8 < sum(clock.sleeps) <= sq.REOPEN_BUDGET_S


def test_open_budget_parameter__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = snapshot(data_home)
    path = _db(data_home)
    seed = sqlite3.connect(path)
    seed.execute("CREATE TABLE t (x)")
    seed.close()
    calls = _patch_connect(monkeypatch, _AlwaysFails())

    # Budget 0: one attempt, then `STO_DB_BUSY` with reason `open_failed`.
    with pytest.raises(RagError) as info:
        sq.connect(path, "corpus", mode="write", cfg=cfg, budget_s=0)
    assert (info.value.code, info.value.detail) == ("STO_DB_BUSY", {"reason": "open_failed"})
    assert len(calls) == 1 and clock.sleeps == []
    with pytest.raises(RagError) as info:
        sq.inspect_database(path, budget_s=0)
    assert (info.value.code, info.value.detail) == ("STO_DB_BUSY", {"reason": "open_failed"})
    assert len(calls) == 2 and clock.sleeps == []

    # A budget of 1 s bounds the retries to 1 s; the default stays STO-341's 5 s.
    with pytest.raises(RagError) as info:
        sq.connect(path, "corpus", mode="read", cfg=cfg, budget_s=1.0)
    assert info.value.code == "STO_DB_BUSY"
    assert 0.8 < sum(clock.sleeps) <= 1.0
    clock.sleeps.clear()
    with pytest.raises(RagError):
        sq.inspect_database(path)
    assert 4.8 < sum(clock.sleeps) <= 5.0


def test_one_write_open_spends_one_budget__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`inspect_database` succeeds after 4.5 s of retries; `connect`'s first settings
    statement then fails for good. The open gives up within one 5 s budget, not two (R2-F4)."""
    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = record.path / "corpus.db"
    flaky = _flaky_settings(_io_error, times=10**6)
    real = sqlite3.connect
    started = clock.now

    def fake(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if database != ":memory:":
            if clock.now - started < 4.5:
                raise _io_error()
            kwargs["factory"] = flaky
        return real(database, *args, **kwargs)

    monkeypatch.setattr(sq.sqlite3, "connect", fake)
    with pytest.raises(RagError) as info:
        Migrator("corpus").open_for_write(
            db, cfg.snapshot(), backup_dir=record.path / "migrations-backup"
        )
    assert (info.value.code, info.value.detail) == ("STO_DB_BUSY", {"reason": "open_failed"})
    assert flaky.instances  # the connect was reached: inspect_database had succeeded
    assert 4.5 <= sum(clock.sleeps) <= sq.REOPEN_BUDGET_S


@pytest.mark.parametrize("migrate", [True, False], ids=["ordinary", "report-only"])
def test_one_read_open_spends_one_budget__STO_341(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch, migrate: bool
) -> None:
    """`open_for_read`: `inspect_database` succeeds after 4.5 s of retries; `connect`'s first
    settings statement then fails for good. The open gives up within one 5 s budget, not two
    (review FB1-F3). The corpus has no `-wal`, so the report-only probe reads the header."""
    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = record.path / "corpus.db"
    assert not Path(f"{db}-wal").exists()
    flaky = _flaky_settings(_io_error, times=10**6, statement="busy_timeout")
    real = sqlite3.connect
    started = clock.now

    def fake(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if database != ":memory:":
            if clock.now - started < 4.5:
                raise _io_error()
            kwargs["factory"] = flaky
        return real(database, *args, **kwargs)

    monkeypatch.setattr(sq.sqlite3, "connect", fake)
    with pytest.raises(RagError) as info:
        Migrator("corpus").open_for_read(db, cfg.snapshot(), migrate=migrate)
    assert (info.value.code, info.value.detail) == ("STO_DB_BUSY", {"reason": "open_failed"})
    assert flaky.instances  # the connect was reached: inspect_database had succeeded
    assert 4.5 <= sum(clock.sleeps) <= sq.REOPEN_BUDGET_S


def test_report_only_probe_shares_the_read_budget__STO_341__STO_253(
    data_home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report-only read through a `-wal`: the version probe succeeds after 4.5 s of
    retries, and every later open fails. The probe, `inspect_database` and `connect` spend one
    5 s budget together, so the open gives up within 5 s, not 9.5 (review FB1-F3)."""
    record, cfg, writer, _db_path = _corpus_with_wal(data_home)
    real = sqlite3.connect
    started = clock.now
    succeeded: list[str] = []

    def fake(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if database != ":memory:":
            if clock.now - started < 4.5 or succeeded:
                raise _io_error()
            succeeded.append(str(database))
        return real(database, *args, **kwargs)

    try:
        monkeypatch.setattr(sq.sqlite3, "connect", fake)
        with pytest.raises(RagError) as info:
            SqliteCorpusStore.open(record, "read", cfg, migrate=False)
    finally:
        monkeypatch.undo()
        writer.close()
    assert (info.value.code, info.value.detail) == ("STO_DB_BUSY", {"reason": "open_failed"})
    assert len(succeeded) == 1 and "mode=ro" in succeeded[0]  # the one success was the probe
    assert 4.5 <= sum(clock.sleeps) <= sq.REOPEN_BUDGET_S


# --- the probe beside other opens of this process (review FB1-F1) ---------------------------


_CRASHED_WRITER = """
import os, sqlite3, sys
conn = sqlite3.connect(sys.argv[1], isolation_level=None)
assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
conn.execute("PRAGMA wal_autocheckpoint = 0")
conn.execute("INSERT INTO corpus_meta (key, value) VALUES ('crashed', '1')")
sys.stdout.write("written\\n")
sys.stdout.flush()
os._exit(0)
"""


def _held_probe() -> tuple[type[sqlite3.Connection], threading.Event, threading.Event]:
    """A connection class whose `close` says it was reached, then waits for a release."""
    reached, release = threading.Event(), threading.Event()

    class Held(sqlite3.Connection):
        def close(self) -> None:
            reached.set()
            release.wait(60)
            super().close()

    return Held, reached, release


@pytest.mark.process
def test_probe_never_makes_another_open_read_only__STO_253__STO_341(data_home: Path) -> None:
    """A corpus whose last writer died (its `-wal` not empty) and no connection to it open in
    this process. A report-only read's version probe is held open while this thread opens the
    corpus for writing and for reading; then the probe closes, and a second writer opens while
    that reader is still open. Both writers write (review FB1-F1: a probe with a read-only
    `-shm` made every connection opened beside it read-only for its life)."""
    registry, cfg = make_registry(data_home)
    record = registry.create_corpus("alpha")
    db = record.path / "corpus.db"
    result = subprocess.run(
        [sys.executable, "-c", _CRASHED_WRITER, str(db)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0 and result.stdout.strip() == "written", result.stderr
    assert Path(f"{db}-wal").stat().st_size > 0

    held, reached, release = _held_probe()
    real = sqlite3.connect
    probes: list[str] = []

    def connect(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if kwargs.get("uri") and "mode=ro" in str(database) and not probes:
            probes.append(str(database))
            kwargs["factory"] = held
        return real(database, *args, **kwargs)

    errors: list[BaseException] = []

    def report_only_read() -> None:
        try:
            SqliteCorpusStore.open(record, "read", cfg, migrate=False).close()
        except BaseException as exc:  # reported by the main thread
            errors.append(exc)

    stores: list[SqliteCorpusStore] = []
    reader: sqlite3.Connection | None = None
    thread = threading.Thread(target=report_only_read, daemon=True)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sq.sqlite3, "connect", connect)
        thread.start()
        try:
            assert reached.wait(60), "the probe connection was never opened"
            first = SqliteCorpusStore.open(record, "write", cfg)
            stores.append(first)
            reader = sq.connect(db, "corpus", mode="read", cfg=cfg.snapshot())
            release.set()
            thread.join(60)
            assert not thread.is_alive() and errors == []
            with first.write(name="beside-the-probe") as txn:
                txn.execute("INSERT INTO corpus_meta (key, value) VALUES ('first', '1')")
            # A writer opened after the probe closed, while the reader opened beside it is open.
            second = SqliteCorpusStore.open(record, "write", cfg)
            stores.append(second)
            with second.write(name="after-the-probe") as txn:
                txn.execute("INSERT INTO corpus_meta (key, value) VALUES ('second', '1')")
            rows = reader.execute(
                "SELECT key FROM corpus_meta WHERE key IN ('crashed', 'first', 'second')"
                " ORDER BY key"
            ).fetchall()
            assert rows == [("crashed",), ("first",), ("second",)]
        finally:
            release.set()
            thread.join(60)
            if reader is not None:
                reader.close()
            for store in stores:
                store.close()
    assert len(probes) == 1


# --- the failed attempt of a running job (STO-341, STO-166) --------------------------------


@pytest.fixture
def allow_all_leases() -> Iterator[None]:
    """A verifier that accepts every token, so only the SQL fence decides."""
    set_lease_verifier(lambda token: True)
    yield
    set_lease_verifier(None)


class Queue:
    def __init__(self, data_home: Path) -> None:
        self.registry, self.cfg = make_registry(data_home, data__worker__max_crash_resumes=3)
        self.record = self.registry.create_corpus("alpha")
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.queue = SqliteJobQueue(self.store, self.cfg)

    def token(self, generation: int) -> LeaseToken:
        return LeaseToken(self.record.corpus_uid, "wk_test", generation)

    def sql(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def exec(self, sql: str, params: tuple = ()) -> None:
        with self.store.write(name="test.sql") as txn:
            txn.execute(sql, params)

    def digest(self) -> list[tuple]:
        names = [
            r[0]
            for r in self.sql(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
                " AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return [(n, sorted(map(repr, self.sql(f'SELECT * FROM "{n}"')))) for n in names]

    def running(self, generation: int, kind: str = "ingest") -> str:
        self.queue.enqueue(kind, {}, "free")
        job = self.queue.claim_next(self.token(generation), kinds=[kind])
        assert job is not None
        return job.job_id


@pytest.fixture
def jobs(data_home: Path, allow_all_leases: None) -> Iterator[Queue]:
    q = Queue(data_home)
    try:
        yield q
    finally:
        q.store.close()


MESSAGE = "The database could not be opened (SQLITE_IOERR_FSTAT)."


def test_open_failure_requeue_counts_crash_resumes__STO_341__STO_166(jobs: Queue) -> None:
    jobs.queue.requeue_orphaned(jobs.token(1))
    job_id = jobs.running(1)

    state = jobs.queue.requeue_after_open_failure(
        jobs.token(1), job_id, message=MESSAGE, subject_kind="document", subject="doc_1"
    )
    assert state == "queued"
    job = jobs.queue.get(job_id)
    assert (job.state, job.crash_resumes, job.lease_holder, job.lease_generation) == (
        "queued", 1, None, None,
    )  # fmt: skip
    assert job.attempts == 1  # a claim counts attempts; the open failure counts crash_resumes
    letters = jobs.sql(
        "SELECT kind, subject, step, error_code, message, attempts, job_id, state FROM dead_letters"
    )
    assert letters == [("document", "doc_1", "open", "STO_DB_BUSY", MESSAGE, 1, job_id, "open")]

    # At data.worker.max_crash_resumes (3) the job fails with STO_DB_BUSY and the message.
    jobs.exec("UPDATE jobs SET crash_resumes = 2 WHERE job_id = ?", (job_id,))
    again = jobs.queue.claim_next(jobs.token(1))
    assert again is not None and again.job_id == job_id
    state = jobs.queue.requeue_after_open_failure(
        jobs.token(1), job_id, message=MESSAGE, subject_kind="document", subject="doc_1"
    )
    assert state == "failed"
    failed = jobs.queue.get(job_id)
    assert failed.state == "failed"
    assert failed.crash_resumes == 3
    assert failed.error_code == "STO_DB_BUSY"
    assert failed.finished_at is not None
    assert jobs.sql("SELECT error_message FROM jobs WHERE job_id = ?", (job_id,)) == [(MESSAGE,)]
    # The final state writes its run report (STO-168), which lists the dead letter (MST-093).
    reports = jobs.sql("SELECT report_json FROM run_reports WHERE job_id = ?", (job_id,))
    assert len(reports) == 1 and "doc_1" in reports[0][0]
    # The repeat failure of the same (kind, subject, step) updates its row (STO-167).
    assert jobs.sql("SELECT count(*), max(attempts) FROM dead_letters") == [(1, 2)]

    # A token of an older generation changes no row and raises LeaseLost (STO-197).
    jobs.queue.requeue_orphaned(jobs.token(2))
    other = jobs.running(2, kind="embed")
    before = jobs.digest()
    with pytest.raises(LeaseLost):
        jobs.queue.requeue_after_open_failure(
            jobs.token(1), other, message=MESSAGE, subject_kind="document", subject="doc_2"
        )
    assert jobs.digest() == before

    # A job with no subject writes no dead letter.
    state = jobs.queue.requeue_after_open_failure(jobs.token(2), other, message=MESSAGE)
    assert state == "queued"
    assert jobs.queue.get(other).crash_resumes == 1
    assert jobs.sql("SELECT count(*) FROM dead_letters") == [(1,)]


def test_open_failure_requeue_applies_pending_control__STO_341__STO_164(jobs: Queue) -> None:
    jobs.queue.requeue_orphaned(jobs.token(1))
    cancelled = jobs.running(1, kind="a")
    jobs.queue.set_control(cancelled, "cancel")
    assert jobs.queue.requeue_after_open_failure(jobs.token(1), cancelled, message=MESSAGE) == (
        "cancelled"
    )
    job = jobs.queue.get(cancelled)
    assert (job.state, job.control, job.crash_resumes) == ("cancelled", "none", 1)
    assert jobs.sql("SELECT count(*) FROM run_reports WHERE job_id = ?", (cancelled,)) == [(1,)]

    paused = jobs.running(1, kind="b")
    jobs.queue.set_control(paused, "pause")
    assert jobs.queue.requeue_after_open_failure(jobs.token(1), paused, message=MESSAGE) == (
        "paused"
    )
    job = jobs.queue.get(paused)
    assert (job.state, job.control, job.pause_reason, job.crash_resumes) == (
        "paused", "none", "deferred", 1,
    )  # fmt: skip

    # At the crash limit a pause request gives way to the failure; a cancel never does.
    limit_pause = jobs.running(1, kind="c")
    jobs.exec("UPDATE jobs SET crash_resumes = 2 WHERE job_id = ?", (limit_pause,))
    jobs.queue.set_control(limit_pause, "pause")
    assert (
        jobs.queue.requeue_after_open_failure(jobs.token(1), limit_pause, message=MESSAGE)
        == "failed"
    )
    limit_cancel = jobs.running(1, kind="d")
    jobs.exec("UPDATE jobs SET crash_resumes = 2 WHERE job_id = ?", (limit_cancel,))
    jobs.queue.set_control(limit_cancel, "cancel")
    assert (
        jobs.queue.requeue_after_open_failure(jobs.token(1), limit_cancel, message=MESSAGE)
        == "cancelled"
    )


# --- the kill test (STO-341) ---------------------------------------------------------------


def test_wait_for_names_what_it_waited_for__STO_341() -> None:
    ticks: list[int] = []
    wait_for(lambda: (ticks.append(1), len(ticks) >= 3)[1], timeout=5, what="x", interval=0.001)
    assert len(ticks) == 3
    with pytest.raises(AssertionError, match="the epoch to rise"):
        wait_for(lambda: False, timeout=0.05, what="the epoch to rise", interval=0.01)


def _epoch(path: Path, cfg: Any) -> int:
    conn = sq.connect(path, "corpus", mode="read", cfg=cfg)
    try:
        return int(conn.execute("SELECT epoch FROM index_epoch").fetchone()[0])
    finally:
        conn.close()


def _risen(writer: Any, path: Path, cfg: Any, start: int) -> bool:
    """The writer has raised the epoch by 20 or more; fail at once if it has ended."""
    if writer.poll() is not None:
        raise AssertionError(f"the writer ended early: {writer.stderr.read()[-2000:]}")
    return _epoch(path, cfg) >= start + 20


@pytest.mark.process
@pytest.mark.slow
def test_open_right_after_killing_a_writer__STO_341(
    data_home: Path,
    caplog: pytest.LogCaptureFixture,
    record_property: Callable[[str, object], None],
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)
    registry, cfg = make_registry(data_home)
    snap = cfg.snapshot()
    retries: list[int] = []
    # The first open after the kill is a write open, an ordinary read or a report-only read:
    # the read opens start with the version probe, which reads through the `-wal` (FB-1).
    modes = ("write", "read", "report")
    for _round in range(6):
        mode = modes[_round % len(modes)]
        # A fresh corpus each round: `maint_writer` names its dead letters from zero, and the
        # open after the kill is then the first open of that database since the crash.
        corpus_id = f"round{_round}"
        path = registry.create_corpus(corpus_id).path / "corpus.db"
        start = _epoch(path, snap)
        caplog.clear()
        writer = run_py("maint_writer", str(data_home), corpus_id)
        store: SqliteCorpusStore | None = None
        try:
            assert read_line(writer) == "ready"
            wait_for(
                lambda writer=writer, path=path, start=start: _risen(writer, path, snap, start),
                timeout=60,
                what="the writer to commit 20 transactions",
            )
            stop(writer)  # kills the venv launcher's child interpreter too (Windows)
            assert Path(f"{path}-wal").stat().st_size > 0  # the probe takes its WAL branch
            caplog.clear()
            began = time.monotonic()
            store = SqliteCorpusStore.open(
                registry.get_corpus(corpus_id),
                "write" if mode == "write" else "read",
                cfg,
                migrate=mode != "report",
            )
            # STO-341's budgets plus a margin for slow runners: a write open and a report-only
            # read spend one budget; an ordinary read spends two, its version probe's and
            # `open_for_read`'s (FB-1 deviation 4, review FB1-F2).
            budgets = 2 if mode == "read" else 1
            assert time.monotonic() - began < budgets * sq.REOPEN_BUDGET_S + 5.0
            if mode == "write":
                with store.write(name="after-kill") as txn:
                    txn.execute(
                        "INSERT INTO dead_letters (kind, subject, step, error_code, message,"
                        " first_seen_at, last_seen_at)"
                        " VALUES ('document', ?, 'parse', 'X', 'm', ?, ?)",
                        (f"after-kill-{_round}", NOW, NOW),
                    )
                    store.bump_epoch(txn, "ingest")
                assert _epoch(path, snap) >= start + 21
            else:
                with store.read() as txn:
                    assert int(txn.query("SELECT epoch FROM index_epoch")[0][0]) >= start + 20
            opened = [r for r in _sto_records(caplog, logging.INFO) if "retries" in r.getMessage()]
            retries.append(int(opened[0].args[-1]) if opened else 0)  # type: ignore[index]
        finally:
            stop(writer)
            if store is not None:
                store.close()
    record_property("reopen_retries", ",".join(map(str, retries)))
    assert len(retries) == 6
