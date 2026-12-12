# M1 P2 Task 4: Secret scan and mask

| | |
|---|---|
| Task | Task 4 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (wave 1) |
| Requirements | SEC-060, SEC-061, SEC-063, SEC-065, SEC-066, SEC-070, SEC-080, ING-091; plus SEC-064's `secret_rules_fingerprint` (spec 03 section 4, D-114), which the task's test list carries |
| Suite | `pipeline` |
| State | Done: 39 tests pass (20 test functions); every planted fault below fails them |

## Files

| File | Change |
|---|---|
| `src/retrellysrag/security/secrets.py` | New: `ScanFinding`, `AllowEntry`, `ExtraRule`, `RuleSet` (with `fingerprint()`), `secret_rules_array`, `load_rules`, `scan`, `mask`, `mask_text`, `SECRETS_FOUND_SENTENCE` |
| `src/retrellysrag/security/secret_rules.toml` | New: `version = "1"`, the keyword and placeholder lists, the SHA-256 of the two documented AWS example keys, the no-keyword entropy bounds, and one `[[rules]]` table per rule id of spec 15 section 5.1 |
| `tests/support/regex_check.py` | New: the nested-quantifier check (`nested_quantifier`, `assert_no_nested_quantifier`) on `re._parser`, for Task 6 to reuse |
| `tests/security/test_secrets.py` | New: the tests below |

`security/__init__.py` already existed and is unchanged.

**Package data.** `secret_rules.toml` is in the wheel with no change to `pyproject.toml`:
`uv_build` takes every file under the module directory. Checked by `uv build --offline --wheel`
into a scratch directory (since removed); the wheel listed
`retrellysrag/security/secret_rules.toml` beside the migration `.sql` files.

## Items handed over

| Item | How it was met | Test |
|---|---|---|
| Q-73: the secret-scan fixture set is Task 4's per-rule fixture table, built at test time | `fixtures()` builds one positive and one near miss per rule id from a documented prefix plus characters chosen by SHA-256 of a seed; no key-shaped literal (private-key headers and the PyPI prefix are joined from parts). The two AWS documentation example keys live in the rule file only as SHA-256 | `test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060` (checks its keys equal spec 15's rule ids, read from the spec) |
| Q-75: record each entropy rule's outcome on its fixtures and the scan rate | Section "Entropy outcomes" and "Scan rate" below; the rate is a JUnit property, not asserted | `test_entropy_rule_needs_keyword_or_length__SEC_060`, `test_entropy_hex_alphabet_uses_hex_minimum__SEC_060`, `test_scan_rate_recorded__SEC_065` |
| `secret_rules_array` lives in `security`; Task 37 imports it | Public function in `security/secrets.py` | `test_rule_fingerprint_golden_vector__SEC_064` |
| Derived value (plan, "Derived data"): `secret_rules_fingerprint` | Computed on each call from the `RuleSet`, never stored or cached here; its inputs are the bundled `version` and the corpus's `ingest.secrets.allowlist`, `.rules.disabled` and `.rules.extra`, so a new `load_rules` after any of them changes gives the new value (Tasks 28 and 37 recompute it per sync) | `test_rule_fingerprint_golden_vector__SEC_064` (each input changes it) |

## Tests

