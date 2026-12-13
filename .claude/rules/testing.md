# Tests: what the milestones taught

Read with `python.md`, and with every `docs/plans/m*-lessons.md`. Every point below
cost a fix round in M0 or M1; the lessons files hold that history and what later
milestones add.

## Test first, and prove it

- Show the red run before the code. A test written after the code passed with the
  requirement broken more than once in M0 (a map check true for any text, a trace
  check that counted skipped tests, a CI check that passed with its gates off).
- A test of existing code must fail on the code before the change. Check it in a
  scratch worktree (`git worktree add --detach <dir> HEAD`), never with `git stash`.
- Assert the behaviour the spec states, not the shape of the implementation.
- A test that is merged, sped up or rewritten keeps its power: the report records, for
  each changed test, the planted fault (a one-line change to `src/`) it fails on, run in
  a scratch worktree. A test that would pass with its requirement broken does not count
  (D-112). Before merging or deleting a test, list each clause it asserts; each clause
  keeps a test and a planted fault, and the old test, taken from git, is run against
  that fault.
- Every guard or branch the code adds for a named race or failure has a test that
  fails when that guard alone is removed. A red run that fails only with `TypeError`
  or `AttributeError` on a new signature shows the API is new, not that the
  behaviour was missing; show the behaviour red too.

## Three systems

CI runs Windows, macOS and Linux on Python 3.12 and 3.13 on every push that changes
code (D-112); a local run on one Mac is not evidence for the others.

| Trap | What to do |
|---|---|
| The venv `python.exe` on Windows is a launcher that starts the real interpreter as a child | Suspend, resume and kill the whole process tree (`tests/support/procs.py`) |
| `filelock` on Windows opens files with `NtCreateFile`, not `open` | Spy totals that count `open` calls are POSIX-only |
| The first SQLite open after a killed process can fail with `disk I/O error` on Windows | Retry the open for a few seconds in tests; production retry is STO-341 |
| The C runtime's `isatty` is true for `NUL` on Windows | Use the console check (`GetConsoleMode`), as `cli/terminal.py` does |
| A Windows path in TOML text breaks on backslashes | Write test TOML paths as literal strings (single quotes) |
| An absolute XDG path is a POSIX notion | Check it with `PurePosixPath` |
| A process has one console on Windows; signals differ (`SIGBREAK`) | Branch by platform inside the test; never skip under `tests/cli`, `tests/api/conformance` or `tests/support` (RDM-102 fails on a skip there) |
| `psutil` infers a Windows process's status from thread wait reasons, so `stopped` is unreliable | Check `psutil` status on POSIX only; prove a suspend by its behaviour (no progress, a held lock stays held) on every system |
| A file still mapped into memory cannot be deleted on Windows (WinError 32) | Close every map (the vector cache) before deleting its file |
| Windows timers tick at about 15.6 ms | A lower bound in seconds allows one tick |
| Python 3.12 and 3.13 differ in small ways (`communicate()` after closing stdin) | CI runs both; an implementer runs 3.13 before hand-back, and the coordinator runs 3.12 and the serial pass at each review unit and check-in (D-112) |

## Speed and parallel safety

`uv run pytest` runs on parallel workers and leaves out `serial` tests; `--serial` runs
them in one process (RDM-223). Every test is in one capability suite (RDM-222), and a task
works on its own suites (`--suite <name>`), not the whole tree.

- **Timings.** Lease and worker timings come from `tests/support/timing.py`
  (`HEARTBEAT_S`, `LAPSE_S`, `ELECTION_POLL_S`, `IDLE_EXIT_S`); a literal number for one of
  those keys fails `tests/tools/test_timing_scan.py`. A test that needs another value names
  it in that file, with the reason (RDM-224).
- **Negative checks count ticks.** Prove "nothing happened" by counting worker passes,
  polls or heartbeats, not by a fixed sleep.
