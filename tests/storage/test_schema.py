"""The base schemas (M0 plan Task 13): corpus, registry and query-log migrations 0001.

Databases live under the `data_home` fixture path (a space and an `é`).
"""

from __future__ import annotations

import sqlite3
import zlib
from importlib import resources
from pathlib import Path

import pytest

from retrellysrag.model.ids import ID_PATTERNS, new_id, source_id
from retrellysrag.storage.chunks import line_count_of
from retrellysrag.storage.migrate import Migrator
from retrellysrag.storage.sqlite import DbKind
from retrellysrag.storage.texts import (
    compress_text,
    decompress_text,
    placement_mismatches,
    ref_count,
)
from tests.support.db_fixtures import snapshot
from tests.support.schema_fixtures import (
    CORPUS_UID,
    M1_CORPUS_TABLES,
    M1_REGISTRY_CORPORA_COLUMNS,
    MIGRATION_TESTS,
    NOW,
    OTHER_CORPUS_UID,
    ROW_INSERTERS,
    add_source,
    assert_migration_tested,
    column_names,
    columns,
    insert,
    m0_scripts,
    migration_test,
    open_db,
    sha,
    tables,
)

KINDS: tuple[DbKind, ...] = ("corpus", "registry", "querylog")

CORPUS_TABLES = {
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
REGISTRY_TABLES = {
    "schema_migrations",
    "registry_meta",
    "corpora",
    "worker_leases",
    "pending_approvals",
}
QUERYLOG_TABLES = {"schema_migrations", "querylog_meta"}


def _check_base(kind: DbKind):
    def check(data_home: Path) -> None:
        conn = open_db(kind, data_home)
        try:
            ROW_INSERTERS[kind](conn)
            assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            represented = set(tables(conn))
            assert represented  # every table above received a row from its inserter
            for table in represented - {"schema_migrations", "index_epoch"}:
                count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                assert count >= 1, f"{kind}.{table} has no representative row"
        finally:
            conn.close()

    return check


for _kind in KINDS:
    migration_test(_kind, 1)(_check_base(_kind))


# --- STO-257 --------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_each_migration_has_upgrade_test__STO_257(kind: DbKind, data_home: Path) -> None:
    known = Migrator(kind).known()
    assert [m.version for m in known] == list(range(1, len(known) + 1))
    assert known, f"no {kind} migration is shipped"
    for migration in known:
        assert_migration_tested(kind, migration.version)(data_home)
    assert {v for (k, v) in MIGRATION_TESTS if k == kind} == {m.version for m in known}


def test_untested_migration_is_reported__STO_257() -> None:
    with pytest.raises(AssertionError, match="has no upgrade test"):
        assert_migration_tested("corpus", 99)


def test_scripts_ship_in_the_package__STO_251() -> None:
    root = resources.files("retrellysrag.storage") / "migrations"
    for kind in KINDS:
        script = root / kind / "0001_base.sql"
        assert script.is_file()
        assert script.read_text(encoding="utf-8").startswith("-- additive:")
    for kind in ("corpus", "registry"):  # the M1 scripts (M1 P1 Task 4)
        script = root / kind / "0002_m1.sql"
        assert script.is_file()
        assert script.read_text(encoding="utf-8").startswith("-- additive: true")
    assert [m.version for m in Migrator("corpus").known()] == [1, 2]
    assert [m.version for m in Migrator("registry").known()] == [1, 2]
    assert [m.version for m in Migrator("querylog").known()] == [1]


def test_table_sets_are_the_m0_sets_of_spec_02_section_21__STO_257(
    data_home: Path, tmp_path: Path
) -> None:
    for kind, expected in (
        ("corpus", CORPUS_TABLES),
        ("registry", REGISTRY_TABLES),
        ("querylog", QUERYLOG_TABLES),
    ):
        # Version 1 is built from the shipped `0001_base.sql` alone.
        conn = open_db(kind, data_home, scripts_dir=m0_scripts(kind, tmp_path))  # type: ignore[arg-type]
        try:
            names = {t for t in tables(conn)}
            assert names == expected
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            assert version == 1
            recorded = conn.execute("SELECT version, name FROM schema_migrations").fetchall()
            assert recorded == [(1, "base")]
        finally:
            conn.close()


def test_base_migration_inserts_the_fence_at_zero__STO_197(data_home: Path) -> None:
    """The corpus fence row exists from creation with the value 0 (spec 02 STO-197)."""
    conn = open_db("corpus", data_home)
    try:
        rows = conn.execute(
            "SELECT value, CAST(value AS INTEGER) FROM corpus_meta WHERE key = 'lease_generation'"
        ).fetchall()
    finally:
        conn.close()
    assert rows == [("0", 0)]


# --- STO-071 --------------------------------------------------------------------------------


def test_ledger_rejects_update_delete__STO_071(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        sid, svid = add_source(conn)
        event_id = new_id("ev")
        insert(
            conn,
            "ledger_events",
            event_id=event_id,
            at=NOW,
            source_id=sid,
            source_version_id=svid,
            kind="added",
            detail_json='{"chunk_count": 3}',
        )
        with pytest.raises(sqlite3.IntegrityError, match="ledger_events is append-only"):
            conn.execute(
                "UPDATE ledger_events SET kind = 'removed' WHERE event_id = ?", (event_id,)
            )
        with pytest.raises(sqlite3.IntegrityError, match="ledger_events is append-only"):
            conn.execute("DELETE FROM ledger_events WHERE event_id = ?", (event_id,))
        with pytest.raises(sqlite3.IntegrityError, match="ledger_events is append-only"):
            conn.execute("DELETE FROM ledger_events")
        assert conn.execute("SELECT count(*), min(kind) FROM ledger_events").fetchone() == (
            1,
            "added",
        )
        with pytest.raises(sqlite3.IntegrityError):  # the kinds are the seven of spec 01
            insert(conn, "ledger_events", event_id="x", at=NOW, source_id=sid, kind="renamed")
    finally:
        conn.close()


# --- STO-072 --------------------------------------------------------------------------------


def test_ref_count_computed__STO_072(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        assert "ref_count" not in column_names(conn, "originals")
        sid, _ = add_source(conn, "file:a.md")
        shared = sha("shared bytes")
        for suffix, state in (("1", "stored"), ("2", "purged")):
            insert(
                conn,
                "source_versions",
                source_version_id=f"sv_{suffix:0<20}",
                source_id=sid,
                content_sha256=shared,
                size_bytes=1,
                status="superseded",
                ingest_state="recorded",
                ingested_at=NOW,
                original_state=state,
            )
        assert ref_count(conn, shared) == 1
        assert ref_count(conn, sha("no such object")) == 0
        conn.execute("UPDATE source_versions SET original_state = 'stored'")
        assert ref_count(conn, shared) == 2
    finally:
        conn.close()


# --- STO-075 --------------------------------------------------------------------------------


def _add_text(conn: sqlite3.Connection, svid: str, text: str, level: int) -> None:
    insert(
        conn,
        "extracted_texts",
        source_version_id=svid,
        text_z=compress_text(text, level),
        text_sha256=sha(text),
        char_count=len(text),
        line_count=line_count_of(text),  # DAT-104: a final "\n" opens no line
    )


def _add_chunk_with_placement(
    conn: sqlite3.Connection,
    sid: str,
    svid: str,
    *,
    ordinal: int,
    chunk_id: str,
    text: str,
    start: int,
    end: int,
) -> None:
    conn.execute(
        "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path, occurrence,"
        " block_type, chunker_name, chunker_version) VALUES (?, ?, ?, ?, '[]', 0, 'paragraph',"
        " 'c', '1')",
        (chunk_id, sid, text, sha(text)),
    )
    seq = conn.execute("SELECT chunk_seq FROM chunks WHERE chunk_id = ?", (chunk_id,)).fetchone()[0]
    insert(
        conn,
        "chunk_placements",
        source_version_id=svid,
        ordinal=ordinal,
        chunk_seq=seq,
        char_start=start,
        char_end=end,
        line_start=1,
        line_end=1,
    )


def _two_versions_three_placements(conn: sqlite3.Connection, level: int) -> tuple[str, str]:
    sid, v1 = add_source(conn, "file:docs/a.md")
    text1 = "alpha beta\ngamma delta é"
    text2 = "alpha beta\ngamma delta é plus a new tail"
    _add_text(conn, v1, text1, level)
    v2 = "sv_" + "2" * 20
    insert(
        conn,
        "source_versions",
        source_version_id=v2,
        source_id=sid,
        content_sha256=sha("v2"),
        size_bytes=2,
        status="current",
        ingest_state="recorded",
        ingested_at=NOW,
        original_state="not_stored",
    )
    _add_text(conn, v2, text2, level)
    _add_chunk_with_placement(
        conn, sid, v1, ordinal=0, chunk_id="ch_a", text="alpha beta", start=0, end=10
    )
    _add_chunk_with_placement(
        conn, sid, v1, ordinal=1, chunk_id="ch_b", text="gamma delta é", start=11, end=24
    )
    # The first chunk is the same chunk in the second version (MST-062): one more placement.
    seq = conn.execute("SELECT chunk_seq FROM chunks WHERE chunk_id = 'ch_a'").fetchone()[0]
    insert(
        conn,
        "chunk_placements",
        source_version_id=v2,
        ordinal=0,
        chunk_seq=seq,
        char_start=0,
        char_end=10,
        line_start=1,
        line_end=1,
    )
    return v1, v2


def test_text_compressed_and_placements_match__STO_075(data_home: Path) -> None:
    cfg = snapshot(data_home)
    level = cfg.get("data.text.compression_level")
    assert level == 6
    conn = open_db("corpus", data_home)
    try:
        v1, v2 = _two_versions_three_placements(conn, int(level))
        blob = conn.execute(
            "SELECT text_z FROM extracted_texts WHERE source_version_id = ?", (v1,)
        ).fetchone()[0]
        assert isinstance(blob, bytes)
        assert decompress_text(blob) == "alpha beta\ngamma delta é"
        assert zlib.decompress(blob).decode("utf-8") == "alpha beta\ngamma delta é"
        assert conn.execute("SELECT DISTINCT compression FROM extracted_texts").fetchall() == [
            ("zlib",)
        ]
        assert conn.execute("SELECT count(*) FROM chunk_placements").fetchone()[0] == 3
        assert placement_mismatches(conn, sample_pct=None) == []
        assert placement_mismatches(conn, sample_pct=100) == []
        # A corrupted placement offset is reported, with its version and ordinal.
        conn.execute(
            "UPDATE chunk_placements SET char_start = 1, char_end = 11"
            " WHERE source_version_id = ? AND ordinal = 1",
            (v1,),
        )
        assert placement_mismatches(conn, sample_pct=None) == [(v1, 1)]
        assert placement_mismatches(conn, sample_pct=100) == [(v1, 1)]
        assert placement_mismatches(conn, sample_pct=0) == []
        # An offset past the end of the text is a mismatch too.
        conn.execute(
            "UPDATE chunk_placements SET char_start = 0, char_end = 900"
            " WHERE source_version_id = ? AND ordinal = 0",
            (v2,),
        )
        assert set(placement_mismatches(conn, sample_pct=None)) == {(v1, 1), (v2, 0)}
    finally:
        conn.close()


def test_compression_level_is_the_configured_one__STO_075(data_home: Path) -> None:
    text = "the same line again\n" * 200
    assert compress_text(text, 6)[:2] == b"\x78\x9c"
    assert compress_text(text, 9)[:2] == b"\x78\xda"
    assert compress_text(text, 1)[:2] == b"\x78\x01"
    assert decompress_text(compress_text(text, 9)) == text
    assert (
        snapshot(data_home, data__text__compression_level=9).get("data.text.compression_level") == 9
    )
    assert decompress_text(compress_text("", 6)) == ""
    with pytest.raises(ValueError):
        compress_text("x", 10)


# --- DAT-002 --------------------------------------------------------------------------------


def test_rows_reach_one_corpus_uid__DAT_002(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        for table in tables(conn):
            assert "corpus_uid" not in column_names(conn, table), table
            for fk in conn.execute(f"PRAGMA foreign_key_list({table})").fetchall():
                # Every reference stays inside the corpus database (M0 and M1 tables).
                assert fk[2] in CORPUS_TABLES | M1_CORPUS_TABLES, f"{table} references {fk[2]}"
        insert(conn, "corpus_meta", key="corpus_uid", value=CORPUS_UID)
        assert conn.execute(
            "SELECT value FROM corpus_meta WHERE key = 'corpus_uid'"
        ).fetchone() == (CORPUS_UID,)
        uri = "file:docs/a.md"
        sid, _ = add_source(conn, uri, CORPUS_UID)
        assert ID_PATTERNS["source_id"].fullmatch(sid)
        assert sid == source_id(CORPUS_UID, uri)
        assert sid != source_id(OTHER_CORPUS_UID, uri)
    finally:
        conn.close()


# --- DAT-003 --------------------------------------------------------------------------------

NULLABLE_BY_SPEC_01 = {
    "sources": {"title", "mimetype", "authority_class", "tags", "current_version_id"},
    "source_versions": {
        "source_modified_at",
        "source_mtime_ns",
        "superseded_at",
        "removed_at",
        "expired_at",
        "replaced_by",
        "parser_name",
        "parser_version",
        "extracted_text_sha256",
        "processing_fingerprint",
        "parse_status",
        "doc_properties",
        "scope_hints",
        "page_count",
        "language",
        "secret_scan_mode",
        "secret_rules_version",
    },
    "chunks": {"index_header", "token_count"},
    "chunk_placements": {
        "page_start",
        "page_end",
        "page_label",
        "table_id",
        "figure_id",
        "cell_range",
        "symbol_path",
        "byte_start",
        "byte_end",
        "native",
        "parent_seq",
        "prev_seq",
        "next_seq",
    },
    "chunk_regions": {"char_start", "char_end"},
    "date_candidates": {"raw_text", "char_start", "char_end"},
    "derived_artifacts": {
        "text",
        "provider",
        "model",
        "model_version",
        "prompt_sha256",
        "invalidated_at",
        "invalid_reason",
    },
}


def test_unknown_values_stored_as_null__DAT_003(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        _, svid = add_source(conn)
        row = conn.execute(
            "SELECT language, page_count, source_mtime_ns, doc_properties, scope_hints,"
            " parse_status FROM source_versions WHERE source_version_id = ?",
            (svid,),
        ).fetchone()
        assert row == (None, None, None, None, None, None)
        # Spec 01 marks these nullable: the schema allows null and gives no default for them.
        for table, names in NULLABLE_BY_SPEC_01.items():
            by_name = {str(c[1]): c for c in columns(conn, table)}
            for name in names:
                _, _, _, notnull, default, _ = by_name[name]
                assert notnull == 0, f"{table}.{name} must be nullable"
                assert default is None, f"{table}.{name} must have no default"
        # No nullable column anywhere defaults to an empty string or a zero (DAT-003).
        for table in tables(conn):
            for _, name, _, notnull, default, _ in columns(conn, table):
                if notnull == 0 and default is not None:
                    assert default not in ("''", "0"), f"{table}.{name}"
    finally:
        conn.close()


# --- the shape the job queue, the lease and the approvals rely on ---------------------------

JOBS_COLUMNS = {
    "job_id",
    "kind",
    "cost_class",
    "state",
    "parameters_json",
    "estimate_json",
    "progress_json",
    "result_json",
    "created_at",
    "started_at",
    "finished_at",
    "priority",
    "not_before",
    "parent_job_id",
    "requested_by",
    "control",
    "pause_reason",
    "consent_ref",
    "approval_id",
    "wait_for",
    "lease_holder",
    "lease_generation",
    "attempts",
    "crash_resumes",
    "error_code",
    "error_message",
    "busy_s",  # added by the M1 corpus script (STO-347)
}


def test_jobs_table_has_the_columns_of_section_12__STO_160__STO_161__STO_164__STO_166(
    data_home: Path,
) -> None:
    conn = open_db("corpus", data_home)
    try:
        assert column_names(conn, "jobs") == JOBS_COLUMNS
        by_name = {str(c[1]): c for c in columns(conn, "jobs")}
        assert by_name["state"][4] == "'queued'"
        assert by_name["priority"][4] == "0"
        assert by_name["control"][4] == "'none'"
        assert by_name["attempts"][4] == "0"
        assert by_name["crash_resumes"][4] == "0"
        assert "dead_letter_count" not in JOBS_COLUMNS  # computed from dead_letters (STO-167)
        indexes = {r[1] for r in conn.execute("PRAGMA index_list(jobs)").fetchall()}
        assert {"jobs_state_priority_created", "jobs_kind"} <= indexes
        info = conn.execute("PRAGMA index_info(jobs_state_priority_created)").fetchall()
        assert [r[2] for r in info] == ["state", "priority", "created_at"]

        def job(**over: object) -> None:
            base: dict[str, object] = {
                "job_id": new_id("job"),
                "kind": "k",
                "cost_class": "free",
                "created_at": NOW,
            }
            insert(conn, "jobs", **{**base, **over})

        for state in ("queued", "running", "paused", "succeeded", "failed", "cancelled"):
            job(state=state)
        for bad in (
            {"state": "done"},
            {"cost_class": "expensive"},
            {"control": "stop"},
            {"pause_reason": "tired"},
            {"wait_for": "never"},
            {"parameters_json": "{not json"},
        ):
            with pytest.raises(sqlite3.IntegrityError):
                job(**bad)
        for reason in ("deferred", "consent", "access", "budget", "disk"):
            job(state="paused", control="pause", pause_reason=reason)
        for wait in ("cost", "overrun", "cloud_permission", "download"):
            job(wait_for=wait)
        for cost in ("free", "cpu-heavy", "paid", "delegated"):
            job(cost_class=cost)
        fresh = conn.execute("SELECT state, priority, attempts, crash_resumes FROM jobs").fetchone()
        assert fresh == ("queued", 0, 0, 0)
        # The claim of STO-161 runs on this schema.
        job(priority=-10)
        claimed = conn.execute(
            "UPDATE jobs SET state='running', lease_holder='wk_x', lease_generation=3,"
            " started_at=COALESCE(started_at, ?), attempts=attempts+1"
            " WHERE job_id=(SELECT job_id FROM jobs WHERE state='queued'"
            " AND (not_before IS NULL OR not_before<=?) ORDER BY priority DESC, created_at"
            " LIMIT 1) RETURNING job_id, attempts, lease_generation",
            (NOW, NOW),
        ).fetchall()
        assert len(claimed) == 1 and claimed[0][1:] == (1, 3)
        # A job's checkpoint and report need the job row (foreign keys are on).
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "job_checkpoints", job_id="job_missing", unit_key="u", done_at=NOW)
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "run_reports", job_id="job_missing", report_json="{}", created_at=NOW)
    finally:
        conn.close()


def test_worker_leases_and_approvals_columns__STO_196__STO_160(data_home: Path) -> None:
    conn = open_db("registry", data_home)
    try:
        assert column_names(conn, "worker_leases") == {
            "corpus_uid",
            "holder_id",
            "pid",
            "host",
            "process_started_at",
            "holder_kind",
            "generation",
            "acquired_at",
            "heartbeat_at",
            "holds_os_lock",
            "yield_requested",
            "released_at",  # M1 (STO-342)
        }
        assert column_names(conn, "pending_approvals") == {
            "approval_id",
            "kind",
            "tool",
            "parameters_json",
            "summary",
            "requested_at",
            "requested_by",
            "state",
            "decided_at",
            "decided_by",
            "result_json",
        }
        assert column_names(conn, "corpora") == {
            "corpus_uid",
            "corpus_id",
            "path",
            "location_kind",
            "state",
            "created_at",
            "registered_at",
            *M1_REGISTRY_CORPORA_COLUMNS,  # M1 (spec 07 section 4)
        }
        # A lease row may exist without a holder (released) and keeps its generation.
        insert(conn, "worker_leases", corpus_uid="u1", generation=4)
        row = conn.execute(
            "SELECT holder_id, heartbeat_at, holds_os_lock, yield_requested FROM worker_leases"
        ).fetchone()
        assert row == (None, None, 0, 0)
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "worker_leases", corpus_uid="u2", generation=1, holder_kind="daemon")
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "worker_leases", corpus_uid="u3", generation=1, holds_os_lock=2)
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "worker_leases", corpus_uid="u1", generation=5)  # one row per corpus
        # The compare-and-set a later milestone relies on works on this table.
        ap = new_id("ap")
        insert(
            conn,
            "pending_approvals",
            approval_id=ap,
            kind="download",
            tool="t",
            parameters_json='{"a": 1}',
            summary="s",
            requested_at=NOW,
            requested_by="cli",
        )
        assert conn.execute("SELECT state FROM pending_approvals").fetchone() == ("pending",)
        for state in ("approved", "denied", "expired", "done", "failed"):
            conn.execute("UPDATE pending_approvals SET state = ?", (state,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE pending_approvals SET state = 'maybe'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE pending_approvals SET kind = 'chat'")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE pending_approvals SET parameters_json = 'nope'")
        # Corpus ids are unique and the location kinds are the two of spec 02.
        insert(
            conn,
            "corpora",
            corpus_uid="u1",
            corpus_id="same",
            path="p",
            location_kind="external",
            created_at=NOW,
            registered_at=NOW,
        )
        with pytest.raises(sqlite3.IntegrityError):
            insert(
                conn,
                "corpora",
                corpus_uid="u2",
                corpus_id="same",
                path="p",
                location_kind="home",
                created_at=NOW,
                registered_at=NOW,
            )
    finally:
        conn.close()


# --- the corpus tables the later tasks build on ----------------------------------------------


def test_epoch_row_chunk_seq_and_without_rowid_tables__STO_150(
    data_home: Path, tmp_path: Path
) -> None:
    conn = open_db("corpus", data_home)
    try:
        row = conn.execute(
            "SELECT id, epoch, last_reason, graph_generation, changed_at FROM index_epoch"
        ).fetchall()
        assert len(row) == 1
        assert row[0][:2] == (1, 1) and row[0][3] == 0
        assert row[0][4].endswith("Z") and len(row[0][4]) == len("2026-11-20T10:00:00.000Z")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO index_epoch (id, epoch, changed_at, last_reason,"
                " graph_generation) VALUES (2, 1, 'x', 'x', 0)"
            )
        ddl = {
            r[0]: r[1]
            for r in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'")
        }
        assert "INTEGER PRIMARY KEY AUTOINCREMENT" in ddl["chunks"]
        for name in ("chunk_placements", "chunk_regions", "derivation_links", "job_checkpoints"):
            assert ddl[name].rstrip().endswith("WITHOUT ROWID"), name
        # `chunk_seq` is never reused after a delete.
        sid, _ = add_source(conn)

        def add(chunk_id: str) -> int:
            conn.execute(
                "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
                " occurrence, block_type, chunker_name, chunker_version) VALUES"
                " (?, ?, 'x', ?, '[]', 0, 'code', 'c', '1')",
                (chunk_id, sid, sha("x")),
            )
            return int(conn.execute("SELECT max(chunk_seq) FROM chunks").fetchone()[0])

        first = add("ch_1")
        conn.execute("DELETE FROM chunks")
        assert add("ch_2") == first + 1
        with pytest.raises(sqlite3.IntegrityError):  # chunk_id is unique
            add("ch_2")
    finally:
        conn.close()
    # The first migration creates no keyword index: that arrives with the M1 script.
    path = data_home / "version 1" / "corpus.db"
    conn = open_db("corpus", data_home, scripts_dir=m0_scripts("corpus", tmp_path), path=path)
    try:
        assert not [t for t in tables(conn) if t.startswith("chunk_fts")]
    finally:
        conn.close()


def test_artifact_seq_unique_and_links_checked__STO_257(data_home: Path) -> None:
    conn = open_db("corpus", data_home)
    try:
        values = dict(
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
        insert(conn, "derived_artifacts", **values)
        with pytest.raises(sqlite3.IntegrityError):
            insert(conn, "derived_artifacts", **{**values, "artifact_id": "ar_2"})
        with pytest.raises(sqlite3.IntegrityError):  # a link needs its artifact
            insert(
                conn,
                "derivation_links",
                artifact_id="ar_none",
                input_kind="chunk",
                input_id="ch",
                role="support",
                input_hash=sha("x"),
            )
    finally:
        conn.close()


def test_query_log_base_created_incremental_vacuum__STO_270(data_home: Path) -> None:
    conn = open_db("querylog", data_home)
    try:
        assert conn.execute("PRAGMA auto_vacuum").fetchone()[0] == 2  # INCREMENTAL
        assert conn.execute("PRAGMA application_id").fetchone()[0] == 0x5254524C
        assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
        for table in tables(conn):
            assert conn.execute(f"PRAGMA foreign_key_list({table})").fetchall() == []
    finally:
        conn.close()
    other = open_db("corpus", data_home)
    try:
        assert other.execute("PRAGMA auto_vacuum").fetchone()[0] == 2
    finally:
        other.close()
