# M1 I1 Task 9: worker files

Task 9 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`. It covers `test_worker.py`,
`test_worker_relocation.py`, `test_epoch_guard_m1.py`, `test_busy_cap.py`, `test_jobs.py` and
`test_multiprocess.py` under `tests/storage/`. The work comes from these files' sections of
`test-audit-storage-concurrency.md`; `test-audit-storage-data.md` has no section for them. The
shared worker environment moved to a new `tests/support/worker_kit.py`. Tasks 10, 12 and 13
ran in the same tree at the same time, and the U4b reviewer did later.

## Summary

| Item | Result |
|---|---|
| The six files, call-phase sum at `-n 8` | 211.4 s (123 tests) before; 107 to 110 s (118 tests) after |
| The six files, wall time at `-n 8` | 53.7 s before; 22.5 to 23.1 s after |
| By file (call-phase sum, before, then after) | worker 86.8 s, then 55 to 58 s; epoch guard 85.7 s, then 27 to 28 s; relocation 20.2 s, then 10.3 to 10.6 s; busy cap 16.3 s, then 10.5 to 11.1 s; jobs 1.0 s, then 0.6 to 0.7 s; multiprocess 1.5 s, then 1.6 to 2.9 s |
| Planted faults | 45 run in scratch worktrees (`git worktree add --detach`, removed afterwards). Every changed test fails on at least one, except the deletion-only edits and two survivors named under "Open items" |
| Timing scan (`tests/tools/test_timing_scan.py`) on the seven files | `no offenders` |
| Ten runs at `-n 8` (the six files, 118 tests) | 10 of 10 passed; `tools/test_budget.py` exit 0 on each |
| Python 3.12 run of the six files | 118 passed |
| Serial pass of `test_multiprocess.py` | 1 passed (STO-230) |
| Whole suite | `uv run pytest` 1994 passed; `--serial` 7 passed; 3.12 run 1994 passed |
| Trace check | M0 untested 0; M1 P1 untested 0; M1 I1 untested 1 (RDM-225), as before |

## Items handed over, and how each was met

| Item | How it was met | Planted fault that turns it red |
|---|---|---|
| `idle_exit_s=10` in `test_failed_reopen_keeps_the_job_running` | `run(env, kinds, until=...)` runs the loop with no idle exit and stops it once the predicate holds. The test now stops when the job has succeeded | E6 |
| About 25 `run_worker` calls in `test_epoch_guard_m1.py` | The `env` fixture uses `timing.worker_overrides()` (tick 0.25 s instead of 1 s), and `run` defaults to `timing.IDLE_EXIT_S` (0.5 s). `until=` is used where a test waited for an idle exit after its job ended: busy handler error, crash limit, failed reopen, other count write | W3 (19 loop tests time out or report `stopped`), E6, E7b, E8, E11 |
| MERGE `busy_job_waits_a_tick_while_others_run` and `busy_requeue_that_fails_busy_is_written_at_the_next_tick` | One test, parametrized `none` or `busy`. The bound `1 <= runs <= 5` is now counted in ticks: `runs <= IDLE_EXIT_S / TICK_S + 3` | W3, E2, E8 |
| MERGE the four unit-naming tests (`named`, `ended`, `caught`, `inner`) | `test_open_failure_dead_letters_the_named_unit__STO_341__STO_167[...]`, one handler body and four ways the unit ends | E5 (`named`, `inner`), E5b (`ended`, `caught`) |
| MERGE the `STO_DB_CORRUPT` halt family (handler, busy requeue, reopen, count write) | `test_corrupt_database_halts_the_corpus__STO_055__STO_341__STO_288[...]`, with the helper `_corrupt_at` | W6, W6b, E4, E4b, E8 |
| `store.wal_checkpoint("PASSIVE") in (True, False)` | Deleted. `test_passive_checkpoint_is_true_only_when_complete` holds the PASSIVE contract | none (the line accepted any answer) |
| Long-run busy test (about 18 s) | `data.sqlite.busy_timeout_ms = 100` makes the busy budget 1.15 s (`BUSY_BUDGET_S` is computed from `BUSY_RETRIES` and `BUSY_DELAY_RANGE_S`). The run works twice the budget, and the loop stops at success. The bound is `held_s <= TICK_S + BUSY_BUDGET_S + 0.5`. Now about 4.0 s, marked `slow` | E1 (holds the whole run, 2.56 s against the 1.9 s bound) |
| Alternation test (about 19 s): "count requeues, not seconds" | It now waits for `ALTERNATIONS = 3` busy runs (first, second, first again), not for a time. Each run lasts `TICK_S + BUSY_BUDGET_S + 0.5`. Now about 6.5 s, marked `slow` | E1 (`other` runs before the busy ends), W3, E8 |
| `slow_busy` and `a_busy_run_is_not_idle_time` | `slow_busy` waits `2 * TICK_S`. `slow_s = 1.5 * IDLE_EXIT_S`. Both are marked `slow`, with the reason in the file | E2, E3, E8, E9 |
| `test_worker.py`: MERGE disk-pause backoff with yield-with-pending-disk-pause | One test, marked `slow`. It waits for four tries: the first at once, then gaps of one poll and two polls (`poll <= gaps[1] < 1.75 * poll`, `2 * poll <= gaps[2] < 2.75 * poll`). After `ask_yield`, it checks the job was never requeued and `attempts == 1` | W5 (not doubled), W5b (doubled twice, 2.04 s against a 1.75 s bound), W5c, W11, W12 |
| `test_worker.py`: MERGE corrupt-at-job-change with corrupt-inside-handler | `test_corrupt_database_stops_the_corpus__STO_288[job_change, handler]`. The `sleep(2.5)` became `steps.wait(POLL_PASSES + 1)`. A spy on `_wal_checkpoint` shows that nothing is written after the halt | W6, W6b |
| `threading.active_count() >= 1` (always true) | Deleted; the heartbeat-thread check beside it stays | none (the line could not fail) |
| Yield test (20 to 30 s) | The job is 40 units × 0.2 s. Spies on `release(yielded=True)` and on `try_acquire` from the `test-worker` thread replace the 4 s window. The assertions are one yield, and the first try after the yield at `2 * POLL <= t < 3 * POLL`. Now about 10.6 s, `slow` as before | W1 (seven yields), W1b (stay-away doubled: 4.08 s against a 3 s bound) |
| Crash recovery | The second worker idles after `timing.idle_exit_after(1)`. The 10 × 0.3 s job stays as it was, because the kill must come between units | W3 |
| Stalled holder (`sleep(3)`) | `finish(stalled)` waits for the old holder's own clean exit (`{"reason": "idle", "jobs_run": 1}`). The job is `STALL_UNITS = 5` units × `STALL_UNIT_S = 0.5` s. The holder is suspended once unit 2's key is in the exec file, at the start of that unit's sleep; see "Failures seen under load" | W7 (`jobs_run` 0), W3 |
| Competes test `sleep(3.5)` | `WorkerSteps.wait(2 * POLL_PASSES + 1)`, passes of the loop | W2, W3 |
| Disk-full tests `sleep(1.5)` | `steps.wait(POLL_PASSES + 1)`; both are now `slow` (see "Budget") | W4, W12 |
| Unknown kind `sleep(1.0)` | `steps.wait(POLL_PASSES)` | W8 |
| `FAST` timings (0.5 s ticks, 3 s lapse) | `timing.worker_overrides()` everywhere (election poll 1 s, lapse 3 s, heartbeat 1 s) | the whole files |
| Smaller jobs | The preemption test uses 15 × 0.1 s (was 30 × 0.2). `requeue_error` uses 10 × 0.1 s. `cpu_heavy` uses `heavy(20)` | W10, W11, J1 |
| `test_worker_relocation.py`: `sleep(5)` and a job 5 s ahead | `DUE_S = 2.0`, and `steps.wait(2 * POLL_PASSES + 1)`. The file imports from `worker_kit`, no longer from `test_worker.py` | W9c |
| `test_worker_relocation.py`: halted test drives `_Runner` internals | Kept (audit: KEEP) | W9c |
| `test_jobs.py`: MERGE second-connection enqueue into `test_enqueue` | Merged; the block is moved unchanged | J1 (the test; no fault in our code breaks cross-connection visibility alone) |
| `test_jobs.py`: MERGE paused cancel into `test_pause_cancel_resume` | Merged | J4 |
| `test_jobs.py`: MERGE no-preemption-below-limit into `claim_respects_configured_limit` | `test_claim_respects_configured_limit__STO_161__STO_165` | J2, J3 |
| `test_jobs.py`: `LeaseLost is LeaseLost`, and the dataclass-fields half of MST-090 | Both deleted; the value half of MST-090 stays | J5 (the estimate is not stored) |
| `test_jobs.py`: 33 tests pay for a migration | `make_corpus` (Task 11's template) | the whole file |
| `test_busy_cap.py`: WEAK key test | The tuple check is gone; `validate(1)` passes and `validate(0)` raises `CFG_VALUE_INVALID` | B4 |
| `test_busy_cap.py`: MERGE the two run-time report tests | `test_busy_requeue_report_has_the_last_run_time__STO_347__STO_164__MST_093[cap, cancel]` | B5, B1, E2, E8 |
| `test_busy_cap.py`: worker-level pending-control pair | Only the `cancel` instance stays; the queue-level pair covers both controls | E2, B3, E8 |
| `test_busy_cap.py`: `wait(CAP + 0.5)` | `steps.wait(1)` | B1, B3, E2, E8 |
| `test_busy_cap.py`: the 1.0 to 4.2 s band | `RUN_WORK_S = 0.3`, at the 0.25 s tick. The test is no longer `slow` | E2 (0.31 s against 0.80), B3 (0.56 s against 0.80) |
| `test_busy_cap.py`: 1 s ticks | `timing.worker_overrides()`, `MAX_BUSY_S = 1`, `WORK_S = 0.2`, `STEP_S = TICK_S + 2 * WORK_S` | B1, B3, B6, E2, E8 |
| `test_multiprocess.py`: `max_ms <= 100` | Declined; see "Deviations" | none |

## Files

| File | Change |
|---|---|
| `tests/support/worker_kit.py` (new) | `TICK_S`, `POLL_PASSES`, `JOIN_S`, `Loop` (the loop on a thread named `test-worker`), `WorkerEnv` (corpora with stores and queues, rows, lease rows, the holder, `ask_yield`, worker processes, loops, close) and `worker_env(data_home)`, the fixture body |
| `tests/storage/test_worker.py` | As above: 28 tests, from 29 |
| `tests/storage/test_worker_relocation.py` | As above |
| `tests/storage/test_epoch_guard_m1.py` | As above: 37 tests, as before (the merged tests are parametrized) |
| `tests/storage/test_busy_cap.py` | As above: 17 tests, from 18 |
| `tests/storage/test_jobs.py` | As above: 30 tests, from 33 |
| `tests/storage/test_multiprocess.py` | Timings and template only |

## Planted faults

Each fault was planted in `src/` in a scratch worktree at HEAD with this task's seven files
copied in. The files' tests were run at `-n 8` and the file was restored.

| Id | Fault | Tests that went red |
|---|---|---|
| W1 | No stay-away after a yield (`0 * poll_s`) | yield (7 yields) |
| W1b | Stay-away doubled (`4 * poll_s`) | yield (first try at 4.08 s, bound 3 s) |
| W2 | The `--corpus` filter ignored | competes |
| W3 | The loop never idles | 19 loop tests |
| W4 | A handler's disk full requeued | disk full pauses until resume |
| W5 | Disk retry not doubled | backoff (`gaps[2]` 1.02 s, bound 2 s) |
| W5b | Disk retry quadrupled | backoff (`gaps[1]` 2.04 s, bound 1.75 s) |
| W5c | The disk pause requeued at release | backoff (the job is in requeues) |
| W6 | A corrupt database at a job change retried | corrupt halts `[busy_requeue]`; corrupt stops `[job_change]` |
| W6b | A corrupt database in a handler fails the job | corrupt halts `[handler]`; corrupt stops `[handler]` |
| W7 | A lost lease raises out of the run | stalled holder (`jobs_run` 0) |
| W8 | Unknown kinds claimed | unknown kind |
| W9 | The acquire-time relocation check removed | none (see "Open items") |
| W9c | Relocation never noticed (both checks removed) | all four relocation tests that relocate |
| W10 | `should_preempt` ignored | preemption (`attempts` 1, not 2); requeue error retried |
| W11 | A failed job change dropped, not kept pending | requeue error, finish error, readonly at a job change, backoff |
| W12 | A disk-full finish not turned into a disk pause | disk full at a job change; backoff |
| J1 | The claim takes paused jobs | enqueue; cpu-heavy; two jobs tests |
| E1 | Hold the whole run, not the budget | long run (2.56 s against 1.9 s); alternation |
| E2 | No hold | 11 tests in epoch and busy cap |
| E3 | A busy run counted as idle | busy run is not idle `[busy, lease_lost]` |
| E4 | A corrupt reopen retried | corrupt halts `[reopen]`; corrupt reopen at release |
| E4b | A corrupt count write retried | corrupt halts `[count_write, reopen]` |
| E5 | The named unit ignored | named unit `[named, inner]` |
| E5b | A subject without a unit | named unit `[ended, caught]` |
| E6 | An open failure never counted after a failed open | failed reopen; two release tests |
| E7 | Crash-loop limit off by one at recovery | none (that path is `test_jobs.py`'s; replaced by E7b) |
| E7b | The open-failure crash limit off by one | crash limit (`[0, 1, 2, 3]`) |
| E8 | A handler's busy fails the job | 19 tests |
| E9 | Lease lost at a job change kept | busy requeue loses the lease; busy run not idle `[lease_lost]` |
| E10 | Lease lost while settling an open failure, not given up | none (see "Open items") |
| E11 | Another count-write error halts | other count write retried |
| B1 | The cap at twice its value | 6 tests |
| B2 | A commit keeps `busy_s` | commit resets; commits between busy runs |
| B3 | `busy_s` counts the hold only | 7 tests |
| B4 | The key's minimum 0 | key test (`DID NOT RAISE`) |
| B5 | No `run_s` in the busy report | report `[cap, cancel]` |
| B6 | The cap read at each requeue | cap is read when the loop starts |
| J2 | Running limit off by one | claim order and limit; configured limit |
| J3 | Preemption below the limit | configured limit |
| J4 | A paused job's cancel ignored | pause, cancel, resume |
| J5 | The estimate not stored | MST-090 |
| M1 | Rollback journal in place of WAL | none (see "Open items") |
| M2 | Read transactions `BEGIN IMMEDIATE` | readers not blocked (at its first read: weak, see "Open items") |
| M3 | A pause of a queued job lost | concurrent registry and job writers |

The preemption test was weak at HEAD: it passes with W10 planted (run against HEAD's copy of
the test in the worktree: `1 passed`). It now also asserts `attempts == 2`, which fails on W10.
The busy-cap faults (B1 to B6, E2, E8) and E1 were run again on the final `test_busy_cap.py`
and `test_epoch_guard_m1.py`, after the changes below; each failed the same tests.

## Failures seen under load, and what changed

Two earlier sets of ten runs at `-n 8`, and the fault runs, showed three failures, while the
other implementers ran their own suites at the same time.

| Test | What failed | Cause | Change |
|---|---|---|---|
| `test_stalled_holder_stops_when_resumed` | The successor did not finish the job in 90 s (twice, in fault runs whose faults do not touch this path) | `wait_for` polls every 0.1 s and the units were 0.1 s, so the suspend often came during a unit's checkpoint transaction. A process suspended inside a write transaction keeps the write lock, so no successor can write | The test suspends once unit 2's key is in the exec file, which the handler writes before the unit's sleep. Units are now 5 × 0.5 s, which leaves 0.4 s after the poll. The heartbeat's registry write is a remaining window of a few milliseconds per second; it was there at HEAD too |
| `test_job_that_commits_a_unit_between_busy_runs_is_not_failed` | The first busy requeue reached the cap of 1 s (`busy_s=1`, a heartbeat write that took 0.28 s) | A run that commits a unit writes inside the run. The write can wait behind another write, and the wait counts twice, as run and as hold. The margin was 0.35 s | This test has its own cap of 2 s and runs of 0.4 s (`COMMIT_CAP_S`, `COMMIT_WORK_S`). That leaves 0.95 s of margin, and two steps (2.1 s) still reach the cap, so B2 fails it. Marked `slow` (2.6 s). The other busy-cap tests write nothing inside the run and keep the cap of 1 s |
| `test_long_run_that_fails_busy_is_held_only_for_the_busy_budget` | `again - raised` was 641 s | The machine slept during that run (the run log's timestamps have 10-minute gaps); the marks were wall-clock times | `again - raised` uses `time.monotonic()`. `held_s` still compares wall time with `not_before`, as it must |

## Budget

`tools/test_budget.py` exited 0 on each of the ten final runs. Slowest tests (largest of the ten
runs): yield 10.7 s, stalled holder 6.8 s, alternation 6.6 s, crash recovery 5.7 s, relocation
churn 5.0 s, backoff 4.6 s, competes 4.2 s, long run 4.0 s. All of these are `slow`. The
slowest unmarked test took 1.87 s.

Markers this task adds, and why:

| Test | Reason |
|---|---|
| `test_disk_full_pauses_the_job_until_resume`, `test_disk_full_at_a_job_change_pauses_the_job_for_disk` | The check that nothing is retried until `resume` must outlast an election poll, which is the first delay of a disk retry. That sits between two job runs, about 2.1 to 2.6 s under load (over budget in 9 of 10 earlier runs) |
| `test_disk_full_pause_backs_off_and_honours_a_yield` | The backoff's own intervals: one poll, then two |
| `test_slow_busy_jobs_leave_stop_and_other_work_served` | Each busy run lasts two ticks by design (2.17 s once under load) |
| `test_a_busy_run_is_not_idle_time` | A run must outlast `idle_exit_s` |
| `test_long_run_...`, `test_two_busy_jobs_...` | The run must outlast the busy budget |
| `test_job_that_commits_a_unit_between_busy_runs_is_not_failed` | Two busy runs of about 1.05 s, the margin a run that writes needs |

Removed: `slow` on `test_busy_seconds_add_the_run_and_the_hold` (now 1.5 s at most).

## Commands and results

| Command | Result |
|---|---|
| `uv run python tests/tools/test_timing_scan.py <the seven files>` | `no offenders` |
| `uv run pytest -n 8 <the six files>`, ten times, each with `--junitxml` | 118 passed each time, 22.5 to 23.1 s |
| `uv run python tools/test_budget.py <each JUnit file>` | exit 0, ten times |
| `uv run --isolated --python 3.12 pytest <the six files>` | 118 passed |
| `uv run pytest --serial tests/storage/test_multiprocess.py` | 1 passed, 1 deselected |
| `uv run ruff check` | `All checks passed!` (exit 0) |
| `uv run ruff format --check` | 276 files already formatted |
| `uv run pytest` | 1994 passed |
| `uv run pytest --serial` | 7 passed, 1997 deselected |
| `uv run --isolated --python 3.12 pytest` | 1994 passed |
| `uv run python tools/trace_check.py --milestone M0` | untested 0 |
| `... --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested 0 |
| `... --milestone M1 --phase I1 --phase-map ...` | untested 1 (RDM-225), as before |

