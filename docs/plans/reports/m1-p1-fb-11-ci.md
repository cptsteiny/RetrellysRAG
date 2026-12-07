# M1 P1: macOS CI failure after FB-11, and RF11-N2

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`. Two parts. Part 1 is the CI failure in
`test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195` (CI run 47283858974,
commit 4df173b). Part 2 is RF11-N2 from the FB-11 re-review
(`docs/plans/reviews/m1-p1-r8-vector-files.md`), added by the coordinator.

## Files changed

| File | Change |
|---|---|
| `tests/storage/test_vecfile.py` | Part 1: the test's ordering, `VecChild` drains standard error, and a failed wait reports A's stderr and thread stacks. Part 2: two new tests. |
| `tests/support/vec_writer.py` | Part 1: the `lease` child registers a `faulthandler` dump of every thread on SIGUSR1 (POSIX only). |
| `src/retrellysrag/storage/vecfile.py` | Part 2: `_append` and `_tombstone` write `max(counters epoch under the lock, epoch read before it)`. |

I did not touch `worker.py`, `test_epoch_guard_m1.py`, `notice.py` or `registry.py`. Nothing
was committed.

## Part 1: the CI failure

### Root cause

**FB-11 did not cause it.** The same assertion failed on macOS, both Pythons, one commit earlier
at 474936b (FB-10; CI run 47281716605). That commit does not contain FB-11. Between ba5a80f,
the last run where macOS passed (CI 47142512846), and 474936b, these files are byte-identical:
the test, `lease.py`, `vecfile.py`, `oslock.py`, `lock_proc.py` and `vec_writer.py`
(`git log ba5a80f..474936b` over them is empty). FB-11's `on_os_lock` hook runs only on B's
runner thread through `run_due_os_lock_hooks`. The test calls that only after the failing
wait, so the hook plays no part in A's free. R8 stays closed.

**The test depends on a race it does not control.** Once A frees `worker.lock` after its append,
two contenders try for it:

| Contender | How often it tries |
|---|---|
| The `LockProbe` child | Every 10 ms (`filelock` blocking acquire) |
| B's lease, in the test process | At every heartbeat (1 s): `_take_lock_late` (choice 2, STO-111) |

The test asserted that the probe wins (`wait_for(probe.took, timeout=15)`). Nothing in the
protocol orders them. When B wins, B keeps `worker.lock`: its hooks wait for a runner call, and
the probe is the only waiter. The probe then never takes the lock, and the wait times out with
the exact CI message. B winning is correct behaviour. The test, not the code, was wrong.

**Evidence that this mechanism produces the CI failure.** I ran the old test in a scratch
worktree with a slow probe (polling every 2.5 s, so B tries first after the free). It failed:

```
>       wait_for(probe.took, timeout=15, what="the probe takes worker.lock after A's append")
E               AssertionError: timed out after 15 s waiting for the probe takes worker.lock after A's append
1 failed in 21.86s
```

The new test passed with the same slow probe (`1 passed in 7.72s`).

### What is not settled: not reproduced, and a second cause not ruled out

I did not reproduce the CI failure itself. Every local run passed, at a steady 7.4 to 7.6 s:

| Condition | Runs | Result |
|---|---|---|
| The test alone | 1 | pass |
| `tests/storage/test_vecfile.py` | 1 | 51 passed |
| The test, under 40 busy-loop processes on an 18-core Mac (`-p no:cacheprovider`) | 8 | 8 pass |
| The test under `taskpolicy -b` (background QoS: throttled CPU, I/O and timers) | 3 | 3 pass |
| The whole suite in CI order (`-m "not manual"`), instrumented | 1 | 1634 passed |

The race above explains the failure. It does not explain why four of four macOS CI legs failed
(two commits, two Pythons) while Linux and Windows passed. With a 10 ms probe against a 1 s
heartbeat, B should rarely win. So a second, macOS-CI-only cause is possible: A does not free
`worker.lock` at all. I checked these candidates:

| Candidate | Finding |
|---|---|
| A's stderr pipe fills (`run_py` pipes stderr; nothing read it) and A's heartbeat thread blocks in the "lease lost" warning before `_drop` | Unlikely. A had 123 bytes pending (measured with `FIONREAD`, without reading). A macOS pipe grows to 65,520 bytes under 80-byte writes (measured). The CI failure shows no captured warnings from B, so the registry writes did not overrun their bounds there either. Draining stderr now removes the hazard anyway. |
| An environment variable leaked by an earlier test reaches the children | None: no test writes `os.environ` directly |
| A `before_lock_release` hook other than vecfile's blocks the free | There is only vecfile's (the file-write lock), which A's runner releases at the end of the append |
| `filelock` 4.2.10 backs off its polling | No: `FileLock` has `_poll_backoff_cap = 0`, a fixed 10 ms |
| FB-11 | Excluded above |

The new test separates the two causes on the next CI run:

- If B was winning the race, the test passes. After the append, B is the only contender.
- If A does not free on macOS CI, the test still fails, after 30 s. The failure message then
  holds the registry row, A's stderr, and every thread's stack in A (a `faulthandler` dump on
  SIGUSR1).

I checked the diagnostic in the scratch worktree with a child that never gives up the
file-write lock. The test failed, and the message named the stuck frame:

```
E           AssertionError: timed out after 30 s waiting for B takes worker.lock after A's append
E           registry row: ('wk_...', 2, 0)
...
E             File ".../storage/vecfile.py", line 406 in hold_writes_for_release
E             File ".../storage/lease.py", line 921 in _free_lock
E             File ".../storage/lease.py", line 895 in _drop
E             File ".../storage/lease.py", line 854 in _mark_lost
E             File ".../storage/lease.py", line 736 in _beat_until_stopped
E             File ".../storage/lease.py", line 703 in _heartbeat_loop
```

If the next macOS CI run fails here, that dump gives the root cause, and it is a production
defect in A's give-up path, to be fixed test-first.

### The fix (test only)

1. The test keeps the probe for the window that matters: while A's runner is inside its write,
   no one gets `worker.lock` for three heartbeats. It now also asserts that B has not got it
   (`not os_lock_held(token)`).
2. The probe is closed before `go`. After the append, B is the only process that tries the
   lock. The test waits up to 30 s for `os_lock_held(token)`, which proves A freed it.
3. The checks that followed are unchanged: A's write is `LeaseLost`; the file still has 40
   rows, because B's hooks have not run; the searches are exact. It also asserts
   `os_lock_checks_due(token)` before `run_due_os_lock_hooks`, and keeps the final file checks.
4. `VecChild` drains the child's stderr in a thread, and `take` reports that text instead of
   reading the pipe itself. `thread_dump` sends SIGUSR1 and returns the dump; it returns an
   empty string on Windows, where SIGUSR1 does not exist. The `lease` child registers
   `faulthandler` on SIGUSR1 only where `faulthandler.register` exists.

Requirements still covered by the test: STO-343 (a resumed lock owner's append leaves the file
correct, and the successor repairs it once it has the lock) and STO-195 (the lost holder gives
the lease and `worker.lock` up).

No error boundary was added or changed, so there is no new error classification.

## Part 2: RF11-N2, the counters' epoch never moves back

### Defect

`_append` read `epoch` before the file-write lock and wrote it unconditionally under the lock.
`_tombstone` did the same. With two writer threads of one holder, a later step could write an
older epoch over a newer one. A query whose snapshot was at the older epoch would then use the
file and miss a row that a tombstone had already removed.

### Tests (written first)

| Test | Requirement | Scenario |
|---|---|---|
| `test_counters_epoch_never_moves_back_between_two_writer_threads__STO_052__STO_117__STO_121` | STO-052, STO-117, STO-121 | Thread X's `publish` reads its delta at epoch E and waits on the file-write lock (a spy on `vecfile.write_lock` signals this). The test thread holds that RLock. Inside a snapshot at E, it orphans the top hit (row 80, now E+1) through another connection and tombstones it; the RLock is reentrant, so this passes. Then it lets X go. Asserts: the counters' epoch stays E+1, X's rows were appended, and the snapshot search still returns row 80 and matches the snapshot's exact top 5. |
| `test_tombstone_never_moves_the_counters_epoch_back__STO_052__STO_115__STO_121` | STO-052, STO-115, STO-121 | The mirror order. X's `tombstone` of an orphaned row reads E and waits. The test thread commits rows at E+1 and publishes them (counters at E+1), then lets X go. Asserts: the epoch stays E+1, both steps wrote, and search is exact. |

Red runs:

```
# append half, on the code before the fix
>       assert hdr(env.path(1))["epoch"] == snapshot_epoch + 1  # never back to E
E       assert 5 == (5 + 1)
FAILED tests/storage/test_vecfile.py::test_counters_epoch_never_moves_back_between_two_writer_threads__STO_052__STO_117__STO_121
1 failed in 0.34s

