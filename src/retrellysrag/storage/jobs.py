"""The job queue of one corpus: jobs, checkpoints, dead letters, run reports (spec 02, section 12).

* Enqueue and control need no lease (STO-053, STO-160, STO-164). Every write the runner makes
  while it holds a job checks `state = 'running' AND lease_generation = ?` and raises
  `LeaseLost` when no row matches (STO-162), so a holder that was taken over writes nothing
  (STO-195).
* A checkpoint writes content, so it also goes through `write(content=True, lease=...)` of the
  corpus store, which asks the installed lease verifier (STO-053). The unit's data, its
  checkpoint row and the epoch raise commit together (STO-162).
* `LeaseLost` is the class of `corpus.py`; `LeaseToken` here is a frozen dataclass that
  satisfies the `LeaseToken` protocol of that module.

A queue belongs to the thread of its store.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any, Literal, Protocol

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import lookup, render_message
from retrellysrag.model.ids import canonical_json, new_id
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text, utc_now
from retrellysrag.storage.corpus import LeaseLost, ReadTxn, SqliteCorpusStore, WriteTxn

log = logging.getLogger("retrellysrag.storage.jobs")

__all__ = [
    "CostClass",
    "JobFinal",
    "JobNotFound",
    "JobRecord",
    "JobState",
    "LeaseLost",
    "LeaseToken",
    "SlotProbe",
    "SqliteJobQueue",
    "peak_memory_bytes",
]

CostClass = Literal["free", "cpu-heavy", "paid", "delegated"]
JobState = Literal["queued", "running", "paused", "succeeded", "failed", "cancelled"]
FinalState = Literal["succeeded", "failed", "cancelled", "paused"]

_FINAL_STATES = ("succeeded", "failed", "cancelled")
_DEAD_LETTER_FIELDS = ("kind", "subject", "step", "error_code", "message", "attempts", "state")
MAX_MESSAGE_CHARS = 300  # a dead-letter message (MST-100 limit on messages)


class JobNotFound(LookupError):
    """No job has this id. The engine maps it to `JOB_NOT_FOUND` (spec 13)."""


class JobFinal(RuntimeError):
    """The job is `succeeded`, `failed` or `cancelled` and never changes again (STO-164).
    The engine maps it to `JOB_FINAL` (spec 13)."""


@dataclass(frozen=True)
class LeaseToken:
    """What a held worker lease shows (STO-193). Task 17 issues it."""

    corpus_uid: str
    holder_id: str
    generation: int


@dataclass(frozen=True)
class JobRecord:
    """One `jobs` row with the corpus it belongs to and its dead-letter count (MST-090)."""

    job_id: str
    kind: str
    corpus_uid: str
    parameters: dict
    cost_class: CostClass
    state: JobState
    progress: dict | None
    estimate: dict | None
    result: dict | None
    dead_letter_count: int
    priority: int
    not_before: str | None
    control: str
    pause_reason: str | None
    lease_holder: str | None
    lease_generation: int | None
    attempts: int
    crash_resumes: int
    created_at: str
    started_at: str | None
    finished_at: str | None
    error_code: str | None
    notices: tuple[Notice, ...] = ()
    """Set by `SqliteJobQueue.get` only: `STO_CPU_HEAVY_WAIT` on a queued `cpu-heavy` job while
    no machine-wide slot is free (STO-163)."""


class SlotProbe(Protocol):
    """What `get` asks of the machine-wide slots (`CpuHeavySlots`, STO-163)."""

    def available(self) -> bool: ...


_COLUMNS = (
    "j.job_id, j.kind, j.parameters_json, j.cost_class, j.state, j.progress_json,"
    " j.estimate_json, j.result_json,"
    " (SELECT count(*) FROM dead_letters d WHERE d.job_id = j.job_id), j.priority, j.not_before,"
    " j.control, j.pause_reason, j.lease_holder, j.lease_generation, j.attempts,"
    " j.crash_resumes, j.created_at, j.started_at, j.finished_at, j.error_code"
)


def _loads(text: str | None) -> Any:
    return None if text is None else json.loads(text)


def peak_memory_bytes() -> int | None:
    """Peak resident memory of this process, or None where it cannot be read (MST-093).

    POSIX: `resource.getrusage` (kilobytes on Linux, bytes on macOS). Windows: `psutil`. It is
    the peak of the whole process since it started, not of one job.
    """
    try:
        if sys.platform == "win32":
            import psutil

            return int(psutil.Process().memory_info().peak_wset)
        import resource

        peak = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return peak if sys.platform == "darwin" else peak * 1024
    except (ImportError, AttributeError, OSError, ValueError):
        return None


class SqliteJobQueue:
    """`JobQueue` over the job tables of one corpus (without work items, which are M4)."""

    def __init__(
        self, store: SqliteCorpusStore, cfg: ConfigService, *, slots: SlotProbe | None = None
    ) -> None:
        self._store = store
        self._cfg = cfg
        self._slots = slots
        self._uid = store.record.corpus_uid
        snapshot = cfg.snapshot()
        # `takes_effect` is `restart`: read once, as the worker lease does.
        self._max_running = int(snapshot.get("data.worker.max_running_jobs"))  # type: ignore[arg-type]
        self._max_crash_resumes = int(snapshot.get("data.worker.max_crash_resumes"))  # type: ignore[arg-type]

    # --- helpers ---------------------------------------------------------------------------

    def _check_token(self, lease: LeaseToken) -> None:
        if lease.corpus_uid != self._uid:
            raise ValueError("the lease is for another corpus")

    def _row(self, txn: ReadTxn, job_id: str) -> JobRecord:
        rows = txn.query(f"SELECT {_COLUMNS} FROM jobs j WHERE j.job_id = ?", (job_id,))
        if not rows:
            raise JobNotFound(job_id)
        return self._record(rows[0])

    def _record(self, r: tuple) -> JobRecord:
        return JobRecord(
            job_id=r[0],
            kind=r[1],
            corpus_uid=self._uid,
            parameters=_loads(r[2]),
            cost_class=r[3],
            state=r[4],
            progress=_loads(r[5]),
            estimate=_loads(r[6]),
            result=_loads(r[7]),
            dead_letter_count=int(r[8]),
            priority=int(r[9]),
            not_before=r[10],
            control=r[11],
            pause_reason=r[12],
            lease_holder=r[13],
            lease_generation=r[14],
            attempts=int(r[15]),
            crash_resumes=int(r[16]),
            created_at=r[17],
            started_at=r[18],
            finished_at=r[19],
            error_code=r[20],
        )

    @staticmethod
    def _fenced(txn: WriteTxn, sql: str, params: tuple, lease: LeaseToken, job_id: str) -> None:
        """Run an UPDATE whose WHERE ends in the fence; zero rows is `LeaseLost` (STO-162)."""
        changed = txn.execute(
            sql + " WHERE job_id = ? AND state = 'running' AND lease_generation = ?",
            (*params, job_id, lease.generation),
        )
        if changed != 1:
            raise LeaseLost("the job is not running under this lease")

    def _write_report(self, txn: WriteTxn, job_id: str, report: dict) -> None:
        """Store the run report of MST-093; the dead-letter list comes from the table."""
        dead = txn.query(
            "SELECT kind, subject, step, error_code, message, attempts, state FROM dead_letters"
            " WHERE job_id = ? ORDER BY dead_letter_id",
            (job_id,),
        )
        full = dict(report)
        full.setdefault("counts", {})
        full.setdefault("timings", {})
        full.setdefault("tokens", {"input": 0, "output": 0})
        full.setdefault("cost_usd", 0.0)
        full.setdefault("peak_memory_bytes", peak_memory_bytes())
        full["dead_letters"] = [dict(zip(_DEAD_LETTER_FIELDS, d, strict=True)) for d in dead]
        txn.execute(
            "INSERT OR REPLACE INTO run_reports (job_id, report_json, created_at) VALUES (?, ?, ?)",
            (job_id, canonical_json(full), utc_now()),
        )

    # --- enqueue and read ------------------------------------------------------------------

    def enqueue(
        self,
        kind: str,
        parameters: dict,
        cost_class: CostClass,
        *,
        priority: int = 0,
        estimate: dict | None = None,
        not_before: str | None = None,
        needs_consent: bool = False,
        requested_by: str | None = None,
    ) -> JobRecord:
        """One short transaction; any process may call it (STO-160). A job that needs consent
        is `paused` with reason `consent` until `resume`."""
        job_id = new_id("job")
        state, reason = ("paused", "consent") if needs_consent else ("queued", None)
        with self._store.write(name="job.enqueue") as txn:
            txn.execute(
                "INSERT INTO jobs (job_id, kind, cost_class, state, parameters_json,"
                " estimate_json, created_at, priority, not_before, requested_by, pause_reason)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    job_id,
                    kind,
                    cost_class,
                    state,
                    canonical_json(parameters),
                    None if estimate is None else canonical_json(estimate),
                    utc_now(),
                    priority,
                    not_before,
                    requested_by,
                    reason,
                ),
            )
            record = self._row(txn, job_id)
        log.info("job enqueued: corpus_uid=%s job_id=%s kind=%s", self._uid, job_id, kind)
        return record

    def get(self, job_id: str) -> JobRecord:
        """The job. With a slot probe, a queued `cpu-heavy` job carries `STO_CPU_HEAVY_WAIT`
        while no slot is free (STO-163)."""
        with self._store.read() as txn:
            record = self._row(txn, job_id)
        if (
            self._slots is not None
            and record.state == "queued"
            and record.cost_class == "cpu-heavy"
            and not self._slots.available()
        ):
            wait = make_notice("STO_CPU_HEAVY_WAIT", corpus=self._store.record.corpus_id)
            record = replace(record, notices=(wait,))
        return record

    def list(self, *, states: Iterable[JobState] | None = None) -> list[JobRecord]:
        sql = f"SELECT {_COLUMNS} FROM jobs j"
        params: tuple = ()
        if states is not None:
            wanted = tuple(states)
            if not wanted:
                return []
            sql += f" WHERE j.state IN ({','.join('?' * len(wanted))})"
            params = wanted
        with self._store.read() as txn:
            rows = txn.query(sql + " ORDER BY j.created_at, j.job_id", params)
        return [self._record(r) for r in rows]

    # --- the runner's side -----------------------------------------------------------------

    def claim_next(self, lease: LeaseToken, *, skip_cpu_heavy: bool = False) -> JobRecord | None:
        """STO-161: the next due `queued` job by priority then creation, unless the corpus is
        at `data.worker.max_running_jobs`. `skip_cpu_heavy` leaves out the `cpu-heavy` class
        (the caller found no machine-wide slot, STO-163)."""
        self._check_token(lease)
        now = utc_now()
        with self._store.write(name="job.claim") as txn:
            (running,) = txn.query("SELECT count(*) FROM jobs WHERE state = 'running'")[0]
            if running >= self._max_running:
                return None
            heavy = " AND cost_class <> 'cpu-heavy'" if skip_cpu_heavy else ""
            rows = txn.query(
                "UPDATE jobs SET state = 'running', lease_holder = ?, lease_generation = ?,"
                " started_at = COALESCE(started_at, ?), attempts = attempts + 1"
                " WHERE job_id = (SELECT job_id FROM jobs WHERE state = 'queued'"
                " AND (not_before IS NULL OR not_before <= ?)" + heavy + " ORDER BY priority DESC,"
                " created_at, job_id LIMIT 1) RETURNING job_id",
                (lease.holder_id, lease.generation, now, now),
            )
            if not rows:
                return None
            record = self._row(txn, rows[0][0])
        log.info(
            "job claimed: corpus_uid=%s job_id=%s generation=%d", self._uid, record.job_id,
            lease.generation,
        )  # fmt: skip
        return record

    def checkpoint(
        self,
        lease: LeaseToken,
        job_id: str,
        unit_key: str,
        progress: dict,
        apply: Callable[[WriteTxn], None],
        *,
        epoch_reason: str | None = None,
    ) -> None:
        """One unit of work, one transaction (STO-162, MST-092).

        The fenced progress update runs first; zero rows raises `LeaseLost` and nothing is
        written. Then `apply(txn)` writes the unit's data, the `job_checkpoints` row is added
        and the epoch is raised with `epoch_reason` when one is given. A unit whose key is
        already done changes nothing (it still checks the fence).
        """
        self._check_token(lease)
        with self._store.write(name="job.checkpoint", lease=lease, content=True) as txn:
            done = txn.query(
                "SELECT 1 FROM job_checkpoints WHERE job_id = ? AND unit_key = ?",
                (job_id, unit_key),
            )
            if done:
                self._fenced(
                    txn, "UPDATE jobs SET progress_json = progress_json", (), lease, job_id
                )
                return
            self._fenced(
                txn,
                "UPDATE jobs SET progress_json = ?",
                (canonical_json(progress),),
                lease,
                job_id,
            )
            apply(txn)
            txn.execute(
                "INSERT INTO job_checkpoints (job_id, unit_key, done_at) VALUES (?, ?, ?)",
                (job_id, unit_key, utc_now()),
            )
            if epoch_reason is not None:
                self._store.bump_epoch(txn, epoch_reason)

    def done_units(self, job_id: str) -> set[str]:
        with self._store.read() as txn:
            rows = txn.query("SELECT unit_key FROM job_checkpoints WHERE job_id = ?", (job_id,))
        return {r[0] for r in rows}

    def control_requested(self, job_id: str) -> Literal["none", "pause", "cancel"]:
        with self._store.read() as txn:
            rows = txn.query("SELECT control FROM jobs WHERE job_id = ?", (job_id,))
        if not rows:
            raise JobNotFound(job_id)
        return rows[0][0]

    def should_preempt(self, lease: LeaseToken, job: JobRecord) -> bool:
        """STO-165: a due `queued` job of higher priority exists and the corpus is at its
        running limit."""
        self._check_token(lease)
        now = utc_now()
        with self._store.read() as txn:
            (running,) = txn.query("SELECT count(*) FROM jobs WHERE state = 'running'")[0]
            if running < self._max_running:
                return False
            higher = txn.query(
                "SELECT 1 FROM jobs WHERE state = 'queued' AND priority > ?"
                " AND (not_before IS NULL OR not_before <= ?) LIMIT 1",
                (job.priority, now),
            )
        return bool(higher)

    def requeue(self, lease: LeaseToken, job_id: str) -> None:
        """Preemption and release (STO-165): back to `queued`; `crash_resumes` is untouched."""
        self._check_token(lease)
        with self._store.write(name="job.requeue") as txn:
            self._fenced(
                txn,
                "UPDATE jobs SET state = 'queued', lease_holder = NULL, lease_generation = NULL",
                (),
                lease,
                job_id,
            )
        log.info("job requeued: corpus_uid=%s job_id=%s", self._uid, job_id)

    def finish(
        self,
        lease: LeaseToken,
        job_id: str,
        state: FinalState,
        *,
        result: dict | None,
        report: dict,
        error_code: str | None = None,
        pause_reason: str | None = None,
    ) -> None:
        """Move a running job to `state` and write its run report in the same transaction
        (STO-168, MST-093). `succeeded` deletes the checkpoints; the other states keep them.
        `paused` clears the lease and the control request and leaves `finished_at` empty; the
        lease columns of a job in a final state keep the last holder and generation."""
        self._check_token(lease)
        message = _error_message(error_code)
        paused = state == "paused"
        with self._store.write(name="job.finish") as txn:
            self._fenced(
                txn,
                "UPDATE jobs SET state = ?, finished_at = ?, result_json = ?, error_code = ?,"
                " error_message = ?, pause_reason = ?, control = 'none'"
                + (", lease_holder = NULL, lease_generation = NULL" if paused else ""),
                (
                    state,
                    None if paused else utc_now(),
                    None if result is None else canonical_json(result),
                    error_code,
                    message,
                    pause_reason if paused else None,
                ),
                lease,
                job_id,
            )
            self._write_report(txn, job_id, report)
            if state == "succeeded":
                txn.execute("DELETE FROM job_checkpoints WHERE job_id = ?", (job_id,))
        log.info("job finished: corpus_uid=%s job_id=%s state=%s", self._uid, job_id, state)

    def requeue_orphaned(self, lease: LeaseToken) -> list[str]:
        """STO-166: a new holder sets every `running` job of an older generation `queued`
        with `crash_resumes` + 1; one that reaches `data.worker.max_crash_resumes` becomes
        `failed` with `STO_JOB_CRASH_LOOP`. Returns the ids it moved."""
        self._check_token(lease)
        moved: list[str] = []
        now = utc_now()
        message = _error_message("STO_JOB_CRASH_LOOP")
        with self._store.write(name="job.recover") as txn:
            rows = txn.query(
                "SELECT job_id, crash_resumes FROM jobs WHERE state = 'running'"
                " AND lease_generation < ? ORDER BY created_at, job_id",
                (lease.generation,),
            )
            for job_id, resumes in rows:
                if resumes + 1 >= self._max_crash_resumes:
                    txn.execute(
                        "UPDATE jobs SET state = 'failed', crash_resumes = crash_resumes + 1,"
                        " finished_at = ?, error_code = 'STO_JOB_CRASH_LOOP', error_message = ?,"
                        " control = 'none' WHERE job_id = ?",
                        (now, message, job_id),
                    )
                    self._write_report(txn, job_id, {})
                else:
                    txn.execute(
                        "UPDATE jobs SET state = 'queued', crash_resumes = crash_resumes + 1,"
                        " lease_holder = NULL, lease_generation = NULL WHERE job_id = ?",
                        (job_id,),
                    )
                moved.append(job_id)
        if moved:
            log.info("jobs recovered: corpus_uid=%s count=%d", self._uid, len(moved))
        return moved

    # --- control from any process ----------------------------------------------------------

    def set_control(self, job_id: str, control: Literal["pause", "cancel"]) -> JobRecord:
        """STO-164. A `queued` job becomes `paused` or `cancelled` at once; a `running` one
        keeps running and gets the request, which the runner reads at its next checkpoint
        (`cancel` is never downgraded to `pause`). A `paused` job can be cancelled at once
        (D-058: a denied approval cancels the job waiting paused). A finished job raises
        `JobFinal`."""
        if control not in ("pause", "cancel"):
            raise ValueError("control is 'pause' or 'cancel'")
        with self._store.write(name="job.control") as txn:
            job = self._row(txn, job_id)
            if job.state in _FINAL_STATES:
                raise JobFinal(job_id)
            if job.state == "running":
                if not (control == "pause" and job.control == "cancel"):
                    txn.execute("UPDATE jobs SET control = ? WHERE job_id = ?", (control, job_id))
            elif control == "cancel":
                txn.execute(
                    "UPDATE jobs SET state = 'cancelled', finished_at = ?, control = 'none',"
                    " pause_reason = NULL, wait_for = NULL WHERE job_id = ?",
                    (utc_now(), job_id),
                )
                self._write_report(txn, job_id, {})
            elif job.state == "queued":
                txn.execute(
                    "UPDATE jobs SET state = 'paused', pause_reason = NULL, control = 'none'"
                    " WHERE job_id = ?",
                    (job_id,),
                )
            record = self._row(txn, job_id)
        log.info("job control: corpus_uid=%s job_id=%s control=%s", self._uid, job_id, control)
        return record

    def resume(self, job_id: str) -> JobRecord:
        """STO-164: a `paused` job becomes `queued`; a request to pause a running job is
        withdrawn. A queued or running job with nothing to withdraw is returned as it is."""
        with self._store.write(name="job.resume") as txn:
            job = self._row(txn, job_id)
            if job.state in _FINAL_STATES:
                raise JobFinal(job_id)
            if job.state == "paused":
                txn.execute(
                    "UPDATE jobs SET state = 'queued', pause_reason = NULL, wait_for = NULL,"
                    " control = 'none' WHERE job_id = ?",
                    (job_id,),
                )
            elif job.state == "running" and job.control == "pause":
                txn.execute("UPDATE jobs SET control = 'none' WHERE job_id = ?", (job_id,))
            record = self._row(txn, job_id)
        return record

    # --- dead letters ----------------------------------------------------------------------

    def record_failure(
        self,
        *,
        kind: Literal["document", "work_item", "artifact"],
        subject: str,
        step: str,
        error_code: str,
        message: str,
        job_id: str,
        source_id: str | None = None,
        source_version_id: str | None = None,
    ) -> None:
        """STO-167: a repeat failure of the same (`kind`, `subject`, `step`) updates the row
        (`attempts`, `message`, `last_seen_at`, `job_id`) instead of adding one. A resolved row
        opens again counting from one; a dismissed row stays dismissed. `message` is cut to 300
        characters and must hold no document text (MST-100)."""
        now = utc_now()
        with self._store.write(name="job.dead_letter") as txn:
            txn.execute(
                "INSERT INTO dead_letters (kind, subject, source_id, source_version_id, step,"
                " error_code, message, attempts, job_id, first_seen_at, last_seen_at, state)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, 'open')"
                " ON CONFLICT (kind, subject, step) DO UPDATE SET"
                " attempts = CASE WHEN state = 'resolved' THEN 1 ELSE attempts + 1 END,"
                " first_seen_at = CASE WHEN state = 'resolved' THEN excluded.first_seen_at"
                " ELSE first_seen_at END,"
                " state = CASE WHEN state = 'dismissed' THEN 'dismissed' ELSE 'open' END,"
                " error_code = excluded.error_code, message = excluded.message,"
                " job_id = excluded.job_id, last_seen_at = excluded.last_seen_at,"
                " source_id = COALESCE(excluded.source_id, source_id),"
                " source_version_id = COALESCE(excluded.source_version_id, source_version_id)",
                (
                    kind,
                    subject,
                    source_id,
                    source_version_id,
                    step,
                    error_code,
                    message[:MAX_MESSAGE_CHARS],
                    job_id,
                    now,
                    now,
                ),
            )

    def resolve_subject(self, kind: str, subject: str) -> None:
        """A later success for the subject sets its open rows `resolved` (STO-167)."""
        with self._store.write(name="job.resolve") as txn:
            txn.execute(
                "UPDATE dead_letters SET state = 'resolved'"
                " WHERE kind = ? AND subject = ? AND state = 'open'",
                (kind, subject),
            )

    # --- retention -------------------------------------------------------------------------

    def purge_finished(self, older_than: str) -> int:
        """STO-168: delete `succeeded` and `cancelled` jobs finished before `older_than`, and
        `failed` ones finished before `older_than` minus `data.jobs.retention_days` (kept twice
        as long when the caller passes now minus `retention_days`), with their checkpoints and
        run reports. Returns the number of jobs deleted. Dead letters are a list across runs
        and stay."""
        days = int(self._cfg.snapshot().get("data.jobs.retention_days"))  # type: ignore[arg-type]
        failed_cutoff = to_utc_text(parse_utc_text(older_than) - timedelta(days=days))
        with self._store.write(name="job.purge") as txn:
            rows = txn.query(
                "SELECT job_id FROM jobs WHERE finished_at IS NOT NULL AND"
                " ((state IN ('succeeded', 'cancelled') AND finished_at < ?)"
                " OR (state = 'failed' AND finished_at < ?))",
                (older_than, failed_cutoff),
            )
            for (job_id,) in rows:
                for table in ("job_checkpoints", "run_reports", "jobs"):
                    txn.execute(f"DELETE FROM {table} WHERE job_id = ?", (job_id,))
        log.info("finished jobs purged: corpus_uid=%s count=%d", self._uid, len(rows))
        return len(rows)


def _error_message(code: str | None) -> str | None:
    """The catalog message of `code`, or None when it has none (a code of another subsystem)."""
    if code is None:
        return None
    try:
        return render_message(lookup(code).message, {})[:MAX_MESSAGE_CHARS]
    except LookupError:
        return None
