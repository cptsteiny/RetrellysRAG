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

## Re-review FB-U1

Unit: fix batch FB-U1, commit 1da52f3 (`security/secrets.py`, `security/secret_rules.toml`,
`tests/support/regex_check.py`, `tests/security/test_secrets.py`, SEC-061 as worded by CH-072).
Report: `docs/plans/reports/m1-p2-fb-u1.md`. Requirements: SEC-060 to SEC-066, SEC-070, SEC-073,
SEC-080, spec 15 section 5.1, D-112.

Method: read the diff, the report, the fixed code, the tests and SEC-060 to SEC-070 and SEC-080
in full. Probes ran under `tests/_review_u1rr/` (removed afterwards). Planted faults ran in a
uniquely named scratch worktree at 1da52f3 (removed afterwards), each as a one-line change, with
the project venv's Python, `PYTHONPATH` set to the worktree's `src` and root, and
`python -m pytest -n 0 -q -p no:cacheprovider -p no:randomly --tb=no --timeout=40 <tests>`; the
baseline gave `55 passed`, and the import resolved to the worktree's `secrets.py`. The same
worktree, with the three files of 1da52f3's parent written in, ran the block and operator probes
against the pre-fix code. The reviewed files are unchanged at the time of writing (HEAD 364e831).

Counts: 0 blocker, 0 major, 5 minor (U1-F9 to U1-F13). Every finding of the first round that was
to be fixed is fixed, and each fix's test fails when the fix alone is undone.

### The first round's findings, checked

| Finding | Fixed | Planted fault (one line) and result |
|---|---|---|
| U1-F1 | Yes: standard alphabet, encoded-data exclusions only for `secret.entropy` and extra rules; SEC-061 says so (CH-072) | Alphabet back to `[A-Za-z0-9+/_-]`: encoded-data test fails, the 4 prefix-token items pass. Bundled rules given the exclusions (`rule.encoded_exclusions` to `True`): encoded-data test fails, the 4 items pass. Both faults together: the 4 items fail |
| U1-F2 | Yes: line starts once, line facts and line patterns cached per line | `self.infos[index] = found` removed: long-line test fails (timeout at 40 s); `self.keyword_lines[key] = found` removed: fails in 25 s |
| U1-F3 | Yes: block rule, header and footer paired in one pass | Old lazy single regex restored in the rule file: unclosed-headers and pairing tests fail; `head = head or heads[i]`: pairing test fails |
| U1-F4 | Yes | `sk-ant-` `{19,}`: thresholds test fails. One-below widenings, not in the report, are caught by older tests: entropy minimum length 19 (`test_entropy_rule_needs_keyword_or_length`), no-keyword minimum 39 (same, and the version test), assigned value `{7,}` (fixture, thresholds and version tests) |
| U1-F5 | Yes, with the limits in U1-F10 and U1-F11 | `if problem is not None:` to `if False:`: the 3 items fail |
| U1-F6 | Yes | Operator back to `[:=]`: operator test fails |
| U1-F8 | Yes for the rule file, with the gap in U1-F13 | `glpat-` `{21,}` under the same version: version test fails |

The four prefix-token tests fail only when both U1-F1 guards are gone, as the report says. Each
guard alone has a test: `test_encoded_data_exclusions_hold_only_for_entropy_and_extra_rules__SEC_061`
fails on either fault (its 76-character `AIza` line and its data-URI `ghp_` case pin the rule
scope; its 80-character base64url line pins the alphabet). That is enough; the prefix-token items
are defence in depth and say so.

### U1-F9 (minor): a footer discards every header it skips, not only the one it takes; a truncated block before a full one leaves lines unmasked

