# M0 Task 25: Approval at a terminal

Status: tests pass on macOS (uv-managed Python 3.13). Not committed. The Windows pseudo-terminal
path is written but was not run (no Windows machine here).

## Files

Created: `src/retrellysrag/cli/terminal.py`, `tests/cli/test_approval.py`, this report.
Changed: `src/retrellysrag/cli/main.py` (builds `TerminalConfirmer(stdin, stdout)` when no
`confirmer` is passed).

## Requirements covered by passing tests

PLG-313 (confirmer yes/no, `y`/`yes` any case only, empty answer declines, no `--yes`/`-y`/
`--force-approve`, dry run asks nothing and records nothing), PLG-905 part A (no terminal: exit 3,
`OPS_APPROVAL_NEEDS_TERMINAL`, `ap_` id, "run `retrellys approve <id>` in a terminal", one
`pending_approvals` row `t_gate`/`cli`/`pending`, no `.done`; pseudo-terminal `y` runs and exits 0;
`n` exits 3 with `OPS_CONSENT_DECLINED` and writes nothing), SEC-197 (no environment variable
answers yes), API-095 (screen first line).

## Commands

- `uv run pytest -q tests/cli/test_approval.py`: 20 passed, exit 0. Without the `main.py` wiring
  the three pseudo-terminal tests fail (child ends with `OPS_APPROVAL_NEEDS_TERMINAL`), so the
  tests check the wiring.
- `uv run pytest -q tests/cli tests/api`: 146 passed, exit 0.
- `uv run ruff check src/retrellysrag/cli tests/cli/test_approval.py`: exit 0.
  `uv run ruff format --check` on the same: exit 0.
- `uv run pytest -q` (whole suite, 135 s): first run 1 failed, 803 passed
  (`tests/storage/test_slots.py::test_cpu_heavy_limit_across_corpora__STO_163`, a timing-sensitive
  multi-process test, run while Task 19's tests loaded the machine); second run 804 passed,
  2 deselected, exit 0.

## Decisions inside the task

- `engine/approval.py` already has `approval_screen(tool, params) -> (screen, summary)` (Task 22).
  `cli/terminal.py::approval_screen(tool, params, corpus=None) -> str` (the plan's signature) wraps
  it and adds ` on <corpus>` only when the call named none. The engine does not call this wrapper.
- `confirm` prints the screen to the process's `stdout` (already proven a terminal, and encoding
  safe on Windows), then writes `Approve? [y/N] ` to and reads the answer from the terminal device
  (`/dev/tty`; `CONIN$`/`CONOUT$` on Windows). If the device cannot be opened it falls back to
  the given streams, which `available()` checked. End of input, an error and anything but
  `y`/`yes` decline.
- Pseudo-terminal helper `PtyChild` is inside `tests/cli/test_approval.py`: reads run in a thread
  feeding a queue, every wait has a 60 s deadline and kills the child on timeout.

## Not verified: Windows

`winpty.PtyProcess.spawn([sys.executable, "-m", "tests.support.cli_entry", ...])` is used with
`sys.executable`. If the venv `python.exe` launcher leaves the child without the console, `CONIN$`
fails to open and the confirmer falls back to the streams, so the prompt would still appear; this
needs a run on Windows CI. RDM-102 is unconfirmed there until it runs.
