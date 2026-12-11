"""Change propagation (spec 01 section 9; M1 P1 Task 20).

Every operation here runs the steps of spec 01 section 9 inside the caller's write transaction,
never opening, committing or rolling back one (DAT-160). The steps after the status change are
shared (`finish`):

3. The lost set: chunks placed in the changed version before the change with no placement in a
   `current` version after it (`ChunkRepo.lost`).
4. `refresh_indexed` over the chunks of the old and new placements, then one `index_changes`:
   chunks that became indexed are added (with their stored `index_header`), chunks that became
   unindexed are removed (keyword rows deleted, vectors orphaned), new valid table summaries are
   added and indexable artifacts that left `valid` in steps 6 and 7 are removed. Chunks that
   stay indexed while their index text changes go in `changed` (row replaced, listed for
   re-embedding, TIR-025, TIR-063): the kept chunks whose `index_header` step 1 changed, and the
   support chunks of `context_prefix` artifacts that became or left `valid` (review R9-F1, F2).
5. to 7. The affected artifacts: direct dependents of the lost chunks, then of each artifact
   just changed, until none is added. A tombstoned artifact is skipped (it changes only through
   a rewrite, DAT-165; review R3-F1). Otherwise its `support` and `member` links whose input is
   live (a chunk placed in a `current` version, or a `valid` artifact) are counted: none makes
   it `tombstoned`, some make it `stale`. An artifact already `stale` that stays `stale` is not
   written again, so only status changes are counted.
8. The epoch is raised once with the operation's reason (STO-151). No query-time LLM cache
   exists before M4, so `caches_purged` is 0; result-cache entries are keyed by the epoch.
9. Chunk rows of the lost set with no placement in a retained version are deleted (DAT-011).
10. The ledger event(s) (DAT-073).
11. No regeneration job kind exists in M1 (lazy mode leaves stale artifacts).
12. `audit_lost` over the lost set, the last statement inside the transaction. Problems go to
    `PropagationReport.audit` and one error log line; nothing is raised (DAT-170).

Error boundaries (P1 plan, "Error boundaries"):

* Steps 1 to 10, any exception: fail. It propagates and the caller's transaction rolls back
  (DAT-160); P2 dead-letters the unit.
* Step 12, the audit finds rows: report. Error log and `PropagationReport.audit`, no rollback
  (DAT-170).
* The `history_unsearchable` handler catches nothing. The worker classes what propagates:
  `STO_DB_BUSY` retry (requeued for the next tick, Task 10), `STO_DISK_FULL` pause,
  `STO_DB_CORRUPT` halt, `LeaseLost` and `JobStopped` stop (M0).
* `release_originals` catches nothing: `LeaseLost`, `STO_DB_CORRUPT` and every other error of
  the release propagate. Versions not released stay `expired` and `stored`, and the next expiry
  pass lists them again (the release's own rule, P1 plan choice 3).

Logging (DAT-280): logger `retrellysrag.ingest.propagate`; one info line per operation with the
operation, source id, version ids, counts, `caches_purged` and `duration_ms`; the audit at
error with ids only. No line holds document text, a title or a URI.
"""

from __future__ import annotations

import dataclasses
import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from retrellysrag.ingest.commit import (
    EMPTY_DELTA,
    CommitContext,
    PropagationReport,
    check_document,
    nothing_done,
)
from retrellysrag.model.data import (
    ArtifactStatus,
    DerivationLink,
    DerivedArtifact,
    DocumentCommit,
    LedgerEvent,
    LedgerKind,
    SourceVersion,
)
from retrellysrag.model.ids import artifact_id as derive_artifact_id
from retrellysrag.model.ids import sha256_hex, uuid7
from retrellysrag.model.timefmt import parse_utc_text
from retrellysrag.storage.artifacts import ArtifactRepo, input_fingerprint
from retrellysrag.storage.chunks import ChunkRepo
from retrellysrag.storage.documents import DocumentRepo
from retrellysrag.storage.originals import PurgeReport
from retrellysrag.storage.worker import JobOutcome
from retrellysrag.tiers import AddedChunk, IndexDelta, index_changes

if TYPE_CHECKING:
    from retrellysrag.storage import LeaseToken, OriginalsStore
    from retrellysrag.storage.corpus import ReadTxn, WriteTxn
    from retrellysrag.storage.worker import JobContext, JobHandler
    from retrellysrag.tiers import IndexingContext

log = logging.getLogger("retrellysrag.ingest.propagate")

__all__ = [
    "Regeneration",
    "audit_lost",
    "expire_versions",
    "history_unsearchable_handler",
    "regenerate_artifact",
    "release_originals",
    "remove_source",
    "reprocess_version",
    "unsearch_superseded",
]

_LIVE_ROLES = frozenset({"support", "member"})  # step 6: links that ground an artifact
_REASON_LOST = "input_lost"
_REASON_CHANGED = "input_changed"
_REASON_REGENERATED = "regenerated"


