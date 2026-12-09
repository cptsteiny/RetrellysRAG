"""Maintenance: temporary files, checks, repair limits, the open-file limit (Task 20).

STO-001, STO-235, STO-279, STO-280, STO-281, STO-286.
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

from retrellysrag.engine.jobkinds import production_kinds
from retrellysrag.model.errors import RagError
from retrellysrag.storage import SqliteKeywordIndex, limits, vecfile
from retrellysrag.storage.corpus import SqliteCorpusStore
from retrellysrag.storage.jobs import SqliteJobQueue
from retrellysrag.storage.maintenance import (
    CheckReport,
    CollectReport,
    Finding,
    Maintenance,
)
from retrellysrag.storage.protocols import Coverage
from retrellysrag.storage.rebuild import rebuild_derived
from retrellysrag.storage.worker import run_worker
from tests.support import records, timing
from tests.support.maint_fixtures import make_env, seed_document, table_counts, write_file
from tests.support.procs import wait_for
from tests.support.store_fixtures import make_corpus, make_registry, settings_for

HASH_A = "ab" + "0" * 62
HASH_B = "cd" + "1" * 62


def _raw(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path, isolation_level=None)


def _finding(report: CheckReport, name: str) -> Finding:
    found = [f for f in report.findings if f.name == name]
    assert found, f"no finding {name!r} in {[f.name for f in report.findings]}"
    return found[0]


def _names(report: CheckReport) -> set[str]:
    return {f.name for f in report.findings}


# --- STO-279 ---------------------------------------------------------------------------------


def test_collect_tmp__STO_279(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    corpus = record.path
    old = [
        write_file(data_home / "tmp" / "old.bin", 10, hours_old=30),
        write_file(data_home / "tmp" / "sub" / "old2.bin", 20, hours_old=48),
        write_file(corpus / "tmp" / "partial", 30, hours_old=25),
        write_file(corpus / "vectors" / "a.1.vec.tmp", 40, hours_old=30),
        write_file(corpus / "vectors" / "ann" / "b.1.usearch.tmp", 50, hours_old=30),
    ]
    keep = [
        write_file(data_home / "tmp" / "young.bin", 5, hours_old=1),
        write_file(corpus / "tmp" / "young", 5),
        write_file(corpus / "vectors" / "c.1.vec", 5, hours_old=30),  # not a *.tmp
        write_file(corpus / "vectors" / "young.vec.tmp", 5, hours_old=1),
        write_file(corpus / "notes.tmp", 5, hours_old=30),  # *.tmp outside vectors/ and tmp/
        write_file(data_home / "cache" / "plugin-env", 5, hours_old=30),
        write_file(data_home / "backups" / "x.tmp", 5, hours_old=30),
    ]
    maintenance = Maintenance(registry, cfg)

    dry = maintenance.collect_tmp()
    assert isinstance(dry, CollectReport)
    assert dry.files == 5 and dry.bytes == 150
    assert all(p.exists() for p in old + keep)
    assert list(dry.paths) == sorted(dry.paths)
    assert "tmp/old.bin" in dry.paths
    assert "corpora/alpha/vectors/ann/b.1.usearch.tmp" in dry.paths
    assert not any(str(data_home) in p for p in dry.paths)  # relative to the data home

    done = maintenance.collect_tmp(apply=True)
    assert (done.files, done.bytes, done.paths) == (dry.files, dry.bytes, dry.paths)
    assert not any(p.exists() for p in old)
    assert all(p.exists() for p in keep)
    assert maintenance.collect_tmp(apply=True) == CollectReport(0, 0, ())

    # The age is `data.tmp.max_age_hours`, read at each call: at 2 hours a 3-hour-old file
    # goes, which the default 24 would keep, and a 1-hour-old one stays.
    cfg.write_user("data.tmp.max_age_hours", 2, actor="test")
    three = write_file(corpus / "tmp" / "three", 1, hours_old=3)
    one = write_file(data_home / "tmp" / "one", 1, hours_old=1)
    report = maintenance.collect_tmp(apply=True)
    assert report.files == 1 and report.paths == ("corpora/alpha/tmp/three",)
    assert not three.exists() and one.exists()

    # The lease hook (STO-190 step 6; its place in the hook list is checked by
    # `test_lease_start_checks.py`) is the same collection, applied.
    stale = write_file(data_home / "tmp" / "old", 1, hours_old=30)
    maintenance.collect_tmp_hook(None)  # type: ignore[arg-type]
    assert not stale.exists() and one.exists()


def test_collect_tmp_keeps_a_file_it_cannot_delete__STO_279(
    data_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from retrellysrag.storage import maintenance as module

    registry, cfg = make_registry(data_home)
    stuck = write_file(data_home / "tmp" / "stuck", 7, hours_old=30)
    free = write_file(data_home / "tmp" / "free", 3, hours_old=30)
    real = module._unlink

    def fail_stuck(path: Path) -> None:
        if path.name == "stuck":
            raise PermissionError("in use")
        real(path)

    monkeypatch.setattr(module, "_unlink", fail_stuck)
    report = Maintenance(registry, cfg).collect_tmp(apply=True)
    assert stuck.exists() and not free.exists()
    assert (report.files, report.bytes) == (1, 3)  # only what was removed is reported


# --- STO-280 ---------------------------------------------------------------------------------


def test_check_data_home__STO_280(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    maintenance = Maintenance(registry, cfg)
    healthy = maintenance.check_data_home()
    assert healthy.ok and healthy.level == "data_home"
    info = _finding(healthy, "databases")
    text = "\n".join(info.examples)
    assert "registry.db" in text and "corpora/alpha/corpus.db" in text
    assert "application_id=" in text and "user_version=" in text
    assert str(data_home) not in text

    gone = registry.create_corpus("gone")
    shutil.rmtree(gone.path)
    swapped = registry.create_corpus("swapped")
    with _raw(swapped.path / "corpus.db") as conn:
        conn.execute("UPDATE corpus_meta SET value = 'other' WHERE key = 'corpus_uid'")
    stray = data_home / "corpora" / "stray"
    stray.mkdir()
    (stray / "keep.txt").write_text("mine")
    leftover = write_file(data_home / "backups" / "registry.db.tmp", 3)

    report = maintenance.check_data_home()
    assert not report.ok
    assert _finding(report, "corpus_path_missing").examples == ("gone",)
    assert _finding(report, "corpus_uid_mismatch").examples == ("swapped",)
    assert _finding(report, "unregistered_directory").examples == ("corpora/stray",)
    assert _finding(report, "leftover_tmp").examples == ("backups/registry.db.tmp",)
    # Spec 02 STO-279/STO-280 (reconciliation R-12): orphan collection does not clean `backups/`
    # or `migrations-backup/`; the next migration does. The advice must not claim otherwise.
    advice = _finding(report, "leftover_tmp").hint
    assert "migration" in advice and "tmp/" in advice, advice
    assert stray.is_dir() and (stray / "keep.txt").exists()  # never deleted (STO-017)
    assert leftover.exists()  # reported, not removed by a check


def test_check_data_home_reports_a_wrong_application_id__STO_280(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    with _raw(record.path / "corpus.db") as conn:
        conn.execute("PRAGMA application_id = 7")
    report = Maintenance(registry, cfg).check_data_home()
    assert not report.ok
    assert "alpha" in _finding(report, "application_id").examples[0]


# --- STO-281 ---------------------------------------------------------------------------------


def test_check_corpus_quick_and_full__STO_281(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    uid = record.corpus_uid
    sid, svid = seed_document(store, uid)
    maintenance = Maintenance(registry, cfg)

    for level in ("quick", "full"):
        report = maintenance.check_corpus(uid, level)  # type: ignore[arg-type]
        assert report.ok and report.level == level and report.findings == ()

    db = record.path / "corpus.db"
    with _raw(db) as conn:
        # a placement whose chunk text differs from the extracted text
        conn.execute("UPDATE chunks SET text = 'zzz' WHERE chunk_seq = 1")
        # an orphan chunk
        conn.execute(
            "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
            " occurrence, block_type, chunker_name, chunker_version) VALUES"
            " ('ch_orphan', ?, 'o', ?, '[]', 0, 'paragraph', 'f', '1')",
            (sid, "9" * 64),
        )
        # an originals row without a file
        conn.execute(
            "INSERT INTO originals (content_sha256, size_bytes, stored_at, storage_ref)"
            " VALUES (?, 3, 'now', ?)",
            (HASH_A, f"originals/ab/{HASH_A}"),
        )
        # a running job with no lease
        conn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, created_at, lease_holder,"
            " lease_generation) VALUES ('job_x', 'k', 'free', 'running', 'now', 'wk_1', 1)"
        )
    # a file without a row
    write_file(record.path / "originals" / "cd" / HASH_B, 4)

    quick = maintenance.check_corpus(uid, "quick")
    assert quick.ok  # quick looks at the database itself only

    full = maintenance.check_corpus(uid, "full")
    assert not full.ok
    assert _finding(full, "placement_text_mismatch").count == 1
    assert _finding(full, "chunk_without_placement").examples == ("ch_orphan",)
    assert _finding(full, "original_row_without_file").examples == (HASH_A,)
    assert _finding(full, "original_file_without_row").examples == (HASH_B,)
    assert _finding(full, "running_job_without_lease").examples == ("job_x",)
    store.close()


def test_check_corpus_caps_examples_at_20__STO_281(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    with _raw(record.path / "corpus.db") as conn:
        for i in range(25):
            digest = f"{i:02x}" + "0" * 62
            conn.execute(
                "INSERT INTO originals (content_sha256, size_bytes, stored_at, storage_ref)"
                " VALUES (?, 1, 'now', 'r')",
                (digest,),
            )
    report = Maintenance(registry, cfg).check_corpus(record.corpus_uid, "full")
    found = _finding(report, "original_row_without_file")
    assert found.count == 25 and len(found.examples) == 20


def test_check_corpus_live_lease_is_not_an_orphan__STO_281(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    with _raw(record.path / "corpus.db") as conn:
        conn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, created_at, lease_holder,"
            " lease_generation) VALUES ('job_x', 'k', 'free', 'running', 'now', 'wk_1', 2)"
        )
    maintenance = Maintenance(registry, cfg)
    assert "running_job_without_lease" in _names(
        maintenance.check_corpus(record.corpus_uid, "full")
    )
    # a registry row naming holder and generation, with a fresh heartbeat
    with _raw(data_home / "registry.db") as conn:
        conn.execute(
            "INSERT INTO worker_leases (corpus_uid, holder_id, generation, heartbeat_at,"
            " holds_os_lock, yield_requested) VALUES (?, 'wk_1', 2,"
            " strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), 1, 0)",
            (record.corpus_uid,),
        )
    assert maintenance.check_corpus(record.corpus_uid, "full").ok
    # the same row with a stale heartbeat is no live lease
    with _raw(data_home / "registry.db") as conn:
        conn.execute("UPDATE worker_leases SET heartbeat_at = '2020-01-01T00:00:00.000Z'")
    assert "running_job_without_lease" in _names(
        maintenance.check_corpus(record.corpus_uid, "full")
    )


def test_check_corpus_foreign_key_and_damage__STO_281(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    uid = record.corpus_uid
    seed_document(store, uid)
    store.close()
    maintenance = Maintenance(registry, cfg)
    with _raw(record.path / "corpus.db") as conn:
        conn.execute(
            "INSERT INTO chunk_placements (source_version_id, ordinal, chunk_seq, char_start,"
            " char_end, line_start, line_end) VALUES ('sv_missing', 0, 1, 0, 1, 1, 1)"
        )
    full = maintenance.check_corpus(uid, "full")
    assert _finding(full, "foreign_key_check").count >= 1
    assert maintenance.check_corpus(uid, "quick").ok

    (record.path / "corpus.db").write_bytes(b"not a database" * 100)
    for level in ("quick", "full"):
        damaged = maintenance.check_corpus(uid, level)  # type: ignore[arg-type]
        assert not damaged.ok
        assert _names(damaged) & {"database_unreadable", "application_id"}


def test_check_corpus_wrong_application_id_and_unknown_corpus__STO_281(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    maintenance = Maintenance(registry, cfg)
    with _raw(record.path / "corpus.db") as conn:
        conn.execute("PRAGMA application_id = 7")
    report = maintenance.check_corpus(record.corpus_uid, "quick")
    assert not report.ok and "application_id" in _names(report)
    with pytest.raises(RagError) as excinfo:
        maintenance.check_corpus("no-such-corpus", "quick")
    assert excinfo.value.code == "COR_CORPUS_NOT_FOUND"


def test_check_corpus_old_schema_version_is_reported__STO_281(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    store.close()
    with _raw(record.path / "corpus.db") as conn:
        conn.execute("PRAGMA user_version = 0")
    report = Maintenance(registry, cfg).check_corpus(record.corpus_uid, "quick")
    assert not report.ok and "schema_version" in _names(report)


# --- STO-286 ---------------------------------------------------------------------------------


def test_repair_invents_nothing__STO_286(data_home: Path) -> None:
    registry, cfg, record, store = make_env(data_home)
    uid = record.corpus_uid
    seed_document(store, uid)
    write_file(record.path / "tmp" / "old", 5, hours_old=30)
    with _raw(record.path / "corpus.db") as conn:
        conn.execute("DELETE FROM extracted_texts")
    before = table_counts(store)
    maintenance = Maintenance(registry, cfg)

    report = maintenance.check_corpus(uid, "full")
    damage = _finding(report, "placement_text_mismatch")
    assert not report.ok and damage.count == 2
    assert "snapshot" in damage.hint.lower()
    maintenance.collect_tmp(apply=True)
    maintenance.check_data_home()
    maintenance.check_corpus(uid, "quick")

    assert table_counts(store) == before  # nothing was written to any base table
    assert before["extracted_texts"] == 0
    store.close()


# --- STO-001 ---------------------------------------------------------------------------------

# Tables the rebuild of STO-284 and the worker's lease may write; every other table of
# `corpus.db` is the source of truth and must come out of the rebuild unchanged. The keyword
# tables are compared by their answers instead (STO-283 rewrites them).
_REBUILT = frozenset(
    {
        "chunk_fts", "chunk_fts_config", "chunk_fts_data", "chunk_fts_docsize", "chunk_fts_idx",
        "chunk_trgm", "chunk_trgm_config", "chunk_trgm_data", "chunk_trgm_docsize",
        "chunk_trgm_idx",
        "index_epoch",  # raised by each rebuild's last step (STO-113, STO-283)
        "jobs", "job_checkpoints", "run_reports",  # the rebuild jobs themselves (STO-162, STO-168)
        "sqlite_sequence",
    }
)  # fmt: skip
# `embedding_spaces` stays compared, without the columns STO-113 step 5 sets for a new file.
_FILE_COLUMNS = ("file_name", "file_generation")
# `corpus_meta` stays compared, without the rows the rebuild and the lease are specified to
# write (U3b-F5); `corpus_uid`, `corpus_id`, `artifact_seq_high` (STO-108) and the schema rows
# (STO-251) must come out unchanged.
_REBUILT_META = (
    "lease_generation",  # the fence, raised by a new holder at step 6 (STO-197)
    "keyword_options",  # written in the keyword rebuild's swap transaction (STO-097, STO-283)
    "keyword_rebuild",  # the keyword rebuild's progress row, written and deleted (STO-283)
    "keyword_rebuild_pending",  # deleted by the rebuild's swap (STO-255, STO-283)
)
_WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)
_WAIT_S = 60.0  # generous: hosted runners have 2 or 3 cores


def _source_tables(store: SqliteCorpusStore) -> dict[str, list[str]]:
    """Every row of every source-of-truth table, as sorted text."""
    with store.read() as txn:
        names = [
            str(r[0])
            for r in txn.query("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
        ]
        out: dict[str, list[str]] = {}
        for name in names:
            if name in _REBUILT:
                continue
            columns = [str(r[1]) for r in txn.query(f'PRAGMA table_info("{name}")')]
            kept = [c for c in columns if not (name == "embedding_spaces" and c in _FILE_COLUMNS)]
            listed = ", ".join(f'"{c}"' for c in kept)
            sql, params = f'SELECT {listed} FROM "{name}"', ()
            if name == "corpus_meta":
                sql += f" WHERE key NOT IN ({', '.join('?' * len(_REBUILT_META))})"
                params = _REBUILT_META
            out[name] = sorted(repr(tuple(r)) for r in txn.query(sql, params))
        return out


def _derived_files(data_home: Path, corpus: Path) -> list[Path]:
    """Every derived file STO-001 names that the data home holds: vector and approximate-index
    files under `vectors/`, the `tmp/` files and the plugin cache (`<data home>/cache/`,
    STO-019)."""
    roots = (corpus / "vectors", corpus / "tmp", data_home / "tmp", data_home / "cache")
    return sorted(p for root in roots if root.exists() for p in root.rglob("*") if p.is_file())


@pytest.mark.process
def test_deleting_derived_files_loses_nothing__STO_001(data_home: Path) -> None:
    """Every derived file of a corpus is deleted while a worker holds its lease; the rebuild
    STO-284 names (`rebuild_derived`) makes them again from the databases. The corpus then
    answers the same keyword and vector lookups from a vector file again, and no
    source-of-truth table changed."""
    registry, cfg = timing.timed_registry(data_home, data__vectors__sqlite_scan_rows=0)
    record = make_corpus(registry, "alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    stop = threading.Event()
    worker: threading.Thread | None = None
    try:
        ctx = records.commit_ctx(store, cfg=cfg)
        for number in range(3):  # 60 chunks and one table summary, each with a vector
            blocks = [f"w{number}x{i} common tok{i % 7}" for i in range(20)]
            d = records.doc(
                record.corpus_uid,
                f"file:d{number}",
                [(("H", f"s{number}"), t) for t in blocks],
                tables=(0, 1) if number == 0 else (),
                table_summary="tablesum of the first" if number == 0 else None,
            )
            report = records.run_commit(store, ctx, d)
            records.embed_all(store, ctx, report.delta)
        queue = SqliteJobQueue(store, cfg)
        first = vecfile.enqueue_rebuild(store, records.FINGERPRINT)
        assert first is not None
        index = ctx.indexing.vectors

        def coverage() -> Coverage:
            with store.read() as txn:
                return index.coverage(txn, records.FINGERPRINT)

        live = int(store_one(store, "SELECT count(*) FROM embeddings WHERE orphaned_at IS NULL"))
        assert live >= 60  # every chunk, and the table summary

        def served_by_a_file() -> bool:
            c = coverage()
            return c.file_rows == live and c.delta_rows == 0

        def done(job_id: str) -> bool:
            return queue.get(job_id).state == "succeeded"

        worker = threading.Thread(
            target=run_worker,
            args=(settings_for(data_home),),
            kwargs={"kinds": production_kinds(), "idle_exit_s": None, "stop": stop},
            name="sto001-worker",
        )
        worker.start()
        wait_for(lambda: done(first), timeout=_WAIT_S, what="the first vector file")
        assert served_by_a_file()

        write_file(data_home / "tmp" / "x", 5)
        write_file(data_home / "cache" / "plugin-env", 5)
        write_file(record.path / "tmp" / "y", 5)
        rng = np.random.default_rng(7)
        queries = []
        for _ in range(12):
            q = rng.standard_normal(records.DIM).astype("<f4")
            queries.append((q / np.linalg.norm(q)).astype("<f4").tobytes())
        expressions = ["common", "tok3", "w1x4", "w2x19 OR tok5", "tablesum", "s0"]

        def keyword() -> dict[str, list[tuple[int, float]]]:
            with store.read() as txn:
                return {
                    e: SqliteKeywordIndex().search(txn, e, weights=_WEIGHTS, limit=100)
                    for e in expressions
                }

        def dense() -> list[list[tuple[int, float]]]:
            with store.read() as txn:
                return [index.search_dense(txn, records.FINGERPRINT, q, 10, None) for q in queries]

        keyword_before, dense_before = keyword(), dense()
        assert all(keyword_before.values()) and all(dense_before)
        tables_before = _source_tables(store)
        with store.read() as txn:
            meta_keys = {str(r[0]) for r in txn.query("SELECT key FROM corpus_meta")}
        assert {"corpus_uid", "corpus_id", "artifact_seq_high"} <= meta_keys - set(_REBUILT_META)
        maintenance = Maintenance(registry, cfg)
        assert maintenance.check_corpus(record.corpus_uid, "full").ok

        derived = _derived_files(data_home, record.path)
        assert {p.parent.name for p in derived} >= {"vectors", "tmp", "cache"}
        vecfile.CACHE.clear()  # Windows refuses to delete a mapped file (WinError 32)
        for path in derived:
            path.unlink()
        for directory in (data_home / "tmp", data_home / "cache", record.path / "tmp"):
            shutil.rmtree(directory)
        assert _derived_files(data_home, record.path) == []
        assert coverage().file_rows == 0  # the lookups below are not served by a stale file

        job_ids = rebuild_derived(store, queue)
        for job_id in job_ids:
            wait_for(lambda job_id=job_id: done(job_id), timeout=_WAIT_S, what="the rebuild")
        vecfile.CACHE.clear()

        assert served_by_a_file(), coverage()
        assert any(p.suffix == ".vec" for p in _derived_files(data_home, record.path))
        assert _close(keyword(), keyword_before)
        assert _close(dense(), dense_before)
        assert _source_tables(store) == tables_before
        assert maintenance.check_data_home().ok
        assert maintenance.check_corpus(record.corpus_uid, "full").ok
    finally:
        stop.set()
        if worker is not None:
            worker.join(_WAIT_S)
        store.close()
    assert worker is not None and not worker.is_alive()


def store_one(store: SqliteCorpusStore, sql: str) -> object:
    with store.read() as txn:
        return txn.query(sql)[0][0]


def _close(got: object, want: object) -> bool:
    """The same ids in the same order with scores within 1e-6, for a nest of lists and
    dicts of `(id, score)` pairs."""
    if isinstance(want, dict):
        return (
            isinstance(got, dict)
            and got.keys() == want.keys()
            and all(_close(got[k], want[k]) for k in want)
        )
    assert isinstance(got, list) and isinstance(want, list)
    if want and isinstance(want[0], list):
        return len(got) == len(want) and all(_close(a, b) for a, b in zip(got, want, strict=True))
    return [i for i, _ in got] == [i for i, _ in want] and all(
        abs(a - b) <= 1e-6 for (_, a), (_, b) in zip(got, want, strict=True)
    )


# --- STO-235 ---------------------------------------------------------------------------------


@pytest.mark.process
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such limit (STO-235)")
def test_open_file_limit_raised__STO_235() -> None:
    from tests.support.procs import run_py

    proc = run_py("maint_limit_proc", "256")
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, err
    result = json.loads(out.strip().splitlines()[-1])
    hard = result["hard"]
    assert result["before"][0] == 256
    wanted = 4096 if hard < 0 else min(hard, 4096)
    assert result["after"][0] >= wanted
    assert result["returned"][0] == 256 and result["returned"][1] == result["after"][0]
    assert result["after"][1] == hard  # the hard limit is never touched


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such limit (STO-235)")
def test_open_file_limit_refused_raise_warns_and_returns__STO_235(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import resource

    real = resource.getrlimit(resource.RLIMIT_NOFILE)

    def refuse(*_: object) -> None:
        raise OSError("not permitted")

    monkeypatch.setattr(limits, "_get", lambda: (256, 4096))
    monkeypatch.setattr(limits, "_set", refuse)
    monkeypatch.setattr(limits, "_system_cap", lambda: 8192)
    with caplog.at_level(logging.WARNING, logger="retrellysrag.storage.limits"):
        assert limits.raise_open_file_limit() == (256, 256)
    assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert resource.getrlimit(resource.RLIMIT_NOFILE) == real  # nothing was changed


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX limits")
def test_open_file_limit_is_capped_and_never_lowered__STO_235(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int]] = []
    monkeypatch.setattr(limits, "_get", lambda: (256, -1))  # -1: unlimited hard limit
    monkeypatch.setattr(limits, "_set", lambda soft, hard: calls.append((soft, hard)))
    monkeypatch.setattr(limits, "_system_cap", lambda: 10240)
    assert limits.raise_open_file_limit() == (256, 10240)
    assert calls == [(10240, -1)]

    calls.clear()
    monkeypatch.setattr(limits, "_get", lambda: (20000, 30000))
    assert limits.raise_open_file_limit() == (20000, 20000)  # already above the cap
    assert calls == []


def test_open_file_limit_is_a_no_op_on_windows__STO_235(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(limits.sys, "platform", "win32")
    assert limits.raise_open_file_limit() == (0, 0)


def test_chunk_in_a_retained_version_is_not_an_orphan__STO_281(data_home: Path) -> None:
    """DAT-011: a chunk lives while a version that is not `expired` places it."""
    registry, cfg, record, store = make_env(data_home)
    uid = record.corpus_uid
    _, svid = seed_document(store, uid)
    store.close()
    maintenance = Maintenance(registry, cfg)
    with _raw(record.path / "corpus.db") as conn:
        conn.execute("UPDATE source_versions SET status = 'superseded'")
    assert maintenance.check_corpus(uid, "full").ok
    with _raw(record.path / "corpus.db") as conn:
        conn.execute("UPDATE source_versions SET status = 'expired'")
    found = _finding(maintenance.check_corpus(uid, "full"), "chunk_without_placement")
    assert found.count == 2
