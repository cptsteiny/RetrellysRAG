# Test audit: storage concurrency, lease, worker, jobs (tests/storage, part 2)

Static read only: no test was run, nothing was timed. Every cost figure below is an estimate from
the code (sleeps, waits, loop lengths, process spawns). Value classes: KEEP, MERGE (could be
parametrized or folded; the requirement stays covered), WEAK (passes with the requirement
broken), VANITY (no meaningful check). "Tests" counts test functions; a parametrized function
counts once (instances in brackets).

Context facts that shape the findings:

- `pyproject.toml` `addopts` deselects only `completion`, `manual` and `network`. The `slow`
  marker deselects nothing, so "marked slow" changes no default run. `pytest-xdist` is not a
  dependency today; the xdist column is a risk assessment, not a current failure.
- Per-test timeout is 120 s. Child processes are `python -m tests.support.<x>`; each pays an
  interpreter start plus `retrellysrag` import (estimated 0.5 to 1.5 s).
- The lease tests run with `heartbeat_s = 1`, `lapse_s = 3`, `election_poll_s = 2`. Every
  "stalled owner then takeover" test therefore waits at least the lapse (3 to 4 s) in real time.
- No test uses `@pytest.mark.req`; the requirement IDs are in the test names (`__STO_NNN`).

## Summary table

| File | Tests | KEEP | MERGE | WEAK | VANITY | Main cost drivers | xdist risks |
|---|---|---|---|---|---|---|---|
| test_lease.py | 22 [24] | 21 | 1 | 0 | 0 | 2 to 3 child processes in 9 tests; 3 to 4 s lapse waits (about 10 sites); 20 s race run (`test_three_process_race`); sleeps 1.4, 2.3, 3.5, 3.5, 0.7 s | CPU starvation vs `lapse_s = 3`; `set_lease_verifier` is process-global (reset in fixture) |
| test_lease_os_lock_retry.py | 16 [21] | 13 | 3 | 0 | 0 | Every test: stalled child + lapse takeover + `wait_for` loops; 10-beat waits (10 s) at :532, :664; 9 s at :676; 6 s at :790; mega tests :688 and :907 (about 11 s of `never_takes` plus 6 probe spawns); 15 of 16 marked slow | Same lapse/heartbeat timing; `lease_module.before_lock_release` is a module-global list (cleaned in fixture) |
| test_lease_start_checks.py | 10 | 10 | 0 | 0 | 0 | `time.sleep(3.0)` at :521, vec_writer child + lapse takeover, worker threads, 25-chunk v1 migration; imports a large helper set from `tests.storage.test_rebuild` and `tests.tiers.test_indexing` | `vecfile.CACHE` and the lease verifier are globals (autouse fixture resets); `os.name == "nt"` branches |
| test_lease_released_at.py | 7 | 6 | 1 | 0 | 0 | `stalled_then_released` helper used by 4 tests (2 children + 3 s lapse + 3 s `released_at` age wait, about 10 s each); two 6 s polling loops (:329, :349) | Same timing; no shared paths |
| test_lease_lost_mutex.py | 2 | 2 | 0 | 0 | 0 | Real heartbeat threads; `sleep(2.5)` twice (about 5 s per test) | Heartbeat timing only |
| test_worker.py | 29 | 27 | 2 | 0 | 0 | Real `worker_entry` processes in 6 tests; job loops of 10 to 40 units at 0.2 to 0.3 s (crash recovery, yield, stalled holder); sleeps 3.5, 3, 2.5, 3.2, 1.5, 1.5, 1.0 s; 10 slow-marked | Heavy; process count multiplies under `-n`; election/yield timing asserts (`>= 4.0 - 0.5`) |
| test_worker_relocation.py | 5 | 5 | 0 | 0 | 0 | Job `not_before` +5 s then `sleep(5)` (:190) in one test; real worker loop threads | Imports `Env`, `Loop`, `FAST` from `test_worker` (a collection-order coupling, not a state share) |
| test_jobs.py | 33 | 30 | 3 | 0 | 0 | 33 fresh registry + corpus + store setups (migration per test); no processes, no waits | None found; `monkeypatch` of `sys.platform` (:692, :703) is process-wide but reverted |
| test_multiprocess.py | 2 | 2 | 0 | 0 | 0 | 80-unit job (about 8 s) + 3 reader processes; 3 writers + 3 readers x 300 rows (7 processes) | `max_ms <= 100` (:71) is a load-sensitive wall-clock assert |
| test_reopen_after_crash.py | 19 [26] | 18 | 0 | 0 | 1 | Unit tests use a fake clock (cheap); kill test: 6 rounds x (corpus + writer process + 20 commits + kill) | Patches `sqlite3.connect` module-wide (reverted); kill test is load-sensitive on budget (`< 2*5+5`) |
| test_purge_superseded_holder.py | 19 [22] | 19 | 0 | 0 | 0 | Pure thread/event seams, no sleeps; per-test registry + corpus; one test starts a real `WorkerLease` heartbeat | `os.replace` and `os.utime` patched/used on tmp paths only; `_purge_mutex` patched per test |
| test_busy_cap.py | 15 [19] | 12 | 2 | 1 | 0 | Real worker loop at 1 s tick in 8 tests (each at least 2 to 4 s); `wait(CAP + 0.5)` at :205; 1 slow-marked | Timing bands (`1 <= seen[1] < CAP`, `< TICK_S + 2*(WORK_S+1.0)`) are load-sensitive |
| test_querylog_no_wait.py | 13 [14] | 12 | 0 | 1 | 0 | One lock child process; otherwise cheap (fake clock) | `< 2.0` s timing asserts; patches `sq.sqlite3.connect` (reverted) |
| test_db_readonly.py | 16 [23] | 13 | 2 | 1 | 0 | Cheap; per-test registry in 7 tests | `chmod` on tmp paths only; skipped for root; branches by platform |
| test_epoch_guard_m1.py | 36 [37] | 30 | 6 | 0 | 0 | No test is marked slow, yet about 25 call `run_worker` (each at least 2 to 3 s); `idle_exit_s=10` (:601), 5 s handler (:1411), 5 x 2.65 s alternation (:1441), 1.3/1.5 s handler waits (:1228, :1373) | Real worker loops and timing bands (`held_s <= tick + budget + 0.5`) |
| test_copy.py | 6 | 5 | 1 | 0 | 0 | One writer process + fixed `sleep(0.3)` and `sleep(0.2)` (:44, :46) | Fixed sleeps are weak sync under load |
| test_maintenance.py | 19 | 16 | 2 | 1 | 0 | Cheap (one registry + corpus per test, one child for the rlimit test) | `monkeypatch.setattr(limits.sys, "platform", ...)` sets the global `sys.platform` for the test |
| **Total** | **269** | **241** | **23** | **4** | **1** | | |

