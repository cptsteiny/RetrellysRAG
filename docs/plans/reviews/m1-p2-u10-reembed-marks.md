# M1 P2 U10 review: re-embed marks in `VectorIndex`, write step 1's count, `max_chunk_seq`

| | |
|---|---|
| Unit | U10 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 36 (commit eb821ba; its `create_corpus` protocol line is U9's and was not reviewed here) |
| Report | `docs/plans/reports/m1-p2-task-36.md` |
| Requirements | TIR-025, TIR-063 (mark clauses); STO-102, STO-103, STO-105, STO-107, STO-109; STO-151 (visible set); ING-251 (write step 1's reads, spec 04 section 5.3); spec 02 section 5 (Re-embed marks) and section 18 (`max_chunk_seq`); CH-054, CH-056, CH-057, CH-058; D-112 |
| Result | 0 blocker, 2 major, 2 minor |

The committed code was reviewed (`src/` and `tests/storage/` are unchanged between eb821ba and
HEAD). Probes ran on macOS with Python 3.13: two probe tests under `tests/_review_u10/` (both
passed on the committed code and each failed on the planted fault it targets), a scratch
worktree at HEAD for planted faults (run with `PYTHONDONTWRITEBYTECODE=1`, `__pycache__`
removed before each fault), and one in-memory SQLite probe of `marked`'s query plan. The probe
directory and the worktree were removed afterwards. The unit's tests also pass on Python 3.12
(`uv run --isolated --python 3.12 pytest tests/storage/test_reembed_marks.py
tests/storage/test_protocols.py tests/tiers`: 257 passed).

Planted faults run against the unit's 53 test items (`tests/storage/test_reembed_marks.py` and
`tests/storage/test_protocols.py::TestVectorIndexDefault`):

| # | Fault (one line in `src/retrellysrag/storage/embeddings.py`) | Result |
|---|---|---|
| M1 | `count_wanting_or_marked`'s chunk branch: `WHERE c.indexed = 1 AND` → `WHERE 1 AND` | **53 passed** (U10-F2) |
| M2 | `count_wanting_or_marked`'s artifact branch: `WHERE {_ARTIFACTS_SQL}` → `WHERE 1` | **53 passed** (U10-F2) |
| M3 | `held`'s `h.model_fingerprint = ?1` → `?1 IS NOT NULL` | 53 passed (not reachable, see "Readings judged") |
| M4 | marks branch `r.mark_seq <= ?4` → `< ?4` | 2 failed (contract brute force) |
| M5 | chunk branch's has-vector test ignores `orphaned_at` | 3 failed |
| M6 | `orphan`'s mark delete limited to ids with an `embeddings` row | 3 failed |
| M7 | `mark_reembed`'s `NOT EXISTS` ignores the space (`r.model_fingerprint = s.model_fingerprint` → `s.model_fingerprint IS NOT NULL`) | **53 passed** (U10-F1) |
| M8 | `marked` ignores the space | 3 failed |

## U10-F1: no test fails when `mark_reembed` skips a space because another space still holds the id's mark

| Field | Content |
|---|---|
| ID | U10-F1 |
| Severity | major (D-112: the per-space clause passes its tests with the clause broken) |
| Status | confirmed |
| Requirement | TIR-063 ("The mark is a `reembed_marks` row for each space of the corpus, whatever its `state`"); spec 02 section 5, Re-embed marks, Writer ("writes for each id and each space of the corpus ... one row"); STO-109; STO-124 (a `retired` space keeps its marks and receives new ones) |
| Where | `src/retrellysrag/storage/embeddings.py:424-428` (the `NOT EXISTS` subquery's `r.model_fingerprint = s.model_fingerprint`); tests `tests/storage/test_reembed_marks.py:230-273` and `tests/storage/contracts/vector_index_contract.py` (`test_contract_mark_once_per_id__STO_109__TIR_025`) |
| Scenario | The code is right today; the tests would not notice it broken. Every test marks ids in all spaces at once, so no state has an id marked in one space and not in another when `mark_reembed` runs. Under fault M7 (the subquery matches a mark of any space): from M3 a corpus has an `active` space `A` and a `retired` space `R`. A change marks chunk `c` in both. `A`'s `embed` job re-embeds `c`; `add` deletes the mark in `A` only, and `R` keeps its mark (STO-124). The chunk's index text changes again: `mark_reembed` finds `R`'s row, writes no mark in `A`, and returns 0. `A`'s vector of the old text then serves with no mark, no write step counts it, and no `embed` job ever replaces it: the stale vector TIR-063 rules out |
| Evidence | Probe `test_probe_remark_after_one_space_consumed`: plant a `retired` space, mark `a`, `add` a new vector for `a` in the active space, mark `a` again, assert the active space holds a mark for `a`. Passed on the committed code; failed under M7 (`assert [] == [a]` at the last line). M7 passed all 53 of the unit's items |
| Suggested fix | Add that sequence to `test_mark_written_once_per_space_in_callers_transaction__STO_109__TIR_025` (planted second space, consume the mark in one space, mark again, both spaces hold one row and the consumed space's row has a new `mark_seq`). |
| Exit test | The extended test fails under M7 and passes on the committed code |

## U10-F2: no test fails when write step 1's count treats an unindexed chunk or a non-valid artifact as wanting a vector

| Field | Content |
|---|---|
| ID | U10-F2 |
| Severity | major (D-112: two clauses of the count pass their tests with the clause broken) |
| Status | confirmed |
| Requirement | Spec 04 section 5.3, write step 1 and Bounded jobs ("the count of distinct index ids ... that want a vector or are marked in the space, on which its estimate rests"); STO-105 ("Chunks wanting a vector are those `indexed` with no non-orphan row"); STO-108 (indexable artifacts are `valid` ones of the indexed kinds); CH-057; ING-251 |
| Where | `src/retrellysrag/storage/embeddings.py:512-516` (`c.indexed = 1` and `{_ARTIFACTS_SQL}` in the union); fixtures of `tests/storage/test_reembed_marks.py:420-488` (all chunks indexed, both artifacts `valid`) and of `test_contract_wanting_or_marked_brute_force__ING_251` (`seed` gives indexed chunks only) |
| Scenario | The count is its own SQL, not a call of `wanting`, so `wanting`'s tests do not cover it. Under M1 (the `indexed` term dropped) every unindexed chunk without a vector inside the bound is counted: the chunks of a removed or superseded version until orphan collection deletes them, or a chunk unindexed under DAT-012. Under M2 (the artifact filter dropped) every `stale` or `tombstoned` artifact, and every artifact of a kind that is not indexed, is counted. Either inflates `bound.count`: the estimate grows, so a job that is `free` is classed `cpu-heavy` and asks consent for work that does not exist (TIR-061, D-092), and the job's allowance exceeds the work counted, so it can take work that arrived inside the bound after it was written, which CH-057 forbids. Both faults pass all 53 of the unit's items |
| Evidence | Probe `test_probe_count_leaves_out_unindexed_and_non_valid_artifacts`: one indexed chunk, one unindexed chunk, one `stale` artifact, no vectors; `wanting` is the indexed chunk only and `count_wanting_or_marked` over the whole bound must be 1. Passed on the committed code; failed under M1 and under M2 (`assert got == 1`) |
| Suggested fix | Add an unindexed chunk (`seed_version(..., indexed=False)`), a `stale` artifact and an artifact of a non-indexed kind to `test_wanting_or_marked_counted_once_within_bound__ING_251`, and an unindexed chunk to the contract's brute-force fixture (its oracle, `wanting`, already leaves them out). |
| Exit test | The extended tests fail under M1 and under M2 and pass on the committed code |

## U10-F3: paging `marked` by `after` scans every earlier mark of the space, so reading all marks is quadratic

| Field | Content |
|---|---|
| ID | U10-F3 |
| Severity | minor (no caller pages through many marks yet; P4's `embed` job is the first) |
| Status | confirmed |
| Requirement | Spec 02 section 5, Re-embed marks, Reads (`marked` pages "after the id `after`"); spec 04 section 5.3 step 1 (batches of 256 over the marked chunks) |
| Where | `src/retrellysrag/storage/embeddings.py:465-469` (`(?3 IS NULL OR chunk_seq > ?3)`) |
| Scenario | The `?3 IS NULL OR` form keeps SQLite from using `chunk_seq > ?3` as a range on the unique (`model_fingerprint`, `chunk_seq`) index: the plan is `SEARCH ... USING COVERING INDEX reembed_marks_space_chunk (model_fingerprint=?)`, and each page walks the index from the space's first mark, skipping `after`'s predecessors. A reprocess that changes every chunk's header (a new header template) marks every chunk; a reader that pages through those marks 256 at a time (P4's step 1 when earlier marks stay, for example ids left out by step 5's hash check, or a status listing) costs O(n²/256) row visits |
| Evidence | In-memory probe with the migration's table and indexes, SQLite 3.53.1, one space: a page after id N-300 took 3.9 ms at N = 200,000 against 0.07 ms for `chunk_seq > ?3` written as a range; paging through all marks with `limit` 256 took 1.47 s at 200,000 marks and 5.53 s at 400,000 (x3.8 for x2 marks: quadratic), so about 35 s at 1,000,000 |
| Suggested fix | Write the condition so the planner sees a range, for example `chunk_seq > COALESCE(?3, -1)` (index ids are positive), or choose one of two statements by whether `after` is `None`. |
| Exit test | `EXPLAIN QUERY PLAN` of `marked`'s statement with `after` given shows the range (`chunk_seq>?`) in its `SEARCH` line; the paging contract test still passes |

## U10-F4: no test shows that `delete_space` deletes the marks in the transaction that deletes the space row

| Field | Content |
|---|---|
| ID | U10-F4 |
| Severity | minor (the end state is tested; the fault's effect is an over-count, not a stale vector served) |
| Status | confirmed (exact reasoning) |
| Requirement | Spec 02 section 5, Re-embed marks, Deletion ("In the same transaction as the event: ... the deletion of its space (STO-107)"); STO-107 |
| Where | `src/retrellysrag/storage/vecfile.py:1560-1563` (correct: the mark delete sits in the final transaction with the space row); test `tests/storage/test_reembed_marks.py:350-364`, which reads the marks only after `delete_space` returns |
| Scenario | A fault that moves the `DELETE FROM reembed_marks` into its own transaction after the space row's (or into a step after `CACHE.forget`) passes `test_deleting_a_space_deletes_its_marks__STO_107` and planted fault G6's row of the report does not cover it. With that fault, a crash between the two transactions leaves marks for a fingerprint with no space row; a later `ensure_space` for the same model (the same fingerprint) inherits them, so `coverage.marked` and write step 1 count chunks marked in a space that never held their vectors |
| Evidence | Reading of the test: it asserts only `marks_of(env.store, FP2) == []` after the call returns; no step fails or interrupts the final transaction, so a separate later transaction gives the same end state |
| Suggested fix | Add a check that the marks and the space row leave together: make the final `vector.delete_space` transaction fail after its statements (a wrapper on `store.write` for that name that raises inside the body) and assert both the space row and its marks are still present. |
| Exit test | That test fails when the mark delete is moved to a separate transaction before or after the space row's, and passes on the committed code |

## Readings judged

| Reading (report, "Spec questions" and Deviations) | Judgement |
|---|---|
| A mark is counted when its `mark_seq` is within the bound, with no `chunk_seq` or `indexed` term | Sound. Spec 04 section 5.3, step 1 and write step 1, limit marks by `mark_seq` only, and step 1 says a marked chunk no longer indexed is not embedded and is unmarked by the job, which implies such a mark can be selected. It is not reachable through Task 36's code: marks are written only for `changed` indexed chunks (TIR-025) and unindexing deletes them (STO-103); `maintenance.py` and `ChunkRepo.delete_chunks` delete only unplaced chunks, which were unindexed (and their marks dropped) earlier |
| `skip` looks at all of an id's marks in the space regardless of the bound's `max_mark_seq`; an id with several entries is held out if any entry has no newer mark | Sound. The write step reads the bound, the count and `skip`'s test in one read transaction, so no mark above `max_mark_seq()` exists there. A refusal deletes the id's mark in that space in the transaction that reads the entry's `mark_seq`, and `mark_seq` only grows, so a mark at or below an entry's number cannot exist afterwards; "any entry" and "the latest entry" therefore agree in every reachable state. Fault M3 (the held test ignoring the space) also passes, but it is not reachable either: a newer mark is written to every space at once, and the only way the space's copy leaves without a new entry is a valid `add` or an unmark, after which the id is neither wanting nor marked there |
| `coverage.marked` counts every mark of the space, an artifact id included | Sound. Marks are keyed by index id and only chunks are passed in `changed` (TIR-025), so no artifact is marked in practice |
| `max_mark_seq` reads `sqlite_sequence` | Sound, and the same as the `embeddings` precedent in `vecfile.py`. With no mark ever written there is no row and the method returns 0 (contract test). `sqlite_sequence` exists in every corpus database from `0001_base.sql` (`chunks` is `AUTOINCREMENT`), and `0002_m1.sql` creates `reembed_marks` before any write, so a database created before the table is migrated first. A rolled-back insert rolls the sequence back with it; a deleted mark does not lower it (fault G16). A copy that rebuilt the table from rows would lower it to the highest present, but no `embed` job's bound survives a restore or import (spec 04 section 5.3: they write none) |
| `vecfile.delete_space` deletes the marks in its last transaction | Sound and required by the "same transaction" rule. A crash before the last transaction leaves the space row with its marks and some `embeddings` rows deleted; a repeat finishes. Marks written to the space between the batch transactions (it is `retired`, and still receives marks) are deleted with it; after it no space row exists, so `mark_reembed` writes none. Only the test is missing (U10-F4) |

## Checked and found sound

- One row per id and space; the first `mark_seq` and `marked_at` kept (the test patches the clock and checks both); `INSERT ... SELECT ... WHERE NOT EXISTS`, no upsert or `REPLACE` (source scan over `storage/*.py` with planted forms and its known limits); ids repeated in one call give one row; nothing written with no space; no filter on the space's `state`. Writes are serialized by SQLite's write lock, so the `NOT EXISTS` and the unique index cannot race.
- Deletion: valid and refused `add` (the mark goes before the refused row is orphaned), `copy_vector` (the source row's space), `unmark` (named ids, that space only), `orphan` with `drop_marks` (every space, with or without an `embeddings` row), and none with `drop_marks=False`; each in the caller's transaction (asserted inside it for `add`, `copy_vector` and `orphan`). `tiers/indexing.py`, the one `orphan` caller, keeps the default.
- Outside the visible set: `reembed_marks` is not in `VISIBLE_TABLES`; a write of marks alone, and an `unmark` alone, commit with no epoch raise and no rollback.
- `count_wanting_or_marked`: each id once (`UNION`), the three limits (faults G10 to G12 and M4 fail), the marks of the space only, `skip` passed as JSON through `json_each` (no variable limit; index ids below 2^63 survive `->>`), and no read of `vector` (authorizer probe, with a non-vacuous read of `embeddings`). `ChunkRepo.max_chunk_seq` is `MAX(chunk_seq)` of all chunks, 0 when empty, as spec 02 section 18 states.
- `marked`, `count_marked` and `max_mark_seq` read no `embeddings`; paging, limits, id order and the space filter are each caught by a planted fault (M8 and the report's G15 to G17c).
- Protocol and interfaces: the six methods, `drop_marks`, `Coverage.marked` and `max_chunk_seq` match the plan's "Interfaces" exactly; the protocol method set in `test_protocols.py` was extended without dropping a clause.
- Test cost: no test above 0.3 s, no process, no sleep, the clock patched through `monkeypatch` and its restoration asserted, all state under `tmp_path`.
- The report's planted-fault table and its changed-test record name tests that exist (11 in `test_reembed_marks.py`, 7 contract obligations); the faults I re-ran (M4 to M6, M8, close to the report's G9 to G19) fail as it says.
- No living document was changed by the commit.

## Audit

| Finding | Outcome |
|---|---|
| U10-F1 | Fixed now by FB-U10: `test_mark_again_after_one_space_used_its_mark__STO_109__TIR_063` fails on M7 |
| U10-F2 | Fixed now by FB-U10: `test_count_leaves_out_unindexed_chunks_and_unindexable_artifacts__ING_251` fails on M1, M2, M2a and M2b. The contract's brute-force fixture keeps indexed chunks only, because the protocol cannot create an unindexed chunk; the SQLite test meets the exit test |
| U10-F3 | Fixed now by FB-U10: `chunk_seq > COALESCE(?3, -1)`; `test_marked_after_searches_an_index_range__STO_109` reads the query plan and fails on the old clause |
| U10-F4 | Fixed now by FB-U10: `test_space_row_and_marks_leave_in_one_transaction__STO_107` fails when the mark deletion moves to its own transaction, before or after the space row |

The coordinator read the one-line SQL change as the short re-review: index ids are never negative, so `COALESCE(?3, -1)` keeps the meaning of `?3 IS NULL`. U10 is closed.
