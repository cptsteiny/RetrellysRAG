# M1 P2 fix batch FB-U15i: class-range span cap, nesting cap, and the `RecursionError` backstop

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; source: U15-J1 to U15-J3 and the audit of the
re-review of FB-U15h (`docs/plans/reviews/m1-p2-u15.md`; owner, 2026-12-21: fix both, then
stop). Requirements: ING-181, SEC-065. Nothing was committed.

**Result.**
- **J1.** Class ranges are capped at 262,144 code points `[CAL]`, read from `re`'s parse before
  `re.compile`. The review's rules are refused at about 8 ms each; they took 1.8 to 2.8 s before.
  The slowest accepted `re.compile` measured is now 16 ms.
- **J2.** Group nesting is capped at 32 levels `[CAL]`, read from the text before any parse. A
  32-deep rule needs at most 172 frames of the default 1,000 to compile, so acceptance no longer
  depends on the caller's stack. `_path_rule` counts a `RecursionError` as `scope_rule`.
- **J3.** Faults X1, X3 and X4 each fail a test now. X3 and X4 can only raise the size the scan
  reports, never lower it (below).
- **Faults.** 15 planted faults, each failing a test.
- **What the caps leave.** `re.compile` can still take about 40 ms on a 4 KB rule made of about
  1,000 small classes under (?i). That cost is fixed per class and limited by the length cap.

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| J1: cap the span of class ranges before `re.compile` | `_class_span` adds up the ranges of every class in `re`'s parse: each range counts its code points up to U+FFFF, plus one for any part above U+FFFF. `_SPAN_CAP = 262144` `[CAL]`. The validator refuses a rule over the cap before `re.compile` runs. A range under (?i) counts the same, since the parse does not fold case; the cap was set from (?i) timings | `test_scope_path_rules_refuse_class_ranges_over_the_span_cap__ING_181__SEC_065` (new; `re.compile` and `regex.compile` are guarded, and five review rules in one value are refused at the first); `_OVER_THE_SPAN_CAP` joins the never-compiled test; faults J1a to J1g |
| J1: parse alone is cheap | Profiled: `re._parser.parse` takes 0.63 ms on the review's rule (0.53 ms with (?i)), against 1,949 ms (2,739 ms) for `re.compile`. The parse does not call `_optimize_charset` | |
| J1: measurements, and whether `re.compile` can still exceed 50 ms | Below. The slowest accepted at-cap form takes 16 ms. Targeted probes found a separate fixed cost per class, up to about 40 ms; a random fuzz of accepted rules found at most 10 ms | |
| J2: nesting cap in the text scan | `_text_scan` returns the size and the deepest group nesting, taking the larger of the readings with and without (?x). The validator refuses depth over `_DEPTH_CAP = 32` `[CAL]` before either engine parses the rule. Comments, classes and escaped parentheses do not count as groups | `test_scope_path_rules_refuse_groups_nested_past_the_cap__ING_181__SEC_065` (new; `re.compile`, `re._parser.parse` and `regex.compile` are guarded; acceptance is checked again half the recursion limit deeper); faults J2a to J2d |
| J2: `_path_rule` catches `RecursionError` | `except (regex.error, IndexError, RecursionError)` counts it as `scope_rule`; the module docstring lists it | `test_a_rule_whose_compile_recurses_too_deep_is_counted__ING_181` (new; a stubbed `_compiled` raises `RecursionError`); fault J2e |
| J3: tests for X1, X3, X4 | `\U0001F600{1638}` added to `_OVER_THE_SIZE_CAP` (X1). `(?x)#(?P<nm>{16384}` and `(?x)#(?i:{16384}` added to `_WITHIN_THE_SIZE_CAP` (X3, X4) | size-cap and engine tests; faults X1, X3, X4 |

## Files changed

