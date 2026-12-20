# M1 P2 fix batch FB-U15h: the path-rule size read from the rule's text

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; source: U15-H1 and the audit of the re-review of
FB-U15g (`docs/plans/reviews/m1-p2-u15.md`), with invariant point 1 as that audit restates it.
Requirements: ING-181, SEC-065. Nothing was committed.

**Result.** The size cap is now read from the regex's text, never from `re`'s parse, and the
`regex` compile is the last check, so a refused rule never reaches it. Every U15-H1 form is
refused by the size cap before any `regex` compile (validation peak 3.2 to 3.8 MB, under 10 ms).
Every guard the batch adds fails a test when it alone is removed (28 faults, below). The
largest accepted rules compile in at most about 2 MB. One cost remains that the bound limits
but does not make small: a run of empty capturing groups at the cap, `(){8189}`, takes 0.3 s to
compile (quadratic in the run). See "Open for the coordinator".

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| 1. Size from the source text | `_expanded_size` now scans the text, in the style of `_engine_feature`. Each character counts once for every copy the repeats around it make: a count's minimum, one more when it can vary, at least one. Counts of nested repeats multiply. A count's own text counts as text outside its body. The sum is clamped at `_SIZE_CAP + 1` and compared with `_SIZE_CAP` (16,384, unchanged). `_items_size` (the `re`-parse weighing) is removed | `test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065`; faults T1, S1 to S23 |
| 1. Delimiting | An escape is read whole (`\x` and 2 hex digits, `\u` 4, `\U` 8, `\N{...}`, a digit and up to 2 more). A class ends at its first unescaped `]` that is not its first member, after an optional `^`, and escapes inside it are read whole. A group ends at its matching `)`. A comment `(?#...)` ends at its first `)` not escaped by a backslash. Under (?x), white space and `#` comments between an item and its count are passed over to reach the item, and count once. Scoped `(?x:` and `(?-x:` are followed. A global (?x) is read both ways and the larger size is kept. Probes showed `re` and `regex` agree on each of these rules (below) | same test; faults S4 to S17 |
| 1. Honest and timed forms over the new bound | Adjusted the test forms, not the cap (deviation 1) | |
| 2. `regex.compile` last | Moved after the work limit, in its own `try` that catches `regex.error`, `RecursionError` and `OverflowError`. The earlier `try` no longer catches `regex.error` | `test_scope_path_rules_refused_forms_never_reach_the_regex_compile__ING_181__SEC_065` (new), `test_scope_path_rules_refuse_a_regex_the_matching_engine_refuses__ING_181__SEC_065` (new); faults T2, T3, T4 |
| 3. U15-H1 forms in `_OVER_THE_SIZE_CAP` | All five, plus `[\w x2040]{2000}`, `[a-b x1360]{1000}`, `(?:\w\|... x1360){8000}` (the review's other probes), `[é x1000]{16000}` (the literal form), `(?i)[aA x2000]{16}` (a case-folded duplicate), `(?:<2,000 CJK>\|...){8000}` (distinct single characters folded) and `(?:a<CJK>\|... x1300){4000}` (a shared first character folded). The two `{1025}` forms of FB-U15g are there too | size-cap test |
| 3. Refused forms never reach `regex.compile` | A stub that fails the test replaces `regex.compile`. It covers every refused list in the file: nested quantifiers, two varying repeats, the alternation cap, refused features, the work limit, anchored forms that are not exempt, forms the engines read differently, `_REGEX_REFUSES`, and the size and length caps | never-compiled test; fault T2 |
| 3. Planted faults in a scratch worktree | `git worktree add --detach` under the scratchpad, removed afterwards (exit 0) | table below |
| 4. The bound argued and measured | Below | |

## Files changed

- `src/retrellysrag/config/keys_ingest.py`: `_expanded_size` and its scanner (`_Frame`,
  `_scan_size`, `_open_group`, `_escape_end`, `_class_end`, `_comment_end`, and the constants
  `_VERBOSE_SPACE`, `_COUNT_PARTS_RE`, `_FLAG_GROUP_RE`, `_ESCAPE_DIGITS`). Removed
  `_items_size`. Changed `_SCOPE_SIZE_EXPECTED`, the `[CAL]` comments of `_SIZE_CAP` and
  `_LENGTH_CAP`, the order of the checks in `_scope_rules_problem`, and its docstring.
- `tests/config/test_keys_ingest.py`: the size-cap lists and the size-cap docstring; two new
  tests; the `_REGEX_REFUSES` assertion; counts cut in `_TIMED_ACCEPTED`, `_TIMED_ANCHORED`,
  `_OVER_THE_WORK_LIMIT` and `_WITHIN_THE_WORK_LIMIT`.
- This report.

`ingest/metadata.py` and `tests/ingest/test_metadata.py` are unchanged.

## Red run (committed code, before the change)

The tests were written first. `keys_ingest.py` was then unchanged from HEAD (checked with
`git diff --quiet HEAD`). Command:
`uv run pytest -n 0 -p no:cacheprovider -q --tb=line -W ignore::FutureWarning -m "not slow" tests/config/test_keys_ingest.py -k "path_rule"`

```
E   AssertionError: ('a*{e<=1}', 'list of tables whose regex compiles')
tests/config/test_keys_ingest.py:1712: AssertionError: ('a*{e<=1}', 'list of tables whose regex compiles')
E   AssertionError: regex.compile called before the size cap: a{16378}
tests/config/test_keys_ingest.py:1847: AssertionError: regex.compile called before the size cap: a{16378}
E   AssertionError: regex.compile called on a refused rule: ^(a+)+$
tests/config/test_keys_ingest.py:1883: AssertionError: regex.compile called on a refused rule: ^(a+)+$
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_compile_with_the_matching_engine__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refused_forms_never_reach_the_regex_compile__ING_181__SEC_065
3 failed, 16 passed, 29 deselected in 0.59s
```

The size-cap test stops at its first form, so a script also ran each new over-cap form against
the committed `_scope_rules_problem`, with `regex.compile` stubbed to record calls. 22 of the
46 forms in the list at that time were not refused by the size cap before `regex.compile`:
`a{16378}`, both `{1025}` forms, every U15-H1 form (`[\w x2040]{16000}`,
`docs/[\d x2040]{3000}x`, `[\w x2040]{2000}`, `[a-b x1360]{1000}`, `[a x4086]{16000}`,
`[\xe9 x1000]{16000}`, `[é x1000]{16000}`, `(?i)[aA x2000]{16}`, `(?:a|... x2000){8000}`,
`(?:\w|... x1360){8000}`), and every delimiting form (`\x41{4096}`, `\N{...}{700}`, the comment
forms, the three verbose forms, the scoped `(?x:` and `(?-x:` forms). Each went to
`regex.compile`. The remaining forms were already refused, either by the old class weight (for
example the CJK alternations, which `re` folds into a class of distinct members) or by the old
counts. Five boundary forms were added after the first fault pass (deviation 3).

`test_scope_path_rules_refuse_a_regex_the_matching_engine_refuses__ING_181__SEC_065` passes on
the committed code too. It covers the `except regex.error` branch, which has no real form left:
the only forms known to pass `re` and fail `regex` are now refused earlier. Faults T3 and T4
show it has force.

## The bound: why `regex` writes at most a constant times the counted characters

`regex` compiles a pattern to a node list. A counted repeat `X{n}` becomes n copies of X's
nodes, and the count's minimum is written out (FB-U15f measured that a varying count adds one
more copy, not its maximum). So the cost of a rule is the sum, over the source items, of the
nodes each item makes times the copies around it. That is the text scan's sum, provided each
item makes at most a constant number of nodes per source character. Item by item:

- A literal character, `.`, an anchor, or `\b` makes one node from at least one character. An
  escape makes one node from all its characters (two or more).
- A class makes one set node with one member per written member, and a written member takes at
  least one character. `[\w\w]` keeps both members, which is the U15-H1 case: the old weighing
  read `re`'s deduplicated list. A range is one member from three characters. A negation is one
  flag. Under (?i), each member gains its case variants, a small constant (`(?i)[aA x2000]{4}`:
  7 bytes a character).
- An alternation makes one branch per `|`, so one branch per at least one character. `re`'s
  folding into a class does not happen in `regex`, which is why the old weighing missed it; the
  text counts every `|`.
- A group, capturing or not, makes at most an open and a close node from at least two
  characters (`()`, `(?:`, `)`). A named group's name is stored once, not per copy.
- A scoped flag group changes flags and adds no node per character. A comment or verbose white
  space adds none. The scan counts them anyway, so it over-counts there.
- Nested counts multiply in both: the scan multiplies the inner body by both counts.

No allowed construct makes more than a constant number of nodes per source character, so the
memory is at most a constant times the scan's sum. The constant was measured. Over the
dense forms below and in random fuzzing, the worst was about 131 bytes of `sys.getsizeof` per
counted character: `(?:(?:a{4}){4}){1000}` among the dense forms (131), and a nested-count
pattern of size 12,613 in the fuzzing (131.3). The fuzzing was ten runs (three of 20,000 and
seven of 100,000 random patterns, built from 40 to 50 tokens: escapes, classes, groups,
comments, (?x), nested counts and empty groups). It counted only patterns that `re` compiles
with a size of 2,000 to 16,384, so that the fixed overhead does not dominate. Of the patterns
`regex` then compiled, 1,183 to 1,254 per 100,000-pattern run had such a size. So a rule at the cap compiles in at most about 2.2 MB
`getsizeof` (16,385 times 131), and resident memory is about 1.3 times that. Sizes are counted
from the text, so no parser merge can hide copies from the count.

What the bound does not make linear: compile **time** for runs of empty capturing groups.
`regex` takes time quadratic in a run of adjacent empty captures: `(){1000}` 3.7 ms, `(){2000}`
15.5 ms, `(){4000}` 64 ms, `(){8189}` 0.30 s. Similar shapes: `(()){4094}` 0.24 s,
`(?:()()){2729}` 0.11 s. Non-empty bodies do not show this (`(\b){4094}` 0.5 ms, `(a?){4094}`
0.9 ms), and neither do counts nested over shorter runs (`(?:(){100}){80}` 2.2 ms). The text cap
limits the run to 8,192 copies, so 0.3 s on this machine is the bound found. Memory stays at
1.9 MB.

## Measurements (macOS, Python 3.13.18, regex 2026.12.2)

