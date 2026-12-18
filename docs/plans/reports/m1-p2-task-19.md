# M1 P2 Task 19: HTML, EPUB and XML parsers

Plan: `docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 19. Requirements: SEC-091 (named by the
plan); the tests also name ING-095, ING-103, ING-104, ING-110, ING-111, ING-112, ING-131,
ING-140, ING-100, DAT-003, DAT-121, DAT-126, SEC-092. Not committed.

## Built

| File | What |
|---|---|
| `src/retrellysrag/ingest/parsers/safe_lxml.py` | The one place an `lxml` parser is built: `xml_parser`, `html_parser`, `parse_xml`, `parse_html`. SEC-091 options; the two refusals libxml2's HTML parser needs (see Deviations 2, 3). `lxml` imported inside functions. |
| `src/retrellysrag/ingest/parsers/html.py` | HTML parser; `Builder`, `read_page` shared with EPUB. Blocks, `native.dom_path`, hidden content (ING-095), tables through `ingest.tables.serialize_rows` and the tables-off case (ING-131), meta and JSON-LD metadata. |
| `src/retrellysrag/ingest/parsers/epub.py` | EPUB parser: `check_zip` (SEC-092), container, package, spine order, each item through `html.read_page`, `native.spine_item`, package metadata. |
| `src/retrellysrag/ingest/parsers/xml.py` | XML parser: `lxml` judges, one linear scan places the root's children in the file's text; one block per root child with `xml_line`; `text` is the file's (DAT-126). |
| `tests/ingest/parsers/test_html.py`, `test_epub.py`, `test_xml.py` | 29, 17 and 12 collected items (58; 4 marked `slow`). |
| `tests/ingest/parsers/conftest.py` | `no_network` fixture (sockets, `getaddrinfo`, `urlopen` fail the test). |
| `tests/support/epub_builder.py` | EPUB fixtures built at test time (`epub_bytes`, `Item`, `xhtml`, `corrupt_member`). |

Names and versions: `name` `lxml`, `version` `<revision>+<lxml version>` (html and xml `1+...`, epub
`1.1+...`, so a change to the shared HTML reader marks EPUB stale too).

## Items handed over in the brief, and how each was met

| Item | How | Test |
|---|---|---|
| `version` `"1+<library version>"` via `importlib.metadata` | `create_parser` of each module | `test_html_xml_epub_declare_name_and_version_from_lxml__ING_100` |
| Hidden content flags neighbours with `native.flags=["hidden_text_dropped"]` and is counted | Builder as Task 18's: `vanished` flags previous and next block, a block that lost inline text is flagged; warning `hidden_dropped=<n>` | `test_html_hidden_content_dropped_and_counted__ING_095`, `..._at_the_edges_and_inside_structures__ING_095`, `test_epub_hidden_content_dropped_and_counted_across_items__ING_095` |
| EPUB through `check_zip` before any library opens it | `epub._open` | `test_epub_zip_bomb_and_malformed_fail__SEC_092` (spies the call and its limits) |
| Library imported inside `parse`, not at module level | `safe_lxml` imports inside functions | `test_parser_modules_import_no_lxml_at_load__ING_103` (slow, child process) |
| Malformed file is a parse failure, never a hang; bound hostile inputs (deep nesting, attribute counts) | Deep: libxml2's 256 levels (XML, EPUB) and `ERR_RESOURCE_LIMIT` check (HTML). Attributes: pre-scan. Tables: position limits. | `test_html_deep_nesting_...`, `test_html_text_node_over_the_library_limit_...`, `test_html_attribute_bomb_is_refused_before_the_parser__ING_103`, `test_html_table_over_the_position_limit_fails__ING_103`, `test_xml_deep_nesting_and_many_attributes_are_bounded__ING_103`, `test_epub_deep_xhtml_is_a_parse_failure__ING_103`, `test_html_recursion_past_the_limit_is_too_deep__ING_103` |
| Coordinator message: use `tables.serialize_rows`; ING-131 tables-off as paragraphs, one tab-joined paragraph per row, no `table_id` or grid | `html.py` imports `WIDE_COLUMNS`, `serialize_rows`, `tables_enabled`; its private serializer is gone. Off: the caption (see Deviation 8), then one paragraph per row; `has_tables` leaves the capabilities used. EPUB shares the path. | `test_html_tables_off_reads_table_text_as_paragraphs__ING_131`, `test_epub_tables_off_reads_table_text_as_paragraphs__ING_131` |

## Red runs (step 1)

Run 1, before any module existed (`uv run pytest tests/ingest/parsers/test_html.py
tests/ingest/parsers/test_epub.py tests/ingest/parsers/test_xml.py -n 4`): `49 failed in 0.51s`,
every one `RagError: ING_UNSUPPORTED_FORMAT` from `choose_parser` (the format table names modules
that are not installed).

Run 2, with stub modules whose `parse` returns an empty result (behaviour red): `44 failed, 5 passed`.
Examples: `test_html_structure_and_dropped_regions__ING_110`: `assert [] == [('heading', 'Guide', 1,
('Guide',)), ...]` (16 more items); `test_epub_spine_order_and_native_item__DAT_121`: `assert [] ==
[('paragraph', 'second opens without a heading'), ...]`; `test_meta_and_json_ld_dates_supplied__DAT_003`:
`assert None == 'Sample Page'`; `test_html_hidden_content_dropped_and_counted__ING_095`: `'hidden_dropped=8'`
not in `()`. The 5 that passed with empty output are the ones that assert an absence
(`test_html_billion_laughs_and_external_entity_inert__SEC_091`,
`test_epub_billion_laughs_and_external_entity_inert__SEC_091`, `test_empty_and_textless_pages_...`,
`test_epub_reads_no_library_but_zipfile_and_lxml__DAT_121`, `test_parser_modules_import_no_lxml_at_load__ING_103`);
their power is shown by the planted faults below (M1, M3, M75), not by this run.

Tests added after the first green run (the style-declaration test, the recursion test, the
TableCell count in the table limit test, the surrogate tests, `opf:event`, nested comment, CDATA
and instruction inside a child, the stray `li` and `<br>` test, the href test, the damaged member
test, and the two ING-131 tests) were each shown to fail on a planted fault in the table below.
The ING-131 tests fail on T1 (the toggle ignored), which is the code before the coordinator's
message.

## Guards and branches, with the mutant each test fails on

Faults were planted one line at a time in a scratch worktree of `HEAD` with my files copied in
(non-`slow` tests of the three files, `-n 4`); each was restored from the main tree. All 70 were
killed. The first-named test is the first to fail; others also fail.

| Guard or rule | Test | Planted fault |
|---|---|---|
| XML entity resolution off (SEC-091) | `test_xml_billion_laughs_and_external_entity_inert__SEC_091`, `test_epub_external_entity_file_is_not_read__SEC_091`, options spy | M1 `resolve_entities=True` |
| `no_network` (XML, HTML) | `test_safe_parsers_use_the_sec_091_options__SEC_091` only | M2, M6: `no_network=False`. Alone it is unobservable (with entities unresolved and no DTD, libxml2 never reaches for the network), so the options spy is its test |
| `load_dtd` off | `test_epub_html_entities_of_the_xhtml_doctype_read_as_characters__DAT_121`, `test_epub_parse_opens_no_connection__SEC_091`, spy | M3 `load_dtd=True` |
| `huge_tree` off | `test_xml_deep_nesting_and_many_attributes_are_bounded__ING_103`, `test_epub_deep_xhtml_...`, spy | M4, M5 `huge_tree=True` |
| HTML `ERR_RESOURCE_LIMIT` check (no silent cut) | `test_html_deep_nesting_is_bounded_...`, `test_html_text_node_over_the_library_limit_fails_not_truncates__ING_103` | M7 check removed |
| Attribute pre-scan | `test_html_attribute_bomb_is_refused_before_the_parser__ING_103` (counts `etree.fromstring` calls, five tag forms) | M8 removed; M9a limit 1001; M9b limit 999 (the test pins `MAX_ATTRIBUTES == 1000`) |
| `nav`, `header`, `footer`, `aside` dropped | `test_html_structure_and_dropped_regions__ING_110` | M11 `nav` kept; M11b `aside` kept |
| `hidden` attribute, inline style (last declaration wins, `!important`, comments) | `test_html_hidden_content_*`, `test_html_style_attribute_is_read_by_its_last_declaration__ING_095` | M12 `hidden` ignored; M13 first declaration wins; M13b `visibility` unread |
| Comment counted | `test_html_hidden_content_dropped_and_counted__ING_095` | M14 |
| Neighbour flags (`vanished`) | `test_html_hidden_content_*`, `test_epub_hidden_content_...` | M15 next not flagged; M16 previous not flagged |
| Empty hidden element not counted | same | M17 |
| `script` hidden; tail text after a hidden element kept | same | M44, M71 |
| `head` neither read, counted nor flagged | `test_html_head_content_is_neither_counted_nor_flagged__ING_095` | M18 head read as body |
| `dom_path` counts dropped siblings | `test_html_dom_path_addresses_the_element__ING_110` (XPath on a fresh parse), `test_html_dom_path_counts_dropped_siblings__ING_110` | M19 |
| Table placement, header rows, caption, `\|` escape | `test_html_table_grid_ids_and_spans__ING_140__ING_112` | M20 rowspan not placed; M41 `thead` not a header; M42 caption lost; M40 pipe not escaped |
| Table position limits (count of cells built, not a clock; sparse grid) | `test_html_table_over_the_position_limit_fails__ING_103` | M21a covered check removed (built-cell count); M21b matrix check removed |
| `<br>`, stray `li`, code language, entities | `test_html_line_breaks_and_stray_items_in_loose_text__ING_110`, structure test, `test_epub_html_entities_..._DAT_121` | M22, M46, M45, M73 |
| Title, `og:title`, meta dates, JSON-LD | `test_meta_and_json_ld_dates_supplied__DAT_003`, `test_title_falls_back_to_og_title_...__DAT_003` | M23, M23b, M24, M24b |
| Decoding warning, surrogate scrub | `test_html_bytes_decode_as_ingestion_decodes__ING_104`, `test_html_lone_surrogate_...`, `test_xml_lone_surrogate_...` | M74, M75, M75b |
| Version carries the lxml version | `test_html_xml_epub_declare_name_and_version_from_lxml__ING_100` | M43 |
| EPUB spine order, href decoding, media filter, heading path reset, `spine_item` | `test_epub_spine_order_and_native_item__DAT_121` | M50, M51, M53, M54, M55 |
| EPUB `check_zip` | `test_epub_zip_bomb_and_malformed_fail__SEC_092` | M52 |
| EPUB damaged member (`zlib.error`) | `test_epub_damaged_member_is_a_parse_failure__ING_103` | M56 |
| EPUB metadata | `test_epub_package_metadata_supplies_title_author_dates__DAT_003` | M57 creators; M58 `opf:event` |
| XML scan: CDATA, comments, instructions, quoted `>`, DOCTYPE subset, self-closing | `test_xml_blocks_per_root_child_with_line__DAT_126` (3 line endings), `test_xml_blocks_are_the_roots_element_children_in_order__DAT_126`, `test_xml_root_without_element_children_is_one_block__DAT_126` | M60, M62, M65, M66, M68, M68b, M68c, M69, M70 |
| XML scan versus `lxml` guard | `test_xml_a_scan_that_disagrees_with_the_parser_is_a_failure__DAT_126` | M61 |
| XML line, CRLF, stray root text | the DAT-126 tests | M63, M64, M67 |
| ING-131 toggle and its parts | the two `__ING_131` tests | T1 toggle ignored; T2 `has_tables` kept; T3 `wide_columns` ignored (`..._wide_table_rows_use_column_names__ING_140`); T4 caption lost; T5 first paragraph unflagged; T6 cells joined by a space; T7 hidden-only table does not vanish |

M1 to M75 and T1 to T7 are the fault labels of the scratch runs (not committed); the one-line
edits are the ones the rows name.

`html._REGIONS` and the rest of the element lists, `_SKIPPED` for example, are choices, not guards;
only the structure test covers a sample of them.

## Planted-fault record for changed tests

No existing test was changed: every test and the two support files are new, and no file another agent owns was edited.

## Commands run and results

- `uv run ruff check` on my nine files: `All checks passed!` (exit 0).
- `uv run ruff format --check` on my nine files: `9 files already formatted` (exit 0). A
  `ruff format tests` run mid-task changed nothing outside my files: `uv run ruff format --check tests
  src` then reported `341 files already formatted`.
- `uv run pytest tests/ingest/parsers/test_html.py tests/ingest/parsers/test_epub.py
  tests/ingest/parsers/test_xml.py`: `58 passed in 1.08s` (Python 3.13.18).
- `uv run pytest --suite pipeline`: `1371 passed in 35.48s`.
- `uv run pytest --serial`: `9 passed, 3604 deselected`.
- `uv run pytest tests/tools/test_timing_scan.py tests/ingest/parsers/test_registry.py`: 25 passed.
- Slowest of my tests locally: 0.18 s (unmarked), the real-pool-child tests 0.3 s (marked `slow`).
- `uv run pytest tests/docs/test_publishable.py -n 0`, run after the report was written: `167 passed in 6.98s`.
- Not run: Python 3.12 (the coordinator runs it); the whole parallel suite (other agents' work is in
  the tree, so I ran my suite).

## Deviations and readings

1. **No Beautiful Soup.** Spec 03 section 8.3 names `beautifulsoup4` + `lxml` for HTML and EPUB. I read the
   `lxml` tree directly: bs4 would build its own parser, to which the SEC-091 options cannot be
   passed, and adds no reading the tree lacks. The dependency stays in `pyproject.toml` (not mine to remove).
2. **Factory module.** The plan puts the shared factory in `html.py`; it is `parsers/safe_lxml.py`, which
   `html`, `epub` and `xml` import (XML has no reason to import the HTML reader to build a parser).
3. **`HTMLParser` has no `resolve_entities` or `load_dtd`** (`TypeError` on both). SEC-091 lists
   `resolve_entities=False, no_network=True, huge_tree=False`; the HTML parser gets the two it
   accepts. It never loads a DTD or external entity (tested: SYSTEM entity and `http` DOCTYPE).
4. **Two refusals the HTML parser needs and the spec does not state**: libxml2 answers a limit by
   stopping and keeping the tree so far (depth 256, a text node of 10 MB: silent truncation), so
   `ERR_RESOURCE_LIMIT` in the error log is `ING_PARSE_FAILED` (`resource_limit`); and its attribute
   handling is quadratic (measured here: 10,000 attributes 0.07 s, 40,000 1.4 s, 100,000 13.6 s), so a
   start tag over `MAX_ATTRIBUTES` (1,000 `[CAL]`) is refused (`too_many_attributes`). Both read ING-103
   ("a malformed file fails that document, never hangs").
5. **New failure causes** `resource_limit` and `too_many_attributes`; `table_too_large`
   (already in `CHILD_CAUSES`). The first two are not in `parse_child.CHILD_CAUSES`, so across the
   pool they arrive as cause `exception` (still `ING_PARSE_FAILED`; the pool tests assert only the
   code). Hand-off 1.
6. **Hidden content in `head` is not read, counted or flagged.** ING-095 lists `script`, `style` and
   comments without a place; a page's head holds them on nearly every page, and nothing of the head is
   extracted, so counting would flag the first block of every page. `<template>`, `noscript` and
   `aria-hidden` are not in ING-095's list and are read as content.
7. **`nav`, `header`, `footer`, `aside` are dropped literally** (spec 8.3), so a `header` inside an `article`
   that holds the page's `h1` is dropped with it; not counted as hidden.
8. **ING-131 with tables off: the table's caption is also a paragraph** (the first, before the rows),
   which `office.py` has no equivalent of; dropping it would lose text. The row paragraphs are
   tab-joined non-empty cells, a merged cell read once, as `office.py` does. Sub-reading: only the
   boolean `False` turns tables off (`tables_enabled`).
9. **EPUB tables.** ING-131 and the spec 03 section 9.1 toggle table (line 310) list EPUB among the formats
   with tables; spec 01 section 7.2's EPUB row says table/figure id `-`, and `formats.py` gives `epub` the
   capabilities `has_headings` only (no `has_tables`). I follow ING-131 and the toggle table: EPUB
   emits `table` blocks, and the result's capabilities are the format table's. Hand-off 2.
10. **`native` keys** (spec 01 7.2 names "DOM path", "spine item", "XML line"; 7.4 lets spec 03 name keys):
    `dom_path` (`/html[1]/body[1]/main[1]/p[2]`, local names, every step indexed, dropped siblings counted,
    proven against XPath on a fresh parse), `spine_item` (the item's archive path), `xml_line` (the file's
    1-based line of the block's first character). EPUB blocks also carry `dom_path`.
11. **XML blocks.** One block per child element of the root: its raw markup, `heading_path` its name as
    written (spec: "key as `heading_path`"); text the root holds between children (not white space, or
    a CDATA section) is a block with the root's name as path; a root with no child element is one
    block, the root whole. Comments, instructions and the prolog are in `text` only.
12. **Offsets by a scan.** `lxml` gives no character offsets, so the children are located by one
    linear scan of the accepted text; the scan's element names must equal `lxml`'s root children or the
    document is `malformed_xml` (a guard, tested). The alternative, `xml.parsers.expat`, would be a second XML
    parser outside SEC-091.
13. **Metadata beyond the spec's text, all read from the file and never guessed (DAT-003):** HTML author
    from `<meta name=author>` (ING-170's author list does not name HTML; the metadata step takes a
    parser's author as given); `properties` `keywords` and `description` from the metas of those
    names; EPUB `dcterms:modified` and `dc:date` with `opf:event="modification"` as `embedded_modified`
    (spec: "EPUB `dc:date`"); `dc:subject` as the `keywords` list. HTML dates: exactly the spec's
    (`article:published_time`, `date`, JSON-LD `datePublished`, `dateModified`).
14. **EPUB non-linear items are read**; items that are not XHTML, a spine `idref` the manifest lacks, and a missing
    member are skipped and counted in `spine_items_skipped=<n>` (not a failure).
15. **Limits not in spec 03**: `MAX_ATTRIBUTES` 1,000 and `MAX_TABLE_CELLS` 2**20 (Task 18's value) `[CAL]`.
16. **XML decoding**: the file is decoded by ING-104's `decode`, then given to `lxml` as UTF-8 with the
    encoding declaration overridden, so a declared encoding that disagrees with the bytes does not change the text.
    An HTML page's `<meta charset>` is not read separately: `charset-normalizer` sees it in the bytes.
17. Equivalent mutants not run: the `..`-prefix test in `epub._member_of` is defence in depth
    (`check_zip` already refuses such member names, so `archive.find` would return nothing).

## Hand-offs

1. **`parse_child.CHILD_CAUSES`** (owner of `parse_child.py`): add `resource_limit` and `too_many_attributes`.
   Until then they cross the pool as cause `exception`.
2. **`formats.py`**: the `epub` entry gets `has_tables` if ING-131 and the toggle table stand, else the
   spec's toggle row and ING-131 drop EPUB; the processing fingerprint reads `has_tables` to decide
   whether `ingest.special.tables` applies (`fingerprint.py`).
3. **Spec 03** (coordinator): section 8.3's HTML and EPUB rows say `beautifulsoup4`; the attribute and
   resource limits and the new causes belong in ING-103's text; the toggle row (line 310) and
   `formats.py` disagree on EPUB tables (above).
4. **Task 27/30**: the warnings `hidden_dropped=<n>`, `spine_items_skipped=<n>`, `json_ld_unreadable=<n>` and
   `decode_replaced=<n>`; the block flags `hidden_text_dropped` go to chunks as Task 18's do.
5. **Task 24 (chunker)**: XML blocks have `native.xml_line`, and offsets into `ParseResult.text`;
   HTML and EPUB blocks have no offsets (the assembler builds the text).
6. **Task 21 (email)**: `html.HtmlParser().parse(bytes, options)` is the entry for an HTML body; its
   blocks carry `native.dom_path` and the metadata of the page (an email body's title is not a
   subject: the caller should ignore `title` and `author`).

## Proposed CH rows

| Files | Change | Why |
|---|---|---|
| `docs/specs/03-ingestion.md` section 8.3 (HTML, EPUB rows), ING-103 | HTML and EPUB are read with `lxml` directly (no `beautifulsoup4`); ING-103 names the HTML parser's two refusals (`resource_limit`, `too_many_attributes`) and the `native` keys `dom_path`, `spine_item`, `xml_line` | Deviations 1, 4, 10 |
| `src/retrellysrag/ingest/formats.py`, spec 03 line 310 / ING-131 | Settle EPUB tables (`has_tables` on the `epub` entry, or EPUB out of ING-131) | Deviation 9 |
| `src/retrellysrag/ingest/parse_child.py` | Two causes on `CHILD_CAUSES` | Deviation 5 |

## Not completed

Nothing the brief asked for is open. Not done: Python 3.12 and the whole parallel suite (coordinator's).
