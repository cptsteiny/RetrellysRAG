# M1 P1 fix batch FB-6: review R5 (lease and approvals)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Tasks 8 and 12. Review:
`docs/plans/reviews/m1-p1-r5-lease-approvals.md`, findings R5-F1 to R5-F5 (audit: fix now).
Not committed.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/lease.py` | F1: `LeaseLost` from an `on_acquire` or step-3 `on_os_lock` hook gives the lease up (`_mark_lost`, through `_free_lock`) and `try_acquire` returns `held_elsewhere`. F2: the heartbeat's late lock take runs under the loop's error rules; inside the mutex, a lock owned without a committed `holds_os_lock` is freed again before the error reaches the loop. F4: `_heartbeat_loop` wraps the loop (now `_beat_until_stopped`) and, when it ends with the hold lost, calls `_mark_lost` once more after the mutex is free. Module and `on_acquire` docstrings updated |
| `tests/storage/test_lease_os_lock_retry.py` | Case (c) of `test_file_write_functions_follow_the_hook_outcome__STO_343` now expects `held_elsewhere` (for `on_os_lock` and `on_acquire`); four new tests (five with the parameter) |
| `tests/storage/test_lease_released_at.py` | New test for F3 |
| `tests/storage/test_approvals.py` | F5: the boundary instant added to `test_expired_request_cannot_be_approved__STO_032` |

`storage/approvals.py` is unchanged (F5 is a test gap only).

## Requirements covered by passing tests

| Finding | Requirement | Test |
|---|---|---|
| R5-F1 | STO-195, spec 02 section 12 step 6 | `test_lease_lost_from_an_acquire_hook_keeps_the_worker_running__STO_195[on_os_lock]`, `[on_acquire]` (the reviewer's probe: `run_worker` on a thread, a hook that raises `LeaseLost` once; the loop keeps running and runs the queued job at the next acquire); `test_file_write_functions_follow_the_hook_outcome__STO_343` case (c) |
| R5-F2 | STO-111, section 12 Heartbeat, plan error boundary "Heartbeat-time lock try" | `test_lock_try_error_keeps_the_heartbeat_and_retries__STO_111` (`OsLock.try_acquire` raises `OSError(EMFILE)` at every beat: three tries, heartbeats continue, warning names the corpus; once the error stops and the owner dies, a later beat takes the lock); `test_lock_error_after_the_take_frees_the_lock_and_retries__STO_111` (flag write `STO_DB_BUSY`, then the free raises `OSError(EIO)` once: the lock is freed again through `before_lock_release`, the heartbeat lives, the next beat takes and records it) |
| R5-F3 | STO-342 ("still that old") | `test_step_5_rechecks_the_released_at_age__STO_342` (seam in `_corpus_values` re-releases the row with a fresh `released_at` and generation + 1 between step 4 and step 5: `held_elsewhere`, row unchanged) |
| R5-F4 | STO-195, section 12 Heartbeat ("so an idle holder does not keep `worker.lock`") | `test_loss_found_just_after_the_flag_write_still_frees_the_lock__STO_195` (seam on the `os lock taken` log call, inside the heartbeat's mutex after confirmation: another thread runs `_mark_lost` and is joined; the lock is still held at that point; then the lock is freed within 5 s, an outside probe takes it, the release hook saw enter (marked, locked) and exit (freed), the row is released) |
| R5-F5 | STO-032, OPS-084 | `test_expired_request_cannot_be_approved__STO_032`: at exactly `requested_at + ttl` a second request is `pending` by `effective_state` and `decide` approves it |

## Red runs

Scratch worktree `git worktree add --detach <scratchpad>/fb6-red HEAD` (HEAD `2c5dec7`; the
lease, approvals and their tests are unchanged since `fffed32`), the new test files copied in,
removed afterwards.

F1, F2, F4 on HEAD's code (`-k "keeps_the_worker_running or lock_try_error or
lock_error_after_the_take or loss_found_just_after or follow_the_hook_outcome"`):

```
E           retrellysrag.storage.corpus.LeaseLost: fenced
E       AssertionError: LeaseLost('fenced during the hook')
E       assert LeaseLost('fenced during the hook') is None
E       AssertionError: LeaseLost('fenced during the hook')
E               AssertionError: timed out after 20 s waiting for three lock tries, one per heartbeat
E               AssertionError: timed out after 15 s waiting for holds_os_lock = 1
E               AssertionError: timed out after 5 s waiting for worker.lock freed
FAILED tests/storage/test_lease_os_lock_retry.py::test_file_write_functions_follow_the_hook_outcome__STO_343
FAILED tests/storage/test_lease_os_lock_retry.py::test_lease_lost_from_an_acquire_hook_keeps_the_worker_running__STO_195[on_os_lock]
FAILED tests/storage/test_lease_os_lock_retry.py::test_lease_lost_from_an_acquire_hook_keeps_the_worker_running__STO_195[on_acquire]
FAILED tests/storage/test_lease_os_lock_retry.py::test_lock_try_error_keeps_the_heartbeat_and_retries__STO_111
FAILED tests/storage/test_lease_os_lock_retry.py::test_lock_error_after_the_take_frees_the_lock_and_retries__STO_111
FAILED tests/storage/test_lease_os_lock_retry.py::test_loss_found_just_after_the_flag_write_still_frees_the_lock__STO_195
6 failed, 15 deselected, 2 warnings in 56.67s
```