## Deviations and assumptions

- **`test_multiprocess.py` keeps `max_ms <= 100`.** The audit suggests 1 s. The test is marked
  `serial`, so it runs alone, not under `-n`. It did not fail in any run, and a looser bound
  would catch less.
- **"Count requeues, not seconds"** is read as: the alternation test waits for a count of
  busy runs (`ALTERNATIONS`), not a span of time; and the long-run test's time is cut by
  shrinking the busy budget (busy timeout 100 ms) rather than by counting. Its subject is how
  long the hold is, and that has to be measured in seconds.
- **Fixture-only changes.** Most unchanged tests changed only in setup: `make_corpus` in place
  of `create_corpus`, the `timing` overrides, and `worker_kit` in place of the local `Env` and
  `Loop`. A planted fault for each of these is not recorded. They rest on Task 11's template
  checks, on `worker_kit` passing the same tests, and on the faults above, which turn many of
  those tests red too (W3, E2, E8, J1, J2).
- **Deletion-only edits** (`in (True, False)`, `active_count() >= 1`, `LeaseLost is LeaseLost`,
  the dataclass-fields half of MST-090) have no fault of their own: each removed line passed
  for every implementation.

## Changes I would make to `timing.py` and `lease_kit.py` (not made; Task 8's files)

- `timing.py`: export the worker tick at the test timings
  (`TICK_S = min(max(ELECTION_POLL_S / 4, MIN_TICK_S), MAX_TICK_S)`). `worker_kit.py` computes
  it from `worker.MIN_TICK_S` and `MAX_TICK_S`, and Task 12's `rebuild_kit` has its own form.
