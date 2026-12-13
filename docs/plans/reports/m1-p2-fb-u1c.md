# M1 P2 FB-U1c: fix batch for review unit U1 (secret scan)

Findings U1-F14 to U1-F17 and T9-3, from "Re-review FB-U1b" and its audit in
`docs/plans/reviews/m1-p2-u1-secret-scan.md`. SEC-065 was already reworded (CH-078); no spec
edited. Not committed.

## Items handed over

| Item | How it was met | Test |
|---|---|---|
| U1-F15 (invariant K) | Each keyword of the rule file runs in lower, upper and mixed case through the three places a keyword decides a finding; `API_KEY = <uuid>`, `TOKEN <24-char token>`, `export API_TOKEN=<token>` and a mixed-case `PaSsWoRd` line are in the corpus, re-pinned under version "1". Code unchanged | `test_keywords_count_in_any_letter_case__SEC_060__SEC_061`, `test_scan_code_is_tied_to_the_rules_version__SEC_064` |
| U1-F14 | Both refusal messages end `; SEC-065; spell the group out or use a character class` (`_HINT`) | `test_refusals_suggest_spelling_the_group_out_or_a_class__SEC_063__SEC_065` (nested and alternation, extra rule and allow-list regex; a regex that does not compile carries no hint) |
| U1-F16 | The look-back 120 is `_DATA_URI_LOOKBACK`, in `SCAN_CONSTANTS`; the corpus gains data URIs with a long media type (82 characters), a head of exactly 100 and one of 101; the pin comment says it sees upper-case module constants and sampled behaviour only | `test_data_uri_head_up_to_100_characters_is_excluded_at_any_distance__SEC_061` (new, direct), the pin test |
| U1-F17 | `_compile`'s docstring names the slow forms (unbounded run before a literal, greedy or lazy; adjacent repeats, degree growing with their number) and no longer says "mild" or "cubic" for them; the help of both keys names them | `test_pattern_key_help_names_the_rewrite_and_the_slow_forms__SEC_065__CFG_103` |
| T9-3 | `_number` takes 0 and refuses negatives; message "must be a non-negative int/float" | `test_scan_number_accepts_zero_and_refuses_a_negative__SEC_060__CFG_102` (one case per key), `test_a_zero_number_means_no_minimum_or_no_analysis__SEC_060__CFG_102`, and the extended `test_secret_scan_settings_agree_with_the_rule_set__SEC_060` (registry and `load_rules` agree on 0 and on -1) |

## Files changed

`src/retrellysrag/security/secrets.py`, `src/retrellysrag/config/keys_ingest.py` (the two
`_EXPECTED` strings only), `tests/security/test_secrets.py`, `tests/config/test_keys_ingest.py`.
`secret_rules.toml` is unchanged (version "1", table hash unchanged).

## Requirements now covered

SEC-060, SEC-061 (keyword case; data-URI window), SEC-063 and SEC-065 (refusal hint, help),
SEC-064 (scan pin re-pinned), CFG-102 (zero), CFG-103 (help).

## Red run (before the fix, new tests against the previous commit's `src/`, scratch worktree)

`9 failed, 95 passed`:

- `test_scan_number_accepts_zero_and_refuses_a_negative__SEC_060__CFG_102[...]` (4 cases):
  `ValueError: ingest.secrets.max_line_chars must be a positive int` on `load_rules` with 0
- `test_a_zero_number_means_no_minimum_or_no_analysis__SEC_060__CFG_102`: same error
- `test_refusals_suggest_spelling_the_group_out_or_a_class__SEC_063__SEC_065`:
  `assert 'spell the group out or use a character class' in 'extra rule x.n: the regex has a
  nested quantifier (a repeat {1,} holds a repeat); SEC-065'`
- `test_scan_code_is_tied_to_the_rules_version__SEC_064`: the pin (corpus and constants changed)
- `test_pattern_key_help_names_the_rewrite_and_the_slow_forms__SEC_065__CFG_103`: the old
  expectation text ends "with no nested quantifier"
- `test_secret_scan_settings_agree_with_the_rule_set__SEC_060`: `load_rules({key: 0})` refused

The K test and the data-URI test pass on the old code, because the code was right (U1-F15 is a
test gap): their power is shown by planted faults below.

