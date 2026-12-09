"""OS lock and extended-length path tests (M0 plan Task 7; STO-193, STO-014)."""

from __future__ import annotations

import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

import filelock
import pytest

from retrellysrag.storage import oslock
from retrellysrag.storage.oslock import OsLock, lock_for, long_path
from tests.support.procs import (
    close_stdin,
    finish,
    read_line,
    run_py,
    send_line,
    stop,
    wait_for,
)

WINDOWS = sys.platform == "win32"
WAIT_S = 30.0  # [CAL] the bound of a condition wait: hosted runners have 2 to 4 cores
HANG_S = 30.0  # [CAL] a wait that should end in a fraction of a second has hung past this


def _lock_path(data_home: Path) -> Path:
    data_home.mkdir(parents=True, exist_ok=True)
    return data_home / "worker.lock"


def test_three_process_lock_race__STO_193(data_home: Path) -> None:
    lock_path = _lock_path(data_home)
    log_path = data_home / "race.log"
    rounds = 200
    procs = [
        run_py("lock_proc", "race", str(lock_path), str(log_path), str(rounds)) for _ in range(3)
    ]
    try:
        for proc in procs:
            assert read_line(proc) == "ready"
        for proc in procs:
            send_line(proc)
        for proc in procs:
            finish(proc, timeout=100)
    finally:
        stop(*procs)

    holder = None
    enters = 0
    pids = set()
    for line in log_path.read_text(encoding="utf-8").splitlines():
        pid, event = line.split(",")
        pids.add(pid)
        if event == "enter":
            assert holder is None, f"{pid} entered while {holder} was inside"
            holder = pid
            enters += 1
        else:
            assert holder == pid, f"{pid} left but the holder was {holder}"
            holder = None
    assert holder is None
    assert enters == 3 * rounds
    assert len(pids) == 3


def test_closing_other_handle_keeps_lock__STO_193(data_home: Path) -> None:
    lock_path = _lock_path(data_home)
    holder = run_py("lock_proc", "hold", str(lock_path), "reopen")
    try:
        assert read_line(holder) == "held"
        assert lock_for(lock_path).try_acquire() is False
        assert lock_for(lock_path).held is False
        close_stdin(holder)
        finish(holder)
        # Released at the holder's exit: this process can now take it.
        assert lock_for(lock_path).try_acquire() is True
        lock_for(lock_path).release()
    finally:
        stop(holder)


def test_lock_file_left_and_thread_shared__STO_193(data_home: Path) -> None:
    lock_path = _lock_path(data_home)
    lock = lock_for(lock_path)
    assert lock.try_acquire() is True
    assert lock.held is True

    errors: list[BaseException] = []

    def release_elsewhere() -> None:
        try:
            lock.release()
        except BaseException as exc:  # noqa: BLE001 - recorded for the assertion below
            errors.append(exc)

    thread = threading.Thread(target=release_elsewhere)
    thread.start()
    thread.join(timeout=10)
    assert errors == []
    assert lock.held is False
    # Never depend on the file being deleted (STO-193 d): it is left in place.
    assert lock_path.exists()
    # And it can be taken again from yet another thread.
    results: list[bool] = []
    thread = threading.Thread(target=lambda: results.append(lock.try_acquire()))
    thread.start()
    thread.join(timeout=10)
    assert results == [True]
    lock.release()


def test_release_ignores_failed_removal__STO_193(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = OsLock(_lock_path(data_home).with_name("other.lock"))
    assert lock.try_acquire() is True

    real_release = lock._lock.release

    def failing_release(force: bool = False) -> None:
        real_release(force=force)
        raise PermissionError("removal of the lock file failed")

    monkeypatch.setattr(lock._lock, "release", failing_release)
    lock.release()  # no exception
    assert lock.held is False


def test_uses_os_lock_never_soft_lock__STO_193(data_home: Path) -> None:
    lock = OsLock(_lock_path(data_home))
    inner = lock._lock
    assert isinstance(inner, filelock.FileLock)
    assert not isinstance(inner, filelock.SoftFileLock)
    # No silent fall back to the soft lock when the system lacks flock (STO-193 a).
    assert inner.fallback_to_soft is False


def test_one_object_per_path_per_process__STO_193(data_home: Path) -> None:
    path = _lock_path(data_home)
    assert lock_for(path) is lock_for(path)
    assert lock_for(path) is lock_for(path.parent / ".." / path.parent.name / path.name)
    assert lock_for(path) is not lock_for(path.with_name("other.lock"))


def test_acquire_times_out_and_try_acquire_is_idempotent__STO_193(data_home: Path) -> None:
    path = _lock_path(data_home)
    holder = run_py("lock_proc", "hold", str(path))
    try:
        assert read_line(holder) == "held"
        lock = lock_for(path)
        start = time.monotonic()
        assert lock.acquire(0.2) is False
        # It waited for the timeout it was given (the lower bound is the behaviour); the upper
        # bound only catches a wait that never ends.
        assert 0.15 <= time.monotonic() - start < HANG_S
        close_stdin(holder)
        finish(holder)
    finally:
        stop(holder)
    lock = lock_for(path)
    assert lock.try_acquire() is True
    assert lock.try_acquire() is True  # already held by this object: still held, one hold
    lock.release()
    assert lock.held is False


def test_lock_released_when_holder_dies__STO_193(data_home: Path) -> None:
    path = _lock_path(data_home)
    holder = run_py("lock_proc", "hold", str(path))
    try:
        assert read_line(holder) == "held"
        assert lock_for(path).try_acquire() is False
        stop(holder)  # the whole tree: on Windows the venv launcher's child holds the lock
        # The operating system frees the lock when its holder dies; how soon is the platform's
        # (a lock file is never taken as the holder's word, STO-193), so wait for the condition.
        wait_for(
            lambda: lock_for(path).try_acquire(),
            timeout=WAIT_S,
            what="the lock to be freed after its holder died",
        )
        lock_for(path).release()
    finally:
        stop(holder)


# --- extended-length paths (STO-014) ---


def test_extended_length_path_formatting__STO_014() -> None:
    fmt = oslock.extended_windows_path
    assert fmt(r"C:\data\x.db") == "\\\\?\\C:\\data\\x.db"
    assert fmt(r"C:\data\..\x.db") == "\\\\?\\C:\\x.db"
    assert fmt("C:/data/x.db") == "\\\\?\\C:\\data\\x.db"
    assert fmt(r"\\server\share\x.db") == "\\\\?\\UNC\\server\\share\\x.db"
    already = "\\\\?\\C:\\data\\x.db"
    assert fmt(already) == already


def test_extended_length_path__STO_014(tmp_path: Path) -> None:
    """SQLite and the lock open a path over 260 characters through `long_path`, on every system:
    on Windows `long_path` adds the extended-length prefix, elsewhere it must leave a path that
    still opens (a prefix on a POSIX path would not)."""
    deep = tmp_path / "data home é"
    while len(str(deep)) < 300:
        deep = deep / ("d" * 50)
    os.makedirs(long_path(deep))
    db_path = long_path(deep / "x.db")
    assert len(db_path) > 260
    if not WINDOWS:
        assert db_path == str(deep / "x.db")  # no prefix off Windows
    con = sqlite3.connect(db_path)
    try:
        con.execute("create table t (a integer)")
        con.execute("insert into t values (1)")
        con.commit()
        assert con.execute("select a from t").fetchall() == [(1,)]
    finally:
        con.close()
    lock = OsLock(Path(long_path(deep / "w.lock")))
    try:
        assert lock.try_acquire() is True
        assert lock.held is True
    finally:
        lock.release()
