# M1 I1 FB-U4b: fixes for review U4b (Task 13, tests outside storage)

Task: fix batch FB-U4b of `docs/plans/reviews/m1-i1-u4b-non-storage.md` (commits 269d9fb and
c23ed37; report `docs/plans/reports/m1-i1-task-13.md`; plan
`docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`, Task 13). Only test files outside
`tests/storage` and the Task 13 report changed. No product code changed.

## Method

For each finding a scratch worktree at HEAD (`git worktree add --detach`, removed afterwards,
`PYTHONPATH` at its `src`) held one planted fault in project code. Each fault was run against
the tests as committed ("HEAD tests") and against the changed tests ("new tests"), then the
changed tests without the fault. Results below are from those runs.

## Findings

| Finding | Change | Fault planted | HEAD tests | New tests |
|---|---|---|---|---|
| U4b-F1 | `tests/api/test_engine.py::test_internal_error_is_logged_and_serving_continues__API_033` serialises the failure with `outcome_to_wire` (the wire path, in process) and asserts the exception text is in neither `repr(out.error)` nor the wire text | `engine/facade.py`: `leaked.message = f"{leaked.message} {exc}"` before the return | 101 passed (`tests/api`) | red: `test_internal_error_is_logged_and_serving_continues__API_033` |
| U4b-F2 | `test_corpus_is_resolved_before_the_owner_check__API_017` is now `test_the_engine_checks_schema_then_access_then_the_owner__API_017`: an unknown parameter with `corpus: "ghost"` answers `API_UNKNOWN_PARAMETER` and the message does not name `ghost`; then the access-before-owner half as before | `facade.py`: `self._resolve_corpora(...)` before `validate_schema(...)` | 168 passed (`tests/api tests/cli`) | red: `test_the_engine_checks_schema_then_access_then_the_owner__API_017` (`COR_CORPUS_NOT_FOUND` instead of `API_UNKNOWN_PARAMETER`) |
| U4b-F3 | `tests/config/test_process.py::test_cli_settings__CFG_055` passes `{"toolsets": "bogus"}` as the arguments | `config/process.py`: `_server_toolsets(args, {}) if args.get("toolsets") else (...)` | 275 passed (`tests/config tests/cli`) | red: `test_cli_settings__CFG_055` (`UsageError` from `process.py`) |
| U4b-F5 | `tests/model/test_ids.py::test_uuid7_version_and_order__MST_061` does the far-future run inside `monkeypatch.context()` and asserts, after the context, that a real-clock id is not in the year 2096. The separate restore test is deleted | the two `setattr(ids, "_last_ms"/"_last_rand", ...)` lines removed | restore test red at `-n 0` and at `-n 4` when it shares a worker, **passes** run alone (`-n 4 -k restored`) | red at `-n 0`, at `-n 4` on the file, and at `-n 4` on `tests/model`: `test_uuid7_version_and_order__MST_061`; no mutant: 11 passed at `-n 4` |
| U4b-F6 | `test_exit_codes__PLG_300` has a docstring that names PLG-906 part A (not renamed: the M0 map row cites the name) | none (naming) | | trace check: PLG-906 has two tests again (`test_output_and_exit_codes_part_a__PLG_906` and this one) |
| U4b-F7 | `tests/cli/test_placement.py`: `PART_COMMANDS` is keyed by (requirement, part): PLG-905 part B `approve`, PLG-906 part B `search`, PLG-905 part C `privacy`. The planted-name case gains a PLG-906 part-B name | the old rule inside the new test (`("PLG_906", "b"): "approve"`) | | red: `test_conformance_parts_placed_by_milestone__PLG_912` |
| U4b-F8 | The Task 13 report's cache table now names the tests that exist; corrected in place with the words "corrected after review U4b-F8" | none | | |
| U4b-F9 | Two of three fixed, see below | | | |

### U4b-F4, the four untouched audit items

| Item | Done | Planted fault | HEAD tests | New tests |
|---|---|---|---|---|
| `test_windows_needs_a_console_handle__PLG_313__SEC_197` (WEAK) | Done. The test no longer patches `_is_console`: it replaces `msvcrt.get_osfhandle` and `ctypes.windll.kernel32.GetConsoleMode` with a fake that answers as Windows does (a console handle has a mode, a NUL handle has none, a descriptor with no handle raises `OSError`), so the real `_is_console` and the Windows branch of `_is_tty` run on every platform. The fakes are installed with `monkeypatch` and the same test runs on Windows | `_is_console` returns `True` whatever `GetConsoleMode` says | 1 file passed | red |
| same | | `_is_console` stops catching `OSError` | passed | red |
| same | | `_is_tty` returns `True` instead of `_is_console(fd)` | red | red (as before; this branch was covered) |
| CFG-100 registry-fields MERGE | Done, keeping the name (the M0 map row cites `test_registry_records_fields__CFG_100`). The two assertions the constructor enforces (a `default` layer, a held value on a restrictive key) left `test_registry_records_fields__CFG_100`; the restrictive-key case moved into `test_registry_rejects_inconsistent_specs__CFG_100` as one more planted spec; what stays are the fields the constructor does not check (type, class, takes-effect, owner, default present) on the real keys | `KeySpec.__post_init__` held-value check disabled | red (`records_fields`) | red (`rejects_inconsistent_specs`) |
| same | | `default` layer check disabled | red | red (`rejects_inconsistent_specs`) |
| TIR-280 / MST-141 MERGE | Declined, with the reason: both names are cited by the frozen M0 plan map (rows MST-141 and TIR-280), so neither can go. The duplicated loop is one `offending` call over names that `_real_names()` already builds once per process (`functools.cache`); the file runs in 0.03 s. The other half of the audit item, the eight reads of spec 04, was already folded into one test by Task 13 (`test_forbidden_list_matches_spec_row__TIR_280`) | | | |
| RDM-200 MERGE | Declined, with the reason: the name is cited by the frozen M0 map row RDM-200, and the test is not a duplicate. Its fixture half (a gap leaves an ID "in 0 ranges") is the only direct check of that problem line apart from the reference-script comparison; `_report` is cached so the repository half costs a dictionary lookup | `spec_check.py` stops appending "is in N ranges" | red: this test and `test_output_identical_to_spec_script__RDM_006[specs_gap]` | unchanged |

