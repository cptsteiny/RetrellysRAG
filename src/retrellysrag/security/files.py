"""Creation of directories and files the plugin owns (SEC-220).

On POSIX systems every directory the plugin creates is mode `0700` and every file `0600`,
whatever the umask: each is created with the requested mode, which the umask can only narrow,
and then set to it exactly with `chmod` or `fchmod`, so it is never wider at any moment. The
umask is never changed: it is process-wide, and clearing it while other threads create files
would widen their modes. A path that already exists is left as it is (SEC-222). On Windows the
mode calls are skipped: the access list is inherited (SEC-221).

Every module creates a new path through these two functions (spec 15 section 21).
`data.permissions.enforce` (SEC-222) wraps them in a later phase.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

DIR_MODE = 0o700
FILE_MODE = 0o600
_POSIX = sys.platform != "win32"


def private_dir(path: Path) -> Path:
    """Create ``path`` and its missing parents, each with mode `0700`; an existing directory
    is fine and keeps its mode. A file at ``path`` raises `FileExistsError`."""
    path = Path(path)
    missing: list[Path] = []
    current = path
    while not os.path.lexists(current):
        missing.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    for directory in reversed(missing):
        try:
            os.mkdir(directory, DIR_MODE)
        except FileExistsError:
            if not directory.is_dir():
                raise
            continue  # created by another thread or process meanwhile: not ours to change
        if _POSIX:
            os.chmod(directory, DIR_MODE)
    if not path.is_dir():
        raise FileExistsError(f"not a directory: {path.name}")
    return path


def private_file(path: Path) -> Path:
    """Create an empty file at ``path`` with mode `0600` if none exists; an existing file is
    left alone.

    The parent directory must exist. Creation is exclusive, so two callers racing to create
    the file never truncate one another.
    """
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
    except FileExistsError:
        return path
    try:
        if _POSIX:
            os.fchmod(fd, FILE_MODE)
    finally:
        os.close(fd)
    return path
