# M1 I1 completion checks 8 and 9: reconciliation

Plan: `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, "Completion checks", checks 8 and 9.
Method: each audit item was matched to the work reports and reviews, then the current test
files were searched (`grep -rn "def <name>" tests`) and the replacement test read. "Fixed" and
"removed" below were verified against the tree, not only the report. No file other than this one
was changed.

## Summary

| Check | Audit | Items | Fixed | Removed | Stays | OPEN |
|---|---|---|---|---|---|---|
| 8 | `test-audit-storage-concurrency.md` | 5 (4 WEAK, 1 VANITY) | 3 | 2 | 0 | 0 |
| 8 | `test-audit-storage-data.md` | 19 (17 WEAK, 2 VANITY) | 11 | 8 | 0 | 0 |
| 8 | `test-audit-non-storage.md` | 27 WEAK (no VANITY) | 22 | 4 | 1 | 0 |
| 8 | Total | 51 | 36 | 14 | 1 | 0 |
| 9 | `public-readiness-audit.md` | 28 | 12 | 3 | 12 | 1 |

Check 9 settings: all 7 read back as set (table below). The audit's items are counted as the
rows of the last table, including its "Must do 7" and "Should do" rows.

Findings for the coordinator:

- OPEN (check 9): the audit's item "review `.claude/settings.json` before publishing" (Task 4
  step 1, an owner step). No record of the review was found in the kickoff, `m1-i1-publication.md`,
  the rewrite check, `docs/changes.md` or the reports. The file is tracked and public. Either
  record the review (a line in `m1-i1-publication.md`) or do it now.
- Check 8 wording: "or listed in the kickoff with the reason it stays". The one item that
  stays (MST-140, `test_ip_notice_present`) has its reason in the test's docstring and in
  `m1-i1-task-13.md`, not in the kickoff. The kickoff's "What is open" lists no audit item. I
  counted it as "stays", reason written, not OPEN; add a kickoff line if the check is to be read
  literally.
- Check 9, settings: the kickoff and CH-022 say "all seven settings read back as set" but no
  file holds the values. I read them back now with `gh api` (GET only); the table is below. A
  copy of that table in `m1-i1-publication.md` would close the record.
- Not WEAK or VANITY, so outside check 8: the concurrency audit's "sub-assertions to delete" (six
  items) and the MERGE items. Task 9 and Task 10 handle them; not verified here.
- The ruleset on `main` blocks force-push and deletion only (the plan's Task 5 text); the audit's
  "require PR and CI" was not adopted. It is the plan's choice, recorded in Task 5.

## Check 8, audit 1: `test-audit-storage-concurrency.md`

Work: Task 10 (`m1-i1-task-10.md`, section "Items handed over" and "Audit items, per file"), and
Task 9 for the busy-cap file (`m1-i1-task-09.md`).

| Item | Rating | Test (file and name) | Disposition | Where recorded, verified in the tree |
|---|---|---|---|---|
| STO-341 helper test | VANITY | `tests/storage/test_reopen_after_crash.py::test_wait_for_names_what_it_waited_for__STO_341` | Removed | `m1-i1-task-10.md` "VANITY `test_reopen_after_crash.py:825`: Deleted". No test of that name remains (grep over `tests/`) |
| STO-347 key tuple check | WEAK | `tests/storage/test_busy_cap.py::test_max_busy_s_key_at_least_one__STO_347` | Fixed | `m1-i1-task-09.md` row "WEAK key test: the tuple check is gone; `validate(1)` passes and `validate(0)` raises" (fault B4). Current test (line 417) holds only those two assertions |
| STO-346 catalogue literal | WEAK | `tests/storage/test_querylog_no_wait.py::test_evl_log_write_failed_is_a_notice__STO_346` | Removed | `m1-i1-task-10.md` "Catalogue-literal test: Deleted", fault J (catalogue kind `error`: 7 other tests of the file fail). No test of that name remains |
| STO-288 sibling rule | WEAK (conditional) | `tests/storage/test_db_readonly.py::test_sibling_that_cannot_be_made_writable_raises_db_readonly__STO_288` | Fixed | `m1-i1-task-10.md` "Sibling-rule test": the test arranges the read-only sibling itself (`_leave_siblings`), parametrized `ours` and `another`; faults K and L. Test exists at line 248 |
| STO-001 derived files | WEAK | `tests/storage/test_maintenance.py::test_deleting_derived_files_loses_nothing__STO_001` | Fixed | `m1-i1-task-10.md` "STO-001 ... Rewritten, name kept": deletes every derived file, runs `rebuild_derived`, same keyword and vector lookups; faults A, C, D red. Test exists at line 409; reviewed in U3b (`m1-i1-fb-u3b.md` line 54 strengthens it) |

## Check 8, audit 2: `test-audit-storage-data.md`

Work: Task 11 (`m1-i1-task-11.md`, fault tables "Template" and "Audit items") and the U4a review
(`m1-i1-u4a-template-db.md`, "Checked and found sound"). Task 11 has no per-item ledger; the
fault ID is the evidence. The U4a review states: "every non-KEEP item is done, merged with a
stated reason ... or is a cost item".

| Item | Rating | Test | Disposition | Where recorded, verified in the tree |
|---|---|---|---|---|
| Migration helper | WEAK | `test_schema.py::test_untested_migration_is_reported__STO_257` | Removed | Not in tree. U4a: STO-257 stays covered by `test_each_migration_has_upgrade_test` (exists, `test_schema.py:73`); fault S1, M1, M2 |
| Table sets of v1 | WEAK | `test_schema.py::test_table_sets_are_the_m0_sets_of_spec_02_section_21__STO_257` | Removed | Not in tree. Same U4a line; `test_m1_corpus_tables_and_columns__STO_257` exists |
| One corpus uid | WEAK | `test_schema.py::test_rows_reach_one_corpus_uid__DAT_002` | Fixed | Rewritten (two corpora, each `corpus_meta` uid and `source_id` derived from it); faults S2 and T1 red, U4a line 115 and 120 (the old test also failed S2). Exists at `test_schema.py:307` |
| DAT-071 field sets | WEAK | `test_documents.py::test_field_sets_are_the_dat_071_lists__DAT_071` | Removed | Not in tree. U4a: "DAT-071 (the column partition plus the update tests)"; `test_update_version_allows_only_dat_071_fields__DAT_071` and `test_update_source_allows_only_mutable_fields__DAT_071` exist; faults D1, D2 |
| MST-041 text scan | WEAK | `test_artifacts.py::test_repository_opens_and_commits_no_transaction__MST_041` | Fixed | Replaced by `test_repository_leaves_the_transaction_to_its_caller__MST_041` (`test_artifacts.py:656`), plus `test_repo_read_txn.py`; fault A1 (an `END` statement) red, the old text scan passed it |
| Protocol keywords | WEAK | `test_embeddings.py::test_protocol_add_and_ensure_space_keywords__STO_100__STO_101` | Removed | Not in tree. Behaviour tests (`test_vectors_normalized_then_cast__STO_100`, `test_caller_raises_space_exactly_when_created__STO_101__STO_151`, exist); faults E1, E2 (U4a: "STO-100/101 (behaviour tests)") |
| Stand-in holder | WEAK | `test_notice.py::test_mapped_generation_stand_in_drops_only_on_generation_change__STO_153` | Removed | Not in tree. U4a review lines 70 to 72: the stand-in test is removed, its remap case is covered by `test_vecfile.py` |
| Vector holder wiring | WEAK | `test_notice.py::test_vector_file_holder_plugs_into_the_watch__STO_153` | Fixed | Rewritten on the real `CorpusHandles`, `EpochWatch` and `VectorFileCache`; faults N1, N2 and "forget drops every corpus" red (U4a line 121). Exists at `test_notice.py:562` |
| Contract suites | WEAK | `test_protocols.py::test_protocols_live_in_storage_with_contract_suites__STO_320` | Fixed | Now also asserts the suite has `test_` methods, runtime-checkable and module; fault P2 red, old passed. Exists at `test_protocols.py:371` |
| dbstat probe | VANITY | `test_usage.py::test_dbstat_probe_records_this_systems_branch__STO_301` | Fixed | The duplicate assertion is gone; it only prints, under the `probe` marker, its docstring says what each branch asserts elsewhere (`test_usage.py:287`). No report line names this item (Task 11 lists STO-301 only through faults U1, U2). Disposition read from the tree |
| Marker list | WEAK | `test_paths.py::test_marker_list_matches_spec__STO_013` | Removed | Not in tree. The refusal tests iterate the constants (`test_sync_folder_component_refused__STO_013` etc.); fault L1 red |
| Sync folder names | WEAK | `test_paths.py::test_sync_folder_names_match_spec__STO_013` | Removed | Not in tree; same, fault L1 |
| Known local list | WEAK | `test_paths.py::test_known_local_list_matches_spec__STO_012` | Removed | Not in tree; `test_known_local_fs_types_pass_without_a_notice__STO_012` exists; fault L2 red |
| This system's temp | WEAK | `test_paths.py::test_this_system_temp_is_known_local__STO_012` | Fixed | Now asserts `fs_type` is not `None` and the result relative to `KNOWN_LOCAL_FS`; exists at `test_paths.py:278` (`probe`). Tied to U2-F7 in its comment |
| NFD path | WEAK | `test_paths.py::test_nfd_path_on_macos__STO_013` | Fixed | Compares the stored names after creation; fault L3 (NFC normalisation) red, the old test passed (U4a line 121). Exists at `test_paths.py:383` |
| Cache scan | VANITY | `test_paths.py::test_cache_scan_detects_a_writer__STO_019` | Fixed | The scan is a helper, `_cache_writers`, called on planted sources and on the tree; fault L4 red. Exists at `test_paths.py:463` |
| Registry path spy | WEAK | `test_registry.py::test_registry_checks_the_data_home_path__STO_234` | Fixed | Replaced by `test_create_corpus_refuses_a_corpus_directory_in_a_synced_folder__STO_234` and `test_registry_refuses_a_synced_or_network_path__STO_234`; faults G1, G2 red. U4a line 20 names the replacement; the U4a mutant on `create_corpus` was fixed after review |
| Corpus store spy | WEAK | `test_corpus_store.py::test_open_checks_the_directory__STO_234` | Fixed | Replaced by `test_open_refuses_a_synced_directory__STO_234` (`test_corpus_store.py:104`); fault C1 red |
| Store closed | WEAK | `test_corpus_store.py::test_store_is_closed_cleanly__STO_017` | Fixed | Asserts the `-wal` exists before and is gone after, double close, and `RuntimeError` on reuse; faults C2, C3 red, old passed. Exists at `test_corpus_store.py:171` |
| Extra: SEC-220 trio | MERGE and WEAK | `test_paths.py` SEC-220 tests | Fixed | Mode assertions added (`test_private_dir_creates_parents_with_mode_0700__SEC_220` and three more); faults L5, L6, L7 red, old passed. Not counted in the totals above (rated MERGE) |

## Check 8, audit 3: `test-audit-non-storage.md`

Work: Task 13 (`m1-i1-task-13.md`, "Per-item changes"), the follow-up commit, and `m1-i1-fb-u4b.md`
(U4b-F4, F7, F9) after review U4b. Line numbers in the first column are the audit's.

| Audit line, item | Test | Disposition | Where recorded, verified in the tree |
|---|---|---|---|
| 50 handler context | `api/test_engine.py::test_handler_context_has_engine_call_cfg_notices__API_030` | Fixed | Task 13, tests/api table; now `test_handler_context_carries_the_engine_call_config_and_notices__API_030` (exists, line 48); faults: no notices, no configuration |
| 99 registry factory | `api/test_engine.py::test_registry_factory_is_used__API_122` | Fixed | Task 13; now `test_corpus_refs_resolve_through_the_registry_factory__API_122` (line 111); fault: factory ignored |
| 181 approval store | `api/test_engine.py::test_approval_store_can_be_replaced__PLG_313` | Fixed | Task 13 follow-up: deleted, then restored as `test_a_passed_approval_store_takes_the_pending_record__PLG_313` (line 200), asserting the call's result; fault: store ignored |
| 25 snake case | `api/test_toolspec.py::test_names_snake_case_and_enums__API_010` | Fixed | Task 13; the always-true `or value` is gone (grep finds none); faults: a result field `Echo`, a duplicate enum |
| 447 console handle | `cli/test_approval.py::test_windows_needs_a_console_handle__PLG_313__SEC_197` | Fixed | FB-U4b, U4b-F4: the test fakes `GetConsoleMode` and runs the real `_is_console`; three faults red. Exists at line 441. Windows run: kickoff says it ran green in CI (C3 note) |
| 172 open-file limit | `cli/test_output.py::test_entry_raises_the_open_file_limit_then_exits_with_main__STO_235` | Fixed | Task 13 (real `entry()`, a lowered soft limit) and FB-U4b U4b-F9 (limit below the current one on any runner); fault: `raise_open_file_limit` a no-op |
| 18 conformance parts | `cli/test_placement.py::test_conformance_parts_placed_by_milestone__PLG_912` | Fixed | Task 13 (`placement_problems`) and FB-U4b U4b-F7 (keyed by requirement and part); faults red |
| 305 keyspecs | `config/test_keys_m1.py::test_m1_specs_are_keyspecs__CFG_100` | Removed | Task 13: "Deleted"; replaced in effect by `test_every_registered_key_takes_effect_as_spec_12_says__CFG_007` (exists, line 206). Not in tree |
| 594 usage error | `config/test_process.py::test_usage_error_is_the_plg_usage_error__CFG_057` | Removed | Task 13: "Deleted (the code of a one-line class)"; faults on `UsageError` code red in other tests. Not in tree |
| 602 platform defaults | `config/test_process.py::test_real_platform_defaults_are_used_when_not_passed` | Fixed | Task 13: now `..._not_passed__STO_010` with `Path.home` patched (line 604); fault: platform hard-coded |
| 25 CFG-030 | `config/test_userfile.py::test_file_read_never_executed__CFG_030` | Fixed | Task 13: asserts reading creates nothing and changes no byte or time; faults red (line 27) |
| 109 IP notice | `docs/test_policy.py::test_ip_notice_present__MST_140` | Stays | Task 13: "Stays. Docstring gives the reason (a requirement on the text of two documents)"; the docstring at `test_policy.py:111` states it. Not in the kickoff (see findings) |
| 175 milestones | `docs/test_roadmap_rules.py::test_milestones_are_m0_to_m7__RDM_202` | Fixed | Task 13: reads `16-roadmap.md`, plus a planted-text test; fault: `M7` heading changed |
| 388 order of work | `docs/test_roadmap_rules.py::test_m0_order_of_work__RDM_210` | Fixed | Task 13: a function with planted-text tests; faults: RDM status draft, I1 plan status draft |
| 1510 regeneration | `ingest/test_propagate.py::test_regeneration_result_exported__DAT_165` | Fixed | Task 13: a real regeneration; fault: status `stale` red (5). Exists at line 1511 |
| 696 wanting | `tiers/test_indexing.py::test_wanting_reads_vectors_through_the_protocol__TIR_026` | Fixed | Task 13: now `test_wanting_is_what_the_vector_index_lacks__TIR_026` (line 697); fault: `wanting` empty |
| 156 missing format value | `model/test_errors.py::test_missing_format_value_does_not_crash__API_034` | Fixed | Task 13: now `..._reads_as_unspecified__API_034` (line 157); faults: no cut, blank value |
| 160 hints | `model/test_errors.py::test_hints_name_the_next_step__API_034` | Fixed | Task 13: hints differ from the message and name only tools of spec 10 (lines 175 to 185) |
| 96 fsync dir (posix) | `platform/test_durable.py::test_fsync_dir_syncs_directory_on_posix__STO_140` | Fixed | Task 13: now `..._syncs_the_directory_itself__STO_140` (line 110); fault: the parent synced |
| 110 fsync dir (unsupported) | `platform/test_durable.py::test_fsync_dir_ignores_unsupported_filesystems__STO_140` | Fixed | Task 13: now `..._ignores_only_unsupported_filesystems__STO_140` (line 127); fault: `EIO` swallowed. FB-U4b U4b-F9 hardened the descriptor check |
| 194 extended path | `platform/test_locks.py::test_extended_length_path__STO_014` | Fixed | Task 13: runs on every system; fault: prefix added off Windows. Exists at line 205 |
| 608 e2e timeout | `plugin/test_launcher.py::test_end_to_end_test_has_a_timeout_for_ci__PLG_032` | Fixed | Task 13: now `..._outlasts_its_subprocess_limits__PLG_032` (line 587); `min` and `max` mutants red |
| 210 refresh documented | `tools/test_supply_chain*.py::test_refresh_procedure_is_documented__SEC_303` | Removed | Task 13: "Deleted: phrase checks on a README"; behaviour left to `test_lock_checks.py`. Not in tree |
| 210 refresh covers runtime lock | `tools/...::test_refresh_procedure_covers_the_runtime_lock__SEC_303__PLG_032` | Removed | Same row. Not in tree |
| 587 README names PLG-168 | `tools/...::test_readme_names_plg_168_and_the_new_lists__SEC_300__PLG_168` | Fixed | Task 13: now `test_readme_example_entries_are_accepted_by_the_loaders__SEC_301__SEC_304` (`test_supply_chain_strict.py:593`); faults red |
| 489 emscripten policy | `tools/...::test_repository_policy_lists_the_emscripten_package__SEC_301` | Fixed | Task 13: now `test_repository_policy_entries_are_reviewed_and_not_stale__SEC_301` (`test_supply_chain_strict.py:491`); faults red |
| 75 sorted order | `tools/test_trace_check.py::test_trace_check_lists_ids_in_sorted_order__RDM_100` | Fixed | Task 13: five unsorted IDs across three prefixes; the test also asserts the planted order differs from sorted and reversed (line 75); fault: unsorted output red |

## Check 9, repository settings (Task 5)

Record: the kickoff (State, I1 row) says "Task 5 (all seven settings read back as set; templates,
`CODEOWNERS` and Dependabot version updates declined until contributions open)", and `docs/changes.md`
CH-022 says "the settings read back as set". `docs/plans/reports/m1-i1-publication.md` covers Task 4
only and holds no settings. No file holds the values. I read each setting back now, `gh api` GET
only, on the public repository (visibility public, default branch `main`):

| Setting (plan Task 5) | Read-back now |
|---|---|
| Private vulnerability reporting | `enabled: true` |
| Secret scanning | `enabled` |
| Push protection | `enabled` |
| Dependabot alerts (not version updates) | enabled (the vulnerability-alerts endpoint answers 204); Dependabot security updates `disabled`, as intended |
| Ruleset on `main` blocking force-push and deletion | ruleset `protect-main`, `enforcement: active`, rules `non_fast_forward` and `deletion`, target the default branch, no bypass actors |
| Approval for workflow runs from outside contributors | `approval_policy: all_external_contributors` |
| Default `GITHUB_TOKEN` read-only | `default_workflow_permissions: read`, `can_approve_pull_request_reviews: false` |
| Actions pinned to a full commit SHA | `sha_pinning_required: true` |

All seven read back as set. The only gap is that the values sit in no committed record.

## Check 9, audit 4: `public-readiness-audit.md`

Dispositions come from `m1-i1-task-01.md` (T1), `m1-i1-task-02.md` (T2), `m1-i1-fb-u1.md`,
`m1-i1-publication.md` (Pub), the U1 review `m1-i1-u1-publication-readiness.md`, the plan's
"Owner points" table and `docs/changes.md`.

| Audit item | Disposition | Where recorded |
|---|---|---|
| 1. Secrets: none in tree or history | Stays (nothing to do) | Audit "Fine as is"; Pub: blob and message scans of all 1,702 blobs, 0 owner strings |
| 2a. Local path in `m1-p1-r11-originals-purge.md:29` | Fixed | T1 "Records re-checked ... hold no owner string, path"; Pub (replace rules, every blob 0). Verified: no `/Users/` or scratch path in the file |
| 2b. Placeholder `/Users/...` paths in tests and specs | Stays | Audit "Fine as is"; T2 and U1: scanner allow-list keeps `someone`, `x` |
| 2c. Author address in `fed.txt` | Removed | `fed.txt` removed (T1, CH-017); the address in the audit record corrected (FB-U1 U1-F2, CH-019); Pub replace rule for history |
| 2d. Commit metadata: real name and address on 305 commits | Fixed | D-111; Pub "Identities: a mailmap maps ... to the GitHub account name and its noreply address"; check "one line" of identities, 0 owner strings. Plan owner point "GitHub account name only" |
| 2e. `Co-Authored-By` trailers | Stays | Audit "Fine as is"; `m1-i1-rewrite-check.md` RC-4 notes the scanner flags only these trailers |
| 3a. `docs/reference/` row in `CLAUDE.md` (directory missing) | Fixed | The row is gone from `CLAUDE.md` (commit "M1 I1 Task 15"); `docs/README.md` dropped it too (`m1-i1-task-15.md`, CH-030) |
| 3b. `fed.txt` copyrighted text | Removed | T1; D-111; CH-017; Pub removes it from every commit (`git log --all -- <path>` empty); archive copy outside the repository |
| 3c. `docdoc.py`, `b_base.py` (Docling, MIT, no notice) | Removed | T1 (deleted rather than credited, archive copy with SHA-256); D-111; `docs/research/benchmarks/README.md` explains |
| 3d. Skim `docs/research/*.md` for long quotations | Fixed (done, nothing to shorten) | T1 "Quotations (step 5)": no blockquotes, none over 200 characters |
| 3e. `NOTICE` third-party attributions | Stays | Docling files removed, so no entry is due (T1, D-111); `NOTICE` carries no other third-party file |
| 3f. NOTICE patent paragraph: publish? | Stays | Owner decision, plan "Owner points" and CH-013: may be published as it stands |
| 3g. Test fixtures project-authored | Stays | Audit "Fine as is" |
| 4a. `.git` size, no junk files | Stays | Audit "Fine as is" |
| 4b. Scratch logs `pip1.err`, `run.log`, empty `bench_us1m.log` | Fixed | T1: `bench_us1m.log` removed (CH-017); `run.log`, `pip1.log`, `pip1.err` kept because `03-models.md` cites them, harness and user paths replaced; `setup_doc.log` and the `llama_*.json` and `run_all.sh` session paths replaced (FB-U1 U1-N2, CH-019) |
| 5a. LICENSE, NOTICE, `.gitignore` | Stays | Audit "Fine as is" |
| 5b. README for outsiders (install, pre-release notice, how it is built) | Fixed | T2 (notice, `## Roadmap`, `## Install`, RDM-227); FB-U1 U1-F9 (planned features in the future tense, CH-019); U1 review verified |
| 5c. CONTRIBUTING, SECURITY.md, CODE_OF_CONDUCT | Fixed | T2 created them; FB-U1 U1-F8 (enforcement route for a personal-account repository, CH-019, CH-020); FB-U1b-R6 attribution; U1 review verified |
| 5d. Issue and PR templates, `CODEOWNERS` | Stays (declined) | Plan Task 5, third bullet: declined until contributions open; kickoff I1 row says the same |
| 5e. Dependabot / Renovate | Stays (declined for version updates) | Plan Task 5 and kickoff: the lock is managed by hand under SEC-302; alerts turned on (see settings table) |
| 6a. Visibility, branch protection, rulesets | Fixed | Repository public (Pub, CH-022); ruleset `protect-main` active (read back above). Requiring a PR and CI was not adopted; the plan's Task 5 lists force-push and deletion only |
| 6b. Secret scanning, push protection, Dependabot alerts | Fixed | Settings read-back (kickoff, CH-022; values read now) |
| 6c. Actions: approval for outside collaborators, `sha_pinning_required` | Fixed | Settings read-back; values read now |
| 6d. `ci.yml` safe for a public repository | Stays | Audit "Fine as is"; kept by `workflow_dir_problems` and RDM-225 clause (7) (U5, `m1-i1-fb-u5.md`, `m1-i1-task-14.md`) |
| 6e. Review `.claude/settings.json` before publishing | **OPEN** | Plan Task 4 step 1 (owner step) names it. No record that it was done: not in `m1-i1-publication.md`, the rewrite check, CH-021 to CH-023 or the kickoff |
| 7. Process documents and agent reports, publish once the path is cleaned | Stays | Audit "Fine as is"; D-111 publishes the full history; paths cleaned (2a, `<scratchpad>` replacements) |
| Must do 7 and first CI run | Fixed | Owner go-ahead (plan "Owner points": "Go public now ... Yes"); first CI run recorded in the kickoff "What is open" (commit `5ba8b15`) and CH-022; C1 run green (CH-023) |
| Should do: tidy benchmarks scratch | Fixed | Same as 4b |

## Coordinator's disposition of the OPEN item

- **Review `.claude/settings.json` before publishing.** Reviewed by the coordinator at Task 16 (the owner is told): the tracked file holds only permission rules (allow: `uv`, `pytest`, `ruff` and read-only or commit `git` commands; ask: `git push`, hard reset, `git clean`, recursive delete, package installs, `uv publish`, downloads; deny: reading `.env` files), for Bash and PowerShell. No name, address, local path, token or host. Kept as published: it gives a contributor's session the same prompts. Check 9 has no OPEN item.
- **The one item that stays** (`test_ip_notice_present__MST_140`) is listed in the kickoff with its reason, as check 8 asks.
