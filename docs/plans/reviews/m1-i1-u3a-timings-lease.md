# M1 I1 U3a review: test timings, the timing scan and the lease files (Task 8)

Unit: Task 8 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, commit 4d819b4 (diff
against ade822a). Inputs read: `docs/plans/reports/m1-i1-task-08.md`,
`docs/plans/reports/test-audit-storage-concurrency.md`, `.claude/rules/python.md`,
`.claude/rules/testing.md`, every `docs/plans/m*-lessons.md`, spec 16 RDM-224, spec 02 section 12
(STO-111, STO-190 step 6, STO-342, STO-343). Mutants ran in scratch worktrees at 4d819b4 and
ade822a (the new and the old lease files against the same `src/`), each `src/` file restored
after its run; the worktrees and the probe directory `tests/_review_u3a/` were removed
afterwards. No project file was edited.

Result: 1 must-fix, 5 should-fix, 3 nit. The kit, the condition waits and the tick counters
are sound, the seven planted faults I re-ran fail as the report says, and the trace check is
unchanged. The defects are in how far some shortened negative windows reach, in one interval
bound the report claims but the test does not have, and in the scan's file walk and forms.

## Findings

### U3a-F1 (must-fix): the merged step-5 test no longer shows a lockless holder keeps trying for longer than one lapse

| Field | Content |
|---|---|
| Requirement | STO-111 ("Its heartbeat thread tries `worker.lock` without waiting at each heartbeat"), STO-343; plan global constraint "A test that is merged ... must still fail when its requirement is broken" |
| Where | `tests/storage/test_lease_os_lock_retry.py:286-300` (the first loop of `test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343`, which holds the former `test_hooks_never_run_while_another_process_holds_the_lock__STO_343`) |
| Scenario | The former test watched C, a step-5 holder without the lock, for `3 * LAPSE_S` (9 s) while the stalled A held `worker.lock`, asserting at every poll that C kept the lease and ran no hook. The merged loop watches three of C's beats (about 3 s, one lapse). A lease that gives up after a bounded number of failed lock tries (a plausible "bounded retry" design that STO-111 forbids: a stalled owner can stay stalled for a long laptop sleep) is no longer caught. |
| Evidence | Mutant in `_take_lock_late`: count each failed `try_acquire` per token and call `self._mark_lost(held)` at the sixth. New five files at `-n 4`: `63 passed`. Old five files (ade822a) against the same mutant: `FAILED test_hooks_never_run_while_another_process_holds_the_lock__STO_343`, `1 failed, 61 passed`. The coverage was lost in this commit. |
| Suggested fix | Make the first loop span more than two lapses of C's own beats (for example `2 * timing.LAPSE_FACTOR + 1` beats, about 7 s; the test is `slow` already), and record the bounded-retry mutant in the report. |

### U3a-F2 (should-fix): the release-hook tests hold the lock for only about half a second of probe tries

| Field | Content |
|---|---|
| Requirement | STO-111, STO-343 ("Every path that frees `worker.lock` ... first takes that lock"; the lock is never freed before the hook exits) |
| Where | `tests/storage/test_lease_os_lock_retry.py:50` (`PROBE_TRIES = 10`), `:686` and `:714` (`probe.never_takes(PROBE_TRIES)` while the hook blocks) |
| Scenario | The former mega test waited `never_takes(3 * HEARTBEAT_S)` (3 s) with the hook blocked, in both the heartbeat give-up path and the `release()` path. The split tests wait for 10 failed probe tries, at 0.05 s each about 0.5 s. A free path that waits for the hooks with a bound and then frees the lock anyway (a timed join, a "hook took too long" fallback) frees it about 1 s after entry, after the new window has closed. |
| Evidence | Mutant in `_free_lock`: enter each hook on a helper thread and `join(1.0)`, then free the lock. `-k "before_lock_release_holds or release_holds_the_lock"`: new tests `2 passed in 2.33s`; old mega test `FAILED ... AssertionError: another process took worker.lock`. The five new files against the same mutant: one test failed and the run then hung until the 900 s limit (`timeout` exit 124), so the suite does notice this mutant, but through a side effect (a hook raising on its helper thread is no longer logged, and a blocked hook thread hangs the worker), not through the two tests that own the property. A variant that logs the helper thread's error would leave only the hang. |
| Suggested fix | Tie the window to the lease's own timers rather than the probe's poll: keep the hook blocked until the probe has failed for more than one heartbeat and one `RECHECK_AFTER_S` (for example `PROBE_TRIES` derived from `2 * timing.HEARTBEAT_S / PROBE_POLL_S`), and mark both tests `slow` (they are at the budget already, U3a-F6). |

