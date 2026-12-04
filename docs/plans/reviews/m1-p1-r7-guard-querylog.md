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

## Re-review of FB-10 (commit 8ea5506, 2026-12-03)

Scope: the fixes for R7-F1, F2, F3, N1 and N2 (report `docs/plans/reports/m1-p1-fb-10.md`,
main part and Follow-up), `storage/corpus.py`, `storage/jobs.py`, `storage/protocols.py`,
`storage/worker.py`, `tests/storage/test_epoch_guard_m1.py`. Probes ran under
`tests/_review_r7fb10/` (deleted); the red check ran in a scratch worktree at 8ea5506~1
(removed).

- `tests/storage/test_epoch_guard_m1.py` at 8ea5506: 29 passed (3.13).
- The same file copied onto 8ea5506~1: 13 failed, 16 passed. The 13 are every new test except
  R7-N1 paths (1), (3) and (4), which test behaviour that was already right; the report's
  mutation runs M1, M3 and M4 show those three are not vacuous.
- The reviewer's two probes are in the file and red on the old code: the trigger writing
  `sources` plus an FTS5 table (`test_lazy_fts5_prepare_keeps_the_trigger_reach__STO_345`)
  and the always-busy kind starving a later job (`test_busy_job_waits_a_tick_while_others_run__STO_055`).

Summary: 1 must-fix, 1 should-fix, 2 notes. R7-F1, R7-N1 (as asked) and R7-N2 are closed;
R7-F2 is closed for a busy job that fails at once but the fix opens RF10-F1; R7-F3 is closed
for the plain case but RF10-F2 remains.

### Must-fix

#### RF10-F1: `_step` loops without end when two or more due jobs fail busy and each run takes longer than a tick: stop is not honoured and every other corpus starves

