# M1 P2 fix batch FB-U18d: linear record placing, whole-word header keywords, one finding a secret (U18-T1 to U18-T6)

| | |
|---|---|
| Batch | FB-U18d (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 23; secret masking of Task 27) |
| Review | `docs/plans/reviews/m1-p2-u18.md`, "Re-review of FB-U18c" (U18-T1 to U18-T6) and "Audit of the re-review of FB-U18c" (owner's decision on T2, 2026-12-19) |
| Files | `src/retrellysrag/ingest/tables.py`, `tests/ingest/test_table_masking.py`, `tests/ingest/test_tables.py` (no other file touched) |
| Result | All six findings fixed, tests first. Every new test was red at `HEAD` (behaviour red through an API shim, below) or fails on its planted fault; 52 planted faults run, every non-equivalent one killed. The owner's invariant held over 6,000 more random tables. Nothing committed |

## What changed

| Finding | Change |
|---|---|
| U18-T3 | `chunk_table` takes the unmasked text as well (`unmasked=`, keyword-only and required; a length that differs from the masked text raises `ValueError`). `_masked` and every matcher read a row's places in the **unmasked** text, exactly, and star a cell character where the masked text **differs** from it there. A `*` the document holds is never taken for a mask. A row with no place is starred whole only when the masked text differs from the unmasked text in that row. |
| U18-T1 | Because rows are read in the unmasked text, a CSV record has one reading per delimiter: a field is quoted exactly when its text starts with `"` (the CSV dialect's rule). Each field is read once, so the cost is linear and the star lists cannot duplicate. The readings that met and joined are gone, and so is the four-reading cap. See deviation 1 for why this replaces option B. |
| U18-T2 | Owner's rule. `_header_keyword` tests each header cell for a keyword of the secret rules standing as a whole word or as the whole name. Case is ignored. Every character that is not an ASCII letter or digit counts as `_`, and a lower-case letter or digit followed by an upper-case letter is a word break. So `api_key`, `API Key`, `apiKey`, `APIKEY`, `token`, `password`, `access_token`, `accessToken` and `Client Secret` qualify; `Author`, `tokens`, `Secretary` and `Authority` do not. In a table whose header qualifies, each body row is scanned on its own line: that keyword, a space, then the row. Findings in the row are kept. There is no allowance and no cut-off. The header-and-row lines now keep only findings in the header (U18-D3), never in the rows. The shared rules are unchanged; see deviation 2 for where the keyword list comes from. |
| U18-T4 | The single-row header lines share one allowance for the whole text: twice all tables' text plus 64 Ki characters, spent table by table. |
| U18-T5 | A test for each of the three surviving faults (table below). |
| U18-T6 | `scan_with_table_context` returns `list[SecretPlaces]`, one entry per secret. `finding` is the stored ING-094 row: the rule and the earliest place a reading of the rules found the secret. `places` holds every span masked for it. The new `masking_findings(secrets)` gives the findings to mask the text with. Findings are grouped by `_secrets` (union-find): findings of one rule that overlap form one secret, and findings that mask the same cell character at different places form one secret. A place of that character that the rules left in clear becomes a place of each rule's secret. Different rules stay separate secrets, as `scan` gives them. The masking result is the union of the spans masked before. |

The new contract is written in the docstrings of `SecretPlaces`, `masking_findings` and `scan_with_table_context`.

## Items handed over and how each was met

| Item (audit) | How met | Test |
|---|---|---|
| T1: option B, linear, same union of stars; review probe and a grown form, time and memory bound | Rows are read in the unmasked text, so there is one reading and the stars are exact (deviation 1) | `test_an_ambiguous_masked_record_costs_linear_memory__ING_103[csv_18, csv_60, matcher_40]`: the scan and `chunk_table` together trace a peak under 8 MB and finish under 10 s (measured: well under 1 s); cell lengths are kept. `test_a_masked_record_is_read_once__ING_103` checks that the work is linear |
| T2: whole word or whole column name; applied in the context step, not the shared rules | `_header_keyword`, `_table_keyword`, keyword-prefixed body lines | `test_a_header_keyword_inside_a_word_masks_no_body_row__SEC_060__U18_D3[markdown, csv × Author, tokens, Secretary, Authority]` (the `Author` and commit-hash case is not masked); `test_a_whole_word_header_keyword_masks_its_body_rows__SEC_060__ING_144[12 names]`; `test_header_keywords_are_the_rule_file_keywords__SEC_060` |
| T2: each body row with only its header line, linear, no cut-off; 3,000-row `api_key` CSV masked to the last row | Body lines are the keyword, a space and the row | `test_a_whole_word_header_keyword_reaches_the_last_of_3000_rows__SEC_060__ING_103` (the review's shape: header `api_key,user,<200 characters>`). 1,992 tokens stay clear at `HEAD`; 0 now |
| T2: the U18-D3 header-token cases still pass | Header lines keep header findings | `test_header_token_masked_in_every_chunk_text__SEC_060__ING_142[csv, markdown, office, office_wide]` unchanged and passing |
| T3: `_masked` given both texts; the block-quote `**done**` case | `unmasked=`; comparison of the masked and unmasked texts | `test_a_literal_star_in_a_table_masks_nothing__ING_144__SEC_071[markdown_quote, markdown, csv, office]`; `test_a_cell_is_starred_wherever_the_masked_text_differs__ING_144[csv, markdown, office]` |
| T4: one allowance; a bound over 400 small tables | Global `budget` | `test_header_contexts_share_one_allowance_over_many_tables__SEC_065__ING_103[name, token]`: 2.79 and 4.04 times the tables' text now, 26.2 times at `HEAD` |
| T5 CSV-join-drops-other-path | The join no longer exists. The reviewer's case, two readings that star different characters before they meet, is the new test. It asserts that every character the text hid is starred (the join fault broke this) and nothing else (the union over-starred) | `test_csv_readings_that_meet_star_only_what_the_text_hid__ING_144__SEC_071`, record `",,",a` masked as `*,****`, found by a search against `HEAD` with the join fault planted |
| T5 CTX-one-header-row | The token is in the second header row and the keyword far down, past the allowance | `test_a_second_header_row_is_read_with_the_body__SEC_060__U18_D3` |
| T5 CLIP-end-unclipped | In the text, `BEGIN` in the header pairs with row 1's `END`. On the context line it pairs with row 2's longer one, so unclipped it runs into row 1's `END` line | `test_a_context_finding_is_clipped_to_its_part__SEC_070__U18_D3` |
| T6: one finding per secret, every place; masking unchanged; contract in the docstring | `SecretPlaces`, `_secrets`, `masking_findings` | `test_a_secret_is_one_finding_with_every_place__ING_094__SEC_071[10, 40]` (one finding with `body + 2` places, whatever the length); `test_a_merged_cell_is_one_finding_with_a_place_a_row__ING_094__SEC_071` (ten places; a second token stays its own secret); `test_overlapping_findings_of_one_rule_are_one_secret__ING_094` |
| Invariant: a cell's characters are in clear in the grid or the summary only if they are in clear in the masked text; rerun the random check | Held | `test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[office, csv, markdown]` (450 tables). A scratch run over 6,000 more (4 seeds × 500 per form) found no stored value, caption, summary or chunk text holding a value the text masks, and no stored cell character in clear that differs from its unmasked character unless it is a `*`. It counted 63,847, 23,942 and 23,671 masked values, of which 1,102, 1,790 and 1,906 were found only through context. 15 s |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/tables.py` | `_Aligner`, `_serial_row`, `_markdown_row`, `_csv_field`, `_record_row`, `_align_rows` and `_masked` read the unmasked text. `_record_row` now has one reading per delimiter, with no join and no cap. New `SecretPlaces`, `masking_findings` (public), `_KEYWORDS`, `_header_keyword`, `_table_keyword`, `_Union`, `_secrets` (replacing `_every_place`). `_Contexts.line` takes a `prefix`. `scan_with_table_context` gets the global allowance, keyword lines and the new return type. `chunk_table` takes `unmasked=` with a length check. Module and function docstrings updated |
| `tests/ingest/test_table_masking.py` | 32 test functions, 76 items (was 18 and 34) |
| `tests/ingest/test_tables.py` | `unmasked=` passed in every `chunk_table` call; the required-argument test also checks that `unmasked` is required; new `test_an_unmasked_text_of_another_length_is_refused__ING_144` |

Changed tests, each with the clause it lost or gained:

- `test_a_record_read_many_ways_gives_up_early__ING_103` is rewritten as `test_a_masked_record_is_read_once__ING_103`. Its clause "at most four readings" no longer exists. It still checks that the cells stay empty and that the calls are linear (at most `fields + 24`).
- `test_a_row_the_text_does_not_hold_is_masked_by_its_cells__ING_144__SEC_071` now passes a masked text that differs from the unmasked one. Its third row holds a literal `***`, which is not a mask.
- `test_csv_cells_are_placed_in_quoted_and_masked_fields__ING_144[rows1]` has the header `k,token` in place of `k,v`. Its keyword was in a body record, which the owner's rule no longer honours; its placement clause is unchanged.
- `test_header_context_reaches_every_row__SEC_060__ING_142` is parametrized `[2999, 1500]`; the 1500 case puts the rows in a group in the middle of the table.
- The rest change only for the new API.

## Red run (before the code)

The new test files were run against `HEAD` (`6325d08`; `tables.py` as of `c187e94`) in a scratch worktree. A plain run fails almost everything with `TypeError: chunk_table() got an unexpected keyword argument 'unmasked'` (API new). For the behaviour red, the scratch copy of the test file carried a shim: `chunk_table` dropping `unmasked`, and `scan_with_table_context` wrapping each old finding as a secret with one place. That gave `24 failed, 10 passed`:

| Test | Red output at `HEAD` |
|---|---|
| `..._costs_linear_memory__ING_103[csv_18]`, `[matcher_40]` | `assert 293230514 < (8 * (1024 ** 2))`, `assert 69219912 < ...` |
| `test_csv_readings_that_meet_star_only_what_the_text_hid...` | `assert ['**', '*'] == [',*', '*']` (the union over-starred) |
| `test_a_header_keyword_inside_a_word_masks_no_body_row...[8 cases]` | `assert [_SP(finding=ScanFinding(start=24, end=64, rule_id='secret.entropy')...] == []` (three commit hashes masked) |
| `test_a_whole_word_header_keyword_masks_its_body_rows...[Author, tokens, Secretary]` | `assert [True, True, True] == [False, False, False]` |
| `...[API Key-True]` | `assert [False, False, False] == [True, True, True]` (`API Key` holds no `api_key` substring) |
| `test_a_whole_word_header_keyword_reaches_the_last_of_3000_rows...` | `Left contains 1992 more items, first extra item: 'uxQXvnWK7Y4dfrCRBLUTbZ9i'` |
| `test_a_literal_star_in_a_table_masks_nothing...` (then a single case) | `At index 0 diff: '****' != 'Item'` |
| `test_header_contexts_share_one_allowance_over_many_tables...[name, token]` | `assert 27440200 <= (5229000 + (1 << 17))`, `assert 27512200 <= (6277200 + ...)` |
| `test_a_secret_is_one_finding_with_every_place...[10, 40]` | `assert 12 == 1`, `assert 42 == 1` |
| `test_a_merged_cell_is_one_finding_with_a_place_a_row...` (first form) | `assert 10 == 1` |
| `test_a_context_finding_is_clipped_to_its_part...` | `+ *********************-----END RSA PRIVATE KEY-----,w` (at `HEAD` the row findings were kept) |
| `test_a_row_the_text_does_not_hold_is_masked_by_its_cells...` | `At index 2 diff: ['*********\n**************', '*'] != ['password:\n**************', 'z']` (the literal `***` was taken for a mask) |
| `test_header_keywords_are_the_rule_file_keywords__SEC_060` | `AttributeError: ... no attribute '_KEYWORDS'` (API new; behaviour red is its fault, below) |

These passed at `HEAD`, and each fails on its planted fault below:

- `...masks_its_body_rows[api_key, apiKey, APIKEY, token, password, access_token, Client Secret]`: the header line holds the keyword as a substring, within the old allowance.
- `test_a_second_header_row_is_read_with_the_body__SEC_060__U18_D3` and `test_a_masked_record_is_read_once__ING_103`: tests for planted faults.

Tests added after this red run, each for a fault that survived the first fault pass:

- `test_overlapping_findings_of_one_rule_are_one_secret__ING_094`
- `test_a_cell_is_starred_wherever_the_masked_text_differs__ING_144[3]`
- the `accessToken` case
- the non-quoted literal-star forms
- the `[1500]` case of the reaches-every-row test
- the second token of the merged-cell test

## Guards and branches, with the test and the mutant

| Guard or branch | Named failure | Test | Mutant |
|---|---|---|---|
| Field quoted by the unmasked text's `"` | T1/T5 join | meet test | T1-quote-from-masked |
| Field compared with the unmasked text | T1 | meet test, CSV quoted, sparse CSV, real parser `[csv]`, body-token test | T1-field-vs-masked |
| The first delimiter that reads the record wins | T1 | same six | T1-read-every-delimiter |
| Each field read once | T1 (linear) | `test_a_masked_record_is_read_once__ING_103` | T1-field-read-twice |
| Whole word, not substring | T2 (a) | Author tests (8), `[Author, tokens, Secretary]` | T2-substring-keyword |
| Keyword body lines built | T2 (b) | whole-word tests, 3,000-row test | T2-no-keyed-lines |
| Their row findings kept | T2 (b) | same | T2-keyed-rows-unkept |
| Camel-case break | T2 | `[accessToken]` | T2-no-camel-break |
| Separators folded to `_` | T2 | `[API Key]`, `[Client Secret]` | T2-no-separator-fold |
| Keyword list equals the rule file | T2 drift | `test_header_keywords_are_the_rule_file_keywords__SEC_060` | T2-keyword-dropped |
| Header lines keep header findings only | T2 (a) | Author tests | T2-header-lines-keep-rows, T2-part-always-kept |
| Group lines keep header findings only | rows masking each other | reaches-every-row `[1500]`, `[2999]` | T2-group-lines-keep-rows, T2-last-group-keeps-rows |
| Marker rows left out | a marker silencing a line | reaches-every-row `[2999]`, `[1500]` | T2-marker-row-kept |
| A star counts only where the texts differ (serial, Markdown, CSV matchers) | T3 | `test_a_cell_is_starred_wherever_the_masked_text_differs__ING_144[office, markdown, csv]` | T3-aligner-star-literal, T3-markdown-star-literal, T3-csv-star-literal |
| No place: whole only where the texts differ | T3 | literal-star `[markdown_quote]`, row test | T3-noplace-star-test |
| No place, hidden: whole | U18-S1 | row test | T3-noplace-never-whole, NOPLACE-whole-as-alone |
| One allowance for the whole text | T4 | allowance test `[name, token]` | T4-allowance-per-table |
| The allowance is spent | T4, U17-F3 | allowance test, cost test `[0, 2000000]` | T4-allowance-ignored |
| All header rows are the head | T5 | second-header-row test | T5-one-header-row |
| A context finding clipped to its part | T5 | clip test, Author tests, random (3) | T5-clip-end |
| Findings joined across a cell's places | T6 | one-finding tests, merged test | T6-no-join-across-places |
| A cell's clear places added | T6, every place | random office, `[office_wide]`, every-place test, one-finding tests | T6-extra-places-dropped |
| Each rule that masked a cell gets its places | T6 | same six | T6-extra-to-one-rule |
| Same-rule overlaps are one secret | T6 | `test_overlapping_findings_of_one_rule_are_one_secret__ING_094` | T6-no-same-rule-union |
| Findings ended before a place are dropped from the sweep | T6 (secrets merged wrongly) | merged test (second token) | T6-stale-findings-kept |
| `finding` is the earliest finding | T6 contract | one-finding tests | T6-finding-not-first |
| Unmasked text required, same length | T3 API | required-argument test; length test | UNMASKED-default, UNMASKED-length-unchecked |

Error classes. Nothing new catches an exception. An error from the scan propagates, as `test_a_scan_error_propagates__ING_094` shows; ING-094 then fails the document with `ING_SCAN_FAILED` and does not retry it. `chunk_table` raises `ValueError` for a caller's bug, which is a per-document failure: a mask that changes a length, or masked and unmasked texts of different lengths.

## Planted faults

Each fault is a one-line change to `src/retrellysrag/ingest/tables.py`, made in the scratch worktree (the brief's path, detached at `6325d08`) with this batch's three files copied in. `__pycache__` was removed and byte code turned off before each run, then `tables.py` was restored. Command:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 6 -m "not serial" -p no:cacheprovider tests/ingest/test_tables.py tests/ingest/test_table_masking.py`.
The baseline was `115 passed` at first and `120 passed` after the last tests were added. Results below are from the run noted; the first pass left six faults alive, and the tests named above were added for them and the faults rerun. The worktree was removed afterwards.

| Fault | Change | Result |
|---|---|---|
| T1-quote-from-masked | `quoted = ... clear[t] == '"'` becomes `masked[t]` | 1 failed: meet test |
| T1-field-vs-masked | `clear[u] != w` becomes `masked[u] != w` in `_csv_field` | 6 failed |
| T1-read-every-delimiter | `if t == b:` becomes `if t == b and d == "\|":` | 6 failed |
| T1-field-read-twice | `found = _csv_field(...)` becomes `_csv_field(...) and _csv_field(...)` | 1 failed: read-once |
| T2-substring-keyword | `f"_{k}_" in words` becomes `k in words` | 11 failed |
| T2-no-keyed-lines | `if keyword is not None:` becomes `if False:` | 12 failed |
| T2-keyed-rows-unkept | the keyed line's `keep_rows=True` becomes `False` | 12 failed |
| T2-no-camel-break | `_CAMEL_BREAK.sub("_", name)` becomes `name` | 1 failed: `[accessToken]` |
| T2-no-separator-fold | `_NOT_WORD.sub("_", ...)` dropped | 2 failed: `[API Key]`, `[Client Secret]` |
| T2-keyword-dropped | `"credential"` dropped from `_KEYWORDS` | 1 failed: rule-file test |
| T2-header-lines-keep-rows | the single-row header line's `keep_rows=False` becomes `True` | 12 failed |
| T2-part-always-kept | `self._part(span, keep_rows)` becomes `True` | 13 failed |
| T2-group-lines-keep-rows | the in-loop group line's `keep_rows=True` | 115 passed in the first pass; 1 failed after `[1500]` was added |
| T2-last-group-keeps-rows | the final group line's `keep_rows=True` | 1 failed: reaches-every-row |
| T2-marker-row-kept | the marker filter dropped from `body` | 2 failed: reaches-every-row `[2999]`, `[1500]` |
| T3-aligner-star-literal | `masked[at + k] != want[k]` becomes `== "*"` | 115 passed in the first pass; 1 failed after the differs test was added (`[office]`) |
| T3-markdown-star-literal | `masked[t] != clear[t]` becomes `== "*"` | 115 passed, then 1 failed (`[markdown]`) |
| T3-csv-star-literal | `masked[u] != w` becomes `== "*"` | 115 passed, then 1 failed (`[csv]`) |
| T3-noplace-star-test | `masked[a:b] != clear[a:b]` becomes `"*" in masked[a:b]` | 2 failed: literal-star `[markdown_quote]`, row test |
| T3-noplace-never-whole | that test becomes `False` | 1 failed: row test |
| T4-allowance-per-table | `spent` reset at each table | 2 failed: allowance test |
| T4-allowance-ignored | `spent + cost <= budget` dropped | 4 failed: allowance and cost tests |
| T5-one-header-row | `h = min(1, len(layout.spans))` | 1 failed: second-header-row test |
| T5-clip-end | `min(f.end, at + length)` becomes `f.end` | 17 failed (clip test among them) |
| T6-no-join-across-places | `sets.join(first[key], f)` becomes `pass` | 3 failed |
| T6-extra-places-dropped | `places.add((begin, end + 1))` becomes `pass` | 6 failed |
| T6-extra-to-one-rule | extra places given to no rule | 6 failed |
| T6-no-same-rule-union | `sets.join(open_run[0], k)` becomes `pass` | 115 passed in the first pass; 1 failed after the overlap test was added |
| T6-stale-findings-kept | the sweep's pop loop becomes `while False:` | 1 failed: merged test |
| T6-finding-not-first | `findings[of_secret[0]]` becomes `[-1]` | 2 failed: one-finding tests |
| UNMASKED-length-unchecked | the length test becomes `if False:` | 1 failed: length test |
| UNMASKED-default | `unmasked: str` becomes `unmasked: str = ""` (scratch package copy, one test) | 1 failed: required-argument test |
| LAYOUT-from-masked | `_layout(blocks, clear, ...)` in `_masked` becomes `masked` | 120 passed: judged equivalent, because the mask keeps every line break and never stars a Markdown delimiter row |

FB-U18c's faults were rerun on the new code at the 120-item baseline, each killed:

| Fault | Result |
|---|---|
| S1-no-union | 51 failed; in a scratch package copy it also fails `test_csv_alignments_that_meet_join_their_stars__ING_144` |
| F8 | 3 failed |
| F1 | 2 failed |
| D3-no-context-scan | 26 failed |
| NOPLACE-whole-as-alone | 1 failed |
| NOPLACE-alone-skipped | 1 failed |
| CAPTION-not-alone | 1 failed |
| NATIVE-columns-clear | 4 failed |
| MD-escape-kept | 1 failed |
| MD-line-untrimmed | 1 failed |
| CSV-dquote-single | 2 failed |
| CSV-comma-only | 1 failed |
| SERIAL-merged-last-wins | 1 failed |
| COST-row-cost | 1 failed |

FB-U18c's faults on code that no longer exists were not rerun: the join, the state cap, D3-pair-rows-unkept and PLACES-unstarred-only.

## Commands and results (macOS)

| Command | Result |
|---|---|
| `uv run ruff check` on the three files | `All checks passed!` |
| `uv run ruff format --check` on the three files | `3 files already formatted` |
| `uv run pytest -n 0 -q tests/ingest/test_table_masking.py tests/ingest/test_tables.py` (3.13.18) | `120 passed, 1 deselected`. Slowest: the allowance test at 0.83 s, then the 3,000-row test at 0.43 s. No test over 1 s, so no new marker |
| `uv run pytest --serial -q` on the same files (3.13) | `1 passed, 120 deselected` |
| `uv run --isolated --python 3.12 pytest -q` on the same files | `120 passed` |
| `uv run --isolated --python 3.12 pytest --serial -q` on the same files | `1 passed, 120 deselected` |
| `uv run pytest --suite pipeline -q` (main tree) | `3 failed, 1752 passed`. All 3 are in `tests/ingest/test_metadata.py` (the path-rule tests), which belongs to another agent's uncommitted `metadata.py` and `test_metadata.py`. Not mine, not fixed |
| The same suite in the scratch worktree (`HEAD` plus this batch's three files only) | `1740 passed` |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | `167 passed` |

The full parallel tree and its serial pass were not run, because other agents work in the same tree; I ran my own suites only.

## Deviations and assumptions

1. **The fix for U18-T1 reads the unmasked text instead of using option B.** The audit says: "option B (forward reachable offsets, backward kept placements; linear, same union of stars)". Option B was proposed for a matcher that sees only the masked text. U18-T3's fix ("`_masked` is given both texts") gives every matcher the unmasked text. Read there, a record has exactly one reading per delimiter, so nothing is left for a forward and backward pass to prune. The cost is linear and the code is smaller.

   "Same union of stars" becomes "exactly the characters the masked text hid": the true reading's stars, never fewer. The old union also starred characters that other readings saw as hidden (the meet test's first comma). This is stricter on over-masking and never weaker on the invariant, which the random check confirms.

   If the coordinator wants B in addition, it would sit only inside `_record_row`. It would only matter for a caller whose unmasked text is not the text the table's rows came from, and such a caller gets no place and the whole-cell fallback.

2. **Where the keyword list comes from.** The brief says "Find how the secret rules express keywords and apply the whole-word test in the context step, not by changing the shared rules". The keywords are the `keywords` array of `security/secret_rules.toml`, loaded into the private `_bundle()` of `security/secrets.py`, which exports no accessor. Importing a private name across subpackages breaks `.claude/rules/python.md`. Following FB-U18c's precedent for `_CSV_DELIMITERS` and `_MD_TRIM`, `tables.py` holds a copy (`_KEYWORDS`), and `test_header_keywords_are_the_rule_file_keywords__SEC_060` reads the rule file and fails on any drift.

   A public accessor in `security/secrets.py` would be cleaner. That file is not mine; it is proposed for the coordinator.

3. **"Its header line" means the header's keyword.** The brief says "Scan each body row with only its header line, so cost is linear and there is no cut-off". Two readings fail:
   - The literal header text would cost rows times header length; FB-U18c's 3,000-character header over 3,000 rows is 9 M characters. That is not linear in the text.
   - The scan reads keywords as substrings, so `API Key`, which the owner names as qualifying, holds no keyword.

   So the body line is the qualifying keyword in its canonical spelling (for example `api_key`), a space, and the row. This has the same effect for every rule that reads a line's keyword: `secret.entropy`, the "without a keyword" exclusions, and `secret.assigned` when a row starts with `=` or `:`. A rule with its own `keyword_line` pattern (`secret.aws_secret`) does not see a header named `aws_secret_access_key` this way. Such a column still qualifies through `secret` as a whole word, so its 40-character values are found by `secret.entropy` instead. The cost per row is at most 11 characters plus the row.

4. **Which header cell.** The owner's sentence says "the header cell's keyword". The test is applied to the table: if any header cell qualifies, every body row is read beside that keyword, and findings anywhere in the row are kept. This matches how the rules read a line, where a keyword anywhere marks the line. A hash in another column of a table that also has an `api_key` column is therefore masked. Tying it to the cell's own column would need the column of each finding, which the record and Markdown matchers could give.

5. **A keyword in a multi-line CSV record no longer masks the record's other line.** FB-U18c's header lines kept row findings, so a record whose keyword was on its second line masked a token on its first. Under the owner's rule only a header keyword keeps body findings. The CSV quoted-field test now uses a `token` column. The text's own scan still reads each line.

6. **Word breaks.** A word break is any character that is not an ASCII letter or digit, plus a lower-case letter or digit followed by an upper-case letter. `APIKey` is one word, `apikey`, which is a keyword. `OAuth` is one word, `oauth`, which is not. `key2` is not `key`. Letters outside ASCII are breaks.

7. **`SecretPlaces.finding` is the earliest place a rule found the secret.** It is not always the earliest place: a cell's place the rules left in clear, masked only through the cell, can come first. The 6,000-table run found such cases.

8. **Secrets stay per rule.** Two rules on one value (for example `secret.aws_secret` and `secret.entropy`) remain two secrets, as `scan` returns two findings today. A cell joins the findings that mask it at different places into one secret per rule.

## Proposed spec wording (for spec pass 2; not edited here)

- **Spec 15 SEC-071**, add: "Table cells take their mask from the masked extracted text where they sit (spec 03 ING-144). A version's findings are counted per secret: a cell that stands at several places in the text (each row of a merged cell, a wide table's column name on every row) is one finding masked at each of those places."
- **Spec 15 SEC-060**, add: "A table's body row is also read on one line after its header's keyword when a header cell holds a keyword of the `secret.assigned` list as a whole word or as its whole name (case, `_`, `-` and spaces aside; never inside another word, so `Author` holds none). A table's header rows are read with its body rows, and a finding in the header rows is kept."
- **Spec 03 ING-144** (or section 9.2): "The stored cell grid is masked as the version's masked text masks each cell where it sits. A cell's places are found in the unmasked text, and a character is starred where the masked text differs from it there, so a `*` the document holds is no mask. A cell's characters are in clear in the grid or the summary only where they are in clear in the masked text. A cell whose row's text does not hold the row is starred whole when the masked text differs in that row, else it is masked by itself. The caption, which the text does not hold, is masked by itself and as the summary's line, and the summary is masked as a whole."
- **Spec 03 ING-094**, add: "With tables, a finding is a secret: one row per secret and rule, at the earliest place a rule found it."
- `[CAL]` rows, or a sentence naming them as implementation bounds: the header-context allowance (twice the tables' text plus 64 Ki characters, one for the whole text) and the group size (4 Ki characters).

## Proposed Task 27 note (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`)

Replace "scan" in Task 27's Interfaces with the following:

> scan: `secrets = tables.scan_with_table_context(text, blocks, lambda t: security.secrets.scan(t, rules, path=rel_path), wide_columns=ingest.tables.wide_columns)`. Mask the version text with `security.secrets.mask(text, tables.masking_findings(secrets))`. Store one ING-094 finding row per `s.finding` (rule, place). In `skip` mode, report those findings' rules and lines. Call `tables.chunk_table(..., text=<masked>, unmasked=<the assembled text>, mask=...)` for each table.

Also extend `test_secret_masked_in_every_stored_string__ING_090__MST_124__SEC_071` with:

- a header-cell token whose keyword is in a body row;
- a body token under an `API Key` column;
- a merged cell, counted as one finding row;
- a CSV `native.columns` with tables off.

The tables-off limit stated in FB-U18c's report is still open.

## CH rows

None proposed: no plan, spec or kickoff was edited.

## Not completed

Every item in the brief is done. Open for the coordinator:

- Deviation 1 (option B replaced) and deviation 2 (the keyword list is a copy; a public accessor in `security/secrets.py` is proposed).
- The spec and Task 27 wording above.
- The 3 `test_metadata.py` failures in the main tree, which come from another agent's uncommitted work.

`uv run pytest tests/docs/test_publishable.py -n 0` after this report: 167 passed.
