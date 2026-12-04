# M1 P1 Task 20: Document commit and change propagation

| | |
|---|---|
| Task | Task 20 of `docs/plans/2026-11-29-m1-p1-storage-core.md` (review unit R9, with Task 19) |
| Requirements | DAT-072 to DAT-077, DAT-141, DAT-143, DAT-147, DAT-160 to DAT-166, DAT-170, DAT-171, DAT-280, STO-151 (the operations' reasons), STO-061 (FB9-N3) |
| Status | Implemented test first; 32 tests pass on 3.13 and 3.12 |
| Not committed | As instructed |

## 1. Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/__init__.py` | New. Exports the public names below |
| `src/retrellysrag/ingest/commit.py` | New. `CommitContext`, `PropagationReport`, `commit_version`; helpers `EMPTY_DELTA`, `nothing_done`, `check_document` |
| `src/retrellysrag/ingest/propagate.py` | New. The shared steps (`finish`, `write_document_rows`, `put_artifacts`, `event`), `remove_source`, `expire_versions` (with `due_versions`), `reprocess_version`, `unsearch_superseded`, `history_unsearchable_handler`, `regenerate_artifact`, `audit_lost`, `release_originals` |
| `tests/ingest/__init__.py` | New, empty (as `tests/tiers/` has one) |
| `tests/ingest/test_commit.py` | New. 8 tests |
| `tests/ingest/test_propagate.py` | New. 24 tests (4 of them one parametrized test) |
| `tests/support/records.py` | New. The fixture builders of step 1 (`doc`, `artifact`, `vector`, `commit_ctx`, `embed_all`) and helpers; also the child process of the DAT-077 crash test (`python -m tests.support.records expire ...`) |

No other file was changed.

## 2. Requirements covered by passing tests

| Requirement | Tests |
|---|---|
| DAT-161 | `test_commit.py::test_unchanged_sync_runs_nothing__DAT_161`, `::test_known_version_not_current_is_refused__DAT_161` |
| DAT-162 | `test_commit.py::test_new_version_with_same_chunks_invalidates_nothing__DAT_162` |
| DAT-160 | `test_commit.py::test_propagation_is_one_transaction__DAT_160`; `test_propagate.py::test_lost_chunk_removes_index_and_stales_dependents__DAT_160__DAT_072` |
| DAT-073 | `test_commit.py::test_ledger_event_per_status_change__DAT_073` |
| DAT-280 | `test_commit.py::test_commit_logs_without_text__DAT_280` |
| DAT-147 | `test_commit.py::test_index_entries_are_assets_removed_with_chunks__DAT_147` |
| STO-061 (FB9-N3) | `test_commit.py::test_commit_never_writes_a_stored_original__STO_061` |
| DAT-072 | `test_propagate.py::test_unindexed_chunks_leave_indexes_on_supersession__DAT_072`, and the DAT-160 test above |
| DAT-074 | `::test_history_searchable_keeps_superseded_indexed__DAT_074`, `::test_history_handler_lets_busy_propagate__DAT_074`, `::test_history_handler_catches_nothing__DAT_074` (4 cases) |
| DAT-075 | `::test_superseded_and_removed_keep_text_and_placements__DAT_075` |
| DAT-076 | `::test_expiry_retention_rules__DAT_076` |
| DAT-077 | `::test_expiry_effects_and_original_release__DAT_077`, `::test_release_errors_propagate_and_keep_stored__DAT_077`, `::test_expiry_release_resumed_after_crash__DAT_077` (marked `slow`; starts a child process) |
| DAT-163 | `::test_artifact_over_two_sources__DAT_163` |
| DAT-164 | `::test_stale_and_tombstoned_not_reported_valid__DAT_164`, `::test_tombstoned_artifact_skipped_and_only_rewritten__DAT_164__DAT_165` (R3-F1) |
| DAT-165 | `::test_regeneration_identity__DAT_165`, and the R3-F1 test |
| DAT-166 | `::test_reprocess_runs_full_propagation__DAT_166`, `::test_reprocess_with_changed_index_header_keeps_old_entries__DAT_166` (Task 19's observation, section 6) |
| DAT-141 | `::test_context_input_lost_stales_with_support_left__DAT_141` |
| DAT-143 | `::test_closure_follows_artifact_dependents__DAT_143` |
| DAT-170 | `::test_audit_reports_without_rollback__DAT_170` |
| DAT-171 | `::test_audit_empty_after_each_operation__DAT_171` |
| STO-151 | `::test_each_operation_raises_epoch_once__STO_151` |

Every test the plan's step 2 names is present under its plan name. Added: the DAT-161 refusal of
a known non-current version, the STO-061 test (FB9-N3), the four other error classes of the
history handler, the release error classes, the R3-F1 test and the index-header test.

## 3. Red run (step 3)

Tests and `tests/support/records.py` were written before `src/retrellysrag/ingest/` existed.
`timeout 600 uv run pytest tests/ingest -q -p no:cacheprovider`, exit 2:

```
_________________ ERROR collecting tests/ingest/test_commit.py _________________
ImportError while importing test module '.../tests/ingest/test_commit.py'.
tests/ingest/test_commit.py:21: in <module>
    from retrellysrag.ingest import commit_version, regenerate_artifact
E   ModuleNotFoundError: No module named 'retrellysrag.ingest'
_______________ ERROR collecting tests/ingest/test_propagate.py ________________
tests/ingest/test_propagate.py:22: in <module>
    import retrellysrag.ingest.propagate as propagate_module
E   ModuleNotFoundError: No module named 'retrellysrag.ingest'
=========================== short test summary info ============================
ERROR tests/ingest/test_commit.py
ERROR tests/ingest/test_propagate.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.04s
```

This is the failure the plan expects. On the first run of the implementation 31 of 32 passed; the
one failure was an index slip in my own DAT-073 test (it counted 6 events where 7 are written:
added, added, superseded, reprocessed, removed, expired, expired), fixed in the test.

Because the tests then passed, I checked that they catch real defects with 23 mutants of the
implementation (a script swapped each into `src/retrellysrag/ingest/`, ran `tests/ingest`, and
restored the file; `diff -r` against a saved copy confirmed the restore):

| Mutant | Tests that failed |
|---|---|
| M1 step 6 does not skip a tombstoned artifact | R3-F1 test |
| M2 a `stored` version accepted by the commit | STO-061 test |
| M3 the unchanged-sync return removed | DAT-161 |
| M4 `history_searchable` ignored at supersession | 9 tests (DAT-074, DAT-077, DAT-170, STO-151) |
| M5 no epoch raise in the shared steps | all 32 |
| M6 no chunk deletion (step 9) | DAT-077, DAT-166, DAT-171 |
| M7 expiry keeps the extracted text | DAT-077 |
| M8 earlier `expired`+`stored` versions not listed | DAT-077 crash test |
| M9 the closure not repeated (step 7) | DAT-143 |
| M10 `context` links counted as live support | R3-F1 test |
| M11 retention count off by one | DAT-076 |
| M12 a `valid` artifact not skipped by regeneration | DAT-165 |
| M13 `replaces` not tombstoned | DAT-165 |
| M14 the audit ignores keyword rows | survived at first; after tightening the DAT-170 test (it now asserts one `keyword` and one `vectors` problem): DAT-170 |
| M15 artifacts that left `valid` kept in the index | DAT-164 |
| M16 the stored `index_header` not passed to the index | the index-header test |
| M17 the audit not logged | DAT-170 |
| M18 `unsearch_superseded` leaves `searchable` | DAT-074, STO-151 |
| M19 `retention_days` ignored | 8 tests |
| M20 tables kept at expiry | DAT-077 |
| M21 `release_originals` calls the store with nothing to release | DAT-077 errors test |
| M22 reprocess drops the new date candidates | DAT-166 |
| M23 an artifact that stays `stale` is written again | survived at first; after extending the DAT-141 test (a second lost context input at a later time: no write, no count): DAT-141 |

One mutant was not run because it is equivalent: the handler's `ctx.done` skip. Its units are
read at the start of each run as the sources that still have a searchable superseded version, so
a unit committed before a crash is not in the next run's list either way. The DAT-074 test
asserts that the first source is not processed twice.

## 4. Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/ingest -q -p no:cacheprovider` | 32 passed, exit 0 (Python 3.13) |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/ingest -q -p no:cacheprovider` | 32 passed, exit 0 |
| `timeout 1200 uv run pytest tests/storage tests/tiers -q -p no:cacheprovider` | 748 passed, 1 deselected, exit 0, 440 s (Python 3.13, shared tree) |
| `timeout 1200 uv run --isolated --python 3.12 pytest tests/storage tests/tiers -q -p no:cacheprovider` | 748 passed, 1 deselected, exit 0, 444 s (Python 3.12, shared tree) |
| `uv run ruff check src/retrellysrag/ingest tests/ingest tests/support/records.py` | All checks passed, exit 0 |
| `uv run ruff format --check src/retrellysrag/ingest tests/ingest tests/support/records.py` | 7 files already formatted, exit 0 |

Other agents work in the same tree (FB-10 on `corpus.py` and `worker.py`; Task 18's vector-file
files), so I ran my own directory and `tests/storage tests/tiers`, not the whole suite. The
STO-004, MST-020 and CFG-050 source scans (which scan `src/` including `ingest/`) are in
`tests/storage` and `tests/config`: STO-004 and MST-020 ran in the storage rows above and pass;
`uv run pytest tests/config/test_process.py::test_variable_set_is_closed__CFG_050` passed, exit 0.
The `tests/ingest` runs above were repeated after a session limit cut a run off: 32 passed on
each version.

## 5. Behaviour as implemented

The step table of the plan is followed. Per operation:

| Step | `commit_version` | `remove_source` | `expire_versions` (each due version) | `reprocess_version` |
|---|---|---|---|---|
| 1 | source inserted (status `active`, `current_version_id` the new id) or updated (`current_version_id`, `title`, `mimetype`, `status = active`); version inserted `current`, `searchable = 1`; text, chunks (`upsert_chunk`), placements, regions, tables and cells, secret findings, date candidates, origin; table summaries by DAT-165's rule | none | regions and placements, cells and tables, secret findings, extracted text deleted | placements (regions first) and tables deleted; text replaced; chunks, placements, regions, tables, cells written; secret findings replaced; date candidates added; reprocess fields updated (`context="reprocess"`); table summaries |
| 2 | old current `superseded`, `superseded_at = now`, `replaced_by`, `searchable = history_searchable` | version `removed`, `removed_at`, `searchable = 0`; source `removed`, no current version, `removed_by_user` | `expired`, `expired_at = now`, `searchable = 0` | none |
| 3 to 12 | shared (`propagate.finish`), reason `document` | shared, `propagation` | shared, `propagation`; one event and one report per version; the epoch raised once (the second `bump_epoch` of a transaction is a no-op) | shared, `propagation` |

The shared steps: lost set (`ChunkRepo.lost` over the version's chunks before step 1);
`refresh_indexed` over before and after; steps 5 to 7; one `index_changes` (added = became
indexed with the stored `index_header`, removed = became unindexed, artifacts added and those
that left `valid`); `bump_epoch`; `delete_chunks(unplaced(lost))`; the ledger event(s); the audit.
The info line is `propagation op=... source_id=... versions=... lost=... unindexed=...
staled=... tombstoned=... caches_purged=0 duration_ms=...`; the audit's error line names ids only.

`unsearch_superseded`, `history_unsearchable_handler`, `regenerate_artifact` and
`release_originals` follow the plan's "Other rules". `release_originals` passes the union of the
reports' `releasable_versions`, in order and without duplicates, to `OriginalsStore.release`.

**Error boundaries** (each tested):

| Boundary | Error | Class | Test |
|---|---|---|---|
| Steps 1 to 10 | any exception | fail: propagates, the transaction rolls back | DAT-160 (an injected error at step 10; every table and the epoch unchanged) |
| Step 12 | audit rows | report: `audit` and one error line, committed | DAT-170 |
| `history_unsearchable` handler | `STO_DB_BUSY` | retry (propagates unchanged; the worker requeues, Task 10) | `..._lets_busy_propagate__DAT_074` |
| same | `STO_DISK_FULL`, `STO_DB_CORRUPT`, `LeaseLost`, `JobStopped` | pause, halt, stop, stop (all propagate unchanged; the worker classes them) | `..._catches_nothing__DAT_074` |
| `release_originals` | `LeaseLost` | stop: propagates; the version stays `expired` and `stored`, the file stays | `..._release_errors_propagate_and_keep_stored__DAT_077` |
| same | `STO_DB_CORRUPT` | halt: propagates | same test |

## 6. Deviations and assumptions

| # | Point | Spec or plan text it reads | Why |
|---|---|---|---|
| 1 | `commit_version` refuses a `DocumentCommit` whose version is `original_state = 'stored'` (`ValueError`). A stored original is reached by calling `OriginalsStore.record` in the same transaction after `commit_version`, as the tests do | Coordinator brief FB9-N3: "Your commit path must never create a `stored` version without that check. Use the API that checks"; STO-061; DAT-050 | `DocumentRepo.add_version` inserts the state as given. Refusing, rather than silently writing `not_stored`, makes a caller that skips `record` fail loudly. P2's acquisition must call `put`, then `commit_version`, then `record` |
| 2 | `PropagationReport` gains `lost_index_ids: tuple[int, ...] = ()`, and `audit_lost` gains the keyword `index_ids: Sequence[int] | None = None` | Plan Interfaces: "A task may add private helpers and keyword arguments with defaults"; `audit_lost(txn, lost)` "stays public so a caller may run it again after the commit" | After an expiry, step 9 deletes the lost chunks' rows, so their index ids cannot be found from their chunk ids. Without the ids, an after-commit audit could not check those chunks' keyword and vector rows |
| 3 | `ledger_event_id` of a supersession is the `superseded` event (the one carrying the counts); of a first commit, the `added` event. `None` for an unchanged sync, `unsearch_superseded`, and an expiry pass that only lists earlier versions | Plan: `ledger_event_id: str` (then `str | None` for the history job) | A supersession writes two events; the plan does not say which one |
| 4 | An expiry pass with nothing due but earlier `expired` and `stored` versions returns one report with no event, no lost set and those ids in `releasable_versions`. With nothing at all it returns `[]` and raises no epoch | Plan: "the next `expire_versions` pass for the source, though it expires nothing new, lists that version in `releasable_versions`" | `expire_versions` returns one report per expired version, so a pass that expires nothing needs a report to carry the ids. Earlier ids go in the first report when versions do expire |
| 5 | An artifact that is already `stale` and stays `stale` is not written again and not counted; only status changes are counted in `staled` and `tombstoned`. A tombstoned artifact is skipped (R3-F1) | Spec 01 section 9 step 6 ("Otherwise set `stale`"); DAT-073 (`artifacts_staled`) | Writing it again would move its `invalidated_at` and count it twice in the ledger |
| 6 | Step 4's `index_changes` call runs after steps 5 to 7, in the same transaction | Plan step 4 lists `artifacts_removed` as "indexable artifacts that left `valid` in steps 6 and 7" | The artifact steps must run first to know that list. `refresh_indexed` runs before them, as step 4's first half |
| 7 | `doc.artifacts` are written by DAT-165's rule (`valid` with the same id: skipped; same id otherwise: rewritten; new: created) with `item_key = None` | Plan step 1: "table-summary artifacts with links"; `DocumentCommit` has no item key | An unchanged table in a new version has the same id; `create` would fail on the key. The fixture builder derives table-summary ids with no item key |
| 8 | `reprocess_version` writes no origin record (`doc.origin` ignored) and refuses an `expired` version | DAT-166 lists the rows step 1 replaces; DAT-030 (one origin per acquisition) | A reprocess reads the stored original; nothing is acquired |
| 9 | `unsearch_superseded` returns `lost = ()` and runs the audit over the chunks that became unindexed | Plan: "runs steps 4, 8 and 12 (nothing is lost ...)" | The audit of step 12 needs a set; these chunks are lost chunks of the earlier supersession |
| 10 | `regenerate_artifact` does not run steps 5 to 7 for artifacts that depend on the one `replaces` tombstones | Plan: "`create` and, when `replaces` names an artifact, `set_status(replaces, "tombstoned")`" | Followed as written. A valid artifact whose only support is the tombstoned one stays `valid`; no P1 code creates artifact-on-artifact links outside tests. For review R9 to judge |
| 11 | `ingest` imports `ChunkRepo`, `DocumentRepo`, `ArtifactRepo`, `input_fingerprint`, `PurgeReport` and `JobOutcome` from storage submodules, not `retrellysrag.storage` | Plan step 4: "`ingest` imports `storage`, `tiers` and `model` through their public names only" | `storage/__init__.py` exports none of them, and it is not this task's file. Task 19 did the same (its deviation 1) |
| 12 | Raw SQL in `ingest`: the handler's unit list (`SELECT DISTINCT source_id FROM source_versions ...`) and the audit's `chunk_fts`, `embeddings` and `sqlite_master` probes | Master 3.3 (public interfaces); plan Task 20 (the audit checks) | No repository or index method lists sources with a searchable superseded version, and the protocols have no row probe without a fingerprint. All go through `txn.query`; `sqlite3` is not imported (STO-004's scan passes) |
| 13 | The audit's cache check (`llm_cache_inputs`) reads a lost chunk's text hash from its row, so a chunk deleted in step 9 is not checked | Plan audit table, row "Caches" | The table exists from M4; M4 should carry the hashes as `lost_index_ids` carries the seqs |
| 14 | The DAT-074 test's "simulated crash" is a `BaseException` raised after the first unit's checkpoint commits: it escapes the handler and the loop, `run_worker`'s `close` releases the lease and requeues the job, and a second `run_worker` finishes it | Plan: "a second run after a simulated crash skips the done units" | A real kill is the worker's own tested path (M0); this keeps the test in one process |
| 15 | `tests/support/records.py` builders take extra keywords: `separator` (whitespace outside chunks, DAT-162), `secrets`, `regions`, `title`; `artifact(..., generated_at, item_key)`; `commit_ctx(..., now, cfg)`. A block may carry an index header as a third element. `tables` is a list of block indices forming one table `t0` | Plan step 1 signatures | The plan's tests need them. Placements set `parent = None` for the first chunk of a heading path (its own parent is not meaningful) |
| 16 | I call neither `check_corpus_write` nor `CorpusSettings.set` or `unset`: the three history settings come in `CommitContext` from the caller | Coordinator brief: pass `effective` wherever they are called | Nothing to pass |
| 17 | Turning history off does not enqueue `history_unsearchable` here | DAT-074 "Turning it off enqueues a job" | The enqueue belongs to the settings write path (P6) and Task 21 registers the kind; this task provides the handler |

## 7. Observation for review R9: a chunk re-indexed with a changed index header (Task 19 report, section 7)

The case is reached, by reprocess and by a commit alike. The index header is not part of the
chunk id (master section 5), so a chunk whose header changed keeps its id and its row:
`upsert_chunk` changes nothing on a stored id, and the row keeps the old header. Its `indexed`
flag does not change, so it is in neither the added nor the removed list of `index_changes`.
Result, pinned by `test_reprocess_with_changed_index_header_keeps_old_entries__DAT_166`: the
chunk row keeps `index_header = "oldheaderword"`; a keyword search finds it by the old header and
not by the new one; its vector stays non-orphaned; `delta.wanting_vector` is empty and no `embed`
job is named. Spec 04 section 2.4 calls that vector stale (its `index_text_sha256` differs from
the one the new header would give), and TIR-063 puts such a chunk on a re-embed list. I followed
the plan and the spec as written and changed neither Task 19's code nor `chunks.py`. Fixing it
needs a decision on where the header lives (the chunk row is shared by every version that places
the chunk) and on who detects a changed index text.

## 8. Not completed

Nothing in the task is left undone. The commit (step 5) was not made, as instructed.