### U4b-F9

- Open-file limit test (`tests/cli/test_output.py`): done. The lowered soft limit is now below
  the current soft limit and the hard limit whatever the runner has (`min` over 128 and each
  finite limit minus one). Run with `ulimit -S -n 100` and the venv interpreter directly (`uv run`
  raises the limit before the test sees it): the HEAD test fails its precondition assertion
  (`100 > 128`), the new test passes. `raise_open_file_limit`'s `_set(target, hard)` made a no-op:
  red for both versions. The test lowers a process-wide limit; pytest-xdist workers are
  processes, not threads, so no other test of the same worker runs meanwhile, and the limit is
  restored in `finally`. That part is unchanged.
- `tests/platform/test_durable.py` (descriptor reuse): done. `os.close` is spied and the test
  asserts every descriptor `fsync_file` saw was closed (a `Counter` difference), instead of
  `os.fstat` on a number that may be reused. Fault: `fsync_dir`'s `finally: os.close(fd)` removed:
  red for both versions.
- `tests/config/test_relative_data_home.py::_run_inline` (case-sensitive environment on Windows):
  not changed. The names the helper reads are `LOCALAPPDATA`, `XDG_DATA_HOME` and the variable it is
  given, and `_env` and the tests spell them in the same upper case, so case-insensitive
  lookup would make no difference to any case; `SYSTEMROOT`, `TEMP` and `TMP` are copied with
  `os.environ`'s own spelling. A case-folding mapping would be untested Windows-only code
  (no Windows run is possible here). Unverified on Windows; CI runs the file there.

## Requirement IDs

API-033, MST-100 and STO-289 (the wire holds no exception text), API-017 (engine order), CFG-055,
PLG-313, SEC-197, CFG-100, CFG-116, MST-061, PLG-906, PLG-912, STO-235, STO-140 are covered by the
changed tests above, all passing. The trace check lost no test: M0 untested 0; M1 P1 untested 0;
M1 I1 untested 1 (RDM-225, as before).

## Guards and branches

This batch adds no product guard. The changed tests' faults are in the tables above.

## Files changed

`tests/api/test_engine.py`, `tests/cli/test_approval.py`, `tests/cli/test_output.py`,
`tests/cli/test_placement.py`, `tests/config/test_process.py`, `tests/config/test_registry.py`,
`tests/model/test_ids.py`, `tests/platform/test_durable.py`,
`docs/plans/reports/m1-i1-task-13.md` (corrections marked as such),
`docs/plans/reports/m1-i1-fb-u4b.md`. Task 9's files in `tests/storage` and
`tests/support/worker_kit.py` were not touched or committed.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -n 8 tests/api tests/cli tests/config tests/model tests/platform` (twice) | 438 passed, 438 passed |
| `uv run ruff check` | All checks passed |
| `uv run ruff format --check` | 276 files already formatted |
| `uv run pytest` | 1,994 passed in 75 s, exit 0 |
| `uv run --isolated --python 3.12 pytest` | 1,994 passed in 72 s, exit 0 |
| `uv run python tools/trace_check.py --milestone M0` | untested: 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested: 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase I1 --phase-map docs/plans/2026-11-29-m1-phases.md` | untested: 1 (RDM-225, as expected) |

## Deviations and assumptions

- The API-017 engine test is renamed (`..._schema_then_access_then_the_owner__API_017`): no plan
  map cites the Task 13 name (the M0 map cites `test_validate.py::test_validation_order__API_017`,
  unchanged). The Task 13 report still shows the old name in its API table; it is a record and
  the rename is stated here.
- F1 checks the wire through `outcome_to_wire` in process, as `tests/api/test_envelope.py`
  does; the real stdio path is `test_server.py`'s, which the review did not question.
- The uuid7 restore check lives in the same test as the move (the review's suggestion), so the
  separate test `test_uuid7_state_is_restored_after_a_far_future_clock__MST_061` is gone; nothing
  cites it except the Task 13 report (corrected).
- F4 `test_windows_needs_a_console_handle`: the fake replaces `ctypes.windll`, a name that does not
  exist off Windows (`raising=False`). Whether the new test behaves on Windows is unverified
  (no Windows run); the real `msvcrt` is replaced by a stand-in in `sys.modules` for the test.

## CH rows proposed

None: no plan, spec or kickoff text changed (the Task 13 report is a record, corrected in place).

## Not completed

The TIR-280/MST-141 and RDM-200 merges (reasons above). The Windows-only part of F9
(`_run_inline`).
