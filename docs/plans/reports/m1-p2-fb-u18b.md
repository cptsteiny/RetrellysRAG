# M1 P2 fix batch FB-U18b: re-review of FB-U18 (U18-R1 to R4)

| | |
|---|---|
| Batch | FB-U18b (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Tasks 22 and 23), the second and last fix round of review unit U18 |
| Review | `docs/plans/reviews/m1-p2-u18.md`, "Re-review of FB-U18" (U18-R1 to R4) and its audit |
| Result | Every item has a test that fails on the code before the change or on its planted fault, and passes now. Nothing committed |

## Invariants fixed against

| Item | Invariant | How the code now holds it |
|---|---|---|
| U18-R1 | No secret the real rules (`security.secrets.scan` and `mask`) find in a table's row text is in clear in the chunk text, `plan.summary`, the stored grid cells or the caption | `tables._masked` hands the caller's `mask` every context a cell has, in batches, and stars in the cell each character starred in any of them: the cell alone; its row's pipe form; its row's `name: value` form (the names are the header cells, so a finding in a name stars the header cell); the caption alone and as its summary line. Each starred character maps back through the line form's origins (a run of line breaks is one space, `\|` two characters for one). The summary is built from the masked grid and then masked as a whole. Chunk texts stay exact spans of the masked version text (DAT-010) |
| U18-R2 | The parent's cost of `expand_units` and `chunk_code` is bounded by a small multiple of the answer's text, whatever the child sends | `codechunk._check_forest`: one pass with a stack over the units' offsets, before any unit text is copied. A unit inside the one before is its child (the rule `_tree` reads); any other unit must start at or after the end of every open unit it leaves (siblings in order, no overlap); at most `MAX_NESTING` + 1 deep. A table that breaks it raises `ValueError`, which the pool answers `ING_PARSE_FAILED` cause `malformed_answer`. The rebuilt texts are then at most `MAX_NESTING` + 1 (33) times the file, and so is `chunk_code`'s walk of the tree |
| U18-R3 | A byte range is exact or None: bytes are counted over the unmasked text | `PlacementIndex`'s docstring states the contract (build it from the assembled text before masking; the chunkers cut the masked text, whose offsets and line breaks are the same). `chunk_code`'s own index, which has only the masked text, maps bytes at the block's edges and none inside (`encoding=None`) |

## Items handed over and how each was met

