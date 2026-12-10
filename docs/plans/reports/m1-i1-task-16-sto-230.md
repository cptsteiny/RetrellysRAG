# M1 I1 Task 16 follow-up: STO-230 readers test without a wall-clock bound (Q-5, Q-29)

Task: finish the rewrite of `tests/storage/test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230`
after hosted run 48497913529 failed it on macOS Python 3.13 (`a reader waited 291.55 ms` against
the test's own 100 ms bound; STO-230 states no time), and list every `serial` test and every
remaining wall-clock bound under about 1 s (Q-29, RDM-223). Open-question rows Q-5 and Q-29 of
`docs/plans/reviews/m1-i1-open-questions.md`.

`src/` is unchanged. The only code change is in `tests/storage/test_multiprocess.py`.

## Items handed over

| Item | How it was met | Test that shows it |
|---|---|---|
| Review the uncommitted rewrite against STO-230 and the testing rules | Done. The rewrite did not catch a rollback journal (`journal_mode = DELETE`): it passed on that mutant, because a reader may share a SQLite RESERVED lock. A phase was added (below) | the mutant table |
| Decide the markers | `serial` removed; `process`, `slow`, `timeout(150)` kept (below) | full parallel run, three repeats under `-n 4` |
| (a) a mutant that makes readers wait on the writer fails the new test | Done, two mutants | the mutant table |
| (b) the old test against the same faults, and its clauses mapped to the new test | Done: the old test passed both mutants | the mutant table and the clause table |
| Q-29: list every `serial` test and every wall-clock bound under about 1 s | Done: none other needed changing | the Q-29 table |
| Suites with exit codes | Done | Runs |

## What the test checks now

STO-230: "Any number of processes may read a corpus at once, including while a writer commits. A
reader sees the last committed snapshot, is not blocked by the lease holder ... and never waits
for a worker to be idle."

1. A lease-kit child acquires the lease, claims a job and stops inside one unit's corpus write
   transaction (`unit_hold u1`); `write_locked(corpus.db)` is true.
2. Three `mp_child read_corpus` processes make 100 read transactions each. The test waits (60 s
   `[CAL]`) for all three to end, then asserts `errors == [0, 0, 0]`, `reads == [100] * 3` and
   that the write lock is still held: every read ran while the holder held its write
   transaction. `max_ms` is printed for diagnosis only.
3. Added in this round: the test process opens the corpus in read mode and starts a read
   transaction; the held unit's row is absent. Inside that transaction it lets the holder
   commit (`go`): the holder answers `{"result": "ok"}` (the commit completed while a reader held
   its snapshot), the write lock is free, and the open transaction still does not see the row
   (it keeps its snapshot). A new read transaction sees the row.

Phase 3 is what catches a rollback journal: there the commit needs an EXCLUSIVE lock, waits for
the reader's SHARED lock and ends in `STO_DB_BUSY`. Every check is an event (finished, still
locked, committed); no time is asserted.

### Markers

`serial` is removed. `.claude/rules/testing.md` "Markers" gives `serial` to a test that opens a
console, asserts a wall-clock bound under 1 s or runs the whole tree; this test does none of
them. It keeps `process` (it starts a lease holder with a heartbeat and reader processes), `slow`
(it starts child processes) and `timeout(150)`. Its only wait, 60 s for the readers, is far above
the 0.3 s worst read seen on the hosted runner. It passed in the full parallel run and three
times in a row under `-n 4` beside `tests/storage/test_lease.py` (25 passed each, 27.6 s to 30.5 s).

## Planted faults (scratch worktree from HEAD, test file copied in)

Commands, in the worktree: new test
`timeout 300 uv run pytest -n 0 tests/storage/test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230`;
old test (from `git show HEAD:tests/storage/test_multiprocess.py`) the same with `--serial`.