Each form ran in a fresh child process under a parent `psutil` watchdog, which kills a child
above 1.5 GB (4.5 GB for the validation run) or 40 s. No child was killed. "Peak" is the
child's `ru_maxrss` growth over the call. "Compile" is
`regex.compile(p, VERSION0, cache_pattern=False)` on its own, whatever the checks say.
"Validate" is `_scope_rules_problem` with the new code. Scripts in the session scratchpad,
not kept.

**U15-H1 forms, validated after the change** (all refused by the size cap; no `regex` compile):

| Form | Characters | Size | Validate peak MB | ms |
|---|---|---|---|---|
| `[\w x2040]{16000}` (4,276 MB before) | 4,089 | > cap | 3.3 | 7.6 |
| `docs/[\d x2040]{3000}x` (806 MB before) | 4,094 | > cap | 3.2 | 7.7 |
| `[\w x2040]{2000}` (540 MB before) | 4,088 | > cap | 3.3 | 7.5 |
| `[a-b x1360]{1000}` (184 MB before) | 4,088 | > cap | 3.4 | 7.6 |
| `[a x4086]{16000}` (261 MB before) | 4,095 | > cap | 3.6 | 7.3 |
| `[\xe9 x1000]{16000}` (72 MB before) | 4,009 | > cap | 3.2 | 7.5 |
| `(?:a\|... x2000){8000}` (3,703 MB before, refused after the compile) | 4,009 | > cap | 3.8 | 9.8 |
| `(?:\w\|... x1360){8000}` (2,521 MB before) | 4,089 | > cap | 3.8 | 8.9 |

**Dense forms at the new cap:**

| Form | Size | Compile getsizeof MB | Compile peak MB | Compile ms | Bytes per counted char | Verdict | Validate peak MB | Validate ms |
|---|---|---|---|---|---|---|---|---|
| `a{16377}` | 16,384 | 1.77 | 4.1 | 0.9 | 108 | accepted | 7.3 | 7.6 |
| `(.){5459}` | 16,383 | 1.84 | 3.3 | 0.7 | 112 | accepted | 6.5 | 7.4 |
| `(){8189}` | 16,384 | 1.90 | 4.0 | 272 | 116 | accepted | 7.2 | 281 |
| `(?:){4094}` | 16,382 | 0.00 | 0.0 | 0.1 | 0 | accepted | 3.3 | 6.6 |
| `[ab]{4094}` | 16,382 | 0.89 | 1.6 | 0.4 | 54 | accepted | 4.8 | 6.9 |
| `[\w x2040]{4}` | 16,331 | 1.35 | 2.1 | 3.6 | 83 | accepted | 5.3 | 13.7 |
| `[a x4086]{4}` | 16,355 | 0.11 | 1.2 | 6.5 | 7 | accepted | 4.7 | 19.3 |
| `[a-b x1360]{4}` | 16,331 | 0.93 | 1.8 | 6.1 | 57 | accepted | 5.1 | 16.2 |
| `[\xe9 x1000]{4}` | 16,011 | 0.03 | 0.3 | 1.7 | 2 | accepted | 3.6 | 12.2 |
| `(?i)[aA x2000]{4}` | 16,015 | 0.11 | 1.4 | 7.6 | 7 | accepted | 4.9 | 20.1 |
| `(?i)[<4,000 CJK>]{4}` | 16,015 | 0.12 | 1.6 | 7.5 | 8 | accepted | 5.8 | 34.8 |
| `(?:<2,000 CJK>\|...){4}` | 16,015 | 0.06 | 1.2 | 5.8 | 4 | accepted | 5.2 | 31.4 |
| `(?:a\|... x2000){4}` | 16,015 | 1.04 | 3.1 | 7.0 | 65 | refused (SEC-065) | 4.8 | 23.2 |
| `(?:\w\|... x1360){4}` | 16,335 | 0.71 | 2.0 | 5.5 | 43 | refused (SEC-065) | 4.7 | 17.9 |
| `(?:\|\|... x4000){4}` | 16,019 | 0.42 | 2.0 | 7.1 | 26 | refused (SEC-065) | 5.5 | 29.2 |
| `\b{8188}` | 16,382 | 0.85 | 1.9 | 0.4 | 52 | refused (compiles: `re`) | 3.2 | 6.4 |
| `[^a]{4094}` | 16,382 | 0.44 | 1.1 | 0.3 | 27 | accepted | 4.3 | 6.7 |
| `(?i)[a-z]{2730}` | 13,660 | 0.31 | 0.7 | 0.2 | 22 | accepted | 3.9 | 6.7 |
| `(?i)[\x00-\U0010ffff]{820}` | 13,949 | 0.09 | 0.2 | 0.1 | 7 | accepted | 3.5 | 8.6 |
| `\N{LATIN SMALL LETTER A}{650}` | 15,605 | 0.07 | 0.3 | 0.1 | 5 | accepted | 3.7 | 6.6 |
| `(?x)a  {16370}` | 16,383 | 1.77 | 4.1 | 0.9 | 108 | accepted | 7.4 | 7.5 |
| `(?:\w{3625}\|\w{2725}\|\w{1825}\|b).*!` | 16,379 | | | | | accepted | 5.5 | 7.3 |