| Field | Content |
|---|---|
| ID | U1-F9 |
| Severity | minor |
| Status | confirmed (probe, against the fixed and the pre-fix code) |
| Requirement | Spec 15 section 5.1 (`secret.private_key`: "a `-----BEGIN ... PRIVATE KEY-----` line through its `-----END` line"), SEC-060, SEC-065; the stated pairing rule |
| Where | `src/retrellysrag/security/secrets.py:552-567` (`_block_spans`); the rule it claims at `secrets.py:23-25`, `secrets.py:553-555` and `secret_rules.toml:12-14` |
| Scenario | The docstring and the rule file say each footer pairs with "the nearest header before it that no earlier footer took". The loop advances past every header before a footer and keeps only the last, so the earlier headers can never be taken. (1) `H1 b1 H2 b2 F b3 F`: the first footer takes H2; per the stated rule the second takes H1 (no footer took it); the code gives it none, so b1 and b3 have no block finding. (2) A key whose footer was lost (a truncated paste), then a full key: `H1 b1 H2 b2 F2`. The pre-fix lazy regex masked from H1 to F2; now b1 is left to the entropy rule, which catches its 64-character lines but not its short last line. |
| Evidence | Probe: a truncated RSA body of three 64-character lines and one 28-character line, then a full block, passed through `mask_text`: the 28-character line is in the output unmasked on the fixed code, and masked on the pre-fix code (the same probe in the scratch worktree with the parent's files). For case (1) only b2 is a `secret.private_key` value; b1 and b3 are covered only because their lines are 64 characters (entropy). No test pins the behaviour of a skipped header. |
| Suggested fix | Decide the rule and make code and text agree: either keep "nearest header" and reword the three texts to "the last header since the previous footer", or pair a footer with the nearest header no footer took, keeping skipped headers open on a stack (still one pass), and pair a footer that finds the stack empty with nothing. If erring toward masking is wanted for case (2), an unclosed header can also mask up to the next header, still linear; add a test for whichever rule is chosen. |

### U1-F10 (minor): `load_rules` refuses linear-time user rules with a fixed-count repeat inside a repeat

| Field | Content |
|---|---|
| ID | U1-F10 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-063 (`ingest.secrets.rules.extra` adds rules), SEC-065 |
| Where | `secrets.py:250-256` (`_find_nested` counts any inner repeat), `secrets.py:292-302` (`_compile`) |
| Scenario | A user adds a vendor key rule in the usual grouped form, `(?:[0-9a-f]{4}-){3}[0-9a-f]{4}`, or `acme_(?:-?[A-Z0-9])+`. Both are refused with "the regex has a nested quantifier (a repeat {3,3} holds a repeat)". The first cannot backtrack at all: a fixed-count inner repeat has one way to match. The config key is refused, and the message points at SEC-065 for a pattern that is not catastrophic. |
| Evidence | Probe: `load_rules({"ingest.secrets.rules.extra": [{"id": "u", "regex": r}]})` raised `ValueError` for `(?:[0-9a-f]{4}-){3}[0-9a-f]{4}`, `acme_(?:-?[A-Z0-9])+` and `(?:[A-Z]+_)+KEY`; `x{2}` was accepted. |
| Suggested fix | Do not count an inner repeat whose minimum equals its maximum (`{n}`), with a test that `(?:[0-9a-f]{4}-){3}` is accepted and `(?:[0-9a-f]{1,4}-)+` still refused; state in the spec 12 key help that a user regex with a repeat inside a repeat is refused, with the rewrite (spell the groups out). |

### U1-F11 (minor): a user rule with an overlapping alternation under a repeat still backtracks exponentially; `_compile` says it cannot

| Field | Content |
|---|---|
| ID | U1-F11 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-065 ("A scan completes without catastrophic backtracking"), SEC-063; the first round's U1-F5 |
| Where | `secrets.py:292-294` (docstring: "so a user's rule cannot make every scan backtrack without end"); the known limit at `secrets.py:279-280` |
| Scenario | A user approves an extra rule such as `(?:[A-Za-z]|[A-Za-z0-9])+_key` (overlapping branches under one repeat). `load_rules` accepts it, and every scan of a file holding a long run of letters without `_key` backtracks exponentially; the sync stalls on that file, as in U1-F5. The bundled rules are reviewed by hand against this limit; user rules now rely on the check alone. |
| Evidence | Probe with the extra rule `(?:a|a)*b` on `"a" * n + "!"`: 0.002 s at n = 16, 0.009 s at 18, 0.038 s at 20, 0.153 s at 22 (four times per two characters; about 40 s at 30). |
| Suggested fix | For user regexes only, also refuse an alternation inside an unbounded repeat (or one whose branches can begin with the same character), with a test; at least correct the docstring to name the remaining limit and carry it to the spec 12 key help. |

### U1-F12 (minor): `password==value` written without spaces is a `secret.assigned` finding

| Field | Content |
|---|---|
| ID | U1-F12 |
| Severity | minor |
| Status | confirmed (probe; present before the fix too) |
| Requirement | Spec 15 section 5.1 `secret.assigned` ("then `:` or `=`, then a value"), SEC-066; U1-F6's test |
| Where | `secret_rules.toml:88` (`(?::=|=>|[:=])` then a value class that admits `=`); `tests/security/test_secrets.py`, `test_assigned_accepts_walrus_and_arrow_operators__SEC_060` (checks only the spaced `==`) |
| Scenario | Code such as `if password==stored_password_hash:` or `token==expected_token_value` is indexed: `[:=]` takes the first `=` and the value `=stored_password_hash:` is masked, so a comparison is corrupted in stored text. `<=`, `>=` and `!=` give nothing, spaced or not, and spaced `==` gives nothing. |
| Evidence | Probe: `scan("password==hunter2hunter2")` gives the `secret.assigned` value `=hunter2hunter2`; the pre-fix code gives the same. The new operator test passes because it only tries `password == "..."`. |
| Suggested fix | Use `(?::=|=>|:|=(?!=))` and add the unspaced `==` (and `===`) to the operator test's negatives. |

### U1-F13 (minor): the version pin covers the rule file, not the scan constants in `secrets.py` that change findings

| Field | Content |
|---|---|
| ID | U1-F13 |
| Severity | minor |
| Status | confirmed (planted fault) |
| Requirement | SEC-064 ("a new rule masks old text the same way"), SEC-073, spec 03 section 4 (`rules_version` is the only code-side input of `secret_rules_fingerprint`); the first round's U1-F8 |
| Where | `secrets.py:381-384` (`_BASE64_LINE`, `_DATA_URI_HEAD`, `_EXCLUDED_HEX_LENGTHS`, `_BASE64_LINE_MIN = 76  # [CAL]`), `secrets.py:399` and `:586-588` (which rules get the encoded-data exclusions); `test_rule_file_content_is_tied_to_its_version__SEC_064` |
| Scenario | Spec 14's fixtures calibrate SEC-061's 76-character line (`[CAL]`); the value lives in `secrets.py`, not the rule file. A calibration to 100 updates the boundary tests and leaves `version = "1"`: the version test still passes, `secret_rules_fingerprint` is unchanged, no version turns `stale_processing`, and entropy findings on 76- to 99-character base64 lines in already stored text are never masked. FB-U1's own U1-F1 change (alphabet and rule scope, in code) was of this kind. |
| Evidence | Planted `_BASE64_LINE_MIN = 80`: the version test passes; only the two boundary tests fail, which a deliberate calibration would edit. |
| Suggested fix | Pin findings, not only the file: a fixed fixture text (the existing fixtures plus the exclusion and boundary cases) whose findings digest, `(rule_id, start, end)` sorted, is pinned per version, failing with the same "bump `version`" message; or move the `[CAL]` scan constants into the rule file's tables. |

### Checked and found sound

- Linear time on the new paths, by comparing two sizes (8 times the text) in a probe: headers
  then footers, header and footer pairs, footers alone, 40 spaces after `-----BEGIN ` repeated,
  one line of keywords, one line of `data:` heads with tokens, many short lines with findings,
  `eyJ` runs, `password=>` runs: every ratio 7.9 to 8.2. The data-URI head search is bounded to
  120 characters per finding; values of one rule do not overlap, so per-value work sums to the
  text.
- Block rule: CRLF bodies are found, the mask keeps the length and every `\n`, and the header
  and footer stay readable; a footer inside the header's own dashes is not paired; an unclosed
  header before a block does not stretch the value; two blocks give two values; a lone footer
  gives none. The marker on the header line drops the block, as before.
- `keyword_outside` by positions equals "a keyword wholly before or wholly after the finding",
  given the tested rule that no keyword begins another; the lookahead finder sees no text past
  the line end.
- `:=` and `=>` are found; `<=`, `>=`, `!=` and spaced `==` are not (unspaced `==`: U1-F12).
- `nested_quantifier` moved without change (`_find_nested` equals the old `_find`);
  `tests/support/regex_check.py` re-exports it; `tests/security` collects (143 items); the
  error messages name the setting and the shape, never a value or the pattern text.
- The version pin hashes parsed tables, so comments and line endings (a Windows checkout) do not
  count; the rule-file edits of this batch stay under version `"1"` before any release, as the
  first round allowed.
- The two scaling tests: best-of-3 ratio under 20 for 8 times the text, 0.26 s and 0.12 s calls,
  no sleeps; ten runs on 4 workers beside 8 CPU-bound processes all passed. Their faults show as
  a hang to pytest-timeout (F2a) or a 25 s run (F2b), which is a failure, not a pass.
- SEC-061 as worded by CH-072 matches the code: UUID and digest exclusions for every rule,
  encoded-data exclusions for `secret.entropy` and extra rules, standard alphabet. No other spec
  or plan text states the old scope.
- `uv run pytest tests/security/test_secrets.py -n 0`: 55 passed in 2.02 s.

## Audit of the re-review

| Finding | Outcome |
|---|---|
| U1-F9 | Confirmed (a secret left unmasked, a regression of FB-U1). Fix now, FB-U1b |
| U1-F10 | Confirmed. Fix now, FB-U1b: bounded repeats that cannot backtrack are allowed |
| U1-F11 | Confirmed. Fix now, FB-U1b: a repeat over an alternation whose branches can match the same text is refused, and the `_compile` docstring corrected |
| U1-F12 | Confirmed. Fix now, FB-U1b |
| U1-F13 | Confirmed. Fix now, FB-U1b: the version pin covers the finding-changing constants in `secrets.py` too |

All five are minor; FB-U1b is the second fix round on this unit, so its re-review applies "two rounds, then stop".

## Re-review FB-U1b

Unit: fix batch FB-U1b, commit 907b32d (`security/secrets.py`, `security/secret_rules.toml`,
`tests/security/test_secrets.py`, `tests/support/regex_check.py`, SEC-065 as worded by CH-077).
Report: `docs/plans/reports/m1-p2-fb-u1b.md`, judged against its invariants B1 to B4, R1 to R5
and V1 to V3. The reviewed files are unchanged at the time of writing.

Method: read the diff, the report, the fixed code and tests, SEC-060 to SEC-070 with SEC-061
(CH-072) and SEC-065 (CH-077). Probes and planted faults ran in a uniquely named scratch worktree
at 907b32d (`pwd` checked before each run; removed afterwards), with the project venv's Python,
`PYTHONPATH` set to the worktree's `src` and root, `PYTHONDONTWRITEBYTECODE=1`, `__pycache__`
deleted before each run, and `python -m pytest -n 0 -q -p no:cacheprovider -p no:randomly
--timeout=120 tests/security/test_secrets.py`; baseline `79 passed`, the import resolved to the
worktree's `secrets.py`. In the main tree: `uv run pytest tests/security/test_secrets.py` 79
passed (3.13), and `uv run --isolated --python 3.12 pytest tests/security/test_secrets.py` 79
passed.

Counts: 0 blocker, 1 major, 3 minor (U1-F14 to U1-F17). Must-fix: no code defect. U1-F15 is a
test gap of FB-U1 (code correct) worth closing before the unit is closed, a test-only change;
the three minors are wording or limits and can be reworded or deferred.

### The second round's findings, checked

| Finding | Fixed | Planted fault (one line) and result |
|---|---|---|
| U1-F9 | Yes. B1 holds: a random probe of 4,000 texts of headers, footers, bodies and prose (LF, CRLF, spaces between; kinds mixed) lost no non-space character the old lazy regex masked, and masked no header character | F9a (`range(max(run_start, i - 1), i)`): 4 tests fail (oracle, unclosed-header, pairing, scan-code pin). F9c (`stop = foot.start()`): 9 fail. Dropping each earlier header's span: 4 fail |
| U1-F10 | Yes for a fixed-count inner repeat | F10a: fixed-count test fails |
| U1-F11 | Yes, conservatively (deviation 1) | F11a: 5 items fail; F11d (`high == MAXREPEAT`): the `{30}` item fails |
| U1-F12 | Yes, both rules | F12a: comparison, rule-file pin and scan-code pin fail; connection-string `(?!=)` removed: the same three fail |
| U1-F13 | Yes for the listed constants and the listed corpus cases; narrower than V2 and V3 claim (U1-F16) | `token = match.group()` (no `rstrip("=")`): only the scan-code pin fails, so the pin does catch code changes the other tests miss |

### U1-F14 (minor): SEC-065 as worded by CH-077 does not match the check, and the refusal gives no hint

| Field | Content |
|---|---|
| ID | U1-F14 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-065 (CH-077), SEC-063 |
| Where | `docs/specs/15-security-and-privacy.md:150`; `src/retrellysrag/security/secrets.py:268` (`high > 1`), `secrets.py:356-361` (the messages) |
| Scenario | The spec says a user regex is refused when it holds "a repeat inside an unbounded repeat" and that "the refusal ... suggests spelling the group out or using a character class". The code refuses a varying repeat inside any repeat whose maximum is above 1, bounded or fixed: `(?:\d{1,3}\.){3}\d{1,3}` (an IPv4 shape) and `xox[bp]-(?:[0-9]+-){2}[A-Za-z0-9]+` are refused with "a repeat {3,3} holds a repeat". The messages are `extra rule <id>: the regex has a nested quantifier (...); SEC-065` and `... repeats an alternation (...); SEC-065`, with no hint. |
| Evidence | Probe through `load_rules`: both regexes above raise `ValueError` with the messages quoted; `(?:[A-Z]{3}_){1,3}KEY` is accepted. The code's choice is the safer one (`(?:a+){30}b` is a degree-30 polynomial), so the spec text is what is wrong. No test asserts the hint. |
| Suggested fix | Reword SEC-065 to "a repeat of varying count inside a repeat whose maximum is above 1, or an alternation the parser keeps under such a repeat", and either add the hint to the two messages (with a test) or drop it from the spec. |

### U1-F15 (major): the keyword's case-insensitive match is untested; a planted fault loses uppercase `API_KEY = <uuid>` with every test green

| Field | Content |
|---|---|
| ID | U1-F15 |
| Severity | major (test gap; the code is right) |
| Status | confirmed (planted fault) |
| Requirement | SEC-060 (the entropy rule's keyword on the line), SEC-061 (exclusions lifted by a keyword), D-112; the rule file's "matched case-insensitively anywhere in a line"; V3 of the report |
| Where | `src/retrellysrag/security/secrets.py:463-468` (`_keyword_finder`, `re.IGNORECASE`, added by FB-U1); `tests/security/test_secrets.py:227-248` (only lower-case keywords), `behaviour_corpus` at `:759` (no upper-case keyword) |
| Scenario | Environment files and CI settings write names in upper case: `API_KEY = <uuid>` (a UUID-shaped API key, as several services issue), `Token <24-character token>`, `export API_TOKEN=<token>`. With `re.IGNORECASE` removed from `_keyword_finder`, `API_KEY = <uuid>` loses its `secret.assigned` finding to the UUID exclusion, and `Token <24 characters>` and `API_TOKEN=<token>` lose the entropy finding; the lower-case forms are unchanged. All 79 tests pass, the scan-code pin included, so this change of findings would also pass under the same `version`. |
| Evidence | Fault `"))", re.IGNORECASE)` to `"))")` at `secrets.py:468`: `79 passed`. Probe on the faulted code: `API_KEY = 123e4567-…` gives `[]` (unfaulted: `secret.assigned`); `Token q7Zp…` (24 characters) gives `[]` (unfaulted: `secret.entropy`). |
| Suggested fix | In `test_keyword_list_is_the_spec_list_and_each_keyword_counts`, also run each keyword upper-cased (the UUID case and the entropy case), and add `API_KEY = <uuid>` and `TOKEN <24-character token>` to `behaviour_corpus` (re-pin under version `"1"`). |

### U1-F16 (minor): the version pin covers less than V2 and V3 state

| Field | Content |
|---|---|
| ID | U1-F16 |
| Severity | minor |
| Status | confirmed (planted faults) |
| Requirement | SEC-064, SEC-073; U1-F13; report V2, V3 and "a new constant cannot slip past" |
| Where | `tests/security/test_secrets.py:815` (module names matching `_?[A-Z][A-Z0-9_]*` only); `secrets.py:593` (literal `120`, the data-URI look-back); `behaviour_corpus` (data-URI heads of 16 and 22 characters only) |
| Scenario | A finding-changing value written as a literal in a function, or as a lower-case module name, is outside the classification guard, and the corpus does not sit on its boundary. Shrinking the data-URI look-back from 120 to 30 characters makes a payload after `data:application/octet-stream;base64,` (37 characters) an entropy finding again, under the same `version`, with every test green. U1-F15 is a second instance. |
| Evidence | Faults, each `79 passed`: `start - 120` to `start - 30`; a new module constant `_head_window = 120`; a constant `WINDOW = 120` inside `_is_excluded`. The report's F13e (`_SPARE_LIMIT = 3`, upper case at module level) is caught. |
| Suggested fix | Move the `120` to a named module constant in `SCAN_CONSTANTS`, add a data URI with a head over 100 characters and one with a long media type to the corpus, and state in the test's comment that the pin samples behaviour and sees module-level upper-case constants only. |

### U1-F17 (minor): user regexes still accepted can run for minutes on one long line; `_compile` names only two such limits and calls them mild

| Field | Content |
|---|---|
| ID | U1-F17 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-065 ("A scan completes without catastrophic backtracking"), SEC-063, ING-094 |
| Where | `src/retrellysrag/security/secrets.py:344-351` (`_compile` docstring: "Two known limits ... each polynomial, not exponential"); `nested_quantifier`'s known limits at `:294-304` |
| Scenario | Common hand-written rules pass both checks and are quadratic or worse in one line: an unbounded greedy run before a literal that is missing (`\w+_secretkey`, `.*password`; only the lazy form is named), and several adjacent repeats over the same characters, whose degree grows with their number (`[a-z]*[a-z]*[a-z]*[a-z]*!` is about degree 5, not "cubic"). `max_line_chars` bounds only the entropy pass, so an extra rule runs on a 1 MB minified line in full. |
| Evidence | Probe, extra rule through `load_rules`, entropy off: `\w+_secretkey` on runs of `a` 0.06 s, 0.24 s, 0.88 s at 10k, 20k, 40k characters (quadratic; about 9 minutes at 1 MB by extrapolation); `.*password` 0.02, 0.08, 0.30 s at the same sizes; `[a-z]*[a-z]*[a-z]*[a-z]*!` 0.008, 0.17, 3.9 s at 50, 100, 200 characters. |
| Suggested fix | Name these forms in `_compile`'s docstring and in the spec 12 key help (with the fix report's pending proposal), and give the remaining risk a home: a time budget per file for the scan that sends the file to the dead-letter list (ING-094), with its own requirement, milestone and exit test. |

### The report's deviations, judged

| # | Judgement |
|---|---|
| 1 | Acceptable. Every kept alternation under a repeat is refused; linear rules such as `(?:%[0-9A-Fa-f]{2}\|[A-Za-z0-9._~-])+` and `"(?:[^"\\]\|\\.)*"` are refused too, and the second has no accepted rewrite (the unrolled form is a nested quantifier). A secret rule rarely needs either (`[A-Za-z0-9._~%-]+`, `"[^"]*"`), the refusal is at load, not a hang, and exact overlap detection is not simple. The cost should reach users in the spec 12 key help (pending proposal; U1-F17) |
| 2 | Right. A connection-string password that itself begins with `=` is lost; that is rarer than a comparison in code |
| 3 | Acceptable before a release, as the first round allowed |
| 4, 5 | Right: header lines hold no key material, and `b3` was not a value of the old regex either |
| 6 | Right in substance: the smallest distance of any corpus entropy value from a threshold is 0.082 (probe), not 0.09 as stated, far above any platform's last-bit difference |
| 7 | Right, and see U1-F17 for the degree growing with the number of repeats |

### Checked and found sound

- B1 to B4: the probe above, plus glued forms (a footer inside a header's dashes, a header inside
  a footer's dashes, header-header and footer-footer joins): no non-space body character the old
  regex masked is lost; header characters are masked only where a footer begins inside the next
  header's dashes, a malformed line, masking more. Whitespace-only values (a header followed at
  once by another) are dropped as placeholders; the old regex masked only spaces there.
- Linear pairing: the run loop visits each header once; the many-headers test fails on the
  report's quadratic F9b; durations 0.17 s and 0.12 s for the two scaling tests.
- The oracle `OLD_PRIVATE_KEY` equals the rule of 5fa1d94 character for character.
- `repeated_alternation`: refusals through groups, lookarounds and fixed counts; `?` and classes
  accepted; no shape found that passes both checks and backtracks exponentially (conditionals
  and backreferences add no choice points).
- Operator `(?::=|=>|:|=(?!=))`: `==`, `===`, `!=`, `<=`, `>=` spaced or not give nothing; a
  keyword inside the right-hand name (`stored_password_hash`) does not match.
- The findings digest: built from generated text and sorted data (no file line endings, no set
  order, no hash seed), same on 3.12 and 3.13; the module-constant guard catches a new
  upper-case module constant.
- `nested_quantifier`'s contract for Task 6 changes only by R2; `regex_check.py` exports are
  unchanged.
- The report's planted faults F9a, F9c, F10a, F11a, F11d and F12a reproduce as recorded.

## Audit of the re-review of FB-U1b

U1-F9 to U1-F13 are closed. U1-F15 is a new major finding after the second fix round. It is a test gap, not a code defect, so by "two rounds, then stop" the fix goes against a written invariant, not as a third patch of the mechanism:

- **Invariant K (keyword case).** A keyword of the rule file counts in any letter case, for every place a keyword decides a finding: the `secret.assigned` keyword, the keyword that lifts SEC-061's exclusions, and the keyword on the line that SEC-060's entropy rule needs.
- **Cases.** Each keyword of the rule file in lower case, upper case and mixed case, run through the UUID case and the entropy case; `API_KEY = <uuid>`, `TOKEN <24-character token>` and `export API_TOKEN=<token>` in the pinned corpus.

| Finding | Outcome |
|---|---|
| U1-F14 | Fix now. SEC-065 reworded to the check the code makes (CH-078); the two refusal messages gain the hint the spec states, with a test (FB-U1c) |
| U1-F15 | Fix now, test only, against invariant K and its cases (FB-U1c); re-pinned under version "1", since the code does not change |
| U1-F16 | Fix now (FB-U1c): the data-URI look-back becomes a named module constant in `SCAN_CONSTANTS`; the corpus gains a data URI with a head over 100 characters and one with a long media type; the test's comment states what the pin sees |
| U1-F17 | Fix now in part (FB-U1c): `_compile`'s docstring names the slow forms the check accepts, and the key help of `ingest.secrets.rules.extra` and `ingest.secrets.allowlist` names them (SEC-065, CH-078). A per-document time budget for the scan is placed in Task 29 (the job owns the document's steps): a scan past the budget is a scan failure, dead-lettered with `ING_SCAN_FAILED` (ING-094). Exit test: an extra rule that runs past the budget on one document dead-letters that document with `ING_SCAN_FAILED`, and the run goes on |
| Deviation 6 | The report's smallest margin is 0.082, not 0.09; recorded here, no change |
| T9-3 (from Task 9) | Fix now with FB-U1c: `load_rules` accepts 0 for the four `ingest.secrets` numbers, as CFG-102 allows |

