"""Durable file writes: full flush on macOS, directory sync and the file retry rule (STO-140).

`os.fsync` does not flush the drive's cache on macOS; `fcntl(F_FULLFSYNC)` does (macOS audit T2,
spec 02 open point 10 (e)).
"""

from __future__ import annotations

import errno
import os
import random
import sys
import time
from pathlib import Path

try:
    import fcntl as _fcntl
except ImportError:  # Windows
    _fcntl = None  # type: ignore[assignment]

# `F_FULLFSYNC` exists only on macOS.
_FULL_FSYNC: int | None = getattr(_fcntl, "F_FULLFSYNC", None) if sys.platform == "darwin" else None

_UNSUPPORTED = frozenset({errno.EINVAL, errno.ENOTSUP, errno.ENOTTY})

# The file retry rule (STO-140): 5 retries [CAL] with random 50 to 200 ms [CAL] delays.
REPLACE_RETRIES = 5
REPLACE_DELAY_RANGE_S = (0.05, 0.2)

_sleep = time.sleep


def fsync_file(fd: int) -> None:
    """Flush file contents to stable storage; on macOS a full drive-cache flush."""
    if _FULL_FSYNC is not None and _fcntl is not None:
        try:
            _fcntl.fcntl(fd, _FULL_FSYNC)
            return
        except OSError as exc:
            if exc.errno not in _UNSUPPORTED:
                raise
    os.fsync(fd)


def fsync_dir(path: Path) -> None:
    """Flush a directory's entries (a new name or a rename). No-op on Windows."""
    if sys.platform == "win32":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        try:
            fsync_file(fd)
        except OSError as exc:
            if exc.errno not in _UNSUPPORTED:
                raise
    finally:
        os.close(fd)


def replace_with_retry(src: Path, dst: Path) -> None:
    """`os.replace(src, dst)`, retrying a sharing error (`PermissionError`) as STO-140 says."""
    for attempt in range(REPLACE_RETRIES + 1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == REPLACE_RETRIES:
                raise
            _sleep(random.uniform(*REPLACE_DELAY_RANGE_S))
