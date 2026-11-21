"""The open-file limit (STO-235, D-102 b).

A host started from the macOS Dock gives its child processes a soft limit of 256 open files,
which several open corpora (a database, its WAL files, mapped vector files and a lock file
each) can exhaust. The server process, the worker loop and the CLI call `raise_open_file_limit`
once at start. Windows has no such limit for these handles and the call does nothing there.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger("retrellysrag.storage.limits")

__all__ = ["raise_open_file_limit"]

_UNLIMITED = 1 << 20  # the soft limit asked for when the hard limit is unlimited
_MACOS_OPEN_MAX = 10240  # OPEN_MAX of macOS, used when `kern.maxfilesperproc` cannot be read


def _get() -> tuple[int, int]:
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    return soft, hard


def _set(soft: int, hard: int) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def _system_cap() -> int | None:
    """The system's per-process maximum: `kern.maxfilesperproc` on macOS, none elsewhere."""
    if sys.platform != "darwin":
        return None
    try:
        import ctypes

        value = ctypes.c_int(0)
        size = ctypes.c_size_t(ctypes.sizeof(value))
        libc = ctypes.CDLL(None)
        found = libc.sysctlbyname(
            b"kern.maxfilesperproc", ctypes.byref(value), ctypes.byref(size), None, 0
        )
        if found == 0 and value.value > 0:
            return int(value.value)
    except (OSError, AttributeError, ValueError):
        pass
    return _MACOS_OPEN_MAX


def raise_open_file_limit() -> tuple[int, int]:
    """Raise the soft limit on open files to the hard limit, capped at the system maximum.

    Returns `(old, new)` soft limits. The limit is never lowered and the hard limit is never
    changed. A refused raise is logged at warning and returns `(old, old)`. On Windows nothing
    is done and `(0, 0)` is returned.
    """
    if sys.platform == "win32":
        return (0, 0)
    soft, hard = _get()
    target = _UNLIMITED if hard < 0 else hard  # a negative value is RLIM_INFINITY
    cap = _system_cap()
    if cap is not None:
        target = min(target, cap)
    if soft < 0 or target <= soft:  # already unlimited, or already high enough
        return (soft, soft)
    try:
        _set(target, hard)
    except (ValueError, OSError):
        log.warning("the open-file limit could not be raised from %d", soft)
        return (soft, soft)
    log.info("open-file limit raised from %d to %d", soft, target)
    return (soft, target)
