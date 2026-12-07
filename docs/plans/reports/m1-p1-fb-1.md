# M1 P1 fix batch FB-1: the read-path probe, the read-only `-shm`, the open budget, a drive-relative data home

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`. Findings fixed: R1-F1 and R2-F1 (one
defect), R1-F2, R2-F2 (the budget parameter only), R2-F4 (done), R2-F3. Sources:
`docs/plans/reviews/m1-p1-r1-schema-interfaces.md`, `docs/plans/reviews/m1-p1-r2-open-path.md`
and the coordinator's Audit sections. Not committed.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/sqlite.py` | `OpenBudget` (one STO-341 budget that several opens spend together); `_open_with_retry` takes a budget (a number or an `OpenBudget`, default `REOPEN_BUDGET_S`; 0 is one attempt) and charges an `OpenBudget` with its time; `connect` and `inspect_database` take `budget_s`; new `probe_through_wal` (the WAL branch of the version probe, read-only on `-shm` too, through the retry); the give-up message names the seconds actually spent instead of the constant |
| `src/retrellysrag/storage/migrate.py` | `probe_version(path, *, budget_s)` uses `probe_through_wal` and falls back to the header when `-wal` or `-shm` is missing; the old `_probe_through_wal` is removed; `open_for_read` and `open_for_write` each create one `OpenBudget` and pass it to all their opens (`_state_for_write`, `_finish_open`, `_migrate`, `_migrate_without_waiting` take it) |
| `src/retrellysrag/storage/corpus.py` | `_migrate_before_read` lets only `STO_NOT_OUR_DB` from the probe fall through; every other probe error is raised |
| `src/retrellysrag/config/process.py` | `_join_relative(value, base, pathmod=os.path)`: join, normalise, then `abspath` when still not absolute (a Windows drive-relative argument on another drive) |
| `tests/storage/test_reopen_after_crash.py` | 4 new test functions (6 cases); the kill test gains read rounds (6 rounds: write, ordinary read, report-only read, twice) |
| `tests/storage/test_m1_schema.py` | the WAL branch of the report-only test restored to the full check, its live writer moved to a child process; 2 new test functions (3 cases) |
| `tests/config/test_relative_data_home.py` | 1 new test function; 2 new cases in the helper/settings agreement test |

Not changed: `storage/querylog.py` (Task 11 sets the budget to 0 there), `plugin/bin/_data_home.py`
(see deviation 5), and every wave 2 file.

## Requirements covered by passing tests

| ID | Tests (new or changed) |
|---|---|
| STO-341 (the read open; the budget; one budget per open) | `test_read_open_after_a_crash_retries_the_probe__STO_341__STO_253` (ordinary, report-only), `test_read_open_gives_up_after_the_budget__STO_341__STO_253` (ordinary, report-only), `test_open_budget_parameter__STO_341`, `test_one_write_open_spends_one_budget__STO_341`, `test_open_right_after_killing_a_writer__STO_341` (slow; read rounds added) |
| STO-253 (read path, choice 4; report-only read) | `test_read_path_never_swallows_a_probe_error__STO_253__STO_341` (`STO_DB_BUSY`, `STO_DB_CORRUPT`), `test_report_only_read_leaves_older_corpus_unchanged__STO_253` (full check restored), `test_report_only_read_after_a_crash_changes_no_file__STO_253` |
| STO-344 (a relative `--data-home`) | `test_drive_relative_argument_resolved__STO_344`, `test_helper_and_process_settings_agree__STO_344` (cases `drive_relative_variable`, `drive_relative_redirect`) |

## Error classes at the boundaries touched

