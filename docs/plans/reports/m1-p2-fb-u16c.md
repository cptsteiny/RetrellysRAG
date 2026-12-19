# M1 P2 fix batch FB-U16c: report

Task: FB-U16c, the second and last fix round of review unit U16 (`docs/plans/reviews/m1-p2-u16.md`,
"Re-review of FB-U16a and FB-U16b", findings U16-R1 to U16-R6, and "Audit of the re-review").
Requirements: ING-095, ING-100, ING-103, ING-110, ING-112, ING-114, SEC-092. Nothing committed.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | Document budgets; oversize table dropped with a warning; read-once parts; `w:vanish` toggle rule; table-style conditional formatting; `PARSER_REVISION` "4" |
| `src/retrellysrag/ingest/parsers/pdf.py` | Lines formed per character reading frame (PDFium character angle); regions in the displayed frame; `PARSER_REVISION` "2" (new: version was `1+<pypdfium2>`, is `2+<pypdfium2>`) |
| `src/retrellysrag/ingest/parse_child.py` | `CHILD_CAUSES` gains `document_too_large`, `resource_limit`, `too_many_attributes` |
| `tests/support/office_builder.py` | `repeat_sheet_entries`, `repeat_table_parts` |
| `tests/support/pdf_builder.py` | `Text.angle` (text drawn turned by a text matrix); upright output byte-identical |
| `tests/ingest/parsers/test_office.py`, `tests/ingest/parsers/test_pdf.py`, `tests/ingest/test_parse_pool.py` | New and changed tests below |
| `tests/ingest/test_child_causes.py` (new) | The causes scan and its planted-file tests |

## Per finding

### U16-R1: per-document budgets (office.py)

- `MAX_DOCUMENT_CHARS = 2**24` `[CAL]` (a quarter of the 64 MiB parse answer cap: table text is
  carried twice, as the block text and in table metadata, and JSON escapes can double it; measured
  about 0.2 s and 30 to 60 MB traced at the limit) and `MAX_DOCUMENT_POSITIONS = 2**22` `[CAL]`
  (four tables at the cell limit; about 0.13 s and 17 MB per 2^20 empty positions). Reasons are in
  comments beside the constants.
- `_Builder` charges every block as it is added: a paragraph or heading its characters; a table
  its positions (rows x columns) and an upper bound of its serialized text computed from its cells
  (`_table_chars`: each cell's text, plus one per `|` it escapes, times the positions it fills;
  plus the row frame, wide-table column names and header names). Over either budget raises
  `ING_PARSE_FAILED`, cause `document_too_large`. Table text is built in `_Builder.finish()`, only
  after the whole document is within both budgets, so a refused document builds no table text.
- xlsx: a worksheet part named by several `<sheet>` entries, and a table part listed twice, are
  read once (by normalized, case-folded part name across the workbook).
- Audit cases, each a test case of `test_document_budget_bounds_the_work_of_a_document__ING_103__SEC_092`
  under the existing 2 s / 100 MB watchdog: `xlsx_merge_with_long_text` (merge A1:P65536, 200-char
  text), `docx_span_with_long_text` (gridSpan 2^20, no tblGrid), `docx_many_tables` (400 Word
  tables), `xlsx_sheet_listed_401_times`, `xlsx_table_part_listed_401_times`. Every U16-F2 case
  stays in `test_sparse_and_oversized_ranges_are_bounded__ING_103__SEC_092`.
- `test_document_budget_counts_every_block_and_table__ING_103` (paragraphs and tables each count,
  per format, with the budgets lowered by `monkeypatch`); `test_document_budget_is_never_below_the_table_text__ING_103`
  (the charged bound is at least the built text: numbered one-row wide table, wide table with header,
  pipes and line breaks at two column settings, overlapping PowerPoint spans).

### U16-R6: oversize table dropped (coordinator's decision)

- A table over `MAX_TABLE_CELLS` positions, or whose spans or clipped merges cover more, is dropped:
  warning `table_too_large=<label>`, one per dropped table, the rest of the document kept. Label:
  the sheet name for Excel; otherwise the table's index among the document's tables offered in
  reading order, from 0 (Word: its native table index; PowerPoint: index among table shapes). A
  dropped table takes no table number; its hidden runs still count in `hidden_dropped`; an Excel
  sheet heading is kept when its table is dropped.
