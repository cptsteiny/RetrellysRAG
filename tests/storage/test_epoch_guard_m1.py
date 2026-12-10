"""The epoch guard through triggers and cascades, the store's WAL checkpoint, and the worker's
busy rule (M1 P1 plan Task 10; spec 02 STO-345, STO-231, STO-055, STO-341, STO-166).

Test triggers, columns and tables are added with a separate raw `sqlite3` connection before
the store opens (`user_version` unchanged), except where a test needs a schema change while the
store is open.

The worker tests take their timings from `tests/support/timing.py` (election poll 1 s, so the
loop ticks every `TICK_S`, 0.25 s; idle exit `timing.IDLE_EXIT_S`). A test whose outcome is a
final job state ends the loop when that state is reached (`run(..., until=...)`); a test of
what the loop does not do lets it go idle, which takes at least two passes with no due job.
"""

from __future__ import annotations

import ast
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import source_id
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text, utc_now
from retrellysrag.storage import corpus as corpus_module
from retrellysrag.storage import worker as worker_module
from retrellysrag.storage.corpus import VISIBLE_TABLES, LeaseLost, SqliteCorpusStore
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.keyword import KeywordOptions, create_rebuild_tables
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.sqlite import (
    BUSY_DELAY_RANGE_S,
    BUSY_RETRIES,
    _open_failed,
    storage_error,
)
from retrellysrag.storage.worker import (
    JobContext,
    JobHandler,
    JobOutcome,
    WorkerExit,
    run_worker,
)
from tests.support import timing
from tests.support.procs import wait_for
from tests.support.store_fixtures import make_corpus, make_registry, settings_for
from tests.support.worker_kit import TICK_S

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
    return Corpus(make_corpus(registry, "alpha"), cfg)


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
    registry, cfg = make_registry(
        data_home, **timing.worker_overrides(), data__worker__max_crash_resumes=3
    )
    record = make_corpus(registry, "alpha")
    opened = SqliteCorpusStore.open(record, "write", cfg)
    try:
        yield Env(data_home, opened, SqliteJobQueue(opened, cfg))
    finally:
        opened.close()


LIMIT_S = 120.0  # a hang ends the loop instead of the test run


def run(
    env: Env,
    kinds: Mapping[str, JobHandler],
    *,
    idle_exit_s: float = timing.IDLE_EXIT_S,
    until: Callable[[], bool] | None = None,
) -> WorkerExit:
    """Run the loop until it goes idle by itself, or, with `until`, until `until()` is true
    (read on this thread, while the loop runs on another), which ends it by `stop`."""
    stop = threading.Event()
    if until is None:
        timer = threading.Timer(LIMIT_S, stop.set)
        timer.start()
        try:
            result = run_worker(
                settings_for(env.data_home), kinds=kinds, idle_exit_s=idle_exit_s, stop=stop
            )
        finally:
            timer.cancel()
        assert not stop.is_set(), "the worker loop did not go idle"
        return result
    outcome: dict[str, object] = {}

    def body() -> None:
        try:
            outcome["exit"] = run_worker(
                settings_for(env.data_home), kinds=kinds, idle_exit_s=None, stop=stop
            )
        except BaseException as exc:  # noqa: BLE001 - raised again below
            outcome["error"] = exc

    worker = threading.Thread(target=body, name="test-worker")
    worker.start()
    try:
        wait_for(lambda: until() or not worker.is_alive(), timeout=LIMIT_S, what="the job's end")
    finally:
        stop.set()
        worker.join(LIMIT_S)
    assert not worker.is_alive(), "the worker loop did not stop"
    if "error" in outcome:
        raise outcome["error"]  # type: ignore[misc]
    assert until(), "the worker loop ended before the job did"
    return outcome["exit"]  # type: ignore[return-value]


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


@pytest.mark.process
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
        until=lambda: (
            {env.job(j.job_id).state for j in (busy, full, other)}
            >= {"succeeded", "paused", "failed"}
        ),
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


def open_failure(subject: str) -> RagError:
    """Task 7's error after STO-341's budget, with the unit's subject added by its handler."""
    err = _open_failed(sqlite3.OperationalError("disk I/O error"), "corpus", 3, 5.0)
    err.detail.update({"subject_kind": "document", "subject": subject})
    return err


@pytest.mark.process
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
    run(
        env,
        {"open_fails": failing, "busy": busy_once({}, [])},
        until=lambda: (
            (env.job(job.job_id).state, env.job(plain.job_id).state) == ("failed", "succeeded")
        ),
    )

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


@pytest.mark.process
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

    # A failed open is an idle tick: the loop ends when the job has succeeded, not by idling.
    run(env, {"open_fails": once}, until=lambda: env.job(job.job_id).state == "succeeded")
    assert states == ["running", "running"]
    assert len(warnings_naming(caplog, job.job_id, "STO_DB_BUSY")) >= 3  # the stop, two opens
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("succeeded", 1)
    assert calls == [0, 1]


@pytest.mark.process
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


# --- FB-10 (review R7): fixes and the error paths of the open-failure flow ------------------

HALT_LINE = "corpus database corrupt, the worker leaves it"


def halt_lines(caplog: pytest.LogCaptureFixture, job_id: str | None = None) -> list[str]:
    """The runner's own halt line (STO-288), not the error log of `storage_error` itself."""
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.ERROR
        and HALT_LINE in r.getMessage()
        and (job_id is None or job_id in r.getMessage())
    ]


