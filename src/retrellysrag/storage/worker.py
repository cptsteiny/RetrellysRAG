"""The worker loop: acquire, recover, run jobs, checkpoint, release (spec 02 STO-190 to STO-196).

`run_worker` is a callable that tests and the Python entry point start; the `retrellys worker`
command of spec 11 (M1) wraps it. One thread runs the whole loop, so the corpus stores and job
queues it opens belong to the thread that calls `try_acquire` (their SQLite connections), and
the lease hooks run in that thread. The only other thread is the lease heartbeat, which uses
its own registry connections.

One tick, for every corpus the loop may serve:

* A corpus whose lease is held: first retry a job change that failed (below); then give the
  lease back if another process asked for it (`yield_requested`), otherwise claim and run the
  next job. A machine-wide `cpu-heavy` slot is tried before the claim, without waiting
  (STO-163); with no slot the claim skips the `cpu-heavy` class, and a slot the claimed job does
  not need is given back at once. The claim takes only kinds this worker has a handler for, so
  other kinds stay `queued` (STO-161). A slot is kept while its job runs and given back when
  the job leaves `running`.
* A corpus whose lease is not held: if it has work this worker has a handler for (a due
  `queued` job, or a `running` one whose holder may be gone), try to acquire at most every
  `data.worker.election_poll_s` (STO-191). The acquire raises the corpus fence and recovers the
  jobs of an older generation itself (step 6, STO-166, STO-197); its hooks here collect old
  temporary files (STO-279) and run a passive checkpoint.
* When a job leaves `running` (finish, pause, cancel, requeue), that write is fenced
  (STO-197). If it fails with a storage error it is kept pending, before anything new is
  claimed, so the job never stays `running` under a live holder; a yield request is still
  honoured meanwhile (STO-191). `STO_DB_BUSY` and other transient errors are retried at the
  next tick. Neither `STO_DISK_FULL` nor `STO_DB_CORRUPT` is retried that way (STO-288): a
  full disk turns a finish or requeue into a pause with `pause_reason = 'disk'` (until
  `resume`), and a pause that cannot be written either is tried again after
  `data.worker.election_poll_s`, then after twice as long each time, up to `DISK_RETRY_MAX_S`;
  a corrupt database makes the worker give the corpus's lease up without writing to it again
  and leave that corpus alone until the process restarts (`doctor`, STO-286). A handler whose
  write hits a full disk pauses its job with `pause_reason = 'disk'` (STO-288). A lost lease,
  by any route, is given up (STO-195).
* A handler that raises `STO_DB_BUSY` leaves its job by requeue, not `failed`: the job keeps
  its checkpoints and its `crash_resumes`, and it is claimed at a later tick, not again in the
  same pass (one warning per requeue). The requeue write itself sets its `not_before` one tick
  plus the job's own run (at most the busy budget: the busy timeout on the first try and on
  each of STO-055's retries, plus their delays) ahead, so the claim takes other due jobs first.
  A busy requeue does not count as a job that ran: the loop starts its next pass at once
  (serving `stop` and the other corpora first) but keeps its idle timer. Idle time is only time
  with no runnable job (STO-191): it accrues in a pass that finds no due job, that is, when the
  hold of every busy job outlasts the runs of the jobs claimed after it. One job that stays busy
  lets the loop go idle. Known limit (accepted; the owner's busy-forever question): while a
  corpus stays busy, two or more jobs whose runs exceed one tick plus the busy budget can
  alternate, so a later job of the same priority on that corpus waits until the busy ends and
  the loop does not go idle meanwhile; `stop` and the other corpora are still served. Whether
  three or more busy jobs leave a pass with nothing due depends on their run lengths (equal runs
  of at least a tick: never; runs of 3.0, 1.1 and 1.1 s: they do, and the loop goes idle). The
  busy budget is computed once, when the loop starts, from `data.sqlite.busy_timeout_ms`; a
  later change of that key reaches the next connections but not the budget until a restart.
  Each busy requeue adds its run and its hold to the job's busy time (`jobs.busy_s`, STO-347,
  D-110), which a committed unit sets back to 0; the requeue that brings it to
  `data.worker.max_busy_s` (read when the loop starts) fails the job with `STO_DB_BUSY`
  instead, in the same write, unless a pending cancel or pause wins. That bounds the known
  limit above. A requeue that fails stays pending like any other job change, and nothing more
  is claimed meanwhile. An `STO_DB_BUSY` whose `detail.reason` is `open_failed`
  (STO-341) is a failed attempt instead: the job stays `running`, the runner
  claims nothing more on that corpus, and at its next successful open of the corpus store it
  calls `requeue_after_open_failure` (`crash_resumes` + 1, requeued, or `failed` at
  `data.worker.max_crash_resumes`). Each failed open is logged at warning. The unit's subject is
  the one the handler named with `JobContext.unit` (the error's `detail` keys `subject_kind`
  and `subject` are a fallback). A release with the failure not yet counted leaves the job
  `running` for a later holder's recovery (STO-166). At release, an `STO_DB_CORRUPT` from any
  of its writes (the open failure's count, a pending job change, a requeue) halts the corpus
  as any other `STO_DB_CORRUPT` does: nothing more is written and no checkpoint runs.
* A relocation (STO-155, R10-F1): when the registry names another directory for a corpus the
  loop serves (seen at each refresh, every `data.worker.election_poll_s`, and before each try
  to acquire), the loop gives back any lease it holds for it without writing to the old
  database, drops the job change or open failure pending there, closes the old store and opens
  the corpus at the new path. Jobs enqueued at the new path then run, and the lease is never
  taken for a database the registry no longer names.
* After a job: `wal_checkpoint(PASSIVE)`. At idle, at release, and when the WAL passes
  `data.sqlite.wal_truncate_bytes`: `wal_checkpoint(TRUNCATE)`, retried at the next tick when a
  reader blocks it (STO-231).

A lease is kept while the loop idles (new jobs of the corpus run at once) and given back when
the loop exits. A handler stops at a checkpoint: `JobContext.checkpoint` commits the unit and
then raises `JobStopped` when the job should stop (a control request, a yield, preemption, a
lost lease or a stop of the whole loop). The runner then pauses, cancels or requeues the job.
The `data.worker.*` values are read once, when the loop starts (`takes_effect` is `restart`).

Logging holds corpus uids, job ids and counts, never a path or document text (STO-289).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from retrellysrag.config.process import ProcessSettings, UsageError, resolve_process_settings
from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import to_utc_text, utc_now
from retrellysrag.security.redact import install_redaction
from retrellysrag.storage.corpus import Exempt, LeaseLost, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.jobs import FinalState, JobRecord, LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import WorkerLease, file_writes_allowed, run_due_os_lock_hooks
from retrellysrag.storage.limits import raise_open_file_limit
from retrellysrag.storage.maintenance import Maintenance
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.slots import CpuHeavySlots
from retrellysrag.storage.sqlite import BUSY_DELAY_RANGE_S, BUSY_RETRIES

log = logging.getLogger("retrellysrag.storage.worker")

__all__ = [
    "JobContext",
    "JobHandler",
    "JobOutcome",
    "JobStopped",
    "WorkerExit",
    "main",
    "run_worker",
]

StopReason = Literal["cancel", "pause", "stop", "yield", "preempt", "lease_lost"]
_VECTOR_KIND = "rebuild_vector_file"  # claimed only while file writes are allowed (RR-5)
MIN_TICK_S = 0.05  # [CAL]
MAX_TICK_S = 1.0  # [CAL]
DISK_RETRY_MAX_S = 600.0  # [CAL] the longest wait between tries of a pause that met a full disk


def _claimable_kinds(kinds: Sequence[str], token: LeaseToken) -> tuple[str, ...]:
    """The kinds a claim under `token` takes: `rebuild_vector_file` only while file writes are
    allowed (STO-111, RR-5); the claim and preemption use this one filter (STO-165)."""
    return tuple(k for k in kinds if k != _VECTOR_KIND or file_writes_allowed(token))


class JobStopped(Exception):
    """Raised by `JobContext.checkpoint` (or by a handler) when the job must stop now."""

    def __init__(self, reason: StopReason) -> None:
        super().__init__(reason)
        self.reason: StopReason = reason


_UNIT_ATTR = "_retrellys_job_unit"
"""The attribute `JobContext.unit` sets on an exception leaving a unit: (kind, subject)."""


def _unit_of(exc: BaseException) -> tuple[str, str] | None:
    """The (subject kind, subject) of the innermost unit `exc` left, or None."""
    value = getattr(exc, _UNIT_ATTR, None)
    return value if isinstance(value, tuple) else None


@dataclass(frozen=True)
class JobContext:
    """What a handler gets: the claimed job, the lease token, and the corpus's queue and store."""

    job: JobRecord
    lease: LeaseToken
    queue: SqliteJobQueue
    store: SqliteCorpusStore
    lease_api: WorkerLease | None = field(default=None, repr=False, compare=False)
    stop_event: threading.Event | None = field(default=None, repr=False, compare=False)
    kinds: tuple[str, ...] | None = field(default=None, compare=False)
    """The kinds the worker has a handler for: preemption counts only jobs it could claim,
    that is, these kinds less `rebuild_vector_file` while file writes are not allowed."""
    slots: CpuHeavySlots | None = field(default=None, repr=False, compare=False)
    holds_slot: bool = field(default=False, compare=False)
    """This job holds a `cpu-heavy` slot, which comes back to the next claim at preemption."""

    @contextmanager
    def unit(self, subject_kind: str, subject: str) -> Iterator[None]:
        """Name the unit the handler works on: its subject kind (`document`, `work_item`,
        `artifact`, or another kind of subject) and subject. An exception that leaves the body
        carries the name (the innermost unit it leaves wins); when it ends the job as an open
        failure, the runner records that subject on the dead-letter list (STO-341, STO-167).
        The name belongs to the exception, not to the context: an error the handler catches
        names nothing later, and a nested unit leaves its outer unit's name alone (RF10-F2)."""
        if not (isinstance(subject_kind, str) and subject_kind):
            raise ValueError("subject_kind is a non-empty string")
        if not (isinstance(subject, str) and subject):
            raise ValueError("subject is a non-empty string")
        try:
            yield
        except BaseException as exc:
            if _unit_of(exc) is None:
                try:
                    setattr(exc, _UNIT_ATTR, (subject_kind, subject))
                except (AttributeError, TypeError):
                    pass  # an exception type without attributes names no unit
            raise

    def done(self, unit_key: str) -> bool:
        """True when the unit already committed in an earlier run of this job (STO-162)."""
        return unit_key in self.queue.done_units(self.job.job_id)

    def unit_detail(self, unit_key: str) -> dict | None:
        """The detail of a unit this job committed, in this run or an earlier one (STO-162)."""
        return self.queue.unit_detail(self.job.job_id, unit_key)

    def unit_details(self, key_prefix: str) -> list[tuple[str, dict | None]]:
        """The key and detail of every committed unit whose key starts with `key_prefix`, in
        no stated order (STO-162); the runner reads them before `finish` (STO-168)."""
        return self.queue.unit_details(self.job.job_id, key_prefix)

    def stop_reason(self) -> StopReason | None:
        """Why the job should stop, or None. A lost lease and a cancel come first."""
        if self.lease_api is not None and self.lease_api.lost(self.lease):
            return "lease_lost"
        control = self.queue.control_requested(self.job.job_id)
        if control == "cancel":
            return "cancel"
        if control == "pause":
            return "pause"
        if self.stop_event is not None and self.stop_event.is_set():
            return "stop"
        if self.lease_api is not None and self.lease_api.yield_requested(self.lease):
            return "yield"
        if self.queue.should_preempt(
            self.lease, self.job, skip_cpu_heavy=self._skip_cpu_heavy(), kinds=self._claim_kinds()
        ):
            return "preempt"
        return None

    def _claim_kinds(self) -> tuple[str, ...] | None:
        """The handled kinds of the next claim (STO-161, STO-165): `rebuild_vector_file` only
        while file writes are allowed (STO-111, RR-5), read again at each check, since the
        heartbeat can take `worker.lock` while the job runs (R10-N1)."""
        if self.kinds is None:
            return None
        return _claimable_kinds(self.kinds, self.lease)

    def _skip_cpu_heavy(self) -> bool:
        """The slot state of the next claim (STO-161, STO-165): a slot this job holds comes
        back when it is preempted; otherwise the next claim gets one only if one is free."""
        if self.holds_slot or self.slots is None:
            return False
        return not self.slots.available()

    def stop_requested(self) -> bool:
        """A control request, a yield, preemption, a stop of the loop or a lost lease."""
        return self.stop_reason() is not None

    def checkpoint(
        self,
        unit_key: str,
        progress: dict,
        apply: Callable[[WriteTxn], None],
        *,
        epoch_reason: str | None = None,
        exempt: Exempt | None = None,
        detail: dict | None = None,
    ) -> None:
        """Commit one unit (STO-162), then raise `JobStopped` if the job should stop. A lost
        lease raises `LeaseLost` before anything is written. `exempt="document"` declares a
        document commit, which may run past the write bound (STO-051). `detail` (a JSON
        object) is stored with the unit, in its transaction."""
        self.queue.checkpoint(
            self.lease,
            self.job.job_id,
            unit_key,
            progress,
            apply,
            epoch_reason=epoch_reason,
            exempt=exempt,
            detail=detail,
        )
        if self.lease_api is not None:
            # STO-111 (RR-4): vector-file steps due since a heartbeat took worker.lock run at
            # each unit boundary, on this thread. `LeaseLost` stops the job; `STO_DB_CORRUPT`
            # halts the corpus (the runner's rules for a handler's errors).
            run_due_os_lock_hooks(self.lease)
        reason = self.stop_reason()
        if reason is not None:
            raise JobStopped(reason)


