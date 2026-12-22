# M1 P2 fix batch FB-U18f: bisections counted, block quotes placed, the allow marker kept out of keywords (U18-Z1 to U18-Z5)

| | |
|---|---|
| Batch | FB-U18f (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 23; secret masking of Task 27) |
| Review | `docs/plans/reviews/m1-p2-u18.md`, "Re-review of FB-U18e" (U18-Z1 to U18-Z5) and "Audit of the re-review of FB-U18e" |
| Files | `src/retrellysrag/ingest/tables.py`, `tests/ingest/test_table_masking.py`. `tests/ingest/test_tables.py` needed no change. No other file touched |
| Result | All five findings fixed as the audit decided, tests first. The red run at `HEAD` (`7421a98`; `tables.py` as of `407dbe3`) gave 7 failed. Every fault the review names is now killed, as are the new ones. 23 planted faults were run on the final code: 21 killed, and 2 judged equivalent. Two more survivors were removed with the code they guarded. The owner's random test passes, and a scratch run over 10,000 more tables, block-quoted ones included, found no leak. Nothing committed |

## What changed

| Finding | Change |
|---|---|
| U18-Z1 | Two cost tests count the lines Python runs in `_secrets` and `_split` (and the functions defined in `_secrets`) under `sys.settrace`, restored in `finally`. Lines are counted, not timed, so hosted runners cannot flake them. One test runs the W1 shape (400 tables), the other the review's alternating-rules merged cell (400 words, two rows, scaled down). Each bound is a constant times the input, about twice what was measured. Both `_split` restarting at the first run and `touched` scanning every run fail the first test; `EXTRA-from-zero` fails the second. No code change. |
| U18-Z2 | Review option A. `_markdown_lines` (new, used by both `_layout` and `_spans`) reads a Markdown table's lines past their block-quote markers (`_QUOTE`: up to three spaces and `>`, repeated for nested quotes) when the lines as they stand are not a Markdown table. So a block-quoted table has a layout: its cells have places, the own-column rule applies, `_masked` stars only what the text hid, and its `cell_range` counts no delimiter row. The whole-line reading stays for a table whose text has no layout, or a row whose text is not the row. |
| U18-Z3 | Review option A. `_keyed_columns` removes `ALLOW_MARKER`'s text from a header cell before `_header_keyword` reads it, so `retrellys:allow-secret` (which holds the word `secret`) never keys a column. |
| U18-Z4 | Three tests, one per guard: a body cell spanning from an unkeyed column into a keyed one; a grid far larger than its text under `api_key`, for which no row index is built; and a one-record CSV whose field spans lines. No code change. |
| U18-Z5 | Review option A. Only a header row whose line holds the marker is left out of the header context; the other header rows are still read with each body row. The keyword lines now also read header rows (each unmarked row, as for body rows), so a lower header row's token under a keyed column is masked even when the keyword's own row holds the marker. That is the review's probe; see deviation 1. |

## Items handed over and how each was met

| Item (audit) | How met | Test |
|---|---|---|
| Z1: tests failing on each of the three bisection faults, counting the linear bound, `EXTRA-from-zero` included; under 1 s or `slow` | Line counts under `sys.settrace` | `test_the_hidden_runs_are_found_by_bisection_over_many_tables__ING_103` (124 lines a table measured, bound 250; `SPLIT-from-zero` 2,518, `TOUCHED-scan` 726); `test_a_cell_s_clear_places_find_their_groups_by_bisection__ING_103` (104 lines a word measured, bound 200; `EXTRA-from-zero` 1,288). Each is under 0.43 s on one process |
| Correct the FB-U18e report's "speed-only" reading | Below | |
| Z2: strip block-quote markers so a block-quoted table gets its layout and own-column context | `_markdown_lines`, `_QUOTE` | `test_a_block_quoted_table_keeps_findings_in_its_own_column__SEC_060__U18_D3[> , > > ,   >]`: the review's `Commit, Auth, Note` table. Tokens are masked, hashes stay in clear, the grid keeps every unmasked cell, and `cell_range` is `A1:C4` |
| Z3: remove the marker's text before header keyword matching | `_keyed_columns` | `test_the_allow_marker_never_keys_a_column__SEC_063__SEC_060[csv, markdown]` |
| Z4: a test for each of the three guards | Tests only | `test_a_body_cell_spanning_into_a_keyed_column_is_read__SEC_060__U18_D3`, `test_keyword_lines_never_walk_a_grid_far_larger_than_its_text__ING_103`, `test_a_single_record_spanning_lines_is_read_on_one_line__SEC_060__ING_090` |
| Z5: the marker silences only its own header row | Header context per row; keyword lines over header rows | `test_a_marked_header_row_silences_only_its_own_line__SEC_063__U18_D3[above, in_body]`; `test_a_lower_header_line_of_a_table_with_no_layout_is_read_after_the_keyword__SEC_060` |
| Rerun the owner's random invariant test | Passes; scratch run below | `test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[office, csv, markdown]` |

