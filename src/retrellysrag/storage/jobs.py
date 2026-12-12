"""The job queue of one corpus: jobs, checkpoints, dead letters, run reports (spec 02, section 12).

* Enqueue and control need no lease (STO-053, STO-160, STO-164).
* Every write the runner makes, dead letters included, is a lease-carrying write
  (`write(lease=...)` of the corpus store): the lease check, then the corpus fence inside the
  transaction (STO-197). A runner's
  write to a job also checks `state = 'running' AND lease_generation = ?` (STO-162). Either
  refusal raises `LeaseLost`, so a holder that was taken over writes nothing (STO-195).
* `requeue_orphaned` is the transaction of acquire step 6: it raises the fence to the new
  generation and recovers the jobs of older ones (STO-166, STO-190). A fence already at that
  generation or above means this process lost the lease.
* When a job leaves `running` without finishing (recovery, preemption, release), a pending
  `control` takes effect in the same transaction: `cancel` cancels it, `pause` pauses it with
  the reason the request recorded (STO-164).
* `LeaseLost` is the class of `corpus.py`; `LeaseToken` here is a frozen dataclass that
  satisfies the `LeaseToken` protocol of that module.
* `enqueue_in` writes a job in a write transaction the caller holds and opens none of its own;
  `find_present_in` reads in the caller's transaction (STO-160, spec 04 section 5.3). Both
  enqueue forms start a job `paused` for `consent` or `deferred` and store the consent fields
  as given; a programming error in the arguments (`ValueError`) is raised before any statement.
* A checkpoint may carry a JSON-object detail, read back by `unit_detail` and `unit_details`
  (STO-162); a document failure carries its hash and processing fingerprint (STO-167).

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
from retrellysrag.model.ids import ID_PATTERNS, canonical_json, new_id
from retrellysrag.model.notices import Notice, make_notice
from retrellysrag.model.timefmt import parse_utc_text, to_utc_text, utc_now
from retrellysrag.storage.corpus import (
    FENCE_KEY,
    Exempt,
    LeaseLost,
    ReadTxn,
    SqliteCorpusStore,
    WriteTxn,
)

log = logging.getLogger("retrellysrag.storage.jobs")

__all__ = [
    "CostClass",
    "JobFinal",
    "JobNotFound",
    "JobRecord",
    "JobState",
    "LeaseLost",
    "LeaseToken",
    "PRIORITY_BACKGROUND",
    "PRIORITY_NORMAL",
    "SlotProbe",
    "SqliteJobQueue",
    "peak_memory_bytes",
    "row_estimate",
]

CostClass = Literal["free", "cpu-heavy", "paid", "delegated"]
JobState = Literal["queued", "running", "paused", "succeeded", "failed", "cancelled"]
FinalState = Literal["succeeded", "failed", "cancelled", "paused"]

PRIORITY_NORMAL = 0
"""The default job priority (spec 02 section 12)."""
PRIORITY_BACKGROUND = -10
"""Maintenance work a person did not ask for, such as `rebuild_vector_file` (TIR-028)."""


def row_estimate(rows: int, batch_rows: int) -> dict:
    """The estimate of a job that reads `rows` rows in batches of `batch_rows` (TIR-028): one
    item per batch. A batch size below 1 counts as 1 (the configuration accepts 0, R1-F8)."""
    rows = max(0, int(rows))
    batch = max(1, int(batch_rows))
    return {"items": -(-rows // batch), "rows": rows, "basis": "row_count"}


_FINAL_STATES = ("succeeded", "failed", "cancelled")
USER_PAUSE_REASON = "deferred"  # the reason a pause request records (OPS-015, STO-164)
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
    busy_s: float = 0.0
    """Busy time since the last committed unit (STO-347): what busy requeues added."""
    consent_ref: str | None = None
    """The consent the job runs under (OPS-030), stored as given (STO-160)."""
    wait_for: str | None = None
    """What a job `paused` for `consent` waits on (`cost`, `overrun`, ...; OPS-089)."""
    approval_id: str | None = None
    """The pending approval a job `paused` for `consent` waits on (STO-160)."""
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
    " j.crash_resumes, j.created_at, j.started_at, j.finished_at, j.error_code, j.busy_s,"
    " j.consent_ref, j.wait_for, j.approval_id"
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


def _claimable(skip_cpu_heavy: bool, kinds: tuple[str, ...] | None) -> tuple[str, tuple]:
    """The claim's filters of STO-161 beyond `state` and `not_before`: the `cpu-heavy` class
    when no slot is free, and the kinds the process has a handler for (None: any kind)."""
    sql = " AND (? = 0 OR cost_class <> 'cpu-heavy')"
    params: tuple = (1 if skip_cpu_heavy else 0,)
    if kinds is not None:
        sql += f" AND kind IN ({','.join('?' * len(kinds))})"
        params += kinds
    return sql, params


def _kinds(kinds: Iterable[str] | None) -> tuple[str, ...] | None:
    return None if kinds is None else tuple(dict.fromkeys(kinds))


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
            busy_s=float(r[21]),
            consent_ref=r[22],
            wait_for=r[23],
            approval_id=r[24],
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

    def _insert_job(
        self,
        txn: WriteTxn,
        kind: str,
        parameters: dict,
        cost_class: CostClass,
        *,
        priority: int,
        estimate: dict | None,
        not_before: str | None,
        needs_consent: bool,
        deferred: bool,
        job_id: str | None,
        consent_ref: str | None,
        wait_for: str | None,
        approval_id: str | None,
        requested_by: str | None,
    ) -> str:
        """The `jobs` row both enqueue forms write (STO-160). `_check_start` has checked the
        arguments, so a refusal here is a database error."""
        job_id = job_id if job_id is not None else new_id("job")
        state, reason = _start_state(needs_consent, deferred)
        txn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, parameters_json,"
            " estimate_json, created_at, priority, not_before, requested_by, pause_reason,"
            " consent_ref, wait_for, approval_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                consent_ref,
                wait_for,
                approval_id,
            ),
        )
        return job_id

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
        deferred: bool = False,
        job_id: str | None = None,
        consent_ref: str | None = None,
        wait_for: str | None = None,
        approval_id: str | None = None,
    ) -> JobRecord:
        """One short transaction; any process may call it (STO-160).

        The caller passes `needs_consent` for a `paid` or `delegated` job and for a `cpu-heavy`
        job whose consent request answered `pending`: the job starts `paused` with reason
        `consent` and runs after an approval. `deferred` starts it `paused` with reason
        `deferred` (ING-290, OPS-015) until `resume`; with both, the reason is `consent`.
        `job_id` (default: a new one) names a job a consent request named first; `consent_ref`,
        `wait_for` and `approval_id` are stored as given. `wait_for` or `approval_id` without
        `needs_consent`, or a `job_id` that is not one, raises `ValueError` and writes no row."""
        _check_start(needs_consent, job_id, wait_for, approval_id)
        with self._store.write(name="job.enqueue") as txn:
            job_id = self._insert_job(
                txn,
                kind,
                parameters,
                cost_class,
                priority=priority,
                estimate=estimate,
                not_before=not_before,
                needs_consent=needs_consent,
                deferred=deferred,
                job_id=job_id,
                consent_ref=consent_ref,
                wait_for=wait_for,
                approval_id=approval_id,
                requested_by=requested_by,
            )
            record = self._row(txn, job_id)
        log.info("job enqueued: corpus_uid=%s job_id=%s kind=%s", self._uid, job_id, kind)
        return record

    def enqueue_in(
        self,
        txn: WriteTxn,
        kind: str,
        parameters: dict,
        cost_class: CostClass,
        *,
        priority: int = 0,
        estimate: dict | None = None,
        not_before: str | None = None,
        needs_consent: bool = False,
        deferred: bool = False,
        job_id: str | None = None,
        consent_ref: str | None = None,
        wait_for: str | None = None,
        approval_id: str | None = None,
        requested_by: str | None = None,
    ) -> str:
        """`enqueue` inside a write transaction the caller holds (STO-160): the same row and
        the same rules, no transaction of its own, so the job commits with the caller's other
        writes or not at all. For the lease holder the transaction is a fenced one (STO-197).
        Returns the `job_id`. A read transaction is refused with `TypeError`."""
        if not isinstance(txn, WriteTxn):
            raise TypeError("enqueue_in needs the transaction of a write()")
        _check_start(needs_consent, job_id, wait_for, approval_id)
        job_id = self._insert_job(
            txn,
            kind,
            parameters,
            cost_class,
            priority=priority,
            estimate=estimate,
            not_before=not_before,
            needs_consent=needs_consent,
            deferred=deferred,
            job_id=job_id,
            consent_ref=consent_ref,
            wait_for=wait_for,
            approval_id=approval_id,
            requested_by=requested_by,
        )
        # No info line: the row commits with the caller, who may roll it back (STO-160).
        log.debug(
            "job row written in the caller's transaction: corpus_uid=%s job_id=%s kind=%s",
            self._uid,
            job_id,
            kind,
        )
        return job_id

    def find_present_in(
        self, txn: ReadTxn | WriteTxn, kind: str, *, fingerprint: str
    ) -> str | None:
        """A job of `kind` whose parameter `fingerprint` is the given one and that is present:
        `queued`, or `paused` for any reason, with no `cancel` pending. A `running` job is not
        present, since its bound takes no newer work (spec 04 section 5.3, write step 1).
        Reads in the caller's transaction, so a job it wrote earlier is found. None when no
        such job exists; of several, the oldest."""
        rows = txn.query(
            "SELECT job_id FROM jobs WHERE kind = ? AND state IN ('queued', 'paused')"
            " AND control <> 'cancel' AND json_extract(parameters_json, '$.fingerprint') = ?"
            " ORDER BY created_at, job_id LIMIT 1",
            (kind, fingerprint),
        )
        return None if not rows else str(rows[0][0])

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

    def claim_next(
        self,
        lease: LeaseToken,
        *,
        skip_cpu_heavy: bool = False,
        kinds: Iterable[str] | None = None,
    ) -> JobRecord | None:
        """STO-161: the next due `queued` job by priority then creation, unless the corpus is
        at `data.worker.max_running_jobs`. A lease-carrying write: a generation that is not the
        corpus fence's raises `LeaseLost` (STO-197). `skip_cpu_heavy` leaves out the
        `cpu-heavy` class (the caller found no machine-wide slot, STO-163). `kinds` lists the
        kinds the caller has a handler for, so other kinds stay `queued`; an empty list claims
        nothing. None (any kind) is for callers that are not a handler table, such as tests."""
        self._check_token(lease)
        handled = _kinds(kinds)
        now = utc_now()
        with self._store.write(name="job.claim", lease=lease) as txn:
            if handled == ():
                return None
            (running,) = txn.query("SELECT count(*) FROM jobs WHERE state = 'running'")[0]
            if running >= self._max_running:
                return None
            filters, params = _claimable(skip_cpu_heavy, handled)
            rows = txn.query(
                "UPDATE jobs SET state = 'running', lease_holder = ?, lease_generation = ?,"
                " started_at = COALESCE(started_at, ?), attempts = attempts + 1"
                " WHERE job_id = (SELECT job_id FROM jobs WHERE state = 'queued'"
                " AND (not_before IS NULL OR not_before <= ?)"
                + filters
                + " ORDER BY priority DESC, created_at, job_id LIMIT 1) RETURNING job_id",
                (lease.holder_id, lease.generation, now, now, *params),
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
        exempt: Exempt | None = None,
        detail: dict | None = None,
    ) -> None:
        """One unit of work, one transaction (STO-162, MST-092).

        The corpus fence (STO-197), then the fenced progress update run first; a refusal
        raises `LeaseLost` and nothing is written. Then `apply(txn)` writes the unit's data, the
        `job_checkpoints` row is added with `detail` (a JSON object, or None) and the epoch is
        raised with `epoch_reason` when one is given. A unit whose key is already done changes
        nothing, its detail included (it still checks the fence). A detail that is not a JSON
        object raises `ValueError` before anything is written. `exempt="document"` declares the
        unit a document commit, which may run past the write bound (STO-051).
        """
        self._check_token(lease)
        if detail is not None and not isinstance(detail, dict):
            raise ValueError("a unit's detail is a JSON object (a dict) or None")
        detail_json = None if detail is None else canonical_json(detail)
        with self._store.write(
            name="job.checkpoint", lease=lease, content=True, exempt=exempt
        ) as txn:
            done = txn.query(
                "SELECT 1 FROM job_checkpoints WHERE job_id = ? AND unit_key = ?",
                (job_id, unit_key),
            )
            if done:
                self._fenced(
                    txn, "UPDATE jobs SET progress_json = progress_json", (), lease, job_id
                )
                return
            # A committed unit ends the job's busy time (STO-347).
            self._fenced(
                txn,
                "UPDATE jobs SET progress_json = ?, busy_s = 0",
                (canonical_json(progress),),
                lease,
                job_id,
            )
            apply(txn)
            txn.execute(
                "INSERT INTO job_checkpoints (job_id, unit_key, done_at, detail_json)"
                " VALUES (?, ?, ?, ?)",
                (job_id, unit_key, utc_now(), detail_json),
            )
            if epoch_reason is not None:
                self._store.bump_epoch(txn, epoch_reason)

    def done_units(self, job_id: str) -> set[str]:
        with self._store.read() as txn:
            rows = txn.query("SELECT unit_key FROM job_checkpoints WHERE job_id = ?", (job_id,))
        return {r[0] for r in rows}

    def unit_detail(self, job_id: str, unit_key: str) -> dict | None:
        """The detail of a done unit; None for a unit that is not done or has none (STO-162)."""
        with self._store.read() as txn:
            rows = txn.query(
                "SELECT detail_json FROM job_checkpoints WHERE job_id = ? AND unit_key = ?",
                (job_id, unit_key),
            )
        return None if not rows else _loads(rows[0][0])

    def unit_details(self, job_id: str, key_prefix: str) -> list[tuple[str, dict | None]]:
        """The key and detail (None when it has none) of every done unit of the job whose key
        starts with `key_prefix`, matched as text, case and all, never as a pattern; in no
        stated order (STO-162). Units committed by earlier runs of the job are included."""
        with self._store.read() as txn:
            rows = txn.query(
                "SELECT unit_key, detail_json FROM job_checkpoints"
                " WHERE job_id = ? AND substr(unit_key, 1, length(?)) = ?",
                (job_id, key_prefix, key_prefix),
            )
        return [(str(key), _loads(detail)) for key, detail in rows]

    def control_requested(self, job_id: str) -> Literal["none", "pause", "cancel"]:
        with self._store.read() as txn:
            rows = txn.query("SELECT control FROM jobs WHERE job_id = ?", (job_id,))
        if not rows:
            raise JobNotFound(job_id)
        return rows[0][0]

    def should_preempt(
        self,
        lease: LeaseToken,
        job: JobRecord,
        *,
        skip_cpu_heavy: bool = False,
        kinds: Iterable[str] | None = None,
    ) -> bool:
        """STO-165: the corpus is at its running limit and a due `queued` job of higher
        priority exists that the next claim could take: it passes the claim's filters with the
        slot state (`skip_cpu_heavy`) and the handled `kinds` the caller passes (STO-161)."""
        self._check_token(lease)
        handled = _kinds(kinds)
        if handled == ():
            return False
        now = utc_now()
        filters, params = _claimable(skip_cpu_heavy, handled)
        with self._store.read() as txn:
            (running,) = txn.query("SELECT count(*) FROM jobs WHERE state = 'running'")[0]
            if running < self._max_running:
                return False
            higher = txn.query(
                "SELECT 1 FROM jobs WHERE state = 'queued' AND priority > ?"
                " AND (not_before IS NULL OR not_before <= ?)" + filters + " LIMIT 1",
                (job.priority, now, *params),
            )
        return bool(higher)

    def _running_control(self, txn: WriteTxn, lease: LeaseToken, job_id: str) -> str:
        """The `control` of a job running under `lease`; `LeaseLost` when it is not (STO-162)."""
        rows = txn.query(
            "SELECT control FROM jobs WHERE job_id = ? AND state = 'running'"
            " AND lease_generation = ?",
            (job_id, lease.generation),
        )
        if not rows:
            raise LeaseLost("the job is not running under this lease")
        return str(rows[0][0])

    def _cancel(self, txn: WriteTxn, job_id: str, report: dict) -> None:
        """Apply a pending `cancel`: a final state with its run report (STO-164, STO-168)."""
        txn.execute(
            "UPDATE jobs SET state = 'cancelled', finished_at = ?, control = 'none',"
            " pause_reason = NULL, wait_for = NULL WHERE job_id = ?",
            (utc_now(), job_id),
        )
        self._write_report(txn, job_id, report)

    def requeue(
        self,
        lease: LeaseToken,
        job_id: str,
        *,
        not_before: str | None = None,
        busy_s: float | None = None,
        max_busy_s: float | None = None,
        report: dict | None = None,
    ) -> None:
        """Preemption and release (STO-165, spec 02 'Release'): the job leaves `running`
        without a crash, so `crash_resumes` is untouched. A pending control takes effect in the
        same transaction: `cancel` cancels the job, `pause` pauses it with the reason the
        request recorded; otherwise it is `queued` (STO-164). A lease-carrying write.

        `not_before` (a UTC timestamp) keeps a `queued` job out of the claim until then, in
        the same write (STO-161's `not_before` filter): the worker's requeue for `STO_DB_BUSY`,
        claimed at the next tick (STO-055). A later `not_before` already set is kept.

        `busy_s` marks the busy requeue of STO-347: the seconds it adds to `jobs.busy_s` (the
        run that ended busy plus the hold it sets). When the new total reaches `max_busy_s`
        the same write sets the job `failed` instead, with `STO_DB_BUSY`, a message naming the
        busy seconds and its run report; it keeps its checkpoints and records no dead letter.
        A pending control wins first and adds nothing. Without `busy_s` (preemption, release)
        `busy_s` is left as it is.

        `report` is the run report of the run that ended (MST-093: `timings.run_s`), written
        when this write ends the job: failed at the cap, or cancelled by a pending `cancel`.
        Without it those writes store an empty report."""
        self._check_token(lease)
        if busy_s is not None and not busy_s >= 0:
            raise ValueError("busy_s is a number of seconds, at least 0")
        failed_after: float | None = None
        with self._store.write(name="job.requeue", lease=lease) as txn:
            control = self._running_control(txn, lease, job_id)
            total: float | None = None
            if control == "none" and busy_s is not None:
                rows = txn.query("SELECT busy_s FROM jobs WHERE job_id = ?", (job_id,))
                total = float(rows[0][0]) + float(busy_s)
            if control == "cancel":
                self._cancel(txn, job_id, report or {})
                outcome = "cancelled"
            elif control == "pause":
                txn.execute(
                    "UPDATE jobs SET state = 'paused', control = 'none',"
                    " pause_reason = COALESCE(pause_reason, ?), lease_holder = NULL,"
                    " lease_generation = NULL WHERE job_id = ?",
                    (USER_PAUSE_REASON, job_id),
                )
                outcome = "paused"
            elif total is not None and max_busy_s is not None and total >= max_busy_s:
                # STO-347: the job stayed busy too long. A final state; the lease columns keep
                # the last holder, and the checkpoints stay (STO-162).
                txn.execute(
                    "UPDATE jobs SET state = 'failed', finished_at = ?, busy_s = ?,"
                    " error_code = 'STO_DB_BUSY', error_message = ?, control = 'none',"
                    " pause_reason = NULL WHERE job_id = ?",
                    (utc_now(), total, _busy_message(total, max_busy_s), job_id),
                )
                self._write_report(txn, job_id, report or {})
                outcome = "failed"
                failed_after = total
            elif total is not None:
                txn.execute(
                    "UPDATE jobs SET state = 'queued', lease_holder = NULL,"
                    " lease_generation = NULL, busy_s = ?, not_before = CASE WHEN ? IS NOT NULL"
                    " AND (not_before IS NULL OR not_before < ?) THEN ? ELSE not_before END"
                    " WHERE job_id = ?",
                    (total, not_before, not_before, not_before, job_id),
                )
                outcome = "queued"
            else:
                txn.execute(
                    "UPDATE jobs SET state = 'queued', lease_holder = NULL,"
                    " lease_generation = NULL, not_before = CASE WHEN ? IS NOT NULL AND"
                    " (not_before IS NULL OR not_before < ?) THEN ? ELSE not_before END"
                    " WHERE job_id = ?",
                    (not_before, not_before, not_before, job_id),
                )
                outcome = "queued"
        if failed_after is not None:
            log.warning(
                "job failed, the corpus stayed busy: corpus_uid=%s job_id=%s busy_s=%d"
                " code=STO_DB_BUSY",
                self._uid,
                job_id,
                int(failed_after),
            )
        log.info("job requeued: corpus_uid=%s job_id=%s state=%s", self._uid, job_id, outcome)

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
        (STO-168, MST-093). A lease-carrying write (STO-197). `succeeded` deletes the
        checkpoints; the other states keep them. `paused` clears the lease and the control
        request, leaves `finished_at` empty and keeps `pause_reason`: the one given (`disk`,
        STO-288), else the one the pause request recorded (STO-164); with a `cancel` pending
        the job is cancelled instead. A final state resets `control` and `pause_reason`. The
        lease columns of a job in a final state keep the last holder and generation."""
        self._check_token(lease)
        message = _error_message(error_code)
        with self._store.write(name="job.finish", lease=lease) as txn:
            control = self._running_control(txn, lease, job_id)
            if state == "paused" and control == "cancel":
                self._cancel(txn, job_id, report)
                state = "cancelled"
            elif state == "paused":
                txn.execute(
                    "UPDATE jobs SET state = 'paused', finished_at = NULL, result_json = ?,"
                    " error_code = ?, error_message = ?, control = 'none',"
                    " pause_reason = COALESCE(?, pause_reason, ?), lease_holder = NULL,"
                    " lease_generation = NULL WHERE job_id = ?",
                    (
                        None if result is None else canonical_json(result),
                        error_code,
                        message,
                        pause_reason,
                        USER_PAUSE_REASON,
                        job_id,
                    ),
                )
                self._write_report(txn, job_id, report)
            else:
                txn.execute(
                    "UPDATE jobs SET state = ?, finished_at = ?, result_json = ?, error_code = ?,"
                    " error_message = ?, pause_reason = NULL, control = 'none' WHERE job_id = ?",
                    (
                        state,
                        utc_now(),
                        None if result is None else canonical_json(result),
                        error_code,
                        message,
                        job_id,
                    ),
                )
                self._write_report(txn, job_id, report)
                if state == "succeeded":
                    txn.execute("DELETE FROM job_checkpoints WHERE job_id = ?", (job_id,))
        log.info("job finished: corpus_uid=%s job_id=%s state=%s", self._uid, job_id, state)

    def requeue_orphaned(self, lease: LeaseToken) -> list[str]:
        """The transaction of acquire step 6 (STO-190, STO-197, STO-166).

        First the fence raise: a missing `lease_generation` row is inserted with the highest
        `jobs.lease_generation` (0 if none), then raised to the lease's generation. If it is
        already that or higher, nothing changes and `LeaseLost` is raised: this process lost
        the lease (STO-195). Then recovery: every `running` job of an older generation gets
        `crash_resumes` + 1 and leaves `running`. A pending `cancel` cancels it (even at the
        crash limit); one that reaches `data.worker.max_crash_resumes` fails with
        `STO_JOB_CRASH_LOOP`; a pending `pause` pauses it with its recorded reason; any other
        is `queued`. Returns the ids it moved."""
        self._check_token(lease)
        generation = int(lease.generation)
        moved: list[str] = []
        now = utc_now()
        message = _error_message("STO_JOB_CRASH_LOOP")
        with self._store.write(name="job.recover") as txn:
            if not txn.query("SELECT 1 FROM corpus_meta WHERE key = ?", (FENCE_KEY,)):
                (top,) = txn.query("SELECT COALESCE(MAX(lease_generation), 0) FROM jobs")[0]
                txn.execute(
                    "INSERT INTO corpus_meta (key, value) VALUES (?, ?)", (FENCE_KEY, str(top))
                )
            raised = txn.execute(
                "UPDATE corpus_meta SET value = ? WHERE key = ? AND CAST(value AS INTEGER) < ?",
                (str(generation), FENCE_KEY, generation),
            )
            if raised != 1:
                (stored,) = txn.query("SELECT value FROM corpus_meta WHERE key = ?", (FENCE_KEY,))[
                    0
                ]
                log.warning(
                    "fence not raised: corpus_uid=%s generation=%d stored=%s",
                    self._uid,
                    generation,
                    stored,
                )
                raise LeaseLost("the corpus fence is at this generation or above")
            rows = txn.query(
                "SELECT job_id, crash_resumes, control FROM jobs WHERE state = 'running'"
                " AND lease_generation < ? ORDER BY created_at, job_id",
                (generation,),
            )
            for job_id, resumes, control in rows:
                txn.execute(
                    "UPDATE jobs SET crash_resumes = crash_resumes + 1 WHERE job_id = ?",
                    (job_id,),
                )
                if control == "cancel":
                    self._cancel(txn, job_id, {})
                elif resumes + 1 >= self._max_crash_resumes:
                    txn.execute(
                        "UPDATE jobs SET state = 'failed', finished_at = ?,"
                        " error_code = 'STO_JOB_CRASH_LOOP', error_message = ?, control = 'none',"
                        " pause_reason = NULL WHERE job_id = ?",
                        (now, message, job_id),
                    )
                    self._write_report(txn, job_id, {})
                elif control == "pause":
                    txn.execute(
                        "UPDATE jobs SET state = 'paused', control = 'none',"
                        " pause_reason = COALESCE(pause_reason, ?), lease_holder = NULL,"
                        " lease_generation = NULL WHERE job_id = ?",
                        (USER_PAUSE_REASON, job_id),
                    )
                else:
                    txn.execute(
                        "UPDATE jobs SET state = 'queued', lease_holder = NULL,"
                        " lease_generation = NULL WHERE job_id = ?",
                        (job_id,),
                    )
                moved.append(job_id)
        if moved:
            log.info("jobs recovered: corpus_uid=%s count=%d", self._uid, len(moved))
        return moved

    def requeue_after_open_failure(
        self,
        lease: LeaseToken,
        job_id: str,
        *,
        message: str,
        subject_kind: str | None = None,
        subject: str | None = None,
    ) -> JobState:
        """A running job whose unit stopped because its database could not be opened within
        the budget of STO-341 (`STO_DB_BUSY` with `detail.reason = open_failed`): a failed
        attempt, written by the runner at its next successful open.

        One fenced write (STO-197): the job must be `running` under `lease`, else `LeaseLost`
        and nothing changes. `crash_resumes` gains 1 (the one change to it besides recovery,
        STO-166). When the subject is a document, work item or artifact it is first recorded
        on the dead-letter list with step `open` and code `STO_DB_BUSY` (STO-167). Then, as in
        recovery: a pending `cancel` cancels the job even at the crash limit; a job whose
        `crash_resumes` reaches `data.worker.max_crash_resumes` fails with `STO_DB_BUSY` and
        `message` and its run report (STO-168); a pending `pause` pauses it with its recorded
        reason (STO-164); any other is `queued`. Returns the new state.
        """
        self._check_token(lease)
        if (subject_kind is None) != (subject is None):
            raise ValueError("subject_kind and subject are given together")
        text = message[:MAX_MESSAGE_CHARS]
        now = utc_now()
        with self._store.write(name="job.open_failure", lease=lease, content=True) as txn:
            control = self._running_control(txn, lease, job_id)
            if subject_kind in ("document", "work_item", "artifact"):
                # STO-167: the upsert of `record_failure`, in this transaction.
                txn.execute(
                    "INSERT INTO dead_letters (kind, subject, step, error_code, message,"
                    " attempts, job_id, first_seen_at, last_seen_at, state)"
                    " VALUES (?, ?, 'open', 'STO_DB_BUSY', ?, 1, ?, ?, ?, 'open')"
                    " ON CONFLICT (kind, subject, step) DO UPDATE SET"
                    " attempts = CASE WHEN state = 'resolved' THEN 1 ELSE attempts + 1 END,"
                    " first_seen_at = CASE WHEN state = 'resolved' THEN excluded.first_seen_at"
                    " ELSE first_seen_at END,"
                    " state = CASE WHEN state = 'dismissed' THEN 'dismissed' ELSE 'open' END,"
                    " error_code = excluded.error_code, message = excluded.message,"
                    " job_id = excluded.job_id, last_seen_at = excluded.last_seen_at",
                    (subject_kind, subject, text, job_id, now, now),
                )
            rows = txn.query(
                "UPDATE jobs SET crash_resumes = crash_resumes + 1 WHERE job_id = ?"
                " RETURNING crash_resumes",
                (job_id,),
            )
            resumes = int(rows[0][0])
            state: JobState
            if control == "cancel":
                self._cancel(txn, job_id, {})
                state = "cancelled"
            elif resumes >= self._max_crash_resumes:
                txn.execute(
                    "UPDATE jobs SET state = 'failed', finished_at = ?,"
                    " error_code = 'STO_DB_BUSY', error_message = ?, control = 'none',"
                    " pause_reason = NULL WHERE job_id = ?",
                    (now, text, job_id),
                )
                self._write_report(txn, job_id, {})
                state = "failed"
            elif control == "pause":
                txn.execute(
                    "UPDATE jobs SET state = 'paused', control = 'none',"
                    " pause_reason = COALESCE(pause_reason, ?), lease_holder = NULL,"
                    " lease_generation = NULL WHERE job_id = ?",
                    (USER_PAUSE_REASON, job_id),
                )
                state = "paused"
            else:
                txn.execute(
                    "UPDATE jobs SET state = 'queued', lease_holder = NULL,"
                    " lease_generation = NULL WHERE job_id = ?",
                    (job_id,),
                )
                state = "queued"
        log.info(
            "job requeued after an open failure: corpus_uid=%s job_id=%s state=%s crash_resumes=%d",
            self._uid,
            job_id,
            state,
            resumes,
        )
        return state

    # --- control from any process ----------------------------------------------------------

    def set_control(self, job_id: str, control: Literal["pause", "cancel"]) -> JobRecord:
        """STO-164. A `queued` job becomes `paused` or `cancelled` at once; a `running` one
        keeps running and gets the request, which the runner reads at its next checkpoint
        (`cancel` is never downgraded to `pause`). A pause, at once or as a request, records
        `pause_reason = 'deferred'` (OPS-015). A `paused` job can be cancelled at once (D-058:
        a denied approval cancels the job waiting paused). A finished job raises `JobFinal`."""
        if control not in ("pause", "cancel"):
            raise ValueError("control is 'pause' or 'cancel'")
        with self._store.write(name="job.control") as txn:
            job = self._row(txn, job_id)
            if job.state in _FINAL_STATES:
                raise JobFinal(job_id)
            if job.state == "running":
                if control == "cancel":  # replaces a pause request and its reason
                    txn.execute(
                        "UPDATE jobs SET control = 'cancel', pause_reason = NULL WHERE job_id = ?",
                        (job_id,),
                    )
                elif job.control != "cancel":  # the request records its reason (STO-164)
                    txn.execute(
                        "UPDATE jobs SET control = 'pause', pause_reason = ? WHERE job_id = ?",
                        (USER_PAUSE_REASON, job_id),
                    )
            elif control == "cancel":
                txn.execute(
                    "UPDATE jobs SET state = 'cancelled', finished_at = ?, control = 'none',"
                    " pause_reason = NULL, wait_for = NULL WHERE job_id = ?",
                    (utc_now(), job_id),
                )
                self._write_report(txn, job_id, {})
            elif job.state == "queued":
                txn.execute(
                    "UPDATE jobs SET state = 'paused', pause_reason = ?, control = 'none'"
                    " WHERE job_id = ?",
                    (USER_PAUSE_REASON, job_id),
                )
            record = self._row(txn, job_id)
        log.info("job control: corpus_uid=%s job_id=%s control=%s", self._uid, job_id, control)
        return record

    def resume(self, job_id: str) -> JobRecord:
        """STO-164: a `paused` job becomes `queued`, waiting on no approval (`wait_for` and
        `approval_id` are cleared with its `pause_reason`); a request to pause a running job is
        withdrawn with its reason. A queued or running job with nothing to withdraw is returned
        as it is."""
        with self._store.write(name="job.resume") as txn:
            job = self._row(txn, job_id)
            if job.state in _FINAL_STATES:
                raise JobFinal(job_id)
            if job.state == "paused":
                txn.execute(
                    "UPDATE jobs SET state = 'queued', pause_reason = NULL, wait_for = NULL,"
                    " approval_id = NULL, control = 'none' WHERE job_id = ?",
                    (job_id,),
                )
            elif job.state == "running" and job.control == "pause":
                txn.execute(
                    "UPDATE jobs SET control = 'none', pause_reason = NULL WHERE job_id = ?",
                    (job_id,),
                )
            record = self._row(txn, job_id)
        return record

    # --- dead letters ----------------------------------------------------------------------

    def record_failure(
        self,
        lease: LeaseToken,
        *,
        kind: Literal["document", "work_item", "artifact"],
        subject: str,
        step: str,
        error_code: str,
        message: str,
        job_id: str,
        source_id: str | None = None,
        source_version_id: str | None = None,
        content_sha256: str | None = None,
        processing_fingerprint: str | None = None,
    ) -> None:
        """STO-167: a repeat failure of the same (`kind`, `subject`, `step`) updates the row
        (`attempts`, `message`, `last_seen_at`, `job_id`) instead of adding one. A resolved row
        opens again counting from one; a dismissed row stays dismissed. `message` is cut to 300
        characters and must hold no document text (MST-100). A lease-carrying write of the
        holder (STO-053, STO-197): a generation that is not the corpus fence's raises
        `LeaseLost` and writes nothing, so a holder that was taken over cannot reopen a row its
        successor resolved.

        A `document` failure records the file's `content_sha256` and the
        `processing_fingerprint` it was processed under (ING-046), each None when not yet
        known; a repeat sets both to the new values, None included, so an earlier attempt's
        pair never remains. Another kind given either raises `ValueError` and writes nothing."""
        self._check_token(lease)
        if kind != "document" and (
            content_sha256 is not None or processing_fingerprint is not None
        ):
            raise ValueError("only a document failure carries a hash and processing fingerprint")
        now = utc_now()
        with self._store.write(name="job.dead_letter", lease=lease, content=True) as txn:
            txn.execute(
                "INSERT INTO dead_letters (kind, subject, source_id, source_version_id, step,"
                " error_code, message, attempts, job_id, first_seen_at, last_seen_at, state,"
                " content_sha256, processing_fingerprint)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, 'open', ?, ?)"
                " ON CONFLICT (kind, subject, step) DO UPDATE SET"
                " attempts = CASE WHEN state = 'resolved' THEN 1 ELSE attempts + 1 END,"
                " first_seen_at = CASE WHEN state = 'resolved' THEN excluded.first_seen_at"
                " ELSE first_seen_at END,"
                " state = CASE WHEN state = 'dismissed' THEN 'dismissed' ELSE 'open' END,"
                " error_code = excluded.error_code, message = excluded.message,"
                " job_id = excluded.job_id, last_seen_at = excluded.last_seen_at,"
                " source_id = COALESCE(excluded.source_id, source_id),"
                " source_version_id = COALESCE(excluded.source_version_id, source_version_id),"
                " content_sha256 = excluded.content_sha256,"
                " processing_fingerprint = excluded.processing_fingerprint",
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
                    content_sha256,
                    processing_fingerprint,
                ),
            )

    def resolve_subject(self, lease: LeaseToken, kind: str, subject: str) -> None:
        """A later success for the subject sets its open rows `resolved` (STO-167). A
        lease-carrying write of the holder, fenced like `record_failure` (STO-197)."""
        self._check_token(lease)
        with self._store.write(name="job.resolve", lease=lease, content=True) as txn:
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


