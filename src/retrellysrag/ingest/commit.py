"""The document commit (spec 01 section 9; M1 P1 Task 20).

`commit_version` writes one document and runs change propagation for the version it replaces,
inside the caller's write transaction (DAT-160). It never opens, commits or rolls back a
transaction: every statement goes through `txn`, the repositories of `storage` and
`index_changes`. The steps after step 2 are shared with the other operations and live in
`ingest.propagate`.

* An unchanged sync (the same `source_version_id` as the source's current version, the same
  `content_sha256`) returns at once and writes nothing (DAT-161). A known version with another
  status is a reappearance (DAT-082, P2's): `ValueError`.
* A version never arrives `stored`: `original_state = 'stored'` is reached only through
  `OriginalsStore.record`, in the same transaction after this call, because `record` checks that
  the object's file exists (STO-061; P1 plan choice 3's safety rests on that check). A
  `DocumentCommit` whose version says `stored` is refused with `ValueError`.

Error boundary (P1 plan, "Error boundaries"): nothing is caught. Any error in steps 1 to 10
propagates; the caller's transaction rolls back and P2 dead-letters the unit (DAT-160). The
audit of step 12 never raises (DAT-170).
"""

from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from retrellysrag.storage.chunks import ChunkRepo
from retrellysrag.storage.documents import DocumentRepo
from retrellysrag.tiers import IndexDelta, IndexingContext

if TYPE_CHECKING:
    from retrellysrag.model.data import DocumentCommit
    from retrellysrag.storage import CorpusStore
    from retrellysrag.storage.corpus import WriteTxn

__all__ = ["EMPTY_DELTA", "CommitContext", "PropagationReport", "commit_version"]

EMPTY_DELTA = IndexDelta(wanting_vector=(), counts=MappingProxyType({}), jobs=())
"""The delta of an operation that called no `index_changes`."""


@dataclass(frozen=True)
class CommitContext:
    """What one commit or propagation needs. The three settings are read by the caller from its
    snapshot with the corpus layer (`ConfigSnapshot.with_corpus`, CFG-003, CFG-006)."""

    store: CorpusStore  # bump_epoch only
    indexing: IndexingContext
    history_searchable: bool  # the corpus's ingest.history.searchable (DAT-074)
    retention_versions: int  # ingest.history.retention_versions (0: no limit, DAT-076)
    retention_days: int  # ingest.history.retention_days (0: no limit, DAT-076)
    now: str  # UTC timestamp used for every status time of the call


@dataclass(frozen=True)
class PropagationReport:
    """What one propagation did (spec 01 section 9).

    `lost`: the lost set (step 3), by `chunk_seq`; `lost_index_ids` holds their index ids in the
    same order, so `audit_lost` can be run again after the commit, when an expired chunk's row
    is gone. `unindexed`: chunks whose `indexed` flag cleared. `staled` and `tombstoned`: the
    artifacts that changed into those statuses (steps 6 and 7). `caches_purged`: 0 until the
    query-time LLM cache exists (M4). `audit`: the problems of step 12 (DAT-170). `ledger_event_id`:
    the event carrying the counts (`superseded`, else `added`; `removed`; `expired`;
    `reprocessed`), `None` when no event was written (an unchanged sync, the history job, an
    expiry pass that only lists earlier versions). `releasable_versions`: versions whose stored
    original `release_originals` releases after the commit (DAT-077, SR-7).

    `delta`: the one `index_changes` result. The caller enqueues the jobs `delta.jobs` names
    after the commit (ING-251), `embed` with `delta.wanting_vector` and the re-embed list
    `delta.reembed` (TIR-063). A crash between the commit and that enqueue loses the list: the
    changed chunks keep their new keyword rows and their old vectors, and nothing lists them
    again (spec 04 open point 13; M1 P2 settles it, ING-002's resume being one candidate)."""

    lost: tuple[str, ...]
    unindexed: int
    staled: int
    tombstoned: int
    caches_purged: int
    audit: tuple[str, ...]
    ledger_event_id: str | None
    delta: IndexDelta
    releasable_versions: tuple[str, ...] = ()
    lost_index_ids: tuple[int, ...] = ()


def nothing_done(*, releasable_versions: tuple[str, ...] = ()) -> PropagationReport:
    """The report of an operation that wrote nothing."""
    return PropagationReport(
        lost=(),
        unindexed=0,
        staled=0,
        tombstoned=0,
        caches_purged=0,
        audit=(),
        ledger_event_id=None,
        delta=EMPTY_DELTA,
        releasable_versions=releasable_versions,
    )