F3 and F5 cover correct code, so they are shown against the reviewer's mutants. On HEAD both
pass (`2 passed in 6.92s`). With step 5's re-check as `self._lapsed(row.heartbeat_at)`
(`lease.py`) and `decide`'s `requested_at > ?` (`approvals.py`), in the worktree only:

```
E       AssertionError: assert AcquireResult...generation=4)) == AcquireResult...', token=None)
E           state: 'acquired' != 'held_elsewhere'
E       AssertionError: assert False
E        +  where False = decide(<...SqliteRegistry...>, 'ap_...', to='approved', by='cli', now='2026-12-05T07:43:48.083Z', ttl_hours=72)
FAILED tests/storage/test_lease_released_at.py::test_step_5_rechecks_the_released_at_age__STO_342
FAILED tests/storage/test_approvals.py::test_expired_request_cannot_be_approved__STO_032
2 failed in 6.95s
```

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the four files | All checks passed, exit 0 |
| `uv run ruff format` on the four files | 4 files left unchanged, exit 0 |
| `timeout 900 uv run pytest -q tests/storage/test_lease_os_lock_retry.py -k "<the six above> or corrupt_database"` (with the fix) | 7 passed, exit 0 |
| `timeout 1500 uv run pytest -q tests/storage/test_lease.py tests/storage/test_lease_os_lock_retry.py tests/storage/test_lease_released_at.py tests/storage/test_worker.py tests/storage/test_approvals.py` (3.13) | 87 passed in 333.56 s, exit 0 |
| `timeout 1500 uv run --isolated --python 3.12 pytest -q` (same files) | 87 passed in 333.41 s, exit 0 |

Other agents work in the tree, so only these files were run; the whole suite is the
coordinator's.

## Error classes at the changed boundaries

| Boundary | Error | Class |
|---|---|---|
| `on_acquire` hook, or `on_os_lock` hook at a step-3 acquire | `LeaseLost` | the lease is given up (Release update, `worker.lock` freed through `_free_lock`); `try_acquire` returns `held_elsewhere`; the caller retries at its next election poll |
| same | `STO_DB_CORRUPT` | unchanged: the lease is given back and the error raised (halt, STO-288) |
| same | any other error | unchanged for `on_acquire` (given back, raised); an `on_os_lock` failure keeps the lease (logged, retried at the next runner call) |
| `on_os_lock` hook from a runner call (`run_due_os_lock_hooks`) | `LeaseLost` | unchanged: given up and raised to the runner (its `_lost` path) |
| Heartbeat late lock take | `OSError`, `sqlite3.Error`, `RagError` from the try or from a free | retry: logged at warning (`os lock try failed`), a lock owned without committed `holds_os_lock` freed under the mutex, the heartbeat goes on, the next beat tries again |
| Heartbeat loop end with the hold lost | the give-up's free raising `OSError` | logged at warning (`lost lease not given up by the heartbeat`); the next write or release of the lease gives it up |

## Deviations and assumptions

1. **F1 uses `_mark_lost` for `on_acquire` too.** Before, an `on_acquire` `LeaseLost` went to
   `_release_held` (no lost flag) and was re-raised. Now both hook routes call `_mark_lost`, so
   the hold is recorded lost (`lease.lost(token)` true, warning logged) and the Release update
   and `_free_lock` run through `_drop`, the same as step 6's own `LeaseLost`. STO-195: "A
   holder that finds `LeaseLost` by any route ... rolls back, stops its heartbeat, runs the
   Release registry update, releases `worker.lock`, logs at warning and starts no new unit."
   The heartbeat thread is stopped, not joined, as on step 6's route.
2. **F2's free covers the "lock just taken" case under the mutex,** not in the loop: freeing
   outside the mutex could race a concurrent `release()` of the same hold. When the free itself
   fails twice, the error is logged by the loop and the hold keeps the unconfirmed lock
   (`os_lock_held` stays false because `lock_confirmed` is false) until its next release or
   give-up, which calls `_free_lock` again. No test covers a free that fails twice.
3. **F4 is fixed at every exit of the heartbeat loop, not only after `_take_lock_late`.** The
   loop body moved to `_beat_until_stopped`; `_heartbeat_loop` calls `_mark_lost(held)` in a
   `finally` when the hold is lost. It never waits for the mutex, so `release()` joining the
   thread while holding the mutex cannot deadlock; a second call is a no-op (`_drop` runs once).
   This also covers a loss found by another thread while the heartbeat held the mutex for a
   failed beat or a skipped take (the reviewer's "after a failed beat").
4. **F3's seam simulates the other process with SQL** (holder null, generation + 1, fresh
   `released_at`), not a child, so the interleaving is deterministic.
5. **Test of F4 patches `lease_module.log.info`** (instance attribute, undone by
   `monkeypatch`) as the seam: the `os lock taken` line is the only call inside the confirmed
   window. A later change that moves or removes that log line will make the test fail loudly
   (`timed out ... the lock taken at a heartbeat`), not pass silently.

## Not done

Nothing of F1 to F5 is open. R5-F6 to F8 are for Task 18's brief (coordinator's audit), not
this batch.
