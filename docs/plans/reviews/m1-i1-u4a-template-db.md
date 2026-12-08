# M1 I1 U4a review: template database and the storage data files (Task 11)

Unit: Task 11 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, commit 267bf0d (diff
against 2588623). Inputs read: `docs/plans/reports/m1-i1-task-11.md`,
`docs/plans/reports/test-audit-storage-data.md`, `.claude/rules/python.md`,
`.claude/rules/testing.md`, `docs/plans/m1-lessons.md`, the specs the changed tests cite
(STO-012, STO-013, STO-150, DAT-002, DAT-071, TIR-027, TIR-125). Mutants and probes ran in two scratch
worktrees (at 267bf0d and 2588623), removed afterwards. No project file was edited.

Result: 0 must-fix, 1 should-fix, 8 nit. The template design holds: copies cannot share state or
identity, the planted fault fails, and the value fixes I mutated all fail on their fault.

## Findings

### U4a-F1 (should-fix): the corpus-directory path check at creation has no behaviour test

| Field | Content |
|---|---|
| Requirement | STO-013 ("on the data home and every corpus directory at creation, registration and open"), STO-234 |
| Where | `tests/storage/test_registry.py:391` (replaces the spy test `test_registry_checks_the_data_home_path__STO_234`); `src/retrellysrag/storage/registry.py` `create_corpus` -> `_check_dir` |
| Scenario | The old test spied on `ensure_data_home` and asserted it was called for the data home, the corpus directory and the external corpus. The new test checks the data home at open and `register()` of an external corpus, both by behaviour (G1, G2). Nothing checks that `create_corpus` runs the path check on the new corpus directory. A data home whose `corpora` entry is a symlink into a synced folder passes the data-home check, and `create_corpus` must still refuse with `STO_PATH_SYNCED` (the path is resolved through symbolic links first, D-052). |
| Evidence | Mutant: in `create_corpus` replace `self._check_dir(directory)` with `ensure_data_home(directory, allow_unsafe=True)`. The whole `--suite storage-core` run passes (794 passed). Probe test (symlink `home/corpora` to `Dropbox/corpora`, then `create_corpus("alpha")`, expect `STO_PATH_SYNCED`): passes on the real code, fails with "DID NOT RAISE" on the mutant. Dropping `_check_dir` altogether is killed only by the spy in `test_create_and_delete_corpus__STO_017` (`record.path in dirs`), which is a call-shape check. The old spy test did not kill the `allow_unsafe=True` mutant either, so this is not a new regression of that mutant, but the task's point was to replace spy-only STO-234 tests with behaviour and the creation leg was dropped, not replaced. |
| Suggested fix | Add the symlink case to `test_registry_refuses_a_synced_or_network_path__STO_234` (POSIX only, or force `paths.fs_type` for the `corpora` path); a planted fault in `create_corpus` then fails it. |

### U4a-F2 (nit): a copy carries the template's build time in `index_epoch` and `schema_migrations`

| Field | Content |
|---|---|
| Requirement | STO-017, STO-150; the plan's focus "copies cannot share ... created_at" |
| Where | `tests/support/store_fixtures.py:42` (`make_corpus` writes three `corpus_meta` rows only) |
| Scenario | Every corpus of a worker has `index_epoch.changed_at` and `schema_migrations.applied_at` equal to the moment the template was built, earlier than its own `created_at` (a real `create_corpus` gives them the creation time). A probe built one corpus each way: `index_epoch` row `(1, 1, '...05.115Z', 'created', 0)` for the copy against `'...05.189Z'` for the real one, and `created_at` `...05.271Z`. `EpochState` carries `changed_at` (`src/retrellysrag/storage/notice.py:70`). A test that freezes the clock and compares the epoch time with `created_at`, or orders two corpora by epoch time, would pass or fail by when the worker built its template. No test does today. |
| Evidence | Probe output above; all other tables and the registry row match a real creation (row values compared table by table, directory tree compared). |
| Suggested fix | In `make_corpus`, set `index_epoch.changed_at = now` in the same statement batch as the identity rows; or state in the docstring that the template's times are kept. |

### U4a-F3 (nit): the report misstates two deferrals

| Field | Content |
|---|---|
| Requirement | CLAUDE.md rule 11 (a deferral is stated accurately and has a home) |
| Where | `docs/plans/reports/m1-i1-task-11.md`, "Declined or deferred" |
| Scenario | (a) It says the class-scoped store for the keyword malformed and error-message cases was declined. `tests/storage/test_keyword.py:274` adds a module-scoped `shared_store` used by exactly those two groups; only the options and rebuild-row cases keep a per-case store. (b) It says `run_py_pool` "serves the import-check ... tests, whose owners are other tasks". The import check is `test_importing_storage_is_cheap_and_cycle_free__MST_040` in `tests/storage/test_protocols.py`, a Task 11 file, and Task 11 already started its 14 interpreters together inline (a `Popen` dict with `communicate` and a kill in `finally`). Only the `test_slots.py` pool remains, and that is Task 12's. A reader of the report would think a cost item of this task is undone. |
| Evidence | `git diff 2588623 267bf0d -- tests/storage/test_keyword.py tests/storage/test_protocols.py`. |
| Suggested fix | Correct both lines of the report (a record: correct an error in place). |