@dataclass(frozen=True)
class Counts:
    """The counts a ledger event of a propagation carries (step 10)."""

    lost: int
    unindexed: int
    staled: int
    tombstoned: int

    def detail(self) -> dict[str, object]:
        return {
            "lost_chunks": self.lost,
            "chunks_unindexed": self.unindexed,
            "artifacts_staled": self.staled,
            "artifacts_tombstoned": self.tombstoned,
        }


# --- shared steps -------------------------------------------------------------------------------


def event(
    txn: WriteTxn, at: str, source_id: str, version_id: str, kind: LedgerKind, detail: dict
) -> str:
    """Append one ledger event (DAT-073) through `DocumentRepo`; returns its id."""
    event_id = str(uuid7())
    DocumentRepo(txn).append_event(LedgerEvent(event_id, at, source_id, version_id, kind, detail))
    return event_id


@dataclass(frozen=True)
class DocumentRows:
    """What step 1 wrote: the `chunk_seq` of each chunk of the document, and the ids of the
    kept chunks whose stored `index_header` it changed (spec 01 section 9 step 1)."""

    seqs: list[int]
    header_changed: list[str]


def write_document_rows(txn: WriteTxn, doc: DocumentCommit) -> DocumentRows:
    """Step 1's per-version rows of `doc`: text, chunks, placements, regions, tables and cells,
    secret findings. A chunk already stored keeps its row; when its incoming `index_header`
    differs from the stored one, the new header is written in place (`set_index_header`,
    spec 01 section 2.3, STO-093) and the chunk is named in `header_changed`, for `finish` to
    pass to `index_changes` in `changed` (TIR-025; review R9-F1)."""
    chunks = ChunkRepo(txn)
    vid = doc.version.source_version_id
    chunks.put_text(doc.text)
    seqs = [chunks.upsert_chunk(chunk) for chunk in doc.chunks]
    # A chunk inserted just now holds its header already, so only a kept chunk can change here.
    header_changed = [
        chunk.chunk_id
        for chunk in doc.chunks
        if chunks.set_index_header(chunk.chunk_id, chunk.index_header)
    ]
    chunks.put_placements(doc.placements)
    if doc.regions:
        chunks.put_regions(doc.regions)
    if doc.tables or doc.cells:
        chunks.put_tables(doc.tables, doc.cells)
    DocumentRepo(txn).replace_secret_findings(vid, doc.secret_findings)
    return DocumentRows(seqs, header_changed)


def put_artifacts(
    txn: WriteTxn,
    ctx: CommitContext,
    artifacts: Iterable[tuple[DerivedArtifact, tuple[DerivationLink, ...]]],
) -> list[str]:
    """Step 1's table summaries, by the rule of DAT-165 (`_put_artifact`). Returns the ids that
    became `valid` here (created or rewritten), for `index_changes`."""
    added: list[str] = []
    for artifact, links in artifacts:
        _, became_valid, _, _ = _put_artifact(
            txn, ctx, artifact, links, item_key=None, replaces=None
        )
        added.extend(became_valid)
    return added


def finish(
    txn: WriteTxn,
    ctx: CommitContext,
    *,
    op: str,
    reason: str,
    source_id: str,
    versions: tuple[str, ...],
    before: Iterable[int],
    refresh: Iterable[int],
    artifacts_added: Sequence[str],
    write_events: Callable[[Counts], str],
    at: str,
    started: float,
    releasable: tuple[str, ...] = (),
    header_changed: Sequence[str] = (),
) -> PropagationReport:
    """Steps 3 to 12 after the caller's steps 1 and 2 (module docstring). `before` holds the
    `chunk_seq`s the changed version placed before step 1; `refresh` the ones placed after;
    `header_changed` the kept chunks whose index header step 1 changed.

    `changed` of the one `index_changes` call (TIR-025) holds those chunks and the support
    chunks of the `context_prefix` artifacts that became `valid` in step 1 or left `valid` in
    steps 6 and 7 (spec 01 section 9 step 6, TIR-125 (a); review R9-F2); `index_changes` skips
    one that is not indexed or is added or removed in the same call."""
    chunks = ChunkRepo(txn)
    before = sorted(set(before))
    # Step 3: the lost set.
    lost_seqs = chunks.lost(before)
    names = chunks.chunk_ids(lost_seqs)
    lost = [(names[seq], seq) for seq in lost_seqs]
    lost_ids = [chunk_id for chunk_id, _ in lost]
    # Step 4, first half: the indexed flags (DAT-012).
    change = chunks.refresh_indexed({*before, *refresh})
    # Steps 5 to 7: artifacts.
    staled, tombstoned, left_valid = _artifact_closure(txn, at, lost_ids)
    # Step 4, second half: one call of the indexing entry point (TIR-025).
    added_names = chunks.chunk_ids(change.became_indexed)
    removed_names = chunks.chunk_ids(change.became_unindexed)
    added = [_added_chunk(chunks, added_names[seq]) for seq in change.became_indexed]
    prefixed = _prefix_support_chunks(txn, [*artifacts_added, *left_valid])
    stored = chunks.chunk_seqs([*header_changed, *prefixed])
    delta = index_changes(
        txn,
        ctx.indexing,
        added,
        [removed_names[seq] for seq in change.became_unindexed],
        list(artifacts_added),
        left_valid,
        changed=[
            _added_chunk(chunks, chunk_id)
            for chunk_id in dict.fromkeys([*header_changed, *prefixed])
            if chunk_id in stored
        ],
    )
    # Step 8: the epoch (STO-151); no LLM cache before M4.
    ctx.store.bump_epoch(txn, reason)
    caches_purged = 0
    # Step 9: chunk rows with no retained placement (DAT-011).
    gone = chunks.unplaced(lost_seqs)
    if gone:
        chunks.delete_chunks(gone)
    # Step 10: the ledger.
    counts = Counts(len(lost), len(change.became_unindexed), staled, tombstoned)
    event_id = write_events(counts)
    # Step 12: the audit, last, inside the transaction (DAT-170).
    audit = tuple(audit_lost(txn, lost_ids, indexing=ctx.indexing, index_ids=lost_seqs))
    report = PropagationReport(
        lost=tuple(lost_ids),
        unindexed=len(change.became_unindexed),
        staled=staled,
        tombstoned=tombstoned,
        caches_purged=caches_purged,
        audit=audit,
        ledger_event_id=event_id,
        delta=delta,
        releasable_versions=releasable,
        lost_index_ids=tuple(lost_seqs),
    )
    _log(op, source_id, versions, report, started)
    return report


