# M1 P2 fix batch FB-U16f: report

Task: FB-U16f, review unit U16 (Office parsers), from `docs/plans/reviews/m1-p2-u16.md`, "Re-review
of FB-U16e" (U16-V1 to V9) and "Audit of the re-review of FB-U16e" (its decisions and its
four-point invariant; owner, 2026-12-19, V4 option (b)). Requirements: ING-103, SEC-092 (intent),
SEC-091, ING-333, ING-147, ING-100. Nothing committed. Python 3.13.18 locally; the changed test
files also run on 3.12.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | `MAX_LIBRARY_NODES`, `MAX_PACKAGE_PARTS`, `MAX_RELATIONSHIPS`, `MAX_FORMAT_CODE` (`[CAL]`, below); `_count_parts` caps members, counts nodes (attributes included) and relationships, refuses a repeated relationship `Id`; `_xlsx_date_styles` leaves a code over the bound unclassified and charges a classified code a step per character; `_Rel` records built once in `_xlsx_rels` (chartsheet flag, target, presence, one object per part name), read by every `<sheet>` and `<tablePart>` entry; `_node_text` keeps the text after an unexpanded entity reference in Excel `<t>` and `<v>`; `_xlsx_value` charges the characters of a cell's own address and value; `PARSER_REVISION` "7"; module docstring |
| `tests/ingest/parsers/test_office.py` | New section "FB-U16f" (tests below); version test to "7" |
| `tests/ingest/parsers/test_office_work.py` | Loop scan: a display with a starred item or `**` is not fixed (in a loop and in a module-level name), `charge` with a literal below 1 does not charge, a charge inside a comprehension does not charge the loop around it; lookup scan: `itertext`, `iterwalk`, `getchildren`, `index` added; docstring lists the exact walks and three new limits; planted tests for each |

Not changed: `tests/support/office_builder.py`, `parse_child.py` and its cause list (no new
cause), and every file the brief names as another agent's.

## Items handed over (audit decisions)

| Item | How met | Test |
|---|---|---|
| U16-V1 | A code longer than `MAX_FORMAT_CODE` (255) is neither a date nor a duration and never reaches `openpyxl`; a classified code is charged one step per character (the check may rescan it once per character) | `test_office_library_work_is_bounded_by_its_charge__ING_103__SEC_092[xlsx_long_number_format_code]`, `test_xlsx_number_format_code_over_the_bound_is_not_classified__ING_103`, `test_xlsx_number_format_code_is_charged_for_each_character__ING_103` |
| U16-V2 | Each relationship resolved once in `_xlsx_rels` into `_Rel`; the type searched and charged once; the part name normalized once, one object per name (`names.setdefault`), so a part already read is found with no name compared; table parts the same | `...[xlsx_sheet_entries_naming_a_long_relationship_type]`, `...[xlsx_sheet_entries_naming_a_long_part_name]`, `test_xlsx_relationship_type_is_charged_once__ING_103`, `test_xlsx_part_already_read_is_found_without_comparing_names__ING_103`, `test_xlsx_sheet_relationship_resolved_once_still_skips_and_reads__ING_147` |
| U16-V3 | In `_count_parts`, before `Document` or `Presentation`: members over `MAX_PACKAGE_PARTS` and relationships over `MAX_RELATIONSHIPS` fail `document_too_large`; a relationships member stating one `Id` twice fails `malformed_xml` | `...[docx_relationships_to_many_parts]`, `...[docx_one_relationship_id_repeated]`, `test_office_package_caps_are_counted_before_a_library_opens_it__ING_103[members-*, relationships-*]`, `test_office_repeated_relationship_id_is_refused_before_the_library__ING_103[docx, pptx]` |
| U16-V4 | Owner's option (b): every node of every XML member (elements, comments, PIs and attributes) counted in `_count_parts` against `MAX_LIBRARY_NODES` (750,000); over it `document_too_large` before a tree is built | `...[docx_million_empty_elements]`, `...[pptx_million_empty_elements]` (the audit's exit tests, files 122 KB and 112 KB), `...[docx_elements_of_many_attributes]`, `test_office_package_caps_...[nodes_an_element-*, nodes_an_attribute-*]` |
| U16-V5 | One committed test per behaviour, the library as oracle where it reads the case | `test_xlsx_shared_string_runs_and_escapes_as_openpyxl_reads_them__ING_333` (F18, F20), `test_xlsx_rows_and_cells_without_an_address__ING_333` (F16, F17), `test_xlsx_dates_counted_from_1904__ING_333` (F19), `test_docx_run_tab_and_a_paragraph_s_own_numbering__ING_333` (W1, W9), `test_pptx_field_text_is_read__ING_333` (W11) |
| U16-V6 | Both guards tested | `test_office_parts_after_a_binary_member_are_counted__ING_103` (F1), `test_comments_and_processing_instructions_are_charged__ING_103` (F12) |
| U16-V7 | Starred and `**` displays, `charge(0)`, a charge in a comprehension refused; four walks added; docstring corrected; nested literal ranges, `len(el)` and `el[i]` listed as limits | `test_scan_finds_a_planted_uncharged_loop__ING_103[starred_item_in_a_display, starred_item_in_a_fixed_name, dict_unpacking_in_a_display, charge_of_zero, charge_in_a_comprehension_over_nothing]`, `test_lookup_scan_finds_a_planted_library_lookup__ING_103[lxml_itertext, lxml_iterwalk, lxml_getchildren, lxml_index]`, `test_scan_known_limits__ING_103[nested_literal_ranges]`, `test_lookup_scan_known_limits__ING_103[length_of_an_element, child_by_position]` |
| U16-V8 | Boundary pinned | `test_xlsx_row_of_every_column_is_read_and_one_more_refused__ING_103` (F3) |
| U16-V9 | Entity expansion stays refused; the text after each reference is kept, the reference reads as nothing (`x&e;y` gives `xy`) | `test_xlsx_text_after_an_unexpanded_entity_is_kept__SEC_091` |
| `PARSER_REVISION` | "6" to "7": output changes (V9 text, V1 codes over 255 no longer dates) and failure behaviour changes (V3, V4) | `test_office_parsers_declare_name_and_version_from_the_library__ING_100` |