def check_document(doc: DocumentCommit) -> None:
    """Every record of `doc` names its source and version (`ValueError` naming the field)."""
    sid = doc.source.source_id
    vid = doc.version.source_version_id
    if doc.version.source_id != sid:
        raise ValueError("version.source_id differs from source.source_id")
    named = (
        ("text", (doc.text,)),
        ("placements", doc.placements),
        ("regions", doc.regions),
        ("tables", doc.tables),
        ("cells", doc.cells),
        ("secret_findings", doc.secret_findings),
        ("date_candidates", doc.date_candidates),
        ("origin", () if doc.origin is None else (doc.origin,)),
    )
    for field, records in named:
        if any(r.source_version_id != vid for r in records):
            raise ValueError(f"{field} names another source_version_id than the version")
    if any(c.source_id != sid for c in doc.chunks):
        raise ValueError("chunks name another source_id than the source")
    if doc.origin is not None and doc.origin.source_id != sid:
        raise ValueError("origin names another source_id than the source")


def commit_version(txn: WriteTxn, ctx: CommitContext, doc: DocumentCommit) -> PropagationReport:
    """Write `doc` as its source's current version and propagate the supersession of the version
    it replaces (spec 01 section 9 steps 1 to 12; epoch reason `document`)."""
    from retrellysrag.ingest import propagate as steps  # `propagate` imports this module

    started = time.monotonic()
    check_document(doc)
    docs = DocumentRepo(txn)
    chunks = ChunkRepo(txn)
    version = doc.version
    vid = version.source_version_id
    sid = doc.source.source_id
    known = docs.get_version(vid)
    source = docs.get_source(sid)
    if known is not None:
        if (
            source is not None
            and source.current_version_id == vid
            and known.status == "current"
            and known.content_sha256 == version.content_sha256
        ):
            return nothing_done()  # DAT-161: an unchanged sync runs none of this
        raise ValueError(
            f"version {vid} is stored with status {known.status}: a version that reappears is"
            " made current by the sync (DAT-082), not by commit_version"
        )
    if version.original_state == "stored":
        raise ValueError(
            "a version becomes stored only through OriginalsStore.record, which checks the"
            " object's file (STO-061); commit it as not_stored and record the original after"
        )
    old_id = source.current_version_id if source is not None else None
    before = chunks.chunks_of_version(old_id) if old_id is not None else []

    # Step 1: the new version's rows.
    if source is None:
        docs.add_source(dataclasses.replace(doc.source, status="active", current_version_id=vid))
    else:
        docs.update_source(
            sid,
            {
                "current_version_id": vid,
                "title": doc.source.title,
                "mimetype": doc.source.mimetype,
                "status": "active",
            },
        )
    docs.add_version(
        dataclasses.replace(
            version,
            status="current",
            searchable=True,
            superseded_at=None,
            removed_at=None,
            expired_at=None,
            replaced_by=None,
        )
    )
    rows = steps.write_document_rows(txn, doc)
    docs.add_date_candidates(doc.date_candidates)
    if doc.origin is not None:
        docs.add_origin(doc.origin)
    artifacts_added = steps.put_artifacts(txn, ctx, doc.artifacts)

    # Step 2: statuses (DAT-070).
    if old_id is not None:
        docs.update_version(
            old_id,
            {
                "status": "superseded",
                "superseded_at": ctx.now,
                "replaced_by": vid,
                "searchable": ctx.history_searchable,
            },
        )

    def events(counts: steps.Counts) -> str:
        added = steps.event(
            txn,
            ctx.now,
            sid,
            vid,
            "added",
            {"chunk_count": len(doc.placements), "content_sha256": version.content_sha256},
        )
        if old_id is None:
            return added
        return steps.event(
            txn,
            ctx.now,
            sid,
            old_id,
            "superseded",
            {"replaced_by": vid, **counts.detail()},
        )

    return steps.finish(
        txn,
        ctx,
        op="supersession" if old_id is not None else "add",
        reason="document",
        source_id=sid,
        versions=(vid,) if old_id is None else (old_id, vid),
        before=before,
        refresh=rows.seqs,
        artifacts_added=artifacts_added,
        write_events=events,
        at=ctx.now,
        started=started,
        header_changed=rows.header_changed,
    )
