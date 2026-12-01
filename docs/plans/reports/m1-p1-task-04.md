# M1 P1 Task 4 report: M1 schema migrations, the visible set, private directories, older-database read path

| | |
|---|---|
| Task | Task 4 of `docs/plans/2026-11-29-m1-p1-storage-core.md` (wave 1, review unit R1) |
| Agent | `implementer`, 2026-11-30 |
| Result | Every Task 4 test passes on Python 3.13 and 3.12. **Two M0 tests in files Task 4 does not own now fail because of the schema change** (section 6). Each needs a one-line fix. Not committed |

## 1. Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/migrations/corpus/0002_m1.sql` | New. Header `-- additive: true`, `-- rebuilds: chunk_fts`. The twelve corpus tables of the plan's table, the two `corpus_meta` rows (`keyword_options`, `artifact_seq_high`) and the two triggers (`origin_records_keep`, `derived_artifacts_fixed`). Comments do not name the keyword table; only the header and the statements do |
| `src/retrellysrag/storage/migrations/registry/0002_m1.sql` | New. Header `-- additive: true`. `profiles`, `audit_events`, `snapshots`, `worker_leases.released_at`, the five `corpora` columns, and `UPDATE corpora SET updated_at = registered_at` |
| `src/retrellysrag/storage/migrate.py` | `REBUILD_PENDING_KEY`; `MigrationDeferred`, `MigrationLockHeld`, `MigrationPending(found, expected)`; `probe_version(path)`; `open_for_read(..., migrate=True)`; `open_for_write(..., wait=True)` with the no-wait branch `_migrate_without_waiting`; the `keyword_rebuild_pending` statements in `_apply_script` |
| `src/retrellysrag/storage/corpus.py` | `VISIBLE_TABLES` adds six tables (each with a comment giving its reasons); `CORPUS_SUBDIRS = ("vectors", "evals")`; `open(..., *, migrate=True)`; a write open creates `CORPUS_SUBDIRS` through `private_dir`; the read path `_migrate_before_read` with `_read_only_cause` and `_version_unchanged` |
| `src/retrellysrag/storage/registry.py` | `create_corpus` creates `vectors/` and `evals/` through `private_dir`; `require_version(needed)`, which compares against the `user_version` read once at open |
| `src/retrellysrag/security/files.py` | SEC-220 modes: `private_dir` creates each missing ancestor with `0o700` and then `chmod`s it; `private_file` uses `O_EXCL` with `0o600` and then `fchmod`s it. Existing paths are untouched. Mode calls are skipped on Windows. The umask is never changed |
| `tests/storage/test_m1_schema.py` | New: 21 tests (section 3) |
| `tests/support/schema_fixtures.py` | `open_db(scripts_dir=, path=)`; `m0_scripts`; `user_tables`; M0/M1 inserter split (`insert_corpus_rows_m0`/`_m1`, `insert_registry_rows_m0`/`_m1`); upgrade checks `check_corpus_0002` and `check_registry_0002`, registered as `("corpus", 2)` and `("registry", 2)` |
| `tests/storage/test_schema.py` | Brought to the M1 schema (section 5, deviation 5) |
| `tests/storage/test_corpus_store.py` | `schema_version` equals the code's highest corpus migration |

`storage/__init__.py` is Task 5's file, so it does not export the new names. Callers import `MigrationPending` and the others from `retrellysrag.storage.migrate`.

## 2. Red run (on M0 code, in a scratch worktree)

I ran this in `git worktree add --detach <scratchpad>/wt4 HEAD` (HEAD was d470d1a), with the four test files copied in, using
`timeout 600 uv run pytest tests/storage/test_m1_schema.py tests/storage/test_schema.py tests/storage/test_corpus_store.py -q --tb=line`.
Afterwards I removed the worktree with `git worktree remove --force`.
Result: **24 failed, 25 passed, exit 1**.

