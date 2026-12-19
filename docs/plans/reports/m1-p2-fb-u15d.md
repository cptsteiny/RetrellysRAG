# M1 P2 fix batch FB-U15d

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; sources: review U15 (`docs/plans/reviews/m1-p2-u15.md`),
the FB-U15 report and its FB-U15b and FB-U15c sections, and the spec review
`docs/specs/reviews/p2-spec03-rewrite-1-review.md` (F4, F8, F14, F15 and its audit).

**Result.** Items 2, 3 and 4 are done. Item 1 is done as the brief states it (the allow-list),
but **the invariant does not hold**: under the allow-list and the three existing limits, a wide
fixed-width or class match after an unbounded repeat still takes 0.4 to 2.3 s on a
4,096-character path. Fixing that needs a fourth limit, a design choice with trade-offs, so I
did not invent one. The forms are pinned by a known-limit test, and the options are under
**Open: the invariant** below.

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| 1. Path-rule regex allow-list (SEC-065, ING-181; owner, 2026-12-18) | `_PATH_REGEX_OPS` in `config/keys_ingest.py` lists the parse nodes a path-rule regex may hold, and `_refused_feature` walks the whole `re._parser` tree (through `_nodes`, the walk the other limits use) and refuses any node not on the list. Allowed: `LITERAL`, `NOT_LITERAL`, `ANY`, `IN` (classes and `\d \w \s` and their negations), `AT` (`^ $ \A \Z \b \B`), `SUBPATTERN` (capturing, non-capturing, named, scoped flags), `BRANCH`, `MAX_REPEAT`, `MIN_REPEAT`. Refused, each by name: backreference (`GROUPREF`), lookahead or lookbehind (`ASSERT`, `ASSERT_NOT`, and `FAILURE` for `(?!)`), conditional (`GROUPREF_EXISTS`), atomic group, possessive repeat. Any other node is refused as "feature outside that list" | `test_scope_path_rules_refuse_features_outside_the_allow_list__ING_181__SEC_065`, `test_scope_path_rules_check_is_an_allow_list__ING_181__SEC_065`, `test_plain_path_rule_regexes_search_a_long_path_within_the_bound__ING_181__SEC_065`, `test_known_limit_wide_match_after_a_varying_repeat_passes__ING_181__SEC_065` |
| 2. F15: root tags are not manual tags | `metadata._tags` counted the call's tags and the root's tags as manual, so a tag removed from the root came back at every later version. Now only the call's tags are manual, as they stand after the cap of 50. Root tags still take their place in `tags` (after the call's, before the rule tags) and are read from `ctx.root_tags` at each version. "An `ingest` call's tags replace the stored manual tags" is the caller's job: `MetadataContext.call_tags` gets the call's tags, or the stored manual tags when the call gives none. No caller in `src/` builds a `MetadataContext` yet (Task 27). The docstrings say so | `test_root_tags_are_not_kept_as_manual_tags__ING_183`; `test_manual_tags_kept_apart_from_recomputed_ones__ING_183` (changed) |
| 3. F14 (1): two-digit year at the year edge | **What the code did:** ingested 2026-12-16, `12/31/26` gave **1926-12-31** (also `12/17/26` and `31.12.26`). `dateparser`'s `PREFER_DATES_FROM = 'past'` compares the date, not the year. **Fixed:** a numeric date with a two-digit year (`_TWO_DIGIT_YEAR_RE`, the form `_STATED_YEAR_RE` already admits) that `dateparser` reads into year Y, with Y + 100 at or before the ingestion year (UTC), moves forward 100 years. So the year is the latest year ending in those digits that is not later than the ingestion year: `12/31/26` is 2026-12-31 (confidence 0.1 by ING-161, since it is more than a day after ingestion), `01/01/27` is 1927-01-01, and `12/31/26` read in 2027 is 2026. A 29 February whose year, 100 years on, is no leap year gives no date and counts as `date_unparsed` (`02/29/00` ingested in 2100); `02/29/24` ingested in 2024 is 2024-02-29 | `test_two_digit_year_is_the_latest_not_after_the_ingestion_year__ING_160` |
| 4. F4: golden bytes for `1e16` and `0.00001` | They were missing. Added a parametrized golden-vector test over the processing array (`model/ids.canonical_json` through `ingest/fingerprint.processing_array`): `1e16` and the integer `10**16` are written `1e+16`, `0.00001` is written `1e-05`, and just inside the edges `0.0001` and `9999999999999998.0` are positional. Each row pins the bytes against the spec-shaped JSON text and the SHA-256 of that text. No code change was needed | `test_golden_vectors_of_configured_floats_at_the_exponent_edges__ING_045__MST_126` (5 cases) |