Estimated wall time (static, rough): test_lease_os_lock_retry 150 to 250 s; test_lease 100 to
150 s; test_worker 150 to 250 s; test_epoch_guard_m1 120 to 200 s; test_lease_released_at 50 to
70 s; test_lease_start_checks 30 to 60 s; test_busy_cap 30 to 50 s; test_worker_relocation
30 to 50 s; test_reopen_after_crash 25 to 40 s; test_multiprocess 30 to 50 s; the rest each
under 30 s. These six lease/worker files likely account for 600 s or more of the 17-file total.

## Requirements whose only test here is weak

- STO-001 (`test_maintenance.py:336`): the only test in the repo. See WEAK list below.
- EVL_LOG_WRITE_FAILED catalogue entry: `test_querylog_no_wait.py:459` checks the entry against
  its own literal text. The behaviour (notice raised on a drop) is covered by the other tests
  of that file, so STO-346 is not at risk.
- No STO-190 to STO-198, STO-343, STO-345, STO-347 requirement depends on a weak test alone.

## Per-file findings (non-KEEP tests and notable cost or xdist items)

### test_lease.py

- MERGE `test_a_stale_row_is_not_confirmation__STO_198` (:949) into
  `test_lapsed_holder_renews_before_a_content_write__STO_198` (:888): same setup (acquire, stop
  heartbeat), both end in "renewed before write"; the first sleeps 0.7 s, the second 2.3 s + 3.5 s.
- Cost: `test_unreadable_corpus_values_write_nothing` (:818) sleeps 3.5 s (:836) to pass the
  lapse; `test_lapsed_holder_renews...` sleeps 2.3 s + 3.5 s (:898, :904); `test_status_...`
  sleeps 1.4 s (:518) and polls up to 10 s for the lapse (:535 to :539);
  `test_three_process_race` (:474) is a fixed 20 s run plus 3 child spawns (already slow-marked
  with timeout 110).
- Cost: `test_one_holder_per_corpus_takeover_on_exit_or_lapse` (:359) and
  `test_generation_never_repeats` (:595) each spend a full lapse wait on takeover; both also cover
  generation numbering that `test_acquire_procedure` (:263) and
  `test_lost_registry_row_never_reissues_a_generation` (:799, cheap, no process) already pin.
  The process-level fence is still unique; the numeric assertions are duplicated.
- Cost: `test_readers_need_no_lease_writes_use_wal` (:399) does 40 writes with `sleep(0.02)` and
  3 reader children; small but process-heavy for what it asserts (reads > 0, WAL mode, no lease row).
- xdist: `env.cfg.write_user(...)` before children start is per-tmp; fine. Lapse of 3 s versus a
  starved heartbeat thread is the real exposure (the race test docstring already records one CI
  flake from this).

