# M1 P2 U1 review: secret scan and mask (Task 4)

Unit: Task 4 of `docs/plans/2026-12-10-m1-p2-ingestion.md`, commit 5fa1d94
(`src/retrellysrag/security/secrets.py`, `security/secret_rules.toml`,
`tests/support/regex_check.py`, `tests/security/test_secrets.py`). Report:
`docs/plans/reports/m1-p2-task-04.md`. Requirements: SEC-060, SEC-061, SEC-063, SEC-064,
SEC-065, SEC-066, SEC-070, SEC-080, ING-091; spec 03 section 4 (`secret_rules_fingerprint`),
D-114, D-112.

Method: read the specs, the decision log, the plan's Task 4, interfaces and review units, the code
and the tests in full. Probes ran under `tests/_review_u1/` (removed afterwards). Planted faults
ran in a scratch worktree at 5fa1d94 (removed afterwards), each as a one-line change, with
`python -m pytest tests/security/test_secrets.py -n 0 -q -m "not slow"` and `PYTHONPATH` set to the
worktree's `src` and root; the baseline gave `38 passed, 1 deselected`, and two control faults
(an example-key hash removed, the `{{...}}` placeholder branch off) gave `1 failed`, which shows the
worktree's code was the code under test.

Counts: 1 blocker, 3 major, 4 minor.

## Findings

### U1-F1 (blocker): a listed token alone on a line is dropped as a "base64 line"; `mask_text` lets it through

| Field | Content |
|---|---|
| ID | U1-F1 |
| Severity | blocker |
| Status | confirmed (probe) |
| Requirement | SEC-061 ("a line of 76 or more characters that is entirely base64"), SEC-060 and spec 15 section 5.1 (the listed kinds), SEC-080, ING-090 |
| Where | `src/retrellysrag/security/secrets.py:284` (`_BASE64_LINE = [A-Za-z0-9+/_-]+={0,2}`), applied to every rule at `secrets.py:384-386` and `secrets.py:431-434` |
| Scenario | A Markdown note or text file holds an Anthropic key (`sk-ant-api03-` plus about 95 characters), an OpenAI project key (`sk-proj-` plus about 156), a GitHub fine-grained token (`github_pat_` plus 82) or a PyPI token on a line of its own, the usual way a key is pasted into a code block or a key file. Each of these is 76 or more characters of `[A-Za-z0-9_-]` only, so the stripped line matches `_BASE64_LINE`, no keyword is on the line, and the finding of `secret.model_api_key`, `secret.vcs_token` or `secret.registry_token` (and the entropy finding) is dropped. The key is stored unmasked in `mask` mode. `mask_text` does the same, so a user who pastes only a key as a query has it written to the query log (EVL-018). |
| Evidence | Probe `test_token_alone_on_a_line_is_found`: for all four shapes, `scan(f"key {tok} end")` finds the rule, `scan(f"My key:\n{tok}\n")` finds nothing, and `mask_text(tok) == tok`. The cause is the alphabet: SEC-061 says "entirely base64"; the code adds base64url's `-` and `_` (report deviation 13), the very characters these token formats use. With `_BASE64_LINE` changed to `[A-Za-z0-9+/]+={0,2}` in the scratch worktree, the probe and all 38 tests pass. |
| Suggested fix | Use the standard base64 alphabet for the line exclusion as SEC-061 says, and apply the SEC-061 encoded-data exclusions (base64 line, data URI) only to `secret.entropy` and extra-rule findings, not to the prefix rules, whose prefix already marks them as secrets. Add the four shapes, alone on a line, to the tests for `scan` and `mask_text`. |

### U1-F2 (major): per-finding work is proportional to the line's length, so one long line with many findings is quadratic

