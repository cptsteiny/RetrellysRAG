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

## FB-U7

Fix batch for review U7 (`docs/plans/reviews/m1-p2-u7-redaction.md`): U7-F1 to U7-F5, and
U7-F6 after the owner widened SEC-083 (the coordinator changes the spec 15 text, CH-088; this
batch edits no spec). Nothing committed.

### What changed

| Finding | Change | Test |
|---|---|---|
| U7-F1 | `install_redaction` now also wraps the process's log record factory once (`_install_factory`; the wrapper is marked and keeps the factory it wraps as `__wrapped__`). Every record is rewritten as it is made by the same `_scrub` the filter uses: message with arguments, `args` cleared, `exc_text` formatted and redacted, `exc_info` cleared, `stack_info` redacted. The per-handler filters stay as the second guard. The three `setup_logging()`s already call `install_redaction`, so their code is unchanged. Open point 3 and Deviation 9 of this report no longer hold: a library's own handler and a handler that renders `exc_info` itself are covered | `test_handler_a_library_puts_on_its_own_logger_never_writes_a_key__SEC_082` (after each of the three set-ups: a handler on a non-propagating third-party logger, and the real `StreamHandler` that importing `huggingface_hub.utils.logging` adds, its stream pointed at a buffer; message, `%s` argument, exception); `test_handler_that_renders_exc_info_itself_writes_no_key__SEC_082`; `test_every_entry_point_installs_the_filter__SEC_082` now asserts one factory wrapper after each set-up and after a second call |
| U7-F2 | The three in-process `entry()` tests stub `setup_logging` with `monkeypatch`. Guard: an autouse fixture `_logging_state_guard` in `tests/conftest.py` snapshots the record factory, `logging.lastResort`, the filters of the root's handlers and of `lastResort`, and whether the root and `retrellysrag` loggers carry an `addHandler` instance attribute; a test that leaves any changed errors at teardown, and the state is put back | the guard itself; the red run below |
| U7-F3 | `_message_text`: when `getMessage()` raises, the `msg`/`args` text fallback is tried; when that raises too (a `repr` or `str` that raises), the text is the template (or the message object's type name) and `[message not printable: <error class>]`, never the argument | `test_log_argument_that_cannot_be_printed_does_not_raise_into_the_caller__SEC_082` (filter alone, then with the factory; `%r` argument and a message object whose `str` raises); `test_handler_error_still_goes_to_handle_error__SEC_082` |
| U7-F4 | `redact_url`: when the authority as parsed holds no `@`, `user:` follows `//`, and an `@` later in the URL has something other than a port number before it, everything up to the last `@` is user-info and becomes `***` | `test_redact_url_masks_userinfo_whose_password_holds_a_delimiter__SEC_083` (`/`, `?`, `#`; `redact_url` and `redact`; four URLs with no user-info unchanged) |
| U7-F5 | none in `src/` | `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` registers a key with a space and asserts its `quote_plus` form (`+` for the space) is masked |
| U7-F6 | `redact_url` masks named parameters in the fragment as in the query (`_mask_params`), names starting `X-Goog-` as well as `X-Amz-`, and `client_secret` and `refresh_token`; names compared without regard to case as before | `test_redact_url_masks_fragment_goog_and_oauth_parameters__SEC_083` |
| PLG-912 note | `tests/cli/test_placement.py`: `ALLOWED_PACKAGES` is the M0 skeleton again; `ALLOWED_MODULES = {"retrellysrag.security.redact"}` admits that one module | `test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912` |

Files: `src/retrellysrag/security/redact.py`, `tests/security/test_redact.py`,
`tests/cli/test_output.py`, `tests/cli/test_approval.py`, `tests/cli/test_placement.py`,
`tests/conftest.py` (not in the dispatch's list: see Deviations). The `setup_logging` regions
of `cli/main.py`, `storage/worker.py` and `mcp/server.py` needed no change.

### Error classes at the new boundary (the record factory)

| Error | Class | Test |
|---|---|---|
| `msg % args` raises (arguments do not fit) | absorbed: the record is written with template and arguments as text, redacted | `test_record_whose_arguments_do_not_fit_is_redacted_not_raised__SEC_082` (now runs through the factory too) |
| `repr`/`str` of an argument or of the message raises | absorbed: fixed text naming the error class | `test_log_argument_that_cannot_be_printed_does_not_raise_into_the_caller__SEC_082` |
| A handler's own write fails | unchanged: the handler's `handleError` | `test_handler_error_still_goes_to_handle_error__SEC_082` |

### Red runs (before the `src/` change)

`uv run pytest -n 0 -p no:randomly tests/security/test_redact.py`, new tests on the previous
`redact.py`: 4 failed, 10 passed.

- `test_every_entry_point_installs_the_filter__SEC_082`: `AssertionError: cli`, `assert 0 == 1` (no factory wrapper).
- `test_handler_a_library_puts_on_its_own_logger_never_writes_a_key__SEC_082`: `AssertionError: ['cli/redact-test-library/base64(user:key)/argument: base64(user:key)', ...]`, the key's forms written raw.
- `test_log_argument_that_cannot_be_printed_does_not_raise_into_the_caller__SEC_082`: `RuntimeError: repr failed near <key>` raised out of `lg.warning`.
- `test_redact_url_masks_userinfo_whose_password_holds_a_delimiter__SEC_083`: `AssertionError: ('/', 'https://deploy:<left>/<right>@example.invalid/repo.git?ref=main')`.

U7-F6, on the code before the F6 change: `test_redact_url_masks_fragment_goog_and_oauth_parameters__SEC_083`
failed (`assert 'https://app....arer&state=s1' == ...`, fragment kept raw); an interpreter
probe of the same code showed each new case unmasked on its own: `#access_token=`,
`X-Goog-Signature`, `client_secret`, `refresh_token`, `Refresh_Token`.

U7-F2 guard, with the three CLI tests not yet stubbed:
`uv run pytest -n 0 -p no:randomly tests/cli/test_output.py tests/cli/test_approval.py -k "entry_raises or interrupt_outside"`:
2 passed, 2 errors, each `Failed: the test left the logging set-up changed: the log record
factory; the filters of <_LiveLoggingNullHandler ...>; ...; the addHandler of logger 'root';
the addHandler of logger 'retrellysrag'`.

The new `test_handler_that_renders_exc_info_itself_writes_no_key__SEC_082` and
`test_handler_error_still_goes_to_handle_error__SEC_082` were written after the factory; their
power is shown by the planted faults below.

### Planted faults

Each in a scratch worktree at HEAD with this batch's files copied in, one one-line change to
`src/` at a time, run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/security/test_redact.py`.
Baseline in the worktree: 16 passed. The worktree was removed afterwards.

| # | Fault | Result |
|---|---|---|
| M1 | `install_redaction` does not call `_install_factory()` | 3 failed: entry-point, library-handler, own-`exc_info` tests |
| M2 | `_scrub` keeps `record.exc_info` | 1 failed: `test_handler_that_renders_exc_info_itself_writes_no_key__SEC_082` |
| M3 | `_install_factory` without its already-wrapped check | 1 failed: `test_every_entry_point_installs_the_filter__SEC_082` (two wrappers) |
| M4 | the second fallback of `_message_text` unguarded | 1 failed: `test_log_argument_that_cannot_be_printed_does_not_raise_into_the_caller__SEC_082` (`RuntimeError`) |
| M5 | `RedactFilter.filter` returns `False` | 8 failed, `test_handler_error_still_goes_to_handle_error__SEC_082` among them |
| M6 | the factory sets `msg = redact(str(msg))`, `args = None` instead of `_scrub` | 5 failed, `test_handler_error_still_goes_to_handle_error__SEC_082` among them |
| M7 | the loose user-info replacement skipped (`pass`) | 1 failed: `test_redact_url_masks_userinfo_whose_password_holds_a_delimiter__SEC_083` |
| M8 | the `quote_plus` form line deleted from `_Registry.add` | 1 failed: `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` (the review's run of the old test on this fault: 10 passed) |
| M9 | the fragment not passed through `_mask_params` | 1 failed: the fragment/Goog/OAuth test |
| M10 | `_PREFIXES` without `x-goog-` | 1 failed: the same |
| M11 | `client_secret` removed from the names | 1 failed: the same |
| M12 | `refresh_token` removed from the names | 1 failed: the same |
| M13 | `cli/main.py` also imports `retrellysrag.security.secrets` | HEAD's `test_placement.py`: 1 passed; the new one: 1 failed (`assert 'security' in {...}`); the new one without the fault: 1 passed |

### Runs (Python 3.13 unless stated)

| Command | Result |
|---|---|
| `uv run pytest --suite pipeline --suite interfaces --suite storage-process` (before U7-F6 and the last two tests) | 1090 passed |
| `uv run pytest -n 0 -p no:randomly tests/security/test_redact.py` | 16 passed |
| `uv run pytest -n 0 -p no:randomly tests/cli` | 67 passed, 4 deselected |
| `uv run ruff check` / `uv run ruff format --check` | all checks passed / 323 files already formatted |
| `uv run pytest` | 2 failed, 2882 passed. Neither is from this batch: `tests/docs/test_publishable.py::test_tracked_files_are_publishable__RDM_226` flags `docs/plans/reviews/m1-p2-u8-roots.md` (another agent's untracked review file, `user-path`); `tests/docs/test_roadmap_rules.py::test_m0_order_of_work__RDM_210` fails while spec 15 is `in review` for CH-088 (expected, per the coordinator) |
| `uv run pytest --serial` | 9 passed |
| `uv run --isolated --python 3.12 pytest tests/security tests/cli` | 305 passed |

The new tests need no marker: `tests/security/test_redact.py` runs in under 0.5 s.

### Deviations and assumptions

1. **`tests/conftest.py` changed**, outside the dispatch's file list. The dispatch asks for "a
   guard that would catch a future leak if cheap"; only an autouse fixture at the top level
   catches a leak from any test (a future in-process `mcp_server.main` or `worker.main` call
   among them), and its cost is a few attribute reads per test. It imports only `logging`, so
   a planted project that copies the file still works.
2. **`exc_info` is cleared** on every record, by the factory and the filter (the review's
   suggestion). A handler that wants the exception object gets `None`; the standard
   `Formatter` prints `exc_text`. Nothing in `src/` reads `exc_info`.
3. **U7-F3, "logging's own `handleError` behaviour holds"** is read as: the log call returns as
   it does without redaction, and a handler whose write fails still reports through its
   `handleError`. A message that cannot be built is not handed to `handleError`: that path
   prints `msg` and `args` raw to standard error (`Arguments: %s`), the leak the earlier
   unfit-arguments test guards against. The record is written with a fixed text instead.
4. **U7-F4 takes the last `@` in the URL** (the review's text) and treats a non-numeric text
   between `host:` and that `@` as a password. So `https://h:8443/members/@x` becomes
   `https://***@x`, and `https://u:a/b@h/x?mail=c@d` becomes `https://***@d`: over-masked,
   the safe side the review names. A URL whose parsed authority already holds an `@` keeps the
   earlier handling, so `https://u:pw@h/x?mail=a@b` gives `https://***@h/x?mail=a@b`. IPv6
   hosts (`[`) are left alone.
5. **U7-F6 prefix scope.** `X-Goog-` masks every such parameter, `X-Goog-Algorithm` included,
   as `X-Amz-` already did. `id_token`, in the review's suggestion, was not in the owner's
   list and is not added. A fragment that is not parameters (`#intro`, `#/route?tab=2`) is
   unchanged.
6. **Real `huggingface_hub`.** The test imports `huggingface_hub.utils.logging` (no network,
   no download, no file written; about 10 ms). The import adds the library's handler to its
   logger for the rest of that worker, as any import of the library would; the test points the
   handler's stream at a buffer and puts the old stream back. `huggingface_hub` (Apache-2.0)
   is a locked dependency through `tokenizers`; the test imports it without `importorskip`, so
   a lock that drops it fails the test rather than skipping it.
7. **Known limit kept**: a record built without the factory (`LogRecord(...)` directly,
   `logging.makeLogRecord`) is redacted only by the filters; `extra` fields are not redacted
   (the module docstring says so).

### Other callers of the changed code

| Path | Covered by |
|---|---|
| `install_redaction` from the three `setup_logging()`s | `test_every_entry_point_installs_the_filter__SEC_082`, the library-handler test |
| `RedactFilter` on the `--debug` handler (`cli/main.py`) | `test_cli_debug_handler_redacts_without_entry__SEC_082` |
| `redact_url` inside `redact` | the user-info test (both paths); `test_url_in_a_log_message_passes_through_redact_url__SEC_083` |
| In-process `entry()` callers | the three stubs; the conftest guard for any other |
| `tests/security/test_redact.py` fixtures | `logging_state` now restores and asserts the record factory; `_strip_redaction` unwraps it |

### Proposed CH row

None from this batch: no plan, spec or kickoff text was changed (the SEC-083 text is the
coordinator's CH-088).

## FB-U7b

Second fix round on `redact_url`'s user-info rule (SEC-083 as widened by CH-088), for the
re-review of FB-U7 (`docs/plans/reviews/m1-p2-u7-redaction.md`, FB-U7-R1 and FB-U7-R2).
Files: `src/retrellysrag/security/redact.py`, `tests/security/test_redact.py`. Nothing
committed. Other agents worked in the same tree; only the runs listed below were made.

### The invariant and the cases

**Invariant.** For a URL with user-info, no character of the user name or the password
appears in the output, and the host, port, path, query and fragment after the `@` that ends
the user-info are kept. For a URL with no user-info, the output differs from the input only
in masked parameter values. Where the text is ambiguous (a raw delimiter in a password makes
the URL malformed), the rule masks, except where the coordinator accepted the reverse
(a password that is 1 to 5 digits before a raw `/`, `?` or `#` reads as a port).

| # | Case | From | Expected | Test |
|---|---|---|---|---|
| C1 | `user:pw@host`, user alone, empty password | U7 | `***@host...` | `..._holding_an_at_and_a_delimiter__SEC_083` (`plain`, `empty`, the token), `..._named_parameters_and_userinfo__SEC_083` |
| C2 | raw `/`, `?` or `#` in the password, no `@` in it | U7-F4 | masked whole, host kept | `..._password_holds_a_delimiter__SEC_083`; `/ then @`, `/ then @ then /` cases |
| C3 | raw `@` before a raw `/`, `?` or `#` (`deploy:<P>@<ss>/<word9>@example.net`) | R2 | masked whole, host kept | `@ then /`, `@ then ?`, `@ then #` |
| C4 | two `@`-then-`/` pairs in the password | this round | masked whole | `@ then / twice` |
| C5 | raw `/` then raw `@` (`a/b@c`) | this round | masked whole | `/ then @` |
| C6 | no user-info, explicit port, `@` later in path, query or fragment (`http://localhost:4873/@scope/pkg`, `http://localhost:8000/search?q=a@example.com`, `:8443/members/@x`, `:8443/a#to=me@example.org`, port then `/?`, port then `?` or `#` right away, port at the end) | R1 | unchanged | `..._keeps_host_and_port_when_an_at_follows_a_port__SEC_083` |
| C7 | a six-digit password before a raw `/` | this round (pins "1 to 5") | masked | the same |
| C8 | `@` in the path, no port | U7 | unchanged | the U7-F4 test, the R1 test (`http://[::1]/@scope/pkg`), `..._named_parameters_and_userinfo__SEC_083` |
| C9 | IPv6 host with and without port, with and without user-info, `@` later | U7, R1 | unchanged / `***@[::1]:8443/...` | the R1 and R2 tests, the U7-F4 test (`https://[::1]:8443/a`) |
| C10 | valid user-info and a later `@` past the first path segment (`/x?mail=me@example.org`, `:8443/members/@x`, `/a/b@c`) | R2's suggested fix would over-mask | `***@h.example.org<tail>` | the R2 test |
| C11 | URLs inside longer log text, two in one line | U7 | each redacted on its own | the R1 and R2 tests (`redact(...)`), the U7-F4 test |

### The rule (`_userinfo_span`)

Segments are the runs between `/`, `?` and `#`.

1. The authority as parsed (`//` to the first `/`, `?` or `#`) holds an `@`: the user-info ends
   at the last `@` in it.
2. It holds none, `user:` follows `//`, and the text after `user:` up to the first `/`, `?` or
   `#` is not 1 to 5 ASCII digits: the user-info ends at the last `@` of the first later segment
   that holds one. When that text is 1 to 5 digits it is a port and there is no user-info,
   whatever `@` comes later (the coordinator's decision for R1).
3. Then, while the segment right after the one holding that `@` holds an `@` too, the end moves
   to the last `@` in that segment (R2: a raw `@` in the password before a raw delimiter).

The span from after `//` to that `@` becomes `***`. The old `isdigit` check (always true when
reached) is gone; the port check of step 2 replaces it and is live (fault F3). The second
authority pass in `redact_url` is gone too: step 1 covers it.

Accepted results, stated in the docstring:

| Input form | Output | Side |
|---|---|---|
| `https://u:p@h/@scope/pkg`, `https://u:p@h?m=a@b` (valid user-info, `@` in the first segment after the host) | `https://***@scope/pkg`, `https://***@b` | over-masked: host lost |
| `https://h:/x@y` (empty port) | `https://***@y` | over-masked |
| `https://u:a@b/c/d@h/x` (raw `@`, then two raw delimiters) | `https://***@b/c/d@h/x` | shown: `b`, `c`, `d` |
| `https://u:1234/x@h/y` (1 to 5 digits, then a raw `/`) | unchanged | shown (accepted by the coordinator) |
| `https://tok/en@h/x` (user alone with a raw `/`) | unchanged | shown (R2's sibling; no `:`) |

Each output above is stable when redacted again (checked by an interpreter probe).

### Red run (new tests, code before this batch)

In a scratch worktree at HEAD with the new test file copied in:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/security/test_redact.py`:
2 failed, 16 passed.

- `test_redact_url_keeps_host_and_port_when_an_at_follows_a_port__SEC_083`:
  `AssertionError: assert 'http://***@scope/pkg' == 'http://local...73/@scope/pkg'`.
- `test_redact_url_masks_a_password_holding_an_at_and_a_delimiter__SEC_083`:
  `AssertionError: ('@ then /', 'https://***@UzpliV/1Wy6hS@example.net/repo.git?ref=main')`.

An interpreter probe of the old code, case by case: red were C6's five port-then-`@` URLs
(`http://***@scope/pkg`, `http://***@example.com`, `https://***@x`, `https://***@example.org`,
`http://***@example.net`), C3's three (`https://***@BBBBBB/CCCCCC@example.net/...` and the `?`,
`#` forms), C4, and the two-URL log line. Already right on the old code, kept as pins with a
planted fault each: C1, C2, C5, C7, C8, C9, C10, the port at the end.

### Guards and planted faults

Each fault is one line of `src/retrellysrag/security/redact.py`, in a scratch worktree at HEAD
with both changed files copied in, run with the command above; baseline 18 passed. The
worktree was removed afterwards.

| # | Part of the rule | Fault | Result |
|---|---|---|---|
| F1 | step 1 | `at = url.rindex("@", start, parsed.end(2))` → `return None` | 2 failed: `..._named_parameters_and_userinfo__SEC_083`, `..._holding_an_at_and_a_delimiter__SEC_083` |
| F2 | step 2 (loose rule) | its condition → `if True:` | 3 failed: `..._password_holds_a_delimiter__SEC_083`, `..._keeps_host_and_port...__SEC_083` (C7), `..._holding_an_at...__SEC_083` |
| F3 | step 2, port check (R1) | `if loose is None or _PORT.fullmatch(...)` → `if loose is None:` | 2 failed: the R1 test, the R2 test (two-URL line) |
| F4 | "1 to 5 digits" | `_PORT = [0-9]{1,5}` → `[0-9]+` | 1 failed: the R1 test (C7) |
| F5 | step 2, last `@` of the segment | `at = url.rindex(...)` → `at = first` | 1 failed: the R2 test (`/ then @`) |
| F6 | step 3 (R2) | `while end < len(url):` → `while False:` | 1 failed: the R2 test |
| F7 | step 3 repeats | `at, end = later, following` → `at, end = later, len(url)` | 1 failed: the R2 test (`@ then / twice`) |
| F8 | step 3 stops at a segment with no `@` | `url.rfind("@", end + 1, following)` → `url.rfind("@", end + 1)` | 1 failed: the R2 test (C10) |
| F9 | `_LOOSE_USER` leaves `[`/`]` out (IPv6) | class without `\[\]` | 1 failed: the R1 test (`http://[::1]:4873/@scope/pkg`) |
| F10 | `_LOOSE_USER` needs `user:` | the trailing `:` dropped | 4 failed: the three user-info tests and `..._named_parameters_and_userinfo__SEC_083` |
| F11 | segments split at `?` | `_DELIMITER = [/#]` | 1 failed: the R2 test (`@ then ?`) |
| F12 | segments split at `#` | `_DELIMITER = [/?]` | 1 failed: the R2 test (`@ then #`) |

No existing test was changed, merged or deleted.

### Runs (Python 3.13 unless stated)

| Command | Result |
|---|---|
| `uv run pytest -n 0 -p no:randomly tests/security/test_redact.py` | 18 passed |
| `uv run pytest tests/security tests/cli` | 307 passed |
| `uv run ruff check` | all checks passed |
| `uv run ruff format --check` | 323 files already formatted |
| `uv run --isolated --python 3.12 pytest tests/security` | 240 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after the report) | 167 passed |

The full parallel run and `--serial` were not run: other agents work in the tree and the
dispatch named these suites.

### Deviations and assumptions

1. **R2's exact rule** (the dispatch left it open): the one-segment look-ahead of step 3,
   repeated, rather than the review's "up to the last `@` in the URL". It keeps the host of
   `https://u:pw@h/x?mail=a@b` (C10) and masks every R2 exit case. Cost: a password with a raw
   `@` followed by two raw delimiters before the `@` that ends it still shows its middle (table
   above).
2. **Step 2 takes the first segment holding an `@`, not the last `@` in the URL** (FB-U7's
   rule), so `https://u:a/b@h/x?mail=c@d` keeps `h` instead of giving `***@d`; step 3 still
   extends it for C5's mixed forms.
3. **A bundled rule of `mask_text` (SEC-080)** masks `:8080?who=a@` in
   `http://127.0.0.1:8080?who=a@example.net` on its own (`http://127.0.0.1:**********@...`).
   That is the bundled rules' over-masking, not `redact_url`; the test checks the port-then-`?`
   and port-then-`#` forms through `redact_url` only and the port-then-`/?` form through both.
   Reported, not changed (outside this batch's files).
4. **Port** is read as ASCII digits only (`[0-9]{1,5}`; `str.isdigit` also accepts other
   Unicode digits). No range check (65535): the coordinator's rule says 1 to 5 digits.

### Other callers of the changed code

| Path | Covered by |
|---|---|
| `redact_url` called directly (tool results, audit rows, run reports, per SEC-083; no caller in `src/` yet) | the four `redact_url` tests |
| `redact_url` inside `redact` (each URL in a log message) | the R1, R2 and U7-F4 tests through `redact(...)`; `test_url_in_a_log_message_passes_through_redact_url__SEC_083` |

### Proposed CH row

None: no plan, spec or kickoff text was changed.

## FB-U7c

Closes FB-U7b-R1 and FB-U7b-R2 of the re-review (`docs/plans/reviews/m1-p2-u7-redaction.md`). Two tests added to `tests/security/test_redact.py`; `src/` is unchanged.

| Item | Test | What it asserts |
|---|---|---|
| FB-U7b-R1 | `test_redact_url_step_1_ends_the_userinfo_at_the_last_at_of_the_authority__SEC_083` | `https://deploy:<a>@<b>@example.net/r` and `...<a>@<b>@<c>@example.net/r` (values generated at test time with `gen`), through `redact_url` and `redact`: the result holds `https://***@example.net/r` and none of the user, `a`, `b`, `c` |
| FB-U7b-R2 | `test_redact_url_step_2_takes_the_first_later_segment_holding_an_at__SEC_083` | `https://deploy:<a>/<b>@h.example.org/x?mail=me@example.org` gives `https://***@h.example.org/x?mail=me@example.org`, through `redact_url` and `redact` |

Both pass on HEAD (20 passed in the file, from 18).

### Planted faults (scratch worktree at HEAD with the new test file copied in, `-p no:randomly -n 0`; each restored)

| Fault in `src/retrellysrag/security/redact.py` | Result |
|---|---|
| step 1: `url.rindex("@", start, parsed.end(2))` to `url.index(...)` | 1 failed, the R1 test (`https://***@<b>@example.net/r`: the password tail `<b>` shows) |
| step 2: `first = url.find("@", parsed.end(2))` to `first = url.rfind("@")` | 1 failed, the R2 test (`https://***@example.org`: the host is lost) |

### Commands

- `uv run pytest tests/models tests/security`: 379 passed (Python 3.13); the same on 3.12 (`uv run --isolated --python 3.12 pytest tests/models tests/security`).
- `uv run ruff check`, `uv run ruff format --check`: clean. `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed.

### Assumptions

- The R2 test's `me@example.org` is a literal in the test, as in the existing `"/x?mail=me@example.org"` case of the same file; the publishable scan passes. Not run: the full tree and `--serial`.
- The review's R3 and R4 (minor) are not part of this fix and are untouched.

### Proposed CH row

None.
