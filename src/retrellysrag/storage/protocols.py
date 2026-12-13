"""The storage `Protocol`s (spec 02 section 18, MST-040, STO-320).

Callers program against these and import them from `retrellysrag.storage`. Each follows the
public methods of its default class; a second implementation must pass the contract suite of
`tests/storage/contracts/`.

Return values are dataclasses (`retrellysrag.model.records` and the report dataclasses of the
storage modules), containers of them, `None` or builtin scalars (MST-041). Two transaction
handles, `ReadTxn` and `WriteTxn`, are the exception: they are what `CorpusStore.read` and
`write` hand to the code that runs statements. They return plain tuples, never `sqlite3.Row`.
`Migrator.open_for_read` and `open_for_write` return a `sqlite3.Connection`, so they are not
part of the `Migrator` protocol; only the default `Registry` and `CorpusStore` call them.

M1 adds the two index protocols, `KeywordIndex` and `VectorIndex`, and the value types they take
and return, defined here so that the implementations (`storage/keyword.py`,
`storage/embeddings.py`, `storage/vecfile.py`) import them and define none of their own. A
vector crosses these protocols as `bytes` (little-endian float32, `dim` values), never as a
NumPy array (MST-041).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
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
from retrellysrag.storage.maintenance import CheckReport, CollectReport, OrphanReport
from retrellysrag.storage.migrate import Migration
from retrellysrag.storage.originals import OriginalRecord, PurgeReport, PutResult

__all__ = [
    "CorpusStore",
    "Coverage",
    "DeleteSpaceReport",
    "GenerationSweep",
    "JobQueue",
    "KeywordFields",
    "KeywordFilters",
    "KeywordIndex",
    "KeywordTable",
    "Maintenance",
    "Migrator",
    "MovedObject",
    "OriginalsStore",
    "RebuildReport",
    "Registry",
    "SpaceRecord",
    "StoredVector",
    "VectorIndex",
    "VectorRow",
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

    def create_corpus(
        self, corpus_id: str, *, sizing_tokenizer: str | None = None
    ) -> CorpusRecord: ...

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


@dataclass(frozen=True)
class MovedObject:
    """An object a purge moved aside and has not finished with (`tmp/purge-*`, STO-143,
    SR-26): its content hash (from the file name), its size, and its age in seconds (now minus
    the file's modification time, which the move set; RR-15)."""

    content_sha256: str
    size: int
    age_s: float


@runtime_checkable
class OriginalsStore(Protocol):
    """Content-addressed originals (STO-140 to STO-143). `purge`, `release` and
    `recover_moved` are content writes of the holder and need the held worker lease; they
    share a per-corpus purge mutex in the process (SR-17). `moved_pending` needs nothing."""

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

    def release(
        self, source_version_ids: Iterable[str], *, lease: StoreLeaseToken
    ) -> PurgeReport: ...

    def recover_moved(self, lease: StoreLeaseToken) -> int: ...

    def moved_pending(self) -> list[MovedObject]: ...


@runtime_checkable
class JobQueue(Protocol):
    """The jobs of one corpus, without work items (STO-160 to STO-168).

    From M1: `enqueue_in` and `find_present_in` work in the caller's transaction; both enqueue
    forms take `deferred` and the consent fields (STO-160); a checkpoint carries a `detail`
    read back by `unit_detail` and `unit_details` (STO-162); a document failure carries its
    hash and processing fingerprint (STO-167)."""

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
    ) -> JobRecord: ...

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
    ) -> str: ...

    def find_present_in(
        self, txn: ReadTxn | WriteTxn, kind: str, *, fingerprint: str
    ) -> str | None: ...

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
        detail: dict | None = None,
    ) -> None: ...

    def done_units(self, job_id: str) -> set[str]: ...

    def unit_detail(self, job_id: str, unit_key: str) -> dict | None: ...

    def unit_details(self, job_id: str, key_prefix: str) -> list[tuple[str, dict | None]]: ...

    def control_requested(self, job_id: str) -> Literal["none", "pause", "cancel"]: ...

    def should_preempt(
        self,
        lease: LeaseToken,
        job: JobRecord,
        *,
        skip_cpu_heavy: bool = False,
        kinds: Iterable[str] | None = None,
    ) -> bool: ...

    def requeue(
        self,
        lease: LeaseToken,
        job_id: str,
        *,
        not_before: str | None = None,
        busy_s: float | None = None,
        max_busy_s: float | None = None,
        report: dict | None = None,
    ) -> None: ...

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
        content_sha256: str | None = None,
        processing_fingerprint: str | None = None,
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

    # M1 (P1 Task 21, SR-26): orphan collection, the keyword rebuild's enqueue, and the two
    # acquire step 6 hooks the lease-start registration installs.
    def collect_orphans(
        self, corpus_uid: str, *, lease: StoreLeaseToken, apply: bool = False
    ) -> OrphanReport:
        """STO-282, under the lease; a dry run (`apply=False`) counts and deletes nothing."""
        ...

    def rebuild_keyword_index(self, corpus_uid: str) -> str | None:
        """Enqueue one `rebuild_keyword_index` job unless one is pending (STO-283)."""
        ...

    def recover_moved_hook(self, token: LeaseToken) -> None:
        """Acquire step 6, before `collect_tmp`: `recover_moved` of the corpus (STO-143)."""
        ...

    def vector_file_checks(self, token: LeaseToken) -> None:
        """The `on_os_lock` hook: the vector-file steps of acquire step 6 (STO-111)."""
        ...


