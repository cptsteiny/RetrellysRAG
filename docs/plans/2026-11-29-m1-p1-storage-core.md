# M1 Phase 1 Implementation Plan: Storage and records

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the `implementer` agent runs one task; at most four are in flight (CLAUDE.md).

| | |
|---|---|
| Status | draft, for the owner's approval with the phase map (stop 1 of the M1 kickoff) |
| Milestone | M1 - Tier 1 end to end (spec 16 section 4), phase P1 of `docs/plans/2026-11-29-m1-phases.md` |
| Written | 2026-11-29 |
| Requirement IDs | 90 (the P1 rows of the phase map, section 4), plus the M1 parts of STO-151, STO-255, STO-320 and CFG-053 |
| Phase exit | Section "Completion checks" below; the phase map's section 1 rules |

**A user can** (M1, spec 16 section 4): install the plugin or CLI, create a corpus, ingest
folders and files of the base formats, search with hybrid retrieval at T1, open and verify
citations, subscribe to corpora, export, import, snapshot and restore, approve gated actions
at a terminal, read `status` and `doctor`, give feedback, and run a golden-query comparison
against the two baselines. **After P1 alone** a developer can write a document version with
its chunks, tables and artifacts through one commit, search it by keyword and by vector from
Python, supersede, remove and expire it with change propagation, and rebuild every derived
index from SQLite. Nothing ingests a file yet (P2) and no tool exists yet (P6).

**Goal:** Build every M1 table and the storage and record layer the later phases write and
read: spec 01's records with their version rules, derived artifacts and change propagation;
the keyword index; embeddings in SQLite and the mapped vector files with exact search; the
indexing entry point of spec 04; the corpus configuration layer; rebuilds and orphan
collection; epoch noticing and relocation; disk usage and counts; and the six follow-ups of
the M0 review (STO-341 to STO-346).

**Architecture:** Storage stays the only subpackage that opens a database or a file of the
data home (M0). P1 adds repositories per entity group (`storage/documents.py`,
`storage/chunks.py`, `storage/artifacts.py`, `storage/settings.py`), the two index
implementations (`storage/keyword.py`, `storage/embeddings.py` with `storage/vecfile.py`),
and maintenance jobs (`storage/rebuild.py`). Every repository and index method runs inside a
transaction its caller opened and takes it as its first argument; none opens its own
(TIR-025). Record types live in `model/data.py` (master 3.3: `model/` holds the dataclasses of
spec 01). Two packages appear for the first time: `tiers/` with the indexing entry point of
spec 04 section 2.5 (`tiers/indexing.py`), and `ingest/` with the document commit and change
propagation of spec 01 sections 6 and 9 (`ingest/commit.py`, `ingest/propagate.py`), because
both run inside ingestion's document transaction and import storage, never the reverse.

**Tech Stack:** as M0, plus `numpy` (vector files; owner question at stop 1).

**Spec:** spec 16 section 4 and the P1 rows of the phase map; spec 02 sections 3, 5 to 8, 11,
16 to 21 and its open points 1, 8, 12, 14, 17; spec 01 sections 2, 4 (DAT-038), 6, 8, 9, 15;
spec 04 sections 2.4, 2.5; spec 12 sections 2 and 3.2, CFG-110, CFG-116, CFG-352; master
sections 3.3, 5, 9.1, 9.4. Read the decision log (D-001 to D-106) before any task.

## Global Constraints

All of M0's global constraints hold (`docs/plans/2026-11-20-m0-foundation.md`): uv-managed
Python 3.12 and 3.13; SQLite 3.43 or later with FTS5 (the uv-managed interpreters carry
3.53.1); hashes SHA-256 lowercase hex; UTC timestamps `YYYY-MM-DDTHH:MM:SS.sssZ`; the error
contract of MST-100; test names `test_<what>__<ID>[__<ID>]` with the ID's hyphen written as
an underscore; the `data_home` fixture with a space and a non-ASCII character in every test
that starts a process; no document text, query text or secret in a log line; no personal
name, email address or local user path in a committed file; nothing in `src/` downloads,
installs, `exec`s or `eval`s code. In addition:

- **Test first, red run quoted.** Every task's report quotes the failing run before the code.
  A test of existing M0 code is shown to fail on the code before the change in a scratch
  worktree (`git worktree add --detach <dir> HEAD`), never with `git stash`
  (`.claude/rules/testing.md`).
- **Shared tree.** Tasks of one wave touch disjoint files (the table "File ownership"). No
  agent runs `git stash`, `git checkout -- <path>`, `git reset` or `git clean`.
- **Transactions.** A repository or index method never opens a transaction and never
  commits. A write that changes a visible table raises the epoch in the same transaction
  (STO-151); the reason is the caller's, from the table of STO-151.
