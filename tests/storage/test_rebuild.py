"""Rebuilds, orphan collection and the enqueue helpers (M1 P1 plan Task 21; spec 02 STO-093,
STO-097, STO-103, STO-113, STO-114, STO-140, STO-162, STO-279 to STO-284, STO-288; MST-019).

Unless a test says otherwise: one corpus `alpha` whose fence is at the test token's generation,
an accepting lease verifier, and the job handlers run directly with a `JobContext` (`run_job`),
or through the real worker loop in this process (`run_worker`). Documents are committed through
Task 20's `commit_version`, so the keyword rows the rebuild rewrites are the ones ingestion
writes. Every thread is joined and every child tree stopped in `finally`.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from retrellysrag.engine.jobkinds import production_kinds
from retrellysrag.model.data import DocumentCommit
from retrellysrag.model.errors import make_error
from retrellysrag.model.ids import sha256_hex
from retrellysrag.model.timefmt import to_utc_text
from retrellysrag.storage import maintenance as maintenance_module
from retrellysrag.storage import rebuild as rebuild_module
from retrellysrag.storage import vecfile
from retrellysrag.storage import worker as worker_module
from retrellysrag.storage.artifacts import ArtifactRepo
from retrellysrag.storage.corpus import (
    LeaseLost,
    SqliteCorpusStore,
    set_lease_lost_handler,
    set_lease_verifier,
)
from retrellysrag.storage.embeddings import INDEXABLE_ARTIFACT_KINDS, SqliteVectorIndex
from retrellysrag.storage.jobs import (
    PRIORITY_BACKGROUND,
    JobRecord,
    LeaseToken,
    SqliteJobQueue,
    row_estimate,
)
from retrellysrag.storage.keyword import (
    REBUILD_STATE_KEY,
    SqliteKeywordIndex,
    rebuild_state,
    recorded_options,
)
from retrellysrag.storage.maintenance import Maintenance
from retrellysrag.storage.protocols import KeywordFields, VectorRow
from retrellysrag.storage.rebuild import (
    ORPHAN_BATCH,
    OrphanReport,
    collect_orphans_job,
    enqueue_collect_orphans,
    enqueue_history_unsearchable,
    enqueue_keyword_rebuild,
    rebuild_derived,
    rebuild_keyword_index_job,
    rebuild_vector_file_job,
)
from retrellysrag.storage.worker import JobContext, JobOutcome, JobStopped, run_worker
from tests.support import records
from tests.support.maint_fixtures import age, write_file
from tests.support.originals_fixtures import add_version
from tests.support.procs import read_line, stop, wait_for
from tests.support.procs import run_py as start_child
from tests.support.store_fixtures import make_registry, settings_for
from tests.tiers.test_indexing import make_artifact

BASE = 2**62
WEIGHTS = (1.0, 1.0, 1.0, 1.0, 1.0)
WAIT_S = 30.0  # generous: hosted runners have 2 or 3 cores
FP = records.FINGERPRINT
WORKER = {
    "data__worker__heartbeat_s": 1,
    "data__worker__lapse_s": 3,
    "data__worker__election_poll_s": 1,
}


# --- environment -----------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _accepting_verifier() -> Iterator[None]:
    set_lease_verifier(lambda token: True)
    set_lease_lost_handler(None)
    vecfile.CACHE.clear()
    yield
    vecfile.CACHE.clear()
    set_lease_verifier(None)
    set_lease_lost_handler(None)


def block_text(n: int) -> str:
    """Block `n`'s text: `w<n>` is unique, `common` and the substring `zqx` are in every block."""
    return f"w{n} common tok{n % 13} zqx{n}"


class KEnv:
    """One corpus with its write store and queue, and the token of generation 1."""

    def __init__(self, data_home: Path, corpus_id: str = "alpha", **overrides: object) -> None:
        self.data_home = data_home
        self.registry, self.cfg = make_registry(data_home, **overrides)
        self.record = self.registry.create_corpus(corpus_id)
        self.uid = self.record.corpus_uid
        self.store = SqliteCorpusStore.open(self.record, "write", self.cfg)
        self.queue = SqliteJobQueue(self.store, self.cfg)
        self.token = LeaseToken(self.uid, "holder", 1)
        self.set_fence(1)
        self.next_block = 0
        self.docs: list[DocumentCommit] = []
        self._ctx: object | None = None

    def set_fence(self, generation: int) -> None:
        with self.store.write(name="test.fence") as txn:
            txn.execute(
                "UPDATE corpus_meta SET value = ? WHERE key = 'lease_generation'",
                (str(generation),),
            )

    def set(self, key: str, value: object) -> None:
        self.cfg.write_user(key, value, actor="test")

    def ctx(self, **kw: object) -> records.CommitContext:
        kw.setdefault("dense", False)
        return records.commit_ctx(self.store, cfg=self.cfg, **kw)  # type: ignore[arg-type]

    def seed(
        self,
        n_docs: int,
        blocks: int,
        *,
        table_docs: int = 0,
        first_doc_blocks: int | None = None,
    ) -> list[DocumentCommit]:
        """`n_docs` documents of `blocks` blocks (the first of `first_doc_blocks`); the first
        `table_docs` of them also carry a table of blocks 0 and 1 with a `table_summary`."""
        ctx = self.ctx()
        made: list[DocumentCommit] = []
        for number in range(n_docs):
            count = blocks if number or first_doc_blocks is None else first_doc_blocks
            texts = [block_text(self.next_block + i) for i in range(count)]
            self.next_block += count
            d = records.doc(
                self.uid,
                f"file:d{len(self.docs)}",
                [(("H", f"s{len(self.docs)}"), t) for t in texts],
                tables=(0, 1) if number < table_docs else (),
                table_summary=f"summary{len(self.docs)} tablesum" if number < table_docs else None,
            )
            records.run_commit(self.store, ctx, d)
            self.docs.append(d)
            made.append(d)
        return made

    def rows(self, sql: str, params: Sequence[object] = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)

    def one(self, sql: str, params: Sequence[object] = ()) -> object:
        return self.rows(sql, params)[0][0]

    def meta(self, key: str) -> str | None:
        found = self.rows("SELECT value FROM corpus_meta WHERE key = ?", (key,))
        return None if not found else str(found[0][0])

    def indexed_ids(self) -> set[int]:
        """Indexed chunks plus valid indexable artifacts: the rows a keyword table should hold."""
        chunks = {int(r[0]) for r in self.rows("SELECT chunk_seq FROM chunks WHERE indexed = 1")}
        marks = ", ".join("?" for _ in INDEXABLE_ARTIFACT_KINDS)
        arts = {
            BASE + int(r[0])
            for r in self.rows(
                "SELECT artifact_seq FROM derived_artifacts WHERE status = 'valid'"
                f" AND kind IN ({marks})",
                INDEXABLE_ARTIFACT_KINDS,
            )
        }
        return chunks | arts

    def close(self) -> None:
        self.store.close()


@pytest.fixture
def make_env(data_home: Path) -> Iterator[Callable[..., KEnv]]:
    made: list[KEnv] = []

    def factory(corpus_id: str = "alpha", **overrides: object) -> KEnv:
        env = KEnv(data_home, corpus_id, **overrides)
        made.append(env)
        return env

    yield factory
    for env in made:
        env.close()


def refresh_rows(txn, env: KEnv, chunk_ids: list[str]) -> None:  # type: ignore[no-untyped-def]
    """Rewrite the chunks' keyword rows through the indexing entry point (a new prefix)."""
    from retrellysrag.tiers import AddedChunk, index_changes

    index_changes(txn, _indexing(env), [AddedChunk(c, None) for c in chunk_ids], [], [], [])


def _indexing(env: KEnv):  # type: ignore[no-untyped-def]
    from retrellysrag.tiers import IndexingContext

    return IndexingContext(
        keyword=SqliteKeywordIndex(),
        vectors=SqliteVectorIndex(env.store, env.cfg, env.record.path),
        lexical=True,
        dense=False,
        embed_fingerprint=None,
        eager=frozenset(),
    )


def burn(env: KEnv, n: int) -> None:
    """Use up `n` chunk seqs: rows inserted and deleted again (AUTOINCREMENT never reuses)."""
    with env.store.write(name="test.burn") as txn:
        seqs = [insert_chunk(txn, env, f"burn-{env.next_block}-{i}") for i in range(n)]
        marks = ", ".join("?" for _ in seqs)
        txn.execute(f"DELETE FROM chunks WHERE chunk_seq IN ({marks})", seqs)
        env.store.bump_epoch(txn, "document")


def rowids(store: SqliteCorpusStore, table: str = "chunk_fts") -> set[int]:
    with store.read() as txn:
        return {int(r[0]) for r in txn.query(f"SELECT id FROM {table}_docsize")}


def table_names(store: SqliteCorpusStore) -> set[str]:
    with store.read() as txn:
        return {str(r[0]) for r in txn.query("SELECT name FROM sqlite_master")}


def search(store: SqliteCorpusStore, expression: str, limit: int = 10_000) -> list[int]:
    with store.read() as txn:
        return [
            i for i, _ in SqliteKeywordIndex().search(txn, expression, weights=WEIGHTS, limit=limit)
        ]


def scored(store: SqliteCorpusStore, expression: str) -> list[tuple[int, float]]:
    with store.read() as txn:
        return SqliteKeywordIndex().search(txn, expression, weights=WEIGHTS, limit=50)


