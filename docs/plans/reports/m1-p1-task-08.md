# M1 P1 Task 8: Lease after a takeover from a stalled holder, and the OS-lock retry

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 8 (STO-342; choice 2's
heartbeat-time lock take; the conditional `holds_os_lock` write, SR-8; `before_lock_release`
on every path that frees `worker.lock`, SR-23; the runner-side due flag and
`run_due_os_lock_hooks`, RR-4; `REGISTRY_VERSION_NEEDED`, SR-11). Not committed (the
coordinator commits).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/lease.py` | STO-342 (`released_at` written at Release, read at steps 4 and 5); choice 2 (`on_os_lock`, the heartbeat-time take, `_mark_holds_os_lock`, the due flag); `os_lock_held`, `os_lock_checks_due`, `file_writes_allowed`, `run_due_os_lock_hooks`, `before_lock_release`, `REGISTRY_VERSION_NEEDED`; `_free_lock` on every hold's freeing path |
| `tests/storage/test_lease_released_at.py` | new: 6 test functions |
| `tests/storage/test_lease_os_lock_retry.py` | new: 12 test functions (14 cases) |

No other file was touched. `tests/support/lease_holder.py`, `lock_proc.py` and `procs.py` are
used as they are.

## Requirements covered by passing tests

| ID | Tests |
|---|---|
| STO-342 | `test_release_writes_released_at__STO_342`, `test_takeover_after_clean_exit_of_a_stalled_holders_successor__STO_342`, `test_step_5_rechecks_a_released_row__STO_342`, `test_released_row_without_released_at_stays_held__STO_342`, `test_released_row_newer_than_lapse_is_not_taken__STO_342`, `test_lease_refused_on_a_registry_below_its_version__STO_342` (SR-11), `test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343`, `test_released_row_takeover_also_retries_the_lock__STO_342__STO_343`, `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342` |
| STO-343 (the lease part: the lock retry, the hooks, the lock never freed before the hooks) | `test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343`, `test_released_row_takeover_also_retries_the_lock__STO_342__STO_343`, `test_holder_with_the_lock_runs_os_lock_hooks_once_at_acquire__STO_343`, `test_hooks_never_run_while_another_process_holds_the_lock__STO_343`, `test_file_write_functions_follow_the_hook_outcome__STO_343`, `test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343`, `test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343`, `test_os_lock_hook_corrupt_database_is_raised__STO_343` |
| STO-111 (the lease part: the late `holds_os_lock` write, the heartbeat that runs no check) | `test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111` (STO-111's test sentence "a late `holds_os_lock` update made after a further takeover changes no row and frees `worker.lock`"), `test_heartbeat_thread_runs_no_file_check__STO_111`, `test_flag_write_failure_frees_the_lock_and_retries__STO_111` (busy, readonly, sqlite) |

STO-343's own test sentence (a holder stalled between its fence check and the file write)
and STO-111's vector-file sentences are Tasks 18, 21 and 22; this task supplies the lease
primitives they use.

## Red run (step 1)

Both new files were copied into a scratch worktree at `HEAD` (commit `ac22b36`, which has
Task 4's registry migration with `worker_leases.released_at`):
`git worktree add --detach <scratchpad>/t8red HEAD`, then
`timeout 1500 uv run pytest -p no:cacheprovider tests/storage/test_lease_released_at.py tests/storage/test_lease_os_lock_retry.py -q --timeout 200 -rf`.
The module functions are reached as `lease_module.<name>`, so each test fails on its own
instead of the whole file failing to import.

```
test_release_writes_released_at__STO_342
>       assert isinstance(released, str) and UTC_TEXT.fullmatch(released)  # master section 5
E       assert (False)
E        +  where False = isinstance(None, str)