## Re-review of FB-U1c

Unit: fix batch FB-U1c, commit c28b533 (`security/secrets.py`, `config/keys_ingest.py`,
`tests/security/test_secrets.py`, `tests/config/test_keys_ingest.py`, SEC-065 as worded by
CH-079), judged against invariant K and the outcomes of "Audit of the re-review of FB-U1b"
(U1-F14 to U1-F17, T9-3). `secret_rules.toml` is unchanged. Report:
`docs/plans/reports/m1-p2-fb-u1c.md`.

Method: read the diff, the report, SEC-060, SEC-061, SEC-065 (CH-078, CH-079) and CFG-102.
`uv run pytest tests/security tests/config/test_keys_ingest.py`: 198 passed (3.13). Planted
faults ran in a uniquely named scratch worktree of the current HEAD (the batch's `src/` files are
unchanged since c28b533), `PYTHONPATH` set to the worktree, bytecode off, `-n 0`, baseline
`104 passed` for the two test files; the worktree was removed afterwards and the main tree
untouched.

Counts: 0 blocker, 0 must-fix, 0 should-fix, 1 minor (FBU1c-N1, no action needed now). The
batch meets every outcome and invariant K holds.

### Outcomes

| Item | Verdict | Evidence |
|---|---|---|
| U1-F14 | Done | Both messages end `; SEC-065; spell the group out or use a character class`. Fault: drop `{_HINT}` from the nested message, or from the alternation message: the hint test fails (1 each). A regex that does not compile carries no hint (asserted) |
| U1-F15 (K) | Done | See the invariant table below |
| U1-F16 | Done | `_DATA_URI_LOOKBACK` is in `SCAN_CONSTANTS`. Faults: 120 to 100 and 120 to 105 (head of 100 needs 106 characters): the direct data-URI test and the pin fail; `{0,100}` to `{0,99}` and to `{0,101}`: both fail. 120 to 200 changes no behaviour (`_DATA_URI_HEAD` is anchored at `\Z` and bounded at 106 characters), so only the constant pin fails, which is right |
| U1-F17 | Done in the part assigned | `_compile`'s docstring and `_REGEX_HELP` name `\w+_secretkey`, `.*password` and the growing degree. Faults: drop the rewrite hint, the two literals or the word `degree` from the help: the help test fails (1 each). The time budget is in the kickoff's open-items table (line 193), with its exit test; Task 29 of the plan does not yet carry it (see the coordinator note below) |
| T9-3 | Done | `value < 0` to `value <= 0`: 6 fail (four per-key cases, the zero-means test, the config agree test); `value < 0` to `value < -1`: 5 fail; `bool` check removed: `test_invalid_rule_settings_are_refused` fails. Registry and loader agree on 0 and on -1 (the config test) |

