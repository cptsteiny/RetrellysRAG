"""Disk usage and counts (M1 P1 plan Task 24): STO-301, STO-302.

Each file size here is a logical size (`st_size`), so sparse files and allocation units, which
differ by platform, never enter an assertion. A vector file is built by the real rebuild (the
lease predicates of `vecfile` are replaced as `test_vecfile` does); originals are real objects
put through `DirOriginalsStore`. `dbstat` is probed, and the probe's answer is printed so the CI
log records which branch each system took (plan Review Focus 2).
"""

from __future__ import annotations

import hashlib
import io
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from retrellysrag.config.service import ConfigService
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage import usage, vecfile
from retrellysrag.storage.corpus import (
    ReadTxn,
    SqliteCorpusStore,
    WriteTxn,
    set_lease_verifier,
)
from retrellysrag.storage.embeddings import SqliteVectorIndex
from retrellysrag.storage.originals import DirOriginalsStore
from retrellysrag.storage.protocols import Coverage, VectorRow
from tests.storage.test_keyword import seed_artifact, seed_version
from tests.support.maint_fixtures import NOW, Token
from tests.support.originals_fixtures import add_version
from tests.support.store_fixtures import make_corpus, make_registry

FP = "0123456789abcdef"
DIM = 8
FP_JSON = '{"model": "test-embedder", "dim": 8}'
FILE_ROW_BYTES = DIM * 4 + 8  # a vector file row: dim float32 values and one signed 64-bit id
STORED_ROW_BYTES = DIM * 2  # the space stores float16
WRITES = 50  # commits of the STO-302 thread test: enough for the reader to overlap several
CATEGORIES = (
    "text",
    "keyword_index",
    "embeddings",
    "graph",
    "provenance",
    "tables_and_figures",
    "artifacts",
    "jobs_and_reports",
    "other",
)


class Preds:
    """The lease predicates of `vecfile`, reporting the lock held and the checks run."""

    def os_lock_held(self, token: object) -> bool:
        return True

    def file_writes_allowed(self, token: object) -> bool:
        return True

    def run_due_os_lock_hooks(self, token: object) -> bool:
        return True


@pytest.fixture(autouse=True)
def _process_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # The conftest of this directory has cleared the cache, the verifier and the handler.
    set_lease_verifier(lambda token: True)
    preds = Preds()
    monkeypatch.setattr(vecfile, "os_lock_held", preds.os_lock_held)
    monkeypatch.setattr(vecfile, "file_writes_allowed", preds.file_writes_allowed)
    monkeypatch.setattr(vecfile, "run_due_os_lock_hooks", preds.run_due_os_lock_hooks)
    yield


@dataclass
class Fx:
    cfg: ConfigService
    record: CorpusRecord
    store: SqliteCorpusStore
    index: SqliteVectorIndex
    originals: DirOriginalsStore
    token: Token

    @property
    def dir(self) -> Path:
        return self.record.path


@pytest.fixture
def fx(data_home: Path) -> Iterator[Fx]:
    registry, cfg = make_registry(data_home, data__vectors__sqlite_scan_rows=0)
    record = make_corpus(registry, "alpha")
    store = SqliteCorpusStore.open(record, "write", cfg)
    token = Token(record.corpus_uid, "holder", 1)
    with store.write(name="fence") as txn:
        txn.execute("UPDATE corpus_meta SET value = '1' WHERE key = 'lease_generation'")
    try:
        yield Fx(
            cfg,
            record,
            store,
            SqliteVectorIndex(store, cfg, record.path),
            DirOriginalsStore(store, record.path),
            token,
        )
    finally:
        store.close()


@contextmanager
def write(store: SqliteCorpusStore, reason: str | None = "document") -> Iterator[WriteTxn]:
    with store.write(name="test") as txn:
        yield txn
        if reason is not None:
            store.bump_epoch(txn, reason)


def sha(label: object) -> str:
    return hashlib.sha256(str(label).encode()).hexdigest()


def vector_rows(ids: range) -> list[VectorRow]:
    rng = np.random.default_rng(7)
    m = rng.standard_normal((len(ids), DIM)).astype("<f4")
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    return [VectorRow(i, m[n].tobytes(), sha(i), False) for n, i in enumerate(ids)]


