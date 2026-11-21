# M0 review fix, storage unit S2: migrations, SQLite layer, configuration rule

Scope: R1-F2, R1-F9 (`m0-r1-storage-concurrency.md`), R3-F2, R3-F8 (`m0-r3-test-quality.md`),
the STO-287 hint, and STO-199 (new M0 requirement). Spec 02 as re-approved on 2026-11-21.
Nothing committed.

## Changes

| Item | Code | Tests |
|---|---|---|
| R1-F2 (blocker), STO-253 step 3 | `storage/migrate.py` `_backup`: a leftover `<final>.tmp` (and its `-journal`) is removed first by the file retry rule (STO-140; 5 retries, 50 to 200 ms); one that still cannot be removed logs a warning and raises `STO_MIGRATION_FAILED` naming it. A copy error is `STO_MIGRATION_NO_SPACE` when the disk is full, `STO_DB_CORRUPT` only when `quick_check` of the source then fails, otherwise `STO_MIGRATION_FAILED` naming the backup file. A failed copy's temporary file is removed (best effort). New seams: `_copy_database`, `_unlink`, `_sleep`. `storage/sqlite.py`: new `is_disk_full`, `quick_check_ok`. | `test_leftover_partial_backup_is_replaced__STO_253` (partial and random leftovers × corpus and registry), `test_backup_copy_errors_name_the_backup__STO_253` (corpus, registry), `test_backup_copy_error_on_corrupt_source_is_db_corrupt__STO_253`, `test_leftover_temp_that_cannot_be_removed__STO_253` |
| R1-F9, STO-251, STO-253 step 4 | Header `-- foreign_keys: off` parsed into `Migration.foreign_keys_off`. For such a script: `PRAGMA foreign_keys = OFF` before `BEGIN`, script plus bookkeeping in one transaction, `PRAGMA foreign_key_check` before `COMMIT`, rollback and `STO_MIGRATION_FAILED` naming the first violation (message and `detail.violation`), and `foreign_keys = ON` in a `finally`. The commit is `conn.execute("COMMIT")`, because `executescript` commits an open transaction before it runs. | Fixtures `migrations_fk_rebuild`, `migrations_fk_dangling`. `test_foreign_keys_off_rebuild_keeps_children__STO_251__STO_253` (child rows kept, `integrity_check` ok, FK still binds), `test_foreign_keys_on_by_default_refuses_rebuild__STO_251`, `test_foreign_keys_off_dangling_reference_refused__STO_253`, `test_foreign_keys_back_on_after_failed_script__STO_253` |
| R3-F2, STO-002 | none (behaviour was right) | `test_sqlite_features_checked_not_only_version__STO_002`: the probe is true on the managed SQLite, false when FTS5 or `RETURNING` is refused, and `check_sqlite` refuses 3.50.0 without features |
| R3-F8, STO-253 steps 2 and 5 | none | `test_migration_logs_counts_and_space_factor_pinned__STO_253`: `ceil(1.19 × size)` gives `STO_MIGRATION_NO_SPACE`, `ceil(1.2 × size)` migrates; exactly one info record with the from and to versions and script count, holding no path, file name or data-home text |
| STO-287 | `storage/codes.py`: `STO_SCHEMA_TOO_NEW` hint set to the spec's text; message changed to "The database schema version does not match this version of the plugin." because it now also covers an older database | existing `tests/model/test_errors.py::test_storage_codes_match_spec_table__STO_287` passes, which checks all 22 rows |
| STO-199, CFG-103 | `config/registry.py`: new `CrossKeyRule(keys, holds, expected, owner)`, carried by every key it names (`KeySpec.rules`) so a registry rebuilt from `keys()` keeps it; `validate(..., cross_key=True)` checks it on the overlay view. `config/keys_m0.py`: `LAPSE_RULE`, factor 3 `[CAL]`. `config/userfile.py`: at load, per-key checks skip rules; then a rule broken by the layer's effective values ignores every rule key the layer sets (`invalid_value`). `config/service.py` `_check_result`: a write whose resulting file breaks the rule is refused as `CFG_VALUE_INVALID` instead of `CFG_FILE_INVALID`. | `tests/config/test_lapse_rule.py`: five tests named `__STO_199` (write refusals, the boundary of exactly 3×, validate with a view, load ignoring one or both keys with notices, a valid pair applied, and a result file that breaks the pair) |