- `lease_kit.WorkerSteps`: say in its docstring that it counts one step per corpus per pass. In
  a loop that serves two corpora, `wait(n)` is about `n / 2` passes.

## Open items

1. **W9 survives (here and at HEAD):** nothing tests `_acquire`'s own relocation check
   (`STO-155`, "never take the lease for a database the registry no longer names"). The
   refresh follows the move within one poll, before the job becomes due. A test would have to
   stop the refresh and make a job due at once. I propose a new requirement-tagged test in the
   next storage task; I did not add one, since that is new coverage, not this task's audit work.
2. **E10 survives (not a changed test):** in `_settle_open_failure`, removing the `_lost` call on
   `LeaseLost` leaves the tests green, because the next lease operation also finds the loss.
   It is either an equivalent mutant or a gap in `test_lease_lost_while_counting_an_open_failure_stops`.
3. **STO-230 does not tell WAL from a rollback journal (here and at HEAD):** M1 (journal mode
   DELETE) passes the readers test, because the holder's short write transactions block
   readers only while they commit. M2 fails it only because a read-only store refuses `BEGIN
   IMMEDIATE`. A stronger test would hold one write transaction open for longer than the
   bound while the readers run.
4. The heartbeat thread's registry write remains a window of a few milliseconds per second in
   which suspending the stalled holder would block its successor (present at HEAD too).