def add_vectors(fx: Fx, ids: range) -> None:
    with write(fx.store, "embeddings") as txn:
        fx.index.add(txn, FP, vector_rows(ids))


def make_space(fx: Fx) -> None:
    with write(fx.store, "space") as txn:
        fx.index.ensure_space(txn, FP, DIM, FP_JSON)


def pragma(store: SqliteCorpusStore, name: str) -> int:
    with store.read() as txn:
        return int(txn.query(f"SELECT * FROM pragma_{name}()")[0][0])


def put_file(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def seed_everything(fx: Fx) -> Path:
    """Chunks, keyword rows, a table, an artifact, a job, a float16 space with a file and an older
    generation, stored and purged originals, and the loose files. Returns the older file."""
    _, seqs = seed_version(fx.store, ["alpha text one", "beta text two", "gamma text three"])
    with write(fx.store) as txn:
        for seq in seqs:
            txn.execute(
                "INSERT INTO chunk_fts (rowid, heading, header, prefix, body, ident)"
                " VALUES (?, '', '', '', ?, '')",
                (seq, f"word{seq} " * 20),
            )
    seed_artifact(fx.store, seqs[0])
    with write(fx.store) as txn:
        txn.execute(
            "INSERT INTO source_versions (source_version_id, source_id, content_sha256,"
            " size_bytes, status, ingest_state, ingested_at, original_state, searchable)"
            " SELECT 'sv_table', source_id, ?, 1, 'superseded', 'recorded', ?, 'not_stored', 0"
            " FROM sources LIMIT 1",
            (sha("table"), NOW),
        )
        txn.execute(
            "INSERT INTO tables (source_version_id, table_id, n_rows, n_cols)"
            " VALUES ('sv_table', 't1', 2, 2)"
        )
        txn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, created_at)"
            " VALUES ('job_1', 'rebuild_keyword_index', 'free', 'queued', ?)",
            (NOW,),
        )
    # vectors: generation 1, then 2 (generation 1 stays until a sweep); five rows tombstoned
    make_space(fx)
    add_vectors(fx, range(1, 41))
    fx.index.rebuild(fx.token, FP)
    gen1 = fx.dir / "vectors" / vecfile.vec_file_name(FP, 1)
    add_vectors(fx, range(41, 51))
    fx.index.rebuild(fx.token, FP)
    with write(fx.store, "embeddings") as txn:
        fx.index.orphan(txn, range(1, 6))
    fx.index.tombstone(fx.token, FP, range(1, 6))
    # originals: two versions share one object, a third holds another, one purged, one never stored
    big = fx.originals.put(io.BytesIO(b"A" * 1000))
    small = fx.originals.put(io.BytesIO(b"B" * 500))
    uid = fx.record.corpus_uid
    with write(fx.store, "originals") as txn:
        held = [
            (add_version(txn, uid, "file:o1", big.content_sha256, 1000)[1], big),
            (add_version(txn, uid, "file:o2", big.content_sha256, 1000)[1], big),
            (add_version(txn, uid, "file:o3", small.content_sha256, 500)[1], small),
        ]
        for version, put in held:
            fx.originals.record(txn, put, source_version_id=version, has_secret=False)
        _, purged = add_version(txn, uid, "file:purged", sha("purged"), 7)
        add_version(txn, uid, "file:never", sha("never"), 9)
        txn.execute(
            "UPDATE source_versions SET original_state = 'purged' WHERE source_version_id = ?",
            (purged,),
        )
    put_file(fx.dir / "tmp" / "leftover.tmp", 1000)
    put_file(fx.dir / "migrations-backup" / "corpus-1.db.bak", 2000)
    put_file(fx.dir / "evals" / "report.json", 300)
    put_file(fx.dir / "figures" / "ab" / sha("crop"), 700)
    put_file(fx.dir / "vectors" / "ann" / f"{FP}.1.usearch", 123)
    return gen1


