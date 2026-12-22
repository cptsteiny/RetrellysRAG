# M1 P2 fix batch FB-U15j: regex path rules leave M1

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`. Source: U15-K1 and K2, and the audit of the
re-review of FB-U15i (`docs/plans/reviews/m1-p2-u15.md`), which applies the owner's decision of
2026-12-21. Kickoff item U15-D1. Requirement: ING-181, with CFG-110 and CFG-123. Nothing was
committed.

**Result.**
- **At write and at load.** The registry refuses an `ingest.scope.path_rules` entry that holds
  a `regex` field, as an invalid value, with the text the brief gives. The check is the first
  test on each entry, so no regex text reaches `re` or `regex`.
- **In the metadata step.** A rule with a `regex` field is skipped and counted as `scope_rule`.
  Its regex is never compiled and its value never expanded, even when its glob matches.
- **Glob rules.** They work as before, and their `value` is used as written.
- **The old regex checks and matching code are removed** (decision below).
- **Tests and faults.** Five planted faults each fail a test. The suites pass on 3.13 and 3.12.

## Decision: remove the regex checks and matching code (not keep them for M2)

I removed them from `keys_ingest.py` and from `metadata.py`, with their tests. Reasons:

1. **The design is what failed.** U15-K1 shows the checks' approach (`re`'s parse standing in
   for the engine that matches) breaks on a tokenizer difference between the two engines, and
   U15-K2 shows the template was never checked. The review's options for M2 change the design:
   refuse (?x), check the template, cap the hint. Keeping about 760 lines that are known to
   accept unsafe rules invites a patch in M2 rather than a fresh pass against the exit test.
2. **Kept code would be dead code in the shipped tree.** It would be unreachable from config
   and from the metadata step, and its tests would have to call internal functions instead of
   the registry. Such tests pass whatever a user can reach, so they show nothing about M1.
3. **Nothing is lost for M2.** The removed code and its tests are at commit `b99a806` (the HEAD
   this batch started from), and the review file lists each finding (U15-R1 to U15-K2) as an M2
   regression case.

What I kept:

- **`Metadata.warnings`** (always `()` now). The plan's interface block lists it (CH-130), and
  the kickoff's Task 27 row says to store it. Removing it would change the plan's interface,
  which is not my file to edit.
- **`scope_rule` counting** of skipped rules.

What I removed:

- **From `keys_ingest.py`:** `_SCOPE_REGEX_EXPECTED` through `_scope_rules_problem`'s regex
  branch. That covers the length, nesting, span and size caps, the text scan, the work limit,
  the allow-list, the engine scan, the empty-group check and the final `regex.compile`.
- **From `metadata.py`:** `PATH_RULE_BUDGET_S` (and its `__all__` entry), `_clock`,
  `_KEPT_BYTES`, `_KeptRules`, `_kept`, `_compiled`, `_search` and `_Budget`, plus the
  `scope_rule_timeout` warning and its count.

**The `regex` dependency.** No module under `src/` imports `regex` now, and neither module's
own import is left. The tests import it only to stub it. `dateparser` requires `regex`
(`uv pip show dateparser`: "Requires: python-dateutil, pytz, regex, tzlocal"), so the package
stays installed whatever `pyproject.toml` says. The direct entry in `pyproject.toml` (line 33,
commented "Path-rule regexes are matched with it, under a time budget (ING-181; D-115 for its
licence)") no longer describes a use. Whether to drop the direct entry until M2, or keep it with
the comment changed, is the coordinator's call. I did not change `pyproject.toml` or the lock.

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| 1. Refuse a `regex` field at write and load | In `_scope_rules_problem`, right after the entry is known to be a table: `if "regex" in entry: return _SCOPE_NO_REGEX_EXPECTED`. That text is `list of tables whose only fields are glob, key and value, each text; regex rules are not available in this release`. The registry raises `CFG_VALUE_INVALID` with it at write. At load, the layer's list is ignored (CFG-110). The field set is now `glob`, `key`, `value`, and other fields get `list of tables whose only fields are glob, key and value, each text` | `test_scope_path_rules_refuse_regex_rules__ING_181__CFG_123`: every form, on both layers, alone and among glob entries. `re.compile`, `re._parser.parse` and `regex.compile` are replaced by stubs that fail the test when given a rule's regex. The test also checks for no echo. `test_scope_path_rules_with_a_regex_ignored_at_load__ING_181__CFG_110` is parametrized over the same 14 forms, for the user file and the corpus layer |
| 2. Skip in the metadata step | `_path_rule`: `if not isinstance(rule, Mapping) or "regex" in rule: return _skip(failures, "scope_rule")`. This runs before the key, glob or value is read. A glob rule needs a text `glob` and gives its `value` as written | `test_a_regex_rule_is_skipped_never_compiled_or_expanded__ING_181`: nine forms, five with no glob and four with a glob that matches. Stubs on `re.compile` and `regex.compile` fail the test when given a rule's regex. The values would raise, or build a hint 10,000 times the match, if expanded. The test asserts the hints are only the glob rule's, `failures == {"scope_rule": 9}` and `warnings == ()` |
| 3. K1 and K2 forms at write, load and in metadata | K1: `(?x)#\` + newline + `(?R)`, its scoped form, `(?x)#\` + newline + `(?u)(?a)a`, the same with `(?V1)a`, and both flag pairs bare. K2: `\U00110000` and `\g<0>` × 10,000 as values. Also U15-J1's wide-range rule, U15-J2's 330-deep rule, `(`, a non-text `regex`, an honest rule, and a regex beside a glob | the three tests above |
| 3. Glob rules with `value` as written | `C:\docs\v1`, `\g<0>\1`, `\U00110000`, `\`, and `a\nb` (a literal backslash and n), each given exactly | `test_a_glob_rule_value_is_used_as_written__ING_181`; the write test accepts `C:\docs\v1 \g<0> \U00110000`; the load test loads a glob list with `C:\docs` |
| 3. Planted faults, scratch worktree | Below | |
| 4. Draft spec 03 and spec 16 wording | Below | |

## Files changed

- `src/retrellysrag/config/keys_ingest.py`:
  - removed the regex machinery (763 lines), and the unused imports `re`, `typing.Any` and
    `regex`;
  - `_SCOPE_RULE_FIELDS` is now `glob`, `key`, `value`; new `_SCOPE_NO_REGEX_EXPECTED`;
  - `_scope_rules_problem` is rewritten (14 lines).
- `src/retrellysrag/ingest/metadata.py`:
  - removed the regex matching, the budget and the kept store, and the unused imports `sys`,
    `time` and `regex`;
  - `_scope_hints` and `_path_rule` handle glob rules only, and skip and count a regex rule;
  - updated the module docstring;
  - `Metadata.warnings` stays, always empty (comment updated).
- `tests/config/test_keys_ingest.py`:
  - removed every regex-check test and list (U15 rounds), about 1,200 lines;
  - added the two refusal tests and `_REGEX_RULES`;
  - rewrote the not-a-table and unknown-fields tests for glob rules, and the path-rule section
    of `test_pattern_keys_refuse_values_that_do_not_compile__CFG_103`;
  - removed the path-rule clause of `test_pattern_validators_do_not_swallow_unknown_errors__CFG_103`,
    since there is no compile left to raise.
- `tests/ingest/test_metadata.py`:
  - removed the budget, kept-store, `regex` cache, propagate and `RecursionError` tests and their
    helpers;
  - `VERSION_RULE` is now a glob rule;
  - rewrote `test_scope_hint_sources_strongest_wins__ING_181__MST_202` and
    `test_scope_rules_that_cannot_apply_are_counted_not_fatal__ING_181` for glob rules;
  - added the skip test and the as-written test;
  - added the `Callable` import.
- This report.

## Red runs (committed source, new tests in place)

`git diff --quiet HEAD` held for both source files. Commands and output:

`uv run pytest -n 0 -p no:cacheprovider -q --tb=line -W ignore::FutureWarning -m "not slow" tests/config/test_keys_ingest.py tests/ingest/test_metadata.py -k "scope or path_rule or pattern_keys"`

```
E   AssertionError: tags
E   AssertionError: a regex rule reached an engine: 'docs/v(?P<version>[0'
E   AssertionError: assert set() == {('ingest.sco...valid_value')}      (eight load cases)
E   ValueError: ASCII, LOCALE and UNICODE flags are mutually incompatible
E   ValueError: VERSION0 and VERSION1 flags are mutually incompatible
E   ValueError: ASCII and UNICODE flags are incompatible
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_unknown_fields_and_non_text__ING_181
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_regex_rules__ING_181__CFG_123
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_with_a_regex_ignored_at_load__ING_181__CFG_110[0]
... [1] [2] [3] [4] [5] [7] [8] [13]
11 failed, 11 passed, 53 deselected in 0.23s
```

The three `ValueError` lines are U15-K1's flag pairs raising out of a load (CFG-110 broken), as
the review found. The load cases that passed on HEAD (`[6]` `(?V1)a`, `[9]` to `[12]`) are
rules HEAD already refused for other reasons. They now pin the new refusal.

`uv run pytest -n 0 -p no:cacheprovider -q --tb=line -W ignore::FutureWarning tests/ingest/test_metadata.py -k "glob_rule_value or regex_rule_is_skipped or cannot_apply or strongest"`

```
E   AssertionError: a regex rule was compiled: '(?x)#\\\n(?R)'
FAILED tests/ingest/test_metadata.py::test_a_regex_rule_is_skipped_never_compiled_or_expanded__ING_181
1 failed, 3 passed, 25 deselected in 0.08s
```

Three tests passed on HEAD, because they pin behaviour HEAD already had for glob rules: the
value as written, the skip counts, and the order of hint sources. They were rewritten only
because their old forms used regex rules.

## Planted faults

Scratch worktree: `git worktree add --detach <scratchpad>/fb-u15j-wt HEAD` at `b99a806`, with
my four files copied in. A script planted one fault at a time, asserted the old text occurred
once, and restored and checked the file after each run. Command:
`PYTHONPATH=<worktree>/src:<worktree> timeout 300 <venv python> -m pytest -n 0 -p no:cacheprovider -q --tb=no -W ignore::FutureWarning -m "not slow" <test file>`.
Baselines: TK 46 passed; TM 29 passed. Afterwards `diff -q` showed the worktree's files matched
the tree's, and the worktree was removed (`git worktree remove --force`, exit 0).

| Fault | Change | Result |
|---|---|---|
| W1 | the `regex` refusal removed | TK: 1 failed, the write test |
| W2 | the `regex` refusal moved after the fields check | TK: 1 failed, the write test |
| W3 | refused only when the regex is text (`isinstance(entry.get("regex"), str)`) | TK: 1 failed, the write test (the `regex = 5` form) |
| M1 | the metadata skip removed | TM: 1 failed, the skip test (the rules with a matching glob applied) |
| M2 | the skip kept but not counted | TM: 1 failed, the skip test |

Under W1 and W2, the entry is still refused, by the field allow-list, which no longer names
`regex`. That is why the load test does not fail on them. The write test catches them because
it asserts the exact text. So two checks stand between a regex rule and the engines.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the four files | `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the four files | `4 files already formatted`, exit 0 (after one `ruff format` of the config test file, which removed a blank line) |
| `uv run pytest --suite config --suite pipeline` (3.13.18) | exit 0, **2171 passed** |
| `uv run pytest --serial --suite config --suite pipeline` | exit 0, 5 passed |
| `uv run pytest --suite docs` | exit 0, 696 passed (trace and map checks still hold with the removed tests) |
| `uv run pytest -n 0 ... tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` | exit 0, 75 passed |
| `uv run --isolated --python 3.12 pytest tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` | exit 0, 75 passed (Python 3.12.16) |
| `uv run pytest tests/docs/test_publishable.py -n 0` | exit 0, 167 passed (run after this report was written) |

