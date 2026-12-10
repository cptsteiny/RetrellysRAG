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

## After Task 7

Task 7 made the parallel run the default (`-n auto --dist worksteal`, at most 8 workers),
moved the `serial` tests to their own in-process pass and marked the storage tests that start
a process, heartbeat or worker loop `process`. Same machine as above, one run at a time.
Each run with `-q -p no:cacheprovider --junitxml=<file>`; `-n auto` gives 8 workers here (18
cores, capped).

| Run | Python | Wall time (s) | Result |
|---|---|---|---|
| `uv run pytest` (3 runs) | 3.13 | 107.0, 109.6, 108.4 | 1,943 passed each (10 `serial` and 3 marker-deselected left out) |
| `uv run pytest --serial` (3 runs) | 3.13 | 5.8, 5.1, 5.1 | 10 passed each |
| `uv run --isolated --python 3.12 pytest` | 3.12 | 120.9 | 1,943 passed |
| `uv run --isolated --python 3.12 pytest --serial` | 3.12 | 7.6 | 10 passed |

A full local run on 3.13 (parallel plus serial) takes about 114 s, against 635 s serial before
Task 6. The parallel run matches Task 6's `-n 8` runs (104 to 110 s): the long storage tests
still set the floor.

### Suite totals (call phase, third 3.13 run plus its serial pass)

| Suite | Tests | Sum of call times (s) |
|---|---|---|
| docs | 482 | 38.2 |
| config | 232 | 8.4 |
| storage-core | 710 | 57.9 |
| storage-process | 184 | 565.4 |
| interfaces | 221 | 7.2 |
| pipeline | 124 | 6.9 |

### Over budget

`uv run python tools/test_budget.py <parallel.xml> <serial.xml> --total-limit 300` on the
third 3.13 run: wall time 108.2 s, within the limit; exit 1 with 52 unmarked tests over
the 2.0 s budget, as expected before Tasks 8 to 13. One of them,
`tests/tools/test_test_budget.py::test_budget_counts_the_call_phase__RDM_224` (a planted
project that sleeps past the budget on purpose), has been marked `slow` since; the other 51:

