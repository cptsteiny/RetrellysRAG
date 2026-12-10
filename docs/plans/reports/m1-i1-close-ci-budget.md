# M1 I1 close: CI time-budget report (RDM-224)

| | |
|---|---|
| Date | 2026-12-10 |
| Commit | `0f39665` (I1's closing commit) |
| Runs | Push run 48501767283 and hand-started run 48501946076, both green on all seven jobs; hand run 48501856096 cancelled by the second hand start (the `cancel-in-progress` probe, open question Q-13) |
| Budget | Linux, Python 3.13: 0 unmarked tests over 2.0 s; wall time 127.1 s (push run) and 129.8 s (hand run) against the 300 s limit |

## Job times (seconds)

| Job | Push run 48501767283 | Hand run 48501946076 |
|---|---|---|
| supply chain and trace | 17 | 14 |
| Linux 3.12 | 152 | 148 |
| Linux 3.13 | 147 | 147 |
| macOS 3.12 | 223 | 202 |
| macOS 3.13 | 133 | 196 |
| Windows 3.12 | 365 | 326 |
| Windows 3.13 | 343 | 297 |

At P1's end the suite took 10 min 26 s serial on the coordinator's machine; at I1's close it
takes about 72 s on 8 workers (2,138 tests, Python 3.13 and 3.12) and the serial pass 6 tests
in 2 to 3 s.

## Budget step output, push run 48501767283, Linux 3.13

```text
^[[36;1muv run python tools/test_budget.py junit.xml junit-serial.xml --total-limit 300^[[0m
  PYTHONUTF8: 1
SUITE config 5.4 s 209 tests
SUITE docs 31.9 s 619 tests
SUITE interfaces 8.9 s 214 tests
SUITE pipeline 5.2 s 123 tests
SUITE storage-core 22.6 s 797 tests
SUITE storage-process 341.4 s 184 tests
SLOW config 3.24 s tests.config.test_takes_effect::test_takes_effect_restart_worker__CFG_919
SLOW config 0.76 s tests.config.test_process::test_variable_set_is_closed__CFG_050
SLOW config 0.45 s tests.config.test_userfile::test_file_writes_conformance__CFG_911
SLOW config 0.13 s tests.config.test_resolver::test_default_and_user_layer_order__CFG_900
SLOW config 0.11 s tests.config.test_resolver::test_most_specific_layer_wins__CFG_001
SLOW config 0.05 s tests.config.test_resolver::test_warm_resolution_one_stat__CFG_353
SLOW config 0.04 s tests.config.test_corpus_layer::test_lexical_switch_write_discards_keyword_rebuild__STO_053
SLOW config 0.04 s tests.config.test_resolver::test_load_logging__CFG_354
SLOW config 0.03 s tests.config.test_relative_data_home::test_hook_reads_the_plugin_option_and_ignores_a_relative_one__STO_344
SLOW config 0.03 s tests.config.test_relative_data_home::test_launcher_helper_applies_the_relative_rules__STO_344
SLOW docs 4.83 s tests.tools.test_test_suites::test_worker_count_is_capped__RDM_223
SLOW docs 2.80 s tests.tools.test_test_budget::test_budget_counts_the_call_phase__RDM_224
SLOW docs 2.75 s tests.tools.test_test_suites::test_suite_option_selects_exactly_its_tests__RDM_222
SLOW docs 1.81 s tests.tools.test_test_suites::test_skip_guard_fails_on_each_kind_of_skip__RDM_102
SLOW docs 1.80 s tests.tools.test_test_suites::test_a_pass_with_nothing_selected_passes__RDM_223
SLOW docs 1.76 s tests.tools.test_test_suites::test_parallel_and_serial_runs_cover_every_test_once__RDM_223
SLOW docs 1.65 s tests.tools.test_test_suites::test_every_test_is_in_exactly_one_suite__RDM_222
SLOW docs 1.49 s tests.tools.test_test_suites::test_process_helpers_need_the_process_marker__RDM_222
SLOW docs 1.09 s tests.tools.test_test_suites::test_serial_runs_in_process__RDM_223
SLOW docs 1.07 s tests.tools.test_test_suites::test_unknown_directory_fails_collection__RDM_222
SLOW interfaces 1.59 s tests.api.test_server::test_toolsets_flag_starts_and_lists__API_111
SLOW interfaces 1.00 s tests.plugin.test_launcher::test_launcher_end_to_end__PLG_032__PLG_033
SLOW interfaces 0.85 s tests.api.test_server::test_unknown_toolset_exits_2__API_111
SLOW interfaces 0.79 s tests.cli.test_placement::test_conformance_parts_placed_by_milestone__PLG_912
SLOW interfaces 0.62 s tests.api.test_server::test_production_server_answers_tools_list_with_empty_catalog__API_111
SLOW interfaces 0.42 s tests.support.test_harness_platforms::test_harness_runs_unskipped_on_this_system__RDM_102
SLOW interfaces 0.24 s tests.cli.test_output::test_exit_codes_in_a_child_process__PLG_300
SLOW interfaces 0.23 s tests.api.test_envelope::test_notice_key_once_per_session_across_tools__API_036
SLOW interfaces 0.20 s tests.plugin.test_launcher::test_launcher_environment_directory__PLG_033
SLOW interfaces 0.20 s tests.plugin.test_launcher::test_launcher_cache_venv_from_data_home_variable__PLG_033__STO_011
SLOW pipeline 1.57 s tests.ingest.test_propagate::test_history_searchable_keeps_superseded_indexed__DAT_074
SLOW pipeline 1.21 s tests.ingest.test_propagate::test_history_turned_on_again_keeps_later_versions_searchable__DAT_074
SLOW pipeline 0.39 s tests.ingest.test_propagate::test_history_job_skips_done_unit_after_real_crash__DAT_074
SLOW pipeline 0.31 s tests.platform.test_locks::test_three_process_lock_race__STO_193
SLOW pipeline 0.28 s tests.ingest.test_propagate::test_expiry_release_resumed_after_crash__DAT_077
SLOW pipeline 0.27 s tests.platform.test_counter_probe::test_counter_write_visible_atomically_probe__STO_111
SLOW pipeline 0.27 s tests.platform.test_locks::test_acquire_times_out_and_try_acquire_is_idempotent__STO_193
SLOW pipeline 0.06 s tests.platform.test_locks::test_closing_other_handle_keeps_lock__STO_193
SLOW pipeline 0.06 s tests.platform.test_locks::test_lock_released_when_holder_dies__STO_193
SLOW pipeline 0.05 s tests.ingest.test_propagate::test_each_operation_raises_epoch_once__STO_151
SLOW storage-core 2.64 s tests.storage.test_vecfile::test_exact_search_equals_brute_force__STO_121
SLOW storage-core 1.20 s tests.storage.test_vecfile::test_capacity_fixed_and_next_generation_on_overflow__STO_112
SLOW storage-core 1.09 s tests.storage.test_registry::test_rediscover_corpora__STO_033
SLOW storage-core 0.92 s tests.storage.test_rebuild::test_keyword_rebuild_keeps_changes_between_units__STO_283__STO_093
SLOW storage-core 0.61 s tests.storage.test_purge_superseded_holder::test_recover_moved_busy_write_lock_touches_nothing__STO_143
SLOW storage-core 0.54 s tests.storage.test_sqlite::test_storage_error_logging__STO_289
SLOW storage-core 0.51 s tests.storage.test_corpus_store::test_only_declared_writes_are_exempt_from_the_bound__STO_051
SLOW storage-core 0.50 s tests.storage.test_querylog::test_buffered_write_retry_then_drop__STO_271
SLOW storage-core 0.50 s tests.storage.test_vecfile::test_matrix_float32_never_converted_per_query__STO_122
SLOW storage-core 0.42 s tests.storage.test_m1_schema::test_readonly_older_registry_answers_m0_reads__STO_034__STO_253
SLOW storage-process 20.34 s tests.storage.test_lease::test_three_process_race__STO_193
SLOW storage-process 18.07 s tests.storage.test_lease_os_lock_retry::test_step_5_holder_takes_the_lock_once_the_stalled_owner_dies__STO_342__STO_343
SLOW storage-process 11.49 s tests.storage.test_lease_os_lock_retry::test_released_row_takeover_also_retries_the_lock__STO_342__STO_343
SLOW storage-process 10.88 s tests.storage.test_worker::test_yield_makes_holder_release_and_stay_away__STO_191
SLOW storage-process 9.57 s tests.storage.test_lease_os_lock_retry::test_heartbeat_is_not_delayed_by_a_slow_hook__STO_343
SLOW storage-process 9.26 s tests.storage.test_lease_os_lock_retry::test_lock_try_error_keeps_the_heartbeat_and_retries__STO_111
SLOW storage-process 7.43 s tests.storage.test_vecfile::test_resumed_lock_owner_append_leaves_file_correct__STO_343__STO_195
SLOW storage-process 6.88 s tests.storage.test_epoch_guard_m1::test_two_busy_jobs_past_the_budget_alternate_until_the_busy_ends__STO_055__STO_191
SLOW storage-process 6.69 s tests.storage.test_worker::test_stalled_holder_stops_when_resumed__STO_195__MST_092
SLOW storage-process 6.66 s tests.storage.test_lease_released_at::test_step_5_rechecks_a_released_row__STO_342
0 unmarked tests over the 2.0 s budget
WALL TIME 127.1 s within the limit of 300.0 s
```