- **No NumPy across a protocol** (STO-320, MST-041). A vector crosses a protocol as `bytes`:
  little-endian float32, `dim` values. NumPy is imported only in `storage/embeddings.py`,
  `storage/vecfile.py` and their tests.
- **Error classes at boundaries.** Every boundary that catches an error states and tests
  which error means retry, pause, fail or halt (section "Error boundaries").
- **Platforms.** Every test runs on Windows, macOS and Linux in CI. A mapped file is never
  truncated, extended, overwritten or unlinked while current (STO-116); a test that unlinks a
  mapped generation branches by platform and never skips (the Windows sharing error is the
  expected outcome there).
- **Locks.** `OsLock` is not reentrant and does not exclude two threads of one process (spec
  02 section 18, M0 lessons R-30); code that takes `migrate.lock`, `worker.lock` or a new
  lock adds its own in-process mutex, as `migrate.py` and the lease do.

## Review Focus

Inputs the specs imply that no requirement names. Each has a test in the owning task.

1. **The bundled SQLite's FTS5 behaviour on all three systems** (spec 02 open point 1):
   contentless `chunk_fts` with `contentless_delete = 1`, deleting a row, and renaming
   `chunk_fts_new` to `chunk_fts` in one transaction; the external-content trigram table
   answering `LIKE '%…%'` (Choices, row 1). Task 16 runs them as tests, not probes.
2. **`dbstat` present or absent** (spec 02 open point 8): Task 24 tests both branches (the
   absent branch with a stubbed probe), and the CI log records which one each system took.
3. **A vector file unlinked while mapped**, on each system (spec 02 open point 6 (b)): Task
   18 tests that POSIX unlinks and Windows refuses with a sharing error that the collector
   retries later, and that a reader keeps its pages in both cases.
4. **A data home with a space and a non-ASCII character** under every new file path
   (`vectors/`, `evals/`, the generation file names): the `data_home` fixture.
5. **A crash between the embeddings commit and the file append**: the delta of STO-120 serves
   the rows (Task 18), and the next holder's acquire step 6 leaves the file usable (Task 21).

## Owner points for stop 1

| # | Point | Proposal |
|---|---|---|
| 1 | `numpy` bundles the GCC Fortran runtime (GPL-3.0-or-later WITH GCC-exception-3.1) and LAPACK (`BSD-3-Clause-Open-MPI`) in its Linux and Windows wheels (`docs/research/supply-chain/2026-11-numpy-register.md`) | Accept with a decision-log entry and a third-party notice; no alternative exists for the mapped exact search of D-031 |
| 2 | `lxml` (P2) bundles libiconv (LGPL-2.1) statically on every platform (`docs/research/supply-chain/2026-11-lxml-libiconv.md`) | The research recommends accepting with a decision-log entry and a third-party notice, with an optional extra as the exit; P2's plan follows the answer |
| 3 | The spec 02 clarifications of Task 1 (Choices, rows 1 to 4) | Written and reviewed as Task 1; they settle open points 1, 8, 14 and 17, which spec 02 leaves to the M1 plan |

## Choices this plan makes

Implementation choices within the specs, each recorded in spec 02 by Task 1 where it settles
an open point. None changes a decision.