| Field | Content |
|---|---|
| ID | U1-F2 |
| Severity | major |
| Status | confirmed (probe) |
| Requirement | SEC-065 (the scan completes; the long-line bound; 10 MB/s target), ING-094 (a scan failure goes to the dead-letter list; a scan that never ends does not) |
| Where | `secrets.py:312-316` (`_Lines.span` runs `text.find("\n", start)` for each call), `secrets.py:324-327` (`_keyword_outside` copies and lowercases the line for each finding), `secrets.py:384` (`_is_excluded` copies and strips the line), `secrets.py:427` (marker search over the line), called per finding at `secrets.py:424-434` and per token at `secrets.py:350` |
| Scenario | A minified JSON or log export on one line (common for API dumps) holds many tokens. Each finding costs several passes over the whole line, so the scan is O(findings x line length). `max_line_chars` bounds only the entropy pass; prefix-rule findings on a longer line pay the full cost. A hostile 5 MB one-line file stalls the worker for many minutes; the scan runs outside the parse child, so ING-103's timeout does not cover it. |
| Evidence | One line of `ghp_` tokens joined by spaces: 0.16 MB, 4,000 findings, 0.94 s; 0.33 MB, 3.42 s; 0.66 MB, 16,000 findings, 13.37 s (twice the size, four times the time). The same 8,000 tokens on separate lines: 0.09 s. Lines of 99,000 characters of 24-character tokens after `token` (under `max_line_chars`, so the entropy pass runs): 0.10 MB/s, about 1 s per line, against SEC-065's 10 MB/s. |
| Suggested fix | Compute each line's span, its lowered text, its keyword positions (one `finditer` of the keyword alternation), its marker flag and its base64-line flag once per line, and test "keyword outside the finding" against the positions. Add a test with one long line of many findings whose time grows linearly (count passes or compare two sizes, not a wall-clock bound). |

### U1-F3 (major): unclosed private-key headers make the private-key pattern quadratic

| Field | Content |
|---|---|
| ID | U1-F3 |
| Severity | major |
| Status | confirmed (probe) |
| Requirement | SEC-065 ("A scan completes without catastrophic backtracking") |
| Where | `src/retrellysrag/security/secret_rules.toml:39` (`(?P<value>[\s\S]*?)-----END ...`) |
| Scenario | A document repeats `-----BEGIN RSA PRIVATE KEY-----` lines with no `END` line (a hostile file, or a tutorial that shows only headers). From each header the lazy body runs to the end of the text before failing, so the scan costs O(headers x text length). The nested-quantifier check passes the pattern, since it has no repeat inside a repeat; the test of SEC-065 therefore does not see this form. |
| Evidence | Probe `test_unclosed_private_key_headers`: 5,000 headers (0.16 MB) 2.60 s; 10,000 (0.32 MB) 10.25 s; 20,000 (0.64 MB) 42.15 s, 0 findings. |
| Suggested fix | Find `BEGIN ... PRIVATE KEY` and `END ... PRIVATE KEY` lines with two linear patterns and pair each header with the next footer in code (one pass), or bound the body (`[\s\S]{0,N}?` with a `[CAL]` N, e.g. 64 KiB) and add the bound to the docstring's known limits; add a timing-free test that counts work or compares two sizes. Add "a lazy unbounded run before a literal that may never come" to `regex_check.py`'s known limits. |

### U1-F4 (major): stated thresholds and keyword-list items can be broken with every test passing