def _added_chunk(chunks: ChunkRepo, chunk_id: str) -> AddedChunk:
    chunk = chunks.get_chunk(chunk_id)
    if chunk is None:  # refresh_indexed or step 1 just read or wrote it
        raise LookupError(f"no such chunk: {chunk_id}")
    return AddedChunk(chunk_id, chunk.index_header)


def _prefix_support_chunks(txn: WriteTxn, artifact_ids: Iterable[str]) -> list[str]:
    """The chunks with a `support` link from the `context_prefix` artifacts among
    `artifact_ids`, in order, once each: their index text holds the prefix (TIR-027), so a
    prefix that became or left `valid` changes it (TIR-125)."""
    repo = ArtifactRepo(txn)
    found: list[str] = []
    for artifact_id in dict.fromkeys(artifact_ids):
        artifact = repo.get(artifact_id)
        if artifact is None or artifact.kind != "context_prefix":
            continue
        found.extend(
            link.input_id
            for link in repo.links(artifact_id)
            if link.role == "support" and link.input_kind == "chunk"
        )
    return list(dict.fromkeys(found))


def _artifact_closure(
    txn: WriteTxn, at: str, lost_ids: Sequence[str]
) -> tuple[int, int, list[str]]:
    """Steps 5 to 7. Returns (staled, tombstoned, ids that left `valid`)."""
    repo = ArtifactRepo(txn)
    chunks = ChunkRepo(txn)
    staled = tombstoned = 0
    left_valid: list[str] = []
    frontier = (
        repo.dependents([("chunk", c) for c in lost_ids], transitive=False) if lost_ids else []
    )
    reason = _REASON_LOST
    while frontier:
        changed: list[str] = []
        for artifact_id in frontier:
            artifact = repo.get(artifact_id)
            if artifact is None or artifact.status == "tombstoned":
                continue  # R3-F1: only a rewrite changes a tombstoned artifact (DAT-165)
            target = "stale" if _has_live_support(repo, chunks, artifact_id) else "tombstoned"
            if target == artifact.status:
                continue
            repo.set_status(artifact_id, target, at=at, reason=reason)
            if artifact.status == "valid":
                left_valid.append(artifact_id)
            if target == "stale":
                staled += 1
            else:
                tombstoned += 1
            changed.append(artifact_id)
        frontier = (
            repo.dependents([("artifact", a) for a in changed], transitive=False) if changed else []
        )
        reason = _REASON_CHANGED
    return staled, tombstoned, left_valid


def _has_live_support(repo: ArtifactRepo, chunks: ChunkRepo, artifact_id: str) -> bool:
    """Step 6: does a `support` or `member` link name a live input?"""
    grounding = [link for link in repo.links(artifact_id) if link.role in _LIVE_ROLES]
    chunk_ids = [link.input_id for link in grounding if link.input_kind == "chunk"]
    if chunk_ids and chunks.live(chunks.chunk_seqs(chunk_ids).values()):
        return True
    for link in grounding:
        if link.input_kind == "artifact":
            found = repo.get(link.input_id)
            if found is not None and found.status == "valid":
                return True
    return False


