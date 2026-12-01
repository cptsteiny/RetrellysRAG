# M1 P1 Task 7: Reopen after a crash on Windows (STO-341, STO-166 part)

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 7. Not committed (the
coordinator commits).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/sqlite.py` | `REOPEN_BUDGET_S`, `REOPEN_DELAY_RANGE_S`, `_monotonic` and `_WINDOWS` seams, `is_reopen_retryable`, `_open_with_retry`, `_open_failed`; `connect` and `inspect_database` open through the retry |
| `src/retrellysrag/storage/jobs.py` | `SqliteJobQueue.requeue_after_open_failure` only (one new method, nothing else changed) |
| `tests/support/procs.py` | `wait_for` helper only |
| `tests/storage/test_reopen_after_crash.py` | new: 12 test functions (18 cases) |

## Requirements covered by passing tests

| ID | Tests |
|---|---|
| STO-341 | `test_open_retries_a_disk_io_error__STO_341` (code and message-only), `test_open_gives_up_after_the_budget__STO_341`, `test_retry_covers_the_first_settings_statement__STO_341`, `test_inspect_database_retries_too__STO_341`, `test_other_errors_are_not_retried__STO_341` (corrupt, full, busy), `test_cantopen_is_retried_on_windows_only__STO_341`, `test_sharing_violation_is_retried_on_windows__STO_341`, `test_retryable_classes__STO_341`, `test_open_failure_requeue_counts_crash_resumes__STO_341__STO_166`, `test_open_failure_requeue_applies_pending_control__STO_341__STO_164`, `test_wait_for_names_what_it_waited_for__STO_341`, `test_open_right_after_killing_a_writer__STO_341` (slow) |
| STO-166 (the open-failure part) | `test_open_failure_requeue_counts_crash_resumes__STO_341__STO_166` |
| STO-164 (control on this requeue) | `test_open_failure_requeue_applies_pending_control__STO_341__STO_164` |

## Red run (step 1)

The new test file and the new `procs.py` (`wait_for` only) were copied into a scratch
worktree at `HEAD` (`git worktree add --detach <scratch>/wt7 HEAD`), run there, and the
worktree removed (`git worktree remove --force`). Command:
`timeout 600 uv run pytest tests/storage/test_reopen_after_crash.py -q -p no:cacheprovider -rA`.

```
E               sqlite3.OperationalError: disk I/O error            (x5: no retry in M0)
E               sqlite3.OperationalError: unable to open database file
E           PermissionError: [Errno 13] The process cannot access the file
E       AttributeError: module 'retrellysrag.storage.sqlite' has no attribute 'is_reopen_retryable'
E       AttributeError: 'SqliteJobQueue' object has no attribute 'requeue_after_open_failure'
PASSED ...::test_other_errors_are_not_retried__STO_341[corrupt]
PASSED ...::test_other_errors_are_not_retried__STO_341[full]
PASSED ...::test_other_errors_are_not_retried__STO_341[busy]
PASSED ...::test_cantopen_is_retried_on_windows_only__STO_341[this-platform]
PASSED ...::test_sharing_violation_is_retried_on_windows__STO_341[this-platform]
PASSED ...::test_wait_for_names_what_it_waited_for__STO_341
PASSED ...::test_open_right_after_killing_a_writer__STO_341
FAILED ...::test_open_retries_a_disk_io_error__STO_341[errorcode]
FAILED ...::test_open_retries_a_disk_io_error__STO_341[message-only]
FAILED ...::test_open_gives_up_after_the_budget__STO_341
FAILED ...::test_retry_covers_the_first_settings_statement__STO_341
FAILED ...::test_inspect_database_retries_too__STO_341
FAILED ...::test_cantopen_is_retried_on_windows_only__STO_341[other]
FAILED ...::test_sharing_violation_is_retried_on_windows__STO_341[other]
FAILED ...::test_retryable_classes__STO_341[windows]
FAILED ...::test_retryable_classes__STO_341[posix]
FAILED ...::test_open_failure_requeue_counts_crash_resumes__STO_341__STO_166
FAILED ...::test_open_failure_requeue_applies_pending_control__STO_341__STO_164
11 failed, 7 passed in 1.58s
```

The seven that pass on M0 are expected to: the not-retried guards (M0 already raises those
at once with the same codes), the POSIX branches of the platform tests on this Mac (M0
already raises at once on POSIX), the `wait_for` helper test (the helper was copied in), and
the kill test, which the plan says passes on POSIX before and after (on Windows it is the
test spec 02 open point 10 (c) asks for). The `[other]` cases fail on M0 because they run
the Windows branch on this Mac through the `_WINDOWS` switch, and M0 retries nothing.

## What was built

- **Retry (STO-341).** `_open_with_retry(open_once, kind)` runs one open attempt; an error
  for which `is_reopen_retryable` is true waits a random delay in 50 to 200 ms (`_sleep`)
  unless `_monotonic() + delay` would pass 5 s from the first attempt, in which case the
  last error is raised as `STO_DB_BUSY` with `__cause__` set. `connect` retries the whole
  open (`private_file` for a write, `sqlite3.connect`, `_apply_settings`), closing a
  half-opened connection before the next attempt. `inspect_database` retries its read-only
  probe. Any other error goes through the M0 path unchanged (translated errors raised at
  once; errors from `sqlite3.connect` itself raised as they are, as in M0).
- **Classes.** Retry: base code `SQLITE_IOERR` (10); no code and a message containing
  `disk I/O error`; on Windows `SQLITE_CANTOPEN` (14) and an `OSError` whose `winerror` is
  32 or 33. Not retried (raised at once, tested): corruption and not-a-database
  (`STO_DB_CORRUPT`), `SQLITE_FULL` (`STO_DISK_FULL`), busy (`STO_DB_BUSY` without
  `detail.reason`), `SQLITE_CANTOPEN` on POSIX, a POSIX `PermissionError`, a Windows
  `winerror` 5, `FileNotFoundError`.
- **The give-up error.** Code `STO_DB_BUSY`, the catalogue's `retryable` (true) and hint,
  `detail = {"reason": "open_failed"}`, message
  `The database could not be opened: <name>, still failing after 5 s. Retry; if it persists, run `retrellys doctor`.`
  where `<name>` is the error's `sqlite_errorname` (for example `SQLITE_IOERR_FSTAT`), or
  the base name and extended code when the attribute is missing, or `disk I/O error`, or
  `WinError 32`. The error's own text is never used, so no path can reach the message.
- **Logging (STO-289).** One warning on giving up:
  `STO_DB_BUSY: database open failed after retries: kind=<kind> retries=<n> error=<name>`.
  One info line on a success after retries:
  `database opened after retries: kind=<kind> retries=<n>`. No path in either.
- **`requeue_after_open_failure` (STO-341, STO-166, STO-167, STO-168).** One lease-carrying
  write (`store.write(lease=..., content=True)`: lease check, then the corpus fence), then
  the job must be `running` under that generation (`_running_control`, else `LeaseLost`, no
  change). In that transaction: the dead-letter upsert (step `open`, code `STO_DB_BUSY`,
  the given message, the job id) when `subject_kind` is `document`, `work_item` or
  `artifact`; `crash_resumes + 1`; then the state as recovery does it (see deviation 1).
  The failure writes `finished_at`, `error_code = STO_DB_BUSY`, `error_message = message`
  (cut to 300) and the run report, which lists the dead letter. Returns the new state.
- **`wait_for`** in `tests/support/procs.py`, as the plan's signature.

## Error classes at this boundary

| Error | Class | Test |
|---|---|---|
| Disk I/O error (by code or message) on open or on the first settings statement | retry, 50 to 200 ms, up to 5 s | `..._retries_a_disk_io_error`, `..._first_settings_statement`, `..._inspect_database_retries_too` |
| The same after 5 s | `STO_DB_BUSY`, retryable, `detail.reason = open_failed`, one warning | `..._gives_up_after_the_budget` |
| Windows sharing or lock violation (`winerror` 32, 33), `SQLITE_CANTOPEN` on Windows | retry | `..._sharing_violation_...`, `..._cantopen_...`, `test_retryable_classes` |
| The same on POSIX | raised at once, as in M0 | the same tests, POSIX branch |
| Corruption, disk full, busy | raised at once with M0's codes | `test_other_errors_are_not_retried` |
| Open failure of a running job, below the crash limit | a failed attempt: `queued`, `crash_resumes + 1`, dead letter | `..._requeue_counts_crash_resumes` |
| The same at `data.worker.max_crash_resumes` | fail: `failed`, `STO_DB_BUSY`, message, run report | same |
| The same with an older lease generation | `LeaseLost`, no row changed | same (digest of every table) |

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest tests/storage/test_reopen_after_crash.py -q` (main tree, 3.13) | 18 passed, exit 0 |
| `timeout 600 uv run --isolated --python 3.12 pytest tests/storage/test_reopen_after_crash.py -q` (main tree) | 18 passed, exit 0 |
| `timeout 900 uv run pytest tests/storage -q` (main tree, 3.13) | 27 failed, 376 passed, exit 1: every failure is in another wave-1 task's work in progress (see below) |
| `timeout 900 uv run pytest tests/storage -q` (scratch worktree: `HEAD` plus only this task's four files, 3.13) | 379 passed, 1 deselected, exit 0 |
| `timeout 900 uv run --isolated --python 3.12 pytest tests/storage -q` (same scratch worktree) | 379 passed, 1 deselected, exit 0 |
| `uv run ruff format` and `uv run ruff check` on the four files | unchanged / all checks passed, exit 0 |

The main-tree failures of `tests/storage` come from the uncommitted Task 4 schema work
(`0002_m1.sql`, `migrate.py`: for example `table result_cache already exists`,
`TypeError: ... unexpected keyword argument 'from_version'` in `tests/support/migrate_proc.py`,
`released_at` in the lease columns, `user_version` 2 where M0 tests expect 1). The same
suite with only this task's files on `HEAD` passes, so none is caused by this task. Not fixed
(not my files).

## Deviations and assumptions

1. **A pending control takes effect on this requeue.** The plan's interface lists only
   `queued` and `failed`. STO-164 reads: "Whenever a job returns to `queued` with `control`
   set, by recovery (STO-166), preemption (STO-165) or release (section 12, Release), the
   control takes effect in the same transaction". STO-341 calls this requeue "the one change
   to `crash_resumes` besides recovery (STO-166)". So the method applies a pending control
   exactly as `requeue_orphaned` does: `cancel` cancels (with its run report) even at the
   crash limit; `pause` pauses with its recorded reason unless the crash limit fails the
   job. Leaving the control on a `queued` job would be a state no other path produces.
   Tested by `test_open_failure_requeue_applies_pending_control__STO_341__STO_164`. The
   return value can therefore also be `cancelled` or `paused`.
2. **The dead-letter upsert is written out in the new method,** not shared with
   `record_failure`. The task owns only `requeue_after_open_failure` in `jobs.py`, so
   `record_failure` was not refactored; the SQL follows the same STO-167 rules (without the
   source columns, which this caller does not have). A later task that owns `jobs.py` may
   fold the two into one helper.
3. **`subject_kind` other than `document`, `work_item`, `artifact`** writes no dead letter
   (STO-341: "when the unit's subject is a document, work item or artifact"). Giving one of
   `subject_kind` and `subject` without the other raises `ValueError`.
4. **The message is built in `sqlite.py`, not from the catalogue template.** The catalogue
   message of `STO_DB_BUSY` ("another process holds the write lock") has no field for the
   I/O error, and STO-341 says the message "names the I/O error and says to run `doctor` if
   it persists". The error keeps the catalogue's code, retryable flag and hint, as Task 4's
   "being upgraded" message does (plan, Task 4 error table).
5. **The budget check.** The plan: "the next attempt is not started when it would end after
   5 s from the first attempt". The length of an attempt is unknown in advance, so the code
   stops when the next attempt would start more than 5 s after the first (now plus the
   drawn delay). With delays of at most 0.2 s the sleeps total more than 4.8 s and at most
   5.0 s, as the test asks; the wall time can pass 5 s by the length of the last attempt.
6. **`inspect_database` names its kind from the file name** (`corpus.db`, `registry.db`,
   `queries.db`, else `database`) for its log lines, so its signature and its callers in
   `migrate.py` (Task 4's file this wave) stay unchanged.
7. **`_WINDOWS` seam.** `is_reopen_retryable` reads a module flag `_WINDOWS =
   sys.platform == "win32"` instead of `sys.platform` at each call. The unit tests set it
   both ways, so the Windows branch of the classification and of `connect` runs on every
   system, besides the real-platform branch the plan asks for (nothing is skipped).
8. **The kill test uses a fresh corpus per round.** `maint_writer` names its dead letters
   `s0, s1, ...` from zero, so a second writer on the same corpus fails at once on the
   unique key (seen while writing the test). Each of the five rounds creates corpus
   `round<N>`, which also makes each open the first open of that database after the kill.
   The predicate fails at once with the writer's error text if the writer ends early,
   instead of waiting the 60 s timeout. The retry count of each round is recorded with
   `record_property("reopen_retries", ...)`; locally on macOS it was 0 in every round.

## Observations for the coordinator (not changed)

- **The `STO_DB_BUSY` hint in `storage/codes.py` is still M0's** ("Retry; another process
  holds the write lock"); spec 02's table now reads "Retry; another process holds the write
  lock, or the database could not yet be opened after a crash (STO-341). If it persists,
  run `doctor`". No task in the plan's file-ownership table owns that change
  (`storage/codes.py` is Task 16's for `STO_KEYWORD_REBUILDING` only).
  `tests/model/test_errors.py::test_storage_codes_match_spec_table__STO_287` already fails
  at `HEAD` (it counts 23 spec rows against 22 codes, from `STO_KEYWORD_REBUILDING`); once
  Task 16 adds that code it will fail on this hint. Someone needs to own the hint update.
- **Every open now retries,** including the query-log connection on the query path and
  read-only opens. A disk I/O error there waits up to 5 s before `STO_DB_BUSY`. STO-341
  speaks of "the first open of a database" without excluding any; Task 11 (STO-346, query
  log never waits long) may want to know.
- **Task 10** wires the worker: it must recognise `RagError` with code `STO_DB_BUSY` and
  `detail["reason"] == "open_failed"`, stop the unit, and call
  `requeue_after_open_failure` at its next successful open, passing the message of that
  error and the unit's subject.

## What only CI can confirm

- That the Windows open after a kill succeeds within the budget, and how often it needed a
  retry (the `reopen_retries` property in the Windows legs' test output).
- That a real Windows `PermissionError` from `os.open` on a held file carries `winerror`
  32 (the tests set the attribute on a constructed exception) and that SQLite reports the
  post-kill failure as `SQLITE_IOERR` or `SQLITE_CANTOPEN` there.
- The Linux legs (expected to behave as macOS: no retry needed).