| Call time (s) | Test | Suite |
|---|---|---|
| 19.32 | `tests/storage/test_epoch_guard_m1.py::test_two_busy_jobs_past_the_budget_alternate_until_the_busy_ends__STO_055__STO_191` | storage-process |
| 18.21 | `tests/storage/test_epoch_guard_m1.py::test_long_run_that_fails_busy_is_held_only_for_the_busy_budget__STO_055__STO_162` | storage-process |
| 12.28 | `tests/storage/test_epoch_guard_m1.py::test_failed_reopen_keeps_the_job_running__STO_341` | storage-process |
| 9.72 | `tests/storage/test_rebuild.py::test_rebuild_job_error_classes__STO_283__STO_288` | storage-process |
| 7.47 | `tests/storage/test_vecfile.py::test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195` | storage-process |
| 6.55 | `tests/storage/test_lease_start_checks.py::test_checks_wait_for_the_os_lock__STO_115__STO_116` | storage-process |
| 5.95 | `tests/storage/test_lease.py::test_lapsed_holder_renews_before_a_content_write__STO_198` | storage-process |
| 5.55 | `tests/storage/test_rebuild.py::test_vector_rebuild_stopped_without_the_lock_is_requeued__STO_113` | storage-process |
| 5.36 | `tests/storage/test_lease_start_checks.py::test_lease_lost_in_a_hook_gives_the_lease_up__STO_195` | storage-process |
| 4.80 | `tests/storage/test_lease.py::test_status_heartbeat_age_and_no_worker__STO_194` | storage-process |
| 4.77 | `tests/storage/test_lease_start_checks.py::test_worker_registers_the_hooks__STO_190` | storage-process |
| 4.51 | `tests/storage/test_vecfile.py::test_holder_gets_lock_at_heartbeat_then_checks_then_publishes__STO_343__STO_111` | storage-process |
| 4.38 | `tests/storage/test_vecfile.py::test_stalled_rebuild_writes_nothing_after_losing_the_lock__STO_343__STO_113` | storage-process |
| 4.36 | `tests/storage/test_busy_cap.py::test_pause_and_resume_between_busy_runs_adds_and_resets_nothing__STO_347` | storage-process |
| 4.33 | `tests/storage/test_vecfile.py::test_lock_not_freed_during_a_file_write__STO_343__STO_198` | storage-process |
| 4.33 | `tests/storage/test_lease.py::test_lease_and_storage_logging__STO_289` | storage-process |
| 4.32 | `tests/storage/test_worker.py::test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191` | storage-process |
| 3.81 | `tests/storage/test_lease.py::test_one_holder_per_corpus_takeover_on_exit_or_lapse__MST_032` | storage-process |
| 3.69 | `tests/storage/test_epoch_guard_m1.py::test_a_busy_run_is_not_idle_time__STO_055__STO_191[lease_lost]` | storage-process |
| 3.69 | `tests/storage/test_lease_lost_mutex.py::test_release_while_the_heartbeat_waits_for_the_mutex__STO_195` | storage-process |
| 3.65 | `tests/storage/test_epoch_guard_m1.py::test_a_busy_run_is_not_idle_time__STO_055__STO_191[busy]` | storage-process |
| 3.65 | `tests/storage/test_lease.py::test_unreadable_corpus_values_write_nothing__STO_190` | storage-process |
| 3.57 | `tests/storage/test_lease_lost_mutex.py::test_lost_lease_freed_once_the_mutex_is_free__STO_195__STO_111` | storage-process |
| 3.50 | `tests/storage/test_lease.py::test_generation_never_repeats__STO_196` | storage-process |
| 3.47 | `tests/storage/test_lease.py::test_stalled_holder_writes_nothing_after_takeover__STO_195` | storage-process |
| 3.47 | `tests/storage/test_rebuild.py::test_vector_jobs_wait_for_the_lock_and_stop_without_failure__STO_113__STO_114` | storage-process |
| 3.46 | `tests/storage/test_vecfile.py::test_holder_without_os_lock_writes_no_file__STO_343__STO_230` | storage-process |
| 3.37 | `tests/storage/test_lease.py::test_stale_holder_that_meets_the_fence_frees_the_lock__STO_195__STO_197` | storage-process |
| 3.17 | `tests/storage/test_rebuild.py::test_rebuild_derived_gives_same_results__STO_284__MST_019` | storage-process |
| 2.99 | `tests/storage/test_epoch_guard_m1.py::test_slow_busy_jobs_leave_stop_and_other_work_served__STO_055__STO_161` | storage-process |
| 2.92 | `tests/storage/test_rebuild.py::test_keyword_rebuild_resumes_after_kill__STO_283__STO_162` | storage-process |
| 2.82 | `tests/storage/test_worker.py::test_corrupt_database_at_a_job_change_stops_the_corpus__STO_288` | storage-process |
| 2.74 | `tests/storage/test_worker.py::test_corrupt_database_inside_a_handler_stops_the_corpus__STO_288` | storage-process |
| 2.65 | `tests/storage/test_vecfile.py::test_matrix_float32_never_converted_per_query__STO_122` | storage-core |
| 2.60 | `tests/storage/test_lease_start_checks.py::test_m1_migration_rebuild_indexes_every_chunk__STO_257` | storage-process |
| 2.51 | `tests/storage/test_worker.py::test_requeue_error_is_retried__STO_165` | storage-process |
| 2.37 | `tests/storage/test_lease.py::test_yield_request_reaches_the_holder__STO_190` | storage-process |
| 2.36 | `tests/storage/test_rebuild.py::test_vector_rebuild_job_publishes_when_the_file_has_room__STO_113__STO_120` | storage-process |
| 2.35 | `tests/storage/test_epoch_guard_m1.py::test_open_failure_ends_the_job_at_the_crash_limit__STO_341__STO_166` | storage-process |
| 2.34 | `tests/storage/test_worker.py::test_disk_full_at_a_job_change_pauses_the_job_for_disk__STO_288` | storage-process |
| 2.34 | `tests/storage/test_epoch_guard_m1.py::test_busy_requeue_that_loses_the_lease_gives_it_up__STO_055__STO_195` | storage-process |
| 2.27 | `tests/storage/test_worker.py::test_disk_full_pauses_the_job_until_resume__STO_288` | storage-process |
| 2.26 | `tests/storage/test_epoch_guard_m1.py::test_busy_handler_error_requeues_the_job__STO_055` | storage-process |
| 2.26 | `tests/storage/test_busy_cap.py::test_job_that_commits_a_unit_between_busy_runs_is_not_failed__STO_347` | storage-process |
| 2.25 | `tests/storage/test_busy_cap.py::test_cap_is_read_when_the_loop_starts__STO_347` | storage-process |
| 2.22 | `tests/storage/test_epoch_guard_m1.py::test_busy_requeue_that_fails_busy_is_written_at_the_next_tick__STO_055` | storage-process |
| 2.19 | `tests/storage/test_slots.py::test_cpu_heavy_limit_across_corpora__STO_163` | storage-process |
| 2.17 | `tests/storage/test_epoch_guard_m1.py::test_lease_lost_while_counting_an_open_failure_stops__STO_341__STO_195__STO_166` | storage-process |
| 2.11 | `tests/storage/test_rebuild.py::test_keyword_rebuild_unit_reads_inside_its_transaction__STO_283` | storage-core |
| 2.10 | `tests/storage/test_epoch_guard_m1.py::test_other_count_write_error_is_retried_at_the_next_tick__STO_341` | storage-process |
| 2.08 | `tests/storage/test_lease.py::test_step_6_busy_is_retried_at_each_heartbeat__STO_190` | storage-process |