| Fault (one line in `src/retrellysrag/storage/sqlite.py`) | New test | Old test |
|---|---|---|
| `_apply_settings`: `journal_mode = WAL` becomes `journal_mode = DELETE` (a rollback journal: readers and the writer wait on each other) | **fails**: the holder's `COMMIT` ends in `STO_DB_BUSY: The database is busy: another process holds the write lock.` and the child exits (`child ended without a line (exit 1)`). The rewrite before this round's phase 3 **passed** this mutant (1 passed, longest reads 0.31 ms to 0.43 ms) | **passes** (1 passed, 10.6 s) |
| `read_txn`: after `BEGIN DEFERRED`, each read first takes and rolls back the write lock on a second connection with a 0.2 s busy timeout (a reader that waits for the writer) | **fails**: `assert [100, 100, 100] == [0, 0, 0]` (every read errored; longest reads 237 ms) | **passes** (1 passed, 3.1 s): the worker's units sleep outside their transactions, so a reader usually finds the write lock free |
| `read_txn`: `BEGIN DEFERRED` becomes `BEGIN IMMEDIATE` (first try at mutant (a)) | fails, but in the fixture (`attempt to write a readonly database` while building the environment), so it is no evidence; replaced by the row above | fails the same way |

Before the planted faults, the new test passed on the unmutated tree in the main checkout
(`timeout 300 uv run pytest -n 0 tests/storage/test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230 -s`:
1 passed, longest reads 0.34 ms to 0.40 ms). The scratch worktree was removed with
`git worktree remove --force`.

### The old test's clauses

| Old clause | Kept by |
|---|---|
| `errors == 0` for each reader | `[r["errors"] for r in results] == [0, 0, 0]` |
| `reads == 100` for each reader | `[r["reads"] for r in results] == [READS] * 3` |
| `max_ms <= 100` (no read waited) | Replaced by events: the readers end while `write_locked(corpus.db)` stays true (a waiting reader errors on its busy timeout or does not finish), and the holder's commit completes while a reader holds a snapshot. STO-230 states no time; `max_ms` is printed only |
| job still `running` (the holder was writing while they read) | `write_locked(corpus.db)` true before and after the readers, which is stronger: the old test showed a running job whose units mostly slept outside their transactions |

The old test passed both mutants that make readers or the writer wait; the new test fails both.

## Q-29: `serial` tests and wall-clock bounds under about 1 s

Search: `rg -n "max_ms|elapsed|monotonic\(\)|perf_counter|mark\.serial|< 1\b|<= ?0\.[0-9]|< ?0\.[0-9]" tests/`
outside `tests/docs/`, then each hit read.

### The `serial` tests (`uv run pytest --serial --collect-only`: 6, plus one `completion` test)

| Test | Why `serial` | Outcome |
|---|---|---|
| `tests/cli/test_approval.py::test_gated_at_pseudo_terminal_answer_y_runs__PLG_905` | console (pseudo-terminal) | kept |
| `tests/cli/test_approval.py::test_gated_at_pseudo_terminal_answer_n_declines__PLG_905` | console | kept |
| `tests/cli/test_approval.py::test_no_device_and_screen_on_another_terminal_does_not_ask__SEC_194__PLG_313` | console | kept |
| `tests/cli/test_approval.py::test_dry_run_asks_nothing_at_a_pseudo_terminal__PLG_313__API_097` | console | kept |
| `tests/config/test_resolver.py::test_warm_resolution_one_stat__CFG_353` | mean warm resolution under 5 ms | kept: CFG-353 states the bound ("A warm resolution of one key takes under 5 ms `[CAL]`"), and it is a mean over many calls |
| `tests/tools/test_test_suites.py::test_every_test_is_in_exactly_one_suite__RDM_222` | runs over the whole tree | kept |
| `tests/test_completion.py::test_trace_check_m0_empty__RDM_100` (also `completion`) | whole tree | kept |
| `tests/storage/test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230` | had a 100 ms bound | **changed**: bound removed, `serial` removed (above) |

### Wall-clock bounds near or under 1 s