| Test | Requirement | What it asserts |
|---|---|---|
| `test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060` | SEC-060 | Fixture table keys equal spec 15 section 5.1's ids in order; each positive gives a finding of its rule with exactly the value; each near miss gives none of that rule |
| `test_finding_covers_the_value_only__SEC_060` | SEC-060 | `password = hunter2hunter2` gives one finding (11, 25); masked text keeps `password = `; a private key keeps its `BEGIN` and `END` lines |
| `test_private_key_kinds_and_url_password__SEC_060` | SEC-060 | RSA, EC, DSA, OpenSSH, encrypted, PGP and PKCS#8 blocks; only a URL's password is the finding |
| `test_each_assigned_keyword_is_a_finding__SEC_060` | SEC-060 | Each of the nine keywords, as `name = v` and as a quoted JSON key; no keyword, no finding |
| `test_other_documented_shapes_match__SEC_060` (10 cases) | SEC-060 | `github_pat_`, `glpat-`, `sk_live_`, `AIza`, a Slack webhook, `sk-proj-`, `sk-`, `hf_`, the PyPI prefix, `ASIA` |
| `test_entropy_rule_needs_keyword_or_length__SEC_060` | SEC-060 | The plan's three cases and each bound just missed (see "Entropy outcomes") |
| `test_entropy_hex_alphabet_uses_hex_minimum__SEC_060` | SEC-060 | A hex token is held to 3.0, inclusive |
| `test_entropy_settings_are_read__SEC_060` | SEC-060 | `entropy.min_length`, `.base64_min`, `.hex_min` from the settings change the outcome |
| `test_exclusions_and_placeholders_are_never_findings__SEC_061` | SEC-061 | UUID, hex 32/40/64, a 76-character base64 line (75 is found), a data URI, 13 placeholders, both AWS example keys, a `...` key block; the UUID and the 64-hex digest after `api_key = ` and `secret:` are findings; a keyword spelled inside the token does not count |
| `test_allowlist_entry_drops_finding_only_when_every_key_matches__SEC_063` | SEC-063 | `rule` with `path_glob` (both, path only, no path, wrong rule); `value_sha256` (either case); `regex`; keys of two entries do not combine; the line marker; `rules.disabled` (built-in and the entropy rule); `rules.extra` with a named group, a numbered group, none, and disabled |
| `test_invalid_rule_settings_are_refused__SEC_063` (11 cases) | SEC-063 | `ValueError` for: no `reason`; only a `reason`; an unknown key; a regex that does not compile; a malformed hash; a bad extra regex; an extra rule with no id; an unknown group; `disabled` not a list; a string for a number; a bool for a number |
| `test_rule_fingerprint_golden_vector__SEC_064` | SEC-064 | Spec 03's bytes and `92f1f935…8442`, directly and through `load_rules` in both `disabled` orders; `reason` and the entropy settings leave it unchanged; a nine-id `disabled` is written sorted, each once; version, each allow-list key, an added entry, the disabled set and an extra rule's `id`, `regex` and `group` each change it, all to distinct values |
| `test_patterns_have_no_nested_quantifier__SEC_065` | SEC-065 | Every `regex` and `keyword_line` in the rule file passes; the file's ids equal spec 15's; five planted nested forms fail; `(?:a+)?b` passes |
| `test_known_limit_overlapping_alternation_passes__SEC_065`, `test_known_limit_adjacent_repeats_pass__SEC_065` | SEC-065 | The check's two listed limits (`(?:a\|a)*b`, `a*a*b`) are not reported, as its docstring says |
| `test_scan_of_long_lines_skips_entropy__SEC_065` | SEC-065 | A 125,000-character line keeps the AWS key id finding and loses the entropy one; with `max_line_chars = 200` the limit is per line |
| `test_scan_rate_recorded__SEC_065` (`slow`) | SEC-065 | 10 MB scanned; `scan_mb_per_s` recorded with `record_property` |
| `test_report_wording_says_found_never_none__SEC_066` | SEC-066 | `SECRETS_FOUND_SENTENCE` equals the sentence quoted in spec 15's SEC-066 row, read from the file; no string constant of the module contains "no secret" |
| `test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091` | SEC-070, ING-091 | Same length and the same `\n` positions over a key block; overlapping and adjacent findings merge in any order; astral characters count one each |
| `test_mask_text_always_masks__SEC_080` | SEC-080 | `mask_text` takes only `text`; masks a token whatever settings were loaded and with the line marker present |

## Red run

The helper `tests/support/regex_check.py` and the test file were written first. Run 1, with no
module: collection error, `ImportError: cannot import name 'secrets' from
'retrellysrag.security'`. That shows only that the API was new, so run 2 used a stub with the
interface and no behaviour (`scan` returned `[]`, `mask` returned the text, `fingerprint` `""`,
a one-rule TOML with version `"0"`), command `uv run pytest tests/security/test_secrets.py -n 0 -q`:

