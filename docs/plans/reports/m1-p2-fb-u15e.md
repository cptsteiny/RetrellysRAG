# M1 P2 fix batch FB-U15e: the path-rule regex work limit

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; source: FB-U15d's report
(`docs/plans/reports/m1-p2-fb-u15d.md`, "Open: the invariant (item 1)") and the owner's choice
of option A (2026-12-18). Code: `src/retrellysrag/config/keys_ingest.py`
(`ingest.scope.path_rules`, SEC-065, ING-181) and `tests/config/test_keys_ingest.py`.

**Result.** The invariant holds under option A: the slowest path-rule regex I could build that
passes all four limits took 0.35 s on a 4,096-character adversarial path (bound 1 s). Every slow
form of FB-U15d's table is refused. It holds only with two calibrations the owner did not state,
both within option A's `[CAL]` values and its brief, and listed as deviations 1 and 2 below:

1. **The 64-character threshold became 3.** With the work limit applied only past 64
   characters, a bounded repeat before a wide tail stays slow: `.{0,64}` before 4 ways of
   1,000 case-folded class characters took **3.3 s**, `.{0,16}` before 4 ways of 2,048 took
   1.2 s. At 3 the slowest such form took 0.30 s.
2. **The work counts more than characters.** As the owner asked, a character class counts more
   (4). The measurements also showed that `re` spends time per step, not only per character, so
   a counted repeat `{n}` counts one step more and each pass of a counted group `(?:ab){n}` 4
   more (`.*(?:a{2}){16}!`: 1.2 s at 33 characters). `\b`, `\B` and a cased letter under
   `(?i)` count like a class.

No fifth limit was added. Nothing was committed.

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| Owner's option A: a work limit, when a varying repeat can run past 64 `[CAL]` characters, of 16 `[CAL]` work after it, work = alternation ways times the widest fixed match after the repeat | `_work_after_repeat` and `_SCOPE_WORK_EXPECTED` in `config/keys_ingest.py`, checked fifth (after compiles, SEC-065, one varying repeat, 4 ways, allow-list). Work is computed as described under "The rule as built"; it is never more than the owner's ways times the widest match (with the weights) and is less where branches differ in width. Threshold 3, not 64 (deviation 1) | `test_scope_path_rules_refuse_work_over_the_limit_after_a_long_repeat__ING_181__SEC_065`, `test_plain_path_rule_regexes_search_a_long_path_within_the_bound__ING_181__SEC_065`, `test_scope_path_rules_over_a_limit_ignored_at_load__ING_181__CFG_110[over-the-work-limit]` |
| A class repeat inside a branch not cheaper than it costs (`.*(?:\w{8}\|\w{7}\|\w{6}\|\w{5})!` 0.47 s, `.*(?:\w{4}\|\w{3})(?:\w{4}\|\w{3})!` 0.53 s) | A class counts 4 `[CAL]` (`_CLASS_WEIGHT`), chosen by measurement: at 2 the slowest accepted class tail took 0.39 s, at 4 the slowest accepted form is a branch form that no class weight changes (0.32 to 0.35 s). Both measured forms are refused (work 108 and 88), and `.*(?:\w{4}\|\w{3}\|\w{2}\|\w)!` (0.32 s, work 14 if a class counted 1) too | refusal test (`.*\w{4}!` refused where `.*a{14}!` passes); fault F2 |
| Keep the order of checks so the earlier refusal messages are unchanged | The work check is last; a regex over the work limit and an earlier one gets the earlier text | refusal test (four forms, one per earlier limit); fault F15 |
| A refusal text in the same style, pointing to a glob rule | `_SCOPE_WORK_EXPECTED`, below | refusal test asserts `at most 16 work` and `glob rule`, and that the regex is not echoed (CFG-123) |
| Invariant: a regex that passes all checks costs at most the per-path bound (1 s) on a 4,096-character adversarial path | Holds: slowest built 0.35 s (tables below) | timing test |
| Turn the known-limit test into refusal tests, each slow form of the report refused | `test_known_limit_wide_match_after_a_varying_repeat_passes__ING_181__SEC_065` is deleted; its list `_WIDE_AFTER_A_VARYING_REPEAT` is now the first nine entries of `_OVER_THE_WORK_LIMIT` (41 forms), asserted refused. Every form of FB-U15d's table that was accepted and took 0.3 s or more is in the list | refusal test |
| Extend the timing test with the worst forms that still pass | `_TIMED_ACCEPTED` has 28 forms (was 12): the worst found by a targeted search and two random searches, covering class repeats, nested groups, lazy repeats, captured repeats, large fixed counts before and after, alternations of fixed repeats, and short bounded repeats before wide tails. The refused forms of `_OVER_THE_WORK_LIMIT` are timed too whenever the check lets them through, from 16 characters | timing test |
| Keep common rules accepted (`objects/[0-9a-f]{64}/`, `^docs/.*\.md$`, `(?:drafts\|notes)/[^/]+\.txt$`) | Accepted, with ten more in `_WITHIN_THE_WORK_LIMIT` (13 forms) | refusal test |

### The deleted test, clause by clause

`test_known_limit_wide_match_after_a_varying_repeat_passes__ING_181__SEC_065` asserted one
clause: the nine forms of `_WIDE_AFTER_A_VARYING_REPEAT` are accepted. The owner's choice
inverts it; the new refusal test asserts each of the nine refused. The old test's body (its
list taken from `git show HEAD:tests/config/test_keys_ingest.py`, validated as it did) fails
against this batch's code with `CFG_VALUE_INVALID`, as its docstring foresaw ("A limit that
refuses them makes this test fail").

## The rule as built