# tombstone half, with the _tombstone line reverted (the _append fix in place)
>       assert hdr(env.path(1))["epoch"] == epoch_e + 1  # never back to E
E       assert 5 == (5 + 1)
tests/storage/test_vecfile.py:1582: AssertionError
1 failed in 0.32s
```

I ran the tombstone red by reverting that one line in the shared tree for one run, then
restoring it. I did not use a scratch worktree: the line is mine, and the test is new.

### Fix

`_append` writes `max(c.epoch, epoch)` and `_tombstone` writes `max(now.epoch, epoch)`. In both,
the counters are the ones read under the lock. This is the review's suggested fix. The value
never exceeds SQLite's current epoch, because both inputs are epochs SQLite has had. So the
lease-start "file ahead of SQLite" check (`counters.epoch > epoch`) is unaffected.

## Test and lint runs

Other agents were working in the tree at the same time (Task 23, FB-10 follow-up), so I ran
`tests/storage` only, not the whole suite. The two counts differ by one because another
agent's test landed between the runs.

| Command | Result |
|---|---|
| `uv run ruff check; echo "exit $?"` | All checks passed, exit 0 |
| `uv run ruff format --check; echo "exit $?"` | 242 files already formatted, exit 0 (after `ruff format` on my three files) |
| `timeout 1200 uv run pytest -p no:cacheprovider tests/storage -q` | 784 passed, 1 deselected, exit 0 |
| `timeout 1200 uv run --isolated --python 3.12 pytest -p no:cacheprovider tests/storage -q` | 785 passed, 1 deselected, exit 0 |
| The changed test alone, 3 runs | 3 passed (7.6 to 9.9 s) |
| The two RF11-N2 tests (`-k never_moves`) | 2 passed |
| Scratch worktree, the whole suite in CI order (`-m "not manual"`), before the change, instrumented | 1634 passed |

## Deviations and assumptions

| Item | Reason |
|---|---|
| Part 1 changes the test, not the code | The one mechanism I could show is in the test: two contenders, and the test assumed one winner. I found no defect in the code. |
| The CI failure was not reproduced locally | Stated above. The new diagnostics are there so the next macOS CI run settles the open question. |
| `tests/support/vec_writer.py` gained a SIGUSR1 `faulthandler` hook | Diagnostic only; it changes no command. The task names the test, and this file is its child. |
| CI 47283858974 Windows failures (`test_epoch_guard_m1.py`, busy requeue) | Not mine: that file is being edited by another agent, and the task excludes it. Reported only. |