### Invariant K: the places a keyword decides a finding

A keyword decides a finding at: (1) the `secret.assigned` regex (`(?i)`, `secret_rules.toml:91`);
(2) the exclusion lift, `_scan` calling `keyword_outside` (`secrets.py:675`); (3) the entropy
rule's keyword, `_entropy_findings` calling `keyword_outside` (`secrets.py:572`). (2) and (3) share
`_keyword_finder`, the only place `re.IGNORECASE` is set for them. No other path reads `keywords`
(grep: `_Lines.finder` and `_bundle`).

| Planted fault | Result |
|---|---|
| `_keyword_finder`: drop `re.IGNORECASE` | 2 fail: the K test, the scan pin |
| finder matches lower and UPPER only (no mixed case) | 2 fail: the K test, the pin. Mixed case is therefore tested, not only upper |
| finder matches lower and Capitalised only | 2 fail: the K test, the pin |
| exclusion lift (place 2) made lower-case only, one line in `_scan` | 2 fail: the K test, the pin |
| entropy keyword (place 3) made lower-case only, one line in `_entropy_findings` | 8 fail (the fault is blunt: it also breaks the lower-case tests that use an upper-case token), the K test among them |
| `(?i)` removed from the `secret.assigned` regex | 4 fail: `test_each_assigned_keyword_is_a_finding`, the K test, the rule-file pin, the scan pin |

