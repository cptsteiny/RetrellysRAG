# M1 Phase 1 Implementation Plan: Storage and records

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the `implementer` agent runs one task; at most four are in flight (CLAUDE.md).

| | |
|---|---|
| Status | approved by the owner, 2026-11-29 (stop 1); owner points settled by D-107 (`numpy`), D-108 (`lxml`, for P2) and D-109 (`input_fingerprint`), and Task 1's clarifications approved. 2026-11-30: aligned with the reviewed specs (SR-1 to SR-30, RR-1 to RR-19; `docs/plans/reviews/m1-p1-spec-clarifications-review.md`); a deviation agreed under the kickoff's authority. Tasks 1 to 3 done. **Complete locally, 2026-12-05**: all 25 tasks done, reviews R1 to R12 closed (R12: STO-347, added 2026-12-05 by D-110), every deferred finding fixed or placed; completion checks 1 to 6 pass on macOS (Python 3.13 and 3.12). Check 7 (CI on Windows, macOS, Linux) waits for the owner's go-ahead after the Actions minutes ran out (2026-12-04) |
| Milestone | M1 - Tier 1 end to end (spec 16 section 4), phase P1 of `docs/plans/2026-11-29-m1-phases.md` |
| Written | 2026-11-29 |
| Requirement IDs | 91 (90 at approval; STO-347 added by D-110; the P1 rows of the phase map, section 4), plus the M1 parts of M0-placed requirements that the phase map's section 5 gives P1 (table "Carry-forward from M0 placed in P1") |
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
sections 3.3, 5, 9.1, 9.4. Read the decision log (D-001 to D-109) before any task. The specs
as reviewed on 2026-11-29 and 2026-11-30 (`docs/plans/reviews/m1-p1-spec-clarifications-review.md`,
SR-1 to SR-30 and RR-1 to RR-19) govern; where this plan and a spec sentence differ, the spec
wins and the difference is a plan fix.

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
| 1 | `numpy` bundles the GCC Fortran runtime (GPL-3.0-or-later WITH GCC-exception-3.1) and LAPACK (`BSD-3-Clause-Open-MPI`) in its Linux and Windows wheels (`docs/research/supply-chain/2026-11-numpy-register.md`). `numpy` is not in `uv.lock` today | Accept with a decision-log entry and a third-party notice. P3's embedding runtimes (`onnxruntime`, `model2vec`, `fastembed`; MOD-252, D-053) depend on `numpy` themselves, so declining it blocks M1's dense path whatever storage does; and no alternative exists for the mapped exact search of D-031 |
| 2 | `lxml` (P2) bundles libiconv (LGPL-2.1) statically on every platform (`docs/research/supply-chain/2026-11-lxml-libiconv.md`) | The research recommends accepting with a decision-log entry and a third-party notice, with an optional extra as the exit; P2's plan follows the answer |
| 3 | The spec clarifications of Task 1 (Choices, rows 1 to 4, and the wording points of Task 1's table). Two of them change a stated sentence, and the owner should see both: choice 4 reverses STO-253's "A read-only open never migrates: it opens the older database as it is", so the first query after an upgrade may pay the one-time migration of its corpus, backup copy included (or, while another process migrates it, get the retryable `STO_DB_BUSY`); and the STO-346 row lets the query path create a missing or empty query log (version 0: no backup, the base script only), where STO-346 says a pending query-log migration "runs at process start, never on the query path" | Written and reviewed as Task 1; they settle spec 02's open points 1, 8, 14 and 17, which spec 02 leaves to the M1 plan, and word sentences of specs 01, 02, 04 and 15 as P1 builds them |
| 4 | The bytes of an artifact's `input_fingerprint` (spec 01 section 8.1 names the inputs, not the encoding). It is stored and recomputed (DAT-145), so it freezes at the first release, like the identifiers of D-101 | The literal reading of spec 01 section 8.1 ("the sorted (`input_id`, `input_hash`) of all links, plus the generator fingerprint"): the compact JSON array `["input_fingerprint", [[input_id, input_hash], ...], generator_fingerprint]` with one pair per link, sorted, duplicates kept (one input linked in two roles appears twice), hashed as D-101 does, recorded as a decision (Task 3). Alternative considered: distinct pairs only, since a link's role does not change the inputs' content; rejected because it departs from "of all links" |

## Choices this plan makes

Implementation choices within the specs, each recorded in spec 02 by Task 1 where it settles
an open point. None changes a decision.

| # | Choice | Reason |
|---|---|---|
| 1 | **`chunk_trgm` is an external-content FTS5 table over `chunks.text`** (`content = 'chunks'`, `content_rowid = 'chunk_seq'`, `tokenize = 'trigram'`, `detail = none`), deleted with FTS5's `delete` command before the chunk row goes. `chunk_fts` stays contentless as STO-093 states. Settles open point 1 | Probed on SQLite 3.53.1 (Python 3.12 and 3.13, 2026-11-29): a contentless trigram table answers no substring query (phrase queries need `detail = full`; `LIKE` sees null column values), while the external-content table answers `LIKE '%SONDecodeErr%'` through its index with `detail = none` and honours deletes. Contentless `chunk_fts` with `contentless_delete = 1` matched, deleted and was renamed in one transaction as spec 02 assumes. A second probe (SQLite 3.53.1, Python 3.13, 2026-11-29) on the trigram table: `text LIKE ?` plans as `INDEX 0:L0` (through the index); `text LIKE ? ESCAPE '\'` as `INDEX 0:`, a full scan that reads every chunk's text through the content table; `GLOB` as `INDEX 0:G0` but case-sensitive. `trigram_search` therefore issues the unescaped `LIKE` and filters the rows after (Task 16) |
| 2 | **Only a holder that also holds `worker.lock` writes vector files** (settles open point 14 (b), STO-343). A holder that took the lease without the operating-system lock (a step-5 takeover from a stalled holder, or the STO-342 path; `worker_leases.holds_os_lock = 0`) appends, tombstones, rebuilds and removes no vector file: new rows are served from the SQLite delta (STO-120) and rows it would tombstone are dropped at confirmation (STO-117). It also claims no `rebuild_vector_file` job (the kind is left out of its claim's kinds, STO-111, STO-114). Its heartbeat thread tries the lock without waiting at each heartbeat; once it holds it, the heartbeat thread sets `holds_os_lock` with the conditional `UPDATE ... WHERE holder_id = ? AND generation = ?` (zero rows is `LeaseLost` and frees the lock) and sets a per-corpus flag; the runner thread then runs `vector_file_checks` (an odd `seq`, stale ids, files above the current generation and `*.vec.*.tmp` leftovers, and the delta appended) before its next vector-file write or at its next unit boundary, and only then writes files (RR-4). Every path that frees `worker.lock` (Release, the give-up of a lost lease, the give-up after `STO_DB_CORRUPT`) first takes the per-corpus file-write lock of `vecfile` (Task 8's `before_lock_release` hooks, Task 18's hook), and a writer re-checks `os_lock_held` under that lock immediately before each mutation step. Exact search rescores its candidates from their SQLite rows and merges them by index id, so a vector replaced in SQLite (STO-109) whose file row is not yet tombstoned is never scored with its old value or listed twice | The operating-system lock has one owner at a time, so two processes never write one file, and a stalled holder that resumes appends only committed rows, and only while it holds `worker.lock`. Each rebuild attempt writes its own uniquely named `.tmp` file, so no attempt ever opens another's. A normal takeover (with the lock) costs nothing; only the rare stalled case serves new rows from the delta until the lock frees. No header field or generation file name changes; a per-lease-generation stamp, considered first, would have made every server start serve its new rows from SQLite until a rebuild |
| 3 | **An originals purge moves each object to `tmp/purge-<sha256>-<uuid7>.tmp` in the corpus directory before its row transaction** and deletes it after the commit; a refused transaction moves it back (settles open point 14 (a), STO-343). Before it moves anything it reads the fence (`corpus_meta.lease_generation`) and applies the heartbeat rule, under a per-corpus purge mutex that `release_originals` and `recover_moved` also take (SR-17). Expiry releases a version's original with the per-version `release_originals` (SR-7). Only `recover_moved` handles `tmp/purge-*` files: `collect_tmp` skips them, `recover_moved` runs before `collect_tmp` at lease start and inside `collect_orphans` (a job under the lease), and `check_corpus` and `check_data_home` report a pending one from `moved_pending()` | A stalled holder can no longer delete an object a successor's new version references: the successor's `put` finds the object gone and writes it again. A holder killed after its move leaves the object in `tmp/`, where no age rule deletes it, until the next lease start of that corpus puts it back |
| 4 | **The read path of an older database** (settles open point 17; reverses STO-253's "A read-only open never migrates", owner point 3): before any ordinary read of a corpus while its `user_version` is below the code's, a process tries the write-open migration without waiting for `migrate.lock`. Lock free: it migrates (the first query after an upgrade pays the one-time migration, backup copy included). Lock held: that corpus's read is refused with the retryable `STO_DB_BUSY`, whose message says the corpus is being upgraded. Whether it may migrate depends on the corpus file's and directory's writability, not on the registry's (STO-034). A read-only file or file system: `STO_SCHEMA_TOO_NEW`, whose hint already says to reopen it for writing. A **report-only read** (`migrate=False`: `status`, the session-start hook, `doctor` without `--apply`) never migrates: it probes `application_id` and `user_version` without a lock and raises the internal `MigrationPending` for an older corpus (RR-1, spec 02 section 14) | No feature runs against a schema that lacks its tables; a query never waits 60 s on another process's migration; a read-only registry does not block queries over a writable corpus |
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
KeywordTable = Literal["live", "rebuild"]   # "rebuild": chunk_fts_new and chunk_trgm_new (STO-283)
class SqliteKeywordIndex:
    def add(self, txn: WriteTxn, index_id: int, fields: KeywordFields, *, table: KeywordTable = "live") -> None
    def remove(self, txn: WriteTxn, index_ids: Iterable[int], *, table: KeywordTable = "live") -> None
    def search(self, txn: ReadTxn, expression: str, *, weights: tuple[float, float, float, float, float],
               limit: int, filters: KeywordFilters | None = None,
               notices: list[Notice] | None = None) -> list[tuple[int, float]]   # [] + STO_KEYWORD_REBUILDING while pending (STO-255)
    def trigram_search(self, txn: ReadTxn, substring: str, *, limit: int) -> list[int]   # ValueError without a 3-char literal run (STO-094)
    def count(self, txn: ReadTxn) -> int
    def has_rows(self, txn: ReadTxn, index_ids: Iterable[int]) -> set[int]   # FB-13a (R9-F7)
    def available(self, txn: ReadTxn) -> bool        # false while a migration's rebuild is pending (STO-255)
    # add and remove with table="live" also apply the change to chunk_fts_new and chunk_trgm_new
    # while a `keyword_rebuild` row exists, whoever calls them (STO-283, SR-4)
def split_identifiers(text: str) -> str              # the `ident` column (STO-092)
def rebuild_state(txn: ReadTxn | WriteTxn) -> KeywordRebuild | None   # corpus_meta row `keyword_rebuild` (Task 21 writes it)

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
    def live_ids(self, txn: ReadTxn, index_ids: Iterable[int]) -> set[int]   # FB-13a (R9-F7)
    def wanting(self, txn: ReadTxn, fingerprint: str, *, limit: int) -> list[int]
    def coverage(self, txn: ReadTxn, fingerprint: str) -> Coverage
    # Task 18:
    def publish(self, lease: LeaseToken, fingerprint: str) -> None           # append after commit (STO-111)
    def tombstone(self, lease: LeaseToken, fingerprint: str, index_ids: Iterable[int]) -> None
    def search_dense(self, txn: ReadTxn, fingerprint: str, query: bytes, k: int,
                     allowed: frozenset[int] | None = None) -> list[tuple[int, float]]
    def rebuild(self, lease: LeaseToken, fingerprint: str, *, compact: bool = False) -> RebuildReport
    def delete_space(self, lease: LeaseToken, fingerprint: str) -> DeleteSpaceReport
    def tombstone_stale(self, lease: LeaseToken, fingerprint: str) -> int        # STO-115, worker.lock holder
    def sweep_leftovers(self, lease: LeaseToken) -> GenerationSweep               # STO-116, worker.lock holder

# tiers/indexing.py (Task 19)
@dataclass(frozen=True)
class AddedChunk: chunk_id: str; index_header: str | None
@dataclass(frozen=True)
class IndexingContext: keyword: KeywordIndex; vectors: VectorIndex; lexical: bool; dense: bool
    embed_fingerprint: str | None; eager: frozenset[str]
@dataclass(frozen=True)
class IndexDelta: wanting_vector: tuple[int, ...]; counts: Mapping[str, int]; jobs: tuple[str, ...]
    reembed: tuple[int, ...] = ()        # FB-13a (R9-F1): TIR-063's re-embed list, dense only
def build_index_text(heading_path: Sequence[str], index_header: str | None, prefix: str | None, text: str) -> str
def index_changes(txn: WriteTxn, ctx: IndexingContext, added: Sequence[AddedChunk], removed: Sequence[str],
                  artifacts_added: Sequence[str], artifacts_removed: Sequence[str],
                  changed: Sequence[AddedChunk] = ()) -> IndexDelta   # `changed`: FB-13a, TIR-025

# ingest/commit.py and ingest/propagate.py (Task 20)
@dataclass(frozen=True)
class PropagationReport: lost: tuple[str, ...]; unindexed: int; staled: int; tombstoned: int
    caches_purged: int; audit: tuple[str, ...]; ledger_event_id: str; delta: IndexDelta
def commit_version(txn: WriteTxn, ctx: CommitContext, doc: DocumentCommit) -> PropagationReport
def remove_source(txn: WriteTxn, ctx: CommitContext, source_id: str, *, by_user: bool) -> PropagationReport
def expire_versions(txn: WriteTxn, ctx: CommitContext, source_id: str, *, now: str) -> list[PropagationReport]
def reprocess_version(txn: WriteTxn, ctx: CommitContext, doc: DocumentCommit) -> PropagationReport
def audit_lost(txn: ReadTxn, lost: Sequence[str], *, indexing: IndexingContext,
               index_ids: Sequence[int] | None = None) -> list[str]   # DAT-170 (FB-12, FB-13a)

# storage/originals.py (Task 22); protocol OriginalsStore gains the three new methods (Task 22)
class DirOriginalsStore:
    def release(self, source_version_ids: Iterable[str], *, lease: LeaseToken) -> PurgeReport   # release_originals (STO-143)
    def recover_moved(self, lease: LeaseToken) -> int
    def moved_pending(self) -> list[MovedObject]       # hash, size, age; any process, no lock

# storage/notice.py (Task 23)
class EpochWatch:
    def on_change(self, callback: Callable[[str, EpochState, EpochState], None]) -> None
    def check(self, corpus_uid: str, txn: ReadTxn) -> EpochState          # one PK lookup (STO-153)

# storage/approvals.py (Task 12)
def decide(registry: SqliteRegistry, approval_id: str, *, to: Literal["approved", "denied"], by: str,
           now: str, ttl_hours: int) -> bool                              # an expired request is never approved
def effective_state(row, *, now: str, ttl_hours: int) -> str              # expiry derived on read
```

## Execution order and waves

At most four tasks in flight. A task starts when the tasks its row names are committed and
the review units it names are reviewed (section "Review units"); where a row gives one list
for the whole wave, it applies to every task of the wave.

| Wave | Tasks | Depends on | Notes |
|---|---|---|---|
| 0 | 1 (spec 02 clarifications), 2 (phase-map and trace tooling), 3 (`numpy`) | owner approval; 3 waits for owner point 1 | Task 1 is a `spec-writer` then a `spec-reviewer`; Task 3 is the coordinator's |
| 1 | 4 (schema), 5 (record types and protocols), 7 (STO-341), 9 (STO-344) | 1 | R1 (4, 5) is reviewed before wave 2; R2 (7, 9) when both are committed |
| 2 | 13 (documents), 14 (texts, chunks, tables), 15 (artifacts), 16 (keyword index) | 4, 5, R1 | Tasks 15 and 16 seed rows with direct SQL, so no task of the wave uses another's code |
| 3 | 6 (corpus layer), 8 (STO-342, choice 2's lock retry), 12 (STO-032), 17 (embeddings) | 4, 5, R1; 17 also 3 | R4 (16) runs meanwhile; R3 (13, 14, 15, 6) starts when 6 is committed; R5 (8, 12) when both are committed; R6 (17) when 17 is committed |
| 4 | 10 (STO-345, the epoch guard, busy requeue), 18 (vector files), 19 (`index_changes`), 22 (originals purge and release) | 10: 4, 7, 16 (`create_rebuild_tables` in one test), R2; 18: 8, 17, R5, R6; 19: 14, 15, 16, 17, R3, R4, R6; 22: 1, 4, 5, R1 | Each task starts as soon as its own reviews are done; R8 (18) when 18 is committed; R11 (22) when 22 is committed. Task 22 moved here from wave 5 (2026-11-30): Task 20's expiry now calls its `release` (SR-7), so 22 and its review come first |
| 5 | 11 (STO-346), 20 (commit and propagation), 23 (noticing and relocation), 24 (disk usage and counts) | 11: 4; 20: 6, 19, 22, R3, R6, R11; 23: 18, R8; 24: 16, 17, 18, R8 | Task 11 moved here from wave 4 (2026-11-30) to free wave 4's slot for 22; nothing but R7 waits on it. Task 20 calls no Task 18 method (its indexes are reached through `index_changes`, `add`, `orphan` and `get_vectors` of Tasks 16 and 17), so it does not wait for R8. R7 (10, 11) is reviewed when 11 is committed; R9 (19, 20) when 20 is committed |
| 6 | 21 (rebuilds and lease-start checks) | 16, 18, 20, 22, R4, R7, R8, R9, R11 | It registers the handlers of 20 and calls 22's recovery |
| 7 | 25 (completion) | all; R10 (21, 23, 24) | |

## File ownership

| Task | Creates or changes |
|---|---|
| 1 | `docs/specs/02-storage.md`, `docs/specs/01-data-model-and-provenance.md`, `docs/specs/04-retrieval-tiers.md`, `docs/specs/15-security-and-privacy.md`, `docs/plans/reviews/m1-p1-spec-clarifications-review.md` |
| 2 | `tools/trace_check.py`, `tests/tools/test_trace_check.py`, `tests/docs/test_roadmap_rules.py`, `tests/tools/test_ci_workflow.py` |
| 3 | `pyproject.toml`, `uv.lock`, `supply-chain/register.toml` |
| 4 | `storage/migrations/corpus/0002_m1.sql`, `storage/migrations/registry/0002_m1.sql`, `storage/migrate.py` (the `keyword_rebuild_pending` row; the no-wait open), `storage/registry.py` (directory creation only), `storage/corpus.py` (open path and `VISIBLE_TABLES`), `security/files.py`, `tests/storage/test_m1_schema.py`, `tests/storage/test_schema.py`, `tests/storage/test_corpus_store.py`, `tests/support/schema_fixtures.py` |
| 5 | `model/data.py`, `storage/protocols.py`, `storage/__init__.py`, `config/keys_m1.py`, `config/registry.py`, `tests/model/test_data.py`, `tests/storage/test_protocols.py`, `tests/config/test_keys_m1.py` |
| 6 | `config/corpus_layer.py`, `config/resolver.py`, `config/codes.py`, `storage/settings.py` (with the keyword-rebuild discard of an `index.lexical` write), `tests/config/test_corpus_layer.py` |
| 7 | `storage/sqlite.py`, `storage/jobs.py` (`requeue_after_open_failure` only), `tests/storage/test_reopen_after_crash.py`, `tests/support/procs.py` (helpers only) |
| 8 | `storage/lease.py`, `tests/storage/test_lease_released_at.py`, `tests/storage/test_lease_os_lock_retry.py` |
| 9 | `config/process.py`, `plugin/bin/_data_home.py`, `tests/config/test_relative_data_home.py` |
| 10 | `storage/corpus.py`, `storage/worker.py`, `tests/storage/test_epoch_guard_m1.py` |
| 11 | `storage/querylog.py`, `storage/migrate.py`, `model/codes_shared.py`, `tests/storage/test_querylog_no_wait.py` |
| 12 | `storage/approvals.py`, `storage/registry.py`, `tests/storage/test_approvals.py`, `tests/support/approval_proc.py` |
| 13 | `storage/documents.py`, `tests/storage/test_documents.py` |
| 14 | `storage/chunks.py`, `tests/storage/test_chunks.py` |
| 15 | `storage/artifacts.py`, `tests/storage/test_artifacts.py` |
| 16 | `storage/keyword.py`, `storage/codes.py` (`STO_KEYWORD_REBUILDING` only), `storage/__init__.py`, `tests/storage/test_keyword.py`, `tests/storage/contracts/keyword_index_contract.py`, `tests/storage/test_protocols.py` |
| 17 | `storage/embeddings.py`, `storage/__init__.py`, `tests/storage/test_embeddings.py`, `tests/storage/contracts/vector_index_contract.py`, `tests/storage/test_protocols.py` |
| 18 | `storage/vecfile.py`, `storage/embeddings.py`, `storage/jobs.py` (two priority constants and `row_estimate` only), `tests/storage/test_vecfile.py`, `tests/storage/contracts/vector_index_contract.py`, `tests/support/vec_writer.py` |
| 19 | `tiers/__init__.py`, `tiers/indexing.py`, `tests/tiers/test_indexing.py` |
| 20 | `ingest/__init__.py`, `ingest/commit.py`, `ingest/propagate.py`, `tests/ingest/test_commit.py`, `tests/ingest/test_propagate.py`, `tests/support/records.py` |
| 21 | `storage/rebuild.py`, `storage/maintenance.py` (`collect_orphans`; `collect_tmp` skips `tmp/purge-*` and `*.vec.*.tmp`; `check_corpus` reports pending moved objects and stale ids awaiting `worker.lock`; `check_data_home` reports `purge-*` files apart), `storage/protocols.py` (`Maintenance` gains `collect_orphans`, `rebuild_keyword_index`, `recover_moved_hook`, `vector_file_checks`), `tests/storage/test_protocols.py` (`OrphanReport` added to `STORAGE_RESULT_TYPES` only), `engine/jobkinds.py`, `tests/storage/test_rebuild.py`, `tests/storage/test_lease_start_checks.py` |
| 22 | `storage/originals.py`, `storage/protocols.py` (`OriginalsStore` gains `release`, `recover_moved`, `moved_pending`), `tests/storage/test_protocols.py` (`MovedObject` added to `STORAGE_RESULT_TYPES` only), `tests/storage/test_purge_superseded_holder.py` |
| 23 | `storage/notice.py`, `storage/registry.py` (`set_corpus_path`), `tests/storage/test_notice.py` |
| 24 | `storage/usage.py`, `tests/storage/test_usage.py` |
| 25 | the kickoff state table, this plan's status, spec 16 nothing (P1 is not a milestone) |

Files changed by more than one task are changed in different waves: `storage/corpus.py` (4, 10),
`storage/migrate.py` (4, 11),
`storage/registry.py` (4, 12, 23), `storage/__init__.py` (5, 16, 17), `tests/storage/test_protocols.py` (5, 16, 17, 22, 21), `storage/embeddings.py` and the vector contract suite (17, 18),
`storage/protocols.py` (5 in wave 1, 22 in wave 4, 21 in wave 6), `storage/jobs.py` (7 in
wave 1, 18 in wave 4). The `OriginalsStore` and `Maintenance` methods are added to their
protocols by the tasks that implement them (22, 21), not by Task 5, because M0's
`test_storage_defaults_satisfy_protocols__MST_040` checks that each default satisfies its
protocol and would fail in between. `config/registry.py`
is Task 5's only: M0's `KeySpec` already carries the `aq` flag that Task 6's `affects_queries`
reads, so Task 6 does not change it. `storage/lease.py` is Task 8's only (Task 18 and Task
21 reach it through the hook lists and `run_due_os_lock_hooks`). One recorded exception: Task
21 (wave 6) changes `storage/worker.py` (Task 10, wave 4) in three places only: the call that
registers its lease hooks; the runner's call of `run_due_os_lock_hooks` before each claim and
after each checkpoint (STO-111, RR-4); and the claim's kinds, which leave out
`rebuild_vector_file` while `file_writes_allowed(token)` is false (STO-111, RR-5).

## Suggested model and effort per task

Starting points: the coordinator chooses each agent's model and effort at dispatch by its own
judgement (CLAUDE.md, sub-agents), and a different choice is not a deviation.

| Task | Agent | Model, effort | Why |
|---|---|---|---|
| 1 | `spec-writer`, then `spec-reviewer` | Opus, high | Spec text that later code is held to |
| 2 | `implementer` | Sonnet, medium | Tooling with a clear check |
| 3 | coordinator | | Mechanical once the owner answers |
| 4 | `implementer` | Opus, high | Migrations and the open path |
| 5 | `implementer` | Opus, high | Public interfaces of the phase |
| 6 | `implementer` | Opus, high | The resolver every caller reads; held keys (D-105) |
| 7 | `implementer` | Opus, high | Crash recovery on Windows |
| 8 | `implementer` | Opus, extra-high | Lease takeover; the OS-lock retry of choice 2 |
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
| Opening a database after a crash (STO-341) | `disk I/O error` or a sharing error on Windows | retry with 50 to 200 ms delays for up to 5 s, then `STO_DB_BUSY` naming the I/O error | 7 |
| A job whose open failed after STO-341's budget (STO-341, STO-166) | `STO_DB_BUSY` marked `open_failed` | a failed attempt: at the next successful open, a fenced write adds 1 to `crash_resumes` and requeues, or at `data.worker.max_crash_resumes` fails the job with `STO_DB_BUSY` and dead-letters its subject; while no open succeeds the job stays `running` | 7, 10 |
| Lease acquire step 4 with a released row (STO-342) | `released_at` not yet older than `lapse_s` | `held_elsewhere`, retried at the next election poll | 8 |
| Query-log open on the query path (STO-346) | `migrate.lock` or its mutex held | degrade: the batch is dropped and counted, `EVL_LOG_WRITE_FAILED` once per session | 11 |
| Approval compare-and-set (STO-032) | zero rows changed | the request was already decided: report its state, change nothing | 12 |
| Vector-file reader (STO-110, STO-111) | header mismatch; `seq` odd or changing after 100 reads | degrade: search the SQLite rows (STO-125), `STO_VECTOR_FILE_INVALID`, rebuild queued | 18 |
| Vector-file append or tombstone (STO-111, STO-115) | `STO_DISK_FULL` | the embed batch is committed; the append is retried at the next publish; reads use the delta meanwhile | 18 |
| Vector-file append or tombstone (STO-111, STO-115) | another `OSError` (EIO, a Windows lock violation) | logged at error; the publish is skipped (no further counter written); the delta serves; the next `vector_file_checks` rebuilds the file if its `seq` was left odd | 18 |
| Vector-file writer (choice 2) | the holder does not hold `worker.lock` | no file write; the delta serves; the lock is tried at each heartbeat; `rebuild_vector_file` jobs are not claimed and stay `queued` | 8, 18, 21 |
| Heartbeat-time flag write (STO-111, SR-8) | the conditional `UPDATE` changes no row | `LeaseLost`: the lock just taken is freed (through `before_lock_release`) | 8 |
| Lock release during a file mutation (choice 2, STO-343) | the lease is lost while a writer is inside the per-corpus write lock | `_drop` and `release` wait for the write lock (one mutation step) before freeing `worker.lock`; a writer that enters after the loss finds `os_lock_held` false and writes nothing | 8, 18 |
| Vector-file rebuild (choice 2, STO-113) | `os_lock_held` turns false between `.tmp` batches | stop (`FileWritesStopped`): close the attempt's one handle, write no further byte, rename nothing; its uniquely named `.tmp` is left for the lock holder's `sweep_leftovers` (a Windows sharing error keeps it until the next sweep); the handler returns the job to `queued` in a fenced write with no failure counted (a lost lease makes that write raise `LeaseLost`, and the successor's recovery requeues it) | 18, 21 |
| `before_lock_release` hook | the hook raises | logged at warning; `worker.lock` is still freed, so a failing hook never keeps the lock | 8 |
| `rebuild_vector_file` without `worker.lock` (choice 2, RR-5) | not an error | not claimed: the kind is left out of the claim while `file_writes_allowed` is false, so the job stays `queued` | 21 |
| Keyword rebuild unit (STO-283, RR-7) | the `keyword_rebuild` row is missing (discarded by an `index.lexical` write or a migration) | start over: the unit deletes the job's own `job_checkpoints` rows and runs the first unit | 21 |
| `trigram_search` (STO-094, SR-5) | a substring with no run of 3 characters free of `%` and `_` | `ValueError`, a programming error; the caller uses the keyword search | 16 |
| Unlink of an old generation (STO-116) | Windows sharing error | retry at the next collection; never forced | 18, 21 |
| Any job handler (worker, Task 10) | `STO_DB_BUSY` | the job is requeued and claimed at the next tick | 10, 21 |
| Rebuild jobs | `STO_DISK_FULL` | pause, `pause_reason = disk` | 21 |
| Rebuild jobs | `STO_DB_CORRUPT` | halt | 21 |
| Rebuild jobs | `LeaseLost` at a checkpoint or swap | stop; the next holder resumes from the checkpoints | 21 |
| Change propagation (DAT-160) | any error inside steps 1 to 10 | the transaction rolls back; the calling job's unit fails and is dead-lettered (P2 classifies the unit) | 20 |
| Change propagation (DAT-170) | the audit query returns rows | log at error and record in the run report; no rollback | 20 |
| Originals purge (choice 3) | the row transaction is refused (`LeaseLost`) | the moved objects go back; the purge stops | 22 |
| Originals purge (choice 3) | the holder is killed after its move | the `tmp/purge-*` file is never collected by age; the next lease start of the corpus (or `collect_orphans`) puts it back with `recover_moved`; `check_corpus` reports it meanwhile | 21, 22 |
| `collect_orphans` deleting an unreferenced originals object (STO-282) | Windows sharing error | the file retry rule of STO-140; a deletion that still fails is reported as kept and retried at the next collection | 21 |
| Corpus-layer read (CFG-352) | a row fails validation or names an unknown key | ignored with a notice naming the corpus; a restrictive key is held | 6 |
| Corpus-layer read (CFG-352) | the database read fails | that corpus's operation fails; other corpora are untouched | 6 |
| Epoch watch (STO-155) | `last_reason = relocated` | reopen at the new path; a query in flight finishes on the old files | 23 |
| Older database on a read (choice 4) | migration impossible (the corpus file or directory not writable, or a read-only file system) | `STO_SCHEMA_TOO_NEW` for that corpus | 4 |
| Older database on a read (choice 4) | `migrate.lock` or its mutex held (another process or thread migrating) | retry: `STO_DB_BUSY` at once, no wait, its message saying the corpus is being upgraded | 4 |
| Older database on a report-only read (`migrate=False`, RR-1) | `user_version` below the code's | `MigrationPending` (internal; the caller reports the corpus pending); nothing read beyond the probe, nothing written | 4 |

## Carry-forward from M0 placed in P1

| Item | Task |
|---|---|
| STO-341 to STO-346 | 7, 8, 18 and 22, 9, 10, 11 |
| STO-320 M1 part (`KeywordIndex`, `VectorIndex` and their contract suites; the M1 methods of `OriginalsStore`, `Maintenance` and `VectorIndex`, SR-26) | 5, 16, 17, 18, 21, 22 |
| STO-151 M1 part (M1 reasons and tables in the visible set) | 4, 10; `space` for every space operation (SR-19): 17, 18 |
| CFG-053 relative-redirect clause | 9 |

**M1 parts of M0-placed requirements** (spec 16 section 11 marks each row `parts`; phase map
section 5). The trace check already counts these IDs, so each M1 part has the named test below,
written inside its task.

| Requirement | M1 part | Task | Test |
|---|---|---|---|
| STO-053 | The discard of a keyword rebuild with an `index.lexical` settings write, by any process | 6 | `config/test_corpus_layer.py::test_lexical_switch_write_discards_keyword_rebuild__STO_053` |
| STO-061 | The move-aside purge order | 22 | `storage/test_purge_superseded_holder.py::test_recover_moved_after_crash__STO_343__STO_061` |
| STO-143 | The move aside, `recover_moved`, `moved_pending` and the per-version `release_originals` | 22 | `storage/test_purge_superseded_holder.py::test_release_originals_per_version__STO_143`, `::test_moved_pending_lists_hash_size_and_age__STO_143` |
| STO-151 | M1 reasons and tables | 4, 17, 18 | `storage/test_m1_schema.py::test_m1_visible_set__STO_151`; `storage/test_embeddings.py::test_space_rows_and_first_space_active__STO_101` (reason `space`) |
| STO-166 | STO-341's open failures counted in `crash_resumes` | 7, 10 | `storage/test_reopen_after_crash.py::test_open_failure_requeue_counts_crash_resumes__STO_341__STO_166`; `storage/test_epoch_guard_m1.py::test_open_failure_ends_the_job_at_the_crash_limit__STO_341__STO_166` |
| STO-195 | The vector-file clauses of the stalled-holder test | 18 | `storage/test_vecfile.py::test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195` |
| STO-197 | The fence read before a purge moves files aside | 22 | `storage/test_purge_superseded_holder.py::test_purge_reads_fence_before_moving__STO_143__STO_197` |
| STO-198 | Vector-file writes re-checked under the file-write lock; the originals move under the heartbeat rule | 18, 22 | `storage/test_vecfile.py::test_lock_not_freed_during_a_file_write__STO_343__STO_198`; `storage/test_purge_superseded_holder.py::test_purge_reads_fence_before_moving__STO_143__STO_197` (heartbeat clause asserted there too) |
| STO-230 | Only the process that holds `worker.lock` writes a vector file | 18 | `storage/test_vecfile.py::test_holder_without_os_lock_writes_no_file__STO_343__STO_230` |
| STO-252 | Triggers that refuse writes and new `*_meta` rows count as additive | 4 | `storage/test_m1_schema.py::test_m1_script_headers__STO_251__STO_252__STO_255` |
| STO-253 | The read path of an older database, including the report-only read | 4 | `storage/test_m1_schema.py::test_older_corpus_read_migrates_first__STO_253`, `::test_report_only_read_leaves_older_corpus_unchanged__STO_253` |
| STO-255 | The M1 script's `-- rebuilds: chunk_fts`; the enqueue at acquire; lexical search unavailable with `STO_KEYWORD_REBUILDING` | 4, 16, 21 | `storage/test_keyword.py::test_unavailable_while_migration_rebuild_pending__STO_255`; `storage/test_lease_start_checks.py::test_migration_rebuild_enqueued_never_run_in_open__STO_255` |
| STO-257 | The test of the M1 migration that creates `chunk_fts` | 4, 21 | `storage/test_m1_schema.py::test_m0_corpus_with_indexed_chunks_gets_rebuild_pending__STO_257`; `storage/test_lease_start_checks.py::test_m1_migration_rebuild_indexes_every_chunk__STO_257` |
| STO-279 | `collect_tmp` skips `tmp/purge-*` and `*.vec.*.tmp` | 21 | `storage/test_lease_start_checks.py::test_moved_original_restored_after_a_day__STO_343__STO_279`; `storage/test_rebuild.py::test_collect_tmp_skips_vector_tmp_files__STO_279` |
| STO-280 | `tmp/purge-*` files reported apart, never as removable leftovers | 21 | `storage/test_rebuild.py::test_check_data_home_reports_moved_objects_apart__STO_280` |
| STO-281 | Moved objects (item 6); stale ids awaiting `worker.lock` (item 5) | 21 | `storage/test_rebuild.py::test_check_corpus_reports_moved_objects_and_awaiting_lock__STO_281` |
| SEC-301 | Register and NOTICE entries for `numpy` (P1, Task 3, done); `lxml` (P2); the release bundle's licence texts and libiconv source offer (P7) | 3 | P1's part is Task 3's register check and licence scan; the others are placed in the phase map, section 5 |

**Spec 13 work that rests on P1 primitives.** OPS-250 (the `migrate=False` callers `status`
and `doctor`, and RR-2's deferred `system.migrate` events) and OPS-192 (`objects_pending_deletion`
in the purge report) are P5's (phase map section 4, OPS-097 to OPS-281). P1 supplies the
storage primitives they need: `migrate=False` and `MigrationPending` (Task 4), `moved_pending()`
and the purge's move aside (Task 22).
| Migration rules: `-- foreign_keys: off` for a table rebuild; a comment naming `chunk_fts` forces a `-- rebuilds:` header | 4 |
| A public WAL-checkpoint method in place of `store._connection()` in the worker (R-54) | 10 |
| `OsLock` not reentrant, not excluding threads (R-30) | Global Constraints; 8, 11 |
| CI-workflow check of `with:` keys on `uses:` steps (R-25) | 2 |
| Register entry with release history for `numpy` | 3 |

## Review units

Every unit a later task builds on is reviewed before that task starts (CLAUDE.md rule 11);
the waves' "Depends on" column names the same units. Every reviewer is a `code-reviewer`.

| Unit | Tasks | Model | Focus | Before |
|---|---|---|---|---|
| R1 Schema and interfaces | 4, 5 | Opus high | Tables against spec 02 section 5 and owner specs; migration rules (STO-251, STO-252, STO-255, STO-257: the M1 script declares `-- rebuilds: chunk_fts`); choice 4's no-wait read-path migration, the report-only read (`migrate=False`, header probe, `MigrationPending`) and their error classes; registry versions per repository; the M1 visible set; protocol shapes (STO-320, MST-041) | wave 2 |
| R2 Open and path follow-ups | 7, 9 | Opus high | Windows crash reopen and the `STO_DB_BUSY` after the budget; path rules on three systems; no platform skip | Task 10 |
| R3 Records and corpus layer | 13, 14, 15, 6 | Opus high | Spec 01 fields and invariants (DAT-010 to DAT-012, DAT-071, DAT-140 to DAT-146); the `input_fingerprint` encoding; CFG-006 snapshot rule; held keys (D-105) | Tasks 19, 20 |
| R4 Keyword index | 16 | Opus high | A public protocol and its contract suite (STO-320); FTS5 behaviour (choice 1), where a wrong delete order leaves an external-content index that only a rebuild repairs; the exact `trigram_search` statement's plan, its refusal and its `chunk_fts` filter; the dual writes inside `add` and `remove` and the `rebuild` table writes; the unavailable notice; STO-092 splitting, STO-095 filters | Tasks 19, 21 |
| R5 Lease and approvals | 8, 12 | Opus high | Check-then-act windows of the takeover, the heartbeat-time lock take, its conditional flag write and the runner-side due flag, and `before_lock_release` on every path that frees the lock; fencing; thread and process locks; the approval compare-and-set and expiry | Task 18 |
| R6 Embeddings in SQLite | 17 | Opus high | Normalization and cast (D-051), orphan replacement and id reuse (STO-109, STO-120), the epoch reasons, the contract suite | Tasks 18, 19, 20 |
| R7 Epoch guard and query log | 10, 11 | Opus high | The authorizer-based guard (STO-345), the busy requeue rule, the no-wait query-log open, thread and process locks (R-30), error classes | Task 21 |
| R8 Vector files | 18 | Opus high | Crash safety, mapped files on three systems, the `seq` protocol, choice 2 and STO-343 (the write lock, the re-check, the release hook, per-attempt `.tmp` names), exactness (STO-121), the enqueue classes and the non-disk-full `OSError` rule | Tasks 21, 23, 24 (not Task 20, which calls no Task 18 method) |
| R9 Indexing and propagation | 19, 20 | Opus high | DAT-160 atomicity, the lost and affected sets, the audit, epoch reasons, the dual writes during a keyword rebuild, TIR-026's `embed` rule | Task 21 |
| R10 Rebuilds, noticing, usage | 21, 23, 24 | Opus high | Jobs under the lease, swaps, progress-row keys and restarts (STO-283), lease-start checks and their order, the runner-side vector-file checks and the claim's kinds (STO-111, RR-4, RR-5), the `purge-*` and `*.vec.*.tmp` rules (STO-279, STO-280, STO-281), relocation under the lease, usage categories | phase close |
| R11 Originals purge and release | 22 | Opus high | Choice 3: the fence read and heartbeat rule before any move, the purge mutex, the per-version `release_originals`, `recover_moved` and `moved_pending` (STO-143, STO-197, STO-198, STO-343); the protocol additions | Tasks 20, 21 |

Every unit is reviewed with Opus at high effort: each touches concurrency, crash safety or a
public interface (skill section 3), and none is plainly simple. Task 1 is reviewed by the
`spec-reviewer`; Task 2 by the coordinator; Task 3 by the licence scan and register check.

## Tasks

The detail of each task (files, interfaces consumed and produced, the failing tests by name,
the steps) follows the M0 plan's form.

### Task 1: Spec clarifications (spec 02 open points 1, 8, 14, 17; specs 01, 04, 15)

**Status:** done (commits dc34ccf, fadc349; review and re-review in `docs/plans/reviews/m1-p1-spec-clarifications-review.md`). The text below is the brief as written; the specs as reviewed govern.

**Agents:** `spec-writer` (Opus, high), then `spec-reviewer` (Opus, high). Committed before
Task 4 starts.

**Files:**
- Change: `docs/specs/02-storage.md`, `docs/specs/01-data-model-and-provenance.md`,
  `docs/specs/04-retrieval-tiers.md`, `docs/specs/15-security-and-privacy.md` (each header's
  `Last changed`).

These describe behaviour this plan chooses within decisions D-031 and D-051 and within what
the specs leave to the M1 plan; no decision changes (kickoff authority: spec clarifications).
The encoding of `input_fingerprint` is not among them: it is an owner decision (owner point
4).

- [ ] **Step 1: Brief the spec writer** with the plan's choices 1 to 4 and these edits:

  | Spec, where | Edit |
  |---|---|
  | 02, STO-094 | `chunk_trgm` is an external-content FTS5 table over `chunks.text` (`content = 'chunks'`, `content_rowid = 'chunk_seq'`, `tokenize = 'trigram'`, `detail = none`), with one column named `text`, because an external-content table reads its column from the content table by name. It holds chunk rows only (an artifact has no `chunks` row). A row is deleted with FTS5's `delete` command, which needs the old text, so the delete runs before the chunk row is deleted. It answers `LIKE '%…%'` through its index and no phrase `MATCH` (detail `none`). The `[LIT]` figures stay, noted as measured on a table with content |
  | 02, section 6 preamble | `chunk_fts` stays contentless; it is created by the M1 migration and holds rows only while `index.lexical` is on. The reason for the external-content trigram table (the probe of 2026-11-29 on SQLite 3.53.1, P1 plan choice 1) |
  | 02, STO-283 | The rebuild fills `chunk_trgm_new` from `chunks` rows that are `indexed`, not with FTS5's `rebuild` command, which would index every chunk. The rebuild does not rely on "No content job runs meanwhile" (that sentence goes): ingestion outranks it (STO-165), so content changes can commit between its units. Its first unit's transaction writes the `corpus_meta` row `keyword_rebuild` with the bounds of the ids that existed at its start (the highest `chunk_seq` and the highest `artifact_seq`), the options the new tables are built with, and `covered_upto` (the highest index id its units have written), which each unit's checkpoint transaction raises; while the row exists, the indexing entry point (TIR-025) applies each keyword add and remove to `chunk_fts_new` and `chunk_trgm_new` as well, for index ids at or below `covered_upto` or above the start bounds; ids between are left to the units, which read the current state when they reach them. Trigram deletes keep the old-text rule. The swap deletes the row |
  | 02, section 5 | `corpus_meta` gains the rows `keyword_rebuild_pending` (the version of a script that declared `-- rebuilds: chunk_fts`) and `keyword_rebuild` (STO-283's progress row, JSON); `embeddings.embedding_id` is `AUTOINCREMENT`, never reused, because a reused id below a file's `high_water` would be missed by both the file and the delta |
  | 02, STO-255 | The runner writes `keyword_rebuild_pending` in the script's transaction; the lease holder enqueues the rebuild at acquire; lexical search is unavailable while the row exists; the rebuild's swap deletes it |
  | 02, STO-252 | Additive changes also include triggers that refuse writes and new `*_meta` rows |
  | 02, STO-151 | The M1 tables of the visible set (`embeddings`, `embedding_spaces`, `tables`, `table_cells`, `chunk_fts`, `chunk_trgm`; not `corpus_settings`, whose writes raise the epoch only for keys marked `Aq = y`), a new reason `orphans` for row deletions by `collect_orphans` (STO-282), and "a space deleted (STO-107)" added to the `space` row |
  | 02, STO-111, STO-113, STO-115, STO-116, open point 14 (b) | Choice 2: only a holder that also holds `worker.lock` writes vector files; a holder without it writes none, serves new rows from the delta and drops stale rows at confirmation, tries the lock at each heartbeat and runs the vector-file checks of acquire step 6 when it gets it. `worker.lock` is never freed during a file mutation: a release first takes the process's per-corpus file-write lock, and a writer re-checks that it holds `worker.lock` under that lock immediately before each mutation step (the rows, ids and counters of an append; a tombstone; a rename; an unlink); writing a rebuild's own uniquely named `.tmp` file needs no lock but re-checks `worker.lock` between batches; its rename and its removal on error are mutation steps |
  | 02, STO-113 (steps 1 and 4), STO-116 | Per-attempt unique temporary names: a rebuild allocates `vectors/<fp>.<g+1>.vec.<lease generation>-<8 random hex>.tmp` (step 1), writes it through one handle opened once, and in step 4 renames that file to `<fp>.<g+1>.vec`; a successor never opens another attempt's file. `sweep_leftovers` removes any `*.vec.*.tmp` it can (a Windows sharing error keeps it, retried at the next sweep) |
  | 02, section 12, Acquire step 6 | Choice 2: the vector-file steps (queue a rebuild for an odd `seq`, tombstone stale ids, delete files numbered above the current generation) run when the holder first holds `worker.lock`: at step 6 for a holder that took the lock at step 3, or at the heartbeat that gets it after a step-5 takeover. Choice 3: the originals store's `recover_moved` runs before `collect_tmp` |
  | 02, STO-195 | The test's "appends nothing to a vector file" reads, under choice 2: the stalled first holder appends no row it did not commit before the successor's raise, and the successor, which took over without `worker.lock`, writes no vector file until it holds the lock |
  | 02, STO-198 | The file writes listed (a vector append or tombstone, a rebuild, a leftover's removal) also need `worker.lock` (choice 2); for vector files the check is repeated under the per-corpus write lock immediately before each mutation and the lock is never freed during one, so for them the window is closed, not only narrowed |
  | 02, STO-117 and the exact-search steps | Candidates are rescored from their SQLite rows and merged by index id; the repeat condition of step 5 is "fewer than `k` distinct confirmed candidates score at or above the lowest file score taken", ending in the SQLite scan after 3 repeats |
  | 02, STO-143, STO-343, open point 14 (a) | Choice 3: the purge moves each object to `tmp/purge-<sha256>-<uuid7>.tmp` in the corpus directory (refreshing its modification time), commits the rows, then deletes the moved files; a refused transaction moves them back; `recover_moved` (at the next purge, at each lease start of the corpus before `collect_tmp`, and inside `collect_orphans`) puts back a moved object whose content still has a `stored` version and deletes the others; `check_corpus` reports a pending moved object |
  | 02, STO-279 | `collect_tmp` skips `tmp/purge-*` files, whatever their age: only `recover_moved` handles them (choice 3) |
  | 02, STO-282 | `collect_orphans` runs `recover_moved` first, then `collect_tmp`; deleting an unreferenced originals object uses the file retry rule of STO-140, and a deletion that still fails is reported as kept |
  | 02, STO-253, open point 17 | Choice 4, for corpus databases, the registry and the query log. It reverses the sentence "A read-only open never migrates: it opens the older database as it is": before its first read of an older corpus, a process tries the migration without waiting for `migrate.lock`; with the lock free it migrates (the first query after an upgrade pays the one-time migration, backup copy included); with the lock held the read is refused with the retryable `STO_DB_BUSY`, whose message says the corpus is being upgraded; whether it may migrate depends on the corpus file's and directory's writability, not the registry's; a read-only file or file system gives `STO_SCHEMA_TOO_NEW`. The owner sees the reversal at stop 1 (owner point 3) |
  | 02, STO-341 | After the 5 s budget the error is `STO_DB_BUSY` (retryable), so a job meeting it is retried at the next tick |
  | 02, STO-346 | The query-path open may create a missing or empty query log (version 0: no backup, the base script only, and only when the mutex and the lock were free); it never migrates a log that holds a schema. This changes the clause "never on the query path" for version 0, and the owner sees it at stop 1 (owner point 3) |
  | 02, open points | 1, 14 and 17 settled as above; 6 (b) still open, tested by Task 18; 8: `dbstat` is present in the uv-managed SQLite 3.53.1 on macOS (2026-11-29), Task 24 tests both branches on all three systems, the other figures stay estimates until STO-340's benchmarks (P7) |
  | 01, DAT-077 | Expiry releases the version's original through the purge path after the commit: `original_state` becomes `purged` and an `original_purged` event follows the `expired` one |
  | 01, DAT-170 | Under searchable history a lost chunk may stay indexed (DAT-074); the audit looks for index entries, cache entries and live references of lost chunks that are no longer indexed |
  | 04, TIR-027 | With an empty heading path, no index header and no prefix, the index text is the chunk's `text` alone, with no leading empty line |
  | 15, SEC-220 | The modes are set regardless of the umask (`chmod` or `fchmod` after creation), not by clearing the umask, which is process-wide |

- [ ] **Step 2: Spec review.** Dispatch the `spec-reviewer` on each changed spec against the
  decision log, the master spec and the specs that depend on it (01, 04, 13, 15, 16 for spec
  02). Fix every must-fix finding; record the review in
  `docs/plans/reviews/m1-p1-spec-clarifications-review.md`.
- [ ] **Step 3: Checks.** `uv run python tools/spec_check.py` reports no problem; `uv run
  pytest tests/docs tests/tools` passes.
- [ ] **Step 4: Commit** `M1 P1 task 1: spec clarifications (spec 02 open points 1, 8, 14, 17)`.

### Task 2: Phase-map and trace tooling

**Status:** done.

**Files:**
- Change: `tools/trace_check.py`, `tests/tools/test_trace_check.py`,
  `tests/docs/test_roadmap_rules.py`, `tests/tools/test_ci_workflow.py`

**Interfaces:**
- Consumes: `spec_check.milestone_ids` (M0); `map_row_problems`, `collectable_tests`,
  `pytest_files` (M0, `tests/docs/test_roadmap_rules.py` and `tools/trace_check.py`).
- Produces, in `tools/trace_check.py`:
  ```python
  @dataclass(frozen=True)
  class PhaseRow: phase: str; prefix: str; first: int; last: int; count: int
  def phase_rows(map_text: str) -> list[PhaseRow]          # section 4's assignment table
  def phase_totals(map_text: str) -> dict[str, int]        # the second table: P1..P7 and "Total"
  def row_ids(row: PhaseRow, ids: set[str]) -> set[str]    # IDs of `ids` with the row's prefix and a number in first..last
  def phase_ids(map_text: str, ids: set[str], phase: str) -> set[str]
  def phase_map_problems(map_text: str, ids: set[str]) -> list[str]
  # main gains: --phase P<K> --phase-map <path>
  ```
  `phase_rows` reads the first table after the heading `## 4.` whose header is
  `| Phase | Prefix | From | To | IDs |`, up to the next blank line; the count column may hold
  a comma (`1,009`). `phase_map_problems(map_text, milestone_ids(spec_dir, "M1"))` returns one
  line per problem: an M1 ID in no row (`STO-347 is in no phase`), an ID in two rows, a row
  with `From` above `To`, a row whose count differs from `len(row_ids(...))`, a row that
  covers no M1 ID, a phase other than `P1` to `P7`, a totals row that differs from the sum of
  that phase's rows, and a `Total` that differs from the number of M1 IDs.
  `main(["--milestone", "M1", "--phase", "P1", "--phase-map", <path>])` prints the untested
  IDs of that phase (the M1 IDs of its rows minus `named_ids`), sorted, one per line, then
  `untested: <n>`, and exits 1 when `n > 0` unless `--report-only`. `--phase` without
  `--phase-map`, or `--phase-map` without `--phase`, is an argparse usage error (exit 2). A
  map with problems makes `main` print each problem and exit 1, so a broken map never reports
  a phase as tested.
- Produces, in `tests/docs/test_roadmap_rules.py`: `phase_plan_problems(plan_text: str,
  phase_ids: set[str]) -> list[str]`: the IDs of the plan's `## Requirement map` against the
  phase's IDs (missing, extra, mapped twice, a Task cell that is not one task number). The
  row check of a plan whose status is complete reuses `map_row_problems` unchanged.

- [ ] **Step 1: Write the failing tests.**
  In `tests/tools/test_trace_check.py` (fixture spec trees and maps are written to
  `tmp_path` by the test, as the M0 planted tests do; a fixture roadmap places MST-001 to
  MST-002 in M0 and MST-003 to MST-999 in M1, and `01-a.md` defines MST-003 to MST-008 and
  DAT-001 to DAT-004, with DAT placed in M1):
  - `test_trace_check_lists_a_phases_untested_ids__RDM_105`: with a fixture map giving
    MST-003 to MST-005 to P1 and the rest to P2, and tests naming MST-003, `main` with
    `--phase P1` prints `MST-004`, `MST-005`, `untested: 2` and exits 1; with
    `--report-only` the same lines and exit 0; `--phase P2` lists only P2's IDs.
  - `test_phase_option_needs_the_phase_map__RDM_105`: `--phase P1` alone and `--phase-map x`
    alone each exit 2 (argparse `SystemExit(2)`); `--phase P9` exits 2.
  - `test_broken_phase_map_fails_the_phase_trace__RDM_105`: a fixture map that leaves
    MST-006 in no row makes `main --phase P1` print `MST-006 is in no phase` and exit 1, even
    with `--report-only`.
  - `test_phase_map_check_finds_planted_errors__RDM_203`: from one clean fixture map
    (`phase_map_problems == []`), each planted change gives exactly the expected problem
    line: an ID left out; two rows overlapping on MST-004; `From` above `To`; a count of 3
    where the row covers 2; a row covering no M1 ID (MST-001 to MST-002, which are M0); phase
    `P8`; a totals row off by one; `Total` off by one; a count written `1,0` is read as 10.
  In `tests/docs/test_roadmap_rules.py`:
  - `test_m1_phase_map_gives_every_m1_id_one_phase__RDM_203`: on the real
    `docs/plans/*-m1-phases.md` and `docs/specs/`, `phase_map_problems(text,
    milestone_ids("M1")) == []`; the totals table sums to the number of M1 IDs.
  - `test_phase_plans_map_exactly_their_phase_ids__RDM_203`: for every
    `docs/plans/*-m1-p<K>-*.md` that exists (at least the P1 plan), `phase_plan_problems(plan,
    phase_ids(map, M1 IDs, "P<K>")) == []`.
  - `test_complete_phase_plans_name_real_tests__RDM_203`: for each such plan whose `Status`
    row contains the word `complete`, `map_row_problems(plan, tests/) == []`. A plan still in
    progress maps tests that do not exist yet, so the row check waits for the phase close
    (completion check 2 of the plan). The test asserts at least one phase plan was examined
    by the first of its two checks, so a renamed plan file cannot make it pass empty.
  - `test_phase_plan_map_check_finds_planted_errors__RDM_203`: planted plan texts: an ID of
    the phase missing; an ID of another phase present; an ID mapped twice; Task cell `2, 7`;
    each gives one problem; the clean text gives none. A planted plan with status
    `complete` and a row naming a missing test fails the row check; the same plan with
    status `draft` passes it (the ID check still applies).
  In `tests/tools/test_ci_workflow.py` (carry-forward R-25):
  - `test_with_keys_on_uses_steps_are_allowed_per_action__RDM_104`: `workflow_problems` on
    the real workflow is `[]`; planted edits each give a problem naming the step and the key:
    `with: {ref: other-branch}` on the checkout step; `with: {version: latest}` on the uv
    step; `with:` on a step that uses an action outside the allow-list; `with: {}` holding a
    nested mapping. The allow-list is a constant `WITH_KEYS: dict[str, frozenset[str]]` keyed
    by the action name before `@` (`actions/checkout`, `astral-sh/setup-uv`), both empty
    today, so adding a key is a deliberate edit of the test with a reason in its comment.
- [ ] **Step 2: Run** `uv run pytest tests/tools tests/docs -v`. The new functions are
  missing, so the trace and map tests fail with `AttributeError`; the R-25 test fails on the
  M0 check (a `with: ref:` passes today). Show the R-25 failure on the M0 code in a scratch
  worktree (`git worktree add --detach <dir> HEAD`), then remove the worktree.
- [ ] **Step 3: Implement.** Parse the two tables of section 4 with the same cell split as
  `map_row_problems` (strip, split on `|`); numbers are three digits; counts drop commas.
  `row_ids` filters `milestone_ids` by prefix and number, so IDs of other milestones inside a
  range are not M1 work (section 4's own rule). `main` computes the problems first and refuses
  a broken map. In `test_ci_workflow.py` replace the bare `"with"` allowance by the per-action
  check: `with` must be a mapping of scalars whose keys are in `WITH_KEYS[action]`; an action
  not in `WITH_KEYS` may not carry `with`. Keep every existing check.
- [ ] **Step 4: Run** the tests (PASS), `uv run python tools/trace_check.py --milestone M1
  --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md --report-only` (prints P1's 90
  IDs as untested, minus those M0 tests already name: DAT-011, STO-111, SEC-220), `uv run
  ruff check`, `uv run ruff format --check`. Commit: `M1 P1 task 2: Phase-map and trace
  tooling`.

### Task 3: `numpy`

**Status:** done (D-107 to D-109 recorded; `numpy` in the lock).

**Agent:** the coordinator, after the owner answers point 1 at stop 1.

**Files:**
- Change: `pyproject.toml`, `uv.lock`, `supply-chain/register.toml`; `NOTICE` (third-party
  note, if the owner's decision asks for one); `docs/decisions/decision-log.md` (the owner's
  decision, through the `change-decision` skill).

- [ ] **Step 1: Record the owner's decisions of stop 1** as the next decision-log entries
  (from D-107), through the `change-decision` skill, each with its alternatives and reason:
  `numpy` and its bundled runtime libraries; `lxml` and its bundled libiconv (acted on in P2);
  the encoding of `input_fingerprint` (owner point 4, used by Task 15). Update every spec
  each affects (SEC-301's notes; spec 01 section 8.1 for the encoding).
- [ ] **Step 2: Add the register entry** `[numpy]` from the research report, before the
  dependency (SEC-302; `register_check.py` fails otherwise).
- [ ] **Step 3: Add the dependency.** Move `exclude-newer` to the lock date less 7 days
  (SEC-303; `lock_checks.py` checks it), add `numpy>=2.5,<3` to the runtime dependencies,
  run `uv lock` without `--upgrade` so other pins stay, and `uv sync`. Disk: about 25 MB in
  `.venv` (stated to the owner with the question).
- [ ] **Step 4: Checks.** The licence scan, register check, lock checks and the full suite
  pass on Python 3.13 and 3.12.
- [ ] **Step 5: Commit** `M1 P1 task 3: numpy and the decisions of stop 1`.

### Task 4: M1 schema migrations, the visible set, private directories, older-database read path

**Files:**
- Create: `src/retrellysrag/storage/migrations/corpus/0002_m1.sql`,
  `src/retrellysrag/storage/migrations/registry/0002_m1.sql`,
  `tests/storage/test_m1_schema.py`
- Modify: `src/retrellysrag/storage/migrate.py` (the `keyword_rebuild_pending` row; the
  no-wait `open_for_write`; `open_for_read(migrate=False)` and `MigrationPending`),
  `src/retrellysrag/storage/corpus.py` (the `open` path with `migrate`, and `VISIBLE_TABLES`),
  `src/retrellysrag/storage/registry.py` (directory creation in `create_corpus`, and
  `require_version`), `src/retrellysrag/security/files.py` (SEC-220 modes)
- Modify (M0 tests that pin schema version 1): `tests/storage/test_schema.py`,
  `tests/support/schema_fixtures.py`, `tests/storage/test_corpus_store.py`

**What M0 already has, checked:** `0001_base.sql` (corpus) creates neither `secret_findings`
nor `chunk_fts`, `chunk_trgm`, `corpus_settings`, `root_identities`, `tables`,
`table_cells`, `embedding_spaces`, `embeddings`, `result_cache`, `golden_queries`,
`golden_entries` or `eval_records`. The registry's `0001_base.sql` has no `profiles`,
`audit_events`, `snapshots`, no `worker_leases.released_at` and none of spec 07's `corpora`
lifecycle columns. `derived_artifacts` already has `artifact_seq` (unique, not null, no
allocator). `security/files.py` only creates; its docstring defers the modes to M1.
`VISIBLE_TABLES` in `storage/corpus.py` holds the eight M0 tables.

**Interfaces:**
- Consumes: `Migrator` (`known`, `open_for_write`, `open_for_read`, `applied`,
  `pending_rebuilds`, M0), `inspect_database` (M0), `private_dir`, `private_file` (M0 seam),
  `SqliteRegistry.create_corpus` (M0), `SqliteCorpusStore.open` (M0); the
  table "The M1 visible set, table by table" at the end of this task.
- Produces:
  ```python
  # storage/migrations/corpus/0002_m1.sql, header (RR-3: it creates chunk_fts, so it declares
  # the rebuild; STO-255, STO-257):
  #   -- additive: true
  #   -- rebuilds: chunk_fts
  # storage/migrations/registry/0002_m1.sql, header:
  #   -- additive: true
  # storage/migrate.py: for a corpus script that declares `-- rebuilds: chunk_fts`, in that
  #   script's own transaction, when the run did not start at version 0 (STO-255: a new corpus
  #   holds no chunk and gets no pending row), the runner writes INSERT OR REPLACE INTO
  #   corpus_meta(key, value) VALUES ('keyword_rebuild_pending', '<the script's version>'),
  #   deletes any `keyword_rebuild` row and drops `chunk_fts_new` and `chunk_trgm_new` if they
  #   exist (a rebuild in progress was building the old schema; STO-283 "Discarding a
  #   rebuild"). The pending state is durable; Task 21 enqueues the job at acquire and its swap
  #   deletes the row
  REBUILD_PENDING_KEY = "keyword_rebuild_pending"              # storage/migrate.py
  # storage/migrate.py
  class MigrationDeferred(Exception): ...            # internal to storage, never a tool result
  class MigrationLockHeld(MigrationDeferred): ...     # mutex or migrate.lock held, by this process or another
  class MigrationPending(MigrationDeferred):          # RR-1: the database needs a migration this open may not run
      found: int; expected: int                       # never a catalogue code (as LeaseLost, STO-195); Task 11 reuses it
  def probe_version(path: Path) -> tuple[int, int]   # (application_id, user_version) without a lock (RR-1):
      # no `-wal` file, or an empty one: read from the header (user_version bytes 60 to 63,
      # application_id bytes 68 to 71, big-endian); otherwise a read-only connection
      # (`mode=ro` URI, `query_only`) that uses the existing `-wal` and `-shm`. A missing, empty
      # or foreign file: STO_NOT_OUR_DB (STO-250); a newer one follows STO-252
  class Migrator:
      def open_for_read(self, path, cfg, *, migrate: bool = True) -> sqlite3.Connection
      # migrate=False (a report-only read): probe_version first; below the code's version raise
      # MigrationPending, reading nothing else and creating no file; current: open as M0 does
  class Migrator:
      def open_for_write(self, path, cfg, *, backup_dir, wait: bool = True) -> sqlite3.Connection
      # wait=False: a database that needs no work opens as M0 does, taking no lock. Otherwise
      # the in-process mutex is tried without blocking; holding it, a `migrate.lock` this process
      # already holds (`lock_for(lock_path).held`) counts as held and is not touched, else
      # `try_acquire()`; either held: MigrationLockHeld. Holding both, M0's steps run unchanged
      # (re-read the version, space check, backup copy, scripts). The open releases only holds
      # it took (OsLock.try_acquire returns True for a lock this process already holds, and its
      # release would free another thread's hold; R-30). wait=True is M0's path (60 s, STO-253).
  # storage/corpus.py
  VISIBLE_TABLES  # M0's eight plus embeddings, embedding_spaces, tables, table_cells,
                  # chunk_fts, chunk_trgm; never corpus_settings (CFG-038)
  CORPUS_SUBDIRS: tuple[str, ...] = ("vectors", "evals")
  class SqliteCorpusStore:
      @classmethod
      def open(cls, record: CorpusRecord, mode: Literal["read", "write"], cfg: ConfigService,
               *, migrate: bool = True) -> SqliteCorpusStore
      # read mode, migrate=True (an ordinary read), database older than the code: migrate first
      # through open_for_write(wait=False), close, then open for read (choice 4), before any
      # read while user_version is below the code's (SR-12). The lock held:
      # STO_DB_BUSY (retryable, message "being upgraded"). The file or its directory not
      # writable, or SQLite reports a read-only database: STO_SCHEMA_TOO_NEW. The registry's
      # writability plays no part (STO-034). Any other migration error reaches the read as it is.
      # read mode, migrate=False (a report-only read, RR-1): open_for_read(migrate=False);
      # MigrationPending propagates to the caller (P5's status and doctor report the corpus
      # pending). write mode ignores `migrate` (a write-open always migrates, STO-253).
      # write mode: also ensures CORPUS_SUBDIRS through private_dir.
  # storage/registry.py (SR-11)
  class SqliteRegistry:
      def require_version(self, needed: int) -> None   # STO_SCHEMA_TOO_NEW when registry.db's
                                                        # user_version is below `needed`
  # Each registry repository declares the registry version it needs as a module constant
  # `REGISTRY_VERSION_NEEDED` and calls require_version(REGISTRY_VERSION_NEEDED) at the start of
  # every operation: the lease (Task 8) 2 (`released_at`), approvals (Task 12) 1, P3's
  # profiles, audit and snapshots 2. Below it every operation of that repository is refused
  # and nothing is written; the M0 reads (list_corpora, get_corpus) need version 1.
  # security/files.py
  def private_dir(path: Path) -> Path    # each directory it creates, parents included: 0o700
  def private_file(path: Path) -> Path   # a file it creates: 0o600; existing paths untouched
  ```

**The corpus script `0002_m1.sql`** (columns from spec 02 section 5, spec 14 section 5.1,
spec 01 section 2.2):

| Table | Definition |
|---|---|
| `corpus_settings` | `key TEXT PRIMARY KEY`, `value_json TEXT NOT NULL CHECK (json_valid(value_json))`, `updated_at TEXT NOT NULL` |
| `root_identities` | `name TEXT PRIMARY KEY`, `case_rule TEXT NOT NULL CHECK (case_rule IN ('fold','exact'))`, `probed INTEGER NOT NULL CHECK (probed IN (0,1))`, `created_at TEXT NOT NULL` |
| `secret_findings` | `source_version_id` (FK `source_versions`), `rule_id`, `rules_version`, `char_start`, `char_end`, `line_start`, `line_end` (all not null, `char_end >= char_start`); primary key (`source_version_id`, `char_start`, `rule_id`); index on `rule_id` |
| `tables` | `source_version_id` (FK `source_versions`), `table_id`, `n_rows`, `n_cols`, `page` (null), `x0`, `y0`, `x1`, `y1` (null), `coord_origin` (null or `top-left`/`bottom-left`), `unit` (null or `pt`/`px`), `caption` (null); primary key (`source_version_id`, `table_id`) |
| `table_cells` | primary key (`source_version_id`, `table_id`, `row_idx`, `col_idx`) without rowid; `row_span`, `col_span` (at least 1), `text`, `header_kind` (`none`, `column`, `row`), `page`, `x0` to `y1` (null); FK (`source_version_id`, `table_id`) to `tables` |
| `chunk_fts` | `CREATE VIRTUAL TABLE chunk_fts USING fts5(heading, header, prefix, body, ident, content = '', contentless_delete = 1, tokenize = "unicode61 tokenchars '_'", detail = full)`, exactly as spec 02 section 6 |
| `embedding_spaces` | `model_fingerprint TEXT PRIMARY KEY`, `state` (`building`, `active`, `retired`), `dim` (> 0), `db_dtype` (`float16`, `float32`), `fingerprint_json` (json), `file_name` (null), `file_generation INTEGER NOT NULL DEFAULT 0`, `created_at`, `retired_at` (null) |
| `embeddings` | `embedding_id INTEGER PRIMARY KEY AUTOINCREMENT`, `model_fingerprint` (FK `embedding_spaces`), `chunk_seq INTEGER NOT NULL` (an index id, STO-108; **no FK to `chunks`**, STO-073), `vector BLOB NOT NULL`, `index_text_sha256` (64 hex), `truncated` (0/1), `embedded_at`, `orphaned_at` (null); unique (`model_fingerprint`, `chunk_seq`); index (`model_fingerprint`, `index_text_sha256`); partial index on `orphaned_at` where not null |
| `result_cache` | `cache_key TEXT PRIMARY KEY`, `home_epoch INTEGER NOT NULL`, `epochs_json` (json), `created_at`, `last_used_at`, `value_z BLOB NOT NULL`; index `last_used_at` |
| `golden_queries` | `golden_id TEXT PRIMARY KEY`, `status` (`active`, `needs_review`, `stale`, `orphaned`, `retired`), `answerable` (0/1), `review` (`confirmed`, `unreviewed`), `created_at`, `body_json` (json); index `status` |
| `golden_entries` | primary key (`golden_id`, `entry_no`) without rowid; FK `golden_queries`; `source_id`, `content_sha256`, `span_start`, `span_end` (null), `grade` (1 or 2), `state` (`valid`, `stale`, `orphaned`), `body_json` (json); index `source_id` |
| `eval_records` | `record_id INTEGER PRIMARY KEY`, `kind`, `subject`, `created_at`, `stale` (0/1, default 0), `body_json` (json); index (`kind`, `subject`, `created_at`) |
| `corpus_meta` rows | `INSERT OR IGNORE`: `keyword_options` = `{"split_identifiers": true, "trigram": false}` (the defaults of `data.keyword.*`; the rebuild of STO-097 rewrites it); `artifact_seq_high` = `COALESCE(MAX(artifact_seq), 0)` of `derived_artifacts` (the allocator of STO-108, Task 15) |
| Triggers | `origin_records_keep` `BEFORE DELETE ON origin_records WHEN EXISTS (SELECT 1 FROM ledger_events WHERE source_version_id = OLD.source_version_id)`: `RAISE(ABORT, 'origin_records are kept while the version has a ledger entry')` (DAT-038). `derived_artifacts_fixed` `BEFORE UPDATE OF artifact_id, artifact_seq, kind, generator_kind, provider, model, model_version, prompt_sha256, parameters_json, code_version, generator_fingerprint, input_fingerprint ON derived_artifacts`: `RAISE(ABORT, 'derived_artifacts identity fields are fixed')` (DAT-146, DAT-165). Neither writes a table, so neither is a visible change through a trigger (STO-345) |

Why `AUTOINCREMENT` on `embeddings`: the delta of STO-120 is every row with `embedding_id`
above the file's `high_water`. Without `AUTOINCREMENT`, SQLite reuses the largest id after
that row is deleted (an orphan collected, STO-103), and a new row could get an id at or below
`high_water` while it is in neither the file nor the delta, so exact search would miss it.

Why `chunk_fts` is created unconditionally, though spec 02 section 6 says "created at M1 when
`index.lexical` is on": a migration reads no configuration, and `index.lexical` is a
per-corpus switch that can change later. An empty contentless table costs a few pages. With
the table always present, `KeywordIndex` needs no "table missing" branch, STO-093's invariant
(a row exists if and only if the chunk is `indexed` and `index.lexical` is on) holds with
zero rows on a T0 corpus, and turning `index.lexical` on later is the `rebuild_keyword_index`
job of TIR-028, which replaces the table as STO-283 says. Task 1 aligns the spec 02 sentence:
`chunk_fts` is created by the M1 migration and holds rows only while `index.lexical` is on.

Why `chunk_trgm` is not created here: `data.keyword.trigram` defaults to false, and a
migration cannot read the key. `keyword_options` records `trigram: false`; when the configured
value differs, the lease holder enqueues `rebuild_keyword_index` at lease start (STO-097), and
that job creates `chunk_trgm` as choice 1 defines it, with its one column named `text`
(an external-content table reads its column from `chunks` by name; probed on SQLite 3.53.1).

Why the header says `-- rebuilds: chunk_fts` (RR-3; the plan said `none` until 2026-11-30):
the script creates `chunk_fts`, and an older corpus with `indexed` chunks (an M0 corpus holds
none in practice, but STO-257's test builds one) would be left with indexed chunks that have no
keyword row. The runner therefore writes `keyword_rebuild_pending` in the script's own
transaction when it migrates an existing corpus, so lexical search reports itself unavailable
(STO-255) until Task 21's job builds the rows, swaps the table and deletes the row. A run that
starts at version 0 (a new corpus, no chunk) writes no pending row, so a new corpus's keyword
search is never off. The script also inserts `keyword_options`, so a migrated corpus and a new
one both record the options; a corpus whose row is missing is treated as differing (STO-097,
Task 21).

Why `-- additive: true`: the scripts add tables, columns, indexes, two triggers and two
`corpus_meta` rows, and change no existing column, so an M0 plugin can still read the
databases (`min_compatible_version` stays 1, STO-252). An M0 plugin never writes a newer
database (STO-252, STO-056), so the triggers never meet M0 code. Task 1 says in STO-252 that
such triggers and meta rows count as additive.

**The registry script `0002_m1.sql`:**

| Table or change | Definition |
|---|---|
| `profiles` | `name TEXT PRIMARY KEY`, `body_json TEXT NOT NULL CHECK (json_valid(body_json))`, `updated_at TEXT NOT NULL` |
| `audit_events` | `event_id TEXT PRIMARY KEY`, `at TEXT NOT NULL`, `action TEXT NOT NULL`, `corpus_uid TEXT`, `body_json` (json); indexes on `action` and `corpus_uid` (spec 13 section 2) |
| `snapshots` | `snapshot_id TEXT PRIMARY KEY`, `corpus_uid TEXT NOT NULL`, `name TEXT`, `kind` (`manual`, `auto`), `state` (`building`, `complete`), `pinned` (0/1, default 0), `created_at`, `size_bytes` (null, at least 0), `body_json` (json); index on `corpus_uid` |
| `worker_leases` | `ALTER TABLE worker_leases ADD COLUMN released_at TEXT` (null until a release, STO-342) |
| `corpora` (spec 07 section 4) | `ADD COLUMN description TEXT`; `ADD COLUMN previous_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(previous_ids_json))`; `ADD COLUMN cloud_permission TEXT NOT NULL DEFAULT 'unset' CHECK (cloud_permission IN ('unset', 'allow', 'local_only'))`; `ADD COLUMN cloud_decided_at TEXT`; `ADD COLUMN updated_at TEXT`, then `UPDATE corpora SET updated_at = registered_at`. `updated_at` stays nullable in the schema because `ADD COLUMN ... NOT NULL` needs a constant default; P3's writers always set it. The 500-character limit of `description` is `[CAL]` and is checked in code, not in a `CHECK` |

The column lists of `audit_events` and `snapshots` are the typed columns of spec 13 section 2;
everything else of those records lives in `body_json`.

**The M1 visible set** (STO-151; the table at the end of this task
governs the detail). `VISIBLE_TABLES` gains `embeddings`, `embedding_spaces`,
`tables`, `table_cells`, `chunk_fts` and `chunk_trgm`. `corpus_settings` stays out: CFG-038
and STO-151 raise the epoch only for keys marked `Aq = y`, so the caller (Task 6) raises it.
From this task on, every transaction that writes one of these tables raises the epoch: Task
14's tables and cells (`document`), Task 16's keyword rows and Task 19's `index_changes`
(the caller's `document`, `propagation` or `artifact`), Task 17's embedding batches
(`embeddings`) and spaces (`space`), Task 20's operations (`document`, `propagation`).

**Choice 4 for each database** (the read path of an older database):

| Database | A process that reads it below the code's version |
|---|---|
| `corpus.db` | Before any ordinary read while `user_version` is below the code's (every read but a report-only read, `migrate=False`), tries the migration without waiting (`open_for_write(wait=False)`, STO-253), then reads. Lock free: it migrates, so the first query after an upgrade pays the one-time migration, backup copy included. Lock held: that read is refused with `STO_DB_BUSY` (retryable), whose message says the corpus is being upgraded; nothing waits. Whether it may migrate depends only on the corpus file and its directory (writable by `os.access`, and no read-only error from SQLite), never on the registry: with a read-only registry (STO-034) a writable corpus is still migrated. The file or directory not writable, or a read-only file system: every read of that corpus is refused with `STO_SCHEMA_TOO_NEW`; other corpora are unaffected |
| `registry.db` | The same rule on the registry's own file: a registry whose file and directory are writable is migrated by `SqliteRegistry.__init__` (M0, at process start, where M0's wait is acceptable). One that is not writable (file, directory or file system) opens as it is (M0): the M0 tables keep answering (`list_corpora`, `get_corpus`, the corpus paths), so queries over existing corpora still run as STO-034 intends, and leases and approvals are already refused with `STO_REGISTRY_READONLY`. Each registry repository declares the version it needs (`REGISTRY_VERSION_NEEDED`) and calls `require_version` before each operation, which raises `STO_SCHEMA_TOO_NEW` when the registry is below it (SR-11). The registry owner tasks (8, 12, P3) declare and call it; Task 4 provides it and tests it |
| `logs/queries.db` | P1 adds no query-log migration. The rule for the first phase that does: the writer migrates it at process start (STO-346) and never on the query path; a log that cannot be migrated (file, directory or file system not writable) drops its batches and counts them as write failures (STO-271, EVL-003); a reader of it (spec 14) follows the corpus rule: a no-wait migration when the file is writable, `STO_DB_BUSY` while the lock is held, `STO_SCHEMA_TOO_NEW` when it is not writable |

**Error boundary (choice 4):**

| Error during the read-path migration | Class | What the caller sees |
|---|---|---|
| The file or directory not writable, or SQLite's read-only error | fail (that corpus only) | `STO_SCHEMA_TOO_NEW`, not retryable; the hint already says to reopen for writing; nothing written |
| The read-path migration fails creating its backup copy (`migrations-backup/` or its `.tmp`) or the source's journal: a `PermissionError` or `OSError` with `EACCES`, `EPERM` or `EROFS`, or SQLite's "unable to open database file" or read-only error at that point, with the source's `user_version` and bytes unchanged | fail (that corpus only) | `STO_SCHEMA_TOO_NEW`, not `STO_MIGRATION_FAILED`: nothing changed and the source is untouched. This covers a read-only directory on Windows, which `os.access` does not report |
| `MigrationLockHeld` (another process or thread holds `migrate.lock` or its mutex) | retry | `STO_DB_BUSY`, retryable, raised at once: the catalogue's code, retryable flag and hint, with the message `The corpus is being upgraded by another process; retry shortly.` and `detail = {"reason": "migrating"}`; nothing written |
| A read-only registry below the version a repository declares | fail (that repository's operation) | `STO_SCHEMA_TOO_NEW` from `require_version`; M0 registry reads still answer |
| A report-only read (`migrate=False`) of an older corpus | report | `MigrationPending(found, expected)`; no lock taken, no file created or changed |
| `STO_MIGRATION_NO_SPACE` | retry after freeing space | raised as is; retryable |
| `STO_MIGRATION_FAILED`, `STO_DB_CORRUPT` | halt (doctor) | raised as is; not retryable |

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_m1_schema.py` (helpers in
  the same file; the `0001`-only database is built from a scripts directory holding a copy of
  `0001_base.sql`, as `tests/support/db_fixtures.scripts` does):
  - `test_m1_corpus_tables_and_columns__STO_257`: a new corpus database has exactly the M0
    set plus the twelve corpus tables of the table above (`chunk_trgm` absent); every column,
    primary key, `NOT NULL`, `CHECK` and index named there exists (read with
    `PRAGMA table_xinfo`, `index_list`, `foreign_key_list`); `corpus_meta` holds
    `keyword_options` equal (as JSON) to `{"split_identifiers": true, "trigram": false}` and
    `artifact_seq_high` = `0`, and no `keyword_rebuild_pending` row.
  - `test_m1_registry_tables_and_columns__STO_257__STO_342`: the registry has `profiles`,
    `audit_events`, `snapshots` with the columns and indexes above, `worker_leases.released_at`
    null on every row after migration, and the five `corpora` columns, with
    `previous_ids_json = '[]'`, `cloud_permission = 'unset'` and `updated_at =
    registered_at` on a row that existed before the migration.
  - `test_m0_corpus_with_rows_upgrades__STO_257`: a `0001`-only corpus with one
    representative row per M0 table (the M0 inserter, including an `indexed` chunk and a
    `derived_artifacts` row with `artifact_seq` 7) migrates; every row is unchanged;
    `integrity_check` is `ok`; `foreign_key_check` is empty; `artifact_seq_high` is `7`; the
    M1 tables are empty.
  - `test_m1_script_headers__STO_251__STO_252__STO_255`: `Migrator("corpus").known()[1]` has
    `additive` true, `rebuilds_fts` true (header `chunk_fts`, RR-3), `foreign_keys_off` false;
    the registry `0002` has `additive` true and `rebuilds_fts` None; after migrating a
    version-1 corpus, `min_compatible_version` is still `1` (the triggers that refuse writes
    and the new `corpus_meta` rows count as additive, STO-252's M1 part) and
    `pending_rebuilds` names `0002`; a copy of the corpus `0002` with its `-- rebuilds:` line
    removed, in a scratch scripts directory, is refused by `known()` with
    `STO_MIGRATION_FAILED` naming it (the real script names `chunk_fts`).
  - `test_m0_corpus_with_indexed_chunks_gets_rebuild_pending__STO_257` (STO-257's M1 part,
    the migration side; the acquire side is Task 21's): a `0001`-only corpus with three
    `indexed` chunks migrates to version 2 and holds `keyword_rebuild_pending = '2'` and
    `keyword_options` equal to `{"split_identifiers": true, "trigram": false}`, written in the
    script's transaction; a corpus created new (a run from version 0) holds the same
    `keyword_options` and no `keyword_rebuild_pending`; with a `keyword_rebuild` row and
    `chunk_fts_new` planted in a version-1 corpus (by raw SQL), the migration deletes the row
    and drops the table in the same transaction.
  - `test_rebuild_pending_row_is_durable__STO_255`: in a scratch scripts directory holding the
    real `0001` and `0002` and a fixture `0003` that declares `-- rebuilds: chunk_fts`,
    migrating a version-2 corpus writes `corpus_meta.keyword_rebuild_pending = '3'` in the
    same transaction as `user_version = 3` (a failure injected in `0003`'s body leaves neither,
    and the row is absent); `pending_rebuilds` names `0003`; a registry fixture script with the
    same header writes no such row (corpus only).
  - `test_m1_visible_set__STO_151`: `VISIBLE_TABLES` is the M0 eight plus the six above and
    excludes `corpus_settings`; for each of the six, a write transaction that inserts one row
    and does not call `bump_epoch` is rolled back with `RuntimeError("visible change without
    epoch raise")` and leaves nothing; the same insert with `bump_epoch` commits; an insert
    into `corpus_settings` without `bump_epoch` commits.
  - `test_embeddings_has_no_foreign_key_to_chunks__STO_073`: `PRAGMA foreign_key_list
    (embeddings)` names only `embedding_spaces`; an `embeddings` row for chunk seq N survives
    deleting chunk N with foreign keys on, and `foreign_key_check` stays empty; a chunk
    inserted after N is deleted gets a seq above N, so the orphan cannot name it.
  - `test_embedding_ids_never_reused__STO_120`: after deleting the row with the largest
    `embedding_id`, the next insert gets a larger id.
  - `test_chunk_fts_present_and_contentless__STO_093`: `chunk_fts` exists in a new corpus
    with the columns `heading`, `header`, `prefix`, `body`, `ident` in that order; a row
    inserted with rowid 5 matches a `MATCH` on a body token; selecting `body` returns null
    (contentless); `DELETE FROM chunk_fts WHERE rowid = 5` succeeds and the match is gone.
  - `test_private_modes_ignore_umask__SEC_220`: with the umask set by the test to `0o000`,
    then `0o022`, then `0o077` (restored in `finally`), `private_dir` on a path with two
    missing parents creates all three with mode `0o700`, and `private_file` creates a file
    with `0o600`; an existing directory with `0o755` keeps it (SEC-222). On Windows the test
    takes the other branch inside the test (no skip): the paths exist and `os.stat` succeeds.
  - `test_corpus_dirs_vectors_evals_private__SEC_220`: `create_corpus` leaves
    `vectors/` and `evals/` in the corpus directory; on POSIX the data home, the corpus
    directory, `vectors/` and `evals/` are `0o700`, and after a write through the store
    `corpus.db`, `corpus.db-wal` and `corpus.db-shm` are `0o600`; on Windows the directories
    exist. The creation goes through `private_dir` (a spy sees both paths).
  - `test_external_corpus_dirs_on_first_write_open__SEC_220__STO_015`: a corpus directory
    copied elsewhere without `vectors/` and `evals/` and registered: `register` leaves the
    directory digest unchanged (STO-015); `open(record, "read", cfg)` creates nothing;
    `open(record, "write", cfg)` creates both, `0o700` on POSIX.
  - `test_older_corpus_read_migrates_first__STO_253`: a corpus left at version 1 (built from
    the `0001`-only scripts directory, then registered): `SqliteCorpusStore.open(record,
    "read", cfg)` returns a store whose reads of `corpus_settings` succeed; the file is at
    version 2 afterwards and `migrations-backup/corpus.db.v1.bak` exists. The same process
    then closes the store, puts a version-1 copy of the file back (as a restore would), and
    its next read open migrates it again: the rule is "before any read while below", never a
    once-per-process memo (SR-12).
  - `test_report_only_read_leaves_older_corpus_unchanged__STO_253` (RR-1): the same
    version-1 corpus; the SHA-256 of `corpus.db` and a listing of every file in the corpus
    directory (names, sizes, modification times) are recorded; `SqliteCorpusStore.open(record,
    "read", cfg, migrate=False)` raises `MigrationPending` with `found == 1` and `expected ==
    2`; afterwards the digest and the listing are identical (no `-wal`, `-shm`,
    `migrate.lock` write or backup copy) and no lock was taken (a spy on `OsLock.try_acquire`
    and `acquire` sees no call). With a `-wal` that holds a committed write (a raw writer
    connection left open with `wal_autocheckpoint = 0`), the probe reads the version through
    the read-only connection and gives the same result. A foreign file gives `STO_NOT_OUR_DB`;
    a current corpus opens with `migrate=False` and reads. An ordinary read afterwards
    migrates the corpus.
  - `test_older_corpus_read_refused_when_migration_impossible__STO_253`: the same corpus with
    `corpus.db` read-only (the `read_only_file` helper: POSIX mode, Windows attribute)
    raises `STO_SCHEMA_TOO_NEW` with `retryable` false and leaves the file's bytes unchanged;
    on POSIX the same with a writable file in a directory of mode `0o500` (on Windows the
    test takes the read-only-file branch again, no skip).
  - `test_older_corpus_read_backup_failure_is_too_new__STO_253`: the same version-1 corpus
    with a writable `corpus.db`: with the backup step's file creation patched to raise
    `PermissionError` (all three systems), and on POSIX also with a real `migrations-backup/`
    directory of mode `0o500` (on Windows the patched branch only, no skip), the read open
    raises `STO_SCHEMA_TOO_NEW` (not `STO_MIGRATION_FAILED`), the file's bytes and
    `user_version` are unchanged, no backup file exists, and one warning names the cause.
  - `test_older_corpus_read_ignores_registry_writability__STO_253__STO_034`: with
    `registry.db` made read-only and `corpus.db` writable, the read open migrates the corpus
    (version 2 afterwards) and its reads answer.
  - `test_older_corpus_read_never_waits_for_the_lock__STO_253`: with the corpus's
    `migrate.lock` held by a child process (`tests/support/lock_proc.py`, which prints
    `held`), the read open raises `STO_DB_BUSY` with `retryable` true within 2 s (far under
    the 60 s wait), its message says the corpus is being upgraded and `detail.reason` is
    `migrating`, and the file is still at version 1 with its bytes unchanged; with the mutex
    held by another thread of this process the result is the same, and afterwards the
    thread's mutex and lock holds are intact; once the child's standard input is closed and
    `wait_for` sees the lock free, the next read open migrates. With `migrate.free_bytes`
    patched to 0 it raises `STO_MIGRATION_NO_SPACE` (retryable). The child is stopped in
    `finally`.
  - `test_readonly_older_registry_answers_m0_reads__STO_034__STO_253`: a registry left at
    version 1 with one corpus, made read-only: `SqliteRegistry` opens it, `list_corpora` and
    `get_corpus` answer, and a query over the corpus (a store opened `"read"`) answers;
    `require_version(2)` raises `STO_SCHEMA_TOO_NEW` (not retryable) and `require_version(1)`
    returns; an operation of a test-only repository declaring `REGISTRY_VERSION_NEEDED = 2`
    is refused with `STO_SCHEMA_TOO_NEW` and writes nothing; the file's bytes are unchanged;
    on the writable registry (migrated) `require_version(2)` returns (SR-11).
  - M0 tests brought to the M1 schema: `tests/support/schema_fixtures.py` gains
    representative-row inserters for the M1 tables and takes the `migration_test`
    registrations of both versions (`("corpus", 2)` and `("registry", 2)` point at the upgrade
    checks above, defined there), so `test_each_migration_has_upgrade_test__STO_257` covers
    version 2 whichever test file runs alone; in `tests/storage/test_schema.py`,
    `test_scripts_ship_in_the_package__STO_251` expects versions `[1, 2]` and the `0002`
    files, and `test_table_sets_are_the_m0_sets_of_spec_02_section_21__STO_257` builds the
    database from the `0001`-only scripts directory, so it still checks the M0 sets at
    version 1; `tests/storage/test_corpus_store.py` expects `schema_version` equal to the
    code's highest corpus migration.
- [ ] **Step 2: Run them and see them fail.** Expected: the table and header tests fail with
  `AssertionError` (tables missing, `known()` has one script); `STO_073`, `STO_120`,
  `STO_093` fail with `sqlite3.OperationalError: no such table`; the visible-set test fails
  with `AssertionError` (M0's set lacks the six tables); the
  pending-row test fails because M0's runner writes no row; the SEC-220 mode tests fail with
  `AssertionError` on the mode (`0o755` from M0's `mkdir` under umask `0o022`), shown on M0
  code in a scratch worktree; the older-read test fails with `sqlite3.OperationalError: no
  such table: corpus_settings` on M0 code (scratch worktree); the refusal test fails because
  M0 opens the old database without error; the no-wait test fails with `TypeError` (no
  `wait` keyword) and, on M0 code, the read open neither migrates nor refuses; the registry
  test fails with `AttributeError` (`require_version`); the report-only test fails with
  `TypeError` (no `migrate` keyword); the STO-257 test fails because the script is missing
  and, once it exists with M0's runner, no pending row is written.
- [ ] **Step 3: Implement the schema.** The two scripts as tabled; header lines first,
  comments after them; the corpus script mentions `chunk_fts` only in statements and the
  header. In `migrate.py`, `_apply_script` adds, for a `corpus` script with `rebuilds_fts`
  true and a run that did not start at version 0, the `keyword_rebuild_pending` statement,
  `DELETE FROM corpus_meta WHERE key = 'keyword_rebuild'` and `DROP TABLE IF EXISTS` of
  `chunk_fts_new` and `chunk_trgm_new`, before the bookkeeping statements, in the same
  transaction.
- [ ] **Step 4: Update the visible set.** In `storage/corpus.py`, `VISIBLE_TABLES` gains the
  six tables of the table at the end of this task (nothing else in the guard changes in this
  task; STO-345's trigger and cascade rule stays Task 10's).
- [ ] **Step 5: Implement the directories and the read path.**
  - `security/files.py`: `private_dir` walks the missing ancestors from the top, creates each
    with `os.mkdir(p, 0o700)` and then `os.chmod(p, 0o700)`, so the umask cannot widen or
    narrow it; it never changes an existing directory (SEC-222). `private_file` opens with
    `O_CREAT | O_EXCL` and mode `0o600`, then `os.fchmod` to `0o600`. The umask is not
    changed: it is process-wide, and clearing it while other threads create files would widen
    their modes. On Windows the mode calls are skipped (the access list is inherited,
    SEC-221). `data.permissions.enforce` (SEC-222) wraps these calls in P3.
  - `registry.create_corpus`: after `_check_dir(directory)` and before `_make_database`,
    `private_dir` each name of `CORPUS_SUBDIRS`. `require_version(needed)` compares
    `user_version` of `registry.db`, read once at open, with `needed`.
  - `migrate.py`: `open_for_write(wait=False)` as in Interfaces; the three exception classes;
    `probe_version` and `open_for_read(migrate=False)`. The `wait=True` path is unchanged.
  - `SqliteCorpusStore.open`: in write mode, after the path check and before the database
    opens, `private_dir` each of `CORPUS_SUBDIRS`. In read mode with `migrate=False`, call
    `open_for_read(migrate=False)` and let `MigrationPending` propagate. In read mode with
    `migrate=True`, read
    `inspect_database(db_path).user_version`; when it is below the highest known migration,
    refuse with `STO_SCHEMA_TOO_NEW` if `os.access` says the file or the directory is not
    writable; otherwise call `migrator.open_for_write(..., wait=False)` and close the
    connection at once, translating `MigrationLockHeld` into the `STO_DB_BUSY` of the table
    above, a `sqlite3.OperationalError` whose message says `readonly` into
    `STO_SCHEMA_TOO_NEW`, and a failure to create the backup copy or the journal (the row of
    the table above: the permission or read-only error is the `__cause__` of the
    `STO_MIGRATION_FAILED`, or raised as is, and `inspect_database` then shows the source's
    `user_version` unchanged) into `STO_SCHEMA_TOO_NEW`, logging the cause at warning; then
    open for read as M0 does. Every other error propagates with
    its own code (table above). Log the read-path migration at info with the corpus uid and
    the two versions, and a refusal for a held lock at info with the corpus uid.
  - The M0 test updates of step 1.
- [ ] **Step 6: Run, lint, commit.** `uv run pytest tests/storage -q` (all storage tests,
  because the schema version and the visible set change under them) and the 3.12 run;
  `uv run ruff check`; `uv run ruff format --check`. Commit: `M1 P1 task 4: M1 schema
  migrations, visible set, private directories, older-database read path`.

#### The M1 visible set, table by table (STO-151, M1 part)


A table joins when a query reads it, so a write to it changes what a query can return. Each
M1 writer raises the epoch in the same transaction with the reason shown (STO-151's table;
`orphans` is the reason Task 1 adds for orphan collection):

| M1 table | Joins | Why | Writers and their reasons |
|---|---|---|---|
| `tables`, `table_cells` | yes | The cell grid citations and table chunks are read from (ING-140) | the document commit (`document`, Task 20 over Task 14's repository); propagation deleting them with a version (`propagation`) |
| `chunk_fts`, `chunk_trgm` | yes | Keyword search reads them (STO-093); a row added or removed changes results | the document commit (`document`); an artifact becoming or ceasing to be `valid` (`artifact`, STO-096); propagation (`propagation`); the keyword swap that renames `chunk_fts_new` (`index`, STO-283); `collect_orphans` row deletions (`orphans`). Batches into `chunk_fts_new` raise nothing: no query reads it before the swap |
| `embedding_spaces` | yes | `state`, `file_name` and `file_generation` decide which vectors dense search reads | `ensure_space` creating the corpus's first space (`space`, Task 17); a vector-file generation swap updating `file_name` and `file_generation` (`generation`, Task 18, STO-113); `delete_space` (`space`) |
| `embeddings` | yes | Dense search and the delta read them (STO-120) | an embedding batch, `add` and `copy_vector` (`embeddings`, STO-104); `orphan` inside propagation (`propagation`); `collect_orphans` deleting orphaned rows past the grace period (`orphans`) |
| `corpus_settings` | no | Only writes the caller flags as affecting queries raise the epoch (CFG-038, COR-061); a guard would force a raise on every write, including keys that change no result | flagged writes raise `settings:<key>` by the caller's choice (Task 6) |
| `secret_findings` | no | Read by run reports and checks, never by a query; written only with a version's text, whose transaction raises anyway | |
| `root_identities` | no | Path identity for ingestion (ING-019); no query reads it | |
| `result_cache` | no | Keyed on the epoch (QRY-180); written by no-wait writes from any process; raising would invalidate the entry being written | |
| `golden_queries`, `golden_entries`, `eval_records` | no | Evaluation data; no retrieval path reads them | |

The table set is M0's eight plus `tables`, `table_cells`, `chunk_fts`, `chunk_trgm`,
`embedding_spaces` and `embeddings`; each added name carries a comment with its reasons.

### Task 5: Record types and protocols

**Files:**
- Create: `src/retrellysrag/model/data.py`, `src/retrellysrag/config/keys_m1.py`,
  `tests/model/test_data.py`, `tests/config/test_keys_m1.py`
- Modify: `src/retrellysrag/storage/protocols.py`, `src/retrellysrag/storage/__init__.py`,
  `src/retrellysrag/config/registry.py` (`default_registry` loads the M1 keys),
  `tests/storage/test_protocols.py`

**Interfaces:**
- Consumes: `ReadTxn`, `WriteTxn`, `LeaseToken` (the `Protocol` in `storage/corpus.py`),
  M0.
- Produces (`model/data.py`): the literals of the skeleton (`SourceStatus`,
  `VersionStatus`, `ParseStatus`, `OriginalState`, `IngestState`, `BlockType`, `LedgerKind`,
  `ArtifactKind`, `ArtifactStatus`, `LinkRole`) plus `UriKind = Literal["file", "url",
  "git_file"]`, `InputKind = Literal["chunk", "artifact"]`, `GeneratorKind =
  Literal["llm", "local_model", "algorithm"]`, `DateKind` (the ten kinds of spec 01
  section 3), `DatePrecision`, `OsMetaKind`, `CoordOrigin = Literal["top-left",
  "bottom-left"]`, `Unit = Literal["pt", "px"]`, `HeaderKind = Literal["none", "column",
  "row"]`, `SecretScanMode = Literal["off", "report", "mask"]`. Frozen dataclasses, fields
  in the order of the spec tables, lists as tuples, maps as `Mapping[str, object]`:

  | Class | Fields (spec) | Physical additions (spec 02 section 5) |
  |---|---|---|
  | `Source` | spec 01 2.1 source rows: `source_id`, `corpus_uid`, `canonical_uri`, `uri_kind`, `title`, `mimetype`, `authority_class`, `tags`, `status`, `current_version_id`, `first_seen_at` | `removed_by_user: bool = False` |
  | `SourceVersion` | spec 01 2.1 source version rows (27 fields from `source_version_id` to `searchable`) | `ingest_state: IngestState` |
  | `ExtractedText` | spec 01 2.2: `source_version_id`, `text`, `text_sha256`, `char_count`, `line_count` | none (compression is the repository's) |
  | `SecretFinding` | spec 01 2.2: `source_version_id`, `rule_id`, `rules_version`, `char_start`, `char_end`, `line_start`, `line_end` | none |
  | `LedgerEvent` | spec 01 2.2: `event_id`, `at`, `source_id`, `source_version_id`, `kind`, `detail` | none |
  | `Chunk` | spec 01 2.3: `chunk_id`, `source_id`, `text`, `text_sha256`, `heading_path`, `occurrence`, `block_type`, `index_header`, `chunker_name`, `chunker_version` | `indexed: bool = False`, `token_count: int \| None = None`, `chunk_seq: int \| None = None` (None until stored) |
  | `ChunkPlacement` | spec 01 2.3 placement rows, with the logical `chunk_id`, `parent_chunk_id`, `prev_chunk_id`, `next_chunk_id` | none (the repository maps ids to `chunk_seq`, `parent_seq`, `prev_seq`, `next_seq`) |
  | `ChunkRegion` | spec 01 2.3 region rows: `chunk_id`, `source_version_id`, `region_no`, `page`, `x0`, `y0`, `x1`, `y1`, `coord_origin`, `unit`, `page_width`, `page_height`, `char_start`, `char_end` | `ordinal: int` (the placement key) |
  | `DateCandidate` | spec 01 section 3, all eleven fields | none |
  | `OriginRecord` | spec 01 section 4, every field of the four groups | none |
  | `TableRecord` | the logical key (`source_version_id`, `table_id`) | `n_rows`, `n_cols`, `page`, `x0`, `y0`, `x1`, `y1`, `coord_origin`, `unit`, `caption` |
  | `TableCell` | the logical key (`source_version_id`, `table_id`, `row_idx`, `col_idx`) | `row_span`, `col_span`, `text`, `header_kind`, `page`, `x0`, `y0`, `x1`, `y1` |
  | `Generator` | spec 01 8.1 generator rows: `generator_kind`, `provider`, `model`, `model_version`, `prompt_sha256`, `parameters`, `code_version`, `generator_fingerprint` | none |
  | `DerivationLink` | spec 01 8.1: `artifact_id`, `input_kind`, `input_id`, `input_hash`, `role`, `support_start`, `support_end` | none |
  | `DerivedArtifact` | spec 01 8.1: `artifact_id`, `corpus_uid`, `kind`, `text`, `text_sha256`, `generator`, `input_fingerprint`, `status`, `generated_at`, `invalidated_at`, `invalid_reason` | `artifact_seq: int \| None = None` |
  | `DocumentCommit` | as the skeleton | |

  `original` (spec 01 2.2) has no new class: M0's `OriginalRecord` in `storage/originals.py`
  covers it.
- Produces (`storage/protocols.py`): every value type the index protocols take and return,
  defined here so the protocols can name them in wave 1; Tasks 16 to 18
  import them from here and define none of their own: `KeywordTable`, `KeywordFields`, `KeywordFilters`,
  `SpaceRecord`, `VectorRow`, `StoredVector`, `Coverage` exactly as the skeleton, and
  ```python
  @dataclass(frozen=True)
  class RebuildReport: fingerprint: str; generation: int; file_name: str; rows: int
      live_rows: int; compacted: bool; seconds: float
  @dataclass(frozen=True)
  class DeleteSpaceReport: fingerprint: str; rows_deleted: int; files_removed: tuple[str, ...]
      files_kept: tuple[str, ...]
  @dataclass(frozen=True)
  class GenerationSweep: removed: tuple[str, ...]; kept: tuple[str, ...]; bytes_freed: int   # moved here from Task 18
  @runtime_checkable
  class KeywordIndex(Protocol):     # the skeleton's SqliteKeywordIndex methods
      def add(self, txn: WriteTxn, index_id: int, fields: KeywordFields, *,
              table: KeywordTable = "live") -> None: ...
      def remove(self, txn: WriteTxn, index_ids: Iterable[int], *, table: KeywordTable = "live") -> None: ...
      def search(self, txn: ReadTxn, expression: str, *, weights: tuple[float, float, float, float, float],
                 limit: int, filters: KeywordFilters | None = None,
                 notices: list[Notice] | None = None) -> list[tuple[int, float]]: ...
      def trigram_search(self, txn: ReadTxn, substring: str, *, limit: int) -> list[int]: ...
      def count(self, txn: ReadTxn) -> int: ...
      def available(self, txn: ReadTxn) -> bool: ...
  @runtime_checkable
  class VectorIndex(Protocol):      # the skeleton's SqliteVectorIndex methods; no build_beside,
      ...                           # activate_space, reopen_space, abort_build (M3)
      # ensure_space, add, find_vector, copy_vector, get_vectors, orphan, wanting, coverage,
      # publish(lease: LeaseToken, ...), tombstone, rebuild, delete_space,
      # tombstone_stale(lease, fingerprint) -> int and sweep_leftovers(lease) -> GenerationSweep
      # (the two worker.lock-holder methods spec 02 section 18 lists; SR-26), and
      def search_dense(self, txn: ReadTxn, fingerprint: str, query: bytes, k: int,
                       allowed: frozenset[int] | None = None, *,
                       notices: list[Notice] | None = None) -> list[tuple[int, float]]: ...
  ```
  The M1 methods of `OriginalsStore` (`release`, `recover_moved`, `moved_pending`) and of
  `Maintenance` (`collect_orphans`, `rebuild_keyword_index`, `recover_moved_hook`,
  `vector_file_checks`), which spec 02 section 18 also lists (SR-26), are added to those
  protocols by Tasks 22 and 21, which implement them: M0's
  `test_storage_defaults_satisfy_protocols__MST_040` checks each M0 default against its
  protocol, so adding them here would fail it until then. `VectorIndex` has no default before
  Task 17, so its two methods are declared here.
  `LeaseToken` in these signatures is the `Protocol` of `storage/corpus.py`. The docstrings of
  `publish`, `tombstone`, `rebuild` and `delete_space` state choice 2: a holder writes vector
  files only while it also holds `worker.lock` (`holds_os_lock`); otherwise the call writes no
  file and the SQLite delta serves (STO-120, STO-117). `search_dense` appends its notices
  (`STO_VECTOR_FILE_INVALID`, `STO_VECTOR_DELTA_LARGE`) to `notices` when given. No repository
  protocol is added: the repositories are constructed over a transaction of one
  `CorpusStore` and are not swappable on their own (spec 02 section 18 lists them as parts of
  `CorpusStore`, "later"); a protocol with one implementation and no contract suite would
  add nothing. `KeywordTable` is `Literal["live", "rebuild"]`: `"rebuild"` writes
  `chunk_fts_new` and `chunk_trgm_new` while STO-283's rebuild runs (Tasks 16, 19, 21).
  `storage/__init__.py` exports the two protocols, `KeywordTable` and the nine value types by
  name through its lazy table, but does not add the protocols to its `PROTOCOLS` tuple;
  Tasks 16 and 17 add each one there, with its default and contract suite.
- Produces (`config/keys_m1.py`): `M1_SPECS: tuple[KeySpec, ...]`, every key P1 reads, with
  the type, default, layers, class and `Aq` of its spec 12 section 5 row; `default_registry()`
  returns `KeyRegistry([*M0_SPECS, *M1_SPECS])`. The keys P1's tasks read that M0 does not
  register (Tasks 2, 7 to 12 and 23 read only M0 keys; Task 14 reads the M0 key
  `data.text.compression_level`, 6 `[CAL]`, which `M1_SPECS` does not repeat; `Label` is the
  default's mark, `[CAL]`, `[LIT]` or none for a non-numeric default):

  | Key | Type | Default | Label | Read by |
  |---|---|---|---|---|
  | `ingest.history.searchable` | bool | false | none | Task 20 (`CommitContext.history_searchable`, DAT-074); layers U C, class B, `Aq` y; Task 6's epoch test |
  | `ingest.history.retention_versions` | int | 3 | `[CAL]` | Task 20 (expiry, DAT-076); 0 is no limit; layers U C, class B, `Aq` n |
  | `ingest.history.retention_days` | int | 365 | `[CAL]` | Task 20 (expiry, DAT-076); 0 is no limit; layers U C, class B, `Aq` n |
  | `data.keyword.split_identifiers` | bool | true | none | Task 21 (compared with the recorded value; 16 reads only the recorded one); takes effect `job` |
  | `data.keyword.trigram` | bool | false | none | Task 21 (as above); takes effect `job` |
  | `data.keyword.rebuild_batch_ids` | int | 10000 | `[CAL]` | Task 21 (index ids per keyword-rebuild unit, chunk and artifact ranges alike; STO-283, RR-6); layers U, class A, `Aq` n, as its spec 12 row |
  | `data.vectors.db_dtype` | enum `float16`, `float32` | `float16` | none | Task 17 (at space creation); takes effect `job` |
  | `data.vectors.headroom_pct` | int | 10 | `[CAL]` | Task 18; takes effect `job` |
  | `data.vectors.compact_tombstone_pct` | int | 20 | `[CAL]` | Task 18, 21; takes effect `job` |
  | `data.vectors.search_block_rows` | int | 65536 | `[CAL]` | Task 18; takes effect `job` |
  | `data.vectors.delta_max_rows` | int | 50000 | `[CAL]` | Task 18; takes effect `job` |
  | `data.vectors.rebuild_batch_rows` | int | 50000 | `[CAL]` | Task 18; takes effect `job` |
  | `data.vectors.reuse_grace_hours` | int | 24 | `[CAL]` | Task 21; takes effect `job` |
  | `data.vectors.sqlite_scan_rows` | int | 20000 | `[CAL]` | Task 18; takes effect `job` |
  | `hardware.search_threads` | int | 0 (derived: physical cores, at most 4) | `[CAL]` | no P1 task (registered only); applied by P6's entry points; takes effect `restart` |
  | `hardware.max_open_vector_files` | int | 16 | `[CAL]` | Task 18; takes effect `restart` |

  `query.stale_derived` is not read in P1: Task 20 tests DAT-164 through
  `ArtifactRepo.returnable(..., stale_derived=...)`, which takes the value as an argument; P4's
  query path reads the key.

- [ ] **Step 1: Write the failing tests.**
  - `tests/model/test_data.py`:
    - `test_record_fields_equal_spec_tables__STO_320`: for each class, the dataclass field
      names, in order, equal the backticked field names parsed from its table in
      `docs/specs/01-data-model-and-provenance.md` (sections 2.1 to 2.3, 3, 4, 8.1; entity
      rows grouped by the first column), followed by the physical additions listed in a
      table in the test, each of which is checked to appear in the spec 02 section 5 row of
      its table. `TableRecord` and `TableCell` are checked against the key and the physical
      additions of the `tables` and `table_cells` rows of spec 02 section 5.
    - `test_records_frozen_and_typed__STO_320`: every class is a frozen dataclass; every
      field has an annotation; no annotation names a type outside builtins, `typing`,
      `collections.abc` and `retrellysrag.model.data`.
    - `test_literals_equal_spec_enums__STO_320`: each literal's values equal the enumeration
      in its spec table (for example `VersionStatus` equals the `status` row of 2.1,
      `ParseStatus` includes `no_text`, `DateKind` the ten kinds of section 3).
  - `tests/storage/test_protocols.py`:
    - `test_index_protocols_exported_and_runtime_checkable__STO_320`: `KeywordIndex` and
      `VectorIndex` are in `storage.__all__`, live in `retrellysrag.storage.protocols`, are
      runtime-checkable, and an object with none of the methods is not an instance; the
      M3 methods are absent from `VectorIndex`; `tombstone_stale` and `sweep_leftovers` are
      present on it, and `KeywordIndex.search` takes `notices` (SR-26, SR-15).
    - `test_protocol_annotations_name_no_numpy_or_sqlite3_type__MST_041__STO_320`: for every
      public method of every protocol in `protocols.py` (the M0 seven and the two new ones),
      `typing.get_type_hints` of parameters and return resolve, and no type reachable through
      unions, containers and literals has a `__module__` starting with `numpy` or `sqlite3`;
      the module's AST imports neither. The checker itself refuses a planted class whose
      `__module__` is `numpy` and refuses `sqlite3.Row`.
    - `test_index_protocol_returns_are_allowed_types__MST_041`: the M0 `_allowed` check
      applied to the returns of the two new protocols, with the nine value types added to
      `STORAGE_RESULT_TYPES` on purpose.
    - The M0 tests over `PROTOCOL_NAMES` (defaults, contract binding) keep their M0 list;
      the two new names sit in a local `M1_INDEX_PROTOCOLS` tuple until Tasks 16 and 17 move
      each into `PROTOCOL_NAMES` with its default and contract suite (they own this file in
      their waves).
  - `tests/config/test_keys_m1.py`:
    - `test_m1_keys_match_spec_12_rows__CFG_100`: for each key of `M1_SPECS`, the type,
      default, layers, class and `Aq` equal its row in spec 12 section 5 (parsed from the spec
      file with `tests/support/spec_tables.py`); `[CAL]` and `[LIT]` defaults parse in their
      type (CFG-905's rule); `default_registry()` holds every M0 and M1 key exactly once.
    - `test_corpus_keys_allow_corpus_layer__CFG_001`: `ingest.history.searchable`,
      `.retention_versions` and `.retention_days` validate in the `corpus` layer
      (`registry.validate(key, value, "corpus")`), and a negative retention value is
      `CFG_VALUE_INVALID`.
- [ ] **Step 2: Run them and see them fail.** Expected: `ModuleNotFoundError:
  retrellysrag.model.data` and `retrellysrag.config.keys_m1`; `AttributeError` for
  `KeywordIndex` on `storage`.
- [ ] **Step 3: Implement.** The dataclasses and literals; the value types and protocols in
  `protocols.py` with the skeleton's signatures; exports in `storage/__init__.py`'s lazy
  table; `keys_m1.py` in the style of `keys_m0.py`, and the one-line change in
  `default_registry`. No logic beyond `__post_init__` checks that a literal field holds one of its values
  (a `ValueError` names the field, never the value of a text field).
- [ ] **Step 4: Run, lint, commit.** Commit: `M1 P1 task 5: Record types and protocols`.

### Task 6: Corpus configuration layer

**Files:**
- Create: `src/retrellysrag/config/corpus_layer.py`, `src/retrellysrag/storage/settings.py`,
  `tests/config/test_corpus_layer.py`
- Modify: `src/retrellysrag/config/resolver.py`, `src/retrellysrag/config/codes.py`

**Interfaces:**
- Consumes: `KeyRegistry.validate`, `lookup`, `default_registry` (M0); `LoadedLayer`,
  `IgnoredKey` (M0 `userfile.py`); `make_notice` with `corpus` (M0); `CorpusStore`
  (`bump_epoch`), `ReadTxn`, `WriteTxn` (M0); `CorpusMeta` (M0 `model/records.py`).
- Produces:
  ```python
  # config/corpus_layer.py (imports nothing from storage)
  FIXED_KEYS: Mapping[str, str] = {"ingest.chunk.tokenizer": "sizing_tokenizer",
                                   "corpus_uid": "corpus_uid"}          # CFG-037, COR-003
  META_KEYS: Mapping[str, str] = {"models.assign.embed.provider": "embed_assignment",
                                  "models.assign.embed.model": "embed_assignment"}
  CORPUS_BARRED_PREFIXES: tuple[str, ...] = ("privacy.cloud_permission", "budgets.",
                                             "access.", "providers.")  # CFG-036
  def corpus_layer(rows: Iterable[tuple[str, str]], *, corpus_id: str, meta: CorpusMeta,
                   facts: Mapping[str, str] = {}, registry: KeyRegistry | None = None) -> LoadedLayer
  def check_corpus_write(key: str, value_json: str, *, registry: KeyRegistry | None = None) -> tuple[str, str]
      # (canonical key, normalized value_json) or RagError: CFG_KEY_UNKNOWN, CFG_KEY_NOT_WRITABLE,
      # CFG_VALUE_INVALID, COR_KEY_FIXED
  def affects_queries(key: str, *, registry: KeyRegistry | None = None) -> bool   # the Aq column
  def corpus_notices(layer: LoadedLayer, *, corpus_id: str) -> list[Notice]       # CFG_KEY_IGNORED, corpus named
  # config/resolver.py
  class ConfigSnapshot:
      def with_corpus(self, layer: LoadedLayer) -> ConfigSnapshot
  # storage/settings.py
  class CorpusSettings:
      def __init__(self, store: CorpusStore, *, registry: KeyRegistry | None = None) -> None
      def rows(self, txn: ReadTxn) -> list[tuple[str, str]]
      def facts(self, txn: ReadTxn) -> dict[str, str]     # corpus_meta: sizing_tokenizer, embed_assignment
      def set(self, txn: WriteTxn, key: str, value_json: str) -> None
      def unset(self, txn: WriteTxn, key: str) -> bool     # True when a row was removed
  # config/codes.py: + COR_KEY_FIXED (error, not retryable,
  #   hint "This value is fixed for the corpus's life; create a new corpus to change it",
  #   message "The setting {key} is fixed for this corpus.")
  ```
  `facts` and the `facts=` keyword are additions to the skeleton: `CorpusMeta` holds
  neither `sizing_tokenizer` nor `embed_assignment`.

**Behaviour.**

| Case (CFG-110, CFG-352) | Layer result | Notice and log |
|---|---|---|
| Valid row of a key whose layers include `corpus` | in `values`, normalized | none |
| Unknown key | in `unknown` (retained, CFG-111), not applied | `CFG_KEY_IGNORED`, reason `unknown`, `corpus` = the corpus id |
| Key outside its layers, a key in `FIXED_KEYS` or `META_KEYS`, or under a barred prefix | not applied | reason `wrong_layer` |
| `value_json` not JSON, or failing the key's validation, or breaking a cross-key rule on the effective values | not applied; a restrictive key is held | reason `invalid_value` |
| A `facts` entry whose key the registry knows | in `values` as a read-only entry (`sizing_tokenizer` as `ingest.chunk.tokenizer`; `embed_assignment` JSON's `provider` and `model` as the two `META_KEYS`) | none |
| A `facts` entry whose key the registry does not know (P1 registers neither `ingest.chunk.tokenizer` nor the embed assignment keys; P3 does) | skipped | none |

`with_corpus`: a key whose layers include `corpus` and that the corpus layer holds takes the
corpus value (a table merges per leaf over the lower effective value, CFG-012); other keys
resolve as before. A restrictive key that is invalid in the corpus layer is held: its value is
the stricter of its held value and the valid value of a lower layer. The held values of
CFG-116's table are the strictest values of their keys, so the result is the held value; for
a `bool` key, the stricter of two values is the one equal to the held value. A key already
held by the user layer (unparseable or invalid file) keeps M0's resolution (D-105) unless the
corpus layer gives a valid value, in which case the stricter rule above applies (the general
comparison of CFG-118 needs a per-key order, which P3 adds to `KeySpec` as `stricter`). Cross-key rules (CFG-103) are evaluated on the
corpus layer over the snapshot's effective values; a breaking rule ignores the corpus layer's
keys of that rule.

`CorpusSettings.set`: `check_corpus_write`, then `INSERT ... ON CONFLICT(key) DO UPDATE` of
`value_json` and `updated_at`, then, when `affects_queries(key)`,
`store.bump_epoch(txn, f"settings:{key}")` (the first flagged key keeps the reason, STO-151).
`unset` deletes the row and raises the epoch the same way when a row was deleted and the key
affects queries. Neither touches a row it was not asked about (unknown rows survive, CFG-111).
`corpus_settings` is outside the visible-table set (Task 4): only flagged writes
raise the epoch.

**Discarding a keyword rebuild** (STO-053's M1 part, STO-283, RR-7). When `set` or `unset`
changes the effective stored value of the switch key `tiers.switches."index.lexical"` (a new
value, or a row removed), the same transaction also runs `DELETE FROM corpus_meta WHERE key =
'keyword_rebuild'` and `DROP TABLE IF EXISTS` of `chunk_fts_new` and `chunk_trgm_new`. Any
process may do it: it is part of the settings write STO-053 lets any process make, so it
needs no lease and no fence. The three statements are inline in `storage/settings.py` (Task 16's
module is not imported, so Task 6 does not wait for it); they write no visible table and raise
no epoch of their own. Task 21's job, finding its row gone, starts over. P1 does not register
the switch key (P3 does), so the test declares it as a test-only key.

**Error boundary (CFG-352):**

| Error | Class | Behaviour |
|---|---|---|
| A row fails validation or names an unknown key | ignore with a notice | the layer below applies; a restrictive key is held |
| The database read in `rows` or `facts` fails | fail (that corpus's operation) | the error propagates with the storage code the store gives it; nothing is swallowed; other corpora's layers are built from their own reads |
| A write refused by `check_corpus_write` | fail (the write) | `RagError` with the codes above; nothing written, no epoch raise |

- [ ] **Step 1: Write the failing tests** in `tests/config/test_corpus_layer.py`. Test-only
  keys are declared in the test file (as `tests/support/test_keys.py` does in M0): a corpus
  key with `Aq` y, one with `Aq` n, a table key, a user-only key, a restrictive `bool` key
  allowing the corpus layer, keys named `ingest.chunk.tokenizer` (class F) and
  `models.assign.embed.provider` and `.model`, and a pair under a cross-key rule.
  - `test_corpus_layer_applies_only_to_named_corpus__CFG_003`: corpora A and B hold
    different values of the corpus key; `snap.with_corpus(layer_A).get(k)` is A's value,
    `with_corpus(layer_B)` B's, the snapshot without a corpus gives the user value; a
    user-only key set in A's rows is ignored (`wrong_layer`) and resolves to the user value in
    both; a table key set to one leaf in A merges with the user layer's other leaves.
  - `test_corpus_layer_read_in_query_snapshot__CFG_003__CFG_006`: inside one `store.read()`
    transaction, `CorpusSettings.rows(txn)` read before and after another store commits a
    `set` return the same rows; the next read transaction sees the change.
  - `test_corpus_settings_rows_are_the_layer__CFG_035`: the table has `key`, `value_json`,
    `updated_at`; `set` stores the canonical key (a quoted switch key round-trips) and the JSON
    form of the value; no row means `source(key)` is not `corpus`; `unset` returns the key to
    the layer below.
  - `test_corpus_layer_holds_no_machine_or_security_data__CFG_036`: `set` of a key under each
    barred prefix raises `CFG_KEY_NOT_WRITABLE` even when a test key there allows the corpus
    layer, and writes nothing; such a row planted with SQL is ignored as `wrong_layer`;
    `copy_consistent` of the corpus keeps every `corpus_settings` row in the copy.
  - `test_fixed_and_meta_facts_read_only__CFG_037`: `set("ingest.chunk.tokenizer", ...)` and
    `set("corpus_uid", ...)` raise `COR_KEY_FIXED` (not retryable); `set` of each embed
    assignment key raises `CFG_KEY_NOT_WRITABLE` with `detail.owner` `model_assign`; nothing
    is written; with `facts` holding `sizing_tokenizer` and `embed_assignment`, the layer's
    values show them under the three keys and `source` is `corpus`; a planted
    `corpus_settings` row of those keys is ignored as `wrong_layer`; `COR_KEY_FIXED` is in the
    catalogue.
  - `test_settings_write_raises_epoch_for_affecting_keys__CFG_038`: `set` of the `Aq` y key
    raises the epoch by one with `last_reason` `settings:<key>` in the same transaction (a
    failure injected after `set` and before commit leaves neither row nor epoch); `set` of the
    `Aq` n key leaves the epoch; `unset` of the `Aq` y key raises it; two `set`s in one
    transaction raise it once with the first flagged key; the write needs no lease;
    `affects_queries` equals the registry's `aq` for each test key. With the default
    registry (Task 5's M1 keys), `set("ingest.history.searchable", "true")` raises the epoch
    with `settings:ingest.history.searchable`, and `set("ingest.history.retention_days",
    "30")` commits with no raise, because `corpus_settings` is outside the visible set (Task
    4).
  - `test_bad_corpus_rows_ignored_with_corpus_named__CFG_352`: rows with an unknown key, a
    value of the wrong type, text that is not JSON and a key outside its layers each give an
    `IgnoredKey` with the reasons of the table; `corpus_notices` gives one `CFG_KEY_IGNORED`
    per row with `corpus` set to the corpus id and no value in the message; the effective
    value is the user value; the unknown row is still in the table after a `set` of another
    key; an invalid row of the restrictive key makes it held (`held(key)` true) with its held
    value although the user layer holds a valid looser value; each ignored key logs at
    warning with key, layer, reason and corpus id and no value.
  - `test_corpus_layer_read_failure_fails_that_corpus_only__CFG_352`: with A's read
    transaction patched so its `query` raises `sqlite3.DatabaseError("database disk image is
    malformed")`, `CorpusSettings.rows` raises (it does not return an empty layer); building
    B's layer in the same test succeeds.
  - `test_cross_key_rule_on_corpus_over_user__CFG_352`: a corpus row that breaks the pair's
    rule against the user layer's value is ignored as `invalid_value` and the user values
    apply.
  - `test_lexical_switch_write_discards_keyword_rebuild__STO_053`: with a `keyword_rebuild`
    row and `chunk_fts_new` and `chunk_trgm_new` planted by raw SQL, a `set` of the test-only
    key `tiers.switches."index.lexical"` to a new value, made by a store that holds no lease,
    deletes the row and drops both tables in its own transaction (a failure injected after
    `set` and before commit leaves all three); a `set` of the same value, or of another key,
    leaves them; an `unset` of the switch row discards them too.
- [ ] **Step 2: Run them and see them fail.** Expected: `ModuleNotFoundError` for
  `retrellysrag.config.corpus_layer` and `retrellysrag.storage.settings`; on M0's resolver
  (scratch worktree) `AttributeError: 'ConfigSnapshot' object has no attribute
  'with_corpus'`.
- [ ] **Step 3: Implement.** As the behaviour tables. `corpus_layer` mirrors
  `parse_user_bytes`'s loop with `layer="corpus"`, adding the JSON decode of each
  `value_json` and the barred, fixed and meta checks before the registry's. `with_corpus`
  returns a new `ConfigSnapshot` sharing the registry, user layer and kept snapshot, with the
  corpus layer and its invalid set; `_resolve` consults it between user and project. Logging:
  CFG-354 (no value, no path). `COR_KEY_FIXED` goes in `config/codes.py` (its prefix check
  passes; spec 07 owns the code, which has no codes module yet).
- [ ] **Step 4: Run, lint, commit.** Also run `tests/config` and `tests/storage/test_copy.py`.
  Commit: `M1 P1 task 6: Corpus configuration layer`.

### Task 7: Reopen after a crash on Windows

**Files:**
- Change: `src/retrellysrag/storage/sqlite.py`, `src/retrellysrag/storage/jobs.py`
  (`requeue_after_open_failure` only), `tests/support/procs.py` (helpers only)
- Create: `tests/storage/test_reopen_after_crash.py`

**Interfaces:**
- Consumes: `tests.support.maint_writer` (M0: writes one row and raises the epoch per
  transaction until standard input closes), `tests.support.procs.run_py`, `stop`.
- Produces, in `storage/sqlite.py`:
  ```python
  REOPEN_BUDGET_S = 5.0                    # STO-341 [CAL]
  REOPEN_DELAY_RANGE_S = (0.05, 0.2)       # STO-341 [CAL]
  _monotonic = time.monotonic              # seam, as `_sleep`
  def is_reopen_retryable(exc: BaseException) -> bool
  ```
  `connect` and `inspect_database` open through one private helper that retries the open
  (`private_file` for a write connection, `sqlite3.connect`, and the settings of
  `_apply_settings`, whose `journal_mode = WAL` is the first statement that touches the
  `-wal` and `-shm` files). `inspect_database` is the first open of a database on every
  write-open path (`Migrator.open_for_write` calls it before `connect`), so both must retry.
- Produces, in `storage/jobs.py` (STO-341, STO-166; RR-11):
  ```python
  class SqliteJobQueue:
      def requeue_after_open_failure(self, lease: LeaseToken, job_id: str, *, message: str,
                                     subject_kind: str | None = None, subject: str | None = None) -> JobState
      # one fenced write (STO-197): crash_resumes + 1 and state `queued`; or, when crash_resumes
      # reaches data.worker.max_crash_resumes, state `failed` with error_code STO_DB_BUSY and
      # `message` (STO-168); in the same transaction, a dead letter (step `open`, code
      # STO_DB_BUSY) when subject_kind is `document`, `work_item` or `artifact` (STO-167).
      # Returns the new state. Task 10's worker calls it.
  ```
- Produces, in `tests/support/procs.py`: `wait_for(predicate: Callable[[], bool], *, timeout:
  float, what: str, interval: float = 0.1) -> None` (raises `AssertionError` naming `what`
  on timeout). Later tasks (8, 11, 12, 23) use it in place of bare sleeps.

**Error boundary.** Retry: a `sqlite3.Error` whose base result code is `SQLITE_IOERR` (10)
or whose message says `disk i/o error`; on Windows also `SQLITE_CANTOPEN` (14) and an
`OSError` whose `winerror` is 32 (sharing violation) or 33 (lock violation). Each retry waits
a random delay in 50 to 200 ms; the next attempt is not started when it would end after 5 s
from the first attempt; then the last error is raised as `STO_DB_BUSY` (retryable; the
original error chained as `__cause__`), whose message names the I/O error (its SQLite error
name or `winerror`, never a path) and says to run `doctor` if it persists, with `detail =
{"reason": "open_failed"}` so the worker can tell it from an ordinary busy (STO-341 as
reviewed, RR-11). For a running job each such failure is a failed attempt: Task 10's worker
counts it in `crash_resumes` through `requeue_after_open_failure` at its next successful open,
so a persistent error ends the job `failed` instead of retrying it forever (STO-166's M1 part). Not retried: busy (it has its own
timeout and the retries of STO-055), corruption, not-a-database, disk full, a missing file
on a read open, and `SQLITE_CANTOPEN` on POSIX (a missing directory there is not transient).
A success after one or more retries logs one info line with the database kind and the retry
count (no path, STO-289); giving up logs one warning with the kind and the count.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_reopen_after_crash.py`.
  Unit tests patch `sqlite3.connect` as the `storage.sqlite` module sees it, and the
  `_sleep` and `_monotonic` seams (a fake clock that advances by each sleep), so they wait
  for nothing.
  - `test_open_retries_a_disk_io_error__STO_341`: a connect that fails three times with an
    `sqlite3.OperationalError` carrying `sqlite_errorcode = 10 | (7 << 8)`
    (`SQLITE_IOERR_FSTAT`), then succeeds, returns a connection with `journal_mode = wal`;
    three sleeps happened, each in [0.05, 0.2]. The same with the message `disk I/O error`
    and no code.
  - `test_open_gives_up_after_the_budget__STO_341`: a connect that always fails with a disk
    I/O error raises `RagError` with code `STO_DB_BUSY` and `retryable` true, whose
    `__cause__` is the disk I/O error, whose message names the I/O error and `doctor` and holds
    no path, and whose `detail.reason` is `open_failed`; the fake clock shows the total of the
    sleeps at most 5.0 s and above 4.8 s; one warning log line names the kind and the count and
    no path. The same for a Windows sharing error (branch by platform).
  - `test_open_failure_requeue_counts_crash_resumes__STO_341__STO_166`: a `running` job with
    `crash_resumes` 0 and a document subject: `requeue_after_open_failure` makes it `queued`
    with `crash_resumes` 1 and records a dead letter with step `open` and code `STO_DB_BUSY`;
    with `data.worker.max_crash_resumes = 3` and `crash_resumes` 2, the next call makes it
    `failed` with `error_code = STO_DB_BUSY` and the given message; a call with a token of an
    older generation changes no row and raises `LeaseLost`; a job with no subject writes no
    dead letter.
  - `test_retry_covers_the_first_settings_statement__STO_341`: a connection whose
    `PRAGMA journal_mode = WAL` raises a disk I/O error once is closed, reopened, and the
    second connection is returned (the failed one is closed: a spy on `close`).
  - `test_inspect_database_retries_too__STO_341`: the same failure pattern on
    `inspect_database` of an existing corpus database returns its `DbState`.
  - `test_other_errors_are_not_retried__STO_341`: corruption (`file is not a database`),
    disk full (`SQLITE_FULL`) and busy each raise at the first attempt with no sleep, with
    `STO_DB_CORRUPT`, `STO_DISK_FULL` and `STO_DB_BUSY` as today; `SQLITE_CANTOPEN` raises at
    once on POSIX and is retried on Windows (branch by `sys.platform`, never skip).
  - `test_sharing_violation_is_retried_on_windows__STO_341`: on Windows a `PermissionError`
    with `winerror = 32` from `private_file` (patched) twice, then success: two sleeps and a
    connection. On POSIX a `PermissionError` (`EACCES`) is raised at once: there is no
    sharing error there, and a permission error is not transient.
  - `test_open_right_after_killing_a_writer__STO_341` (marked `slow`): five rounds. Each
    round starts `maint_writer` on a corpus of the `data_home` fixture, waits with
    `wait_for` (timeout 60 s) until the epoch read through a separate read-only connection
    has risen by at least 20, kills the writer's whole process tree (`stop`, which kills the
    venv launcher's child interpreter on Windows), and at once opens the corpus with
    `SqliteCorpusStore.open(record, "write", cfg)`. The open succeeds within 5 s plus a 3 s
    margin, and a write transaction that raises the epoch then commits. `caplog` gives the
    retry count of each round, recorded with `record_property` so the CI log shows how often
    Windows needed a retry. The process is stopped in `finally`. On POSIX the same code
    runs; the open normally succeeds at once.
- [ ] **Step 2: Run** the tests; the unit tests fail on the M0 code (no retry: the first
  disk I/O error is raised). Show that in a scratch worktree at `HEAD`. The kill test passes
  on POSIX before and after; on Windows it is the test spec 02 open point 10 (c) asks for,
  and its red run is the M0 CI history the testing rules record.
- [ ] **Step 3: Implement** `_open_with_retry(open_once: Callable[[], T], kind: DbKind) ->
  T` and use it in `connect` (around `private_file`, `sqlite3.connect` and
  `_apply_settings`, closing a half-opened connection before the next attempt) and in
  `inspect_database`. `is_reopen_retryable` reads `sqlite_errorcode & 0xFF` first and the
  message second, and `winerror` only on Windows. When the budget is spent, raise
  `storage_error("STO_DB_BUSY", ...)` from the last error with the message and detail above.
  Add `requeue_after_open_failure` to `jobs.py` (one fenced write through M0's fence check) and
  `wait_for` to `procs.py`.
- [ ] **Step 4: Run** `uv run pytest tests/storage -q` and `uv run --isolated --python 3.12
  pytest tests/storage -q` (both print their exit status), ruff. Commit: `M1 P1 task 7:
  Reopen after a crash on Windows`.

### Task 8: Lease after a takeover from a stalled holder, and the OS-lock retry

**Files:**
- Change: `src/retrellysrag/storage/lease.py`
- Create: `tests/storage/test_lease_released_at.py`, `tests/storage/test_lease_os_lock_retry.py`

**Interfaces:**
- Consumes: `worker_leases.released_at` (Task 4's registry migration `0002_m1.sql`);
  `tests.support.lease_holder` and `tests.support.procs` (`suspend_tree`, `resume_tree`,
  `stop`, `wait_for` from Task 7).
- Produces, in `storage/lease.py` (choice 2):
  ```python
  class WorkerLease:
      on_os_lock: list[Callable[[LeaseToken], None]]   # beside on_acquire; Task 21 adds the vector-file checks
  REGISTRY_VERSION_NEEDED = 2                           # `released_at` (SR-11; Task 4's require_version)
  def os_lock_held(token: LeaseToken) -> bool
      # this process holds the lease of `token` and `worker.lock`, and holds_os_lock = 1 is committed
  def os_lock_checks_due(token: LeaseToken) -> bool
      # the per-corpus flag of STO-111: set by the heartbeat thread when it gets the lock,
      # cleared once the on_os_lock list has returned on the runner thread
  def run_due_os_lock_hooks(token: LeaseToken) -> bool
      # called on the runner thread (RR-4): when the flag is set, runs the on_os_lock list in
      # order on the calling thread, then clears the flag; returns file_writes_allowed(token).
      # Task 21's worker calls it before each claim and after each checkpoint; Task 18's write
      # guard calls it before the first vector-file write
  def file_writes_allowed(token: LeaseToken) -> bool
      # os_lock_held(token), and every on_os_lock hook has returned without error since the lock was taken
  before_lock_release: list[Callable[[LeaseToken], AbstractContextManager[None]]]
      # process-wide; each entry is entered before worker.lock is freed and exited after (Task 18 registers one)
  ```
  The two module functions take only a token, as the verifier of `set_lease_verifier` does,
  so Task 18's file-write guard calls them without a `WorkerLease`. `before_lock_release` is
  module-level for the same reason: Task 18's `storage/vecfile.py` appends its hook once at
  import, and a process that never imported `vecfile` writes no vector file. `WorkerLease` installs
  the functions' backing (a process-wide map from `(corpus_uid, holder_id, generation)` to
  the hold's flags, under a lock) beside the verifier. A token this process does not hold,
  or holds lost, gives False for both.
- Behaviour changes for STO-342:
  - Release (`_release_row`) also sets `released_at` to the UTC wall-clock time
    (`to_utc_text(_wall_now())`), in the same `UPDATE` and under the same `WHERE` (a release
    that matches no row writes nothing).
  - `_SELECT_ROW` and `_Row` gain `released_at`.
  - Step 4 (`_take`, lock not taken): a row whose `holder_id` is null and whose
    `released_at` is older than `lapse_s` goes to step 5; a null `holder_id` with
    `released_at` null or not older than `lapse_s` returns `held_elsewhere` as in M0 (it may
    be a process that has just taken the lock and not yet written the row).
  - Step 5 (`_take_lapsed`): inside its `BEGIN IMMEDIATE` the row counts as lapsed when its
    holder's heartbeat is older than `lapse_s` (M0) or when `holder_id` is null and
    `released_at` is older than `lapse_s` (re-read in that transaction). Otherwise
    `held_elsewhere`. The write is M0's: this `holder_id`, `g` from step 3's rule,
    `holds_os_lock = 0`. The takeover log line says the generation taken over from.
  - Step 3 is unchanged: it does not clear `released_at`, which is read only while
    `holder_id` is null.
- Behaviour changes for choice 2 (the OS-lock retry):
  - A holder that holds `worker.lock` from step 3 runs `on_acquire` and then `on_os_lock` at
    step 6, on the thread that called `try_acquire`. An `on_acquire` hook that raises gives
    the lease back and re-raises (M0's rule). An `on_os_lock` hook that raises keeps the
    lease: it is logged, `file_writes_allowed` stays false, the due flag stays set, and the
    list runs again on the runner thread at its next `run_due_os_lock_hooks` call, as after a
    heartbeat-time take; only `LeaseLost` and
    `STO_DB_CORRUPT` propagate (give the lease up; halt). A vector-file check must never stop
    the corpus's other jobs. `os_lock_held` and
    `file_writes_allowed` are then true.
  - A holder without the lock (step 5, either path) runs only `on_acquire` at step 6; both
    functions give False. At each heartbeat, after a successful beat, the heartbeat thread
    tries `worker.lock` without waiting, under the lease's mutex taken without waiting (a
    beat that finds the mutex busy skips the try; M0's `_mark_lost` rule: the heartbeat
    thread never waits for the mutex). It first checks `lock.held`: a lock this process
    already holds through another object is never taken over (`OsLock.try_acquire` would
    return True for it; R-30). On success it sets `holds_os_lock = 1` in one registry
    `BEGIN IMMEDIATE` conditional `UPDATE worker_leases SET holds_os_lock = 1 WHERE
    corpus_uid = ? AND holder_id = ? AND generation = ?` (the registry's fence: it changes
    nothing once the lease was taken, SR-8). Zero rows: `LeaseLost` (STO-195); the lock just
    taken is freed through the release path below (the `before_lock_release` hooks first) and
    `_mark_lost` runs. One row: the hold records the lock (so Release frees it),
    `os_lock_held` becomes true, `os lock taken` is logged at info, and the heartbeat thread
    sets the per-corpus due flag (`os_lock_checks_due`) and does nothing more; it keeps its
    interval throughout and never runs a file check (STO-111 as reviewed, RR-4).
  - **The runner runs the checks** (RR-4). `run_due_os_lock_hooks(token)`, called on the
    runner thread (Task 21's worker: before each claim and after each checkpoint; Task 18's
    write guard: before its first vector-file write), runs the `on_os_lock` list on the
    calling thread when the flag is set, then clears it. When every hook returns,
    `file_writes_allowed` becomes true. A hook that raises is logged at warning with its name
    and the corpus; the rest of the list is not run, `file_writes_allowed` stays false, the flag
    stays set, and the whole list runs again at the next call. The lease is kept meanwhile (the
    delta serves). `LeaseLost` and `STO_DB_CORRUPT` propagate to the runner (give the lease up;
    halt). No hook thread exists, so Release and `_drop` never join one.
  - **The lock is never freed in the middle of a file mutation (STO-343, SR-23).** Every path
    that frees `worker.lock` (`release`, `_drop` from any thread, the heartbeat thread
    included, the give-up of a lost lease, and the give-up after `STO_DB_CORRUPT` of STO-288,
    which the M0 worker's `_halt` reaches through `release` or `_drop`) goes through one
    private `_free_lock` and first marks the hold lost or released in the predicates' map, so
    `os_lock_held(token)` is false from then on; then enters every `before_lock_release` hook
    for the token (an `ExitStack`), frees `worker.lock`, and exits the hooks. Task 18's hook
    takes the per-corpus file-write lock, so a free waits at most for the one mutation step a
    writer is in (Task 18 holds it per step, never across a whole rebuild); a writer that
    enters the write lock after the mark re-checks `os_lock_held`, finds it false and writes
    nothing. The map's own lock is not held while a hook waits, so a writer's re-check never
    deadlocks with a free. This is the one wait the heartbeat thread makes, bounded by one
    mutation step, and it happens only once the lease is already lost. A hook that raises on
    entry or exit is logged at warning with its name and the corpus, and the lock is freed
    anyway.
  - The in-process mutex rule stays: `OsLock` is not reentrant and does not exclude two
    threads of one process (R-30); `WorkerLease` keeps its own mutex, and one `WorkerLease`
    per process is a rule (docstring).

**Error boundary.** Step 4 with a released row whose `released_at` is not yet older than
`lapse_s`: `held_elsewhere`, retried at the next election poll (no wait inside
`try_acquire`). Step 5's re-check failing: `held_elsewhere`. A registry or corpus read error
in step 5: nothing written to the registry, the error raised (M0). Heartbeat-time lock try:
lock not free, retry at the next heartbeat; the flag write busy or failing (`STO_DB_BUSY`,
`STO_REGISTRY_READONLY`, `sqlite3.Error`): the lock is released again, so the row and the
lock agree, and the try repeats at the next heartbeat; zero rows: lease lost (STO-195). An `on_os_lock` hook that raises after a
heartbeat-time take: logged, the list retried at the runner's next `run_due_os_lock_hooks`
call, `file_writes_allowed` false (no file written) meanwhile. A `before_lock_release` hook
that raises: logged at warning; the lock is still freed. Every lease operation first calls
`registry.require_version(REGISTRY_VERSION_NEEDED)` (SR-11).

- [ ] **Step 1: Write the failing tests.** A local fixture builds the M0 lease test
  environment (registry with `heartbeat_s = 1`, `lapse_s = 3`, `election_poll_s = 2`
  written to the data home's `config.toml`; children are `tests.support.lease_holder`; every
  child's tree is resumed and stopped in the fixture's `finally`). Timing assertions use
  `wait_for` and margins of seconds, never a bare sleep as the assertion. In
  `tests/storage/test_lease_released_at.py`:
  - `test_release_writes_released_at__STO_342`: acquire then release in this process: the
    row has `holder_id` null and `released_at` within 2 s of the test's UTC clock, in the
    timestamp format of master section 5; a release of a token whose row was taken by
    another holder leaves `released_at` as it was.
  - `test_takeover_after_clean_exit_of_a_stalled_holders_successor__STO_342`: child A
    acquires (generation 1, holds `worker.lock`) and its tree is suspended; child B acquires
    by step 5 (`acquire_wait 25`: generation 2, `holds_os_lock = 0`) and releases; C (this
    process) gets `held_elsewhere` at once and the row is unchanged; C then calls
    `try_acquire` every 0.2 s until acquired (timeout 20 s): it acquires with generation 3,
    `holds_os_lock = 0`, `file_writes_allowed(token)` False, the fence reads 3, and the time from B's
    `released_at` to C's acquisition is at least `lapse_s` minus 0.5 s (timestamp
    granularity) and under 15 s. A is resumed: its `write` answers `LeaseLost` and
    `wait_until("lost?", ...)` shows it gave the lock up. C stays holder until it releases.
  - `test_step_5_rechecks_a_released_row__STO_342`: as above up to B's release and the
    lapse. C's `_corpus_values` (read before the step-5 transaction) is wrapped so that on
    its first call child D runs `acquire` and wins step 5 (generation 3). C's step 5 then
    re-reads the row inside its transaction, finds D with a fresh heartbeat and returns
    `held_elsewhere`; the row names D with generation 3, and no generation was issued twice.
  - `test_released_row_without_released_at_stays_held__STO_342`: A holds `worker.lock`
    (suspended); the test sets the row's `holder_id` and `released_at` to null (a process
    that took the lock and has not written yet, or a row released before the migration).
    C's `try_acquire`, polled every 0.2 s for `2 * lapse_s`, returns `held_elsewhere` every
    time, and the row is unchanged.
  - `test_released_row_newer_than_lapse_is_not_taken__STO_342`: as the takeover test, but
    the test sets `released_at` to now on each poll for `2 * lapse_s`: C never acquires.
  In `tests/storage/test_lease_os_lock_retry.py` (C is a `WorkerLease` in this process with a
  stand-in `on_os_lock` hook that counts its calls and records the thread it ran on; a
  stand-in runner thread of the test calls `run_due_os_lock_hooks(token)` every 0.2 s, as
  Task 21's worker does at its unit boundaries):
  - `test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343`: A
    acquires and is suspended; C takes over by step 5; for three heartbeats `holds_os_lock`
    stays 0, the hook has not run, `os_lock_checks_due(token)` is False, and
    `os_lock_held(token)` and `file_writes_allowed(token)` are False. A's whole tree is killed
    (`stop`); `wait_for` (timeout 15 s) sees `holds_os_lock = 1`, then the due flag, then the
    hook's call; the hook ran once, on the stand-in runner thread (never the heartbeat
    thread); the flag is then cleared and both functions are True. Ten more heartbeats run
    it no more. A `lock_proc` child cannot take the lock. After C's release the lock is free,
    the row's `holds_os_lock` is 0 and both functions give False.
  - `test_released_row_takeover_also_retries_the_lock__STO_342__STO_343`: the STO-342 path
    (A stalled, B's clean exit, C acquires after the lapse), then A is resumed and gives the
    lock up (STO-195): C's heartbeats take it, set the flag, and the hook runs once on the
    runner thread.
  - `test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111` (SR-8, STO-111's
    test sentence): C holds by step 5; the heartbeat's lock try is made to succeed only after
    the test has moved the row to holder D with a higher generation (a seam between the lock
    take and the flag write); the conditional `UPDATE` changes no row, D's row keeps
    `holds_os_lock` as D wrote it, C's lease is lost, `worker.lock` is freed (a `lock_proc`
    child takes it, `wait_for` 15 s) after the `before_lock_release` stand-in was entered, and
    the due flag was never set.
  - `test_heartbeat_thread_runs_no_file_check__STO_111` (RR-4): after a heartbeat-time take,
    with no runner call, the hook does not run for `3 * heartbeat_s` while the flag stays set
    and `file_writes_allowed` stays False; the first `run_due_os_lock_hooks` call runs it on
    the calling thread and returns True.
  - `test_holder_with_the_lock_runs_os_lock_hooks_once_at_acquire__STO_343`: a step-3
    acquire runs the `on_acquire` stand-in, then the `on_os_lock` stand-in, each once, in that
    order, on the calling thread, before `try_acquire` returns; both functions are True; ten
    heartbeats later the hook has still run once.
  - `test_hooks_never_run_while_another_process_holds_the_lock__STO_343`: A holds the lock
    and is suspended; C holds the lease by step 5 for `3 * lapse_s` (C's heartbeat keeps it
    fresh): the hook never runs, `holds_os_lock` stays 0, both functions stay False.
  - `test_file_write_functions_follow_the_hook_outcome__STO_343`: after a heartbeat-time take,
    the hook raises on its first run: one warning names the hook, `os_lock_held` is True,
    `file_writes_allowed` is False, the due flag is still set, and C still holds the lease;
    the next runner call runs the list again, it returns, and `file_writes_allowed` becomes
    True. A raising `on_os_lock` hook at a step-3 acquire keeps the lease (row and lock held),
    leaves `file_writes_allowed` False and the flag set, and is retried at the next runner
    call; one raising `LeaseLost` gives the lease up. A hook, run by the runner after a
    heartbeat-time take, whose fenced write is refused (the test raises the corpus fence
    first) raises `LeaseLost` to the runner, which gives the lease up: `lock_for` `held`
    becomes False, and a `lock_proc` child then takes `worker.lock` (`wait_for`, 15 s). Both
    functions give False for a token of another holder, of an older generation, and of a
    lease found lost.
  - `test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343`: a hook that blocks on an event
    for `2 * lapse_s`, run by the stand-in runner after a heartbeat-time take: the row's
    `heartbeat_at` keeps advancing each interval meanwhile and the lease is not lost; the
    event is set and the hook returns; `file_writes_allowed` then becomes True.
  - `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342`: C holds by step 5;
    the test moves the row to another holder and generation (as a successor would) and then
    kills A's tree; C's next heartbeat finds the beat or the flag write matching no row: C's
    lease is lost, the lock it may have taken is released (this process's `lock_for` `held`
    is False, a `lock_proc` child can take it), no hook ran, and the row is unchanged by C.
  - `test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343`: C holds the lease
    and `worker.lock` (step 3); a stand-in `before_lock_release` hook records the order of its
    entry and exit and, on entry, blocks on an event. (1) The test moves the row to another
    holder; C's heartbeat finds zero rows and runs `_drop`: `os_lock_held(token)` is False at
    once, the hook has been entered, and a `lock_proc` child polled every 0.2 s for `3 *
    heartbeat_s` never takes `worker.lock`; the event is set, the hook exits, and `wait_for`
    (timeout 15 s) sees the child take the lock. (2) The same with `release()` called by the
    test thread. (3) A hook that raises on entry: one warning names it and the lock is freed
    (the child takes it). (4) SR-23: the give-up after `STO_DB_CORRUPT` (the M0 worker's
    `_halt`, driven by a test kind that raises it) and the give-up of a lost lease found by a
    fenced write both enter the hook before `worker.lock` is freed (the recorded order: mark,
    hook entered, lock freed, hook exited). The hook is removed from the list in `finally`.
- [ ] **Step 2: Run** them; on the M0 lease (in a scratch worktree at `HEAD`, with the M1
  registry migration applied by Task 4's commit) the released-at tests fail (`released_at`
  stays null; C never acquires while A is suspended) and the OS-lock tests fail
  (`on_os_lock`, `os_lock_held`, `file_writes_allowed` and `before_lock_release` are missing;
  M0 never retries the lock, and M0's `_drop` frees the lock at once).
- [ ] **Step 3: Implement** as in Interfaces. The age test of `released_at` uses `_age` and
  the wall clock of STO-198, so a laptop sleep counts as it does for heartbeats. `_Held`
  gains `has_lock`, `files_ok` and `checks_due`; Release frees the lock when `has_lock`, in
  the order mark, hooks entered, lock freed, hooks exited, through one private `_free_lock`
  that every freeing path shares (SR-23).
- [ ] **Step 4: Run** `tests/storage/test_lease.py` and both new files on Python 3.13 and
  3.12 (the M0 lease tests must stay green: `test_generation_never_repeats__STO_196` runs the
  same A, B, C sequence with A resumed first), ruff. Commit: `M1 P1 task 8: Lease after a
  takeover from a stalled holder, and the OS-lock retry`.

### Task 9: A relative data-home path

**Files:**
- Change: `src/retrellysrag/config/process.py`, `plugin/bin/_data_home.py`
- Create: `tests/config/test_relative_data_home.py`

**Interfaces:**
- Consumes: `make_notice` with `CFG_ENV_INVALID` (`variable`) and `CFG_KEY_IGNORED` (`key`,
  `layer`, `reason`), both in `config/codes.py` (M0).
- Produces:
  ```python
  # config/process.py
  def resolve_process_settings(args, env, *, role, platform=None, home=None,
                               cwd: Path | None = None) -> ProcessSettings   # cwd: Path.cwd() by default
  def expand_home(value: str, home: Path) -> str        # STO-344: "~" and "~/..." (and "~\\..." on Windows)
  ```
  Rules (STO-344, CFG-053 relative clause):
  - Every source first expands a leading `~` (the value `~`, or `~` followed by a path
    separator of the running system) to `home` (the user's home; the parameter in tests).
    `~user/...` is not expanded and is then a relative path.
  - Absoluteness is that of the running system: `Path(value).is_absolute()`. On Windows a
    rooted path without a drive (`\dir`) is relative. The `platform` parameter does not
    change it (it picks the default location only); the XDG rule of `default_data_home`
    keeps its `PurePosixPath` test.
  - A relative `--data-home` is joined to `cwd` and normalised lexically
    (`os.path.normpath`, no symlink resolution), once, in this call; the returned
    `ProcessSettings.data_home` is that absolute path for the life of the process.
  - A relative `RETRELLYSRAG_HOME` is ignored with `CFG_ENV_INVALID` naming the variable,
    never the value, and the redirect, then the default, apply.
  - A relative `data.home` redirect is ignored with `CFG_KEY_IGNORED`, `key = data.home`,
    `layer = user`, `reason = invalid_value`, and the default applies (`data_home_source =
    "default"`).
  - `plugin/bin/_data_home.py` applies the same rules, standard library only:
    `data_home(hook: bool = False)`. Without `--hook` (the launcher) it reads
    `RETRELLYSRAG_HOME`; with `--hook` it reads `CLAUDE_PLUGIN_OPTION_DATA_HOME` instead and
    no `RETRELLYSRAG_*` variable (CFG-056's order: option, redirect, default). An ignored
    source writes one line to standard error, `CFG_ENV_INVALID <variable>` or
    `CFG_KEY_IGNORED data.home invalid_value`, never the value; standard output still
    carries only the path. `~` uses `Path.home()`, as `resolve_process_settings` does by
    default. A relative path never reaches either output.
  - `retrellys setup --data-home` (PLG-051) is P6; it will call `expand_home` and the same
    join.

- [ ] **Step 1: Write the failing tests** in `tests/config/test_relative_data_home.py`.
  Absolute paths are built from `tmp_path` (never a literal `/x`, which Windows reads as
  relative); relative values are literals such as `rel/home`; the fake home is
  `tmp_path / "user home é"`; TOML paths are literal strings.
  - `test_relative_argument_resolved_once_at_start__STO_344`: `monkeypatch.chdir(first)`;
    `resolve_process_settings({"data_home": "rel/home"}, {}, role="cli", home=fake)` gives
    `first / "rel" / "home"`, source `argument`; then `monkeypatch.chdir(second)`; the
    settings still hold the first path, and a `SqliteRegistry` built from them creates
    `registry.db` under `first/rel/home` and nothing under `second`. The same with `cwd=`
    passed explicitly and `rel/../home` normalised to `first/home`.
  - `test_tilde_expanded_in_every_source__STO_344`: `~/dh` as the argument, as
    `RETRELLYSRAG_HOME`, and as the redirect each give `fake / "dh"`; `~` alone gives
    `fake`; on Windows `~\dh` gives the same, on POSIX `~\dh` is a relative name (branch by
    platform, never skip); `~other/dh` as the variable is ignored with `CFG_ENV_INVALID`.
  - `test_relative_variable_ignored_with_notice__STO_344`: `RETRELLYSRAG_HOME` =
    `relative-home-value-x` with an absolute redirect gives the redirect, source
    `redirect`, and one `CFG_ENV_INVALID` notice whose message names `RETRELLYSRAG_HOME`
    and does not contain the value; without a redirect the default applies.
  - `test_relative_redirect_ignored_with_notice__STO_344__CFG_053`: a redirect `rel/dir`
    gives the default home, source `default`, and one `CFG_KEY_IGNORED` notice with
    `data.home`, layer `user` and reason `invalid_value`, without the value; a relative
    variable and a relative redirect together give the default and both notices.
  - `test_rooted_windows_path_without_drive_is_relative__STO_344`: on Windows a variable
    `\rooted\dir` is ignored with `CFG_ENV_INVALID`; on POSIX the variable `rooted/dir` is
    ignored the same way and `str(tmp_path / "abs")` is used.
  - `test_launcher_helper_applies_the_relative_rules__STO_344`: `_data_home.py` run with
    `sys.executable -I` (`subprocess.run`, timeout 60 s) and an environment holding only the
    fake home (`HOME`, `USERPROFILE`), `LOCALAPPDATA` or `XDG_DATA_HOME` under `tmp_path`,
    and the case's variables: a relative `RETRELLYSRAG_HOME` prints the redirect or default
    and writes `CFG_ENV_INVALID RETRELLYSRAG_HOME` to standard error without the value;
    `~/dh` prints `<fake home>/dh`; a relative redirect prints the default and writes
    `CFG_KEY_IGNORED data.home invalid_value`.
  - `test_hook_reads_the_plugin_option_and_ignores_a_relative_one__STO_344`: with
    `--hook`: an absolute `CLAUDE_PLUGIN_OPTION_DATA_HOME` is printed; a relative one is
    ignored with `CFG_ENV_INVALID CLAUDE_PLUGIN_OPTION_DATA_HOME` and the redirect or the
    default is printed; `RETRELLYSRAG_HOME` set to an absolute path is never printed in hook
    mode; an empty option is unset.
  - `test_helper_and_process_settings_agree__STO_344`: for each case of the two tests above
    (launcher mode), the helper's printed path equals `resolve_process_settings(..., role=
    "cli", home=<fake home>)`'s `data_home` with the same environment.
- [ ] **Step 2: Run** them; on the M0 code (scratch worktree at `HEAD`) a relative argument
  stays relative, `~` is not expanded and relative sources are used, so every test fails.
- [ ] **Step 3: Implement** `expand_home` and an `_absolute_or_none(value, home, notices,
  notice)` helper in `process.py`; apply them to the three sources in STO-011 order. In
  `_data_home.py` add the same two rules and the `--hook` flag (argparse, standard library);
  update its docstring (it now takes one optional flag).
- [ ] **Step 4: Run** `tests/config`, `tests/plugin/test_launcher.py` (its agreement test
  must stay green) and `tests/cli` on 3.13 and 3.12, ruff. Commit: `M1 P1 task 9: A relative
  data-home path`.

### Task 10: Epoch guard through triggers and cascades, the WAL-checkpoint method, and the worker's busy rule

The M1 visible set itself is Task 4's (the table "The M1 visible set, table by table" at the
end of Task 4), so the guard checks Tasks 14 to 18 from wave 2 on. Task 10 makes the guard see triggers and
cascades.

**Files:**
- Change: `src/retrellysrag/storage/corpus.py`, `src/retrellysrag/storage/worker.py`
- Create: `tests/storage/test_epoch_guard_m1.py`

**Interfaces:**
- Consumes: the M1 corpus schema and `VISIBLE_TABLES` (Task 4); `create_rebuild_tables`
  (Task 16, in a test only).
- Produces, in `storage/corpus.py`:
  ```python
  class SqliteCorpusStore:
      def wal_checkpoint(self, mode: Literal["PASSIVE", "TRUNCATE"]) -> bool   # R-54
  ```
  `wal_checkpoint` is M0's `worker._wal_checkpoint` moved onto the store: no wait for a
  reader (`busy_timeout = 0` around it), True only when the checkpoint completed, False when
  blocked, refused or inside a transaction. `worker.py` calls it and no longer touches
  `store._connection()`.
- Produces, in `storage/worker.py`:
  - **Busy rule.** A handler that raises `RagError` with code `STO_DB_BUSY` (including the
    `STO_DB_BUSY` of an open after STO-341's budget, Task 7) leaves its job by `requeue`
    (`_Leave(job_id, "requeue")`), not `failed`: the job keeps its checkpoints, its
    `crash_resumes` is unchanged, and the next tick may claim it again. One warning per
    requeue names the job and the code. `STO_DISK_FULL` (pause), `STO_DB_CORRUPT` (halt),
    `LeaseLost` (stop) and other errors (fail) keep M0's classes.
  - **Open failures count** (STO-341, STO-166's M1 part; RR-11). An `STO_DB_BUSY` whose
    `detail.reason` is `open_failed` (Task 7) is a failed attempt, not a plain busy: the
    runner stops the unit and, at its next successful open of the corpus store, calls Task
    7's `requeue_after_open_failure(lease, job_id, message=<the error's message>,
    subject_kind=..., subject=...)`, which adds 1 to `crash_resumes` and requeues the job, or
    fails it with `STO_DB_BUSY` at `data.worker.max_crash_resumes` and records the dead
    letter. While no open succeeds the job stays `running` and each failed open is logged at
    warning; a later holder's recovery counts it (STO-166).
  - Ownership exception (recorded): Task 21 (wave 6) changes `storage/worker.py` in three
    places (File ownership): the `register_lease_hooks(self.lease, self.registry, self.cfg)`
    call beside M0's `self.lease.on_acquire.extend(...)`, the runner's
    `run_due_os_lock_hooks` calls, and the claim's kinds. Task 10 leaves those spots as they
    are.

**The guard (STO-345).** Choice: SQLite's authorizer (`Connection.set_authorizer`) learns
which tables a statement may write, and `total_changes` with the statement's own row count
learns whether rows changed. Probed on SQLite 3.53.1 with Python 3.12 and 3.13
(2026-11-29): when a statement is prepared, the authorizer reports `SQLITE_INSERT`,
`SQLITE_UPDATE` and `SQLITE_DELETE` for its own table, for every table a trigger body
writes (with the trigger's name) and for the child table of a foreign-key action (no
trigger name); FTS5 reports its shadow tables. A statement served from Python's statement
cache is not prepared again and reports nothing; installing the authorizer expires every
prepared statement, so the next run prepares again. `total_changes` counts rows changed by
triggers and foreign-key actions. `total_changes` alone cannot say which table changed, and
the M0 text scan cannot see triggers; temporary triggers on each visible table were rejected
because FTS5 tables take no trigger and they add a write per row.

- The write connection of a store opened `"write"` gets one `_WriteWatch` at `open`, which
  installs the authorizer once (after the migrator's statements). The callback never denies
  (returns `SQLITE_OK`, catches everything) and adds the lower-cased table name of each
  insert, update or delete to `seen`.
- `WriteTxn.execute` and `.query`: before a statement text the watch has not seen on this
  connection, re-install the authorizer (expiring cached statements, so the prepare
  reports); clear `seen`; run; store `seen` for the text in a per-connection dict when it is
  not empty (a re-prepare after a schema change replaces the entry). `reach` = the M0 text
  scan's tables ∪ the dict entry.
- The statement is a visible change when (a) a table its text names is visible and it
  changed rows itself (`rowcount > 0`; for `query`, which has no reliable `rowcount`, any
  `total_changes` movement), or (b) a table only `reach` names is visible and `total_changes`
  moved by more than the statement's own rows. Rule (b) is conservative: a trigger that
  writes a visible table counts when any trigger or action of the statement changed a row.
- An FTS5 shadow table the authorizer reports is mapped to its virtual table by removing
  exactly one of FTS5's suffixes (`_data`, `_idx`, `_content`, `_docsize`, `_config`), never
  by prefix, so `chunk_fts_new_data` maps to `chunk_fts_new`, which is not visible: the keyword
  rebuild's batches and dual writes (STO-283, Tasks 16, 19, 21) raise no epoch.
- Read transactions on the write store are untouched (`query_only`).

**Error boundary.** A visible change without `bump_epoch`: the transaction is rolled back
with `RuntimeError("visible change without epoch raise")` (M0, a programming error, never
retried). An exception inside the authorizer callback is caught there and marks the
statement as reaching every visible table, so a failure can only over-report. Worker, any
job handler: `STO_DB_BUSY` is retry (requeue, claimed at the next tick); `STO_DISK_FULL`
pause; `STO_DB_CORRUPT` halt; `LeaseLost` stop; anything else fail (M0).

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_epoch_guard_m1.py`. Test
  triggers, columns and tables are added with a separate raw `sqlite3` connection before the
  store opens (`user_version` unchanged).
  - `test_trigger_write_to_visible_table_needs_epoch__STO_345`: a trigger `AFTER INSERT ON
    dead_letters` that inserts a `sources` row: inserting a dead letter without
    `bump_epoch` raises `RuntimeError` and neither row exists; with `bump_epoch(txn,
    "document")` both commit and the epoch rose by one (the spec's test).
  - `test_cascade_into_visible_table_needs_epoch__STO_345`: a test table `t_parent` and a
    column `sources.t_parent_id REFERENCES t_parent(id) ON DELETE CASCADE` (added with
    `ALTER TABLE ... ADD COLUMN`); deleting the parent without `bump_epoch` raises and the
    source row survives; with it, the source row is gone and the epoch rose.
  - `test_cached_statement_still_sees_its_trigger__STO_345`: the trigger test's statement
    text run in five successive transactions without `bump_epoch` raises every time; a
    trigger created after the text was first run (a schema change, so SQLite prepares
    again) is seen on the next run.
  - `test_trigger_that_changes_no_visible_row_is_not_a_change__STO_345`: a trigger with
    `WHEN 0` into `sources`: the dead-letter insert commits without `bump_epoch`; an
    `UPDATE sources` that matches no row commits without it (M0 behaviour kept).
  - `test_rebuild_tables_are_not_visible__STO_345__STO_283`: with `chunk_fts_new` and
    `chunk_trgm_new` created by Task 16's `create_rebuild_tables`, an insert into it commits without `bump_epoch`, while the same insert
    into `chunk_fts` without it is rolled back with `RuntimeError`; the private mapping
    `_virtual_table` gives `chunk_fts_new` for `chunk_fts_new_data` and `chunk_fts_new_idx`,
    `chunk_fts` for `chunk_fts_data`, and the name itself for `sources` (on M0 code it is
    missing: `AttributeError`).
  - `test_every_schema_trigger_and_cascade_into_the_set_is_seen__STO_345`: for each trigger
    in `sqlite_master` of a fresh M1 corpus and each foreign key whose `on_delete` or
    `on_update` is `CASCADE`, `SET NULL` or `SET DEFAULT` (from `PRAGMA
    foreign_key_list`), when the written child table is visible, a statement on the parent
    prepared on the store's watched connection lists the child in `reach`. The test fails
    when a later schema adds a path the guard misses.
  - `test_store_wal_checkpoint_method__STO_231`: `store.wal_checkpoint("TRUNCATE")` after
    writes leaves a 0-byte `-wal` and returns True; with a reader holding a snapshot it
    returns False and the reader is unaffected; inside a write transaction it returns False;
    an `ast` scan of `storage/worker.py` finds no attribute `_connection`.
  - `test_busy_handler_error_requeues_the_job__STO_055`: a test kind whose first run raises
    `STO_DB_BUSY` after one checkpoint and whose second run finishes: `run_worker` (in this
    process, `idle_exit_s` 1) leaves the job `succeeded`, the first checkpoint was not
    redone, `crash_resumes` is 0, and one warning names the job and `STO_DB_BUSY`. A kind
    that raises `STO_DB_CORRUPT`, `STO_DISK_FULL` or another code still halts, pauses or fails
    as in M0.
  - `test_open_failure_ends_the_job_at_the_crash_limit__STO_341__STO_166`: a test kind on a
    document subject whose every run raises Task 7's `STO_DB_BUSY` with `detail.reason =
    open_failed`, with `data.worker.max_crash_resumes = 3`: `run_worker` (in this process,
    `idle_exit_s` 1) claims it three times, `crash_resumes` reads 1, 2, 3, and the job ends
    `failed` with `error_code = STO_DB_BUSY` and a message naming the I/O error; the dead
    letter has step `open`; a plain `STO_DB_BUSY` kind in the same run is still only
    requeued with `crash_resumes` 0.
- [ ] **Step 2: Run** them; on the M0 code (scratch worktree at `HEAD` with Task 4's schema)
  the trigger, cascade, cached-statement and schema-scan tests fail (the guard sees only
  statement text), `wal_checkpoint` and `_virtual_table` are missing, and the busy test fails: M0's `_run` turns a
  `STO_DB_BUSY` from a handler into `failed` (`JobOutcome("failed", None, {}, exc.code)`).
- [ ] **Step 3: Implement** `_WriteWatch` in `corpus.py` as above; move `_wal_checkpoint`
  into the store; in `worker._run` map `STO_DB_BUSY` to `requeue` beside M0's
  `STO_DB_CORRUPT` and `STO_DISK_FULL` branches, and an `open_failed` one to
  `requeue_after_open_failure`.
- [ ] **Step 4: Run** `uv run pytest tests/storage tests/tiers tests/ingest -q`, both
  Pythons (each run prints its exit status), ruff. Commit: `M1 P1 task 10: Epoch guard
  through triggers and cascades, WAL-checkpoint method, busy requeue`.

### Task 11: Query-log open never waits during a migration

**Files:**
- Change: `src/retrellysrag/storage/querylog.py`, `src/retrellysrag/storage/migrate.py`,
  `src/retrellysrag/model/codes_shared.py` (`EVL_LOG_WRITE_FAILED`)
- Create: `tests/storage/test_querylog_no_wait.py`

**Interfaces:**
- Consumes: `tests.support.lock_proc hold <lock_path>` (M0), `wait_for` (Task 7),
  `NoticeLog` (M0); from Task 4, `Migrator.open_for_write(..., wait=False)`,
  `MigrationDeferred`, `MigrationLockHeld` and `MigrationPending` (the no-wait take of the
  mutex and `migrate.lock`, which releases only holds it took; the internal pending error).
- Produces:
  ```python
  # storage/migrate.py (MigrationPending is Task 4's, RR-1; this task raises it from the write open too)
  class Migrator:
      def open_for_write(self, path, cfg, *, backup_dir, wait: bool = True,
                         migrate: bool = True) -> sqlite3.Connection
  # storage/querylog.py
  class QueryLogWriter:
      def __init__(self, path, cfg, *, migrator: Migrator | None = None) -> None   # opens with wait=False, migrate=False
      def take_notices(self) -> tuple[Notice, ...]    # EVL_LOG_WRITE_FAILED after any drop since the last call
  def migrate_query_log_at_start(path: Path, cfg: ConfigSnapshot, *, migrator: Migrator | None = None) -> None
  ```
  `open_for_write(wait=False, migrate=False)`: Task 4's no-wait take of the mutex and the lock
  (`MigrationLockHeld` when either is held). Holding both, re-read the state: now current,
  open; still a missing or empty file (version 0), create it by applying every query-log
  script from `0001` in order, with no backup copy, so a new log is at the code's version
  (STO-270, STO-346 as reviewed, SR-10); a schema below the code's, release both and raise
  `MigrationPending` (a migration runs at process start, STO-346).
  `migrate=True` (the default) keeps Task 4's behaviour, which runs the migration; `wait=True`
  is M0's path unchanged (60 s, STO-253). `QueryLogWriter` opens every connection (the
  constructor's and each thread's first) with `wait=False, migrate=False`; a
  `MigrationDeferred` or any open error leaves the thread without a connection, and the next
  `write_batch` on that thread tries again. `migrate_query_log_at_start`
  runs the waiting open and closes the connection; the engine and the server call it at
  start (P4 and P6 wire it; P1 tests it).

**Error boundary.** Query path, `MigrationLockHeld` or `MigrationPending`: degrade: the batch
is dropped and counted (`dropped`), one warning log line (`query-log batch dropped
(migration in progress)` or `(migration pending)`, no statement, no value), the notice flag
set; never raised, never waited for. Busy at write: M0's retry-once-then-drop. Process start,
`STO_DB_BUSY` after the 60 s wait or `STO_MIGRATION_*`: raised to the caller, which logs it
and starts without a query log (its writer then drops batches until a later open succeeds).

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_querylog_no_wait.py`. The
  batch statement writes `querylog_meta` (`INSERT INTO querylog_meta (key, value) VALUES
  (?, ?)`), which exists as soon as the file is initialized.
  - `test_query_log_open_never_waits_on_another_process_lock__STO_346`: no `queries.db`; a
    `lock_proc hold <logs/migrate.lock>` child prints `held`. Constructing the writer and
    two `write_batch` calls each return within 2 s (far under the 60 s wait), both return
    False, `dropped == 2`; `take_notices()` after each gives `EVL_LOG_WRITE_FAILED`, and a
    `NoticeLog` admits it once over both; the child's lock is still held. The child's
    standard input is closed and `wait_for` sees the lock free (this process's `lock_for`
    `try_acquire` then `release`, timeout 30 s); the next batch returns True and its row is
    in the file. The child's tree is stopped in `finally`.
  - `test_migration_on_another_thread_keeps_its_hold__STO_346`: a thread runs
    `Migrator("querylog").open_for_write(path, cfg, backup_dir=...)` on a missing file with
    `Migrator._initialize` patched to wait on an event, so it holds the mutex and the lock;
    the main thread's `write_batch` returns False within 2 s and is counted; afterwards
    `_thread_lock(lock_path).locked()` and `lock_for(lock_path).held` are both still true;
    the event is set, the thread finishes, and the next batch is written.
  - `test_lock_held_by_this_process_counts_as_held__STO_346`: this thread holds
    `lock_for(logs/migrate.lock)` directly (no mutex); a batch on a missing file is dropped
    and the lock is still held afterwards (the open did not release it).
  - `test_pending_migration_runs_at_start_never_on_query_path__STO_346`: a query log at
    version 1 built with a fixture scripts directory holding `0001`; a writer with a
    `Migrator` over a fixture directory holding `0001` and `0002` drops its batch,
    `user_version` stays 1, and no backup file appears; `migrate_query_log_at_start` with
    the same migrator brings it to 2 (with its backup in `backups/`), and the next batch on
    a new thread is written.
  - `test_new_log_gets_every_script__STO_346` (SR-10): with a `Migrator` over a fixture
    directory holding `0001` and `0002` and no `queries.db`, the first `write_batch` creates
    the log at `user_version` 2 with both scripts' tables and `schema_migrations` rows for 1
    and 2, writes the batch, and leaves no file in `backups/`.
  - `test_drop_raises_the_notice_and_never_logs_values__STO_346`: a dropped batch whose
    parameters hold a marker string: `caplog` has one warning with the reason and the drop
    count, and neither the marker nor the statement.
- [ ] **Step 2: Run** them; on the M0 code (scratch worktree at `HEAD`) the first test
  waits for the lock (give the run `timeout 120`; it fails on the 2 s bound), the thread
  test blocks on the mutex the same way, and `take_notices` is missing; on Task 4's code (the
  writer still opening with the waiting path) the same tests fail the same way.
- [ ] **Step 3: Implement** as in Interfaces; add `EVL_LOG_WRITE_FAILED` (`notice`, not
  retryable; message `The query log could not be written; records of some queries were
  dropped.`; hint `Run doctor if this persists`) to `model/codes_shared.py`.
- [ ] **Step 4: Run** `tests/storage/test_querylog.py` (M0's must stay green: a writer
  constructed on a fresh data home still creates the file), `tests/storage/test_migrate.py`,
  the new file, both Pythons, ruff. Commit: `M1 P1 task 11: Query-log open never waits during
  a migration`.

### Task 12: Pending-approval rules

**Files:**
- Create: `src/retrellysrag/storage/approvals.py`, `tests/storage/test_approvals.py`,
  `tests/support/approval_proc.py`
- Change: `src/retrellysrag/storage/registry.py` (the `record_pending_approval` docstring
  points to `approvals.py`; nothing else)

**Interfaces:**
- Consumes: `SqliteRegistry` (`_write`, `_read`, `_require_writable`; same package),
  `pending_approvals` (M0 table), `to_utc_text`, `parse_utc_text`.
- Produces, in `storage/approvals.py`:
  ```python
  REGISTRY_VERSION_NEEDED = 1          # pending_approvals is an M0 table (SR-11; every function calls require_version)
  ApprovalState = Literal["pending", "approved", "denied", "expired", "done", "failed"]
  FailReason = Literal["job_cancelled", "job_gone", "corpus_deleted"]
  @dataclass(frozen=True)
  class ApprovalRow: approval_id: str; kind: str; tool: str; parameters_json: str; summary: str
      requested_at: str; requested_by: str; state: ApprovalState; decided_at: str | None
      decided_by: str | None; result_json: str | None
  def get_approval(registry: SqliteRegistry, approval_id: str) -> ApprovalRow | None
  def effective_state(row: ApprovalRow, *, now: str, ttl_hours: int) -> str          # skeleton
  def decide(registry: SqliteRegistry, approval_id: str, *, to: Literal["approved", "denied"],
             by: str, now: str, ttl_hours: int) -> bool                            # skeleton
  def fail(registry: SqliteRegistry, approval_id: str, *, reason: FailReason, by: str) -> bool
  def expire(registry: SqliteRegistry, approval_id: str, *, now: str, ttl_hours: int, by: str) -> bool
  def finish(registry: SqliteRegistry, approval_id: str, *, to: Literal["done", "failed"],
             result: dict, by: str) -> bool
  ```
  Every state change is one `BEGIN IMMEDIATE` registry transaction with one compare-and-set
  `UPDATE ... WHERE approval_id = ? AND state = ?`, returning True when one row changed:
  `decide`, `fail` and `expire` from `pending`; `finish` from `approved` (OPS-083's `done`
  or `failed`). Each sets `decided_at` (UTC now) and `decided_by`; `fail` writes
  `result_json = {"reason": <reason>}`, `finish` writes `result`. `now` and `ttl_hours` are
  required keyword arguments of `decide` (M0 has no `decide` caller, and an optional pair
  would let a caller approve an expired request by omission); its `UPDATE` adds `AND
  requested_at >= :cutoff` (cutoff = `now - ttl_hours`), so a request past its expiry cannot
  be approved or denied even while its row still says `pending`.
  `effective_state` returns `expired` for a `pending` row when `now` is strictly after
  `requested_at + ttl_hours`, else the stored state. `expire` writes `expired` only for a
  `pending` row past that time; it is the primitive for OPS-084's writers (P3), and no P1
  code calls it. `ttl_hours` is an argument: `data.approvals.ttl_hours` is not in the key
  registry yet; P3 registers it. OPS-080's identical-request reuse, audit events (OPS-086) and the
  terminal flow are P3.

**Error boundary.** Compare-and-set changes zero rows: the request was already decided,
expired or is gone: return False and change nothing; the caller reads `get_approval` and
reports the state (P3 maps it to `OPS_APPROVAL_EXPIRED` and the others). Read-only registry:
`STO_REGISTRY_READONLY` before any write (STO-034). `STO_DB_BUSY` after STO-055's retries:
raised; the caller (a terminal command or a sweep) reports it and may run again, the CAS
keeping a retry safe.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_approvals.py`;
  `tests/support/approval_proc.py` is a child (`python -m tests.support.approval_proc
  <data_home> <by> <approval_id>...`) that builds the registry, prints `ready`, waits for a
  line, calls `decide(..., to="approved", by=<by>, now=<UTC now>, ttl_hours=72)` for each id
  and prints one JSON line
  mapping each id to its result.
  - `test_two_processes_approve_one_request_once__STO_032`: 20 pending requests; two
    children started, both print `ready`, both get `go`; for every id exactly one child
    reports True, the row is `approved` with `decided_by` naming that child, and
    `decided_at` is set once. Children are stopped in `finally`.
  - `test_decide_is_compare_and_set__STO_032`: approve then deny: the second returns False
    and the row stays `approved`; an unknown id returns False; `denied` then `approved`
    returns False.
  - `test_pending_to_failed_reasons__STO_032`: `fail` with each of `job_cancelled`,
    `job_gone` and `corpus_deleted` on a pending request gives `failed` with the reason in
    `result_json`; `fail` on an approved request returns False and changes nothing.
  - `test_expiry_derived_on_read__STO_032`: a request with `requested_at` 72 h minus 1 ms
    before `now` is `pending` by `effective_state(ttl_hours=72)`; at exactly 72 h it is still
    `pending`; 1 ms later it is `expired`; the stored state stays `pending` in each case.
  - `test_expired_request_cannot_be_approved__STO_032`: `decide(now=..., ttl_hours=72)` on a
    request past its expiry returns False and the row is unchanged; `expire` then writes
    `expired`; `expire` on a request not yet past it returns False; `decide` called without
    `now` or without `ttl_hours` raises `TypeError` and writes nothing.
  - `test_finish_moves_only_an_approved_request__STO_032`: `finish(to="done")` after
    approval writes `done` and `result_json`; on a pending or denied request it returns
    False.
  - `test_readonly_registry_refuses_approval_writes__STO_032__STO_034`: with the registry
    file read-only (`read_only_file`), `decide`, `fail`, `expire` and `finish` raise
    `STO_REGISTRY_READONLY` and nothing changes; `get_approval` still reads.
- [ ] **Step 2: Run** them; they fail at import (`storage.approvals` missing).
- [ ] **Step 3: Implement** `approvals.py` with one private `_cas(registry, approval_id,
  from_state, to_state, extra_set, extra_where)`; timestamps through `to_utc_text`.
- [ ] **Step 4: Run** the new file and `tests/storage/test_registry.py` on both Pythons,
  ruff. Commit: `M1 P1 task 12: Pending-approval rules`.

### Task 13: Document records

**Files:**
- Create: `src/retrellysrag/storage/documents.py`, `tests/storage/test_documents.py`

**Interfaces:**
- Consumes: record types (Task 5); `ReadTxn`, `WriteTxn` (M0); the `origin_records_keep`
  trigger (Task 4); `ledger_events` triggers (M0, STO-071).
- Produces:
  ```python
  SOURCE_MUTABLE = frozenset({"title", "mimetype", "authority_class", "tags", "status",
                              "current_version_id", "removed_by_user"})
  VERSION_ALWAYS = frozenset({"status", "superseded_at", "removed_at", "expired_at",
                              "replaced_by", "searchable", "original_state", "ingest_state"})
  VERSION_TOUCH = frozenset({"source_mtime_ns"})
  VERSION_REPROCESS = frozenset({"parser_name", "parser_version", "extracted_text_sha256",
      "processing_fingerprint", "parse_status", "doc_properties", "scope_hints", "page_count",
      "language", "original_has_secret", "secret_scan_mode", "secret_rules_version"})
  class DocumentRepo:
      def __init__(self, txn: ReadTxn | WriteTxn) -> None
      def add_source(self, source: Source) -> None
      def get_source(self, source_id: str) -> Source | None
      def source_by_uri(self, canonical_uri: str) -> Source | None
      def update_source(self, source_id: str, changes: Mapping[str, object]) -> None
      def add_version(self, version: SourceVersion) -> None
      def get_version(self, source_version_id: str) -> SourceVersion | None
      def versions(self, source_id: str, *, statuses: Collection[VersionStatus] | None = None) -> list[SourceVersion]
      def sources_with_searchable_superseded(self, *, until: str) -> list[str]   # FB-13a (R9-F7), DAT-074
      def update_version(self, source_version_id: str, changes: Mapping[str, object], *,
                         context: Literal["status", "touch", "reprocess"] = "status") -> None
      def append_event(self, event: LedgerEvent) -> None
      def events(self, source_id: str) -> list[LedgerEvent]
      def add_origin(self, origin: OriginRecord) -> None
      def origins(self, source_version_id: str) -> list[OriginRecord]
      def current_origin(self, source_id: str) -> OriginRecord | None
      def add_date_candidates(self, candidates: Iterable[DateCandidate]) -> None
      def date_candidates(self, source_version_id: str) -> list[DateCandidate]
      def replace_secret_findings(self, source_version_id: str, findings: Iterable[SecretFinding]) -> None
      def secret_findings(self, source_version_id: str) -> list[SecretFinding]
      def delete_secret_findings(self, source_version_id: str) -> int
  ```
  `ingest_state` is in `VERSION_ALWAYS` because it is spec 02's physical progress column
  (ING-002), not a spec 01 field. `versions` orders by `ingested_at`, then id. `events` orders
  by `event_id` (UUIDv7, time-ordered). `current_origin` is the newest by `acquired_at` among
  the origins of the source's current version. There is no method that deletes or updates a
  ledger event, an origin record or a date candidate.

**Rules.** A write method called with a `ReadTxn` raises `TypeError`. `add_source` refuses a
`corpus_uid` other than `corpus_meta.corpus_uid` with `ValueError` (DAT-002) and stores no
`corpus_uid` column; reads fill it from `corpus_meta`. `update_version` raises `ValueError`
naming the field for any field outside the allowed set of its `context` (`status`:
`VERSION_ALWAYS`; `touch`: plus `VERSION_TOUCH`; `reprocess`: plus `VERSION_REPROCESS`) and
for the identifiers, `content_sha256`, `size_bytes`, `ingested_at` in every context; nothing
is written when it raises. JSON fields (`tags`, `doc_properties`, `scope_hints`, `detail`)
are stored as compact JSON and read back as tuples and mappings; a null stays null (DAT-003).

**Error boundary:** none caught. A `ValueError` or `TypeError` is a programming error that
fails the calling unit; an `sqlite3.IntegrityError` from a trigger or key propagates; the
caller's transaction rolls back.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_documents.py` (records built
  in the file; Task 20's `tests/support/records.py` does not exist yet):
  - `test_update_version_allows_only_dat_071_fields__DAT_071`: in context `status` each field
    of `VERSION_ALWAYS` updates; `source_mtime_ns` and each `VERSION_REPROCESS` field raise
    `ValueError` naming the field; `content_sha256`, `size_bytes`, `ingested_at`,
    `source_id`, `source_version_id` raise in all three contexts; after each refusal the row
    equals its earlier read.
  - `test_touch_and_reprocess_contexts__DAT_071`: `source_mtime_ns` updates only in context
    `touch`; each `VERSION_REPROCESS` field updates in context `reprocess` and not in `touch`.
  - `test_origin_records_never_deleted_while_ledger_entry_exists__DAT_038`: a version with an
    `added` ledger event and two origins; `DocumentRepo` has no deleting method for origins
    (introspection); `DELETE FROM origin_records` by SQL raises `sqlite3.IntegrityError` with
    the trigger's message; after the version is set `expired` (status context) the origins
    are still listed; an origin of a version with no ledger event can be deleted (the trigger
    is scoped as DAT-038 says).
  - `test_ledger_append_only_through_repo__STO_071`: `append_event` stores `detail` as JSON
    and `events` returns them in order; there is no update or delete method; the M0 triggers
    still refuse SQL updates.
  - `test_records_round_trip_with_nulls__DAT_003`: a `Source`, a `SourceVersion` with every
    nullable field null, a `DateCandidate` with null `raw_text` and offsets, an
    `OriginRecord` with only the identity group, and secret findings round-trip equal; nulls
    are stored as SQL `NULL`.
  - `test_source_corpus_uid_checked__DAT_002`: `add_source` with another corpus's uid raises
    `ValueError`; a read returns the corpus's own uid.
  - `test_date_candidates_only_added__STO_257`: the `date_candidates` table of spec 02
    section 5 (key `candidate_id`, index `source_version_id`) through the repository:
    candidates are only added; a second extractor's candidates for the same version add rows
    and leave the first unchanged; there is no update or delete method.
  - `test_secret_findings_keyed_by_offset_and_rule__STO_257`: the `secret_findings` table of
    spec 02 section 5 (key (`source_version_id`, `char_start`, `rule_id`)):
    `replace_secret_findings` replaces the version's set; two rules at one offset are two
    rows; `delete_secret_findings` removes them and returns the count.

  These two carry STO-257 (the M1 table rules of spec 02 section 5, which Task 4's migration
  creates), not DAT-092 or DAT-060: those are P2 IDs, and P2's plan maps its own ingestion
  tests for them (phase map).
  - `test_write_with_read_txn_refused__STO_051`: a write method on a repo over a read
    transaction raises `TypeError` before any statement.
- [ ] **Step 2: Run them and see them fail.** Expected: `ModuleNotFoundError:
  retrellysrag.storage.documents`.
- [ ] **Step 3: Implement.** Plain SQL over `txn.execute` and `txn.query`; one private
  row-to-record function per table; the field sets as constants. No epoch raise here: the
  caller raises it (Global Constraints, Transactions).
- [ ] **Step 4: Run, lint, commit.** Commit: `M1 P1 task 13: Document records`.

### Task 14: Texts, chunks, placements, tables

**Files:**
- Create: `src/retrellysrag/storage/chunks.py`, `tests/storage/test_chunks.py`

**Interfaces:**
- Consumes: record types (Task 5); `compress_text`, `decompress_text`,
  `placement_mismatches` (M0 `storage/texts.py`).
- Produces:
  ```python
  @dataclass(frozen=True)
  class IndexedChange: became_indexed: tuple[int, ...]; became_unindexed: tuple[int, ...]
  class ChunkRepo:
      def __init__(self, txn: ReadTxn | WriteTxn, *, compression_level: int = 6) -> None
      def put_text(self, text: ExtractedText) -> None          # insert or replace (reprocess)
      def get_text(self, source_version_id: str) -> ExtractedText | None
      def delete_text(self, source_version_id: str) -> bool
      def upsert_chunk(self, chunk: Chunk) -> int              # chunk_seq
      def set_index_header(self, chunk_id: str, index_header: str | None) -> bool   # FB-13a, STO-093
      def get_chunk(self, chunk_id: str) -> Chunk | None
      def chunk_seqs(self, chunk_ids: Iterable[str]) -> dict[str, int]
      def chunk_ids(self, chunk_seqs: Iterable[int]) -> dict[int, str]
      def put_placements(self, placements: Sequence[ChunkPlacement]) -> None
      def placements(self, source_version_id: str) -> list[ChunkPlacement]
      def current_placement(self, chunk_id: str) -> ChunkPlacement | None
      def delete_placements(self, source_version_id: str) -> int   # regions first
      def put_regions(self, regions: Sequence[ChunkRegion]) -> None
      def regions(self, source_version_id: str) -> list[ChunkRegion]
      def put_tables(self, tables: Sequence[TableRecord], cells: Sequence[TableCell]) -> None
      def tables(self, source_version_id: str) -> list[TableRecord]
      def cells(self, source_version_id: str, table_id: str) -> list[TableCell]
      def delete_tables(self, source_version_id: str) -> int      # cells first
      def chunks_of_version(self, source_version_id: str) -> list[int]
      def refresh_indexed(self, chunk_seqs: Iterable[int]) -> IndexedChange   # DAT-012
      def live(self, chunk_seqs: Iterable[int]) -> set[int]
      def lost(self, chunk_seqs: Iterable[int]) -> list[int]      # no placement in a current version
      def unplaced(self, chunk_seqs: Iterable[int]) -> list[int]  # no placement in a retained version
      def indexed_by_placement(self, chunk_seqs: Iterable[int]) -> set[int]   # FB-13a (R9-F7)
      def cached_text_hashes(self, text_sha256s: Iterable[str]) -> set[str]    # FB-13a (R9-F7)
      def delete_chunks(self, chunk_seqs: Iterable[int]) -> int
  ```

**Rules.**
- `put_text` compresses with `compress_text(text, compression_level)` and checks
  `text_sha256`, `char_count` (code points) and `line_count` against the text (`ValueError` on
  a mismatch).
- `upsert_chunk`: an existing `chunk_id` returns its `chunk_seq` and changes nothing (a chunk
  shared by versions keeps one row and one seq, MST-062, MST-063); a new one is inserted with
  `indexed = 0` and returns the new seq. An existing row whose `text_sha256` differs from the
  record's raises `ValueError` (the identifier is content-derived, so this is corruption).
- `put_placements`: all placements of one version; each `chunk_id` must already be stored
  (`upsert_chunk`); `parent_chunk_id`, `prev_chunk_id`, `next_chunk_id` map to the seqs of
  chunks placed in the same call (`ValueError` otherwise); the version's extracted text must
  exist, and for each placement `chunk.text == text[char_start:char_end]` in code points
  (DAT-010), else `ValueError` naming the version and ordinal, and nothing is written.
- `refresh_indexed`: recomputes `indexed` for the given seqs as "has a placement in a version
  with `searchable = 1`" (DAT-012), writes the changed flags and returns the changes in seq
  order. `live` is "has a placement in a `current` version".
- `lost` (spec 01 section 9 step 3): the seqs among those given that have no placement in any
  `current` version. `unplaced` (DAT-011): the seqs that have no placement in a version whose
  status is not `expired`. `delete_chunks` deletes chunk rows and raises `ValueError` for a
  seq that `unplaced` would not return (a chunk is never deleted while placed in a retained
  version).
- Same `TypeError` rule for writes on a read transaction as Task 13.
- Every table this repository writes is in the visible set (M0's texts, chunks, placements and
  regions; Task 4 adds `tables` and `table_cells`). The repository never raises the epoch;
  every transaction that calls a write method raises it (`document` for a commit,
  `propagation` for expiry and reprocessing), and the tests write inside `store.write(...)`
  with `bump_epoch(txn, "document")`.

**Error boundary:** none caught (as Task 13).

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_chunks.py`:
  - `test_placement_text_equals_extracted_span__DAT_010`: a text with non-ASCII characters
    (`é`, an emoji outside the BMP) and three placements stores; `placement_mismatches(conn,
    sample_pct=None)` is empty; a placement one code point off raises `ValueError` and
    writes no placement of that call; a placement for a version with no extracted text
    raises.
  - `test_chunk_exists_while_retained_placement__DAT_011`: a chunk placed in versions v1
    (superseded) and v2 (current) is not `unplaced`; after v2's placements are deleted it is
    still not `unplaced` (v1 retained); after v1 is `expired` and its placements deleted it
    is `unplaced`; `delete_chunks` of it succeeds, and `delete_chunks` of a placed chunk
    raises `ValueError`.
  - `test_live_and_indexed_flags__DAT_012`: a chunk placed only in a superseded version with
    `searchable = 1` is indexed but not live; with `searchable = 0` it is neither, and
    `refresh_indexed` reports it in `became_unindexed`; a chunk of the current version is both.
  - `test_shared_chunk_one_row_two_placements__MST_063`: a chunk in two versions has one
    `chunks` row, one `chunk_seq` (the second `upsert_chunk` returns the first seq), and two
    placements with their own offsets, lines and ordinals; `parent_seq`, `prev_seq`,
    `next_seq` read back as the logical ids; the unique (`chunk_seq`, `source_version_id`)
    index refuses a second placement of one chunk in one version.
  - `test_lost_chunks_query__DAT_011`: of three chunks of a superseded version, the one also
    placed in the current version is not `lost`; the other two are.
  - `test_text_zlib_compressed__STO_075`: the stored `text_z` decompresses with `zlib` to the
    text; `compression` is `zlib`; a repo with `compression_level=1` and one with `9` both
    round-trip; a wrong `char_count` raises.
  - `test_tables_and_cells_round_trip__STO_257`: the `tables` and `table_cells` rows of spec
    02 section 5: a table with a spanning header cell and null boxes round-trips;
    `delete_tables` removes the cells first and returns the count, so `foreign_key_check`
    stays empty. It carries STO-257, not ING-140, which is P2's (P2's plan maps its own
    ingestion test for it; phase map).
  - `test_regions_follow_placements__STO_257`: regions of a placement round-trip;
    `delete_placements` removes them first, so `foreign_key_check` stays empty.
  - `test_table_writes_raise_the_epoch__STO_151`: `put_tables` in a write transaction without
    `bump_epoch` is rolled back with `RuntimeError("visible change without epoch raise")` and
    leaves no `tables` or `table_cells` row; with `bump_epoch(txn, "document")` it commits and
    the epoch rose by one with reason `document`; the same holds for `delete_tables`.
- [ ] **Step 2: Run them and see them fail.** Expected: `ModuleNotFoundError:
  retrellysrag.storage.chunks`.
- [ ] **Step 3: Implement** as the rules. The queries use the indexes of `0001_base.sql`
  (`chunk_placements_chunk_version`, `chunks_indexed`) and batch `IN` lists by 500 ids.
- [ ] **Step 4: Run, lint, commit.** Commit: `M1 P1 task 14: Texts, chunks, placements,
  tables`.

### Task 15: Derived artifacts

**Files:**
- Create: `src/retrellysrag/storage/artifacts.py`, `tests/storage/test_artifacts.py`

**Interfaces:**
- Consumes: record types (Task 5); `artifact_id`, `canonical_json`, `sha256_hex`
  (M0 `model/ids.py`); `corpus_meta.artifact_seq_high` and the `derived_artifacts_fixed`
  trigger (Task 4).
- Produces:
  ```python
  INDEX_ID_BASE = 2**62
  def index_id_of(artifact_seq: int) -> int                      # INDEX_ID_BASE + artifact_seq (STO-108)
  def input_fingerprint(links: Iterable[DerivationLink], generator_fingerprint: str) -> str
  class ArtifactRepo:
      def __init__(self, txn: ReadTxn | WriteTxn) -> None
      def create(self, artifact: DerivedArtifact, links: Sequence[DerivationLink], *,
                 item_key: str | None = None) -> int             # artifact_seq
      def get(self, artifact_id: str) -> DerivedArtifact | None
      def links(self, artifact_id: str) -> list[DerivationLink]
      def dependents(self, inputs: Iterable[tuple[InputKind, str]], *, transitive: bool = True,
                     roles: Collection[LinkRole] | None = None) -> list[str]
      def recompute_input_fingerprint(self, artifact_id: str) -> str | None
      def fingerprint_matches(self, artifact_id: str) -> bool
      def set_status(self, artifact_id: str, status: ArtifactStatus, *, at: str, reason: str | None) -> None
      def rewrite(self, artifact_id: str, *, text: str, text_sha256: str, generated_at: str) -> None
      def index_id(self, artifact_id: str) -> int
      def resolve_index_id(self, index_id: int) -> tuple[Literal["chunk", "artifact"], str]
      def valid_context_prefix(self, chunk_id: str) -> str | None
      def grounding_chunk(self, artifact_id: str) -> str | None
      def returnable(self, artifact_ids: Iterable[str], *,
                     stale_derived: Literal["exclude", "flag"]) -> dict[str, ArtifactStatus]
  ```

**Rules.**
- `input_fingerprint`: `sha256_hex(canonical_json(["input_fingerprint", pairs,
  generator_fingerprint]).encode("utf-8"))`, where `pairs` is the sorted list of the
  `[input_id, input_hash]` pairs of all links, one per link, duplicates kept (one input linked
  in two roles appears twice), sorted by `input_id` and then by `input_hash`, comparing
  strings by Unicode code point (Python's default `str` order, never a locale collation).
  The value is `sha256_hex`'s full 64 lowercase hex characters, not truncated as an
  identifier is. Settled by D-109 and spec 01 section 8.1 as reviewed (SR-24): the value is
  stored and recomputed, so changing it later would mark every artifact stale.
- `create` (DAT-140, DAT-146): refuses with `ValueError`, writing nothing, an artifact with no
  link, links naming another `artifact_id`, an `artifact_id` other than
  `model.ids.artifact_id(kind, distinct input ids, generator_fingerprint, item_key)`, or an
  `input_fingerprint` other than `input_fingerprint(links, generator_fingerprint)`. It
  allocates `artifact_seq` from `corpus_meta.artifact_seq_high` + 1 and writes the new high in
  the same transaction, so a seq is never reused even if a row were deleted (STO-108). Every
  link is stored, with no cap (DAT-142).
- `dependents`: a recursive CTE over `derivation_links` (index (`input_kind`, `input_id`))
  with `UNION` (cycle-safe); `transitive=False` gives direct dependents only; `roles` filters
  the first hop.
- `recompute_input_fingerprint` (DAT-145): for each link, the current hash of the input (a
  chunk's `text_sha256` by `chunk_id`; an artifact's `text_sha256` while it is not
  `tombstoned`), then `input_fingerprint`; `None` when an input is gone or tombstoned. It reads
  no model and calls nothing outside SQLite.
- `set_status`: `tombstoned` sets `text` to null and keeps every other field;
  `invalidated_at` and `invalid_reason` are set for `stale` and `tombstoned` and cleared for
  `valid`. `rewrite` (DAT-165 same-id regeneration) is refused with `ValueError` while the
  artifact is `valid`, and sets `text`, `text_sha256`, `generated_at` and `status = 'valid'`.
  No other field changes in place; the Task 4 trigger refuses SQL that tries.
- `resolve_index_id`: below `INDEX_ID_BASE` it is a `chunk_seq`, resolved through `chunks`;
  at or above, `artifact_seq = index_id - INDEX_ID_BASE`, resolved through
  `derived_artifacts`. An id that resolves to nothing raises `LookupError`.
- `valid_context_prefix(chunk_id)`: the `text` of the `valid` `context_prefix` artifact with a
  `support` link to the chunk, or `None` (MST-064 line 3; the newest by `generated_at` if
  several).
- `grounding_chunk(artifact_id)`: the `chunk_id` of the artifact's `support` link whose chunk
  has the lowest `ordinal` in its source's current version (TIR-029); `None` when no support
  chunk is placed in a current version.
- `returnable` (DAT-164 at the repository level): with `exclude`, only `valid` ids; with
  `flag`, `valid` and `stale`; never `tombstoned`; unknown ids are absent.
- `derived_artifacts` and `derivation_links` are visible tables (M0): the repository never
  raises the epoch; the caller's transaction does (`artifact` for a status change or a new
  artifact on its own, `document` or `propagation` inside a commit). The tests write inside
  `store.write(...)` with the matching `bump_epoch`.

**Error boundary:** none caught (as Task 13).

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_artifacts.py`. Chunks,
  versions and placements are seeded with direct SQL through a helper in this test file
  (`seed_chunks(txn, version_id, texts, *, status="current") -> list[str]`, which inserts the
  source, the version, the extracted text, the chunks and their placements with ordinals, as
  Task 16's tests seed through `seed_document`), never through Task 14's `ChunkRepo`;
  `ArtifactRepo` itself reads the `chunks`, `chunk_placements` and `source_versions` tables,
  not the other repository, so the task does not wait for Task 14:
  - `test_artifact_needs_generator_fingerprint_and_link__DAT_140`: `create` with no link
    raises `ValueError` and leaves `derived_artifacts` empty; a correct artifact stores its
    generator record field by field (`get` round-trips the `Generator`), its
    `input_fingerprint`, and its links; a wrong `input_fingerprint` raises.
  - `test_context_inputs_recorded_and_reach_dependents__DAT_141`: an artifact with one
    `support` and one `context` chunk stores both links with their roles; `dependents` of the
    context chunk includes the artifact, so a lost context input reaches it.
  - `test_links_record_input_hash_without_cap__DAT_142`: 1,000 support links are all stored
    with each input's `text_sha256` at derivation time; `links` returns 1,000; a later change
    to the input's hash in `chunks` does not change the stored `input_hash`.
  - `test_links_queryable_both_ways_transitively__DAT_143`: chunk c → A1 → A2 → A3 and a
    cycle A3 → A2 by an extra link: `links(A3)` names A2; `dependents([("chunk", c)])` is
    {A1, A2, A3}; with `transitive=False` it is {A1}; the query ends despite the cycle.
  - `test_artifact_resolves_as_artifact_never_chunk__DAT_144`: a `table_summary` artifact's
    index id resolves to `("artifact", id)`; creating it leaves the `chunks` row count and
    every `chunks.text` unchanged; `resolve_index_id` of a chunk seq gives `("chunk",
    chunk_id)`; an unused id raises `LookupError`.
  - `test_input_fingerprint_recomputed_without_model__DAT_145`: `fingerprint_matches` is true
    after `create`; after the input chunk row is replaced by one with another `text_sha256`
    (a fixture edit) it is false; after the input chunk is deleted `recompute` returns
    `None`; the function equals a hand computation of the documented encoding; an artifact
    whose one input chunk is linked twice (roles `support` and `context`) has that pair twice
    in the encoded list, and its fingerprint differs from the one with a single link; the value
    is 64 lowercase hex characters; links given in any order give the same value; pairs whose
    `input_id`s start with `"Z"`, `"a"` and `"é"` are encoded in that (code-point) order, and
    two pairs with one `input_id` are ordered by `input_hash` (D-109, SR-24); the
    module imports nothing from `models`, `tiers`, `storage.chunks` or a provider (AST check).
  - `test_artifact_id_never_changes__DAT_146`: `UPDATE derived_artifacts SET artifact_id =
    ...` and an update of `generator_fingerprint` raise `sqlite3.IntegrityError`; `set_status`
    and `rewrite` keep `artifact_id`, `artifact_seq` and the generator fields; `create` of an
    artifact whose `artifact_id` does not match its kind, inputs, generator and item key
    raises `ValueError`.
  - `test_index_ids_and_seq_never_reused__STO_108`: two artifacts get seqs 1 and 2 and index
    ids `2**62 + 1` and `2**62 + 2`, and `corpus_meta.artifact_seq_high` reads `2`, written in
    the same transaction as each `create` (a failure injected after `create` leaves neither
    the row nor the raised high, SR-16); after the row of seq 2 is deleted by SQL (a fixture
    edit), the next `create` gets seq 3.
  - `test_tombstone_erases_text_keeps_identity__DAT_163`: `set_status(..., "tombstoned")`
    sets `text` null and keeps id, kind, generator, fingerprint and links; `rewrite` of a
    `valid` artifact raises.
  - `test_returnable_filters_by_status__DAT_164`: of a valid, a stale and a tombstoned
    artifact, `exclude` returns the valid one, `flag` the valid and the stale; the
    tombstoned is never returned.
  - `test_valid_context_prefix_and_grounding_chunk__TIR_029`: a `valid` `context_prefix`
    supported by chunk c is returned for c, a `stale` one is not; a `table_summary` supported
    by three row-group chunks names as grounding chunk the one with the lowest current
    ordinal.
- [ ] **Step 2: Run them and see them fail.** Expected: `ModuleNotFoundError:
  retrellysrag.storage.artifacts`.
- [ ] **Step 3: Implement** as the rules. The generator record is flattened into the columns
  of spec 02 section 5 (`parameters_json` as compact JSON).
- [ ] **Step 4: Run, lint, commit.** Commit: `M1 P1 task 15: Derived artifacts`.

### Task 16: Keyword index

**Files:**
- Create: `src/retrellysrag/storage/keyword.py`, `tests/storage/test_keyword.py`,
  `tests/storage/contracts/keyword_index_contract.py`
- Change: `src/retrellysrag/storage/__init__.py` (`KeywordIndex` added to `PROTOCOLS` and the
  default to the exports), `tests/storage/test_protocols.py` (`KeywordIndex` in
  `PROTOCOL_NAMES`, the default in the defaults map, the contract binding),
  `src/retrellysrag/storage/codes.py` (the notice `STO_KEYWORD_REBUILDING`, as spec 02's
  catalogue row: notice, not retryable, its message and hint)

**Interfaces:**
- Consumes: `ReadTxn`, `WriteTxn`, `SqliteCorpusStore` (M0); the `chunk_fts` table and the
  `corpus_meta.keyword_options` row of Task 4; `KeywordFields`, `KeywordFilters` and the
  `KeywordIndex` protocol of Task 5; `make_notice` (M0).
- Produces (the skeleton's signatures, plus the additions marked):
  ```python
  @dataclass(frozen=True)
  class KeywordOptions:                     # addition: the recorded options (STO-097)
      split_identifiers: bool; trigram: bool
  def recorded_options(txn: ReadTxn) -> KeywordOptions | None   # addition: corpus_meta.keyword_options;
                                                                # None when the row is missing (RR-3: counts as differing)
  REBUILD_STATE_KEY = "keyword_rebuild"     # addition: STO-283's progress row (Task 21 writes it)
  @dataclass(frozen=True)
  class RebuildOptions:                     # addition: the row's `options` (STO-283, RR-7)
      split_identifiers: bool; trigram: bool; lexical: bool
  @dataclass(frozen=True)
  class KeywordRebuild:                     # addition: the parsed row, keys of STO-283 (SR-14)
      chunk_seq_bound: int; artifact_seq_bound: int; covered_upto: int; options: RebuildOptions
      def dual_write(self, index_id: int) -> bool
          # index_id <= covered_upto, or a chunk id above chunk_seq_bound,
          # or an artifact id above ARTIFACT_INDEX_BASE + artifact_seq_bound
  def rebuild_state(txn: ReadTxn | WriteTxn) -> KeywordRebuild | None   # addition; None without the row
  def create_rebuild_tables(txn: WriteTxn, options: KeywordOptions) -> None
      # addition: drops any leftover chunk_fts_new and chunk_trgm_new, then creates chunk_fts_new
      # with chunk_fts's exact DDL and, when options.trigram, chunk_trgm_new with choice 1's exact
      # DDL (content = 'chunks', content_rowid = 'chunk_seq', column `text`, tokenize = 'trigram',
      # detail = none). The one source of that DDL: Task 21's first unit and the tests of
      # Tasks 10, 16 and 19 call it
  class SqliteKeywordIndex:                 # implements KeywordIndex
      def add(self, txn: WriteTxn, index_id: int, fields: KeywordFields, *, table: KeywordTable = "live") -> None
      def remove(self, txn: WriteTxn, index_ids: Iterable[int], *, table: KeywordTable = "live") -> None
      def search(self, txn: ReadTxn, expression: str, *, weights: tuple[float, float, float, float, float],
                 limit: int, filters: KeywordFilters | None = None,
                 notices: list[Notice] | None = None) -> list[tuple[int, float]]
      def trigram_search(self, txn: ReadTxn, substring: str, *, limit: int) -> list[int]
      def count(self, txn: ReadTxn) -> int
      def available(self, txn: ReadTxn) -> bool
  def split_identifiers(text: str) -> str
  ARTIFACT_INDEX_BASE = 2**62               # STO-108; an index id at or above it is an artifact's
  ```
  `create_rebuild_tables` takes `KeywordOptions` (the two table options); the row's `lexical`
  is Task 21's.
- Behaviour fixed here:
  - `add` writes one `chunk_fts` row with `rowid = index_id`; `ident` is
    `split_identifiers(heading + header + prefix + body)` when the **recorded**
    `split_identifiers` is true, else empty. When the recorded `trigram` is true and the id
    is a chunk's, it also writes the `chunk_trgm` row. `add` of an id that already has a row
    replaces it (delete, insert) in the same transaction, so a changed prefix replaces the row
    (STO-093). The configured `data.keyword.*` values are never read here (STO-097).
  - **Dual writes live in `add` and `remove`** (STO-283 as reviewed, SR-4). With
    `table="live"`, each call reads `rebuild_state(txn)`; when a row exists, every id whose
    `dual_write(index_id)` is true is also added to (or removed from) `chunk_fts_new` and,
    when the row's options say trigram, `chunk_trgm_new`, built with the row's `options`.
    So every caller (the indexing entry point, TIR-025; an artifact becoming or ceasing to be
    `valid`, STO-096; an accepted work item, STO-169; a replaced prefix, STO-093) gets the dual
    write without code of its own. Ids between `covered_upto` and the start bounds are left to
    the units. The remove side runs for every id whatever the options say, so no row outlives
    its entry; trigram deletes keep the old-text rule.
  - `table="rebuild"` (the rebuild's own units, Task 21): `add` and `remove`
    act on `chunk_fts_new` and, when the rebuild's options say trigram, `chunk_trgm_new`
    only, with `ident` and the trigram row decided by `rebuild_state(txn).options` (the
    configured values the rebuild started with), not by the recorded options. Without a
    `keyword_rebuild` row, `table="rebuild"` raises `RuntimeError` (a caller error). These
    writes, and the dual writes, need no epoch raise: no query reads the new tables before the
    swap. `rebuild_state` parses the JSON row `{"chunk_seq_bound", "artifact_seq_bound",
    "options": {"split_identifiers", "trigram", "lexical"}, "covered_upto"}` (SR-14).
  - `chunk_trgm` is external-content over `chunks` (choice 1). FTS5 requires the column name
    of an external-content table to match the content table's column, so the column is
    `text`, not `body` (probed on SQLite 3.53.1). Its row is deleted with the FTS5 `delete`
    command, passing the chunk's current text, before the chunk row goes; `remove` therefore
    runs before the caller deletes or changes `chunks.text`. The same holds for
    `chunk_trgm_new`.
  - **Which ids have a trigram row.** A chunk id has a `chunk_trgm` row exactly when it has a
    `chunk_fts` row and the table's options say trigram (`chunk_trgm_new` and
    `chunk_fts_new` likewise for `table="rebuild"`), because `add` writes both in one call
    and `remove` deletes both. The existence check of `add` (replace) and `remove` reads the
    contentless table (`SELECT rowid FROM chunk_fts WHERE rowid = ?`, or `chunk_fts_new`),
    never the external-content trigram table, whose rowid lookup reads `chunks` and so answers
    for every chunk (probed on SQLite 3.53.1). The FTS5 `delete` command on the trigram table
    is issued only for an id the contentless table holds, so it is never issued for a row
    that does not exist.
  - `search` runs `MATCH` with `bm25(chunk_fts, w1, ..., w5)`; the score returned is
    `-bm25`, so the list is best first and a higher score is better. Filters are joined in
    the same SQL statement (not applied after the `LIMIT`), so `limit` counts rows that pass:
    a chunk row passes `searchable_only` when it has a placement in a version with
    `searchable = 1` and `status = 'current'`, and passes `source_ids` when `chunks.source_id`
    is in the set; an artifact row (id at or above `ARTIFACT_INDEX_BASE`) passes when one of
    its `support` links names a chunk that passes. A malformed FTS5 expression raises
    `ValueError` (the caller, spec 04, builds expressions).
  - `trigram_search` issues exactly `SELECT t.rowid, c.text FROM chunk_trgm AS t JOIN chunks
    AS c ON c.chunk_seq = t.rowid WHERE t.text LIKE '%' || ? || '%' ORDER BY t.rowid`, with
    the substring bound unescaped and no `ESCAPE` clause: with `ESCAPE` the planner scans the
    whole table through the content table (choice 1's second probe). A `%` or `_` in the
    substring then acts as a wildcard, which only widens the match, so the rows are filtered
    after: a row is kept when its `chunks.text` contains the substring under ASCII case folding
    (both lowered with a table that maps only `A` to `Z`, as `LIKE` folds). The cursor is read
    row by row and closed once `limit` rows have passed, so the statement carries no `LIMIT`.
    FTS5's `MATCH` cannot be used: with `detail = none` a term longer than three characters is
    a phrase, which FTS5 refuses (probed 2026-11-29). With trigram off (recorded) it returns
    `[]`. **Refusal and filter** (STO-094 as reviewed, SR-5): a substring with no run of 3 or
    more characters free of `%` and `_` raises `ValueError` before any statement runs (a
    programming error; the caller uses `search` for such a term), because without that run
    the pattern reads every chunk through the content table; and a row is kept only when its
    chunk has a `chunk_fts` row (the statement joins `chunk_fts` on the rowid), so a chunk
    that is not indexed is never returned.
  - `available` is false while a migration's keyword rebuild is pending (STO-255): the
    `corpus_meta` row `keyword_rebuild_pending` exists (Task 4's runner writes it for a script
    declaring `-- rebuilds: chunk_fts`; Task 21's swap deletes it). While it is false,
    `search` returns `[]` without running `MATCH` and appends the notice
    `STO_KEYWORD_REBUILDING` to `notices` when given (STO-255 as reviewed, SR-15); P4's
    keyword leg passes the notice on.
  - A missing `keyword_options` row (RR-3: it counts as differing, so Task 21 enqueues a
    rebuild) makes `recorded_options` return `None`, and `add` then uses the options a new
    corpus records (`split_identifiers` true, `trigram` false) until the rebuild's swap
    writes the row.
  - `count` is `SELECT count(*) FROM chunk_fts`.
  - `add` and `remove` raise no epoch: they run inside the caller's transaction, which raises
    it with its own reason (`document`, `propagation` or `artifact`, STO-151); `chunk_fts` and
    `chunk_trgm` are visible tables, so a caller that forgets is rolled back by the guard.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_keyword.py`. Rows are seeded
  with direct SQL through `make_env` and `seed_document` (`tests/support/maint_fixtures.py`),
  so the file does not wait for Task 14.
  - `test_snake_case_is_one_token_and_phrases_work__STO_090`: body `json_decoder loads` is
    found by `json_decoder` and by the phrase `"json_decoder loads"`; the column query
    `body: json` finds nothing (the underscore keeps one token); the table's SQL in
    `sqlite_master` shows `tokenchars '_'` and `detail=full`.
  - `test_ident_column_filled_when_recorded_on__STO_091`: with recorded `split_identifiers`
    true, body `JSONDecoder` is found by `decoder` through `ident`; recorded false, it is not;
    weights `(1, 1, 1, 1, 0.5)` rank a chunk with `decoder` in `body` above one with it only in
    `ident`, and weights `(1, 1, 1, 0.1, 1)` reverse that order (the five weights are used per
    column).
  - `test_identifier_splitting__STO_092`: a table of cases: `HTTPServer` gives `http server`;
    `snake_case_name` gives `snake case name`; `parseJSON2Xml` gives `parse json xml`;
    `getResponse2` gives `get response` (the digit piece is one character, dropped); `x_y` gives
    nothing; `decoder` alone gives nothing (its only piece is itself); `HttpServer http_server`
    gives `http server` once (distinct pieces); identifiers are matched only by
    `[A-Za-z_][A-Za-z0-9_]*`, so `2fast` yields `fast` only from the match `fast`, and
    non-ASCII letters end a match.
  - `test_rows_follow_add_and_remove__STO_093`: `add` then `remove` of one id leaves
    `count` at 0; `add` twice for one id keeps one row and the second fields (a changed prefix
    replaces the row); `remove` of an id with no row changes nothing; `remove` inside a write
    whose body then raises leaves the row (one transaction). Then with recorded `trigram`
    true (the tables made by `create_rebuild_tables` and renamed as Task 21's swap renames
    them, `keyword_options` set to match): `add` of chunks 1, 2 and 3, `add` of 2 again,
    `remove` of 3, and `remove` of chunk 4, which has no row (its `chunks` row exists): the
    rowids of `chunk_trgm_docsize` and of `chunk_fts_docsize` both equal {1, 2}, and a spy on
    the statements sees no trigram `delete` command for chunk 4.
  - `test_fts5_contentless_delete_rename_and_trigram_like__STO_093__STO_094` (Review Focus 1,
    run on all three systems): on the bundled SQLite, contentless `chunk_fts` with
    `contentless_delete = 1` matches, then `DELETE FROM chunk_fts WHERE rowid = ?` removes the
    row so a later `MATCH` misses it; creating `chunk_fts_new`, dropping `chunk_fts` and
    renaming `chunk_fts_new` to `chunk_fts` in one `BEGIN IMMEDIATE` transaction commits and
    the renamed table answers `MATCH`; the external-content trigram table answers
    `LIKE '%SONDecodeErr%'`, and after the FTS5 `delete` command the `LIKE` misses.
    `EXPLAIN QUERY PLAN` of the exact statement `trigram_search` issues (taken from the module
    constant, with the substrings `SONDecodeErr` and `json_decode`) shows the `chunk_trgm`
    virtual-table index with a `LIKE` constraint (`INDEX 0:L0`), not a full scan (`INDEX 0:`);
    the same statement with `ESCAPE '\'` added is printed with its plan so each CI log records
    it. The test prints `sqlite_version()` so each CI log records it.
  - `test_trigram_table_written_and_searched__STO_094`: with recorded `trigram` true, `add`
    writes `chunk_trgm`; `trigram_search("SONDecodeErr")` finds the chunk; the match ignores
    ASCII case (`sondecodeerr` finds it) and a non-ASCII case variant (`É` against `é`) does
    not match, as with `LIKE`; a substring of two characters (`js`), and `a%b_c`, which has
    no run of 3 characters free of `%` and `_`, each raise `ValueError` and run no statement
    (a statement spy records none), while `abc%` is accepted (SR-5);
    `%` and `_` in the substring are literal (`json_decode` does not return a chunk holding
    only `jsonXdecode`, and `500%` does not return one holding only `5000`); a chunk that holds
    the substring but has no `chunk_fts` row (its `chunks` row exists, it is not indexed) is
    never returned (SR-5); with `limit=2` and
    five matching chunks two are returned, the first two by `chunk_seq`; `remove` deletes the
    trigram row before the chunk row goes, and
    deleting the chunk afterwards leaves no stale match; with recorded `trigram` false, no
    `chunk_trgm` table exists and `trigram_search` returns `[]`.
  - `test_search_returns_ids_and_scores_with_sql_filters__STO_095`: 50 chunks match; 45 are in
    a version with `searchable = 0` or a source outside `source_ids`; `limit=10` returns the 5
    that pass, best first, each `(chunk_seq, score)` with scores descending; with 20 passing,
    `limit=10` returns 10 (the filter runs before the limit); a superseded version's placement
    does not pass `searchable_only`; `filters=None` returns all.
  - `test_artifact_rows_under_index_ids__STO_096__STO_108`: an artifact row added under
    `2**62 + artifact_seq` with `heading` and `body` and the other columns empty is found by a
    body term; `remove` deletes it; under a `source_ids` filter it passes only when a
    `support` link names a chunk of a listed source; no `chunk_trgm` row is written for it.
  - `test_add_follows_recorded_not_configured_options__STO_097`: config has
    `data.keyword.split_identifiers = false` and `data.keyword.trigram = true`, the recorded
    options are `true` and `false`; `add` fills `ident` and writes no trigram row.
  - `test_keyword_writes_need_the_callers_epoch_raise__STO_093__STO_151`: `add` inside a write
    that raises no epoch is rolled back with `RuntimeError` and leaves no row; the same write
    raising `document` commits and `last_reason` is `document`.
  - `test_unavailable_while_migration_rebuild_pending__STO_255` (STO-255's test sentence,
    SR-15): with the `keyword_rebuild_pending` row present `available` is false, and `search`
    for a term an indexed chunk holds returns `[]` and appends exactly one
    `STO_KEYWORD_REBUILDING` notice to the given list (severity notice, not retryable, the
    catalogue's message); without the row `available` is true and the same search returns
    the chunk with no notice.
  - `test_missing_keyword_options_row_uses_new_corpus_options__STO_097`: with the
    `keyword_options` row deleted, `recorded_options` returns `None` and `add` fills `ident`
    and writes no trigram row.
  - `test_dual_writes_inside_add_and_remove__STO_283` (SR-4): with the tables of
    `create_rebuild_tables(txn, KeywordOptions(False, True))` and a `keyword_rebuild` row
    planted by SQL (`chunk_seq_bound` 10, `artifact_seq_bound` 2, `covered_upto` 4, options
    `split_identifiers` false, `trigram` true, `lexical` true) while the recorded options say
    `true` and `false`: plain `add` (`table="live"`) of chunks 3, 7 and 12 and of artifact
    `2**62 + 3` writes all four to `chunk_fts`, and to `chunk_fts_new` only 3, 12 and
    `2**62 + 3` (7 lies between `covered_upto` and the bound), the new rows with an empty
    `ident` and, for the chunks, a `chunk_trgm_new` row; a plain `remove` of 3 deletes it from
    both tables; without the row the same calls leave the new tables untouched. The writes
    commit with the caller's single `bump_epoch`.
  - `test_rebuild_table_writes_follow_the_rebuild_row__STO_283`: `create_rebuild_tables(txn,
    KeywordOptions(False, True))` creates `chunk_fts_new` with the same `sqlite_master` SQL as
    `chunk_fts` apart from the name, and `chunk_trgm_new` with choice 1's options; called
    again it drops and recreates both (a planted row is gone); with `trigram` false it creates
    no `chunk_trgm_new` and drops a leftover one. With those tables and a `keyword_rebuild` row planted by
    SQL (`chunk_seq_bound` 10, `artifact_seq_bound` 2, `covered_upto` 4, options
    `split_identifiers` false, `trigram` true, `lexical` true) while the recorded options say
    `true` and `false`: `add(...,
    table="rebuild")` writes `chunk_fts_new` with an empty `ident` and a `chunk_trgm_new` row,
    and leaves `chunk_fts` untouched; `remove(..., table="rebuild")` deletes both new rows
    (the trigram delete passes the chunk's text) and leaves `chunk_fts`; a `remove(...,
    table="rebuild")` of a chunk id with no row issues no trigram `delete`, and afterwards the
    rowids of `chunk_trgm_new_docsize` equal those of `chunk_fts_new_docsize` (the chunk ids
    added and not removed); `rebuild_state`
    returns the row and `dual_write` is true for 3, 4, 11 and `2**62 + 3`, false for 5, 10 and
    `2**62 + 2`; without the row `rebuild_state` is `None` and `table="rebuild"` raises
    `RuntimeError`; no epoch is raised by these writes and the write commits without
    `bump_epoch`.
  - The contract suite (STO-320, M1 part): class `KeywordIndexContract` in
    `tests/storage/contracts/keyword_index_contract.py`, bound to the default by
    `TestKeywordIndexDefault(KeywordIndexContract)` in `tests/storage/test_protocols.py`, so the
    M0 checks `test_protocols_live_in_storage_with_contract_suites__STO_320` and
    `test_every_contract_suite_is_bound_to_a_default__MST_040` cover it. Fixtures a binding provides:
    `keyword_index`; `writer` and `reader` (context-manager factories yielding the backend's
    write and read transactions); `seed(text, *, source_id, searchable) -> int` (a chunk the
    backend can index, returning its index id). Its tests, each also named with its ID:
    `test_contract_add_search_remove__STO_093`, `test_contract_scores_best_first__STO_095`,
    `test_contract_filters_before_limit__STO_095`, `test_contract_snake_case_token__STO_090`,
    `test_contract_artifact_index_ids__STO_096`, `test_contract_count_matches_rows__STO_093`,
    `test_contract_returns_no_third_party_types__STO_320` (every return is a list of tuples of
    `int` and `float`, or `int`, `bool`). A later backend reuses it with
    `from tests.storage.contracts.keyword_index_contract import KeywordIndexContract` and its
    own binding class providing the four fixtures. The M0 STO-320 test fails on `HEAD` once
    `KeywordIndex` is in `PROTOCOL_NAMES` and no contract module exists (shown in a scratch
    worktree).
- [ ] **Step 2: Run them and see them fail** (`uv run pytest tests/storage/test_keyword.py`:
  import error on `retrellysrag.storage.keyword`, then assertion failures once a stub exists);
  quote the run in the report. The Review Focus 1 test fails at its first assertion made
  through `SqliteKeywordIndex`; its direct SQL statements are the platform check and pass.
- [ ] **Step 3: Implement** `storage/keyword.py`: the SQL above; `split_identifiers` with one
  compiled pattern and the boundary regex `(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])|(?<=[A-Z])(?=[A-Z][a-z])`;
  `recorded_options` parses the JSON row and returns `None` for a missing row (RR-3); the
  notice through `make_notice("STO_KEYWORD_REBUILDING")` with the code added to
  `storage/codes.py`; no transaction opened, no commit, no epoch raise (the caller's,
  STO-151).
- [ ] **Step 4: Run (PASS) on 3.13 and 3.12, ruff, commit** `M1 P1 task 16: keyword index`.

### Task 17: Embeddings in SQLite

**Files:**
- Create: `src/retrellysrag/storage/embeddings.py`, `tests/storage/test_embeddings.py`,
  `tests/storage/contracts/vector_index_contract.py`
- Change: `src/retrellysrag/storage/__init__.py` (`VectorIndex` in `PROTOCOLS`),
  `tests/storage/test_protocols.py` (`VectorIndex` in `PROTOCOL_NAMES`, the default, the
  binding)

**Interfaces:**
- Consumes: `numpy` (Task 3); the `embedding_spaces` and `embeddings` tables (Task 4);
  `SpaceRecord`, `VectorRow`, `StoredVector`, `Coverage` and the `VectorIndex` protocol
  (Task 5); `SqliteCorpusStore`, `ReadTxn`, `WriteTxn`, `LeaseToken` (M0); `ConfigService`.
- Produces (skeleton signatures; the constructor and two keyword arguments are this task's):
  ```python
  class SqliteVectorIndex:                  # implements VectorIndex (SQLite part)
      def __init__(self, store: SqliteCorpusStore, cfg: ConfigService, corpus_dir: Path) -> None
      def ensure_space(self, txn: WriteTxn, fingerprint: str, dim: int, fingerprint_json: str) -> SpaceRecord
      def add(self, txn: WriteTxn, fingerprint: str, rows: Sequence[VectorRow], *,
              rejected: list[int] | None = None) -> list[int]       # embedding ids of the stored rows
      def find_vector(self, txn: ReadTxn, fingerprint: str, index_text_sha256: str) -> StoredVector | None
      def copy_vector(self, txn: WriteTxn, stored: StoredVector, index_id: int) -> int
      def get_vectors(self, txn: ReadTxn, fingerprint: str, index_ids: Iterable[int]) -> dict[int, bytes]
      def orphan(self, txn: WriteTxn, index_ids: Iterable[int]) -> int
      def wanting(self, txn: ReadTxn, fingerprint: str, *, limit: int) -> list[int]
      def coverage(self, txn: ReadTxn, fingerprint: str) -> Coverage
  INDEXABLE_ARTIFACT_KINDS = ("table_summary", "figure_description")   # TIR-029; later milestones add kinds
  ```
- Behaviour fixed here:
  - `VectorRow.vector` and every returned vector are little-endian float32 `bytes` of `dim`
    values (Global Constraints). `add` checks the length (`ValueError` naming the index id,
    which rolls the caller's transaction back), converts to float32, L2-normalizes in
    float32, and only then casts to the space's `db_dtype` (D-051). A vector with a
    non-finite value or a zero norm, before or after the cast, is not stored; its index id is
    appended to `rejected` when given (the embed job records it failed, STO-167).
  - `ensure_space` creates the first space `active` with `db_dtype` from `data.vectors.db_dtype`
    (fixed for the space's life), `file_name` null and `file_generation` 0; for an existing
    fingerprint it returns the row (a different `dim` raises `ValueError`); a second
    fingerprint while another space is `active` raises `RuntimeError` ("a second space is
    `build_beside`, M3"; STO-101, spec 02 section 21).
  - `add` for an index id with a non-orphan row deletes that row in the same transaction
    (STO-109). The unique index (`model_fingerprint`, `chunk_seq`) covers orphan rows, so
    `add` and `copy_vector` for a chunk that has an orphan row in the space (unindexed, then
    indexed again) **replace** it: the orphan is deleted and a new row inserted with a new
    `embedding_id`. An orphan is never revived (its `orphaned_at` cleared), because its id may
    sit at or below a vector file's `high_water` with its file row already tombstoned, and the
    chunk would then be in neither the file nor the delta (STO-120). `copy_vector` from a
    chunk's own orphan reads the vector first, then replaces.
  - `embedding_id` values are never reused (Task 4's `AUTOINCREMENT`), which the delta of
    STO-120 relies on.
  - `coverage` counts in the caller's snapshot: `indexed` (indexed chunks), `with_vector`
    (indexed chunks with a non-orphan row), `truncated`, `share`, `artifacts_indexed` (`valid`
    artifacts of `INDEXABLE_ARTIFACT_KINDS`), `artifacts_with_vector`; the file fields come
    from Task 18: until a file exists they are `file_rows = 0`, `file_live_rows = 0` and
    `delta_rows` = every non-orphan row (no file means every row is delta, STO-120).
  - No method opens a transaction, commits or raises the epoch. `embeddings` and
    `embedding_spaces` are visible tables (Task 4), so the caller raises it: `embeddings` for
    an embed batch, the caller's reason for an `orphan` call inside propagation, and `space`
    for the `ensure_space` that creates the first space (STO-101, STO-104, STO-151). Every
    space operation raises `space` (STO-151 as reviewed, SR-19): in P1 these are the creation
    here and Task 18's `delete_space`; activation, reopening and abort arrive with M3's
    `build_beside` and raise it then.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_embeddings.py`.
  - `test_vectors_normalized_then_cast__STO_100`: `[3, 4, 0, ...]` is stored as the float16
    little-endian bytes of `[0.6, 0.8, 0, ...]`; with `data.vectors.db_dtype = float32` the
    stored bytes are float32; a vector of values `1e5` (which overflows float16 if cast before
    normalizing) is stored finite; a vector holding `nan`, one holding `inf` and the zero
    vector get no row and their ids appear in `rejected`; the space's `db_dtype` does not
    change when the configured value changes later.
  - `test_space_rows_and_first_space_active__STO_101`: the first `ensure_space` gives `active`,
    the given `dim`, `file_generation` 0, `file_name` null, in a transaction raising `space`
    (without the raise the guard rolls it back with `RuntimeError`); a second call returns the
    same row;
    a different `dim` raises; a second fingerprint raises `RuntimeError`; exactly one space is
    `active`.
  - `test_find_and_copy_by_index_text_hash__STO_102`: `find_vector` returns the row with that
    fingerprint and hash, including an orphan; `copy_vector` inserts a row for another index id
    with the same vector bytes and hash; a copy inside a write whose body then raises leaves no
    row; a hash with no row gives `None`.
  - `test_orphaning_keeps_rows_for_reuse__STO_103`: `orphan` sets `orphaned_at` on the rows of
    every space for those ids and returns the count; the orphan is absent from `get_vectors`,
    `coverage.with_vector` and `wanting` counts the chunk again if it is still indexed;
    `find_vector` still returns it.
  - `test_embed_batch_is_one_fenced_transaction__STO_104`: a batch written as
    `store.write(name="embed_batch", lease=token, content=True)` with `bump_epoch(txn,
    "embeddings")` commits and `last_reason` is `embeddings`; without a lease the write raises
    `LeaseLost` and leaves no row; with a token of a lower generation than the fence it raises
    `LeaseLost` and leaves no row; a batch whose third row has the wrong length leaves none of
    its rows; a batch in a write that raises no epoch is rolled back with `RuntimeError`.
  - `test_coverage_and_wanting__STO_105`: with 10 indexed chunks, 6 embedded of which 2
    `truncated`, 1 orphan and 1 unindexed chunk: `coverage` gives `indexed = 10`,
    `with_vector = 6`, `truncated = 2`, `share = 0.6`, `delta_rows = 6`, `file_rows = 0`;
    `wanting(limit=10)` returns the 4 ids in `chunk_seq` order, and an authorizer installed on
    the store's connection records no read of the column `embeddings.vector` while `wanting`
    and `coverage` run.
  - `test_get_vectors_returns_float32_and_omits_missing__STO_106`: returns the stored values
    as float32 bytes (equal to `float32(float16 value)` for a float16 space); ids with no row
    or only an orphan row are absent from the result; nothing is embedded or computed for them.
  - `test_artifact_index_ids__STO_108`: rows under `2**62 + artifact_seq` are stored, found,
    copied and returned like a chunk's; `coverage` counts them in `artifacts_indexed` and
    `artifacts_with_vector`, not in `indexed`; an artifact that stops being `valid` is orphaned
    by `orphan` like a chunk.
  - `test_reindexed_chunk_replaces_its_orphan_row__STO_103__STO_109`: chunk 5 has an orphan
    row (unindexed earlier); `add` for 5 succeeds (no unique-constraint error), leaves one row
    for 5 in the space, non-orphan, with an `embedding_id` above every earlier id; the same
    holds when `copy_vector` copies 5's own orphan back to 5 (same vector bytes, new id).
  - `test_add_replaces_and_old_vector_serves_until_commit__STO_109`: with a row for id 7, a
    reader snapshot opened before the replacing `add` commits still gets the old vector from
    `get_vectors`; after the commit the new one; one non-orphan row exists for id 7 and the old
    `embedding_id` is gone.
  - The `VectorIndex` contract suite, SQLite part (STO-320): class `VectorIndexContract` in
    `tests/storage/contracts/vector_index_contract.py`, bound by `TestVectorIndexDefault` in
    `tests/storage/test_protocols.py`.
    Fixtures: `vector_index`, `writer`, `reader`, `seed(n) -> list[int]` (indexed chunks).
    Tests: `test_contract_add_get_roundtrip__STO_106`,
    `test_contract_normalized_cosine__STO_100`, `test_contract_orphan_hides__STO_103`,
    `test_contract_find_copy__STO_102`, `test_contract_replace__STO_109`,
    `test_contract_bytes_only__STO_320` (vectors cross as `bytes`; no NumPy type in any
    return). Task 18 adds the search part to the same class. A later backend imports
    `VectorIndexContract` from that module and binds its own fixtures.
- [ ] **Step 2: Run them and see them fail** (import error, then assertions); quote the run.
- [ ] **Step 3: Implement** `storage/embeddings.py`. NumPy is imported here and in
  `vecfile.py` only. Each query reads by the indexes of section 5 (`(model_fingerprint,
  chunk_seq)` unique, `(model_fingerprint, index_text_sha256)`, `orphaned_at`). Conversion:
  `np.frombuffer(b, "<f4")`, normalize, `astype("<f2")` or `"<f4"`, `.tobytes()`.
- [ ] **Step 4: Run (PASS) on 3.13 and 3.12, ruff, commit**
  `M1 P1 task 17: embeddings in SQLite`.

### Task 18: Vector files and exact search

**Files:**
- Create: `src/retrellysrag/storage/vecfile.py`, `tests/storage/test_vecfile.py`,
  `tests/support/vec_writer.py`
- Change: `src/retrellysrag/storage/embeddings.py` (the five Task 18 methods of
  `SqliteVectorIndex` delegate to `vecfile`; `coverage` fills the file fields),
  `tests/storage/contracts/vector_index_contract.py` (the search part of the suite)
- Wave 4, after Task 8 (the lease predicates, `on_os_lock` and `before_lock_release`) and
  Task 17, and after review units R5 and R6

**Interfaces:**
- Consumes: Task 17; `fsync_file`, `fsync_dir`, `replace_with_retry` (`storage/durable.py`);
  `SqliteJobQueue.enqueue` (M0, any process); `storage_error`, `is_disk_full`
  (`storage/sqlite.py`); `RebuildReport`, `DeleteSpaceReport`, `GenerationSweep` (Task 5);
  from Task 8, `os_lock_held(token) -> bool`, `file_writes_allowed(token) -> bool`,
  `run_due_os_lock_hooks(token) -> bool` and the list `before_lock_release` in
  `storage/lease.py`.
- Produces:
  ```python
  # on SqliteVectorIndex (skeleton signatures; `notices` is the keyword argument Task 5 adds)
  def publish(self, lease: LeaseToken, fingerprint: str) -> None
  def tombstone(self, lease: LeaseToken, fingerprint: str, index_ids: Iterable[int]) -> None
  def search_dense(self, txn: ReadTxn, fingerprint: str, query: bytes, k: int,
                   allowed: frozenset[int] | None = None, *, notices: list[Notice] | None = None) -> list[tuple[int, float]]
  def rebuild(self, lease: LeaseToken, fingerprint: str, *, compact: bool = False) -> RebuildReport
  def delete_space(self, lease: LeaseToken, fingerprint: str) -> DeleteSpaceReport
  def tombstone_stale(self, lease: LeaseToken, fingerprint: str) -> int     # delegates to tombstone_stale_ids (SR-26)
  def sweep_leftovers(self, lease: LeaseToken) -> GenerationSweep            # delegates to vecfile.sweep_leftovers (SR-26)
  # storage/vecfile.py
  HEADER_BYTES = 4096; MAGIC = b"RTRVEC01"; SEQ_TRIES = 100
  class FileWritesStopped(Exception): ...   # internal: a rebuild attempt stopped because the
                                            # process no longer holds worker.lock (RR-5); Task 21 requeues
  @dataclass(frozen=True) class VecHeader: dim: int; capacity_rows: int; generation: int
      corpus_uid: str; fingerprint: str; ids_offset: int
  @dataclass(frozen=True) class Counters: row_count: int; live_count: int; high_water: int; epoch: int; seq: int
  # GenerationSweep is Task 5's value type in storage/protocols.py
  @dataclass(frozen=True) class FileState: fingerprint: str; file_name: str | None; seq_odd: bool; valid: bool
  def vec_file_name(fingerprint: str, generation: int) -> str            # "<fp>.<g>.vec", unchanged (STO-113)
  def read_counters(view: memoryview, *, tries: int = SEQ_TRIES) -> Counters | None   # the seq protocol
  def file_state(store: SqliteCorpusStore, fingerprint: str) -> FileState              # odd seq, header validity
  def tombstone_stale_ids(store: SqliteCorpusStore, lease: LeaseToken, fingerprint: str) -> int   # STO-115, lease start
  def sweep_below_current(store: SqliteCorpusStore) -> GenerationSweep                  # no worker.lock (STO-116); collect_orphans runs it under the lease
  def sweep_leftovers(store: SqliteCorpusStore, lease: LeaseToken) -> GenerationSweep   # lock holder (STO-116)
  class VectorFileCache:   # one per process; LRU of hardware.max_open_vector_files mappings (STO-123)
      def open_count(self) -> int
  CACHE: VectorFileCache
  def on_epoch_change(corpus_uid: str, old: EpochState, new: EpochState) -> None   # EpochWatch callback (Task 23 registers)
  def forget_corpus(corpus_uid: str) -> None                                        # relocation (Task 23 calls)
  def vector_file_checks(store: SqliteCorpusStore, lease: LeaseToken) -> VectorCheckReport   # Task 21 registers on on_os_lock
  @dataclass(frozen=True) class VectorCheckReport: enqueued: tuple[str, ...]; tombstoned: int; appended: int
      removed: tuple[str, ...]; kept: tuple[str, ...]
  def write_lock(corpus_uid: str) -> threading.Lock                     # the per-corpus file-write lock of this process
  def hold_writes_for_release(token: LeaseToken) -> AbstractContextManager[None]   # appended to lease.before_lock_release at import
  def enqueue_rebuild(store: SqliteCorpusStore, fingerprint: str, *, compact: bool = False) -> str | None
      # one rebuild_vector_file unless one for the fingerprint is queued, running or paused; the job id or None
  # storage/jobs.py (M0 file; these three names only)
  PRIORITY_NORMAL = 0; PRIORITY_BACKGROUND = -10          # the names of spec 02 section 12
  def row_estimate(rows: int, batch_rows: int) -> dict     # {"items": ceil(rows / batch_rows), "rows": rows, "basis": "row_count"}
  ```
- Behaviour fixed here:
  - **Layout and names** are spec 02 section 8 as written: `vectors/<fp>.<generation>.vec`,
    the 4,096-byte header of the table, no added field. A reader checks `magic`,
    `format_version`, `header_bytes`, `dtype = 1`, `static_crc32`, `corpus_uid`,
    `fingerprint`, and that `generation` equals the file name's and the space row's
    `file_generation`; any mismatch is `STO_VECTOR_FILE_INVALID` (a notice into `notices`),
    search uses the SQLite rows (STO-125) and one `rebuild_vector_file` job is enqueued
    unless one for that fingerprint is already `queued` or `running`.
  - **Which file.** A search reads `file_name` and `file_generation` of the space row in its
    snapshot and maps that file; a new generation maps the new file and closes the old one in
    this process's cache (STO-116). `on_epoch_change` marks every mapping of the corpus to be
    rechecked against the space row at its next search (no file is opened or closed in the
    callback, so it is cheap on the query path, STO-153); `forget_corpus` unmaps and closes every
    mapping and file handle of the corpus at once (relocation, STO-155), and the next search maps
    the file at the corpus's current path.
  - **`vector_file_checks`** are the vector part of acquire step 6, run once when the holder
    first holds `worker.lock`: per space with a file, an odd `seq` or an invalid header enqueues
    one `rebuild_vector_file` (STO-111, STO-110); `tombstone_stale_ids` (STO-115); a compacting
    rebuild is enqueued when tombstones pass `compact_tombstone_pct`; `sweep_leftovers`
    (STO-116); then the delta is appended (an append as `publish` makes it) to each file that
    is valid, has an even `seq` and has room, so rows a holder committed while it lacked the
    lock reach the file (acquire step 6 as reviewed, SR-1); a file without room is skipped and
    one rebuild enqueued (STO-112). The function lives here because it is vector-file logic;
    Task 21 registers it on Task 8's `WorkerLease.on_os_lock` list. It runs on the thread that
    calls it: the acquiring thread at step 6, or the runner thread through Task 8's
    `run_due_os_lock_hooks` after a heartbeat-time take (RR-4); the heartbeat thread never
    runs it.
  - **Counters** are read only through `read_counters`: `seq`, then the four counters, then
    `seq`; accepted only when both reads are equal and even; up to `SEQ_TRIES` attempts, then
    `None`, which search treats as an unusable file (SQLite rows, the notice, a rebuild
    queued; STO-111).
  - **Who writes files (choice 2).** `publish`, `tombstone`, `rebuild` and `delete_space`'s
    file removal write only when `file_writes_allowed(lease)` is true: the process holds the
    lease **and** `worker.lock`, and the `on_os_lock` hooks have returned since it got the lock
    (Task 8 sets it). Before deciding, each of them calls `run_due_os_lock_hooks(lease)` on
    its own thread, so checks a heartbeat made due run before the first vector-file write
    (STO-111, RR-4); the checks append through the internal append step, never through
    `publish`, so the call does not recurse. Otherwise they write no file and
    return: the rows are served from the delta (STO-120) and rows that should be tombstoned
    are dropped at confirmation (STO-117). `tombstone_stale_ids`, `sweep_leftovers` and the
    delta append of `vector_file_checks`, which are those checks, need only
    `os_lock_held(lease)`. Which operations need `worker.lock` (SR-2): creating, appending to,
    tombstoning, rebuilding or renaming a file, and removing a file at or above its space's
    current generation or a `*.vec.*.tmp`; removing a generation below the current one does
    not.
  - **The write lock and the re-check (STO-343).** `write_lock(corpus_uid)` is a per-corpus
    `threading.Lock` of this process; it serializes file writes of one process (the checks may
    run on a lease thread while the runner publishes) and keeps `worker.lock` held during a
    mutation. Each mutation step runs as: `store.fence_check(lease)` (STO-197, STO-198,
    outside the lock); take `write_lock`; re-check `os_lock_held(lease)` (false: release the
    lock and write nothing, not an error); the seam `_before_file_write()`; the mutation;
    release. A mutation step is one of: the rows, ids and counters of one append; one
    tombstone (its `-1` writes and `live_count`); one rename; one unlink (a rebuild's removal
    of its own `.tmp` on error included). The lock is held per step, never across a whole
    rebuild: the batches into a rebuild's own uniquely named `.tmp` file (see `rebuild`) take
    no lock, because no reader or successor ever opens that file, but each batch is preceded
    by an `os_lock_held(lease)` re-check; its rename takes the lock. `hold_writes_for_release`
    takes `write_lock(token.corpus_uid)` and releases it on exit; `vecfile` appends it to
    Task 8's `before_lock_release` once at import, so `_drop` and `release` never free
    `worker.lock` while a step runs. No step calls into the lease except `os_lock_held`. The
    rule covers the holder's writes (`publish`, `tombstone`, `rebuild`, `delete_space`'s file
    removal, `tombstone_stale_ids`, `sweep_leftovers`); `sweep_below_current`, which removes
    only files below the current generation and needs no `worker.lock` (STO-116; it runs
    inside `collect_orphans`, a job under the lease, STO-282), takes no write lock and makes
    no re-check.
  - **Append** (STO-111): ordinary file I/O, never the mapping: rows, then ids, then
    `seq + 1` at 160, the 32-byte counters at 128, `seq + 2` at 160. Tombstone: `-1` in the
    id array, then `live_count` published the same way.
  - **`publish`** reads, in one read transaction, every non-orphan row of the space with
    `embedding_id` above the file's `high_water`, in `embedding_id` order (the whole delta,
    including rows the delta served while no file write was allowed, so no row falls below
    the new `high_water` without being in the file; STO-111 and STO-120 as reviewed, SR-1),
    converts them to float32 once and appends them. It writes
    nothing when writes are not allowed, `seq` is odd, or the file is invalid. It enqueues one
    `rebuild_vector_file` job (STO-113) when there is no file and the space has at least
    `data.vectors.sqlite_scan_rows` non-orphan rows, or the append would pass `capacity_rows`
    (STO-112).
  - **`tombstone`** enqueues one compacting `rebuild_vector_file` (`{"compact": true}`) when
    tombstoned rows pass `data.vectors.compact_tombstone_pct` of `row_count` (STO-114).
  - **`rebuild`** (STO-113, with Task 1's per-attempt names): the attempt's own file
    `vectors/<fp>.<g+1>.vec.<lease generation>-<8 random hex>.tmp` (`secrets.token_hex(4)`),
    created with `O_EXCL` and written through one handle opened once and kept until the
    attempt ends; a successor never opens another attempt's file. It is sized at the STO-112
    capacity (live rows plus the `wanting` count, `headroom_pct`, at least 4,096); rows are
    read in batches of `data.vectors.rebuild_batch_rows` by `embedding_id` (STO-104);
    `high_water` = the largest `embedding_id` of the space in the read snapshot. Before each
    batch is written (the seam `_between_batches()` runs first, then the re-check),
    `os_lock_held(lease)` is re-checked; a false re-check stops the attempt: it closes its
    handle, leaves the file for the lock holder's `sweep_leftovers`, and raises
    `FileWritesStopped` (RR-5; Task 21's handler returns the job to `queued` with no failure
    counted).
    Then header, `fsync_file`, and the rename of that file to `<fp>.<g+1>.vec` with
    `replace_with_retry` as a mutation step (write lock and re-check; a false re-check refuses
    the rename and leaves the `.tmp`), `fsync_dir` on POSIX, then one fenced write
    (`exempt="swap"`) that sets `file_name` and `file_generation` and raises the epoch with
    reason `generation`. On an error the attempt closes its handle and removes its own `.tmp`
    as a mutation step (never another attempt's). `compact=True` is recorded in the report
    (every rebuild copies only non-orphan rows). A `LeaseLost` at the swap leaves a file
    numbered above the current generation, which the next lock holder's `sweep_leftovers`
    removes (STO-116).
  - **Exact search** (`search_dense`), in the caller's read transaction:
    1. read the space row; with no `file_name`, an unusable file, or fewer than
       `data.vectors.sqlite_scan_rows` non-orphan rows, score the SQLite rows in batches of
       `data.vectors.search_block_rows` (STO-125) and go to step 6;
    2. normalize the query in float32 (a zero or non-finite query raises `ValueError`);
    3. for blocks of `search_block_rows` rows up to `row_count`: `block @ q` on the mapped
       float32 matrix (no copy, no conversion), rows whose id is -1 or not in `allowed`
       (`numpy.isin`) set to minus infinity, merged into a running top `k' = 2k + 10`;
    4. score the delta (STO-120) the same way;
    5. **confirm and rescore** against SQLite (STO-117): a file candidate's index id must have
       a non-orphan row of the fingerprint; when that row's `embedding_id` is above the file's
       `high_water` the file candidate is dropped (the delta holds the current vector,
       STO-109); every survivor is rescored from its SQLite vector and candidates are merged by
       index id. Let `c` be the lowest file score among the `k'` taken. The result is exact
       when at least `k` distinct confirmed candidates score at or above `c`, or when every
       row was taken; otherwise repeat step 3 with `k'` doubled, up to 3 times, then use the
       SQLite scan. Tombstones lag in normal operation (between a commit and its
       `tombstone`), so this holds whoever writes the file;
    6. return the top `k` `(index_id, score)`, descending.
  - **Collectors.** `sweep_below_current` deletes, without `worker.lock`, a file of a space whose
    generation is below that space's `file_generation` read in a committed snapshot, and
    `*.vec` files of no space row; a Windows sharing error keeps the file, lists it in `kept`
    and logs at warning (retried at the next collection). `sweep_leftovers` (lock holder,
    after `fence_check`) also deletes files numbered above the current generation and every
    `*.vec.*.tmp` file of the vectors directory it can (each an unlink step); a Windows sharing
    error (another attempt's handle still open) keeps the file, lists it in `kept` and is
    retried at the next sweep.
  - **`hardware.search_threads`** is registered by Task 5 and not applied here: BLAS runs with
    its default threads in P1; P6's entry points set the BLAS thread variables before NumPy is
    first imported (coordinator ruling). STO-122's latency figure is a P7 benchmark.
  - **Errors.** `STO_DISK_FULL` (or `OSError` with `ENOSPC`) during an append or tombstone: no
    counter is published, the error is logged at error and swallowed by `publish` and
    `tombstone`, the batch stays committed, the next `publish` retries, reads use the delta
    meanwhile. Any other `OSError` during an append or tombstone (EIO, a Windows lock
    violation): logged at error with the corpus, the fingerprint and the error number, the rest
    of that publish is skipped (no further write, so a failure before `seq + 1` leaves the
    counters as they were and one after it leaves `seq` odd), the delta serves, and the next
    `vector_file_checks` (the next time a holder takes `worker.lock`) enqueues the rebuild of a
    file whose `seq` it finds odd; readers treat an odd `seq` as unusable meanwhile (STO-111).
    During `rebuild`: the `.tmp` file is removed and `STO_DISK_FULL` raised (Task 21's job
    pauses). Writes not allowed (no OS lock): no write, not an error.
  - **Enqueues** (TIR-028). Every `rebuild_vector_file` job (from a search, `publish`,
    `tombstone` or `vector_file_checks`) goes through `enqueue_rebuild`: cost class `free`,
    priority `PRIORITY_BACKGROUND` (-10), estimate `row_estimate(rows, rebuild_batch_rows)`
    with `rows` the space's non-orphan `embeddings` rows counted in the caller's snapshot
    (`rebuild_batch_rows` is 50,000 `[CAL]`), parameters `{"fingerprint", "compact"}`. Any
    process may call it (STO-160).
  - **`delete_space`** refuses the `active` space (`ValueError`), deletes the `embeddings` rows
    in batches of `rebuild_batch_rows` (one fenced write each, epoch reason `space`), then
    the space row in a fenced write, then its files when writes are allowed (otherwise
    `sweep_below_current` of a later collection removes them, since no space row names them).
  - **Epoch reasons** (the M1 visible set of Task 4 includes `embeddings` and
    `embedding_spaces`): the swap raises `generation`; `delete_space`'s row deletions raise
    `space` (Task 1 adds "a space deleted (STO-107)" to STO-151's `space` row);
    `tombstone_stale_ids`, `publish` and `tombstone` write no
    table. Each test that writes these tables does so in a transaction that raises the stated
    reason, and one test checks a swap without the raise is rolled back.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_vecfile.py`. Unless a test
  says otherwise, `data.vectors.sqlite_scan_rows = 0` (so a file is used), `dim = 32`, the
  test's lease predicates report the lock held and the checks run, and the brute-force
  reference is NumPy over `float32(stored value)` of every non-orphan row.
  `tests/support/vec_writer.py` is the child process: `append-loop <file> <n>` (an in-place
  writer of the publish protocol whose four counters always carry one value `v`, with row
  `i` and id `i` written before the counters), `read-loop <file> <n>` (maps the file and checks
  every accepted read), `hold <file>` (maps it, prints `mapped` and the rows' SHA-256, prints
  it again on each line read), `publish-stall <data home> <corpus uid>` (acquires the lease
  through a real `WorkerLease` with `heartbeat_s=1`, `lapse_s=3`, commits one embeddings batch,
  runs `publish` with `_before_file_write` replaced to print `at-write` and block on standard
  input, then reports `appended` with the highest `embedding_id` written, and answers
  `write` with a fenced content write's result and `lost?` with whether its lease was found
  lost, from a reader thread that keeps answering while the runner blocks), `rebuild-stall
  <data home> <corpus uid>` (as `publish-stall`, but runs `rebuild` with `_between_batches`
  replaced to print `between` and its `.tmp` path after the first batch and block on standard
  input, wraps `os.replace` and `replace_with_retry` in a spy, then reports `stopped` on
  `FileWritesStopped` or `renamed`, and answers `lost?` and `renames?`).
  - `test_header_layout__STO_110`: a built file has every field at the offsets of the table,
    `ids_offset` a multiple of 4,096, length `ids_offset + capacity_rows * 8`, `static_crc32`
    over bytes 0 to 75, and the name `<fp>.<generation>.vec`.
  - `test_invalid_header_falls_back_and_queues_one_rebuild__STO_110`: for each of a wrong
    `magic`, a bad CRC, another `corpus_uid`, another fingerprint and a header generation that
    disagrees with the space row, `search_dense` returns the brute-force result, adds
    `STO_VECTOR_FILE_INVALID`, and after two searches exactly one `rebuild_vector_file` job is
    `queued`, with cost class `free`, priority -10 and `estimate_json` equal to
    `row_estimate(<non-orphan rows>, rebuild_batch_rows)` (TIR-028).
  - `test_seq_protocol_never_accepts_mixed_counters__STO_111` (marked `slow`): `append-loop`
    writes 100,000 publications while `read-loop` reads; no accepted read has four counters
    that differ, and for every accepted `row_count = v` the ids of rows `0 .. v-1` read through
    the mapping are already written (open point 6 (a)); the reader prints its accepted and
    retried counts so each CI log records them; both trees are stopped in `finally`.
  - `test_writer_killed_between_publishing_writes_leaves_seq_odd__STO_111`: a child running
    `publish` with `_write_counters` replaced to print `odd` after the first publishing write
    and block is killed (tree) after `odd`; the file's `seq` is odd; `read_counters` returns
    `None` after 100 tries; `search_dense` returns the brute-force result with
    `STO_VECTOR_FILE_INVALID`. (The rebuild by the next lock holder is Task 21's test.)
  - `test_append_disk_full_retried_at_next_publish__STO_111__STO_288`: an `OSError(ENOSPC)`
    from the row write leaves the counters as they were and the batch committed; search still
    returns the new rows (delta); the next `publish` appends them and the delta is empty.
  - `test_append_io_error_skips_the_publish__STO_111__STO_115`: an `OSError(EIO)` from the row
    write of an append: one error log line names the corpus and the error number, the counters
    are unchanged, the batch stays committed and search returns the new rows from the delta;
    an `OSError(EIO)` from the `seq + 2` write leaves `seq` odd, `publish` and `tombstone`
    afterwards write nothing, search falls back to the SQLite rows with
    `STO_VECTOR_FILE_INVALID`, and `vector_file_checks` then enqueues one
    `rebuild_vector_file`; the same from a tombstone's `-1` write leaves `live_count` as it was
    and confirmation still drops the row (STO-117).
  - `test_append_after_commit_and_counters_last__STO_111`: `publish` before the batch commits
    appends nothing; after the commit it appends exactly the new rows; `row_count`,
    `live_count`, `high_water` and `epoch` equal the committed state; `seq` is even and raised
    by 2.
  - `test_capacity_fixed_and_next_generation_on_overflow__STO_112`: a first build of 100 live
    rows and 50 wanting has `capacity_rows = 4096`; one of 5,000 live and 1,000 wanting has
    `ceil(6000 * 1.1) = 6600`; filling the file to capacity and committing one more row makes
    `publish` append nothing and enqueue one rebuild; the file's length never changes within a
    generation.
  - `test_rebuild_from_sqlite_reproduces_vectors__STO_113__STO_104`: the rebuilt rows equal
    `float32(stored float16)` byte for byte; rows are read in batches of `rebuild_batch_rows`
    (7 for the test; a spy counts `ceil(rows / 7)` batch reads); the old generation's bytes
    are unchanged; `fsync_file` was called on the new file before the rename; the swap raised
    the epoch with reason `generation`; a rebuild made to raise after the rename leaves a file
    numbered above the current generation that search does not map.
  - `test_compaction_copies_live_rows__STO_114`: tombstoning 25 % of rows enqueues one
    compacting rebuild (parameters `{"fingerprint": ..., "compact": true}`, cost class `free`,
    priority -10, the row estimate); `rebuild(compact=True)` gives `row_count == live_count ==` the
    non-orphan rows; results are unchanged.
  - `test_tombstone_after_commit_and_stale_ids__STO_115`: after the commit that orphaned ids 3
    and 4, `tombstone` writes -1 at their rows and lowers `live_count` by 2 with an even `seq`;
    ids not in the file change nothing; tombstoned rows never appear in results even with the
    confirmation step replaced by a pass-through; `tombstone_stale_ids` on a file whose id
    array holds ids without a non-orphan row (a crash before `tombstone`) writes -1 for exactly
    those and returns their count.
  - `test_mapped_generation_unlink_by_platform__STO_116` (Review Focus 3, no skip): `hold`
    maps generation 1 and prints its digest; the holder rebuilds generation 2 and commits; on
    POSIX `sweep_below_current` removes generation 1 and `hold`, asked again, prints the same
    digest; on Windows the sweep lists generation 1 in `kept` with a warning, `hold` prints the
    same digest, and after `hold` is stopped the next sweep removes it. In both branches
    `sweep_below_current` never removes a file numbered above the current generation (only
    `sweep_leftovers` does), and a search in the test process maps generation 2 and closes
    generation 1.
  - `test_candidates_confirmed_and_rescored__STO_117`: a file row whose SQLite row is orphaned
    but not yet tombstoned is dropped; a file row whose SQLite row was deleted (the file ahead
    of SQLite) is dropped; a replaced vector (STO-109) whose new row is in the delta is scored
    with the new value only; a file holding two rows for one id (a missed tombstone followed
    by a later publish) returns the id once with its SQLite score; with 30 stale file rows
    scoring above every live row and `k = 10`, the result still equals brute force (the repeat
    condition of step 5).
  - `test_delta_scored_and_large_delta_notice__STO_120`: rows committed after the last publish
    are returned with exact scores; with `delta_max_rows = 5` and 6 delta rows search adds
    `STO_VECTOR_DELTA_LARGE` and one `rebuild_vector_file` job is queued after two searches;
    after deleting the space's highest `embedding_id` row (as collection does) and adding a
    row, the new row's id is above the old maximum and the delta returns it.
  - `test_exact_search_equals_brute_force__STO_121`: 3,000 random unit vectors, 25 random
    queries, `k` in `{1, 10, 100}`, with and without an `allowed` set of 5 % of ids: ids and
    order equal the brute-force top `k`, scores within `1e-5`; repeated after an append of 500
    rows (delta, then published), after tombstoning 300, and after a generation swap; an
    `allowed` set smaller than `k` returns all of it.
  - `test_matrix_float32_never_converted_per_query__STO_122`: the mapped matrix has dtype
    float32 and the file stores 4 bytes per value; over a 100,000 x 64 file the `tracemalloc`
    peak during one `search_dense` stays below 10 % of the matrix size (no per-query copy or
    cast); a header with `dtype = 2` is `STO_VECTOR_FILE_INVALID`.
  - `test_open_vector_files_lru__STO_123`: with `hardware.max_open_vector_files = 2`, searching
    three corpora leaves `open_count() == 2` and the least recently searched one unmapped;
    searching it again maps it.
  - `test_sqlite_scan_without_usable_file__STO_125`: with no file, and with the default
    `sqlite_scan_rows` (20,000) and 3,000 rows, search equals brute force and maps nothing;
    `publish` with no file and fewer rows than `sqlite_scan_rows` enqueues no rebuild.
  - `test_delete_space__STO_107`: deleting the `active` space raises; a `retired` space (state
    set by SQL, since `activate_space` is M3) loses its `embeddings` rows in batches, its row
    and its files; the report lists rows and files.
  - STO-343 under choice 2, five tests with real lease processes (`heartbeat_s=1`,
    `lapse_s=3`; every child tree stopped in `finally`; waits are `wait_for` on the registry
    row or a child's line, 30 s limits):
    - `test_holder_without_os_lock_writes_no_file__STO_343__STO_230` (a; STO-230's M1 part:
      only the process that holds `worker.lock` writes a vector file): child A acquires (with the
      lock), builds a file and is suspended (tree); after the lapse the test process's
      `WorkerLease` B acquires at step 5 (`holds_os_lock = 0`); B commits a batch and orphans
      two filed ids; B's `publish` and `tombstone` write nothing (the file's SHA-256 is
      unchanged and no `.tmp` appears in `vectors/`); `search_dense` equals brute force over
      B's committed rows (new rows from the delta, orphaned ones dropped).
    - `test_holder_gets_lock_at_heartbeat_then_checks_then_publishes__STO_343__STO_111` (b;
      STO-111's test sentence, SR-1, RR-4): as (a), with `vector_file_checks` and a recording
      hook appended to B's `on_os_lock` list, then the test kills A's tree; within 30 s B's
      heartbeat holds `worker.lock` and the registry row shows `holds_os_lock = 1`, while no
      check has run yet on the heartbeat thread; B's runner (the test thread calling
      `publish`) runs the checks first: the recording hook's call precedes the first file
      write (a spy on `_before_file_write` records order, and the thread is the test's);
      after the checks the file's `row_count` covers every row B committed while it lacked the
      lock, its `high_water` is the space's highest `embedding_id`, and the delta is empty,
      before any further `publish`; the two filed ids are tombstoned by the stale-id check;
      results still equal brute force.
    - `test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195` (c; STO-195's
      M1 part: the stalled first holder appends no row it did not commit before the
      successor's raise, and the successor writes no vector file until it holds the lock): child A runs
      `publish-stall` and prints `at-write` (its batch committed, the fence and lock checks
      passed); the test suspends A's tree; after the lapse B acquires without the lock, commits
      a second batch and orphans some of A's rows; the test resumes A (without sending `go`)
      and waits (`wait_for`, 30 s) until A answers `lost?` with true (its heartbeat found the
      row taken and `_drop` is waiting on the write lock A's runner holds); a `lock_proc` child
      polled every 0.2 s for `3 * heartbeat_s` cannot take `worker.lock` meanwhile; the test
      then sends `go`: A appends only rows with `embedding_id` up to its own batch's highest
      (it reports `appended`), the `lock_proc` child takes `worker.lock` once A has reported
      `appended` (`wait_for`, 15 s), and A's next `write` returns `LeaseLost`; B's `search_dense` equals
      brute force over B's committed state (A's rows from the file, B's from the delta, the
      orphans dropped); B then gets the lock at a heartbeat and its checks append exactly
      B's rows after A's.
    - `test_lock_not_freed_during_a_file_write__STO_343__STO_198` (d; STO-198's M1 part: the
      check repeated under the file-write lock, and the lock never freed during a mutation): a `WorkerLease` A in this
      process holds the lease and `worker.lock` (step 3) with a built file. A stand-in writer
      thread takes `write_lock(uid)`, re-checks `os_lock_held` (true), and blocks on an event
      inside the lock. The test moves the registry row to another holder and generation (as a
      successor's takeover would); A's heartbeat finds zero rows and runs `_drop`. Then:
      `os_lock_held(token)` is False within 5 s; a `lock_proc` child polled every 0.2 s for
      `3 * heartbeat_s` never takes `worker.lock`; A's runner calling `publish` meanwhile
      raises `LeaseLost` (its `fence_check`, which runs before the write lock, finds the hold
      lost) and the file's SHA-256 is unchanged. The event is set and the stand-in returns;
      `wait_for` (timeout 15 s) sees the child take the lock, and the file's SHA-256 is still
      unchanged. Every thread is joined and the child stopped in `finally`.
    - `test_stalled_rebuild_writes_nothing_after_losing_the_lock__STO_343__STO_113` (e): child
      A runs `rebuild-stall`: it holds the lease and `worker.lock`, starts `rebuild` with
      `rebuild_batch_rows` 7 over 50 rows, and its `_between_batches` seam prints `between`
      with its `.tmp` path after the first batch and blocks on standard input. The path has
      the form `<fp>.<g+1>.vec.<generation>-<8 hex>.tmp`. The test records the file's SHA-256,
      suspends A's tree; after the lapse B (this process) acquires at step 5 without the lock
      and commits a batch; the test resumes A and waits until A answers `lost?` with true,
      then sends `go`. A's re-check finds `os_lock_held` false: A reports `stopped`
      (`FileWritesStopped`), writes no further byte (the `.tmp` file's SHA-256 equals the recorded one,
      read again after A reports), and renames nothing (no `<fp>.<g+1>.vec` from A; a
      `rename` spy in the child records none). A is then killed (tree). B's heartbeat gets the
      lock; `vector_file_checks` removes A's `.tmp`; B's `rebuild` writes its own `.tmp` (a
      different name) and renames it; B's generation file's rows equal the brute-force rows of
      B's committed state, and search over it equals brute force. On Windows the test also
      runs the variant in which A is resumed and left alive with its handle open: B's
      `sweep_leftovers` keeps A's file (listed in `kept`, one warning), B's own rebuild still
      succeeds under its own name, and after A is stopped the next sweep removes A's file (no
      skip). Every child tree is stopped in `finally`.
  - `test_epoch_change_rechecks_and_forget_unmaps__STO_116__STO_123`: after a generation swap
    committed by another connection, `on_epoch_change` makes the next search map the new
    generation (and close the old) without the caller dropping anything; an epoch change that
    did not change the generation keeps the same mapping (`open_count` and the mapped object
    unchanged); `forget_corpus` leaves `open_count() == 0` for that corpus and closes its
    handles (on Windows the old file can then be deleted), and the next search maps the file
    again; neither touches another corpus's mappings.
  - `test_swap_without_epoch_raise_is_refused__STO_113`: a swap transaction patched to skip
    `bump_epoch` raises `RuntimeError` and leaves `file_generation` unchanged (the M1 visible
    set).
  - `test_vector_file_checks__STO_111__STO_115__STO_116`: with `os_lock_held` true, the checks
    enqueue one rebuild for an odd-`seq` file, tombstone stale ids, remove a file above the
    current generation and a `.tmp`, and leave the current file's earlier rows unchanged;
    they append the delta of a valid file with room (`appended` counts it, the delta is then
    empty) and skip, enqueuing one rebuild, a file without room (SR-1, STO-112); with
    `os_lock_held` false they write nothing. A `*.vec` below the current generation is not
    removed by them (that is `sweep_below_current`'s, SR-2).
  - `test_rebuild_stopped_without_the_lock_raises_file_writes_stopped__STO_113`: a `rebuild`
    whose `os_lock_held` turns false at the second batch (patched predicate) raises
    `FileWritesStopped`, not `LeaseLost`; its `.tmp` keeps the first batch only and nothing
    is renamed.
  - Add to `VectorIndexContract`: `test_contract_search_exact__STO_121`,
    `test_contract_search_allowed__STO_121`, `test_contract_publish_then_search__STO_111`.
- [ ] **Step 2: Run them and see them fail**; quote the run.
- [ ] **Step 3: Implement** `storage/vecfile.py` (`numpy.memmap` read-only, `mode="r"`; writes
  through `open(path, "r+b", buffering=0)` with `seek` and `write`, no `os.pwrite`, which
  Windows lacks; `struct` for the header; `zlib.crc32`), the module-level `CACHE` guarded by a
  `threading.Lock`, the write locks and the release hook, the delegations in `embeddings.py`,
  and the three names in `storage/jobs.py`.
- [ ] **Step 4: Run (PASS) on 3.13 and 3.12, ruff, commit**
  `M1 P1 task 18: vector files and exact search`.

### Task 19: Indexing entry point

**Files:**
- Create: `src/retrellysrag/tiers/__init__.py`, `src/retrellysrag/tiers/indexing.py`,
  `tests/tiers/test_indexing.py` (and `tests/tiers/__init__.py` if the tests tree needs it,
  as `tests/storage/` has one)

**Interfaces:**
- Consumes: `KeywordIndex`, `VectorIndex`, `KeywordFields`, `KeywordTable` (Task 5;
  implementations Tasks 16, 17); in a test only, `create_rebuild_tables` (Task 16), whose
  `add` and `remove` carry the dual writes themselves (SR-4);
  `ChunkRepo` (Task 14); `ArtifactRepo`, `INDEX_ID_BASE` (Task 15); `sha256_hex` (M0).
- Produces (the skeleton's, plus):
  ```python
  EAGER_JOBS: Mapping[str, str] = {"enrich.context_prefix": "prefix",
                                   "graph.entities": "graph_update",
                                   "graph.llm_extraction": "extract"}   # TIR-028, ingestion hand-off rows
  INDEXABLE_ARTIFACT_KINDS = frozenset({"table_summary", "figure_description"})   # TIR-029, TIR-053
  def index_text_sha256(index_text: str) -> str           # SHA-256 of the UTF-8 bytes (TIR-027)
  def keyword_fields(heading_path: Sequence[str], index_header: str | None, prefix: str | None,
                     text: str) -> KeywordFields
  def artifact_index_text(heading_path: Sequence[str], text: str) -> str   # TIR-029
  ```
  `IndexDelta.counts` keys: `keyword_added`, `keyword_removed`, `vectors_orphaned`,
  `artifacts_indexed`, `artifacts_removed`, `wanting_vector`.

**Behaviour of `index_changes(txn, ctx, added, removed, artifacts_added,
artifacts_removed)`:**
1. Resolve `added` and `removed` chunk ids to seqs with `ChunkRepo(txn)`; an unknown id is a
   `LookupError`.
2. For each added chunk: `prefix = ArtifactRepo(txn).valid_context_prefix(chunk_id)`; when
   `ctx.lexical`, `ctx.keyword.add(txn, chunk_seq, keyword_fields(chunk.heading_path,
   added.index_header, prefix, chunk.text))`.
3. For each added artifact (only kinds in `INDEXABLE_ARTIFACT_KINDS`; others are skipped and
   counted nowhere): `heading_path` of `ArtifactRepo.grounding_chunk`'s chunk (empty when
   none); when `ctx.lexical`, `keyword.add(txn, index_id, KeywordFields(heading=" >
   ".join(heading_path), header="", prefix="", body=artifact.text))` (STO-096).
4. For removed chunks and artifacts: `keyword.remove(txn, ids)` (always, whatever
   `ctx.lexical`, so no row outlives its entry) and `vectors.orphan(txn, ids)` (all spaces,
   STO-103).
5. **Dual writes during a keyword rebuild (STO-283).** None of this function's own: the
   keyword adds of steps 2 and 3 and the removes of step 4 go through `KeywordIndex.add` and
   `remove` (`table="live"`), which apply each change to the new tables as well while a
   `keyword_rebuild` row exists (Task 16; STO-283 and TIR-025 as reviewed, SR-4), so every
   other caller of the index gets the same behaviour. The removes of step 4 run before any
   `chunks` row is deleted, so the trigram old-text rule holds.
6. Graph rows: none exist in M1 (`GraphStore` is M5); nothing is called. The M5 task adds
   `GraphStore.remove_for_chunks` here.
7. `wanting_vector` (TIR-026): when `ctx.dense`, the added index ids (chunks and indexable
   artifacts) with no vector for the assigned fingerprint: with `ctx.embed_fingerprint` set,
   those `vectors.get_vectors(txn, fingerprint, ids)` does not return; with no embedder
   assigned yet (`embed_fingerprint` `None`, before `pick_embedder` has run, RDM-110), every
   added id, since no vector can exist for it. In id order; empty when `ctx.dense` is off.
8. `jobs`: `"embed"` whenever `ctx.dense` is on and `wanting_vector` is not empty, with or
   without a fingerprint (the embed job resolves the fingerprint when it runs, after
   `pick_embedder`, and waits for the floor model's download approval, RDM-110); then
   `EAGER_JOBS[s]` for each switch `s` in `ctx.eager` that has an entry, when `added` is not
   empty, in the order of `EAGER_JOBS`. A lazy switch (not in `ctx.eager`) names nothing
   (ING-251).
9. No transaction control, no file access, no model, no network: the function only issues
   statements through `txn` and the two indexes.
10. No epoch raise: `chunk_fts`, `chunk_trgm` and `embeddings` are visible tables (Task 4), so
    the caller's transaction raises the epoch with its own reason (`document`, `propagation`
    or `artifact`, STO-151); a caller that forgets it is rolled back by the guard. The dual
    writes inside the index touch only the new tables, which are not visible (Task 10).

`build_index_text` follows TIR-027 exactly: lines (1) `" > ".join(heading_path)`, (2)
`index_header`, (3) `prefix`, each omitted when empty, joined by `\n`; then, when any line is
present, `"\n\n"` and the text; with no line, the text alone, with no leading empty line
(Task 1 words TIR-027 this way).

**Error boundary:** none caught. Every error propagates to the document transaction, which
rolls back; the calling unit fails (P2 classifies it).

- [ ] **Step 1: Write the failing tests** in `tests/tiers/test_indexing.py`. Two kinds of
  index: recording fakes that satisfy the protocols, and the real `SqliteKeywordIndex` and
  `SqliteVectorIndex` of Tasks 16 and 17 over a corpus from `make_env`.
  - `test_index_changes_no_model_file_or_transaction__TIR_025`: with the connection's
    `set_trace_callback` recording statements, and `builtins.open`, `io.open`, `os.open`,
    `pathlib.Path.open`, `read_bytes`, `read_text` patched to raise during the call,
    `index_changes` over the real indexes inside a `store.write(...)` transaction writes the
    keyword rows and orphans the removed chunk's vectors; no recorded statement starts with
    `BEGIN`, `COMMIT`, `ROLLBACK`, `SAVEPOINT`, `RELEASE` or `END`; `conn.in_transaction` is
    true before and after; with a transaction proxy whose `execute` raises on those words, the
    call still succeeds; an AST scan of `tiers/indexing.py` finds no import of `models`,
    `ingest`, `socket`, `urllib`, `httpx` or `subprocess`.
  - `test_index_changes_inside_caller_transaction__TIR_025`: a failure raised by the caller
    after `index_changes` and before commit leaves `chunk_fts` and `embeddings` as they were
    (the work belongs to the caller's transaction); `index_changes` itself does not raise the
    epoch (it is unchanged inside the transaction after the call), a caller transaction that
    then commits without `bump_epoch` is rolled back with `RuntimeError("visible change
    without epoch raise")`, and with `bump_epoch(txn, "document")` it commits with the epoch
    one higher.
  - `test_delta_jobs_embed_and_eager_only__TIR_026`: dense on with a fingerprint and two new
    chunks: `jobs == ("embed",)`, `wanting_vector` their seqs; dense off: no `embed`, empty
    `wanting_vector`; dense on with no embedder assigned (`embed_fingerprint` `None`):
    `jobs == ("embed",)` and `wanting_vector` holds every added id, chunks and an indexable
    artifact; all added chunks already with a non-orphan vector for the fingerprint: no
    `embed`; a vector only under another fingerprint still wants one; `eager =
    {"graph.entities"}` adds `graph_update` after `embed`; the same switch lazy adds nothing;
    no added chunk: no eager job.
  - `test_dual_writes_while_keyword_rebuild_runs__STO_283` (through the real
    `SqliteKeywordIndex`, whose `add` and `remove` carry the dual writes; `indexing.py` reads
    no `keyword_rebuild` row, an AST scan finds no `rebuild_state` there): `chunk_fts_new`
    created by Task 16's `create_rebuild_tables` and a `keyword_rebuild` row planted by SQL
    (`chunk_seq_bound` 10, `artifact_seq_bound` 0, `covered_upto` 4, options with `lexical`
    true). One call adds chunks 3 and 12 (12 created after
    the start) and 7 (between), and removes chunk 2: `chunk_fts_new` then holds rows 3 and 12,
    no row 7, and chunk 2's row (planted beforehand, as a unit would have written it) is
    gone; `chunk_fts` holds 3, 7 and 12 and not 2. A changed prefix of chunk 3 in a second call
    replaces its `chunk_fts_new` row with the new fields. With the row deleted, the same calls
    leave `chunk_fts_new` untouched. The write commits with the caller's single `bump_epoch`.
  - `test_index_text_lines_and_hash__TIR_027`: `build_index_text(["A", "B"], "hdr", "pfx",
    "body")` is `"A > B\nhdr\npfx\n\nbody"`; with an empty heading path (code) and a header,
    `"hdr\n\nbody"`; with nothing, `"body"`; `index_text_sha256` equals SHA-256 of the UTF-8
    bytes of a non-ASCII index text; `keyword_fields` gives `heading` `"A > B"`, `header`,
    `prefix`, `body` as the lines.
  - `test_table_summary_indexed_under_artifact_id__TIR_029`: an added `table_summary` gets a
    keyword row under `2**62 + artifact_seq` whose `heading` is the grounding chunk's heading
    path and whose `body` is the artifact text (a keyword search for a word only in the
    summary returns that index id); its index text is the heading line, an empty line and the
    text; it wants a vector when dense is on; a `context_prefix` in `artifacts_added` is
    skipped; removing it removes the row and orphans its vector.
  - `test_one_chunk_universe__MST_011`: after a commit of two chunks and a table summary,
    every `chunk_fts` rowid and every `wanting_vector` id resolves through
    `ArtifactRepo.resolve_index_id` to a row of `chunks` or `derived_artifacts`; the chunk ids
    resolved are the same as the `chunks` rows the placements name.
  - `test_index_text_never_quoted__MST_064`: after indexing a chunk with heading path, header
    and a valid context prefix, `chunks.text` still equals the extracted span (DAT-010) and
    differs from its index text; a keyword search for a word that occurs only in the prefix
    finds the chunk (prefix indexed), and a search for a word only in the header finds it.
- [ ] **Step 2: Run them and see them fail.** Expected: `ModuleNotFoundError:
  retrellysrag.tiers`.
- [ ] **Step 3: Implement** as the behaviour list. `tiers/__init__.py` exports
  `index_changes`, `build_index_text`, `index_text_sha256`, `AddedChunk`,
  `IndexingContext`, `IndexDelta`.
- [ ] **Step 4: Run, lint, commit.** Commit: `M1 P1 task 19: Indexing entry point`.

### Task 20: Document commit and change propagation

**Files:**
- Create: `src/retrellysrag/ingest/__init__.py`, `src/retrellysrag/ingest/commit.py`,
  `src/retrellysrag/ingest/propagate.py`, `tests/ingest/test_commit.py`,
  `tests/ingest/test_propagate.py`, `tests/support/records.py` (and `tests/ingest/__init__.py`
  if needed)

**Interfaces:**
- Consumes: `DocumentRepo` (13), `ChunkRepo` (14), `ArtifactRepo` (15), `index_changes`,
  `IndexingContext`, `AddedChunk` (19), `CorpusStore.bump_epoch` (M0), `JobContext`,
  `JobOutcome`, `JobHandler` (M0 `storage/worker.py`), `OriginalsStore.release` (Task 22,
  wave 4, reviewed in R11: the per-version `release_originals` of STO-143, SR-7).
- Produces (the skeleton's, plus):
  ```python
  @dataclass(frozen=True)
  class CommitContext:
      store: CorpusStore                 # bump_epoch only
      indexing: IndexingContext
      history_searchable: bool           # the corpus's ingest.history.searchable
      retention_versions: int            # ingest.history.retention_versions (0: no limit)
      retention_days: int                # ingest.history.retention_days (0: no limit)
      now: str                           # UTC timestamp used for every status time of the call
  # The three settings are read by the caller from its snapshot with the corpus layer
  # (`ConfigSnapshot.with_corpus`, Task 6), keys of Task 5's `keys_m1.py`.
  # PropagationReport gains releasable_versions: tuple[str, ...] = ()   (source_version_ids, SR-7)
  #   and ledger_event_id becomes str | None (None for the history job, which changes no status)
  def unsearch_superseded(txn: WriteTxn, ctx: CommitContext, source_id: str, *,
                          until: str | None = None) -> PropagationReport   # `until`: FB-12 (R9-F8)
  def history_unsearchable_handler(build: Callable[[JobContext], CommitContext]) -> JobHandler
  def regenerate_artifact(txn: WriteTxn, ctx: CommitContext, artifact: DerivedArtifact,
                          links: Sequence[DerivationLink], *, item_key: str | None = None,
                          replaces: str | None = None) -> Regeneration
  # Regeneration (FB-12, R9-F6; exported from `ingest`, FB-13a): artifact_id: str,
  #   status: ArtifactStatus, delta: IndexDelta
  def release_originals(originals: OriginalsStore, reports: Iterable[PropagationReport], *,
                        lease: LeaseToken) -> PurgeReport   # after the commit (DAT-077)
  ```

**Steps of one propagation** (spec 01 section 9; every function below runs them in the
caller's transaction, never opening one):

| Step | `commit_version` | `remove_source` | `expire_versions` (each due version) | `reprocess_version` |
|---|---|---|---|---|
| 1 Write | source (insert, or update `current_version_id`, `title`, `mimetype`, `status = active`), version, text, chunks (`upsert_chunk`), placements, regions, tables, cells, secret findings, date candidates, origin, table-summary artifacts with links | nothing | delete placements, regions, tables and cells, secret findings, extracted text of the version | replace text, placements, regions, tables, cells and secret findings of the version; add date candidates; update the reprocess fields (context `reprocess`) |
| 2 Statuses | new `current`, `searchable = 1`; old current `superseded`, `superseded_at`, `replaced_by`, `searchable = history_searchable` | current version `removed`, `removed_at`, `searchable = 0`; source `removed`, `current_version_id` null, `removed_by_user = by_user` | `expired`, `expired_at`, `searchable = 0` | none |
| 3 Lost set | chunks placed in the old version with no placement in a `current` version | chunks placed in the removed version, likewise | chunks the expired version held, likewise | chunks placed in the version before and in no `current` version after |
| 4 Indexes | `refresh_indexed` over the chunks of the old and new versions; then one `index_changes` with `added` = became indexed (with their `index_header`), `removed` = became unindexed, `artifacts_added` = new valid table summaries, `artifacts_removed` = indexable artifacts that left `valid` in steps 6 and 7 | same | same | same |
| 5 to 7 Artifacts | affected = `dependents` (direct) of the lost chunks; each affected artifact not already tombstoned: count its `support` and `member` links whose input is live (a live chunk, or a `valid` artifact); none: `tombstoned` (text erased); otherwise `stale`; repeat over artifacts depending on one just changed until none is added | same | same | same |
| 8 Caches, epoch | `bump_epoch(txn, "document")`; `llm_cache` does not exist before M4, so `caches_purged = 0`; result-cache entries are keyed by the epoch | `bump_epoch(txn, "propagation")` | same | same |
| 9 Chunk rows | `delete_chunks(unplaced(lost))` | same | same | same |
| 10 Ledger | `added` for the new version (`detail.chunk_count`), `superseded` for the old (`replaced_by`, `artifacts_staled`, `artifacts_tombstoned`) | `removed` (counts) | `expired` (counts) per version | `reprocessed` (`processing_fingerprint` before and after, chunk counts, artifact counts) |
| 11 Regeneration | none in M1: no regeneration job kind exists; lazy mode leaves stale artifacts until P4 or later asks | same | same | same |
| 12 Audit | `audit_lost(txn, lost)` as the last statement inside the transaction; the result goes to `PropagationReport.audit` and, when not empty, one error log line; it never raises or rolls back (DAT-170) | same | same | same |

Step 12 runs inside the transaction because the function returns before the caller commits;
with the single writer holding the lock, the state it reads is the state that commits.
`audit_lost` stays public so a caller may run it again after the commit.

Other rules:
- `commit_version` with a `source_version_id` equal to the source's current version and an
  equal `content_sha256` returns at once, writing nothing (DAT-161): no ledger event, no
  epoch raise. A `source_version_id` that exists with another status raises `ValueError`
  (reappearance, DAT-082, is P2's).
- `expire_versions` picks, per DAT-076, the non-current (`superseded`, `removed`) versions of
  the source beyond the newest `retention_versions` (by `superseded_at`, else `removed_at`),
  and those non-current for longer than `retention_days` before `now`; 0 disables a limit. All
  due versions expire in the caller's one transaction; the epoch is raised once.
- `releasable_versions` (DAT-077 and STO-143 as reviewed, SR-7) lists the `source_version_id`
  of each version expired in this call whose `original_state` is `stored`, and of every
  `expired` version of the source still `stored` from an earlier pass (a crash between an
  expiry commit and its release leaves one; the next expiry pass releases it).
  `release_originals` runs after the commit and passes those ids to
  `OriginalsStore.release(source_version_ids, lease=...)`, Task 22's per-version form: each
  named version gets `original_state = 'purged'` and its own `original_purged` event, and an
  object is moved and deleted only when no version outside the named ones still holds it as
  `stored` (its `ref_count`, STO-072, is then zero); a shared object keeps its file and row,
  and that version's event has `bytes_freed` 0.
- `unsearch_superseded` (DAT-074): sets `searchable = 0` on the source's superseded versions,
  runs steps 4, 8 and 12 (nothing is lost: the lost set was handled at supersession), with
  reason `propagation` and no ledger event (no status changes).
- `history_unsearchable_handler(build)` returns the handler Task 21 (wave 6) registers as
  `history_unsearchable` in `engine/jobkinds.py`: units are the `source_id`s with a superseded `searchable = 1`
  version, read in one read transaction at the start; each unit is one
  `ctx.checkpoint(source_id, progress, apply)` whose `apply` runs `unsearch_superseded`;
  done units are skipped (STO-162). `build` makes the `CommitContext` from the job context
  (Task 21 knows the index constructors). The handler catches nothing: `STO_DB_BUSY`
  propagates, and the worker rule of Task 10 requeues the job for the next tick.
- Epoch: every operation raises it once in its transaction, because each writes visible
  tables (M0's set and Task 4's `tables`, `table_cells`, `chunk_fts`, `chunk_trgm`,
  `embeddings`): `document` for `commit_version`, `propagation` for `remove_source`,
  `expire_versions`, `reprocess_version` and `unsearch_superseded`, `artifact` for
  `regenerate_artifact` called on its own (inside a commit the commit's reason stands,
  STO-151).
- `regenerate_artifact` (DAT-165): computes the id from kind, inputs, generator and item key;
  same id and `valid`: returns it, writing nothing; same id otherwise: `rewrite`; new id:
  `create` and, when `replaces` names an artifact, `set_status(replaces, "tombstoned")`; the
  index changes go through `index_changes` and the epoch is raised with `artifact`.
- Logging (DAT-280): logger `retrellysrag.ingest.propagate`; one info line per supersession,
  removal and expiry with `op`, `source_id`, the version ids, `staled`, `tombstoned`,
  `caches_purged` and `duration_ms`; a non-empty audit logs at error with the operation and
  the offending ids (chunk ids, artifact ids, index ids). No line holds document text, a
  title or a URI.

**`audit_lost(txn, lost)`** (DAT-170) returns one string per problem, naming ids only:

| Check | Problem when |
|---|---|
| Keyword index | a `chunk_fts` row exists for a lost chunk that is not `indexed` (with `history_searchable`, a lost chunk of a searchable superseded version stays indexed, DAT-074; Task 1 words DAT-170 this way) |
| Vectors | a non-orphan `embeddings` row exists for a lost chunk that is not `indexed` (orphans are ignored, DAT-147) |
| Artifacts | a `valid` artifact has a link of any role to a lost chunk |
| Live reference | a lost chunk has a placement in a `current` version, or a lost chunk with no retained placement still has a `chunks` row |
| Caches | `llm_cache_inputs` names a lost chunk's `text_sha256` (checked only when the table exists, M4) |

**Error boundaries:**

| Boundary | Error | Class | Behaviour |
|---|---|---|---|
| Steps 1 to 10 | any exception | fail | propagates; the caller's transaction rolls back; P2 dead-letters the unit (DAT-160) |
| Step 12 | the audit finds rows | report | error log and `PropagationReport.audit`; no rollback (DAT-170) |
| `history_unsearchable` handler | `STO_DB_BUSY` | retry | propagates; the worker rule of Task 10 requeues the job, claimed again at the next tick |
| same | `STO_DISK_FULL` | pause | the worker pauses the job with `pause_reason = 'disk'` (M0) |
| same | `STO_DB_CORRUPT` | halt | the worker halts the corpus (M0) |
| same | `LeaseLost`, `JobStopped` | stop | propagate; the next holder resumes from the checkpoints |
| `release_originals` | `LeaseLost` or a refused release transaction | stop | the release's own rule (Task 22, choice 3); versions not released stay `expired` and `stored`, and the next expiry pass releases them |

- [ ] **Step 1: Write the fixture builders** in `tests/support/records.py` (no `test_*`
  names):
  - `doc(corpus_uid, uri, blocks, *, content=None, ingested_at=..., tables=(),
    table_summary=None, parser_version="1", chunker_version="1") -> DocumentCommit`: `blocks`
    is a sequence of `(heading_path, text)`; the extracted text is the block texts joined by
    `"\n\n"`; offsets are code points; lines are 1-based; `source_id`,
    `source_version_id` and `chunk_id` come from `model.ids` (occurrence counted per text
    and heading path, D-106); `content_sha256` is the SHA-256 of `content` (default: the
    text's UTF-8 bytes); placements carry `prev`/`next` ids in order and `parent` = the first
    chunk of the same heading path; an origin record with the identity group; with
    `table_summary`, the `TableRecord`, cells, and one `table_summary` artifact whose `support`
    links are the table's row-group chunks, with a correct `artifact_id` and
    `input_fingerprint`.
  - `artifact(kind, inputs, *, roles, text, generator=...) -> tuple[DerivedArtifact,
    tuple[DerivationLink, ...]]` with a correct id and fingerprint.
  - `vector(seed, dim=8) -> bytes`: a deterministic L2-normalized little-endian float32
    vector built with `array`.
  - `commit_ctx(store, *, lexical=True, dense=True, fingerprint="0123456789abcdef",
    history=False, retention_versions=3, retention_days=365, eager=frozenset()) ->
    CommitContext` over the real `SqliteKeywordIndex` and `SqliteVectorIndex` (Tasks 16, 17),
    with the space ensured.
  - `embed_all(store, ctx, delta)`: writes a vector row for each id of
    `delta.wanting_vector` through `VectorIndex.add`, as the embed job would, so orphaning
    can be observed.
- [ ] **Step 2: Write the failing tests.** `tests/ingest/test_commit.py`:
  - `test_unchanged_sync_runs_nothing__DAT_161`: committing the same `DocumentCommit` twice:
    the second call returns with no ledger event, the epoch unchanged and the connection's
    `total_changes` unchanged.
  - `test_new_version_with_same_chunks_invalidates_nothing__DAT_162`: v2 holds v1's chunks in
    another order plus whitespace changes outside chunks: no artifact changes status
    (`staled == tombstoned == 0`), `delta.wanting_vector` is empty and `delta.jobs` has no
    `embed`, no `embeddings` row is orphaned, and each chunk keeps its `chunk_seq`.
  - `test_propagation_is_one_transaction__DAT_160`: with `DocumentRepo.append_event` patched
    to raise on the `superseded` event (step 10), the caller's `store.write` raises and
    afterwards the version statuses, placements, `chunk_fts` rows, `embeddings.orphaned_at`,
    artifact statuses, `chunks` rows and the epoch all equal their values before; a second
    connection reading during the transaction (held open by a barrier in the patched function)
    sees the old state only.
  - `test_ledger_event_per_status_change__DAT_073`: a first commit writes `added` with
    `chunk_count`; a supersession writes `added` and `superseded` (with `replaced_by`); a
    removal `removed`; an expiry `expired`; a reprocess `reprocessed` with fingerprints before
    and after; every event's `source_version_id` is right and no other event is written.
  - `test_commit_logs_without_text__DAT_280`: with `caplog` at debug, a supersession, a
    removal and an expiry each log one info record carrying the source id, version ids,
    `staled`, `tombstoned`, `caches_purged` and a duration; no record contains a marker word
    present only in the document text, the title or the URI.
  - `test_index_entries_are_assets_removed_with_chunks__DAT_147`: after a supersession that
    loses chunk x (history off), x has no `chunk_fts` row, its `embeddings` row has
    `orphaned_at` set, `get_vectors` does not return it, `find_vector` by its index-text hash
    still returns it (reusable), and no `derived_artifacts` row exists for it.

  `tests/ingest/test_propagate.py`:
  - `test_unindexed_chunks_leave_indexes_on_supersession__DAT_072`: v1 has chunks a, b; v2
    has a, c (history off): b's keyword row is gone (a keyword search for a word only in b
    returns nothing), b's vectors are orphaned, a and c are found; the epoch rose once with
    reason `document`.
  - `test_history_searchable_keeps_superseded_indexed__DAT_074`: with `history_searchable`
    true, b stays `indexed` with its keyword row after the supersession and v1 keeps
    `searchable = 1`; turning history on later does not change v1 of another source superseded
    before (its `searchable` stays 0); the `history_unsearchable` handler, run through the M0
    worker with a test kinds map and `build` = `commit_ctx`, sets `searchable = 0` on every
    superseded version, removes b's keyword row and orphans its vectors, keeps the versions,
    and a second run after a simulated crash skips the done units.
  - `test_superseded_and_removed_keep_text_and_placements__DAT_075`: after a supersession and
    a removal, `get_text` and `placements` of the old versions still return the text and
    every placement, and DAT-010 holds for them.
  - `test_expiry_retention_rules__DAT_076`: with `retention_versions = 2` and four superseded
    versions, the two oldest expire; with `retention_versions = 0` and `retention_days = 30`,
    only versions non-current for more than 30 days before `now` expire; both 0: none; the
    current version never expires.
  - `test_expiry_effects_and_original_release__DAT_077`: an expired version has `status =
    'expired'` and `expired_at`; its placements, regions, tables, cells, secret findings and
    extracted text are gone; its version row, date candidates and origin record remain; its
    chunks with no other retained placement are deleted and their vectors orphaned; the
    `expired` event is written; `releasable_versions` names the version; `release_originals`
    after the commit removes the object file when no other version holds it as `stored`, sets
    the version's `original_state = 'purged'` and writes its `original_purged` event after the
    `expired` one; when the current version shares the object, the file and its `originals`
    row stay, the expired version is still `purged`, and its event has `bytes_freed` 0.
  - `test_expiry_release_resumed_after_crash__DAT_077` (DAT-077's test sentence, SR-7): a
    child process commits an expiry and is killed (tree) before `release_originals` (a seam
    after the commit prints `committed` and blocks); the version is `expired` with
    `original_state = 'stored'`; the next `expire_versions` pass for the source, though it
    expires nothing new, lists that version in `releasable_versions`, and its
    `release_originals` sets `original_state = 'purged'` and writes the `original_purged`
    event. The child is stopped in `finally`.
  - `test_lost_chunk_removes_index_and_stales_dependents__DAT_160__DAT_072`: in one
    transaction a lost chunk leaves `chunk_fts`, its vector is orphaned, and its dependent
    artifact becomes `stale` or `tombstoned`; there is no state in between visible to a reader
    (as in the DAT-160 test).
  - `test_artifact_over_two_sources__DAT_163`: an artifact supported by one chunk of source A
    and one of source B: removing A makes it `stale` (text kept); removing B then makes it
    `tombstoned` with `text` null and id, kind, generator, fingerprint and links kept.
  - `test_stale_and_tombstoned_not_reported_valid__DAT_164`: after the removals above,
    `ArtifactRepo.returnable(..., stale_derived="exclude")` omits both, `flag` returns the
    stale one only while it is stale, the tombstoned one never; the keyword index returns
    neither artifact's index id for a word only in its text.
  - `test_regeneration_identity__DAT_165`: regenerating a stale artifact with the same kind,
    inputs and generator returns the same `artifact_id` and rewrites `text`, `text_sha256`,
    `generated_at` and `status` only; regenerating a `valid` one writes nothing; regenerating
    with a changed input or generator creates a new id and tombstones the old one.
  - `test_reprocess_runs_full_propagation__DAT_166`: reprocessing v1 with a new chunker
    version changes every chunk id: every old chunk is lost and deleted (no other placement),
    its keyword rows are gone and vectors orphaned; the new chunks are placed, indexed and
    want vectors; no status changes; secret findings and placements are replaced; date
    candidates are added, not replaced; the `reprocessed` event carries both fingerprints.
  - `test_context_input_lost_stales_with_support_left__DAT_141`: an artifact with a support
    chunk in source A and a context chunk in source B: removing B makes it `stale`, not
    `tombstoned`.
  - `test_closure_follows_artifact_dependents__DAT_143`: A1 supported by chunk x; A2 supported
    by A1 only: losing x tombstones A1 and then A2 (no live support left); A3 supported by A1
    and by a live chunk becomes `stale`.
  - `test_audit_empty_after_each_operation__DAT_171`: a supersession, a removal and an expiry,
    each committed: `audit_lost` returns `[]` after each, inside and after the commit.
  - `test_each_operation_raises_epoch_once__STO_151`: `commit_version`, `remove_source`,
    `expire_versions` (two due versions), `reprocess_version`, `unsearch_superseded` and a
    stand-alone `regenerate_artifact` each raise the epoch by exactly one with the reasons
    above; each of them, run in a transaction whose `bump_epoch` is patched to do nothing, is
    rolled back by the guard with `RuntimeError("visible change without epoch raise")`.
  - `test_history_handler_lets_busy_propagate__DAT_074`: with `unsearch_superseded` patched to
    raise `STO_DB_BUSY` on the first unit, the handler raises it unchanged (the worker's
    requeue is Task 10's test).
  - `test_audit_reports_without_rollback__DAT_170`: with `index_changes` patched to skip the
    keyword removal of one lost chunk, the commit succeeds, `report.audit` names the chunk id,
    one error log line names it, and the committed state is kept; with history searchable, an
    indexed lost chunk's keyword row is not a problem.
- [ ] **Step 3: Run them and see them fail.** Expected: `ModuleNotFoundError:
  retrellysrag.ingest`.
- [ ] **Step 4: Implement** `ingest/commit.py` (`CommitContext`, `PropagationReport`,
  `commit_version`) and `ingest/propagate.py` (the shared steps, `remove_source`,
  `expire_versions`, `reprocess_version`, `unsearch_superseded`, `regenerate_artifact`,
  `audit_lost`, `release_originals`, the handler factory) as the tables. `ingest` imports
  `storage`, `tiers` and `model` through their public names only.
- [ ] **Step 5: Run, lint, commit.** Also run `tests/storage tests/tiers`. Commit: `M1 P1
  task 20: Document commit and change propagation`.

### Task 21: Rebuilds, orphan collection and lease-start checks

**Files:**
- Create: `src/retrellysrag/storage/rebuild.py`, `src/retrellysrag/engine/jobkinds.py`,
  `tests/storage/test_rebuild.py`, `tests/storage/test_lease_start_checks.py`
- Change: `src/retrellysrag/storage/maintenance.py` (`collect_orphans`; `collect_tmp` skips
  `tmp/purge-*` and `*.vec.*.tmp`; `check_corpus` reports pending moved objects and stale ids
  awaiting `worker.lock`; `check_data_home` reports `purge-*` files apart),
  `src/retrellysrag/storage/protocols.py` (`Maintenance` gains its M1 methods, SR-26),
  `tests/storage/test_protocols.py` (`OrphanReport` added to `STORAGE_RESULT_TYPES`)
- Wave 6, after Tasks 16, 18, 20, 22 and review units R4, R7, R8, R9 and R11. Three small
  changes sit in `storage/worker.py` (Task 10's file; the ownership exception recorded under
  File ownership): the call that installs the hooks where the worker builds its
  `WorkerLease`, the runner's `run_due_os_lock_hooks` calls before each claim and after each
  checkpoint (RR-4), and the claim's kinds, which leave out `rebuild_vector_file` while
  `file_writes_allowed(token)` is false (RR-5, STO-111's `:handled_kinds`). P6's server makes
  the same calls where it builds its lease and runs jobs.

**Interfaces:**
- Consumes: Tasks 16 (`SqliteKeywordIndex.add(..., table="rebuild")`, `rebuild_state`,
  `REBUILD_STATE_KEY`, `RebuildOptions`, `create_rebuild_tables`), 17, 18
  (`vector_file_checks`, `sweep_below_current`, `enqueue_rebuild`, `FileWritesStopped`,
  `PRIORITY_BACKGROUND`, `row_estimate`); `JobContext`, `JobOutcome`,
  `JobHandler`, `run_worker` (M0 `storage/worker.py`, with Task 10's busy rule);
  `WorkerLease.on_acquire` (M0), `WorkerLease.on_os_lock`, `run_due_os_lock_hooks` and
  `file_writes_allowed` (Task 8); `SqliteJobQueue` (M0);
  `Maintenance.collect_tmp_hook` (M0); Task 20's `history_unsearchable` handler in
  `ingest/propagate.py`; Task 22's `DirOriginalsStore.recover_moved` and `moved_pending`;
  `data.keyword.rebuild_batch_ids` (Task 5).
- Produces:
  ```python
  # storage/rebuild.py
  ORPHAN_BATCH = 1000                                                   # [CAL]
  def rebuild_keyword_index_job(ctx: JobContext) -> JobOutcome          # STO-283, STO-097
  def rebuild_vector_file_job(ctx: JobContext) -> JobOutcome            # STO-113, STO-114; parameters {"fingerprint", "compact"}
  def collect_orphans_job(ctx: JobContext) -> JobOutcome                # STO-282
  def enqueue_keyword_rebuild(store: SqliteCorpusStore, queue: SqliteJobQueue) -> str | None
  def enqueue_collect_orphans(store: SqliteCorpusStore, queue: SqliteJobQueue) -> str | None
  def enqueue_history_unsearchable(store: SqliteCorpusStore, queue: SqliteJobQueue) -> str | None
      # each: one job unless one of its kind is queued, running or paused; the job id or None
  def rebuild_derived(store: SqliteCorpusStore, queue: SqliteJobQueue) -> list[str]   # STO-284: enqueues, returns job ids
  def keyword_checks(store: SqliteCorpusStore, queue: SqliteJobQueue, cfg: ConfigService) -> tuple[str, ...]  # job ids enqueued
  def register_lease_hooks(lease: WorkerLease, registry: SqliteRegistry, cfg: ConfigService) -> None
      # inserts at the front of lease.on_acquire: recover_moved_hook (before M0's collect_tmp hook);
      # appends to lease.on_acquire: keyword_checks (STO-097, STO-255, STO-283);
      # appends to lease.on_os_lock: vector_file_checks (STO-111, STO-115, STO-116), run by the
      # thread that took the lock at step 3, or by the runner after a heartbeat-time take (RR-4)
  @dataclass(frozen=True) class OrphanReport: applied: bool; bytes_by_category: dict[str, int]; counts: dict[str, int]
      kept: tuple[str, ...]                                              # files a deletion could not remove
  # storage/maintenance.py; the four new methods are added to the Maintenance protocol (SR-26)
  class Maintenance:
      def collect_orphans(self, corpus_uid: str, *, lease: LeaseToken, apply: bool = False) -> OrphanReport
      def rebuild_keyword_index(self, corpus_uid: str) -> str | None     # enqueue_keyword_rebuild
      def recover_moved_hook(self, token: LeaseToken) -> None            # the step 6 hook before collect_tmp
      def vector_file_checks(self, token: LeaseToken) -> None            # the step 6 vector-file steps
      # collect_tmp (M0) gains the purge-* and *.vec.*.tmp exceptions (STO-279); check_corpus (M0)
      # gains the findings `moved_original_pending` (item 6) and `stale_ids_awaiting_lock`
      # (item 5, SR-28); check_data_home (M0) reports `tmp/purge-*` files apart as
      # `moved_original_pending`, never among leftover *.tmp (STO-280, RR-8)
  # engine/jobkinds.py
  def production_kinds() -> dict[str, JobHandler]
      # {"rebuild_keyword_index", "rebuild_vector_file", "collect_orphans", "history_unsearchable"}
  ```
- Behaviour fixed here:
  - **`rebuild_keyword_index`** (STO-283 as reviewed, SR-3, SR-14, RR-6, RR-7). The first
    unit's checkpoint transaction calls Task 16's `create_rebuild_tables(txn,
    KeywordOptions(<configured split_identifiers>, <configured trigram>))`, which drops a
    leftover `chunk_fts_new` and `chunk_trgm_new` and creates them with the one DDL, and
    writes the `corpus_meta` row `keyword_rebuild` = `{"chunk_seq_bound": MAX(chunk_seq),
    "artifact_seq_bound": corpus_meta.artifact_seq_high, "options": {"split_identifiers":
    <configured>, "trigram": <configured>, "lexical": <the corpus's index.lexical>},
    "covered_upto": 0}`, all read in that transaction. **Units** take consecutive index-id
    ranges of `data.keyword.rebuild_batch_ids` ids (10,000 `[CAL]`) in order up to the start
    bounds: chunk ranges from 1 to `chunk_seq_bound`, then artifact ranges from `2^62 + 1` to
    `2^62 + artifact_seq_bound`, each unit keyed by its range's first id. **`covered_upto`**
    is the upper end of the range the last committed unit processed, whether or not every id
    in it had a row, and advances through the artifact ranges the same way. While
    `options.lexical` is true, a chunk unit writes one row per `indexed` chunk of its range,
    whose `prefix` field is the text of that chunk's `valid` `context_prefix` artifact
    (`ArtifactRepo.valid_context_prefix`, MST-064), and an artifact unit writes rows only for
    `valid` `table_summary` and `figure_description` artifacts (`INDEXABLE_ARTIFACT_KINDS`, as
    Task 19 step 3 does); a `context_prefix` artifact never gets a row of its own; while it is
    false, units write no rows (STO-093). **A unit's read, its writes and its `covered_upto`
    raise are one write transaction**: all three run inside the `apply` of its
    `ctx.checkpoint(...)`, in the checkpoint's `BEGIN IMMEDIATE` transaction, never in an
    earlier read transaction. The unit first reads the `keyword_rebuild` row: **when the row is
    missing** (an `index.lexical` settings write, Task 6, or a migration writing
    `keyword_rebuild_pending`, Task 4, discarded it), the unit deletes the job's own
    `job_checkpoints` rows in the same transaction and runs the first unit instead, so the new
    tables follow the current `index.lexical` and options (RR-7). Otherwise it reads the
    current state of its id range (indexed chunks, valid artifacts, current prefixes), writes
    its rows with `SqliteKeywordIndex.add(..., table="rebuild")`, and raises `covered_upto`
    to its range's upper end. With the single writer, every content commit therefore falls
    either before the unit (its read sees it) or after it (the commit sees the raised
    `covered_upto` and dual-writes). A resumed job continues from its checkpoints. Between
    units, ingestion, propagation and artifact changes may commit (STO-165: they outrank this
    job): Task 16's `add` and `remove` apply their keyword changes to the new tables for ids
    at or below `covered_upto` or above the start bounds, whoever calls them, and the units
    cover the ids between, so the swapped tables hold exactly the indexed set. These batches
    raise no epoch: the new tables are not in the visible set (Task 10) and no query reads
    them. The swap is one fenced write (`exempt="swap"`): drop `chunk_fts` (and `chunk_trgm`,
    also when the options now say no trigram), rename the new tables, write `keyword_options`
    with the row's `split_identifiers` and `trigram`, delete `keyword_rebuild` and
    `keyword_rebuild_pending`, raise the epoch with reason `index`. Queries use the old tables
    until it commits, except while `keyword_rebuild_pending` exists (Task 16: no rows, the
    notice). A job that ends `failed` or `cancelled` leaves the row and the tables (dual writes
    keep them current); at the next acquire `keyword_checks` sees a `keyword_rebuild` row with
    no rebuild `queued`, `running` or `paused` and enqueues one (SR-14), whose first unit
    starts over.
  - **`rebuild_vector_file`** (RR-5). It is claimed only while `file_writes_allowed(token)` is
    true: the worker's claim leaves the kind out of its kinds otherwise, so a holder without
    `worker.lock` leaves such jobs `queued` (STO-111, STO-114). When claimed and the file is
    valid with an even `seq`, room remains and `compact` is false, it runs `publish` (a sync,
    STO-120); otherwise `rebuild(lease, fingerprint, compact=...)`. When the attempt stops
    because the process lost `worker.lock` between batches (`FileWritesStopped`), the handler
    returns the job to `queued` in a fenced write as at preemption (STO-165): no dead letter,
    no `failed` state, `crash_resumes` unchanged; when the lease is lost too, that write
    raises `LeaseLost` and the successor's recovery requeues the job (STO-166).
  - **Enqueue classes and estimates** (TIR-028). Every job P1 enqueues is cost class `free`
    and priority `PRIORITY_BACKGROUND` (-10), with `estimate = row_estimate(rows,
    batch_rows)`, counted in one read transaction: `rebuild_keyword_index`, rows = indexed
    chunks plus `valid` `table_summary` and `figure_description` artifacts (the rows the
    rebuild writes; a `context_prefix` artifact is a field of its chunk's row), batch
    `data.keyword.rebuild_batch_ids`; `rebuild_vector_file` (Task 18's `enqueue_rebuild`), rows =
    non-orphan `embeddings` rows of the space, batch `data.vectors.rebuild_batch_rows`;
    `collect_orphans`, rows = orphaned `embeddings` rows plus `chunks` rows with no placement
    in a retained version, batch `ORPHAN_BATCH`; `history_unsearchable`, rows = sources with
    a superseded `searchable = 1` version, batch 1 (one unit per source). P1 enqueues the
    first two (`keyword_checks`, `rebuild_derived`, Task 18's vector enqueues); the other two
    helpers serve P3 (DAT-074's switch turning off) and P5 (maintenance), so their class is
    fixed here. The `normal` priority of TIR-028 for `index.lexical` turning on is P3's
    enqueue; it goes through `enqueue_keyword_rebuild`, which adds none while one is `queued`,
    `running` or `paused` (STO-283 "One job at a time").
  - **`collect_orphans`** (STO-282 as reviewed, SR-20): a job under the lease; `lease` is
    required. `recover_moved` of the originals store (choice 3: a
    moved object whose content is still `stored` goes back before anything is collected);
    `collect_tmp` (which skips `tmp/purge-*` and `*.vec.*.tmp`); `sweep_below_current`; originals object
    files with no `originals` row (crops: no `figures` table until M7), each deleted with the
    file retry rule of STO-140 (a Windows sharing error retried up to 5 times `[CAL]` with
    random 50 to 200 ms `[CAL]` delays) and, when it still fails, listed in `kept`, logged at
    warning and retried at the next collection; `embeddings` rows
    orphaned longer than `data.vectors.reuse_grace_hours` (0: every orphan); chunks with no
    placement in a retained version (DAT-011); then `PRAGMA incremental_vacuum`. Row deletions
    are fenced writes under `lease`, in batches, each raising the epoch with reason `orphans`
    (Task 1 adds it to STO-151); with `apply=False` rows and files are counted, not deleted,
    and `recover_moved` is not run. It never touches
    `ledger_events`, `origin_records` or `extracted_texts`. Bytes are reported per category:
    `tmp`, `vector_files`, `originals`, `embeddings`, `chunks`, `vacuum`.
  - **Acquire checks on `on_acquire`** (step 6, after the fence raise and recovery; the M0
    worker's `collect_tmp` and passive checkpoint hooks stay). `register_lease_hooks` inserts
    `recover_moved` of the originals store at the front of the list, before M0's
    `collect_tmp` hook (choice 3), so a moved object is back before any collection runs; it
    then appends `keyword_checks` (acquire step 6 as reviewed, SR-15): the recorded
    `keyword_options` against the configured `data.keyword.*`, a missing `keyword_options`
    row counting as differing (STO-097, RR-3), the `keyword_rebuild_pending` row that Task 4's
    runner writes for a script declaring `-- rebuilds: chunk_fts` (STO-255; `0002_m1.sql` is
    one, so an older corpus migrated to M1 gets its keyword rows this way), and a
    `keyword_rebuild` row with no `rebuild_keyword_index` job `queued`, `running` or `paused`
    (a rebuild that ended `failed` or `cancelled`, SR-14); any of them enqueues one
    `rebuild_keyword_index` (`enqueue_keyword_rebuild`) unless one is `queued`, `running` or
    `paused`.
  - **`tmp/purge-*` and `*.vec.*.tmp` files** (choice 3, STO-279, SR-21). `collect_tmp` skips
    every file of a corpus's `tmp/` whose name starts with `purge-`, and every `*.vec.*.tmp`
    of `vectors/`, whatever their age and whichever corpus's lease start runs it: only
    `recover_moved` (Task 22) handles the first, and only `sweep_leftovers`, run by a holder
    that holds `worker.lock`, removes the second. `check_corpus` reports each pending
    `purge-` file (Task 22's `moved_pending`) as the finding `moved_original_pending` (M0's
    findings form: the content hash, size and age as the example, and the hint that the
    next lease start of the corpus puts it back). `check_data_home` (STO-280, RR-8) lists the
    same files apart, from `moved_pending()`, under `moved_original_pending`, and never among
    the leftover `*.tmp` files it reports.
  - **Stale ids while the lock is elsewhere** (STO-281 item 5, SR-28). `check_corpus` reports
    vector-file ids without a non-orphan row as `stale_ids_awaiting_lock` (information, not
    damage) when the corpus's `worker_leases` row has `holds_os_lock = 0`, and as damage
    otherwise.
  - **Vector checks on `on_os_lock`** (Task 8 runs the list once when the holder first holds
    `worker.lock`: at step 6 on the acquiring thread for a normal acquire; after a step-5 or
    STO-342 takeover, on the runner thread at its first `run_due_os_lock_hooks` call after the
    heartbeat that got the lock, RR-4): `vector_file_checks(store, token)` of Task 18 (odd
    `seq`, invalid header, stale ids tombstoned as STO-115 says, compaction queued, files above
    the current generation and `*.vec.*.tmp` removed as STO-116 says, the delta appended). The
    hook opens the corpus store from the token's registry record and closes it after.
  - **The runner side in `storage/worker.py`** (the recorded exception). `_claim_and_run`
    calls `run_due_os_lock_hooks(token)` before each claim, and `JobContext.checkpoint` calls
    it after each committed unit (STO-111: "at its next unit boundary, a claim or a
    checkpoint"). The kinds passed to `claim_next` leave out `rebuild_vector_file` while
    `file_writes_allowed(token)` is false (STO-111's `:handled_kinds`).
  - The `recover_moved` hook never raises a file error: Task 22 applies STO-140's file retry
    rule per file, and a file whose move back or deletion still fails (a sharing error, any
    other `OSError`) is logged at warning, left in place and reported by `check_corpus`; the
    hook goes on to the next file and returns. Only `LeaseLost` and `STO_DB_CORRUPT`
    propagate from it, so a scanner holding a `purge-` file open never makes every acquire
    give the lease back (M0's rule for a raising `on_acquire` hook).
  - A hook that raises `STO_DB_BUSY` is logged and the other checks of its list still run;
    the check runs again at the next acquire (or, for `on_os_lock`, Task 8 leaves
    `file_writes_allowed` false and the flag set, and the runner's next
    `run_due_os_lock_hooks` call retries the list). `LeaseLost` and
    `STO_DB_CORRUPT` propagate (the M0 lease gives the lease up; the worker halts the corpus).

| Boundary | Error | Class | Who acts |
|---|---|---|---|
| Rebuild and collection handlers | `STO_DB_BUSY` | retry: the handler lets it propagate; Task 10's worker rule requeues the job for the next tick | worker (Task 10) |
| Rebuild and collection handlers | `STO_DISK_FULL` | pause, `pause_reason = disk` | worker (M0) |
| Rebuild and collection handlers | `STO_DB_CORRUPT` | halt the corpus | worker (M0) |
| Rebuild and collection handlers | `LeaseLost` at a checkpoint or swap | stop; the next holder resumes from the checkpoints | worker (M0) |
| `rebuild_vector_file` without `worker.lock` | not an error | not claimed: the kind is left out of the claim, the job stays `queued` (RR-5) | worker (this task's change) |
| `rebuild_vector_file` stopped by `FileWritesStopped` | not a failure | returned to `queued` in a fenced write as at preemption; no dead letter, `crash_resumes` unchanged; `LeaseLost` from that write: the successor requeues it | handler |
| `rebuild_keyword_index` unit finding no `keyword_rebuild` row | not an error | start over: its `job_checkpoints` rows deleted and the first unit run, in one transaction (RR-7) | handler |
| `collect_orphans` deleting an originals object | Windows sharing error | the file retry rule of STO-140; still failing: listed in `kept`, logged at warning, retried at the next collection | handler |
| `on_acquire` and `on_os_lock` hooks | `STO_DB_BUSY` | logged; retried at the next acquire, or at the runner's next `run_due_os_lock_hooks` call | hooks, Task 8 |
| `on_acquire` and `on_os_lock` hooks | `LeaseLost`, `STO_DB_CORRUPT` | propagate: give the lease up; halt | lease (M0), worker |
| `recover_moved` hook | a move back or deletion fails after the file retry rule (sharing error, other `OSError`) | logged at warning; the file stays and `check_corpus` reports it; the hook does not raise, the lease is kept | Task 22's `recover_moved` |

- [ ] **Step 1: Write the failing tests.**
  - In `tests/storage/test_lease_start_checks.py` (the checks run through a real
    `WorkerLease.try_acquire` with `register_lease_hooks` applied; `heartbeat_s=1`,
    `lapse_s=3`; child trees stopped in `finally`):
    - `test_keyword_options_change_enqueues_one_rebuild__STO_097`: recorded
      `{"split_identifiers": true, "trigram": false}`, configured trigram true: one acquire
      enqueues one `rebuild_keyword_index`, with cost class `free`, priority -10 and
      `estimate_json` equal to `row_estimate(<indexed chunks + valid table_summary and
      figure_description artifacts>, 10000)` (`data.keyword.rebuild_batch_ids`; a corpus that also holds a valid `context_prefix`
      artifact, which is not counted); a release and second acquire add no other while it
      is queued; until it runs `add` writes no trigram row; after it runs `chunk_trgm` exists,
      `trigram_search` finds every indexed chunk, `keyword_options` holds the configured values,
      and `last_reason` is `index`.
    - `test_migration_rebuild_enqueued_never_run_in_open__STO_255`: a scripts directory of the
      real corpus migrations plus a fixture `0003_fts.sql` declaring `-- rebuilds: chunk_fts`
      (drop and recreate `chunk_fts` empty) is applied by `Migrator("corpus", dir)`; after the
      open `keyword_rebuild_pending` exists, the keyword table is empty and `available` is
      false; the next acquire enqueues one `rebuild_keyword_index`; once the worker runs it,
      the row is gone, `available` is true and the earlier results return.
    - `test_m1_migration_rebuild_indexes_every_chunk__STO_257` (STO-257's M1 part, acquire
      side; RR-3): a `0001`-only corpus with 25 `indexed` chunks is migrated by the real
      scripts (Task 4 writes `keyword_rebuild_pending`); the next acquire enqueues exactly one
      `rebuild_keyword_index`; once the worker runs it, every indexed chunk has a `chunk_fts`
      row and `keyword_rebuild_pending` is gone. A corpus created new enqueues none at
      acquire. A corpus whose `keyword_options` row was deleted gets one rebuild enqueued at
      acquire, and after it the row holds the configured options.
    - `test_failed_or_cancelled_rebuild_is_reenqueued_at_acquire__STO_283` (STO-283's test
      sentence, SR-14): a rebuild cancelled after its first unit (its `keyword_rebuild` row
      and new tables left) is re-enqueued by the next acquire, once; the new job starts over
      (its first unit rewrites the row) and finishes, and the swapped table holds every
      indexed chunk once; the same for a job ended `failed`.
    - `test_odd_seq_file_rebuilt_when_lock_held__STO_111__STO_113`: a file left with odd `seq`
      (Task 18's killed writer) makes the next acquire (with the lock) enqueue
      `rebuild_vector_file` through `on_os_lock`; search uses SQLite rows until the job runs;
      afterwards a new generation is `file_name` and search uses it (no notice,
      `coverage.file_rows > 0`).
    - `test_checks_wait_for_the_os_lock__STO_115__STO_116`: holder A (child, with the lock) is
      suspended with a file holding stale ids and a leftover `<fp>.<g+1>.vec`; B acquires at
      step 5 without the lock: no vector check runs (file bytes and leftover unchanged; no
      rebuild job); a `rebuild_vector_file` job queued meanwhile stays `queued` through
      several worker ticks (STO-111's test sentence, RR-5); after A's tree is killed, B's
      heartbeat gets the lock and sets the flag, and the checks run once, on B's runner thread
      at its next claim (the worker's thread, recorded by a spy, never the heartbeat thread):
      the stale ids are tombstoned, the leftover and a `*.vec.*.tmp` removed, the delta of
      B's committed rows appended (the delta is then empty), and only then is the queued
      `rebuild_vector_file` claimed (order recorded by a spy). On Windows a leftover mapped by
      a `hold` child is kept and removed at the next check after the child stops (no skip).
    - `test_hook_errors__STO_288`: a keyword check made to raise `STO_DB_BUSY` is logged and
      `recover_moved` and the vector checks still run; `STO_DB_CORRUPT` from a hook gives the
      lease up and halts the corpus. A pending `purge-` file whose move back fails every time
      (on Windows the test holds it open; on POSIX the move seam raises a `PermissionError`
      carrying `winerror = 32`, then an `OSError(EIO)`; branch by platform, no skip): the
      acquire succeeds and keeps the lease, one warning names the file, the file is still in
      `tmp/`, `check_corpus` reports `moved_original_pending`, and a second acquire after a
      release also succeeds; once the handle is closed (or the seam restored) the next acquire
      puts the object back. `collect_orphans` with `apply=False` leaves the file in place.
    - `test_moved_original_restored_after_a_day__STO_343__STO_279`: corpora A and B. Holder
      HA of A (a child) purges object O of version V1 with Task 22's `_after_move` seam
      replaced to print `moved` and block, and its tree is killed after `moved`: O is in A's
      `tmp/` as a `purge-` file, no row transaction committed, and V1 is still `stored`. The
      `time.time` that `collect_tmp` reads is patched 25 hours forward (a fake clock). (1) A lease start of corpus B (its
      `on_acquire` runs M0's `collect_tmp` over every corpus's `tmp/`): the `tmp/purge-*`
      file in A is untouched, and `check_corpus(A)` reports `moved_original_pending`. (2) A
      lease start of corpus A: the hook list's first entry is `recover_moved`, before M0's
      `collect_tmp` hook (the list is read back), and afterwards O is at its object path with
      its original bytes, no `purge-` file remains, and `check_corpus(A)` reports nothing for
      it. (3) The same state with `collect_orphans(A, lease=..., apply=True)` instead of a
      lease start also restores O. A `tmp/` file not named `purge-` and older than 24 h is
      still collected in each case. Every child tree is stopped in `finally`.
  - In `tests/storage/test_rebuild.py`:
    - `test_rebuild_keyword_index_job__STO_283`: with `data.keyword.rebuild_batch_ids = 1000`,
      on 3,500 indexed chunks (seqs 1 to 3,500, a few gaps) and 3 valid indexable artifacts
      the job builds `chunk_fts_new` in 4 chunk units (ranges 1 to 1,000, 1,001 to 2,000,
      2,001 to 3,000 and 3,001 to 3,500, the last ending at `chunk_seq_bound`) plus one
      artifact unit (`2^62 + 1` to `2^62 + artifact_seq_bound`), none raising the epoch; after
      each unit `covered_upto` equals that range's upper end, also for a range whose last ids
      have no chunk (SR-3, RR-6); the row holds the keys `chunk_seq_bound`,
      `artifact_seq_bound`, `options` (with `lexical`) and `covered_upto` (SR-14); a search between units (a second connection) returns the old table's
      results; after the swap `chunk_fts_new` is gone, `count` equals indexed chunks plus valid
      indexable artifacts, results equal the old table's, and `last_reason` is `index`; with
      `trigram` now false `chunk_trgm` is dropped; a swap patched to skip `bump_epoch` raises
      `RuntimeError` and leaves the old tables (the visible set).
    - `test_keyword_rebuild_resumes_after_kill__STO_283__STO_162`: a worker process running the
      job is killed (tree) after two checkpoints; a second worker resumes, skips the done
      units, and the final table holds each row once.
    - `test_rebuild_job_error_classes__STO_283__STO_288`: with the swap patched to raise
      `STO_DB_BUSY` once, the job is `queued` again (not `failed`, Task 10's rule) and succeeds
      at the next claim; `STO_DISK_FULL` leaves it `paused` with `pause_reason = 'disk'`;
      `STO_DB_CORRUPT` halts the corpus; a fence raised mid-job makes the next checkpoint raise
      `LeaseLost`, the worker stops the job, and a new holder finishes it.
    - `test_vector_jobs_wait_for_the_lock_and_stop_without_failure__STO_113__STO_114` (RR-5):
      a holder whose `file_writes_allowed` is false runs the worker for several ticks: a
      queued `rebuild_vector_file` (and a compacting one) stays `queued`, unclaimed, while a
      `collect_orphans` job is claimed and finishes; once writes are allowed the job is
      claimed. A claimed rebuild whose handler meets `FileWritesStopped` (Task 18's predicate
      patched false at its second batch) leaves the job `queued`, with no dead letter, no
      `failed` state and `crash_resumes` unchanged; with the fence raised as well, the requeue
      raises `LeaseLost` and a new holder's recovery requeues the job.
    - `test_lexical_change_during_rebuild_restarts_it__STO_283` (STO-283's test sentence,
      RR-7): a rebuild stopped after two units; Task 6's `CorpusSettings.set` writes a new
      `index.lexical` value (from a store holding no lease), which deletes the row and the new
      tables; the job, resumed, finds the row missing at its next unit, deletes its own
      `job_checkpoints` rows in that unit's transaction and starts over, and the swapped
      tables match the new value (no rows when `index.lexical` is now false; every indexed
      chunk when true). A migration writing `keyword_rebuild_pending` while a rebuild is
      stopped (the fixture `0003` of Task 4) has the same effect.
    - `test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093`: 2,500 indexed
      chunks, trigram on (configured and recorded). The job is run unit by unit through the
      worker with a test seam stopping it after its first unit. Then a supersession commits
      through Task 20's `commit_version` (a chunk inside the covered range loses its
      placement and becomes unindexed; a chunk in an uncovered range likewise; a new chunk is
      added above the start bound), and a `remove_source` removes a source whose chunks lie in
      both ranges; one covered chunk gets a new valid context prefix, so its row changes. The
      job then runs to the end. The corpus also holds valid `table_summary` artifacts and
      valid `context_prefix` artifacts. After the swap the set of `chunk_fts` rowids equals the
      indexed chunks plus the valid `table_summary` and `figure_description` artifacts,
      exactly (no row under a `context_prefix` artifact's index id); the rowids of
      `chunk_trgm_docsize` equal the indexed chunk ids exactly; the changed chunk's row
      matches a word only in its new prefix and not one only in its old prefix;
      `trigram_search` returns no removed chunk and finds the new one; `keyword_rebuild` is
      gone; during the run `covered_upto` rose at each unit and the row held the start
      bounds read at the first unit. The changes cover index ids below and above
      `covered_upto` at the time of their commit (STO-283's test sentence), and an artifact
      made `valid` between units through `ArtifactRepo.set_status` and a direct
      `KeywordIndex.add` (not through `index_changes`, SR-4) is in the swapped table.
    - `test_keyword_rebuild_unit_reads_inside_its_transaction__STO_283`: a seam inside a
      unit's `apply`, after its read and before its writes, signals and blocks on an event.
      While it blocks, a second thread with its own store tries a `commit_version` that makes
      a chunk of that unit's range unindexed: the commit does not complete while the unit's
      transaction is open (single writer; the thread is still inside its write when checked
      after 2 s, with `busy_timeout` long enough not to fail). The event is set; the unit
      commits, then the commit completes and, seeing the raised `covered_upto`, removes the
      chunk's row from `chunk_fts_new` (dual write). After the swap the chunk has no
      `chunk_fts` and no `chunk_trgm_docsize` row. A spy on the unit records that its read and
      its `covered_upto` update ran on the checkpoint's connection inside one transaction
      (`in_transaction` true throughout, one `BEGIN IMMEDIATE`).
    - `test_enqueue_helpers_classes__STO_282__STO_283`: `enqueue_keyword_rebuild`,
      `enqueue_collect_orphans` and `enqueue_history_unsearchable` on a seeded corpus each
      enqueue one job of their kind with cost class `free`, priority -10 and the row estimate
      of the rule above (counts checked against SQL counts), and a second call while it is
      queued returns `None` and enqueues nothing.
    - `test_collect_tmp_skips_vector_tmp_files__STO_279` (SR-21): a `vectors/<fp>.2.vec.1-0a1b2c3d.tmp`
      and a `tmp/purge-<sha>-<uuid>.tmp`, both 48 h old, survive `collect_tmp(apply=True)`,
      which still removes a 48-h-old `vectors/x.tmp` that is not a vector-rebuild file and a
      plain `tmp/` file; the report counts only the removed ones.
    - `test_check_data_home_reports_moved_objects_apart__STO_280` (RR-8): with a
      `tmp/purge-*` file in a corpus and a leftover `backups/registry.db.v1.bak.tmp`,
      `check_data_home` lists the backup file among leftover `*.tmp` files and the moved
      object only under `moved_original_pending`, with its hash, size and age from
      `moved_pending()` (the file's modification time); the moved file is not in the leftover
      list, and no call removes it.
    - `test_check_corpus_reports_moved_objects_and_awaiting_lock__STO_281` (SR-28): a pending
      `purge-` file gives `moved_original_pending` (item 6) with hash, size and age; a vector
      file holding ids with no non-orphan row gives `stale_ids_awaiting_lock` when the
      `worker_leases` row has `holds_os_lock = 0`, and the damage finding of item 5 when it is
      1.
    - `test_collect_orphans__STO_282__STO_103`: seeded: a generation below current, a file above
      current, an unreferenced originals object, an orphan embedding older than the grace and
      one younger, a chunk with no placement in a retained version, a `tmp/` file older than
      24 h. A dry run reports each category and deletes nothing; `apply=True` with the lease
      deletes the old generation, the object, the old orphan, the unplaced chunk and the tmp
      file, keeps the file above current and the young orphan, and raises the epoch with reason
      `orphans`; `freelist_count` drops after the vacuum; with `reuse_grace_hours = 0` the young
      orphan goes too; `ledger_events`, `origin_records` and `extracted_texts` counts are
      unchanged. Fails on M0 (no `collect_orphans`).
    - `test_collect_orphans_keeps_a_locked_original__STO_282__STO_140`: an unreferenced
      originals object whose deletion meets a sharing error: on Windows the test holds the file
      open (a real sharing error); on POSIX the deletion seam is patched to raise a
      `PermissionError` carrying `winerror = 32` (branch by platform, no skip). The deletion is
      tried 5 times with sleeps in [0.05, 0.2] s (the `_sleep` seam records them), the object
      is listed in `kept`, one warning names it, and the other categories are still collected;
      once the handle is closed (or the seam restored) the next collection deletes it.
    - `test_rebuild_derived_gives_same_results__STO_284__MST_019`: a corpus with 2,000 chunks,
      keyword rows and a vector file; record keyword results for 20 expressions and dense
      results for 20 queries; delete `vectors/` and empty `chunk_fts` (a plain SQL `DELETE` in
      a write that raises `index`); `rebuild_derived` enqueues one keyword and one vector job;
      `run_worker(kinds=production_kinds(), idle_exit_s=1)` runs them; every result list equals
      the recorded one (ids and order; scores within `1e-6`).
    - `test_production_kinds__STO_283__STO_282`: `production_kinds()` has exactly the four kinds
      and each value is callable; a worker started with it claims a `collect_orphans` job and
      leaves an unknown kind `queued`.
- [ ] **Step 2: Run them and see them fail**; `test_collect_orphans__STO_282__STO_103` is shown
  to fail on `HEAD` in a scratch worktree (M0 `Maintenance` has no `collect_orphans`), and
  `test_moved_original_restored_after_a_day__STO_343__STO_279` fails there too (M0's
  `collect_tmp` deletes the day-old `purge-` file at B's lease start); quote the runs.
- [ ] **Step 3: Implement** `rebuild.py`, `jobkinds.py` (imports the handlers; no other logic),
  `collect_orphans`, the `collect_tmp` exceptions, the `check_corpus` and `check_data_home`
  findings and the four `Maintenance` methods in `maintenance.py`, their protocol entries in
  `protocols.py`, and the three recorded changes in `storage/worker.py`.
- [ ] **Step 4: Run (PASS) on 3.13 and 3.12, ruff, commit**
  `M1 P1 task 21: rebuilds, orphan collection and lease-start checks`.

### Task 22: Originals purge by a superseded holder

Wave 4 (moved from wave 5 on 2026-11-30: Task 20's expiry calls `release`), after Tasks 1,
4 and 5 and review unit R1; reviewed alone in R11 before Tasks 20 and 21.

**Files:**
- Change: `src/retrellysrag/storage/originals.py`, `src/retrellysrag/storage/protocols.py`
  (`OriginalsStore` gains `release`, `recover_moved`, `moved_pending` and the value type
  `MovedObject`; SR-26), `tests/storage/test_protocols.py` (`MovedObject` added to
  `STORAGE_RESULT_TYPES`, so M0's `test_protocol_returns_are_model_dataclasses__MST_041`
  accepts it)
- Create: `tests/storage/test_purge_superseded_holder.py`

**Interfaces:**
- Consumes: M0 `DirOriginalsStore`, `replace_with_retry`, and `SqliteCorpusStore.fence_check`,
  which applies the heartbeat rule (STO-198, through the installed lease verifier) and reads
  the fence (`corpus_meta.lease_generation`, STO-197) in a read transaction, outside any write
  transaction (SR-17).
- Produces:
  ```python
  # storage/protocols.py
  @dataclass(frozen=True)
  class MovedObject: content_sha256: str; size: int; age_s: float     # age = now - the file's mtime (RR-15)
  # storage/originals.py
  class DirOriginalsStore:
      def purge(self, content_hashes: Iterable[str], *, lease: LeaseToken | None = None) -> PurgeReport   # unchanged signature
      def release(self, source_version_ids: Iterable[str], *, lease: LeaseToken) -> PurgeReport
          # release_originals (STO-143 as reviewed, SR-7): the per-version form of the purge
      def recover_moved(self, lease: LeaseToken) -> int     # new: moved objects put back; Task 21 calls it at lease start
      def moved_pending(self) -> list[MovedObject]          # new: every tmp/purge-* file; any process, no lock (RR-9)
  PURGE_PREFIX = "purge-"                                   # the moved-file name prefix collect_tmp skips (Task 21)
  ```
- Ownership of choice 3's pieces: this task (`storage/originals.py`) owns the move, the
  move-back, `release`, `recover_moved`, `moved_pending`, the purge mutex and
  `PURGE_PREFIX`. Task 21
  (`storage/maintenance.py`, `storage/rebuild.py`) owns the `collect_tmp` exception for
  `PURGE_PREFIX` files, the `check_corpus` finding built on `moved_pending`, `recover_moved` at
  the front of `on_acquire` and inside `collect_orphans`, and the test of a holder killed after
  its move.
- Behaviour fixed here (choice 3; spec 02 STO-143 as Task 1 revises it):
  1. lease check and `fence_check` outside any write transaction (M0);
  2. seam `_before_move()`; each object is moved with `replace_with_retry` to
     `tmp/purge-<sha256>-<uuid7>.tmp` in the corpus directory, and its modification time is
     set to now (`os.utime`); a move that fails keeps the object and its row (`failed`);
     then the seam `_after_move()`. No age rule touches the moved file: `collect_tmp` skips
     `purge-` files (Task 21);
  3. the fenced row transaction as M0 (`original_purged` events, `original_state = 'purged'`,
     epoch reason `originals`);
  4. after the commit, the moved files are deleted (with the file retry rule) and empty
     fan-out directories removed; a delete that fails leaves a `purge-` file whose content
     has no `stored` version, which the next `recover_moved` deletes; a moved file already
     gone (a successor's `recover_moved` handled it) counts as done (`missing_ok`);
  5. if the transaction is refused (`LeaseLost`) or raises, each moved file goes back to its
     object path; when an object already exists there (a successor's `put` wrote it again,
     same bytes by content address), the moved copy is deleted instead; a moved file already
     gone (a successor's `recover_moved` at its acquire put it back or deleted it while this
     holder stalled) counts as done, not as an error (`missing_ok`); then the error is
     re-raised (`LeaseLost`: the purge stops, the M0 lease gives the lease up);
  6. `recover_moved` first runs `fence_check` (the fence read and the heartbeat rule, SR-17;
     `LeaseLost` before any file is touched), then puts back every `tmp/purge-<sha256>-*.tmp`
     whose hash has a version with `original_state = 'stored'` (an object at the path wins,
     as in 5), and deletes the others; `purge` and `release` run it first. Each move back or deletion uses
     STO-140's file retry rule; a file that still fails (a sharing error or any other
     `OSError`) is logged at warning with its hash, left in place (`moved_pending` keeps
     listing it, so `check_corpus` reports it) and skipped; the call goes on and returns the
     count put back. Only `LeaseLost` (the fence) and `STO_DB_CORRUPT` propagate.
  7. **The purge mutex** (SR-17): one `threading.Lock` per corpus in the process, held by
     `purge`, `release` and `recover_moved` from their first step to their last, so a
     `collect_orphans` (or a lease start) in the same process never undoes a purge in flight.
  8. **`release(source_version_ids, lease)`** (SR-7) runs steps 1 to 6 per version: step 3
     sets `original_state = 'purged'` and writes one `original_purged` event for each named
     version only; steps 2 and 4 move and delete an object only when no version outside the
     named ones holds it as `stored` (its `ref_count` is zero after the commit), in which case
     step 3 also deletes its `originals` row; an object another version still holds keeps
     its file and row, and the named version's event has `bytes_freed` 0.
  9. **`moved_pending()`** (RR-9, RR-15) lists every `tmp/purge-*` file of the corpus as a
     `MovedObject`: the content hash from the name, the size, and the age (now minus the
     file's modification time, which step 2 set to the time of the move). It reads the
     directory only, takes no lock, mutex or lease, and changes nothing, so any process may
     call it (`check_data_home`, `check_corpus`, P5's purge report).
  Error classes: `LeaseLost` at step 1 or 3 stops the purge (after step 5); `STO_DISK_FULL`
  in step 3 is handled as `LeaseLost` for the files (moved back) and re-raised; a sharing
  error in a move is retried by the file retry rule, then the object is reported `failed`.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_purge_superseded_holder.py`
  (in-process, the seam stopping holder A's purge thread deterministically between its
  fence check and its first move; every thread joined in `finally`):
  - `test_stalled_purge_leaves_successor_object__STO_343__STO_143`: version V1 stores object
    O; A (generation 1) starts `purge([O])` and blocks in `_before_move`; the test raises the
    fence to 2 (successor B); B `put`s the same bytes (`existed` is true) and commits version
    V2 with `original_state = 'stored'`; A is released: its row transaction raises `LeaseLost`;
    afterwards O exists at `originals/<aa>/<O>` with the original bytes, `tmp/` holds no
    `purge-` file, `originals` has its row, V1 and V2 are `stored`, and no `original_purged`
    event exists. Fails on M0 (A deletes O; the row stays with no file).
  - `test_successor_put_during_move_keeps_one_object__STO_343`: A blocks after its moves (a
    second seam position, `_after_move`); B's `put` finds O gone and writes it again; A's
    refused transaction finds O present and deletes its moved copy; O's bytes equal the
    original. A variant: while A blocks after its move, B's `recover_moved` (B's acquire)
    puts the moved file back first; A's refused transaction then finds its moved file gone,
    raises only `LeaseLost` (no `FileNotFoundError`), and O is intact.
  - `test_purge_by_current_holder_completes__STO_143`: with no successor the purge commits,
    the object and its moved copy are gone, `bytes_freed` is the object's size once, the
    fan-out directory is removed, and the events are as M0's test states (the M0 test
    `test_purge_originals__STO_143` still passes).
  - `test_moved_object_survives_collect_tmp_while_in_flight__STO_343__STO_279`: with A blocked
    after the move of an object created 48 h ago, `collect_tmp(apply=True)` leaves the moved
    file.
  - `test_recover_moved_after_crash__STO_343__STO_061`: a `purge-` file left as a crash would
    leave it (moved, no commit) is listed by `moved_pending` with its hash and age, is put back
    by `recover_moved` while its version is `stored`, and is deleted when no version is
    `stored`; afterwards `moved_pending` is empty; a `tmp/` file not named `purge-` is never
    touched by `recover_moved`. With the fence raised above the token's generation,
    `recover_moved` raises `LeaseLost` and touches no file (SR-17).
  - `test_moved_pending_lists_hash_size_and_age__STO_143` (STO-143's test sentence, RR-9,
    RR-15): after a move whose modification time the test sets 90 s back, `moved_pending()`
    called from a second store object holding no lease, while another thread holds the purge
    mutex, returns at once one `MovedObject` with the object's hash, its size and an age
    between 90 and 100 s, and the directory listing is unchanged.
  - `test_release_originals_per_version__STO_143` (STO-143's test sentence, SR-7): object O
    held by versions V1 (`expired`) and V2 (`stored`, current): `release([V1])` keeps O's file
    and `originals` row, sets V1 `purged` and writes V1's `original_purged` event with
    `bytes_freed` 0, and leaves V2 `stored`; then with V2 expired as well, `release([V2])`
    moves and deletes O, deletes its row, and V2's event has `bytes_freed` equal to O's size;
    `release([V3, V4])` of two versions sharing one object deletes it once (the report's
    `bytes_freed` counts it once, each event its whole size).
  - `test_purge_reads_fence_before_moving__STO_143__STO_197` (STO-197's and STO-198's M1
    parts, SR-17): with the fence raised to a successor's generation before `purge` starts,
    `purge` raises `LeaseLost` with no file moved (the `_before_move` seam is never reached);
    with the holder's own last heartbeat older than `lapse_s - heartbeat_s` and a successor
    in the registry row, it raises `LeaseLost` the same way; with no successor, the stale
    heartbeat is renewed first and the purge proceeds. While a `purge` blocks in
    `_after_move`, a `recover_moved` on another thread of the same process waits for the
    purge mutex and, once the purge commits, finds nothing to put back (the moved file
    already deleted).
- [ ] **Step 2: Run them and see them fail** on `HEAD` in a scratch worktree (M0 deletes the
  object before the transaction); quote the run.
- [ ] **Step 3: Implement** the steps above in `originals.py`, and the three methods and
  `MovedObject` in the `OriginalsStore` protocol (`protocols.py`); keep `PurgeReport` and the
  M0 docstring updated to choice 3.
- [ ] **Step 4: Run (PASS) on 3.13 and 3.12 with `tests/storage/test_originals.py`, ruff,
  commit** `M1 P1 task 22: originals purge by a superseded holder`.

### Task 23: Epoch noticing and relocation

**Files:**
- Create: `src/retrellysrag/storage/notice.py`, `tests/storage/test_notice.py`
- Change: `src/retrellysrag/storage/registry.py` (`set_corpus_path`)

**Interfaces:**
- Consumes: `SqliteCorpusStore` (`open`, `read`, `write`, `bump_epoch`, `fence_check`,
  `close`), `LeaseToken`, `EpochState` (M0), `SqliteRegistry` (`get_corpus`, `_check_dir`, `_read_corpus_meta`).
  From Task 18: the mapped-file holder's `on_epoch_change(corpus_uid, old, new)` and
  `forget_corpus(corpus_uid)`.
- Produces:
  ```python
  # storage/notice.py
  EpochCallback = Callable[[str, EpochState, EpochState], None]
  class EpochWatch:                          # one per process (choice 8)
      def on_change(self, callback: EpochCallback, *, graph_only: bool = False) -> None
      def on_relocated(self, callback: Callable[[str], None]) -> None
      def check(self, corpus_uid: str, txn: ReadTxn) -> EpochState     # one PK lookup (STO-153)
      def forget(self, corpus_uid: str) -> None
  class CorpusHandles:                       # read stores of one process, reopened on relocation
      def __init__(self, registry: SqliteRegistry, cfg: ConfigService, watch: EpochWatch) -> None
      @contextmanager
      def reading(self, corpus_uid: str, *, query_id: str | None = None) -> Iterator[ReadTxn]
      def close(self) -> None
  # storage/registry.py
  class SqliteRegistry:
      def set_corpus_path(self, corpus_uid: str, new_path: Path, *, lease: LeaseToken) -> CorpusRecord
      # the lease is required: the epoch raise is a content write of the holder (STO-053), and
      # P5's restore and move take the lease first (OPS-161)
  ```
  `EpochWatch.check` runs `SELECT epoch, changed_at, last_reason, graph_generation FROM
  index_epoch WHERE id = 1` in the caller's read transaction and compares it with the state
  it keeps per corpus (under a lock). First sight of a corpus: record it, call no
  `on_change` callback. A later epoch: record it, then call each `on_change` callback with
  `(corpus_uid, old, new)`, and each `graph_only` callback only when `graph_generation`
  changed (STO-154). An older epoch (a read transaction that began before a newer one was
  checked) changes nothing. When `last_reason` is `relocated`, on first sight or on a
  change, call each `on_relocated` callback. The watch starts no thread and never polls.
  `CorpusHandles.reading` takes the current read store of the corpus (opening it at the
  registry's path on first use), counts the reader in, opens a read transaction, calls
  `watch.check`, yields the transaction, and counts the reader out. Its `on_relocated`
  callback re-reads the registry row; when the path differs it retires the current store
  (closed when its last reader leaves, so a query in flight finishes on the old files),
  calls `watch.forget(uid)`, and the next `reading` opens the store at the new path. When
  the path is the same (the new directory's database carries `relocated` too, after a move)
  it does nothing.
  `set_corpus_path`: checks `new_path` as `register` does (a directory, STO-013 rules, a
  `corpus.db` whose `corpus_uid` is this corpus's, else `STO_NOT_OUR_DB`), runs
  `fence_check(lease)` on the old database (a stale lease raises `LeaseLost` before anything
  is written), updates `corpora.path` and `location_kind` (`home` under `<data
  home>/corpora/`, else `external`), commits, and then, as the operation's last write to the
  old database, opens it for writing and raises its epoch with reason `relocated` in one
  lease-carrying transaction (fenced by `lease`, STO-197). There is no path without the lease.
  It writes nothing else to either database, leaves the old
  directory in place, and does not change `graph_generation`. If the old database cannot be
  written, the registry already names the new path; the error is raised to the caller
  (P5's restore and move operations report it).

  How Task 18 plugs in: the engine (P4) constructs one `EpochWatch` and registers Task 18's
  mapped-file holder: `watch.on_change(holder.on_epoch_change)` marks the corpus's mappings
  for a check, and the next dense search compares `embedding_spaces.file_name` and
  `file_generation` in its own read transaction with the mapped header and remaps only when
  they differ; `watch.on_relocated(holder.forget_corpus)` drops the corpus's mappings. A
  search in flight keeps its own reference to the mapping, so its pages stay valid until it
  ends (on Windows the old file stays open until then).

**Error boundary.** `last_reason = relocated` (STO-155): reopen at the new path; the query
in flight finishes on the old files (degrade nothing). Registry read failure inside the
relocation callback: the current store stays in use, a warning is logged, and the next query
tries again. Opening the store at the new path fails: that query raises the open error (as a
first open would), and the next one tries again. A drop callback that raises: logged at
warning with the corpus and the callback's name, the other callbacks still run, and the
watch state is updated (a failing cache must not hide the change from the others).

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_notice.py`. Epoch raises
  come from `tests.support.epoch_proc bump` (another process) or a second store in this
  process; the graph counter is raised by a test `UPDATE index_epoch SET graph_generation =
  graph_generation + 1` inside a write that also calls `bump_epoch` (the graph tables are
  M5).
  - `test_epoch_change_runs_drop_callbacks__STO_153`: a stand-in callback records calls.
    The first check of a corpus calls nothing; a second check without a change calls
    nothing; after another process raises the epoch, the next check calls the callback
    once with the old and new states; a further check calls nothing. A spy around the read
    transaction counts exactly one statement per `check`, and `threading.active_count()` is
    unchanged by creating the watch and checking.
  - `test_graph_derived_state_dropped_only_on_graph_change__STO_153`: a `graph_only`
    stand-in is not called for an epoch raised with reason `embeddings`, and is called once
    when `graph_generation` also rose.
  - `test_an_older_snapshot_does_not_move_the_watch_back__STO_153`: a read transaction
    opened before a raise is checked after a newer one: no callback, and `check` on a fresh
    transaction afterwards calls nothing (the stored state did not go back).
  - `test_mapped_generation_stand_in_drops_only_on_generation_change__STO_153`: a stand-in
    holder written the way Task 18's holder plugs in (mark on change, verify against
    `embedding_spaces.file_generation` on next use) keeps its mapping object across an epoch
    raised by an `embeddings` batch and replaces it after a raise that also set
    `file_generation` from 1 to 2. Task 18's own test proves the real holder.
  - `test_failing_callback_does_not_hide_the_change__STO_153`: the first callback raises;
    the second is still called, one warning is logged, and the next check calls nothing.
  - `test_set_corpus_path_raises_relocated_last__STO_155`: a corpus at A is copied to B with
    no store open (`shutil.copytree`); with the lease held, `set_corpus_path(uid, B,
    lease=token)` returns the record at B; the registry row says B; A's database has its
    epoch raised by one with `last_reason = 'relocated'` and `graph_generation` unchanged;
    B's database is byte-identical to before the call; a `B` whose `corpus_uid` differs is
    refused with `STO_NOT_OUR_DB` and nothing changes; a read-only registry refuses with
    `STO_REGISTRY_READONLY`; a token of a generation below A's fence raises `LeaseLost` and
    neither the registry row nor A's epoch changes; a call without `lease` is a `TypeError`.
  - `test_process_reopens_at_new_path_after_relocation__STO_155`: `CorpusHandles` with a
    stand-in `on_relocated` holder. A query is in flight on A (inside `reading`, having read
    one `sources` row); a second `SqliteRegistry` (as another process would) runs
    `set_corpus_path(uid, B, lease=token)`, holding the lease, after B received one extra
    source row; the in-flight query
    reads again and still sees A's rows only, and ends normally. The next `reading` sees
    `relocated`, re-reads the registry, opens B (the extra row is visible), the stand-in
    holder was told once, and A's store is closed once the in-flight query has left (its
    connection is closed: `_conn is None`). A further `reading` on B, whose database also
    carries no `relocated` change, reopens nothing.
  - `test_moved_directory_carrying_relocated_does_not_loop__STO_155`: the corpus directory is
    moved A to B after `set_corpus_path` raised `relocated` in it (the database at B now
    reads `relocated` as its last reason): one reopen happens, then queries on B reopen
    nothing.
- [ ] **Step 2: Run** them; they fail at import (`storage.notice` missing) and on the missing
  `set_corpus_path`.
- [ ] **Step 3: Implement** `notice.py` and `set_corpus_path` as in Interfaces. On Windows
  every store and copy in the tests is closed before a directory is copied or moved, and the
  test stops nothing it did not start.
- [ ] **Step 4: Run** the new file, `tests/storage/test_registry.py` and
  `tests/storage/test_vecfile.py` (Task 18's holder with the watch), both Pythons, ruff.
  Commit: `M1 P1 task 23: Epoch noticing and relocation`.

### Task 24: Disk usage and counts

**Files:**
- Create: `src/retrellysrag/storage/usage.py`, `tests/storage/test_usage.py`

**Interfaces:**
- Consumes: Tasks 16 to 18 (`coverage`, the vector-file headers); `SqliteCorpusStore`;
  `DirOriginalsStore` (M0).
- Produces:
  ```python
  @dataclass(frozen=True) class VectorFileUsage: fingerprint: str; state: str; generation: int; file_name: str; bytes: int
  @dataclass(frozen=True) class OriginalsUsage: stored_once: int; counting_versions: int; purged_versions: int; never_stored_versions: int
  @dataclass(frozen=True) class Reclaimable: free_pages: int; tombstoned_vector_rows: int; orphan_embeddings: int; old_generations: int; retired_spaces: int
  @dataclass(frozen=True) class DiskUsage:
      database: dict[str, int]       # text, keyword_index, embeddings, graph, provenance, tables_and_figures, artifacts, jobs_and_reports, other
      estimated: bool                # True when dbstat is absent (STO-301, open point 8)
      wal: int; vector_files: tuple[VectorFileUsage, ...]; ann_indexes: int; originals: OriginalsUsage
      figure_crops: int; evals: int; tmp: int; migrations_backups: int; reclaimable: Reclaimable
  @dataclass(frozen=True) class CorpusCounts: sources: int; versions_by_status: dict[str, int]; chunks: int
      indexed_chunks: int; coverage: dict[str, Coverage]     # per fingerprint
  def disk_usage(store: SqliteCorpusStore, corpus_dir: Path) -> DiskUsage       # STO-301
  def corpus_counts(store: SqliteCorpusStore) -> CorpusCounts                    # STO-302
  ```
- Behaviour fixed here: the table-to-category map is one constant in `usage.py` covering
  every table of spec 02 section 5 that exists, and a test fails when a table exists that the
  map does not name (so a later table is placed on purpose): text = `chunks`,
  `extracted_texts`; keyword index = `chunk_fts*`, `chunk_trgm*`; embeddings =
  `embedding_spaces`, `embeddings`; graph = `graph_*`; provenance = `sources`,
  `source_versions`, `ledger_events`, `origin_records`, `date_candidates`, `secret_findings`,
  `originals`, `chunk_placements`, `chunk_regions`; tables and figures = `tables`,
  `table_cells`, `figures`; artifacts = `derived_artifacts`, `derivation_links`; jobs and
  reports = `jobs`, `job_checkpoints`, `run_reports`, `dead_letters`, `work_items`; other =
  the rest. With `dbstat` each category is `sum(pgsize)` by `name` (tables and their
  indexes, FTS5 shadow tables by prefix); without it, each table's share of the file is
  estimated from `count(*)` times its average row size (`page_size * page_count` split by row
  counts) and `estimated` is true. The probe is a private function `_has_dbstat(txn)`, which
  the absent-branch test replaces. Both functions read in one read transaction; file sizes
  are read after it, and a file that vanishes meanwhile counts 0.

- [ ] **Step 1: Write the failing tests** in `tests/storage/test_usage.py`.
  - `test_disk_usage_categories__STO_301`: on a seeded corpus (chunks, keyword rows, a float16
    space with a file and one older generation, a table, an artifact, a job, a stored and a
    purged original, a `tmp/` file, a migration backup, an evals report) every category of
    STO-301 is present and non-negative; `vector_files` lists the space's state and
    generation; `originals.stored_once` counts a shared object once while
    `counting_versions` counts it per version; `reclaimable.old_generations` equals the older
    file's size; the database categories sum to the database file size within one page per
    table; the test prints whether `dbstat` was present so the CI log records each system
    (Review Focus 2).
  - `test_disk_usage_without_dbstat_is_estimated__STO_301`: with `_has_dbstat` replaced to
    return false, `estimated` is true, every database category is still present, and the sum
    is within 10 % of the file size.
  - `test_every_table_has_a_category__STO_301`: every table in `sqlite_master` of a fully
    migrated corpus is named by the category map.
  - `test_corpus_counts_in_one_snapshot__STO_302`: a writer thread with its own store commits,
    in single transactions, one source with one current version and one indexed chunk, 200
    times; 200 `corpus_counts` calls made meanwhile each satisfy `sources ==
    versions_by_status["current"] == indexed_chunks` (one snapshot); the final call counts 200;
    `coverage` holds the STO-105 fields per fingerprint; the thread is joined in `finally`.
- [ ] **Step 2: Run them and see them fail** (import error, then assertions); quote the run.
- [ ] **Step 3: Implement** `usage.py`.
- [ ] **Step 4: Run (PASS) on 3.13 and 3.12, ruff, commit**
  `M1 P1 task 24: disk usage and counts`.

### Task 25: Phase completion

**Agent:** the coordinator.

- [x] **Step 1:** Run the completion checks below and record each result in the kickoff's
  state table.
- [x] **Step 2:** Every review unit's outcome and every deferred finding is in the state
  table; a finding deferred past P1 has its own requirement and phase.
- [ ] **Step 3:** Set this plan's status to complete with the commit, and the phase map's P1
  row; commit `M1 P1 complete`; push and watch CI on the three systems.

## Requirement map

Every ID the phase map places in P1, with the task that implements it and the test that
verifies it. Test paths are under `tests/`. Some P1 IDs have clauses that a later phase
tests (for example DAT-074's enqueue when the key turns off, or STO-153's result-cache
drop); the phase map's section 5 lists each such clause with its phase.

| ID | Task | Test |
|---|---|---|
| CFG-003 | 6 | config/test_corpus_layer.py::test_corpus_layer_applies_only_to_named_corpus__CFG_003 |
| CFG-035 | 6 | config/test_corpus_layer.py::test_corpus_settings_rows_are_the_layer__CFG_035 |
| CFG-036 | 6 | config/test_corpus_layer.py::test_corpus_layer_holds_no_machine_or_security_data__CFG_036 |
| CFG-037 | 6 | config/test_corpus_layer.py::test_fixed_and_meta_facts_read_only__CFG_037 |
| CFG-038 | 6 | config/test_corpus_layer.py::test_settings_write_raises_epoch_for_affecting_keys__CFG_038 |
| CFG-352 | 6 | config/test_corpus_layer.py::test_bad_corpus_rows_ignored_with_corpus_named__CFG_352 |
| DAT-010 | 14 | storage/test_chunks.py::test_placement_text_equals_extracted_span__DAT_010 |
| DAT-011 | 14 | storage/test_chunks.py::test_chunk_exists_while_retained_placement__DAT_011 |
| DAT-012 | 14 | storage/test_chunks.py::test_live_and_indexed_flags__DAT_012 |
| DAT-038 | 13 | storage/test_documents.py::test_origin_records_never_deleted_while_ledger_entry_exists__DAT_038 |
| DAT-071 | 13 | storage/test_documents.py::test_update_version_allows_only_dat_071_fields__DAT_071 |
| DAT-072 | 20 | ingest/test_propagate.py::test_unindexed_chunks_leave_indexes_on_supersession__DAT_072 |
| DAT-073 | 20 | ingest/test_commit.py::test_ledger_event_per_status_change__DAT_073 |
| DAT-074 | 20 | ingest/test_propagate.py::test_history_searchable_keeps_superseded_indexed__DAT_074 |
| DAT-075 | 20 | ingest/test_propagate.py::test_superseded_and_removed_keep_text_and_placements__DAT_075 |
| DAT-076 | 20 | ingest/test_propagate.py::test_expiry_retention_rules__DAT_076 |
| DAT-077 | 20 | ingest/test_propagate.py::test_expiry_effects_and_original_release__DAT_077 |
| DAT-140 | 15 | storage/test_artifacts.py::test_artifact_needs_generator_fingerprint_and_link__DAT_140 |
| DAT-141 | 15 | storage/test_artifacts.py::test_context_inputs_recorded_and_reach_dependents__DAT_141 |
| DAT-142 | 15 | storage/test_artifacts.py::test_links_record_input_hash_without_cap__DAT_142 |
| DAT-143 | 15 | storage/test_artifacts.py::test_links_queryable_both_ways_transitively__DAT_143 |
| DAT-144 | 15 | storage/test_artifacts.py::test_artifact_resolves_as_artifact_never_chunk__DAT_144 |
| DAT-145 | 15 | storage/test_artifacts.py::test_input_fingerprint_recomputed_without_model__DAT_145 |
| DAT-146 | 15 | storage/test_artifacts.py::test_artifact_id_never_changes__DAT_146 |
| DAT-147 | 20 | ingest/test_commit.py::test_index_entries_are_assets_removed_with_chunks__DAT_147 |
| DAT-160 | 20 | ingest/test_commit.py::test_propagation_is_one_transaction__DAT_160 |
| DAT-161 | 20 | ingest/test_commit.py::test_unchanged_sync_runs_nothing__DAT_161 |
| DAT-162 | 20 | ingest/test_commit.py::test_new_version_with_same_chunks_invalidates_nothing__DAT_162 |
| DAT-163 | 20 | ingest/test_propagate.py::test_artifact_over_two_sources__DAT_163 |
| DAT-164 | 20 | ingest/test_propagate.py::test_stale_and_tombstoned_not_reported_valid__DAT_164 |
| DAT-165 | 20 | ingest/test_propagate.py::test_regeneration_identity__DAT_165 |
| DAT-166 | 20 | ingest/test_propagate.py::test_reprocess_runs_full_propagation__DAT_166 |
| DAT-170 | 20 | ingest/test_propagate.py::test_audit_reports_without_rollback__DAT_170 |
| DAT-171 | 20 | ingest/test_propagate.py::test_audit_empty_after_each_operation__DAT_171 |
| DAT-280 | 20 | ingest/test_commit.py::test_commit_logs_without_text__DAT_280 |
| MST-011 | 19 | tiers/test_indexing.py::test_one_chunk_universe__MST_011 |
| MST-019 | 21 | storage/test_rebuild.py::test_rebuild_derived_gives_same_results__STO_284__MST_019 |
| MST-063 | 14 | storage/test_chunks.py::test_shared_chunk_one_row_two_placements__MST_063 |
| MST-064 | 19 | tiers/test_indexing.py::test_index_text_never_quoted__MST_064 |
| SEC-220 | 4 | storage/test_m1_schema.py::test_corpus_dirs_vectors_evals_private__SEC_220 |
| STO-032 | 12 | storage/test_approvals.py::test_two_processes_approve_one_request_once__STO_032 |
| STO-073 | 4 | storage/test_m1_schema.py::test_embeddings_has_no_foreign_key_to_chunks__STO_073 |
| STO-090 | 16 | storage/test_keyword.py::test_snake_case_is_one_token_and_phrases_work__STO_090 |
| STO-091 | 16 | storage/test_keyword.py::test_ident_column_filled_when_recorded_on__STO_091 |
| STO-092 | 16 | storage/test_keyword.py::test_identifier_splitting__STO_092 |
| STO-093 | 16 | storage/test_keyword.py::test_rows_follow_add_and_remove__STO_093 |
| STO-094 | 16 | storage/test_keyword.py::test_trigram_table_written_and_searched__STO_094 |
| STO-095 | 16 | storage/test_keyword.py::test_search_returns_ids_and_scores_with_sql_filters__STO_095 |
| STO-096 | 16 | storage/test_keyword.py::test_artifact_rows_under_index_ids__STO_096__STO_108 |
| STO-097 | 21 | storage/test_lease_start_checks.py::test_keyword_options_change_enqueues_one_rebuild__STO_097 |
| STO-100 | 17 | storage/test_embeddings.py::test_vectors_normalized_then_cast__STO_100 |
| STO-101 | 17 | storage/test_embeddings.py::test_space_rows_and_first_space_active__STO_101 |
| STO-102 | 17 | storage/test_embeddings.py::test_find_and_copy_by_index_text_hash__STO_102 |
| STO-103 | 17 | storage/test_embeddings.py::test_orphaning_keeps_rows_for_reuse__STO_103 |
| STO-104 | 17 | storage/test_embeddings.py::test_embed_batch_is_one_fenced_transaction__STO_104 |
| STO-105 | 17 | storage/test_embeddings.py::test_coverage_and_wanting__STO_105 |
| STO-106 | 17 | storage/test_embeddings.py::test_get_vectors_returns_float32_and_omits_missing__STO_106 |
| STO-107 | 18 | storage/test_vecfile.py::test_delete_space__STO_107 |
| STO-108 | 17 | storage/test_embeddings.py::test_artifact_index_ids__STO_108 |
| STO-109 | 17 | storage/test_embeddings.py::test_add_replaces_and_old_vector_serves_until_commit__STO_109 |
| STO-110 | 18 | storage/test_vecfile.py::test_invalid_header_falls_back_and_queues_one_rebuild__STO_110 |
| STO-111 | 18 | storage/test_vecfile.py::test_seq_protocol_never_accepts_mixed_counters__STO_111 |
| STO-112 | 18 | storage/test_vecfile.py::test_capacity_fixed_and_next_generation_on_overflow__STO_112 |
| STO-113 | 18 | storage/test_vecfile.py::test_rebuild_from_sqlite_reproduces_vectors__STO_113__STO_104 |
| STO-114 | 18 | storage/test_vecfile.py::test_compaction_copies_live_rows__STO_114 |
| STO-115 | 18 | storage/test_vecfile.py::test_tombstone_after_commit_and_stale_ids__STO_115 |
| STO-116 | 18 | storage/test_vecfile.py::test_mapped_generation_unlink_by_platform__STO_116 |
| STO-117 | 18 | storage/test_vecfile.py::test_candidates_confirmed_and_rescored__STO_117 |
| STO-120 | 18 | storage/test_vecfile.py::test_delta_scored_and_large_delta_notice__STO_120 |
| STO-121 | 18 | storage/test_vecfile.py::test_exact_search_equals_brute_force__STO_121 |
| STO-122 | 18 | storage/test_vecfile.py::test_matrix_float32_never_converted_per_query__STO_122 |
| STO-123 | 18 | storage/test_vecfile.py::test_open_vector_files_lru__STO_123 |
| STO-125 | 18 | storage/test_vecfile.py::test_sqlite_scan_without_usable_file__STO_125 |
| STO-153 | 23 | storage/test_notice.py::test_epoch_change_runs_drop_callbacks__STO_153 |
| STO-155 | 23 | storage/test_notice.py::test_process_reopens_at_new_path_after_relocation__STO_155 |
| STO-282 | 21 | storage/test_rebuild.py::test_collect_orphans__STO_282__STO_103 |
| STO-283 | 21 | storage/test_rebuild.py::test_rebuild_keyword_index_job__STO_283 |
| STO-284 | 21 | storage/test_rebuild.py::test_rebuild_derived_gives_same_results__STO_284__MST_019 |
| STO-301 | 24 | storage/test_usage.py::test_disk_usage_categories__STO_301 |
| STO-302 | 24 | storage/test_usage.py::test_corpus_counts_in_one_snapshot__STO_302 |
| STO-341 | 7 | storage/test_reopen_after_crash.py::test_open_right_after_killing_a_writer__STO_341 |
| STO-342 | 8 | storage/test_lease_released_at.py::test_takeover_after_clean_exit_of_a_stalled_holders_successor__STO_342 |
| STO-343 | 18 | storage/test_vecfile.py::test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195 |
| STO-344 | 9 | config/test_relative_data_home.py::test_relative_argument_resolved_once_at_start__STO_344 |
| STO-345 | 10 | storage/test_epoch_guard_m1.py::test_trigger_write_to_visible_table_needs_epoch__STO_345 |
| STO-346 | 11 | storage/test_querylog_no_wait.py::test_query_log_open_never_waits_on_another_process_lock__STO_346 |
| STO-347 | 25 | storage/test_busy_cap.py::test_job_busy_every_run_fails_at_the_first_requeue_reaching_the_cap__STO_347 |
| TIR-025 | 19 | tiers/test_indexing.py::test_index_changes_no_model_file_or_transaction__TIR_025 |
| TIR-026 | 19 | tiers/test_indexing.py::test_delta_jobs_embed_and_eager_only__TIR_026 |
| TIR-027 | 19 | tiers/test_indexing.py::test_index_text_lines_and_hash__TIR_027 |
| TIR-029 | 19 | tiers/test_indexing.py::test_table_summary_indexed_under_artifact_id__TIR_029 |

## Completion checks

P1 is complete when all of these hold, on CI for Windows, macOS and Linux with Python 3.12
and 3.13:

1. `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md`
   prints `untested: 0`.
2. The requirement map check (Task 2) passes: every row names a collectable, unskipped test
   carrying its ID, and the rows are exactly the P1 IDs of the phase map.
3. The M1 parts of M0-placed requirements (the tables under "Carry-forward from M0 placed in
   P1": STO-053, STO-061, STO-143, STO-151, STO-166, STO-195, STO-197, STO-198, STO-230,
   STO-252, STO-253, STO-255, STO-257, STO-279, STO-280, STO-281, STO-320, CFG-053, and
   SEC-301's `numpy` part) have the passing tests the tasks name.
4. `uv run pytest` and `uv run --isolated --python 3.12 pytest` pass; `uv run ruff check` and
   `uv run ruff format --check` pass; the spec check reports no problem.
5. The licence scan, register check and lock checks pass with `numpy` in the lock.
6. Every review unit is reviewed, every finding fixed, deferred with a place, or brought to
   the owner, and the kickoff's state table records each outcome.
7. CI is green on all seven jobs.