### U4a-F4 (nit): the before and after timings are not like for like

| Field | Content |
|---|---|
| Requirement | Plan Task 11 step 3 |
| Where | `docs/plans/reports/i1-parallel-baseline.md`, "After Task 11" |
| Scenario | "709 tests in 29.86 s" against "794 in 21.34 s" compares different test sets (the 794 includes about 60 tiny parametrized protocol cases and Task 8's files in flux), on a shared machine. It credits the template with "28 percent", yet `test_vecfile.py::test_matrix_float32_never_converted_per_query__STO_122` falls from 6.22 s to 1.00 s in a file the task did not touch ("noise"), which shows the run-to-run spread is larger than the claimed gain for single tests. My own check (four data files, `-n 0`, old then new, twice) gave 6.2 s to 2.7 s, then 9.6 s to 9.9 s, with another agent's runs on the machine. The gain is plausible (a copy replaces eight script runs, the red run shows it) but not measured. |
| Evidence | The report's two tables; my two timing pairs. |
| Suggested fix | After Task 8 lands, time one fixed selection (for example the data files of this task) on both commits, three runs each, and replace the 28 percent claim. |

### U4a-F5 (nit): the three-repository write-guard test lists methods by hand

| Field | Content |
|---|---|
| Requirement | STO-051; `.claude/rules/testing.md` (a guard has a test that fails without it) |
| Where | `tests/storage/test_repo_read_txn.py:51`, `:107`, `:156` |
| Scenario | The module docstring says a new repository or method is "one more case", but nothing fails when a new write method is added to a repository and left out of the list. `ChunkRepo.set_index_header` is already a write method that is not in the list (its guard is covered at `tests/storage/test_chunks.py:850`, as before). The old tests had the same hand list, so this is not worse; the merge was the chance to derive it. |
| Evidence | `ChunkRepo` write methods by source (`_writer`): `put_text`, `delete_text`, `upsert_chunk`, `set_index_header`, `put_placements`, `delete_placements`, `put_regions`, `put_tables`, `delete_tables`, `refresh_indexed`, `delete_chunks`; the list holds ten of the eleven. Mutants R3 and R3b of the report (and my R3 run: `set_status` reading over the read transaction) fail the `artifacts` case. |
| Suggested fix | Derive the expected set from the methods whose source calls the writer guard and assert the call list covers it. |

### U4a-F6 (nit): the STO-153 holder-wiring test plants its own wiring and reaches into a private table

| Field | Content |
|---|---|
| Requirement | STO-153 |
| Where | `tests/storage/test_notice.py:560` (`vecfile.CACHE._entries[...]`), `:565` |
| Scenario | The audit's WEAK reason for this test was that it tests its own wiring. The rewrite now uses the real `VectorFileCache.mark_recheck`/`forget`, `EpochWatch` and `CorpusHandles` (mutants N2 and "forget drops every corpus" both fail it), which is a real gain. But `watch.on_change(vecfile.on_epoch_change)` and `watch.on_relocated(vecfile.forget_corpus)` are still written in the test, and no production code wires them yet (`grep` of `src` shows the two names only in `vecfile.py`). The docstring calls it "the engine's wiring". If the engine later forgets to connect them, this test stays green. It also writes `SimpleNamespace` stand-ins into `CACHE._entries`. |
| Evidence | `grep -rn "on_epoch_change\|forget_corpus" src` (definitions only). The removed stand-in test's remap-on-generation-change case is covered by `tests/storage/test_vecfile.py` (`test_epoch_change_rechecks_and_forget_unmaps__STO_116__STO_123`, `test_vector_file_checks__...`). |
| Suggested fix | Reword the docstring to "the callbacks, through the real watch" and add the wiring test when the engine builds `CorpusHandles` (give it a requirement and milestone). |

### U4a-F7 (nit): the `tests/tiers` tie-break fix cites the wrong requirement; the counter problem is contained

| Field | Content |
|---|---|
| Requirement | TIR-027, TIR-125 (the order), STO-283 (what the test is for) |
| Where | `tests/tiers/test_indexing.py:770` (comment cites MST-064) |
| Scenario | The comment says the earliest `generated_at` wins "(MST-064)". MST-064 defines index text and says nothing about several prefixes; the order is stated in TIR-027 and TIR-125. The fix itself is sound: the test still checks that, with the rebuild state row deleted, the main table takes the new prefix and the new table is untouched; the yak artifact is now generated at 09:00 against the zebra artifact's 10:00 (`NOW` in `maint_fixtures.py`), so the result no longer depends on the artifact ids. |
| Evidence | Wider problem checked: I replaced `_serial` (the counter that feeds `seed_doc`'s URIs) in a scratch worktree by a random number source and ran `tests/tiers/test_indexing.py` 25 times, and with starting values 2, 3, 5, 7, 11 and 100: all 15 tests pass every time. So no other test in that file depends on the counter. `make_artifact` is imported by `test_rebuild.py` and `test_lease_start_checks.py`, which seed their own documents. |
| Suggested fix | Change the comment to cite TIR-027 and TIR-125; keep the lessons note the report suggests (a counter that feeds a content hash makes id tie-breaks order dependent). |

### U4a-F8 (nit, unverified): a killed worker leaves its lazily built template in the system temp directory

| Field | Content |
|---|---|
| Requirement | CLAUDE.md rule 8 (take care of this machine) |
| Where | `tests/support/db_fixtures.py:101` to `:108` (`tempfile.mkdtemp` with `atexit`) |
| Scenario | A test outside `tests/storage` that reaches `templates()` before any storage test in its process builds the templates in `tempfile.mkdtemp(prefix="retrellys-template-")`, cleaned only by `atexit`. A worker killed by a timeout or an interrupt skips `atexit` and leaves about 500 KB per kill. A normal `-n 2` run and a serial run both removed the directory (checked). Not reproduced for a kill. |
| Evidence | `atexit` does not run on SIGKILL; the three `retrellys-template-*` directories present while another agent's runs were live were not shown to outlive them. |
| Suggested fix | Settle with one kill test of a process that calls `templates()`; if it leaks, build under pytest's `tmp_path_factory` for every test through a root-level `conftest.py` fixture. |

### U4a-F9 (nit): small coupling and naming points

| Field | Content |
|---|---|
| Requirement | `.claude/rules/testing.md` |
| Where | `tests/storage/conftest.py:33`; `tests/support/store_fixtures.py:35`; `tests/storage/test_registry.py:391`, `:143` |
| Scenario | (a) The conftest reset is the only thing that keeps `test_corpus_store.py::test_fence_check_before_file_work__STO_197` free of an installed verifier (the file's own reset fixture was deleted). With the reset body removed, that is the one `storage-core` test that fails (793 passed, 1 failed), so the reset is covered, but only through an implicit dependency; `test_usage.py`'s `_process_state` also relies on the conftest having run first. (b) `make_registry` now writes the template into the data home before `SqliteRegistry` checks the path, so a test that wants "nothing is created in a refused folder" cannot use it; the new STO-234 test works around this by building the registry by hand. (c) The new STO-234 test's name says "or_network_path" but it checks only a synced folder; the network types are covered by `test_network_fs_types_refused__STO_013`. (d) `test_corpus_id_form_and_reserved_words__STO_017` is now a loop: the first failing id hides the others (the message names the id). |
| Evidence | Mutant run for (a); reading for the rest. |
| Suggested fix | Give `test_fence_check_before_file_work__STO_197` its own `set_lease_verifier(None)`; rename the STO-234 test; parametrize the id test again (the id cost is now one file copy). |

## Checked and found sound

- Template independence: `seed_database` copies one file, the template is closed to one file
  (`test_template_is_at_the_head_migration__STO_253` asserts no `-wal`/`-shm`), each copy gets
  its own `migrate.lock`, mode 0600, `corpus_meta` identity rows and registry row. A probe
  compared a copy with a real `create_corpus` table by table: only the times in F2 differ.
  Registry row, directory tree, schema, pragmas and `st_mode` equal a real creation.
- Under xdist each worker builds its own template under its own pytest base directory; a
  non-storage test builds lazily and the directory is removed at exit (checked with `-n 2` and `-n 0`).
- Planted faults I ran in a scratch worktree at 267bf0d, each failing the stated tests: T1
  (identity not rewritten: 3 failed, including `test_rows_reach_one_corpus_uid__DAT_002`); T2
  (`created_at` row missing: 2 failed); the `seed_database` "target exists" guard removed (6 failed:
  upgrade tests, the two-corpora tests and the read-only registry test); L5 (directories 0755:
  4 failed); C2 and C3 (`close()` not closing, `_conn` kept: `test_store_is_closed_cleanly__STO_017`
  fails for both); R3 (`set_status` guard lost: the `artifacts` case fails); S2 (`source_id`
  ignores the uid: `test_rows_reach_one_corpus_uid__DAT_002` fails, the old test fails too); L3
  (NFC normalisation of the data home: `test_nfd_path_on_macos__STO_013` fails; the old test
  passed); N2 and "forget drops every corpus" (`test_vector_file_holder_plugs_into_the_watch__STO_153`
  fails); U1 (`corpus_counts` split into two read transactions: `test_corpus_counts_in_one_snapshot__STO_302`
  failed in 8 of 8 runs with 50 commits, so the cut from 200 is safe); the conftest reset removed
  (one test fails, see F9).
- Traceability: `tools/trace_check.py` at 2588623 and 267bf0d gives M0 untested 0, M1 P1 untested 0,
  M1 I1 untested 1 (RDM-225), identical. Every removed or merged test I checked still has a
  covering test: STO-257 (upgrade tests run in `test_each_migration_has_upgrade_test`, whose set
  equality check remains), STO-251 (header and package location asserted there), STO-270
  (`test_querylog.py:54` and `test_sqlite.py:124` hold application id, auto_vacuum, secure_delete),
  STO-100/101 (behaviour tests), DAT-071 (the column partition plus the update tests), MST-041 and
  STO-320 (the parametrized protocol test keeps its mapped name; the RDM-203 mapping passes), STO-016
  and STO-017 (registry contract suite).
- Audit items for Task 11's files: every non-KEEP item is done, merged with a stated reason
  (`test_record_pending_approval_inserts_a_row__D_102` kept for its column checks; MST-120 kept
  because the frozen M0 plan names the test), or is a cost item the plan does not require for these
  files. No file of Task 12 (`test_vecfile.py`, `test_rebuild.py`, `test_slots.py`) and none of
  Task 8's files is in the commit.
- `make_corpus` against `create_corpus`: the private calls `_check_dir` and `_insert_corpus_row`
  keep the directory checks, notices and the registry's duplicate and write-bound logic in one place;
  the parity tests would fail if `create_corpus` gained a registry row or a subdirectory. The
  alternative (a public "register a built directory") does not exist, so I agree with the
  deviation as written; revisit when one does. It skips `_require_writable()`, which no test needs.
- Deferrals: agree to defer the helper moves (`seed_version`, `seed_artifact`, `make_artifact`)
  and the `seed_everything` sharing, with an ID and a milestone as rule 11 requires (no run time
  saved; the cross-module imports only couple collection order); agree with keeping the MST-120 test
  (a rename would break RDM-203); agree with leaving the `older` fixture (a deliberately old
  database). Disagree only with how the report words the import-check and keyword cases (F3).
- The conftest reset applies now to every `tests/storage` file; no module- or class-scoped
  fixture there installs a verifier, so a function-scoped reset cannot wipe one (the only
  non-function fixtures are the session templates and `test_keyword.py`'s read-only `shared_store`).
- Lint and format: `ruff check tests` and `ruff format --check tests` pass at 267bf0d.
- No local user path or personal name in the commit's added lines.

## Audit

The coordinator re-checked each finding against the code and the spec.

| ID | Decision | Outcome |
|---|---|---|
| U4a-F1 | Fix now, directly | Confirmed. New `test_create_corpus_refuses_a_corpus_directory_in_a_synced_folder__STO_234` (`corpora` symlinked into a `Dropbox` folder; skipped only when the account cannot create a directory link). Red on the mutant `self._check_dir(directory)` to `ensure_data_home(directory, allow_unsafe=True)` in `create_corpus` (scratch worktree), green on the real code |
| U4a-F2 | Accepted | No requirement compares `changed_at` or `applied_at` with a copy's `created_at`; the copy's own identity and `created_at` are rewritten, which is what U4a's focus asks |
| U4a-F3 | Fix now, directly | The two lines of `docs/plans/reports/m1-i1-task-11.md` corrected in place (a record's error) |
| U4a-F4 | Fix now, directly | The baseline report's "After Task 11" paragraph now says the two runs are not like for like; the comparable figures come with the budget report at C3 |
| U4a-F5 | Accepted | The write-method list is explicit; a new write method arrives with its own requirement and test. Not worth an introspection guard now |
| U4a-F6 | Accepted | The STO-153 holder test's wiring is its point; the private `CACHE._entries` write is a test seam already used elsewhere |
| U4a-F7 | Fix now, directly | The comment in `tests/tiers/test_indexing.py` cites TIR-027 (earliest `generated_at`, then lowest `artifact_id`) |
| U4a-F8 | Accepted | Unverified; at most one 500 KB file per killed worker in the system temp directory, which the OS clears |
| U4a-F9 | Accepted | The conftest reset applies to every storage test by design; the coupling is documented in `tests/storage/conftest.py` |

Counts: 4 fixed, 5 accepted. U4a is closed; Tasks 12 and 13 may start once U3a is audited.