def matches(store: SqliteCorpusStore, expression: str, table: str = "chunk_fts") -> set[int]:
    with store.read() as txn:
        return {
            int(r[0])
            for r in txn.query(f"SELECT rowid FROM {table} WHERE {table} MATCH ?", (expression,))
        }


def job_of(env: KEnv, job_id: str) -> JobRecord:
    return env.queue.get(job_id)


@contextmanager
def spy_checkpoints(
    queue: SqliteJobQueue, after: Callable[[str], None] | None = None
) -> Iterator[list[str]]:
    """Record the unit keys `queue.checkpoint` commits, and call `after(key)` after each."""
    keys: list[str] = []
    real = queue.checkpoint
    own = queue.__dict__.get("checkpoint")  # an outer spy, restored afterwards

    def spy(lease, job_id, unit_key, progress, apply, **kw):  # type: ignore[no-untyped-def]
        real(lease, job_id, unit_key, progress, apply, **kw)
        keys.append(unit_key)
        if after is not None:
            after(unit_key)

    queue.checkpoint = spy  # type: ignore[method-assign]
    try:
        yield keys
    finally:
        if own is None:
            del queue.checkpoint
        else:
            queue.checkpoint = own  # type: ignore[method-assign]


def run_job(
    env: KEnv,
    handler: Callable[[JobContext], JobOutcome],
    kind: str,
    *,
    stop_after: int | None = None,
) -> JobOutcome | None:
    """Claim the next `kind` job and run `handler` on it. With `stop_after`, the job stops after
    that many checkpoints in this run and is requeued (None is returned)."""
    job = env.queue.claim_next(env.token, kinds=(kind,))
    assert job is not None
    stop = threading.Event()
    count = [0]

    def after(_key: str) -> None:
        count[0] += 1
        if stop_after is not None and count[0] >= stop_after:
            stop.set()

    ctx = JobContext(job, env.token, env.queue, env.store, stop_event=stop)
    with spy_checkpoints(env.queue, after):
        try:
            outcome = handler(ctx)
        except JobStopped:
            env.queue.requeue(env.token, job.job_id)
            return None
    env.queue.finish(
        env.token,
        job.job_id,
        outcome.state,
        result=outcome.result,
        report=outcome.report,
        error_code=outcome.error_code,
    )
    return outcome


def worker_run(
    env: KEnv,
    kinds: dict | None = None,
    *,
    idle_exit_s: float = 1.0,
    stop: threading.Event | None = None,
) -> None:
    run_worker(
        settings_for(env.data_home),
        kinds=production_kinds() if kinds is None else kinds,
        idle_exit_s=idle_exit_s,
        stop=stop,
    )


# --- STO-283: the keyword rebuild job ----------------------------------------------------------


def test_rebuild_keyword_index_job__STO_283(make_env: Callable[..., KEnv]) -> None:
    env = make_env(data__keyword__rebuild_batch_ids=1000)
    # Chunk seqs 1 to 3,500 with two gaps: 411 to 415, and 2,996 to 3,000 (the third range's
    # last ids have no chunk). The first three documents carry a table summary.
    docs = env.seed(4, 100, table_docs=3)
    docs += env.seed(1, 10)
    burn(env, 5)
    docs += env.seed(25, 100)
    docs += env.seed(1, 80)
    burn(env, 5)
    docs += env.seed(5, 100)
    with env.store.write(name="test.prefix") as txn:
        prefix_id = make_artifact(txn, "context_prefix", [docs[3].chunks[0].chunk_id], "pfx")
        refresh_rows(txn, env, [docs[3].chunks[0].chunk_id])
        env.store.bump_epoch(txn, "artifact")
    present = {int(r[0]) for r in env.rows("SELECT chunk_seq FROM chunks")}
    assert {411, 415, 2996, 3000}.isdisjoint(present) and max(present) == 3500
    assert len(present) == 3490
    wanted = env.indexed_ids()
    arts = sorted(i for i in wanted if i >= BASE)
    assert len(arts) == 3
    artifact_high = int(env.meta("artifact_seq_high") or 0)
    assert artifact_high == 4  # the three summaries and the prefix
    prefix_index = BASE + int(
        env.one("SELECT artifact_seq FROM derived_artifacts WHERE artifact_id = ?", (prefix_id,))
    )
    expressions = ["common", "w7", "tok3", "summary1", "w3499 OR w12", "zqx100"]
    before = {e: scored(env.store, e) for e in expressions}
    epoch_before = env.store.epoch()

    job_id = enqueue_keyword_rebuild(env.store, env.queue)
    assert job_id is not None
    reader = SqliteCorpusStore.open(env.record, "read", env.cfg)
    seen: list[tuple[str, dict, int, list]] = []

    def after(key: str) -> None:
        raw = env.meta(REBUILD_STATE_KEY)
        state = {} if raw is None else json.loads(raw)
        with reader.read() as txn:
            found = SqliteKeywordIndex().search(txn, "common", weights=WEIGHTS, limit=50)
        seen.append((key, state, env.store.epoch().epoch, found))

    try:
        with spy_checkpoints(env.queue, after):
            outcome = run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    finally:
        reader.close()
    assert outcome is not None and outcome.state == "succeeded"

    # The start, 4 chunk units, 1 artifact unit, then the swap.
    states = [s for _, s, _, _ in seen]
    assert len(seen) == 7
    covered = [s["covered_upto"] for s in states[:6]]
    assert covered == [0, 1000, 2000, 3000, 3500, BASE + artifact_high]
    for state in states[:6]:
        assert set(state) == {"chunk_seq_bound", "artifact_seq_bound", "options", "covered_upto"}
        assert set(state["options"]) == {"split_identifiers", "trigram", "lexical"}
        assert state["chunk_seq_bound"] == 3500
        assert state["artifact_seq_bound"] == artifact_high
        assert state["options"] == {"split_identifiers": True, "trigram": False, "lexical": True}
    # No unit raises the epoch; a search between units reads the old table.
    assert [e for _, _, e, _ in seen[:6]] == [epoch_before.epoch] * 6
    for _, _, _, found in seen[:6]:
        assert found == before["common"]
    # After the swap.
    assert states[6] == {}
    assert "chunk_fts_new" not in table_names(env.store)
    with env.store.read() as txn:
        assert SqliteKeywordIndex().count(txn) == len(wanted)
    assert rowids(env.store) == wanted
    assert prefix_index not in rowids(env.store)
    # The same results. Scores agree to 1e-3 relative, not exactly: replacing a row of the
    # contentless-delete `chunk_fts` (the prefix above) leaves FTS5's row-count average one row
    # high until a rebuild, which writes exact statistics (probe in the task report).
    for expression in expressions:
        after_ids = scored(env.store, expression)
        assert [i for i, _ in after_ids] == [i for i, _ in before[expression]]
        for (_, a), (_, b) in zip(after_ids, before[expression], strict=True):
            assert abs(a - b) <= 1e-3 * max(1.0, abs(b))
    epoch = env.store.epoch()
    assert epoch.epoch == epoch_before.epoch + 1 and epoch.last_reason == "index"
    assert json.loads(env.meta("keyword_options") or "{}") == {
        "split_identifiers": True,
        "trigram": False,
    }


def test_keyword_rebuild_trigram_off_drops_chunk_trgm__STO_283__STO_097(
    make_env: Callable[..., KEnv],
) -> None:
    env = make_env(data__keyword__trigram=True)
    env.seed(2, 5)
    enqueue_keyword_rebuild(env.store, env.queue)
    run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert "chunk_trgm" in table_names(env.store)
    assert rowids(env.store, "chunk_trgm") == {i for i in env.indexed_ids() if i < BASE}
    env.set("data.keyword.trigram", False)
    enqueue_keyword_rebuild(env.store, env.queue)
    run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    names = table_names(env.store)
    assert "chunk_trgm" not in names and "chunk_trgm_new" not in names
    assert json.loads(env.meta("keyword_options") or "{}")["trigram"] is False