def _log(
    op: str, source_id: str, versions: Sequence[str], report: PropagationReport, started: float
) -> None:
    log.info(
        "propagation op=%s source_id=%s versions=%s lost=%d unindexed=%d staled=%d"
        " tombstoned=%d caches_purged=%d duration_ms=%d",
        op,
        source_id,
        ",".join(versions),
        len(report.lost),
        report.unindexed,
        report.staled,
        report.tombstoned,
        report.caches_purged,
        round((time.monotonic() - started) * 1000),
    )
    if report.audit:
        log.error(
            "propagation audit found %d problems: op=%s source_id=%s problems=%s",
            len(report.audit),
            op,
            source_id,
            "; ".join(report.audit),
        )


# --- the audit (DAT-170) ------------------------------------------------------------------------


def audit_lost(
    txn: ReadTxn | WriteTxn,
    lost: Sequence[str],
    *,
    indexing: IndexingContext,
    index_ids: Sequence[int] | None = None,
) -> list[str]:
    """One string per problem with the lost chunks `lost`, naming ids only (DAT-170).

    `indexing` names the corpus's indexes: their rows are found through `KeywordIndex.has_rows`
    and `VectorIndex.live_ids`, so another backend's rows are seen too (MST-040; review R9-F7).
    `index_ids` gives each lost chunk's index id (its `chunk_seq`), in the order of `lost`; it
    lets a call after the commit check the index rows of a chunk whose row step 9 deleted.
    Without it, only chunks whose rows remain are checked for index rows.

    Checks: a `chunk_fts` row, or a non-orphan `embeddings` row, of a lost chunk that is no
    longer indexed, decided from its placements (no placement in a `searchable` version,
    DAT-012), not from the stored `indexed` flag, so a flag left unrefreshed cannot hide the rows
    it also left (review R9-F3; an indexed one is kept by searchable history, DAT-074; orphans
    are no index entry, DAT-147); a lost chunk whose `indexed` flag differs from its placements;
    a `valid` artifact with a link of any role to a lost chunk; a lost chunk placed in a
    `current` version, or with no retained placement and still a `chunks` row; an
    `llm_cache_inputs` row naming a lost chunk's text hash (only when the table exists, M4; the
    hash is read from the chunk row, so a deleted chunk's is not checked)."""
    ids = list(lost)
    if index_ids is not None and len(index_ids) != len(ids):
        raise ValueError("index_ids gives one index id per lost chunk")
    chunks = ChunkRepo(txn)
    artifacts = ArtifactRepo(txn)
    stored = chunks.chunk_seqs(ids)
    seqs = list(index_ids) if index_ids is not None else [stored.get(c) for c in ids]
    known = [seq for seq in seqs if seq is not None]
    indexed = chunks.indexed_by_placement(known)
    unindexed = [seq for seq in known if seq not in indexed]
    keyword_rows = indexing.keyword.has_rows(txn, unindexed)
    vector_rows = indexing.vectors.live_ids(txn, unindexed)
    live = chunks.live(stored.values())
    retained = set(stored.values()) - set(chunks.unplaced(stored.values()))
    rows = {chunk_id: chunks.get_chunk(chunk_id) for chunk_id in ids if chunk_id in stored}
    cached = chunks.cached_text_hashes(r.text_sha256 for r in rows.values() if r is not None)
    problems: list[str] = []
    for position, chunk_id in enumerate(ids):
        row = rows.get(chunk_id)
        seq = seqs[position]
        if row is not None and seq is not None and row.indexed != (seq in indexed):
            problems.append(
                f"indexed flag: lost chunk {chunk_id} (index id {seq}) has indexed ="
                f" {int(row.indexed)}, its placements say {int(seq in indexed)}"
            )
        if seq is not None and seq not in indexed:
            if seq in keyword_rows:
                problems.append(f"keyword: lost chunk {chunk_id} (index id {seq}) has a row")
            if seq in vector_rows:
                problems.append(f"vectors: lost chunk {chunk_id} (index id {seq}) has a vector")
        for artifact_id in artifacts.dependents([("chunk", chunk_id)], transitive=False):
            found = artifacts.get(artifact_id)
            if found is not None and found.status == "valid":
                problems.append(
                    f"artifact: valid artifact {artifact_id} links lost chunk {chunk_id}"
                )
        if row is not None and row.chunk_seq is not None:
            if row.chunk_seq in live:
                problems.append(
                    f"live reference: lost chunk {chunk_id} is placed in a current version"
                )
            if row.chunk_seq not in retained:
                problems.append(
                    f"live reference: lost chunk {chunk_id} has a row and no retained placement"
                )
            if row.text_sha256 in cached:
                problems.append(f"cache: an LLM cache entry has lost chunk {chunk_id} as input")
    return problems


# --- removal, expiry, reprocessing --------------------------------------------------------------