- Only the document budget fails a whole document.
- Tests: `test_table_over_the_cell_limit_is_dropped_and_the_rest_kept__ING_103` (xlsx Summary,
  Data, Notes gives `("table_too_large=Data",)`; docx four tables gives tables numbered 1 and 3
  kept and `("table_too_large=0", "table_too_large=2")`); `test_overlapping_spans_and_merges_count_against_the_limit__ING_103`
  and three `BOUNDED_CASES` changed from "fails `table_too_large`" to "warns" (see Changed tests).

### U16-R3: `w:vanish` toggle and table-style conditional formatting (office.py)

The rule implemented, in order (ECMA-376 Part 1, 17.7.3 toggle properties; 17.7.2 style
hierarchy; 17.7.6 table style conditional formatting):

1. The run's own `w:vanish` (direct formatting), when stated, decides: on hides, `w:val="0"`
   (or `false`, `off`) keeps the run.
2. Else, when the document defaults (`w:docDefaults/w:rPrDefault/w:rPr`) set `w:vanish` on, the run
   is hidden, whatever the styles say.
3. Else three levels each give on or off: the table level (in a table cell), the paragraph style,
   the character style. A style level's value is the first `w:vanish` its `basedOn` chain states
   (nearest first), off when none does. The run is hidden when an odd number of the three are on
   (XOR).
4. The table level is the table's style (with no `w:tblStyle`, the document's default table style,
   `w:default="1"`): its own run properties, then the conditional parts (`w:tblStylePr`) that
   select the cell, in this order, a later one overriding an earlier: `wholeTable`, `band1Vert` /
   `band2Vert`, `band1Horz` / `band2Horz`, `firstRow`, `lastRow`, `firstCol`, `lastCol`, `nwCell`,
   `neCell`, `swCell`, `seCell`. Each part, conditional parts and base styles resolved along the
   `basedOn` chain (nearest first). Parts other than `wholeTable` apply only when the table's
   `w:tblLook` turns them on (its attributes, else the bits of its hex `w:val`: firstRow 0x20,
   lastRow 0x40, firstColumn 0x80, lastColumn 0x100, noHBand 0x200, noVBand 0x400). Bands use
   `w:tblStyleRowBandSize` / `w:tblStyleColBandSize` (default 1), skip a first or last row or
   column that its own look flag formats, and are counted from the row or column after it. A
   corner part needs both of its flags. A table with no `w:tblLook` takes only `wholeTable`.
5. Numbering's run properties are not read.

Truth table (levels after steps 1 and 2 found nothing; "zero" is `w:val="0"`), each row a test:

| Character style | Paragraph style | Table level | Hidden | Test (marker text) |
|---|---|---|---|---|
| none | none | none | no | toggle test, "Visible start" |
| zero | on | none | yes | toggle test, `PARA-ON-CHAR-ZERO` |
| on | on | none | no | toggle test, `para-and-char-cancel` |
| on | zero (child of an `on` style: first on chain) | none | yes | toggle test, `CHILD-ZERO-CHAR-ON` |
| none | zero (child of an `on` style) | none | no | toggle test, `child-zero-shown` |
| none | on | on | no | toggle test, `table-and-para-cancel` |
| on | on | on | yes | toggle test, `TABLE-PARA-CHAR-ODD` |
| none | none | on | yes | toggle test, `TABLE-ONLY` |
| zero | (defaults on) | | yes | defaults test, `STYLE-ZERO-UNDER-DEFAULTS` |
| run's own zero, defaults on | | | no | defaults test, "Before" / "After" |
| run's own on, char and para on | | | yes | toggle test, `DIRECT-ON` |

Toggle test: `test_docx_vanish_is_a_toggle_across_style_levels__ING_095`; defaults test:
`test_docx_document_defaults_on_hide_whatever_the_styles__ING_095`. Conditional formatting:
`test_docx_hidden_by_conditional_table_style__ING_095`, 17 cases (first_row_on, first_row_off,
first_row_by_look_value, last_row, last_column, first_column, whole_table_then_first_row_shows,
row_bands, row_bands_after_the_first_row, row_bands_off, row_bands_of_two, column_bands,
corner_cell, corner_cell_needs_both, no_look_conditions_off, no_look_whole_table_still_applies,
from_the_base_style). Each test's docstring cites the section.

