"""Creation of directories and files the plugin owns (SEC-220 seam).

M0 only creates. The modes `0700` and `0600` and the cleared umask arrive in M1
(spec 15, SEC-220). Every module creates a new path through these two functions
so that M1 changes one place.
"""

from __future__ import annotations

import os
from pathlib import Path


def private_dir(path: Path) -> Path:
    """Create ``path`` and its missing parents; an existing directory is fine."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def private_file(path: Path) -> Path:
    """Create an empty file at ``path`` if none exists; an existing file is left alone.

    The parent directory must exist. Creation is exclusive, so two callers racing
    to create the file never truncate one another.
    """
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    except FileExistsError:
        return path
    os.close(fd)
    return path