49 are in `storage-process` and 2 in `storage-core` (`test_vecfile.py::test_matrix_float32_never_converted_per_query__STO_122`,
`test_rebuild.py::test_keyword_rebuild_unit_reads_inside_its_transaction__STO_283`); the
lists of Tasks 8 to 12 cover their files.

## After Task 11

Task 11 added per-worker template databases behind `make_registry`, `make_env` and `open_db`
(`tests/support/db_fixtures.py`, `tests/storage/conftest.py`) and dropped the per-file process
state resets. Measured on the same machine, one run at a time, with
`uv run pytest --suite storage-core --durations=25 -q -p no:cacheprovider` (8 workers,
`--dist worksteal`), before and after the task.

| Run | Tests | Wall time (s) |
|---|---|---|
| `storage-core` before Task 11 | 709 | 29.86 |
| `storage-core` after Task 11 | 794 | 21.34 |

The count rose by 85: the 11 template tests, the three-case write-guard test, new
parametrized cases and the contract-suite and boundary tests Task 11 added. The wall time
fell by 8.5 s (28 percent) although the suite is 12 percent larger. The `storage-core` count
also includes the lease files Task 8 was changing at the time, so the two counts differ by
more than Task 11's own tests. The two runs are therefore not like for like (different
selections, on a machine other agents were using), and the 28 percent is an indication only;
the budget tool's report at check-in C3 gives the comparable figures (corrected after review
U4a-F4).

Slowest `storage-core` calls after the task (before in brackets):

| Seconds | Test |
|---|---|
| 2.45 (2.53) | `tests/storage/test_rebuild.py::test_keyword_rebuild_unit_reads_inside_its_transaction__STO_283` |
| 1.65 (1.80) | `tests/storage/test_rebuild.py::test_keyword_rebuild_rows_round_trip__STO_283__STO_097` |
| 1.64 (1.93) | `tests/storage/test_vecfile.py::test_exact_search_equals_brute_force__STO_121` |
| 1.50 (1.78) | `tests/storage/test_rebuild.py::test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093` |
| 1.44 (1.70) | `tests/storage/test_rebuild.py::test_rebuild_keyword_index_job__STO_283` |
| 1.12 (1.36) | `tests/storage/test_registry.py::test_rediscover_corpora__STO_033` |
| 1.00 (6.22) | `tests/storage/test_vecfile.py::test_matrix_float32_never_converted_per_query__STO_122` |

