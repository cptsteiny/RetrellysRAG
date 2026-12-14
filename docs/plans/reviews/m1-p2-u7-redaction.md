# M1 P2 U7 review: redaction

| | |
|---|---|
| Unit | U7 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 7 (commit 7ea13af) |
| Report | `docs/plans/reports/m1-p2-task-07.md` |
| Requirements | SEC-082, SEC-083; SEC-080 (via `mask_text`); PLG-912 (the `test_placement.py` change); D-112 |
| Result | 0 must-fix, 2 should-fix, 4 minor |

The committed versions were reviewed. Probes ran on macOS with Python 3.13: one probe file under
`tests/_review_u7/` (each probe passed, so each defect it states holds), interpreter probes of
`redact` and `redact_url`, and one scratch worktree at HEAD for a planted fault. The probe
directory and the worktree were removed afterwards. An uncommitted one-line edit to
`tests/security/test_redact.py` by another agent (a URL path in the last test) was left alone.

## U7-F1: a handler a dependency puts on its own logger writes a registered key raw

| Field | Content |
|---|---|
| ID | U7-F1 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | SEC-082 ("Every log handler carries a filter"); CLAUDE.md rule 11 (a deferral needs a requirement, a milestone and an exit test) |
| Where | `src/retrellysrag/security/redact.py:21-22` (the known limit), `:219-235` (`install_redaction` covers only the loggers passed in, and the handlers on them) |
| Scenario | `huggingface_hub` is a runtime dependency (through `tokenizers`). The first import of any of its submodules runs `_configure_library_root_logger()`, which adds a plain `StreamHandler` (standard error) to the `huggingface_hub` logger. That handler runs before the record reaches the root, has no filter, and formats the record itself. A warning from `huggingface_hub.file_download` holding a loaded `HF_TOKEN` or a provider key (M4 loads both) is printed raw, whatever the entry point installed. `transformers`, the usual M4 companion, does the same on its own logger. The report's open point 3 names the limit but gives it no requirement, milestone or exit test |
| Evidence | Probe `test_probe_library_own_stream_handler_writes_key_raw`: `install_redaction` on the root and `retrellysrag` loggers (what each `setup_logging` does), a key registered, `logging.getLogger("huggingface_hub.file_download").warning("download failed %s", key)`; the library's handler has no `RedactFilter` and its stream holds the key. Passed (the defect holds). Nothing imports `huggingface_hub` in M1 today (`models/sizing.py` avoids it), so the leak is latent until a model loader arrives |
| Suggested fix | Redact where every record is made rather than per handler: wrap the record factory (`logging.setLogRecordFactory`) so a record is created with `msg` redacted, `args` cleared, `exc_text` formatted and redacted, `exc_info` set to `None` (the standard `Formatter` still prints `exc_text`) and `stack_info` redacted. That covers library handlers added before or after the set-up and handlers that render `exc_info` themselves (report Deviation 9). Keep the handler filter as a second guard. If deferred instead: a requirement ID at M4 with this exit test |
| Exit test | After each entry point's set-up, import `huggingface_hub.utils.logging`, point its handler's stream at a buffer, log a registered key (message, `%s` argument, `exc_info`) on `huggingface_hub.file_download`; the buffer holds none of its forms. Also a handler added to a fresh third-party logger with `propagate=False` after the set-up |

## U7-F2: in-process `entry()` tests leave redaction installed for the rest of the worker