### test_lease_os_lock_retry.py

- MERGE `test_heartbeat_thread_runs_no_file_check__STO_111` (:615) into the first test (:496):
  both assert "heartbeat takes the lock and sets the due flag, hook calls stay 0 until a runner
  call, hook runs on the runner thread". The first test already asserts `hook.calls == 0` while
  the flag is due (:520) and `hook.threads == [RUNNER]` (:525).
- MERGE `test_hooks_never_run_while_another_process_holds_the_lock__STO_343` (:670) into the first
  test: its 9 s loop repeats the first test's 3-beat loop at :506 to :514 (the first test already
  asserts `holds_os_lock == 0`, `hook.calls == 0`, `_both == (False, False)`). The extra
  `c.lost(token) is False` assertion can go into the first loop. Saves about 9 s plus one stalled
  child.
- MERGE `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342` (:807) with
  `test_late_flag_write_after_a_further_takeover_changes_no_row__STO_111` (:578): the same
  scenario (row moved to a successor while C holds the lock, kill A, C lost, lock freed, probe
  takes it, row unchanged by C, `_both == (False, False)`). They differ only in where the row is
  moved (before vs at the `_mark_holds_os_lock` seam). Parametrize.
- Cost: `test_holder_with_the_lock_runs_os_lock_hooks_once_at_acquire` (:641) waits 10 heartbeats
  (`env.wait_beats(10)` at :664, about 10 s) to show the hook did not run again; the same "no
  re-run over N beats" is asserted in the first test (:532 to :533, another 10 s). One 10-beat wait
  would do; 3 beats prove "not per heartbeat".
- Cost: `test_heartbeat_is_not_delayed_by_a_slow_hook` (:780) waits `2 * LAPSE_S` = 6 s by design.
- Cost: `test_file_write_functions_follow_the_hook_outcome__STO_343` (:688 to :775) is five
  scenarios (a to e) in one 180 s-timeout test with two stalled-owner setups and two probe spawns.
  `test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343` (:907 to :1001) is six
  scenarios with 6 lock-probe spawns and 4 `never_takes` windows (1.5 + 3 + 1.5 + 3 + 1 + 1 s).
  Splitting them would not cut time but would make failures local and let xdist spread them.
- Cost: `wait_for` and `never_takes` poll at 0.1 to 0.2 s: fine.
- Helper duplication: `Child`, `Env`, `row()`, `sql()` are copied with small variations in
  test_lease.py (:40 to :210), this file (:58 to :445), test_lease_released_at.py (:45 to :165)
  and test_lease_lost_mutex.py (:51 to :80).

### test_lease_start_checks.py (all KEEP)

- Cost: `test_checks_wait_for_the_os_lock__STO_115__STO_116` (:431) spawns `vec_writer`, sleeps a
  fixed 3.0 s (:521, a negative wait: "nothing happened in several ticks") on top of the lapse
  takeover and a worker thread; it is the costliest test in the file (estimated 15 to 20 s) and is
  not marked slow.
- Coupling: imports 14 names from `tests.storage.test_rebuild` and `make_artifact` from
  `tests.tiers.test_indexing`. A change in either breaks this file's collection.
- `test_hook_errors__STO_288` (:588) is five scenarios in one test; correct but a failure points at
  the whole.

### test_lease_released_at.py

- MERGE `test_released_row_newer_than_lapse_is_not_taken__STO_342` (:344) into
  `test_takeover_after_clean_exit_of_a_stalled_holders_successor__STO_342` (:215): the latter
  already asserts `held_elsewhere` and an unchanged row while the released row is younger than
  `lapse_s` (:218 to :220). The standalone test then spends 6 s polling (:349) plus the full
  `stalled_then_released` setup (about 10 s) to re-assert it. Saves about 16 s.
- Cost: `test_released_row_without_released_at_stays_held__STO_342` (:317) polls for 6 s (:329) as
  a negative check. The behaviour (no `released_at` => never taken by this path) could be asserted
  with 3 tries over 1 s plus one forced check after the lapse; the 6 s is the lapse x 2.
- Cost: `stalled_then_released` (:134) is paid by 4 tests: 2 child spawns, a 3 s lapse and a 3 s
  `released_at` age wait. A class-scoped fixture that builds the state once and lets read-only
  tests share it would save about 20 s, but two tests mutate the row; those two could take a
  `copy` of the data home.
- Sub-assertion: `lease_module.REGISTRY_VERSION_NEEDED == 2` (:419) checks a constant against its
  own literal; harmless, adds nothing (the refusal checks above it carry the behaviour).

### test_lease_lost_mutex.py (all KEEP)

- Uses `lease._mutex` (private) to stand in for an acquire in progress; asserts only observable
  outcomes (`worker.lock` freed). Fixed `time.sleep(2.5)` at :106 and :125 are durations to let the
  heartbeat retry, not synchronisation; acceptable.

