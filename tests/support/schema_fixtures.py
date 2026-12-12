"""Databases built from the real migration scripts, and representative rows (Task 13).

`open_db` opens a database of one kind under the data home through the `Migrator` with the
scripts shipped in the package. `insert_corpus_rows` and its two siblings insert one row per
table, in foreign-key order; a table without a row here makes the STO-257 test fail, so a
later migration that adds a table must add its row.

`m0_scripts` copies the shipped `0001_base.sql` alone into a scratch directory, so a test can
build a database at version 1 (an M0 database) and then migrate it with the shipped scripts.
The upgrade checks of the M1 scripts (`0002_m1.sql`, corpus and registry) are registered here
with `migration_test`, so `test_each_migration_has_upgrade_test__STO_257` finds them whichever
test file runs alone (M1 P1 Task 4).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from importlib import resources
from pathlib import Path

from retrellysrag.model.ids import new_id, sha256_hex, source_id, source_version_id
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import DbKind
from tests.support.db_fixtures import seed_database, snapshot

CORPUS_UID = "0192a3b4-c5d6-7e8f-9a0b-1c2d3e4f5a6b"
OTHER_CORPUS_UID = "0192a3b4-c5d6-7e8f-9a0b-1c2d3e4f5a6c"
NOW = "2026-11-20T10:00:00.000Z"


def db_path(kind: DbKind, data_home: Path) -> Path:
    if kind == "corpus":
        return data_home / "corpora" / "c é1" / "corpus.db"
    if kind == "registry":
        return data_home / "registry.db"
    return data_home / "logs" / "queries.db"


def open_db(
    kind: DbKind,
    data_home: Path,
    *,
    scripts_dir: Path | None = None,
    path: Path | None = None,
    **overrides: object,
) -> sqlite3.Connection:
    """The database of `kind`, created and migrated with the package's scripts (or with the
    scripts in `scripts_dir`), at `db_path(kind, data_home)` unless `path` is given.

    With the package's scripts and no file at the target, the file is a copy of the template
    (I1 plan choice 6): the migrator then finds a current database and runs no script. A
    `scripts_dir` always migrates from scratch."""
    target = path if path is not None else db_path(kind, data_home)
    target.parent.mkdir(parents=True, exist_ok=True)
    if scripts_dir is None:
        seed_database(kind, target)
    cfg = snapshot(data_home, **overrides)
    return Migrator(kind, scripts_dir).open_for_write(
        target, cfg, backup_dir=target.parent / "backups"
    )


def m0_scripts(kind: DbKind, base: Path) -> Path:
    """A directory under `base` holding a copy of the shipped `0001_base.sql` of `kind` only."""
    target = base / f"scripts-{kind}-0001"
    target.mkdir(parents=True, exist_ok=True)
    source = resources.files("retrellysrag.storage") / "migrations" / kind / "0001_base.sql"
    (target / "0001_base.sql").write_bytes(source.read_bytes())
    return target


def user_tables(conn: sqlite3.Connection) -> set[str]:
    """The ordinary and virtual tables of `main`, without SQLite's and FTS5's shadow tables."""
    rows = conn.execute("PRAGMA table_list").fetchall()
    return {
        str(r[1])
        for r in rows
        if r[0] == "main" and r[2] in ("table", "virtual") and not str(r[1]).startswith("sqlite_")
    }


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


def insert_corpus_rows_m0(conn: sqlite3.Connection) -> tuple[str, str]:
    """One row in each table of the M0 corpus schema (`0001_base.sql`)."""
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
    return sid, svid


def insert_corpus_rows_m1(conn: sqlite3.Connection, sid: str, svid: str) -> None:
    """One row in each table the M1 corpus script (`0002_m1.sql`) adds."""
    insert(conn, "corpus_settings", key="tier", value_json='"T1"', updated_at=NOW)
    insert(
        conn,
        "ingest_skips",
        canonical_uri="file:docs/secret.env",
        reason="skipped_secret",
        content_sha256=sha("secret"),
        processing_fingerprint=sha("fp"),
        scan_mode="skip",
        recorded_at=NOW,
    )
    insert(conn, "reembed_marks", model_fingerprint=sha("space"), chunk_seq=1, marked_at=NOW)
    insert(conn, "root_identities", name="docs", case_rule="fold", probed=1, created_at=NOW)
    insert(
        conn,
        "secret_findings",
        source_version_id=svid,
        rule_id="generic-key",
        rules_version="1",
        char_start=0,
        char_end=4,
        line_start=1,
        line_end=1,
    )
    insert(conn, "tables", source_version_id=svid, table_id="tb_1", n_rows=1, n_cols=1)
    insert(
        conn,
        "table_cells",
        source_version_id=svid,
        table_id="tb_1",
        row_idx=0,
        col_idx=0,
        row_span=1,
        col_span=1,
        text="x",
        header_kind="none",
    )
    conn.execute(
        "INSERT INTO chunk_fts (rowid, heading, header, prefix, body, ident)"
        " VALUES (1, '', '', '', 'x', '')"
    )
    insert(
        conn,
        "embedding_spaces",
        model_fingerprint=sha("fp"),
        state="active",
        dim=4,
        db_dtype="float32",
        fingerprint_json="{}",
        created_at=NOW,
    )
    insert(
        conn,
        "embeddings",
        model_fingerprint=sha("fp"),
        chunk_seq=1,
        vector=b"\x00" * 16,
        index_text_sha256=sha("x"),
        truncated=0,
        embedded_at=NOW,
    )
    insert(
        conn,
        "result_cache",
        cache_key="ck",
        home_epoch=1,
        epochs_json="{}",
        created_at=NOW,
        last_used_at=NOW,
        value_z=b"z",
    )
    insert(
        conn,
        "golden_queries",
        golden_id="gq_1",
        status="active",
        answerable=1,
        review="confirmed",
        created_at=NOW,
        body_json="{}",
    )
    insert(
        conn,
        "golden_entries",
        golden_id="gq_1",
        entry_no=0,
        source_id=sid,
        content_sha256=sha("x"),
        grade=2,
        state="valid",
        body_json="{}",
    )
    insert(conn, "eval_records", kind="probe", subject="s", created_at=NOW, body_json="{}")


def insert_corpus_rows(conn: sqlite3.Connection) -> None:
    sid, svid = insert_corpus_rows_m0(conn)
    insert_corpus_rows_m1(conn, sid, svid)


def insert_registry_rows_m0(conn: sqlite3.Connection) -> None:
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


def insert_registry_rows_m1(conn: sqlite3.Connection) -> None:
    """One row in each table the M1 registry script (`0002_m1.sql`) adds."""
    insert(conn, "profiles", name="default", body_json="{}", updated_at=NOW)
    insert(conn, "audit_events", event_id="au_1", at=NOW, action="system.migrate", body_json="{}")
    insert(
        conn,
        "snapshots",
        snapshot_id="sn_1",
        corpus_uid=CORPUS_UID,
        kind="manual",
        state="complete",
        created_at=NOW,
        body_json="{}",
    )


def insert_registry_rows(conn: sqlite3.Connection) -> None:
    insert_registry_rows_m0(conn)
    insert_registry_rows_m1(conn)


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


# --- the M1 upgrade checks (STO-257) --------------------------------------------------------

M1_CORPUS_TABLES = frozenset(
    {
        "corpus_settings",
        "root_identities",
        "secret_findings",
        "tables",
        "table_cells",
        "chunk_fts",
        "embedding_spaces",
        "embeddings",
        "result_cache",
        "golden_queries",
        "golden_entries",
        "eval_records",
        "ingest_skips",  # M1 P2 Task 10 (spec 02 section 5, Ingestion records)
        "reembed_marks",  # M1 P2 Task 10 (spec 02 section 5, Re-embed marks)
    }
)
M1_REGISTRY_TABLES = frozenset({"profiles", "audit_events", "snapshots"})
M1_REGISTRY_CORPORA_COLUMNS = (
    "description",
    "previous_ids_json",
    "cloud_permission",
    "cloud_decided_at",
    "updated_at",
)
# `corpus_meta` rows a migration writes or rewrites; every other row stays as it was.
_MIGRATION_META_KEYS = frozenset(
    {
        "schema_version",
        "min_compatible_version",
        "keyword_options",
        "artifact_seq_high",
        "keyword_rebuild_pending",
    }
)
KEYWORD_OPTIONS_DEFAULT = {"split_identifiers": True, "trigram": False}


def _dump(conn: sqlite3.Connection, table: str, cols: str = "*") -> list[tuple[object, ...]]:
    rows = conn.execute(f"SELECT {cols} FROM {table}").fetchall()  # noqa: S608
    return sorted((tuple(r) for r in rows), key=repr)


def _upgrade_path(data_home: Path, kind: DbKind) -> Path:
    """Apart from `db_path`, so the version-1 check of the same data home does not collide."""
    return data_home / "upgrade 0002" / f"{kind}.db"


def _assert_sound(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@migration_test("corpus", 2)
def check_corpus_0002(data_home: Path) -> None:
    """A version-1 corpus with one row per M0 table (an indexed chunk, `artifact_seq` 7)
    migrates to version 2 with every row kept, the M1 tables empty, the M1 meta rows, the
    new `jobs.busy_s` at 0 (STO-347) and the new `dead_letters` columns null (STO-167)."""
    path = _upgrade_path(data_home, "corpus")
    scripts_dir = m0_scripts("corpus", data_home.parent / "m0 scripts é")
    conn = open_db("corpus", data_home, scripts_dir=scripts_dir, path=path)
    try:
        insert_corpus_rows_m0(conn)
        conn.execute("UPDATE chunks SET indexed = 1")
        conn.execute("UPDATE derived_artifacts SET artifact_seq = 7")
        m0_tables = user_tables(conn)
        before = {t: _dump(conn, t) for t in m0_tables}
        m0_columns = {
            t: ", ".join(r[1] for r in conn.execute(f"PRAGMA table_info({t})"))
            for t in ("jobs", "dead_letters")
        }
    finally:
        conn.close()
    conn = open_db("corpus", data_home, path=path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        _assert_sound(conn)
        assert user_tables(conn) == m0_tables | M1_CORPUS_TABLES
        for table, rows in before.items():
            # `jobs` gains `busy_s` (STO-347) and `dead_letters` its hash and fingerprint
            # (STO-167): their M0 columns are kept, the new ones checked below.
            after = _dump(conn, table, m0_columns.get(table, "*"))
            if table == "corpus_meta":
                keep = [r for r in rows if r[0] not in _MIGRATION_META_KEYS]
                assert [r for r in after if r[0] not in _MIGRATION_META_KEYS] == keep
            elif table == "schema_migrations":
                assert after[: len(rows)] == rows and len(after) == len(rows) + 1
            else:
                assert after == rows, table
        assert conn.execute("SELECT busy_s FROM jobs").fetchall() == [(0,)]
        assert conn.execute(
            "SELECT content_sha256, processing_fingerprint FROM dead_letters"
        ).fetchall() == [(None, None)]
        meta = dict(conn.execute("SELECT key, value FROM corpus_meta").fetchall())
        assert meta["artifact_seq_high"] == "7"
        assert meta["min_compatible_version"] == "1"
        assert json.loads(meta["keyword_options"]) == KEYWORD_OPTIONS_DEFAULT
        assert meta["keyword_rebuild_pending"] == "2"  # an indexed chunk, no keyword row yet
        for table in M1_CORPUS_TABLES:
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]  # noqa: S608
            assert count == 0, table
    finally:
        conn.close()


@migration_test("registry", 2)
def check_registry_0002(data_home: Path) -> None:
    """A version-1 registry with one row per M0 table migrates to version 2: the rows keep
    their M0 columns, the new `corpora` columns take their defaults and `updated_at` the
    registration time, `released_at` is null, and the M1 tables are empty."""
    path = _upgrade_path(data_home, "registry")
    scripts_dir = m0_scripts("registry", data_home.parent / "m0 scripts é")
    conn = open_db("registry", data_home, scripts_dir=scripts_dir, path=path)
    try:
        insert_registry_rows_m0(conn)
        m0_tables = user_tables(conn)
        before = {t: _dump(conn, t) for t in m0_tables}
        m0_columns = {
            t: ", ".join(str(c[1]) for c in conn.execute(f"PRAGMA table_info({t})"))
            for t in m0_tables
        }
    finally:
        conn.close()
    conn = open_db("registry", data_home, path=path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        _assert_sound(conn)
        assert user_tables(conn) == m0_tables | M1_REGISTRY_TABLES
        for table, rows in before.items():
            after = _dump(conn, table, m0_columns[table])
            if table == "registry_meta":
                keep = [r for r in rows if r[0] not in _MIGRATION_META_KEYS]
                assert [r for r in after if r[0] not in _MIGRATION_META_KEYS] == keep
            elif table == "schema_migrations":
                assert after[: len(rows)] == rows and len(after) == len(rows) + 1
            else:
                assert after == rows, table
        meta = dict(conn.execute("SELECT key, value FROM registry_meta").fetchall())
        assert meta["min_compatible_version"] == "1"
        assert "keyword_rebuild_pending" not in meta
        rows = conn.execute(
            "SELECT description, previous_ids_json, cloud_permission, cloud_decided_at,"
            " updated_at = registered_at FROM corpora"
        ).fetchall()
        assert rows == [(None, "[]", "unset", None, 1)]
        assert conn.execute("SELECT released_at FROM worker_leases").fetchall() == [(None,)]
        for table in M1_REGISTRY_TABLES:
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]  # noqa: S608
            assert count == 0, table
    finally:
        conn.close()
