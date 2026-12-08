# M1 I1 review U2: Suites and parallel run (Tasks 6 and 7)

Plan: `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Tasks 6 and 7, choices 1 to 3, 7
and 8, "Error boundaries". Commits 925c7f2 (Task 6) and f964cc7 (Task 7). Requirements:
RDM-102, RDM-222, RDM-223, RDM-224 (`docs/specs/16-roadmap.md`); decisions D-112, D-113.
Reports: `docs/plans/reports/i1-parallel-baseline.md`, `docs/plans/reports/m1-i1-task-07.md`.

Counts: 0 blocker, 1 major (must-fix), 7 minor (should-fix, one of them unverified), 3 nits.

Probe tests ran under `tests/_review_u2/` (deleted before this file was committed). One mutant
ran in a scratch worktree (`git worktree add --detach`, removed afterwards).

## Must-fix

### U2-F1: `uv run pytest --suite docs` is a usage error at the repository root

| Field | Content |
|---|---|
| ID | U2-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | RDM-222 ("`uv run pytest --suite <name>`, which may be repeated, runs exactly the tests of the named suites"); D-112 (3) (a task's inner loop runs its own suites) |
| Where | `tests/conftest.py:69-75` (the option lives in a non-root conftest); `tests/support/planted.py:42-57` and `tests/tools/test_test_suites.py:140-166` (the planted project has no `docs/` directory) |
| Scenario | From the repository root, `uv run pytest --suite docs` and `uv run pytest --suite config --suite docs` stop with `pytest: error: unrecognized arguments: --suite`, exit 4. pytest pre-parses the command line before any conftest is loaded; `--suite` is still unknown, so `docs` is taken as a path argument. Because the repository has a `docs/` directory, pytest loads the initial conftests for `docs/` instead of `testpaths`, never loads `tests/conftest.py`, and the option is never registered. `--suite config` works only because no `config/` directory exists at the root. `--suite=docs` and `tests --suite docs` work. The `docs` suite is the one the plan's carry-forward row tells a spec edit to run. |
| Evidence | Real tree: `uv run pytest --suite docs` exit 4 with the message above; `uv run pytest --suite=docs --collect-only` collects 481. Probe `test_probe_suite_docs_with_docs_directory`: a planted project with `docs/README.md` beside `tests/`; `--suite docs` gives exit 4 and the same message, `--suite config` exit 0. The planted test passes only because `plant()` never creates `docs/`. |
| Suggested fix | Register `--suite` and `--serial` (and the cmdline hook) in a plugin loaded early, for example a small module named by `-p` in `addopts`, or a `conftest.py` at the rootdir that imports them, keeping the suite table in `tests/conftest.py` as RDM-222 says. Make `plant()` create a `docs/` directory and add `--suite docs` with a space-separated value to `test_suite_option_selects_exactly_its_tests__RDM_222`. |

## Should-fix

### U2-F2: `--suite <name> --serial` exits 5 when the suite has no serial test

| Field | Content |
|---|---|
| ID | U2-F2 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-223 ("`--suite` applies to both"; "a requirement's test counts as passing (RDM-100) only when both runs pass"); D-112 (3), (4) |
| Where | `tests/conftest.py:169-188` (selection), `tests/conftest.py:233-238` (exit status) |
| Scenario | `uv run pytest --suite config --serial` (and `--suite pipeline --serial`) deselects every test and exits 5 (`NO_TESTS_COLLECTED`). An implementer who runs both passes for its suites gets a failing exit from a pass that has nothing to run, so "both runs pass" cannot be met for those suites, and a script that runs the two passes per suite fails. |
| Evidence | Probe `test_probe_suite_serial_exit`: a planted project with one `tests/config` test; `--suite config --serial` prints `1 deselected` and exits 5. On the real tree the serial set per suite is: docs 1 (2 in CI, with the completion test), config 0, storage-core 1, storage-process 1, interfaces 7, pipeline 0. |
| Suggested fix | In `pytest_sessionfinish`, turn `NO_TESTS_COLLECTED` into `OK` when the run's items were all removed by the suite or serial selection (and the skip guard recorded nothing); test it with a planted project whose suite has no serial test. |

### U2-F3: the heartbeat guard is not tied to the real heartbeat; a rename blinds it while its test passes

| Field | Content |
|---|---|
| ID | U2-F3 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-222 (`storage-process`: a test that waits on a lease heartbeat); plan "Error boundaries", process helpers; `.claude/rules/testing.md` ("Guard scans are heuristics": a new form gets a planted-file test) |
| Where | `tests/conftest.py:305`; `tests/tools/test_test_suites.py:459-471`; `src/retrellysrag/storage/lease.py:462` |
| Scenario | The guard recognises a heartbeat only by the thread-name prefix `lease-heartbeat`. The planted test starts its own thread with that literal name, so it never involves `lease.py`. If the heartbeat thread is renamed, every unmarked storage test that acquires a lease passes as `storage-core`, and the planted test still passes. The Task 7 report (deviation 1) says "a rename there makes the planted-file test fail"; that holds for `_Runner.run` (the `monkeypatch.setattr` raises) but not for the heartbeat. |
| Evidence | Scratch worktree at HEAD, `name=f"lease-heartbeat-{corpus_uid}"` changed to `name=f"heartbeat-{corpus_uid}"`: an unmarked planted storage test that calls `env.acquire(env.lease())` (the `env` fixture of `tests/storage/test_lease.py`) passed, and `test_process_helpers_need_the_process_marker__RDM_222` passed. Control with the original name: the same unmarked test failed with `ProcessMarkerMissing ... starts a lease heartbeat`. |
| Suggested fix | Make the planted-file test acquire a real lease through `WorkerLease` in an unmarked planted storage test (as the probe did), so a rename of the thread or of its start fails the test; keep the literal-name case as well. |

### U2-F4: the process guard does not see `multiprocessing` starts on macOS and Windows

| Field | Content |
|---|---|
| ID | U2-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-222 (`storage-process`: a test that starts a process); plan "Error boundaries", process helpers |
| Where | `tests/conftest.py:260-271` (`_LAUNCH_EVENTS`), `tests/conftest.py:283-285` |
| Scenario | A storage test without the `process` marker starts `multiprocessing.get_context("spawn").Process(...)` (or a `ProcessPoolExecutor`). On macOS (default start method `spawn`) and with `forkserver`, CPython raises no audit event in the list: the child is started by `_posixsubprocess.fork_exec` directly, not `subprocess.Popen`. On Windows, `multiprocessing` calls `_winapi.CreateProcess`, whose audit event `_winapi.CreateProcess` is not in the list. Only Linux's default `fork` is caught (`os.fork`). The test passes as `storage-core`. No storage test uses `multiprocessing` today, so the gap is latent. |
| Evidence | Probe `test_probe_multiprocessing_spawn`: an unmarked planted `tests/storage` test that starts a `spawn` process passed (`PASSED tests/storage/test_mp.py::test_mp_spawn_unmarked`). An audit-hook script on Python 3.13 and 3.12 recorded only `exec` for `spawn` and `forkserver` starts and `os.fork` for `fork`. |
| Suggested fix | Add `_winapi.CreateProcess` to the event list and patch `multiprocessing.process.BaseProcess.start` in the guard the way `threading.Thread.start` is patched, with a planted-file case for a `spawn` process. |

### U2-F5: an in-process run misses a skip raised by a harness directory's conftest

| Field | Content |
|---|---|
| ID | U2-F5 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-102; plan choice 7 (the guard sees marker skips, body skips, `importorskip`, fixture skips); U2 focus "fails on each planted kind of skip, in parallel and serial runs" |
| Where | `tests/conftest.py:228-230`, `tests/conftest.py:204-205` |
| Scenario | `tests/cli/conftest.py` (or one under `tests/api/conformance`) runs `pytest.importorskip(...)` or `pytest.skip(..., allow_module_level=True)` at import, for example a Windows-only import on POSIX. Every harness test under that directory is skipped. With `-n 2` the guard names `tests/cli` and fails the session; with `-n 0` and with `--serial` it records nothing and the run passes (`--serial` then exits 5 only because nothing ran). The default parallel run still fails, so CI catches it, but the serial pass and the documented debugging route do not. The `nodeid == p` branch of `_harness` is exercised only by this case and no test plants it. |
| Evidence | Probe `test_probe_conftest_skip`: `-n 0` exit 0 with `SKIPPED [1] tests/cli/conftest.py:4: planted conftest skip` and no guard section; `-n 2` exit 1 with `RDM-102 skip under a harness path: tests/cli (planted conftest skip)`. A `-p` plugin printing collect reports (probe `test_probe_conftest_skip_nodeid`) shows the skipped report with node ID `tests/cli` in both modes, so the report exists but does not reach the hook in `tests/conftest.py` in process. |
| Suggested fix | Record skips in a plugin object registered on `config.pluginmanager` in `pytest_configure` (global hooks are not filtered by path), and add the conftest-level skip to `test_skip_guard_fails_on_each_kind_of_skip__RDM_102` for both modes. |

### U2-F6: `-n auto` counts physical cores, likely 2 workers on the 4-vCPU Linux and Windows runners

| Field | Content |
|---|---|
| ID | U2-F6 |
| Severity | minor |
| Status | unverified |
| Requirement | RDM-223 ("one worker per core up to 8 `[CAL]`"); RDM-224 (2) and (4) (calibrated on "the CI Linux runner (4 vCPU, Python 3.13)", 300 s); D-112 rationale (89 % of the serial time is waiting) |
| Where | `tests/conftest.py:92-104` |
| Scenario | `_cores()` returns `psutil.cpu_count(logical=False)`. GitHub's 4-vCPU Linux and Windows runners expose 2 cores with 2 threads each, so the parallel run would start 2 workers there, not 4. The suite is wait-bound (lease and process timings), so 2 workers roughly double the wall time against 4: Task 6 measured 172 s at `-n 4` on an 18-core machine, so `-n 2` on a slower runner risks the 300 s limit of RDM-224 (4) when Task 14 turns it on. The Task 6 report says "hosted runners have 2 to 4 cores, so the cap does not bind there", which does not address the physical count. |
| Evidence | Reasoning from the code and the runner shape; not observed, since no CI run has used xdist yet. The CI "Runner size" step prints only `os.cpu_count()`. |
| Suggested fix | Settle with the C2 CI log (xdist prints `created: N/N workers`) or by adding `psutil.cpu_count(logical=False)` to the "Runner size" step. If it is 2, count logical CPUs (or `os.process_cpu_count()`), cap at 8, and record the choice against RDM-223's `[CAL]` value. |

### U2-F7: the rewritten STO-012 temp-directory probe passes when file-system detection is broken

| Field | Content |
|---|---|
| ID | U2-F7 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-012; D-112 (7) (a test that would pass with its requirement broken does not count) |
| Where | `tests/storage/test_paths.py:281-292`; `src/retrellysrag/storage/paths.py:164-188` |
| Scenario | If `fs_type` returned `None` for every path (psutil partitions not matched, a regression in the mount-point walk), the probe's `name` is `None`, so it takes the "other type" branch; `check_path` then gives the `STO_PATH_MAYBE_SYNCED` notice (`name is None or name not in KNOWN_LOCAL_FS`), and `not result.ok or len(result.notices) == 1` holds. The test passes, and every corpus on a real local disk would get a spurious notice. The old test asserted `name in KNOWN_LOCAL_FS` and failed on that fault. `test_fs_type_picks_the_longest_mountpoint__STO_012` uses faked partitions, so no other test checks detection on the real system. |
| Evidence | Exact reasoning from the two code locations above: the `else` branch of the probe accepts exactly what `check_path` returns for `name is None`. |
| Suggested fix | Keep the relative branches and add `assert name is not None` (every CI runner's temp directory is on a detectable file system); record the planted fault "`fs_type` returns None". |

### U2-F8: the trace check still counts tests that pytest no longer collects

| Field | Content |
|---|---|
| ID | U2-F8 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-100 (a requirement's test passes), RDM-222 (unlisted directories fail collection), CH-014 (probe directories are not collected) |
| Where | `tools/trace_check.py:153-155` (`pytest_files` is `tests_dir.rglob("test_*.py")`) |
| Scenario | Since Task 7 a plain run never collects `tests/_review_*`, and a file under an unlisted directory is a collection error. The trace check, whose docstring says an ID counts when "a test that pytest collects and does not skip carries it", still reads both. A reviewer probe named `test_x__STO_123` makes STO-123 look tested while the probe exists, and the CI serial pass runs `test_trace_check_m0_empty__RDM_100`. |
| Evidence | With the probe directory present, `trace_check.pytest_files(Path("tests"))` returned `tests/_review_u2/test_probes.py`. |
| Suggested fix | Skip any path part starting with `_review_` in `pytest_files`, and either skip directories missing from the suite table or let the trace check rely on RDM-222's collection error; add a planted case. |

## Nits

### U2-F9: `tests/test_harness_platforms.py` is in `docs`, while RDM-222 puts the test harness in `interfaces`

| Field | Content |
|---|---|
| ID | U2-F9 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-222 (`interfaces`: "API, command line, plugin and the test harness") |
| Where | `tests/conftest.py:38` |
| Scenario | The RDM-102 harness test lives in the root `tests` directory, which the table maps to `docs`, so `uv run pytest --suite interfaces` does not run it. Report deviation 3 reads "the test harness" as `tests/support` and `tests/api/conformance` only. Related reading: `tests/model` (spec 01 record types, errors, IDs, notices) is placed in `pipeline` as "models", which in spec 16 more likely means the model catalog of spec 09. |
| Evidence | `SUITE_TABLE["tests"] == "docs"`; `uv run pytest --suite=interfaces --collect-only` lists no `tests/test_harness_platforms.py` item. |
| Suggested fix | Move the file to `tests/support/` (it plants its skips in a temporary project, so the guard does not trip on it), or let the coordinator record the reading in the plan. |

### U2-F10: the worker-count hook ignores `-n logical` and `PYTEST_XDIST_AUTO_NUM_WORKERS=0`

| Field | Content |
|---|---|
| ID | U2-F10 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-223; plan choice 3 (honour the variable) |
| Where | `tests/conftest.py:98-104` |
| Scenario | xdist's own hook counts logical CPUs for `-n logical` and returns 0 for the variable `0` (an in-process run). The conftest hook returns the capped physical count in both cases, so `uv run pytest -n logical` silently gives the same count as `-n auto`. |
| Evidence | Read against `xdist/plugin.py` `pytest_xdist_auto_num_workers` (3.8.0), which checks `config.option.numprocesses == "logical"` and returns `int(env_var)` for any integer. |
| Suggested fix | Honour `config.option.numprocesses == "logical"` and a `0` value, or document that only `-n auto` is supported. |

### U2-F11: a mean-time bound of 5 ms is not marked `serial`

| Field | Content |
|---|---|
| ID | U2-F11 |
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-223 ("a test is marked `serial` when it ... asserts a wall-clock bound under 1 s `[CAL]`") |
| Where | `tests/config/test_resolver.py:254` |
| Scenario | The test asserts `mean_ms < 5` over 1,000 snapshots. Read literally it is a wall-clock bound under 1 s and runs in the parallel pass; the aggregate (5 s for the loop) leaves a wide margin, so a flake is unlikely. |
| Evidence | The `serial` set (11 items) does not contain it; it is the only sub-second bound found outside the two the plan names. |
| Suggested fix | Mark it `serial`, or state in RDM-223's plan notes that a mean bound whose total is above 1 s does not count. |

## Checked and found sound

- Partition on the real tree: a plain `-n 0 -m ""` collection (1,945) and a `--serial -m ""`
  collection (11) have no common ID and add up to the 1,956 items; each suite's counts add up
  (docs 481 with `--suite=docs`, config 232, storage-core 710 + 1, storage-process 183 + 1,
  interfaces 215 + 7, pipeline 124). The selection `bool(serial marker) == --serial` cannot
  overlap, and xdist workers apply it with the same options.
- The directory table names every directory that holds a test file; nested directories fail
  collection until named; `_UnlistedModule` raises without importing the module.
- `--serial` runs in process: the `tryfirst` `pytest_cmdline_main` runs before xdist's own
  `tryfirst` hook (registered later), and xdist then sets `dist = "no"` and empty `tx`; the
  test has a control run on workers.
- The worker cap: `min(physical, 8)`, the variable honoured; xdist calls the conftest hook
  first (`firstresult`). See U2-F6 and U2-F10 for the count itself.
- The skip guard: marker, `skipif`, body, fixture and module-level `importorskip` skips under
  all three paths in `-n 2` and `--serial`; the xdist controller receives worker collect
  skips (`worker_collectreport` forwards non-passed reports). Counting xfail as a failure is
  consistent with RDM-102 ("pass"); no xfail exists under those paths. See U2-F5.
- The process guard: `subprocess.Popen`, `os.system`, fork and spawn families, a heartbeat
  start and `_Runner.run`, in the main thread and swallowed in a thread; every storage-test
  launch today goes through `subprocess` (`tests/support/procs.py`), which raises its audit
  event on Windows too; the platform branches in storage tests (`os.name == "nt"` in
  `test_lease_start_checks.py`, `test_vecfile.py`, `test_rebuild.py`) start processes only
  inside tests already marked `process`, and `src/` has no `platform`, `uuid1`, `find_library`
  or `os.popen` call that could launch one. See U2-F3 and U2-F4.
- The budget tool: exit 1 for an unmarked test over 2.0 s in either file and for the first
  file's wall time over the limit; no limit means no wall check; exit 2 for missing,
  malformed or non-JUnit files; ten slowest per suite; call-phase times end to end under
  `-n 2` (the 2.2 s fixture is not counted).
- JUnit properties survive xdist serialisation; `markers` carries every marker name.
- `ci.yml`: both test steps keep `-m "not manual"`, so the network and completion tests still
  run on every leg and the completion test lands in the serial pass; the probe step runs at
  `-n 0`; `tests/tools/test_ci_workflow.py` pins the three commands and kills the "serial
  pass removed" and "`|| exit 0`" mutants.
- Parallel hazards: no fixed ports, shared temp names or unmonitored environment writes in
  `tests/`; the network test writes only git-ignored `plugin/runtime/wheels`, which no other
  test reads; planted runs strip the outer worker's `PYTEST_XDIST_*` variables.
- Task 6: pytest-xdist and execnet register entries filled; the hanging-test runs show the
  thread method (Windows) ends in a worker crash and a failure, not a stuck run.
- Health at HEAD on 3.13: `uv run pytest` 1,943 passed (107 s), `uv run pytest --serial` 10
  passed; the U2 tests' call times are all under 2 s locally except the `slow` one.
- Living documents: the baseline report gained an "After Task 7" section at its end (a
  record); CH-024 and CH-025 rows are present.

## Audit

The coordinator reproduced U2-F1 (`uv run pytest --suite docs` exits 4 at the root) and U2-F2 (`--suite config --serial` exits 5). The other findings were checked against the code they cite.

| Finding | Decision | Note |
|---|---|---|
| U2-F1 | Fix now (FB-U2) | Options must load before the command line is parsed |
| U2-F2 | Fix now (FB-U2) | A `--serial` run that selects no serial tests passes |
| U2-F3 | Fix now (FB-U2) | The guard must not depend on the thread name alone; its test must fail on a rename |
| U2-F4 | Fix now (FB-U2) | The guard sees `multiprocessing` starts on every platform |
| U2-F5 | Fix now (FB-U2) | A conftest-raised skip fails in-process runs too |
| U2-F6 | Fix now (FB-U2) | Count logical cores, still capped at 8, so 4-vCPU runners get 4 workers; the C2 CI log confirms |
| U2-F7 | Fix now (FB-U2) | The STO-012 probe fails when the file-system type is not detected |
| U2-F8 | Fix now (FB-U2) | The trace check counts only collected test files |
| U2-F9 | Fix now (FB-U2) | The harness test moves to `interfaces` (RDM-222) |
| U2-F10 | Fix now (FB-U2) | `-n logical` and `PYTEST_XDIST_AUTO_NUM_WORKERS=0` honoured |
| U2-F11 | Fix now (FB-U2) | Marked `serial` |

## Re-review of FB-U2

Commit 7bfffe6 (CH-026), against the findings above, the fix report
`docs/plans/reports/m1-i1-fb-u2.md` and the plan's choices 2, 3 and 7. Probes ran under
`tests/_review_u2b/` (deleted). Mutants ran in a scratch worktree at HEAD (`git worktree add
--detach`, removed afterwards) with the project's Python and `PYTHONPATH` pointing at the
worktree's `src`, one change at a time, each restored before the next.

### Findings

| Finding | Verdict | Evidence |
|---|---|---|
| U2-F1 | fixed | Real tree: `uv run pytest --suite docs --collect-only -q` exit 0, 482 collected; `--suite config --suite docs` 713; from `tests/` as working directory (which holds a `docs/` directory too) 482. The planted project now has `docs/`, and the test passes `--suite docs` with a space. |
| U2-F2 | fixed (see U2B-F1 for what the rule now hides) | Mutant "`OK` assignment removed": `test_a_pass_with_nothing_selected_passes__RDM_223` fails (`assert 5 == 0`). |
| U2-F3 | fixed | Mutant "thread renamed in `lease.py`" alone: the planted test passes (the target check catches it). Mutant "thread renamed and target check removed": it fails, `test_real_lease_unmarked` passes inside. |
| U2-F4 | fixed | Mutant "`BaseProcess.start` patch removed": fails; `test_mp_unmarked[spawn]`, `[forkserver]` and `test_pool_unmarked` pass inside. `_winapi.CreateProcess` is not exercised on macOS (C2 CI). |
| U2-F5 | fixed | Mutant "recorder not registered" fails. A closer mutant, the old module-level `pytest_runtest_logreport` and `pytest_collectreport` hooks restored in place of the plugin object, fails at the new conftest-skip part for `-n 0` (`assert 0 == 1`), so the test pins the fix itself. |
| U2-F6 | fixed, pending C2 | Mutant `logical=False` fails (`assert 1 == 2`). The runner's counts still come from the C2 log. |
| U2-F7 | fixed | Mutant "`fs_type` returns None" fails with the new message. |
| U2-F8 | fixed (see U2B-F3) | Mutant "table filter removed" fails (`MST-005`, `MST-006` extra). Real tree: 89 files, as before. |
| U2-F9 | fixed (see U2B-F4) | `--suite interfaces -n 0 --collect-only` lists `tests/support/test_harness_platforms.py::...RDM_102`. The M0 map row edit is allowed: the M0 plan's status line says its requirement map "was kept current", and CH-026 lists it. |
| U2-F10 | fixed | Read and covered by the worker-count test; the implementer's mutants 8 and 9 match the code. |
| U2-F11 | fixed | `uv run pytest --suite config --serial --collect-only` collects `test_warm_resolution_one_stat__CFG_353` only. No test pins the marker, as for every other `serial` choice. |

### New findings

#### U2B-F1 (should-fix): `-n 0` with a named test that the selection removes exits 0 with nothing run

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-223; D-112 (7) (a check that passes with nothing run does not count); plan choice 2 (`-n 0` is the debugging route) |
| Where | `tests/conftest.py:174-177`, `tests/conftest.py:233-238` |
| Scenario | The rule turns exit 5 into 0 whenever the suite or serial selection removed every collected test, also when the person named the test. Real tree: `uv run pytest -n 0 tests/config/test_resolver.py::test_warm_resolution_one_stat__CFG_353` (now `serial`) prints `1 deselected` and exits 0; the test never ran. `uv run pytest -n 0 --suite docs tests/config/test_resolver.py` exits 0 with `27 deselected`. The same commands without `-n 0` exit 5, so the two routes disagree, and the in-process one reads as a pass to a script or agent that checks only the exit status. Before FB-U2 both exited 5. |
| Evidence | The real-tree runs above. Planted probe: `-n 0 tests/cli/test_s.py::test_serial` gives 0, `-n 2` gives 5, `-n 0 --suite docs tests/config/test_c.py` gives 0, each with nothing passed. Collection errors are not masked: a syntax error or an unlisted directory with `--serial` or `--suite docs -n 0` exits 2 (1 with `--continue-on-collection-errors`), and a harness skip still exits 1. |
| Suggested fix | Apply the 5-to-0 rule only when the arguments came from `testpaths` (`config.args_source == pytest.Config.ArgsSource.TESTPATHS`), so a whole-tree pass for a suite passes and a named path or node ID that runs nothing still exits 5; add that case to `test_a_pass_with_nothing_selected_passes__RDM_223`. |

#### U2B-F2 (nit): the heartbeat check turns a second `start()` into `AttributeError`

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-222 (process guard) |
| Where | `tests/conftest.py:311` |
| Scenario | `Thread.run` deletes `_target` when it ends. An unmarked storage test that starts a finished thread again and expects `RuntimeError` ("threads can only be started once") gets `AttributeError` from `guarded_start`. No such test exists today. |
| Evidence | Planted unmarked `tests/storage` test with `pytest.raises(RuntimeError)` around a second `start()`: failed with `AttributeError` at `guarded_start`. |
| Suggested fix | Read `getattr(thread, "_target", None)` once the thread has started (`thread._started.is_set()`), or keep the direct read and pass a started thread straight to the real `start`. |

#### U2B-F3 (nit): the trace check ignores an annotated suite table

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | RDM-100, RDM-222 |
| Where | `tools/trace_check.py:162-166` |
| Scenario | `suite_directories` reads only `ast.Assign`. If the table is written `SUITE_TABLE: dict[str, str] = {...}`, it returns None and `pytest_files` keeps files in unlisted directories, without a message. pytest fails those files at collection, so the effect is small. |
| Evidence | Probe: a conftest with an annotated table and `newdir/test_u.py` naming `MST-005`; `named_ids` returned `{'MST-005'}`. |
| Suggested fix | Accept `ast.AnnAssign` as well, or fail when `tests/conftest.py` exists without a readable `SUITE_TABLE`. |

#### U2B-F4 (nit): the I1 plan's file table still describes the old layout

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed |
| Requirement | Living documents say what is true now (`docs/README.md`, conventions) |
| Where | `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md:150-152` |
| Scenario | The plan-wide file table says `tests/conftest.py` holds `--suite` and `--serial`, names `tests/test_harness_platforms.py`, and has no row for `tests/suite_options.py`. Choices 2 and 7 were edited and say the new truth. The report counts the table as Task 7's task text; it is the plan's file map, which a reader of a plan still in progress uses. |
| Evidence | The lines cited. |
| Suggested fix | Edit the three cells in place under CH-026 or a new CH row; leave Task 7's own **Files** line as it is. |

### The three points left for a decision

| Point | View |
|---|---|
| The parallel pass exits 5 when its selection is empty | Acceptable. On the real tree only `tests/test_completion.py` holds nothing but `serial` tests, and `-m` removes it anyway; every suite has tests for the parallel pass. With U2B-F1's fix, a named path that runs nothing exits 5 in both modes, which removes the disagreement for the case that matters. If the coordinator wants the parallel pass to match, workers can put a flag in `config.workeroutput` that the controller reads in `pytest_testnodedown`. |
| `-n logical` is not capped | Acceptable. RDM-223's cap governs `uv run pytest`; `-n logical` is an explicit request like `-n 12`, and nothing in CI or the documents uses it. |
| `Thread._target` is a private name | Acceptable on Python 3.12 and 3.13, the only targets. A rename fails loudly (`AttributeError` in every unmarked storage test that starts a thread), not silently. U2B-F2 is the one side effect. |

### Regression checks found sound

- `pythonpath = ["."]` and `-p tests.suite_options`: no `tests`, `docs`, `tools` or `plugin`
  package in the environment's `site-packages`; `docs/`, `tools/` and `plugin/` at the root have
  no `__init__.py`, so they are namespace portions and cannot shadow a regular package;
  `retrellysrag` still imports from `src` through the editable install. The rootdir was already
  first on `sys.path` once the rootdir-based conftest loaded.
- Commands: `uv run pytest tests/config/test_resolver.py::test_config_problem_never_fails_a_call__CFG_350`
  exit 0, 1 passed; `--suite config tests/config -n 0` exit 0, 231 passed; `-m probe -s -q -n 0`
  exit 0, 4 passed.
- The guard's patches (`Thread.start`, `BaseProcess.start`, `_Runner.run`) go through the
  test's `monkeypatch`, which the guard fixture requests, so they are undone after the guard's
  own teardown; other threads pass through to the real `start`; the full parallel run passes on
  workers.
- The skip guard still wins over the empty-selection rule; collection errors still fail.
- Full runs at HEAD, Python 3.13: `uv run pytest` exit 0, 1,944 passed (109 s);
  `uv run pytest --serial` exit 0, 11 passed.

Counts: U2-F1 to U2-F11 fixed (U2-F6 pending the C2 log); new: 0 must-fix, 1 should-fix
(U2B-F1), 3 nits (U2B-F2 to U2B-F4).

## Audit of the re-review

U2-F1 to U2-F11 are fixed. U2-F6 is confirmed by the C2 CI log. The coordinator reproduced U2B-F1: before the fix, `-n 0 --serial` with a node ID that runs nothing exited 0.

| Finding | Decision | Note |
|---|---|---|
| U2B-F1 | Fixed directly (CH-027) | The exit-0 rule needs `args_source == TESTPATHS`. The new case in `test_a_pass_with_nothing_selected_passes__RDM_223` was red before the fix (exit 0, expected 5). |
| U2B-F2 | Fixed directly (CH-027) | `_target` is read with `getattr` |
| U2B-F3 | Fixed directly (CH-027) | An annotated `SUITE_TABLE` is read. The new case was red before the fix. |
| U2B-F4 | Fixed directly (CH-027) | The plan's file table is updated |
| Parallel pass exits 5 when nothing is selected | Accepted | No whole-tree parallel pass selects nothing |
| `-n logical` is not capped | Accepted | An explicit request, like `-n 12` |
| `Thread._target` is private | Accepted | A rename fails loudly for every unmarked storage test |

U2 is closed. The fix round needed no third round.

C2 CI run 47850304198 (green on all six jobs) confirms U2-F6: the Linux and Windows runners report 4 logical and 2 physical cores, and macOS reports 3 and 3. `-n auto` therefore starts 4 and 3 workers. The CI serial pass selects 12 tests where a local run selects 11, because CI's `-m "not manual"` replaces the default `-m` of `addopts` and so also runs the `completion`-marked `test_trace_check_m0_empty__RDM_100`; that is intended.