def test_disk_usage_categories__STO_301(fx: Fx) -> None:
    gen1 = seed_everything(fx)
    # free pages, so `reclaimable.free_pages` has something to count
    with fx.store.write(name="cache") as txn:
        for n in range(30):
            txn.execute(
                "INSERT INTO result_cache VALUES (?, 1, '[]', ?, ?, ?)",
                (f"k{n}", NOW, NOW, b"z" * 5000),
            )
    with fx.store.write(name="cache") as txn:
        txn.execute("DELETE FROM result_cache")
    fx.store.wal_checkpoint("TRUNCATE")
    with fx.store.read() as txn:
        present = usage._has_dbstat(txn)
        tables = int(txn.query("SELECT count(*) FROM sqlite_master WHERE type = 'table'")[0][0])

    got = usage.disk_usage(fx.store, fx.dir)

    assert tuple(got.database) == CATEGORIES
    assert all(v >= 0 for v in got.database.values())
    assert got.estimated is (not present)
    page = pragma(fx.store, "page_size")
    free_bytes = pragma(fx.store, "freelist_count") * page
    assert free_bytes > 0 and got.reclaimable.free_pages == free_bytes
    # the categories and the free pages account for the file, within one page per table
    file_size = (fx.dir / "corpus.db").stat().st_size
    assert abs(file_size - sum(got.database.values()) - free_bytes) <= page * tables
    for name in ("text", "keyword_index", "embeddings", "provenance", "jobs_and_reports"):
        assert got.database[name] > 0, name
    if present:
        for name in ("tables_and_figures", "artifacts"):
            assert got.database[name] > 0, name

    wal = fx.dir / "corpus.db-wal"
    assert got.wal == (wal.stat().st_size if wal.exists() else 0)

    by_generation = {v.generation: v for v in got.vector_files}
    assert set(by_generation) == {1, 2}
    current = by_generation[2]
    assert (current.fingerprint, current.state, current.file_name) == (
        FP,
        "active",
        vecfile.vec_file_name(FP, 2),
    )
    assert current.bytes == (fx.dir / "vectors" / current.file_name).stat().st_size > 0
    assert by_generation[1].bytes == gen1.stat().st_size
    assert got.reclaimable.old_generations == gen1.stat().st_size
    assert got.reclaimable.tombstoned_vector_rows == 5 * FILE_ROW_BYTES
    assert got.reclaimable.orphan_embeddings == 5 * STORED_ROW_BYTES
    assert got.reclaimable.retired_spaces == 0

    assert got.originals.stored_once == 1500
    assert got.originals.counting_versions == 2500  # the shared object once per version
    # not stored: the version `file:never`, the version seeded with the chunks and `sv_table`
    assert (got.originals.purged_versions, got.originals.never_stored_versions) == (1, 3)
    assert got.figure_crops == 700
    assert got.evals == 300
    assert got.migrations_backups >= 2000
    assert got.tmp == 1000
    assert got.ann_indexes == 123


@pytest.mark.probe
def test_dbstat_probe_records_this_systems_branch__STO_301(fx: Fx) -> None:
    """Prints which branch of STO-301 this system takes; CI's probe step shows it (open point 8).
    What each branch must return is asserted by the tests of the two branches, not here."""
    with fx.store.read() as txn:
        present = usage._has_dbstat(txn)
    print(f"probe dbstat present: {present} (sqlite {sqlite3.sqlite_version})")


def test_retired_space_bytes_are_reclaimable__STO_301(fx: Fx) -> None:
    make_space(fx)
    add_vectors(fx, range(1, 21))
    fx.index.rebuild(fx.token, FP)
    with write(fx.store, "space") as txn:
        txn.execute(
            "UPDATE embedding_spaces SET state = 'retired', retired_at = ? WHERE"
            " model_fingerprint = ?",
            (NOW, FP),
        )
    got = usage.disk_usage(fx.store, fx.dir)
    size = (fx.dir / "vectors" / vecfile.vec_file_name(FP, 1)).stat().st_size
    # a retired space's rows and file are counted once, under `retired_spaces`
    assert got.reclaimable.retired_spaces == size + 20 * STORED_ROW_BYTES
    assert got.reclaimable.old_generations == 0
    assert got.reclaimable.orphan_embeddings == 0
    assert got.reclaimable.tombstoned_vector_rows == 0
    assert [v.state for v in got.vector_files] == ["retired"]