## Deviations and assumptions

1. **I removed the regex code instead of keeping it** (decision above), as the brief allowed.
2. **The refusal is checked first within each entry, not across the whole list first.** An
   earlier entry with another fault is named first. No check compiles anything, so no regex
   reaches an engine either way.
3. **A glob rule now needs a text `glob`.** The registry still accepts an entry with no `glob`
   (a missing field is skipped at extraction, as before), and the metadata step counts it as
   `scope_rule`. The old "neither glob nor regex" case is the same rule.
4. **`Metadata.warnings` is kept and is always empty.** It returns in M2 with the budget's
   warning.
5. **Removed test clauses.** These clauses tested only the regex code and go with it:
   - the U15 refused and accepted lists;
   - the timing tests;
   - the budget, kept-store and cache tests;
   - the `RecursionError` and propagate tests;
   - the path-rule clause of the unknown-errors test.

   The clauses that still apply to glob rules keep a test: unknown fields, non-text fields,
   not-a-table, CFG-110 at load, the order of hint sources, first rule wins, case-sensitive
   glob, the skip counts, and the value as written.

## Draft spec 03 wording (spec pass 2; I did not edit `docs/specs/`)

**Path rules table (ING-181, `ingest.scope.path_rules`), replacing the `glob`, `regex` and
`value` rows:**

