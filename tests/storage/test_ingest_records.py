"""The P2 schema additions and the ingestion records (M1 P2 Task 10).

Spec 02 section 5, "Ingestion records" and "Re-embed marks": the `dead_letters` columns
`content_sha256` and `processing_fingerprint`, the table `ingest_skips`, the `corpus_meta` row
`last_expiry_pass` and the table `reembed_marks`, all added by amending `0002_m1.sql` (STO-251,
STO-252). The repositories `IngestRecords` and `RootIdentities` write in the caller's
transaction (STO-004). Every test runs in process (no child, no lease heartbeat).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.config.service import ConfigService
from retrellysrag.model.ids import sha256_hex
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage import usage
from retrellysrag.storage.corpus import SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.ingest_records import (
    FailedAttempt,
    IngestRecords,
    IngestSkip,
    RootIdentities,
    RootIdentity,
)
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.migrate import Migrator
from tests.support.db_fixtures import templates
from tests.support.maint_fixtures import make_env

NOW = "2026-12-12T10:00:00.000Z"
LATER = "2026-12-13T11:30:00.250Z"


def sha(label: str) -> str:
    return sha256_hex(label.encode("utf-8"))


@dataclass
class Fx:
    cfg: ConfigService
    record: CorpusRecord
    store: SqliteCorpusStore
    queue: SqliteJobQueue

    def token(self, generation: int = 1) -> LeaseToken:
        return LeaseToken(self.record.corpus_uid, "wk_records", generation)

    def sql(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)


@pytest.fixture
def fx(data_home: Path) -> Iterator[Fx]:
    set_lease_verifier(lambda token: True)
    _, cfg, record, store = make_env(data_home)
    queue = SqliteJobQueue(store, cfg)
    fixture = Fx(cfg, record, store, queue)
    queue.requeue_orphaned(fixture.token())  # holder at generation 1: the fence (STO-197)
    try:
        yield fixture
    finally:
        store.close()
        set_lease_verifier(None)


def _columns(conn: sqlite3.Connection, table: str) -> dict[str, tuple[str, int, int]]:
    """column -> (declared type, notnull, pk position)."""
    return {
        str(r[1]): (str(r[2]).upper(), int(r[3]), int(r[5]))
        for r in conn.execute(f"PRAGMA table_info({table})")
    }


def _indexes(conn: sqlite3.Connection, table: str) -> dict[str, tuple[bool, list[str]]]:
    """Named indexes (not the automatic ones of a primary key) -> (unique, columns)."""
    found = {}
    for row in conn.execute(f"PRAGMA index_list({table})"):
        name, unique, origin = str(row[1]), bool(row[2]), str(row[3])
        if origin == "c":
            cols = [str(r[2]) for r in conn.execute(f"PRAGMA index_info({name})")]
            found[name] = (unique, cols)
    return found


def _statements(text: str) -> list[str]:
    """The statements of a script, comments dropped, split where SQLite says one is complete."""
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("--")]
    statements: list[str] = []
    current = ""
    for line in lines:
        current += line + "\n"
        if sqlite3.complete_statement(current):
            statements.append(" ".join(current.split()))
            current = ""
    assert current.strip() == "", "the script ends inside a statement"
    return statements


ADDITIVE_FORMS = (
    "CREATE TABLE ",
    "CREATE VIRTUAL TABLE ",
    "CREATE INDEX ",
    "CREATE UNIQUE INDEX ",
    "CREATE TRIGGER ",
    "INSERT OR IGNORE INTO corpus_meta ",
)


# --- the schema (STO-251, STO-252, STO-301) -------------------------------------------------


def test_m1_script_adds_ingest_records_and_reembed_marks__STO_251(fx: Fx) -> None:
    conn = fx.store._connection()

    # `ingest_skips`: one row per canonical URI, no foreign key (spec 02 section 5).
    assert _columns(conn, "ingest_skips") == {
        "canonical_uri": ("TEXT", 1, 1),
        "reason": ("TEXT", 1, 0),
        "content_sha256": ("TEXT", 1, 0),
        "processing_fingerprint": ("TEXT", 1, 0),
        "scan_mode": ("TEXT", 1, 0),
        "recorded_at": ("TEXT", 1, 0),
    }
    assert conn.execute("PRAGMA foreign_key_list(ingest_skips)").fetchall() == []
    assert _indexes(conn, "ingest_skips") == {}

    # The two `dead_letters` columns, nullable (written for a document failure, STO-167).
    dead = _columns(conn, "dead_letters")
    assert dead["content_sha256"] == ("TEXT", 0, 0)
    assert dead["processing_fingerprint"] == ("TEXT", 0, 0)

    # `reembed_marks`: `mark_seq` INTEGER PRIMARY KEY AUTOINCREMENT, unique pair, no foreign key.
    assert _columns(conn, "reembed_marks") == {
        "mark_seq": ("INTEGER", 0, 1),
        "model_fingerprint": ("TEXT", 1, 0),
        "chunk_seq": ("INTEGER", 1, 0),
        "marked_at": ("TEXT", 1, 0),
    }
    ddl = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'reembed_marks'").fetchone()
    assert "MARK_SEQ INTEGER PRIMARY KEY AUTOINCREMENT" in " ".join(str(ddl[0]).upper().split())
    assert conn.execute("PRAGMA foreign_key_list(reembed_marks)").fetchall() == []
    marks_indexes = _indexes(conn, "reembed_marks")
    assert (True, ["model_fingerprint", "chunk_seq"]) in marks_indexes.values()

    fp = sha("space")
    with fx.store.write(name="test.marks") as txn:
        for chunk_seq in (999_001, 999_002, 999_003):  # no such chunk: no foreign key
            txn.execute(
                "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at)"
                " VALUES (?, ?, ?)",
                (fp, chunk_seq, NOW),
            )
    assert fx.sql("SELECT mark_seq FROM reembed_marks ORDER BY mark_seq") == [(1,), (2,), (3,)]
    with pytest.raises(sqlite3.IntegrityError):  # the unique pair
        with fx.store.write(name="test.twice") as txn:
            txn.execute(
                "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at)"
                " VALUES (?, 999001, ?)",
                (fp, LATER),
            )
    # A deleted top number is not given again (AUTOINCREMENT): a bound stays a bound.
    with fx.store.write(name="test.top") as txn:
        txn.execute("DELETE FROM reembed_marks WHERE mark_seq = 3")
        txn.execute(
            "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at)"
            " VALUES (?, 999004, ?)",
            (fp, NOW),
        )
    assert fx.sql("SELECT max(mark_seq) FROM reembed_marks") == [(4,)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    # The amended script stays additive (STO-252): its header and every statement of its body.
    script = Migrator("corpus").known()[1]
    assert script.path.name == "0002_m1.sql" and script.additive is True
    body = _statements(script.path.read_text(encoding="utf-8"))
    for statement in body:
        is_column = statement.startswith("ALTER TABLE ") and " ADD COLUMN " in statement
        assert is_column or statement.startswith(ADDITIVE_FORMS), statement
    assert any("CREATE TABLE ingest_skips" in s for s in body)
    assert any("CREATE TABLE reembed_marks" in s for s in body)

    # The template database the storage tests copy is built from the amended script.
    template = sqlite3.connect(templates().path("corpus"))
    try:
        assert {"ingest_skips", "reembed_marks"} <= {
            str(r[0]) for r in template.execute("SELECT name FROM sqlite_master")
        }
        recorded = template.execute(
            "SELECT script_sha256 FROM schema_migrations WHERE version = 2"
        ).fetchone()
    finally:
        template.close()
    assert recorded[0] == script.sha256

    # Disk usage places both tables on purpose (STO-301).
    names = [str(r[0]) for r in fx.sql("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert usage.unnamed_tables(names) == []
    assert usage.table_category("ingest_skips") == "jobs_and_reports"
    assert usage.table_category("reembed_marks") == "embeddings"


# Each CHECK the additions carry: (table, column, a value it refuses).
BAD_VALUES = [
    ("ingest_skips", "reason", "skipped_other"),
    ("ingest_skips", "content_sha256", "ABC"),
    ("ingest_skips", "content_sha256", sha("x").upper()),
    ("ingest_skips", "processing_fingerprint", "x" * 64),
    ("ingest_skips", "scan_mode", "redact"),
    ("dead_letters", "content_sha256", "abc"),
    ("dead_letters", "processing_fingerprint", sha("p")[:63]),
]


@pytest.mark.parametrize(("table", "column", "value"), BAD_VALUES)
def test_new_columns_refuse_bad_values__STO_251(
    fx: Fx, table: str, column: str, value: object
) -> None:
    good = {
        "ingest_skips": {
            "canonical_uri": "file:docs/a.md",
            "reason": "skipped_secret",
            "content_sha256": sha("a"),
            "processing_fingerprint": sha("fp"),
            "scan_mode": "skip",
            "recorded_at": NOW,
        },
        "dead_letters": {
            "kind": "document",
            "subject": "file:docs/a.md",
            "step": "parse",
            "error_code": "E",
            "message": "m",
            "first_seen_at": NOW,
            "last_seen_at": NOW,
            "content_sha256": sha("a"),
            "processing_fingerprint": sha("p"),
        },
    }[table]

    def put(row: dict) -> None:
        names = ", ".join(row)
        marks = ", ".join("?" * len(row))
        with fx.store.write(name="test.insert") as txn:
            txn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values()))

    with pytest.raises(sqlite3.IntegrityError):
        put({**good, column: value})
    put(good)  # the template itself is valid
    assert fx.sql(f"SELECT count(*) FROM {table}") == [(1,)]


# --- ingest_skips (ING-093) -------------------------------------------------------------------


def _skip(uri: str = "file:docs/secret.env", **over: str) -> IngestSkip:
    fields = {
        "canonical_uri": uri,
        "reason": "skipped_secret",
        "content_sha256": sha("bytes"),
        "processing_fingerprint": sha("fp-1"),
        "scan_mode": "skip",
        "recorded_at": NOW,
    }
    fields.update(over)
    return IngestSkip(**fields)  # type: ignore[arg-type]


def test_skip_record_round_trip_and_clear__ING_093(fx: Fx) -> None:
    with fx.store.read() as txn:
        assert IngestRecords(txn).skip_of("file:docs/secret.env") is None
    first = _skip()
    other = _skip("file:docs/other.env", content_sha256=sha("other"))
    with fx.store.write(name="test.skip", lease=fx.token(), content=True) as txn:
        records = IngestRecords(txn)
        records.record_skip(first)
        records.record_skip(other)
        assert records.skip_of(first.canonical_uri) == first  # read in the same transaction
    with fx.store.read() as txn:
        assert IngestRecords(txn).skip_of(first.canonical_uri) == first

    # A later skip of the same file (new bytes, new settings) replaces the record: one row.
    newer = _skip(content_sha256=sha("bytes-2"), processing_fingerprint=sha("fp-2"),
                  recorded_at=LATER)  # fmt: skip
    with fx.store.write(name="test.skip2", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).record_skip(newer)
    with fx.store.read() as txn:
        assert IngestRecords(txn).skip_of(first.canonical_uri) == newer
    assert fx.sql("SELECT count(*) FROM ingest_skips") == [(2,)]

    # Any other outcome for the file deletes its record; the other file's stays.
    with fx.store.write(name="test.clear", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).clear_skip(first.canonical_uri)
        IngestRecords(txn).clear_skip("file:docs/never-skipped.md")  # nothing to clear
    with fx.store.read() as txn:
        records = IngestRecords(txn)
        assert records.skip_of(first.canonical_uri) is None
        assert records.skip_of(other.canonical_uri) == other

    # A rolled-back transaction leaves no record (the caller's transaction decides).
    with pytest.raises(RuntimeError, match="roll back"):
        with fx.store.write(name="test.rollback", lease=fx.token(), content=True) as txn:
            IngestRecords(txn).record_skip(_skip("file:docs/rolled.env"))
            raise RuntimeError("roll back")
    with fx.store.read() as txn:
        assert IngestRecords(txn).skip_of("file:docs/rolled.env") is None


def test_skip_row_carries_scan_mode__ING_093(fx: Fx) -> None:
    with fx.store.write(name="test.modes", lease=fx.token(), content=True) as txn:
        records = IngestRecords(txn)
        for mode in ("skip", "mask", "report", "off"):
            records.record_skip(_skip(f"file:docs/{mode}.env", scan_mode=mode))
    with fx.store.read() as txn:
        records = IngestRecords(txn)
        for mode in ("skip", "mask", "report", "off"):
            got = records.skip_of(f"file:docs/{mode}.env")
            assert got is not None and got.scan_mode == mode
    assert sorted(fx.sql("SELECT scan_mode FROM ingest_skips")) == [
        ("mask",), ("off",), ("report",), ("skip",)
    ]  # fmt: skip


def test_skip_records_refuse_a_read_transaction_and_bad_values__ING_093(fx: Fx) -> None:
    with fx.store.read() as txn:
        with pytest.raises(TypeError):
            IngestRecords(txn).record_skip(_skip())
        with pytest.raises(TypeError):
            IngestRecords(txn).clear_skip("file:docs/secret.env")
    with fx.store.write(name="test.bad", lease=fx.token(), content=True) as txn:
        records = IngestRecords(txn)
        with pytest.raises(ValueError):
            records.record_skip(_skip(recorded_at="2026-12-12 10:00:00"))
        with pytest.raises(ValueError):
            records.record_skip(_skip(content_sha256="not-a-hash"))
        with pytest.raises(ValueError):
            records.record_skip(_skip(reason="previously_failed"))
    assert fx.sql("SELECT count(*) FROM ingest_skips") == [(0,)]


# --- dead_letters' hash and fingerprint (ING-046, STO-167) ------------------------------------


def _fail(fx: Fx, job_id: str, uri: str, **extra: object) -> None:
    fx.queue.record_failure(
        fx.token(),
        kind="document",
        subject=uri,
        step=str(extra.pop("step", "parse")),
        error_code="ING_PARSE_FAILED",
        message="the parser failed",
        job_id=job_id,
        **extra,  # type: ignore[arg-type]
    )


def _pair(fx: Fx, uri: str, step: str = "parse") -> tuple:
    return fx.sql(
        "SELECT content_sha256, processing_fingerprint FROM dead_letters"
        " WHERE kind = 'document' AND subject = ? AND step = ?",
        (uri, step),
    )[0]


def test_failure_carries_hash_and_fingerprint__ING_046__STO_167(fx: Fx) -> None:
    job = fx.queue.enqueue("ingest", {}, "free")
    uri = "file:docs/broken.pdf"
    h1, p1 = sha("v1"), sha("fp-1")
    h2, p2 = sha("v2"), sha("fp-2")

    with fx.store.read() as txn:
        assert IngestRecords(txn).failure_of(uri) is None

    _fail(fx, job.job_id, uri, content_sha256=h1, processing_fingerprint=p1)
    assert _pair(fx, uri) == (h1, p1)
    with fx.store.read() as txn:
        got = IngestRecords(txn).failure_of(uri)
    assert isinstance(got, FailedAttempt)
    assert (got.canonical_uri, got.step, got.error_code) == (uri, "parse", "ING_PARSE_FAILED")
    assert (got.content_sha256, got.processing_fingerprint, got.attempts) == (h1, p1, 1)
    assert got.job_id == job.job_id

    # A repeat failure sets both to its own values.
    _fail(fx, job.job_id, uri, content_sha256=h2, processing_fingerprint=p2)
    assert _pair(fx, uri) == (h2, p2)
    # A repeat before the hash is known sets both to null: the earlier pair never remains.
    _fail(fx, job.job_id, uri)
    assert _pair(fx, uri) == (None, None)
    with fx.store.read() as txn:
        got = IngestRecords(txn).failure_of(uri)
    assert got is not None and (got.content_sha256, got.processing_fingerprint) == (None, None)
    assert got.attempts == 3
    # One of the two known, the other null, each as given.
    _fail(fx, job.job_id, uri, content_sha256=h1)
    assert _pair(fx, uri) == (h1, None)

    # Of several open rows of the file, the one seen last is returned.
    _fail(fx, job.job_id, uri, step="acquire", content_sha256=h2, processing_fingerprint=p1)
    with fx.store.read() as txn:
        got = IngestRecords(txn).failure_of(uri)
    assert got is not None and (got.step, got.content_sha256) == ("acquire", h2)

    # A resolved failure is not an open one: the file is no longer skipped.
    fx.queue.resolve_subject(fx.token(), "document", uri)
    with fx.store.read() as txn:
        assert IngestRecords(txn).failure_of(uri) is None
    # A failure of another kind with the same subject is not a document's.
    fx.queue.record_failure(
        fx.token(),
        kind="artifact",
        subject=uri,
        step="parse",
        error_code="X",
        message="m",
        job_id=job.job_id,
    )
    with fx.store.read() as txn:
        assert IngestRecords(txn).failure_of(uri) is None
    assert fx.sql(
        "SELECT content_sha256, processing_fingerprint FROM dead_letters WHERE kind = 'artifact'"
    ) == [(None, None)]


def test_only_a_document_failure_carries_the_pair__STO_167(fx: Fx) -> None:
    job = fx.queue.enqueue("ingest", {}, "free")
    for kind in ("work_item", "artifact"):
        with pytest.raises(ValueError):
            fx.queue.record_failure(
                fx.token(),
                kind=kind,  # type: ignore[arg-type]
                subject="x",
                step="s",
                error_code="X",
                message="m",
                job_id=job.job_id,
                content_sha256=sha("a"),
            )
        with pytest.raises(ValueError):
            fx.queue.record_failure(
                fx.token(),
                kind=kind,  # type: ignore[arg-type]
                subject="x",
                step="s",
                error_code="X",
                message="m",
                job_id=job.job_id,
                processing_fingerprint=sha("p"),
            )
    assert fx.sql("SELECT count(*) FROM dead_letters") == [(0,)]


# --- last_expiry_pass (ING-274) ----------------------------------------------------------------


def test_last_expiry_pass_row__ING_274(fx: Fx) -> None:
    assert fx.sql("SELECT value FROM corpus_meta WHERE key = 'last_expiry_pass'") == []
    with fx.store.read() as txn:
        assert IngestRecords(txn).last_expiry_pass() is None
    with fx.store.write(name="test.expiry", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).set_last_expiry_pass(NOW)
    with fx.store.read() as txn:
        assert IngestRecords(txn).last_expiry_pass() == NOW
    with fx.store.write(name="test.expiry2", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).set_last_expiry_pass(LATER)
        assert IngestRecords(txn).last_expiry_pass() == LATER
    assert fx.sql("SELECT value FROM corpus_meta WHERE key = 'last_expiry_pass'") == [(LATER,)]
    with fx.store.write(name="test.expiry3", lease=fx.token(), content=True) as txn:
        with pytest.raises(ValueError):
            IngestRecords(txn).set_last_expiry_pass("yesterday")
    with fx.store.read() as txn:
        assert IngestRecords(txn).last_expiry_pass() == LATER
        with pytest.raises(TypeError):
            IngestRecords(txn).set_last_expiry_pass(NOW)


# --- root_identities (ING-019) -----------------------------------------------------------------


def test_root_identity_recorded_once__ING_019(fx: Fx) -> None:
    probed = RootIdentity(name="docs", case_rule="fold", probed=True, created_at=NOW)
    assumed = RootIdentity(name="code", case_rule="exact", probed=False, created_at=NOW)
    with fx.store.read() as txn:
        assert RootIdentities(txn).get("docs") is None
    with fx.store.write(name="test.roots", lease=fx.token(), content=True) as txn:
        roots = RootIdentities(txn)
        roots.record(probed)
        roots.record(assumed)
        assert roots.get("docs") == probed
    with fx.store.read() as txn:
        roots = RootIdentities(txn)
        assert roots.get("docs") == probed
        assert roots.get("code") == assumed
        assert roots.get("Docs") is None  # a name is matched exactly
    assert sorted(fx.sql("SELECT name, case_rule, probed FROM root_identities")) == [
        ("code", "exact", 0),
        ("docs", "fold", 1),
    ]

    # A second record of the same name is refused, and the first declaration stays.
    again = RootIdentity(name="docs", case_rule="exact", probed=False, created_at=LATER)
    with fx.store.write(name="test.roots2", lease=fx.token(), content=True) as txn:
        with pytest.raises(ValueError, match="docs"):
            RootIdentities(txn).record(again)
    with fx.store.read() as txn:
        assert RootIdentities(txn).get("docs") == probed

    with fx.store.write(name="test.roots3", lease=fx.token(), content=True) as txn:
        with pytest.raises(ValueError):
            RootIdentities(txn).record(
                RootIdentity(name="notes", case_rule="upper", probed=True, created_at=NOW)  # type: ignore[arg-type]
            )
    with fx.store.read() as txn:
        with pytest.raises(TypeError):
            RootIdentities(txn).record(
                RootIdentity(name="notes", case_rule="fold", probed=True, created_at=NOW)
            )
        assert RootIdentities(txn).get("notes") is None


def test_assumed_identity_replaced_only_by_a_probed_one__ING_019(fx: Fx) -> None:
    """A rule recorded as `assumed` (`probed` = 0) is replaced by a probed one; a probed record,
    a missing record and an assumed replacement are refused with `ValueError` and nothing
    changes (CH-093). Whether the root has sources is the caller's check."""
    assumed = RootIdentity(name="bare", case_rule="fold", probed=False, created_at=NOW)
    final = RootIdentity(name="docs", case_rule="fold", probed=True, created_at=NOW)
    with fx.store.write(name="test.roots", lease=fx.token(), content=True) as txn:
        RootIdentities(txn).record(assumed)
        RootIdentities(txn).record(final)

    probed = RootIdentity(name="bare", case_rule="exact", probed=True, created_at=LATER)
    with fx.store.write(name="test.replace", lease=fx.token(), content=True) as txn:
        RootIdentities(txn).replace_assumed(probed)
        assert RootIdentities(txn).get("bare") == probed
    with fx.store.read() as txn:
        assert RootIdentities(txn).get("bare") == probed
    assert sorted(fx.sql("SELECT name, case_rule, probed, created_at FROM root_identities")) == [
        ("bare", "exact", 1, LATER),
        ("docs", "fold", 1, NOW),
    ]

    refused = [
        RootIdentity(name="bare", case_rule="fold", probed=True, created_at=LATER),  # now final
        RootIdentity(name="docs", case_rule="exact", probed=True, created_at=LATER),  # probed
        RootIdentity(name="none", case_rule="exact", probed=True, created_at=LATER),  # no record
        RootIdentity(name="code", case_rule="exact", probed=False, created_at=LATER),
        RootIdentity(name="docs", case_rule="upper", probed=True, created_at=LATER),  # type: ignore[arg-type]
        RootIdentity(name="docs", case_rule="exact", probed=True, created_at="yesterday"),
    ]
    with fx.store.write(name="test.assumed", lease=fx.token(), content=True) as txn:
        RootIdentities(txn).record(
            RootIdentity(name="code", case_rule="fold", probed=False, created_at=NOW)
        )
    for identity in refused:
        with fx.store.write(name="test.refused", lease=fx.token(), content=True) as txn:
            with pytest.raises(ValueError):
                RootIdentities(txn).replace_assumed(identity)
    assert sorted(fx.sql("SELECT name, case_rule, probed, created_at FROM root_identities")) == [
        ("bare", "exact", 1, LATER),
        ("code", "fold", 0, NOW),
        ("docs", "fold", 1, NOW),
    ]
    with fx.store.read() as txn:
        with pytest.raises(TypeError):
            RootIdentities(txn).replace_assumed(
                RootIdentity(name="code", case_rule="exact", probed=True, created_at=LATER)
            )


