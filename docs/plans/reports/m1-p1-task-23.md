# M1 P1 Task 23: Epoch noticing and relocation

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 23. Requirements: STO-153, STO-154,
STO-155 (spec 02), with STO-053 and STO-197 for the lease and fence of `set_corpus_path`.
Nothing is committed.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/notice.py` | new: `EpochWatch`, `CorpusHandles`, `EpochCallback`, `RelocatedCallback` |
| `src/retrellysrag/storage/registry.py` | `SqliteRegistry.set_corpus_path(corpus_uid, new_path, *, lease)`; module docstring line; import of `LeaseToken` and `SqliteCorpusStore` from `storage.corpus` |
| `tests/storage/test_notice.py` | new: 13 tests |
| `docs/plans/reports/m1-p1-task-23.md` | this report |

No other file was touched. `vecfile.py`, `worker.py` and their tests were not edited.

## What was built

- **`EpochWatch`** (one per process, plan choice 8). `check(uid, txn)` runs one statement,
  `SELECT epoch, changed_at, last_reason, graph_generation FROM index_epoch WHERE id = 1`, in
  the caller's read transaction. It compares the result with the state it keeps per corpus,
  under a lock:
  - First sight: record the state; no `on_change` callback.
  - Higher epoch: record it, then call each `on_change` callback with `(uid, old, new)`. A
    `graph_only` callback runs only when `graph_generation` changed (STO-154).
  - Same or lower epoch: nothing.
  - `last_reason = relocated`, at first sight or on a change: call each `on_relocated`
    callback.

  Callbacks run outside the lock. A callback that raises is logged at warning with the corpus
  uid and the callback's qualified name. The other callbacks still run and the state stays
  updated. `forget(uid)` drops the state. The watch starts no thread and never polls.
- **`CorpusHandles(registry, cfg, watch)`**:
  - `reading(uid, *, query_id)` takes a read store of the corpus's current path, counts the
    reader in, opens a read transaction, calls `watch.check` and yields. It counts the reader
    out when the reading ends.
  - Its `on_relocated` callback re-reads the registry row. When the path differs, it retires
    the current slot: each store closes when its reader leaves. It then calls
    `watch.forget(uid)`, and later readings open at the new path. When the path is the same,
    it does nothing.
  - The reading that notices a relocation runs again once at the new path, so it sees B and
    not A.
  - `close()` closes the calling thread's stores.
- **`set_corpus_path`** runs these steps in order:
  1. Refuses a read-only registry (`STO_REGISTRY_READONLY`).
  2. Reads the row (`COR_CORPUS_NOT_FOUND`).
  3. Checks `new_path` as `register` does: a directory, `_check_dir` (STO-013), and
     `_read_corpus_meta` with a matching `corpus_uid`. Anything else is `STO_NOT_OUR_DB`.
  4. Runs `fence_check(lease)` on the old database, opened report-only (`migrate=False`), so
     nothing is written first.
  5. Updates `corpora.path` and `location_kind` in one registry transaction.
  6. Opens the old database for writing and raises its epoch with reason `relocated`, in one
     lease-carrying content write (`write(lease=..., content=True)`). This is the last write.

  `lease` is keyword-only with no default, so a call without it is a `TypeError`. The new
  database and `graph_generation` are untouched, and the old directory stays.

## Error classes at this boundary (each tested)

| Case | Class | Test |
|---|---|---|
| `last_reason = relocated` | reopen at new path; in-flight query finishes on old files | `test_process_reopens_at_new_path_after_relocation__STO_155` |
| Registry read fails in the relocation callback | keep the current store, warning, the next reading retries (a pending set) | `test_registry_read_failure_keeps_the_store_and_retries__STO_155` |
| Opening the store at the new path fails | that reading raises the open error; the next one tries again | `test_open_failure_at_new_path_raises_then_retries__STO_155` |
| A drop callback raises | warning with uid and callback name; the others run; state updated | `test_failing_callback_does_not_hide_the_change__STO_153` |
| Stale lease in `set_corpus_path` | `LeaseLost` before any write (row and old epoch unchanged) | `test_set_corpus_path_raises_relocated_last__STO_155` |
| Old database not writable at the last step | raised to the caller; the registry already names the new path (as the plan states) | not separately tested (see open points) |

## Requirement IDs and tests (all passing)

| ID | Tests |
|---|---|
| STO-153 | `test_epoch_change_runs_drop_callbacks__STO_153` (another process raises; exactly one SQL statement per `check` via the connection's trace callback; thread count unchanged), `test_an_older_snapshot_does_not_move_the_watch_back__STO_153`, `test_mapped_generation_stand_in_drops_only_on_generation_change__STO_153`, `test_failing_callback_does_not_hide_the_change__STO_153`, `test_vector_file_holder_plugs_into_the_watch__STO_153` (Task 18's real `vecfile.on_epoch_change` and `vecfile.forget_corpus` wired as the plan says; `CACHE.mark_recheck` and `CACHE.forget` spied) |
| STO-154 | `test_graph_derived_state_dropped_only_on_graph_change__STO_153` (plan's name; covers the `graph_only` rule) |
| STO-155 | `test_set_corpus_path_raises_relocated_last__STO_155`, `test_process_reopens_at_new_path_after_relocation__STO_155`, `test_moved_directory_carrying_relocated_does_not_loop__STO_155`, `test_stores_are_per_thread_and_retired_ones_close_on_their_thread__STO_155`, `test_registry_read_failure_keeps_the_store_and_retries__STO_155`, `test_open_failure_at_new_path_raises_then_retries__STO_155`, `test_a_reading_on_a_store_retired_before_its_check_does_not_record_it__STO_155` |

The relocation tests use a real `WorkerLease`, not a stand-in verifier. The stale token is
the generation-1 token after a release and a reacquire at generation 2. Every lease is
released in the fixture, and `set_lease_verifier(None)` runs afterwards. Every store is
closed before a directory is copied or moved.

## Red runs

1. Tests written first. `uv run pytest tests/storage/test_notice.py -q`:
   `ImportError: cannot import name 'notice' from 'retrellysrag.storage'`, a collection error
   with 0 tests run.
2. After `notice.py`, before `set_corpus_path`: 4 failed, 5 passed. All four STO-155 tests
   failed with `AttributeError: 'SqliteRegistry' object has no attribute 'set_corpus_path'`.
   The five STO-153 and STO-154 tests passed.
3. Tests added after the code were proven by mutation in a scratch worktree
   (`git worktree add --detach <scratch> HEAD`, files copied in, removed with
   `git worktree remove --force`). Each mutation fails the named test:

| Mutation | Failing test(s) |
|---|---|
| No retry of a pending relocation | `test_registry_read_failure_keeps_the_store_and_retries__STO_155` |
| Open failure at the new path falls back to the old path | `test_open_failure_at_new_path_raises_then_retries__STO_155` |
| `on_relocated` only at first sight | 6 tests, including `test_vector_file_holder_plugs_into_the_watch__STO_153` |
| `new.epoch != old.epoch` in place of `>` | `test_an_older_snapshot_does_not_move_the_watch_back__STO_153` |
| `graph_only` ignored | `test_graph_derived_state_dropped_only_on_graph_change__STO_153` |
| Epoch raised before the registry update | `test_set_corpus_path_raises_relocated_last__STO_155` (`seen_at_raise` held the old path) |
| `fence_check` removed | `test_set_corpus_path_raises_relocated_last__STO_155` (the registry row moved under a stale lease) |

4. `test_a_reading_on_a_store_retired_before_its_check_does_not_record_it__STO_155` was
   written for a race I found in my own first version, and run before the fix. It failed with
   `assert 2 == (2 + 1)`: B's next epoch raise called no `on_change` because A's higher epoch
   had been recorded after `forget`. The fix (below) makes it pass.

## Deviations and assumptions

1. **Stores are per thread, not one shared store per corpus.** The plan says "takes the current
   read store of the corpus ... counts the reader in". Two facts prevent one shared store:
   - A `sqlite3` connection refuses use and `close()` from another thread. I checked this on
     3.12 and 3.13: `ProgrammingError`.
   - `read_txn` does not nest ("read_txn does not nest").

   So a single store cannot serve a query in flight and a second reading. The plan's own
   test, "the next `reading`" while a query is in flight, needs a second store.
   `CorpusHandles` keeps one slot per corpus and path. A slot holds a reader count and the
   idle stores of each thread. A reading reuses an idle store its own thread opened, or opens
   one. A retired slot's store is closed when its reader leaves. An idle retired store of
   another thread is closed by that thread at its next reading (of any corpus) or at its
   `close()`. `close()` closes only the calling thread's stores. Slots left empty are
   dropped, so the next reading re-reads the registry row. The behaviour the plan states is
   kept: in-flight queries finish on the old files, A's store closes once its reader leaves,
   and B reopens nothing.
2. **The noticing reading runs again at the new path.** The plan says "the next `reading`
   opens the store at the new path". I read STO-155 ("a process that sees that reason ...
   opens the corpus at the new path. A query in flight finishes on the old files") to mean the
   query that notices is not in flight on the old files. So it runs again once at B. The
   plan's test expectation, "The next `reading` sees `relocated`, re-reads the registry, opens
   B (the extra row is visible)", depends on this.
3. **The retired test, the check and retirement are serialised** by one `RLock` per
   `CorpusHandles` (`_check_lock`). A reading whose slot was retired before its check skips
   the check and runs again at the new path. Without this, a second thread could record the
   old database's epoch after `forget`. That epoch is not comparable with the new database's,
   and the new database's raises would be missed. This is not in the plan text. The cost is
   that `watch.check` calls, including callbacks, are serialised within one `CorpusHandles`.
   Each is one primary-key lookup.
4. **The fence-check open uses `migrate=False`** (report-only), so nothing is written to the
   old database before the fence check. The holder's acquire (step 6) already opened that
   database for writing, which migrates, so it is current. An older file would raise
   `MigrationPending`.
5. **`location_kind = home` only for a direct child of `<data home>/corpora/`**, else
   `external`. The plan says "under `<data home>/corpora/`". Rediscovery (STO-033) scans
   direct children only, and restore builds `corpora/<corpus_id>.r<n>/`.
6. `set_corpus_path` keeps the record's `state` as it was. A `missing` corpus becomes `active`
   at the next `get_corpus`, as STO-016 already does.
7. `notice._open_store(record, cfg)` is a module-level seam that the tests replace to count
   and capture opened stores.

## Open points

1. **Pre-existing M0 behaviour, found while testing (not fixed; not mine).** Opening a
   read-only `registry.db` (STO-034) creates `registry.db-wal` and `registry.db-shm` with the
   file's read-only mode. Once the main file is writable again, every registry write fails
   with `sqlite3.OperationalError: attempt to write a readonly database` until those siblings
   are made writable. I reproduced it with `create_corpus`, a read-only window and
   `set_state`. The test restores the siblings' modes (`_writable_again`). The coordinator may
   want a requirement for this.
2. The case "old database cannot be written at the last step" is implemented as the plan says
   (raised; the registry already names the new path) but not given its own test. A
   reasonable test would make A's `corpus.db` read-only after the fence check.
3. The P4 result cache should register a drop on `on_relocated` as well as on `on_change`. The
   watch forgets a corpus on relocation, so the first check at the new path is a first sight
   and calls no `on_change`.
4. A store of a thread that never reads again stays open until that thread calls `close()`.
   On Windows this can hold the old directory open, so OPS-161 step 10 removal retries and
   leaves a leftover. P4's thread model decides whether this matters.

## Commands and results

All runs were on the final code, with a `timeout` and the exit status printed.

| Command | Result |
|---|---|
| `uv run pytest tests/storage/test_notice.py` | 13 passed |
| `uv run pytest tests/storage/test_notice.py tests/storage/test_registry.py tests/storage/test_vecfile.py tests/storage/test_epoch.py` | 92 passed, exit 0 (run before the last two tests were added) |
| `uv run pytest` (Python 3.13, whole suite) | 1665 passed, 3 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest` (whole suite) | 1666 passed, 3 deselected, exit 0 |
| `uv run ruff check` | All checks passed, exit 0 |
| `uv run ruff format --check` | 242 files already formatted, exit 0 |

The two whole-suite counts differ by one because other agents were adding tests in the
shared tree between the runs; neither run had a failure. An earlier whole-suite run
collected-errored on another agent's in-progress `tests/storage/test_usage.py` (Task 24,
`usage.py` not yet written); by the final runs that file collected and passed.
