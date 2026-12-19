# M1 P2 fix batch FB-U16d: report

Task: FB-U16d, review unit U16 (Office parsers), from `docs/plans/reviews/m1-p2-u16.md`, "Re-review
of FB-U16c" (U16-S1 to S9) and "Audit of the re-review of FB-U16c" (owner, 2026-12-18: one
per-document work counter). Requirements: ING-095, ING-103, ING-114, SEC-092 (and ING-100 for the
revision). Nothing committed. Python 3.13.18 locally; the four task files also run on 3.12.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | `_Work` counter and `MAX_DOCUMENT_WORK`; every loop charged; Word styles indexed once (`_Styles`); slide parts read once; PowerPoint row cells listed once; Excel pre-check, member set and relationship dict; row text counted before it is joined; positional `table_too_large` labels; a dropped table's hidden runs flag both neighbours; Word's paragraph-style reset; `PARSER_REVISION` "5" |
| `tests/ingest/parsers/test_office.py` | New probe, limit, label and fault tests; toggle test rewritten for S5; labels and version updated |
| `tests/ingest/parsers/test_office_work.py` (new) | The structural scan: every loop of `office.py` charged |
| `tests/ingest/parsers/test_pdf.py` | Test for faults Fo and Fp |
| `tests/ingest/test_child_causes.py` | Docstring names the conditional and the mapping forms as known limits; a planted test for each |
| `tests/support/office_builder.py` | `pad_to_ratio`, `shared_string_row`, `SHEET_PART` |

`parse_child.py` and `test_parse_pool.py` are not changed (`document_too_large` is already on
`CHILD_CAUSES`).

## Per item handed over

### 1. The work counter (U16-S1 to S4; owner, 2026-12-18)

- `_Work` (one per parse): `charge(n)` adds steps and raises `ING_PARSE_FAILED` / `document_too_large`
  once over `MAX_DOCUMENT_WORK`; `each(items)` charges one step before it yields each item;
  `chars(n)` charges `n // 64` steps for characters a step scans or copies (`_CHARS_PER_STEP`);
  `strip(text)` is `text.strip()` charged. The counter is charged **before** each step, and text is
  counted before it is built: `_Builder.joined` counts a row's characters against
  `MAX_DOCUMENT_CHARS` and the work counter from the parts' lengths, then joins (S3).
- Every loop in `office.py` is charged: archive members, package relationships, styles and each step
  of a `basedOn` chain, conditional formats, rows, cells, nested tables, merges, sheets, sheet
  relationships, table parts, slides, shapes, paragraphs, the elements of a Word paragraph, the
  heading stack, the pending tables. The scan (below) holds this.