## Correction of the FB-U18e report

The FB-U18e report's survivor table called `EXTRA-from-zero` "Speed only: the loop's `lo < hi` skips the groups before". That was wrong. Without the bisection, each clear part of a cell walks every group of the cell, so the cost is quadratic: groups times clear parts, which the review measured at 9.1 s against 1.1 s. It is a guard of invariant point 4 and is now killed by `test_a_cell_s_clear_places_find_their_groups_by_bisection__ING_103`. Its "Speed only" rows for `TOUCHED-all` and `KW-header-rows-read` were wrong in the same way.

- `TOUCHED-all` ("every row aligned in the hidden pass") is linear, so it stays speed-only. But the review's `TOUCHED-scan` (`touched` over every run) is quadratic and is now killed.
- `KW-header-rows-read` was not equivalent, as the review showed (U18-Z5). This batch makes reading header rows the behaviour, and its opposite (`KW-body-rows-only`) is killed.

The FB-U18e report's guard table also lacked `_split`'s bisection; it is in the table below.

## Red run (before the code)

The new and changed tests were run against `HEAD`'s `tables.py` in the main tree: `7 failed, 160 passed`.

| Test | Red output at `HEAD` |
|---|---|
| `test_a_block_quoted_table_keeps_findings_in_its_own_column__SEC_060__U18_D3[> ]`, `[> > ]`, `[  >]` | `AssertionError: assert [] == ['3f786850e38...b3fd0a18c5bb']` (every hash masked) |
| `test_the_allow_marker_never_keys_a_column__SEC_063__SEC_060[csv]`, `[markdown]` | `AssertionError: assert [] == ['3f786850e38...b3fd0a18c5bb']` |
| `test_a_marked_header_row_silences_only_its_own_line__SEC_063__U18_D3[above]`, `[in_body]` | `assert 'Qz7vK2mX9pL4wR8tY3nB6cF1' not in 'Intro parag...\n| r3 | z |'` |

These passed at `HEAD`, because they test planted faults: the two Z1 cost tests and the three Z4 tests. Their red runs are the faults below. Each review fault was planted in this batch's code, where the guarded code is the same as at `HEAD`. `test_a_lower_header_line_of_a_table_with_no_layout_is_read_after_the_keyword__SEC_060` was added after the first fault pass, for `KW-nolayout-body-only`. It tests this batch's behaviour, since `HEAD` read only body lines of a table with no layout.

The Z1 bounds were set from measurements in the scratch worktree, using a scratch script that runs the two tests' shapes. Lines run in the grouping:

| `tables.py` | W1 shape (a table) | Merged-cell shape (a word) |
|---|---|---|
| `HEAD` and this batch | 124 | 104 |
| `SPLIT-from-zero` | 2,518 | 116 |
| `EXTRA-from-zero` | 124 | 1,288 |
| `TOUCHED-scan` | 726 | 106 |
| Bound in the test | 250 | 200 |

## Planted faults

