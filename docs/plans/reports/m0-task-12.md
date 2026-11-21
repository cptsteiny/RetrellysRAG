# M0 Task 12: SQLite connections and the migration runner

Status: tests pass on macOS (arm64, uv-managed Python 3.13.18). Not committed.
SQLite found: 3.53.1 (uv-managed Python 3.13.18; the system Python has 3.54.0 and is not used).

## Files

Created: `src/retrellysrag/storage/sqlite.py`, `src/retrellysrag/storage/migrate.py`,
`tests/storage/test_sqlite.py`, `tests/storage/test_migrate.py`,
`tests/storage/fixtures/migrations_{basic,failing,fts_undeclared,fts_rebuild,gap}/`,
`tests/support/db_fixtures.py`, `tests/support/migrate_proc.py` (child process),
this report.

Changed: `tests/config/test_takes_effect.py` (xfail removed from the connection case, the two
connections are closed at the end); `src/retrellysrag/storage/codes.py` (two message templates,
see Deviations). No `0001` script and no `storage/migrations/` directory was created.

## Requirements covered by passing tests

STO-002, STO-050 (settings, synchronous and busy timeout from config, read file not created),
STO-051, STO-052, STO-055, STO-056, STO-250, STO-251, STO-252, STO-253 (lock, space, backup,
rotation, failing script, two processes, kill between scripts), STO-255, STO-288, STO-289,
MST-120, CFG-919 (connection case; the worker case stays xfail for Task 19). MST-051 is covered
through the hint check in the STO-002 test.

## Deviations and decisions (all inside the specs)

1. `storage/codes.py` messages: `STO_SQLITE_UNSUITABLE` now reads "SQLite {found} is older than
   3.43 or lacks full-text search or RETURNING." and `STO_MIGRATION_FAILED` reads "The database
   migration {script} failed." The plan needs both to name the version found and the script. Hints
   are untouched (they are the spec's, and a test compares them).
2. `write_txn` raises `STO_SCHEMA_TOO_NEW` only when `user_version` is above `expected_version`.
   STO-056 says "equals ... else"; a lower version is not "too new" and a write-open migrates
   first, so only a hand-made connection could see it. Open point for the owner.
3. A fresh database (version 0) gets no copy: there is nothing to back up. The copy is made from
   version 1 up, and the Review Focus 5 test starts from a database at version 1.
4. `open_for_write` on a database newer than the code raises `STO_SCHEMA_TOO_NEW` even when
   `min_compatible_version` would allow reading: a write needs the schema the code knows.
   `open_for_read` implements the read-only rule and returns the notice.
5. `open_for_read` of an older database opens it as it is (it never migrates); of a missing or
   empty file raises `STO_NOT_OUR_DB`.
6. Script hash: SHA-256 of the file with CRLF read as LF, so a checkout that converts line endings
   still matches. A test covers it. `.gitattributes` already forces LF.
7. The runner records the rebuild request (STO-255) as `Migrator.pending_rebuilds` (and all applied
   scripts as `Migrator.applied`) after `open_for_write`, because the interface returns only the
   connection. The caller enqueues the job.
8. Only `.sql` scripts; any other file in a migrations directory (except `__init__.py` and
   `__pycache__`) is refused by `known()`. A missing default directory means no scripts.
9. Script contract for Task 13: the `0001` script of each database must create
   `schema_migrations(version, name, script_sha256, applied_at, app_version)` and
   `<kind>_meta(key, value)` (text values); the runner inserts into both after the script body in
   the same transaction (`schema_version`, `min_compatible_version`). `-- additive: true|false`
   is the first comment line (default false).
10. `connect` opens paths through `long_path` (STO-014). Untested on Windows (spec 02 open point
    10); CI will show it.
11. Backup copy: written to `<name>.tmp`, fsynced, replaced (retry rule), directory synced.
    Every connection used for the copy is closed before the replace.
12. `OsLock` does not exclude two threads of one process (an acquire by a second thread returns
    True while the object is held); the migrator adds a thread lock for the same path. Worth a
    look in Task 7's notes.
13. Test-first order: the tests and the code were written in one pass, then checked by mutation
    (removing the hash check, the backup, rotation, the space check, the rebuild request, the
    foreign-key pragma, the version check, the retry limit and WAL each made at least one test
    fail).

## Open issues

* Windows and Linux runs not seen yet (only macOS here); CI will run them. Timing tests use a
  50 ms busy timeout and generous bounds.
* `PRAGMA checkpoint_fullfsync` commit cost on APFS (audit T2 measurement) is not measured here.

## Commands run

* `uv run pytest -q`: 407 passed, 1 deselected, 1 xfailed (the worker case, Task 19).
* `uv run ruff check`: All checks passed.
* `uv run ruff format --check`: 96 files already formatted.