def remove_source(
    txn: WriteTxn, ctx: CommitContext, source_id: str, *, by_user: bool
) -> PropagationReport:
    """Remove a source (DAT-081): its current version becomes `removed`, the source `removed`
    with no current version; then propagation (epoch reason `propagation`). `ValueError` for an
    unknown source or one with no current version."""
    started = time.monotonic()
    docs = DocumentRepo(txn)
    source = docs.get_source(source_id)
    if source is None:
        raise ValueError(f"source {source_id} is not stored")
    vid = source.current_version_id
    if vid is None:
        raise ValueError(f"source {source_id} has no current version to remove")
    before = ChunkRepo(txn).chunks_of_version(vid)
    docs.update_version(vid, {"status": "removed", "removed_at": ctx.now, "searchable": False})
    docs.update_source(
        source_id, {"status": "removed", "current_version_id": None, "removed_by_user": by_user}
    )
    return finish(
        txn,
        ctx,
        op="removal",
        reason="propagation",
        source_id=source_id,
        versions=(vid,),
        before=before,
        refresh=before,
        artifacts_added=(),
        write_events=lambda c: event(txn, ctx.now, source_id, vid, "removed", c.detail()),
        at=ctx.now,
        started=started,
    )


def due_versions(
    versions: Sequence[SourceVersion], *, retention_versions: int, retention_days: int, now: str
) -> list[SourceVersion]:
    """The non-current versions DAT-076 expires, oldest first: those beyond the newest
    `retention_versions` (by `superseded_at`, else `removed_at`), and those non-current for
    longer than `retention_days` before `now`. 0 disables a limit."""
    noncurrent = [v for v in versions if v.status in ("superseded", "removed")]
    newest_first = sorted(noncurrent, key=lambda v: (_since(v), v.source_version_id), reverse=True)
    due: set[str] = set()
    if retention_versions > 0:
        due.update(v.source_version_id for v in newest_first[retention_versions:])
    if retention_days > 0:
        cutoff = parse_utc_text(now) - timedelta(days=retention_days)
        due.update(v.source_version_id for v in noncurrent if parse_utc_text(_since(v)) < cutoff)
    return [v for v in reversed(newest_first) if v.source_version_id in due]


def _since(version: SourceVersion) -> str:
    return version.superseded_at or version.removed_at or version.ingested_at


def expire_versions(
    txn: WriteTxn, ctx: CommitContext, source_id: str, *, now: str
) -> list[PropagationReport]:
    """Expire the source's due versions (DAT-076, DAT-077) in the caller's one transaction, one
    report per version, the epoch raised once (`propagation`). Each expired version loses its
    placements, regions, tables, cells, secret findings and extracted text; its row, date
    candidates and origin records stay.

    `releasable_versions` lists each version expired here whose original is `stored`; the first
    report also lists every `expired` version of the source still `stored` from an earlier pass
    (a crash between an expiry commit and its release). With nothing due, a single report with
    no event carries those, or the list is empty. `release_originals` runs after the commit."""
    docs = DocumentRepo(txn)
    if docs.get_source(source_id) is None:
        raise ValueError(f"source {source_id} is not stored")
    earlier = tuple(
        v.source_version_id
        for v in docs.versions(source_id, statuses=("expired",))
        if v.original_state == "stored"
    )
    due = due_versions(
        docs.versions(source_id),
        retention_versions=ctx.retention_versions,
        retention_days=ctx.retention_days,
        now=now,
    )
    reports = [_expire_one(txn, ctx, version, now) for version in due]
    if not reports:
        return [nothing_done(releasable_versions=earlier)] if earlier else []
    first = reports[0]
    reports[0] = dataclasses.replace(
        first, releasable_versions=tuple(dict.fromkeys((*earlier, *first.releasable_versions)))
    )
    return reports


def _expire_one(
    txn: WriteTxn, ctx: CommitContext, version: SourceVersion, now: str
) -> PropagationReport:
    started = time.monotonic()
    chunks = ChunkRepo(txn)
    docs = DocumentRepo(txn)
    vid = version.source_version_id
    sid = version.source_id
    before = chunks.chunks_of_version(vid)
    # Step 1 (DAT-077): the version's placements (regions first), tables, findings and text.
    chunks.delete_placements(vid)
    chunks.delete_tables(vid)
    docs.delete_secret_findings(vid)
    chunks.delete_text(vid)
    # Step 2.
    docs.update_version(vid, {"status": "expired", "expired_at": now, "searchable": False})
    return finish(
        txn,
        ctx,
        op="expiry",
        reason="propagation",
        source_id=sid,
        versions=(vid,),
        before=before,
        refresh=before,
        artifacts_added=(),
        write_events=lambda c: event(txn, now, sid, vid, "expired", c.detail()),
        at=now,
        started=started,
        releasable=(vid,) if version.original_state == "stored" else (),
    )


