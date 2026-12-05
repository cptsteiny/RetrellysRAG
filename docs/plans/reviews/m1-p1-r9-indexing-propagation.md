# M1 P1 review R9: indexing and propagation (Tasks 19 and 20)

Unit: plan `docs/plans/2026-11-29-m1-p1-storage-core.md`, Tasks 19 (commit 516de73) and 20
(commit 1de0d8e). Implementer reports: `docs/plans/reports/m1-p1-task-19.md`,
`docs/plans/reports/m1-p1-task-20.md`. Standard: spec 01 sections 2.3, 5, 6, 8 and 9 (DAT-010 to
DAT-012, DAT-070 to DAT-077, DAT-140 to DAT-148, DAT-160 to DAT-166, DAT-170, DAT-171, DAT-280);
spec 02 STO-060, STO-061, STO-093, STO-096, STO-103, STO-108, STO-109, STO-143, STO-151,
STO-283; spec 04 sections 2.4, 2.5, 5.3 and 7 (TIR-021, TIR-025 to TIR-029, TIR-053, TIR-063,
TIR-111, TIR-123); the decision log; the plan's focus for R9.

Probes ran under `tests/_review_r9/` on macOS, Python 3.13, against the shared working tree (6
probes, all confirming; the directory is deleted). Every probe targets code that is new in these
commits (`tiers/` and `ingest/` do not exist at 516de73~1), so a red run on the parent commit
would prove nothing. Each probe instead asserts the wrong outcome exactly and passed, which
confirms the defect.

Summary: 0 must-fix, 4 should-fix (3 major, 1 minor-to-major), 5 minor or notes. No blocker.

## Must-fix

None.

## Should-fix

### R9-F1: a chunk kept across versions with a changed index header keeps its old header, keyword row and vector (the gap both reports raise)

