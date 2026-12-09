"""copy_consistent (STO-300), M0 plan Task 20."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from retrellysrag.storage.copy import CopyOptions, CopyResult, copy_consistent
from tests.support.maint_fixtures import make_env, seed_document, write_file
from tests.support.procs import finish, read_line, run_py, wait_for

NOW = "2026-11-20T10:00:00.000Z"


def _scalar(path: Path, sql: str) -> object:
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


def _schema(path: Path) -> list[tuple[str, str, str]]:
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        rows = conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
        return [(str(t), str(n), str(q)) for t, n, q in rows.fetchall()]
    finally:
        conn.close()


def _dead_letter(store, subject: str) -> None:  # type: ignore[no-untyped-def]
    with store.write(name="t") as txn:
        txn.execute(
            "INSERT INTO dead_letters (kind, subject, step, error_code, message, first_seen_at,"
            " last_seen_at) VALUES ('document', ?, 'parse', 'X', 'm', ?, ?)",
            (subject, NOW, NOW),
        )


@pytest.mark.process
def test_copy_consistent__STO_300(data_home: Path, tmp_path: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    seed_document(store, record.corpus_uid)
    write_file(record.path / "vectors" / "fp.1.vec", 100)
    dest = tmp_path / "out" / "copy.db"

    source = record.path / "corpus.db"
    seeded = _scalar(source, "SELECT epoch FROM index_epoch")
    assert seeded == 2  # the seed raised it once

    def epoch() -> int:
        return int(_scalar(source, "SELECT epoch FROM index_epoch"))  # type: ignore[arg-type]

    writer = run_py("maint_writer", str(data_home), "alpha")
    try:
        assert read_line(writer) == "ready"
        # The writer is committing before the copy starts, and goes on after it: the copy
        # ran while it wrote (each of its transactions adds one letter and one epoch step).
        wait_for(lambda: epoch() >= seeded + 3, timeout=60, what="the writer's first commits")
        result = copy_consistent(store, dest, CopyOptions())
        wait_for(lambda: epoch() > result.index_epoch, timeout=60, what="a commit after the copy")
    finally:
        # `finish` closes standard input, reads the output and requires exit 0. Calling
        # `communicate()` after closing standard input by hand fails on Python 3.12.
        out, _err = finish(writer)
    assert int(out.strip().splitlines()[-1]) > result.index_epoch - seeded

    assert isinstance(result, CopyResult)
    assert _scalar(dest, "PRAGMA integrity_check") == "ok"
    assert _scalar(dest, "SELECT epoch FROM index_epoch") == result.index_epoch
    assert result.index_epoch >= seeded + 3  # the writer's commits before the copy are in it
    assert result.size_bytes == dest.stat().st_size > 0
    assert result.seconds >= 0
    # the copy holds a whole number of the writer's transactions: each added one letter and
    # one epoch step
    letters = _scalar(dest, "SELECT count(*) FROM dead_letters")
    assert result.index_epoch == seeded + letters
    assert _scalar(dest, "SELECT count(*) FROM chunk_placements") == 2
    # It is a corpus database like its source: our application id, the same schema version
    # and the same schema.
    for pragma in ("application_id", "user_version"):
        assert _scalar(dest, f"PRAGMA {pragma}") == _scalar(source, f"PRAGMA {pragma}")
    assert _schema(dest) == _schema(source)
    # no vector file, no sidecar of any kind: only the database
    assert sorted(p.name for p in dest.parent.iterdir()) == ["copy.db"]
    store.close()


def test_copy_refuses_an_existing_destination__STO_300(data_home: Path, tmp_path: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    dest = tmp_path / "copy.db"
    dest.write_bytes(b"mine")
    with pytest.raises(FileExistsError):
        copy_consistent(store, dest, CopyOptions())
    assert dest.read_bytes() == b"mine"
    store.close()


def test_copy_empty_tables__STO_300(data_home: Path, tmp_path: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    _dead_letter(store, "a")
    _dead_letter(store, "b")
    dest = tmp_path / "copy.db"
    copy_consistent(store, dest, CopyOptions(empty_tables=("dead_letters",)))
    assert _scalar(dest, "SELECT count(*) FROM dead_letters") == 0
    with store.read() as txn:
        assert txn.query("SELECT count(*) FROM dead_letters")[0][0] == 2  # the source is intact

    with pytest.raises(ValueError):
        copy_consistent(store, tmp_path / "other.db", CopyOptions(empty_tables=("no_such_table",)))
    assert not (tmp_path / "other.db").exists()  # a refused copy leaves nothing behind
    store.close()


def test_copy_reset_runtime_state__STO_300(data_home: Path, tmp_path: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    with store.write(name="t") as txn:
        for job_id, state in (("job_r", "running"), ("job_p", "paused"), ("job_s", "succeeded")):
            txn.execute(
                "INSERT INTO jobs (job_id, kind, cost_class, state, created_at, lease_holder,"
                " lease_generation) VALUES (?, 'k', 'free', ?, ?, 'wk_1', 3)",
                (job_id, state, NOW),
            )
        txn.execute(
            "INSERT INTO job_checkpoints (job_id, unit_key, done_at) VALUES ('job_r', 'u1', ?)",
            (NOW,),
        )
    plain = tmp_path / "plain.db"
    copy_consistent(store, plain, CopyOptions())
    assert _scalar(plain, "SELECT state FROM jobs WHERE job_id = 'job_r'") == "running"
    assert _scalar(plain, "SELECT count(*) FROM job_checkpoints") == 1

    reset = tmp_path / "reset.db"
    copy_consistent(store, reset, CopyOptions(reset_runtime_state=True))
    assert _scalar(reset, "SELECT state FROM jobs WHERE job_id = 'job_r'") == "queued"
    assert _scalar(reset, "SELECT lease_holder FROM jobs WHERE job_id = 'job_r'") is None
    assert _scalar(reset, "SELECT lease_generation FROM jobs WHERE job_id = 'job_r'") is None
    assert _scalar(reset, "SELECT state FROM jobs WHERE job_id = 'job_p'") == "paused"
    assert _scalar(reset, "SELECT state FROM jobs WHERE job_id = 'job_s'") == "succeeded"
    assert _scalar(reset, "SELECT count(*) FROM job_checkpoints") == 0
    with store.read() as txn:  # the source keeps its state
        assert txn.query("SELECT state FROM jobs WHERE job_id = 'job_r'")[0][0] == "running"
        assert txn.query("SELECT count(*) FROM job_checkpoints")[0][0] == 1
    store.close()


def test_copy_leaves_cache_tables_empty__STO_300(data_home: Path, tmp_path: Path) -> None:
    """`result_cache` and `llm_cache` are M1 tables; a copy of a corpus that has them empties
    them (QRY-184)."""
    registry, cfg, record, store = make_env(data_home)
    conn = sqlite3.connect(record.path / "corpus.db", isolation_level=None)
    conn.execute(
        "INSERT INTO result_cache VALUES ('a', 1, '{}', '2026-11-30T00:00:00.000Z',"
        " '2026-11-30T00:00:00.000Z', x'00')"
    )
    conn.execute("CREATE TABLE llm_cache (k TEXT, v TEXT)")  # not created until a later phase
    conn.execute("INSERT INTO llm_cache VALUES ('a', 'text drawn from another corpus')")
    conn.close()
    dest = tmp_path / "copy.db"
    copy_consistent(store, dest, CopyOptions())
    assert _scalar(dest, "SELECT count(*) FROM result_cache") == 0
    assert _scalar(dest, "SELECT count(*) FROM llm_cache") == 0
    store.close()
