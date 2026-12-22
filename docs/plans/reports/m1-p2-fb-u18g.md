# M1 P2 fix batch FB-U18g: quoted tables in list items placed; cost tests bound to the module (U18-AA1, U18-AA2)

| | |
|---|---|
| Batch | FB-U18g (plan `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 23; secret masking of Task 27) |
| Review | `docs/plans/reviews/m1-p2-u18.md`, "Re-review of FB-U18f" (U18-AA1, U18-AA2) and its audit |
| Files | `src/retrellysrag/ingest/tables.py` (the `_QUOTE` pattern and two comments), `tests/ingest/test_table_masking.py`. No other file touched |
| Result | Both findings fixed as the audit decided, tests first. The AA1 test was red at `HEAD` (`52478ac`; `tables.py` as of `0587cef`) on all five of the review's forms. The review's rename-plus-fault cases now fail, as do the three bisection faults and a fault moved into a helper. Every `_QUOTE` fault is killed. The owner's random test passes, and a scratch run over 10,000 tables (block quotes in list items included) found no leak. Nothing committed |

## What changed

| Finding | Change |
|---|---|
| U18-AA1 | `_QUOTE` is `(?:[ \t]*>)+` (was `(?:[ ]{0,3}>)+`): any spaces or tabs before each `>`, repeated for nested quotes. CommonMark allows up to three spaces before `>` past the content column of the list item that holds the quote, so a continuation line can start with four or more spaces, or a tab. In a table block, a line whose first other character is `>` can only carry container markers, because a row starting with `>` would end the table as a block quote. The comments on `_QUOTE` and `_markdown_lines` say so. |
| U18-AA2 | `_lines_run` (test helper) takes `tables._secrets.__code__` and `tables._split.__code__` from the module, so renaming either fails with `AttributeError`. It counts every line run in a frame of `tables.py` (same `co_filename`) while a `_secrets` frame is on the stack, so a loop moved into a module-level helper is still counted. Both cost tests have a floor at half the measured count. The many-tables test now uses the serial form the Office and HTML parsers write. Counting every frame in `tables.py` adds the matcher's lines, and a Markdown row is read one character at a time (1,074 lines a table), which left `TOUCHED-scan` (1,676) too close to any bound. The serial form gives 380 a table. |

## Items handed over and how each was met

| Item (audit and dispatch) | How met | Test |
|---|---|---|
| AA1: `_QUOTE` takes any white space before each `>`; a test of the five list forms, failing before the change | The reviewer's pattern | `test_a_block_quoted_table_in_a_list_item_keeps_its_own_column__SEC_060__U18_D3`, six cases: the review's five (`10. > ` with a four-space continuation, a nested list `- x` / `  - > ` with `    > `, `-   > `, `1.  > `, and `> 10. > ` / `>     > `) and `-\t> ` / `\t> ` (a tab before `>`, which the pattern now allows). Each asserts tokens masked, hashes in clear, the grid intact and `cell_range` `A1:C4` |
| AA2: code objects from the module, every frame in `tables.py` while `_secrets` runs, a floor | `_lines_run` rewritten; floors added | `test_the_hidden_runs_are_found_by_bisection_over_many_tables__ING_103` (190 to 600 lines a table; measured 380), `test_a_cell_s_clear_places_find_their_groups_by_bisection__ING_103` (60 to 250 lines a word; measured 127) |
| AA2: show the reviewer's rename-plus-fault cases now fail, in a scratch worktree, removed afterwards | Planted faults below | Both cost tests |

## Red run (before the code)

The AA1 test was run against `HEAD`'s `tables.py` with `uv run pytest -n 0 -k in_a_list_item`: `5 failed`. The five review forms each failed with `AssertionError: assert [] == ['3f786850e38...b3fd0a18c5bb']`, meaning every hash was masked, because the table had no layout. The grid assertion before it passed, so the parser gives the table in each form. The `tab_indent` case was added after the change; it fails with the tab removed from the pattern (`QUOTE-no-tab` below).

The AA2 changes are in test code. Their red runs are the planted faults, run against this batch's `tables.py` with the review's renames applied.

## Measurements

Lines run in `tables.py` while `_secrets` runs, measured in the scratch worktree with a scratch script running the tests' shapes. Python 3.13; the review found line counts identical on 3.12 and 3.13, and both cost tests pass on 3.12.

| `tables.py` | Markdown tables (a table) | Serial tables (a table) | Merged cell (a word) |
|---|---|---|---|
| This batch | 1,074 | 380 | 127 |
| `SPLIT-from-zero` | 3,468 | 2,774 | 139 |
| `EXTRA-from-zero` | 1,074 | 380 | 1,311 |
| `TOUCHED-scan` | 1,676 | 982 | 130 |
| Test bounds | (not used) | 190 to 600 | 60 to 250 |

The two cost tests take 0.18 s and 0.01 s on one process.

## Planted faults

Each case changes `src/retrellysrag/ingest/tables.py`, and in two cases also the test file, in the scratch worktree under the session's scratch directory (`git worktree add --detach` at `HEAD`), with this batch's test files copied in. Every replacement was asserted to occur once. Before each run, `__pycache__` was removed and byte code turned off. After each run, `tables.py` was restored from `git show HEAD:...`, and the copied test files were restored with `git checkout HEAD --` inside the scratch worktree (never in the shared tree). Command:
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <venv>/bin/python -m pytest -q -n 6 -m "not serial" -p no:cacheprovider --tb=line tests/ingest/test_tables.py tests/ingest/test_table_masking.py`.
The baseline is `174 passed`. The worktree was removed afterwards.

| Case | Change | Result |
|---|---|---|
| SPLIT-from-zero | `_split`: `k = 0` | 1 failed: many-tables test (`AssertionError: 1109631`) |
| EXTRA-from-zero | group lookup: `g = 0` | 1 failed: merged-cell test (`AssertionError: 524567`) |
| TOUCHED-scan | `touched` returns `any(...)` over every run | 1 failed: many-tables test (`AssertionError: 392631`) |
| rename_only (review) | `_secrets` renamed `_group_secrets`, definition and call | 2 failed: both cost tests, `AttributeError: module 'retrellysrag.ingest.tables' has no attribute '_secrets'` |
| rename_extra (review) | the rename plus `EXTRA-from-zero` | 2 failed: both, `AttributeError` |
| rename_touched (review) | the rename plus `TOUCHED-scan` | 2 failed: both, `AttributeError` |
| rename_only_oldcounter_floor | the rename, with FB-U18f's prefix counter restored in the test file (the floor's own fault: the count collapses) | 2 failed: `AssertionError: 16001` (many tables, floor 76,000), `AssertionError: 9655` (merged cell, floor 24,000) |
| rename_extra_oldcounter_floor | the same, plus `EXTRA-from-zero` (the review's survivor case under the old counter) | 2 failed: `16001`, `9655` |
| helper_touched_scan | `touched` returns a new module-level `_touched_all(runs, span)` holding `TOUCHED-scan`'s full scan (a refactor plus the fault) | 1 failed: many-tables test (`AssertionError: 393431`): the helper's lines are counted |
| QUOTE-three-spaces | `_QUOTE` back to `(?:[ ]{0,3}>)+` | 6 failed: list-item test, every case |
| QUOTE-no-tab | `_QUOTE` as `(?:[ ]*>)+` | 1 failed: list-item `[tab_indent]` |
| QUOTE-one-level | `_QUOTE` without its `+` | 2 failed: list-item `[quote_list_quote]`, block-quote `[> > ]` |
| QUOTE-not-stripped | `quote = None` in `_markdown_lines` | 9 failed |
| MD-no-delimiter-check | `_markdown_lines` accepts lines with no delimiter row | 10 failed |

No survivors.

## Files changed

| File | Change |
|---|---|
| `src/retrellysrag/ingest/tables.py` | `_QUOTE` pattern; its comment; `_markdown_lines`' docstring |
| `tests/ingest/test_table_masking.py` | `_LISTED_QUOTES` and the list-item test (six cases); `_lines_run` rewritten; the many-tables cost test uses serial tables, with the bounds 190 to 600 a table; the merged-cell test has the bounds 60 to 250 a word. 61 test functions, 130 items (FB-U18f left 60 and 124) |

Changed tests, each with the clause it lost or gained:

- `test_the_hidden_runs_are_found_by_bisection_over_many_tables__ING_103`: the same 400 tables in serial form instead of Markdown (the clause, bisection over the hidden runs, is unchanged); it gains a floor. Killed by `SPLIT-from-zero`, `TOUCHED-scan`, `helper_touched_scan` and the rename cases.
- `test_a_cell_s_clear_places_find_their_groups_by_bisection__ING_103`: the count now covers all of `tables.py` under `_secrets`; it gains a floor. Killed by `EXTRA-from-zero` and the rename cases.

## Commands and results (macOS)

| Command | Result |
|---|---|
| `uv run ruff check` on the three files | `All checks passed!` |
| `uv run ruff format --check` on the three files | `3 files already formatted` |
| `uv run pytest -q tests/ingest/test_table_masking.py tests/ingest/test_tables.py` (3.13.18) | `174 passed` |
| `uv run pytest -q --serial` on the same files (3.13) | `1 passed, 174 deselected` |
| `uv run --isolated --python 3.12 pytest -q` on the same files | `174 passed` |
| `uv run --isolated --python 3.12 pytest -q --serial` on the same files | `1 passed, 174 deselected` |
| `uv run pytest -q --suite pipeline` (main tree, other agents' uncommitted work included) | `1918 passed` |
| The owner's random test (`test_no_stored_string_holds_a_finding_the_masked_text_masks__ING_144__SEC_071[office, csv, markdown]`) | passed (in the runs above) |
| Scratch random run (session scratch directory): FB-U18f's generator, its block-quoted form now also drawing the list-item prefixes (`10. > `, a nested list, `-   > `, `1.  > `, `> 10. > `, `-\t> `, `- > `); 4 seeds × 500 tables of each of five forms (10,000 tables) | No stored cell, caption, summary, chunk text, index header or `native.columns` holds a value the masked text masks. Masked values checked: office 60,582, CSV 23,271, Markdown 22,399, review-style CSV 15,568, block-quoted Markdown 11,813. 22.1 s |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | `167 passed` |

The full parallel tree and its serial pass were not run, because other agents work in the same tree.

## Deviations and assumptions

1. **A sixth list form, a tab before `>`.** The dispatch asks for five forms "and one more"; the review's five are all there, and `-\t> ` / `\t> ` is the sixth. It is the only case that kills the tab in the pattern.
2. **The many-tables cost test moved from Markdown to serial tables.** The audit asks to count every frame in `tables.py`. In Markdown form that count is dominated by the matcher's per-character loop, which no bisection fault touches: `TOUCHED-scan` raised the count by only 56%, too close to any bound with margin. The serial form keeps the review's shape (400 small keyed tables, each with one hidden cell) and the clause; Markdown matching is covered by the other tests.
3. **The floor is half the measured count.** The review suggested `60 * len(tokens)` for the old count. With every frame counted, half the measured count (190 a table, 60 a word) fails the prefix counter's collapsed counts (40 and 24 a unit) and leaves room for small refactors.

## Spec wording

None changed. The FB-U18f report's SEC-060 sentence "A Markdown table in a block quote is read past its quote markers" covers list items too. If spec pass 2 wants it explicit, it can read: "past its container markers (block quotes, at any indent within a list item)".

## CH rows

None proposed: no plan, spec or kickoff was edited.

## Not completed and open

The brief is done. The audit closes U18 on this batch and spec pass 2. The spec wording proposed in the FB-U18d, FB-U18e and FB-U18f reports, and the keyword-list accessor in `security/secrets.py`, remain for the coordinator.