@dataclass(frozen=True)
class JobOutcome:
    """What a handler returns. `report` holds `counts`, `timings`, `tokens`, `cost_usd` as known."""

    state: Literal["succeeded", "failed"]
    result: dict | None
    report: dict
    error_code: str | None = None


JobHandler = Callable[[JobContext], JobOutcome]


@dataclass(frozen=True)
class WorkerExit:
    reason: Literal["idle", "stopped"]
    jobs_run: int


def _wal_checkpoint(store: SqliteCorpusStore, mode: Literal["PASSIVE", "TRUNCATE"]) -> bool:
    """The store's `wal_checkpoint` (STO-231): True when it completed; False when a reader or a
    writer blocked it (retry at the next tick) or SQLite refused. Kept as the one seam the
    worker calls, so tests can watch the checkpoints."""
    return store.wal_checkpoint(mode)


@dataclass(frozen=True)
class _OpenFailure:
    """A job whose unit stopped because a database could not be opened (STO-341): counted at
    the runner's next successful open of the corpus store."""

    job_id: str
    message: str
    subject_kind: str | None = None
    subject: str | None = None


def _open_failure(job_id: str, exc: RagError) -> _OpenFailure:
    """The unit's subject is the one of the innermost `JobContext.unit` the error left; the
    error's `detail` keys are a fallback. With neither, no dead letter is due (STO-341)."""
    unit = _unit_of(exc)
    if unit is not None:
        return _OpenFailure(job_id, exc.message, unit[0], unit[1])
    kind, subject = exc.detail.get("subject_kind"), exc.detail.get("subject")
    if isinstance(kind, str) and isinstance(subject, str):
        return _OpenFailure(job_id, exc.message, kind, subject)
    return _OpenFailure(job_id, exc.message)


