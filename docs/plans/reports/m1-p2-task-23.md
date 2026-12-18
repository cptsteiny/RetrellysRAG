# M1 P2 Task 23: Tables

Requirements: ING-131, ING-140, ING-141, ING-142 (extended), ING-143, ING-144, MST-066, DAT-148.
Suite: `pipeline`. Nothing committed or pushed. No spec, plan, kickoff or `docs/changes.md` text edited, so no CH row is proposed.

## What I built

`src/retrellysrag/ingest/tables.py` (new):

| Name | What it is |
|---|---|
| `serialize_rows(grid, *, wide_columns) -> list[str]` | ING-141: one line per grid row; `\| a \| b \|` for at most `wide_columns` columns, `name: value; ...` above; merged cells repeat; `\|` escaped; a line break becomes one space |
| `column_names(grid)` | the wide-form name of each column: its cell in the last header row, else its 1-based number (an empty header cell also gets its number) |
| `summary_text(grid, *, summary_rows, wide_columns) -> str` | ING-144 / MST-066: caption line (when there is one), `Table: <rows> rows, <columns> columns.`, `Columns: ` names joined by `, `, then the first `summary_rows` body rows in ING-141's form |
| `chunk_table(blocks, text, tokens, settings, *, index=None, summary_rows=3, section=0) -> TableChunks` | ING-142 / ING-143: row-group `ChunkDraft`s and the `TablePlan` (grid + summary), built on `drafts.pack` / `placement_for` |
| `TableChunks(drafts, plan)`, `cell_range(first, last, columns)` | the result; the spreadsheet-form range of whole rows (`A2:C5`) |
| `support_indexes(plan, drafts) -> tuple[int, ...]` | DAT-148: indexes of the drafts a table's summary supports (the drafts whose placement names the plan's `table_id`) |
| `tables_enabled(options)`, `TABLES_KEY` | ING-131: reads `ingest.special.tables` from `ParseOptions.settings` (the `ingest.special.` prefix already travels to the parse child through `PARSE_KEY_PREFIXES`); on unless the value is the boolean `False` |

`src/retrellysrag/ingest/parsers/office.py`: the private `_serialize`, `_cell_line`, `_matrix` and `WIDE_COLUMNS` are gone; table block text is `"\n".join(serialize_rows(grid, wide_columns=...))`. `PARSER_REVISION` is now `"3"` (was `"2"`): table text is unchanged with the toggle on, but the toggle-off output is new, so the parser version changes for the fingerprint. `ingest.special.tables` off: a table is one `paragraph` block per row that has text (cells in column order, merged cell once at its first position, joined by a tab; the table's `native` kept), with no `table_id` and no grid; hidden text dropped inside the table flags the first of those paragraphs; `has_tables` is removed from the result's capabilities (as CSV does when it falls back). For `xlsx` the existing loose-row path is reused, so each row carries its own `cell_range` and no table name. `MAX_TABLE_CELLS` is still enforced first.

## Hand-offs met

| Item | How | Test |
|---|---|---|
| Replace Office's private `_serialize` with the shared serializer; test equality | done, as above | `test_office.py::test_office_table_text_is_the_shared_serializer__ING_141` (docx, pptx, xlsx at `wide_columns` 12 and 3: every table block's text equals `serialize_rows` of its own grid; the fixtures reach merged, escaped and line-break cells and both forms) |
| Wide-form column naming becomes Task 23's | `column_names` | `test_wide_form_names_columns_by_the_last_header_row__ING_141` |
| ING-131 tables-off for Office tables (Task 18 deviation 12) | toggle read from `ParseOptions.settings["ingest.special.tables"]` | `test_tables_off_reads_as_paragraphs__ING_131[docx|pptx|xlsx]`, `test_tables_off_keeps_hidden_text_dropped_and_flagged__ING_131`, `test_tables_off_xlsx_rows_keep_their_cell_addresses__ING_131` |
| Handle Task 20's CSV shape | one `table` block per record, grid on the first block: handled as is; I do not want csv.py changed | `test_csv_records_are_the_rows__ING_142`, `test_a_single_record_that_spans_lines_is_one_row__ING_142`, `test_grid_taken_from_the_first_block_that_has_one__ING_140` |

## Red runs

Full disclosure: I drafted `tables.py` before writing the tests (I read the specs and the parsers, wrote the module, then the tests). The red evidence below was taken afterwards, in a scratch worktree at the previous commit:

