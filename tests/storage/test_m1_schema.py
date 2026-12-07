"""The M1 schema, the M1 visible set, private modes and the read path of an older database
(M1 P1 Task 4).

Databases live under the `data_home` fixture path (a space and an `é`). A version-1 database
(an M0 database) is built from a scratch directory holding only the shipped `0001_base.sql`
(`m0_scripts`), then migrated by the shipped scripts.
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError, make_error
from retrellysrag.model.ids import uuid7
from retrellysrag.model.notices import NoticeLog
from retrellysrag.model.records import CorpusRecord
from retrellysrag.security import files as files_module
from retrellysrag.security.files import private_dir, private_file
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage import migrate
from retrellysrag.storage import registry as registry_module
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.oslock import OsLock, lock_for
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.sqlite import APPLICATION_ID
from tests.support.db_fixtures import config_service, snapshot
from tests.support.procs import close_stdin, finish, read_line, run_py, send_line, stop
from tests.support.schema_fixtures import (
    KEYWORD_OPTIONS_DEFAULT,
    M1_CORPUS_TABLES,
    M1_REGISTRY_TABLES,
    NOW,
    add_source,
    assert_migration_tested,
    insert,
    insert_corpus_rows_m0,
    insert_corpus_rows_m1,
    m0_scripts,
    open_db,
    sha,
    user_tables,
)
from tests.support.store_fixtures import (
    make_registry,
    read_only_file,
    settings_for,
    tree_digest,
)

POSIX = sys.platform != "win32"

M0_CORPUS_TABLES = {
    "schema_migrations",
    "corpus_meta",
    "index_epoch",
    "sources",
    "source_versions",
    "extracted_texts",
    "originals",
    "ledger_events",
    "origin_records",
    "date_candidates",
    "chunks",
    "chunk_placements",
    "chunk_regions",
    "derived_artifacts",
    "derivation_links",
    "jobs",
    "job_checkpoints",
    "run_reports",
    "dead_letters",
}
M0_VISIBLE = {
    "sources",
    "source_versions",
    "extracted_texts",
    "chunks",
    "chunk_placements",
    "chunk_regions",
    "derived_artifacts",
    "derivation_links",
}
M1_VISIBLE = {"embeddings", "embedding_spaces", "tables", "table_cells", "chunk_fts", "chunk_trgm"}


# --- helpers --------------------------------------------------------------------------------


def _code(exc: pytest.ExceptionInfo[RagError]) -> str:
    return exc.value.code


def _version(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def _meta(path: Path) -> dict[str, str]:
    conn = sqlite3.connect(path)
    try:
        return {str(k): str(v) for k, v in conn.execute("SELECT key, value FROM corpus_meta")}
    finally:
        conn.close()


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _listing(directory: Path) -> dict[str, tuple[int, int] | None]:
    """Every file (size, modification time) and directory (None) under `directory`."""
    out: dict[str, tuple[int, int] | None] = {}
    for path in sorted(directory.rglob("*")):
        name = path.relative_to(directory).as_posix()
        if path.is_dir():
            out[name] = None
        else:
            info = path.stat()
            out[name] = (info.st_size, info.st_mtime_ns)
    return out


def _file_digests(directory: Path) -> dict[str, str]:
    """The SHA-256 of every file under `directory`, by relative name."""
    return {
        path.relative_to(directory).as_posix(): _digest(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _except_shm(files: dict[str, object]) -> dict[str, object]:
    """`files` without the `-shm` entries: a report-only read may create or change the
    `-shm` index, which holds no data (spec 02 section 14 as clarified at review FB1-F1)."""
    return {name: value for name, value in files.items() if not name.endswith("-shm")}


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _build_v1_corpus(directory: Path, cfg: ConfigService, scripts_dir: Path) -> str:
    """A corpus at version 1 (the M0 schema) with its three identity rows; returns its uid."""
    directory.mkdir(parents=True)
    uid = str(uuid7())
    conn = Migrator("corpus", scripts_dir).open_for_write(
        directory / "corpus.db", cfg.snapshot(), backup_dir=directory / "migrations-backup"
    )
    try:
        conn.executemany(
            "INSERT INTO corpus_meta (key, value) VALUES (?, ?)",
            [("corpus_uid", uid), ("corpus_id", "older"), ("created_at", NOW)],
        )
    finally:
        conn.close()
    return uid


@dataclass
class Older:
    record: CorpusRecord
    cfg: ConfigService
    reg: SqliteRegistry
    db: Path


@pytest.fixture
def older(data_home: Path, tmp_path: Path) -> Older:
    """A registered corpus left at version 1."""
    reg, cfg = make_registry(data_home)
    directory = tmp_path / "older corpus é"
    _build_v1_corpus(directory, cfg, m0_scripts("corpus", tmp_path / "m0"))
    record = reg.register(directory)
    assert _version(directory / "corpus.db") == 1
    return Older(record, cfg, reg, directory / "corpus.db")


@pytest.fixture
def writable_dir_after() -> Iterator[list[Path]]:
    """Directories a test made read-only; their write bit is restored afterwards."""
    made: list[Path] = []
    yield made
    for path in made:
        os.chmod(path, 0o700)


def _count(store: SqliteCorpusStore, table: str) -> int:
    with store.read() as txn:
        return int(txn.query(f"SELECT count(*) FROM {table}")[0][0])  # noqa: S608


def _xinfo(conn: sqlite3.Connection, table: str) -> dict[str, tuple[str, int, int]]:
    """column -> (declared type, notnull, pk position)."""
    return {
        str(r[1]): (str(r[2]).upper(), int(r[3]), int(r[5]))
        for r in conn.execute(f"PRAGMA table_xinfo({table})")
    }


def _indexes(conn: sqlite3.Connection, table: str) -> set[tuple[tuple[str, ...], bool, bool]]:
    """The indexes created by `CREATE INDEX`: (columns, unique, partial)."""
    out: set[tuple[tuple[str, ...], bool, bool]] = set()
    for _seq, name, unique, origin, partial in conn.execute(f"PRAGMA index_list({table})"):
        if origin != "c":
            continue
        cols = tuple(str(r[2]) for r in conn.execute(f"PRAGMA index_info({name})"))
        out.add((cols, bool(unique), bool(partial)))
    return out


def _fks(conn: sqlite3.Connection, table: str) -> set[tuple[str, str, str]]:
    return {
        (str(r[2]), str(r[3]), str(r[4])) for r in conn.execute(f"PRAGMA foreign_key_list({table})")
    }


def _without_rowid(conn: sqlite3.Connection, table: str) -> bool:
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
    return str(sql).rstrip().upper().endswith("WITHOUT ROWID")


# The M1 corpus tables: column -> (notnull, pk position). Types are checked where they matter.
CORPUS_COLUMNS: dict[str, dict[str, tuple[int, int]]] = {
    "corpus_settings": {"key": (1, 1), "value_json": (1, 0), "updated_at": (1, 0)},
    "root_identities": {
        "name": (1, 1),
        "case_rule": (1, 0),
        "probed": (1, 0),
        "created_at": (1, 0),
    },
    "secret_findings": {
        "source_version_id": (1, 1),
        "rule_id": (1, 3),
        "rules_version": (1, 0),
        "char_start": (1, 2),
        "char_end": (1, 0),
        "line_start": (1, 0),
        "line_end": (1, 0),
    },
    "tables": {
        "source_version_id": (1, 1),
        "table_id": (1, 2),
        "n_rows": (1, 0),
        "n_cols": (1, 0),
        "page": (0, 0),
        "x0": (0, 0),
        "y0": (0, 0),
        "x1": (0, 0),
        "y1": (0, 0),
        "coord_origin": (0, 0),
        "unit": (0, 0),
        "caption": (0, 0),
    },
    "table_cells": {
        "source_version_id": (1, 1),
        "table_id": (1, 2),
        "row_idx": (1, 3),
        "col_idx": (1, 4),
        "row_span": (1, 0),
        "col_span": (1, 0),
        "text": (1, 0),
        "header_kind": (1, 0),
        "page": (0, 0),
        "x0": (0, 0),
        "y0": (0, 0),
        "x1": (0, 0),
        "y1": (0, 0),
    },
    "embedding_spaces": {
        "model_fingerprint": (1, 1),
        "state": (1, 0),
        "dim": (1, 0),
        "db_dtype": (1, 0),
        "fingerprint_json": (1, 0),
        "file_name": (0, 0),
        "file_generation": (1, 0),
        "created_at": (1, 0),
        "retired_at": (0, 0),
    },
    "embeddings": {
        "embedding_id": (0, 1),
        "model_fingerprint": (1, 0),
        "chunk_seq": (1, 0),
        "vector": (1, 0),
        "index_text_sha256": (1, 0),
        "truncated": (1, 0),
        "embedded_at": (1, 0),
        "orphaned_at": (0, 0),
    },
    "result_cache": {
        "cache_key": (1, 1),
        "home_epoch": (1, 0),
        "epochs_json": (1, 0),
        "created_at": (1, 0),
        "last_used_at": (1, 0),
        "value_z": (1, 0),
    },
    "golden_queries": {
        "golden_id": (1, 1),
        "status": (1, 0),
        "answerable": (1, 0),
        "review": (1, 0),
        "created_at": (1, 0),
        "body_json": (1, 0),
    },
    "golden_entries": {
        "golden_id": (1, 1),
        "entry_no": (1, 2),
        "source_id": (1, 0),
        "content_sha256": (1, 0),
        "span_start": (0, 0),
        "span_end": (0, 0),
        "grade": (1, 0),
        "state": (1, 0),
        "body_json": (1, 0),
    },
    "eval_records": {
        "record_id": (0, 1),
        "kind": (1, 0),
        "subject": (1, 0),
        "created_at": (1, 0),
        "stale": (1, 0),
        "body_json": (1, 0),
    },
}
CORPUS_FKS: dict[str, set[tuple[str, str, str]]] = {
    "secret_findings": {("source_versions", "source_version_id", "source_version_id")},
    "tables": {("source_versions", "source_version_id", "source_version_id")},
    "table_cells": {
        ("tables", "source_version_id", "source_version_id"),
        ("tables", "table_id", "table_id"),
    },
    "embeddings": {("embedding_spaces", "model_fingerprint", "model_fingerprint")},
    "golden_entries": {("golden_queries", "golden_id", "golden_id")},
}
CORPUS_INDEXES: dict[str, set[tuple[tuple[str, ...], bool, bool]]] = {
    "secret_findings": {(("rule_id",), False, False)},
    "embeddings": {
        (("model_fingerprint", "chunk_seq"), True, False),
        (("model_fingerprint", "index_text_sha256"), False, False),
        (("orphaned_at",), False, True),
        # partial on `orphaned_at IS NULL`: covers STO-105's non-orphan lookups (R6-F2)
        (("model_fingerprint", "chunk_seq", "truncated", "orphaned_at"), False, True),
    },
    "result_cache": {(("last_used_at",), False, False)},
    "golden_queries": {(("status",), False, False)},
    "golden_entries": {(("source_id",), False, False)},
    "eval_records": {(("kind", "subject", "created_at"), False, False)},
}


def _corpus_templates(sid: str, svid: str, n: int) -> dict[str, dict[str, object]]:
    """A valid row per M1 table, with keys made unique by `n`."""
    return {
        "corpus_settings": dict(key=f"k{n}", value_json="1", updated_at=NOW),
        "root_identities": dict(name=f"r{n}", case_rule="exact", probed=0, created_at=NOW),
        "secret_findings": dict(
            source_version_id=svid,
            rule_id="r",
            rules_version="1",
            char_start=100 + n,
            char_end=101 + n,
            line_start=1,
            line_end=1,
        ),
        "tables": dict(
            source_version_id=svid,
            table_id=f"t{n}",
            n_rows=1,
            n_cols=1,
            coord_origin="bottom-left",
            unit="px",
        ),
        "table_cells": dict(
            source_version_id=svid,
            table_id="tb_1",
            row_idx=10 + n,
            col_idx=0,
            row_span=1,
            col_span=1,
            text="",
            header_kind="column",
        ),
        "embedding_spaces": dict(
            model_fingerprint=sha(f"s{n}"),
            state="building",
            dim=1,
            db_dtype="float16",
            fingerprint_json="{}",
            created_at=NOW,
        ),
        "embeddings": dict(
            model_fingerprint=sha("fp"),
            chunk_seq=100 + n,
            vector=b"\x00\x00",
            index_text_sha256=sha("y"),
            truncated=1,
            embedded_at=NOW,
        ),
        "result_cache": dict(
            cache_key=f"c{n}",
            home_epoch=1,
            epochs_json="{}",
            created_at=NOW,
            last_used_at=NOW,
            value_z=b"z",
        ),
        "golden_queries": dict(
            golden_id=f"g{n}",
            status="retired",
            answerable=0,
            review="unreviewed",
            created_at=NOW,
            body_json="{}",
        ),
        "golden_entries": dict(
            golden_id="gq_1",
            entry_no=10 + n,
            source_id=sid,
            content_sha256=sha("x"),
            grade=1,
            state="orphaned",
            body_json="{}",
        ),
        "eval_records": dict(kind="k", subject="s", created_at=NOW, stale=1, body_json="{}"),
    }


# Each CHECK of the M1 corpus tables: (table, column, a value it refuses).
CORPUS_BAD_VALUES: list[tuple[str, str, object]] = [
    ("corpus_settings", "value_json", "not json"),
    ("root_identities", "case_rule", "upper"),
    ("root_identities", "probed", 2),
    ("secret_findings", "char_end", 0),
    ("tables", "n_rows", -1),
    ("tables", "n_cols", -1),
    ("tables", "coord_origin", "centre"),
    ("tables", "unit", "mm"),
    ("table_cells", "row_span", 0),
    ("table_cells", "col_span", 0),
    ("table_cells", "header_kind", "both"),
    ("embedding_spaces", "state", "live"),
    ("embedding_spaces", "dim", 0),
    ("embedding_spaces", "db_dtype", "int8"),
    ("embedding_spaces", "fingerprint_json", "{"),
    ("embeddings", "index_text_sha256", "abc"),
    ("embeddings", "truncated", 2),
    ("result_cache", "epochs_json", "["),
    ("golden_queries", "status", "draft"),
    ("golden_queries", "answerable", 3),
    ("golden_queries", "review", "maybe"),
    ("golden_queries", "body_json", "x"),
    ("golden_entries", "grade", 3),
    ("golden_entries", "state", "fresh"),
    ("golden_entries", "body_json", "x"),
    ("eval_records", "stale", 2),
    ("eval_records", "body_json", "x"),
]


# --- the corpus script --------------------------------------------------------------------


def test_m1_corpus_tables_and_columns__STO_257(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        assert user_tables(conn) == M0_CORPUS_TABLES | M1_CORPUS_TABLES
        assert "chunk_trgm" not in user_tables(conn)
        for table, expected in CORPUS_COLUMNS.items():
            info = _xinfo(conn, table)
            assert {c: (nn, pk) for c, (_t, nn, pk) in info.items()} == expected, table
            assert _fks(conn, table) == CORPUS_FKS.get(table, set()), table
            assert _indexes(conn, table) == CORPUS_INDEXES.get(table, set()), table
        assert _xinfo(conn, "embeddings")["embedding_id"][0] == "INTEGER"
        assert _xinfo(conn, "embeddings")["vector"][0] == "BLOB"
        assert _xinfo(conn, "result_cache")["value_z"][0] == "BLOB"
        for table in ("table_cells", "golden_entries"):
            assert _without_rowid(conn, table), table
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'embeddings'").fetchone()
        assert "AUTOINCREMENT" in str(ddl[0]).upper()
        defaults = {str(r[1]): r[4] for r in conn.execute("PRAGMA table_info(embedding_spaces)")}
        assert defaults["file_generation"] == "0"

        meta = dict(conn.execute("SELECT key, value FROM corpus_meta").fetchall())
        assert json.loads(meta["keyword_options"]) == KEYWORD_OPTIONS_DEFAULT
        assert meta["artifact_seq_high"] == "0"
        assert "keyword_rebuild_pending" not in meta

        # Every valid template inserts; each refused value is refused by a CHECK.
        sid, svid = insert_corpus_rows_m0(conn)
        insert_corpus_rows_m1(conn, sid, svid)
        for table, row in _corpus_templates(sid, svid, 1).items():
            insert(conn, table, **row)
        for n, (table, column, value) in enumerate(CORPUS_BAD_VALUES, start=2):
            row = dict(_corpus_templates(sid, svid, n)[table])
            row[column] = value
            with pytest.raises(sqlite3.IntegrityError):
                insert(conn, table, **row)
        # Each NOT NULL column of a template refuses null.
        for table, template in _corpus_templates(sid, svid, 1000).items():
            for column_name, (nn, pk) in CORPUS_COLUMNS[table].items():
                if nn and not pk and column_name in template:
                    with pytest.raises(sqlite3.IntegrityError):
                        insert(conn, table, **{**template, column_name: None})
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        conn.close()


def test_m1_triggers_refuse_writes__STO_252(data_home: Path) -> None:
    """The two triggers of the M1 script refuse writes and write no table (DAT-038, DAT-146)."""
    conn = open_db("corpus", data_home)
    try:
        sid, svid = add_source(conn)
        insert(
            conn,
            "origin_records",
            origin_id="or_kept",
            source_id=sid,
            source_version_id=svid,
            acquired_at=NOW,
            acquired_on_host="h",
        )
        insert(
            conn,
            "origin_records",
            origin_id="or_free",
            source_id=sid,
            source_version_id="sv_without_ledger",
            acquired_at=NOW,
            acquired_on_host="h",
        )
        insert(
            conn,
            "ledger_events",
            event_id="ev_1",
            at=NOW,
            source_id=sid,
            source_version_id=svid,
            kind="added",
        )
        with pytest.raises(sqlite3.IntegrityError, match="origin_records are kept"):
            conn.execute("DELETE FROM origin_records WHERE origin_id = 'or_kept'")
        conn.execute("DELETE FROM origin_records WHERE origin_id = 'or_free'")
        assert conn.execute("SELECT origin_id FROM origin_records").fetchall() == [("or_kept",)]

        insert(
            conn,
            "derived_artifacts",
            artifact_id="ar_1",
            artifact_seq=1,
            kind="table_summary",
            text_sha256=sha("t"),
            generator_kind="llm",
            parameters_json="{}",
            code_version="0.1",
            generator_fingerprint=sha("g"),
            input_fingerprint=sha("i"),
            status="valid",
            generated_at=NOW,
        )
        conn.execute("UPDATE derived_artifacts SET status = 'stale', invalidated_at = ?", (NOW,))
        for column, value in (
            ("artifact_id", "ar_2"),
            ("artifact_seq", 2),
            ("kind", "entity"),
            ("generator_kind", "algorithm"),
            ("provider", "p"),
            ("model", "m"),
            ("model_version", "v"),
            ("prompt_sha256", sha("p")),
            ("parameters_json", '{"a": 1}'),
            ("code_version", "0.2"),
            ("generator_fingerprint", sha("g2")),
            ("input_fingerprint", sha("i2")),
        ):
            with pytest.raises(sqlite3.IntegrityError, match="identity fields are fixed"):
                conn.execute(f"UPDATE derived_artifacts SET {column} = ?", (value,))  # noqa: S608
        row = conn.execute("SELECT artifact_id, status FROM derived_artifacts").fetchone()
        assert row == ("ar_1", "stale")
    finally:
        conn.close()


def test_m1_triggers_refuse_replace__DAT_146__DAT_038(data_home: Path) -> None:
    """R1-F4: SQLite's replace conflict clause deletes and inserts without firing an UPDATE or
    (with `recursive_triggers` off) a DELETE trigger, so `INSERT OR REPLACE`, `REPLACE INTO` or
    an upsert would change an artifact's fixed fields or drop a kept origin record unseen. The
    M1 script refuses an insert over an existing artifact (by `artifact_id` or `artifact_seq`)
    and over an origin record its trigger keeps; every refusal leaves the rows as they were."""
    conn = open_db("corpus", data_home)
    try:
        assert conn.execute("PRAGMA recursive_triggers").fetchone() == (0,)
        sid, svid = add_source(conn)
        insert(
            conn,
            "ledger_events",
            event_id="ev_1",
            at=NOW,
            source_id=sid,
            source_version_id=svid,
            kind="added",
        )
        origin = {
            "origin_id": "or_kept",
            "source_id": sid,
            "source_version_id": svid,
            "acquired_at": NOW,
            "acquired_on_host": "h",
        }
        free = {**origin, "origin_id": "or_free", "source_version_id": "sv_without_ledger"}
        insert(conn, "origin_records", **origin)
        insert(conn, "origin_records", **free)
        artifact = {
            "artifact_id": "ar_1",
            "artifact_seq": 1,
            "kind": "table_summary",
            "text_sha256": sha("t"),
            "generator_kind": "llm",
            "parameters_json": "{}",
            "code_version": "0.1",
            "generator_fingerprint": sha("g"),
            "input_fingerprint": sha("i"),
            "status": "valid",
            "generated_at": NOW,
        }
        insert(conn, "derived_artifacts", **artifact)
        artifacts = conn.execute("SELECT * FROM derived_artifacts").fetchall()
        origins = conn.execute("SELECT * FROM origin_records ORDER BY origin_id").fetchall()

        def statement(verb: str, table: str, row: dict[str, object], tail: str = "") -> str:
            names = ", ".join(row)
            marks = ", ".join(f":{k}" for k in row)
            return f"{verb} {table} ({names}) VALUES ({marks}){tail}"

        same_id = {**artifact, "artifact_seq": 99, "kind": "entity", "input_fingerprint": sha("j")}
        same_seq = {**artifact, "artifact_id": "ar_2", "input_fingerprint": sha("j")}
        upsert = " ON CONFLICT (artifact_id) DO UPDATE SET status = excluded.status"
        for sql, row in (
            (statement("INSERT OR REPLACE INTO", "derived_artifacts", same_id), same_id),
            (statement("REPLACE INTO", "derived_artifacts", same_id), same_id),
            (statement("INSERT OR REPLACE INTO", "derived_artifacts", same_seq), same_seq),
            (statement("INSERT INTO", "derived_artifacts", same_id, upsert), same_id),
        ):
            with pytest.raises(sqlite3.IntegrityError, match="never replaced"):
                conn.execute(sql, row)
        assert conn.execute("SELECT * FROM derived_artifacts").fetchall() == artifacts

        replaced = {**origin, "acquired_on_host": "other"}
        for verb in ("INSERT OR REPLACE INTO", "REPLACE INTO"):
            with pytest.raises(sqlite3.IntegrityError, match="origin_records are kept"):
                conn.execute(statement(verb, "origin_records", replaced), replaced)
        assert conn.execute("SELECT * FROM origin_records ORDER BY origin_id").fetchall() == origins
        # An UPDATE OR REPLACE that moves another row onto a kept origin_id would delete the
        # kept row the same unseen way (FB13a-N2).
        with pytest.raises(sqlite3.IntegrityError, match="origin_records are kept"):
            conn.execute(
                "UPDATE OR REPLACE origin_records SET origin_id = 'or_kept'"
                " WHERE origin_id = 'or_free'"
            )
        assert conn.execute("SELECT * FROM origin_records ORDER BY origin_id").fetchall() == origins

        # Not over a kept row: a new artifact and a new origin record are inserted as before,
        # and a version with no ledger entry has no such protection (the keep trigger's scope).
        insert(conn, "derived_artifacts", **{**artifact, "artifact_id": "ar_3", "artifact_seq": 3})
        insert(conn, "origin_records", **{**origin, "origin_id": "or_new"})
        moved = {**free, "acquired_on_host": "x"}
        conn.execute(statement("INSERT OR REPLACE INTO", "origin_records", moved), moved)
        assert conn.execute(
            "SELECT acquired_on_host FROM origin_records WHERE origin_id = 'or_free'"
        ).fetchall() == [("x",)]
    finally:
        conn.close()


# --- the registry script ------------------------------------------------------------------

REGISTRY_COLUMNS: dict[str, dict[str, tuple[int, int]]] = {
    "profiles": {"name": (1, 1), "body_json": (1, 0), "updated_at": (1, 0)},
    "audit_events": {
        "event_id": (1, 1),
        "at": (1, 0),
        "action": (1, 0),
        "corpus_uid": (0, 0),
        "body_json": (1, 0),
    },
    "snapshots": {
        "snapshot_id": (1, 1),
        "corpus_uid": (1, 0),
        "name": (0, 0),
        "kind": (1, 0),
        "state": (1, 0),
        "pinned": (1, 0),
        "created_at": (1, 0),
        "size_bytes": (0, 0),
        "body_json": (1, 0),
    },
}
REGISTRY_INDEXES: dict[str, set[tuple[tuple[str, ...], bool, bool]]] = {
    "profiles": set(),
    "audit_events": {(("action",), False, False), (("corpus_uid",), False, False)},
    "snapshots": {(("corpus_uid",), False, False)},
}


def test_m1_registry_tables_and_columns__STO_257__STO_342(data_home: Path) -> None:
    conn = open_db("registry", data_home)
    try:
        assert M1_REGISTRY_TABLES <= user_tables(conn)
        for table, expected in REGISTRY_COLUMNS.items():
            info = _xinfo(conn, table)
            assert {c: (nn, pk) for c, (_t, nn, pk) in info.items()} == expected, table
            assert _indexes(conn, table) == REGISTRY_INDEXES[table], table
        leases = _xinfo(conn, "worker_leases")
        assert leases["released_at"] == ("TEXT", 0, 0)
        corpora = {str(r[1]): (int(r[3]), r[4]) for r in conn.execute("PRAGMA table_info(corpora)")}
        assert corpora["description"] == (0, None)
        assert corpora["previous_ids_json"] == (1, "'[]'")
        assert corpora["cloud_permission"] == (1, "'unset'")
        assert corpora["cloud_decided_at"] == (0, None)
        assert corpora["updated_at"] == (0, None)

        def corpus_row(uid: str, **extra: object) -> dict[str, object]:
            return dict(
                corpus_uid=uid,
                corpus_id=uid,
                path="p",
                location_kind="home",
                created_at=NOW,
                registered_at=NOW,
                **extra,
            )

        insert(conn, "corpora", **corpus_row("c1"))
        for column, value in (("cloud_permission", "maybe"), ("previous_ids_json", "x")):
            with pytest.raises(sqlite3.IntegrityError):
                insert(conn, "corpora", **corpus_row("c2", **{column: value}))
        for column, value in (("cloud_permission", "allow"), ("cloud_permission", "local_only")):
            conn.execute(f"UPDATE corpora SET {column} = ?", (value,))  # noqa: S608
        insert(conn, "profiles", name="p", body_json="{}", updated_at=NOW)
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "profiles", name="q", body_json="{", updated_at=NOW)
        good = dict(
            snapshot_id="s1",
            corpus_uid="c1",
            kind="auto",
            state="building",
            created_at=NOW,
            body_json="{}",
        )
        insert(conn, "snapshots", **good)
        for column, value in (
            ("kind", "weekly"),
            ("state", "done"),
            ("pinned", 2),
            ("size_bytes", -1),
            ("body_json", "x"),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                insert(conn, "snapshots", **{**good, "snapshot_id": f"s_{column}", column: value})
        insert(conn, "audit_events", event_id="a1", at=NOW, action="x", body_json="{}")
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "audit_events", event_id="a2", at=NOW, action="x", body_json="x")
    finally:
        conn.close()
    # An M0 registry with rows migrates (the registered STO-257 check of `0002`).
    assert_migration_tested("registry", 2)(data_home)


def test_m0_corpus_with_rows_upgrades__STO_257(data_home: Path) -> None:
    assert_migration_tested("corpus", 2)(data_home)


def test_m1_script_headers__STO_251__STO_252__STO_255(data_home: Path, tmp_path: Path) -> None:
    corpus_script = Migrator("corpus").known()[1]
    assert corpus_script.path.name == "0002_m1.sql"
    assert corpus_script.additive is True
    assert corpus_script.rebuilds_fts is True
    assert corpus_script.foreign_keys_off is False
    registry_script = Migrator("registry").known()[1]
    assert registry_script.path.name == "0002_m1.sql"
    assert registry_script.additive is True
    assert registry_script.rebuilds_fts is None

    path = data_home / "headers" / "corpus.db"
    m0 = m0_scripts("corpus", tmp_path)
    open_db("corpus", data_home, scripts_dir=m0, path=path).close()
    migrator = Migrator("corpus")
    conn = migrator.open_for_write(path, snapshot(data_home), backup_dir=path.parent / "b")
    try:
        meta = dict(conn.execute("SELECT key, value FROM corpus_meta").fetchall())
    finally:
        conn.close()
    assert meta["min_compatible_version"] == "1"
    assert meta["schema_version"] == "2"
    assert [m.path.name for m in migrator.pending_rebuilds] == ["0002_m1.sql"]

    # The real script names `chunk_fts`, so without its `-- rebuilds:` line it is refused.
    stripped = tmp_path / "stripped"
    stripped.mkdir()
    shutil.copyfile(corpus_script.path.parent / "0001_base.sql", stripped / "0001_base.sql")
    lines = corpus_script.path.read_text(encoding="utf-8").splitlines(keepends=True)
    assert any(line.startswith("-- rebuilds: chunk_fts") for line in lines)
    (stripped / "0002_m1.sql").write_text(
        "".join(line for line in lines if not line.startswith("-- rebuilds:")), encoding="utf-8"
    )
    with pytest.raises(RagError) as info:
        Migrator("corpus", stripped).known()
    assert _code(info) == "STO_MIGRATION_FAILED"
    assert "0002_m1.sql" in info.value.message


def _v1_with_chunks(conn: sqlite3.Connection, count: int) -> None:
    sid, _ = add_source(conn)
    for n in range(count):
        conn.execute(
            "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
            " block_type, chunker_name, chunker_version, indexed) VALUES"
            " (?, ?, 'x', ?, '[]', 0, 'paragraph', 'c', '1', 1)",
            (f"ch_{n}", sid, sha(f"x{n}")),
        )


def test_m0_corpus_with_indexed_chunks_gets_rebuild_pending__STO_257(
    data_home: Path, tmp_path: Path
) -> None:
    m0 = m0_scripts("corpus", tmp_path)
    # An M0 corpus with three indexed chunks.
    path = data_home / "indexed" / "corpus.db"
    conn = open_db("corpus", data_home, scripts_dir=m0, path=path)
    try:
        _v1_with_chunks(conn, 3)
    finally:
        conn.close()
    open_db("corpus", data_home, path=path).close()
    meta = _meta(path)
    assert _version(path) == 2
    assert meta["keyword_rebuild_pending"] == "2"
    assert json.loads(meta["keyword_options"]) == KEYWORD_OPTIONS_DEFAULT

    # A corpus created new (a run from version 0): the same options, no pending row.
    fresh = data_home / "fresh" / "corpus.db"
    open_db("corpus", data_home, path=fresh).close()
    meta = _meta(fresh)
    assert json.loads(meta["keyword_options"]) == KEYWORD_OPTIONS_DEFAULT
    assert "keyword_rebuild_pending" not in meta

    # A rebuild in progress on the old schema is discarded by the migration.
    planted = data_home / "planted" / "corpus.db"
    conn = open_db("corpus", data_home, scripts_dir=m0, path=planted)
    try:
        conn.execute("INSERT INTO corpus_meta (key, value) VALUES ('keyword_rebuild', '{}')")
        conn.execute("CREATE VIRTUAL TABLE chunk_fts_new USING fts5(body)")
        conn.execute("CREATE TABLE chunk_trgm_new (x)")
    finally:
        conn.close()
    open_db("corpus", data_home, path=planted).close()
    conn = sqlite3.connect(planted)
    try:
        names = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master")}
        meta = dict(conn.execute("SELECT key, value FROM corpus_meta").fetchall())
    finally:
        conn.close()
    assert "chunk_fts_new" not in names and "chunk_trgm_new" not in names
    assert "keyword_rebuild" not in meta
    assert meta["keyword_rebuild_pending"] == "2"


def test_rebuild_pending_row_is_durable__STO_255(data_home: Path, tmp_path: Path) -> None:
    package = Path(migrate.__file__).resolve().parent / "migrations"
    rebuild_header = "-- additive: true\n-- rebuilds: chunk_fts\n"

    def folder(kind: str, name: str, body: str) -> Path:
        target = tmp_path / f"{kind}-{name}"
        target.mkdir()
        for script in ("0001_base.sql", "0002_m1.sql"):
            shutil.copyfile(package / kind / script, target / script)
        (target / "0003_more.sql").write_text(rebuild_header + body, encoding="utf-8")
        return target

    def version_2(name: str) -> Path:
        path = data_home / name / "corpus.db"
        open_db("corpus", data_home, path=path).close()  # a run from 0: no pending row
        assert _version(path) == 2 and "keyword_rebuild_pending" not in _meta(path)
        return path

    # The row is written with the script, and a run from version 2 names the script.
    path = version_2("good")
    migrator = Migrator("corpus", folder("corpus", "good", "CREATE TABLE extra_t (x);\n"))
    migrator.open_for_write(path, snapshot(data_home), backup_dir=path.parent / "b").close()
    assert _version(path) == 3
    assert _meta(path)["keyword_rebuild_pending"] == "3"
    assert [m.version for m in migrator.pending_rebuilds] == [3]

    # A failure in the script's body leaves neither the version nor the row.
    path = version_2("body")
    bad = Migrator("corpus", folder("corpus", "body", "INSERT INTO no_such_table VALUES (1);\n"))
    with pytest.raises(RagError) as info:
        bad.open_for_write(path, snapshot(data_home), backup_dir=path.parent / "b")
    assert _code(info) == "STO_MIGRATION_FAILED"
    assert _version(path) == 2 and "keyword_rebuild_pending" not in _meta(path)

    # A failure after the row was written (the bookkeeping insert) rolls the row back too.
    path = version_2("bookkeeping")
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "INSERT INTO schema_migrations (version, name, script_sha256, applied_at,"
            " app_version) VALUES (3, 'squatter', 'x', ?, 'x')",
            (NOW,),
        )
        conn.commit()
    finally:
        conn.close()
    late = Migrator("corpus", folder("corpus", "late", "CREATE TABLE extra_t (x);\n"))
    with pytest.raises(RagError) as info:
        late.open_for_write(path, snapshot(data_home), backup_dir=path.parent / "b")
    assert _code(info) == "STO_MIGRATION_FAILED"
    assert _version(path) == 2 and "keyword_rebuild_pending" not in _meta(path)

    # The registry never gets the row (it is the corpus's).
    reg_path = data_home / "reg" / "registry.db"
    open_db("registry", data_home, path=reg_path).close()
    Migrator("registry", folder("registry", "reg", "CREATE TABLE extra_r (x);\n")).open_for_write(
        reg_path, snapshot(data_home), backup_dir=reg_path.parent / "b"
    ).close()
    conn = sqlite3.connect(reg_path)
    try:
        meta = dict(conn.execute("SELECT key, value FROM registry_meta").fetchall())
        assert int(conn.execute("PRAGMA user_version").fetchone()[0]) == 3
    finally:
        conn.close()
    assert "keyword_rebuild_pending" not in meta


# --- the visible set ------------------------------------------------------------------------


def test_m1_visible_set__STO_151(data_home: Path) -> None:
    assert corpus_module.VISIBLE_TABLES == frozenset(M0_VISIBLE | M1_VISIBLE)
    assert "corpus_settings" not in corpus_module.VISIBLE_TABLES
    reg, cfg = make_registry(data_home)
    record = reg.create_corpus("alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        with store.write(name="setup") as txn:
            sid, svid = add_source(txn._conn, uid=record.corpus_uid)  # type: ignore[arg-type]
            txn.execute(
                "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
                " occurrence, block_type, chunker_name, chunker_version) VALUES"
                " ('ch_t', ?, 'abcdefgh', ?, '[]', 0, 'paragraph', 'c', '1')",
                (sid, sha("abcdefgh")),
            )
            store.bump_epoch(txn, "document")
            txn.execute(
                "CREATE VIRTUAL TABLE chunk_trgm USING fts5(text, content = 'chunks',"
                " content_rowid = 'chunk_seq', tokenize = 'trigram', detail = none)"
            )
        seq = _seq(store)

        inserts: dict[str, tuple[str, tuple[object, ...]]] = {
            "embedding_spaces": (
                "INSERT INTO embedding_spaces (model_fingerprint, state, dim, db_dtype,"
                " fingerprint_json, created_at) VALUES (?, 'active', 2, 'float32', '{}', ?)",
                (sha("fp"), NOW),
            ),
            "embeddings": (
                "INSERT INTO embeddings (model_fingerprint, chunk_seq, vector,"
                " index_text_sha256, truncated, embedded_at) VALUES (?, ?, ?, ?, 0, ?)",
                (sha("fp"), seq, b"\x00" * 8, sha("abcdefgh"), NOW),
            ),
            "tables": (
                "INSERT INTO tables (source_version_id, table_id, n_rows, n_cols)"
                " VALUES (?, 'tb_1', 1, 1)",
                (svid,),
            ),
            "table_cells": (
                "INSERT INTO table_cells (source_version_id, table_id, row_idx, col_idx,"
                " row_span, col_span, text, header_kind) VALUES (?, 'tb_1', 0, 0, 1, 1, 'c',"
                " 'none')",
                (svid,),
            ),
            "chunk_fts": (
                "INSERT INTO chunk_fts (rowid, heading, header, prefix, body, ident)"
                " VALUES (?, '', '', '', 'zebra', '')",
                (seq,),
            ),
            "chunk_trgm": (
                "INSERT INTO chunk_trgm (rowid, text) VALUES (?, 'abcdefgh')",
                (seq,),
            ),
        }
        probes = {
            "embedding_spaces": "SELECT count(*) FROM embedding_spaces",
            "embeddings": "SELECT count(*) FROM embeddings",
            "tables": "SELECT count(*) FROM tables",
            "table_cells": "SELECT count(*) FROM table_cells",
            "chunk_fts": "SELECT count(*) FROM chunk_fts WHERE chunk_fts MATCH 'zebra'",
            "chunk_trgm": "SELECT count(*) FROM chunk_trgm WHERE text LIKE '%bcdef%'",
        }
        # In dependency order: a space before its embeddings, a table before its cells.
        for table in ("embedding_spaces", "embeddings", "tables", "table_cells", "chunk_fts",
                      "chunk_trgm"):  # fmt: skip
            sql, params = inserts[table]
            with pytest.raises(RuntimeError, match="visible change without epoch raise"):
                with store.write(name=f"no_raise.{table}") as txn:
                    txn.execute(sql, params)
            assert _scalar(store, probes[table]) == 0, table
            before = store.epoch().epoch
            with store.write(name=f"raise.{table}") as txn:
                txn.execute(sql, params)
                store.bump_epoch(txn, "document")
            assert _scalar(store, probes[table]) == 1, table
            assert store.epoch().epoch == before + 1

        # `corpus_settings` is not visible: its caller decides (CFG-038).
        with store.write(name="settings") as txn:
            txn.execute(
                "INSERT INTO corpus_settings (key, value_json, updated_at) VALUES ('k', '1', ?)",
                (NOW,),
            )
        assert _scalar(store, "SELECT count(*) FROM corpus_settings") == 1
    finally:
        store.close()


def _seq(store: SqliteCorpusStore) -> int:
    return _scalar(store, "SELECT chunk_seq FROM chunks WHERE chunk_id = 'ch_t'")


def _scalar(store: SqliteCorpusStore, sql: str) -> int:
    with store.read() as txn:
        return int(txn.query(sql)[0][0])


# --- embeddings and the keyword table -------------------------------------------------------


def test_embeddings_has_no_foreign_key_to_chunks__STO_073(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        assert {r[2] for r in conn.execute("PRAGMA foreign_key_list(embeddings)")} == {
            "embedding_spaces"
        }
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        sid, _ = add_source(conn)
        insert_space(conn)

        def add_chunk(chunk_id: str) -> int:
            conn.execute(
                "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
                " occurrence, block_type, chunker_name, chunker_version) VALUES"
                " (?, ?, 'x', ?, '[]', 0, 'paragraph', 'c', '1')",
                (chunk_id, sid, sha(chunk_id)),
            )
            return int(conn.execute("SELECT max(chunk_seq) FROM chunks").fetchone()[0])

        n = add_chunk("ch_1")
        add_embedding(conn, n)
        conn.execute("DELETE FROM chunks WHERE chunk_seq = ?", (n,))
        assert conn.execute("SELECT chunk_seq FROM embeddings").fetchall() == [(n,)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert add_chunk("ch_2") > n  # the orphan never names a later chunk
    finally:
        conn.close()


def insert_space(conn: sqlite3.Connection) -> None:
    insert(
        conn,
        "embedding_spaces",
        model_fingerprint=sha("fp"),
        state="active",
        dim=2,
        db_dtype="float32",
        fingerprint_json="{}",
        created_at=NOW,
    )


def add_embedding(conn: sqlite3.Connection, chunk_seq: int) -> int:
    cursor = conn.execute(
        "INSERT INTO embeddings (model_fingerprint, chunk_seq, vector, index_text_sha256,"
        " truncated, embedded_at) VALUES (?, ?, ?, ?, 0, ?)",
        (sha("fp"), chunk_seq, b"\x00" * 8, sha(f"t{chunk_seq}"), NOW),
    )
    return int(cursor.lastrowid or 0)


def test_embedding_ids_never_reused__STO_120(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        insert_space(conn)
        add_embedding(conn, 1)
        last = add_embedding(conn, 2)
        conn.execute("DELETE FROM embeddings WHERE embedding_id = ?", (last,))
        assert add_embedding(conn, 3) > last
    finally:
        conn.close()


def test_chunk_fts_present_and_contentless__STO_093(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        columns = [str(r[1]) for r in conn.execute("PRAGMA table_xinfo(chunk_fts)") if not r[6]]
        assert columns == ["heading", "header", "prefix", "body", "ident"]
        conn.execute(
            "INSERT INTO chunk_fts (rowid, heading, header, prefix, body, ident)"
            " VALUES (5, 'Guide', '', '', 'the quokka sleeps', 'quokka')"
        )
        match = "SELECT rowid FROM chunk_fts WHERE chunk_fts MATCH 'body:quokka'"
        assert conn.execute(match).fetchall() == [(5,)]
        assert conn.execute("SELECT body FROM chunk_fts WHERE rowid = 5").fetchall() == [(None,)]
        conn.execute("DELETE FROM chunk_fts WHERE rowid = 5")
        assert conn.execute(match).fetchall() == []
    finally:
        conn.close()


# --- private directories and files (SEC-220) ------------------------------------------------


def test_private_modes_ignore_umask__SEC_220(tmp_path: Path) -> None:
    if not POSIX:
        # Windows: the access list is inherited (SEC-221); the paths are created.
        leaf = private_dir(tmp_path / "p é" / "q" / "leaf")
        made = private_file(leaf / "f.db")
        assert leaf.is_dir() and os.stat(made).st_size == 0
        return
    for mask in (0o000, 0o022, 0o077):
        base = tmp_path / f"umask {mask:03o} é"
        base.mkdir()
        old = os.umask(mask)
        try:
            leaf = base / "p1" / "p2" / "leaf"
            assert private_dir(leaf) == leaf
            made = private_file(leaf / "f.db")
        finally:
            os.umask(old)
        for path in (base / "p1", base / "p1" / "p2", leaf):
            assert _mode(path) == 0o700, (oct(mask), path.name)
        assert _mode(made) == 0o600, oct(mask)
    # A directory the plugin did not create keeps its mode (SEC-222).
    existing = tmp_path / "existing"
    existing.mkdir()
    os.chmod(existing, 0o755)
    private_dir(existing)
    private_dir(existing / "child")
    assert _mode(existing) == 0o755
    assert _mode(existing / "child") == 0o700
    # An existing file is left alone.
    loose = existing / "loose.txt"
    loose.write_bytes(b"x")
    os.chmod(loose, 0o644)
    private_file(loose)
    assert _mode(loose) == 0o644 and loose.read_bytes() == b"x"


def test_corpus_dirs_vectors_evals_private__SEC_220(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Path] = []
    real = files_module.private_dir

    def spy(path: Path) -> Path:
        seen.append(Path(path))
        return real(path)

    monkeypatch.setattr(registry_module, "private_dir", spy)
    # The data home is created by the registry (through `ensure_data_home`), not by a helper.
    assert not data_home.exists()
    cfg = ConfigService(data_home / "config.toml", default_registry(), NoticeLog())
    reg = SqliteRegistry(settings_for(data_home), cfg)
    record = reg.create_corpus("alpha")
    assert corpus_module.CORPUS_SUBDIRS == ("vectors", "evals")
    for name in ("vectors", "evals"):
        assert (record.path / name).is_dir()
        assert record.path / name in seen
    store = SqliteCorpusStore.open(record, "write", cfg)
    try:
        with store.write(name="probe") as txn:
            txn.execute("INSERT INTO corpus_meta (key, value) VALUES ('probe', '1')")
        db = record.path / "corpus.db"
        files = [db, Path(f"{db}-wal"), Path(f"{db}-shm")]
        assert all(f.exists() for f in files)
        if POSIX:
            for directory in (data_home, record.path, record.path / "vectors",
                              record.path / "evals"):  # fmt: skip
                assert _mode(directory) == 0o700, directory.name
            for f in files:
                assert _mode(f) == 0o600, f.name
    finally:
        store.close()


def test_external_corpus_dirs_on_first_write_open__SEC_220__STO_015(
    data_home: Path, tmp_path: Path
) -> None:
    other, _ = make_registry(tmp_path / "other home é")
    source = other.create_corpus("alpha")
    external = tmp_path / "external corpus é"
    shutil.copytree(source.path, external, ignore=shutil.ignore_patterns("vectors", "evals"))
    assert not (external / "vectors").exists()
    reg, cfg = make_registry(data_home)
    before = tree_digest(external)
    record = reg.register(external)
    assert tree_digest(external) == before
    SqliteCorpusStore.open(record, "read", cfg).close()
    assert not (external / "vectors").exists() and not (external / "evals").exists()
    SqliteCorpusStore.open(record, "write", cfg).close()
    for name in ("vectors", "evals"):
        assert (external / name).is_dir()
        if POSIX:
            assert _mode(external / name) == 0o700


# --- the read path of an older corpus (choice 4) --------------------------------------------


def test_older_corpus_read_migrates_first__STO_253(older: Older) -> None:
    v1_bytes = older.db.read_bytes()
    store = SqliteCorpusStore.open(older.record, "read", older.cfg)
    try:
        assert _count(store, "corpus_settings") == 0
    finally:
        store.close()
    assert _version(older.db) == 2
    assert (older.db.parent / "migrations-backup" / "corpus.db.v1.bak").exists()

    # A restore puts the version-1 file back: the next read migrates it again.
    for suffix in ("-wal", "-shm"):
        Path(f"{older.db}{suffix}").unlink(missing_ok=True)
    older.db.write_bytes(v1_bytes)
    assert _version(older.db) == 1
    store = SqliteCorpusStore.open(older.record, "read", older.cfg)
    try:
        assert _count(store, "embeddings") == 0
    finally:
        store.close()
    assert _version(older.db) == 2


_SQL_RUNNER = """
import sqlite3, sys
conn = sqlite3.connect(sys.argv[1], isolation_level=None)
assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
for line in sys.stdin:
    conn.execute(line.strip())
    sys.stdout.write("ok\\n")
    sys.stdout.flush()
