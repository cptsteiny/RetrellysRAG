# M1 P2 fix batch FB-U16e: report

Task: FB-U16e, review unit U16 (Office parsers), from `docs/plans/reviews/m1-p2-u16.md`, "Re-review
of FB-U16d" (U16-T1 to T5) and "Audit of the re-review of FB-U16d" (owner, 2026-12-19: index each
part once, our own Excel row reader). Extra item from the coordinator: `blocks.superseded` at the
sites where `office.py` replaces a block (FB-U17c's output budget, commit 55890b6). Requirements:
ING-103, SEC-092 (intent), SEC-091, ING-095, ING-100, ING-110, DAT-003. Nothing committed. Python
3.13.18 locally; the task's files also run on 3.12.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | Charged streaming reader (`_events`, `_read_part`); every archive member counted before `python-docx` or `python-pptx` opens it (`_count_parts`); core properties and package relationships streamed; Word styles read once into records (`_Style`, `_Styles`); Word paragraphs, runs, tables, rows and cells read by charged walks of their own children; PowerPoint slides read once into shape records (`_PptxShape`, `_PptxTable`), notes parts once each; Excel read entirely by the parser (content types, workbook, relationships, shared strings, styles, worksheets, table parts), `openpyxl` kept only for pure functions of one value; a worksheet row of more than `MAX_ROW_CELLS` (16,384) cells refused; `blocks.superseded` at four sites; `PARSER_REVISION` "6"; docstring and the work limit's calibration restated |
| `tests/ingest/parsers/test_office.py` | The watchdog `_bounded` also bounds resident memory; the U16-T1/T2 probes run in a fresh child process (`_bounded_in_child`); new tests below; version test to "6"; the unlisted-error test patches `openpyxl.utils.cell.coordinate_to_tuple` instead of `ExcelReader.read_manifest` |
| `tests/ingest/parsers/test_office_work.py` | Rewritten scan: the counter receiver, the streaming reader, immutable fixed names, shadowing, literal ranges up to 64; a second scan refusing per-item library lookups; docstring limits rewritten (U16-T3) |

`office_builder.py`, `test_child_causes.py`, `blocks.py` and `parse_child.py`: not changed (no new
cause: a row past the column limit is the existing `document_too_large`).

## Mechanism

**The invariant** (owner, 2026-12-19): every step of a parse, inside the libraries too, is charged,
so work and memory are bounded by `MAX_DOCUMENT_WORK` whatever the file's shape.

| Where the work was | How it is charged now |
|---|---|
| `python-docx` / `python-pptx` building every XML part into a tree at open | `_count_parts`: each member streamed with `iterparse` (SEC-091 options), one step per element, comment and processing instruction, each element freed at its end; a package over the limit fails before `Document` or `Presentation` runs. A non-XML member stops at its first error |
| Parts the parser reads itself (core, `_rels/.rels`, every Excel part) | `_events` charges each element at its start and clears and unlinks it at its end: the tree held is the open elements |
| Word style lookups per paragraph, run, table (T1 a to c) | `_Styles.__init__` walks each style's children once into a `_Style` record (`basedOn`, name element, own `w:vanish`, `numId`, band sizes, conditional parts); chain, `vanish`, `numbered`, `table` and the display name resolved once per style and cached. `python-docx`'s strict `.val` getters run lazily on the record's elements, so a malformed value fails only when used, as before |
| Word paragraph, run, table properties (`p.style`, `run.font.hidden`, `run.text`, `find`) | One charged walk of the item's own children (`_firsts`, `_path` with `find`'s path semantics); `str(child)` keeps `python-docx`'s text of `w:t`, `w:tab`, `w:br`, `w:cr`, `w:noBreakHyphen`, `w:ptab` |
| PowerPoint title id per shape (T1 d), text frames, tables | `_shape_tree` reads each shape element once into a record (id from `./*[1]/p:cNvPr`, hidden from `./*/p:cNvPr`, placeholder from `./*[1]/p:nvPr/p:ph`, paragraphs, table, members); the title is the first record with placeholder index 0; a notes part is read once per part |
| `openpyxl`'s row builder and the elements it ignored (T2) | `_xlsx_sheet`: cells charged and freed as they arrive, a row's 16,385th cell refused; `<mergeCells>` and `<tableParts>` from their last occurrence, as `openpyxl` |

