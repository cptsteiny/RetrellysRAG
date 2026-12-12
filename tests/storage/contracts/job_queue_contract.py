"""Contract of the `JobQueue` protocol (STO-160 to STO-168, STO-197, MST-090 to MST-093).

A subclass provides the fixtures `queue` (an empty queue of one corpus that nobody has held) and
`lease_token` (a `LeaseToken` of that corpus at generation 1 that the store's lease check
accepts). A test that writes under the token first becomes holder with `requeue_orphaned`,
which is acquire step 6: it raises the corpus fence to the token's generation (STO-197) and
recovers the jobs of older generations (STO-166).

`write_txn` (M1 P2 Task 10) makes the caller's write transaction that `enqueue_in` and
`find_present_in` take: `write_txn(lease=None)` is a context manager that yields it, commits when
its body returns and rolls back when the body raises. The default here reaches the corpus store
of `SqliteJobQueue`; a backend whose queue has no such store overrides the fixture.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from retrellysrag.model.ids import ID_PATTERNS, new_id
from retrellysrag.storage.jobs import JobFinal, JobNotFound, JobRecord, LeaseToken

REPORT: dict = {"counts": {}, "timings": {}}
FP = "f" * 64  # an `embed` job's space (spec 04 section 5.3)
OTHER_FP = "e" * 64


def _hold(queue, lease_token) -> None:  # type: ignore[no-untyped-def]
    assert queue.requeue_orphaned(lease_token) == []


class JobQueueContract:
    @pytest.fixture
    def write_txn(self, queue):  # type: ignore[no-untyped-def]
        store = queue._store

        def make(lease=None):  # type: ignore[no-untyped-def]
            return store.write(name="contract.txn", lease=lease)

        return make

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

    def test_a_job_that_is_not_running_under_the_lease_cannot_finish__STO_164(
        self, queue, lease_token
    ) -> None:  # type: ignore[no-untyped-def]
        """The job-level guard of `finish`, apart from the corpus fence: the lease is current,
        yet the job is final or was requeued, so a second `finish` changes nothing."""
        from retrellysrag.storage.corpus import LeaseLost

        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        queue.enqueue("noop", {}, "free", priority=-1)
        job = queue.claim_next(lease_token)
        assert job is not None
        queue.finish(lease_token, job.job_id, "succeeded", result={"ok": True}, report=REPORT)
        with pytest.raises(LeaseLost):  # the same holder, the same generation
            queue.finish(
                lease_token, job.job_id, "failed", result=None, report={"counts": {"x": 1}},
                error_code="STO_JOB_CRASH_LOOP",
            )  # fmt: skip
        done = queue.get(job.job_id)
        assert (done.state, done.result, done.error_code) == ("succeeded", {"ok": True}, None)

        # Preemption put the second job back in the queue: a finish after it is refused.
        other = queue.claim_next(lease_token)
        assert other is not None and other.job_id != job.job_id
        queue.requeue(lease_token, other.job_id)
        assert queue.get(other.job_id).state == "queued"
        with pytest.raises(LeaseLost):
            queue.finish(lease_token, other.job_id, "succeeded", result=None, report=REPORT)
        assert queue.get(other.job_id).state == "queued"

    def test_resume_of_a_consent_wait_clears_its_fields__STO_160__STO_164(self, queue) -> None:  # type: ignore[no-untyped-def]
        """A resumed job waits on no approval: `wait_for` and `approval_id` go together, so a
        later `set_consent_wait` with `expected` null can store the next request."""
        approval = new_id("ap")
        job = queue.enqueue(
            "noop", {}, "paid", needs_consent=True, wait_for="cost", approval_id=approval
        )
        assert (job.state, job.wait_for, job.approval_id) == ("paused", "cost", approval)
        resumed = queue.resume(job.job_id)
        assert (resumed.state, resumed.pause_reason) == ("queued", None)
        assert (resumed.wait_for, resumed.approval_id) == (None, None)
        assert queue.get(job.job_id).approval_id is None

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

    # --- M1 P2 Task 10: enqueue_in, the paused starts, the consent fields (STO-160) ---------

    def test_enqueue_in_commits_with_the_callers_transaction__STO_160(
        self, queue, lease_token, write_txn
    ) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        later = "2999-01-01T00:00:00.000Z"
        estimate = {"items": 3, "basis": "row_count"}
        with write_txn(lease=lease_token) as txn:  # a fenced write of the holder (STO-197)
            job_id = queue.enqueue_in(
                txn, "noop", {"x": 1}, "free", priority=-10, estimate=estimate, not_before=later
            )
            assert ID_PATTERNS["job_id"].fullmatch(job_id)
        job = queue.get(job_id)
        assert (job.state, job.parameters, job.priority) == ("queued", {"x": 1}, -10)
        assert (job.not_before, job.estimate, job.pause_reason) == (later, estimate, None)
        assert queue.claim_next(lease_token) is None  # not due before `not_before`

        class Boom(Exception):
            pass

        with pytest.raises(Boom):
            with write_txn(lease=lease_token) as txn:
                lost = queue.enqueue_in(txn, "noop", {}, "free")
                raise Boom
        with pytest.raises(JobNotFound):
            queue.get(lost)
        assert [j.job_id for j in queue.list()] == [job_id]

    def test_consent_start_wins_on_every_enqueue_form__STO_160(self, queue, write_txn) -> None:  # type: ignore[no-untyped-def]
        for cost_class in ("paid", "cpu-heavy"):
            for deferred in (False, True):
                job = queue.enqueue("noop", {}, cost_class, needs_consent=True, deferred=deferred)
                assert (job.state, job.pause_reason) == ("paused", "consent")
                with write_txn() as txn:
                    job_id = queue.enqueue_in(
                        txn, "noop", {}, cost_class, needs_consent=True, deferred=deferred
                    )
                got = queue.get(job_id)
                assert (got.state, got.pause_reason) == ("paused", "consent")

    def test_deferred_start__STO_160(self, queue, write_txn) -> None:  # type: ignore[no-untyped-def]
        plain = queue.enqueue("noop", {}, "free")
        assert (plain.state, plain.pause_reason) == ("queued", None)
        direct = queue.enqueue("noop", {}, "free", deferred=True)
        with write_txn() as txn:
            inside = queue.enqueue_in(txn, "noop", {}, "free", deferred=True)
            plain_in = queue.enqueue_in(txn, "noop", {}, "free")
        assert (queue.get(plain_in).state, queue.get(plain_in).pause_reason) == ("queued", None)
        for job_id in (direct.job_id, inside):
            job = queue.get(job_id)
            assert (job.state, job.pause_reason) == ("paused", "deferred")
            resumed = queue.resume(job_id)
            assert (resumed.state, resumed.pause_reason) == ("queued", None)

    def test_consent_fields_stored_as_given__STO_160(self, queue, write_txn) -> None:  # type: ignore[no-untyped-def]
        given, approval = new_id("job"), new_id("ap")
        job = queue.enqueue(
            "noop", {}, "cpu-heavy", job_id=given, consent_ref="consent-1", needs_consent=True,
            wait_for="cost", approval_id=approval,
        )  # fmt: skip
        assert job.job_id == given
        assert (job.consent_ref, job.wait_for, job.approval_id) == ("consent-1", "cost", approval)
        assert (job.state, job.pause_reason) == ("paused", "consent")
        assert queue.get(given) == job

        inside, approval_in = new_id("job"), new_id("ap")
        with write_txn() as txn:
            returned = queue.enqueue_in(
                txn, "noop", {}, "cpu-heavy", job_id=inside, consent_ref="consent-2",
                needs_consent=True, wait_for="cost", approval_id=approval_in,
            )  # fmt: skip
        assert returned == inside
        got = queue.get(inside)
        assert (got.consent_ref, got.wait_for, got.approval_id) == (
            "consent-2", "cost", approval_in,
        )  # fmt: skip

        # `consent_ref` alone: a queued job that carries the consent it ran under (OPS-030).
        approved = queue.enqueue("noop", {}, "cpu-heavy", consent_ref="consent-3")
        assert (approved.state, approved.consent_ref, approved.wait_for) == (
            "queued", "consent-3", None,
        )  # fmt: skip

        # With no `job_id` a new one is made, each time another.
        with write_txn() as txn:
            first = queue.enqueue_in(txn, "noop", {}, "free")
            second = queue.enqueue_in(txn, "noop", {}, "free")
        assert first != second
        assert all(ID_PATTERNS["job_id"].fullmatch(j) for j in (first, second))
        assert queue.get(first).consent_ref is None and queue.get(first).approval_id is None

        # `wait_for` or `approval_id` without `needs_consent`: ValueError, no row.
        count = len(queue.list())
        refused = ({"wait_for": "cost"}, {"approval_id": new_id("ap")})
        for extra in refused:
            with pytest.raises(ValueError):
                queue.enqueue("noop", {}, "cpu-heavy", **extra)
            with pytest.raises(ValueError):
                queue.enqueue("noop", {}, "cpu-heavy", deferred=True, **extra)
            with write_txn() as txn:
                with pytest.raises(ValueError):
                    queue.enqueue_in(txn, "noop", {}, "cpu-heavy", **extra)
        assert len(queue.list()) == count

    def test_a_given_job_id_must_be_a_job_id__STO_160(self, queue, write_txn) -> None:  # type: ignore[no-untyped-def]
        for bad in ("job_1", "ap_" + new_id("job")[4:], ""):
            with pytest.raises(ValueError):
                queue.enqueue("noop", {}, "free", job_id=bad)
            with write_txn() as txn:
                with pytest.raises(ValueError):
                    queue.enqueue_in(txn, "noop", {}, "free", job_id=bad)
        assert queue.list() == []

    # --- find_present_in (STO-160; spec 04 section 5.3, write step 1) -----------------------

    def test_present_job_found_in_transaction__STO_160(self, queue, lease_token, write_txn) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)

        def present(kind: str = "embed", fingerprint: str = FP) -> str | None:
            with write_txn() as txn:
                return queue.find_present_in(txn, kind, fingerprint=fingerprint)

        assert present() is None
        # Another kind and another space are not the job asked for; they stay queued.
        queue.enqueue("ingest", {"fingerprint": FP}, "free")
        queue.enqueue("embed", {"fingerprint": OTHER_FP}, "free")
        queue.enqueue("embed", {}, "free")
        assert present() is None

        # A running job is not present: its bound takes no newer work.
        running = queue.enqueue("embed", {"fingerprint": FP}, "free", priority=10)
        claimed = queue.claim_next(lease_token)
        assert claimed is not None and claimed.job_id == running.job_id
        assert present() is None
        # A finished one is not present either.
        queue.finish(lease_token, running.job_id, "succeeded", result=None, report=REPORT)
        assert present() is None
        cancelled = queue.enqueue("embed", {"fingerprint": FP}, "free")
        queue.set_control(cancelled.job_id, "cancel")
        assert present() is None

        # Queued, and paused for each reason, is present; each is cancelled before the next.
        queued = queue.enqueue("embed", {"fingerprint": FP}, "free")
        assert present() == queued.job_id
        assert present(fingerprint=OTHER_FP) not in (None, queued.job_id)
        queue.set_control(queued.job_id, "cancel")
        assert present() is None
        for reason in ("consent", "deferred"):
            paused = queue.enqueue(
                "embed", {"fingerprint": FP}, "cpu-heavy",
                needs_consent=reason == "consent", deferred=reason == "deferred",
            )  # fmt: skip
            assert (paused.state, paused.pause_reason) == ("paused", reason)
            assert present() == paused.job_id
            queue.set_control(paused.job_id, "cancel")
            assert present() is None
        disk = queue.enqueue("embed", {"fingerprint": FP}, "free", priority=10)
        claimed = queue.claim_next(lease_token)
        assert claimed is not None and claimed.job_id == disk.job_id
        assert present() is None
        queue.finish(
            lease_token, disk.job_id, "paused", result=None, report=REPORT, pause_reason="disk"
        )
        assert (queue.get(disk.job_id).state, queue.get(disk.job_id).pause_reason) == (
            "paused", "disk",
        )  # fmt: skip
        assert present() == disk.job_id
        queue.set_control(disk.job_id, "cancel")
        assert present() is None

        # It reads in the caller's transaction: a job written earlier in it is found.
        with write_txn(lease=lease_token) as txn:
            written = queue.enqueue_in(txn, "embed", {"fingerprint": FP}, "free")
            assert queue.find_present_in(txn, "embed", fingerprint=FP) == written
        assert present() == written

    # --- checkpoint detail, unit_detail, unit_details (STO-162) ------------------------------

    def test_checkpoint_detail_written_in_unit_transaction__STO_162(
        self, queue, lease_token
    ) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None
        detail = {"content_sha256": "a" * 64, "source_mtime_ns": 12, "copy": "t-1"}
        assert queue.unit_detail(job.job_id, "doc:1:acquired") is None  # not done
        queue.checkpoint(
            lease_token, job.job_id, "doc:1:acquired", {"n": 1}, lambda txn: None, detail=detail
        )
        assert queue.unit_detail(job.job_id, "doc:1:acquired") == detail
        # A done unit's repeat changes nothing, its detail included.
        queue.checkpoint(
            lease_token, job.job_id, "doc:1:acquired", {"n": 2}, lambda txn: None,
            detail={"other": True},
        )  # fmt: skip
        assert queue.unit_detail(job.job_id, "doc:1:acquired") == detail

        class Boom(Exception):
            pass

        def fail(txn) -> None:  # type: ignore[no-untyped-def]
            raise Boom

        with pytest.raises(Boom):  # the unit rolls back: no unit, no detail
            queue.checkpoint(lease_token, job.job_id, "doc:2:acquired", {}, fail, detail={"n": 2})
        assert queue.unit_detail(job.job_id, "doc:2:acquired") is None
        assert "doc:2:acquired" not in queue.done_units(job.job_id)

        # A unit with no detail has none; an empty object is a detail.
        queue.checkpoint(lease_token, job.job_id, "doc:3:failed", {}, lambda txn: None)
        assert queue.unit_detail(job.job_id, "doc:3:failed") is None
        queue.checkpoint(lease_token, job.job_id, "doc:4:failed", {}, lambda txn: None, detail={})
        assert queue.unit_detail(job.job_id, "doc:4:failed") == {}
        # A detail is a JSON object: anything else is refused before anything is written.
        for bad in (["a"], "text", 3):
            with pytest.raises(ValueError):
                queue.checkpoint(
                    lease_token, job.job_id, "doc:5:failed", {}, lambda txn: None,
                    detail=bad,
                )  # fmt: skip
        assert "doc:5:failed" not in queue.done_units(job.job_id)
        assert queue.unit_detail("job_none", "doc:1:acquired") is None

    def test_unit_details_by_prefix__STO_162(self, queue, lease_token) -> None:  # type: ignore[no-untyped-def]
        _hold(queue, lease_token)
        queue.enqueue("noop", {}, "free")
        other = queue.enqueue("noop", {}, "free")
        job = queue.claim_next(lease_token)
        assert job is not None

        def unit(token, key: str, detail) -> None:  # type: ignore[no-untyped-def]
            queue.checkpoint(token, job.job_id, key, {}, lambda txn: None, detail=detail)

        unit(lease_token, "plan:0", {"items": ["a", "b"]})
        unit(lease_token, "record:0", {"batch": 0})
        unit(lease_token, "record:1", {"batch": 1})
        unit(lease_token, "recordX", {"near": "miss"})  # no colon: not of the prefix
        unit(lease_token, "RECORD:9", {"upper": True})  # another case: not of the prefix
        unit(lease_token, "doc:1:record:x", {"inner": 1})  # holds the prefix later: not of it
        unit(lease_token, "x:record:9", {"inner": 2})

        # The next holder (generation 2) recovers the job, claims it again and adds more.
        newer = LeaseToken(lease_token.corpus_uid, "wk_next", lease_token.generation + 1)
        assert queue.requeue_orphaned(newer) == [job.job_id]
        again = queue.claim_next(newer)
        assert again is not None and again.job_id == job.job_id
        unit(newer, "record:2", {"batch": 2})
        unit(newer, "record:3", None)  # done, with no detail

        got = sorted(queue.unit_details(job.job_id, "record:"), key=lambda kv: kv[0])
        assert got == [
            ("record:0", {"batch": 0}),
            ("record:1", {"batch": 1}),
            ("record:2", {"batch": 2}),
            ("record:3", None),
        ]
        assert sorted(k for k, _ in queue.unit_details(job.job_id, "")) == sorted(
            queue.done_units(job.job_id)
        )
        # The prefix is matched as text, never as a pattern.
        assert queue.unit_details(job.job_id, "r_cord:") == []
        assert queue.unit_details(job.job_id, "%") == []
        assert queue.unit_details(job.job_id, "record:%") == []
        assert queue.unit_details(other.job_id, "record:") == []
        assert queue.unit_details(job.job_id, "none:") == []
        assert queue.unit_details(job.job_id, "doc:") == [("doc:1:record:x", {"inner": 1})]
        assert queue.unit_details(job.job_id, "x:") == [("x:record:9", {"inner": 2})]