`_look` now tolerates a malformed `w:val` (the old `int(value, 16)` could raise `ValueError`).

### U16-R4: the two surviving faults

- `test_docx_hidden_by_the_default_table_style__ING_095` kills R4a (no default-table-style fallback).
- `test_docx_content_controls_around_rows_of_a_nested_table__ING_110` kills R4b and R4c (nested
  rows or cells read with `findall`, so rows and cells inside `w:sdt` / `w:customXml` of a nested
  table are lost). The code already held both; these are guards.

### U16-R2: PDF reading direction (pdf.py)

- Each character's reading frame comes from `FPDFText_GetCharAngle` (PDFium measures it clockwise;
  the counter-clockwise angle 360 minus it, rounded to the nearest 90). A line ends where the frame
  changes; line forming, joining (both lines must share a frame) and the header and footer zones
  use the line's reading frame and that frame's page height; the outline position uses the page's
  dominant reading frame (most characters; a tie goes to the display rotation, then the smaller
  angle). Regions are always the displayed frame (ING-112). A character with no angle takes the
  displayed frame.
- Tests: `test_sideways_text_on_a_rotated_page_keeps_its_lines__ING_114` (pypdf `page.rotate`
  90, 180, 270 on upright content: whole lines, displayed regions, swapped page size; header and
  footer dropped, "Repeated mid-page note" and "Repeated upper note" kept on each of 8 pages; outline
  paths); `test_text_turned_on_an_upright_page_keeps_its_lines__ING_114` (text drawn turned 90, 180,
  270 by its matrix on an upright page; an upright line beside a turned tag stays two blocks);
  `test_a_change_of_direction_ends_the_line__ING_114` (a fake PDFium stream, since PDFium itself
  breaks lines at a direction change). Every U16-F1 case passes:
  `test_crop_box_inverted_box_and_odd_rotations_read_as_upright__ING_114__ING_112`.
- Output changes for the same pypdfium2 version, so `PARSER_REVISION` goes from "1" to "2" (version
  `2+<pypdfium2>`); `test_parser_module_imports_its_libraries_only_inside_parse__ING_103` pins it.

### U16-R5: causes list and scan

- `CHILD_CAUSES` gains `document_too_large`, `resource_limit`, `too_many_attributes`.
- `tests/ingest/test_child_causes.py` walks `src/retrellysrag/ingest/parsers/*.py` (paths relative
  to the repository root) and collects every cause literal: `_failed("<cause>")` or `cause=` (also
  as a method), a dict display `"cause": "<literal>"`, an f-string whose one field is `.reason`
  (expanded with `typing.get_args(zipcheck.Reason)`), and literal returns of a function named
  `*_cause`. Known limits, in its docstring, each with a test: a variable, a concatenation, another
  f-string, a dynamic `getattr` call, a `**detail` merge, a module outside `ingest/parsers/`.
- Tests: `test_every_parser_cause_is_on_the_child_list__ING_103`,
  `test_scan_finds_an_unlisted_cause_in_each_form_it_reads__ING_103` (6 forms),
  `test_scan_known_limits__ING_103` (5), `test_scan_reads_only_the_parsers_folder__ING_103`.
  Task 19's uncommitted `safe_lxml.py` is read by the scan; before the `CHILD_CAUSES` edit it reported
  `{'office.py': {'document_too_large'}, 'safe_lxml.py': {'resource_limit', 'too_many_attributes'}}`.
- `test_parser_cause_crosses_the_child_boundary__ING_103__SEC_092`: its xlsx case is now
  `_long_merge_sheet` (2,000-character A1, merge A1:P65536) crossing as `document_too_large`.

### Changed tests (clauses kept)

| Test | Old clause | Now | Fault that shows it |
|---|---|---|---|
| `test_sparse_and_oversized_ranges_are_bounded__ING_103__SEC_092` [xlsx_far_value, xlsx_named_table_far_value, docx_grid_span_without_grid] | table over the limit fails `table_too_large` | table dropped, warning `table_too_large=S` / `=0` | O12, O14 |
| `test_overlapping_spans_and_merges_count_against_the_limit__ING_103` | overlap counted with repeats fails | dropped with `table_too_large=0` (pptx), `=S` (xlsx) | O12, O13, O16 |
| `test_parser_cause_crosses_the_child_boundary__ING_103__SEC_092` [xlsx] | `table_too_large` crosses | `document_too_large` crosses | C1 |
| `test_office_parsers_declare_name_and_version_from_the_library__ING_100` | version from library | pinned `4+<lib>` | V1 |
| `test_parser_module_imports_its_libraries_only_inside_parse__ING_103` (pdf) | version from library | pinned `2+<pypdfium2>` | P9 |