The invariant's four points: (1) every library step named is bounded by a charge (format check:
bound plus per-character charge; loader: caps; relationship lookups: once per relationship); (2)
memory bounded before a library builds a tree (node budget, member and relationship caps); (3) V5's
behaviours each have a test; (4) every guard and cap fails a test when removed alone (table below),
and the scans catch the forms they claim.

## Red runs (step 1)

All in a scratch worktree at HEAD (`<scratchpad>/fb-u16f-wt`, `git worktree add --detach`), HEAD's
`office.py` with the new test files copied in, `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 4 -q --tb=line -rf <files> -k
<new tests>`.

1. First pass, 42 selected: **30 failed, 12 passed**. Behaviour failures: probes
   `docx_million_empty_elements` `overrun ... 'rss': 107823104`, `pptx_million_empty_elements`
   `'rss': 116178944`, `docx_elements_of_many_attributes` `'rss': 109920256`, the long type
   `'seconds': 2.005`, the long format code `TimeoutExpired ... after 60 seconds`; entity test
   `['S', '| x |\n| p |'] == ['S', '| xy |\n| pqr |']`; charge test `(788 - 488) >= 25000`; the
   repeated-Id tests and `relationships-*`, `nodes_*` caps tests (`AttributeError` on the new
   constants: API-only, their behaviour red is the probes and faults below); nine scan tests
   (`uncharged(...)` and `lookups(...)` empty for the planted forms). The 12 that passed are the
   ones written for behaviour HEAD already had (V5's seven readers, F1, F12, V8, the resolve-once
   test) and the three new known-limit cases; their power is the planted faults below. Three
   fixture faults this pass showed (a comment file refused by SEC-092's ratio, a docx probe over
   128 KB, two long-part-name probes too small) were fixed and the cases re-run.
2. Second pass after the fixture fixes, 9 selected: **9 failed**:
   `xlsx_sheet_entries_naming_a_long_part_name` `overrun ... 'seconds': 2.011`;
   `docx_one_relationship_id_repeated` `'rss': 105414656`; `docx_relationships_to_many_parts`
   `AssertionError: ParseResult(blocks=() ...)` (HEAD parses it: 0.12 s and 28 MB, under the
   watchdog; the cost at scale is in the measurements); repeated-Id `[docx]`, `[pptx]` `DID NOT
   RAISE RagError`; charge test, entity test as above; format-code bound `AttributeError`, then
   with the constant written as 255: `['S', '| 2023-03-15 |'] == ['S', '| 45000 |']`.
