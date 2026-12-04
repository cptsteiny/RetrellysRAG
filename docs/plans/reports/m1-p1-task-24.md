# M1 P1 Task 24: disk usage and counts

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 24. Requirements: STO-301, STO-302
(STO-105 for the coverage fields).

## What was built

`src/retrellysrag/storage/usage.py`:

* `disk_usage(store, corpus_dir) -> DiskUsage` (STO-301) and `corpus_counts(store, *, vectors=None)
  -> CorpusCounts` (STO-302), with the record types of the plan's interface
  (`VectorFileUsage`, `OriginalsUsage`, `Reclaimable`, `DiskUsage`, `CorpusCounts`).
* `CATEGORY_TABLES`, the one table-to-category constant, plus `table_category(name)` and
  `unnamed_tables(names)` (the check the test uses). FTS5 shadow tables follow their index by
  name prefix (`chunk_fts_*`, `chunk_trgm_*`, which also covers the rebuild tables `chunk_fts_new_*`).
  `other` is named explicitly too, so a table nobody placed is found by `unnamed_tables`.
* With `dbstat`: `sum(pgsize)` by `name`, each page owner mapped to its table through
  `sqlite_master`. Without it (`_has_dbstat(txn)` false): each plain table's weight is
  `count(*)` times the average row size of up to 100 sampled rows (sum of `length()` of its columns
  plus 8), scaled to `(page_count - freelist_count) * page_size`; `estimated` is true.
* Database figures are read in one read transaction (`store.read()`); file sizes after it. A
  missing directory, or a file that vanishes while walking (`_stat_size`), counts 0.
* `corpus_counts` reads sources, versions by status (all four statuses always present), chunks,
  indexed chunks and `coverage(txn, fp)` for every embedding space in one read transaction.

## Tests (`tests/storage/test_usage.py`, 13 tests)

| Requirement | Tests |
|---|---|
| STO-301 | `test_disk_usage_categories__STO_301`, `test_dbstat_probe_records_this_systems_branch__STO_301`, `test_retired_space_bytes_are_reclaimable__STO_301`, `test_disk_usage_without_dbstat_is_estimated__STO_301`, `test_estimate_shares_follow_row_sizes__STO_301`, `test_every_table_has_a_category__STO_301`, `test_a_table_the_map_does_not_name_is_found__STO_301`, `test_missing_directories_and_vanished_files_count_zero__STO_301`, `test_unreadable_vector_file_still_has_its_size__STO_301` |
| STO-302 | `test_corpus_counts_empty_and_seeded__STO_302`, `test_corpus_counts_in_one_snapshot__STO_302` (writer thread, 200 commits, 200+ calls), `test_corpus_counts_ignore_a_commit_made_mid_read__STO_302` (deterministic), `test_corpus_counts_coverage_fields_per_fingerprint__STO_302__STO_105` |

`test_dbstat_probe_records_this_systems_branch__STO_301` is marked `probe`, so CI's
"Platform probes (output shown)" step (`pytest -m probe -s -q`) prints
`probe dbstat present: <bool> (sqlite <version>)` for each system (Review Focus 2). On this Mac:
`probe dbstat present: True (sqlite 3.53.1)`.

No file-size assertion depends on the filesystem: sizes compared are `st_size` of files the test
wrote itself, or of files read back through `stat` in the same test.

## Red run (step 1)

Before `usage.py` existed:

```
ERROR collecting tests/storage/test_usage.py
tests/storage/test_usage.py:25: in <module>
    from retrellysrag.storage import usage, vecfile
E   ImportError: cannot import name 'usage' from 'retrellysrag.storage'
1 error in 0.09s
```

First green run exposed one wrong expectation of mine in the test (the seeded corpus also holds the
version seeded with the chunks and `sv_table`, so `never_stored_versions` is 3, not 1:
`assert (1, 3) == (1, 1)`); the test was corrected, not the code.

Mutation check of the snapshot requirement: with `corpus_counts` changed to read coverage in a
second `store.read()`, `test_corpus_counts_ignore_a_commit_made_mid_read__STO_302` fails
(`assert 1 == 2`, `indexed_chunks` against `coverage.indexed`); the original code was restored and the
tests pass. The threaded test (`..._in_one_snapshot__STO_302`) passes under that mutation: it is a
timing test and cannot prove a torn read, which is why the deterministic test exists.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest tests/storage/test_usage.py -q -s` | 13 passed |
| `uv run pytest -q -x -p no:cacheprovider` (whole suite, Python 3.13, other agents' work in the tree; run before the probe test was added, 12 of my 13 tests) | 1664 passed, 3 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest -q -p no:cacheprovider` | 1665 passed, 3 deselected, exit 0 (collected after the probe test was added; all 13 of my tests ran) |
| `uv run ruff check` | All checks passed, exit 0 |
| `uv run ruff format --check` | 242 files already formatted, exit 0 |

