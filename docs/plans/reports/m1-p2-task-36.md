# M1 P2 Task 36: re-embed marks in `VectorIndex`

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 36 (Interfaces: `storage/embeddings.py`,
`protocols.py`, `storage/chunks.py`). Review unit U10. Wave 3, run beside Tasks 7, 12 and 13 in
one tree; the full suite was run once at the end (below), since it was green with their files
present.

## Handed-over items

None. The kickoff's "Deferred findings" table hands nothing to Task 36, and the dispatch named
none.

## Files

Created: `tests/storage/test_reembed_marks.py`.

Changed:

| File | Change |
|---|---|
| `src/retrellysrag/storage/embeddings.py` | `mark_reembed`, `marked`, `count_marked`, `max_mark_seq`, `count_wanting_or_marked`, `unmark`, `_unmark_one`; `add` and `copy_vector` delete the id's mark in their space; `orphan` gains `drop_marks` (default true); `coverage` fills `marked`; module docstring |
| `src/retrellysrag/storage/protocols.py` | The `VectorIndex` and `Coverage` region only: `Coverage.marked`; the six methods; `orphan`'s `drop_marks`; `delete_space`'s docstring; `Collection` import |
| `src/retrellysrag/storage/chunks.py` | `ChunkRepo.max_chunk_seq()` |
| `src/retrellysrag/storage/vecfile.py` | Not in the dispatch's list (Deviation 1): `delete_space`'s last transaction deletes the space's marks with its row; docstring |
| `tests/storage/contracts/vector_index_contract.py` | `VectorIndexMarkContract` (seven obligations), mixed into `VectorIndexContract`; module docstring |
| `tests/storage/test_protocols.py` | Not in the dispatch's list (Deviation 2): `VECTOR_INDEX_M1_METHODS` gains the six method names |

No schema change: Task 10's `reembed_marks` table and its two indexes are used as they are.
`tiers/indexing.py` is unchanged; its one `orphan` call keeps the default `drop_marks=True`.

## Requirements covered by passing tests