Each fault is a one-line change to `src/retrellysrag/ingest/tables.py` (this batch's file) in the scratch worktree under the session's scratch directory (`git worktree add --detach`), with this batch's test files copied in. Before each run, `__pycache__` was removed and byte code turned off. After each run, `tables.py` was restored from `git show HEAD:...`. The runner asserts that the changed text occurs exactly once. Command:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 6 -m "not serial" -p no:cacheprovider --tb=no tests/ingest/test_tables.py tests/ingest/test_table_masking.py`.
The baseline is `168 passed`. The results below are from the final pass over the final code. The worktree was removed afterwards.

### This batch's guards and the review's faults

| Fault | Change | Result |
|---|---|---|
| SPLIT-from-zero (Z1) | `_split`: `k = 0` | 1 failed: `test_the_hidden_runs_are_found_by_bisection_over_many_tables__ING_103` |
| EXTRA-from-zero (Z1) | the group lookup: `g = 0` | 1 failed: `test_a_cell_s_clear_places_find_their_groups_by_bisection__ING_103` |
| TOUCHED-scan (Z1) | `touched` returns `any(...)` over every run | 1 failed: the many-tables cost test |
| QUOTE-not-stripped (Z2) | `quote = None` in `_markdown_lines` | 3 failed: block-quote test, every case |
| QUOTE-one-level (Z2) | `_QUOTE` without its `+` | 1 failed: block-quote `[> > ]` |
| QUOTE-no-indent (Z2) | `_QUOTE` without `[ ]{0,3}` | 2 failed: block-quote `[  >]`, `[> > ]` |
| MD-no-delimiter-check (Z2) | `_markdown_lines` accepts lines with no delimiter row | 10 failed |
| MARKER-keys (Z3) | `_header_keyword(cell.text)`, marker text kept | 2 failed: marker-never-keys test, CSV and Markdown |
| WORD-next-branch (Z4) | `_Keyed.word`'s lookup of the next range removed | 1 failed: spanning-cell test |
| PLACEABLE-layout (Z4) | `layout`, not `placeable`, passed to `_keyword_lines` | 1 failed: far-larger-grid test (it builds 160,000 row entries) |
| RECORDS-only-multi (Z4) | the one-line record reading only for multi-block tables | 1 failed: single-record test |
| HEADCTX-all-or-nothing (Z5) | the header context dropped when any header row holds the marker | 1 failed: marked-header test `[in_body]` |
| KW-body-rows-only (Z5) | the keyword lines read body rows only | 1 failed: marked-header test `[above]` |
| KW-nolayout-body-only (Z5) | a table with no layout reads body lines only | 1 failed: no-layout lower-header test (after `_unlaid`'s extra line was moved to the end; with it under the header the fault survived, because the shift left the token's line in the slice) |
| W7-nolayout-skip | a table with no layout reads no line | 3 failed: no-layout test, no-layout lower-header test, marker test `[no_place]` |

### FB-U18e guards in code this batch touched, rerun

| Fault | Result |
|---|---|
| W8-rows-masked | 1 failed: delimiter-row test |
| W4-noplace-skip | 1 failed: keyed-row-not-the-row test |
| MARK-placed | 1 failed: marker test `[placed]` |
| Fa-new | 2 failed: body-row keyword test |
| W4-colspan-ignored | 2 failed: merged-header test |
| W4-any-column | 13 failed (the three block-quote cases among them, which now have own-column context) |

### Survivors, removed or judged equivalent

| Fault | Result | Why |
|---|---|---|
| QUOTE-no-space | passed (first pass) | The space after `>` is trimmed with the row by the Markdown matcher and the delimiter pattern; the part was removed from `_QUOTE`, so the fault no longer applies |
| MD-delimiter-plain | passed | An extra branch that took the lines as they stood when they were already a Markdown table was only a shortcut (stripping a line with no markers changes nothing); it was removed, and its replacement is `MD-no-delimiter-check` |
| HEADSIZE-h | passed | Equivalent: the group size estimate counts `len(head) - 1` separators, not `h - 1`; the two differ only by the number of marked header rows, which shifts a group boundary by a few characters |
| `rows == spans` shortcut | not run | A shortcut in the first draft of `_markdown_lines`, removed before the fault pass for the same reason |

Count: 15 faults killed in the first table and 6 in the second, so 21 killed; `MD-delimiter-plain` and `HEADSIZE-h` survive and are judged equivalent. `QUOTE-no-space` and the shortcut were removed with their code.

## Measurements

Wall-clock times on the final code in the main tree (macOS, Python 3.13), with the FB-U18e probe scripts:

| Case | FB-U18e | FB-U18f |
|---|---|---|
| W1: 4,000 and 16,000 tables `\| api_key \| b \|` | 0.25 s, 1.00 s | 0.27 s, 1.15 s (the keyword lines now also read each header row) |
| W2: the review's 80 KB merged-cell HTML file (14.4 MB of text) | 4.08 s, RSS 75 to 78 MB | 4.21 s, RSS 72 to 76 MB |

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/tables.py` | New `_QUOTE` and `_markdown_lines`; `_spans` and `_layout` use it. `_keyed_columns` removes the marker's text before matching. `_keyword_lines` reads every unmarked row (header rows included) and every line of a table with no layout; its `header` parameter is gone. In `scan_with_table_context`, the header context leaves out only marked header rows and sizes groups by the rows kept. Docstrings updated: module bullet, `_keyword_lines`, `_keyed_columns`, `scan_with_table_context` (header context, header keyword, cost) |
| `tests/ingest/test_table_masking.py` | 60 test functions, 124 items (FB-U18e left 51 and 111) |

Changed existing tests, each with the clause it lost or gained:

- `test_a_block_quoted_keyed_table_masks_its_tokens__SEC_060__U18_D3` is now `test_a_keyed_table_with_no_layout_is_read_line_by_line__SEC_060__U18_D3`. A block-quoted table has a layout now, so the whole-line reading it tested (W7, killed by `W7-nolayout-skip`) needs a table with no layout: `_unlaid`, whose text has an extra line after the rows. The block-quoted form is covered by the Z2 test, with the own-column rule.
- `test_the_allow_marker_on_a_keyed_row_keeps_it_in_clear__SEC_063__SEC_060[no_place]` uses `_unlaid` for the same reason; its clause is unchanged.
- `test_a_literal_star_in_a_table_masks_nothing__ING_144__SEC_071[markdown_quote]`: docstring only. Its block-quoted table now has places; the assertions are unchanged and pass.
- `test_header_contexts_share_one_allowance_over_many_tables__SEC_065__ING_103`: the keyed cells in its bound are every cell of the keyed column, the header's own included, as the keyword lines now read header rows.

## Commands and results (macOS)

| Command | Result |
|---|---|
| `uv run ruff check` on the three files | `All checks passed!` |
| `uv run ruff format --check` on the three files | `3 files already formatted` |
| `uv run pytest -q tests/ingest/test_table_masking.py tests/ingest/test_tables.py` (3.13.18) | `168 passed` |
| `uv run pytest -q --serial` on the same files (3.13) | `1 passed, 168 deselected` |
| `uv run --isolated --python 3.12 pytest -q` on the same files | `168 passed` |
| `uv run --isolated --python 3.12 pytest -q --serial` on the same files | `1 passed, 168 deselected` |
| `uv run pytest -q -n 0 --durations=5 tests/ingest/test_table_masking.py` | Slowest: the memory test, 4.54 s (marked `slow`), then the allowance test `[token]` at 0.73 s; the two traced cost tests are under 0.43 s |
| `uv run pytest -q --suite pipeline` (main tree, other agents' uncommitted work included) | `1916 passed` |
| The owner's random test | passed (in the runs above) |
| Scratch random run (session scratch directory): the FB-U18e generator, now also with block-quoted Markdown tables (`> `, `> > `, `>`, `  > ` before each line), the allow marker as a field and in a header (`Notes retrellys:allow-secret`); 4 seeds × 500 tables of each of five forms (10,000 tables) | No stored cell, caption, summary, chunk text, index header or `native.columns` holds a value the masked text masks. Masked values checked: office 61,880, CSV 23,508, Markdown 23,432, review-style CSV 15,806, block-quoted Markdown 11,948. 22.6 s |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | `167 passed` |

The full parallel tree and its serial pass were not run, because other agents work in the same tree.

## Deviations and assumptions

1. **Z5: the keyword lines also read header rows.** The audit says "makes the marker silence only its own header row". Option A alone leaves the marked row out of the header context. In the review's own probe the keyword `api_key` is on the marked row and the token on the row below, so with option A alone the token would still be in clear: the only line holding the keyword is the marked one. The keyword lines now read every unmarked row of a keyed column, header rows included, so that token is masked. For an unmarked header this adds nothing the header context does not already find: its line holds the header and so the keyword, and keeps every header finding. This turns the FB-U18e survivor `KW-header-rows-read` into the behaviour, and its opposite (`KW-body-rows-only`) is killed. A table with no layout likewise reads its header lines after the keyword, because it has no header context.
2. **Z2: the markers are stripped only when the lines as they stand are not a Markdown table.** The space after `>` is not stripped, since the Markdown matcher trims it with the row; stripping it was equivalent (`QUOTE-no-space`), so that part was removed from the pattern. The row spans that `_spans` gives for chunking start after the markers too, so a block-quoted table's first chunk text and its index header begin at `|`, not at `>`; both remain exact spans of the text.
3. **Z1 counts lines, not time.** The audit allowed either. Line events in `_secrets` and `_split` are deterministic and the same on every system; the bounds are about twice what was measured. The tracer is the test's own, and the previous trace function is restored and checked.

## Spec wording (for spec pass 2; not edited here)

This updates the FB-U18e report's SEC-060 proposal:

- "A table's header cell that holds a keyword of the `secret.assigned` list as a whole word or as its whole name keys its own columns: each cell in them is also read on one line after that keyword, and its findings are kept. For this test the allow marker's text is ignored, case is ignored, and every character that is not an ASCII letter or digit separates words; a lower-case letter or digit followed by an upper-case letter is also a word break. A keyword never counts inside another word, so `Author` holds none. A finding in another column of the table stays as the text's own lines leave it. A row whose cells have no known place in the text is read whole after the keyword instead. A Markdown table in a block quote is read past its quote markers. A table's header rows are read with its body rows, and a finding in the header rows is kept. A row whose line holds the allow marker (SEC-063) gives no finding and is not read with the others. A CSV record that spans lines is also read on one line, and its findings are kept."

The other proposals in the FB-U18e report stand.

## CH rows

None proposed: no plan, spec or kickoff was edited.

## Not completed and open

The brief is done. Open for the coordinator: deviation 1, the spec wording above and the FB-U18e report's open items (the keyword-list accessor in `security/secrets.py`, the Task 27 note).