1. HEAD plus my two test files, no `tables.py`: `tests/ingest/test_tables.py` fails collection with `ModuleNotFoundError: No module named 'retrellysrag.ingest.tables'`; `test_office_table_text_is_the_shared_serializer__ING_141` fails with the same error. That red is the new API, so:
2. Behaviour red: HEAD plus a stub `tables.py` with the full API and no behaviour (`serialize_rows` returns `[]`, `summary_text` returns `""`, `chunk_table` returns no drafts, `tables_enabled` returns `True`), the unchanged HEAD `office.py`: 21 failed, 17 passed (`-k` selection). Failing: every ING-141, ING-142, ING-143, ING-144, DAT-148 test, `test_tables_enabled_reads_the_toggle__ING_131`, `test_tables_off_reads_as_paragraphs__ING_131[docx]`, `[pptx]`, `[xlsx]` (`assert all(b.kind != "table" for b in off.blocks)` is False: HEAD Office ignores the toggle), `test_tables_off_keeps_hidden_text_dropped_and_flagged__ING_131`, `test_tables_off_xlsx_rows_keep_their_cell_addresses__ING_131`, `test_chunk_table_refuses_what_is_not_a_table__ING_140`, `test_cell_range_letters__ING_142`, and the Office equality test. Two tests passed on the stub: `test_cell_grid_kept_as_structure__ING_140` and `test_grid_taken_from_the_first_block_that_has_one__ING_140`, because the stub passes the block's grid through, which is the behaviour. The first is guarded by planted fault M26 (grid rebuilt without cell boxes), the second by the `ValueError` test for a missing grid.
3. `test_a_line_under_the_header_that_is_not_a_delimiter_is_a_row__ING_142`, `test_a_single_record_that_spans_lines_is_one_row__ING_142` and the whitespace case of `test_text_that_is_not_one_line_a_row_is_read_by_line__ING_142` were added after the first planted-fault run found their mutants alive (M16, M19, M22); each now fails on its mutant.

## Planted faults

Each row: one-line change to `src/` in a scratch worktree (detached at the previous commit, my files copied in), run as `PYTHONPATH=<worktree>/src:<worktree> python -m pytest -n 0 -q -x <file>` with the project interpreter, restored after each. All killed (42 faults; the worktree is removed).

| # | Fault | Killed by |
|---|---|---|
| M1 | `wide = grid.columns > wide_columns` becomes `>=` | `test_row_serialization_pipe_and_wide__ING_141` |
| M2 | no `\|` escape | same |
| M3 | line break deleted, not one space | same |
| M4, M4b | column span / row span not repeated | same |
| M5 | name from the first header row, not the last | `test_wide_form_names_columns_by_the_last_header_row__ING_141` |
| M5b | empty header cell keeps an empty name | same |
| M6 | summary rows and columns swapped | `test_csv_records_are_the_rows__ING_142` (and the ING-144 test) |
| M7 | summary lists the header row as a body row | `test_summary_text_fixed_and_deterministic__ING_144__MST_066` |
| M8 | `summary_rows` ignored (always 3) | same |
| M9 | `Columns:` joined by `,` | same |
| M10 | caption line dropped | same |
| M11 | `minimum` not set to 0 (small last group merged into the one before) | `test_row_groups_pack_and_header_as_index_header__ING_142` |
| M12, M12b | index header on the first chunk / on no chunk | same |
| M13 | header rows one too many | same |
| M14 | `row_split` flag dropped | `test_oversize_row_split_flagged__ING_143` |
| M15 | Markdown delimiter row kept as a row | `test_markdown_delimiter_row_belongs_to_no_row__ING_142` |
| M16 | any extra line taken for a delimiter | `test_a_line_under_the_header_that_is_not_a_delimiter_is_a_row__ING_142` |
| M17 | `cell_range` first row 0-based | `test_row_groups_pack_and_header_as_index_header__ING_142` |
| M18 | CSV `native.row_range` not set to the covered rows | `test_csv_records_are_the_rows__ING_142` |
| M19 | record rule ignores `native.row_range` | `test_a_single_record_that_spans_lines_is_one_row__ING_142` |
| M20, M20b | support takes every draft / every draft that has any table id | `test_summary_support_links_every_row_group__DAT_148` |
| M21 | tables always on | `test_tables_enabled_reads_the_toggle__ING_131` |
| M22, M22b | row span not trimmed at start / at end | `test_text_that_is_not_one_line_a_row_is_read_by_line__ING_142` |
| M23 | heading path empty | `test_row_groups_pack_and_header_as_index_header__ING_142` |
| M24 | section dropped | same |
| M25 | plan summary built with `wide_columns=12` | `test_summary_text_fixed_and_deterministic__ING_144__MST_066` |
| M26 | plan grid rebuilt without cell boxes | `test_cell_grid_kept_as_structure__ING_140` |
| M27 | `table_id` not set on the chunk | `test_row_groups_pack_and_header_as_index_header__ING_142` |
| M28 | pack maximum raised (oversize row not split) | `test_oversize_row_split_flagged__ING_143` |
| O1 | Office ignores the toggle | `test_tables_off_reads_as_paragraphs__ING_131[docx]` |
| O2 | Office keeps `has_tables` | same |
| O3 | hidden flag not carried to the first paragraph | `test_tables_off_keeps_hidden_text_dropped_and_flagged__ING_131` |
| O4 | xlsx tables-off path disabled | `test_tables_off_xlsx_rows_keep_their_cell_addresses__ING_131` |
| O5 | Office serializer given `wide_columns=12` | `test_docx_wide_table_uses_name_value_rows__ING_141` (existing); the new equality test also covers it at `wide_columns=3` |
| O6 | Office off: cells joined by space, not tab | `test_tables_off_reads_as_paragraphs__ING_131[docx]` |
| O7 | Office off: empty cells kept | same |
| O8 | Office off: cells in reverse order | same |

