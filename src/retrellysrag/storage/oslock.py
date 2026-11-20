"""Operating-system file locks (STO-193) and extended-length Windows paths (STO-014).

`OsLock` wraps the OS-level class of the `filelock` library (`flock` on POSIX, `LockFileEx` on
Windows). It is the only place that library is used (MST-041). The pitfalls of STO-193:

* (a) never the library's soft lock, which leaves stale files after a crash: the wrapped lock is
  created with `fallback_to_soft=False`, so a system without `flock` raises instead;
* (b) the lock file is only ever locked, never read or written;
* (c) one `OsLock` per path per process (`lock_for`), usable from any thread
  (`thread_local=False`);
* (d) the file is left in place, and a failed removal on release is ignored.

An `OsLock` is not reentrant: acquiring a lock the object already holds keeps the single hold,
and `release` frees it whatever the number of acquisitions.
"""

from __future__ import annotations

import ntpath
import os
import sys
import threading
from pathlib import Path

import filelock

_POLL_INTERVAL_S = 0.01


class OsLock:
    """An exclusive OS lock on one file."""

    def __init__(self, path: Path, *, thread_local: bool = False) -> None:
        self._path = Path(path)
        self._lock = filelock.FileLock(
            self._path,
            mode=0o600,
            thread_local=thread_local,
            poll_interval=_POLL_INTERVAL_S,
            fallback_to_soft=False,
            preserve_lock_file=True,
        )
        self._mutex = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def held(self) -> bool:
        """True while this object holds the lock."""
        return bool(self._lock.is_locked)

    def try_acquire(self) -> bool:
        """Take the lock without waiting. True if this object holds it afterwards."""
        return self._acquire(blocking=False, timeout_s=0.0)

    def acquire(self, timeout_s: float) -> bool:
        """Wait up to `timeout_s` seconds (negative: no limit). True if the lock is held."""
        return self._acquire(blocking=True, timeout_s=timeout_s)

    def _acquire(self, *, blocking: bool, timeout_s: float) -> bool:
        with self._mutex:
            if self._lock.is_locked:
                return True
            try:
                self._lock.acquire(timeout=timeout_s, blocking=blocking)
            except filelock.Timeout:
                return False
            return True

    def release(self) -> None:
        """Release the lock. A failure to remove or close the file is ignored (STO-193 d)."""
        with self._mutex:
            if not self._lock.is_locked:
                return
            try:
                self._lock.release(force=True)
            except OSError:
                if self._lock.is_locked:
                    raise


_registry: dict[str, OsLock] = {}
_registry_mutex = threading.Lock()


def _key(path: Path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def lock_for(path: Path) -> OsLock:
    """The one `OsLock` of this process for `path` (STO-193 c)."""
    key = _key(path)
    with _registry_mutex:
        lock = _registry.get(key)
        if lock is None:
            lock = _registry[key] = OsLock(Path(path))
        return lock


def extended_windows_path(path: str) -> str:
    """The extended-length form of a Windows path: `\\\\?\\C:\\...` or `\\\\?\\UNC\\server\\...`.

    The path is made absolute and normalized first, because the prefix switches Windows off its
    own normalization. A path already in extended form is returned unchanged.
    """
    if path.startswith("\\\\?\\"):
        return path
    absolute = ntpath.abspath(path)
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def long_path(path: Path) -> str:
    """STO-014: on Windows the extended-length string of `path`; elsewhere `str(path)`."""
    if sys.platform == "win32":
        return extended_windows_path(str(path))
    return str(path)
