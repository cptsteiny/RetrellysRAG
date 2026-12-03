# M1 P1 Task 19: Indexing entry point

| | |
|---|---|
| Task | Task 19 of `docs/plans/2026-11-29-m1-p1-storage-core.md` (review unit R9, with Task 20) |
| Requirements | TIR-025, TIR-026, TIR-027, TIR-029 (TIR-053's kind set), STO-283 (the dual writes as seen from the entry point), MST-011, MST-064 |
| Status | Implemented test first; 12 tests pass on 3.13 and 3.12; the whole suite passes on the shared tree |
| Not committed | As instructed |

## 1. Files

| File | Change |
|---|---|
| `src/retrellysrag/tiers/__init__.py` | New. Exports `index_changes`, `build_index_text`, `index_text_sha256`, `AddedChunk`, `IndexingContext`, `IndexDelta` |
| `src/retrellysrag/tiers/indexing.py` | New. `EAGER_JOBS`, `INDEXABLE_ARTIFACT_KINDS`, `AddedChunk`, `IndexingContext`, `IndexDelta`, `build_index_text`, `index_text_sha256`, `keyword_fields`, `artifact_index_text`, `index_changes` |
| `tests/tiers/__init__.py` | New, empty (as `tests/config/` has one) |
| `tests/tiers/test_indexing.py` | New. 12 tests |

No other file was changed. No storage module was touched.

## 2. Requirements now covered by passing tests

All in `tests/tiers/test_indexing.py`:

| Requirement | Tests |
|---|---|
| TIR-025 | `test_index_changes_no_model_file_or_transaction__TIR_025`, `test_index_changes_inside_caller_transaction__TIR_025`, `test_lexical_off_removes_but_adds_nothing__TIR_025`, `test_unknown_ids_raise_lookup_error__TIR_025`, `test_sqlite_error_from_an_index_propagates__TIR_025` |
| TIR-026 | `test_delta_jobs_embed_and_eager_only__TIR_026`, `test_wanting_reads_vectors_through_the_protocol__TIR_026` |
| TIR-027 | `test_index_text_lines_and_hash__TIR_027` |
| TIR-029 | `test_table_summary_indexed_under_artifact_id__TIR_029` |
| STO-283 | `test_dual_writes_while_keyword_rebuild_runs__STO_283` |
| MST-011 | `test_one_chunk_universe__MST_011` |
| MST-064 | `test_index_text_never_quoted__MST_064` |

`tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md
--report-only` no longer lists TIR-025 to TIR-027, TIR-029 or MST-064.

Every test in the plan's step 1 is present under its plan name. Three were added: the fake-index
test of `lexical` off (removes always run, no add), the `LookupError` test, and the error
propagation test (the plan's error boundary: nothing caught). A fourth, the protocol-level
`wanting` test, uses a recording fake to show `wanting_vector` is in id order and reads only the
assigned fingerprint.

The recording fakes satisfy `KeywordIndex` and `VectorIndex` (`isinstance` with the
`runtime_checkable` protocols is asserted); every protocol method the call should not use fails
the test when called.

## 3. Red run (step 2)

The tests were written first, before `src/retrellysrag/tiers/` existed.
`timeout 600 uv run pytest tests/tiers -q`, exit 2:

```
________________ ERROR collecting tests/tiers/test_indexing.py _________________
ImportError while importing test module '<repo>/tests/tiers/test_indexing.py'.
tests/tiers/test_indexing.py:29: in <module>
    import retrellysrag.tiers.indexing as indexing_module
E   ModuleNotFoundError: No module named 'retrellysrag.tiers'
=========================== short test summary info ============================
ERROR tests/tiers/test_indexing.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 0.06s
```

This is the failure the plan expects. All 12 tests passed on the first run of the
implementation, so I checked that they catch real defects by changing the implementation on
purpose and restoring it after each run (`diff` against a saved copy confirmed the restore):

| Deliberate defect | Tests that failed |
|---|---|
| Keyword add while `lexical` is off | `test_lexical_off_removes_but_adds_nothing__TIR_025` |
| Removes only while `lexical` is on | same |
| A `SAVEPOINT` / `RELEASE` issued inside | `test_index_changes_no_model_file_or_transaction__TIR_025` |
| A `Path.read_text()` inside | same |
| An epoch raise inside | `..._inside_caller_transaction__TIR_025`, `..._STO_283` |
| No prefix in the chunk's keyword fields | `..._STO_283`, `..._MST_064` |
| Index header ignored | `..._MST_064` |
| Eager jobs named with no added chunk | `test_delta_jobs_embed_and_eager_only__TIR_026` |
| `wanting` ignores existing vectors | both TIR-026 tests |
| Artifacts left out of `wanting` | `..._TIR_026`, `..._TIR_029` |
| `wanting` empty before an embedder is assigned | `..._TIR_026` |
| Artifact kinds not filtered | `..._TIR_029` |
| Artifact keyword heading empty | `..._TIR_029` |
| Removed artifacts dropped | `..._lexical_off_...__TIR_025`, `..._TIR_029` |
| No orphaning | four tests |

## 4. Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/tiers -v` | 12 passed, exit 0 (Python 3.13) |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/tiers -q` | 12 passed, exit 0 |
| `uv run ruff check` (whole tree) | All checks passed, exit 0 |
| `uv run ruff format --check` (whole tree) | 226 files already formatted, exit 0 |
| `timeout 900 uv run pytest -q -x -p no:cacheprovider` (whole suite, shared tree with other agents' uncommitted storage files) | 1486 passed, 3 deselected, exit 0, 393 s |

The first `ruff check` found three lines over 100 characters, and `ruff format` fixed them. Both
commands then passed.

## 5. Behaviour as implemented

The steps follow the plan's behaviour list:

1. Resolve every id before any write. An unknown chunk id (added or removed) or artifact id
   (added or removed) is a `LookupError`.
2. Added chunks: while `ctx.lexical` is on, `keyword.add(txn, chunk_seq, keyword_fields(heading_path,
   added.index_header, valid_context_prefix, text))`.
3. Added artifacts of a kind in `INDEXABLE_ARTIFACT_KINDS`: while `ctx.lexical` is on,
   `keyword.add` under `INDEX_ID_BASE + artifact_seq` with `heading` taken from the grounding
   chunk's heading path, an empty `header` and `prefix`, and the artifact text as `body`. Other
   kinds are skipped and counted nowhere.
4. Removed chunks and indexable artifacts: `keyword.remove` (whatever `lexical` is) and
   `vectors.orphan`, as one id-ordered list. Nothing is deleted from `chunks` here.
5. Dual writes: none here. They are inside `KeywordIndex.add` and `remove`. An AST scan asserts
   that the module names no `rebuild_state` and holds no `keyword_rebuild` string.
6. Graph: nothing (M5).
7. `wanting_vector` (only while `ctx.dense` is on): the added chunk and indexable-artifact ids in
   id order. With a fingerprint, these are the ids `get_vectors` does not return. With no
   fingerprint, all of them.
8. `jobs`: `"embed"` while `ctx.dense` is on and `wanting_vector` is not empty. Then, when
   `added` is not empty, `EAGER_JOBS[s]` for each eager switch `s`, in the order of
   `EAGER_JOBS`.
9. and 10. No transaction control, no file, no model, no network, and no epoch raise. Each is
   tested.

**Error boundary:** none caught, as the plan states. A `LookupError` (unknown id), a
`ValueError` (an added indexable artifact with no text), or any `sqlite3` error from an index
propagates to the caller's transaction, which rolls back. The calling unit fails, and P2
classifies it. No retry, pause or halt class is chosen here. The propagation test checks that an
`sqlite3.OperationalError` raised inside `keyword.add` reaches the caller.

## 6. Deviations and assumptions

| # | Point | Spec or plan text it reads | Why |
|---|---|---|---|
| 1 | `ChunkRepo` comes from `retrellysrag.storage.chunks`, and `ArtifactRepo` and `INDEX_ID_BASE` from `retrellysrag.storage.artifacts`, not from `retrellysrag.storage`. `KeywordFields`, `KeywordIndex` and `VectorIndex` come from `retrellysrag.storage` | Master 3.3: "A subpackage imports from another only through that subpackage's public interface module"; plan Task 19 "Consumes: ... `ChunkRepo` (Task 14); `ArtifactRepo`, `INDEX_ID_BASE` (Task 15)" | `storage/__init__.py` does not export the repositories, and changing it is outside this task's files. There is precedent: `engine/facade.py` imports `storage.registry`. The coordinator may want `storage/__init__` to export the repositories later |
| 2 | Removed artifacts are filtered by kind like added ones. A removed `context_prefix` (or another non-indexable kind) is not passed to `remove` or `orphan`, and is not counted | Plan step 3 states the filter for added artifacts only; step 4 says "For removed chunks and artifacts" | Such an artifact never has a keyword row or a vector (STO-096, STO-108), and counting it in `artifacts_removed` would be misleading |
| 3 | An unknown artifact id (added or removed) is a `LookupError`, as for chunks | Step 1 names only chunk ids | The index id must be resolved, and `ArtifactRepo.index_id` raises `LookupError` for the same case |
| 4 | The valid context prefix is read only while `lexical` is on | Step 2 lists the read before the `when ctx.lexical` clause | The prefix is used only in the keyword fields. The embed job builds the index text itself (`build_index_text`) |
| 5 | Count meanings: `keyword_added` is the number of `keyword.add` calls (chunks and artifacts). `keyword_removed` is the number of ids passed to `keyword.remove` (the protocol returns nothing, so rows actually deleted are unknown). `vectors_orphaned` is `orphan()`'s return (rows changed, all spaces). `artifacts_indexed` and `artifacts_removed` count indexable artifacts whatever `lexical` is. `wanting_vector` is the length of the tuple | Plan: the six key names only | Not defined further in the plan or spec |
| 6 | Adds run before removes, in the plan's step order. An id named in both `added` and `removed` ends unindexed. There is no check for overlap | Steps 2 to 4 | The plan defines no overlap rule, and Task 20's sets are disjoint by construction |
| 7 | No check of an added artifact's status | STO-096: "has one `chunk_fts` row while its status is `valid`" | That is the caller's responsibility (the transaction that makes it valid). Only a missing text (a tombstoned artifact) raises `ValueError`, because there is nothing to index |
| 8 | `EAGER_JOBS` is a read-only `MappingProxyType`; `IndexDelta.counts` is one too | Plan: `Mapping[str, str]` / `Mapping[str, int]` | Immutability; it compares equal to a dict |
| 9 | `tests/tiers/__init__.py` was created | Plan: "if the tests tree needs it, as `tests/storage/` has one" | `tests/storage/` has none in fact; `tests/config/` has one. Either layout works |

**The coordinator's notes on FB-2 and FB-3.** Neither applies to this task's code:
`index_changes` never calls `check_corpus_write` or `CorpusSettings.set`/`unset`, and never
calls `VectorIndex.add` (embedding is the embed job's work; TIR-025 allows no model). So there is
no `rejected` list to carry. A refused re-embed's orphaning happens inside `add`, not here.
`vectors_orphaned` counts only `orphan()`'s rows. The `embeddings_live` rules are used as
committed, through `get_vectors` and `orphan`.

## 7. An observation for the reviewer: possible gap in TIR-026 / spec 04 section 2.4

`wanting_vector` follows plan step 7 exactly: an id wants a vector when it has no non-orphan
vector for the fingerprint. It does not compare the stored vector's `index_text_sha256` with the
current index text.

Spec 04 section 2.4 says a vector is stale when its `index_text_sha256` differs ("Embed job
replaces the row", TIR-063). Two kinds of chunk are passed to `index_changes` again with an
existing vector and a changed index text:

- a chunk whose context prefix changed (STO-093, a replaced prefix)
- a reprocessed chunk whose `index_header` changed (the index header is not part of the chunk id)

Neither is reported as wanting a vector, so no `embed` is named for it. The `VectorIndex`
protocol has no read of an id's stored hash (`find_vector` searches by hash, not by id), so
following the spec here would need a protocol change or a decision on where staleness is
detected (perhaps the embed job, or `wanting`). In P1 no prefix is written, but Task 20's
reprocess path could reach it. I did not change the plan's rule. This is for the coordinator to
place.

## 8. Not completed

Nothing in the task is left undone. The commit (step 4) was not made, as instructed.
