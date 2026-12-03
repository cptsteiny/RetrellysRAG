"""The epoch guard through triggers and cascades, the store's WAL checkpoint, and the worker's
busy rule (M1 P1 plan Task 10; spec 02 STO-345, STO-231, STO-055, STO-341, STO-166).

Test triggers, columns and tables are added with a separate raw `sqlite3` connection before
the store opens (`user_version` unchanged), except where a test needs a schema change while the
store is open.
"""

from __future__ import annotations

import ast
import logging
import re
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage.corpus import VISIBLE_TABLES, SqliteCorpusStore
from retrellysrag.storage.jobs import SqliteJobQueue
from retrellysrag.storage.keyword import KeywordOptions, create_rebuild_tables
from retrellysrag.storage.sqlite import _open_failed, storage_error
from retrellysrag.storage.worker import JobContext, JobHandler, JobOutcome, run_worker
from tests.support.store_fixtures import make_registry, settings_for

NOW = "2026-12-01T10:00:00.000Z"
WORKER_SRC = Path(__file__).resolve().parents[2] / "src" / "retrellysrag" / "storage" / "worker.py"

DEAD_LETTER_SQL = (
    "INSERT INTO dead_letters (kind, subject, step, error_code, message, first_seen_at,"
    " last_seen_at) VALUES ('document', ?, 'parse', 'X', 'm', ?, ?)"
)
TRIGGER_TO_SOURCES = (
    "CREATE TRIGGER t_dead_to_sources AFTER INSERT ON dead_letters {when}BEGIN"
    " INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
    " VALUES ('src-' || NEW.subject, 'file:///trig/' || NEW.subject, 'file', 'active',"
    " NEW.first_seen_at); END"
)


@dataclass
class Corpus:
    record: CorpusRecord
    cfg: object

    @property
    def db(self) -> Path:
        return self.record.path / "corpus.db"

    def raw(self, *statements: str) -> None:
        """Run DDL on a separate connection (the store is not open, or sees a schema change)."""
        conn = sqlite3.connect(self.db, isolation_level=None)
        try:
            for statement in statements:
                conn.execute(statement)
        finally:
            conn.close()

    def open(self) -> SqliteCorpusStore:
        return SqliteCorpusStore.open(self.record, "write", self.cfg)  # type: ignore[arg-type]


@pytest.fixture
def corpus(data_home: Path) -> Corpus:
    registry, cfg = make_registry(data_home)
    return Corpus(registry.create_corpus("alpha"), cfg)


@pytest.fixture
def store(corpus: Corpus) -> Iterator[SqliteCorpusStore]:
    opened = corpus.open()
    try:
        yield opened
    finally:
        opened.close()


def count(store: SqliteCorpusStore, sql: str, params: tuple = ()) -> int:
    with store.read() as txn:
        return int(txn.query(sql, params)[0][0])


def epoch(store: SqliteCorpusStore) -> int:
    return store.epoch().epoch


def dead_letter(txn, subject: str) -> None:  # type: ignore[no-untyped-def]
    txn.execute(DEAD_LETTER_SQL, (subject, NOW, NOW))


# --- STO-345: triggers ----------------------------------------------------------------------


def test_trigger_write_to_visible_table_needs_epoch__STO_345(corpus: Corpus) -> None:
    corpus.raw(TRIGGER_TO_SOURCES.format(when=""))
    store = corpus.open()
    try:
        start = epoch(store)
        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name="test.trigger") as txn:
                dead_letter(txn, "a")
        assert count(store, "SELECT count(*) FROM dead_letters") == 0
        assert count(store, "SELECT count(*) FROM sources") == 0
        assert epoch(store) == start

        with store.write(name="test.trigger") as txn:
            dead_letter(txn, "b")
            store.bump_epoch(txn, "document")
        assert count(store, "SELECT count(*) FROM dead_letters") == 1
        assert count(store, "SELECT count(*) FROM sources WHERE source_id = 'src-b'") == 1
        assert epoch(store) == start + 1
    finally:
        store.close()


