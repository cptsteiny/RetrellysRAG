# M1 P1 fix batch FB-5: the probe's `-shm`, the kill test's limit, the read-side budget tests

Plan: `docs/plans/2026-11-29-m1-p1-storage-core.md`. Findings: FB1-F1 (option (a), coordinator's
decision), FB1-F2 and FB1-F3 of "Re-review of FB-1" in `docs/plans/reviews/m1-p1-r2-open-path.md`
and its audit. Not committed.

## Result in one line

FB1-F1's defect is fixed (the probe no longer uses `readonly_shm=1`) and tested by a two-thread
test that fails on HEAD; FB1-F2 and FB1-F3 are done. **One part is not done:** mapping a
`SQLITE_READONLY` error on a corpus write to a catalogue code. No existing code fits, so I
stopped there as the dispatch said (see "Not done").

## Files

| File | Change |
|---|---|
| `src/retrellysrag/storage/sqlite.py` | `probe_through_wal` opens `?mode=ro` without `readonly_shm=1`; docstring says why (one `-shm` mapping per file per process; the first opener decides whether it is read-only) and that the probe may change `-shm`; the comment of the missing-file branch now names the `-wal`/`-shm` going away |
| `src/retrellysrag/storage/migrate.py` | docstrings only (module and `probe_version`): no `readonly_shm`; the probe may change `-shm`, never the database or `-wal` |
| `tests/storage/test_reopen_after_crash.py` | 3 new test functions (4 cases); `_flaky_settings` takes the statement to fail; the probe-URI assertion now requires no `readonly_shm`; the kill test's time limit |
| `tests/storage/test_m1_schema.py` | 1 new test function; `_except_shm` helper; the two report-only tests assert the clarified rule |

`storage/corpus.py` was not changed.

## Requirements covered by passing tests

| ID | Tests (new or changed) |
|---|---|
| STO-253 (read path, choice 4: an ordinary or report-only read never breaks the corpus for a writer) | `test_probe_never_makes_another_open_read_only__STO_253__STO_341` (new) |
| STO-253 (report-only read, spec 02 section 14 as clarified by the FB1-F1 audit) | `test_report_only_read_leaves_older_corpus_unchanged__STO_253`, `test_report_only_read_after_a_crash_changes_no_file__STO_253` (changed); `test_probe_rereads_the_header_when_the_wal_goes__STO_253` (new) |
| STO-341 (one budget per read open) | `test_one_read_open_spends_one_budget__STO_341[ordinary]`, `[report-only]`, `test_report_only_probe_shares_the_read_budget__STO_341__STO_253` (new); `test_read_open_after_a_crash_retries_the_probe__STO_341__STO_253` (URI assertion changed); `test_open_right_after_killing_a_writer__STO_341` (limit changed) |

## What each test checks

| Test | Checks |
|---|---|
| `test_probe_never_makes_another_open_read_only` | A child process writes a current corpus with `wal_autocheckpoint = 0` and calls `os._exit` (non-empty `-wal`, no connection open in the test process). Thread A runs a report-only `SqliteCorpusStore.open`; its probe connection's `close` is held. The main thread opens a write store and a raw read connection, releases the probe, and writes: the write commits. A second write store opened after the probe closed, while that reader is open, writes too. The reader sees the crashed row and both new rows |
| `test_one_read_open_spends_one_budget[ordinary/report-only]` | `Migrator.open_for_read`: `inspect_database` succeeds after 4.5 s (fake clock), then `connect`'s first settings statement (`busy_timeout`) fails for good: `STO_DB_BUSY` `open_failed` with at most 5 s spent. Pins the budget on `connect` (and on `inspect_database`) |
| `test_report_only_probe_shares_the_read_budget` | A report-only read through a `-wal`: the probe's connection succeeds after 4.5 s, every later open fails: at most 5 s. Pins the budget on the probe and on `inspect_database` |
| `test_probe_rereads_the_header_when_the_wal_goes` | Header says version 1, the `-wal` says 2. Inside the probe (a wrapper around `probe_through_wal`) the last writer closes, which checkpoints and removes the `-wal`; the real probe returns `None`; `probe_version` must report 2 (the re-read header), not 1 |
| report-only tests (changed) | `corpus.db` and `-wal` byte-identical; listing and digests equal for every file except `-shm`, so no other file is created, changed or removed; `-shm` may be created or changed |

