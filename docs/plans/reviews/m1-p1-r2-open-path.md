# M1 P1 review unit R2: open and path follow-ups (Tasks 7 and 9)

Reviewer: `code-reviewer`, adversarial. Commits under review: `fbade10` (Task 7, STO-341 and
the STO-166 part) and `919c6d1` (Task 9, STO-344 and the CFG-053 relative-redirect clause).
Standard: spec 02 (STO-011, STO-164, STO-166 to STO-168, STO-271, STO-289, STO-341, STO-344,
STO-346), spec 12 (CFG-053, CFG-056), the decision log, the plan's Task 7 and Task 9 and its
"Error boundaries" table.

Probes were written under `tests/_review_r2/`, run on macOS with Python 3.13, and deleted.

## Summary

| ID | Class | Severity | Status | Title |
|---|---|---|---|---|
| R2-F1 | must-fix | major | confirmed | The corpus read open after a crash is not retried: its first open is `probe_version`, which raises a raw `sqlite3.OperationalError` |
| R2-F2 | should-fix | major | confirmed | Every query-log batch on the query path now waits about 5 s on a disk I/O error (STO-271: a log failure never slows a query) |
| R2-F3 | should-fix | minor | confirmed (reasoning) | A Windows drive-relative `--data-home C:dir` from a working directory on another drive stays relative |
| R2-F4 | note | minor | confirmed (reasoning) | The 5 s budget is per call, not per open: `open_for_write` can retry for about 10 s |
| R2-F5 | note | minor | confirmed (reading) | STO-164 lists the requeue paths a pending control applies on; the open-failure requeue is not among them |
| R2-F6 | note | minor | confirmed (reading) | `_data_home.py --hook` has no caller yet |

No blocker. Two findings need the coordinator's decision on ownership, because the code to
change is in `storage/migrate.py` and `storage/querylog.py` (Tasks 4 and 11).

---

## R2-F1: the corpus read open after a crash is not retried

