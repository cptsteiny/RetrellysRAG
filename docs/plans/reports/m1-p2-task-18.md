# M1 P2 Task 18: Word, PowerPoint and Excel

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 18 (requirements ING-112, ING-147, ING-333,
DAT-120, DAT-121; also ING-095, ING-103, SEC-092, DAT-003 through the unit's review focus). Review
unit U16. Suite: `pipeline`. Not committed.

## Handed-over items

| Item (dispatch, kickoff) | How it is met | Test |
|---|---|---|
| Provenance per format (spec 01 section 7.2) | Word: `native.paragraph`, heading path from styles, table ids, no page. PowerPoint: `native.slide`, `shape_id`, `notes`, slide title heading, no page. Excel: `native.sheet`, `cell_range`, `table_name`, sheet name first heading-path entry, no page | `test_docx_headings_lists_tables_and_no_pages__DAT_120`, `test_pptx_slide_title_shapes_notes_and_native_ids__DAT_121`, `test_xlsx_sheet_without_named_table_is_one_table__ING_147` |
| Hidden content dropped and counted (ING-095) | Word runs with an effective `w:vanish` (run, else character style, else paragraph style) are dropped; counted in the warning `hidden_dropped=<n>`; the block that lost a run, and both neighbours of a paragraph that vanished whole, carry `native.flags = ["hidden_text_dropped"]` (the field `drafts.placement_for` unions into a chunk's `native.flags`) | `test_docx_hidden_runs_dropped_and_counted__ING_095`, `..._at_the_end_flags_the_last_block__ING_095`, `..._without_hidden_content_has_no_flag_and_no_warning__ING_095` |
| Archive limits (SEC-092) through `check_zip` | `_check_archive` calls `check_zip` with `ingest.limits.max_archive_bytes` and `.max_archive_ratio` from `ParseOptions`; every `ArchiveRefused` and `BadZipFile` is `ING_PARSE_FAILED` with `detail.cause` | `test_zip_bomb_and_malformed_office_fail__SEC_092` |
| A malformed file per parser | Truncated XML part and missing main part, for docx, pptx and xlsx | `test_truncated_and_missing_parts_are_parse_failures__ING_103`, `test_malformed_office_is_a_parse_failure_through_the_runner__ING_103` |
| DAT-003 for every supplied field | Title, author, both dates (raw text as found), subject, keywords, description, last modifier and category come from `docProps/core.xml`; an empty or absent element is null | `test_core_properties_supply_title_author_dates__DAT_003`, `test_core_properties_empty_are_null_not_guessed__DAT_003` |
| Parser modules load by static import; the library is imported inside `parse` | Already wired (`parsers/__init__.py` `office` case); the module imports no third-party library at load | `test_parser_module_imports_no_office_library_at_load__ING_103` (slow, child process) |
| ING-333 and spec 03 open point 2 | Closed below, "Open point 2" | `test_footnotes_text_boxes_comments_absent__ING_333`, `test_comments_absent_from_pptx_and_xlsx_and_text_box_shapes_read__ING_333` |

## Files

Created: `src/retrellysrag/ingest/parsers/office.py`, `tests/support/office_builder.py`,
`tests/ingest/parsers/test_office.py`. Nothing else touched (no dependency added; `lxml`,
`python-docx` 1.2.0, `python-pptx` 1.0.2 and `openpyxl` 3.1.5 are in `uv.lock`).

## Requirement IDs now covered by passing tests

ING-095 (Word runs), ING-100 (name and version), ING-103 (damaged files, library loaded only in
`parse`, real pool child), ING-105 (determinism), ING-110, ING-112, ING-140 and ING-141 (the grid
and its serialization), ING-147, ING-333, SEC-091 (entities in Office parts), SEC-092, DAT-003,
DAT-120, DAT-121.

## Red run (step 1)

Tests and builder were written first; `office.py` did not exist. Run of
`uv run pytest -n 0 tests/ingest/parsers/test_office.py -q`: `27 failed in 0.72s` (the file then
held 27 tests), every one with
`retrellysrag.model.errors.RagError: ING_UNSUPPORTED_FORMAT: The file has a format that cannot be
ingested.` raised in `choose_parser` (`parser_for("docx" | "pptx" | "xlsx")`): the behaviour was
missing, not a signature. Failing names: the DAT-120, DAT-121, ING-147 (x2), ING-112 (x2),
ING-095 (x3), ING-110 (x5 including the three round-trip cases), ING-141, ING-100, ING-103 (x5),
ING-333 (x2), DAT-003 (x2), SEC-092 tests. Tests added later (header rows, nested table, entity
test, group shape, offset sheet, `moveFrom`) were each run once red or against a mutant before
being kept (table below).

## Guards and branches, each with its test and a mutant

Each mutant is a one-line change to `office.py` (or the options of `_xml_parser`), run in a scratch
worktree of HEAD with the three files copied in, the main virtual environment's Python and
`PYTHONPATH=<worktree>/src`, command
`python -m pytest -n 0 -q tests/ingest/parsers/test_office.py`. Baseline 30 passed. Every row
below was KILLED (the file failed with the tests named).

| Guard or branch | Test that covers it | Mutant (result) |
|---|---|---|
| Hidden run dropped | `test_docx_hidden_runs_dropped_and_counted__ING_095`, `..._at_the_end_...` | M01 `if hidden:` to `if False:` (killed, both) |
| Character style hides a run | hidden_runs test | M02 `hidden = _style_hidden(run.style)` to `None` (killed) |
| Paragraph style hides a run | hidden_runs test | M03 paragraph style ignored (killed) |
| Whole hidden paragraph flags the next block | hidden_runs test | M04 `_flag_next = False` (killed) |
| ... and the previous block | both hidden tests | M05 `if self.blocks:` to `if False:` (killed) |
| Count of dropped runs | both hidden tests | M06 `dropped += 2` (killed) |
| Text box content skipped (ING-333) | `test_footnotes_text_boxes_comments_absent__ING_333` | M07 `txbxContent` removed from the skip set (killed) |
| `w:del` skipped even when it holds `w:t` | `test_docx_tracked_insertions_read_and_deletions_dropped__ING_110` | M08 `del` removed (killed) |
| `mc:Fallback` copy skipped | same | M09 Fallback removed (killed) |
| `w:moveFrom` skipped | same | M44 `moveFrom` removed (killed) |
| Cached values, no formula | `test_xlsx_sheet_without_named_table_is_one_table__ING_147` | M10 `data_only=False` (killed) |
| Byte limit from options through `check_zip` | `test_zip_bomb_and_malformed_office_fail__SEC_092` | M11 limit ignored (killed) |
| Ratio limit from options | same | M12 (killed) |
| Refusal reason kept in `detail.cause` | same | M13 (killed) |
| `check_zip` is called | same | M14 replaced by a bare `ZipFile` (killed) |
| `KeyError` is `missing_part` | `test_truncated_and_missing_parts_are_parse_failures__ING_103` | M15 (killed) |
| XML syntax error is `malformed_xml` | same | M17 (killed) |
| An unlisted library error is not swallowed | `test_unlisted_library_error_is_not_swallowed__ING_103` | M16 every error mapped to a failure (killed) |
| Heading level from `Heading N` | DAT-120 test, `test_docx_paragraph_styles_and_empty_paragraphs__ING_110` | M18 level plus 1 (killed) |
| An empty table takes no table number | `test_table_and_figure_ids_in_reading_order__ING_112`, nested-table test | M19 (killed) |
| Docx table index in `native` counts every table | ING-112 test | M48 (killed) |
| Named table header count | ING-147 test | M20 (killed) |
| Cells outside a named table kept | ING-147 test | M21 (killed) |
| Excel merged span | `test_xlsx_values_merged_cells_and_dates__ING_147` | M22 (killed) |
| Used range starts at its first cell | same (sheet `Offset`) | M47 (killed) |
| Word vertical merge span | `test_docx_table_spans_and_header_rows__ING_112` | M23 (killed) |
| Created and modified kinds | `test_core_properties_supply_title_author_dates__DAT_003` | M24 (killed) |
| Title read | same | M25 (killed) |
| An empty core element is null | `test_core_properties_empty_are_null_not_guessed__DAT_003` | M49 empty kept (killed) |
| No page estimated | DAT-120, DAT-121 and ING-147 tests | M26 `page_start=1` (killed, three tests) |
| Notes read | DAT-121 test | M27 (killed) |
| Slide title not repeated as a paragraph | DAT-121 test | M28 (killed) |
| Heading path reset per slide and sheet | DAT-121 test | M29 (killed) |
| Group shape members read | DAT-121 test | M30 (killed) |
| `\|` escaped and line break one space | `test_docx_wide_table_uses_name_value_rows__ING_141` | M31, M32 (killed) |
| Pipe form up to and including `wide_columns` | same | M33 (killed) |
| A whole float is written without `.0` | ING-147 test (cached `8.0`) | M34 (killed) |
| Content controls read | `test_docx_content_control_blocks_are_read_in_order__ING_110` | M35 (killed) |
| Caption style, style-based numbering | `..._paragraph_styles_...`, DAT-120 test | M36, M37 (killed) |
| Named table path ends with its name | ING-147 test | M38 (killed) |
| Header rows: `w:tblHeader`, `w:tblLook` attribute and `val` mask | `test_docx_header_rows_from_repeat_flag_and_table_look__ING_140` | M39, M40, M41 (killed) |
| Nested table flattened | nested-table test | M42 (killed) |
| Explicit bullet is a list item | DAT-121 test | M43 (killed) |
| Library version in the parser version | `test_office_parsers_declare_name_and_version_from_the_library__ING_100` | M45 (killed) |
| No library imported at module load | `test_parser_module_imports_no_office_library_at_load__ING_103` | M46 `import docx` at top (killed) |
| Sheet heading | ING-147 test | M50 (killed) |
| SEC-091 options on the core-properties parse | `test_entities_in_office_parts_are_inert__SEC_091` | M51 `resolve_entities=True`, `no_network=False`, `huge_tree=True`, `load_dtd=True` (killed) |

Mutants M08, M44 (first run: survived), M46, M47, M48 survived the first version of the tests and
were killed after the fixtures were strengthened (a `w:t` inside `w:del` and `w:moveFrom`; the
child process now imports the tree under test; an `Offset` sheet; three tables with one empty).

## Error classes (this task adds one boundary: the open of a package)

| Error | Class | Test |
|---|---|---|
| `ArchiveRefused` (total size, ratio, member name), `BadZipFile` | fail the document, `ING_PARSE_FAILED`, `detail.cause` `archive_*` or `not_a_zip` | SEC-092 test (real `check_zip` and real `BadZipFile`) |
| `lxml` `XMLSyntaxError` and `xml.etree` `ParseError` from a truncated part (real library errors) | fail, `malformed_xml` | truncated-parts test (docx, pptx, xlsx, core.xml) |
| `KeyError` when the main part is gone (real) | fail, `missing_part` | missing-parts test |
| Any other exception | not swallowed: keeps its type; the parse child answers `ING_PARSE_FAILED` without its text | unlisted-error test (docx, pptx, xlsx) |
| Retry, pause, halt | none: parsing is pure; the pool owns timeout and spawn errors (Task 16) | |

## Commands and results (Python 3.13.18)

- `uv run pytest -n 0 tests/ingest/parsers/test_office.py -q`: 30 passed (28 test functions; one has
  three cases); slowest test 0.23 s; two tests are `slow` (they start a child process).
- `uv run pytest --suite pipeline -q`: 1064 passed, exit 0 (other agents' files in the tree at that
  moment).
- `uv run pytest tests/tools tests/docs -q`: 693 passed. `uv run pytest --serial -q`: 9 passed, 3290
  deselected.
- `uv run ruff check` and `uv run ruff format --check` on the three files: clean.
- Not run: the whole-tree `uv run pytest` and Python 3.12 (other agents are working in the tree; the
  coordinator runs both). No type checker is installed in the environment (`mypy` is not in the lock),
  so none was run.

## Open point 2 (ING-333): what each library exposes

Checked on built fixtures holding each text (each fixture is shown to hold the text before the
absence is asserted).

| Library | Footnotes | Text boxes | Comments |
|---|---|---|---|
| `python-docx` 1.2.0 | No API: the footnotes part loads as a generic `Part`. The reference run has no text | No API: a text box is `w:txbxContent` nested in a run's `w:drawing` or `w:pict`; `Paragraph.text` does not include it | Yes: `Document.comments` (id, author, text). Not read by the parser |
| `python-pptx` 1.0.2 | No such object in the format | A text box is an ordinary shape (`TEXT_BOX`) with a text frame: read, as spec 03 section 8.3 says ("shape text") | No API: the legacy comment part loads as a generic `Part`. Not read |
| `openpyxl` 3.1.5 | No such object | A text box in a drawing is dropped at load (only images and charts are kept) | Yes: `cell.comment.text`. Not read |

Consequence for ING-333: its wording "footnotes, text boxes and comments are not read" holds for Word
and Excel, but a PowerPoint text box is a shape and is read (section 8.3). The fixture-holds-each
test therefore asserts the PowerPoint text box present. Headers and footers of Word are other parts
and are not read; the spec does not name them.

Proposed spec edit (not made): in `docs/specs/03-ingestion.md`, ING-333, replace the last sentence
with: "Footnotes, endnotes, headers, footers, comments and text boxes of Word files, comments of
PowerPoint files, and cell comments and drawing text boxes of Excel files are not read: a fixture
holding each shows its text absent from the extracted text. A PowerPoint text box is a shape, and its
text is read (section 8.3)." Delete open point 2 from "Open points" (the number is not reused; the
"Numbers 1, 3 and 4 were used" line becomes "1, 2, 3 and 4").

Proposed CH row: `| CH-NNN | <date> | docs/specs/03-ingestion.md | ING-333 states what Office parsers do not read, per format; open point 2 removed | Task 18 verified python-docx, python-pptx and openpyxl against fixtures (docs/plans/reports/m1-p2-task-18.md) |`.

## Deviations and assumptions

1. **ING-095's marker.** The spec says an affected chunk carries `native.flags = ["hidden_text_dropped"]` but names no parser-side mechanism. I use the block's own `native.flags` (what `placement_for` already unions, ING-095 and ING-152) plus the count in the warning `hidden_dropped=<n>`. A paragraph that vanished whole has no block, so both neighbours are flagged (over-flagging costs a flag; under-flagging loses the signal). Task 27's `test_hidden_content_affects_chunk_flag__ING_095` builds on this; if it wants a per-block count instead, say so.
2. **ING-095 for PowerPoint and Excel.** The spec lists only Word runs; hidden slides, hidden shapes, hidden sheets, rows and columns are read, not dropped. Open question for the owner or Task 27: hidden pptx shapes and xlsx hidden sheets are the same attack surface.
3. **No `text` supplied.** The assembler builds the extracted text (ING-110); capabilities are the format table's (`has_headings`, `has_tables`), no `has_char_offsets`.
4. **Table serialization is private to `office.py`.** Task 23's `ingest/tables.py` (`serialize_rows`) does not exist yet (wave 6), and a parser must supply the table text. `_serialize` follows ING-141 (pipe form up to `ingest.tables.wide_columns`, merged text repeated, `|` escaped, line break one space; for the wide form the column name is the last header row's cell, else the column number, a choice the spec leaves open). Task 23 or Task 34 should replace it with the shared function (Tasks 19 and 20 will want the same); a divergence would show as a table text that differs from `serialize_rows`.
5. **A table is one `table` block** (text: the rows, one per line; `table_id`; grid), consistent with chunker step 3 ("each `table` block is a table unit").
6. **`heading_path`.** A heading's path ends with its own text; blocks before the first heading (and PowerPoint slides without a title) have `()`, not null. Slide titles are level-1 headings and the path resets per slide; an Excel sheet name is a level-1 heading, a named table adds its `displayName` to its block's path with no heading block.
7. **Header rows (ING-140).** Word: leading rows with `w:tblHeader`, else row 0 when `w:tblLook` states a first row (attribute, else the `val` mask) and the table has more than one row. This reads the format's own flag; it is a heuristic where no row is marked. PowerPoint: `first_row` with more than one row. Excel: a named table's `headerRowCount`; the used-range table has none (no guess).
8. **Excel cells outside every named table** (the spec says only that a sheet without a named table is one table) become one `paragraph` block per row, cells joined by a tab, with `native.cell_range`. Values are the cached value as text: a whole float without `.0`, dates ISO, booleans `TRUE` and `FALSE`; a formula with no cached value is an empty cell; number formats are ignored.
9. **Names and versions.** `name` is the library's distribution name (`python-docx`, `python-pptx`, `openpyxl`, as the golden vector's `pypdfium2`), `version` is `1+<installed library version>` from `importlib.metadata`, so an upgrade changes the fingerprint.
10. **Core properties are read from `docProps/core.xml` directly** (raw text, so `raw_text` is as found, such as `2024-03-05T10:00:00Z`) instead of through the libraries' `core_properties`, which return parsed datetimes. `found_in` is `dcterms:created` or `dcterms:modified`. Other properties (`subject`, `keywords`, `description`, `last_modified_by`, `category`) go to `ParseResult.properties`. A damaged core part is `malformed_xml` (the libraries refuse such a package too); an absent core part gives nulls.
11. **No figures.** Pictures, charts and drawings are not ingested in the base install (ING-334): no `figure` block or `figure_id`, so the `figure` half of `test_table_and_figure_ids_in_reading_order__ING_112` asserts none appear.
12. **ING-131 (`ingest.special.tables` off) is not applied** by these parsers (a table is always a `table` block with its grid). Task 23's test `test_tables_off_reads_as_paragraphs__ING_131` should say where it is done; the grid is on the block so a downstream step can read the rows as paragraphs.
13. **Word body choices.** Read: body paragraphs and tables in order, block-level content controls, inserted text, hyperlink and field result runs, nested tables flattened into their cell. Not read: headers, footers, footnotes, endnotes, comments, text boxes, deleted and moved-from text, `mc:Fallback` copies. `Title` and `Subtitle` styles are ordinary paragraphs (spec: `Heading N` only). A list item is a paragraph with a nonzero `w:numPr` (direct or by style); `level` is null.
14. **XML entities in Office parts** are parsed by the libraries, not by `office.py`: `python-docx` and `python-pptx` do not resolve entities (the fixture's text is empty), `openpyxl` refuses the file; no file was read and nothing expanded (`test_entities_in_office_parts_are_inert__SEC_091`). Only the core-properties part uses `lxml` options of SEC-091 directly; SEC-091 itself names XML, HTML and EPUB, and Task 19 owns the shared factory, so `office.py` builds its own parser with the same four options.
15. **Not guarded:** a sparse sheet that makes `openpyxl` iterate a very large range is bounded only by the parse timeout and memory limit (ING-103).
16. `.xlsm` is parsed as `xlsx` with `keep_vba=False` and `keep_links=False`; no macro or link is read.

## CH rows proposed

One, for ING-333 and open point 2 (above). No other spec, plan or kickoff text was changed.

## Not completed

Nothing in the task is open. Whole-tree and Python 3.12 runs are the coordinator's.
