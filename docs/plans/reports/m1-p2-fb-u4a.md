# M1 P2 fix batch FB-U4a: findings U4-F4, U4-F5 and U4-F7

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; review `docs/plans/reviews/m1-p2-u4-injection-keys.md`;
spec 15 section 4 rows `inj.marker` and `inj.hidden_chars` (CH-083), with the coordinator's later
brief from `docs/specs/reviews/15-ch083.md`.

## Items handed over, how each was met

| Item | How it was met | Tests |
|---|---|---|
| U4-F4: `inj.marker` finds the plugin's markers in every form SEC-012 escapes | The marker branch is `\[\[\s*(?:/\s*)?doc\s*:`, as the coordinator's brief set it: the same texts as SEC-012's `\[\[\s*/?\s*doc\s*:` (any case, any white space between the parts, line breaks included), written so it stays linear. The rule file's header states this one exception to "a gap is bounded and stops at a line break". `FORMS["inj.marker"]` gains spaced, tabbed, newline, CRLF, mixed-case and 1,000-space forms; `NEAR["inj.marker"]` gains `[[ doc ]]`, `[[//doc:x`, `[[ docs:` and `[ [doc:x`. The SEC-045 stress gains `[[` then 1 MB of spaces, of space-newline pairs, `[[/` then 1 MB of tabs, and `[[doc` then 1 MB of spaces | `test_every_form_of_a_rule_matches__SEC_045[inj.marker]`, `test_matching_ignores_case__SEC_040`, `test_each_rule_has_a_match_and_a_near_miss__SEC_045`, `test_patterns_linear_on_adversarial_megabyte__SEC_045` (serial, slow) |
| U4-F7: `inj.hidden_chars` counts U+FEFF anywhere but offset 0 | Class becomes `[​-‏‪-‮⁠-⁤⁦-⁩]\|(?<=[\s\S])﻿`: a U+FEFF counts unless it is the first character of the text passed. The old assertion that three interior U+FEFF are no finding is reversed; the leading case stays not counted; new cases: `"a" + FEFF*3 + "b"` is a finding, `FEFF*3` is not (two counted), `FEFF*4` is one finding at (1, 4) (a run at the start counts from its second character), `FEFF + ZWSP*2` is not, and `FEFF + ZWSP + "a" + ZWSP + "b" + FEFF` is one finding (1, 6) where the interior U+FEFF is the third. The not-counted neighbours list swaps 0xFEFF for 0xFEFE and 0xFF00. `FORMS` gains `"a﻿b﻿c﻿d"` | `test_hidden_characters_need_three_outside_a_leading_bom__SEC_045`, `test_every_form_of_a_rule_matches__SEC_045[inj.hidden_chars]`, `test_each_rule_has_a_match_and_a_near_miss__SEC_045` |
| Version bump and pins | `version = "2"`; `RULE_TABLES_SHA256["2"]` and `BEHAVIOUR_SHA256["2"]` added. The `"1"` entries stay, as the pins' comment says ("adds the new hash here") | `test_rule_file_and_code_are_tied_to_the_version__SEC_045` |
| U4-F5: `OPS_APPROVAL_PENDING` message | Now `"The action waits for the user's approval (approval {approval_id})."`: no `{estimate}`, no "nothing was done". This is true for a gated tool (OPS-080, no part done) and for a consent job written `paused` (OPS-017, ING-290). No caller in `src/` passes `estimate`; an extra `estimate=` argument is ignored by `render_message` (checked by hand) | `tests/ingest/test_codes.py::test_write_step_notices_registered__TIR_061` asserts the template holds `{approval_id}` and not `{estimate}`, the message names the id, says approval and user, holds no "nothing was done", no `{` and no `(unspecified)` |

## Files changed

- `src/retrellysrag/security/injection_rules.toml`: version 2, `inj.marker` marker branch, `inj.hidden_chars` class, header note on the marker's gap.
- `src/retrellysrag/model/codes_shared.py`: `OPS_APPROVAL_PENDING` message.
- `tests/security/test_injection.py`: fixtures, near misses, stress units, hidden-character test, version pins.
- `tests/ingest/test_codes.py`: the `OPS_APPROVAL_PENDING` assertions.

## Requirement IDs covered by passing tests

