# M1 P1 Task 13: Document records (report)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 13. Not committed (the dispatch said not to).

## Files

| File | State |
|---|---|
| `src/retrellysrag/storage/documents.py` | created: `DocumentRepo`, `SOURCE_MUTABLE`, `VERSION_ALWAYS`, `VERSION_TOUCH`, `VERSION_REPROCESS` |
| `tests/storage/test_documents.py` | created: 16 tests |

No other file was touched.

## Requirement IDs covered by passing tests

DAT-002, DAT-003, DAT-038, DAT-071, STO-051, STO-071, STO-257 (date candidates and secret findings, the table rules of spec 02 section 5).

## Red run (step 1, before `documents.py` existed)

`uv run pytest tests/storage/test_documents.py -x -q`:

```
ERROR collecting tests/storage/test_documents.py
tests/storage/test_documents.py:31: in <module>
    from retrellysrag.storage.documents import (
E   ModuleNotFoundError: No module named 'retrellysrag.storage.documents'
1 error in 0.07s
```

This is the plan's expected failure. After the module was written, three tests failed once for test or docstring mistakes of mine (a column count of 20 for 21 nulls, a name filter `"date"` that also matched `update_*`, and the word "OR REPLACE" in the module docstring that the no-REPLACE scan caught). I fixed the tests (counts, filter) and reworded the docstring; no requirement behaviour changed.

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_documents.py -q` (Python 3.13) | 16 passed, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage/test_documents.py -q` | 16 passed, exit 0 |
| `uv run ruff check src/retrellysrag/storage/documents.py tests/storage/test_documents.py` | All checks passed, exit 0 |
| `uv run ruff format` on both files | unchanged after the final run |

Only my own test file was run (other agents work in the tree; the coordinator runs the whole suite). `mypy` is not installed in the uv environment, so no type check ran.

## What was built

`DocumentRepo(txn)` is plain SQL over the caller's transaction: no transaction opened, no commit, no epoch raise. Every write method calls `_writer()` first, which raises `TypeError` for a `ReadTxn` before any statement.

- Sources: `add_source` refuses a `corpus_uid` other than `corpus_meta.corpus_uid` (`ValueError`, DAT-002); no `corpus_uid` column; reads fill it from `corpus_meta`. `update_source` allows `SOURCE_MUTABLE` only.
- Versions: `update_version` checks every field against its context's set (`status`, `touch`, `reprocess`; the fixed identifiers, `content_sha256`, `size_bytes`, `ingested_at` are in none), names the field in `ValueError`, and writes nothing then.
- Ledger: `append_event`, `events` (by `event_id`); `detail` stored as canonical (compact, sorted) JSON.
- Origins: `add_origin`, `origins` (by `acquired_at`, `origin_id`), `current_origin` (newest of the source's current version). No delete or update method.
- Date candidates: `add_date_candidates`, `date_candidates` (insertion order). No update or delete.
- Secret findings: `replace_secret_findings` (delete then insert), `secret_findings`, `delete_secret_findings`.
- R1-F4: no `INSERT OR REPLACE`, no upsert, and no UPDATE of a fixed column; a test scans the module source for `OR REPLACE`, `REPLACE INTO`, `ON CONFLICT`, `COMMIT`, `BEGIN`, `ROLLBACK`, `SAVEPOINT`.
- R1-F9: nothing hashes or sets records; tests compare lists and ids.
- JSON maps come back as read-only `MappingProxyType` (equal to the dict they came from); tags come back as a tuple.

## Error classes (boundary: none caught)

| Error | Meaning |
|---|---|
| `TypeError` (write on a read transaction) | programming error, fails the unit |
| `ValueError` (field outside the context's set, unknown context, foreign `corpus_uid`, finding of another version, duplicate finding key, update of a row that is not stored) | programming error, fails the unit; nothing written |
| `sqlite3.IntegrityError` (trigger, key, CHECK, duplicate id) | propagates; the caller's transaction rolls back |

## Deviations and assumptions

1. `update_source` and `update_version` raise `ValueError` for a row that is not stored (the UPDATE changed no row). The plan does not say; a silent no-op would hide a caller bug. Also applies to an empty `changes` mapping (existence is still checked).
2. `replace_secret_findings` checks before it deletes that every finding names the given version and that no two share (`char_start`, `rule_id`), raising `ValueError` and keeping the stored set. The plan's text says nothing; without it a duplicate would raise `IntegrityError` after the delete (still rolled back by the caller, but a worse message).
3. `date_candidates` returns insertion order (`rowid`); the plan gives no order. `origins` orders by `acquired_at`, then `origin_id`; `current_origin` takes the newest by `acquired_at`, ties by larger `origin_id` (UUIDv7, time-ordered).
4. `update_version` with an unknown context raises `ValueError` mentioning the context (the type is a Literal, so only a wrong call reaches it).
5. A `tags` null in the database (column is nullable) reads as `()`, because `Source.tags` is not optional; `add_source` always writes a JSON array (empty tuple is `[]`). `LedgerEvent.detail` null in the database reads as an empty map for the same reason.
6. `detail`, `doc_properties`, `scope_hints` use `canonical_json` (compact, sorted keys, non-ASCII kept), the same encoder as `ChunkRepo`.
7. Plan interface kept exactly; no signature changed. The plan's DAT-071 prose lists `ingest_state` in `VERSION_ALWAYS`; spec 01's DAT-071 does not name it, as the plan notes (ING-002).

## Not completed

Nothing from the task is open. Not run: the whole suite, and the requirement trace check (`tools/trace_check.py`), which the coordinator runs before the commit.