## Error classes at the boundary touched

The probe's error classes are unchanged from FB-1 (its report's table): disk I/O and, on Windows,
sharing or `SQLITE_CANTOPEN` retry within the budget, then `STO_DB_BUSY` `open_failed`;
`SQLITE_CANTOPEN` with the `-wal` or `-shm` now missing reads the header; corruption halts
(`STO_DB_CORRUPT`); `STO_NOT_OUR_DB` falls through on the ordinary read path. What FB-5 removes is
the source of the raw `SQLITE_READONLY` on the write path that FB1-F1 found. A `SQLITE_READONLY`
from another cause still leaves `write_txn` raw (see "Not done").

## Red run (step 1)

The two changed test files were copied into a scratch worktree at HEAD (`751a932`;
`git worktree add --detach <scratchpad>/fb5-red HEAD`), run there, and the worktree removed
(`git worktree remove --force`). Command:
`timeout 600 uv run pytest -q -p no:cacheprovider tests/storage/test_reopen_after_crash.py tests/storage/test_m1_schema.py -m "slow or not slow" -k "probe or budget or report_only or killing"`.
Result: `3 failed, 14 passed, 36 deselected`.

| Test | Failure on HEAD |
|---|---|
| `test_probe_never_makes_another_open_read_only__STO_253__STO_341` | `sqlite3.OperationalError: attempt to write a readonly database` at `src/retrellysrag/storage/sqlite.py:497` (`BEGIN IMMEDIATE`), from `first.write(...)`: the reviewer's failure |
| `test_read_open_after_a_crash_retries_the_probe__STO_341__STO_253[ordinary]`, `[report-only]` | `assert ('mode=ro' in '...corpus.db?mode=ro&readonly_shm=1' and 'readonly_shm' not in ...)` |

The FB1-F3 tests test code that exists, so they pass on HEAD. Each was shown to fail with its fix
reverted, one change at a time, in the same worktree (`migrate.py` restored after each):

| Mutation of `migrate.py` | Fails |
|---|---|
| line 340, `probe_version(path)` without `budget_s=budget` | `test_report_only_probe_shares_the_read_budget`: `assert 9.609... <= 5.0` |
| line 345, `inspect_database(path)` without the budget | `test_one_read_open_spends_one_budget[ordinary]`, `[report-only]` and `test_report_only_probe_shares_the_read_budget`: `assert 9.49... <= 5.0` (each) |
| line 349, `connect(...)` without the budget | `test_one_read_open_spends_one_budget[ordinary]`, `[report-only]`: `assert 9.64... <= 5.0` |
| line 180, the header re-read replaced by `pass` | `test_probe_rereads_the_header_when_the_wal_goes`: `assert (1381257795, 1) == (1381257795, 2)` |
| none | `5 passed` |

The changed report-only tests pass on HEAD: they relax an assertion, as the audit decided. The kill
test's limit is a tolerance; it cannot fail on this Mac either way (FB-1's report says the same).

## Commands and results

| Command | Result |
|---|---|
| `timeout 600 uv run pytest -q -p no:cacheprovider tests/storage/test_reopen_after_crash.py tests/storage/test_m1_schema.py -m "slow or not slow"` (3.13) | `53 passed`, exit 0 |
| `timeout 600 uv run --isolated --python 3.12 pytest -q -p no:cacheprovider tests/storage/test_reopen_after_crash.py tests/storage/test_m1_schema.py -m "slow or not slow"` | `53 passed`, exit 0 |
| `timeout 600 uv run pytest -p no:cacheprovider "tests/storage/test_reopen_after_crash.py::test_open_right_after_killing_a_writer__STO_341" -m "slow or not slow" -rA` | `1 passed`, exit 0 |
| the two-thread, header and crash tests, 15 runs in a row | `3 passed` each time |
| `timeout 900 uv run pytest -q -p no:cacheprovider tests/storage -m "slow or not slow"` (3.13) | `624 passed, 1 skipped`, exit 0 (see below) |
| `uv run ruff check` on the four files | `All checks passed!`, exit 0 |
| `uv run ruff format` on the four files | `4 files left unchanged`, exit 0 |

### Whole storage directory

`624 passed, 1 skipped in 373.71s`, exit 0 (Python 3.13, slow tests included). Other agents
(FB-6, Task 22) were editing files under `tests/storage` and `storage/` during the run, so this
is a snapshot of a shared tree; the coordinator's whole-suite run is the gate. The one skip
was not looked into; it is not in my files.

