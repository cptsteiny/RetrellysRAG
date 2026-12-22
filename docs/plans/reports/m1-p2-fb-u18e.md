# M1 P2 fix batch FB-U18e: one sweep, places as runs, own-column header keywords, one-line records (U18-W1 to U18-W9)

| | |
|---|---|
| Batch | FB-U18e (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 23; secret masking of Task 27) |
| Review | `docs/plans/reviews/m1-p2-u18.md`, "Re-review of FB-U18d" (U18-W1 to U18-W9) and "Audit of the re-review of FB-U18d" (decisions and the five-point invariant; owner's W4 decision, 2026-12-19) |
| Files | `src/retrellysrag/ingest/tables.py`, `tests/ingest/test_table_masking.py`. `tests/ingest/test_tables.py` needed no change. No other file touched |
| Result | All nine findings fixed against the five-point invariant, tests first. Every new test was red at `HEAD` or fails on its planted fault. `HEAD` was `048dd13` for the red runs; `tables.py` and its tests have not changed since `f1be9f9`. W1 is now linear: 1.00 s for the review's 16,000 tables against 30.5 s. W2's merged cell peaks at 78 MB RSS against 1,947 MB. 64 planted faults were run: 52 killed, and 12 survivors judged equivalent or speed-only, each with its reason. The owner's random test and a scratch run over 8,000 more tables found no leak. Nothing committed |

## What changed

| Finding | Change |
|---|---|
| U18-W1 | `_secrets` collects the hidden runs of every table first, sorts them by offset, and sweeps the findings over them once. A finding enters the heap once for the whole text, not once a table. The rows of a table are aligned only where the text hides something (`touched`). |
| U18-W2 | A cell's places are runs, `(text offset, cell, index in the cell, length)`, never one entry a character. The matchers return a `_Fit`: the runs of every cell placed on the row, and each cell's value span. `_Aligner.cell` adds one run for a cell with no line breaks or pipes; `_Forms` caches the run template of a line-form cell; `_csv_field` adds one run for a field that stands as it is; `_Fit.char` joins characters into runs in the Markdown matcher and in quoted CSV fields that hold `""`. The text the mask changes is computed from the findings, not compared character by character (`_hidden_runs`: the merged spans less each `*` and `\n`, which `security.secrets.mask` leaves as they are). Each run is split into hidden and clear parts by bisection (`_split`). The matchers no longer read the masked text: `_masked` compares the two texts only over each run. |
| U18-W3 | A test for each of the five surviving faults (Fa, Fk, Fd, Fe, Fy), each red with the fault planted in `HEAD`'s code (table below). In the new code the code Fk and Fy changed is gone; their tests kill the matching faults there (`Fk-new`, `G-group-touch`). |
| U18-W4 | Owner, 2026-12-19: a qualifying header keeps body findings only in its own column. `_keyed_columns` gives the columns whose header cell (any header row, its whole column span) holds a keyword as a whole word or as the whole name. `_keyword_lines` reads each body cell of a keyed column on one line after that column's keyword and a space, and keeps the findings there. A body row whose cells have no place is read whole after the table's first keyword, all findings kept (the safe side, review option A). The scanner's own findings stay anywhere. |
| U18-W5 | Each CSV record (a table of records) whose text holds a line break is read once more on one line, its line breaks spaces, and its findings are kept. These are the scanner's own rules on the record, as for a one-line record in the text. |
| U18-W6 | A cell joins only the findings of one rule: the cover of a cell's characters is kept per `(table, cell, rule)`, and the findings of a rule that share a character are joined by an interval sweep over the cell's indexes. |
| U18-W7 | A table with no layout (a block-quoted Markdown table) or one too large to place, whose header holds a keyword, has each body line read whole after the keyword (review option A). |
| U18-W8 | `chunk_table` reads the rows from the unmasked text (`_rows(blocks, unmasked, grid)`). |
| U18-W9 | `scan_with_table_context`'s docstring states the measured bound (below), and the cost test checks it with `credential` over one-character cells. |

## The five-point invariant

| Point | How it holds | Tests |
|---|---|---|
| 1. No stored string in clear where the masked text hides it | `_masked` is unchanged in what it stars; it reads runs instead of characters | `test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[office, csv, markdown]` (450 tables); scratch run over 8,000 more (below); every masking test |
| 2. Header-keyword body findings only in the keyword's column; scanner findings anywhere | `_keyed_columns`, `_keyword_lines` | `test_a_header_keyword_keeps_findings_only_in_its_own_column__SEC_060__U18_D3` (10 cases), `test_a_header_keyword_keys_every_column_its_cell_covers__SEC_060__U18_D3` (2), `test_a_keyword_in_a_body_row_keys_no_column__SEC_060__U18_D3` (2), `test_a_keyword_in_the_second_header_row_keys_its_column__SEC_060__U18_D3` |
| 3. A record read on one line is masked, multi-line records included | The one-line reading of each multi-line record | `test_a_multi_line_record_is_read_on_one_line__SEC_060__ING_090` (2) |
| 4. Time and memory linear in text plus findings | One sweep; runs; rows aligned only where needed | `test_many_small_keyed_tables_are_swept_once__ING_103`, `test_a_merged_cell_costs_memory_linear_in_the_text__ING_103`, the cost tests; measurements below |
| 5. Every guard has a test that fails when it alone is removed | Planted faults below; the survivors are equivalent or speed-only, each with its reason | Fault tables |

## Items handed over and how each was met

| Item (audit) | How met | Test |
|---|---|---|
| W1: one sweep over all tables, linear; time the many-small-tables case (448 KB, 896 KB) before and after | One sweep over sorted hidden runs | `test_many_small_keyed_tables_are_swept_once__ING_103`: 400 tables, heap pushes at most twice the tokens (80,200 at `HEAD`). Measurements below |
| W2: places as ranges; peak memory on the merged-cell HTML case before and after | Runs, `_Fit` | `test_a_merged_cell_costs_memory_linear_in_the_text__ING_103` (`slow`): 300 rows (1.4 MB of text) with a pipe in the cell; traced peak of the scan under twice the text, of `chunk_table` under four times. At `HEAD` the 600-row form traced 394 MB against a bound of 5.8 MB. Measurements below |
| W3: a test for each of the five surviving faults, each failing with its fault planted | Five tests, run against `HEAD` with each fault | Table "W3 faults at `HEAD`" |
| W4 (owner): own column; `Commit, api_key_id`, `Request ID, token_type`, `Endpoint, Method, Auth`, `Commit, Token Count`: hashes in other columns in clear, tokens in the keyword column masked | `_keyed_columns`, `_keyword_lines` | `test_a_header_keyword_keeps_findings_only_in_its_own_column__SEC_060__U18_D3`, CSV and Markdown for each of the four headers, plus `Auth, Commit` with the keyword column first (it kills `W4-word-end`) |
| W5: each multi-line CSV record read once on one line; the FB-U18c case masked again | One-line reading | `test_a_multi_line_record_is_read_on_one_line__SEC_060__ING_090[record0, record1]`: `"api_key\nnote",<token>` and `"password:\nhunter2hunter2",x`, both red at `HEAD` |
| W6 | Per-rule cover and joins (the change was local) | `test_one_rule_s_secrets_stay_apart_inside_another_rule_s_finding__ING_094`: the review's URL credential over two AWS key ids gives three secrets in a CSV cell, as in prose (red at `HEAD`: two key ids made one secret) |
| W7 | Option A, done here rather than deferred | `test_a_block_quoted_keyed_table_masks_its_tokens__SEC_060__U18_D3` (red at `HEAD`: three tokens in clear) |
| W8 | Rows from the unmasked text | `test_a_finding_across_the_delimiter_row_keeps_the_cell_range__ING_142` (red at `HEAD`: `['A1:B5'] == ['A1:B4']`). The FB-U18d report's LAYOUT-from-masked equivalence note was wrong, as the review says: in `_masked` that fault gives the table no layout and stars every cell (over-masking only) |
| W9 | Docstring states the measured bound | `test_header_contexts_share_one_allowance_over_many_tables__SEC_065__ING_103[name, token, credential]` |
| Rerun the owner's random test and a larger scratch run | Done | Below |

## Measurements

The before and after runs both used the scratch worktree at `HEAD` (`HEAD`'s parsers), with this batch's `tables.py` copied in for the after-runs. Times are wall-clock without tracemalloc; memory is the process's peak RSS (macOS, Python 3.13). Probe scripts were kept in the session scratch directory and are not committed.

| Case | Before (`HEAD`) | After |
|---|---|---|
| W1: `N` Markdown tables `\| api_key \| b \|` over one token, `scan_with_table_context` (bare `scan` in brackets) | `N` = 4,000 (240 KB): 1.71 s (0.05 s); 8,000 (480 KB): 7.49 s (0.10 s); 16,000 (960 KB): 30.46 s (0.20 s) | 0.25 s; 0.52 s; 1.00 s: linear, about 5 times the bare scan |
| W2: the review's 79,892-byte HTML file (4,800-character cell, `rowspan=3000`), 14.4 MB of text, `scan_with_table_context` | 11.34 s, RSS 75 MB to 1,947 MB | 4.08 s, RSS 75 MB to 78 MB; the token is masked on every row |
| W2: 13-column wide table of 3,000 rows whose names are tokens (1.2 MB of text), `scan_with_table_context` | 1.66 s, RSS 51 MB to 168 MB | 1.29 s, RSS 51 MB to 88 MB; every name masked |
| W2 test shape at 600 rows (2.9 MB of text), traced peaks | scan 394 MB | scan 2.5 MB; mask (`security.secrets.mask`, not this module) 6.2 MB; `chunk_table` 9.3 MB including the masked text and chunk texts it holds |

My byte counts for the W1 files are 240, 480 and 960 KB where the review says 224, 448 and 896 KB. My generator writes each table four characters longer; the table count, which drives the cost, is the review's.

## Red runs (before the code)

The new tests were run against `HEAD`'s `tables.py` in the main tree, before any source change: `15 failed, 127 passed`.

| Test | Red output at `HEAD` |
|---|---|
| `test_many_small_keyed_tables_are_swept_once__ING_103` | `AssertionError: 80200` / `assert 80200 <= (2 * 400)` |
| `test_a_merged_cell_costs_memory_linear_in_the_text__ING_103` (600-row form, one bound of twice the text) | `AssertionError: (394428506, 2889027)` |
| `test_a_header_keyword_keeps_findings_only_in_its_own_column__SEC_060__U18_D3` (8 cases: four headers × CSV, Markdown) | `AssertionError: assert [] == ['3f786850e38...b3fd0a18c5bb']` (every hash masked) |
| `test_a_multi_line_record_is_read_on_one_line__SEC_060__ING_090[record0]`, `[record1]` | `assert 'Qz7vK2mX9pL4wR8tY3nB6cF1' not in 'k,v\n"api_k...8tY3nB6cF1\n'`; `assert 'hunter2hunter2' not in 'k,v\n"passw...hunter2",x\n'` |
| `test_one_rule_s_secrets_stay_apart_inside_another_rule_s_finding__ING_094` | `assert ['secret.aws_...l_credential'] == ['secret.aws_...l_credential']` (two items against three) |
| `test_a_block_quoted_keyed_table_masks_its_tokens__SEC_060__U18_D3` | `assert ['P5jFX0aKnbq...tYW1zVmod4KR'] == []` |
| `test_a_finding_across_the_delimiter_row_keeps_the_cell_range__ING_142` | `assert ['A1:B5'] == ['A1:B4']` |

These passed at `HEAD` because they test planted faults: the four W3 tests (Fa, Fk, Fe, Fy) and the `oauth2Token` case (Fd). Their red runs are the faults at `HEAD` below.

The memory test was later split into two traced phases and scaled to 300 rows with a pipe in the cell. Each step was taken so that the bound measures this module (the mask belongs to `security`) and so that the test kills `W2-forms-no-join`. It is red on its faults (`W2-char-runs`, `W2-forms-no-join`). The W4 test gained the `Auth, Commit` case after the red run, for `W4-word-end`.

### W3 faults at `HEAD`

Each fault was planted in `HEAD`'s `tables.py` in the scratch worktree, with this batch's test files copied in. The `HEAD` baseline is 15 failed (the red set above), so the rows list only failures outside it.

| Fault (review) | Change at `HEAD` | New test failing |
|---|---|---|
| Fa | `cell.row < header` becomes `<=` | `test_a_keyword_in_a_body_row_keys_no_column__SEC_060__U18_D3[csv]`, `[markdown]` |
| Fk | `for _, f in active:` becomes `active[:1]` | `test_each_rule_over_a_merged_cell_is_one_secret__ING_094` |
| Fd | `_CAMEL_BREAK`'s `[a-z0-9]` becomes `[a-z]` | `test_a_whole_word_header_keyword_masks_its_body_rows__SEC_060__ING_144[oauth2Token-True]` |
| Fe | `_table_keyword(grid, h)` becomes `(grid, 1)` | `test_a_keyword_in_the_second_header_row_keys_its_column__SEC_060__U18_D3` |
| Fy | `active[0][0] <= p` becomes `< p` | `test_findings_that_only_touch_are_not_joined_through_a_cell__ING_094[before_the_cell]`, `[inside_the_cell]` |

Under Fa and Fk the total stayed at 15: with Fk only the first finding is joined, which by chance fixes the W6 count, and Fa's two new failures replaced two own-column failures.

## Planted faults

Each fault is a one-line change to `src/retrellysrag/ingest/tables.py` in the scratch worktree under the session's scratch directory (`git worktree add --detach`, at `HEAD`), with this batch's two test files copied in. Before each run, `__pycache__` was removed and byte code turned off. After each run, `tables.py` was restored from `git show HEAD:...`; the one exception was the first after-measurement, which was restored with `git checkout --` inside that scratch worktree. The runner, `fault.py` in the session scratch directory, asserts that the changed text occurs exactly once. Command:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 6 -m "not serial" -p no:cacheprovider --tb=no tests/ingest/test_tables.py tests/ingest/test_table_masking.py`.
Tests were added while the runs went on, so the new-code baseline grew from 142 to 150, 153 and finally 155 passed. Each row gives its run's result, and the faults whose tests changed afterwards were rerun on the final code (marked "final"). The worktree was removed afterwards.

### New guards (this batch's code)

| Fault | Change | Result |
|---|---|---|
| W1-restart | `k = 0` at the top of the sweep's loop | 1 failed: swept-once test |
| Fk-new (final) | `for end, f in active:` becomes `active[:1]` | 3 failed: `test_each_rule_over_a_merged_cell_is_one_secret__ING_094`, touch test `[inside_the_cell]`, nested test |
| W2-char-runs | `_Forms`: a cell with no line form gets a run per character | 1 failed: memory test |
| W2-forms-no-join | `_Forms`: a line form's runs are never joined | 1 failed: memory test (the pipe in the merged cell) |
| W4-any-column | `word = keyed.word(...)` becomes `keyed.words[0]` | 10 failed: own-column test, every case |
| W4-word-end | `self.ends[k] > column` becomes `>=` | 2 failed: own-column `[Auth, Commit]`, CSV and Markdown |
| W4-word-next | `self.starts[k] < column + span` becomes `<=` | 6 failed: own-column |
| W4-colspan-ignored | a header cell's end column `cell.column + 1` | 2 failed: merged-header test |
| Fa-new | `cell.row < header` becomes `<=` in `_keyed_columns` | 2 failed: body-row keyword test |
| W4-noplace-skip | a row with no place is skipped, not read whole | 1 failed: keyed-row-not-the-row test |
| W7-nolayout-skip | a table with no layout reads no line | 2 failed: block-quote test, marker test `[no_place]` |
| MARK-placed | a marked row's cells are read | 1 failed: marker test `[placed]` |
| KW-under-marked-header (final) | keyword lines skipped when the header holds the marker (the FB-U18d behaviour) | 1 failed: header-marker test |
| KW-serial-values | `_Aligner` records no value span | 3 failed: second-header-row test, merged-header test (2) |
| KW-csv-values | `_csv_field` records no value span | 19 failed |
| KW-md-values | `_markdown_row` records no value span | 6 failed |
| W5-no-record-line | multi-line records not read | 2 failed: one-line record test |
| W5-unkept | their findings not kept | 2 failed: same |
| W6-cross-rule | cover keyed `(t, i, "")` for every rule | 9 failed (the W6 test among them) |
| W8-rows-masked | `_rows(blocks, text, grid)` | 1 failed: delimiter-row test |
| G-group-touch | the group sweep's `lo < end` becomes `<=` | 1 failed: touch test `[inside_the_cell]` |
| NAMED-off | the clear-place pass never reads every row for a hidden header name | 3 failed: one-finding tests `[10, 40]`, header token `[office_wide]` |
| SPLIT-unclipped | hidden parts not clipped to the run | 6 failed |
| SPLIT-no-gap | the clear part before a hidden part dropped | 150 passed at first; 1 failed after the parts test was added |
| SPLIT-no-tail | the clear part after the last hidden part dropped | 8 failed |
| HIDDEN-star | `_CHANGED` treats `*` as changed | 150 passed at first; 1 failed after the literal-star test was added |
| HIDDEN-no-merge (final) | each finding's span its own run | 153 passed at first; 1 failed after the nested test was added |
| EXTRA-unclipped (final) | extra places not clipped to the group | 1 failed: W6 test |
| PLACES-unmerged (final) | touching extra places not joined | 152 passed at first; 1 failed after the escaped-pipe test was added |
| MASKED-j | `_masked` stars `k`, not `j + k` | 6 failed |

### Survivors, each judged equivalent or speed-only

| Fault | Change | Result | Why it does not count against a guard |
|---|---|---|---|
| W1-pop-strict | pop `end <= x` becomes `< x` | passed | A finding that ends at `x` adds an empty interval `(j, j)`. It could join a group only if another interval of its rule had a strictly smaller start and covered `j`. That needs cell character `j - 1` hidden at another place but not at this one, which is impossible: each cell has one line form at every place (only serial rows and wide names repeat a cell), and the character before `x` is covered by this finding, so it is hidden unless it is `*`, which is never hidden anywhere |
| W1-push-le | push `start < y` becomes `<= y` | passed | The same argument at the run's end: an empty interval at `j + (y - x)` |
| W1-no-sort | `hidden.sort()` dropped | passed | Every matcher yields its runs in text order (serial rows by column, names before values; CSV by column), and the tables come in block order, which is text order. Markdown iterates cells in grid order, but each Markdown cell has one place, so a run met late loses only its joins and extra places, which a one-place cell does not have. A test with a grid listed out of column order was written and removed, because it passed with the fault. The sort is kept as cheap insurance |
| W2-fit-no-join | `_Fit.char` never joins | passed | Speed and constant memory only. It applies to Markdown cells and to quoted CSV fields holding `""`, each with one place, so memory stays linear in the text (one entry per hidden character, as before this batch). W2's blow-up was places times length, which `_Forms` guards (W2-forms-no-join) |
| W4-overlap-append | `if hi > end` becomes `if True` | passed | The range appended starts at the previous end and ends at or before it, so it is empty, and no lookup lands in it |
| W4-overlap-start | `max(lo, end)` becomes `lo` | passed | The ranges overlap but stay sorted by start, so a lookup still finds a range covering the column; only which keyword names it can differ |
| KW-header-rows-read | the keyword lines read header rows too | passed | A header cell under a keyed column is already read by the header context, a line that holds the header and so the keyword, and its findings there are kept |
| EXTRA-from-zero | the group bisection starts at 0 | passed | Speed only: the loop's `lo < hi` skips the groups before |
| MASKED-skip | `_masked` compares every run character by character | passed | Speed only |
| CSV-fast-path | the one-run path only for unquoted fields | passed | Speed only: the character path gives the same runs |
| TOUCHED-all | every row aligned in the hidden pass | passed | Speed only: a row that touches no hidden run has no hidden part |
| HEAD-marker-ignored (final) | header context also built for a header holding the marker | passed | Speed only: the marker on that line drops its findings in the scan itself (SEC-063). Before this batch's change this check also skipped the keyword lines and survived its fault, which is how the header-marker issue was found (deviation 7) |

`MARK-whole` (the marker check in the whole-row reading) survived its first run and was removed, not kept as a guard (deviation 5).

### FB-U18d faults still applicable, rerun on the new code

| Fault | Result |
|---|---|
| T1-read-every-delimiter | 12 failed |
| T1-field-read-twice | 1 failed: read-once test |
| T2-substring-keyword | 3 failed: whole-word `[Author, Secretary, tokens]` |
| T2-no-camel-break | 2 failed: `[accessToken]`, `[oauth2Token]` |
| T2-no-separator-fold | 4 failed |
| T2-header-lines-keep-rows | 23 failed |
| T2-group-lines-keep-rows | 1 failed: reaches-every-row `[1500]` |
| T2-marker-row-kept | 2 failed: reaches-every-row `[1500, 2999]` |
| T3-noplace-star-test | 2 failed |
| T4-allowance-per-table (final) | 3 failed: allowance test, every case |
| T4-allowance-ignored (final) | 5 failed |
| T5-one-header-row | 2 failed |
| T5-clip-end | 28 failed |
| T6-no-same-rule-union | 1 failed |
| T6-extra-places-dropped | 12 failed |
| T6-finding-not-first | 2 failed |
| UNMASKED-length-unchecked | 1 failed |

The FB-U18d faults on code this batch removed were not rerun: the matchers' masked-text comparisons (T1-quote-from-masked, T1-field-vs-masked, the T3 star-literal three), `_table_keyword`, the per-character sweep (T6-stale-findings-kept, T6-no-join-across-places, T6-extra-to-one-rule) and LAYOUT-from-masked. Their replacements are in the tables above.

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/tables.py` | New `_Fit`, `_CHANGED`, `_Seg`, `_Keyed`, `_keyed_columns` (replaces `_table_keyword`), `_keyword_lines`, `_hidden_runs`, `_split`. Changed: `_Aligner`, `_Forms`, `_serial_row`, `_markdown_row`, `_csv_field` and `_record_row` return runs and value spans and no longer take the masked text or targets; `_align_rows` takes a `want` filter; `_masked` reads runs; `_secrets` is rewritten (one sweep, per-rule interval joins, clear runs); `scan_with_table_context` adds the one-line record reading, own-column keyword lines and no-layout tables; `chunk_table` reads rows from `unmasked`. Removed: `_Stars`, `_Hits`, `_Targets`, `_table_keyword`, the `mask_findings` import. The public API (`SecretPlaces`, `masking_findings`, `scan_with_table_context`, `chunk_table`) is unchanged |
| `tests/ingest/test_table_masking.py` | 51 test functions, 111 items (FB-U18d left 32 and 76) |

Changed existing tests, each with the clause it lost or gained:

- `test_csv_cells_are_placed_in_quoted_and_masked_fields__ING_144[rows1]`: the header is now `token,k`, so the keyword names the token's own column (it was `k,token`). Under the owner's own-column rule a keyword in another column no longer masks the token. The placement clause is unchanged.
- `test_a_whole_word_header_keyword_masks_its_body_rows__SEC_060__ING_144` gains `oauth2Token` (W3 Fd).
- `test_header_contexts_share_one_allowance_over_many_tables__SEC_065__ING_103` gains `[credential]` over one-character cells. Its bound is the header-context term (five times the tables' text plus 128 Ki) plus `len(keyword) + 2 + len(cell)` for each keyed body cell (W9). It was `6 * size` for `token`. The `name` case keeps the five-times bound.
- `test_header_contexts_share_one_allowance_over_many_tables__SEC_065__ING_103` runs 300 tables, not 400, to stay under 1 s; both allowance faults still kill it.
- `_merged_long_cell` (a helper) has a pipe in the merged cell, and the memory test traces two phases; both were changed after its red run, as stated above.

## Guards and branches, with the test and the mutant

| Guard or branch | Named failure | Test | Mutant |
|---|---|---|---|
| One sweep: the finding index is not reset | W1 | `test_many_small_keyed_tables_are_swept_once__ING_103` | W1-restart |
| A line-form cell's places as runs (`_Forms` template) | W2 | `test_a_merged_cell_costs_memory_linear_in_the_text__ING_103` | W2-char-runs, W2-forms-no-join |
| A header cell keys only its own columns | W4 | own-column test (10) | W4-any-column |
| Column lookup boundaries (`_Keyed.word`) | W4 | own-column `[Auth, Commit]`; own-column (6) | W4-word-end, W4-word-next |
| A header cell keys its whole column span | W4 | `test_a_header_keyword_keys_every_column_its_cell_covers__SEC_060__U18_D3[merged, overlapping]` | W4-colspan-ignored |
| Only header rows key columns | W3 Fa | `test_a_keyword_in_a_body_row_keys_no_column__SEC_060__U18_D3` | Fa-new |
| Each cell's value span (serial, CSV, Markdown) | W4 | second-header-row test, merged-header test; whole-word tests, own-column CSV; own-column Markdown | KW-serial-values, KW-csv-values, KW-md-values |
| A row with no place is read whole | W4 safe side | `test_a_keyed_row_whose_text_is_not_the_row_is_read_whole__SEC_060__U18_D3` | W4-noplace-skip |
| A table with no layout is read line by line | W7 | `test_a_block_quoted_keyed_table_masks_its_tokens__SEC_060__U18_D3` | W7-nolayout-skip |
| A marked row's cells are not read | SEC-063 | `test_the_allow_marker_on_a_keyed_row_keeps_it_in_clear__SEC_063__SEC_060[placed]` | MARK-placed |
| Multi-line records read on one line, findings kept | W5 | `test_a_multi_line_record_is_read_on_one_line__SEC_060__ING_090` (2) | W5-no-record-line, W5-unkept |
| A cell joins one rule's findings only | W6 | `test_one_rule_s_secrets_stay_apart_inside_another_rule_s_finding__ING_094` and 8 more | W6-cross-rule |
| Every finding over a hidden run is joined at its cell | W3 Fk | `test_each_rule_over_a_merged_cell_is_one_secret__ING_094` | Fk-new |
| Touching findings are not joined through a cell | W3 Fy | `test_findings_that_only_touch_are_not_joined_through_a_cell__ING_094[inside_the_cell]` | G-group-touch |
| Rows from the unmasked text | W8 | `test_a_finding_across_the_delimiter_row_keeps_the_cell_range__ING_142` | W8-rows-masked |
| A hidden header cell's names on every row are read for clear places | every place (wide) | `test_a_secret_is_one_finding_with_every_place__ING_094__SEC_071[10, 40]`, `[office_wide]` | NAMED-off |
| Hidden parts clipped to the run | every place | six tests | SPLIT-unclipped |
| Clear parts before and after a hidden part | every place | `test_a_merged_cell_hidden_in_parts_is_masked_whole_at_every_place__SEC_071__ING_094`; eight tests | SPLIT-no-gap, SPLIT-no-tail |
| A `*` the document holds is not hidden | U18-T3 in the grouping | `test_a_literal_star_joins_no_findings_through_a_cell__ING_094__SEC_071` | HIDDEN-star |
| The findings' spans merged into disjoint runs | every place (counts) | `test_nested_findings_add_no_place_where_the_cell_is_hidden__ING_094` | HIDDEN-no-merge |
| Extra places clipped to the group | every place | W6 test | EXTRA-unclipped |
| Touching extra places are one place | ING-094 places | `test_a_place_across_an_escaped_pipe_is_one_span__ING_094` | PLACES-unmerged |
| Stars at the cell's own index | U18-S1 | six tests | MASKED-j |

Error classes. Nothing new catches an exception, and every error from the scan still propagates (`test_a_scan_error_propagates__ING_094`); ING-094 then fails the document with `ING_SCAN_FAILED` and does not retry it. `chunk_table` raises `ValueError` only for a caller's bug.

## Commands and results (macOS)

| Command | Result |
|---|---|
| `uv run ruff check` on the three files | `All checks passed!` |
| `uv run ruff format --check` on the three files | `3 files already formatted` |
| `uv run pytest -q tests/ingest/test_table_masking.py tests/ingest/test_tables.py` (3.13.18) | `155 passed` |
| `uv run pytest -q --serial` on the same files (3.13) | `1 passed, 155 deselected` |
| `uv run --isolated --python 3.12 pytest -q` on the same files | `155 passed` |
| `uv run --isolated --python 3.12 pytest -q --serial` on the same files | `1 passed, 155 deselected` |
| `uv run pytest -n 0 --durations=6` on the same files | Slowest: the memory test, 4.71 s (marked `slow`), then the allowance test `[token]` at 0.99 s with 400 tables, cut to 300 tables (0.77 s). No other test over 0.5 s |
| `uv run pytest -q --suite pipeline` (main tree, other agents' uncommitted work included) | `1865 passed` |
| The owner's random test (`test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[office, csv, markdown]`) | passed (in the runs above) |
| Scratch random run (session scratch directory): the owner's generator over 4 more seeds × 500 tables each of office, CSV and Markdown, plus a CSV generator like the review's (1 to 6 columns, ragged records, quoted fields with line breaks, `""`, `*`, the four delimiters, `api_key: <token>`, `x://u:<token>@h`, `Password=<token>;`, `@x://u:p:` and keyword fields under headers such as `api_key`, `API Key`, `Token`, `Author`, `token_type`, `Auth`): 8,000 tables | No stored cell, caption, summary, chunk text, index header or `native.columns` holds a value the masked text masks. Masked values checked: office 62,441, CSV 22,481, Markdown 22,925, review-style CSV 20,111. 18.4 s, on the final code |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | `167 passed` |

Earlier in the batch, a run of the two files showed 5 failures in docx and pptx tests. They passed on the rerun a minute later: another agent was editing `parsers/office.py` at the time. The full parallel tree and its serial pass were not run, because other agents work in the same tree.

## Deviations and assumptions

1. **W4's "own column" for the keyword lines reads the cell alone, not the row with the findings filtered.** The audit says "Body-row findings from header context are kept only in the column whose header holds a keyword". The review's option A keeps the whole row on the line and keeps only the findings that overlap a keyed cell. I read each keyed cell's value on its own line after the keyword instead. The kept findings are the same for every rule that needs only a keyword on the line, and this costs the cell plus the keyword, not the row (W9). A rule that would need another column's text on the same line gives nothing here, and the text's own line still reads the row. A merged body cell over a keyed and an unkeyed column is read (it is in the keyed column). A cell spanning two keyed columns is read once, after the keyword of the first.
2. **Rows with no place keep every finding, after the table's first keyword.** This is review option A's "a row with no place keeps all its findings (the safe side)", applied to a row whose text is not the row, to a table with no layout (W7), and to a table too large to place. Which column a finding is in is unknown there, so over-masking is the side taken.
3. **W5 reads every multi-line record of a table of records, header records included, with no allow-marker filter.** A record holding the marker drops its findings on its own one-line reading, so no filter is needed. W5 covers table blocks only. A CSV read with tables off (paragraph blocks) is not re-read, which is the same tables-off limit as FB-U18c's report.
4. **"Hidden" is computed from the findings.** `_hidden_runs` assumes `security.secrets.mask`'s rule: every character of a finding becomes `*`, except `\n`. The masked text `scan_with_table_context` implies is built from these findings, so the two agree. A change to the mask's rule would need `_CHANGED` changed with it. `_masked` (in `chunk_table`) still compares the caller's two texts, because its masked text can come from any mask.
5. **The redundant marker check in the whole-row reading was removed.** A whole row that holds the allow marker drops its own findings in the scan, so the check could not be killed by any test (it was a survivor, `MARK-whole`).
6. **The W2 memory test bounds the scan at twice the text and `chunk_table` at four times.** The review suggested "a few times the text". `chunk_table` holds the masked text and the chunk texts, and `security.secrets.mask` builds a copy (6.2 MB at 600 rows), which this module does not own.

7. **A header line holding the allow marker no longer stops its keyword from keying its columns.** SEC-063 says "A line containing `retrellys:allow-secret` produces no finding". FB-U18d's code skipped both the header context and the keyword lines of a table whose header held the marker, so the marker silenced every body row. Its fault survived. The keyword lines now run, and only the header context is skipped (that line's findings would be dropped anyway). `test_the_allow_marker_on_the_header_line_allows_that_line_only__SEC_063__SEC_060` was red before the change (`assert ['KQcagYoVA5m...Gp7S1QR4k8U3'] == []`, a body token in clear). This is a change in behaviour that the audit did not ask for. It is low-risk and within SEC-063's text, and it is listed here for the coordinator.

## Proposed spec wording (for spec pass 2; not edited here)

This updates the FB-U18d report's proposals for own-column context.

- **Spec 15 SEC-060**, add: "A table's header cell that holds a keyword of the `secret.assigned` list as a whole word or as its whole name keys its own columns: each body cell in them is also read on one line after that keyword, and its findings are kept. For this test, case is ignored and every character that is not an ASCII letter or digit separates words. A lower-case letter or digit followed by an upper-case letter is also a word break. A keyword never counts inside another word, so `Author` holds none. A finding in another column of the table stays as the text's own lines leave it. A body row whose cells have no known place in the text (a block-quoted Markdown table, a row whose text is not the grid's row) is read whole after the keyword instead. A table's header rows are read with its body rows, and a finding in the header rows is kept. A CSV record that spans lines is also read on one line, and its findings are kept."
- **Spec 15 SEC-071**, add: "Table cells take their mask from the masked extracted text where they sit (spec 03 ING-144). A version's findings are counted per secret and rule. A cell that stands at several places in the text (each row of a merged cell, a wide table's column name on every row) is one finding of each rule that masked it, masked at each of those places."
- **Spec 03 ING-144** (or section 9.2): unchanged from the FB-U18d report. Add to ING-142: "A chunk's `cell_range` counts the rows as the unmasked text lays them out."
- **Spec 03 ING-094**, add: "With tables, a finding is a secret: one row per secret and rule, at the earliest place a rule found it."
- `[CAL]` rows, or a sentence naming them as implementation bounds: the header-context allowance (twice the tables' text plus 64 Ki characters, one for the whole text) and the group size (4 Ki characters). Spec 15 SEC-065 or a note may state the measured cost: the keyword lines add each keyed body cell and `len(keyword) + 2` characters.

## CH rows

None proposed: no plan, spec or kickoff was edited.

## Not completed and open

The brief is done. Open for the coordinator:

- The spec wording above, and the FB-U18d report's Task 27 note, which still holds (the API is unchanged).
- The FB-U18d report's deviation 2 (the keyword list is a copy; a public accessor in `security/secrets.py`) is still open.
- The full parallel tree and the serial whole-tree pass were not run, because other agents work in the same tree. I ran my own files and the `pipeline` suite.