### test_worker.py

- MERGE `test_yield_with_a_pending_disk_pause_does_not_requeue__STO_288__STO_191` (:786) into
  `test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191` (:634): both patch
  `finish` to raise `STO_DISK_FULL`, wait for the failed finish, set `yield_requested = 1` through
  the same SQL, and wait for `_holder(env) is None`. The second adds only "job not in requeues,
  attempts == 1", which fits as extra assertions in the first (spy `requeue`). Saves one worker
  loop (about 3 to 5 s).
- MERGE `test_corrupt_database_inside_a_handler_stops_the_corpus__STO_288` (:730) with
  `test_corrupt_database_at_a_job_change_stops_the_corpus__STO_288` (:554): same shape (inject
  `STO_DB_CORRUPT` at one point, wait for the lease to drop, `sleep(2.5)` as a negative wait,
  assert no writes, one doctor line, job left running). Parametrize the injection point. Time
  stays, code halves.
- Weak sub-assertion (not a WEAK test): `assert threading.active_count() >= 1` at :231 is always
  true; the heartbeat-thread check beside it carries the value.
- Cost (largest first): `test_yield_makes_holder_release_and_stay_away` (:273) runs a 40-unit
  x 0.3 s job (12 s) with a second worker process and a 4 s stay-away window, estimated 20 to 30 s;
  `test_crash_recovery_kill_mid_job` (:170) two worker processes, 10 units x 0.3 s;
  `test_stalled_holder_stops_when_resumed` (:378) 14 x 0.3 s, a lapse wait and `sleep(3)` (:392);
  `test_worker_loop_competes_yields_and_idles` (:238) `sleep(3.5)` (:261); fixed sleeps 1.5 s at
  :449 and :625, 2.5 s at :591 and :770, 3.2 s at :655, 1.0 s at :858.
- `test_scan_flags_what_mst_020_forbids` (:1155) and `test_scan_catches_aliased_and_imported_launches`
  (:1285) are fast and have planted-file coverage as the rules require; `test_no_daemon_or_detached_process`
  (:1292) reads all of `src/` once (cheap, but it is a repo-wide scan living in a worker test file).
- xdist: `FAST` config means 0.5 s ticks and 3 s lapse; under load a real worker process can
  lose its lease and fail the "holder never changed" style asserts.

### test_worker_relocation.py (all KEEP)

- Cost: `test_worker_follows_relocation_without_lease_churn` (:160) schedules a job 5 s ahead and
  then `time.sleep(5)` (:190): about 10 to 15 s for a negative check.
- Fragility: `test_halted_corpus_stays_halted_at_relocation` (:281) drives `worker_module._Runner`
  internals (`_refresh`, `_step`, `state.halted`). It asserts outcomes (no store opened, no
  holder) but any refactor of `_Runner` breaks it.

### test_jobs.py

- MERGE `test_enqueue_from_second_connection__STO_160` (:202) into `test_enqueue__STO_160` (:180).
- MERGE `test_cancel_of_paused_job_is_at_once__STO_164` (:416, 3 lines) into
  `test_pause_cancel_resume__STO_164` (:383) or `test_pause_reason_lifecycle` (:909).
- MERGE `test_no_preemption_below_the_running_limit__STO_165` (:466) with
  `test_claim_respects_configured_limit__STO_161` (:243): both build an env with
  `max_running_jobs = 2`; one setup can serve both.
- Sub-assertions with no value: `assert corpus_module.LeaseLost is LeaseLost` (:340, an identity
  of two names for one class); the first half of `test_job_record_fields__MST_090` (:128 to :140)
  asserts that dataclass fields exist (shape), the second half asserts values and carries the
  requirement.
- Cost: 33 tests each pay `make_registry` + `create_corpus` (Migrator, backup directory,
  fsyncs) + store open + `requeue_orphaned`. No sleeps. This is the cleanest candidate for a
  shared migrated-database template (see helper changes).
- `test_peak_memory_units_per_platform__MST_093` (:687) and the unavailable case (:707) patch
  `sys.modules["resource"]`, `sys.modules["psutil"]` and `jobs_module.sys.platform` (the global
  `sys.platform`). They test the unit conversion for platforms the host is not on, which is real
  value; the fakes are reverted by `monkeypatch`.

### test_multiprocess.py (both KEEP)

- `test_readers_not_blocked_by_holder__STO_230` (:45): `result["max_ms"] <= 100` (:71) is a
  wall-clock bound on 3 reader processes while a worker process writes. On a 2-core runner or
  under `-n` this is the most load-sensitive assertion in the part. STO-230 says readers are not
  blocked; a bound of 1 s would still separate "not blocked" from "waited a busy timeout"
  (busy timeout is seconds).
- Cost: holder job is 80 units x 0.1 s = 8 s plus startup; second test spawns 7 processes.