Forms over the cap, compiled alone to measure the constant (validation refuses
them by size, 3.2 to 3.3 MB, 6.2 to 6.8 ms): `(?:(?:a{4}){4}){1000}` 2.14 MB, 131 bytes a
character; `(?i)ß{16376}` 1.77 MB; `.{16379}` 1.70 MB; `(?P<a>x){2340}` 0.80 MB;
`(?:^$){4094}` 0.85 MB.

So validating any rule now peaks under about 8 MB. It takes under 40 ms, except for runs of
empty capturing groups, which take up to 0.28 s. A refused rule never reaches `regex`. The text
scan itself took at most 0.04 ms on the fuzz patterns. It is linear in the text: each step moves
the index forward, and each `find` or `match` it makes ends where the scan goes on.

## Probes of how the two engines delimit the text (both agree on every row)

| Form | `re` | `regex` V0 |
|---|---|---|
| `a(?#c){3}` on `aaa` | match | match |
| `(?#a\)b{3})x` on `x` (an escaped `)` stays in the comment) | match | match |
| `(?x)a#c\rb{3}\n` on `a` (a verbose comment ends only at `\n`; also `\x85`, U+2028) | match | match |
| `(?x)a　{3}`, `\x1c`, `\x85`, `\xa0` (not skipped under (?x)) | literal | literal |
| `(?x)a\v{3}`, `\f`, `\t`, `\r` (skipped) | skipped | skipped |
| `(?x:a #c\n{3})`, `(?x)(?-x:a {3})` (scoped flags) | as scoped | as scoped |
| `(?x)[#]{2}`, `(?x)[ ]` (no verbose reading in a class) | literal | literal |
| `\08{2}` on `\x00 8 \x00 8`: `\0` then `8{2}` | no match | no match |
| `\101{2}` on `AA` | match | match |
| `a{,2}`, `a{,}` counts; `a{ 2}`, `a{2 }` literal | same | same |

No form was found that `re` compiles, every other check accepts, and `regex` refuses. 40
candidates were tried: `\N{}` aliases, group names, flags and empty forms.

## Guards and branches, with their tests and mutants

| Guard (invariant point) | Test | Mutant |
|---|---|---|
| Size from the text, not `re`'s parse (1) | size-cap test, never-compiled test | T1 |
| `regex.compile` after every other check (1, 2) | never-compiled, size-cap, engine and stub tests | T2 |
| `regex.compile` runs at all; its `regex.error` is a refusal (4) | stub test | T3, T4 |
| No `regex` cache at validation (2) | validation cache test | T5 |
| Cap comparison (1) | size-cap test | S1, S2 |
| Clamp one over the cap | size-cap test | S3 |
| Both global (?x) readings | size-cap test | S4, S5 |
| Verbose white space and `#` comments | size-cap test | S6, S7 |
| Escapes read whole: generally, `\N{}`, hex digits | size-cap test | S8, S9, S10 |
| Class: `]` first, `^` first, escapes | size-cap test | S11, S12, S13 |
| Comment: escapes; it counts once and loose | size-cap test | S14, S15, S16 |
| Scoped (?x) and (?-x) | size-cap test | S17 |
| Copies: one more when varying, at least one | size-cap test | S18, S19 |
| Group text: opener, closer; `\|`; the count's text | size-cap test | S20, S21, S22, S23 |

## Planted faults

Scratch worktree: `git worktree add --detach <scratchpad>/fb-u15h-wt HEAD` (HEAD `048dd13`,
which does not touch my files), with my two files copied in. A script planted one fault at a
time. It asserts the old text occurs once, restores the file after each run, and checks at the
end that the file is unchanged. Command per fault, in the worktree:
`PYTHONPATH=<worktree>/src:<worktree> timeout 300 <venv python> -m pytest -n 0 -p no:cacheprovider -q --tb=no -W ignore::FutureWarning -m "not slow" tests/config/test_keys_ingest.py`.
Baseline: 46 passed, 2 deselected. The worktree was then removed (`git worktree remove --force`,
exit 0), after `diff -q` showed its two files matched the tree's.

