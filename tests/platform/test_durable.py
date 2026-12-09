"""Durable write and retry tests (M0 plan Task 7; STO-140, STO-113; spec 02 open point 10 (c))."""

from __future__ import annotations

import errno
import os
import random
import sys
from collections import Counter
from pathlib import Path

import pytest

from retrellysrag.storage import durable
from tests.support.procs import finish, read_line, run_py, send_line, stop

WINDOWS = sys.platform == "win32"
MACOS = sys.platform == "darwin"


class _FakeFcntl:
    """Stands in for the `fcntl` module: records calls and optionally raises."""

    def __init__(self, error: OSError | None = None) -> None:
        self.calls: list[tuple[int, int]] = []
        self.error = error

    def fcntl(self, fd: int, command: int) -> int:
        self.calls.append((fd, command))
        if self.error is not None:
            raise self.error
        return 0


def test_full_fsync_on_macos__STO_140(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    synced: list[int] = []
    real_fsync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    path = tmp_path / "data home é" / "f.bin"
    path.parent.mkdir()
    with open(path, "wb") as f:
        f.write(b"x")
        f.flush()
        if MACOS:
            import fcntl

            calls: list[tuple[int, int]] = []
            real_fcntl = fcntl.fcntl
            monkeypatch.setattr(
                fcntl,
                "fcntl",
                lambda fd, cmd, *a: (calls.append((fd, cmd)), real_fcntl(fd, cmd, *a))[1],
            )
            durable.fsync_file(f.fileno())
            assert calls == [(f.fileno(), fcntl.F_FULLFSYNC)]
            assert synced == []
        else:
            durable.fsync_file(f.fileno())
            assert synced == [f.fileno()]


def test_full_fsync_command_used_when_available__STO_140(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeFcntl()
    monkeypatch.setattr(durable, "_fcntl", fake)
    monkeypatch.setattr(durable, "_FULL_FSYNC", 51)
    synced: list[int] = []
    monkeypatch.setattr(os, "fsync", synced.append)
    durable.fsync_file(7)
    assert fake.calls == [(7, 51)]
    assert synced == []


@pytest.mark.parametrize("code", [errno.EINVAL, errno.ENOTSUP])
def test_full_fsync_falls_back_to_fsync__STO_140(
    code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _FakeFcntl(OSError(code, "not supported"))
    monkeypatch.setattr(durable, "_fcntl", fake)
    monkeypatch.setattr(durable, "_FULL_FSYNC", 51)
    synced: list[int] = []
    monkeypatch.setattr(os, "fsync", synced.append)
    durable.fsync_file(7)
    assert fake.calls == [(7, 51)]
    assert synced == [7]


def test_full_fsync_other_errors_propagate__STO_140(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(durable, "_fcntl", _FakeFcntl(OSError(errno.EIO, "disk error")))
    monkeypatch.setattr(durable, "_FULL_FSYNC", 51)
    with pytest.raises(OSError) as info:
        durable.fsync_file(7)
    assert info.value.errno == errno.EIO


def _recording_fsync_file(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Wrap `fsync_file`: record the inode of each descriptor it is given, then flush for real."""
    inodes: list[int] = []
    real = durable.fsync_file

    def record(fd: int) -> None:
        inodes.append(os.fstat(fd).st_ino)
        real(fd)

    monkeypatch.setattr(durable, "fsync_file", record)
    return inodes


def test_fsync_dir_syncs_the_directory_itself__STO_140(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "data home é" / "ab"
    directory.mkdir(parents=True)
    opened: list[object] = []
    real_open = os.open
    monkeypatch.setattr(os, "open", lambda *a, **k: (opened.append(a[0]), real_open(*a, **k))[1])
    inodes = _recording_fsync_file(monkeypatch)
    durable.fsync_dir(directory)  # a real directory: no error on any system
    if WINDOWS:  # a no-op: nothing is opened or flushed
        assert opened == [] and inodes == []
    else:  # the descriptor flushed is the directory's own, not its parent's
        assert inodes == [directory.stat().st_ino]
        assert inodes != [directory.parent.stat().st_ino]


def test_fsync_dir_ignores_only_unsupported_filesystems__STO_140(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fds: list[int] = []
    closed: list[int] = []
    real_close = os.close
    monkeypatch.setattr(os, "close", lambda fd: (closed.append(fd), real_close(fd))[1])

    def refuse(code: int):  # type: ignore[no-untyped-def]
        def raiser(fd: int) -> None:
            fds.append(fd)
            raise OSError(code, "refused")

        return raiser

    if WINDOWS:  # a no-op whatever the filesystem says
        monkeypatch.setattr(durable, "fsync_file", refuse(errno.EIO))
        durable.fsync_dir(tmp_path)
        assert fds == []
        return
    for code in sorted(durable._UNSUPPORTED):  # an unsupported filesystem is not an error
        monkeypatch.setattr(durable, "fsync_file", refuse(code))
        durable.fsync_dir(tmp_path)
    assert len(fds) == len(durable._UNSUPPORTED) >= 3
    monkeypatch.setattr(durable, "fsync_file", refuse(errno.EIO))  # any other error propagates
    with pytest.raises(OSError) as info:
        durable.fsync_dir(tmp_path)
    assert info.value.errno == errno.EIO
    # And no descriptor is left open on either path: each one `fsync_file` saw was closed. (The
    # closes are counted, not probed with `fstat`: a closed number may already be reused.)
    assert not Counter(fds) - Counter(closed)


def test_replace_retries_sharing_errors__STO_140(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "data home é"
    folder.mkdir()
    dst = folder / "object"
    src = folder / "object.tmp"
    dst.write_bytes(b"old")
    src.write_bytes(b"new")
    delays: list[float] = []

    if WINDOWS:
        # A second process holds dst open without delete sharing, so the first replace fails.
        holder = run_py("replace_holder", str(dst))
        try:
            assert read_line(holder) == "open"

            def release_holder(delay: float) -> None:
                delays.append(delay)
                send_line(holder)
                assert read_line(holder) == "closed"

            monkeypatch.setattr(durable, "_sleep", release_holder)
            durable.replace_with_retry(src, dst)
            finish(holder)
        finally:
            stop(holder)
        assert len(delays) == 1
    else:
        real_replace = os.replace
        attempts: list[int] = []

        def flaky(a: object, b: object) -> None:
            attempts.append(1)
            if len(attempts) <= 2:
                raise PermissionError(errno.EACCES, "sharing violation")
            real_replace(a, b)  # type: ignore[arg-type]

        monkeypatch.setattr(os, "replace", flaky)
        monkeypatch.setattr(durable, "_sleep", delays.append)
        durable.replace_with_retry(src, dst)
        assert len(attempts) == 3
        assert len(delays) == 2
    assert dst.read_bytes() == b"new"
    assert not src.exists()
    assert all(0.05 <= d <= 0.2 for d in delays)


def test_replace_gives_up_after_five_retries__STO_140(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[int] = []
    delays: list[float] = []

    def always_denied(a: object, b: object) -> None:
        attempts.append(1)
        raise PermissionError(errno.EACCES, "sharing violation")

    monkeypatch.setattr(os, "replace", always_denied)
    monkeypatch.setattr(durable, "_sleep", delays.append)
    with pytest.raises(PermissionError):
        durable.replace_with_retry(tmp_path / "a", tmp_path / "b")
    assert len(attempts) == 6  # the first try and five retries
    assert len(delays) == 5
    assert all(0.05 <= d <= 0.2 for d in delays)


def test_replace_does_not_retry_other_errors__STO_140(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    monkeypatch.setattr(durable, "_sleep", delays.append)
    with pytest.raises(FileNotFoundError):
        durable.replace_with_retry(tmp_path / "missing", tmp_path / "b")
    assert delays == []


def test_replace_delays_are_random_within_range__STO_140(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    monkeypatch.setattr(os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError()))
    monkeypatch.setattr(durable, "_sleep", delays.append)
    monkeypatch.setattr(durable, "random", random.Random(1))  # a local generator, not the global
    with pytest.raises(PermissionError):
        durable.replace_with_retry(tmp_path / "a", tmp_path / "b")
    assert len(set(delays)) > 1
