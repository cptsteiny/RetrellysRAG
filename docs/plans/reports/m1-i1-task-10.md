# M1 I1 Task 10: crash and maintenance files

Task 10 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` ("Crash and maintenance files", as
Task 8 steps 3 and 4; choices 4 and 5). Audit worked through:
`docs/plans/reports/test-audit-storage-concurrency.md`, the sections for
`test_reopen_after_crash.py`, `test_purge_superseded_holder.py`, `test_querylog_no_wait.py`,
`test_db_readonly.py`, `test_copy.py` and `test_maintenance.py`, with the "Requirements whose only
test here is weak" list, the top recommendations and the xdist notes where they name these files.
`docs/plans/reports/test-audit-storage-data.md` has no section for these six files.

## Items handed over, and how each was met

| Dispatch item | How met | Test | Planted fault (new test red) |
|---|---|---|---|
| STO-001: delete every derived file, run the rebuild the spec names, same keyword and vector lookups, tables unchanged; fault: a rebuild that skips one derived kind | Rewritten, name kept (the M0 map cites it). A corpus of 60 chunks and a table summary, each with a vector, `data.vectors.sqlite_scan_rows = 0` so a vector file serves search. A worker (production kinds) runs on a thread and builds the file. Then the test writes `tmp/` files and the plugin cache, records keyword answers (6 expressions, ids and scores), dense answers (12 queries) and every row of every source-of-truth table, deletes every file under `vectors/` (vector and approximate-index files), both `tmp/` directories and `<data home>/cache/`, checks none is left and the file serves nothing, calls `rebuild_derived` (STO-284) while that worker still holds the lease, waits for its jobs, and asserts: a vector file again serves every live row with an empty delta; the same keyword and dense answers (scores within 1e-6); every source-of-truth table unchanged; `check_data_home` and `check_corpus(full)` ok | `test_maintenance.py::test_deleting_derived_files_loses_nothing__STO_001` | A, C, D below; the old test passed A and C |
| VANITY helper test `test_reopen_after_crash.py:825` | Deleted (the plan allows it): it tested `tests.support.procs.wait_for`, not product code. `tests/support/` self-tests belong to no wave-6 task, so no new file was added there | — | — |
| Catalogue-literal test `test_querylog_no_wait.py:459` | Deleted. The catalogue's kind is behaviour every other test of the file reaches (`take_notices` calls `make_notice`, which refuses an error code); the message text is not stated by any spec (EVL-003 names the code only) | the other tests of the file | J |
| Sibling-rule test `test_db_readonly.py:232` | The test arranges the read-only sibling itself: `_leave_siblings` copies a live `-wal` (with frames) and `-shm`, puts them back after the last close, and makes the `-shm` read-only (asserted unwritable before the open). Parametrized: `ours` (storage restores the mode, the write succeeds) and `another` (`_chmod` refused: `STO_DB_READONLY` naming `registry.db-shm`, nothing written). No outcome depends on what the platform left | `test_sibling_that_cannot_be_made_writable_raises_db_readonly__STO_288[ours, another]` | K, L |
| `test_copy.py`: events in place of the sleeps | `sleep(0.3)` before the copy is a wait for three of the writer's commits (epoch read from the source); `sleep(0.2)` after it is a wait for a commit after the copy's epoch. The copy must hold the writer's commits from before it | `test_copy_consistent__STO_300` | G (the old test passed it) |

## Audit items, per file

### test_reopen_after_crash.py

| Audit item | Change | Fault |
|---|---|---|
| VANITY :825 | Deleted | — |
| Kill test :848, six rounds | Three rounds, one per mode (write, read, report-only); the always-true `len(retries) == 6` removed; the retries stay a recorded property (a Windows behaviour). Marked `slow` (three writer processes; 1.4 to 2.5 s at `-n 8`) | Q: every write open waits twice the budget (`time.sleep(2 * REOPEN_BUDGET_S)`): `assert 10.02 < (1 * 5.0) + 5.0` fails. P (a write open removes a leftover `-wal`) survives: the writer commits thousands of transactions a second, so its commits are checkpointed into the main file; the test asserts STO-341's open and budget, not WAL recovery (old test passed P too) |
| `_AlwaysFails` duplicated by a local `Always` | One class, defined before `_patch_connect` | — (refactor) |
| Two "one budget" tests with one fake-connect body | `_fail_opens_for(monkeypatch, clock, seconds, factory)`; the third (report-only) differs and keeps its own | — (refactor; both tests pass) |
| Platform matrix at two layers (:305, :326, :355) | Kept: predicate and connect are different layers (the audit: not duplicates) | — |

### test_purge_superseded_holder.py

| Audit item | Change | Fault |
|---|---|---|
| Timing scan (`PENDING`): `heartbeat_s=1, lapse_s=3` at :618 | `timing.worker_overrides()` through `_open_env` | — |
| :613 three scenarios in one 130-line test | Split in three. `test_purge_reads_fence_before_moving__STO_143__STO_197` (name kept, P1 map) uses `env`: the fence refused before any move, then the holder of the fence's generation purges. `test_recover_moved_waits_for_a_purge_in_flight__STO_143` uses `env` and the real mutex (the scenario tests it, so not `_own_mutexes`). `test_purge_renews_a_stale_heartbeat_before_moving__STO_198__STO_143` keeps the real `WorkerLease` and alone carries `process`; the other two moved to storage-core | S (fence read after the move): fence test fails; T (`recover_moved` skips the mutex): the wait test fails; U (`_renew` does not beat): the renewal test fails. The old test failed S, T and U too |
| :320 to :336 inline copy of `_own_mutexes` | Calls `_own_mutexes(monkeypatch)` | X (test side: `_own_mutexes` installs nothing): `[recover_moved]` fails, `assert 0 == 1` |
| Weak `assert caplog.records` (:827) | `caplog.clear()` before the case, then the one warning text from `originals.py` | V (that warning removed): new fails, `assert [] == ['a moved original could not be deleted; recover_moved will']`; old passed |

### test_copy.py

| Audit item | Change | Fault |
|---|---|---|
| Fixed sleeps as sync (:44, :46) | Condition waits on the source epoch (see above); new assertion `result.index_epoch >= seeded + 3` | G (the copy reads the main file only, no WAL): new fails `assert 1 >= (2 + 3)`; old `test_copy_consistent` passed |
| MERGE :146 `test_copy_result_is_a_usable_corpus` | Folded into `test_copy_consistent`: `application_id`, `user_version`, and now the whole `sqlite_master` schema equal the source's | I (the copy's `user_version` set to 0): new fails; old failed in the folded test |

### test_maintenance.py

| Audit item | Change | Fault |
|---|---|---|
| WEAK STO-001 (:336) | Rewritten (above) | A: `rebuild_derived` enqueues no vector rebuild: new fails (`file_rows=0, delta_rows=61`); old passed. C: the vector rebuild leaves out the last row (`high - 1`): new fails; old passed. D: the keyword rebuild leaves out the last chunk of each range: new fails on the keyword answers. B: `rebuild_derived` skips the keyword rebuild: new passes (see deviation 2) |
| MERGE :87 configured age into :49 | `test_collect_tmp__STO_279` (name kept, M0 map) ends with `data.tmp.max_age_hours = 2`: a 3-hour-old file goes, a 1-hour-old one stays | E (age fixed at 24): new fails; old failed in the merged test |
| MERGE :420 lease-hook effect | Folded into the same test: `collect_tmp_hook` removes a stale file | F (the hook does a dry run): new fails; old failed in the merged test |
| `limits.sys.platform` patch, rlimit child | KEEP, unchanged | — |

### test_querylog_no_wait.py

| Audit item | Change | Fault |
|---|---|---|
| WEAK :459 catalogue literal | Deleted | J (catalogue kind `error`): 7 tests of the file fail with `ValueError: EVL_LOG_WRITE_FAILED is an error, not a notice` |
| `< 2.0` s bounds | Kept: a stated "far under the 60 s wait of STO-253"; a mutant that waits on the lock exceeds it by 30 times | — |

### test_db_readonly.py

| Audit item | Change | Fault |
|---|---|---|
| MERGE :68 no-code text | A `None` case of `test_every_sqlite_readonly_code_translates__STO_288` (`_readonly_error(None)` sets no code) | N (message text not recognised): `[None]` fails |
| MERGE :145 nothing unwritable | The `none` case of `test_message_names_the_first_unwritable_file__STO_288`; the root skip moved to the cases that need a refused mode, so `none` runs for root as before | O (the main file not named by default): `[none]` fails |
| WEAK (conditional) :232 | Rewritten (above) | K (siblings never made writable): `[ours]` and the read-only-window test fail; L (the `-shm` never named): `[another]` fails. On this Mac the old test also failed K and L (the platform left read-only siblings); elsewhere it could pass with nothing read-only |
| :207 read-only window | KEEP, unchanged | K |

## Planted faults

Each fault is one exact substitution in `src/` (or, for X, in the test file) of a scratch worktree
at HEAD (`git worktree add --detach`, its own `uv sync`), with the new or the HEAD test file copied
in; the driver restored the file after each run. The worktree was removed with
`git worktree remove --force`.

| Fault | Change | New tests | Old tests |
|---|---|---|---|
| A | `rebuild.py` `rebuild_derived`: `for fingerprint in []:` | STO-001 fails | STO-001 passes |
| B | `rebuild_derived`: `keyword = None` | STO-001 passes (deviation 2) | passes |
| C | `vecfile._rebuild`: `_read_batch(..., high - 1, ...)` | STO-001 fails | passes |
| D | `rebuild.py` chunk range `BETWEEN ? AND ? - 1` | STO-001 fails (keyword answers) | not run |
| E | `maintenance._collect_files`: `hours = 24` | `test_collect_tmp` fails | fails (`..._uses_configured_age`) |
| F | `collect_tmp_hook`: `apply=False` | `test_collect_tmp` fails | fails (`..._is_a_lease_hook`) |
| G | `copy.py`: `shutil.copyfile` of the main file instead of `VACUUM INTO` | `test_copy_consistent` fails (and two others) | `test_copy_consistent` passes (two others fail) |
| I | `copy._finish`: `PRAGMA user_version = 0` | `test_copy_consistent` fails | `..._usable_corpus` fails |
| J | `codes_shared.py`: `EVL_LOG_WRITE_FAILED` kind `error` | 7 fail | not run |
| K | `make_siblings_writable` returns at once | `[ours]`, read-only window fail | read-only window fails |
| L | `readonly_file_label` looks at `("", "-wal")` only | `[another]`, `[shm]` fail | sibling test, `[shm]` fail |
| N | `_is_readonly`: no text match | `[None]` fails | not run |
| O | `readonly_file_label`: default `chosen = "x"` | `[none]` fails | not run |
| P | write open removes a leftover `-wal` | kill test passes (see its row) | passes |
| Q | write open sleeps `2 * REOPEN_BUDGET_S` | kill test fails (`10.02 < 10.0`) | not run |
| S | `purge`: no fence read before the moves | fence test fails | fails |
| T | `recover_moved` without the purge mutex | wait test fails (timeout 20 s) | fails |
| U | `_renew`: `renewed = True` without a beat | renewal test fails | fails |
| V | the "could not be deleted" warning removed | `test_purge_error_classes` fails | passes |
| X | test side: `_own_mutexes` installs nothing | `successor_put[recover_moved]` fails | — |

The kill test's bound (`budgets * REOPEN_BUDGET_S + 5.0`) is unchanged and fails Q, the
twice-the-budget mutant. No bound was widened.

## Guards and branches this task adds

The task adds no product code and no error boundary. Test-side guards:

| Guard | Test | Mutant |
|---|---|---|
| Every derived file gone, and no file serving search, before the rebuild | STO-001 | A, C (the post-rebuild checks would be vacuous without them) |
| Rebuild while a worker already holds the lease, so its lease-start `vector_file_checks` cannot stand in for `rebuild_derived` | STO-001 | A (a fresh worker would rebuild the missing file at acquire) |
| `-shm` asserted unwritable before the open | sibling test | none: a platform where `chmod` does not take fails at the precondition instead of passing vacuously |
| Writer committed before and after the copy | `test_copy_consistent` | G |

## Runs

One Mac (Apple silicon), Python 3.13 unless stated, `-p no:cacheprovider`, the six files.

| Command | Result |
|---|---|
| `timeout 600 uv run pytest -n 8 -q --junitxml=<f> <six files>`, 10 times | 10 of 10 exit 0, `110 passed` in 3.70 to 3.99 s |
| `timeout 600 uv run --isolated --python 3.12 pytest -n 8 ...` | exit 0, `110 passed` in 4.10 s |
| `uv run python tools/test_budget.py <f>` on each of the 11 files | exit 0 on all 11, `0 unmarked tests over the 2.0 s budget` |
| `uv run python tests/tools/test_timing_scan.py <six files>` | exit 0, `no offenders` |
| `uv run ruff check <six files>`; `uv run ruff format --check <six files>` | exit 0; `6 files already formatted` |

An earlier set of ten runs, before the kill test was marked `slow`, showed it at 1.4 to 2.5 s
(over 2.0 s in four runs); it is the one `slow` test added. Its earlier loop printed exit codes
after a command substitution, so those codes are not evidence; the set above was re-run with each
status captured. Slowest unmarked tests (max over the 11 runs): STO-001 1.68 s, the STO-198
renewal test 1.52 s, `test_recover_moved_busy_write_lock_touches_nothing` 1.30 s (unchanged),
`test_check_data_home__STO_280` 1.16 s (unchanged).

Test functions per file (HEAD to now): reopen 19 to 18, purge 19 to 21, copy 6 to 5,
maintenance 19 to 17, querylog_no_wait 13 to 12, db_readonly 16 to 14 (cases: 110 collected).

Whole-tree checks, with Tasks 9, 12 and 13 editing other files at the same time:

| Command | Result |
|---|---|
| `uv run ruff check` | exit 1: offenders only in other tasks' files (`tests/cli/test_output.py`, `tests/config/test_keys_m1.py`, `test_registry.py`, `test_userfile.py`, `tests/support/repo_parse.py`, `spec_tables.py`, `tests/tools/test_spec_check.py`, `test_supply_chain_strict.py`, `test_lock_checks.py`) |
| `uv run ruff format --check` | exit 1: `tests/api/test_engine.py`, `tests/cli/test_output.py`, `tests/plugin/test_launcher.py` (not mine) |
| `timeout 1500 uv run pytest` | exit 0, `2000 passed in 81.54s` |
| `timeout 600 uv run pytest --serial` | exit 0, `7 passed, 2002 deselected` |
| `timeout 1500 uv run --isolated --python 3.12 pytest` | exit 0, `1999 passed in 76.83s` |
| `uv run python tools/trace_check.py --milestone M0` | `untested: 0` |
| `... --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | `untested: 0` |
| `... --milestone M1 --phase I1 --phase-map ...` | `untested: 1` (RDM-225), as before |