`test_vecfile.py` and `test_rebuild.py` belong to Task 12; their change comes from the shared
helpers and from noise between runs, not from edits to them. Of Task 11's own files only
`test_registry.py::test_rediscover_corpora__STO_033` (1.12 s) is above 1 s. The 2.5 s
`test_rebuild.py` test is the only `storage-core` call above 2 s.

## At wave 6's end (before check-in C3)

Coordinator's machine, after Tasks 8 to 13 and the U4a, U3a and U4b fix rounds, with no other agent running. `PENDING` in the timing scan is empty.

| Run | Result |
|---|---|
| `uv run pytest` (3.13) | 1,994 passed in 71.6 s (Task 7: 1,944 in about 108 s) |
| `uv run --isolated --python 3.12 pytest` | 1,994 passed in 72.7 s |
| `uv run pytest --serial` | 7 passed in 5.4 s |
| `tools/test_budget.py` on the 3.13 run | 1 unmarked test over 2.0 s: `tests/tools/test_test_suites.py::test_process_helpers_need_the_process_marker__RDM_222`, 2.65 s (1.0 to 1.8 s alone; it starts child pytest runs), then marked `slow`. 60 `slow` tests reported (Task 7: 51 over budget, unmarked) |

The slowest calls are all `slow` and `process` tests: the STO-193 three-process race at 20.2 s, the step-5 lock test at 18.4 s, the released-row takeover at 11.7 s and the STO-191 yield test at 10.7 s.

## At Task 16 (before check-in C4)

The full matrix passed three times in a row on `f9e7f5f` in the public repository: push run
48488295842, then hand runs 48489174963 and 48490085197 (`workflow_dispatch`). Each cell is the
parallel run's pytest time, then the whole job's time (setup, lint, licence scan, parallel run,
serial pass, probes and, on Linux 3.13, the budget step).

| Job | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Linux 3.13 | 114.6 s, 2 min 13 s | 135.8 s, 2 min 40 s | 135.4 s, 2 min 37 s |
| Linux 3.12 | 126.0 s, 2 min 31 s | 143.5 s, 2 min 49 s | 140.3 s, 2 min 42 s |
| macOS 3.13 | 186.2 s, 3 min 50 s | 174.6 s, 3 min 35 s | 97.3 s, 2 min 1 s |
| macOS 3.12 | 188.2 s, 3 min 59 s | 100.9 s, 2 min 6 s | 191.1 s, 4 min 0 s |
| Windows 3.13 | 333.6 s, 6 min 15 s | 329.8 s, 6 min 17 s | 257.0 s, 5 min 4 s |
| Windows 3.12 | 249.8 s, 4 min 47 s | 290.4 s, 5 min 36 s | 272.9 s, 5 min 16 s |
| Supply chain and trace | 27 s | 17 s | 11 s |

Linux and macOS ran 2,099 tests, Windows 2,093 and 6 allowed skips; the serial pass ran 8 on
every job. The budget step on Linux 3.13 found 0 unmarked tests over 2.0 s each time, with wall
times of 114.6 s, 135.8 s and 135.4 s against the 300 s limit. Every job is well inside its
30 min limit. Coordinator's machine at the same commit: 2,098 passed in 79.6 s (3.13) and
83.0 s (3.12), serial pass 7 in 5.1 s.

Before these runs, six runs on earlier commits failed, all test-side, each Windows failure
reproduced before its fix: the budget step on Linux 3.13 in three runs (child-process tests
over 2.0 s, now marked `slow`), and on Windows the STO-342/343 suspend inside a heartbeat write
(`docs/plans/reports/m1-i1-task-16-win-busy.md`), the kit test's psutil status, the STO-347 cap
reached after run 1, and the STO-288 backoff upper bound
(`docs/plans/reports/m1-i1-task-16-pass-bounds.md`).