| Place | Bound | Outcome and reason |
|---|---|---|
| `tests/config/test_resolver.py:254` | mean under 5 ms | kept: stated by CFG-353 |
| `tests/platform/test_locks.py:161` | `0.15 <=` elapsed of `acquire(0.2)` | kept: a lower bound; a slow runner only lengthens it, and it allows 50 ms (over three Windows ticks) below the 0.2 s timeout. Its upper bound is `HANG_S` 30 s |
| `tests/storage/test_querylog.py:112` | `0.4 <= elapsed < 5.0` | kept: lower bound for two 250 ms busy waits; upper bound 5 s |
| `tests/storage/test_sqlite.py:281` | no-wait write under `0.04 + 1.0` s | kept: at about 1 s, not under; over three times the worst hosted delay seen (Q-5's 0.29 s) for one failed `BEGIN IMMEDIATE` at busy timeout 0. Flagged for the coordinator; not changed |
| `tests/platform/test_durable.py:205,224`, `tests/storage/test_sqlite.py:273`, `tests/storage/test_rebuild.py:1171`, `tests/storage/test_migrate.py:549`, `tests/storage/test_reopen_after_crash.py:184,216` | backoff values between 0.05 and 0.25 s | not wall clock: the recorded arguments of a patched sleep |
| `tests/storage/test_usage.py:329`, `tests/storage/test_vecfile.py:1054` | `0.10 *` a size | not time: byte ratios |
| every other `monotonic`/`perf_counter` hit | 2 s or more (`NO_WAIT_S` 2.0, `< 2.0`, `< 4.0`, `< 5`, `< 10`, `< 15`, lapse and heartbeat multiples) or a pass-counted spy | over 1 s; out of Q-29's scope |

Count of bounds changed: one (STO-230). Q-29's threshold for a rule edit (more than two) is not
reached. No planted fault was needed for item 2, since nothing else changed.

## Files changed

| File | Change |
|---|---|
| `tests/storage/test_multiprocess.py` | STO-230 test rewritten (the earlier agent's rewrite plus the snapshot-and-commit phase and the docstring for it); `serial` removed |
| `docs/plans/reports/m1-i1-task-16-sto-230.md` | this report |

## Requirement IDs covered by passing tests

STO-230 (`test_readers_not_blocked_by_holder__STO_230`); RDM-223 (the Q-29 list above; the
serial pass green).

## Runs (Python 3.13, macOS)

| Command | Result |
|---|---|
| `uv run ruff check tests/storage/test_multiprocess.py` | All checks passed, exit 0 |
| `uv run ruff format --check tests/storage/test_multiprocess.py` | already formatted, exit 0 |
| `timeout 600 uv run pytest --suite storage-process` | 184 passed in 59.1 s, exit 0 |
| `timeout 600 uv run pytest --serial` | 6 passed, 2141 deselected, exit 0 |
| `timeout 900 uv run pytest` | 2138 passed in 88.6 s, exit 0 |
| `timeout 300 uv run pytest -n 4 tests/storage/test_multiprocess.py tests/storage/test_lease.py` (three times) | 25 passed each time, exit 0 |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed, exit 0 |

Python 3.12 was not run (the coordinator runs it at the check-in).

## Deviations and assumptions

- The dispatch named `journal_mode = DELETE` as a mutant the new test must fail. The rewrite as
  handed over passed it, so a phase was added rather than only recording evidence. The phase
  reads STO-230's "including while a writer commits" and "sees the last committed snapshot".
- The reader mutant used is a two-statement line (wait for the write lock on a second
  connection), because the simpler `BEGIN IMMEDIATE` mutant fails before the test body.
- Assumption: SQLite's WAL commit is never blocked by an open read transaction (passive
  autocheckpoint does not wait for readers). The unmutated run confirms it on macOS; on Windows
  and Linux it rests on SQLite's documented WAL behaviour until CI runs it.

## Open items

- Q-5's exit test still needs a hosted run green on this commit (the coordinator starts it).
- `tests/storage/test_sqlite.py:281` (about 1 s no-wait bound) flagged above, not changed.