## Requirements covered by passing tests

STO-001 (rewritten), STO-143, STO-166, STO-197, STO-198, STO-235, STO-253, STO-271, STO-279 to
STO-281, STO-286, STO-288, STO-289, STO-300, STO-341, STO-343, STO-346. No test named in a
requirement map was removed or renamed (M0 map: `test_deleting_derived_files_loses_nothing__STO_001`,
`test_collect_tmp__STO_279`, `test_copy_consistent__STO_300` and the other maintenance rows; P1 map:
`test_purge_reads_fence_before_moving__STO_143__STO_197`, `test_open_right_after_killing_a_writer__STO_341`,
`test_query_log_open_never_waits_on_another_process_lock__STO_346` and the purge rows).

## Deviations and assumptions

1. **STO-001 reads "the rebuild the spec names" as `rebuild_derived` (STO-284)**: "rebuild_derived
   (corpus) ... rebuilds every vector file and drops all approximate indexes; afterwards search
   returns the same results as before (STO-001)". It runs with a worker already holding the lease,
   because a worker that starts after the deletion rebuilds a missing vector file at its acquire
   (`vector_file_checks`), which would hide fault A.
2. **Fault B passes, by design.** STO-001 names derived files: "a vector file, an approximate index,
   a file in a `tmp/` directory, the plugin cache". The keyword index lives in `corpus.db`, so no
   deleted file holds it and skipping its rebuild loses nothing. The keyword rebuild still runs and
   its answers are compared (fault D). Emptying `chunk_fts` is STO-284's test in `test_rebuild.py`
   (Task 12's file).
3. **No approximate-index file exists in M1** (`rebuild_derived`: "no approximate index exists
   before M7"); the test deletes every file under `vectors/`, `vectors/ann/` included, so one would
   be covered when it appears.
4. **"Tables unchanged"** compares every row of every table except those the rebuild and the lease
   write by spec: the keyword tables (compared by their answers), `corpus_meta` (fence, STO-197;
   `keyword_options`, STO-283), `index_epoch`, `jobs`, `job_checkpoints`, `run_reports`,
   `sqlite_sequence`, and `embedding_spaces.file_name`/`file_generation` (STO-113 step 5).
5. **The VANITY test was deleted, not moved**: a `tests/support/` self-test file is in no wave-6
   task's file list.
6. **`test_recover_moved_waits_for_a_purge_in_flight__STO_143` uses the real mutex**, not
   `_own_mutexes` (the audit's suggestion): the scenario is the mutex ordering two threads of one
   process.
7. **Merges were folds, not parametrizations**, where the mapped test name had to stay
   (`test_collect_tmp__STO_279`, `test_copy_consistent__STO_300`).

## What I would change in the files I may not edit

- `tests/support/maint_writer.py`: a `--no-checkpoint` mode (`wal_autocheckpoint = 0`) would let
  the kill test also assert that the commits only in the `-wal` survive the open (fault P). Not
  needed by STO-341's text.
- None in `lease_kit.py`, `timing.py` or the database fixtures.

## CH rows

None: no plan, spec or kickoff text was changed.

## Open items

1. **P1 plan prose.** `docs/plans/2026-11-29-m1-p1-storage-core.md` (frozen), STO-198 row, cites
   `test_purge_reads_fence_before_moving__STO_143__STO_197` with "(heartbeat clause asserted there
   too)"; that clause is now `test_purge_renews_a_stale_heartbeat_before_moving__STO_198__STO_143`.
   RDM-203 still passes (the named test exists). The coordinator may want a kickoff note, as for
   Task 8's open item 1.
2. **Windows.** The new sibling test makes a leftover `-shm` read-only by `os.chmod` (the
   read-only attribute on Windows) and expects SQLite to refuse the write; checked on macOS only.
   CI's Windows leg (Task 16) is the check.
3. **Whole-tree lint and format** fail in other tasks' files (listed above); this task's files pass.