def test_keyword_rebuild_swap_without_epoch_raise_is_refused__STO_283__STO_151(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    env.seed(1, 5)
    before = rowids(env.store)
    enqueue_keyword_rebuild(env.store, env.queue)
    real = rebuild_module._swap_tables

    def no_raise(txn, state):  # type: ignore[no-untyped-def]
        monkeypatch.setattr(env.store, "bump_epoch", lambda txn, reason: 0)
        real(txn, state)

    monkeypatch.setattr(rebuild_module, "_swap_tables", no_raise)
    with pytest.raises(RuntimeError):
        run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    monkeypatch.undo()
    names = table_names(env.store)
    assert "chunk_fts_new" in names and rowids(env.store) == before
    assert env.meta(REBUILD_STATE_KEY) is not None


def test_keyword_rebuild_batch_of_zero_counts_as_one__STO_283(
    make_env: Callable[..., KEnv],
) -> None:
    """Review R1-F8: the configuration accepts `data.keyword.rebuild_batch_ids = 0`; the job
    and its estimate treat it as 1 (one id per unit) instead of looping without progress."""
    env = make_env(data__keyword__rebuild_batch_ids=0)
    env.seed(1, 3)
    job_id = enqueue_keyword_rebuild(env.store, env.queue)
    assert job_id is not None
    assert job_of(env, job_id).estimate == row_estimate(3, 1)
    with spy_checkpoints(env.queue) as keys:
        outcome = run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert outcome is not None and outcome.state == "succeeded"
    assert keys == ["r0:start", "r0:1", "r0:2", "r0:3", "r0:swap"]
    assert rowids(env.store) == env.indexed_ids()


def test_keyword_rebuild_rows_round_trip__STO_283__STO_097(
    make_env: Callable[..., KEnv],
) -> None:
    """FB4-F2: every `keyword_rebuild` row the job writes, and the `keyword_options` row of its
    swap, read back through `rebuild_state` and `recorded_options` as the values written; R4-F8:
    the row's `trigram` and the existence of `chunk_trgm_new` agree after the first unit."""
    for split, trigram in ((True, False), (False, True), (True, True), (False, False)):
        env = make_env(
            f"rt{int(split)}{int(trigram)}",
            data__keyword__split_identifiers=split,
            data__keyword__trigram=trigram,
            data__keyword__rebuild_batch_ids=3,
        )
        env.seed(1, 7)
        enqueue_keyword_rebuild(env.store, env.queue)
        checked: list[str] = []

        def after(
            key: str,
            env: KEnv = env,
            split: bool = split,
            trigram: bool = trigram,
            checked: list[str] = checked,
        ) -> None:
            raw = env.meta(REBUILD_STATE_KEY)
            if raw is None:
                return
            with env.store.read() as txn:
                parsed = rebuild_state(txn)
            assert parsed is not None, raw
            value = json.loads(raw)
            assert parsed.chunk_seq_bound == value["chunk_seq_bound"]
            assert parsed.artifact_seq_bound == value["artifact_seq_bound"]
            assert parsed.covered_upto == value["covered_upto"]
            assert (parsed.options.split_identifiers, parsed.options.trigram) == (split, trigram)
            assert parsed.options.lexical is True
            for field in ("split_identifiers", "trigram", "lexical"):
                assert isinstance(value["options"][field], bool)
            assert ("chunk_trgm_new" in table_names(env.store)) is parsed.options.trigram
            checked.append(key)

        with spy_checkpoints(env.queue, after):
            run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
        assert len(checked) == 4  # the start and three ranges of 3 ids
        with env.store.read() as txn:
            options = recorded_options(txn)
        assert options is not None
        assert (options.split_identifiers, options.trigram) == (split, trigram)


@pytest.mark.process
def test_keyword_rebuild_resumes_after_kill__STO_283__STO_162(
    make_env: Callable[..., KEnv],
) -> None:
    env = make_env(data__keyword__rebuild_batch_ids=10, **WORKER)
    env.seed(5, 10)  # 50 chunks: the start and five ranges
    job_id = enqueue_keyword_rebuild(env.store, env.queue)
    assert job_id is not None
    child = start_child("rebuild_child", "kill-after", str(env.data_home), env.uid, "2")
    try:
        assert read_line(child) == "committed 2"
        before = {
            r[0]
            for r in env.rows("SELECT unit_key FROM job_checkpoints WHERE job_id = ?", (job_id,))
        }
        assert len(before) == 2
    finally:
        stop(child)
    applied: list[str] = []
    real = rebuild_module._unit_rows

    def spy(txn, state, first, last):  # type: ignore[no-untyped-def]
        applied.append(f"{first}-{last}")
        return real(txn, state, first, last)

    rebuild_module._unit_rows = spy  # type: ignore[assignment]
    try:
        worker_run(env, idle_exit_s=2)
    finally:
        rebuild_module._unit_rows = real  # type: ignore[assignment]
    record = job_of(env, job_id)
    assert record.state == "succeeded"
    assert "1-10" not in applied  # the first range committed before the kill
    assert applied == ["11-20", "21-30", "31-40", "41-50"]
    ids = [int(r[0]) for r in env.rows("SELECT rowid FROM chunk_fts")]
    assert len(ids) == len(set(ids)) and set(ids) == env.indexed_ids()


@pytest.mark.process
def test_rebuild_job_error_classes__STO_283__STO_288(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    env = make_env(**WORKER)
    env.seed(1, 5)
    real = rebuild_module._swap_tables

    def raising(code: str, times: int) -> Callable[..., None]:
        left = [times]

        def swap(txn, state):  # type: ignore[no-untyped-def]
            if left[0] > 0:
                left[0] -= 1
                raise make_error(code)
            real(txn, state)

        return swap

    # STO_DB_BUSY once: requeued for a later tick (Task 10), then succeeds.
    monkeypatch.setattr(rebuild_module, "_swap_tables", raising("STO_DB_BUSY", 1))
    busy = enqueue_keyword_rebuild(env.store, env.queue)
    assert busy is not None
    worker_run(env, idle_exit_s=3)
    record = job_of(env, busy)
    assert record.state == "succeeded" and record.crash_resumes == 0
    assert env.one("SELECT count(*) FROM dead_letters") == 0

    # STO_DISK_FULL: paused with the reason `disk`.
    monkeypatch.setattr(rebuild_module, "_swap_tables", raising("STO_DISK_FULL", 1))
    full = enqueue_keyword_rebuild(env.store, env.queue)
    assert full is not None
    worker_run(env)
    record = job_of(env, full)
    assert (record.state, record.pause_reason) == ("paused", "disk")
    with env.store.write(name="test.cancel") as txn:
        txn.execute("UPDATE jobs SET state = 'cancelled' WHERE job_id = ?", (full,))

    # STO_DB_CORRUPT: the corpus is halted; the job is left as it is (nothing written).
    monkeypatch.setattr(rebuild_module, "_swap_tables", raising("STO_DB_CORRUPT", 1))
    corrupt = enqueue_keyword_rebuild(env.store, env.queue)
    assert corrupt is not None
    caplog.set_level(logging.ERROR, logger="retrellysrag.storage.worker")
    worker_run(env)
    assert "corpus database corrupt" in caplog.text
    assert job_of(env, corrupt).state == "running"
    with env.store.write(name="test.cancel") as txn:
        txn.execute("UPDATE jobs SET state = 'cancelled' WHERE job_id = ?", (corrupt,))

    # A fence raised mid-job: the next checkpoint raises `LeaseLost`, the worker stops the job
    # and a new holder (a later generation) finishes it.
    monkeypatch.setattr(rebuild_module, "_swap_tables", real)
    env.set("data.keyword.rebuild_batch_ids", 2)
    fenced = enqueue_keyword_rebuild(env.store, env.queue)
    assert fenced is not None
    raised = [False]
    generations: list[int] = []
    real_checkpoint = SqliteJobQueue.checkpoint

    def spy(self, lease, *a, **k):  # type: ignore[no-untyped-def]
        generations.append(lease.generation)
        real_checkpoint(self, lease, *a, **k)
        if not raised[0]:
            # After the first unit commits, a later holder's fence (its acquire step 6).
            raised[0] = True
            other = sqlite3.connect(env.record.path / "corpus.db", timeout=30)
            try:
                other.execute(
                    "UPDATE corpus_meta SET value = CAST(value AS INTEGER) + 1"
                    " WHERE key = 'lease_generation'"
                )
                other.commit()
            finally:
                other.close()

    monkeypatch.setattr(SqliteJobQueue, "checkpoint", spy)
    worker_run(env, idle_exit_s=3)
    record = job_of(env, fenced)
    assert record.state == "succeeded" and raised[0]
    assert len(set(generations)) >= 2  # finished under a later generation
    assert rowids(env.store) == env.indexed_ids()


def test_lexical_change_during_rebuild_restarts_it__STO_283(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from retrellysrag.storage.settings import LEXICAL_SWITCH_KEY, CorpusSettings
    from tests.config.test_corpus_layer import REG

    env = make_env(data__keyword__rebuild_batch_ids=5)
    env.seed(2, 10)  # 20 chunks: the start and four ranges
    job_id = enqueue_keyword_rebuild(env.store, env.queue)
    assert job_id is not None
    assert run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index", stop_after=2) is None
    assert env.meta(REBUILD_STATE_KEY) is not None

    # A settings write from a store holding no lease discards the rebuild (Task 6).
    other = SqliteCorpusStore.open(env.record, "write", env.cfg)
    try:
        with other.write(name="test.settings") as txn:
            CorpusSettings(other, registry=REG).set(txn, LEXICAL_SWITCH_KEY, "false")
    finally:
        other.close()
    assert env.meta(REBUILD_STATE_KEY) is None
    done_before = {
        r[0] for r in env.rows("SELECT unit_key FROM job_checkpoints WHERE job_id = ?", (job_id,))
    }
    assert len(done_before) == 2

    gone_at_restart: list[bool] = []

    def after(_key: str) -> None:
        if not gone_at_restart:
            left = {
                r[0]
                for r in env.rows(
                    "SELECT unit_key FROM job_checkpoints WHERE job_id = ?", (job_id,)
                )
            }
            gone_at_restart.append(not (left & done_before))

    with spy_checkpoints(env.queue, after):
        outcome = run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert outcome is not None and outcome.state == "succeeded"
    assert gone_at_restart == [True]
    assert rowids(env.store) == set()  # `index.lexical` is now false: no rows

    # Back to true during another rebuild: every indexed chunk.
    enqueue_keyword_rebuild(env.store, env.queue)
    assert run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index", stop_after=2) is None
    with env.store.write(name="test.settings") as txn:
        CorpusSettings(env.store, registry=REG).set(txn, LEXICAL_SWITCH_KEY, "true")
    run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert rowids(env.store) == env.indexed_ids()

    # A migration writing `keyword_rebuild_pending` while a rebuild is stopped: the same.
    enqueue_keyword_rebuild(env.store, env.queue)
    assert run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index", stop_after=2) is None
    env.store.close()
    scripts = migrations_with_rebuild(tmp_path)
    use_scripts(monkeypatch, scripts)
    env.store = SqliteCorpusStore.open(env.record, "write", env.cfg)
    env.queue = SqliteJobQueue(env.store, env.cfg)
    assert env.meta("keyword_rebuild_pending") == "3"
    assert env.meta(REBUILD_STATE_KEY) is None
    run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert env.meta("keyword_rebuild_pending") is None
    assert rowids(env.store) == env.indexed_ids()


def migrations_with_rebuild(base: Path) -> Path:
    """The shipped corpus scripts plus `0003_fts.sql`, which drops and recreates `chunk_fts`
    empty and declares `-- rebuilds: chunk_fts` (STO-255)."""
    from retrellysrag.storage import migrate

    package = Path(migrate.__file__).resolve().parent / "migrations" / "corpus"
    target = base / "corpus-scripts-0003"
    target.mkdir(parents=True, exist_ok=True)
    for script in sorted(package.glob("*.sql")):
        (target / script.name).write_bytes(script.read_bytes())
    (target / "0003_fts.sql").write_text(
        "-- additive: false\n-- rebuilds: chunk_fts\n"
        "DROP TABLE chunk_fts;\n" + rebuild_module.FTS_DDL.format(name="chunk_fts") + ";\n",
        encoding="utf-8",
    )
    return target


def use_scripts(monkeypatch: pytest.MonkeyPatch, scripts: Path) -> None:
    """Every `Migrator("corpus")` of this process reads `scripts` from now on."""
    from retrellysrag.storage import migrate

    real = migrate._default_dir
    monkeypatch.setattr(
        migrate, "_default_dir", lambda kind: scripts if kind == "corpus" else real(kind)
    )


def test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    from retrellysrag.ingest import remove_source

    env = make_env(data__keyword__rebuild_batch_ids=1000, data__keyword__trigram=True, **WORKER)
    # 26 documents: the first of 50 blocks, then 100 each: 2,550 chunks; document 10 holds seqs
    # 951 to 1,050, across the first range's end. Document 0 carries a table summary.
    docs = env.seed(26, 100, first_doc_blocks=50, table_docs=1)
    with env.store.write(name="test.prefix") as txn:
        old_prefix = make_artifact(
            txn, "context_prefix", [docs[2].chunks[3].chunk_id], "oldprefixword"
        )
        env.store.bump_epoch(txn, "artifact")
    # Record trigram once (the setup's own rebuild), then rebuild again for the test.
    enqueue_keyword_rebuild(env.store, env.queue)
    run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert json.loads(env.meta("keyword_options") or "{}")["trigram"] is True
    # An artifact made stale now, valid again between units (its index id lies between the
    # first range and the artifact bound: left to the artifact unit).
    with env.store.write(name="test.stale") as txn:
        late_id = make_artifact(txn, "table_summary", [docs[4].chunks[0].chunk_id], "lateword")
        ArtifactRepo(txn).set_status(late_id, "stale", reason="test", at=records.NOW)
        env.store.bump_epoch(txn, "artifact")
    seq = {c.chunk_id: s for d in docs for c, s in zip(d.chunks, seqs(env, d), strict=True)}

    job_id = enqueue_keyword_rebuild(env.store, env.queue)
    assert job_id is not None
    bounds: list[dict] = []

    def after(_key: str) -> None:
        raw = env.meta(REBUILD_STATE_KEY)
        if raw is not None:
            bounds.append(json.loads(raw))

    with spy_checkpoints(env.queue, after):
        assert (
            run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index", stop_after=2) is None
        )
    assert bounds[-1]["covered_upto"] == 1000
    ctx = env.ctx()

    # A supersession of document 3 (seqs 151 to 250, covered) drops block 5; of document 20
    # (uncovered) drops block 6 and adds a block above the start bound.
    covered_lost = seq[docs[3].chunks[5].chunk_id]
    uncovered_lost = seq[docs[20].chunks[6].chunk_id]
    assert covered_lost <= 1000 < uncovered_lost <= 2550
    for number, cut, extra in ((3, 5, None), (20, 6, "brandnewword zqxnew")):
        old = docs[number]
        blocks = [(("H", f"s{number}"), c.text) for i, c in enumerate(old.chunks) if i != cut]
        if extra is not None:
            blocks.append((("H", f"s{number}"), extra))
        records.run_commit(
            env.store, ctx, records.doc(env.uid, old.source.canonical_uri, blocks, content=b"v2")
        )
    new_seq = int(env.one("SELECT chunk_seq FROM chunks WHERE text = 'brandnewword zqxnew'"))
    assert new_seq > 2550
    # Document 10 spans both sides of `covered_upto`: removed.
    spanning = [seq[c.chunk_id] for c in docs[10].chunks]
    assert min(spanning) <= 1000 < max(spanning)
    with env.store.write(name="test.remove", exempt="propagation") as txn:
        remove_source(txn, ctx, docs[10].source.source_id, by_user=True)
    # A covered chunk gets a new valid context prefix: its row changes (live and new tables).
    # The holder's new prefix tombstones the one it replaces in the same transaction
    # (DAT-165, TIR-125), so one prefix stays valid.
    changed = docs[2].chunks[3].chunk_id
    with env.store.write(name="test.prefix2") as txn:
        make_artifact(txn, "context_prefix", [changed], "newprefixword", item_key="2")
        ArtifactRepo(txn).set_status(old_prefix, "tombstoned", at=records.NOW, reason="replaced")
        from retrellysrag.tiers import AddedChunk, index_changes

        index_changes(txn, ctx.indexing, [AddedChunk(changed, None)], [], [], [])
        env.store.bump_epoch(txn, "artifact")
    # The stale artifact becomes valid through `set_status` and a direct `KeywordIndex.add`.
    with env.store.write(name="test.valid") as txn:
        repo = ArtifactRepo(txn)
        repo.set_status(late_id, "valid", reason=None, at=records.NOW)
        SqliteKeywordIndex().add(
            txn, repo.index_id(late_id), KeywordFields("H > s4", "", "", "lateword")
        )
        env.store.bump_epoch(txn, "artifact")
    # And one created now, above the artifact bound: dual-written.
    with env.store.write(name="test.newart") as txn:
        fresh_id = make_artifact(txn, "table_summary", [docs[5].chunks[0].chunk_id], "freshword")
        repo = ArtifactRepo(txn)
        SqliteKeywordIndex().add(
            txn, repo.index_id(fresh_id), KeywordFields("H > s5", "", "", "freshword")
        )
        env.store.bump_epoch(txn, "artifact")

    with spy_checkpoints(env.queue, after):
        outcome = run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert outcome is not None and outcome.state == "succeeded"
    assert env.meta(REBUILD_STATE_KEY) is None
    rising = [b["covered_upto"] for b in bounds]
    assert rising == sorted(rising) and len(set(rising)) == len(rising)
    assert {(b["chunk_seq_bound"], b["artifact_seq_bound"]) for b in bounds} == {
        (bounds[0]["chunk_seq_bound"], bounds[0]["artifact_seq_bound"])
    }
    wanted = env.indexed_ids()
    assert rowids(env.store) == wanted
    chunk_ids = {i for i in wanted if i < BASE}
    assert rowids(env.store, "chunk_trgm") == chunk_ids
    prefixes = {
        BASE + int(r[0])
        for r in env.rows(
            "SELECT artifact_seq FROM derived_artifacts WHERE kind = 'context_prefix'"
        )
    }
    assert not prefixes & rowids(env.store)
    assert {covered_lost, uncovered_lost, *spanning}.isdisjoint(rowids(env.store))
    assert new_seq in rowids(env.store)
    changed_seq = seq[changed]
    assert changed_seq in matches(env.store, "prefix : newprefixword")
    assert changed_seq not in matches(env.store, "prefix : oldprefixword")
    with env.store.read() as txn:
        found = set(SqliteKeywordIndex().trigram_search(txn, "zqx", limit=100_000))
        assert SqliteKeywordIndex().trigram_search(txn, "zqxnew", limit=10) == [new_seq]
    assert found == chunk_ids
    with env.store.read() as txn:
        repo = ArtifactRepo(txn)
        late_fresh = {repo.index_id(late_id), repo.index_id(fresh_id)}
    assert late_fresh <= rowids(env.store)


def seqs(env: KEnv, d: DocumentCommit) -> list[int]:
    found = records.seqs_of(env.store, [c.chunk_id for c in d.chunks])
    return [found[c.chunk_id] for c in d.chunks]


def test_keyword_rebuild_unit_reads_inside_its_transaction__STO_283(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(data__keyword__rebuild_batch_ids=10, data__keyword__trigram=True)
    docs = env.seed(2, 10)  # 20 chunks: ranges 1-10 and 11-20
    target = docs[0].chunks[4]  # seq 5, in the first range
    assert records.seqs_of(env.store, [target.chunk_id]) == {target.chunk_id: 5}
    job_id = enqueue_keyword_rebuild(env.store, env.queue)
    assert job_id is not None

    statements: list[str] = []
    committed = threading.Event()
    errors: list[BaseException] = []
    seen: dict[str, object] = {}

    def commit_other() -> None:
        store = SqliteCorpusStore.open(env.record, "write", env.cfg)
        try:
            ctx = records.commit_ctx(store, cfg=env.cfg, dense=False)
            blocks = [
                (("H", "s0"), c.text) for c in docs[0].chunks if c.chunk_id != target.chunk_id
            ]
            d = records.doc(env.uid, docs[0].source.canonical_uri, blocks, content=b"v2")
            records.run_commit(store, ctx, d)
            committed.set()
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)
        finally:
            store.close()

    other = threading.Thread(target=commit_other)

    def after_read(txn) -> None:  # type: ignore[no-untyped-def]
        # Inside the first range's unit, after its read and before its writes.
        if seen:
            return
        seen["conn"] = txn._conn  # noqa: SLF001
        seen["inside"] = txn._conn.in_transaction  # noqa: SLF001
        statements.append("<after-read>")
        other.start()
        time.sleep(2.0)  # the commit waits on this unit's write transaction (single writer)
        seen["blocked"] = other.is_alive() and not committed.is_set()

    monkeypatch.setattr(rebuild_module, "_after_unit_read", after_read)
    conn = env.store._connection()  # noqa: SLF001
    conn.set_trace_callback(statements.append)
    try:
        outcome = run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index", stop_after=2)
    finally:
        conn.set_trace_callback(None)
        if other.ident is not None:
            other.join(WAIT_S)
    assert outcome is None  # stopped after the start and the first range
    assert not errors, errors
    assert seen["blocked"] is True and committed.is_set()
    assert seen["conn"] is conn and seen["inside"] is True
    # One `BEGIN IMMEDIATE` holds the unit's read, its writes and its `covered_upto` raise.
    mark = statements.index("<after-read>")
    begin = max(i for i, s in enumerate(statements[:mark]) if s.startswith("BEGIN"))
    end = mark + next(i for i, s in enumerate(statements[mark:]) if s in ("COMMIT", "ROLLBACK"))
    assert statements[begin] == "BEGIN IMMEDIATE" and statements[end] == "COMMIT"
    window = statements[begin:end]
    assert any("chunks" in s and "SELECT" in s.upper() for s in window[: mark - begin])
    assert any("chunk_fts_new" in s for s in window[mark - begin :])
    assert any(REBUILD_STATE_KEY in s or "corpus_meta" in s for s in window[mark - begin :])
    # The commit that waited saw the raised `covered_upto` and removed seq 5 from the new tables.
    assert 5 not in rowids(env.store, "chunk_fts_new")
    run_job(env, rebuild_keyword_index_job, "rebuild_keyword_index")
    assert 5 not in rowids(env.store)
    assert 5 not in rowids(env.store, "chunk_trgm")
    assert rowids(env.store) == env.indexed_ids()


# --- STO-282, STO-283: the enqueue helpers (TIR-028) -------------------------------------------


def test_enqueue_helpers_classes__STO_282__STO_283(make_env: Callable[..., KEnv]) -> None:
    env = make_env(
        data__keyword__rebuild_batch_ids=7,
    )
    docs = env.seed(3, 10, table_docs=2)
    with env.store.write(name="test.prefix") as txn:
        make_artifact(txn, "context_prefix", [docs[2].chunks[0].chunk_id], "pfx")
        env.store.bump_epoch(txn, "artifact")
    # A superseded searchable version (history on) and orphaned embeddings.
    ctx = env.ctx(history=True)
    old = docs[1]
    records.run_commit(
        env.store,
        ctx,
        records.doc(
            env.uid,
            old.source.canonical_uri,
            [(("H", "s1"), c.text) for c in old.chunks[:8]],
            content=b"v2",
        ),
    )
    vectors = SqliteVectorIndex(env.store, env.cfg, env.record.path)
    with env.store.write(name="test.vectors") as txn:
        vectors.add(
            txn,
            FP,
            [
                VectorRow(i, records.vector(i), sha256_hex(str(i).encode()), False)
                for i in (1, 2, 3)
            ],
        )
        vectors.orphan(txn, [1, 2])
        env.store.bump_epoch(txn, "embeddings")
    with env.store.write(name="test.unplaced") as txn:
        insert_chunk(txn, env, "unplaced-1")
        env.store.bump_epoch(txn, "document")
    indexed = int(env.one("SELECT count(*) FROM chunks WHERE indexed = 1"))
    arts = int(
        env.one(
            "SELECT count(*) FROM derived_artifacts WHERE status = 'valid'"
            " AND kind IN ('table_summary', 'figure_description')"
        )
    )
    assert arts == 2
    orphans = int(env.one("SELECT count(*) FROM embeddings WHERE orphaned_at IS NOT NULL"))
    unplaced = int(
        env.one(
            "SELECT count(*) FROM chunks c WHERE NOT EXISTS (SELECT 1 FROM chunk_placements p"
            " JOIN source_versions v ON v.source_version_id = p.source_version_id"
            " WHERE p.chunk_seq = c.chunk_seq AND v.status <> 'expired')"
        )
    )
    sources = int(
        env.one(
            "SELECT count(DISTINCT source_id) FROM source_versions"
            " WHERE status = 'superseded' AND searchable = 1"
        )
    )
    assert (orphans, unplaced, sources) == (2, 1, 1)
    cases = (
        (enqueue_keyword_rebuild, "rebuild_keyword_index", row_estimate(indexed + arts, 7)),
        (
            enqueue_collect_orphans,
            "collect_orphans",
            row_estimate(orphans + unplaced, ORPHAN_BATCH),
        ),
        (enqueue_history_unsearchable, "history_unsearchable", row_estimate(sources, 1)),
    )
    for helper, kind, estimate in cases:
        job_id = helper(env.store, env.queue)
        assert job_id is not None
        record = job_of(env, job_id)
        assert (record.kind, record.cost_class, record.priority) == (
            kind,
            "free",
            PRIORITY_BACKGROUND,
        )
        assert record.priority == -10
        assert record.estimate == estimate
        assert helper(env.store, env.queue) is None
        assert int(env.one("SELECT count(*) FROM jobs WHERE kind = ?", (kind,))) == 1


def insert_chunk(txn, env: KEnv, name: str, *, indexed: bool = False) -> int:  # type: ignore[no-untyped-def]
    """A chunk of the first source with no placement at all."""
    source = txn.query("SELECT source_id FROM sources ORDER BY source_id LIMIT 1")[0][0]
    return int(
        txn.query(
            "INSERT INTO chunks (chunk_id, source_id, text, text_sha256, heading_path,"
            " occurrence, block_type, chunker_name, chunker_version, indexed)"
            " VALUES (?, ?, ?, ?, '[]', 0, 'paragraph', 'fixture', '1', ?) RETURNING chunk_seq",
            (f"ch_{name}", source, name, sha256_hex(name.encode()), int(indexed)),
        )[0][0]
    )


# --- STO-279, STO-280, STO-281: collection and the checks --------------------------------------


def test_collect_tmp_skips_vector_tmp_files__STO_279(make_env: Callable[..., KEnv]) -> None:
    env = make_env()
    root = env.record.path
    vec_tmp = write_file(root / "vectors" / f"{FP}.2.vec.1-0a1b2c3d.tmp", 10, hours_old=48)
    purge = write_file(root / "tmp" / f"purge-{'a' * 64}-0190a000-0000.tmp", 20, hours_old=48)
    odd_purge = write_file(root / "tmp" / "purge-not-a-moved-object.tmp", 30, hours_old=48)
    plain_vec = write_file(root / "vectors" / "x.tmp", 40, hours_old=48)
    plain_tmp = write_file(root / "tmp" / "upload-1.tmp", 50, hours_old=48)
    maint = Maintenance(env.registry, env.cfg)
    report = maint.collect_tmp(apply=True)
    assert vec_tmp.exists() and purge.exists() and odd_purge.exists()
    assert not plain_vec.exists() and not plain_tmp.exists()
    assert report.files == 2 and report.bytes == 90
    assert all("purge-" not in p and ".vec." not in p for p in report.paths)


def test_check_data_home_reports_moved_objects_apart__STO_280(
    make_env: Callable[..., KEnv],
) -> None:
    env = make_env()
    digest = "b" * 64
    moved = write_file(env.record.path / "tmp" / f"purge-{digest}-0190a000-0001.tmp", 33)
    age(moved, 2)
    odd = write_file(env.record.path / "tmp" / "purge-copy (1).tmp", 3)
    leftover = write_file(env.data_home / "backups" / "registry.db.v1.bak.tmp", 5)
    report = Maintenance(env.registry, env.cfg).check_data_home()
    found = {f.name: f for f in report.findings}
    assert any("registry.db.v1.bak.tmp" in e for e in found["leftover_tmp"].examples)
    assert all("purge-" not in e for e in found["leftover_tmp"].examples)
    pending = found["moved_original_pending"]
    assert pending.count == 1
    (example,) = pending.examples
    assert digest in example and "33" in example
    assert "age_s=" in example
    seconds = float(example.split("age_s=")[1].split()[0])
    assert 2 * 3600 - 120 <= seconds <= 2 * 3600 + 120
    assert found["malformed_moved_original"].count == 1
    assert moved.exists() and odd.exists() and leftover.exists()


def _vector_file_with_stale_ids(env: KEnv, monkeypatch: pytest.MonkeyPatch) -> SqliteVectorIndex:
    """A space whose file holds ids 1 to 6, of which 2 and 3 are orphaned in SQLite since."""
    for name in ("os_lock_held", "file_writes_allowed", "run_due_os_lock_hooks"):
        monkeypatch.setattr(vecfile, name, lambda token: True)
    index = SqliteVectorIndex(env.store, env.cfg, env.record.path)
    with env.store.write(name="test.space") as txn:
        index.ensure_space(txn, FP, records.DIM, records.FINGERPRINT_JSON)
        env.store.bump_epoch(txn, "space")
    with env.store.write(name="test.vectors") as txn:
        index.add(
            txn,
            FP,
            [
                VectorRow(i, records.vector(i), sha256_hex(str(i).encode()), False)
                for i in range(1, 7)
            ],
        )
        env.store.bump_epoch(txn, "embeddings")
    index.rebuild(env.token, FP)
    with env.store.write(name="test.orphan") as txn:
        index.orphan(txn, [2, 3])
        env.store.bump_epoch(txn, "embeddings")
    monkeypatch.undo()
    return index


def _set_holds_os_lock(env: KEnv, value: int) -> None:
    conn = sqlite3.connect(env.data_home / "registry.db", timeout=30)
    try:
        conn.execute(
            "INSERT INTO worker_leases (corpus_uid, holder_id, generation, heartbeat_at,"
            " holds_os_lock) VALUES (?, 'holder', 1, ?, ?) ON CONFLICT (corpus_uid) DO UPDATE"
            " SET holds_os_lock = excluded.holds_os_lock",
            (env.uid, to_utc_text(_dt(time.time())), value),
        )
        conn.commit()
    finally:
        conn.close()


def test_check_corpus_reports_moved_objects_and_awaiting_lock__STO_281(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env()
    digest = "c" * 64
    write_file(env.record.path / "tmp" / f"purge-{digest}-0190a000-0002.tmp", 44)
    write_file(env.record.path / "tmp" / "purge-something-else.tmp", 4)
    _vector_file_with_stale_ids(env, monkeypatch)
    maint = Maintenance(env.registry, env.cfg)

    _set_holds_os_lock(env, 0)
    report = maint.check_corpus(env.uid, "full")
    found = {f.name: f for f in report.findings}
    pending = found["moved_original_pending"]
    assert pending.count == 1 and digest in pending.examples[0] and "44" in pending.examples[0]
    assert "age_s=" in pending.examples[0]
    assert found["malformed_moved_original"].count == 1
    awaiting = found["stale_ids_awaiting_lock"]
    assert awaiting.count == 2 and "vector_file_stale_ids" not in found
    assert "stale_ids_awaiting_lock" in maintenance_module.INFO_FINDINGS

    _set_holds_os_lock(env, 1)
    found = {f.name: f for f in maint.check_corpus(env.uid, "full").findings}
    assert found["vector_file_stale_ids"].count == 2
    assert "stale_ids_awaiting_lock" not in found


# --- STO-282: orphan collection ------------------------------------------------------------------


@dataclass
class Seeded:
    below: Path
    current: Path
    above: Path
    unreferenced: Path
    put_back: Path
    tmp_old: Path
    old_orphans: int
    young: int
    unplaced: int


def _seed_orphans(env: KEnv) -> Seeded:
    vec = env.record.path / "vectors"
    index = SqliteVectorIndex(env.store, env.cfg, env.record.path)
    with env.store.write(name="test.space") as txn:
        index.ensure_space(txn, FP, records.DIM, records.FINGERPRINT_JSON)
        txn.execute(
            "UPDATE embedding_spaces SET file_name = ?, file_generation = 2"
            " WHERE model_fingerprint = ?",
            (vecfile.vec_file_name(FP, 2), FP),
        )
        env.store.bump_epoch(txn, "space")
    below = write_file(vec / vecfile.vec_file_name(FP, 1), 1000)
    current = write_file(vec / vecfile.vec_file_name(FP, 2), 2000)
    above = write_file(vec / vecfile.vec_file_name(FP, 3), 3000)
    # An originals object nothing references, and one put back at its path whose only version
    # was purged meanwhile (review FB9-N1): neither has an `originals` row.
    data = b"unreferenced object"
    digest = sha256_hex(data)
    unreferenced = write_file(env.record.path / "originals" / digest[:2] / digest, 0)
    unreferenced.write_bytes(data)
    back = b"put back with no row"
    back_digest = sha256_hex(back)
    put_back = env.record.path / "originals" / back_digest[:2] / back_digest
    put_back.parent.mkdir(parents=True, exist_ok=True)
    put_back.write_bytes(back)
    with env.store.write(name="test.version") as txn:
        _, svid = add_version(txn, env.uid, "file:purged", back_digest, len(back))
        txn.execute(
            "UPDATE source_versions SET original_state = 'purged' WHERE source_version_id = ?",
            (svid,),
        )
        env.store.bump_epoch(txn, "document")
    # Orphans: 2,000 rows orphaned two days ago, one an hour ago; a chunk with no placement.
    now = time.time()
    old = to_utc_text(_dt(now - 48 * 3600))
    young_at = to_utc_text(_dt(now - 3600))
    with env.store.write(name="test.embed") as txn:
        index.add(
            txn,
            FP,
            [
                VectorRow(i, records.vector(i), sha256_hex(str(i).encode()), False)
                for i in range(1, 2002)
            ],
        )
        txn.execute("UPDATE embeddings SET orphaned_at = ? WHERE chunk_seq <= 2000", (old,))
        txn.execute("UPDATE embeddings SET orphaned_at = ? WHERE chunk_seq = 2001", (young_at,))
        env.store.bump_epoch(txn, "embeddings")
    with env.store.write(name="test.unplaced") as txn:
        insert_chunk(txn, env, "orphan-chunk")
        env.store.bump_epoch(txn, "document")
    tmp_old = write_file(env.record.path / "tmp" / "upload-old.tmp", 77, hours_old=30)
    return Seeded(below, current, above, unreferenced, put_back, tmp_old, 2000, 1, 1)


def _dt(stamp: float):  # type: ignore[no-untyped-def]
    from datetime import UTC, datetime

    return datetime.fromtimestamp(stamp, UTC)


def _untouchable(env: KEnv) -> tuple[int, int, int]:
    return (
        int(env.one("SELECT count(*) FROM ledger_events")),
        int(env.one("SELECT count(*) FROM origin_records")),
        int(env.one("SELECT count(*) FROM extracted_texts")),
    )


def test_collect_orphans__STO_282__STO_103(make_env: Callable[..., KEnv]) -> None:
    env = make_env()
    env.seed(1, 3)  # documents: ledger events, origin records and extracted texts exist
    seeded = _seed_orphans(env)
    untouched = _untouchable(env)
    assert all(untouched)
    maint = Maintenance(env.registry, env.cfg)
    epoch = env.store.epoch().epoch

    dry = maint.collect_orphans(env.uid, lease=env.token)
    assert isinstance(dry, OrphanReport) and dry.applied is False
    assert dry.counts["vector_files"] == 1
    assert dry.counts["originals"] == 2
    assert dry.counts["embeddings"] == seeded.old_orphans
    assert dry.counts["chunks"] == seeded.unplaced
    assert dry.counts["tmp"] == 1
    assert dry.bytes_by_category["vector_files"] == 1000
    for path in (seeded.below, seeded.unreferenced, seeded.put_back, seeded.tmp_old):
        assert path.exists()
    assert env.store.epoch().epoch == epoch
    assert int(env.one("SELECT count(*) FROM embeddings")) == 2001

    report = maint.collect_orphans(env.uid, lease=env.token, apply=True)
    assert report.applied is True and report.kept == ()
    assert set(report.bytes_by_category) == {
        "tmp",
        "vector_files",
        "originals",
        "embeddings",
        "chunks",
        "vacuum",
    }
    assert not seeded.below.exists() and seeded.current.exists() and seeded.above.exists()
    assert not seeded.unreferenced.exists() and not seeded.put_back.exists()
    assert not seeded.tmp_old.exists()
    assert int(env.one("SELECT count(*) FROM embeddings")) == 1  # the young orphan
    assert int(env.one("SELECT count(*) FROM chunks WHERE text = 'orphan-chunk'")) == 0
    state = env.store.epoch()
    assert state.epoch > epoch and state.last_reason == "orphans"
    assert report.bytes_by_category["vacuum"] > 0
    assert int(env.one("PRAGMA freelist_count")) == 0
    assert report.bytes_by_category["originals"] == len(b"unreferenced object") + len(
        b"put back with no row"
    )

    env.set("data.vectors.reuse_grace_hours", 0)
    maint.collect_orphans(env.uid, lease=env.token, apply=True)
    assert int(env.one("SELECT count(*) FROM embeddings")) == 0
    assert _untouchable(env) == untouched


def test_collect_orphans_needs_the_fence__STO_282(make_env: Callable[..., KEnv]) -> None:
    env = make_env()
    _seed_orphans(env)
    with pytest.raises(LeaseLost):
        Maintenance(env.registry, env.cfg).collect_orphans(
            env.uid, lease=LeaseToken(env.uid, "old", 0), apply=True
        )
    assert int(env.one("SELECT count(*) FROM embeddings")) == 2001


def test_collect_orphans_keeps_a_locked_original__STO_282__STO_140(
    make_env: Callable[..., KEnv],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The object is first moved aside (review R10-N4): a sharing error meets that move.
    from retrellysrag.storage import durable as durable_module

    env = make_env()
    seeded = _seed_orphans(env)
    sleeps: list[float] = []
    monkeypatch.setattr(durable_module, "_sleep", sleeps.append)
    tries = [0]
    handle = None
    real = os.replace
    if os.name == "nt":
        handle = open(seeded.unreferenced, "rb")  # noqa: SIM115 - a real sharing error

        def counting(src: object, dst: object) -> None:
            if Path(src) == seeded.unreferenced:  # type: ignore[arg-type]
                tries[0] += 1
            real(src, dst)  # type: ignore[arg-type]

        monkeypatch.setattr(os, "replace", counting)
    else:

        def sharing(src: object, dst: object) -> None:
            if Path(src) == seeded.unreferenced:  # type: ignore[arg-type]
                tries[0] += 1
                exc = PermissionError(errno.EACCES, "used by another process")
                exc.winerror = 32  # type: ignore[attr-defined]
                raise exc
            real(src, dst)  # type: ignore[arg-type]

        monkeypatch.setattr(os, "replace", sharing)
    caplog.set_level(logging.WARNING, logger="retrellysrag.storage.maintenance")
    try:
        report = Maintenance(env.registry, env.cfg).collect_orphans(
            env.uid, lease=env.token, apply=True
        )
    finally:
        if handle is not None:
            handle.close()
    digest = seeded.unreferenced.name
    assert tries[0] == 6  # one try and 5 retries (STO-140)
    assert len(sleeps) == 5 and all(0.05 <= s <= 0.2 for s in sleeps)
    assert report.kept == (f"originals/{digest[:2]}/{digest}",)
    warnings = [
        r for r in caplog.records if r.levelno == logging.WARNING and digest in r.getMessage()
    ]
    assert len(warnings) == 1
    assert seeded.unreferenced.exists() and not seeded.put_back.exists()
    assert not seeded.below.exists() and not seeded.tmp_old.exists()
    assert int(env.one("SELECT count(*) FROM embeddings")) == 1
    monkeypatch.setattr(os, "replace", real)
    again = Maintenance(env.registry, env.cfg).collect_orphans(env.uid, lease=env.token, apply=True)
    assert again.kept == () and not seeded.unreferenced.exists()


class WriteLockProbe:
    """Records, at each file operation on an originals object of `digests` (its path or a
    moved copy of it) and at each retry sleep, whether the corpus write lock was held: a
    second connection tries `BEGIN IMMEDIATE` without waiting (STO-051, review R10-N4)."""

    def __init__(self, env: KEnv, monkeypatch: pytest.MonkeyPatch, digests: set[str]) -> None:
        self.digests = digests
        self.events: list[tuple[str, bool]] = []
        self.failures = {d: 2 for d in digests}  # two sharing errors each, then success
        self._probe = sqlite3.connect(env.record.path / "corpus.db", timeout=0)
        self._probe.isolation_level = None
        from retrellysrag.storage import durable as durable_module
        from retrellysrag.storage import originals as originals_module

        for name in ("unlink", "remove", "replace", "rename", "link"):
            monkeypatch.setattr(os, name, self._wrap(name, getattr(os, name)))
        monkeypatch.setattr(
            maintenance_module,
            "_unlink_real",
            self._wrap("unlink", maintenance_module._unlink_real),
        )
        for module in (maintenance_module, originals_module, durable_module):
            if hasattr(module, "_sleep"):
                monkeypatch.setattr(module, "_sleep", self._sleep)

    def locked(self) -> bool:
        try:
            self._probe.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return True
        self._probe.execute("ROLLBACK")
        return False

    def _mine(self, path: object) -> str | None:
        name = os.fspath(path) if isinstance(path, (str, os.PathLike)) else ""
        base = os.path.basename(name)
        return next((d for d in self.digests if d in base), None)

    def _wrap(self, name: str, real: Callable[..., object]) -> Callable[..., object]:
        def spy(src: object, *args: object, **kwargs: object) -> object:
            digest = self._mine(src)
            if digest is not None:
                self.events.append((name, self.locked()))
                if self.failures[digest] > 0:
                    self.failures[digest] -= 1
                    exc = PermissionError(errno.EACCES, "used by another process")
                    exc.winerror = 32  # type: ignore[attr-defined]
                    raise exc
            return real(src, *args, **kwargs)

        return spy

    def _sleep(self, seconds: float) -> None:
        self.events.append(("sleep", self.locked()))

    def close(self) -> None:
        self._probe.close()


def test_collect_orphans_deletes_originals_outside_write_transactions__STO_282__STO_051(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10-N4: an unreferenced object's file work (the deletion, any move, and the sleeps of
    the file retry rule) happens with no write transaction open (STO-051), and the objects
    still go."""
    env = make_env()
    seeded = _seed_orphans(env)
    digests = {seeded.unreferenced.name, seeded.put_back.name}
    probe = WriteLockProbe(env, monkeypatch, digests)
    try:
        report = Maintenance(env.registry, env.cfg).collect_orphans(
            env.uid, lease=env.token, apply=True
        )
    finally:
        probe.close()
    assert report.kept == () and report.counts["originals"] == 2
    assert not seeded.unreferenced.exists() and not seeded.put_back.exists()
    assert [k for k, _ in probe.events].count("sleep") >= 4  # two retries per object
    assert len(probe.events) >= 10
    held = [event for event in probe.events if event[1]]
    assert held == [], f"file work inside a write transaction: {probe.events}"
    assert not list((env.record.path / "tmp").glob("purge-*"))


def test_collect_orphans_keeps_an_object_a_row_took_meanwhile__STO_282__STO_061(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R10-N4, crash safety of the restructure: a row committed for an object after it was
    found unreferenced (a `put` that saw the object before it was moved aside) keeps the
    object: the decision re-reads the rows in a fenced transaction and the moved file goes
    back. A fence raised meanwhile (a successor) puts every moved object back and raises
    `LeaseLost`. No row is ever left pointing at a missing file."""
    from retrellysrag.storage.originals import DirOriginalsStore

    env = make_env()
    seeded = _seed_orphans(env)
    taken = seeded.unreferenced.name
    data = seeded.unreferenced.read_bytes()

    def row_meanwhile(self: DirOriginalsStore) -> None:
        assert not seeded.unreferenced.exists()  # moved aside already
        with env.store.write(name="test.put") as txn:
            txn.execute(
                "INSERT INTO originals (content_sha256, size_bytes, stored_at, storage_ref)"
                " VALUES (?, ?, ?, ?)",
                (taken, len(data), to_utc_text(_dt(time.time())), f"originals/{taken[:2]}/{taken}"),
            )

    monkeypatch.setattr(DirOriginalsStore, "_after_move", row_meanwhile)
    report = Maintenance(env.registry, env.cfg).collect_orphans(
        env.uid, lease=env.token, apply=True
    )
    assert seeded.unreferenced.read_bytes() == data  # put back at its path, row intact
    assert int(env.one("SELECT count(*) FROM originals WHERE content_sha256 = ?", (taken,))) == 1
    assert report.counts["originals"] == 1 and not seeded.put_back.exists()
    assert report.kept == ()
    assert not list((env.record.path / "tmp").glob("purge-*"))

    # A successor raises the fence between the move and the decision.
    back = b"put back with no row"
    seeded.put_back.parent.mkdir(parents=True, exist_ok=True)
    seeded.put_back.write_bytes(back)

    def successor(self: DirOriginalsStore) -> None:
        assert not seeded.put_back.exists()
        env.set_fence(2)

    monkeypatch.setattr(DirOriginalsStore, "_after_move", successor)
    with pytest.raises(LeaseLost):
        Maintenance(env.registry, env.cfg).collect_orphans(env.uid, lease=env.token, apply=True)
    assert seeded.put_back.read_bytes() == back  # moved back before the error
    assert not list((env.record.path / "tmp").glob("purge-*"))


def test_collect_orphans_job__STO_282(make_env: Callable[..., KEnv]) -> None:
    env = make_env()
    seeded = _seed_orphans(env)
    job_id = enqueue_collect_orphans(env.store, env.queue)
    assert job_id is not None
    outcome = run_job(env, collect_orphans_job, "collect_orphans")
    assert outcome is not None and outcome.state == "succeeded"
    assert not seeded.below.exists() and not seeded.unreferenced.exists()
    assert int(env.one("SELECT count(*) FROM embeddings")) == 1
    assert outcome.report["counts"]["embeddings"] == seeded.old_orphans


# --- STO-113, STO-114: the vector rebuild job (RR-5) --------------------------------------------


def _space_with_rows(env: KEnv, n: int) -> SqliteVectorIndex:
    index = SqliteVectorIndex(env.store, env.cfg, env.record.path)
    with env.store.write(name="test.space") as txn:
        index.ensure_space(txn, FP, records.DIM, records.FINGERPRINT_JSON)
        env.store.bump_epoch(txn, "space")
    with env.store.write(name="test.vectors") as txn:
        index.add(
            txn,
            FP,
            [
                VectorRow(i, records.vector(i), sha256_hex(str(i).encode()), False)
                for i in range(1, n + 1)
            ],
        )
        env.store.bump_epoch(txn, "embeddings")
    return index


@pytest.mark.process
def test_vector_jobs_wait_for_the_lock_and_stop_without_failure__STO_113__STO_114(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(
        data__vectors__rebuild_batch_rows=10, data__vectors__sqlite_scan_rows=0, **WORKER
    )
    _space_with_rows(env, 40)
    plain = vecfile.enqueue_rebuild(env.store, FP)
    assert plain is not None
    with env.store.write(name="test.compact") as txn:
        txn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, parameters_json, created_at,"
            " priority) VALUES ('job_compact', 'rebuild_vector_file', 'free', 'queued', ?, ?, -10)",
            (json.dumps({"fingerprint": FP, "compact": True}), records.NOW),
        )
    orphans = enqueue_collect_orphans(env.store, env.queue)
    assert orphans is not None

    # A holder whose `file_writes_allowed` is false (the worker's claim reads it).
    allowed = [False]
    monkeypatch.setattr(
        worker_module, "file_writes_allowed", lambda token: allowed[0], raising=False
    )
    stop_event = threading.Event()
    thread = threading.Thread(
        target=worker_run, args=(env,), kwargs={"idle_exit_s": None, "stop": stop_event}
    )
    thread.start()
    try:
        wait_for(
            lambda: job_of(env, orphans).state == "succeeded",
            timeout=WAIT_S,
            what="collect_orphans to finish",
        )
        time.sleep(3.0)  # several worker ticks
        assert job_of(env, plain).state == "queued"
        assert job_of(env, "job_compact").state == "queued"
        allowed[0] = True
        wait_for(
            lambda: job_of(env, plain).state == "succeeded", timeout=WAIT_S, what="the rebuild"
        )
        wait_for(
            lambda: job_of(env, "job_compact").state == "succeeded",
            timeout=WAIT_S,
            what="the compaction",
        )
    finally:
        stop_event.set()
        thread.join(WAIT_S)
    assert not thread.is_alive()


@pytest.mark.process
def test_vector_rebuild_stopped_without_the_lock_is_requeued__STO_113(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(
        data__vectors__rebuild_batch_rows=10, data__vectors__sqlite_scan_rows=0, **WORKER
    )
    _space_with_rows(env, 40)
    job_id = vecfile.enqueue_rebuild(env.store, FP)
    assert job_id is not None
    lock_gone = [False]
    real_held = vecfile.os_lock_held
    monkeypatch.setattr(
        vecfile, "os_lock_held", lambda token: not lock_gone[0] and real_held(token)
    )
    stopped = [0]

    def between(path: Path, batch: int) -> None:
        if batch == 1 and stopped[0] == 0:
            stopped[0] += 1
            lock_gone[0] = True  # Task 18's predicate false at the second batch

    monkeypatch.setattr(vecfile, "_between_batches", between)
    requeues: list[tuple[str, object]] = []
    real_requeue = SqliteJobQueue.requeue

    def spy(self, lease, jid, *, not_before=None):  # type: ignore[no-untyped-def]
        requeues.append((jid, not_before))
        lock_gone[0] = False  # the lock is back for the next claim
        return real_requeue(self, lease, jid, not_before=not_before)

    monkeypatch.setattr(SqliteJobQueue, "requeue", spy)
    worker_run(env, idle_exit_s=2)
    record = job_of(env, job_id)
    assert requeues[0] == (job_id, None)
    assert record.state == "succeeded" and record.crash_resumes == 0
    assert record.error_code is None
    assert env.one("SELECT count(*) FROM dead_letters") == 0

    # With the fence raised as well, the requeue raises `LeaseLost`; a new holder's recovery
    # requeues the job (crash_resumes + 1) and runs it.
    again = vecfile.enqueue_rebuild(env.store, FP, compact=True)
    assert again is not None
    stopped[0] = 0
    requeues.clear()

    def between_fenced(path: Path, batch: int) -> None:
        if batch == 1 and stopped[0] == 0:
            stopped[0] += 1
            lock_gone[0] = True
            conn = sqlite3.connect(env.record.path / "corpus.db", timeout=30)
            try:
                conn.execute(
                    "UPDATE corpus_meta SET value = CAST(value AS INTEGER) + 1"
                    " WHERE key = 'lease_generation'"
                )
                conn.commit()
            finally:
                conn.close()

    monkeypatch.setattr(vecfile, "_between_batches", between_fenced)
    worker_run(env, idle_exit_s=3)
    record = job_of(env, again)
    assert record.state == "succeeded" and record.crash_resumes == 1
    assert env.one("SELECT count(*) FROM dead_letters") == 0


@pytest.mark.process
def test_vector_rebuild_job_publishes_when_the_file_has_room__STO_113__STO_120(
    make_env: Callable[..., KEnv],
) -> None:
    env = make_env(data__vectors__sqlite_scan_rows=0, **WORKER)
    index = _space_with_rows(env, 10)
    vecfile.enqueue_rebuild(env.store, FP)
    worker_run(env)
    name = str(env.one("SELECT file_name FROM embedding_spaces"))
    with env.store.write(name="test.more") as txn:
        index.add(
            txn,
            FP,
            [
                VectorRow(i, records.vector(i), sha256_hex(str(i).encode()), False)
                for i in range(11, 16)
            ],
        )
        env.store.bump_epoch(txn, "embeddings")
    job_id = vecfile.enqueue_rebuild(env.store, FP)
    assert job_id is not None
    worker_run(env)
    assert job_of(env, job_id).state == "succeeded"
    assert str(env.one("SELECT file_name FROM embedding_spaces")) == name  # a sync, no rebuild
    with env.store.read() as txn:
        coverage = index.coverage(txn, FP)
    assert coverage.file_rows == 15 and coverage.delta_rows == 0


# --- STO-284, MST-019: rebuilding the derived stores --------------------------------------------


@pytest.mark.process
def test_rebuild_derived_gives_same_results__STO_284__MST_019(
    make_env: Callable[..., KEnv], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = make_env(data__vectors__sqlite_scan_rows=0, **WORKER)
    ctx = env.ctx(dense=True)
    for number in range(20):  # 2,000 chunks with keyword rows and vectors
        texts = [block_text(env.next_block + i) for i in range(100)]
        env.next_block += 100
        d = records.doc(env.uid, f"file:d{number}", [(("H", f"s{number}"), t) for t in texts])
        report = records.run_commit(env.store, ctx, d)
        records.embed_all(env.store, ctx, report.delta)
    vecfile.enqueue_rebuild(env.store, FP)
    worker_run(env)
    assert env.one("SELECT file_name FROM embedding_spaces") is not None
    index = ctx.indexing.vectors
    rng = np.random.default_rng(7)
    queries = [rng.standard_normal(records.DIM).astype("<f4") for _ in range(20)]
    queries = [(q / np.linalg.norm(q)).astype("<f4").tobytes() for q in queries]
    expressions = [f"w{i * 97}" for i in range(15)] + [
        "common",
        "tok1",
        "tok2 OR w5",
        "zqx10",
        "tok12",
    ]

    def dense() -> list[list[tuple[int, float]]]:
        with env.store.read() as txn:
            return [index.search_dense(txn, FP, q, 10, None) for q in queries]

    keyword_before = {e: scored(env.store, e) for e in expressions}
    dense_before = dense()
    with env.store.read() as txn:
        assert index.coverage(txn, FP).file_rows > 0

    # Lose both derived stores. The cache's memory maps are released first: Windows refuses
    # to delete a mapped file (WinError 32), POSIX does not.
    vecfile.CACHE.clear()
    vectors_dir = env.record.path / "vectors"
    for path in vectors_dir.iterdir():
        path.unlink()
    with env.store.write(name="test.empty") as txn:
        txn.execute("DELETE FROM chunk_fts")
        env.store.bump_epoch(txn, "index")
    assert search(env.store, "common") == []

    job_ids = rebuild_derived(env.store, env.queue)
    kinds = sorted(job_of(env, j).kind for j in job_ids)
    assert kinds == ["rebuild_keyword_index", "rebuild_vector_file"]
    worker_run(env)
    for job_id in job_ids:
        assert job_of(env, job_id).state == "succeeded"
    vecfile.CACHE.clear()
    for expression in expressions:
        got = scored(env.store, expression)
        want = keyword_before[expression]
        assert [i for i, _ in got] == [i for i, _ in want]
        assert all(abs(a - b) <= 1e-6 for (_, a), (_, b) in zip(got, want, strict=True))
    for got, want in zip(dense(), dense_before, strict=True):
        assert [i for i, _ in got] == [i for i, _ in want]
        assert all(abs(a - b) <= 1e-6 for (_, a), (_, b) in zip(got, want, strict=True))
    with env.store.read() as txn:
        assert index.coverage(txn, FP).file_rows > 0


# --- the production kinds -----------------------------------------------------------------------


@pytest.mark.process
def test_production_kinds__STO_283__STO_282(make_env: Callable[..., KEnv]) -> None:
    kinds = production_kinds()
    assert set(kinds) == {
        "rebuild_keyword_index",
        "rebuild_vector_file",
        "collect_orphans",
        "history_unsearchable",
    }
    assert all(callable(h) for h in kinds.values())
    assert kinds["rebuild_keyword_index"] is rebuild_keyword_index_job
    assert kinds["rebuild_vector_file"] is rebuild_vector_file_job
    assert kinds["collect_orphans"] is collect_orphans_job
    env = make_env(**WORKER)
    orphans = enqueue_collect_orphans(env.store, env.queue)
    assert orphans is not None
    unknown = env.queue.enqueue("no_such_kind", {}, "free")
    worker_run(env)
    assert job_of(env, orphans).state == "succeeded"
    assert job_of(env, unknown.job_id).state == "queued"


@pytest.mark.process
def test_history_unsearchable_production_kind__STO_282(make_env: Callable[..., KEnv]) -> None:
    """The production `history_unsearchable` handler builds its context from the corpus."""
    env = make_env(**WORKER)
    docs = env.seed(1, 4)
    ctx = env.ctx(history=True)
    old = docs[0]
    records.run_commit(
        env.store,
        ctx,
        records.doc(
            env.uid, old.source.canonical_uri, [(("H", "s0"), "replacement text")], content=b"v2"
        ),
    )
    superseded_seqs = set(seqs(env, old))
    assert superseded_seqs <= rowids(env.store)  # still searchable
    job_id = enqueue_history_unsearchable(env.store, env.queue)
    assert job_id is not None
    worker_run(env)
    assert job_of(env, job_id).state == "succeeded"
    assert superseded_seqs.isdisjoint(rowids(env.store))
