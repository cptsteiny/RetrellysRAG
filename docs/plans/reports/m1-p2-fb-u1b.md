# M1 P2 fix batch FB-U1b: secret scan, second round (review unit U1, Task 4)

Task: fix U1-F9 to U1-F13 of `docs/plans/reviews/m1-p2-u1-secret-scan.md` ("Re-review FB-U1" and
its audit). This is the second fix round on the unit, so the invariants come first and each fix
is made against them.

## Invariants and the cases each mechanism must hold

Written before any code was changed.

### Block pairing (`secret.private_key`; U1-F3, U1-F9)

The pre-FB-U1 rule was one lazy regex, `HEADER(?P<value>[\s\S]*?)FOOTER`, run with `finditer`.
Its coverage, stated exactly: from the end of the last match (or the start of the text), take the
first header; if any footer starts at or after that header's end, the value runs from the header's
end to the start of the first such footer, and the search resumes after that footer. Every header
between the taken header and the footer lies inside the value.

| # | Invariant |
|---|---|
| B1 | Every character the pre-FB-U1 regex put in a value is masked, except the characters of a header line inside it. A header line holds only the header pattern's fixed words (`-----BEGIN`, up to 40 of `[A-Z0-9 ]`, `PRIVATE KEY`, dashes), never key material, and spec 15 section 5.1 keeps the name readable |
| B2 | A block's own value is the text between its header and its footer, never stretched back over an earlier header (U1-F3's pairing case) |
| B3 | Linear in the text: two linear searches and one pass over their matches; headers with no footer cost no more than other text, and many headers before one footer cost no more either (SEC-065) |
| B4 | A footer with no header since the previous footer gives no value; headers after the last footer give no value (both as the pre-FB-U1 regex did) |