### The refusal text (item 1, for the spec pass)

`CFG_VALUE_INVALID`, `detail.expected`:

`list of tables whose regex has no <feature>: a path-rule regex holds only literal characters, character classes, anchors, groups, alternation and repeats; use a glob rule instead`

`<feature>` is one of:

- `backreference (\1 or (?P=name))`
- `lookahead or lookbehind ((?=, (?!, (?<= or (?<!)`
- `conditional ((?(1)yes|no))`
- `atomic group ((?>...))`
- `possessive repeat (*+, ++, ?+ or {m,n}+)`
- `feature outside that list` (a node neither allowed nor named)

The limits are checked in this order: compiles, SEC-065, at most one varying repeat, at most 4
ways, allow-list. The first one broken is named. That order keeps every existing refusal
message unchanged: for example, `(?=.*draft).*\.md` is still refused with the count message.

### Choices made under the brief ("decide and state")

- **Inline flags are kept.** `(?i)`, `(?x)`, `(?s)`, `(?a)` and scoped `(?i:...)` change which
  characters match, not how a search backtracks. Global flags are no node in the parse.
  `(?i).*(?:A|AA|AAA|AAAA)!` measured 0.14 s, the same as without the flag.
- **Atomic groups and possessive repeats are refused.** Python 3.12 and 3.13 (both supported)
  parse them. They cut backtracking rather than add it, so cost is not the reason. They are
  refused so that the accepted set is plain syntax, the same on both versions and in the spec.
  `(?>a*)b`, `a*+b` and `(?:x[^/]++)` are in the refused list.
- `(?!)` parses to `FAILURE`, not `ASSERT_NOT`, so it is named as a lookaround.

## Open: the invariant (item 1)

The brief's invariant is "a path-rule regex that passes the check costs at most a bounded time
per path". It does not hold under the allow-list plus the three limits. A search of a regex
whose one repeat can run the whole path (`.*`, `[^/]*`, `.{0,4096}`, greedy or lazy) tries
what follows the repeat at every start and at every place the repeat can stop. That costs time
quadratic in the path times the work of one try. One try costs the ways (at most 4) times the
fixed width after the repeat, and a class repeat inside a branch costs about four times a
literal one. The existing limits bound the ways but not the width:

| Accepted form | Time at 4,096 chars |
|---|---|
| `.*(?:.{1000}\|.{999}\|.{998}\|.{997})!` | 2.3 to 2.5 s |
| `.*(?:\w{62}\|\w{61}\|\w{60}\|\w{59})!` | 2.3 s |
| `[^/]*(?:[a-z]{62}\|[a-z]{61}\|[a-z]{60}\|[a-z]{59})!` | 2.3 s |
| `.*(?:a{256}\|a{255}\|a{254}\|a{253})!` | 1.5 to 1.7 s |
| `.*(?:.{64}){16}!` | 1.4 s |
| `.*(?:\w{4}\|\w{3})(?:\w{4}\|\w{3})!` | 0.53 s (no wide repeat at all: four class-repeat tries per step) |
| `.*(?:\w{8}\|\w{7}\|\w{6}\|\w{5})!` | 0.47 s |

The last two also show that the U15-R4 comment's "worst accepted regex ... 0.26 s" was too
low even before width is counted. I reworded that comment to "short branches". Fixed-width
forms with no long varying repeat are cheap: `(?:\w{4000}|\w{3000}|\w{2000}|b).*!` 0.01 s,
`(?:a{3}){100}.*!` 0.006 s. A start anchor makes even the slow shapes cheap:
`^.*(?:aa|a)(?:aa|a)$` 0.000 s.

