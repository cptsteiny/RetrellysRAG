# M1 P1 Task 2: Phase-map and trace tooling

Not committed (coordinator commits).

## Files changed
- `tools/trace_check.py`: `PhaseRow`, `phase_rows`, `phase_totals`, `row_ids`, `phase_ids`, `phase_map_problems`; `main` gains `--phase P1..P7` and `--phase-map` (one without the other is an argparse error, exit 2; a map with problems prints each and exits 1 even with `--report-only`).
- `tests/tools/test_trace_check.py`: 7 tests (RDM-105, RDM-203): phase listing and exit codes, option pairing and `P9`, broken map refused, planted map errors (one exact line each), comma counts, row/ID filtering.
- `tests/docs/test_roadmap_rules.py`: `phase_plan_problems`, `completed_plan_row_problems` (row check only when Status says `complete`); 4 tests: real M1 map clean and Total equals M1 ID count, plans map exactly their phase IDs, complete plans name real tests (asserts at least one plan found), planted plan errors (missing, other phase, twice, `2, 7`, complete vs draft).
- `tests/tools/test_ci_workflow.py`: `WITH_KEYS` constant, `_with_problems` per-action check (mapping of scalars; keys in `WITH_KEYS[action]`; unlisted action may not carry `with`), test `test_with_keys_on_uses_steps_are_allowed_per_action__RDM_104` (ref on checkout, version on uv, unlisted action, nested mapping).

## Red run (before code)
- `tests/docs/test_roadmap_rules.py`: collection `ImportError: cannot import name 'phase_ids' from 'trace_check'`.
- `tests/tools/test_trace_check.py`, `test_ci_workflow.py`: 6 failed: `..lists_a_phases_untested_ids__RDM_105`, `..broken_phase_map_fails_the_phase_trace__RDM_105`, `..phase_map_check_finds_planted_errors__RDM_203`, `..phase_tables_read_commas__RDM_203`, `..phase_ids_filter_by_prefix_and_range__RDM_203` (`AttributeError: module 'trace_check' has no attribute 'phase_map_problems'/'phase_rows'/'PhaseRow'`), and `test_with_keys_on_uses_steps_are_allowed_per_action__RDM_104` (`AssertionError: ('ref on checkout', [])`).
- The R-25 test also fails on HEAD code in a scratch worktree (new test file copied in): same `('ref on checkout', [])` assertion; worktree removed.
- `test_phase_option_needs_the_phase_map__RDM_105` passed in the red run for the wrong reason (argparse rejected the unknown `--phase`); it now passes through the real pairing check.

## Green run
- `uv run pytest tests/tools tests/docs`: 320 passed (3.13).
- `uv run --isolated --python 3.12 pytest tests/tools tests/docs`: 320 passed.
- `uv run ruff check tools tests/tools tests/docs`: clean; `uv run ruff format --check`: clean.
- `trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md --report-only`: `untested: 87` (90 minus DAT-011, STO-111, SEC-220 which M0 tests name).

## Deviations and assumptions
- Problem-line wording is mine (the task gives only `STO-347 is in no phase`): `X is in more than one row`, `P1 DAT 004-003: From is above To`, `P2 DAT 001-002: count is 3, the row covers 2`, `P1 MST 001-002: covers no M1 ID`, `P8 ...: the phase is not P1 to P7`, `totals P1: 4, the rows sum to 3`, `Total: 11, M1 has 10 IDs`.
- A row with `From` above `To` or covering no M1 ID skips the count check, so each planted error gives one line.
- Totals must list P1 to P7; a missing or differing entry is a problem. Phase sums use the stated counts.
- `with: {}` / flow mappings parse as a scalar string in the M0 parser, so they report "not a block mapping of scalars"; the nested-mapping case is tested in block form.
- Phase-plan files are found by glob `*-m1-p<digit>-*.md`.
- Ran only `tests/tools` and `tests/docs`, not the whole suite.