M20b first survived (a redundant `block_type` test in `support_indexes`); I removed the redundant check and the test now kills the replacement.

Guards the task adds, each with the fault that removes it alone: `minimum=0` (M11), the delimiter skip and its look-alike test (M15, M16), the record rule (M19), the index header (M12, M12b), whitespace trimming (M22, M22b), the `row_split` flag (M14), the toggle read and the capability drop (O1, O2), the hidden flag on the first paragraph (O3), the xlsx rows-not-table path (O4), `support_indexes`' table-id filter (M20, M20b).

## Commands and results (Python 3.13.18)

- `uv run pytest tests/ingest/test_tables.py tests/ingest/parsers/test_office.py -n 0 -q`: 77 passed (24 items from 22 test functions in `test_tables.py`; 53 in `test_office.py`, one new).
- `uv run pytest --suite pipeline -q`: 1365 passed (26 s).
- `uv run pytest -q` (full parallel run): 3593 passed (86 s). `uv run pytest --serial -q`: 9 passed, 3600 deselected. 3.12 not run (the coordinator runs it).
- `uv run ruff check <my four files>`: `All checks passed!` (exit 0). `uv run ruff format --check <my four files>`: `4 files already formatted` (exit 0).
- `uv run pytest tests/docs/test_publishable.py -n 0 -q`: 167 passed (run again after this report was written).
- Slowest of my tests: 0.07 s; none needs a marker. No test starts a process.

## Readings and deviations (each with the spec text it relies on)