| Field | Content |
|---|---|
| ID | U7-F2 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | `.claude/rules/testing.md`, "No process-wide state" (module-level state changes only through `monkeypatch`, and the test asserts it is restored); D-112 (a test's power must not depend on order) |
| Where | `src/retrellysrag/cli/main.py:133` (`entry()` now calls `setup_logging()`); callers in process: `tests/cli/test_output.py:168`, `:189`, `tests/cli/test_approval.py:426` |
| Scenario | Those three tests run `cli_main.entry()` in the pytest worker with `main` stubbed. `entry()` now installs redaction: a `RedactFilter` on pytest's root handlers and on `logging.lastResort`, and an `addHandler` wrapper on the root logger, none of it undone. Every later test in that xdist worker (order is random) gets a `caplog` handler with the filter, so its records arrive with `msg` pre-formatted, `args` set to `None`, and rule matches masked. A test asserting on `record.args` (as `tests/storage/test_keyword.py:1078` does, `"SECRETMARKER" not in str(r.args)`) checks nothing in those runs, and a test that logs a token-shaped value and expects to see it fails only in some orders |
| Evidence | Probe `test_probe_after_in_process_entry_logging_state_is_left_changed`, run after `tests/cli/test_output.py::test_entry_raises_the_open_file_limit_then_exits_with_main__STO_235` in one process (`-n 0 -p no:randomly`): the root has an `addHandler` instance attribute, `logging.lastResort` carries a `RedactFilter`, and a `caplog` record logged as `info("n=%d", 5)` has `args is None` and `msg == "n=5"`. Passed. Run alone, the same probe fails (the state comes from the earlier test) |
| Suggested fix | In the three tests, `monkeypatch.setattr(cli_main, "setup_logging", lambda: None)`, or give `tests/cli` a fixture that snapshots and restores the root logger, its handlers' filters and `logging.lastResort` as `tests/security/test_redact.py`'s `logging_state` does |
| Exit test | A guard test, run after those three in one process (or an autouse check in `tests/cli`), asserting the root logger has no `addHandler` instance attribute and `logging.lastResort` has no `RedactFilter` |

## U7-F3: a log call whose argument cannot be printed now raises into the caller

| Field | Content |
|---|---|
| ID | U7-F3 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-082 (the filter must not change what the program does); report "How it works" ("not raised into the caller") |
| Where | `src/retrellysrag/security/redact.py:194-198` (the fallback `f"{record.msg!s} {record.args!r}"` is outside any handler) |
| Scenario | `log.warning("job failed %r", obj)` where `repr(obj)` raises (a half-built object in an error path). Without the filter, `Handler.emit` catches the formatting error and calls `handleError`, and the program goes on. With it, `getMessage()` raises, the fallback calls `repr` again and raises, and filters are not guarded by `Handler.handle`, so the exception leaves the `log.warning` call: an error handler in the worker turns into a second, different exception |
| Evidence | Probe `test_probe_filter_raises_into_caller_when_repr_raises`: the same call through the same handler returns without the filter and raises `RuntimeError("repr failed")` with it. Passed |
| Suggested fix | Guard the fallback too: if it raises, use a fixed text naming the message template's type and the error class, never the argument. Same for a `msg` whose `__str__` raises |
| Exit test | Logging `"%r"` of an object whose `__repr__` raises, through a filtered handler, does not raise, writes a record, and the output holds no registered key |

## U7-F4: user-info whose password holds an unencoded `/`, `?` or `#` is not masked

| Field | Content |
|---|---|
| ID | U7-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-083 ("and any user-info"); SEC-082 (logs) |
| Where | `src/retrellysrag/security/redact.py:147` (`_AUTHORITY` stops at the first `/`, `?` or `#`), `:159` (the fragment is split off first) |
| Scenario | A clone URL pasted with a raw password: `https://deploy:<pw>@host/repo.git` where `<pw>` holds `/` (common in generated tokens and base64 passwords). The authority is taken as `deploy:<first part>`, which holds no `@`, so nothing is masked; in a log line `mask_text` does not catch it either. The user name and the password up to the `/` are shown |
| Evidence | Probe `test_probe_userinfo_with_unencoded_slash_leaks`: with password `Zq8x/Hk3LmR9`, both `redact_url(...)` and `redact("clone of ... failed")` keep `deploy` and `Zq8x`. Passed. An unencoded `@` in the password is handled (`rpartition`) |
| Suggested fix | When the text after `//` holds an `@` before the next whitespace and the part before it has a `:` whose right side is not a port number, treat everything up to that last `@` as user-info. Over-masking a rare `host:port/path/@x` is the safe side |
| Exit test | `redact_url` and `redact` of `https://u:a/b@h/x`, `https://u:a?b@h/x` and `https://u:a#b@h/x` hold neither the user nor any part of the password; `https://h/members/@x` and `https://h:8443/a` stay unchanged |

## U7-F5: the `quote_plus` form has no test that fails without it

| Field | Content |
|---|---|
| ID | U7-F5 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-082 (URL-encoded form); D-112 |
| Where | `src/retrellysrag/security/redact.py:78`; `tests/security/test_redact.py` (`make_key` has no space, so `quote_plus(key)` equals `quote(key, safe="")`) |
| Scenario | A key with a space, form-encoded (`+` for the space), is the one case `quote_plus` covers. Removing it breaks that case and no test notices |
| Evidence | Planted fault in a scratch worktree at HEAD: line 78 (`urllib.parse.quote_plus(value, safe=""),`) deleted; `tests/security/test_redact.py`: 10 passed, exit 0 (worktree modules confirmed imported) |
| Suggested fix | In `test_redact_masks_each_registered_form_and_rule_matches__SEC_082`, register a value with a space and assert its `quote_plus` form is masked |
| Exit test | The same planted fault fails the new assertion |

## U7-F6: `redact_url` keeps fragment parameters and signed-URL and OAuth parameters outside SEC-083's list

| Field | Content |
|---|---|
| ID | U7-F6 |
| Severity | minor (the code follows SEC-083's text; the gap is in the spec, for the owner) |
| Status | confirmed |
| Requirement | SEC-083; report open point 2 (no requirement or milestone given) |
| Where | `src/retrellysrag/security/redact.py:131-145` (the list), `:159` (the fragment is kept as written) |
| Scenario | SEC-083 applies `redact_url` alone to tool results, audit rows and run reports. These pass it unmasked: `#access_token=...` (OAuth implicit redirect), `X-Goog-Signature` and `X-Goog-Credential` (Google Cloud Storage signed URLs), `client_secret` and `refresh_token`. In logs `redact` also runs `mask_text`, whose generic rules happen to mask these, so the gap shows only outside logs |
| Evidence | Interpreter probe: `redact_url` left each value above in place; `redact` of the same text masked them |
| Suggested fix | Bring to the owner a SEC-083 edit: mask parameters in the fragment as in the query, add the prefix `X-Goog-` and the names `client_secret`, `refresh_token`, `id_token`; or give open point 2 a requirement ID and milestone (the first milestone that shows remote URLs in a tool result) |
| Exit test | `redact_url` masks each new name and a fragment `access_token`, keeping the order and other parameters |

## Checked and found sound

- **base64 three alignments.** A fuzz of 39 key lengths x 30 random keys (alphabet with `+`, `/`, `=`, `-`, `_`) x 8 user-name lengths: no `base64(user:key)` survived `redact` for keys of 7 bytes or more. Shorter keys are not matched in base64, as the report states (`[CAL]` 8-character core). The run expansion only over-masks (adjacent base64 characters, a preceding path), never under-masks. Overlapping spans of two keys merge.
- **Message, arguments, `repr`, exception, stack.** `msg % args` is redacted and `args` cleared; `exc_text` is formatted when absent and redacted when an earlier unfiltered handler set it; `stack_info` is redacted. Removing only `record.args = None` makes the capturing handler fail its format, so test 1 still fails.
- **Child and third-party loggers that propagate**, `logging.lastResort`, handlers added later through the root's `addHandler` (`basicConfig`, `dictConfig` and `basicConfig(force=True)` all call the instance attribute), and repeated installs (one filter per handler; the `_WRAPPED` check stops a second wrapper).
- **Entry points.** The console script (`entry`), `python -m retrellysrag.mcp` (via `server.main`) and the worker's `main` each install; nothing credential-bearing is logged before the set-up (the server's `raise_open_file_limit` and the worker's argument parsing only). `--debug`'s handler carries its own filter.
- **`extra` fields.** No formatter in `src/` prints a field other than level, name and message.
- **`warnings`.** Not captured into logging anywhere, so not a log handler; Python prints them to standard error unredacted (outside SEC-082's "log handler").
- **Encodings outside SEC-082's list.** Lower-case percent-encoding (`%2b`) is not matched; the plugin's encoders write upper case, and SEC-082 names only the encodings the plugin used.
- **Cost.** `redact` of a 244-character line: 0.035 ms; importing `security.redact` (with `security.secrets`): about 20 ms.
- **PLG-912.** Adding `security` to `ALLOWED_PACKAGES` is consistent: PLG-912 places the M0 conformance parts, and SEC-082 makes redaction part of every entry point from M1. The allowance is package-wide; narrowing it to `security.redact` would keep the test's power over other M1 imports.
- **Tests.** Each planted fault the report lists was re-read against its test; the `logging_state` and `registry` fixtures restore and assert the state they change; the file runs in 0.24 s with no markers needed.

## Re-review of FB-U7

| | |
|---|---|
| Unit | Fix batch FB-U7 for U7 (commit 361a44e); report `docs/plans/reports/m1-p2-task-07.md`, section "FB-U7" |
| Requirements | SEC-082; SEC-083 as widened by CH-088; PLG-912; D-112; `.claude/rules/testing.md` ("No process-wide state") |
| Result | 0 must-fix, 1 should-fix, 1 minor. U7-F1 to U7-F6 are fixed, each with a test that fails with its fix removed |

Probes ran on macOS with Python 3.13: interpreter probes of `redact_url` and `redact`, one probe
directory under `tests/` (removed afterwards) and one scratch worktree at HEAD (removed
afterwards) for planted faults, each run with
`PYTHONPATH=<worktree>/src:<worktree> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q <tests>`.
No code between 361a44e and HEAD touches the files under review.

### The six findings

| Finding | Planted fault (worktree) | Result |
|---|---|---|
| U7-F1 | `install_redaction` without its `_install_factory()` call | 3 failed: entry-point, library-handler and own-`exc_info` tests |
| U7-F1 | `_scrub` keeps `record.exc_info` | 1 failed: `test_handler_that_renders_exc_info_itself_writes_no_key__SEC_082` |
| U7-F2 | the `setup_logging` stub removed from `tests/cli/test_output.py` and `tests/cli/test_approval.py` | 2 errors at teardown from `_logging_state_guard`; the same with the guard made non-autouse: 2 passed (the leak goes unseen) |
| U7-F3 | the second fallback of `_message_text` catches only `ZeroDivisionError` | 1 failed: `RuntimeError` raised out of `lg.warning` |
| U7-F4 | the loose user-info replacement replaced by `pass` | 1 failed: the delimiter test |
| U7-F5 | the `quote_plus` line deleted from `_Registry.add` | 1 failed: `test_redact_masks_each_registered_form_and_rule_matches__SEC_082` |
| U7-F6 | the fragment not passed through `_mask_params` | 1 failed: the fragment/Goog/OAuth test |
| PLG-912 note | `cli/main.py` also imports `retrellysrag.security.secrets` | 1 failed: `test_cli_skeleton_needs_nothing_from_a_later_milestone__PLG_912` |

Baseline in the worktree: 16 passed. The main tree: `uv run pytest -q tests/security tests/cli`, 305 passed.

### FB-U7-R1: the loose user-info rule's port check never holds, so any `host:port` URL with a later `@` loses its host and shows a wrong one

| Field | Content |
|---|---|
| ID | FB-U7-R1 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | SEC-083 ("masks any user-info"; a URL with no user-info keeps its host); U7-F4's suggested fix ("a `:` whose right side is not a port number") |
| Where | `src/retrellysrag/security/redact.py:185-190` (the condition `not url[loose.end() : at].isdigit()`), docstring `:181-184` |
| Scenario | The check runs on the whole text between `host:` and the last `@`. For it to be all digits there must be no `/`, `?` or `#` before the `@`, but then the parsed authority holds the `@` and the rule is skipped anyway: the check is always true when it is reached. So any URL with an explicit port and an `@` anywhere later, in the path, query or fragment, is rewritten to `***@<what follows the last @>`. The host and port are gone, the path and query up to that `@` are gone, and the text after the `@` reads as the host. `http://localhost:4873/@scope/pkg` (a local npm registry's scoped package) gives `http://***@scope/pkg`; `http://localhost:8000/search?q=a@example.com` gives `http://***@example.com`; `https://h.example:8443/members/@x` gives `https://***@x`; `https://h.example:8443/a#to=me@example.org` gives `https://***@example.org`. Today `redact_url` runs only inside `redact` (logs); SEC-083 also puts it on tool results, audit rows and run reports, where a URL naming a different host misleads the reader about what was fetched |
| Evidence | Interpreter probe: the four outputs above. Planted fault in the scratch worktree: `and not url[loose.end() : at].isdigit()` deleted, `tests/security/test_redact.py` 16 passed (the check has no effect and no test). The report's Deviation 4 states the `https://h:8443/members/@x` result as intended, but the docstring says the rule applies only when "something other than a port number" lies between, which is never false |
| Suggested fix | Apply U7-F4's test to the segment between `host:` and the first `/`, `?` or `#`: when it is 1 to 5 digits (a port), the loose rule does not fire. The cost is a raw password whose first segment before a raw `/` is all digits, which then shows; if the coordinator prefers over-masking, keep the rule but say in the docstring that the host is lost, and bring the trade-off to the owner. Either way remove the dead check or make it live |
| Exit test | `redact_url` leaves `http://localhost:4873/@scope/pkg`, `http://localhost:8000/search?q=a@example.com` and `https://h.example:8443/a#to=me@example.org` unchanged, and the existing delimiter cases stay masked; the planted fault "check deleted" fails it |

### FB-U7-R2: a password with a raw `@` before a raw `/`, `?` or `#` still shows its tail

| Field | Content |
|---|---|
| ID | FB-U7-R2 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-083 ("any user-info"); SEC-082 (logs) |
| Where | `src/retrellysrag/security/redact.py:187` (the loose rule runs only when the parsed authority holds no `@`) |
| Scenario | `https://deploy:P@ss/word9@example.net/repo.git` (a symbol-rich password such as `P@ss/word9`). The parsed authority is `deploy:P@ss`, which holds an `@`, so the loose rule is skipped and only `deploy:P` is masked: `redact_url` gives `https://***@ss/word9@example.net/repo.git`, and `redact("fetch <url> failed")` the same; the password's tail `ss/word9` is written. The same with `?` or `#` in place of `/`. A sibling: a token alone as user-info with a raw `/` (`https://<a>/<b>@host`) has no `:` and is not caught at all, though a raw `/` there is malformed and rare |
| Evidence | Interpreter probe: the outputs above |
| Suggested fix | When `user:` follows `//`, take user-info up to the last `@` whether or not the parsed authority holds an `@` (with R1's port test). This over-masks `https://u:pw@h/x?mail=a@b` to `https://***@b`, the safe side U7-F4 chose |
| Exit test | `redact_url` and `redact` of `https://u:a@b/c@h/x`, `https://u:a@b?c@h/x` and `https://u:a@b#c@h/x` hold neither `u`, `a`, `b` nor `c` |

### Checked and found sound

- **`exc_info` cleared.** Nothing in `src/` reads `record.exc_info` or `record.args`; no spec requires `exc_info` on a record. The standard `Formatter` prints `exc_text`, so tracebacks still reach every handler that uses one (`--debug`'s handler, the worker's `basicConfig` handler). An exception whose `__str__` raises does not break `formatException` (`traceback` guards it). Among installed dependencies only `uvicorn`'s access formatter reads `record.args`, and SEC-004 keeps the server stdio only, so it never runs. Cost of clearing: a custom `formatException` on a handler is bypassed; none exists.
- **Factory chaining.** A factory set before is called by the wrapper. A factory set after that chains keeps the wrapper inside it; a later `install_redaction` then wraps once more and records are scrubbed twice, which is idempotent (re-running `redact` on its own output, the over-masked URLs above included, changes nothing). A later factory that does not chain would drop the wrapper; no installed dependency calls `setLogRecordFactory`. `redact` and `mask_text` log nothing, so the factory cannot recurse. The `extra` keys of `makeRecord` cannot overwrite `msg` or `args` (logging refuses keys already on the record).
- **F3's replacement text.** It holds the template (redacted) and the error's class name only, never the argument or the exception's message; a message object whose `str` raises gives its type name.
- **The conftest guard.** Cost: 3,000 trivial tests ran in 0.71 to 0.79 s with the guard and 0.79 to 0.89 s with it overridden by a no-op (noise). `caplog.set_level` and `caplog.at_level` pass it (levels are not watched; pytest's capture handlers are the same objects in every phase). The root conftest's autouse fixture is set up first and torn down last, so `monkeypatch` and the `logging_state` fixture restore before it checks. No module- or session-scoped fixture touches logging. It runs in every xdist worker (each loads the root conftest). It does not see a handler added to the root and left there, or a changed root level; neither is what an entry point's set-up leaves under pytest (`basicConfig` is a no-op when the root has handlers).
- **The library-handler test** imports `huggingface_hub.utils.logging` only, puts the handler's stream back and needs no marker; `tests/security/test_redact.py` runs in 0.27 s.

## Re-review of FB-U7b

| | |
|---|---|
| Unit | Fix batch FB-U7b (commit a48b4a7), the second round on `redact_url`'s user-info rule; report `docs/plans/reports/m1-p2-task-07.md`, section "FB-U7b" |
| Requirements | SEC-083 as widened by CH-088; SEC-082; D-112; the coordinator's rule for R1 (1 to 5 digits after `host:` is a port) |
| Result | 0 must-fix, 1 should-fix (FB-U7b-R1, a test gap), 4 minor. FB-U7-R1 and FB-U7-R2 are fixed: every case on the batch's list (C1 to C11) holds, and no valid URL (RFC 3986) shows a credential through `redact_url` itself. The mechanism needs no third round; R1 below is one test |

Method: macOS, Python 3.13. Interpreter probes of `redact_url` and `redact` on about 40 URLs; the
old `redact_url` (from `a48b4a7~1`) loaded beside the new one for comparison; one scratch worktree
at HEAD (removed afterwards) for planted faults, each run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/security/test_redact.py`
(baseline 18 passed). Main tree: `tests/security/test_redact.py` and `tests/models/test_sizing.py`,
149 passed.

### The rule against the batch's list and against valid URLs

- **The list.** C1 to C11 hold (the tests pass, and I re-ran C3, C6 and C9 by hand). The faults F3,
  F6 and F8 I re-ran fail the tests the report names (2, 1 and 1 failed).
- **Valid URLs keep their credentials masked.** RFC 3986 user-info holds no raw `/`, `?`, `#` or
  `@`, and a host holds no `@`, so for a valid URL the parsed authority holds the whole user-info
  and step 1 masks it. Steps 2 and 3 only ever move the `@` later, so they can mask more, never
  less. Probed: percent-encoded passwords, sub-delimiters (`'`, `(`, `)`), an empty user, an
  uppercase scheme, IPv6 with and without a port.
- **The still-shown cases are acceptable.** Each needs a raw `/`, `?`, `#` or `@` inside the
  user-info, which RFC 3986 does not allow and which a client building the URL percent-encodes:
  `u:a@b/c/d@h` (a raw `@` and two raw delimiters), `u:1234/x@h` (the coordinator's port
  decision; note the whole tail shows, `https://deploy:8080/secretXYZ@h/x` is unchanged, and the
  bundled rules do not catch it in a log line either), `tok/en@h` (no `:`). In a log line the
  `?` and `#` forms of the port case are masked by a bundled rule of `mask_text` anyway.
- **Valid URLs that lose their host.** Only through over-masking: `u:p@h/@x` and `u:p@h?m=a@b`
  (stated in the docstring), an explicit port of six or more digits (`http://h:000080/@x`; RFC 3986
  allows any number of digits, rare) and an empty port (`http://h:/x@y`, stated). See R3.

### FB-U7b-R1: step 1's "last `@` in the authority" has no failing test; with the first `@` a password's tail shows

| Field | Content |
|---|---|
| ID | FB-U7b-R1 |
| Severity | should-fix |
| Status | confirmed |
| Requirement | SEC-083 ("masks any user-info"), SEC-082; D-112 (each part of the rule has a test that fails without it); the batch's claim "Guards and planted faults" covers step 1 |
| Where | `src/retrellysrag/security/redact.py:207` (`at = url.rindex("@", start, parsed.end(2))`); `tests/security/test_redact.py` (no URL with two `@` inside the parsed authority) |
| Scenario | A password with a raw `@` and no raw delimiter, `https://deploy:Zq@9xW2pL@example.net/r`, is masked whole today (`https://***@example.net/r`) only because step 1 takes the last `@`. The report's F1 for step 1 is `return None`, which leaves the "last" untested. Every test URL has one `@` in the parsed authority (C3's passwords put the second `@` after a `/`, `?` or `#`) |
| Evidence | Planted fault in the worktree: `url.rindex("@", start, parsed.end(2))` to `url.index("@", start, parsed.end(2))`: 18 passed. With the fault, `redact_url` and `redact("GET <url>")` both give `https://***@9xW2pL@example.net/r`: the password tail `9xW2pL` is written |
| Suggested fix | Add `"@ alone": f"{a}@{b}"` (and `f"{a}@{b}@{c}"`) to the `passwords` table of `test_redact_url_masks_a_password_holding_an_at_and_a_delimiter__SEC_083` |
| Exit test | That test fails on the planted fault `rindex` to `index` in step 1 and passes on HEAD |

### FB-U7b-R2: step 2's "first later segment holding an `@`" has no failing test

| Field | Content |
|---|---|
| ID | FB-U7b-R2 |
| Severity | minor |
| Status | confirmed |
| Requirement | D-112; the report's Deviation 2 (`https://u:a/b@h/x?mail=c@d` keeps `h`) |
| Where | `src/retrellysrag/security/redact.py:212` (`first = url.find("@", parsed.end(2))`) |
| Scenario | Deviation 2 says step 2 takes the first later segment with an `@`, not the last `@` in the URL, so `https://deploy:Zq9/xW2pL@example.org/x?mail=c@d` gives `https://***@example.org/x?mail=c@d` (probed, holds). No test has a second `@` after the one that ends a loose password, so the old rule (last `@`) comes back unseen; its result is over-masking (`https://***@d`), the safe side, so the impact is a lost host only |
| Evidence | Planted fault: `first = url.find("@", parsed.end(2))` to `first = url.rfind("@")`: 18 passed |
| Suggested fix | Add `("/ then @, later @", f"https://deploy:{a}/{b}@h.example.org/x?mail=me@example.org", "https://***@h.example.org/x?mail=me@example.org")` to the R2 test |
| Exit test | The new case fails on the planted fault and passes on HEAD |

### FB-U7b-R3: valid user-info followed by an `@` in the first path segment now loses its host (was kept before this batch)

| Field | Content |
|---|---|
| ID | FB-U7b-R3 |
| Severity | minor (a trade-off for the coordinator; credentials stay masked) |
| Status | confirmed |
| Requirement | SEC-083 (the host is not user-info); FB-U7-R1's reason (a URL naming a different host misleads the reader of a tool result, audit row or run report) |
| Where | `src/retrellysrag/security/redact.py:216-222` (step 3 runs after step 1 too) |
| Scenario | `https://deploy:<pw>@registry.example.com/@scope/pkg` (an authenticated npm registry and a scoped package, a common form) gives `https://***@scope/pkg`; `.../@x/@y/z` gives `https://***@y/z`. At `a48b4a7~1` the same input gave `https://***@registry.example.com/@scope/pkg`. Step 3 exists for R2's invalid passwords (`P@ss/word9`), but it also fires when the authority already held valid user-info. The docstring states this as "over-masked, the safe side", so it is a choice, not an accident; it trades a correct host on a valid URL for masking an invalid one |
| Evidence | Interpreter probe of both versions (outputs above) |
| Suggested fix | Keep, or limit step 3 to an `@` whose segment does not start with `@` (a scoped-package or handle segment): `P@ss/word9@host` still masks, `h/@scope/pkg` keeps its host, and `u:p@ss/@x@h` (a password holding `/@`) would then show `ss`. The coordinator chooses; the docstring already names the cost |
| Exit test | If changed: `redact_url("https://deploy:<pw>@registry.example.com/@scope/pkg")` is `https://***@registry.example.com/@scope/pkg` and the R2 table still passes |

### FB-U7b-R4: a URL with user-info nested in another URL's query or fragment shows its credentials through `redact_url`

| Field | Content |
|---|---|
| ID | FB-U7b-R4 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-083 ("URLs shown in any tool result, log, audit row or run report ... masks any user-info") |
| Where | `src/retrellysrag/security/redact.py:226-236` (`redact_url` masks only the outer URL's user-info and named parameters) |
| Scenario | `https://example.com/login?next=https://deploy:<pw>@evil.example/x` (valid: a query may hold `:`, `/` and `@`) is returned unchanged by `redact_url`, so a tool result, audit row or run report that calls it directly (SEC-083's other three places) shows `deploy:<pw>`. With an explicit outer port, `https://example.com:8443/login?next=...`, the old rule masked it by over-masking (`https://***@evil.example/x`); R1's port fix now leaves it unchanged. The same in a fragment. In a log line `redact` masks the password through a bundled rule of `mask_text` (`deploy:********@`), so logs are safe; no caller of `redact_url` exists in `src/` yet |
| Evidence | Interpreter probe: `redact_url` outputs equal to the inputs for the query and fragment forms; the old `redact_url` on the port form gave `https://***@evil.example/x` |
| Suggested fix | In `redact_url`, apply the user-info mask to each `scheme://` URL found inside the query and the fragment values (for example `_URL_IN_TEXT.sub` over them before `_mask_params`), or run `mask_text` on the result. A percent-encoded nested URL (`next=https%3A%2F%2Fu%3Ap%40h`) is not covered by either; leave it out or decode one level |
| Exit test | `redact_url` of `https://example.com/login?next=https://deploy:<pw>@evil.example/x`, of the `:8443` form and of the `#next=` form holds neither `deploy` nor `<pw>`, and the R1 table stays unchanged |

### FB-U7b-R5: in a log line, a `'` inside user-info ends the URL early, so a user name or a token user-info shows

| Field | Content |
|---|---|
| ID | FB-U7b-R5 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-082, SEC-083 ("masks any user-info") |
| Where | `src/retrellysrag/security/redact.py:159` (`_URL_IN_TEXT` stops at `'`); unchanged by this batch |
| Scenario | `'` is a sub-delimiter, valid in user-info. `redact("GET https://<token>'x@h/x ok")` writes the token whole (the URL match ends at `'`, so `redact_url` sees no `@`, and no bundled rule matches a user-info with no `:`). With a password, `https://deploy:Zq9x'W2pL@example.net/r` gives `https://deploy:*********@...` through a bundled rule: the password is masked, the user name shows. `redact_url` called directly is right in both cases |
| Evidence | Interpreter probe |
| Suggested fix | Let `_URL_IN_TEXT` take `'` inside the match and trim one trailing `'` (a quoted URL), or rare enough to note as a known limit in the module docstring |
| Exit test | `redact` of `"GET https://<token>'x@h/x ok"` does not hold `<token>`, and `redact("url='https://h/x'")` keeps its quotes |

### Checked and found sound (FB-U7b)

- The port check of step 2 is live (F3 fails 2 tests) and reads 1 to 5 ASCII digits only (full-width digits are not a port: `http://h:８０/@x` is over-masked, the safe side).
- Every output probed is stable under a second `redact_url` and a second `redact`, the over-masked ones included.
- The second authority pass of the old `redact_url` is gone without loss: step 1 covers user-info inside the authority, and the query and fragment masking is unchanged (the SEC-083 parameter tests pass).
- Test cost: `tests/security/test_redact.py` runs in 0.26 s, no marker needed, nothing process-wide; the generated passwords come from `gen(...)` and never collide with the host text.

## Audit

| Finding | Outcome |
|---|---|
| U7-F1 to U7-F5 | Fixed now by FB-U7 (`361a44e`): redaction at record creation as well as on every handler; no logging state left by a test (a guard in `tests/conftest.py`); a raising `repr` does not raise into the caller; user-info with raw delimiters masked; the `quote_plus` form tested |
| U7-F6 | Brought to the owner, who widened SEC-083 (CH-088, refined by CH-091); implemented in FB-U7 |
| FB-U7-R1, R2 | Fixed by FB-U7b (`a48b4a7`), the second round, against a written invariant and case list; the coordinator decided that 1 to 5 digits after `host:` read as a port |
| FB-U7b-R1, R2 | Fixed by FB-U7c (`2cb6d61`): tests that fail on `rindex` to `index` and on taking the last `@` in the URL |
| FB-U7b-R3 | Accepted: an authenticated registry URL with `/@scope` loses its host but keeps its credentials masked |
| FB-U7b-R4, R5 | Placed before P2's close in the kickoff's deferred findings, each with its exit test |

U7 is closed.
