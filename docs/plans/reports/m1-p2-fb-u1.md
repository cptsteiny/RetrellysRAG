# M1 P2 fix batch FB-U1: secret scan (review unit U1, Task 4)

Task: fix findings U1-F1 to U1-F6 and U1-F8 of `docs/plans/reviews/m1-p2-u1-secret-scan.md`, and
state the path form in `scan`'s docstring (the review's note on deviation 6). U1-F7 was settled by
the coordinator in the spec (CH-068); nothing was done for it here. Python 3.13.18, macOS.

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/security/secrets.py` | Standard-base64 line test; encoded-data exclusions limited to `secret.entropy` and extra rules; per-line facts computed once (`_Lines.info`, `_LineInfo`), keyword positions in place of per-finding slices; block rules (header and footer paired in one pass); `nested_quantifier` moved here from `tests/support/regex_check.py`, and `_compile` refuses a user regex with a nested quantifier; module and `scan` docstrings |
| `src/retrellysrag/security/secret_rules.toml` | `secret.private_key` is a block rule (`regex` header, `end` footer); `secret.assigned` accepts `:=` and `=>`; comments on `end` and on the version test. `version` stays `"1"` (deviation 4) |
| `tests/support/regex_check.py` | Now re-exports `nested_quantifier` from `secrets.py` and keeps `assert_no_nested_quantifier`; the names Task 6 imports are unchanged |
| `tests/security/test_secrets.py` | 16 new test items (11 functions), one changed test, helpers `spec_keywords`, `long_prefix_tokens`, `best_time`, `assert_linear`, `many_findings_line`, `unclosed_headers`, `rule_tables_digest`, and the pinned `RULE_TABLES_SHA256` |

No other caller: `grep` finds `scan`, `mask_text`, `load_rules`, `security.secrets` and
`regex_check` only in these four files.

## Per finding

### U1-F1 (blocker): a listed token alone on a line was dropped

Change: `_BASE64_LINE` is `[A-Za-z0-9+/]+={0,2}` (standard base64, as SEC-061 says). The
encoded-data exclusions (base64 line, data URI) apply only to `secret.entropy` and extra-rule
findings (`_Rule.encoded_exclusions`, carried per raw finding). The UUID and exact-hex-digest
exclusions and the placeholders still apply to every rule. Report deviation 4 of Task 4 is
replaced by this (deviation 1 below).

Tests:
- `test_prefix_token_alone_on_a_long_line_is_found__SEC_060__SEC_061__SEC_080[sk_ant|sk_proj|github_pat|pypi]`:
  each token (`sk-ant-api03-` plus 95, `sk-proj-` plus 156, `github_pat_` plus 82,
  `pypi-AgEIcHlwaS5vcmc` plus 160; all built at test time) alone on its line is found by `scan`,
  and `mask_text` masks it alone and in `"My key:\n<token>\n"`.
- `test_encoded_data_exclusions_hold_only_for_entropy_and_extra_rules__SEC_061`: `AIza` plus 72
  letters and digits (76 standard-base64 characters) alone on a line is found; a `ghp_` token
  straight after `data:text/plain,` is found; an extra rule's and the entropy rule's findings on a
  76-character base64 line are still excluded (and found on 75 characters); an 80-character
  base64url line (with `-` or `_`) is an entropy finding.

Red run (pre-change code):
```
FAILED ...::test_prefix_token_alone_on_a_long_line_is_found__SEC_060__SEC_061__SEC_080[sk_ant]
    assert [] == ['sk-ant-api0...lMExFsW1vcO5']
(and the same for sk_proj, github_pat, pypi)
FAILED ...::test_encoded_data_exclusions_hold_only_for_entropy_and_extra_rules__SEC_061
    assert [] == ['AIzarioWoUk...Xpv4EKamZtVH']