For each repeat whose count can vary and that can match more than `_WORK_SPAN` = 3 `[CAL]`
characters (its count times its body's widest match; unbounded counts are unbounded), the work
is:

- **the tail:** what follows the repeat at its own depth and at every enclosing depth (a repeat
  inside a group, nested groups or a branch is followed by what follows the group);
- **work of one try of the tail**, computed right to left: a literal, `.` or `[^x]` adds 1; a
  character class, `\b`, `\B`, or a cased letter under `(?i)` (global or scoped) adds 4
  (`_CLASS_WEIGHT`); other anchors add 1; an alternation adds up each branch followed by the
  rest; a counted repeat `{n}` of one character adds n times that character plus 1; a counted
  group `(?:...){n}` adds n times (its body plus 4);
- **times the ways before the repeat:** the product of the branch counts of the alternation
  groups that come before it (at any depth before it, not those enclosing it).

The regex is refused when that work is over `_WORK_LIMIT` = 16 `[CAL]`. Since SEC-065 already
forbids an alternation or a varying repeat under a repeat with a count above 1, every tail has a
fixed width and the walk is linear in the parse.

Refusal text, `CFG_VALUE_INVALID`, `detail.expected`:

`list of tables whose regex has at most 16 work after a repeat that can run past 3 characters: the characters each way of its alternation groups tests after that repeat, added up, a character class, \b, \B or a letter under (?i) counting 4, a counted repeat {n} one more and each pass of a counted group 4 more; use a glob rule instead, or drop a leading .* (a search tries every start)`

Examples: `.*(?:aa|a)(?:aa|a)!` is 10 (the parser reads `(?:aa|a)` as `a(?:a|)`);
`.*(?:a{2}|a)(?:a{2}|a)!` 16; `^(docs|notes|guides|api)/[^/]+\.md$` 4 ways times 4 = 16;
`.*\w{3}!` 14; `.*\w{30}!` 122; `(?:aa|a)(?:aa|a).*\w{3}!` 4 times 14 = 56.

### Draft spec 03 wording (for the spec pass; I did not edit `docs/specs/`)

After limit 4 (the allow-list) in ING-181's path-rule limits:

> 5. **Work after a long repeat.** When the regex's varying repeat can match more than 3
> characters `[CAL]` (its count times its body's widest match), what follows it has at most 16
> work `[CAL]`. Work is the characters one try of what follows tests, every way: each
> alternation adds up its branches, each followed by what comes after it; a literal, `.` or
> `[^x]` counts 1; a character class, `\b`, `\B` or a cased letter under `(?i)` counts 4
> `[CAL]`; a counted repeat `{n}` of one character counts n times it plus 1, and a counted
> group `(...){n}` n times its body plus 4 each pass. The ways of the alternation groups before
> the repeat multiply it. What follows a repeat inside a group includes what follows the
> group. So `^docs/.*\.md$` (4) and `^(docs|notes|guides|api)/[^/]+\.md$` (4 ways times 4) are
> accepted, and `.*\w{30}!` (122) and `.*(?:\w{8}|\w{7}|\w{6}|\w{5})!` (108) are refused.

Replace the cost sentence after the list with:

> A search tries what follows the varying repeat at every start and every place the repeat can
> stop, so its time is quadratic in the path times that work, or linear times the repeat's span
> when the span is at most 3. Under the five limits the slowest regex found searched a
> 4,096-character path in 0.35 s, against a bound of 1 s (CH-NNN). Most rules need no regex: use
> a `glob` rule, one `[^/]+` to capture a path segment, or separate rules; a leading `.*` is
> never needed, since a search tries every start.

Refusal table row: `ingest.scope.path_rules` | limit 5 | the text above.

## Files changed

- `src/retrellysrag/config/keys_ingest.py`: `_WORK_LIMIT`, `_CLASS_WEIGHT`, `_WORK_SPAN` with
  their `[CAL]` comments and measurements; `_SCOPE_WORK_EXPECTED`; `_work_after_repeat`,
  `_visit`, `_tail_work`, `_one_character`, `_sequence_work`, `_is_varying`, `_holds_varying`,
  `_branch_ways`, `_span`, `_subpatterns`; the fifth check in `_scope_rules_problem` and its
  docstring (the known limit replaced by the invariant and its evidence); the
  `_ALTERNATION_LIMIT` comment.
- `tests/config/test_keys_ingest.py`: `_TIMED_ACCEPTED` (12 to 28 forms; `.*.{100}!`,
  `.*\w{30}!`, `(?i).*(?:A|AA|AAA|AAAA)!`, `\b.*\b(?:aa|a)(?:aa|a)\b!` and
  `.*\B(?:a\B|aa\B)\B(?:a|aa)!` moved to the refused list); the timing test (also times
  `_OVER_THE_WORK_LIMIT` forms let through; slow-marker comment "about 10 s"); new
  `_OVER_THE_WORK_LIMIT` (41), `_WITHIN_THE_WORK_LIMIT` (13), `_WORK_SAYS` and
  `test_scope_path_rules_refuse_work_over_the_limit_after_a_long_repeat__ING_181__SEC_065`; a
  third probe `over-the-work-limit` in
  `test_scope_path_rules_over_a_limit_ignored_at_load__ING_181__CFG_110` and its docstring;
  `_WIDE_AFTER_A_VARYING_REPEAT` and the known-limit test deleted.
- This report.

## Requirement IDs covered by passing tests

SEC-065 and ING-181 (the work limit, its order, its refusal text, CFG-123's no-echo), CFG-110
(a stored rule over the work limit ignored at load, user file and corpus layer).

## Red run (step 1)

The new and changed tests were run on the code at HEAD (`keys_ingest.py` unchanged from HEAD,
checked with `git diff --quiet HEAD`), before any change to `src/`:

```
timeout 600 uv run pytest -n 0 -p no:cacheprovider -q --tb=line tests/config/test_keys_ingest.py -k "work or within_the_bound or ignored_at_load"
FAILED ...test_scope_path_rules_over_a_limit_ignored_at_load__ING_181__CFG_110[over-the-work-limit]
    AssertionError: assert set() == {('ingest.sco...valid_value')}   (the rule loaded)
FAILED ...test_plain_path_rule_regexes_search_a_long_path_within_the_bound__ING_181__SEC_065
    AssertionError: ('.*(?:\\w{62}|\\w{61}|\\w{60}|\\w{59})!', 3152, 1.2826154999929713)
FAILED ...test_scope_path_rules_refuse_work_over_the_limit_after_a_long_repeat__ING_181__SEC_065
    Failed: DID NOT RAISE RagError
3 failed, 3 passed, 34 deselected in 12.96s
```

All three are behaviour failures: a rule accepted and loaded, and a search over 1 s at 3,152
characters. The forms added to the test lists after this run (the repeat-step forms, the
captured-repeat timed forms) are shown by faults F12 to F14.

## Guards and branches

| Guard | Test | Mutant it fails on |
|---|---|---|
| The work check (`if work > _WORK_LIMIT`) | refusal, timing and load tests | F1 |
| A class counts 4 | refusal test | F2 |
| The span threshold 3 | refusal and timing tests (`.{0,64}` form 3.3 s grows past 1 s) | F3 |
| The span counts the body's width | refusal test (`(?:ab){0,2}\w{30}!`) | F4 |
| Ways before the repeat multiply | refusal test (`(?:aa\|a)(?:aa\|a).*\w{3}!`) | F5 |
| The tail continues past an enclosing group | refusal test (`(.*)\w{30}!`, `(?:x(?:y.*))\w{30}!`) | F6 |
| A repeat inside a branch is found | refusal test (`(?:x\|.*)(?:\w{8}\|\w{7})!`) | F7 |
| A cased letter under `(?i)` counts 4 | refusal test (`(?i).*(?:A\|AA\|AAA\|AAAA)!`) | F8 |
| `\b`, `\B` count 4 | refusal test | F9 |
| A lazy repeat is a varying repeat | refusal test (`.*?\w{30}!`) | F10 |
| An alternation adds up its ways (not the widest) | refusal test (`.*(?:a{8}\|a{7}\|a{6}\|a{5})!`) | F11 |
| A counted repeat counts n times its body | refusal, timing and load tests | F12 |
| A pass of a counted group counts 4 | refusal test (`.*(?:a{2}){16}!` and three others) | F13 |
| A counted repeat counts one step more | refusal test (`.*a{2}a{2}a{2}a{2}a{2}a{2}a{2}!`, `.*a{15}!`) | F14 |
| The work check runs last | refusal test and the existing alternation-cap test | F15 |

## Planted faults

Each in a scratch worktree at HEAD (`git worktree add --detach`, removed after) with this
batch's `keys_ingest.py` and test file copied in, one change to `src/` at a time, restored after
its run, by a script. Command per fault:
`timeout 600 uv run pytest -n 0 -p no:cacheprovider -q --tb=no tests/config/test_keys_ingest.py`.

| Fault | Change | Result |
|---|---|---|
| F1 | `if work > _WORK_LIMIT:` to `if False:` | 3 failed (load `[over-the-work-limit]`, timing, refusal), 37 passed |
| F2 | `_CLASS_WEIGHT = 4` to `1` | 1 failed (refusal), 39 passed |
| F3 | `_WORK_SPAN = 3` to `64` (the owner's starting value) | 2 failed (timing, refusal), 38 passed |
| F4 | `_span` returns `high` (count only) | 1 failed (refusal), 39 passed |
| F5 | `ways *= _branch_ways(op, av)` to `pass` | 1 failed (refusal), 39 passed |
| F6 | `_visit(list(av[3]), ways, tails[i], ...)` to `..., ways, 0, ...` | 1 failed (refusal), 39 passed |
| F7 | branch recursion `_visit(list(branch), ...)` to `pass` | 1 failed (refusal), 39 passed |
| F8 | `cased = ...` to `cased = False` | 1 failed (refusal), 39 passed |
| F9 | the `AT_BOUNDARY`/`AT_NON_BOUNDARY` branch to `if False:` | 1 failed (refusal), 39 passed |
| F10 | `_is_varying` counts `MAX_REPEAT` only | 1 failed (refusal), 39 passed |
| F11 | branch `sum(...)` to `max(...)` | 1 failed (refusal), 39 passed |
| F12 | one-character repeat `av[1] * body + 1` to `body + 1` | 3 failed (load, timing, refusal), 37 passed |
| F13 | group repeat `av[1] * (body + _CLASS_WEIGHT)` to `av[1] * body` | 1 failed (refusal), 39 passed |
| F14 | one-character repeat `av[1] * body + 1` to `av[1] * body` | first run: 40 passed (the fault survived); `.*a{2}a{2}a{2}a{2}a{2}a{2}a{2}!` (0.26 s) and `.*a{15}!` added to the refused list; rerun: 1 failed (refusal), 39 passed |
| F15 | the work check moved before SEC-065's check | 2 failed (refusal, `test_scope_path_rules_refuse_alternation_product_over_the_cap__ING_181__SEC_065`), 38 passed |

## Regex forms tried, with times

Development machine (macOS, Python 3.13). Each time is the longest single search over the four
adversarial 4,096-character paths of the timing tests (`docs/` + a run of `a`, `a/` repeated,
`docs/` + `1.` repeated + `x`, `ab` repeated). "Work" is this batch's work; "Now" says whether
the check accepts the form. FB-U15d's table (its report) is not repeated; every form there
that took 0.3 s or more is refused now.

### Costs per element (calibration)

| Form | Time | Reading |
|---|---|---|
| `.*!` | 0.004 s | the base: `re` scans for the literal |
| `.*a!`, `.*aa!` | 0.021, 0.023 s | one literal step |
| `.*a{4}!`, `a{8}`, `a{16}`, `a{32}` | 0.039, 0.047, 0.056, 0.070 s | a literal in a counted repeat: about 0.0016 s a character |
| `.*\w!`, `\w{2}`, `\w{4}`, `\w{8}`, `\w{16}` | 0.035, 0.051, 0.069, 0.119, 0.256 s | `\w`: about 0.0125 s a character, 8 times a literal |
| `.*[a-z]{4}!`, `[a-z]{16}` | 0.076, 0.156 s | |
| `.*.{4}!`, `.{16}` | 0.049, 0.061 s | |
| `.*[^/]{8}!`, `[a-z0-9_.-]{8}` | 0.041, 0.069 s | |
| `.*[\d\s\W\D\S]{8}!`, `.*[^\d\s]{8}!` | 0.246, 0.227 s | category classes: about 2.5 times `\w` |
| `(?i).*[a-z]{8}!` | 0.305 s | a case-folded class: the costliest, about 0.035 s a character |
| `.*[\d...(1000 times)\w]{1}!`, `.*[\d\d...(100)\w]{4}!` | 0.050, 0.096 s | repeated items are merged: a class's cost does not grow with its length |
| classes of 1 to 1,000 disjoint ranges `{4}` | 0.060 to 0.092 s; under `(?i)` 0.173 to 0.180 s | ranges are a bitmap: no growth |
| `(?i).*a{16}!` | 0.154 s | a cased letter under `(?i)`: near a class |
| `.*\B\B\B\B\B\B\B\B!` | 0.123 s | `\B`: like a `\w` character |
| `.*(?:a\|aa)!`, `.*(?:a\|aa\|aaa\|aaaa)!` | 0.061, 0.130 s | branch steps |
| `.*(?:a{2})(?:a{2})(?:a{2})(?:a{2})(?:a{2})!` | 0.200 s | each counted repeat is a step (about 0.035 s) |
| `.*(?:a{2}){2}!`, `{4}`, `{8}`, `{16}` | 0.186, 0.311, 0.623, 1.196 s | a counted group runs a pass at a time: about 0.07 s a pass |
| `.*(?:aa){8}!`, `.*(?:\w{2}){4}!`, `.*(?:.{2}){5}!` | 0.270, 0.347, 0.370 s | |
| `.*(?:ab){1}!`, `{2}` | 0.079, 0.088 s | |
| `.*(?:.){5}!`, `.*(?:a){16}!` | 0.043, 0.064 s | a one-character group is a plain counted repeat |
| `.*(a)(a)(a)(a)(a)(a)(a)(a)!`, `.*((((((((a))))))))!`, `.*(a{7})(a{7})!` | 0.126, 0.111, 0.138 s | captures are cheap |
| `.*(?:(a)\|(aa))(?:(a)\|(aa))!`, `.*(a)\B(a)\B(a)!` | 0.272, 0.083 s | |
| `(?i:[a-z])*!`, `(?i:[^\d\s])*!`, `(?i:\w)*!`, `[^\d\s]*!`, `\w*!`, `[^/]*!` | 0.041, 0.028, 0.010, 0.026, 0.010, 0.004 s | the repeat itself |
| `(?:ab)*!`, `(?:a{2})*!`, `(?:a{2})*?!`, `(?:.{3})*x` | 0.013, 0.043, 0.049, 0.028 s | |

### The span threshold (bounded repeat before a wide tail)

`I` is `(?i:[a-z])`, `N` is `[^\d\s]`. With no varying repeat the work limit does not apply;
these show why a threshold of 64 does not hold the invariant.

| Repeat before | `(?:I{1000}\|I{999}\|I{998}\|I{997})!` | `I{2048}...` 4 ways | `N{1000}...` | `N{2048}...` |
|---|---|---|---|---|
| none | 0.054 s | 0.074 s | 0.040 s | 0.053 s |
| `a?` | 0.113 | 0.147 | 0.081 | 0.107 |
| `.{0,2}` | 0.172 | 0.227 | 0.128 | 0.174 |
| `.{0,4}` | 0.276 | 0.373 | 0.208 | 0.288 |
| `.{0,8}` | 0.497 | 0.677 | 0.374 | 0.517 |
| `.{0,16}` | 0.908 | **1.215** | 0.726 | 0.988 |
| `.{0,64}` | **3.276** | | | |

Also `.{0,64}(?:\w{2000}|...)!` 0.965 s, `\w{0,64}(...)` 0.941 s, `.{0,64}(?:\w{1000}|...)!`
0.712 s, `a?(?:\w{2000}|...)!` 0.030 s, `(?:(?i:[a-z]){2000}|...)!` 0.070 s.

At span 4: `.{0,4}(?:(?i:[^\d\s]){2048}|...)!` 0.250 s, `.{0,4}?(I{2048} 4 ways)!` 0.365,
`(?:a{2}|a)(?:a{2}|a).{0,4}I{2048}!` 0.366, `(?:a{2}|a).{0,4}(?:I{2048}|I{2047})!` 0.379,
`.{0,4}(?:(?:I{64}){32}|(?:I{64}){31}|(?:I{63}){32}|I{2000})!` **0.398**,
`(?:ab){0,2}(I{2048} 4 ways)!` 0.145, `\w{0,4}(...)` 0.367,
`.{0,4}(?:I{3000}|I{2047}|I{1024}|I{512})!` 0.284, `(?i).{0,4}(?:A{2048}|...)!` 0.083.

At span 3 (chosen): `.{0,3}(?:(?:I{64}){32}|...|I{2000})!` 0.296 s, `.{0,3}?(I{2048} 4
ways)!` 0.285, `(?:a{2}|a).{0,3}(?:I{2048}|I{2047})!` 0.295, `\w{0,3}(...)` 0.298,
`(?:a{2}|a)(?:a{2}|a).{0,3}I{2048}!` 0.290, `(?:abc)?(I{2048} 4 ways)!` 0.075.

### The class weight

A targeted search built 6,774 forms (heads `.*`, `.*?`, `[^/]*`, `\w*`, `.{0,4096}`,
`(?i:[a-z])*`, later `(?i:[^\d\s])*`; tails of one run, four ways of decreasing runs, two
two-way groups, a run or `b`, `\B` forms, `$` endings, prefix ways, `(?i)` letters, runs of
`\B` and `$`; runs of `a`, `.`, `\w`, `[a-z]`, `(?i:[a-z])`, `[^/]`, `[^\d\s]` from 1 to 39)
and timed those with work 1 to 16 under a model without the repeat steps:

| Class weight | Accepted | Slowest accepted |
|---|---|---|
| 4 | 1,010 | 0.324 s `(?i:[a-z])*(?:a{2}\|a)(?:a{2}\|a)!`; 0.306 `(?i:[a-z])*(?:.{2}\|.)(?:.{2}\|.)!`; 0.304 `(?i:[a-z])*(?:[^/]{2}\|[^/])(?:[^/]{2}\|[^/])!`; 0.290 `.*?(?:[^/]{2}\|[^/])(?:[^/]{2}\|[^/])!`; 0.282 `.*(?:a{2}\|a)(?:a{2}\|a)!`; 0.270 `(?i:[a-z])*(?:a{4}\|a{3}\|a{2}\|a)!`; 0.269 `(?i:[a-z])*(?:[^\d\s]\|[^\d\s])(?:[^\d\s]\|[^\d\s])!` |
| 2 | 1,483 | 0.385 s `(?i:[a-z])*(?:(?i:[a-z]){3}\|(?i:[a-z]){2}\|(?i:[a-z]))!`; 0.380 `(?i:[a-z])*(?:(?i:[a-z]){6}\|b)!`; 0.375 `.*?(?:(?i:[a-z]){3}\|...)!`; 0.374 `(?i:[a-z])*(?:[^\d\s]{3}\|[^\d\s]{2}\|[^\d\s])!`; 0.353 `.*(?:(?i:[a-z]){3}\|...)!`; 0.319 `(?i:[a-z])*(?i:[a-z]){7}!` |

At 4 the slowest forms are branch forms whose cost no class weight changes, so 4 is the
smallest weight at which classes are not the worst case. It is also FB-U15d's measured ratio.

### The repeat steps (found by a random search)

A random search over 41,336 generated forms (16,932 accepted and timed; heads as above plus
`[^/]+`, `\w+?`, `.{0,3}`, `\w{0,3}`, `(?:ab)?`, `a?`, `.{0,2}?`, `(?:abc)?`; tails of runs,
two- and four-way groups, counted groups, prefixes, `(?i)`, groups around the head) against the
check with the class weight but no repeat steps found:

| Form | Time | Work then | Work now |
|---|---|---|---|
| `(?i:[^\d\s])*(?:.{2}){5}/{2}x` | 0.451 s | 13 | 41, refused |
| `(?i:[a-z])*(?:a{2}){5}!` | 0.431 | 11 | 36, refused |
| `(?i:[a-z])*(?:[^/]{2}){5}x` | 0.426 | 11 | refused |
| `(?i:[a-z])*(?:a{2}){5}x` | 0.422 | 11 | refused |
| `.\B.*(?:.{2}){5}x` | 0.393 | 11 | refused |
| `[^/]+(?:.{2}){5}x` | 0.377 | 11 | refused |
| `(?i:[^\d\s])*(?:.{5}){3}x` | 0.307 | 16 | refused |
| `[^/]+aa{4}(?:[^/][^/]{2}){3}!` | 0.301 | | refused |

So a pass of a counted group counts 4 and a counted repeat 1 step. Then:

### After the final rule

A second random search over 61,123 forms (24,446 accepted and timed; heads also `(.)*`,
`(?:ab)*`, `(?:.{2})*?`, `(?:a{2})*`, `([^/])+`, `(?i:\w)*`; tails also with `{1}` and captured
groups) against the final check. Slowest accepted:

| Form | Time |
|---|---|
| `(\w{0,3})(?:.{8}\|(?i:a){15}.{2}\|a{2}\|[^/]{4}(?i:[a-z]){3})(?i:[a-z]){2048}[^/]a{64}x` | 0.320 s |
| `(?:[^\d\s]{2}\|(?i:[a-z]){8}[a-z]{15})(?:[^\d\s]\B\|[^\d\s]{64}\w{3})(?i:[^\d\s])*b{2}x` | 0.238 |
| `(?i).{0,3}(?:(?i:a){2}\|[^/]{3}\B\|/{3}(?i:a){64}\|[^/]{4}\w{3})(?i:[a-z]){2048}x` | 0.221 |
| `.{0,3}(?:\w{15}\|\w{4}(?i:a){2}\|\wa{15}\|[^\d\s])(?i:[a-z])[^\d\s]{2048}x` | 0.219 |
| `(?i:[^\d\s])*(?:.{2}){2}!` | 0.217 |
| `(?i:[^\d\s])*(?:b(?i:[a-z]){2}\|[^\d\s])x` | 0.205 |
| `\w+?(?:a{2}){2}x`, `.{0,4096}(?:\B(?i:[a-z]){2}\|$)x` | 0.204 |

The targeted search rerun against the final check (7,645 forms, 1,107 accepted; heads also
`(.)*`, `(?:ab)*`, `(?:.{2})*?`, `([^/])+`):

| Form | Time | Work |
|---|---|---|
| `([^/])+(?:a{2}\|a)(?:a{2}\|a)!` | **0.345 s** | 16 |
| `(.)*(?:a{2}\|a)(?:a{2}\|a)!` | **0.345** | 16 |
| `(.)*(?:.{2}\|.)(?:.{2}\|.)!` | 0.329 | 16 |
| `([^/])+(?:.{2}\|.)(?:.{2}\|.)!` | 0.328 | 16 |
| `(?i:[a-z])*(?:.{2}\|.)(?:.{2}\|.)!` | 0.318 | 16 |
| `(?i:[a-z])*(?:a{2}\|a)(?:a{2}\|a)!` | 0.317 | 16 |
| `(?i:[^\d\s])*(?:[^/]{2}\|[^/])(?:[^/]{2}\|[^/])!` | 0.314 | 16 |
| `(.)*(?:a{2}){2}!`, `([^/])+(?:a{2}){2}!` | 0.303 | 15 |
| `.*?(?:[^/]{2}\|[^/])(?:[^/]{2}\|[^/])!` | 0.300 | 16 |
| `.*(?:a{2}\|a)(?:a{2}\|a)!` | 0.282 | 16 |

The slowest accepted regex found is 0.345 s, a little under three times below the 1 s bound.

### Other single probes

| Form | Time | Now |
|---|---|---|
| `(?i).*a{15}!` | 0.156 s | refused (letters under `(?i)` count 4) |
| `(?i).*(?:a{2}\|a)(?:a{2}\|a)!` | 0.313 | refused |
| `(?i).*(?:a{4}\|a{3}\|a{2}\|a)!`, `...A!` | 0.279, 0.301 | refused |
| `(?i:[a-z])*(?i:(?:a{2}\|a)(?:a{2}\|a))!` | 0.356 | refused |
| `(?i).*(?:abcdefghijklmn\|b)!` | 0.078 | refused |
| `(?i).*(?:A\|AA\|AAA\|AAAA)!` | 0.150 | refused (was timed-accepted) |
| `(?i)(?:[a-z])*(?:a{6}\|b)(?:a{6}\|b)!` | 0.330 | refused |
| `(?i).*(?:ſ{4}\|ſ{3}\|ſ{2}\|ſ)!` | 0.289 | refused |
| `(.)*(?:a{2}\|a)(?:a{2}\|a)!` | 0.343 | accepted, timed |
| `(?:ab)*(?:a{2}\|a)(?:a{2}\|a)!` | 0.037 | accepted |
| `(?:.{2})*?(?:a{2}\|a)(?:a{2}\|a)!` | 0.178 | accepted |
| `.*a{2}a{2}a{2}a{2}a{2}!` | 0.201 | accepted (16) |
| `.*a{2}a{2}a{2}a{2}a{2}a{2}a{2}!` | 0.262 | refused (22) |
| `.*a{15}!`, `.*a{14}!` | 0.059, 0.051 | refused (17), accepted (16) |

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/config/test_keys_ingest.py` | 40 passed in 11.55 s |
| `uv run pytest -n 0 -q --durations=5 tests/config/test_keys_ingest.py` | 40 passed; the timing test 10.93 s (marked `slow`), the existing timing test 1.76 s (`slow`), the rest under 0.5 s |
| `uv run --isolated --python 3.12 pytest -n 0 -q tests/config/test_keys_ingest.py` | 40 passed in 14.39 s |
| `uv run pytest --suite config -q` | 253 passed in 13.83 s, exit 0 |
| `uv run pytest -q` (full parallel run, Python 3.13) | 3833 passed in 85.21 s, exit 0 |
| `uv run pytest --serial -q` | 10 passed, 3836 deselected, exit 0 |
| `uv run ruff check` | All checks passed! (exit 0) |
| `uv run ruff format --check` | 377 files already formatted (exit 0) |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed in 6.64 s, exit 0 (run after this report was first written) |

The new refusal test is unmarked and fast (under 0.1 s). The timing test grows from about 3 s
to 11 s; it was and stays `slow`, and its bound is the existing `_SEARCH_BOUND_S = 1.0`, not
under 1 s, so it is not `serial`.

## Deviations and assumptions

1. **Threshold 3, not 64** (`_WORK_SPAN`). The brief: "when a varying repeat can run past 64
   `[CAL]` characters". With 64 the invariant fails at 3.3 s (span table above). The value is
   `[CAL]`, "a starting value to calibrate", and the brief allows calibrating values by
   measurement, so I calibrated it rather than stop: the rule is the same work limit with the
   same shape, and no fifth limit is added. If the owner reads 64 as the point of option A, the
   alternative is to stop here with the invariant broken for bounded repeats of 4 to 64
   characters; the coordinator should confirm. What 3 costs: a repeat of 4 or more characters
   (`[0-9]{1,8}`, `[^/]+`) before a tail over 16 is refused, e.g. `v[0-9]{1,8}/[0-9a-f]{40}`;
   `v[0-9]{1,3}/[0-9a-f]{64}/` and `x?[0-9a-f]{64}/` pass.
2. **The work definition.** The brief: "work = alternation ways times the widest fixed match
   after the repeat". As built, work adds up each way's characters (a branch tree), which is
   never more than ways times the widest and is less where branches differ in width: with the
   brief's product, `.*(?:aa|a)(?:aa|a)!` (an accepted form of the existing tests, which
   FB-U15d's option A text said passes) would be 4 times 5 = 20 and refused. Ways before the
   repeat multiply (the brief says "alternation ways", unqualified;
   `(?:a{31}|a{30}).*(?:a{30}|a{29})!` takes 0.43 s, so they must count). Ways of a branch that
   encloses the repeat do not. Weights: a class, `\b`, `\B` and a cased letter under `(?i)` 4;
   a counted repeat 1 step; a pass of a counted group 4. The brief asked for class repeats to
   count heavier; the other weights come from measurements (a fifth limit was not added: they
   are terms of the one work count).
3. **Forms refused that are cheap.** Being conservative, the limit refuses some fast forms that
   were in the accepted test lists: `.*.{100}!` (0.10 s) and `.*\w{30}!` (0.27 s), which the
   owner's formula refuses too, and `(?i).*(?:A|AA|AAA|AAAA)!` (0.15 s),
   `\b.*\b(?:aa|a)(?:aa|a)\b!` (0.05 s) and `.*\B(?:a\B|aa\B)\B(?:a|aa)!` (0.23 s), refused by
   the class weight of `(?i)` letters and anchors. They moved from `_TIMED_ACCEPTED` to
   `_OVER_THE_WORK_LIMIT`.
4. **No anchor exemption.** A regex that starts with `^` or `\A` (no multiline flag) is tried
   at one start, so its cost is linear, not quadratic, and the work limit is not needed for it:
   `^.*(?:aa|a)(?:aa|a)$` 0.000 s. The limit still applies, so for example
   `^docs/.*/\d{4}-\d{2}-\d{2}\.md$` (work 44) is refused although it is cheap; the rewrite
   `/\d{4}-\d{2}-\d{2}\.md$` passes. Exempting anchored regexes would relax option A; I did
   not add it. It is an option for the owner.
5. **Calibrated on CPython 3.13's engine on one Mac.** The 3.12 run of the test file passes,
   including the timing test. The weights reflect `re`'s current engine (`_compiler._simple`
   decides which repeats run as one loop; `_one_character` mirrors it, the same on 3.12 and
   3.13). A future engine change could move costs; the timing test would show it.
6. **The timing test's margin.** Its slowest accepted form takes 0.35 s locally against the 1 s
   bound; hosted runners have run such tests up to about twice as slow (0.7 s). The test runs
   on one worker of the parallel run (it passed in the full run).
7. **Paths with other characters.** The invariant is measured on the four paths of the timing
   tests (ASCII). One probe over `ſ` (`(?i).*(?:ſ{4}|...)!`, 0.29 s on the same paths) was
   tried; no non-ASCII adversarial path was timed.

## Proposed CH rows

I changed no plan, spec or kickoff. For the spec pass (spec 03, ING-181's path-rule limits and
refusal table): add limit 5 and its refusal row as drafted above, and replace the cost sentence;
the row would read "spec 03 ING-181: limit 5, work after a long repeat (16 `[CAL]` work after a
repeat that can run past 3 `[CAL]` characters; classes 4 `[CAL]`); refusal text; cost sentence
(owner's choice A, FB-U15e)".

## Not completed

Nothing in the brief. Open for the coordinator: deviation 1 (threshold 3 instead of 64) and the
anchor option of deviation 4.


## Follow-up: the start-anchor exemption

The owner's choice (2026-12-19): keep the threshold at 3, and exempt from the work limit a regex
anchored with `^` at its very start, outside any group or alternation, unless it enables
MULTILINE (`(?m)` or a scoped `(?m:...)`). The other four limits still apply. Built on
`f024a08`; nothing committed.

**Result.** The invariant holds with the exemption. The worst anchored forms I could build that
pass the other four limits took at most **0.18 s** over eight 4,096-character paths: the four
adversarial paths and four with newlines (`a\n` repeated, `\n` then a run of `a`, `docs/` then
`a\n` repeated then `x`, all newlines). The bound is 1 s.

### What changed

- `src/retrellysrag/config/keys_ingest.py`: `_start_anchored(pattern)`. It is true when the
  parse's first node is `AT` `AT_BEGINNING` (`^`) or `AT_BEGINNING_STRING` (`\A`). It is false
  when the global flags hold MULTILINE or any group anywhere adds it. `_scope_rules_problem`
  computes `work = 0` for such a regex. Its docstring names the exemption. The refusal text
  gains the remedy (below).
- `tests/config/test_keys_ingest.py`:
  - three new lists: `_ANCHORED_EXEMPT` (8 forms, accepted), `_TIMED_ANCHORED` (12, accepted
    and timed) and `_ANCHORED_NOT_EXEMPT` (10, refused with the work text);
  - a new test, `test_scope_path_rules_start_anchored_regex_has_no_work_limit__ING_181__SEC_065`;
  - the timing test also times `_TIMED_ANCHORED` over the eight paths, and times any
    `_ANCHORED_NOT_EXEMPT` form the check lets through, from 16 characters, over the eight
    paths. It now takes about 13 s and is marked `slow`;
  - the work test's docstring now names the exemption.

Refusal text of the work limit, now:

`list of tables whose regex has at most 16 work after a repeat that can run past 3 characters: the characters each way of its alternation groups tests after that repeat, added up, a character class, \b, \B or a letter under (?i) counting 4, a counted repeat {n} one more and each pass of a counted group 4 more; use a glob rule instead, start the regex with ^ outside any group and without (?m) (it is then tried at one start only), or drop a leading .* (a search tries every start)`

I changed the text because it should name every remedy. Without the anchor, a refused user is
not told that `^` would cure `docs/.*/\d{4}-\d{2}-\d{2}\.md$`. The test asserts the new clause.

### Assumptions (owner's text read)

1. **`\A` counts as a start anchor**, like `^`. The brief says "nor to `\A`-free forms you
   cannot prove start-anchored". `\A` matches only at the start, whatever the flags. It is still
   not exempt under a multiline flag (`(?m)\A.*\w{30}!` is refused), to keep the owner's
   condition literal. `\A[^/]*(?:(?i:[a-z]){2048}|...)!` took 0.07 s. Fault A6 shows the
   tests notice if `\A` is dropped.
2. **A plain non-capturing group is no group to the check.** `(?:^.*)\w{30}!` is exempt.
   Python's parser drops such a group, so this parses exactly as `^.*\w{30}!`, and the engine
   tries it at one start (0.000 s). The brief says "outside any group". The check sees no group
   here, and seeing one would mean reading the regex text. I took the brief's reason ("a search
   tries it at one start only"), which holds, and listed the form under `_ANCHORED_EXEMPT` with
   a comment. A capturing group `(^.*)`, a flag group `(?i:^)`, a group holding a branch
   `(?:^|x)`, a top-level branch `^a|...`, and `^` after another node (`x^`, `\b^`) are not
   exempt. Each is in `_ANCHORED_NOT_EXEMPT`.
3. **Any MULTILINE anywhere** disables the exemption, even a scoped `(?m:!)` that does not
   contain the leading `^` (`^.*\w{30}(?m:!)`, refused). That reads the owner's condition
   literally.

### Red run (on `f024a08`'s code)

`keys_ingest.py` at HEAD is unchanged from `f024a08` (`git diff --quiet f024a08 HEAD` on both
files). New tests only:

```
timeout 900 uv run pytest -n 0 -p no:cacheprovider -q --tb=line tests/config/test_keys_ingest.py -k "anchored or within_the_bound"
E   AssertionError: assert ['^.*(?:(?i:[...{997})!', ...] == []        (anchored timed forms refused)
E   retrellysrag.model.errors.RagError: CFG_VALUE_INVALID: ...           (an exempt form refused)
FAILED ...test_plain_path_rule_regexes_search_a_long_path_within_the_bound__ING_181__SEC_065
FAILED ...test_scope_path_rules_start_anchored_regex_has_no_work_limit__ING_181__SEC_065
2 failed, 39 deselected
```

Both failures show behaviour: anchored rules were refused. The first green run then failed on
`(?:^.*)\w{30}!` (DID NOT RAISE), which led to assumption 2.

### Anchored forms tried, with times

Each time is the longest search over the eight paths (development machine, Python 3.13).

| Form | Time | Now |
|---|---|---|
| `^(?i:[^\d\s])*(?:((?i:[^\d\s])){2048}\|...{2047}\|...{2046}\|...{2045})!` | **0.179 s** | accepted, timed |
| `(?i)^([^\d\s])*?(?:([^\d\s]){2048}\|...)!` | 0.170 | accepted, timed |
| `^(?i:[^\d\s])*(?:(?:((?i:[^\d\s]))\B){1365}\|((?i:[^\d\s])){2047}\|...)!` | 0.163 | accepted |
| `^(.)*?(?:((?i:[a-z])){2048}\|...)!` | 0.144 | accepted |
| `^(?s:.)*(?:((?s:.)){4000}\|((?s:.)){3000}\|((?s:.)){2000}\|((?s:.)){1000})!` | 0.105 | accepted |
| `^[^/]*(?:(.){2048}\|(.){2047}\|(.){2046}\|(.){2045})!` | 0.098 to 0.104 | accepted, timed |
| `^[^/]*?(?:(.){2048}\|...)!`, `^(?s:.)*(?:(.){2048}\|...)!` | 0.097, 0.098 | accepted, timed (the first) |
| `^(?:ab\|a)[^/]*(?:(.){2048}\|(.){2047})!` | 0.097 | accepted, timed |
| `^[^/]*(?:(?:(?i:[a-z]){64}){32}\|(?:(?i:[a-z]){64}){31}\|(?:(?i:[a-z]){63}){32}\|(?i:[a-z]){2000})!` | 0.094 to 0.096 | accepted, timed |
| `^(?s:.)*(?:(?:.{2}){1000}\|...{999}\|...{998}\|...{997})!` | 0.092 | accepted, timed |
| `^[^/]*(?:(?:a{2}){1000}\|...)!` | 0.090 | accepted, timed |
| `(?s)^(.)*(?:(?:(.)\B){1365}\|(?:(.)\b){1364}\|(?:(.)(.)){1023}\|(.){2045})!` | 0.072 | accepted |
| `^.*(?:(?i:[a-z]){2048}\|...)!`, `^[^/]*(...)!`, `^(.)*(...)!`, `^([^/])*?(...)!` | 0.067 to 0.069 | accepted, timed (the first) |
| `\A[^/]*(?:(?i:[a-z]){2048}\|...)!` | 0.067 to 0.069 | accepted, timed |
| `^[^/]*(?:(?:..){1024}\|...)!`, `^[^/]*(?:(?:(?i:a)(?i:[a-z])){1024}\|(?:.\B){1023}\|(?:\b.){1022}\|(?:..){1021})!` | 0.040, 0.041 | accepted |
| `^[^/]*(?:(?:(.)){1365}\|(?:(.)){1364})(?:(.){3}\|(.){2})!` | 0.036 | accepted |
| `^.*(?:.{1000}\|.{999}\|.{998}\|.{997})!`, `(?i)^.*(?:A{62}\|...)!` | 0.002, 0.001 | accepted |
| `^docs/.*/\d{4}-\d{2}-\d{2}\.md$`, `^[^/]+/objects/[0-9a-f]{64}/`, `^(?:docs\|notes\|guides\|api)/[^/]+/index\.html$`, `^.*\w{30}!`, `(?x) ^ .* \w{30} !`, `(?:^.*)\w{30}!`, `\A.*\w{30}!`, `^[^/]*\w{30}!`, `^[^/]*(?:[^/]{62}\|...)!`, `^(?:a{2}\|a)(?:a{2}\|a)[^/]*(?i:[a-z]){2048}!` | 0.000 | accepted |
| `(?m)^[^/]*(?:[^/]{62}\|[^/]{61}\|[^/]{60}\|[^/]{59})!` | **0.408 to 0.422** | refused (multiline: `^` after every newline) |
| `(?m)^[^/]*(?:(?i:[a-z]){2048}\|...)!` | 0.133 | refused |
| `(?m)^[^/]*\w{30}!` | 0.038 | refused |
| `^a\|.*\w{30}!` | 0.256 | refused (top-level branch) |
| `(?m)^.*\w{30}!`, `^.*\w{30}(?m:!)`, `(?m)\A.*\w{30}!`, `(^.*)\w{30}!`, `(?i:^).*\w{30}!`, `(?:^\|x).*\w{30}!`, `x^.*\w{30}!`, `\b^.*\w{30}!` | 0.000 | refused (outside the exemption as stated) |
| `[^/]*\w{30}!` (unanchored, for comparison) | 0.255 | refused |

The unanchored forms of `_OVER_THE_WORK_LIMIT` all stay refused. Several refused anchored-looking
forms are cheap: the engine anchors a capturing group's `^` too. Only the owner's narrower
condition keeps them out.

### Guards and planted faults

Each fault was planted in a scratch worktree at HEAD with this batch's two files copied in, one
change to `src/` at a time, restored after its run. Command per fault:
`timeout 600 uv run pytest -n 0 -p no:cacheprovider -q --tb=no tests/config/test_keys_ingest.py`.
The worktree was removed afterwards.

| Fault | Guard | Change | Result |
|---|---|---|---|
| A1 | global MULTILINE disables the exemption | `if parsed.state.flags & re.MULTILINE:` to `if False:` | 1 failed (anchored test), 40 passed |
| A2 | scoped `(?m:...)` disables it | the scoped-flag `if any(...)` to `if False:` | 1 failed (anchored test), 40 passed |
| A3 | `^` inside a group is not exempt | the first node looked through when it is a group | 1 failed (anchored test), 40 passed |
| A4 | `^` must be the first node | `^` or `\A` anywhere exempts | 1 failed (anchored test), 40 passed |
| A5 | the exemption itself | `work = _work_after_repeat(pattern)` | 2 failed (timing, anchored test), 39 passed |
| A6 | `\A` counts | `starts = {constants.AT_BEGINNING}` | 2 failed (timing, anchored test), 39 passed |
| A7 | the other limits still apply to an anchored regex | SEC-065's refusal skipped when anchored | 2 failed (`test_scope_path_rules_refuse_unknown_fields_and_nested_quantifiers__ING_181__SEC_065`, anchored test), 39 passed |

The timing test does not catch A1: the slowest multiline form is 0.42 s. The anchored test's
refusal list catches it.

### Commands and results

| Command | Result |
|---|---|
| `uv run pytest -n 0 -q --durations=2 tests/config/test_keys_ingest.py` | 41 passed in 15.99 s; timing test 13.04 s (`slow`) |
| `uv run --isolated --python 3.12 pytest -n 0 -q tests/config/test_keys_ingest.py` | 41 passed in 16.33 s |
| `uv run pytest --suite config -q` | 254 passed in 16.13 s, exit 0 |
| `uv run ruff check src/retrellysrag/config/keys_ingest.py tests/config/test_keys_ingest.py` | All checks passed! |
| `uv run ruff format --check` (same two files) | 2 files already formatted |
| `uv run ruff check` (whole tree) | 1 error, E501 in `tests/ingest/test_table_masking.py:433`, an untracked file of another batch in flight; not mine |
| `uv run ruff format --check` (whole tree) | 1 file would be reformatted (the same file), 377 already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed, run after this section was written |

I did not run the full parallel run or the serial pass for this follow-up. The coordinator's
brief named the config suite, and other batches have files in flight.

### Draft spec 03 wording (addition to limit 5)

> A regex whose first element is `^` or `\A`, outside any group or alternation, with no
> multiline flag (`(?m)` or `(?m:...)`) anywhere, has no work limit: a search tries it at the
> start of the path only, so its time is at most linear in the path times the work (the
> slowest such regex found took 0.18 s at 4,096 characters). The other limits still apply. So
> `^docs/.*/\d{4}-\d{2}-\d{2}\.md$` is accepted and `docs/.*/\d{4}-\d{2}-\d{2}\.md$` (work 44)
> is refused.

Proposed CH row (spec pass): "spec 03 ING-181 limit 5: start-anchored regexes exempt from the
work limit; refusal text names the anchor (owner, 2026-12-19; FB-U15e follow-up)".
