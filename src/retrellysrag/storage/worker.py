"""The worker loop: acquire, recover, run jobs, checkpoint, release (spec 02 STO-190 to STO-196).

`run_worker` is a callable that tests and the Python entry point start; the `retrellys worker`
command of spec 11 (M1) wraps it. One thread runs the whole loop, so the corpus stores and job
queues it opens belong to the thread that calls `try_acquire` (their SQLite connections), and
the lease hooks run in that thread. The only other thread is the lease heartbeat, which uses
its own registry connections.

One tick, for every corpus the loop may serve:

* A corpus whose lease is held: give the lease back if another process asked for it
  (`yield_requested`), otherwise claim and run the next job. A machine-wide `cpu-heavy` slot is
  taken before the claim (STO-163); with no slot the claim skips the `cpu-heavy` class. A slot
  is kept while its job runs and given back when the job leaves `running`.
* A corpus whose lease is not held: if it has work this worker has a handler for (a due
  `queued` job, or a `running` one whose holder may be gone), try to acquire at most every
  `data.worker.election_poll_s` (STO-191). Acquire runs the step 6 hooks: recover the jobs of an
  older generation (STO-166), collect old temporary files (STO-279) and a passive checkpoint.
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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from retrellysrag.config.process import ProcessSettings, UsageError, resolve_process_settings
from retrellysrag.config.registry import default_registry
from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.notices import NoticeLog
from retrellysrag.model.records import CorpusRecord
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage.corpus import LeaseLost, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.jobs import JobRecord, LeaseToken, SqliteJobQueue
from retrellysrag.storage.lease import WorkerLease
from retrellysrag.storage.limits import raise_open_file_limit
from retrellysrag.storage.maintenance import Maintenance
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.slots import CpuHeavySlots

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
MIN_TICK_S = 0.05  # [CAL]
MAX_TICK_S = 1.0  # [CAL]


class JobStopped(Exception):
    """Raised by `JobContext.checkpoint` (or by a handler) when the job must stop now."""

    def __init__(self, reason: StopReason) -> None:
        super().__init__(reason)
        self.reason: StopReason = reason


@dataclass(frozen=True)
class JobContext:
    """What a handler gets: the claimed job, the lease token, and the corpus's queue and store."""

    job: JobRecord
    lease: LeaseToken
    queue: SqliteJobQueue
    store: SqliteCorpusStore
    lease_api: WorkerLease | None = field(default=None, repr=False, compare=False)
    stop_event: threading.Event | None = field(default=None, repr=False, compare=False)

    def done(self, unit_key: str) -> bool:
        """True when the unit already committed in an earlier run of this job (STO-162)."""
        return unit_key in self.queue.done_units(self.job.job_id)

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
        if self.queue.should_preempt(self.lease, self.job):
            return "preempt"
        return None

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
    ) -> None:
        """Commit one unit (STO-162), then raise `JobStopped` if the job should stop. A lost
        lease raises `LeaseLost` before anything is written."""
        self.queue.checkpoint(
            self.lease, self.job.job_id, unit_key, progress, apply, epoch_reason=epoch_reason
        )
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
    """Run `wal_checkpoint(mode)` on the store's connection without waiting for a reader.
    True when it completed; False when a reader or a writer blocked it (retry at the next
    tick) or SQLite refused."""
    conn = store._connection()  # the worker is part of storage and owns this connection
    if conn.in_transaction:
        return False
    try:
        old = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
        conn.execute("PRAGMA busy_timeout = 0").fetchall()
    except sqlite3.Error:
        return False
    try:
        busy = int(conn.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()[0])
    except sqlite3.Error:
        return False
    finally:
        conn.execute(f"PRAGMA busy_timeout = {old}").fetchall()
    return busy == 0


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
        self.lease.on_acquire.extend([self._requeue_orphaned, self._collect_tmp, self._passive])
        self.lease.on_release.append(self._on_release)
        snapshot = self.cfg.snapshot()
        self.wal_truncate_bytes = int(snapshot.get("data.sqlite.wal_truncate_bytes"))  # type: ignore[arg-type]
        self.poll_s = float(self.lease.election_poll_s)
        self.tick_s = min(max(self.poll_s / 4, MIN_TICK_S), MAX_TICK_S)
        self.corpora: dict[str, _Corpus] = {}
        self.next_refresh = 0.0
        self.jobs_run = 0

    # --- lease hooks (they run in this thread, inside try_acquire and release) -------------

    def _requeue_orphaned(self, token: LeaseToken) -> None:
        self.corpora[token.corpus_uid].queue.requeue_orphaned(token)

    def _collect_tmp(self, token: LeaseToken) -> None:
        self.maintenance.collect_tmp_hook(token)

    def _passive(self, token: LeaseToken) -> None:
        _wal_checkpoint(self.corpora[token.corpus_uid].store, "PASSIVE")

    def _on_release(self, token: LeaseToken) -> None:
        """The holder sets its `running` jobs `queued` (paused ones stay) and truncates the WAL."""
        state = self.corpora.get(token.corpus_uid)
        if state is None:
            return
        for job in state.queue.list(states=["running"]):
            if (job.lease_holder, job.lease_generation) == (token.holder_id, token.generation):
                try:
                    state.queue.requeue(token, job.job_id)
                except LeaseLost:
                    pass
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
            if record.state != "active" or record.corpus_uid in self.corpora:
                continue
            if self.only is not None and not ({record.corpus_id, record.corpus_uid} & self.only):
                continue
            try:
                store = SqliteCorpusStore.open(record, "write", self.cfg)
            except (RagError, OSError) as exc:
                code = exc.code if isinstance(exc, RagError) else type(exc).__name__
                log.warning(
                    "corpus could not be opened: corpus_uid=%s code=%s", record.corpus_uid, code
                )
                continue
            queue = SqliteJobQueue(store, self.cfg, slots=self.slots)
            self.corpora[record.corpus_uid] = _Corpus(record, store, queue)
        for uid in [u for u in self.corpora if u not in live]:
            self._drop(uid)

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
        result = self.lease.try_acquire(state.record.corpus_uid, request_yield=self.request_yield)
        if result.token is None:
            state.next_try = now + self.poll_s
            return False
        state.token = result.token
        return True

    def _step(self, state: _Corpus) -> bool:
        """One tick of one corpus. True when a job ran."""
        now = time.monotonic()
        token = state.token
        if token is not None and self.lease.lost(token):
            state.token = token = None
        if token is None:
            if not self._acquire(state, now):
                return False
            token = state.token
            assert token is not None
        if self.lease.yield_requested(token):
            self._give_back(state, yielded=True)
            return False
        if self._wal_size(state) > self.wal_truncate_bytes:
            self._truncate(state)
        if not self._has_work(state, running=False):
            if state.dirty:
                self._truncate(state)  # idle
            return False
        return self._claim_and_run(state, token)

    def _claim_and_run(self, state: _Corpus, token: LeaseToken) -> bool:
        slot = self.slots.try_take()
        try:
            job = state.queue.claim_next(token, skip_cpu_heavy=slot is None)
        except BaseException:
            if slot is not None:
                self.slots.release(slot)
            raise
        if slot is not None and (job is None or job.cost_class != "cpu-heavy"):
            self.slots.release(slot)
            slot = None
        if job is None:
            return False
        try:
            self._run(state, token, job)
        finally:
            if slot is not None:
                self.slots.release(slot)
        self.jobs_run += 1
        state.dirty = True
        _wal_checkpoint(state.store, "PASSIVE")
        return True

    def _run(self, state: _Corpus, token: LeaseToken, job: JobRecord) -> None:
        queue = state.queue
        ctx = JobContext(job, token, queue, state.store, self.lease, self.stop)
        started = time.monotonic()
        handler = self.kinds.get(job.kind)
        outcome: JobOutcome | None = None
        reason: StopReason | None = None
        if handler is None:
            outcome = JobOutcome("failed", None, {})
            log.warning("job has no handler: job_id=%s kind=%s", job.job_id, job.kind)
        else:
            try:
                outcome = handler(ctx)
            except JobStopped as stopped:
                reason = stopped.reason
            except LeaseLost:
                reason = "lease_lost"
            except RagError as exc:
                outcome = JobOutcome("failed", None, {}, exc.code)
            except Exception as exc:  # noqa: BLE001 - a handler's failure fails its job only
                log.warning(
                    "job handler failed: job_id=%s error=%s", job.job_id, type(exc).__name__
                )
                outcome = JobOutcome("failed", None, {})
        elapsed = round(time.monotonic() - started, 3)
        try:
            if outcome is not None:
                report = dict(outcome.report)
                timings = dict(report.get("timings") or {})
                timings.setdefault("run_s", elapsed)
                report["timings"] = timings
                queue.finish(
                    token,
                    job.job_id,
                    outcome.state,
                    result=outcome.result,
                    report=report,
                    error_code=outcome.error_code,
                )
            elif reason == "cancel":
                queue.finish(token, job.job_id, "cancelled", result=None, report={})
            elif reason == "pause":
                queue.finish(token, job.job_id, "paused", result=None, report={})
            elif reason in ("stop", "yield", "preempt"):
                queue.requeue(token, job.job_id)
        except LeaseLost:
            reason = "lease_lost"
        if reason == "yield":
            self._give_back(state, yielded=True)
        elif reason == "lease_lost":
            log.warning("lease lost during a job: job_id=%s", job.job_id)
            state.token = None

    # --- the loop --------------------------------------------------------------------------

    def run(self) -> WorkerExit:
        idle_since = time.monotonic()
        while True:
            if self.stop.is_set():
                return WorkerExit("stopped", self.jobs_run)
            now = time.monotonic()
            self._refresh(now)
            ran = False
            for state in list(self.corpora.values()):
                if self.stop.is_set():
                    break
                try:
                    ran = self._step(state) or ran
                except RagError as exc:
                    log.warning(
                        "worker step failed: corpus_uid=%s code=%s",
                        state.record.corpus_uid,
                        exc.code,
                    )
                if state.pending_truncate:
                    self._truncate(state)
            if ran:
                idle_since = time.monotonic()
                continue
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
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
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