```

The four prefix-token tests are defence in depth: with only one of the two guards removed they
pass, since the other guard still holds (fault F1a below: "1 failed, 4 passed"); they fail when
both are absent, which is the pre-change code. Each guard alone is pinned by the encoded-data
test (F1a, F1b).

### U1-F2 (major): per-finding work proportional to the line

Change: `_Lines` precomputes line starts once; `span(index)` is arithmetic (no `text.find`);
`info(index)` computes, once per line, the end of the earliest keyword and the start of the
latest keyword (one `finditer` of a lookahead alternation over the line, `re.IGNORECASE`), the
marker flag and the base64-line flag; `keyword_line(rule, index)` searches a rule's line pattern
once per rule and line. "A keyword outside the finding" is
`first_keyword_end <= start or last_keyword_start >= end`, the same rule as before (a keyword
wholly before or wholly after the finding). The entropy pass walks the same line spans and uses
the same cache.

Test: `test_one_long_line_with_many_findings_scans_in_linear_time__SEC_065`: one line of 300 and of
2,400 units (`ghp_` token and a 40-character base64 token; `aws_secret_access_key token` at the
end of the line, so an uncached line search reads the whole line; `max_line_chars` raised so the
entropy pass runs). The larger scan finds 2,400 `secret.vcs_token` and 2,400 `secret.aws_secret`
findings; the best-of-3 time ratio for 8 times the text must be under 20 (linear about 8,
quadratic about 64). Measured on the fixed code: 8.2 to 8.5 over five runs; 7.6 to 8.7 with six
CPU-bound processes beside it. Not a wall-clock bound; the call takes 0.23 s, so it is unmarked.

Red run: `AssertionError: time grew 43.4 times for 8 times the text`.

### U1-F3 (major): unclosed private-key headers

A single-regex fix was measured first and rejected: a body of
`(?:[^-]|-(?!----BEGIN ))*?` stops at the next header but makes CPython's engine keep one frame
per character, 747 MB for one unclosed header before 5.6 MB of text (the old `[\s\S]*?`: 29 MB).
A bounded body (`[\s\S]{0,N}?`) stays O(headers x N) and could cut a large PGP key block.

Change: `secret.private_key` is a block rule: `regex` finds the header line, `end` the footer
line, and `_block_spans` pairs each footer with the nearest header before it that no earlier
footer took, in one pass over the two match lists. The value is the text between them, as before.
The nested-quantifier docstring now lists "an unbounded lazy run before a literal that may never
come" as a known limit, with `test_known_limit_lazy_run_before_missing_literal_passes__SEC_065`.

Tests:
- `test_unclosed_private_key_headers_scan_in_linear_time__SEC_065`: 500 and 4,000 unclosed
  headers, no finding, time ratio under 20 (measured 7.6 to 8.1).
- `test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065`: an unclosed header
  before a block does not stretch the finding back to itself; a legacy encrypted PEM body with
  `Proc-Type` and `DEK-Info` lines is the value; two blocks give two findings; a footer with no
  header gives no private-key finding.

Red run:
```
FAILED ...::test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065
    assert ['\nonly a he...Lu7iXJqbkX\n'] == ['\npWd6qfV6a...Lu7iXJqbkX\n']
FAILED ...::test_unclosed_private_key_headers_scan_in_linear_time__SEC_065
    AssertionError: time grew 60.6 times for 8 times the text
