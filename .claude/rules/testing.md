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
- Every guard or branch the code adds for a named race or failure has a test that
  fails when that guard alone is removed. A red run that fails only with `TypeError`
  or `AttributeError` on a new signature shows the API is new, not that the
  behaviour was missing; show the behaviour red too.

## Three systems

CI runs Windows, macOS and Linux on Python 3.12 and 3.13; a local run on one Mac is
not evidence for the others.

| Trap | What to do |
|---|---|
| The venv `python.exe` on Windows is a launcher that starts the real interpreter as a child | Suspend, resume and kill the whole process tree (`tests/support/procs.py`) |
| `filelock` on Windows opens files with `NtCreateFile`, not `open` | Spy totals that count `open` calls are POSIX-only |
| The first SQLite open after a killed process can fail with `disk I/O error` on Windows | Retry the open for a few seconds in tests; production retry is STO-341 |
| The C runtime's `isatty` is true for `NUL` on Windows | Use the console check (`GetConsoleMode`), as `cli/terminal.py` does |
| A Windows path in TOML text breaks on backslashes | Write test TOML paths as literal strings (single quotes) |
| An absolute XDG path is a POSIX notion | Check it with `PurePosixPath` |
| A process has one console on Windows; signals differ (`SIGBREAK`) | Branch by platform inside the test; never skip under `tests/cli`, `tests/api/conformance` or `tests/support` (RDM-102 fails on a skip there) |
| Python 3.12 and 3.13 differ in small ways (`communicate()` after closing stdin) | Run both before calling a task done: `uv run pytest` and `uv run --isolated --python 3.12 pytest` |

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
  mutant. Assume which of two contenders wins only when the protocol orders them, and
  never read a token or other protocol state before the step that makes it valid.
- A failure seen only in CI is reproduced before it is called fixed: under load
  (CPU-bound processes beside the test) or with a delay injected at the suspected
  step. If it cannot be reproduced, the test gains diagnostics (the holder's stacks,
  the events it saw) and the kickoff keeps the item open until CI passes.

## Guard scans are heuristics

The AST and text scans (MST-020 process launches, CFG-050 environment reads,
SEC-305 fetched code, STO-004, the trace check) see only the forms they list.
Dynamic imports and `getattr` calls pass them. Code that adds a launcher or an
environment read updates the scan's list on purpose, with a planted-file test for
the new form.

## Shared working tree

- Other agents may be editing files in the same tree. Never `git stash`,
  `git checkout -- <path>`, `git reset` or `git clean`.
- A spec edit that is still in review can break mapping tests (RDM-203, CFG-060)
  for everyone; spec edits are committed before units that depend on them start.
- Never pipe a test or lint run into `tail` without printing its exit status.