| Where | Error | Class | Test |
|---|---|---|---|
| Read path, version probe (`_migrate_before_read`) | `STO_NOT_OUR_DB` (missing, short, foreign file) | falls through to the read open, which reports it (STO-250), as before | existing tests of missing and foreign files (in `test_report_only_read_leaves_older_corpus_unchanged__STO_253`) |
| Read path, version probe | `STO_DB_BUSY` (after STO-341's budget, `reason = open_failed`, or a busy file) | retry: raised with its own code, never "nothing to migrate" | `test_read_path_never_swallows_a_probe_error__STO_253__STO_341[STO_DB_BUSY]`, `test_read_open_gives_up_after_the_budget__STO_341__STO_253` |
| Read path, version probe | `STO_DB_CORRUPT` | halt: raised as is | `test_read_path_never_swallows_a_probe_error__STO_253__STO_341[STO_DB_CORRUPT]` |
| Probe connection (`probe_through_wal`) | disk I/O error, or on Windows a sharing error or `SQLITE_CANTOPEN` | retried within the budget, then `STO_DB_BUSY` `open_failed` | `test_read_open_after_a_crash_retries_the_probe__STO_341__STO_253`, `test_read_open_gives_up_after_the_budget__STO_341__STO_253` |
| Probe connection | `SQLITE_CANTOPEN` with the `-wal` or `-shm` now missing | not an error: the header is read | `test_report_only_read_after_a_crash_changes_no_file__STO_253` (the `-shm` deleted) |
| `connect`, `inspect_database` with `budget_s=0` | a retryable open error | one attempt, then `STO_DB_BUSY` `open_failed` | `test_open_budget_parameter__STO_341` |

## Red run (step 1)

The three changed test files were copied into a scratch worktree at `HEAD` (0711c52;
`git worktree add --detach <scratchpad>/fb1-red HEAD`), run there, and the worktree removed
(`git worktree remove --force`). Command:
`timeout 600 uv run pytest -q -p no:cacheprovider tests/storage/test_reopen_after_crash.py tests/storage/test_m1_schema.py tests/config/test_relative_data_home.py -k "probe or budget or crash or drive_relative or report_only"`.
Result: `11 failed, 20 passed, 37 deselected`.

| Test | Failure on `HEAD` |
|---|---|
| `test_read_open_after_a_crash_retries_the_probe__STO_341__STO_253[ordinary]`, `[report-only]` | `sqlite3.OperationalError: disk I/O error` (the probe's raw connect, not retried) |
| `test_read_open_gives_up_after_the_budget__STO_341__STO_253[ordinary]`, `[report-only]` | `sqlite3.OperationalError: disk I/O error` (raw, after one attempt, no `STO_DB_BUSY`) |
| `test_open_budget_parameter__STO_341` | `TypeError: connect() got an unexpected keyword argument 'budget_s'` |
| `test_one_write_open_spends_one_budget__STO_341` | `assert 9.613518459494168 <= 5.0` (two budgets: about 4.5 s in `inspect_database`, then about 5 s more in `connect`) |
| `test_report_only_read_leaves_older_corpus_unchanged__STO_253` | `Differing items: {'corpus.db-shm': ...} != {'corpus.db-shm': ...}` |
| `test_report_only_read_after_a_crash_changes_no_file__STO_253` | `Differing items: {'corpus.db-shm': '9d866611...'} != {'corpus.db-shm': '31eff505...'}` (the probe rewrote `-shm` after the crash) |
| `test_read_path_never_swallows_a_probe_error__STO_253__STO_341[STO_DB_BUSY]`, `[STO_DB_CORRUPT]` | `Failed: DID NOT RAISE RagError` (the probe error was swallowed and the version-1 corpus opened as it was) |
| `test_drive_relative_argument_resolved__STO_344` | `AttributeError: module 'retrellysrag.config.process' has no attribute '_join_relative'` |

These did not fail on `HEAD`, and could not on this Mac:

- The two new agreement cases (`drive_relative_variable`, `drive_relative_redirect`) are
  guards. Both sides already ignore `C:dir` as a source that is not absolute, on every system
  (deviation 5).
- The kill test's read rounds pass on POSIX either way. The reviewer noted the same for the
  write rounds. They are evidence only on the Windows CI leg.
- The first, in-process version of the restored WAL-branch assertion still failed after the
  fix. That led to deviation 2.

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest -q -p no:cacheprovider tests/storage/test_reopen_after_crash.py tests/storage/test_m1_schema.py tests/config/test_relative_data_home.py -m "slow or not slow"` | `68 passed`, exit 0 |
| `timeout 600 uv run pytest -q -p no:cacheprovider "tests/storage/test_reopen_after_crash.py::test_open_right_after_killing_a_writer__STO_341" -rA` | `1 passed` (6 rounds), exit 0 |
| `timeout 900 uv run pytest -q -p no:cacheprovider tests/storage tests/config tests/plugin tests/cli tests/api tests/model --ignore=tests/storage/test_keyword.py --ignore=tests/storage/test_chunks.py --ignore=tests/storage/test_artifacts.py --ignore=tests/storage/test_documents.py --ignore=tests/storage/test_protocols.py` (3.13) | `810 passed, 2 deselected`, exit 0 |
| the same on 3.12: `timeout 900 uv run --isolated --python 3.12 pytest ...` (same paths and ignores, plus `--ignore=tests/config/test_corpus_layer.py`) | `810 passed, 2 deselected`, exit 0 |
| `uv run ruff check src tests/storage/test_reopen_after_crash.py tests/storage/test_m1_schema.py tests/config/test_relative_data_home.py` | `All checks passed!`, exit 0 |
| `uv run ruff format` on the seven changed files | unchanged after the last edit, exit 0 |

Wave 2 agents were working in the same tree, so I ran only the affected directories and left
out their test files: `test_keyword.py`, `test_chunks.py`, `test_artifacts.py`,
`test_documents.py` and `test_protocols.py`. An earlier run that included them by mistake (zsh
does not split a variable into words) had failures in `tests/storage/test_keyword.py` and
`tests/storage/test_protocols.py` (`TestKeywordIndexDefault`), both wave 2 work in progress.
Those failures are reported here and were not touched. A first 3.12 run stopped at
collection: `tests/config/test_corpus_layer.py` (another agent's new file) imports
`retrellysrag.storage.settings`, which did not exist yet. The rerun leaves that file out. The
coordinator runs the whole suite.

## Deviations and assumptions

1. **A `-wal` without its `-shm` reads the header (R1-F2's open question).** Spec 02
   section 14 says the probe reads "through a read-only connection (`mode=ro`, `query_only`)
   that uses the existing `-wal` and `-shm` files", and that its test "creates, changes or
   removes no file". With `readonly_shm=1` SQLite cannot open a missing `-shm`. Creating one
   would break the second sentence. So `probe_version` reads the header instead, which may be
   older than the `-wal`. The result is a false "pending" at worst, never a false "current",
   by the same argument the R1 reviewer accepted for the header-then-`-wal` race. An ordinary
   read then finds the database current under the lock and opens it. The same fallback covers
   a `-wal` or `-shm` that disappears during the probe: the last writer closed and
   checkpointed it, so the re-read header is current. **Spec point for the end-of-phase
   clarification:** add `readonly_shm=1` to section 14's description of the probe, and the
   header fallback for a missing `-shm`.
2. **The live writer of the report-only test is now a child process.** SQLite's unix VFS
   shares one `-shm` mapping (one shm node per inode) between all connections of a process.
   With the writer in the test process, the probe used the writer's read-write mapping and
   changed `-shm` even with `readonly_shm=1`. With the writer in another process, the probe
   left `-wal` and `-shm` byte-identical (checked in a scratch script and by the test). An
   older corpus can only be held open by a process running older code, which is never the
   process doing the report-only read, so the child process is the case the spec describes.
   The test now asserts the full listing (size and modification time) and every file's
   digest, which restores the assertion Task 4's deviation 8 relaxed.
3. **The give-up message.** It said "still failing after 5 s" from the constant. With a
   budget parameter it now gives the seconds actually spent (`{elapsed:.1f} s`), so a budget-0
   open does not claim 5 s. STO-341 asks only that the message "names the I/O error and says
   to run `doctor`". Both still hold, and the existing tests that check that still pass.
4. **R2-F4 was simple, so it is done, for reads too.** An `OpenBudget` is charged only with
   the time spent inside retried opens. The `migrate.lock` wait (up to 60 s) and the
   migration itself therefore do not use it up. One `open_for_write` retries for at most 5 s
   in total over `inspect_database` (twice when it re-checks under the lock) and `connect`.
   `open_for_read` does the same over the probe, `inspect_database` and `connect`. Still two
   budgets per corpus read open: the ordinary read's `_migrate_before_read` probe uses its
   own, and `open_for_read` (plus the no-wait `open_for_write` when a migration runs) uses
   another. That is bounded, and I left it rather than thread a budget through `corpus.py`.
   Callers that pass no budget keep 5 s per call.
5. **`plugin/bin/_data_home.py` needed no change for R2-F3.** The helper takes no
   `--data-home` argument. Its sources (`RETRELLYSRAG_HOME`, `CLAUDE_PLUGIN_OPTION_DATA_HOME`,
   the redirect) must already be absolute (STO-344: "Every other source must hold an absolute
   path on the running system"). `Path("C:dir").is_absolute()` is false on Windows and POSIX
   alike, so both the helper and `resolve_process_settings` ignore a drive-relative value
   there with the same notice. The two new agreement cases pin that. Only the argument path
   in `config/process.py` resolves a relative value, and that is where the fix is.
6. **On Windows, `abspath` reads the per-drive working directory.** `os.path.abspath("C:dir")`
   (`GetFullPathNameW`) resolves against the process's working directory for drive `C:`, or
   `C:\` when it has none. That is the coordinator's "os.path.abspath semantics". The
   every-system test runs `ntpath` with a faked `abspath`. The Windows branch uses a drive
   letter other than `tmp_path`'s (`Q:`, or `R:`) and checks only that the result is
   absolute, on that drive, and ends in `dir`, because the per-drive directory of a missing
   drive is its root.
7. **`readonly_shm` on Windows was not run here.** I expect the Windows VFS to honour it as
   the unix one does (it opens `-shm` read-only and uses heap memory when it cannot take the
   init lock). Windows CI checks it: `test_report_only_read_after_a_crash_changes_no_file`
   and the restored WAL branch have no platform skip. If Windows changes `-shm` anyway, that
   test fails, and the fix becomes a branch, not a skip.

## Not done

- **R1-F1's unverified extra (a UNC path in the probe URI).** `Path.resolve().as_uri()` gives
  `file://server/share/...`, and SQLite refuses a URI authority other than `localhost`. This
  is unchanged and untested; it needs a Windows CI test with a UNC path. The probe URI also
  does not use `long_path`. Both were out of FB-1's list.
- **R2-F2's query-log side:** Task 11 sets `budget_s=0` on the query path, as the audit says.
- **Platforms.** The Windows behaviour of `readonly_shm` and of the drive-relative branch was
  not run here (macOS only).