1. **Tables off: one paragraph per row, tab-joined.** ING-131: "With `tables` off ... table text is read as ordinary paragraphs." The text names no unit. A row per paragraph follows the one precedent in the parser (loose rows outside an Excel table are `"\t".join` paragraphs, one per row) and avoids a block per cell. Cells are stripped; a row with no text gives none. For docx and pptx the paragraph's `native` is the table's (`{"table": n}` and the slide keys); the Excel path keeps each row's own `cell_range`.
2. **Summary `rows` is `grid.rows`, header rows included.** ING-144: "`Table: <rows> rows, <columns> columns.`" and "shape (rows and columns)"; spec 02's `tables.n_rows` is the grid's row count. With no header rows `Columns:` lists the column numbers, so the text keeps its three fixed lines (ING-144: "Its text is fixed"). Names in `Columns:` are those of the wide form, so a `|` in a header cell shows as `\|` there too. A caption's line breaks become one space; a blank caption is none. The text has no plural rule (`1 rows`), as written.
3. **`cell_range` form.** Spec 01 section 7 names `cell_range` and gives no syntax. I used the spreadsheet form of whole rows over all columns (`A1:C5`, rows counted from the grid's first row, header rows included, 1-based). An assumption; a spec line would settle it.
4. **A table is not a run of text: `minimum` is 0 inside `chunk_table`.** Step 7 merges a small last chunk of "a run of text chunks (before a special unit ...)"; step 9: "A table is the exception: its rows pack to the target, as ING-142 says"; ING-142: "Consecutive rows pack into a chunk up to `ingest.chunk.target_tokens`". Merging the last group into the one before could pass the target. A row above the target and within the maximum stands alone (step 5, `drafts.pack`).
5. **Row to text mapping** (a chunk's `text` is an exact span, DAT-010; ING-141: "CSV keeps its own text"). One block: the block text's lines are the rows, with one extra line, the delimiter row after the header rows, allowed when it looks like one (Markdown). Several blocks, or a block with `native.row_range`: one row per block (CSV). Otherwise the lines are read as rows and `cell_range` counts lines (lenient, tested), not an error: the spec calls the one-line-per-row form a requirement of the serializer, and a parser that breaks it should not fail the document.
6. **Index header** is the text of the header rows as they stand in the extracted text (so CSV keeps its own, and the Markdown delimiter row is not in it); `None` for a table with no header rows and for the first chunk. A piece of a split row after the first is a later chunk and carries the header.
7. **CSV and Markdown get no `has_tables`/paragraph treatment for the toggle from me.** I did not edit markdown.py or csv.py (not mine).

## Open for the coordinator and later tasks

- **ING-131 is real for Office only.** Markdown (`markdown.py`), CSV (`csv.py`), HTML, EPUB (the other agents' parsers) and PDF still ignore `ingest.special.tables`. Use `tables.tables_enabled(options)`; the form to emit is one paragraph block per row (or the file's lines for Markdown and CSV, which hold their own text), no `table_id`, no grid, and drop `has_tables` from the capabilities. A generic post-parse step in `parse_child` would also work but would not change Office text; I did not add one.
- **`html.py` (another agent's, uncommitted) has its own `_serialize`, `_cell_line` and `WIDE_COLUMNS`** (lines near 91, 175 and 190). It should call `tables.serialize_rows` and `tables.WIDE_COLUMNS`; its output must then be one line per row for `chunk_table`. If it keeps its own copy it can drift from ING-141.
- **CSV shape: fine for my serializer.** Nothing to change in `csv.py`. One consequence: `serialize_rows` is never used for CSV text, only for the summary's body rows (the summary uses the grid; the chunk text keeps the file's records).
- **Masking (ING-090, SEC-071).** The summary and the stored grid are built from `block.table` cells; the extracted text is masked but the grid is separate. Task 27 must mask the grid's cell texts before `chunk_table` reads them (the summary is made from the grid inside `chunk_table`).

## Hand-offs for Task 24's chunker (and Task 27)

- Group table blocks by `table_id` (CSV: several consecutive blocks, the grid on the first only; Markdown, Office: one block). Call `chunk_table(blocks, text, tokens, settings, index=index, summary_rows=<ingest.tables.summary_rows>, section=<section>)` for each group; the blocks must be the version's assembled ones (`PlacementIndex` built from the same `Assembled`).
- Treat each table as a special unit: the chunker closes the open text run before it and opens a new one after it (step 5, step 7); `TableChunks.drafts` go into the plan in order, `TableChunks.plan` into `ChunkPlan.tables`. `ChunkSettings` has `wide_columns` but not `summary_rows`; the summary is not part of the chunker version (it is a derived artifact with its own input fingerprint, DAT-148).
- Drafts come back with `block_type="table"`, `index_header` (None on the first), `flags` (`row_split`, and `oversize` for a piece still over the maximum), `placement.table_id`, `placement.cell_range`, and for CSV `placement.native["row_range"]`. `heading_path` is the first block's, `()` when it has none.
- Step 10's `parent_chunk_id` for a row-group chunk (the table's first row-group chunk) is not set here; `drafts.links` or Task 24 sets it from the drafts that `support_indexes` returns.
- Task 27: the summary's `support` links are `support_indexes(plan, drafts)` mapped to chunk ids; its `generator_kind` is `algorithm`; its text never goes into a chunk's `text`.
- The parse child's import-light rule: `office.py` now imports `ingest.tables`, which imports `ingest.drafts` and `ingest.formats`; `test_parser_module_imports_no_office_library_at_load__ING_103` and the pool-child test still pass, so nothing heavy is loaded.

## Not done

- Python 3.12 not run (coordinator).
- ING-131 for Markdown, CSV, HTML, EPUB, PDF (above).
- No test of `chunk_table` through `parse_pool` (it runs in the parent, not in the child).
