# M1 P2 Task 25: Metadata

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, "Task 25: Metadata" (unit U15, wave 5).
Requirements: ING-160, ING-161, ING-170, ING-172, ING-181, ING-183, MST-202, DAT-031 (the
wrappers' null-and-count rule), DAT-090, DAT-091. Nothing is committed.

## Handed-over items

| Item | How it was met | Test |
|---|---|---|
| T9-2: the fields of an `ingest.scope.path_rules` entry are unnamed in ING-181 | The registry refuses an entry with a field other than `glob`, `regex`, `key`, `value`; each of the four must be text when present. The refusal's `detail.expected` names the four fields. Proposed ING-181 wording below | `tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_unknown_fields_and_nested_quantifiers__ING_181__SEC_065` (fields `tags`, `extra`, `id`, `reason`, `Key`; non-text `key`, `value`, `regex`) |
| U4-F3: `ingest.scope.path_rules` accepts a catastrophic regex | The checker calls `nested_quantifier` and `repeated_alternation` of `security/secrets.py`, the checks `load_rules` applies to the secret rules; no second check exists. The refusal carries SEC-065's hint ("spell the group out or use a character class") in `detail.expected`; the message and detail do not carry the regex (CFG-123) | the same test: `^(a+)+$`, `(a*)*b`, `(?:\w+\.)+$`, `^(a|a)*$`, `(?:ab|cd)+` refused on the user and corpus layers; `(?:[0-9a-f]{4}-){3}` and `^(?:a+)?$` accepted |

Only the `ingest.scope.path_rules` checker (`_scope_rules_problem`, with two new constants) and its
test were changed in the config files. The `tests/config/test_keys_ingest.py` test that stubs
`keys_ingest.re` to show an unknown error propagates still passes: the checker keeps its own
`re.compile` call.

## Files

- Created: `src/retrellysrag/ingest/metadata.py`, `tests/ingest/test_metadata.py` (22 tests).
- Changed: `src/retrellysrag/config/keys_ingest.py` (`_scope_rules_problem`),
  `tests/config/test_keys_ingest.py` (one test added).
- No new dependency; `dateparser` 1.5.1 and `py3langid` 0.4.0 were already locked. No download.

## What `ingest/metadata.py` gives

`extract_metadata(parsed, text, ctx) -> Metadata`, a pure function (the clock is `ctx.ingested_at`).
Types: `DateCandidate` (a draft with no identifiers; Task 27 adds `candidate_id` and
`source_version_id`), `ScopeHint(value, origin)` with `as_json()`, `MetadataContext`, `Metadata`.

`MetadataContext` fields (Task 27 fills them): `rel_path` (posix, under the root), `format_id`,
`settings: IngestSettings`, `ingested_at` (aware), `call_tags`, `root_tags`,
`scope_keys` (default: spec 08's list), `source_mtime_ns` and `birthtime` (both optional).

### Error boundaries (the plan's third-party row)

| Wrapper | Listed exceptions | Result | Real input in the test |
|---|---|---|---|
| `dateparser` | `OverflowError`, `ValueError` | no candidate, `failures["dateparser"]` | `0001-01-01T00:00:00+05:00` (OverflowError), a parser built for language `xx` (ValueError) |
| `py3langid` (model load and `classify`) | `OSError`, `EOFError`, `lzma.LZMAError`, `zipfile.BadZipFile`, `ValueError` | language null, `failures["langid"]`, a failed load is not cached | missing file and a directory (OSError), truncated (EOFError), garbage (LZMAError), a zip signature with no archive (BadZipFile), plain bytes and an npz lacking the layout keys (ValueError) |
| path rule template and regex | `re.error`, `IndexError` | rule skipped, `failures["scope_rule"]` | `\g<nope>` (IndexError), `\q` (re.error) |
| file time | `OverflowError`, `ValueError` | no candidate, `failures["date_unparsed"]` | `source_mtime_ns = 10**30`, a birth time past year 9999 in UTC |

Any other exception propagates: tested for `dateparser` (`RuntimeError` from `get_date_data`),
`py3langid` (`RuntimeError` from `classify`) and the path rule (`RuntimeError` from `re.search`).
Other counts: `date_unparsed` (a parser's date text that is no date), `tag_rule`.

## Requirement IDs now covered by passing tests

ING-160, ING-161, ING-170, ING-172, ING-181, ING-183, MST-202, DAT-031 (wrapper rule), DAT-090,
DAT-091; ING-181 (config side) and SEC-065 (path rules) in `tests/config`. The plan's map rows
name these tests, all present: `test_every_candidate_stored_with_fields_no_winner__ING_160__DAT_090`,
`test_implausible_dates_get_low_confidence__ING_161`, `test_kind_outside_table_refused__DAT_091`,
`test_title_order_and_unusable_values__ING_170`, `test_language_rule_thresholds__ING_172`,
`test_scope_hint_sources_strongest_wins__ING_181__MST_202`,
`test_tags_normalized_capped_and_merged__ING_183`,
`test_dateparser_and_langid_errors_leave_null__DAT_031`. Fourteen more tests in the file cover
the extra clauses (listed in the file).

## Red run (step 1)

Written before the module existed (the draft of the module was set aside until the red run):

```
$ uv run pytest -n 0 tests/ingest/test_metadata.py ...
ImportError: cannot import name 'metadata' from 'retrellysrag.ingest'
```

That is an API red only. The behaviour red is the planted-fault table below (every behaviour of
the module fails its test when changed). For the config test, run on the committed
`keys_ingest.py` in a scratch worktree:

```
FAILED tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_unknown_fields_and_nested_quantifiers__ING_181__SEC_065
  Failed: DID NOT RAISE RagError          (entry with the field `tags`)
FAILED test_nested_only                    (a one-off test of `^(a+)+$` with SEC-065's hint)
  Failed: DID NOT RAISE RagError
```

## Guards, tests and mutants

Every row was run: the module and test file copied into a scratch worktree of `HEAD`
(`git worktree add --detach`), one line of `src/` changed, then
`PYTHONPATH=<worktree>/src .venv/bin/python -m pytest -n 0 -q <test file>`; the worktree is
removed. "Fails" means the named test failed. The runner applied 106 mutants in three batches, then re-ran the six that survived after the test changes.

| Guard or branch | Test | Mutant (one-line change) and result |
|---|---|---|
| Body cap (ING-160) | `test_body_mentions_capped_highest_confidence_kept__ING_160` | `out[:keep]` to `out[:keep + 1]`: fails; sort by lowest confidence: fails (also the attempts test) |
| Scan length | `test_body_scan_stops_at_the_configured_length__ING_160` | `finditer(text, 0, limit)` to `finditer(text)`: fails |
| Bounded attempts, likeliest first | `test_body_attempts_are_bounded__ING_160` | no `ATTEMPTS` cut: fails; order by position: fails |
| Body confidence scale | `test_body_confidence_scale__ING_160` | labeled 0.6, bare window 3000, penalty 0.1, floor 0.0, no ambiguity check, ambiguity on equal day and month, label window 0: each fails |
| Date value and precision | first test, `test_pdf_date_forms_keep_their_precision__ING_160` | PDF precision always `day`: fails; date-time not converted to UTC: fails |
| ING-161 bounds | `test_implausible_dates_get_low_confidence__ING_161`, `..._applies_to_every_kind_and_precision__ING_161` | `<= 1980`, 1979, future bound two days, no future bound, 1980-01-01 removed from defaults, default at any time of day, rule off: each fails |
| Kind table (DAT-091) | `test_kind_outside_table_refused__DAT_091` | the check in `DateCandidate.__post_init__` removed: fails; the check in `extract_metadata` removed: fails (a date text that is no date still raises) |
| Title order and values (ING-170) | `test_title_order_and_unusable_values__ING_170` | parser title after heading, any heading level, no first-line source, first line for code formats, front matter not skipped, limit 119 and 121, tool prefix, file name extension, `Untitled`, alphanumeric rule, whitespace collapse, file name stem: each fails |
| Author | `test_author_is_the_parsers_author_or_null__ING_170` | no trim: fails |
| Language thresholds (ING-172) | `test_language_rule_thresholds__ING_172`, `..._first_5000_characters_only__...`, `..._probability_of_one_half__...` | 199 and 201 characters, 0.4 and 0.6, no strip, whole text, 4000 and 6000 characters, switch ignored, prose gate removed, only `json` structured, ISO check removed, raw (non-normalized) score: each fails |
| langid wrapper (DAT-031) | `test_dateparser_and_langid_errors_leave_null__DAT_031` | `except Exception`: fails; each of `OSError`, `EOFError`, `LZMAError`, `BadZipFile`, `ValueError` removed from the list: each fails; count removed: fails; failed load cached: fails |
| dateparser wrapper (DAT-031) | same test, `test_file_times_are_utc_and_out_of_range_ones_counted__ING_160` | `except Exception`, no `OverflowError`, no `ValueError`, count removed, no language fallback, unparsed text not counted, file time `OverflowError` not caught: each fails |
| Scope hints (ING-181, MST-202) | `test_scope_hint_sources_strongest_wins__ING_181__MST_202`, `test_scope_rules_that_cannot_apply_are_counted_not_fatal__ING_181`, `test_scope_rule_errors_outside_the_listed_ones_propagate__ING_181` | path beats metadata, wrong origin, last rule wins, `metadata_keys` ignored, `scope_keys` ignored, glob case-insensitive, template not expanded, `re.match` for `re.search`, no `IndexError`, no `re.error`, `except Exception`, non-scalar values, blank value, empty key accepted, non-table rule uncounted: each fails |
| Tags (ING-183) | `test_tags_normalized_capped_and_merged__ING_183` | no lowercase, no trim, 63 or 65 characters, 49 or 51 per source, cap over the merged list, front matter first, no `keywords`, no split, unmatched glob applied, call or root tags dropped, uncounted bad rule: each fails |
| `properties` passed through | `test_metadata_is_a_pure_function_of_its_inputs__ING_181` | `properties={}`: fails |
| Config: unknown field | the config test | check removed: fails |
| Config: nested quantifier and alternation | same | `nested_quantifier` dropped, `repeated_alternation` dropped, both dropped, hint text cut, only the first entry checked, `except Exception`: each fails (`except Exception` fails `test_pattern_validators_do_not_swallow_unknown_errors__CFG_103`) |
| Config: text fields | same | key and value not checked for text: fails |

One mutant survived: `merged.setdefault(tag)` to `merged[tag] = None` in `_tags`. It keeps the
same order and keys, so it is equivalent, not a missing test.

Two mutants survived the first run and led to test changes, then died: parser title whitespace
collapse (added `"  Spaced \n  Title\t"`), and the 4000-character language limit (added a
neutral 4000-character prefix followed by German).

## Planted-fault record for each changed test

All of this task's tests are new (no test was merged, sped up or rewritten). The one existing file
changed, `tests/config/test_keys_ingest.py`, gained a test and lost none. The existing tests
there that read the same checker still pass (`test_pattern_keys_refuse_values_that_do_not_compile__CFG_103`,
`test_pattern_validators_do_not_swallow_unknown_errors__CFG_103`); the second fails on the
`except Exception` mutant above.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -n 0 tests/ingest/test_metadata.py tests/config/test_keys_ingest.py -q` | 50 passed |
| `uv run pytest --suite config` | 241 passed |
| `uv run pytest --suite pipeline` | 1064 passed (31.9 s), includes the 22 new tests and the files of the parallel tasks present at the time |
| `uv run pytest --serial --suite pipeline --suite config` | 4 passed |
| `uv run pytest tests/tools/test_timing_scan.py tests/docs/test_publishable.py -n 0` | 172 passed (before this report was written) |
| `uv run ruff check` and `uv run ruff format --check` on the four files | clean |

Python 3.13.18 (the project's `.venv`). Not run: Python 3.12 (the coordinator's), the full
parallel run and the full serial run (other agents were working in the tree; only the `pipeline`
and `config` suites were run). Every new test is unmarked and under 0.3 s (slowest: 0.22 s).
`tests/docs/test_publishable.py` was run again after this file was written (result below).

## Deviations and assumptions

Each reads a spec text.

1. **Body dates do not use `dateparser.search.search_dates`.** Spec 03 10.1: "`dateparser` over the
   first `ingest.dates.body_scan_chars` characters". `search_dates` read "We", "may" and "today"
   as dates and answers relative to the clock (which CFL-019's pure-function rule excludes). A
   pattern finds text shaped like an explicit date (ISO, numeric, day-month-year and month-day-year
   with any month word, month and year) and `dateparser.date.DateDataParser` parses each string
   with the detected language and English, `PREFER_DATES_FROM = 'past'`, UTC. Tested:
   `test_body_dates_are_explicit_and_independent_of_the_clock__ING_160`. Limit: a bare year or a
   relative phrase is not a mention.
2. **The ambiguity penalty never goes below 0.2.** Spec 10.1 says "other 0.2; ambiguous day-month
   order minus 0.2" and gives the range 0.2 to 0.7. Read literally the two disagree (0.0 against a
   0.2 floor); the range wins, and 0.1 stays free for ING-161's implausible dates. Proposed spec
   wording below.
3. **Labels** are exactly the spec's: "last updated", "effective" (also "effective date"),
   "revised", "as of", "date", optionally followed by "on", a colon or a dash, immediately before
   the date (48-character window). "Updated" alone is not a label.
4. **`found_in` and `raw_text` of file times**: `filesystem` and null. The `fs_mtime` and `fs_birth`
   candidates are produced here from `ctx.source_mtime_ns` and `ctx.birthtime` (spec 10.1 lists
   them; the plan's test line says "metadata, path and body candidates", read as the file's own
   times). Both are optional, so Task 27 may omit them if it makes them elsewhere; a duplicate
   would need one of the two to stop. `git_*` and `http_last_modified` kinds are accepted from a
   parser with the table's confidence but nothing produces them in M1.
5. **ING-161 and precision.** The bound is measured at the start of the period (a month or year
   is late when its first instant is more than a day after `ingested_at`). The known defaults are
   dates at midnight (or date-only): `1980-01-01T10:00:00Z` is not a default. Year-precision
   `1979` is before 1980; `1980` is not.
6. **Title.** A parser's `ParseResult.title` stands for ING-170's sources 1 to 5 (each format has
   one; the parser applies the order inside its format); then the first level-1 heading that is
   usable; then the first non-empty line of up to 120 characters; then the file name stem. The
   first line is the document's first non-empty line only: a longer one is skipped to the file name,
   no later line is tried. The line source is for prose formats only (not `code:*`, `json`,
   `yaml`, `xml`, `csv`), and starts after a block flagged `native.front_matter`. Unusable values:
   empty, no letter or digit, ends in a known file extension (every extension of `FORMATS` plus
   `.doc .dot .ppt .xls .odt .ods .odp .pages .key .numbers .tmp`), `Microsoft Word|Excel|PowerPoint|Publisher|Visio|Outlook -...`,
   `Untitled` (and `Untitled document 2`). The last is my addition to the spec's two examples.
7. **Author** is `ParseResult.author` trimmed and with white space collapsed; no fallback to
   `properties` (ING-170's order is applied by the parser). Task 20's front-matter test must put
   `author` there.
8. **Properties the extractor reads** (Tasks 18 to 21 must supply them): scope hints and tags read
   `ParseResult.properties` by exact key name (`version`, `project`, `tags`, `keywords`, the
   configured `metadata_keys`); `tags` and `keywords` are a list of text or a text split at `,` and
   `;`. `Metadata.properties` is `dict(parsed.properties)`.
9. **Language** is detected on the first 5,000 characters of the extracted text (code blocks inside
   a prose document included), and the 200-character minimum counts the stripped sample.
   `py3langid` runs with `norm_probs=True` through `LanguageIdentifier.from_model_file`, and a code
   that is not two letters (`zxx`, `und`) gives null. Prose formats are every format except
   `code:*`, `json`, `yaml`, `xml` and `csv` (a notebook counts as prose).
10. **Tags**: a tag longer than 64 characters is cut to 64 (not dropped); the 50 limit applies to
    each of four sources (call, root, path rules, front matter); the merged order is call, root,
    path rules, front matter. A manual-versus-recomputed split is not in `Metadata.tags`: `FoundFile.tags`
    already merges call and root tags (ING-012), so Task 27 may pass it as `root_tags`.
11. **Shapes not in the plan's interface**: `Metadata.failures` (mapping of counts, default empty)
    and the `MetadataContext` fields above. `ingest.tags.path_rules` entries are read as
    `{glob, tags}` (`tags`: a list of text or one text), matching `tests/ingest/test_fingerprint.py`; a
    malformed entry is skipped and counted. The path rule glob is `fnmatch.fnmatchcase` over the
    relative path (as the secret allow-list's `path_glob`), so `*` crosses `/`.
12. **A registry check of `ingest.tags.path_rules` entries does not exist** (item type table only);
    not in this task's scope. Proposed as a follow-up with the ING-183 wording below.
13. **Process-wide state**: the identifier cache `_IDENTIFIER` fills on first use; tests change it
    only through `monkeypatch` and assert it is restored.
14. The title and `properties` are not shortened or size-checked here; a parser that returns a
    huge title is Task 15's limit to enforce.

## Proposed spec text (not edited)

**ING-181** (spec 03 section 10.3), replace the source (2) clause by: "(2) `ingest.scope.path_rules`,
each a table whose only fields are `glob` or `regex` (a `glob` is matched case-sensitively against
the relative path, a `regex` is searched for in it), `key` and `value` (all text; the `value` of a
`regex` rule may use its captures, `\g<name>` or `\1`); for example `docs/v(?P<version>[0-9.]+)/`
with `key = 'version'` and `value = '\g<version>'` gives `version` (origin `path`). The first rule
that gives a key wins. An entry with any other field is refused with `CFG_VALUE_INVALID`, and a
`regex` that SEC-065's check refuses (a repeat inside a repeat, an alternation under a repeat) is
refused the same way, with the hint to spell the group out or use a character class (CH-NNN)."

**ING-183**: after "`ingest.tags.path_rules` (glob to tags)" add: "each a table with a `glob` and
`tags`, a list of text or one text".

**Spec 03 section 10.1, `body_mention` row**: after "ambiguous day-month order minus 0.2" add
"(never below 0.2)".

## Proposed CH rows

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-NNN | 2026-12-17 | `docs/specs/03-ingestion.md` (ING-181) | Names the fields of an `ingest.scope.path_rules` entry (`glob` or `regex`, `key`, `value`), the capture syntax, first-rule-wins, and the refusals (unknown field; SEC-065 regex check) | Deferred T9-2 and U4-F3; the checker of `keys_ingest.py` enforces them (Task 25) |
| CH-NNN | 2026-12-17 | `docs/specs/03-ingestion.md` (ING-183) | Names the fields of an `ingest.tags.path_rules` entry (`glob`, `tags`) | Task 25 reads that shape; `tests/ingest/test_fingerprint.py` already uses it |
| CH-NNN | 2026-12-17 | `docs/specs/03-ingestion.md` (section 10.1, `body_mention`) | The ambiguity penalty never takes a body confidence below 0.2 | The row's own range is 0.2 to 0.7 (Task 25, deviation 2) |

## Not done

- Python 3.12 run, the full parallel run and the full serial run: left to the coordinator (other
  agents were editing the tree).
- No registry check for `ingest.tags.path_rules` entries (item 12 above).
- Nothing committed.
