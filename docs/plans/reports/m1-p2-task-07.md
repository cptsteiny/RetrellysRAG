# M1 P2 Task 7: Redaction

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 7 (Interfaces, `security/redact.py`).
Review unit U7. Wave 3, run beside Tasks 12, 13 and 36 in the shared tree.

## Handed-over items

None was handed over for this task beyond the dispatch's guard list, answered row by row in
"Guards and planted faults".

## Files

Created: `src/retrellysrag/security/redact.py`, `tests/security/test_redact.py`.

Changed (logging set-up regions only):

| File | Change |
|---|---|
| `src/retrellysrag/cli/main.py` | `setup_logging()` installs the filter on the root and `retrellysrag` loggers; `entry()` calls it first; the `--debug` handler of `_debug_logging` carries its own `RedactFilter`, so `main` called without `entry` (tests, embedders) still redacts |
| `src/retrellysrag/storage/worker.py` | `setup_logging()` holds the `basicConfig` that `main` had and installs the filter on the root and `retrellysrag` loggers; `main` calls it where `basicConfig` stood |
| `src/retrellysrag/mcp/server.py` | `setup_logging()` installs the filter on the root and `retrellysrag` loggers; `main` calls it after the settings resolve, before the engine is built |
| `tests/cli/test_placement.py` | Not in the dispatch's list. `test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912` allows `cli/` to import only the M0 skeleton packages; `security` is added to `ALLOWED_PACKAGES`, with a comment naming SEC-082. Without it the CLI cannot install redaction (see Deviation 3) |

`security/redact.py` exports `register_credential`, `redact`, `RedactFilter`,
`install_redaction` and `redact_url` with the signatures of the plan's Interfaces; nothing else
public. The module-level registry is `_REGISTRY` (a `_Registry`); tests replace it through
`monkeypatch` and assert it is put back.

## How it works

- `register_credential(value)` stores the plain value, `quote(value, safe="")` and
  `quote_plus(value, safe="")`, and three base64 "cores": for each alignment of the value after
  a prefix (0, 1 or 2 bytes mod 3), the base64 characters whose bits come from the value alone.
  Any standard base64 text that encodes `prefix + value`, so `base64(user:key)` for every user
  name, holds one of them; `redact` then masks the whole base64 run around the match (padding
  included). A core shorter than 8 characters `[CAL]` is not used: a value of 7 bytes or more
  gets all three alignments, a shorter one fewer or none (its plain and URL-encoded forms stay). An empty value registers nothing.