conn.close()
"""


def _run_sql(proc: subprocess.Popen[str], sql: str) -> None:
    """Have the `_SQL_RUNNER` child run one statement and wait until it has."""
    send_line(proc, sql)
    assert read_line(proc) == "ok"


@pytest.mark.process
def test_report_only_read_leaves_older_corpus_unchanged__STO_253(
    older: Older, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_calls: list[str] = []
    real_try, real_acquire = OsLock.try_acquire, OsLock.acquire

    def spy_try(self: OsLock) -> bool:
        lock_calls.append("try_acquire")
        return real_try(self)

    def spy_acquire(self: OsLock, timeout_s: float) -> bool:
        lock_calls.append("acquire")
        return real_acquire(self, timeout_s)

    monkeypatch.setattr(OsLock, "try_acquire", spy_try)
    monkeypatch.setattr(OsLock, "acquire", spy_acquire)
    directory = older.db.parent
    digest, listing = _digest(older.db), _listing(directory)
    with pytest.raises(migrate.MigrationPending) as info:
        SqliteCorpusStore.open(older.record, "read", older.cfg, migrate=False)
    assert (info.value.found, info.value.expected) == (1, 2)
    assert _digest(older.db) == digest
    assert _listing(directory) == listing
    assert lock_calls == []
    monkeypatch.undo()

    # A `-wal` holding a committed write, its writer still running: the probe reads through a
    # read-only connection. The writer is another process, as it is in use (only a process of
    # older code can hold an older corpus open); SQLite shares one `-shm` mapping between the
    # connections of one process, so a writer in this process would let the probe through
    # its read-write mapping.
    writer = subprocess.Popen(
        [sys.executable, "-c", _SQL_RUNNER, str(older.db)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        _run_sql(writer, "PRAGMA wal_autocheckpoint = 0")
        _run_sql(writer, "INSERT INTO corpus_meta (key, value) VALUES ('probe', '1')")
        assert Path(f"{older.db}-wal").stat().st_size > 0
        files, listing = _file_digests(directory), _listing(directory)
        with pytest.raises(migrate.MigrationPending) as info:
            SqliteCorpusStore.open(older.record, "read", older.cfg, migrate=False)
        assert (info.value.found, info.value.expected) == (1, 2)
        # No file but the `-shm` created, changed or removed: `corpus.db` and `-wal`
        # byte-identical (R1-F2 as settled at FB1-F1).
        assert _except_shm(_file_digests(directory)) == _except_shm(files)
        assert _except_shm(_listing(directory)) == _except_shm(listing)
        # A version held only in the `-wal` is the one the probe sees.
        _run_sql(writer, "PRAGMA user_version = 2")
        assert int.from_bytes(older.db.read_bytes()[60:64], "big") == 1
        assert migrate.probe_version(older.db) == (APPLICATION_ID["corpus"], 2)
        _run_sql(writer, "PRAGMA user_version = 1")
        finish(writer)
    finally:
        stop(writer)
    assert migrate.probe_version(older.db) == (APPLICATION_ID["corpus"], 1)

    # Foreign, missing and empty files are not ours.
    foreign = tmp_path / "foreign é" / "corpus.db"
    foreign.parent.mkdir()
    foreign.write_bytes(b"not a database at all" * 10)
    other_app = tmp_path / "foreign é" / "other.db"
    conn = sqlite3.connect(other_app)
    conn.execute("CREATE TABLE t (x)")
    conn.close()
    empty = tmp_path / "foreign é" / "empty.db"
    empty.write_bytes(b"")
    snap = older.cfg.snapshot()
    for path in (foreign, other_app, empty, tmp_path / "foreign é" / "missing.db"):
        with pytest.raises(RagError) as err:
            Migrator("corpus").open_for_read(path, snap, migrate=False)
        assert _code(err) == "STO_NOT_OUR_DB", path.name

    # A current corpus opens with migrate=False and reads.
    current = older.reg.create_corpus("current")
    store = SqliteCorpusStore.open(current, "read", older.cfg, migrate=False)
    try:
        assert _count(store, "corpus_settings") == 0
    finally:
        store.close()

    # An ordinary read afterwards migrates the older corpus.
    SqliteCorpusStore.open(older.record, "read", older.cfg).close()
    assert _version(older.db) == 2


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


@pytest.mark.process
def test_report_only_read_after_a_crash_changes_no_file__STO_253(older: Older) -> None:
    """A writer of the older corpus ended without closing (its `-wal` not empty, no process
    holding the `-shm`). The report-only read leaves `corpus.db` and `-wal` byte-identical and
    creates or removes no file other than the `-shm`, which it may rebuild; with the `-shm`
    gone the same holds (R1-F2, as settled at review FB1-F1)."""
    directory = older.db.parent
    result = subprocess.run(
        [sys.executable, "-c", _CRASHED_WRITER, str(older.db)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0 and result.stdout.strip() == "written", result.stderr
    wal, shm = Path(f"{older.db}-wal"), Path(f"{older.db}-shm")
    assert wal.stat().st_size > 0 and shm.exists()

    files, listing = _file_digests(directory), _listing(directory)
    with pytest.raises(migrate.MigrationPending) as info:
        SqliteCorpusStore.open(older.record, "read", older.cfg, migrate=False)
    assert (info.value.found, info.value.expected) == (1, 2)
    assert _except_shm(_file_digests(directory)) == _except_shm(files)
    assert _except_shm(_listing(directory)) == _except_shm(listing)
    assert wal.stat().st_size > 0

    # A `-wal` without its `-shm` (a copy that left it out): the corpus is reported pending,
    # never current, and `corpus.db` and `-wal` stay byte-identical.
    shm.unlink()
    files, listing = _file_digests(directory), _listing(directory)
    with pytest.raises(migrate.MigrationPending) as info:
        SqliteCorpusStore.open(older.record, "read", older.cfg, migrate=False)
    assert (info.value.found, info.value.expected) == (1, 2)
    assert _except_shm(_file_digests(directory)) == _except_shm(files)
    assert _except_shm(_listing(directory)) == _except_shm(listing)

    # An ordinary read then migrates it, the crashed write kept.
    store = SqliteCorpusStore.open(older.record, "read", older.cfg)
    try:
        with store.read() as txn:
            assert txn.query("SELECT value FROM corpus_meta WHERE key = 'crashed'") == [("1",)]
    finally:
        store.close()
    assert _version(older.db) == 2


def test_probe_rereads_the_header_when_the_wal_goes__STO_253(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The `-wal` holds a newer `user_version` than the header when the probe starts; the last
    writer then closes, which checkpoints the `-wal` into the file and removes it, before the
    probe's connection opens. The probe reads the header again and reports the version the
    file now holds, not the one it read before (spec 02 section 14; review FB1-F3)."""
    db = tmp_path / "corpus.db"
    seed = sqlite3.connect(db, isolation_level=None)
    seed.execute(f"PRAGMA application_id = {APPLICATION_ID['corpus']}")
    seed.execute("PRAGMA user_version = 1")
    seed.execute("CREATE TABLE t (x)")
    assert seed.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
    seed.close()
    writer = sqlite3.connect(db, isolation_level=None)
    writer.execute("PRAGMA wal_autocheckpoint = 0")
    writer.execute("PRAGMA user_version = 2")
    wal = Path(f"{db}-wal")
    assert wal.stat().st_size > 0
    assert int.from_bytes(db.read_bytes()[60:64], "big") == 1
    real = migrate.probe_through_wal
    calls: list[Path] = []

    def checkpointed_first(path: Path, **kwargs: object) -> tuple[int, int] | None:
        calls.append(path)
        writer.close()  # the last connection: SQLite checkpoints and removes the `-wal`
        assert not wal.exists()
        return real(path, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(migrate, "probe_through_wal", checkpointed_first)
    try:
        assert migrate.probe_version(db) == (APPLICATION_ID["corpus"], 2)
    finally:
        writer.close()
    assert len(calls) == 1


@pytest.mark.parametrize("code", ["STO_DB_BUSY", "STO_DB_CORRUPT"])
def test_read_path_never_swallows_a_probe_error__STO_253__STO_341(
    older: Older, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """Only `STO_NOT_OUR_DB` from the version probe falls through to the read open. Any other
    error (STO-341's `STO_DB_BUSY` after its budget, a damaged file) reaches the read with its
    own code, so an older corpus is never opened unmigrated (R1-F1)."""
    raised = make_error(code)

    def failing_probe(path: Path, **kwargs: object) -> tuple[int, int]:
        raise raised

    monkeypatch.setattr(corpus_module, "probe_version", failing_probe)
    digest = _digest(older.db)
    with pytest.raises(RagError) as info:
        SqliteCorpusStore.open(older.record, "read", older.cfg)
    assert info.value is raised
    assert _digest(older.db) == digest and _version(older.db) == 1
    assert not (older.db.parent / "migrations-backup" / "corpus.db.v1.bak").exists()


def test_older_corpus_read_refused_when_migration_impossible__STO_253(
    older: Older, writable_dir_after: list[Path]
) -> None:
    digest = _digest(older.db)
    with read_only_file(older.db):
        with pytest.raises(RagError) as info:
            SqliteCorpusStore.open(older.record, "read", older.cfg)
    assert _code(info) == "STO_SCHEMA_TOO_NEW" and info.value.retryable is False
    assert _digest(older.db) == digest and _version(older.db) == 1
    if POSIX:
        directory = older.db.parent
        os.chmod(directory, 0o500)
        writable_dir_after.append(directory)
        with pytest.raises(RagError) as info:
            SqliteCorpusStore.open(older.record, "read", older.cfg)
        os.chmod(directory, 0o700)
        assert _code(info) == "STO_SCHEMA_TOO_NEW" and info.value.retryable is False
    else:
        with read_only_file(older.db):
            with pytest.raises(RagError) as info:
                SqliteCorpusStore.open(older.record, "read", older.cfg)
        assert _code(info) == "STO_SCHEMA_TOO_NEW"
    assert _digest(older.db) == digest and _version(older.db) == 1


def test_older_corpus_read_script_refused_read_only_is_too_new__STO_253(
    older: Older, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file SQLite can open only read-only while the writability test passes (an ACL that
    denies writing on Windows, where `os.access` sees the read-only attribute only): the backup
    succeeds, the script's first write is refused as read-only, and the read still gets
    `STO_SCHEMA_TOO_NEW` with the file unchanged (spec 02 section 14; review FB13b-F2)."""
    digest = _digest(older.db)
    monkeypatch.setattr(corpus_module.os, "access", lambda *args, **kwargs: True)
    with read_only_file(older.db):
        with pytest.raises(RagError) as info:
            SqliteCorpusStore.open(older.record, "read", older.cfg)
    assert _code(info) == "STO_SCHEMA_TOO_NEW" and info.value.retryable is False
    assert _digest(older.db) == digest and _version(older.db) == 1


def test_older_corpus_read_backup_failure_is_too_new__STO_253(
    older: Older,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    writable_dir_after: list[Path],
) -> None:
    digest = _digest(older.db)
    backups = older.db.parent / "migrations-backup"
    real_file = migrate.private_file

    def refuse_copy(path: Path) -> Path:
        if Path(path).name.endswith(".bak.tmp"):
            raise PermissionError(errno.EACCES, "permission denied")
        return real_file(path)

    def refused_once() -> None:
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="retrellysrag.storage.corpus"):
            with pytest.raises(RagError) as info:
                SqliteCorpusStore.open(older.record, "read", older.cfg)
        assert _code(info) == "STO_SCHEMA_TOO_NEW"
        assert _digest(older.db) == digest and _version(older.db) == 1
        assert not [p for p in backups.glob("*")] if backups.exists() else True
        warnings = [
            r
            for r in caplog.records
            if r.name == "retrellysrag.storage.corpus" and r.levelno == logging.WARNING
        ]
        assert len(warnings) == 1 and "PermissionError" in warnings[0].getMessage()

    monkeypatch.setattr(migrate, "private_file", refuse_copy)
    refused_once()
    monkeypatch.undo()
    if POSIX:
        backups.mkdir(exist_ok=True)
        os.chmod(backups, 0o500)
        writable_dir_after.append(backups)
        refused_once()
        os.chmod(backups, 0o700)
    # With the copy possible again, the read migrates.
    SqliteCorpusStore.open(older.record, "read", older.cfg).close()
    assert _version(older.db) == 2


def test_older_corpus_read_ignores_registry_writability__STO_253__STO_034(
    older: Older, data_home: Path
) -> None:
    with read_only_file(data_home / "registry.db"):
        store = SqliteCorpusStore.open(older.record, "read", older.cfg)
        try:
            assert _count(store, "corpus_settings") == 0
        finally:
            store.close()
    assert _version(older.db) == 2


@pytest.mark.process
def test_older_corpus_read_never_waits_for_the_lock__STO_253(
    older: Older, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = older.db.parent / "migrate.lock"
    digest = _digest(older.db)

    def refused_busy() -> None:
        started = time.monotonic()
        with pytest.raises(RagError) as info:
            SqliteCorpusStore.open(older.record, "read", older.cfg)
        assert time.monotonic() - started < 2.0
        assert _code(info) == "STO_DB_BUSY" and info.value.retryable is True
        assert "being upgraded" in info.value.message
        assert info.value.detail == {"reason": "migrating"}
        assert _version(older.db) == 1 and _digest(older.db) == digest

    child = run_py("lock_proc", "hold", str(lock_path))
    try:
        assert read_line(child) == "held"
        refused_busy()  # another process holds `migrate.lock`
        close_stdin(child)
        assert child.wait(timeout=30) == 0  # the lock is free once the child has exited
    finally:
        stop(child)

    # Another thread of this process holds the mutex and `migrate.lock`: both stay held.
    mutex, lock = migrate._thread_lock(lock_path), lock_for(lock_path)
    ready, done = threading.Event(), threading.Event()

    def holder() -> None:
        with mutex:
            assert lock.acquire(10)
            try:
                ready.set()
                done.wait(30)
            finally:
                lock.release()

    thread = threading.Thread(target=holder)
    thread.start()
    try:
        assert ready.wait(10)
        refused_busy()
        assert mutex.locked() and lock.held
    finally:
        done.set()
        thread.join(30)

    # This process holds `migrate.lock` without the mutex: counted as held, and not freed.
    assert lock.acquire(10)
    try:
        refused_busy()
        assert lock.held
    finally:
        lock.release()

    monkeypatch.setattr(migrate, "free_bytes", lambda directory: 0)
    with pytest.raises(RagError) as info:
        SqliteCorpusStore.open(older.record, "read", older.cfg)
    assert _code(info) == "STO_MIGRATION_NO_SPACE" and info.value.retryable is True
    monkeypatch.undo()
    SqliteCorpusStore.open(older.record, "read", older.cfg).close()
    assert _version(older.db) == 2


# --- the registry below a repository's version (SR-11) --------------------------------------


class _NeedsVersion2:
    """A test-only registry repository that needs the M1 registry."""

    REGISTRY_VERSION_NEEDED = 2

    def __init__(self, registry: SqliteRegistry) -> None:
        self._registry = registry

    def add_profile(self) -> None:
        self._registry.require_version(self.REGISTRY_VERSION_NEEDED)
        with self._registry._write("profile_insert") as conn:
            conn.execute(
                "INSERT INTO profiles (name, body_json, updated_at) VALUES ('p', '{}', ?)", (NOW,)
            )


def test_readonly_older_registry_answers_m0_reads__STO_034__STO_253(
    data_home: Path, tmp_path: Path
) -> None:
    cfg = config_service(data_home)
    corpus_dir = data_home / "corpora" / "c1"
    corpus_dir.mkdir(parents=True)
    uid = str(uuid7())
    conn = Migrator("corpus").open_for_write(
        corpus_dir / "corpus.db", cfg.snapshot(), backup_dir=corpus_dir / "migrations-backup"
    )
    try:
        conn.executemany(
            "INSERT INTO corpus_meta (key, value) VALUES (?, ?)",
            [("corpus_uid", uid), ("corpus_id", "c1"), ("created_at", NOW)],
        )
    finally:
        conn.close()
    registry_db = data_home / "registry.db"
    conn = Migrator("registry", m0_scripts("registry", tmp_path)).open_for_write(
        registry_db, cfg.snapshot(), backup_dir=data_home / "backups"
    )
    try:
        conn.execute(
            "INSERT INTO corpora (corpus_uid, corpus_id, path, location_kind, state, created_at,"
            " registered_at) VALUES (?, 'c1', ?, 'home', 'active', ?, ?)",
            (uid, str(corpus_dir), NOW, NOW),
        )
    finally:
        conn.close()
    digest = _digest(registry_db)

    with read_only_file(registry_db):
        reg = SqliteRegistry(settings_for(data_home), cfg)
        assert reg.readonly()
        assert [r.corpus_id for r in reg.list_corpora()] == ["c1"]
        record = reg.get_corpus("c1")
        store = SqliteCorpusStore.open(record, "read", cfg)
        try:
            assert _count(store, "sources") == 0
        finally:
            store.close()
        reg.require_version(1)
        with pytest.raises(RagError) as info:
            reg.require_version(2)
        assert _code(info) == "STO_SCHEMA_TOO_NEW" and info.value.retryable is False
        with pytest.raises(RagError) as info:
            _NeedsVersion2(reg).add_profile()
        assert _code(info) == "STO_SCHEMA_TOO_NEW"
    assert _digest(registry_db) == digest
    assert _version(registry_db) == 1

    # A writable registry is migrated at open, and the repository's version is there.
    writable, _ = make_registry(tmp_path / "writable home é")
    writable.require_version(2)
    _NeedsVersion2(writable).add_profile()