## Existing tests changed to satisfy STO-199

| Test | Change | Why |
|---|---|---|
| `tests/config/test_takes_effect.py::test_takes_effect_restart_worker__CFG_919` | initial `lapse_s` 30 → 180 | it then writes `heartbeat_s = 60`, which 30 breaks |
| `tests/config/test_userfile.py::test_file_writes_conformance__CFG_911` (c) | concurrent writer key `data.worker.lapse_s` → `data.worker.election_poll_s` | writing `lapse_s` 1..15 against the default heartbeat 10 breaks the rule |

All other test configurations comply. `tests/storage/test_{worker,lease,multiprocess,slots}.py` (owned by S1) write `heartbeat_s = 1` before `lapse_s = 3`. Each write is checked against the effective pair, so this order is required. Written the other way round, `lapse_s = 3` would be refused against the default heartbeat of 10.

## Verification

| Command | Result |
|---|---|
| `uv run pytest -q tests/storage/test_migrate.py tests/storage/test_sqlite.py tests/config tests/model` | 250 passed, exit 0 |
| `uv run ruff check` on my files | exit 0 |
| `uv run ruff check` (whole repo) | exit 1: two F401 errors in `tests/storage/test_jobs.py` (S1's work in progress, not mine) |
| `uv run ruff format --check` on my files | exit 0 |
| `uv run pytest -q` (full suite) | 1055 passed, 1 failed: `tests/docs/test_roadmap_rules.py::test_m0_plan_maps_exactly_the_m0_ids__RDM_203`. The M0 plan's map lacks STO-197, STO-198 and STO-199; the coordinator owns that map |

Each new test failed on the code before the fix: R1-F2 with `STO_DB_CORRUPT`, R1-F9 with missing behaviour, STO-199 because nothing was refused, and STO-287 on the hint. R3-F2 and R3-F8 only pin behaviour that was already right, so they could not fail on the old code. For them I used mutation probes, each reverted afterwards:

- a version-only `check_sqlite` fails the STO-002 test;
- `SPACE_FACTOR` set to 1.19 or 1.21 fails the space test;
- the migration log moved to debug fails the log test.

## Deviations and assumptions

1. Only the copy itself carries `quick_check`. A disk-full error during the copy is `STO_MIGRATION_NO_SPACE` without running `quick_check`. I read step 3's "it becomes `STO_DB_CORRUPT`" as applying to the non-disk-full branch.
2. Extra clean-up. Besides `<final>.tmp`, the runner also removes a leftover `<final>.tmp-journal` by the same rule, and it removes the temporary file after any failed copy. The spec names only the `.tmp` file.
3. The backup error names the file only. `STO_MIGRATION_FAILED` for a backup reads "The database migration backup to `<file name>` failed.", with `detail.backup` and `detail.reason`. It holds the file name and never a directory path (STO-289).
4. `unset` is not checked against the rule. An `unset` that leaves the pair broken is allowed; the load rule then ignores the keys. Spec 12 does not say whether `unset` is validated (CFG-251 step 5 speaks of "the value"), so I did not refuse it. Open point for the coordinator.
5. The rule is somewhat conservative at write time. Write validation reads the effective view, in which a stored broken pair is already ignored. So with a stored pair of 30 and 80 (ignored), writing `heartbeat_s = 25` is refused, even though the file would then hold a valid 25 and 80. The person can write `lapse_s` first.
6. Test seam added. `migrate._close_after_failure` exists only so a test can watch the connection's `foreign_keys` state after a rolled-back script.
7. Gap outside my files. `maintenance.collect_tmp` still does not look in `migrations-backup/` or `backups/` (noted in R1-F2). The leftover is now removed at the next migration, so the blocker is closed, but `doctor` still cannot clean it up on its own.