| Requirement (clause) | Tests |
|---|---|
| TIR-025, STO-109: a mark per id and space, any `state`, in the caller's transaction; once per id with its first `mark_seq` and `marked_at`; nothing with no space; `INSERT ... SELECT ... WHERE NOT EXISTS`, no upsert or `REPLACE` | `test_reembed_marks.py::test_mark_written_once_per_space_in_callers_transaction__STO_109__TIR_025`, `test_mark_statement_is_insert_where_not_exists__STO_109`, `test_mark_statement_scan_limits__STO_109`; contract `test_contract_mark_once_per_id__STO_109__TIR_025` |
| STO-109: `add` deletes the mark in its space, valid or refused; a refused vector orphans the row; another space's mark stays | `test_add_deletes_mark_valid_or_refused__STO_109`; contract `test_contract_add_deletes_mark_valid_or_refused__STO_109` |
| STO-102: `copy_vector` deletes the mark | `test_copy_vector_deletes_mark__STO_102`; contract `test_contract_copy_vector_deletes_mark__STO_102` |
| STO-103: unindexing deletes the marks in every space; the dense-off orphan (`drop_marks=False`) keeps them and `coverage.marked` counts them | `test_unindexing_deletes_marks_in_every_space__STO_103`; contract `test_contract_unindexing_deletes_marks__STO_103` |
| STO-107: deleting a space deletes its marks; the other space's stay | `test_deleting_a_space_deletes_its_marks__STO_107` |
| STO-109 (section 5 reads): `marked` in id order, paged by `after`, limited by `max_mark_seq`; `count_marked` agrees; `max_mark_seq` 0, growing, unchanged by a second mark and by deletions; `unmark` only the named ids of that space; no read of `embeddings` | `test_marked_and_count_read_marks_only__STO_109`; contract `test_contract_marked_and_count__STO_109` |
| STO-105: `coverage.marked` equals `count_marked` (2, then 1 after a valid `add`); another space's mark not counted | `test_coverage_counts_marked__STO_105`; contract `test_contract_coverage_counts_marked__STO_105` |
| ING-251 (write step 1's reads, spec 04 section 5.3): `count_wanting_or_marked` counts an id once, holds each limit, `skip` held out only without a newer mark, agrees with a brute-force count, reads no `vector`; `ChunkRepo.max_chunk_seq` | `test_wanting_or_marked_counted_once_within_bound__ING_251`, `test_max_chunk_seq_is_highest_or_zero__ING_251`; contract `test_contract_wanting_or_marked_brute_force__ING_251` |

The contract obligations run for both `db_dtype` parameters (`float16`, `float32`) through
`tests/storage/test_protocols.py::TestVectorIndexDefault`: 7 obligations, 14 items. With the 11
tests of `test_reembed_marks.py`, Task 36 adds 25 test items.

## Red run (step 1)

The tests were written first and run before any code (`uv run pytest -n 0 -p no:randomly
tests/storage/test_reembed_marks.py "tests/storage/test_protocols.py::TestVectorIndexDefault"
tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320`):

```
>       assert len(mark_sql) == 1 and "WHERE NOT EXISTS" in mark_sql[0]
E       assert (0 == 1)
E           AttributeError: 'SqliteVectorIndex' object has no attribute 'mark_reembed'
E           AttributeError: 'ChunkRepo' object has no attribute 'max_chunk_seq'
E           AttributeError: 'Coverage' object has no attribute 'marked'
>       assert vector == VECTOR_INDEX_M1_METHODS
E       AssertionError: assert {'add', 'copy..._vector', ...} == frozenset({'a..._space', ...})
FAILED tests/storage/test_reembed_marks.py::test_mark_statement_is_insert_where_not_exists__STO_109
FAILED tests/storage/test_reembed_marks.py::test_mark_written_once_per_space_in_callers_transaction__STO_109__TIR_025
FAILED tests/storage/test_reembed_marks.py::test_add_deletes_mark_valid_or_refused__STO_109
FAILED tests/storage/test_reembed_marks.py::test_copy_vector_deletes_mark__STO_102
FAILED tests/storage/test_reembed_marks.py::test_unindexing_deletes_marks_in_every_space__STO_103
FAILED tests/storage/test_reembed_marks.py::test_deleting_a_space_deletes_its_marks__STO_107
FAILED tests/storage/test_reembed_marks.py::test_marked_and_count_read_marks_only__STO_109
FAILED tests/storage/test_reembed_marks.py::test_coverage_counts_marked__STO_105
FAILED tests/storage/test_reembed_marks.py::test_wanting_or_marked_counted_once_within_bound__ING_251
FAILED tests/storage/test_reembed_marks.py::test_max_chunk_seq_is_highest_or_zero__ING_251
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_mark_once_per_id__STO_109__TIR_025[float16]
FAILED tests/storage/test_protocols.py::TestVectorIndexDefault::test_contract_mark_once_per_id__STO_109__TIR_025[float32]
FAILED ...::test_contract_add_deletes_mark_valid_or_refused__STO_109[float16], [float32]
FAILED ...::test_contract_copy_vector_deletes_mark__STO_102[float16], [float32]
FAILED ...::test_contract_unindexing_deletes_marks__STO_103[float16], [float32]
FAILED ...::test_contract_marked_and_count__STO_109[float16], [float32]
FAILED ...::test_contract_coverage_counts_marked__STO_105[float16], [float32]
FAILED ...::test_contract_wanting_or_marked_brute_force__ING_251[float16], [float32]
FAILED tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320
25 failed, 29 passed in 3.87s
```

Most of that red run is new API (`AttributeError`), which shows the API is new, not that the
behaviour was missing. The behaviour is shown red by the planted faults below: each guard
removed alone, with the methods present, fails its tests on an assertion about marks.

## Guards and branches, tests and mutants

Each fault is a one-line change to `src/` (G7b is two lines: the upsert form needs both),
applied to the finished code in a scratch worktree at `HEAD` with this task's changed and new
files copied in, and run with `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q <tests>`. Every row
failed every test it lists (each contract test counted for both parameters). The worktree was
removed afterwards.

| # | Guard (named failure) | Planted fault | Tests that fail | Result |
|---|---|---|---|---|
| G1 | `add` deletes the mark (a vector replaced, its mark left, re-embedded again) | `self._unmark_one(...)` in `add` → `pass` | `test_add_deletes_mark_valid_or_refused__STO_109`, `test_coverage_counts_marked__STO_105`, contract add and coverage (×2 each) | 6 failed |
| G2 | `add` deletes it for a refused vector too (STO-109) | unmark only when `_normalized(...) is not None` | `test_add_deletes_mark_valid_or_refused__STO_109`, contract add (×2) | 3 failed |
| G3 | `copy_vector` deletes the mark (STO-102) | the `_unmark_one` line in `copy_vector` → `pass` | `test_copy_vector_deletes_mark__STO_102`, contract copy (×2) | 3 failed |
| G4 | unindexing deletes the marks (STO-103) | `if drop_marks:` → `if False:` | `test_unindexing_deletes_marks_in_every_space__STO_103`, contract unindexing (×2) | 3 failed |
| G5 | `drop_marks=False` keeps them (TIR-025's dense-off orphan) | `if drop_marks:` → `if True:` | the same three, and contract brute force (×2) | 5 failed |
| G5b | unindexing deletes them in every space | the `orphan` delete limited to the first space | `test_unindexing_deletes_marks_in_every_space__STO_103` | 1 failed |
| G6 | `delete_space` deletes the space's marks (STO-107) | the `DELETE FROM reembed_marks` line in `vecfile.delete_space` → `pass` | `test_deleting_a_space_deletes_its_marks__STO_107` | 1 failed |
| G7a | `WHERE NOT EXISTS` keeps one row per id and space | `WHERE NOT EXISTS` → `WHERE 1 OR NOT EXISTS` | `test_mark_written_once_per_space_in_callers_transaction__STO_109__TIR_025` (`IntegrityError` on the unique index), contract mark (×2) | 3 failed |
| G7b | no upsert: the first `mark_seq` and `marked_at` are kept | `INSERT` → `INSERT OR REPLACE` with `WHERE 1 OR NOT EXISTS` | the mark test (`assert 6 == 0`: rows replaced), contract mark (×2), `test_mark_statement_is_insert_where_not_exists__STO_109` | 4 failed |
| G8 | no filter on the space's `state` | `... AS s WHERE s.state = 'active' AND NOT EXISTS` | the mark test (`assert 2 == 4`) | 1 failed |
| G9 | `skip` holds an id out only without a newer mark (CH-058) | `AND h.mark_seq > s.m` → `AND 1` | `test_wanting_or_marked_counted_once_within_bound__ING_251`, contract brute force (×2) | 3 failed |
| G9b | `skip` holds ids out at all | the final count ignores `held` | the same three | 3 failed |
| G10 | the `chunk_seq` limit | `c.chunk_seq <= ?2` → `(c.chunk_seq <= ?2 OR 1)` | the same three | 3 failed |
| G11 | the `artifact_seq` limit | `a.artifact_seq <= ?3` → `(... OR 1)` | `test_wanting_or_marked_counted_once_within_bound__ING_251` | 1 failed |
| G12 | the `mark_seq` limit | `r.mark_seq <= ?4` → `(... OR 1)` | that test, contract brute force (×2) | 3 failed |
| G12b | marks of the space only | `r.model_fingerprint = ?1` → `?1 IS NOT NULL` | that test | 1 failed |
| G13 | an id wanting and marked counts once | `UNION` → `UNION ALL` before the marks | that test, contract brute force (×2) | 3 failed |
| G14 | the count reads no `vector` | the chunk's vector test written as a plain `embeddings` read naming `vector` | that test (`('embeddings', 'vector') not in reads`) | 1 failed |
| G15 | `marked` reads no `embeddings` | `marked` gains `AND NOT EXISTS (SELECT 1 FROM embeddings ...)` | `test_marked_and_count_read_marks_only__STO_109` (the statement trace) | 1 failed |
| G16 | `max_mark_seq` is the highest ever given, not the highest present | read `MAX(mark_seq)` of the table | contract marked and count (×2) | 2 failed |
| G17a | `marked`'s `max_mark_seq` limit | `(?2 IS NULL OR mark_seq <= ?2)` → `(?2 IS NULL OR 1)` | contract marked and count, contract mark (×2 each) | 4 failed |
| G17b | `marked` pages by `after` | `(?3 IS NULL OR chunk_seq > ?3)` → `(?3 IS NULL OR 1)` | contract marked and count (×2), `test_marked_and_count_read_marks_only__STO_109` | 3 failed |
| G17c | `count_marked`'s limit | `(?2 IS NULL OR mark_seq <= ?2)` → `(?2 IS NULL OR 1)` | contract marked and count (×2) | 2 failed |
| G18 | `unmark` deletes in its space only | `model_fingerprint = ?` → `? IS NOT NULL` in `unmark` | `test_marked_and_count_read_marks_only__STO_109` | 1 failed |
| G19 | `add` and `copy_vector` delete the mark in their space only | the same change in `_unmark_one` | `test_add_deletes_mark_valid_or_refused__STO_109`, `test_copy_vector_deletes_mark__STO_102` | 2 failed |
| G20 | `coverage.marked` counts the space's marks only | `marked=` counts every row of `reembed_marks` | `test_coverage_counts_marked__STO_105` | 1 failed |
| G21 | `max_chunk_seq` is the highest | `MAX` → `MIN` | `test_max_chunk_seq_is_highest_or_zero__ING_251` | 1 failed |
| S1 | the source scan finds an upsert or REPLACE on `reembed_marks` | planted files (`INSERT OR REPLACE`, `INSERT OR IGNORE` split over two literals, an f-string `ON CONFLICT`, a triple-quoted `REPLACE INTO`, `UPDATE OR REPLACE`), a non-first string in a function body; and clean files (another table, docstrings) | `test_mark_statement_is_insert_where_not_exists__STO_109` | each planted file found once, each clean file not |
| S2 | the scan's known limits, each shown passing it: a statement joined at run time from two names, a table name built with `%` | planted files | `test_mark_statement_scan_limits__STO_109` | both pass the scan, as its docstring states |

A first run of these faults reported G19 passing and G12 passing the contract. That was stale
bytecode, not a weak test: G18 and G19 (and G11 and G12) make edits of equal length in the same
file, written within one second, so Python reused the previous fault's `.pyc`. Reproduced by
hand (G19 failed both tests), then the whole table was run again with
`PYTHONDONTWRITEBYTECODE=1` after deleting the worktree's `__pycache__` directories; the table
above is that second run. The same first run showed the contract's paging loop running until
memory grew under G17b (240 s); the loop is now bounded by the number of marks, and G17b fails in
0.34 s.

### Error classes at the boundaries this task adds

None. No method of this task catches an exception: each runs in its caller's transaction, and a
`sqlite3` error (an `IntegrityError` from the unique index under a fault, a busy or damaged
database) propagates and rolls the caller's transaction back, as P1's `VectorIndex` methods do.
The classes are the caller's (Task 27's document commit, Task 30's write step, P4's embed job).

## Changed existing tests: planted faults

| Test | Change | Fault | Command | Result |
|---|---|---|---|---|
| `tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320` | `VECTOR_INDEX_M1_METHODS` gains six names; no clause removed | `unmark` removed from the `VectorIndex` protocol | scratch worktree at `HEAD` with this task's files, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -n 0 tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320` | failed: `Extra items in the right set: 'unmark'` |

`tests/storage/contracts/vector_index_contract.py` gained a mix-in class and a docstring line; no
existing obligation changed. `tests/storage/test_protocols.py::TestVectorIndexDefault` binds the
new obligations without change.

## Commands run (Python 3.13.18)

| Command | Result |
|---|---|
| `uv run pytest -n 0 -p no:randomly tests/storage/test_reembed_marks.py "tests/storage/test_protocols.py::TestVectorIndexDefault" tests/storage/test_protocols.py::test_index_protocols_exported_and_runtime_checkable__STO_320` before the code | 25 failed, 29 passed (the red run) |
| the same files after the code (`tests/storage/test_reembed_marks.py tests/storage/test_protocols.py`) | 241 passed, then 1 failed (the scan saw the module docstring; fixed by skipping docstrings), then all passed |
| `uv run pytest --suite storage-core -q` | 864 passed, 1 error: collecting `tests/ingest/test_roots.py` (Task 12's file, in flight beside this task, imported `retrellysrag.ingest.roots` before it existed); not this task's |
| `uv run pytest tests/tiers -q` (the one caller of `orphan`) | 15 passed |
| `uv run pytest -n 0 tests/storage/test_reembed_marks.py "tests/storage/test_protocols.py::TestVectorIndexDefault" --durations=8` | 53 passed; no call phase among the eight slowest (all are setups, at most 0.25 s), so no marker is needed |
| `uv run ruff check` on the seven changed files | All checks passed (after `--fix` sorted one import and two long lines were split) |
| `uv run ruff format --check` on the seven changed files | 7 files already formatted (after `ruff format` on the two test files) |
| `uv run pytest -q` (full, parallel) | 2821 passed in 78.29 s, exit 0 (with Tasks 7, 12 and 13's files in the tree) |
| `uv run pytest --serial -q` | 9 passed, 2824 deselected, exit 0 |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | 167 passed, exit 0 |

## Deviations and assumptions

1. **`storage/vecfile.py` changed (two lines and a docstring).** The task says `delete_space`
   deletes marks, and spec 02 section 5 ("Deletion: in the same transaction as the event: ...
   the deletion of its space (STO-107)"), but `SqliteVectorIndex.delete_space` delegates to
   `vecfile.delete_space`, whose last transaction deletes the space row. The marks are deleted
   in that transaction, so they leave with the space. Deleting them in `embeddings.py` would
   need a transaction of its own, before or after, which the spec's "same transaction" rules
   out. No other wave-3 task owns `vecfile.py` (plan, "Execution order and waves").
2. **`tests/storage/test_protocols.py` changed (the method set).**
   `test_index_protocols_exported_and_runtime_checkable__STO_320` asserts the exact set of
   `VectorIndex` methods; adding the six methods the plan's Interfaces name requires adding
   them there, or the test fails.
3. **`mark_reembed`'s statement.** One `INSERT INTO reembed_marks (...) SELECT
   s.model_fingerprint, ?1, ?2 FROM embedding_spaces AS s WHERE NOT EXISTS (SELECT 1 FROM
   reembed_marks AS r WHERE r.model_fingerprint = s.model_fingerprint AND r.chunk_seq = ?1)`
   per id, covering every space at once, rather than one statement per id and space. It is the
   spec's form ("`INSERT INTO reembed_marks (model_fingerprint, chunk_seq, marked_at) SELECT
   ... WHERE NOT EXISTS (SELECT 1 FROM reembed_marks WHERE model_fingerprint = ? AND chunk_seq
   = ?)`") with the space taken from the `SELECT`. The return value is the rows added, over all
   spaces (two spaces and two new ids give 4).
4. **The contract covers one space.** The plan says the contract runs each obligation for
   every backend. M1's protocol cannot make a second space (`ensure_space` refuses one while a
   space is `active`; `build_beside` is M3), so the obligations about several spaces (a mark per
   space whatever its `state`, another space's mark kept by `add`, `copy_vector` and `unmark`,
   unindexing in every space, `delete_space`) and the SQLite-only checks (first `marked_at`,
   the statement form, the statement trace and the read authorizer) are in
   `test_reembed_marks.py` on a planted space row. The contract's docstring says so. When M3
   adds `build_beside`, those can move into the contract.
5. **`max_mark_seq` reads `sqlite_sequence`.** "returns the highest `mark_seq` ever given"
   (spec 02 section 5, Reads): the `AUTOINCREMENT` sequence, so a deleted mark does not lower
   it (G16 shows the difference).
6. **`orphan(drop_marks=True)` deletes by `chunk_seq` across every space, whether or not the id
   had an `embeddings` row.** STO-103: "a chunk that stops being `indexed` also loses its
   re-embed marks in that transaction". The marks are deleted before the rows are orphaned; the
   return value still counts `embeddings` rows only, as before.
7. **`count_wanting_or_marked` takes `skip` as JSON through `json_each`**, so a long `skip`
   list never meets SQLite's variable limit; the query uses numbered parameters as
   `storage/artifacts.py` does.

## Spec questions

Readings chosen in the spec's spirit; no spec was edited.

1. **Are marked ids also limited by `chunk_seq` and by being indexed?** Spec 04 section 5.3,
   step 1: "those wanting a vector whose `chunk_seq` ... is at most the bound's, and the chunks
   marked in that space with a `mark_seq` at most the bound's"; the write step counts "the
   distinct index ids within them ... that want a vector or are marked in the space". Read: a
   mark is limited by `mark_seq` only, and counted whether or not its chunk is still indexed
   (unindexing deletes marks, so a marked, unindexed id is not expected; step 1 says the embed
   job unmarks one it finds). The marks branch of the union has no `chunk_seq` or `indexed`
   term.
2. **`skip` and the bound's `max_mark_seq`.** "an id is held out by `skip` while it has an entry
   there and no mark in the space above that entry's `mark_seq`" (5.3, Bounded jobs). Read: the
   held-out test looks at every mark of the id in the space, whatever the bound's
   `max_mark_seq`. In the write step all limits are read in one transaction, so the two cannot
   differ there. An id with several entries is held out when any entry has no mark above it.
3. **`coverage.marked` counts every mark of the space**, an artifact's index id included, since
   spec 02 section 5's marks are keyed by index id and STO-105 says "chunks marked for
   re-embedding (`count_marked`)".

## CH rows proposed

None: no plan, spec or kickoff text changed.

## Not completed

Nothing in the task is left. Every test name in this report was checked against the tree
(11 tests in `test_reembed_marks.py`, 7 new contract obligations).

## FB-U10

Fix batch for the four findings of `docs/plans/reviews/m1-p2-u10-reembed-marks.md`. Files
changed: `src/retrellysrag/storage/embeddings.py` (U10-F3 only), `tests/storage/test_reembed_marks.py`
(four new tests, one parametrized in two cases). `vecfile.py` and the contract file are
unchanged (see Deviations).

### What changed

| Finding | Change | Test |
|---|---|---|
| U10-F1 | none in `src/`; the per-space `NOT EXISTS` was right | `test_mark_again_after_one_space_used_its_mark__STO_109__TIR_063`: a retired space keeps an id's mark while the active space's mark is used up by `add`; the next `mark_reembed` returns 1, the active space holds a mark with a higher `mark_seq`, the other row is unchanged |
| U10-F2 | none in `src/` | `test_count_leaves_out_unindexed_chunks_and_unindexable_artifacts__ING_251`: an indexed chunk, an unindexed chunk, a valid indexed-kind artifact, a `stale` one, a `tombstoned` one and a valid `entity` one; none has a vector; the count over the whole bound equals `wanting` (3 ids) |
| U10-F3 | `marked`: `(?3 IS NULL OR chunk_seq > ?3)` became `chunk_seq > COALESCE(?3, -1)` (index ids are positive; the docstring says why) | `test_marked_after_searches_an_index_range__STO_109`: records the statement `marked` sends (a recording stand-in for the read transaction), runs `EXPLAIN QUERY PLAN` on it with its parameters and requires a `SEARCH ... reembed_marks_space_chunk` line with `chunk_seq>?`. No timing |
| U10-F4 | none in `src/` | `test_space_row_and_marks_leave_in_one_transaction__STO_107[space_row_gone|marks_gone]`: `store.write` is wrapped so a `vector.delete_space` transaction raises after its body once the space row (or once the marks) is gone; `delete_space` must raise and both the space row and the marks must still be present |

### Red runs (before the fix or on the planted fault)

Scratch worktree at HEAD with the new test file copied in, `PYTHONDONTWRITEBYTECODE=1`
`PYTHONPATH=<dir>/src:<dir>`, `-p no:randomly -n 0 -k <test>`, `__pycache__` removed before each
run; the worktree was removed afterwards.

| Finding | Fault (one line of `src/`, or the old SQL) | Result |
|---|---|---|
| U10-F3 | the old SQL itself (HEAD) | red: `AssertionError: ['SEARCH reembed_marks USING COVERING INDEX reembed_marks_space_chunk (model_fingerprint=?)']`; 1 failed, 4 passed; green after the fix (4 passed); the old clause put back on the fixed tree fails the same way |
| U10-F1 | M7: `embeddings.py` `r.model_fingerprint = s.model_fingerprint` to `s.model_fingerprint IS NOT NULL` | `assert 0 == 1` on `mark_reembed(txn, [a])`; 1 failed |
| U10-F2 | M1: `count_wanting_or_marked` `WHERE c.indexed = 1 AND c.chunk_seq <= ?2` to `WHERE c.chunk_seq <= ?2` | `assert 4 == 3`; 1 failed |
| U10-F2 | M2: the count's artifact branch `WHERE {_ARTIFACTS_SQL}` to `WHERE 1` | `assert 6 == 3`; 1 failed |
| U10-F2 | M2a: same line to `WHERE a.status = 'valid'` (kind filter dropped) | `assert 4 == 3`; 1 failed |
| U10-F2 | M2b: same line to `WHERE a.kind IN ({_KINDS_SQL})` (status filter dropped) | `assert 5 == 3`; 1 failed |
| U10-F4 | `vecfile.delete_space`: a transaction of its own that deletes the marks, before the transaction that deletes the space row | `[space_row_gone]` fails (`[(1,)] != [] and [] == [1, 2]`: the space row is back, the marks are gone); `[marks_gone]` passes |
| U10-F4 | the marks delete in a transaction of its own after the space row's | `[marks_gone]` fails (`assert ([] != [])`: the space row is gone, the marks remain); `[space_row_gone]` passes |

On the committed `vecfile.py` and the committed SQL of the other three, the new tests pass
(F4: 2 passed).

### Guard or branch table

| Guard | Test | Fails on |
|---|---|---|
| `marked`'s range term (U10-F3) | `test_marked_after_searches_an_index_range__STO_109` | the `?3 IS NULL OR` form |
| `mark_reembed`'s per-space `NOT EXISTS` | `test_mark_again_after_one_space_used_its_mark__STO_109__TIR_063` | M7 |
| count's `c.indexed = 1`; artifact status and kind filters | `test_count_leaves_out_unindexed_chunks_and_unindexable_artifacts__ING_251` | M1, M2, M2a, M2b |
| `delete_space`'s marks in the space row's transaction | `test_space_row_and_marks_leave_in_one_transaction__STO_107` | marks delete before or after, in a transaction of its own |

Error classes: no new catching boundary; the F4 test raises its own exception out of the
`delete_space` transaction and requires it to propagate with a full rollback.

### Other callers and paths

`marked` is called by the contract's `_marked` (after `None`, limit large) and by
`test_marked_and_count_read_marks_only__STO_109` (after given); both pass. The change does not
move the failure to another case: `after=None` becomes `chunk_seq > -1`, true for every id.
`count_marked` has no `after` term.

### Deviations and assumptions

1. **Contract fixture not extended (U10-F2's suggestion to add an unindexed chunk to
   `test_contract_wanting_or_marked_brute_force__ING_251`).** The contract's `seed` fixture
   belongs to `tests/storage/test_protocols.py`, outside this batch's files, and the protocol
   has no way to make an unindexed chunk. The exit test of U10-F2 (fails under M1 and M2) is
   met by the SQLite test above, which uses `wanting` as its oracle. Moving the case into the
   contract needs a `seed(n, indexed=True)` parameter there; not done.
2. **F1 is a new test, not an extension of the existing mark-once test**: the existing test
   keeps its one scenario and a separate test names the clause it holds.
3. **F4's failure injection** wraps `store.write` on the instance through `monkeypatch.context`
   and asserts after the block that the original is back. It fails after the body so the real
   commit never runs; the wrapper reads the space row or the marks inside the same transaction.

### Runs (Python 3.13.18, macOS)

| Command | Result |
|---|---|
| `uv run pytest --suite storage-core` | 869 passed |
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 322 files already formatted |
| `uv run pytest` (full, parallel) | 2826 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed |
| `uv run pytest --serial` | not run (this batch adds no `serial` test; the coordinator runs it) |
| `mypy` | not installed in the uv environment; not run |

CH rows proposed: none (no plan, spec or kickoff text changed).
