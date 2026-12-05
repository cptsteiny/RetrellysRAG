# M1 P1 fix batch FB-13a: report

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`. Sources: `docs/plans/reviews/m1-p1-r9-indexing-propagation.md`
(R9-F1, R9-F2, R9-F7 and the re-review of FB-12: RF12-N1 to N3), `docs/plans/reviews/m1-p1-r1-schema-interfaces.md`
(R1-F4, R1-F5), spec 01 section 7.1 (DAT-104), spec 04 open point 13. Implemented to the spec text committed in
e4ed4db. Nothing committed.

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/storage/chunks.py` | `ChunkRepo.set_index_header`, `indexed_by_placement`, `cached_text_hashes` |
| `src/retrellysrag/storage/documents.py` | `DocumentRepo.sources_with_searchable_superseded(until=)` |
| `src/retrellysrag/storage/keyword.py` | `SqliteKeywordIndex.has_rows` |
| `src/retrellysrag/storage/embeddings.py` | `SqliteVectorIndex.live_ids` |
| `src/retrellysrag/storage/protocols.py` | `KeywordIndex.has_rows`, `VectorIndex.live_ids` |
| `src/retrellysrag/storage/migrations/corpus/0002_m1.sql` | triggers `origin_records_keep_replace`, `derived_artifacts_no_replace`; header comment "four triggers" |
| `src/retrellysrag/tiers/indexing.py` | `index_changes(..., changed=())`, `IndexDelta.reembed`, counts `keyword_replaced` and `reembed`, open point 13 comment |
| `src/retrellysrag/ingest/propagate.py` | header changes detected in step 1 (`DocumentRows`), `changed` in `finish` and `regenerate_artifact` (headers and prefixes), `audit_lost(..., indexing=)` through the protocols, history units through `DocumentRepo`, `_searchably_placed` removed, open point 13 comment |
| `src/retrellysrag/ingest/commit.py` | passes `header_changed`; open point 13 comment on `PropagationReport.delta` |
| `src/retrellysrag/ingest/__init__.py` | exports `Regeneration` |
| `docs/plans/2026-11-29-m1-p1-storage-core.md` | Interfaces: `regenerate_artifact -> Regeneration`, `unsearch_superseded(..., until=)`, `audit_lost(..., indexing=, index_ids=)`, `index_changes(..., changed=())`, `IndexDelta.reembed`, the new repository and protocol methods |
| `tests/tiers/test_indexing.py` | 3 new tests; `COUNT_KEYS` and one counts dict gain the two new keys |
| `tests/ingest/test_propagate.py` | 10 new tests; the Task 19 characterization test of the old header behaviour replaced by the TIR-063 behaviour; `_audit_after` passes `indexing`; the DAT-170 mock of `index_changes` takes `**kw` |
| `tests/storage/test_chunks.py` | DAT-104 (7 cases), `set_index_header`, `indexed_by_placement`, `cached_text_hashes` |
| `tests/storage/test_documents.py` | `sources_with_searchable_superseded` |
| `tests/storage/contracts/keyword_index_contract.py`, `vector_index_contract.py` | `has_rows`, `live_ids` contract tests |
| `tests/storage/test_protocols.py` | method sets gain `has_rows` and `live_ids` |
| `tests/storage/test_m1_schema.py` | REPLACE hardening test |
| `tests/storage/test_schema.py` | fixture `_add_text` uses `line_count_of` (DAT-104) instead of `count("\n") + 1` |

None of FB-14's files was touched.

## Per item

### 1. R9-F1, R9-F2, R9-F7: changed index text and protocol access