@dataclass(frozen=True)
class _Leave:
    """How the runner takes a job out of `running`: `finish` to a state, or `requeue`."""

    job_id: str
    op: Literal["finish", "requeue"]
    state: FinalState | None = None
    result: dict | None = None
    report: dict = field(default_factory=dict)
    error_code: str | None = None
    pause_reason: str | None = None
    hold_s: float | None = None
    """A requeue for `STO_DB_BUSY`: the requeue write also holds the job out of the claim for
    this many seconds (`not_before`; STO-055, R7-F2): one tick plus the job's own run, capped
    at the busy budget (the longest a write waits before `STO_DB_BUSY`), so a job that worked
    long before one busy write is not held for its whole run (RF10b-F1). A later due job of the
    same priority gets its turn when this hold outlasts the runs of the jobs claimed after it
    (RF10-F1); while a corpus stays busy, two or more jobs whose runs exceed one tick plus the
    budget can alternate and keep it waiting until the busy ends (RF10c-F1, an accepted
    limit)."""
    busy_s: float | None = None
    """A requeue for `STO_DB_BUSY`: the seconds it adds to the job's busy time (STO-347), the
    run that ended busy plus `hold_s`; reaching `data.worker.max_busy_s` fails the job."""


def _same_dir(a: Path, b: Path) -> bool:
    """The same directory, as the registry and the store name it (case-folded on Windows)."""
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _disk_pause(job_id: str) -> _Leave:
    return _Leave(job_id, "finish", "paused", pause_reason="disk")


def _disk_pause_replaces(leave: _Leave) -> bool:
    """A change that met a full disk becomes a disk pause (STO-288) when it would have ended
    the run (`succeeded`, `failed`) or requeued it: on `resume` the job runs again and skips
    its committed units. A cancel is never undone, and a pause stays the pause it is."""
    return leave.op == "requeue" or leave.state in ("succeeded", "failed")


@dataclass
class _Corpus:
    record: CorpusRecord
    store: SqliteCorpusStore
    queue: SqliteJobQueue
    token: LeaseToken | None = None
    next_try: float = 0.0
    quiet_until: float = 0.0
    dirty: bool = False
    pending_truncate: bool = False
    pending: _Leave | None = None
    """A job change that failed with a storage error, retried before anything new is claimed."""
    failures: int = 0
    retry_at: float = 0.0
    """When the pending change is tried again (monotonic); 0 is the next tick."""
    retry_delay: float = 0.0
    """The last wait after a full disk; it doubles at each failure (STO-288)."""
    halted: bool = False
    """The corpus database is corrupt: no lease, no write, until the process restarts."""
    open_failure: _OpenFailure | None = None
    """A job stopped by an open failure, counted at the next successful open (STO-341)."""


