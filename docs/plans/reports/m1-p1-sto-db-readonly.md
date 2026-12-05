# M1 P1: `STO_DB_READONLY` (STO-288, STO-289, STO-287)

Closes the open part of FB-5 (`SQLITE_READONLY` on a corpus write had no catalogue code) and the
open point of Task 23 (a read-only `registry.db` leaves read-only `-wal` and `-shm`). Nothing is
committed. `docs/specs` was not edited. The spec text was re-read in the working tree before
finishing (STO-288 "Read-only files", STO-289, section 16 row).

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/storage/codes.py` | `STO_DB_READONLY` (error, not retryable); hint word for word from the section 16 row; message `The write to {file} was refused as read-only and rolled back.` |
| `src/retrellysrag/storage/sqlite.py` | `_is_readonly` (base code 8, so every extended code, or the text); `readonly_file_label`; `translate(..., path=, corpus_id=)` maps the family to `STO_DB_READONLY`; `STO_DB_READONLY` logged at error (STO-289); `make_siblings_writable` called by `connect` in write mode; `write_txn(..., corpus_id=)`; `_begin_immediate`, `write_txn`, `nowait_write` and `connect` pass the file; `read_txn` leaves the error raw (see decisions) |
| `src/retrellysrag/storage/corpus.py` | `SqliteCorpusStore.write` passes `corpus_id=self.record.corpus_id` to `write_txn` |
| `tests/storage/test_db_readonly.py` (new) | 18 tests |
| `tests/storage/test_worker.py` | 2 tests added before `test_corrupt_database_inside_a_handler_stops_the_corpus__STO_288` |
| `tests/model/test_errors.py` | `len(table) == 23` became `24` (the spec table now has 24 codes) |

Other files in `git status` (lease, registry, worker, notice, maintenance, originals, protocols,
other tests) are other agents' work, not mine. `tests/storage/test_worker_relocation.py` (another
agent's) failed on the first full run (3 tests, and 3 ruff errors) and passed on the final one.

## What the code does

1. Catalogue: `STO_DB_READONLY`, not retryable. `tests/model/test_errors.py::test_storage_codes_match_spec_table__STO_287` passes.
2. `translate` maps `SQLITE_READONLY` (8) and its extended codes, or the text `attempt to write a readonly database` when the driver gives no code, to `STO_DB_READONLY`. Boundaries that map it, by failing and never retrying: `connect` (the open and its pragmas), `_begin_immediate`, the body and commit of `write_txn` (rolled back first), `nowait_write`, and the other callers of `translate` (originals, maintenance, copy, migrate), which say `a database file` instead of a name because they pass no path.
3. The file the message names follows STO-288 as now written: the first of the main file, its `-wal`, its `-shm` that the process cannot write (`os.access(W_OK)`); when all three are writable or absent, the directory if it cannot be written (`W_OK | X_OK`; named `directory <name>`), otherwise the main file. `corpus.db` and its siblings add `of corpus <id>`. Names only, never a path.
4. STO-288's Task 23 requirement: `connect(mode="write")` gives the `-wal` and `-shm` their write permission back when the main file is writable (`make_siblings_writable`, a `chmod` that adds the owner write and read bits). The registry open that follows a read-only window then writes. If the chmod fails (another owner), the write fails with `STO_DB_READONLY` naming the sibling.

## Error classes at the boundaries

| Error | Class | Where | Test |
|---|---|---|---|
| `SQLITE_READONLY` (any extended code) on a corpus or registry write | fail with `STO_DB_READONLY`, rolled back, no retry in storage | `write_txn`, `connect`, `nowait_write` | `test_corpus_write_refused_as_readonly_raises_and_writes_nothing__STO_288`, `test_every_sqlite_readonly_code_translates__STO_288` |
| job handler meets it | job `failed`, `error_code = STO_DB_READONLY`, handler run once (existing generic `RagError` branch of the worker's `_run`; no worker change) | worker | `test_readonly_inside_a_handler_fails_the_job_with_its_code__STO_288__STO_168` |
| runner job change (a finish) meets it | stays pending, job stays `running`, tried again at each tick, written at the first tick after the file is writable; never a pause (existing `_leave` branch; no worker change) | worker | `test_readonly_at_a_job_change_stays_pending_and_is_retried__STO_288` |
| registry reopened after a read-only window | the write succeeds, or `STO_DB_READONLY` names the read-only sibling | `connect` | the two registry tests below |
| write inside a read transaction | stays the raw `sqlite3` error (STO-051), not `STO_DB_READONLY` | `read_txn` | `test_a_write_in_a_read_transaction_is_not_a_readonly_file__STO_051__STO_288`, existing `test_read_on_a_write_store_refuses_writes__STO_051` |

The worker needed no change: it already fails a job with any other `RagError` code and keeps a
failed job change pending for the next tick.

## Tests

`tests/storage/test_db_readonly.py` (all run on every platform; the ones that need the operating
system to refuse a write are skipped for root only, as elsewhere in `tests/storage`; none is under
`tests/support`):

- `test_every_sqlite_readonly_code_translates__STO_288` (codes 8, 520, 1288, 1544), `test_readonly_text_without_a_code_translates__STO_288`
- `test_message_names_the_first_unwritable_file__STO_288` (main; all three, main first; only `-wal`, Task 23's case; only `-shm`; `-wal` and `-shm`, `-wal` first)
- `test_message_names_the_directory_when_every_file_can_be_written__STO_288` (a directory made read-only; on a platform where `os.access` says the directory is still writable, Windows or root, it asserts the main file is named instead)
- `test_message_names_the_main_file_when_nothing_is_unwritable__STO_288`, `test_message_names_the_corpus_with_its_file__STO_288`
- `test_readonly_is_logged_once_at_error__STO_289`
- `test_corpus_write_refused_as_readonly_raises_and_writes_nothing__STO_288` (a real SQLite refusal through `PRAGMA query_only`, via `store.write`; names `corpus.db of corpus alpha`; count unchanged; no open transaction)
- `test_registry_write_after_a_readonly_window_succeeds__STO_288__STO_034` (Task 23's reproduction: read-only open, window ends, registry reopened, `set_state` writes)
- `test_sibling_that_cannot_be_made_writable_raises_db_readonly__STO_288` (the chmod is refused through the `sqlite._chmod` seam; the write must raise `STO_DB_READONLY` naming the sibling if one is still unwritable, and succeed if the platform left none; on this Mac the first branch ran)
- `test_a_write_in_a_read_transaction_is_not_a_readonly_file__STO_051__STO_288`

`tests/storage/test_worker.py`: the two worker tests in the table above.

## Red runs (step 1)

1. Working tree before any source change, `timeout 600 uv run pytest tests/storage/test_db_readonly.py -q -p no:cacheprovider`: 13 failed, 15 passed (the first draft of the file). Failures: `TypeError: translate() got an unexpected keyword argument 'path'` (2); `assert None is not None` (4, `translate` returned None for a readonly error); `AttributeError: ... has no attribute '_chmod'`; the Task 23 reproduction failed with the raw `sqlite3.OperationalError: attempt to write a readonly database` from the registry write; the corpus write test failed with the raw error; the logging test `assert [] == [40]`.
2. `timeout 600 uv run pytest tests/storage/test_worker.py tests/model/test_errors.py -k "readonly or STO_287"`: 3 failed. Handler test `assert ('failed', None) == ('failed', 'STO_DB_READONLY')` (job log: `LookupError`, the code was unknown); retried-finish test timed out waiting; `test_storage_codes_match_spec_table__STO_287` `assert 24 == 23` first, then `Extra items in the right set: 'STO_DB_READONLY'`.
3. Scratch worktree at the then-HEAD (`git worktree add --detach`), with the new `test_db_readonly.py` and `test_worker.py` copied in, `-k readonly`: 14 failed with the same reasons as 1 and 2 (the registry test: raw `sqlite3.OperationalError: attempt to write a readonly database`). The worktree's pytest did not exit by itself after printing its failures (a leftover worker thread of a failing test); I killed it and removed the worktree (`git worktree list` shows only the main tree). The printed failures are the evidence; there is no summary line.
4. After the coordinator's later spec change (order of the file named): the order tests were run against a version of `readonly_file_label` with the sibling-first order and no directory case: `test_message_names_the_first_unwritable_file__STO_288[all-three]` and `test_message_names_the_directory_when_every_file_can_be_written__STO_288` failed; the other 15 passed. The code was then restored (identical to the saved copy) and 17 passed.

## Commands and results (final code)

| Command | Result |
|---|---|
| `timeout 1700 uv run pytest -q -p no:cacheprovider` (Python 3.13) | `1731 passed, 3 deselected in 607.78s`, exit 0 |
| `timeout 1700 uv run --isolated --python 3.12 pytest -q -p no:cacheprovider` | `1733 passed, 3 deselected in 617.23s`, exit 0 (two more tests than the 3.13 run: another agent added tests between the runs) |
| `uv run ruff check --no-cache` | `All checks passed!`, exit 0 |
| `uv run ruff format --check` | `250 files already formatted`, exit 0 |
| `uv run pytest tests/storage/test_db_readonly.py tests/storage/test_corpus_store.py tests/storage/test_sqlite.py` after the `read_txn` edit | 46 passed |
| after the last change (message reworded to `The write to {file} was refused as read-only and rolled back.`, which only touched `codes.py` and the test's pattern): `uv run pytest tests/storage/test_db_readonly.py tests/model tests/storage/test_corpus_store.py tests/storage/test_sqlite.py` on 3.13; `uv run --isolated --python 3.12 pytest tests/storage/test_db_readonly.py tests/model`; ruff check and format check | 87 passed; 59 passed; both ruff commands exit 0. The two full-suite runs above ran before this wording change |

An earlier full run on 3.13 (before the `read_txn` change) failed 4: the three relocation tests above and `test_read_on_a_write_store_refuses_writes__STO_051`. The last one was mine: it expects the raw `sqlite3.Error` for a write inside a read transaction, which `read_txn` had started translating. See the decision below.

Not run on Windows or Linux; this was a Mac. On Windows a read-only open may leave no read-only siblings, and a read-only directory does not stop writes there, so those tests take their "nothing was read-only" branches (they assert the branch is consistent with what `os.access` reports; they do not skip). The Task 23 finding itself is an observation from macOS.

## Decisions and assumptions

- **Read transactions keep the raw error.** STO-288 speaks of a write to a database that SQLite refuses. A write inside `read_txn` is refused because the connection is `query_only` (STO-051: never upgraded to a write); that is a caller bug, not a read-only file. `read_txn` therefore does not map `SQLITE_READONLY`, which also keeps the existing STO-051 test unchanged. The spec does not say; flag if it should map.
- **Healing instead of only translating.** The spec allows "takes a write or raises". I implemented both: the `-wal` and `-shm` are made writable again at a write open (so the case succeeds) and the translation covers the case where that is not possible. The chmod happens in `connect` for every database kind, not only the registry; it only runs when the main file is writable and only adds owner write and read bits. I judged this inside STO-288's "Required" sentence. Say so if you prefer translation only.
- **The directory label** is `directory <name>` (the folder's own name). STO-288 says "names one file by its name"; a directory has no better short name. Messages stay path-free (API-034 regex checked in tests).
- **Callers that pass no path** (`originals`, `maintenance`, `copy`, `migrate` use `translate` directly) map to the right code, but the message says `a database file` instead of a name. Naming the file there needs a path argument at those call sites; I did not touch those modules (other agents' files in the tree). `migrate._script_error` still turns a read-only failure into `STO_MIGRATION_FAILED` (it only keeps `STO_DISK_FULL`); the spec does not name migration for this code.
- **Worker unchanged**: it already behaves as STO-288 requires; the tests prove it.
- **Test seam**: `sqlite._chmod` (an alias of `os.chmod`) so a test can refuse the chmod without breaking other code that calls `os.chmod`.
- STO-289 error-level logging is in `storage_error` (`_LOG_LEVEL`); the log line holds the code and the message only.
- Spec items I did not test: the MCP/API wiring of the new code (API-033 lists only some storage codes; I did not change spec 10 or the API layer).

## Not done

- Nothing on Windows or Linux was run.
- The callers of `translate` without a path name no file (above).