| Fault | Change | Result |
|---|---|---|
| T1 | `_expanded_size` returns `_items_size(parser.parse(pattern))`, HEAD's `_items_size` restored | 2 failed: size-cap, never-compiled |
| T2 | `regex.compile(pattern, regex.VERSION0, cache_pattern=False)` back as the first line of the `re`-checks `try` | 4 failed: engine, size-cap, never-compiled, stub |
| T3 | the last `regex.compile(...)` to `pass` | 2 failed: size-cap (spy sees no compile), stub |
| T4 | `regex.error` dropped from the last `except` | 1 failed: stub |
| T5 | `cache_pattern=False` dropped from the last compile | 1 failed: validation cache test |
| S1 | `if size > _SIZE_CAP:` to `if False:` | 2 failed: size-cap, never-compiled |
| S2 | `>` to `>=` | 2 failed: engine (`a{16377}` is in the accepted lists), size-cap |
| S3 | `cap = _SIZE_CAP + 1` to `cap = _SIZE_CAP` | 2 failed: size-cap, never-compiled |
| S4 | `max(...)` to `_scan_size(pattern, False)` | 2 failed |
| S5 | `max(...)` to `_scan_size(pattern, True)` | 2 failed |
| S6 | verbose white-space branch to `if False:` | 2 failed |
| S7 | verbose `#` branch to `elif False:` | 2 failed |
| S8 | `_escape_end` returns `i + 2` | 2 failed |
| S9 | `\N{` branch to `if False:` | 2 failed |
| S10 | the digit loop of `_escape_end` to `while False:` | 2 failed |
| S11 | `]` first in a class to `if False:` | 2 failed |
| S12 | `^` first in a class to `if False:` | 2 failed |
| S13 | escape inside a class to `if False:` | 2 failed |
| S14 | escape inside a comment to `if False:` | 2 failed |
| S15 | a comment counted as an item (`frame.loose` to `frame.item`) | 3 failed: engine, size-cap, never-compiled |
| S16 | `+ frame.gap` dropped at a count | 2 failed |
| S17 | scoped flags: `verbose = verbose` | 2 failed |
| S18 | `max(low + (high != low), 1)` to `max(low, 1)` | 2 failed |
| S19 | `max(low + (high != low), 1)` to `low + (high != low)` | 2 failed |
| S20 | group opener not counted | 2 failed |
| S21 | group `)` not counted | 2 failed |
| S22 | `\|` counted 0 | 2 failed |
| S23 | the count's own text not counted | 2 failed |

"2 failed" means the size-cap and never-compiled tests. Two branches of an earlier draft
survived their faults: reading a lazy or possessive suffix as part of a count, and a guard that
read `{}` as a literal. Each gives the same size either way: a `?` after a count scans as a
count of one, and `{}` as a count of one over the item before it. So I removed both branches, and
the constants' comment says why. Fault R8 of FB-U15g (`regex.error` dropped from the shared
`except`) and V1 (the validation compile removed) are now T4 and T3. The class-weight faults
C1 and C2 and the arithmetic faults V7 to V9 refer to removed code; S18 to S23 replace them.
The other faults of FB-U15g's table cover code this batch did not change. I did not run them
again.

## Changed tests and the clauses they keep

- `test_scope_path_rules_compile_with_the_matching_engine__ING_181__SEC_065`: `_REGEX_REFUSES`
  forms were asserted refused as "regex compiles". They are now refused earlier, as "no brace",
  since the compile moved last. The assertion now checks that text. The clause "a form `regex`
  refuses is refused, not propagated" moved to the new stub test, with faults T3 and T4. The old
  assertion would fail on the new code by design, since the audit's ordering changes the text.
- `test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065`: the lists changed.
  Every form refused before is still in `_OVER_THE_SIZE_CAP`; forms were only added. The
  accepted forms were cut to the new bound: `a{16384}` became `a{16377}`, `(?:a{2}){8192}`
  became `{1819}`, `(?:(?:a{128}){128})` became `(?:(?:a{20}){40})`, and `[ab]{8192}`,
  `[^ab]{5461}`, `[a-z0-9]{8192}` became `{4094}`, `{3275}`, `{2047}`. The `\w{4000}` branch form
  became `\w{3625}`. New accepted forms: `(.){5459}`, `[\w x2040]{4}`, the CJK alternation `{4}`
  and two comment forms. Its old clauses (refused before any `regex` compile, kept forms
  compiled once each, no echo) stand; T1, T2 and S1 fail it.
- Timing lists, counts only: in `_TIMED_ACCEPTED`, six forms; in `_TIMED_ANCHORED`, the
  {2048}, {1000} and {64}{32} forms and FB-U15g's two {1025} forms; in `_OVER_THE_WORK_LIMIT`,
  two `.{0,16}` and `.{0,64}` forms; in `_WITHIN_THE_WORK_LIMIT`, one. Each still sits in its
  list for the same reason: accepted and timed, or over the work limit (`_WORK_SAYS`, checked by
  the work-limit test, which passes). The slow timing tests pass with them (3.13 and 3.12).
  The time comments for the cut forms now name the counts they were measured at.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check src/retrellysrag/config/keys_ingest.py tests/config/test_keys_ingest.py` | `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the same two files | `2 files already formatted`, exit 0 |
| `uv run pytest --suite config --suite pipeline` (3.13.18) | exit 0, **2073 passed**, 12 warnings (the `FutureWarning: Possible set difference` of the existing `[a-z--[aeiou]]` form). No failure in the parse, office or table files at this run |
| `uv run pytest --serial --suite config --suite pipeline` | exit 0, 5 passed, 4063 deselected |
| `uv run pytest -n 0 ... tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` (with slow) | exit 0, 85 passed |
| `uv run --isolated --python 3.12 pytest tests/config/test_keys_ingest.py` | exit 0, 48 passed (Python 3.12.16) |
| same on 3.12 with `-n 0 -m slow` | exit 0, 2 passed |
| `--durations` on the fast tests | the new tests take 0.07 s each; the size-cap test 0.10 s |
| `uv run pytest tests/docs/test_publishable.py -n 0` | exit 0, 167 passed (run after this report was written) |

Other agents are working in the same tree, so I ran these suites and not the whole tree.

## Deviations and assumptions

