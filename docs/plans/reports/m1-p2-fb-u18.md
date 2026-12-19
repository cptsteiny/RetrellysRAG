# M1 P2 fix batch FB-U18: review U18 (code parser, code chunking, tables) and U17-F3's tables part

| | |
|---|---|
| Batch | FB-U18 (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Tasks 22 and 23) |
| Review | `docs/plans/reviews/m1-p2-u18.md`, audit rows "Fix now, FB-U18"; `docs/plans/reviews/m1-p2-u17.md` U17-F3 (`tables.py` part, added by the coordinator) |
| Result | Every item below has a test that passes and fails on its planted fault. Nothing committed |

## Items handed over and how each was met

| Item | What was done | Test that shows it |
|---|---|---|
| U18-F1 answer size | The parser sends no unit blocks: the file block's `native.unit_table` (`codechunk.unit_table`) holds the units as columns of small integers (start delta, length, a kind letter, a symbol index, signature offset and length per definition, byte shift and extra, or null when no unit has bytes). The parent rebuilds the unit blocks from it and the result's text (`codechunk.expand_units`), called in `parse_pool._decode` and `InlineParseRunner.parse`, and takes the table out of `native`. A table of the wrong shape raises `ValueError` inside the decode, so the pool answers `malformed_answer` | `test_large_code_file_parses_within_the_answer_bound__ING_103` (slow; 20 MiB SQL, 239,381 statements, real pool; answer 46.7 MB, 2.23 times the input), `test_code_answer_within_three_times_the_input__ING_103` (slow; 12 files, 2.08 to 2.41 times), `test_unit_blocks_cross_as_a_table_and_are_rebuilt__ING_103`, `test_unit_table_of_the_wrong_shape_is_refused__ING_103` (11 cases), `test_a_broken_unit_table_is_a_malformed_answer__ING_103`, and the existing pool comparison `test_grammars_load_in_the_real_pool_child__ING_246` |
| U18-F2 wrong byte ranges | `PlacementIndex._byte_of`: the step per folded break is `len("\r".encode(encoding))`, all or none; a block with mixed breaks maps nothing inside. `PlacementIndex(encoding=None)` maps only block edges. `source_encoding` returns None when the file block's `encoding` is None (or there is no code file); `chunk_code`'s own index (no `index` given) uses None likewise | `test_byte_ranges_exact_or_null_never_wrong__ING_113[stray_byte_crlf]`, `[utf16_mixed_endings]` (both review probes; the second for every table length 36 to 45) and `[no_grammar_no_index]` |
| U18-F3 UTF-16 CRLF | Covered by the F2 step width | `test_code_chunk_fields_and_ranges__ING_242__DAT_103[utf16_bom_crlf]` (every chunk, a statement split inside, has an exact range) |
| U18-F4 xlsx `cell_range` | `tables.sheet_origin(block)` reads the table block's `native.cell_range` (`C5:E11`); `cell_range(..., origin=)` offsets from it, so an Excel row group names the sheet's own cells. Other formats keep the table-relative A1 form. No spec edited | `test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142[True]` (named table at C5:E11 gives C5:E6, C7:E8, C9:E10, C11:E11) and `[False]` (no named table, used range from C5), `test_sheet_origin_only_for_a_sheet_address__ING_142`, `test_cell_range_letters__ING_142` (origin cases) |
| U18-F5 mask | `chunk_table` takes a required keyword `mask: Callable[[str], str]`, applied to every cell text and the caption (`_masked`) before the summary and the plan are built. Every caller updated (only `tests/ingest/test_tables.py` calls it) | `test_secrets_in_cells_and_caption_are_masked_in_summary_and_grid__ING_144` (secret absent from chunk text, index headers, summary, caption and every stored cell; a call without `mask` raises `TypeError`) |
| U18-F6 root tiling | `root_units`: text outside every root unit that is not whitespace becomes a statement unit of its own (the Java leading `;`, Ruby `__END__` and its data), before the prelude is formed. The coverage test also found a C and C++ `#include` unit ending in its line break, so chunk texts ended in whitespace (DAT-010): member spans are now trimmed (`_Builder.trimmed`) | `test_syntax_units_leave_no_text_uncovered__ING_240` (32 cases: the 15 grammar fixtures of `test_code.py`, the 15 chunking fixtures, the two U18-F6 files; targets 1/2, 3/5, 100/200; every non-whitespace character in a root unit and in exactly one chunk) |
| U18-F7 Task 23 survivors | One test per fault A to D | `test_every_line_break_in_a_cell_is_one_space__ING_141` (A), `test_markdown_aligned_delimiter_row_belongs_to_no_row__ING_142` (B), `test_a_span_past_the_grid_edge_is_clipped__ING_141` (C), `test_summary_body_rows_follow_every_header_row__ING_144` (D) |
| U18-F8 Task 22 survivors | One test per fault K11, K12, K16 | `test_zero_width_nodes_give_no_unit__ING_243` (K11; three inputs), `test_cr_only_file_of_short_lines_is_not_generated__ING_245` (K12), `test_code_block_without_a_tree_is_trimmed__ING_243` (K16) |
| U18 reading 5 | `ingest.decode.decode_with_codec(data) -> (text, replaced, codec)`; `decode` wraps it. The code parser takes the codec from it, checks the round trip on that one candidate, and no longer calls `decode._guess_encoding` | `test_code_parser_detects_the_encoding_once__ING_104` (one detector call for a Latin-1 file, none for UTF-8) |
| U17-F3 (tables part) | `_matrix(grid, first, stop)` builds only the rows asked for; `summary_text` builds the last header row (for the names) and the first `summary_rows` body rows only; `serialize_rows` is unchanged in output. Cost: the stored cells plus the positions of the rows built | `test_ragged_csv_grid_is_bounded__ING_103__ING_144` (`serial`: the review's 12 KB shape, 4,002 x 4,001, built in the test; summary under 1 s, traced peaks of the summary and of `chunk_table` under 50 MB) |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/code.py` | Wire table instead of unit blocks; root tiling; trimmed member spans; codec from `decode_with_codec`; `_bom_length` returns the length only; docstring |
| `src/retrellysrag/ingest/codechunk.py` | `UnitRow`, `unit_table`, `expand_units`, `NATIVE_UNIT_TABLE`; `source_encoding` returns `str | None`; `chunk_code`'s own index uses None for an unknown encoding; docstring |
| `src/retrellysrag/ingest/drafts.py` | `PlacementIndex(encoding: str | None)`; `_byte_of` step is the encoded width of `\r`, all or none |
| `src/retrellysrag/ingest/decode.py` | `decode_with_codec` |
| `src/retrellysrag/ingest/parse_pool.py` | `expand_units` after `from_json` in `_decode` and `InlineParseRunner.parse`; docstring line |
| `src/retrellysrag/ingest/tables.py` | `mask`; `sheet_origin` and `cell_range(origin=)`; row-limited `_matrix`, `_names`, `_serialized`; docstrings |
| `tests/ingest/parsers/test_code.py` | `_parse` rebuilds units (`expand_units`); five new test functions |
| `tests/ingest/test_codechunk.py` | `_parse` rebuilds units; `utf16_bom_crlf` case; six new test functions |
| `tests/ingest/test_tables.py` | `mask=` on every call; `plan.grid is grid` became `==` (the plan's grid is the masked copy); eight new test functions |

## Requirements now covered by passing tests

ING-103 (answer bound for code; ragged grid cost), ING-104 (one detection), ING-113 and DAT-103
(byte ranges exact or None), ING-240 and DAT-010 (tiling, no whitespace at chunk edges), ING-242
(UTF-16 CRLF ranges), ING-141, ING-142 (sheet range; aligned delimiter), ING-144 (masked summary,
two header rows), ING-243, ING-245.

## Red runs (before the fix)

| Test | Red output on the code before the change |
|---|---|
| `test_code_answer_within_three_times_the_input__ING_103` | `AssertionError: ('vecfile.py', 571773)` / `assert 571773 <= (3 * 68737)` (8.3 times) |
| `test_large_code_file_parses_within_the_answer_bound__ING_103` | `retrellysrag.model.errors.RagError: ING_PARSE_FAILED` raised from `raise _failed(format_id, "answer_too_large" ...)` |
| `test_code_parser_detects_the_encoding_once__ING_104` | `assert 2 == 1` (two detector calls) |
| `test_byte_ranges_exact_or_null_never_wrong__ING_113[stray_byte_crlf]` | `AssertionError: ('résumé: a �', 'résumé: a � s')` (range two bytes off) |
| `test_byte_ranges_exact_or_null_never_wrong__ING_113[utf16_mixed_endings]` | `AssertionError: ('0, 0, 0,', 'Ⰰ 　Ⰰ 　Ⰰഀ')` (odd offset in UTF-16) |
| `test_code_chunk_fields_and_ranges__ING_242__DAT_103[utf16_bom_crlf]` | `assert (None is not None)` for the chunk `def résumé(x):` |
| `test_syntax_units_leave_no_text_uncovered__ING_240` | 4 failed, 28 passed: `[java_leading_semicolon]` `AssertionError: ('java_leading_semicolon', 0, ';\nclass A ')`, `[ruby_end_data]` at offset 14 (`__END__`), `[fixture_c]` and `[fixture_cpp]` (chunk `'#include <x.h>\n'` ends in whitespace) |
| `test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142` | after `mask` was added (behaviour red, not signature): `assert ['A1:C2', 'A3...:C6', 'A7:C7'] == ['C5:E6', 'C7...0', 'C11:E11']`, both parameters |
| `test_ragged_csv_grid_is_bounded__ING_103__ING_144` | `AssertionError: 1.495338416993036` / `assert 1.495338416993036 < 1.0`; a traced run of the old `summary_text` took 5.65 s with a 363.4 MB peak |
| `test_secrets_in_..._masked_in_summary_and_grid__ING_144` | Red on the old code was a `TypeError` (the new keyword) only; its behaviour red is planted fault "F5" below |
| F7 and F8 tests, `test_code_block_without_a_tree_is_trimmed__ING_243` | Written for guards that already existed: they pass on the old code, and each fails on the review's fault (table below) |

## Guards and branches added, with the test that fails when each is removed

| Guard or branch | Named failure | Test | Mutant it fails on |
|---|---|---|---|
| Unit table on the wire, no unit text | U18-F1 answer size | `test_code_answer_within_three_times_the_input__ING_103` | F1-a |
| `expand_units` in the pool's decode | units lost in the parent | `test_large_code_file_parses_within_the_answer_bound__ING_103`, `test_a_broken_unit_table_is_a_malformed_answer__ING_103` | F1-b |
| Byte shift accumulation in `_unit_blocks` | wrong unit bytes | `test_byte_ranges_exact_or_null_never_wrong__ING_113[utf16_mixed_endings]` and 8 more | F1-c |
| Step = width of `\r` | U18-F2 (b), U18-F3 | `[utf16_mixed_endings]`, `[utf16_bom_crlf]` | F2-a |
| `source_encoding` None for unknown | U18-F2 (a) | `[stray_byte_crlf]` | F2-b |
| `chunk_code`'s own index None for unknown | U18-F2 (a) with no index | `[no_grammar_no_index]` | F2-c |
| `sheet_origin` offset | U18-F4 | `test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142` | F4 |
| `_masked` before summary and plan | U18-F5 | `test_secrets_in_cells_and_caption_are_masked_in_summary_and_grid__ING_144` | F5 |
| Gap statements at the root | U18-F6 | `test_syntax_units_leave_no_text_uncovered__ING_240[ruby_end_data]` (and the Java case) | F6-a |
| Trimmed member spans | DAT-010 (C `#include`) | `test_syntax_units_leave_no_text_uncovered__ING_240[fixture_c]`, `[fixture_cpp]` | F6-c |
| Row-limited matrix | U17-F3 | `test_ragged_csv_grid_is_bounded__ING_103__ING_144` | U17F3-a, U17F3-b |
| `_unit_blocks` shape checks (fields, kind letters, integers not booleans, column lengths, text and file range, unit inside the file block, symbol index, signature inside its unit, byte range inside the file's, bytes only with a file range, unit count) | a malformed child answer | `test_unit_table_of_the_wrong_shape_is_refused__ING_103[...]`, `test_a_broken_unit_table_is_a_malformed_answer__ING_103` | Shape-a to Shape-k |

Error classes at the boundary this batch touches: `expand_units` raises only `ValueError`; in the
pool it is inside `_decode_answer`, so it means **fail** the document with `ING_PARSE_FAILED`,
cause `malformed_answer` (not retried), the class every other shape error of an answer has. In
`InlineParseRunner` it becomes `ING_PARSE_FAILED`, cause `exception`, as any error there does.

## Planted faults

Each fault was a one-line change (or a one-line deletion) to `src/` in a scratch worktree detached
at `HEAD` with this batch's files copied in, run with
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -m "" -p no:cacheprovider tests/ingest/test_codechunk.py tests/ingest/parsers/test_code.py tests/ingest/test_tables.py tests/ingest/test_decode.py tests/ingest/test_drafts.py`
(plus `--serial` for the U17-F3 faults); baseline 180 passed (181 after the K16 test). A first
pass wrote byte code, and a same-length fault left a stale `.pyc` that leaked into later runs; the
whole list was rerun with byte code off and `__pycache__` removed before each fault. The worktrees
were removed afterwards.

| Fault | Change | Result |
|---|---|---|
| F1-a | the parser also puts every unit's text in `native` | failed: `test_code_answer_within_three_times_the_input__ING_103`, `test_grammars_load_in_the_real_pool_child__ING_246` |
| F1-b | `_decode` returns `from_json(...)` without `expand_units` | failed: `test_large_code_file_parses_within_the_answer_bound__ING_103`, `test_a_broken_unit_table_is_a_malformed_answer__ING_103`, `test_grammars_load_in_the_real_pool_child__ING_246` |
| F1-c | `byte_start = start` (shift dropped) | 9 failed, among them `test_byte_ranges_exact_or_null_never_wrong__ING_113[utf16_mixed_endings]`, `test_code_byte_offsets_survive_bom_and_crlf__ING_113[utf8_bom_crlf]` |
| F2-a | `self._cr_width = 1` | failed: `[utf16_mixed_endings]`, `test_code_chunk_fields_and_ranges__ING_242__DAT_103[utf16_bom_crlf]` |
| F2-b | `source_encoding` falls back to `"utf-8"` | failed: `[stray_byte_crlf]` |
| F2-c | `chunk_code`'s own index falls back to `"utf-8"` | failed: `[no_grammar_no_index]` |
| F4 | `origin = (1, 1)` | failed: both `test_xlsx_row_group_cell_range_is_the_sheet_range__ING_142` cases |
| F5 | `grid = _masked(grid, mask)` deleted | failed: `test_secrets_in_cells_and_caption_are_masked_in_summary_and_grid__ING_144` |
| F5 clause | `_masked(replace(grid, header_rows=0), mask)` (the plan's grid no longer equals the parsed one) | failed: `test_cell_grid_kept_as_structure__ING_140`, `test_grid_taken_from_the_first_block_that_has_one__ING_140` (the `is` to `==` change keeps its clause) |
| F6-a | gap statement never added | failed: `test_syntax_units_leave_no_text_uncovered__ING_240[ruby_end_data]` |
| F6-c | member end not trimmed | failed: `[fixture_c]`, `[fixture_cpp]`, `[ruby_end_data]`, `test_grammars_load_in_the_real_pool_child__ING_246` |
| F7-A | `\x1c-\x1e\x85` removed from `_LINE_BREAKS` | failed: `test_every_line_break_in_a_cell_is_one_space__ING_141` |
| F7-B | colons removed from `_DELIMITER` | failed: `test_markdown_aligned_delimiter_row_belongs_to_no_row__ING_142` |
| F7-C | row range not clipped to the rows built | 21 failed (`IndexError`), among them `test_a_span_past_the_grid_edge_is_clipped__ING_141` |
| F7-D | summary body from row `min(1, header_rows)` | failed: `test_summary_body_rows_follow_every_header_row__ING_144` |
| F8-K11 | zero-width children kept as members | failed: `test_zero_width_nodes_give_no_unit__ING_243[kotlin-...]` |
| F8-K12 | generated check on `raw.split("\n")` | failed: `test_cr_only_file_of_short_lines_is_not_generated__ING_245` |
| F8-K16 | tree-less block not trimmed | first run: survived (no test); after `test_code_block_without_a_tree_is_trimmed__ING_243` was added: failed |
| R5 | the parser calls `_guess_encoding` again before `decoded_as` | 9 failed, among them `test_code_parser_detects_the_encoding_once__ING_104` |
| U17F3-a | summary body taken from the full matrix | failed: `test_ragged_csv_grid_is_bounded__ING_103__ING_144` |
| U17F3-b | column names from the full matrix | failed: `test_ragged_csv_grid_is_bounded__ING_103__ING_144` |
| Shape-a | unknown kind letter accepted | first run: survived (the test's corruption also broke the signature column); the case now replaces only `s`; failed: `[unknown_kind]` |
| Shape-b | unit outside the file block accepted | first run: survived (the byte check caught it); the case now has no byte range; failed: `test_a_broken_unit_table_is_a_malformed_answer__ING_103` and `[outside_file]` |
| Shape-c | unit count unchecked | failed: `[unit_count]` |
| Shape-d | symbol index unchecked | failed: `[symbol_index]` |
| Shape-e | signature range unchecked | failed: `[signature_outside]` |
| Shape-f | byte range unchecked | failed: `[bytes_outside]` |
| Shape-g | bytes accepted with no file range | failed: `[bytes_without_file_range]` |
| Shape-h | a boolean accepted as an integer | failed: `[boolean_start]` |
| Shape-i | no text accepted | failed: `[no_text]` |
| Shape-j | field set unchecked | failed: `[missing_field]` |
| Shape-k | column length unchecked | failed: `[short_column]` |

One change was dropped because its fault survived: making a leading unnamed root token a member
of its own (first F6 attempt). The gap statements already cover that `;`, so the branch was
redundant and was removed.

## Commands and results (Python 3.13.18, macOS)

| Command | Result |
|---|---|
| `uv run ruff check` on the 9 files | `All checks passed!` |
| `uv run ruff format --check` on the 9 files | `9 files already formatted` |
| `uv run pytest -n 0 -m "" -q tests/ingest/parsers/test_code.py tests/ingest/test_codechunk.py tests/ingest/test_tables.py tests/ingest/test_drafts.py tests/ingest/test_decode.py` | `181 passed, 1 deselected` (the deselected one is the `serial` ragged test) |
| `uv run pytest -n 0 -q --serial tests/ingest/test_tables.py -k ragged` | `1 passed` |
| `uv run pytest --suite pipeline --serial -q` | `4 passed, 3745 deselected` |
| `uv run pytest --suite pipeline -q` | `21 failed, 1485 passed`. Every failure is in a file this batch did not touch and another agent is editing (FB-U17's new tests in `test_csv.py`, `test_html.py`, `test_epub.py`, `test_markdown.py`, `test_rtf.py`, `test_structured.py`, `test_text_formats.py`; for example `test_csv.py::test_ragged_csv_grid_is_bounded__ING_103__ING_144` fails on csv.py's warnings, `('csv_ragged_rows=1',) == (... 'csv_grid_too_sparse' ...)`). No failure is in a test or code path of this batch |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | `167 passed` |

The full parallel tree and Python 3.12 were not run: other agents are working in the same tree
(the coordinator runs them per wave).

## Deviations and assumptions

1. **Wire form, where the rebuild runs.** The review offers "unit blocks carry offsets only" or
   "the file block's `native` holds the unit list as ranges"; the batch does the second, in a
   columnar form, because per-unit block JSON (24 fields) alone was about 400 bytes a unit. The
   rebuild runs in `parse_pool` (both runners), which every parent path goes through
   (ING-103: parsers run only in the child). `parse_child.py` was not touched. A direct caller of
   `CodeParser.parse` (only tests) gets the wire form and calls `expand_units`.
2. **Remaining size limit (open).** The file block still carries the whole text beside
   `ParseResult.text`, so the answer is about 2.2 times the file: a code file over about 28 MiB
   still fails `answer_too_large`, while ING-020 ingests files up to 100 MiB. Other parsers whose
   blocks repeat the text have the same ceiling. Not fixed here (beyond the exit test); it needs
   the coordinator's decision on plan choice 4's bound or a general wire form for block texts.
3. **F4 detection.** `chunk_table` has no format id; an Excel table is recognised by a
   `native.cell_range` that parses as a sheet address on the table's first block, which only the
   Excel parser writes on a table block (`parsers/office.py`, its `native` of `sheet` and
   `cell_range`). Audit text: "for `xlsx` a chunk's `cell_range` is the sheet's own range of the
   rows it covers, from the table's origin in `native.cell_range`". Spec 01 section 7.4 not edited.
4. **F6 also trims unit edges.** The coverage test found C and C++ `#include` units holding their
   line break, so a chunk ended in whitespace (DAT-010: "an exact span ... with no whitespace at
   its edges", `codechunk` step 4). Fixed in the same batch since the exit test asserts DAT-010.
5. **K11 inputs.** No bundled grammar was found to put a zero-width *missing named* node directly
   among a container's children (searched over every truncation, one-character deletion and 1,500
   random token insertions of both fixture sets). The test uses the forms found: an empty bash
   `command` at the root and in a body, and a Kotlin missing `identifier` at the root.
6. **Ratio sample.** The review used the six largest `.py` files of its virtual environment; the
   test uses the six largest of this package and of the standard library (outside tests and
   installed packages), present on every CI system. It is marked `slow` for the standard
   library walk on Windows (0.16 s locally).
7. **`source_encoding`** now returns `str | None` and None when there is no code file; only code
   blocks carry byte ranges, so nothing else changes.
8. **`decode_with_codec`** reports `utf-8` for the UTF-8-with-replacement paths (step 3, and step 4
   when the detector gives up); the code parser's round trip then fails, as before.
9. **U17-F3 test** builds the grid as the CSV parser does at `HEAD` and is marked `serial` (a
   wall-clock bound under 1 s). FB-U17 has a test of the same name in `tests/ingest/parsers/test_csv.py`
   for the parser part; the two are separate functions in separate modules.

## Proposed CH rows

None: no plan, spec or kickoff was edited. The spec 01 section 7.4 line for U18-F4 (Excel
`cell_range` in sheet cells from `native.cell_range`; other formats table-relative, row 1 the
table's first row) is the coordinator's second spec pass, as the audit says.

## Not completed

- Deviation 2 (code files between about 28 MiB and 100 MiB) is open for the coordinator.
- Out of scope per the dispatch: `SkipReason.GENERATED`, the ING-246 notice code, Markdown and
  CSV tables-off.