## Deviations and assumptions

1. **`corpus_counts` takes an optional keyword `vectors: VectorIndex | None = None`** (the plan's
   signature is `corpus_counts(store)`; the plan allows keyword arguments with defaults). Without it
   the function builds `SqliteVectorIndex(store, store._cfg, store.record.path)`, reading the store's
   private `_cfg` as `vecfile._cfg_int` already does. The parameter exists so a caller with its own
   index (and the deterministic test) can pass one.
2. **Units.** The plan types every `Reclaimable` field and `OriginalsUsage` field as `int` without
   units. I made every byte figure bytes (`free_pages` is `freelist_count * page_size`, not a page
   count; `tombstoned_vector_rows` is dead rows times `dim * 4 + 8`; `orphan_embeddings` is the
   orphaned `vector` bytes) because STO-301 says "bytes by category". `purged_versions` and
   `never_stored_versions` are counts of versions (DAT-057 "purged versions, versions not stored").
   Spec text read: STO-301 "returns bytes by category ... `reclaimable` (free pages, tombstoned vector
   rows, orphan embeddings, old generations, retired spaces)".
3. **`vector_files` lists every `<fp>.<generation>.vec` file in `vectors/`** (state of its space, or
   `unregistered`), not only each space's current file, so the disk the files use is fully
   reported; the current one is the entry whose generation equals the space's `file_generation`.
   The test selects by generation. The plan says "per fingerprint with state and generation".
4. **No double counting in `reclaimable`:** a retired space's rows and files are
   `retired_spaces` only; files below the current generation and files of no space are
   `old_generations`; files at or above the current generation are not reclaimable.
5. **`tmp`** is `tmp/` plus `*.tmp` files at the top of `vectors/` and `vectors/ann/` (STO-279 treats
   them as temporary files); `ann_indexes` is `vectors/ann/` without its `*.tmp` files. The plan does
   not say where those leftovers go.
6. **Free pages belong to no database category.** With `dbstat` the categories add up to the pages in
   use; categories plus `reclaimable.free_pages` add up to the file size (the test allows one page per
   table, as the plan says). The plan says the categories "sum to the database file size within one page
   per table"; that holds only when the free list is empty, so the test adds the free pages.
7. **`disk_usage` opens the current vector file of each non-retired space through
   `vecfile.file_counts`** (the same call `coverage` makes), which maps the file in this process's
   cache, to read its live and total rows. An unusable file contributes 0 tombstoned rows and is
   still listed with its size.
8. The category map names the tables the plan lists that do not exist yet (`graph_*`, `figures`,
   `work_items`) so they are placed the day they appear. `other` is the explicit list of the remaining
   M0 and M1 tables plus the `sqlite_` prefix.
9. Open point 8 (spec 02): both branches are tested on every system; the `dbstat`-present branch
   asserts `tables_and_figures` and `artifacts` are non-zero, the estimate branch asserts the sum is
   within 10 % of the file size less free pages.

## Boundaries and error classes

This task adds no job, tool, worker step or hook: both functions are reads that raise nothing of
their own. A missing file or directory counts 0 (not an error); a `sqlite3.OperationalError` that is
not "no such table" while probing `dbstat` propagates (it is not read as "absent"); any other database
error propagates unchanged to the caller. Nothing retries, pauses or halts here.

## Whole-suite note

Both full runs passed with the other agents' uncommitted files in the tree at the time, so no failure is
attributable to files they own.

## Not done

Nothing in the task is left out. Not covered by a test: Windows behaviour of the vector-file mapping
that `file_counts` opens (same as `coverage`'s, covered by Task 18's tests); the CI log line for
`dbstat` on Windows and Linux will be known after the first CI run.

## Files changed

* Created: `src/retrellysrag/storage/usage.py`
* Created: `tests/storage/test_usage.py`
* Created: `docs/plans/reports/m1-p1-task-24.md`

No other file was edited (`storage/__init__.py` exports are unchanged; the plan's "exports" apply to
Task 5's list and `usage` is imported as a module).
