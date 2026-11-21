# M0 review fixes: tooling, launcher and CI (R4-F1 to R4-F14; R3-F4, F9, F12, F13, F18, F19, F20)

Every row was reproduced by a test written first. With the sources of `tools/`, `plugin/bin/retrellys`,
`supply-chain/README.md` and the plan map stashed, 31 new tests failed; with the fixes all pass.
The fixes to `tests/` helpers (R3-F13, R3-F19) were checked by switching the old logic back on for one run.

| Finding | Reproduced | Test (file under `tests/`) | Fix and files |
|---|---|---|---|
| R4-F1 | yes (fake uv now refuses `--managed-python` with `UV_PYTHON_PREFERENCE`, as real uv does) | `plugin/test_launcher.py::test_launcher_data_home_path_clears_python_preference__PLG_032__PLG_033` | `unset` moved above the data-home call. `plugin/bin/retrellys`, `tests/plugin/fake_uv.py` |
| R4-F2 | yes | `...::test_launcher_clears_uv_variables_it_decides_itself__PLG_032` (both branches) | `UV_PYTHON` cleared. Launcher |
| R4-F13 | `UV_NO_SYNC`, `UV_FROZEN` yes (the fake records every `UV_*` variable of each call); `UV_FIND_LINKS`, `UV_INDEX_URL`, `--no-config` not done | same test | `UV_NO_SYNC`, `UV_FROZEN` cleared. `--no-config` not added: it would also ignore `[tool.uv]` of the runtime `pyproject.toml` (find-links, cutoff, no-build). Launcher |
| R4-F3, R3-F20 | yes (old test run on four mutated copies of `ci.yml`: all passed) | `tools/test_ci_workflow.py` (14 mutation cases, structure and exact `run` lines) | A small parser for the subset of YAML that `ci.yml` uses (no PyYAML in `uv.lock`); exact `run` list per job, no `\|\|`, `--report-only`, `if`, `continue-on-error`, exact OS and Python matrix, pinned actions |
| R4-F4 | yes (tool crashed on the runtime lock; audit and licence scan read the root lock only) | `tools/test_lock_checks.py` (runtime lock tests), `tools/test_supply_chain.py::test_advisory_audit_covers_both_locks...`, `...locked_names_cover_both_locks...` | Lock tools handle path wheels; `lock_checks.py` checks both locks by default, compares third-party version and hashes with the root lock, checks `requires-dist` and the package version; audit and licence scan take both locks. README refresh procedure covers both locks |
| R4-F5 | yes | `plugin/test_launcher.py::test_runtime_lock_third_party_hashed_first_party_wheel_is_the_named_exception__PLG_032` (renamed), `tools/test_lock_checks.py::test_first_party_wheel_has_no_hash_and_is_a_named_exception__SEC_300` | No hash invented. uv records a find-links wheel by path only. `retrellysrag` is the one named exception (`FIRST_PARTY_PACKAGES`), printed as a note on every run, documented in the README. Owner decides; not recorded in spec 11 open points (outside this scope) |
| R4-F6, R3-F12 | yes | `tools/test_lock_checks.py` (`test_cutoff_is_seven_days_before_the_refresh_date`, `..._younger_than_seven_days_is_refused`, `test_artifact_without_upload_time_is_reported`, `test_refresh_date_is_read_from_the_readme`) | Missing `upload-time` reported; `exclude-newer` at least 7 days before the earlier of the README's `Lock refresh date: 2026-11-20` and now; literal removed from the test |
| R4-F7 | yes | `tools/test_lock_checks.py::test_only_pypi_is_an_accepted_source__SEC_300` | `check_sources`: registry must be `https://pypi.org/simple`, files on `files.pythonhosted.org`, one named exception |
| R4-F8, R3-F9 | yes | `tools/test_trace_check.py` (five new tests) | Only module-level `test*` functions and methods of `Test*` classes in `test_*.py` or `*_test.py`; docstrings and `pytest.mark.req` of those; `skip`, unconditional `xfail`, `pytestmark` skip and a first-statement `pytest.skip()` do not count. A line "named only by skipped tests" is printed. A docstring that negates an ID ("does not cover X") still counts: not detectable |
| R4-F9 | yes | `tools/test_supply_chain.py::test_advisory_audit_refuses_a_reply_of_the_wrong_shape__SEC_304`, `..._network_failure_exits_2__SEC_304` | Reply must hold `results` with one entry per query, else exit 2 |
| R4-F10 | (a) no severity label with a higher score: yes (b) yes (c) not changed | `tools/test_supply_chain.py::test_advisory_severity_is_the_higher_of_label_and_score__SEC_304` | Higher of label and CVSS v3 score wins; a line tells the reader that WARN lines need a human. Owner decisions left: unscored advisory with a fix, and GIT-range or `versions` fixes |
| R4-F11 | (b) yes. (a), (c), (d), (e) not changed | `tools/test_supply_chain.py::test_licence_scan_reports_a_distribution_without_a_name__SEC_301` | A nameless distribution fails; the second of two same-named distributions is no longer hidden. (a) "locked but not installed" stays a note: failing would turn all legs red (`httpx2-jsfetch`, emscripten only); owner call. (c), (e) not done; (d) git or path sources are refused by `check_hashes` |
| R4-F12 | yes | `tools/test_supply_chain.py::test_register_prints_each_unreviewed_release_history__SEC_302`, `..._on_the_repository_lists_unreviewed_entries__SEC_302` | Prints each entry with `release_history_checked = false` and a count; exit code unchanged; nothing set to `true`; no `cryptography`, `keyring`, `lxml` entries added (R3-F7 stays owed before the M1 plan) |
| R4-F14 | yes | `plugin/test_launcher.py::test_end_to_end_test_has_a_timeout_for_ci__PLG_032` | `@pytest.mark.timeout(3600)` on the end-to-end test; comment in `ci.yml` that `-m "not manual"` includes network tests |
| R3-F4 | yes (19 wrong rows) | `docs/test_roadmap_rules.py::test_m0_plan_map_rows_name_real_tests_with_their_id__RDM_203`, `..._finds_planted_errors__RDM_203` | Test column of the 19 rows corrected (five renamed tests, fourteen wrong files); nothing else in the plan changed |
| R3-F12 | see R4-F6 | | |
| R3-F13 | yes | `tools/test_supply_chain.py::test_runtime_never_installs_or_execs_fetched_code__SEC_305` | Scan flags `runpy.run_path/run_module`, `spec_from_file_location`, `exec_module`, `load_module`, `SourceFileLoader`, `sys.path.insert/append` with a computed path |
| R3-F18 | yes | `docs/test_roadmap_rules.py::test_date_and_effort_check_catches_planted_phrases__RDM_004` | Month and year, `Q2 2027`, `two weeks`, `3 days`, sprints. The roadmap passes |
| R3-F19 | yes | `test_milestone_scope.py::test_scope_checks_fail_on_planted_later_capabilities__RDM_101` | Explicit list `M0_KEYS` (the 18 `data.*` keys now registered) instead of the prefix |

Not taken: R3-F15 (optional, `tests/storage/test_worker.py`).

## Open results the owner should see

* The working tree holds an uncommitted edit of `docs/specs/02-storage.md` and `docs/specs/README.md` that is not mine
  (status `in review`, new IDs `STO-197` and `STO-198`). With it, `uv run python tools/trace_check.py --milestone M0` prints
  `untested: 2` (STO-197, STO-198), and `test_m0_plan_maps_exactly_the_m0_ids__RDM_203` and `test_m0_order_of_work__RDM_210`
  fail. Against the committed specs (`git archive HEAD docs/specs`) the trace check prints `untested: 0` with the tightened rules.
* R4-F5 (unhashed first-party wheel), R4-F10 (unscored advisories), R4-F11 (a) and (e), and R4-F12 (release history review) are owner decisions.
* The live advisory audit and the end-to-end launcher test were not run. No `uv lock`, `uv sync` or `uv add` was run.
