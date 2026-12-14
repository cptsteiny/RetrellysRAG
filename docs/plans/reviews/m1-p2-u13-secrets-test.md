# M1 P2 U13 review: `retrellys secrets test` and STO-348's scan

| | |
|---|---|
| Unit | U13 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 33 (commit a081a11) |
| Report | `docs/plans/reports/m1-p2-task-33.md` |
| Requirements | PLG-269, STO-348 (spec 02); SEC-060 to SEC-066, SEC-070, SEC-194, SEC-022 (spec 15); PLG-202, PLG-204, PLG-300, PLG-310, PLG-311, PLG-312, PLG-323, PLG-325, PLG-912 (spec 11); ING-104 (spec 03); D-112 |
| Result | 0 blocker, 1 must-fix (major), 4 should-fix (major or minor), 3 minor; the three spec questions are answered in the last section |

Probes ran on macOS with Python 3.13: twelve probe tests under `tests/_review_u13/` (deleted
afterwards), and one scratch worktree at HEAD for two planted faults (removed afterwards). No
project file was changed.

## U13-F1: `--rules` prints the other secrets of a shown line in clear

| Field | Content |
|---|---|
| ID | U13-F1 |
| Severity | major (must-fix) |
| Status | confirmed |
| Requirement | PLG-269 ("It never prints a secret value"), SEC-066, SEC-070 |
| Where | `src/retrellysrag/cli/secrets.py:102-111` (`_select` disables every rule not named) with `:135-137` (`_rows` masks the text with the findings of the selected rules only) |
| Scenario | A file line `key id <AWS key id> and <ghp_ token> here`. `retrellys secrets test <file> --rules secret.aws_key_id` prints `secret.aws_key_id  line 1  key id ******************** and ghp_<36 characters in clear> here`. The same happens in `--json` (`findings[0].text`). Without `--rules` both values are masked. A person tuning one rule, the use SEC-066 names, sees every other secret of each shown line; an agent that runs the command through a shell gets them in its context |
| Evidence | Probe `test_rules_option_prints_other_secret_on_same_line`: 35 of 35 six-character windows of the token were in standard output (`assert 35 == 0`); `test_rules_option_json_leak` failed the same way. No shipped test has two secrets on one line, so none sees it (U13-F2) |
| Suggested fix | Keep `--rules` as a filter on the rows shown, not on the rule set that masks: scan once with the full rule set in force, mask the text with all its findings, then keep only the rows whose rule was named. Exit test: `test_rules_option_masks_the_line_with_every_rule__PLG_269`: a line holding an AWS key id and a `ghp_` token, run with `--rules secret.aws_key_id`, human and `--json`, prints no six-character window of either; it fails on the current `_select` |

## U13-F2: the clause "the line is masked with every finding" has no test