### test_reopen_after_crash.py

- VANITY `test_wait_for_names_what_it_waited_for__STO_341` (:825): tests the test helper
  `tests.support.procs.wait_for`, not product code, under an STO-341 tag. Break the reopen retry
  and it still passes. Move to `tests/support` tests (or drop the requirement tag).
- `test_open_right_after_killing_a_writer__STO_341` (:848): 6 rounds (each mode twice). The
  retry is a Windows behaviour; on macOS and Linux no retry normally occurs, and the test only
  records `reopen_retries` as a property (`len(retries) == 6` at :913 is always true). It still
  catches "an open after a kill fails or exceeds the budget". Each round creates a corpus,
  spawns `maint_writer`, waits for 20 commits and kills it: estimated 3 to 6 s per round. Three
  rounds (one per mode) keep the three-mode coverage and halve the cost.
- `test_retryable_classes__STO_341` (:355), `test_cantopen_is_retried_on_windows_only` (:305) and
  `test_sharing_violation_is_retried_on_windows_only` (:326) assert the same Windows/POSIX split
  at two levels (predicate, then connect). Not duplicates (different layers), but the platform
  matrix could be one table.
- Code duplication, not behaviour: `_AlwaysFails` (:383) duplicates the local `Always` class
  inside `test_open_gives_up_after_the_budget` (:193); the three "one budget" tests (:480, :510,
  :539) share one fake-connect body that could be a helper.
- Good practice worth keeping: unit tests use a fake clock, so the 5 s budget costs nothing.

### test_purge_superseded_holder.py (all KEEP)

- No fixed sleeps; threads are held at seams with events and 20 s guard timeouts. This is the
  model to copy for the lease tests.
- `test_purge_reads_fence_before_moving__STO_143__STO_197` (:613) is three scenarios plus a real
  `WorkerLease` and heartbeat thread in one 130-line test with manual setup and teardown; split
  into three tests that use the `env` fixture and `_own_mutexes`.
- `test_successor_put_during_move_keeps_one_object` (:320 to :336) re-implements `_own_mutexes`
  (:281) inline for one parameter value; call the helper.
- Weak sub-assertion: `assert caplog.records` (:827) accepts any log record at all; the line
  before it already checks `moved_pending()`.

### test_busy_cap.py

- WEAK `test_max_busy_s_key_at_least_one__STO_347` (:379): the tuple check
  `(type, default, minimum, takes_effect) == ("int", 3600, 1, "restart")` compares the registry
  to the same numbers written in the test (they come from the spec table, so it is a copy check,
  not behaviour). Breaking the cap logic in the queue or worker leaves it green. The `validate(0)`
  raises `CFG_VALUE_INVALID` part is real behaviour and should stay; the tuple could be deleted or
  left to the config registry tests.
- MERGE `test_cancel_at_busy_requeue_report_has_the_last_run_time` (:483) into
  `test_capping_requeue_report_has_the_last_run_time` (:465): same worker-loop harness, each
  waits 0.3 s and reads `run_s`; parametrize on `cancel` vs `cap`.
- MERGE the worker-level `test_pending_control_wins_at_the_capping_requeue` (:216, 2 instances,
  each a real loop at 1 s tick) with the queue-level `..._at_the_capping_write` (:325, 2 instances,
  deterministic and instant). Keep the worker-level `cancel` instance only; the queue-level pair
  covers both controls without a loop.
- Cost: `test_pause_and_resume_between_busy_runs` (:187) has an explicit `wait(CAP + 0.5)` (:205);
  `test_busy_seconds_add_the_run_and_the_hold` (:413) asserts a 1.0 to 4.2 s band, which is
  load-sensitive. All worker-loop tests run at the default 1 s tick.

### test_querylog_no_wait.py

- WEAK `test_evl_log_write_failed_is_a_notice__STO_346` (:459): asserts the catalogue entry's kind,
  retryable flag and message text against literals in the test. The behaviour (the notice code
  appears on a drop) is asserted in every other test of the file; a missing or misrouted catalogue
  entry would also break `make_error`/`NoticeLog` paths elsewhere. Constant against itself.
- Cheap otherwise. `< 2.0` s bounds at :84, :88, :94, :154, :186 are generous but still
  wall-clock.

### test_db_readonly.py

- MERGE `test_readonly_text_without_a_code_translates__STO_288` (:68) into the code-parametrized
  `test_every_sqlite_readonly_code_translates` (:58) as a `None`-code case.
- MERGE `test_message_names_the_main_file_when_nothing_is_unwritable__STO_288` (:145) into the
  parametrized `test_message_names_the_first_unwritable_file` (:98) as an empty `read_only` case
  (note: the parametrized test is skipped for root, this one is not; keep the root-safe case).
