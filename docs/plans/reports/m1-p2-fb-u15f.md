# M1 P2 fix batch FB-U15f: a time budget per path for path-rule regexes, matched with `regex`

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; source: the audit of the re-review of FB-U15e
(`docs/plans/reviews/m1-p2-u15.md`, U15-E1 to U15-E5) and the owner's decision of 2026-12-19:
keep the static checks of `ingest.scope.path_rules` as a first line, and match the rules with
the `regex` library, all the regex rules of one path sharing one time budget `[CAL]` of about
1 s. Requirements: ING-181, SEC-065 (SEC-002 for why). Nothing was committed.

**Result.** Done, with one addition the brief did not name, which the change made necessary:
a **size cap** on a path-rule regex's counts (deviation 1). `regex` writes a counted repeat out
in full when it compiles it: `a{1000000}` took 280 MB, `a{100000000}` 26 GB, and
`a{2147483647}` was still running after 20 s (an earlier probe process was killed at that
point for lack of memory). `re` keeps a count, so the static checks accepted these. Without a
cap, compiling a value at write would let an agent's `corpus_configure` call use up the
server's memory. **The cap's value (16,384 `[CAL]`) needs the coordinator's or the owner's
confirmation.**

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| 1. `regex` a direct dependency, lock pins unchanged, plan row, CH row | `pyproject.toml`: `"regex>=2026.12.2,<2028"` (the locked version as the floor). `uv lock`: `uv.lock` gains only `regex` in `retrellysrag`'s dependency list and `requires-dist` (2 lines, below); no other pin moved. The plan's dependency table has a `regex` row; CH-130 added to `docs/changes.md`. `lock_checks.py` then failed on the runtime lock (`missing from the lock: ['regex']`), so I rebuilt it as FB-U17 did: `uv build --wheel --out-dir plugin/runtime/wheels` and `uv lock --project plugin/runtime --upgrade-package retrellysrag`. `plugin/runtime/uv.lock` gains one line. The register note and NOTICE now say `regex` is direct | `register_check.py` 0 problems; `lock_checks.py` 0 problems in 88; `licence_scan.py` 0 failures in 93; docs suite (holds `tests/tools`) 696 passed |
| 2. Validation compiles with the matching engine (VERSION0); allow-list refuses what lies outside it | `_scope_rules_problem` now compiles with `re`, checks the size cap, then compiles with `regex.compile(pattern, regex.VERSION0)` before the other limits. A form `re` compiles and `regex` refuses (`a*{e<=1}`) is refused as a regex that does not compile. Forms both compile but read differently are refused as features outside the allow-list (`_engine_feature`): a brace that is not a count (`{e<=1}` is fuzzy matching in `regex`, literal text in `re`), and a `[` inside a class (POSIX `[[:alpha:]]`, nested sets). Syntax differences checked: `\p{}`, `\X`, `\G`, `\K`, `(?|...)`, `(?V1)`, `(*FAIL)`, `(?r)`, `(?b)` and the other `regex` flags are refused by `re`'s compile. Atomic and possessive forms are refused by the allow-list as before. V1 set operations (`--`, `&&`, `\|\|`, `~~`) are literal in V0, so both engines agree; nested sets are refused by the `[` rule. Fuzz: 400,000 random short patterns over regex syntax. Leaving out braces and brackets, the only meaning difference found was `\B` on the empty string, and a path is never empty (deviation 6) | `test_scope_path_rules_compile_with_the_matching_engine__ING_181__SEC_065` (every accepted list of the file also compiles with `regex`); faults V1, V3 to V6 |
| 3. Matching in the metadata step; warning and count patterns | `ingest/metadata.py`: `_scope_hints` makes one `_Budget` per path (`_clock() + PATH_RULE_BUDGET_S`). `_path_rule` compiles (`_compiled`, VERSION0, an LRU of 32 outside `regex`'s own cache of 500) and searches (`_search`, `timeout=` what is left). `extract_metadata` has no caller in `src/` yet (Task 27 is its first), so I followed the step's existing patterns. A count kind beside `scope_rule` and `tag_rule` goes in `Metadata.failures` (ING-294 sums them per run). A parser-style warning string goes in a new `Metadata.warnings`. No `ING_` code fitted (those are errors and run-report warnings with codes), so none was added. New for spec 03: warning `scope_rule_timeout=timed_out:<indexes, or none>;not_run:<count>` and count `scope_rule_timeout` | budget tests below |
| 4. Tests first: E1, E2, 100 slow rules on one 4,096-character path within budget plus margin, no match, warning; honest rule matches; budget per path | `test_regex_path_rules_of_one_path_share_one_time_budget__ING_181__SEC_065` (`[0.5]` unmarked, 0.5 s; `[production-budget]` marked `slow`, 1.0 s, asserts the constant is 1.0). It runs an honest rule, E1, E2, 100 slow rules, a late honest rule and a glob rule over `docs/v1.2/` plus 4,086 `a`, and asserts: elapsed under budget plus 2 s, exactly one slow rule timed out, every regex rule after it not run, no hint from a slow rule, the warning holds no path text. `test_each_regex_rule_is_given_what_is_left_of_the_path_budget__ING_181__SEC_065` uses a fake clock and fake engine, so no wall clock: timeouts 1.0 then 0.75, a compile that spends the rest, not run with 0 left, glob rules and rules that cannot apply use no budget. `test_the_budget_is_per_path_and_a_timed_out_rule_is_no_match__ING_181__SEC_065` (fake engine): a second path gets 1.0 again, a timed-out rule that would match gives no hint, and with nothing timed out there is no warning | all pass; faults B1 to B8 |
| 5. U15-E3 four forms, P1 to P4; U15-E4 | `.*(.){14}!`, `.*(?:(.)(.)){7}!`, `.*(?i:A{14})!`, `(?i:.*A{14})!` added to `_OVER_THE_WORK_LIMIT`. Each of P1 to P4 fails the refusal test, and the committed test survives each (table below). E4: the counting is kept. The "slowest accepted" figure is corrected to 0.47 s (`(.)*(?:a{3}\|a{2}\|a\|b){1}!`, now in `_TIMED_ACCEPTED`) in the work-limit comment, the validator's docstring and the timing list's comment, all stating these are `re` times and that the budget is the bound | `test_scope_path_rules_refuse_work_over_the_limit_after_a_long_repeat__ING_181__SEC_065`; slow timing test passes with the added form |
| 6. Planted faults for the budget, in the worktree named by the brief, removed afterwards | 22 faults, all fail a test (table below). Worktree removed (`git worktree remove --force`, exit 0) | |
| 7. Suites, Python 3.12, ruff | Commands and results below | |

`git diff uv.lock`:

```
@@ -1079,6 +1079,7 @@ dependencies = [
     { name = "python-pptx" },
+    { name = "regex" },
     { name = "ruamel-yaml" },
@@ -1130,6 +1131,7 @@ requires-dist = [
     { name = "python-pptx", specifier = ">=1.0.2,<2" },
+    { name = "regex", specifier = ">=2026.12.2,<2028" },
     { name = "ruamel-yaml", specifier = ">=0.19,<0.20" },
```

## What the `regex` engine changes (measured, macOS, Python 3.13, regex 2026.12.2)

| Form | `re` | `regex` |
|---|---|---|
| E1 `(?:.*){1}(?:\w{62}\|\w{61}\|\w{60}\|\w{59})!`, 4,096 `a` | 2.3 s | 0.000 s |
| E2 `[^<1,000 non-BMP>]*!` | 5.7 s | 0.000 s |
| `(.)*a{14}!` (accepted) | fast | 0.99 s |
| `((.))*(?:ab){2}!` (accepted), `ab` repeated | fast | 2.07 s |
| `(.)*(?:a{2}){2}!` (accepted, in `_TIMED_ACCEPTED`) | 0.30 s | 1.25 s |
| `a{1000000}` compile | instant | 280 MB |
| `regex` timeout precision | | 0.01, 0.05, 0.2 s budgets stopped at 0.0100, 0.0500, 0.2001 s |
| `timeout=-1` | | no timeout at all (ran 0.61 s): guarded, never passed |

So the two must-fix probes are no longer slow, but accepted forms that are slow under `regex`
exist: the static limits were calibrated on `re`. The budget is what bounds a path.

## The rule as built

- `PATH_RULE_BUDGET_S = 1.0` `[CAL]`, `_clock = time.monotonic` (replaced in tests through
  `monkeypatch`).
- Per path, one deadline. For each rule in list order: a rule that cannot apply is counted
  `scope_rule` and uses no budget. A rule whose glob does not match uses none. A glob-only rule
  applies without the budget. For a regex rule, nothing left means it is not run. Otherwise it
  is compiled, and if the compile spent the rest it counts as timed out. Otherwise it is
  searched with `timeout=` what is left, and `TimeoutError` counts as timed out with no match.
  The library takes a negative timeout as none, so no value of 0 or less is ever passed.
- When any rule timed out or was not run: one warning
  `scope_rule_timeout=timed_out:4;not_run:2` (indexes into the list, from 0; `none` when only
  not-run rules) and `failures["scope_rule_timeout"]` = timed out plus not run.
- The first rule per key still wins (CH-111), and later rules for a key that already has a hint
  still run (U15-E5's option b was not taken: the owner's choice was the budget).
- Error classes at the boundary (`_path_rule`): `regex.error` (a template escape such as `\q`)
  and `IndexError` (a group the regex lacks) mean the rule cannot apply, counted `scope_rule`,
  and the document goes on. `TimeoutError` means no match, counted `scope_rule_timeout`, with
  the warning. Anything else propagates: a defect, so the document fails (DAT-031's rule).
  Tests: `test_scope_rules_that_cannot_apply_are_counted_not_fatal__ING_181`, the budget tests,
  and `test_scope_rule_errors_outside_the_listed_ones_propagate__ING_181`.

Validation order (first broken limit named): fields; compiles with `re`; **size cap**;
**compiles with `regex` VERSION0**; SEC-065; one varying repeat; 4 ways; allow-list (nodes,
then **text the engines read differently**); work limit unless start-anchored.

## Red runs

New and changed tests against the committed code (scratch worktree at `55890b6`, new test
files copied in, `PYTHONPATH` on the worktree's `src`, module path checked):

```
FAILED tests/ingest/test_metadata.py::test_regex_path_rules_of_one_path_share_one_time_budget__ING_181__SEC_065[0.5]
FAILED tests/ingest/test_metadata.py::test_regex_path_rules_of_one_path_share_one_time_budget__ING_181__SEC_065[production-budget]
FAILED tests/ingest/test_metadata.py::test_each_regex_rule_is_given_what_is_left_of_the_path_budget__ING_181__SEC_065
FAILED tests/ingest/test_metadata.py::test_the_budget_is_per_path_and_a_timed_out_rule_is_no_match__ING_181__SEC_065
FAILED tests/ingest/test_metadata.py::test_scope_rule_errors_outside_the_listed_ones_propagate__ING_181
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_compile_with_the_matching_engine__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065
7 failed, 2 passed, 66 deselected in 15.76s
```

The metadata five failed with `AttributeError` (`PATH_RULE_BUDGET_S`, `_search`): a new API,
so I showed the behaviour red separately on the same committed code with a script. Three rules
(the honest one, E1, E2) over the long path took **8.16 s** against the test's 2.5 s bound,
with no `warnings` attribute and empty failures. The engine test failed on behaviour
(`DID NOT RAISE RagError` for `a*{e<=1}`). The size test failed on `keys_ingest.regex`, and
the script showed the old validator accepting `a{16385}`, `a{1000000}`, `(?:docs){e<=1}`,
`[[:alpha:]]+` and `a*{e<=1}`.

## Guards and branches, with their tests and mutants

| Guard (named race or failure) | Test | Mutant it fails on |
|---|---|---|
| Search stopped at what is left (U15-E1, E2) | budget `[0.5]` | B1 |
| One deadline per path, not per rule (U15-E5) | budget `[0.5]`, remaining, per-path | B2 |
| Timed-out search is no match | budget `[0.5]`, per-path | B3 |
| Warning written | all three | B4 |
| Fresh budget per path, not per run | remaining, per-path | B5 |
| Not run at 0 left (a negative timeout is none) | remaining, per-path | B6 |
| Compile that spends the rest counts as timed out | remaining | B7 |
| `scope_rule_timeout` count | all three | B8 |
| Only listed errors counted | propagate | B9 |
| Validation compiles with `regex` | engine | V1 |
| Size cap before `regex` compiles (memory) | size | V2 |
| Engine-divergent text refused | engine | V3 |
| `[` inside a class | engine | V4 |
| `{` inside a class (a comment cannot hide a brace) | engine | V5 |
| `\N{name}` read as one unit | engine | V6 |
| Size: capturing group +1, body at least once, varying +1 | size | V7, V8, V9 |
| U15-E3 weights | work-limit refusal test | P1 to P4 |

## Planted faults

Each was one change in a scratch worktree at the brief's path, holding my `src` files and
tests, made one at a time and restored. Command per fault:
`<venv python> -m pytest -n 0 -p no:cacheprovider -q --tb=no -W ignore::FutureWarning -m "not slow" <test file> -k <filter>`,
with `PYTHONPATH=<worktree>/src`, run by a script that asserts the old text occurs once.

| Fault | Change | Result |
|---|---|---|
| B1 | `_search`: `compiled.search(rel_path)` (timeout removed) | budget `[0.5]` failed (1 failed, 2 passed) |
| B2 | deadline reset before every rule | 3 failed (50.1 s) |
| B3 | `except TimeoutError:` returns `key, template` | budget `[0.5]`, per-path failed |
| B4 | `warnings.append(...)` deleted | 3 failed |
| B5 | one deadline kept for the run (module global) | remaining, per-path failed |
| B6 | not-run guard `<= 0` to `< 0` | remaining, per-path failed |
| B7 | post-compile guard `if left <= 0` to `if False` | remaining failed |
| B8 | `scope_rule_timeout` count deleted | 3 failed |
| B9 | `except (regex.error, IndexError)` to `except Exception` | propagate failed |
| V1 | `regex.compile(...)` deleted from validation | engine failed |
| V2 | size cap check deleted | size failed (the stub refuses to compile, so no memory is spent) |
| V3 | `_refused_feature` returns None instead of `_engine_feature(...)` | engine failed |
| V4 | `[` inside a class not refused | engine failed |
| V5 | `{` inside a class not refused | engine failed |
| V6 | `\N{` branch disabled | engine failed |
| V7 | capturing group not counted | size failed |
| V8 | `max(..., 1)` removed | size failed |
| V9 | varying `+1` removed | size failed |
| P1 | `return av[0] is None and _one_character(av[3])` to `return _one_character(av[3])` | work-limit test failed; the committed test passed (1 passed) |
| P2 | `if _one_character(av[2]):` to `if True:` | failed; committed test passed |
| P3 | line in `_tail_work`: `flags = (flags \| av[1]) & ~av[2]` to `flags = flags` | failed; committed test passed |
| P4 | `_visit(..., (flags \| av[1]) & ~av[2], found)` to `_visit(..., flags, found)` | failed; committed test passed |

Changed tests: `test_scope_rule_errors_outside_the_listed_ones_propagate__ING_181` now patches
`metadata._search` instead of `metadata.re`, with the same clause (an unlisted error
propagates, then it is restored) and fault B9. `_OVER_THE_WORK_LIMIT` and `_TIMED_ACCEPTED`
only gained forms.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest --suite config --suite pipeline` (3.13) | exit 0, 1957 passed, 43.3 s |
| `uv run pytest -m slow -n 0 tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` (3.13) | exit 0, 3 passed, 17.8 s |
| `uv run --isolated --python 3.12 pytest tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` | exit 0, 75 passed (Python 3.12.16) |
| `uv run --isolated --python 3.12 pytest --suite config --suite pipeline` | exit 0, 1957 passed |
| `uv run pytest --serial --suite config --suite pipeline` | exit 0, 5 passed |
| `uv run pytest --suite docs` | exit 0, 696 passed |
| `uv run pytest -n 0 tests/test_project.py tests/ingest/test_codes.py tests/docs/test_publishable.py` | exit 0, 175 passed |
| Budget tests three times, then three times beside one busy loop per core | all passed; `[0.5]` 0.51 to 0.53 s, production 1.12 s |
| `uv run ruff check` and `uv run ruff format --check` on the four code files | exit 0, exit 0 |
| `register_check.py`, `lock_checks.py`, `licence_scan.py` | 0 problems, 0 problems, 0 failures |

Other batches were in flight, so I ran my own suites and not the whole tree.

## Deviations and assumptions

1. **The size cap (new limit).** The brief: "Validation must compile with the same engine used
   for matching". Compiling with `regex` as written would let a class B value use up the
   memory of whichever process compiles it (sizes above). The cap counts what `regex` writes
   out, read from `re`'s parse: a repeat's minimum, plus one when its count can vary, at least
   once, times its body; a capturing group one more; other nodes 1. 16,384 `[CAL]` keeps every
   accepted form of the timing tests. At the cap one compile is a few milliseconds and about
   2 to 7 MB, so the 32 compiled regexes `_COMPILED_KEPT` keeps stay within about 200 MB in the
   worst case. It is checked after `re` compiles and before `regex` does. It only makes the
   check stricter, but it is a limit nobody chose: the cap and the LRU size need confirming.
2. **The divergent-text rule reads comments as regex text.** A brace or bracket in a
   `(?#...)` or `(?x)` comment is refused (`(?#{e<=1})a`). That way a comment cannot hide a
   brace from the scan; the docstring states it and a test pins it. A literal brace is written
   `\{`, and a `[` inside a class `\[`.
3. **The warning's form** (`scope_rule_timeout=timed_out:<i,j>;not_run:<n>`, indexes from 0) is
   mine, after the parsers' `name=value` warnings. The brief: "naming the rule (by its
   index/key, never echoing the path text unmasked)". I used the index only, since a key is
   user text that could hold `,` or `;`.
4. **What uses the budget.** Only regex searches and their compiles; a glob is not timed. The
   brief: "all of one path's regex rules together share one time budget".
5. **`extract_metadata` is no longer strictly pure.** It is pure unless a rule runs out of time,
   since the result then depends on the machine's speed. The module docstring says so.
   ING-181's "a pure function of its inputs" needs that clause (draft below).
6. **Engine differences left.** `\B` on the empty string (a path is never empty). Case folding
   under `(?i)` (both engines use simple folding in V0) was not checked exhaustively. The `re`
   compile at validation still prints a `FutureWarning` for the refused nested-set forms. It is
   harmless but appears in the server's log; suppressing it needs `warnings.catch_warnings`,
   which is not thread-safe.
7. **`ValueError` from `regex.compile`** (flag conflicts such as `(?V1)` under VERSION0) is not
   caught. `re` refuses every such form first, so it cannot be reached after validation; caught,
   it would have no test.
8. **Files beyond the brief's list:** `plugin/runtime/uv.lock` (lock check), `NOTICE` and
   `supply-chain/register.toml` (they said `regex` came only through `dateparser`).
   `docs/changes.md` CH-130 was added as the dispatch directs (the standing brief says to
   propose instead). The number is the next free one at writing; a batch in flight could take
   the same number.
9. **The static timing tests still time `re`**, as calibration evidence of the first line. I did
   not re-calibrate the limits for `regex`.
10. The production budget run took 1.12 s for the whole call (budget 1.0 s). The extra is
    other work in the call plus the timeout's last check. The test's margin is 2 s.

## Draft spec 03 wording (I did not edit `docs/specs/`)

**Path rules table, `regex` row:** "Searched for anywhere in the relative path with the
`regex` library under VERSION0, the engine the registry compiles it with at write (a search,
not a match from the start), case-sensitive unless the pattern sets a flag."

**`value` row:** "... In a rule with a `regex` it is a replacement template: captures are
`\g<name>` or `\1`, `\\` gives one backslash, and other escapes are those of Python's `re`
(`\n` is a line break), as the `regex` library reads them."

**The regex limit**, new items before limit 1 and inside the allow-list limit:

> 0a. It compiles with `re`, and its counts expand to at most 16,384 `[CAL]`: each count times
> the counts of the repeats around it, added up over the regex, a count that can vary counting
> one more, a repeat counting its body at least once, and a capturing group one more. The
> `regex` library writes counts out when it compiles them.
> 0b. It compiles with the `regex` library under VERSION0.
>
> (allow-list) ... and no text the two engines read differently: a brace that is not a count
> `{n}`, `{n,}`, `{,m}` or `{n,m}` (in `regex` a fuzzy constraint such as `{e<=1}`), or a `[`
> or `{` inside a character class (a POSIX class or nested set in `regex`). A comment is read
> as regex text. Write a literal brace `\{` and a bracket inside a class `\[`.

**Replace** "With one varying repeat and at most 4 ways, matching a path costs time at most
linear ... (CH-118)" **with:**

> **The time budget.** All the regex rules of one path share one time budget of 1 s `[CAL]`.
> Each rule is compiled and searched with what is left of it; a rule that runs out of time
> gives no hint, and the regex rules after the budget is spent are not run. A glob, and a rule
> whose glob does not match, use none of it. The document then carries the warning
> `scope_rule_timeout=timed_out:<indexes, from 0, or none>;not_run:<count>`, which names rules
> by their place in the list and never the path, and the metadata step counts those rules as
> `scope_rule_timeout`. The limits above are a first line; the budget is the bound.

**Refusal table:** add rows for 0a (`list of tables whose regex's counts expand to at most
16384 characters: each count times the counts of the repeats around it, added up over the
regex, a capturing group counting one more; use a glob rule instead`). 0b reuses "regex
compiles". The two features use the allow-list's text with `brace that is not a count {n},
{n,}, {,m} or {n,m} (write a literal brace as \{)` and `[ inside a character class (write it
as \[)`.

**Skipped at extraction:** "an escape the template does not accept, such as `C:\docs`".

**ING-294:** add `scope_rule_timeout` to the metadata step's failure counts.

**ING-181**, last sentence: "Extraction is a pure function of its inputs with no model call
(CFL-019), except that a path rule that runs out of the time budget gives no hint."

## Proposed CH rows

CH-130 is in `docs/changes.md`: plan dependency table and `Metadata` interface line, NOTICE,
register; `regex` direct; `Metadata.failures` and `warnings` listed. For the spec pass, one row
for spec 03 with the wording above: path rules matched with `regex` VERSION0 under a 1 s budget
per path, the size cap, the two engine features, the warning, the count, ING-294 and ING-181.
Its "Why" is the owner's decision of 2026-12-19 (U15-E1, E2, E5) and FB-U15f deviation 1 for
the cap.

## For the coordinator

- Task 27 stores `Metadata.warnings` with the parser's warnings on the version and sums
  `failures["scope_rule_timeout"]` in the run report like the other kinds. The kickoff's
  Task 27 row may need that line.
- The size cap's value and the 32-entry LRU need confirming (deviation 1).

## Not completed

Nothing in the brief is left open. Spec 03 is not edited (draft above), as the brief asks.