| Field | Content |
|---|---|
| ID | U1-F4 |
| Severity | major |
| Status | confirmed (planted faults) |
| Requirement | D-112; SEC-060 (min length 20 inclusive, "40 or more" without a keyword), spec 15 section 5.1 (`secret.assigned` "a value of 8 or more characters", `sk-ant-` "plus 20 or more"), SEC-061 (exclusions lifted by any keyword of the list) |
| Where | `tests/security/test_secrets.py:152-156`, `:206-214`, `:251-274`, `:353-356`; `secret_rules.toml:18`, `:34`, `:61`, `:83`; `secrets.py:346` |
| Scenario | Each fault below narrows detection, so a real secret of the boundary length goes unmasked, and the suite stays green. The positives sit well inside each bound (14 and 11 characters for "8 or more"; 24 for 20; 44 for 40; 32 for `sk-ant-` 20), and only `api_key` and `secret` are tried as the keyword that lifts an exclusion. |
| Evidence | In the scratch worktree each fault gave `38 passed, 1 deselected`: `secret.assigned` `{8,}` to `{9,}`; `len(token) < rules.entropy_min_length` to `<=`; `no_keyword_min_length = 40` to `44`; `sk-ant-[A-Za-z0-9_-]{20,}` to `{32,}`; `"credential"` removed from `keywords`; `"pwd"` removed from `keywords` (then `pwd = <uuid>` loses its finding to the UUID exclusion). |
| Suggested fix | Add exact-boundary positives and one-below negatives: an 8-character assigned value, a 20-character entropy token, a 40-character no-keyword token, `sk-ant-` plus 20; check that `keywords` equals spec 15's list (read from the spec) and that each keyword lifts the UUID exclusion. Record the six faults above in the report. |

### U1-F5 (minor): extra rules and allow-list regexes are not checked for nested quantifiers

| Field | Content |
|---|---|
| ID | U1-F5 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-065 ("patterns have no nested quantifier"), SEC-063 |
| Where | `secrets.py:230-242` (`_extra_rule`), `secrets.py:222-223` (allow-list `regex`); report deviation 14 |
| Scenario | A user adds `ingest.secrets.rules.extra = [{id = "x", regex = "(a+)+b"}]` (approved through `config`). Every scan of the corpus then backtracks exponentially on a run of `a`; the sync hangs instead of failing the key at load. |
| Evidence | With that extra rule, `scan("a" * n + "!")` took 0.01 s at n = 18, 0.04 s at 20, 0.16 s at 22 (four times per two characters). The check lives in `tests/support/regex_check.py`, which `src/` cannot import. |
| Suggested fix | Move the check into `src/retrellysrag/security/` (tests keep importing it) and have `load_rules` refuse an extra-rule or allow-list regex with a nested quantifier (`ValueError`), with a test per form; Task 9's pattern validation can reuse it. |

### U1-F6 (minor): `secret.assigned` misses `:=` and `=>` assignments

| Field | Content |
|---|---|
| ID | U1-F6 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | Spec 15 section 5.1 `secret.assigned` ("then `:` or `=`, then a value of 8 or more characters"), SEC-066 (finds keyword-assigned values) |
| Where | `secret_rules.toml:83` (`[ \t]{0,8}[:=][ \t]{0,8}["']?(?P<value>...)`) |
| Scenario | Go `password := "hunter2hunter2"`, PHP `'password' => 'hunter2hunter2',` and Ruby `password => "hunter2hunter2"` give no finding: after the one `[:=]` the next character (`=` or `>`) starts the value, which then stops at the space. A short password in these forms is also below the entropy rule's 20 characters. |
| Evidence | `scan` returned `[]` for each of the three lines; `db_password = "hunter2hunter2"` and `PASSWORD="hunter2hunter2"` were found. |
| Suggested fix | Accept `:=` and `=>` as the operator (for example `(?::=|=>|[:=])`), still with no nested quantifier, and add the three forms to the keyword test. |

### U1-F7 (minor): the skip record's rule key leaves out the entropy and line-length settings (spec gap; touches D-114)

