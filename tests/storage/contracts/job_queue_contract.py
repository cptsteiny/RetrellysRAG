"""Contract of the `JobQueue` protocol (STO-160 to STO-168, STO-197, MST-090 to MST-093).

A subclass provides the fixtures `queue` (an empty queue of one corpus that nobody has held) and
`lease_token` (a `LeaseToken` of that corpus at generation 1 that the store's lease check
accepts). A test that writes under the token first becomes holder with `requeue_orphaned`,
which is acquire step 6: it raises the corpus fence to the token's generation (STO-197) and
recovers the jobs of older generations (STO-166).
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from retrellysrag.storage.jobs import JobFinal, JobNotFound, JobRecord, LeaseToken

REPORT: dict = {"counts": {}, "timings": {}}


def _hold(queue, lease_token) -> None:  # type: ignore[no-untyped-def]
    assert queue.requeue_orphaned(lease_token) == []


class JobQueueContract:
    def test_enqueue_get_list__STO_160(self, queue) -> None:  # type: ignore[no-untyped-def]
        job = queue.enqueue("noop", {"a": 1}, "free")
        assert isinstance(job, JobRecord)
        assert job.state == "queued" and job.parameters == {"a": 1} and job.attempts == 0
        assert queue.get(job.job_id) == job
        assert [j.job_id for j in queue.list()] == [job.job_id]
        assert queue.list(states=["running"]) == []
        assert queue.list(states=[]) == []

    def test_a_job_that_needs_consent_waits_paused__STO_160(self, queue) -> None:  # type: ignore[no-untyped-def]
        job = queue.enqueue("noop", {}, "paid", needs_consent=True)
        assert job.state == "paused" and job.pause_reason == "consent"
        resumed = queue.resume(job.job_id)
        assert resumed.state == "queued"

    def test_claim_takes_by_priority_then_age__STO_161(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        low = queue.enqueue("noop", {}, "free", priority=0)
        high = queue.enqueue("noop", {}, "free", priority=5)
        claimed = queue.claim_next(lease_token)
        assert claimed is not None and claimed.job_id == high.job_id
        assert claimed.state == "running" and claimed.lease_generation == lease_token.generation
        assert claimed.attempts == 1
        assert queue.claim_next(lease_token) is None  # one running job is the default maximum
        assert queue.get(low.job_id).state == "queued"

    def test_nothing_to_claim_is_none__STO_161(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        assert queue.claim_next(lease_token) is None

    def test_a_checkpoint_records_its_unit_once__STO_162(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        calls: list[str] = []
        queue.checkpoint(lease_token, job.job_id, "u1", {"done": 1}, lambda txn: calls.append("a"))
        queue.checkpoint(lease_token, job.job_id, "u1", {"done": 1}, lambda txn: calls.append("b"))
        assert calls == ["a"]  # a unit that is done runs no second time
        assert queue.done_units(job.job_id) == {"u1"}
        assert queue.get(job.job_id).progress == {"done": 1}

    def test_a_stale_holder_cannot_checkpoint__STO_162(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        from retrellysrag.storage.corpus import LeaseLost

        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        stale = replace(lease_token, generation=lease_token.generation + 1)
        with pytest.raises(LeaseLost):
            queue.checkpoint(stale, job.job_id, "u1", {}, lambda txn: None)
        assert queue.done_units(job.job_id) == set()

    def test_finish_and_final_states__STO_164(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        queue.finish(lease_token, job.job_id, "succeeded", result={"ok": True}, report=REPORT)
        done = queue.get(job.job_id)
        assert done.state == "succeeded" and done.result == {"ok": True}
        with pytest.raises(JobFinal):
            queue.set_control(job.job_id, "cancel")
        with pytest.raises(JobFinal):
            queue.resume(job.job_id)

    def test_control_of_a_queued_job_acts_at_once__STO_164(self, queue) -> None:  # type: ignore[no-untyped-def]
        paused = queue.enqueue("noop", {}, "free")
        assert queue.set_control(paused.job_id, "pause").state == "paused"
        cancelled = queue.enqueue("noop", {}, "free")
        assert queue.set_control(cancelled.job_id, "cancel").state == "cancelled"

    def test_control_of_a_running_job_is_a_request__STO_164(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        assert queue.control_requested(job.job_id) == "none"
        assert queue.set_control(job.job_id, "pause").state == "running"
        assert queue.control_requested(job.job_id) == "pause"
        queue.set_control(job.job_id, "cancel")
        assert queue.control_requested(job.job_id) == "cancel"

    def test_an_unknown_job_is_an_error__STO_164(self, queue) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(JobNotFound):
            queue.get("job_missing")

    def test_a_new_holder_requeues_the_jobs_of_an_old_one__STO_166(
        self, queue, lease_token
    ) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        newer = LeaseToken(lease_token.corpus_uid, "wk_new", lease_token.generation + 1)
        assert queue.requeue_orphaned(newer) == [job.job_id]
        again = queue.get(job.job_id)
        assert again.state == "queued" and again.lease_generation is None
        assert again.crash_resumes == 1

    def test_requeue_gives_the_job_back__STO_165(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        queue.requeue(lease_token, job.job_id)
        assert queue.get(job.job_id).state == "queued"

    def test_a_failure_is_kept_once_per_subject__STO_167(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        for _ in range(2):
            queue.record_failure(
                lease_token,
                kind="document",
                subject="file:a",
                step="parse",
                error_code="X",
                message="m",
                job_id=job.job_id,
            )
        assert queue.get(job.job_id).dead_letter_count == 1
        queue.resolve_subject(lease_token, "document", "file:a")

    def test_a_stale_holder_records_and_resolves_no_failure__STO_197(
        self, queue, lease_token
    ) -> None:  # type: ignore[no-untyped-def]
        from retrellysrag.storage.corpus import LeaseLost

        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None

        def fail(token: LeaseToken, subject: str) -> None:
            queue.record_failure(
                token,
                kind="document",
                subject=subject,
                step="parse",
                error_code="X",
                message="m",
                job_id=job.job_id,
            )

        fail(lease_token, "file:open")
        fail(lease_token, "file:done")
        queue.resolve_subject(lease_token, "document", "file:done")
        newer = LeaseToken(lease_token.corpus_uid, "wk_new", lease_token.generation + 1)
        assert queue.requeue_orphaned(newer) == [job.job_id]  # a successor's step 6
        with pytest.raises(LeaseLost):
            fail(lease_token, "file:done")  # would reopen a resolved row
        with pytest.raises(LeaseLost):
            fail(lease_token, "file:new")
        with pytest.raises(LeaseLost):
            queue.resolve_subject(lease_token, "document", "file:open")
        assert queue.get(job.job_id).dead_letter_count == 2  # no row added
        fail(newer, "file:new")  # the successor's writes pass
        queue.resolve_subject(newer, "document", "file:open")
        assert queue.get(job.job_id).dead_letter_count == 3

    def test_purge_finished_returns_a_count__STO_168(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        queue.finish(lease_token, job.job_id, "succeeded", result=None, report=REPORT)
        assert queue.purge_finished("2000-01-01T00:00:00.000Z") == 0
        assert queue.purge_finished("2999-01-01T00:00:00.000Z") == 1
        assert queue.list() == []

    def test_a_stale_generation_writes_nothing__STO_197(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        from retrellysrag.storage.corpus import LeaseLost

        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        newer = LeaseToken(lease_token.corpus_uid, "wk_new", lease_token.generation + 1)
        assert queue.requeue_orphaned(newer) == [job.job_id]  # a successor's step 6
        with pytest.raises(LeaseLost):
            queue.claim_next(lease_token)
        with pytest.raises(LeaseLost):
            queue.requeue_orphaned(newer)  # its own generation again: not above the fence
        assert queue.get(job.job_id).state == "queued"
        again = queue.claim_next(newer)
        assert again is not None and again.job_id == job.job_id

    def test_a_pending_control_applies_when_a_job_returns__STO_164(
        self, queue, lease_token
    ) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        queue.set_control(job.job_id, "pause")
        queue.requeue(lease_token, job.job_id)
        paused = queue.get(job.job_id)
        assert (paused.state, paused.control, paused.pause_reason) == ("paused", "none", "deferred")
