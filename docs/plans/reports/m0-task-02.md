# M0 Task 2 report: spec map check and trace check

Status: done, tests pass. Not committed (coordinator commits).

## Files created
- `tools/spec_check.py`: RDM-006 script refactored into `check(spec_dir) -> SpecReport`, `milestone_ids(spec_dir, milestone)`, `main(argv) -> int` (optional first argument is the spec directory, default `docs/specs`). `SpecReport` also carries `placed` (defined ID to milestone).
- `tools/trace_check.py`: `named_ids(tests_dir)` (function names `XXX_NNN`, docstrings of modules, classes and functions `XXX-NNN`, `pytest.mark.req("XXX-NNN")` arguments; comments do not count), `main` with `--milestone`, `--report-only`, `--spec-dir`, `--tests-dir`.
- `tests/tools/test_spec_check.py`, `tests/tools/test_trace_check.py`, `tests/docs/test_roadmap_rules.py`, `tests/docs/roadmap_snapshot.json` (computed from the approved spec 16; refresh with `uv run python tests/docs/test_roadmap_rules.py --update-snapshot`).
- Fixtures `tests/tools/fixtures/specs_{clean,duplicate,undefined,reversed,overlap,gap}/` (each: `01-a.md`, `16-roadmap.md`).
- No `__init__.py` files were needed.

## File changed
- `tests/conftest.py`: registers the `req` marker (`pytest_configure`) so `pytest.mark.req("XXX-NNN")` raises no unknown-marker warning. Small addition to a Task 1 file.

## IDs covered by passing tests
RDM-001, RDM-002, RDM-003, RDM-004, RDM-005, RDM-006, RDM-100 (sorted-list behaviour only; the milestone completion itself is Task 28), RDM-105, RDM-200, RDM-201, RDM-202, RDM-203, RDM-210.

An extra test runs the script extracted from spec 16 section 11.1 as a subprocess on each fixture and on the repository, and requires identical stdout and exit status from `spec_check.main`.

## Commands and results
- Test-first check: with the two tools modules moved away, the three new test modules failed at collection with `ModuleNotFoundError: No module named 'spec_check'`. Note: I wrote the tool modules before running that check (I wrote the code first, then proved the tests fail without it); the tests were then written against the spec text, not the code output.
- `uv run pytest -q`: 30 passed.
- `uv run ruff check`: All checks passed. `uv run ruff format --check`: 37 files already formatted.
- `uv run python tools/spec_check.py`: `Defined: 1871; duplicates: ; undefined: 0`, `Ranges: 392; problems: 0`, `M0: 219` ... `not planned: 1`; exit 0.
- `uv run python tools/trace_check.py --milestone M0 --report-only`: `untested: 205` (exit 0). Without `--report-only` it exits 1, as designed.

## Deviations
- Test count and names differ slightly from the plan list: `test_spec_check_reports_each_problem_kind__RDM_006` is parametrized per problem kind; added `test_gap_message_names_the_number__RDM_002`, a clean-fixture test, parity tests against the spec's script, and trace-check tests for sort order. No requirement outside Task 2 was claimed.
- The "A user can" paragraph in spec 16 appears as `**A user can**` (M0) and `**A user can:**` (M1 to M7); the snapshot code accepts both.
- Fixture tests trees for `trace_check` are created in `tmp_path` rather than committed, so that no `test_*.py` fixture is collected by pytest.

## Open issues
None. `tests/tools/` is also used by Task 3; test basenames are unique across directories, so no package files are needed.