| Field | Content |
|---|---|
| ID | RF10-F1 |
| Severity | must-fix (blocker: a regression; a stop request or SIGTERM is not honoured while a busy lasts, and other corpora get no service) |
| Status | confirmed (probe, red against the fix, green against 8ea5506~1) |
| Requirement | STO-055, STO-161; plan Task 10 busy rule ("claimed at the next tick"); the worker's stop contract (`run_worker`: "until ... `stop` is set") |
| Where | `src/retrellysrag/storage/worker.py:566-575` (`_step`: `while True` over `_step_once` while the result is `held`, no stop check, no bound); `worker.py:648-653` (`not_before = now + tick_s`, set when the requeue is written, after the handler's run) |
| Scenario | The docstring's argument "each such pass holds one more job back, so the loop ends" holds only when a busy run is shorter than `tick_s`. A write that meets `SQLITE_BUSY` raises `STO_DB_BUSY` only after `data.sqlite.busy_timeout_ms` (30 000 ms by default) plus STO-055's retries, while `tick_s` is at most 1 s. With jobs A and B due on corpus X, both failing busy (another process holds the write lock, for example a migration with its backup copy): A runs 30 s, is held until now + 1 s, B is claimed, runs 30 s, is held; A is due again and claimed, and so on. `_step(X)` never returns to `run()`, so `stop` is never checked (a handler checks it only after a committed checkpoint, which a busy write never reaches), no other corpus is stepped, `_refresh` never runs, and `pending_truncate` is not served. Before FB-10 `_step` returned after each job and `run()` checked `stop` and the other corpora every pass. |
| Evidence | Probe: corpora alpha and beta; alpha has two `busy` jobs whose handler sleeps 1.3 s (over the 1 s tick) then raises `STO_DB_BUSY`; after 3 s an `other` job is enqueued on beta; `stop` is set 10 s later. At 8ea5506: `beta_state=queued busy_runs=16 other_runs=0 worker_alive_8s_after_stop=True`; the worker returned only after the handlers were made to succeed. The same probe at 8ea5506~1: `beta_state=succeeded other_runs=1`, the worker stopped 1.2 s after `stop`. Lease yield and lease loss are still checked in each `_step_once`, so those paths are unaffected; the heartbeat runs on its own thread. |
| Suggested fix | Do not loop inside `_step`: return the tri-state to `run()`, and have `run()` start its next pass without waiting a tick when any corpus returned `held` (without resetting `idle_since`), so `stop`, the other corpora and `_refresh` are served between claims. Add a test with two busy jobs whose run is longer than a tick: a second corpus's job runs and `stop` ends the loop within one job's run. |

### Should-fix

#### RF10-F2: the unit name outlives the failure it was kept for, so a later open failure dead-letters the wrong subject; a nested unit clears the outer one

| Field | Content |
|---|---|
| ID | RF10-F2 |
| Severity | should-fix (major: STO-341 and STO-167 record the subject of the unit that failed; no P1 handler uses `unit` yet) |
| Status | confirmed (probes) |
| Requirement | STO-341, STO-167, MST-042 |
| Where | `src/retrellysrag/storage/worker.py:146-161` (`unit`: the name is set on entry, cleared only after a normal exit, never restored; `current_unit` reads one slot) |
| Scenario | (a) Stale name: the MST-042 pattern, record the item and continue. A handler runs `with ctx.unit("document", d1)`, the body raises a parse error, the handler catches it, dead-letters d1 itself and goes on; later, outside any unit (a corpus-level write), it meets an open failure. The name d1 is still set, so the runner counts the failure against d1 and writes an `open` dead letter for a document that did not fail to open. (b) Nesting: `with ctx.unit("document", D): with ctx.unit("artifact", A): ...` then the outer body raises an open failure after the inner block ended normally: the inner exit set the slot to None, so D is lost and no dead letter is written. The docstring of `current_unit` ("the innermost open `unit` block") is wrong in case (b). |
| Evidence | Probe (a): dead letters after the run `[('document', 'doc-parse-failed')]`, expected none. Probe (b): `[]`, expected `[('document', 'doc-outer')]`. The two FB-10 tests cover only a raise inside a single block and a block that ended before the raise. |
| Suggested fix | Tie the name to the exception rather than to the context: in `unit`, catch `RagError` from the body, attach the subject to it when none is attached yet (the innermost unit wins) and re-raise; `_open_failure` reads it from the exception, then the `detail` keys. Or keep a stack restored in a `finally`. Add tests for (a) and (b). |

### Notes

#### RF10-N1: an `STO_DB_CORRUPT` from the release hook's list of `running` jobs is not halted

| Field | Content |
|---|---|
| ID | RF10-N1 |
| Severity | note (minor) |
| Status | confirmed (exact reasoning) |
| Requirement | STO-288; FB-10 Follow-up F2 ("every `STO_DB_CORRUPT` at release halts") |
| Where | `src/retrellysrag/storage/worker.py:416` (`state.queue.list(states=["running"])` inside a `try` that catches only `LeaseLost`); `storage/lease.py:1031-1038` (a hook's exception is logged as "lease release hook failed") |
| Scenario | A release with no pending change and no open failure: the list read is the hook's first touch of the corpus. If it raises `STO_DB_CORRUPT`, the error leaves the hook, the lease logs a warning, `state.halted` stays False, and the runner may acquire the corpus again (acquire step 6 writes the fence and recovery) before a later step halts it. The three paths FB-10 covered are sound: `_mark_halted` does not call `lease.release` (no re-entry into the held mutex), returns before any requeue and before `_truncate`. |
| Suggested fix | Catch `RagError` around the list too and halt on `STO_DB_CORRUPT`; or note it as accepted. |

#### RF10-N2: the hold is wall-clock time, so a backward clock step holds a busy job for the size of the step

| Field | Content |
|---|---|
| ID | RF10-N2 |
| Severity | note (minor; FB-10 deviation 2) |
| Status | confirmed (exact reasoning) |
| Requirement | STO-055, STO-161 |
| Where | `src/retrellysrag/storage/worker.py:652` (`datetime.now(UTC) + timedelta(seconds=self.tick_s)`) and the claim's `not_before <= utc_now()` |
| Scenario | The clock steps back by D after a busy requeue: the job is not due for D plus one tick; meanwhile `_has_work` sees nothing due and the worker may exit idle. The job is not lost (a later worker claims it), and every other `not_before` in STO-161 has the same property. |
| Suggested fix | None needed in P1; mention it if the owner settles the forever-busy question. |

### Checked and found sound

- R7-F1: `after` keeps the first full report and unions every later report; a table found
  once stays. A stored entry can only gain tables that the text really reached in this
  connection's schema; the corpus schema changes only through migration on a fresh open
  (no `CREATE` or `DROP TRIGGER` in `src/` outside `migrations/`), so a stale table cannot
  appear in practice. Note that an over-report would not be a false epoch raise but a refused
  commit (`RuntimeError: visible change without epoch raise`, `corpus.py:616`) for a write that
  skips `bump_epoch`; unreachable today for the reason above. The cap clear and the re-install
  on an unseen text still give a full report. No path makes a missed epoch raise.
- R7-F2, `requeue(not_before=...)`: one fenced write; `not_before` set only when the job ends
  `queued` and only when no later time is stored (`not_before IS NULL OR not_before < ?`, text
  comparison of one fixed `...sssZ` form from `to_utc_text`); a pending `cancel` or `pause` wins
  with no `not_before`; a plain requeue (release, preemption) changes nothing. A failed busy
  requeue keeps `_leave`'s classes (busy and other storage errors pending, nothing claimed
  until written; `STO_DB_CORRUPT` halt; `STO_DISK_FULL` disk pause; `LeaseLost` given up), and
  `_run` returns `none` then, so `_step` stops. When every due job fails busy at once (shorter
  than a tick) the loop ends and the worker goes idle (tested).
- R7-F3, plain cases: the name is cleared on a normal exit and kept on a raise; the context is
  built per run, so no name crosses jobs; `detail` keys are used only when no name is set.
- R7-N1: the three release paths call `_mark_halted` (no `lease.release`, so no deadlock with
  the lease mutex), return before the requeue loop and before `_truncate`; tested for the
  reopen, the pending change and the requeue.
- R7-N2: `busy == 0 and log == checkpointed`; a database not in WAL mode gives `-1, -1` and
  still returns True, as before.
- `JobQueue.requeue` in `storage/protocols.py` matches `SqliteJobQueue.requeue` (keyword-only
  `not_before` with default None); no other implementer exists, and the other callers pass
  positional arguments only.

### Audit outcome

| Finding | Outcome |
|---|---|
| RF10-F1 | Confirmed (probe), regression from FB-10. Fix now: FB-10 second follow-up (return to `run()` after each held job) |
| RF10-F2 | Confirmed (probes). Fix now in the same follow-up (stack or subject attached to the error) |
| RF10-N1 | Fix in the same follow-up: corrupt while listing `running` jobs at release halts |
| RF10-N2 | Accepted: every `not_before` in STO-161 uses the wall clock |
