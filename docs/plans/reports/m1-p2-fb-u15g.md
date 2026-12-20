# M1 P2 fix batch FB-U15g: the path-rule check against its written invariant

Plan `docs/plans/2026-12-10-m1-p2-ingestion.md`; source: the re-review of FB-U15f and its audit
(`docs/plans/reviews/m1-p2-u15.md`, U15-G1 to U15-G5, and the five-point invariant).
Requirements: ING-181, SEC-065. Nothing was committed.

**Result.** All five findings are dealt with: G1 to G4 in code, G5 as draft spec wording (below).
Every refusal and cap of the invariant has a planted fault that a test catches (53 faults, table
below). Two faults survived the first pass (R1, K8). I added a test for each, and both faults
now fail it. Spec text is unchanged.

## Items handed over

| Item | How it was met | Tests |
|---|---|---|
| U15-G1 class weight | `_items_size` counts an `IN` node as `max(len(av), 1)`: each literal, range, category and negation in the class counts 1. Other nodes count as before. `_SCOPE_SIZE_EXPECTED` now names the class weight | `test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065` (new over-cap forms `[ab]{8193}`, `[^ab]{5462}`, `[a-z0-9]{8193}`, `[\w\d]{8193}`, `[<4,000 CJK>]{16000}`, `[<1,000 non-BMP>]{16000}`, `[<4,000 CJK>]{5}`, and FB-U15e's two `{2048}` anchored forms; new at-cap forms kept); faults C1, C2 |
| U15-G1 length cap | `_LENGTH_CAP = 4096` characters `[CAL]`, checked right after the field types and before `re` or `regex` compiles. Why 4,096: the longest accepted regex in the tests is under 200 characters, so 4,096 is more than 20 times any honest rule. It bounds what the size arithmetic does not model: the parse and the check scans, which read the text a few times (worst measured validation 0.033 s), and a class's members (at most 4,094; about 120 KB compiled at the size cap) | `test_scope_path_rules_refuse_regex_text_over_the_length_cap__ING_181__SEC_065` (spies on both compiles: neither runs on an over-length form); fault L1 |
| U15-G1 memory figures | Measured before and after, below | |
| U15-G2 | `keys_ingest.py`: `regex.compile(pattern, regex.VERSION0, cache_pattern=False)` | `test_scope_path_rule_validation_leaves_the_regex_cache_alone__ING_181__SEC_065` (checks the regex is absent from `regex._main._cache`, then shows the check sees a cached compile); fault Q1. The matching side already passed the flag; `test_matching_leaves_the_regex_library_cache_alone__ING_181__SEC_065` covers it, fault Q2 |
| U15-G3 | `[][:alpha:]]` and `[^][:alpha:]]` added to `_ENGINES_DIFFER` (`[ inside a character class`). The committed code already refused both, so no code change | `test_scope_path_rules_compile_with_the_matching_engine__ING_181__SEC_065`; faults FA (line 286 skip) and FB (line 284 skip) |
| U15-G4 | `metadata.py`: the `lru_cache` of 32 is replaced by `_KeptRules`, a store limited by bytes. `_KEPT_BYTES` is 64 MiB `[CAL]`, measured with `sys.getsizeof`, which counts what `regex` allocates. To make room it drops the oldest regexes that the current rule list does not hold, never one it holds. A rule that still does not fit is compiled again for each path, so each rule of the list compiles once over many paths and the store stays within the limit. `_scope_hints` puts the list's regexes in `_Budget.current` | `test_each_path_rule_regex_compiles_once_over_many_paths__ING_181__SEC_065` (33 rules, 50 paths, each compiled once), `test_compiled_path_rules_kept_stay_within_their_byte_limit__ING_181__SEC_065`, `test_a_new_rule_list_replaces_the_compiled_rules_of_the_old__ING_181__SEC_065`, `test_rule_lists_that_fit_together_are_both_kept__ING_181__SEC_065`; faults K1 to K8 |
| U15-G5 | No code change; draft spec wording below | |
| Invariant point 5 | Every refusal and cap of `_scope_rules_problem`, the class weight, the length cap, both cache flags, the store's guards and the budget's guards B1 to B9 have a fault that a test catches | fault table |

## Files changed

- `src/retrellysrag/config/keys_ingest.py`: `_LENGTH_CAP` and its refusal text; the class weight
  in `_items_size`; the size refusal text; `cache_pattern=False`; the docstrings and the
  `[CAL]` comment.
- `src/retrellysrag/ingest/metadata.py`: `_KEPT_BYTES`, `_KeptRules`, `_kept`,
  `_Budget.current`; `_compiled` is now the uncached compile that `_kept` calls. The
  `functools` import was removed and `sys` added.
- `tests/config/test_keys_ingest.py`: added the G3 forms, the size-cap forms, the length-cap
  test, the cache test and the not-a-table test. Added the `"(" * 1000` line. Replaced two
  `_TIMED_ANCHORED` forms (deviation 2).
- `tests/ingest/test_metadata.py`: five tests and their helpers (`_unique_rules`,
  `_count_compiles`, `_kept_bytes`, `_PATHS`).
- This report.

## Red run (committed code, before the change)

`uv run pytest -n 0 -p no:cacheprovider -q --tb=line -W ignore::FutureWarning tests/config/test_keys_ingest.py tests/ingest/test_metadata.py -k "size_cap or length_cap or regex_cache or matching_engine or compiles_once or byte_limit or replaces_the_compiled or cache_alone or do_not_compile"`:

```
tests/config/test_keys_ingest.py:1778: AssertionError: regex.compile called before the size cap: [ab]{8193}
tests/config/test_keys_ingest.py:1827: AssertionError: compiled before the length cap
tests/config/test_keys_ingest.py:1861: AssertionError: kept in regex's cache
tests/ingest/test_metadata.py:1081: AssertionError: assert {'^docs/(?P<v...03)': 50, ...} == {'^docs/(?P<v...003)': 1, ...}
tests/ingest/test_metadata.py:1111: AttributeError: ... has no attribute '_KEPT_BYTES'
tests/ingest/test_metadata.py:1139: AttributeError: ... has no attribute '_KEPT_BYTES'
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_counts_over_the_size_cap__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_regex_text_over_the_length_cap__ING_181__SEC_065
FAILED tests/config/test_keys_ingest.py::test_scope_path_rule_validation_leaves_the_regex_cache_alone__ING_181__SEC_065
FAILED tests/ingest/test_metadata.py::test_each_path_rule_regex_compiles_once_over_many_paths__ING_181__SEC_065
FAILED tests/ingest/test_metadata.py::test_compiled_path_rules_kept_stay_within_their_byte_limit__ING_181__SEC_065
FAILED tests/ingest/test_metadata.py::test_a_new_rule_list_replaces_the_compiled_rules_of_the_old__ING_181__SEC_065
6 failed, 3 passed, 72 deselected in 0.42s
```

Four failures show the missing behaviour. The two byte-limit tests failed only with
`AttributeError`, since their API is new. Their behaviour is shown red by the compiles-once test
(every rule compiled on all 50 paths) and by the per-path timings below. Three tests passed
because the behaviour they pin already existed: the G3 forms were already refused, the
RecursionError line already worked, and matching already passed `cache_pattern=False`. Their
evidence is faults FA, FB, R6 and Q2. `test_scope_path_rules_validator_refuses_an_entry_that_is_not_a_table__ING_181`
and `test_rule_lists_that_fit_together_are_both_kept__ING_181__SEC_065` were added after the
first fault pass, for faults R1 and K8 that had survived it. Each fails on its fault (table).

## Memory and time figures (macOS, Python 3.13, regex 2026.12.2)

Each form ran in a fresh child process under a `psutil` watchdog (kill above 1.5 GB or 40 s).
The peak is the `ru_maxrss` delta from after the imports. "Compile" is
`regex.compile(..., VERSION0, cache_pattern=False)`. "Validate" is `_scope_rules_problem`;
its baseline of about 3 MB is the checks' own imports. Script:
`<scratchpad>/memprobe.py`, not kept.

| Form | Compile (what the old validator then did) | Validate, before (HEAD) | Validate, after |
|---|---|---|---|
| `[<2,000 CJK>]{16000}` | 131.7 MB, getsizeof 131 MB | accepted, 136.8 MB, cached by `regex` | refused (size), 3.1 MB, 0.007 s |
| `[<5,000 CJK>]{16000}` | 342.0 MB | accepted, 345.7 MB | refused (length), 2.9 MB |
| `[<10,000 CJK>]{16000}` | not compiled (the review measured 818 MB) | not run | refused (length), 2.9 MB |
| `[<1,000 non-BMP>]{16000}` | 68.7 MB | accepted, 72.0 MB | refused (size), 3.0 MB |
| `[ab]{16000}` | 5.9 MB | accepted, 8.8 MB | refused (size), 2.9 MB |

The largest forms still accepted, validated after the change:

| Form | Validate peak | Time | Compile alone: getsizeof / peak |
|---|---|---|---|
| `(.){8191}` | 8.3 MB | 0.008 s | 2.75 MB / 5.4 MB |
| `a{16384}` | 7.3 MB | 0.007 s | 1.77 MB / 4.4 MB |
| `\w{16384}`, `(?i)[a-z]{16384}` | 7.2 MB | 0.007 s | 1.77, 1.84 MB / 4.4 MB |
| `[ab]{8192}` | 5.9 MB | 0.007 s | 1.77 MB / 3.0 MB |
| `[<4,000 CJK>]{4}` | 5.3 MB | 0.033 s | 0.12 MB / 1.5 MB |
| `[<4,094 CJK>]` (4,096 characters) | 5.1 MB | 0.032 s | 0.03 MB / 1.3 MB |
| `a` × 4,096 | 4.7 MB | 0.029 s | 0.04 MB / 1.0 MB |
| `[<1,000 non-BMP>]{16}` | 3.8 MB | 0.014 s | 0.08 MB / 0.5 MB |

So validating any accepted rule now peaks under about 9 MB and 0.04 s, and leaves `regex`'s
cache empty (0 entries; 1 before). A class member costs about 4 bytes per count and a literal
about 108, so counting each member as one item overstates a large class's cost about 25 times.

U15-G4, mean time of `_scope_hints` per path over paths 2 to 50 (the first path pays the
compiles); "at cap" means distinct `(?#i)a{16384}` rules; script `<scratchpad>/g4probe.py`:

| Rules | Before: first / mean | After: first / mean | Peak after |
|---|---|---|---|
| 32 honest | 1.77 / 0.07 ms | 1.62 / 0.07 ms | +0 MB |
| 33 honest | 1.58 / 1.20 ms | 1.63 / 0.06 ms | +0 MB |
| 64 honest | 2.79 / 2.24 ms | 2.85 / 0.13 ms | +0 MB |
| 32 at cap | 28.0 / 0.03 ms | 30.5 / 0.03 ms | +75 MB |
| 33 at cap | 29.2 / 76.4 ms | 32.2 / 0.04 ms | +77 MB |
| 64 at cap | 61.6 / 163.3 ms | 63.5 / 27.3 ms | +89 MB |

With 64 at-cap rules, about 36 fit in 64 MiB. The rest compile again on each path (27 ms) and
memory stays bounded. RSS is about 1.3 times `getsizeof`, so the 64 MiB limit is about 85 MB
resident.

## Guards and branches, with their tests and mutants

| Guard (invariant point) | Test | Mutant |
|---|---|---|
| Length cap before any compile (1) | length-cap test | L1 |
| Class weighs its members (1) | size-cap test | C1, C2 |
| Size cap before `regex` compiles (1, 2) | size-cap test | S1, V7, V8, V9 |
| No `regex` cache at validation (2) | validation cache test | Q1 |
| No `regex` cache at matching (2) | matching cache test | Q2 |
| `]` first in a class, after `^` (4) | engine test | FA, FB |
| Store: rules of the current list never dropped for each other (2, U15-G4) | byte-limit test | K1, K7 |
| Store: insert only within the limit (2) | byte-limit test | K2, K4, K5 |
| Store: drop the old list's regexes to make room | new-list test | K3 |
| Store: drop only as much as needed | fit-together test | K8 |
| Store: a kept regex is reused | compiles-once and the three others | K6 |
| Budget, unchanged but the compile call moved (3) | budget tests, propagate test | B1 to B9 |

## Planted faults

Each fault is one change in a scratch worktree (`git worktree add --detach`, at HEAD), with my
four files copied in. Faults were planted one at a time by a script that asserts the old text
occurs once and restores the file afterwards. The command for each fault:
`PYTHONPATH=<worktree>/src <venv python> -m pytest -n 0 -p no:cacheprovider -q --tb=no -W ignore::FutureWarning -m "not slow" <test file> -k <filter>`,
run in the worktree. Baseline with no fault: 78 passed, 3 deselected. The worktree was then
removed (`git worktree remove --force`, exit 0). "TK" is `tests/config/test_keys_ingest.py`
and "TM" is `tests/ingest/test_metadata.py`.

| Fault | Change | Result |
|---|---|---|
| L1 | `if len(pattern) > _LENGTH_CAP:` to `if False:` | TK -k length_cap: 1 failed (length-cap test) |
| C1 | `elif op == constants.IN:` to `elif False:` (class counts 1) | 1 failed (size-cap test) |
| C2 | `max(len(av), 1)` to `max(len(av) - 1, 1)` | 1 failed (size-cap test) |
| S1 | `if size > _SIZE_CAP:` to `if False:` | 1 failed (size-cap test) |
| V7 | capturing group not counted | 1 failed (size-cap test) |
| V8 | `max(..., 1)` dropped from a repeat | 1 failed (size-cap test) |
| V9 | varying `+1` dropped | 1 failed (size-cap test) |
| Q1 | validation `cache_pattern=False` removed | 1 failed (validation cache test) |
| Q2 | matching `cache_pattern=False` removed | TM: 1 failed (matching cache test) |
| FA | line `if pattern.startswith("]", i):` to `if False:` | 1 failed (engine test) |
| FB | line `if pattern.startswith("^", i):` to `if False:` | 1 failed (engine test) |
| V1 | validation's `regex.compile(...)` line to `None` | 1 failed (engine test) |
| V3 | `return _engine_feature(pattern)` to `return None` | 1 failed (engine test) |
| V4 | `[` inside a class not refused | 1 failed (engine test) |
| V5 | `{` inside a class not refused | 1 failed (engine test) |
| V6 | `\N{` branch to `if False:` | 1 failed (engine test) |
| V10 | brace outside a class that is not a count, not refused | 1 failed (engine test) |
| R1 | not-a-table `return "list of tables"` to `continue` | first pass: 16 passed (survived: the registry's `item_type` refuses first). After adding the not-a-table test: 1 failed (that test) |
| R2 | unknown-fields refusal to `pass` | 1 failed (unknown-fields test) |
| R3 | field-not-text refusal to `pass` | 2 failed (do-not-compile, unknown-fields) |
| R5 | `re.error` dropped from the first `except` | 1 failed (do-not-compile) |
| R6 | `RecursionError` dropped from the first `except` | 1 failed (do-not-compile, through the new `"(" * 1000` line). The HEAD test file passes that test under R6, since its `"(" * 5000` now meets the length cap first; the added line restores the clause |
| R7 | `OverflowError` dropped from the first `except` | 1 failed (do-not-compile) |
| R8 | `regex.error` dropped from the second `except` | 1 failed (engine test) |
| R10 | `if refused is not None:` to `if False:` | 3 failed |
| R10a | `nested_quantifier` dropped | 3 failed |
| R10b | `repeated_alternation` dropped | 1 failed (unknown-fields and nested test) |
| R12 | varying limit to `if False:` | 4 failed |
| R13 | ways limit to `if False:` | 4 failed |
| R14 | feature refusal to `if False:` | 5 failed |
| R14a | node allow-list `if name not in _PATH_REGEX_OPS:` to `if False:` | 4 failed |
| R16 | work limit to `if False:` | 3 failed |
| R17 | global multiline exclusion of the anchor exemption to `if False:` | 1 failed (anchored test) |
| R17a | scoped multiline exclusion to `if False:` | 1 failed (anchored test) |
| R17b | first-node anchor check to `return bool(items)` | 3 failed |
| K1 | `if old not in current:` to `if True:` | TM: 1 failed (byte-limit) |
| K2 | final `if held + size <= _KEPT_BYTES:` to `if True:` | 1 failed (byte-limit) |
| K3 | eviction loop over `[]` | 1 failed (new-list) |
| K4 | `size = sys.getsizeof(compiled)` to `size = 1` | 2 failed |
| K5 | `held = sum(...)` to `held = 0` | 2 failed |
| K6 | `if kept is not None:` to `if False:` | 4 failed |
| K7 | `_kept.get(pattern, budget.current)` to `_kept.get(pattern, frozenset())` | 1 failed (byte-limit) |
| K8 | the loop's early `break` condition to `if False:` | first pass: 3 passed (survived). After adding the fit-together test: 1 failed (that test) |
| B1 | search without `timeout=` | 1 failed (budget `[0.5]`) |
| B2 | deadline reset before every rule | 3 failed (50.1 s) |
| B3 | a timed-out search returns `key, template` | 2 failed |
| B4 | warning not written | 3 failed |
| B5 | one deadline for the run (`globals().setdefault`) | 2 failed |
| B6 | not-run guard `<= 0` to `< 0` | 2 failed |
| B7 | post-compile guard to `if False:` | 1 failed |
| B8 | `scope_rule_timeout` count to `pass` | 3 failed |
| B9 | `except (regex.error, IndexError)` to `except Exception` | 1 failed (propagate test) |

The K faults and Q2 were run again on the final test file (it gained the restore assertions);
each result is the same. P1 to P4 (the work-limit weights) are code this batch did not touch,
so I did not run them again; FB-U15f records them.

Changed tests and their clauses: `_TIMED_ANCHORED` lost two `{2048}` forms (now refused). They
moved to `_OVER_THE_SIZE_CAP`, where C1 shows they are refused only by the class weight. The two
`{1025}` forms at the cap replaced them, and R17 and R17b fail the anchored test, which reads
the list. In `test_pattern_keys_refuse_values_that_do_not_compile__CFG_103`, the `"(" * 5000`
line is kept and now covers the length cap; the added `"(" * 1000` keeps the RecursionError
clause (R6). The other list changes only add forms.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the four files | `All checks passed!`, exit 0 |
| `uv run ruff format --check` on the four files | `4 files already formatted`, exit 0 (one file reformatted before) |
| `uv run pytest --suite config --suite pipeline` (3.13) | exit 1: **2019 passed, 1 failed**. The failure is `tests/ingest/parsers/test_code.py::test_large_code_file_parses_within_the_answer_bound__ING_103` (`ING_PARSE_FAILED`), in files another batch is editing (`parse_pool.py`, `parse_child.py`, `parsers/code.py`). An earlier run had 3 failures in the untracked `tests/ingest/test_parse_memory.py` (`parse_pool` has no `HELD_MEMORY_BYTES`), the same batch's work in flight. None is in a file I touched |
| `uv run pytest -m slow -n 0 tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` (3.13) | exit 0, 3 passed, 17.6 s |
| `uv run pytest --serial --suite config --suite pipeline` | exit 0, 5 passed |
| `uv run --isolated --python 3.12 pytest tests/config/test_keys_ingest.py tests/ingest/test_metadata.py` | exit 0, 83 passed (Python 3.12.16) |
| same on 3.12 with `-m slow -n 0` | 3 passed |
| `uv run pytest -n 0 -m "not slow" --durations=12` on the two files | 80 passed; the new tests take 0.05 to 0.13 s each |
| `uv run pytest tests/docs/test_publishable.py -n 0` | exit 0, 167 passed |

Other batches were in flight, so I ran my own suites, not the whole tree.

## Deviations and assumptions

1. **Class weight 1 per member, minimum 1.** The brief says "each literal, range, category,
   negation counts". A class of one category (`\w`) therefore still weighs 1. Small classes
   cost about the same as a literal per count (`[ab]{8192}` and `a{16384}` are both 1.77 MB),
   and large ones much less (about 4 bytes a member), so the weight is conservative.
2. **Two timing forms replaced.** FB-U15e's slowest anchored forms
   (`^(?i:[^\d\s])*(?:((?i:[^\d\s])){2048}|...)!` and its lazy sibling) weigh 32,750 under
   the new rule and are refused. They now sit in `_OVER_THE_SIZE_CAP`. The `{1025}` forms, the
   largest accepted (16,382 and 16,383), took their place in `_TIMED_ANCHORED`, and the slow
   timing test passes with them. So the class weight refuses forms that the earlier rounds
   accepted. It only refuses more, as the audit allows.
3. **The store has no lock.** `_KeptRules` uses single dictionary operations on snapshots
   (`list(self.entries)`, `pop(key, None)`), and it adds up the bytes again at each insert.
   So under concurrent threads the worst case is a regex compiled twice, or one kept past the
   limit until the next insert. No test forces that interleaving, since it cannot be forced
   deterministically without hooks in `src/`. The docstring states it. The step's only caller
   to come (Task 27) runs in the worker, so whether metadata runs on more than one thread is
   Task 27's to say.
4. **The limit is in `getsizeof` bytes,** which follow what `regex` allocates (131 MB getsizeof
   against 131.7 MB peak for the review's k = 2,000 form). Resident memory is about 1.3 times
   that for many small nodes. `_KEPT_BYTES` (64 MiB) and `_LENGTH_CAP` (4,096) are `[CAL]` and
   need the coordinator's or the owner's confirmation, like the size cap.
5. **A rule past the store's limit compiles once per path,** and that compile counts in the
   path's budget, as every compile did before. With 64 at-cap rules this is 27 ms a path,
   against 163 ms before. The review's other option, compiling the list once outside the
   budget, needs Task 27's settings snapshot and is not taken.
6. **The not-a-table test calls the validator directly.** Through the registry, the key's
   `item_type="table"` refuses first (`expected: list of values`), so no registry-level test
   can reach that guard.
7. **The FB-U15f report's claim** ("the only meaning difference found was `\B` on the empty
   string") is wrong, as U15-G5 shows. I did not edit that record; the corrected list is
   below.

## Draft spec 03 wording for U15-G5 (spec pass 2; I did not edit `docs/specs/`)

**Path rules table, `regex` row** (replacing FB-U15f's draft): "Searched for anywhere in the
relative path with the `regex` library under VERSION0, the engine the registry compiles it with
at write (a search, not a match from the start), case-sensitive unless the pattern sets a flag.
The regex means what `regex` VERSION0 reads, not what Python's `re` reads. The two agree on the
syntax the allow-list keeps, except where listed under *How `regex` reads a path rule*."

**New paragraph after the regex limits, "How `regex` reads a path rule":**

> A path-rule regex and its `value` template are read as the `regex` library under VERSION0
> reads them. The registry refuses the forms the two engines read in ways that change the
> syntax: a brace that is not a count (fuzzy matching in `regex`), a `[` or `{` inside a class
> (a POSIX class or nested set), and a class that starts with `]` or `^]` and holds a
> POSIX-class form (`[][:alpha:]]`). The known differences that remain change only which
> characters match:
>
> - `regex` carries a newer Unicode database, so `\w`, `\d` and the other classes match
>   characters `re` does not yet know (U+10D40 and U+1E5D0 are word characters, U+16D70 and
>   U+1CCF0 digits).
> - `\s` follows `regex`'s list: the separators U+001C to U+001F are not white space there.
> - Under `(?i)`, case folding is `regex`'s simple folding: `(?i)i` does not match the dotless
>   `ı`.
> - `\b` and `\B` treat combining marks and the zero-width joiner as word characters, so
>   `a\b` does not match after an `a` followed by U+0301 or U+200D. This matters on file names
>   stored in decomposed form (NFD, as some macOS volumes do).
> - `\B` on an empty string differs; a relative path is never empty.
> - In the template, `\N{name}` and an octal escape such as `\777` expand under `regex`, where
>   `re` refuses them.
>
> The list is what was found by probing (U15-G5), not a proof that it is complete.

**Regex limits, added before limit 0a (FB-U15f's draft):**

> 0. It is at most 4,096 `[CAL]` characters, checked before it is compiled.

**Limit 0a, amended:** "... its counts expand to at most 16,384 `[CAL]`: each count times the
counts of the repeats around it, added up over the regex, a count that can vary counting one
more, a repeat counting its body at least once, a capturing group one more, and a character
class one for each member, range, category and negation (`regex` writes a class's members out
once for every count)."

**Refusal table, new row:** `list of tables whose regex is at most 4096 characters long; use a
glob rule instead`. The size row's text gains "and a character class one for each member,
range and category".

**The time budget paragraph, added sentence:** "The compiled regexes are kept between paths up
to 64 MiB `[CAL]`; a rule of the list being matched is never dropped for another of the same
list, so each compiles once, and a rule past that limit is compiled for each path within the
budget. Neither the registry nor the metadata step leaves a compiled rule in the `regex`
library's own cache."

## Proposed CH row (for spec pass 2)

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-ingestion.md` | The path-rule regex is read as `regex` VERSION0 reads it, with the known differences from `re` listed; the 4,096-character length cap; the class weight in the size cap; the refusal of `[]` and `[^]` before a POSIX-class form; the 64 MiB store of compiled rules | U15-G1 to U15-G5, FB-U15g |

No plan, spec or kickoff text was changed by this batch, so no CH row is needed for it now.

## For the coordinator

- Confirm `_LENGTH_CAP` (4,096) and `_KEPT_BYTES` (64 MiB) with the size cap (16,384), which
  still waits for confirmation from FB-U15f.
- Task 27: if the metadata step runs on more than one thread, the store's unlocked design
  (deviation 3) needs a look.
- The `test_code.py` and `test_parse_memory.py` failures come from the parse batch in flight,
  not from this batch.

## Not completed

Nothing in the brief is left open. Spec 03 is not edited (draft above), as the brief asks.