def test_lazy_fts5_prepare_keeps_the_trigger_reach__STO_345(corpus: Corpus) -> None:
    """R7-F1: while a cached statement runs, FTS5 prepares its shadow-table statements lazily
    and the authorizer reports only those; the text's stored reach must keep `sources`."""
    corpus.raw(
        "CREATE VIRTUAL TABLE t_fts USING fts5(body)",
        "CREATE TRIGGER t_dead_fan AFTER INSERT ON dead_letters BEGIN"
        " INSERT INTO sources (source_id, canonical_uri, uri_kind, status, first_seen_at)"
        " VALUES ('src-' || NEW.subject, 'file:///fan/' || NEW.subject, 'file', 'active',"
        " NEW.first_seen_at);"
        " INSERT INTO t_fts (rowid, body) VALUES (NEW.dead_letter_id, NEW.subject);"
        " DELETE FROM t_fts WHERE rowid = NEW.dead_letter_id - 2; END",
    )
    store = corpus.open()
    try:
        with store.write(name="test.fan") as txn:  # dead letters 1 and 2: the delete matches none
            dead_letter(txn, "a")
            dead_letter(txn, "b")
            store.bump_epoch(txn, "document")
        assert "sources" in store._watch.reach(DEAD_LETTER_SQL)
        start = epoch(store)

        # Dead letter 3: the delete matches row 1, so FTS5 prepares its delete statements now.
        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name="test.fan") as txn:
                dead_letter(txn, "c")
        assert "sources" in store._watch.reach(DEAD_LETTER_SQL)
        assert count(store, "SELECT count(*) FROM sources") == 2
        assert epoch(store) == start

        with pytest.raises(RuntimeError, match="visible change without epoch raise"):
            with store.write(name="test.fan") as txn:  # every later run still sees `sources`
                dead_letter(txn, "d")
        assert count(store, "SELECT count(*) FROM sources") == 2
    finally:
        store.close()


def test_passive_checkpoint_is_true_only_when_complete__STO_231(
    corpus: Corpus, store: SqliteCorpusStore
) -> None:
    """R7-N2: PASSIVE never waits; it returns True only when every WAL frame was copied."""
    _note(store, "p1")
    assert store.wal_checkpoint("PASSIVE") is True  # nothing pins the WAL
    reader = SqliteCorpusStore.open(corpus.record, "read", corpus.cfg)  # type: ignore[arg-type]
    try:
        with reader.read() as rtxn:
            rtxn.query("SELECT count(*) FROM dead_letters")  # holds a snapshot
            _note(store, "p2")
            assert store.wal_checkpoint("PASSIVE") is False  # frames the reader pins remain
    finally:
        reader.close()
    assert store.wal_checkpoint("PASSIVE") is True


def _run_until_idle(
    env: Env,
    kinds: Mapping[str, JobHandler],
    *,
    idle_exit_s: float = timing.IDLE_EXIT_S,
    limit_s: float = 15,
) -> str:
    stop = threading.Event()
    timer = threading.Timer(limit_s, stop.set)
    timer.start()
    try:
        result = run_worker(
            settings_for(env.data_home), kinds=kinds, idle_exit_s=idle_exit_s, stop=stop
        )
    finally:
        timer.cancel()
    return result.reason


def _enqueue_after(env: Env, earlier, kind: str):  # type: ignore[no-untyped-def]
    """Enqueue a job created strictly after `earlier` (same priority, later in the claim)."""
    wait_for(lambda: utc_now() > earlier.created_at, timeout=5, what="the clock to move")
    return env.queue.enqueue(kind, {}, "free")


def always_busy(runs: dict[str, int]) -> JobHandler:
    def handler(ctx: JobContext) -> JobOutcome:
        runs["busy"] = runs.get("busy", 0) + 1
        raise storage_error("STO_DB_BUSY")

    return handler


def counted(runs: dict[str, int], name: str) -> JobHandler:
    def handler(ctx: JobContext) -> JobOutcome:
        runs[name] = runs.get(name, 0) + 1
        return JobOutcome("succeeded", None, {})

    return handler