### U3a-F3 (should-fix): the step-6 busy retry has no upper bound; the report's twice-interval claim is wrong

| Field | Content |
|---|---|
| Requirement | STO-190 step 6 ("a `STO_DB_BUSY` failure is retried at each heartbeat interval", spec 02 line 377); testing rules, "a bound ... must still fail on a mutant that breaks the spec's bound, for example twice the stated interval; record that mutant" |
| Where | `tests/storage/test_lease.py:677`; report deviation 5 ("the two interval claims of the file (the heartbeat interval, the step-6 retry) have explicit bounds, each failed by a twice-interval mutant (F18, F9)") |
| Scenario | The test asserts only `calls[2] - calls[0] >= 1.5 * HEARTBEAT_S`. F9 retries at 0.01 s, a too-fast mutant, not a twice-interval one. A retry at twice or ten times the heartbeat passes. |
| Evidence | Mutant `held.stop.wait(2 * self.heartbeat_s)` in `_become_holder`: `1 passed in 4.51s`. `held.stop.wait(10 * self.heartbeat_s)`: `1 passed in 20.53s`. F9 (`wait(0.01)`) fails, as reported. |
| Suggested fix | Add the upper side, measured between the tries: `calls[2] - calls[0] < 2 * 1.5 * timing.HEARTBEAT_S` (two gaps, each under 1.5 heartbeats `[CAL]`), and correct deviation 5 in a short addendum to the report (a record). |

### U3a-F4 (should-fix): the scan sees no file when the checkout path has a directory starting with a dot

