# M1 P2 Task 10: Schema additions and ingestion records

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 10 (wave 2, review unit U5). Implementer
report. The work was interrupted by a usage limit and resumed from the files on disk; the
coordinator's change CH-068 (below) arrived during the work and is applied.

## Outcome

All Task 10 tests pass: `storage-core` 829 passed, `storage-process` 184 passed, `docs` 650
passed (Python 3.13, the project `.venv`). The full parallel run and `--serial` are left to the
coordinator, as the dispatch asked, because other agents work in the tree.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/migrations/corpus/0002_m1.sql` | Amended in place (STO-251): `dead_letters.content_sha256` and `dead_letters.processing_fingerprint` (nullable, lowercase-hex CHECK); `ingest_skips`; `reembed_marks` (`mark_seq` INTEGER PRIMARY KEY AUTOINCREMENT, unique (`model_fingerprint`, `chunk_seq`), an index on `chunk_seq`, no foreign key); header text updated, still `-- additive: true` |
| `src/retrellysrag/storage/ingest_records.py` (new) | `IngestRecords` (`skip_of`, `record_skip`, `clear_skip`, `failure_of`, `last_expiry_pass`, `set_last_expiry_pass`), `RootIdentities` (`get`, `record`), the dataclasses `IngestSkip`, `FailedAttempt`, `RootIdentity` |
| `src/retrellysrag/storage/jobs.py` | `JobRecord` gains `consent_ref`, `wait_for`, `approval_id`; `enqueue` gains `deferred`, `job_id`, `consent_ref`, `wait_for`, `approval_id`; new `enqueue_in`, `find_present_in`, `unit_detail`, `unit_details`; `checkpoint(..., detail=)`; `record_failure(..., content_sha256=, processing_fingerprint=)` |
| `src/retrellysrag/storage/protocols.py` | `JobQueue` region only: the same additions |
| `src/retrellysrag/storage/worker.py` | `JobContext.checkpoint` passes `detail`; `JobContext.unit_detail`, `unit_details` |
| `src/retrellysrag/storage/usage.py` | `ingest_skips` under `jobs_and_reports`, `reembed_marks` under `embeddings` |
| `tests/storage/contracts/job_queue_contract.py` | A `write_txn` fixture and eight obligations (below) |
| `tests/storage/test_ingest_records.py` (new) | 10 test functions (16 items) |
| `tests/storage/test_jobs_ingest.py` (new) | 4 test functions |
| `tests/storage/test_protocols.py` | Outside the file list: see Deviation 2 |
| `tests/support/schema_fixtures.py` | Outside the file list: see Deviation 3 |

`tests/support/db_fixtures.py` needed no change: the template databases are built once per
session from the migrator's current scripts, so the amended script reaches them by itself.
`test_m1_script_adds_ingest_records_and_reembed_marks__STO_251` checks that the template holds
both new tables and records the amended script's hash.

## Tests and the requirements they cover

| Test | Requirement |
|---|---|
| `tests/storage/test_ingest_records.py::test_m1_script_adds_ingest_records_and_reembed_marks__STO_251` | STO-251, STO-252 (every statement of the amended body is an additive form), STO-301 |
| `test_ingest_records.py::test_new_columns_refuse_bad_values__STO_251` (7 cases) | STO-251 (the CHECKs of the new columns) |
| `test_ingest_records.py::test_skip_record_round_trip_and_clear__ING_093` | ING-093 |
| `test_ingest_records.py::test_skip_row_carries_scan_mode__ING_093` | ING-093 |
| `test_ingest_records.py::test_skip_records_refuse_a_read_transaction_and_bad_values__ING_093` | ING-093 |
| `test_ingest_records.py::test_failure_carries_hash_and_fingerprint__ING_046__STO_167` | ING-046, STO-167 |
| `test_ingest_records.py::test_only_a_document_failure_carries_the_pair__STO_167` | STO-167 |
| `test_ingest_records.py::test_last_expiry_pass_row__ING_274` | ING-274 |
| `test_ingest_records.py::test_root_identity_recorded_once__ING_019` | ING-019 |
| `test_ingest_records.py::test_ingest_records_and_marks_are_outside_the_visible_set__STO_151` | STO-151 |
| `tests/storage/test_jobs_ingest.py::test_enqueue_in_opens_no_transaction__STO_160` | STO-160 |
| `test_jobs_ingest.py::test_present_job_with_a_pending_cancel_is_not_present__STO_160` | STO-160 (spec 04 section 5.3 step 1) |
| `test_jobs_ingest.py::test_job_context_passes_and_reads_detail__STO_162` | STO-162 |
| `test_jobs_ingest.py::test_report_built_from_details_before_finish__STO_162__STO_168` | STO-162, STO-168 |
| `TestJobQueueDefault::test_enqueue_in_commits_with_the_callers_transaction__STO_160` (contract) | STO-160 |
| `TestJobQueueDefault::test_consent_start_wins_on_every_enqueue_form__STO_160` (contract) | STO-160 |
| `TestJobQueueDefault::test_deferred_start__STO_160` (contract) | STO-160 |
| `TestJobQueueDefault::test_consent_fields_stored_as_given__STO_160` (contract) | STO-160 |
| `TestJobQueueDefault::test_a_given_job_id_must_be_a_job_id__STO_160` (contract) | STO-160 |
| `TestJobQueueDefault::test_present_job_found_in_transaction__STO_160` (contract) | STO-160 |
| `TestJobQueueDefault::test_checkpoint_detail_written_in_unit_transaction__STO_162` (contract) | STO-162 |
| `TestJobQueueDefault::test_unit_details_by_prefix__STO_162` (contract) | STO-162 |

Requirement IDs with passing tests from this task: STO-151, STO-160, STO-162, STO-167, STO-168,
STO-251, STO-252, STO-301 (their M1 parts that Task 10 owns), ING-019, ING-046, ING-093,
ING-274 (the storage records only; the rules of use are Tasks 12, 27, 28 and 30). STO-160's
`set_consent_wait` and `settle_consent` are P3's (plan Carry-forward) and are not here.

No test starts a process, holds a lease heartbeat or runs the worker loop, so none is marked
`process`, `slow` or `serial`. The resume tests named in "Kill and resume tests"
(`test_unit_details_by_prefix__STO_162`, `test_report_built_from_details_before_finish__STO_162__STO_168`)
run in process: units commit under generation 1, `requeue_orphaned` with generation 2 recovers
the job, it is claimed again and finishes. The slowest new test takes 0.09 s (setup).

## Red runs

1. The new test modules before `storage/ingest_records.py` existed (collection error, the API
   is new):

   ```
   E   ModuleNotFoundError: No module named 'retrellysrag.storage.ingest_records'
   ERROR tests/storage/test_ingest_records.py
   ERROR tests/storage/test_jobs_ingest.py
   ```

2. The contract suite before any change to `jobs.py` (`8 failed, 17 passed`); these are new-API
   failures only:

   ```
   FAILED ...TestJobQueueDefault::test_enqueue_in_commits_with_the_callers_transaction__STO_160
   FAILED ...TestJobQueueDefault::test_consent_start_wins_on_every_enqueue_form__STO_160
   FAILED ...TestJobQueueDefault::test_deferred_start__STO_160
   FAILED ...TestJobQueueDefault::test_consent_fields_stored_as_given__STO_160
   FAILED ...TestJobQueueDefault::test_a_given_job_id_must_be_a_job_id__STO_160
   FAILED ...TestJobQueueDefault::test_present_job_found_in_transaction__STO_160
   FAILED ...TestJobQueueDefault::test_checkpoint_detail_written_in_unit_transaction__STO_162
   FAILED ...TestJobQueueDefault::test_unit_details_by_prefix__STO_162
   E   TypeError: SqliteJobQueue.enqueue() got an unexpected keyword argument 'deferred'
   E   AttributeError: 'SqliteJobQueue' object has no attribute 'enqueue_in'. Did you mean: 'enqueue'?
   E   AttributeError: 'SqliteJobQueue' object has no attribute 'find_present_in'
   E   TypeError: SqliteJobQueue.checkpoint() got an unexpected keyword argument 'detail'
   ```

3. The behaviour red of the schema: with `ingest_records.py` written and the migration not yet
   amended, `tests/storage/test_ingest_records.py` gave `14 failed, 2 passed`:

   ```
   9 x E   sqlite3.OperationalError: no such table: ingest_skips
   2 x E   sqlite3.OperationalError: table dead_letters has no column named content_sha256
   1 x E   sqlite3.OperationalError: no such column: content_sha256
   E   AssertionError: assert {} == {'canonical_u...', 1, 0), ...}   (the STO-251 test)
   ```

   After the amendment, before `usage.py` and `record_failure` changed (`3 failed, 13 passed`):

   ```
   E   AssertionError: assert ['ingest_skip...eembed_marks'] == []      (unnamed_tables, STO-301)
   E   TypeError: SqliteJobQueue.record_failure() got an unexpected keyword argument 'content_sha256'
   ```

The behaviour of every queue guard was shown red by the planted faults below, since red runs 1
and 2 fail only on new signatures.

## Guards and branches, their tests and mutants

Each mutant was planted alone in a scratch worktree (`git worktree add --detach <dir> HEAD`, the
task's files copied in), run with
`PYTHONPATH=<dir>/src .venv/bin/python -m pytest -n 0 -q -p no:randomly -x <test>`, then
restored; the worktree was removed afterwards. Every result below is the run's own line.

| # | Guard or branch | Planted fault (in `src/`) | Test | Result |
|---|---|---|---|---|
| M1 | `enqueue_in` opens no transaction | `enqueue_in` returns `self.enqueue(...)` (its own write) | `test_jobs_ingest.py::test_enqueue_in_opens_no_transaction__STO_160` | failed: `RuntimeError: write_txn does not nest` |
| M1b | same | same | contract `test_enqueue_in_commits_with_the_callers_transaction__STO_160` | failed: same |
| M2 | consent wins over deferred | `_start_state` checks `deferred` first | contract `test_consent_start_wins_on_every_enqueue_form__STO_160` | failed: `AssertionError` |
| M3 | the `deferred` start | `if deferred:` -> `if False:` | contract `test_deferred_start__STO_160` | failed: `AssertionError` |
| M4 | `wait_for`/`approval_id` need `needs_consent` | `if not needs_consent and (...)` -> `if False and (...)` | contract `test_consent_fields_stored_as_given__STO_160` | failed: `DID NOT RAISE ValueError` |
| M5 | consent fields stored as given | `consent_ref` inserted as `None` | contract `test_consent_fields_stored_as_given__STO_160` | failed: `AssertionError` |
| M6 | a given `job_id` is a job id | the pattern check -> `True` | contract `test_a_given_job_id_must_be_a_job_id__STO_160` | failed: `DID NOT RAISE ValueError` |
| M7 | a `running` job is not present | `state IN ('queued', 'paused', 'running')` | contract `test_present_job_found_in_transaction__STO_160` | failed: `AssertionError` |
| M7b | a `paused` job is present | `state IN ('queued')` | same | failed: `AssertionError` |
| M8 | a pending `cancel` is not present | `AND control <> 'cancel'` removed | `test_jobs_ingest.py::test_present_job_with_a_pending_cancel_is_not_present__STO_160` | failed: `AssertionError` (the planted-cancel job returned) |
| M9 | the fingerprint parameter is matched | `= ?` -> `IS NOT ?` | contract `test_present_job_found_in_transaction__STO_160` | failed: `AssertionError` |
| M10 | the detail is written with the unit | `detail_json` -> `None` in the insert | contract `test_checkpoint_detail_written_in_unit_transaction__STO_162` | failed: `AssertionError` |
| M11 | a detail is a JSON object | the `isinstance(detail, dict)` check -> `if False:` | same | failed: `DID NOT RAISE ValueError` |
| M12 | the prefix is text, not a pattern | `substr(...) = ?` -> `unit_key LIKE ? \|\| '%'` | contract `test_unit_details_by_prefix__STO_162` | failed: `AssertionError` |
| M13 | a repeat failure sets the hash, null included | `COALESCE(excluded.content_sha256, content_sha256)` | `test_failure_carries_hash_and_fingerprint__ING_046__STO_167` | failed: `assert ('fb04...', None) == (None, None)` |
| M14 | same for the fingerprint | `COALESCE(excluded.processing_fingerprint, ...)` | same | failed: `assert (None, '96f9a...') == (None, None)` |
| M15 | only a document failure carries the pair | `if kind != "document" and (` -> `if False and (` | `test_only_a_document_failure_carries_the_pair__STO_167` | failed: `DID NOT RAISE ValueError` |
| M16 | `failure_of` reads open rows only | `AND state = 'open'` removed | `test_failure_carries_hash_and_fingerprint__ING_046__STO_167` | failed: a resolved row returned |
| M17 | the row seen last | `ORDER BY last_seen_at, dead_letter_id` (ascending) | same | failed: the `parse` row returned for `acquire` |
| M18 | document rows only | `kind = 'document' AND` removed | same | failed: the `artifact` row returned |
| M19 | one skip row per URI, no upsert | the `DELETE` before the insert -> `pass` | `test_skip_record_round_trip_and_clear__ING_093` | failed: `IntegrityError: UNIQUE constraint failed: ingest_skips.canonical_uri` |
| M20 | a root is recorded once, with `ValueError` | the existence check -> `if False:` | `test_root_identity_recorded_once__ING_019` | failed: `IntegrityError: UNIQUE constraint failed: root_identities.name` |
| M21 | the first `last_expiry_pass` row is inserted | `if changed == 0:` -> `if False:` | `test_last_expiry_pass_row__ING_274` | failed: `assert None == '2026-12-12T10:00:00.000Z'` |
| M22 | the pass time is a UTC timestamp | `_check_time(at, "at")` -> `pass` | same | failed: `DID NOT RAISE ValueError` |
| M23 | `recorded_at` is a UTC timestamp | `_check_time(skip.recorded_at, ...)` -> `pass` | `test_skip_records_refuse_a_read_transaction_and_bad_values__ING_093` | failed: `DID NOT RAISE ValueError` |
| M24 | `mark_seq` never reused | `AUTOINCREMENT` removed from the script | `test_m1_script_adds_ingest_records_and_reembed_marks__STO_251` | failed: the DDL assertion |
| M25 | the unique pair | `CREATE UNIQUE INDEX` -> `CREATE INDEX` | same | failed: `(True, [...]) in dict_values([(False, ...)])` |
| M26 | `scan_mode` CHECK | the CHECK removed | `test_new_columns_refuse_bad_values__STO_251[ingest_skips-scan_mode-redact]` | failed: `DID NOT RAISE IntegrityError` |
| M27 | `reason` CHECK | the CHECK removed | `test_new_columns_refuse_bad_values__STO_251[ingest_skips-reason-skipped_other]` | failed: `DID NOT RAISE IntegrityError` |
| M28 | `reembed_marks` placed under embeddings | removed from `CATEGORY_TABLES` | `test_m1_script_adds_ingest_records_and_reembed_marks__STO_251` | failed: `assert ['reembed_marks'] == []` |
| M29 | `ingest_skips` placed under jobs and reports | removed from `CATEGORY_TABLES` | same | failed: `assert ['ingest_skips'] == []` |
| M30 | `JobContext.checkpoint` passes `detail` | `detail=detail` -> `detail=None` | `test_jobs_ingest.py::test_job_context_passes_and_reads_detail__STO_162` | failed: `AssertionError` |
| M31 | a stale `finish` deletes no checkpoint | `finish`'s `_running_control` call -> `control = "none"` | `test_report_built_from_details_before_finish__STO_162__STO_168` | **passed**: the corpus fence of STO-197 (`corpus.py`, `_fence`) refuses the stale generation first; the two guards are independent |
| M31b | same, both guards | M31 plus `self._fence(conn, lease, name)` -> `pass` in `corpus.py` | same | failed: `DID NOT RAISE LeaseLost` |
| M32 | the two tables stay outside the visible set | both added to `VISIBLE_TABLES` (`corpus.py`) | `test_ingest_records_and_marks_are_outside_the_visible_set__STO_151` | failed: `isdisjoint` false |
| M33 | `finish` of a `succeeded` job deletes the checkpoints | the `DELETE FROM job_checkpoints` -> `pass` | `test_report_built_from_details_before_finish__STO_162__STO_168` | failed: `assert [(3,)] == [(0,)]` |

Changed existing tests: `tests/support/schema_fixtures.py::check_corpus_0002` (run by
`test_schema.py::test_each_migration_has_upgrade_test__STO_257[corpus]`) gained an assertion
that the migrated `dead_letters` row has null `content_sha256` and `processing_fingerprint`;
`test_protocols.py::test_the_signature_checks_refuse_what_they_should__MST_041` gained three
assertions. Neither lost a clause: the upgrade test still compares every M0 column of every M0
table (`dead_letters` now by its M0 columns, as `jobs` already was), and the signature check
still refuses `sqlite3.Row` inside a `dict` (`assert not _allowed(dict[str, sqlite3.Row])`).
These two changes were not run against separate planted faults.

## Error classes

Task 10 adds no boundary that catches errors. Programming errors raise before any statement:
`ValueError` (consent fields without `needs_consent`, a malformed `job_id`, a non-object
detail, a hash or fingerprint on a non-document failure, a malformed skip, root identity or
timestamp, a second record of a root) and `TypeError` (a write through a read transaction).
Every database error propagates unchanged to the caller's job, which maps it (the worker's
rules of P1). `LeaseLost` comes from the existing fence checks.

## Derived values this task stores

| Value | Input | Refreshed by | Test |
|---|---|---|---|
| `ingest_skips` row | the file's hash, the processing fingerprint and the scan mode at the skip | `record_skip` replaces the URI's row whole; `clear_skip` deletes it on any other outcome (Tasks 27, 28 call them) | `test_skip_record_round_trip_and_clear__ING_093` |
| `dead_letters.content_sha256`, `processing_fingerprint` | the failed attempt | every `record_failure` of the row sets both, null included | `test_failure_carries_hash_and_fingerprint__ING_046__STO_167` |
| `reembed_marks.mark_seq` | the order of marks | AUTOINCREMENT only grows; a deleted top number is not reused | `test_m1_script_adds_ingest_records_and_reembed_marks__STO_251` |
| `corpus_meta.last_expiry_pass` | the full expiry pass | `set_last_expiry_pass` (Task 30 calls it) | `test_last_expiry_pass_row__ING_274` |

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| Plan Carry-forward: STO-160's `enqueue_in`, the `needs_consent` and `deferred` starts, the consent fields | Both forms share `_check_start` and `_insert_job`; contract obligations for every backend | the five STO-160 contract tests, `test_enqueue_in_opens_no_transaction__STO_160` |
| STO-162's checkpoint detail, `unit_details`, the deletion in `finish`'s transaction | `detail_json` written in the unit's transaction; `unit_details` by exact text prefix; P1's `finish` already deletes after writing the report | the two STO-162 contract tests, `test_report_built_from_details_before_finish__STO_162__STO_168` |
| STO-167's hash and fingerprint, null included on a repeat | `excluded.` values in the upsert, never `COALESCE` | `test_failure_carries_hash_and_fingerprint__ING_046__STO_167` (M13, M14) |
| STO-168's report built from the details read before `finish` | in-process resume, as "Kill and resume tests" says | `test_report_built_from_details_before_finish__STO_162__STO_168` |
| Coordinator change CH-068 (from review finding U1-F7): `ingest_skips` stores `processing_fingerprint` in place of `rules_fingerprint` | Column, CHECK, dataclass field, repository and tests renamed; spec 02 section 5 (committed) reads the same | `test_m1_script_adds_ingest_records_and_reembed_marks__STO_251`, `test_skip_record_round_trip_and_clear__ING_093` |
| No REPLACE or upsert on guarded tables | `ingest_skips` (no guard triggers) is written by delete then insert; `reembed_marks` gets no writer here (Task 36); `dead_letters`, which has no guard trigger, keeps P1's upsert | M19 |
| Resume tests in process, no process marker | none starts a child | the two resume tests above |

## Deviations and assumptions

1. **`unit_details` returns `list[tuple[str, dict | None]]`**, not the plan's
   `list[tuple[str, dict]]`. STO-162: "`unit_detail(job_id, unit_key)` reads one back, null for
   a unit that is not done or has none, and `unit_details(job_id, key_prefix)` returns the key
   and detail of every done unit whose key starts with `key_prefix`". A done unit with no detail
   is still a done unit; its detail is null, as `unit_detail` returns it. The coordinator should
   agree this before Tasks 29 and 30 build on it.
2. **`tests/storage/test_protocols.py` changed (outside the file list).** Its MST-041 shape check
   (`_allowed`) refused any protocol method returning a bare `dict`, and the plan's interface has
   `unit_detail` return `dict | None`. One line now allows the builtin `dict` (a JSON object),
   and the signature-check test asserts that `dict` passes and `dict[str, sqlite3.Row]` is
   still refused. Without it `test_protocol_returns_are_model_dataclasses__MST_041[JobQueue-unit_detail]`
   and `[JobQueue-unit_details]` failed.
3. **`tests/support/schema_fixtures.py` changed (outside the file list).** The amended script
   adds two tables and two columns, so three existing tests failed: `M1_CORPUS_TABLES` gains
   `ingest_skips` and `reembed_marks` (used by `test_m1_corpus_tables_and_columns__STO_257` and
   the upgrade test); `check_corpus_0002` compares `dead_letters` by its M0 columns, as it did
   `jobs`, and asserts the new columns are null; `insert_corpus_rows_m1` writes one row in each
   new table, which `test_each_migration_has_upgrade_test__STO_257[corpus]` requires ("has no
   representative row").
4. **The contract's `write_txn` fixture** defaults to the corpus store of `SqliteJobQueue`
   (`queue._store`); another backend overrides it. Adding it to `TestJobQueueDefault` instead
   would have touched `test_protocols.py` further.
5. **Guards beyond the plan's text**, each with a test above: CHECKs on the new hash and
   fingerprint columns (lowercase hex SHA-256, the global constraint), on `ingest_skips.reason`
   and `scan_mode`; a given `job_id` must match `ID_PATTERNS["job_id"]` (master section 5); a
   detail must be a dict; `record_failure` refuses a hash or fingerprint for a kind other than
   `document` (STO-167: "Other kinds leave both null"; refusing was chosen over silently storing
   null). `enqueue_in` also takes `requested_by`, since STO-160 says it takes "the same
   arguments" as `enqueue`.
6. **The index `reembed_marks_chunk` on `chunk_seq`**, beyond spec 02's "unique
   (`model_fingerprint`, `chunk_seq`)": STO-103 deletes a chunk's marks in every space, which
   the unique index (space first) does not serve. Task 36 adds no schema, so it is here.
7. **`failure_of` assumes a document's dead-letter subject is its canonical URI.** Spec 02 does
   not name the subject of a `document` row; ING-046 matches a file. Task 29 must record a
   document failure with the URI as `subject`. Of several open rows of the file (one per step),
   the one with the latest `last_seen_at` is returned.
8. **A pending `cancel` on a `queued` or `paused` job cannot arise under P1's rules**:
   `set_control` cancels such a job at once, and every return to `queued` applies a pending
   control in the same transaction (STO-164). `find_present_in` still filters `control <>
   'cancel'`, as spec 04 section 5.3 step 1 names the case; its test plants the row with SQL.
9. **`find_present_in` returns the oldest** present job when several exist (by `created_at`,
   then `job_id`); the spec names no order.
10. **The STO-168 test could not be red on P1's code**: the plan asks for it "if P1 deletes
    before writing the report". P1's `finish` writes the report and then deletes the checkpoints
    in one transaction, and the test needs `unit_details`, which P1 lacks. Mutants M31b and M33
    show the test's power instead.
11. **`RootIdentities.record` refuses a second record with `ValueError`**, read before the
    insert; the primary key still refuses a racing insert with `IntegrityError`.

## Commands run

| Command | Result |
|---|---|
| `uv run ruff format` and `uv run ruff check` on the ten changed files, `src/retrellysrag/storage`, `tests/storage` | formatted; `All checks passed!` |
| `timeout 900 uv run pytest --suite storage-core -q` | `829 passed` |
| `timeout 900 uv run pytest --suite storage-process -q` | `184 passed` |
| `timeout 900 uv run pytest --suite docs -q` | `650 passed` |
| `timeout 900 uv run pytest --suite pipeline --suite interfaces -q` (for information) | `13 failed, 556 passed`: all 13 in `tests/security/test_secrets.py`, which another agent has uncommitted changes in; not touched by this task |
| `uv run pytest -n 0 --durations=5` over the new and changed test files | `85 passed`, slowest 0.09 s |
| The planted-fault runs above | as tabled |
| `uv run pytest tests/docs/test_publishable.py -n 0` after this report | `167 passed` |

The full parallel run, `--serial` and Python 3.12 are left to the coordinator (dispatch).

## Proposed CH rows

None: this task changed no plan, spec or kickoff. CH-068 (the `ingest_skips` column) is the
coordinator's.

## Not done

Nothing in Task 10's list is left open. STO-160's `set_consent_wait` and `settle_consent` are
P3's by the plan's Carry-forward.
