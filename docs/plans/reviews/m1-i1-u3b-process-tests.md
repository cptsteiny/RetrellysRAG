# Review U3b: process tests (I1 Tasks 9, 10 and 12)

Unit U3b of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`: Task 10 (`6ed86f3`), Task 12
(`2a46067`), Task 9 (`68cfb17`), and the coordinator's `97f3f85` (timing scan `PENDING` emptied).
Read against the plan's Global constraints, Tasks 8 to 12, choices 4 and 5, `.claude/rules/testing.md`,
`.claude/rules/python.md`, every `docs/plans/m*-lessons.md`, the two storage audits, the three task
reports and spec 02 (STO-001, STO-055, STO-155, STO-163, STO-191, STO-230, STO-284, STO-288,
STO-341, STO-347).

Counts: 0 must-fix, 2 should-fix, 3 nits.

## Findings

### U3b-F1

| Field | Content |
|---|---|
| ID | U3b-F1 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | STO-155; review R10-F1 (the acquire-time guard); `.claude/rules/testing.md` ("every guard ... has a test that fails when that guard alone is removed") |
| Where | `src/retrellysrag/storage/worker.py:677-684` (`_acquire`: "never take the lease for a database the registry no longer names"); `tests/storage/test_worker_relocation.py` |
| Scenario | The guard in `_acquire` that re-reads the registry row and follows a relocation before `try_acquire` is removed. A relocation that lands between the loop's refresh and its next acquire then takes the lease for the old database; the first claim meets the fence of the new path and the lease is lost and retaken at each poll until the next refresh. No test notices. |
| Evidence | Planted in a scratch worktree at HEAD: the two lines `self._follow(state, record)` / `return False` of `_acquire` replaced by `pass`. `tests/storage/test_worker_relocation.py` at `-n 4`: 5 passed. Removing both checks (`_same_dir` returns True) fails three of its tests, so the refresh path is covered and the acquire path is not. Task 9's open item 1 (W9) reports the same; the gap predates I1. |
| Suggested fix | A requirement-tagged test that stops the refresh from following (monkeypatch the refresh's relocation branch, or call `_step` directly as the halted-corpus test does), relocates, makes a job due at once, and asserts no `try_acquire` for the old path and no "fenced write refused" line. Test-only work, so it fits a U3b fix batch; otherwise defer with an ID and a milestone (rule 11). |

### U3b-F2

| Field | Content |
|---|---|
| ID | U3b-F2 |
| Severity | should-fix |
| Status | unverified (exact reasoning; not reproduced) |
| Requirement | STO-195, MST-092; `.claude/rules/testing.md` (timing and processes); I1 completion check 6 (three green matrix runs in a row) |
| Where | `tests/storage/test_worker.py:310-348` (`test_stalled_holder_stops_when_resumed__STO_195__MST_092`) |
| Scenario | The test suspends the old holder process once unit 2's key is in the exec file. Its lease heartbeat thread writes `registry.db` once a second. If the suspend lands while that write transaction is open, the process keeps the registry's WAL write lock while suspended; the successor loop cannot write its lease row, the job never succeeds, and the test fails after its 90 s wait, with nothing in the message that names the cause. |
| Evidence | Task 9 moved the suspend point out of the unit's checkpoint transaction (a real improvement; the earlier 0.1 s units made that window common) and names the heartbeat window as its open item 4. The window is a few milliseconds per second on this Mac, longer on a loaded Windows runner; across six matrix legs and the three runs Task 16 needs, a hang is possible. My five parallel runs and the loaded `-n 4` run of `storage-process` passed, so this is not reproduced. |
| Suggested fix | After `suspend_tree`, check from the test process that neither `registry.db` nor `corpus.db` has a writer: one `BEGIN IMMEDIATE` with `timeout=0` on each, rolled back at once. If either is busy, resume, wait for the next unit's key and suspend again (bounded tries). This removes the window instead of shrinking it, and a failure then names the busy database. |

### U3b-F3

| Field | Content |
|---|---|
| ID | U3b-F3 |
| Severity | nit |
| Status | confirmed |
| Requirement | STO-055 ("A no-wait write ... sets `busy_timeout` to 0 for its statement"), STO-230; the `serial` marker removed by Task 12 (deviation 7) |
| Where | `tests/storage/test_vecfile.py:1364-1394`, `NO_WAIT_S = 2.0` at `:70` |
| Scenario | Removing `serial` is safe as far as sharing the machine goes: the test uses its own data home and its own holder connection. But the bound went from 0.5 s to 2.0 s, and the only mutant recorded (V7) waits the full 10 s busy timeout. A no-wait write that sets a short non-zero busy timeout (for example 1000 ms) now passes; the old 0.5 s bound failed it. |
| Evidence | Planted in a scratch worktree: `nowait_write` sets `PRAGMA busy_timeout = 1000` in place of `0`. The test passed in 1.28 s. With the original V7 fault (no `busy_timeout = 0` at all) it fails at 10.76 s, as the report says. |
| Suggested fix | Keep the 2 s bound for load, and add the spec's own observable: wrap the request's connection (the `_open_nowait` seam already exists) and assert that `PRAGMA busy_timeout` reads 0 when the request's statement runs. |

### U3b-F4

| Field | Content |
|---|---|
| ID | U3b-F4 |
| Severity | nit |
| Status | unverified |
| Requirement | STO-347; Task 9's own reasoning for `COMMIT_CAP_S` |
| Where | `tests/storage/test_busy_cap.py:158-188` (`test_job_busy_every_run_fails_at_the_first_requeue_reaching_the_cap__STO_347`) |
| Scenario | Run 1 commits unit `u1` inside the run (`first_unit`) and then works `WORK_S`. A busy requeue adds `2 * run + tick` (`worker.py:995-1002`), so with the 1 s cap run 1 may last at most 0.375 s: 0.175 s of slack for the commit and wake-up. Task 9 saw a run that commits wait 0.28 s behind another write under load, and gave the sibling reset test its own cap of 2 s for exactly this reason (report, "Failures seen under load"). The same delay in this test's run 1 makes the first requeue reach the cap, the job fails after one run, and `len(seen) == 2` fails. |
| Evidence | Reasoning from the code and Task 9's report. Not reproduced: 90 loaded repeats of the three worker-level cap tests (`-n 8` beside 18 CPU burners) passed, and 40 loaded runs of this test's setup gave a first-requeue `busy_s` of 0.652 to 0.667 s, so 0.33 s of margin on this machine. |
| Suggested fix | Use `COMMIT_CAP_S` and `COMMIT_WORK_S` for this test as for the reset test, or commit `u1` before the loop starts (the checkpoint only has to exist and be kept), so no run that counts toward the cap writes. |

### U3b-F5

| Field | Content |
|---|---|
| ID | U3b-F5 |
| Severity | nit |
| Status | confirmed (by reading) |
| Requirement | STO-001 ("deleting one loses no information"), STO-284 |
| Where | `tests/storage/test_maintenance.py:353-363` (`_REBUILT` lists `corpus_meta` whole) |
| Scenario | The "tables unchanged" check leaves out all of `corpus_meta`, because the rebuild may write the fence and `keyword_options`. The same table holds `corpus_uid`, `corpus_id` and `artifact_seq_high` (STO-108), which the keyword rebuild reads (`rebuild.py:303`). A rebuild that changed or lowered `artifact_seq_high`, or rewrote an identity row, would lose information and still pass this test. |
| Evidence | Reading `_source_tables` and `_REBUILT`; the keys written in `corpus_meta` by storage code are `corpus_uid`, `corpus_id`, `keyword_rebuild`, `keyword_options`, `artifact_seq_high` and the fence key. |
| Suggested fix | Compare `corpus_meta` rows except the keys the rebuild and the lease may write by spec (the fence key, `keyword_options`, `keyword_rebuild`, `keyword_rebuild_pending`), as `embedding_spaces` already drops only its two file columns. |

## Open items the reports leave

| Task | Item | Disposition | Why |
|---|---|---|---|
| 9 | `_acquire`'s relocation check (STO-155) has no test (W9) | Fix in I1 or defer with an ID | U3b-F1 |
| 9 | Removing `_lost` on `LeaseLost` in `_settle_open_failure` survives (E10) | Acceptable | Confirmed it survives. It is equivalent within one pass: the test still asserts `tries == ["lost"]`, so no second count write is tried, which means the loss is already known at the next pass, where `_step` calls `_lost` (`worker.py:741-743`). The only difference is that the release comes one pass later |
| 9 | The STO-230 readers test cannot tell WAL from a rollback journal (M1) | Acceptable | Confirmed the readers test passes with `journal_mode = DELETE`. The suite still catches that mutant: `test_lease.py:216, :223`, `test_migrate.py:121`, `test_querylog.py:67` and `test_reopen_after_crash.py:179, :262` assert `wal`. A test that tells the two apart by behaviour would add little |
| 9 | Stalled-holder suspend window during the heartbeat's registry write | Fix in I1 (test only), before Task 16's matrix runs | U3b-F2 |
| 9 | `TICK_S` belongs in `timing.py` | Acceptable as is | `worker_kit.TICK_S` is computed from the product's `MIN_TICK_S` and `MAX_TICK_S`, so it follows them; moving it is tidying for Task 15 or later, with no failure scenario |
| 10 | The kill test does not check WAL recovery (P survives; a `wal_autocheckpoint = 0` mode in `maint_writer.py`) | Acceptable, no change | STO-341 does not state WAL recovery, and the file already catches P: with "a write open removes a leftover `-wal`" planted, `test_probe_never_makes_another_open_read_only__STO_253__STO_341` fails (run in a scratch worktree) |
| 10 | The P1 plan's STO-198 step text names a test whose heartbeat clause moved | Acceptable, no edit | The P1 plan is finished and frozen (`.claude/rules/plans.md`); RDM-203 passes; the moved clause has its own STO-198 test |
| 12 | `LeaseEnv` builds with `create_corpus`, not `make_corpus` | Defer (cost only), with a home | No behaviour depends on it. It adds a migration per lease test. A one-line change in a fix batch, or the first storage task of P2 |
| 12 | `ProcEnv.store` hides `LeaseEnv.store()` | Acceptable (nit) | No `LeaseEnv` method calls `self.store()` (`lease_kit.py`), so nothing breaks today; rename when the kit next changes |
| 12 | `SLOT_POLL_S` belongs in `timing.py` | Acceptable (nit) | One user; `test_slots.py:28` states the reason beside it |
| 12 | Six unmarked `test_lease_start_checks.py` tests over 2 s under load | Acceptable; Task 16's CI budget decides | Timed at `-n 4`, quiet, three runs: `lease_lost_in_a_hook` 1.73 to 1.75 s, `worker_registers_the_hooks` 1.31 to 1.32 s, `odd_seq_file_rebuilt` 1.14 to 1.17 s, `migration_rebuild_enqueued_never_run_in_open` 0.88 to 0.91 s, `hook_errors` 0.56 to 0.57 s, `moved_original_restored_after_a_day` 0.45 to 0.47 s. The `storage-process` suite at `-n 4` beside 16 CPU burners had no unmarked test over 2.0 s. If the CI Linux budget flags one, mark `lease_lost_in_a_hook` `slow` (88 % of the budget when quiet) |

## Runs

| Command | Result |
|---|---|
| `uv run pytest --suite storage-process` (suite name from `tests/suite_options.py` `SUITES`; 8 workers), five times in a row | 5 of 5 exit 0, 181 passed each, 55.5 to 57.1 s |
| `uv run pytest --suite storage-process -n 4` beside 16 CPU-bound processes (18 logical cores, load average 14) | exit 0, 181 passed in 95.5 s; `tools/test_budget.py` on its JUnit file: 0 unmarked tests over 2.0 s |
| The 15 files of the unit on Python 3.12 (`uv run --isolated --python 3.12 pytest ...`) | 322 passed |
| `tools/trace_check.py` M0; M1 P1; M1 I1 (with the phase map) | `untested: 0`; `untested: 0`; `untested: 1` (RDM-225), as RDM-225 expects |
| `uv run ruff check tests/storage tests/support`; `ruff format --check` | pass; 92 files formatted |
| Timing scan on `tests/storage/*.py tests/support/*.py`; `PENDING` | `no offenders`; the set is empty |

## Planted faults re-run

Each fault was one exact substitution (match count 1) in `src/` of a scratch worktree at HEAD
(`git worktree add --detach`), run on the named tests and then reverted; the worktree was
removed. Each task's twice-the-interval mutant is marked (2x).

| File | Fault | Result |
|---|---|---|
| `test_worker.py` | Stay-away after a yield `4 * poll_s` (W1b, 2x) | yield test fails: first try 4.09 s against `< 3` |
| `test_worker_relocation.py` | `_same_dir` always true (W9c) | 3 tests fail |
| `test_worker_relocation.py` | Acquire-time check removed (W9) | 5 passed (U3b-F1) |
| `test_epoch_guard_m1.py` | Hold `tick + min(run, 2 * budget)` (2x) | long-run test fails: held 2.55 s against 1.9 s |
| `test_epoch_guard_m1.py` | `_lost` removed in `_settle_open_failure` (E10) | passes (equivalent within one pass, table above) |
| `test_busy_cap.py` | Cap at twice its value (B1, 2x) | 4 tests fail |
| `test_jobs.py` | Preemption one below the running limit (J3) | `test_claim_respects_configured_limit__STO_161__STO_165` fails |
| `test_multiprocess.py` | A queued job's pause not written (M3) | STO-233 test fails |
| `test_multiprocess.py` | `journal_mode = DELETE` (M1) | readers test passes (table above) |
| `test_reopen_after_crash.py` | Reopen budget doubled (2x) | 3 fake-clock budget tests fail |
| `test_reopen_after_crash.py` | A write open removes a leftover `-wal` (P) | the probe test fails |
| `test_purge_superseded_holder.py` | No fence read before the moves (S) | 3 tests fail, the merged fence test among them |
| `test_copy.py` | Copy of the main file instead of `VACUUM INTO` (G) | `test_copy_consistent__STO_300` fails: epoch 1 against `>= 5` |
| `test_maintenance.py` | `rebuild_derived` enqueues no vector rebuild (A) | STO-001 fails: `file_rows=0, delta_rows=61` |
| `test_querylog_no_wait.py` | `EVL_LOG_WRITE_FAILED` kind `error` (J) | 4 tests fail |
| `test_db_readonly.py` | Siblings never made writable (K) | `[ours]` and the read-only window test fail |
| `test_vecfile.py` | No-wait write keeps the busy timeout (V7) | fails: 10.76 s against 2.0 s |
| `test_vecfile.py` | No-wait write waits 1 s | passes (U3b-F3) |
| `test_rebuild.py` | Vector jobs claimed without the lock (R6) | `vector_jobs_wait_for_the_lock` fails |
| `test_slots.py` | Tick `2 * poll_s` (S3b, 2x) | cross-corpus test fails: 3.96 s against 3.0 s |

## Checked and found sound

- **Serial markers.** These commits remove one `serial` marker, the STO-230 search test in
  `test_vecfile.py`: safe to share the machine (own data home, own holder connection); its bound is
  U3b-F3. The other removals between 11 and 7 serial items are Task 13's (unit U4b).
- **Task 9's changes beyond the audit.** The preemption test's `attempts == 2` closes a real
  hole (W10 passed at HEAD). The new suspend point removes the checkpoint-transaction window
  (U3b-F2 is the window left). The reset test's own cap is sound and survives B2. `time.monotonic()`
  for `again - raised` is right, and `held_s` must stay wall time, since `not_before` is wall
  time.
- **Negative checks.** No fixed sleep is an assertion's only evidence in the 15 files. The
  remaining waits are handler work durations, condition waits with long timeouts,
  `WorkerSteps` pass counts, idle exits the loop decides, or diagnostics. The free-job claim in
  `test_slots.py` is a well-chosen counted pass.
- **STO-001's new test.** It deletes every derived file STO-001 names (vector files,
  `vectors/ann/`, both `tmp/` directories, `<data home>/cache/`). It proves none is left and that
  no file serves search, runs `rebuild_derived` (STO-284) under a live holder so the lease-start
  check cannot stand in for it, and compares keyword and dense answers and the source-of-truth
  rows. Fault B (keyword rebuild skipped) passing is correct for STO-001: no file holds the
  keyword index, and `test_rebuild_derived_gives_same_results__STO_284__MST_019` asserts both kinds
  are enqueued. The table comparison is U3b-F5.
- **Merged tests against their requirement text.** `test_corrupt_database_halts_the_corpus__STO_055__STO_341__STO_288`
  (STO-288: no write, a single error line, the corpus left alone; each point checks that nothing
  is tried again); `test_open_failure_dead_letters_the_named_unit__STO_341__STO_167` (STO-341's
  "when the unit's subject is a document, work item or artifact" across named, ended, caught and
  inner units); `test_try_take_none_while_another_process_holds_the_slot__STO_163` (another
  process's slot is not free and is freed by the OS on a kill). Each asserts what its requirement
  states.
- **Timing margins under load.** The relocation test's `DUE_S = 2.0` assumes the move finishes
  first. 24 loaded repeats timed the move at 0.06 to 0.31 s, about six times inside the margin. The
  yield, backoff, long-run and cross-corpus bounds each fail their 2x mutant (table above) and
  passed the loaded run.
- **Audit items.** Every non-KEEP and cost item of both audits' sections for these 15 files is
  done or has a stated reason: `max_ms <= 100` is kept under `serial`; `run_py_pool` would shorten
  nothing; the capacity test is moderate; the `make_artifact` move is deferred under U4a.
- **Interfaces and documents.** `worker_kit.py` and `rebuild_kit.py` reach product internals only
  where the tests did before (`_Runner._step`, `store._connection()`). No living document was
  changed by appending in these commits. The baseline report addition in `97f3f85` is a record.

## Audit

| ID or item | Decision | How or why |
|---|---|---|
| U3b-F1 | Fix now, by sub-agent (FB-U3b) | A STO-155 test that fails when `_acquire`'s relocation guard is removed |
| U3b-F2 | Fix now (FB-U3b) | The stalled-holder test probes both databases after suspending and re-suspends when one is busy; a hang fails fast and says why |
| U3b-F3 | Fix now (FB-U3b) | Assert `busy_timeout` is 0 when the no-wait statement runs |
| U3b-F4 | Accepted | Margin of 0.33 s measured under load; the sibling test that failed has its own cap. Watched in Task 16's CI runs |
| U3b-F5 | Fix now (FB-U3b) | The STO-001 test compares `corpus_meta` too, apart from the keys the rebuild is documented to write |
| `LeaseEnv` on `create_corpus` | Accepted | Cost only: every lease test passes and the fault results were measured this way; no requirement is affected |
| The six lease-start tests | Accepted | All under 2 s at `-n 4` on a quiet machine (highest 1.75 s); Task 16's CI budget run decides |
| The other report open items | Accepted | For the reasons the review gives |

## Re-review of FB-U3b

Commit `06be523` (tests only), read against the audit above and the fix report
`docs/plans/reports/m1-i1-fb-u3b.md`. Mutants were planted one at a time in a scratch worktree at
`06be523` (`git worktree add --detach`, run with `PYTHONPATH` at the worktree's `src`, removed
afterwards).

Counts: 4 of 4 audited findings fixed; 1 new finding (minor, unverified).

| Finding | Fixed | Evidence |
|---|---|---|
| U3b-F1 | Yes | `tests/storage/test_worker_relocation.py::test_acquire_follows_a_relocation_the_refresh_missed__STO_155` drives `_refresh` once and then `_step`, so no refresh can follow the move first; it spies `runner.lease.try_acquire` (the instance attribute `_acquire` calls) with the path the corpus is served at. Mutant: `_acquire`'s `self._follow(state, record)` / `return False` replaced by `pass`. Result at `-n 4`: 1 failed, 5 passed; the new test fails at `assert tried_at == []` with the old path, and the captured log shows the very failure U3b-F1 describes (`fenced write refused ... write=job.claim generation=2 stored=1`, then `lease lost`). |
| U3b-F2 | Yes, with U3bB-F1 left | See "U3b-F2 in detail" below. |
| U3b-F3 | Yes | The spy wraps `vecfile._open_nowait` and reads `PRAGMA busy_timeout` on the same connection just before `_ENQUEUE_NOWAIT_SQL` runs, so it reads what `nowait_write` (`src/retrellysrag/storage/sqlite.py:691`) set for the statement. Mutant: `PRAGMA busy_timeout = 1000` in place of `0` in `nowait_write`. Result: fails with `assert [1000, 1000] == [0, 0]` in 1.7 s (it passed the 2 s bound before). A request made by any other route than the spied `execute` leaves the list empty and fails too. |
| U3b-F5 | Yes | `corpus_meta` left `_REBUILT`; the four excluded keys match the product's own names (`FENCE_KEY = "lease_generation"` in `storage/corpus.py`, `keyword_options`, `REBUILD_STATE_KEY = "keyword_rebuild"` in `storage/keyword.py`, `REBUILD_PENDING_KEY = "keyword_rebuild_pending"` in `storage/migrate.py`), and a precondition asserts `corpus_uid`, `corpus_id` and `artifact_seq_high` stay compared. Mutant (different from the report's two): the keyword swap also raises `artifact_seq_high` by 7. Result: fails, `corpus_meta` differs (`'8'` against `'1'`). |

### U3b-F2 in detail

| Question | Answer |
|---|---|
| Can the probe's own `BEGIN IMMEDIATE` disturb the scenario? | No. It runs before the successor starts, in a data home of its own, while the only other writer is suspended; it holds the write lock for one statement and rolls back, so nothing is written and no lease or job row changes. If the holder is not yet stopped (U3bB-F1), a holder write that meets the probe waits on its own busy timeout for microseconds; SQLite takes a write lock without blocking (`F_SETLK`, `LockFileEx` fail-immediately), so the probe never waits either (`timeout=0`). Closing the probe's connection does not checkpoint or remove the WAL, because the suspended holder still has the database open. |
| Is a non-busy probe error handled safely? | Yes. `busy_databases` re-raises anything whose primary code is not `SQLITE_BUSY` (`sqlite_errorcode & 0xFF`, so `SQLITE_BUSY_RECOVERY` and `SQLITE_BUSY_SNAPSHOT` count as busy); `suspend_between_writes` resumes the tree on any exception before re-raising, so no holder is left suspended. In `explain`, a probe error is caught and named, so the timeout message is not lost. |
| Does the re-suspend loop hold on Windows? | Yes as far as reading shows: `suspend_tree` suspends the launcher and the real interpreter (`tests/support/procs.py:68`), the probe's busy result comes from `LockFileEx` the same way, and every path that suspends either returns (the test's `finally` resumes) or resumes before leaving. |
| On a slow 3-core runner? | Yes. Each try waits up to 60 s for the next unit's key; a busy probe costs one resume and 0.5 s plus a commit. Three suspends in a row inside a write of milliseconds per second is negligible. |
| Is each 30 s wait measured from the right event? | Yes. `TAKEOVER_S` starts after the successor is started, and the lapse it waits for (3 s) began at the stalled holder's last heartbeat, before the suspend, so the wait is never shorter than what it covers; the predicate is a different holder in the lease row. `FINISH_S` starts at that takeover, the event after which only the lease-start recovery and at most three units of 0.5 s remain. |

### U3bB-F1

| Field | Content |
|---|---|
| ID | U3bB-F1 |
| Severity | minor |
| Status | unverified (reasoning; not reproduced) |
| Requirement | STO-195, MST-092; `.claude/rules/testing.md` (timing and processes); U3b-F2 ("removes the window instead of shrinking it") |
| Where | `tests/storage/test_worker.py:356-362` (`suspend_between_writes`: `suspend_tree` and then one probe) |
| Scenario | `psutil.Process.suspend` is `kill(SIGSTOP)` on Linux and macOS, which returns before the target stops: the kernel wakes one thread, which then stops the others. On Windows `NtSuspendProcess` is likewise not guaranteed to have stopped a thread running on another core when it returns. On a loaded runner, the holder's heartbeat thread can run for a scheduling delay after `suspend_tree` returns; if the probe completes in that delay and the heartbeat then opens its `registry.db` write, the holder stops inside the write that the probe reported free. The test then waits `TAKEOVER_S` and fails. |
| Evidence | Reasoning from the documented semantics of `SIGSTOP` group stop and `SuspendThread`. The window is a scheduling delay (microseconds quiet, possibly milliseconds under load) multiplied by the chance the heartbeat starts a write in it, far smaller than the window U3b-F2 removed. When it happens the failure message now names `registry.db` as busy, so it is diagnosable, not silent. Not reproduced. |
| Suggested fix | Accept only a second clean probe taken after the stop has surely landed: probe, wait about 0.2 s (or until `psutil` reports every thread of the tree stopped), probe again; if the second is busy, resume and try the next unit as now. |

### Runs

| Command | Result |
|---|---|
| The four changed files (`test_worker_relocation.py`, `test_worker.py`, `test_vecfile.py`, `test_maintenance.py`) at `-n 4`, twice | exit 0 both times, 107 passed in 32.3 s; the stalled-holder test 6.7 s |
| F1, F3 and F5 mutants in the scratch worktree | each fails, as in the table above |

### Checked and found sound

- The F1 test does not depend on the guard's ordering beyond the spec: `_has_work` reads the
  old store before the guard, and the job is copied to B by `relocate`, so the second step finds
  it there; the job at A stays `queued`, which proves A was not written.
- The F2 change keeps the original assertions after the resume (idle exit, every unit committed
  once, `crash_resumes == 1`), and a re-suspend at unit 3 or 4 keeps them true: the earlier
  suspends last milliseconds, far below the 3 s lapse.
- No product code, spec, plan or living document changed in `06be523`; the report is a record.

## Audit of the re-review

| ID | Decision | How |
|---|---|---|
| U3bB-F1 | Fix now, directly | `suspend_between_writes` probes both databases again `STALL_SETTLE_S` (0.2 s `[CAL]`) after a clean first probe, and accepts the suspend only when both probes are clean. The window it closes is a few milliseconds and could not be reproduced on demand, so there is no red run; the change only adds a probe and cannot weaken the test. The test passed three times alone and `test_worker.py` passed at `-n 4` |

U3b is closed after one fix round.
