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

## Re-review of FB-10 follow-up (commit b735214, 2026-12-04)

Scope: the second follow-up (report `docs/plans/reports/m1-p1-fb-10.md`, "Second follow-up"
and "CI failure on Windows Python 3.13"), `storage/worker.py` and
`tests/storage/test_epoch_guard_m1.py` at b735214. Probes ran under `tests/_review_r7fb10b/`
(deleted); red checks ran in a scratch worktree at b735214~1 (removed).

- The six new tests copied onto b735214~1: 6 failed (RF10-F1, RF10-F2 a and b, RF10-N1, and
  both cases of the CI test).
- Mutations on b735214's `worker.py` in the worktree: the idle fix removed (line 906 made a
  no-op): both `test_a_busy_run_is_not_idle_time` cases fail; the hold set back to `tick_s`
  alone: `test_slow_busy_jobs_leave_stop_and_other_work_served` times out after 30 s. Each
  part of the change is held by a test.
- `test_epoch_guard_m1.py` and `test_worker.py` at b735214 (3.13): 62 passed.

Summary: 1 must-fix, 1 minor. RF10-F1, RF10-F2 and RF10-N1 are fixed.

### Must-fix

#### RF10b-F1: the busy hold counts the job's whole run, so a long job that meets one busy write is held out for as long as it has run

| Field | Content |
|---|---|
| ID | RF10b-F1 |
| Severity | must-fix (major: the plan's error table says a job handler's `STO_DB_BUSY` is "requeued and claimed at the next tick"; a resumable job can wait hours) |
| Status | confirmed (probe) |
| Requirement | STO-055 (retryable), STO-161, STO-162 (resume from checkpoints); plan error table row "Any job handler (worker, Task 10) / `STO_DB_BUSY` / requeued and claimed at the next tick"; R7-F2 audit ("claimed at the next tick, as the plan says") |
| Where | `src/retrellysrag/storage/worker.py:802` (`started` taken before the handler), `worker.py:831-832` (`run_s = time.monotonic() - started`; `hold_s = tick_s + run_s`), `worker.py:662` (`not_before = now + hold_s`) |
| Scenario | The accepted deviation was argued for a run that is only the busy wait (about 30 s, the busy timeout). But `run_s` is the handler's whole run. A job that commits units for an hour (STO-162 checkpoints) and then meets one `STO_DB_BUSY` (another process's migration with its backup copy, or a long write of another process) is requeued with `not_before` one hour and one tick ahead. Its committed progress is kept, but it is not claimed for an hour; with no other due work the worker loop exits idle after `idle_exit_s` (300 s) and leaves it held. The longer a job has run, the longer one transient busy delays it. |
| Evidence | Probe: one job whose handler works 6 s and then raises `STO_DB_BUSY`; `idle_exit_s=1`. Result: `reason=idle`, the job `queued`, `not_before` 7.01 s after the raise (expected about one tick, 1 s). |
| Suggested fix | Bound the hold by the busy wait, not the run: measure from the job's last committed checkpoint (or the handler's start when it has none), or cap it at one tick plus the busy write's worst case (`data.sqlite.busy_timeout_ms` plus STO-055's retries). Either keeps RF10-F1's guarantee for the case it was built for (a run that is only a busy wait). Add a test with a job that commits a checkpoint, works longer than the cap, then fails busy: it is claimed again within the cap plus a tick. |

### Minor

#### RF10b-N1: with three or more busy-forever jobs slower than a tick, the loop never goes idle, though the code says a job busy forever lets it

