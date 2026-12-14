# M1 P2 Task 33: `retrellys secrets test` and STO-348's scan

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 33 (Carry-forward R7-N3). Review unit
U13. Wave 4 ran four agents in one tree; this task ran its own suites (`interfaces`,
`storage-core`) and the full run once at the end. The work was cut by a session limit before any
file was written and resumed from a clean tree.

## Handed-over item

| Item | How it is met | Test |
|---|---|---|
| R7-N3 (Carry-forward): only `_WriteWatch` calls `set_authorizer`, by a source scan; the re-install cost waits for P7 | An AST scan of `src/` (`authorizer_uses` in the test file) allows only `<x>.set_authorizer(self._authorize)` inside class `_WriteWatch` of `storage/corpus.py`, and refuses every other attribute or name `set_authorizer`, the literal string `"set_authorizer"` and an import of the name. It asserts it sees the two allowed calls (install and re-install), so an empty scan cannot pass | `tests/storage/test_authorizer_scan.py::test_only_write_watch_calls_set_authorizer__STO_348` (with a planted `set_authorizer(None)` in a scratch copy and in a scratch module), `test_forms_the_scan_refuses__STO_348`, `test_scan_known_limits__STO_348`. The cost figure stays with P7 (STO-340's benchmark) |

## Files

Created: `src/retrellysrag/cli/secrets.py`, `tests/cli/test_secrets_test.py`,
`tests/storage/test_authorizer_scan.py`.

Changed:

| File | Change | Why this file |
|---|---|---|
| `src/retrellysrag/cli/commands.py` | `LocalCommand` (a command with no tool: words, help title, `configure`, `run`) and `LOCAL_COMMANDS` | Plan's file list |
| `src/retrellysrag/cli/parser.py` | `build_parser(..., local_commands=LOCAL_COMMANDS)` adds each local command's leaf with its title line (PLG-325), the global flags and its own arguments | Plan's file list |
| `src/retrellysrag/cli/main.py` | `main(..., local_commands=LOCAL_COMMANDS)`; a parsed `LocalCommand` runs in the CLI process inside the existing `UsageError` handler and `--debug` logging, without the engine | Not in the plan's list: `main` must dispatch a command that has no tool, and the parser alone cannot. Task 7 (W3) owned only its logging set-up; no wave-4 task touches it |
| `src/retrellysrag/security/secrets.py` | `rules_in_force(rules)`: the ids `scan` runs for a rule set (bundled and extra rules not disabled, and `secret.entropy` unless disabled) | Not in the plan's list: `--rules <name>` needs the ids in force, and the bundle is private to the module (`_bundle`, `_active_rules`); the CLI uses another subpackage through its public interface only (`.claude/rules/python.md`). Task 4 (W1) is closed; nothing else changed in the file |
| `tests/cli/test_placement.py` | `retrellysrag.security.secrets` joins `ALLOWED_MODULES` | `secrets test` runs the scan in the CLI process, so `cli/secrets.py` imports it (the brief's allowance) |

## Requirements covered by passing tests

| ID | Tests |
|---|---|
| PLG-269 | the 14 tests of `tests/cli/test_secrets_test.py`: `test_prints_rule_line_and_masked_text_only__PLG_269` (the plan's test: rule, line, masked line, no 6-character window of either built secret anywhere in standard output or error, "secrets found: N", SEC-066's sentence, never "no secret" or "none found" with and without findings, human and `--json`; the data home stays empty and `sqlite3.connect` is never called), `test_data_home_not_created__PLG_269`, `test_allowlist_and_disabled_rules_from_configuration__PLG_269` (`value_sha256` and `rule` entries, `rules.disabled`, from `config.toml`; nothing written beside it), `test_allowlist_path_glob_matches_the_path_as_typed__PLG_269`, `test_rules_option_selects_rules_in_force__PLG_269`, `test_rules_option_refuses_a_rule_disabled_in_configuration__PLG_269`, `test_missing_file_or_directory_is_usage_error_without_path__PLG_269`, `test_control_characters_shown_as_escapes__PLG_269`, `test_line_numbers_count_lines_of_the_file__PLG_269`, `test_utf16_file_with_byte_order_mark_is_read__PLG_269`, `test_unreadable_configuration_holds_the_allowlist_empty_with_a_notice__PLG_269`, `test_unknown_data_home_refuses_without_the_allowlist__PLG_269`, `test_scan_failure_is_scan_failed_error_naming_its_type__PLG_269`, `test_production_command_line_has_secrets_test__PLG_269` (the production `main`, and the help's first line) |
| STO-348 | the 3 tests of `tests/storage/test_authorizer_scan.py` (scan clause; the cost clause is P7's) |

## Red run (step 1)

The tests were written first. With `cli/secrets.py` missing, collection failed
(`ModuleNotFoundError: No module named 'retrellysrag.cli.secrets'`), which shows only that the
module is new. To show the behaviour red, the module was made an empty placeholder (one
docstring) and the tests run again
(`uv run pytest -n 0 -p no:randomly tests/cli/test_secrets_test.py tests/storage/test_authorizer_scan.py -q -rfE`):

```
FAILED tests/cli/test_secrets_test.py::test_prints_rule_line_and_masked_text_only__PLG_269
FAILED tests/cli/test_secrets_test.py::test_data_home_not_created__PLG_269 - ...
FAILED tests/cli/test_secrets_test.py::test_allowlist_and_disabled_rules_from_configuration__PLG_269
FAILED tests/cli/test_secrets_test.py::test_allowlist_path_glob_matches_the_path_as_typed__PLG_269
FAILED tests/cli/test_secrets_test.py::test_rules_option_selects_rules_in_force__PLG_269
FAILED tests/cli/test_secrets_test.py::test_control_characters_shown_as_escapes__PLG_269
FAILED tests/cli/test_secrets_test.py::test_line_numbers_count_lines_of_the_file__PLG_269
FAILED tests/cli/test_secrets_test.py::test_scan_failure_is_scan_failed_error_naming_its_type__PLG_269
FAILED tests/cli/test_secrets_test.py::test_production_command_line_has_secrets_test__PLG_269
FAILED tests/storage/test_authorizer_scan.py::test_only_write_watch_calls_set_authorizer__STO_348
10 failed, 4 passed in 0.60s
```

The CLI tests failed on behaviour: `assert 2 == 0` with `error PLG_USAGE: The command line is
not valid.` (no `secrets test` command). The STO-348 failure was the test's own list order
(`'scratch.py:2' != 'storage/registry.py:597'`), fixed by sorting; that test asserts on existing
code, so its power is shown by planted faults F22 and F23 below. The 4 that passed on the
placeholder were the two usage-error tests (exit 2 for any unknown command) and the two
helper-form tests of the scan; each usage-error test is shown red by a planted fault (F7, F14).
Four tests were added after the first implementation (UTF-16, unreadable configuration, unknown
data home, `--rules secret.entropy`); each is shown red by a planted fault (F15, F17, F18, F19).

## Guards and branches, tests and mutants

Every fault is one change in `src/`, run in a scratch worktree of `HEAD` with this task's files
copied in, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p
no:randomly -n 0 -q <test>`; the worktree was removed after. The unmutated copy passed
(20 passed: the two new files and `test_placement.py`).

| # | Guard or branch | Planted fault | Test that fails | Result |
|---|---|---|---|---|
| F1 | Never "no secrets": the summary is `secrets found: N` | `summary = ... if rows else "no secrets found"` | `test_prints_rule_line_and_masked_text_only__PLG_269` | 1 failed |
| F2 | The line printed is the masked one | `masked = text.split("\n")` | same | 1 failed |
| F3 | No database opened | `sqlite3.connect(":memory:")` added in `run` | same | 1 failed |
| F4 | Nothing created in the data home | `settings.data_home.mkdir(...)` added in `run` | `test_data_home_not_created__PLG_269` | 1 failed |
| F5 | Allow-list and disabled rules from configuration | `rules = load_rules()` | `test_allowlist_and_disabled_rules_from_configuration__PLG_269` | 1 failed |
| F6 | `--rules` limits the scan | `_select` returns the rules unchanged | `test_rules_option_selects_rules_in_force__PLG_269` | 1 failed |
| F7 | A name not in force is a usage error | `if not wanted:` (subset check dropped) | that test and `test_rules_option_refuses_a_rule_disabled_in_configuration__PLG_269` | 2 failed |
| F8 | Control, format and separator characters shown as `<U+XXXX>` | `_printable` returns the line | `test_control_characters_shown_as_escapes__PLG_269` | 1 failed |
| F9 | Line numbers from 1 | `"line": index` | `test_line_numbers_count_lines_of_the_file__PLG_269` | 1 failed |
| F10 | `\r` before `\n` dropped | `.removesuffix("\r")` removed | same | 1 failed |
| F11 | The scan's boundary: any exception is `ING_SCAN_FAILED` | `except ArithmeticError` | `test_scan_failure_is_scan_failed_error_naming_its_type__PLG_269` | 1 failed |
| F12 | Only the exception's type is printed, never its message | `cause: {type} {exc}` | same | 1 failed |
| F13 | Ctrl-C (`BaseException`) is not caught by the boundary | `except BaseException` | same | 1 failed |
| F14 | Any `OSError` reading the file is a usage error | `except FileNotFoundError` (a directory then raises) | `test_missing_file_or_directory_is_usage_error_without_path__PLG_269` | 1 failed |
| F15 | A UTF-16 file with a byte-order mark is decoded as UTF-16 | `if False:` on the branch | `test_utf16_file_with_byte_order_mark_is_read__PLG_269` | 1 failed |
| F16 | `path_glob` matched against the path as typed | `path=None` | `test_allowlist_path_glob_matches_the_path_as_typed__PLG_269` | 1 failed |
| F17 | Configuration notices printed (not under `--quiet`) | `if False:` on the notice loop | `test_unreadable_configuration_holds_the_allowlist_empty_with_a_notice__PLG_269` | 1 failed |
| F18 | A configuration that cannot be read (CFG-113) is an error, not the bundled defaults | the `RagError` branch falls back to `load_rules()` | `test_unknown_data_home_refuses_without_the_allowlist__PLG_269` | 1 failed |
| F19 | `secret.entropy` is a rule in force (`rules_in_force`) | the entropy line removed | `test_rules_option_selects_rules_in_force__PLG_269` | 1 failed |
| F20 | `secrets test` is on the production command line | `main`'s `local_commands` default `()` | `test_production_command_line_has_secrets_test__PLG_269` | 1 failed |
| F21 | Help's first line names the owner requirement (PLG-325) | `leaf.title_line = local.title` removed | same | 1 failed |
| F22 | STO-348: no other `set_authorizer` call in `src/` | `conn.set_authorizer(None)` appended to `storage/registry.py` | `test_only_write_watch_calls_set_authorizer__STO_348` | 1 failed |
| F23 | STO-348: inside `_WriteWatch` only its own callback | the re-install's argument `None` | same | 1 failed |

A first form of F20 (the default of `build_parser`'s `local_commands`) passed: `main` passes its
own default to the parser, so the parser's default is not the production path. The fault was
moved to `main`, where it fails; the parser default stays for callers that build a parser alone.

### Error classes at the boundary this task adds

| Error | Class | Test |
|---|---|---|
| `OSError` reading the named file (missing, a directory, refused) | usage error `PLG_USAGE`, exit 2, path not echoed | `test_missing_file_or_directory_is_usage_error_without_path__PLG_269` (a real `FileNotFoundError` and the real error of reading a directory) |
| A `--rules` name that is no rule in force | usage error, exit 2, name not echoed | the two `--rules` tests |
| `RagError` from the configuration service (data home unknown, CFG-113) | that error, exit 1 (`CFG_FILE_INVALID`, not retryable) | `test_unknown_data_home_refuses_without_the_allowlist__PLG_269` (a real unparseable default `config.toml`) |
| Any `Exception` from `scan` | `ING_SCAN_FAILED`, exit 1, `cause: <type>` | `test_scan_failure_is_scan_failed_error_naming_its_type__PLG_269`. The real scan has no input that makes it fail, so a `RecursionError` from a monkeypatched `scan` stands in |
| `BaseException` that is not an `Exception` (Ctrl-C) | propagates (`entry` maps it to 130) | same test, `KeyboardInterrupt` |
| A user file that does not parse | not an error: every `ingest.secrets.*` key is held (CFG-116), the allow-list is empty, more is shown, `CFG_FILE_INVALID` notice | `test_unreadable_configuration_holds_the_allowlist_empty_with_a_notice__PLG_269` |

## STO-348's scan: limits

Listed in `authorizer_uses`'s docstring, each with an assertion in
`test_scan_known_limits__STO_348`:

1. A name built at run time (`getattr(conn, "set_" + "authorizer")`) is not seen.
2. The scan checks the argument's text, not its value: `_WriteWatch` rebinding
   `self._authorize` before its call passes.

Scope, not a limit: code outside `src/` (the tests call `set_authorizer` on their own
connections in `tests/storage/test_embeddings.py` and `test_reembed_marks.py`); STO-348 names a
scan of `src/`. The forms the scan does refuse (a kept reference, a literal name for `getattr`
or `operator.methodcaller`, an unbound `Connection.set_authorizer`, a bare imported name, a
keyword or second argument, the class name `_WriteWatch` in another file) are in
`test_forms_the_scan_refuses__STO_348`. The planted copy holds the `storage` subpackage only
(where the watch lives), so the test parses the tree once more on fewer files (0.18 s locally).

## Commands run (Python 3.13.18 unless stated)

| Command | Result |
|---|---|
| `uv run pytest -n 0 -p no:randomly tests/cli/test_secrets_test.py tests/storage/test_authorizer_scan.py` | 17 passed |
| `uv run pytest --suite interfaces --suite storage-core -q` | 1093 passed (after the placement change; before it, 1 failed: `test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912` on the new import, as expected) |
| `uv run pytest -q` (full parallel run) | 3016 passed |
| `uv run pytest --serial -q` | 9 passed |
| `uv run --isolated --python 3.12 pytest tests/cli tests/security tests/storage/test_authorizer_scan.py -q` | 326 passed |
| `uv run ruff check` and `uv run ruff format --check` on this task's files | all passed |
| `uv run ruff check` (whole tree) | 1 error, `I001` in `tests/support/parse_pool_parent.py`: another wave-4 task's new file, not touched here |
| `uv run ruff format --check` (whole tree) | 332 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` | passed (run after this report was written) |

## Deviations and assumptions

| # | What | Spec text it reads |
|---|---|---|
| 1 | Two files outside the plan's list: `cli/main.py` (dispatch) and `security/secrets.py` (`rules_in_force`); reasons in "Files" | Plan, File structure, Task 33 |
| 2 | The corpus-independent rule set is the bundled rules plus the `ingest.secrets.*` keys of the user layer (`config.toml` of the data home) read through `ConfigService`; no corpus layer, no project layer. `ingest.secrets.mode` is not read: the command always shows | PLG-269: "the corpus-independent rule set and the allow-list from configuration" |
| 3 | `--rules <name>` selects rules in force by id, repeated or comma-separated; a name not in force (unknown, or disabled in configuration) is `PLG_USAGE` | Spec 11 section 11.3: `secrets test <file> [--rules <name>]...`; nothing states the meaning (Spec questions, 1) |
| 4 | Output: one line per finding `<rule>  line <n>  <masked line>` in text order (a token found by two rules shows twice), then `secrets found: <n>` and SEC-066's sentence. `--json`: `{"findings": [{"rule", "line", "text"}], "secrets_found", "summary", "note", "notices"}`. Exit 0 with or without findings | PLG-269 "prints for each finding the rule, the line and the masked text"; PLG-310 "Commands with no tool use the same two shapes"; PLG-300 |
| 5 | The masked line is the whole line, masked with every finding of the file, so no part of any finding prints; control, format, surrogate and line- or paragraph-separator characters but tab are shown as `<U+XXXX>` at a terminal and in a pipe alike | SEC-194's rule for document text on a screen; PLG-312's envelope is P6's (Spec questions, 2) |
| 6 | The file is read as UTF-8 (byte-order mark dropped) or as UTF-16 when it starts with a UTF-16 byte-order mark, undecodable bytes as U+FFFD; no parser runs, so a PDF or Office file is scanned as its bytes. `ingest/decode.py` is not used: the CLI imports no `ingest` module (`test_placement.py`) | PLG-269 "runs `scan` on one file"; SEC-066 "for tuning the allow-list without ingesting" (Spec questions, 3) |
| 7 | An allow-list `path_glob` is matched against the path as typed with `/` separators, so `docs/*` matches `docs/a.md` typed from the corpus root and not an absolute path | SEC-063; `scan`'s `path` docstring |
| 8 | A missing, directory or unreadable file is `PLG_USAGE` (exit 2) with no path in the message, as an unreadable `--x-file` is (PLG-204). No new error code: a new code needs a spec row | PLG-204, PLG-311 ("A message holds no ... path") |
| 9 | A scan failure is `ING_SCAN_FAILED` (exit 1) with `cause: <exception type>`, the code ING-094 uses and whose hint already sends the person to `retrellys secrets test` | Plan, Error boundaries, "Secret scan (ING-094)" |
| 10 | No file-size limit is applied; the file is read whole. The person names the file at their own terminal | PLG-269 states none |
| 11 | CFG-117's refusal of `secrets test` while an ingest security key is held is not built: the phase map places it in P3 (CH-084). Until then a held key reads its held value (an empty allow-list), which shows more, never less | Phase map, P3 "From P1" |

## Spec questions

1. **`--rules <name>`** (spec 11 section 11.3) has no stated meaning. Read here as "run only
   these rule ids", the reading that serves "tuning the allow-list". If it was meant as a named
   rule set (for example a corpus's), spec 11 should say so.
2. **PLG-312's envelope for `secrets test`'s masked lines**: the lines are document-derived
   text. P6 builds the envelope for the CLI; until then this command escapes controls as SEC-194
   says. P6's planning should decide whether this command's output is wrapped in a pipe.
3. **Formats that need a parser**: PLG-269 says "runs `scan` on one file". Scanning a PDF or a
   Word file as its parsed text would need the parser pool in the CLI process. Read here as the
   file's text; a person tuning the allow-list for such a file sees no findings in compressed
   streams.

## Observations outside this task

- `tests/cli/test_placement.py::test_conformance_parts_placed_by_milestone__PLG_912` reads
  `command.name for command in PRODUCTION_COMMANDS`, but `CommandSpec` has no `name` field. It
  passes only because `PRODUCTION_COMMANDS` is empty; the first production tool command will
  raise `AttributeError` there, and `approve`, `privacy` (PART_COMMANDS) will be local commands,
  which that set does not read. Not changed here (not this task's clause).
- `uv run ruff check` fails on `tests/support/parse_pool_parent.py` (`I001`), a new file of
  another wave-4 task.

## CH rows proposed

None: no plan, spec or kickoff text was changed.

## Not completed

Nothing in the task. The STO-348 cost clause (at most 10 % of a bulk keyword write) is P7's, as
the carry-forward row states.