- **Markers.** A storage test that starts a process, a lease heartbeat or the worker loop
  is marked `process`; one that opens a console, asserts a wall-clock bound under 1 s or
  runs the whole tree is marked `serial`; one that may take over 2 s in its call phase is
  marked `slow`. An unmarked test over 2 s fails `tools/test_budget.py` (RDM-224). A test
  that starts a child pytest, server or worker process is marked `slow` whatever its local
  time: hosted runners ran such tests at up to twice the local time. Treat an unmarked
  test over 1 s locally as over budget, and time a whole-tree scan after adding a pattern
  to it.
- **No process-wide state.** Parallel workers share nothing but the disk: no fixed port,
  no fixed file name outside `tmp_path`, no environment change that outlives the test, no
  working-directory change that outlives the test (`monkeypatch.chdir`, restored at teardown, is allowed: a worker runs one test at a time; CH-076). Module-level state (a clock, a cache, a counter such as the
  `uuid7` last timestamp) changes only through `monkeypatch`, and the test that changes it
  asserts it is restored.
- **Lease kit.** Lease tests use `tests/support/lease_kit.py` and the stop helpers of
  `tests/support/procs.py`, not hand-rolled loops. A child holding a lease is suspended
  only outside a database write (`suspend_outside_writes` in `tests/support/procs.py`); a
  child stopped inside its heartbeat write holds the registry's write lock.
- **Template database.** Storage tests copy the migrated template database from
  `tests/support/db_fixtures.py` instead of migrating a new one each time.

## Timing and processes

- Tests that race processes or threads use generous margins and condition waits
  (`wait_for`), never a bare `sleep` as the assertion. Hosted runners have 2 or 3
  cores. Mark slow tests `slow`.
- Every test that starts a process stops it in a `finally` or fixture, tree and all.
- Give pytest runs that could hang a time limit; a hung run hides its failure.
- Measure a bound from the event the spec names (the slot is free, the fence is
  raised), not from a step whose length the platform controls (process exit, a lock
  release on Windows). A bound widened to cure a flake must still fail on a mutant
  that breaks the spec's bound, for example twice the stated interval; record that
  mutant. Assume which of two contenders wins, or which of the outcomes the spec allows
  occurs, only when the protocol orders them; otherwise accept each allowed outcome and
  assert the rule. A count of log records reads only the logger the spec names. Never
  read a token or other protocol state before the step that makes it valid.
- An upper bound over an interval that holds a worker pass, a heartbeat or a database
  write is counted in passes, not seconds: assert that no whole pass starts after the
  deadline and ends before the event (spy on `_Runner._step`, or `worker_entry
  --pass-log` for a child). Hosted Windows runners showed 1.5 s writes and 3.4 s gaps.
  A lower bound in seconds allows one Windows timer tick.
- A failure seen only in CI is reproduced before it is called fixed: under load
  (CPU-bound processes beside the test) or with a delay injected in `src/` at the
  suspected step, in a scratch worktree. The fixed test fails under the injection before
  the fix and passes after, and the spec's mutant still fails. Then search the tree for
  the same form and convert each sibling or keep it with a reason. If it cannot be
  reproduced, the test gains diagnostics (the holder's stacks, the events it saw) and the
  kickoff keeps the item open until CI passes.

## Guard scans are heuristics

The AST and text scans (MST-020 process launches, CFG-050 environment reads,
SEC-305 fetched code, STO-004, the trace check, the timing scan of RDM-224, the
publishable-tree scan of RDM-226) see only the forms they list. Dynamic imports and
`getattr` calls pass them. Code that adds a launcher or an environment read updates the
scan's list on purpose, with a planted-file test for the new form. A scan walks paths
relative to the repository root, lists its known limits in its docstring with a test for
each, and plants each new form it learns.

## Shared working tree

- Other agents may be editing files in the same tree. Never `git stash`,
  `git checkout -- <path>`, `git reset` or `git clean`.
- A spec edit that is still in review can break mapping tests (RDM-203, CFG-060)
  for everyone; spec edits are committed before units that depend on them start. A
  spec edit runs the `docs`, `config` and `pipeline` suites first, since tests there
  parse spec tables.
- Never pipe a test or lint run into `tail` without printing its exit status.