| Field | Content |
|---|---|
| ID | RF10b-N1 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | STO-191 (idle exit), R7-F2 audit (whether a forever-busy job should ever end is the owner's question at the end of P1) |
| Where | `src/retrellysrag/storage/worker.py:903-908` (a pass that claimed a job but finished none is not idle time; `held` starts the next pass with no wait) |
| Scenario | Jobs A, B and C on one corpus each fail busy after a run `r` longer than a tick. A is held until `A_end + tick + r`; C ends at about `A_end + 2r`, so A is due at once whenever `r >= tick`. Every pass claims a job and returns `held`; no pass waits, so `idle_since` moves forward by each pass's whole length and idle time never accrues. The comment at line 905 ("a job busy forever lets the loop go idle") and the report's statement hold only for one or two such jobs. With two, idle time accrues about one tick per `2r`: with production values (`r` about 31 s, tick 1 s, `idle_exit_s` 300) the loop exits idle only after about five hours. `stop`, `_refresh` and the other corpora are still served every pass (checked), so this is not a starvation. Not a regression: at b735214~1 two such jobs already kept `_step` from returning (RF10-F1). STO-191 counts only time "with no runnable job", and a due busy job is runnable, so the behaviour is defensible; the comment is not. |
| Evidence | Probe, `idle_exit_s=1`, three jobs that wait 1.3 s then raise `STO_DB_BUSY`: the 25 s limit stopped the loop (`reason=stopped`, 19 runs). Two such jobs: `reason=idle` after 6.3 s, 4 runs. |
| Suggested fix | Correct the comment and the report to state the limit, and add it to the forever-busy question already on the end-of-P1 list for the owner. A fix of RF10b-F1 that shortens the hold does not change this. |

### Checked and found sound

- RF10-F1: `_step` returns after one claim; `run()` checks `stop` before each pass and each
  corpus, calls `_refresh` every pass and truncates a `pending_truncate` corpus every pass, so
  neither `stop` nor `_refresh` can starve; a handler's own run is the only unbounded wait, as
  before FB-10. `held` needs a claim and a run, so the immediate next pass cannot spin: a pass
  that claims nothing returns `none` and waits a tick. The hold is one tick plus the run,
  computed when the requeue is written (after the run), as described; a pending held requeue
  recomputes `not_before` from its write time on each retry.
- Idle accounting: `idle_since` moves forward only by the length of a pass that claimed a job
  and finished none, never past the current time; waits between such passes count. With one
  busy-forever job the loop goes idle after about `idle_exit_s` of waiting (the existing R7-F2
  test still passes, and the probe with two jobs idles). Passes that end with `ran` (lease
  lost, open failure, a halt) reset the timer as before. A pending requeue retried each tick
  claims nothing, so its time counts as idle, unchanged from before.
- RF10-F2: the subject is set on the exception only when none is set yet (innermost wins) and
  the same object is re-raised, so the `contextmanager` exit sees its own exception
  (`StopIteration` from a body also takes the standard path); an exception the handler caught
  names nothing later; an inner unit that ended normally leaves the outer one; a new error
  raised `from` an inner one carries the unit it leaves. `_open_failure` reads the ending
  error, then `detail`. `current_unit` had no other caller.
- RF10-N1: `STO_DB_CORRUPT` from the `running` list calls `_mark_halted` (no `lease.release`,
  so no re-entry into the lease mutex) and returns before the requeue loop and `_truncate`;
  another storage error skips the requeues and still truncates. The test fails without the
  catch (the error leaves the hook, logged as "lease release hook failed").
- Test timing: assertions use `wait_for`, `done.wait` and measured times; the handler waits
  stand for a busy timeout and are not assertions; the RF10-F1 test allows 30 s for the later
  jobs and 10 s for a stop that needs one 1.3 s run, and a watchdog ends a red run. The CI
  test's `[busy]` case relies on the 2.5 s hold outlasting the idle exit (1 s plus a tick);
  a probe that slowed every WAL checkpoint by 0.2, 0.4 and 0.6 s still passed, so the margin
  covers the slow Windows writes seen in CI.
- Spec 02 STO-191 and STO-231 (PASSIVE after each job, TRUNCATE at idle and release) and the
  decision log: no conflict found beyond RF10b-F1's departure from the plan's "next tick".

Verdict: R7 can close once RF10b-F1 is fixed or the coordinator accepts the run-length hold
for long jobs explicitly; RF10b-N1 needs only a comment change and the owner's list.

### Audit of the FB-10 follow-up re-review (coordinator, 2026-12-04)

| Finding | Outcome |
|---|---|
| RF10b-F1 the busy hold is one tick plus the whole run, so a long job that fails busy once is held for its run length | Fix now (third follow-up, same implementer): hold = one tick + min(run time, the busy wait budget). Keeps the RF10-F1 guarantee for jobs whose run is mostly the busy wait, and matches the plan's "claimed at the next tick" for long jobs. Overrides my earlier acceptance of the full run-length hold |
| RF10b-N1 three or more forever-busy jobs keep the loop from going idle; the comment at `worker.py:905` says otherwise | Fix now (comment and report); the case joins the open owner question from R7-F2 (does a job that is busy forever ever end), asked at the end of P1 |

R7 closes when the third follow-up is verified and committed.

## Re-review of FB-10 third follow-up (commit 8819d22, 2026-12-04)

Scope: the third follow-up (report `docs/plans/reports/m1-p1-fb-10.md`, "Third follow-up"),
`storage/worker.py` and `tests/storage/test_epoch_guard_m1.py` at 8819d22, against
`storage/sqlite.py` (`_begin_immediate`, `connect`), spec 02 STO-055 and STO-191, and spec 12
CFG-007 (`takes_effect`). Probes ran under `tests/_review_r7fb10c/` (deleted); red checks ran
in a scratch worktree at 8819d22~1 (removed).

- The new test copied onto 8819d22~1: fails with `AssertionError: held 6.00 s`, as the report
  says. At 8819d22 it passes.
- `test_epoch_guard_m1.py` and `test_worker.py` at 8819d22 (3.13): 63 passed, exit 0.
- The new test, the RF10-F1 test and both cases of the CI test, run 4 times with every core
  of the machine held busy by spin loops: 4 passed each time.
- The budget formula matches the code: `_begin_immediate` makes `BUSY_RETRIES + 1` tries of
  `BEGIN IMMEDIATE`, each waiting up to the connection's busy timeout (`connect` sets both
  `timeout=` and `PRAGMA busy_timeout` from `data.sqlite.busy_timeout_ms`), and sleeps
  `uniform(BUSY_DELAY_RANGE_S)` between tries (3 sleeps). `4 × T + 3 × 0.25 s` is the worst
  case; 120.75 s by default. The key is user-level only (spec 12 line 199: `U`), so there is
  no per-corpus value.

