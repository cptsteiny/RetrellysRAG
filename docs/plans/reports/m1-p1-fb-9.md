# M1 P1 fix batch FB-9: review R11 (originals purge, Task 22)

| | |
|---|---|
| Task | FB-9: R11-F1, R11-F2, R11-F3, R11-N2, R11-N3 of `docs/plans/reviews/m1-p1-r11-originals-purge.md` (Task 22 of `docs/plans/2026-11-29-m1-p1-storage-core.md`, commit a1976da) |
| Requirements | STO-143, STO-343, STO-197, STO-061 (rename only) |
| Status | Fixed; tests pass on 3.13 and 3.12 (section 4). Not committed, as instructed |

## 1. Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/originals.py` | `recover_moved` translates a raw `sqlite3` error from the fence read (F2). New `_restore`: each moved file is put back or deleted inside a fenced write transaction that re-reads `stored` (F3). `_recover(lease, only=None)` uses it per file. `_move_aside(digest, lease)`: an object missing at its path triggers `_recover(lease, only=digest)` and one more move (F3, second variant). The move loop and `_after_move` now sit inside the step-5 `try`. New helper `_storage_error`. Module docstring (description and error classes) updated |
| `tests/storage/test_purge_superseded_holder.py` | `Staged` (a holder thread stopped at several seams in turn), `_own_mutexes`, `_open_env` (fixture with config overrides). 8 new test functions (9 cases). The `fence_check`-patched busy/corrupt loop of `test_recover_moved_error_classes__STO_143` is replaced by the real-path busy test |
| `tests/storage/test_originals.py` | N2: the test renamed to `test_failure_before_row_txn_in_purge_moves_object_back__STO_061__STO_143`, with a docstring saying it injects a failure and pointing to where the crash case is tested. N3: `test_purge_rows_are_fenced__STO_143__STO_197` asserts that no `purge-` file is left |

## 2. Requirements covered by passing tests (new tests)

| Requirement | Test (`tests/storage/test_purge_superseded_holder.py::`) |
|---|---|
| STO-143 (release re-reads inside the transaction, step 4) | `test_release_rereads_holders_in_its_transaction__STO_143` |
| STO-143, STO-197 (release reads the fence before any move) | `test_release_reads_fence_before_moving__STO_143__STO_197` |
| STO-143 (1) (recover_moved first, purge and release) | `test_purge_and_release_run_recover_moved_first__STO_143[purge, release]` |
| STO-143 (2) (a named version whose move failed stays `stored`) | `test_release_failed_move_keeps_version_stored__STO_143` |
| STO-143 (recover_moved error classes: real busy fence read, raw corrupt) | `test_recover_moved_busy_fence_read_touches_nothing__STO_143` |
| STO-143 (put-back under the write lock: busy) | `test_recover_moved_busy_write_lock_touches_nothing__STO_143` |
| STO-143, STO-343 (R11-F3, both variants) | `test_superseded_recover_leaves_successor_purge__STO_143__STO_343`, `test_superseded_move_is_taken_by_successor_purge__STO_143__STO_343` |

## 3. Red runs

### 3.1 New tests on the code before the change (main tree; `originals.py` then equal to HEAD)

`timeout 600 uv run pytest tests/storage/test_purge_superseded_holder.py -q --tb=line`, exit 1:

```
test_recover_moved_busy_fence_read_touches_nothing__STO_143
    E sqlite3.OperationalError: database is locked              (R11-F2: the raw error escapes)
test_recover_moved_busy_write_lock_touches_nothing__STO_143
    E AssertionError: assert 1 == 0  where 1 = recover_moved(A)  (put back with no lock)
test_superseded_recover_leaves_successor_purge__STO_143__STO_343
    E AssertionError: assert False  where False = exists()     (A put back B's moved file)
test_superseded_move_is_taken_by_successor_purge__STO_143__STO_343
    E AssertionError: PurgeReport(... bytes_freed=0) == PurgeReport(... bytes_freed=15)
4 failed, 16 passed
```

The F1 tests (guards already in the code) passed on the old code, as expected; their red runs
are the mutants below.

### 3.2 Mutants (scratch worktree at HEAD with the three final files copied in; each mutant applied alone to `originals.py`; `tests/storage/test_purge_superseded_holder.py`, `test_originals.py`, `test_protocols.py`; worktree removed after)