3. Added later, each run at HEAD: `test_xlsx_relationship_type_is_charged_once__ING_103` `assert
   (640000 // 64) <= (2191 - 2190)`; `test_xlsx_cell_value_is_charged_for_its_characters__ING_103`
   `assert (1177 - 1176) >= 10000`; `test_xlsx_part_already_read_is_found_without_comparing_names__ING_103`
   `assert 1000 < 10`.

## Guards and planted faults

Same worktree, my three files copied in; baseline `225 passed` (`test_office.py`,
`test_office_work.py`), the import checked to come from the worktree. Each fault applied alone to
`office.py` by a script and restored; command `pytest -p no:randomly -p no:cacheprovider -n 4 -q
--tb=line -rf <both files> -k <expr>`. Every fault fails (exit 1). Worktree removed.

| # | Guard (fault) | `-k` | Result |
|---|---|---|---|
| B1 | format bound removed (`if False:`) | `format_code or long_number_format` | 2 failed: bound test `'| 2023-03-15 |' == '| 45000 |'`; probe (60 s timeout) |
| B2 | format bound `>=` | `format_code` | 2 failed: `'| 45000 |' == '| 2023-03-15 |'` |
| B3 | classified code charged per 64 (`work.chars`) | `format_code` | 1 failed: `(793 - 493) >= 25000` |
| R1 | part names not one object (`part=part`) | `long_part_name or resolved_once or without_comparing` | 1 failed: `assert 500 < 10` (the probe alone survived it: a 60,000-character `memcmp` per entry is about 6 µs, so the counting test was added) |
| R2 | chartsheet flag off | `resolved_once` | 1 failed: `['CHART', ...] == ['SAME', ...]` |
| R3 | missing member read (`present=True`) | `resolved_once` | 1 failed: `RagError` (missing_part) |
| R4 | relationship type not charged | `type_is_charged_once` | 1 failed: `(640000 // 64) <= (2201 - 2200)` |
| R5 | cell value not charged | `value_is_charged` | 1 failed: `(1189 - 1188) >= 10000` |
| C1 | member cap removed | `package_caps` | 2 failed `[members-docx, members-pptx]`: `DID NOT RAISE` |
| C2 | member cap `>=` | `package_caps` | 2 failed: at the cap refused |
| C3 | relationship cap removed | `package_caps or relationships_to_many` | 3 failed (both caps cases, the probe) |
| C4 | relationship cap `>=` | `package_caps` | 2 failed |
| C5 | repeated `Id` accepted | `repeated or one_relationship_id` | 3 failed (docx, pptx, the probe) |
| C6 | node budget removed | `package_caps or million_empty or many_attributes` | 7 failed (four caps cases, three probes) |
| C7 | attributes not counted (`nodes += 0`) | `package_caps or many_attributes` | 5 failed (both attribute cases, the attribute probe, and the element cases, whose counts include attributes) |
| C8 | node budget `>=` | `package_caps` | 4 failed |
| F1 | `continue` to `break` (V6) | `after_a_binary or counted_before` | 4 failed, `test_office_parts_after_a_binary_member_are_counted__ING_103` among them: `DID NOT RAISE` |
| F12 | `event == "start"` charges (V6) | `processing_instructions` | 1 failed: `DID NOT RAISE` |
| F3 | row cap `>=` (V8) | `every_column` | 1 failed: the 16,384-cell row refused |
| F16 | row with no `r` keeps the row before | `without_an_address` | 1 failed: `'A2:C2' == 'A2:C3'` |
| F17 | cell with no `r` keeps the column before | `without_an_address` | 1 failed: `ValueError: Invalid column index 0` |
| F18 | rich string runs dropped | `shared_string_runs` | 1 failed |
| F19 | `date1904` only for `"true"` | `1904` | 1 failed: `'| 2015-12-31 |' == '| 2020-01-01 |'` |
| F20 | `_x005F_` kept | `shared_string_runs` | 1 failed |
| W1 | run `w:tab` dropped | `run_tab` | 1 failed |
| W9 | paragraph's own `w:numPr` ignored | `run_tab` | 1 failed: `paragraph` for `list_item` |
| W11 | `a:fld` dropped | `field_text` | 1 failed: `['Slide'] == ['Slide 7']` |
| E2 | `_node_text` returns `element.text` | `unexpanded_entity` | 1 failed: `'| x |\n| p |'` |
| E3 | entity tail filter off | `unexpanded_entity` | 1 failed |
| V1 | revision "6" | `declare_name_and_version` | 1 failed: `'6+1.2.0' == '7+1.2.0'` |

