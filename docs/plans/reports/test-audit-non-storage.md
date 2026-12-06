# Test audit: value and cost of the non-storage tests

Scope: everything under `tests/` except `tests/storage/`: `api`, `cli`, `config`, `docs`, `ingest`,
`model`, `platform`, `plugin`, `support`, `tiers`, `tools`, the top-level `tests/test_*.py` and
`tests/conftest.py`. Read-only audit by reading the code and the specs it cites. Nothing was run, so
every time figure below is a static estimate, not a measurement.

Counts are test functions. A parametrized function counts once; the parametrize expansion is given
in the Items column. 593 functions, about 940 collected items.

Value classes: KEEP (checks behaviour a spec states), MERGE (closely duplicates another test),
WEAK (passes with the requirement broken), VANITY (only ticks an ID). No test is pure VANITY. Every
WEAK one still has some value, so the reason is given for each.

## 1. Summary table

| Directory / file | Tests | Items | KEEP | MERGE | WEAK | VANITY | Main cost drivers | xdist risks |
|---|---|---|---|---|---|---|---|---|
| api/conformance/test_harness.py | 4 | 4 | 3 | 1 | 0 | 0 | in-memory MCP client, `asyncio.run`, about 35 calls, fresh sqlite registry per test | none |
| api/test_cursor.py | 4 | 4 | 4 | 0 | 0 | 0 | one engine and registry | none |
| api/test_engine.py | 21 | 26 | 14 | 4 | 3 | 0 | `make_engine` creates registry.db per test | none |
| api/test_envelope.py | 12 | 12 | 10 | 2 | 0 | 0 | `make_engine` per tool and code in loops (about 30 engines in one test) | none |
| api/test_server.py | 11 | 14 | 10 | 1 | 0 | 0 | 6 Python subprocesses importing `mcp` (3 `_run_main`, 3 stdio clients) | none (children use their own env) |
| api/test_toolspec.py | 7 | 7 | 2 | 4 | 1 | 0 | none | none |
| api/test_validate.py | 23 | about 50 | 21 | 2 | 0 | 0 | none (a few config snapshots) | none |
| cli/test_approval.py | 20 | about 41 | 14 | 5 | 1 | 0 | 6 `run_cli` subprocesses, 6 pty children, 60 s read deadlines | pty.fork inside a threaded worker; timing under load |
| cli/test_output.py | 11 | 18 | 7 | 3 | 1 | 0 | 5 `run_cli` subprocesses | none |
| cli/test_parity.py | 2 | 2 | 2 | 0 | 0 | 0 | none | none |
| cli/test_parser.py | 11 | 14 | 11 | 0 | 0 | 0 | engine per call, `Engine.call` spy | none |
| cli/test_placement.py | 3 | 3 | 2 | 0 | 1 | 0 | AST parse of every test file under tests/ (includes storage); 2 subprocesses | reads the whole test tree |
| config/test_corpus_layer.py | 25 | 35 | 24 | 1 | 0 | 0 | `env` fixture builds registry plus migrated corpus (about 15 tests) | process-global `set_lease_verifier` (restored in try/finally) |
| config/test_keys.py | 9 | about 50 | 8 | 1 | 0 | 0 | `master_switches()` runs the spec parse at collection, twice | none |
| config/test_keys_m1.py | 6 | 6 | 5 | 0 | 1 | 0 | re-parses spec 12, 02 and 01 | none |
| config/test_lapse_rule.py | 8 | 11 | 8 | 0 | 0 | 0 | config service files | none |
| config/test_process.py | 27 | 27 | 24 | 1 | 2 | 0 | AST scan of all `src/**.py` (CFG-050) | none |
| config/test_registry.py | 23 | 31 | 21 | 2 | 0 | 0 | five separate parses of spec 12, 02 and 01 | none |
| config/test_relative_data_home.py | 9 | 20 | 9 | 0 | 0 | 0 | 21 `python -I` subprocesses (12 in one parametrized test) | `monkeypatch.chdir` (restored) |
| config/test_resolver.py | 25 | 27 | 25 | 0 | 0 | 0 | 1000-iteration timing loop | wall-clock bound `mean_ms < 5`; patches `os.stat` and `socket.socket` process-wide |
| config/test_takes_effect.py | 3 | 3 | 3 | 0 | 0 | 0 | real worker thread, 4.5 s polling window plus start-up (about 6 to 8 s), marked slow | timing: needs at least 3 distinct heartbeats in 4.5 s |
| config/test_userfile.py | 15 | 15 | 13 | 1 | 1 | 0 | file IO | none |
| docs/test_policy.py | 7 | 14 | 4 | 2 | 1 | 0 | `_real_names()` twice; spec 04 re-read 8 times | none |
| docs/test_roadmap_rules.py | 14 | 14 | 12 | 0 | 2 | 0 | RDM-203 rows: per row two `rglob`s over tests/ plus an `ast.parse` of the target file (224 + 108 rows); `milestone_ids` over all specs 3 times | reads repo docs (static) |
| ingest/test_commit.py | 8 | 8 | 8 | 0 | 0 | 0 | `make_env`: registry plus migrated corpus per test | autouse resets the global lease verifier |
| ingest/test_propagate.py | 35 | 38 | 33 | 1 | 1 | 0 | same `env`; 2 slow tests with a child process kill plus a worker and `wait_for` (up to 20 to 90 s waits) | global lease verifier; kills process trees; timing |
| model/* | 41 | 41 | 38 | 1 | 2 | 0 | spec 01/02 parses | none |
| platform/test_counter_probe.py | 1 | 1 | 1 | 0 | 0 | 0 | 2 children, 100k rounds; also run again in CI with `-m probe` | CPU contention |
| platform/test_durable.py | 10 | 11 | 8 | 0 | 2 | 0 | monkeypatched (no real sleeps) | `random.seed(1)` leaks global state |
| platform/test_locks.py | 10 | 10 | 9 | 0 | 1 | 0 | 3-process race, 200 rounds, 4 more children | 1.0 s and 0.15 to 5 s time bounds |
| plugin/test_launcher.py | 22 | about 40 | 19 | 2 | 1 | 0 | about 35 bash plus fake-uv plus python launches; e2e (network, slow) builds a wheel | e2e writes `plugin/runtime/wheels` in the repo |
| tests/test_completion.py | 1 | 1 | 1 | 0 | 0 | 0 | 1 subprocess, deselected by default | none |
| tests/test_harness_platforms.py | 2 | 2 | 2 | 0 | 0 | 0 | re-runs all of `tests/api/conformance` and `tests/cli` in a nested pytest (up to 540 s) plus a second nested run | nested pytest; heavy; timing |
| tests/test_milestone_scope.py | 2 | 2 | 2 | 0 | 0 | 0 | spec 10 parse; `importlib.metadata` lookups | environment-dependent (installed extras) |
| tests/test_project.py | 1 | 1 | 1 | 0 | 0 | 0 | none | none |
| tiers/test_indexing.py | 15 | 15 | 14 | 0 | 1 | 0 | same `env` fixture | patches `builtins.open`, `io.open`, `os.open` inside one test (context-limited) |
| tools/test_ci_workflow.py | 6 | about 52 | 4 | 2 | 0 | 0 | `_mutations()` rebuilt for every parametrized item (cheap) | none |
| tools/test_doc_check.py | 13 | 13 | 13 | 0 | 0 | 0 | 6 small subprocesses in one test | none |
| tools/test_lock_checks.py | 31 | about 82 | 26 | 3 | 2 | 0 | `lock_checks.main([])` 3 to 5 times; `importlib.metadata` over the closure | none |
| tools/test_spec_check.py | 9 | 21 | 7 | 2 | 0 | 0 | `spec_check.check` on 1.4 MB of specs 4 times, 7 subprocesses each with `copytree` of the specs | none |
| tools/test_supply_chain.py | 36 | about 70 | 33 | 3 | 0 | 0 | `licence_scan.scan_environment` over the real environment 2 to 4 times; AST scans of `src` 5 times | none |
| tools/test_supply_chain_strict.py | 35 | about 117 | 32 | 1 | 2 | 0 | `licence_scan.main([])` again; many tiny parametrized cases | none |
| tools/test_trace_check.py | 15 | 15 | 14 | 0 | 1 | 0 | tmp trees, no subprocess | module-level mutable `_PLANT_DIR` (per process only) |
| tests/support/* | helpers | | | | | | `tests/support/test_keys.py` is a helper named like a test (see section 5) | |
| **Total** | **593** | **about 940** | **about 518** | **about 44** | **about 29** | **0** | | |

Rounded per-area totals of functions: api 82 (KEEP 64, MERGE 14, WEAK 4), cli 47 (36, 8, 3), config 150
(140, 6, 4), docs 21 (16, 2, 3), ingest 43 (41, 1, 1), model 41 (38, 1, 2), platform 21 (18, 0, 3),
plugin 22 (19, 2, 1), top-level 6 (6), tiers 15 (14, 0, 1), tools 145 (129, 11, 5).

## 2. Per-file findings (non-KEEP tests and notable cost or xdist items)

### tests/api

`conformance/test_harness.py`
- `test_reserved_fields_are_not_tool_fields__API_181` (172): MERGE. `test_envelope.test_reserved_fields__API_031` makes the same assertion over `FIXTURE_CATALOG`.
- `test_schema_conformance__API_180` (about line 60) is the strongest test in the area and is the one cost-heavy conformance test (about 35 MCP calls). Keep it.

`test_engine.py`
- 44 `test_success_outcome_shape__API_030`: MERGE. Every other engine test asserts `out.ok` and the result fields.
- 50 `test_handler_context_has_engine_call_cfg_notices__API_030`: WEAK. It asserts the identity of an object the test passed in and `cfg.get(...) == 24`. A broken engine that still passes the same attributes would pass.
- 70 `test_validation_order__API_017`: MERGE with `test_validate.py:272` and `test_envelope` (the same unknown-parameter-before-corpus assertion). The engine-level corpus-before-owner-check part is unique; keep that half in one place.
- 99 `test_registry_factory_is_used__API_122`: WEAK. It asserts that a factory the test supplied was called once. It never checks API-122 behaviour.
- 181 `test_approval_store_can_be_replaced__PLG_313`: WEAK. It asserts the mock the test installed (`calls[0][...]`). The real approval store path is covered by `test_gated_call_without_confirmer_records_pending`.
- 257 `test_huge_number_through_the_engine_is_invalid_parameter__API_013`: MERGE. `test_validate.py` parametrizes the same inputs (`10**400`) through `validate_params`; the engine only forwards the error.
- 289 `test_paged_handler_may_set_next_cursor__API_031`: MERGE. `test_cursor.py::test_paging_returns_every_row_once` and the conformance cursor chain cover it.

`test_envelope.py`
- 138 `test_internal_error_keeps_serving__API_033`: MERGE. `test_engine.test_internal_error_is_logged_and_serving_continues` and `test_harness` (`t_fail` with `crash`) cover it.
- 228 `test_fixture_results_fit_their_result_schemas__API_031`: MERGE. `test_harness.test_result_conformance__API_181` validates every tool result against the schema plus the reserved fields.
- `test_common_codes_available_to_every_tool__API_033` builds a new engine (new registry.db) per tool and code: about 30 engines in one test. Share one engine per tool.

`test_server.py`
- 117 `test_unknown_toolset_exits_2__API_111`: MERGE (cost). Three subprocess launches that import `mcp`, for behaviour `test_main_reports_usage_error_in_process` and `test_usage_error_does_not_echo_the_command_line` already show in-process (the three cases differ only by argument, variable or unknown flag). Keep one subprocess for the real `-m retrellysrag.mcp` exit code. About 2 s saved.
- `test_toolsets_flag_starts_and_lists` (2 stdio sessions) and `test_production_server_answers_tools_list_with_empty_catalog` (1) are real handshake tests. Keep. They could be one module-scoped stdio session per catalog.

`test_toolspec.py`
- 25 `test_names_snake_case_and_enums__API_010`: WEAK. `assert _SNAKE.match(value) or value` is always true for a non-empty enum value, so the enum half cannot fail. The name half only checks the test's own fixture catalog.
- 64 `test_fixture_commands_name_fixture_tools__API_010`: MERGE. `test_parser.test_command_for_every_tool_and_no_other__PLG_200` asserts the same set equality and more.
- 68 `test_input_schema_generated_from_table__API_011`, 99 `test_input_schema_other_fixture_tools__API_011`: MERGE. The same expected dictionaries are stored in `conformance/expected_schemas.py` and compared in `test_schema_conformance__API_180`. Compare once.
- 120 `test_input_schema_is_valid_json_schema__API_011`: MERGE. `test_schema_conformance__API_180` already calls `check_schema` on every tool.

`test_validate.py`
- 272 `test_validation_order__API_017`: MERGE (see engine).
- 287 `test_owner_checked_parameters__API_018`: MERGE with `test_owner_checked_slug_returns_owner_code__API_013` (same slug cases).
- 201 `test_one_of_group_with_default_none_given_uses_default__API_015`: MERGE with `test_group_with_default_allows_none_and_forbids_two__API_015` (the same group logic).

### tests/cli

`test_approval.py` (about 41 items; the costliest file here)
- 205 `..._answer_n_declines__PLG_905`, 215 `test_pseudo_terminal_empty_answer_declines__PLG_313`: MERGE. Each spawns a pty child (about 0.7 s) to prove a decline. `test_only_y_or_yes_approves` already proves the same answer parsing on fake streams for 12 inputs. One real-pty yes plus one real-pty no is enough.
- 223 `test_no_yes_flag_and_dry_run_asks_nothing__PLG_313`: MERGE (cost). Four `run_cli` subprocesses for argparse refusals and a dry run. In-process `run_main` produces the same exit codes and output.
- 237 `test_no_environment_variable_answers_yes__SEC_197`: KEEP in intent, but one subprocess for something `run_main(..., env=env)` shows in-process (the `env` mapping is exactly what the process reads: CFG-050).
- 183 `test_gated_without_terminal_records_pending__PLG_905`: MERGE with `test_output.test_pending_approval_names_the_command_to_run__PLG_311` and `test_engine.test_gated_call_without_confirmer_records_pending__PLG_313`. It is the only subprocess version.
- 552 `test_dry_flags_ask_nothing_at_a_terminal` (3 pty children): MERGE. Keep one flag under pty. The dry-run logic is flag-independent and `test_dry_run_asks_nothing_and_records_nothing` covers the engine.
- 447 `test_windows_needs_a_console_handle__PLG_313__SEC_197`: WEAK. It patches `_WINDOWS` and `_is_console` and asserts the result of the patched predicate. The real NUL behaviour is in `test_null_device_is_not_a_terminal`, which only bites on Windows.
- Cost: `PtyChild` uses `pty.fork()` while the pytest process holds pump threads from earlier tests (fork in a threaded process); `READ_TIMEOUT` is 60 s; heavy under load.

`test_output.py`
- 31 `test_exit_codes_in_a_child_process__PLG_300`: MERGE (cost). Five subprocesses repeating `test_exit_codes__PLG_300`. Reduce to one or two codes.
- 108 `test_pending_approval_names_the_command_to_run__PLG_311`: MERGE (see above).
- 158 `test_codes_zero_to_four_are_provoked_part_a__PLG_906`: MERGE with `test_exit_codes__PLG_300` (the same five commands).
- 172 `test_entry_raises_the_open_file_limit_then_exits_with_main__STO_235`: WEAK. It monkeypatches both `raise_open_file_limit` and `main` and checks the call order of the two stubs. It cannot catch a limit that is not actually raised. `tests/storage/test_maintenance.py` is the real STO-235 check.

`test_placement.py`
- 18 `test_conformance_parts_placed_by_milestone__PLG_912`: WEAK. It parses every test file and only asserts that no function name contains `part_b` or `part_c`. It passes whatever the test bodies do, and it re-parses the entire tests tree (about 100 files). The AST import scan next to it is the real PLG-912 check.
- `test_cli_never_reads_plugin_options__CFG_055` runs 2 subprocesses; both are `run_cli` and could be `run_main` with `env`.

### tests/config

- `test_keys.py` 43 `test_switch_keys_form__CFG_041`: MERGE with `test_switch_names_round_trip__CFG_904` (both loop the same switch list through `canonical_key` and `parse_key`).
- `test_keys_m1.py` 305 `test_m1_specs_are_keyspecs__CFG_100`: WEAK. `isinstance(spec, KeySpec)` over `M1_SPECS`; the type checker and `KeyRegistry` construction already fail on anything else.
- `test_process.py`
  - 426 `test_cli_ignores_toolsets_argument__CFG_055`: MERGE with `test_cli_settings__CFG_055` and `cli/test_parser.test_cli_ignores_toolsets__PLG_201`.
  - 468 `test_default_provider_passed_through_in_m0__CFG_057`: KEEP now but milestone-bound; it changes meaning when M1 registers the key.
  - 594 `test_usage_error_is_the_plg_usage_error__CFG_057`: WEAK. Asserts the constant code of a one-line class.
  - 602 `test_real_platform_defaults_are_used_when_not_passed`: WEAK. It passes an explicit `data_home`, so a broken platform default would not be seen. It asserts only that no exception occurs.
  - 263 `test_variable_set_is_closed__CFG_050` walks `src/**/*.py` (AST of about 80 files). A cache of parsed `src` trees would be shared with the six other AST scans (STO-004 engine/mcp, ingest SQL, MST-040, CLI placement, SEC-305, MST-143 and MOD-251).
- `test_registry.py`
  - 412 `test_registry_records_fields__CFG_100`: MERGE. Most asserts restate invariants that `KeySpec.__post_init__` already enforces and `test_registry_rejects_inconsistent_specs` plants.
  - 465 `test_takes_effect_table__CFG_007`: MERGE with the spec-driven check in `test_keys_m1.test_m1_keys_match_spec_12_rows__CFG_100` (`expected_takes_effect`). The prefix rules here duplicate the implementation rather than read spec 12.
  - Spec 12/02/01 parsed five times by `_spec_12_rows`, `_spec_02_rows`, `_spec_01_rows`, plus a second independent parser in `test_keys_m1.py`; neither is cached.
- `test_userfile.py`
  - 47 `test_no_credential_written__CFG_032`: MERGE with `test_no_key_can_hold_a_credential_value__CFG_032`.
  - 25 `test_file_read_never_executed__CFG_030`: WEAK. TOML cannot execute code; the test would pass with any parser. The assertion that reading creates nothing (no file, no directory) is the useful half.
- `test_corpus_layer.py` 383 `test_default_registry_history_keys__CFG_038`: MERGE with `test_settings_write_raises_epoch_for_affecting_keys__CFG_038`. The `env` fixture (registry plus migrated corpus per test, about 15 tests) is the cost driver.
- `test_resolver.py` 220 `test_warm_resolution_one_stat__CFG_353`: KEEP, but xdist risk: it asserts `mean_ms < 5` over 1000 loops and patches `os.stat` and `socket.socket` globally; heavy CPU contention can break the bound.
- `test_takes_effect.py` 46 `test_takes_effect_restart_worker__CFG_919` (slow): KEEP. It needs a live worker thread and counts at least 3 distinct heartbeats in a 4.5 s window; flaky risk under load.
- `test_relative_data_home.py`: 21 `python -I` subprocesses, 12 of them from one parametrized test that compares the helper script with `resolve_process_settings`. Cheap each (no package imports) but could be one subprocess per case group.

### tests/docs

- `test_policy.py`
  - 109 `test_ip_notice_present__MST_140`: WEAK. It is a phrase-existence check on `NOTICE` and the screening file. MST-140 has no other test. A reworded NOTICE that dropped the notice's intent would still pass if the strings stayed. Accept as the best available test, but treat it as a docs check.
  - 133 `test_registered_names_avoid_published_method_names__TIR_280`: MERGE with `test_feature_names_descriptive__MST_141` (the same `_real_names()` and the same `offending`).
  - 205 `test_forbidden_list_matches_spec_row__TIR_280` (8 items): MERGE. It compares the test's own copy of the forbidden list with the spec row; 8 reads of spec 04 for one comparison. Fold into one test.
- `test_roadmap_rules.py`
  - 175 `test_milestones_are_m0_to_m7__RDM_202`: WEAK. It compares the heading list with the literal `M0..M7`. A change to the milestone set means editing both, and the snapshot test (RDM-201) already hashes every section.
  - 388 `test_m0_order_of_work__RDM_210`: WEAK and brittle. It asserts exactly 17 spec rows, all `approved`, and the M0 plan Status string. The test is a snapshot of project status. It will fail the first time a spec returns to draft or an 18th spec is added, with no behaviour broken.
  - 226 `test_m0_plan_map_rows_name_real_tests_with_their_id__RDM_203` and 344 `test_complete_phase_plans_name_real_tests__RDM_203`: KEEP, genuine guards, but expensive. `map_row_problems` calls `pytest_files(tests_root)` (two `rglob`s over `tests/`) and `collectable_tests` (an `ast.parse` of the target file, 1600 lines for `test_propagate`) for every one of the 224 M0 rows and 108 P1 rows. That is about 330 tree walks and about 330 parses; cacheable to a single pass (about 3 s down to well under 0.3 s).
  - `spec_check.milestone_ids(specs, ...)` is called 3 times for the whole 1.4 MB spec tree here, plus 4 more times in `test_spec_check.py`.

### tests/ingest, tests/tiers

- `ingest/test_propagate.py` 1510 `test_regeneration_result_exported__DAT_165`: WEAK. It asserts `__all__` contains a name and that the attribute is the same object. A regeneration that returned garbage would pass.
- 350 `test_history_job_skips_done_unit_after_real_crash__DAT_074` and 669 `test_expiry_release_resumed_after_crash__DAT_077` (both slow): KEEP. Real child plus kill, with `wait_for` up to 20 and 90 s. They belong with the storage concurrency group.
- `test_ingest_reaches_storage_through_its_interfaces__MST_040` is a heuristic AST scan (only `.query`/`.execute` and SQL-looking strings). KEEP.
- `tiers/test_indexing.py` 696 `test_wanting_reads_vectors_through_the_protocol__TIR_026`: WEAK. It asserts which protocol methods a recording stub saw, which is implementation shape. (`test_changed_goes_through_remove_then_add__TIR_025` is the same pattern but states a spec ordering, so it stays.)
- Cost: every test builds a registry, a corpus and a migrated schema through `make_registry` and `SqliteCorpusStore.open` (about 70 tests across `ingest`, `tiers` and `config/test_corpus_layer`). A pre-migrated template copied per test would remove most of it.

### tests/model

- `test_errors.py` 156 `test_missing_format_value_does_not_crash__API_034`: WEAK. Asserts only that no exception occurs and the message is truthy.
- 160 `test_hints_name_the_next_step__API_034`: WEAK. Three substring checks on constant hint text plus `d.hint.strip()`; it catches an empty hint, not a wrong one.
- 151 `test_message_is_cut_to_300_characters__API_034`: MERGE with `test_catalog_messages_short_and_pathless` and the wire-cut test in `test_envelope`.
- `test_storage_codes_match_spec_table__STO_287` hard-codes `len(table) == 24`; a spec edit that adds a code needs a test edit. Accept as a drift alarm.
- `test_data.py` is a good spec-driven design (parses spec 01 and 02, with a not-vacuous companion). Hard-coded spot checks (26 fields, 10 date kinds) are change detectors.

### tests/platform

- `test_durable.py`
  - 96 `test_fsync_dir_syncs_directory_on_posix__STO_140`: WEAK. It asserts that a function the test replaced was called once.
  - 110 `test_fsync_dir_ignores_unsupported_filesystems__STO_140`: WEAK. It asserts only "no exception".
  - Others (`full_fsync_command_used`, `falls_back`, `other_errors_propagate`, the replace-retry tests) assert recorded calls on fakes, but that is the only way to test fsync and sharing-error policy; KEEP. Real sleeps are monkeypatched (`_sleep`), so the file is fast. `random.seed(1)` mutates global state; use a local `random.Random`.
- `test_locks.py` 194 `test_extended_length_path__STO_014`: WEAK on macOS and Linux (asserts identity of `long_path`); real only on Windows. Race and holder tests (`3 processes x 200 rounds`, `lock_released_when_holder_dies` with a 1.0 s bound) are real but time-bound; they gain margin if the 1.0 s bound is a `wait_for` with 20 s.
- `test_counter_probe.py`: marked `probe` but not deselected by default, so it runs in the default session and again in CI (`-m probe`). 2 children and 100k rounds. The only STO-111 assertion is "no 8-byte counter garbled"; the torn-read claim is recorded, not asserted.

### tests/plugin

- 233 `test_runtime_lock_third_party_hashed_first_party_wheel_is_the_named_exception__PLG_032`: MERGE with the `lock_checks` tests (`test_first_party_wheel_has_no_hash_and_is_a_named_exception__SEC_300`, `check_hashes` on the runtime lock).
- 136 `test_launcher_clears_conflicting_python_preference__PLG_032` and `test_launcher_data_home_path_clears_python_preference`, `..._clears_uv_variables...`: MERGE candidates, three scripts to prove "UV_PYTHON_PREFERENCE is removed", each a bash plus fake-uv launch.
- 608 `test_end_to_end_test_has_a_timeout_for_ci__PLG_032`: WEAK. It guards a marker constant of another test (`>= 2400`), not behaviour. Keep as a cheap CI guard or fold it into a conftest check.
- 566 `test_launcher_end_to_end__PLG_032__PLG_033` (slow, network): `uv build --wheel` into `plugin/runtime/wheels` (a repo path shared by all workers) and a full environment install. Excluded locally by `-m 'not network'`, but CI's `-m "not manual"` runs it. It must stay out of xdist and out of default runs.
- Cost: about 35 launches of bash, then the fake uv, then python. Each launch is 3 processes.

### tests/ top level

- `test_harness_platforms.py` `test_harness_runs_unskipped_on_this_system__RDM_102` (38): KEEP in intent, but it re-runs all of `tests/api/conformance` and `tests/cli` (about 70 items plus 19 subprocess launches and the pty tests) in a nested pytest with a 540 s limit. The default session already ran these tests once. This is the largest single duplicate cost in the non-storage suite (an estimated 15 to 30 s of the default run). A conftest hook (`pytest_runtest_logreport` or `pytest_sessionfinish`) that fails the session when any test under those two paths skipped gives the same guard with no second run. The planted-skip test also launches a nested pytest (about 1 s).
- `test_milestone_scope.py`: KEEP; maintenance burden. `M0_KEYS` is copied here, in `test_registry.py` and (for M1) in `test_keys_m1.py::P1_KEYS`. Each M1 task adds a key to `M1_KEYS` here by hand. `installed_extra_packages()` fails if a developer installs `torch` or `spacy` into the project venv (environment dependent).
- `test_project.py`: KEEP, but the `exclude-newer` equals refresh date minus 7 days check duplicates `lock_checks.test_cutoff_is_seven_days_before_the_refresh_date__SEC_303`.
- `test_completion.py`: KEEP; `completion` marker, deselected by default.

### tests/tools

- `test_ci_workflow.py`
  - 285 `test_ci_trace_check_has_no_report_only__RDM_105` and 294 `test_ci_install_is_locked_and_wheels_only__SEC_300`: MERGE. `workflow_problems` compares every `run:` line of both jobs with exact strings and refuses `--report-only`, so both are subsumed.
  - The 45-item mutation parametrization is cheap; every item calls `_mutations()` (rebuilds all variants, about 45 string replaces) which is wasted work but still milliseconds.
  - `test_supply_chain_strict.test_ci_systems_are_the_workflow_matrix__SEC_301` parses the same workflow again with a regex.
- `test_lock_checks.py`
  - 182 `test_main_enforces_the_cutoff_age_on_the_repository__SEC_303`, 351 `test_lock_main_checks_both_locks_by_default__SEC_300`: MERGE with `test_lock_main_exit_code_on_the_repository__SEC_300` (all three call `lock_checks.main([])` and assert `== 0` plus a substring). Run once per module in a fixture and assert on the captured output.
  - 485 `test_runtime_lock_cutoff_and_deny_list__SEC_303__SEC_300`: MERGE with the above (every check it calls is in `main`).
  - 194 `test_refresh_procedure_is_documented__SEC_303` and 494 `test_refresh_procedure_covers_the_runtime_lock__SEC_303__PLG_032`: WEAK. They check that phrases (`uv lock --upgrade`, `plugin/runtime/uv.lock`, `first-party wheel`) exist in `supply-chain/README.md`. A README that has the words but a wrong procedure would pass. (Part of the second test, the `Lock refresh date:` regex, is real because other code reads it.)
  - 64 `test_runtime_closure_permissive__MOD_253`: KEEP but environment-dependent (it reads the installed distributions through `importlib.metadata` and silently skips packages not installed).
- `test_spec_check.py`
  - 59 `test_gap_message_names_the_number__RDM_002` and 118 `test_every_defined_id_is_placed__RDM_200`: MERGE. Both are one extra fixture assertion on a report that `test_every_prefix_partitions` and `test_spec_check_passes_on_repository` already produce.
  - 100 and 106 `test_output_identical_to_spec_script__RDM_006` (6 plus 1 items): KEEP; cost: each runs the reference script from spec 16 in a subprocess after a `copytree` of the fixture (the repository case copies 1.4 MB of specs). 7 subprocesses.
  - `spec_check.check(ROOT/docs/specs)` runs 4 times plus once through `main` plus once in the subprocess.
- `test_supply_chain.py`
  - 814 `test_register_on_the_repository_is_fully_reviewed__SEC_302`: MERGE. It is `register_check.main([]) == 0`, the same call as `test_register_covers_direct_dependencies__SEC_302`.
  - 787 `test_licence_scan_locked_names_cover_both_locks__SEC_301` (ends with `licence_scan.main([]) == 0`): MERGE with `test_licence_scan_main_exit_codes__SEC_301` and `strict::test_repository_locks_pass_the_licence_scan__SEC_301` (497). Three runs of `licence_scan.main([])` and two of `scan_environment` (the second in `test_environment_passes_licence_scan__MST_022` at 120) each scan every installed distribution. One module fixture would do.
  - 101 `test_policy_lists_match_the_specs__...`: KEEP (the deny list assertions are the requirement), but the exact `allow` set equality is a change detector for `policy.toml`.
  - Several `SEC_305` and `MST_143` AST scans of `src/` (five per module run) share no cache.
- `test_supply_chain_strict.py`
  - 587 `test_readme_names_plg_168_and_the_new_lists__SEC_300__PLG_168`: WEAK. Phrase check on `supply-chain/README.md` (`PLG-168`, `[advisory_ignore]`, `expires`, `reviewed`).
  - 489 `test_repository_policy_lists_the_emscripten_package__SEC_301`: WEAK/brittle. It hard-codes the package name `httpx2-jsfetch` and asserts `set(policy["licence_unscanned"]) == {"httpx2-jsfetch"}`. It fails on a legitimate lock refresh and proves nothing about the scan.
  - 392 `test_real_locks_install_everything_but_the_emscripten_package__SEC_301`: KEEP (behaviour on the real lock) but the same hard-coded name.
  - 497 `test_repository_locks_pass_the_licence_scan__SEC_301`: MERGE (above).
- `test_trace_check.py` 75 `test_trace_check_lists_ids_in_sorted_order__RDM_100`: WEAK. The fixture has one untested ID, so unsorted output would still pass.

### tests/support (helpers, not tests)

- `tests/support/test_keys.py` is a helper module matched by `test_*.py`. pytest imports it as a test module, and `trace_check.pytest_files` and `test_placement` both walk it as a test file. Rename (for example `key_fixtures.py`).
- `tests/docs`, `model`, `platform`, `tools` and `storage` have no `__init__.py`. Test basenames in those directories must stay unique across the tree (`prepend` import mode). A new `tests/tools/test_registry.py` would clash with `tests/storage/test_registry.py`.

## 3. Requirements whose only test is weak

| Requirement | Only test | Why weak |
|---|---|---|
| MST-140 | `docs/test_policy.py::test_ip_notice_present__MST_140` | Phrase-existence check on NOTICE; the requirement is a document, so this is the best available test, but it fails nothing if the notice is wrong. |
| RDM-202 | `docs/test_roadmap_rules.py::test_milestones_are_m0_to_m7` | Compares headings to a constant. |
| RDM-210 | `docs/test_roadmap_rules.py::test_m0_order_of_work` | Status snapshot; brittle. |
| CFG-030 (read half) | `config/test_userfile.py::test_file_read_never_executed` | The "executed" half cannot fail (TOML is data); the "creates nothing" half is real. |
| STO-235 (CLI half) | `cli/test_output.py::test_entry_raises_the_open_file_limit_...` | Mock order only; the storage-side maintenance test is the real one. |
| STO-111 | `platform/test_counter_probe.py` | Records the torn-read result and asserts only the 8-byte invariants. |

PLG-912 has a weak test and a real AST test, so it is covered. SEC-303 has two doc-phrase tests plus real tests, so it is covered.

## 4. Top recommendations

1. Replace the nested pytest in `tests/test_harness_platforms.py` (RDM-102) with a conftest hook that records a skip under `tests/cli` and `tests/api/conformance` and fails the session. Saves the full re-run of conformance plus CLI (an estimated 15 to 30 s of CPU) and removes the 540 s nested run, and the planted-skip test can run the same hook against a tiny in-process `pytester` case.
2. Cut subprocess launches in CLI and API tests from about 31 to about 8. Use `run_main(..., env=...)` for exit codes, flag refusals and env-variable tests. Keep one real subprocess exit-code test, one real pty approve, one real pty decline, one real `-m retrellysrag.mcp` exit code, and the stdio handshakes. About 10 to 20 s saved.
3. Cache the static parses at session scope: the spec tables (`spec_tables.section_lines`), `spec_check.check`/`milestone_ids`, `trace_check.pytest_files` and `collectable_tests` per path, and the parsed ASTs of `src/**`. This removes the O(rows x tree) work in RDM-203 (about 330 tree walks and file parses) and the 7 repeated spec parses.
4. Run each repo-wide gate once. `licence_scan.main([])` (3 runs), `lock_checks.main([])` (3 to 5), `register_check.main([])` (2), `scan_environment` (2 to 3) become module or session fixtures; delete the duplicate tests (section 2).
5. Add a pre-migrated corpus template: build one data home with a migrated `corpus.db` and registry once per session and `copytree` it into `tmp_path` for `env`. About 70 tests (ingest, tiers, config/corpus_layer) each pay the schema migration cost today.
6. Delete or fold the WEAK and MERGE tests (about 73). The list in section 2 removes the duplicated assertions without losing a requirement ID (every ID listed still has a stronger test).
7. Remove brittle change detectors that fail on legitimate refreshes: `test_m0_order_of_work`, `test_milestones_are_m0_to_m7`, `test_repository_policy_lists_the_emscripten_package`, the hard-coded `len(...) == 44/24/26/17` counts.
8. One source of truth for key lists: move `M0_KEYS`, `P1_KEYS` and `M1_KEYS` out of `test_milestone_scope.py`, `test_registry.py` and `test_keys_m1.py` into `tests/support/spec_tables.py` (or derive them from `keys_m0`/`keys_m1`), and merge the two spec-12 parsers.
9. Make timing tests condition-based: `test_locks` 1.0 s window, `test_takes_effect` heartbeats, `test_resolver` `mean_ms < 5`.
10. Housekeeping: rename `tests/support/test_keys.py`; add `__init__.py` to `docs`, `model`, `platform`, `tools`; use `random.Random(1)` in `test_durable.py`; mark `probe` tests slow and run them only in the probe CI step.

## 5. Fixture-scope and helper changes that would cut cost

| Change | Where | Effect |
|---|---|---|
| Session-scoped cache of spec tables (`functools.cache` on `section_lines`/`table_rows`, or a `specs` fixture returning parsed sections) | `tests/support/spec_tables.py`; used by `config/test_registry.py`, `config/test_keys_m1.py`, `config/test_process.py`, `model/test_data.py`, `test_milestone_scope.py`, `docs/test_policy.py` | spec 12/02/01/10 parsed once rather than about 15 times |
| Session fixture `spec_report = spec_check.check(specs)` and `milestone_ids` per milestone | `tools/test_spec_check.py`, `docs/test_roadmap_rules.py` | removes about 7 whole-spec parses |
| Per-path cache in `trace_check.collectable_tests` and one `pytest_files(tests_root)` result per call of `map_row_problems` | `tools/trace_check.py` (small change in the tool), `docs/test_roadmap_rules.py` | RDM-203 rows go from O(rows x tree) to O(files) |
| Session cache of parsed `src/**.py` ASTs (a `src_trees` fixture) | CFG-050 scan (`config/test_process.py`), `api/test_engine.py` (STO-004), `ingest` (MST-040), `cli/test_placement.py`, `tiers/test_indexing.py`, `tools/test_supply_chain.py` (5 scans) | one parse of `src/` instead of 9 |
| Module fixture `licence_main_output`, `lock_main_output`, `register_main_output` that run each gate once | `tools/test_supply_chain*.py`, `tools/test_lock_checks.py` | removes 8 to 10 whole-environment scans |
| Session fixture `installed_licence_findings` for `scan_environment` | same | one scan of all distributions |
| Session `migrated_corpus_template` plus `copytree` per test (`env`) | `tests/support/maint_fixtures.py`, `ingest`, `tiers`, `config/test_corpus_layer.py` | removes about 70 migrations |
| One engine per tool (or per module) in loops | `api/test_envelope.py::test_common_codes_available_to_every_tool__API_033` | about 30 engine creations down to 1 |
| Module-scoped stdio client or one subprocess per catalog | `api/test_server.py` | 6 imports of `mcp` down to 2 or 3 |
| Replace `run_cli` with `run_main(env=...)` except 2 to 3 real-process tests | `cli/test_approval.py`, `cli/test_output.py`, `cli/test_placement.py` | about 12 launches fewer |
| Compute `_mutations()` once at module import (a module constant) | `tools/test_ci_workflow.py` | minor |
| `wait_for` instead of fixed windows | `platform/test_locks.py`, `config/test_takes_effect.py` | fewer flaky failures under xdist |

## 6. Suggested capability suites

Mark by path from `conftest.py` (`pytest_collection_modifyitems`, no test edits) so a developer can run one suite. Dependencies are the `src/retrellysrag` packages each suite exercises.

| Suite (marker) | Paths | Src packages | Other dependencies | Cost class |
|---|---|---|---|---|
| `docs_tools` | `tests/docs`, `tests/tools`, `tests/test_milestone_scope.py`, `tests/test_project.py`, `tests/test_completion.py` (marker `completion`) | `config.registry`, `mcp.catalog`, `mcp.toolspec`, `storage.protocols`, `model.errors` (policy scans); the rest read `tools/`, `docs/`, `uv.lock`, `plugin/runtime`, `.github`, and the installed environment | repo working tree; no storage | static, about 1 to 4 s after caching; `spec_check` subprocesses |
| `model_config_pure` | `tests/model`, `tests/config` (except `test_corpus_layer`, `test_takes_effect`, the `SqliteRegistry` parts of `test_relative_data_home`) | `model`, `config` | spec tables | fast |
| `config_storage` | `tests/config/test_corpus_layer.py`, `test_takes_effect.py` (slow), `test_relative_data_home.py` | `config`, `storage.registry`, `storage.corpus`, `storage.sqlite`, `storage.jobs`, `storage.worker` | corpus template fixture | medium; one slow test |
| `api_engine` | `tests/api` | `mcp`, `engine`, `model`, `config`, `storage.registry`; `mcp` SDK | fixture tools | medium; 6 subprocesses in `test_server.py` |
| `cli` | `tests/cli`, `tests/test_harness_platforms.py` | `cli`, `engine`, `mcp.catalog`, `storage.registry` | subprocesses and pty, `pywinpty` on Windows | slow now; `cli_proc` marker for the real-process tests |
| `platform` | `tests/platform` | `storage.oslock`, `storage.durable` | child processes via `tests/support/procs.py`; `probe` marker | OS-specific, timing-sensitive |
| `plugin` | `tests/plugin` | `config.process` (via the data-home script) | bash, fake uv; e2e needs the network and `uv` | medium; e2e marked `network` |
| `ingest_tiers` | `tests/ingest`, `tests/tiers` | `ingest`, `tiers` (indexing), `storage.corpus`, `storage.keyword`, `storage.vectors`, `storage.jobs`, `storage.worker`, `storage.originals` | corpus template; two slow crash tests belong with `storage_concurrency` | medium to slow |
| `storage_core`, `storage_concurrency` | `tests/storage` (not audited here) | `storage.*` | `tests/support/procs.py`, `lease_holder`, `vec_writer` | the two `ingest` crash tests (`test_propagate.py:350`, `:669`) should carry the `storage_concurrency` marker |

Run order for a fast loop: `model_config_pure`, `api_engine`, `ingest_tiers`, then the slow suites; `docs_tools` is independent and can run on every spec change. The `cli` and `platform` suites should be the xdist-excluded group (`-p no:xdist` or `--dist loadgroup` with a group name) because of pty, process-tree kills and 1 s time bounds.

## 7. xdist risk summary

Safe: none of the audited files binds a fixed port, mutates `os.environ`, writes outside `tmp_path` (except the network e2e wheel build), or depends on test order. Every test that needs a data home uses the `data_home` fixture over `tmp_path`.

Process-global state that needs care:
- `set_lease_verifier` and `set_lease_lost_handler` (module globals in `storage.corpus`): reset by an autouse fixture in `ingest` and `tiers`; set and restored in a try/finally in `config/test_corpus_layer.py:872-903`; set unconditionally in `tests/support/vec_writer.py` (children only).
- `monkeypatch.chdir` in `test_relative_data_home.py` (restored); `sys.path.insert` at import in five tools test files (idempotent); `random.seed(1)` in `test_durable.py:206` (unrestored global).
- `builtins.open`, `io.open`, `os.open` and `pathlib.Path.*` patched inside one `monkeypatch.context()` in `tiers/test_indexing.py:456`; `os.stat` and `socket.socket` patched for the whole body of `config/test_resolver.py:220`.
- `_PLANT_DIR` module-level list in `tools/test_trace_check.py` (single process; safe).

Whole-tree or whole-session inspection (all static file reads, so xdist-safe but order-independent only because they read files, not session state): `cli/test_placement.py` (every test file), `docs/test_roadmap_rules.py` (plans plus the tests tree), `tests/test_completion.py` (`trace_check` over the tests tree), `tools/trace_check.py` itself. `tests/test_harness_platforms.py` runs a nested pytest in the repo root, which competes for CPU and the `/tmp/pytest-of-*` numbering with the outer workers.

Timing and process hazards (move to a non-parallel group): `cli/test_approval.py` pty tests (60 s deadlines, `pty.fork` in a threaded process), `platform/test_locks.py` (1.0 s release window, 0.15 to 5 s acquire bound), `config/test_takes_effect.py` (heartbeat count), `config/test_resolver.py` (`mean_ms < 5`), `platform/test_counter_probe.py` (100k-round CPU load), `ingest/test_propagate.py` slow tests (process-tree kills plus lease timing), and `plugin/test_launcher.py` e2e (writes `plugin/runtime/wheels`).