| Mutant (single change) | Result | Failing test |
|---|---|---|
| M-a: both in-transaction re-reads of `_release_rows` dropped (`free = digest in moved`; `if False:` for the row-kept check) | 1 failed, 138 passed | `test_release_rereads_holders_in_its_transaction__STO_143` |
| M-a1: only the event's re-read dropped (`free = digest in moved`) | 1 failed | same |
| M-a2: only the row-kept re-read dropped | 1 failed | same |
| M-b: step-4 put-back of an object whose row stayed removed | 1 failed | same |
| M-c: `release` without its `fence_check` | 1 failed | `test_release_reads_fence_before_moving__STO_143__STO_197` |
| M-d: `purge` without `_recover` first | 1 failed | `test_purge_and_release_run_recover_moved_first__STO_143[purge]` |
| M-d2: `release` without `_recover` first | 1 failed | `...[release]` |
| M-e: `_release_rows` ignores `failed` | 1 failed | `test_release_failed_move_keeps_version_stored__STO_143` |
| F2: `recover_moved` catches `RagError` only (the old code) | 1 failed | `test_recover_moved_busy_fence_read_touches_nothing__STO_143` |
| F3a: `_restore`'s transaction unfenced (`lease=None`) | 1 failed | `test_superseded_recover_leaves_successor_purge__STO_143__STO_343` |
| F3b: no recover-and-retry when the object is missing at the move | 1 failed | `test_superseded_move_is_taken_by_successor_purge__STO_143__STO_343` |
| N3: step 5 copies the moved file back instead of moving it | 6 failed | among them `test_purge_rows_are_fenced__STO_143__STO_197` (the new assertion) |
| none | exit 0, 139 passed | |

(The first F3b run removed two lines and left an empty `if` body, a syntax error; it was rerun
with `pass` in its place, which gives the row above.)

## 4. Commands and results

