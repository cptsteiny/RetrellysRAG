# M0 Task 24: CLI skeleton, output and exit codes

Status: tests pass on macOS (uv-managed Python 3.13). Not committed.

## Files

Created: `src/retrellysrag/cli/commands.py`, `parser.py`, `output.py`, `main.py`,
`tests/support/cli_entry.py` (script plus `run_main` in-process and `run_cli` subprocess helpers),
`tests/cli/__init__.py`, `test_parser.py`, `test_output.py`, `test_parity.py`, `test_placement.py`.
Changed: `tests/support/fixture_tools.py` (`FIXTURE_COMMANDS` is now a tuple of `CommandSpec`),
`tests/api/test_toolspec.py` (its one use of `FIXTURE_COMMANDS`), `tests/plugin/test_launcher.py`
(xfail mark of the end-to-end test removed).

## Requirements covered by passing tests

PLG-200, PLG-201, PLG-202, PLG-203, PLG-204 (usage errors; engine checks values and groups; Review
Focus 3: non-UTF-8, empty, blank, invalid JSON, missing file, bad stdin), PLG-300, PLG-310,
PLG-311, PLG-325, PLG-902, PLG-906 part A, PLG-912, CFG-055, STO-235 (call site of
`raise_open_file_limit` in `entry()`).

## Commands

- `uv run pytest -q tests/cli tests/plugin tests/config`: 218 passed, 1 deselected, 1 xfailed
  (CFG-919, Task 19's), exit 0.
- `uv run pytest -m "slow and network" tests/plugin -q --runxfail`: 1 passed (uv cache was warm: the
  environment is 30 MB, built in under a second). Run again after removing the mark: passed.
  `plugin/runtime/wheels` (git-ignored) was deleted afterwards.
- `uv run pytest -q`: 766 passed, 2 deselected, 2 xfailed, exit 0.
- `uv run ruff check`: exit 0 (whole repo). `uv run ruff format --check`: exit 0.

## Decisions inside the task

- Global flags are on the root parser (real defaults) and on every leaf (`SUPPRESS`), so they work
  before and after the command words. Parameter attributes are `p_<name>` and `pf_<name>`.
- `--help` first line: `Tool \`<tool>\`` for commands whose first word is `test`, else
  `Tool \`<tool>\` (spec 10 section 12)`; the root and group parsers have their own title line.
- A number flag that does not parse is passed on as text; the engine answers
  `API_INVALID_PARAMETER` (PLG-204). A positional the tool does not always require is optional.
- A usage error carries `detail.usage` (the parser's usage line), never argparse's message, which
  can hold what the person typed. With `--json` (read from the raw arguments) a usage error also
  puts the error object on standard output.
- A JSON file is read as UTF-8 with an optional byte-order mark.
- Exit 3 also covers `OPS_APPROVAL_EXPIRED`, `OPS_APPROVAL_PENDING`, `COR_CONSENT_REQUIRED`.
- `main` copies `os.environ` with `dict(...)` only, to satisfy the CFG-050 scan.

## Not done, by design

- `--override-access` is accepted and ignored (COR-304 and its audit event are M1).
- `confirmer` defaults to `None`: Task 25 builds the `TerminalConfirmer` in `main`.
- No `--wait`, `--follow`, `--set`/`--unset`, fixed `action` verbs per command (production table is
  empty; M1 extends `CommandSpec` if needed).