test_takeover_after_clean_exit_..., test_step_5_rechecks_a_released_row,
test_released_row_newer_than_lapse_is_not_taken   (in the helper, after B's clean release)
>       assert row["released_at"] is not None
E       assert None is not None

test_lease_refused_on_a_registry_below_its_version__STO_342
E               AssertionError: assert 'STO_REGISTRY_READONLY' == 'STO_SCHEMA_TOO_NEW'

every test of test_lease_os_lock_retry.py but the last
E           AttributeError: 'WorkerLease' object has no attribute 'on_os_lock'

test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343
E       AttributeError: module 'retrellysrag.storage.lease' has no attribute 'before_lock_release'

15 failed, 1 passed in 23.32s
```

The two tests added after that run (see Deviations, item 6) were red-run the same way:

```
FAILED ...::test_flag_write_failure_frees_the_lock_and_retries__STO_111[busy]
FAILED ...::test_flag_write_failure_frees_the_lock_and_retries__STO_111[readonly]
FAILED ...::test_flag_write_failure_frees_the_lock_and_retries__STO_111[sqlite]
FAILED ...::test_os_lock_hook_corrupt_database_is_raised__STO_343
E           AttributeError: 'WorkerLease' object has no attribute 'on_os_lock'
4 failed, 10 deselected in 0.72s
```

The one test that passes on `HEAD`, `test_released_row_without_released_at_stays_held__STO_342`,
checks behaviour M0 already has (a released row with no `released_at` stays held) and the new
rule must keep, so it cannot be red on the old code. To show it and the key concurrency tests
have teeth, a mutation check: each mutant below is the new `lease.py` with one rule broken,
copied into the scratch worktree and run against the test that guards the rule.

| Mutant | Test | Result |
|---|---|---|
| m1: a null `released_at` counts as old (`_takeable` returns `self._lapsed(row.released_at)`) | `test_released_row_without_released_at_stays_held__STO_342` | failed: `AcquireResult(state='acquired', ...generation=2) != AcquireResult('held_elsewhere', None)` |
| m2: the flag write is unconditional (`WHERE corpus_uid = ?` only, SR-8) | `test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111` | failed: `assert 1 == 0` (D's row marked) |
| m3: `_free_lock` frees the lock before entering the hooks | `test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343` | failed: `[('enter', False, False)] == [('enter', False, True)]` |
| m4: the heartbeat thread runs the `on_os_lock` list itself after the take (RR-4) | `test_heartbeat_thread_runs_no_file_check__STO_111` | failed: `timed out after 15 s waiting for the due flag` |
| m5: a failed flag write keeps the lock (no `_free_lock`) | `test_flag_write_failure_frees_the_lock_and_retries__STO_111[busy]` | failed: `timed out after 15 s waiting for holds_os_lock = 1` |
| m6: `STO_DB_CORRUPT` from a hook treated as an ordinary check failure | `test_os_lock_hook_corrupt_database_is_raised__STO_343` | failed: `DID NOT RAISE RagError` |

The worktree's `lease.py` was put back to `HEAD` after each mutant, inside the scratch
worktree only (once with `git -C <scratch worktree> checkout -- <lease.py>`, later with
`git show HEAD:<path> >`; never in the shared tree), and the worktree was removed at the end
(`git worktree remove --force <scratchpad>/t8red`).

## What was built (`storage/lease.py`)

**STO-342.** `_release_row` sets `released_at = to_utc_text(_wall_now())` in the same `UPDATE`
and under the same `WHERE` as M0, so a release that matches no row writes nothing.
`_SELECT_ROW` and `_Row` gain `released_at`. One predicate, `_takeable(row)`, is used at step 4
(outside a transaction) and again inside step 5's `BEGIN IMMEDIATE`: a row with a holder counts
when its heartbeat is older than `lapse_s` (M0); a row without a holder counts only when
`released_at` is not null and older than `lapse_s`, measured with `_age` on the UTC wall clock
(STO-198). Step 5's write is M0's (`holds_os_lock = 0`, `g` as step 3); the takeover log line
gives the released row's generation as `old_generation`. Step 3 is unchanged and does not clear
`released_at`.

**Choice 2.** `WorkerLease.on_os_lock` sits beside `on_acquire`. A step-3 holder runs
`on_acquire`, then `on_os_lock` (due flag set first), on the thread that called `try_acquire`,
before it returns. A step-5 holder runs only `on_acquire`. Its heartbeat thread, after each
successful beat, takes the lease's mutex without waiting (busy: skip this beat), skips when
`lock.held` (this process already holds it through another hold), and tries `worker.lock`
without waiting. Taken: the hold records that it owns the lock (`has_lock`, so every freeing
path frees it), then `_mark_holds_os_lock` runs one `BEGIN IMMEDIATE` conditional
`UPDATE ... SET holds_os_lock = 1 WHERE corpus_uid = ? AND holder_id = ? AND generation = ?`.
One row: `lock_confirmed` and the due flag are set, `os lock taken` is logged at info, and the
heartbeat thread does nothing more. Zero rows: `_mark_lost` gives the lease up (this thread owns
the mutex, so the drop runs at once) and `_drop` frees the lock through `_free_lock`. An error:
`_free_lock` frees the lock again and the next beat retries.

**Module functions.** A process-wide map from `(corpus_uid, holder_id, generation)` to
`(WorkerLease, _Held)`, with one lock (`_holds_lock`) that also guards every flag the functions
read. `os_lock_held`: the hold is live (not lost, released or dropped), owns the lock, and
`holds_os_lock = 1` is committed for it. `os_lock_checks_due`: that and the due flag.
`file_writes_allowed`: that and every `on_os_lock` hook returned since the take.
`run_due_os_lock_hooks`: when the flag is set, runs the holder's `on_os_lock` list in order on
the calling thread; when all return, sets `files_ok` and clears the flag (both under
`_holds_lock`, re-checking the hold is still live); returns `file_writes_allowed`. A token this
process does not hold, of an older generation, or of a lease found lost, gives False.

**Freeing `worker.lock` (SR-23).** `release`, `_drop` (from any thread: the heartbeat, the
verifier, the fence's lost handler, step 1 of a later acquire), the give-up after
`STO_DB_CORRUPT` (the worker's `_halt` reaches `release`), the failed `on_acquire` give-back and
the failed flag write all end in `_free_lock`. Before it, the caller marks the hold (`lost` by
`_mark_lost`, or `released` and `dropped` in `_release_held`, under `_holds_lock`); `_free_lock`
also clears `lock_confirmed` first. Then each `before_lock_release` hook is called with the token
and entered, the lock released, and the hooks exited in reverse order. A hook that raises on
entry or exit is logged at warning with its name and the corpus; the lock is freed anyway.
`_holds_lock` is never held while a hook runs. A hold that does not own the lock frees nothing
and runs no hook. The two refusals inside steps 2 and 3, before any hold or token exists,
release the lock directly as in M0 (Deviations, item 3).

**SR-11.** `REGISTRY_VERSION_NEEDED = 2`; `try_acquire`, `release`, `request_yield` and `status`
call `registry.require_version(REGISTRY_VERSION_NEEDED)` first.

## Check-then-act windows and how each is closed

| # | Window | Closed by | Test |
|---|---|---|---|
| 1 | Step 4 reads the released row outside a transaction; another process takes it before step 5 writes | Step 5 re-evaluates `_takeable` on the row re-read inside its `BEGIN IMMEDIATE` | `test_step_5_rechecks_a_released_row__STO_342` (D wins in the seam before C's transaction; C returns `held_elsewhere`, generation 3 issued once) |
| 2 | Heartbeat: `lock.held` checked, then `lock.try_acquire()` | Within one `WorkerLease`: the lease mutex, held by every `try_acquire` and `release`, is taken (without waiting) around both. Across two `WorkerLease` objects of one process: not closed; one `WorkerLease` per process is the rule (spec 02 section 18, R-30), as in M0 | not tested (rule) |
| 3 | Lock taken, then the flag write; a successor takes the row in between | The conditional `UPDATE` (SR-8): zero rows is `LeaseLost`, and the lock is freed through `_free_lock` | `test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111`, mutant m2 |
| 4 | Lock taken and the flag write committed; another thread found the lease lost meanwhile and could not take the mutex to drop it | After the commit, liveness is re-checked under `_holds_lock`; when lost, the heartbeat thread (owning the mutex) drops the hold itself, freeing the lock. `lock_confirmed` is set only on a live hold, so `os_lock_held` never turns true for a lost one | not tested directly (the interleaving needs a seam inside the 3 statements); the code path is the same `_drop` the other tests use |
| 5 | The flag set, the hooks run, the lease lost before `files_ok` is set | `files_ok` and the flag change only under `_holds_lock` after re-checking the hold is live and confirmed; `file_writes_allowed` also needs `os_lock_held` | `test_file_write_functions_follow_the_hook_outcome__STO_343` part (d) |
| 6 | A writer re-checks `os_lock_held`, then mutates; the lock is freed in between | The mark precedes the hooks; Task 18's hook takes the file-write lock, so a free waits for the one step a writer under that lock is in, and a writer entering later sees False. `_holds_lock` is not held during the hooks, so a writer's re-check never deadlocks with a free | `test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343` (heartbeat `_drop`, `release`, a raising hook, `_halt`, a fence refusal), mutant m3 |
| 7 | Two threads call `run_due_os_lock_hooks` at once, or a hook calls it back (Task 18's write guard inside `vector_file_checks`) | A per-hold `hooks_guard` taken without waiting: the second call does not run the list and returns `file_writes_allowed` (False) | not tested (Deviations, item 2) |
| 8 | The heartbeat take races this lease's own `try_acquire` (step 6) or `release` | The take needs the lease mutex without waiting; `try_acquire` and `release` hold it throughout, so a take never interleaves with step 6 or with Release; a skipped beat retries a second later | indirectly: every step-5 test |
| 9 | Release: the row is released before `worker.lock` is freed; another process runs steps 2 to 5 in between | Step 2 fails (lock held), and the row's `released_at` is fresh, so step 4 returns `held_elsewhere` for `lapse_s` | `test_released_row_newer_than_lapse_is_not_taken__STO_342` |

## Error classes tested

| Boundary | Error | Class | Test |
|---|---|---|---|
| Step 4, released row | `released_at` null | `held_elsewhere`, retried at the next poll | `test_released_row_without_released_at_stays_held__STO_342` |
| Step 4, released row | `released_at` not older than `lapse_s` | `held_elsewhere`, retried | `test_released_row_newer_than_lapse_is_not_taken__STO_342`; the first try of the takeover test |
| Step 5 re-check | the row taken meanwhile | `held_elsewhere` | `test_step_5_rechecks_a_released_row__STO_342` |
| Lease operation on an older registry | registry version 1 | `STO_SCHEMA_TOO_NEW`, nothing read or written | `test_lease_refused_on_a_registry_below_its_version__STO_342` |
| Heartbeat lock try | lock held by another process | retry at the next heartbeat | `test_hooks_never_run_while_another_process_holds_the_lock__STO_343`, the first phase of `test_step_5_holder_takes_the_lock_...` |
| Heartbeat flag write | `STO_DB_BUSY`, `STO_REGISTRY_READONLY`, `sqlite3.OperationalError` | the lock freed (through the hooks), the lease kept, retried at the next beat | `test_flag_write_failure_frees_the_lock_and_retries__STO_111[busy/readonly/sqlite]`, mutant m5 |
| Heartbeat flag write | zero rows | `LeaseLost`: lock freed, lease given up | `test_late_flag_write_...__STO_111`; `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342` (the beat or the flag write finds no row) |
| `on_os_lock` hook | any other error (runner call or step 3) | logged at warning naming the hook and corpus; lease kept; flag set; writes disallowed; retried at the next runner call | `test_file_write_functions_follow_the_hook_outcome__STO_343` (a), (b) |
| `on_os_lock` hook | `LeaseLost` (step 3; runner call with a refused fenced write) | the lease given up, `LeaseLost` raised | same test (c), (d) |
| `on_os_lock` hook | `STO_DB_CORRUPT` | raised; at step 3 the lease is given back first; from a runner call the flag stays set and the caller halts | `test_os_lock_hook_corrupt_database_is_raised__STO_343`, mutant m6 |
| `before_lock_release` hook | raises on entry, or on exit | one warning naming the hook; the lock freed | `test_before_lock_release_...__STO_343` (3) |
| Lock freed during a file mutation | the lease lost while a writer is inside the write lock | the free waits for the hook (the stand-in blocks; a `lock_proc` child cannot take the lock for `3 * heartbeat_s`) | `test_before_lock_release_...__STO_343` (1), (2) |

## Commands run and results

| Command | Result |
|---|---|
| Red run (above) on `HEAD` in the scratch worktree | 15 failed, 1 passed; then 4 failed (the two added tests) |
| Mutants m1 to m6 (above) in the scratch worktree | each failed its guarding test |
| `timeout 1500 uv run pytest -p no:cacheprovider tests/storage/test_lease_released_at.py tests/storage/test_lease_os_lock_retry.py -q --timeout 300 -rf --durations=20` (3.13) | 15 passed, 1 failed: `test_file_write_functions_follow_the_hook_outcome__STO_343`, whose hook used a store opened on the test thread from the runner thread (`sqlite3.ProgrammingError`, logged as a check failure and retried). Fixed in the test (the hook opens its own store); rerun: 2 passed |
| `timeout 1800 uv run pytest -p no:cacheprovider tests/storage/test_lease.py tests/storage/test_lease_released_at.py tests/storage/test_lease_os_lock_retry.py tests/storage/test_worker.py tests/storage/test_multiprocess.py tests/storage/test_jobs.py tests/storage/test_slots.py tests/storage/test_maintenance.py tests/storage/test_copy.py tests/storage/test_protocols.py tests/storage/test_reopen_after_crash.py tests/storage/test_schema.py tests/config/test_takes_effect.py tests/platform/test_durable.py tests/docs/test_policy.py -q --timeout 300 -rf` (3.13; every test file that uses the lease, the worker or the lease children) | 291 passed in 312.63 s, exit 0 |
| `timeout 400 uv run pytest -p no:cacheprovider tests/storage/test_lease_os_lock_retry.py -k "flag_write_failure or corrupt_database_is_raised" -q --timeout 120` (3.13; the two tests added after the run above) | 4 passed, exit 0 |
| `timeout 2400 uv run --isolated --python 3.12 pytest -p no:cacheprovider` with the same file list, `-q --timeout 300 -rf` (3.12, the two added tests included) | 295 passed in 323.05 s, exit 0 |
| `uv run ruff check src/retrellysrag/storage/lease.py tests/storage/test_lease_released_at.py tests/storage/test_lease_os_lock_retry.py`; the same with `uv run ruff format --check` | All checks passed (exit 0); 3 files already formatted (exit 0) |
| After HEAD moved to `25cf47c` (FB-1 and Task 17 committed; `lease.py` untouched by them): `timeout 1200 uv run pytest -p no:cacheprovider tests/storage/test_lease.py tests/storage/test_lease_released_at.py tests/storage/test_lease_os_lock_retry.py -q --timeout 300 -rf` (3.13) | 44 passed in 215.42 s, exit 0 |

Other agents were working in the tree (Tasks 6, 16 and a fix batch on `migrate.py`,
`corpus.py`, `sqlite.py`, `config/process.py`), so the whole suite was not run; the coordinator
runs it before the commit. The runs above used their uncommitted files as they stood.

## Deviations and assumptions

1. **`LeaseLost` from an `on_os_lock` hook at a step-3 acquire is raised out of `try_acquire`**,
   after the lease is given up. Plan Task 8: "only `LeaseLost` and `STO_DB_CORRUPT` propagate
   (give the lease up; halt)". This matches M0's rule for `on_acquire` (any exception: give
   back, re-raise), not M0's step-6 rule (`LeaseLost` there returns `held_elsewhere`). Note for
   Task 21: the M0 worker's `run` loop catches only `RagError` from `_step`, so a `LeaseLost`
   out of `try_acquire` (possible today from an `on_acquire` hook too) would end the worker
   thread. Task 21, which registers the first real `on_os_lock` hook and changes `worker.py`,
   should catch it around the acquire, or the coordinator may prefer `held_elsewhere` here.
2. **A nested or concurrent `run_due_os_lock_hooks` call does not run the list and returns
   False.** The plan is silent. A per-hold guard taken without waiting prevents a second thread
   from running the list at the same time, and prevents unbounded recursion when a hook calls
   `run_due_os_lock_hooks` (plan: "Task 18's write guard calls it before the first vector-file
   write"). Consequence for Task 18: inside `vector_file_checks` (an `on_os_lock` hook) the
   write guard sees `file_writes_allowed` False; the checks' own writes must test
   `os_lock_held` (the plan already says "a writer re-checks `os_lock_held`"). Stated in the
   docstrings.
3. **The two refusals inside steps 2 and 3 do not go through `_free_lock`.** Plan: "Every path
   that frees `worker.lock` (`release`, `_drop` from any thread, ..., the give-up of a lost
   lease, and the give-up after `STO_DB_CORRUPT`) goes through one private `_free_lock`". Every
   listed path does. Steps 2 and 3 hold the lock only around step 3's registry transaction,
   before any hold or token exists, so no writer can have `os_lock_held` true for it and a hook
   could not be given a token; they release it directly as M0 does. The heartbeat's failed
   flag write, which the plan does not list, does go through `_free_lock`.
4. **`_Held` fields.** The plan: "`_Held` gains `has_lock`, `files_ok` and `checks_due`". M0's
   `holds_os_lock` field became `has_lock` (owns the lock; `_free_lock` frees it), and
   `lock_confirmed`, `released` and `hooks_guard` were added. `lock_confirmed` is needed because
   between the heartbeat's take and its flag write's commit the hold owns the lock (every path
   must free it) while `os_lock_held` must stay false (plan: "`holds_os_lock = 1` is
   committed").
5. **`require_version` on every lease operation**, as the plan says ("Every lease operation
   first calls `registry.require_version(REGISTRY_VERSION_NEEDED)`"): `try_acquire`, `release`,
   `request_yield` and `status`. On an older read-only registry `status` is therefore refused
   with `STO_SCHEMA_TOO_NEW` rather than showing the M0 columns. The heartbeat, the verifier
   and the flag write do not call it: they run only inside a hold that passed `try_acquire`,
   and the registry's version is read once at open.
6. **Tests beyond the plan's list.** `test_flag_write_failure_frees_the_lock_and_retries__STO_111`
   (three error classes) and `test_os_lock_hook_corrupt_database_is_raised__STO_343` cover two
   rows of the plan's error boundary text that none of the planned tests exercise (implementer
   rule: test each class). `test_lease_refused_on_a_registry_below_its_version__STO_342` covers
   SR-11 for the lease.
7. **Test (2) of `test_before_lock_release_...`** calls `release()` on a helper thread
   (`test-release`), not the test thread: the stand-in hook blocks on entry until the test sets
   its event, so the test thread must stay free to probe and let it go. The path is the same
   `release()`.
8. **Order "mark, hook entered, lock freed, hook exited"** is observed through the hook: at
   entry `os_lock_held(token)` is False (marked) and this process's `lock_for(path).held` is
   True (not yet freed); at exit `held` is False (freed).
9. **`os_lock_held` reads memory only**; it does not apply STO-198's age test or renew. STO-198
   asks that the vector-file writes renew before writing and repeat the check under the file-write
   lock; Task 18's write guard combines `os_lock_held` with the corpus store's lease check (the
   verifier, which renews), as the plan's Task 18 describes.
10. **Log wording.** The new info line is `os lock taken: ...`, and no new warning contains
    "lost", "taken over", "acquired" or "released", so M0's log-count test
    (`test_lease_and_storage_logging__STO_289`) keeps its meaning.
11. **Release joins the heartbeat thread under the mutex as in M0.** When the heartbeat thread
    is giving a lost lease up and waits in a `before_lock_release` hook, `release` and
    `try_acquire` of the same `WorkerLease` wait for the mutex until the hook returns (bounded
    by Task 18's one mutation step). A writer that calls `release()` while it holds Task 18's
    file-write lock would deadlock with that hook; Task 18 must not do that (or must make its
    lock reentrant for that thread).

## What only CI on Windows and Linux can confirm

- Windows: that `worker.lock` (`LockFileEx` through `filelock`) is free for the heartbeat's
  non-waiting try as soon as `stop` has ended the killed holder's whole tree (launcher and
  interpreter); that `suspend_tree` and `resume_tree` stall and restart both processes; the
  `lock_proc hold` probe's 10 ms polling on a 2- or 3-core runner; `read_only_file` on the M0
  registry; and the 1 s heartbeat, 3 s lapse margins under a loaded runner.
- Linux: the same tests on `flock` and CI timing; the local runs were macOS only, on 3.13 and
  3.12.
- The new tests take about 2.5 minutes together locally; all but three short ones are marked
  `slow` with their own timeouts.

## Not done

Nothing in Task 8's list is left. The worker's calls of `run_due_os_lock_hooks` and the claim's
kinds (Task 21), Task 18's `before_lock_release` hook and write guard, and the vector-file test
sentences of STO-111 and STO-343 are later tasks by the plan.
