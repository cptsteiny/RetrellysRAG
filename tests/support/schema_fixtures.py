"""Databases built from the real migration scripts, and representative rows (Task 13).

`open_db` opens a database of one kind under the data home through the `Migrator` with the
scripts shipped in the package. `insert_corpus_rows` and its two siblings insert one row per
table, in foreign-key order; a table without a row here makes the STO-257 test fail, so a
later migration that adds a table must add its row.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

from retrellysrag.model.ids import new_id, sha256_hex, source_id, source_version_id
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import DbKind
from tests.support.db_fixtures import snapshot

CORPUS_UID = "0192a3b4-c5d6-7e8f-9a0b-1c2d3e4f5a6b"
OTHER_CORPUS_UID = "0192a3b4-c5d6-7e8f-9a0b-1c2d3e4f5a6c"
NOW = "2026-11-20T10:00:00.000Z"


def db_path(kind: DbKind, data_home: Path) -> Path:
    if kind == "corpus":
        return data_home / "corpora" / "c é1" / "corpus.db"
    if kind == "registry":
        return data_home / "registry.db"
    return data_home / "logs" / "queries.db"


def open_db(kind: DbKind, data_home: Path, **overrides: object) -> sqlite3.Connection:
    """The database of `kind`, created and migrated with the package's scripts."""
    path = db_path(kind, data_home)
    path.parent.mkdir(parents=True, exist_ok=True)
    cfg = snapshot(data_home, **overrides)
    return Migrator(kind).open_for_write(path, cfg, backup_dir=data_home / "backups")


def tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name"
    ).fetchall()
    return [str(r[0]) for r in rows]


def columns(conn: sqlite3.Connection, table: str) -> list[sqlite3.Row | tuple[object, ...]]:
    """`PRAGMA table_info` rows: (cid, name, type, notnull, dflt_value, pk)."""
    return conn.execute(f"PRAGMA table_info({table})").fetchall()


def column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(c[1]) for c in columns(conn, table)}


def sha(label: str) -> str:
    return sha256_hex(label.encode("utf-8"))


def insert(conn: sqlite3.Connection, table: str, **values: object) -> None:
    names = ", ".join(values)
    marks = ", ".join(f":{k}" for k in values)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", values)


def add_source(
    conn: sqlite3.Connection, uri: str = "file:docs/a.md", uid: str = CORPUS_UID
) -> tuple[str, str]:
    """A source with one current version; returns (source_id, source_version_id)."""
    sid = source_id(uid, uri)
    content = sha(uri)
    svid = source_version_id(sid, content)
    insert(
        conn,
        "sources",
        source_id=sid,
        canonical_uri=uri,
        uri_kind="file",
        status="active",
        current_version_id=svid,
        first_seen_at=NOW,
    )
    insert(
        conn,
        "source_versions",
        source_version_id=svid,
        source_id=sid,
        content_sha256=content,
        size_bytes=10,
        status="current",
        ingest_state="recorded",
        ingested_at=NOW,
        original_state="stored",
    )
    return sid, svid