## Red run

HEAD `af8ef1e` in a scratch worktree `<scratchpad>/fbu16c-red-<n>` with my six test and support
files copied in; command `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> timeout 600 .venv/bin/python
-m pytest -p no:randomly -p no:cacheprovider -q --tb=line -rf tests/ingest/parsers/test_office.py
tests/ingest/parsers/test_pdf.py tests/ingest/test_parse_pool.py tests/ingest/test_child_causes.py`:
**34 failed, 132 passed**, exit 1. Worktree removed. The failures and their errors:

| Test | Error on HEAD |
|---|---|
| conditional table style, 13 cases (first_row_on, first_row_by_look_value, last_row, last_column, first_column, whole_table_then_first_row_shows, row_bands, row_bands_after_the_first_row, row_bands_of_two, column_bands, corner_cell, no_look_whole_table_still_applies, from_the_base_style) | `AssertionError: <case>` (text read, not flagged) |
| toggle test | `AssertionError` at the block list (`PARA-ON-CHAR-ZERO` read, `para-and-char-cancel` dropped) |
| defaults test | `['Before', 'S...LTS', 'After'] == ['Before', 'After']` |
| 3 bounded cases, dropped-table test, overlap test | `RagError('ING_PARSE_FAILED ...')` (the table failed the document) |
| budget cases | watchdog: `peak=105642283 after 0.77 s`, `peak=66804747 after 2.01 s`, `peak=16011702 after 2.01 s`, `peak=11729447 after 2.00 s`, `peak=12810700 after 2.00 s` |
| counts and never-below tests | `AttributeError: ... no attribute 'MAX_DOCUMENT_CHARS'` (API red; the behaviour red is O1 to O9) |
| office version | `'3+1.2.0' == '4+1.2.0'` |
| pdf version | `('pdf', '1+5.15.2') == ('pdf', '2+5.15.2')` |
| sideways test | `AssertionError: 90` (HEAD reads `S e a r c h a b l ...`) |
| turned test | `['S', 'S i', ...] == ['Sideways ca...e down words']` |
| change-of-direction test | `ValueError: not enough values to unpack` (API red; behaviour red is P2) |
| scan test | `{'document_to...le_too_large'} <= {...}` (non-vacuity check: HEAD's office raises `table_too_large`, not yet `document_too_large`) |
| pool crossing test | `{... 'answer_too_large'} == {... 'RagError'}` (HEAD's answer passes the 64 MiB cap) |

Passing on HEAD, as guards for over-application or regressions, each shown by a fault below:
conditional cases first_row_off (T6), row_bands_off (T13), corner_cell_needs_both (T12),
no_look_conditions_off (T9); default-table-style test (R4a); nested content-control test (R4b,
R4c); crop-box test (P4, F1 regression); the scan's planted-form and known-limit tests (they test
the scanner, new with it).

## Guards and planted faults

Scratch worktree `<scratchpad>/fbu16c-wt-<n>` at HEAD with my nine files copied in, one fault at a
time, each `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> timeout 300 .venv/bin/python -m pytest
-p no:randomly -p no:cacheprovider -n 0 -q --tb=no -rf <test file>`; baseline 123 passed (office,
pdf and scan files). Imports checked to come from the worktree. All 46 faults killed (exit 1).
Worktree removed.

| # | Guard / fault | Failing tests |
|---|---|---|
| O1 | chars budget check removed | 4: merge_with_long_text, span_with_long_text, counts, never_below |
| O2 | positions budget check removed | counts |
| O3 | paragraphs not charged | counts |
| O4 | tables not charged | 5, incl. docx_many_tables |
| O5 | table text built at add, not in `finish()` | docx_many_tables |
| O6 | a spanned cell's text counted once | 3 (budget cases, never_below) |
| O7 | row-number digits not counted | never_below |
| O8 | escaped `|` not counted | never_below |
| O9 | header names not counted | never_below |
| O10 | worksheet read-once removed | xlsx_sheet_listed_401_times |
| O11 | table-part read-once removed | xlsx_table_part_listed_401_times |
| O12 | drop replaced by raise `table_too_large` | 5: 3 bounded, overlap, dropped |
| O13 | `_xlsx_grid` merge check `return None` to `pass` | overlap |
| O14 | label ignores the name (`str(index)`) | 3 |
| O15 | `self.offered += 1` removed | dropped |
| O16 | xlsx merge drop labelled `?` | overlap |
| T1 | XOR to OR | toggle |
| T2 | document-defaults rule removed | defaults test, existing defaults test |
| T3 | table level outside the XOR | 16 |
| T4 | conditional parts ignored | 13 |
| T5 | conditional order reversed | whole_table_then_first_row_shows |
| T6 | firstRow not gated by look | 3 |
| T7 | band size ignored | row_bands_of_two |
| T8 | band count starts at 0 | row_bands_after_the_first_row |
| T9 | absent look turns on firstRow and lastColumn | no_look_conditions_off |
| T10 | look `w:val` bits ignored | header-rows test, first_row_by_look_value |
| T11 | `basedOn` chain ignored for conditional parts | from_the_base_style |
| T12 | corner without both flags | corner_cell_needs_both |
| T13 | noHBand ignored | row_bands_off |
| T14 | band size forced to 1 | row_bands_of_two |
| R4a | no default table style when no `w:tblStyle` | default-table-style test |
| R4b | nested rows by `findall` | nested content-control test |
| R4c | nested cells by `findall` | nested content-control test |
| V1 | office revision "3" | office version test |
| C1 | `document_too_large` off `CHILD_CAUSES` | scan test; pool crossing test (`test_parse_pool.py:1635`, run separately) |
| C2 | `resource_limit` off | scan test |
| C3 | `too_many_attributes` off | scan test |
| P1 | character angle ignored | 3 |
| P2 | direction change does not close the line | change-of-direction test |
| P3 | join ignores frame | turned test |
| P4 | clockwise conversion wrong | 5, incl. the F1 crop-box test |
| P5 | zone uses display height | sideways test (upper note) |
| P6 | outline anchor in the display frame | sideways test (outline) |
| P7 | outline frames from display | sideways test |
| P8 | regions in reading frame | 2 |
| P9 | pdf revision "1" | pdf version test |

No new error boundary: `document_too_large` is the parser's own refusal (fail the document, not
retried, like every parser cause); a dropped table is a warning, not an error.

