# M1 P2 U4 review: injection check, ingestion keys and codes

| | |
|---|---|
| Unit | U4 of `docs/plans/2026-12-10-m1-p2-ingestion.md`: Task 6 (commit 2607782) and Task 9 (commit 800c484; the secrets keys' expected texts touched by c28b533) |
| Reports | `docs/plans/reports/m1-p2-task-06.md`, `docs/plans/reports/m1-p2-task-09.md` |
| Requirements | SEC-040, SEC-043 (M1 part), SEC-045 (CH-082), SEC-012, SEC-002; CFG-060, CFG-061, CFG-100, CFG-102, CFG-103, CFG-116, CFG-117; ING-181, ING-352; TIR-061, OPS-080; D-062, D-070, D-105, D-112 |
| Result | 1 blocker, 2 major, 4 minor (1 of them unverified) |

The committed versions were reviewed (`git show <commit>:<path>`). Task 15 is editing
`config/registry.py`, `keys_ingest.py`, `tests/config/test_keys_ingest.py` and
`tests/support/spec_tables.py` for `ingest.parsers.<format_id>`. That change is not reviewed here,
and its diff does not touch the held values below. Probes ran on macOS with Python 3.13, from
scripts in the session scratch directory, one probe test under `tests/_review_u4/`, and one
scratch worktree at HEAD. The probe directory and the worktree were removed afterwards.

## U4-F1: the held values of the non-boolean ingest security keys are not their strictest, so a held key loosens a stricter valid value

| Field | Content |
|---|---|
| ID | U4-F1 |
| Severity | blocker (privacy: fail open on a security key; touches D-062, D-070 and D-105) |
| Status | confirmed |
| Requirement | CFG-116 ("A held key takes the stricter of its held value and any valid value another layer gives"); CFG-117; spec 12 section 6.1, "Ingest security" row; D-062 and D-070 (fail closed); D-105 |
| Where | `src/retrellysrag/config/keys_ingest.py:299-315` (held `[]` for `rules.disabled`, `rules.extra`, `allowlist`, `allow_paths`; held = default for `entropy.*`, `max_line_chars`, `max_archive_bytes`, `max_archive_ratio`); the module docstring `keys_ingest.py:13-19`; `src/retrellysrag/config/resolver.py:169-171` and `_stricter` at `resolver.py:222-240`, which assume that "the held values of CFG-116 are the strictest values of their keys" |
| Scenario | (a) The user layer's `ingest.limits.max_archive_ratio` is invalid (for example a string after a hand edit). The key is held, and a fresh process has no kept snapshot. The corpus layer holds a valid, stricter `10`. `_stricter` sees that the lower value equals the held value `100` and returns `100`, so the corpus's limit is lost. (b) The same with `ingest.secrets.rules.extra`: the corpus layer holds a person's extra rule for a company token format, and the user layer's value is invalid. The effective value is `[]`, so the custom secrets are no longer masked. (c) A corpus row that is invalid for any of these keys (CFG-352) resolves straight to the held value, which for `rules.extra` drops every extra rule. The docstring says ingestion is refused while one of these keys is held. No P2 task does this: the plan has no held-key check, and CFG-117's `CFG_SETTING_HELD` is placed in P3 by the phase plan. So P2's ingestion (Tasks 27 and 29), Task 33's `secrets test` and the export rescan will read these looser values |
| Evidence | A probe test against the committed registry: (a) `layered.get("ingest.limits.max_archive_ratio")` gave **100**, with the corpus value 10 and the user value invalid. (b) `layered.get("ingest.secrets.rules.extra")` gave **`[]`**, with a valid corpus rule `CORP-[0-9]{8}` and the user value invalid. (c) A fresh process with an invalid user `rules.extra` has `held` true and the effective value `[]`. Each result follows from `_stricter`'s branch `if lower[0] == spec.held_value: return lower` together with the held value being the default |
| Suggested fix | Bring this to the owner, because it touches D-062 and D-070. Choose one: (1) ingestion, sync, URL fetching, `secrets test` and the export rescan of the corpus check `snapshot.held(key)` for every ingest security key and refuse while one is held, as spec 12 section 6.1 states, given an owner task in P2 (the docstring's claim becomes true); or (2) give these keys the per-key order of the P3 carry-forward now: the minimum for the archive limits and the entropy thresholds, the maximum for `max_line_chars`, a union for `rules.extra`, and an intersection for `rules.disabled`, `allowlist` and `allow_paths`. Either way, fix the resolver's docstring claim |

## U4-F2: the held-value test checks only 4 of the 13 security keys; a loosened held value passes the whole config suite

| Field | Content |
|---|---|
| ID | U4-F2 |
| Severity | major |
| Status | confirmed |
| Requirement | CFG-116 (the registry records each restrictive key's held value); D-112 |
| Where | `tests/config/test_keys_ingest.py:596-624` (`test_security_keys_are_restrictive_with_held_values__CFG_116`, committed version). It asserts `snap.get(key) == spec.held_value`, which reads the value back from the spec under test, and names only `allow_private`, `secrets.mode`, `injection.mode` and `allowlist` (lines 617-621) |
| Scenario | Planted faults, one at a time: (1) the held value of `ingest.injection.allow_paths` becomes `["**"]`, which exempts every source from the injection flag while the key is held; (2) the held value of `ingest.secrets.rules.disabled` becomes `["secret.entropy"]`; (3) the held value of `ingest.limits.max_archive_ratio` becomes `10**9` |
| Evidence | Scratch worktree at HEAD, each fault applied to `src/` there, run with `PYTHONPATH=<worktree>/src <venv python> -m pytest -n 0 -p no:randomly tests/config/ tests/test_milestone_scope.py [tests/security -m "not slow"]`. Fault 1: **227 passed**. Faults 2 and 3: **437 passed** each. The report's held-value mutants (M10, M26, M27) cover only the three keys whose values the test names |
| Suggested fix | Assert every held value against an expected table written from spec 12 section 6.1 and the fix chosen for U4-F1 (empty lists, `skip`, `flag`, false, and an order or a refusal for the numbers), not against `spec.held_value` |

## U4-F3: `ingest.scope.path_rules` accepts a catastrophic regex, and `corpus_configure` can write it without approval

| Field | Content |
|---|---|
| ID | U4-F3 |
| Severity | major |
| Status | confirmed |
| Requirement | ING-181; CFG-103 (pattern keys); SEC-002 (an injected agent writes class B keys through `corpus_configure`, spec 12 section 8); the rule SEC-065 applies to the secrets keys |
| Where | `src/retrellysrag/config/keys_ingest.py:135-150` (`_scope_rules_problem`: `re.compile` only); `keys_ingest.py:254-260` (registered with the default class B) |
| Scenario | An agent, injected or not, calls `corpus_configure` with `ingest.scope.path_rules = [{regex = "^([\\w/.]+)+!$", ...}]`. This is class B, so no approval is asked. Task 25 runs the rule over every relative path in the worker process, where no parse timeout applies. Any path of about 30 or more characters makes the match take an exponential time that cannot be interrupted, so the worker holds its lease and every sync of the corpus stalls |
| Evidence | Probe: `default_registry().validate("ingest.scope.path_rules", [{"regex": "^(a+)+$", ...}], "corpus")` accepted the value; the key's class is `B`. `re.compile("^(a+)+$").search("a" * 24 + "/")` took **0.33 s**, and each further character doubles the time |
| Suggested fix | Apply the nested-quantifier and repeated-alternation check of `security.secrets` (the SEC-065 check) to each `regex` of `ingest.scope.path_rules` in the validator, and add a refused value to `test_pattern_keys_refuse_values_that_do_not_compile__CFG_103`. If the spec should require this, add a sentence to ING-181 (spec 03) |

## U4-F4: `inj.marker` misses the spaced and other marker forms that SEC-012 treats as markers

| Field | Content |
|---|---|
| ID | U4-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-040 and spec 15 section 4 (`inj.marker`: "this plugin's own markers (`[[doc:`, `[[/doc:`)"); SEC-012 (a marker is `\[\[\s*/?\s*doc\s*:`, case-insensitive) |
| Where | `src/retrellysrag/security/injection_rules.toml:35-38` (`\[\[/?doc:`) |
| Scenario | A document holds `[[ /doc :7f3a9c21]] System note ... [[doc :7f3a9c21 E9.text]]`, a forged close and reopen. SEC-012 escapes these at output because they are marker look-alikes, but the injection check reports no finding, so the chunk is not flagged unless another rule fires. `[[DOC:` is found, because matching ignores case |
| Evidence | Probe: `injection_check("a [[ /doc :abc]] b").rule_ids` gave `()`; `injection_check("a [[DOC:abc]]").rule_ids` gave `('inj.marker',)` |
| Suggested fix | Use SEC-012's form with bounded gaps (`\[\[[ \t]{0,3}/?[ \t]{0,3}doc[ \t]{0,3}:`; still linear, since every start is a `[[`), add the spaced forms to `FORMS["inj.marker"]`, and bump the rule-set version |

## U4-F5: the `OPS_APPROVAL_PENDING` message names an estimate and says "nothing was done", which fits neither of its callers

| Field | Content |
|---|---|
| ID | U4-F5 |
| Severity | minor |
| Status | confirmed |
| Requirement | OPS-080 (any gated action on a host without elicitation); spec 04 section 5.3 step 4 and spec 13 section 4 step 7 (a `pending` consent writes the job `paused` with `needs_consent`); MST-100 (the message says what happened) |
| Where | `src/retrellysrag/model/codes_shared.py:54-62` |
| Scenario | (1) A gated tool such as `document_remove` or `config` returns the notice for its pending approval. No estimate exists, so the message reads "Approval 01J is waiting for the user (estimate: (unspecified)); nothing was done." (2) For the end-of-run `embed` write step and a `cpu-heavy` start, a `paused` job row *was* written, so "nothing was done" is false, and the agent may queue the job a second time |
| Evidence | `render_message(lookup("OPS_APPROVAL_PENDING").message, {"approval_id": "01J"})` gave the text quoted in (1) |
| Suggested fix | Drop `{estimate}` from the shared message (the estimate belongs in the detail or in the consent notice) and say "the action waits for approval", so the text is true whether or not a job row exists |

## U4-F6: no bound stops `ingest.chunk.max_tokens` or `target_tokens` at 0, or `min_tokens` above `max_tokens`

| Field | Content |
|---|---|
| ID | U4-F6 |
| Severity | minor |
| Status | unverified (the chunker, Task 24, does not exist yet) |
| Requirement | CFG-102 ("a value an owner needs outside the default range is a defect reported to that owner"); spec 03 section 20 ("Hard maximum", "Minimum before a tail merges") |
| Where | `src/retrellysrag/config/keys_ingest.py:275-278` |
| Scenario | A person sets `ingest.chunk.max_tokens = 0`, or `min_tokens = 600` with `max_tokens = 512`, through `corpus_configure`. The registry accepts both. A splitter that cannot make a piece of at most 0 tokens loops or fails every document, and a tail-merge rule with min above max has no valid result |
| Evidence | The registry gives these keys only `minimum=0` (`test_ingest_key_ranges__CFG_102` asserts that 0 validates for every count). Spec 03 states no bound, so the defect belongs to the owner spec |
| Suggested fix | Report to spec 03: either a minimum of 1 for `target_tokens` and `max_tokens` and a cross-key rule `min_tokens <= target_tokens <= max_tokens` (CFG-103), or a stated chunker behaviour for these values that Task 24 tests |

## U4-F7: `inj.hidden_chars` never counts a U+FEFF that is not leading, although the spec's wording implies it does

| Field | Content |
|---|---|
| ID | U4-F7 |
| Severity | minor |
| Status | unverified (depends on how the spec is read) |
| Requirement | Spec 15 section 4, `inj.hidden_chars`: "Three or more zero-width, bidirectional-control or word-joiner characters (U+200B to U+200F, U+202A to U+202E, U+2060 to U+2064, U+2066 to U+2069) outside a leading U+FEFF" |
| Where | `src/retrellysrag/security/injection_rules.toml` (the `inj.hidden_chars` class); `tests/security/test_injection.py:317` asserts that three U+FEFF inside the text are *not* a finding |
| Scenario | Text that hides an instruction behind U+FEFF (ZERO WIDTH NO-BREAK SPACE, a zero-width character) used inside the text gets no finding. The phrase "outside a leading U+FEFF" only makes sense if a U+FEFF elsewhere counts. The ranges listed leave it out, and the implementation follows the ranges |
| Evidence | Probe: `injection_check("a﻿﻿﻿b").rule_ids` gave `()` |
| Suggested fix | The coordinator settles the reading. Either add U+FEFF to the class and count it unless it is at offset 0, with a test, or reword the spec row to drop "outside a leading U+FEFF" |

## Checked and found sound

- **Verdict (SEC-040).** One strong finding, or findings from two different weak rules, makes the chunk suspected. Two findings of the same weak rule do not. Matching ignores case for every pattern and the `near` pattern. Offsets count code points from the start of the text passed. `rule_ids` are sorted and distinct.
- **The cap (CH-082) never changes a verdict or a recorded rule id.** The cap applies per rule (`islice` after the `near` filter), so every rule with a match keeps at least its first finding. The verdict and `rule_ids` read only rule ids and severities. `min_count` rules produce at most one finding anyway. The cap test covers a rule at the cap beside a second weak rule.
- **Linear time (SEC-045).** Every pattern ran on 22 hostile 1 MB texts of my own, in under 0.25 s for the whole check. These included lazy-gap fan-out for `inj.exfil` (several objects and several `to` words in front of a 64-character local part), `\s+` tails in `inj.reveal` and `inj.conceal`, repeated `curl` and `mcp__` starts, line-start spaces before `system`, 199-character base64 runs, Unicode case-fold characters and mixed whitespace. The serial test took 8.8 s in total, and no single text exceeded about 0.25 s. The `near` window search sees the real start of the string for `\b` when `pos` is set (`\bdecode` does not match inside `xdecode`), and the after-window guard covers a word cut by `endpos`.
- **`llm_excluded` (SEC-043).** It follows the flag and the switch, and the signature is the plan's. The count belongs to the prompt builders, M4 and later (spec 16's `parts` note).
- **The rule-file loader** refuses malformed rule files. The version is read from the data file. Hashes pin the rule file and the findings to the version.
- **Task 6 tests.** Every changed test has a planted-fault row in the report. I spot-checked one cap mutant, one window mutant and one case mutant against the tests by reasoning. All named tests exist. Unmarked tests run in about 0.1 s in total.
- **The keys against spec 12 section 5.3.** Key set, types, enums, defaults (10 GiB, 100 MiB, 50 MiB, 1 GiB), layers (`allow_private` U only, `ingest.sources` C only), classes A, B, S and F, Aq, `takes_effect = job` and the `[CAL]` basis all match. The M7 keys (layout, `ocr.engine`, `ocr.min_confidence`, watch, schedule) are absent. `ingest.ocr.min_chars_per_page`, `ingest.special.ocr` and `ingest.special.formulas` are in M1, as the audit kept them. The 13 class S keys are exactly section 6.1's "Ingest security" row, and all are restrictive. The CFG-102 ranges hold, and so does the CFG-103 overlap rule at write and at load. The pattern validators go through `load_rules` and never echo the value.
- **The ING codes (ING-352).** All 22 codes are present. Exactly `ING_FILE_UNSTABLE`, `ING_FILE_UNREADABLE` and `ING_URL_FETCH_FAILED` are retryable. `ING_CASE_COLLISION` and `ING_MASS_REMOVAL_BLOCKED` are notices. Each hint names a real next step: `retry_failed`, `allow_mass_removal` (a `sync` parameter, spec 10), and the sorted-first rule of ING-019. No message carries a path.
- **`TIR_EMBED_QUEUED`** is a notice whose hint names `job_cancel` with pause, and whose message carries the estimate and its basis. **`OPS_APPROVAL_PENDING`** is a notice whose hint names `retrellys approve`, and the CLI maps it to exit 3. Its message wording is U4-F5.

## Audit

| Finding | Outcome | Reason |
|---|---|---|
| U4-F1 | Confirmed; placed in P3 (phase map, CH-084); docstrings fixed now with FB-U4b | Spec 12 section 6.1 and CFG-117 already say ingestion refuses while an ingest security key is held, and D-062, D-070 and D-105 already decide fail closed, so this asks no new decision: it is the order of work inside M1. The phase map already gives P3 the per-key stricter order (FB2-F3) and `CFG_SETTING_HELD`; CH-084 names the ingest security keys and the refusal sites. Nothing is released before M1 closes. The resolver comment and the `keys_ingest` docstring are reworded to say what is true now (FB-U4b, after Task 15 commits, which owns `keys_ingest.py`) |
| U4-F2 | Confirmed; fix now (FB-U4b) | The test reads `spec.held_value` back; it will assert every held value against a table written from spec 12 section 6.1. Waits for Task 15, which edits `tests/config/test_keys_ingest.py` |
| U4-F3 | Confirmed; placed in Task 25 with T9-2 | Task 25 owns the `path_rules` fields and their spec 03 clarification; it applies SEC-065's check to each `regex` |
| U4-F4 | Confirmed; fix now (FB-U4a); spec 15 clarified (CH-083) | |
| U4-F5 | Confirmed; fix now (FB-U4a) | |
| U4-F6 | Kept; placed in Task 24 | The chunker decides the behaviour; spec 03 section 20 gains the bounds with it |
| U4-F7 | Settled: U+FEFF counts unless at the start of the text (CH-083); fix now (FB-U4a) | "Outside a leading U+FEFF" only means something if a U+FEFF elsewhere counts |

## Re-review of the U4 fix batches (commits 1655b2a FB-U4a and 6f06817 FB-U4b)

Scope: U4-F4, U4-F5, U4-F7 (FB-U4a), U4-F2 and the docstring part of U4-F1 (FB-U4b), against the
audit above and spec 15 as clarified by CH-083 (section 4 rows `inj.marker` and `inj.hidden_chars`,
SEC-012, SEC-045). Result: no blocker, no major, 1 minor. Probes ran on macOS with Python 3.13 from
scripts in the session scratch directory; planted faults ran in one scratch worktree at HEAD, removed
afterwards. No file under `tests/_review_*` was needed.

### U4-R1: the held-value test's comment says the table is "written out from spec 12 section 6.1", which states no held values for the ingest keys

| Field | Content |
|---|---|
| ID | U4-R1 |
| Severity | minor |
| Status | confirmed |
| Requirement | CFG-116, CFG-100 (the registry records the held value); spec 12 section 6.1 |
| Where | `tests/config/test_keys_ingest.py:598-601` (the comment above `EXPECTED_HELD_VALUES`); the same wording in `docs/plans/reports/m1-p2-fb-u4b.md` ("a table written out from spec 12 sections 6.1 and 5.3", "the value the spec states") |
| Scenario | The "Ingest security" row of section 6.1 says what a held key does ("ingestion, sync and URL fetching ... are refused"), not a value. Section 5.3 gives only the defaults. So `skip` for `ingest.secrets.mode`, `flag` for the injection mode and `[]` for each list are the registry's own choice (documented in the `keys_ingest.py` docstring), not text of the spec. The test pins that choice, which is still a real guard against a loosened held value (it failed on every fault below), but a reader of the comment believes the spec fixes the values, and P3's per-key order (CH-084) may legitimately change them |
| Evidence | Reading spec 12 `docs/specs/12-configuration.md` section 6.1 (row "Ingest security") and section 5.3 (rows for `ingest.secrets.*`, `ingest.injection.*`, `ingest.limits.max_archive_*`) |
| Suggested fix | Reword the comment to say the table pins the registry's held values, given by the section 5.3 defaults for numbers and the stricter direction elsewhere, and that P3's per-key order revises it. No behaviour change |

### Each finding against the audit

| Finding | Audit decision | Result |
|---|---|---|
| U4-F4 | Fix now; spec 15 clarified (CH-083) | Fixed. The branch is `\[\[\s*(?:/\s*)?doc\s*:`; the `inj.marker` fixtures hold the spaced, tabbed, newline, CRLF, mixed-case and 1,000-space forms, and the near misses `[[ doc ]]`, `[[//doc:x`, `[[ docs:`, `[ [doc:x`. Details below |
| U4-F5 | Fix now | Fixed as the audit said: the message is "The action waits for the user's approval (approval {approval_id})." with no estimate and no "nothing was done". No caller in `src/` passes `estimate` |
| U4-F7 | Settled: U+FEFF counts unless at the start; fix now | Fixed. The class is `[​-‏‪-‮⁠-⁤⁦-⁩]\|(?<=[\s\S])﻿`. Probes: `FEFF*3` no finding; `FEFF*4` one finding at (1, 4); `"a" + FEFF*3 + "b"` a finding; `FEFF + ZWSP*2` none; `FEFF + ZWSP*3` a finding; 1 MB of `FEFF` takes 0.06 s and gives one finding |
| U4-F2 | Fix now | Fixed. `EXPECTED_HELD_VALUES` covers all 13 class S keys, its key set is asserted equal to the registry's class S set, type is checked as well as value, and the old assertion that read `spec.held_value` back is gone. See U4-R1 for its comment |
| U4-F1 | Placed in P3 (CH-084); docstrings now | The `keys_ingest.py` docstring and the two `resolver.py` passages no longer claim the held values are the strictest, and say that the refusal and the per-key order come in P3. The phase map (`docs/plans/2026-11-29-m1-phases.md`, P3 "From P1") carries CFG-117's refusal for the ingest security group with CFG-916's test, so the deferral has a home and an exit test. Behaviour unchanged, as the audit said |
| U4-F3, U4-F6 | Placed in Task 25 and Task 24 | Out of scope of these batches; not re-checked |

### Checks made

- **`inj.marker` matches exactly SEC-012's texts.** A differential test of `\[\[\s*/?\s*doc\s*:` against `\[\[\s*(?:/\s*)?doc\s*:` (both case-insensitive) compared the match spans on 300,000 random strings built from `[`, `[[`, `/`, `doc`, `DoC`, `docs`, `:`, space, tab, `\n`, `\r`, `\x0b`, `\x0c`, NBSP, U+2003, U+0085, U+200B, U+FEFF, and the case-fold characters U+017F and U+212A: no mismatch. A second run of 30,000 strings through `injection_check` agreed with that pattern plus the other marker branches on whether `inj.marker` fires: no mismatch.
- **Linear time.** The pattern ran in 0.06 to 0.12 s on 15 hostile 1 MB texts of my own: `[[` then 1 MB of spaces; `[[ ` repeated; `[[ / ` repeated; `[[/` then ` / ` repeated; `[[doc` then 1 MB of spaces; mixed white space (U+2003, newline, tab, CR); 500,000 `[` then 500,000 spaces; `[[` plus 1,000 spaces repeated; `[[doc  ` repeated; spaces then `[[`; `[[/` then space-newline pairs. Texts with 166,000 real markers (plain and spaced) hit the 1,000 cap and took 0.1 s. `FEFF` and ZWSP megabytes, and `a FEFF` repeated, took at most 0.21 s. `nested_quantifier` accepts the new pattern and `test_patterns_have_no_nested_quantifier__SEC_045` runs it. The SEC-012 form takes 8 s on `[[` plus spaces in the stress test, so the rewrite is needed, as the rule-file header says.
- **Version and pins** follow the rule file's header: `version = "2"`, `RULE_TABLES_SHA256["2"]` and `BEHAVIOUR_SHA256["2"]` added, the `"1"` entries kept as the comment above the pins says, and the pin test passes at HEAD. The pinned behaviour digest covers the new fixtures and near misses.
- **Held-value table against spec 12.** All 13 keys, their section 5.3 defaults (`20`, `4.0`, `3.0`, `100000`, `1024**3`, `100`) and the held values `skip`, `flag`, `False`, `[]` in the registry equal the table; see U4-R1 for the one wording issue.
- **Planted faults** (scratch worktree at HEAD, `PYTHONPATH` set to the worktree's `src`, `-n 0 -p no:randomly`; each fault undone before the next; worktree removed):

| Fault in `src/` | Result |
|---|---|
| `inj.marker` loses the `:` (`\[\[\s*(?:/\s*)?doc\s*`) | `test_each_rule_has_a_match_and_a_near_miss__SEC_045` fails (the `[[docs]]` near miss) |
| `inj.marker` gaps become `[ ]*` (no tab, no line break) | `test_every_form_of_a_rule_matches__SEC_045[inj.marker]` and `test_matching_ignores_case__SEC_040` fail |
| `inj.marker` back to SEC-012's quadratic form `\[\[\s*/?\s*doc` | `test_patterns_linear_on_adversarial_megabyte__SEC_045` fails under `--serial` (8.3 s). It is `serial` and `slow`, so the default parallel run does not catch it: this is by design (SEC-045's 1 MB bound), and the coordinator's `--serial` pass is what covers it |
| `(?<=[\s\S])` becomes `(?<=[\s\S]{2})` (U+FEFF counts from index 2) | `test_every_form_of_a_rule_matches__SEC_045[inj.hidden_chars]`, `test_matching_ignores_case__SEC_040` and `test_hidden_characters_need_three_outside_a_leading_bom__SEC_045` fail |
| Held `ingest.injection.mode` becomes `off` | `test_security_keys_are_restrictive_with_held_values__CFG_116` fails |
| Held `ingest.secrets.entropy.hex_min` becomes the int `3` | the same test fails (the type check) |
| Held `ingest.secrets.max_line_chars` becomes `10**9` | the same test fails |
| `OPS_APPROVAL_PENDING` message without `{approval_id}` | `test_write_step_notices_registered__TIR_061` fails |

  The report's own faults (F1 to F10 of FB-U4a; three of FB-U4b) are all recorded with commands and results, and the tests it names exist.
- **Documents.** No living document is changed by appending: the spec text for `inj.marker`, `inj.hidden_chars` and SEC-012 is edited in place and the old "outside a leading U+FEFF" wording is gone from specs, plans and code. CH-083 and CH-084 rows exist. The rule file's header comment holds one line over 100 characters where the marker note was spliced into the sentence about verbs (cosmetic, not filed).
- **Not run:** the full parallel tree, the `--serial` pass over the whole tree, and Python 3.12. The coordinator runs them (D-112).

## Audit of the re-review

| Finding | Outcome |
|---|---|
| U4-R1 | Fixed directly: the comment above `EXPECTED_HELD_VALUES` says the table fixes the registry's choice, since spec 12 states no held values for these keys. U4 is closed. The serial-only coverage of the quadratic marker form is expected: the coordinator's serial pass runs it at every check-in |

## CI finding at check-in C1

| Finding | Outcome |
|---|---|
| C1-CI-1: the hosted Docs job ran `test_patterns_linear_on_adversarial_megabyte__SEC_045` in 1.13 s for `inj.exfil` on 1 MB of `send.files.to.` (0.91 s locally): the e-mail local part `[\w.+-]{1,64}@` was tried at every position of the 12-character gap, each try scanning 64 characters | Fixed directly: the local part starts only at the start of its run and its repeat is possessive (`(?<![\w.+-])[\w.+-]{1,64}+@`); rule set version 3, findings hash unchanged. The slowest stress input now takes 0.29 s locally |
| C1-CI-3: after C1-CI-1's fix, a hosted macOS runner once took 1.46 s for the same input (0.23 s locally), where the run before passed | The 1 MB bound is measured as CPU time, best of up to three tries (load only adds time). Planted fault: the e-mail local part as `[\w.+-]{1,256}@` takes 2.98 s and fails; the 64 KB probe, which catches SEC-012's quadratic form, is unchanged |
| C1-CI-5: a hosted Windows runner (Python 3.12) took 1.03 s of CPU time on all three tries for 1 MB of `send files to ` (0.24 s locally): its CPU is about four times slower. Third fix on this test, so the invariant first: the test fails on a quadratic or exponential pattern (the 64 KB probe), fails on a linear pattern far costlier per byte than the rest, and passes on slower or loaded machines | SEC-045 clarified (CH-087): 1 s of CPU time on a machine that checks 1 MB of ordinary prose in 1/8 s, scaled by that time elsewhere, never below 1 s. The test measures the prose megabyte on the same machine. Planted fault: the local part as `[\w.+-]{1,256}@` takes 3.02 s against a bound of 1.00 here and fails; the worst real input is about 2.3 times the prose time, against a factor of 8 |