## Deviations and assumptions

1. **The spec text is not yet clarified.** Spec 02 section 14's test still reads "creates,
   changes or removes no file in the corpus directory (no `-wal`, `-shm`, ...)". The tests follow
   the coordinator's audit of FB1-F1: "a report-only read may create or change `-shm` ... while
   the database file and `-wal` stay unchanged and nothing else is created". Spec files were not in
   my file list; the end-of-phase clarification should carry it (and drop FB-1 deviation 1's
   proposal to add `readonly_shm=1` to section 14).
2. **The header fallback for a missing `-shm` is kept.** Without `readonly_shm` the probe could
   now read through a `-wal` whose `-shm` is missing (SQLite would create the `-shm`). I left
   `probe_through_wal`'s `present()` check as it was: the smallest change, it creates no file, and
   at worst reports a false "pending", never a false "current" (FB-1 deviation 1). The test of
   that case no longer asserts that `-shm` stays absent, because the clarified rule allows it.
3. **The read-only probe does not checkpoint.** The `-wal` stays byte-identical after a report-only
   read that follows a crash, also with the probe now rebuilding a read-write `-shm`; a `mode=ro`
   connection cannot checkpoint, so its close leaves the `-wal`. The crash test asserts this.
4. **Kill test limit.** `budgets * REOPEN_BUDGET_S + 5.0`, with two budgets for the ordinary read
   and one for a write open or a report-only read. The margin grew from 3 s to 5 s for slow
   runners, as asked. A write open's limit is therefore 10 s instead of 8 s. An ordinary read
   of an older corpus could spend a third budget (the no-wait `open_for_write`), but the kill
   test's corpora are current, so two is the bound there.
5. **The two-thread test holds the probe through `sqlite3.connect`'s `factory`.** The fake applies
   only to the first `uri=True` open with `mode=ro` (the probe), so every other open is real. The
   probe's `close` signals that it has read (its `-shm` mapping is then open) and waits for the
   release. The test uses the report-only open in thread A; the ordinary read uses the same
   `probe_version`.
6. **Windows.** Not run here. The test has no platform skip, so the Windows CI leg checks it.

## Not done

**Mapping `SQLITE_READONLY` on a corpus write to a catalogue code.** The dispatch says: "pick
the existing code whose meaning fits per spec 02 section 16 ...; if none fits, stop and report
rather than add a code". None fits:

| Code | Why it does not fit |
|---|---|
| `STO_REGISTRY_READONLY` | Names the registry: hint "Make `registry.db` writable, or restart". A corpus write is not a registry write |
| `COR_CORPUS_READ_ONLY` | The `read_only` access rule of COR-301 (hint: "The user clears the rule through the CLI or the `config` tool"); a different subsystem's policy flag, not a file the process cannot write |
| `STO_SCHEMA_TOO_NEW` | Spec 02 uses it for a read of an older corpus that cannot be migrated; its hint ("Update the plugin, or reopen the database for writing") misleads on a write |
| `STO_DB_BUSY` | Retryable. Right for the transient members of the family (`SQLITE_READONLY_RECOVERY`, `_CANTINIT`, `_CANTLOCK`, and the shared read-only `-shm` this batch removes), wrong for a file or directory made read-only or a database moved while open (`SQLITE_READONLY_DBMOVED`). M0's lesson is exactly that wrong class |
| `STO_DB_CORRUPT`, `STO_DISK_FULL` | Other conditions |

After FB-5 the cause FB1-F1 found is gone, so a raw `SQLITE_READONLY` on the write path now needs
the corpus file or directory made read-only, or the database moved, while a write store is open.
Options for the coordinator (a new code touches spec 02 section 16 and the catalogue):

- (a) Add `STO_DB_READONLY` (error, not retryable, hint "Make the corpus directory and
  `corpus.db` writable, then open the corpus again") and map the whole family to it in
  `translate`. Recommended: one class, a true hint.
- (b) Split the family: `SQLITE_READONLY_RECOVERY`, `_CANTINIT` and `_CANTLOCK` to `STO_DB_BUSY`
  (retry), and the rest to (a)'s new code.
- (c) Leave it raw until the worker's error boundary (a later phase) classes unknown errors.

The `corpus.py` change the dispatch allowed for this was therefore not made.