| # | Choice | Reason |
|---|---|---|
| 1 | **`chunk_trgm` is an external-content FTS5 table over `chunks.text`** (`content = 'chunks'`, `content_rowid = 'chunk_seq'`, `tokenize = 'trigram'`, `detail = none`), deleted with FTS5's `delete` command before the chunk row goes. `chunk_fts` stays contentless as STO-093 states. Settles open point 1 | Probed on SQLite 3.53.1 (Python 3.12 and 3.13, 2026-11-29): a contentless trigram table answers no substring query (phrase queries need `detail = full`; `LIKE` sees null column values), while the external-content table answers `LIKE '%SONDecodeErr%'` through its index with `detail = none` and honours deletes. Contentless `chunk_fts` with `contentless_delete = 1` matched, deleted and was renamed in one transaction as spec 02 assumes |
| 2 | **Vector files are written only by the lease generation that built them** (settles open point 14 (b), STO-343): the header gets `writer_lease_generation` (8 bytes at offset 168) and the file name carries it, `vectors/<fingerprint>.<generation>.<lease generation>.vec`. A holder appends to or tombstones only a file stamped with its own lease generation. A file stamped otherwise is read-only to it: new rows are served from the SQLite delta (STO-120) and stale rows are dropped by confirmation (STO-117); the holder builds its own generation when the delta passes `data.vectors.delta_max_rows`, tombstones pass `data.vectors.compact_tombstone_pct` or capacity runs out (STO-112 to STO-114), so a takeover costs no immediate rebuild | Two processes never write one file, and a stale holder's late rename cannot replace a file the successor named, since the names differ. The cost of a takeover moves to the next scheduled rebuild |
| 3 | **An originals purge moves each object into the corpus's `tmp/` before its row transaction** and deletes it after the commit; a refused transaction moves it back (settles open point 14 (a), STO-343) | A stalled holder can no longer delete an object a successor's new version references: the successor's `put` finds the object gone and writes it again |
| 4 | **The read path of an older database** (settles open point 17): before its first read of a corpus whose `user_version` is below the code's, a process write-opens it once, which migrates it (STO-253); when it cannot (read-only registry or file system, STO-034), reads of that corpus are refused with `STO_SCHEMA_TOO_NEW`, whose hint already says to reopen it for writing | No feature runs against a schema that lacks its tables; no new code is needed in the catalogue |
| 5 | Record types are frozen dataclasses in `model/data.py`; repositories return them and accept them | MST-041, STO-320 |
| 6 | All M1 tables are created by two scripts, `storage/migrations/corpus/0002_m1.sql` and `storage/migrations/registry/0002_m1.sql`, declared additive (STO-252) | One schema task fixes the tables every phase uses; STO-251 lets a script be amended in place until the first release, and P7 freezes them |
| 7 | Production job handlers are collected by `engine/jobkinds.py`, `production_kinds() -> dict[str, JobHandler]`; P1 registers `rebuild_keyword_index`, `rebuild_vector_file`, `collect_orphans` and `history_unsearchable` | The worker loop takes a kinds map (M0); later phases add their kinds in one place |
| 8 | The process-wide epoch watch of STO-153 is `storage/notice.py`, `EpochWatch`, with drop callbacks other subsystems register (the mapped vector file in P1; the result cache and TIR-275 in P4) | One primary-key lookup per query (STO-153); no polling |

## New dependencies

| Package | Group | Licence | Register entry | Note |
|---|---|---|---|---|
| `numpy` (2.5.5, the newest release older than 7 days) | runtime | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` (PyPI `license_expression`) | `[numpy]` as proposed in `docs/research/supply-chain/2026-11-numpy-register.md`, release history read 2026-11-29 | Owner point 1. Trusted Publishing with attestations; no compromised release found; wheels for every supported platform on Python 3.12 and 3.13 |

No other dependency is added in P1.

## File structure

```
src/retrellysrag/
  model/data.py                       record types of spec 01 (Task 5)
  storage/
    protocols.py                      + KeywordIndex, VectorIndex, repository protocols (Task 5)
    __init__.py                       + exports (Task 5)
    migrations/corpus/0002_m1.sql     M1 corpus tables (Task 4)
    migrations/registry/0002_m1.sql   profiles, audit_events, snapshots, worker_leases.released_at (Task 4)
    documents.py                      sources, versions, ledger, origins, date candidates, secret findings (Task 13)
    chunks.py                         extracted texts, chunks, placements, regions, tables, cells (Task 14)
    artifacts.py                      derived artifacts, links, closure, index ids (Task 15)
    keyword.py                        KeywordIndex over chunk_fts and chunk_trgm (Task 16)
    settings.py                       corpus_settings rows (Task 6)
    embeddings.py                     VectorIndex, SQLite part (Task 17)
    vecfile.py                        vector files, exact search (Task 18)
    approvals.py                      pending-approval rules (Task 12)
    rebuild.py                        rebuild and orphan jobs, lease-start checks (Task 21)
    notice.py                         EpochWatch, relocation (Task 23)
    usage.py                          disk_usage, corpus_counts (Task 24)
  config/corpus_layer.py              the corpus layer (Task 6)
  tiers/__init__.py, tiers/indexing.py    index_changes, index text (Task 19)
  ingest/__init__.py, ingest/commit.py, ingest/propagate.py    document commit, propagation (Task 20)
  engine/jobkinds.py                  production job kinds (Task 21)
tools/trace_check.py                  + --phase (Task 2)
tests/{model,storage,config,tiers,ingest,engine,tools,docs}/...
```

## Interfaces

The signatures every task builds against. A task may add private helpers and keyword
arguments with defaults; changing one of these signatures is a deviation recorded in the task
report and agreed by the coordinator before connected tasks start.

```python
# model/data.py (Task 5). Frozen dataclasses; fields as spec 01 section 2 and sections 3, 4,
# 8.1, plus the physical additions of spec 02 section 5 named here.
SourceStatus = Literal["active", "removed"]
VersionStatus = Literal["current", "superseded", "removed", "expired"]
ParseStatus = Literal["ok", "partial", "failed", "no_text"]
OriginalState = Literal["stored", "purged", "not_stored"]
IngestState = Literal["acquired", "indexed", "recorded", "failed"]
BlockType = Literal["paragraph", "code", "table", "figure", "list", "heading", "formula"]
LedgerKind = Literal["added", "superseded", "removed", "expired", "reprocessed",
                     "original_stored", "original_purged"]