## Commands and results (Python 3.13.18)

- `uv run ruff check <the 9 files>`: `All checks passed!`, exit 0.
- `uv run ruff format --check <the 9 files>`: `9 files already formatted`, exit 0.
- `uv run pytest -q tests/ingest/parsers/test_office.py tests/ingest/parsers/test_pdf.py tests/ingest/test_parse_pool.py tests/ingest/test_child_causes.py tests/ingest/test_tables.py tests/docs/test_publishable.py`: 365 passed, exit 0.
- `uv run pytest -q --suite pipeline`: 17 failed, 1489 passed, exit 1 (an earlier run: 21 failed).
  Every failure is in another agent's in-flight file: `test_csv.py` (2), `test_epub.py` (3),
  `test_html.py` (6), `test_markdown.py` (2), `test_rtf.py` (2), `test_structured.py` (1),
  `test_text_formats.py` (1). None in mine.
- Durations (`-n 0`): slowest new test 0.11 s; no new markers needed.
- Full parallel and `--serial` runs not done: other agents are editing the tree; own suites only.

## Deviations and assumptions

1. **Toggle reading.** The audit's parenthetical ("a character style's `w:val="0"` under a hidden
   paragraph style shows the text") contradicts 17.7.3 and U16-R3's own scenario. Implemented the
   standard: such text stays hidden; two levels that each hide cancel. Source read: the chapter
   17.7 text on a public mirror of ECMA-376 Part 1, not the official PDF. Spec review F2's proposed
   truth table matches the code row for row.
2. **Document defaults** on are absolute except for the run's own value (17.7.3: "If the value
   specified by the document defaults is true, the effective value is true").