@runtime_checkable
class Migrator(Protocol):
    """The migration runner (STO-250 to STO-257), read side. Opening a database for use is
    left to the default `Registry` and `CorpusStore`."""

    applied: list[Migration]
    pending_rebuilds: list[Migration]

    def known(self) -> list[Migration]: ...

    def current_version(self, path: Path) -> int: ...


# --- the index protocols of M1 (spec 02 sections 6 to 8 and 18) -------------------------------

KeywordTable = Literal["live", "rebuild"]
"""Which keyword tables a write goes to: `"live"` is `chunk_fts` (and `chunk_trgm`);
`"rebuild"` is `chunk_fts_new` and `chunk_trgm_new` while STO-283's rebuild runs."""


@dataclass(frozen=True)
class KeywordFields:
    """The text columns of one keyword row (spec 02 section 6); `ident` is computed from
    them (STO-092)."""

    heading: str
    header: str
    prefix: str
    body: str


@dataclass(frozen=True)
class KeywordFilters:
    """SQL filters applied to keyword search (STO-095)."""

    source_ids: frozenset[str] | None = None
    searchable_only: bool = True


@dataclass(frozen=True)
class SpaceRecord:
    """One `embedding_spaces` row (STO-101)."""

    model_fingerprint: str
    state: Literal["building", "active", "retired"]
    dim: int
    db_dtype: Literal["float16", "float32"]
    fingerprint_json: str
    file_name: str | None
    file_generation: int
    created_at: str
    retired_at: str | None


@dataclass(frozen=True)
class VectorRow:
    """A vector to store under an index id (STO-100, STO-108): `vector` is little-endian
    float32, `dim` values."""

    index_id: int
    vector: bytes
    index_text_sha256: str
    truncated: bool


@dataclass(frozen=True)
class StoredVector:
    """A stored `embeddings` row found by index-text hash (STO-102).

    `vector` is little-endian float32 bytes, `dim` values, like every vector that crosses a
    protocol (STO-320), whatever `db_dtype` the space stores; `copy_vector` stores it again.
    """

    embedding_id: int
    index_id: int
    vector: bytes
    index_text_sha256: str
    orphaned: bool


@dataclass(frozen=True)
class Coverage:
    """What `coverage` reports for one space (STO-105, STO-108). `marked` is the space's
    re-embed marks, `count_marked` with no limit: chunks whose vector serves stale text until
    it is replaced (spec 02 section 5, Re-embed marks)."""

    indexed: int
    with_vector: int
    file_rows: int
    file_live_rows: int
    delta_rows: int
    truncated: int
    share: float
    artifacts_indexed: int
    artifacts_with_vector: int
    marked: int


@dataclass(frozen=True)
class RebuildReport:
    """What one vector-file rebuild wrote (STO-113, STO-114)."""

    fingerprint: str
    generation: int
    file_name: str
    rows: int
    live_rows: int
    compacted: bool
    seconds: float


@dataclass(frozen=True)
class DeleteSpaceReport:
    """What deleting a retired space removed (STO-107)."""

    fingerprint: str
    rows_deleted: int
    files_removed: tuple[str, ...]
    files_kept: tuple[str, ...]


@dataclass(frozen=True)
class GenerationSweep:
    """What `sweep_leftovers` removed and kept (STO-116)."""

    removed: tuple[str, ...]
    kept: tuple[str, ...]
    bytes_freed: int