# --- the visible set (STO-151)------------------------------------------------------------------


def test_ingest_records_and_marks_are_outside_the_visible_set__STO_151(fx: Fx) -> None:
    visible = corpus_module.VISIBLE_TABLES
    assert {"ingest_skips", "reembed_marks", "dead_letters", "corpus_meta"}.isdisjoint(visible)
    before = fx.store.epoch().epoch
    # Each write alone, with no epoch raise, commits: the guard does not roll it back.
    with fx.store.write(name="test.skip", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).record_skip(_skip())
    with fx.store.write(name="test.mark") as txn:
        txn.execute(
            "INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at) VALUES (?, 1, ?)",
            (sha("space"), NOW),
        )
    with fx.store.write(name="test.expiry", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).set_last_expiry_pass(NOW)
    with fx.store.write(name="test.unmark") as txn:
        txn.execute("DELETE FROM reembed_marks")
    with fx.store.write(name="test.clear", lease=fx.token(), content=True) as txn:
        IngestRecords(txn).clear_skip(_skip().canonical_uri)
    assert fx.sql("SELECT count(*) FROM reembed_marks") == [(0,)]
    assert fx.sql("SELECT count(*) FROM ingest_skips") == [(0,)]
    assert fx.store.epoch().epoch == before  # none of them raised it