| Field | Content |
|---|---|
| Severity | major |
| Status | confirmed (probe 2 on the supersession path; the implementer's `test_reprocess_with_changed_index_header_keeps_old_entries__DAT_166` on the reprocess path) |
| Requirement | TIR-027 (index text holds "the index header as spec 03 supplies it"), STO-093, spec 04 section 2.4 (vector stale when `index_text_sha256` differs), TIR-063, ING-142, ING-241, ING-252; master section 5 (`chunk_id` leaves the header out) |
| Where | `src/retrellysrag/storage/chunks.py:153-168` (`upsert_chunk` returns the stored row unchanged); `src/retrellysrag/ingest/propagate.py:133-146` (`write_document_rows` drops the incoming header of a known chunk); `src/retrellysrag/ingest/propagate.py:189-203` (only flag changes reach `index_changes`); `src/retrellysrag/tiers/indexing.py:193-202` (`wanting` is "no non-orphan vector", never "a stale one") |
| Scenario | v1 of a CSV holds a row-group chunk whose index header is the table's header rows `oldhdr`. v2 renames a header column but leaves the rows of that chunk unchanged (ING-142: later row-group chunks carry the header only as index header). The chunk id is unchanged, so `upsert_chunk` keeps the row with `index_header = oldhdr`. The chunk stays indexed, so it is in neither the added nor the removed list. Result: a keyword search for `newhdr` misses the chunk, `oldhdr` still finds it, its vector was embedded from the old index text, and no `embed` is named. The same happens to a code fragment whose enclosing signature changes while its body does not (ING-241), and on reprocess (DAT-166) with a new parser. |
| Evidence | Probe 2: v1 `[(("T",), "row one", "oldhdr")]`, v2 the same block with `"newhdr"` and other bytes. Same `chunk_id`, new `source_version_id`. After `commit_version`: `delta.wanting_vector == ()`, `search("newhdr") == []`, `search("oldhdr") == [seq]`. |
| Judgement | **A spec gap with a P1-reachable effect, not a defect of P1 against its plan.** Spec 01 section 2.3 puts `index_header` on the content-identified chunk row with no rule for its update; TIR-063 names only prefix changes ("a prefix written or dropped"); spec 02 has no home for TIR-063's re-embed list. The plan's step 7 follows TIR-026 literally. P2's ingestion is the first producer of headers, so this must be settled before P2 writes code tables and row groups. |
| Where to detect | **At the commit (Task 20's step 1), not at the indexing entry point alone and not in P3/P4's embed job.** Only the commit sees both the stored and the incoming header in one transaction, which TIR-063 asks for ("the same transaction adds the chunk to a re-embed list"). The embed job could only find stale vectors by rebuilding and hashing the index text of every indexed chunk, about 1M rows at D-005 scale, on every run. |
| Suggested fix | Smallest change. (1) Spec: spec 01 section 2.3 says a chunk's `index_header` is the value of the latest commit or reprocess that places the chunk, so it may change in place; TIR-063 adds "an index header changed" to its triggers; spec 02 names where the re-embed list lives (for M1, the `embed` job's parameters are enough, since the job is durable). (2) Code: `ChunkRepo` gains `set_index_header(chunk_id, header)`; `write_document_rows` compares the stored and incoming header of each known chunk and collects the changed ones; `index_changes` gains a keyword argument with a default, `changed: Sequence[AddedChunk] = ()`, which for each still-indexed id replaces the keyword row (remove, then add, so the STO-283 dual writes follow) and lists the id in a new `IndexDelta.reembed` (no orphaning: TIR-063 and STO-109 keep the old vector serving until the job replaces it), naming `embed` when dense is on. The P4 embed job takes the listed ids first (spec 04 section 5.3, step 1). |

### R9-F2: a context prefix that turns stale or tombstoned stays in its chunk's keyword row, and a regenerated prefix never enters it

| Field | Content |
|---|---|
| Severity | major (latent: no producer writes a `context_prefix` before M4, but the propagation code that must handle it is P1's) |
| Status | confirmed (probe 1) |
| Requirement | TIR-111 ("A prefix is used in index text only while its artifact is `valid`"), TIR-123 ("A stale or tombstoned prefix leaves index text at once"), STO-093 ("A changed prefix replaces the row (delete, insert) in the transaction that makes the artifact valid"), TIR-063, spec 04 section 2.4 row "Keyword row" |
| Where | `src/retrellysrag/tiers/indexing.py:237-249` (`_indexable` drops `context_prefix` from `artifacts_removed` and `artifacts_added`, deviation 2 of Task 19); `src/retrellysrag/ingest/propagate.py:191-203` (`left_valid` goes only to `artifacts_removed`); `src/retrellysrag/ingest/propagate.py:742-748` (`regenerate_artifact`) |
| Scenario | Chunk x has a valid prefix P (support x, context y), and x's keyword row holds P's text, as STO-093's accepting transaction or a keyword rebuild (STO-283, which reads the valid prefix) writes it. A new version drops y: the closure makes P `stale`, x stays indexed. `index_changes` receives P in `artifacts_removed`, filters it out as not indexable, and x's row keeps P's words; no re-embed is listed. Separately, `regenerate_artifact` of a new prefix for x passes it in `artifacts_added`, where it is filtered out too, so x's row never gets the new prefix, although TIR-123 names DAT-165 regeneration as the prefix's regeneration path. |
| Evidence | Probe 1: after `regenerate_artifact(prefix)`, `search("prefixword") == []` (row not replaced). With the row replaced by hand as STO-093 requires, a v2 that drops the context chunk gives `staled == 1`, `valid_context_prefix(x) is None`, yet `search("prefixword") == [x]` and `x not in delta.wanting_vector`. |
| Suggested fix | Same mechanism as R9-F1: in `finish`, for each `context_prefix` in `left_valid` whose support chunk is still indexed, pass the chunk in `changed`; in `regenerate_artifact`, when a `context_prefix` becomes valid or `replaces` one, pass its support chunk in `changed` too. If the coordinator defers it, give it a requirement in M4's map (TIR-111 and TIR-123 at propagation) and keep deviation 2's filter documented as the reason. |

### R9-F3: the DAT-170 audit trusts the `indexed` flag, so it cannot see the drift it exists to catch

| Field | Content |
|---|---|
| Severity | major (the audit is the requirement's only safety net; DAT-170 is "not really tested" against its own failure class) |
| Status | confirmed (probe 3) |
| Requirement | DAT-170 ("finds no index entry ... to a lost chunk that is no longer indexed"), DAT-012 (indexed means "a `searchable` version has a placement"), DAT-171 |
| Where | `src/retrellysrag/ingest/propagate.py:346-355` (`not (row is not None and row.indexed)` reads the stored flag) |
| Scenario | Any defect that leaves `chunks.indexed = 1` on a chunk with no searchable placement (a missed `refresh_indexed`, a P2 path that writes placements without refreshing, a reprocess bug) also leaves its keyword row and live vector, because `index_changes` is driven by the same flag. The audit then skips the chunk's index checks, because it asks the flag instead of the placements. The audit reports `[]` exactly when the indexes are wrong. |
| Evidence | Probe 3: `ChunkRepo.refresh_indexed` patched to change nothing; v1 `[a, b]`, v2 `[a]`. b is in `report.lost`, has no placement in a searchable version (checked by SQL), keeps its `chunk_fts` row and a non-orphan `embeddings` row, and both `report.audit` and an after-commit `audit_lost` return `[]`. |
| Suggested fix | Compute "no longer indexed" in the audit from placements (`ChunkRepo` already has the query: `_placed(seqs, "v.searchable = 1")`; expose it as `indexed_by_placement(seqs)`), and add a fourth audit check that the flag equals that value. Extend `test_audit_reports_without_rollback__DAT_170` with a mutant that skips `refresh_indexed`. |

### R9-F4: `regenerate_artifact` can make an artifact `valid` whose only support is a lost chunk

| Field | Content |
|---|---|
| Severity | minor now, major once a regeneration job exists (P4/M4) |
| Status | confirmed (probe 4) |
| Requirement | DAT-160 ("A reader never sees ... a `valid` artifact whose only support is a lost chunk"), DAT-164, DAT-165, spec 01 section 9 step 6 |
| Where | `src/retrellysrag/ingest/propagate.py:694-726` (`_put_artifact`: `rewrite` and `create` never check that a `support` or `member` input is live) |
| Scenario | A lazy regeneration job reads a stale artifact's inputs, calls a model for minutes outside any transaction, and meanwhile the user removes the source holding its last supporting chunk; the propagation tombstones the artifact. The job's accepting transaction then calls `regenerate_artifact` with the same inputs: same id, not `valid`, so it is rewritten to `valid` with all support lost. A new id (`create`) over lost inputs is accepted the same way. |
| Evidence | Probe 4: entity artifact supported by chunk x; `remove_source` tombstones it; `regenerate_artifact` with the same inputs returns the same id with status `valid`; `audit_lost` over the removal's lost set then reports "valid artifact ... links lost chunk". |
| Suggested fix | Inside `_put_artifact`, before `rewrite` or `create`, apply step 6's test to the new links (`_has_live_support`); with no live grounding input, refuse (`ValueError`, a fail-class unit error) or write it `tombstoned`; with a lost `context` input, write it `stale`. Add the race above as a test. |

## Minor and notes

### R9-F5: tombstoning by `replaces` (and a same-id rewrite) runs no closure over dependents (asked by the coordinator)

| Field | Content |
|---|---|
| Severity | note (spec gap; not required by DAT-1xx in M1) |
| Status | confirmed (probe 5) |
| Requirement | DAT-143, DAT-145, DAT-165; spec 01 section 9 (its trigger list), section 9 step 6's definition of a live artifact input; spec 04 section 2.4 (community reports, TIR-233) |
| Where | `src/retrellysrag/ingest/propagate.py:717-726`; deviation 10 of Task 20 |
| Scenario | A1 (entity, support x); A2 (relation, support A1 only). Regenerating A1 with a new generator and `replaces=A1` tombstones A1 and leaves A2 `valid`, though by step 6 A2 now has no live support. After a same-id `rewrite`, A2's stored `input_hash` for A1 no longer matches, so by DAT-145 A2 is stale, but nothing marks it. |
| Evidence | Probe 5: A1 `tombstoned`, A1' `valid`, A2 still `valid`. |
| Judgement | DAT-1xx does not require it in M1: spec 01 section 9 runs "when a source version is superseded, removed, expired or reprocessed", DAT-160 speaks only of lost chunks, DAT-165 says only "tombstones the old one", and spec 04 handles the one M6 case it names (a community report whose member changed) lazily (TIR-233). No P1 code creates artifact-on-artifact links outside tests. It is a real gap for M5/M6 (relations over entities), where it would surface. |
| Suggested fix | Record it as a spec 01 open point for M5/M6: either run steps 5 to 7 seeded from the artifacts `regenerate_artifact` tombstones or rewrites (the code needs only `_artifact_closure` seeded with artifact ids, one small change), or state that dependents are checked lazily by DAT-145's fingerprint. |

### R9-F6: `regenerate_artifact` drops the `IndexDelta`, so the `embed` job it needs is never named

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed (probe 6) |
| Requirement | TIR-026, TIR-204 ("its vector is written by the `embed` job, which TIR-026 names"), STO-108 |
| Where | `src/retrellysrag/ingest/propagate.py:742-748` (return type `str`, as the plan's interface states) |
| Scenario | Regenerating an indexable artifact (`table_summary`, later `entity`, `relation`, `community_report`) leaves it wanting a vector; `index_changes` returns `jobs == ("embed",)`, which `regenerate_artifact` discards. The caller cannot enqueue the job, so the artifact stays out of dense search until some other commit names `embed`. |
| Evidence | Probe 6: a spy on `index_changes` inside `regenerate_artifact` saw `jobs == ("embed",)`; the function returned only the id. |
| Suggested fix | Return the delta too (or a small report with id and delta). This changes a plan signature, so it needs the coordinator's agreement before Task 21 or P4 builds on it. |

### R9-F7: raw SQL in `ingest` against storage's physical tables; repositories imported from submodules

| Field | Content |
|---|---|
| Severity | minor (the SQL); note (the imports) |
| Status | confirmed (exact reasoning) |
| Requirement | MST-040 ("an implementation can be replaced without touching callers"), master section 3.3, `.claude/rules/python.md`; plan Task 20 step 4 ("through their public names only"); deviations 11 and 12 of Task 20, deviation 1 of Task 19 |
| Where | `src/retrellysrag/ingest/propagate.py:341-355` (`sqlite_master`, `chunk_fts`, `embeddings`, `llm_cache_inputs`); `propagate.py:640-643` (`source_versions`); imports at `commit.py:30-31`, `propagate.py:72-76`, `tiers/indexing.py:28-29` |
| Scenario | The audit reads `chunk_fts` by rowid and `embeddings` by `chunk_seq` instead of asking `KeywordIndex` and `VectorIndex`. Another `KeywordIndex` implementation (the reason the protocol exists) would make `audit_lost` fail with `no such table` or report nothing. The handler's unit list hard-codes the `source_versions` columns. Both pass the STO-004 scan only because `sqlite3` is not imported. |
| Judgement | The SQL is a real coupling to storage's schema from another subpackage. The submodule imports are not a behaviour defect: the plan's Interfaces define the repositories as concrete classes "constructed over a transaction" with no protocol, `storage/__init__` does not export them, and M0 has the same pattern (`engine/facade.py`, `config/service.py`, `mcp/server.py`). |
| Suggested fix | Add `KeywordIndex.has_rows(txn, ids) -> set[int]`, `VectorIndex.live_ids(txn, ids) -> set[int]` (any space) and `DocumentRepo.sources_with_searchable_superseded()`, and use them. Export `ChunkRepo`, `DocumentRepo`, `ArtifactRepo`, `INDEX_ID_BASE`, `input_fingerprint`, `PurgeReport` and `JobOutcome` from `storage/__init__` (its lazy `_EXPORTS` table) in one small task, or record the repositories as an accepted exception to master 3.3. |

### R9-F8: the DAT-074 "simulated crash" is a clean shutdown, and the done-unit skip it claims to test is untested

| Field | Content |
|---|---|
| Severity | note |
| Status | confirmed (code reading of `storage/worker.py` and the test); the race below is unverified |
| Requirement | DAT-074, STO-162, MST-092; Task 20 deviation 14 |
| Where | `tests/ingest/test_propagate.py:182-258`; `src/retrellysrag/ingest/propagate.py:648-651` |
| Scenario | `_Crash` (a `BaseException`) escapes `run_worker`, whose `finally` runs `close`, which releases the lease and requeues the job. A real kill leaves the job `running` and the lease held until it lapses, and the successor's recovery requeues it (with `crash_resumes`). The test proves that a committed unit stays committed and the job finishes, which a real kill would show too (each unit is one SQLite transaction), so the claim is sound. It does not prove that `ctx.done` skips anything: the units are re-read as "sources with a searchable superseded version", so a done unit is absent anyway (the implementer's equivalent mutant). Unverified race: if history is turned on again while the job is still queued, the resumed job clears `searchable` on versions superseded after the re-enable, which DAT-074 says the setting change does not affect. |
| Suggested fix | Accept the test as a unit-atomicity test and say so in its docstring; the real-kill path is M0's. Settle the re-enable case when P6 writes the settings path that enqueues the job: snapshot the target versions in the job's parameters, or cancel the job when history is turned on again. |

### R9-F9: the release of earlier expired-but-stored versions is found per source only

| Field | Content |
|---|---|
| Severity | note (for P2) |
| Status | unverified (depends on P2's expiry pass) |
| Requirement | DAT-077 ("the next expiry pass releases every `expired` version still `stored`") |
| Where | `src/retrellysrag/ingest/propagate.py:449-470` |
| Scenario | `expire_versions(source_id)` lists earlier `expired` and `stored` versions of the given source only. If P2 runs expiry only for sources that changed, a crash between an expiry commit and its release leaves a source that never changes again with a `stored` original that is never released. |
| Suggested fix | P2's expiry pass visits every source with a non-current or `expired` version, including those with nothing due (the "nothing due, earlier ids" branch already supports it). Settle it in P2's plan, with a test of a crash followed by a pass over an unchanged source. |

## Checked and found sound

- **DAT-160 atomicity.** Every operation runs in the caller's transaction; `index_changes` issues no transaction control (statement trace test with a raising proxy), opens no file and calls no model. `test_propagation_is_one_transaction__DAT_160` injects the failure at step 10 and has a second connection read mid-transaction. An exception path is a faithful proxy for rollback here, because a killed process's open SQLite transaction is discarded the same way. The only effect outside the transaction is `release_originals`, after the commit, as DAT-077 and STO-061 require.
- **Lost and affected sets.** Lost = placed in the changed version before step 1 with no `current` placement after (`ChunkRepo.lost`). Affected = direct dependents of any link role, then of each changed artifact until none is added. `context` links count as lost-but-not-grounding (DAT-141), `support` and `member` as grounding; already-`stale` artifacts are not rewritten or recounted. DAT-163 and DAT-143 are tested. History-searchable supersession keeps lost chunks indexed (DAT-074) while still staling their dependents, as section 9 states.
- **R3-F1.** Step 6 skips tombstoned artifacts (`propagate.py:255`); `set_status("valid")` refuses an artifact with null text, and only `rewrite` revives a tombstoned one (`artifacts.py:183-245`); tested.
- **FB9-N3 and STO-061.** `commit_version` refuses a `DocumentCommit` whose version is `stored`; `reprocess_version` never writes `original_state`; tested by `test_commit_never_writes_a_stored_original__STO_061`.
- **Expiry and release.** Per-version `OriginalsStore.release`, called after the commit with the union of `releasable_versions`; `LeaseLost` and `STO_DB_CORRUPT` propagate unchanged and leave the version `expired` and `stored` (tested); the next pass of the same source lists it (real child-process kill test, marked `slow`, which the default `addopts` does not deselect). The empty pass (nothing due, earlier ids) writes nothing and raises no epoch.
- **`lost_index_ids` and `audit_lost(index_ids=...)`.** Sound: `chunks.chunk_seq` is `AUTOINCREMENT` (`0001_base.sql:181`), so an index id from a deleted chunk is never reused by another chunk before an after-commit audit reads it.
- **Epoch.** Each operation raises once with STO-151's reason (`document`, `propagation`, `artifact`); a second `bump_epoch` in one transaction keeps the first reason (`corpus.py:686-700`), which matches "the reason of the first"; a patched no-op `bump_epoch` is rolled back by the guard for every operation (tested). `index_changes` raises none; the STO-283 dual writes touch only the non-visible `_new` tables.
- **Dual writes during a keyword rebuild.** Go through `KeywordIndex.add` and `remove` only; `indexing.py` reads no `keyword_rebuild` row (AST-scanned); removes run before step 9 deletes chunk rows, so the trigram old-text rule holds.
- **TIR-026's `embed` rule.** Named when dense is on and any added id wants a vector, including before an embedder is assigned (every added id); eager jobs only with added chunks, in `EAGER_JOBS` order; lazy switches name nothing.
- **TIR-027, TIR-029, MST-011, MST-064.** Index text lines and hash; artifact rows under `2**62 + artifact_seq` with the grounding chunk's heading; `chunks.text` never altered.
- **Error classes.** Nothing caught in `index_changes`, the commit, the propagation, the history handler or the release; the history handler's `STO_DB_BUSY`, `STO_DISK_FULL`, `STO_DB_CORRUPT`, `LeaseLost` and `JobStopped` reach the worker unchanged (tested), where Task 10's rules class them (`worker.py:800-846`).
- **Logging (DAT-280).** One info line per operation with ids and counts only; the audit's error line names ids only; error messages name ids, never text, titles or URIs.
- **Interface drift.** Signatures match the plan's Interfaces; the additions are defaulted fields and keyword arguments, recorded as deviations.

## Audit

Coordinator, 2026-12-03.

| Finding | Outcome |
|---|---|
| R9-F1 changed `index_header` leaves stale keyword row and vector | Spec gap, confirmed (probe). End of P1: spec clarification (header updatable in place; TIR-063 also triggered by a header change; where the re-embed list lives), then fix batch FB-13 (`ChunkRepo.set_index_header`, `index_changes(..., changed=())`, `IndexDelta.reembed`). Staleness is detected at the commit. Owner told it affects P2 planning |
| R9-F2 stale or regenerated prefix not in the keyword row | FB-13's `changed` mechanism; the spec clarification adds a requirement placed in M4 (first prefix writer) |
| R9-F3 `audit_lost` trusts the `indexed` flag | Fix now: batch FB-12 |
| R9-F4 regeneration writes `valid` with only lost support | Fix now (FB-12) |
| R9-F5 no closure over dependents of a replaced artifact | Open point placed in M5/M6 at the spec clarification |
| R9-F6 `regenerate_artifact` drops the `IndexDelta` | Fix now (FB-12); signature change approved as a low-risk deviation |
| R9-F7 raw SQL against index tables in ingest (MST-040) | FB-13 at the end of P1 (needs protocol methods; after FB-11 frees `embeddings.py`) |
| R9-F8 "crash" test is a clean shutdown; history-toggle case | FB-12: test the `ctx.done` skip; test the history-toggle case and fix if it fails |
| R9-F9 leftover `expired`+`stored` versions found only for the visited source | P2 (tell its planner): the expiry pass visits unchanged sources too |

## Re-review of FB-12

Reviewer, 2026-12-04. Scope: commit ed49a75 (`ingest/propagate.py`, `tests/ingest/test_propagate.py`,
`tests/support/records.py`) against R9-F3, F4, F6 and F8, report `docs/plans/reports/m1-p1-fb-12.md`.
Method: scratch worktrees at ed49a75~1 (new tests copied in) and at ed49a75 (mutants), run with the
main venv's interpreter and `PYTHONPATH` pointed at the worktree (checked: `retrellysrag` and
`tests.support` resolved to the worktree). Both worktrees are removed. `tests/ingest` at ed49a75:
37 passed (slow crash test included), macOS, Python 3.13.

### Assigned findings

| Finding | Fixed | Red on ed49a75~1 | Notes |
|---|---|---|---|
| R9-F3 | Yes: `audit_lost` decides "no longer indexed" from placements (`_searchably_placed`, `propagate.py:394`) and adds the flag check | Yes: `[] == ['indexed flag', 'keyword', 'vectors']` | Both mutants (flag check dropped; placement decision reverted to the flag) are caught by the `kinds` assertion |
| R9-F4 | Yes: `_status_of_links` (`propagate.py:817`) applies step 6 before `rewrite` or `create` | Yes, with an F6-only shim on the old code (the test otherwise fails on the return type): `total_changes` 89 != 81 (tombstoned artifact rewritten), and the deviation-4 test `'valid' == 'stale'` | Mutant "context links ignored" caught (2 failures). Over lost inputs the result is step 6's status, never `valid`: DAT-160, DAT-255 and DAT-170 hold |
| R9-F6 | Yes: `Regeneration(artifact_id, status, delta)` | Yes (type), and the test passes on the F6-only shim, so it tests the delta itself | Epoch now follows "a row was written", which also covers the stale rewrite and a tombstoned create; the STO-151 guard test still passes |
| R9-F8 (skip) | Test added with a real kill | Passes on the old code, as expected (the skip existed). Mutant with the skip removed fails: `(2, 0) == (1, 1)` | Only the run-report counts catch the mutant; `calls == [second]` would pass on it because `SqliteJobQueue.checkpoint` never applies a done unit (the report says so). Adequate |
| R9-F8 (history on again) | Yes: cutoff at the job's `created_at` (`propagate.py:693`), passed as `until` | Yes: a2 cleared though superseded after the job was enqueued | Mutant dropping `until=` in the apply is caught. Both times are DAT-004 text of fixed width (`YYYY-MM-DDTHH:MM:SS.sssZ`), so text comparison orders correctly |

### Changed existing tests (DAT-170)

- `test_regeneration_identity__DAT_165`: re-adding the removed source makes every input live, so the
  same-id rewrite to `valid` is still tested, now legitimately (the old expectation, `valid` over a
  lost support chunk, breaks DAT-255). Follows the spec; not weakened.
- `test_tombstoned_artifact_skipped_and_only_rewritten__DAT_164__DAT_165`: the new expectation
  (`stale`, `input_lost`, support live and `context` lost) is step 6's text. Follows the spec, but see
  RF12-N1.

### Must-fix

None.

### Minor

#### RF12-N1: no ingest test now shows a tombstoned artifact rewritten back to `valid`

| Field | Content |
|---|---|
| Severity | minor (test coverage lost by deviation 4) |
| Status | confirmed (mutant) |
| Requirement | DAT-165 ("otherwise rewrites that row's ... `status`"), R3-F1 (only a rewrite brings a tombstoned artifact back) |
| Where | `tests/ingest/test_propagate.py:1159-1164`; `src/retrellysrag/ingest/propagate.py:778-791` |
| Scenario | Before FB-12 the R3-F1 test ended with a tombstoned artifact regenerated to `valid`. It now ends at `stale`, and `test_regeneration_identity__DAT_165` covers only stale to `valid`. A mutant in `_put_artifact` that caps a tombstoned artifact at `stale` (`if existing.status == "tombstoned" and target == "valid": target = "stale"`) passes `tests/ingest` and `tests/storage/test_artifacts.py` (58 passed). In production that bug would make every rewrite of a tombstoned artifact whose inputs are live again end `stale`, so it is never returned under `stale_derived = exclude` (DAT-164) although nothing about it is stale. The repository-level `rewrite` test does not cover `_put_artifact`'s branch. |
| Suggested fix | In the R3-F1 test, after the `stale` step, commit the context source again and regenerate (or add a case where both inputs are live before the rewrite) and assert `valid` with the text back. |

#### RF12-N2: the artifact-input branch of `_status_of_links` is untested

| Field | Content |
|---|---|
| Severity | minor (latent until artifact-on-artifact producers exist, M5/M6) |
| Status | confirmed (mutants) |
| Requirement | Spec 01 section 9 step 6 ("a live chunk, or an artifact still `valid`"), DAT-160; report deviation 2 claims this case |
| Where | `src/retrellysrag/ingest/propagate.py:831` and `:779` |
| Scenario | Mutant A: an artifact input counts as live unless `tombstoned` (so a `stale` entity grounds a `valid` relation). Mutant B: an existing `stale` artifact with no live support is rewritten to `valid` (the `target == "tombstoned"` early return limited to tombstoned rows). Both pass all 35 non-slow `tests/ingest` tests. Every F4 case uses chunk inputs only. |
| Suggested fix | Add one case to the F4 test: a `relation` with a `member` link to an artifact that is `stale` regenerates as `tombstoned` (or `stale` with a live chunk support), never `valid`. Can ride with FB-13. |

#### RF12-N3: interface record not carried through

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed (reading) |
| Requirement | `.claude/rules/python.md` (a subpackage is used through its public interface); plan Task 20 Interfaces; R9-F7 |
| Where | `src/retrellysrag/ingest/__init__.py:12-33` (exports `regenerate_artifact`, not `Regeneration`); `docs/plans/2026-11-29-m1-p1-storage-core.md:3555-3559` (still `-> str`, no `until`); `src/retrellysrag/ingest/propagate.py:394` (new raw SQL over `chunk_placements` and `source_versions`) |
| Scenario | P4's regeneration job, written from the plan, expects `str` and has no public name to annotate the result with, so it imports `ingest.propagate` directly. FB-13, scoped from R9-F7's list, would miss `_searchably_placed`, the fourth raw-SQL reach into storage's schema. |
| Suggested fix | Export `Regeneration` from `ingest/__init__`; record the two signature changes against the plan's Interfaces (deviation note); add `ChunkRepo.indexed_by_placement(seqs)` to FB-13's list to replace `_searchably_placed`. |

### Note for P6 (not a finding)

The cutoff makes DAT-074's history job correct only if (a) the settings write enqueues a new job on
every off switch (the queue does no de-duplication today, so this holds if P6 never reuses an older
queued job, whose earlier `created_at` would miss versions superseded with history on between the two
switches), and (b) a commit's `superseded_at` (`ctx.now`) and its `history_searchable` are taken at the
same moment. Report deviation 6 states the clock half; P6's planner should get both.

### Checked and found sound

- Order in `commit_version` and `reprocess_version`: `put_artifacts` runs after the new version is
  `current` and its placements are written, so commit-time table summaries see their chunks live; a
  reprocess of a non-current version now yields `stale` or `tombstoned` summaries, which step 6
  requires.
- `_put_artifact` same-id paths: `valid` skipped before any check; `tombstoned` target writes nothing
  and raises no epoch; `stale` target rewrites then sets `stale` in the same transaction (no reader
  sees `valid`); `replaces` is tombstoned per DAT-165 whatever the new status.
- `audit_lost` in normal flows: the flag check agrees with placements under searchable history,
  removal, expiry and `unsearch_superseded` (DAT-171 tests pass); the new problem text names ids and
  flags only (DAT-280).
- History handler: units read with the same cutoff as the apply; `superseded_at` is set on the only
  path that supersedes (`commit.py:190-198`); error tests still propagate every class unchanged.
- Crash test: real child kill (tree), job left `running`, successor counts `crash_resumes == 1`; the
  child seam rebinds the module global that the handler's `apply` looks up at call time.

**Verdict:** R9 can close for FB-12's findings (F3, F4, F6, F8 fixed and red-proven); RF12-N1 to N3
are minor and can ride with FB-13.

### Audit of the FB-12 re-review (coordinator, 2026-12-04)

| Finding | Outcome |
|---|---|
| RF12-N1 no ingest test shows a tombstoned artifact rewritten back to `valid` | Defer to the end of P1: FB-13 adds the test |
| RF12-N2 two `_status_of_links` branches (`propagate.py:779`, `:831`) have no test | Defer to the end of P1: FB-13 adds unit tests that reach both with constructed rows |
| RF12-N3 `Regeneration` not exported; plan Interfaces still say `-> str` and omit `until`; raw SQL in `_searchably_placed` | Defer to the end of P1: FB-13 (export, protocol access for the SQL); the plan's Interfaces are corrected at phase close |
| P6 note: every history-off switch enqueues a new job; `ctx.now` and `history_searchable` read together | Added to the existing P6 planning note for FB-12 |

R9 is closed.

## Re-review of FB-13a

Reviewer, 2026-12-05. Scope: commit 2494c8b (diff against 2494c8b~1), report
`docs/plans/reports/m1-p1-fb-13a.md`, against R9-F1, R9-F2, R9-F7, RF12-N1 to N3, R1-F4, R1-F5,
DAT-104 and spec 04 open point 13. Specs: 04 (TIR-025, TIR-026, TIR-027, TIR-063, TIR-125), 01
(DAT-104, DAT-165, section 9 steps 1 and 6), 02 (STO-093, STO-096, STO-283). Method: probes under
`tests/_review_fb13a/` (deleted); scratch worktrees at 2494c8b~1 (new tests copied in) and at
2494c8b (mutants), run with the main venv's interpreter and `PYTHONPATH` on the worktree (checked:
`retrellysrag` resolved to the worktree). Both worktrees are removed. macOS, Python 3.13.

### Must-fix

None.

### Minor

#### FB13a-N1: with `index.lexical` off, a changed chunk keeps its live keyword row with the old index text

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | STO-093 ("a keyword row exists if and only if the chunk is `indexed` and `index.lexical` is on"), TIR-063 (found by the new header, not the old), TIR-025; `index_changes`' own rule "removes always run, so no row outlives its entry" (`tiers/indexing.py:152`) |
| Where | `src/retrellysrag/tiers/indexing.py:207-214` (step 5 runs only `if ctx.lexical`); report deviation 5 |
| Scenario | A corpus with `index.lexical` on has rows. The switch is turned off (a `corpus_settings` write; nothing deletes the live rows, and TIR-028 enqueues a rebuild only when the switch turns on). A new version keeps a chunk with another header: step 5 is skipped, so the live `chunk_fts` row keeps the old header. When the switch is turned on again, TIR-028 enqueues the rebuild, and STO-283 says queries use the old tables until the swap: keyword search then finds the chunk by its old header and not the new one, the opposite of TIR-063's test. Deviation 5's premise ("a keyword row exists only while `lexical` is on, so there is none to replace") is the same premise that `index_changes` rejects for removed chunks, whose removes run whatever `lexical` says. |
| Evidence | Probe: v1 `[("row one", "oldhdr"), ("row two")]` committed with lexical on; v2 `[("row one", "newhdr"), ("row three")]` committed with `dataclasses.replace(ctx.indexing, lexical=False)`. Afterwards `search("oldhdr") == [seq]`, `search("newhdr") == []`, `reembed == (seq,)`. The window is bounded (until the next keyword rebuild swaps), and chunks added while the switch is off are already missing in that window, but here the row returns a wrong match, not only a missing one. The new indexing test asserts `keyword.calls == []` for this case, so it pins the gap. |
| Suggested fix | In step 5, call `ctx.keyword.remove(txn, [seq])` for each changed chunk whatever `lexical` says, and `add` only when it is on (as removed chunks are treated); update the lexical-off case of `test_changed_goes_through_remove_then_add__TIR_025` to expect the remove. |

#### FB13a-N2: `UPDATE OR REPLACE` still deletes a kept origin record

| Field | Content |
|---|---|
| Severity | minor (no production path; the R1-F4 hardening is incomplete for one form) |
| Status | confirmed (probe) |
| Requirement | DAT-038 (`origin_records_keep`), R1-F4 (REPLACE conflict resolution bypasses the DELETE trigger) |
| Where | `src/retrellysrag/storage/migrations/corpus/0002_m1.sql:192-205` (the new comment says the two triggers close the REPLACE route) |
| Scenario | `UPDATE OR REPLACE origin_records SET origin_id = 'or_kept' WHERE origin_id = 'or_other'` resolves the primary-key conflict by deleting the kept row `or_kept`; with `recursive_triggers` off that delete fires no DELETE trigger, and `origin_records` has no UPDATE trigger, so nothing refuses it. `derived_artifacts` is not exposed the same way: its only unique columns (`artifact_id`, `artifact_seq`) are in `derived_artifacts_fixed`. |
| Evidence | Probe on a migrated corpus database: a plain `DELETE` of `or_kept` (version with a ledger entry) is refused; the `UPDATE OR REPLACE` above succeeds and leaves `[('or_kept', 'sv_no_ledger')]`, the kept row gone. No code in `src/` issues this statement (only plain `INSERT` at `storage/documents.py:472`). |
| Suggested fix | Add `BEFORE UPDATE OF origin_id ON origin_records` refusing any change of `origin_id` (or a `WHEN` that matches the keep scope), while `0002_m1.sql` is still amendable (STO-251), plus one more case in `test_m1_triggers_refuse_replace__DAT_146__DAT_038`. Alternatively narrow the SQL comment to the INSERT forms. |

### Notes (no finding)

- **Commit-time prefix path untested.** Mutant `_prefix_support_chunks(txn, left_valid)` in `finish`
  (dropping `artifacts_added`) passes `tests/ingest` and `tests/tiers/test_indexing.py` (59 passed).
  No P1 producer puts a `context_prefix` in `DocumentCommit.artifacts`, so nothing reaches it today;
  M4's planner should add a case if commit-time prefixes ever exist.
- **Dense off, then on (spec point).** TIR-025 lists `reembed` only while `index.dense` is on, and the
  code follows it. A chunk whose header changes while dense is off keeps a non-orphan vector built from
  the old index text; when dense turns on, TIR-028 enqueues `embed` for chunks wanting a vector, which
  excludes it (STO-105), so its stale vector is never replaced. Same class as open point 13; worth a
  line there when P2 settles it.
- **Spec 02 section 18** does not yet list `KeywordIndex.has_rows` or `VectorIndex.live_ids` (report
  deviation 1); the next spec 02 change should add them.

### Checked and found sound

- **`changed` path, spec conformance.** `write_document_rows` detects header changes for kept chunks
  on both commit and reprocess (`set_index_header` with `IS NOT`, so null to text and text to null
  count, and no other column changes); `finish` and `regenerate_artifact` pass header-changed and
  prefix support chunks; `index_changes` skips unindexed, added and removed ids, replaces the row
  through `remove` then `add` in the caller's transaction, lists `reembed` only with dense on, never
  orphans, and names `embed` for `reembed` alone (TIR-026). The row is built from the stored header
  and the prefix that is `valid` after the status change, because `_artifact_closure` and
  `_put_artifact` run before `index_changes`. Prefix cases checked by reading: staled or tombstoned
  by propagation, replaced through `replaces` (valid to valid, stale replaced, new one created
  `stale`), same-id rewrite from `stale` to `valid`, support chunk lost (removed, not listed). A
  `chunk_id` cannot appear twice in one document (occurrence number, master section 5), so a header
  cannot flap within one commit.
- **Other writers of index text.** `upsert_chunk`, `set_status`, `rewrite` and `index_changes` are
  called only from `ingest/propagate.py` and `ingest/commit.py`; every status change of an artifact
  goes through `finish` (closure) or `regenerate_artifact`. Removal, expiry, `unsearch_superseded`
  and the history job change no header or prefix. The keyword rebuild reads the stored header.
- **STO-283 dual writes.** `remove` deletes from the new tables for any id; `add` writes them only
  for `dual_write` ids, so a covered id is replaced in both and an uncovered one is left to the
  units (which read the new header); the test checks both.
- **Triggers.** Both refuse `INSERT OR REPLACE`, `REPLACE INTO` and the upsert (the test covers them);
  `derived_artifacts`' unique columns are exactly `artifact_id` and `artifact_seq`, `origin_records`'
  only key is `origin_id`. The only production inserts are plain `INSERT`s of new rows
  (`storage/artifacts.py:139` with a freshly allocated seq, `storage/documents.py:472`); `VACUUM INTO`
  and `backup()` copy pages and fire no triggers. The `OR` in `derived_artifacts_no_replace` is
  planned as `MULTI-INDEX OR` over the two unique indexes (probe), so an insert is not a table scan.
- **Protocol methods.** `has_rows` reads `chunk_fts` only (the contentless table, as `_delete` does),
  batched, read-only, in the caller's transaction; `live_ids` reads non-orphan rows per space through
  the (`model_fingerprint`, `chunk_seq`) key, and `embeddings.model_fingerprint` references
  `embedding_spaces`, so no row is missed by iterating spaces. Contract tests cover removed rows,
  orphans, artifacts and a write transaction. `ingest` now runs no SQL (AST test).
- **Red on the old code.** On 2494c8b~1 with the new tests copied in, every new `changed`, audit,
  MST-040 and REPLACE test fails for the stated reason. Mutants at 2494c8b: `regenerate_artifact`
  passing `changed=[]` fails the prefix test; `reprocess_version` passing no `header_changed` fails
  the reprocess test; `set_index_header` always reporting a change fails
  `test_unchanged_header_lists_nothing` and the repository test.
- **DAT-104.** `line_count_of` follows the rule, and the test's expected counts are written by hand,
  not computed by the code under test. RF12-N1 to N3 are closed as the report says; R1-F5 needs no
  change under DAT-165 as written. Open point 13 comments are at the three hand-off points.

**Verdict:** FB-13a closes R9-F1, R9-F2, R9-F7, RF12-N1 to N3 and R1-F4 (insert forms). FB13a-N1
and FB13a-N2 are minor and can be fixed in a small follow-up before P7 freezes `0002_m1.sql`.

### Audit of the FB-13a re-review (coordinator, 2026-12-05)

| Finding | Outcome |
|---|---|
| FB13a-N1 lexical off leaves a changed chunk's old keyword row | Fixed directly: `index_changes` removes changed chunks' rows whatever `lexical` and adds only when on; the lexical-off test now expects the remove (red first: `assert [] == ['remove']`) |
| FB13a-N2 `UPDATE OR REPLACE ... SET origin_id = <kept>` deletes a kept origin record | Fixed directly: trigger `origin_records_keep_moved_onto` (BEFORE UPDATE OF origin_id) in `0002_m1.sql`, tested in `test_m1_triggers_refuse_replace` (red first: DID NOT RAISE) |
| Note: no test of a prefix becoming valid during a commit | No P1 writer; TIR-125's M4 tests cover it |
| Note: header change while dense is off leaves the old vector | Added to spec 04 open point 13 (P2 settles it) |
| Note: spec 02 section 18 lacks `has_rows`, `live_ids` | Next spec 02 pass (kickoff list) |
| Found by FB-13a: `valid_context_prefix` took the newest prefix | Fixed directly to TIR-027's rule (earliest `generated_at`, then lowest `artifact_id`), test first |

**R9 stays closed; FB-13a closed.**