| Field | Meaning |
|---|---|
| `glob` | Matched against the whole relative path, case-sensitive (`fnmatch` rules: `*` also matches `/`). Required: a rule without one is skipped and counted (`scope_rule`). |
| `key` | The scope hint's key; text, not empty. |
| `value` | The hint's value, used as written: backslashes, `\g<...>` and other escapes are characters, never a template. |

> Regex path rules (a `regex` field) are not in this release; they return in M2 (spec 16, ING-181
> `parts`). An entry holding a `regex` field is refused at write and is an invalid value at load
> (CFG-110: the layer's list is ignored). A layer written before this refusal is read the same
> way, and if such an entry reaches the metadata step, it is skipped and counted
> (`scope_rule`): its regex is never compiled and its value never expanded.

**Refusal table, the path-rules rows:** replace the regex rows (nested quantifier, varying
repeats, alternation ways, features, engines, work, size, length, nesting, span) with:

- `list of tables whose only fields are glob, key and value, each text; regex rules are not available in this release` (an entry with a `regex` field)
- `list of tables whose only fields are glob, key and value, each text` (any other unknown field)
- `list of tables whose <field> is text`

**Metadata step:** remove the time-budget paragraph, the `scope_rule_timeout` warning, and the
"How `regex` reads a path rule" paragraph of earlier drafts. In the counts, `scope_rule` covers
"a rule that cannot apply, or a rule with a `regex` field".

## Draft spec 16 wording (spec pass 2)

**M2 row, `parts` clause for ING-181:**

> ING-181 (`parts`: its regex path rules, U15-D1). M1 delivers glob path rules (`glob`, `key`,
> `value` used as written); a `regex` field is refused at write and load and skipped by the
> metadata step. M2 adds regex path rules with spec 08's scope work. Exit test:
>
> - A regex rule is validated at write, and matched over a path, with bounded time and memory:
>   - a stated bound on one validation of an accepted-length rule, `re.compile` included, with
>     no other engine standing in for the matching one;
>   - one time budget per path that every match obeys;
>   - a stated bound on compiled size and on the stack depth the parse needs.
> - No accepted rule raises outside the handled error types when validated or matched.
> - Its `value` template is checked at write against the compiled rule: escapes within
>   U+10FFFF and no surrogates, only the groups the rule has, and a length cap. The expanded
>   hint is capped before expansion.
> - Every finding U15-R1 to U15-K2 (`docs/plans/reviews/m1-p2-u15.md`) is a regression case:
>   a test that fails if its rule is accepted, or its cost is unbounded, under M2's checks.

## Proposed CH rows (for spec pass 2)

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-ingestion.md` | Path rules in M1 are glob rules only (`glob`, `key`, `value` used as written); a `regex` field is refused at write and load and skipped by the metadata step; the regex limits, time budget and `scope_rule_timeout` warning are removed | U15-K1, U15-K2 and the audit of the re-review of FB-U15i (`docs/plans/reviews/m1-p2-u15.md`); owner, 2026-12-21 |
| `docs/specs/16-roadmap.md` | ING-181's regex path rules placed in M2 as a `parts` clause, with its exit test | U15-D1; owner, 2026-12-21 |

No plan, spec or kickoff text was changed by this batch.

## Open for the coordinator

- **The `regex` direct dependency** is now unused by `src/` (it stays installed through
  `dateparser`). Drop it from `pyproject.toml` until M2, or keep it with the comment changed.
- **`Metadata.warnings`** stays in the plan's interface and is always empty in M1. Task 27 can
  still store it, or the plan can mark it M2.
- **Kickoff and plan text that names the removed code needs updating.** That is the Task 25 and
  Task 27 rows (`PATH_RULE_BUDGET_S`, `scope_rule_timeout`, the kept store's thread note).

## Not completed

Nothing in the brief is left open.