The K test runs each of the nine keywords in lower, upper and mixed case through the three
places, plus the three environment-file shapes (`API_KEY = <uuid>`, `TOKEN <token>`,
`export API_TOKEN=<token>`), and those shapes and a mixed-case `PaSsWoRd` line are in the corpus.
Each of the three places has an assertion of its own (UUID with the assigned rule, UUID with an
extra rule, entropy). Invariant K holds.

### Version pin

Behaviour did not change, so `version = "1"` stays correct. Check: the corpus of the new test file
(109 items) run against the code of 907b32d (the previous `src/`) and against the current code
gives the same findings (same SHA-256 of the findings list, `e425d404...`, 109 items each). The pin
changed only because the corpus grew and `_DATA_URI_LOOKBACK` joined the constants, and the value
120 equals the literal it replaced. `secret_rules.toml` is not in the diff, so its table hash is
unchanged.

### Zero for the four numbers

Registry and loader accept 0 and refuse a negative number. What each 0 means for the scan:

| Key at 0 | Effect | Weakening? |
|---|---|---|
| `entropy.min_length` | Every token with a keyword on its line is tested against the entropy minimum; the keyword-free path still uses `max(40, min_length)` | No: more candidates, never fewer |
| `entropy.base64_min`, `entropy.hex_min` | Every token of at least `min_length` characters on a keyword line fires | No: more findings (noise, tested) |
| `max_line_chars` | `line_end - line_start > 0` is true for every non-empty line, so the entropy pass skips all text; every other rule runs in full | Yes for `secret.entropy` only, by the user's explicit setting |