@runtime_checkable
class KeywordIndex(Protocol):
    """The keyword index (spec 02 section 6, STO-090 to STO-097). Every method runs inside a
    transaction its caller opened (TIR-025). `add` and `remove` with `table="live"` also apply
    the change to the rebuild tables while a keyword rebuild is in progress, whoever calls them
    (STO-283)."""

    def add(
        self,
        txn: WriteTxn,
        index_id: int,
        fields: KeywordFields,
        *,
        table: KeywordTable = "live",
    ) -> None: ...

    def remove(
        self, txn: WriteTxn, index_ids: Iterable[int], *, table: KeywordTable = "live"
    ) -> None: ...

    def search(
        self,
        txn: ReadTxn,
        expression: str,
        *,
        weights: tuple[float, float, float, float, float],
        limit: int,
        filters: KeywordFilters | None = None,
        notices: list[Notice] | None = None,
    ) -> list[tuple[int, float]]:
        """`(index_id, score)` pairs. While a migration's keyword rebuild is pending it returns
        no rows and appends `STO_KEYWORD_REBUILDING` to `notices` when given (STO-255)."""
        ...

    def trigram_search(self, txn: ReadTxn, substring: str, *, limit: int) -> list[int]:
        """Index ids whose chunk text contains `substring` (STO-094). `ValueError` when it has
        no run of 3 characters free of `%` and `_`."""
        ...

    def count(self, txn: ReadTxn) -> int: ...

    def has_rows(self, txn: ReadTxn, index_ids: Iterable[int]) -> set[int]:
        """The ids among `index_ids` that hold a row in the live tables (the DAT-170 audit,
        MST-040; review R9-F7)."""
        ...

    def available(self, txn: ReadTxn) -> bool:
        """False while a migration's keyword rebuild is pending (STO-255)."""
        ...


