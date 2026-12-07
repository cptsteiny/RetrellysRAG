# I1 parallel baseline (Task 6, D-113)

What the unchanged suite does when it runs under pytest-xdist, before Task 7 adds suites, the
serial pass and the budget. This is Task 7's input.

## Setup

| Item | Value |
|---|---|
| Commit | `78647f0` plus the dependency change of this task (pytest-xdist 3.8.0, execnet 2.1.2) |
| Machine | macOS, Apple silicon, 18 cores; one run at a time, nothing else heavy running |
| Python | 3.13 (`uv run pytest`) |
| Selection | The default `addopts` (`-m 'not completion and not manual and not network'`): 1,939 tests, 3 deselected |
| Options | `-q -p no:cacheprovider --junitxml=<file>`; parallel runs add `-n <N> --dist worksteal` |
| Timeout | pytest-timeout 120 s from `pyproject.toml` |

## Results

| Run | Workers | Wall time (s) | Result |
|---|---|---|---|
| Serial | none | 635 | 1,939 passed |
| `-n 4` (3 runs) | 4 | 172, 172, 172 | 1,939 passed each |
| `-n 8` (3 runs) | 8 | 104, 110, 110 | 1,939 passed each |
| `-n 12` (3 runs) | 12 | 92, 91, 91 | 1,939 passed each |

Speed-up over serial: 3.7 times at 4 workers, 5.9 at 8, 7.0 at 12.

**Tests that failed only in parallel: none.** No run failed a test, in any of the nine
parallel runs.

## Warnings seen only in parallel

The six pseudo-terminal tests of `tests/cli/test_approval.py` warn under xdist:
`DeprecationWarning: This process (pid=...) is multi-threaded, use of forkpty() may lead to
deadlocks in the child.` An xdist worker runs execnet's threads, so `os.forkpty()` forks a
multi-threaded process. They passed in every run, but a fork from a threaded process can
deadlock. The plan already places these tests in the serial pass (Task 7, step 4); this
warning is one more reason to keep them there.

The serial run's two warnings are the existing `record_property` notes under junit family
`xunit2` (the STO-111 probe and the STO-341 test); they also appear in parallel runs.

## Slowest tests (serial run, JUnit times)

The sum of test times in the serial run is 634 s. 90 tests take more than 2 s, the per-test
budget Task 7 sets `[CAL]`. The fifteen slowest are all under `tests/storage`:

| Time (s) | Test |
|---|---|
| 20.3 | `test_lease::test_three_process_race__STO_193` |
| 19.2 | `test_epoch_guard_m1::test_two_busy_jobs_past_the_budget_alternate_until_the_busy_ends__STO_055__STO_191` |
| 18.3 | `test_epoch_guard_m1::test_long_run_that_fails_busy_is_held_only_for_the_busy_budget__STO_055__STO_162` |
| 17.7 | `test_lease_os_lock_retry::test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343` |
| 16.6 | `test_worker::test_yield_makes_holder_release_and_stay_away__STO_191` |
| 13.1 | `test_lease_os_lock_retry::test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343` |
| 12.5 | `test_lease_os_lock_retry::test_hooks_never_run_while_another_process_holds_the_lock__STO_343` |
| 12.3 | `test_epoch_guard_m1::test_failed_reopen_keeps_the_job_running__STO_341` |
| 11.8 | `test_worker::test_stalled_holder_stops_when_resumed__STO_195__MST_092` |
| 11.6 | `test_lease_os_lock_retry::test_released_row_takeover_also_retries_the_lock__STO_342__STO_343` |
| 10.8 | `test_worker_relocation::test_worker_follows_relocation_without_lease_churn__STO_155__STO_197` |
| 10.7 | `test_lease_os_lock_retry::test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343` |
| 10.3 | `test_lease_os_lock_retry::test_holder_with_the_lock_runs_os_lock_hooks_once_at_acquire__STO_343` |
| 9.5 | `test_lease_released_at::test_released_row_newer_than_lapse_is_not_taken__STO_342` |
| 9.4 | `test_lease_os_lock_retry::test_lock_try_error_keeps_the_heartbeat_and_retries__STO_111` |

With 12 workers the run takes 91 s, about 4.5 times the slowest test. So the long storage
tests, not the worker count, now set the floor. Tasks 8 to 13 shorten them.

## A hanging test under xdist

A planted project had one test that loops forever and two that pass. It ran with `-n 2`.

| Timeout method | Limit | Wall time | Result |
|---|---|---|---|
| `signal` (the POSIX default) | 120 s | 120 s | The hanging test fails with `Timeout (>120.0s)`; 1 failed, 2 passed; exit 1 |
| `thread` (the only method on Windows) | 10 s | 11 s | pytest-timeout ends the worker; xdist reports `worker 'gw0' crashed while running 'test_hang.py::test_hangs'`, starts a new worker and finishes; 1 failed, 2 passed; exit 1 |

Both methods end the run with a failure, not a stuck worker. xdist's default limit on
worker restarts (four per worker) is enough, so `--max-worker-restart` is not set. The
thread-method run used a 10 s limit to save time. The method's behaviour does not depend
on the length of the limit.

## For Task 7

- No test needs to move to the serial pass because it failed in parallel.
- The serial pass still gets the kinds the plan names, including the pseudo-terminal tests
  (see the forkpty warning above).
- The worker cap of 8 (RDM-223) costs about 15 s over 12 workers on this machine. Hosted
  runners have 2 to 4 cores, so the cap does not bind there.