- WEAK (conditional) `test_sibling_that_cannot_be_made_writable_raises_db_readonly__STO_288`
  (:232): accepts both outcomes (write succeeds when no sibling is read-only, fails with
  `STO_DB_READONLY` when one is). On a platform where closing the read-only registry leaves no
  read-only `-wal` or `-shm`, `left` is empty and the test degenerates to "a write succeeds",
  checking nothing about the sibling rule. It should arrange the read-only sibling itself (chmod
  the `-wal`) instead of relying on what the read-only open leaves behind.
- `test_registry_write_after_a_readonly_window_succeeds` (:207) has the same dependence on
  platform leftovers but its assertion (write succeeds after the window) is the requirement, so it
  stays KEEP.

### test_epoch_guard_m1.py

- No `slow` marker anywhere, but the file runs `run_worker` about 25 times. Each `run(env, ...)`
  uses `idle_exit_s=1` plus the default 1 s tick (`election_poll_s` 30), so each call is at least
  2 to 3 s; several are much longer:
  - `test_failed_reopen_keeps_the_job_running__STO_341` (:572) uses `idle_exit_s=10` (:601): the
    loop idles for 10 s after the job succeeds. Estimated 12 to 14 s for a test whose behaviour is
    over after 3 ticks; a `stop` event set when the job is `succeeded` would end it at once.
  - `test_long_run_that_fails_busy_is_held_only_for_the_busy_budget` (:1393): 5 s handler wait +
    hold + `idle_exit_s=10`, estimated 15 to 20 s.
  - `test_two_busy_jobs_past_the_budget_alternate_until_the_busy_ends` (:1428): five runs of
    2.65 s (13 s) plus idle exit 3 s.
  - `test_slow_busy_jobs_leave_stop_and_other_work_served` (:1218): 1.3 s per run, several runs.
  - `test_a_busy_run_is_not_idle_time` (:1355, 2 instances): 1.5 s handler wait + loop.
- MERGE `test_busy_job_waits_a_tick_while_others_run__STO_055` (:742) into
  `test_busy_requeue_that_fails_busy_is_written_at_the_next_tick__STO_055` (:832): same harness,
  same assertions (`reason == "idle"`, other succeeded, busy queued, `1 <= runs <= 5`); the second
  only adds an injected requeue failure.
- MERGE the three "unit naming" tests `test_unit_name_does_not_outlive_a_caught_error` (:1278),
  `test_inner_unit_ending_keeps_the_outer_unit` (:1301) and
  `test_open_failure_without_a_named_unit_records_no_dead_letter` (:911) with
  `test_named_unit_is_dead_lettered_after_an_open_failure` (:888): one parametrized table of
  (how the unit ends, expected dead-letter row) over one handler body. Each is a separate
  `run_worker` call (2 to 3 s) with an identical `open_fails` harness.
- MERGE (parametrize, no time saved): the `STO_DB_CORRUPT`-halts family
  (`test_corrupt_handler_error_still_halts` :504, `test_busy_requeue_that_meets_corruption_halts`
  :852, `test_corrupt_reopen_after_an_open_failure_halts` :947, `test_corrupt_count_write_halts`
  :1014, and the three release-path tests :1072, :1178, :1194, :1324). Each asserts the same four
  things (job left `running`, later job still `queued`, one halt line, no further writes) with a
  different injection point. I counted the first four as MERGE; the release-path tests already
  share a helper (`_release_after_a_busy_finish`) and are KEEP.
- Sub-assertion with no value: `assert store.wal_checkpoint("PASSIVE") in (True, False)` (:387)
  accepts either answer. The next test (`test_passive_checkpoint_is_true_only_when_complete`,
  :688) states the real PASSIVE contract, so this line can go.
- Notable good tests: `test_every_schema_trigger_and_cascade_into_the_set_is_seen` (:332) plants
  paths so the scan cannot pass vacuously, as the testing rules require.

### test_copy.py

- MERGE `test_copy_result_is_a_usable_corpus__STO_300` (:146) into `test_copy_consistent__STO_300`
  (:35): it compares only `application_id` and `user_version` of the copy to the source and never
  opens the copy as a corpus; the first test already checks `integrity_check`, the epoch, the
  placements and the file set. Passes if the copy were an otherwise empty database with the same
  two pragmas.
- Cost and sync: `test_copy_consistent` uses fixed `time.sleep(0.3)` and `sleep(0.2)` (:44, :46)
  to let a writer process commit "a few transactions" while the copy runs. Replace with
  `wait_for` on the epoch rising (as `test_open_right_after_killing_a_writer` does) so the test
  proves the copy ran while the writer was committing rather than hoping it did.

### test_maintenance.py