- `src/retrellysrag/config/keys_ingest.py`:
  - added `_DEPTH_CAP`, `_SCOPE_DEPTH_EXPECTED`, `_SPAN_CAP`, `_SCOPE_SPAN_EXPECTED` and
    `_class_span`;
  - replaced `_expanded_size` with `_text_scan`, which returns the size and the depth (the
    scan now tracks depth);
  - changed the order of the checks in `_scope_rules_problem`: length, depth, span, then
    `re.compile`;
  - updated the `_LENGTH_CAP` comment and the docstrings.
- `src/retrellysrag/ingest/metadata.py`: the `RecursionError` catch in `_path_rule`, and the
  module docstring.
- `tests/config/test_keys_ingest.py`:
  - added the span and nesting lists and their two tests, the `_at_depth` helper, the X1, X3
    and X4 forms, and the `Callable` import;
  - added the two new refused lists to the never-compiled test;
  - updated the comment on the `"(" * 1000` line.
- `tests/ingest/test_metadata.py`: the `RecursionError` test, and one docstring.
- This report.

## Red runs (the code before the change; the tests written first)

All four source and test files were unchanged from HEAD except for the new tests. Command:
`uv run pytest -n 0 -p no:cacheprovider -q --tb=line -W ignore::FutureWarning -m "not slow" tests/config/test_keys_ingest.py tests/ingest/test_metadata.py -k "span_cap or nested_past or never_reach or size_cap or recurses_too_deep or do_not_compile"`

```
E   AssertionError: regex.compile called on a refused rule: [Ā-￿ā-￿Ă-￿ă-￿Ą-￿ą-￿Ć-￿ć-￿Ĉ-￿ĉ-￿Ċ-￿ċ-￿Č-￿
E   AssertionError: re.compile called before the span cap: '[Ā-￿ā-￿Ă-￿ă-￿Ą-￿ą-￿Ć'
E   AssertionError: parsed before the nesting cap: '(((((((((((((((((((('
E   RecursionError: maximum recursion depth exceeded
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refused_forms_never_reach_the_regex_compile__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_class_ranges_over_the_span_cap__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_groups_nested_past_the_cap__ING_181__SEC_065
FAILED tests/ingest/test_metadata.py::test_a_rule_whose_compile_recurses_too_deep_is_counted__ING_181
4 failed, 2 passed, 83 deselected in 2.18s
```

The size-cap test passed in that run. Its new forms (J3) test code that already existed, so
they are shown red on faults X1, X3 and X4 instead (fault table). On the first fault pass, X3
and X4 survived: the within forms used `{16000}`, which stays under the cap even when the fault
adds the count. Changing them to `{16384}` made both faults fail the tests. Likewise, J1f
survived until the in-group span form used a capturing group: `re` folds `a|[...]` into one
top-level class, so `(?:a|[...])` never put the class inside a group.

## The `[CAL]` values

**`_SPAN_CAP = 262,144` code points.**
- **What it bounds.** For each range, `re._compiler._optimize_charset` sets one map entry per
  code point up to U+FFFF. Under (?i) it then walks the range again in `any(map(iscased, r))`,
  unless a cased character stops it early. Any part above U+FFFF goes onto a tail list in one
  step, so it counts as one.
- **Measured cost.** About 22 ns per entry plain and 31 ns under (?i), rising to about 60 ns for
  uncased ranges under (?i).
- **At the cap.**
  - Plain: `re.compile` takes 5.3 ms.
  - (?i): 7.7 ms.
  - The slowest accepted form found, uncased CJK ranges under (?i): 15.8 ms, with validation
    at 22.4 ms.
- **Honest classes stay far below it.** `[一-鿿]` spans 20,992 and `[a-zA-Z0-9]` spans 62.
  The cap allows four whole-BMP ranges.
- **No merge can hide a range.** The count is taken from the parse that `re.compile` itself
  receives. That parse removes only exact duplicates, and the count sees what remains.
- **Not counted.** A range that crosses U+00FF is walked once more below 256. That adds at most
  256 per range and is left out.