def _check_start(
    needs_consent: bool, job_id: str | None, wait_for: str | None, approval_id: str | None
) -> None:
    """The programming errors of STO-160's arguments, raised before any statement."""
    if not needs_consent and (wait_for is not None or approval_id is not None):
        raise ValueError("wait_for and approval_id are given only with needs_consent")
    if job_id is not None and not (
        isinstance(job_id, str) and ID_PATTERNS["job_id"].fullmatch(job_id)
    ):
        raise ValueError("job_id is a job identifier (job_<uuid7>)")


def _start_state(needs_consent: bool, deferred: bool) -> tuple[JobState, str | None]:
    """The state a new job starts in (STO-160): consent wins over deferred."""
    if needs_consent:
        return "paused", "consent"
    if deferred:
        return "paused", USER_PAUSE_REASON
    return "queued", None


def _busy_message(total: float, cap: float) -> str:
    """The message of a job failed by STO-347: how long the corpus stayed busy for it."""
    return (
        f"The corpus stayed busy for {int(total)} s of this job's runs since its last committed"
        f" unit (data.worker.max_busy_s = {int(cap)}); find the process holding the corpus's"
        " write lock, then run the work again."
    )[:MAX_MESSAGE_CHARS]


def _error_message(code: str | None) -> str | None:
    """The catalog message of `code`, or None when it has none (a code of another subsystem)."""
    if code is None:
        return None
    try:
        return render_message(lookup(code).message, {})[:MAX_MESSAGE_CHARS]
    except LookupError:
        return None