def reprocess_version(txn: WriteTxn, ctx: CommitContext, doc: DocumentCommit) -> PropagationReport:
    """Reprocess a stored version (DAT-166, MST-126): replace its text, placements, regions,
    tables, cells and secret findings, add its date candidates (DAT-092) and update the
    reprocess fields of DAT-071; no status changes; then propagation with the version as both
    the old and the new one (epoch reason `propagation`). `doc.origin` is not written: a
    reprocess acquires nothing (DAT-030). `ValueError` for an unknown or expired version."""
    started = time.monotonic()
    check_document(doc)
    docs = DocumentRepo(txn)
    chunks = ChunkRepo(txn)
    vid = doc.version.source_version_id
    sid = doc.source.source_id
    stored = docs.get_version(vid)
    if stored is None or stored.source_id != sid:
        raise ValueError(f"version {vid} of source {sid} is not stored")
    if stored.status == "expired":
        raise ValueError(f"version {vid} is expired and has no text to reprocess")
    before = chunks.chunks_of_version(vid)
    # Step 1.
    chunks.delete_placements(vid)
    chunks.delete_tables(vid)
    rows = write_document_rows(txn, doc)
    docs.add_date_candidates(doc.date_candidates)
    new = doc.version
    docs.update_version(
        vid,
        {
            "parser_name": new.parser_name,
            "parser_version": new.parser_version,
            "extracted_text_sha256": new.extracted_text_sha256,
            "processing_fingerprint": new.processing_fingerprint,
            "parse_status": new.parse_status,
            "doc_properties": None if new.doc_properties is None else dict(new.doc_properties),
            "scope_hints": None if new.scope_hints is None else dict(new.scope_hints),
            "page_count": new.page_count,
            "language": new.language,
            "original_has_secret": new.original_has_secret,
            "secret_scan_mode": new.secret_scan_mode,
            "secret_rules_version": new.secret_rules_version,
        },
        context="reprocess",
    )
    artifacts_added = put_artifacts(txn, ctx, doc.artifacts)

    def events(counts: Counts) -> str:
        return event(
            txn,
            ctx.now,
            sid,
            vid,
            "reprocessed",
            {
                "processing_fingerprint_before": stored.processing_fingerprint,
                "processing_fingerprint_after": new.processing_fingerprint,
                "chunk_count_before": len(before),
                "chunk_count_after": len(doc.placements),
                **counts.detail(),
            },
        )

    return finish(
        txn,
        ctx,
        op="reprocess",
        reason="propagation",
        source_id=sid,
        versions=(vid,),
        before=before,
        refresh=rows.seqs,
        artifacts_added=artifacts_added,
        write_events=events,
        at=ctx.now,
        started=started,
        header_changed=rows.header_changed,
    )


# --- searchable history turned off (DAT-074) -----------------------------------------------------


def unsearch_superseded(
    txn: WriteTxn, ctx: CommitContext, source_id: str, *, until: str | None = None
) -> PropagationReport:
    """Clear `searchable` on the source's superseded versions and take their chunks that are no
    longer indexed out of the indexes (DAT-074): steps 4, 8 and 12, epoch reason `propagation`,
    no ledger event (no status changes). Nothing is lost here (the lost set was handled at the
    supersession), so `lost` is empty; the audit runs over the chunks that became unindexed.
    With no searchable superseded version it writes nothing.

    `until` (a UTC timestamp) limits it to versions superseded at or before that time: history
    turned on again after it was turned off keeps the versions superseded afterwards
    searchable (DAT-074, review R9-F8). None: every superseded version."""
    started = time.monotonic()
    docs = DocumentRepo(txn)
    chunks = ChunkRepo(txn)
    targets = [
        v
        for v in docs.versions(source_id, statuses=("superseded",))
        if v.searchable and _superseded_by(v, until)
    ]
    if not targets:
        return nothing_done()
    seqs: set[int] = set()
    for version in targets:
        docs.update_version(version.source_version_id, {"searchable": False})
        seqs.update(chunks.chunks_of_version(version.source_version_id))
    change = chunks.refresh_indexed(seqs)
    added_names = chunks.chunk_ids(change.became_indexed)
    removed_names = chunks.chunk_ids(change.became_unindexed)
    unindexed = [removed_names[seq] for seq in change.became_unindexed]
    delta = index_changes(
        txn,
        ctx.indexing,
        [_added_chunk(chunks, added_names[seq]) for seq in change.became_indexed],
        unindexed,
        [],
        [],
    )
    ctx.store.bump_epoch(txn, "propagation")
    audit = tuple(
        audit_lost(txn, unindexed, indexing=ctx.indexing, index_ids=change.became_unindexed)
    )
    report = dataclasses.replace(nothing_done(), unindexed=len(unindexed), audit=audit, delta=delta)
    _log(
        "unsearch",
        source_id,
        tuple(v.source_version_id for v in targets),
        report,
        started,
    )
    return report


def _superseded_by(version: SourceVersion, until: str | None) -> bool:
    if until is None:
        return True
    return version.superseded_at is not None and version.superseded_at <= until


