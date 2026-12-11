# M1 P2 Task 1: specs 02 and 04

Spec writer report. Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, choices 1 to 3 and Task 1;
plan review `docs/plans/reviews/m1-p2-plan-review.md`, PR-03, PR-07, PR-17, PR-21, PR-39.
Files changed: `docs/specs/02-storage.md` (654 lines), `docs/specs/04-retrieval-tiers.md` (630
lines). No requirement ID added, removed or renumbered. Code read: `storage/jobs.py`
(`enqueue`, `checkpoint`, `record_failure`), `ingest/commit.py` (`PropagationReport`),
`ingest/propagate.py` (`regenerate_artifact`), `tiers/indexing.py` (`index_changes`,
`IndexDelta`), `storage/usage.py` (`CATEGORY_TABLES`), the corpus migrations `0001`, `0002`.

## Changes

| Spec | Where | Change |
|---|---|---|
| 04 | TIR-063 | The transaction that commits a change with a non-empty re-embed list writes its `embed` job: it appends the ids to `reembed_chunk_ids` of the `embed` job for that space the same job (ingestion run; for TIR-125 the owning `prefix` job) wrote earlier while it is `queued` and stays within 5,000 `[CAL]` ids, or inserts a new one through `enqueue_in` (parameters `fingerprint`, `reembed_chunk_ids`; cost class `free`; TIR-028 priority). No job with no space yet. The job embeds its listed ids only; wanting chunks go to the end-of-run job (ING-251). New test clauses: commit and rollback, coalescing, the 5,000 cap, dense off (PR-21 a, b, e) |
| 04 | TIR-025; 2.4 table, Vector row | With `index.dense` off a `changed` indexed chunk lists nothing and its vectors are orphaned in every space (STO-103), so it wants a vector when dense comes back (TIR-028) |
| 04 | 5.3 step 1 | A job with a re-embed list selects its listed ids only; any other `embed` job selects chunks wanting a vector |
| 04 | TIR-061 | A job that carries a re-embed list is `free` (written in the committing transaction; size bounded by the cap; open point 15) |
| 04 | TIR-125 | The follow-on unit writes the re-embed list's `embed` job in its own transaction instead of enqueuing after the commit (PR-21 e) |
| 04 | 2.5 intro; section 15 M1 row | Where `reembed` goes; M1 delivers the in-transaction job and the dense-off orphan |
| 04 | Open points | Point 13 removed (number kept out of use); point 15 added (below) |
| 02 | Section 5 | `corpus_meta` row `last_expiry_pass`; `dead_letters` columns `content_sha256`, `processing_fingerprint` (nullable, `document` failures); new table `ingest_skips` (`canonical_uri` key, `reason`, `content_sha256`, `rules_fingerprint`, `scan_mode`, `recorded_at`; no foreign key); `embeddings.orphaned_at` note names the dense-off case. New "Ingestion records" table: schema (M1 script amended in place, STO-251, still additive, STO-252; the row needs no migration), writer, visibility, export and snapshots, disk usage (PR-07 b, PR-39) |
| 02 | STO-093 | The re-embed list commits with the change in a job the same transaction inserts or extends; dense off orphans instead |
| 02 | STO-103, STO-115 | Orphaning also when an indexed chunk's index text changes with dense off; tombstones after that commit too |
| 02 | STO-151 | `dead_letters` and `ingest_skips` are outside the visible set |
| 02 | STO-160 | `enqueue_in(txn, ...)` (no own transaction); `append_in(txn, job_id, key, ids, max_ids)` (only while `queued`, within the cap, else false); both enqueue forms start a job `paused` with `consent` or `deferred` (ING-290, OPS-015); tests (PR-17 b, PR-21 a) |
| 02 | STO-162 | `checkpoint` takes a `detail` written to `job_checkpoints.detail_json` in the unit's transaction; `unit_detail(job_id, unit_key)` reads it (PR-03) |
| 02 | STO-167 | A `document` failure records `content_sha256` and `processing_fingerprint`; a repeat failure overwrites both, null included |
| 02 | Section 18 `JobQueue`; section 21 | New operations listed as M1; STO-160, STO-162, STO-167 named as M0 requirements with an M1 part; M1 tables row; two needs rows |
| 02 | Open points | Point 19 removed (number kept out of use) |

## Choices and deviations from the dispatch

1. **Parameter `fingerprint`, not `space`.** TIR-062 already names the `embed` job's space
   parameter `fingerprint`, and `rebuild_vector_file` uses the same name. A second name would
   contradict an approved requirement. `reembed_chunk_ids` is kept as given; its values are index
   ids (`chunk_seq`), which `IndexDelta.reembed` holds, and the spec says so.
2. **A re-embed job embeds its listed ids only.** As `free`, it must not take the backfill:
   5.3 step 1 had it take listed ids, then every chunk wanting a vector, which would let a
   `free` job carry an hours-long backfill past TIR-061 and D-050.
3. **Snapshots do not copy the database whole.** Spec 13 section 10 makes a snapshot's
   `corpus.db` with `empty_tables` for the OPS-103 tables, as export does, so `dead_letters` is
   emptied in both. Spec 02 states that both tables are emptied in export and snapshot copies
   and import empties them again; `last_expiry_pass` travels with `corpus_meta`.