def test_cascade_into_visible_table_needs_epoch__STO_345(corpus: Corpus) -> None:
    corpus.raw(
        "CREATE TABLE t_parent (id INTEGER PRIMARY KEY)",
        "ALTER TABLE sources ADD COLUMN t_parent_id INTEGER"
        " REFERENCES t_parent(id) ON DELETE CASCADE",
    )
    store = corpus.open()
    try:
        sid = source_id(corpus.record.corpus_uid, "file:///cascade.txt")
        with store.write(name="test.seed") as txn:
            txn.execute("INSERT INTO t_parent (id) VALUES (1)")
            txn.execute(
                "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at,"
                " t_parent_id) VALUES (?, 'file:///cascade.txt', 'file', 'active', ?, 1)",
                (sid, NOW),
            )
            store.bump_epoch(txn, "document")
        start = epoch(store)

        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name="test.cascade") as txn:
                txn.execute("DELETE FROM t_parent WHERE id = 1")
        assert count(store, "SELECT count(*) FROM sources") == 1
        assert count(store, "SELECT count(*) FROM t_parent") == 1
        assert epoch(store) == start

        with store.write(name="test.cascade") as txn:
            txn.execute("DELETE FROM t_parent WHERE id = 1")
            store.bump_epoch(txn, "document")
        assert count(store, "SELECT count(*) FROM sources") == 0
        assert epoch(store) == start + 1
    finally:
        store.close()


def test_cached_statement_still_sees_its_trigger__STO_345(corpus: Corpus) -> None:
    corpus.raw(TRIGGER_TO_SOURCES.format(when=""))
    store = corpus.open()
    try:
        for n in range(5):  # the same text, served from the statement cache after the first run
            with pytest.raises(RuntimeError, match="visible change without epoch raise"):
                with store.write(name="test.cached") as txn:
                    dead_letter(txn, f"run{n}")
        assert count(store, "SELECT count(*) FROM sources") == 0

        # A trigger made after its text first ran: the schema change makes SQLite prepare the
        # statement again, and the guard sees the new trigger at the next run.
        other = "UPDATE dead_letters SET message = 'n' WHERE subject = ?"
        corpus.raw("DROP TRIGGER t_dead_to_sources")
        with store.write(name="test.seed") as txn:
            dead_letter(txn, "late")
            txn.execute(other, ("late",))  # no trigger yet: commits without an epoch
        corpus.raw(
            "CREATE TRIGGER t_late AFTER UPDATE ON dead_letters BEGIN"
            " UPDATE sources SET title = NEW.message; END",
            "INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
            f" VALUES ('src-x', 'file:///x', 'file', 'active', '{NOW}')",
        )
        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name="test.cached") as txn:
                txn.execute(other, ("late",))
        assert count(store, "SELECT count(*) FROM sources WHERE title IS NULL") == 1
    finally:
        store.close()


def test_trigger_that_changes_no_visible_row_is_not_a_change__STO_345(corpus: Corpus) -> None:
    corpus.raw(TRIGGER_TO_SOURCES.format(when="WHEN 0 "))
    store = corpus.open()
    try:
        start = epoch(store)
        with store.write(name="test.when0") as txn:
            dead_letter(txn, "a")
        with store.write(name="test.nomatch") as txn:
            txn.execute("UPDATE sources SET title = 't' WHERE source_id = 'none'")
        assert count(store, "SELECT count(*) FROM dead_letters") == 1
        assert count(store, "SELECT count(*) FROM sources") == 0
        assert epoch(store) == start
    finally:
        store.close()


