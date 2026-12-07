# M1 I1 fix batch FB-U2: findings U2-F1 to U2-F11

Fix batch for review unit U2 (Tasks 6 and 7) of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`.
Findings and audit: `docs/plans/reviews/m1-i1-u2-suites-parallel.md`. Every finding was "fix
now". Implementer report.

## Per finding

Red runs were taken on the code before the fix: the new tests in the shared tree before any
fix was made (the tree matched HEAD then), and in a scratch worktree at HEAD where a fault had
to be planted (`git worktree add --detach`, removed afterwards). Mutants ran in the same
scratch worktree, with the fixed files copied in and one change applied.

| Finding | What changed | Red run (before the fix) | Test that guards it now |
|---|---|---|---|
| U2-F1 | `tests/suite_options.py` (new) registers `--suite`, `--serial` and `--run-manual`; `addopts` loads it with `-p tests.suite_options`, and `pythonpath = ["."]` makes it importable before the first parse (pytest 9.2 applies `pythonpath` before it imports `-p` plugins). `tests/conftest.py` keeps the suite table, the `--serial` hook and the worker hook. `plant()` copies every top-level non-test module of `tests/` and creates `docs/README.md` | `test_suite_option_selects_exactly_its_tests__RDM_222`: `assert 4 == 0` with `ERROR: usage: python -m pytest [options] ...` (the planted project now has `docs/`) | Same test: each suite with `--suite <name>`, plus `--suite config --suite docs` and `--suite docs`, from a root holding `docs/`. Real tree: `uv run pytest --suite docs` exit 0, 482 passed |
| U2-F2 | `pytest_collection_modifyitems` records when the suite or serial selection removed every collected test; `pytest_sessionfinish` turns `NO_TESTS_COLLECTED` into `OK` then, unless the skip guard recorded a skip | `test_a_pass_with_nothing_selected_passes__RDM_223` (new): `assert 5 == 0` for `--suite config --serial` | Same test; it also checks that a project collecting nothing still exits 5 and that a harness skip still fails a pass with nothing selected |
| U2-F3 | The guard knows the heartbeat by the thread's target, `WorkerLease._heartbeat_loop` (read from `Thread._target`), and still by the name prefix. The fixture reads `lease.WorkerLease._heartbeat_loop`, so renaming the method errors every unmarked storage test | Scratch worktree at HEAD with the thread renamed `heartbeat-{corpus_uid}`: `test_process_helpers_need_the_process_marker__RDM_222` failed, `PASSED tests/storage/test_pg_real.py::test_real_lease_unmarked` | Same test, new planted module `tests/storage/test_pg_real.py`: an unmarked test acquires and releases a real `WorkerLease` (through the copied `tests/support/store_fixtures.make_registry`) and must fail with "starts a lease heartbeat"; the marked twin must pass; the literal-name case stays |
| U2-F4 | `multiprocessing.process.BaseProcess.start` is patched in the guard (every start method, every system, `ProcessPoolExecutor` included); `_winapi.CreateProcess` added to the audit events | Same planted module on the code before the fix: `PASSED ...::test_mp_unmarked[spawn]`, `[forkserver]`, `test_pool_unmarked`; only `[fork]` failed (`os.fork`) | Same test: one unmarked case per `multiprocessing.get_all_start_methods()` (spawn only on Windows; spawn, fork, forkserver on POSIX) and a spawn `ProcessPoolExecutor`, each failing with "starts a process" |
| U2-F5 | The skip recording moved from module-level conftest hooks to a `_SkipRecorder` plugin object registered in `pytest_configure`; plugin objects are not filtered by path | `test_skip_guard_fails_on_each_kind_of_skip__RDM_102`: `-n 0` exit 0, `SKIPPED [1] tests/support/conftest.py:3: planted conftest skip`, no guard section | Same test, new second project: a `conftest.py` that skips at import under each harness path (`pytest.skip(..., allow_module_level=True)` in two, `importorskip` in `tests/api/conformance`); `-n 0`, `-n 2` and `--serial` each exit 1 naming the three directories |
| U2-F6 | `_logical_cores()` uses `psutil.cpu_count(logical=True)`; the cap stays 8. CI "Runner size" prints `physical_cores` beside `cpus` | `test_worker_count_is_capped__RDM_223`: `AssertionError: 2` (2 logical, 1 physical gave 1); CI tests: `assert ["job test ru...-s -q -n 0']"] == []` | `test_worker_count_is_capped__RDM_223`: faked logical counts 2, 4, 8, 16 with half as many physical give 2, 4, 8, 8; a nested `-n auto` run with 4 logical and 2 physical cores starts "4 workers". `tests/tools/test_ci_workflow.py` pins the new step. The C2 CI log still has to confirm the runners' counts |
| U2-F7 | `assert name is not None` in the STO-012 temp probe | Scratch worktree, fault `fs_type` always None: the old probe passed (`1 passed`); the new one failed (`fs_type found no file system for this system's temp directory`) | `tests/storage/test_paths.py::test_this_system_temp_is_known_local__STO_012` (`probe`, runs in CI's probe step) |
| U2-F8 | `tools/trace_check.py`: `pytest_files` drops paths under a `_review_*` directory and, when `tests/conftest.py` holds `SUITE_TABLE` (read with `ast`, not imported), files in a directory the table does not name. New helper `suite_directories` | `test_trace_check_ignores_files_pytest_does_not_collect__RDM_100` (new): `assert {'MST-001', ...'MST-005', 'MST-006'} == {'MST-001', 'MST-002'}` | Same test: probes at two depths, an unlisted directory and an unlisted nested directory; without a table only the probes drop out |
| U2-F9 | `tests/test_harness_platforms.py` moved to `tests/support/` (suite `interfaces`). The M0 plan's RDM-102 map row now names `support/test_harness_platforms.py` (that map is kept current, its header says so) | `test_every_test_is_in_exactly_one_suite__RDM_222` (`--serial`): `['tests/test_harness_platforms.py::test_harness_runs_unskipped_on_this_system__RDM_102 \| docs \|']`, `assert ['docs'] == ['interfaces']` | Same test: the RDM-102 harness test's suite is `interfaces` |
| U2-F10 | The worker hook returns the variable's value for any integer, `0` included (xdist then runs in process); `-n logical` returns every logical core, uncapped | `test_worker_count_is_capped__RDM_223` failed at its first assertion before reaching these (the F6 red above); mutants below show these branches red | `test_worker_count_is_capped__RDM_223`: the unit calls for `logical` and the variable `3` and `0`; nested runs: `-n logical` with 9 logical cores starts "9 workers", the variable `3` gives "3 workers", `0` runs in process (`worker_id == "master"`) |
| U2-F11 | `tests/config/test_resolver.py::test_warm_resolution_one_stat__CFG_353` marked `serial` | No new test. Before: `uv run pytest tests/config --serial --collect-only` at HEAD collected nothing (`232 deselected`, exit 5) | After: `uv run pytest --suite config --serial` runs 1 test, exit 0; the partition test still holds (the parallel run 1,944 plus the serial run 11) |