Options for the owner (coordinator to bring them; a fourth limit is a design choice):

| Option | What | Cost |
|---|---|---|
| A (recommended) | A **work limit** on the part after the varying repeat when that repeat can run past 64 `[CAL]` characters: alternation ways times the widest fixed match after it, at most 16 `[CAL]` | Refuses only the shapes above. At 4 ways that leaves 4 characters per way, so `.*(?:aa\|a)(?:aa\|a)!` (ways 4, width 4) passes. Class-repeat branches (`\w{4}` at 4 ways) are still 0.5 s; holding them needs a lower value or counting class repeats as heavier |
| B | A plain **width cap**: the widest match of the whole regex, counting the varying repeat's body once, at most 32 `[CAL]` characters | Simple to state. Refuses `objects/[0-9a-f]{64}/` (sha256 directories) and long literal prefixes, which are cheap |
| C | **Accept the gap** and bound time elsewhere: run path rules under the per-document time budget (ING-094), or measure the timing test at a realistic path length (1,024 chars costs about 1/16 of 4,096) | No new limit. The invariant becomes "bounded by the job budget", not "by the check" |

Until one is chosen, `test_known_limit_wide_match_after_a_varying_repeat_passes__ING_181__SEC_065`
pins the forms as accepted. A limit that refuses them fails that test, and the forms then move
to a refused list and the timing test. The `_scope_rules_problem` docstring names the gap.

### Regex forms tried, with times

Development machine (macOS, Python 3.13). Each time is the longest search over the four
adversarial 4,096-character paths of the timing tests (`docs/` + a run of `a`, `a/` repeated,
`docs/` + `1.` repeated + `x`, `ab` repeated). "Acc" means accepted at HEAD, before this batch.