1. **Test forms cut, cap kept.** The brief says "adjust those test forms (not the cap)". 25
   entries of the earlier lists, all under HEAD's size cap, go over 16,384 when their text is
   counted (accepted timed and size forms, and three work-limit forms) (for example
   `(?i:[a-z])` is 10 characters, so `{2048}` of it is 20,480). Each form's counts were cut to
   the largest that fit. The timed forms are now less adversarial than FB-U15e's. Their
   searches are bounded by the per-path budget in any case. I do not propose changing the cap:
   at the cap the worst compile is about 2 MB, and the only slow compile is the 0.3 s
   empty-group case.
2. **A count's own text counts.** "Text outside any repeat counts its length" is read with the
   count's text (`{16377}`) as text outside its own body, so `a{16384}` is now 16,391 and
   refused. The at-cap form is `a{16377}`. Inner counts sit inside outer bodies and are copied
   with them. This only over-counts.
3. **Boundary forms added after the first fault pass.** These are `a{16376,}`, `(?:a){4000}`,
   `(?:a|b){2400}`, `(?:aaaaaaaaaaaa)(?#){1500}` and `a(?#cc){16377}`. Without them, faults
   S18 and S20 to S23 would have survived, since the larger forms stay over the cap with a
   character dropped. The red-run script ran before they existed; all five are over the cap by
   HEAD's count gives 16,377, 4,000, 4,800, 18,000 and 16,377, so HEAD accepts all but the
   fourth: they are red on the committed code too.
4. **The scanner over-counts on purpose** where reading the text exactly would need
   re-implementing a parser. Comments and verbose white space count once. Both global (?x)
   readings are scanned. An escape takes as many digits as it could, and a backreference
   `(?P=name)` is one item. None of these lowers a size.
5. **`regex.error` at the last compile has no real form.** It is tested with a stub (deviation
   from "test each class with an error the real library raises"). No real form passes every
   other check and is refused by `regex` (probes above).
6. **The second `try` still catches `re.error`, `RecursionError` and `OverflowError`** for the
   `re`-based checks, as before, minus `regex.error`. The compile that can raise `regex.error`
   is no longer inside it.

## Draft spec 03 wording (spec pass 2; I did not edit `docs/specs/`)

**Limit 0a, replacing FB-U15g's draft sentence on the size cap:**

> 0a. Its text, each character counted once for every copy the repeats around it make, adds up
> to at most 16,384 `[CAL]`. A repeat makes its minimum count of copies, one more when its count
> can vary, and at least one; the counts of nested repeats multiply; a count's own text counts
> once at its own level. So `a{16377}` is at the cap and `(?:ab){2}` has size 15. The size is
> read from the text, never from a parser's view of it: the `regex` library writes out every
> copy of every written member, branch and group, including ones a parser would merge, such as
> a class member written twice. What a count covers is read as both engines read it: an escape
> whole, a class to its first unescaped `]` that is not its first member, a group to its
> matching `)`, a comment `(?#...)` to its first unescaped `)`, and under (?x) a count reaches
> back over white space and `#` comments. The limit is checked before the `regex` library
> compiles the regex.

**The order paragraph (new):** "The registry checks a path-rule regex in this order: its
length, `re` compiles it, its size, SEC-065's check, the varying-repeat limit, the alternation
limit, the allow-list and the text forms the engines read differently, the work limit, and last
that the `regex` library compiles it. A rule refused by an earlier check is never compiled by
`regex`."

**Refusal table, the size row:** `list of tables whose regex's counts expand to at most 16384
characters of its text: each character counted once for every copy the repeats around it make
(a count's minimum, one more when it can vary, at least one); use a glob rule instead`. This
replaces FB-U15g's "a character class one for each member, range and category".

