# M1 I1 FB-U3a: fixes for review U3a (the timings, the timing scan and the lease files)

Fix batch for `docs/plans/reviews/m1-i1-u3a-timings-lease.md` (review of Task 8, commit 4d819b4;
Task 8's report `docs/plans/reports/m1-i1-task-08.md`; plan
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Task 8, choices 4 and 5). U3a-F8 needed no
change (audit: accepted).

Mutants ran in a scratch worktree at HEAD (`git worktree add --detach`, its own `uv sync`), one
counted, exact substitution of `src/retrellysrag/storage/lease.py` or of a test-kit file at a
time, each restored from `git show HEAD:<path>` after its run; the worktree was removed with
`git worktree remove --force`. "Old test" means the file at HEAD; "new test" means this batch's
file copied into the worktree.

## Items handed over, and how each was met

| Finding | Change | Test that shows it | Mutant: old test, new test |
|---|---|---|---|
| U3a-F1 (must-fix) | The first loop of the merged step-5 test watches C, a holder without the lock, for `LOCKLESS_BEATS = 2 * timing.LAPSE_FACTOR + 1` (7) of its own heartbeats while the stalled A holds `worker.lock`, each beat one failed lock try; at every poll it asserts C keeps the row and the lease, no hook runs, nothing is allowed. Counted in beats, not seconds | `test_lease_os_lock_retry.py::test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343` | Bounded retry (`_take_lock_late` counts failed `try_acquire` per hold and calls `_mark_lost` at the sixth): old `1 passed in 14.74s`; new `1 failed`, `AssertionError: assert (None, 0) == ('wk_…', 0)` at the row check |
| U3a-F2 | `HOOK_HOLD_TRIES = round(2 * timing.HEARTBEAT_S / PROBE_POLL_S)` (40) failed probe tries, counted from the hook's entry (the event), while the hook blocks: at least 2 s, more than one heartbeat plus the verifier's 0.5 s re-check. Both release-hook tests use it and are marked `slow` (with U3a-F6) | `test_before_lock_release_holds_the_lock_until_the_hook_exits__STO_343`, `test_release_holds_the_lock_until_the_hook_exits__STO_343` | Timed join (`_free_lock` enters each hook on a helper thread, `join(1.0)`, then frees the lock), `-k "before_lock_release_holds or release_holds_the_lock"`: old `2 passed in 2.34s`; new `2 failed in 2.78s`, both `AssertionError: another process took worker.lock` |
| U3a-F3 | Upper bound on the step-6 busy retry, measured between the tries themselves: `calls[2] - calls[0] < 2 * 1.5 * timing.HEARTBEAT_S` (two gaps, under 1.5 heartbeats each on average `[CAL]`); the lower bound is kept. Task 8's report, deviation 5, corrected in place ("corrected after review U3a-F3") | `test_lease.py::test_step_6_busy_is_retried_at_each_heartbeat__STO_190` | Retry at twice the interval (`held.stop.wait(2 * self.heartbeat_s)` in `_become_holder`): old `1 passed in 4.57s`; new `1 failed`, `assert (59126.81 - 59122.80) < ((2 * 1.5) * 1)`. F9 (0.01 s) still fails the lower bound |
| U3a-F4 | `_test_files` skips a dot directory by the file's path relative to `tests/` (the only tree it walks), not by the absolute path | `test_timing_scan.py::test_checkout_under_a_dot_directory_is_scanned__RDM_224`: `REPO` and `TESTS` pointed at `<tmp>/.claude/worktrees/x`, an offender planted in `tests/storage/` (reported) and one in `tests/.cache/` (skipped) | Red before the change: `assert [] == [('tests/storage/test_planted_offender.py', 'keyword')]`. Mutants after: the absolute-path filter and no dot skip at all each fail the test |
| U3a-F5 | Both: the scan now reads Python source held in a string (a string with a line break that parses after `textwrap.dedent`) for every form, reported as form `source` at the line of the file; and the source string `PROCESS_GUARD_REAL` of `tests/tools/test_test_suites.py` uses `**timing.worker_overrides()`, so `PENDING` is unchanged and still exactly the offender set | `test_python_source_in_a_string_is_reported_at_its_line__RDM_224`; `PLANTED["source_in_string"]`; `test_timings_come_from_the_fixture__RDM_224` | Red before: planted form not reported (`[]`). After the scan change and before the conversion, the tree test failed naming exactly `tests/tools/test_test_suites.py:605`, `:606`, `:607` (`source: keyword: data__worker__heartbeat_s=1`, `…lapse_s=3`, `…election_poll_s=1`); after the conversion `PENDING - offenders` and `offenders - PENDING` are both empty. Mutants: no nested parse fails two tests; no line offset fails the line test |
| U3a-F6 | `test_readers_need_no_lease_writes_use_wal__MST_031` and `test_before_lock_release_holds…__STO_343` marked `slow` (and `test_release_holds…`, now 2.6 s with the U3a-F2 window). `test_hook_errors__STO_288` measured, not marked | JUnit call times below | `test_hook_errors__STO_288`: 0.34 to 0.38 s at `-n 4` (5 runs), 0.39 to 0.43 s at `-n 8` (2 runs), 0.33 s alone in a fresh process (3 runs), under 1.6 s, so not marked. Task 8's 1.94 s is not reproduced here (open item 2) |
| U3a-F7 | The scan sees, each with a planted file: a call with keyword `value=<number>` and the key as `key=` or first positional (form `keyword`); `"--idle-exit=<n>"` (form `flag`); TOML `worker.<key> = n` under `[data]` and the inline table `worker = { <key> = n }` (form `toml`). The docstring's form table lists them, and its "known forms it does not see" lists the rest of the review's list | `test_timing_scan_finds_each_planted_form__RDM_224` (`keyword_value`, `keyword_value_only`, `flag_idle`, `toml_data_table`, `toml_inline`; non-offences `keyword_named_value`, `flag_never`, `source_named_values`) | Red before: each of the six new planted forms reported `[]` (a per-form run of the scan at HEAD's logic). Mutants after, one branch removed each: write-call, flag, inline-TOML and `worker.` prefix each fail the planted-form test |
| U3a-F9 | `lease_kit._connect` opens the database and runs a first statement (`PRAGMA schema_version`); a `sqlite3.OperationalError` whose message starts with `disk I/O error` is retried every 0.1 s for `DISK_IO_RETRY_S` (5 s `[CAL]`); any other error, and that one past the budget, goes to the test. Every kit read (`row`, `row_or_none`, `sql`, `corpus_rows`, `digest`) goes through it | `test_lease_os_lock_retry.py::test_kit_registry_read_retries_a_disk_io_error_after_a_kill__STO_342[open]` and `[statement]`: one injected `disk I/O error` at the open, or at the first statement, is retried (two opens, the read succeeds); `unable to open database file` is raised at once (one open); a persistent `disk I/O error` is raised after a budget patched to 0.3 s | Red before: both cases `sqlite3.OperationalError: disk I/O error`. Mutants after: retry any error, `DID NOT RAISE` (2 failed); no budget, `Timeout (>60.0s)` (2 failed; the test carries `timeout(60)` for this); no first statement, `[statement]` fails |

## Files

| File | Change |
|---|---|
| `tests/storage/test_lease_os_lock_retry.py` | U3a-F1 (`LOCKLESS_BEATS`), U3a-F2 (`HOOK_HOLD_TRIES`, two `slow` markers), U3a-F9 (the kit test and its stand-in `_IoErrors`) |
| `tests/storage/test_lease.py` | U3a-F3 upper bound; U3a-F6 `slow` on the MST-031 test |
| `tests/support/lease_kit.py` | U3a-F9: `_connect` retry, `DISK_IO_RETRY_S`; `sqlite3` imported at module level, `_connect` typed |
| `tests/tools/test_timing_scan.py` | U3a-F4 file walk; U3a-F5 nested source; U3a-F7 forms and docstring; three new tests, eight new planted entries |
| `tests/tools/test_test_suites.py` | U3a-F5: `PROCESS_GUARD_REAL` takes its timings from `timing.worker_overrides()` |
| `docs/plans/reports/m1-i1-task-08.md` | U3a-F3: deviation 5 corrected in place |
| `docs/plans/reports/m1-i1-fb-u3a.md` | This report |

`tests/support/timing.py`, `test_lease_start_checks.py`, `test_lease_released_at.py` and
`test_lease_lost_mutex.py` needed no change.

## Requirements covered by passing tests

RDM-224 (1) (the scan: three new tests, eight new planted entries), STO-111 and STO-343 (the
step-5 lockless watch, the release-hook window), STO-190 step 6 (the retry interval, both sides),
MST-031 (unchanged, now `slow`), STO-342 (the kit test; see deviation 3).

## Guards and branches this batch adds

| Guard or branch | Test | Mutant it fails on |
|---|---|---|
| Lockless holder watched over 7 beats | step-5 test | bounded retry (gives up at the sixth failed try) |
| Hook held through 40 probe tries from its entry | both release-hook tests | timed join, 1 s |
| Step-6 retry under 3 heartbeats over two gaps | step-6 busy test | retry at twice the interval |
| Dot directories judged relative to `tests/` | dot-directory checkout test | absolute-path filter; no skip at all |
| Nested Python source scanned, line offset | source tests, tree test | no nested parse; no line offset |
| `key=`/`value=` write call | planted `keyword_value`, `keyword_value_only` | write-call branch removed |
| `--idle-exit=<n>` | planted `flag_idle` | flag branch removed |
| TOML `worker.` prefix and inline table | planted `toml_data_table`, `toml_inline` | each regex alternative removed |
| Kit retry of `disk I/O error` only, with a budget, at open and first statement | kit test, both cases | retry any error; no budget; no first statement |

## Runs

One Mac (Apple silicon, Python 3.13 unless stated), `-p no:cacheprovider`, JUnit output each.
The five files are `tests/storage/test_lease.py`, `test_lease_os_lock_retry.py`,
`test_lease_start_checks.py`, `test_lease_released_at.py`, `test_lease_lost_mutex.py`.

| Command | Result |
|---|---|
| `timeout 600 uv run pytest -n 4 --junitxml=<f> -q <five files>`, 5 times | exit 0 each, `65 passed` in 59.83 s to 61.94 s |
| `timeout 600 uv run pytest -n 8 --junitxml=<f> -q <five files>`, 2 times | exit 0 each, `65 passed` in 36.58 s and 37.87 s |
| `uv run python tools/test_budget.py <f>` on each of the 7 files | exit 0 each, `0 unmarked tests over the 2.0 s budget` |
| `uv run ruff check <changed files>`, `uv run ruff format <changed files>` | exit 0, `All checks passed!`; `9 files left unchanged` |
| `timeout 120 uv run pytest tests/tools/test_timing_scan.py tests/tools/test_test_suites.py` | exit 0, `15 passed` |

The count is 65: Task 8's 63 and the two cases of the kit test. Call times (min to max over the
seven runs): the step-5 test 18.19 to 18.30 s (was 14.4 s; `slow`), `test_before_lock_release…`
3.36 to 3.58 s, `test_release_holds…` 2.62 to 2.72 s, `test_readers_need_no_lease…` 1.69 to
1.73 s, the step-6 test 2.06 to 2.11 s, the kit test 0.41 to 0.42 s per case.