The scans' changes are shown by the planted-form tests (red run 1: nine failed at HEAD's scan, all
pass now), and the real module still passes both scans.

No one-line fault brings back the per-entry scan of a relationship's type (the record no longer
holds the type); its power is red run 2 (`'seconds': 2.005` at HEAD) and R4.

Error classes: no new boundary. New refusals cross as existing causes on `CHILD_CAUSES`:
`document_too_large` (member, relationship and node caps: fail the document, not retried) and
`malformed_xml` (a repeated relationship `Id`: a damaged package, fail the document).
`tests/ingest/test_child_causes.py` passes.

## Measurements

One laptop, each file parsed once in a fresh process after a warm-up parse of a small file of the
format; time of the parse, resident growth polled every 5 ms, the work counter's steps. Before =
HEAD's `office.py` (scratch worktree), after = the working tree. Untraced.

| File (bytes) | Before | After |
|---|---|---|
| V1 code of 300,000 `[` (9,077) | 17.5 s, 1 MB | 0.001 s, 204 steps |
| V1 code of 1,000,000 `[` (20,410), the probe | over 60 s (the probe's timeout) | 0.003 s, 4 MB, 204 steps |
| V2 type 3,000,000 x 20,000 entries (82,199) | 11.3 s, 16 MB | 0.042 s, 16 MB, 87,079 steps |
| V2 type 2,000,000 x 16,000, the probe (62,760) | 6.0 s, 11 MB | 0.033 s, 11 MB |
| V2 part name 60,000 x 20,000 (160,481) | 1.2 s | 0.036 s |
| V2 part name 60,000 x 60,000, the probe (226,356) | 3.8 s | 0.10 s |
| V3 5,000 parts, 1,000,000 rels one `Id` (1,186,394; the review's file) | 18.6 s, 1,160 MB | 0.015 s, 3 MB, `malformed_xml` |
| V3 1,000 parts, 200,000 distinct `Id`s (656,490) | 1.8 s, 281 MB | 0.023 s, 3 MB, `document_too_large` |
| V3 300 parts, 200,000 one `Id` (195,072) | 0.7 s, 227 MB | 0.002 s, `malformed_xml` |
| V3 probe, 300 parts, 22,000 distinct (124,282) | 0.12 s, 28 MB | 0.021 s, 4 MB, `document_too_large` |
| V3 probe, 300 parts, 90,000 one `Id` (124,244) | (at 100,000: 0.43 s, 136 MB) | 0.002 s, `malformed_xml` |
| V3 at both caps: 9,997 members, 19,993 rels (1,110,801) | | 1.27 s, 34 MB, parses |
| V4 docx 1,000,000 empty elements (122,432) | 0.79 s, 135 MB | 0.36 s, 1.6 MB, `document_too_large` |
| V4 pptx 1,000,000 empty elements (112,485) | 0.43 s, 135 MB | 0.36 s, 1.8 MB, `document_too_large` |
| V4 docx 250,000 elements of three attributes (111,405) | 0.31 s, 213 MB | 0.13 s, 1.5 MB, `document_too_large` |

Honest documents (same outputs before and after; the same steps for Word and PowerPoint, Excel
+12):

| File (bytes) | Nodes (elements + attributes) | Before | After |
|---|---|---|---|
| Word 3,000 paragraphs, 50 tables (49,668) | 43,889 + 37,385 | 0.085 s, 9.5 MB | 0.089 s, 9.4 MB |
| Word 3,000 paragraphs of four formatted runs (87,266) | 121,889 + 100,385 | 0.19 s, 39 MB | 0.21 s, 39 MB |
| Word 12,000 such paragraphs, about 400 pages (238,005) | 431,639 + 315,635 = 747,274 | 0.71 s, 159 MB | 0.76 s, 159 MB |
| PowerPoint 200 slides with notes (407,321; 839 members, 1,035 rels) | 24,707 + 14,365 | 0.067 s, 9 MB | 0.069 s, 9 MB |
| Excel 40,000 x 26 (5,009,557) | | 6.4 to 7.6 s (four runs), 503 MB | 6.8 to 7.9 s (four runs), 503 MB |
| Excel ten sheets of 5,000 x 10 (2,282,459) | | 2.6 to 3.2 s, 184 MB | 2.8 to 3.0 s, 184 MB |

The Excel times overlap run to run (other agents shared the machine); after moving
`_node_text`'s check to one `next(iter(element), None)` for a leaf, I cannot separate a
difference from the noise. A first version that imported `lxml` and walked the children of every
value cost about 8 % and was replaced.

Library costs measured for the constants: `python-docx` opening a million empty elements, 133 MB;
250,000 elements of three attributes (a million nodes), 208 MB, so about 130 bytes an element
and 230 an attribute; opening the 12,000-paragraph file alone, 142 MB. Its loader at P members and
R relationships: P 10,000 R 30,000, 2.27 s and 46 MB; P 10,000 R 50,000, 3.53 s and 62 MB; P 4,000
R 30,000, 0.85 s; P 4,000 R 50,000, 1.35 s; about 7.5 ns a relationship-part pair. `openpyxl`'s
`is_date_format` plus `is_timedelta_format` per code (worst of five patterns): 255 characters 25
µs (100 ns a character), 1,024 characters 249 µs, 4,096 characters 3.5 ms.

## The `[CAL]` values

| Constant | Value | Reason |
|---|---|---|
| `MAX_LIBRARY_NODES` | 750,000 | The owner's figure. Counting attributes (deviation 1), it keeps an opened package near 100 MB (all elements) and under about 170 MB (all attributes). Honest: a 400-page formatted Word file is 747,000 nodes and passes; a 200-slide deck 39,000. A Word document authored in Word carries more attributes a run (revision ids), so it reaches the budget at fewer pages, by estimate about 300 |
| `MAX_PACKAGE_PARTS` | 10,000 | A 200-slide deck has 839 members; a deck reaches the cap at about 2,000 slides (about four members a slide, more with pictures). Each member costs about 90 bytes of zip directory, so a file under 128 KB holds at most about 1,300 |
| `MAX_RELATIONSHIPS` | 20,000 | With the member cap, `python-docx`'s quadratic loader costs at most about 1.3 s and 34 MB (measured 1.27 s at 9,997 x 19,993, from 1.1 MB); a 200-slide deck states 1,035 |
| `MAX_FORMAT_CODE` | 255 | Real codes run to tens of characters (the longest of `openpyxl`'s built-ins is 55). At 255 the worst check costs 25 µs, which the per-character charge (255 steps) covers at about 0.1 µs a step, below the measured 0.45 to 0.72 µs a step. Excel's own limit on a code's length was looked for and not found in Microsoft's documentation, so the value stays `[CAL]`, not `[LIT]` |

## Commands and results

- `uv run ruff check` on the three files: `All checks passed!`, exit 0.
- `uv run ruff format --check` on the three files: `3 files already formatted`, exit 0.
- `timeout 900 uv run pytest -n 0 -q -p no:randomly --durations=15 tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py tests/ingest/test_child_causes.py`: `241 passed in 26.70s`; every test over 1 s is a probe marked `slow` (each starts a process; the new probes 0.3 to 2.5 s); the slowest unmarked test 0.77 s.
- `timeout 1200 uv run --isolated --python 3.12 pytest -q` on the same three files: `241 passed in 7.14s`.
- `timeout 1500 uv run pytest -q --suite pipeline`: `1 failed, 1808 passed in 38.33s`. The failure is `tests/ingest/parsers/test_code.py::test_large_code_file_parses_within_the_answer_bound__ING_103` (`RagError` from `parse_pool.py:803`, `document_too_large` on `kind == "memory"`). It fails alone too; it does not touch the Office parser, and `parse_pool.py`, `parse_child.py`, `parsers/code.py` and `test_code.py` are being edited by other agents. Not mine; not fixed.
- `uv run pytest --collect-only -q` on the two Office files: 226 tests.
- `--serial`: no serial test in my files. The full tree's parallel and serial runs were not done: other agents work in the same tree; my own suites and the pipeline suite only.
- `timeout 300 uv run pytest tests/docs/test_publishable.py -n 0 -q`: `167 passed`, run after this report was written.

## Deviations and assumptions

1. **Attributes count against the budget.** The owner chose "a separate `[CAL]` element budget
   (about 750,000)". An attribute costs `python-docx` about 230 bytes against an element's 130, and
   an element budget alone leaves 213 MB from a 111 KB file (250,000 elements of three
   attributes); the audit's invariant 2 ("memory is bounded before any library builds a tree")
   needs them counted. So the budget counts nodes: elements, comments, processing instructions and
   attributes. Consequence for honest files: a Word document reaches it at about 400 formatted
   pages (python-docx's output), fewer from Word itself. The owner may want this figure.
2. **A repeated relationship `Id` is `malformed_xml`, not `document_too_large`.** The review's
   option (a) put both under one refusal; the audit names no cause. `Id` is an `xsd:ID` in the
   OPC relationships schema, so two equal ones make the part invalid XML for its schema, and the
   file is damaged, not large. The caps alone already bound the review's file; the refusal follows
   the audit.
3. **`MAX_FORMAT_CODE` is 255, not the review's 1,024, and a classified code is also charged a
   step a character.** At 1,024 the worst check costs 249 µs, and a 64 KB file of such codes
   would take about 1.6 s; the review asked that the bound be measured.
4. **V6 F1 has its own test** (`test_office_parts_after_a_binary_member_are_counted__ING_103`,
   both formats) rather than an extension of the counted-before test; that test is unchanged.
5. **V7: nested literal ranges, `len(el)` and `el[i]` are listed as limits with planted tests, not
   refused** (the review allowed either). A charge inside a comprehension no longer counts for the
   loop around it; `office.py` relied on none.
6. **No PowerPoint long-part-name probe.** `python-pptx` renames every slide part
   `/ppt/slides/slide<n>.xml` when `presentation.slides` is read, so the per-slide
   `_part_name(...)` reads a short name: a 60,000-character name x 60,000 entries took 0.18 s at
   HEAD. Checked and dropped.
7. **The node budget counts every XML member**, including parts the libraries keep as bytes
   (Word charts, custom XML, the glossary): honest files with very large such parts are
   over-counted.
8. **Stated limits kept:** one element is built whole before it is counted (a start tag with
   all its attributes and namespace declarations); namespace declarations are not counted as
   nodes; a comment or processing instruction inside an Excel `<t>` is unlinked with its tail, so
   the text after it is lost (`openpyxl` kept it; Office never writes one there).
9. **V9 is Excel only.** Word's `w:t` (through `python-docx`'s text), PowerPoint's `a:t` and the
   core properties still read only the text before an entity reference, as the libraries do.
10. **Two charges beyond the findings**, both under invariant 1, each tested: a cell's own address
    and value (`_xlsx_value`), and a relationship's type and target once in `_xlsx_rels`. The
    hashes of a relationship `Id` (`_count_parts`) and of an entry's `r:id` (`_read_xlsx`) are
    charged too but have no test of their own: each charges the item's own attribute, which the
    parse already pays to build.
11. **`docx_relationships_to_many_parts` is red at HEAD by its outcome only** (0.12 s, 28 MB: a
    file under 128 KB cannot reach the quadratic cost); the cost at scale is the 1 MB rows of the
    measurements.
12. **The name-comparison test patches `office._part_name`** with a `str` subclass that counts
    `__eq__`: it measures the cost the invariant names (characters compared per entry), which no
    time bound can see within the file sizes.

## Draft spec 03 wording (ING-103, Parse limits; spec text not edited)

- **One Office document**, after the work sentence of FB-U16e's draft: "Before `python-docx` or
  `python-pptx` opens a package it is counted: a package of more than `MAX_PACKAGE_PARTS` members
  (10,000 `[CAL]`), of more than `MAX_RELATIONSHIPS` relationships (20,000 `[CAL]`), or whose XML
  members hold more than `MAX_LIBRARY_NODES` nodes (750,000 `[CAL]`; elements, comments,
  processing instructions and attributes) fails `document_too_large`, before any part is built
  into a tree; a relationships part that states one `Id` twice fails `malformed_xml`. A value is
  scanned where it is stated: each Excel relationship is resolved once, however many entries name
  it. A number format code longer than `MAX_FORMAT_CODE` characters (255 `[CAL]`) is neither a date
  nor a duration."
- **SEC-091** (or ING-333): "An entity reference is never expanded; in an Excel cell the text
  after it is kept and the reference reads as nothing."

Proposed CH row (for the spec pass; no plan, spec or kickoff text was edited in this batch):
`docs/specs/03-ingestion.md` | Parse limits: package member, relationship and node caps counted
before an Office library opens a package; a repeated relationship `Id` is `malformed_xml`; the
number-format-code bound | U16-V1, U16-V3, U16-V4 (owner, 2026-12-19,
`docs/plans/reviews/m1-p2-u16.md`), FB-U16f.

## Not done

- Full parallel and `--serial` runs of the whole tree: other agents in flight.
- The pipeline suite's one failure (`test_code.py`), in another agent's files.
- Spec text: not mine; wording drafted above.