class _Runner:
    def __init__(
        self,
        settings: ProcessSettings,
        kinds: Mapping[str, JobHandler],
        corpora: Sequence[str] | None,
        idle_exit_s: float | None,
        request_yield: bool,
        stop: threading.Event,
    ) -> None:
        self.settings = settings
        self.kinds = dict(kinds)
        self.only = None if corpora is None else set(corpora)
        self.idle_exit_s = idle_exit_s
        self.request_yield = request_yield
        self.stop = stop
        self.cfg = ConfigService(
            settings.config_path,
            default_registry(),
            NoticeLog(),
            data_home_known=settings.data_home is not None,
            wrong_layer_keys=settings.wrong_layer_keys,
        )
        self.registry = SqliteRegistry(settings, self.cfg)
        assert settings.data_home is not None
        self.slots = CpuHeavySlots(settings.data_home, self.cfg)
        self.maintenance = Maintenance(self.registry, self.cfg)
        self.lease = WorkerLease(self.registry, self.cfg, holder_kind="worker")
        # Step 6 itself raises the fence and recovers older jobs (STO-166, STO-197).
        self.lease.on_acquire.extend([self._collect_tmp, self._passive])
        self.lease.on_release.append(self._on_release)
        # M1 (Task 21): the lease-start checks: `recover_moved` before `collect_tmp`, the
        # keyword checks after it, the vector-file checks on `on_os_lock`. Imported here because
        # `storage.rebuild` imports this module.
        from retrellysrag.storage.rebuild import register_lease_hooks

        register_lease_hooks(self.lease, self.registry, self.cfg)
        snapshot = self.cfg.snapshot()
        self.wal_truncate_bytes = int(snapshot.get("data.sqlite.wal_truncate_bytes"))  # type: ignore[arg-type]
        self.poll_s = float(self.lease.election_poll_s)
        self.tick_s = min(max(self.poll_s / 4, MIN_TICK_S), MAX_TICK_S)
        busy_timeout_s = int(snapshot.get("data.sqlite.busy_timeout_ms")) / 1000  # type: ignore[arg-type]
        self.busy_budget_s = (BUSY_RETRIES + 1) * busy_timeout_s + BUSY_RETRIES * max(
            BUSY_DELAY_RANGE_S
        )
        """The longest a write waits on a busy database before `STO_DB_BUSY` (STO-055): the busy
        timeout on the first try and on each retry, plus the retry delays. Read once here; a
        later change of `data.sqlite.busy_timeout_ms` (which takes effect at the next
        connection) does not reach it until the loop restarts (RF10c-N2)."""
        self.max_busy_s = int(snapshot.get("data.worker.max_busy_s"))  # type: ignore[arg-type]
        """The busy time at which a busy requeue fails its job (STO-347); read once here, like
        the busy budget."""
        self.corpora: dict[str, _Corpus] = {}
        self.next_refresh = 0.0
        self.jobs_run = 0

    # --- lease hooks (they run in this thread, inside try_acquire and release) -------------

    def _collect_tmp(self, token: LeaseToken) -> None:
        self.maintenance.collect_tmp_hook(token)

    def _passive(self, token: LeaseToken) -> None:
        _wal_checkpoint(self.corpora[token.corpus_uid].store, "PASSIVE")

    def _on_release(self, token: LeaseToken) -> None:
        """Release (spec 02): a job change still pending is tried once more; the holder's
        `running` jobs are requeued in fenced writes, where a pending control takes effect
        (paused ones stay, STO-164); then the WAL is truncated."""
        state = self.corpora.get(token.corpus_uid)
        if state is None or state.halted:
            return  # nothing is written to a corrupt corpus (STO-288)
        pending, state.pending = state.pending, None
        failure, state.open_failure = state.open_failure, None
        keep: set[str] = set()
        try:
            if failure is not None:
                # One more try to count the open failure (STO-341); if no open succeeds the
                # job stays `running` for a later holder's recovery (STO-166).
                try:
                    if self._reopen(state, failure):
                        self._count_open_failure(state, token, failure)
                    else:
                        keep.add(failure.job_id)
                except RagError as exc:
                    if exc.code == "STO_DB_CORRUPT":
                        # Halt as every other path does (STO-288): nothing more is written
                        # and no checkpoint runs; the lease is being given back already.
                        self._mark_halted(state, failure.job_id)
                        return
                    log.warning(
                        "open failure not counted at release: job_id=%s code=%s",
                        failure.job_id,
                        exc.code,
                    )
                    keep.add(failure.job_id)
            if pending is not None:
                try:
                    self._apply(state.queue, token, pending)
                except RagError as exc:
                    if exc.code == "STO_DB_CORRUPT":
                        self._mark_halted(state, pending.job_id)  # STO-288, as above
                        return
                    log.warning(
                        "job change failed at release: job_id=%s code=%s", pending.job_id, exc.code
                    )
                    if pending.pause_reason == "disk":
                        # A disk pause is never turned into a requeue (STO-288): the job stays
                        # `running` for the next holder's recovery.
                        keep.add(pending.job_id)
            try:
                running = state.queue.list(states=["running"])
            except RagError as exc:
                if exc.code == "STO_DB_CORRUPT":
                    self._mark_halted(state, None)  # STO-288, as above (RF10-N1)
                    return
                log.warning(
                    "running jobs not read at release: corpus_uid=%s code=%s",
                    state.record.corpus_uid,
                    exc.code,
                )
                running = []
            for job in running:
                if job.job_id in keep:
                    continue
                if (job.lease_holder, job.lease_generation) == (token.holder_id, token.generation):
                    try:
                        state.queue.requeue(token, job.job_id)
                    except RagError as exc:
                        if exc.code == "STO_DB_CORRUPT":
                            self._mark_halted(state, job.job_id)  # STO-288, as above
                            return
                        log.warning(
                            "requeue failed at release: job_id=%s code=%s", job.job_id, exc.code
                        )
        except LeaseLost:
            return  # the lease was given up by the write that met the fence (STO-195)
        self._truncate(state)

    # --- WAL -------------------------------------------------------------------------------

    def _truncate(self, state: _Corpus) -> None:
        state.pending_truncate = not _wal_checkpoint(state.store, "TRUNCATE")
        state.dirty = False

    def _wal_size(self, state: _Corpus) -> int:
        try:
            return (state.record.path / "corpus.db-wal").stat().st_size
        except OSError:
            return 0

    # --- the set of corpora ----------------------------------------------------------------

    def _refresh(self, now: float) -> None:
        if now < self.next_refresh:
            return
        self.next_refresh = now + self.poll_s
        try:
            records = self.registry.list_corpora()
        except RagError as exc:
            log.warning("corpus list failed: code=%s", exc.code)
            return
        live = {r.corpus_uid for r in records if r.state == "active"}
        for record in records:
            if record.state != "active":
                continue
            state = self.corpora.get(record.corpus_uid)
            if state is not None:
                if not _same_dir(state.record.path, record.path):
                    self._follow(state, record)  # STO-155 (R10-F1)
                continue
            if self.only is not None and not ({record.corpus_id, record.corpus_uid} & self.only):
                continue
            self._add(record)
        for uid in [u for u in self.corpora if u not in live]:
            self._drop(uid)

    def _add(self, record: CorpusRecord) -> None:
        """Open the corpus's store at the record's path and serve it. An open that fails is
        logged at warning; the next refresh tries again."""
        try:
            store = SqliteCorpusStore.open(record, "write", self.cfg)
        except (RagError, OSError) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            log.warning(
                "corpus could not be opened: corpus_uid=%s code=%s", record.corpus_uid, code
            )
            return
        queue = SqliteJobQueue(store, self.cfg, slots=self.slots)
        self.corpora[record.corpus_uid] = _Corpus(record, store, queue)

    def _follow(self, state: _Corpus, record: CorpusRecord) -> None:
        """The registry names another directory for a corpus the loop serves (STO-155,
        R10-F1): a relocation (`set_corpus_path`; P5's move and restore). The loop gives up
        everything tied to the old database and serves the corpus at the new path.

        A lease still held is given back first, with the corpus out of the table so the
        release hook writes nothing to the old database (that lease is either lost already,
        since the mover needed the lease, or was taken at the new path a moment ago; any job
        change pending under it is dropped, as at a lost lease, STO-195). The old store is
        closed and the job queue, the pending change, the open failure and the WAL flags are
        forgotten. The store at the new path is opened at once; if that fails, the corpus
        leaves the table and the next refresh opens it as a new corpus (with its warning and
        retries). A halted corpus (STO-288) stays halted: its old store is closed and nothing
        is opened until the process restarts."""
        uid = record.corpus_uid
        token, state.token = state.token, None
        if token is not None:
            self.corpora.pop(uid, None)
            try:
                self.lease.release(token)
            except (RagError, OSError, sqlite3.Error) as exc:
                code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                log.warning("lease not given back at relocation: corpus_uid=%s code=%s", uid, code)
            finally:
                self.corpora[uid] = state
        old = state.store
        state.record = record
        state.pending = None
        state.open_failure = None
        state.failures = 0
        state.retry_at = 0.0
        state.retry_delay = 0.0
        state.dirty = False
        state.pending_truncate = False
        state.next_try = 0.0
        old.close()
        if state.halted:
            log.info("corpus relocated, left alone (halted): corpus_uid=%s", uid)
            return
        log.info(
            "corpus relocated, the worker reopens it at the registry's path: corpus_uid=%s", uid
        )
        try:
            store = SqliteCorpusStore.open(record, "write", self.cfg)
        except (RagError, OSError) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            log.warning(
                "corpus could not be opened at its new path, tried again at the next refresh:"
                " corpus_uid=%s code=%s",
                uid,
                code,
            )
            self.corpora.pop(uid, None)
            return
        state.store = store
        state.queue = SqliteJobQueue(store, self.cfg, slots=self.slots)

    def _drop(self, uid: str) -> None:
        state = self.corpora.pop(uid)
        if state.token is not None:
            self.corpora[uid] = state  # the release hooks look the corpus up
            try:
                self.lease.release(state.token)
            except (RagError, OSError):
                pass
            del self.corpora[uid]
        state.store.close()

    # --- one corpus ------------------------------------------------------------------------

    def _has_work(self, state: _Corpus, *, running: bool) -> bool:
        """A due `queued` job (and, when `running`, a `running` one) of a kind with a handler."""
        if not self.kinds:
            return False
        names = list(self.kinds)
        marks = ",".join("?" * len(names))
        clause = "(state = 'queued' AND (not_before IS NULL OR not_before <= ?))"
        if running:
            clause = f"({clause} OR state = 'running')"
        with state.store.read() as txn:
            rows = txn.query(
                f"SELECT 1 FROM jobs WHERE kind IN ({marks}) AND {clause} LIMIT 1",
                (*names, utc_now()),
            )
        return bool(rows)

    def _give_back(self, state: _Corpus, *, yielded: bool) -> None:
        token, state.token = state.token, None
        if token is None:
            return
        self.lease.release(token, yielded=yielded)
        if yielded:
            state.quiet_until = time.monotonic() + 2 * self.poll_s  # STO-191

    def _acquire(self, state: _Corpus, now: float) -> bool:
        if now < state.quiet_until or now < state.next_try:
            return False
        if not self._has_work(state, running=True):
            return False
        # STO-155 (R10-F1): never take the lease for a database the registry no longer names.
        # Step 6 raises the fence of the registry's path, so a claim on the old store would
        # be refused and the lease lost at every poll.
        record = self.registry.get_corpus(state.record.corpus_uid)
        if not _same_dir(state.record.path, record.path):
            self._follow(state, record)
            return False  # the next tick looks for work at the new path
        result = self.lease.try_acquire(state.record.corpus_uid, request_yield=self.request_yield)
        if result.token is None:
            state.next_try = now + self.poll_s
            return False
        state.token = result.token
        return True

    def _lost(self, state: _Corpus, token: LeaseToken) -> None:
        """The lease was lost (STO-195): forget it and make sure it is given up (the Release
        registry update and `worker.lock`); start no new unit."""
        if state.token == token:
            state.token = None
        state.pending = None
        state.open_failure = None  # the successor's recovery counts the job (STO-166)
        try:
            self.lease.release(token)
        except (RagError, OSError, sqlite3.Error) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            log.warning("lost lease not given up: corpus_uid=%s code=%s", token.corpus_uid, code)

    def _halt(self, state: _Corpus, token: LeaseToken | None, job_id: str | None) -> None:
        """`STO_DB_CORRUPT` (STO-288): not retried. Log once, give the lease up without another
        write to the corpus, and leave the corpus alone until the process restarts."""
        self._mark_halted(state, job_id)
        if token is None:
            return
        try:
            self.lease.release(token)
        except (RagError, OSError, sqlite3.Error) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            log.warning("lease not given back: corpus_uid=%s code=%s", token.corpus_uid, code)

    @staticmethod
    def _mark_halted(state: _Corpus, job_id: str | None) -> None:
        """Leave a corrupt corpus alone (STO-288) and log it once; the caller gives the lease
        up, or is already giving it up (the release hook)."""
        state.halted = True
        state.pending = None
        state.open_failure = None
        state.token = None
        log.error(
            "corpus database corrupt, the worker leaves it; run doctor: corpus_uid=%s"
            " job_id=%s code=STO_DB_CORRUPT",
            state.record.corpus_uid,
            job_id,
        )

    def _step(self, state: _Corpus) -> Literal["ran", "held", "none"]:
        """One claim on one corpus: `ran` when a job ran, `held` when it was requeued for
        `STO_DB_BUSY` and held back (the loop then starts its next pass at once, so the next
        due job is claimed in its place, but the idle timer is not reset), `none` otherwise.
        It returns after each claim, so `stop` and the other corpora are served between
        claims (RF10-F1)."""
        if state.halted:
            return "none"
        now = time.monotonic()
        token = state.token
        if token is not None and self.lease.lost(token):
            self._lost(state, token)
            token = None
        if token is None:
            if not self._acquire(state, now):
                return "none"
            token = state.token
            assert token is not None
        if state.open_failure is not None and not self._settle_open_failure(state, token):
            # Nothing new is claimed until the failure is counted; a yield request is honoured
            # (the release hook tries once more).
            if state.token == token and self.lease.yield_requested(token):
                self._give_back(state, yielded=True)
            return "none"
        if state.pending is not None:
            pending = state.pending
            if now < state.retry_at or not self._leave(state, token, pending):
                # Tried again later; nothing new is claimed meanwhile, but a yield request is
                # honoured (STO-191): the release hook tries the change once more.
                if state.token == token and self.lease.yield_requested(token):
                    self._give_back(state, yielded=True)
                return "none"
        if self.lease.yield_requested(token):
            self._give_back(state, yielded=True)
            return "none"
        if self._wal_size(state) > self.wal_truncate_bytes:
            self._truncate(state)
        if not self._has_work(state, running=False):
            if state.dirty:
                self._truncate(state)  # idle
            return "none"
        try:
            return self._claim_and_run(state, token)
        except LeaseLost:
            self._lost(state, token)
            return "none"

    def _claim_and_run(self, state: _Corpus, token: LeaseToken) -> Literal["ran", "held", "none"]:
        # STO-111 (RR-4, RR-5): the vector-file steps due since a heartbeat took worker.lock run
        # on this thread before the claim (`LeaseLost` gives the lease up, `STO_DB_CORRUPT`
        # halts, by `_step` and `run`); `rebuild_vector_file` is claimed only while file writes
        # are allowed, so without worker.lock such jobs stay `queued`.
        run_due_os_lock_hooks(token)
        kinds = _claimable_kinds(tuple(self.kinds), token)
        if not kinds:
            return "none"
        slot = self.slots.try_take()  # without waiting (STO-163)
        try:
            job = state.queue.claim_next(token, skip_cpu_heavy=slot is None, kinds=kinds)
        except BaseException:
            if slot is not None:
                self.slots.release(slot)
            raise
        if slot is not None and (job is None or job.cost_class != "cpu-heavy"):
            self.slots.release(slot)
            slot = None
        if job is None:
            return "none"
        try:
            result = self._run(state, token, job, holds_slot=slot is not None)
        finally:
            if slot is not None:
                self.slots.release(slot)
        self.jobs_run += 1
        if state.halted:
            return result  # nothing more touches a corrupt corpus (STO-288)
        state.dirty = True
        _wal_checkpoint(state.store, "PASSIVE")
        return result

    def _apply(self, queue: SqliteJobQueue, token: LeaseToken, leave: _Leave) -> None:
        if leave.op == "requeue":
            if leave.hold_s is not None:
                # Claimed at a later tick, not again in this pass (STO-055, R7-F2): one write.
                not_before = to_utc_text(datetime.now(UTC) + timedelta(seconds=leave.hold_s))
                # The same write adds the busy time and fails the job at the cap (STO-347).
                queue.requeue(
                    token,
                    leave.job_id,
                    not_before=not_before,
                    busy_s=leave.busy_s,
                    max_busy_s=self.max_busy_s,
                    report=leave.report,  # written if this write ends the job (MST-093)
                )
            else:
                queue.requeue(token, leave.job_id)
            return
        assert leave.state is not None
        queue.finish(
            token,
            leave.job_id,
            leave.state,
            result=leave.result,
            report=leave.report,
            error_code=leave.error_code,
            pause_reason=leave.pause_reason,
        )

    def _leave(self, state: _Corpus, token: LeaseToken, leave: _Leave) -> bool:
        """Take a job out of `running` (a fenced write, STO-197). True when it is written. A
        lost lease is given up. A storage error keeps the change pending: `STO_DB_BUSY` and
        other transient errors for the next tick; `STO_DISK_FULL` first turns a finish or
        requeue into a disk pause, tried at once, then backs off; `STO_DB_CORRUPT` is not
        retried at all (STO-288)."""
        try:
            self._apply(state.queue, token, leave)
        except LeaseLost:
            self._lost(state, token)
            return False
        except RagError as exc:
            if exc.code == "STO_DB_CORRUPT":
                self._halt(state, token, leave.job_id)
                return False
            if exc.code == "STO_DISK_FULL" and _disk_pause_replaces(leave):
                return self._leave(state, token, _disk_pause(leave.job_id))
            state.failures += 1
            if exc.code == "STO_DISK_FULL":
                delay = 2 * state.retry_delay if state.retry_delay else self.poll_s
                state.retry_delay = min(delay, DISK_RETRY_MAX_S)
                state.retry_at = time.monotonic() + state.retry_delay
            else:
                state.retry_at = 0.0
            if state.pending is None:
                log.warning(
                    "job change failed, tried again %s: job_id=%s code=%s",
                    "later" if exc.code == "STO_DISK_FULL" else "at the next tick",
                    leave.job_id,
                    exc.code,
                )
            state.pending = leave
            return False
        if state.pending is not None:
            log.info("job change written after %d retries: job_id=%s", state.failures, leave.job_id)
        if leave.pause_reason == "disk":
            log.warning("job paused, disk full: job_id=%s", leave.job_id)
        state.pending = None
        state.failures = 0
        state.retry_at = 0.0
        state.retry_delay = 0.0
        return True

    def _reopen(self, state: _Corpus, failure: _OpenFailure) -> bool:
        """Open the corpus store again (STO-341); on success it replaces the old one. False
        when the open fails: logged at warning, the job stays `running`. `STO_DB_CORRUPT` is
        raised for the caller to halt on."""
        try:
            store = SqliteCorpusStore.open(state.record, "write", self.cfg)
        except (RagError, OSError) as exc:
            code = exc.code if isinstance(exc, RagError) else type(exc).__name__
            if code == "STO_DB_CORRUPT":
                raise
            log.warning(
                "corpus open failed, the stopped job stays running: corpus_uid=%s job_id=%s"
                " code=%s",
                state.record.corpus_uid,
                failure.job_id,
                code,
            )
            return False
        old, state.store = state.store, store
        state.queue = SqliteJobQueue(store, self.cfg, slots=self.slots)
        old.close()
        return True

    def _count_open_failure(self, state: _Corpus, token: LeaseToken, failure: _OpenFailure) -> None:
        """The fenced write of STO-341: `crash_resumes` + 1 and requeue, or `failed` with
        `STO_DB_BUSY` at the crash limit, with the subject's dead letter."""
        new_state = state.queue.requeue_after_open_failure(
            token,
            failure.job_id,
            message=failure.message,
            subject_kind=failure.subject_kind,
            subject=failure.subject,
        )
        log.info("open failure counted: job_id=%s state=%s", failure.job_id, new_state)

    def _settle_open_failure(self, state: _Corpus, token: LeaseToken) -> bool:
        """Count a pending open failure at the next successful open (STO-341). True when it
        is written. Error classes: the open fails (retry at the next tick, job `running`);
        `LeaseLost` (stop; the successor's recovery counts the job); `STO_DB_CORRUPT` (halt);
        any other storage error on the write (retry at the next tick)."""
        failure = state.open_failure
        assert failure is not None
        try:
            if not self._reopen(state, failure):
                return False
            self._count_open_failure(state, token, failure)
        except LeaseLost:
            self._lost(state, token)
            return False
        except RagError as exc:
            if exc.code == "STO_DB_CORRUPT":
                self._halt(state, token, failure.job_id)
                return False
            log.warning(
                "open failure not counted, tried again at the next tick: job_id=%s code=%s",
                failure.job_id,
                exc.code,
            )
            return False
        state.open_failure = None
        return True

    def _run(
        self, state: _Corpus, token: LeaseToken, job: JobRecord, *, holds_slot: bool
    ) -> Literal["ran", "held", "none"]:
        """Run one claimed job and take it out of `running`. `held` when it was requeued for
        `STO_DB_BUSY` and held back to the next tick (the caller may claim the next job);
        `none` when that requeue was not written (it is pending, the lease was lost or the
        corpus halted: claim nothing more now)."""
        queue = state.queue
        ctx = JobContext(
            job,
            token,
            queue,
            state.store,
            self.lease,
            self.stop,
            kinds=tuple(self.kinds),
            slots=self.slots,
            holds_slot=holds_slot,
        )
        started = time.monotonic()
        handler = self.kinds[job.kind]  # the claim takes only kinds with a handler (STO-161)
        outcome: JobOutcome | None = None
        reason: StopReason | None = None
        leave: _Leave | None = None
        try:
            outcome = handler(ctx)
        except JobStopped as stopped:
            reason = stopped.reason
        except LeaseLost:
            reason = "lease_lost"
        except RagError as exc:
            if exc.code == "STO_DB_CORRUPT":  # not retried, nothing more written (STO-288)
                self._halt(state, token, job.job_id)
                return "ran"
            if exc.code == "STO_DISK_FULL":  # paused until `resume` (STO-288)
                leave = _disk_pause(job.job_id)  # `_leave` logs it
            elif exc.code == "STO_DB_BUSY" and exc.detail.get("reason") == "open_failed":
                # A failed attempt (STO-341): the job stays `running` until the next
                # successful open counts it.
                log.warning(
                    "job stopped, a database could not be opened: job_id=%s code=%s",
                    job.job_id,
                    exc.code,
                )
                state.open_failure = _open_failure(job.job_id, exc)
                return "ran"
            elif exc.code == "STO_DB_BUSY":  # retry: claimed at a later tick (STO-055)
                log.warning("job requeued, database busy: job_id=%s code=%s", job.job_id, exc.code)
                # Held one tick after a time as long as the busy wait could have been: the run,
                # at most the busy budget (RF10-F1, RF10b-F1).
                ran_s = time.monotonic() - started
                hold_s = self.tick_s + min(ran_s, self.busy_budget_s)
                # The busy time this requeue adds: the run and the hold (STO-347).
                leave = _Leave(
                    job.job_id,
                    "requeue",
                    report={"timings": {"run_s": round(ran_s, 3)}},  # MST-093, R12-F3
                    hold_s=hold_s,
                    busy_s=ran_s + hold_s,
                )
            else:
                outcome = JobOutcome("failed", None, {}, exc.code)
        except Exception as exc:  # noqa: BLE001 - a handler's failure fails its job only
            log.warning("job handler failed: job_id=%s error=%s", job.job_id, type(exc).__name__)
            outcome = JobOutcome("failed", None, {})
        elapsed = round(time.monotonic() - started, 3)
        if outcome is not None:
            report = dict(outcome.report)
            timings = dict(report.get("timings") or {})
            timings.setdefault("run_s", elapsed)
            report["timings"] = timings
            leave = _Leave(
                job.job_id,
                "finish",
                outcome.state,
                result=outcome.result,
                report=report,
                error_code=outcome.error_code,
            )
        elif reason == "cancel":
            leave = _Leave(job.job_id, "finish", "cancelled")
        elif reason == "pause":
            leave = _Leave(job.job_id, "finish", "paused")
        elif reason in ("stop", "yield", "preempt"):
            leave = _Leave(job.job_id, "requeue")
        if reason == "lease_lost":
            log.warning("lease lost during a job: job_id=%s", job.job_id)
            self._lost(state, token)
            return "ran"
        assert leave is not None
        written = self._leave(state, token, leave)
        if leave.hold_s is not None:
            return "held" if written and state.token == token else "none"
        if written and reason == "yield" and state.token == token:
            self._give_back(state, yielded=True)
        return "ran"

    # --- the loop --------------------------------------------------------------------------

    def run(self) -> WorkerExit:
        idle_since = time.monotonic()
        while True:
            if self.stop.is_set():
                return WorkerExit("stopped", self.jobs_run)
            now = time.monotonic()
            claims = self.jobs_run
            self._refresh(now)
            ran = held = False
            for state in list(self.corpora.values()):
                if self.stop.is_set():
                    break
                try:
                    result = self._step(state)
                    ran = ran or result == "ran"
                    held = held or result == "held"
                except RagError as exc:  # a failed step is tried again at the next tick
                    if exc.code == "STO_DB_CORRUPT":  # but not on a corrupt database (STO-288)
                        self._halt(state, state.token, None)
                        continue
                    log.warning(
                        "worker step failed: corpus_uid=%s code=%s",
                        state.record.corpus_uid,
                        exc.code,
                    )
                if state.pending_truncate and not state.halted:
                    self._truncate(state)
            if ran:
                idle_since = time.monotonic()
                continue
            if self.jobs_run != claims:
                # A handler ran but its job did not finish (a busy requeue, pending or held, a
                # lost lease, an open failure): its run is not idle time. Idle time accrues only
                # in passes that find no due job (STO-191: no runnable job), that is, when the
                # hold of every busy job outlasts the runs of the jobs claimed after it. One
                # busy-forever job lets the loop go idle; two or more whose runs exceed a tick
                # plus the busy budget can alternate and keep it from going idle while the busy
                # lasts (an accepted limit, see the module docstring).
                idle_since += time.monotonic() - now
            if held:
                continue  # claim the next due job now; a busy requeue is not work (STO-055)
            if self.idle_exit_s is not None and time.monotonic() - idle_since >= self.idle_exit_s:
                return WorkerExit("idle", self.jobs_run)
            self.stop.wait(self.tick_s)

    def close(self) -> None:
        """Release every lease (hooks requeue and truncate), then close the stores."""
        for uid in list(self.corpora):
            try:
                self._drop(uid)
            except Exception as exc:  # noqa: BLE001 - keep closing the others
                log.warning("worker close failed: corpus_uid=%s error=%s", uid, type(exc).__name__)