def insert_corpus_rows(conn: sqlite3.Connection) -> None:
    sid, svid = add_source(conn)
    insert(conn, "corpus_meta", key="corpus_uid", value=CORPUS_UID)
    insert(
        conn,
        "extracted_texts",
        source_version_id=svid,
        text_z=b"x",
        text_sha256=sha("t"),
        char_count=1,
        line_count=1,
    )
    insert(
        conn,
        "originals",
        content_sha256=sha("file:docs/a.md"),
        size_bytes=10,
        stored_at=NOW,
        storage_ref="originals/ab/cd",
    )
    insert(
        conn,
        "ledger_events",
        event_id=new_id("ev"),
        at=NOW,
        source_id=sid,
        source_version_id=svid,
        kind="added",
    )
    insert(
        conn,
        "origin_records",
        origin_id="or_1",
        source_id=sid,
        source_version_id=svid,
        acquired_at=NOW,
        acquired_on_host="host",
    )
    insert(
        conn,
        "date_candidates",
        candidate_id="dc_1",
        source_version_id=svid,
        kind="fs_mtime",
        value="2026-01-01",
        precision="day",
        found_in="filesystem",
        confidence=0.5,
        extractor="fs-1",
    )
    conn.execute(
        "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
        " block_type, chunker_name, chunker_version) VALUES"
        " ('ch_1', ?, 'x', ?, '[]', 0, 'paragraph', 'c', '1')",
        (sid, sha("x")),
    )
    insert(
        conn,
        "chunk_placements",
        source_version_id=svid,
        ordinal=0,
        chunk_seq=1,
        char_start=0,
        char_end=1,
        line_start=1,
        line_end=1,
    )
    insert(
        conn,
        "chunk_regions",
        source_version_id=svid,
        ordinal=0,
        region_no=0,
        page=1,
        x0=0.0,
        y0=0.0,
        x1=1.0,
        y1=1.0,
        coord_origin="top-left",
        unit="pt",
        page_width=100.0,
        page_height=100.0,
    )
    insert(
        conn,
        "derived_artifacts",
        artifact_id="ar_1",
        artifact_seq=1,
        kind="context_prefix",
        text="p",
        text_sha256=sha("p"),
        generator_kind="algorithm",
        parameters_json="{}",
        code_version="0.1",
        generator_fingerprint=sha("g"),
        input_fingerprint=sha("i"),
        status="valid",
        generated_at=NOW,
    )
    insert(
        conn,
        "derivation_links",
        artifact_id="ar_1",
        input_kind="chunk",
        input_id="ch_1",
        role="support",
        input_hash=sha("x"),
    )
    job_id = new_id("job")
    insert(conn, "jobs", job_id=job_id, kind="test", cost_class="free", created_at=NOW)
    insert(conn, "job_checkpoints", job_id=job_id, unit_key="u1", done_at=NOW)
    insert(conn, "run_reports", job_id=job_id, report_json="{}", created_at=NOW)
    insert(
        conn,
        "dead_letters",
        kind="document",
        subject="s",
        step="parse",
        error_code="E",
        message="m",
        first_seen_at=NOW,
        last_seen_at=NOW,
    )


def insert_registry_rows(conn: sqlite3.Connection) -> None:
    insert(conn, "registry_meta", key="created_at", value=NOW)
    insert(
        conn,
        "corpora",
        corpus_uid=CORPUS_UID,
        corpus_id="c1",
        path="corpora/c1",
        location_kind="home",
        created_at=NOW,
        registered_at=NOW,
    )
    insert(conn, "worker_leases", corpus_uid=CORPUS_UID, generation=1)
    insert(
        conn,
        "pending_approvals",
        approval_id=new_id("ap"),
        kind="tool_call",
        tool="t",
        parameters_json="{}",
        summary="s",
        requested_at=NOW,
        requested_by="cli",
    )


def insert_querylog_rows(conn: sqlite3.Connection) -> None:
    insert(conn, "querylog_meta", key="created_at", value=NOW)


ROW_INSERTERS: dict[DbKind, Callable[[sqlite3.Connection], None]] = {
    "corpus": insert_corpus_rows,
    "registry": insert_registry_rows,
    "querylog": insert_querylog_rows,
}

# (kind, version) -> the check that shows the migration works. A migration without an entry
# fails `assert_migration_tested`.
MIGRATION_TESTS: dict[tuple[DbKind, int], Callable[[Path], None]] = {}


def migration_test(kind: DbKind, version: int) -> Callable[[Callable[[Path], None]], Callable]:
    def register(func: Callable[[Path], None]) -> Callable[[Path], None]:
        MIGRATION_TESTS[(kind, version)] = func
        return func

    return register


def assert_migration_tested(kind: DbKind, version: int) -> Callable[[Path], None]:
    """The registered check for a migration; fails when a migration has none (STO-257)."""
    check = MIGRATION_TESTS.get((kind, version))
    assert check is not None, f"{kind} migration {version:04d} has no upgrade test"
    return check