| Form | Time | At HEAD | Now |
|---|---|---|---|
| `(.+)\1x` | 1.55 to 1.63 s | acc | refused, backreference |
| `(.*)\1x` | 1.57 to 1.61 s | acc | refused, backreference |
| `(.+)\1` | 0.001 s | acc | refused |
| `(?P<p>[^/]+)/(?P=p)/` | 0.027 s | acc | refused |
| `(?=.*(?:aa\|a)(?:aa\|a)!)` | 0.158 s | acc | refused, lookaround |
| `(?=.*draft)` | 0.004 s | acc | refused |
| `a*+b`, `(?>a*)b` | 0.002 s | acc | refused |
| `(x)?(?(1)ab\|cd)(?(1)ef\|gh)(?(1)ij\|kl)` | 0.000 s | acc | refused, conditional |
| `.*.{4000}!` | 0.003 s | acc | acc |
| `.*.{1000}!` | 0.59 s | acc | acc |
| `.*.{256}!` | 0.24 s | acc | acc |
| `.*.{100}!` | 0.10 to 0.11 s | acc | acc, timed |
| `.*a{63}!` | 0.13 s | acc | acc |
| `.*\w{30}!` | 0.27 to 0.28 s | acc | acc, timed |
| `.*[a-z]{30}(?:x\|y)!` | 0.37 s | acc | acc |
| `.*(?:[a-z]{30}\|b)!` | 0.34 to 0.39 s | acc | acc, known limit |
| `.*(?:.{1000}\|.{999}\|.{998}\|.{997})!` | 2.3 to 2.5 s | acc | acc, known limit |
| `.*(?:.{256}\|.{255}\|.{254}\|.{253})!` | 1.08 s | acc | acc |
| `.*?(?:.{256}\|.{255}\|.{254}\|.{253})!` | 0.92 s | acc | acc |
| `.{0,4096}(?:.{256}\|.{255}\|.{254}\|.{253})!` | 0.88 s | acc | acc |
| `.*(?:.{128}\|.{127}\|.{126}\|.{125})!` | 0.70 s | acc | acc |
| `.*(?:.{128}\|.{127})(?:.{128}\|.{127})!` | 0.88 s | acc | acc |
| `(?:.{128}\|.{127})(?:.{128}\|.{127}).*!` | 0.013 s | acc | acc |
| `.*(?:.{100}\|.{99}\|.{98}\|.{97})!` | 0.54 s | acc | acc |
| `.*(?:.{64}\|.{63}\|.{62}\|.{61})!` | 0.44 s | acc | acc |
| `.*(?:.{62}\|.{61}\|.{60}\|.{59})!` | 0.42 s | acc | acc, known limit |
| `.*(?:.{62}\|.{61}\|.{60}\|.{59})(?:x\|y)!` | 0.47 s | acc | acc |
| `.*(?:.{64}){4}!` | 0.48 s | acc | acc |
| `.*(?:.{64}){16}!` | 1.38 to 1.44 s | acc | acc, known limit |
| `(?:.{64}){64}!` | 0.000 s | acc | acc |
| `(?:.{256})*!`, `(?:.{256})+!` | 0.001 to 0.002 s | acc | acc |
| `.*(?:a{256}\|a{255}\|a{254}\|a{253})!` | 1.49 to 1.69 s | acc | acc, known limit |
| `.*(?:a{62}\|a{61}\|a{60}\|a{59})!` | 0.58 s | acc | acc |
| `.*?(?:a{62}\|a{61}\|a{60}\|a{59})!` | 0.65 s | acc | acc |
| `.{0,4096}(?:a{62}\|a{61}\|a{60}\|a{59})!` | 0.64 s | acc | acc |
| `.*(?:a{62}\|a{61}\|a{60}\|a{59})$` | 0.17 s | acc | acc |
| `(?:a{62}\|a{61}\|a{60}\|a{59}).*!` | 0.015 s | acc | acc |
| `(?:a{31}\|a{30}).*(?:a{30}\|a{29})!` | 0.43 s | acc | acc |
| `.*(?:a{31}\|a{30})(?:a{30}\|a{29})!` | 0.68 s | acc | acc |
| `.*(?:(?:a\|b){31}\|a{30})(?:a{30}\|a{29})!` | 0.92 s | acc | acc |
| `.*(?:(?:aa\|a){1}a{60}\|a{61})!` | 0.61 s | acc | acc |
| `.*(?:a{30}\|a{29}\|a{28}\|a{27})!` | 0.42 s | acc | acc |
| `.*(?:\w{62}\|\w{61}\|\w{60}\|\w{59})!` | 2.26 to 2.28 s | acc | acc, known limit |
| `\w*(?:\w{62}\|\w{61}\|\w{60}\|\w{59})!` | 2.24 s | acc | acc |
| `(?i).*(?:A{62}\|A{61}\|A{60}\|A{59})!` | 2.33 s | acc | acc |
| `[^/]*(?:[a-z]{62}\|[a-z]{61}\|[a-z]{60}\|[a-z]{59})!` | 2.09 to 2.31 s | acc | acc, known limit |
| `[^/]*(?:[a-z]{256}\|...\|[a-z]{253})!` | 1.68 s at 2,048 chars | acc | acc |
| `[^/]*(?:[a-z]{8}\|[a-z]{7}\|[a-z]{6}\|[a-z]{5})!` | 0.48 s | acc | acc |
| `.*\b(?:\w{256}\|\w{255}\|\w{254}\|\w{253})\b!` | 0.25 s | acc | acc |
| `.*(?:\w{16}\|\w{15})!` | 0.39 s | acc | acc |
| `.*(?:\w{8}\|\w{7}\|\w{6}\|\w{5})!` | 0.46 to 0.47 s | acc | acc, known limit |
| `.*(?:\w{4}\|\w{3})(?:\w{4}\|\w{3})!` | 0.53 to 0.55 s | acc | acc, known limit |
| `(?:\w{4000}\|\w{3000}\|\w{2000}\|b)!` | 0.007 s | acc | acc |
| `(?:\w{4000}\|\w{3000}\|\w{2000}\|\w{1000})(?:x\|b)!` | 0.010 s | acc | acc |
| `(?:[a-z/]{4000}\|[a-z/]{3000}\|[a-z/]{2000}\|b)!` | 0.012 s | acc | acc |
| `(?:a{4000}\|a{3000}\|a{2000}\|b)!` | 0.002 s | acc | acc |
| `(?:\w{1000}\|b)(?:\w{1000}\|b)!` | 0.006 s | acc | acc |
| `(?:(?:\w{64}){64}\|b)!` | 0.009 s | acc | acc |
| `(?:\w{500}){8}!` | 0.000 s | acc | acc |
| `(?:\w{4000}\|\w{3000}\|\w{2000}\|b).*!` | 0.009 to 0.011 s | acc | acc, timed |
| `(?:a{3}){100}.*!` | 0.006 s | acc | acc, timed |
| `(?:[a-z]{64}\|[a-z]{63}\|[a-z]{62}\|[a-z]{61})!` | 0.001 s | acc | acc |
| `.*(?:a\|aa\|aaa\|aaaa)!` | 0.13 s | acc | acc, timed |
| `.*(?:aa\|a)(?:aa\|a)!` | 0.16 s | acc | acc, timed |
| `^.*(?:aa\|a)(?:aa\|a)$` | 0.000 s | acc | acc, timed |
| `\b.*\b(?:aa\|a)(?:aa\|a)\b!` | 0.047 s | acc | acc, timed |
| `.*?(?:.\|..\|...\|....)!` | 0.13 to 0.14 s | acc | acc, timed |
| `.*\B(?:a\B\|aa\B)\B(?:a\|aa)!` | 0.23 s | acc | acc, timed |
| `(?i).*(?:A\|AA\|AAA\|AAAA)!` | 0.13 to 0.14 s | acc | acc, timed |
| `[^/]*(?:ab\|a)(?:b\|ab)!` | 0.074 s | acc | acc, timed |