**`_DEPTH_CAP = 32` levels.**
- **Frames needed** (smallest recursion limit at which the call succeeds, called from module
  level, Python 3.13):

  | Rule, 32 levels deep | `regex.compile` | validation | `_compiled` (matching) |
  |---|---|---|---|
  | capturing groups | 107 | 108 | 108 |
  | `(?:`, `(?:a\|`, `(?i:` | 171 | 172 | 172 |
  | named groups | 139 | | |

  `re.compile` needs 75. So the costliest kind takes about five Python frames per level, which
  leaves about 828 of the default 1,000 for the caller.
- **The review's rule.** It is nested 330 deep and needed almost the whole stack. It is now
  refused before any parse.
- **Stack test.** The new test checks acceptance from half the recursion limit deeper, under
  pytest's own frames: the 32-deep rules are kept and the 33-deep ones refused alike.
- **The 3.12 run passed** (below).
- **Why 32.** No path rule needs more than a few levels. At 64 levels the costliest kind would
  need about 330 frames.

## J1 measurements (macOS, Python 3.13.18, fresh child process each, `psutil` watchdog)

| Form | Characters | Span | `re.compile` ms | Verdict now | Validate peak MB | Validate ms |
|---|---|---|---|---|---|---|
| Review: 1,364 distinct ranges to U+FFFF | 4,094 | 88,112,354 | 1,828 | refused (span) | 3.4 | 8.2 |
| Review: (?i), 1,363 ranges | 4,095 | 88,048,437 | 2,804 | refused (span) | 3.5 | 8.0 |
| Five review rules in one value | | | | refused at the first (span) | 3.4 | 7.9 |
| `[\x00-￿\x01-￿\x02-￿\x03-￿\x04-\x09]` (at the cap) | 35 | 262,144 | 5.3 | accepted | 3.3 | 12.0 |
| the same under (?i) | 39 | 262,144 | 7.7 | accepted | 3.3 | 14.6 |
| (?i), negated, class not first | 41 | 262,144 | 7.6 | accepted | 3.3 | 14.3 |
| (?i), the cap split over 5 classes | 51 | 262,144 | 8.0 | accepted | 3.3 | 14.6 |
| (?i) `[Ā-￿ā-￿Ă-￿ă-￿]` | 18 | 261,114 | 7.7 | accepted | 3.2 | 14.3 |
| (?i), 12 uncased CJK ranges and one more, at the cap | 45 | 262,144 | 15.8 | accepted | 3.2 | 22.4 |
| the same without (?i) | 41 | 262,144 | 5.3 | accepted | 3.2 | 11.9 |
| (?i), 13 uncased CJK ranges (over) | 45 | 272,818 | 16.4 | refused (span) | 3.3 | 6.5 |

**Can `re.compile` of another accepted form still exceed about 50 ms?**
- **Not as far as I found.** The worst found is about 40 ms, from a fixed cost per class, which
  the span cap does not count.
- **Where the cost comes from.** Under (?i), a class whose members fold above U+00FF makes
  `_optimize_charset` widen its map to 65,536 entries and build a bitmap. That costs about 40 µs
  per class.
- **Targeted probes, best of three, each about 4 KB:**

  | Form | `re.compile` ms | Validation ms |
  |---|---|---|
  | `(?i)[ſK]` × 1,023 | 39 | 67 |
  | `(?i)[\x00-ā]` × 818 | 40 | 61 |
  | `(?i)[a-ā]` × 818 | 35 | 58 |
  | `(?i)[Ā-ſ]` × 818 | 34 | 54 |
  | `(?i)[Ω-ω]` × 818 | 32 | 52 |
  | `(?i)[Ā-ć]` × 818 | 32 | 51 |
  | `(?i)[Ā-ā]` × 818 | 4.2 | |
  | `(?i)[ǅ-ǆ]` × 818 | 4.2 | |
  | `[Āā]` × 1,000 | 6.0 | |
  | 4,096 case-folded letters | 1.1 | |
  | 1,300-way prefix alternation | 1.2 | |
  | a (?i) class of 4,000 CJK members | 1.1 | |

  The length cap limits the number of classes, so this cost is bounded at about 40 ms here, or
  about 80 ms on a runner twice as slow.