| Field | Content |
|---|---|
| ID | U13-F2 |
| Severity | major (should-fix; D-112) |
| Status | confirmed |
| Requirement | PLG-269, SEC-070, D-112; the report's deviation 5 ("masked with every finding of the file, so no part of any finding prints") |
| Where | `tests/cli/test_secrets_test.py` (every fixture line holds one secret; the `ghp_` token's two findings share one span) |
| Scenario | Planted fault in a scratch worktree: in `_rows`, `line = mask(text, [finding]).split("\n")[index]...` (each row masked with its own finding only). All 14 tests of `tests/cli/test_secrets_test.py` pass (`14 passed`). The same fault prints, for a line with two different secrets, the other one in clear |
| Evidence | Mutant run: `14 passed in 0.20s`. A probe with an AWS key id and a `ghp_` token on one line (no `--rules`) failed on the mutant and passes on HEAD. The fault list F1 to F23 of the report has no fault on this clause |
| Suggested fix | Add `test_line_with_two_secrets_is_masked_whole__PLG_269` (two different secrets, one rule each, on one line; plus a private-key block whose body lines also hold an entropy finding), human and `--json`, asserting no six-character window of either; record the per-finding-mask fault against it. U13-F1's exit test covers the `--rules` path, this one the default path |

## U13-F3: an allow-listed value on a shown line prints in clear

| Field | Content |
|---|---|
| ID | U13-F3 |
| Severity | minor (should-fix; the coordinator decides the reading) |
| Status | confirmed |
| Requirement | PLG-269 ("never prints a secret value"), SEC-063 (`value_sha256` "so the list never holds the secret") |
| Where | `src/retrellysrag/cli/secrets.py:135-137` (the mask uses the findings `scan` keeps, after the allow-list and `rules.disabled`) |
| Scenario | `config.toml` allow-lists the `ghp_` token by `value_sha256`; the file line also holds an AWS key id. The AWS row prints the line with the token in clear. SEC-063's hash form exists so the allow-list never holds the value, which says the value can still be a real credential the person accepts in a corpus; printing it on a screen, or into an agent's context through a shell (PLG-323), is a different exposure from storing it. A `rules.disabled` rule's matches print the same way, which is easier to defend (a disabled rule finds false positives) |
| Evidence | Probe `test_allowlisted_value_on_shown_line`: 35 of 35 windows of the token in standard output |
| Suggested fix | Mask the printed line with the findings of the bundled rules before the allow-list (as `mask_text` does with `honour_marker=False`), and report only the rows that survive the allow-list. If the coordinator reads "secret value" as excluding allow-listed values, record that reading in PLG-269 instead. Exit test: the probe above, asserting no window of the allow-listed token |

## U13-F4: the file is decoded differently from ingestion, so a file ingestion masks shows "secrets found: 0"

| Field | Content |
|---|---|
| ID | U13-F4 |
| Severity | major (should-fix) |
| Status | confirmed |
| Requirement | SEC-066 ("for tuning the allow-list without ingesting"), PLG-269, ING-104 (decoding order: byte-order mark with UTF-32 before UTF-16, then UTF-8, then `charset-normalizer`) |
| Where | `src/retrellysrag/cli/secrets.py:73` and `:114-123` (`_read`: only UTF-16 marks, then UTF-8 with replacement) |
| Scenario | A UTF-32 file with its byte-order mark (`FF FE 00 00`) holding an AWS key id. Its mark starts with UTF-16 LE's, so `_read` decodes it as UTF-16 and the text is the key with a NUL after every character: `secrets found: 0`. Ingestion's `decode` reads the key and masks it. A UTF-16 file without a mark, or a legacy single-byte file, also diverges (ingestion guesses with `charset-normalizer`). For a tool whose purpose is to show what ingestion would find, a zero where ingestion finds a secret is the worst direction to differ |
| Evidence | Probe `test_utf32_bom`: `ingest.decode.decode(raw)` gave `'one\nkey id AKIA...'`; the command printed `secrets found: 0` |
| Suggested fix | Decode with ING-104's `decode` (move it to a module the CLI may import, or add `retrellysrag.ingest.decode` to `ALLOWED_MODULES` of `tests/cli/test_placement.py`, which already lists one module per exception). Exit test: `test_file_decoded_as_ingestion_decodes__PLG_269`: UTF-32 LE and BE files with marks, and a UTF-16 file without one, each show the key; it fails on the current `_read` |

## U13-F5: PLG-312's envelope for this command's output has no home

| Field | Content |
|---|---|
| ID | U13-F5 |
| Severity | major (should-fix; touches the phase map) |
| Status | confirmed (as a plan gap; the envelope itself is P6 work) |
| Requirement | PLG-312, SEC-022, PLG-323 ("Output is wrapped by PLG-312"); phase map P6 Content and the row "CLI commands with no tool ... Phase of their operation" |
| Where | `src/retrellysrag/cli/secrets.py:186-196` (the human form writes rows straight to standard output, outside `render_outcome`); `docs/plans/2026-11-29-m1-phases.md` P6 Content ("spec 11 for M1 except the CLI-only commands placed in P2, P3 and P5") |
| Scenario | The masked lines are document-derived text. In a pipe or with `--json` PLG-312 wraps them and prints `content_notice`; today neither happens (probes: `--json` holds `findings`, `summary`, `note`, `notices` and no `content_notice`). That is acceptable until P6 builds the envelope, but P6's content excludes the CLI-only commands placed in P2, and the human path does not go through `render_outcome`, where P6 would most likely add the wrapping. Nothing names this command in P6's PLG-312 work, so it can stay unwrapped at the M1 close. A file line such as an instruction to the agent reaches an agent's context bare |
| Evidence | Phase map text quoted above; `rows` printed with `out.write` at `:194-196` |
| Suggested fix | Add to the phase map's P6 Content that PLG-312 covers every CLI command that prints document-derived text, `secrets test` named, and route this command's human output through a shared renderer P6 will wrap. Exit test (P6): `test_secrets_test_output_wrapped_in_a_pipe__PLG_312`: with standard output a pipe, and with `--json`, every masked line is wrapped and `content_notice` is printed |

## U13-F6: `test_placement.py` reads `command.name`, which `CommandSpec` does not have

| Field | Content |
|---|---|
| ID | U13-F6 |
| Severity | minor (should-fix; outside this unit's clause, found by the implementer) |
| Status | confirmed |
| Requirement | PLG-912 (conformance parts placed by milestone), PLG-905, PLG-906 |
| Where | `tests/cli/test_placement.py:69` (`commands = {command.name for command in PRODUCTION_COMMANDS}`) |
| Scenario | `CommandSpec` has the fields `tool`, `words`, `positionals` (checked: `CommandSpec(("search",), "search").name` raises `AttributeError`). The line runs only because `PRODUCTION_COMMANDS` is empty; the first production tool command (P6) makes the test fail with `AttributeError`. Two more faults sit behind it: `approve` and `privacy set`, two of the three commands `PART_COMMANDS` waits for, are commands with no tool (`LocalCommand`), which this set never reads, so once fixed for `CommandSpec` alone the check would still say `approve` is not a command after it ships; and `privacy` is the first word of `privacy set`, so comparing whole command lines would never match it |
| Evidence | The check above; `PART_COMMANDS` and `LOCAL_COMMANDS` read side by side |
| Suggested fix | Build the set from both tables and every leading run of words: `{" ".join(c.words[:i]) for c in (*PRODUCTION_COMMANDS, *LOCAL_COMMANDS) for i in range(1, len(c.words) + 1)}`, through a helper the test calls. Exit test: `test_command_names_cover_tool_and_local_commands__PLG_912`: the helper given one `CommandSpec(("search",), "search")` and one `LocalCommand` with words `("privacy", "set")` returns a set holding `search`, `privacy` and `privacy set`; it fails on the current line with `AttributeError` |

## U13-F7: a line with many findings is printed once per finding

| Field | Content |
|---|---|
| ID | U13-F7 |
| Severity | minor |
| Status | confirmed |
| Requirement | PLG-269 ("prints for each finding the rule, the line and the masked text"); SEC-065 (the scan's own cost is bounded; the command's output is not) |
| Where | `src/retrellysrag/cli/secrets.py:135-141` (one row per finding, each with the whole line; `text.count("\n", 0, finding.start)` per finding) |
| Scenario | A minified file is one line. 300 AWS key ids on one 6,299-character line print 1,898,185 characters (the line 300 times); the output grows with findings times line length, and the line count costs file length times findings. A 1 MB minified configuration with 1,000 findings prints about 1 GB |
| Evidence | Probe `test_line_with_many_findings_output_size`: `assert 1898185 < 314950` failed |
| Suggested fix | Print each shown line once with the rules found on it, or cut the shown text to a window around the finding (and say it was cut); compute line numbers in one pass. Exit test: the probe's file prints at most a small multiple of the line's length |

## U13-F8: smaller defects of the error path and of STO-348's listed limits

| Field | Content |
|---|---|
| ID | U13-F8 |
| Severity | minor |
| Status | confirmed |
| Requirement | MST-100, PLG-311 (hint); STO-348; `.claude/rules/testing.md`, "Guard scans are heuristics" (a scan lists its known limits, with a test each) |
| Where | `src/retrellysrag/cli/secrets.py:174` with `src/retrellysrag/ingest/codes.py:70-75`; `tests/storage/test_authorizer_scan.py:19-31` and `:54-57` |
| Scenario | (a) A scan failure in `secrets test` prints `ING_SCAN_FAILED` with its ingestion hint, "Run `retrellys secrets test` on the file to see the failure; nothing of the document was stored": the hint sends the person to the command that just failed and speaks of a document store the command never touched. (b) The scan allows `<x>.set_authorizer(self._authorize)` inside any class named `_WriteWatch` in `storage/corpus.py`, nested ones included: a class `Other` holding a nested `_WriteWatch` whose method calls `c.set_authorizer(self._authorize)` is reported allowed (`[(6, True)]`). The `allowed == 2` count catches an added call today, but the docstring does not list the limit and no test shows it |
| Evidence | (a) the hint text in `ingest/codes.py`; (b) `authorizer_uses` run on that source printed `[(6, True)]` |
| Suggested fix | (a) Pass a hint for this command's failure (the catalogue's hint is fixed per code, so either a detail line naming the next step, such as reporting the failure, or a spec row for a command-specific code); (b) require the class to be a top-level class of the module, or list the limit in the docstring with a test in `test_scan_known_limits__STO_348`. Exit test: for (b), the nested-class source above is refused, or asserted allowed in the limits test |

## The three spec questions

1. **`--rules <name>`.** The reading "run only these rule ids" fits SEC-066's purpose, and a
   name that is no rule in force being `PLG_USAGE` without echoing it is sound. But the
   reading must say that the named rules filter what is shown, never what is masked
   (U13-F1). Recommend one sentence in PLG-269: "`--rules` shows the findings of the named
   rules only; every line shown is masked with all rules in force." That is a spec edit with
   a `CH-NNN` row, for the coordinator.
2. **PLG-312 for this command.** Yes, it applies: the masked lines are document-derived text
   and the command can be run through a shell (PLG-323). The escaping of controls in every
   form is a sound stop-gap. The gap is that P6's content excludes this command; see
   U13-F5.
3. **Formats that need a parser.** Reading the file as text is acceptable for M1 only if the
   person is told: a PDF or Office file prints `secrets found: 0` for secrets ingestion would
   find in its extracted text, and for converted formats line numbers differ from the run
   report's, which count lines of the extracted text (DAT-124). Recommend that the command
   print a notice for a file whose format ING-117 sends to a parser ("scanned as raw bytes;
   ingestion scans the extracted text"), and that PLG-269 state it. Running the parser pool
   in the CLI process is heavier than this command needs. The decode gap of U13-F4 is
   separate and should be fixed either way.

## Checked and found sound

- No value, hash or character of a finding in any path tried: the human and `--json` rows,
  the usage error (fixed reason, no path, no typed rule name), the configuration error, the
  scan-failure path (exception type only; the probe's message carrying file text did not
  print), `--debug` (only `config layer=... keys=N` lines), the `--quiet` forms.
- A private-key block, with LF and with CRLF: the header line is shown, the body lines are
  masked (`\r` inside a finding becomes `*`, a cosmetic trailing `*` on the header line);
  invalid UTF-8 and binary bytes: U+FFFD, and NUL and ESC shown as `<U+XXXX>`.
- SEC-194's characters: every range it lists is category `Cc` or `Cf`, which `_printable`
  escapes; C1 controls (U+0085, U+009B) included.
- Never "no secrets": `secrets found: N` and SEC-066's sentence on every success path, human,
  `--json` and `--quiet`; error paths print neither.
- No corpus, registry or database: the CLI reads only `config.toml` through
  `ConfigService.snapshot` (no project or corpus layer exists in that service; writes and
  locks are only on its write path); every `sqlite3` open in `src/` goes through
  `sqlite3.connect`, so the test's trap covers them; the data home stays empty or absent.
- Exit codes: 0 with or without findings, 2 for `PLG_USAGE`, 1 for `CFG_FILE_INVALID` and
  `ING_SCAN_FAILED` (both not retryable), Ctrl-C propagates to `entry`, which prints no
  traceback and exits 130 (PLG-300).
- `main`'s dispatch of a `LocalCommand` stays inside the `UsageError` handler and `--debug`;
  `rules_in_force` is the public form of `_active_rules` plus the entropy rule and matches
  what `scan` runs; the extra allowed module in `test_placement.py` is the one the command
  needs.
- STO-348's scan: exactly two allowed calls hold at HEAD (`storage/corpus.py`, install and
  re-install); removing the re-install in a scratch worktree failed
  `test_only_write_watch_calls_set_authorizer__STO_348` (`allowed == 2`); the planted
  `set_authorizer(None)` cases and the refused forms are each asserted; the two listed limits
  each have a test.
- Test cost: all 17 tests run in well under a second; the `HOME` change and `chdir` use
  `monkeypatch`.
