# M1 I1 Task 7: suites, parallel default, serial pass and the budget tool

Task 7 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` (RDM-222 to RDM-224, and the
RDM-102 skip guard). Implementer report.

## Handed over

| Item | How it was met | Test |
|---|---|---|
| Task 6: no test failed only in parallel, so step 4 adds none to `serial` | None added for that reason | `uv run pytest` passes 3 times in parallel (below) |
| Task 6: the pseudo-terminal tests of `tests/cli/test_approval.py` warn under xdist (`forkpty()` in a multi-threaded process) | The five `PtyChild` and `os.openpty` tests (7 items) are `serial`, so they run only in the in-process pass | `--serial` run lists them; `test_parallel_and_serial_runs_cover_every_test_once__RDM_223` |
| pytest-xdist 3.8.0 and execnet 2.1.2 already locked | No dependency change | |

## What was done

- `tests/conftest.py`: the suite table (`SUITE_TABLE`, choice 1); a test module in a directory
  the table does not name becomes a collection error naming it; `tests/_review_*` is never
  collected unless named on the command line (CH-014); `--suite` (repeatable) and `--serial`
  (choice 2: a `tryfirst` `pytest_cmdline_main` sets `numprocesses = 0` and `dist = "no"`);
  `pytest_xdist_auto_num_workers` returning `min(cores, 8)` and honouring
  `PYTEST_XDIST_AUTO_NUM_WORKERS` (choice 3); the RDM-102 skip guard (choice 7); the
  process-marker guard (step 4, error boundaries); `suite` and `markers` in
  `item.user_properties` (choice 8).
- `pyproject.toml`: `addopts` gains `-n auto --dist worksteal` (the `-m` expression kept);
  markers `process` and `serial`; `junit_duration_report = "call"`; the `slow` marker text
  names the 2 s budget.
- `tools/test_budget.py` (new): budget 2.0 s `[CAL]`, exit codes as in "Error boundaries".
- `tests/test_harness_platforms.py`: the nested run of `tests/cli` and
  `tests/api/conformance` is gone; `test_harness_runs_unskipped_on_this_system__RDM_102`
  keeps its name (the M0 plan's map row names it, and
  `test_m0_plan_map_rows_name_real_tests_with_their_id__RDM_203` checks that) and now runs the
  real configuration on a planted harness test: a skip fails naming the test, no skip passes.
  The old regex self-test `test_skip_detector_sees_a_skipped_test__RDM_102` is deleted with
  the detector it tested.
- Markers: `process` on 171 test functions and one class (`TestWorkerLeaseDefault` in
  `test_protocols.py`) in 24 files under `tests/storage` (184 items); `serial` on 8 functions
  (10 items): the 5 pseudo-terminal tests of `cli/test_approval.py`,
  `test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230` (`max_ms <= 100`),
  `test_vecfile.py::test_search_rebuild_request_never_waits_for_a_writer__STO_230__STO_055`
  (`took < 0.5`), `test_completion.py::test_trace_check_m0_empty__RDM_100` (whole tree), and
  `test_every_test_is_in_exactly_one_suite__RDM_222` (whole tree).
- Known risks fixed: `test_notice.py::test_epoch_change_runs_drop_callbacks__STO_153` compares
  a baseline set of threads, not a count; `test_paths.py::test_this_system_temp_is_known_local__STO_012`
  asserts relative to the probe's own result (a known local type passes silently; any other
  is refused or carries the notice).
- `.github/workflows/ci.yml`: `uv run pytest -m "not manual" --junitxml=junit.xml`, then
  `uv run pytest -m "not manual" --serial --junitxml=junit-serial.xml`; probes
  `uv run pytest -m probe -s -q -n 0`. `tests/tools/test_ci_workflow.py` pins the three
  commands and gains two mutants (the serial pass removed, the serial pass with `|| exit 0`).
- `docs/plans/reports/i1-parallel-baseline.md`: new section "After Task 7". `docs/changes.md`:
  CH-025.

## How the `process` set was found

Runtime, not only `grep`: one instrumented run of `tests/storage` at `-n 10` (a scratch
plugin outside the repository) recorded, per test, every `subprocess.Popen` audit event,
every thread start named `lease-heartbeat-*` and every call of the worker loop
(`worker._Runner.run`). 184 items in 177 functions did one of these; every instance of a
parametrized function did, so no function is mixed. The guard (below) now enforces the set on
every run: a missed test fails naming itself. The one storage test not run there,
`test_paths.py::test_real_macos_cloud_folders__STO_012` (`manual`), starts no process (read).

## Files

New: `tools/test_budget.py`, `tests/support/planted.py`, `tests/tools/test_test_suites.py`,
`tests/tools/test_test_budget.py`, this report. Changed: `pyproject.toml`, `tests/conftest.py`,
`tests/test_harness_platforms.py`, `tests/tools/test_ci_workflow.py`,
`.github/workflows/ci.yml`, `tests/storage/test_notice.py`, `tests/storage/test_paths.py`,
marker lines in 24 files under `tests/storage`, `tests/cli/test_approval.py`,
`tests/test_completion.py`, `docs/plans/reports/i1-parallel-baseline.md`, `docs/changes.md`.

## Requirements covered by passing tests

| ID | Tests |
|---|---|
| RDM-222 | `tools/test_test_suites.py`: `test_every_test_is_in_exactly_one_suite__RDM_222` (serial), `test_suite_option_selects_exactly_its_tests__RDM_222`, `test_unknown_directory_fails_collection__RDM_222`, `test_review_probe_directory_is_not_collected__RDM_222`, `test_process_helpers_need_the_process_marker__RDM_222` |
| RDM-223 | `test_parallel_and_serial_runs_cover_every_test_once__RDM_223`, `test_serial_runs_in_process__RDM_223`, `test_worker_count_is_capped__RDM_223` |
| RDM-224 (2) to (4) | `tools/test_test_budget.py`: `test_budget_flags_unmarked_slow_tests__RDM_224`, `test_budget_prints_suite_totals__RDM_224`, `test_budget_counts_the_call_phase__RDM_224` (`slow`); `test_junit_properties_carry_suite_and_markers__RDM_224`. (1) is Task 8's; (4)'s CI step is Task 14's |
| RDM-102 (guard) | `test_skip_guard_fails_on_each_kind_of_skip__RDM_102`; `test_harness_platforms.py::test_harness_runs_unskipped_on_this_system__RDM_102` |

`trace_check.py --milestone M0` and `--phase P1`: `untested: 0`. `--phase I1`: `untested: 1`,
RDM-225 (Task 14).

## Red run (step 1)

The 14 new or rewritten tests, before any change to `tests/conftest.py`, `pyproject.toml` or
`tools/` (`uv run pytest tests/tools/test_test_suites.py tests/tools/test_test_budget.py
tests/test_harness_platforms.py -n 8 -m "" --tb=line`): **14 failed**.

| Test | Failure | Kind |
|---|---|---|
| `test_review_probe_directory_is_not_collected__RDM_222` | `AssertionError`: the plain run passed the probe too | behaviour |
| `test_unknown_directory_fails_collection__RDM_222` | `AssertionError`: the run passed (`...`), no collection error | behaviour |
| `test_every_test_is_in_exactly_one_suite__RDM_222` | `AssertionError`: every row has an empty suite (`... | |`) | behaviour |
| `test_process_helpers_need_the_process_marker__RDM_222` | `AssertionError`: `......F.`, the unmarked child, heartbeat and thread tests passed | behaviour |
| `test_skip_guard_fails_on_each_kind_of_skip__RDM_102` | `AssertionError`: the `-n 2` run exited 0 with every planted skip | behaviour |
| `test_harness_runs_unskipped_on_this_system__RDM_102` | `AssertionError`: `.s`, exit 0 with a skipped harness test | behaviour |
| `test_junit_properties_carry_suite_and_markers__RDM_224` | `KeyError: 'suite'`: no properties in the JUnit file | behaviour |
| `test_suite_option_selects_exactly_its_tests__RDM_222` | usage error: `--suite` unknown | option missing |
| `test_parallel_and_serial_runs_cover_every_test_once__RDM_223` | usage error: `--serial` unknown | option missing |
| `test_serial_runs_in_process__RDM_223` | usage error: `--serial` unknown | option missing |
| `test_worker_count_is_capped__RDM_223` | `AttributeError`: no `pytest_xdist_auto_num_workers` | API missing |
| three `test_test_budget.py` tests | `can't open file 'tools/test_budget.py'` | tool missing |

