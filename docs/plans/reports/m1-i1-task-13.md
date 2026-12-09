# M1 I1 Task 13: tests outside storage

Task: Task 13 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` ("Tests outside storage"),
wave 6. Audit source: `docs/plans/reports/test-audit-non-storage.md`. Scope: everything under
`tests/` outside `tests/storage`, except Task 7's files (`tests/conftest.py`,
`tests/suite_options.py`, `tests/tools/test_test_suites.py`, `tests/tools/test_test_budget.py`,
`tests/support/planted.py`, `tests/support/test_harness_platforms.py`), `tests/tools/test_timing_scan.py`
and `tests/support/` apart from `test_keys.py` and `spec_tables.py`. I did not edit `timing.py`,
`lease_kit.py`, the database fixtures or `PENDING`. `tests/storage/*`, `tests/support/rebuild_kit.py`
and `tests/support/worker_kit.py` in the tree belong to Tasks 9, 10 and 12 and are not in this commit.

## Summary

- One helper, `tests/support/repo_parse.py`, parses repository files once per process and keys
  every cached parse on the file's text, so a file a test writes during the session is parsed
  again; a test of its own (`tests/support/test_repo_parse.py`, 7 tests) shows that.
- `licence_scan`, `lock_checks`, `register_check` and `scan_environment` each run once per
  session through fixtures in the new `tests/tools/conftest.py`.
- Every named WEAK item and every non-KEEP MERGE item of the non-storage audit is done, except the
  ones listed under "Declined or deferred".
  (Corrected after review U4b-F4: four items were left as the audit found them; they are dealt with
  in `docs/plans/reports/m1-i1-fb-u4b.md`.)
- `tests/support/test_keys.py` is now `tests/support/key_fixtures.py` (pytest no longer collects
  it); the three copies of `M0_KEYS` are one, in `tests/support/spec_tables.py`.
- The timing literals of the five config and ingest files are `tests/support/timing.py` values;
  the scan's per-file function reports no offenders for all five.
- Results are under "Commands and results".

## Items handed over, and how each was met

| Dispatch item | How met | Test |
|---|---|---|
| Fewer process launches, one real launch per entry point | `cli/test_approval.py`, `cli/test_output.py`, `cli/test_placement.py` use in-process `run_main` for the refusals, the dry run, the `env` case and the exit-code table; `config/test_relative_data_home.py` runs the helper script's `main` in process for 18 of its 20 cases and launches `python -I` twice (default mode and `--hook`); `api/test_server.py` launches `python -m retrellysrag.mcp` once for the exit code of `--toolsets bogus` and runs the other two ways in process. The real launch of each entry point stays: `test_exit_codes_in_a_child_process__PLG_300` (success and the pending exit 3), the two pty tests, the three stdio tests of `test_server.py`, the plugin launcher scripts | listed in the per-item table |
| Parses cached at session scope in one helper, a cache never hides a file written during the session | `tests/support/repo_parse.py` (`parsed`, `python_files`, `src_trees`, `of_tree`, `cached_on`); `spec_tables.section_lines` caches on the text | `test_repo_parse.py` (below) |
| `licence_scan`, `lock_checks`, `register_check`, `scan_environment` once per session | fixtures `licence_run`, `lock_run`, `runtime_lock_run`, `register_run`, `environment_findings` in `tests/tools/conftest.py` | `MIT` removed from the licence `allow` list: red (`test_environment_passes_licence_scan__MST_022`, `test_licence_scan_main_exit_codes__SEC_301`, `test_repository_policy_entries_are_reviewed_and_not_stale__SEC_301`); a register entry with `release_history_checked = false`: red (`test_register_covers_direct_dependencies__SEC_302`); `exclude-newer` a day late: red (the `lock_run` tests) |
| `test_ip_notice_present__MST_140` stays, with its reason | The test is unchanged; its docstring now says why a text check is the test the requirement allows | `tests/docs/test_policy.py::test_ip_notice_present__MST_140` |
| `tests/support/test_keys.py` renamed; one `M0_KEYS` | `git mv` to `key_fixtures.py`; `M0_KEYS` and `M1_KEYS` live in `spec_tables.py`; `test_milestone_scope.py` and `test_keys_m1.py` import them | `test_milestone_scope.py`, `test_keys_m1.py` |
| Timing literals to `timing.py` values | See "Timing literals" below | `uv run python tests/tools/test_timing_scan.py <five files>`: "no offenders" |
| Template database where a corpus is migrated | `config/test_corpus_layer.py` (`make_corpus`; two inline `create_corpus` calls too); `ingest/test_propagate.py`, `ingest/test_commit.py` and `tiers/test_indexing.py` already used `make_env`, which builds from the template | `test_corpus_layer.py`, `test_propagate.py`, `test_commit.py`, `test_indexing.py` |
| Planted fault per changed test | Per-item table and the guard table below | scratch-worktree runs |
| No skip under `tests/cli`, `tests/api/conformance`, `tests/support` | Platform branches inside the test (`test_entry_raises_the_open_file_limit`, `_run_inline`, durable tests). No skip was added | `RDM-102` check of Task 7 |

## Files

Created: `tests/support/repo_parse.py`, `tests/support/test_repo_parse.py`,
`tests/tools/conftest.py`, `docs/plans/reports/m1-i1-task-13.md`.

Renamed: `tests/support/test_keys.py` to `tests/support/key_fixtures.py` (both sides are in the
commit).

Changed (tests): `tests/api/conformance/test_harness.py`, `tests/api/test_engine.py`,
`tests/api/test_envelope.py`, `tests/api/test_server.py`, `tests/api/test_toolspec.py`,
`tests/api/test_validate.py`, `tests/cli/test_approval.py`, `tests/cli/test_output.py`,
`tests/cli/test_placement.py`, `tests/config/test_corpus_layer.py`, `tests/config/test_keys.py`,
`tests/config/test_keys_m1.py`, `tests/config/test_lapse_rule.py`, `tests/config/test_process.py`,
`tests/config/test_registry.py`, `tests/config/test_relative_data_home.py`,
`tests/config/test_takes_effect.py`, `tests/config/test_userfile.py`, `tests/docs/test_policy.py`,
`tests/docs/test_roadmap_rules.py`, `tests/ingest/test_propagate.py`, `tests/model/test_errors.py`, `tests/model/test_ids.py`,
`tests/platform/test_counter_probe.py`, `tests/platform/test_durable.py`,
`tests/platform/test_locks.py`, `tests/plugin/test_launcher.py`, `tests/support/spec_tables.py`,
`tests/test_milestone_scope.py`, `tests/test_project.py`, `tests/tiers/test_indexing.py`,
`tests/tools/test_ci_workflow.py`, `tests/tools/test_lock_checks.py`,
`tests/tools/test_spec_check.py`, `tests/tools/test_supply_chain.py`,
`tests/tools/test_supply_chain_strict.py`, `tests/tools/test_trace_check.py`.

Two files outside the list, kept and justified (the coordinator allowed either):

- `docs/plans/2026-11-20-m0-foundation.md`: exactly two requirement-map rows, CFG-041 and
  CFG-904, now name `config/test_keys.py::test_switch_names_round_trip__CFG_904__CFG_041`. The two
  switch tests of `test_keys.py` were one merge (the audit's MERGE item), and RDM-203 fails when a
  map row names a test that is gone. Nothing else in the plan changed.
- `tests/support/config_fixtures.py`: the import `tests.support.test_keys` became
  `tests.support.key_fixtures`, and one docstring path. Needed by the rename; no other edit.

`tests/config/test_corpus_layer.py` also had a docstring path changed for the rename.

## Per-item changes

Each row: the audit item, the change, the planted fault (the scratch-worktree edit) and what it
did. "Red" means the named tests failed with that one edit applied to the code at HEAD with this
task's tests; the edit was reverted. Every row has a planted fault, except the ones that say
plainly that none was possible or that nothing changed. The faults of the rows that first said
"not run" were planted in the follow-up; three tests were added or restored by it.

### tests/docs, tests/model, tests/test_*.py

| Audit item | Change | Planted fault, result |
|---|---|---|
| `test_milestones_are_m0_to_m7` (RDM-202) | Kept the name the M0 map cites. It reads `16-roadmap.md` and checks the milestone set and order; `test_milestone_set_check_finds_planted_changes__RDM_202` runs the same check on planted texts (an extra, a missing, a misordered milestone) | The roadmap's `M7` heading changed to `M8`: red |
| `test_m0_order_of_work` (RDM-210) | The check is a function with planted-text tests (`test_order_of_work_check_finds_each_planted_break__RDM_210`) | The README's RDM status set to draft: red; the I1 plan's Status set to Draft: red |
| `test_forbidden_list_matches_spec_row__TIR_280` | One test, one comparison of the whole list (12 parametrized cases were 12 reads of one row) | A name of the spec row reworded (`IRCoT` to `IRCoTX`): the old substring test passed, the new one is red; a name added to the spec row: red |
| `test_ip_notice_present__MST_140` | Stays. Docstring gives the reason (a requirement on the text of two documents) | none; the test is unchanged |
| `test_errors.py` API-034 items | `test_missing_format_value_reads_as_unspecified__API_034` (every message with a field, no value given: no braces, "(unspecified)"); the 300-character cut folded into the catalog test (every message with a field, a 1000-character value: exactly 300); hints must differ from the message, not name their own code, and name only tools that spec 10 lists | `render_message` not cutting: red; a missing value rendered blank: red |
| `test_project.py` | The `exclude-newer` check is not repeated (`test_lock_checks.py` has it) | `pyproject.toml` `exclude-newer` a day late: red in six `test_lock_checks.py` tests (`test_cutoff_is_seven_days_before_the_refresh_date__SEC_303` among them), which is what covers it |
| `test_milestone_scope.py` | `M0_KEYS` and `M1_KEYS` imported from `spec_tables.py`; the API-110 check asserts that the tools the index names are read, not a count of 44 | `hardware.search_threads` left out of `M1_KEYS`: red (2); `data.home` left out of `M0_KEYS`: red (2); spec 10's tool index heading changed: red (2) |
| `test_spec_check.py` | One `_report(spec_dir)` per planted spec directory; `test_gap_message_names_the_number__RDM_002` merged into the test of the gap | The gap message without its number: red (4); gap detection removed: red (4) |
| `test_trace_check.py` | Planted-text case for the I1 phase | `untested` not sorted: red (2); the count wrong: red (2) |
| `tests/support/spec_tables.py` | `section_lines` cached on `(text, heading)`; `M0_KEYS`, `M1_KEYS` added | cache keyed on the path: red (`test_repo_parse.py::test_a_rewritten_spec_is_read_again__RDM_224`) |

### tests/tools

| Audit item | Change | Planted fault, result |
|---|---|---|
| `licence_scan`, `lock_checks`, `register_check`, `scan_environment` once per session | `tests/tools/conftest.py`: session fixtures that run each once and hand `GateRun(code, out)`; the tests assert on the captured output | `MIT` removed from the licence `allow` list: red (`test_environment_passes_licence_scan__MST_022`, `test_licence_scan_main_exit_codes__SEC_301`, `test_repository_policy_entries_are_reviewed_and_not_stale__SEC_301`); a register entry with `release_history_checked = false`: red (`test_register_covers_direct_dependencies__SEC_302`); `exclude-newer` a day late: red (the `lock_run` tests) |
| `test_lock_main_checks_both_locks_by_default__SEC_300`, `test_main_enforces_the_cutoff_age_on_the_repository__SEC_303`, `test_lock_main_exit_code_on_the_repository__SEC_300` | Three calls of `lock_checks.main([])` became one fixture and three assertions on its output. `test_runtime_lock_cutoff_and_deny_list__SEC_303__SEC_300` merged into them | `exclude-newer` a day late: red (the three merged tests); the deny list not applied in `check_lock`: red (`test_main_fails_a_locked_package_the_policy_denies__SEC_300`, new in the follow-up: the deleted test never covered it) |
| `test_refresh_procedure_is_documented__SEC_303`, `..._covers_the_runtime_lock__SEC_303__PLG_032` | Deleted: phrase checks on a README (SEC-303 and PLG-032 stay covered by the behaviour tests of `lock_checks`) | Pure deletion of README phrase checks; the behaviour is covered by `test_lock_checks.py` (a lock with no hash: red; the first-party note without PLG-168: red) |
| `test_repository_policy_lists_the_emscripten_package__SEC_301` (WEAK, the emscripten policy test) | `test_repository_policy_entries_are_reviewed_and_not_stale__SEC_301`: every policy entry is a package of the environment or the locks, has a reason and a review date, and appears in the scan | The unscanned entry renamed: red (2); the entry without `reviewed`: red (6); `MIT` removed from `allow`: red (`test_repository_policy_entries_are_reviewed_and_not_stale__SEC_301` among 25) |
| `test_real_locks_install_everything_but_the_emscripten_package__SEC_301` | Renamed `..._reviewed_packages__...`; checks against the policy's own list, not one named package | The unscanned entry renamed: red |
| `test_readme_names_plg_168_and_the_new_lists__SEC_300__PLG_168` (WEAK) | `test_readme_example_entries_are_accepted_by_the_loaders__SEC_301__SEC_304`: the README's example policy entries are fed to the real loaders | `reviewed` dropped from the README's example: red; the example's table renamed: red |
| `test_ci_workflow.py` | The planted variants of the workflow are built once per text (`_mutations_of`, `functools.cache`); `test_ci_trace_check_has_no_report_only__RDM_105` and `test_ci_install_is_locked_and_wheels_only__SEC_300` were duplicated by planted-variant tests and are deleted. Task 14 rewrites this file for the new CI jobs | CI `trace_check` with `--report-only`: collection error (the planted-variant list asserts its text, so every test of the file is reported as one error, exit 2); `uv sync` without `--locked`: red (2). The file is rewritten by Task 14 |

### tests/cli, tests/plugin, tests/platform

| Audit item | Change | Planted fault, result |
|---|---|---|
| `test_pseudo_terminal_empty_answer_declines__PLG_313` (MERGE) | Deleted: `test_only_y_or_yes_approves` already covers an empty answer on fake streams; one real pty `n` and one real pty `y` remain | An empty answer approving (`_YES` with `""`): red (6, among them the 12-answer table); an `n` approving: red at the real pty (`test_gated_at_pseudo_terminal_answer_n_declines__PLG_905`, with `--serial`) |
| `test_dry_flags_ask_nothing_at_a_terminal__PLG_313__API_097` | Three flags on a fake terminal in process; one real pty test (`test_dry_run_asks_nothing_at_a_pseudo_terminal__PLG_313__API_097`, serial) | The dry flags ignored in the engine: red (the three fake-terminal cases and the pty test, with `--serial`, 60 s: the pty read waits for its time limit) |
| `test_no_yes_flag_and_dry_run_asks_nothing__PLG_313`, `test_no_environment_variable_answers_yes__SEC_197` | `run_main` with `env`, in process | A `--yes` / `-y` / `--force-approve` flag accepted and ignored: red (exit 3, not 2); `CI` in the environment read as consent: red |
| `test_pending_approval_names_the_command_to_run__PLG_311`, `test_codes_zero_to_four_are_provoked_part_a__PLG_906` (MERGE) | Deleted; `test_exit_codes__PLG_300` covers the five commands; `run_main(["test","echo"])` adds the usage case | Pending exit code 2: red (12); the pending hint without the command: red (`test_gated_without_terminal_records_pending__PLG_905` and the engine test); usage code 1: red (3) |
| `test_exit_codes_in_a_child_process__PLG_300` | Two launches (success and the pending code 3) instead of five | `entry()` exiting 0: red in `test_entry_raises_the_open_file_limit...` (the child of this test runs `tests/support/cli_entry.py`, which calls `main` itself, not `entry()`); pending code 2: red |
| `test_entry_raises_the_open_file_limit_then_exits_with_main__STO_235` (WEAK) | Off Windows the test lowers the soft limit, runs the real `entry()` with a `main` that records the limit it sees, restores it; on Windows `main` runs and its code is used | `raise_open_file_limit` made a no-op: red (POSIX) |
| `test_conformance_parts_placed_by_milestone__PLG_912` (WEAK) | `placement_problems(test_names, commands)`: a part-B test needs the `approve` command, a part-C test needs `privacy`; the test names are read through `repo_parse`; a planted-name test shows a part-C test before `privacy` exists is a problem | The planted-name cases inside the test (a part-C test with no `privacy` command): red when the rule is removed; no other fault planted |
| `test_cli_never_reads_plugin_options__CFG_055` | Two launches became `run_main` with `env` | The CLI reading `CLAUDE_PLUGIN_OPTION_DATA_HOME` as a data home: red (3) |
| `test_launcher_clears_conflicting_python_preference__PLG_032` and the data-home and uv-variable twins | Merged into one script test that checks every cleared variable | `UV_PYTHON_PREFERENCE`, `UV_NO_MANAGED_PYTHON` or `UV_FROZEN` left out of the launcher's `unset`: red (2 each); the `unset` moved after the data-home question: red (`[data_home]` only) |
| `test_runtime_lock_third_party_hashed_first_party_wheel_is_the_named_exception__PLG_032` | Deleted (a `lock_checks` test checks the same) | Hash check disabled in `lock_checks`: red (2); the first-party wheel held to the third-party rules: red (6) |
| `test_end_to_end_test_has_a_timeout_for_ci__PLG_032` (WEAK) | `test_end_to_end_test_outlasts_its_subprocess_limits__PLG_032` compares the test's `timeout` mark with the sum of the limits of the subprocess calls it makes | The e2e mark lowered to 60: red; `sum(limits)` replaced by `min` or `max`: `min` survived until a case of 2000 s against 600 + 1800 was added, then red; `max`: red |
| `test_fsync_dir_syncs_directory_on_posix__STO_140`, `test_fsync_dir_ignores_unsupported_filesystems__STO_140` (STO-140) | `..._syncs_the_directory_itself__...` records the inode flushed (the directory's own, not its parent's; nothing on Windows); `..._ignores_only_unsupported_filesystems__...` runs every errno of `durable._UNSUPPORTED` and then an `EIO`, which must propagate | `fsync_dir` syncing the parent: red; `EIO` swallowed: red |
| `test_extended_length_path__STO_014` | Runs on every system: on Windows the prefix is added and a path over 260 characters opens; elsewhere `long_path` is the identity and the path still opens | `long_path` adding the prefix off Windows: red (POSIX) |
| `test_locks.py` (1.0 s window, 5 s bound) | The 1.0 s release window is `wait_for` with a 30 s limit; the 5 s upper bound of the acquire timeout is 30 s and its lower bound (0.15 s) is the behaviour | `try_acquire` always False: red (6 tests) |
| `test_counter_probe.py` (STO-111) | Asserts the probe's own consistency (the reader read; a spread was seen exactly when a read was torn); the torn-read protocol is `test_vecfile.py` (Task 12) | The spread not recorded: red; reads not counted: red (the first needs a torn read in the run, which this machine produces; a run with none would not fail it) |

### tests/config

| Audit item | Change | Planted fault, result |
|---|---|---|
| `test_switch_keys_form__CFG_041` and `test_switch_names_round_trip__CFG_904` (MERGE) | One test, `test_switch_names_round_trip__CFG_904__CFG_041`, M0 map rows edited | `canonical_key` never quoting: red (20 tests) |
| `test_m1_specs_are_keyspecs__CFG_100` (WEAK) | Deleted; `test_every_registered_key_takes_effect_as_spec_12_says__CFG_007` reads the CFG-007 table of spec 12 and compares every registered key (M0 and M1), replacing `test_takes_effect_table__CFG_007` of `test_registry.py` which restated the implementation's prefix rules | a key given `takes_effect="call"` in the registry: red |
| `test_cli_ignores_toolsets_argument__CFG_055` (MERGE) | Deleted; `test_cli_settings__CFG_055` covers it | The CLI role taking `toolsets`: red (`test_cli_settings__CFG_055`) |
| `test_default_provider_passed_through_in_m0__CFG_057` (CFG-057) | `test_default_provider_follows_the_registry__CFG_057`: passes the value through while the key is unregistered and checks `CFG_ENV_INVALID` once it is; it reads the registry | The variable dropped: red; the registered branch (once `models.default_provider` exists) cannot run today |
| `test_usage_error_is_the_plg_usage_error__CFG_057` (WEAK) | Deleted (the code of a one-line class; the usage tests of `test_server.py` and `test_parser.py` show the wire code) | `UsageError` made with another code: red (14); `PLG_USAGE` retryable: red (`test_invalid_process_settings__CFG_057`) |
| `test_real_platform_defaults_are_used_when_not_passed` (WEAK) | `..._not_passed__STO_010`: `Path.home` patched to a temporary home, no platform or home passed, an empty environment; the data home must be this system's own default for that home, and the cache directory under it | the platform hard-coded to `linux`: red off Linux |
| `test_lapse_rule.py` (timing literals) | Values derived from `timing.LAPSE_FACTOR`, the registry defaults and `lapse_below_rule` / `heartbeat_above_rule` | the rule's factor 3 changed to 2: red (8); to 4: red (7) |
| `test_userfile.py` (CFG-030, CFG-032, timing) | The writes of `data.worker.lapse_s` are `data.worker.max_crash_resumes`; CFG-030 asserts that reading changes nothing (bytes, mtime, directory); the two CFG-032 credential tests are one | The loader creating the directory of a missing file: red; the loader rewriting the file: red (7); a credential-named key registered: red (`test_no_credential_written__CFG_032`); the half that a secret value never appears in an error was not given a fault |
| `test_registry.py` (timing, `_SNAKE`) | `timing.NEGATIVE_S`, `timing.RACE_LAPSE_S`; repository parses through `repo_parse` | Counts allowed below zero: red (2); the M0 keys writable at the corpus layer: red (3) |
| `test_takes_effect.py` | Timing from `timing.worker_overrides`; the heartbeat count is a `wait_for` for three further beats within three quarters of the new interval (20 s), so a loop that took the new heartbeat could beat at most once in the time allowed | the worker re-reading the heartbeat each beat: red (15 s) |
| `test_corpus_layer.py` | `test_default_registry_history_keys__CFG_038` merged into `test_settings_write_raises_epoch_for_affecting_keys__CFG_038`; `make_corpus` for every corpus | `affects_queries` always False: red |
| `test_resolver.py` mean bound | Already `serial` with its reason (RDM-223); no change | No change was made, so no fault |
| `test_relative_data_home.py` | The helper script's `main` runs in process (`_run_inline`) for 18 of 20 cases; two real `python -I` launches stay (default mode and `--hook`) | the helper accepting a relative path: red (10 tests); `~/x` expanding to the home alone: red (4) |
| `test_process.py` | `scan_environment_reads` uses `repo_parse.src_trees` | An environment read planted in `src`: red (`test_variable_set_is_closed__CFG_050`) |

### tests/api

| Audit item | Change | Planted fault, result |
|---|---|---|
| `test_success_outcome_shape__API_030` (MERGE) | Folded into the handler-context test (a call that raises no notice returns an empty notice tuple) | The outcome's `ok` inverted: red (20); the result altered: red (3) |
| `test_handler_context_has_engine_call_cfg_notices__API_030` (WEAK) | `..._carries_the_engine_call_config_and_notices__API_030`: a user file sets `data.tmp.max_age_hours` to 7, the handler must see 7; a notice the handler appends reaches the outcome | the context given no notices: red; given no configuration: red |
| `test_validation_order__API_017` (engine) | `test_corpus_is_resolved_before_the_owner_check__API_017` keeps the engine's half; the schema half is in `test_validate.py` | The corpus resolved after the owner check: red |
| `test_registry_factory_is_used__API_122` (WEAK) | `test_corpus_refs_resolve_through_the_registry_factory__API_122`: the factory's registry holds the corpus, a call names it, a second name is not found; the factory ran once and only when first needed | the engine ignoring `registry_factory`: red |
| `test_approval_store_can_be_replaced__PLG_313` (WEAK) | Deleted: it asserted the double it installed; the real path is `test_gated_call_without_confirmer_records_pending__PLG_313` | The deleted test was the only test of the seam (D-102 a), so it is back as `test_a_passed_approval_store_takes_the_pending_record__PLG_313` (it asserts what the call returns, not the double's calls); the given store ignored: red |
| `test_huge_number_through_the_engine_is_invalid_parameter__API_013`, `test_paged_handler_may_set_next_cursor__API_031` (MERGE) | Deleted: `test_validate.py` and `test_cursor.py` / the conformance chain cover them | `OverflowError` not caught in validation: red (4 in `test_validate.py`); a paged result losing `next_cursor`: red; a non-paged tool allowed `next_cursor`: red; a paged tool refused it: red (the conformance run) |
| `test_internal_error_keeps_serving__API_033`, `test_fixture_results_fit_their_result_schemas__API_031` (MERGE) | Deleted: `test_engine.test_internal_error_is_logged_and_serving_continues__API_033` and `test_harness.test_result_conformance__API_181` | `RagError` mapped to the internal error: red (4 envelope tests) |
| `test_common_codes_available_to_every_tool__API_033` | One engine per tool, a cell that names the code the handler raises (about 30 engines to 6) | as above |
| `test_unknown_toolset_exits_2__API_111` | One real launch; the variable and the unknown flag run `main(..., env=...)` in process | `main` returning 1 on a usage error: red (7 tests) |
| `test_names_snake_case_and_enums__API_010` (WEAK, `api/test_toolspec.py:25`) | The always-true `_SNAKE.match(value) or value` is gone: names of tools, parameters and result fields (fixture and production catalog) are snake_case, enumerated values are non-empty strings listed once (the master spelling is not always snake_case) | A result field `Echo`: red; a duplicate enum value: red |
| `test_fixture_commands_name_fixture_tools__API_010`, `test_input_schema_other_fixture_tools__API_011`, `test_input_schema_is_valid_json_schema__API_011` (MERGE) | Deleted; `test_input_schema_generated_from_table__API_011` compares every fixture tool with `EXPECTED_INPUT_SCHEMAS` (the conformance harness compares the same over the wire and runs `check_schema`) | A fixture command for a missing tool: red (`test_parser.py`); `additionalProperties` a string: red (`test_schema_conformance__API_180` and `test_input_schema_generated_from_table__API_011`) |
| `test_owner_checked_slug_returns_owner_code__API_013` (MERGE) | Its cases are in `test_owner_checked_parameters__API_018` (reserved ids, 49 characters, a good slug) | the owner check disabled: red |
| `test_one_of_group_with_default_none_given_uses_default__API_015` (MERGE) | Folded into `test_group_with_default_allows_none_and_forbids_two__API_015` | group check disabled: red (4) |
| `conformance/test_harness.py` reserved-fields test (MERGE) | Deleted; `test_envelope.test_reserved_fields__API_031` is stricter | A fixture tool declaring `job_id` in its result schema: red (`test_reserved_fields__API_031` and `test_result_conformance__API_181`) |
| STO-004 scan (`test_engine.py`) | through `repo_parse` | `import sqlite3` planted in `engine/session.py`: red |

### tests/ingest, tests/tiers

| Audit item | Change | Planted fault, result |
|---|---|---|
| `test_regeneration_result_exported__DAT_165` (WEAK) | A real regeneration: the result is a `Regeneration` (a public name), its id and status are the artifact's (`valid`), the artifact is searchable, the delta names the `embed` job | `Regeneration` carrying `stale`: red (5 tests) |
| `test_propagate.py` timing | `idle_exit_s=timing.IDLE_EXIT_S`; `FAST_LEASE` replaced by `timing.apply_timings` (election poll 1 instead of 2) | `IDLE_EXIT_S` 0, election poll 30 s and a lapse of 400 s all passed. The tests of this file do not depend on these values: a killed holder's lease is taken over through the operating-system lock, not the lapse (`test_history_job_skips_done_unit_after_real_crash__DAT_074` takes 0.4 s with a 400 s lapse). A value that is wrong for the lapse rule fails in `timing.apply_timings` (Task 8's tests). No test of this file can tell these values apart, and none claims to |
| `test_wanting_reads_vectors_through_the_protocol__TIR_026` (WEAK) | `test_wanting_is_what_the_vector_index_lacks__TIR_026`: the corpus has no embedding rows, so the answer can only come from the vector index of the context; a vector under another fingerprint does not count; the recorded-call assertion is gone | `wanting` left empty: red (2) |
| MST-040 scan, `source_ast` | through `repo_parse` | A SQL string planted in `ingest/__init__.py`: red |

### The cache helper (`tests/support/repo_parse.py`)

| Behaviour | Test | Planted fault, result |
|---|---|---|
| A file rewritten during the session is parsed again | `test_a_rewritten_file_is_parsed_again__RDM_224` | key on mtime and size (a rewrite of the same size within the clock's tick): red |
| A file is parsed once for every caller | `test_the_package_is_parsed_once_for_every_caller__RDM_224` | no cache: red |
| A file created during the session appears in the next listing and is parsed | `test_a_file_written_during_the_session_is_listed_and_parsed__RDM_224` | listing cached: red |
| `of_tree` sees a changed, added or removed file | `test_a_tree_result_follows_the_files_under_it__RDM_224` | digest ignoring content: red |
| `cached_on` follows its files | `test_a_function_cached_on_a_file_runs_again_when_the_file_changes__RDM_224` | key on the path: red |
| `spec_tables.section_lines` follows the spec text, and a caller may not change a shared result (it returns a copy) | `test_a_rewritten_spec_is_cut_again__RDM_224` | cache keyed on the path: red; returning the cached list: red |

The table above was corrected after review U4b-F8: it named five tests that do not exist. The
fifth test of the file, `test_support_modules_named_like_tests_hold_tests__RDM_100`, is the
rename check for `key_fixtures.py`, not a cache test.

## Red run (step 1)

Most of the work changes tests that already exist, and parts of it came before this report
was written, so the red runs are planted faults against the code at HEAD with this task's tests
(a scratch worktree at HEAD, `tests/` copied in, one text replacement, `PYTHONPATH` pointing at the
worktree's `src`; the worktree is removed). The repo_parse tests were written after the helper;
their red runs are the seven planted faults of the last table. Quoted results:

```
helper: relative accepted: exit 1; 10 failed, 10 passed in 0.40s
ctx.notices dropped: exit 1; 1 failed, 21 passed   test_handler_context_carries_the_engine_call_config_and_notices__API_030
factory ignored: exit 1; 1 failed, 21 passed       test_corpus_refs_resolve_through_the_registry_factory__API_122
RagError -> internal: exit 1; 4 failed, 6 passed   test_failure_envelope__API_032, test_common_codes_available_to_every_tool__API_033, ...
main returns 1 on usage: exit 1; 7 failed, 7 passed   test_unknown_toolset_exits_2__API_111, ...
heartbeat re-read: exit 1; 1 failed, 2 passed in 15.45s   test_takes_effect_restart_worker__CFG_919
wanting empty: exit 1; 2 failed                    test_wanting_is_what_the_vector_index_lacks__TIR_026, test_delta_jobs_embed_and_eager_only__TIR_026
Regeneration status stale: exit 1; 5 failed        test_regeneration_result_exported__DAT_165, ...
affects_queries False: exit 1; 1 failed            test_settings_write_raises_epoch_for_affecting_keys__CFG_038
lapse factor 2: exit 1; 8 failed; factor 4: exit 1; 7 failed   test_lapse_rule.py
try_acquire always False: exit 1; 6 failed         test_locks.py
canonical_key never quotes: exit 1; 20 failed      test_keys.py
```

## Guards and the tests that fail without them

| Guard or branch | Race or failure it covers | Test | Mutant that fails it |
|---|---|---|---|
| Cache keyed on the text of the file | A file rewritten during the session (U4b) | `test_a_rewritten_file_is_parsed_again__RDM_224` | key on mtime and size |
| File lists never cached | A file created during the session | `test_a_file_written_during_the_session_is_listed__RDM_224` | listing cached |
| `of_tree` keyed on a digest of names and bytes | A spec added, removed or edited by a test | `test_of_tree_follows_the_content_of_the_tree__RDM_224` | digest ignoring content |
| `_run_inline` replaces `os.environ` (monkeypatch restores it) | The in-process helper must not see the real environment | the 18 in-process helper tests | `monkeypatch.setattr(os, "environ", env)` removed from `_run_inline`: red (14) |
| Platform branch in `test_entry_raises_the_open_file_limit` | Windows has no `resource` | `test_entry_raises_the_open_file_limit_then_exits_with_main__STO_235` | `raise_open_file_limit()` removed from `cli/main.py`: red (POSIX); the Windows branch is not run here |
| `wait_for` three beats at the old interval | A worker that re-reads the heartbeat | `test_takes_effect_restart_worker__CFG_919` | heartbeat re-read |
| One engine per tool | Cost only | none needed | none |
| `fsync_dir` flushes the directory itself and passes only unsupported errors | STO-140 | `test_fsync_dir_syncs_the_directory_itself__STO_140`, `test_fsync_dir_ignores_only_unsupported_filesystems__STO_140` | the parent opened: red; every `OSError` swallowed: red |
| `long_path` is the identity off Windows | STO-014 | `test_extended_length_path__STO_014` | a prefix added on POSIX: red |
| CFG-007 table read from spec 12 | CFG-007 | `test_every_registered_key_takes_effect_as_spec_12_says__CFG_007` | `restart` changed to `call` on one key: red |

Two mutants of the first pass reported that they did not fail; the follow-up re-ran them:

- "Yes flags accepted": a `--yes`, `-y` or `--force-approve` flag added to the parser, whether
  it is ignored or approves, fails `test_no_yes_flag_and_dry_run_asks_nothing__PLG_313` (exit 3
  or a marker file, not 2). What the test cannot tell apart is a flag the parser refuses on
  purpose from an unknown flag: both exit 2. That is the specified behaviour (PLG-313 has no
  yes flag, and an unknown flag is a usage error), so no test can or should separate them.
- "Terminal available without a tty": `available()` without its tty check fails two tests
  (`test_available_needs_both_streams_to_be_terminals__PLG_313`,
  `test_windows_needs_a_console_handle__PLG_313__SEC_197`); `_is_tty` always true fails eight.
  The form I recorded as surviving is not in my notes, and I could not recover it; the two forms
  above are red. The real console check on Windows (`_is_console` against the NUL device) runs
  only on Windows (`test_null_device_is_not_a_terminal__PLG_313__SEC_197`); the POSIX run
  covers its decision logic with a patched `_is_console`. That audit item (the WEAK
  `test_windows_needs_a_console_handle`) is unchanged by this task, and open.

A mutant that swapped the `~` alone branch of the helper's `expand_home` is equivalent (the
general branch returns the same path); it is not counted.

## Error classes at boundaries

Task 13 adds no worker step, tool, job handler or hook. `_run_inline` is a test helper: an
`exit` inside the helper's `main` is read as its return code (the helper returns codes, it does
not raise); an exception from the helper fails the test.

## Commands and results

All on this Mac (Darwin), Python 3.13 unless noted. Other agents were editing the tree at the
same time, so the full runs include their uncommitted files.

| Command | Result |
|---|---|
| `uv run ruff check` | all checks passed (exit 0) |
| `uv run ruff format --check` | 276 files already formatted (exit 0) |
| `uv run python tests/tools/test_timing_scan.py` on the five timing files | no offenders (exit 0) |
| My directories (`tests/cli api config docs ingest model platform plugin tiers tools support`, `tests/test_milestone_scope.py`, `tests/test_project.py`) at `-n 8`, ten times | nine runs 1,013 passed; one run (run 7) failed `test_expiry_release_resumed_after_crash__DAT_077`, the flake below, fixed afterwards; twelve runs of that test at `-n 4` after the fix passed; the final run of the directories passed |
| The same directories on 3.12 (`uv run --isolated --python 3.12 pytest ...`) | 1,013 passed, exit 0 |
| `uv run python tools/test_budget.py` on the parallel run's JUnit file | 0 unmarked tests over the 2.0 s budget; the slowest test of mine is `test_takes_effect_restart_worker__CFG_919`, 3.6 s, marked `slow` |
| `uv run pytest` (whole suite) | 1,991 passed in 77 s, exit 0 |
| `uv run pytest --serial` | 7 passed, 1,994 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest` (whole suite) | 1,991 passed in 76 s, exit 0 |
| `uv run python tools/trace_check.py --milestone M0` | untested: 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested: 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase I1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested: 1 (RDM-225, as expected) |

Windows and Linux were not run; CI runs them.

## Deviations and assumptions

- `tests/support/config_fixtures.py` and `docs/plans/2026-11-20-m0-foundation.md` were edited
  (see "Files"); both kept and justified.
- The cache key is the text of the file, not its mtime: a read per call costs less than a parse and
  cannot be wrong (spec text: the cache must not hide a file a test writes; RDM-224 is the
  time-budget requirement the cost saving serves). Cached results are shared; callers must not
  change them, and `section_lines` returns a copy.
- Reading `tests/api/test_server.py`'s three stdio sessions as real handshake tests (the audit says
  keep), I did not make them module-scoped: one session per catalog would hold three child
  processes across tests; the saving was about 1 s.
- `test_resolver.py::test_warm_resolution_one_stat__CFG_353` was already `serial`; I left it.
- `test_ci_workflow.py` is edited only for cost; Task 14 rewrites it.
- The audit's "STO-111 torn read" is still recorded, not asserted; the protocol that makes a torn
  block harmless is tested by Task 12's `test_vecfile.py`.
- A baseline flake in an existing test, fixed at its cause:
  `tests/ingest/test_propagate.py::test_expiry_release_resumed_after_crash__DAT_077` failed
  twice under `-n 8`. It sorts the ledger by `event_id`; the failing output showed every event
  present but "expired" first. Cause, now reproduced in one process
  (`pytest -n 0 tests/model/test_ids.py::test_uuid7_version_and_order__MST_061
  tests/ingest/test_propagate.py::test_expiry_release_resumed_after_crash__DAT_077`:
  `['expired', 'added', 'superseded', 'original_purged']`): `test_uuid7_version_and_order__MST_061`
  moves the process-wide `uuid7` state to the year 2096 and never put it back, so every later
  `uuid7()` in that pytest worker produced ids at that time; the killed child process starts
  with a fresh state and real-clock ids, which sort before them. Whether the flake showed
  depended on which tests a worker had run. The fix is in `tests/model/test_ids.py` (the state
  is saved with `monkeypatch` and restored; `test_uuid7_state_is_restored_after_a_far_future_clock__MST_061`
  fails without that, and the DAT-077 test asserts the order again; corrected after review U4b-F5: that separate test depended on the worker and the order, and is folded into `test_uuid7_version_and_order__MST_061`, see `docs/plans/reports/m1-i1-fb-u4b.md`). No product code changed.
- DAT-077 and the ledger, read for the follow-up (`docs/specs/01-data-model-and-provenance.md`):
  DAT-077 says "an `original_purged` event follows the `expired` one", and section 2.2 gives the
  ledger event's `event_id` as a UUIDv7 and `at` as its timestamp, append-only. So the order
  `expired` then `original_purged` is specified; ordering the events of a version by `event_id`
  is how the code reads it (`ledger_events (source_id, event_id)` is the index, spec 02's table of the corpus tables). `at` is not an order: the test injects the clock for the expiry (`LATER`), and the purge
  is stamped by the real clock. The test asserts the order `added`, `superseded`, `expired`,
  `original_purged` by `event_id` (the first two are the lifecycle, not a stated rule of
  DAT-077). It passed with the cause removed; no product finding.

## Follow-up: planted faults for the rows that were not run

The coordinator asked for a planted fault for every changed test. About 75 faults were planted
in a scratch worktree at HEAD (removed afterwards), each with `tests/` copied in from this
tree. The results are in the per-item tables above. What the follow-up changed in tests:

| File | Change | Why |
|---|---|---|
| `tests/docs/test_policy.py` | `test_forbidden_list_matches_spec_row__TIR_280` compares the whole parenthesised list of the spec row, both ways | `IRCoT` reworded to `IRCoTX` in the spec row passed the substring test |
| `tests/plugin/test_launcher.py` | A planted case: a 2000 s mark against limits of 600 s and 1800 s | a check that compared with `min` of the limits passed |
| `tests/api/test_engine.py` | `test_a_passed_approval_store_takes_the_pending_record__PLG_313` (the seam's only test; the first pass had deleted it) | the given store ignored: no test failed |
| `tests/tools/test_lock_checks.py` | `test_a_locked_package_on_the_deny_list_is_a_problem__SEC_300`, `test_main_fails_a_locked_package_the_policy_denies__SEC_300` | the deny list was never applied by any test, in the deleted test or before it |
| `tests/model/test_ids.py` | The `uuid7` state is restored after the far-future clock test; a test that it is | the cause of the DAT-077 flake (below) |
| `tests/ingest/test_propagate.py` | `test_expiry_release_resumed_after_crash__DAT_077` asserts the ledger order again | DAT-077 states the order |

`tests/docs` is excluded from the project's `ruff check` by `extend-exclude = ["docs"]`, so
`uv run ruff check tests/docs` (a path argument) reports three style findings in
`test_roadmap_rules.py` that the repository's own check never sees; I left them.

## Proposed CH rows

| Files | Change | Why |
|---|---|---|
| `docs/plans/2026-11-20-m0-foundation.md` | Requirement-map rows CFG-041 and CFG-904 name `config/test_keys.py::test_switch_names_round_trip__CFG_904__CFG_041` | the two switch tests merged (I1 Task 13; RDM-203 needs a real test in each row) |
| `tests/support/config_fixtures.py` (test code, no CH row needed) | import path | rename of `tests/support/test_keys.py` |

## Declined or deferred

- Module-scoped stdio sessions in `test_server.py`: declined (above).
- A real Windows run of the platform branches: not available on this machine; the CI matrix runs
  them. Branches written: `test_entry_raises_the_open_file_limit...`, the durable tests, the
  extended-length path test, the pty tests (serial).
