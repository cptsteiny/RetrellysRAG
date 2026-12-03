# M1 P1 review R7: epoch guard and query log (Tasks 10 and 11)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, review unit R7 (Tasks 10 and 11).
Commits: a210bc3 (Task 10), d5bba20 (Task 11). Standard: spec 02 (STO-345, STO-346, STO-231,
STO-055, STO-341, STO-166, STO-151, STO-253, STO-271), spec 14 EVL-003, the decision log and
the plan. Reviewed files are unchanged at da36a3c.

Probe tests ran under `tests/_review_r7/` (deleted afterwards). The two task test files and
`tests/storage/test_querylog.py` pass on Python 3.13 and 3.12 (34 passed each, exit 0).

Summary: 0 must-fix, 3 should-fix, 3 notes.

## Should-fix

### R7-F1: a partial authorizer report replaces a text's stored reach, so a trigger write to a visible table commits without the epoch

| Field | Content |
|---|---|
| ID | R7-F1 |
| Severity | should-fix (major: STO-345 says "any trigger ... added in M1 or later"; the M1 schema has no trigger that reaches it today) |
| Status | confirmed (probe) |
| Requirement | STO-345, STO-151, MST-123 |
| Where | `src/retrellysrag/storage/corpus.py:365-374` (`_WriteWatch.after`: `if seen or sql not in self._reached: ... self._reached[sql] = seen`) |
| Scenario | A statement text is served from Python's statement cache (not prepared again), but while it runs SQLite prepares some *other* statement on the connection that writes a table, so the authorizer reports a partial set. FTS5 does this: it prepares its shadow-table statements lazily, the first time it needs each one. `after` treats any non-empty report as a re-prepare and replaces the text's entry, losing the tables the full prepare found. Probe: trigger `AFTER INSERT ON dead_letters` that inserts into `sources`, inserts into a non-visible FTS5 table `t_fts`, and deletes `t_fts` rowid `NEW.dead_letter_id - 2`. Transaction 1 (with `bump_epoch`) inserts dead letters 1 and 2: the entry is `{dead_letters, sources, t_fts, t_fts_content, t_fts_docsize}`. Transaction 2, without `bump_epoch`, inserts dead letter 3; the trigger's delete now matches, so FTS5 prepares its delete statements during the run. |
| Evidence | The probe printed `reach after c: ['dead_letters', 't_fts', 't_fts_content', 't_fts_docsize']` (`sources` gone), `raised False src-c rows 1 epoch 2 2`: the `sources` row committed and the epoch did not move. Every later run of the text then misses `sources` too, until the cap clears the map or the schema changes. The same can happen to any trigger that writes a visible table and a non-visible FTS5 table (for example `chunk_fts_new` during a rebuild). |
| Suggested fix | Do not replace on a partial report: replace only when the report includes the tables the text itself names (a real re-prepare reports the statement's own target), and otherwise union it with the stored entry. Add the probe as a test. |

### R7-F2: an `STO_DB_BUSY` requeue is claimed again at once, in the same loop pass, so a persistently busy job spins and starves later jobs

| Field | Content |
|---|---|
| ID | R7-F2 |
| Severity | should-fix (major: the plan's rule is "requeued and claimed at the next tick"; the loop does not wait a tick, and the claim order puts the same job first) |
| Status | confirmed (probe) |
| Requirement | STO-055 (busy is retryable), plan Task 10 busy rule and Error boundaries row "Any job handler ... `STO_DB_BUSY` ... claimed at the next tick", STO-161 claim order |
| Where | `src/retrellysrag/storage/worker.py:733-735` (requeue without `not_before`), `worker.py:796-798` (`if ran: ... continue`, no wait), claim `ORDER BY priority DESC, created_at, job_id` in `storage/jobs.py` `claim_next` |
| Scenario | A handler whose `STO_DB_BUSY` is raised at once, for example Task 4's no-wait read path while another process migrates a corpus ("`STO_DB_BUSY` at once, no wait"), or a no-wait write. `_run` requeues it; `_step` returns True, so `run()` loops with no `stop.wait(tick_s)`; `claim_next` picks the same job again because it is the oldest of its priority. A job of the same priority enqueued after it never runs while the busy lasts, the loop never goes idle (`idle_exit_s` never fires), and every pass logs a warning. A busy that lasts as long as a migration (backup copy included) floods the log. |
| Evidence | Probe: a `busy` kind that always raises `STO_DB_BUSY`, then an `other` kind enqueued 10 ms later, same priority; `run_worker(idle_exit_s=1)` stopped by a 3 s timer: `busy_runs=237 other_runs=0 warnings=237 later_state=queued`. Spec STO-055 sets no bound on the retry and the report notes "requeued forever"; that part is the plan's stated class, but the plan says "the next tick", which the code does not honour. |
| Suggested fix | On a busy requeue, make the job not claimable until the next tick (set `not_before` to now plus `tick_s`, or a small backoff, in the requeue write), or have `_step` report no job ran for a busy requeue so the loop waits `tick_s`; test that a later job of the same priority runs while the first stays busy. Whether a job that is busy forever should ever end is a spec question for the owner, not a code fix. |

### R7-F3: the dead letter of STO-341 depends on detail keys that no producer sets and no plan task assigns

| Field | Content |
|---|---|
| ID | R7-F3 |
| Severity | should-fix (major: a requirement clause with no owner; nothing is lost in P1 today) |
| Status | confirmed (exact reasoning) |
| Requirement | STO-341 ("records the unit's subject on the dead-letter list ... when the unit's subject is a document, work item or artifact"), STO-167; report deviation 6 |
| Where | `src/retrellysrag/storage/worker.py:226-230` (`_open_failure` reads `detail["subject_kind"]` and `detail["subject"]`); `storage/sqlite.py:265` (`_open_failed` sets only `{"reason": "open_failed"}`) |
| Scenario | A P2 ingestion handler processing document D meets an open failure after STO-341's budget and lets Task 7's error propagate unchanged (what the plan tells handlers to do: "the handler catches nothing" / "lets it propagate"). `_open_failure` finds no subject keys, so `requeue_after_open_failure` gets neither, counts the attempt, and at the crash limit fails the job with no dead letter for D. |
| Evidence | `grep` over `src/`: the only reader of `subject_kind` in an error detail is `worker.py:227`; no code sets it. The plan's later tasks (19 to 21) never mention adding the keys (their handlers are corpus-level, so no dead letter is due in P1). The Task 10 test plants the keys by hand (`tests/storage/test_epoch_guard_m1.py:512-516`), so it passes whether or not any producer sets them. Today no production handler has a document, work-item or artifact subject, so no dead letter is lost yet. |
| Suggested fix | Make the contract structural rather than a convention: for example `JobContext` records the current unit (`ctx.unit(subject_kind, subject)`) and the runner reads it, or the checkpoint's unit carries it. Otherwise record the convention as a requirement placed in P2 with an exit test (deferred work needs a milestone). |

## Notes

### R7-N1: the four error paths the report lists as untested

| Field | Content |
|---|---|
| ID | R7-N1 |
| Severity | note (minor: a test gap against the plan's Global Constraint "every boundary ... states and tests") |
| Status | confirmed (probes for two paths; reasoning for the rest) |
| Requirement | STO-341, STO-288, STO-195; plan Global Constraints, "Error classes at boundaries" |
| Where | `worker.py` `_settle_open_failure`, `_reopen`, `_on_release` (lines 335-356) |
| Scenario and evidence | (1) Reopen raising `STO_DB_CORRUPT` in `_step`: probe showed the job left `running`, one open attempt, the error-level "corpus database corrupt" line: halt works. (2) `LeaseLost` from `requeue_after_open_failure`: `_lost` gives the lease up; sound when the lease is really lost (the release's requeue meets the same fence). A probe that faked `LeaseLost` while the lease was held looped (release requeued the job with `crash_resumes` 0, re-claim, same failure), which only shows the fake was inconsistent. (3) `STO_DB_CORRUPT` from the counting write: `_halt`, by reading. (4) Another `RagError`: retried next tick, by reading; a non-`RagError` (a raw `sqlite3.Error` or `ValueError`) would leave `_step` and `run()` catches only `RagError`, so it would end the loop; no such raise was found on these paths. At release (`worker.py:342-356`) a reopen that raises `STO_DB_CORRUPT` is caught by the inner `except RagError`, logged at warning and not halted; the hook then runs a TRUNCATE checkpoint on the old connection, and after a yield release the runner may take the corpus again later. Low impact. |
| Suggested fix | Add tests for paths (1) to (3), and make the release path halt on `STO_DB_CORRUPT` as `_settle_open_failure` does. |

### R7-N2: `wal_checkpoint("PASSIVE")` returns True when it did not complete

| Field | Content |
|---|---|
| ID | R7-N2 |
| Severity | note (minor: interface text; no caller uses the PASSIVE result) |
| Status | confirmed (SQLite documentation: the first column of `PRAGMA wal_checkpoint` "is usually 0 but will be 1 if a RESTART or FULL or TRUNCATE checkpoint was blocked") |
| Requirement | STO-231; plan Task 10 Interfaces ("True only when the checkpoint completed") |
| Where | `src/retrellysrag/storage/corpus.py:548` (`return busy == 0`) |
| Scenario | A reader holds a snapshot; `wal_checkpoint("PASSIVE")` copies what it can and returns True although frames remain. A later caller trusting True for PASSIVE would be misled. |
| Suggested fix | For PASSIVE, compare the `log` and `checkpointed` columns, or state in the docstring that True for PASSIVE means "ran", not "completed". |

### R7-N3: the authorizer guard can be switched off by any `set_authorizer` call, and re-installs expire every cached statement

| Field | Content |
|---|---|
| ID | R7-N3 |
| Severity | note |
| Status | confirmed by reading for the first part; unverified for the cost |
| Requirement | STO-345 |
| Where | `corpus.py:359-363` (`before` re-installs only for an unseen text); `tests/storage/test_embeddings.py::test_coverage_and_wanting__STO_105` calls `set_authorizer(None)` on the store's connection |
| Scenario | After `set_authorizer(None)`, a text already in the map keeps its recorded reach, so only a trigger added later and reached only by such a text is missed; no production code calls `set_authorizer`. Separately, each new text re-installs the authorizer, which expires every prepared statement on the connection; with many distinct texts (for example `IN (?,?,...)` lists of varying length) every statement is prepared again, with a Python callback per authorizer action. Not measured. |
| What would settle it | A guard test that fails if `set_authorizer` is called on a write store's connection outside `_WriteWatch` (an `ast` scan of `src/`); a timing of a bulk write with varying `IN` lists before and after Task 10. |

## Checked and found sound

- Rule (a) on `total_changes` movement instead of `rowcount > 0` (deviation 1): strictly more conservative; it catches a `BEFORE ... RAISE(IGNORE)` trigger writing the named table. `total_changes` counts trigger and foreign-key-action rows (cascade test passes); a REPLACE's own deletion is not counted, but its cascade is, and `own` (`sqlite3_changes`) excludes trigger rows, so rule (b) sees them. `rowcount` of -1 (non-DML first keyword, such as `WITH ... INSERT`) gives `own = 0`, which over-reports only.
- The 4096-entry cap (deviation 3): a cleared text counts as unseen, so its next run re-installs the authorizer, expires its cached statement and reports again; no loss.
- Re-install timing: the watch is built after the migrator's statements; `set_authorizer` expires all prepared statements, so a cached statement prepared before the watch reports at its next run. The authorizer never denies and catches `BaseException` (over-report only). FTS5 shadow names map by exact suffix, so `chunk_fts_new_*` is not visible (test passes).
- No write to the corpus bypasses `WriteTxn`: the other uses of `store._connection()` and `txn._conn` (`copy.py`, `maintenance.py`, `keyword.py:405`) read only; `bump_epoch` goes through `txn.query`.
- `wal_checkpoint`: busy timeout 0 around it, restored after, False inside a transaction, TRUNCATE blocked by a reader returns False (tested); `worker.py` no longer reaches `_connection`.
- Open-failure flow: the job stays `running`, nothing new is claimed, a yield is honoured, `_lost` and `_halt` clear the pending failure so the successor's recovery counts it (STO-166); the release tries once more and otherwise leaves the job `running` (tested). Deviation 8 (a failed reopen is an idle tick): the job is still counted by the next holder's recovery, so a persistent failure stays bounded by `max_crash_resumes`. The lease heartbeat runs on its own thread, so a 5 s reopen budget per tick does not lapse the lease.
- Plain busy still requeues with `crash_resumes` 0 and keeps checkpoints; `STO_DISK_FULL`, `STO_DB_CORRUPT` and other codes keep M0's classes (tested).
- Task 11, query path: `budget_s=0` reaches `inspect_database` and `connect` through one `OpenBudget` (R2-F2); a current log opens taking no lock (Task 4's no-wait pattern); both holds are released on every exit of `_migrate_without_waiting` (held mutex: `MigrationLockHeld` before the lock; `lock.held` by this process: raised without release; `MigrationPending` and any open error: lock then mutex released in `finally`).
- `migrate=False`: missing file, zero-byte file and a file with only `application_id` set (version 0) are created at the code's version with no backup (probes: all written, `dropped == 0`, no `backups/` entry); an older log raises `MigrationPending` with no backup (tested); `migrate=False, wait=True` is a `ValueError`.
- `migrate_query_log_at_start` raises its errors to the caller with the default 5 s budget and 60 s wait (tested for `STO_DB_BUSY`).
- `EVL_LOG_WRITE_FAILED` is a notice, not retryable; `take_notices` returns it once after any drop and the session's `NoticeLog` admits it once (EVL-003). Drop warnings name the reason and count and never the statement or values (tested with a marker).
- New `open_for_write` parameters are keyword-only with defaults equal to the old behaviour; the other callers (`registry.py:159`, `registry.py:320`, `corpus.py:236`, `corpus.py:501`) pass neither and are unchanged.
- Platform: the query path's lock take is a single non-blocking try on every system; the only waits added by Task 10 (reopen budget, the waiting corpus open) are on the worker thread, not a query path.

## Audit

Coordinator, 2026-12-03.

| Finding | Outcome |
|---|---|
| R7-F1 partial FTS5 report replaces the stored table list | Confirmed (probe). Fix now: batch FB-10 (union of reports) |
| R7-F2 busy requeue spins in the same tick | Confirmed (probe). Fix now (FB-10): claimed at the next tick, as the plan says. Whether a forever-busy job should ever end: end-of-P1 list, a spec question for the owner |
| R7-F3 dead-letter subject read from `detail` keys nothing sets | Confirmed. Fix now (FB-10): the handler names its current unit through the job context; `detail` stays a fallback |
| R7-N1 four untested error paths; corrupt at release only logged | FB-10: tests for the paths; corrupt at release halts |
| R7-N2 PASSIVE checkpoint reports True when incomplete | FB-10: return the real outcome |
| R7-N3 `set_authorizer(None)` disables the guard; re-prepare cost | Note: P8 performance work measures the re-prepare cost; tests do not call `set_authorizer(None)` on a store connection without restoring it |