The other refused forms of `_REFUSED_FEATURES` each search in under 0.003 s; they are refused
for their feature, not their time. The timed list's slowest form is `.*\w{30}!` at 0.27 s,
which leaves room under the 1 s bound for a runner twice as slow. Forms over 0.3 s went to the
known-limit list.

## Files changed

- `src/retrellysrag/config/keys_ingest.py`: `_PATH_REGEX_OPS`, `_PATH_REGEX_FEATURES`,
  `_feature_expected`, `_refused_feature`, the fifth check in `_scope_rules_problem`, and its
  docstring (the invariant stated as intended, the known limit named). The `_ALTERNATION_LIMIT`
  comment is reworded.
- `src/retrellysrag/ingest/metadata.py`: `_tags` (manual is the call's tags only), `_Dates`
  (two-digit year by year, the 29 February guard), `_TWO_DIGIT_YEAR_RE`, `import calendar`,
  and the docstrings of the module, `MetadataContext.call_tags` and `Metadata.manual_tags`.
- `tests/config/test_keys_ingest.py`: new lists `_REFUSED_FEATURES` (21 forms),
  `_PLAIN_FEATURES` (16), `_TIMED_ACCEPTED` (12) and `_WIDE_AFTER_A_VARYING_REPEAT` (9), and
  four new tests. Changed lists: `(?=.*draft)`, `a*+b`, `(?P<p>[^/]+)/(?P=p)/` and
  `(?=.*(?:aa|a)(?:aa|a)!)` moved from `_AT_MOST_ONE_VARYING`, and the conditional form moved
  from `_AT_THE_ALTERNATION_CAP`, all to `_REFUSED_FEATURES`.
- `tests/ingest/test_metadata.py`: two new tests. `test_manual_tags_kept_apart_from_recomputed_ones__ING_183`
  changed: it now expects `manual_tags == ("q3", "budget")`, and the later version passes the
  root tag as `root_tags`.
- `tests/ingest/test_fingerprint.py`: `EXPONENT_FLOATS` and one parametrized test.

## Requirement IDs covered by passing tests

SEC-065 and ING-181 (allow-list; known limit pinned), ING-183 (manual and root tags),
ING-160 (two-digit year), ING-045 and MST-126 (float bytes at the exponent edges).

## Red runs (step 1)

The new test files were copied into a scratch worktree at HEAD (1bfef1d's tree, af8ef1e) and
run there:

```
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_features_outside_the_allow_list__ING_181__SEC_065
    Failed: DID NOT RAISE RagError          (first form, (.+)\1x, accepted)
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_check_is_an_allow_list__ING_181__SEC_065
    AttributeError: module 'retrellysrag.config.keys_ingest' has no attribute '_PATH_REGEX_OPS'
FAILED tests/config/test_keys_ingest.py::test_plain_path_rule_regexes_search_a_long_path_within_the_bound__ING_181__SEC_065
    AssertionError: ('(.+)\\1x', 3941, 1.3737387500004843)
FAILED tests/ingest/test_metadata.py::test_two_digit_year_is_the_latest_not_after_the_ingestion_year__ING_160
    {'12/31/26': '1926-12-31'} != {'12/31/26': '2026-12-31'}
    {'12/17/26': '1926-12-17'} != {'12/17/26': '2026-12-17'}
    {'31.12.26': '1926-12-31'} != {'31.12.26': '2026-12-31'}
FAILED tests/ingest/test_metadata.py::test_manual_tags_kept_apart_from_recomputed_ones__ING_183
    assert ('q3', 'budget', 'team') == ('q3', 'budget')
FAILED tests/ingest/test_metadata.py::test_root_tags_are_not_kept_as_manual_tags__ING_183
    assert ('q3', 'team') == ('q3',)
6 failed, 6 passed, 76 deselected
```

The allow-list's behaviour is red twice: the refusal test does not raise, and the timing test
fails on `(.+)\1x` at 3,941 characters (1.37 s). The second test's `AttributeError` shows only
that the API is new; its behaviour is shown by fault F3 below. The 29 February clause was added
after the first red run, and fault F8 shows it. The float golden test and the known-limit test
pass at HEAD, as expected: no code changed for F4, and the known limit is a fact about HEAD too.
Faults F9, F10 and F1 to F3 show their power.

## Guards and branches

| Guard | Test | Mutant it fails on |
|---|---|---|
| Allow-list check in `_scope_rules_problem` (`if feature is not None`) | refusal, allow-list and timing tests | F1 |
| Allowed set excludes backreferences | refusal and timing tests | F2 |
| Allow-list, not deny-list (`name not in _PATH_REGEX_OPS`) | `test_scope_path_rules_check_is_an_allow_list__...` | F3 |
| Manual tags are the call's only | both ING-183 tests | F6 |
| Two-digit year compared by year (`<=`) | two-digit-year test | F7 |
| 29 February in a non-leap year gives no date (no `ValueError`) | two-digit-year test | F8 |

## Planted faults

Run in the scratch worktree with this batch's `keys_ingest.py` and `metadata.py` copied in. Each
fault was one change to `src/`, restored after its run. Command per fault:
`timeout 600 uv run pytest -n 0 -p no:cacheprovider -q --tb=no <test file>`.

| Fault | File | Result |
|---|---|---|
| F1 `if feature is not None:` to `if False:` | keys_ingest | 3 failed (refusal, allow-list, timing), 36 passed |
| F2 `"GROUPREF"` added to `_PATH_REGEX_OPS` | keys_ingest | 2 failed (refusal, timing), 37 passed |
| F3 `if name not in _PATH_REGEX_OPS` to `if name in _PATH_REGEX_FEATURES` | keys_ingest | 1 failed (`..._check_is_an_allow_list_...`), 38 passed |
| F4 `_VARYING_LIMIT = 2` (for the changed `_AT_MOST_ONE_VARYING` and the existing timing test) | keys_ingest | 2 failed (`..._refuse_more_than_one_varying_repeat_...`, `test_accepted_path_rule_regexes_search_a_long_path_quickly_...`), 37 passed |
| F5 `_ALTERNATION_LIMIT = 8` (for the changed `_AT_THE_ALTERNATION_CAP`) | keys_ingest | 1 failed (`..._refuse_alternation_product_over_the_cap_...`), 38 passed |
| F6 manual is `position < len(call_tags) + len(root_tags)` | metadata | 2 failed (both ING-183 tests), 26 passed |
| F7 `when.year + 100 <= self._year` to `<` | metadata | 1 failed (two-digit year), 27 passed |
| F8 29 February guard removed | metadata | 1 failed (two-digit year: `ValueError`), 27 passed |
| F9 `number = round(float(value), 4)` | fingerprint | 1 failed (`[1e-05-...]`), 20 passed |
| F10 `number = float(value) if abs(float(value)) < 1e16 else int(value)` | fingerprint | 3 failed (`[1e+16-...]`, `[10000000000000000-...]`, and the existing `test_option_values_are_read_from_the_settings_in_their_json_type__MST_126`), 18 passed |

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/config/test_keys_ingest.py tests/ingest/test_metadata.py tests/ingest/test_fingerprint.py` | 88 passed |
| `uv run --isolated --python 3.12 pytest -q -n 0` (the same three files) | 88 passed |
| `uv run pytest --suite config --suite pipeline -q` | 1766 passed |
| `uv run pytest -q` (full parallel run, Python 3.13) | 3748 passed |
| `uv run pytest --serial -q` | 10 passed, 3751 deselected |
| `uv run ruff check` | All checks passed! |
| `uv run ruff format --check` | 375 files already formatted |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed (run after this report was written) |

New tests' timing: the timing test takes 2.8 s and is marked `slow`. Its bound is the existing
`_SEARCH_BOUND_S = 1.0`, not under 1 s, so it is not `serial`, the same as the existing timing
test. The other new tests are under 0.1 s.

## Deviations and assumptions

1. **The invariant is not met** (see **Open: the invariant**). The brief says "fix against the
   invariant". The owner's choice says "the existing limits bound the rest", and the
   measurements show they do not. A fourth limit is a new design choice (CLAUDE.md rule 4), so I
   report it with options rather than add one.
2. The allow-list is checked after the existing limits, so their messages for a regex that
   breaks two limits are unchanged.
3. F15: I read "an `ingest` call's tags replace the stored manual tags" as the caller's rule,
   since `MetadataContext.call_tags` already carries either set. The extraction side is the
   only code that exists. Task 27, when it builds the context, must pass the call's tags when
   there are any, else the stored ones. Nothing in `src/` does that yet, so no test of the
   replacement through a caller is possible now.
4. F14: "ingestion year" is the UTC year of `ctx.ingested_at`, since `RELATIVE_BASE` is UTC
   too. Only the all-numeric two-digit form (`\d{1,2}[-/.]\d{1,2}[-/.]\d{2}`, the one the year
   check admits) is moved. Other forms state a four-digit year.
5. F4 needed no code change. The new test adds bytes golden checks only. The SHA-256 values
   are of the spec-shaped text `processing_json(...)`, checked against the code's output.
6. Shared scratchpad: my first probe script was written as `probe.py` at the top of the
   session scratchpad, which may have overwritten another batch's scratch file of that name. My
   files now live under the scratchpad's `fbu15d` folder. The scratch worktree
   `wt-fbu15d` was removed.

## Proposed CH rows

I changed no plan, spec or kickoff. For spec pass 2 (spec 03), the text to write from this
batch:

- **The regex limit:** replace the cost sentence with the allow-list, the refusal text above,
  and "inline flags allowed; atomic groups and possessive repeats refused". State the open
  width limit as an Open point until the owner chooses.
- **ING-160:** "a two-digit year is the latest year ending in those digits that is not later
  than the ingestion year (UTC); a 29 February that year does not have gives no date".
- **ING-183:** "Manual tags are the call's tags as they stand after the cap. At the next version
  they are given back as the call's tags unless the version comes from an `ingest` call with
  tags, whose tags replace them. Root tags are read from the root at each version and are not
  stored as manual tags."
- **Section 4:** F4's exact float form (Python `repr`), with the golden bytes `1e+16` and
  `1e-05` now tested.

## Not completed

The invariant of item 1 for wide matches after a varying repeat (above), pending the owner's
choice of a fourth limit.