The last case is the only one that makes the scan skip text, and it is acceptable: it is the
literal reading of SEC-065 ("skips entropy analysis on lines over `max_line_chars`"), it
does the same as a user adding `secret.entropy` to `ingest.secrets.rules.disabled` (an S list the
user may set), prefix and shape rules are untouched, and CFG-116 holds a numeric tuning key at its
default (module docstring of `keys_ingest.py`), so a value that is invalid, or a file that does
not parse, never leaves the scan at 0; only a valid value that a person wrote does. An empty token
cannot arise (`entropy_token` is `[A-Za-z0-9+/_-]+`), so 0 cannot reach a division.

### FBU1c-N1 (minor, no action needed now): two case-insensitive names are pinned by the rule-file hash only

| Field | Content |
|---|---|
| ID | FBU1c-N1 |
| Severity | minor |
| Status | confirmed (planted faults) |
| Requirement | SEC-060, SEC-064; invariant K by its wider reading |
| Where | `secret_rules.toml:57` (`secret.aws_secret`'s `keyword_line`, `(?i)`), `:86` (the connection-string rule, `(?i)`); no behaviour test with an upper-case name |
| Scenario | Removing `(?i)` from either line fails only `test_rule_file_content_is_tied_to_its_version__SEC_064` (the file hash), not a behaviour test: nothing asserts that `AWS_SECRET_ACCESS_KEY = <40 characters>` or `PASSWORD=...` is found by those rules. A later edit that re-pins the hash would lose that case unnoticed |
| Evidence | Faults G (line 57) and H (line 86): 1 failed each, the hash test. The loss is shallow today: `AWS_SECRET_ACCESS_KEY = <value>` is also found by `secret.assigned` and `secret.entropy` (probe), so no secret goes undetected |
| Suggested fix | Not part of invariant K as the audit wrote it (three places); add `AWS_SECRET_ACCESS_KEY = <40 characters>` and `AccountKey` in upper case to the per-rule fixtures when the file is next touched |

### Coordinator note (not a finding)

The audit puts the per-document scan time budget in Task 29 with its exit test. The kickoff table
carries it; the plan's Task 29 text and the failure table (`ING_SCAN_FAILED`, line 729) do not yet
say it, and it has no requirement ID. The report left this to the coordinator.

### New defects

None. `uv run pytest tests/security tests/config/test_keys_ingest.py`: 198 passed; the new tests
take well under 1 s each (the whole of both files runs in about 2.3 s); no process, port or timing
literal added; the help text carries no value (CFG-123). `NaN` and infinity are still accepted by
`load_rules` for the two float keys when called directly (deviation 5 of the report); the registry
refuses both before any value reaches the scan in production, so this is unchanged and not a new
defect.

## Audit of the re-review of FB-U1c

U1-F14 to U1-F17 and T9-3 are closed; invariant K holds in its three places. The unit is closed.

| Finding | Outcome |
|---|---|
| FBU1c-N1 | Fixed directly: `test_rule_keywords_count_in_any_letter_case__SEC_060` scans upper- and mixed-case `secret.aws_secret` keyword lines and connection-string names with every other rule disabled. Planted faults: `(?i)` dropped from the AWS keyword line, 2 failed; dropped from the connection-string regex as well, 4 failed |
| Scan time budget | A spec 15 open point, placed in Task 29 (kickoff "Deferred findings"); Task 29's dispatch carries it |