| Field | Content |
|---|---|
| ID | R2-F1 |
| Class | must-fix |
| Severity | major |
| Status | confirmed (probe) |
| Requirement | STO-341 ("The first open of a database after a process holding it was killed retries an open that fails with a disk I/O or sharing error ... After that budget the error is `STO_DB_BUSY`"); STO-253 and choice 4 (read path); MST-100 (the error contract) |
| Where | `src/retrellysrag/storage/corpus.py:204` (`_migrate_before_read` calls `probe_version` first, catches only `RagError`); `src/retrellysrag/storage/migrate.py:179-198` (`_probe_through_wal`: bare `sqlite3.connect(..., mode=ro)` and pragmas, `translate` returns `None` for `SQLITE_IOERR`, so the raw error is raised); `src/retrellysrag/storage/corpus.py:394-398` (both read branches) |
| Scenario | A writer (server or worker) is killed mid-run on Windows. Its `corpus.db-wal` is not empty, which is the normal state after a kill mid-write. The next process answers a query: `SqliteCorpusStore.open(record, "read", cfg)` (with `migrate=True`, or `migrate=False` for `status`, the hook and `doctor`). The first open of the database is `probe_version`, which sees a non-empty `-wal` and opens a read-only connection through `_probe_through_wal`, outside `_open_with_retry`. The disk I/O error that M0 saw on Windows (`docs/research/benchmarks/m0-platform-measurements.md`, "First open after a killed process on Windows") is raised at once as a raw `sqlite3.OperationalError`, not retried and not `STO_DB_BUSY`. Only the write path (`open_for_write` calls the retried `inspect_database` first) is covered. |
| Evidence | Probe: a corpus held open by a write store with one committed write (`-wal` size > 0), `sqlite3.connect` patched to raise one `SQLITE_IOERR_FSTAT` and then succeed, the `_sleep`/`_monotonic` seams faked. `SqliteCorpusStore.open(record, "read", cfg, migrate=True)` and `migrate=False` both raised `OperationalError: disk I/O error after 1 connect(s), sleeps=[]`. The same pattern on `connect` or `inspect_database` alone is retried (the unit's own tests). The plan's claim that `inspect_database` "is the first open of a database on every write-open path" is true, but the read path's first open is `probe_version` (added by Task 4 in the same wave). Task 7's kill test opens in `"write"` mode only, so it cannot catch this, and it passes on POSIX either way. |
| Suggested fix | Run `_probe_through_wal`'s open and pragmas through `_open_with_retry` (export it, or a small public wrapper, from `storage/sqlite.py`), and translate a non-retryable error as the other opens do. Add a unit test of the read open with a non-empty `-wal`, and a `"read"` round in the kill test. `migrate.py` belongs to Tasks 4 and 11; the coordinator assigns it. |

## R2-F2: a query-log batch now waits about 5 s on a disk I/O error

| Field | Content |
|---|---|
| ID | R2-F2 |
| Class | should-fix |
| Severity | major |
| Status | confirmed (probe) |
| Requirement | STO-271 ("A log failure never fails or slows a query"); STO-346 (the query path never waits on the query-log open); STO-341 |
| Where | `src/retrellysrag/storage/sqlite.py:253-275` (`_open_with_retry`, applied to every `connect` and `inspect_database`); `src/retrellysrag/storage/querylog.py:53-66` (`_connection` reopens through `Migrator.open_for_write` on every batch while the thread has no connection); `src/retrellysrag/storage/migrate.py:447,460` (`inspect_database`, then `connect`) |
| Scenario | `queries.db` returns a disk I/O error that lasts (a damaged sector, a scanner, or the seconds after a crash on Windows). Each `write_batch` on the query path finds no connection, calls `open_for_write`, whose `inspect_database` retries for the full 5 s budget before `STO_DB_BUSY`, which the writer catches and drops. Every query's log batch, on every thread, adds about 5 s to the query. Before Task 7 the same batch was dropped at once. Task 7's report names the risk ("Every open now retries ... Task 11 may want to know") but nothing prevents it. |
| Evidence | Probe: an existing `queries.db`, `sqlite3.connect` patched to always raise `SQLITE_IOERR`, fake clock. The constructor slept 4.9 s and one `write_batch` slept 4.93 s (42 and 40 retries in the warning lines) before returning `False`. The assertion "a dropped batch sleeps under 0.5 s" failed. |
| Suggested fix | Give `connect` and `inspect_database` a budget parameter (default `REOPEN_BUDGET_S`) and have the query-path open of the query log use 0 (one attempt, a failure is a drop), keeping the full budget for `migrate_query_log_at_start`. Task 11 owns `querylog.py` and `migrate.py`'s no-wait open, so this fits there; Task 11's tests should assert a dropped batch returns quickly under a persistent I/O error. Query-path corpus reads (R2-F1) are a different matter: a query that cannot read its corpus fails anyway, and waiting up to 5 s for STO-341 is what the spec asks. |

## R2-F3: a Windows drive-relative `--data-home` stays relative

| Field | Content |
|---|---|
| ID | R2-F3 |
| Class | should-fix |
| Severity | minor |
| Status | confirmed (reasoning with `PureWindowsPath`/`ntpath`; Windows not run) |
| Requirement | STO-344 ("A relative `--data-home` argument is resolved against the working directory ... and the process keeps that absolute path for its life") |
| Where | `src/retrellysrag/config/process.py:285-289` |
| Scenario | On Windows, the working directory is `D:\work` and the user passes `--data-home C:dir` (a drive-relative path). `Path("C:dir").is_absolute()` is false, so the code joins it: `D:\work / "C:dir"` is `C:dir` (a different drive replaces the base), and `normpath` keeps `C:dir`. `settings.data_home` is still relative, so its meaning depends on the per-drive current directory of `C:`, which is what STO-344 forbids. The same input from a working directory on `C:` resolves correctly. |
| Evidence | `ntpath.normpath(str(PureWindowsPath("D:/work") / "C:dir"))` is `C:dir`, `is_absolute()` False; from `C:/work` it is `C:\work\dir`, True; `\rooted` from `D:/work` is `D:\rooted`, True (so the rooted-without-drive case of the plan is handled). No test covers a drive-relative argument. |
| Suggested fix | After the join, use `os.path.abspath` (which on Windows resolves `C:dir` against that drive's working directory) when the result is still not absolute, or refuse it with `UsageError`; add a Windows-branch case (`C:dir` from a directory on the same drive at least, and the check `is_absolute()` on the result). |

## R2-F4: the budget is per call, not per open

| Field | Content |
|---|---|
| ID | R2-F4 |
| Class | note |
| Severity | minor |
| Status | confirmed (reasoning) |
| Requirement | STO-341 ("for up to 5 s in total") |
| Where | `src/retrellysrag/storage/migrate.py:447` and `:460` (`open_for_write`: `inspect_database`, then `connect`, each with its own `_open_with_retry`); `sqlite.py:258` |
| Scenario | After a crash, `inspect_database` needs retries for 4.9 s and succeeds; then `connect`'s `journal_mode = WAL` meets the error again and retries for a fresh 5 s. One write open can retry for about 10 s, plus the time of each attempt (deviation 5 already says the wall time can pass 5 s by the length of the last attempt). The kill test's 8 s bound would then fail on Windows. |
| Evidence | Each call sets `started = _monotonic()` on entry; nothing carries the start across the two calls. |
| Suggested fix | Acceptable as is if the coordinator reads "in total" per call; otherwise pass a shared deadline from `open_for_write` to both calls. Record the reading in the plan or spec 02 open point 10 (c) so the CI figure is judged against the right bound. |

## R2-F5: STO-164's list of requeue paths

| Field | Content |
|---|---|
| ID | R2-F5 |
| Class | note |
| Severity | minor |
| Status | confirmed (reading) |
| Requirement | STO-164 ("Whenever a job returns to `queued` with `control` set, by recovery (STO-166), preemption (STO-165) or release ..."); STO-341; deviation 1 of Task 7 |
| Where | `src/retrellysrag/storage/jobs.py:636-721` |
| Scenario | The open-failure requeue applies a pending `cancel` or `pause` in the same transaction. That is the only coherent behaviour (otherwise a `queued` job would carry a control no other path leaves), and it matches recovery's order exactly (cancel even at the limit; the limit beats a pause). But STO-164 enumerates the paths and does not name STO-341's requeue, so the behaviour rests on the implementer's reading. |
| Evidence | Code and `test_open_failure_requeue_applies_pending_control__STO_341__STO_164` agree with `requeue_orphaned`'s rules line for line. |
| Suggested fix | At milestone close, add "or the open-failure requeue (STO-341)" to STO-164's list (a wording change through spec review, no decision needed). |

## R2-F6: `--hook` has no caller yet

| Field | Content |
|---|---|
| ID | R2-F6 |
| Class | note |
| Severity | minor |
| Status | confirmed (reading) |
| Requirement | CFG-056 (the hook's data-home order, M1), STO-344 (a relative plugin option seen by the hook) |
| Where | `plugin/bin/_data_home.py:84-125`; no hook script exists under `plugin/` |
| Scenario | The helper's `--hook` mode is tested, but no hook invokes it, so CFG-056's relative-option clause is met only by the helper. When the hook is built (PLG-140 to PLG-193, CFG-056, M1), it must call `_data_home.py --hook` (or reuse the same rule) and not the launcher mode, which reads `RETRELLYSRAG_HOME`. |
| Evidence | `grep -rn _data_home plugin` finds only the launcher, which calls it without `--hook`. |
| Suggested fix | Nothing now; carry a line into the hook task's plan so its test runs the real hook with a relative `CLAUDE_PLUGIN_OPTION_DATA_HOME`. |

---

## Checked and found sound

- **Retry classes (Task 7).** `is_reopen_retryable`: base code 10, or no code and the
  message; on Windows `SQLITE_CANTOPEN` and `winerror` 32 and 33 only; busy, corrupt,
  not-a-database, full, `winerror` 5, `FileNotFoundError` and POSIX `PermissionError` are not
  retried, each with a test. The Windows branch runs on every system through `_WINDOWS`, and
  the real-platform branch runs too; no skip.
- **The give-up error.** `STO_DB_BUSY`, catalogue `retryable` and hint (the hint in
  `storage/codes.py` already matches spec 02's table), `detail = {"reason": "open_failed"}`,
  `__cause__` set, message built from `sqlite_errorname` or `WinError <n>` only, so no path or
  text can reach it; one warning and one info line, kind and count only (STO-289). Tests
  assert the message and the log line hold no separator.
- **Half-open connections** are closed before the next attempt (spy test); the read-mode
  settings do touch the file (`PRAGMA synchronous` and `cache_size` read the header: a probe on
  a junk file raised `file is not a database` there), so the read `connect` retry is not empty.
- **`requeue_after_open_failure`.** One lease-carrying, fence-checked write; `LeaseLost` with
  no row changed (digest test); `crash_resumes + 1`; failure at the limit with `STO_DB_BUSY`,
  the message cut to 300, `finished_at` and the run report listing the dead letter; the
  dead-letter upsert matches `record_failure`'s STO-167 rules (resolved restarts at 1,
  dismissed stays dismissed and counts); dead letter only for `document`, `work_item`,
  `artifact`; `queued` clears the lease columns. Pending controls as recovery applies them.
- **`wait_for`** raises an `AssertionError` naming what it waited for; the kill test uses it
  with a 60 s timeout, kills the whole tree with `stop` in `finally`, uses a fresh corpus per
  round, and records the retry count.
- **Task 9 rules.** `~` and `~/` (and `~\` on Windows only) expand; `~user/...` does not;
  absoluteness by the running system; the argument is joined once and normalised lexically;
  a relative variable gives `CFG_ENV_INVALID` naming the variable only; a relative redirect
  gives `CFG_KEY_IGNORED` with `data.home`, `user`, `invalid_value` and the default with source
  `default`; an unparseable redirect still gives `None` (CFG-113); the notices reach callers
  through `Engine` (`engine/facade.py:151`). The rooted-without-drive Windows case (`\dir`)
  is relative in the source tests and resolves against the drive of the working directory
  for an argument.
- **The helper.** Standard library only; `--hook` reads `CLAUDE_PLUGIN_OPTION_DATA_HOME` and
  never `RETRELLYSRAG_HOME`; standard output carries only the absolute path; the notice lines
  go to standard error, which the launcher's `$(...)` does not capture; an unknown flag exits
  2. The agreement test asserts `is_absolute()` too, so it cannot pass with both sides wrong.
- **Test hygiene.** Absolute test paths come from `tmp_path`; TOML paths are literal strings;
  the CFG-903 test no longer uses `/a` and `/e`; no skip in either new file; the unit's tests
  pass on 3.13 locally (98 passed with `tests/config/test_process.py` and `tests/plugin`).

## Audit (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| R2-F1 | Confirmed (also R1-F1). Fix now by an implementer (fix batch FB-1), with a kill-then-read test; short re-review after |
| R2-F2 | Confirmed regression against STO-271. FB-1 adds a budget parameter to the open (default STO-341's 5 s). Task 11, which rebuilds the query-log open, sets it to 0 on the query path and keeps 5 s for `migrate_query_log_at_start`; Task 11's dispatch names it. No query path exists before P4 |
| R2-F3 | Confirmed by reading. Fix now in FB-1: a drive-relative Windows path is resolved against the drive's current directory (`os.path.abspath` semantics), in `config/process.py` and `plugin/bin/_data_home.py` alike |
| R2-F4 | Note. FB-1 lets one `open_for_write` share a single budget if that is simple; otherwise accepted, since 10 s is still bounded |
| R2-F5 | Agreed. STO-164's list of requeue paths names the open-failure requeue in the end-of-phase spec clarification |
| R2-F6 | No action; the hook arrives in P6 |

## Re-review of FB-1 (commit 45fbd32, `code-reviewer`, 2026-12-01)

Scope: R1-F1, R1-F2 (`docs/plans/reviews/m1-p1-r1-schema-interfaces.md`), R2-F1 to R2-F4,
and the four deviations of `docs/plans/reports/m1-p1-fb-1.md`. Not a re-review of the whole
unit. Probes ran in a scratch worktree at `528a22f` (FB-1's files unchanged since 45fbd32),
on macOS, SQLite 3.53.1, Python 3.13; the worktree and probes were removed. The three FB-1
test files pass on 3.13 and 3.12 (68 passed, slow included).

### Per finding

| Finding | Outcome |
|---|---|
| R1-F1 / R2-F1 | Resolved. The probe opens through `_open_with_retry` (`sqlite.py:432-473`); `_migrate_before_read` re-raises every probe `RagError` except `STO_NOT_OUR_DB` (`corpus.py:209-214`). Reverting the catch fails `test_read_path_never_swallows_a_probe_error` (both cases) and the `ordinary` give-up test; removing the retry fails the retry tests (red run in the report) |
| R1-F2 | Resolved as asked, but the fix adds the defect FB1-F1 below. Removing `readonly_shm=1` fails `test_report_only_read_after_a_crash_changes_no_file`, the restored WAL branch, and both retry tests. Removing both missing-`-shm` branches fails the crash test with a raw `unable to open database file` |
| R2-F2 | Resolved for FB-1's part (`budget_s` on `connect` and `inspect_database`; `test_open_budget_parameter`). The query-log side stays with Task 11 as audited |
| R2-F3 | Resolved. Removing the `abspath` step fails `test_drive_relative_argument_resolved`. Deviation 5 (the helper needs no change, both sides ignore `C:dir` from a source) is right |
| R2-F4 | Resolved for `open_for_write`: removing the budget from `_finish_open`'s `connect`, or not charging the budget, fails `test_one_write_open_spends_one_budget`. The read side is untested (FB1-F3) |

### FB1-F1: the probe's read-only `-shm` makes a concurrent open in the same process read-only for life

| Field | Content |
|---|---|
| ID | FB1-F1 |
| Class | must-fix (severity blocker: new wrong behaviour, writes fail) |
| Status | confirmed (probe through the project API; macOS). Windows unverified |
| Requirement | STO-253 and choice 4 (an ordinary read open must not break the corpus); STO-050 (one connection setup); MST-100 and STO-288 (error classes); R1-F2's fix |
| Where | `src/retrellysrag/storage/sqlite.py:446` (`?mode=ro&readonly_shm=1`); every ordinary read open reaches it through `corpus.py:210` when the `-wal` is not empty |
| Scenario | SQLite keeps one `-shm` node per file per process, and the first connection to open it fixes whether it is read-only. A server process has no connection open on corpus X; the `-wal` is not empty (another process is writing, or one was killed). Query thread A starts an ordinary read open, and its probe creates a read-only `-shm` node. While that connection is open (a few milliseconds, longer under STO-341 retries), the worker thread opens its write store on X, or another query thread opens a read connection. That connection joins the read-only node and keeps it after the probe closes. Every write on it then fails with `sqlite3.OperationalError: attempt to write a readonly database` (`SQLITE_READONLY`). `translate` does not map that, so the raw error leaves the write path. A reader opened in that window keeps the node alive, so a write connection opened later, while that reader is still open, fails the same way. Deviation 2 saw the mirror case (writer first, then the probe uses the writer's read-write mapping) but not this order |
| Evidence | Probe `tests/_review_fb1/test_probe_poisons_writer.py` (deleted): a child process writes to a new corpus with `wal_autocheckpoint = 0` and calls `os._exit`. Thread A runs `probe_version(db)` with the probe connection's `close` held until released. The main thread opens `SqliteCorpusStore.open(record, "write", cfg)`, releases A, then writes: `sqlite3.OperationalError: attempt to write a readonly database` at `sqlite.py:497`. The same probe with `readonly_shm=1` removed (pre-FB-1 behaviour) passes. Raw `sqlite3` scripts showed: (1) the writer still fails after the probe closes; (2) probe open, then reader B opens, the probe closes, then writer C opens while B is open: C's write fails; once all are closed, a new writer works. A probe connection closed before the other open does no harm |
| Suggested fix | Two options for the coordinator. (a) Drop `readonly_shm=1` and record that a report-only read after a crash may rewrite or create `-shm` (R1-F2's other route: a spec 02 section 14 wording change, deviation 8 kept). (b) Keep it, but use it only for the report-only read, and add a process-wide per-file guard: the probe holds it for its connection's life, and `connect` and `inspect_database` take it around their open. Either way, add a two-thread test like the probe above, and map `SQLITE_READONLY` on the write path to a catalogue code |

### FB1-F2: the kill test's 8 s bound assumes one budget, but an ordinary read spends two

| Field | Content |
|---|---|
| ID | FB1-F2 |
| Class | note |
| Status | confirmed (reasoning) |
| Requirement | STO-341; deviation 4 of the FB-1 report |
| Where | `tests/storage/test_reopen_after_crash.py:720` (`< 5.0 + 3.0`); `corpus.py:210` (the probe's own default budget), then `open_for_read`'s `OpenBudget` |
| Scenario | On the Windows CI leg, the `read` round's probe succeeds after about 4.9 s of retries. Then `inspect_database` meets the error again and retries within `open_for_read`'s fresh 5 s budget. The open takes more than 8 s, so the test fails even though the behaviour is the one deviation 4 accepts (two budgets on the ordinary read). That is unlikely, but this is the leg the test exists for |
| Evidence | The deviation states two budgets per ordinary read open; the bound in the test is one budget plus 3 s |
| Suggested fix | Pass one `OpenBudget` from `SqliteCorpusStore.open` through `_migrate_before_read` into `open_for_read`, or make the bound `2 * 5.0 + 3.0` for the `read` round and say why |

### FB1-F3: the read side of the shared budget and the header re-read have no test

| Field | Content |
|---|---|
| ID | FB1-F3 |
| Class | note |
| Status | confirmed (mutation) |
| Requirement | STO-341 (deviation 4: "`open_for_read` does the same"); spec 02 section 14 (the probe never reports a false "current") |
| Where | `migrate.py:340` and `:345` (the `budget_s=budget` arguments of `open_for_read`); `migrate.py:180` (the header re-read after the probe returns `None`) |
| Scenario | Someone drops `budget_s=budget` from `open_for_read`'s probe or `inspect_database`: the report-only read can then retry for 10 s or more, and no test notices. Dropping the re-read leaves a stale header in use after a checkpoint removed the `-wal` mid-probe. That gives a false "pending", which is harmless, but the behaviour the docstring claims is unpinned |
| Evidence | With each mutation applied alone in the scratch worktree, all FB-1 tests passed (14 of 14 selected). The two missing-`-shm` branches of `probe_through_wal` are each redundant on POSIX: removing either alone passes, removing both fails |
| Suggested fix | A report-only test like `test_one_write_open_spends_one_budget` (the probe succeeds after 4.5 s, then `connect` always fails, so the total stays at or under 5 s). Optionally, a test that deletes the `-wal` between the header read and the probe |

### Checked and found sound

- **Error classes on the read path.** Only `STO_NOT_OUR_DB` falls through. `STO_DB_BUSY`
  (`open_failed` or busy) and `STO_DB_CORRUPT` are raised with their own code, and the
  version-1 file is left untouched with no backup. A retryable error stays raw inside
  `open_once`, so `_open_with_retry` sees it (`_translated`). After the budget it is
  `STO_DB_BUSY` with its cause, and the message holds no path. A pre-existing gap, not from
  FB-1: an unreadable `-shm` on POSIX gives a raw `unable to open database file`, both
  before and after FB-1.
- **`readonly_shm=1` without a concurrent open in the same process.** Checked on macOS with
  a crashed writer and the WAL's version newer than the header. It read the WAL's version
  and left every file byte-identical with: a zero-length `-shm`, a `-shm` of random bytes,
  and directory names with spaces, `#`, `%23`, `?` and non-ASCII characters (`as_uri`
  escapes them). On Windows, `os_win.c` reads `readonly_shm` too, as far as I know; the CI
  leg settles it, and the tests have no skip.
- **`OpenBudget`.** It charges the time of each retried open, including on an exception
  (`finally`), and never goes below 0. A budget of 0 is exactly one attempt. The lock wait
  and the migration are not charged. The give-up message reports the time actually spent.
- **Deviations 1, 2, 3 and 5.** The header fallback can only report a lower version, a
  false "pending", never a false "current". Moving the writer to a child process matches
  real use for an older corpus: only older code can hold one open. The give-up message
  still names the error and `doctor`.
- **R1-F1's unverified UNC extra** stays open, as the report says. It is not part of FB-1.

### Audit of the re-review (coordinator, 2026-12-01)

| Finding | Outcome |
|---|---|
| FB1-F1 | Confirmed (probe). Option (a): drop `readonly_shm=1`; spec 02 section 14's report-only test is clarified so a report-only read may create or change `-shm` (a transient index SQLite rebuilds; no data in it), while the database file and `-wal` stay unchanged and nothing else is created. Option (b), a process-wide per-file guard on every open, adds a lock to every connect for a cosmetic guarantee. A spec clarification inside the kickoff's authority, no decision touched. Fix in fix batch FB-5 with a two-thread test (a writer opened while the probe is open, and after it, writes); a read-only SQLite error on a write maps to a catalogue code |
| FB1-F2 | Agreed. FB-5 sets the kill test's limit from the budgets an ordinary read can spend (two) |
| FB1-F3 | Agreed. FB-5 adds tests that fail without the read-side shared budget and without the header re-read |

## Re-review of FB-5 (commit f9cc49a, 2026-12-02)

Reviewer: `code-reviewer`. Scope: FB1-F1 to FB1-F3 and the deviations of
`docs/plans/reports/m1-p1-fb-5.md`. The audit's decisions (a report-only read may create or
change `-shm`; `SQLITE_READONLY` gets `STO_DB_READONLY` at the end of the phase) are taken as
settled. Red runs: scratch worktree at `3a56230` (f9cc49a's parent) with only the two test files
of f9cc49a copied in. Probes: scratch worktrees at `3a56230` and `b82827a`, under
`tests/_review_fb5/`. macOS, SQLite 3.53.1, Python 3.13. All worktrees and probes removed.

**Verdict: no must-fix. R2 can close.** One note for the end-of-phase spec clarification.

### Per finding

| Finding | Outcome |
|---|---|
| FB1-F1 | Resolved. `probe_through_wal` opens `?mode=ro` only (`sqlite.py:452`). On `3a56230` with the new tests copied in, `test_probe_never_makes_another_open_read_only__STO_253__STO_341` fails at `first.write(...)` (`test_reopen_after_crash.py:649`) with `sqlite3.OperationalError: attempt to write a readonly database` from `BEGIN IMMEDIATE`, which is the reviewer's original failure, so the test reproduces FB1-F1. It passes on f9cc49a. The test's fake applies only to the first `uri=True` `mode=ro` open, and the probe is held in `close`, after its reads, so its `-shm` mapping is open while the writer and the reader open |
| FB1-F2 | Resolved. The limit is `budgets * REOPEN_BUDGET_S + 5.0`, two budgets for the ordinary read, as audited |
| FB1-F3 | Resolved. `open_for_read` passes one `OpenBudget` to the probe, `inspect_database` and `connect` (`migrate.py:341-349`). The report's mutation table (each budget argument dropped alone, and the header re-read replaced by `pass`) is consistent with the tests as written. The header re-read test removes the `-wal` before the real probe runs, so it pins the "before the open" branch |

### FB5-N1: a clean close between `present()` and the probe's open makes the probe create an empty `-wal`

| Field | Content |
|---|---|
| ID | FB5-N1 |
| Class | note (severity minor; existed before FB-5; spec wording) |
| Status | confirmed (probe) |
| Requirement | Spec 02 section 14 report-only read, as clarified at the FB1-F1 audit ("the database file and `-wal` stay unchanged and nothing else is created") |
| Where | `src/retrellysrag/storage/sqlite.py:455-470` (`present()`, then `sqlite3.connect(uri)`); the comment at `:467-468` and the docstring at `:446-448` |
| Scenario | A report-only read sees a non-empty `-wal`, and `present()` is true. Before its connection opens, the last writer closes cleanly, which checkpoints and deletes `-wal` and `-shm`. A `mode=ro` connection in a writable directory then creates both files: an empty `-wal` and a `-shm`. It reads the header's values, which are correct, and leaves both files behind. The `SQLITE_CANTOPEN and not present()` branch is not reached in this race. The docstring says the probe returns `None` when the files go away "during the open", and the comment says the caller then reads the header, but neither happens here |
| Evidence | Probe `test_probe_race_with_clean_close`: the patched `sqlite3.connect` closes the in-process writer just before the probe's open. On `b82827a` it returned `(app_id, 2)` and left `corpus.db-wal` (0 bytes) and `corpus.db-shm`. On `3a56230` (`readonly_shm=1`) it also left a 0-byte `-wal`, but no `-shm`, so this predates FB-5. A plain script confirmed it: `mode=ro` on a cleanly closed WAL database creates `-wal` (0 bytes) and `-shm` and keeps them after `close`. The values reported are always right, and an empty `-wal` holds no data. The next writer uses both files and removes them on its last close |
| Suggested fix | No code change needed. Have the end-of-phase clarification of section 14 say that a report-only read that races a clean close may leave an empty `-wal` and a `-shm`, and correct the docstring and comment to match (the `CANTOPEN` branch covers a directory where the files cannot be created) |

### Checked and found sound

- **Header fallback for a `-wal` with no `-shm` (deviation 2).** It can report only an older
  version (a false "pending"), never a false "current". On the report-only path, that is a
  `MigrationPending` for a copy that lost its `-shm`. On the ordinary path,
  `_migrate_before_read` goes to `open_for_write(wait=False)`, which re-reads the real version
  under the lock: either nothing to migrate, or `STO_DB_BUSY` `migrating` (retryable). With a
  read-only directory, the read itself could not open such a file either. This was accepted at
  FB-1 and is not made worse.
- **No checkpoint by the probe (deviation 3).** A `mode=ro` connection's `sqlite3WalClose`
  cannot checkpoint (the WAL is read-only), so it neither changes nor deletes the `-wal`. The
  crash test asserts this, and so does the probe above (the `-wal` was byte-identical where it
  existed).
- **Budgets.** The report-only read spends one budget over the probe, `inspect_database` and
  `connect`. The ordinary read spends the probe's own budget plus `open_for_read`'s, as
  audited. `test_report_only_probe_shares_the_read_budget` checks that the one success is the
  `mode=ro` probe, so it cannot pass with a second probe on a fresh budget.
- **Windows, `mode=ro` next to a writer (by reading, unverified on the CI leg).** Without
  `readonly_shm`, `winOpenSharedMemory` opens the `-shm` read-write and falls back to
  read-only only when that open fails, in which case a writer in the same directory could not
  write either. SQLite opens its files with `FILE_SHARE_READ | FILE_SHARE_WRITE`, and the
  `-wal` handle belongs to each connection, so the probe's read-only `-wal` handle does not
  affect a writer's. The new tests have no platform skip, so the Windows leg checks it.
- **Test hygiene.** The child writer runs with `timeout=60`. The held probe is released in a
  `finally`, and the thread is joined with a timeout. Every store and the reader are closed.
  The 24 fix-batch tests of FB-5 and FB-6 pass on `b82827a` (3.13).

### Audit of the re-review (coordinator)

| Finding | Outcome |
|---|---|
| FB5-N1 | Accepted (predates FB-5; the reported version stays correct). End-of-P1 spec clarification allows the empty `-wal`/`-shm` left by this race; the docstring and comment are corrected then. R2 closed (coordinator, 2026-12-02) |
