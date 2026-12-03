# M1 P1 Task 11: query-log open never waits during a migration

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`, Task 11. Requirements: STO-346 (with STO-271,
STO-253, STO-341 for the budget), EVL-003 (the notice). Extra brief: review R2-F2.
Not committed (the dispatch said so).

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/migrate.py` | `open_for_write(..., wait=True, migrate=True, budget_s=REOPEN_BUDGET_S)`; `migrate=False` in the no-wait path: version 0 is created (no backup), an older schema releases both holds and raises `MigrationPending`; `migrate=False` with `wait=True` is a `ValueError` |
| `src/retrellysrag/storage/querylog.py` | `QueryLogWriter(path, cfg, *, migrator=None)` opens with `wait=False, migrate=False, budget_s=0`; `take_notices()`; `migrate_query_log_at_start()` |
| `src/retrellysrag/model/codes_shared.py` | `EVL_LOG_WRITE_FAILED` (notice, not retryable, plan's message and hint) |
| `tests/storage/test_querylog_no_wait.py` | new, 14 tests |

No test outside my list needed a change (the catalogue-count test counts only `STO_` codes).

## Error classes at the boundary

| Where | Error | Class |
|---|---|---|
| Query path, writer open | `MigrationLockHeld` (lock or mutex held, by this process or another) | degrade: batch dropped and counted, warning `query-log batch dropped (migration in progress)`, notice flag; never raised, never waited for |
| Query path | `MigrationPending` (older schema) | same, `(migration pending)` |
| Query path | any other open error (`STO_DB_BUSY` after a single attempt, `STO_SCHEMA_TOO_NEW`, `STO_MIGRATION_*`, `OSError`) | same drop, warning names the exception class only (`not open: <Class>`); the next batch opens again |
| Query path, write | busy | M0's retry once then drop (unchanged) |
| Process start (`migrate_query_log_at_start`) | `STO_DB_BUSY` after the 60 s wait, `STO_MIGRATION_*`, `STO_SCHEMA_TOO_NEW` | raised to the caller |
| `open_for_write(migrate=False, wait=True)` | misuse | `ValueError` (programming error) |

## R2-F2

The writer passes `budget_s=0` to `open_for_write`, which builds `OpenBudget(budget_s)` for its
`inspect_database` and `connect`. `migrate_query_log_at_start` keeps the default 5 s.

## Red run (before any code)

`tests/storage/test_querylog_no_wait.py` first failed at collection: `ImportError: cannot import
name 'migrate_query_log_at_start' from 'retrellysrag.storage.querylog'`. To see each test fail, I ran a temporary copy with that import made
tolerant (deleted afterwards), against the unchanged code, `--timeout 20`: 14 failed.

- `test_query_log_open_never_waits_on_another_process_lock`, `test_migration_on_another_thread_keeps_its_hold`:
  `Failed: Timeout (>20.0s)` (the writer waits on the lock, as the plan predicts)
- `test_lock_held_by_this_process_counts_as_held`: `assert (True is False)` (the M0 open takes the
  re-entrant `OsLock` and writes)
- pending, new-log, drop-notice (2 cases), `test_other_open_errors...`: `TypeError: QueryLogWriter.__init__() got an unexpected keyword argument 'migrator'`
  or `AttributeError: 'QueryLogWriter' object has no attribute 'take_notices'`
- `test_open_for_write_*`, `test_waiting_open_cannot_skip_migration`: `TypeError: Migrator.open_for_write() got an unexpected keyword argument 'migrate'`
- `test_start_open_keeps_the_retry_budget...`: `'NoneType' object is not callable`;
  `test_query_log_open_never_sleeps_on_a_failing_open`: `NoneType`/missing `take_notices`
- `test_evl_log_write_failed_is_a_notice`: `KeyError: 'EVL_LOG_WRITE_FAILED'`

The tree's files for this task were identical to `HEAD` (only `tiers/` and a kickoff file were
modified by others), so the working tree served as the "old code"; no scratch worktree was made.

## Results

- `uv run pytest tests/storage/test_querylog_no_wait.py`: 14 passed (3.13).
- `uv run pytest tests/storage tests/model tests/docs` (3.13): 725 passed, 1 deselected, exit 0.
- `uv run --isolated --python 3.12 pytest tests/storage tests/model tests/docs`: 725 passed, 1 deselected, exit 0 (the deselection is the project's default configuration, not mine).
- `uv run ruff check`: All checks passed, exit 0. `uv run ruff format --check`: 227 files already formatted, exit 0.

## Tests (STO-346 unless noted)

other-process lock (child holds `migrate.lock`; two drops under 2 s, notice once via `NoticeLog`,
child still holds, then written); migration on another thread keeps its hold (mutex and lock both
still held); lock held by this process counts as held; pending migration only at start (no
backup on the query path, backup `queries.db.v1.bak` at start, next batch on a new thread written);
new log gets every script, no backup (SR-10); drop warning is single, names the reason, count, no
marker, no statement (2 cases); other open errors drop and retry (STO-271); `open_for_write`
pending raises `MigrationPending` and frees both holds; mutex held raises `MigrationLockHeld`
and stays held; `migrate=False` with `wait=True` is a `ValueError`; query-log open never sleeps on
a failing open and the default budget does (so the check is not vacuous, STO-271); start open keeps
the 5 s budget and raises `STO_DB_BUSY` (STO-341); catalogue entry.

## Deviations and assumptions

1. `open_for_write` gained `budget_s`. The brief says FB-1 added `budget_s` to the open path, but it exists
   only on `connect`, `inspect_database` and `probe_version`; `open_for_write` built its own `OpenBudget()`.
   I added the parameter to `open_for_write` (a file on the task's list) and use it. Default is the same 5 s.
2. `migrate=False` with `wait=True` raises `ValueError`. The plan names only `(wait=False, migrate=False)`.
3. For a log at version 0 the new-log path reuses `_migrate`, so it also does its free-space check
   (STO-253 step 2) on an existing empty file; no backup (from version 0).
4. The older-schema check runs after both holds are taken (as the plan says), so a held lock on an
   older log is reported as "migration in progress", not "pending".
5. The constructor's failed open logs one warning (`the query log is not open yet (...)`), and neither
   counts a drop nor sets the notice flag (no record was lost). The batch's own drop logs its single
   warning. M0 logged two lines per failed batch (open failure plus drop); now one.
6. `QueryLogWriter._expected` comes from the given migrator's scripts (was always the package's).
   `purge_and_truncate` still uses the package's scripts; not in scope.
7. `ruff format src ...` printed "2 files reformatted"; the tracked-file diff shows only my three source files,
   but one of the two could have been an untracked file of Task 19 in `src/retrellysrag/tiers/`.
   I cannot tell which; the final `ruff format --check` passes.
8. `migrate_query_log_at_start` is not wired into any caller (P4 and P6 do, per the plan).
