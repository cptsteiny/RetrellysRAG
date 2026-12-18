# M1 P2 FB-U16a: Office parser fixes (U16 review, Office half)

Fix batch FB-U16a of review unit U16 (`docs/plans/reviews/m1-p2-u16.md`, "Audit"): U16-F2, F3, F4,
F5 (c) and (d), F6, F10 (owner's choice A, added by the coordinator during the batch) and the spec
review's F8 (`docs/specs/reviews/p2-ch111-115.md`). Suite: `pipeline`. Not committed.

## Files

Changed: `src/retrellysrag/ingest/parsers/office.py`, `tests/support/office_builder.py`,
`tests/ingest/parsers/test_office.py`. Nothing else in the tree. No dependency added (`lxml`,
`python-docx`, `python-pptx`, `openpyxl` as before). No spec, plan or `docs/changes.md` edit.

## Handed-over items

| Item | How it is met | Test |
|---|---|---|
| U16-F2: bound the work | xlsx: the sheet XML is parsed into its stored cells (`_read_xlsx`, through `openpyxl`'s `ExcelReader` and `WorkSheetParser`); nothing is bound to a worksheet object, so no merge, hyperlink or comment range is expanded into cells and no drawing, chart or pivot table is loaded. The used range is the extent of the cells that hold text; a named table's `ref` is clipped to the cells with text inside it (far edges; the origin is kept); a merge is clipped to its table; the grid holds only stored cells and merge origins. Word: `w:gridSpan` is clipped to `w:tblGrid`'s column count. `MAX_TABLE_CELLS = 2**20` (`[CAL]`, code constant with its reason): a table (any format) of more positions, or whose cells' spans cover more positions counted with repeats, or (xlsx) whose clipped merges cover more, fails `ING_PARSE_FAILED`, `detail.cause = "table_too_large"` | `test_sparse_and_oversized_ranges_are_bounded__ING_103__SEC_092` (9 cases), `test_named_table_and_merge_are_clipped_to_the_stored_extent__ING_147`, `test_overlapping_spans_and_merges_count_against_the_limit__ING_103` |
| U16-F3: content controls in tables | `_unwrapped` makes `w:sdt/w:sdtContent` and `w:customXml` transparent; used for the body, a table's rows, a row's cells, a cell's content and nested tables | `test_docx_content_controls_in_tables_are_read__ING_110` (sdt and customXml), `test_docx_content_control_and_custom_xml_blocks_in_the_body__ING_110` |
| U16-F4: hidden through the defaults and the table style | Run, character style, paragraph style, then (in a table) the table style (else the default table style), then `w:docDefaults/w:rPrDefault/w:rPr/w:vanish`; the first that states `w:vanish` decides, so a run's `w:val="0"` wins; `w:val` of the defaults read as ST_OnOff | `test_docx_hidden_by_document_defaults_dropped__ING_095`, `test_docx_hidden_by_table_style_dropped__ING_095` |
| U16-F5 (c) | A one-cell table whose only run is hidden: no block, `hidden_dropped=1`, both neighbours flagged | `test_docx_table_of_only_hidden_text_is_counted_and_flags_neighbours__ING_095` |
| U16-F5 (d) | A named table with `headerRowCount="0"` gives `header_rows == 0` and no header cell | `test_xlsx_named_table_without_header_row__ING_140` |
| U16-F6: core part by relationship | `_core_part`: the target of the `_rels/.rels` relationship whose type ends in `/metadata/core-properties` (leading `/` dropped, part names compared without regard to case), else `docProps/core.xml`; `_rels/.rels` and the part are parsed with the SEC-091 `lxml` options | `test_core_properties_found_through_the_package_relationship__DAT_003` (docx, pptx, xlsx, absolute and relative targets, a target in another case), `test_core_properties_fall_back_to_the_usual_part_name__DAT_003` |
| U16-F10 (owner's option A) | PowerPoint shapes with `hidden` on in `p:cNvPr` (a hidden group with its members, a hidden title shape included), slides with `show="0"` (title, shapes, notes) and Excel sheets with `state="veryHidden"` are dropped; each that held text counts once in `hidden_dropped`, and its neighbours carry `hidden_text_dropped`. Ordinary `hidden` sheets, hidden rows and hidden columns are read | `test_pptx_and_xlsx_hidden_content_dropped_and_counted__ING_095`, `test_xlsx_hidden_sheets_rows_and_columns_still_read__ING_095` |
| Spec review F8: Word headers, footers, endnotes | Fixtures for a header, a footer and an endnote (each part shown to hold its marker); none of the three is read | `test_word_headers_footers_and_endnotes_absent__ING_333` |

Counts: `tests/ingest/parsers/test_office.py` holds 42 test functions, 52 collected items (HEAD: 28
and 30); 14 functions are new.

## Requirement IDs covered by passing tests

ING-095 (Word defaults and table style, PowerPoint hidden shapes and slides, Excel very hidden
sheets), ING-103 (bounded work, `table_too_large`), ING-110 (content controls and custom XML),
ING-140 (Excel header rows), ING-147 (clipped ranges), ING-333 (headers, footers, endnotes), DAT-003
(core part by relationship), SEC-092 (bounded expansion of a zip-based file).

## Red run (step 1)

Tests and builder helpers were written first and run against `office.py` as committed (HEAD),
`uv run pytest -n 0 -p no:randomly tests/ingest/parsers/test_office.py -q --tb=line -rf` (under
`timeout 600`): `18 failed, 34 passed`. Every new test failed; the existing 30 items and the two
planted-fault tests of U16-F5 (c), (d) passed, as expected (HEAD conforms there; their power is
shown by the planted faults below). Reasons on HEAD:

| Test | Failure on HEAD |
|---|---|
| `test_sparse_and_oversized_ranges_are_bounded__ING_103__SEC_092[xlsx_far_value]`, `[xlsx_far_styled_cell]`, `[xlsx_named_table_far_value]`, `[xlsx_huge_merge]`, `[xlsx_huge_hyperlink_ref]`, `[xlsx_huge_comment_ref]` | the watchdog stopped the parse: `Failed: the parse passed its bound: ['peak=105862777 after 0.86 s']` (peaks 105.9 to 116.1 MB after 0.64 to 0.93 s) |
| `[xlsx_huge_named_table_ref]` | `the parse passed its bound: ['peak=66140564 after 2.00 s']` (the time bound) |
| `[docx_grid_span_clipped]`, `[docx_grid_span_without_grid]` | `the parse passed its bound: ['peak=160517735 after 0.03 s']` (one 160 MB row list in `_matrix`) |
| `test_named_table_and_merge_are_clipped_to_the_stored_extent__ING_147` | first run, unguarded: `Timeout (>120.0s) from pytest-timeout`; now wrapped in the watchdog: `the parse passed its bound: ['peak=65215407 after 2.01 s']` |
| `test_overlapping_spans_and_merges_count_against_the_limit__ING_103` | `AttributeError: ... has no attribute 'MAX_TABLE_CELLS'`: the limit is new; the behaviour is shown red by planted faults A3 and A4 |
| `test_docx_content_controls_in_tables_are_read__ING_110` | `AssertionError: sdt` (the wrapped row and cells missing from the text) |
| `test_docx_content_control_and_custom_xml_blocks_in_the_body__ING_110` | `assert ['Before', 'After'] == ['Before', 'Inside custom XML', 'After']` |
| `test_docx_hidden_by_document_defaults_dropped__ING_095` | `assert [('Before', [...]), ..., ('After', [])] == ...` (the hidden paragraph read, no flag) |
| `test_docx_hidden_by_table_style_dropped__ING_095` | `assert [('Outside', ...), ('... seen |', [])] == ...` (the hidden cell read) |
| `test_core_properties_found_through_the_package_relationship__DAT_003` | `AssertionError: docx` (title and author null) |
| `test_core_properties_fall_back_to_the_usual_part_name__DAT_003` | first version: a dangling relationship in a `.docx` is refused by `python-docx` (`ING_PARSE_FAILED`, `missing_part`), so the dangling case moved to an `.xlsx`; the test as kept was then run with every mutant below |
| `test_pptx_and_xlsx_hidden_content_dropped_and_counted__ING_095` | `assert not True` (hidden shape text present) |

In that first run three bounded cases failed on their fixture, not on the parser (the hyperlink
edit string, and the `.docx` cases on a size assertion: `python-docx`'s template is 36 KB). After
the fixtures were fixed the bounded, clip and overlap tests were run again on HEAD's `office.py` in a
scratch worktree under a 3 GB memory guard (`headred.py` in the session scratchpad; child peak
717 MB): `11 failed in 9.49s`, each with the reason in the table above.

## Guards and branches, each with its test and planted fault

Every planted fault is a one-line change to `office.py`, run in a scratch worktree of HEAD
(`git worktree add --detach <scratch>/fbu16a-mutants-wt HEAD`, removed afterwards) with this
batch's three files copied in, command `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --tb=no -rf --timeout=120
tests/ingest/parsers/test_office.py` from the worktree, a guard killing any run above 3 GB of
memory (none was). The worktree's `retrellysrag` was checked to be the one imported. Baseline:
`52 passed`. Every fault below FAILED the file (killed).

| ID | Guard or branch (finding) | Planted fault | Result: failing tests |
|---|---|---|---|
| A1 | The cell limit (F2) | `if positions > MAX_TABLE_CELLS:` to `if False:` | 4 failed: overlap test, bounded `[docx_grid_span_without_grid]`, `[xlsx_far_value]`, `[xlsx_named_table_far_value]` |
| A2 | Table positions checked in `_Builder.table` (F2) | that `_refuse_large(rows * columns)` line removed | 2 failed: bounded `[xlsx_far_value]`, `[xlsx_named_table_far_value]` (the docx case is still refused by A3's check: its one span covers 20 million positions) |
| A3 | Spans' covered positions checked in `_Builder.table` | that line removed | 1 failed: overlap test (pptx) |
| A4 | Clipped merges' covered positions checked (xlsx) | that line removed | 1 failed: overlap test (xlsx) |
| A5 | `w:gridSpan` clipped to `w:tblGrid` (F2) | `if grid_columns:` to `if False:` | 1 failed: bounded `[docx_grid_span_clipped]` |
| A6 | Named-table `ref` clipped to stored text (F2) | `_clip` returns `box` | 2 failed: clip test, bounded `[xlsx_huge_named_table_ref]` |
| A7 | Merge clipped to its table (F2) | the clipped tuple keeps `mr1, mc1` | 2 failed: clip test, bounded `[xlsx_huge_merge]` |
| A8 | A value stored inside a merge is not its own cell | `covered.add((r, c))` to `pass` | 1 failed: clip test |
| B1 | `w:sdt` transparent (F3) | `if child.tag == _w("sdt"):` to `if False:` | 2 failed: content-controls-in-tables test, `test_docx_content_control_blocks_are_read_in_order__ING_110` |
| B2 | `w:customXml` transparent (F3) | `elif child.tag == _w("customXml"):` to `elif False:` | 2 failed: content-controls-in-tables test, body custom XML test |
| B3 | Rows unwrapped (F3) | `rows = tbl.findall(_w("tr"))` | 1 failed: content-controls-in-tables test |
| B4 | Cells unwrapped (F3) | `for tc in tr.findall(_w("tc")):` | 1 failed: same |
| B5 | Cell content unwrapped (F3) | `for child in tc.iterchildren():` | 1 failed: same |
| B6 | Body unwrapped (F3) | `_block_level` iterates `parent.iterchildren()` | 2 failed: body custom XML test, content-control blocks test |
| C1 | Document defaults as the last fallback (F4) | `hidden = self.default_hidden` to `hidden = None` | 1 failed: defaults test |
| C2 | Table style for runs in a table (F4) | `hidden = table_hidden` to `hidden = None` | 1 failed: table style test |
| C3 | The defaults' `w:val` read | `_default_hidden` returns `True` | 1 failed: defaults test (`w:val="0"` clause) |
| D1 | U16-F5 (c): all-hidden table counted, neighbours flagged | `if dropped: self.vanished(dropped)` removed from `_Builder.table` | 1 failed: `test_docx_table_of_only_hidden_text_is_counted_and_flags_neighbours__ING_095` |
| D2 | U16-F5 (d): `headerRowCount="0"` | `header = 1` | 1 failed: `test_xlsx_named_table_without_header_row__ING_140` |
| E1 | Core part from the relationship (F6) | `part = _member(archive, "docProps/core.xml")` | 1 failed: relationship test |
| E2 | Fallback to `docProps/core.xml` (F6) | `_core_part` ends `return None` | 1 failed: fallback test |
| E3 | A dangling target falls through (F6) | `if found is not None: return found` to `return found` | 1 failed: fallback test (xlsx dangling) |
| E4 | Leading `/` of an absolute target dropped (F6) | `.lstrip("/")` removed | 1 failed: relationship test (first attempt planted a syntax error and was discarded; rerun recorded here) |
| E5 | Part names compared without regard to case (F6) | `_member`'s case-folded match returns `None` | 1 failed: relationship test (`upper` case) |
| F1 | Hidden slide dropped (F10) | the `show` check to `if False:` | 1 failed: pptx and xlsx hidden test |
| F2 | Hidden shape dropped (F10) | `if hidden:` to `if False:` (comment kept; first attempt planted a syntax error and was discarded) | 1 failed: same |
| F3 | A hidden group's members not read (F10) | `continue` after `yield shape, True` removed | 1 failed: same |
| F4 | A hidden title shape gives no heading (F10) | `title = None` to `pass` | 1 failed: same |
| F5 | Only a hidden shape with text counts (F10) | `if _shape_has_text(shape):` to `if True:` | 1 failed: same |
| F6 | Only a hidden slide with text counts (F10) | `if _slide_has_text(slide):` to `if True:` | 1 failed: same |
| F7 | Very hidden sheet dropped (F10) | `if sheet.state == "veryHidden":` to `if False:` | 1 failed: same |
| G1 | An unlisted error from the xlsx open is not swallowed (changed test) | `cause = _damage_cause(exc) or "unlisted"` | 1 failed: `test_unlisted_library_error_is_not_swallowed__ING_103` |

Spec review F8 adds no code: the test asserts what the parser already does (it reads only
`word/document.xml`), and each fixture part is shown to hold its marker before the absence is
asserted.

**Changed existing test.** `test_unlisted_library_error_is_not_swallowed__ING_103` now patches
`openpyxl.reader.excel.ExcelReader.read_manifest` instead of `openpyxl.load_workbook`, because the
xlsx parser no longer calls `load_workbook`. Its clause (an unlisted library error keeps its type)
is unchanged: it fails on G1. The old test, taken from git, run against this batch's `office.py`:
`Failed: DID NOT RAISE Unexpected` (`1 failed`), as expected: it patched a function no longer
called.

## Error classes

The batch adds no new catch. `_read_xlsx` runs inside `_open`, so its library errors go through the
same allow-list as before (`malformed_xml`, `not_a_zip`, `missing_part`; any other error keeps its
type). The new refusal `table_too_large` is raised by the parser itself (fail the document); no
retry, pause or halt class. `_rels/.rels` that does not parse is `malformed_xml`, as the libraries
would refuse the package too (covered by the existing truncated-part test only for
`docProps/core.xml`; a truncated `_rels/.rels` is refused by `python-docx` before the parser's own
read matters for docx and pptx).

## Commands and results (Python 3.13.18)

- Red run on HEAD: above.
- `uv run pytest -n 0 -p no:randomly tests/ingest/parsers/test_office.py -q`: `52 passed` (slowest
  0.21 s, the existing pool-child test).
- `uv run pytest --suite pipeline -q`: `1287 passed in 32.90s`, exit 0 (other agents' files in the
  tree at that moment).
- `uv run pytest tests/ingest/parsers/test_office.py tests/docs/test_publishable.py -q`: `219
  passed`, exit 0; `tests/docs/test_publishable.py` was run again after this report was written
  (last section).
- `uv run ruff check` and `uv run ruff format --check` on the three files: clean.
- Planted faults: the table above.
- Not run: the whole-tree `uv run pytest`, `--serial`, and Python 3.12 (other agents work in the
  tree; the brief asks for the pipeline suite and the two files; the coordinator runs the rest).
  No test was marked `slow` or `serial`: every new test runs in under 0.1 s.

## Deviations and assumptions

1. **The xlsx parser no longer calls `load_workbook`.** `openpyxl`'s loader binds each sheet to a
   worksheet object and in doing so creates a cell for every position of each merged range
   (`_clean_merge_range`), each hyperlink range (`bind_hyperlinks`) and each comment reference
   (`read_worksheets`): the huge-merge, hyperlink and comment cases ran without bound on HEAD. The
   parser now runs the reader's own steps (`read_manifest`, `read_strings`, `read_workbook`,
   `apply_stylesheet`, `find_sheets`) and parses each sheet with `WorkSheetParser` into its stored
   cells; table parts are read with the SEC-091 `lxml` options. This uses `openpyxl` internals
   (`openpyxl.worksheet._reader.WorkSheetParser`, `Workbook._date_formats`,
   `_timedelta_formats`); `openpyxl` is pinned in `uv.lock` (3.1.5) and its version is part of the
   parser's version, so an upgrade is retested and marks documents stale. The review suggested
   `ws._cells` (also internal); that alone would not have stopped the load-time expansion. Values,
   dates and cached formula results are as before (all earlier tests pass unchanged).
2. **Hyperlink and comment ranges.** Not named by the review; found by reading `openpyxl`'s loader
   for the same form (a range expanded at load). Two bounded cases cover them.
3. **The limit's value and second use.** `MAX_TABLE_CELLS = 2**20` (1,048,576) `[CAL]`, a code
   constant. Measured on this machine: a 5 KB file stating 1,048,576 positions parses in 0.73 s, 27
   MB traced, 5.6 million characters of table text; at `2**22` the same file took 3.26 s, 108 MB
   and 22.5 million characters, so the lower value was chosen. A dense sheet costs about 430 bytes
   and 17 microseconds a stored cell (200,000 cells: 3.2 s, 87 MB), so a dense table at the limit
   is about 16 s and 0.45 GB. Besides rows x columns, the same constant bounds the positions the
   cells' spans (and an Excel table's clipped merges) cover counted with repeats: overlapping spans
   would otherwise make the serializer or the merge pass write far more positions than the table
   has. The review asked for one limit; this is that limit applied to the work the spans cause.
4. **What "stored extent" is.** A used range and a named table's far edges are clipped to the
   stored cells that hold text (a styled empty cell adds nothing); a named table keeps its first
   row and column. A named table whose last rows are empty now ends at its last row with text, and
   its `cell_range` is the clipped range. A named table with no text in its range takes no number,
   as before.
5. **Excel grids are sparse.** An Excel `TableGrid` now holds the stored cells and merge origins
   only; an empty position has no `TableCell` (the serializer writes it empty, as before; ING-140
   and `TableGrid` do not require a cell for every position). Word and PowerPoint grids are
   unchanged.
6. **`PARSER_REVISION` is now `"2"`** (was `"1"`): the parser's output changes for files with
   hidden content, content controls in tables, clipped ranges and core parts elsewhere, so stored
   documents become stale under ING-045.
7. **Hidden precedence** is the first level that states `w:vanish` (run, character style,
   paragraph style, table style, document defaults), as the existing code already did for the first
   three. ECMA-376's toggle-property rule for `w:vanish` across style levels (17.7.3) and a table
   style's conditional parts (`w:tblStylePr`) are not modelled. With no `w:tblStyle`, the default
   table style applies, as in Word.
8. **F10 counting.** One count per hidden shape, group, slide or very hidden sheet that held text;
   a hidden slide's title, shapes and notes count once together. A hidden title shape is a hidden
   shape (no heading). An empty hidden shape or slide is neither counted nor flagged.
9. **The watchdog in the bounded test.** The exit test's bounds (traced peak under 100 MB, under
   2 s) are enforced by a thread that interrupts the parse (`_thread.interrupt_main`, a temporary
   SIGINT handler raising a `BaseException` subclass) as soon as either is passed, and keeps doing
   so until the parse stops; the handler, `tracemalloc` state and the signal handler are restored
   and asserted. This keeps a regression from exhausting the machine or CI. The fixed parser takes
   milliseconds; the 2 s bound is the review's number, not a spec bound.
10. **Residual cost, unchanged:** finding the cells outside named tables and clipping each table is
    O(stored cells x named tables), as before this batch.

## Incident in a shared scratch directory

My first planted-fault run used `<scratchpad>/wt`, which already held another agent's scratch
worktree (at commit `02d5a29`, with Task 20's and FB-U15's files in it): `git worktree add` failed
silently and I copied this batch's three files into that worktree. A runaway fault run there (before
the watchdog raised a `BaseException`) reached 21 GB and was killed. I restored the three files in
that worktree to its own `HEAD` content (`git show HEAD:<path>`); its other changes were not
touched. The coordinator may want to tell the owner of that worktree. All recorded results come
from my own worktree, `<scratchpad>/fbu16a-mutants-wt`, since removed.

## Hand-offs

- **`parse_child.CHILD_CAUSES` needs `table_too_large`** (FB-U16b owns `parse_child.py`): until it
  is listed, the cause crosses the child boundary as `exception`.
- Task 23 replaces `_serialize`; `_Builder.table` checks the limits before serializing, so the
  checks stay valid for its serializer as long as it is called after them.
- Spec review F8's second half (PowerPoint modern threaded comments) has no fixture; the brief
  limited this batch to headers, footers and endnotes. The spec text should say "legacy comments"
  or a fixture should be added.

## Behaviour for the spec

Exact wording proposed for `docs/specs/03-ingestion.md` (not edited here):

- **ING-103, a new sentence at the end:** "An Office parser never walks a stated range position by
  position: a spreadsheet is read as the cells it stores (no merged, hyperlink or comment range is
  expanded), a used range and a named table's range are clipped to the stored cells that hold
  text, a merged range to its table, and a Word cell's `w:gridSpan` to the columns of the table's
  `w:tblGrid`. A table or used range of more than 1,048,576 positions (rows x columns) `[CAL]`, or
  whose cells' spans cover more positions than that counted with repeats, fails the document with
  `ING_PARSE_FAILED` and `detail.cause` `table_too_large`. The limit is a constant of the parser,
  not a setting."
- **Section 8.3, Word row:** add "A content control (`w:sdt`) and a custom XML element
  (`w:customXml`) are transparent: the paragraphs, tables, table rows, cells and cell content inside
  them are read in place."
- **ING-095, replacing "Word runs marked hidden":** "Word runs marked hidden (by the run, its
  character style, its paragraph style, in a table the table style, else the document defaults
  `w:docDefaults/w:rPrDefault`; the first of these that states `w:vanish` decides, so a run's
  `w:vanish w:val="0"` keeps it); PowerPoint shapes marked hidden (`hidden` on the shape's
  `p:cNvPr`; a hidden group with its members) and hidden slides (`show="0"`, with their notes);
  Excel sheets with `state="veryHidden"`. Ordinary hidden Excel sheets, hidden rows and hidden
  columns are read. Each dropped run, shape, slide or sheet that held text is counted once."
- **Section 10.1 (`embedded_created`, `embedded_modified`) and ING-170 (Office core title and
  creator):** "Office core properties are read from the part that the package relationship of type
  `.../metadata/core-properties` in `_rels/.rels` names, else from `docProps/core.xml`."
- **ING-333, after the Word list:** "Headers, footers and endnotes of Word files are other parts
  and are not read: a fixture holding each shows its text absent from the extracted text."
- **The `ING_PARSE_FAILED` causes** (wherever spec 03 lists `detail.cause` values, with U16-F12's
  native keys): add `table_too_large`.

Proposed `docs/changes.md` row for the spec-writer pass (number assigned then): "`docs/specs/03-
ingestion.md` (ING-095, ING-103, ING-170, ING-333, sections 8.3 and 10.1) | Office parsers: the
cell limit and `table_too_large`; content controls and custom XML transparent; Word hidden text
through the table style and the document defaults; PowerPoint hidden shapes and slides and Excel
very hidden sheets dropped and counted; the core part found by relationship; Word headers, footers
and endnotes not read | U16-F2, F3, F4, F6, F10 (owner's option A) (`docs/plans/reviews/m1-p2-u16.md`),
spec review F8 (`docs/specs/reviews/p2-ch111-115.md`); FB-U16a".

## Not completed

- Python 3.12, the serial pass and the whole-tree run (left to the coordinator, as above).
- The PowerPoint modern-comment fixture (hand-offs).