@pytest.mark.process
@pytest.mark.parametrize("requeue_error", ["none", "busy"])
def test_busy_job_waits_a_tick_while_others_run__STO_055(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    requeue_error: str,
) -> None:
    """R7-F2: a job requeued for `STO_DB_BUSY` is claimed at a later tick, not again in the
    same pass: a later job of the same priority runs, and the loop goes idle on its own.
    Error class of the busy requeue (one write with its hold): when that write meets
    `STO_DB_BUSY` the change stays pending, nothing more is claimed on the corpus until it is
    written at the next tick, with its hold, so the loop never spins."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    calls = _busy_requeue_fails(
        monkeypatch, storage_error("STO_DB_BUSY"), times=1 if requeue_error == "busy" else 0
    )
    runs: dict[str, int] = {}
    busy = env.queue.enqueue("busy", {}, "free")
    other = _enqueue_after(env, busy, "other")
    reason = _run_until_idle(env, {"busy": always_busy(runs), "other": counted(runs, "other")})
    assert reason == "idle"  # not ended by the time limit
    assert runs.get("other") == 1
    assert env.job(other.job_id).state == "succeeded"
    held = env.job(busy.job_id)
    assert (held.state, held.crash_resumes) == ("queued", 0)
    # About one claim per tick while the loop counts its idle time, never a spin.
    assert 1 <= runs["busy"] <= timing.IDLE_EXIT_S / TICK_S + 3
    assert all(c is not None for c in calls)  # every busy requeue holds
    if requeue_error == "none":
        assert len(warnings_naming(caplog, busy.job_id, "STO_DB_BUSY")) == runs["busy"]
    else:
        assert warnings_naming(caplog, busy.job_id, "job change failed", "STO_DB_BUSY")
        assert len(calls) >= 2  # the failed write and its retry


def _holder_token(env: Env) -> LeaseToken:
    """Become the holder at generation 1: acquire step 6 (fence raise and recovery)."""
    token = LeaseToken(env.store.record.corpus_uid, "wk_test", 1)
    env.queue.requeue_orphaned(token)
    return token


def _in(seconds: float) -> str:
    return to_utc_text(datetime.now(UTC) + timedelta(seconds=seconds))


def test_requeue_with_not_before_holds_the_job_back__STO_055__STO_161(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The busy requeue is one fenced write (R7-F2 follow-up): `requeue(..., not_before=...)`
    makes the job `queued` and leaves it out of the claim until that time (STO-161's filter);
    a later `not_before` already set is kept; a pending control still takes effect (STO-164);
    `requeue` without it changes no `not_before` (preemption and release, STO-165)."""
    monkeypatch.setattr(corpus_module, "_lease_verifier", lambda token: True)  # no worker lease
    token = _holder_token(env)
    first = env.queue.enqueue("k", {}, "free")
    second = _enqueue_after(env, first, "k")
    soon = _in(60)
    assert env.queue.claim_next(token).job_id == first.job_id  # type: ignore[union-attr]
    env.queue.requeue(token, first.job_id, not_before=soon)
    held = env.job(first.job_id)
    assert (held.state, held.not_before, held.crash_resumes) == ("queued", soon, 0)
    claimed = env.queue.claim_next(token)
    assert claimed is not None and claimed.job_id == second.job_id  # the held job is skipped

    env.queue.requeue(token, second.job_id)  # plain requeue: no hold
    assert env.job(second.job_id).not_before is None
    assert env.queue.claim_next(token).job_id == second.job_id  # type: ignore[union-attr]
    env.queue.set_control(second.job_id, "pause")
    env.queue.requeue(token, second.job_id, not_before=soon)
    paused = env.job(second.job_id)
    assert (paused.state, paused.not_before) == ("paused", None)  # the control wins

    later = _in(600)
    with env.store.write(name="test.later") as txn:
        txn.execute("UPDATE jobs SET not_before = ? WHERE job_id = ?", (later, first.job_id))
    with env.store.write(name="test.run") as txn:
        txn.execute(
            "UPDATE jobs SET state = 'running', lease_holder = 'wk_test', lease_generation = 1"
            " WHERE job_id = ?",
            (first.job_id,),
        )
    env.queue.requeue(token, first.job_id, not_before=soon)
    assert env.job(first.job_id).not_before == later  # a later time is kept