- **Random fuzz.** Three runs of 50 s each, 80,468 rules tried, 4,544 accepted. The rules mixed
  random classes (up to 40 members, ranges up to 30,000 wide, negation), (?i), counts, groups
  and alternation. The slowest accepted `re.compile` was 10.2 ms, and no exception escaped.
- **Validation time.** It is up to about 67 ms on these 4 KB forms, the rest being the checks'
  own scans. The FB-U15h report's "under 40 ms" does not hold for them; this corrects it.
- **Not fixed.** I did not add a cap for this fixed per-class cost. It is bounded and small
  next to J1, and the owner said to stop after this batch. If wanted, a cap on classes per rule
  (for example 256) would take it under 10 ms.

## J3: why X3 and X4 survived the review's run

**X3 and X4 never lower the size.** X3 and X4, like the opener lengths for lookbehind and
generic groups, only move characters between a group's opener and its body. The total stays the
same unless a count directly follows the opener, which `re` refuses ("nothing to repeat"). Then
the fault reads the count as covering an opener character, so the size goes up, never down.

**Fuzz evidence.** I compared 54,787 re-compilable random patterns (tokens: every group
opener, flags, comments, (?x), counts) against copies of the scanner with each fault planted.
No fault lowered any size. 29,234 re-compilable patterns showed a difference only for rules that
are wholly a verbose comment (for example `(?x)#(?P<nm>{300}`). There the reading without (?x)
scans the comment's text, and the fault raised the size.

**How the tests catch them.** The new within forms are exactly such rules: an accepted rule
that is wholly a verbose comment. The faults push it over the cap. So these tests guard the
scan against refusing rules wrongly. X1 is different: it does lower the size, and
`\U0001F600{1638}` catches it.

## Planted faults

Scratch worktree under the scratchpad (`git worktree add --detach`, at `70a24f8`, which does not
touch my files), with my four files copied in. A script planted one fault at a time, asserted
the old text occurred once, and restored and checked the file after each run. Command:
`PYTHONPATH=<worktree>/src:<worktree> timeout 300 <venv python> -m pytest -n 0 -p no:cacheprovider -q --tb=no -W ignore::FutureWarning -m "not slow" <test file>`.
Baselines: TK 49 passed, 2 deselected; TM 37 passed, 1 deselected. The table is the final run
on the final files. Afterwards `diff -q` showed the worktree's files matched the tree's, and the
worktree was removed (`git worktree remove --force`, exit 0).

