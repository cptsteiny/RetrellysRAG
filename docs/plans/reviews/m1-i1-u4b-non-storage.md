# M1 I1 U4b review: tests outside storage (Task 13)

Unit: Task 13 of `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, commits 269d9fb and c23ed37
(diff `git diff 2a46067 c23ed37 -- tests docs/plans/2026-11-20-m0-foundation.md`). Report:
`docs/plans/reports/m1-i1-task-13.md`; audit: `docs/plans/reports/test-audit-non-storage.md`.

Method: every finding below was probed in a scratch worktree at c23ed37 (one edit to project
code, `PYTHONPATH` at the worktree's `src`, removed afterwards). Where the old test from 2a46067
was copied into the worktree it is said so. Counts: 2 must-fix, 3 should-fix, 4 nit.

## Findings

### U4b-F1 (must-fix): the wire no longer proves an internal error hides the exception text

- Requirement: API-033 (internal error), MST-100 / STO-289 (no document or query text in
  errors or logs; an exception message may hold document text).
- Where: deleted `tests/api/test_envelope.py::test_internal_error_keeps_serving__API_033`;
  claimed covered by `tests/api/test_engine.py:219` and `test_harness.py:200`.
- Scenario: `Engine.call` catches a handler fault and returns `make_error("API_INTERNAL_ERROR")`
  (`src/retrellysrag/engine/facade.py:143-146`). A change that appends `str(exc)` to that error's
  message puts the exception text, which may hold document text, on the wire.
- Evidence: probe, in the worktree: `leaked.message = f"{leaked.message} {exc}"` before the
  return. `uv run pytest tests/api tests/cli` at c23ed37 with the probe: 168 passed, nothing
  fails. The deleted test, copied from 2a46067 and run against the probe: fails
  (`'fixture crash' not in '{"error":{... fixture crash ...'`). The remaining engine test checks
  only the log records and the code; the harness test checks only the code
  (`expect(..., "API_INTERNAL_ERROR")`); the `SECRET-QUERY-TEXT` test of `test_envelope.py:115`
  raises a `RuntimeError` that carries no secret.
- Suggested fix: add `assert "fixture crash" not in out.error.message` (and the hint and detail)
  to `test_internal_error_is_logged_and_serving_continues__API_033`; restore the follow-up call
  to a second tool on the wire if wanted.

### U4b-F2 (must-fix): the engine's validation order (schema, then access) is untested

- Requirement: API-017 ("schema (API-012, API-013), then access, then the owner's validation. A
  schema error reveals nothing about any corpus").
- Where: deleted first half of `tests/api/test_engine.py::test_validation_order__API_017`
  (now `test_corpus_is_resolved_before_the_owner_check__API_017`); the report says
  `test_validate.py` holds the schema half.
- Scenario: `Engine._run` (`facade.py:172-173`) validates, then resolves corpora. If corpus
  resolution ran first, an unknown parameter plus an unknown corpus would answer
  `COR_CORPUS_NOT_FOUND`, which tells a caller whether a corpus exists before the schema is
  accepted. `test_validate.py::test_validation_order__API_017` calls `validate_params` only; it
  never reaches the engine's order.
- Evidence: probe: `self._resolve_corpora(tool, dict(params or {}))` inserted before
  `validate_schema(...)`. `pytest tests/api tests/cli`: 168 passed. The old engine test from
  2a46067 against the probe: fails.
- Suggested fix: restore the two-line engine assertion (unknown parameter with `corpus: "ghost"`
  returns `API_UNKNOWN_PARAMETER` and the message does not name `ghost`).

### U4b-F3 (should-fix): the argument half of "the CLI ignores `--toolsets`" is untested

- Requirement: CFG-055 (the CLI honours the same arguments apart from `--toolsets`).
- Where: deleted `tests/config/test_process.py::test_cli_ignores_toolsets_argument__CFG_055`;
  `test_cli_settings__CFG_055` (line 406) passes `{}` as the arguments and sets only the
  variable.
- Scenario: a role "cli" that takes `args["toolsets"]` is not seen.
- Evidence: probe in `config/process.py:330`: `toolsets = _server_toolsets(args, {}) if
  args.get("toolsets") else (...)`. `pytest tests/config tests/cli`: 275 passed. The report's
  mutant ("the CLI role taking `toolsets`") reddened only through the variable.
- Suggested fix: pass `{"toolsets": "bogus"}` as the arguments in `test_cli_settings__CFG_055`.

### U4b-F4 (should-fix): audit items left undone, and the report says none are

- Where: report "Summary" ("every named WEAK item and every non-KEEP MERGE item ... done, except
  ... Declined or deferred"). "Declined or deferred" lists two items.
- Items still as the audit found them, with no recorded reason:
  - WEAK `tests/cli/test_approval.py:441` `test_windows_needs_a_console_handle__PLG_313__SEC_197`
    (the plan's Task 13 names "the CLI items"; the report mentions it as "open" in a different
    section, and its "form I recorded as surviving ... I could not recover").
  - MERGE `tests/config/test_registry.py:395` `test_registry_records_fields__CFG_100`.
  - MERGE `tests/docs/test_policy.py:139` `test_registered_names_avoid_published_method_names__TIR_280`
    with `test_feature_names_descriptive__MST_141`.
  - MERGE `tests/tools/test_spec_check.py` `test_every_defined_id_is_placed__RDM_200`.
- Suggested fix: do each, or record it as accepted with the reason; correct the report's claim.

### U4b-F5 (should-fix): the uuid7 restore test depends on worker and order

- Where: `tests/model/test_ids.py:245`
  `test_uuid7_state_is_restored_after_a_far_future_clock__MST_061`.
- Scenario: the restore check is a separate test that is red only when it runs in the same
  process after the test that moves the state. `pyproject.toml:56` runs `-n auto --dist
  worksteal`, so a chunk boundary or a steal can put the two on different workers.
- Evidence: probe at c23ed37 with the two `monkeypatch.setattr(ids, ...)` lines removed: file
  run in order (`-n 0`): the restore test fails; `-k restored` alone: passes; `-n 2`: fails only
  when both land together. The fix itself is complete: `_last_ms` and `_last_rand` are the only
  state (`ids.py:123-124`, the lock is not state), and no other test moves the uuid7 state or
  the clock (grep over `tests/` shows `uuid7(base_ms)` only here; the `lease` clock patches are
  `_wall_now`, a different object). The DAT-077 order assertion in `test_propagate.py` is the
  real detector.
- Suggested fix: do the far-future run and the "state is restored" assertion in one test
  (`with monkeypatch.context() as m: ...` then assert after the context).

### U4b-F6 (nit): PLG-906's "codes 0 to 4 provoked" is carried by a test that does not name it

- Requirement: PLG-906 part A; CLAUDE.md rule 3.
- Where: `tests/cli/test_output.py:19` `test_exit_codes__PLG_300`; the merged-away
  `test_codes_zero_to_four_are_provoked_part_a__PLG_906` was the only test naming PLG-906 for
  that clause. The trace check cannot see the loss (the other PLG-906 test remains; my ID-count
  script over both revisions shows PLG-906 went 2 -> 1).
- Suggested fix: name PLG-906 in the docstring of `test_exit_codes__PLG_300` (do not rename:
  the M0 map row cites it).

### U4b-F7 (nit): `placement_problems` maps part B of PLG-906 to `approve`

- Where: `tests/cli/test_placement.py:23` `PART_COMMANDS = {"b": "approve", "c": "privacy"}`.
- Scenario: spec 11 PLG-906 part B is code 5 and the wrapping of `search` (PLG-321, PLG-312), not
  `approve`; a PLG-906 part-B test written once `approve` exists but `search` does not is not
  flagged. `PRODUCTION_COMMANDS` is empty today, so the check is as strict as the old one now.
- Suggested fix: key the rule by (requirement, part) or note the approximation in the comment.

### U4b-F8 (nit): report names tests that do not exist

- Where: report, "The cache helper" table: `test_an_unchanged_file_is_parsed_once__RDM_224`,
  `test_of_tree_follows_the_content_of_the_tree__RDM_224`,
  `test_cached_on_runs_again_when_a_file_changes__RDM_224`,
  `test_section_lines_returns_a_copy__RDM_100`, `test_a_rewritten_spec_is_read_again__RDM_224`.
  The file holds `test_a_tree_result_follows_the_files_under_it__RDM_224`,
  `test_a_function_cached_on_a_file_runs_again_when_the_file_changes__RDM_224`,
  `test_a_rewritten_spec_is_cut_again__RDM_224`, `test_the_package_is_parsed_once_for_every_caller__RDM_224`
  and one more; the "copy" check is inside `..._cut_again`. Correct the names in the report.

### U4b-F9 (nit): small environment sensitivities in new tests

- `tests/cli/test_output.py:171-180`: asserts the soft open-file limit is above 128 before
  lowering it; a runner with a lower soft limit fails with an assertion, not a skip (a skip is
  forbidden here). It also lowers a process-wide limit while xdist threads run; it is restored in
  `finally`.
- `tests/platform/test_durable.py` ("no descriptor is left open"): checks `os.fstat(fd)` on
  closed descriptor numbers; a thread that opens a file in between reuses the number (low
  probability).
- `tests/config/test_relative_data_home.py:_run_inline`: replaces `os.environ` by a plain dict
  (case-sensitive) for the rest of the test; on Windows the child it stands for sees
  case-insensitive names. Unverified: depends on the helper's variable spelling versus `_env()`.
  No Windows run was possible.

## Checked and sound

- Faults re-run in a scratch worktree at c23ed37 (all red as the report says): empty answer
  approving (`_YES` with `""`); `raise_open_file_limit` a no-op on POSIX; a `--yes`/`-y` flag
  accepted and ignored; `MIT` removed from `policy.toml` `allow` (the three named session-fixture
  tests and 16 more red); deny list not applied in `check_lock`
  (`test_main_fails_a_locked_package_the_policy_denies__SEC_300`); hash check disabled; `untested`
  unsorted (`test_trace_check_lists_ids_in_sorted_order__RDM_100`); `UV_FROZEN` left out of the
  launcher's `unset`; e2e timeout mark lowered; passed approval store ignored; registry factory
  ignored (behaviour red, not only the call count); paged tool refused `next_cursor` (red in
  `test_schema_conformance__API_180`) and non-paged tool allowed it (red in
  `test_handler_may_not_set_reserved_fields__API_031__MST_133`).
- Cache (`tests/support/repo_parse.py`): keyed on text; file lists never cached; `of_tree` hashes
  names and bytes; `cached_on` reads every named file on every call; `section_lines` returns a
  copy. No scan mutates a shared tree or result (grep of `.parent =`, transformers, the
  `_spec_*_rows` callers). Every `cached_on` function reads only its declared files. The RDM-203
  map check lists once per check and hashes the target file's bytes.
- Session fixtures (`tests/tools/conftest.py`): they run only on the repository's own files;
  every test that plants input calls the tool itself; session fixtures are set up before any
  function-scoped patch. Note: the gate runs take 0.01 to 0.03 s each, so the fixtures save
  little; harmless.
- The in-process CLI tests no longer see a direct `os.environ` read that bypasses `env`; the
  CFG-050 scan catches it (probe: a literal `os.environ.get("CLAUDE_PLUGIN_OPTION_DATA_HOME")` in
  `cli/main.py`: `test_variable_set_is_closed__CFG_050` red; the old subprocess test red too).
- Trace check: M0 untested 0, M1 P1 untested 0, M1 I1 untested 1 (RDM-225). My ID-count script
  (test names and docstrings, both revisions): only API-011, API-181, CFG-032, PLG-168, PLG-906,
  RDM-002 fell from two tests to one, none to zero. Read against their requirement: API-011
  (compared with the stored schemas; `check_schema` in API-180), CFG-032 (merged test checks both
  registries), PLG-168 (the exception note; the "all hashed" test is later work).
- No skip in `tests/cli`, `tests/api/conformance`, `tests/support` (grep); one real launch kept:
  `test_exit_codes_in_a_child_process__PLG_300` (via `tests/support/cli_entry.py`, which calls
  `main`, not `entry()`; `entry()` is covered in process), the pty tests, the three stdio tests,
  `-m retrellysrag.mcp`, two `python -I` helper launches, the plugin launcher scripts.
- Out-of-list edits: M0 plan map rows CFG-041 and CFG-904 (CH-029; RDM-203 passes) and
  `config_fixtures.py` (import and docstring only) are justified and minimal.
- Windows and Linux branches read: open-file-limit test (resource import after the win32 return),
  durable tests (Windows asserts no open and no flush), `long_path` test, `_run_inline`, pty
  tests untouched. No obvious path, console or signal error beyond F9.
- `ruff check` and `ruff format --check` pass; the new and changed files I ran
  (`tests/support/test_repo_parse.py`, `tests/model/test_ids.py`, `tests/cli/test_placement.py`,
  `tests/cli/test_output.py`) pass. I did not run the whole suite.

## Audit

The coordinator accepts the reviewer's probes as evidence: each was run against c23ed37, and for F1 and F2 the old test fails the same probe.

| ID | Decision | How |
|---|---|---|
| U4b-F1 | Fix now, by sub-agent (FB-U4b) | A behaviour test that the API_INTERNAL_ERROR wire message carries no exception text; the probe fails it |
| U4b-F2 | Fix now (FB-U4b) | A test that the engine checks the schema before the corpus lookup (API-017) |
| U4b-F3 | Fix now (FB-U4b) | The argument half of CFG-055 |
| U4b-F4 | Fix now (FB-U4b) | Each of the four items done with a planted fault, or given a specific reason; frozen map names kept |
| U4b-F5 | Fix now (FB-U4b) | The restore test fails on a leak whichever worker it runs on |
| U4b-F6 to F9 | Fix now where cheap (FB-U4b) | Otherwise accepted with the reason in the fix report |

## Re-review of FB-U4b

Commit 4e893ca. Probes ran in a scratch worktree at 4e893ca (removed afterwards), at `-n 0`
unless stated; no project code was changed. Runs of `tests/cli tests/model tests/platform
tests/api` at `-n 4`: 230 passed, and the PLG/terminal tests of `tests/cli/test_approval.py` pass.

| Finding | Verdict | Evidence |
|---|---|---|
| U4b-F1 | Fixed | The F1 mutant (`leaked.message = f"{leaked.message} {exc}"` in `Engine.call`) turns `test_internal_error_is_logged_and_serving_continues__API_033` red at `tests/api/test_engine.py:237`; the test serialises through `outcome_to_wire` and searches the whole text. |
| U4b-F2 | Fixed | `_resolve_corpora` moved before `validate_schema`: `test_the_engine_checks_schema_then_access_then_the_owner__API_017` red (line 87). |
| U4b-F3 | Fixed | The F3 mutant in `config/process.py` (a CLI role that validates `args["toolsets"]`): `test_cli_settings__CFG_055` red with `UsageError`. |
| U4b-F4 | Fixed, with two sound declines | Windows console test reworked (see below). The registry merge is done and keeps the M0-map name. TIR-280/MST-141 decline is sound: both names are cited by the frozen map, the duplicated work is one cached call, 0.03 s. RDM-200 decline is sound: the fixture half is the only direct check of the "in 0 ranges" line. |
| U4b-F5 | Fixed | The mutant (the two `scope.setattr` lines removed) turns `test_uuid7_version_and_order__MST_061` red at `-n 0` and at `-n 4` on `tests/model`, whichever worker runs it, because the restore assertion sits in the same test. |
| U4b-F6 | Fixed | The docstring of `test_exit_codes__PLG_300` names PLG-906 part A. |
| U4b-F7 | Fixed | `PART_COMMANDS` is keyed by (requirement, part); spec 11 PLG-906 has parts A and B only, so dropping (PLG-906, c) loses nothing; the planted PLG-906 part-B name is flagged. |
| U4b-F8 | Fixed | Report corrected in place and marked. |
| U4b-F9 | Two of three fixed; `_run_inline` declined, accepted | Open-file limit test and the durable descriptor test now do not depend on the runner or on descriptor reuse. The `_run_inline` decline holds as reasoned (every name the helper reads is upper case in the helper and in `_env`); still unverified on Windows, CI settles it. |

### The Windows console test (F4)

- Leak on POSIX: none found. `sys.modules["msvcrt"]` is set through `monkeypatch.setitem` (the key is
  deleted at teardown when it was absent, restored when present); `ctypes.windll` is set with
  `raising=False` and removed at teardown; `terminal._WINDOWS` and `_open_device` are patched
  through `monkeypatch`. `_is_console` imports `msvcrt` and `ctypes` inside the function, so the
  fake is the one it sees. Nothing else in `src` or `tests` imports `msvcrt` or `windll`.
- On real Windows: the fakes replace the real module and `ctypes.windll` for the test only. The fake
  `GetConsoleMode` receives the `ctypes.c_void_p` the code builds and reads `.value`, as the real
  code path supplies it. The test then does not exercise the real console API on Windows (it
  asserts the branch logic, not the OS), which is a coverage choice, not a defect. Not run on
  Windows here; no failure is expected from reading the code.

### New findings

None. U4bB: 0 blockers, 0 major, 0 minor. One residual: the `_run_inline` case is unverified on Windows.

## Audit of the re-review

No new findings. The two F4 declines and the F9 `_run_inline` decline stand. The new Windows-console test and `_run_inline` stay open in the kickoff until a Windows CI run. U4b is closed after one fix round.