The four rows marked "option, API or tool missing" are signature reds; their behaviour red is
shown by the mutants below (each fails on the implemented code with one guard removed).

`test_notice` and `test_paths` (existing code): the changed tests fail on a planted fault
(mutants 19 and 20 below); the old `test_paths` assertion was environment-dependent, not
wrong on this machine, so no old-code red applies.

## Guards, tests and mutants

Every mutant was applied to a copy in a scratch worktree (`git worktree add --detach`), the
named test run alone at `-n 0`, then the copy restored. All 21 killed.

| # | Guard or branch (failure it covers) | Test | Mutant | Result |
|---|---|---|---|---|
| 0 | Unlisted directory fails collection | `test_unknown_directory_fails_collection__RDM_222` | `pytest_pycollect_makemodule` always returns None | failed |
| 1 | Probe directory not collected by a plain run | `test_review_probe_directory_is_not_collected__RDM_222` | ignore hook never ignores | failed |
| 2 | `--suite` selects | `test_suite_option_selects_exactly_its_tests__RDM_222` | suite filter `True` | failed |
| 3 | Plain run leaves `serial` out | `test_parallel_and_serial_runs_cover_every_test_once__RDM_223` | plain run keeps serial tests | failed (overlap) |
| 4 | `--serial` in process | `test_serial_runs_in_process__RDM_223` | `pytest_cmdline_main` does nothing | failed (runs on a worker) |
| 5 | Worker cap 8 | `test_worker_count_is_capped__RDM_223` | `return _cores()` | failed (16) |
| 6 | Storage split by `process` | `test_junit_properties_carry_suite_and_markers__RDM_224` | storage always `storage-core` | failed |
| 7 | Skip guard: test reports | `test_skip_guard_fails_on_each_kind_of_skip__RDM_102` | `pytest_runtest_logreport` records nothing | failed |
| 8 | Skip guard: collection skips | same | `pytest_collectreport` records nothing | failed |
| 9 | Skip guard: failing exit status | `test_harness_runs_unskipped_on_this_system__RDM_102` | exit status not set | failed |
| 10 | Process guard: a process | `test_process_helpers_need_the_process_marker__RDM_222` | audit hook does not raise | failed |
| 11 | Process guard: a heartbeat | same | heartbeat start allowed | failed |
| 12 | Process guard: the worker loop | same | `_Runner.run` not patched | failed |
| 13 | Process guard: a raise swallowed in a thread | same | report not turned to failed | failed |
| 14 | Budget: `slow` exempts | `test_budget_flags_unmarked_slow_tests__RDM_224` | `slow` ignored | failed |
| 15 | Budget: limit on the first file only | same | wall time of every file | failed |
| 16 | Budget: unreadable is exit 2 | same | exit 1 | failed |
| 17 | Budget: ten slowest per suite | `test_budget_prints_suite_totals__RDM_224` | no cut | failed |
| 18 | Call-phase times | `test_budget_counts_the_call_phase__RDM_224` | `junit_duration_report` removed | failed |
| 19 | No polling thread (STO-153) | `test_notice.py::test_epoch_change_runs_drop_callbacks__STO_153` | `EpochWatch()` starts a daemon thread | failed |
| 20 | Temp probe relative to its result (STO-012) | `test_paths.py::test_this_system_temp_is_known_local__STO_012` | `check_path` adds the notice for every type | failed |

