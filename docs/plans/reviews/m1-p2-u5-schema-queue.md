# M1 P2 review U5: schema additions and ingestion records (Task 10)

| | |
|---|---|
| Plan | `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 10 (review unit U5) |
| Commit | `e5e3d9f` (M1 P2 Task 10) |
| Implementer report | `docs/plans/reports/m1-p2-task-10.md` |
| Standard | Spec 02 section 5 (Ingestion records, Re-embed marks), STO-151, STO-160 to STO-168, STO-251, STO-252, STO-301, section 18; spec 03 ING-019, ING-046, ING-093, ING-274; spec 04 section 5.3 step 1; plan choices 1, 2, 3, 6 and 12 |
| Reviewer | `code-reviewer` (adversarial) |

Counts: 0 blocker, 1 major, 3 minor.

Every probe ran in a scratch worktree at the reviewed commit (`git worktree add --detach`, the
main `.venv` with `PYTHONPATH` set to the worktree's `src`) or under `tests/_review_u5/`. The
worktrees and the probe directory are removed.

## U5-F1: `unit_details` would pass as a substring match, not a prefix match

| Field | Content |
|---|---|
| ID | U5-F1 |
| Severity | major |
| Status | confirmed |
| Requirement | STO-162 ("returns the key and detail of every done unit whose key starts with `key_prefix`"); D-112 |
| Where | `src/retrellysrag/storage/jobs.py:593`; `tests/storage/contracts/job_queue_contract.py:471` (`test_unit_details_by_prefix__STO_162`) |
| Scenario | A backend, or a later edit, matches the prefix anywhere in the key. The contract test still passes, because none of its keys holds the prefix after the start. A job whose unit keys nest a namespace (for example a key `doc:<n>:record:x` beside `record:<b>`) would then hand `unit_details(job, "record:")` units that are not record checkpoints, and the run report built from them (STO-168, ING-295) would hold the wrong batches. |
| Evidence | Planted fault: line 593 `substr(unit_key, 1, length(?)) = ?` changed to `(instr(unit_key, ?) > 0 OR ? = '')`. `pytest -n 0 tests/storage/test_protocols.py -k "unit_details or STO_162" tests/storage/test_jobs_ingest.py`: `7 passed` (the contract test `test_unit_details_by_prefix__STO_162` included). A probe that checkpoints `doc:1:record:x` and `record:0` and asserts `unit_details(job, "record:") == [("record:0", ...)]` passed on the reviewed code and failed under the same mutant (`('doc:1:record:x', {'a': 1})` returned). The implementer's M12 (a `LIKE` pattern) and the case and `%` cases cover other faults, not this one. |
| Suggested fix | Add one done unit to the contract test whose key contains the prefix after its start (for example `x:record:9`) and assert it is not returned; record the mutant above in the report. |

## U5-F2: `finish`'s job-level guard has no test; with it removed a finished job changes state

| Field | Content |
|---|---|
| ID | U5-F2 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-164 ("A job in `succeeded`, `failed` or `cancelled` never changes state again"), STO-168 (one report, written when the job reaches a final state); the report's mutant M31 |
| Where | `src/retrellysrag/storage/jobs.py:764` (`finish` calls `_running_control`) |
| Scenario | The report rules M31 a survivor because the corpus fence (STO-197) refuses a stale generation first. That explains the stale-generation case only. The same guard also refuses a `finish` under the current generation for a job that is not `running` under it: a second `finish` by the same holder, or a `finish` after preemption requeued the job. With the guard removed, `finish(succeeded)` then `finish(failed)` under one token turns the `succeeded` job `failed` and replaces its run report, and nothing in `storage-core` or `storage-process` notices. |
| Evidence | M31 planted alone (`control = "none"` at line 764): `--suite storage-core` gave `1 failed, 828 passed`, the one failure `test_pause_reason_lifecycle__STO_164`, which fails on the lost `cancel` control value, not on a missing `LeaseLost`; `--suite storage-process` gave `184 passed`. A probe (claim, `finish` succeeded, `finish` failed under the same token, expect `LeaseLost`) passed on the reviewed code and failed under M31 with `DID NOT RAISE LeaseLost`; the row then read `state = 'failed'` with the second report stored. |
| Suggested fix | Add the double-finish probe (same generation, job already final, and a job requeued by preemption) to the `JobQueue` contract as an STO-164 obligation; it is P1 code, so this can ride with the unit's fix batch or be deferred to phase close with that test as its exit test. |

## U5-F3: `resume` clears `wait_for` but keeps `approval_id` on a queued job

| Field | Content |
|---|---|
| ID | U5-F3 |
| Severity | minor |
| Status | confirmed (the state); the downstream effect is by reasoning, since `set_consent_wait` arrives in P3 |
| Requirement | STO-160 (the consent wait is a compare-and-set on `approval_id IS :expected`; `settle_consent` with `approved` clears `wait_for`, `approval_id` and `pause_reason`), STO-164 (`resume` makes a `paused` job `queued` and clears `pause_reason`) |
| Where | `src/retrellysrag/storage/jobs.py:1016` (P1's `resume`), reached now that `enqueue` and `enqueue_in` write `approval_id` (Task 10) |
| Scenario | A job written `paused` for `consent` with `wait_for = 'cost'` and `approval_id` A (write step 4, `pending`) is resumed through `JobQueue.resume`. It becomes `queued` with `wait_for` null and `pause_reason` null but still `approval_id` A. Later, OPS-033's overrun pause (M4) writes `pause_reason = 'consent'` and `wait_for = 'overrun'` with no `approval_id`, and STO-160 says its `set_consent_wait` uses `expected` null: the compare-and-set `approval_id IS NULL` misses on A, so the new request is never stored on the job. `job_status` also shows an approval id on a job that waits on none. |
| Evidence | Probe on the reviewed code: `enqueue(..., needs_consent=True, wait_for="cost", approval_id=A)` then `resume` returned `state='queued'`, `pause_reason=None`, `wait_for=None`, `approval_id=A`. |
| Suggested fix | Clear `approval_id` wherever `wait_for` is cleared on leaving the consent wait (`resume`, and the `cancel` paths), or have the spec say who clears it; if deferred, give it to P3's `settle_consent` task with this probe as its exit test. |

## U5-F4: `enqueue_in` logs "job enqueued" before the caller commits

| Field | Content |
|---|---|
| ID | U5-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | STO-160 ("the job commits with the caller's other writes or not at all") |
| Where | `src/retrellysrag/storage/jobs.py:427` |
| Scenario | The write step (choice 1, step 4) calls `enqueue_in` inside its fenced transaction; if anything later in that transaction raises, or the commit fails, the job never exists, yet the info log already says `job enqueued: ... job_id=<id>`. A support reader following the log looks for a job that was never written, and a crash-then-repeat of the write step logs two "enqueued" ids for one job. |
| Evidence | Probe: inside `store.write(...)`, `enqueue_in` then `raise RuntimeError`; the captured `retrellysrag.storage.jobs` records held `job enqueued: corpus_uid=... job_id=<the rolled-back id> kind=embed`, and `get(<id>)` raises `JobNotFound` (the contract test's rollback case shows the latter). |
| Suggested fix | Log at debug with wording that says the row was written in the caller's transaction ("job row written, commits with the caller"), and leave the info line to the caller after its commit. |

## Rulings on the report's deviations

| Deviation | Ruling |
|---|---|
| 1. `unit_details` returns `list[tuple[str, dict \| None]]` | Agree. STO-162 returns "the key and detail of every done unit" and `unit_detail` is null for a unit with none, so a done unit without a detail belongs in the list with null. The plan's Interfaces block still says `list[tuple[str, dict]]`; edit it in place with a CH row before Tasks 29 and 30 build on it. |
| 2. `tests/storage/test_protocols.py` allows a bare `dict` | Agree for `unit_detail` and `unit_details`. The planted fault `unit_details -> list[tuple[str, dict[str, sqlite3.Row] \| None]]` makes `test_protocol_returns_are_model_dataclasses__MST_041[JobQueue-unit_details]` fail (run by this review). Note that the allowance is general: any later protocol method may now return a bare `dict`, which is `dict[Any, Any]` while `typing.Any` itself is refused. Acceptable; a reviewer of a later protocol should look at any new bare `dict`. |
| 3. `tests/support/schema_fixtures.py` | Agree. No clause is lost: `dead_letters` is compared by its M0 columns and the new columns are asserted null. Planted fault run by this review: `content_sha256` given `DEFAULT '<64 a>'` in `0002_m1.sql` makes `test_each_migration_has_upgrade_test__STO_257[corpus]` fail at the new assertion (`schema_fixtures.py:542`). This supplies the planted-fault record the report left out for both changed tests. |
| 4. The contract's `write_txn` fixture reaches `queue._store` | Agree; another backend overrides it. |
| 5a. Extra CHECKs (lowercase hex, `reason`, `scan_mode`) | Agree; they follow the global constraint and P1's enum CHECKs. Cost: a new `reason` or scan mode later needs a table rebuild, not an additive script (STO-252); both enums are closed in spec 02 and spec 12 today. |
| 5b. `record_failure` refuses a hash or fingerprint for a non-`document` kind | Agree. STO-167 "Other kinds leave both null"; refusing a programming error beats storing null silently, and it matches STO-160's `ValueError` style. |
| 5c. A given `job_id` must match `ID_PATTERNS["job_id"]` | Agree (master section 5). |
| 5d. `enqueue_in` takes `requested_by` | Agree: STO-160 says "the same arguments", and P1's `enqueue` has it. |
| 6. Index `reembed_marks_chunk` on `chunk_seq` | Agree; STO-103's deletion of a chunk's marks in every space needs it, and an index is additive. |
| 7. `failure_of` keyed by the canonical URI as the dead-letter `subject` | Agree, but the rule now lives only in a docstring and a report. ING-292 says a document enters the list "with address"; nothing yet binds Task 29 to `subject = canonical_uri`, nor `resolve_subject` (a later success) to the same key. Write it into Task 29's text (and ideally spec 02's `dead_letters` row) so a mismatch cannot make ING-046 silently never skip. `failure_of` reads `open` rows only, as the plan's Interfaces say; a `dismissed` row is then re-parsed on every sync, which the specs leave undefined. |
| 8. A pending `cancel` on a `queued` or `paused` job cannot arise under P1 | Agree; the planted-row test keeps spec 04 section 5.3 step 1's filter tested (M8). |
| 9. `find_present_in` returns the oldest | Agree; the write step needs only presence. |
| 10. The STO-168 test could not be red on P1's code | Agree; M31b and M33 show its power. See U5-F2 for what M31 leaves untested. |
| 11. `RootIdentities.record` refuses a second record with `ValueError` | Agree; the read and insert share the caller's `BEGIN IMMEDIATE` transaction, so no race gets between them. |
| M31 "two independent guards" | Partly agree: for a stale generation the fence alone decides, so the STO-168 test cannot tell the two apart. The job-level guard has a second role no test covers (U5-F2). |

## Checked and found sound

- `0002_m1.sql` amendment: header still `-- additive: true`; every body statement an additive form (the test parses the script); the new columns nullable with lowercase-hex CHECKs; `ingest_skips` keyed by `processing_fingerprint` (CH-068) with no foreign key and no extra index; `reembed_marks` with `mark_seq INTEGER PRIMARY KEY AUTOINCREMENT`, unique (`model_fingerprint`, `chunk_seq`), no foreign key. The AUTOINCREMENT test is behavioural: without it the reused top number gives 3, not 4. No binary fixture database or recorded script hash elsewhere in the tree goes stale.
- No `REPLACE` and no upsert on a guarded table: `ingest_skips` is delete then insert; `dead_letters` (no guard trigger) keeps P1's upsert with `excluded.` values for the pair, null included (M13, M14).
- `enqueue_in` opens no transaction (store `write` spy), commits with the caller and vanishes on rollback; refuses a read transaction with `TypeError`.
- `needs_consent` wins over `deferred` on both forms through one shared `_start_state`; the consent fields stored as given; `wait_for` or `approval_id` without `needs_consent` raises `ValueError` before any statement, on both forms; the schema's `wait_for` CHECK still applies.
- `find_present_in`: `queued`, or `paused` for `consent`, `deferred` or `disk`, never `running`, finished, another kind or another fingerprint, and no planted `cancel`; reads in the caller's transaction.
- Checkpoint detail: written in the unit's transaction, absent after a rollback, unchanged on a repeated unit, refused when not a dict before any write; `JobContext` passes and reads it; details survive `requeue_orphaned` with a higher generation and a second claim; `finish(succeeded)` deletes the checkpoints after writing the report built from them.
- `IngestRecords` and `RootIdentities` write only in the caller's transaction, validate before any statement, and stay outside the visible set (no epoch raise, the guard does not roll back).
- `usage.CATEGORY_TABLES` places `ingest_skips` under jobs and reports and `reembed_marks` under embeddings (STO-301).
- Spot-checked mutants beyond the report: the substring mutant (U5-F1) and M31 (U5-F2). The report's M1 to M33 match the code they name.
- Test cost: no new test starts a process; all are in process with no timing key; the storage conftest resets the lease verifier after each test.
- Runs on the main tree: `uv run pytest --suite storage-core` 829 passed; `--suite storage-process` 184 passed; the new and changed test files on Python 3.12 (`uv run --isolated --python 3.12 pytest -n 0 ...`) 229 passed; `ruff check` and `ruff format --check` clean on `src/retrellysrag/storage` and `tests/storage`.
- Documents: the commit changes no living document; the report is a record.

## Audit

| Finding | Outcome |
|---|---|
| U5-F1 | Confirmed (D-112). Fix now, by sub-agent (FB-U5) |
| U5-F2 | Confirmed (a P1 test gap). Fix now, FB-U5 |
| U5-F3 | Confirmed. Fix now, FB-U5, unless OPS-017 or STO-160 says the `approval_id` is kept, in which case it returns to the coordinator |
| U5-F4 | Confirmed. Fix now, FB-U5 |
| `unit_details` per-unit `None`; the `document` dead letter's subject | Agreed; plan Interfaces, Task 29 and spec 02's `dead_letters` row updated (CH-073) |
| Other rulings on deviations | Agreed as the review states |

## Re-review of FB-U5

| | |
|---|---|
| Commit | `52e4cd9` (M1 P2 FB-U5: U5-F1 to U5-F4) |
| Report | `docs/plans/reports/m1-p2-fb-u5.md` |
| Standard | Spec 02 STO-160, STO-162, STO-164, STO-168 as amended by CH-068 and CH-073; spec 13 OPS-017, OPS-089 |

Counts: 0 must-fix, 0 should-fix, 2 minor. All four findings are fixed and each fix test fails with
its fix removed.

Planted faults ran in a scratch worktree at HEAD (the main `.venv` with `PYTHONPATH` set to the
worktree's `src`; `python -m pytest -n 0` over `tests/storage/test_protocols.py`,
`tests/storage/test_jobs_ingest.py` and `tests/storage/test_jobs.py`). Clean: 247 passed. The worktree
is removed.

| Finding | Verdict | Planted fault (one line in `src/retrellysrag/storage/jobs.py`) | Result |
|---|---|---|---|
| U5-F1 | Fixed | `substr(unit_key, 1, length(?)) = ?` replaced by `(instr(unit_key, ?) > 0 OR ? = '')` | 1 failed: `test_unit_details_by_prefix__STO_162` (`job_queue_contract.py:541`, the new `doc:1:record:x` and `x:record:9` units) |
| U5-F2 | Fixed | `finish`: `control = self._running_control(...)` replaced by `control = "none"` | 3 failed: `test_a_job_that_is_not_running_under_the_lease_cannot_finish__STO_164`, `test_a_second_finish_keeps_the_first_report__STO_164__STO_168`, `test_pause_reason_lifecycle__STO_164` |
| U5-F2 | Fixed | `_running_control`: `AND state = 'running'` removed | 2 failed: the two new tests |
| U5-F2 | Fixed | `_running_control`: `state IN ('running','succeeded')` (a final job may finish again) | 2 failed: the two new tests |
| U5-F3 | Fixed | `resume`: `approval_id = NULL` removed | 1 failed: `test_resume_of_a_consent_wait_clears_its_fields__STO_160__STO_164` (`job_queue_contract.py:150`) |
| U5-F4 | Fixed | `enqueue_in`: `log.debug` back to `log.info` | 1 failed: `test_enqueue_in_logs_no_info_before_the_commit__STO_160` (`test_jobs_ingest.py:123`) |

Fault planted alone on the requeue half of U5-F2: `_running_control` with `state IN ('running','queued')`
gives 247 passed. This is not a test gap. `requeue` sets `lease_generation = NULL` (`jobs.py:733`
area), so `AND lease_generation = ?` refuses a `finish` after preemption without the state test; the
requeue clause of the contract test guards that column reset, and the double-finish clause guards the
state test. Both guards are tested through some clause.

The correctness checks on the fixes:

- U5-F3: `resume` is still one `store.write` transaction; the `UPDATE` adds a column in the same
  statement, so no new crash window. No other statement sets a `paused` job `queued` (lines 723, 732,
  874 and 956 are `requeue` and recovery paths from `running`). The spec does not say `approval_id`
  survives `JobQueue.resume`: STO-160 has `cleared` clear `approval_id` only through
  `settle_consent`, and OPS-017 and OPS-089 send a `consent` resume through `set_consent_wait` and
  never through this primitive. A `consent` job resumed here (a P1 primitive, below the OPS-017 rule)
  leaves its pending request; its later approval then misses the compare-and-set and ends
  `job_gone` (OPS-089), as it already did when the job went `queued` before the fix. No new defect.
- U5-F4: the other `jobs.py` info line (`enqueue`, line 383) commits its own transaction first;
  `vecfile.py` and `rebuild.py` have their own lines and are not the `enqueue_in` path. No test or
  spec text requires the info line from `enqueue_in`.
- U5-F2, U5-F1: test-only changes; the code is untouched, so no schema or transaction change.
  The renamed assertion (`"doc:"` empty replaced by `"none:"`) lost no clause: `"doc:"` is now
  asserted positively.
- No schema migration is in the commit; `0002_m1.sql` is unchanged.
- Tests: all in process, no marker or timing key; the log test uses `caplog` and no sleep.
- Report: holds a planted-fault record with the command and result for each changed test, and the
  red run on HEAD for the two tests that could fail there. Documents: the commit changes only the
  report (a record).
- Runs on the main tree: `uv run pytest --suite storage-core --suite storage-process`: 1017 passed
  (exit 0).

### U5-R1 (minor, unverified-by-test, informational): the cancel paths keep `approval_id`

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed by reading; no wrong behaviour in P2 |
| Requirement | STO-160 (`denied` cancels as STO-164 cancels a `paused` job), STO-164 |
| Where | `src/retrellysrag/storage/jobs.py:654` (`_cancel`) and `:998` (`set_control` cancel of a `paused` job) clear `wait_for` but not `approval_id` |
| Scenario | A consent-paused job with `approval_id` A is cancelled through `set_control`. It is `cancelled` and `job_status` still shows A. A final job takes no `set_consent_wait`, so nothing blocks; only the display is stale. The report records this choice and leaves `settle_consent(denied)` (P3) to clear it. |
| Suggested fix | When P3 writes `settle_consent`, have its `denied` and the cancel paths clear `approval_id`, with a test that a cancelled job reads `approval_id` null; or state in spec 02 that a final job keeps it. |

### U5-R2 (minor): the report's wording about F2 claims a guard the fault list does not isolate

| Field | Content |
|---|---|
| Severity | minor |
| Status | confirmed |
| Where | `docs/plans/reports/m1-p2-fb-u5.md`, "Planted faults", F2 row |
| Scenario | The report plants only `control = "none"`, which drops the whole job-level guard. Neither the requeue clause nor the final-state clause is shown to catch a narrower fault. This re-review ran both: the final-state clause is caught by `state IN ('running','succeeded')`; the requeue clause is not caught by a state fault alone because `lease_generation = NULL` also refuses the call (above). |
| Suggested fix | None needed for code. If the coordinator wants the contract test's requeue clause to carry its own state-test fault, plant a requeue that leaves `lease_generation` set; otherwise leave it. |

## Audit of the re-review of FB-U5

U5-F1 to U5-F4 are closed; the unit is closed.

| Finding | Outcome |
|---|---|
| U5-R1 | Defer to P3: the cancel paths leave `approval_id` set on a final job. P3's `settle_consent` clears it. Exit test: a job cancelled during a consent wait shows no `approval_id` |
| U5-R2 | No change: `requeue` sets `lease_generation` to NULL, so that column already refuses a second call; the state clause is redundant, not untested |