The rule chosen: each footer closes the run of headers that end before it and after the previous
footer. The last header of the run pairs with the footer (value: its end to the footer's start).
Each earlier header of the run is unclosed: its value runs from its end to the next header's
start. A run with no header gives nothing; headers after the last footer give nothing.

Cases the tests must hold (an earlier round broke the ones marked):

| Case | Text | Required values |
|---|---|---|
| P1 | `H b F` | `b` |
| P2 (broken by FB-U1, U1-F9 case 2) | `H1 b1 H2 b2 F` (a truncated key, then a full one) | `b1` and `b2`; the `H2` line readable |
| P3 (U1-F9 case 1) | `H1 b1 H2 b2 F b3 F` | `b1` and `b2`; `b3` not a block value (the old regex did not mask it either) |
| P4 | two blocks | two values |
| P5 | a lone footer, `F b F` | none |
| P6 | headers only | none, linear |
| P7 | many headers, one footer at the end | one value per header, linear |
| P8 | a legacy encrypted PEM body (`Proc-Type`, `DEK-Info` lines with hyphens) | the body |
| P9 | CRLF line ends | the body; every `\n` kept by the mask |
| P10 | a footer that begins inside the header's own trailing dashes | not paired with that header |
| P11 | a body of `...` (a shape shown in documentation) | none (placeholder) |
| P12 | B1 checked mechanically: for every case above, the old regex's value positions minus header-line positions are a subset of the new masked positions | holds |

### User-regex check (`_compile`; U1-F5, U1-F10, U1-F11)

| # | Invariant |
|---|---|
| R1 | A user regex (extra rule, allow-list `regex`) that can backtrack catastrophically through a repeat inside a repeat is refused: an outer repeat with maximum above 1 holding an inner repeat whose count varies (`(a+)+b`, `x(?:y\|z*)*`, `^(?:ab+)+$`, `(?:-?[A-Z0-9])+`, `(?:[0-9a-f]{1,4}-)+`) |
| R2 (U1-F10) | An inner repeat of fixed count (`{n}`) matches one way, so it is not counted; what it holds is still checked (`(?:[0-9a-f]{4}-){3}[0-9a-f]{4}` accepted; `(?:(?:a+){2})+` refused) |
| R3 (U1-F11) | A repeat with maximum above 1 over an alternation is refused for user regexes. Deciding whether two branches can match the same text is not simple (case folding, classes, nested groups, lookarounds), so every alternation the parser keeps as branches is refused under such a repeat, bounded or not (`(?:a\|a){30}b` is exponential too). An alternation of single characters is parsed as a class and is accepted (`(?:a\|b)*c`) |
| R4 | The bundled rules pass both checks (a test) |
| R5 | `nested_quantifier`'s own contract (used by Task 6 through `tests/support/regex_check.py`) changes only by R2; the alternation check is a separate function so Task 6's patterns are not refused by a rule the dispatch scoped to user regexes |

### `secret.assigned` operator (U1-F6, U1-F12)

`:=`, `=>`, `:` and a single `=` are assignments; `==`, `===`, `!=`, `<=`, `>=` are comparisons,
spaced or not, and give no finding.

### Version pin (U1-F8, U1-F13)

| # | Invariant |
|---|---|
| V1 | A change to the rule file's tables under the same `version` fails (kept from FB-U1) |
| V2 (U1-F13) | A change to a finding-changing constant of `secrets.py` (the 76-character base64 line, the base64 alphabet, the data-URI head, the excluded hex lengths, the UUID and hex patterns, the entropy and line-length defaults, the marker) under the same `version` fails |
| V3 (U1-F13) | A change in code to which rules get the encoded-data exclusions, or to block pairing, under the same `version` fails: a pinned digest of the findings of a fixed corpus that holds each exclusion and boundary case |

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| U1-F9: an unclosed header's body is masked as before FB-U1, linear; docstring and rule-file comment match | The run rule above (B1 to B4) in `_block_spans`; module docstring, `_block_spans` docstring and the rule file's `end` comment state it | `test_unclosed_header_body_runs_to_the_next_header__SEC_060__SEC_065`, `test_block_rule_masks_all_the_old_lazy_regex_masked__SEC_060` (13 cases, the old lazy regex as oracle), `test_many_headers_before_one_footer_scan_in_linear_time__SEC_065`, `test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065` (changed) |
| U1-F10: fixed-count repeats accepted | `_contains_repeat` does not count a repeat whose minimum equals its maximum, and still looks inside it | `test_fixed_count_repeat_in_a_user_regex_is_accepted__SEC_063__SEC_065` |
| U1-F11: overlapping alternation under a repeat refused; `_compile`'s docstring corrected | New public `repeated_alternation`; `_compile` refuses with "the regex repeats an alternation (...); SEC-065". Exact overlap is not decided (R3): every alternation the parser keeps is refused under a repeat whose maximum is above 1, bounded or not; the docstring says so. `_compile`'s docstring now names the two limits left and their cost | `test_repeat_over_an_alternation_in_a_user_regex_is_refused__SEC_063__SEC_065` (5 items), `test_alternation_of_single_characters_or_outside_a_repeat_is_accepted__SEC_063` |
| U1-F12: `password==value` is no finding | `secret.assigned` operator `(?::=\|=>\|:\|=(?!=))`; `secret.connection_string` `Password=` gains `(?!=)` too (deviation 2) | `test_comparison_is_not_an_assignment__SEC_060` |
| U1-F13: version pin covers the finding-changing constants and code | Pinned per version: the values of `SCAN_CONSTANTS` (the 76 line length, base64 alphabet, data-URI head, hex lengths, UUID and hex patterns, entropy and line-length defaults, marker, entropy rule id) and the findings of a fixed corpus (every exclusion and boundary case, the encoded-data scope under an extra rule, the block cases, the operators, placeholders, the marker). Every module constant of `secrets.py` must be listed as finding-changing or not | `test_scan_code_is_tied_to_the_rules_version__SEC_064` |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/security/secrets.py` | `_block_spans` run rule; `_contains_repeat` looks through fixed counts; `_contains_branch`, `_find_repeated_branch`, public `repeated_alternation`; `_compile` refuses a repeated alternation; docstrings of the module, `nested_quantifier` (fixed counts; the alternation limit now covered for user regexes; `a*a*b` is cubic in a run, not quadratic as it said), `repeated_alternation`, `_compile`, `_block_spans` |
| `src/retrellysrag/security/secret_rules.toml` | `end` comment states the run rule; `secret.assigned` operator `(?::=\|=>\|:\|=(?!=))`; `secret.connection_string` `=(?!=)`. `version` stays `"1"` (deviation 3) |
| `tests/security/test_secrets.py` | 8 new test functions (24 items), helpers `pk_head`, `pk_tail`, `truncated_body`, `block_cases`, `private_key_positions`, `scan_constants`, `behaviour_corpus`, `scan_behaviour_digest`, the oracle `OLD_PRIVATE_KEY`, `PK_HEADER`, `SCAN_CONSTANTS`, `OTHER_CONSTANTS`, `SCAN_BEHAVIOUR_SHA256`; `RULE_TABLES_SHA256["1"]` re-pinned; two tests changed (below) |
| `tests/support/regex_check.py` | Docstring names `repeated_alternation` beside `nested_quantifier`; exports unchanged |

Other callers: `grep` finds `nested_quantifier` only in `secrets.py`, `tests/support/regex_check.py`
and the test file; `_compile` is called by `_allow_entry` (allow-list `regex`) and `_extra_rule`
(extra rules), each covered by the F10 and F11 tests (an allow-list item in each). `_block_spans`
has one caller, `_rule_spans`, for the one block rule. `nested_quantifier`'s contract changed
only by R2 (it now accepts fixed-count inner repeats), so Task 6's injection patterns through
`assert_no_nested_quantifier` are checked as strictly as before for every other shape; the
alternation check is not applied to them (R5).

Does a fix move the failure elsewhere? U1-F9: the unclosed header's value ends at the next
header, so it never covers a later key's header line and never merges into the later block's
value (the oracle test's second clause, no header character masked). Text between two footers
with no header (case P3's `b3`) is not a block value, as before FB-U1; only the entropy rule can
see it. U1-F11: refusing more user regexes moves the cost to the user, who rewrites the rule
(see deviation 1).

## Requirements covered by passing tests

SEC-060 (block pairing, operators), SEC-063 (user regex checks), SEC-064 (version pin of file,
constants and findings), SEC-065 (linear pairing, regex shapes refused), with the existing
SEC-061, SEC-066, SEC-070, SEC-080 and ING-091 tests still passing.

## Red runs

Pre-change code, the new tests (`uv run pytest tests/security/test_secrets.py -n 0 -q -p no:randomly --tb=line -m "not slow" -k "comparison or unclosed_header_body or old_lazy or many_headers or pairs_with"`): `9 failed, 8 passed`.

```
FAILED test_comparison_is_not_an_assignment__SEC_060
    AssertionError: password==hunter2hunter2
FAILED test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065
    assert ['\npWd6qfV6a...Lu7iXJqbkX\n'] == ['\nonly a he...Lu7iXJqbkX\n']
FAILED test_unclosed_header_body_runs_to_the_next_header__SEC_060__SEC_065
    assert ['\npWd6qfV6a...Lu7iXJqbkX\n'] == ['\nakM7OMnTP...Lu7iXJqbkX\n']
FAILED test_block_rule_masks_all_the_old_lazy_regex_masked__SEC_060[truncated_then_block]
    AssertionError: [31, 32, 33, 34, 35]      (positions the old regex masked, not masked now)
FAILED ...[two_heads_two_feet], [three_unclosed_then_block]: [31, 32, 33, 34, 35]
FAILED ...[mixed_kinds]: [30, 31, 32, 33, 34];  ...[prose_between]: [37, 38, 39, 40, 41]
FAILED test_many_headers_before_one_footer_scan_in_linear_time__SEC_065
    assert ['secret.private_key'] == ['secret.priv...ate_key', ...]  (1 value for 4,000 headers)
```

The 8 oracle items that passed are the cases FB-U1 already held (block, two blocks, lone footer,
headers only, block then unclosed, CRLF, glued footer, head-foot-foot).

Pre-change code, the regex tests (`-k "fixed_count or alternation"`): `6 failed, 2 passed`.

```
FAILED test_fixed_count_repeat_in_a_user_regex_is_accepted__SEC_063__SEC_065
    ValueError: allow-list regex: the regex has a nested quantifier (a repeat {2,2} holds a repeat); SEC-065
FAILED test_repeat_over_an_alternation_in_a_user_regex_is_refused__SEC_063__SEC_065[settings0..4]
    Failed: DID NOT RAISE ValueError   (5 times)
```

The `-k` matched 8 items. The 2 that passed: `test_alternation_of_single_characters_or_outside_a_repeat_is_accepted__SEC_063`
(the old code refused no alternation, so it passes there; its power is faults F11b and F11c) and
the existing `test_known_limit_overlapping_alternation_passes__SEC_065`, which passes on both
codes (`nested_quantifier` itself still does not report the shape).

U1-F13: a pin test has no meaningful red run on the code before the change (its hash is taken
from the code). Its red is the review's fault: with `_BASE64_LINE_MIN = 80` under version `"1"`,
`test_rule_file_content_is_tied_to_its_version__SEC_064` (FB-U1's pin) passes and
`test_scan_code_is_tied_to_the_rules_version__SEC_064` fails (fault F13a below).

## Guards and branches added

| Guard or branch | Named failure | Test | Mutant it fails on |
|---|---|---|---|
| Each earlier header of a run gets a value (run loop over `range(run_start, i)`) | U1-F9 | unclosed-header test, oracle test (5 items), pairing test | F9a |
| An earlier header's value stops at the next header | U1-F3 kept (no stretch), B2 | same | F9c |
| The stop is the next header in the run list, found in O(1) | SEC-065, B3 | `test_many_headers_before_one_footer_scan_in_linear_time__SEC_065` | F9b |
| Fixed-count inner repeat not counted | U1-F10 | fixed-count test | F10a |
| Fixed-count repeat still looked through | R2 | fixed-count test (`(?:(?:a+){1})+b`) | F10b |
| `_compile` refuses a repeated alternation | U1-F11 | alternation-refused test (5 items) | F11a |
| Only repeats with maximum above 1 count | R3 (`?` is not a repeat of choices) | accepted-alternation test | F11b |
| Only parser-kept branches count, not classes | R3 | accepted-alternation test | F11c |
| Bounded repeats count too (`{30}`) | R3 | alternation-refused test (`(?:a\|a){30}b`) | F11d |
| `secret.assigned` single `=` only | U1-F12 | comparison test | F12a |
| `secret.connection_string` single `=` only | U1-F12 (same scenario) | comparison test | F12b |
| Constants pinned | U1-F13 | scan-code version test | F13a, F13d, F13f |
| Findings pinned | U1-F13 | scan-code version test | F13b, F13c |
| Every module constant classified | U1-F13 (a new constant cannot slip past) | scan-code version test | F13e |
| Bundled rules pass `repeated_alternation` | R4 | `test_patterns_have_no_nested_quantifier__SEC_065` (changed) | R4 |

No error-catching boundary was added: `load_rules` raises `ValueError` for a bad setting, as
before.

## Planted faults

Each is a one-line change in the scratch worktree `fbu1b-wt-7c3e91` (a uniquely named directory
under the session scratchpad; `pwd` checked before each mutation run), made with
`git worktree add --detach` at HEAD and holding the four changed files. Command per fault: the
project venv's Python, `PYTHONPATH` set to the worktree's `src` and root,
`PYTHONDONTWRITEBYTECODE=1`, the worktree's `src` `__pycache__` directories deleted before the
edit, and `python -m pytest -n 0 -q -p no:cacheprovider -p no:randomly --tb=no --timeout=60
tests/security/test_secrets.py::<tests>`, the file restored from a copy after each. Control: the
unchanged worktree gave `79 passed`, and the import resolved to the worktree's `secrets.py`.
The worktree was removed afterwards (`git worktree remove --force`).

| # | Fault | Tests run | Result |
|---|---|---|---|
| F9a | `for k in range(run_start, i):` to `range(max(run_start, i - 1), i)` (only the last header pairs: FB-U1's rule) | unclosed-header, oracle (13), pairing | 7 failed, 8 passed (unclosed-header, 5 oracle items, pairing) |
| F9b | `stop = ...` to `min([h.start() for h in heads if h.start() >= heads[k].end()] + [foot.start()])` (quadratic) | many-headers linear test | 1 failed (2.16 s, ratio) |
| F9c | `stop = foot.start()` (unclosed value runs to the footer) | unclosed-header, oracle (13), pairing | 7 failed, 8 passed |
| F10a | `if op in _REPEATS and av[0] != av[1]:` to `if op in _REPEATS:` | fixed-count test | 1 failed |
| F10b | look-through only for non-repeats (`if op not in _REPEATS and any(...)`) | fixed-count test | 1 failed |
| F11a | second `if problem is not None:` in `_compile` to `if False:` | alternation-refused (5) | 5 failed |
| F11b | `high > 1` to `high > 0` in `_find_repeated_branch` | accepted-alternation test | 1 failed |
| F11c | `op == BRANCH` to `op in (BRANCH, IN)` | accepted-alternation test | 1 failed |
| F11d | `high > 1` to `high == MAXREPEAT` (unbounded only) | alternation-refused (5) | 1 failed, 4 passed (the `{30}` item) |
| F12a | operator back to `(?::=\|=>\|[:=])` | comparison, rule-file version | 2 failed |
| F12b | connection string `=(?!=)` removed | comparison | 1 failed |
| F13a | `_BASE64_LINE_MIN = 80` | scan-code version, rule-file version | 1 failed, 1 passed (the rule-file pin passes: U1-F13's gap; the new test fails) |
| F13b | entropy findings lose the encoded-data exclusions (`(f, False)`) | scan-code version | 1 failed |
| F13c | extra rules lose them (`encoded_exclusions=False`) | scan-code version | 1 failed |
| F13d | `DEFAULT_MIN_LENGTH = 21` | scan-code version | 1 failed |
| F13e | a new constant `_SPARE_LIMIT = 3` | scan-code version | 1 failed |
| F13f | `_DATA_URI_HEAD` loses its `\Z` | scan-code version | 1 failed |
| R4 | entropy rule regex `(?:[A-Za-z0-9+/_-]\|ab)+={0,2}` | patterns test | 1 failed |

A first run of the same faults, without deleting `__pycache__`, showed F13a and F10b passing.
F13a was a stale bytecode file (a same-size edit within the same second as the restore); with
the cache removed it fails as listed. F10b was real: `(?:(?:a+){2})+b` is caught by
`_find_nested`'s own recursion at the `{2}`, so it did not isolate the look-through; the test
gained `(?:(?:a+){1})+b`, and the rerun fails as listed.

Changed tests and their clauses:

| Test | Clause | Fault it fails on |
|---|---|---|
| `test_private_key_header_pairs_with_the_next_footer__SEC_060__SEC_065` | an unclosed header does not stretch the next block's value (now: values are the tutorial line and the body, separately) | F9c (and F9a for the new first value) |
| same | encrypted PEM body, two blocks, lone footer (unchanged clauses) | FB-U1's F3a, F3b (unchanged lines) |
| `test_patterns_have_no_nested_quantifier__SEC_065` | bundled rules pass `repeated_alternation` (added) | R4 |
| `test_rule_file_content_is_tied_to_its_version__SEC_064` | hash re-pinned for the new rule file | F12a |

## Commands and results

| Command | Result |
|---|---|
| Red runs above (pre-change code) | 9 failed, 8 passed; 6 failed, 2 passed |
| `uv run pytest tests/security/test_secrets.py -n 0 -q -p no:randomly --tb=line --durations=8` | 79 passed in 2.14 s; new scaling test 0.17 s |
| `uv run --isolated --python 3.12 pytest tests/security/test_secrets.py -n 0 -q -p no:randomly` | 79 passed (the findings digest is the same on 3.12) |
| `uv run pytest tests/security/test_secrets.py -n 4 -q -p no:randomly`, five times | 79 passed each time |
| `-k linear_time`, five times beside 6 CPU-bound processes | 3 passed each time |
| `uv run pytest --suite pipeline -q` | 435 passed, 2 errors: collection of `tests/config/test_keys_ingest.py` and `tests/ingest/test_codes.py`, Task 9's untracked red tests whose modules do not exist yet (not my files) |
| `uv run pytest --suite pipeline -q --ignore=<those two>` | 435 passed |
| `uv run pytest --suite pipeline --serial -q --ignore=<those two>` | 2 passed, 2532 deselected |
| `uv run pytest tests/security/test_secrets.py --serial -q` | exit 5, 79 deselected: the file has no `serial` test |
| `uv run ruff check` and `uv run ruff format --check` on the three Python files | All checks passed; 3 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` (after the last file) | 167 passed |

Other agents work in the tree (Task 9, a re-review, a supply-chain fix batch), so only my suites
ran, not the whole tree; the coordinator runs the full suite and Python 3.12.

## Deviations and assumptions

| # | Deviation or assumption | Spec or brief text |
|---|---|---|
| 1 | U1-F11's check refuses every alternation the parser keeps under a repeat whose maximum is above 1, bounded or not, also when the branches cannot overlap (`(?:ab\|cd)+`, `(?:ab\|cd){3}`). Deciding overlap exactly was judged not simple (case folding, classes, nested groups, lookarounds). Bounded repeats are included because `(?:a\|a){30}b` is exponential too; the brief named "unbounded" | Brief: "if exact detection is not decidable simply, refuse any unbounded repeat over an alternation in a user rule and say so in the docstring" |
| 2 | U1-F12 also changes `secret.connection_string` (`Password=` gains `(?!=)`): without it `password==value` stays a finding (a connection-string value `=value`) and the finding's scenario, a comparison masked in stored text, is not cured | Spec 15 section 5.1: "`AccountKey=`, `SharedAccessKey=`, `Password=` inside a connection string"; review U1-F12 scenario |
| 3 | `version` stays `"1"`; `RULE_TABLES_SHA256["1"]` is re-pinned and `SCAN_BEHAVIOUR_SHA256["1"]` pinned, as FB-U1 did, since nothing is released. The coordinator may prefer `"2"` (then the golden test's `configured.version == "1"` line changes too) | Review U1-F8: "Before the first release the bump can be skipped by updating the pinned hash on purpose" |
| 4 | Header lines inside the old regex's value (an inner header such as `H2` in `H1 b1 H2 b2 F`) are no longer masked; every body character still is. A header line matches only the header pattern's fixed words | Spec 15 section 5.1: "Only the value is a finding. The key name stays readable" |
| 5 | Text between two footers with no header between them (`b3` in `H1 b1 H2 b2 F b3 F`) is not a block value, as before FB-U1; the stack rule the review sketched would pair the second footer with `H1` and overlap the first value | Review U1-F9, case (1) |
| 6 | The behaviour digest uses entropy values at least 0.09 away from each minimum, so it does not depend on the last bits of a float; it matched on 3.12 and 3.13 here; Windows and Linux are left to CI | SEC-060 thresholds |
| 7 | `nested_quantifier`'s docstring said `a*a*b` costs quadratic time; measured cubic for a search (0.53 s, 3.98 s, 33.6 s at 2,000, 4,000, 8,000 characters); corrected | Review U1-F11 asked for `_compile`'s docstring to name the remaining limits |

## Proposed changes rows

No plan, spec or kickoff text was changed. One proposal:

| Files | Change | Why |
|---|---|---|
| `docs/specs/12-configuration.md` (help of `ingest.secrets.rules.extra` and `ingest.secrets.allowlist`) | Say that a user regex is refused when a repeat holds a repeat of varying count or an alternation (an alternation of single characters is a class and is fine), with the rewrite: spell the groups out, or use a class | Review U1-F10 and U1-F11 suggested fixes ("carry it to the spec 12 key help"); the refusal message names SEC-065 |

## Not done

- The spec 12 key help (above) is a spec edit outside my files.
- The whole-tree run and Python 3.12's full run are the coordinator's.