@runtime_checkable
class VectorIndex(Protocol):
    """Embeddings in SQLite and the mapped vector files (spec 02 sections 7 and 8). The M3
    methods (`build_beside`, `activate_space`, `reopen_space`, `abort_build`) are not here yet.

    The methods that take a `txn` run inside a transaction their caller opened. The methods
    that take a `lease` write vector files after a commit; a holder writes vector files only
    while it also holds `worker.lock` (`worker_leases.holds_os_lock`, STO-111). Without it such
    a call writes no file, and the SQLite delta serves the rows meanwhile (STO-120, STO-117).
    """

    def ensure_space(
        self,
        txn: WriteTxn,
        fingerprint: str,
        dim: int,
        fingerprint_json: str,
        *,
        created: list[str] | None = None,
    ) -> SpaceRecord:
        """The space of `fingerprint`, created `active` if the corpus has none (STO-101). Only
        the call that creates it appends `fingerprint` to `created` (when given), so the caller
        knows to raise the epoch with reason `space` in that transaction (STO-151, SR-19)."""
        ...

    def add(
        self,
        txn: WriteTxn,
        fingerprint: str,
        rows: Sequence[VectorRow],
        *,
        rejected: list[int] | None = None,
    ) -> list[int]:
        """Store `rows`, L2-normalized, in the space; return the `embedding_id`s of the stored
        rows, in order (STO-100, STO-109). A wrong length or an index id named twice raises
        `ValueError` before any write. A vector with a non-finite value or a zero norm is not
        stored: its index id is appended to `rejected` (when given) for the embed job to record
        as failed (STO-167), and the id's non-orphan row in the space, if any, is orphaned in
        the same call, so the id is wanting again ("the chunk gets no row")."""
        ...

    def find_vector(
        self, txn: ReadTxn, fingerprint: str, index_text_sha256: str
    ) -> StoredVector | None: ...

    def copy_vector(self, txn: WriteTxn, stored: StoredVector, index_id: int) -> int: ...

    def get_vectors(
        self, txn: ReadTxn, fingerprint: str, index_ids: Iterable[int]
    ) -> dict[int, bytes]:
        """Vectors as little-endian float32 bytes, whatever the stored dtype (STO-106)."""
        ...

    def orphan(self, txn: WriteTxn, index_ids: Iterable[int], *, drop_marks: bool = True) -> int:
        """Orphan the ids' rows in every space (STO-103). With `drop_marks` (unindexing) their
        re-embed marks are deleted in every space in the same transaction; TIR-025's dense-off
        orphan passes `drop_marks=False` and keeps them."""
        ...

    def live_ids(self, txn: ReadTxn, index_ids: Iterable[int]) -> set[int]:
        """The ids among `index_ids` with a non-orphan row in any space (the DAT-170 audit,
        MST-040; review R9-F7). Orphans are no index entry (STO-103)."""
        ...

    def wanting(self, txn: ReadTxn, fingerprint: str, *, limit: int) -> list[int]: ...

    def coverage(self, txn: ReadTxn, fingerprint: str) -> Coverage: ...

    # Re-embed marks (spec 02 section 5, Re-embed marks; TIR-063). A mark is deleted in the
    # transaction of its event: `add` (stored or refused) and `copy_vector` for that id and
    # space, `unmark`, `orphan` with `drop_marks`, and `delete_space`.

    def mark_reembed(self, txn: WriteTxn, index_ids: Sequence[int]) -> int:
        """One mark per id in every space of the corpus, whatever its `state`; returns the rows
        added. An id already marked keeps its one mark, its `mark_seq` and its first
        `marked_at` (no upsert, no `REPLACE`); with no space nothing is written (CH-056)."""
        ...

    def marked(
        self,
        txn: ReadTxn,
        fingerprint: str,
        *,
        max_mark_seq: int | None,
        after: int | None,
        limit: int,
    ) -> list[int]:
        """Ids marked in the space with `mark_seq` at most `max_mark_seq` (`None`: no limit),
        above `after`, in id order, at most `limit`. Reads no embeddings."""
        ...

    def count_marked(self, txn: ReadTxn, fingerprint: str, *, max_mark_seq: int | None) -> int:
        """The count of what `marked` lists for the same limit. Reads no embeddings."""
        ...

    def max_mark_seq(self, txn: ReadTxn) -> int:
        """The highest `mark_seq` ever given, 0 when none; a deleted mark does not lower it."""
        ...

    def count_wanting_or_marked(
        self,
        txn: ReadTxn,
        fingerprint: str,
        *,
        max_chunk_seq: int,
        max_artifact_seq: int,
        max_mark_seq: int,
        skip: Collection[tuple[int, int]] = (),
    ) -> int:
        """Write step 1's count (spec 04 section 5.3): distinct index ids within the three
        limits, not held out by `skip`, that want a vector (STO-105) or are marked in the
        space. A `skip` entry is (index id, `max_mark_seq()` at its refusal); the id is held out
        while it has an entry and no mark in the space above that entry's `mark_seq` (CH-058).
        Reads no `vector`."""
        ...

    def unmark(self, txn: WriteTxn, fingerprint: str, index_ids: Sequence[int]) -> int:
        """Delete the marks of these ids in this space only; returns how many."""
        ...

    def publish(self, lease: StoreLeaseToken, fingerprint: str) -> None:
        """Append the committed rows above the file's `high_water` (STO-111). Writes no file
        unless the holder also holds `worker.lock`; the delta serves the rows meanwhile."""
        ...

    def tombstone(self, lease: StoreLeaseToken, fingerprint: str, index_ids: Iterable[int]) -> None:
        """Tombstone file rows after the commit that unindexed them (STO-115). Writes no file
        unless the holder also holds `worker.lock`; confirmation drops the rows meanwhile
        (STO-117)."""
        ...

    def search_dense(
        self,
        txn: ReadTxn,
        fingerprint: str,
        query: bytes,
        k: int,
        allowed: frozenset[int] | None = None,
        *,
        notices: list[Notice] | None = None,
    ) -> list[tuple[int, float]]:
        """Exact top `k` `(index_id, score)` pairs by score (STO-121): the dot product with
        float32 of the stored value, cosine up to float16 rounding. Appends
        `STO_VECTOR_FILE_INVALID` or `STO_VECTOR_DELTA_LARGE` to `notices` when given."""
        ...

    def rebuild(
        self, lease: StoreLeaseToken, fingerprint: str, *, compact: bool = False
    ) -> RebuildReport:
        """Build the next file generation from SQLite (STO-113, STO-114). Only a holder that
        also holds `worker.lock` writes it; otherwise it writes no file."""
        ...

    def delete_space(self, lease: StoreLeaseToken, fingerprint: str) -> DeleteSpaceReport:
        """Delete a retired space's rows, its re-embed marks and its files (STO-107). Its files
        are removed only while the holder also holds `worker.lock`; otherwise no file is
        written or removed."""
        ...

    def tombstone_stale(self, lease: StoreLeaseToken, fingerprint: str) -> int:
        """Tombstone ids the file holds that have no non-orphan row (STO-115). For a holder
        that holds `worker.lock`."""
        ...

    def sweep_leftovers(self, lease: StoreLeaseToken) -> GenerationSweep:
        """Remove files above the current generation and `*.vec.*.tmp` files (STO-116). For a
        holder that holds `worker.lock`."""
        ...