Whole-tree checks before the commit (HEAD `74c65ef` plus this batch's files):

| Command | Result |
|---|---|
| `uv run ruff check` | exit 0, `All checks passed!` |
| `uv run ruff format --check` | exit 0, `271 files already formatted` |
| `timeout 1500 uv run pytest` | exit 0, `2038 passed in 102.11s` |
| `timeout 1500 uv run pytest --serial` | exit 0, `11 passed, 2041 deselected in 5.65s` |
| `timeout 1500 uv run --isolated --python 3.12 pytest` | exit 0, `2038 passed in 101.81s` |

## Deviations and assumptions

1. **U3a-F5: both options, not one.** The dispatch says "either the scan catches that form, or
   that file's strings are converted. Choose the simpler". The scan form is the one a test can
   show red first (a planted file passes the old scan), and once the scan sees it the converted
   file keeps `PENDING` exact without handing Task 13 a new file; conversion was three lines.
2. **U3a-F1 counts beats as tries.** `_beat_until_stopped` calls `_take_lock_late` after each
   live beat, so each change of the row's `heartbeat_at` is one lock try, except a beat whose
   try finds the lease's mutex busy (an acquire or release of another thread; none runs during
   the watch). The audit's "counted in lock tries" is met through that one-to-one count.
3. **The kit test's requirement ID.** The test checks the test kit, not the product; it is
   named for STO-342 because the read it protects is `late_take`, the step of the STO-342
   scenario right after the kill. STO-342 already had passing tests; the product's own retry
   (STO-341) is not claimed. The coordinator may prefer another ID.