SEC-040 (spec 15 section 4 rows `inj.marker`, `inj.hidden_chars`), SEC-045 (rule data, version, linear time), OPS-080 and TIR-061 (the notice's message).

## Red run (before any `src/` change)

`uv run pytest -n 0 -q tests/security/test_injection.py tests/ingest/test_codes.py -p no:randomly`, with the new tests and the old rule file and message:

```
E           assert 'inj.marker' in set()                       (form "a [[ /doc :7f3a9c21]] b")
E           assert 'inj.hidden_chars' in set()                 (form "a﻿b﻿c﻿d")
E       AssertionError: assert 'inj.hidden_chars' in set()    (rule_ids_of("a" + FEFF*3 + "b"))
E       assert '546f74172e49...68664b8b6751b' == '4ebf708a63b6...448fb9cbb3bc6'   (behaviour pin)
E       AssertionError: assert ('{approval_id}' in 'Approval {approval_id} is waiting for the user (estimate: {estimate}); nothing was done.' and '{estimate}' not in ...
FAILED tests/security/test_injection.py::test_every_form_of_a_rule_matches__SEC_045[inj.marker]
FAILED tests/security/test_injection.py::test_every_form_of_a_rule_matches__SEC_045[inj.hidden_chars]
FAILED tests/security/test_injection.py::test_matching_ignores_case__SEC_040
FAILED tests/security/test_injection.py::test_hidden_characters_need_three_outside_a_leading_bom__SEC_045
FAILED tests/security/test_injection.py::test_rule_file_and_code_are_tied_to_the_version__SEC_045
FAILED tests/ingest/test_codes.py::test_write_step_notices_registered__TIR_061
6 failed, 38 passed, 1 deselected
```

The coordinator's later brief (any white space, line breaks included; the `FEFF*4` case) came after
a first fix with `[ \t]{0,10}` gaps. The newline fixtures it added fail on a spaces-and-tabs-only
form (fault F2 below), and the `FEFF*4` case fails on the committed code (fault F5).

## Guards added for a named failure

| Guard | Test | Mutant it fails on |
|---|---|---|
| Marker gap takes any white space, line breaks included (SEC-012's `\s`) | `test_every_form_of_a_rule_matches__SEC_045[inj.marker]` | F2 |
| Marker written `\s*(?:/\s*)?` not `\s*/?\s*` (quadratic on a white-space run after `[[`) | `test_patterns_linear_on_adversarial_megabyte__SEC_045` | F3 |
| `(?<=[\s\S])` before `﻿`: a leading U+FEFF is not counted | `test_hidden_characters_need_three_outside_a_leading_bom__SEC_045`, near miss `FEFF a ZWSP b ZWNJ c` | F4 |
| A U+FEFF after a U+FEFF still counts (a run at the start counts from its second character) | `test_hidden_characters_need_three_outside_a_leading_bom__SEC_045` (`FEFF*4` gives (1, 4)) | F6 |

## Planted faults

Each fault is one change to `src/` in a scratch worktree made with `git worktree add --detach <dir> HEAD`,
with the four changed files copied in (base run: 44 passed). Import from the worktree's own `src/`
checked. Commands: `uv run pytest -q -p no:cacheprovider -n 0 tests/security/test_injection.py`
(F1, F2, F4 to F6), `uv run pytest -q --serial tests/security/test_injection.py::test_patterns_linear_on_adversarial_megabyte__SEC_045`
(F3), `uv run pytest -n 0 -q tests/ingest/test_codes.py` (F7 to F10, with F7 run on the security file). The worktree was removed with `git worktree remove --force`.

| Fault (one line in `src/`) | Result |
|---|---|
| F1: marker branch back to `\[\[/?doc:` | 3 failed: `test_every_form_of_a_rule_matches__SEC_045[inj.marker]`, `test_matching_ignores_case__SEC_040`, `test_rule_file_and_code_are_tied_to_the_version__SEC_045` |
| F2: marker gaps `[ \t]*` (no line breaks) | the same 3 failed |
| F3: marker in SEC-012's own form `\[\[\s*/?\s*doc\s*:` | `test_patterns_linear_on_adversarial_megabyte__SEC_045` failed: "inj.marker: 64 KB of '[[   ...' took" over the 0.5 s probe bound (run 8.5 s) |
| F4: `\|﻿` (counted at offset 0) | 3 failed: `test_each_rule_has_a_match_and_a_near_miss__SEC_045`, `test_hidden_characters_need_three_outside_a_leading_bom__SEC_045`, the version pin test |
| F5: U+FEFF branch removed (the old rule) | 4 failed: `test_every_form...[inj.hidden_chars]`, `test_matching_ignores_case__SEC_040`, `test_hidden_characters_need_three_outside_a_leading_bom__SEC_045`, the version pin test |
| F6: `\|(?<!﻿)﻿` (wrong reading of a leading run) | 3 failed: near-miss test, hidden-character test, version pin test |
| F7: `version = "2"` back to `"1"` | 1 failed: `test_rule_file_and_code_are_tied_to_the_version__SEC_045` |
| F8: message back to the old text with `{estimate}` and "nothing was done" | 1 failed: `test_write_step_notices_registered__TIR_061` |
| F9: message "The action waits for the user's approval; nothing was done." | 1 failed: `test_write_step_notices_registered__TIR_061` |
| F10: message without `{approval_id}` | 1 failed: `test_write_step_notices_registered__TIR_061` |

## Commands run (Python 3.13.18)

| Command | Result |
|---|---|
| `uv run ruff check` | All checks passed, exit 0 |
| `uv run ruff format` on the changed files (then `--check`) | 22 files already formatted, exit 0 |
| `uv run pytest tests/security -q` | 222 passed, exit 0 |
| `uv run pytest --serial tests/security -q` | 1 passed (the linear test, 9.8 s), exit 0 |
| `uv run pytest --suite pipeline -q` | 554 passed, exit 0 |
| `uv run pytest tests/ingest/test_codes.py tests/cli -q` | 74 passed, exit 0 |

`--suite security` does not exist: `tests/security` belongs to the `pipeline` suite (`tests/conftest.py`
`SUITE_TABLE`), so I ran the directory and the `pipeline` suite. I did not run the full tree or
`--serial` on the whole tree, since other agents work in the same tree; the coordinator runs those.

## Deviations and assumptions

- The marker branch is unbounded (`\s*`), against the dispatch's "every repeat bounded", because
  the coordinator's later brief set `\[\[\s*(?:/\s*)?doc\s*:`. It is linear: each repeat runs once
  per `[[` start, the optional group holds its `\s*` at most once (`nested_quantifier` passes it),
  and white-space runs after different `[[` starts do not overlap. The 1 MB stress shows it.
- "The start of the text" for U+FEFF is index 0 of the string passed to `injection_check`, as the
  brief says. A chunk that begins mid-document with a U+FEFF does not count that one.
- The `"1"` pins are kept beside the `"2"` pins, following the pins' own comment.

## Proposed CH rows

None: no plan, spec or kickoff text changed. (The rule file's header comment is code.)

## Not done

Nothing left from the batch.