def run_worker(
    settings: ProcessSettings,
    *,
    kinds: Mapping[str, JobHandler],
    corpora: Sequence[str] | None = None,
    idle_exit_s: float | None = 300.0,
    request_yield: bool = False,
    stop: threading.Event | None = None,
) -> WorkerExit:
    """Run the loop until it has been idle for `idle_exit_s` seconds (None: never) or `stop` is
    set. `corpora` limits it to those corpus ids (or uids); None serves every active corpus.
    `request_yield` asks a holder of a corpus with work to release at its next checkpoint."""
    runner = _Runner(
        settings, kinds, corpora, idle_exit_s, request_yield, stop or threading.Event()
    )
    try:
        return runner.run()
    finally:
        runner.close()


def _idle_arg(text: str) -> float | None:
    if text == "never":
        return None
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("--idle-exit is a number of seconds or 'never'")
    return value


def setup_logging() -> None:
    """The worker process's logging: warnings and above to standard error, every handler of the
    root and `retrellysrag` loggers redacting (SEC-082)."""
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    for logger in (logging.getLogger(), logging.getLogger("retrellysrag")):
        install_redaction(logger)


def main(
    argv: Sequence[str] | None = None, *, kinds: Mapping[str, JobHandler] | None = None
) -> int:
    """`python -m retrellysrag.storage.worker --data-home D [--corpus ID]... [--idle-exit S|never]
    [--yield]`. M0 ships no production job kind, so `kinds` is empty and the loop exits idle;
    tests pass their own table. Exit 0 after an idle or requested stop, 2 for a usage error, 1
    for any other error."""
    parser = argparse.ArgumentParser(prog="retrellysrag.storage.worker")
    parser.add_argument("--data-home", default=None)
    parser.add_argument("--corpus", action="append", default=None)
    parser.add_argument("--idle-exit", type=_idle_arg, default=300.0)
    parser.add_argument("--yield", dest="request_yield", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    setup_logging()
    raise_open_file_limit()  # STO-235
    stop = threading.Event()

    def request_stop(signum: int, frame: object) -> None:
        stop.set()

    for name in ("SIGINT", "SIGTERM"):
        number = getattr(signal, name, None)
        if number is not None:
            signal.signal(number, request_stop)
    try:
        settings = resolve_process_settings(
            {"data_home": args.data_home}, dict(os.environ), role="cli"
        )
        if settings.data_home is None:
            raise UsageError(detail={"argument": "--data-home"})
        result = run_worker(
            settings,
            kinds=kinds or {},
            corpora=args.corpus,
            idle_exit_s=args.idle_exit,
            request_yield=args.request_yield,
            stop=stop,
        )
    except UsageError as exc:
        print(f"usage error: {exc.code}", file=sys.stderr)
        return 2
    except RagError as exc:
        print(f"error: {exc.code}", file=sys.stderr)
        return 1
    print(json.dumps({"reason": result.reason, "jobs_run": result.jobs_run}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
