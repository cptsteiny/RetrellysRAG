"""The queue changes ingestion needs, on the SQLite queue (M1 P2 Task 10).

The protocol's obligations (both enqueue forms, the consent fields, `find_present_in`,
checkpoint detail, `unit_detail`, `unit_details`) are in the `JobQueue` contract suite
(`tests/storage/contracts/job_queue_contract.py`). These tests check what only the SQLite
queue can show: that `enqueue_in` opens no transaction, a pending `cancel` planted on a queued
row, the worker's `JobContext` pass-through, and the run report read before `finish` (STO-168).

All in process, as `tests/storage/test_jobs.py`: units commit under `LeaseToken` generation 1,
`requeue_orphaned` with generation 2 stands in for the next holder's acquire, and no child or
timing key is involved.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from retrellysrag.model.ids import sha256_hex
from retrellysrag.model.records import CorpusRecord
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, set_lease_verifier
from retrellysrag.storage.ingest_records import IngestRecords, IngestSkip
from retrellysrag.storage.jobs import LeaseToken, SqliteJobQueue
from retrellysrag.storage.worker import JobContext
from tests.support.maint_fixtures import make_env

NOW = "2026-12-12T10:00:00.000Z"
FP = "f" * 64


@dataclass
class Fx:
    record: CorpusRecord
    store: SqliteCorpusStore
    queue: SqliteJobQueue

    def token(self, generation: int = 1) -> LeaseToken:
        return LeaseToken(self.record.corpus_uid, f"wk_gen{generation}", generation)

    def sql(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.store.read() as txn:
            return txn.query(sql, params)


@pytest.fixture
def fx(data_home: Path) -> Iterator[Fx]:
    set_lease_verifier(lambda token: True)
    _, cfg, record, store = make_env(data_home)
    fixture = Fx(record, store, SqliteJobQueue(store, cfg))
    fixture.queue.requeue_orphaned(fixture.token(1))  # holder at generation 1 (STO-190 step 6)
    try:
        yield fixture
    finally:
        store.close()
        set_lease_verifier(None)


# --- STO-160 -------------------------------------------------------------------------------


def test_enqueue_in_opens_no_transaction__STO_160(fx: Fx, monkeypatch: pytest.MonkeyPatch) -> None:
    """`enqueue_in` writes in the caller's fenced transaction and opens none of its own (a spy
    on the store's `write`); the job commits with the caller's other writes or not at all."""
    opened: list[str] = []
    real_write = fx.store.write

    def spy(*, name: str, **kwargs: object):  # type: ignore[no-untyped-def]
        opened.append(name)
        return real_write(name=name, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(fx.store, "write", spy)
    skip = IngestSkip(
        canonical_uri="file:docs/a.env",
        reason="skipped_secret",
        content_sha256=sha256_hex(b"a"),
        processing_fingerprint=sha256_hex(b"fp"),
        scan_mode="skip",
        recorded_at=NOW,
    )
    with fx.store.write(name="caller", lease=fx.token(), content=True) as txn:
        assert fx.store._connection().in_transaction
        IngestRecords(txn).record_skip(skip)
        job_id = fx.queue.enqueue_in(txn, "embed", {"fingerprint": FP}, "free")
        assert fx.queue.find_present_in(txn, "embed", fingerprint=FP) == job_id
        assert opened == ["caller"]
    assert opened == ["caller"]
    assert fx.sql("SELECT kind, state FROM jobs WHERE job_id = ?", (job_id,)) == [
        ("embed", "queued")
    ]
    assert fx.sql("SELECT count(*) FROM ingest_skips") == [(1,)]

    with pytest.raises(LookupError):
        with fx.store.write(name="caller2", lease=fx.token(), content=True) as txn:
            IngestRecords(txn).clear_skip(skip.canonical_uri)
            fx.queue.enqueue_in(txn, "embed", {"fingerprint": "e" * 64}, "free")
            raise LookupError("roll back both")
    assert fx.sql("SELECT count(*) FROM jobs") == [(1,)]
    assert fx.sql("SELECT count(*) FROM ingest_skips") == [(1,)]

    with fx.store.read() as txn:  # a read transaction cannot carry a write
        with pytest.raises(TypeError):
            fx.queue.enqueue_in(txn, "embed", {}, "free")  # type: ignore[arg-type]


def test_enqueue_in_logs_no_info_before_the_commit__STO_160(
    fx: Fx, caplog: pytest.LogCaptureFixture
) -> None:
    """A job written in the caller's transaction may never exist: `enqueue_in` says nothing at
    info (an info line names a job that a rollback removes); `enqueue`, which commits its own
    transaction, logs the info line."""
    caplog.set_level(logging.DEBUG, logger="retrellysrag.storage.jobs")
    with pytest.raises(LookupError):
        with fx.store.write(name="caller", lease=fx.token(), content=True) as txn:
            lost = fx.queue.enqueue_in(txn, "embed", {"fingerprint": FP}, "free")
            raise LookupError("roll back")
    assert fx.sql("SELECT count(*) FROM jobs WHERE job_id = ?", (lost,)) == [(0,)]
    infos = [r for r in caplog.records if r.name == "retrellysrag.storage.jobs"]
    assert not [r for r in infos if r.levelno >= logging.INFO]

    caplog.clear()
    job = fx.queue.enqueue("embed", {"fingerprint": FP}, "free")
    assert any(
        r.levelno == logging.INFO and job.job_id in r.getMessage()
        for r in caplog.records
        if r.name == "retrellysrag.storage.jobs"
    )


def test_a_second_finish_keeps_the_first_report__STO_164__STO_168(fx: Fx) -> None:
    """With the lease current, `finish(succeeded)` then `finish(failed)` is refused: the job
    stays `succeeded` and its run report is the first one."""
    fx.queue.enqueue("ingest", {}, "free")
    gen1 = fx.token(1)
    job = fx.queue.claim_next(gen1)
    assert job is not None
    fx.queue.finish(gen1, job.job_id, "succeeded", result={}, report={"first": True})
    with pytest.raises(LeaseLost):
        fx.queue.finish(gen1, job.job_id, "failed", result=None, report={"second": True})
    assert fx.sql("SELECT state FROM jobs WHERE job_id = ?", (job.job_id,)) == [("succeeded",)]
    rows = fx.sql("SELECT report_json FROM run_reports WHERE job_id = ?", (job.job_id,))
    reports = [json.loads(r[0]) for r in rows]
    assert len(reports) == 1 and reports[0]["first"] is True and "second" not in reports[0]


def test_present_job_with_a_pending_cancel_is_not_present__STO_160(fx: Fx) -> None:
    """P1's control rules never leave a `cancel` pending on a `queued` or `paused` job: such a
    job is cancelled at once (STO-164). The rule of spec 04 section 5.3, step 1, still names
    the case, so a row planted with one is not present."""
    queued = fx.queue.enqueue("embed", {"fingerprint": FP}, "free")
    paused = fx.queue.enqueue("embed", {"fingerprint": FP}, "free", deferred=True)
    with fx.store.read() as txn:
        assert fx.queue.find_present_in(txn, "embed", fingerprint=FP) in (
            queued.job_id,
            paused.job_id,
        )
    with fx.store.write(name="test.plant") as txn:
        txn.execute("UPDATE jobs SET control = 'cancel' WHERE job_id = ?", (queued.job_id,))
    with fx.store.read() as txn:
        assert fx.queue.find_present_in(txn, "embed", fingerprint=FP) == paused.job_id
    with fx.store.write(name="test.plant2") as txn:
        txn.execute("UPDATE jobs SET control = 'cancel' WHERE job_id = ?", (paused.job_id,))
    with fx.store.read() as txn:
        assert fx.queue.find_present_in(txn, "embed", fingerprint=FP) is None
    with fx.store.write(name="test.unplant") as txn:
        txn.execute("UPDATE jobs SET control = 'none'")
    with fx.store.read() as txn:
        assert fx.queue.find_present_in(txn, "embed", fingerprint=FP) in (
            queued.job_id,
            paused.job_id,
        )


# --- STO-162: the worker's JobContext passes the detail through ------------------------------


def test_job_context_passes_and_reads_detail__STO_162(fx: Fx) -> None:
    fx.queue.enqueue("ingest", {}, "free")
    job = fx.queue.claim_next(fx.token())
    assert job is not None
    ctx = JobContext(job=job, lease=fx.token(), queue=fx.queue, store=fx.store)
    ctx.checkpoint("plan:0", {"n": 0}, lambda txn: None, detail={"items": ["a"]})
    ctx.checkpoint("record:0", {"n": 1}, lambda txn: None, detail={"batch": 0})
    ctx.checkpoint("record:1", {"n": 2}, lambda txn: None)
    assert fx.sql(
        "SELECT unit_key, detail_json FROM job_checkpoints WHERE job_id = ? ORDER BY unit_key",
        (job.job_id,),
    ) == [("plan:0", '{"items":["a"]}'), ("record:0", '{"batch":0}'), ("record:1", None)]
    assert ctx.unit_detail("plan:0") == {"items": ["a"]}
    assert ctx.unit_detail("record:1") is None
    assert ctx.unit_detail("record:2") is None
    assert sorted(ctx.unit_details("record:"), key=lambda kv: kv[0]) == [
        ("record:0", {"batch": 0}),
        ("record:1", None),
    ]


# --- STO-162, STO-168: the report is built from the details before finish -------------------


def test_report_built_from_details_before_finish__STO_162__STO_168(fx: Fx) -> None:
    queued = fx.queue.enqueue("ingest", {}, "free")
    gen1, gen2 = fx.token(1), fx.token(2)
    job = fx.queue.claim_next(gen1)
    assert job is not None and job.job_id == queued.job_id
    for b in (0, 1):
        fx.queue.checkpoint(
            gen1, job.job_id, f"record:{b}", {"batches": b + 1}, lambda txn: None,
            detail={"batch": b, "documents": 50, "parse_ms": 10 * (b + 1)},
        )  # fmt: skip

    # The process dies; the next holder's acquire recovers the job and claims it again.
    assert fx.queue.requeue_orphaned(gen2) == [job.job_id]
    again = fx.queue.claim_next(gen2)
    assert again is not None and again.job_id == job.job_id
    fx.queue.checkpoint(
        gen2, job.job_id, "record:2", {"batches": 3}, lambda txn: None,
        detail={"batch": 2, "documents": 7, "parse_ms": 5},
    )  # fmt: skip

    # A stale holder's finish raises LeaseLost and deletes no checkpoint, writes no report.
    with pytest.raises(LeaseLost):
        fx.queue.finish(gen1, job.job_id, "succeeded", result={}, report={"stale": True})
    assert fx.sql("SELECT count(*) FROM job_checkpoints WHERE job_id = ?", (job.job_id,)) == [(3,)]
    assert fx.sql("SELECT count(*) FROM run_reports") == [(0,)]

    # The runner reads the details, builds the report from all three and finishes.
    details = sorted(fx.queue.unit_details(job.job_id, "record:"), key=lambda kv: kv[0])
    assert [d["batch"] for _, d in details] == [0, 1, 2]
    report = {
        "counts": {"documents": sum(d["documents"] for _, d in details)},
        "batches": [d for _, d in details],
    }
    fx.queue.finish(gen2, job.job_id, "succeeded", result={"ok": True}, report=report)

    (stored,) = fx.sql("SELECT report_json FROM run_reports WHERE job_id = ?", (job.job_id,))[0]
    got = json.loads(stored)
    assert got["counts"] == {"documents": 107}
    assert [b["batch"] for b in got["batches"]] == [0, 1, 2]
    assert fx.sql("SELECT count(*) FROM job_checkpoints WHERE job_id = ?", (job.job_id,)) == [(0,)]
    assert fx.queue.unit_details(job.job_id, "record:") == []
    assert fx.queue.get(job.job_id).state == "succeeded"