| Test | Failure on M0 code |
|---|---|
| `test_m1_corpus_tables_and_columns__STO_257` | `AssertionError: assert {'chunk_place...letters', ...} == {'chunk_fts',...ettings', ...}` (tables missing) |
| `test_m1_triggers_refuse_writes__STO_252` | `Failed: DID NOT RAISE IntegrityError` |
| `test_m1_registry_tables_and_columns__STO_257__STO_342` | `AssertionError: assert frozenset({'a... 'snapshots'}) <= {'corpora', '...orker_leases'}` |
| `test_m0_corpus_with_rows_upgrades__STO_257` | `AssertionError` in `schema_fixtures.py` (still version 1) |
| `test_m1_script_headers__STO_251__STO_252__STO_255` | `IndexError: list index out of range` (`known()` has one script) |
| `test_m0_corpus_with_indexed_chunks_gets_rebuild_pending__STO_257` | `AssertionError: assert 1 == 2` |
| `test_rebuild_pending_row_is_durable__STO_255` | `AssertionError: assert (1 == 2)` |
| `test_m1_visible_set__STO_151` | `AssertionError: assert frozenset({...}) == frozenset({...})` (M0's set lacks the six tables) |
| `test_embeddings_has_no_foreign_key_to_chunks__STO_073` | `AssertionError: assert set() == {'embedding_spaces'}` (no such table) |
| `test_embedding_ids_never_reused__STO_120` | `sqlite3.OperationalError: no such table: embedding_spaces` |
| `test_chunk_fts_present_and_contentless__STO_093` | `AssertionError: assert [] == ['heading', ... 'ident']` (no such table) |
| `test_private_modes_ignore_umask__SEC_220` | `AssertionError: ('0o0', 'p1')`: mode wrong under umask 0 |
| `test_corpus_dirs_vectors_evals_private__SEC_220` | `AttributeError: ... registry has no attribute 'private_dir'` (the spy target; see deviation 9) |
| `test_external_corpus_dirs_on_first_write_open__SEC_220__STO_015` | `AssertionError: assert False` (`vectors/` not created by the write open) |
| `test_older_corpus_read_migrates_first__STO_253` | `sqlite3.OperationalError: no such table: corpus_settings` |
| `test_report_only_read_leaves_older_corpus_unchanged__STO_253` | `AttributeError: module ... migrate has no attribute 'MigrationPending'` |
| `test_older_corpus_read_refused_when_migration_impossible__STO_253` | `Failed: DID NOT RAISE RagError` (M0 opens the old database) |
| `test_older_corpus_read_backup_failure_is_too_new__STO_253` | `Failed: DID NOT RAISE RagError` |
| `test_older_corpus_read_ignores_registry_writability__STO_253__STO_034` | `sqlite3.OperationalError: no such table: corpus_settings` |
| `test_older_corpus_read_never_waits_for_the_lock__STO_253` | `Failed: DID NOT RAISE RagError` (M0 neither migrates nor refuses) |
| `test_readonly_older_registry_answers_m0_reads__STO_034__STO_253` | `AttributeError: 'SqliteRegistry' object has no attribute 'require_version'` |
| `test_schema.py::test_each_migration_has_upgrade_test__STO_257[corpus]`, `[registry]` | `no such table: corpus_settings` / `profiles` (the base check inserts M1 rows) |
| `test_schema.py::test_scripts_ship_in_the_package__STO_251` | `AssertionError: assert False` (no `0002_m1.sql`) |

## 3. Requirement IDs now covered by passing tests

| ID | Test(s) in `tests/storage/test_m1_schema.py` unless named |
|---|---|
| STO-257 (M1 part) | `test_m1_corpus_tables_and_columns__STO_257`, `test_m1_registry_tables_and_columns__STO_257__STO_342`, `test_m0_corpus_with_rows_upgrades__STO_257`, `test_m0_corpus_with_indexed_chunks_gets_rebuild_pending__STO_257`; `test_schema.py::test_each_migration_has_upgrade_test__STO_257` (versions 1 and 2) |
| STO-251, STO-252 (M1 part), STO-255 (migration side) | `test_m1_script_headers__STO_251__STO_252__STO_255`, `test_rebuild_pending_row_is_durable__STO_255`, `test_m1_triggers_refuse_writes__STO_252` |
| STO-151 (M1 part) | `test_m1_visible_set__STO_151` |
| STO-073 | `test_embeddings_has_no_foreign_key_to_chunks__STO_073` |
| STO-120 (schema clause) | `test_embedding_ids_never_reused__STO_120` |
| STO-093 (schema clause) | `test_chunk_fts_present_and_contentless__STO_093` |
| SEC-220 | `test_private_modes_ignore_umask__SEC_220`, `test_corpus_dirs_vectors_evals_private__SEC_220`, `test_external_corpus_dirs_on_first_write_open__SEC_220__STO_015` |
| STO-253 (M1 part: read path and report-only read) | `test_older_corpus_read_migrates_first__STO_253`, `test_report_only_read_leaves_older_corpus_unchanged__STO_253`, `test_older_corpus_read_refused_when_migration_impossible__STO_253`, `test_older_corpus_read_backup_failure_is_too_new__STO_253`, `test_older_corpus_read_ignores_registry_writability__STO_253__STO_034`, `test_older_corpus_read_never_waits_for_the_lock__STO_253`, `test_readonly_older_registry_answers_m0_reads__STO_034__STO_253` |
| STO-342 (schema: `released_at`) | `test_m1_registry_tables_and_columns__STO_257__STO_342` |

## 4. Error classes (choice 4's boundary) and the test of each

| Error during the read-path migration | Class | What the caller gets | Test |
|---|---|---|---|
| File or directory not writable (`os.access`) | fail (that corpus) | `STO_SCHEMA_TOO_NEW`, not retryable, nothing written | `..._refused_when_migration_impossible` (read-only file on all systems; POSIX directory `0o500`) |
| Backup copy cannot be created (`PermissionError`, or `EACCES`/`EPERM`/`EROFS`, SQLite read-only or cannot-open) while the source's version is unchanged | fail (that corpus) | `STO_SCHEMA_TOO_NEW`, one warning naming the cause type | `..._backup_failure_is_too_new` (patched creation on all systems; POSIX real `0o500` backup directory) |
| `MigrationLockHeld`: another process's lock, another thread's mutex, or this process holding `migrate.lock` without the mutex | retry | `STO_DB_BUSY`, retryable, at once (asserted under 2 s), message "The corpus is being upgraded by another process; retry shortly.", `detail = {"reason": "migrating"}`; the other holds stay intact | `..._never_waits_for_the_lock` (child process, thread, own hold) |
| `STO_MIGRATION_NO_SPACE` | retry after freeing space | raised as is, retryable | `..._never_waits_for_the_lock` (`free_bytes` patched to 0) |
| `STO_MIGRATION_FAILED`, `STO_DB_CORRUPT`, any other | halt | raised as is | Not tested on the read path. `_read_only_cause` returns None for any `RagError` code other than `STO_MIGRATION_FAILED`, and for a `STO_MIGRATION_FAILED` that does not wrap a permission or read-only error. The M0 tests cover the codes themselves |
| Report-only read (`migrate=False`) of an older corpus | report | `MigrationPending(found=1, expected=2)`; no lock (spy on `OsLock.try_acquire`/`acquire` sees no call), no file created or changed (digest plus name/size/mtime listing) | `test_report_only_read_leaves_older_corpus_unchanged__STO_253` |
| A read-only registry below a repository's declared version | fail (that repository) | `STO_SCHEMA_TOO_NEW`, not retryable; M0 reads still answer; registry bytes unchanged | `test_readonly_older_registry_answers_m0_reads__STO_034__STO_253` |

## 5. Deviations and assumptions

1. **`open_for_read` keeps M0's return type.** The plan's Interfaces show `def open_for_read(self, path, cfg, *, migrate: bool = True) -> sqlite3.Connection`. M0 returns `tuple[sqlite3.Connection, list[Notice]]`, and existing callers unpack it. I kept the tuple and added only the keyword argument.
2. **The read path uses `probe_version`, not `inspect_database`, for the version check.** The plan's step 5 says to read `inspect_database(db_path).user_version`. `inspect_database` opens a read-write connection. On a WAL file that connection can checkpoint or create `-shm`, and on a read-only file it is the first thing to fail. `probe_version` writes nothing. When the probe raises (a missing or foreign file), the read falls through to M0's `open_for_read`, so those errors are unchanged. `_version_unchanged` still uses `inspect_database`, as the plan's error table says, but only after a migration has failed.
3. **`_apply_script` keeps its M0 signature.** The run's start version is passed as the instance attribute `Migrator._run_from`, not as a parameter. `tests/support/migrate_proc.py`, which is not mine, replaces `_apply_script` with a two-argument function. A keyword parameter broke `test_two_processes_one_migrates__STO_253` and `test_kill_between_scripts_resumes__STO_253` (seen, then fixed this way).
4. **Small schema strengthenings beyond the plan's table.** None changes a column, key or index the plan names:
   - `NOT NULL` on every new `TEXT PRIMARY KEY`. A rowid table otherwise accepts a null key.
   - `CHECK (n_rows >= 0)`, `CHECK (n_cols >= 0)` and `CHECK (file_generation >= 0)`.
   - `CHECK (size_bytes IS NULL OR size_bytes >= 0)` as the plan says.
   - `index_text_sha256` is checked to be 64 lowercase hex characters (the plan says "64 hex"; M0's hash columns check only the length).
   - `body_json` columns are `NOT NULL DEFAULT '{}'` with `json_valid`. The plan says "(json)" and does not say whether they may be null.
   - `golden_entries.source_id` and `content_sha256`, and `table_cells.text`, are `NOT NULL`, because the plan marks only the nullable columns "(null)".
5. **Other M0 tests changed in files I own.** The plan names two `test_schema.py` tests, but the M1 schema also broke three more:
   - `test_rows_reach_one_corpus_uid__DAT_002`: foreign keys may now point at M1 tables; the check is still that every reference stays in the corpus database.
   - `test_worker_leases_and_approvals_columns__STO_196__STO_160`: the column sets gain `released_at` and the five `corpora` columns.
   - `test_epoch_row_chunk_seq_and_without_rowid_tables__STO_150`: "the first migration creates no keyword index" is now checked on a version-1 database.
6. **Extra test.** `test_m1_triggers_refuse_writes__STO_252` exercises the two triggers. STO-252's M1 part names "triggers that refuse writes"; the plan has no test for that. DAT-038 and DAT-146 stay with Tasks 13 and 15.
7. **The WAL probe path.** It opens `Path.resolve().as_uri() + "?mode=ro"`, not `long_path`. A Windows path over 260 characters is therefore not supported by the probe while a `-wal` exists; the header path uses `long_path`.
8. **The report-only test with a non-empty `-wal`** compares `corpus.db`'s digest and the set of file names, not `-shm`'s modification time, because a read-only connection may touch `-shm`. The plan asks only that it "gives the same result". The test also proves the probe reads through the WAL: `user_version` is set to 2 in the WAL only, the header still says 1, and `probe_version` returns 2.
9. **The red failure of `test_corpus_dirs_vectors_evals_private__SEC_220`** was the spy's `monkeypatch.setattr` target missing on M0 (`registry.private_dir`), not the mode assertion. The mode clause also fails on M0, as `test_private_modes_ignore_umask__SEC_220` shows.
10. **The SEC-220 corpus-dirs test builds its `ConfigService` directly.** The shared `config_service` helper creates the data home with a plain `mkdir` (mode `0o755`), which would hide what the registry's `ensure_data_home` creates.
11. **`wait=False` creates `migrate.lock` before it tries the mutex**, in M0's order. An ordinary read of an older corpus can therefore create that file; a report-only read never reaches this code.
12. **The no-wait test's thread case runs after the child process has exited**, so the thread can hold both the mutex and the OS lock. The plan's order has the child still holding the lock at that point.
13. **`private_dir` raises `FileExistsError` when a file sits at the path**, as M0's `mkdir(exist_ok=True)` did.

No spec text contradicted the plan. The spec sentences I relied on:
- Spec 02 section 14's corpus row: "A file or directory that is not writable … gives `STO_SCHEMA_TOO_NEW` … so does a migration that fails creating its backup copy or the database's journal for lack of permission while the source is unchanged."
- The report-only paragraph: "when the corpus has no `-wal` file, or an empty one, it reads them from the database header … otherwise through a read-only connection."
- SEC-220: "each is created with the requested mode, which the umask can only narrow, and then set to it exactly … The umask is never cleared."

## 6. Not complete: two M0 tests in files Task 4 does not own fail

Both fail because of the new schema, and neither file is in Task 4's ownership row. I did not change them.

| Test | Cause | One-line fix |
|---|---|---|
| `tests/storage/test_registry.py::test_create_and_delete_corpus__STO_017` (line 72) | `meta["schema_version"] == "1"` pins M0's version | Compare with `str(Migrator("corpus").known()[-1].version)` |
| `tests/storage/test_copy.py::test_copy_leaves_cache_tables_empty__STO_300` (line 133) | It plants `CREATE TABLE result_cache (k TEXT, v TEXT)`, and the M1 script now creates the real `result_cache` (`table result_cache already exists`) | Use `CREATE TABLE IF NOT EXISTS` for `llm_cache` only, and insert a real `result_cache` row (`cache_key, home_epoch, epochs_json, created_at, last_used_at, value_z`) |

## 7. Commands and results

Other agents (Tasks 5, 7, 9) worked in the same tree, so these runs include their uncommitted files.

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_m1_schema.py tests/storage/test_schema.py tests/storage/test_corpus_store.py -q` | 49 passed, exit 0 |
| `timeout 900 uv run pytest tests/storage -q` (Python 3.13) | 401 passed, 2 failed (section 6), 1 deselected, exit 1 |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage -q` | 401 passed, 2 failed (the same two), 1 deselected, exit 1 |
| `timeout 900 uv run pytest tests --ignore=tests/storage -q` (3.13; looking for fallout outside storage) | 806 passed, 2 deselected, exit 0 |
| `uv run ruff check` on the eight Task 4 Python files | All checks passed, exit 0 |
| `uv run ruff format --check` on the same files | 8 files already formatted, exit 0 |

Only macOS was run locally. Windows has its own branches in tests 11 to 13, 16 and 17 (read-only attribute; no mode checks; patched backup only), and CI must confirm them.