```
37 failed, 2 passed in 0.21s
FAILED ...::test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060
    AssertionError: ('secret.private_key', [])
FAILED ...::test_finding_covers_the_value_only__SEC_060
    AssertionError: assert [] == [ScanFinding(...et.assigned')]
FAILED ...::test_each_assigned_keyword_is_a_finding__SEC_060
    AssertionError: password = s3cr3tvalue / assert [] == ['s3cr3tvalue']
FAILED ...::test_other_documented_shapes_match__SEC_060[github_pat] (and the other 9 cases)
    AssertionError: assert 'secret.vcs_token' in set()
FAILED ...::test_entropy_rule_needs_keyword_or_length__SEC_060
FAILED ...::test_entropy_hex_alphabet_uses_hex_minimum__SEC_060
FAILED ...::test_entropy_settings_are_read__SEC_060
FAILED ...::test_exclusions_and_placeholders_are_never_findings__SEC_061
FAILED ...::test_allowlist_entry_drops_finding_only_when_every_key_matches__SEC_063
FAILED ...::test_invalid_rule_settings_are_refused__SEC_063[settings0] (to [settings10])
FAILED ...::test_rule_fingerprint_golden_vector__SEC_064
FAILED ...::test_patterns_have_no_nested_quantifier__SEC_065
FAILED ...::test_scan_of_long_lines_skips_entropy__SEC_065
FAILED ...::test_scan_rate_recorded__SEC_065
FAILED ...::test_report_wording_says_found_never_none__SEC_066
FAILED ...::test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091
FAILED ...::test_mask_text_always_masks__SEC_080
```

The two that passed are the known-limit tests of the helper, which assert that the helper does
not report a form; they pass with any `secrets.py`. In an earlier stub run
`test_entropy_settings_are_read__SEC_060` also passed (it asserted only "no finding"), so it
gained positive controls before the code was written; it is red in the run above.

After the code, one test failed on its own fixture (`hex_low` had entropy exactly 3.0, not
below it); the fixture was changed to 2.0 and the exact-3.0 token became the inclusive-bound
check.

## Rule, fixture and near miss

Fixtures are built at test time; "gen(n)" is n characters chosen by SHA-256 of a seed.

| Rule id | Positive (the value is the finding) | Near miss |
|---|---|---|
| `secret.private_key` | `-----BEGIN RSA PRIVATE KEY-----` + four 64-character base64 lines + `-----END …`; the value is the text between the two marker lines | A `PUBLIC KEY` block |
| `secret.aws_key_id` | `AKIA` + gen(16) of upper case and digits | `AKIA` + 15 characters |
| `secret.aws_secret` | gen(40) base64 after `aws_secret_access_key = ` | The same 40 characters after `aws_region_name = ` (no keyword on the line) |
| `secret.vcs_token` | `ghp_` + gen(36) | `ghp_` + 35 |
| `secret.service_token` | `xoxb-` + 12 digits + `-` + gen(24) | `xoxz-` and the same rest |
| `secret.model_api_key` | `sk-ant-` + gen(32) | `sk-` + 31 |
| `secret.registry_token` | `npm_` + gen(36) | `npm_` + 35 |
| `secret.jwt` | base64url of a JSON header, of JSON claims, and gen(43) | `eyJabc.xyzdef.` + gen(10) (second part not `eyJ`) |
| `secret.url_credential` | The password gen(14) of `https://deploy:<pw>@example.org/repo.git` | `https://deploy@example.org/repo.git` |
| `secret.connection_string` | gen(86) base64 + `==` after `AccountKey=` | The same string with no `AccountKey` |
| `secret.assigned` | `hunter2hunter2` of `password = hunter2hunter2` | `password = hunter2` (7 characters) |
| `secret.entropy` | The 24-character token of entropy 4.25 in `the token is <t> here` | The same token alone |

## Entropy outcomes (Q-75)

Thresholds at their defaults: min length 20, base64 4.0, hex 3.0; without a keyword 40 and 4.5.