## Planted faults (scratch worktree of the previous commit with the new `src/` and tests copied in)

Command per row: the scratch worktree's `python -m pytest -n 0 -p no:randomly --timeout=120
tests/security/test_secrets.py tests/config/test_keys_ingest.py`, `PYTHONPATH` set to the
worktree's `src` and root; baseline `104 passed`.

| Fault (one line in `src/`) | Result |
|---|---|
| Drop `re.IGNORECASE` from `_keyword_finder` | 2 failed: `test_keywords_count_in_any_letter_case__SEC_060__SEC_061`, `test_scan_code_is_tied_to_the_rules_version__SEC_064`. Probe on the fault: all three places fail on their own (assigned with UUID, keyword lifting an exclusion, entropy keyword), 6 of 6 cases each |
| `start - _DATA_URI_LOOKBACK` -> `start - 30` (literal window) | 2 failed: the data-URI test and the pin |
| `_DATA_URI_LOOKBACK = 120` -> `30` | the same 2 |
| `(?i)` removed from the `secret.assigned` regex in the rule file | 4 failed: `test_each_assigned_keyword_is_a_finding__SEC_060`, the K test, the rule-file pin, the scan pin |
| `{_HINT}` removed from the nested-quantifier message | the hint test fails |
| `{_HINT}` removed from the alternation message | the hint test fails |
| `value < 0` -> `value <= 0` (the old rule) | 6 failed: the 4 per-key cases, the zero-means test, the config agree test |
| `value < 0` -> `value < -1` (negatives accepted) | 5 failed: the 4 per-key cases, the config agree test |
| `_secure_count` `minimum=0` -> `minimum=1` (keys_ingest) | 2 failed: `test_ingest_key_ranges__CFG_102`, the agree test |
| `\w+_secretkey, .*password` dropped from the help | the help test fails |
| the rewrite hint dropped from the help | the help test fails |

The scratch worktree was removed afterwards.

## Other callers and paths

`_number` is called only by `load_rules` (four keys); the registry validator
`_scan_rules_problem` calls `load_rules` and maps `ValueError` to the key's `_EXPECTED` text,
which never carries the value (CFG-123; unchanged test). `_compile` is called for extra rules
and allow-list `regex` only, both in the hint test. `_DATA_URI_LOOKBACK` has one use. A zero
number moves no failure elsewhere: `min_length` 0 and `base64_min` 0 let short tokens on a
keyword line fire (tested), `max_line_chars` 0 skips entropy on every line (tested).

## Commands and results

- `uv run pytest --suite pipeline --suite config` (3.13): 706 passed
- `uv run --isolated --python 3.12 pytest -n 0 tests/security/test_secrets.py tests/config/test_keys_ingest.py`: 104 passed
- `uv run pytest --serial tests/security tests/config`: 1 passed
- `uv run pytest tests/docs/test_publishable.py -n 0`: passed after the last file was written
- `uv run ruff check`: all checks passed; `uv run ruff format` applied to my files
- The full parallel run was not run (other agents work in the tree; the coordinator runs it)

## Deviations and assumptions

1. "Help text" of the two keys: the registry has no help field (`KeySpec` holds none); the
   text a user sees is the `expected` of a refusal, built from `_ALLOWLIST_EXPECTED` and
   `_EXTRA_EXPECTED`. I put the rewrite and the slow forms there (shared `_REGEX_HELP`), and
   dropped the phrase "no nested quantifier", which no longer states the check (U1-F14). If the
   owner wants a separate help field, that is a registry change, not made here.
2. The data-URI test (`..._at_any_distance__`) is new beyond the batch's list, because the pin
   alone detects a change but does not state the rule.
3. A message wording follows SEC-065: "spell the group out or use a character class" (the spec's
   words).
4. `_HINT` is placed in `OTHER_CONSTANTS` (a message, not a finding-changing value).
5. `NaN` and infinity for the two float keys are still accepted by `_number` (as before this
   batch); not in scope.

## Proposed CH rows

None: no plan, spec or kickoff text changed. Review-file and kickoff updates for U1-F17's
remaining item (the per-document time budget in Task 29) are the coordinator's.

## Not completed

Nothing outstanding.