`test_worker_count_is_capped__RDM_223` is now marked `slow`: it starts 8, 4, 9 and 3 workers in
nested runs (1.8 s at `-n 4` here, more under the full run's load).

## Guards, tests and mutants

| # | Guard or branch | Test | Mutant | Result |
|---|---|---|---|---|
| 1 | Nothing selected passes | `test_a_pass_with_nothing_selected_passes__RDM_223` | the `OK` assignment removed | failed (`assert 5 == 0`) |
| 2 | The skip guard wins over "nothing selected" | same | skip branch skipped when nothing was selected | failed (line 269, exit 0) |
| 3 | Heartbeat by target | `test_process_helpers_need_the_process_marker__RDM_222` | thread renamed in `lease.py` and the target check removed | failed (`8 failed, 6 passed` inside, 9 expected) |
| 3a | Heartbeat by target (the fix holds) | same | thread renamed in `lease.py` only | passed: the target check alone catches it |
| 4 | The guard follows the heartbeat method | same | `_heartbeat_loop` renamed in `lease.py` | failed (every unmarked storage test errors) |
| 5 | `multiprocessing` starts | same | `BaseProcess.start` patch removed | failed (spawn, forkserver and pool pass) |
| 6 | Conftest skips in process | `test_skip_guard_fails_on_each_kind_of_skip__RDM_102` | recorder not registered | failed (exit 0) |
| 7 | Logical cores | `test_worker_count_is_capped__RDM_223` | `logical=False` | failed (`AssertionError: 2`) |
| 8 | `-n logical` uncapped | same | `logical` capped at 8 | failed (`AssertionError: 16`) |
| 9 | Variable `0` honoured | same | `isdigit() and int(chosen) > 0` (the old code) | failed (`assert 8 == 0`) |
| 10 | Trace check drops probes | `test_trace_check_ignores_files_pytest_does_not_collect__RDM_100` | probe filter removed | failed (the no-table half) |
| 11 | Trace check drops unlisted directories | same | table filter removed | failed |
| 12 | Harness test in `interfaces` | `test_every_test_is_in_exactly_one_suite__RDM_222` | `tests/support` mapped to `docs` | failed |

U2-F1's and U2-F5's behaviour reds are the runs on the code before the fix (table above).
`_winapi.CreateProcess` cannot be exercised on macOS; on Windows the `BaseProcess.start`
patch fires first for `multiprocessing`, and `subprocess` raises `subprocess.Popen` as well,
so the event is a second line for a direct `_winapi.CreateProcess` call. Windows coverage of
the planted `spawn` case comes from the CI matrix.

## Other callers of the changed code

| Changed code | Other callers or paths | Covered by |
|---|---|---|
| Options moved to `tests/suite_options.py` | Every run reads `--run-manual`, `--suite`, `--serial`; xdist workers load `addopts` too | full `uv run pytest` and `--serial` runs (below); `test_serial_runs_in_process__RDM_223`; `test_parallel_and_serial_runs_cover_every_test_once__RDM_223` |
| `pythonpath = ["."]` | Puts the rootdir first on `sys.path`, which the rootdir conftest's `prepend` import already did for every test | full runs on 3.12 and 3.13; a run from `tests/` as working directory (`--suite config`, 231 collected) |
| `pytest_files` in `tools/trace_check.py` | `named_ids`, `skipped_only_ids` (trace check), `tests/docs/test_roadmap_rules.py` (map rows) | `tests/tools/test_trace_check.py`, `tests/docs` (482 passed in the docs suite); real tree: 89 files before and after |
| `plant()` | Every planted-project test (`test_test_suites.py`, `test_test_budget.py`, `test_harness_platforms.py`) | those files pass |
| Process guard | Every unmarked storage test | full runs pass, so no unmarked storage test starts `multiprocessing` or a heartbeat |

No fix moves the failure elsewhere, with one limit, recorded under deviations: a parallel
(`-n`) pass with nothing selected still exits 5.

## Files

New: `tests/suite_options.py`, this report. Moved: `tests/test_harness_platforms.py` to
`tests/support/test_harness_platforms.py`. Changed: `pyproject.toml`, `tests/conftest.py`,
`tests/support/planted.py`, `tests/tools/test_test_suites.py`, `tools/trace_check.py`,
`tests/tools/test_trace_check.py`, `tests/storage/test_paths.py`,
`tests/config/test_resolver.py`, `.github/workflows/ci.yml`, `tests/tools/test_ci_workflow.py`,
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` (choices 2, 3, 7),
`docs/plans/2026-11-20-m0-foundation.md` (RDM-102 map row), `docs/changes.md` (CH-026).

## Requirements covered by passing tests

RDM-222, RDM-223, RDM-102 (guard), RDM-100 and RDM-105 (trace check), STO-012 (probe),
CFG-353 (now in the serial pass), RDM-104 (the CI workflow pin).

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check`; `uv run ruff format --check` | all passed; 265 files formatted |
| `uv run pytest` (3.13) | exit 0; 1,944 passed; 107 s |
| `uv run pytest --serial` (3.13) | exit 0; 11 passed |
| `uv run --isolated --python 3.12 pytest` | exit 0; 1,944 passed; 110 s |
| `uv run --isolated --python 3.12 pytest --serial` | exit 0; 11 passed |
| `uv run pytest --suite docs`, from the root | exit 0; 482 passed |
| `uv run pytest --suite config --serial`; `--suite pipeline --serial` | exit 0 (1 passed); exit 0 (1,958 deselected) |
| `uv run python tools/trace_check.py --milestone M0` | `untested: 0` |
| `... --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | `untested: 0` |
| `... --milestone M1 --phase I1 --phase-map docs/plans/2026-11-29-m1-phases.md` | `untested: 1`, RDM-225 (Task 14), as after Task 7 |
| `uv run python tools/spec_check.py` | exit 0 |

## Deviations and assumptions

1. **Options in a `-p` plugin, not in `tests/conftest.py`.** Plan choice 2 and Task 7 step 2
   put `--suite` and `--serial` in `tests/conftest.py`; RDM-222 pins only the suite table
   there ("One table in `tests/conftest.py` maps each test directory to its suite"), and the
   table stays. pytest cannot know a conftest's option at its first parse, so the options
   move to `tests/suite_options.py`. The plan's choice 2 now says so (CH-026). A root
   `conftest.py` would also work; the plugin was chosen because it keeps the repository root
   clean and loads the options for any working directory.
2. **`pythonpath = ["."]`** is new in `[tool.pytest.ini_options]`: without it
   `uv run pytest` cannot import `tests.suite_options` (`No module named 'tests'`, checked
   with `-o pythonpath=`).
3. **A parallel pass with nothing selected still exits 5.** The xdist controller does not
   collect, so its `pytest_sessionfinish` cannot tell "nothing selected" from "nothing
   collected". U2-F2 and the dispatch name the `--serial` pass; every suite holds tests
   that are not `serial`, so the parallel pass always has something to run.
4. **`-n logical` is uncapped.** RDM-223's cap of 8 governs the default (`-n auto` from
   `addopts`); `-n logical`, like `-n 12`, is an explicit request on the command line, and
   xdist's own meaning of it is "every logical CPU".
5. **The heartbeat check reads `Thread._target`**, a CPython attribute set by
   `Thread.__init__` on 3.12 and 3.13. If it were renamed, every unmarked storage test would
   fail with `AttributeError` in the guard: loud, not silent.
6. **The M0 plan's requirement map row for RDM-102 now names
   `support/test_harness_platforms.py`.** The M0 plan is complete, but its header says the
   requirement map "was kept current", and `test_m0_plan_map_rows_name_real_tests_with_their_id__RDM_203`
   needs the path. The M0 task text that created the file is unchanged.
7. **`support_files()`** (new in `tests/support/planted.py`) copies the real helper modules of
   `tests/support` into a planted project, so a planted storage test can acquire a real lease.
8. Task 7's own file list in the I1 plan (the file table and Task 7's **Files** line) still
   names `tests/test_harness_platforms.py`: task text of a finished task, not reworded.

## Proposed CH row

Added as CH-026 in `docs/changes.md` (files: `pyproject.toml`, `tests/suite_options.py`,
`tests/conftest.py`, `tests/support/planted.py`, `tests/tools/test_test_suites.py`, the moved
harness test, `tools/trace_check.py`, `tests/tools/test_trace_check.py`,
`tests/storage/test_paths.py`, `tests/config/test_resolver.py`, `.github/workflows/ci.yml`,
`tests/tools/test_ci_workflow.py`, the I1 plan's choices 2, 3 and 7, the M0 plan's RDM-102 map
row; why: U2-F1 to U2-F11).

## Not done

Nothing in the batch is left open. The C2 CI run must confirm the runners' core counts
(U2-F6) and the planted `multiprocessing` and conftest-skip cases on Windows and Linux.
