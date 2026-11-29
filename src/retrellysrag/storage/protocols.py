"""The storage `Protocol`s of M0 (spec 02 section 18, MST-040, STO-320).

Callers program against these and import them from `retrellysrag.storage`. Each follows the
public methods of its default class; a second implementation must pass the contract suite of
`tests/storage/contracts/`.

Return values are dataclasses (`retrellysrag.model.records` and the report dataclasses of the
storage modules), containers of them, `None` or builtin scalars (MST-041). Two transaction
handles, `ReadTxn` and `WriteTxn`, are the exception: they are what `CorpusStore.read` and
`write` hand to the code that runs statements. They return plain tuples, never `sqlite3.Row`.
`Migrator.open_for_read` and `open_for_write` return a `sqlite3.Connection`, so they are not
part of the `Migrator` protocol; only the default `Registry` and `CorpusStore` call them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import BinaryIO, Literal, Protocol, runtime_checkable

from retrellysrag.model.notices import Notice
from retrellysrag.model.records import (
    CorpusMeta,
    CorpusRecord,
    CorpusState,
    DeleteReport,
    EpochState,
    RediscoverReport,
)
from retrellysrag.storage.corpus import Exempt, ReadTxn, WriteTxn
from retrellysrag.storage.corpus import LeaseToken as StoreLeaseToken
from retrellysrag.storage.jobs import CostClass, FinalState, JobRecord, JobState, LeaseToken
from retrellysrag.storage.lease import AcquireResult, LeaseStatus
from retrellysrag.storage.maintenance import CheckReport, CollectReport
from retrellysrag.storage.migrate import Migration
from retrellysrag.storage.originals import OriginalRecord, PurgeReport, PutResult

__all__ = [
    "CorpusStore",
    "JobQueue",
    "Maintenance",
    "Migrator",
    "OriginalsStore",
    "Registry",
    "WorkerLease",
]


@runtime_checkable
class Registry(Protocol):
    """The corpus registry (STO-015 to STO-017, STO-033, STO-034)."""

    def readonly(self) -> bool: ...

    def pending_notices(self) -> list[Notice]: ...

    def list_corpora(self) -> list[CorpusRecord]: ...

    def get_corpus(self, corpus_id_or_uid: str) -> CorpusRecord: ...

    def corpus_dir(self, corpus_uid: str) -> Path: ...

    def create_corpus(self, corpus_id: str) -> CorpusRecord: ...

    def register(self, path: Path, *, as_id: str | None = None) -> CorpusRecord: ...

    def set_state(self, corpus_uid: str, state: CorpusState) -> None: ...

    def delete_corpus(self, corpus_uid: str) -> DeleteReport: ...

    def rediscover_corpora(self) -> RediscoverReport: ...

    def record_pending_approval(
        self,
        *,
        kind: Literal["tool_call", "consent", "cloud_permission", "download"],
        tool: str,
        parameters: dict,
        summary: str,
        requested_by: str,
    ) -> str: ...


@runtime_checkable
class CorpusStore(Protocol):
    """One corpus database: transactions, metadata and the index epoch (STO-050 to STO-053,
    STO-150 to STO-152)."""

    record: CorpusRecord
    mode: Literal["read", "write"]

    def close(self) -> None: ...

    def read(self, *, query_id: str | None = None) -> AbstractContextManager[ReadTxn]: ...

    def write(
        self,
        *,
        name: str,
        lease: StoreLeaseToken | None = None,
        content: bool = False,
        exempt: Exempt | None = None,
    ) -> AbstractContextManager[WriteTxn]: ...

    def fence_check(self, lease: StoreLeaseToken) -> None: ...

    def meta(self) -> CorpusMeta: ...

    def epoch(self, txn: ReadTxn | WriteTxn | None = None) -> EpochState: ...

    def bump_epoch(self, txn: WriteTxn, reason: str) -> int: ...

    def set_epoch_above(self, txn: WriteTxn, old_epoch: int) -> int: ...


@runtime_checkable
class OriginalsStore(Protocol):
    """Content-addressed originals (STO-140 to STO-143). `purge` is a content write and needs
    the held worker lease."""

    def put(self, stream: BinaryIO) -> PutResult: ...

    def open(self, content_sha256: str) -> BinaryIO: ...

    def exists(self, content_sha256: str) -> bool: ...

    def record(
        self, txn: WriteTxn, put: PutResult, *, source_version_id: str, has_secret: bool
    ) -> None: ...

    def list(self, *, exclude_secret: bool) -> list[OriginalRecord]: ...

    def usage(self) -> int: ...

    def purge(
        self, content_hashes: Iterable[str], *, lease: StoreLeaseToken | None = None
    ) -> PurgeReport: ...


@runtime_checkable
class JobQueue(Protocol):
    """The jobs of one corpus, without work items (STO-160 to STO-168)."""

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
    ) -> JobRecord: ...

    def get(self, job_id: str) -> JobRecord: ...

    def list(self, *, states: Iterable[JobState] | None = None) -> list[JobRecord]: ...

    def claim_next(
        self,
        lease: LeaseToken,
        *,
        skip_cpu_heavy: bool = False,
        kinds: Iterable[str] | None = None,
    ) -> JobRecord | None: ...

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
    ) -> None: ...

    def done_units(self, job_id: str) -> set[str]: ...

    def control_requested(self, job_id: str) -> Literal["none", "pause", "cancel"]: ...

    def should_preempt(
        self,
        lease: LeaseToken,
        job: JobRecord,
        *,
        skip_cpu_heavy: bool = False,
        kinds: Iterable[str] | None = None,
    ) -> bool: ...

    def requeue(self, lease: LeaseToken, job_id: str) -> None: ...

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
    ) -> None: ...

    def requeue_orphaned(self, lease: LeaseToken) -> list[str]: ...

    def set_control(self, job_id: str, control: Literal["pause", "cancel"]) -> JobRecord: ...

    def resume(self, job_id: str) -> JobRecord: ...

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
    ) -> None: ...

    def resolve_subject(self, lease: LeaseToken, kind: str, subject: str) -> None: ...

    def purge_finished(self, older_than: str) -> int: ...


@runtime_checkable
class WorkerLease(Protocol):
    """One holder per corpus (STO-190 to STO-196). The hooks of step 6 and of release are
    lists the worker fills before its first `try_acquire`."""

    holder_id: str
    on_acquire: list[Callable[[LeaseToken], None]]
    on_release: list[Callable[[LeaseToken], None]]

    def try_acquire(self, corpus_uid: str, *, request_yield: bool = False) -> AcquireResult: ...

    def release(self, token: LeaseToken, *, yielded: bool = False) -> None: ...

    def request_yield(self, corpus_uid: str) -> None: ...

    def yield_requested(self, token: LeaseToken) -> bool: ...

    def lost(self, token: LeaseToken) -> bool: ...

    def status(self, corpus_uid: str) -> LeaseStatus: ...


@runtime_checkable
class Maintenance(Protocol):
    """Collection and checks (STO-279 to STO-281, STO-286)."""

    def collect_tmp(self, *, apply: bool = False) -> CollectReport: ...

    def collect_tmp_hook(self, token: LeaseToken) -> None: ...

    def check_data_home(self) -> CheckReport: ...

    def check_corpus(self, corpus_uid: str, level: Literal["quick", "full"]) -> CheckReport: ...


@runtime_checkable
class Migrator(Protocol):
    """The migration runner (STO-250 to STO-257), read side. Opening a database for use is
    left to the default `Registry` and `CorpusStore`."""

    applied: list[Migration]
    pending_rebuilds: list[Migration]

    def known(self) -> list[Migration]: ...

    def current_version(self, path: Path) -> int: ...