**Change.**
- `ChunkRepo.set_index_header(chunk_id, header) -> bool`: `UPDATE chunks SET index_header = ? WHERE chunk_id = ? AND index_header IS NOT ?`; changes no other column; returns whether it changed.
- `write_document_rows` (step 1 of a commit and of a reprocess) calls it for every chunk of the document after `upsert_chunk` and returns `DocumentRows(seqs, header_changed)`. A chunk inserted in the same call already holds its header, so only a kept chunk can be named.
- `finish` passes `changed` to its one `index_changes` call: the header-changed chunks plus the support chunks of `context_prefix` artifacts that became `valid` in step 1 or left `valid` in steps 6 and 7 (spec 01 section 9 step 6). `regenerate_artifact` does the same for a prefix that it makes `valid` or that leaves `valid` (its own, or the one `replaces` names): TIR-125 (a), the holder's own transaction.
- `index_changes(..., changed=())`: each changed chunk that is indexed and is neither added nor removed in the same call gets its keyword row replaced through `KeywordIndex.remove` then `add` (only with `lexical` on), and, with `dense` on, is listed in `IndexDelta.reembed` (id order). Its vector is not orphaned. `embed` is named when `dense` is on and a chunk wants a vector or is listed in `reembed`. Eager jobs stay tied to added chunks. An unknown changed id is a `LookupError` before any write.
- R9-F7: `audit_lost` takes `indexing: IndexingContext` (keyword-only, required) and asks `KeywordIndex.has_rows` and `VectorIndex.live_ids` (new protocol methods) instead of reading `chunk_fts` and `embeddings`. "Indexed by placement" comes from `ChunkRepo.indexed_by_placement` (replacing `_searchably_placed`, RF12-N3), the cache check from `ChunkRepo.cached_text_hashes` (empty until `llm_cache_inputs` exists, M4), and the history job's units from `DocumentRepo.sources_with_searchable_superseded(until=)`. No `.query(` or `.execute(` call is left in `ingest`.

**Tests.** `test_changed_chunk_row_replaced_and_listed_for_reembed__TIR_025__TIR_063`, `test_changed_goes_through_remove_then_add__TIR_025`, `test_changed_follows_a_running_keyword_rebuild__STO_283`, `test_set_index_header_changes_only_the_header__STO_093`, `test_kept_chunk_with_new_header_found_by_new_header__TIR_063__STO_093` (the test spec 02 STO-093 and spec 04 TIR-063 describe: found by the new header and not the old, inside the commit's transaction and after, other columns unchanged, in `reembed` with `embed` named, vector not orphaned; plus a dense-off case), `test_reprocess_with_changed_index_header_replaces_row__DAT_166__TIR_063`, `test_unchanged_header_lists_nothing__DAT_162__TIR_063`, `test_prefix_becoming_or_leaving_valid_replaces_chunk_row__STO_093__TIR_063` (valid prefix found, staled by propagation and gone with the chunk in `reembed`, regenerated with `replaces`, a valid one replaced by another, support chunk lost), `test_audit_asks_the_index_protocols__DAT_170__MST_040` (a fake backend's rows are reported), `test_ingest_reaches_storage_through_its_interfaces__MST_040` (AST scan), `test_indexed_by_placement_reads_placements_not_the_flag__DAT_012`, `test_cached_text_hashes_empty_until_the_cache_table_exists__DAT_170`, `test_sources_with_searchable_superseded_until__DAT_074`, contract tests `test_contract_has_rows__STO_093` and `test_contract_live_ids__STO_103`.