- WEAK `test_deleting_derived_files_loses_nothing__STO_001` (:336): the only STO-001 test in
  the repo. It deletes `tmp/` and `cache/` with `shutil.rmtree` and then asserts that table counts
  are unchanged, which the test's own deletion cannot affect, then that `check_*` is `ok` without
  those directories. It never deletes a vector file or an approximate-index file and never
  rebuilds anything, so "a derived file is rebuildable from the databases and deleting one loses
  no information" is untested for the files STO-001 names first. Break rebuild-from-SQLite and it
  stays green. It should delete the vector file and ANN file, run `rebuild`, and compare search
  results (that test could live in test_rebuild/test_vecfile and reference STO-001).
- MERGE `test_collect_tmp_uses_configured_age__STO_279` (:87) into `test_collect_tmp__STO_279`
  (:49) as a second config row; both create a registry and files with `write_file`.
- MERGE `test_collect_tmp_is_a_lease_hook__STO_279` (:420): calls `collect_tmp_hook(None)` and
  checks one stale file disappears. Wiring into the lease is covered by
  `test_moved_original_restored_after_a_day` (:821 of test_lease_start_checks.py, asserts the hook
  position and effect). Fold the effect check into `test_collect_tmp`.
- `test_open_file_limit_*` tests patch `limits._get/_set/_system_cap` and `limits.sys.platform`;
  they test the real branching of `raise_open_file_limit` with fakes at the OS seam (KEEP), and the
  first one spawns a real process to check the real rlimit (KEEP).

## Parallel-safety notes (xdist), all files

- Isolation is good: every test works under `tmp_path` (`data_home`), no fixed ports, no
  `os.chdir`, no environment mutation outside `monkeypatch`, no writes outside tmp. Children get
  paths on the command line. I found no reliance on test order beyond the `tests.storage.test_worker`
  and `test_rebuild` helper imports (coupling, not shared state).