| Token | Length | Entropy (bits per character) | Line | Outcome |
|---|---|---|---|---|
| `tok24` | 24 | 4.252 | keyword `token` | finding |
| `tok24` | 24 | 4.252 | no keyword | none |
| `tok44` | 44 | 4.596 | no keyword | finding |
| `low44` | 44 | 4.459 | no keyword | none (below 4.5) |
| `tok39` | 39 | 5.285 | no keyword | none (below 40) |
| `tok19` | 19 | 4.248 | keyword | none (below 20) |
| `low24` | 24 | 3.000 | keyword | none (below 4.0) |
| `hex24` | 24 | 3.918 | keyword | finding (hex minimum 3.0) |
| `hex_edge` | 24 | 3.000 | keyword | finding (inclusive) |
| `hex_low` | 24 | 2.000 | keyword | none |
| a 76-character base64 line | 76 | 5.096 | no keyword | none (SEC-061 exclusion); its first 75 characters: finding |

These are fixture outcomes, not a calibration: spec 15 open point 9 stays open until a measured
corpus run, which is a benchmark for the owner to approve.

## Scan rate (Q-75)

`test_scan_rate_recorded__SEC_065` on this machine (Apple silicon laptop, Python 3.13.18):
`scan_mb_per_s` = 6.98 in the JUnit file (`--junitxml`), 7.03 in a direct run, on 10 MB of
mixed prose, code, configuration, a commit hash, a `password = …` line and a 76-character base64
line, 17,453 findings. Below SEC-065's 10 MB/s `[CAL]` target, which is reported and not a
failure. Per rule over the same 10 MB: `secret.assigned` 0.29 s, the entropy pass 0.25 s,
`secret.service_token` 0.15 s, every other rule 0.07 to 0.11 s. Patterns that open with a
lookbehind give `re` no literal prefix to skip ahead with; a faster form is a calibration task.

## Guards, tests and mutants

Every row was run as a planted one-line fault in a scratch worktree of HEAD (`git worktree add
--detach <scratch>/wt4 HEAD`) with the four task files copied in; the test file run with the
main environment's interpreter and `PYTHONPATH=<scratch>/wt4/src`:
`python -m pytest tests/security/test_secrets.py -n 0 -q -p no:cacheprovider`. Each mutant run
exited 1; the baseline with no fault gave `39 passed in 1.47s`. The worktree was removed with
`git worktree remove --force`.

