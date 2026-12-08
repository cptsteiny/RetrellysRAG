# M1 I1 Task 8: test timings, the timing scan and the lease files

Task 8 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` (choices 4 and 5; RDM-224 (1)).
Audit worked through: `docs/plans/reports/test-audit-storage-concurrency.md`, sections for
`test_lease.py`, `test_lease_os_lock_retry.py`, `test_lease_start_checks.py`,
`test_lease_released_at.py` and `test_lease_lost_mutex.py`, with its parallel-safety notes, top
recommendations and fixture items where they name these files.

## Items handed over

The dispatch handed over no review findings. Its constraints, and how each was met:

| Constraint | Met by |
|---|---|
| Steps 1 to 3 before step 4; step 4's runs only after Task 11's commit | Steps 1 to 3 and every planted fault ran before Task 11's commit; the step-4 runs below started after it (section "Runs") |
| Not editing Task 11's files | None of `db_fixtures.py`, `store_fixtures.py`, `maint_fixtures.py`, `schema_fixtures.py`, `tests/storage/conftest.py` or the storage data files was edited; `timing.py` and `lease_kit.py` import `make_registry` from `store_fixtures.py` unchanged |
| Planted fault per changed test, in a scratch worktree, never `git stash` | Section "Planted faults": a worktree at HEAD with this task's test files copied in, `src/` changed one line at a time, removed with `git worktree remove --force` |

## Files

| File | Change |
|---|---|
| `tests/support/timing.py` (new) | The test timings (heartbeat 1 s, lapse 3 s, election poll 1 s, `IDLE_EXIT_S` 0.5 s `[CAL]`), `MARGIN_S`, `RACE_LAPSE_S`, named invalid values (`NEGATIVE_S`, `INVALID_LAPSE_S`, `lapse_below_rule`, `heartbeat_above_rule`), `idle_exit_after(polls)`, and the functions that write the timings into a test's configuration: `worker_overrides`, `timed_registry`, `apply_timings`, `worker_toml` |
| `tests/support/lease_kit.py` (new) | `Child` (a `lease_holder` child), `LockProbe` (this module as a child: it tries `worker.lock` every 0.05 s and says `miss` per failed try), `LeaseEnv` (one corpus with the test timings; `close` resumes and stops every child tree through `tests/support/procs.py`, releases each kept lease, closes probes and stores), `lease_env` (the body of an `env` fixture), tick counters (`LeaseEnv.wait_beats`, `LockProbe.never_takes`, `WorkerSteps`), `wait_row_older`, `stop_heartbeat`, `insert_source`, `age_s` |
| `tests/tools/test_timing_scan.py` (new) | The RDM-224 (1) scan, its `PENDING` set, `timing_offenders(paths)` and a command line for Tasks 9 to 13 |
| `tests/storage/test_lease.py` | Kit and timings; one merge; condition and tick waits; `slow` markers |
| `tests/storage/test_lease_os_lock_retry.py` | Kit and timings; three folds; two mega tests split; tick-counted negatives; `slow` markers adjusted |
| `tests/storage/test_lease_released_at.py` | Kit and timings; one fold; the 6 s negative poll replaced; a constant-against-itself assertion removed |
| `tests/storage/test_lease_lost_mutex.py` | Timings; fixed 2.5 s sleeps replaced by a count of the heartbeat's tries for the mutex |
| `tests/storage/test_lease_start_checks.py` | Timings; the fixed 3 s negative sleep replaced by worker passes; idle exits from `timing.py`; one worker run ended on its condition |
| `docs/plans/reports/m1-i1-task-08.md` | This report |

## Requirements covered by passing tests

RDM-224 (1): `tools/test_timing_scan.py::test_timings_come_from_the_fixture__RDM_224`,
`::test_timing_scan_finds_each_planted_form__RDM_224`,
`::test_timing_file_is_exempt_and_offenders_name_their_file__RDM_224`. Every requirement the five
lease files covered before keeps a passing test (MST-031, MST-032, STO-053, STO-097, STO-111,
STO-113, STO-115, STO-116, STO-190, STO-193 to STO-198, STO-255, STO-257, STO-279, STO-283,
STO-288, STO-289, STO-342, STO-343); no test named in a requirement map was removed or renamed.

## Red runs (step 2)

The scan test was written first and run on the unconverted tree:

```
FAILED tests/tools/test_timing_scan.py::test_timings_come_from_the_fixture__RDM_224
E       AssertionError: set these from tests/support/timing.py (RDM-224):
E         tests/storage/test_lease.py:88: keyword: data__worker__heartbeat_s=1
E         tests/storage/test_lease.py:89: keyword: data__worker__lapse_s=3
E         tests/storage/test_lease.py:90: keyword: data__worker__election_poll_s=2
E         tests/storage/test_lease.py:490: pair: env.cfg.write_user('data.worker.lapse_s', 60, actor='test')
E         tests/storage/test_lease_lost_mutex.py:56: keyword: data__worker__heartbeat_s=1
...
E         tests/storage/test_lease_os_lock_retry.py:293: keyword: data__worker__heartbeat_s=int(HEARTBEAT_S)
...
E         tests/storage/test_lease_start_checks.py:754: keyword: idle_exit_s=3
FAILED tests/tools/test_timing_scan.py::test_timing_file_is_exempt_and_offenders_name_their_file__RDM_224
E       assert (True and [Offence(path...tor='test')")] == []
2 failed, 1 passed in 0.43s
```

The planted-form test was shown red against a scanner with each form's branch removed (a copy
of the test module run from a scratch directory, one branch disabled per run): it failed with
`('keyword_dunder', [])`, `('default_idle', [])`, `('dict_dunder', [])`, `('pair_call', [])`,
`('subscript', [])` and `('toml_table', [])` in turn, and with every branch disabled at once.

`PENDING` holds the twelve files the scan reports outside the lease files: `tests/config/`
`test_lapse_rule.py`, `test_registry.py`, `test_takes_effect.py`, `test_userfile.py`;
`tests/ingest/test_propagate.py`; `tests/storage/` `test_epoch_guard_m1.py`,
`test_multiprocess.py`, `test_purge_superseded_holder.py`, `test_rebuild.py`, `test_slots.py`,
`test_vecfile.py`, `test_worker.py`. The lease files were never in it.
`test_busy_cap.py` and `test_worker_relocation.py` hold no literal timing (they take theirs from
`test_worker.py`) and are not listed.

## Audit items, per file

"Fault" names the planted fault of section "Planted faults" the changed test fails on.

### test_lease.py

| Audit item | What changed | Fault |
|---|---|---|
| MERGE :949 `test_a_stale_row_is_not_confirmation__STO_198` into :888 | Its stale-row step opens `test_lapsed_holder_renews_before_a_content_write__STO_198`: a row aged by hand is renewed before the first write; the margin and lapse steps follow. The standalone test is deleted | F6 (stale-row branch taken as confirmation), F7 (no renewal) |
| Cost: :818 `sleep(3.5)` | `env.wait_row_older(LAPSE_S + 0.2)`: measured from the stalled holder's own `heartbeat_at` | F8 (step 5 never applies: `DID NOT RAISE RagError`) |
| Cost: :888 `sleep(2.3)`, `sleep(3.5)` | `wait_row_older(MARGIN_S + 0.2)` and `wait_row_older(LAPSE_S + 0.2)` | F6, F7 |
| Cost: :518 `sleep(1.4)` "one heartbeat"; :535 10 s lapse poll | `env.wait_beats(1)`; the lapse is now checked at the moment the dead holder's beat is older than `lapse_s` (`wait_row_older`), not by a 10 s poll | F3: `STO_NO_WORKER` only past twice the lapse fails (`[] == ['STO_NO_WORKER']`) |
| Cost: :359 and :595 duplicate generation numbers of :263 and :799 | Kept: both still own the process-level takeover (fence and lock after a kill or a lapse), which no cheaper test has; each waits one lapse by design | F10, F11 |
| Cost: :399 readers (40 writes, 3 reader children) | Kept: 1.7 s in its call phase, under budget | F32 (`'delete' == 'wal'`) |
| xdist: lapse 3 s vs a starved heartbeat in the race test | The race test's lapse comes from `timing.RACE_LAPSE_S` (60 s, as before) | F11 (`1 >= 20`) |
| Fixed negative wait (not in the audit): `test_holder_stalled_inside_a_unit...` `sleep(0.5)` then `fence == 1` | `env.wait_beats(2)`: two of B's heartbeats while its step 6 waits for A's write lock | F8 |
| Condition loops (yield, logging) | `wait_for`; the yield test now asserts after two of the holder's beats (`wait_beats(2)`, the beat after the request read it); the logging test keeps its 6 s bound (`2 * LAPSE_S`) | F2 (`False is True`), F4 |

### test_lease_os_lock_retry.py

| Audit item | What changed | Fault |
|---|---|---|
| MERGE :615 into :496 | `test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies` now holds three heartbeats with the due flag set and the runner paused: no hook runs, the flag stays, `_both == (True, False)`. Deleted `test_heartbeat_thread_runs_no_file_check__STO_111` | F13 (heartbeat thread runs the hooks: times out waiting for the due flag, since the hook cleared it), F14 |
| MERGE :670 into :496 | The first loop asserts the row (`holder_id`, `holds_os_lock 0`) and `c.lost(token) is False` at every poll over three beats. Deleted `test_hooks_never_run_while_another_process_holds_the_lock__STO_343` | F14 (`1 == 0`: a hook ran while A held the lock) |
| MERGE :807 with :578 | Folded rather than parametrized: on reading, :807 moves the row before the stalled owner dies, so C's next beat (not its flag write) finds the loss and C never takes the lock; :578 drives the flag-write seam itself. :578 now asserts the whole row unchanged (`d_row == moved[0]`), as :807 did, and is renamed `..._STO_111__STO_342`. Deleted `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342` | F12 (zero rows not taken as `LeaseLost`: `True is False` on the due flag) |
| Cost: 10-beat waits at :532 and :664 | Three beats each (`wait_beats(3)`); in :532 a lock probe must also fail `PROBE_TRIES` (10) tries | F14 (`5 == 2` in the once-at-acquire test) |
| Cost: :780 waits `2 * LAPSE_S` | Counts four beats written while the hook blocks (more than a lapse); asserts the lease kept and writes disallowed at every poll, and the beats' own stamps: mean gap under 1.5 heartbeats `[CAL]` | F18, the twice-interval mutant (`delay = 2 * self.heartbeat_s`): fails, stamps 2.03 s apart |
| Cost: :688 five scenarios in one 180 s test | Split in three: (a)+(e) `test_file_write_functions_follow_the_hook_outcome`, (b)+(c) `test_hook_failure_at_a_step_3_acquire__STO_343__STO_195` (no stalled owner, 0.1 s), (d) `test_hook_whose_fenced_write_is_refused_gives_the_lease_up__STO_343__STO_195` | F15, F16, F17 |
| Cost: :907 six scenarios, 6 probes, `never_takes` 1.5 + 3 + 1.5 + 3 + 1 + 1 s | Split in four tests, (3) parametrized by `fail_on`; each `never_takes(seconds)` is now `never_takes(tries)`: 3 failed tries show the probe has started, `PROBE_TRIES` (10) show the lock stays held while the hook blocks | F19 (lock freed before the hooks: `[('enter', False, False)]`), F20, F20b |
| Cost: `wait_for`/`never_takes` poll at 0.1 to 0.2 s | Kept; liveness waits raised from 15 s to `WAIT_S` (30 s). None of them is an interval bound: the intervals have their own tests (F9, F18) | — |
| Helper duplication (`Child`, `Env`, `row()`, `sql()` in four files) | Replaced by `lease_kit.py` in all four, and in this file's `Env`, which adds only its runner threads and worker loops | every fault of the file |
| `slow` markers | Kept on the tests that wait a lapse; removed from `test_lease_lost_from_an_acquire_hook...` (1.2 s); not given to the new split tests under 2 s | — |

### test_lease_released_at.py

| Audit item | What changed | Fault |
|---|---|---|
| MERGE :344 newer-than-lapse into :215 | :215 asserts, at every refused try of its loop, that the row is unchanged while the released row is younger than `lapse_s`; it already asserted the first refusal and `waited >= LAPSE_S - 0.5` from the stamps. Deleted `test_released_row_newer_than_lapse_is_not_taken__STO_342` | F24 (age ignored: taken at the first try) |
| Cost: :317 6 s negative poll | Three refused tries at once, then one more once the row's `heartbeat_at` (A's last beat, the only stamp the row holds) is older than `lapse_s` | F25 (null `released_at` taken as old), F26 (`heartbeat_at` read for a released row: taken after the wait) |
| Cost: `stalled_then_released` shared by four tests | Not shared: each test needs its own suspended lock owner, a live process that a copied data home does not carry. Three tests use it now (one fewer) | F8, F24, F27 |
| Sub-assertion `REGISTRY_VERSION_NEEDED == 2` (:419) | Deleted (a constant against its literal) | F39: the refusals still fail when the version needed drops to 1 |
| Fixed `sleep(0.01)` in `test_release_writes_released_at` | Kept: it makes a second write land in another millisecond; the assertion after it is not negative evidence of time | F38 |

### test_lease_lost_mutex.py (all KEEP)

| Audit item | What changed | Fault |
|---|---|---|
| `sleep(2.5)` at :106 and :125, judged acceptable by the audit | Plan step 3 and choice 5 ask for ticks: `CountingMutex` wraps the lease's mutex and counts the heartbeat thread's timed tries (the 0.1 s slices of its give-up loop). Test 1 waits for 11 tries (`TRIES_PAST_A_BEAT`, past the beat at which it would next have run) before letting the mutex go; test 2 waits for 3 tries before releasing | F22 (one try only: "the heartbeat stopped trying"), F23 (release not ending the retries: `5.01 < 4.0` fails) |

### test_lease_start_checks.py (all KEEP)

| Audit item | What changed | Fault |
|---|---|---|
| Cost: :521 fixed `sleep(3.0)` "several worker ticks" | `WorkerSteps` counts `_Runner._step`; the test waits for two worker passes with the rebuild due and no `worker.lock`, then asserts nothing ran | F28 (vector kind claimed without the lock) |
| Timings from `test_rebuild.WORKER` | `LEnv` merges `timing.worker_overrides()`; the `WORKER` import is gone | F30, F40, F41 |
| `worker_run(env)` (default 1.0 s idle exit, `test_rebuild.py`), `idle_exit_s=2` and `=3` | `idle_exit_s=timing.IDLE_EXIT_S` everywhere; the hook-lost test runs the loop on a thread until its job succeeds (a condition wait, 3.9 s to 1.3 s), recording any error the loop raises | F16, F30 |
| Coupling: 14 names imported from `tests.storage.test_rebuild` | Kept: moving them edits `test_rebuild.py` (Task 12's file). Open item 2 | — |
| `test_hook_errors__STO_288` five scenarios | Kept: in-process, 1.1 s; splitting gains neither time nor spread | F30 |

## Guards and tick counters this task adds

| Guard or branch | Test that covers it | Mutant it fails on |
|---|---|---|
| Scan: keyword, default, dict, pair, subscript, toml forms | `test_timing_scan_finds_each_planted_form__RDM_224` | Each form's branch removed (red runs above) |
| Scan: the timing file exempt; offenders named by path; the command line exits 1 | `test_timing_file_is_exempt_and_offenders_name_their_file__RDM_224` | Not run as a separate mutant; the red run shows it failing on the unconverted `test_lease.py` |
| `LockProbe.never_takes(tries)` asserts no `held` and a live probe | the release-hook tests | F19 |
| `LeaseEnv.wait_beats` counts row beats | the step-5, once-at-acquire, yield, stalled-unit tests | F13, F14, F2 |
| `WorkerSteps.wait(n)` | `test_checks_wait_for_the_os_lock__STO_115__STO_116` | F28 |
| `CountingMutex` tries, and the "stopped trying" assertion | both `test_lease_lost_mutex.py` tests | F22, F23 |
| Mean heartbeat gap under 1.5 heartbeats `[CAL]` | `test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343` | F18, twice the interval |

## Planted faults

Each fault is a one-line change to `src/` (a regex substitution with a counted match, applied to
a scratch worktree at HEAD into which this task's eight test files were copied; the driver
restored the file after each run). Every collected test of the five files fails on at least one.

| Fault | Change | Failing tests |
|---|---|---|
| F1 | step 3 with no row: `generation = max(fence, jobs_max)` | acquire_procedure, lost_registry_row |
| F2 | `held.yield_flag = False` | yield_request |
| F3 | status: `age > 2 * self.lapse_s` | status_heartbeat_age |
| F4 | the "lease lost" log line renamed | lease_and_storage_logging |
| F5 | verifier re-check ignores a row naming another holder | verifier_looks_at_the_registry |
| F6 | stale-row branch: no renewal | lapsed_holder_renews (merged) |
| F7 | `_renew`: `renewed = True` | lapsed_holder_renews, wall_clock_jump, a_renewal_that_fails (3) |
| F8 | `_takeable`: a holder's lapse never takes | 33 ran, every takeover test of the four lease files (unreadable, stalled, generation, stale holder, stalled unit, released_at x3, os_lock_retry x13) |
| F9 | step 6 busy retry waits 0.01 s | step_6_busy |
| F10 | step 3: a row with `holds_os_lock` is not free | one_holder |
| F11 | `generation = max(row.generation, ...)` (steps 3 and 5) | three_process_race, generation_never_repeats, stale_holder |
| F12 | flag write's zero rows not `LeaseLost` | late_flag_write (folded) |
| F13 | the heartbeat runs the hooks after the take | step_5_holder (merged) |
| F14 | the heartbeat sets the flag and runs the hooks each beat | step_5_holder, once_at_acquire |
| F15 | a failing hook does not stop the list | file_write_functions |
| F16 | `on_acquire` `LeaseLost` escapes `try_acquire` | hook_failure_at_step_3, lease_lost_from_an_acquire_hook[on_acquire], lease_lost_in_a_hook |
| F17 | runner's `LeaseLost` swallowed | hook_whose_fenced_write_is_refused |
| F18 | heartbeat at twice its interval | heartbeat_is_not_delayed |
| F19 | lock freed before the release hooks | before_lock_release, release_holds, halt_and_fenced |
| F20, F20b | release hook entry, exit errors not caught | failing_release_hook[enter], [exit] |
| F22 | give-up loop makes one try | lost_lease_freed_once_the_mutex_is_free |
| F23 | release does not set `releasing` | release_while_the_heartbeat_waits |
| F24 | released row's age ignored | takeover_after_clean_exit (fold) |
| F25 | null `released_at` taken as old | released_row_without_released_at |
| F26 | released row judged by `heartbeat_at` | released_row_without_released_at |
| F27 | step 5 does not re-check the row | step_5_rechecks x2 |
| F28 | worker claims the vector kind without file writes allowed | checks_wait_for_the_os_lock |
| F30 | `keyword_checks` not registered | the seven start-checks tests that run them |
| F31 | `on_acquire` hooks not run | hooks_run_when_acquired |
| F32 | `journal_mode = DELETE` | readers_need_no_lease |
| F33 | the verifier accepts every token | content_writes_need_lease |
| F34 | step 6 `LeaseLost` escapes `try_acquire` | step_6_below_the_fence |
| F36 | `STO_DB_CORRUPT` from a hook treated as a check failure | os_lock_hook_corrupt |
| F37 | step-3 `on_os_lock` `LeaseLost` escapes | lease_lost_from_an_acquire_hook[on_os_lock] |
| F38 | release writes `released_at = NULL` | release_writes_released_at |
| F39 | `REGISTRY_VERSION_NEEDED = 1` | lease_refused_on_a_registry_below_its_version |
| F40 | vector-file checks not registered | odd_seq_file_rebuilt |
| F41 | `recover_moved` not registered | moved_original_restored |

A first run of F3 used `10 * self.lapse_s` and passed: the status test then waited up to 30 s
for the notice, a bound widened from the old 10 s poll. The test was changed to check the
notice at the moment the dead holder's beat is older than `lapse_s` (from the row's stamp), and
F3 was rerun as the twice-the-lapse mutant, which it fails. A first F2 run timed out in the old
30 s wait; the yield test now asserts after two counted beats and fails F2 at once.

## Runs

The step-4 runs started after Task 11's commit (`267bf0d`), on one Mac (Apple silicon, Python
3.13 unless stated); the five files, JUnit output each, `-p no:cacheprovider`:

| Run | Command | Result |
|---|---|---|
| 10 at `-n 8` | `timeout 600 uv run pytest -n 8 --junitxml=<f> -q <five files>` | 10 of 10 exit 0, `63 passed` each, 33.3 s to 38.95 s |
| 2 at `-n 16` (contention) | the same with `-n 16` | 2 of 2 exit 0, `63 passed` in 27.94 s and 27.90 s |
| Python 3.12 | `timeout 600 uv run --isolated --python 3.12 pytest -n 8 ...` | exit 0, `63 passed` in 37.02 s |
| Budget tool | `uv run python tools/test_budget.py <f>` on each of the 13 files | exit 0 on all 13; `0 unmarked tests over the 2.0 s budget` |

Before and after (call-phase times summed over the five files' tests; "before" is the
unconverted files at HEAD `2588623`, one `-n 8` run):

| | Tests | `slow` | Call time | Wall at `-n 8` |
|---|---|---|---|---|
| Before | 62 | 25 | 274.4 s | 45.7 s |
| After (13 runs) | 63 | 32 | 200.5 s to 211.0 s | 33.3 s to 38.95 s |

The count rises by one: five tests were deleted by merges and folds, and the two mega tests
became seven. The slowest unmarked tests over all 13 runs:
`test_lease_start_checks::test_hook_errors__STO_288` 1.94 s,
`test_lease_os_lock_retry::test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343`
1.86 s, `test_lease::test_readers_need_no_lease_writes_use_wal__MST_031` 1.83 s (open item 4).

The `slow` tests (32) and why each must wait. "Lapse" is one `lapse_s` (3 s) or more across
processes; the times are the maximum over the 13 runs:

| Test | Max | Why it waits |
|---|---|---|
| `test_lease::test_three_process_race__STO_193` | 21.3 s | 20 rounds of three processes racing for one lease |
| `os_lock_retry::test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies` | 14.4 s | a lapse, three counted beats with the flag due, ten probe tries, release |
| `os_lock_retry::test_released_row_takeover_also_retries_the_lock` | 11.7 s | a stalled owner's lapse, then the released row's lapse, then beats counted on each side of the lock's release |
| `os_lock_retry::test_lock_try_error_keeps_the_heartbeat_and_retries` | 9.5 s | a lapse, then three lock tries (one per beat) that fail, two more beats, then the take |
| `os_lock_retry::test_heartbeat_is_not_delayed_by_a_slow_hook` | 8.7 s | a lapse, then four beats counted while the hook blocks |
| `released_at::test_step_5_rechecks_the_released_at_age`, `..._a_released_row`, `test_takeover_after_clean_exit...` | 6.8 s | a stalled owner's lapse, then the released row's lapse |
| `test_lease::test_lapsed_holder_renews_before_a_content_write` | 6.4 s | the margin, then a lapse |
| `os_lock_retry::test_lock_error_after_the_take...`, `test_flag_write_failure...` x3, `test_loss_found_just_after...`, `test_late_flag_write...`, `test_file_write_functions...`, `test_hook_whose_fenced_write...` | 4.5 s to 5.6 s | a stalled lock owner's lapse each |
| `test_lease::test_holder_stalled_inside_a_unit...`, `test_status...`, `test_lease_and_storage_logging`, `test_one_holder...`, `test_unreadable...`, `test_generation_never_repeats`, `test_stalled_holder...`, `test_stale_holder...` | 3.4 s to 5.5 s | a lapse each |
| `test_lease::test_yield_request_reaches_the_holder` | 4.4 s | two counted beats in each of two parts |
| `released_at::test_released_row_without_released_at_stays_held` | 3.6 s | a lapse of the row's `heartbeat_at` |
| `start_checks::test_checks_wait_for_the_os_lock` | 5.0 s | a lock owner's lapse, then the checks |
| `start_checks::test_m1_migration_rebuild_indexes_every_chunk` | 3.3 s | a migration and a full rebuild |
| `os_lock_retry::test_holder_with_the_lock_runs_os_lock_hooks_once_at_acquire` | 3.2 s | three counted beats |
| `lost_mutex::test_lost_lease_freed_once_the_mutex_is_free` | 2.3 s | eleven tries of the give-up loop, past one heartbeat |
| `test_lease::test_step_6_busy_is_retried_at_each_heartbeat` | 2.2 s | two heartbeats by design (the bound under test) |

Whole-tree checks before the commit (on `267bf0d` plus this task's files):

| Command | Result |
|---|---|
| `uv run ruff check` | exit 0, `All checks passed!` |
| `uv run ruff format --check` | exit 0, `271 files already formatted` |
| `timeout 1200 uv run pytest` | exit 0, `2033 passed in 101.63s` |
| `timeout 1200 uv run pytest --serial` | exit 0, `11 passed, 2036 deselected in 4.98s` |
| `timeout 1200 uv run --isolated --python 3.12 pytest` | exit 0, `2033 passed in 106.71s` |
| `uv run python tools/test_budget.py <full> <serial>` | exit 1: 34 unmarked tests over 2.0 s, none in this task's files (`test_epoch_guard_m1` 12, `test_rebuild` 7, `test_worker` 6, `test_vecfile` 5, `test_busy_cap` 2, `test_slots` 1, `tools/test_test_suites` 1); those files belong to Tasks 9, 12 and 13 and are in `PENDING` |

The new scan's own tests (`tests/tools/test_timing_scan.py`, 3 tests) pass in each run.

## Deviations and assumptions

1. **The timing "fixture" is a set of functions, not a pytest fixture.** Plan choice 4 says
   "the fixture that writes them into a test's configuration". The lease environments build
   their registry in a constructor (and the `lease_holder` children read the data home's
   `config.toml`), so `timing.py` offers `worker_overrides`, `timed_registry`, `apply_timings`
   and `worker_toml`; a test module calls them from its own fixture.
2. **`election_poll_s` is 1 s in the lease files, was 2 s.** Choice 4 sets it to 1 s; it only
   shortens the worker's tick in the tests that run the worker loop.
3. **The probe child is `lease_kit.py` itself** (`python -m tests.support.lease_kit probe`), so
   negative checks can count its tries; `tests/support/lock_proc.py` is unchanged.
4. **:807 folded, not parametrized** (the audit says "parametrize"): see its row. The
   parametrized form would have kept a test whose flag-write path is never reached.
5. **`never_takes` and the liveness waits.** Waits raised from 15 s to 30 s (`WAIT_S`) are
   liveness waits that assert no interval; the two interval claims of the file (the heartbeat
   interval, the step-6 retry) have explicit bounds. The heartbeat interval's bound is failed by
   a twice-interval mutant (F18). The step-6 retry had only a lower bound, failed by a too-fast
   mutant (F9, a retry at 0.01 s), not a twice-interval one; a retry at twice the interval
   passed it. Fix batch FB-U3a added the upper bound, which a twice-interval mutant fails
   (corrected after review U3a-F3). The status test's lapse bound and the yield bound are
   measured from the event (the row's stamp, counted beats), not widened.
6. **`slow` markers stay where a test waits a lapse across processes** (3 s by choice 4) or by
   design two heartbeats (`test_step_6_busy...`, `test_yield_request...`); each `slow` test is
   listed in "Runs" with its reason.
7. **The scan sees module-level number constants** (`LAPSE = 3.0` then `int(LAPSE)`) and string
   constants naming a key (`HB = "data.worker.heartbeat_s"`), beyond the literal forms of the
   plan, so the existing files' indirections are caught. `str(n)` of a loop variable is not.
8. **Named values may grow.** Tasks 9 and 13 may need other named values (the validation tests
   of STO-199 use several pairs); `timing.py` is the one file that may hold them.

## CH rows

None: no plan, spec or kickoff text was changed.

## Open items

1. **P1 plan text names deleted tests.** `docs/plans/2026-11-29-m1-p1-storage-core.md` (frozen)
   names `test_released_row_newer_than_lapse_is_not_taken__STO_342`,
   `test_heartbeat_thread_runs_no_file_check__STO_111`,
   `test_hooks_never_run_while_another_process_holds_the_lock__STO_343` and
   `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342` in Task 8's step text
   (not in its requirement map, which the map check reads). Frozen plans are not reworded; the
   coordinator may want a note in the kickoff.
2. **`test_lease_start_checks.py` imports 14 names from `tests.storage.test_rebuild`** (audit
   coupling note). Moving them belongs with Task 12, which owns `test_rebuild.py`.
3. **`LeaseEnv` uses `registry.create_corpus`.** Task 11's `make_corpus` (a template copy) was
   not adopted: it was uncommitted while this task's faults ran, and every fault result above
   was measured with `create_corpus`. Switching is a one-line change in `LeaseEnv.__init__`
   once U4a's review has passed `make_corpus`.
4. **Little margin under the 2.0 s budget.** At `-n 8` on this Mac, the slowest unmarked tests
   reach 1.94 s (`test_hook_errors__STO_288`, 1.1 s alone), 1.86 s and 1.83 s. A slower CI
   runner may push one over once the budget tool gates CI; the coordinator may mark these
   three `slow`, or calibrate the budget from the CI timings.