def history_unsearchable_handler(build: Callable[[JobContext], CommitContext]) -> JobHandler:
    """The `history_unsearchable` job (DAT-074). Its units are the `source_id`s with a
    superseded `searchable = 1` version superseded at or before the job's `created_at`, read in
    one read transaction at the start; each unit is one checkpoint whose transaction runs
    `unsearch_superseded` with that cutoff, and a unit already done is skipped (STO-162).
    `build` makes the `CommitContext` from the job context.

    The cutoff is the job's `created_at`: the settings write enqueues the job when history is
    turned off (P6), so a version superseded later was superseded with history on again (it
    stays searchable: "turning the setting on affects only versions superseded afterwards") or
    with history still off (it was never searchable). Both times are UTC text of one form
    (DAT-004), compared as text (review R9-F8).

    The handler catches nothing: `STO_DB_BUSY` propagates and the worker requeues the job for
    the next tick (Task 10); `STO_DISK_FULL` pauses it, `STO_DB_CORRUPT` halts the corpus, and
    `LeaseLost` or `JobStopped` stop it, all by the worker's rules (M0)."""

    def handler(ctx: JobContext) -> JobOutcome:
        until = ctx.job.created_at
        with ctx.store.read() as txn:
            units = DocumentRepo(txn).sources_with_searchable_superseded(until=until)
        commit = build(ctx)
        done = skipped = 0
        unindexed: list[int] = []
        for position, source_id in enumerate(units, start=1):
            if ctx.done(source_id):
                skipped += 1
                continue

            def apply(txn: WriteTxn, source_id: str = source_id) -> None:
                report = unsearch_superseded(txn, commit, source_id, until=until)
                unindexed.append(report.unindexed)

            ctx.checkpoint(
                source_id,
                {"units_done": position, "units_total": len(units)},
                apply,
                exempt="propagation",
            )
            done += 1
        counts = {"sources": done, "skipped": skipped, "chunks_unindexed": sum(unindexed)}
        return JobOutcome("succeeded", {"sources": done}, {"counts": counts})

    return handler


# --- regeneration (DAT-165) ---------------------------------------------------------------------


@dataclass(frozen=True)
class Regeneration:
    """What `regenerate_artifact` did (review R9-F6). `status`: the artifact's status after the
    call. `delta`: the result of its one `index_changes` call, `EMPTY_DELTA` when nothing was
    indexed or unindexed; `delta.jobs` names the `embed` job the caller enqueues after the
    commit (TIR-026, TIR-204)."""

    artifact_id: str
    status: ArtifactStatus
    delta: IndexDelta


def _put_artifact(
    txn: WriteTxn,
    ctx: CommitContext,
    artifact: DerivedArtifact,
    links: Sequence[DerivationLink],
    *,
    item_key: str | None,
    replaces: str | None,
) -> tuple[str, list[str], list[str], bool]:
    """DAT-165 without the index or the epoch. Returns (id, ids that became `valid`, ids that
    left `valid`, whether a row was written). The id is computed from the kind, the inputs, the
    generator and `item_key`; the links and the fingerprint are given that id.

    The links are checked first by spec 01 section 9 step 6 (`_status_of_links`; DAT-160,
    review R9-F4): an input lost since the generator read it (a regeneration accepted after a
    removal committed) keeps the artifact from becoming `valid`, and the artifact gets step 6's
    status instead, reason `input_lost`. A new id is created `stale`, or `tombstoned` with no
    text. An existing id that is not `valid` is rewritten (DAT-165: text, hash, `generated_at`
    and status) with status `stale`; with no live support it is left as it is, writing
    nothing."""
    if artifact.text is None:
        raise ValueError("a generated artifact has text")
    if artifact.text_sha256 != sha256_hex(artifact.text.encode("utf-8")):
        raise ValueError("text_sha256 does not match the artifact's text")
    generator_fp = artifact.generator.generator_fingerprint
    artifact_id = derive_artifact_id(
        artifact.kind, {link.input_id for link in links}, generator_fp, item_key
    )
    named = tuple(dataclasses.replace(link, artifact_id=artifact_id) for link in links)
    repo = ArtifactRepo(txn)
    existing = repo.get(artifact_id)
    if existing is not None and existing.status == "valid":
        return artifact_id, [], [], False  # skipped while valid
    target = _status_of_links(txn, named)
    if existing is not None:
        if target == "tombstoned":
            return artifact_id, [], [], False  # no live support: nothing to rewrite (DAT-160)
        repo.rewrite(
            artifact_id,
            text=artifact.text,
            text_sha256=artifact.text_sha256,
            generated_at=artifact.generated_at,
        )
        if target == "stale":  # in this transaction: no reader sees it `valid`
            repo.set_status(artifact_id, "stale", at=ctx.now, reason=_REASON_LOST)
            return artifact_id, [], [], True
        return artifact_id, [artifact_id], [], True
    valid = target == "valid"
    repo.create(
        dataclasses.replace(
            artifact,
            artifact_id=artifact_id,
            text=None if target == "tombstoned" else artifact.text,
            input_fingerprint=input_fingerprint(named, generator_fp),
            status=target,
            invalidated_at=None if valid else ctx.now,
            invalid_reason=None if valid else _REASON_LOST,
        ),
        named,
        item_key=item_key,
    )
    left: list[str] = []
    if replaces is not None and replaces != artifact_id:
        old = repo.get(replaces)
        if old is None:
            raise LookupError(f"no such artifact: {replaces}")
        if old.status != "tombstoned":
            repo.set_status(replaces, "tombstoned", at=ctx.now, reason=_REASON_REGENERATED)
            if old.status == "valid":
                left.append(replaces)
    return artifact_id, [artifact_id] if valid else [], left, True


