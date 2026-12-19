# M1 P2 FB-U17: fixes for review U17 (HTML, EPUB, XML, Markdown, RTF, CSV, JSON, YAML)

| | |
|---|---|
| Batch | FB-U17 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (Tasks 19 and 20), from `docs/plans/reviews/m1-p2-u17.md` and its Audit |
| Scope | U17-F1, F2, F3 (`csv.py` part), F4 to F12 (owner option A for F11 and F12), F14, F15, F16, `<template>` counted as hidden; plus the coordinator's addition from the spec 03 review F11 (`lxml` version `unknown` fallback) |
| Not in scope | U17-F13 (FB-U16c added the causes); F3's `tables.py` part (FB-U18) |
| Result | All in-scope findings fixed with tests; 25 new tests, 5 tests changed; no commit |

## Handed-over items and how each was met

| Item | How it was met | Test |
|---|---|---|
| U17-F1 repeated spine entries | `epub.py`: a set of members read; a spine entry or manifest item naming a member already read is skipped and counted in `spine_items_skipped`. The book shares the HTML reader's document budget (F2) | `test_epub_repeated_spine_entries_are_read_once__ING_103__SEC_092` (1,000 entries: blocks once, `spine_items_skipped=999`, 3 XML parses counted by a spy; 100 manifest items naming one href: `=99`); `test_epub_document_budget_spans_items__ING_103` |
| U17-F2 spanned cells and many tables | `html.Builder.charge`: every block's characters count against `MAX_DOCUMENT_CHARS` as added; a table's cells charge `width x height x (len + escapes)` as they are read (before the text is built), the uncovered positions and `serialize_rows`' separators and wide-form column names (`_serial_overhead`) before `serialize_rows` runs; positions against `MAX_DOCUMENT_POSITIONS`. Over either: `document_too_large`. Shared by every EPUB page | `test_html_spanned_cell_and_many_tables_are_bounded__ING_103` (the 9 KB page with a 2,000-character cell fails with `serialize_rows` never called; 50 tables at the table limit fail after at most 4 built), `test_html_document_characters_are_budgeted__ING_103` (text blocks; positions; a table's counted cost is at least its serialized text) |
| U17-F3 (`csv.py`) ragged grid | A grid whose positions exceed the fields the file holds by more than `MAX_EMPTY_POSITIONS` is read as plain-text paragraphs with the warnings `csv_grid_too_sparse` and `csv_not_parsed` (no table). A dense grid is never refused | `test_ragged_csv_grid_is_bounded__ING_103__ING_144` (the 12 KB probe file; boundary at a lowered limit: dense 51 x 3 kept, 2 empty kept, 4 empty refused) |
| U17-F4 front matter date raw text | `markdown._source_texts`: PyYAML's `compose` gives the value node of each top-level key, the last of a repeated key; the raw text is the slice between the node's marks (plain scalars only). The regular expression is gone | `test_front_matter_date_raw_text_is_linear_and_from_the_kept_key__ING_160__ING_103` (40 KB timestamp line under 2 s, was 11.6 s; duplicate key gives `2024-01-02`; a quoted later key gives its text) |
| U17-F5 a to i | One test per surviving fault; each fault re-planted on HEAD's code and killed (table below, rows A-a to A-i) | see the planted-fault table |
| U17-F6 tables off, Markdown and CSV | Markdown: `parse_text(..., tables=...)`; off, each row line of a pipe table is a `paragraph` at its file offsets (delimiter row in no block), no `table_id`, no grid, `has_tables` dropped; `MarkdownParser.parse` passes `tables_enabled(options)`. CSV: off, each record is a `paragraph` with the same text, offsets and `native`, no `table_id` or grid, `has_tables` dropped | `test_markdown_tables_off_reads_rows_as_paragraphs__ING_131`, `test_csv_tables_off_reads_records_as_paragraphs__ING_131` |
| U17-F7 EPUB `has_tables` | `formats.py`: `epub` has `has_headings has_tables`; `epub.py` drops `has_tables` when tables are off | `test_epub_capabilities_follow_the_tables_toggle__ING_131__ING_130` (also `options_for` holds `ingest.tables.wide_columns` and `.summary_rows` with it on, not off) |
| U17-F8 attribute pre-scan | `safe_lxml`: one linear match (`_WITHIN_LIMITS`) reads start tags as libxml2 2.14's HTML5 tokenizer does (names run to white space, `/`, `>`, `=`; a quote or `<` is a name character; a name may start with `=`; `/` and white space separate; a value after `=` quoted, an open quote running to the end of the page, or bare); refuses more than `MAX_ATTRIBUTES` items, and as a backstop more than `MAX_START_TAG_CHARS` characters after `<` outside quoted values. Possessive quantifiers; the scan never enters a tag twice (10 MB of ordinary markup in 0.14 s) | `test_html_attribute_bomb_is_refused_before_the_parser__ING_103` (five new forms: `/`, `/` and space mixed, `<` in names, a quote in names, `==e` names; an open quote is read); `test_html_long_start_tag_is_refused_as_a_backstop__ING_103` |
| U17-F9 comments and hidden elements in table structure | `html._table`: a comment or hidden element directly in a table, a section or a row counts in the table's `dropped`, which flags the table block | `test_html_hidden_content_inside_table_structure_is_counted__ING_095` (`hidden_dropped=5`, table flagged) |
| U17-F10 loose text in lists and tables | Lists are read by `_flow` (loose text and inline children are paragraphs in place). `_table` reads in two passes: rows are found first (spans clip to them), then the table is read in document order, its loose text and non-structural elements (in the table, a section or a row) emitted as paragraphs before the table block (foster parenting) | `test_html_loose_text_in_lists_and_tables_is_kept__ING_110` |
| U17-F11 hidden body or html (owner) | `document()`: a hidden `<html>` or `<body>` (attribute or inline style) reads nothing and counts once when its body held text | `test_html_hidden_body_is_dropped_and_counted__ING_095` |
| U17-F12 option A (owner) | HTML `_hidden`: `aria-hidden="true"` (trimmed, any case); `_style_hides` (last declaration of each property): zero `font-size` or `opacity` (`0`, `0px`, `.0em`, `0.0`, `0%`), and `position` `absolute`, `fixed` or `relative` with `left`, `top`, `right` or `bottom` at least `OFFSCREEN_PX` px negative (`px`, bare number, `pt` x 4/3, `em` and `rem` x 16). Class rules and `noscript` stay read. RTF: `\v` hidden text is removed before `striprtf` (below) | `test_html_extra_hiding_routes_dropped_and_counted__ING_095`, `test_rtf_hidden_text_is_dropped_and_counted__ING_095`, `test_rtf_hidden_text_marks_survive_a_file_holding_private_use_characters__ING_095` |
| `<template>` counted (Task 19 report error) | `template` moved from `_SKIPPED` to `_HIDDEN_TAGS` | in `test_html_extra_hiding_routes_dropped_and_counted__ING_095` |
| U17-F14 huge numbers | JSON: `JSONDecoder(parse_int=str, parse_float=str, parse_constant=str)`, no number built. RTF: `_WORD` takes at most 10 parameter digits, as `striprtf`'s own tokenizer does | `test_json_huge_number_is_read__ING_103`, `test_rtf_long_control_word_parameter_is_read__ING_103` |
| U17-F15 PyYAML in the Markdown version | Version `<rev>+<markdown-it-py>+<python-frontmatter>+<pyyaml>` | `test_every_text_format_declares_parser_name_and_version__ING_100` (extended) |
| U17-F16 `beautifulsoup4` | Removed from `pyproject.toml`; `uv lock --offline` removed `beautifulsoup4` 4.15.0 and `soupsieve` 4.1.4 and nothing else; the git-ignored first-party wheel rebuilt (`uv build --wheel --out-dir plugin/runtime/wheels --offline`) and `uv lock --project plugin/runtime --offline --upgrade-package retrellysrag` removed the same two (the runtime lock check compares its first-party requirements with the root's); `uv sync --offline` uninstalled both (no download); register entry removed; `DIRECT_PARSER_PACKAGES`, `TRANSITIVE_PARSER_PACKAGES` (count 19+14+19 to 18+14+18) and `PARSER_LIBRARIES` edited; the import-scan plant uses `markdown_it`; the no-load test no longer names `bs4` | `tests/tools/test_supply_chain.py`, `tests/tools/test_lock_checks.py`, `tests/ingest/parsers/test_registry.py` pass |
| Coordinator addition (spec 03 review F11) | `safe_lxml.lxml_version()` returns `unknown` on `PackageNotFoundError`; `html.py`, `xml.py`, `epub.py` build their versions with it (one place) | `test_html_xml_epub_version_falls_back_to_unknown__ING_105` (each of the three ends `+unknown`, revision kept) |

## Files changed

- `src/retrellysrag/ingest/parsers/`: `safe_lxml.py`, `html.py`, `epub.py`, `xml.py`, `markdown.py`, `rtf.py`, `csv.py`, `structured.py`; `src/retrellysrag/ingest/formats.py` (`epub` capabilities).
- `tests/ingest/parsers/`: `test_html.py`, `test_epub.py`, `test_markdown.py`, `test_rtf.py`, `test_csv.py`, `test_structured.py`, `test_text_formats.py`, `test_registry.py`; `tests/tools/test_supply_chain.py`.
- `pyproject.toml`, `uv.lock`, `plugin/runtime/uv.lock`, `supply-chain/register.toml`.
- `tests/support/epub_builder.py` unchanged (its `opf=` replacement covered the manifest case). No spec, plan, `parse_child.py` or `docs/changes.md` edit.

Parser revisions raised (ING-105): `html` 1 to 2 (so `epub` 1.1 to 2.1), `markdown` 1 to 2, `csv` 1 to 2, `rtf` 1 to 2, `structured` 1 to 2 (shared by JSON and YAML: YAML's logic did not change, but its version moves once).

## `[CAL]` constants for the spec pass

| Constant | Value | Meaning |
|---|---|---|
| `safe_lxml.MAX_START_TAG_CHARS` | 16,384 | Most characters of a start tag after its `<`, outside quoted values; over it `too_many_attributes` (about 8,000 one-letter attributes, about 0.04 s in libxml2) |
| `html.MAX_DOCUMENT_CHARS` | 2**24 (16,777,216) | Most characters one HTML or EPUB document may give, a table's counted before its text is built; over it `document_too_large` (the Office value, U16-R1) |
| `html.MAX_DOCUMENT_POSITIONS` | 2**22 (4,194,304) | Most table positions one HTML or EPUB document may give; over it `document_too_large` |
| `html.OFFSCREEN_PX` | 1,000 | CSS pixels past an edge at which a positioned element is off-screen (hidden) |
| `csv.MAX_EMPTY_POSITIONS` | 2**20 (1,048,576) | Most grid positions beyond the fields a CSV holds; over it the file is read as paragraphs, `csv_grid_too_sparse` |

Unchanged and still `[CAL]`: `safe_lxml.MAX_ATTRIBUTES` 1,000, `html.MAX_TABLE_CELLS` 2**20, front matter `_MAX_DEPTH` 8. The RTF parameter cap of 10 digits is the library's tokenizer, not a calibration.

New warnings: `csv_grid_too_sparse` (CSV), `hidden_dropped=<n>` (RTF). New causes: none (`document_too_large` is already in `CHILD_CAUSES` from FB-U16c; the backstop reuses `too_many_attributes`). `tests/ingest/test_child_causes.py` passes.

## Red runs (before the code changed)

All new and changed tests were run against the unchanged parser modules in the main tree (none of the eight modules nor `formats.py` had been touched; the code equalled HEAD):

```
21 failed, 166 passed, 6 deselected in 14.52s
FAILED test_html.py::test_html_hidden_content_inside_table_structure_is_counted__ING_095   (flags differ: table not flagged)
FAILED test_html.py::test_html_loose_text_in_lists_and_tables_is_kept__ING_110            (only list_item 'i', no LOOSE)
FAILED test_html.py::test_html_hidden_body_is_dropped_and_counted__ING_095                (BODYHIDDEN read)
FAILED test_html.py::test_html_extra_hiding_routes_dropped_and_counted__ING_095           (first run: no OFFSCREEN_PX)
FAILED test_html.py::test_html_attribute_bomb_is_refused_before_the_parser__ING_103       (DID NOT RAISE RagError)
FAILED test_html.py::test_html_long_start_tag_is_refused_as_a_backstop__ING_103           (first run: no MAX_START_TAG_CHARS)
FAILED test_html.py::test_html_spanned_cell_and_many_tables_are_bounded__ING_103          (first run: no MAX_DOCUMENT_CHARS)
FAILED test_html.py::test_html_document_characters_are_budgeted__ING_103                  (no MAX_DOCUMENT_CHARS)
FAILED test_html.py::test_html_xml_epub_version_falls_back_to_unknown__ING_105            (PackageNotFoundError: lxml)
FAILED test_epub.py::test_epub_repeated_spine_entries_are_read_once__ING_103__SEC_092     (49,950 extra blocks)
FAILED test_epub.py::test_epub_document_budget_spans_items__ING_103                       (first run: archive_ratio, fixture)
FAILED test_epub.py::test_epub_capabilities_follow_the_tables_toggle__ING_131__ING_130    ('has_tables' not in {'has_headings'})
FAILED test_markdown.py::test_markdown_tables_off_reads_rows_as_paragraphs__ING_131       (a table block)
FAILED test_markdown.py::test_front_matter_date_raw_text_is_linear_and_from_the_kept_key__ING_160__ING_103  (12.2 s < 2.0 false)
FAILED test_rtf.py::test_rtf_long_control_word_parameter_is_read__ING_103                (ValueError: Exceeds the limit (4300 digits))
FAILED test_rtf.py::test_rtf_hidden_text_is_dropped_and_counted__ING_095                 (HIDE-A in the text)
FAILED test_structured.py::test_yaml_alias_after_a_comment_starts_at_the_alias__DAT_126  (my expectation was wrong, below)
FAILED test_structured.py::test_json_huge_number_is_read__ING_103                        (ValueError: Exceeds the limit (4300 digits))
FAILED test_csv.py::test_ragged_csv_grid_is_bounded__ING_103__ING_144                    (first run: no MAX_EMPTY_POSITIONS)
FAILED test_csv.py::test_csv_tables_off_reads_records_as_paragraphs__ING_131            (['table', ...] kinds)
FAILED test_text_formats.py::test_every_text_format_declares_parser_name_and_version__ING_100  (no PyYAML version)
```

Four first-run failures were on a new constant's name (API-new, not behaviour). Each such test was reordered so the constant is asserted last, and rerun on the unchanged code to show the behaviour red:

```
5 failed, 2 passed, 109 deselected in 12.85s
test_html_extra_hiding_routes_dropped_and_counted__ING_095:         AssertionError: ARIA-HIDDEN
test_html_long_start_tag_is_refused_as_a_backstop__ING_103:          Failed: DID NOT RAISE RagError
test_html_spanned_cell_and_many_tables_are_bounded__ING_103:         Failed: DID NOT RAISE RagError
test_epub_document_budget_spans_items__ING_103 (ratio raised):       Failed: DID NOT RAISE RagError
test_ragged_csv_grid_is_bounded__ING_103__ING_144:                   ('csv_ragged_rows=1',) == (... 'csv_not_parsed')
```

`test_html_document_characters_are_budgeted__ING_103` lowers the new constants by `monkeypatch`, so its red is API-new; its behaviour is shown red by the spanned-cell test above and by mutants B15 to B18. The YAML alias test's first red was my wrong expectation (the first item's block holds its anchor, `&b one`, as the existing alias test shows); corrected, it passes on HEAD and kills fault A-h. The tests written for U17-F5's surviving faults (`hidden_rows_items...`, `title_is_read...`, `nesting_past...`, `negative_binary...`, `delimiter_tie...`, `alias_after...`) pass on HEAD by design: they target existing guards, and their red is the planted fault (rows A-a to A-i). `test_rtf_hidden_text_marks_survive_a_file_holding_private_use_characters__ING_095` was added after the code (it covers the sentinel search added late); its red is fault D1.

## Guards and branches added, with test and mutant

| Guard or branch (named race or failure) | Test | Mutant it fails on |
|---|---|---|
| EPUB member read once (F1) | `test_epub_repeated_spine_entries_are_read_once__...` | B24 |
| Document character and position budget (F2) | `test_html_spanned_cell_...`, `test_html_document_characters_are_budgeted__...`, `test_epub_document_budget_spans_items__...` | B15, B16, B17, B18 |
| CSV sparse-grid bound (F3) | `test_ragged_csv_grid_is_bounded__...` | B37, B38 |
| Date raw text from the kept key's node (F4) | `test_front_matter_date_raw_text_...` | B30 |
| Tables off, Markdown and CSV (F6) | the two ING-131 tests | B27, B28, B29, B39, B40 |
| EPUB `has_tables` (F7) | `test_epub_capabilities_follow_the_tables_toggle__...` | B25, B26 |
| Start-tag scan forms and backstop (F8) | attribute-bomb and backstop tests | B1, B2, B3, B4, B5 |
| Table-structure comments and hidden elements (F9) | `test_html_hidden_content_inside_table_structure_...`, `hidden_rows_items` | B19, B20 |
| Loose list and table text (F10) | `test_html_loose_text_in_lists_and_tables_is_kept__...` | B21, B22 |
| Hidden body and html (F11) | `test_html_hidden_body_...` | B12, B13, B14 |
| aria-hidden, zero size and opacity, off-screen, template (F12) | `test_html_extra_hiding_routes_...` | B7, B8, B9, B10, B11 |
| RTF hidden text: removal, destinations, `\plain`, flags, sentinel (F12) | the two RTF hidden tests | B33, B34, B35, B36, D1 |
| RTF parameter digits (F14) | `test_rtf_long_control_word_parameter_is_read__...` | B32 |
| JSON numbers kept as text (F14) | `test_json_huge_number_is_read__...` | B41 |
| PyYAML in the version (F15) | the ING-100 version test | B31 |
| `lxml` version fallback (spec review F11) | `test_html_xml_epub_version_falls_back_to_unknown__ING_105` | B6, B42 |

## Planted faults

Run in scratch worktrees of HEAD (unique names under the session scratchpad, removed afterwards): `<wt>` = `git worktree add --detach <wt> HEAD`, the new tests copied in (phase A: HEAD's source; phases B to D: this batch's source copied in), then for each fault one textual edit, restored by the script. Command per fault: `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --tb=line <test file> -k <selector>` with a time limit, from `<wt>`; the imported `retrellysrag` was checked to be the worktree's. Baselines: phase A `7 passed` (the selected tests on HEAD's code); phase B `205 passed in 5.35s` (the eight parser test files on this batch's code).

| Fault (one-line change) | Where | Test file, selector | Result |
|---|---|---|---|
| A-a hidden `tr` in a section not counted (`pass`) | HEAD `html.py` `group` | `test_html.py`, `hidden_rows_items` | 1 failed (`ROW-HIDDEN` page: flags differ) |
| A-b hidden `li` does not call `vanished` | HEAD `html.py` `_list` | same | 1 failed |
| A-c comment in a list does not call `vanished` | HEAD `html.py` `_list` | same | 1 failed |
| A-d hidden caption or section not counted | HEAD `html.py` `_table` | same | 1 failed |
| A-e `\bin` jump without `max(..., 0)` | HEAD `rtf.py` | `test_rtf.py`, `negative_binary` | 1 failed in 10.23 s (`assert [] == [True]`: the thread never returned) |
| A-f `<title>` read outside `<head>` (`if True:`) | HEAD `html.py` | `test_html.py`, `title_is_read` | 1 failed (`'SVG-TITLE' is None`) |
| A-g front matter `_MAX_DEPTH` removed | HEAD `markdown.py` | `test_markdown.py`, `nesting_past` | 1 failed |
| A-h `_BLANK_OR_COMMENT` without comments | HEAD `structured.py` | `test_structured.py`, `alias_after` | 1 failed (`['&b one', '# a note']`) |
| A-i delimiter tie to the later candidate (`>=`) | HEAD `csv.py` | `test_csv.py`, `tie` | 1 failed |
| B1 `/` not a separator | `safe_lxml._ITEM` | `test_html.py`, `attribute_bomb` | 1 failed (DID NOT RAISE) |
| B2 quote and `<` not name characters | `safe_lxml._NAME` | same | 1 failed |
| B3 a name may not start with `=` | `safe_lxml._NAME` | same | 1 failed |
| B4 open quote not run to the end | `safe_lxml._VALUE` | same | 1 failed (the open-quote page refused) |
| B5 size backstop removed | `safe_lxml._WITHIN_LIMITS` | `backstop` | 1 failed |
| B6 fallback catches `LookupError` only | `safe_lxml.lxml_version` | `falls_back_to_unknown` | 1 failed (`PackageNotFoundError`) |
| B7 `aria-hidden` not read | `html._hidden` | `extra_hiding` | 1 failed (`ARIA-HIDDEN`) |
| B8 zero `font-size`/`opacity` not read | `html._style_hides` | same | 1 failed (`ZERO-SIZE`) |
| B9 `relative` not positioned | `html._POSITIONED` | same | 1 failed (`OFF-RIGHT`) |
| B10 offsets ignored | `html._style_hides` | same | 1 failed (`OFF-LEFT`) |
| B11 `template` not hidden | `html._HIDDEN_TAGS` | same | 1 failed (`TEMPLATE-TEXT`) |
| B12 hidden `<html>` ignored | `html.document` | `hidden_body` | 1 failed |
| B13 hidden `<body>` ignored | `html.document` | same | 1 failed |
| B14 hidden page not counted | `html._hidden_page` | same | 1 failed |
| B15 budget never refuses | `html.Builder.charge` | `budgeted` | 1 failed (DID NOT RAISE) |
| B16 a cell's text not charged | `html._table` | `budgeted` | 1 failed |
| B17 uncovered positions not charged | `html._table` | `budgeted` | 1 failed |
| B18 separators and names not charged | `html._table` | `budgeted` | 1 failed |
| B19 comment in table structure not counted | `html._table.other` | `inside_table_structure` | 1 failed (`hidden_dropped=3`) |
| B20 hidden element in a section not counted | `html._table.group` | `hidden_rows_items or inside_table_structure` | 2 failed |
| B21 loose table text dropped | `html._table.loose_text` | `loose_text` | 1 failed |
| B22 lists read as items only | `html._block` | `loose_text or hidden_rows_items` | 2 failed |
| B23 hidden child in the flow not counted | `html._flow` | `hidden_rows_items` | 1 failed |
| B24 EPUB member read again | `epub._read` | `test_epub.py`, `read_once` | 1 failed |
| B25 EPUB `has_tables` kept with tables off | `epub._read` | `capabilities_follow` | 1 failed |
| B26 `formats.py` `epub` without `has_tables` | `formats.py` | same | 1 failed |
| B27 Markdown builder ignores the flag | `markdown._Builder.table` | `test_markdown.py`, `tables_off` | 1 failed |
| B28 Markdown `has_tables` kept | `markdown.parse_text` | same | 1 failed |
| B29 parser does not pass the toggle | `MarkdownParser.parse` | same | 1 failed |
| B30 first of a repeated key kept | `markdown._source_texts` | `kept_key` | 1 failed (`'a ... b'`) |
| B31 PyYAML version left out | `MarkdownParser.version` | `test_text_formats.py`, `name_and_version` | 1 failed |
| B32 RTF parameter digits uncapped (`\d+`) | `rtf._WORD` | `test_rtf.py`, `long_control_word` | 1 failed (`ValueError`) |
| B33 RTF hidden text not removed | `rtf.RtfParser.parse` | `hidden_text` | 1 failed (`HIDE-A`) |
| B34 RTF destinations not ignorable | `rtf._drop_hidden` | same | 1 failed (`hidden_dropped=4`) |
| B35 `\plain` does not end hidden | `rtf._drop_hidden` | same | 1 failed (`PLAIN-SHOWN` lost) |
| B36 paragraphs not flagged | `rtf.RtfParser.parse` | same | 1 failed |
| B37 CSV sparse grid kept | `csv._parse_text` | `test_csv.py`, `ragged_csv_grid` | 1 failed |
| B38 sparse bound counts all positions | `csv._parse_text` | same | 1 failed (dense grid refused) |
| B39 CSV tables off ignored | `csv._parse_text` | `tables_off` | 1 failed |
| B40 CSV parser does not pass the toggle | `CsvParser.parse` | same | 1 failed |
| B41 JSON numbers built | `structured._json_blocks` | `test_structured.py`, `huge_number` | 1 failed (`ValueError`) |
| B42 `xml.py` version read without the fallback | `xml.create_parser` | `test_html.py`, `falls_back_to_unknown` | 1 failed (`PackageNotFoundError`) |
| C1 `lxml` imported at module load | `html.py` | `test_html.py`, `import_no_lxml_at_load` (changed test, `slow`) | 1 failed (`"['lxml']" == '[]'`) |
| C2 `import markdown_it` in `ingest/metadata.py` | `ingest/metadata.py` | `test_registry.py`, `returns_only_own_types or import_scan` (changed plant list) | 1 failed |
| C3 `soupsieve` put back in `TRANSITIVE_PARSER_PACKAGES` (test-side: the test checks the environment, no `src/` line reaches it) | `tests/tools/test_supply_chain.py` | `parser_packages_pass_licence_scan` | 1 failed (`51 == 18 + 14 + 18`) |
| D1 sentinel searched in the BMP only | `rtf._sentinel` | `test_rtf.py`, `private_use` | 1 failed (`[None, None]`) |

Changed tests and the clauses they keep: the attribute-bomb test keeps its five old forms and both "read" cases (B1 to B4 kill it); the no-`lxml`-at-load test drops only the `bs4` clause, as `bs4` is no longer installed (C1); the import-scan form list swaps the planted `bs4` line for `markdown_it`, still one `from x import y` form (C2); the licence-scan list (C3); the version test gains a clause (B31). Not run: B16 to B18 and B15 against the spanned-cell test, because with the budget broken that page builds about 2 x 10^9 characters (several gigabytes); they ran against `test_html_document_characters_are_budgeted__ING_103`, which holds the same clauses on a small table.

## Error classes at the boundaries touched

| Where | Error | Class |
|---|---|---|
| `safe_lxml.parse_html` | a tag over `MAX_ATTRIBUTES` or `MAX_START_TAG_CHARS` | `ING_PARSE_FAILED` `too_many_attributes` (document fails) |
| `html.Builder.charge` (HTML, EPUB) | over `MAX_DOCUMENT_CHARS` or `MAX_DOCUMENT_POSITIONS` | `ING_PARSE_FAILED` `document_too_large` (document fails) |
| `csv._parse_text` | grid too sparse | not an error: paragraphs and warnings (fallback, like `csv.Error`) |
| `markdown._source_texts` | runs only on text the loader read; a YAML error there would propagate (not expected: the same text composed once already) | own type |
| `rtf._sentinel` | no free private-use character | not an error: hidden runs dropped and counted, unflagged |
| `structured._json_blocks` | huge numbers | read (no error) |
| `safe_lxml.lxml_version` | `PackageNotFoundError` only | `unknown`; anything else propagates |

## Commands and results

- `uv run ruff check`: `All checks passed!` (whole tree).
- `uv run ruff format --check`: `1 file would be reformatted, 374 files already formatted`; the file is `tests/config/test_keys_ingest.py`, another batch's file in flight, not mine. On my 18 files: `18 files already formatted`.
- My test files: `uv run pytest -q tests/ingest/parsers/test_{html,epub,xml,markdown,rtf,csv,structured,text_formats,registry}.py tests/ingest/test_child_causes.py tests/tools/test_supply_chain.py tests/tools/test_lock_checks.py`: `446 passed in 2.31s`. The eight parser files with `-n 0` and `slow` included: 277 passed; the slowest new test 0.49 s (`test_epub_document_budget_spans_items__ING_103`), so no new marker was needed.
- `uv run pytest --suite pipeline`: `1514 passed in 23.54s`.
- `uv run pytest` (full, parallel, Python 3.13): `2 failed, 3743 passed in 83.31s`; the two failures are `tests/config/test_keys_ingest.py::test_scope_path_rules_refuse_features_outside_the_allow_list__ING_181__SEC_065` and `::test_scope_path_rules_check_is_an_allow_list__ING_181__SEC_065`, in another batch's file in flight (it is modified in the tree and is not mine). No failure in another batch's red-first tests (`test_office.py` passes now that FB-U16c is committed).
- `uv run pytest --serial`: `10 passed, 3748 deselected in 11.88s`.
- `uv run pytest tests/docs/test_publishable.py -n 0`: run after this report was written (result in the reply).
- Python 3.12 not run (the coordinator runs it at the review unit).

## Deviations and assumptions

1. **F2 cause.** The review suggested `table_too_large`; the Audit says "as for Office", so the document budget fails with `document_too_large` (Office's cause, already allow-listed). The per-table `MAX_TABLE_CELLS` check keeps `table_too_large`.
2. **F3 outcome.** A too-sparse CSV is read as paragraphs with a warning, not failed: the plan's "documented fallback" for a CSV the library cannot read as a table. The bound is on empty positions, not on positions, so a large dense CSV keeps its table (the review's "a multiple of the fields it holds" reading).
3. **F8 backstop.** The backstop counts characters outside quoted values only, so long quoted values (a quoted `data:` URI) are read; a bare (unquoted) value longer than 16,384 characters fails the page `too_many_attributes`. Text after a stray `<` with no `>` for 16 KB is, to libxml2, a tag's attributes, and is refused the same way. Both share the existing cause, so no new cause crosses the child.
4. **F10 reach.** Besides the review's table-level text, loose text and non-cell elements inside a row or a section, and a second `<caption>`, are read before the table too (the same browser rule). Lists now go through `_flow`, so inline elements standing in a list join the loose paragraph.
5. **F11.** A hidden `<body>` counts once (`hidden_dropped`) and, through `vanished`, flags the neighbours (in an EPUB, the previous page's last block and the next page's first).
6. **F12 reading of "off-screen positioning".** `absolute`, `fixed` and `relative` (relative offsets move an element off-screen too) with `left`, `top`, `right` or `bottom` at or past -1,000 px; `static` ignores offsets and `sticky` is read. Not included, so read: `text-indent`, `clip`/`clip-path` ("visually hidden" screen-reader text), `transform`, `width:0;height:0;overflow:hidden`, `color` matching the background. ING-333's list in the spec pass should name them with class rules and `noscript`.
7. **RTF `\v`.** Hidden paragraph breaks (`\par`, `\line`, `\row`, `\cell`) are kept so paragraphs keep their shape; Word would join them. The walker mirrors `striprtf`'s tokens and destination rule; a `\bin` run inside a picture is not skipped by the walker (the library removes the picture). It runs only when the file holds a `\v` control word; its cost is one Python step per token, about what `striprtf`'s own loop costs.
8. **F14 RTF.** The review's exit put the `\bin` case in `test_rtf_library_value_error_is_a_parse_failure__ING_103`; with the 10-digit cap the file is read (as the library reads it), not `malformed_rtf`, so the case is its own test with an accurate name.
9. **Revisions.** Raised for every changed parser (above); spec 03 ING-105's Markdown version text needs `+<PyYAML version>` (spec pass).
10. **Markdown `parse_text`.** Its new `tables` keyword defaults to on; no caller exists yet. Task 21's notebook parser must pass `tables_enabled(options)`.
11. **Runtime lock.** The brief named `uv.lock`; `plugin/runtime/uv.lock` also had to change, since `lock_checks.py` compares the runtime lock's first-party requirements with the root's. The rebuilt first-party wheel is git-ignored and holds the working tree's source at build time (other batches' files included); the lock records it by path only.
12. **Not edited (outside this batch's files):** the plan's dependency table (`docs/plans/2026-12-10-m1-p2-ingestion.md`, the `beautifulsoup4` row) and `docs/plans/2026-11-29-m1-phases.md` still name `beautifulsoup4`; spec 03's text on an extra with `beautifulsoup4`; spec 01 section 7.2's EPUB table cell; ING-095, ING-103, ING-131 and ING-333 texts. The coordinator's spec pass and plan edit carry them.

## Proposed `docs/changes.md` rows

None for this batch's own files (no plan, spec or kickoff text changed). The spec pass needs a row for: ING-095's extended hiding routes and RTF `\v` (owner, U17-F12, U17-F11); the five `[CAL]` constants above and `csv_grid_too_sparse`; spec 01 section 7.2 EPUB "Table / figure id" `P` (U17-F7); ING-105's Markdown version with PyYAML (U17-F15); ING-131's Markdown and CSV behaviour (U17-F6); and the plan's dependency table without `beautifulsoup4` (U17-F16).

## Open

- Nothing in scope is left open. `test_html_document_characters_are_budgeted__ING_103` is the only test whose red is API-new; its behaviour is covered as stated above.
