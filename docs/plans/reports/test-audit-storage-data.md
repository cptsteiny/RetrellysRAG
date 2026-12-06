# Test audit: storage data tests (value, cost, xdist safety)

Scope: 22 files under `tests/storage/` (listed below), the `tests/support/` helpers they use,
and the `src/retrellysrag/storage/` code under test where needed. Read-only audit: no test was
run, nothing was edited except this report. Cost figures are static estimates from reading
the code (no measurements); treat them as ranks, not seconds.

Traceability note: requirement IDs are carried in the test name (`..__STO_150`), not in
`@pytest.mark.req`. Counts are test functions; parametrization adds cases (see "Parametrized
cases" below). `test_protocols.py` also inherits about 86 contract-suite tests from
`tests/storage/contracts/` (not counted in the table; see per-file notes).

## Summary table

| File | Tests | KEEP | MERGE | WEAK | VANITY | Main cost drivers | xdist risks |
|---|---|---|---|---|---|---|---|
| test_vecfile.py | 45 | 44 | 1 | 0 | 0 | 6 lease-process tests (3 s lapse, child processes, `wait_for` up to 30 s); 100k-row insert loop (STO-122); 750 brute-force searches over 3,000 rows (STO-121); 100k-append probe with 2 children (the one `slow` test); 4,096-row and 5,850-chunk seeding | Timing-sensitive under load: `took < 0.5` no-wait search (line ~1337), lapse/heartbeat 1 s/3 s, bare `wait(0.5)`/`wait(1.0)` negative waits |
| test_rebuild.py | 26 | 25 | 1 | 0 | 0 | 3,500-chunk seed through the real commit path (STO-283); 2,000 chunks plus embeddings (STO-284); in-process worker with `idle_exit_s` 1 to 3 s; `time.sleep(2.0)` and `time.sleep(3.0)`; one child process; 4 corpora in one test | Heartbeat 1 s / lapse 3 s worker threads; process-global `os.unlink/os.replace` patches (WriteLockProbe) are per-process only; direct `rebuild_module._unit_rows = spy` assignment restored in `finally` |
| test_m1_schema.py | 26 | 25 | 1 | 0 | 0 | About 15 fresh migrated DBs via `open_db`; 3 subprocess uses (`Popen`, `subprocess.run`, `lock_proc` child); `shutil.copytree`/digests | `os.umask` changed (restored in `finally`); otherwise tmp_path only |
| test_schema.py | 16 | 11 | 2 | 3 | 0 | About 15 fresh migrated DBs; `test_each_migration_has_upgrade_test` (x3 kinds) re-runs each registered upgrade check | none |
| test_migrate.py | 22 | 21 | 1 | 0 | 0 | 2 child processes with `0.3 s` per-script delay; 1 killed child; many small migrations from fixture scripts; backups copied | none |
| test_keyword.py | 25 | 24 | 1 | 0 | 0 | A fresh corpus per parametrized case (14 splitting cases need none; 10 + 6 + 6 + 8 cases each build a corpus); 2,000-term and 5,000-paren expressions | none |
| test_chunks.py | 23 | 22 | 1 | 0 | 0 | Fresh corpus per test; 1,203-chunk upsert loop | none |
| test_documents.py | 17 | 15 | 1 | 1 | 0 | Fresh corpus per test | none |
| test_artifacts.py | 23 | 21 | 1 | 1 | 0 | Fresh corpus per test; 1,000-link test; 40,000-input `dependents` call | none |
| test_embeddings.py | 14 | 13 | 0 | 1 | 0 | Fresh corpus per test; second corpus in STO-100 test | none |
| test_notice.py | 15 | 13 | 0 | 2 | 0 | Registry + corpus + worker lease with heartbeat threads per test; 1 child process (STO-153); 0.05 s poll loops (`_wait_closed`); `copytree` of corpora | `threading.active_count() == threads_before` (line ~141) can be disturbed by daemon threads left by earlier tests in the same worker |
| test_protocols.py | 10 (+ about 86 inherited contract tests) | 6 | 3 | 1 | 0 | 14 Python subprocesses in one test (STO import check); each contract test builds its own data home, registry, corpus; vector contract runs twice (float16/float32) | none |
| test_usage.py | 13 | 12 | 0 | 0 | 1 | `seed_everything` (chunks, FTS rows, 50 vectors, 2 rebuilds, originals) run by 2 tests; 200 write commits + 200+ reads in a thread test (STO-302) | thread + SQLite writer timing; otherwise tmp_path only |
| test_paths.py | 29 (about 60 cases) | 20 | 3 | 5 | 1 | cheap (no DB); 10 + 8 + 5 + N parametrized cases | `test_this_system_temp_is_known_local` depends on the runner's file-system type (see below) |
| test_sqlite.py | 15 (about 18 cases) | 13 | 2 | 0 | 0 | a few real 50 ms to 250 ms busy waits; `time.sleep(0.05)` | none |
| test_originals.py | 14 | 14 | 0 | 0 | 0 | fresh corpus per test; 3 MiB `os.urandom`; fsync-wrapping tests mock fsync | none |
| test_registry.py | 16 (about 24 cases) | 12 | 3 | 1 | 0 | fresh registry (+ corpora) per test; 9 parametrized id cases each with its own registry; `time.sleep(0.15)` | none |
| test_approvals.py | 10 | 10 | 0 | 0 | 0 | 2 child processes (race of 20 approvals) | process race is intentional; bounded waits |
| test_corpus_store.py | 10 | 8 | 0 | 2 | 0 | fresh corpus per test; 3 x `time.sleep(0.1)` | none |
| test_slots.py | 11 | 9 | 2 | 0 | 0 | 6 holder child processes; `test_cpu_heavy_limit_across_corpora`: 2 worker processes, 5-unit 1 s jobs, polling, waits of 2 s election plus 60 s deadline | Lapse 3 s / election 2 s bounds (`<= 2.0 + 1.0`) are load-sensitive under xdist |
| test_querylog.py | 7 | 6 | 1 | 0 | 0 | 2 x 250 ms busy waits (real); 300-row insert; VACUUM/truncate | wall-clock window `0.4 <= elapsed < 5.0` |
| test_epoch.py | 5 | 5 | 0 | 0 | 0 | 1 child process (STO-152); fresh corpus per test | none |
| **Total** | **392** | **349** | **24** | **17** | **2** | | |

Parametrized cases (approximate, from the parametrize lists): test_vecfile +9, test_keyword
+44 (14 splitting, 10 malformed, 6 error messages, 6 options, 8 rebuild rows; only the last
four groups and the 10 malformed cases build corpora), test_paths about +30, test_migrate +5,
test_sqlite +3, test_registry +8, test_originals +1, test_chunks +4, test_protocols about +14
(vector contract x2) plus the contract classes.

Requirements whose only test is WEAK or VANITY: none found. Every flagged test shares its
requirement ID with at least one KEEP test, with these thin spots worth knowing: DAT-002 has
one DDL-restating test (test_schema.py:376) plus one behavioural one in test_documents.py
(`test_source_corpus_uid_checked__DAT_002`); STO-019 rests on a heuristic AST scan
(test_paths.py `test_cache_dir_holds_caches_only`) and a pure function test; MST-041 and
STO-004 rest on AST/text scans, which `.claude/rules/testing.md` already names as heuristics.

## Per-file findings (non-KEEP tests and notable cost or xdist items)

### test_vecfile.py (high value file; all tests carry real behaviour)

- MERGE `test_row_estimate_and_priority_names__TIR_028` (:430). Checks `PRIORITY_NORMAL == 0`,
  `PRIORITY_BACKGROUND == -10` against literals (constants against themselves) and three
  `row_estimate` values; the same estimate is already asserted against a literal in
  `test_invalid_header_falls_back_and_queues_one_rebuild__STO_110` (:399) and
  `test_compaction_copies_live_rows__STO_114` (:801). Fold the `row_estimate(0/50/..)` cases into
  a parametrized test or the STO-110 one; drop the constant checks.
- COST `test_matrix_float32_never_converted_per_query__STO_122` (:987): a Python loop of
  100,000 single-row `INSERT`s plus a 100k-row rebuild plus `tracemalloc`. Not marked `slow`.
  Use `executemany`; the memory bound scales with `n`, so 20,000 rows prove the same thing.
- COST `test_exact_search_equals_brute_force__STO_121` (:951): `brute()` calls `stored()`, which
  reads all 3,000 vector blobs from SQLite, for each of 25 queries x 3 k x 2 subsets x 5 stages
  = 750 full table reads. Compute `stored(env)` once per stage and reuse; the assertions do not
  change.
- COST `test_seq_protocol_never_accepts_mixed_counters__STO_111` (:459, the only `slow` mark
  in these files): 100,000 appends against a concurrent reader, two child processes.
- COST the six `penv` tests (:2001 to :2289) each hold two real lease processes and wait for a
  3 s lapse (`wait_for` timeouts of 30 s, interval 0.5 s): estimated 5 to 15 s each, none marked
  `slow`. They overlap the lease tests in test_lease*.py (outside this audit) for the lock-loss
  mechanics; the vecfile-specific part (no write after lock loss) is what is unique.
- COST `test_capacity_fixed_and_next_generation_on_overflow__STO_112` (:711) seeds 150 + 5,850
  chunks and 4,900 + 1,600 vectors; `test_vector_file_checks__...` (:1159) inserts 4,096 rows one
  by one. Moderate.
- Timing: `assert took < 0.5` (STO-230 no-wait search, ~:1337) and the negative waits
  `taken.wait(0.5)` (:1264) and `second_done.wait(1.0)` (~:1680) are load-sensitive; keep but
  widen `took` to something like 2 s (the spec point is "does not wait 3 s busy timeout").

### test_rebuild.py

- MERGE `test_keyword_rebuild_batch_of_zero_counts_as_one__STO_283` (:480): seeds one document
  and runs the whole job to check the clamp. Fold into `test_keyword_rebuild_rows_round_trip`
  (:497, already loops 4 option combinations over 4 corpora) as a fifth variant, or test the
  clamp through `row_estimate`/enqueue only.
- COST `test_rebuild_keyword_index_job__STO_283` (:354): 40 documents of 100 blocks through the
  real `run_commit`, about 3,500 chunk seqs, plus a reader store open. The gap structure
  (`burn`) is the point, not the volume: `rebuild_batch_ids=1000` with 3,500 ids needs 4 ranges,
  but `rebuild_batch_ids=100` with 350 ids gives the same unit sequence for a tenth of the rows.
- COST `test_rebuild_derived_gives_same_results__STO_284__MST_019` (:1694): 20 x 100 chunks
  committed and embedded, two worker runs, 20 dense queries; reduce to 300 chunks.
- COST fixed sleeps: `time.sleep(2.0)` (:931 area, `unit_reads_inside_its_transaction`) and
  `time.sleep(3.0)` ("several worker ticks", `vector_jobs_wait_for_the_lock`, :1579). Replace by
  condition waits (a second connection with `timeout=0` and `BEGIN IMMEDIATE` proves the writer
  is blocked deterministically; for the worker ticks, wait for the worker's tick counter or a
  `_claim` call count). `worker_run(env, idle_exit_s=1..3)` adds 1 to 3 s of idle exit to each
  of about 7 tests; drop `idle_exit_s` to the smallest the election poll allows.
- COST `make_env` creates a registry and a corpus per `KEnv`; `rows_round_trip` makes four.
- Cross-test import: `from tests.tiers.test_indexing import make_artifact` (move the helper
  to `tests/support`).
- `test_production_kinds__STO_283__STO_282` (:1761): first half asserts the exact set of kind
  names and handler identity (implementation shape, change detector); second half (the worker
  runs one known job and leaves an unknown kind queued) is behaviour. Kept.

### test_m1_schema.py

- MERGE `test_m0_corpus_with_rows_upgrades__STO_257` (:792): one line, calls
  `assert_migration_tested("corpus", 2)(data_home)`, which `test_each_migration_has_upgrade_test`
  (test_schema.py:105) and the end of `test_m1_registry_tables_and_columns` (:790) already run.
  The same upgrade check therefore runs about three times. Keep one registered call site.
- Note (KEEP, maintenance cost): `test_m1_corpus_tables_and_columns__STO_257` (:486) and
  `test_m1_registry_tables_and_columns__STO_257__STO_342` (:728) compare the full column set,
  foreign keys and indexes with literals (a DDL change detector) but also insert valid rows,
  refuse bad CHECK values and NULLs, so they do verify constraints. Every future column needs
  an edit in the literal tables; accepted.
- COST: `open_db("corpus", ...)` creates and migrates a fresh database in about 15 tests; an
  `older` fixture builds a v1 corpus with its own registry per test (7 tests).
- xdist: `test_private_modes_ignore_umask__SEC_220` (:1145) calls `os.umask` three times; it
  restores in `finally`, safe per process, but a background thread of another test in the same
  worker creating files at that moment would see the changed mask. Low risk. This test also
  makes the SEC-220 tests in test_paths.py redundant (see there).

### test_schema.py

- WEAK `test_untested_migration_is_reported__STO_257` (:114): tests the test helper
  `assert_migration_tested` raising on an unknown version. Passes whatever the migrations do;
  no storage behaviour. Remove or fold into the helper's own module.
- WEAK `test_table_sets_are_the_m0_sets_of_spec_02_section_21__STO_257` (:134): compares the
  exact table-name set of a v1 database with a literal set (restates the DDL). Would miss no
  behavioural break; catches an accidental extra table only. Keep as a one-line assertion
  inside the upgrade test if a drift guard is wanted.
- WEAK `test_rows_reach_one_corpus_uid__DAT_002` (:376): asserts no column is named
  `corpus_uid` and every foreign key targets a corpus table (DDL restatement). It never tests
  reachability from one corpus uid; the `source_id` derivation lines are the only behaviour.
- MERGE `test_scripts_ship_in_the_package__STO_251` (:119): hard-codes `[1, 2]` and `[1]` version
  lists, so it must be edited for every migration; the real checks (numbering, header, shipped)
  are in `test_each_migration_has_upgrade_test` and `test_forward_only_numbered_with_backup`.
- MERGE `test_query_log_base_created_incremental_vacuum__STO_270` (:763): repeats application_id,
  auto_vacuum, secure_delete and "no foreign keys" asserted in test_querylog.py:54 (`STO_270`).
- COST: about 15 `open_db` calls, each a fresh migrated DB; `test_each_migration_has_upgrade_test`
  runs the registered upgrade checks for all 3 kinds.

### test_migrate.py

- MERGE `test_forward_only_numbered_with_backup__MST_120` (:360): the numbering assertion
  duplicates `test_each_migration_has_upgrade_test` and `test_numbering_gap_or_stray_file_refused`;
  the "backup copy before first pending script" half duplicates the backup assertions in
  `test_migration_lock_space_backup_and_failure__STO_253` (:245). Keep the "no down/rollback
  script" filename scan; drop the rest.
- COST: `test_two_processes_one_migrates` (:295) starts two Python children with a 0.3 s delay
  per script; `test_kill_between_scripts_resumes` (:316) one child plus `_version_after_kill`
  retry loop (Windows-motivated). Fine; about 2 to 4 s together.

### test_keyword.py

- MERGE `test_expression_message_carries_no_query_text__STO_095` (:685): the parametrized
  `test_every_malformed_expression_is_a_value_error_without_its_text__STO_095` (:675) already
  asserts the first six characters of each expression are absent from the message. Add the
  `NEAR(a b, marker)` and `marker: a` forms to `MALFORMED_EXPRESSIONS` and drop this test.
- COST: function-scoped `store` creates a registry and migrated corpus for each of the 10
  malformed-expression cases (:675), 6 error-message cases (:739), 6 options cases (:837),
  8 rebuild-row cases (:1031). The first three do not mutate shared state beyond what the case
  plants; a class-scoped store (or one test looping over the cases with a fresh transaction)
  would remove about 22 corpus creations.

### test_chunks.py

- MERGE `test_write_with_read_txn_refused__STO_051` (:760) with its twins in test_documents.py:690
  and test_artifacts.py:890 (`..._reads_over_a_read_transaction`): the same "every write method
  raises TypeError on a read transaction" idea against three repositories. One parametrized test
  over `(ChunkRepo, DocumentRepo, ArtifactRepo)` with a per-repo call list.
- Note: `test_repository_never_commits_or_opens_a_transaction__STO_051` (:805) is half behaviour
  (rollback with the caller) and half `"COMMIT" not in inspect.getsource(module)` text scan,
  which fails if a docstring uses the uppercase word and passes with `conn.commit()` lowercase
  (it only greps SQL words). Kept; the rollback half is the real check.
- COST: `test_lookups_batch_large_id_lists__MST_063` (:438) 1,203 upserts; fine.

### test_documents.py

- WEAK `test_field_sets_are_the_dat_071_lists__DAT_071` (:243): first three asserts compare a
  module constant with another module constant (`VERSION_ALWAYS == frozenset(STATUS_VALUES)`);
  only `SOURCE_MUTABLE` is compared with a literal. The behaviour is tested by
  `test_update_version_allows_only_dat_071_fields` (:260) and `test_update_source_allows_only_mutable_fields` (:351).
- MERGE `test_write_with_read_txn_refused__STO_051` (:690): see test_chunks.py.

### test_artifacts.py

- WEAK `test_repository_opens_and_commits_no_transaction__MST_041` (:656): greps the uppercased
  module source for `BEGIN`/`COMMIT`/`ROLLBACK`/`SAVEPOINT`; uppercasing the whole file makes it
  fail on any comment or identifier containing those words and pass on `conn.commit()`. The
  real property (caller owns the transaction) is covered by `test_repository_reads_over_a_read_transaction`.
- MERGE `test_repository_reads_over_a_read_transaction__DAT_143` (:890): see test_chunks.py.
- COST: `test_dependents_of_many_inputs_in_one_call__DAT_143` (:385) builds 40,000 tuples and
  runs a chunked query; `test_links_record_input_hash_without_cap` (:309) inserts 1,000 chunks.

### test_embeddings.py

- WEAK `test_protocol_add_and_ensure_space_keywords__STO_100__STO_101` (:533): inspects
  `inspect.signature` (keyword-only, default `None`) for `add(..., rejected)` and
  `ensure_space(..., created)`. Would pass if the keywords were ignored; their behaviour is
  tested in `test_vectors_normalized_then_cast__STO_100` (rejected) and
  `test_caller_raises_space_exactly_when_created__STO_101__STO_151` (created).

### test_notice.py

- WEAK `test_mapped_generation_stand_in_drops_only_on_generation_change__STO_153` (:243): the
  system under test is `StandInHolder`, a class defined in the test file; it exercises
  `EpochWatch` callbacks only trivially (they just add to a set). It would pass with the real
  holder removed. Replace with the real `vecfile.on_epoch_change` path, which
  `test_epoch_change_rechecks_and_forget_unmaps__STO_116__STO_123` (test_vecfile.py:1110)
  already tests.
- WEAK `test_vector_file_holder_plugs_into_the_watch__STO_153` (:603): the test itself calls
  `watch.on_change(vecfile.on_epoch_change)` and replaces `vecfile.CACHE.mark_recheck` and
  `forget` with list appenders, so it verifies the test's own wiring and the mocks, not that the
  engine wires them. Real value only if it constructs the production wiring (`CorpusHandles`
  as the engine builds it).
- xdist/flake: `test_epoch_change_runs_drop_callbacks__STO_153` (:141) asserts
  `threading.active_count() == threads_before`; background threads from an earlier test in the
  same worker process finishing during the test change the count. Compare thread names created
  by the test instead.
- COST: every test builds a registry, a corpus and (in 8) a worker lease with a heartbeat
  thread; `_copy_with_extra_source` copies a corpus directory. `time.sleep(0.05)` poll in
  `_wait_closed` is bounded and fine.

### test_protocols.py

- MERGE `test_protocol_returns_are_model_dataclasses__MST_041` (:342),
  `test_index_protocol_returns_are_allowed_types__MST_041` (:527) and
  `test_protocol_annotations_name_no_numpy_or_sqlite3_type__MST_041__STO_320` (:491): three
  loops over the same protocols and `typing.get_type_hints`; one parametrized test over
  `(protocol, method)` would also name the failing method in the test id.
- WEAK `test_protocols_live_in_storage_with_contract_suites__STO_320` (:361): asserts the file
  `contracts/<name>_contract.py` exists and contains the text `class <Name>Contract`; shape only
  (and `test_every_contract_suite_is_bound_to_a_default__MST_040` already checks the binding).
- Note: `test_index_protocols_exported_and_runtime_checkable__STO_320` (:419) hard-codes the exact
  method sets `VECTOR_INDEX_M1_METHODS`/`KEYWORD_INDEX_METHODS` (change detector); kept because
  MOD-152 ("M3 methods absent") is a spec statement.
- COST (largest in this file): `test_importing_storage_is_cheap_and_cycle_free__MST_040` (:551)
  starts 1 + 13 sequential Python interpreters, each importing `retrellysrag` (estimated
  0.3 to 1 s apiece, 4 to 14 s total). Start them concurrently (`Popen` all, then wait) or keep
  one cheap-import check plus 3 representative modules.
- COST: the inherited contract suites (Registry 7, CorpusStore 8, OriginalsStore 6, JobQueue 17,
  WorkerLease 6, Maintenance 5, Migrator 4, KeywordIndex 12, VectorIndex 14 x2) each build a data
  home, registry and corpus per test. With one implementation per protocol they largely
  re-assert behaviour already tested in the dedicated files (for example
  `RegistryContract.test_create_list_get_roundtrip__STO_017` vs `test_registry.py`
  `test_create_and_delete_corpus__STO_017`). They earn their keep only when a second
  implementation exists (MST-040's purpose); until then they are MERGE candidates by cost.

### test_usage.py

- VANITY `test_dbstat_probe_records_this_systems_branch__STO_301` (:291, `@pytest.mark.probe`):
  prints which branch the machine takes and asserts `estimated is (not present)`, which
  `test_disk_usage_categories__STO_301` (:228) already asserts. It exists to put a line in the
  CI log. Run it only under the `probe` marker, or move the print into the main test.
- COST: `seed_everything` (:176) builds chunks, FTS rows, an artifact, a job, 2 vector rebuilds
  (40 then 50 rows), orphan/tombstone, originals and loose files; run by `test_disk_usage_categories`
  and `test_disk_usage_without_dbstat_is_estimated`. A function-scoped `fx` builds a corpus each
  time.
- COST `test_corpus_counts_in_one_snapshot__STO_302` (:432): a writer thread runs 200
  `seed_version` commits (each a write transaction with fsync policy of the corpus) while the
  main thread calls `corpus_counts` at least 200 times. 40 commits would still overlap reads
  (`len(seen) >= 3` check); estimated 3 to 10 s as written.

### test_paths.py

- WEAK `test_marker_list_matches_spec__STO_013` (:75), `test_sync_folder_names_match_spec__STO_013`
  (:119), `test_known_local_list_matches_spec__STO_012` (:275): each compares a constant in the
  module with a literal copy of the same list in the test (constant against itself). Catches
  only an accidental edit of the list; behaviour is covered by the parametrized refusal tests
  that iterate those same constants. Replace by one behavioural spot check each, or drop.
- WEAK `test_this_system_temp_is_known_local__STO_012` (:282, `probe`): asserts the runner's temp
  directory file system is in `KNOWN_LOCAL_FS`. It tests the environment, not the code, and
  would fail on a Docker overlay or exotic CI file system (the same test file treats `overlay`
  as unknown elsewhere). Keep the `check_path(tmp_path).ok` assertion in a test that forces a
  known local type; make the recording a skip-on-unknown probe.
- WEAK `test_nfd_path_on_macos__STO_013` (:382): runs on every OS and only asserts the check
  returns ok for an NFD-named directory; nothing compares names, so a normalization bug that
  only changes the stored string would pass.
- VANITY `test_cache_scan_detects_a_writer__STO_019` (:451): re-implements the name extraction
  inline in the test and asserts on its own result; it never calls the production scan in
  `test_cache_dir_holds_caches_only__STO_019` (:420) (that scan is not a function). A planted-file
  test should run the scan on a planted source; refactor the scan into a helper and call it
  both ways.
- MERGE (and WEAK for the stated purpose) the three SEC-220 tests (:467, :474, :484):
  `private_dir`/`private_file` are only checked for creation and idempotence; the 0700/0600 mode,
  the umask independence and "existing is left alone" are what SEC-220 states, and are tested in
  test_m1_schema.py:1145 (`test_private_modes_ignore_umask__SEC_220`). Move these three into that
  test or give them the mode assertions.
- Cost: negligible; STO-013 `test_sync_folder_component_refused` parametrizes over the constants
  (about 7 cases).
- Note `@pytest.mark.manual test_real_macos_cloud_folders` is skipped by default; counted KEEP.

### test_sqlite.py

- MERGE `test_synchronous_follows_configuration__STO_050` (:145) into
  `test_connection_settings_applied__STO_050` (:119; add a non-default config case).
- MERGE `test_connect_refuses_unsuitable_sqlite__STO_002` (:108) with
  `test_sqlite_version_and_features_checked__STO_002` (:52) (same patch of `sqlite_version_info`).
- Note: `test_sqlite_features_checked_not_only_version__STO_002` (:84) replaces the `sqlite3`
  module with a fake for the failure branches; the real first assertion
  (`_features_present.__wrapped__() is True`) is the only unmocked check. Acceptable given a
  real SQLite cannot be made to lack FTS5.
- `test_connection_settings_applied` restates the PRAGMA values of STO-050 per kind; this is a
  spec statement, kept.

### test_registry.py

- WEAK `test_registry_checks_the_data_home_path__STO_234` (:400): spies on `ensure_data_home`
  and asserts it was called with the expected paths; it would pass if the call were a no-op.
  The behaviour (refusing synced/network folders) is tested in test_paths.py
  (`test_unsupported_folders_refused_or_warned__STO_234`). Same shape in test_corpus_store.py:112.
- MERGE `test_taken_id_is_refused__STO_017` (:151), `test_unknown_corpus_not_found__STO_016`
  (:159) and `test_record_pending_approval_inserts_a_row__D_102` (:379): each duplicates a
  contract test (`RegistryContract.test_create_refuses_a_taken_or_reserved_id__STO_017`,
  `test_unknown_corpus_is_an_error__STO_016`, `test_pending_approval_is_recorded__STO_034`) and
  each builds its own registry. Fold the first two into the parametrized id-form test.
- COST: `test_corpus_id_form_and_reserved_words__STO_017` (:142, 9 cases) makes a registry per
  case although a refused id never touches the database; loop inside one test or share one
  registry. About 8 registry creations saved.

### test_corpus_store.py

- WEAK `test_open_checks_the_directory__STO_234` (:112): spy asserting a function was called
  (see test_registry.py note).
- WEAK `test_store_is_closed_cleanly__STO_017` (:185): closes twice and then opens a new sqlite3
  connection; this passes on POSIX even if the store leaked its connection. A real check would
  assert `_conn is None` or that the `-wal` file was checkpointed/removed after close.
- Note: `test_only_declared_writes_are_exempt_from_the_bound__STO_051` (:294) also asserts
  `corpus_module.WRITE_BOUND_S == 1.0` against a literal (constant) before patching it; harmless.
- COST: three `time.sleep(0.1)` with a patched bound of 0.05 s; trivial.

### test_slots.py

- MERGE `test_killed_holder_frees_the_slot__STO_163` (:54) with
  `test_try_take_none_while_another_process_holds_the_slot__STO_163` (:39): same steps (holder
  process, `try_take() is None`, `stop(proc)`, `try_take() == 0`); the second even comments "the
  holder ends". Keep one, saves a child process.
- MERGE `test_default_is_one_slot__STO_163` (:83) with
  `test_two_objects_of_one_process_share_the_limit__STO_163` (:91).
- COST `test_cpu_heavy_limit_across_corpora__STO_163` (:199): two worker processes plus two
  stores, jobs of 5 x 1 s, `time.sleep(1.0)`, `time.sleep(0.2)` polling, a free job to run, kill,
  then wait for election within 2 s (+ up to 60 s deadline). Estimated 10 to 25 s; not marked
  `slow`.
- COST six holder child processes in total (`_holder`): each Python start costs about
  0.3 to 1 s.
- xdist: the bound `seen - (...) <= 2.0 + 1.0` after a kill is load-sensitive (it already
  documents a Windows CI failure at 8 s); mark `slow`/serial.

### test_querylog.py

- MERGE `test_querylog_outside_corpus_no_fk__STO_270` (:54) with test_schema.py:763 (same
  PRAGMA assertions on the same kind of file).
- COST: `test_buffered_write_retry_then_drop__STO_271` (:98) deliberately waits two real 250 ms
  busy timeouts; the assertion window `0.4 <= elapsed < 5.0` makes it sensitive to a stalled
  runner on the upper side only; fine.

### test_epoch.py

- All KEEP. `test_epoch_starts_at_one_only_increases__STO_150` ends with a
  `not any(name in dir(store) ...)` shape check (a method-name denylist); harmless but not
  behaviour.
- COST: `test_reader_sees_snapshot_epoch__STO_152` starts one Python child (about 0.5 to 1 s);
  the cross-process snapshot is the point.

### test_approvals.py, test_originals.py, test_embeddings.py (rest), test_artifacts.py (rest)

- All KEEP. Approvals: one two-child race (20 approvals); the pure-function expiry tests are
  cheap. Originals: `test_put_flushes_and_syncs_in_order__STO_140` and the disk-full tests
  replace `fsync_file`/`_write_chunk`, so no real fsync cost and no real durability claim (cannot
  be tested portably); `os.urandom(3 MiB)` is cheap.

## Cross-cutting cost and structure findings

1. Every test builds its own data home: `make_registry` writes `config.toml`, migrates
   `registry.db` (2 scripts), `create_corpus` creates the directory tree and migrates
   `corpus.db` (2 scripts, 590 lines of SQL, FTS5 virtual tables). Used by about 330 of the
   392 functions plus parametrized cases (about 450 setups). No fixture is shared across tests.
2. Only one test in 392 is marked `slow` (`test_vecfile.py:459`); at least 14 others are
   estimated to take 5 s or more (listed in the recommendations).
3. Duplicated autouse state-reset fixtures: the same four lines (`vecfile.CACHE.clear()`,
   `set_lease_verifier(...)`, `set_lease_lost_handler(None)`) appear in test_vecfile,
   test_usage, test_rebuild, test_originals, test_corpus_store, test_embeddings, test_slots and
   test_notice. There is no `tests/storage/conftest.py`.
4. Helpers are imported across test modules (`tests.storage.test_keyword.seed_version/seed_artifact`
   in test_usage and test_protocols; `tests.tiers.test_indexing.make_artifact` in test_rebuild).
   Importing a test module executes its collection-time side effects and couples file order.
5. Static AST/text scans (STO-004, STO-019, MST-041, DAT-145 imports, SEC "no BEGIN/COMMIT in
   module") are heuristics by the project's own rule; each has a planted-file test only for
   STO-004. The STO-019 planted-file test is VANITY (above).

## Top recommendations

1. Add a session-scoped template database (per xdist worker) and copy it per test: removes two
   SQL migrations per setup from about 450 setups. Measure first with `--durations` on one file
   (the migration cost is not measured here). See changes list item 1.
2. Mark the heavy tests `slow` (or give them an `xdist_group`) and move them out of the default
   quick loop: `test_slots.py:199`, six `penv` tests in `test_vecfile.py` (:2001 to :2289),
   `test_vecfile.py:987` and `:951`, `test_usage.py:432`, `test_rebuild.py:354`, `:1545`,
   `:1694`, `test_protocols.py:551`.
3. Cut the data volume where the volume is not the point: STO-122 100,000 -> 20,000 rows with
   `executemany`; STO-121 compute the brute-force matrix once per stage (750 -> 5 table reads);
   STO-283 3,500 -> 350 chunk ids with a smaller batch; STO-284 2,000 -> 300 chunks; STO-302
   200 -> 40 commits.
4. Replace fixed sleeps with condition waits: `time.sleep(2.0)` in
   `test_rebuild.py` (unit reads inside the transaction) and `time.sleep(3.0)` (worker ticks);
   `worker_run(..., idle_exit_s=1..3)` in about 7 rebuild tests.
5. Make the 14-interpreter import test concurrent (or sample 3 modules):
   `test_protocols.py:551`.
6. Remove or fix the 2 VANITY and 17 WEAK tests (list above); most are one-line deletions
   (constant-vs-constant checks in test_paths.py, test_documents.py:243; helper self-tests in
   test_schema.py:114 and test_paths.py:451; spy-only STO-234 tests in test_registry.py:400 and
   test_corpus_store.py:112; the two test_notice.py tests that test their own stand-in).
7. Fold the 24 MERGE candidates into parametrized or looped tests (largest: the three
   `write_with_read_txn_refused` repository tests, the SEC-220 trio into the mode test, the
   `killed_holder`/`try_take_none` pair in test_slots.py, the id-form cases in test_registry.py).
8. Decide the contract-suite policy: while each protocol has one implementation, the roughly
   86 inherited tests duplicate dedicated tests at full per-test setup cost. Either run them on
   one shared module-scoped data home or accept the cost as the price of MST-040.

## Fixture-scope and helper changes that would cut cost

1. `tests/storage/conftest.py` (new): session-scoped `migrated_templates` building, once per
   process, an empty migrated `registry.db`, an empty migrated `corpus.db` (WAL checkpointed,
   closed) and `queries.db`; then `make_registry` / `make_env` / `open_db`
   (`tests/support/store_fixtures.py`, `tests/support/maint_fixtures.py`,
   `tests/support/schema_fixtures.py`) copy template bytes into the new data home and only
   insert the identity rows (`corpus_uid`, `corpus_id`, `created_at`, registry row). Keep the
   real `create_corpus` path for the registry and migration tests themselves. Under xdist each
   worker builds its own template (no shared file), so there is no locking issue.
2. Move the repeated autouse reset (`vecfile.CACHE.clear()`, lease verifier and lost handler to
   `None`) into that conftest as one autouse fixture; keep the file-specific fixtures only where
   they install a non-`None` verifier.
3. Move `seed_version`, `seed_artifact` (test_keyword.py) and `make_artifact`
   (tests/tiers/test_indexing.py) into `tests/support/` and import from there.
4. test_keyword.py: class- or module-scoped read-only `store` (with a throwaway write
   transaction per case) for the malformed-expression, error-message and options cases; fold
   the 8 rebuild-row cases into one looped test that replants the meta row.
5. test_registry.py: one shared registry for the 9 id-form cases (they never write).
6. `tests/support/procs.py`: add a `run_py_pool` helper that starts N child interpreters and
   waits for all, to use in the import-check and the multi-holder slot tests.
7. test_vecfile.py: cache `stored(env)` by `(store epoch)` inside the test helpers `brute()`;
   add a bulk `insert_vectors(env, matrix)` using `executemany` for the STO-122 and 4,096-row
   cases.
8. Keep `data_home` function-scoped (it is a path under `tmp_path`); everything above can stay
   per-test or per-worker without shared global paths.

## Parallel-safety summary (pytest-xdist)

- No test in these files uses a fixed port, `os.chdir`, or writes outside `tmp_path`. The only
  global mutations are process-wide and per-worker: `vecfile.CACHE`, `set_lease_verifier`,
  `set_lease_lost_handler`, `os.umask` (restored in `finally`), `os.replace/os.unlink` patches
  (via `monkeypatch`), and direct module attribute swaps
  (`rebuild_module._unit_rows = spy`, restored in `finally`; prefer `monkeypatch`).
- No order dependence found. `MIGRATION_TESTS` registration happens at import time in
  `tests/support/schema_fixtures.py`, so it is order independent.
- Load sensitivity (not correctness): children and in-process workers run with a 1 s heartbeat
  and 3 s lapse (test_vecfile penv tests, test_rebuild worker tests, test_slots, test_vecfile
  STO-230 `took < 0.5`). With `-n auto` on a 2 to 4 core runner these will see more scheduling
  stalls; give them the `slow` marker and a shared `xdist_group("lease-timing")`, and widen the
  few absolute bounds (`took < 0.5`, `<= 2.0 + 1.0`).
- Environment-dependent assertion: `test_this_system_temp_is_known_local__STO_012`
  (test_paths.py:282).
- `threading.active_count()` equality (test_notice.py:141) can flake in any ordering.