def test_authorizer_failure_only_over_reports__STO_345(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Error boundary: an exception inside the authorizer callback marks the statement as
    reaching every visible table, so a trigger that changed rows makes it a visible change."""
    corpus.raw(
        "CREATE TABLE t_log (v TEXT)",
        "CREATE TRIGGER t_dead_log AFTER INSERT ON dead_letters BEGIN"
        " INSERT INTO t_log VALUES (NEW.subject); END",
    )
    store = corpus.open()
    try:
        with store.write(name="test.log") as txn:  # the trigger writes no visible table
            dead_letter(txn, "a")

        def broken(name: str) -> str:
            raise ValueError("boom")

        monkeypatch.setattr(corpus_module, "_virtual_table", broken)
        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name="test.log") as txn:
                txn.execute(DEAD_LETTER_SQL + " -- new text", ("b", NOW, NOW))
        with store.write(name="test.plain") as txn:  # no trigger row changed: still no change
            txn.execute("UPDATE corpus_meta SET value = value WHERE key = 'corpus_id'")
        assert count(store, "SELECT count(*) FROM dead_letters") == 1
    finally:
        store.close()


# --- STO-345, STO-283: rebuild tables -------------------------------------------------------


def test_rebuild_tables_are_not_visible__STO_345__STO_283(store: SqliteCorpusStore) -> None:
    virtual_table = corpus_module._virtual_table  # AttributeError on M0
    assert virtual_table("chunk_fts_new_data") == "chunk_fts_new"
    assert virtual_table("chunk_fts_new_idx") == "chunk_fts_new"
    assert virtual_table("chunk_fts_data") == "chunk_fts"
    assert virtual_table("sources") == "sources"

    start = epoch(store)
    with store.write(name="test.rebuild") as txn:
        create_rebuild_tables(txn, KeywordOptions(split_identifiers=True, trigram=True))
    insert = (
        "INSERT INTO {t} (rowid, heading, header, prefix, body, ident) VALUES (?, ?, ?, ?, ?, ?)"
    )
    row = (1, "h", "", "", "body text", "")
    with store.write(name="test.rebuild") as txn:
        txn.execute(insert.format(t="chunk_fts_new"), row)
        txn.execute("INSERT INTO chunk_trgm_new (rowid, text) VALUES (?, ?)", (1, "body text"))
    assert epoch(store) == start
    assert count(store, "SELECT count(*) FROM chunk_fts_new") == 1

    with pytest.raises(RuntimeError, match="visible change without epoch raise"):
        with store.write(name="test.live") as txn:
            txn.execute(insert.format(t="chunk_fts"), row)
    assert count(store, "SELECT count(*) FROM chunk_fts") == 0


# --- STO-345: every trigger and cascade of the schema ---------------------------------------

_ACTIONS = {"CASCADE", "SET NULL", "SET DEFAULT"}
_EVENT = re.compile(r"\b(?:BEFORE|AFTER|INSTEAD\s+OF)?\s*(INSERT|UPDATE|DELETE)\b", re.I)
_BODY_WRITES = re.compile(
    r"\b(?:INSERT\s+(?:OR\s+\w+\s+)?INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)"
    r"\s+[\"`\[]?(\w+)",
    re.I,
)


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [str(r[1]) for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _statement(conn: sqlite3.Connection, table: str, event: str) -> str:
    """A statement of `event` on `table` that changes no row but prepares every trigger and
    foreign-key action the event fires."""
    if event == "DELETE":
        return f"DELETE FROM {table} WHERE 0"
    cols = _columns(conn, table)
    if event == "UPDATE":
        return f"UPDATE {table} SET " + ", ".join(f"{c} = {c}" for c in cols) + " WHERE 0"
    names = ", ".join(cols)
    return f"INSERT INTO {table} ({names}) SELECT {names} FROM {table} WHERE 0"


def _paths(db: Path) -> list[tuple[str, str, str]]:
    """(parent table, event, written visible table) for every trigger and foreign-key action
    in the database that writes a visible table."""
    conn = sqlite3.connect(db)
    try:
        found: list[tuple[str, str, str]] = []
        for table, sql in conn.execute(
            "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall():
            head, _, body = str(sql).partition("BEGIN")
            event = _EVENT.search(head.split(" ON ")[0])
            assert event is not None, sql
            for written in {w.lower() for w in _BODY_WRITES.findall(body)}:
                if written in VISIBLE_TABLES:
                    found.append((str(table).lower(), event.group(1).upper(), written))
        tables = [
            str(r[0])
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND sql NOT LIKE"
                " 'CREATE VIRTUAL%'"
            ).fetchall()
        ]
        for child in tables:
            for fk in conn.execute(f"PRAGMA foreign_key_list({child})").fetchall():
                parent, on_update, on_delete = str(fk[2]).lower(), str(fk[5]), str(fk[6])
                if child.lower() not in VISIBLE_TABLES:
                    continue
                if on_delete.upper() in _ACTIONS:
                    found.append((parent, "DELETE", child.lower()))
                if on_update.upper() in _ACTIONS:
                    found.append((parent, "UPDATE", child.lower()))
        return sorted(set(found))
    finally:
        conn.close()


def test_every_schema_trigger_and_cascade_into_the_set_is_seen__STO_345(corpus: Corpus) -> None:
    # Two planted paths keep the scan from passing with nothing to check: the M1 schema's own
    # triggers only refuse writes, and it has no foreign-key actions.
    corpus.raw(
        TRIGGER_TO_SOURCES.format(when=""),
        "CREATE TABLE t_parent (id INTEGER PRIMARY KEY)",
        "ALTER TABLE chunks ADD COLUMN t_parent_id INTEGER"
        " REFERENCES t_parent(id) ON DELETE CASCADE",
    )
    paths = _paths(corpus.db)
    assert ("dead_letters", "INSERT", "sources") in paths
    assert ("t_parent", "DELETE", "chunks") in paths
    store = corpus.open()
    try:
        conn = sqlite3.connect(corpus.db)
        try:
            statements = {(p, e): _statement(conn, p, e) for p, e, _ in paths}
        finally:
            conn.close()
        for parent, event, child in paths:
            sql = statements[(parent, event)]
            with store.write(name="test.scan") as txn:
                assert txn.execute(sql) <= 0  # prepared and run on the watched connection
            assert child in store._watch.reach(sql), (parent, event, child)
    finally:
        store.close()


# --- STO-231: the store's WAL checkpoint ----------------------------------------------------


def _wal(corpus: Corpus) -> int:
    path = corpus.db.with_name("corpus.db-wal")
    return path.stat().st_size if path.exists() else 0


def _note(store: SqliteCorpusStore, value: str) -> None:
    """A write that changes a page (SQLite skips a page whose bytes an update leaves equal)."""
    with store.write(name="test.note") as txn:
        dead_letter(txn, value)


def test_store_wal_checkpoint_method__STO_231(corpus: Corpus, store: SqliteCorpusStore) -> None:
    _note(store, "n1")
    assert _wal(corpus) > 0
    assert store.wal_checkpoint("TRUNCATE") is True
    assert _wal(corpus) == 0

    reader = SqliteCorpusStore.open(corpus.record, "read", corpus.cfg)  # type: ignore[arg-type]
    try:
        _note(store, "n2")
        with reader.read() as rtxn:
            before = rtxn.query("SELECT subject FROM dead_letters ORDER BY subject")
            _note(store, "n3")
            assert store.wal_checkpoint("TRUNCATE") is False  # a reader holds a snapshot
            assert store.wal_checkpoint("PASSIVE") in (True, False)  # never waits, never raises
            again = rtxn.query("SELECT subject FROM dead_letters ORDER BY subject")
            assert again == before  # the reader is unaffected
    finally:
        reader.close()
    assert store.wal_checkpoint("TRUNCATE") is True

    with store.write(name="test.inside") as txn:
        dead_letter(txn, "n4")
        assert store.wal_checkpoint("TRUNCATE") is False  # inside a write transaction
        assert store.wal_checkpoint("PASSIVE") is False

    tree = ast.parse(WORKER_SRC.read_text(encoding="utf-8"))
    names = [n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)]
    assert "_connection" not in names


# --- STO-055 and STO-341 in the worker ------------------------------------------------------


@dataclass
class Env:
    data_home: Path
    store: SqliteCorpusStore
    queue: SqliteJobQueue

    def job(self, job_id: str):  # type: ignore[no-untyped-def]
        return self.queue.get(job_id)

    def rows(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)


@pytest.fixture
def env(data_home: Path) -> Iterator[Env]:
    registry, cfg = make_registry(data_home, data__worker__max_crash_resumes=3)
    record = registry.create_corpus("alpha")
    opened = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield Env(data_home, opened, SqliteJobQueue(opened, cfg))
    finally:
        opened.close()


def run(env: Env, kinds: Mapping[str, JobHandler], idle_exit_s: float = 1) -> None:
    stop = threading.Event()
    timer = threading.Timer(120, stop.set)  # a hang ends the loop instead of the test run
    timer.start()
    try:
        run_worker(settings_for(env.data_home), kinds=kinds, idle_exit_s=idle_exit_s, stop=stop)
    finally:
        timer.cancel()
    assert not stop.is_set(), "the worker loop did not go idle"


def busy_once(runs: dict[str, int], applied: list[str]) -> JobHandler:
    """First run: one checkpoint, then `STO_DB_BUSY`. Second run: the next unit, succeeded."""

    def handler(ctx: JobContext) -> JobOutcome:
        runs[ctx.job.job_id] = runs.get(ctx.job.job_id, 0) + 1
        for unit in ("u1", "u2"):
            if ctx.done(unit):
                continue
            ctx.checkpoint(unit, {"unit": unit}, lambda txn, u=unit: applied.append(u))
            if runs[ctx.job.job_id] == 1:
                raise storage_error("STO_DB_BUSY")
        return JobOutcome("succeeded", {"ok": True}, {})

    return handler


def raising(code: str) -> JobHandler:
    def handler(ctx: JobContext) -> JobOutcome:
        raise storage_error(code)

    return handler


def warnings_naming(caplog: pytest.LogCaptureFixture, *parts: str) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING and all(p in r.getMessage() for p in parts)
    ]


def test_busy_handler_error_requeues_the_job__STO_055(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    runs: dict[str, int] = {}
    applied: list[str] = []
    busy = env.queue.enqueue("busy", {}, "free", priority=10)
    full = env.queue.enqueue("full", {}, "free")
    other = env.queue.enqueue("other", {}, "free")
    run(
        env,
        {
            "busy": busy_once(runs, applied),
            "full": raising("STO_DISK_FULL"),
            "other": raising("STO_NOT_OUR_DB"),
        },
    )
    done = env.job(busy.job_id)
    assert done.state == "succeeded"
    assert runs[busy.job_id] == 2
    assert applied == ["u1", "u2"]  # the first checkpoint was not redone
    assert done.crash_resumes == 0
    assert len(warnings_naming(caplog, busy.job_id, "STO_DB_BUSY")) == 1
    # M0's classes are kept: a full disk pauses, any other code fails.
    paused = env.job(full.job_id)
    assert (paused.state, paused.pause_reason) == ("paused", "disk")
    failed = env.job(other.job_id)
    assert (failed.state, failed.error_code) == ("failed", "STO_NOT_OUR_DB")


def test_corrupt_handler_error_still_halts__STO_055(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    bad = env.queue.enqueue("corrupt", {}, "free", priority=10)
    later = env.queue.enqueue("busy", {}, "free")
    run(env, {"corrupt": raising("STO_DB_CORRUPT"), "busy": busy_once({}, [])})
    assert env.job(bad.job_id).state == "running"  # left alone until doctor (STO-288)
    assert env.job(later.job_id).state == "queued"  # nothing more ran on that corpus
    assert any(
        r.levelno == logging.ERROR and "STO_DB_CORRUPT" in r.getMessage() for r in caplog.records
    )


def open_failure(subject: str) -> RagError:
    """Task 7's error after STO-341's budget, with the unit's subject added by its handler."""
    err = _open_failed(sqlite3.OperationalError("disk I/O error"), "corpus", 3, 5.0)
    err.detail.update({"subject_kind": "document", "subject": subject})
    return err


def test_open_failure_ends_the_job_at_the_crash_limit__STO_341__STO_166(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    seen: list[tuple[str, int]] = []
    real = SqliteJobQueue.requeue_after_open_failure

    def spy(self: SqliteJobQueue, lease, job_id: str, **kwargs):  # type: ignore[no-untyped-def]
        state = real(self, lease, job_id, **kwargs)
        seen.append((state, self.get(job_id).crash_resumes))
        return state

    monkeypatch.setattr(SqliteJobQueue, "requeue_after_open_failure", spy)
    claimed: list[int] = []

    def failing(ctx: JobContext) -> JobOutcome:
        claimed.append(ctx.job.crash_resumes)
        raise open_failure("doc-1")

    job = env.queue.enqueue("open_fails", {}, "free", priority=10)
    plain = env.queue.enqueue("busy", {}, "free")
    run(env, {"open_fails": failing, "busy": busy_once({}, [])})

    assert claimed == [0, 1, 2]
    assert seen == [("queued", 1), ("queued", 2), ("failed", 3)]
    final = env.job(job.job_id)
    assert (final.state, final.error_code, final.crash_resumes) == ("failed", "STO_DB_BUSY", 3)
    (message,) = env.rows("SELECT error_message FROM jobs WHERE job_id = ?", (job.job_id,))[0]
    assert "disk I/O error" in message
    letters = env.rows(
        "SELECT kind, subject, step, error_code, attempts FROM dead_letters WHERE job_id = ?",
        (job.job_id,),
    )
    assert letters == [("document", "doc-1", "open", "STO_DB_BUSY", 3)]
    # A plain busy is still only requeued.
    other = env.job(plain.job_id)
    assert (other.state, other.crash_resumes) == ("succeeded", 0)


def _job_state(db: Path, job_id: str) -> str:
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=30)
    try:
        return str(conn.execute("SELECT state FROM jobs WHERE job_id = ?", (job_id,)).fetchone()[0])
    finally:
        conn.close()


def test_failed_reopen_keeps_the_job_running__STO_341(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """While no open succeeds the job stays `running` and each failed open is logged at
    warning; the next successful open counts it once."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    db = env.store.record.path / "corpus.db"
    job = env.queue.enqueue("open_fails", {}, "free")
    failures = {"left": 0}
    states: list[str] = []
    real_open = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

    def flaky_open(cls, record, mode, cfg, **kwargs):  # type: ignore[no-untyped-def]
        if failures["left"] > 0:
            failures["left"] -= 1
            states.append(_job_state(db, job.job_id))
            raise open_failure("doc-2")
        return real_open(cls, record, mode, cfg, **kwargs)

    monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(flaky_open))
    calls: list[int] = []

    def once(ctx: JobContext) -> JobOutcome:
        calls.append(ctx.job.crash_resumes)
        if len(calls) == 1:
            failures["left"] = 2  # the next two opens of the corpus fail too
            raise open_failure("doc-2")
        return JobOutcome("succeeded", None, {})

    run(env, {"open_fails": once}, idle_exit_s=10)  # a failed open is an idle tick
    assert states == ["running", "running"]
    assert len(warnings_naming(caplog, job.job_id, "STO_DB_BUSY")) >= 3  # the stop, two opens
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("succeeded", 1)
    assert calls == [0, 1]


def test_open_failure_unsettled_at_release_leaves_the_job_running__STO_341__STO_166(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No open succeeds before the loop ends: the release requeues nothing for that job, so it
    stays `running` for a later holder's recovery (STO-166), with `crash_resumes` unchanged."""
    job = env.queue.enqueue("open_fails", {}, "free")
    broken = {"on": False}
    real_open = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

    def flaky_open(cls, record, mode, cfg, **kwargs):  # type: ignore[no-untyped-def]
        if broken["on"]:
            raise open_failure("doc-3")
        return real_open(cls, record, mode, cfg, **kwargs)

    monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(flaky_open))

    def failing(ctx: JobContext) -> JobOutcome:
        broken["on"] = True
        raise open_failure("doc-3")

    run(env, {"open_fails": failing})
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("running", 0)
    assert env.rows("SELECT count(*) FROM dead_letters")[0][0] == 0