4. **U3a-F4: relative to `tests/`, not the repository root.** The audit row says "relative to
   the repository root"; the scan walks only `tests/`, so the two give the same result for every
   file it reads, and `tests/` keeps a checkout's own path out of the judgement in one step.
5. **U3a-F2's window is 40 tries, not 30.** Two heartbeats (the reviewer's example) rather than
   one heartbeat plus `RECHECK_AFTER_S`: a free path with a bound of up to about 2 s fails; a
   bound beyond the window would pass, as for any finite negative check.
6. **The release path test is `slow` too.** It is 2.6 s with the U3a-F2 window, over the 2 s
   budget; keeping it inside the budget would need a window shorter than the 1 s mutant's.

## CH rows

None: no plan, spec or kickoff text changed (Task 8's report is a record, corrected in place).

## Open items

1. **The Windows disk I/O retry is unverified on Windows.** The kit test injects the error; a
   Windows CI run of the lease files is still the check that the retry is enough there (review
   U3a-F9 "settled by a Windows CI run").
2. **`test_hook_errors__STO_288` timing.** 0.33 to 0.43 s in every run here, against Task 8's
   1.94 s at `-n 8` and the review's 1.61 s at `-n 16` under load. Not marked `slow`; Task 16's
   CI timings (before C3) are the check on the Linux runner, as review U3a-F6 suggested.
