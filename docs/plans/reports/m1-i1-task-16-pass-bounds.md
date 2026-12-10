# M1 I1 Task 16: wall-clock upper bounds across worker passes and lease steps

Task: a CI-only failure in M1 phase I1 Task 16 (plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`,
RDM-224, choice 5), and a sweep for its siblings. CI run 48483289713, Windows Python 3.13 (a
loaded hosted runner):
`tests/storage/test_worker.py::test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191`
failed at line 776, `assert 2 * poll <= gaps[2] < 2.75 * poll`, gaps
`[0.000146, 1.111, 3.419]`. The same log shows `lease.release took 1.49 s`.

`src/` is unchanged. Every change is in a test or in test support.

## Items handed over

| Item | How it was met | Test that shows it |
|---|---|---|
| Reproduce first, with slow passes injected in `src` in a scratch worktree | Done: 1.7 s per pass in `_Runner._step` fails HEAD's test at line 776 (below) | the reproduction runs below |
| Rewrite `gaps[1]` and `gaps[2]` upper bounds in the pass form of `81909a4`; keep the lower bounds | Done | `test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191` |
| Show the new form passes under the injection, and fails on the doubled backoff and on the retry at every tick | Done, plus two further mutants | mutant table below |
| Sweep `tests/storage/` and `tests/ingest/` for other upper bounds across passes or lease steps; convert or keep with a reason | Done: 4 more converted, the rest kept with reasons; `tests/ingest/` has no timing | sweep table below |

## Reproduction (HEAD's test, scratch worktree)

Injected `time.sleep(1.7)` at the start of `_Runner._step` (before its `now` is read):

```
>       assert 2 * poll <= gaps[2] < 2.75 * poll, gaps
E       AssertionError: [0.00013512501027435064, 1.7144566249917261, 3.924072875001002]
E       assert 3.924072875001002 < (2.75 * 1)
tests/storage/test_worker.py:776: AssertionError
```

Same line and the same shape as CI (CI: `gaps[2]` 3.42 s). A second injection, 1.5 s in the run
loop between passes (outside `_step`), fails HEAD's test the same way (`gaps[2]` 3.52 s).

## The main conversion: STO-288 disk-pause backoff

The test now spies `_Runner._step` for alpha's passes (start, end). It keeps, in seconds:
`gaps[0] < poll` (see the sweep table), `gaps[1] >= poll`, `gaps[2] >= 2 * poll`. Each upper
bound becomes: no whole pass starts after `calls[i] + interval + poll/4` and ends before
`calls[i+1]`. The quarter poll covers the clock reads between the spy's stamp of the failed
write and the worker's `retry_at` (as at C3).

| Run (scratch worktree) | Result |
|---|---|
| New test, 1.7 s per pass injected in `_step` (3 runs) | 3 passed |
| New test, 1.5 s between passes injected in the run loop (2 runs) | 2 passed |
| New test, no injection | passed |
| M1 doubled backoff: first delay `2 * poll_s` (2 s, then 4 s) | failed: `passes after interval 1 that did not retry: [(1.276, 1.276), (1.531, 1.531), (1.783, 1.783)]; gaps [0.00007, 2.04, 4.08]` |
| M2 retry at every tick: `retry_at = 0.0` for a full disk | failed: `assert (0.0072 >= 1)` (lower bound) |
| M3 second interval doubled: `4 * retry_delay` (1 s, then 4 s) | failed: `passes after interval 2 that did not retry: [(2.29, 2.29), ... (3.81, 3.81)]; gaps [0.00007, 1.03, 4.07]` |
| M4 no doubling: `delay = poll_s` (1 s, then 1 s) | failed: `assert (... 1.022 >= (2 * 1))` (lower bound) |

## Sweep: every wall-clock upper bound across worker passes or lease steps

Searched `tests/storage/` and `tests/ingest/` for asserted upper bounds on elapsed time
(`< k * poll`, `< k * timing.X`, `< deadline`, `elapsed <`, `monotonic() - x <`, age and gap
bounds). `tests/ingest/` has none. Deadline loops that only bound a condition wait
(`WAIT_S` 30 s, `deadline` 20 to 60 s, `wait_beats`) are waits, not spec bounds, and are not listed.

| Bound | Interval holds | Decision |
|---|---|---|
| `test_worker.py` disk-pause `gaps[1] < 1.75 poll`, `gaps[2] < 2.75 poll` | passes, ticks | **Converted** (above) |
| `test_worker.py` disk-pause `gaps[0] < poll` | one job change: the finish, then the disk pause in the same `_leave`; no pass, tick or write between (the fake `finish` raises at once) | Kept: no pass sits in the interval |
| `test_worker.py:141` idle exit `< 15` | one loop with no corpus, idle after 0.5 s | Kept: 14.5 s margin; a loop that never idles hangs to the test's timeout instead |
| `test_worker.py` STO-191 yield stay (`after[0]` and passes) | | Already pass-based (`81909a4`) |
| `test_lease_os_lock_retry.py` STO-343 heartbeat mean gap `< 1.5 HEARTBEAT_S` from the row's stamps | each gap holds the previous beat's registry write (the stamp is taken before the write) | **Converted**: spy on the heartbeat thread's `_beat`; the mean wait from the end of one beat to the start of the next is under 1.5 heartbeats |
| `test_lease.py` STO-194 `heartbeat_age_s < 2` after a beat | the beat's write, the test's poll and the status read | **Converted**: the age is bracketed by the test's own age of the same stamp just before and after `status` |
| `test_epoch_guard_m1.py` STO-055 `again_s < TICK_S + BUSY_BUDGET_S + 3.0` | the requeue write, the passes of the hold, the claim write | **Converted**: no whole pass starts after `not_before` (plus a tick) and ends before the second run |
| `test_slots.py` STO-163 `seen - free_at <= POLL_S + 1.0` | the survivor's passes (another process), its claim write, this test's read | **Converted**: the survivor logs its passes (`worker_entry --pass-log`); no whole pass starts after the slot is seen free (plus 0.1 s) and ends before the job's `started_at` |
| `test_epoch_guard_m1.py` STO-055 `held_s <= TICK_S + BUSY_BUDGET_S + 0.5` | from the handler's raise to `not_before`, which `_apply` computes before the requeue write | Kept: no pass and no write in the interval |
| `test_epoch_guard_m1.py:830` `runs["busy"] <= IDLE_EXIT_S / TICK_S + 3` | a count of claims in the idle window | Kept: an upper bound on a count; slow passes make fewer claims, not more |
| `test_epoch_guard_m1.py:1370` stop honoured `took < 10` | the current 0.5 s run, two lease releases | Kept: 9.5 s margin over a run, room for several 1.5 s writes; the red case ends at 15 s by the watchdog |
| `test_lease.py:170` acquire after a kill `< LAPSE_S` | one `try_acquire`: the step-3 registry write and the step-6 corpus write | Kept: no pass or heartbeat in it, two writes against 3 s. The spec-event form (the takeover's `acquired_at` against the killed holder's last heartbeat) would bring the process exit into the interval, which the testing rules forbid measuring across. Residual risk: two writes of 1.5 s each |
| `test_lease.py:682` step-6 busy retry `calls[2] - calls[0] < 3 HEARTBEAT_S` | two `Event.wait(heartbeat_s)` in `_become_holder`; the fake raises at once, no write between tries | Kept: no write or pass in the interval, 1 s margin over two waits |
| `test_lease_lost_mutex.py:185` lost-lease release `took < 4.0` | one heartbeat slice (0.1 s) and one `lease.release` write | Kept: one write, 2.5 s above the slowest write seen in CI (1.49 s); the red case waits out the 5 s join |
| `test_lease_released_at.py:129` `waited < 15.0` | a lapse (3 s) and the retry loop | Kept: 12 s margin |
| `test_lease_os_lock_retry.py:1055` `< WAIT_S` | the kit's retry of a disk I/O error, 0.3 s budget | Kept: 30 s margin |
| `test_reopen_after_crash.py:878` `< budgets * REOPEN_BUDGET_S + 5.0` | open retries | Kept: generous; not a pass or lease step |
| `test_busy_cap.py` `seen[1] < MAX_BUSY_S` (lines 180, 248, 266), `< COMMIT_CAP_S` (220), `< TICK_S + 2 * (RUN_WORK_S + 1.0)` (464), `run_s < WORK_S + 10` (520) | `busy_s` as the worker computes it: the run's own time plus its hold, no pass | Not in this sweep's class (no pass or lease step; the bound is on a stored quantity). Flag for the coordinator: at line 180 run 1 contains a checkpoint write, so a write slower than about 0.15 s makes `busy_s` reach the cap after run 1, the same family as `41bf295` |
| `test_multiprocess.py:68` reader `max_ms <= 100` | one read while a worker writes | Not in this class (a read, no pass or lease step); a CPU-starved reader could exceed it. Flag only |
| `test_querylog_no_wait.py`, `test_vecfile.py:1421`, `test_sqlite.py:248,281`, `test_m1_schema.py:1593`, `test_purge_superseded_holder.py:534`, `test_querylog.py:112` | no-wait checks of single calls | Not in this class |

## Each conversion: injected run and mutants

All in a scratch worktree of HEAD (`git worktree add --detach`), removed afterwards. "HEAD
test" is the committed test; "new test" is this change's.

### STO-343 heartbeat interval (`test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343`)

| Run | Result |
|---|---|
| HEAD test, `time.sleep(1.5)` inside `_beat`'s registry write | failed: `assert 2.522 < (1.5 * 1)` (mean gap of the row stamps) |
| New test, same injection | passed |
| New test, no injection | passed |
| Mutant: heartbeat at twice its interval (`delay = 2 * self.heartbeat_s`, both lines of `_beat_until_stopped`) | failed: waits `[2.001, 2.001, 2.005, 2.005]`, `assert (8.012 / 4) < (1.5 * 1)` |

### STO-194 heartbeat age (`test_status_heartbeat_age_and_no_worker__STO_194`)

| Run | Result |
|---|---|
| HEAD test, `time.sleep(2.0)` inside `_beat`'s registry write | failed: `assert (2.0566 ... < 2)` |
| New test, same injection | passed |
| New test, no injection | passed |
| Mutant: the age read from `acquired_at` instead of `heartbeat_at` | failed: `(0.061, 1.077, 0.063)`, `1.077 <= 0.063` false. HEAD's test **passes** on this mutant (1.08 s < 2) |
| Mutant: the age doubled | failed: `(0.070, 0.143, 0.071)` |

### STO-055 re-claim after a busy hold (`test_long_run_that_fails_busy_is_held_only_for_the_busy_budget__STO_055__STO_162`)

| Run | Result |
|---|---|
| HEAD test, 1.7 s and then 2.5 s per pass in `_step` | passed (the 1.4 s hold absorbs one slow pass) |
| HEAD test, 1.7 s per pass plus 1.5 s inside the `job.claim` and `job.requeue` writes | failed: `assert 4.739 < ((0.25 + 1.15) + 3.0)` |
| New test, same injection (2 runs) | 2 passed |
| New test, 2.5 s per pass | passed |
| New test, no injection | passed |
| Mutant: the claim takes a job only 3 s after its `not_before` (`strftime(..., not_before, '+3 seconds') <= ?` in `claim_next`) | failed: 11 passes from 1.80 s to 4.36 s after the raise that did not claim; held 1.40 s. HEAD's test also fails (4.65 s) |

### STO-163 slot freed (`test_cpu_heavy_limit_across_corpora__STO_163`)

| Run | Result |
|---|---|
| HEAD test, 1.7 s per pass plus 1.5 s inside the `job.claim` write (both in the worker processes) | failed: `assert (126097.52 - 126094.32) <= (2 + 1.0)` |
| A first form, `started_at` against the mark in seconds (no pass log), same injection | 1 passed, 1 failed (5.21 s): the previous pass's claim write is still in the interval, so this form was dropped |
| New test, same injection (3 runs + 2 runs) | 5 passed |
| New test, no injection (12 runs in a row) | 12 passed |
| Mutant (FB13b-F3): a freed slot tried only every `2 * election_poll_s` (a gate in `_claim_and_run`) | failed 5 of 5, each with 6 passes after the mark that did not claim |

Two further changes in this test, both needed by the pass form:

- After the kill the test reads the job through a queue without the slot probe. With the probe,
  `SqliteJobQueue.get` calls `CpuHeavySlots.available()` for the `STO_CPU_HEAVY_WAIT` notice,
  which takes the slot and gives it back; the test polled it every 0.05 s, so a survivor's try
  could meet the test's probe and fail. One no-injection run of the pass form failed that way
  (a pass 0.11 s after the mark that did not claim) before this change; 12 runs after it
  passed. The old test had the same interference, hidden by its 1 s margin; its comment said
  the slot "is then not asked again", which was not true of `get`.
- The test's election poll goes back to the shared test value (it was `2 * ELECTION_POLL_S`,
  only so the old seconds bound could tell the FB13b-F3 mutant apart). The pass form does not
  depend on it, and the shorter tick fits more passes before a gated try.

`tests/support/worker_entry.py` gains `--pass-log FILE` (its own option, removed before the
arguments reach `main`): it wraps `_Runner._step` to append `start end` on the wall clock per
pass. `read_pass_log` reads it back, leaving out a line still being written.

## Files changed

- `tests/storage/test_worker.py`: the disk-pause backoff bounds.
- `tests/storage/test_lease_os_lock_retry.py`: the STO-343 interval bound; the now unused `parse_utc_text` import removed.
- `tests/storage/test_lease.py`: the STO-194 age bracket.
- `tests/storage/test_epoch_guard_m1.py`: the STO-055 re-claim bound.
- `tests/storage/test_slots.py`: the STO-163 slot bound, the unprobed queue, the shared poll.
- `tests/support/worker_entry.py`: `--pass-log` and `read_pass_log`.
- `docs/plans/reports/m1-i1-task-16-pass-bounds.md`: this report.

## Requirement IDs covered by passing tests

STO-288, STO-191 (disk-pause test), STO-343, STO-194, STO-055, STO-162, STO-163: the changed
tests pass in the runs below. No requirement loses a test.

## Deviations and assumptions

| Point | Reading |
|---|---|
| The pass form is stricter than "within `election_poll_s`" for STO-163 | Spec 02 STO-163: "Before each claim the holder tries to take a free slot without waiting", so the first pass after the slot frees takes it. The spec's test sentence ("starts within `election_poll_s`") is met by that |
| The STO-343 bound is now on the wait between beats, not on the stamps' gap | The test's docstring states its purpose: "the heartbeat keeps its interval" while the hook blocks. A hook on the heartbeat thread would lengthen the wait, so that defect still fails it; a beat's own slow write no longer does |
| The 0.1 s `CLOCK_SLACK_S` and the quarter-poll and tick slacks are `[CAL]` | Each covers only clock reads around a stamp, not a pass or a write |
| `test_busy_cap.py:180` and `test_multiprocess.py:68` are flagged, not changed | Outside the class the dispatch names (passes and lease steps); a change there is the coordinator's call |

No plan, spec or kickoff text changed, so no CH row is proposed.

## Runs (completed by the coordinator)

The agent stopped at a usage limit before these; the coordinator ran them on the same tree.

| Run | Result |
|---|---|
| The six changed or affected files with `test_multiprocess.py` and `tests/tools/test_timing_scan.py`, 10 times at `-n 8` | 128 passed every time, 41 to 42 s |
| `uv run ruff check`, `uv run ruff format --check` | clean |
| `uv run pytest` (3.13) | 2098 passed, 79.6 s |
| `uv run pytest --serial` (3.13) | 7 passed |
| `uv run --isolated --python 3.12 pytest` | 2098 passed, 83.0 s |
| `uv run --isolated --python 3.12 pytest --serial` | 7 passed |
| Budget tool on both junit files, `--total-limit 300` | 1 unmarked test over 2.0 s (`test_unknown_directory_fails_collection__RDM_222`, 2.75 s, a pytest child); every pytest-child test in `tests/tools/test_test_suites.py` is now marked `slow` (three more) |

## Also in this commit (coordinator)

- `tests/storage/test_busy_cap.py`, `test_job_busy_every_run_fails_at_the_first_requeue_reaching_the_cap__STO_347` (flagged above): run 1 can reach the 1 s cap alone under load. Reproduced in a scratch worktree with a 1.2 s delay in run 1 (`AssertionError: [0.0]`, the shape of CI run 48482078613); the test now accepts the cap reached after run 1 or run 2, the fix passes under the same delay, and the mutant that fails a job at its first busy requeue whatever the cap (`total >= 0` in `jobs.py`) fails it on `done.busy_s >= MAX_BUSY_S`.
- `tests/storage/test_multiprocess.py:68` (`max_ms <= 100`) is left as it is: it has not failed in any CI run; it stays listed for the next CI failure review.
