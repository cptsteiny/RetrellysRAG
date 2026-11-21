# M0 Task 13: Base schemas and the query-log rules

Status: tests pass on macOS (arm64, uv-managed Python 3.13). Not committed.

## Files

Created: `src/retrellysrag/storage/migrations/{corpus,registry,querylog}/0001_base.sql`,
`src/retrellysrag/storage/texts.py`, `src/retrellysrag/storage/querylog.py`,
`tests/storage/test_schema.py`, `tests/storage/test_querylog.py`,
`tests/support/schema_fixtures.py` (databases from the real scripts, one representative row per
table, the STO-257 registry and `assert_migration_tested`), this report.
No existing file was changed by this task. (`tests/storage/test_migrate.py` showed as modified in
`git status` during the run; that edit is not mine.)

## Tables created per database (all by `0001_base.sql`, `-- additive: false`)

* corpus: `schema_migrations`, `corpus_meta`, `index_epoch` (row id 1, epoch 1, graph_generation
  0, `last_reason` `created`), `sources`, `source_versions`, `extracted_texts`, `originals`,
  `ledger_events` (two `RAISE(ABORT, 'ledger_events is append-only')` triggers), `origin_records`,
  `date_candidates`, `chunks` (AUTOINCREMENT `chunk_seq`), `chunk_placements` (WITHOUT ROWID),
  `chunk_regions` (WITHOUT ROWID), `derived_artifacts`, `derivation_links` (WITHOUT ROWID), `jobs`,
  `job_checkpoints` (WITHOUT ROWID), `run_reports`, `dead_letters`. No `chunk_fts`: spec 02
  section 21 puts it in M1.
* registry: `schema_migrations`, `registry_meta`, `corpora`, `worker_leases`, `pending_approvals`.
* querylog: `schema_migrations`, `querylog_meta`; created with `auto_vacuum = INCREMENTAL` by the
  runner (`Migrator._initialize` sets it before the first table; tested: pragma reads 2).

The `.sql` files ship in the wheel: `uv build --wheel --offline` succeeded and lists the three
scripts (the wheel was deleted afterwards); `importlib.resources` finds them in the project env.

## Requirement IDs covered by passing tests

STO-257 (upgrade test per migration, table sets), STO-251 (scripts ship in the package),
STO-071, STO-072, STO-075 (two tests), DAT-002, DAT-003, STO-270 (two tests), STO-271 (four),
STO-272 (three), and as schema shape checks STO-160, STO-161, STO-164, STO-166 (jobs columns,
defaults, claim statement runs), STO-196 (`worker_leases`), STO-150 (epoch row, `chunk_seq`).

## Commands run

* `uv run pytest -q`: 431 passed, 1 deselected, 1 xfailed (the Task 19 worker case).
* `uv run ruff check`: All checks passed.
* `uv run ruff format --check`: 101 files already formatted.
* Mutations checked on `querylog.py`: dropping `incremental_vacuum`, using a PASSIVE checkpoint
  and removing the single retry each made at least one test fail.

## Choices and deviations (inside the specs)

1. Test-first: the tests were written after the SQL draft but run before `texts.py` existed
   (collection failed on the missing import); `querylog.py` and its tests were written together.
2. No `corpus_uid` column anywhere in the corpus schema (the plan's DAT-002 test); spec 01 lists
   `corpus_uid` on source, artifact and so on, which `corpus_meta` replaces.
3. Foreign keys only where spec 02 section 5 names them (`source_versions`, `extracted_texts`,
   `chunks.source_id`, `chunk_placements` to versions and chunks, `chunk_regions` to
   placements, `derivation_links`, `job_checkpoints`, `run_reports`). None on `ledger_events`,
   `origin_records`, `date_candidates`, `dead_letters`, `sources.current_version_id`,
   `source_versions.replaced_by` (circular or history rows that must outlive their targets),
   `placements.parent/prev/next_seq`, `jobs.parent_job_id` or `worker_leases` (the registry
   row is deleted with the corpus by code, STO-196).
4. Extra columns the spec 01 entities need but spec 02 section 5 does not list: `extracted_texts`
   (`text_sha256`, `char_count`, `line_count`), `originals` (`size_bytes`, `stored_at`,
   `storage_ref`), `source_versions.parser_*`, and so on. All are spec 01 fields.
5. JSON columns carry `CHECK (json_valid(...))` (STO-030 asks storage to check `body_json`).
6. `artifact_seq` is `NOT NULL` with a unique index; the code that writes artifacts (M4) must
   assign it and never reuse a number (STO-108). Nothing in the schema allocates it.
7. `QueryLogWriter` keeps one connection per thread (sqlite3 connections are bound to their
   thread), opens it through `Migrator("querylog").open_for_write` with the backup directory
   `<data home>/backups` (STO-253), and does its own `BEGIN IMMEDIATE` with one retry instead of
   `write_txn`, whose three retries with 50 to 250 ms sleeps would slow a query. It imports
   `_is_busy`, `_check_schema` and `_rollback` from `storage.sqlite` (same subpackage).
8. `placement_mismatches` samples placements at random per call (`sample_pct` 0 to 100; `None`
   checks all) and returns `(source_version_id, ordinal)` pairs; the caller caps the examples.
9. `purge_and_truncate` runs the statement through `write_txn` (bound 1 h, since a purge may be
   large) and takes the expected schema version from the shipped scripts.

## Open issues

* Windows and Linux runs not seen (macOS only); the busy tests use real SQLite locks and a
  generous upper bound (0.4 s to 5 s for two 250 ms waits).
* `QueryLogWriter` open may block up to 60 s on `migrate.lock` the first time a newer plugin
  migrates the log; later writes never wait longer than two busy timeouts.