ArtifactKind = Literal["context_prefix", "table_summary", "figure_description", "entity",
                       "relation", "community_report", "corpus_card"]
ArtifactStatus = Literal["valid", "stale", "tombstoned"]
LinkRole = Literal["support", "context", "member"]
class Source; class SourceVersion; class ExtractedText; class Chunk; class ChunkPlacement
class ChunkRegion; class TableRecord; class TableCell; class SecretFinding; class DateCandidate
class OriginRecord; class LedgerEvent; class Generator; class DerivationLink; class DerivedArtifact
@dataclass(frozen=True)
class DocumentCommit:            # what one document transaction writes (spec 01 section 9 step 1)
    source: Source; version: SourceVersion; text: ExtractedText
    chunks: tuple[Chunk, ...]; placements: tuple[ChunkPlacement, ...]; regions: tuple[ChunkRegion, ...]
    tables: tuple[TableRecord, ...]; cells: tuple[TableCell, ...]
    secret_findings: tuple[SecretFinding, ...]; date_candidates: tuple[DateCandidate, ...]
    origin: OriginRecord | None
    artifacts: tuple[tuple[DerivedArtifact, tuple[DerivationLink, ...]], ...]   # table summaries

# storage repositories (Tasks 13 to 15, 6): constructed over a transaction.
class DocumentRepo:   # storage/documents.py
    def __init__(self, txn: ReadTxn | WriteTxn) -> None
    # sources, versions (update_version refuses a field DAT-071 does not allow), ledger events
    # (append only), origin records, date candidates, secret findings
class ChunkRepo:      # storage/chunks.py
    def __init__(self, txn: ReadTxn | WriteTxn, *, compression_level: int = 6) -> None
    # extracted texts (zlib, STO-075), chunks (upsert by chunk_id returns chunk_seq), placements,
    # regions, tables, cells, indexed flags (DAT-012), lost and unplaced chunks (DAT-011)
class ArtifactRepo:   # storage/artifacts.py
    def __init__(self, txn: ReadTxn | WriteTxn) -> None
    # artifacts with generator records and links; dependents, transitive (DAT-143);
    # input_fingerprint recomputed (DAT-145); index_id = 2**62 + artifact_seq (STO-108);
    # resolve_index_id(index_id) -> tuple[Literal["chunk", "artifact"], str]
class CorpusSettings: # storage/settings.py
    def rows(self, txn: ReadTxn) -> list[tuple[str, str]]          # (key, value_json)
    def set(self, txn: WriteTxn, key: str, value_json: str) -> None
    def unset(self, txn: WriteTxn, key: str) -> None

# config/corpus_layer.py (Task 6)
def corpus_layer(rows: Iterable[tuple[str, str]], *, corpus_id: str, meta: CorpusMeta) -> LoadedLayer
class ConfigSnapshot:            # config/resolver.py, M0, gains:
    def with_corpus(self, layer: LoadedLayer) -> ConfigSnapshot      # CFG-003, CFG-006
def affects_queries(key: str) -> bool                                # the Aq column (CFG-038)

# storage/keyword.py (Task 16); protocol KeywordIndex in storage/protocols.py (Task 5)
@dataclass(frozen=True)
class KeywordFields: heading: str; header: str; prefix: str; body: str
@dataclass(frozen=True)
class KeywordFilters: source_ids: frozenset[str] | None = None; searchable_only: bool = True
class SqliteKeywordIndex:
    def add(self, txn: WriteTxn, index_id: int, fields: KeywordFields) -> None
    def remove(self, txn: WriteTxn, index_ids: Iterable[int]) -> None
    def search(self, txn: ReadTxn, expression: str, *, weights: tuple[float, float, float, float, float],
               limit: int, filters: KeywordFilters | None = None) -> list[tuple[int, float]]
    def trigram_search(self, txn: ReadTxn, substring: str, *, limit: int) -> list[int]
    def count(self, txn: ReadTxn) -> int
    def available(self, txn: ReadTxn) -> bool        # false while a migration's rebuild is pending (STO-255)
def split_identifiers(text: str) -> str              # the `ident` column (STO-092)