- Structural fixes, so the probes finish rather than run to the limit:
  - S1: `_Styles._own_parts` reads each style's `w:tblStylePr` once (a dict from type to the first
    stated `w:vanish`); a table costs its style's chain, not its parts.
  - S2: an Excel table's box is checked against `MAX_TABLE_CELLS` before `_xlsx_grid` runs; a merge
    visits only the rows of its range that hold a stored cell (bisect over the sorted rows).
  - S3: `joined` counts before joining (tables off, and a loose row beside a named table).
  - S4: a slide part is read once, by its normalized part name (as Excel's parts).
- Two more routes found while making every loop chargeable, each a probe of the same test, each red
  on HEAD (watchdog) and green now:
  - `python-docx` finds a style by an XPath over every `w:style`, and a type's default by a Python
    loop over every style, for each paragraph, run and table. HEAD: over 150 s from a 96 KB file
    (10,000 styles, 10,000 paragraphs); the test case uses 4,000 x 4,000 (under 64 KB). Fix: Word's
    styles part is indexed once (`_Styles.lookup` keeps `python-docx`'s rule: by id and type, else
    the type's last `w:default` style).
  - `python-pptx`'s `row.cells[c]` lists the row's cells again for each index: HEAD 26.6 s from a
    47 KB file (one row of 10,000 cells). Fix: each row's cells are listed once; a row with fewer
    cells than the grid still raises `IndexError`, as before.
- Also replaced, as indexes rather than guards (no route under 64 KB found for them; removing one
  leaves every bound, since the loop around it is charged): the archive's member list
  (`_Members`, used for the core part), `openpyxl`'s `valid_files` list (a set), a sheet's
  `RelationshipList.get` (a dict; an unknown id is still a `KeyError`, so `missing_part`), and the
  `_hidden` and `_numbered` caches of `_Styles` (a chain is at most 64 styles).

**The limit.** `MAX_DOCUMENT_WORK = 2**26` (67,108,864) `[CAL]`. Measured on this laptop with
`tracemalloc` on (script in the scratch directory, removed), the work counted by a spy subclass of
`_Work`:

| Document | File | Steps | Time | Peak traced | Per step |
|---|---|---|---|---|---|
| Excel 40,000 x 26 (1.04 million cells, the largest the cell limit keeps) | 5.65 MB | 8,360,238 | 28.0 s | 427 MB | 3.35 us |
| Excel 50,000 x 26 (dropped over the cell limit; pre-check on) | 7.06 MB | 3,950,103 | 15.3 s | 236 MB | 3.87 us |
| Excel 10 sheets of 5,000 x 10 | 2.65 MB | 4,050,918 | 13.0 s | 183 MB | 3.21 us |
| Word 3,000 paragraphs (3 runs each), 50 tables 20 x 6 in a table style | 0.07 MB | 197,487 | 1.03 s | 8 MB | 5.21 us |
| PowerPoint 200 slides (title, body, text box, 5 x 4 table, notes) | 0.50 MB | 23,242 | 0.50 s | 5 MB | 21.7 us |

Large real-shaped documents stay at an eighth of the limit or less; four tables at the cell limit
(all the position budget allows) would take about 33 million at the measured rate. At 3.3 us a step
the limit holds a parse's repeated work to about 3.7 minutes, under the 300 s parse timeout. The
PowerPoint rate (library objects per shape) applies to steps each tied to distinct bytes of a part
read once, which the file-size term bounds. Without the pre-check the dropped 50,000 x 26 sheet
took 7,850,183 steps, 28.1 s and 551 MB, which is why the pre-check stays (and has its own test).

Probes (the five of the round table's round 3 plus the two found here), each under 64 KB and passing
`check_zip` at the default limits:

| Case | File | Steps | Outcome |
|---|---|---|---|
| `docx_table_style_with_many_parts` (P 20,000, T 4,000) | 42,124 B | 36,191 | parses, 0.05 s |
| `xlsx_many_dropped_sheets` (110 sheets) | 59,428 B | 1,778 | 110 warnings `table_too_large=sheet:<i>/table:0` |
| `xlsx_shared_string_row_tables_off` (L 100,000, K 2,000) | 11,753 B | 3,132,028 | `document_too_large` |
| `xlsx_shared_string_row_beside_named_table` | 12,511 B | 3,136,051 | `document_too_large` |
| `pptx_slide_listed_many_times` (S 1,500, R 1,500) | 36,938 B | 6,044 | the slide's text once |
| `pptx_wide_table_row` (10,000 cells) | about 47 KB | not recorded | one table |
| `docx_many_styles_many_paragraphs` (4,000 x 4,000) | under 64 KB | not recorded | 4,000 paragraphs |

Tests:

- `test_office_work_is_bounded_whatever_the_file_repeats__ING_103__SEC_092` (7 cases above, the
  existing 2 s / 100 MB watchdog, `check_zip` asserted so a refusal as a bomb cannot pass it).
- `test_office_work_counter_fails_a_document_over_the_limit__ING_103` (4 cases: `style_parts` 4,199
  steps against a lowered 3,000; `sheet_cells` 24,034 against 2,000; `slide_shapes` 9,045 against
  2,000; `slide_listings` 3,047 against 2,000; each also parses at the real limit).
- `test_xlsx_table_over_the_cell_limit_is_dropped_before_its_grid_is_built__ING_103` (a spy on
  `_xlsx_grid`).
- Every round-table case still holds: `test_sparse_and_oversized_ranges_are_bounded__ING_103__SEC_092`
  (9 U16-F2 cases), `test_document_budget_bounds_the_work_of_a_document__ING_103__SEC_092` (5 U16-R1
  cases) and the probes above, all passing.

**The structural test.** `tests/ingest/parsers/test_office_work.py` parses `office.py` and fails on
any loop it cannot see charged: a `for` loop or comprehension over `<x>.each(...)`, a `for` or
`while` loop whose body calls `.charge(`, a loop over a fixed collection (a literal display, a
module-level name bound to one or to `frozenset` of one, its `.items()`/`.keys()`/`.values()`,
`range(<int literal>)`), or any of these inside `enumerate`, `reversed`, `sorted`, `list`, `tuple`,
`iter`. Tests: `test_every_office_loop_is_charged_to_the_work_counter__ING_103` (non-vacuous: more
than 60 loops, more than 40 `.each(`), `test_scan_finds_a_planted_uncharged_loop__ING_103` (9
forms), `test_scan_accepts_each_charged_form__ING_103` (11 forms), `test_scan_known_limits__ING_103`
(5 forms) and `test_scan_reads_only_the_office_module__ING_103`. Known limits, in its docstring: a
builtin looping in C over a collection, a library call looping internally, recursion outside a loop,
a charge the body holds but does not run, a loop in another module. Planted uncharged loops in
`office.py` (W2, W7 below) fail it.

### 2. U16-S5: Word's paragraph-style reset ([MS-OI29500] 2.1.258)

Final rule (`_DocxReader._paragraph_text`), in order:

1. The run's own `w:vanish`, when stated, decides (`w:val="0"` keeps the run).
2. Else, document defaults (`w:docDefaults/w:rPrDefault/w:rPr`) on: hidden.
3. Else the level is the paragraph style's value when its `basedOn` chain states one (the first
   value, nearest first), replacing the table level; when the chain states none, the table level
   (the table style with its conditional formats, 17.7.6; off outside a table).
4. The character style's value (first on its chain, off when none) toggles that level: hidden =
   level XOR character.

Truth table (steps 1 and 2 found nothing; "zero" is `w:val="0"`; each row a marker of
`test_docx_vanish_is_a_toggle_across_style_levels__ING_095` unless noted):

| Table level | Paragraph style | Character style | Hidden | Marker |
|---|---|---|---|---|
| none | none | none | no | "Visible start" |
| none | on | zero | yes | `PARA-ON-CHAR-ZERO` |
| none | on | on | no | `para-and-char-cancel` |
| none | zero (child of an `on` style) | on | yes | `CHILD-ZERO-CHAR-ON` |
| none | zero (child of an `on` style) | none | no | `child-zero-shown` |
| on | on | none | **yes** (was no) | `TABLE-ON-PARA-ON-RESET` |
| on | on | on | **no** (was yes) | `table-para-reset-char-toggles` |
| on | zero | none | **no** (was yes) | `table-on-para-zero-shown` |
| on | zero | on | yes | `TABLE-PARA-ZERO-CHAR-ON` |
| on | none (default style states none) | none | yes | `TABLE-ONLY` |
| (defaults on) | | zero | yes | defaults test, `STYLE-ZERO-UNDER-DEFAULTS` |
| (defaults on) | on | | yes | defaults test, `DEFAULTS-AND-PARA-ON` (fault Fd) |
| run's own zero, defaults on | | | no | defaults test, "Before" / "After" |
| run's own on, paragraph and character on | | | yes | `DIRECT-ON` |

### 3. U16-S7: positional labels

`table_too_large=<position>`, never a sheet name:

| Format | Label | Position |
|---|---|---|
| Excel | `sheet:<i>/table:<j>` | `i`: the sheet's place among the workbook's `<sheet>` entries as `openpyxl` yields them (chartsheets and repeated entries counted), from 0; `j`: the table's place among the sheet's `<tablePart>` entries after read-once, from 0; a sheet with no named table is `table:0` (its used range) |
| Word | `table:<n>` | `native.table` (index among the body's tables, empty ones counted), from 0 |
| PowerPoint | `table:<n>` | the table's place among the deck's tables the parser reads (visible slides and shapes), in reading order, from 0, empty ones counted |

Tests: `test_table_over_the_cell_limit_is_dropped_and_the_rest_kept__ING_103` (Excel `sheet:1/table:0`
and no sheet name in any warning; Word `table:0`, `table:2`; two dropped named tables on one sheet
give `sheet:0/table:0` and `sheet:0/table:1`); `test_dropped_table_label_counts_an_empty_table_before_it__ING_103`
(Word and PowerPoint, an empty table before the dropped one); the bounded and overlap tests' labels.

### 4. U16-S6, S8, S9

- S6, one test per surviving fault: Fa `column_bands_after_the_first_column`; Fb
  `top_right_corner_needs_the_last_column` (with `top_right_corner` and `bottom_left_corner`); Fc
  and S8 `test_dropped_table_counts_its_hidden_runs_and_flags_its_neighbours__ING_095__ING_103`; Fd
  `DEFAULTS-AND-PARA-ON` in `test_docx_document_defaults_on_hide_whatever_the_styles__ING_095`; Fe
  `test_docx_nested_table_takes_its_own_conditional_formats__ING_095`; Fg
  `test_dropped_table_label_counts_an_empty_table_before_it__ING_103`; Fj `last_row_not_banded`; Fl
  `band_size_from_the_base_style`; Fo and Fp
  `test_reading_frame_ties_and_missing_angles_take_the_displayed_frame__ING_114` (a fake PDFium
  stream, as the change-of-direction test does). Conditional cases are cases of
  `test_docx_hidden_by_conditional_table_style__ING_095`.
- S8: `_Builder.drop_table(label, dropped)` calls `vanished(dropped)`: the count and both
  neighbours flagged.
- S9: `test_child_causes.py`'s docstring lists the conditional form and the mapping lookup as known
  limits; `PLANTED_UNSEEN["conditional"]` and `["mapping"]` in `test_scan_known_limits__ING_103`.

## Red run (step 1)

The tests written first, run against HEAD's `office.py` (the working tree's `src` was HEAD's for
`office.py` then): `timeout 900 uv run pytest -p no:randomly -n 4 -q --tb=line -rf
tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py
tests/ingest/parsers/test_pdf.py tests/ingest/test_child_causes.py`: **19 failed, 150 passed**, exit
1.

| Test | Error on HEAD |
|---|---|
| toggle test | `AssertionError: assert ['Visible sta...'Visible end'] == [...]` (XOR reading) |
| version test | `'4+1.2.0' == '5+1.2.0'` |
| drop test | `('table_too_large=Data',) == ('table_too_l...t:1/table:0',)` |
| dropped-table hidden-run test | `[('Before', [...('After', [])] == [('Before', [...xt_dropped'])]` (no flags) |
| bounded cases `docx_grid_span_without_grid`, `xlsx_far_value`, `xlsx_named_table_far_value`; overlap test | label `table_too_large=0` / `=S` |
| empty-table label test | `('table_too_large=1',) == ('table_too_large=table:1',)` (PowerPoint) |
| scan test | `assert (0 > 40)` (no `.each(` in HEAD) |
| 4 work-limit cases | `AttributeError: ... no attribute 'MAX_DOCUMENT_WORK'` (API red; behaviour red is W1) |
| probe `docx_table_style_with_many_parts` | watchdog `peak=3153647 after 2.01 s` |
| probes `xlsx_many_dropped_sheets`, `pptx_slide_listed_many_times` | watchdog `peak=761272 after 2.01 s`, `peak=802519 after 2.02 s` |
| probes `xlsx_shared_string_row_*` | first run: a fixture error (`openpyxl` writes inline strings); after `shared_string_row` was added, rerun on HEAD: watchdog `peak=200953358 after 0.06 s` and `peak=200385051 after 0.04 s` |

Added later and run red on HEAD in the scratch worktree (HEAD `office.py`, my test files): probes
`pptx_wide_table_row` and `docx_many_styles_many_paragraphs`: `2 failed`, watchdog `peak=3205572
after 2.01 s`, `peak=2762109 after 2.01 s`. The spy test is red on HEAD on its label; its behaviour
red is W5.

Passing on HEAD as guards (each shown by a fault below): conditional cases Fa, Fb, Fj, Fl and the
two corners; the nested-conditional test (Fe); the defaults test's new marker (Fd); the PDF test
(Fo, Fp); the scan's planted tests and the causes scan's two limits (they test scanners).

## Guards and planted faults

Scratch worktree `<scratchpad>/fbu16d/wt` at HEAD with my six files copied in; each fault a one-line
change applied, run with `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> timeout 600
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --tb=no -rf <files>`, then
restored; the import was checked to come from the worktree. Baseline 160 passed (office, work scan,
pdf). All 28 faults fail (exit 1). Worktree removed.

| # | Guard (fault) | Files | Result |
|---|---|---|---|
| W1 | counter never fails (`if self.done > MAX_DOCUMENT_WORK` to `if False`) | office | 4 failed: the 4 work-limit cases |
| W2 | conditional-format loop uncharged (`self.work.each(...)` removed in `_own_parts`) | office, scan | 2 failed: `style_parts`, the scan |
| W3 | slide read-once off (`if part in read` to `if False`) | office | 1 failed: probe `pptx_slide_listed_many_times` |
| W4b | conditional formats re-read per table (`_parts` cache off) | office | 1 failed: probe `docx_table_style_with_many_parts` |
| W5 | Excel pre-check off | office | 1 failed: the spy test |
| W6 | `joined` does not count before joining (`_charge(0, size)` to `_charge(0, 0)`) | office | 3 failed: both shared-string probes, the budget-counts test |
| W7 | package-relationship loop uncharged | scan | 1 failed: the scan |
| W8 | `row_cells[c]` back to `row.cells[c]` | office | 1 failed: probe `pptx_wide_table_row` |
| W9 | a type's default found by walking every style | office | 1 failed: probe `docx_many_styles_many_paragraphs` |
| W10 | paragraph style toggles the table level (S5 reverted) | office | 1 failed: toggle test |
| T1 | XOR to OR | office | 1 failed: toggle test |
| T2 | document-defaults rule removed | office | 2 failed: both defaults tests |
| W11 | Word label `str(table_index)` | office | 4 failed (bounded case, drop, hidden-run and empty-table tests) |
| W12 | Excel label the sheet name | office | 6 failed |
| W13 | Excel table index always 0 | office | 1 failed: drop test (two tables) |
| W14 | Excel sheet position always 0 | office | 2 failed: drop test, probe `xlsx_many_dropped_sheets` |
| Fg | PowerPoint table counter not advanced | office | 1 failed: empty-table label test |
| Fa | column bands from column 0 | office | 1 failed: `column_bands_after_the_first_column` |
| Fb | `neCell` without `lastCol` | office | 2 failed: both top-right cases |
| Fc | a dropped table's hidden runs not counted | office | 1 failed: hidden-run test |
| S8 | counted but neighbours not flagged | office | 1 failed: hidden-run test |
| Fd | defaults as the toggle's base (`^` for `or`) | office | 1 failed: defaults test |
| Fe | nested table takes only its style's own value | office | 1 failed: nested-conditional test |
| Fj | a formatted last row still banded | office | 1 failed: `last_row_not_banded` |
| Fl | band size from the table's own style only (`chain[:1]`) | office | 1 failed: `band_size_from_the_base_style` |
| Fo | tie ignores the displayed frame (`frames[tied[0]]`) | pdf | 1 failed: the frame test |
| Fp | no angle takes the unturned frame | pdf | 1 failed: the frame test |
| V1 | office revision "4" | office | 1 failed: version test |

A first form of Fe (`nested_style.own or nested_style.hidden(...)`) changed nothing (`own` is None)
and passed; the fault was rewritten to ignore the conditional parts, as the review states it, and
fails. A per-table cache of `_Styles.table` was removed after its fault (W4) passed: with each
style's parts read once, a table costs only its chain, so it guarded nothing.

Error classes: no new boundary. `document_too_large` is the parser's own refusal (fail the
document, not retried), already on `CHILD_CAUSES`; a dropped table is a warning.

## Commands and results

- `uv run ruff check` on the six files: `All checks passed!`, exit 0.
- `uv run ruff format --check` on the six files: `6 files already formatted`, exit 0.
- `timeout 900 uv run pytest -q tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py tests/ingest/parsers/test_pdf.py tests/ingest/test_child_causes.py tests/ingest/test_parse_pool.py`: 217 passed.
- `timeout 900 uv run pytest -q --suite pipeline`: 1598 passed, exit 0.
- `uv run --isolated --python 3.12 pytest -q` on the office, work-scan, pdf and causes files: 175 passed.
- `timeout 300 uv run pytest -q -n 0 tests/docs/test_publishable.py`: 167 passed (run again after this report).
- Durations (`-n 0`): slowest new test 0.37 s (`docx_table_style_with_many_parts`, building the
  fixture included); no new marker needed.
- Full `uv run pytest` and `uv run pytest --serial`: not run; other batches are editing the tree
  (FB-U17b, FB-U18b committed during this batch), so own suites only.

## Deviations and assumptions

1. **"Present in a paragraph style"** ([MS-OI29500] 2.1.258) is read as the paragraph style's value
   through its `basedOn` chain (the style level's value as FB-U16c defined it), not only the
   style's own `w:rPr`. Document defaults on stay absolute (the note does not say the reset
   overrides them; unverified in Word).
2. **Word style lookups re-implemented** (`_Styles`), keeping `python-docx`'s rule. Malformed
   values that `python-docx` refused (`InvalidXmlError` or `ValueError`, crossing as `exception`)
   are now read leniently: a `w:default` or `w:type` outside the schema, a `w:basedOn` with no
   `w:val`, a style id holding `"` (which broke the library's XPath). A style's own `w:vanish`
   still goes through `python-docx`'s `CT_OnOff.val`, so its strictness is unchanged.
3. **Word paragraph runs** are found by a walk that does not enter a skipped element
   (`w:txbxContent`, `w:del`, `w:moveFrom`, `mc:Fallback`), in document order, as `p.iter(w:r)`
   with the ancestor check did.
4. **Excel sheet index** counts every `<sheet>` entry `openpyxl` yields (chartsheets and repeated
   entries included), so a label names the sheet tab's place; the table index counts the sheet's
   table parts after read-once, in file order. The coordinator's wording ("sheet index from 0 and
   table index within the sheet") does not fix either detail.
5. **PowerPoint label** is `table:<n>`, the deck-wide index of tables read (the coordinator: "for
   Word/PowerPoint the table's index"), not F10's `slide:<s>/shape:<id>`.
6. **Characters count against the work counter at 64 a step**, so a long shared string scanned in
   many cells is bounded; persistent text stays held by `MAX_DOCUMENT_CHARS`, counted before it is
   built (tables, joined rows). A Word paragraph's runs, built by `python-docx` from bytes read once,
   are counted as they are joined.
7. **Charges are approximate**: some items are charged twice (a generator that charges, wrapped in
   `each` by its caller), which keeps the scan's rule simple; the measured steps include it.
8. **The two extra probes** (`pptx_wide_table_row`, `docx_many_styles_many_paragraphs`) were not
   named in the brief; they are routes the "every loop" rule exposed in library calls, red on HEAD.

## Draft spec 03 wording (for the spec pass; spec text not edited here)

- **Parse limits, One Office document**, add: "Its work is held to `MAX_DOCUMENT_WORK` steps
  (67,108,864 `[CAL]`): every loop of the Office parsers charges a step before each item (a part,
  relationship, style or step along its `basedOn` chain, conditional format, row, cell, merge,
  shape, slide or sheet) and a step for every 64 characters it scans or copies. A document over it
  fails with `ING_PARSE_FAILED`, cause `document_too_large`. A part the file lists several times (a
  worksheet, a table part, a slide) is read once, and Word's styles are resolved once each." And the
  values of open point 7: characters 16,777,216 `[CAL]`, positions 4,194,304 `[CAL]`.
- **One table**: "drops it with the warning `table_too_large=<position>`: Excel `sheet:<i>/table:<j>`
  (the sheet's place among the workbook's sheets and the table's among the sheet's tables), Word
  `table:<n>` (`native.table`), PowerPoint `table:<n>` (its place among the deck's tables), each
  from 0; the label never holds document text. One warning per dropped table; a dropped table takes
  no table number, and hidden text in it is counted and flags the blocks around it."
- **ING-095 Word**, replace "the style levels combine as ECMA-376 section 17.7.3 states for a toggle
  property" with: "the run's own `w:vanish` decides; else on in the document defaults hides; else
  the paragraph style's value, when its `basedOn` chain states one, sets the level (Word resets the
  table style's level, [MS-OI29500] 2.1.258), otherwise the table style's level (its conditional
  formats included) stands; the character style's value toggles that level." With the truth table
  above.
- **Parser causes** paragraph: "(the forms the scan reads and its known limits, the conditional and
  mapping forms among them, are in that test's docstring)".

Proposed CH row (spec text not edited): `docs/specs/03-ingestion.md` | Parse limits: the work limit
and the budget values (open point 7), positional `table_too_large` labels; ING-095: Word's
paragraph-style reset and its truth table | U16-S1 to S4 (owner, 2026-12-18), U16-S5, U16-S7
(`docs/plans/reviews/m1-p2-u16.md`), FB-U16d.

## Not done

- Full parallel and `--serial` runs: other batches in flight; own suites only.
- Spec text: not mine to edit; wording drafted above.
