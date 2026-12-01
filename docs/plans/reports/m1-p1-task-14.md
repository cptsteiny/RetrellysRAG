# M1 P1 Task 14: Texts, chunks, placements, tables

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 14. Not committed (per the dispatch).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/chunks.py` | new: `ChunkRepo`, `IndexedChange`, `line_count_of` |
| `tests/storage/test_chunks.py` | new: 21 tests |

No other file was touched.

## Requirement IDs covered by passing tests

DAT-010, DAT-011, DAT-012, MST-063, STO-075, STO-151, STO-257, STO-051 (test names end in the ID).

## Red run (before `storage/chunks.py` existed)

```
$ timeout 300 uv run pytest tests/storage/test_chunks.py -x -q
ERROR collecting tests/storage/test_chunks.py
tests/storage/test_chunks.py:28: in <module>
    from retrellysrag.storage.chunks import ChunkRepo, IndexedChange, line_count_of
E   ModuleNotFoundError: No module named 'retrellysrag.storage.chunks'
1 error in 0.07s
```

This is the failure the plan expects. After the module existed, three `test_text_counts_checked`
cases failed because my test seeded a source and version without raising the epoch
(`RuntimeError: visible change without epoch raise`); that was a test defect, fixed in the test.

## What was built

`ChunkRepo(txn, *, compression_level=6)` as the plan's interface, plus the public helper
`line_count_of(text)`.

- Every write method calls `_writer()` first and raises `TypeError` for a `ReadTxn`, before any
  statement. No method opens or ends a transaction, and none raises the epoch (a test scans the
  module for `COMMIT`, `BEGIN`, `ROLLBACK`, `SAVEPOINT`, `OR REPLACE`, `REPLACE INTO`).
- `put_text` upserts with `ON CONFLICT ... DO UPDATE` (no `INSERT OR REPLACE`, R1-F4) and checks
  `text_sha256`, `char_count` (code points) and `line_count`.
- `upsert_chunk`: existing `chunk_id` returns its seq unchanged; a different `text_sha256` raises
  `ValueError`; a new row is inserted with `indexed = 0` (`RETURNING chunk_seq`).
- `put_placements`: validates everything first (one version per call, extracted text exists,
  chunks stored, parent/prev/next placed in the same call, span equals chunk text and lies inside
  the text), then inserts. Nothing is written when a check fails. The unique (`chunk_seq`,
  version) index refuses a second placement (`sqlite3.IntegrityError`, propagates).
- `put_regions` checks that the placement at (version, ordinal) belongs to the region's
  `chunk_id`, else `ValueError`.
- `delete_placements` deletes regions first; `delete_tables` deletes cells first.
- `live`, `lost`, `unplaced`, `refresh_indexed`, `delete_chunks` as the rules; ids batched by 500
  (a test uses 1203 chunks). `delete_chunks` raises `ValueError`, deleting nothing, if any seq is
  placed in a retained version.
- R1-F9: no record is put in a set or used as a dict key; everything is keyed by id.

## Error boundary

Nothing is caught. `ValueError` / `TypeError` are programming errors that fail the calling unit;
`sqlite3.IntegrityError` (key, foreign key, unique index) propagates and the caller's transaction
rolls back (tested: a caller failing after repository writes leaves no row).

## Deviations and assumptions

1. **`line_count` definition.** The plan says `put_text` checks `line_count` "against the text"
   and spec 01 DAT-101 says only "`\n` is the only line break; lines are 1-based". No spec text
   defines the count. I chose: 0 for the empty text, otherwise `count("\n")` plus 1 unless the text
   ends with `\n` (a final newline ends a line and opens none). It is exported as `line_count_of`
   so Task 20's producer can use the same function. If the owner wants the other convention
   (`count("\n") + 1`), it is a one-line change in `line_count_of` and its test.
2. **Return values of the delete methods.** The plan says `delete_placements -> int` and
   `delete_tables -> int` without saying what is counted. Both return the number of placements /
   tables deleted (not regions / cells).
3. **Extra checks beyond the plan's rules** (all `ValueError`): `put_placements` requires all
   placements of one call to belong to one version (plan: "all placements of one version") and
   `char_end <= len(text)`; `put_regions` requires the placement to exist and to hold the region's
   `chunk_id`; `delete_chunks` raises for any seq `unplaced` would not return (as the plan says).
4. **`native` JSON** is stored as canonical compact JSON and read back with `json.loads`, so nested
   JSON arrays inside `native` come back as lists (only `heading_path` becomes a tuple). Records
   are never hashed.
5. `lost` and `unplaced` return the given seqs that qualify, ascending and de-duplicated,
   including seqs that no longer exist (a deleted chunk is trivially unplaced).
6. A test reads `txn._conn` (private) to call `placement_mismatches(conn, ...)`, which takes a
   connection; the repository itself uses only `txn.query` and `txn.execute`.

## Commands and results

| Command | Result |
|---|---|
| `timeout 300 uv run pytest tests/storage/test_chunks.py -q` (Python 3.13) | 21 passed |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/storage/test_chunks.py -q` | 21 passed |
| `timeout 300 uv run pytest tests/storage/test_chunks.py tests/storage/test_protocols.py -q` | 85 passed |
| `uv run ruff check` and `uv run ruff format` on both files | all checks passed, formatted |

Only my own test file (and `test_protocols.py`) were run; Tasks 15 and 16 and a fix batch run in
the same tree, so the whole suite is left to the coordinator. `mypy` is not installed in the
project environment, so no type check was run. Windows and Linux were not run locally (CI).

## Not completed

Nothing outstanding. The regions and tables tests assert `PRAGMA foreign_key_check` is empty
after deletion, and the table tests assert the epoch rule (`RuntimeError` without
`bump_epoch`, rolled back with no row left) for both `put_tables` and `delete_tables`.
