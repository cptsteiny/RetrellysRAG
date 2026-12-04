"""Rebuild and collection jobs, their enqueue helpers, and the lease-start checks (spec 02
STO-097, STO-111, STO-113, STO-114, STO-255, STO-282 to STO-284; M1 P1 plan Task 21).

**`rebuild_keyword_index`** (STO-283). Its units, each one checkpoint transaction (STO-162):

* the start (`r<n>:start`): drops any leftover `chunk_fts_new` and `chunk_trgm_new`, creates
  them with Task 16's one DDL (`create_rebuild_tables`) and writes the `corpus_meta` row
  `keyword_rebuild` (`chunk_seq_bound`, `artifact_seq_bound`, `options`, `covered_upto` 0). The
  tables and the row take their options from one `RebuildOptions` value (review R4-F8);
* consecutive index-id ranges of `data.keyword.rebuild_batch_ids` ids (at least 1, review
  R1-F8) up to the start bounds, chunk ranges then artifact ranges (`r<n>:<first id>`): the
  unit reads the current state of its range, writes the rows to the new tables and raises
  `covered_upto` to the range's upper end, all inside its checkpoint's `BEGIN IMMEDIATE`;
* the swap (`r<n>:swap`, `exempt="swap"`): the old tables dropped, the new ones renamed,
  `keyword_options` written from the row, `keyword_rebuild` and `keyword_rebuild_pending`
  deleted, the epoch raised with reason `index`.

A unit or swap that finds the row missing (a settings write or a migration discarded it), or
not at the `covered_upto` the unit follows, starts over in its own transaction: it deletes the
job's `job_checkpoints` rows, runs the start, and records `r<n+1>:start` as done (RR-7). The
round number `n` keeps the unit keys of a new round apart from the old round's, whose last key
the checkpoint still inserts after the unit's `apply`; a resumed job continues the highest
round whose start is recorded.

**`rebuild_vector_file`** (STO-113, STO-114, RR-5). A valid file with an even `seq` and room,
not compacting: `publish` (a sync, STO-120); otherwise `rebuild`. Without `worker.lock`
(`FileWritesStopped`, or writes not allowed after the sync) the handler raises
`JobStopped("preempt")`: the worker returns the job to `queued` in a fenced write, as at
preemption, with no dead letter, no failure and `crash_resumes` unchanged (STO-165); a lost
lease makes that write raise `LeaseLost` and the successor's recovery requeues it (STO-166).

**`collect_orphans`** (STO-282): `maintenance.collect_corpus_orphans` on the job's store.

**Enqueue helpers** (TIR-028): one job, cost class `free`, priority `PRIORITY_BACKGROUND`, the
row estimate counted in the enqueue's own transaction, unless one of its kind is `queued`,
`running` or `paused` (the check and the insert are one transaction).

**Lease-start checks** (`register_lease_hooks`): `recover_moved` at the front of `on_acquire`
(before M0's `collect_tmp`), `keyword_checks` at its end, Task 18's `vector_file_checks` on
`on_os_lock`.

Error classes (P1 plan, "Error boundaries"):

| Boundary | Error | Class |
|---|---|---|
| The three handlers | `STO_DB_BUSY` | retry: propagates; the worker requeues the job (Task 10) |
| The three handlers | `STO_DISK_FULL` | pause (`pause_reason = disk`), by the worker |
| The three handlers | `STO_DB_CORRUPT` | halt the corpus, by the worker |
| The three handlers | `LeaseLost` | stop; the next holder resumes from the checkpoints |
| `rebuild_vector_file` | `FileWritesStopped` | not a failure: `JobStopped("preempt")`, requeued |
| A keyword unit or swap | the progress row missing | not an error: start over (RR-7) |

The hooks: on `on_acquire`, a `RagError` other than `STO_DB_CORRUPT` is logged at warning, the
other hooks run, and the check runs again at the next acquire. On `on_acquire` and
`on_os_lock`, `LeaseLost` and `STO_DB_CORRUPT` propagate: the lease is given up (`try_acquire`
answers `held_elsewhere` for `LeaseLost`, Task 8 and review R5-F1) and the worker halts on
`STO_DB_CORRUPT`. Any other error of the `on_os_lock` hook propagates to Task 8, which logs
it, keeps file writes disallowed and runs the list again at the runner's next call.

Logging (STO-289): corpus uids, job ids, unit keys and counts, never document text or paths.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import replace

from retrellysrag.config.service import ConfigService
from retrellysrag.model.errors import RagError
from retrellysrag.model.ids import canonical_json, new_id
from retrellysrag.model.timefmt import utc_now
from retrellysrag.storage import vecfile
from retrellysrag.storage.artifacts import INDEX_ID_BASE, ArtifactRepo
from retrellysrag.storage.chunks import ChunkRepo
from retrellysrag.storage.corpus import ReadTxn, SqliteCorpusStore, WriteTxn
from retrellysrag.storage.embeddings import INDEXABLE_ARTIFACT_KINDS, SqliteVectorIndex
from retrellysrag.storage.jobs import PRIORITY_BACKGROUND, SqliteJobQueue, row_estimate
from retrellysrag.storage.keyword import (
    FTS_DDL,
    REBUILD_STATE_KEY,
    KeywordOptions,
    KeywordRebuild,
    RebuildOptions,
    SqliteKeywordIndex,
    create_rebuild_tables,
    rebuild_state,
    recorded_options,
)
from retrellysrag.storage.lease import WorkerLease, file_writes_allowed
from retrellysrag.storage.maintenance import (
    ORPHAN_BATCH,
    Maintenance,
    OrphanReport,
    collect_corpus_orphans,
)
from retrellysrag.storage.migrate import REBUILD_PENDING_KEY
from retrellysrag.storage.protocols import KeywordFields
from retrellysrag.storage.registry import SqliteRegistry
from retrellysrag.storage.settings import LEXICAL_SWITCH_KEY
from retrellysrag.storage.worker import JobContext, JobOutcome, JobStopped

log = logging.getLogger("retrellysrag.storage.rebuild")

__all__ = [
    "FTS_DDL",
    "ORPHAN_BATCH",
    "OrphanReport",
    "collect_orphans_job",
    "corpus_lexical",
    "enqueue_collect_orphans",
    "enqueue_history_unsearchable",
    "enqueue_keyword_rebuild",
    "keyword_checks",
    "rebuild_derived",
    "rebuild_keyword_index_job",
    "rebuild_vector_file_job",
    "register_lease_hooks",
]

KEYWORD_KIND = "rebuild_keyword_index"
VECTOR_KIND = vecfile.REBUILD_KIND
ORPHANS_KIND = "collect_orphans"
HISTORY_KIND = "history_unsearchable"
_PENDING_STATES = "('queued', 'running', 'paused')"
_HEADING_SEPARATOR = " > "  # TIR-027, as `tiers.indexing.keyword_fields` joins the heading
_KINDS_SQL = ", ".join(f"'{kind}'" for kind in INDEXABLE_ARTIFACT_KINDS)
_INDEXABLE_SQL = (
    f"SELECT count(*) FROM derived_artifacts WHERE status = 'valid' AND kind IN ({_KINDS_SQL})"
)


# --- configuration ---------------------------------------------------------------------------


def _snapshot_int(store: SqliteCorpusStore, key: str) -> int:
    return int(store._cfg.snapshot().get(key))  # type: ignore[arg-type]  # noqa: SLF001


def _configured_options(cfg: ConfigService) -> KeywordOptions:
    snap = cfg.snapshot()
    return KeywordOptions(
        split_identifiers=bool(snap.get("data.keyword.split_identifiers")),
        trigram=bool(snap.get("data.keyword.trigram")),
    )


def corpus_lexical(txn: ReadTxn) -> bool:
    """The corpus's `index.lexical`: its `corpus_settings` row when that holds a JSON boolean,
    else on. M1's tiers (P3) derive the switch from the tier; until then a corpus without the
    row is a T1 corpus, whose lexical switch is on."""
    rows = txn.query("SELECT value_json FROM corpus_settings WHERE key = ?", (LEXICAL_SWITCH_KEY,))
    if not rows:
        return True
    try:
        value = json.loads(str(rows[0][0]))
    except (ValueError, TypeError):
        return True
    return value if isinstance(value, bool) else True


# --- enqueue helpers (TIR-028) -----------------------------------------------------------------


def _enqueue_once(
    store: SqliteCorpusStore,
    kind: str,
    count: Callable[[WriteTxn], int],
    batch_rows: int,
    parameters: dict | None = None,
) -> str | None:
    """One job of `kind` (cost class `free`, `PRIORITY_BACKGROUND`, `row_estimate` of the rows
    `count` reads) unless one is queued, running or paused; the check, the count and the insert
    are one transaction. The job id or None."""
    with store.write(name="job.enqueue") as txn:
        if txn.query(f"SELECT 1 FROM jobs WHERE kind = ? AND state IN {_PENDING_STATES}", (kind,)):
            return None
        rows = count(txn)
        job_id = new_id("job")
        txn.execute(
            "INSERT INTO jobs (job_id, kind, cost_class, state, parameters_json, estimate_json,"
            " created_at, priority) VALUES (?, ?, 'free', 'queued', ?, ?, ?, ?)",
            (
                job_id,
                kind,
                canonical_json(parameters or {}),
                canonical_json(row_estimate(rows, batch_rows)),
                utc_now(),
                PRIORITY_BACKGROUND,
            ),
        )
    log.info("job enqueued: corpus_uid=%s job_id=%s kind=%s", store.record.corpus_uid, job_id, kind)
    return job_id


def _keyword_rows(txn: WriteTxn) -> int:
    chunks = int(txn.query("SELECT count(*) FROM chunks WHERE indexed = 1")[0][0])
    return chunks + int(txn.query(_INDEXABLE_SQL)[0][0])


def enqueue_keyword_rebuild(store: SqliteCorpusStore, queue: SqliteJobQueue) -> str | None:
    """One `rebuild_keyword_index` (STO-283 "one job at a time"). Rows: indexed chunks plus
    valid `table_summary` and `figure_description` artifacts (a `context_prefix` artifact is a
    field of its chunk's row); batch `data.keyword.rebuild_batch_ids`. `queue` names the
    corpus's queue; the insert is made in the store's transaction with the pending check."""
    del queue  # the check and the insert must share one transaction (`_enqueue_once`)
    batch = _snapshot_int(store, "data.keyword.rebuild_batch_ids")
    return _enqueue_once(store, KEYWORD_KIND, _keyword_rows, max(1, batch))


def _orphan_rows(txn: WriteTxn) -> int:
    orphans = int(txn.query("SELECT count(*) FROM embeddings WHERE orphaned_at IS NOT NULL")[0][0])
    unplaced = int(
        txn.query(
            "SELECT count(*) FROM chunks AS c WHERE NOT EXISTS (SELECT 1 FROM chunk_placements"
            " AS p JOIN source_versions AS v ON v.source_version_id = p.source_version_id"
            " WHERE p.chunk_seq = c.chunk_seq AND v.status <> 'expired')"
        )[0][0]
    )
    return orphans + unplaced


def enqueue_collect_orphans(store: SqliteCorpusStore, queue: SqliteJobQueue) -> str | None:
    """One `collect_orphans` (STO-282). Rows: orphaned `embeddings` rows plus chunks with no
    placement in a retained version; batch `ORPHAN_BATCH`."""
    del queue
    return _enqueue_once(store, ORPHANS_KIND, _orphan_rows, ORPHAN_BATCH)


def _history_rows(txn: WriteTxn) -> int:
    return int(
        txn.query(
            "SELECT count(DISTINCT source_id) FROM source_versions"
            " WHERE status = 'superseded' AND searchable = 1"
        )[0][0]
    )


def enqueue_history_unsearchable(store: SqliteCorpusStore, queue: SqliteJobQueue) -> str | None:
    """One `history_unsearchable` (DAT-074; P6 enqueues it). Rows: sources with a superseded
    `searchable = 1` version; batch 1 (one unit per source)."""
    del queue
    return _enqueue_once(store, HISTORY_KIND, _history_rows, 1)


def rebuild_derived(store: SqliteCorpusStore, queue: SqliteJobQueue) -> list[str]:
    """STO-284: enqueue the keyword rebuild and a rebuild of every vector file of a space that
    is not `retired` (no approximate index exists before M7). Returns the ids of the jobs it
    enqueued; a kind already pending is not enqueued again."""
    ids: list[str] = []
    keyword = enqueue_keyword_rebuild(store, queue)
    if keyword is not None:
        ids.append(keyword)
    with store.read() as txn:
        spaces = [
            str(r[0])
            for r in txn.query(
                "SELECT model_fingerprint FROM embedding_spaces WHERE state <> 'retired'"
                " ORDER BY model_fingerprint"
            )
        ]
    for fingerprint in spaces:
        job = vecfile.enqueue_rebuild(store, fingerprint)
        if job is not None:
            ids.append(job)
    return ids


# --- rebuild_keyword_index (STO-283) -----------------------------------------------------------


def _write_state(txn: WriteTxn, state: KeywordRebuild) -> None:
    """The `keyword_rebuild` row, JSON booleans and integers only, so `rebuild_state` reads it
    back as written (review FB4-F2)."""
    value = {
        "chunk_seq_bound": int(state.chunk_seq_bound),
        "artifact_seq_bound": int(state.artifact_seq_bound),
        "options": {
            "split_identifiers": bool(state.options.split_identifiers),
            "trigram": bool(state.options.trigram),
            "lexical": bool(state.options.lexical),
        },
        "covered_upto": int(state.covered_upto),
    }
    txn.execute(
        "INSERT INTO corpus_meta (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (REBUILD_STATE_KEY, json.dumps(value, sort_keys=True)),
    )


def _first_unit(txn: WriteTxn, configured: KeywordOptions) -> KeywordRebuild:
    """The start: the new tables and the row, from one `RebuildOptions` (review R4-F8), all read
    in this transaction."""
    options = RebuildOptions(
        split_identifiers=configured.split_identifiers,
        trigram=configured.trigram,
        lexical=corpus_lexical(txn),
    )
    create_rebuild_tables(txn, KeywordOptions(options.split_identifiers, options.trigram))
    chunk_bound = int(txn.query("SELECT COALESCE(MAX(chunk_seq), 0) FROM chunks")[0][0])
    high = txn.query("SELECT value FROM corpus_meta WHERE key = 'artifact_seq_high'")
    artifact_bound = int(high[0][0]) if high else 0
    state = KeywordRebuild(chunk_bound, artifact_bound, 0, options)
    _write_state(txn, state)
    return state


def _ranges(state: KeywordRebuild, batch: int) -> list[tuple[int, int]]:
    """Consecutive index-id ranges up to the start bounds: chunks from 1, then artifacts from
    `2^62 + 1` (STO-283, SR-3)."""
    out: list[tuple[int, int]] = []
    for low, top in (
        (1, state.chunk_seq_bound),
        (INDEX_ID_BASE + 1, INDEX_ID_BASE + state.artifact_seq_bound),
    ):
        while low <= top:
            high = min(low + batch - 1, top)
            out.append((low, high))
            low = high + 1
    return out


def _after_unit_read(txn: WriteTxn) -> None:
    """Seam: inside a range unit, after its read and before its writes (tests)."""


def _chunk_items(txn: WriteTxn, first: int, last: int) -> list[tuple[int, KeywordFields]]:
    """The `indexed` chunks of the range with their fields (TIR-027): heading path, index
    header, the valid `context_prefix` artifact's text (MST-064), the text."""
    artifacts = ArtifactRepo(txn)
    items: list[tuple[int, KeywordFields]] = []
    for seq, chunk_id, heading, header, text in txn.query(
        "SELECT chunk_seq, chunk_id, heading_path, index_header, text FROM chunks"
        " WHERE indexed = 1 AND chunk_seq BETWEEN ? AND ? ORDER BY chunk_seq",
        (first, last),
    ):
        prefix = artifacts.valid_context_prefix(str(chunk_id))
        fields = KeywordFields(
            heading=_HEADING_SEPARATOR.join(json.loads(str(heading))),
            header=header or "",
            prefix=prefix or "",
            body=str(text),
        )
        items.append((int(seq), fields))
    return items


def _artifact_items(txn: WriteTxn, first: int, last: int) -> list[tuple[int, KeywordFields]]:
    """The `valid` indexable artifacts of the range (TIR-029, STO-096): the grounding chunk's
    heading path and the artifact text. A `context_prefix` artifact never gets a row."""
    artifacts = ArtifactRepo(txn)
    chunks = ChunkRepo(txn)
    items: list[tuple[int, KeywordFields]] = []
    for artifact_id, seq, text in txn.query(
        "SELECT artifact_id, artifact_seq, text FROM derived_artifacts"
        f" WHERE status = 'valid' AND kind IN ({_KINDS_SQL}) AND text IS NOT NULL"
        " AND artifact_seq BETWEEN ? AND ? ORDER BY artifact_seq",
        (first - INDEX_ID_BASE, last - INDEX_ID_BASE),
    ):
        grounding = artifacts.grounding_chunk(str(artifact_id))
        chunk = None if grounding is None else chunks.get_chunk(grounding)
        heading = () if chunk is None else chunk.heading_path
        fields = KeywordFields(
            heading=_HEADING_SEPARATOR.join(heading), header="", prefix="", body=str(text)
        )
        items.append((INDEX_ID_BASE + int(seq), fields))
    return items


def _unit_rows(txn: WriteTxn, state: KeywordRebuild, first: int, last: int) -> int:
    """Read the current state of the range and write its rows to the new tables (STO-283):
    none while `options.lexical` is off (STO-093). Returns the rows written."""
    if not state.options.lexical:
        items: list[tuple[int, KeywordFields]] = []
    elif first < INDEX_ID_BASE:
        items = _chunk_items(txn, first, last)
    else:
        items = _artifact_items(txn, first, last)
    _after_unit_read(txn)
    index = SqliteKeywordIndex()
    for index_id, fields in items:
        index.add(txn, index_id, fields, table="rebuild")
    return len(items)


def _swap_tables(txn: WriteTxn, state: KeywordRebuild) -> None:
    """The swap's statements (STO-283): the old tables dropped (`chunk_trgm` too when the
    options now say no trigram), the new ones renamed, `keyword_options` from the row, the
    progress and pending rows deleted. The caller raises the epoch."""
    txn.execute("DROP TABLE chunk_fts")
    txn.execute("DROP TABLE IF EXISTS chunk_trgm")
    txn.execute("ALTER TABLE chunk_fts_new RENAME TO chunk_fts")
    if state.options.trigram:
        txn.execute("ALTER TABLE chunk_trgm_new RENAME TO chunk_trgm")
    options = {
        "split_identifiers": bool(state.options.split_identifiers),
        "trigram": bool(state.options.trigram),
    }
    txn.execute(
        "INSERT INTO corpus_meta (key, value) VALUES ('keyword_options', ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (json.dumps(options, sort_keys=True),),
    )
    txn.execute(
        "DELETE FROM corpus_meta WHERE key IN (?, ?)", (REBUILD_STATE_KEY, REBUILD_PENDING_KEY)
    )


def _round_of(keys: set[str]) -> int:
    """The highest round whose start is recorded (0 for a new job)."""
    rounds = [
        int(key[1 : key.index(":")])
        for key in keys
        if key.startswith("r") and key.endswith(":start") and key[1 : key.index(":")].isdigit()
    ]
    return max(rounds, default=0)


class _Rebuild:
    """One run of the keyword rebuild handler over one job."""

    def __init__(self, ctx: JobContext) -> None:
        self.ctx = ctx
        self.store = ctx.store
        self.job_id = ctx.job.job_id
        self.batch = max(1, _snapshot_int(ctx.store, "data.keyword.rebuild_batch_ids"))
        self.configured = _configured_options(ctx.store._cfg)  # noqa: SLF001
        self.round = _round_of(ctx.queue.done_units(self.job_id))
        self.restarted = False
        self.units = 0
        self.rows = 0

    def start_over(self, txn: WriteTxn) -> None:
        """RR-7: in this unit's transaction, delete the job's checkpoints and run the start
        of the next round, recorded as done."""
        txn.execute("DELETE FROM job_checkpoints WHERE job_id = ?", (self.job_id,))
        _first_unit(txn, self.configured)
        txn.execute(
            "INSERT INTO job_checkpoints (job_id, unit_key, done_at) VALUES (?, ?, ?)",
            (self.job_id, f"r{self.round + 1}:start", utc_now()),
        )
        self.restarted = True
        log.info(
            "keyword rebuild starts over: corpus_uid=%s job_id=%s round=%d",
            self.store.record.corpus_uid,
            self.job_id,
            self.round + 1,
        )

    def unit(self, first: int, last: int, follows: int) -> Callable[[WriteTxn], None]:
        def apply(txn: WriteTxn) -> None:
            state = rebuild_state(txn)
            if state is None or state.covered_upto != follows:
                self.start_over(txn)
                return
            self.rows += _unit_rows(txn, state, first, last)
            _write_state(txn, replace(state, covered_upto=last))

        return apply

    def swap(self, follows: int) -> Callable[[WriteTxn], None]:
        def apply(txn: WriteTxn) -> None:
            state = rebuild_state(txn)
            if state is None or state.covered_upto != follows:
                self.start_over(txn)
                return
            _swap_tables(txn, state)
            self.store.bump_epoch(txn, "index")
            if txn.epoch is None:  # the guard's own rule (MST-123), stated for the DDL
                raise RuntimeError("visible change without epoch raise")

        return apply

    def begin(self, txn: WriteTxn) -> None:
        _first_unit(txn, self.configured)

    def progress(self, covered: int) -> dict:
        return {"round": self.round, "units_done": self.units, "covered_upto": covered}

    def run(self) -> JobOutcome:
        ctx = self.ctx
        while True:
            self.restarted = False
            start = f"r{self.round}:start"
            if not ctx.done(start):
                ctx.checkpoint(start, self.progress(0), self.begin)
            with self.store.read() as txn:
                state = rebuild_state(txn)
            ranges = [] if state is None else _ranges(state, self.batch)
            follows = 0
            for first, last in ranges:
                key = f"r{self.round}:{first}"
                before, follows = follows, last
                if ctx.done(key):
                    continue
                ctx.checkpoint(key, self.progress(last), self.unit(first, last, before))
                self.units += 1
                if self.restarted:
                    break
            if not self.restarted:
                ctx.checkpoint(
                    f"r{self.round}:swap", self.progress(follows), self.swap(follows), exempt="swap"
                )
            if self.restarted:
                self.round += 1
                continue
            counts = {"units": self.units, "rows": self.rows, "rounds": self.round + 1}
            log.info(
                "keyword rebuild swapped: corpus_uid=%s job_id=%s units=%d rows=%d",
                self.store.record.corpus_uid,
                self.job_id,
                self.units,
                self.rows,
            )
            return JobOutcome("succeeded", {"rows": self.rows}, {"counts": counts})


def rebuild_keyword_index_job(ctx: JobContext) -> JobOutcome:
    """The `rebuild_keyword_index` handler (STO-283, STO-097). Catches nothing: the worker
    classes what propagates (module docstring)."""
    return _Rebuild(ctx).run()


# --- rebuild_vector_file (STO-113, STO-114) ----------------------------------------------------


def rebuild_vector_file_job(ctx: JobContext) -> JobOutcome:
    """The `rebuild_vector_file` handler; parameters `{"fingerprint", "compact"}` (RR-5)."""
    params = ctx.job.parameters
    fingerprint = str(params["fingerprint"])
    compact = bool(params.get("compact", False))
    store = ctx.store
    index = SqliteVectorIndex(store, store._cfg, store.record.path)  # noqa: SLF001
    try:
        if not compact:
            state = vecfile.file_state(store, fingerprint)
            if state.valid and not state.seq_odd:
                index.publish(ctx.lease, fingerprint)  # a sync (STO-120)
                if not file_writes_allowed(ctx.lease):
                    raise vecfile.FileWritesStopped("writes not allowed for the sync")
                with store.read() as txn:
                    delta = index.coverage(txn, fingerprint).delta_rows
                if delta == 0:
                    return JobOutcome(
                        "succeeded", {"action": "publish"}, {"counts": {"published": 1}}
                    )
        report = index.rebuild(ctx.lease, fingerprint, compact=compact)
    except vecfile.FileWritesStopped:
        log.warning(
            "vector file job stopped without worker.lock, requeued: corpus_uid=%s job_id=%s",
            store.record.corpus_uid,
            ctx.job.job_id,
        )
        raise JobStopped("preempt") from None
    return JobOutcome(
        "succeeded",
        {"action": "rebuild", "generation": report.generation, "file_name": report.file_name},
        {"counts": {"rows": report.rows, "live_rows": report.live_rows}},
    )


# --- collect_orphans (STO-282) -----------------------------------------------------------------


def collect_orphans_job(ctx: JobContext) -> JobOutcome:
    """The `collect_orphans` handler: `collect_corpus_orphans(apply=True)` under the job's
    lease. Catches nothing (a file kept after the retry rule is in the report, not an error)."""
    store = ctx.store
    report = collect_corpus_orphans(store, store._cfg, ctx.lease, apply=True)  # noqa: SLF001
    return JobOutcome(
        "succeeded",
        {"kept": list(report.kept)},
        {"counts": dict(report.counts), "bytes": dict(report.bytes_by_category)},
    )


# --- the lease-start checks (acquire step 6) ---------------------------------------------------


def keyword_checks(
    store: SqliteCorpusStore, queue: SqliteJobQueue, cfg: ConfigService
) -> tuple[str, ...]:
    """Acquire step 6's keyword checks (STO-097, STO-255, STO-283, SR-15): the recorded
    `keyword_options` against the configured `data.keyword.*` (a missing row differs, RR-3), a
    `keyword_rebuild_pending` row, and a `keyword_rebuild` row with no rebuild pending (one
    that ended `failed` or `cancelled`, SR-14). Any of them enqueues one rebuild unless one is
    queued, running or paused. Returns the ids enqueued."""
    configured = _configured_options(cfg)
    with store.read() as txn:
        recorded = recorded_options(txn)
        meta = dict(
            txn.query(
                "SELECT key, value FROM corpus_meta WHERE key IN (?, ?)",
                (REBUILD_PENDING_KEY, REBUILD_STATE_KEY),
            )
        )
    if recorded == configured and not meta:
        return ()
    job = enqueue_keyword_rebuild(store, queue)
    return () if job is None else (job,)


def _guarded(name: str, check: Callable[[], None], token: object) -> None:
    """Run one `on_acquire` check: `LeaseLost` and `STO_DB_CORRUPT` propagate (the lease is
    given up; the worker halts); any other storage error is logged and the next check runs
    (retried at the next acquire)."""
    try:
        check()
    except RagError as exc:
        if exc.code == "STO_DB_CORRUPT":
            raise
        log.warning(
            "lease start check failed, tried again at the next acquire:"
            " corpus_uid=%s check=%s code=%s",
            getattr(token, "corpus_uid", "?"),
            name,
            exc.code,
        )


def register_lease_hooks(lease: WorkerLease, registry: SqliteRegistry, cfg: ConfigService) -> None:
    """Install Task 21's acquire step 6 checks on `lease`: `recover_moved` at the front of
    `on_acquire` (before M0's `collect_tmp`, choice 3), `keyword_checks` at its end, and the
    vector-file checks on `on_os_lock` (Task 8 runs them once the holder holds `worker.lock`,
    on the thread that took it at step 3 or on the runner after a heartbeat-time take)."""
    maintenance = Maintenance(registry, cfg)

    def recover_moved(token: object) -> None:
        _guarded("recover_moved", lambda: maintenance.recover_moved_hook(token), token)  # type: ignore[arg-type]

    def run_keyword_checks(token: object) -> None:
        def check() -> None:
            record = registry.get_corpus(token.corpus_uid)  # type: ignore[attr-defined]
            with SqliteCorpusStore.open(record, "write", cfg) as store:
                keyword_checks(store, SqliteJobQueue(store, cfg), cfg)

        _guarded("keyword_checks", check, token)

    def vector_file_checks(token: object) -> None:
        maintenance.vector_file_checks(token)  # type: ignore[arg-type]

    lease.on_acquire.insert(0, recover_moved)
    lease.on_acquire.append(run_keyword_checks)
    lease.on_os_lock.append(vector_file_checks)