| Item | What was done | Test that shows it |
|---|---|---|
| U18-R1 (narrow probe) | Row pipe-form context | `test_cell_secrets_masked_in_their_row_context__ING_144__SEC_071[narrow_key_value]` (`\| api_key \| <24-character token> \|`) |
| U18-R1 (wide probe) | Row `name: value` context | `[wide_assigned]` (`password: hunter2hunter2; c0: v; ...`) |
| U18-R1 (header and cell) | Names are header cells in the wide context; a finding in a name stars the header cell | `[wide_header_keyword]` (the keyword is the header, the token the cell), `[wide_name_is_the_secret]` (the token is the header, the keyword a body cell) |
| U18-R1 (offsets) | Origins of the line form | `[break_in_cell]` (`password:\r\n<value>`: two break characters, one space), `[pipe_in_cell]` (`x\|y <token>`); each asserts the exact starred cell text |
| U18-R1 (caption) | Caption alone and as its summary line | `[caption_break]` (`api_key:\n<token>`, a finding only on one line) |
| U18-R1 (summary masked again) | `mask(summary_text(...))` | `test_cell_secrets_masked_in_a_sparse_csv_grid__ING_144__SEC_071` (the summary's `password: hunter2hunter2` row is starred; the record's text holds the value in clear, so its cell keeps it) |
| U18-R1 (cost, U17-F3) | A row form is built exactly only while it costs at most twice the table's text plus 64 Ki characters; beyond that the pipe form is built from each row's own cells, and the `name: value` form is left to the summary's mask | `test_cell_secrets_masked_in_a_sparse_csv_grid__ING_144__SEC_071` (3,001 columns; token in a record `api_key,<token>`), `test_ragged_csv_grid_is_bounded__ING_103__ING_144` (`serial`, unchanged, still passes: 4,002 x 4,001 positions, traced peak under 50 MB) |
| U18-R1 (exact form kept) | The exact form, every empty position written, for a table whose text is its serialized rows | `test_cell_secrets_masked_in_the_exact_row_form__ING_144__SEC_063` (an extra rule that reads two empty cells between a name and its value) |
| U18-R1 (alone kept) | The cell alone is still a context | `test_a_cell_secret_on_a_long_row_is_masked_alone__ING_144__SEC_071` (a record of 80,000 characters whose pipe form passes the entropy rule's 100,000-character line limit) |
| U18-R1 (mask contract) | A mask that changes a batch's length raises `ValueError` | `test_a_mask_that_changes_the_length_is_refused__ING_144` |
| U18-R2 | `_check_forest`, before any text is copied | `test_unit_table_that_does_not_nest_is_refused__ING_103[crossing]`, `[out_of_order]`, `[too_deep]`, `[whole_file_repeated]`; `test_a_table_of_repeated_whole_file_units_fails_before_any_text_is_built__ING_103` (the review's probes through `parse_pool._decode_answer`: a 100 KB file with 2,000 whole-file units, and 3,000 nested units; traced peak under 20 times the answer); `test_units_that_nest_within_the_bound_are_accepted__ING_103` (33 levels, a child equal to its parent, touching siblings, a zero-length unit); real parser output: `test_deep_nesting_parses_without_failure__ING_243` and every existing code test |
| U18-R3 | Contract in `PlacementIndex`; `chunk_code`'s own index maps edges only | `test_byte_ranges_exact_after_masking__ING_113` (the review's Python probe, `'password': 'äöüßéàç12'` in a statement of 7 line breaks, chunked from the masked text with the index built per the contract: every range exact; and a COBOL file of the same shape chunked with no index: every range exact or None) |
| U18-R4 (a) | Test | `test_unit_and_byte_starts_before_the_file_block_are_refused__ING_103` (a file block at offset 3, every unit one character earlier) |
| U18-R4 (p) | Test | same test (byte start one before the file block's) |
| U18-R4 (s) | Test | `test_inline_runner_rebuilds_the_unit_blocks_as_the_pool_does__ING_103` (an in-process parse of a file with units equals the pool's decoding of the parser's answer) |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/tables.py` | `_line_form`, `_Starrer`, `_row_cells`, `_exact_rows`, `_compact_rows`, `_name_sources`, `_masked` rewritten (row contexts, budget); the summary masked again; docstrings |
| `src/retrellysrag/ingest/codechunk.py` | `MAX_NESTING` moved here (exported); `_check_forest`; `_unit_blocks` checks every unit, then the forest, then builds the blocks; `chunk_code`'s own index `encoding=None`; docstrings |
| `src/retrellysrag/ingest/drafts.py` | `PlacementIndex` docstring: the index is built before masking |
| `src/retrellysrag/ingest/parsers/code.py` | `MAX_NESTING` imported from `codechunk` (still in its `__all__`); docstring |
| `tests/ingest/test_tables.py` | 11 new test items (5 functions) |
| `tests/ingest/test_codechunk.py` | 9 new test items (7 functions) |

`parse_pool.py` was not changed.

## Requirements now covered by passing tests

ING-090, SEC-071, ING-140, ING-144, MST-066 (cells, caption and summary masked in context);
SEC-063 (extra rules in the exact row form); ING-103 (the unit table nests, bounded parent cost;
the inline runner's rebuild); ING-113, DAT-103 (byte ranges after masking).

## Red runs (before the change)

All new tests copied into a scratch worktree detached at `HEAD` (the files of this batch unchanged
there), run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 0 -p no:cacheprovider tests/ingest/test_tables.py tests/ingest/test_codechunk.py`:
`16 failed, 120 passed, 1 deselected`.

| Test | Red output |
|---|---|
| `[narrow_key_value]` | `assert 'Qz7vK2mX9pL4wR8tY3nB6cF1' not in 'Table: 3 ro...user \| ann \|'`, the summary line `\| api_key \| Qz7vK2mX9pL4wR8tY3nB6cF1 \|` |
| `[wide_assigned]` | `assert 'hunter2hunter2' not in ...`, the line `password: hunter2hunter2; c0: v; ...` |
| `[wide_header_keyword]`, `[wide_name_is_the_secret]` | the token in `api_key: Qz7v...` and in `Columns: Qz7v..., c0, ...` |
| `[break_in_cell]`, `[pipe_in_cell]` | `'hunter2hunter2'` in `\| a \| password: hunter2hunter2 \|`; the token in `x\|y Qz7v...` |
| `[caption_break]` | `AssertionError: api_key: Qz7vK2mX9pL4wR8tY3nB6cF1` (the summary's caption line) |
| `test_cell_secrets_masked_in_a_sparse_csv_grid__...` | `assert 'Qz7vK2mX9pL4wR8tY3nB6cF1' not in 'Table: 44 r...00: ; 3001: '` |
| `test_cell_secrets_masked_in_the_exact_row_form__...` | `At index 3 diff: 'qwertyuiop' != '**********'` |
| `test_a_mask_that_changes_the_length_is_refused__ING_144` | `Failed: DID NOT RAISE ValueError` |
| `test_unit_table_that_does_not_nest_is_refused__ING_103[crossing]`, `[out_of_order]`, `[too_deep]`, `[whole_file_repeated]` | `Failed: DID NOT RAISE ValueError` each |
| `test_a_table_of_repeated_whole_file_units_fails_before_any_text_is_built__ING_103` | `Failed: DID NOT RAISE ValueError` |
| `test_byte_ranges_exact_after_masking__ING_113` | `AssertionError: PASSWORD: *********` / `assert 'ASSWORD: äöüßé' == 'PASSWORD: äöüßéàç12'` (the own index's range two bytes off; the version-index half passed, as the contract is how the index is built) |

Passed at `HEAD`, as they test guards that existed: `test_a_cell_secret_on_a_long_row_is_masked_alone__...`
(the old code masked each cell alone), `test_unit_and_byte_starts_before_the_file_block_are_refused__ING_103`,
`test_inline_runner_rebuilds_the_unit_blocks_as_the_pool_does__ING_103`,
`test_units_that_nest_within_the_bound_are_accepted__ING_103`. Each fails on its planted fault below.

A randomized probe (scratch only: 3,000 grids a seed, narrow and wide, Office text and CSV records,
cells drawn from keywords, tokens, `password: value`, pipes and line breaks) counted findings of
the real rules in the text that are in clear in a stored cell, the caption or the summary: 9,212
at `HEAD` (seed 1), 0 with this batch (seeds 1, 2, 3). A sweep of 632 standard-library Python files
(96,968 units) through the parser and `expand_units` refused none.

## Guards and branches added, with the test that fails when each is removed

| Guard or branch | Named failure | Test | Mutant |
|---|---|---|---|
| Cell masked alone | a secret only the cell's own line shows (long row) | `test_a_cell_secret_on_a_long_row_is_masked_alone__ING_144__SEC_071` | R1-alone |
| Caption as its summary line | U18-R1, caption | `[caption_break]` | R1-caption-line |
| Exact pipe form within the budget | U18-R1, a rule that reads empty cells | `test_cell_secrets_masked_in_the_exact_row_form__ING_144__SEC_063` | R1-always-compact |
| Compact pipe form beyond the budget | U18-R1 in a sparse grid | `test_cell_secrets_masked_in_a_sparse_csv_grid__ING_144__SEC_071` | R1-no-compact |
| Exact `name: value` form | U18-R1 wide probe | `[wide_assigned]`, `[wide_header_keyword]`, `[wide_name_is_the_secret]` | R1-no-wide |
| `name: value` form skipped beyond the budget | U17-F3 cost | `test_ragged_csv_grid_is_bounded__ING_103__ING_144` (serial), the sparse CSV test | R1-wide-always |
| Summary masked again | U18-R1 summary | the sparse CSV test | R1-summary-unmasked |
| Line-form origins | starred characters in the wrong place | `[break_in_cell]`, `[pipe_in_cell]` | R1-origin-identity |
| Name segments mapped to header cells | a secret in a header seen from a body row | `[wide_name_is_the_secret]` | R1-name-unmapped |
| Mask length check | a mask that breaks the map | `test_a_mask_that_changes_the_length_is_refused__ING_144` | R1-length-unchecked |
| `_check_forest` called | U18-R2 | the four `test_unit_table_that_does_not_nest_is_refused__ING_103` cases, the whole-file test | R2-no-forest |
| Overlap without nesting refused | U18-R2 crossing | `[crossing]`, `[out_of_order]` | R2-no-crossing |
| Depth at most `MAX_NESTING` + 1 | U18-R2 nesting | `[too_deep]`, `[whole_file_repeated]`, the whole-file test | R2-no-depth |
| Depth bound not below the parser's | honest tables refused | `test_units_that_nest_within_the_bound_are_accepted__ING_103`, `test_deep_nesting_parses_without_failure__ING_243` | R2-depth-off-by-one |
| No text copied before the checks | U18-R2 memory | `test_a_table_of_repeated_whole_file_units_fails_before_any_text_is_built__ING_103` | R2-text-before-check |
| Own index maps no inner byte | U18-R3 | `test_byte_ranges_exact_after_masking__ING_113` | R3-own-index-encoding |
| Unit start at or after the file block's (existing) | U18-R4 (a) | `test_unit_and_byte_starts_before_the_file_block_are_refused__ING_103` | R4a |
| Byte start at or after the file block's (existing) | U18-R4 (p) | same | R4p |
| `InlineParseRunner` rebuilds the units (existing) | U18-R4 (s) | `test_inline_runner_rebuilds_the_unit_blocks_as_the_pool_does__ING_103` | R4s |

Error classes at the boundary this batch touches: `_check_forest` raises only `ValueError`, inside
`_decode_answer` in the pool, so it means **fail** the document, `ING_PARSE_FAILED` cause
`malformed_answer`, never retried (the class of every other shape error of an answer); in
`InlineParseRunner` it is cause `exception`, as any error there. `chunk_table` raises
`ValueError` for a mask that changes a text's length: a caller's bug, a per-document failure
(plan choice 15).

## Planted faults

Each fault was a one-line change to `src/` in a scratch worktree detached at `HEAD` with this
batch's files copied in, `__pycache__` removed and byte code off before each fault, run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 6 -m "not serial" -p no:cacheprovider tests/ingest/test_tables.py tests/ingest/test_codechunk.py tests/ingest/parsers/test_code.py tests/ingest/test_drafts.py tests/ingest/test_parse_pool.py tests/ingest/test_decode.py`;
baseline `243 passed`. The worktree was removed afterwards.

| Fault | Change | Result |
|---|---|---|
| R1-alone | `starrer.segment(i, alone=True)` becomes `pass` | 1 failed: `test_a_cell_secret_on_a_long_row_is_masked_alone__ING_144__SEC_071` |
| R1-caption-line | the caption's line segment becomes `pass` | 1 failed: `[caption_break]` |
| R1-always-compact | `_exact_rows(grid, starrer, None)` becomes `_compact_rows(grid, starrer)` | 1 failed: `test_cell_secrets_masked_in_the_exact_row_form__ING_144__SEC_063` |
| R1-no-compact | `_compact_rows(grid, starrer)` becomes `pass` | 1 failed: `test_cell_secrets_masked_in_a_sparse_csv_grid__ING_144__SEC_071` |
| R1-no-wide | `_exact_rows(grid, starrer, names)` becomes `pass` | 3 failed: `[wide_assigned]`, `[wide_header_keyword]`, `[wide_name_is_the_secret]` |
| R1-wide-always | the wide budget test becomes `if True:` | 1 failed: the sparse CSV test; `--serial tests/ingest/test_tables.py`: 1 failed (`test_ragged_csv_grid_is_bounded__ING_103__ING_144`) |
| R1-summary-unmasked | `mask(summary_text(...))` becomes `(summary_text(...))` | 1 failed: the sparse CSV test |
| R1-origin-identity | `j = k` | 2 failed: `[break_in_cell]`, `[pipe_in_cell]` |
| R1-name-unmapped | `starrer.segment(name)` becomes `starrer.literal(starrer.form(name)[0])` | 1 failed: `[wide_name_is_the_secret]` |
| R1-length-unchecked | the length test becomes `if False:` | 1 failed: `test_a_mask_that_changes_the_length_is_refused__ING_144` |
| R2-no-forest | the `_check_forest` call becomes `pass` | 5 failed: the four nesting cases and the whole-file test |
| R2-no-crossing | `if start < stack[-1][1]:` becomes `if False:` | 2 failed: `[crossing]`, `[out_of_order]` |
| R2-no-depth | the depth test becomes `if False:` | 3 failed: `[too_deep]`, `[whole_file_repeated]`, the whole-file test |
| R2-depth-off-by-one | `> MAX_NESTING + 1` becomes `> MAX_NESTING` | 2 failed: `test_units_that_nest_within_the_bound_are_accepted__ING_103`, `test_deep_nesting_parses_without_failure__ING_243` |
| R2-text-before-check | each validated row also holds `text[start:end]` | 1 failed: the whole-file test (traced peak) |
| R3-own-index-encoding | `chunk_code`'s own index takes `native["encoding"]` again | 1 failed: `test_byte_ranges_exact_after_masking__ING_113` |
| R4a | `cs <= start` dropped | 1 failed: `test_unit_and_byte_starts_before_the_file_block_are_refused__ING_103` |
| R4p | `bs <= byte_start` dropped | 1 failed: the same test |
| R4s | `InlineParseRunner.parse` returns `from_json(...)` without `expand_units` | 1 failed: `test_inline_runner_rebuilds_the_unit_blocks_as_the_pool_does__ING_103` |

A first form of the name fault (`starrer.literal(name)` for every name) failed 25 tests with a
`TypeError`, which shows nothing about the mapping; it was replaced by R1-name-unmapped above.

## Commands and results (Python 3.13.18, macOS)

| Command | Result |
|---|---|
| `uv run ruff check` on the 6 files | `All checks passed!` |
| `uv run ruff format --check` on the 6 files | `6 files already formatted` |
| `uv run pytest -n 0 -m "" -q tests/ingest/test_tables.py tests/ingest/test_codechunk.py tests/ingest/parsers/test_code.py tests/ingest/test_drafts.py tests/ingest/test_decode.py tests/ingest/test_parse_pool.py` | `1 failed, 242 passed, 1 deselected`: the failure was `test_parse_pool.py::test_answer_size_bound__ING_103`, while another agent was editing `parse_child.py` and `test_parse_pool.py` (FB-U16d); rerun alone it passed (`1 passed`), and the suite run below passed |
| `uv run pytest --suite pipeline -q` | `1597 passed` |
| `uv run pytest --suite pipeline --serial -q` | `4 passed, 3841 deselected` |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | `167 passed` |

The full parallel tree and Python 3.12 were not run: other agents are working in the same tree
(the coordinator runs them per wave). The new tests take at most 0.16 s each.

## Deviations and assumptions

1. **The exact row forms are built within a budget** (U18-R1, U17-F3). Dispatch: "Mask each cell
   in its row's context (both the pipe form and the wide `name: value` form)". Building both
   exact forms for every row costs rows x columns (and rows x the header's length), which the
   U17-F3 bound forbids (`test_ragged_csv_grid_is_bounded__ING_103__ING_144`). A form is built
   exactly while it costs at most twice the table's text plus 64 Ki characters (`[CAL]`); a table
   whose text is that form (Office and HTML, `serialize_rows`) is always within it. Beyond it the
   table's text is not that form: the pipe form is then built from each row's own cells (the
   context of a CSV or Markdown record, which holds no empty positions and no names), and the
   `name: value` form, which no record's text holds, is left to the summary's mask. So a CSV
   value the rules find only beside its column name stays in its cell as the record's text has
   it, and is starred in the summary (asserted).
2. **The contexts are what the rules see, for the bundled rules and extra rules that read a
   row's text.** CSV and Markdown records are approximated by the pipe form of the row's cells
   (separator ` | ` where the record has `,` or its own spacing). For the bundled rules this finds
   at least what the record does: keywords are on the same line, values stop at the separators,
   and the pipe form never puts a value directly after a data-URI head. A user's extra rule
   written for the CSV separator itself (`KEY,(value)`) is not seen in a cell's context.
3. **Chunk texts are the masked version text** (DAT-010): `chunk_table` cannot mask further. The
   text mask is line-local, so in `[wide_name_is_the_secret]` the token used as a column name is
   starred in the stored header cell and the summary, but the header row's own text line (no
   keyword on it) keeps it in clear in the version text and so in the first chunk. That is the
   version text's mask (Task 27), not this batch's; noted for the coordinator.
4. **The mask must keep the length** (SEC-070, "one per code point, keeping every `\n`"). A mask
   that changes a batch's length raises `ValueError`; the stub of the U18-F5 test keeps lengths.
5. **`MAX_NESTING` moved** from `parsers/code.py` to `codechunk.py`, so the parent's check and the
   parser's bound are one constant; `parsers.code.MAX_NESTING` still resolves (imported and in
   its `__all__`). Units nest at most `MAX_NESTING` + 1 levels: definitions at depths 0 to 31
   take children, the deepest holding statements (33 levels); a prelude is two.
6. **`chunk_code` with no index maps no byte inside the block** (U18-R3). It has only the masked
   text, so it cannot count bytes over the unmasked one; the dispatch's "make `chunk_code`'s own
   index follow it" is met by counting none. Only a file with no units uses that index (a file
   with units needs the version's), and the version's index, built per the contract, still maps
   inner bytes. No test relied on inner ranges from the own index.
7. **The version-index half of the R3 test passes on the old code**: the contract is how the
   caller builds the index; no code in `src/` builds the version index yet (Task 27). The test
   pins the documented use; the own-index half is the behaviour red.
8. **The unit-count check runs before the per-unit loop** (it ran after); both raise
   `ValueError`, and its test (`[unit_count]`) still passes.

## Proposed CH rows

None: no plan, spec or kickoff was edited.

## Not completed

Nothing in the brief. Open for the coordinator: deviation 3 (a token used as a column name stays
in clear on the header row's own line of the version text) is the version text's mask, Task 27.