def _busy_requeue_fails(
    monkeypatch: pytest.MonkeyPatch, error: BaseException, *, times: int
) -> list[str | None]:
    """The first `times` requeues that carry a `not_before` (the busy hold) raise `error`;
    returns the `not_before` of every requeue call."""
    real = SqliteJobQueue.requeue
    calls: list[str | None] = []
    left = {"n": times}

    def requeue(self: SqliteJobQueue, lease, job_id: str, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(kwargs.get("not_before"))
        if kwargs.get("not_before") is not None and left["n"] > 0:
            left["n"] -= 1
            raise error
        return real(self, lease, job_id, **kwargs)

    monkeypatch.setattr(SqliteJobQueue, "requeue", requeue)
    return calls


@pytest.mark.process
def test_busy_requeue_that_loses_the_lease_gives_it_up__STO_055__STO_195(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _busy_requeue_fails(
        monkeypatch, LeaseLost("test: the corpus fence holds another generation"), times=1
    )
    released: list[int] = []
    real_release = WorkerLease.release

    def spy_release(self: WorkerLease, token, **kwargs):  # type: ignore[no-untyped-def]
        released.append(token.generation)
        return real_release(self, token, **kwargs)

    monkeypatch.setattr(WorkerLease, "release", spy_release)
    busy = env.queue.enqueue("busy", {}, "free")
    assert _run_until_idle(env, {"busy": busy_once({}, [])}) == "idle"
    assert env.job(busy.job_id).state == "succeeded"
    assert len(set(released)) >= 2  # the lost lease was given up, then a new one taken


def _raise_open_failure() -> None:
    raise _open_failed(sqlite3.OperationalError("disk I/O error"), "corpus", 3, 5.0)


def _named(ctx: JobContext) -> None:
    """R7-F3: the handler names its unit through the job context."""
    with ctx.unit("document", "doc-7"):
        _raise_open_failure()


def _ended(ctx: JobContext) -> None:
    """A unit whose body ended normally is no longer named."""
    with ctx.unit("document", "doc-8"):
        pass
    _raise_open_failure()


def _caught(ctx: JobContext) -> None:
    """RF10-F2 (a): a unit whose error the handler caught (MST-042: record the item and
    continue) is not the subject of a later failure outside any unit."""
    try:
        with ctx.unit("document", "doc-parse-failed"):
            raise ValueError("parse error")
    except ValueError:
        pass
    _raise_open_failure()


def _inner(ctx: JobContext) -> None:
    """RF10-F2 (b): an inner unit that ended normally does not clear the outer one."""
    with ctx.unit("document", "doc-outer"):
        with ctx.unit("artifact", "art-inner"):
            pass
        _raise_open_failure()


@pytest.mark.process
@pytest.mark.parametrize(
    ("first_run", "letters"),
    [
        (_named, [("document", "doc-7", "open", "STO_DB_BUSY")]),
        (_ended, []),
        (_caught, []),
        (_inner, [("document", "doc-outer", "open", "STO_DB_BUSY")]),
    ],
    ids=["named", "ended", "caught", "inner"],
)
def test_open_failure_dead_letters_the_named_unit__STO_341__STO_167(
    env: Env, first_run: Callable[[JobContext], None], letters: list[tuple]
) -> None:
    """STO-341 records a subject on the dead-letter list when it counts the open failure only
    when the unit the failure leaves is named (a document, work item or artifact); a failure
    outside any named unit is counted with no dead letter."""
    calls: list[int] = []

    def handler(ctx: JobContext) -> JobOutcome:
        calls.append(ctx.job.crash_resumes)
        if len(calls) == 1:
            first_run(ctx)
        return JobOutcome("succeeded", None, {})

    job = env.queue.enqueue("open_fails", {}, "free")
    run(env, {"open_fails": handler}, until=lambda: env.job(job.job_id).state == "succeeded")
    assert calls == [0, 1]
    assert env.job(job.job_id).crash_resumes == 1
    found = env.rows(
        "SELECT kind, subject, step, error_code FROM dead_letters WHERE job_id = ?",
        (job.job_id,),
    )
    assert found == letters
    assert env.rows("SELECT count(*) FROM dead_letters")[0][0] == len(letters)


def _open_then(env: Env, monkeypatch: pytest.MonkeyPatch, error: RagError) -> dict[str, int]:
    """Once armed, every corpus open raises `error`; returns the open-attempt counter."""
    armed = {"on": 0, "opens": 0}
    real_open = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

    def flaky_open(cls, record, mode, cfg, **kwargs):  # type: ignore[no-untyped-def]
        if armed["on"]:
            armed["opens"] += 1
            raise error
        return real_open(cls, record, mode, cfg, **kwargs)

    monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(flaky_open))
    return armed


@pytest.mark.process
def test_lease_lost_while_counting_an_open_failure_stops__STO_341__STO_195__STO_166(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R7-N1 (2): the counting write meets the fence of a successor (`LeaseLost`): the lease
    is given up and the count is not written; the next holder's recovery counts the job."""
    real = SqliteJobQueue.requeue_after_open_failure
    db = env.store.record.path / "corpus.db"
    tries: list[str] = []

    def successor_first(self: SqliteJobQueue, lease, job_id: str, **kwargs):  # type: ignore[no-untyped-def]
        if not tries:
            conn = sqlite3.connect(db, timeout=30, isolation_level=None)
            try:  # a successor raised the fence (STO-197)
                conn.execute(
                    "UPDATE corpus_meta SET value = CAST(value AS INTEGER) + 1"
                    " WHERE key = 'lease_generation'"
                )
            finally:
                conn.close()
        try:
            state = real(self, lease, job_id, **kwargs)
        except LeaseLost:
            tries.append("lost")
            raise
        tries.append(state)
        return state

    monkeypatch.setattr(SqliteJobQueue, "requeue_after_open_failure", successor_first)
    calls: list[int] = []

    def handler(ctx: JobContext) -> JobOutcome:
        calls.append(ctx.job.crash_resumes)
        if len(calls) == 1:
            with ctx.unit("document", "doc-5"):
                raise open_failure("doc-5")
        return JobOutcome("succeeded", None, {})

    job = env.queue.enqueue("open_fails", {}, "free")
    run(env, {"open_fails": handler})
    assert tries == ["lost"]  # never counted by the lost holder
    assert calls == [0, 1]
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("succeeded", 1)  # counted by recovery
    assert env.rows("SELECT count(*) FROM dead_letters")[0][0] == 0


@pytest.mark.process
def test_other_count_write_error_is_retried_at_the_next_tick__STO_341(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """R7-N1 (4): any other storage error on the counting write: retried at the next tick."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    real = SqliteJobQueue.requeue_after_open_failure
    tries = {"n": 0}

    def busy_once_write(self: SqliteJobQueue, lease, job_id: str, **kwargs):  # type: ignore[no-untyped-def]
        tries["n"] += 1
        if tries["n"] == 1:
            raise storage_error("STO_DB_BUSY")
        return real(self, lease, job_id, **kwargs)

    monkeypatch.setattr(SqliteJobQueue, "requeue_after_open_failure", busy_once_write)
    calls: list[int] = []

    def handler(ctx: JobContext) -> JobOutcome:
        calls.append(ctx.job.crash_resumes)
        if len(calls) == 1:
            raise open_failure("doc-7")
        return JobOutcome("succeeded", None, {})

    job = env.queue.enqueue("open_fails", {}, "free")
    run(env, {"open_fails": handler}, until=lambda: env.job(job.job_id).state == "succeeded")
    assert tries["n"] == 2
    assert calls == [0, 1]
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("succeeded", 1)
    assert warnings_naming(caplog, job.job_id, "open failure not counted")


def _corrupt_at(
    point: str, monkeypatch: pytest.MonkeyPatch, env: Env
) -> tuple[JobHandler, Callable[[str], None]]:
    """The first job's handler and the check of what the halt left untried, for each point at
    which a job meets `STO_DB_CORRUPT`."""
    if point == "handler":
        return raising("STO_DB_CORRUPT"), lambda job_id: None
    if point == "busy_requeue":
        calls = _busy_requeue_fails(monkeypatch, storage_error("STO_DB_CORRUPT"), times=1)
        runs: dict[str, int] = {}

        def busy_checked(job_id: str) -> None:
            assert runs == {"busy": 1} and len(calls) == 1  # nothing more ran or was tried

        return always_busy(runs), busy_checked
    if point == "reopen":  # the reopen that would count an open failure
        armed = _open_then(env, monkeypatch, storage_error("STO_DB_CORRUPT"))

        def failing(ctx: JobContext) -> JobOutcome:
            armed["on"] = 1
            raise open_failure("doc-4")

        def reopen_checked(job_id: str) -> None:
            assert armed["opens"] == 1  # no further open of a corrupt corpus

        return failing, reopen_checked
    assert point == "count_write"  # the write that counts an open failure
    tries: list[str] = []

    def corrupt(self: SqliteJobQueue, lease, job_id: str, **kwargs):  # type: ignore[no-untyped-def]
        tries.append(job_id)
        raise storage_error("STO_DB_CORRUPT")

    monkeypatch.setattr(SqliteJobQueue, "requeue_after_open_failure", corrupt)

    def open_fails(ctx: JobContext) -> JobOutcome:
        raise open_failure("doc-6")

    def count_checked(job_id: str) -> None:
        assert tries == [job_id]  # halted at once: never retried, not even at release

    return open_fails, count_checked


@pytest.mark.process
@pytest.mark.parametrize("point", ["handler", "busy_requeue", "reopen", "count_write"])
def test_corrupt_database_halts_the_corpus__STO_055__STO_341__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, point: str
) -> None:
    """`STO_DB_CORRUPT` halts the corpus wherever a job meets it: in the handler (the M0 class
    kept by STO-055), at the busy requeue (STO-055), at the reopen or the count write of an
    open failure (R7-N1, STO-341). The job is left `running` for `doctor`, the later job stays
    `queued` (nothing more ran on the corpus), the runner logs one halt line, and nothing that
    failed is tried again."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    handler, untried = _corrupt_at(point, monkeypatch, env)
    job = env.queue.enqueue("first", {}, "free")
    later = _enqueue_after(env, job, "plain")
    run(env, {"first": handler, "plain": counted({}, "plain")})
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("running", 0)  # left for doctor
    assert env.job(later.job_id).state == "queued"
    assert len(halt_lines(caplog, job.job_id)) == 1
    untried(job.job_id)


@pytest.mark.process
def test_corrupt_reopen_at_release_halts__STO_341__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """R7-N1: the release's last try to count an open failure meets `STO_DB_CORRUPT`: halt
    as every other `STO_DB_CORRUPT` path does (no requeue, no checkpoint on the corpus)."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    stop = threading.Event()
    phase = {"now": "normal"}
    real_open = SqliteCorpusStore.open.__func__  # type: ignore[attr-defined]

    def flaky_open(cls, record, mode, cfg, **kwargs):  # type: ignore[no-untyped-def]
        if phase["now"] == "fail":  # the runner's reopen in a tick: still failing
            phase["now"] = "corrupt"
            stop.set()  # end the loop; the release tries once more
            raise open_failure("doc-9")
        if phase["now"] == "corrupt":
            raise storage_error("STO_DB_CORRUPT")
        return real_open(cls, record, mode, cfg, **kwargs)

    monkeypatch.setattr(SqliteCorpusStore, "open", classmethod(flaky_open))
    checkpoints: list[str] = []
    real_checkpoint = worker_module._wal_checkpoint

    def spy_checkpoint(store: SqliteCorpusStore, mode):  # type: ignore[no-untyped-def]
        if phase["now"] == "corrupt":
            checkpoints.append(mode)
        return real_checkpoint(store, mode)

    monkeypatch.setattr(worker_module, "_wal_checkpoint", spy_checkpoint)

    def failing(ctx: JobContext) -> JobOutcome:
        phase["now"] = "fail"
        raise open_failure("doc-9")

    job = env.queue.enqueue("open_fails", {}, "free")
    timer = threading.Timer(120, stop.set)
    timer.start()
    try:
        run_worker(
            settings_for(env.data_home), kinds={"open_fails": failing}, idle_exit_s=None, stop=stop
        )
    finally:
        timer.cancel()
    assert phase["now"] == "corrupt"
    final = env.job(job.job_id)
    assert (final.state, final.crash_resumes) == ("running", 0)
    assert halt_lines(caplog, job.job_id)
    assert checkpoints == []  # nothing more touched the corrupt corpus


def _release_after_a_busy_finish(
    env: Env, monkeypatch: pytest.MonkeyPatch, *, release_finish: RagError, release_requeue: bool
) -> tuple[str, list[str], list[str]]:
    """A job's finish meets `STO_DB_BUSY` (pending) and ends the loop; at release the pending
    finish raises `release_finish`, and the requeue of the `running` job raises
    `STO_DB_CORRUPT` when `release_requeue`. Returns the job id, the requeued ids and the
    checkpoints run after the corrupt error."""
    stop = threading.Event()
    phase = {"now": "run"}
    requeued: list[str] = []
    checkpoints: list[str] = []

    def finish(self: SqliteJobQueue, *args: object, **kwargs: object) -> None:
        if phase["now"] == "run":
            phase["now"] = "release"
            stop.set()  # the loop ends; the release tries the change once more
            raise storage_error("STO_DB_BUSY")
        if release_finish.code == "STO_DB_CORRUPT":
            phase["now"] = "corrupt"
        raise release_finish

    real_requeue = SqliteJobQueue.requeue

    def requeue(self: SqliteJobQueue, lease, job_id: str, **kwargs):  # type: ignore[no-untyped-def]
        requeued.append(job_id)
        if release_requeue and phase["now"] == "release":
            phase["now"] = "corrupt"
            raise storage_error("STO_DB_CORRUPT")
        return real_requeue(self, lease, job_id, **kwargs)

    real_checkpoint = worker_module._wal_checkpoint

    def spy_checkpoint(store: SqliteCorpusStore, mode):  # type: ignore[no-untyped-def]
        if phase["now"] == "corrupt":
            checkpoints.append(mode)
        return real_checkpoint(store, mode)

    monkeypatch.setattr(SqliteJobQueue, "finish", finish)
    monkeypatch.setattr(SqliteJobQueue, "requeue", requeue)
    monkeypatch.setattr(worker_module, "_wal_checkpoint", spy_checkpoint)
    job = env.queue.enqueue("done", {}, "free")
    timer = threading.Timer(120, stop.set)
    timer.start()
    try:
        run_worker(
            settings_for(env.data_home),
            kinds={"done": lambda ctx: JobOutcome("succeeded", None, {})},
            idle_exit_s=None,
            stop=stop,
        )
    finally:
        timer.cancel()
    assert phase["now"] == "corrupt"
    return job.job_id, requeued, checkpoints


@pytest.mark.process
def test_corrupt_pending_change_at_release_halts__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """FB-10 follow-up: at release, the last try of a pending job change meets
    `STO_DB_CORRUPT`: halt as every other `STO_DB_CORRUPT` path does; the job is not requeued
    and no checkpoint runs on the corpus."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    job_id, requeued, checkpoints = _release_after_a_busy_finish(
        env, monkeypatch, release_finish=storage_error("STO_DB_CORRUPT"), release_requeue=False
    )
    assert env.job(job_id).state == "running"  # left for doctor
    assert requeued == []
    assert checkpoints == []
    assert halt_lines(caplog, job_id)


@pytest.mark.process
def test_corrupt_requeue_at_release_halts__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """FB-10 follow-up: at release, the requeue of a `running` job meets `STO_DB_CORRUPT`:
    halt; no checkpoint runs on the corpus."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    job_id, requeued, checkpoints = _release_after_a_busy_finish(
        env, monkeypatch, release_finish=storage_error("STO_DB_BUSY"), release_requeue=True
    )
    assert requeued == [job_id]
    assert env.job(job_id).state == "running"
    assert checkpoints == []
    assert halt_lines(caplog, job_id)


# --- FB-10 second follow-up (re-review RF10) ------------------------------------------------


def _second_corpus(env: Env, name: str = "beta") -> tuple[SqliteCorpusStore, SqliteJobQueue]:
    registry, cfg = make_registry(env.data_home)
    store = SqliteCorpusStore.open(make_corpus(registry, name), "write", cfg)
    return store, SqliteJobQueue(store, cfg)


@pytest.mark.process
# slow: each busy run lasts two ticks by design, and several run before the later jobs do.
@pytest.mark.slow
def test_slow_busy_jobs_leave_stop_and_other_work_served__STO_055__STO_161(env: Env) -> None:
    """RF10-F1 (the reviewer's probe): two jobs on one corpus whose runs take longer than a tick
    and then fail busy. The runner returns to its loop after each held job, so a later job of
    the same priority on that corpus and a job on a second corpus both run, and `stop` ends the
    loop within one job's run."""
    release = threading.Event()  # the end of the busy (only for the cleanup of a red run)
    runs: dict[str, int] = {}

    def slow_busy(ctx: JobContext) -> JobOutcome:
        runs["busy"] = runs.get("busy", 0) + 1
        threading.Event().wait(2 * TICK_S)  # a busy write: its timeout is longer than a tick
        if release.is_set():
            return JobOutcome("succeeded", None, {})
        raise storage_error("STO_DB_BUSY")

    first = env.queue.enqueue("slow_busy", {}, "free")
    second = _enqueue_after(env, first, "slow_busy")
    later = _enqueue_after(env, second, "other")
    beta_store, beta_queue = _second_corpus(env)
    try:
        beta_job = beta_queue.enqueue("other", {}, "free")
        stop = threading.Event()
        done = threading.Event()
        kinds = {"slow_busy": slow_busy, "other": counted(runs, "other")}

        def loop() -> None:
            try:
                run_worker(settings_for(env.data_home), kinds=kinds, idle_exit_s=None, stop=stop)
            finally:
                done.set()

        worker = threading.Thread(target=loop, name="test-worker", daemon=True)
        worker.start()
        try:
            wait_for(
                lambda: (
                    env.job(later.job_id).state == "succeeded"
                    and beta_queue.get(beta_job.job_id).state == "succeeded"
                ),
                timeout=30,
                what="the later job and the second corpus's job to run",
            )
        finally:
            stop.set()
            asked = time.monotonic()
            watchdog = threading.Timer(15, release.set)  # a red run still ends
            watchdog.start()
            ended = done.wait(60)
            took = time.monotonic() - asked
            watchdog.cancel()
            release.set()
            worker.join(30)
        assert ended
        assert took < 10, f"the loop took {took:.1f} s to honour stop"  # one run is 0.5 s
        assert runs["busy"] >= 2
        assert {env.job(first.job_id).state, env.job(second.job_id).state} <= {"queued", "running"}
    finally:
        beta_store.close()


@pytest.mark.process
def test_corrupt_running_list_at_release_halts__STO_288(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """RF10-N1: at release, the read of the `running` jobs meets `STO_DB_CORRUPT`: halt as the
    other release paths do; no checkpoint runs on the corpus."""
    caplog.set_level(logging.WARNING, logger="retrellysrag")
    phase = {"now": "run"}

    def corrupt_list(self: SqliteJobQueue, *args: object, **kwargs: object) -> list:
        phase["now"] = "corrupt"
        raise storage_error("STO_DB_CORRUPT")

    checkpoints: list[str] = []
    real_checkpoint = worker_module._wal_checkpoint

    def spy_checkpoint(store: SqliteCorpusStore, mode):  # type: ignore[no-untyped-def]
        if phase["now"] == "corrupt":
            checkpoints.append(mode)
        return real_checkpoint(store, mode)

    monkeypatch.setattr(SqliteJobQueue, "list", corrupt_list)
    monkeypatch.setattr(worker_module, "_wal_checkpoint", spy_checkpoint)
    job = env.queue.enqueue("done", {}, "free")
    run(env, {"done": counted({}, "done")})
    assert env.job(job.job_id).state == "succeeded"
    assert phase["now"] == "corrupt"  # the release read the list
    assert checkpoints == []
    assert halt_lines(caplog)
    assert not [r for r in caplog.records if "lease release hook failed" in r.getMessage()]


@pytest.mark.process
@pytest.mark.slow
@pytest.mark.parametrize("failure", ["busy", "lease_lost"])
def test_a_busy_run_is_not_idle_time__STO_055__STO_191(
    env: Env, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """CI (Windows, slow pass): a pass that ran a handler is not idle time even when the job
    did not finish (a busy requeue that is pending, or a lease lost at that requeue). A busy
    run longer than `idle_exit_s` must not end the loop while due work is left. Slow by
    design: a run longer than the idle exit, then the idle exit itself."""
    error: BaseException = (
        storage_error("STO_DB_BUSY")
        if failure == "busy"
        else LeaseLost("test: the corpus fence holds another generation")
    )
    _busy_requeue_fails(monkeypatch, error, times=1)
    runs: dict[str, int] = {}
    slow_s = 1.5 * timing.IDLE_EXIT_S  # [CAL] a slow busy write: longer than `idle_exit_s`

    def slow_busy_once(ctx: JobContext) -> JobOutcome:
        runs["busy"] = runs.get("busy", 0) + 1
        if runs["busy"] == 1:
            threading.Event().wait(slow_s)
            raise storage_error("STO_DB_BUSY")
        return JobOutcome("succeeded", None, {})

    busy = env.queue.enqueue("busy", {}, "free")
    other = _enqueue_after(env, busy, "other")
    reason = _run_until_idle(env, {"busy": slow_busy_once, "other": counted(runs, "other")})
    assert reason == "idle"
    assert env.job(other.job_id).state == "succeeded"  # due work ran before the loop idled
    if failure == "busy":
        # Held for one tick plus its run (`slow_s`), longer than `idle_exit_s`: the loop may
        # go idle while it waits (R7-F2), and the job stays `queued` for a later run; when the
        # passes are slow (a loaded runner, CI run 48495575713) the hold ends first and the job
        # runs again before the idle exit. Either is allowed; the guard is the `other` job above.
        held = env.job(busy.job_id)
        assert (held.state, held.crash_resumes) in {("queued", 0), ("succeeded", 0)}
        assert runs == {"busy": 1 if held.state == "queued" else 2, "other": 1}
    else:  # the release requeued it without a hold: it ran again and finished
        assert env.job(busy.job_id).state == "succeeded"
        assert runs == {"busy": 2, "other": 1}


BUSY_TIMEOUT_MS = 100  # data.sqlite.busy_timeout_ms of the two busy-budget tests
# The busy budget at that timeout (`_Runner.busy_budget_s`): the timeout on the first try and
# on each of STO-055's retries, plus their longest delays: 4 x 0.1 + 3 x 0.25 = 1.15 s.
BUSY_BUDGET_S = (BUSY_RETRIES + 1) * BUSY_TIMEOUT_MS / 1000 + BUSY_RETRIES * max(BUSY_DELAY_RANGE_S)


@pytest.mark.process
@pytest.mark.slow
def test_long_run_that_fails_busy_is_held_only_for_the_busy_budget__STO_055__STO_162(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF10b-F1: the hold is one tick plus the shorter of the job's run and the time a busy
    write can wait (the busy timeout on each of the first try and STO-055's three retries,
    plus their delays). A job that worked well past that budget, committing a unit, and then
    met one `STO_DB_BUSY` is claimed again within about a tick plus the budget, not after a
    time as long as its whole run. Slow by design: the run must outlast the budget (1.15 s)
    and the hold must pass."""
    make_registry(env.data_home, data__sqlite__busy_timeout_ms=BUSY_TIMEOUT_MS)
    work_s = 2 * BUSY_BUDGET_S  # an hour of work, scaled down: twice the budget
    marks: dict[str, float] = {}
    runs: list[int] = []
    # The loop's passes (start, end), on the monotonic clock.
    passes: list[tuple[float, float]] = []
    real_step = worker_module._Runner._step

    def spy_step(runner, state):  # type: ignore[no-untyped-def]
        start = time.monotonic()
        try:
            return real_step(runner, state)
        finally:
            passes.append((start, time.monotonic()))

    monkeypatch.setattr(worker_module._Runner, "_step", spy_step)

    def long_then_busy(ctx: JobContext) -> JobOutcome:
        runs.append(len(runs) + 1)
        if len(runs) == 1:
            ctx.checkpoint("u1", {"unit": 1}, lambda txn: None)
            threading.Event().wait(work_s)
            marks["raised"] = time.time()  # wall time, to compare with `not_before`
            marks["raised_mono"] = time.monotonic()
            raise storage_error("STO_DB_BUSY")
        marks["again_mono"] = time.monotonic()
        assert ctx.done("u1")  # resumes from its checkpoint (STO-162)
        return JobOutcome("succeeded", None, {})

    job = env.queue.enqueue("long", {}, "free")
    run(env, {"long": long_then_busy}, until=lambda: env.job(job.job_id).state == "succeeded")
    final = env.job(job.job_id)
    assert (final.state, runs) == ("succeeded", [1, 2])
    assert final.not_before is not None
    held_s = parse_utc_text(final.not_before).timestamp() - marks["raised"]
    # Not a tick plus the whole run (2.55 s); 0.5 s covers the write [CAL].
    assert held_s <= TICK_S + BUSY_BUDGET_S + 0.5, f"held {held_s:.2f} s"
    # Claimed at the first pass once the hold is over, counted in passes rather than seconds
    # so a loaded runner's slow passes and writes cannot fail it (I1 plan choice 5): no whole
    # pass starts after `not_before` (plus a tick for the clock reads) and ends before the
    # second run starts. A claim that waits past `not_before` fails here.
    due = marks["raised_mono"] + held_s + TICK_S
    idle = [
        (a - marks["raised_mono"], b - marks["raised_mono"])
        for a, b in list(passes)
        if a >= due and b <= marks["again_mono"]
    ]
    assert idle == [], f"passes after the hold that did not claim: {idle}; held {held_s:.2f} s"


ALTERNATIONS = 3  # busy runs that show the alternation: first, second, first again


@pytest.mark.process
@pytest.mark.slow
def test_two_busy_jobs_past_the_budget_alternate_until_the_busy_ends__STO_055__STO_191(
    env: Env,
) -> None:
    """RF10c-F1, an accepted limit (the coordinator, end-of-P1 owner question): while a corpus
    stays busy, two jobs whose runs exceed one tick plus the busy budget alternate, so a later
    job of the same priority waits and the loop does not go idle; when the busy ends the later
    job runs and the loop goes idle. A change of this behaviour should change this test.
    It counts busy requeues, not seconds: after the first job is requeued the second runs, and
    after the second the first runs again, each time passing over the later job. Slow by
    design: three runs, each longer than a tick plus the busy budget (1.4 s)."""
    make_registry(env.data_home, data__sqlite__busy_timeout_ms=BUSY_TIMEOUT_MS)
    busy_over = threading.Event()
    runs: dict[str, int] = {}
    run_s = TICK_S + BUSY_BUDGET_S + 0.5  # [CAL] past the hold by 0.5 s

    def slow_busy(ctx: JobContext) -> JobOutcome:
        if busy_over.is_set():
            return JobOutcome("succeeded", None, {})
        runs["busy"] = runs.get("busy", 0) + 1
        threading.Event().wait(run_s)  # work, then a busy wait of the whole budget
        if busy_over.is_set():
            return JobOutcome("succeeded", None, {})
        raise storage_error("STO_DB_BUSY")

    first = env.queue.enqueue("slow_busy", {}, "free")
    second = _enqueue_after(env, first, "slow_busy")
    later = _enqueue_after(env, second, "other")
    stop = threading.Event()
    done = threading.Event()
    result: dict[str, str] = {}
    kinds = {"slow_busy": slow_busy, "other": counted(runs, "other")}

    def loop() -> None:
        try:
            exit_ = run_worker(
                settings_for(env.data_home), kinds=kinds, idle_exit_s=timing.IDLE_EXIT_S, stop=stop
            )
            result["reason"] = exit_.reason
        finally:
            done.set()

    worker = threading.Thread(target=loop, name="test-worker", daemon=True)
    worker.start()
    try:
        wait_for(
            lambda: runs.get("busy", 0) >= ALTERNATIONS,
            timeout=60,
            what="the busy jobs to alternate",
        )
        assert "other" not in runs  # the later job waits while the corpus stays busy
        assert env.job(later.job_id).state == "queued"
        assert not done.is_set()  # and the loop has not gone idle
        busy_over.set()
        wait_for(
            lambda: env.job(later.job_id).state == "succeeded",
            timeout=60,
            what="the later job once the busy ended",
        )
        assert done.wait(60), "the loop did not go idle after the busy ended"
        assert result["reason"] == "idle"
    finally:
        busy_over.set()
        stop.set()
        worker.join(60)