A first version of the probe hook also checked whether the probe was named on the command
line; a mutant removing that check survived, because pytest never asks
`pytest_ignore_collect` about a named path or its parents. The dead branch was removed; the
named-path behaviour is pytest's own and the test checks it (naming the directory and the
file each run the probe).

## Error boundaries (classes)

| Boundary | Condition | Result | Test |
|---|---|---|---|
| `tools/test_budget.py` | Unmarked test over 2.0 s, or first file's wall time over `--total-limit` | exit 1, each named (`OVER BUDGET ...`, `WALL TIME ... over the limit`) | `test_budget_flags_unmarked_slow_tests__RDM_224` |
| | A file missing, not XML, or not JUnit | exit 2 (`UNREADABLE <path>: <reason>`) | same |
| | Within budget | exit 0, totals printed | same, `test_budget_prints_suite_totals__RDM_224` |
| Collection hook | Unlisted directory | collection error naming the file (exit non-zero, in-process and `-n 2`) | `test_unknown_directory_fails_collection__RDM_222` |
| Report hook | A skip under the RDM-102 paths | exit 1, each test named in a summary section | `test_skip_guard_fails_on_each_kind_of_skip__RDM_102` |
| Process guard | Unmarked storage test starts a process, heartbeat or loop | the call raises `ProcessMarkerMissing` naming the test; if a thread swallows it, the test's report is failed | `test_process_helpers_need_the_process_marker__RDM_222` |

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest` (3.13), three times | exit 0; 1,943 passed; 107.0, 109.6, 108.4 s |
| `uv run pytest --serial` (3.13), three times | exit 0; 10 passed; 5.8, 5.1, 5.1 s |
| `uv run --isolated --python 3.12 pytest` | exit 0; 1,943 passed; 120.9 s |
| `uv run --isolated --python 3.12 pytest --serial` | exit 0; 10 passed; 7.6 s |
| `uv run pytest` after the last edit (the `slow` marker, docs) | exit 0; 1,943 passed; 107.4 s |
| `uv run pytest tests/docs tests/tools tests/test_harness_platforms.py tests/test_project.py` | exit 0; 479 passed (`test_publishable.py` included) |
| `uv run python tools/test_budget.py <par.xml> <serial.xml> --total-limit 300` | exit 1; 52 over budget (51 after the `slow` marker); wall 108.2 s within 300 s |
| `uv run python tools/trace_check.py --milestone M0`; `--phase P1` | `untested: 0` each |
| `uv run python tools/trace_check.py --milestone M1 --phase I1 --phase-map ...` | `untested: 1` (RDM-225, Task 14) |
| `uv run python tools/spec_check.py` | exit 0 |
| `uv run ruff check`; `uv run ruff format --check` | all passed |

Times, suite totals and the over-budget list are in `docs/plans/reports/i1-parallel-baseline.md`,
"After Task 7". The over-budget list (51 tests: 49 `storage-process`, 2 `storage-core`) is
Tasks 8 to 12's input.

## Deviations and assumptions

1. **The process guard sits at the launch points, not in each helper.** Error boundaries:
   "Process helpers | A storage test starts a process or worker loop without the `process`
   marker | The helper raises, naming the test". Most storage tests start the heartbeat and
   the worker loop by calling production code directly, so no test helper sees them. An
   autouse fixture in `tests/conftest.py`, active only for unmarked tests under
   `tests/storage`, makes a process launch (audit events `subprocess.Popen`, `os.system`,
   `os.posix_spawn`, `os.spawn`, `os.fork`, `os.forkpty`, `os.exec`, `os.startfile`), a thread
   start named `lease-heartbeat-*` and `retrellysrag.storage.worker._Runner.run` raise, naming
   the test. `threading.Thread.start` and `_Runner.run` are patched with `monkeypatch` for that
   test only; production code is unchanged. It relies on two private names: the heartbeat
   thread's name prefix (`lease.py`) and `_Runner.run` (`worker.py`); a rename there makes the
   planted-file test fail. Not covered: a session- or module-scoped fixture that starts a
   process (none exists in `tests/storage`).
2. **Cross-platform risk of the process guard.** The set was measured on macOS. A library call
   that starts a process only on Windows or Linux inside a `storage-core` test would fail
   there with the guard's message; none is known (`src/` uses no `platform`,
   `find_library` or `subprocess`). CI at C2 is the check.
3. **The root `tests` directory is in `docs`.** The table is by directory (choice 1); the four
   root files are completion, scope, project and harness checks. `test_harness_platforms.py`
   now runs planted projects like the tools tests; spec 16 puts "the test harness" in
   `interfaces`, which I read as `tests/support` and `tests/api/conformance`.
4. **`tests/model` is in `pipeline`** (spec: "pipeline (ingestion, tiers, models, platform)").
5. **The table matches the exact directory**: `tests/storage/sub/` fails until named, as
   "a new test directory is added to it in the same change as its first test" requires.
6. **The skip guard also counts an xfail** under the harness paths (`report.skipped` is true
   for it); none exists there. Choice 7 says "every skipped report".
7. **New helper module `tests/support/planted.py`**, not in the plan's file list: the planted
   project and nested-run helper shared by three test files. It strips the outer worker's
   `PYTEST_XDIST_*` variables, without which a nested `--serial` test inside an xdist worker
   would see the outer worker's identity.
8. **Extra test** `test_process_helpers_need_the_process_marker__RDM_222`, the planted-file
   test step 4 asks for. The skip-guard test also plants a module-level `importorskip` and a
   `skipif`, kinds choice 7 names.
9. **`test_budget_counts_the_call_phase__RDM_224` is marked `slow`**: its planted tests sleep
   2.2 s on purpose and it took 13.3 s under the full parallel run's load.
10. **The worker-count hook returns the variable's value itself** when it is a positive
    integer (xdist's own default does the same); otherwise the cap. Cores are
    `psutil.cpu_count(logical=False)`, as xdist's `auto` counts them.
11. **Whole-tree tests**: only pytest collections or runs of the real tree are `serial`
    (completion, the suite partition). AST parses of the tree (trace-check fixtures, the
    roadmap map checks) stay parallel; they do not collect or run tests.
12. The CH row is dated 2026-12-07, after CH-022 to CH-024.

## Not done

Nothing in Task 7 is left open. Task 14 adds the budget step to CI and RDM-225's test;
Tasks 8 to 13 bring the over-budget list to zero.
