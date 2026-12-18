# M1 P2 FB-U15b: fix batch for the re-review of U15 (path-rule regex count, partial dates)

| | |
|---|---|
| Task | FB-U15b (`docs/plans/reviews/m1-p2-u15.md`, "Audit of the re-review") |
| Findings fixed | U15-R1 (the owner's limit of one varying repeat), U15-R2 (a date that lacks a day or a month) |
| Python | 3.13.18 (`.venv`) |
| Suites | `config`, `pipeline`, and `tests/docs` (other agents were working in the same tree, so the whole tree was not run) |

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| U15-R1: a path-rule regex with more than one repeat whose count can vary is refused | `_unbounded_repeats` becomes `_varying_repeats`: a repeat counts when its minimum and maximum differ (`*`, `+`, `?`, `{n,}`, `{n,m}` with m > n; greedy, lazy or possessive), wherever it sits (groups, alternations, lookarounds, conditionals, atomic groups). A fixed count `{n}` or `{n,n}` is not counted. `_VARYING_LIMIT = 1`. The SEC-065 refusals (nested repeat, repeated alternation) stay and are checked first | `test_scope_path_rules_refuse_more_than_one_varying_repeat__ING_181__SEC_065` |
| U15-R1: every case of every round | The refused list holds U4-F3's and U15-F2's `[\w/.]*` x6 + `!`; U15-R1's `[\w/.]{0,255}` x6 + `!`, `[\w/.]{0,64}` x10 + `!`, `[^/]{0,4096}` x6 + `!`, `.{0,9999}` x6 + `!`; FB-U15's known limit `[^/]{0,4096}[^/]{0,4096}x`; repeats in a group, a lookahead, a negative lookahead, an alternation, a conditional and an atomic group; `?` (`a?b?`), lazy `?` (`a??b+`), possessive (`a*+b++`), `{n,m}` (`a{2,3}b{1,}`), lazy `*?`, a back-reference with two repeats, `^(?:a+)?$` | same |
| U15-R1: one varying repeat accepted; `{3}` not counted | The accepted list holds one repeat of each form (`x?`, `a*+b`, `docs/.*?x`, `(?=.*draft)`, `[\w/.]{0,65535}!`, `^v[0-9]{1,4}\.x`) and fixed counts that are not counted (`a{3}b{2,2}c*`, `(?:[0-9a-f]{4}-){3}`, `(?:a{3}){100}.*!`, `a{3}b{3}c{3}d{3}e{3}f{3}!`) | same |
| U15-R1: the refusal names the limit, suggests a glob rule, never echoes the regex | New text `_SCOPE_COUNT_EXPECTED` (below); the regex is in neither the message nor the detail (CFG-123) | same |
| U15-R1: both layers, write and load | Refused at write on the user and corpus layers; at load, the user file's value and a corpus-layer row holding U15-R1's ten-repeat probe are `invalid_value` and the list is ignored; other keys load | the refuse test (write); `test_scope_path_rules_with_two_varying_repeats_ignored_at_load__ING_181__CFG_110` (load) |
| U15-R1: evidence of the invariant | Every regex of the two lists that the registry accepts searches three 4,096-character adversarial paths (a long `a` run with no `!`, `a/` repeated, `1.` repeated) within 1.0 s per search. The path grows by a quarter per step, so a polynomial regex let through fails at a short path, not after minutes. Slowest accepted search here: 24 ms (`(?P<p>[^/]+)/(?P=p)/`); the test takes 0.42 s | `test_accepted_path_rule_regexes_search_a_long_path_quickly__ING_181__SEC_065` |
| U15-R1: checker docstring | The bounded-repeat known limit is gone; the docstring states the counted forms and the invariant | (text) |
| U15-R2: a date lacking a day or a month gives no candidate and is counted | `_Dates.parse` takes the precision from `dateparser`'s documented `DateData.parts` (the parts the text stated): year, month and day give `day` (or `datetime` with a time); exactly year and month give `month`; the year alone with period `year` gives `year` only when the text without its year is not itself a day or time to `dateparser` (a weekday, "noon"). Anything else gives no date. The `_Dates` and module docstrings are corrected | `test_dates_lacking_a_day_or_month_give_no_candidate__ING_160__DAT_003` |
| U15-R2: the re-review's inputs under several ingestion times | `Q3 2021`, `2021 Q3`, `December 2021 10:00`, `2021 at 5pm`, `noon 2021`, `2021, 10:30`, `Thursday 2021`, `Sat 2021` give no candidate and `date_unparsed` 8, under four `ingested_at` values whose day, month and weekday differ (2026-12-16T12:00Z, 2024-02-29T23:00Z, 2027-01-31T06:00Z, 2026-06-01T00:00Z). `March 2021`, `Thursday March 2021`, `2021`, `in 2021`, `12 March 2021`, `Friday, 12 March 2021`, `2021-03-12T10:00:00Z` keep their candidates with the same values under all four | same |

## Files changed

- `src/retrellysrag/config/keys_ingest.py` (path-rule checker region only)
- `src/retrellysrag/ingest/metadata.py` (`_Dates.parse`, new `_Dates._precision`, the `_Dates` and module docstrings)
- `tests/config/test_keys_ingest.py`
- `tests/ingest/test_metadata.py`

## Requirement IDs covered by passing tests

ING-181 and SEC-065 (path-rule regex limit), CFG-110 (at load), CFG-123 (no echo), ING-160 and DAT-003 (partial dates).

## Red runs

**Dates, in the main tree with `metadata.py` as at HEAD** (`timeout 600 uv run pytest -n 0 -q -p no:cacheprovider tests/ingest/test_metadata.py -k lacking`): `1 failed`.

```
FAILED tests/ingest/test_metadata.py::test_dates_lacking_a_day_or_month_give_no_candidate__ING_160__DAT_003
AssertionError: datetime.datetime(2026, 12, 16, 12, 0, tzinfo=datetime.timezone.utc)
At index 0 diff: ('Q3 2021', '2021-09-16') != ('March 2021', '2021-03')
Left contains 8 more items, first extra item: ('Sat 2021', '2021')
```

**Path rules, in the main tree with `keys_ingest.py` as at HEAD** (`... tests/config/test_keys_ingest.py -k "scope_path_rules or path_rule_regexes"`): `3 failed, 1 passed`.

| Test | Assertion on HEAD |
|---|---|
| `test_scope_path_rules_refuse_more_than_one_varying_repeat__ING_181__SEC_065` | the first refused pattern's text: `'at most one repeat whose count can vary' in 'list of tables whose regex has no repeat of varying count inside a repeat, ... at most one unbounded repeat (*, + or {n,}) ...'` (wording; behaviour shown below) |
| `test_scope_path_rules_with_two_varying_repeats_ignored_at_load__ING_181__CFG_110` | `assert set() == {('ingest.scope.path_rules', 'user', 'invalid_value')}` |
| `test_accepted_path_rule_regexes_search_a_long_path_quickly__ING_181__SEC_065` | `('[\\w/.]{0,255}' x6 + '!', 54, 1.30) ... assert 1.30 < 1.0`: U15-R1's probe accepted and 1.3 s at 54 characters |

The refuse test's first red was on wording. To show it red on behaviour, I ran it in a scratch worktree at HEAD with the wording assertion replaced by `pass`: `Failed: DID NOT RAISE RagError`. HEAD accepts 11 of its refused patterns: the four U15-R1 probes, `[^/]{0,4096}[^/]{0,4096}x`, `^v[0-9]{1,4}\.[0-9]{1,4}/.*`, `a?b?`, `a??b+`, `a{2,3}b{1,}`, `(x)?(?(1)a|b*)`, `^(?:a+)?$`.

## Guards, tests and mutants

| Guard (the failure it closes) | Test | Mutant it fails on |
|---|---|---|
| `_VARYING_LIMIT = 1` | refuse test, timing test | K1-limit, K7-compare |
| a repeat counts when its count can vary, bounded or not (U15-R1) | refuse, timing and load tests | K2-max |
| a fixed count is not counted | refuse test (accepted list) | K3-fixed |
| the count reaches into groups, lookarounds, conditionals | refuse test | K4-depth |
| lazy repeats counted | refuse test | K5-lazy |
| possessive repeats counted | refuse test | K6-possessive |
| the count refusal names the limit and a glob rule | refuse test | K8-message |
| no precision from a part the text lacks (U15-R2) | partial-date test | D1-fill |
| month precision only for exactly year and month (not with a time) | same | D2-month |
| year precision only for period `year` (not a quarter) | same | D3-quarter |
| a year with a weekday or time word gives no date | same | D4-weekday |
| a year with other words that are no day ("in 2021") keeps its year | same | D5-narrow |
| a full date with a time keeps `datetime` precision | same | D6-time |

## Planted-fault record

Script: `u15b/plant.py` in the session scratch directory. It replaces one line in `src/` of a scratch worktree at HEAD (`git worktree add --detach`, a uniquely named directory in the session scratch directory) that holds my four changed files, clears `__pycache__`, runs `PYTHONDONTWRITEBYTECODE=1 timeout 300 uv run pytest -n 0 -q -p no:cacheprovider <tests>`, and restores the line. Baseline in the worktree: 59 passed. The worktree was removed afterwards (`git worktree remove --force`).

| Fault | Change in `src/` | Tests run | Result |
|---|---|---|---|
| K1-limit | `_VARYING_LIMIT = 6` | `test_keys_ingest.py -k "varying or path_rule_regexes"` | exit 1, 2 failed (refuse, timing); the load test's probe has 10 repeats, so it passes |
| K2-max | `av[0] != av[1]` to `av[1] == constants.MAXREPEAT` (FB-U15's rule) | same | exit 1, 3 failed |
| K3-fixed | `if op in repeats and av[0] != av[1]:` to `if op in repeats:` | same | exit 1, 2 failed |
| K4-depth | recursion into sub-patterns to `total += 0` | `-k varying_repeat` | exit 1, 1 failed |
| K5-lazy | `MIN_REPEAT` left out | same | exit 1, 1 failed |
| K6-possessive | `POSSESSIVE_REPEAT` left out | same | exit 1, 1 failed |
| K7-compare | `if varying > _VARYING_LIMIT:` to `if False:` | `-k "varying or path_rule_regexes"` | exit 1, 3 failed |
| K8-message | the count refusal returns `_SCOPE_REGEX_EXPECTED` | `-k varying_repeat` | exit 1, 1 failed |
| D1-fill | `_precision`'s final `return None` to `return "day"` | `test_metadata.py -k lacking` | exit 1, 1 failed |
| D2-month | `parts == {"year", "month"}` to `{"year", "month"} <= parts` | same | exit 1, 1 failed |
| D3-quarter | `and period == "year"` removed | same | exit 1, 1 failed |
| D4-weekday | the remainder check to `if True:` | same | exit 1, 1 failed |
| D5-narrow | the remainder check to `if not rest:` | same | exit 1, 1 failed |
| D6-time | `{"year", "month", "day"} <= parts` to `==` | same | exit 1, 1 failed |

### Changed and removed tests

- **`test_scope_path_rules_refuse_more_than_one_unbounded_repeat__ING_181__SEC_065` became `test_scope_path_rules_refuse_more_than_one_varying_repeat__ING_181__SEC_065`.**
  - Every refused pattern of the old test is still in the refused list. Its faults are K2, K4, K5 and K7.
  - Every accepted pattern is still accepted except two, which the owner's limit now refuses on purpose: `^v[0-9]{1,4}\.[0-9]{1,4}/.*` (three varying repeats) and `^(?:a+)?$` (two).
  - The old assertion that the refusal text holds "unbounded" is replaced by the new wording (K8).
  - The "check reads every entry" clause is kept.
- **`test_scope_path_rules_known_limit_bounded_repeats_pass__ING_181` was deleted.** Its one clause, that `[^/]{0,4096}[^/]{0,4096}x` is accepted, is reversed on purpose by the owner's decision. The pattern is now in the refused list (K2).
- **`test_scope_path_rules_refuse_unknown_fields_and_nested_quantifiers__ING_181__SEC_065`.** Its accepted entry `^(?:a+)?$` ("an outer repeat of at most 1") is now refused by the count, so it is replaced by `^(?:[0-9]{3}-)?x`, which has one `?` over a fixed count.
  - The SEC-065 carve-out that entry showed can no longer be seen through this key. It stays covered in `tests/security/test_secrets.py` (`nested_quantifier("(?:a+)?b") is None`).
  - A nested-repeat regex is still refused with SEC-065's hint, because that check runs before the count.
- **The old versions run against the new code.** I took the three old tests from git (`git show HEAD:tests/config/test_keys_ingest.py`) and ran them against the new code in the worktree: `3 failed`. Each fails on a pattern its `ok` list accepts that the owner's limit refuses, which is the intended reversal.
- **The new partial-date test.** It is new, and no existing date test changed. `test_dates_are_read_relative_to_the_ingestion_time_never_the_clock__ING_160` and `test_dateparser_and_langid_errors_leave_null__DAT_031` pass unchanged.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the four files | `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the four files | `4 files already formatted`, exit 0 |
| `timeout 900 uv run pytest -q -p no:cacheprovider tests/config/test_keys_ingest.py tests/ingest/test_metadata.py tests/ingest/test_fingerprint.py tests/docs` | 265 passed, exit 0 |
| `timeout 900 uv run pytest -q -p no:cacheprovider --suite config --suite pipeline` | 1,609 passed, exit 0 |
| `timeout 900 uv run pytest --serial -q -p no:cacheprovider --suite config --suite pipeline` | 4 passed, exit 0 |
| `timeout 600 uv run pytest -n 0 -q tests/config/test_keys_ingest.py tests/ingest/test_metadata.py tests/ingest/test_fingerprint.py --durations=4` | 75 passed; slowest new test 0.42 s (the timing test), unmarked |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed, exit 0 (run after this report was written) |

I did not run the full tree or Python 3.12, because other agents are working in the same tree. The coordinator runs both.

## Other callers of the changed code

| Changed code | Other callers or paths | Covered by | Failure moved elsewhere? |
|---|---|---|---|
| `_scope_rules_problem` (count rule, new refusal text) | registry `validate` at write (user, corpus layers, `corpus_configure`) and at load (user file, corpus layer; CFG-110) | refuse test, load test, `test_pattern_validators_do_not_swallow_unknown_errors__CFG_103`, the nested-quantifier test | Stored rules with two or more varying repeats (accepted before) are now ignored at load as invalid values. No release has shipped, so no stored data exists |
| `_Dates.parse` | `extract_metadata` (parser dates, counted as `date_unparsed`), `_body_dates` (body mentions, not counted), `_Dates.for_language` (probes `2000-01-01`, a full date) | the partial-date test; body tests; `test_dateparser_and_langid_errors_leave_null__DAT_031` | A body mention lacking its day or month now gives no candidate. `_DATE_RE` matches month and year (kept) and full dates, so I know of none it matches that lacks a part. An error in the second (remainder) parse is counted as `dateparser`, under the same handler |

## Deviations and assumptions

1. **The re-review's exit test is overridden by the owner's limit.** The exit test kept `^v[0-9]{1,4}\.[0-9]{1,4}/.*` accepted. Under "more than one repeat whose count can vary is refused" (audit), it is refused. I followed the audit.
2. **Two refusal texts.** The SEC-065 refusal and the count refusal now carry different `detail.expected` texts, so each refusal says what is wrong (spec review F1). A regex that breaks both gets the SEC-065 text, because that check runs first.
3. **How the date precision is read.** The precision comes from `dateparser`'s `DateData.parts`, an attribute that `dateparser` documents (`dateparser>=1.5,<2` in `pyproject.toml`). A quarter (`Q3 2021`) reports `parts == ('year',)` with period `quarter`, so the year case also requires period `year`.
4. **A weekday with a year alone.** For `Thursday 2021`, `dateparser` reports the same `parts` and period as `2021`. The text without its year (`Thursday`) is parsed by the same parser; if it reads as a date or time, the text gives no date. So `in 2021` and `(2021)` keep `2021`, and `Thursday 2021` gives no date under every base. Under a 2024-02-29 base, `dateparser` itself returns nothing for it. This costs one more parse, only for a year-only text that holds other words.
5. **A weekday with a month and year.** `Thursday March 2021` keeps `2021-03`. Its value states only what the text states, and it was the same under all four bases probed.
6. **Bound in the timing test.** The bound is 1.0 s per search, not under 1 s, so the test is not marked `serial`. It is about 40 times the slowest accepted search measured here (24 ms).

## Open finding for the coordinator (not fixed: outside this batch, needs a decision)

The audit's invariant says no pattern an agent can write stalls the worker. A path-rule regex with no repeat at all breaks it. Sequential alternations whose branches can match the same text backtrack exponentially, for example `(?:aa|a)` written out 22 times then `!`, or `(?:ab|ab)` 22 times then `!`.

- **The registry accepts both** on the corpus layer: there is no repeat, so no repeated alternation and a varying count of 0.
- **Measured here:**
  - `(?:aa|a)` x22 + `!` takes 4.7 s on 200 characters (x18: 0.30 s; x20: 1.17 s).
  - `(?:ab|ab)` x22 + `!` takes 1.03 s on 120 characters.
- **Possible fix.** Count each alternation of more than single characters as a varying construct toward the same limit of one. That would be a new rule on top of the owner's decision, so I did not add it.

## CH rows proposed

None for files I changed: I edited no plan, spec or kickoff. Spec 03 needs the wording below (another agent owns `docs/specs/03-ingestion.md` now).

## Not done

- Full tree and Python 3.12 not run (see above).
- The open finding above.

## Behaviour for the spec

For the `spec-writer`, spec 03. This is what the code does now.

**ING-181, the path-rule regex limit.** Replaces FB-U15's "at most one unbounded repeat" and its known limit.

> A `regex` in `ingest.scope.path_rules` holds at most one repeat whose count can vary: `*`, `+`, `?`, `{n,}` or `{n,m}` with m greater than n, greedy, lazy or possessive, counted wherever it sits (groups, alternations, lookarounds, conditionals, atomic groups). A fixed count `{n}` (or `{n,n}`) is not counted. The SEC-065 refusals still apply: no repeat of varying count inside a repeat whose maximum is above 1, and no alternation of more than single characters under such a repeat. With one varying repeat, matching a path costs time at most linear in the path length times that repeat's span (about 3 to 25 ms at 4,096 characters). A regex over the limit is refused at write on every layer (`CFG_VALUE_INVALID`, message `The value for ingest.scope.path_rules is not valid.`, the regex never echoed) and is an invalid value at load (CFG-110), so that layer's list is ignored. Most path rules need no regex: use a `glob` rule, or one `[^/]+` to capture a path segment.

`detail.expected` by case:

| Entry | `detail.expected` |
|---|---|
| a regex SEC-065's check refuses | `list of tables whose regex has no repeat of varying count inside a repeat and no alternation under a repeat; spell the group out or use a character class` |
| a regex with more than one varying repeat | `list of tables whose regex has at most one repeat whose count can vary (*, +, ?, {n,} or {n,m}; a fixed count {n} is not counted); use a glob rule instead, or match a path segment with one [^/]+` |

The other rows of FB-U15's table (not a table, another field, a non-text field, a regex that does not compile) are unchanged.

**ING-160 and section 10.1, dates lacking a day or a month.** Add to the date rules:

> A date never takes a part from the ingestion time (DAT-003). A text from a parser or the body gives a date only when it states every part its precision shows: year, month and day (precision `day`, or `datetime` with a time); a year and a month and nothing else (`month`); or a year alone, with nothing else in the text that reads as a day or a time (`year`). So a quarter (`Q3 2021`), a month and a time without a day (`December 2021 10:00`), a year with a time (`2021 at 5pm`, `noon 2021`) or a year with a weekday (`Thursday 2021`) gives no candidate, and a parser's such text is counted as `date_unparsed`, like a text without its year. `March 2021` and `Thursday March 2021` give `2021-03`; `2021` and `in 2021` give `2021`.

## FB-U15c

| | |
|---|---|
| Task | FB-U15c: U15-R4, as audited in `docs/plans/reviews/m1-p2-u15.md` ("FB-U15b and U15-R4") |
| Base | c5f543b (FB-U15b committed) |
| Files changed | `src/retrellysrag/config/keys_ingest.py` (path-rule checker region only), `tests/config/test_keys_ingest.py` |
| Python | 3.13.18 (`.venv`) |

### What changed

- **The cap.** `_alternation_ways(pattern)` is the product of the branch counts of every alternation group in the regex. It is counted wherever a group sits: inside groups, lookarounds, atomic groups, a `?`, or another alternation. The check refuses a regex whose product is above `_ALTERNATION_LIMIT` (`[CAL]`).
- **What is not a group.** An alternation that the `re` parser turns into a character class is no group: single characters such as `(?:a|b)`, or what follows a shared first character such as `(?:ab|ac)`, which becomes `a[bc]`. A conditional `(?(1)a|b)` chooses its branch by the group and does not backtrack between branches, so it is not counted.
- **Order of the checks.** SEC-065's check runs first, then the varying-repeat count, then the alternation cap.
- **The walker.** `_varying_repeats` and `_alternation_ways` share one walker, `_nodes`, which reaches every node at every depth.
- **The refusal.** A new text, `_SCOPE_BRANCH_EXPECTED` (below), names the limit and suggests a glob rule or separate rules. It never echoes the regex.
- **The invariant.** The `_scope_rules_problem` docstring now states it: work at most linear in the path length, times the one varying repeat's span, times the alternation ways.

### The cap: 4, not 16

The audit allowed lowering the cap: "if any exceeds the budget, lower the cap until the worst case is well under it". I chose 4.

Worst accepted case at each cap, measured on this Mac over 4,096-character adversarial paths (a run of `a`, `a/`, `1.`, `ab`). Each pattern is one `.*` plus groups whose branches match the same text, then a `!` the path lacks:

| Cap | Two-way groups and `.*` | One cap-way group `(?:a|aa|...)` | One cap-way group `(?:.|..|...)` |
|---|---|---|---|
| 2 | 0.064 s | 0.064 s | 0.13 s |
| 4 | 0.16 s | 0.13 s | 0.26 s |
| 8 | 0.39 s | 0.32 s | 0.56 s |
| 16 | 0.87 s | 0.77 s | 1.12 s |

At 16 the worst case exceeds the timing test's 1.0 s bound. At 8 it is about half the bound, which a hosted runner at twice the local time would reach. At 4 the worst case is about a quarter of the bound; in the final test run the slowest search took 0.17 s.

So the audit's cases are scaled to a cap of 4:

| Audit's case at 16 | Case at 4 | Result |
|---|---|---|
| four two-way groups accepted | two two-way groups (`(?:aa|a)(?:aa|a)!`) | accepted |
| five two-way groups refused | three two-way groups | refused |
| one 16-way group accepted | one 4-way group (`^(docs|notes|guides|api)/[^/]+\.md$`) | accepted |
| one 17-way group refused | one 5-way group (`^(docs|notes|guides|api|blog)/`, `(?:a|aa|aaa|aaaa|aaaaa)!`) | refused |

`^(docs|notes)/[^/]+\.md$` is accepted, and both U15-R4 probes are refused.

**Real rules.** A rule that needs five or more alternatives is written as separate rules or as a glob.

### Tests

| Test | What it holds |
|---|---|
| `test_scope_path_rules_refuse_alternation_product_over_the_cap__ING_181__SEC_065` (new) | Every pattern in `_OVER_THE_ALTERNATION_CAP` is refused on the user and corpus layers, with text holding `at most 4 ways together`, `glob rule` and `separate rules`, and without the regex. Those patterns are the two probes; three two-way groups (8 ways), with and without a `.*`; a 5-way group in two forms; 4 x 2; a group inside a group (2 x 2 x 2); a group inside a lookahead, under `?`, and inside an atomic group; a capturing group. Every pattern in `_AT_THE_ALTERNATION_CAP` is accepted: the audit's `^(docs|notes)/[^/]+\.md$`, a 4-way group, two two-way groups, single-character alternations (classes), shared-first-character alternations (classes), three conditionals. Every entry is read |
| `test_scope_path_rules_over_a_limit_ignored_at_load__ING_181__CFG_110` (FB-U15b's load test, parametrized) | `[two-varying-repeats]` is FB-U15b's probe, unchanged. `[over-the-alternation-cap]` is `(?:aa|a)` x22 + `!`. Each is an invalid value at load in the user file and in a corpus-layer row; other keys load; a valid rule loads |
| `test_accepted_path_rule_regexes_search_a_long_path_quickly__ING_181__SEC_065` (extended, now marked `slow`) | The candidates now include both alternation lists. `_AT_MOST_ONE_VARYING` gains eight worst cases at the cap with the one varying repeat: `.*`, `[^/]*`, lazy `.*?`, `.{0,4096}`, a repeat between groups, a 4-way `a`-run group, a 4-way `.`-run group, a lookahead. The path set gains `ab` x2048. A pattern of the accepted lists is searched over the whole 4,096-character path at once. A pattern of a refused list, which is timed only when the check let it through, still starts at 16 characters and grows by a quarter, so a blow-up fails in seconds. The test takes about 2.1 s, so it is marked `slow` |

### Red run on c5f543b

The main tree's `keys_ingest.py` was at HEAD c5f543b (`git diff --quiet HEAD` held) when I ran `timeout 600 uv run pytest -n 0 -q -p no:cacheprovider tests/config/test_keys_ingest.py -k "scope_path_rules or path_rule_regexes"`. Result: exit 1, `3 failed, 3 passed`.

| Test | Assertion on c5f543b |
|---|---|
| `test_scope_path_rules_refuse_alternation_product_over_the_cap__ING_181__SEC_065` | `Failed: DID NOT RAISE RagError` (the first probe accepted) |
| `test_scope_path_rules_over_a_limit_ignored_at_load__ING_181__CFG_110[over-the-alternation-cap]` | `assert set() == {('ingest.scope.path_rules', 'user', 'invalid_value')}` |
| `test_accepted_path_rule_regexes_search_a_long_path_quickly__ING_181__SEC_065` | `('(?:aa|a)' x22 + '!', 86, 1.458) ... assert 1.458 < 1.0`: the probe was accepted and took 1.46 s at 86 characters |

All three are red on behaviour. The `[two-varying-repeats]` case passed, as it should: its rule shipped in FB-U15b.

### Guards, tests and mutants

| Guard | Test | Mutant it fails on |
|---|---|---|
| `_ALTERNATION_LIMIT = 4` (not higher) | refuse test | A1-cap16 |
| `_ALTERNATION_LIMIT = 4` (not lower: a 4-way group is accepted) | refuse, varying and timing tests (their accepted lists) | A2-cap3 |
| the cap comparison | refuse, load and timing tests | A3-compare |
| a product, not the largest group | same | A4-product |
| groups counted at every depth (shared walker) | refuse test and varying test | A5-depth |
| the cap refusal has its own text | refuse test | A6-message |
| FB-U15b's count, after the refactor onto `_nodes` | varying, load and timing tests | K1-limit, K2-max, K3-fixed, K5-lazy, K6-possessive, K7-compare |

### Planted-fault record

The script is `u15b/plant_c.py` in the session scratch directory. For each fault it:

1. replaces one line in `src/retrellysrag/config/keys_ingest.py` of a scratch worktree at c5f543b, which holds my two changed files (a uniquely named directory in the session scratch directory);
2. clears `__pycache__`;
3. runs `PYTHONDONTWRITEBYTECODE=1 timeout 300 uv run pytest -n 0 -q -p no:cacheprovider tests/config/test_keys_ingest.py -k "scope_path_rules or path_rule_regexes"`;
4. restores the line.

The worktree baseline was 35 passed. I removed the worktree afterwards with `git worktree remove --force`.

| Fault | Change | Result |
|---|---|---|
| A1-cap16 | `_ALTERNATION_LIMIT = 16` | exit 1, 1 failed (refuse) |
| A2-cap3 | `_ALTERNATION_LIMIT = 3` | exit 1, 3 failed (refuse, varying, timing) |
| A3-compare | `if ways > _ALTERNATION_LIMIT:` to `if False:` | exit 1, 3 failed (refuse, load `[over-the-alternation-cap]`, timing) |
| A4-product | `ways *= len(av[1])` to `ways = max(ways, len(av[1]))` | exit 1, 3 failed (same three) |
| A5-depth | `_nodes` does not recurse (`for inner in []:`) | exit 1, 2 failed (refuse, varying) |
| A6-message | the cap refusal returns `_SCOPE_COUNT_EXPECTED` | exit 1, 1 failed (refuse) |
| K1-limit | `_VARYING_LIMIT = 6` | exit 1, 2 failed (varying, timing) |
| K2-max | `av[0] != av[1]` to `av[1] == constants.MAXREPEAT` | exit 1, 3 failed (varying, load `[two-varying-repeats]`, timing) |
| K3-fixed | `op in repeats and av[0] != av[1]` to `op in repeats` | exit 1, 3 failed (varying, nested-quantifier, timing) |
| K5-lazy | `MIN_REPEAT` left out | exit 1, 1 failed (varying) |
| K6-possessive | `POSSESSIVE_REPEAT` left out | exit 1, 1 failed (varying) |
| K7-compare | `if varying > _VARYING_LIMIT:` to `if False:` | exit 1, 3 failed (varying, load `[two-varying-repeats]`, timing) |

**Changed tests.**

- **The load test.** It was renamed from `..._with_two_varying_repeats_ignored_at_load...` and parametrized. Its one clause, FB-U15b's probe invalid at load in both layers with a valid rule still loading, is the `[two-varying-repeats]` case, and that case fails on K2 and K7.
- **The timing test.** Its old clause (every accepted regex of the lists is fast at 4,096 characters) is kept. The one change is that patterns known to be accepted are searched at full length at once, not grown. The grown path remains for patterns of the refused lists, which is the path a mutant reaches. That is shown by K1, K2, K7, A3 and A4.

### Commands and results

| Command | Result |
|---|---|
| `uv run ruff check src/retrellysrag/config/keys_ingest.py tests/config/test_keys_ingest.py` | `All checks passed!`, exit 0 |
| `uv run ruff format --check src/retrellysrag/config/keys_ingest.py tests/config/test_keys_ingest.py` | `2 files already formatted`, exit 0 |
| `timeout 900 uv run pytest -q -p no:cacheprovider tests/config/test_keys_ingest.py tests/ingest/test_metadata.py tests/ingest/test_fingerprint.py tests/docs` | 267 passed, exit 0 |
| `timeout 900 uv run pytest -q -p no:cacheprovider --suite config --suite pipeline` | 1,619 passed, exit 0 |
| `timeout 900 uv run pytest --serial -q -p no:cacheprovider --suite config --suite pipeline` | 4 passed, exit 0 |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed, exit 0 (run after this section was written) |

I did not run the full tree or Python 3.12, because other agents are working in the same tree.

### Deviations and assumptions

1. **The cap is 4, not the audit's 16.** The reasons are above; the audit allowed lowering it. The audit's case list is scaled to 4.
2. **What counts as a group.** An alternation group is what the `re` parser keeps as a `BRANCH` node. Alternations it rewrites into a character class are not counted, nor are conditionals, because they do not backtrack between branches. `(?:ab|ab)` parses as `ab` followed by a two-way branch of empty items, so it counts 2, and the probe of 22 of them is refused.
3. **The timing test is marked `slow`.** Its call phase is about 2.1 s, over the 2 s budget for an unmarked test. The cost is the eight worst cases at the cap, each searched over four 4,096-character paths.
4. **The bound is a sufficient condition, not a measured one.** The invariant (path length x span x ways) is what the limits keep. The timing test is evidence for the listed worst cases, not proof for every regex.

### Behaviour for the spec (FB-U15c)

For the `spec-writer`, spec 03 ING-181. Add this to the path-rule regex limit of FB-U15b's wording:

> The alternation groups of a `regex` allow at most 4 ways together `[CAL]`: the product of their branch counts, counted wherever a group sits (inside groups, lookarounds, atomic groups, a `?` or another alternation). An alternation of single characters, or one whose branches share their first character and differ in one character after it, is read as a character class and is no group; a conditional `(?(1)a|b)` is not counted. So `^(docs|notes)/[^/]+\.md$` (2) and `^(docs|notes|guides|api)/` (4) are accepted; `^(docs|notes|guides|api|blog)/` (5) and three two-way groups (8) are refused. With one varying repeat and at most 4 ways, matching a path costs time at most linear in the path length times that repeat's span times the ways (the worst case measured, about 0.17 to 0.26 s at 4,096 characters). A regex over the cap is refused at write on every layer (`CFG_VALUE_INVALID`, message `The value for ingest.scope.path_rules is not valid.`, the regex never echoed) and is an invalid value at load (CFG-110). Write a rule that needs more alternatives as separate rules or as a `glob` rule.

New `detail.expected` row:

| Entry | `detail.expected` |
|---|---|
| a regex whose alternation groups allow more than 4 ways together | `list of tables whose regex's alternation groups (a|b) allow at most 4 ways together (the product of their branch counts); use a glob rule or separate rules instead` |

Check order: SEC-065, then the varying-repeat count, then the alternation cap. A regex that breaks more than one gets the text of the first.

**CH rows proposed:** none. I changed no plan, spec or kickoff.