**Red run** (working tree before the code change, `tests/ingest tests/tiers` and the storage files, `-m "not slow"`): `26 failed, 238 passed`. Quoted failures:
- `test_kept_chunk_with_new_header_found_by_new_header__TIR_063__STO_093`: `assert [i for i, _ in inside] == [seq]` / `E assert [] == [1]` (the new header is not found: R9-F1).
- `test_prefix_becoming_or_leaving_valid_replaces_chunk_row__STO_093__TIR_063`: `assert env.search("prefixword", ctx) == [xs]` / `E assert [] == [1]` (R9-F2).
- `test_reprocess_with_changed_index_header_replaces_row__DAT_166__TIR_063`, `test_unchanged_header_lists_nothing__DAT_162__TIR_063`: `AttributeError: 'IndexDelta' object has no attribute 'reembed'`.
- `test_changed_goes_through_remove_then_add__TIR_025`: `TypeError: index_changes() got an unexpected keyword argument 'changed'`; the other two indexing tests: `AttributeError: 'ChunkRepo' object has no attribute 'set_index_header'`.
- `test_audit_asks_the_index_protocols__DAT_170__MST_040` and the four existing audit tests through `_audit_after`: `TypeError: audit_lost() got an unexpected keyword argument 'indexing'`.
- `test_ingest_reaches_storage_through_its_interfaces__MST_040`: `Left contains 12 more items, first extra item: 'propagate.py:353 .query('`.
- Repository and contract tests: `AttributeError` for `set_index_header`, `indexed_by_placement`, `cached_text_hashes`, `sources_with_searchable_superseded`, `has_rows`, `live_ids`.
- `test_index_protocols_exported_and_runtime_checkable__STO_320` (method sets), `test_index_protocol_returns_are_allowed_types__MST_041` (`assert 21 == (7 + 16)`), and the two count tests of `test_indexing.py` (the new count keys).

### 2. RF12-N1, N2, N3

**Change.** No production change for N1 and N2 (coverage only). N3: `Regeneration` exported from `retrellysrag.ingest`; `_searchably_placed` replaced (item 1); plan Interfaces corrected (`regenerate_artifact -> Regeneration`, `unsearch_superseded(..., until=)`).