- Process-global state, reset by fixtures: `corpus.set_lease_verifier` (every file that takes a
  lease; reset in each fixture's `finally`), `vecfile.CACHE` (test_lease_start_checks autouse),
  `lease_module.before_lock_release` (test_lease_os_lock_retry `release_hooks` fixture),
  `originals_module._purge_mutex` and `_place` (monkeypatched). Under xdist each worker is a
  separate process, so these cannot leak between workers; a test that fails before its fixture
  teardown could leak into the next test on the same worker.
- Global monkeypatches reverted per test but process-wide while they run: `os.replace`
  (test_purge_superseded_holder :1105, :802), `sqlite3.connect` (test_reopen_after_crash,
  test_querylog_no_wait), `sys.platform` (test_jobs :692 and :703, test_maintenance :416). Safe
  while the test is the only code running in that process, which holds for in-process pytest and
  for xdist, but not for any test that leaves a background thread alive across the patch
  (the worker-loop tests join their threads; no violations found).
- Load sensitivity is the real xdist risk: the lease suite treats `lapse_s = 3` as a hard bound.
  A heartbeat thread or child process starved for 3 s loses its lease and fails the test. The
  race test's docstring already records one such flake. `-n auto` multiplies concurrent child
  processes (4 to 7 per lease test) and CPU contention. Wall-clock asserts at risk:
  test_multiprocess :71 (`max_ms <= 100`), test_querylog_no_wait (`< 2.0`),
  test_busy_cap :435 (band), test_epoch_guard :1424 to :1425, test_worker :301, test_lease :368
  (`< 3`).
- Windows: `os.name == "nt"` branches exist in test_lease_start_checks (:525, :546, :659); none are
  skips under the protected directories.

## Top recommendations

Biggest time savings (estimates):

1. test_epoch_guard_m1.py: stop idling after the work is done. `idle_exit_s=10` at :601 and
   :1419 wastes about 10 s each; end those loops with a `stop` event once the job reaches its
   final state. Mark the long busy tests `slow`. Estimated saving 20 to 25 s, plus a fast lane.
2. test_lease_os_lock_retry.py: fold three near-duplicate scenarios into their neighbours
   (:615, :670, :807) and cut the two 10-beat waits to 3 beats (:532, :664). Estimated saving
   30 to 40 s and three stalled-owner setups.
3. test_lease_released_at.py: fold the 6 s "newer than lapse" test (:344) into the takeover test
   (:215) and share the `stalled_then_released` setup. Estimated saving 15 to 30 s.
4. test_worker.py: merge the two disk-full yield tests and the two corrupt-halt tests (:786 into
   :634, :730 into :554); replace the negative `sleep` windows (2.5, 3, 3.2 s) with a bounded wait
   on "N ticks elapsed" counted from the loop (a tick spy), not wall time. Estimated 10 to 20 s.
5. test_reopen_after_crash.py: reduce the kill test from 6 rounds to 3 (:861) and drop the
   `wait_for` self-test (:825). Estimated saving 10 to 15 s.
6. test_lease_start_checks.py :521: replace the fixed `sleep(3.0)` with a worker tick counter.
   Estimated saving 2 to 3 s and removes a timing guess.

Clearest weak tests (fix or delete):

1. `test_deleting_derived_files_loses_nothing__STO_001` (test_maintenance.py:336): the only
   STO-001 test; cannot fail for the files STO-001 names. Highest value to rewrite.
2. `test_wait_for_names_what_it_waited_for__STO_341` (test_reopen_after_crash.py:825): VANITY, tests
   a helper.
3. `test_max_busy_s_key_at_least_one__STO_347` tuple check (test_busy_cap.py:385): constants against
   themselves; keep only the `validate(0)` part.
4. `test_evl_log_write_failed_is_a_notice__STO_346` (test_querylog_no_wait.py:459): catalogue
   literal against itself.
5. `test_sibling_that_cannot_be_made_writable_raises_db_readonly__STO_288`
   (test_db_readonly.py:232): can pass without exercising the sibling rule.
6. Sub-assertions to delete: `in (True, False)` (test_epoch_guard_m1.py:387),
   `threading.active_count() >= 1` (test_worker.py:231), `REGISTRY_VERSION_NEEDED == 2`
   (test_lease_released_at.py:419), `LeaseLost is LeaseLost` (test_jobs.py:340),
   `assert caplog.records` (test_purge_superseded_holder.py:827), `len(retries) == 6`
   (test_reopen_after_crash.py:913).
7. test_copy.py `test_copy_result_is_a_usable_corpus` (:146): thin; fold into `test_copy_consistent`.

## Fixture-scope and helper changes that would cut cost

1. Shared lease test kit, `tests/support/lease_env.py`: one `Child`, `Env`, `row()`, `sql()`,
   `fence()`, `digest()`, `stalled_owner()`, `take_over()` replacing four copies (test_lease.py,
   test_lease_os_lock_retry.py, test_lease_released_at.py, test_lease_lost_mutex.py). No time saved
   alone, but it is the precondition for the next two items and removes drift between the copies.
2. Migrated-database template. Every test builds a registry and corpus through `Migrator`
   (about 270 times in this part: test_jobs 33, test_epoch_guard 36, test_purge 19, test_busy_cap
   15, test_maintenance 19, others). Build one migrated `registry.db` + `corpus.db` once per
   session in a session-scoped fixture and copy the files into `tmp_path`, rewriting the
   `corpus_meta` uid/id rows and the registry path column (the registry stores absolute paths, so
   a pure `copytree` is not enough). I did not measure the per-corpus cost; migration plus backup
   directory plus several fsyncs suggests tens of ms on macOS and more on Windows runners, so the
   saving is likely a few seconds to 20 s on a Mac and larger in CI. Measure one `create_corpus`
   before adopting.
3. Process-start cost. Each lease test spawns 1 to 4 children at 0.5 to 1.5 s each, estimated at
   150 to 250 children for this part. A module-scoped pre-warmed `lease_holder` per test is not
   possible (state), but two cheap cuts are: (a) give the children `python -X importtime`-guided
   lazy imports (`tests/support/lease_holder.py` should import only `retrellysrag.storage.lease` and
   its dependencies), and (b) cut children per test by using in-process `WorkerLease` objects
   where the test needs only a second lock owner, not a second OS process (the `oslock` holder is
   per-process, so a second process is needed only for the OS-lock tests).
4. Replace real lapse waits with a smaller lapse where the config allows. `heartbeat_s = 1`,
   `lapse_s = 3` is an integer-second config. If `data.worker.lapse_s` accepts 2 (margin is
   `lapse - heartbeat`), every takeover wait drops by a third. Check the key's minimum in the
   registry before relying on it; STO-198's margin rule must still hold.
5. Negative waits to tick counters. About 15 places sleep for "several ticks" (worker 1.5 to
   3.5 s, relocation 5 s, start_checks 3 s, lease_lost_mutex 2.5 s, released_at 6 s x 2). A
   `TickSpy` that counts the loop's passes (the worker already has `_step`/`_refresh`) lets the
   test wait for N passes instead of N seconds, and is immune to slow runners in both directions.
6. `slow` marker policy. `slow` deselects nothing by default. Either add a documented fast lane
   (`-m "not slow"`) and mark the 20 or so tests over 10 s (the 15 in test_lease_os_lock_retry,
   test_epoch_guard_m1 long busy tests, test_lease_start_checks :431, test_worker_relocation,
   test_reopen kill test), or leave the markers as documentation only.
7. If xdist is adopted: use `--dist loadgroup` with `@pytest.mark.xdist_group("lease")` on the
   four lease files and test_worker*.py so process-heavy, timing-sensitive tests do not run
   concurrently with each other; loosen the five wall-clock bounds listed under xdist notes; keep
   `lapse_s = 3` only where the test is the single heavy test on that worker.
