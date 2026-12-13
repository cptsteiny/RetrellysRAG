"""Shared pieces of the registry, corpus store and epoch tests (M0 plan Task 14).

`make_registry` and `make_corpus` copy the template databases of `db_fixtures` instead of
migrating (I1 plan choice 6); `make_corpus` writes the copy's own identity and registry row.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from retrellysrag.config.process import ProcessSettings, resolve_process_settings
from retrellysrag.config.service import ConfigService
from retrellysrag.model.ids import uuid7
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import utc_now
from retrellysrag.security.files import private_dir
from retrellysrag.storage.corpus import CORPUS_SUBDIRS
from retrellysrag.storage.oslock import long_path
from retrellysrag.storage.registry import SqliteRegistry, validate_corpus_id
from tests.support.db_fixtures import config_service, seed_database


def settings_for(data_home: Path) -> ProcessSettings:
    return resolve_process_settings({"data_home": str(data_home)}, {}, role="cli")


def make_registry(data_home: Path, **overrides: object) -> tuple[SqliteRegistry, ConfigService]:
    """A registry on `data_home`; `overrides` are user config values (`__` for `.`)."""
    cfg = config_service(data_home)
    for key, value in overrides.items():
        cfg.write_user(key.replace("__", "."), value, actor="test")
    seed_database("registry", data_home / "registry.db")  # a copy; the registry finds it current
    return SqliteRegistry(settings_for(data_home), cfg), cfg


def make_corpus(registry: SqliteRegistry, corpus_id: str) -> CorpusRecord:
    """What `registry.create_corpus` makes, from a copy of the corpus template: the directory
    and its subdirectories, `corpus.db` with this corpus's own `corpus_uid`, `corpus_id` and
    `created_at`, and the registry row with the copy's own path (STO-017)."""
    validate_corpus_id(corpus_id)
    directory = registry.data_home / "corpora" / corpus_id
    if directory.exists():
        raise FileExistsError(f"a corpus directory is already there: {corpus_id}")
    registry._check_dir(directory)  # the checks and the creation `create_corpus` makes
    for name in CORPUS_SUBDIRS:
        private_dir(directory / name)
    database = directory / "corpus.db"
    seed_database("corpus", database)
    uid, now = str(uuid7()), utc_now()
    conn = sqlite3.connect(long_path(database), isolation_level=None)
    try:
        conn.executemany(
            "INSERT INTO corpus_meta (key, value) VALUES (?, ?)",
            [
                ("corpus_uid", uid),
                ("corpus_id", corpus_id),
                ("created_at", now),
                ("sizing_tokenizer", "chars4"),  # what `create_corpus` records with no tokenizer
            ],
        )
    finally:
        conn.close()
    record = CorpusRecord(uid, corpus_id, directory, "home", "active", now, now)
    registry._insert_corpus_row(record)  # the registry's own duplicate checks and write bound
    return record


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
