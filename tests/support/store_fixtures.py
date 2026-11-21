"""Shared pieces of the registry, corpus store and epoch tests (M0 plan Task 14)."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from retrellysrag.config.process import ProcessSettings, resolve_process_settings
from retrellysrag.config.service import ConfigService
from retrellysrag.storage.registry import SqliteRegistry
from tests.support.db_fixtures import config_service


def settings_for(data_home: Path) -> ProcessSettings:
    return resolve_process_settings({"data_home": str(data_home)}, {}, role="cli")


def make_registry(data_home: Path, **overrides: object) -> tuple[SqliteRegistry, ConfigService]:
    """A registry on `data_home`; `overrides` are user config values (`__` for `.`)."""
    cfg = config_service(data_home)
    for key, value in overrides.items():
        cfg.write_user(key.replace("__", "."), value, actor="test")
    return SqliteRegistry(settings_for(data_home), cfg), cfg


def tree_digest(directory: Path) -> str:
    """SHA-256 over every relative file name and its bytes, in sorted order."""
    digest = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        digest.update(path.relative_to(directory).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


@contextmanager
def read_only_file(path: Path) -> Iterator[None]:
    """Make `path` read-only (POSIX mode bits; the read-only attribute on Windows)."""
    mode = path.stat().st_mode
    os.chmod(path, stat.S_IREAD)
    try:
        yield
    finally:
        os.chmod(path, mode | stat.S_IWRITE)