**`openpyxl`: replaced, not charged.** Its workbook, shared-strings and style readers build
objects per element (stdlib `ElementTree` elements kept after `clear`, `Serialisable` objects per
run) and one quadratic path was found by reading: `Stylesheet._expand_named_style` rebuilds the
`custom_formats` dict for every named style. Replacing them was simpler than charging them. Kept:
`from_excel`, `from_ISO8601`, `coordinate_to_tuple`, `range_boundaries`, `get_column_letter`,
`is_date_format`, `is_timedelta_format`, `builtin_format_code`, the two epochs; each date format is
classified once per format id and its characters charged.

**Stated limit.** One element is built whole before it is charged (a start tag with its
attributes, a text node up to libxml2's 10 MB limit): bounded by the part's size, not the counter.
`_count_parts` bounds the libraries' trees by the counter (about 130 bytes resident an element),
not by 100 MB: a 64 KB package of a million empty elements in one part still makes `python-docx`
build a 128 MB tree, after charging a million steps.

## Invariant cases

| Case | File | Outcome (fresh process, untraced) |
|---|---|---|
| `docx_table_style_cycle_with_many_children` (P 100,000, T 2,000) | 39,658 B | parses, 0.12 s |
| `docx_derived_styles_over_a_heavy_base` (P 100,000, N 300) | 42,229 B | 300 paragraphs, 0.12 s |
| `docx_paragraph_style_name_after_many_children` (P 300,000, N 6,000) | 60,608 B | 6,000 paragraphs, 0.35 s |
| `pptx_title_id_after_many_children` (P 250,000, S 10,000) | 60,844 B | the title, 0.32 s |
| `xlsx_row_of_a_million_empty_cells` | under 64 KB | `document_too_large` |
| `xlsx_row_of_four_million_empty_cells` (the review's file) | 231,074 B | `document_too_large`, 0.06 s |
| `xlsx_sheet_of_a_million_unknown_elements` | 61,564 B | parses, 0.58 s |

Every probe passes `check_zip` at the default limits. Real-shaped documents (one laptop, untraced,
the new counter): Excel 40,000 x 26, 10,440,178 steps, 6.7 s; Excel 50,000 x 26 (dropped over the
cell limit), 6,550,173 steps, 4.7 s; ten sheets of 5,000 x 10, 5,050,401 steps, 2.6 s; Word 3,000
paragraphs and 50 tables, 338,864 steps, 0.15 s; PowerPoint 200 slides, 150,601 steps, 0.11 s; 0.45
to 0.72 microseconds a step. The largest is about a sixth of `2**26`; the constant's comment says so.

## Items handed over

| Item | How met | Test |
|---|---|---|
| U16-T1 (a) to (d) | Style records and shape records read once | `test_office_parts_are_read_once_into_the_parsers_indexes__ING_103__SEC_092[docx_table_style_cycle_with_many_children, docx_derived_styles_over_a_heavy_base, docx_paragraph_style_name_after_many_children, pptx_title_id_after_many_children]` |
| U16-T2 | Own streaming reader, row cap | same test, `[xlsx_row_of_a_million_empty_cells, xlsx_row_of_four_million_empty_cells, xlsx_sheet_of_a_million_unknown_elements]` |
| Libraries' trees charged (invariant) | `_count_parts` | `test_office_parts_are_counted_before_a_library_builds_them__ING_103[docx, pptx]` |
| Resident memory measured | `_bounded` polls RSS; probes in a fresh process (RSS growth and a second, traced pass) | the probe test |
| U16-T3 | Docstring rewritten (no "linear in a part read once"; the rule the scans stand for named, with the probes as its tests); the four forms caught; limits listed with planted tests | `test_scan_finds_a_planted_uncharged_loop__ING_103[empty_display_grown_at_run_time, parameter_shadows_a_fixed_name, local_shadows_a_fixed_name, each_of_another_object, charge_of_another_object, self_charge_outside_the_counter, large_literal_range, another_function_of_events]`; `test_scan_known_limits__ING_103[charge_after_continue, charge_only_in_an_inner_loop]` added |
| Per-item lookup rule enforced | `lookups()`: `lxml` searches, `iterchildren(<filter>)`, `LIBRARY_LOOKUPS` names, library imports outside `LIBRARY_ENTRY_POINTS` | `test_office_module_makes_no_library_lookup_per_item__ING_103`, `test_lookup_scan_finds_a_planted_library_lookup__ING_103` (15 forms), `test_lookup_scan_accepts_the_parsers_own_reads__ING_103` (3), `test_lookup_scan_known_limits__ING_103` (4) |
| U16-T4 X1 | | `test_office_characters_are_charged_to_the_work_counter__ING_103` |
| U16-T4 X2 to X4 | `python-docx` is the test's oracle for style names | `test_docx_style_lookup_is_python_docx_s__ING_110` |
| U16-T4 X8 | | `test_xlsx_unknown_table_relationship_is_a_missing_part__ING_103` |
| U16-T4 X9 | `_Members.find` renamed `find_part` (the lookup scan refuses `.find(`) | `test_core_part_name_found_exactly_before_any_case_variant__DAT_003` |
| U16-T4 X15 | | `test_docx_basedon_cycle_stops_at_the_chain_limit__ING_103` |
| U16-T5 | Made fast, no marker: `docx_table_style_with_many_parts` now 0.49 to 0.54 s (`-n 0`), its fixture unchanged, so its red run at 65366a1 stands | `--durations` below |
| Extra: `blocks.superseded` | `_Builder.add`, `_Builder.vanished`, `_Builder.finish` (which now edits `self.blocks` in place), and a fourth site found: Word `_table` rebuilt every `TableCell` with its row span and header flag | `test_office_blocks_are_charged_once_as_they_are_built__ING_103[docx, xlsx]` |
| `PARSER_REVISION` | "6" | `test_office_parsers_declare_name_and_version_from_the_library__ING_100` |

## Red runs (step 1)

1. New tests against the unchanged parser (HEAD 8450290's `office.py`), `timeout 900 uv run pytest
   -p no:randomly -n 4 -q --tb=line -rf tests/ingest/parsers/test_office.py -k "read_once_into or
   counted_before or characters_are_charged or style_lookup_is or basedon_cycle or
   unknown_table_relationship or exactly_before"`: **9 failed, 5 passed**, exit 1 (the probes then
   ran in-process). Watchdog lines: Word cycle `peak=8755478 rss+=46039040 after 2.01 s`, derived
   styles and name `after 2.0x s`, PowerPoint title `after 2.05 s`; 1M row `rss+=110166016 after
   0.60 s`; 4M row `rss+=105857024 after 1.03 s`; unknown elements `rss+=113524736 after 0.74 s` (it
   passed in a serial run, where the worker reused freed memory: the reason the probes moved to a
   fresh process); counted-before docx `assert ['Document'] == []`, pptx `DID NOT RAISE RagError`.
   The five fault tests passed (guards; each shown by a fault below).
2. The final probe runner against HEAD 67d4cb6's `office.py` in the scratch worktree (`-k
   "read_once_into or counted_before or charged_once_as"`): **11 failed**: the three Excel probes
   `overrun ... 'rss': 114147328 / 107593728 / 106954752`; the four Word/PowerPoint probes
   `'seconds': 2.006 / 2.58 / 2.006 / 2.005`; counted-before `['Document'] == []` and `DID NOT
   RAISE`; charged-once docx and xlsx `RagError` (`answer_too_large`) at `blocks.py:276`.
3. Scan against the unchanged parser: **2 failed, 57 passed**: `assert [(689,
   '_LOOK_BITS.items()')] == []` (a dict is no longer a fixed collection) and the lookup test (85
   lookups: `.find(` and `.iter(` calls, `.style`, `.pPr`, `.font`, `.name_val`, `.shape_id`,
   `.cells`, `.text_frame`, `from docx.text.paragraph import Paragraph`, ...).
4. The charged-once test before `superseded` was used: **2 failed** (docx at the Word cell rebuild,
   xlsx in `_parse_xlsx`), `RagError` `ING_PARSE_FAILED`.

## Guards and planted faults

Scratch worktree `<scratchpad>/fb-u16e-wt` at HEAD 67d4cb6 with my three files copied in; each fault
applied alone and restored, run with `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> .venv/bin/
python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --tb=line <tests>`; the import was
checked to come from the worktree; baseline `181 passed`. Every fault fails (exit 1). Worktree
removed.

| # | Guard (fault) | Test | Result |
|---|---|---|---|
| X1 | `_Work.chars` charges 0 | characters test | 1 failed: `DID NOT RAISE RagError` |
| X2 | lookup drops the type check | style lookup test | 1 failed: `('heading', ...)` for the character style id |
| X3 | first `w:default` (`setdefault`) | style lookup test | 1 failed: `NO-STYLE` a paragraph |
| X4 | last style of an id | style lookup test | 1 failed: level 3 for level 1 |
| X8 | `sheet_rels.get(table_id)[1]` | unknown table relationship | 1 failed: `TypeError` (unlisted) |
| X9 | case-folded name first | exact core part | 1 failed: `'FOLDED-PART' == 'EXACT-PART'` |
| X15 | chain cap removed | `basedOn` cycle | 1 failed: `document_too_large` at the lowered limit |
| P1 | `_count_parts` not called | counted-before | 2 failed: `['Document'] == []` |
| P2 | `_events` charges nothing | counted-before | 2 failed |
| P3 | `_events` frees nothing | unknown-elements probe | 1 failed: `'rss': 106430464` overrun |
| P4 | row cap off | 1M and 4M row probes | 2 failed (a `ParseResult` for `document_too_large`; time) |
| S1 | `add` uses `dataclasses.replace` | charged-once | 2 failed, `answer_too_large` (confirmed by cause) |
| S2 | `vanished` uses `replace` | charged-once | 2 failed |
| S3 | `finish` uses `replace` | charged-once | 2 failed (cause checked: `answer_too_large` both) |
| S4 | Word cells rebuilt with `replace` | charged-once | 1 failed (docx), 1 passed (xlsx has no such site) |
| L1 | `_firsts` loop without `work.each` | loop scan | 1 failed: `(721, 'paren...rchildren()')` |
| L2 | `_look` through `tbl.find(...)` | lookup scan | 1 failed: `(818, '.find(')` |
| L3 | styles through `iterchildren(_w("style"))` | lookup scan | 1 failed: `.iterchildren(<filter>)` |
| V1 | revision "5" | version test | 1 failed: `'5+1.2.0' == '6+1.2.0'` |
| E1 | `_open` maps an unlisted error to `malformed_xml` | unlisted-error test | 1 failed (fails at the docx file first: the three patches share the one classifier) |

The rewritten scan keeps the old scan's clauses (every loop charged: L1; the planted-form tests of
FB-U16d kept except `fixed_items`, which is now refused on purpose, and `library_call`, which moved
from a loop-scan limit to the lookup scan's `lxml_find`). HEAD's scan file itself fails on the new
`office.py` (it does not know the streaming reader), so it was not run against L1.

The probes' power on T1 and T2 is their red runs (1, 2 above): no one-line change brings back the
per-item scans the records removed.

Error classes: no new boundary. A row past `MAX_ROW_CELLS` is `document_too_large` (fail the
document, not retried, already on `CHILD_CAUSES`); a malformed part read by the parser is
`malformed_xml` (core, relationships via `_read_part`; Excel parts inside `_open` via
`_damage_cause`); a missing Excel part is `KeyError`, `missing_part`; "no workbook part" raises
`OSError` as `openpyxl` did (unlisted, crosses as `exception`).

## Output differences

None on honest documents. Differential check (scratch script, removed with the scratchpad):
HEAD's `office.py` against the new one on documents generated by the three libraries with random
content (Excel: strings, integers, floats, booleans, dates, times, datetimes, durations, custom
date and duration formats, 1904 dates, merges, named tables, hidden and very hidden sheets; Word:
headings, list, caption and title styles, hidden runs and a hidden character style, tabs, breaks,
table styles, merges, nested tables; PowerPoint: titles, placeholders, text boxes with line
breaks, tables with merges and first-row flags, groups, hidden groups, notes, hidden slides), each
parsed with tables on and off, `to_json` compared: seed 1, 180 documents; seed 2, 600; seed 3 (after
`superseded`), 300: **0 differences** in 2,160 runs. Seven hand-written sheet cases (inline strings
with runs and `rPh`, cells and rows without `r`, `t="e"`, `"b"`, `"d"`, `s=""`, `1E3`, two `<v>`,
comments and a processing instruction in a row, a formula with a cached value, `r="5.0"`, a `<v>`
inside an unknown child, two `<is>`): all the same.

Differences on malformed files (read from the code, not all probed): Excel accepts a sheet `state`
outside the schema, a sheet with no `name`, and an `rPh` with no `sb` (`openpyxl` raised, crossing
as `exception`); a relationships part `openpyxl` dropped whole on a `TypeError` is read; parts are
read in a different order, so which damage is reported first can differ; a row past 16,384 cells
fails. PowerPoint: a run with no `a:t` reads as empty, a title placeholder that is not a `p:sp`
gives no title text, a table graphic frame with no `a:tbl` is no table, a slide with no
`p:cSld/p:spTree` has no shapes, an `xsd:boolean` outside the schema reads as false, a comment in
`a:pPr` is skipped (each raised in `python-pptx` or the old code). Word: none expected (the strict
`.val` getters stay).

## Commands and results

- `uv run ruff check` on the three files: `All checks passed!`, exit 0.
- `uv run ruff format --check` on the three files: `3 files already formatted`, exit 0.
- `timeout 900 uv run pytest -p no:randomly -n 4 -q tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py tests/ingest/test_child_causes.py`: 196 passed.
- `timeout 1200 uv run pytest -q --suite pipeline`: 1697 passed, exit 0.
- `timeout 1200 uv run --isolated --python 3.12 pytest -q` on the same three test files: 196 passed, exit 0.
- `uv run pytest -q --serial` on the office files: 181 deselected (no serial test).
- The probes three times at `-n 8`: 7 passed each (4.4 to 4.5 s).
- `--durations` (`-n 0`): probes 0.4 to 3.8 s (marked `slow`: each starts a process); every unmarked
  test under 0.7 s.
- `timeout 300 uv run pytest tests/docs/test_publishable.py -n 0 -q`: 167 passed (run after this
  report was written).
- Full `uv run pytest` and `--serial` over the tree: not run; other batches work in parallel.

## Deviations and assumptions

1. **The probes run in a fresh process, and the 2 s bound is on an untraced pass.** The brief: "each
   under a 2 s and 100 MB bound measuring process RSS as well as tracemalloc". `tracemalloc`
   slows every Python allocation: raw `iterparse` of a million elements takes 0.33 s untraced and
   1.8 s traced on this laptop, so no million-element probe fits 2 s traced. The child parses once
   untraced (time and resident growth from a known start, both bounded) and once traced (traced
   peak bounded at 100 MB, time at 40 s). Resident memory in a fresh process holds the traced memory
   too. In-process, a worker's freed memory hid the 1M-unknown-element regression.
2. **T1 (c) and (d) are sized under 64 KB** (300,000 and 250,000 children), as the review's exit test
   says, not the 115 KB and 126 KB million-child files the brief names by time. A part of a million
   elements makes `python-docx` or `python-pptx` build a 128 MB tree when it opens the package; that
   is charged (`_count_parts`) but stays over 100 MB resident.
3. **`openpyxl` replaced for all reading**, not only rows (the brief allows either; stated above).
4. **A row past 16,384 cells is `document_too_large`**, not a dropped table: the review offered both;
   the row is beyond Excel's own limit, and a new cause would need `CHILD_CAUSES` (not mine).
5. **`_count_parts` was added** beyond the probes: the invariant names the libraries' own work, and
   their tree build was uncharged. It adds about two steps an element of the package; work counts
   in limit tests changed (python-docx's template costs about 26,500 steps).
6. **Unlisted-error test**: its `xlsx` patch moved to `openpyxl.utils.cell.coordinate_to_tuple`,
   called inside the classified call; `ExcelReader` is no longer used.
7. **Scan rules narrowed**: a module-level name is fixed only when bound to a non-empty tuple or a
   `frozenset` of a display (`_LOOK_BITS` became a tuple of pairs); receivers of `each` and `charge`
   must be the counter; `range` literals above 64 are refused; the streaming reader is a named
   charged form (`CHARGING_READERS`). Names that clashed with `LIBRARY_LOOKUPS` were renamed in
   `office.py` (`_Core.doc_title`, `_Builder.table_count`, `_Sheet.named`, `vanish` methods).
8. **A fourth `superseded` site** (Word cells) was found by the new test; the coordinator named three.
9. **Calibration comment** of `MAX_DOCUMENT_WORK` restated with this batch's untraced measurements
   (the old figures were traced).
10. The in-process `_bounded` now also bounds resident growth for the existing bounded and work
    cases (all still pass).

## Draft spec 03 wording (for the spec pass; spec text not edited)

- **Parse limits, One Office document**, replace the work sentence with: "Its work is held to
  `MAX_DOCUMENT_WORK` steps (67,108,864 `[CAL]`), every step of the parse charged, inside the
  libraries too: each element of every XML part is charged as it is read (before `python-docx` or
  `python-pptx` builds the package, and as the parser streams every part it reads itself, freeing
  each element once it ends); each part is read once into the parser's own records (Word's styles,
  a slide's shapes, a notes part), and no library lookup runs per paragraph, run, table or shape;
  every loop charges a step before each item, and a step for every 64 characters it scans or
  copies. A worksheet row of more than 16,384 cells (`MAX_ROW_CELLS` `[LIT]`, Excel's columns) is
  refused. A document over a limit fails `ING_PARSE_FAILED`, cause `document_too_large`."
- **Parser libraries**: "The Excel parser reads its parts itself; `openpyxl` supplies pure functions
  of one value (date serials, number formats, cell addresses) and its version to the parser's."

Proposed CH row (no plan, spec or kickoff text was edited, so none is needed for this batch's files;
for the spec pass): `docs/specs/03-ingestion.md` | Parse limits: every step charged, parts read once
into the parser's records, the row limit; Excel read without `openpyxl`'s reader | U16-T1, U16-T2
(owner, 2026-12-19, `docs/plans/reviews/m1-p2-u16.md`), FB-U16e.

## Not done

- Full parallel and `--serial` runs of the whole tree: other batches in flight; own suites and the
  pipeline suite only.
- Spec text: not mine; wording drafted above.