- `redact(message)`: registered forms, then `redact_url` on each `scheme://...` run in the text,
  then `mask_text` (Task 4's bundled rules, SEC-080).
- `RedactFilter.filter` rewrites the record in place and never drops it: `msg` becomes
  `redact(record.getMessage())` and `args` `None`, so `%s` and `%r` arguments and a `repr` of a
  mapping are covered; when the record has `exc_info` and no `exc_text`, it formats the
  exception (a plain `logging.Formatter().formatException`) and stores it redacted; an
  `exc_text` set by an earlier handler is redacted too; `stack_info` is redacted. A record
  whose arguments do not fit its message (`msg % args` raises) is not raised into the caller:
  its `msg` and `repr(args)` are redacted as one text, since logging's own error report would
  otherwise print the arguments raw.
- `install_redaction(logger)` puts one shared `RedactFilter` on every handler of the logger, on
  `logging.lastResort`, and wraps the logger's `addHandler` (an instance attribute) so every
  handler added later gets it. Calling it again adds nothing. Known limit, in the docstring: a
  handler a library adds to its own logger (not the root or a logger passed in) carries no
  filter.
- `redact_url(url)` works on the text as written: the fragment, query and authority are split
  by hand (no `urlunsplit`, which would normalise), user-info becomes `***@host`, and each query
  parameter whose name, `unquote_plus`-decoded and compared case-insensitively, is one of
  SEC-083's ten names or starts `x-amz-`, keeps its name with the value `***`. An empty value is
  left empty. The path, other parameters, their order and encoding and the fragment are kept.

## Requirements covered by passing tests

| Test (`tests/security/test_redact.py`) | Requirement |
|---|---|
| `test_registered_key_absent_from_message_exception_and_repr__SEC_082` | SEC-082 (message, `%s` argument, exception with `exc_info`, `repr` of a dict; plain, URL-encoded and `base64(user:key)`; root, `retrellysrag.storage.jobs`, `urllib3`; a handler added after `install_redaction`; a Task 4 rule match) |
| `test_exception_text_already_formatted_by_an_earlier_handler_is_redacted__SEC_082` | SEC-082 (exception) |
| `test_stack_info_is_redacted__SEC_082` | SEC-082 |
| `test_record_whose_arguments_do_not_fit_is_redacted_not_raised__SEC_082` | SEC-082 |
| `test_record_with_no_handler_reaches_last_resort_redacted__SEC_082` | SEC-082 ("every log handler") |
| `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` | SEC-082 (three base64 alignments under four user names, `quote_plus`, two keys in one base64 run, a rule match, an empty value) |
| `test_cli_debug_handler_redacts_without_entry__SEC_082` | SEC-082 |
| `test_every_entry_point_installs_the_filter__SEC_082` | SEC-082 (each set-up alone leaves exactly one `RedactFilter` on every handler of the root and `retrellysrag` loggers, a handler added later and `logging.lastResort`; `entry()`, the worker's `main` and the server's `main` each call their set-up before their next step) |
| `test_url_in_a_log_message_passes_through_redact_url__SEC_083` | SEC-083 ("log") |
| `test_redact_url_masks_named_parameters_and_userinfo__SEC_083` | SEC-083 (each of the ten names, two `X-Amz-` parameters, an upper-case name, a percent-encoded name, `user:pw@` and a user-only user-info; other parameters, path, port, fragment and order kept; a URL with nothing to mask and an `@` in the path unchanged) |

Ten tests, none marked: no child process, the file runs in 0.24 s (`-n 0`). Global logging
state is restored: the `logging_state` fixture snapshots the root, `retrellysrag`,
`retrellysrag.storage.jobs` and `urllib3` loggers (handlers, level, `propagate`, the
`addHandler` wrapper) and the filters of every handler on them and of `logging.lastResort`,
puts them back at teardown and asserts each; the `registry` fixture asserts `_REGISTRY` is the
original after `monkeypatch.undo()`. Two tests take pytest's own handlers off the root for the
block they log in and put them back (`_root_handlers_set_aside`), because the filter rewrites
records in place: a filtered pytest handler that runs first would hide a later handler without
the filter (this is how faults F1, F3 and F4 first survived; see below).

## Red run

The tests were written first, against a stub `redact.py` whose functions did nothing
(`redact` and `redact_url` returned their input, the filter passed records through,
`install_redaction` did nothing) and with `setup_logging()` in each entry module holding only
the behaviour before the change (the worker's `basicConfig`; nothing in the CLI and server),
not yet called by `entry` or the server's `main`. So the red run fails on behaviour, not on a
missing name. `uv run pytest tests/security/test_redact.py -n 0 -p no:randomly -q -rf`
(exit 1; generated key values shown as `<key>`):

```
E       AssertionError: ['retrellysrag.storage.jobs/base64(user:key)/argument: base64(user:key)', ...]
E         Left contains 36 more items, first extra item: ...
E       AssertionError: assert '<key>' not in 'failed\nTra...'        (exception text, earlier handler)
E       AssertionError: assert '<key>' not in 'here\nStack...'        (stack_info)
E           TypeError: not enough arguments for format string          (arguments that do not fit)
E       AssertionError: assert '<key>' not in 'lonely <key>\n'        (lastResort)
E           AssertionError: u
E           assert '<base64>' not in 'Basic <base64>'                  (base64 of u:key)
E       AssertionError: assert '<sig>' not in 'fetched htt...in 3 ms' (URL in a log message)
E                   AssertionError: cli: root <_LiveLoggingNullHandler (NOTSET)>
E                   assert 0 == 1                                      (entry-point set-up)
E           AssertionError: token
E           assert '<value>' not in 'https://exa...lang=en#part'      (redact_url)
FAILED tests/security/test_redact.py::test_registered_key_absent_from_message_exception_and_repr__SEC_082
FAILED tests/security/test_redact.py::test_exception_text_already_formatted_by_an_earlier_handler_is_redacted__SEC_082
FAILED tests/security/test_redact.py::test_stack_info_is_redacted__SEC_082 - ...
FAILED tests/security/test_redact.py::test_record_whose_arguments_do_not_fit_is_redacted_not_raised__SEC_082
FAILED tests/security/test_redact.py::test_record_with_no_handler_reaches_last_resort_redacted__SEC_082
FAILED tests/security/test_redact.py::test_redact_masks_each_registered_form_and_rule_matches__SEC_082
FAILED tests/security/test_redact.py::test_url_in_a_log_message_passes_through_redact_url__SEC_083
FAILED tests/security/test_redact.py::test_every_entry_point_installs_the_filter__SEC_082
FAILED tests/security/test_redact.py::test_redact_url_masks_named_parameters_and_userinfo__SEC_083
9 failed in 0.33s
```

`test_cli_debug_handler_redacts_without_entry__SEC_082` and the two-keys case of
`test_redact_masks_each_registered_form_and_rule_matches__SEC_082` were added after the code
(for the `--debug` filter and the span merge); each is shown to fail on its planted fault
(F23, F13). The set-aside of pytest's handlers and the per-set-up strip in the entry-point test
were added after the first fault run, when F1, F3, F4, F25 and F27 survived; the second run
below fails on all of them.

## Green run

`uv run pytest tests/security/test_redact.py -n 0 -p no:randomly -q`: 10 passed in 0.24 s, exit
0. On Python 3.12 (`uv run --isolated --python 3.12 pytest tests/security/test_redact.py
tests/cli/test_placement.py -n 0 -q`): 13 passed, exit 0.

## Guards and planted faults

Every fault was run in a scratch worktree at `HEAD` (`git worktree add --detach <dir> HEAD`)
with the new and changed files copied in, one fault at a time, each restored before the next:
`PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0
-q --timeout 120 tests/security/test_redact.py::<test>`. The baseline in the worktree passed (10
passed). The worktree was removed afterwards (`git worktree remove --force <dir>`). Second and
final run: every fault below fails its test (exit 1).

| # | Guard (named race or failure) | Planted fault in `src/` | Test that fails | Result |
|---|---|---|---|---|
| F1 | A handler added after `install_redaction` | the `addHandler` wrapper drops `_guard(hdlr)` | `..._message_exception_and_repr__SEC_082` | failed: leaks listed for every logger and kind |
| F2 | Arguments | `record.msg = redact(str(record.msg))`, `record.args = None` removed (msg only, args kept; two lines) | same | failed: `argument` leaks |
| F3 | `repr` of an argument | message built from `redact` of `str` arguments only (one line) | same | failed: `repr` leaks only |
| F4 | `exc_text` formatted by the filter | `if record.exc_info and not record.exc_text:` made `if False:` | same | failed: `exception` leaks |
| F5 | `exc_text` set by an earlier handler | `record.exc_text = redact(...)` made `pass` | same, and `test_exception_text_already_formatted_by_an_earlier_handler_is_redacted__SEC_082` | failed (2) |
| F6 | URL-encoded form | the `quote` and `quote_plus` forms removed from the registry | `..._and_repr__SEC_082`, `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` | failed (2) |
| F7 | `base64(user:key)` form | `cores` made an empty set | same two | failed (2) |
| F7b | `base64(user:key)` at every alignment | `for offset in range(3)` made `range(1)` | same two | failed (2) |
| F8 | Filter on handlers, so child and third-party records are covered | `_guard` a no-op and `install_redaction` adds the filter to the logger (two lines) | `..._and_repr__SEC_082` | failed: `retrellysrag.storage.jobs` and `urllib3` leaks |
| F9 | `logging.lastResort` | its `_guard` removed | `test_record_with_no_handler_reaches_last_resort_redacted__SEC_082`, `test_every_entry_point_installs_the_filter__SEC_082` | failed (2) |
| F10 | Arguments that do not fit | `except Exception` made `except ZeroDivisionError` | `test_record_whose_arguments_do_not_fit_is_redacted_not_raised__SEC_082` | failed: `TypeError: not enough arguments for format string` raised into the caller |
| F11 | `stack_info` | its redaction made `pass` | `test_stack_info_is_redacted__SEC_082` | failed |
| F12 | Rule matches (Task 4's rules) | `redact` returns without `mask_text` | `..._and_repr__SEC_082`, `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` | failed (2) |
| F13 | Overlapping base64 spans merged | `start = max(start, last)` removed | `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` | failed |
| F14 | A URL inside a log message | the `_URL_IN_TEXT.sub(...)` line removed | `test_url_in_a_log_message_passes_through_redact_url__SEC_083` | failed |
| F15 | User-info | the user-info branch made `if False:` | `test_redact_url_masks_named_parameters_and_userinfo__SEC_083` | failed |
| F16 | Names compared case-insensitively | `.lower()` removed | same | failed |
| F17 | `X-Amz-` prefix | `or name.startswith(_AMZ_PREFIX)` removed | same | failed |
| F18 | Percent-encoded name | `unquote_plus` removed | same | failed |
| F19 | Each named parameter | `"sig"` removed from the set | same | failed |
| F20 | One filter per handler | `_guard` appends without checking | `test_every_entry_point_installs_the_filter__SEC_082` | failed: `assert 2 == 1` |
| F21 | `entry()` calls the set-up | `setup_logging()` removed from `entry` | same | failed |
| F22 | CLI set-up covers `retrellysrag` | only the root installed | same | failed |
| F23 | `--debug` handler redacts without `entry` | its `addFilter(RedactFilter())` removed | `test_cli_debug_handler_redacts_without_entry__SEC_082` | failed |
| F24 | Worker `main` calls the set-up | `setup_logging()` removed from `main` | `test_every_entry_point_installs_the_filter__SEC_082` | failed: the next step (`raise_open_file_limit`) ran |
| F25 | Worker set-up installs | its `install_redaction` loop removed | same | failed: `worker: root <_LiveLoggingNullHandler (NOTSET)>`, `0 == 1` |
| F26 | Server `main` calls the set-up | `setup_logging()` removed from `main` | same | failed |
| F27 | Server set-up installs | its `install_redaction` loop removed | same | failed |

First fault run, recorded: F1, F3, F4, F25 and F27 passed (exit 0). F1, F3 and F4 survived
because pytest's handlers sat before the capturing handler on the root, got the filter at
install, and rewrote the shared record first; F25 and F27 because the CLI's set-up ran first in
the same loop and left the filters in place. F24 failed only by the 120 s timeout (the worker
loop ran). The test changes named under "Red run" fixed all three; the second run fails on
each, F24 at once.

No guard was added for the `_WRAPPED` check (a second `install_redaction` does not wrap
`addHandler` twice): wrapping twice changes no output, since `_guard` checks for an existing
filter; it saves a call per added handler.

## Commands

| Command | Result |
|---|---|
| `uv run pytest tests/security/test_redact.py -n 0 -p no:randomly -q` | 10 passed, exit 0 |
| `uv run pytest --suite pipeline --suite interfaces --suite storage-process -q` (first run) | 2 failed, 994 passed, 1 error: `tests/cli/test_placement.py::test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912` (mine, see Deviation 3), and `tests/storage/test_lease_start_checks.py::test_checks_wait_for_the_os_lock__STO_115__STO_116` (`Coverage.__init__() got an unexpected keyword argument 'marked'`, from Task 36's half-written `storage/embeddings.py`) and a collection error in `tests/ingest/test_roots.py` (Task 12's in-progress file); neither is in a file of mine |
| the same, after the `test_placement.py` change and with the other wave-3 files settled | 1034 passed, exit 0 |
| `uv run pytest -q` (Python 3.13.18) | 2821 passed in 86 s, exit 0 |
| `uv run pytest --serial -q` | 9 passed, 2824 deselected, exit 0 |
| `uv run --isolated --python 3.12 pytest tests/security/test_redact.py tests/cli/test_placement.py -n 0 -q` | 13 passed, exit 0 |
| `uv run ruff check` and `uv run ruff format --check` on the six files | all checks passed; 6 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | 167 passed, exit 0 |

Other agents worked in the tree throughout; the full-suite results are of the tree as it stood
at each run.

## Deviations and assumptions

1. **MCP set-up in `mcp/server.py`, not `mcp/__main__.py`.** The plan's file table names
   `mcp/__main__.py`; the dispatch allows either. `tests/support/mcp_entry.py` and any other
   launcher call `server.main` directly, so a set-up in `__main__.py` would miss them. It runs
   after the settings resolve: the in-process tests of `main` that end in a usage error
   (`tests/api/test_server.py`) never reach it and change no global logging state.
2. **The CLI installs in `entry()`, not in `main()`.** `main` is called in process by many
   tests (`tests/support/cli_entry.py`); installing there would leave filters on pytest's
   session handlers and wrap the root's `addHandler` for the rest of a worker's run. `entry` is
   the console script; the `--debug` handler carries its own filter so `main` alone still
   redacts what `--debug` prints.
3. **`tests/cli/test_placement.py` changed** (not in the dispatch's file list): PLG-912's
   placement test lists the packages `cli/` may import; `security` is added. Spec 11, PLG-912:
   "the M0 parts need only the CLI skeleton". The import is M1's SEC-082, which spec 15 says
   applies to "every log handler"; the other choice, importing `redact` through another
   package, would hide the dependency from the test. The coordinator may prefer a different
   reading of PLG-912.
4. **No `basicConfig` added to the CLI or the server.** Before this task neither set a handler,
   so warnings went to `logging.lastResort` (standard error). The filter now sits on
   `lastResort`, which keeps that output and redacts it, rather than adding a handler with a
   new format. The worker keeps its `basicConfig`.
5. **`redact` also applies `redact_url` to URLs in the text.** The plan's Interfaces describe
   `redact` as credentials and rule matches. SEC-083: "URLs shown in any tool result, log,
   audit row or run report pass through `redact_url`"; the filter is the one place that sees
   every log line, so `redact` does it there. A URL is found by `scheme://` followed by
   characters other than space, quotes and angle brackets.
6. **`redact_url` compares names case-insensitively and decodes them** (`Signature`,
   `api%5Fkey`). SEC-083 lists lower-case names and "starting `X-Amz-`"; AWS and CloudFront
   send `X-Amz-Signature` and `Signature`, so an exact-case match would miss real ones.
   User-info is replaced as a whole (`***@host`), user name included ("any user-info").
7. **base64 matched under any prefix.** SEC-082 says "base64 of `user:key`"; the plugin will
   not always know the user name where it registers a key, so `register_credential` takes the
   value alone (the plan's signature) and matches its base64 at all three alignments. The
   enclosing base64 run is masked whole, so a few bits at the edges of the key are not left
   readable. A value under 7 bytes loses one or more alignments (core under 8 characters
   `[CAL]`).
8. **Mask character.** Credentials are masked with `*` per character, as `mask_text` does;
   `redact_url` uses `***` (length not kept, as URLs in logs need no offsets).
9. **Exception text** is formatted with a plain `logging.Formatter().formatException`; a
   handler whose formatter overrides `formatException` gets the standard form instead.
   `exc_info` is kept on the record, so a handler that reads `exc_info` itself rather than
   `exc_text` is not covered; the standard `Formatter` reads `exc_text` when set.

## Open points

1. Nothing calls `register_credential` yet: the process loads no provider key before M4
   (spec 09). The task that loads a credential calls it; there is no test of that call here.
2. `redact_url` does not mask parameters in a fragment (`#access_token=...`, the OAuth implicit
   form); SEC-083 names query parameters only.
3. A handler a third-party library adds to its own logger carries no filter (the docstring's
   known limit). A per-logger wrapper can only cover loggers passed to `install_redaction`.

## Proposed CH row

None: no plan, spec or kickoff text was changed.