def _status_of_links(txn: WriteTxn, links: Sequence[DerivationLink]) -> ArtifactStatus:
    """Spec 01 section 9 step 6 applied to an artifact's links before it is written: `valid`
    when every input is live (a chunk placed in a `current` version, or a `valid` artifact);
    otherwise `stale` when a `support` or `member` input is live, else `tombstoned`."""
    repo = ArtifactRepo(txn)
    chunks = ChunkRepo(txn)
    stored = chunks.chunk_seqs(link.input_id for link in links if link.input_kind == "chunk")
    live_seqs = chunks.live(stored.values())
    live_chunks = {chunk_id for chunk_id, seq in stored.items() if seq in live_seqs}

    def live(link: DerivationLink) -> bool:
        if link.input_kind == "chunk":
            return link.input_id in live_chunks
        found = repo.get(link.input_id)
        return found is not None and found.status == "valid"

    states = [(link.role, live(link)) for link in links]
    if all(ok for _, ok in states):
        return "valid"
    if any(ok for role, ok in states if role in _LIVE_ROLES):
        return "stale"
    return "tombstoned"


def regenerate_artifact(
    txn: WriteTxn,
    ctx: CommitContext,
    artifact: DerivedArtifact,
    links: Sequence[DerivationLink],
    *,
    item_key: str | None = None,
    replaces: str | None = None,
) -> Regeneration:
    """Regenerate an artifact (DAT-165). Same id and `valid`: returns it, writing nothing. Same
    id otherwise: `rewrite` (text, hash, `generated_at`, status). A new id: `create`, and the
    artifact `replaces` names is tombstoned. An input that is no longer live keeps it from
    becoming `valid` (DAT-160, `_put_artifact`). Index changes go through `index_changes`, whose
    delta is returned; the epoch is raised with `artifact` (inside a commit the commit's reason
    stands, STO-151). The caller enqueues the jobs `delta.jobs` names after the commit, `embed`
    with `delta.wanting_vector` and `delta.reembed`; a crash between the commit and that enqueue
    loses the re-embed list, until M1 P2 writes the job in the commit's transaction (TIR-063)."""
    artifact_id, added, removed, wrote = _put_artifact(
        txn, ctx, artifact, links, item_key=item_key, replaces=replaces
    )
    # A `context_prefix` that became or left `valid` changes its support chunk's index text:
    # this is the holder's own transaction, so the chunk's row follows here (TIR-125 (a),
    # STO-093; review R9-F2). A prefix accepted from a host-delegated work item (M4) must not
    # come through here: its accepting transaction leaves the row to the follow-on step (b).
    chunks = ChunkRepo(txn)
    prefixed = _prefix_support_chunks(txn, [*added, *removed])
    stored = chunks.chunk_seqs(prefixed)
    changed = [_added_chunk(chunks, chunk_id) for chunk_id in prefixed if chunk_id in stored]
    delta = EMPTY_DELTA
    if added or removed or changed:
        delta = index_changes(txn, ctx.indexing, [], [], added, removed, changed=changed)
    if wrote:
        ctx.store.bump_epoch(txn, "artifact")
    found = ArtifactRepo(txn).get(artifact_id)
    if found is None:  # _put_artifact just wrote or read it
        raise LookupError(f"no such artifact: {artifact_id}")
    return Regeneration(artifact_id, found.status, delta)


# --- originals after an expiry (DAT-077, SR-7) ---------------------------------------------------


def release_originals(
    originals: OriginalsStore, reports: Iterable[PropagationReport], *, lease: LeaseToken
) -> PurgeReport:
    """After the expiry commit, release the stored originals the reports list (DAT-077) with
    the per-version `OriginalsStore.release` (STO-143): each named version becomes `purged` with
    its own `original_purged` event, and an object is deleted only when no other version holds
    it as `stored`. With nothing to release it calls nothing and needs no lease.

    Nothing is caught: `LeaseLost`, `STO_DB_CORRUPT` and every other error of the release
    propagate (the release's own rule, P1 plan choice 3). Versions not released stay `expired`
    and `stored`, and the next expiry pass lists them again."""
    named = list(dict.fromkeys(v for report in reports for v in report.releasable_versions))
    if not named:
        return PurgeReport((), (), 0)
    result = originals.release(named, lease=lease)
    log.info(
        "originals released after expiry: versions=%d purged=%d failed=%d bytes_freed=%d",
        len(named),
        len(result.purged),
        len(result.failed),
        result.bytes_freed,
    )
    return result