def test_disk_usage_without_dbstat_is_estimated__STO_301(
    fx: Fx, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_everything(fx)
    fx.store.wal_checkpoint("TRUNCATE")
    monkeypatch.setattr(usage, "_has_dbstat", lambda txn: False)
    got = usage.disk_usage(fx.store, fx.dir)
    assert got.estimated is True
    assert tuple(got.database) == CATEGORIES
    assert all(v >= 0 for v in got.database.values())
    page = pragma(fx.store, "page_size")
    file_size = (fx.dir / "corpus.db").stat().st_size
    free_bytes = pragma(fx.store, "freelist_count") * page
    total = sum(got.database.values())
    assert abs(total - (file_size - free_bytes)) <= 0.10 * file_size
    for name in ("text", "keyword_index", "embeddings", "provenance"):
        assert got.database[name] > 0, name


def test_estimate_shares_follow_row_sizes__STO_301(fx: Fx, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without `dbstat` a table of large rows gets a larger share than one of small rows."""
    seed_version(fx.store, ["x" * 20_000 for _ in range(30)], uri="file:big")
    fx.store.wal_checkpoint("TRUNCATE")
    monkeypatch.setattr(usage, "_has_dbstat", lambda txn: False)
    got = usage.disk_usage(fx.store, fx.dir)
    assert got.database["text"] > 10 * got.database["provenance"] > 0


def test_every_table_has_a_category__STO_301(fx: Fx) -> None:
    with write(fx.store) as txn:  # the trigram table is optional: make it as an index would
        txn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_trgm USING fts5(text, content = 'chunks',"
            " content_rowid = 'chunk_seq', tokenize = 'trigram', detail = none)"
        )
    with fx.store.read() as txn:
        names = [
            str(r[0])
            for r in txn.query("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
        ]
    assert {"chunks", "chunk_fts_data", "chunk_trgm_data", "embeddings"} <= set(names)
    assert usage.unnamed_tables(names) == []
    assert usage.table_category("chunks") == "text"
    assert usage.table_category("chunk_fts_idx") == "keyword_index"
    assert usage.table_category("chunk_trgm_docsize") == "keyword_index"
    assert usage.table_category("chunk_fts_new_data") == "keyword_index"
    assert usage.table_category("embedding_spaces") == "embeddings"
    assert usage.table_category("graph_nodes") == "graph"
    assert usage.table_category("table_cells") == "tables_and_figures"
    assert usage.table_category("job_checkpoints") == "jobs_and_reports"
    assert usage.table_category("corpus_meta") == "other"
    assert usage.table_category("a_table_nobody_named") == "other"


def test_a_table_the_map_does_not_name_is_found__STO_301() -> None:
    """The check itself: a planted table name is reported, named ones and shadow tables are not."""
    planted = ["chunks", "chunk_fts_data", "graph_edges", "brand_new_table", "sqlite_sequence"]
    assert usage.unnamed_tables(planted) == ["brand_new_table"]


def test_missing_directories_and_vanished_files_count_zero__STO_301(
    fx: Fx, monkeypatch: pytest.MonkeyPatch
) -> None:
    got = usage.disk_usage(fx.store, fx.dir)
    assert (got.figure_crops, got.ann_indexes, got.originals.stored_once) == (0, 0, 0)
    assert got.vector_files == ()
    assert usage.tree_bytes(fx.dir / "nothing-here") == 0
    victim = put_file(fx.dir / "tmp" / "will-vanish.tmp", 10)
    real = usage._stat_size

    def vanish(path: Path) -> int:
        victim.unlink(missing_ok=True)
        return real(path)

    monkeypatch.setattr(usage, "_stat_size", vanish)
    assert usage.tree_bytes(fx.dir / "tmp") == 0  # the file went between listing and stat


def test_unreadable_vector_file_still_has_its_size__STO_301(fx: Fx) -> None:
    """A damaged file (no valid header) is listed with its size and adds no tombstoned rows."""
    make_space(fx)
    add_vectors(fx, range(1, 6))
    fx.index.rebuild(fx.token, FP)
    path = fx.dir / "vectors" / vecfile.vec_file_name(FP, 1)
    size = path.stat().st_size
    vecfile.CACHE.clear()
    with path.open("r+b") as fh:
        fh.write(b"\0" * 64)
    got = usage.disk_usage(fx.store, fx.dir)
    assert [(v.generation, v.bytes) for v in got.vector_files] == [(1, size)]
    assert got.reclaimable.tombstoned_vector_rows == 0


# --- STO-302 ---------------------------------------------------------------------------------


def test_corpus_counts_empty_and_seeded__STO_302(fx: Fx) -> None:
    empty = usage.corpus_counts(fx.store)
    assert (empty.sources, empty.chunks, empty.indexed_chunks) == (0, 0, 0)
    assert empty.versions_by_status == {"current": 0, "superseded": 0, "removed": 0, "expired": 0}
    assert empty.coverage == {}
    seed_version(fx.store, ["a", "b"], uri="file:a")
    seed_version(fx.store, ["c"], uri="file:b", status="superseded")
    seed_version(fx.store, ["d"], uri="file:c", indexed=False)
    make_space(fx)
    got = usage.corpus_counts(fx.store)
    assert got.sources == 3
    assert got.versions_by_status == {"current": 2, "superseded": 1, "removed": 0, "expired": 0}
    assert (got.chunks, got.indexed_chunks) == (4, 3)
    assert set(got.coverage) == {FP}
    cov = got.coverage[FP]
    assert isinstance(cov, Coverage) and cov.indexed == 3 and cov.with_vector == 0


def test_corpus_counts_in_one_snapshot__STO_302(fx: Fx) -> None:
    """A writer commits a source, one current version and one indexed chunk in single
    transactions while `corpus_counts` is called repeatedly: every call sees whole commits."""
    make_space(fx)
    reader = SqliteCorpusStore.open(fx.record, "read", fx.cfg)
    errors: list[BaseException] = []
    done = threading.Event()

    def writer() -> None:
        store = SqliteCorpusStore.open(fx.record, "write", fx.cfg)
        try:
            for n in range(WRITES):
                seed_version(store, [f"text {n}"], uri=f"file:{n}")
        except BaseException as exc:  # noqa: BLE001 - re-raised in the test thread
            errors.append(exc)
        finally:
            store.close()
            done.set()

    thread = threading.Thread(target=writer, daemon=True)
    seen: set[int] = set()
    calls = 0
    try:
        thread.start()
        while calls < 200 or not done.is_set():
            got = usage.corpus_counts(reader)
            calls += 1
            current = got.versions_by_status["current"]
            assert got.sources == current == got.indexed_chunks, (calls, got)
            seen.add(got.sources)
            if calls > 100_000:
                pytest.fail("the writer thread did not finish")
        final = usage.corpus_counts(reader)
    finally:
        thread.join(timeout=120)
        reader.close()
    assert not errors, errors
    assert not thread.is_alive()
    assert (final.sources, final.versions_by_status["current"], final.indexed_chunks) == (
        WRITES,
        WRITES,
        WRITES,
    )
    assert len(seen) >= 3, "the calls never overlapped the writes"
    assert set(final.coverage) == {FP}
    assert final.coverage[FP].indexed == WRITES


def test_corpus_counts_ignore_a_commit_made_mid_read__STO_302(fx: Fx) -> None:
    """Deterministic form: a commit lands while the counts are being read (inside the coverage
    call); the coverage still agrees with the counts read before it (one read transaction)."""
    seed_version(fx.store, ["first"], uri="file:first")
    make_space(fx)
    reader = SqliteCorpusStore.open(fx.record, "read", fx.cfg)
    real = SqliteVectorIndex(reader, fx.cfg, fx.dir)
    committed: list[bool] = []

    class Meanwhile:
        def coverage(self, txn: ReadTxn, fingerprint: str) -> Coverage:
            if not committed:
                seed_version(fx.store, ["second"], uri="file:second")
                committed.append(True)
            return real.coverage(txn, fingerprint)

    try:
        got = usage.corpus_counts(reader, vectors=Meanwhile())  # type: ignore[arg-type]
        later = usage.corpus_counts(reader)
    finally:
        reader.close()
    assert committed == [True]
    assert got.sources == got.indexed_chunks == got.coverage[FP].indexed == 1
    assert later.sources == later.indexed_chunks == later.coverage[FP].indexed == 2


def test_corpus_counts_coverage_fields_per_fingerprint__STO_302__STO_105(fx: Fx) -> None:
    _, seqs = seed_version(fx.store, ["one", "two", "three"])
    make_space(fx)
    with write(fx.store, "embeddings") as txn:
        fx.index.add(txn, FP, vector_rows(range(seqs[0], seqs[0] + 2)))
    got = usage.corpus_counts(fx.store)
    with fx.store.read() as txn:
        want = fx.index.coverage(txn, FP)
    assert got.coverage == {FP: want}
    assert (want.indexed, want.with_vector, want.delta_rows) == (3, 2, 2)