| Field | Content |
|---|---|
| ID | U1-F7 |
| Severity | minor |
| Status | confirmed (exact reasoning) |
| Requirement | ING-093, spec 03 section 4 ("the rule-set key of a skip record"), SEC-060, SEC-065, D-114 |
| Where | Spec 03 section 4 and ING-093; in code, `RuleSet.fingerprint` at `secrets.py:107-110` (report deviation 1) |
| Scenario | In `skip` mode a file is skipped for an entropy finding. The user raises `ingest.secrets.entropy.min_length` (the tuning `retrellys secrets test` exists for). The next sync sees the same content hash and the same `secret_rules_fingerprint`, because the entropy settings and `max_line_chars` enter the processing fingerprint as `options`, not the rules fingerprint, so ING-093 skips the file again without parsing, forever, until its content or the mode changes. |
| Evidence | Spec 03 section 4 defines the `secret_rules` array as exactly `rules_version`, `allowlist`, `disabled`, `extra`, and lists `ingest.secrets.entropy.*` and `ingest.secrets.max_line_chars` in the `options` table; ING-093 keys the skip record by hash and rules fingerprint only. Keeping the four fields out of `fingerprint()` is what the spec requires (the golden vector would break otherwise), so the code is right and the gap is in the spec. |
| Suggested fix | A spec change for the owner (it touches D-114's encoding): key the skip record by the rules fingerprint plus the four settings (or a hash of them) instead of changing `secret_rules`; Task 28 then compares both. |

### U1-F8 (minor): nothing ties the rule-set `version` to the rule file

| Field | Content |
|---|---|
| ID | U1-F8 |
| Severity | minor |
| Status | confirmed (exact reasoning) |
| Requirement | SEC-064 ("a new rule masks old text the same way"), SEC-073, spec 03 section 4 (`rules_version`) |
| Where | `secret_rules.toml:3-5` (the comment asks for a bump); no test |
| Scenario | A later change edits a pattern, a keyword or an example hash in `secret_rules.toml` (the fix of U1-F1 or U1-F6, for example) and leaves `version = "1"`. `secret_rules_fingerprint` is unchanged, so no stored version turns `stale_processing`, and text masked by the old rules is never re-masked by the new ones. |
| Evidence | `RuleSet.fingerprint` hashes only `version` from the bundle (`secrets.py:118`); `test_rule_fingerprint_golden_vector__SEC_064` pins `version == "1"` but not the file's content. |
| Suggested fix | A test that pins the SHA-256 of `secret_rules.toml` next to its `version`, so an edit without a version bump fails with a message saying to bump it. Before the first release the bump can be skipped by updating the pinned hash on purpose. |

## The report's deviations, judged

| # | Deviation | Judgement |
|---|---|---|
| 1 | `RuleSet` gains `entropy_min_length`, `entropy_base64_min`, `entropy_hex_min`, `max_line_chars`, outside `fingerprint()` | Right. Spec 03 section 4 fixes the `secret_rules` array to four elements and lists these keys in the `options` table, so they enter the processing fingerprint there; D-114 has `options` carry "every other ingestion setting that changes stored output". Putting them in `secret_rules` would double-count them and break the golden vector. The consequence for ING-093's skip key is U1-F7. |
| 2 | Private-key finding is the body between the `BEGIN` and `END` lines | Acceptable. Section 5.1 describes the pattern as header through footer and says "Only the value is a finding. The key name stays readable"; the header and footer play the key name's part. The value includes the newline after the header and before the footer, so a user computing `value_sha256` for an allow-list entry must include them; worth one line in the PLG-269 help. |
| 3 | Keyword looked for outside the finding | Acceptable. A keyword spelled inside a random token is not "a keyword on the line" in any useful sense, and the mutant table shows the branch is tested. |
| 4 | SEC-061 exclusions applied to every rule, extra rules included | Literal reading of SEC-061, but harmful in one place: it is half the cause of U1-F1. For extra rules it also means a user rule for a 32-hex vendor key never fires without a keyword on the line; the PLG-269 output would show no finding and no reason. Recommend limiting the encoded-data exclusions as in U1-F1's fix and stating the extra-rule behaviour in the spec 12 key help. |
| 5 | AWS example keys held as SHA-256 | Right; the hashes match the two documented values. The TOML comment still spells the access key id in full; it is already in spec 15, so no new exposure. |
| 6 | `path_glob` by `fnmatchcase` on the path as given (`*` crosses `/`); `regex` by `re.search` | Acceptable: no spec defines the glob dialect. The path form (root-relative, `/` separators, NFC) is not stated in `scan`'s docstring; Task 27 must pass that form, or an entry like `docs/*` never matches on Windows (over-masking, the safe direction). `document_list` and `document_remove` also take `path_glob` (Tasks 31 and 32); one dialect for all three would avoid surprises. `re.search` matches gitleaks-style allow-list regexes. |
| 7 | A reason-only allow-list entry refused | Right: with no key, "every key of one entry matches" holds vacuously and the entry would drop every finding. |
| 8 | `mask_text` ignores `retrellys:allow-secret` | Right: SEC-080 says it cannot be switched off, and honouring the marker would let text an agent writes unmask itself. |
| 9 to 12, 14 | Settings by full key name; `[CAL]` pattern details; entropy alphabet; extra regexes unchecked | Acceptable, except 14 (U1-F5) and the `secret.assigned` operator (U1-F6). |
| 10 | `\r` masked to `*` | Right: SEC-070 keeps only `\n`, and DAT-101 makes `\n` the only line break of extracted text, so line numbers do not change. |
| 13 | Base64 line includes base64url | Wrong: U1-F1. |

## Checked and found sound

- `secret_rules_array` and `fingerprint()` against spec 03 section 4: the spec's bytes (read from
  the spec file, `ß` as U+00DF) equal the test's `GOLDEN_BYTES` and the encoder's output, and hash
  to `92f1f935…8442`; `reason` left out; `disabled` sorted by code point (Python `sorted` on `str`)
  and deduplicated by the `frozenset`; absent keys `null`; `extra` keys `group`, `id`, `regex`; the
  test covers reason, order, each key, an added entry, the disabled set and each extra field.
