# M1 P1 review: STO-347, a job that stays busy ends (Task 25 addendum)

| | |
|---|---|
| Unit | STO-347 (D-110), uncommitted in the working tree on top of c355237: `storage/jobs.py`, `storage/worker.py`, `storage/protocols.py`, `storage/codes.py`, `config/keys_m1.py`, `migrations/corpus/0002_m1.sql`, `tests/storage/test_busy_cap.py` and the test-support edits |
| Reviewer | `code-reviewer`, 2026-12-05 |
| Standard | Spec 02 STO-347, section 12 "Job tables" and "Busy jobs", STO-055, STO-162, STO-164, STO-168, STO-197, STO-252, section 20 `data.worker.max_busy_s`; spec 12 section 5.1; D-110; MST-093; the implementer's report `docs/plans/reports/m1-p1-sto-347.md` |
| Probes | Scratch worktree at c355237 with the working-tree diff applied; four single-line mutants of the code run against `tests/storage/test_busy_cap.py`, plus two print probes (observed `busy_s` on Python 3.13 and 3.12, the capped job's run report). Worktree removed; no probe file left in the repo |
| Result | 0 must-fix, 1 should-fix, 2 notes |

Classes: **must-fix** = wrong behaviour, data loss, safety or a broken decision; **should-fix** =
a requirement not met or not really tested; **note** = a real but low-impact defect.

The behaviour matches STO-347 and D-110 on every path I traced: the fenced capping write, the
control-first order, the reset only on a new unit, and every other writer of `jobs` leaving
`busy_s` alone. The gap is in what the tests can see: half of the stated arithmetic has no test.

## F1 The run-time half of the busy seconds is untested: a mutant that adds only the hold, or only one tick, passes all 12 tests

| Field | Content |
|---|---|
| ID | R12-F1 |
| Class | should-fix (severity major) |
| Status | confirmed (mutants) |
| Requirement | STO-347 "Each busy requeue ... adds the run time of the run that ended busy and the hold it sets"; D-110 "the run time of each run that ended busy plus the hold that followed" |
| Where | `src/retrellysrag/storage/worker.py:996` (`busy_s=ran_s + hold_s`); `tests/storage/test_busy_cap.py:133-235` (the worker tests use handlers that return in about 1 ms) |
| Scenario | A regression to `busy_s=hold_s` (drops the run) or `busy_s=self.tick_s` (drops the run and the run-length part of the hold) makes a job whose busy runs each wait the full busy budget (about 120 s at the defaults) count 121 s per round instead of 241 s. At the default cap of 3600 s it then survives about 30 rounds instead of 15, so it can run for up to twice as long as D-110 allows. No test notices. |
| Evidence | Scratch worktree, each mutant applied alone at `worker.py:996`: `busy_s=hold_s` gave `12 passed`, and `busy_s=self.tick_s` gave `12 passed`. Observed values on the real code: `seen = [0.0, 1.0009]`, and the final `busy_s` was 2.0019 (Python 3.13 and 3.12). The run is about 0.5 ms, so the run-time terms (counted twice: once as run, once in the hold) are below what any assertion resolves. The queue-level tests pass `busy_s` in directly, so they cannot see the worker's arithmetic either. |
| Suggested fix | Add a worker test whose handler waits a known time before raising `STO_DB_BUSY`, for example 0.6 s with `max_busy_s` large (say 100). It asserts that the next run sees `busy_s >= tick + 2 * 0.6` (2.2 s). The hold-only mutant gives 1.6 s and the tick-only mutant gives 1.0 s. An upper bound such as `< 2.2 + 1.0` stays generous for Windows runners. Run it against both mutants. |

## F2 "The cap is read when the worker loop starts" has no test

| Field | Content |
|---|---|
| ID | R12-F2 |
| Class | note (severity minor) |
| Status | confirmed (mutant) |
| Requirement | STO-347 "The cap is read when the worker loop starts, like the busy budget"; spec 02 section 20 and `keys_m1.py` `takes_effect="restart"` |
| Where | `src/retrellysrag/storage/worker.py:437` (read once in `_Runner.__init__`), `:822` (passed to `requeue`) |
| Scenario | A regression that reads the cap at each requeue (`max_busy_s=int(self.cfg.snapshot().get(...))`) changes when a new value of a `restart` key takes effect, and no test fails. |
| Evidence | Scratch worktree, that mutant at `worker.py:822`: `12 passed`. No test in `test_busy_cap.py` changes the configuration while the loop runs. Whether such a test can tell the two apart depends on `ConfigService.snapshot()` re-reading `config.toml`. I did not check that, so the test might need a seam on the service instead. |
| Suggested fix | Low priority. Either add a worker test that starts with cap 2, then sets the key to 100 (file or service) after run 1 and still expects `failed` after two runs, or record it as covered by the CFG-007 `restart` tests, if those check the worker. |

## F3 The capped job's run report has empty `timings`; every other job the worker ends carries `timings.run_s`

| Field | Content |
|---|---|
| ID | R12-F3 |
| Class | note (severity minor) |
| Status | confirmed (probe) |
| Requirement | STO-347 "with its run report (STO-168)"; MST-093 "Every job writes a run report: counts per stage, timings, ..." |
| Where | `src/retrellysrag/storage/jobs.py:549` (`self._write_report(txn, job_id, {})`); compare `worker.py:1002-1006`, where a finished or failed outcome gets `timings.run_s` |
| Scenario | A user (or spec 13's `job_status`) opens the report of a job that STO-347 failed and sees `"timings":{}`. The last run's time, and the busy time that made the job fail, are absent, although the worker had both. A job failed by a handler exception carries `run_s`. |
| Evidence | Print probe in the scratch worktree, in the map-row test: `{"cost_usd":0.0,"counts":{},"dead_letters":[],"peak_memory_bytes":61947904,"timings":{},"tokens":{"input":0,"output":0}}`. The control-wins `cancel` at a busy requeue also writes `{}` (`jobs.py:530`, older code). |
| Suggested fix | Let the busy requeue take the run report the worker builds (`timings.run_s` = the last run), and write it in the capping branch and the cancel branch. Optionally add `busy_s` to `counts` or `timings`. |

## Checked and found sound

| Area | What I checked |
|---|---|
| Fencing of the capping write | The `failed` UPDATE in `requeue` runs in the same `BEGIN IMMEDIATE` transaction as `_running_control` (`state = 'running' AND lease_generation = ?`), behind the store's lease-carrying write (corpus fence). The read-modify-write of `busy_s` is inside that transaction, so no other writer can interleave. `test_busy_requeue_is_fenced` passes even with the job-level generation check removed, because the corpus fence refuses generation 1 first. Both fences exist, and STO-197's corpus fence is the one the spec names, so this is not a gap. |
| Reset only on a new unit | `checkpoint` sets `busy_s = 0` only in the new-unit fenced update (`jobs.py:422`). The already-done path leaves it, and the test covers both. The fenced update runs before `apply`, so a unit whose `apply` raises rolls the reset back with it. |
| Pending control at the capping write | `total` is computed only when `control == 'none'`, and `cancel` and `pause` branch first. A mutant that puts the cap first fails 6 of the 12 tests (both worker control tests and both queue control tests among them). Reading the pause as "adds nothing, since no hold is set" is the implementer's deviation 1. It is consistent with "sets no `not_before`" and with "a pause ... leave[s] it". It drops at most one run's busy time when a user pauses during a busy run. |
| Every other path leaves `busy_s` | The only writers of `busy_s` are `checkpoint` and the busy branch of `requeue`. `claim_next`, `finish` (pause, disk pause, final states), `requeue_orphaned`, `requeue_after_open_failure`, `set_control`, `resume`, `record_failure`, the corpus-copy reset (`copy.py:108`) and the `INSERT INTO jobs` in `vecfile.py` and `rebuild.py` (default 0) do not touch it. The queue-level test walks claim, preemption or release, pause and resume, disk pause, recovery and the open-failure requeue. |
| Arithmetic | `hold_s = tick + min(run, budget)`, `busy_s = run + hold_s`, as the spec says. `>=` at the cap: the queue test reaches exactly 2.0, so a `>` mutant fails it. `busy_s` is validated as finite and non-negative (NaN refused). |
| Error classes at the boundary | Handler `STO_DB_BUSY` with `reason = open_failed` returns before the busy branch (STO-341 untouched). Below the cap it retries, at the cap it fails, and a pending control wins. A requeue write that fails stays pending with the same `busy_s`, which is added once because the failed transaction rolled back. `STO_DISK_FULL` becomes a disk pause, which adds nothing. `STO_DB_CORRUPT` halts, and `LeaseLost` gives the lease up. A busy claim or acquire is a failed step, not a job's busy. |
| Schema and key | `ALTER TABLE jobs ADD COLUMN busy_s REAL NOT NULL DEFAULT 0` is additive per STO-252. The 0002 upgrade check compares the M0 columns and checks the new column at 0. A report-only read of an older corpus raises before any `jobs` select, so the new `_COLUMNS` cannot meet an M0 table. The key is `int`, default 3600, `minimum=1`, `restart`, user layer (spec 12, layers `U`). |
| Message and catalogue | The message names `int(total)` seconds and the cap, and contains no path. The `STO_DB_BUSY` hint in `codes.py` now matches the spec 02 code table. The implementer's report says that file was not updated; it has been since. |
| Windows and 3.12 margins | The two worker tests that assert `1 <= seen[1] < 2` need each busy run under 0.5 s, since `tick + 2 * run < 2`. Observed runs are about 1 ms on 3.13 and 3.12 (run 1 includes one checkpoint write), so the margin is over 100 times. Waits use `wait_for` with 30 s. The pause test's 2.5 s wait is a duration, not a synchronisation, and the worker thread is stopped and joined in `finally`. |
| Scope note (not a finding) | If another process holds the corpus write lock continuously, the busy requeue's own write cannot commit. The job stays `running` with a pending requeue, and the cap cannot fire, since no write can. This follows from "a job is failed only at a busy requeue" and "a requeue that fails stays pending". The cap bounds intermittent busy, which is the case D-110 describes, not a lock that is never released. |

## Audit (coordinator, 2026-12-05)

| Finding | Outcome | Reason |
|---|---|---|
| R12-F1 | Fix now, by sub-agent | Confirmed by the reviewer's mutants (`busy_s=hold_s` and `busy_s=self.tick_s` both pass). The run time is half of the sum STO-347 states, so a worker test must see it: a handler that works about 0.6 s before raising `STO_DB_BUSY`. |
| R12-F2 | Fix now, by sub-agent | STO-347 says "the cap is read when the worker loop starts". A worker test that changes the key after the loop starts, and shows the old cap still applies, closes it cheaply. |
| R12-F3 | Fix now, by sub-agent | MST-093 asks for timings in every run report, and STO-347 asks for a run report at the cap. The capping write and the older cancel-at-busy-requeue write both store `timings: {}`. Both get `timings.run_s` of the last run from the worker. |

**Fix round (2026-12-05).** All three fixed, test first (`docs/plans/reports/m1-p1-sto-347.md`, "Fix round R12"). F1's new test fails against both reviewer mutants (run 2 saw 1.604 and 1.0 s). F2's test fails against a live-config read (the job succeeds at run 3). F3's four tests fail on the old code (`timings == {}`, or a `TypeError`). I checked the diff: `requeue` takes the worker's report and writes it only when that write ends the job. **Closed.**

**Left over (pre-existing, outside STO-347):** a `cancel` that wins at a preemption, stop, yield or release requeue still writes an empty report (MST-093). This is deferred to the end of M1 in the kickoff's "Deferred findings" list as R12-F3b.