| Command | Result |
|---|---|
| `uv run ruff format` / `uv run ruff check` on the three files | unchanged, exit 0 / `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the three files | exit 0 |
| `timeout 600 uv run pytest tests/storage/test_purge_superseded_holder.py tests/storage/test_originals.py -q` | exit 0, 35 passed |
| `timeout 600 uv run --isolated --python 3.12 pytest` (same two files) | exit 0, 35 passed |
| `tests/storage` on 3.13 and 3.12 | 3.13 passes with two other agents' new files excluded. 3.12 fails 6 vector-contract tests that another agent is editing (4.1) |

Other agents work in the tree (Task 11 on `querylog`/`migrate`, Task 19's `tiers/`), so only
these files and `tests/storage` were run; the whole suite is the coordinator's.

### 4.1 `tests/storage` and the format check

| Command | Result |
|---|---|
| `uv run ruff format --check` on the three files | `3 files already formatted`, exit 0 |
| `timeout 600 uv run pytest tests/storage -q` (first run, whole directory) | exit 1: 6 failed, 672 passed. All 6 in `tests/storage/test_epoch_guard_m1.py`, an untracked file of another agent's task (Task 10, with `corpus.py`, `jobs.py` and `worker.py` modified in the tree). It has no originals, purge or `recover_moved` reference |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/storage -q` (first run) | exit 2: collection error in `tests/storage/test_vecfile.py` (untracked, Task 18: `cannot import name 'vecfile' from 'retrellysrag.storage'`), so nothing ran |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage -q --ignore=tests/storage/test_vecfile.py --ignore=tests/storage/test_epoch_guard_m1.py` | exit 1: 6 failed, 665 passed. All 6 in `test_protocols.py::TestVectorIndexDefault` (vector index contract, STO-111/STO-121). Task 18 has `tests/storage/contracts/vector_index_contract.py` and `test_protocols.py` modified in the tree |
| `timeout 900 uv run pytest tests/storage -q` with the same two `--ignore`s, run right after | exit 0, 671 passed (the same vector tests passed, so the tree probably changed between the runs) |

None of the failures is in a file of this batch or touches the originals store. They are
reported here, not fixed. The originals tests (`test_purge_superseded_holder.py`,
`test_originals.py`, and the originals part of `test_protocols.py`) passed in every run.

## 5. R11-F3: the fix, and the windows it closes and leaves

**Fix.** (1) Every put-back or deletion in `recover_moved` (and in the `recover_moved` step
that `purge` and `release` run first) is decided in `_restore`, inside a fenced write
transaction (`store.write(lease=...)`): it holds the database write lock while it checks the
fence, re-reads whether a version holds the content `stored`, and moves or deletes the file.
(2) When a purge or release finds an object missing at its path, it runs that recovery for
that one hash and tries the move once more.

| Window | After FB-9 |
|---|---|
| Variant 1 (the probe): superseded A's `recover_moved` passed its fence read, stalls; B acquires and moves O aside; A puts B's moved file back; B commits | **Closed, across processes.** B raises the fence before it moves anything. A's put-back needs a fenced write transaction, so A gets `LeaseLost` and touches nothing. If A's transaction comes first, it holds the write lock, so B cannot raise the fence until A's put-back is done, and B then moves O from its path |
| A current holder's `recover_moved` reading `stored`, then a purge committing before the move | **Closed.** The read and the move happen inside one write transaction, so no row transaction can commit in between |
| Variant 2: superseded A's purge moves O after B's `recover_moved` and before B's move; B finds O missing; A's step 5 later puts O back with no row | **Closed for one superseded holder.** B finds O missing, recovers that hash's moved files under its fence (A's file goes back, or A's step 5 has already put it back), and moves O itself. A's step 5 finds its file gone (`gone`) |
| Variant 2 with two or more superseded holders that move O back and forth between B's recovery and B's retry | **Left.** B tries once more, not in a loop. Then B commits with O missing (`bytes_freed` 0 for O, so the report does not count it). A later step 5 can leave O at its path with no row, and `collect_orphans` (STO-282) removes it. This needs two stalled superseded holders of one corpus, each stalled at a specific point |
| Step 4 or 5 put-backs (`_move_back`) | Unchanged: not under the lock. With (1) and (2), a superseded holder's moved file cannot outlive the current holder's move. Its own move after B's move finds nothing. Any earlier file is recovered by B's step 1 or by the retry in (2) |

The purge mutex is per process. Across processes, the fence and SQLite's write lock order
these steps, so nothing in the fix relies on the mutex.

**Cost.** `recover_moved` now takes the write lock once for each `purge-` file. These files
are rare: only a crash or a failed step leaves them. While it holds the lock, a file put back
with sharing-error retries can keep the lock for up to about 1 s (`REPLACE_RETRIES` 5 × at most
0.2 s). Before FB-9, `recover_moved` only read, and reads never wait in WAL. Now it waits for
the write lock like any write (busy timeout, STO-055).

## 6. Deviations and assumptions

1. **R11-F2's test cannot use "another connection holding a write lock".** In WAL mode, a
   write lock held by another connection does not block a reader. `locking_mode = EXCLUSIVE`
   cannot be taken while the store's connection is open: tried, it fails with `database is
   locked` after its busy timeout. So no lock makes the fence read busy. Instead, the test
   raises a genuine `SQLITE_BUSY` error at the fence `SELECT` of the real connection: the
   error object comes from SQLite, made by a second `BEGIN IMMEDIATE` with timeout 0, and is
   checked with `sqlite_errorname == "SQLITE_BUSY"`. `read_txn`, `_fence`, `fence_check` and
   `recover_moved` all run as in production; only the statement is replaced, through a
   connection proxy. The coordinator's suggested setup (another connection holding the write
   lock, with a short busy timeout) is used for the new lock-taking put-back instead, in
   `test_recover_moved_busy_write_lock_touches_nothing__STO_143`, with
   `data.sqlite.busy_timeout_ms = 50`.
2. **Unknown raw `sqlite3` errors propagate.** `recover_moved` translates a raw error with
   `translate(exc)` (busy included). An error that the storage rules do not name is re-raised
   as it is, so `sqlite3.Error` is not caught wholesale. `LeaseLost` is not a `RagError` and
   propagates. `STO_DB_CORRUPT` propagates.
3. **Error class change in `recover_moved`.** Before FB-9, one version read up front meant
   that a busy database touched nothing. Now a busy write lock on file *n* stops the call there
   (logged at warning). Files 1 to *n*−1 stay done, and the lease is kept. `LeaseLost` from a
   file's fenced transaction propagates, the same class as at the fence read. The module
   docstring states this.
4. **The step-5 `try` now covers the moves and `_after_move`.** The retry in (2) can raise
   `LeaseLost` or `STO_DB_CORRUPT` after earlier objects were moved. Those objects must go back
   before the error is raised. Before FB-9, an exception from a move other than `OSError`
   (none was possible) would have left moved files behind.
5. **The guard-d test uses a second object P.** Because of (2), a purge without its first
   `recover_moved` still recovers the purged hash itself. The reviewer's probe, which has a
   crash-left file of the purged object only, therefore passes on mutant M-d. So the test adds
   a crash-left file of an unrelated stored object P, which only the first `recover_moved`
   puts back. It also keeps the probe's assertions on the purged object (`bytes_freed`, events).
6. **One guard of the F3 fix has no mutant test: the read and the move inside one
   transaction.** A variant that ran the fence check, then a read, then the move outside the
   transaction would pass both F3 tests. It differs only if B's fence raise and B's commit fall
   between two statements of A. Testing that needs a seam inside `_restore`, plus a second
   writer blocked on the lock. Not done; stated here for review.
7. The `Holder` class in the test file is kept for the existing tests. `Staged` is added beside
   it for the multi-seam scenarios instead of changing `Holder`.

## 7. Not done

- R11-N1 and R11-N4 were not in this batch. They belong to Task 21.
- What only CI can confirm: `_restore`'s write transaction on Windows (the sharing-error
  retries while the lock is held), and the genuine busy error's `sqlite_errorname` on each
  Python and SQLite build. `sqlite_errorname` exists from Python 3.11, and the project needs 3.12.