| Fault | Change | Result |
|---|---|---|
| X1 | `_ESCAPE_DIGITS["U"] = (8,` to `(2,` | 2 failed: size-cap, never-compiled |
| X3 | the named or conditional group's opener `end` to `i + 1` | 2 failed: engine, size-cap |
| X4 | the scoped-flag group's opener `end = flags.end()` to `end = i + 1` | 2 failed: engine, size-cap |
| J1a | span cap off (both lines) | 2 failed: never-compiled, span |
| J1b | `re.compile` runs whatever the span | 1 failed: span (the guarded `re.compile`) |
| J1c | `>` to `>=` (and `<=` to `<`) | 1 failed: span (the at-cap form) |
| J1d | the part above U+FFFF not counted | 2 failed |
| J1e | the part above U+FFFF counted in full | 1 failed: span (the 180 ranges above U+FFFF, kept) |
| J1f | only top-level classes counted | 2 failed (the class inside a capturing group) |
| J1g | only the last range counted (`span =`) | 2 failed |
| J2a | depth cap off | 2 failed: never-compiled, nesting |
| J2b | `>` to `>=` | 1 failed: nesting (the 32-deep forms) |
| J2c | depth from the reading without (?x) only | 2 failed (the verbose comment that hides 20 `)`) |
| J2d | depth not tracked | 2 failed |
| J2e | metadata: `RecursionError` not caught | TM: 1 failed (the new metadata test) |

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the four files | `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the four files | `4 files already formatted`, exit 0 |
| `uv run pytest --suite config --suite pipeline` (3.13.18) | exit 0, **2134 passed**, 12 warnings (the existing `[a-z--[aeiou]]` `FutureWarning`) |
| `uv run pytest -n 0 ... tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` (slow tests included) | exit 0, 89 passed |
| `uv run --isolated --python 3.12 pytest tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` | exit 0, 89 passed (Python 3.12.16) |
| `--durations` on the fast tests | each new test under 0.10 s |
| `uv run pytest tests/docs/test_publishable.py -n 0` | exit 0, 167 passed (run after this report was written) |

Other agents are working in the same tree, so I ran these suites and not the whole tree.

## Deviations and assumptions

1. **The span is read from `re`'s parse.** The audit and the review's option (a) say so. That
   parse is the input `re.compile` walks, so a parser merge cannot hide anything from it. The
   size, by contrast, is still read from the text.
2. **The span cap does not count literals or categories.** Each costs `re.compile` one step.
   The fixed per-class cost (about 40 µs under (?i)) is not capped. It is measured above and is
   bounded by the length cap.
3. **The nesting cap counts groups in both readings and keeps the larger.** That is
   conservative: a verbose comment holding parentheses can raise the reading without (?x). A
   rule whose comment holds more than 32 unmatched `(` is refused, though `regex` would not
   recurse on it. No such rule is honest.
4. **The `RecursionError` clause of the first `except` in the validator has no real form left.**
   The nesting cap refuses deep rules before `re.compile`. The clause is kept as a backstop.
   FB-U15g's fault R6 (that clause removed) has no test now. The `"(" * 1000` line of the
   do-not-compile test is now refused by the nesting cap, and its comment says so.
5. **The refusal order changed for some invalid rules.** A rule nested more than 32 deep, or
   with ranges over the span cap, is refused for that reason even if `re` would not compile it.
6. **Equivalent faults.** X3 and X4 are caught only through over-counting (J3, above).

## Draft spec 03 wording (spec pass 2; I did not edit `docs/specs/`)

**Regex limits, added after the length limit (0) and before the size limit (0a):**

> 0b. Its groups nest at most 32 `[CAL]` deep, read from the text before the regex is parsed: a
> comment, a class or an escaped parenthesis opens no group. (The parsers recurse once or more
> per level, so a deeper rule would compile or not by the caller's stack.)
>
> 0c. Its character class ranges cover at most 262,144 `[CAL]` code points together: each range
> counts the code points it covers up to U+FFFF, and one for all it covers above. This is read
> from the parse before `re.compile`, which walks each such code point.

**The order paragraph, amended:** "... its length, its nesting, its class-range span, `re`
compiles it, its size, ..."

**Refusal table, new rows:**
- `list of tables whose regex nests groups at most 32 deep; use a glob rule instead`
- `list of tables whose regex's character class ranges cover at most 262144 characters together (a range counting each character it covers up to U+FFFF and one for all it covers above); use a glob rule or narrower ranges instead`

**Metadata step, the path-rule errors sentence:** "... a regex or template the `regex` library
refuses, a template naming a group the regex lacks, or a regex nested deeper than the stack
lets the library parse, is counted `scope_rule`; the document goes on."

## Proposed CH row (for spec pass 2)

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-ingestion.md` | Path-rule regex limits gain the nesting cap (32 `[CAL]`) and the class-range span cap (262,144 `[CAL]`), both before `re.compile`; a `RecursionError` at matching counts `scope_rule` | U15-J1, U15-J2, FB-U15i (`docs/plans/reviews/m1-p2-u15.md`); owner, 2026-12-21 |

No plan, spec or kickoff text was changed by this batch.

## Open for the coordinator

- Confirm `_SPAN_CAP` (262,144) and `_DEPTH_CAP` (32).
- The fixed per-class `re.compile` cost (deviation 2): up to about 40 ms per 4 KB rule here.
  Validation of such a rule takes up to about 67 ms with the other checks. This is bounded by
  the length cap. If a re-review counts it as unbounded cost, the audit's rule moves regex path
  rules to a later milestone. A cap on classes per rule would be the small fix.

## Not completed

Nothing in the brief is left open.