```

### U1-F4 (major): thresholds and keywords not pinned

Tests (both pass on the pre-change code, whose behaviour was right; their power is the planted
faults F4a to F4f, the six the review lists):
- `test_thresholds_hold_at_their_exact_bounds__SEC_060`: `password = hunter22` (8) found and
  `hunter2` (7) not; a 20-character token with a keyword found; a 40-character token without one
  found; `sk-ant-` plus 20 found and plus 19 not.
- `test_keyword_list_is_the_spec_list_and_each_keyword_counts__SEC_060__SEC_061`: the rule
  file's `keywords` equal the nine names read from spec 15 section 5.1's `secret.assigned` row;
  for each name, `<name> = s3cr3tvalue` and `<name> = <uuid>` are `secret.assigned` findings, a
  UUID on a line with the name is an extra rule's finding (the name lifts SEC-061's exclusion),
  and the name is the entropy rule's keyword. It also asserts that no keyword begins another,
  which the one-keyword-per-start line check needs.

### U1-F5 (minor): user regexes not checked for nested quantifiers

Change: `nested_quantifier` (with its docstring and known limits) moved to
`retrellysrag.security.secrets`; `_compile`, used for extra rules and allow-list `regex`, raises
`ValueError("<what>: the regex has a nested quantifier (<shape>); SEC-065")`. The message names
the setting and the shape, never a value.

Test: `test_nested_quantifier_in_a_user_regex_is_refused__SEC_063__SEC_065` with `(a+)+b` and
`x(?:y|z*)*` as extra rules and `^(?:ab+)+$` as an allow-list regex. Red run: three times
`Failed: DID NOT RAISE ValueError`.

### U1-F6 (minor): `:=` and `=>`

Spec 15 section 5.1 describes `secret.assigned` as "a name containing ... then `:` or `=`, then a
value of 8 or more characters", and says "Patterns are described, not listed". `:=` begins with
`:` and `=>` with `=`; the text names the assignment character, not a one-character operator, so
it allows both, and SEC-066 says the set "finds ... keyword-assigned values". The operator is now
`(?::=|=>|[:=])` (no repeat inside a repeat).

Test: `test_assigned_accepts_walrus_and_arrow_operators__SEC_060`: Go `password := "..."`, PHP
`'password' => '...',` and Ruby `password => "..."` give the value; `if password == "...":` gives
nothing. Red run: `AssertionError: password := "hunter2hunter2"`, `assert [] == ['hunter2hunter2']`.

### U1-F8 (minor): rule file tied to its version

Test: `test_rule_file_content_is_tied_to_its_version__SEC_064`: the SHA-256 of the rule file's
tables (parsed TOML as sorted JSON, so comments and line endings do not count) must equal
`RULE_TABLES_SHA256[version]`; the failure message says to bump `version` and pin the new hash.
Pinned: `"1": "9338fcbf…1b27"`. Red run: against HEAD's rule file the test fails with
`secret_rules.toml changed under the same version: bump version and pin the new hash ...`
(HEAD's tables hash to `10cffb33…f0e9a`).

### Path form in `scan`'s docstring

`scan` now says: pass `path` relative to the corpus root with `/` separators on every system,
the form the allow-list is written in; a Windows path with `\` never matches a glob such as
`docs/*`. Task 27 is the caller that must follow it.

## Guards and branches added

| Guard or branch | Named failure | Test | Mutant it fails on |
|---|---|---|---|
| `_BASE64_LINE` standard alphabet | U1-F1 | `test_encoded_data_exclusions_hold_only_for_entropy_and_extra_rules__SEC_061` | F1a |
| Encoded exclusions off for bundled non-entropy rules | U1-F1 | same | F1b |
| Encoded exclusions on for extra rules | SEC-061 kept for user rules | same | F1c |
| Encoded exclusions on for entropy | SEC-061 | `test_exclusions_and_placeholders_are_never_findings__SEC_061`, encoded-data test | F1d |
| Line facts cached once per line | U1-F2 | `test_one_long_line_with_many_findings_scans_in_linear_time__SEC_065` | F2a |
| Line pattern cached per rule and line | U1-F2 | same | F2b |
| Keyword outside the finding by positions | Task 4 deviation 3 kept | `test_exclusions_and_placeholders_are_never_findings__SEC_061` (keyword spelled inside a token) | F2c |
| Block rule pairing in one pass | U1-F3 | `test_unclosed_private_key_headers_scan_in_linear_time__SEC_065`, pairing test | F3a |
| Footer takes the nearest open header | U1-F3 | `test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065` | F3b |
| Nested quantifier refused in `_compile` | U1-F5 | `test_nested_quantifier_in_a_user_regex_is_refused__SEC_063__SEC_065` | F5a |
| Allow-list `regex` goes through `_compile` | U1-F5 | same (allow-list case) | F5b |
| `end` patterns checked for nested quantifiers | SEC-065 | `test_patterns_have_no_nested_quantifier__SEC_065` (changed) | G1 |
| Moved check still finds nesting | SEC-065 | the same test and the F5 test | G2 |

No error-catching boundary was added: `load_rules` raises `ValueError` for a bad setting, as
before; the caller (configuration) refuses the key.

## Planted faults

Each is a one-line change in a scratch worktree at HEAD (`git worktree add --detach`) holding the
four changed files, run with the project venv's Python, `PYTHONPATH` set to the worktree's `src`
and root, and
`python -m pytest -n 0 -q -p no:cacheprovider --tb=line tests/security/test_secrets.py::<tests>`.
A control run with no fault gave `55 passed`, and the import resolved to the worktree's
`secrets.py`. The worktree was removed afterwards.

| # | Fault | Tests run | Result |
|---|---|---|---|
| F1a | `_BASE64_LINE` back to `[A-Za-z0-9+/_-]+={0,2}` | 4 prefix-token items, encoded-data test | 1 failed, 4 passed (encoded-data test fails; see U1-F1) |
| F1b | bundled rules get encoded exclusions (`rule.encoded_exclusions` to `True`) | encoded-data test | 1 failed |
| F1c | extra rules lose them (`encoded_exclusions=False`) | encoded-data test | 1 failed |
| F1d | entropy loses them (`(f, False)`) | exclusions test, encoded-data test | 1 failed, 1 passed |
| F2a | `self.infos[index] = found` removed | long-line test | 1 failed (pytest-timeout at 120 s: the quadratic scan never finished) |
| F2b | `self.keyword_lines[key] = found` removed | long-line test | 1 failed in 24 s (ratio assertion) |
| F2c | outside test widened to `<= end or >= start` | exclusions test | 1 failed |
| F3a | `_block_spans` replaced by the old lazy single regex | unclosed-headers test, pairing test | 2 failed |
| F3b | `head = heads[i]` to `head = head or heads[i]` | pairing test | 1 failed |
| F4a | `secret.assigned` `{8,}` to `{9,}` | thresholds test | 1 failed |
| F4b | `len(token) < rules.entropy_min_length` to `<=` | thresholds test | 1 failed |
| F4c | `no_keyword_min_length = 40` to `44` | thresholds test | 1 failed |
| F4d | `sk-ant-[A-Za-z0-9_-]{20,}` to `{32,}` | thresholds test | 1 failed |
| F4e | `"credential"` removed from `keywords` | keyword test | 1 failed |
| F4f | `"pwd"` removed from `keywords` | keyword test | 1 failed |
| F5a | `if problem is not None:` to `if False:` | F5 test (3 items) | 3 failed |
| F5b | allow-list regex compiled by `re.compile` | F5 test (3 items) | 1 failed, 2 passed (the allow-list item fails) |
| F6 | operator back to `[:=]` | operator test | 1 failed |
| F8 | `glpat-` `{20,}` to `{21,}`, version kept | version test | 1 failed |
| G1 | `end` pattern begins `(?:-+)+END` | `test_patterns_have_no_nested_quantifier__SEC_065` | 1 failed |
| G2 | `_find_nested`: `if high > 1 and False:` | nested-pattern test, F5 test | 4 failed |
| F8 red | HEAD's `secret_rules.toml` with the new test | version test | 1 failed |

F2b first passed (the keywords sat at the start of the test line, so an uncached search stopped
at once); the test line was changed to put them at the end, and the rerun failed as listed.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest tests/security/test_secrets.py -n 0 -q -m "not slow" -p no:randomly --tb=line` (red, pre-change code) | 13 failed, 41 passed, 1 deselected |
| `uv run pytest tests/security/test_secrets.py -n 0 -q -p no:randomly --durations=6` | 55 passed in 1.95 s |
| `uv run pytest --suite pipeline -q` | 406 passed |
| `uv run pytest --suite pipeline --serial -q` | 2 passed, 2497 deselected |
| `uv run pytest --suite docs -q` | 652 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` | 167 passed |
| `uv run ruff check` and `uv run ruff format --check` on the three Python files | All checks passed; 3 files already formatted |

Other agents worked in the tree (Task 10, FB-U3 in `security/`, reviewers), so only my suites ran
(`pipeline`, `docs`), not the whole tree; the coordinator runs the full suite and Python 3.12.

## Deviations and assumptions

| # | Deviation or assumption | Spec text |
|---|---|---|
| 1 | The base64-line and data-URI exclusions no longer apply to bundled non-entropy rules (they still apply to `secret.entropy` and extra rules). The UUID and digest exclusions and placeholders apply to every rule. This narrows SEC-061's literal "Never findings without a keyword", as the review recommends; it errs toward masking | SEC-061: "Never findings without a keyword: UUIDs; hex strings of exactly 32, 40 or 64 characters ...; a line of 76 or more `[CAL]` characters that is entirely base64 (encoded data); a data URI" |
| 2 | The rule file gains an `end` key (block rule). A footer pairs with the nearest header before it, so an unclosed header before a real block is no longer masked with it | Spec 15 section 5.1: "A `-----BEGIN ... PRIVATE KEY-----` line through its `-----END` line" |
| 3 | `nested_quantifier` lives in `security/secrets.py`, not in a module of its own, because the dispatch limited my files; `tests/support/regex_check.py` re-exports it, so Task 6's import is unchanged. A later task may move it to `security/regex_check.py` | Review U1-F5: "Move the check into `src/retrellysrag/security/`" |
| 4 | `version` stays `"1"` although F6 and the block rule change the file: nothing is released, so the pinned hash was updated instead, as the review allows. The coordinator may prefer `"2"`; that needs the golden test's `configured.version == "1"` line changed (the spec 03 golden vector uses a hand-built `RuleSet` and is unaffected) | Review U1-F8: "Before the first release the bump can be skipped by updating the pinned hash on purpose" |
| 5 | `:=` and `=>` judged inside "then `:` or `=`" (see U1-F6) | Spec 15 section 5.1, `secret.assigned` |
| 6 | Keywords are found by a case-insensitive regex (`re.IGNORECASE`) at positions instead of `str.lower()` containment; for the nine ASCII keywords the result is the same except for rare non-ASCII case folds | SEC-060: "the same line holds a keyword from the `secret.assigned` list" |
| 7 | The 10 MB corpus scan is about 8% slower (6.18 against 6.69 MB/s, best of 3, this machine), from the per-line facts; reported, not asserted (Q-75) | SEC-065: "reported and not a failure until calibrated" |
| 8 | The scaling tests compare best-of-3 times of two sizes (limit 2.5 times the size factor), not a wall-clock bound; they are unmarked (0.23 s and 0.12 s calls) | Dispatch: "count operations or compare scaling" |

## Proposed changes rows

No plan, spec or kickoff text was changed. Two proposals for the coordinator:

| Files | Change | Why |
|---|---|---|
| `docs/specs/15-security-and-privacy.md` (SEC-061) | Say that the base64-line and data-URI exclusions apply to `secret.entropy` and extra rules, that "base64" there is the standard alphabet, and that a prefix rule's finding is not excluded by them | Deviation 1 (U1-F1); the spec should say what the code does |
| `docs/plans/2026-12-10-m1-p2-ingestion.md` (Task 4 / Interfaces) | Note that `nested_quantifier` is public in `security/secrets.py` and that `load_rules` refuses a nested quantifier in a user regex; Task 9's pattern validation can reuse it | U1-F5 |

## Not done, and notes

- U1-F7: settled by the coordinator (CH-068); nothing here.
- The scratchpad is shared between agents: my first worktree, named `wt`, was deleted by another
  agent mid-run. I ran `git worktree prune` (it removes only entries whose directory is gone; mine
  was the only one listed as prunable) and reran every fault in a uniquely named worktree. Unique
  scratch names per agent would avoid this.