3. **No `w:tblLook`** takes only `wholeTable` (assumption; Word writes a look on every table).
4. **"Counts it"** is read as one warning per dropped table; the run report can count them.
5. **Warning label** is the sheet name or the index from 0 (the dispatch's words). Spec review F10
   proposes positional labels (`table:<n>`, `slide:<s>/shape:<id>`, `sheet:<i>`) to keep document
   text out of the warning; not done here: it is a spec decision.
6. **Budget accounting.** A table is charged an upper bound computed from its cells (exact for a
   narrow table with no `|`, line breaks or overlaps); text is built only after the whole document
   is within budget.
7. **Read-once** is by part name across the workbook: a table part named by two sheets is read for
   the first only.
8. **PDF direction is per character, not per page.** Spec review F9 proposes one page direction
   with other text read in the page's frame. The code forms each line in its own characters' frame
   (so a turned caption on an upright page stays whole) and uses the page's dominant frame only for
   the outline position. PDFium orders lines on a sideways page by display layout, so on a
   `/Rotate 90` page the lines are whole but the first two do not join into one paragraph; ING-114
   (7) allows content order. The test asserts whole lines and regions, not joining.
9. **pdf.py revision**: output changes for the same library version, so `PARSER_REVISION` "2".

## Behaviour for the spec

Spec 03 already holds most of this (CH-123, CH-124, CH-126). Quoted from the current file, and what
the code adds:

- **One Office document** (Parse limits): "The positions of all its tables and the characters of its
  extracted text are each held to a per-document budget `[CAL]`, counted as the text is built ... A
  document over either budget fails with `ING_PARSE_FAILED`, cause `document_too_large` (open point
  7)." Values for open point 7: characters 16,777,216 (2^24) `[CAL]`, positions 4,194,304 (2^22)
  `[CAL]`. Proposed wording: "... held to a per-document budget: 4,194,304 table positions `[CAL]`
  and 16,777,216 characters of extracted text `[CAL]` (a quarter of the parse answer's cap, since a
  table's text is carried twice) ..."; open point 7's first half is then settled.
- **Stated ranges**: "A worksheet part that several `<sheet>` entries name, and a table part listed
  twice, are read once." Matches.
- **One table**: "An Office parser drops it with the warning `table_too_large=<sheet name or table
  index>`, counts it, and keeps the rest of the document." Matches; proposed addition: "The index is
  the table's place among the document's tables in reading order, from 0; one warning per dropped
  table; a dropped table takes no table number." (or F10's positional labels, if chosen).
- **ING-114 (0)**: "Lines are formed in the direction the text runs ... the page's reading direction
  comes from its characters' baselines". Proposed wording for what the code does: "Each character's
  baseline direction is PDFium's character angle rounded to the nearest 90 degrees; a line ends where
  it changes, and rules (1) to (3) read each line in the frame where its direction is horizontal;
  the outline position (4) uses the direction that carries most of the page's characters (a tie goes
  to the page's `/Rotate`, then the smaller angle). Regions stay in the displayed frame (ING-112)."
- **ING-095 Word**: currently "the style levels combine as ECMA-376 section 17.7.3 states for a
  toggle property (CH-123)". Spec review F2's replacement text and truth table match the code
  exactly (steps 1 to 5 and the table above); its four rows are rows 4, 3, 2 and 7 of the
  table above.
- **Parser causes** table: lists `document_too_large` (Office parsers) and `resource_limit`,
  `too_many_attributes` (HTML parser, and EPUB through it). Matches `CHILD_CAUSES`. The paragraph's
  "A test collects every literal cause the parser modules raise" is `tests/ingest/test_child_causes.py`;
  proposed addition: "(the forms it reads and its known limits are in that test's docstring)".

Proposed CH row (spec text not edited here): `docs/specs/03-ingestion.md` | Parse limits: budget
values for open point 7 and the dropped table's label; ING-114 (0): per-character direction and the
outline frame; ING-095: the Word rule written out with its truth table | U16-R1, U16-R2, U16-R3,
U16-R6 (`docs/plans/reviews/m1-p2-u16.md`), FB-U16c; spec review F2, F9, F10
(`docs/specs/reviews/p2-spec03-rewrite-1-review.md`).

## Not done

- Full `uv run pytest` and `uv run pytest --serial`: other agents in flight; own suites only.
- Spec text: not mine to edit; wording proposed above.