**Fingerprint planted faults** (the plan's three, and one more):

| Fault | Result |
|---|---|
| F1 `reason` kept in the allow-list entry (`for key in (*_ALLOW_KEYS, "reason")`) | exit 1, `test_rule_fingerprint_golden_vector__SEC_064` fails |
| F2 `disabled` unsorted (`list(rules.disabled)`) | exit 1, same test fails (the nine-id set makes it certain, not hash-seed luck) |
| F3 `ensure_ascii=True` (`json.dumps(..., ensure_ascii=True, sort_keys=True, separators=(",", ":"))` in place of `canonical_json`) | exit 1, same test fails |
| F4 rule-set version not in the array (`"1"` written in place of `rules.version`) | exit 1, same test fails |

**Guards and branches:**

| Guard or branch | Test that fails without it | Mutant |
|---|---|---|
| Placeholders skipped (SEC-061) | `test_exclusions_and_placeholders_are_never_findings__SEC_061` | `if _is_placeholder(...)` to `if False` |
| Documented example keys skipped | same | `in b.example_sha256` to `in ()` |
| Exclusions applied | same | `_is_excluded` returns `False` first |
| Exclusions only without a keyword | same | `not _keyword_outside(...)` to `True` |
| Keyword looked for outside the finding | same | `rest` = the whole line |
| Data URI exclusion | same | `return False` |
| Base64 line bound 76 | same | `76` to `75` |
| Hex lengths 32, 40, 64 | same | `{32, 40}` |
| No-keyword length 40 | `test_entropy_rule_needs_keyword_or_length__SEC_060` | `max(...)` to `rules.entropy_min_length` |
| No-keyword entropy 4.5 | same | rule file `no_keyword_min = 4.0` |
| Hex alphabet uses `hex_min` | `test_entropy_hex_alphabet_uses_hex_minimum__SEC_060`, `test_entropy_settings_are_read__SEC_060` | `entropy_hex_min` to `entropy_base64_min` |
| Minimum inclusive | `test_entropy_hex_alphabet_uses_hex_minimum__SEC_060` | `>=` to `>` |
| Long lines skip entropy (SEC-065) | `test_scan_of_long_lines_skips_entropy__SEC_065` | `if len(line) > rules.max_line_chars` to `if False` |
| Line marker honoured by `scan` | `test_allowlist_entry_drops_finding_only_when_every_key_matches__SEC_063` | `if honour_marker and …` to `if False and …` |
| `mask_text` ignores the marker | `test_mask_text_always_masks__SEC_080` | `honour_marker=False` to `True` |
| Allow-list `rule` key checked | `test_allowlist_entry_…__SEC_063` | its `if` to `if False` |
| `path_glob` needs a path | same | `path is None or not …` to `path is not None and not …` |
| `value_sha256` compared without case | same | `.lower()` removed |
| Built-in rules can be disabled | same | `if rule.id not in rules.disabled` removed |
| The entropy rule can be disabled | same | `if ENTROPY_RULE not in rules.disabled` to `if True` |
| An entry with only a reason is refused | `test_invalid_rule_settings_are_refused__SEC_063[settings1]` | `if all(v is None …)` to `if False` |
| A bool is not a number | `test_invalid_rule_settings_are_refused__SEC_063[settings10]` | `isinstance(value, bool) or` removed |
| The value group, not the whole match | seven tests, among them `test_finding_covers_the_value_only__SEC_060` | `match.span(rule.group or 0)` to `match.span()` |
| `keyword_line` checked (`secret.aws_secret`) | `test_each_rule_matches_its_fixture_and_not_its_near_miss__SEC_060` | its `if` to `if False` |
| `\n` kept by the mask (SEC-070, ING-091) | `test_mask_keeps_length_offsets_and_newlines__SEC_070__ING_091`, `test_finding_covers_the_value_only__SEC_060` | `[^\n]` to `(?s).` |
| Overlaps merged | three tests, among them `test_mask_keeps_length_…` | `if merged and start <= …` to `if False` |
| Private key: value group | five tests | rule file `(?P<value>…)` to `(…)`; this one fails by an `IndexError` from the missing group, not by a wrong span |
| `ASIA` prefix | `test_other_documented_shapes_match__SEC_060[asia]` | prefix removed from the rule file |
| Keyword `token` in `secret.assigned` | `test_each_assigned_keyword_is_a_finding__SEC_060` | keyword removed from the rule file |

## Error classes

This module catches nothing. `load_rules` raises `ValueError` for an invalid
`ingest.secrets.*` value (tested, 11 cases); the class it maps to (a refused run, a held key) is
decided by the caller (Tasks 9 and 29). `scan` raises only for a `RuleSet` built directly with
an extra rule or allow-list regex that `load_rules` would have refused (`ValueError`,
`re.error`); Task 27 maps any exception from the scan to `ING_SCAN_FAILED` (plan, "Error
boundaries").

## Commands run

| Command | Result |
|---|---|
| `uv run pytest tests/security/test_secrets.py -n 0 -q` (final) | 39 passed |
| `uv run pytest --suite pipeline -q` | exit 0, 342 passed in 4.40 s (other agents' tests included) |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` | exit 0, 167 passed (it scans tracked files; these files are untracked, so its `scan_blob` was also run on the four files and on this report: clean) |
| `uv run ruff check` and `uv run ruff format` on the three Python files | All checks passed; 2 files reformatted, then clean |
| `uv build --offline --wheel -o <scratch>/dist` | built; `secret_rules.toml` in the wheel |
| The mutant script (above) | every fault exit 1; baseline 39 passed |

**Not run, and why.** The full parallel run and `uv run pytest --serial` were left to the
coordinator, since Tasks 5, 8 and 11 work in the same tree this wave. Python 3.12
(`uv run --offline --isolated --python 3.12 pytest tests/security/test_secrets.py`) did not
start: the environment needs Task 5's new `pillow` wheel for 3.12, which is not in the cache, and
offline mode refuses the download. The code uses `re._parser` and `re._constants`, both present
on 3.12; the coordinator's 3.12 run is the check.

## Deviations and assumptions

| # | What | Spec text read |
|---|---|---|
| 1 | **Interface change for the coordinator to agree:** `RuleSet` has four more fields, with defaults: `entropy_min_length`, `entropy_base64_min`, `entropy_hex_min`, `max_line_chars`. `scan(text, rules, *, path)` takes no settings, so they ride on the rule set; they are not part of `fingerprint()` | Spec 03 section 4: the `secret_rules` array is exactly `rules_version`, `allowlist`, `disabled`, `extra`; the `options` table lists `ingest.secrets.entropy.*` and `ingest.secrets.max_line_chars` as options |
| 2 | A private-key finding is the text between the `BEGIN` and `END` lines (from the newline after the header to the start of the footer), so both lines stay readable | Spec 15 section 5.1: "A `-----BEGIN ... PRIVATE KEY-----` line through its `-----END` line"; "Only the value is a finding. The key name stays readable" |
| 3 | "Without a keyword" and the entropy rule's keyword look at the line outside the finding, so `auth` inside a random token is not a keyword | SEC-060 "the same line holds a keyword from the `secret.assigned` list"; SEC-061 "Never findings without a keyword" |
| 4 | Exclusions and placeholders apply to every rule's findings, extra rules included; a placeholder is tested on the value with white space stripped (so a `...` key body is a placeholder) | SEC-061, which names no rule |
| 5 | The two AWS documentation example keys are held in the rule file as SHA-256 of the value, and compared by hash | SEC-061 "a documented example key such as the AWS `AKIAIOSFODNN7EXAMPLE`"; the plan's rule against key-shaped literals |
| 6 | Allow-list matching: `path_glob` by `fnmatch.fnmatchcase` on the path as given (a `*` crosses `/`; no path, no match); `regex` by `re.search` in the value; `value_sha256` without regard to case | SEC-063 "`regex` (matched against the value)", "`value_sha256` (SHA-256 of the value)" |
| 7 | An allow-list entry with only `reason` is refused (`ValueError`): it would drop every finding | SEC-063 "A finding is dropped when every key of one entry matches" |
| 8 | The `retrellys:allow-secret` marker drops a finding whose start line holds it; `mask_text` ignores the marker | SEC-063 "A line containing `retrellys:allow-secret` produces no finding"; SEC-080 "It cannot be switched off" |
| 9 | `load_rules` reads full dotted key names (`ingest.secrets.allowlist`, …); a missing key takes its default; `ingest.secrets.mode` is not read | Plan interface "`ingest.secrets.*` values"; spec 15 section 20 defaults |
| 10 | `\r` inside a finding becomes `*` | SEC-070 "A `\n` inside a finding … is kept in place; every other character of the finding becomes `*`" |
| 11 | Values the spec leaves open, all `[CAL]`: `xox?-` plus 10 or more; `AIza` plus 35 or more; a JWT's third part may be empty; a URL scheme up to 32 characters, user and password up to 256; `secret.assigned` allows up to 40 name characters after the keyword, an optional quote, up to 8 spaces or tabs around `:` or `=`, and a value of 8 or more characters up to white space, a quote, a backtick, `,` or `;`; `secret.connection_string` does not check that a connection string surrounds the key | Spec 15 section 5.1 ("every length and count in this column is a minimum … `[CAL]`") |
| 12 | Entropy tokens are runs of the joined base64 and base64url alphabet; trailing `=` is not measured; a token all in `0-9a-fA-F` uses `hex_min`. The no-keyword bounds 40 and 4.5 are in the rule file, not settings | SEC-060; spec 15 section 20 names no key for them |
| 13 | SEC-061's base64 line: the stripped line, base64 or base64url, 76 or more. A data URI: `data:…,` directly before the value on its line | SEC-061 |
| 14 | The nested-quantifier check does not count an outer repeat of at most one (`(?:a+)?`); extra rules and allow-list regexes, which the user writes, are not checked | SEC-065 "patterns have no nested quantifier" |

## CH rows

None: no plan, spec or kickoff text was changed.

## Open

- Deviation 1 needs the coordinator's agreement before Tasks 27, 33 and 37 build on `RuleSet`.
- The scan rate (about 7 MB/s here) is under SEC-065's 10 MB/s `[CAL]` target; spec 15 open
  point 9 stays open (Q-75).