Summary: 1 must-fix, 3 minor.

### Must-fix

#### RF10c-F1: the cap ends RF10-F1's two-job guarantee once a busy run is longer than one tick plus the budget, which happens when a job works more than about a tick before its busy write

| Field | Content |
|---|---|
| ID | RF10c-F1 |
| Severity | must-fix (major: a regression from b735214 of the property RF10-F1 was fixed for, and the new docstrings state it still holds) |
| Status | confirmed (probe, red at 8819d22, green at 8819d22~1) |
| Requirement | STO-055, STO-161, STO-191; RF10-F1; the coordinator's RF10b-F1 decision ("keeps the RF10-F1 guarantee for jobs whose run is mostly the busy wait") |
| Where | `src/retrellysrag/storage/worker.py:845-846` (`hold_s = tick_s + min(run, busy_budget_s)`); docstrings that now say the opposite: `worker.py:298-300` ("so a later due job gets its turn even when each busy run is longer than a tick"), `worker.py:42-43` ("One or two jobs that stay busy let the loop go idle while they are held"); report table at `docs/plans/reports/m1-p1-fb-10.md:462` |
| Scenario | Jobs A and B on corpus X each run `r = w + b`: `w` of work (parse, embed) before a write that waits the full busy wait `b` (another process holds X's write lock for minutes, the case RF10-F1 was built for), then fail busy. A is held until `A_end + tick + min(r, budget)`; B ends at `A_end + r`. A is due again at B's end whenever `r >= tick + budget`, that is whenever `w >= tick + (budget - b)`. Since `b` is the four timeouts plus three random delays, `budget - b` is at most 0.6 s (0.3 s on average), so the guarantee is lost once each job works more than about 1.3 s (default tick 1 s) before its write. A and B then alternate forever: a later job of the same priority on X is never claimed while the busy lasts, and no pass finds nothing due, so the loop never goes idle. With b735214's hold (tick + whole run) A is due only at `A_end + tick + r`, after B's run, so the later job is reached. "Mostly the busy wait" is not enough: a 2 s embed before a 120 s busy wait is 98% busy wait and still alternates. `stop`, `_refresh` and the other corpora are still served every pass (unchanged), and a later job on a corpus busy that long usually fails busy too (the same argument that the report accepts for three or more jobs). |
| Evidence | Probe, `busy_timeout_ms=100` (budget 1.15 s), tick 1 s, two jobs that wait 2.65 s (1.5 s of work plus the budget) and raise `STO_DB_BUSY`, a later `other` job on the same corpus, `idle_exit_s=3`, 25 s limit. At 8819d22: `reason=stopped took=26.8 runs={'busy': 10} later=queued`. Same probe at 8819d22~1: `reason=idle took=24.5 runs={'busy': 8, 'other': 1} later=succeeded`. |
| Suggested fix | No cap below the run keeps both properties; the coordinator chooses. (a) Accept it as a known limit next to the three-job one: say in the docstrings and the report that a later job is reached only while each busy run is shorter than a tick plus the budget, and add it to the owner's forever-busy question. (b) Measure the hold from the later of the handler's start and its last committed checkpoint (the RF10b-F1 suggestion): a job that committed nothing this run (the two-job case) is held for its whole run as at b735214, and a long job that committed units is held only for its uncommitted tail. Either way, add the two-job probe above as a test of whichever behaviour is chosen. |

### Minor

#### RF10c-N1: "three or more ... are never all held at once" is false when the runs differ in length

| Field | Content |
|---|---|
| ID | RF10c-N1 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | STO-191; RF10b-N1 (the text was to state exactly when the loop goes idle) |
| Where | `src/retrellysrag/storage/worker.py:43-44` (module docstring), `worker.py:919-922` (comment in `run()`), `docs/plans/reports/m1-p1-fb-10.md:463` |
| Scenario | The argument holds for runs of about equal length. With unequal runs it fails: X runs 3 s and is held 4 s; Y and Z run 1.1 s each and are held 2.1 s. After Z's run Y is still held (due 1 s after Z ends) and X is held, so the pass finds nothing due and waits; idle time accrues about a tick per round and the loop goes idle. Every run is at least a tick, so the docstring says it should not. Low impact (going idle with only busy jobs left is what STO-191 and R7-F2 want); the defect is that the text RF10b-N1 asked to make exact is not. |
| Evidence | Probe, default busy timeout (no cap reached), tick 1 s, three forever-busy jobs of 3.0, 1.1 and 1.1 s, `idle_exit_s=3`, 40 s limit: `reason=idle took=27.5 runs={'x': 4, 'y': 7, 'z': 4}`. |
| Suggested fix | State the rule, not a job count: a pass finds nothing due, and idle time accrues, when every busy job's hold (a tick plus its run, at most the budget) outlasts the runs of the jobs claimed after it; with three or more jobs of about equal runs of at least a tick that never happens. Fix the report table to match, together with RF10c-F1's text. |

#### RF10c-N2: the budget is fixed when the loop starts, but the busy timeout takes effect at each new connection

| Field | Content |
|---|---|
| ID | RF10c-N2 |
| Severity | minor |
| Status | confirmed (exact reasoning) |
| Requirement | CFG-007 / spec 12 line 49 (`connection`: the next database connection the process opens), STO-055, RF10b-F1 |
| Where | `src/retrellysrag/storage/worker.py:373-376` (budget read once from the start snapshot); `worker.py:495` and `worker.py:738` (`SqliteCorpusStore.open(..., self.cfg)` takes a fresh `cfg.snapshot()`, which `ConfigService.snapshot` reloads when the user file changes) |
| Scenario | The user raises `data.sqlite.busy_timeout_ms` from 30 000 to 120 000 while the worker runs. A corpus added afterwards (or reopened after an open failure) gets connections that wait up to 480.75 s, but the cap stays 120.75 s, so even a run that is only the busy wait is held for less than another job's run and RF10c-F1's alternation follows with no work before the write. Lowering the timeout only makes a long job's hold longer than needed, up to the old budget. The report says the budget is computed once "like `tick_s`", but `tick_s` comes from a `data.worker.*` key (`restart`), and this one is `connection`. |
| Evidence | Reasoning from the lines above; not probed. |
| Suggested fix | Compute the budget per corpus from the snapshot used to open its store (or from `PRAGMA busy_timeout` on the store's connection), and keep it on `_Corpus`. Can wait for the end of P1. |

#### RF10c-N3: STO-055 says "the timeout" once; the code waits it on all four tries (spec wording)

| Field | Content |
|---|---|
| ID | RF10c-N3 |
| Severity | minor (spec wording, no code change) |
| Status | confirmed (exact reasoning) |
| Requirement | STO-055 (`docs/specs/02-storage.md:107`) |
| Where | `src/retrellysrag/storage/sqlite.py:501-514` (`_begin_immediate`, unchanged since ea765db) |
| Scenario | STO-055: "After the timeout a write retries up to 3 times with a random 50 to 250 ms delay, then raises `STO_DB_BUSY`." The text does not say whether a retry waits the timeout again. The code's retries are full `BEGIN IMMEDIATE` calls on a connection with `busy_timeout` set, so each waits it: the worst case is 4 × 30 s + 0.75 s = 120.75 s, not the 30.75 s a reader of "after the timeout" would compute. The code does not break the text, and the worker budget follows the code correctly, but the spec understates the wait by a factor of four; a later reader sizing a hold, a client timeout or a test from the spec will be wrong. |
| Evidence | `sqlite.py:502` loops `BUSY_RETRIES + 1` times; `sqlite.py:326` and `sqlite.py:372` set the busy timeout for every statement of the connection. |
| Suggested fix | A spec 02 wording edit for the coordinator: "each try, the first and up to 3 retries, waits the busy timeout; the longest wait is 4 × `data.sqlite.busy_timeout_ms` plus the delays". Changing the code instead (retries without the timeout) would change STO-233's measured behaviour and is not suggested. |

### Checked and found sound

- RF10b-F1 as specified: the hold is `tick_s + min(run, budget)`, measured after the handler
  ends and applied when the requeue is written (`worker.py:674`); the formula uses the
  imported `BUSY_RETRIES` and `max(BUSY_DELAY_RANGE_S)`, so a change of those constants
  follows. A long job that committed units and then failed busy is held about a tick plus the
  budget and resumes from its checkpoint (the new test).
- The new test is meaningful (red at 8819d22~1 with `held 6.00 s`) and its margins fit slow
  runners: the hold bound has 0.5 s for the time between the raise and `not_before` (a log
  line and a `min`; `not_before` is computed before the requeue's `BEGIN IMMEDIATE`), the
  re-claim bound has about 2 s over the worst case of the hold plus one tick, `idle_exit_s` 10 s
  against a 2.15 s hold, and a 60 s limit ends a hang. Both clocks in the hold assertion are
  wall time. It does not pin the budget's exact value (a cap of 3 × T + 0.75 s would pass);
  acceptable, the formula is checked above.
- Stop and refresh handling, idle accounting and the earlier FB-10 tests: the diff touches only
  the hold value, the import and text. `run()` is unchanged; RF10-F1, RF10-F2, RF10-N1, R7-F2
  and the CI tests pass at 8819d22.
- No new environment read, process launch, path or text in logs; the import from
  `storage.sqlite` stays inside the `storage` subpackage.

Verdict: R7 can close once the coordinator decides RF10c-F1 (accept as a documented limit
with corrected text, or measure from the last checkpoint) and RF10c-N1's text is corrected;
RF10c-N2 and RF10c-N3 can be deferred to the end of P1.

### Audit of the third follow-up re-review (coordinator, 2026-12-04)

| Finding | Outcome |
|---|---|
| RF10c-F1 capped hold lets two long busy jobs alternate, starving a later job of the same priority while the busy lasts | Accepted as a documented limit (fourth follow-up corrects the docstrings). Each fix of the hold length moved the starvation case; a real fix needs a round-robin claim (claims are ordered by `priority, created_at`), which is a schema change. It goes to the owner with the R7-F2 question at the end of P1. Stop and other corpora are still served, and the wait ends when the busy ends |
| RF10c-N1 the "three or more" wording is still not exact | Fix now (fourth follow-up, text) |
| RF10c-N2 the busy budget is read once at worker start | Fix now if small (read the corpus store's timeout at hold time), else documented |
| RF10c-N3 STO-055 understates the worst-case busy wait (4 tries each waiting the timeout) | End-of-P1 spec clarification (spec 02 wording) |

R7 closes when the fourth follow-up is verified; being text plus one small change, the coordinator checks it without another re-review unless it changes behaviour beyond N2.

R7 closed (coordinator, 2026-12-04): the fourth follow-up changes docstrings only and adds `test_two_busy_jobs_past_the_budget_alternate_until_the_busy_ends__STO_055__STO_191`, which pins the accepted limit and fails with the uncapped hold. RF10c-N2 is stated as a limit (the budget is read at loop start). Open for the owner at the end of P1: R7-F2 with RF10c-F1 (round-robin claim).
