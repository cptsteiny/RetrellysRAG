# M1 P2 fix batch FB-U18c: cells masked from the masked version text (U18-S1, U18-D3, U18-S2)

| | |
|---|---|
| Batch | FB-U18c (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 23; secret masking of Task 27) |
| Review | `docs/plans/reviews/m1-p2-u18.md`, "Re-review of FB-U18b" (U18-S1, U18-S2) and "Audit of the re-review of FB-U18b" (owner's decision); kickoff deferred row U18-D3 |
| Result | The rebuilt-row checks are gone. Each cell takes its mask from the masked version text where it sits; the version text's scan reads each table's header rows with its body rows and masks a cell at every place once it is masked at one. Every new test was red on `HEAD` (or, for an API-new test, fails on a planted fault) and passes now; 30 planted faults, each killed. Nothing committed |

## The mechanism

**1. A cell's places** (`tables._layout`, `_align_rows`). A table's text has one place per grid
row in one of three forms; each row's span is aligned with the masked text by a matcher that
knows that form exactly:

| Form | Tables | How a row is found |
|---|---|---|
| `serial` | Office, HTML, EPUB (one block, one line a row, `serialize_rows`) | The row as `serialize_rows` writes it (pipe form up to `wide_columns`, else `name: value`), built piece by piece against the line: separators and number names are literals; a cell's text is its line form (`_cell_line`; a run of line breaks one space, `\|` two characters for one `|`), with the origin of each character. A merged cell has a place in every position it spans; a header cell also has one as its column's name on every wide row (`_name_sources`, the last header row's cell, a cell spanning it included) |
| `markdown` | Markdown (one block, the file's lines, the delimiter row left out) | The line split as markdown-it splits a table row: trimmed (its trim set), `\|` inside a cell, an empty first and last piece dropped, each piece trimmed; a cell is its piece |
| `records` | CSV (one block a record) | The record's fields (its cells by column, a gap an empty field) under each delimiter the CSV parser chooses from; a field is quoted when its text starts with `"` (`""` for a quote, line breaks kept), plain otherwise; a `*` where a field starts may be either, and a `*` where a delimiter or a quote stands is read as it. Every reading that reaches the record's end is followed (at most four at once) and their starred characters are joined |

Matching compares the cell's text with the masked text: equal, or `*` (which stars the cell's
character). Any other difference means the text there is not the row.

**2. The grid** (`tables._masked`, called by `chunk_table` on the masked text it is given). A cell's
character is starred when the masked text starred it at any of the cell's places. The summary is
built from the masked grid and masked again as a whole (`mask`), as before. A CSV chunk's
`native.columns` (the header names, copied from the block) now holds the masked grid's header
cells (a name that is not its header cell's text is starred whole).

**3. The version text's scan** (`tables.scan_with_table_context`, new, public). This is the
masking site of the version text: Task 27 (`ingest/document.py`, not yet written; no code in
`src/` masks a version text today) calls it in place of `security.secrets.scan(text)` and masks
with `security.secrets.mask(text, findings)`. It returns the text's own findings plus:

- **Header context (U18-D3).** For each table with header rows and body rows, each body row is
  scanned on one line: the header rows' texts, each followed by a space, then the row's text (a
  line break inside a CSV record read as a space, so lengths are kept). A finding there becomes a
  finding at the same characters of the text, clipped to the header rows and the row. While
  these lines cost at most twice the table's text plus 64 Ki characters (`[CAL]`) each holds one
  row and the findings in the row are kept too (a column named `api_key` over a token). Past
  that, the remaining rows go in groups of at least the header's length and at least 4 Ki
  characters (`[CAL]`), and only findings in the header rows are kept (rows of a group are no
  context for each other). Every body row is context for the header; the total is at most about
  five times the table's text. A row holding `retrellys:allow-secret` is left out (on a group's
  line it would drop every finding); a header holding it gives none.
- **Every place.** With those findings the text is masked once in memory and each table's rows
  are aligned with it (step 1); each cell character masked at one place gets a finding at every
  other place of the cell (one finding a run of characters, under the rule of the run that masked
  it). So a merged cell masked in its first row is masked in its second, and a wide table's
  header name is masked on every body line, not only on the line that held the keyword. The
  masked text keeps every offset and line break (SEC-070), which chunk spans rely on.

## The invariant and its cases

Invariant (owner): a cell's characters are in clear in the stored grid or the summary only if
they are in clear in the masked version text.

| Case | What happens | Test |
|---|---|---|
| A cell with verified places | Starred exactly where the text starred it at any place | the three U18-S1 probes; `test_real_parser_tables_place_every_cell__ING_141__ING_144` (5 formats, exact grid); the FB-U18b probes in `test_tables.py` (narrow key-value, wide assigned, wide header keyword, wide name is the secret, break in cell, pipe in cell) |
| A row whose text is not the row (no verified place) and whose masked text holds a `*` | Each cell covering the row is starred whole (a `*` there may be the cell's; which characters is unknown) | `test_a_row_the_text_does_not_hold_is_masked_by_its_cells__ING_144__SEC_071` |
| Such a row whose masked text holds no `*` | The text hid nothing there. Each cell is masked by `mask` alone (line breaks kept) and as one line: either the cell is in the row in a form the matcher does not know, where nothing was masked, or the text does not carry it, and then the mask's own reading is all there is | same test, and `test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144` |
| A table whose text does not hold one place per grid row (`_layout` None), or whose grid covers more row entries than twice its text plus 64 Ki | The whole table as one such row (a `*` anywhere in its text: every cell starred whole; else each cell alone and as one line) | `test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144`, `test_a_grid_far_larger_than_its_text_is_not_walked__ING_103[spans]` |
| The caption (no table's text holds it: HTML writes the rows only) | Masked alone and as its summary line, and inside the summary as a whole (the FB-U18b handling) | `test_a_caption_with_no_place_is_masked_alone_and_as_its_summary_line__ING_144[as_one_line, alone]`, `[caption_break]` |
| Tables off (ING-131) | No table block and no grid exist, so there is no cell to store; the table's text is paragraphs masked as any text. The header-context step does not apply (a known limit, below) | — |
| A token used as a column name (U18-D3) | Masked in the header line, on every wide body line, in every chunk text and index header, the stored header cell, the summary and `native.columns` | `test_header_token_masked_in_every_chunk_text__SEC_060__ING_142[csv, markdown, office, office_wide]` |
| Random tables | Over 150 tables per form (Office narrow and wide, zero to two header rows, merged cells, captions; CSV with four delimiters, quotes, line breaks; Markdown with escaped pipes), every value of length 12 or more the masked text masks is in clear in no stored cell, caption, summary, chunk text, index header or `native.columns`; each caption's own findings likewise. The test asserts more than 100 such values and more than 5 found only through the context | `test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[office, csv, markdown]` |

## Items handed over and how each was met

| Item | What was done | Test that shows it |
|---|---|---|
| U18-S1 probe (a) wide CSV with header: header of 40,002 fields, record `api_key` + 40,000 empty fields + token (40,032 characters) | The record's cells follow its masked text | `test_cell_secrets_masked_in_the_text_form_of_each_row__ING_144__SEC_065[wide_csv_header]` |
| U18-S1 probe (a) narrow CSV: `api_key,<99,960 characters>,<token>` (99,993 characters) | same | `[narrow_csv_long]` |
| U18-S1 probe (b) Office table of line-break cells (header `api_key`, token below, 300 rows of 13 cells `x` + 40 line breaks) | The serial form maps each run of breaks to one space | `[office_break_cells]` |
| U18-S1 exit test | The review's name, the three probes, real rules; each fails at `HEAD` (red run below) | the same test |
| FB-U18b probes that passed | Unchanged assertions in `tests/ingest/test_tables.py`; docstrings now describe the new mechanism | `test_cell_secrets_masked_in_their_row_context__ING_144__SEC_071[7 cases]`, `test_cell_secrets_masked_in_a_sparse_csv_grid__ING_144__SEC_071`, `test_cell_secrets_masked_in_the_exact_row_form__ING_144__SEC_063`, `test_a_cell_secret_on_a_long_row_is_masked_alone__ING_144__SEC_071`, `test_secrets_in_cells_and_caption_are_masked_in_summary_and_grid__ING_144`, `test_a_mask_that_changes_the_length_is_refused__ING_144` |
| U18-D3 | `scan_with_table_context`: header context and every place | `test_header_token_masked_in_every_chunk_text__SEC_060__ING_142[4]`, `test_header_context_reaches_every_row__SEC_060__ING_142`, `test_a_cell_masked_at_one_place_is_masked_at_every_place__SEC_071__ING_141` |
| U18-S2 F8 (names from the first header row) | Test with two header rows, exact grid | `test_wide_names_are_the_last_header_row__ING_141__ING_144[False]`, `[True]` (fault F8 fails both) |
| U18-S2 F1 (a header cell merged over both header rows not a name) | same | `[True]` |
| U18-S2 F7 (budget from the whole text) | The grid's budget is gone: `chunk_table` builds no row and has no `text_size`. The new budget (header contexts) is the table's own text; its fault, `budget = 2 * len(text)`, fails `test_header_contexts_cost_a_bounded_multiple_of_the_table_text__SEC_065__ING_103[2000000]` (a 3,000-row table after 2 MB of prose) | that test |
| Random check across shapes and formats | As above | `test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071` |

## Files created or changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/tables.py` | `_masked` rewritten (cells from the masked text); removed `_exact_rows`, `_compact_rows`, `_row_cells`, the row-form budget and `_Starrer.form/literal/end_line`; new `_Layout`, `_lines`, `_layout`, `_delimiter_at`, `_Aligner`, `_Forms`, `_row_cost`, `_cells_by_row`, `_serial_row`, `_markdown_row`, `_csv_field`, `_record_row`, `_placeable`, `_align_rows`, `_starred_text`, `_checked`, `_MaskedColumns`, `_Contexts`, `_every_place`; public `scan_with_table_context`; `chunk_table` masks `native.columns` and checks the summary mask's length; module and function docstrings |
| `tests/ingest/test_table_masking.py` | New: 18 test functions, 34 items |
| `tests/ingest/test_tables.py` | Docstrings of five masking tests (no assertion changed) |

`security/secrets.py` was not changed: `scan`, `mask`, `ScanFinding` and `ALLOW_MARKER` are used
as they are. No parser changed.

## Requirements now covered by passing tests

ING-090, SEC-071 (cells, caption, summary, `native.columns` and chunk texts masked; a table's
text masked consistently at every place of a cell); SEC-060 (keyword on the line, through the
header context); SEC-065 (the line limit: a cell follows its row's own line); SEC-070 (lengths
kept); ING-141 (the serial form's places, the last header row's names, last-wins overlaps);
ING-142 (header tokens in every chunk text); ING-144; ING-094 (a scan error propagates);
ING-103 (bounded cost of placing cells and of the contexts).

## Red run (before the code)

The new file against the code at `HEAD` (`tables.py` as of `2c98b40`), run as
`uv run pytest -n 0 -q -p no:cacheprovider tests/ingest/test_table_masking.py`: **17 failed, 3
passed** (the file then held 20 items).

| Test | Red output |
|---|---|
| `test_cell_secrets_masked_in_the_text_form_of_each_row__ING_144__SEC_065[wide_csv_header]`, `[narrow_csv_long]`, `[office_break_cells]` | `assert False` where `False = all(<genexpr>)` on `all(TOKEN not in c.text for c in result.plan.grid.cells)`: the token stored in clear in a cell, the text masking it (the behaviour red of U18-S1) |
| `test_a_row_the_text_does_not_hold_is_masked_by_its_cells__ING_144__SEC_071` | `At index 1 diff: ['api_key', '************************'] != ['*******', '************************']` |
| `test_header_token_masked_in_every_chunk_text__SEC_060__ING_142[4]`, `test_a_body_token_keyed_by_its_header_is_masked__SEC_060__ING_144`, `test_header_context_reaches_every_row__SEC_060__ING_142`, `test_header_contexts_cost_a_bounded_multiple_of_the_table_text__SEC_065__ING_103[2]`, `test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[3]`, `test_csv_cells_are_placed_in_quoted_and_masked_fields__ING_144[2]` | `AttributeError: module 'retrellysrag.ingest.tables' has no attribute 'scan_with_table_context'` (API new). The header tests also assert the gap first (`TOKEN in _real_mask(done.text)`), which holds at `HEAD`. The behaviour red of each is its planted fault below (D3-no-context-scan, D3-pair-rows-unkept, D3-no-last-group, F7-budget-whole-text, S1-no-union, PLACES-none) |
| Passed at `HEAD` | `test_wide_names_are_the_last_header_row__ING_141__ING_144[False]`, `[True]` (the review's F8 and F1 probes pass on `2c98b40` too), `test_a_caption_with_no_place_is_masked_alone_and_as_its_summary_line__ING_144` (the caption handling is kept). Each fails on its fault below |

Tests added after the red run (each written for a fault that survived, or for a branch added
while the random check ran): `test_a_cell_masked_at_one_place_is_masked_at_every_place__SEC_071__ING_141`,
`test_a_scan_error_propagates__ING_094`, `test_real_parser_tables_place_every_cell__ING_141__ING_144[5]`,
`test_csv_alignments_that_meet_join_their_stars__ING_144`,
`test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144`,
`test_a_grid_far_larger_than_its_text_is_not_walked__ING_103[2]`,
`test_a_record_read_many_ways_gives_up_early__ING_103`,
`test_overlapping_cells_take_the_last_as_the_serial_form_does__ING_141`, and the caption test's
`[alone]` case. Each fails on its planted fault (table below). The every-place step itself came
from the random check: its first run failed (`('office', 'fkJmSUDf4zMe4UuXlgMk8S09', ...)`: a
merged cell masked in its first row and in clear on its second row's line of the text), and the
`office_wide` header case failed the same way (the header name in clear on a body line).

## Guards and branches, with the test and the mutant

| Guard or branch | Named failure | Test | Mutant |
|---|---|---|---|
| Cell stars from its aligned places | U18-S1 | the three probes, the random check, 31 more | S1-no-union |
| Names from the last header row | U18-S2 F8 | `test_wide_names_are_the_last_header_row__ING_141__ING_144[*]` | F8-first-header-row |
| A cell merged over the last header row is a name | U18-S2 F1 | `[True]` | F1-merged-not-name |
| Context budget from the table's own text | U17-F3 cost; F7's analogue | `test_header_contexts_cost_a_bounded_multiple_of_the_table_text__SEC_065__ING_103[2000000]` | F7-budget-whole-text |
| Header context scanned | U18-D3 | the header tests, the random check (csv, markdown) | D3-no-context-scan |
| The last group | U18-D3 past the budget | `test_header_context_reaches_every_row__SEC_060__ING_142` | D3-no-last-group |
| Rows of a group not kept | rows masking each other (over-masking) | same | D3-group-rows-kept |
| Row findings kept in single-row lines | a body token keyed by its header | `test_a_body_token_keyed_by_its_header_is_masked__SEC_060__ING_144`, the CSV quoted case | D3-pair-rows-unkept |
| Marker rows left out | a marker row silencing a group's line | `test_header_context_reaches_every_row__SEC_060__ING_142` | D3-marker-row-kept |
| Every place | a merged cell or a wide name in clear on another line | `test_a_cell_masked_at_one_place_is_masked_at_every_place__SEC_071__ING_141`, `[office_wide]`, random office | PLACES-none |
| Every place adds only unmasked characters | (findings only where the text is clear) | same three | PLACES-unstarred-only |
| No place, `*` in the row: whole cells | a cell whose place is unknown beside a masked value | `test_a_row_the_text_does_not_hold_is_masked_by_its_cells__ING_144__SEC_071`, random csv | NOPLACE-whole-as-alone |
| No place, no `*`: cell as one line | `password:` and its value on two lines | `test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144`, the row test | NOPLACE-alone-no-line |
| No place, no `*`: cell alone | a line form over the line limit | `test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144` | NOPLACE-alone-skipped |
| Caption as its summary line | the keyword on the caption's first line | caption `[as_one_line]`, `[caption_break]`, random office | CAPTION-no-line |
| Caption alone | a caption line over the line limit | caption `[alone]` | CAPTION-not-alone |
| `native.columns` masked | the header token in a CSV chunk's native | `[csv]` header test, reaches-every-row, random csv | NATIVE-columns-clear |
| Summary masked as a whole | the `name: value` summary line | the sparse CSV test, the length test | SUMMARY-unmasked |
| Mask length checked | a mask that breaks offsets | `test_a_mask_that_changes_the_length_is_refused__ING_144` | MASK-length-unchecked |
| Markdown `\|` drops the backslash | a pipe in a cell | `test_real_parser_tables_place_every_cell__ING_141__ING_144[markdown]` | MD-escape-kept |
| Markdown line trimmed | an indented row | same | MD-line-untrimmed |
| CSV `""` read as one quote | a quote in a quoted field | `[csv]` real parser, the CSV quoted case | CSV-dquote-single |
| CSV delimiters tried | a `;` file | `[csv]` real parser | CSV-comma-only |
| Readings that meet are joined | a reading that leaves a starred character in clear | `test_csv_alignments_that_meet_join_their_stars__ING_144` | CSV-join-overwrites |
| At most four readings at once | quadratic work on a starred record | `test_a_record_read_many_ways_gives_up_early__ING_103` | CSV-no-state-cap |
| Records layout needs one block a row | a row with no span never masked | `test_a_table_whose_text_lacks_a_row_masks_its_cells_alone__ING_144` | LAYOUT-records-count |
| Row entries bounded by the text | U17-F3 (cells over all rows) | `test_a_grid_far_larger_than_its_text_is_not_walked__ING_103[spans]` | COST-row-cost |
| A line shorter than its separators builds nothing | U17-F3 (2,000,000 columns) | `[columns]` | COST-shortest-line |
| Overlaps: the later cell wins | a row with overlapping cells read wrongly | `test_overlapping_cells_take_the_last_as_the_serial_form_does__ING_141` | SERIAL-merged-last-wins |
| Literals may be `*` | a number name or separator inside a finding | random office | ALIGN-literal-strict |

Error classes. Nothing in this batch catches an exception. `scan_with_table_context` lets an error
of the scan propagate (`test_a_scan_error_propagates__ING_094`); Task 27 records it as
`ING_SCAN_FAILED` (ING-094: fail the document, nothing stored, not retried). `chunk_table`
raises `ValueError` for a mask that changes a length (a caller's bug, a per-document failure,
plan choice 15), now also for the summary's mask.

## Planted faults

Each fault was a one-line change to `src/retrellysrag/ingest/tables.py` in a scratch worktree
detached at `HEAD` with this batch's three files copied in, `__pycache__` removed and byte code
off before each fault, run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 6 -m "not serial" -p no:cacheprovider tests/ingest/test_tables.py tests/ingest/test_table_masking.py`;
baseline `77 passed` (75 before the last tests were added). The worktree was removed afterwards.
The first run left five faults alive (D3-marker-row-kept, NOPLACE-alone-skipped,
CAPTION-not-alone, MD-line-untrimmed, SERIAL-merged-last-wins, each `75 passed`); the tests named
above were added for them and the whole list was run again:

| Fault | Change | Result |
|---|---|---|
| S1-no-union | `stars.setdefault(i, set()).add(j)` in `_masked` becomes `pass` | 34 failed |
| F8-first-header-row | `cell.row <= header - 1 < cell.row + cell.row_span` becomes `cell.row <= 0 < ...` | 3 failed: both `wide_names` cases, random office |
| F1-merged-not-name | it becomes `cell.row == header - 1` | 2 failed: `wide_names[True]`, random office |
| F7-budget-whole-text | `budget = 2 * size + ...` becomes `2 * len(text) + ...` | 1 failed: the cost test `[2000000]` |
| D3-no-context-scan | the final `contexts.flush()` becomes `pass` | 11 failed |
| D3-no-last-group | `if group:` becomes `if False:` | 1 failed: reaches-every-row |
| D3-group-rows-kept | `self._part(span, keep_rows)` becomes `self._part(span, True)` | 1 failed: reaches-every-row |
| D3-pair-rows-unkept | `keep_rows=True` becomes `False` | 2 failed: body-token test, CSV quoted case |
| D3-marker-row-kept | the marker test dropped from the row loop | 1 failed: reaches-every-row |
| PLACES-none | `if placed and found:` becomes `if False:` | 3 failed: every-place, `[office_wide]`, random office |
| PLACES-unstarred-only | the `masked[p] != "*"` filter becomes `False` | 3 failed: same |
| NOPLACE-whole-as-alone | `whole.update(found)` becomes `alone.update(found)` | 2 failed: the row test, random csv |
| NOPLACE-alone-no-line | the cell's one-line segment becomes `pass` | 2 failed: the row test, the lacks-a-row test |
| NOPLACE-alone-skipped | the cell's alone segment becomes `pass` | 1 failed: the lacks-a-row test |
| CAPTION-no-line | the caption's one-line segment becomes `pass` | 3 failed: `[caption_break]`, caption `[as_one_line]`, random office |
| CAPTION-not-alone | the caption's alone segment becomes `pass` | 1 failed: caption `[alone]` |
| NATIVE-columns-clear | the `native["columns"]` line becomes `pass` | 3 failed |
| SUMMARY-unmasked | `_checked(` on the summary becomes `(lambda _m, t: t)(` | 2 failed: sparse CSV test, length test |
| MASK-length-unchecked | the length test becomes `if False:` | 1 failed: the length test |
| MD-escape-kept | `pieces[-1].pop()` becomes `pass` | 1 failed: real parser `[markdown]` |
| MD-line-untrimmed | the line's leading trim becomes `while False:` | 1 failed: real parser `[markdown]` |
| CSV-dquote-single | `range(2 if quoted and w == '"' else 1)` becomes `range(1)` | 2 failed |
| CSV-comma-only | `for d in _CSV_DELIMITERS:` becomes `for d in (",",):` | 1 failed: real parser `[csv]` |
| CSV-join-overwrites | `if end in following:` becomes `if False:` | 1 failed: the join test |
| CSV-no-state-cap | `len(states) > _RECORD_STATES` dropped | 1 failed: the many-readings test |
| LAYOUT-records-count | the records layout returned whatever its block count | 1 failed: the lacks-a-row test |
| COST-row-cost | the `_row_cost` bound dropped | 1 failed: `[spans]` |
| COST-shortest-line | `if span[1] - span[0] < shortest:` becomes `if False:` | 1 failed: `[columns]` (traced peak 112 MB before the fix that builds the wide names lazily) |
| SERIAL-merged-last-wins | `for i in cells:` becomes `for i in reversed(cells):` | 1 failed: the overlap test |
| ALIGN-literal-strict | a literal must equal the text, no `*` | 1 failed: random office |

One guard was removed instead of tested: a range check on the rule lookup in `_every_place`. A
verified row differs from its cells only where the findings wrote `*`, so every star it reads
lies in a run of findings; the check could not be reached.

## Commands and results (Python 3.13.18 and 3.12, macOS)

| Command | Result |
|---|---|
| `uv run ruff check src/retrellysrag/ingest/tables.py tests/ingest/test_table_masking.py tests/ingest/test_tables.py` | `All checks passed!` |
| `uv run ruff format --check` on the same three files | `3 files already formatted` |
| `uv run pytest -n 0 -q tests/ingest/test_table_masking.py tests/ingest/test_tables.py` | `77 passed, 1 deselected` |
| `uv run pytest --serial -q tests/ingest/test_tables.py tests/ingest/test_table_masking.py` | `1 passed, 77 deselected` (`test_ragged_csv_grid_is_bounded__ING_103__ING_144`) |
| `uv run --isolated --python 3.12 pytest -q tests/ingest/test_tables.py tests/ingest/test_table_masking.py` | `77 passed` |
| `uv run --isolated --python 3.12 pytest --serial -q tests/ingest/test_tables.py` | `1 passed, 43 deselected` |
| `uv run pytest --suite pipeline -q` (main tree) | `11 failed, 1681 passed`: all 11 in `tests/ingest/parsers/test_office.py` and `test_office_work.py`, files another agent is editing (uncommitted `office.py`, `test_office.py`, `test_office_work.py`, `blocks.py`, `html.py`, `parse_child.py`, `parse_pool.py`, `rtf.py` in the tree). Not fixed, not mine |
| The same suite in the scratch worktree (`HEAD` + this batch's three files only) | `1632 passed`; `--serial`: `4 passed, 3877 deselected`; `tests/ingest tests/security`: `1418 passed` |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | see the last line of this report |

The full parallel tree and its serial pass were not run: other agents work in the same tree. The
slowest new test takes 0.41 s. A scratch measurement on a 5 MB CSV of 50,000 rows:
`scan_with_table_context` 2.3 s (the bare scan 0.65 s), `chunk_table` 1.1 s.

## Deviations and assumptions

1. **The masking site is a new function, since Task 27 is not written.** Dispatch: "the masking
   site of the version text (find it, likely drafts.py or the pipeline)". No code in `src/`
   masks a version text: `prepare_document` (Task 27, `ingest/document.py`) does not exist. The
   site is `tables.scan_with_table_context(text, blocks, scan, *, wide_columns)`; Task 27 must
   call it with the assembled text and blocks, `scan = lambda t: secrets.scan(t, rules,
   path=rel_path)` and `wide_columns = ingest.tables.wide_columns`, then
   `secrets.mask(text, findings)`, and store these findings as the version's finding rows
   (ING-094). The plan's Task 27 text does not name it yet; proposed edit below.
2. **Body rows keyed by the header are masked too, within the budget.** Dispatch: "masking the
   header line with its rows as context". The same line also finds a body token whose keyword is
   the column name (`api_key` over a token in a narrow CSV); keeping those findings restores, in
   the text and every chunk, the protection FB-U18b's `name: value` context gave only the grid.
   Past the single-row budget (twice the table's text plus 64 Ki) body findings from the header
   are not kept: rows of a group would otherwise mask each other's tokens. A wide Office or HTML
   table writes the names on every row already, so the text's own scan reads them there.
3. **Every place.** Not named in the dispatch; found by the random check. Without it a merged cell
   masked on one row's line and a wide header name masked on one body line stay in clear on the
   others, so a chunk shows what another chunk hides, and U18-D3's exit test fails for a wide
   Office table (`[office_wide]`).
4. **No place, no `*`: masked alone and as one line.** Spec 15 SEC-071: "table cells ... go
   through the same function". When a row's text is not the row and holds no `*`, the text hid
   nothing there; the cell is either there in a form the matchers do not know, or not carried by
   the text, and the mask's own reading of the cell is applied. With a `*` the cell is starred
   whole: which of its characters the text hid is unknown. Only exotic texts reach this path (a
   Markdown table inside a block quote, a hand-built block); every parser's table placed every
   cell in `test_real_parser_tables_place_every_cell__ING_141__ING_144`.
5. **A cell character starred at any place is starred** (union), which is stricter than the
   invariant where the text masks a cell at one place only; with step 3 the text then masks it at
   every place too.
6. **A run of line breaks** is one space in a serialized row; a starred space stars the run's
   first character only (the rest are line breaks, which carry nothing; `\n` is kept by SEC-070).
7. **The Markdown trim set and the CSV delimiters are copied** (markdown-it's `mdTrim` set;
   `parsers.csv.DELIMITERS`) rather than imported: the library is wrapped in the Markdown parser
   only (MST-041), and `tables.py` imports no parser. A mismatch only sends a row to the no-place
   path, never leaves a masked character in clear.
8. **No fingerprint change.** No source version has been stored by this code (Task 27 is not
   written), and no parser changed, so nothing needs reprocessing; no parser revision was bumped.
9. **`tables.py` is now 1,136 lines.** The masking could move to its own module, but it uses the
   serial form's private helpers (`_cell_line`, `_line_form`, `_layout`); a split is left to the
   coordinator.

## Known limits (stated, not fixed)

| Limit | Where |
|---|---|
| A header line over about half of `ingest.secrets.max_line_chars` makes its grouped lines pass the line limit, so the entropy rule does not read them (single-row lines still read the first rows) | `scan_with_table_context` docstring |
| Past the single-row budget a body token keyed only by its header is not masked | deviation 2 |
| Tables off (ING-131): no header context; and the CSV parser's paragraph blocks still carry `native.columns` in clear, which a text chunk would copy into its placement. Not in this batch's files (the text chunker, Task 24, and Task 27's "mask every stored string"): proposed for Task 27 | coordinator |

## Proposed plan and spec text

**Plan, Task 27 (proposed edit, for the coordinator):** in "Interfaces", "scan" becomes "scan
(`tables.scan_with_table_context` over the assembled text and blocks, with
`security.secrets.scan` and the source's path, and `ingest.tables.wide_columns`)", and
`test_secret_masked_in_every_stored_string__ING_090__MST_124__SEC_071` adds a header-cell token
whose keyword is in a body row, a CSV `native.columns` with tables off, and a merged cell.

**Spec 03, for spec pass 2 (draft wording):**

- ING-090, after its second sentence: "A table's header rows are also scanned with each body row
  on one line (the header rows, then the row), and a finding there is a finding of the text; a
  table cell's characters masked at one of its places in the text are masked at every place
  (each position a merged cell spans, and in the wide form its column's name on every row)."
- ING-144 (or section 9.2): "The stored cell grid is masked as the version's masked text masks
  each cell where it sits: a cell's characters are in clear in the grid or the summary only
  where they are in clear in the masked text. A cell whose row's text does not hold the row is
  starred whole when that text holds a masked character, else masked by itself. The caption,
  which the text does not hold, is masked by itself and as the summary's line; the summary is
  masked as a whole."
- Spec 15 SEC-071, add: "Table cells take their mask from the masked extracted text (spec 03
  ING-144)."
- A `[CAL]` row each for the context budget (twice the table's text plus 64 Ki characters) and
  the group size (4 Ki characters), or a sentence naming them as implementation bounds.

## CH rows

None proposed: no plan, spec or kickoff was edited.

## Not completed

Nothing in the brief is left. Open for the coordinator: deviation 1 (Task 27 must call
`scan_with_table_context`), the tables-off `native.columns` limit, and the 11 Office test failures
in the main tree from another agent's uncommitted work.

`uv run pytest tests/docs/test_publishable.py -n 0` after this report: 167 passed.