## Proposed CH row (for spec pass 2)

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-ingestion.md` | The path-rule size cap is read from the regex's text (each character times the copies around it); the check order ends with the `regex` compile | U15-H1, FB-U15h (`docs/plans/reviews/m1-p2-u15.md`) |

No plan, spec or kickoff text was changed by this batch.

## Open for the coordinator

- **`(){8189}` compiles in 0.3 s** (validation 0.28 s), quadratic in a run of empty capturing
  groups. The text cap bounds it, memory is 1.9 MB, and the compiled form fits the 64 MiB
  store, so it compiles once per rule list. On a runner twice as slow it would take about
  0.6 s of the 1 s per-path budget, once. A list of many such rules costs 0.28 s each at
  validation (U15-E5's decision: no list-length cap). If that is not acceptable, there are two
  options. One is to count an empty group's text more (for example, `()` as 8). The other is to
  refuse empty capturing groups, which no honest path rule needs. Either is a small change, and
  either refuses more.
- Confirm `_SIZE_CAP` (16,384) with its new meaning. The figures above are its evidence.

## Not completed

Nothing in the brief is left open.

## Follow-up: the coordinator's decisions (empty capturing groups)

The coordinator confirmed `_SIZE_CAP` (16,384) with its text meaning. The coordinator also
accepted the stub-only test of the `regex.error` branch (deviation 5), and decided to refuse
empty groups that show the quadratic compile, as a static check before the `regex` compile. This
section records that work. Where it differs from the sections above, it is the current state:
`(){8189}` is now refused, so the 0.3 s compile under "Open for the coordinator" no longer
applies to any accepted rule.

### Which empty groups are slow (measured, `regex.compile` alone, same machine)

| Form | ms | Refused now |
|---|---|---|
| `(){8189}` | 275 | yes |
| `(?P<n>){4000}` | 71 | yes |
| `(?x)( ){5459}` | 142 | yes |
| `((?:)){2340}`, `((?#)){2340}`, `(?i:()){2340}` | 24 to 25 | yes |
| `((?:){0}){1500}` | 10 | yes |
| `(?:){4094}`, `(?i:){3275}`, `(?:(?#)){2340}`, `(?:(?:){2}){2000}` | 0.0 to 0.1 | no: an empty non-capturing group is fast |
| `(\b){4094}`, `(a?){4094}`, `(a{0}){4000}`, `(^){5459}` | 0.5 to 0.9 | no: the body has an item |
| `(\|){5459}` | 1.7 | yes, conservatively (below) |
| `(?:()\|a){1000}` | 0.3 | yes (it holds `()`) |

The quadratic compile comes from capturing groups, plain or named, whose body holds no item. An
empty non-capturing group does not show it, so it stays accepted.

### The check

`_refused_feature` now refuses a capturing group, plain or named, whose body is empty
(`_EMPTY_GROUP`: "empty capturing group (a capturing group, named or not, with nothing
inside)"). It runs after the node allow-list and before `_engine_feature`. `_empty_body` reads
`re`'s parse. A body is empty when it holds nothing but groups, repeats and alternations whose
bodies hold none. `re`'s parse has already dropped comments, white space under (?x) and inline
flags, and it reads a plain `(?:...)` as its contents. So `((?#c))`, `(?x)( )`, `((?:))`,
`((?i:))`, `((?:){3})` and `(|)` are all refused. `(|)` is not slow (1.7 ms at the cap), but no
path rule needs it. The check is part of the feature check, after `re.compile` and the size cap
and before the `regex` compile (deviation 7). The refusal text names no regex syntax that could
echo the rule (CFG-123).

### Tests

- `_EMPTY_GROUPS` (16 forms, refused) and `_NOT_EMPTY_GROUPS` (8 forms, kept), with
  `test_scope_path_rules_refuse_empty_capturing_groups__ING_181__SEC_065`. The test checks
  that each form is refused with the feature text on both layers, with `regex.compile` replaced
  by a stub that fails the test when called, and with no echo. The kept forms are validated.
  The forms' counts fit within the size cap, so the size cap does not refuse them first.
- `_EMPTY_GROUPS` joined the refused lists of
  `test_scope_path_rules_refused_forms_never_reach_the_regex_compile__ING_181__SEC_065`.

Red run on the code before the check (the size scan and reorder above in place, the new test
written; command
`uv run pytest -n 0 -p no:cacheprovider -q --tb=line -W ignore::FutureWarning -m "not slow" tests/config/test_keys_ingest.py -k "empty_capturing or never_reach"`):

```
E   AssertionError: regex.compile called on an empty group: ()
tests/config/test_keys_ingest.py:1699: AssertionError: regex.compile called on an empty group: ()
E   AssertionError: regex.compile called on a refused rule: ()
tests/config/test_keys_ingest.py:1959: AssertionError: regex.compile called on a refused rule: ()
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_empty_capturing_groups__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refused_forms_never_reach_the_regex_compile__ING_181__SEC_065
2 failed, 47 deselected in 0.16s
```

A script then ran `_scope_rules_problem` on every form of both lists against that code. All 15
empty-group forms then in the list and all 8 kept forms were accepted. `((?i:))` was added
later, for fault E3.

### Planted faults

New scratch worktree at HEAD (`5b432fe`, which does not touch my files) under the scratchpad,
with my two files copied in. Same script and command as above. Baseline: 47 passed,
2 deselected. Removed afterwards (`git worktree remove --force`, exit 0), after `diff -q`
showed its files matched the tree's.

| Fault | Change | Result |
|---|---|---|
| E1 | the check `if op == constants.SUBPATTERN and av[0] is not None and _empty_body(av[3]):` to `if False:` | 2 failed: empty-group test, never-compiled test |
| E2 | `av[0] is not None` dropped (empty non-capturing groups refused too) | 1 failed: empty-group test (the kept `(?:){4094}`) |
| E3 | a group inside the body counted as an item | 2 failed (`((?i:))`) |
| E4 | a repeat inside the body counted as an item | 2 failed (`((?:){3}){963}`) |
| E5 | an alternation inside the body counted as an item | 2 failed (`(\|)`) |
| E6 | any other node treated as empty (`return False` to `continue`) | 16 failed |
| E7 | inner bodies not read | 15 failed |

### The slowest accepted forms after the change

Fresh child per form, `psutil` watchdog as above; no child was killed.

| Form | Size | Compile getsizeof MB | Compile peak MB | Compile ms | Verdict | Validate peak MB | Validate ms |
|---|---|---|---|---|---|---|---|
| `(){8189}` | 16,384 | 1.90 | 4.0 | 292 | refused (empty group) | 3.3 | 6.8 |
| `(?P<n>){2339}` | 16,379 | 0.54 | 1.2 | 19.5 | refused (empty group) | 3.2 | 6.9 |
| `(?x)( ){5458}` | 16,384 | 1.27 | 2.7 | 122 | refused (empty group) | 3.2 | 7.0 |
| `a{16377}` | 16,384 | 1.77 | 4.1 | 0.9 | accepted | 7.3 | 7.9 |
| `(.){5459}` | 16,383 | 1.84 | 3.4 | 0.7 | accepted | 6.6 | 7.7 |
| `(?P<n>x){2047}` | 16,382 | 0.70 | 1.4 | 0.4 | accepted | 4.6 | 7.3 |
| `(?:){4094}` | 16,382 | 0.00 | 0.0 | 0.1 | accepted | 3.2 | 6.8 |
| `(a{0}){2729}` | 16,380 | 1.27 | 2.4 | 0.6 | accepted | 5.7 | 7.7 |
| `(\b){4094}` | 16,382 | 1.38 | 2.5 | 0.6 | accepted | 5.7 | 7.4 |
| `(^){5459}` | 16,383 | 1.84 | 3.3 | 0.7 | accepted | 6.5 | 7.7 |
| `[\w x2040]{4}` | 16,331 | 1.35 | 1.9 | 3.9 | accepted | 5.2 | 14.4 |
| `[a x4086]{4}` | 16,355 | 0.11 | 1.3 | 6.8 | accepted | 4.9 | 18.8 |
| `(?i)[aA x2000]{4}` | 16,015 | 0.11 | 1.3 | 7.3 | accepted | 4.8 | 19.3 |
| `(?:<2,000 CJK>\|...){4}` | 16,015 | 0.06 | 1.3 | 6.1 | accepted | 5.3 | 32.8 |
| `(?:\w{3625}\|\w{2725}\|\w{1825}\|b).*!` | 16,379 | 0.89 | 2.1 | 0.6 | accepted | 5.4 | 7.5 |

The slowest accepted compile found is now `(?i)[aA x2000]{4}`, at 7.3 ms. The slowest
validation is the CJK alternation, at 32.8 ms. (The earlier table's `(?i)[<4,000 CJK>]{4}` took
34.8 ms.) A compile-time fuzz found nothing slower. It ran four runs of 60,000 random patterns,
built from 31 tokens heavy in groups, named groups, `(\b)`, `(^)`, `(a{0})`, `(?:)` and large
counts, and timed only the patterns `_scope_rules_problem` accepts. The slowest was 1.7 ms, and
those near that time were first-call noise on short patterns such as `(\b)`. The `[CAL]`
comment of `_SIZE_CAP` now says this.

### Commands and results (after the change)

| Command | Result |
|---|---|
| `uv run ruff check src/retrellysrag/config/keys_ingest.py tests/config/test_keys_ingest.py` | `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the same two files | `2 files already formatted`, exit 0 |
| `uv run pytest --suite config --suite pipeline` (3.13.18) | exit 1: **2092 passed, 4 failed**, all in `tests/ingest/test_table_masking.py` (`test_a_secret_is_one_finding_with_every_place__ING_094__SEC_071[10]` and `[40]`, `test_header_token_masked_in_every_chunk_text__SEC_060__ING_142[office_wide]`, `test_a_merged_cell_costs_memory_linear_in_the_text__ING_103`). Another agent has `src/retrellysrag/ingest/tables.py` and that test file open (uncommitted in the tree); I did not touch them |
| `uv run pytest -n 0 ... tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` (with slow) | exit 0, 86 passed |
| `uv run --isolated --python 3.12 pytest tests/config/test_keys_ingest.py` | exit 0, 49 passed (Python 3.12.16) |
| `uv run pytest tests/docs/test_publishable.py -n 0` | exit 0, 167 passed (run after this section was written) |

### Deviations

7. **"Before any compile".** The empty-group check reads `re`'s parse, so it runs after
   `re.compile`, as every other feature check does. It runs before the `regex` compile, which
   is the costly one. `re` keeps a count, so `re.compile("(){8189}")` is cheap. Reading the
   parse gets comments, verbose white space and flags right without a second text scanner.
   This is not a size count, so invariant point 1's "from the source text" rule does not apply.
   A parser merge could only hide an empty body by turning it into an item, and the measured
   slow forms are all refused.
8. **`(|)` is refused** though it is not slow: an alternation of empty branches counts as an
   empty body. This only refuses more.

### Draft spec 03 wording, added to the earlier draft

**Allow-list paragraph, added sentence:** "A capturing group, named or not, must hold something:
a group whose body is empty, or holds only comments, white space under (?x), flags or empty
groups, repeats and alternations of them, is refused (the `regex` library compiles a run of
them in time quadratic in its length: `(){8189}` 0.3 s). An empty non-capturing group `(?:)` is
kept."

**Refusal table, new row:** `list of tables whose regex has no empty capturing group (a
capturing group, named or not, with nothing inside): a path-rule regex holds only literal
characters, character classes, anchors, groups, alternation and repeats; use a glob rule
instead`.

**Proposed CH row (replacing the one above, for spec pass 2):**

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-ingestion.md` | The path-rule size cap is read from the regex's text (each character times the copies around it); the check order ends with the `regex` compile; an empty capturing group is refused | U15-H1, FB-U15h (`docs/plans/reviews/m1-p2-u15.md`); the coordinator's decision on the `(){8189}` compile |

### Open

Nothing from the coordinator's message is left open.