# storage/embeddings.py (Task 17) and storage/vecfile.py (Task 18); protocol VectorIndex (Task 5)
@dataclass(frozen=True)
class SpaceRecord: model_fingerprint: str; state: Literal["building", "active", "retired"]; dim: int
    db_dtype: Literal["float16", "float32"]; fingerprint_json: str; file_name: str | None
    file_generation: int; created_at: str; retired_at: str | None
@dataclass(frozen=True)
class VectorRow: index_id: int; vector: bytes; index_text_sha256: str; truncated: bool
@dataclass(frozen=True)
class StoredVector: embedding_id: int; index_id: int; vector: bytes; index_text_sha256: str; orphaned: bool
@dataclass(frozen=True)
class Coverage: indexed: int; with_vector: int; file_rows: int; file_live_rows: int; delta_rows: int
    truncated: int; share: float; artifacts_indexed: int; artifacts_with_vector: int
class SqliteVectorIndex:
    def ensure_space(self, txn: WriteTxn, fingerprint: str, dim: int, fingerprint_json: str) -> SpaceRecord
    def add(self, txn: WriteTxn, fingerprint: str, rows: Sequence[VectorRow]) -> list[int]
    def find_vector(self, txn: ReadTxn, fingerprint: str, index_text_sha256: str) -> StoredVector | None
    def copy_vector(self, txn: WriteTxn, stored: StoredVector, index_id: int) -> int
    def get_vectors(self, txn: ReadTxn, fingerprint: str, index_ids: Iterable[int]) -> dict[int, bytes]
    def orphan(self, txn: WriteTxn, index_ids: Iterable[int]) -> int
    def wanting(self, txn: ReadTxn, fingerprint: str, *, limit: int) -> list[int]
    def coverage(self, txn: ReadTxn, fingerprint: str) -> Coverage
    # Task 18:
    def publish(self, lease: LeaseToken, fingerprint: str) -> None           # append after commit (STO-111)
    def tombstone(self, lease: LeaseToken, fingerprint: str, index_ids: Iterable[int]) -> None
    def search_dense(self, txn: ReadTxn, fingerprint: str, query: bytes, k: int,
                     allowed: frozenset[int] | None = None) -> list[tuple[int, float]]
    def rebuild(self, lease: LeaseToken, fingerprint: str, *, compact: bool = False) -> RebuildReport
    def delete_space(self, lease: LeaseToken, fingerprint: str) -> DeleteSpaceReport

# tiers/indexing.py (Task 19)
@dataclass(frozen=True)
class AddedChunk: chunk_id: str; index_header: str | None
@dataclass(frozen=True)
class IndexingContext: keyword: KeywordIndex; vectors: VectorIndex; lexical: bool; dense: bool
    embed_fingerprint: str | None; eager: frozenset[str]
@dataclass(frozen=True)
class IndexDelta: wanting_vector: tuple[int, ...]; counts: Mapping[str, int]; jobs: tuple[str, ...]
def build_index_text(heading_path: Sequence[str], index_header: str | None, prefix: str | None, text: str) -> str
def index_changes(txn: WriteTxn, ctx: IndexingContext, added: Sequence[AddedChunk], removed: Sequence[str],
                  artifacts_added: Sequence[str], artifacts_removed: Sequence[str]) -> IndexDelta

# ingest/commit.py and ingest/propagate.py (Task 20)
@dataclass(frozen=True)
class PropagationReport: lost: tuple[str, ...]; unindexed: int; staled: int; tombstoned: int
    caches_purged: int; audit: tuple[str, ...]; ledger_event_id: str; delta: IndexDelta
def commit_version(txn: WriteTxn, ctx: CommitContext, doc: DocumentCommit) -> PropagationReport
def remove_source(txn: WriteTxn, ctx: CommitContext, source_id: str, *, by_user: bool) -> PropagationReport
def expire_versions(txn: WriteTxn, ctx: CommitContext, source_id: str, *, now: str) -> list[PropagationReport]
def reprocess_version(txn: WriteTxn, ctx: CommitContext, doc: DocumentCommit) -> PropagationReport
def audit_lost(txn: ReadTxn, lost: Sequence[str]) -> list[str]           # DAT-170

# storage/notice.py (Task 23)
class EpochWatch:
    def on_change(self, callback: Callable[[str, EpochState, EpochState], None]) -> None
    def check(self, corpus_uid: str, txn: ReadTxn) -> EpochState          # one PK lookup (STO-153)