4. **`last_expiry_pass` is not in the migration.** It is a key-value row absent until the first
   pass (the plan's test: absent, set, read); only the columns and the table are in the script.
5. **`disk_usage`** counts `ingest_skips` under jobs and reports. `storage/usage.py`'s
   `unnamed_tables` test fails once the table exists unplaced, so Task 10 adds it to
   `CATEGORY_TABLES["jobs_and_reports"]`.

## Open point added

Spec 04, **15**: a full 5,000-id re-embed job runs about 5 to 10 minutes with a small transformer
on the CPU baseline (research 03, section 1.3), past TIR-061's 5-minute `cpu-heavy` line, and
takes no `cpu-heavy` slot (D-050). Lower the cap (about 2,400) or derive it from MOD-064 timing.
Owner: M1 P3.

## Companion edits needed outside specs 02 and 04

| File | Edit |
|---|---|
| `docs/specs/13-operations.md` OPS-103 | Add `ingest_skips` to the tables emptied in export and snapshot copies (spec 02 now says it is) |
| `docs/specs/16-roadmap.md` row STO 160-168 | `parts`: STO-160's `enqueue_in`, `append_in` and `deferred` start, STO-162's unit detail and STO-167's hash and fingerprint are M1 |
| `docs/specs/03-ingestion.md` ING-251 (as revised by CH-044) | (1) It names the parameter `space`; TIR-062 and TIR-063 name it `fingerprint`. One name must win; `fingerprint` agrees with TIR-062 and `rebuild_vector_file`. (2) "one `embed` job per space is enqueued when none is queued" should read "when no `embed` job without a re-embed list is queued", because a re-embed job embeds its listed ids only (TIR-063, 5.3 step 1) |
| `docs/plans/2026-12-10-m1-p2-ingestion.md` | Interfaces: `append_in`, `unit_detail`, `checkpoint(..., detail=)`; Task 10 places `ingest_skips` in `CATEGORY_TABLES`; parameter `fingerprint` |

## Living citations of the removed open points (to repoint)

| File | Line | Cites | Repoint to |
|---|---|---|---|
| `src/retrellysrag/tiers/indexing.py` | 93 (`IndexDelta` docstring) | spec 04 open point 13 | TIR-063 (the list commits with the change) |
| `src/retrellysrag/ingest/commit.py` | 76 (`PropagationReport` docstring) | spec 04 open point 13 | TIR-063 |
| `src/retrellysrag/ingest/propagate.py` | 892 (`regenerate_artifact` docstring) | spec 04 open point 13 | TIR-063 |
| `docs/plans/2026-12-10-m1-p2-ingestion.md` | 119, 563, 631, 637, 1311 | spec 04 open point 13, spec 02 open point 19 | TIR-063, TIR-025, STO-093 |
| `docs/prompts/kickoff-m1-tier1-end-to-end.md` | 124 | spec 04 open point 13 | TIR-063, TIR-025 |

Records (reviews, reports, `m1-p1-open-questions.md` Q-11, Q-44) keep their citations. Spec
02's open point 13 (`data.check.sample_pct`) is a different point and stays.

## Checks

| Command | Exit | Result |
|---|---|---|
| `uv run python tools/spec_check.py` | 0 | 1,893 defined, 0 duplicates, 0 undefined, 0 problems |
| `uv run python tools/doc_check.py decisions` | 0 | |
| `uv run python tools/doc_check.py open-items` | 0 | Lists spec 04 points 9, 12, 14, 15; spec 02 points 8, 10, 13, 15, 21, 22 |
| `uv run pytest --suite docs --suite config --suite storage-core --suite pipeline -q` | 1 | 1,744 passed, 1 failed: `test_m0_order_of_work__RDM_210`, because the untracked draft plan's status is `Draft, in plan review`; unrelated to these edits |
| `uv run pytest --suite docs --suite config --suite storage-core -q` (after spec 03's CH-044) | 1 | 1,621 passed, the same 1 failure |

## Proposed CH row

| CH-045 | 2026-12-10 | `docs/specs/02-storage.md`, `docs/specs/04-retrieval-tiers.md` | Spec 04 open point 13 and spec 02 open point 19 settled. Question: how a re-embed list survives a crash between the commit and the `embed` enqueue, and what happens to a chunk whose index text changes while `index.dense` is off. Answer: the committing transaction writes the `embed` job carrying the list (`enqueue_in`, or `append_in` to the same run's queued job up to 5,000 `[CAL]` ids; parameters `fingerprint`, `reembed_chunk_ids`; `free`; listed ids only) (TIR-063, TIR-061, 5.3, TIR-125, STO-093, STO-160); with dense off the chunk's vectors are orphaned in every space (TIR-025, STO-103, STO-115). Spec 02 section 5: `dead_letters.content_sha256` and `.processing_fingerprint`, table `ingest_skips`, `corpus_meta` row `last_expiry_pass`, with schema, writer, visibility, export and snapshot, and disk-usage rules; STO-151 visible set; STO-160 `deferred` start; STO-162 checkpoint detail; STO-167 failure hash and fingerprint. Spec 04 open point 15 added (re-embed job size against the `cpu-heavy` line) | Plan `2026-12-10-m1-p2-ingestion.md` choices 1 to 3, Task 1; `reviews/m1-p2-plan-review.md` PR-03, PR-07, PR-17, PR-21, PR-39 |
