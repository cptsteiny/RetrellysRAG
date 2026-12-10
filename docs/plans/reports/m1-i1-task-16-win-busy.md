# M1 I1 Task 16: the Windows 3.12 `STO_DB_BUSY` of a stalled-owner test

Task: a CI-only failure in M1 phase I1 Task 16 (plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`,
RDM-224). CI run 48474251627, job Windows Python 3.12 (474 s against about 300 s normally):
`tests/storage/test_lease_os_lock_retry.py::test_released_row_takeover_also_retries_the_lock__STO_342__STO_343`
failed at line 353, `b.ask("acquire_wait 25")`, child B ending with `STO_DB_BUSY` from step 5
(`_take_lapsed` -> `lease.takeover` -> `write_txn` -> `BEGIN IMMEDIATE`: `database is locked`).

## Cause

The test-side kit suspended the stalled owner A while A was inside its heartbeat's
`registry.db` write transaction. A then kept the registry's write lock for as long as it was
suspended, and B's step-5 `BEGIN IMMEDIATE` waited out the whole busy budget of STO-055 and
raised `STO_DB_BUSY`. Production code does what the spec says. The test's setup broke the
scenario's premise, which is a stalled owner holding `worker.lock` but no database write.

| Question | Answer |
|---|---|
| Who held the write lock when B began | A, the suspended stalled owner. Three things show it. (1) The CI log: the last progress line before the failure is at 04:50:50 and the failure at 04:53:03, about 133 s. That is STO-055's busy budget (4 x 30 s plus the retry delays) plus the child start: the lock was held for the whole wait, not briefly. (2) The reproduction below fails the same way in 133 s. (3) A diagnostic in the scratch run probed `registry.db` while A was suspended, then again after resuming A. It found the lock held while A was suspended and free once A had been resumed and committed. No other writer existed then: B had not started, and the test process holds no lease in this test. |
| How A came to be inside a write | `try_acquire` starts the heartbeat thread before step 6 (`src/retrellysrag/storage/lease.py`, `try_acquire`; spec 02 section 12, step 6). Each beat (`_beat`) is one registry write transaction, `heartbeat_s` = 1 s in tests. `stalled_owner()` and every `Child.suspend()` called `suspend_tree` at once after reading A's answer. On a loaded runner, step 6, then the test's read of the answer and the `psutil` walk of A's process tree (the launcher first, the interpreter after it on Windows), can last longer than the first heartbeat interval. The suspend then lands inside a beat's write. This sub-timing is inferred: CI kept no timestamps for it. The reproduction forces exactly this interleaving. |
| Why only Windows 3.12, once in three runs | The write lasts milliseconds when the runner is quiet. The job ran 474 s against about 300 s, so it was heavily loaded, and both the window (a slow write) and the delay before the suspend were longer. It is the race U3bB-F1 named for `test_worker.py`'s `suspend_between_writes`, which was fixed there and not in the lease kit. |
| The test process itself, or another child | Neither. In this test the test process makes no lease or store until after B, and B was the only other child. |

### What the spec says (question 2)

| Source | Reading |
|---|---|
| STO-055 | A write's `BEGIN IMMEDIATE` that stays busy past the busy budget raises `STO_DB_BUSY` (retryable). `try_acquire` raising it from step 5 is correct. |
| STO-347, section 12 "Busy jobs", D-110 | They concern a job handler's `STO_DB_BUSY`. "A busy claim or acquire is not a job's": the worker loop retries an acquire at its next election poll. |
| Step 5, the Heartbeat paragraph, STO-342 | Step 5 takes over from "a stalled or suspended process" by a registry `BEGIN IMMEDIATE`. "A busy registry is retried within the interval, so a stall of a few seconds costs nothing." No rule promises a takeover while the stalled process holds the registry's write lock, and SQLite's single writer makes one impossible. |

So the child's `acquire_wait`, which ends on the raised error, is not the defect. A retry
could not succeed while A stays suspended inside the write: the lock never frees, and the test
would only fail later, at its timeout. The scenario of STO-342 and STO-111 needs A stalled
between registry writes. The test's setup did not ensure that, so the cause is on the test
side, and I fixed it directly. `src/` is unchanged.

One observation for the coordinator, not a product bug against a written rule: a process
stopped inside its millisecond heartbeat write (a debugger, `SIGSTOP`, a suspended VM)
blocks every registry write of every corpus until it resumes or dies, and step 5 cannot help.
Spec 02 does not name this limit. Whether to name it (an open point of spec 02, or a line in
the Heartbeat paragraph) is the coordinator's call; I changed no spec.

## Reproduction

In a scratch worktree at HEAD (`git worktree add --detach <scratch> HEAD`, removed
afterwards), I injected two delays into `src/retrellysrag/storage/lease.py`, for
`holder_kind == "worker"` only (the children; the test's own `server` leases are untouched).
The first is `time.sleep(1.1)` after `requeue_orphaned` in `_become_holder`: a slow step 6,
so the first beat starts before the answer. The second is `time.sleep(1.0)` inside `_beat`'s
write transaction, after its `UPDATE`: a slow heartbeat write.

| Run | Command | Result |
|---|---|---|
| HEAD kit, injected | `timeout 400 uv run pytest "tests/storage/test_lease_os_lock_retry.py::test_released_row_takeover_also_retries_the_lock__STO_342__STO_343" -n 0 -p no:randomly --durations=1` | exit 1 in 133.6 s, as in CI: `test_lease_os_lock_retry.py:353` `AssertionError: child ended without a line (exit 1): STO_DB_BUSY: The database is busy: another process holds the write lock.`, with the trace `lease_holder.py _acquire` -> `lease.py try_acquire` -> `_take` -> `_take_lapsed` -> `_write` -> `sqlite.py write_txn` -> `_begin_immediate`. |
| Fixed kit, same injection | same command | exit 0, 1 passed in 15.1 s (the call 14.9 s) |
| Fixed kit, same injection, with a scratch-only diagnostic print in `suspend_outside_writes` | same command with `-s` | `held while suspended ['registry.db']; after resume locked=[True]` three times, then `locked=[False]`, then `suspend accepted after busy tries [['registry.db'], ['registry.db'], ['registry.db'], ['registry.db']]`; 1 passed |
| HEAD `test_vecfile.py`, injected | `timeout 400 uv run pytest tests/storage/test_vecfile.py -n 0 -k "holder_without_os_lock_writes_no_file"` | exit 1: `sqlite3.OperationalError: database is locked`, then `Failed: Timeout (>120.0s)` (the in-process successor's step 5 is busy) |
| Fixed `test_vecfile.py`, injected | `timeout 600 uv run pytest tests/storage/test_vecfile.py -n 8 -k "holder_without_os_lock_writes_no_file or resumed_lock_owner_append or stalled_rebuild_writes_nothing"` | exit 0, 3 passed |
| Fixed kit, injected: `test_lease_os_lock_retry.py`, `test_lease_released_at.py`, `test_lease.py` | `timeout 600 uv run pytest <the three files> -n 8 -p no:randomly -q` | 53 passed, 1 failed: `test_three_process_race__STO_193`, `assert 10 >= 20`. That test never suspends. It counts acquisitions in 20 s, and the injected 1.1 s step 6 halves them: an artefact of the injection. It passes without it (full runs below). |

## Fix

| File | Change |
|---|---|
| `tests/support/procs.py` | New `write_locked(path)`: one `BEGIN IMMEDIATE` at busy timeout 0 on an existing database (`mode=rw`), rolled back. Only `SQLITE_BUSY` (any extended code) counts as held, and any other error is raised. New `suspend_outside_writes(pid, databases)`: suspend the tree, probe each database, and after `SUSPEND_SETTLE_S` (0.2 s `[CAL]`) probe again. Both probes must be clean (U3bB-F1: a suspend can return before every thread has stopped). If either finds a lock held, resume the tree, wait `SUSPEND_SETTLE_S` so the write can commit, and try again, up to `SUSPEND_TRIES` (8 `[CAL]`). After that the tree is left running and `AssertionError` raised. Any error inside resumes the tree before it is raised. |
| `tests/support/lease_kit.py` | `Child.suspend` (used by `stalled_owner()` and by every direct `a.suspend()` in the lease tests) calls `suspend_outside_writes(pid, [registry.db])`. Only the registry is probed: `test_lease.py`'s STO-195 (b) test suspends a child inside a corpus write on purpose. |
| `tests/storage/test_vecfile.py` | `VecChild.suspend` does the same (its children hold a lease and beat the registry too). |
| `tests/storage/test_lease_os_lock_retry.py` | New test `test_kit_suspends_a_child_only_outside_a_write__STO_342` (marked `process`, 2.2 s). A child is held inside a corpus write (`unit_hold`). `suspend_outside_writes` on `corpus.db` refuses with `AssertionError` and leaves the tree running: `psutil` shows no process of the tree stopped, and the held unit then commits on request. After the commit the suspend is accepted, every process of the tree is stopped, and `corpus.db` is free. |

`tests/storage/test_worker.py`'s `suspend_between_writes` keeps its own probe (it already has
the U3bB-F1 settle, and retries at the next unit rather than at once). I left it alone to stay
in scope. It could use `write_locked` later.

### Other tests that share the cause

Every caller of `lease_kit.Child.suspend` and `VecChild.suspend` suspends a child whose
heartbeat is running, so all of them shared the risk, and all are now covered by the one
change.

| File | Callers |
|---|---|
| `tests/storage/test_lease_os_lock_retry.py` | the 10 tests that call `env.stalled_owner()` |
| `tests/storage/test_lease.py` | lines 182, 373, 411, 475, 535, 651 |
| `tests/storage/test_lease_released_at.py` | `stalled_then_released` and line 208 |
| `tests/storage/test_vecfile.py` | the three `a.suspend()` calls (shown to fail at HEAD under the injection, above) |

## Red run of the new test (step 1)

The test was written before the helper. Its first run in the main tree:

```
ImportError while importing test module '.../tests/storage/test_lease_os_lock_retry.py'.
E   ImportError: cannot import name 'suspend_outside_writes' from 'tests.support.procs'
```

That shows only that the API is new. The behaviour reds are the mutants below and the
injected reproduction above.

## Guards and planted faults

| Guard or branch, for the named race | Test | Mutant, and the result |
|---|---|---|
| The probe after the suspend (a child suspended inside a write) | `test_kit_suspends_a_child_only_outside_a_write__STO_342` | M1b: `return` right after `suspend_tree(pid)` (HEAD's bare suspend). Fails: `Failed: DID NOT RAISE AssertionError`. |
| The same probe, end to end | `test_released_row_takeover_also_retries_the_lock__STO_342__STO_343` under the injection | HEAD's kit: fails with `STO_DB_BUSY` in 133 s. Fixed kit: passes. |
| Resume on refusal (no child left suspended inside a write) | `test_kit_suspends_a_child_only_outside_a_write__STO_342` | M2: drop the `resume_tree(pid)` after a held probe. Fails: `AssertionError: timed out after 30.0 s waiting for the child resumed`. |
| The second probe after `SUSPEND_SETTLE_S` (a suspend that returned before every thread stopped, U3bB-F1) | none can be made deterministic | M1 (drop only the first probe) still passes, because the settle probe catches a lock held for long. The window the second probe closes is a scheduling delay that cannot be produced on demand. U3bB-F1 records the same for `test_worker.py`. |

Planted `src/` fault for the changed scenario (the CI-failing test now goes through the
changed kit). P1: in `_takeable`, a released row is never takeable (`return False` in place of
the `released_at` check, which breaks STO-342). Run in the scratch worktree without the
injection: the test fails at line 359, `env.take_over(c)`, with
`AssertionError: AcquireResult(state='held_elsewhere', token=None)`. With the mutant removed
it passes in 11.6 s.

## Requirement IDs covered by passing tests

STO-342 and STO-343 (the CI-failing test, and the new kit test named for STO-342). The
behaviour of STO-111, STO-190 step 5 and STO-195 in the other stalled-owner tests is unchanged
and now runs on a sound setup.

## Runs

All runs were in the main tree on macOS unless the row says scratch.

| Command | Result |
|---|---|
| `timeout 300 uv run pytest "tests/storage/test_lease_os_lock_retry.py::test_kit_suspends_a_child_only_outside_a_write__STO_342" -n 0 -p no:randomly` | exit 0, 1 passed in 2.3 s |
| `timeout 900 uv run pytest tests/storage/test_lease_os_lock_retry.py -n 8 -q`, 20 times in a shell loop | exit 0 every time: 25 passed (all 25 collected, the slow tests included), 30.8 to 31.1 s each |
| `uv run ruff check` | exit 0, all checks passed |
| `uv run ruff format --check` | exit 0, 276 files already formatted |
| `timeout 900 uv run pytest -q` (Python 3.13) | exit 0, 2098 passed in 76.1 s |
| `timeout 900 uv run pytest --serial -q` (Python 3.13) | exit 0, 7 passed, 2101 deselected |
| `timeout 900 uv run --isolated --python 3.12 pytest -q` | exit 0, 2098 passed in 76.6 s |
| Scratch: the reproductions and mutants above | as recorded in their tables |

None of these runs is on Windows. The fix is shown by the injected reproduction on macOS, not
by a Windows run. The Windows CI jobs remain the check that it holds there.

## Deviations and assumptions

| Item | Reading |
|---|---|
| The fix lives in `tests/support/procs.py` and both child classes, not only in `stalled_owner()` | The dispatch asks whether other tests share the cause. Every `Child.suspend` caller does, so the one shared helper fixes them all. |
| `SUSPEND_TRIES` = 8 `[CAL]` | On a quiet machine one try almost always suffices (the write takes milliseconds). Eight leaves room on a loaded runner and under the injected 1 s write, where the fixed run needed five. |
| A probe cannot tell whose write it met | In these tests only the suspended child writes `registry.db` while the suspend runs, apart from an in-process lease's millisecond beat, which costs one more try. Stated in the docstring. |
| How A came to be inside a write under load | Inferred from the code order (the heartbeat starts before step 6) and the job's load. The reproduction forces that order with injected delays. |

## CH rows

None: no plan, spec or kickoff text changed.

## Not done

Nothing open. The coordinator may want to record the spec 02 observation above (a process
stopped inside a registry write blocks step 5) as an open point.
