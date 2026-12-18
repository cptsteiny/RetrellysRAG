# M1 P2 FB-U15: fix batch for review unit U15 (metadata and the fingerprint)

| | |
|---|---|
| Task | FB-U15, the fix batch of U15 (`docs/plans/2026-12-10-m1-p2-ingestion.md`, Tasks 25 and 37) |
| Findings fixed | U15-F1, F2, F3, F4, F5, F6, F7, F8, F9, F15; a test for F14 (`docs/plans/reviews/m1-p2-u15.md`, Audit) |
| Spec review items carried | F1 (each refusal says what is wrong), F3 (50 tags per document), F9 (tag-rule check at write) of `docs/specs/reviews/p2-ch111-115.md`, Audit |
| Python | 3.13.18 (`.venv`) |
| Suites | `pipeline`, `config` (other agents were working in the same tree, so the whole tree was not run) |

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| U15-F1: tag rules unchecked; a TOML date breaks every fingerprint | `ingest.tags.path_rules` gets the validator `_tag_rules_problem`: each entry a table whose only fields are `glob` (text) and `tags` (a list of text or one text). A TOML date, time or date-time is not text. A layer holding a bad entry at load is an invalid value (CFG-110), so the date never reaches `options_for` | `test_tag_path_rules_refuse_other_fields_and_non_text__ING_183__CFG_121`, `test_tag_path_rules_with_a_toml_date_ignored_at_load__ING_183__CFG_110` (tests/config/test_keys_ingest.py) |
| U15-F2: polynomial path-rule regexes accepted | A path-rule regex with more than one unbounded repeat (`*`, `+`, `{n,}`, greedy, lazy or possessive, anywhere: groups, alternations, lookarounds) is refused, with SEC-065's hint and the limit in `detail.expected`. The review's pattern is refused; `docs/v(?P<version>[0-9.]+)/` is accepted | `test_scope_path_rules_refuse_more_than_one_unbounded_repeat__ING_181__SEC_065`; known limit: `test_scope_path_rules_known_limit_bounded_repeats_pass__ING_181` |
| U15-F3: dates read from the clock | `_Dates` takes `base=ctx.ingested_at` (`RELATIVE_BASE`), leaves `relative-time` out of `PARSERS`, and gives no date for a text that does not state its year. `today`, `March 12`, `Mar 30`, `1000 days ago` give no candidate and are counted as `date_unparsed`. The result is the same under a clock moved 400 days forward or 4,000 days back, and the shift is shown to reach `dateparser`. `PREFER_DATES_FROM='future'` fails the test (`12/03/21` becomes 2121) | `test_dates_are_read_relative_to_the_ingestion_time_never_the_clock__ING_160` |
| U15-F4: `extractor` does not tell parser versions apart | `MetadataContext` gains `parser_name` and `parser_version` (both required). Candidates from the parse (a parser's dates, body mentions) have the extractor `<parser_name>@<parser_version>/metadata@1/dateparser@<version>`; file-time candidates keep `metadata@1` | `test_extractor_names_the_parser_and_its_version__ING_161__DAT_092` |
| U15-F5: the 1980 default caught only at midnight UTC | A date-time is a default when its UTC date, or its UTC date 12 hours earlier, is a known default. That is any time of that day in any zone from UTC-12 to UTC+14; east of UTC the day falls on 1979-12-31 UTC, which is before 1980. So 1980-01-01T00:00-05:00 and an `fs_mtime` of 1980-01-01T05:00Z get 0.1; 1980-01-02T11:59:59Z gets 0.1; 1980-01-02T12:00:00Z keeps its kind's confidence. Deviation 5 of Task 25 is gone | `test_implausible_rule_applies_to_every_kind_and_precision__ING_161` |
| U15-F6: tags capped per origin and merged | 50 tags per document over the merged list (call, root, path rules, properties), manual first. `Metadata` gains `manual_tags`: the call's and root's tags as they stand in `tags` | `test_tags_normalized_capped_and_merged__ING_183`, `test_manual_tags_kept_apart_from_recomputed_ones__ING_183` |
| U15-F7: code extensions make titles unusable | The extension rule takes document-file extensions only: every format's except `code:*`, `json`, `yaml` and `xml`, plus the extra list. "Learning Node.js", "Using config.yaml", "web.xml" are usable; `x.pdf`, `Quarterly Report v2.docx`, `notes.md`, `d.csv` are not | `test_title_order_and_unusable_values__ING_170` |
| U15-F8: `D:...Z00'00'` not read | `_PDF_DATE_RE` accepts `Z`, `Z'`, `Z00`, `Z00'`, `Z0000`, `Z00'00`, `Z00'00'` | `test_pdf_date_forms_keep_their_precision__ING_160` |
| U15-F9: a date cut by the scan limit read as another | The scan reads up to 100 characters past the limit and drops any match that ends past it. With limit 15, `Date: 2021-03-12 ...` gives no candidate; with 16 it gives 2021-03-12 | `test_body_scan_stops_at_the_configured_length__ING_160` |
| U15-F14: floats below 1e16 | Every float default of `OPTIONS`, and the registry's where the key is registered (4 keys), is below 1e16 and is written in positional form with a decimal point | `test_float_defaults_are_below_1e16__ING_045__MST_126` (tests/ingest/test_fingerprint.py) |
| U15-F15: the one-day edge | A date-time exactly one day after ingestion keeps 0.8; one second later gets 0.1 | `test_implausible_rule_applies_to_every_kind_and_precision__ING_161` |
| Spec review F1 | Each scope-rule refusal says what is wrong: the field list goes with the other-field refusal, and SEC-065's hint plus the repeat limit go with the regex refusals (texts below) | `test_scope_path_rules_refuse_unknown_fields_and_nested_quantifiers__ING_181__SEC_065`, the new F2 test |

## Files changed

- `src/retrellysrag/ingest/metadata.py`
- `src/retrellysrag/config/keys_ingest.py` (only the path-rule checker region and the `ingest.tags.path_rules` row)
- `tests/ingest/test_metadata.py`
- `tests/config/test_keys_ingest.py`
- `tests/ingest/test_fingerprint.py` (one new test; `fingerprint.py` unchanged)

## Requirement IDs covered by passing tests

ING-160, ING-161, ING-170, ING-181, ING-183, DAT-090, DAT-092 (by ING-161's second sentence), CFG-110, CFG-121 (for `ingest.tags.path_rules`), SEC-065 (path rules), ING-045 and MST-126 (the float test).

## Red run (step 1)

The first run in the main tree failed only with `TypeError: MetadataContext.__init__() got an unexpected keyword argument 'parser_name'`, which shows the API is new, not that the behaviour was missing. To show the behaviour red, I ran a copy of the new tests against HEAD (`8771a01`) in a scratch worktree. In that copy, `make_ctx` drops fields the old `MetadataContext` lacks, and `base=` is removed from the `_Dates` calls. Result: `12 failed, 60 passed` (`timeout 600 uv run pytest -n 0 -q -p no:cacheprovider tests/ingest/test_metadata.py tests/config/test_keys_ingest.py tests/ingest/test_fingerprint.py`):

| Failing test | Assertion on HEAD |
|---|---|
| `test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090` | `AssertionError: metadata@1/dateparser@1.5.1` (no parser in the extractor) |
| `test_pdf_date_forms_keep_their_precision__ING_160` | `At index 6 diff: ('2021-03', 'month') != ('2023-01-01T12:00:00Z', 'datetime')` (the `Z00'00'` forms dropped) |
| `test_body_scan_stops_at_the_configured_length__ING_160` | `AssertionError: 15` ... `DateCandidate(... value='2021-03-01' ... raw_text='2021-03-1' ...)` |
| `test_dates_are_read_relative_to_the_ingestion_time_never_the_clock__ING_160` | `At index 0 diff: ('today', '2026-12-17') != ('March 2021', '2021-03')`; `('2 days ago', '2026-12-15')` |
| `test_extractor_names_the_parser_and_its_version__ING_161__DAT_092` | `{'embedded_created': 'metadata@1/dateparser@1.5.1'} != {'embedded_created': 'pdf@4.30.0/metadata@1/dateparser@1.5.1'}` |
| `test_implausible_rule_applies_to_every_kind_and_precision__ING_161` | `{'west': 0.8} != {'west': 0.1}`, `{'c': 0.95} != {'c': 0.1}`, `{'last': 0.8} != {'last': 0.1}`, `{'east': 0.8} != {'east': 0.1}`, `{'far_west': 0.8} != {'far_west': 0.1}` |
| `test_title_order_and_unusable_values__ING_170` | `AssertionError: Learning Node.js` / `assert 'First line' == 'Learning Node.js'` |
| `test_tags_normalized_capped_and_merged__ING_183` | `Left contains 50 more items, first extra item: 'r00'` |
| `test_manual_tags_kept_apart_from_recomputed_ones__ING_183` | `AttributeError: 'Metadata' object has no attribute 'manual_tags'`. The missing separation is the defect, so this red is API-only; the planted faults F6-manual and F6-merge-manual below show the behaviour |
| `test_scope_path_rules_refuse_more_than_one_unbounded_repeat__ING_181__SEC_065` | `Failed: DID NOT RAISE RagError` |
| `test_tag_path_rules_refuse_other_fields_and_non_text__ING_183__CFG_121` | `Failed: DID NOT RAISE RagError` |
| `test_tag_path_rules_with_a_toml_date_ignored_at_load__ING_183__CFG_110` | `assert set() == {('ingest.tags.path_rules', 'user', 'invalid_value')}` |

The F14 and F15 clauses pass on HEAD: F14 because the defaults are already below 1e16, F15 because HEAD has `>`. Each is shown by its planted fault below. The known-limit test passes on HEAD by design.

## Guards, tests and mutants

Each guard is a one-line change in `src/` (the planted-fault record below gives the command and the result of each).

| Guard (race or failure it closes) | Test | Mutant it fails on |
|---|---|---|
| `validator=_tag_rules_problem` on `ingest.tags.path_rules` (F1) | both tag-rule tests | F1-validator |
| other field refused (F1) | both tag-rule tests | F1-fields |
| `glob` must be text, a TOML date-time included (F1) | `test_tag_path_rules_refuse_other_fields_and_non_text__ING_183__CFG_121` | F1-glob |
| each `tags` item must be text (F1) | same | F1-items |
| `_UNBOUNDED_LIMIT = 1` (F2) | `test_scope_path_rules_refuse_more_than_one_unbounded_repeat__ING_181__SEC_065` | F2-limit (6), F2-compare (count ignored) |
| count reaches into groups and lookarounds (F2) | same | F2-depth |
| lazy repeats counted (F2) | same | F2-lazy |
| only repeats with no maximum counted (F2) | `test_scope_path_rules_known_limit_bounded_repeats_pass__ING_181` | F2-max (counts every varying repeat) |
| text must state its year (F3) | `test_dates_are_read_relative_to_the_ingestion_time_never_the_clock__ING_160` | F3-year |
| `relative-time` left out of `PARSERS` (F3) | same (`1000 days ago`) | F3-parsers |
| `RELATIVE_BASE` from `ingested_at` (F3) | same (clock moved 4,000 days back) | F3-base |
| `PREFER_DATES_FROM = 'past'` (F3) | same (`12/03/21`) | F3-future |
| parser name and version in `extractor` (F4) | `test_extractor_names_the_parser_and_its_version__ING_161__DAT_092` | F4-prefix, F4-ver |
| default caught on its UTC day (F5) | `test_implausible_rule_applies_to_every_kind_and_precision__ING_161` | F5-utcday, F5-midnight |
| default caught up to 12 h into the next UTC day (F5) | same | F5-west, F5-width (11 h) |
| `>` one day after ingestion (F15) | same | F15-edge |
| 50 tags per document (F6) | both tag tests | F6-cap |
| manual flag only for call and root tags (F6) | `test_manual_tags_kept_apart_from_recomputed_ones__ING_183` | F6-manual, F6-merge-manual |
| code extensions not file names (F7) | `test_title_order_and_unusable_values__ING_170` | F7-code |
| `json`, `yaml`, `xml` extensions not file names (F7) | same | F7-config |
| document extensions still file names (F7) | same | F7-docs |
| `Z00'00'` accepted (F8) | `test_pdf_date_forms_keep_their_precision__ING_160` | F8-z |
| match ending past the limit dropped (F9) | `test_body_scan_stops_at_the_configured_length__ING_160` | F9-drop, F9-window |
| float defaults below 1e16 (F14) | `test_float_defaults_are_below_1e16__ING_045__MST_126` | F14-default |

Code removed because no test could fail on it: `dateparser`'s `PREFER_DAY_OF_MONTH`, `PREFER_MONTH_OF_YEAR` and `REQUIRE_PARTS` settings, which I had added and which survived their faults. I probed 13 inputs and found no difference for `REQUIRE_PARTS` once the year check is in place; a day or month a text leaves out never reaches the value, whose precision is then `month` or `year`. I also removed an east-of-UTC zone width (14 h), which survived its fault: every default's east-side instants fall before 1980.

## Planted-fault record

Script: `plant.py` in the session scratch directory. It replaces one line in `src/` of a scratch worktree at HEAD that holds my changed files, runs the named tests with `find src -name __pycache__ -type d -exec rm -rf {} + ; PYTHONDONTWRITEBYTECODE=1 timeout 300 uv run pytest -n 0 -q -p no:cacheprovider <tests>`, and restores the line. I removed the worktree afterwards.

An earlier run without clearing bytecode reported the F5-east fault as failing. That was stale bytecode: the two faults had the same file size and landed in the same second, so Python reused the cached `.pyc`. Every run below cleared the cache first.

| Fault | Change in `src/` | Tests run | Result |
|---|---|---|---|
| F1-validator | `validator=_tag_rules_problem,` deleted | `tests/config/test_keys_ingest.py -k tag_path_rules` | exit 1, 2 failed |
| F1-fields | `if not set(entry) <= _TAG_RULE_FIELDS:` to `if False:` | same | exit 1, 2 failed |
| F1-glob | the `glob` check to `if False:` | same | exit 1, 1 failed (refuse test) |
| F1-items | `isinstance(tags, list) and all(...)` to `isinstance(tags, list)` | same | exit 1, 1 failed |
| F2-limit | `_UNBOUNDED_LIMIT = 6` | `-k unbounded` | exit 1, 1 failed |
| F2-compare | `or unbounded > _UNBOUNDED_LIMIT` removed | same | exit 1, 1 failed |
| F2-depth | recursion into sub-patterns to `total += 0` | same | exit 1, 1 failed |
| F2-lazy | `MIN_REPEAT` left out | same | exit 1, 1 failed |
| F2-max | `av[1] == constants.MAXREPEAT` to `av[0] != av[1]` | `-k known_limit` | exit 1, 1 failed |
| F3-year | year check to `if False:` | `tests/ingest/test_metadata.py -k relative_to_the_ingestion` | exit 1, 1 failed |
| F3-parsers | `PARSERS` line deleted | same | exit 1, 1 failed |
| F3-base | `RELATIVE_BASE` line deleted | same | exit 1, 1 failed |
| F3-future | `PREFER_DATES_FROM` `past` to `future` | same | exit 1, 1 failed |
| F4-prefix | extractor without `{parser_name}@{parser_version}/` | `-k extractor` | exit 1, 1 failed |
| F4-ver | extractor without `@{parser_version}` | same | exit 1, 1 failed |
| F5-utcday | `w.date() not in _KNOWN_DEFAULTS and` removed | `-k implausible` | exit 1, 1 failed |
| F5-west | the 12-hour clause removed | same | exit 1, 1 failed |
| F5-width | `_ZONE_WEST = timedelta(hours=11)` | same | exit 1, 1 failed |
| F5-midnight | the old midnight-only rule restored | same | exit 1, 1 failed |
| F15-edge | `start > ...` to `start >= ...` | same | exit 1, 1 failed |
| F6-cap | cap 50 to 200 | `-k tags` | exit 1, 2 failed |
| F6-manual | every tag flagged manual | same | exit 1, 1 failed |
| F6-merge-manual | root tags left out of the manual list | same | exit 1, 2 failed |
| F7-config | `_NOT_DOCUMENT_FORMATS` empty | `-k title_order` | exit 1, 1 failed |
| F7-code | `code:` exclusion removed | same | exit 1, 1 failed |
| F7-docs | only `pdf` extensions kept | same | exit 1, 1 failed |
| F8-z | `_PDF_DATE_RE`'s `Z` suffix reverted | `-k pdf_date_forms` | exit 1, 1 failed |
| F9-drop | `if m.end() > limit` to `if m.start() >= limit` | `-k body_scan` | exit 1, 1 failed |
| F9-window | `finditer(text, 0, limit)` (HEAD's form) | same | exit 1, 1 failed |
| F14-default | `ingest.pdf.heading_size_ratio` default `1e16` in `fingerprint.py` | `tests/ingest/test_fingerprint.py -k float_defaults` | exit 1, 1 failed |

Changed tests and their clauses:

- **`test_implausible_rule_applies_to_every_kind_and_precision__ING_161`.** Its old clause "1980-01-01T10:00:00Z keeps 0.95" is reversed on purpose (Task 25 deviation 5, rejected by the audit). The other old clauses (a, b, d, the 1970 and 1601 file times) are kept and still fail on their faults.
- **`test_tags_normalized_capped_and_merged__ING_183`.** Its old clause "each origin keeps its first 50" is replaced on purpose (the audit's 50 per document). Lowercasing, trimming, 64 characters, merge order, duplicates and the counted bad rules are kept.
- **`test_dateparser_and_langid_errors_leave_null__DAT_031`.** Only the `base=` argument changed.
- **Other changed tests.** `test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090` gained the extractor's parser form. The pdf-forms, body-scan and title tests only gained cases.

## Commands and results

| Command | Result |
|---|---|
| `uv run ruff check` on the five files | All checks passed, exit 0 |
| `uv run ruff format` on the five files | exit 0 (5 files formatted, after one wrap) |
| `timeout 600 uv run pytest -n 0 -q tests/ingest/test_metadata.py tests/config/test_keys_ingest.py tests/ingest/test_fingerprint.py --durations=5` | 73 passed in 1.96 s, exit 0; slowest new or changed test 0.22 s (none marked) |
| `timeout 900 uv run pytest --suite pipeline --suite config -q` | exit 1: 56 failed, 1,427 passed. Every failure is in an untracked file of another agent's task: `tests/ingest/parsers/test_code.py` 24, `tests/ingest/test_codechunk.py` 28, `test_markdown.py` 2, `test_csv.py` 1, `test_rtf.py` 1. An earlier run showed the same pattern, 110 failures in other agents' untracked files. None is in a file I changed |
| `timeout 900 uv run pytest --serial --suite pipeline --suite config -q` | 4 passed, exit 0 |
| `uv run pytest -n 0 tests/ingest/parsers/test_markdown.py::test_front_matter_feeds_the_metadata_step__DAT_003__ING_170__ING_181__ING_183` | 1 passed (that agent already passes `parser_name` and `parser_version`) |
| `uv run pytest tests/docs/test_publishable.py -n 0` | 167 passed, exit 0 (run after this report was written) |

I did not run the full tree (`uv run pytest`) or Python 3.12. Other agents had half-written untracked files in the tree, so I ran only my two suites; the coordinator runs the whole tree and 3.12.

## Other callers of the changed code

| Changed code | Other callers or paths | Covered by | Failure moved elsewhere? |
|---|---|---|---|
| `MetadataContext` (two new required fields) | `tests/ingest/parsers/test_markdown.py` (another agent's untracked test); Task 27 (not written) | that test passes with the fields | Task 27 must pass `Parser.name` and `Parser.version` |
| `Metadata` (`manual_tags`) | constructed only in `extract_metadata`; read by Task 27 (not written) | `test_manual_tags_kept_apart_from_recomputed_ones__ING_183` | Task 27 must store `manual_tags` on the source and pass them back as `call_tags` at the next version |
| `_Dates` (`base`) | only `metadata.py` and its test | `test_dateparser_and_langid_errors_leave_null__DAT_031` and the F3 test | No. Texts without a stated year (an 8-digit `20210312`, an epoch timestamp) from a parser now give no candidate and are counted; no bundled parser is known to give them |
| `_scope_rules_problem` | registry `validate` at write (user, corpus layers, `corpus_configure`) and at load (CFG-110) | the pattern-compile test, the unknown-field test, `test_pattern_validators_do_not_swallow_unknown_errors__CFG_103`, the new F2 test | No |
| `ingest.tags.path_rules` validator | same write and load paths; `fingerprint.options_for`; `metadata._tags` | the two new tag-rule tests; fingerprint tests use valid values through `IngestSettings` | An `IngestSettings` built by hand with a date in a tag rule still makes `processing_fingerprint` raise `TypeError`. Only the snapshot builds it in production, and the snapshot is now checked |
| `_plausible`, `_body_dates`, `_usable_title`, `_PDF_DATE_RE`, `_tags` | only `extract_metadata` | the tests above | No |

## Deviations and assumptions

1. **The plan's "Interfaces" change (F6, F4).** `Metadata` gains `manual_tags: tuple[str, ...]` after `tags`. `MetadataContext` gains required `parser_name` and `parser_version`, and its `call_tags` comment now says it also carries the source's stored manual tags. The plan's interface line for `Metadata` no longer lists every field. Task 27 is the only consumer and is not yet written.
2. **F1, missing fields.** A tag rule with no `glob` or no `tags` is still accepted at write and counted at extraction. Spec 03 ING-183: "A rule without a text `glob` or without `tags` in either form is skipped and counted as a failed rule". This also keeps spec review F11 ("Kept").
3. **F1 and F2, a non-table entry.** It is refused by the registry's item-type check before the rule check runs, with `detail.expected` `"list of values"` (the registry's text, in `config/registry.py`, outside this batch's files).
4. **F2, "unbounded".** This means a repeat with no maximum, the audit's words ("more than one unbounded repeat"). Repeats with a stated maximum are not counted, so `[^/]{0,4096}[^/]{0,4096}x` passes; that is a known limit with a test. Measured on this machine, one unbounded repeat over a path of `a` characters costs 0.003 s at 4,096 characters (`[^/]*!` and `.*!`).
5. **F3, the year rule.** A text `dateparser` reads must hold four digits standing alone, or be a whole numeric day-month-year with a two-digit year. Spec 03 says nothing of this; it is the audit's "a value with no year gives no candidate". A two-digit year depends on `ingested_at` (the century before it), never on the clock. PDF `D:` dates are read by their own pattern as before.
6. **F4, the extractor's form.** `<parser_name>@<parser_version>/metadata@1/dateparser@<version>`, from spec 01 ("name and version") and DAT-092. The file-time candidates keep `metadata@1`, so after reprocessing under a new parser version their rows are identical to the old ones. Task 27 should not add a second identical file-time row; I assume DAT-092's "adds rows" means candidates whose extractor changed.
7. **F5.** The audit's "any time of that local day (UTC-12 to UTC+14)" is implemented as "the UTC date, or the UTC date 12 hours earlier, is a known default". East of UTC gives 1979-12-31 UTC, which the before-1980 rule already catches.
8. **F7, which extensions count.** Document-file extensions are every format's except `code:*`, `json`, `yaml` and `xml`, plus `.doc .dot .ppt .xls .odt .ods .odp .pages .key .numbers .tmp`. CSV, TSV, log, image and notebook extensions stay, because those files are not code or configuration. The extra U15-F7 suggestion "or equals the source's own file name" was not adopted (the audit did not ask for it).
9. **F9.** A date-time whose time the limit cuts gives no candidate, not the date part alone. The audit: "a date cut by the scan limit gives no candidate".
10. **F14.** The test checks both the table's defaults and the registry's defaults for the four float keys. It does not bound configured values; the audit asks only for the defaults.

## CH rows proposed

None. I edited no plan, spec or kickoff. The coordinator may want a plan row for deviation 1 (the `Metadata` and `MetadataContext` interface lines).

## Not done

- The full tree and Python 3.12 were not run (see "Commands and results").
- U15-F10, F11, F12, F13 were out of scope (spec wording, accepted, or deferred per the audit).

## Behaviour for the spec

For the `spec-writer`. This is what the code does now.

**ING-181, path rules (write and load).** Every refusal is `CFG_VALUE_INVALID` (CFG-121), message `The value for ingest.scope.path_rules is not valid.`, with no value echoed (CFG-123). `detail.expected` by case:

| Entry | `detail.expected` |
|---|---|
| not a table | `list of values` (the registry's item-type check) |
| a field other than `glob`, `regex`, `key`, `value` | `list of tables whose only fields are glob, regex, key and value, each text` |
| a field that is not text | `list of tables whose <field> is text` |
| a `regex` that does not compile, or nests or counts past what `re` holds | `list of tables whose regex compiles` |
| a `regex` SEC-065's check refuses (a repeat of varying count inside a repeat whose maximum is above 1, or an alternation of more than single characters under such a repeat), or one with more than one unbounded repeat | `list of tables whose regex has no repeat of varying count inside a repeat, no alternation under a repeat and at most one unbounded repeat (*, + or {n,}); spell the group out or use a character class, and match a path segment with one [^/]+` |

- **The regex limit.** At most one repeat with no maximum (`*`, `+`, `{n,}`, greedy, lazy or possessive), counted anywhere in the pattern: groups, alternations, lookarounds and conditionals.
- **Remaining limits.** Repeats with a stated maximum are not counted, so several large bounded repeats still pass. One unbounded run before a missing literal costs time quadratic in the path length (about 3 ms at 4,096 characters here).
- **At load.** A layer holding a refused value is an invalid value (CFG-110): that layer's whole list is ignored.
- **At extraction (unchanged).** A rule with no `key` or an empty one, no `value`, neither `glob` nor `regex`, or a `value` the regex cannot expand (a missing capture, a bad escape) gives no hint, and is counted as `scope_rule` in `Metadata.failures`.

**ING-183, tags.**

- **Sources and order.** Call, root, `ingest.tags.path_rules`, then the document's `tags` and `keywords` properties (front matter, Office core `keywords`).
- **Normalizing.** Each tag is lowercased and trimmed, and cut to 64 characters, not dropped. Each tag appears once, at its first place.
- **The cap.** At most 50 tags per document over the merged list; the first 50 in that order are kept, so manual tags come first.
- **Manual tags.** `Metadata.manual_tags` holds the call and root tags as they stand in the capped list. The step that stores metadata keeps them on the source and passes them back as call tags at the next version. Rule and property tags are recomputed per version.
- **Refused at write and load** (`CFG_VALUE_INVALID`, message `The value for ingest.tags.path_rules is not valid.`):

| Entry | `detail.expected` |
|---|---|
| not a table | `list of values` |
| a field other than `glob` and `tags` | `list of tables whose only fields are glob (text) and tags (a list of text or one text)` |
| a `glob` that is not text (a TOML date-time included) | `list of tables whose glob is text` |
| `tags` that is not text or a list of text (a TOML date or time, or a list holding one) | `list of tables whose tags is a list of text or one text` |

- **Not refused at write.** A rule with no `glob` or no `tags` is skipped and counted as `tag_rule` at extraction.
- **At load.** A refused value is an invalid value (CFG-110).

**ING-170, the extension rule.** A value is unusable when it ends in a document-file extension, compared without regard to case. That is the extensions of ING-117's formats other than code (`code:*`) and configuration or structured data (`json`, `yaml`, `xml`), plus `.doc`, `.dot`, `.ppt`, `.xls`, `.odt`, `.ods`, `.odp`, `.pages`, `.key`, `.numbers`, `.tmp`. So "Learning Node.js", "Using config.yaml" and "web.xml" are usable, while `x.pdf`, `Quarterly Report v2.docx`, `notes.md`, `d.csv` and `scan.jpg` are not. The heading source is the first usable level-1 heading (spec review F2; unchanged code).

**ING-160, ING-161 and section 10.1, the date rules.**

- **Reading.** Dates are read relative to the ingestion time, never the clock. A relative expression (`today`, `2 days ago`, `1000 days ago`) is not a date. A text from a parser or the body gives a date only when it states its year: four digits standing alone, or a numeric day-month-year with a two-digit year. A two-digit year is read in the century before the ingestion time. A parser's text that gives no date is counted as `date_unparsed`.
- **PDF dates.** `D:YYYY...` with every part after the year optional. The zone is `Z` (optionally followed by `00'00'`, `00'00`, `00'`, `00` or `'`) or `+HH'mm'` / `-HH'mm'`.
- **Body scan.** `body_mention` reads the first `ingest.dates.body_scan_chars` characters. A date or date-time that the limit cuts gives no candidate.
- **The implausible rule (ING-161).** Confidence 0.1 for a date before 1980, a date later than one day after ingestion (exactly one day is not later), or a known default. A default is a date-only value equal to 1970-01-01, 1601-01-01 or 1980-01-01. A date-time is a default when it falls on such a date in some zone from UTC-12 to UTC+14 (in UTC: on that date, or up to 12 hours into the next). A year or month value is never a default.
- **The extractor (DAT-092).** Candidates from the parse (a parser's dates and body mentions) carry `<parser name>@<parser version>/metadata@1/dateparser@<version>`; `fs_mtime` and `fs_birth` carry `metadata@1`. Re-extraction under a new parser version therefore gives new extractor values for the parse's candidates.
- **Floats (U15-F14).** The float keys of section 4's `options` table have defaults below 1e16 (4.0, 3.0, 1.15, 0.5), where "shortest form with `.0` when whole" is unambiguous.