**Tests.** `test_tombstoned_artifact_rewritten_to_valid_when_inputs_live__DAT_165` (N1), `test_artifact_input_live_only_while_valid__DAT_160__DAT_165` (N2, branch at `_status_of_links`'s artifact input), `test_stale_artifact_without_live_support_not_rewritten__DAT_160__DAT_165` (N2, the existing-artifact early return), both N2 tests over constructed rows (statuses set with `ArtifactRepo.set_status`), `test_regeneration_result_exported__DAT_165` (N3).

**Red run.** N3: `AssertionError: assert 'Regeneration' in ['CommitContext', 'PropagationReport', 'audit_lost', ...]`. N1 and N2 test behaviour that exists, so they pass on HEAD (e4ed4db) in a scratch worktree (`10 passed`, with the DAT-104 cases). Each fails on the reviewer's mutant applied to HEAD in that worktree:
- N1 mutant (a tombstoned artifact rewritten toward `valid` capped at `stale`): `E AssertionError: assert ('ar_403a5ef7...9c5', 'stale') == ('ar_403a5ef7...9c5', 'valid')`.
- N2 mutant A (an artifact input live unless `tombstoned`): `E AssertionError: assert 'valid' == 'tombstoned'`.
- N2 mutant B (the no-live-support early return limited to tombstoned rows): `E assert 34 == 32` (`total_changes`: the stale artifact was rewritten).

### 3. DAT-104

**Change.** None in production: `put_text` already compares `line_count` with `line_count_of`, which follows DAT-104. The fixture `_add_text` in `tests/storage/test_schema.py` now uses `line_count_of` instead of `count("\n") + 1`.

**Test.** `test_line_count_refused_unless_dat_104_rule__DAT_104` (7 cases: `""`, `"a"`, `"a\nb"`, `"a\nb\n"`, `"\n"`, `"\n\n"`, `"a\n\nb"`): every wrong count, including `count("\n") + 1`, is refused with `ValueError` naming `line_count` and nothing is written; the DAT-104 count is stored.

**Red run.** Passes on HEAD (existing behaviour). On mutants in the scratch worktree: `put_text` comparing with `count("\n") + 1`: `4 failed, 3 passed` (`DID NOT RAISE ValueError` for `""`, `"a\nb\n"`, `"\n"`, `"\n\n"`); no check at all: 7 failed (`DID NOT RAISE ValueError`, and `CHECK constraint failed: line_count >= 0` for the empty text).

### 4. Spec 04 open point 13: comments only

Comments naming the crash window between the commit and the `embed` enqueue (the re-embed list is lost; spec 04 open point 13, settled in P2) on `IndexDelta` (`tiers/indexing.py`), `PropagationReport.delta` (`ingest/commit.py`) and `regenerate_artifact` (`ingest/propagate.py`). No P1 code enqueues `embed` after a commit; these are the hand-off points a P2 caller uses. No behaviour change, no test.

### 5. R1-F4 (part) and R1-F5

**R1-F4 change.** Two `BEFORE INSERT` triggers in `0002_m1.sql`. A `BEFORE INSERT` trigger runs before conflict resolution, so it sees `INSERT OR REPLACE`, `REPLACE INTO` and upserts alike, whatever `recursive_triggers` says (it is off on our connections, so the REPLACE delete fires no DELETE trigger):
- `derived_artifacts_no_replace`: refuses an insert whose `artifact_id` or `artifact_seq` already exists (`'derived_artifacts rows are never replaced'`).
- `origin_records_keep_replace`: refuses an insert over an `origin_id` whose stored row's version has a ledger entry, the same scope as `origin_records_keep` and the same message.
Both only `RAISE`, so the script stays additive (STO-252: "triggers that refuse writes"). STO-251 allows amending the script before the first release; a corpus built locally from the earlier script fails its hash check (`STO_MIGRATION_FAILED`) and must be recreated (pre-release; no database outside tests exists).

**Test.** `test_m1_triggers_refuse_replace__DAT_146__DAT_038`: `INSERT OR REPLACE` and `REPLACE INTO` over the same `artifact_id` (with a new seq, kind and fingerprint), `INSERT OR REPLACE` over the same `artifact_seq`, and an upsert are refused with the rows unchanged; `INSERT OR REPLACE` and `REPLACE INTO` over a kept origin record are refused; a new artifact, a new origin record and a REPLACE over an origin record without a ledger entry still succeed.

**Red run.** `E Failed: DID NOT RAISE IntegrityError` at the first `INSERT OR REPLACE` of `derived_artifacts`.

**R1-F5: no trigger change.** DAT-165 as written in e4ed4db: "Regeneration with the same kind, inputs and generator ... rewrites that row's `text`, `text_sha256`, `generated_at` and `status`. No other field of an artifact is edited in place." `input_fingerprint` is therefore fixed in place, which is what `derived_artifacts_fixed` enforces; the minimal trigger change consistent with DAT-165 is none. The existing `test_m1_triggers_refuse_writes__STO_252` already tests that an UPDATE of `input_fingerprint` is refused, and `test_regeneration_identity__DAT_165` that a same-id rewrite keeps it. Whether an in-place rewrite should also refresh `input_fingerprint` (and the links' `input_hash`) for an artifact whose artifact input was rewritten is the question of spec 04 open point 12 (dependents of a replaced or rewritten artifact, M5/M6), so it needs a spec decision there, not here. The P7 freeze of `0002_m1.sql` does not lock it in: a later migration can drop and recreate the trigger (it would then not be additive under STO-252, which is a cost the M5/M6 planner should know). I did not stop on this, because no change is needed to match DAT-165 as written.

## Results

| Command | Result |
|---|---|
| `uv run pytest -p no:cacheprovider -q` (Python 3.13, whole suite, with FB-14's changes then in the tree, now committed as 61aab92) | `1760 passed, 3 deselected in 611.31s`, exit 0 |
| `uv run --isolated --python 3.12 pytest -p no:cacheprovider -q` (whole suite; FB-14 committed, FB-13b edits partly in the tree meanwhile) | `1760 passed, 3 deselected in 615.46s`, exit 0 |
| `uv run ruff check --no-cache` | after my change: `All checks passed!`, exit 0. Rerun at the end: exit 1, two E501 in FB-13b's in-progress files (`storage/settings.py:123`, `tests/storage/test_vecfile.py:692`), not mine |
| `uv run ruff format --check` | after my change: `250 files already formatted`, exit 0. Rerun at the end: exit 1, three of FB-13b's in-progress files (`storage/maintenance.py`, `storage/settings.py`, `tests/storage/test_vecfile.py`) |
| `ruff check --no-cache` and `ruff format --check` on my 27 files only | `All checks passed!`, exit 0; `27 files already formatted`, exit 0 |
| Own files, 3.13, after the change: `tests/ingest tests/tiers` and `test_chunks`, `test_protocols`, `test_m1_schema`, `test_documents`, `test_schema`, `test_artifacts`, `test_epoch_guard_m1`, `test_keyword`, `test_embeddings`, `-m "not slow"` | `402 passed, 2 deselected`, exit 0 |

## Deviations and assumptions

1. **Protocol methods beyond spec 02 section 18.** `KeywordIndex.has_rows` and `VectorIndex.live_ids` are not in section 18's operation lists ("`count`, `available`"; "`orphan`, `wanting` and `coverage`"). R9-F7's suggested fix names them and the R9 audit records "FB-13 ... needs protocol methods". Section 18 needs both names at the next spec 02 change.
2. **`audit_lost` takes a required keyword `indexing`.** Without the indexes it cannot ask the protocols. Callers in the code (`finish`, `unsearch_superseded`) pass `ctx.indexing`. The plan's Interfaces are updated.
3. **`write_document_rows` returns `DocumentRows`** instead of `list[int]` (internal to `ingest`, not exported).
4. **`IndexDelta.counts` gains `keyword_replaced` and `reembed`.** Two existing tests that pinned the exact key set were updated.
5. **`changed` with `lexical` off** writes no keyword row (no remove either): a keyword row exists only while `lexical` is on (STO-093), so there is none to replace. The chunk is still listed for re-embedding when `dense` is on.
6. **The changed chunk's `index_header` in its keyword row** comes from the `AddedChunk` passed in `changed`, as for `added`; the callers pass the stored header, which `set_index_header` has just written.
7. **Prefix wiring in `regenerate_artifact` (R9-F2).** I implemented TIR-125 (a) there, because `regenerate_artifact` is the holder's own write. A host-delegated acceptance (TIR-125 (b), M4) must not go through it as is, because the accepting transaction must leave the chunk's row alone (STO-053, STO-169). This is stated in a code comment for the M4 planner.
8. **The cache check of the audit** moved into `ChunkRepo.cached_text_hashes`, which still reads `sqlite_master` for the table's existence. That SQL is now in storage, which owns `llm_cache_inputs` (spec 02 section 5).
9. **`live_ids`** runs one statement per space, so the (`model_fingerprint`, `chunk_seq`) key serves it. The old audit statement had no fingerprint.
10. **Scratch worktree mutants.** The mutants were applied to a detached scratch worktree at HEAD (removed afterwards) and reverted there with `git checkout -q -- <file>` between mutants. That command ran only inside that private worktree, never in the shared tree; I note it because the brief forbids it in general.

## Found, not changed

- **TIR-027 tie-break.** `ArtifactRepo.valid_context_prefix` orders by `generated_at DESC, artifact_seq DESC` (the newest). TIR-027 as clarified in e4ed4db says "the one with the earliest `generated_at`, then the lowest `artifact_id`". Only TIR-125 (b) (M4) can leave two prefixes `valid`, so nothing in P1 reaches it. It is outside this batch's items and not changed. It needs a fix with a test before M4 writes prefixes.

## Not completed

Nothing. Both whole-suite runs shared the tree with other agents (FB-14 uncommitted during the 3.13 run, FB-13b editing other files during the 3.12 run), so the coordinator's run before the commit is the one that counts.
