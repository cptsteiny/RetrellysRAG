# M1 I1 Task 11: template database and the storage data files

Task: Task 11 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` ("Template database and the
storage data files", plan choice 6). Audit source: `docs/plans/reports/test-audit-storage-data.md`,
for the data-file tests only. `test_vecfile.py`, `test_rebuild.py` and `test_slots.py` are Task 12.
Task 8's files (`tests/support/timing.py`, `tests/support/lease_kit.py`,
`tests/tools/test_timing_scan.py`, `tests/storage/test_lease*.py`) were not edited and are not in
the commit.

## Summary

- Per-worker template databases (corpus, registry, query log) are built once at the head
  migration and copied for each test by `make_registry`, `make_env` and `open_db`. The copy gets
  its own `corpus_uid`, `corpus_id`, `created_at` and registry row.
- Every non-KEEP audit item for the files above is done except the ones listed under
  "Declined or deferred".
- Results: full parallel run on 3.13 and 3.12 both 2,033 passed; `--serial` 11 passed;
  `storage-core` 709 tests in 29.86 s before, 794 in 21.34 s after.

## Items handed over, and how each was met

| Dispatch item | How met | Test |
|---|---|---|
| Copies are independent | A write to one copy leaves another unchanged, for corpus and registry | `test_two_copies_are_independent__STO_017`, `test_registry_copies_are_independent__STO_017` |
| Template is at the head migration | Every kind compared with the head version and `application_id` | `test_template_is_at_the_head_migration__STO_253[corpus\|registry\|querylog]` |
| Two corpora in one test have distinct UIDs and ids | Two `make_corpus` records compared | `test_two_corpora_in_one_test_have_their_own_identity__STO_017` |
| Registry row holds the copy's path | Row path compared with the corpus directory | `test_a_corpus_is_registered_at_the_copys_own_path__STO_016` |
| Planted fault "identity not rewritten" | Fault T1 fails two tests (below) | as T1 |
| A copy is the database the scripts make | Schema, pragmas, directory tree and `st_mode` equal a migrated one | `test_a_copy_equals_the_database_the_scripts_make__STO_253`, `test_a_template_corpus_is_laid_out_like_a_created_one__STO_017` |
| No script runs for a copy | `Migrator._apply_script` counted | `test_no_migration_script_runs_for_a_copy__STO_253` |
| The template carries no identity | The three identity keys absent | `test_the_template_has_no_identity_to_share__STO_017` |

## Files

Created: `tests/storage/conftest.py` (session template build, per-test reset of `vecfile.CACHE`
and the lease verifier and lost handler, replacing the per-file copies), `tests/storage/test_template_db.py`
(11 tests, 13 cases), `tests/storage/test_repo_read_txn.py` (one test, three cases:
chunks, documents, artifacts), `docs/plans/reports/m1-i1-task-11.md`.

Changed, shared helpers: `tests/support/db_fixtures.py` (`Templates`, `build_templates`,
`install_templates`, `templates`, `seed_database`), `tests/support/store_fixtures.py`
(`make_registry` copies the registry template; new `make_corpus`),
`tests/support/maint_fixtures.py` (`make_env` uses `make_corpus`),
`tests/support/schema_fixtures.py` (`open_db` copies the template when no scripts directory is
given).

Changed, tests: `test_schema.py`, `test_m1_schema.py`, `test_migrate.py` (one assertion),
`test_keyword.py`, `test_chunks.py`, `test_documents.py`, `test_artifacts.py`,
`test_embeddings.py`, `test_corpus_store.py`, `test_registry.py`, `test_protocols.py`,
`test_usage.py`, `test_paths.py`, `test_sqlite.py`, `test_notice.py`, `test_originals.py`,
`test_epoch.py` (the last two only use `make_corpus`).

Outside my file list: `tests/tiers/test_indexing.py` (one test, see "Open items").

Also appended: "After Task 11" in `docs/plans/reports/i1-parallel-baseline.md`.

## Requirement IDs covered by passing tests

STO-017, STO-016, STO-015, STO-250, STO-253, STO-051, STO-095, STO-100, STO-101, STO-153,
STO-155, STO-234, STO-012, STO-013, STO-019, STO-002, STO-050, STO-301, STO-302, STO-320,
MST-040, MST-041, MST-120, DAT-002, DAT-071, SEC-220.

## Red run (step 1)

New tests run on the pristine commit in a scratch worktree, with a stub `templates()` appended to
`tests/support/db_fixtures.py` so the module imports (the red without the stub is only an
`ImportError`):

```
FAILED test_template_is_at_the_head_migration__STO_253[corpus]    RuntimeError: no template database at HEAD
FAILED test_template_is_at_the_head_migration__STO_253[registry]  RuntimeError: no template database at HEAD
FAILED test_template_is_at_the_head_migration__STO_253[querylog]  RuntimeError: no template database at HEAD
FAILED test_the_template_has_no_identity_to_share__STO_017        RuntimeError: no template database at HEAD
FAILED test_no_migration_script_runs_for_a_copy__STO_253
    AssertionError: assert ['registry:1'...orpus:2', ...] == []   (Left contains 8 more items)
5 failed, 6 passed
```

The last failure is the behaviour: on the old code every `make_env`, `open_db` and
`make_registry` ran 8 migration scripts. The 6 that pass check copy properties the old code had
by construction (independence, identity, path); they are covered by the planted faults below.

## Planted faults

Every fault was planted in a scratch worktree on a copy of `src/` (the main tree is untouched),
the named tests run, and the fault removed. "Old tests" is the same fault against the tests at
the pristine commit; it is given where an old test existed for the behaviour.

### Template

| ID | Fault | New result | Test that fails |
|---|---|---|---|
| T1 | identity not rewritten (same uid and `created_at` for every copy) | 2 failed | `test_two_corpora_in_one_test_have_their_own_identity__STO_017`, `test_a_corpus_is_registered_at_the_copys_own_path__STO_016` |
| T2 | identity rows not written | 2 failed | same two |
| T3 | the copy is a hard link to the template | 7 failed | the independence tests and others |
| T4 | template built from the first script only | 5 failed | `test_template_is_at_the_head_migration__STO_253` and parity |
| T5 | registry row holds the wrong path | 4 failed | path and registry tests |
| T6 | `make_registry` migrates instead of copying | 1 failed | `test_no_migration_script_runs_for_a_copy__STO_253` |
| T7 | no `migrate.lock` beside the copy | 2 failed | the two parity tests |
| T8 | copy keeps mode 0644 | 1 failed (after adding the `st_mode` assertion; it survived before) | `test_a_copy_equals_the_database_the_scripts_make__STO_253` |

### Audit items

| ID | Fault | New tests | Old tests |
|---|---|---|---|
| S1 | a shipped script loses its additive header | 1 failed | not compared |
| S2 | `source_id` ignores the corpus uid (DAT-002) | 1 failed | not compared |
| S3 | corpus 0002 sets `artifact_seq_high` to 0 | 1 failed | not compared |
| M1 | a rollback script ships (MST-120) | 1 error (the test fails on the planted file) | not compared |
| M2 | pre-migration copy taken after the scripts ran (STO-253) | 1 failed | 2 failed |
| Q1 | query log `auto_vacuum` not set | 3 failed | not compared |
| Q2 | query log `secure_delete` off | 1 failed | not compared |
| K1 | malformed-expression message carries the sqlite text (STO-095) | 3 failed | 2 failed |
| K2 | unlisted sqlite message becomes a `ValueError` | 6 failed | not compared |
| R1 | `chunks.delete_tables` loses its write guard (STO-051) | 1 failed | not compared |
| R2 | `documents.append_event` loses its write guard | 1 failed | not compared |
| R3 | `artifacts.set_status` loses its write guard | 1 failed | passed (untested before) |
| R3b | `artifacts.rewrite` loses its write guard | 1 failed | passed (untested before) |
| D1 | touch context accepts `language` (DAT-071) | 1 failed | not compared |
| D2 | `source_modified_at` becomes changeable | 1 failed | 1 failed |
| A1 | `ArtifactRepo.create` ends the caller's transaction (MST-041) | 1 failed | passes the old text scan (the fault is an `END` statement, not the word COMMIT) |
| E1 | `rejected` never filled (STO-100) | 6 failed | not compared |
| E2 | `created` never filled (STO-101) | 1 failed | not compared |
| C1 | corpus store opens without the directory check (STO-234) | 1 failed | not compared |
| C2 | `close()` neither closes nor forgets the connection (STO-017) | 1 failed | passed |
| C3 | `close()` keeps the connection reference | 1 failed | passed |
| G1 | registry opens a synced data home (STO-234) | 1 failed | not compared |
| G2 | `register()` skips the path check (STO-015) | 1 failed | not compared |
| G3 | taken id refused with the wrong code (contract suite) | 1 failed | not compared |
| G4 | unknown corpus gives the wrong code | 1 failed | not compared |
| G5 | `create_corpus` accepts a reserved id | 1 failed | not compared |
| P1 | a protocol method returns a `sqlite3.Row` (MST-041) | 2 failed | not compared |
| P2 | a contract suite has no tests (STO-320) | 1 failed | passed |
| P3 | importing storage loads `sqlite3` (MST-040) | 1 failed | not compared |
| P4 | one storage submodule fails to import on its own | 1 failed | not compared |
| U1 | coverage read in a second read transaction (STO-302) | 1 failed | not compared |
| U2 | `disk_usage` drops the figure crops (STO-301) | 1 failed | not compared |
| L1 | `Box Sync` dropped from the sync names (STO-013) | 2 failed | 2 failed |
| L2 | `tmpfs` dropped from the known local types (STO-012) | 1 failed | 2 failed |
| L3 | data home path is NFC-normalised | 1 failed | passed |
| L4 | the cache-dir writer scan misses a writer (STO-019) | 1 failed | not compared |
| L5 | directories created with 0755 (SEC-220) | 1 failed | passed |
| L6 | files created with 0644 | 1 failed | passed |
| L7 | `private_dir` does not reset an existing directory's mode | 1 failed | passed |
| Z1 | `connect()` skips the SQLite check (STO-002) | 1 failed | not compared |
| Z2 | `synchronous` ignores the configuration (STO-050) | 1 failed | not compared |
| N1 | `on_epoch_change` marks nothing (STO-153) | 1 failed | not compared |
| N2 | `mark_recheck` marks every corpus | 1 failed | passed |
| N3 | `forget_corpus` drops nothing (STO-155) | 1 failed | 1 failed |

"Not compared" means I did not run that fault against the old tests; it does not claim they pass.
Where the old tests passed, the item was a real gap that the new tests close (C2, C3, L3,
L5 to L7, R3, R3b, A1's text scan, N2, P2). The changed tests were also run on the pristine
commit in a scratch worktree; the two worktrees were removed at the end.

## Guards and branches the task adds

| Guard or branch | Test | Mutant that fails it |
|---|---|---|
| `seed_database` returns `False` when the target exists, so an existing database is never overwritten | `test_two_copies_are_independent__STO_017` | T3 |
| Identity rewritten after the copy (`corpus_uid`, `corpus_id`, `created_at`) | `test_two_corpora_in_one_test_have_their_own_identity__STO_017` | T1, T2 |
| Registry row written with the copy's path | `test_a_corpus_is_registered_at_the_copys_own_path__STO_016` | T5 |
| `migrate.lock` created beside the copy (a real creation makes it) | parity tests | T7 |
| `private_file` on the copy before the bytes land (SEC-220) | `test_a_copy_equals_the_database_the_scripts_make__STO_253` | T8 |
| Autouse reset of `vecfile.CACHE` and the lease hooks | the whole storage suite (state leaks show as order-dependent failures in `test_notice.py`, `test_corpus_store.py`) | not mutated; see "Assumptions" |

Error classes: the task adds no handler that maps errors to retry, pause, fail or halt.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 271 files already formatted |
| `uv run pytest` (parallel, 3.13) | 2033 passed in 88.5 s |
| `uv run --isolated --python 3.12 pytest` | 2033 passed in 103.2 s |
| `uv run pytest --serial` | 11 passed, 2036 deselected |
| `uv run pytest --suite storage-core --durations=12` | 794 passed in 21.34 s |

Two earlier full runs each failed once on `tests/tiers/test_indexing.py::test_dual_writes_while_keyword_rebuild_runs__STO_283`
(3.13 and 3.12). That is an existing order-dependent defect, fixed as described below; both
full runs after the fix passed. An earlier full run failed RDM-203 (see Deviations 1); fixed.

## Open items

- `tests/tiers/test_indexing.py::test_dual_writes_while_keyword_rebuild_runs__STO_283` is outside
  my file list. It failed in about half of the full runs. Cause: `seed_doc` numbers its sources
  from a module counter, so chunk ids, and with them the artifact ids, depend on how many tests
  ran before in the worker. `ArtifactRepo.valid_context_prefix` picks the earliest `generated_at`,
  then the lowest `artifact_id` (MST-064), and the test assumed the second (yak) artifact won
  the id tie. Reproduced by advancing the counter by 0 to 7 before the test: it passes or fails
  by id order, on the pristine commit as well (counter 1 and 3 fail there). Fix: the yak artifact
  is generated at `2026-11-20T09:00:00.000Z`, earlier than the zebra one, so it wins by the first
  key of the order the spec states. Counter 0 to 9 all pass after the fix. No other file
  was touched. The coordinator may want a lessons note: a counter that feeds a content hash
  makes tie-breaks on ids order-dependent.
- Task 8: the storage conftest reset and the templates apply to the lease files too; Task 8's
  measurement runs must start after this commit. I did not edit its files, and the
  `storage-core` figures above include whatever state its files were in at the time.

## Deviations and assumptions

1. MST-120: the audit proposes merging `test_forward_only_numbered_with_backup__MST_120` into
   `test_migration_lock_space_backup_and_failure__STO_253`. I kept it. The frozen M0 plan's map
   cites that test by name and `test_protocol_returns_are_model_dataclasses__MST_041` by name
   (RDM-203), and the full run failed when I had renamed them. The MST-041 protocols test was
   given back its mapped name; the MST-120 test is at its pristine text, with one assertion
   added to `test_migrate.py` (the `u`-table backup).
2. `make_corpus` calls `registry._check_dir` and `registry._insert_corpus_row`, two private
   methods of `SqliteRegistry`. A public `create_corpus` migrates `corpus.db`, which is what the
   template avoids. Spec text read: STO-017 (creation lays out the directory, migrates, inserts
   the row), STO-253 (a current database needs no lock). If the registry gains a public way to
   register an already built directory, `make_corpus` should switch to it.
3. `seed_database` creates `migrate.lock` itself: `Migrator.open_for_write` creates none for a
   current database, but a real creation leaves one, so the tree matches.
4. Autouse reset in `tests/storage/conftest.py` is not mutation-tested directly: it removes
   state the earlier per-file fixtures removed, and a leak shows as order-dependent failure.
5. The temporary template directory falls back to a lazy build with an `atexit` cleanup when a
   test outside `tests/storage` calls `templates()` (the `tests/tiers/test_indexing.py` helpers
   do, through `make_env`).

### Declined or deferred (with reason)

- Shared `store` for the keyword cases (audit COST items for `test_keyword.py`,
  `test_registry.py`): the malformed and error-message cases share a module-scoped
  `shared_store` (`test_keyword.py`); the options and rebuild-row cases keep a function-scoped
  store, since with the template a corpus costs a file copy. (Corrected after review U4a-F3.)
- Moving `seed_version`, `seed_artifact` (`test_keyword.py`) and `make_artifact`
  (`tests/tiers/test_indexing.py`) to `tests/support/`, and the shared `seed_everything`: not
  done; audit "cheapest first" item 3. They save no run time. The coordinator may defer them
  with an ID.
- The `run_py_pool` helper in `tests/support/procs.py` (audit item 6): not added. The import
  check (`test_importing_storage_is_cheap_and_cycle_free__MST_040`, `test_protocols.py`) already
  starts its interpreters together inline; the multi-holder slot tests that remain are Task 12's.
  (Corrected after review U4a-F3.)
- The `older` fixture (`test_m1_schema.py`, a v1 corpus with its own registry per test, 7 tests)
  is left as it is: it builds a deliberately old database, which the head-migration template
  cannot stand in for.
- `test_record_pending_approval_inserts_a_row__D_102` is kept although the audit proposes a
  merge: the contract test it duplicates (`test_pending_approval_is_recorded__STO_034`) checks only
  the `ap_` prefix, while this test checks every stored column (state, `decided_at`, timestamp
  form, non-ASCII parameters).
- `test_querylog.py` and `test_approvals.py` are unchanged: the audit marks them KEEP.
- The frozen Phase 1 plan and its reports name tests removed or renamed here in prose; they are
  records and are not reworded.

## Proposed CH rows

None. No plan, spec or kickoff text was changed. (The baseline report is a record and was added
to at the end.)

## Not completed

Nothing from the dispatch is left open except the items above.