- `mask`: one `*` per code point, `\n` kept, overlaps merged after sorting, adjacent spans give the
  same output merged or not; length unchanged with astral characters.
- No value, hash or character of a secret is stored, logged or put in an exception message:
  `ScanFinding` holds offsets and a rule id; `ValueError` texts name keys, rule ids and the
  `re.error` message, never a value; the module has no logger.
- Allow-list semantics: all keys of one entry must match, keys of two entries do not combine,
  `value_sha256` case-insensitive, `rule` and `path_glob` checked (the tests fail on an OR fault).
- Keyword-present cases: `api_key = <uuid>` and `secret: <sha256>` are found; placeholders are
  skipped with a keyword present, as SEC-061 says.
- `mask_text` takes only `text`, uses the bundled rules at their defaults and ignores the marker.
- SEC-066 sentence equals the spec's; no module string says "no secret".
- Every bundled pattern passes the nested-quantifier check; `regex_check.py` uses only
  `re._parser` and `re._constants`, both present on 3.12 and 3.13, and lists its limits with tests.
- Test cost: 38 tests run in about 0.05 s; the 10 MB rate test is marked `slow`; no fixed sleeps,
  no process-wide state changed, no key-shaped literal in the test file (values are built from
  parts).
- Planted faults that the report lists were spot-checked by reasoning against the tests; the two
  run here as controls failed as expected.

## Audit

| Finding | Outcome |
|---|---|
| U1-F1 | Confirmed (the spec's exclusion is a base64 line). Fix now, by sub-agent (FB-U1) |
| U1-F2 | Confirmed. Fix now, FB-U1 |
| U1-F3 | Confirmed. Fix now, FB-U1 |
| U1-F4 | Confirmed (D-112). Fix now, FB-U1 |
| U1-F5 | Confirmed. Fix now, FB-U1 |
| U1-F6 | Fix now if spec 15 section 5.1's rule allows the forms; otherwise dropped with the spec text quoted (FB-U1) |
| U1-F7 | Confirmed; settled as a spec clarification inside ING-093 without changing D-114: the skip record is keyed by the processing fingerprint (CH-068), applied by Task 10 to `ingest_skips`. The owner is told |
| U1-F8 | Confirmed. Fix now, FB-U1 |
| Deviation 1 (four `RuleSet` settings outside the fingerprint) | Agreed; in the plan's Interfaces (CH-067) |