# storage/approvals.py (Task 12)
def decide(registry: SqliteRegistry, approval_id: str, *, to: Literal["approved", "denied"], by: str) -> bool
def effective_state(row, *, now: str, ttl_hours: int) -> str              # expiry derived on read
```

## Execution order and waves

At most four tasks in flight. A wave starts when the waves it depends on are committed and
the review units it builds on are reviewed (section "Review units").

| Wave | Tasks | Depends on | Notes |
|---|---|---|---|
| 0 | 1 (spec 02 clarifications), 2 (phase-map and trace tooling), 3 (`numpy`) | owner approval; 3 waits for owner point 1 | Task 1 is a `spec-writer` then a `spec-reviewer`; Task 3 is the coordinator's |
| 1 | 4 (schema), 5 (record types and protocols), 7 (STO-341), 9 (STO-344) | 1 | Review R1 (4, 5) before wave 2 |
| 2 | 13 (documents), 14 (texts, chunks, tables), 15 (artifacts), 16 (keyword index) | 4, 5, R1 | |
| 3 | 6 (corpus layer), 8 (STO-342), 12 (STO-032), 17 (embeddings) | 4, 5; 17 also 3 | R4 (16) runs meanwhile; R3 (13, 14, 15, 6) starts when 6 is committed |
| 4 | 10 (STO-345 and the visible set), 11 (STO-346), 18 (vector files), 19 (`index_changes`) | 17 for 18; 14, 16, 17, R3, R4 for 19 | 10, 11 and 18 start with the wave; 19 waits for R3 and R4 |
| 5 | 20 (commit and propagation), 21 (rebuilds and lease-start checks), 22 (originals purge), 23 (noticing and relocation) | 19, 6 for 20; 16, 18, R6 for 21; 18, R6 for 23; 1 for 22 | R6 (17, 18) is reviewed before 21 and 23 start |
| 6 | 24 (disk usage and counts), 25 (completion) | all | |

## File ownership

| Task | Creates or changes |
|---|---|
| 1 | `docs/specs/02-storage.md` |
| 2 | `tools/trace_check.py`, `tests/tools/test_trace_check.py`, `tests/docs/test_roadmap_rules.py`, `tests/tools/test_ci_workflow.py` |
| 3 | `pyproject.toml`, `uv.lock`, `supply-chain/register.toml` |
| 4 | `storage/migrations/corpus/0002_m1.sql`, `storage/migrations/registry/0002_m1.sql`, `storage/migrate.py`, `storage/registry.py` (directory creation only), `storage/corpus.py` (open path only), `tests/storage/test_m1_schema.py` |
| 5 | `model/data.py`, `storage/protocols.py`, `storage/__init__.py`, `tests/model/test_data.py`, `tests/storage/test_protocols.py` |
| 6 | `config/corpus_layer.py`, `config/resolver.py`, `config/codes.py`, `storage/settings.py`, `tests/config/test_corpus_layer.py` |
| 7 | `storage/sqlite.py`, `tests/storage/test_reopen_after_crash.py`, `tests/support/procs.py` (helpers only) |
| 8 | `storage/lease.py`, `tests/storage/test_lease_released_at.py` |
| 9 | `config/process.py`, `plugin/bin/_data_home.py`, `tests/config/test_relative_data_home.py` |
| 10 | `storage/corpus.py`, `storage/worker.py`, `tests/storage/test_epoch_guard_m1.py` |
| 11 | `storage/querylog.py`, `storage/migrate.py`, `tests/storage/test_querylog_no_wait.py` |
| 12 | `storage/approvals.py`, `storage/registry.py`, `tests/storage/test_approvals.py` |
| 13 | `storage/documents.py`, `tests/storage/test_documents.py` |
| 14 | `storage/chunks.py`, `tests/storage/test_chunks.py` |
| 15 | `storage/artifacts.py`, `tests/storage/test_artifacts.py` |
| 16 | `storage/keyword.py`, `tests/storage/test_keyword.py` |
| 17 | `storage/embeddings.py`, `tests/storage/test_embeddings.py` |
| 18 | `storage/vecfile.py`, `tests/storage/test_vecfile.py`, `tests/support/vec_writer.py` |
| 19 | `tiers/__init__.py`, `tiers/indexing.py`, `tests/tiers/test_indexing.py` |
| 20 | `ingest/__init__.py`, `ingest/commit.py`, `ingest/propagate.py`, `tests/ingest/test_commit.py`, `tests/ingest/test_propagate.py`, `tests/support/records.py` |
| 21 | `storage/rebuild.py`, `storage/maintenance.py`, `engine/jobkinds.py`, `tests/storage/test_rebuild.py`, `tests/storage/test_lease_start_checks.py` |
| 22 | `storage/originals.py`, `tests/storage/test_purge_superseded_holder.py` |
| 23 | `storage/notice.py`, `storage/registry.py` (`set_corpus_path`), `tests/storage/test_notice.py` |
| 24 | `storage/usage.py`, `tests/storage/test_usage.py` |
| 25 | the kickoff state table, this plan's status, spec 16 nothing (P1 is not a milestone) |

Tasks 4 and 11 both change `storage/migrate.py`, and 4, 12 and 23 change
`storage/registry.py`, in different waves.

## Model and effort per task

| Task | Agent | Model, effort | Why |
|---|---|---|---|
| 1 | `spec-writer`, then `spec-reviewer` | Opus, high | Spec text that later code is held to |
| 2 | `implementer` | Sonnet, medium | Tooling with a clear check |
| 3 | coordinator | | Mechanical once the owner answers |
| 4 | `implementer` | Opus, high | Migrations and the open path |
| 5 | `implementer` | Opus, high | Public interfaces of the phase |
| 6 | `implementer` | Opus, high | The resolver every caller reads; held keys (D-105) |
| 7 | `implementer` | Opus, high | Crash recovery on Windows |
| 8 | `implementer` | Opus, extra-high | Lease takeover |
| 9 | `implementer` | Sonnet, high | Contained path rules |
| 10 | `implementer` | Opus, high | The epoch guard |
| 11 | `implementer` | Opus, high | Locks across threads and processes |
| 12 | `implementer` | Opus, high | Compare-and-set under concurrency |
| 13, 14, 15 | `implementer` | Sonnet, high | Repositories with clear specs |
| 16 | `implementer` | Sonnet, high | FTS5 with a clear spec |
| 17 | `implementer` | Opus, high | Vector storage rules and the epoch |
| 18 | `implementer` | Opus, extra-high | Mapped files across processes, crash safety, STO-343 |
| 19 | `implementer` | Sonnet, high | Index text and the hand-off |
| 20 | `implementer` | Opus, high | One-transaction propagation |
| 21 | `implementer` | Opus, high | Jobs under the lease, swaps, lease-start checks |
| 22 | `implementer` | Opus, high | File writes of a superseded holder |
| 23 | `implementer` | Opus, high | Relocation while processes hold the corpus |
| 24 | `implementer` | Sonnet, medium | Read-only accounting |

## Error boundaries

Classes as M0's worker uses them: **retry** (at the next tick or attempt), **pause** (the job
waits with a `pause_reason` until `resume` or the condition clears), **fail** (the job or unit
ends `failed`, the unit dead-lettered), **halt** (the corpus is left alone until `doctor`,
STO-288), and **degrade** (a query falls back and says so with a notice).

| Boundary | Error | Class | Task |
|---|---|---|---|
| Opening a database after a crash (STO-341) | `disk I/O error` or a sharing error on Windows | retry with 50 to 200 ms delays for up to 5 s, then the error | 7 |
| Lease acquire step 4 with a released row (STO-342) | `released_at` not yet older than `lapse_s` | `held_elsewhere`, retried at the next election poll | 8 |
| Query-log open on the query path (STO-346) | `migrate.lock` or its mutex held | degrade: the batch is dropped and counted, `EVL_LOG_WRITE_FAILED` once per session | 11 |
| Approval compare-and-set (STO-032) | zero rows changed | the request was already decided: report its state, change nothing | 12 |
| Vector-file reader (STO-110, STO-111) | header mismatch; `seq` odd or changing after 100 reads | degrade: search the SQLite rows (STO-125), `STO_VECTOR_FILE_INVALID`, rebuild queued | 18 |
| Vector-file append or tombstone (STO-111, STO-115) | `STO_DISK_FULL` | the embed batch is committed; the append is retried at the next publish; reads use the delta meanwhile | 18 |
| Vector-file writer (choice 2) | the file is stamped with another lease generation | no write; the delta serves; a rebuild is due at the thresholds | 18 |
| Unlink of an old generation (STO-116) | Windows sharing error | retry at the next collection; never forced | 18, 21 |
| Rebuild jobs (STO-283, STO-284) | `STO_DB_BUSY` | retry at the next tick (worker) | 21 |
| Rebuild jobs | `STO_DISK_FULL` | pause, `pause_reason = disk` | 21 |
| Rebuild jobs | `STO_DB_CORRUPT` | halt | 21 |
| Rebuild jobs | `LeaseLost` at a checkpoint or swap | stop; the next holder resumes from the checkpoints | 21 |
| Change propagation (DAT-160) | any error inside steps 1 to 10 | the transaction rolls back; the calling job's unit fails and is dead-lettered (P2 classifies the unit) | 20 |
| Change propagation (DAT-170) | the audit query returns rows | log at error and record in the run report; no rollback | 20 |
| Originals purge (choice 3) | the row transaction is refused (`LeaseLost`) | the moved objects go back; the purge stops | 22 |
| Corpus-layer read (CFG-352) | a row fails validation or names an unknown key | ignored with a notice naming the corpus; a restrictive key is held | 6 |
| Corpus-layer read (CFG-352) | the database read fails | that corpus's operation fails; other corpora are untouched | 6 |
| Epoch watch (STO-155) | `last_reason = relocated` | reopen at the new path; a query in flight finishes on the old files | 23 |
| Older database on a read (choice 4) | migration impossible (read-only) | `STO_SCHEMA_TOO_NEW` for that corpus | 4 |

## Carry-forward from M0 placed in P1

| Item | Task |
|---|---|
| STO-341 to STO-346 | 7, 8, 18 and 22, 9, 10, 11 |
| STO-255 M1 part (rebuild job enqueued, lexical unavailable) | 21 (the migration header in 4) |
| STO-320 M1 part (`KeywordIndex`, `VectorIndex` and their contract suites) | 5, 16, 17, 18 |
| STO-151 M1 part (M1 reasons and tables in the visible set) | 10 |
| CFG-053 relative-redirect clause | 9 |
| Migration rules: `-- foreign_keys: off` for a table rebuild; a comment naming `chunk_fts` forces a `-- rebuilds:` header | 4 |
| A public WAL-checkpoint method in place of `store._connection()` in the worker (R-54) | 10 |
| `OsLock` not reentrant, not excluding threads (R-30) | Global Constraints; 8, 11 |
| CI-workflow check of `with:` keys on `uses:` steps (R-25) | 2 |
| Register entry with release history for `numpy` | 3 |

## Review units

| Unit | Tasks | Reviewer | Focus | Before |
|---|---|---|---|---|
| R1 Schema and interfaces | 4, 5 | `code-reviewer`, Opus high | Tables against spec 02 section 5 and owner specs; migration rules (STO-251, STO-252, STO-255); choice 4; protocol shapes (STO-320, MST-041) | wave 2 |
| R2 Open and path follow-ups | 7, 9 | Opus high | Windows crash reopen; path rules on three systems; no platform skip | phase close |
| R3 Records and corpus layer | 13, 14, 15, 6 | Opus high | Spec 01 fields and invariants (DAT-010 to DAT-012, DAT-071, DAT-140 to DAT-146); CFG-006 snapshot rule; held keys | Tasks 19, 20 |
| R4 Keyword index | 16 | Sonnet high | FTS5 behaviour (choice 1), STO-092 splitting, STO-095 filters | Task 19 |
| R5 Concurrency follow-ups | 8, 10, 11, 12 | Opus high | Check-then-act windows, fencing, thread and process locks, error classes | phase close |
| R6 Vectors | 17, 18 | Opus high | Crash safety, mapped files on three systems, the `seq` protocol, choice 2 (STO-343), exactness (STO-121) | Tasks 21, 23 |
| R7 Indexing and propagation | 19, 20 | Opus high | DAT-160 atomicity, the lost and affected sets, the audit, epoch reasons | phase close |
| R8 Rebuilds, files, noticing, usage | 21, 22, 23, 24 | Opus high | Jobs under the lease, swaps, lease-start checks, choice 3 (STO-343), relocation | phase close |

Task 1 is reviewed by the `spec-reviewer`; Task 2 by the coordinator; Task 3 by the licence
scan and register check.

## Tasks

The detail of each task (files, interfaces consumed and produced, the failing tests by name,
the steps) follows the M0 plan's form.

<!-- TASK DETAIL: sections A (Tasks 4, 5, 6, 13, 14, 15, 19, 20), B (Tasks 16, 17, 18, 21, 22, 24) and C (Tasks 2, 7, 8, 9, 10, 11, 12, 23) are merged here; Tasks 1, 3 and 25 are written by the coordinator. -->

## Requirement map

Every ID the phase map places in P1, with the task that implements it and the test that
verifies it. Test paths are under `tests/`.

| ID | Task | Test |
|---|---|---|
<!-- MAP ROWS: merged from sections A, B and C -->

## Completion checks

P1 is complete when all of these hold, on CI for Windows, macOS and Linux with Python 3.12
and 3.13:

1. `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md`
   prints `untested: 0`.
2. The requirement map check (Task 2) passes: every row names a collectable, unskipped test
   carrying its ID, and the rows are exactly the P1 IDs of the phase map.
3. The M1 parts of STO-151, STO-255, STO-320 and CFG-053 have the passing tests the tasks
   name.
4. `uv run pytest` and `uv run --isolated --python 3.12 pytest` pass; `uv run ruff check` and
   `uv run ruff format --check` pass; the spec check reports no problem.
5. The licence scan, register check and lock checks pass with `numpy` in the lock.
6. Every review unit is reviewed, every finding fixed, deferred with a place, or brought to
   the owner, and the kickoff's state table records each outcome.
7. CI is green on all seven jobs.
