# M0 review fixes: API, CLI and configuration

Fixes for the audited findings of `docs/plans/reviews/m0-r2-api-approval-config.md` (R2-F1 to
R2-F9) and `docs/plans/reviews/m0-r3-test-quality.md` (R3-F10, R3-F14, R3-F16, R3-F17). Each
test was written first and run against the old code. Nothing is committed.

## Per finding

| Finding | Reproduced | Test (new or changed) | Fix | Files |
|---|---|---|---|---|
| R2-F1 | yes: stdout held the screen before the JSON object | `tests/cli/test_approval.py::test_json_at_terminal_writes_one_object__PLG_310__PLG_313`, `::test_screen_never_goes_to_standard_output__PLG_310__PLG_313`; `::test_only_y_or_yes_approves__PLG_313` changed (it had asserted the screen on stdout) | The screen and the prompt go to the device the answer is read from. When no device opens, the answer is read from stdin and the screen and the prompt go to stderr, never stdout. `TerminalConfirmer` takes an optional `stderr`, and `main` passes it | `src/retrellysrag/cli/terminal.py`, `src/retrellysrag/cli/main.py` |
| R2-F2 | yes: a key absent from the last valid file flipped to its held value | `tests/config/test_resolver.py::test_running_process_keeps_default_of_unset_restrictive_key__CFG_118__D_070`, `::test_last_valid_value_survives_invalid_then_broken__CFG_118__D_070`, `::test_key_never_valid_keeps_held_value__CFG_116__CFG_118` | New `KeptValues` in the resolver records, per key, the last valid value: the value the user layer stated, the default (the key was absent at a successful load), or none. A held key takes that value. The held value applies only with no successful load, or for a key that was invalid at every successful load (D-062, CFG-118) | `src/retrellysrag/config/resolver.py`, `src/retrellysrag/config/service.py` |
| R2-F3 | yes: `OverflowError` became `API_INTERNAL_ERROR` | `tests/api/test_validate.py::test_huge_integer_for_a_number_is_invalid_parameter__API_013`, `::test_number_parameter_accepts_int_and_float_in_range__API_013`, `::test_huge_integer_for_an_unbounded_number_is_invalid__API_013`; `tests/api/test_engine.py::test_huge_number_through_the_engine_is_invalid_parameter__API_013` | `float(value)` inside `try`/`except OverflowError`. An integer that overflows is not a number | `src/retrellysrag/mcp/validate.py`; fixture `t_echo` gains `ratio` (number, 0 to 1) |
| R2-F4 | yes: stderr held the path | `tests/api/test_server.py::test_usage_error_does_not_echo_the_command_line__API_034__PLG_311` | `_UsageParser.error` carries only the usage line, as `CliParser.error` does | `src/retrellysrag/mcp/server.py` |
| R2-F5 | yes | `tests/api/test_server.py::test_tool_not_enabled_names_the_toolset_that_enables_it__API_112__D_072` | The hint names the toolset of the called tool (`work` or `admin`) | `src/retrellysrag/mcp/server.py` |
| R2-F6 | yes: the write succeeded | `tests/config/test_userfile.py::test_data_home_not_writable_in_redirected_home__CFG_053__CFG_251` | `_check_writable` refuses a key in `wrong_layer_keys` (set and unset) with `CFG_KEY_NOT_WRITABLE` | `src/retrellysrag/config/service.py` |
| R2-F7 | yes: all four fields reached the wire | `tests/api/test_engine.py::test_handler_may_not_set_reserved_fields__API_031__MST_133` (6 cases), `::test_paged_handler_may_set_next_cursor__API_031` | `_checked` rejects every field in `RESERVED_FIELDS` a handler sets, except `next_cursor` in a paged tool (`API_INTERNAL_ERROR`) | `src/retrellysrag/engine/facade.py` |
| R2-F8 | yes: `KeyboardInterrupt` escaped `main` | `tests/cli/test_approval.py::test_interrupt_or_eof_at_prompt_declines__PLG_300__PLG_313` (KeyboardInterrupt and EOFError, from the device and from stdin), `::test_interrupt_outside_the_prompt_prints_no_traceback__PLG_311` | `confirm` treats `KeyboardInterrupt` and `EOFError` as a decline (exit 3, `OPS_CONSENT_DECLINED`). `entry()` catches `KeyboardInterrupt` and exits 130 with no traceback | `src/retrellysrag/cli/terminal.py`, `src/retrellysrag/cli/main.py` |
| R2-F9 | not reproducible on macOS (`/dev/null` is not a tty); Windows unverified | `tests/cli/test_approval.py::test_null_device_is_not_a_terminal__PLG_313__SEC_197` (runs on Windows in CI), `::test_windows_needs_a_console_handle__PLG_313__SEC_197` (runs the Windows branch on every system through a patched `_is_console`) | On `win32`, `_is_tty` also needs `GetConsoleMode` to succeed on the stream's handle (`msvcrt.get_osfhandle` plus `ctypes`). A stream with no file descriptor keeps its own `isatty()` answer | `src/retrellysrag/cli/terminal.py` |
| R3-F10 | yes: test gap only. A mutant that dropped `estimate_only` from `_DRY_FLAGS` passed the old tests and fails the new one | `tests/cli/test_approval.py::test_dry_flags_ask_nothing_at_a_terminal__PLG_313__API_097` (all three flags, under `PtyChild`); harness `test_schema_conformance__API_180` covers the three flags | Test only. Fixture `t_gate` gains `estimate_only` and `inspect_only` (boolean, no default), and its handler acts only when no dry flag is set | `tests/support/fixture_tools.py`, `tests/api/conformance/*`, `tests/api/test_toolspec.py` |
| R3-F14 | yes: the message held the path | `tests/api/test_validate.py::test_unknown_parameter_with_path_separator_only_in_detail__API_012__API_034` (4 names) | A name with `/` or `\` goes only in `detail.parameter`. The message reads "The parameter named in detail.parameter is not accepted by this tool." (API-012 as amended) | `src/retrellysrag/mcp/validate.py` |
| R3-F16 | test gap only (the code already treats any `OSError` as unparseable) | `tests/config/test_resolver.py::test_unreadable_file_at_start_is_held__CFG_351__D_062`, `::test_unreadable_file_in_running_process_keeps_last_valid__CFG_351__CFG_118` (each with `PermissionError` and `OSError` winerror 32; no skip) | Test only. The running-process case failed until R2-F2 was fixed | `tests/config/test_resolver.py` |
| R3-F17 | test gap only | `tests/config/test_userfile.py::test_no_key_can_hold_a_credential_value__CFG_032` | Test only: no key in `default_registry()` or the test registry has a name matching `token`, `secret`, `password`, `passphrase`, `api_key` or `credential` (M0 has no reference type) | `tests/config/test_userfile.py` |

## Deviations and notes

- **R2-F6, `detail.reason`.** The review suggested `scope`. I used `layer`. CFG-251 uses
  `scope` for a key with no layer in the target scope, and `data.home` has a `U` layer. What
  fails here is its allowed layer, "U (default-location file only, CFG-053)", which matches
  `layer`, the reason the code already gives for a key outside its allowed layers. An unset is
  refused as well.
- **R2-F5, spec lag.** API-112's text still names only `admin`. The code now follows D-072,
  which is binding. Spec 10 should be brought in line through the `change-decision` route. The
  error catalog's fixed hint (still "`admin`") is overridden at the one call site.
- **R2-F8, exit 130.** An interrupt outside the prompt exits 130, the shell convention, which
  PLG-300 does not list. At the prompt the exit is 3, as the finding asks. The owner may want
  PLG-300 to name 130.
- **R3-F17, second half not done.** "Write a secret-shaped value to every writable text key
  and assert the file never contains it" fails in M0: the CLI can write `data.home =
  "sk-ant-..."` (probed), and only CFG-123's secret scan (M1) refuses such values.
- **R2-F4 test case.** The review's example `--data-hom <path>` parses: argparse accepts it
  as an abbreviation of `--data-home`, because the server parser does not set
  `allow_abbrev=False`. The test uses `--data-hme` instead. Whether the server should refuse
  abbreviations is an open question, not fixed here.
- **R2-F1 and R2-F8, real terminal.** An ad hoc probe (deleted afterwards) sent Ctrl-C under
  `PtyChild` on macOS. It gave exit 3 with `OPS_CONSENT_DECLINED` and no traceback. That
  probe was not kept as a test because `tests/cli` must not skip on any system (RDM-102), and
  Ctrl-C under `pywinpty` is unverified.
- **R2-F9 (Windows).** No Windows machine was available, so the `GetConsoleMode` path is
  checked only through the patched test and the CI run on Windows.
- **Scans.** `mcp/`, `engine/` and `cli/` still import no `sqlite3`. No new environment
  variable is read (`ctypes` and `msvcrt` are standard library and Windows-only at run time).

## Commands run

| Command | Result |
|---|---|
| `uv run pytest -q tests/api tests/cli tests/config tests/model` | 374 passed, exit 0 |
| `uv run ruff check` | All checks passed, exit 0 |
| `uv run ruff format --check` | 189 files already formatted, exit 0 |
| `uv run pytest -q` (whole suite) | 913 passed, 2 failed: `tests/docs/test_roadmap_rules.py` RDM-203 (STO-197, STO-198 in the plan map) and RDM-210 (a spec "in review"). Both are in the plan and spec documents, outside this change |