| Field | Content |
|---|---|
| Requirement | RDM-224 (1) ("a scan of `tests/` fails when a test sets one of them to a literal number") |
| Where | `tests/tools/test_timing_scan.py:214`: `not any(part.startswith(".") for part in p.parts)` tests the parts of the absolute path |
| Scenario | In a checkout under `.claude/worktrees/<name>/` (where an agent's isolated worktree goes), `~/.local/src/...` or any other dot directory, every file is filtered out, `_test_files()` is empty and `test_timings_come_from_the_fixture__RDM_224` passes whatever the tree holds. CI paths have no dot part, so CI is not affected; a reviewer or implementer working in such a worktree is. |
| Evidence | Probe: a worktree of 4d819b4 under a scratch `.hidden/` directory with a planted `tests/storage/test_planted_offender.py` (`make_registry(data__worker__lapse_s=3)`): the test `1 passed in 0.01s`. The same planted file in a worktree without a dot part: `1 failed`, naming `test_planted_offender.py:3: keyword`. |
| Suggested fix | Filter on the parts relative to `TESTS` (`p.relative_to(TESTS).parts`), and add a planted-path case to `test_timing_file_is_exempt_and_offenders_name_their_file__RDM_224`. |

### U3a-F5 (should-fix): literal timings in a planted test source pass the scan, and no task converts them

| Field | Content |
|---|---|
| Requirement | RDM-224 (1); plan Task 8 step 2 (`PENDING` names the files not yet converted; completion check 1 requires it empty) |
| Where | `tests/tools/test_test_suites.py:605-607` (`data__worker__heartbeat_s=1`, `data__worker__lapse_s=3`, `data__worker__election_poll_s=1` inside the `PROCESS_GUARD_REAL` source string, which a nested pytest run writes out and runs); `tests/tools/test_timing_scan.py:182-187` (a string constant is checked only against the TOML pattern) |
| Scenario | The scan sees a string only as TOML text, so Python source held in a string is never scanned. This file is not in `PENDING` and passes the scan today, so no wave-6 task converts it and `PENDING` can be emptied with a test still setting the three keys to literals. Today's values equal the test values, so nothing breaks; a change of `timing.py` would not reach this test. |
| Evidence | `timing_offenders(_test_files())` lists exactly the twelve `PENDING` files (`PENDING` minus offenders and offenders minus `PENDING` both empty); the probe form `python_source_in_string` (the same text in a string) gives no offence. |
| Suggested fix | Parse a string constant that holds a newline and parses as Python (`ast.parse(textwrap.dedent(s))`) and scan it as a nested module; then put `tests/tools/test_test_suites.py` in `PENDING` for Task 13 (or convert its three keywords with `**timing.worker_overrides()` in the source text). |

### U3a-F6 (should-fix): three unmarked lease tests sit at the 2 s budget on a fast machine

| Field | Content |
|---|---|
| Requirement | RDM-224 (2) ("No test without the `slow` marker takes more than 2 s `[CAL]` in its call phase on the CI Linux runner (4 vCPU, Python 3.13)"); report open item 4 |
| Where | `tests/storage/test_lease_os_lock_retry.py:670` (`test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343`), `tests/storage/test_lease.py:202` (`test_readers_need_no_lease_writes_use_wal__MST_031`), `tests/storage/test_lease_start_checks.py:598` (`test_hook_errors__STO_288`) |
| Scenario | Their time is mostly fixed waits, not CPU: the first waits up to one heartbeat (1 s, at a random phase) for the give-up plus 13 probe tries; the second has a 1.5 s reader window after three child starts. On the slower CI runner, where four workers share two physical cores, the margin of 0.1 to 0.3 s will not hold, and the budget gate of RDM-224 (4) fails the run. |
| Evidence | On this machine (18 cores), JUnit call times at `-n 4`, three runs: 1.72 to 1.81 s and 1.68 to 1.69 s; beside 20 CPU-bound processes 1.88 s; at `-n 16` beside 40 CPU-bound processes 1.85 s and 1.71 s, `test_hook_errors__STO_288` 1.61 s (report: 1.94 s at `-n 8`). The heartbeat phase alone makes the first test's time vary by up to 1 s. |
| Suggested fix | Mark the first two `slow` now (the first also needs a longer window, U3a-F2); for the third, mark it `slow` or check it in Task 16's CI timings before C3. |

### U3a-F7 (nit): scan forms that set a timing to a literal and pass

| Field | Content |
|---|---|
| Requirement | RDM-224 (1); testing rules, "Guard scans are heuristics" (the scan sees only the forms it lists) |
| Where | `tests/tools/test_timing_scan.py:7-21` (the docstring's form table and its "a value built at run time ... passes it") |
| Scenario | Fourteen forms pass: `write_user(key="data.worker.lapse_s", value=3, ...)` (keywords), an f-string or `%` format of TOML text, TOML `[data]` then `worker.lapse_s = 3` or `worker = { lapse_s = 3 }`, a quoted TOML key, `"--idle-exit=2"`, a local variable, a tuple-unpacked module constant, a class attribute, `2 + 1`, a wrapper whose own parameter has another name (`def worker_run(env, idle=1.0)`), and Python source in a string (U3a-F5). Only the last occurs in the tree today. Most of the rest are literals, not values "built at run time", so the docstring understates what passes. |
| Evidence | Probe `tests/_review_u3a/test_scan_forms.py`, one planted file per form: `14 failed` (each "not reported"). |
| Suggested fix | Cover the cheap ones (keyword `key=`/`value=` of a call, `--idle-exit=<n>`, TOML under `[data]` as `worker.<key>` and an inline table) with planted cases, and list the rest in the docstring as forms the scan does not see. |

### U3a-F8 (nit): the folded :807 scenario is now caught only by the logging test

| Field | Content |
|---|---|
| Requirement | STO-195 (a holder without the lock finds the loss at its next heartbeat), STO-342 |
| Where | `tests/storage/test_lease_os_lock_retry.py:373` (the fold of `test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342`) |
| Scenario | The deleted test moved the row while C held the lease without the lock. Its scenario, a lockless holder whose beat finds the row moved, is not in the folded test (which moves the row inside the flag-write seam, after the lock take). |
| Evidence | Mutant in `_beat_until_stopped`: `if not alive` gives up only when `held.has_lock`, else `continue`. Old files: `FAILED test_flag_write_that_finds_the_lease_taken_frees_the_lock__STO_342` and `test_lease_and_storage_logging__STO_289`. New files: only `test_lease_and_storage_logging__STO_289` fails. Coverage holds, by a test named for logging. |
| Suggested fix | Add one line to the folded test's docstring, or assert `c.lost(token)` in a step of `test_released_row_takeover_also_retries_the_lock` before A resumes (C is lockless there); no new test is needed. |

### U3a-F9 (nit, unverified): the kit's registry reads after a kill have no Windows retry

| Field | Content |
|---|---|
| Requirement | Testing rules, "Three systems": the first SQLite open after a killed process can fail with `disk I/O error` on Windows; retry the open for a few seconds in tests |
| Where | `tests/support/lease_kit.py:436-444` (`_connect`), used by `row()` inside `late_take` (`:292-296`) right after `a.kill()` |
| Scenario | On Windows the first open of `registry.db` after the killed child may raise `sqlite3.OperationalError: disk I/O error` inside the `wait_for` predicate, which does not catch it, and the test fails. The four former copies had the same gap (not a regression), and P1's Windows CI passed with them; the kit is now the one place to close it. |
| Evidence | Reasoning only; not reproduced (no Windows machine here). Settled by a Windows CI run of the lease files at `-n 4`, or by a retry in `_connect`. |
| Suggested fix | Retry `sqlite3.connect` plus the first statement in `_connect` for a few seconds on `disk I/O error` only. |

## Plan focus and the coordinator's questions

| Question | Answer |
|---|---|
| Scan forms of the plan | All four plan forms (`heartbeat_s`, `lapse_s`, `election_poll_s` set as a literal; `idle_exit_s` passed as a literal) and the report's extras (keyword, default, dict, pair, subscript, TOML, module constants, string constants naming a key) are caught; the planted-form test fails with each branch removed (report). Gaps: U3a-F4, U3a-F5, U3a-F7. |
| `PENDING` | Exactly the files that offend today (both differences empty); no lease file is in it, and the third scan test checks `test_lease.py` by name. It cannot go stale silently before wave 6 in a way that hides a lease file. |
| Offender report for Tasks 9 to 13 | Usable: `uv run python tests/tools/test_timing_scan.py <files>` prints each offence with its path and line, exits 1 on an offence and 0 otherwise; relative and absolute paths both work, and the timing file is exempt. |
| Planted faults re-run | F3 (status at twice the lapse: `[] == ['STO_NO_WORKER']`), F18 (heartbeat at twice its interval: `2.022 < 1.5` fails), F24 (2 of 6 released_at tests fail), F12 (only `test_late_flag_write...` fails), F22 (both lost-mutex tests fail), F28 (`'running' == 'queued'`), F9 (step 6 at 0.01 s fails). All as reported. |
| Trace check | Before and after: M0 `untested: 0`; M1 P1 `untested: 0`; M1 I1 `untested: 1` (RDM-225). No test named in a requirement map was removed; the deleted names appear only in the frozen P1 plan's step text and in records (open item 1). |
| Waits widened to 30 s | `WAIT_S` waits are liveness waits; none bounds an interval. The interval bounds are F18's mean-gap check and the status test's lapse, both measured from the row's stamps; the step-6 bound has no upper side (U3a-F3). |
| Bounds from the spec's event | `wait_row_older` measures from the row's own `heartbeat_at` or `released_at`; no bound is measured from process exit or a Windows lock release. |
| Windows | Every child and probe is stopped tree-wide through `procs.stop`, and suspended or resumed through `suspend_tree`/`resume_tree`. The `outside`/`total` open count of the race test stays POSIX-only. The disk I/O retry: U3a-F9. |
| `election_poll_s` 2 s to 1 s | The worker's tick halves (0.5 s to 0.25 s). No test's meaning depended on 2 s: the worker-loop tests wait on conditions, and the one that needed a later acquire (`test_lease_lost_in_a_hook...`) now runs until its job succeeds. `WorkerSteps.wait(2)` spans about 0.5 s, enough for F28, which claims at the first pass. |
| Lock probe in a `lease_kit` child | Still the real OS lock: `lock_for(path).try_acquire()` in a separate process, the same `filelock` OS class (`flock`, `LockFileEx`) the old `lock_proc hold` used with a blocking wait; a non-blocking try goes through the same `_acquire`. Start-up measured at 0.04 s here. |
| Deviations | 1 (plain functions, not a pytest fixture): agree; RDM-224 (1) says "one fixture of test values", which these functions are, and the children read `config.toml`. 2: agree. 3: agree. 4 (fold, not parametrize, of :807): agree, with U3a-F8. 5: disagree in part (U3a-F3). 6, 7, 8: agree. |
| Open items 1 to 3 | 1: no change to the frozen plan; a kickoff note is enough. 2: agree, Task 12 owns `test_rebuild.py`. 3: agree; U4a has reviewed `make_corpus`, so the switch can go with U3a's fixes. 4: U3a-F6. |
| Runs | Four runs of the five files at `-n 4`: `63 passed` each (56.5 to 57.2 s). Beside 20 CPU-bound processes at `-n 4`: `63 passed`. At `-n 16` beside 40 CPU-bound processes: `63 passed in 39.32s`. Budget tool on each JUnit file: exit 0, `0 unmarked tests over the 2.0 s budget`. Scan tests on Python 3.12: `3 passed`. |

## Checked and sound

- `tests/support/lease_kit.py`: children registered before their first read, so `close` stops a
  child that never said `ready`; `close` resumes, releases kept tokens, stops trees, closes
  probes and stores; `lease_env` resets the process-wide verifier.
- Tick counters: `wait_beats` counts changes of the row's stamp with a bound of
  `count * HEARTBEAT_S + WAIT_S`; `never_takes` fails on `held` or a dead probe;
  `CountingMutex` counts only the heartbeat thread's timed tries; `WorkerSteps` is undone by
  `monkeypatch`.
- The STO-198 merge keeps the stale-row case (F6) and adds the margin and lapse steps from the
  row's stamps; the yield test's two counted beats fail F2 at once.
- The released_at fold asserts the row unchanged at every refused try (F24); the null
  `released_at` test fails F25 and F26.
- `timing.py`: whole-second keys, lapse three heartbeats, `IDLE_EXIT_S` marked `[CAL]`;
  `worker_overrides` refuses an unknown key.
- Ruff clean on the changed files; no personal path or address in the commit.

## Audit

The coordinator checked each finding's evidence: the reviewer's mutants and planted files.

| ID | Decision | How |
|---|---|---|
| U3a-F1 | Fix now, by sub-agent (FB-U3a) | The merged step-5 test watches long enough, counted in lock tries, to fail on a lease that gives up after six tries (STO-111) |
| U3a-F2 | Fix now (FB-U3a) | The hook is held for a span, counted in probe tries, that a free path waiting 1 s for the hooks cannot pass |
| U3a-F3 | Fix now (FB-U3a) | Upper bound on the busy-retry interval, failed by a retry at twice the heartbeat; the report's F9 claim corrected |
| U3a-F4 | Fix now (FB-U3a) | Dot directories skipped by their path relative to the repository root; a planted test under a dot-directory checkout |
| U3a-F5 | Fix now (FB-U3a) | The source-string form caught by the scan or converted; `PENDING` stays exact |
| U3a-F6 | Fix now (FB-U3a) | The two tests mostly made of fixed waits are marked `slow` or shortened; `test_hook_errors__STO_288` is measured at `-n 4` |
| U3a-F7 | Fix in part (FB-U3a) | The forms that are cheap to add are scanned, each with a planted file; the rest are listed in the scan's docstring as known gaps (`.claude/rules/testing.md`, guard scans) |
| U3a-F8 | Accepted | The STO-289 logging test still covers the scenario of the folded :807 test |
| U3a-F9 | Fix now (FB-U3a) | The kit's registry reads after a kill retry on `disk I/O error`, as the testing rules say for Windows |

## Re-review of FB-U3a

Commit f6c7177 (parent 74c65ef), fix report `docs/plans/reports/m1-i1-fb-u3a.md`. Mutants ran in
a scratch worktree at f6c7177 with its own `uv sync`, one substitution at a time, each restored
from `git show HEAD:<path>`; the worktree was removed afterwards. No project file was edited.

Result: every finding the audit sent to FB-U3a is fixed. One new finding, minor (U3aB-F1).

| ID | Fixed | Evidence |
|---|---|---|
| U3a-F1 | Yes | Mutant in `_take_lock_late`: count failed `try_acquire` per hold, `_mark_lost` at the sixth: `1 failed`, `assert (None, 0) == ('wk_…', 0)` at the row check. Margin: the same mutant at the seventh try also failed (2 of 2 runs); at the eighth it passed (`1 passed in 18.74s`), so the window holds seven tries, one beat beyond the sixth. |
| U3a-F2 | Yes | Mutant in `_free_lock`: hooks entered on a helper thread, `join(1.0)`, then the lock freed: both tests `FAILED`, `AssertionError: another process took worker.lock`. `never_takes` counts misses from its call (after the hook's entry), each miss followed by a 0.05 s sleep, so 40 misses span at least 2 s on any runner; a slower runner only lengthens the window. |
| U3a-F3 | Yes | Mutant `held.stop.wait(2 * self.heartbeat_s)` in `_become_holder`: `1 failed`, `assert (60267.77 - 60263.77) < ((2 * 1.5) * 1)`. Task 8's deviation 5 corrected in place (a record correcting an error). |
| U3a-F4 | Yes | `_test_files` judges dot directories by `p.relative_to(TESTS).parts`; the planted dot-directory checkout test passes; the whole-tree scan still sees 148 files. |
| U3a-F5 | Yes | Whole-tree scan at HEAD: offenders minus `PENDING` and `PENDING` minus offenders both empty; no `source` offence anywhere (`test_test_suites.py` converted). 351 multi-line strings in `tests/` parse as Python and are scanned as nested source; none gives a false offence. Scan time 0.37 s. |
| U3a-F6 | Yes | `slow` on `test_readers_need_no_lease…__MST_031`, both release-hook tests. Call times at `-n 4`, two runs: MST-031 1.70 and 1.71 s, `test_before_lock_release…` 3.38 and 3.49 s, `test_release_holds…` 2.64 and 2.66 s, `test_hook_errors__STO_288` 0.36 and 0.37 s (unmarked; Task 16's CI timings remain the check, report open item 2). |
| U3a-F7 | Yes | Planted `keyword_value`, `keyword_value_only`, `flag_idle`, `toml_data_table`, `toml_inline`, `source_in_string` reported; non-offences stay clean; the docstring lists the forms not seen. |
| U3a-F9 | Yes | `_connect` retries only an `OperationalError` whose message starts with `disk I/O error`, every 0.1 s until `DISK_IO_RETRY_S` (5 s `[CAL]`), then raises; at most one more 30 s busy wait past the budget, so it is bounded. Mutant "retry any error" (budget only): both cases of the kit test fail. The first statement (`PRAGMA schema_version`) starts a read, so it reaches the file where a Windows `disk I/O error` after a kill shows; whether that is enough on Windows stays open for the Windows CI run (report open item 1). |

### The report's deviations

| Deviation | Judgement |
|---|---|
| 1 (F5: scan form and conversion) | Agree. The scan form is the one that can be shown red; the conversion keeps `PENDING` exact. |
| 2 (F1: beats counted as lock tries) | Sound on all three systems. `_beat_until_stopped` calls `_take_lock_late` after every live beat; that skips the try only when the lease's `_mutex` is busy, `lock.held` is true in this process, or the hold is stopped or lost. During the watch none of the polled calls (`run_due_os_lock_hooks`, `os_lock_held`, `os_lock_checks_due`, `file_writes_allowed`, `lost`) takes `_mutex` (they use `_holds_lock` or read a set), no other hold of C's lease exists, and C does not hold the lock. The count is platform-independent: a Windows `LockFileEx` refusal returns false and an `OSError` from the try still counts as one try. A slow runner gives fewer beats per second, not beats without tries; a poll that misses a beat makes the watch longer, never shorter. |
| 3 (kit test named for STO-342) | Acceptable. The test protects the kit read used in the STO-342 scenario; STO-342 has other passing tests, and spec 16 has no requirement for the test kit itself. The coordinator may rename it. |
| 4 (F4 relative to `tests/`) | Agree: the walk covers only `tests/`, so it gives the same result as the repository root for every file read. |
| 5 (F2 window 40 tries) | Agree. Two heartbeats from the hook's entry exceed one heartbeat plus `RECHECK_AFTER_S`; the 1 s timed join fails. |

F3's upper bound is measured from the right event: the timestamps are the entries of
`requeue_orphaned`, the retried step itself, not process start or the acquire's return. Each gap
is `held.stop.wait(heartbeat_s)` plus 2 to 4 ms of work (mutant run: gaps 2.003 s and 2.004 s at
twice the interval). Expected total 2.0 s against a bound of 3.0 s: a false failure needs 1 s of
combined wake-up delay over two `Event.wait` returns, far beyond what a loaded 3-core runner
shows for a thread wake-up; the twice-interval mutant gives 4.0 s.

### U3aB-F1 (minor): a nested-source offence in a string with `\n` escapes names the wrong line

| Field | Content |
|---|---|
| ID | U3aB-F1 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-224 (1); FB-U3a, `test_python_source_in_a_string_is_reported_at_its_line__RDM_224` |
| Where | `tests/tools/test_timing_scan.py:229-231` (the nested scan offsets inner lines by the string's starting line) |
| Scenario | A one-line literal `SRC = "import x\nmake_registry(h, data__worker__lapse_s=3)\n"` on line 2: the offence is reported at line 3, a line that does not hold it. The offset is right only for a triple-quoted string whose line breaks are real. |
| Evidence | Probe with `_offences_in` on that text: `[(3, 'source', 'keyword: data__worker__lapse_s=3')]`. The file is still named, so `PENDING` and the tree test are unaffected; only the printed line misleads the task that converts the file. |
| Suggested fix | Offset only when the literal spans as many source lines as the string has breaks (`node.end_lineno - node.lineno`), else report the string's own line; or note it in the docstring. |

### Runs

| Command | Result |
|---|---|
| `timeout 600 uv run pytest -n 4 --junitxml=<f> -q <five lease files>`, 2 times | exit 0 each, `65 passed in 61.66s`, `65 passed in 59.55s` |
| `uv run python tools/test_budget.py <f>` on both | exit 0, `0 unmarked tests over the 2.0 s budget` |
| `timeout 300 uv run pytest -q tests/tools/test_timing_scan.py tests/tools/test_test_suites.py` | exit 0, `15 passed in 3.46s` |

## Audit of the re-review

| ID | Decision | Reason |
|---|---|---|
| U3aB-F1 | Accepted | The line number can be off for a one-line string with `\n` escapes, but the file named is right, so `PENDING` and every gate are unaffected |

The kit test keeps its STO-342 name: STO-342's scenario is the read it protects. U3a is closed after one fix round. The kit's disk I/O retry stays open in the kickoff until a Windows CI run.
