# M1 P2 Task 17: PDF parser

| | |
|---|---|
| Task | Task 17 of `docs/plans/2026-12-10-m1-p2-ingestion.md` (wave 5, review unit U16) |
| Requirements | ING-114, ING-115, ING-146, ING-153, ING-331, DAT-102, DAT-122, DAT-123 (the task's); also tested: ING-112 (regions), ING-103 (hostile input), DAT-003 (supplied fields), ING-022 (U11-F5's parser half) |
| Outcome | Parser done, 16 tests pass. U11-F5's skip half is **not done**: it needs an interface that does not exist (section 6) |
| Committed | No (coordinator commits by path) |

## 1. Files

| File | State |
|---|---|
| `src/retrellysrag/ingest/parsers/pdf.py` | New: `PdfParser` (`name` `pdf`, `version` `1`), `create_parser` |
| `tests/support/pdf_builder.py` | New: hand-written PDF 1.7 (Helvetica, WinAnsi): text runs with sizes, image objects, ruled lines, a nested outline (`/XYZ`, `/Fit`, `/FitH`, `/FitR`, `/Dest` or `/GoTo` action), page labels, Info, an XMP packet; `truncated` and `broken_xref` damaged forms |
| `tests/ingest/parsers/test_pdf.py` | New: 16 tests (one marked `slow`) |

No other file was touched. No dependency was added: `pypdfium2` and `pypdf` are already locked. The
builder uses only the standard library. `pypdf` writes the encrypted fixtures of one test, and the
optional `cryptography` (in the environment through `mcp[crypto]`) is needed for AES, behind
`importorskip`.

## 2. Items handed over by the dispatch

| Item | How it is met | Test |
|---|---|---|
| Parser modules load by static import through `parser_for` / `choose_parser` (`parsers/__init__.py` has the `pdf` case) | `pdf.py` exposes `create_parser(format_id)`; every test gets the parser through `parser_for("pdf", ...)` | every test; `test_registry_holds_formats_whose_parser_module_exists__ING_100` (existing) now sees `pdf` |
| A parser imports its third-party library inside `parse` | `pypdfium2`, `pypdfium2.raw`, `ctypes` and `pypdf` are imported inside `parse` / `_read_xmp` only | `test_parser_module_imports_its_libraries_only_inside_parse__ING_103` (AST of the module's top-level imports). It fails on a planted top-level `import pypdfium2` |
| Parsing runs only in the parse pool's child | Through the real `ParsePool`, the isolated child (`-I`, scrubbed environment) loads PDFium and parses | `test_malformed_pdf_fails_in_the_parse_child_and_the_next_parses__ING_103` (`slow`) |
| The assembler refuses block offsets that do not slice to the block's text | The `pdf` entry has no `has_char_offsets`, so the parser supplies no `text`; the assembler builds it. Region character ranges are into each block's own text and slice to each line | `test_line_boxes_are_regions_in_pdfium_units__ING_112` (`assemble` and slices); every test round-trips the result through `to_json` / `from_json` |
| U11-F5, revision 6 | **Half done.** Parser half: a PDF with an empty user password (owner password only) opens and is read, revision 6 AES-256 included. Skip half not done (section 6) | `test_owner_password_only_pdf_is_read__ING_022` (RC4-128 revision 3, AES-256 revision 6: text, Info title and XMP read) |

## 3. Requirements covered by passing tests

| Requirement | Tests |
|---|---|
| ING-114 (1) to (3) | `test_paragraph_join_hyphenation_and_running_headers__ING_114` |
| ING-114 (4) | `test_outline_gives_heading_path__ING_114` |
| ING-114 (5), (6); DAT-123 | `test_font_size_headings_without_outline__ING_114__DAT_123` |
| ING-115 | `test_page_without_text_layer_detected__ING_115` |
| ING-153, DAT-122 | `test_no_text_and_partial_status__ING_153__DAT_122` |
| ING-146 | `test_pdf_tables_are_paragraphs__ING_146` |
| ING-331 | `test_known_limits_no_outline_and_no_scan__ING_331` |
| DAT-102 | `test_pages_one_based_with_labels__DAT_102` |
| ING-112 (PDF regions) | `test_line_boxes_are_regions_in_pdfium_units__ING_112` |
| DAT-003 | `test_info_and_xmp_supply_title_author_dates__DAT_003`, `test_unreadable_xmp_leaves_its_fields_null_and_the_text_read__DAT_003`, `test_unlisted_metadata_error_is_not_swallowed__DAT_003` |
| ING-103 | `test_malformed_pdf_is_a_parse_failure__ING_103`, `test_malformed_pdf_fails_in_the_parse_child_and_the_next_parses__ING_103`, `test_parser_module_imports_its_libraries_only_inside_parse__ING_103` |
| ING-022 (U11-F5, parser half) | `test_owner_password_only_pdf_is_read__ING_022` |

ING-114 (7) (multi-column read in content order) follows from reading PDFium's characters in
content order. It has no test of its own, and the plan names none.

## 4. Red run

The tests were written before `pdf.py` and run in the main tree (`uv run pytest
tests/ingest/parsers/test_pdf.py -n 0 -q -p no:randomly`). At that point the file held the first
15 tests. Result: **15 failed**, for the right reason. With no `pdf` parser module, `parser_for`
raised `ING_UNSUPPORTED_FORMAT`:

```
13 x  E   retrellysrag.model.errors.RagError: ING_UNSUPPORTED_FORMAT: The file has a format that cannot be ingested.
test_malformed_pdf_is_a_parse_failure__ING_103:
      E   AssertionError: truncated.pdf
      E   +  where True = isinstance(RagError('ING_UNSUPPORTED_FORMAT: ...'), RagError)
test_malformed_pdf_fails_in_the_parse_child_and_the_next_parses__ING_103:
      E   AssertionError: assert 'ING_UNSUPPORTED_FORMAT' == 'ING_PARSE_FAILED'
15 failed in 0.26s
```

The scratch file holding that output was later overwritten in a scratch directory other agents
share. So the red run was run again in a scratch worktree at HEAD, with only the final test file
and builder copied in and no `pdf.py`. Result: 14 failed and 1 passed. The same 13
`ING_UNSUPPORTED_FORMAT` errors appeared, plus the `truncated.pdf` assertion. The one pass is the
pool test, and it is an artifact of that method: the child runs with `python -I`, so it ignores
`PYTHONPATH` and imports the main tree's installed package, which by then held `pdf.py`.

Tests added or tightened after the code existed, each shown red on a planted fault (section 5):

- the import-at-load test (M44);
- the region box bounds (M23, which first survived);
- the `/FitH`, `/FitR` and `/GoTo` outline entries (M41, M42);
- the XMP clause of the owner-only test (M35 removes the XMP properties).

## 5. Planted faults

Each fault is a one-line change to `src/retrellysrag/ingest/parsers/pdf.py`. Each was run alone, in
a scratch worktree at HEAD with the three task files copied in. The command was
`PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<dir>/src:<dir> .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/ingest/parsers/test_pdf.py::<test>`,
and the file was restored after each run. The final run on the final code covered M1 to M42
except M43: **42 of 42 failed** (exit 1, "1 failed"). M44 was run separately and failed too.

| # | Fault | Test that fails |
|---|---|---|
| M1 | join limit 1.5 to 2.0 line heights | paragraph/hyphen/headers |
| M2 | join limit 1.5 to 1.2 | paragraph/hyphen/headers |
| M3 | hyphen dropped whatever follows (lowercase check removed) | paragraph/hyphen/headers |
| M4 | hyphen rule removed | paragraph/hyphen/headers |
| M5 | no line break where a box leaves the line's vertical range (PDFium's hyphen join) | paragraph/hyphen/headers |
| M6 | running zone 8 % to 10 % | paragraph/hyphen/headers |
| M7 | running share 60 % to 50 % | paragraph/hyphen/headers |
| M8 | minimum pages 5 to 6 | paragraph/hyphen/headers |
| M9 | `count >= share * pages` to `>` | paragraph/hyphen/headers |
| M10 | `strip_running_headers` setting ignored | paragraph/hyphen/headers |
| M11 | outline destination top ignored | outline |
| M12 | font-size heading levels also computed with an outline | outline |
| M13 | heading maximum 120 to 121 characters | font-size headings |
| M14 | levels at most 4 to 5 | font-size headings |
| M15 | the "not ending in `.`" rule removed | font-size headings |
| M16 | `heading_size_ratio` setting ignored | font-size headings |
| M17 | ratio default 1.15 to 1.2 | font-size headings |
| M18 | `heading_path_source` never `heuristic` | font-size headings |
| M19 | body size = largest size, not the size with most characters | font-size headings |
| M20 | heading stack pops only greater levels (`>=` to `>`) | font-size headings |
| M21 | page label dropped | pages and labels |
| M22 | page numbers 0-based | pages and labels |
| M23 | region `y0` converted to top-left | regions (first survived; the bounds were tightened, then it failed) |
| M24 | `coord_origin` `top-left` | regions |
| M25 | `chars < min` to `<=` | no text layer |
| M26 | image-object condition removed | no text layer |
| M27 | `min_chars_per_page` setting ignored | no text layer |
| M28 | white space counted as characters | no text layer |
| M29 | `no_text` never given (always `partial`) | no_text and partial |
| M30 | status always `ok` | no_text and partial |
| M31 | an unread page's few characters kept | no text layer |
| M32 | body blocks of kind `table` | tables are paragraphs |
| M33 | no XMP title fallback | Info and XMP |
| M34 | Info dates dropped | Info and XMP |
| M35 | XMP properties dropped | Info and XMP (also the owner-only test) |
| M36 | XMP title before the Info title | Info and XMP |
| M37 | `PyPdfError` not caught | unreadable XMP |
| M38 | catch widened to `Exception` | unlisted error not swallowed |
| M39 | `xmp_unreadable` warning dropped | unreadable XMP |
| M40 | document opened with a password | owner-password-only |
| M41 | `/FitH` top ignored | outline |
| M42 | `/FitR` top ignored | outline |
| M43 | fallback from a bookmark's `/GoTo` action to its destination removed | **survived**: PDFium's `FPDFBookmark_GetDest` already resolves a `/GoTo` action (probe: dest found for both action bookmarks). The branch was dead and was removed; the test keeps a `/GoTo` entry |
| M44 | top-level `import pypdfium2` | import-at-load (`AssertionError: ... 'pypdfium2' ...`) |

The first fault run had four survivors: M12, M23, M25 and M31.

- M12 and M25 each showed a decision written in two places. The outline mode forced `level=None`
  in `flush` as well as emptying `levels`. The `chars < min_chars` check sat both in
  `_read_pages` and in `parse`. Each decision is now made in one place.
- M23 led to the tighter box bounds.
- M31 was pointed at the wrong test. It fails `test_page_without_text_layer_detected__ING_115`.

The malformed-file tests have no planted fault: a fault that swallows PDFium's error would need
more than one line. The surrogate-pair repair in `_Building.finish` has no test, because
Helvetica WinAnsi fixtures cannot carry astral characters. It is not a guard for a named race or
failure.

## 6. Error boundary of the parser

| Error | Class | Test |
|---|---|---|
| PDFium cannot open the file (`PdfiumError`: truncated, broken xref PDFium cannot repair, header only, a user password) | propagates; the child or `InlineParseRunner` makes it `ING_PARSE_FAILED`, cause `exception`; **fail**, not retried (ING-103) | both malformed tests |
| `pypdf` cannot read the XMP (`pypdf.errors.PyPdfError`, real case: malformed XML, `PdfReadError`; or `DependencyError` for AES without `cryptography`) | XMP fields null, warning `xmp_unreadable`; text and Info stand (DAT-003: null when the source cannot be read) | `test_unreadable_xmp_leaves_its_fields_null_and_the_text_read__DAT_003` |
| Any other exception | propagates, so the document fails | `test_unlisted_metadata_error_is_not_swallowed__DAT_003` (`ZeroDivisionError` from a patched `pypdf.PdfReader`) |

## 7. U11-F5's skip half: not done, needs a decision

The dispatch says `sniff.py` gives `pdf` for a revision 6 file it cannot check. The tree says
otherwise. `sniff.py` (docstring and `_pdf_encrypted`) gives **`encrypted`** for revision 6, other
handlers and unreadable dictionaries. A probe confirmed it:

- a revision 6 AES-256 file with an empty user password sniffs as `encrypted`, and the parser reads
  it when called directly;
- a revision 6 file with a user password sniffs as `encrypted`, and the parser raises
  `ING_PARSE_FAILED` (`PdfiumError`);
- the same holds for an RC4-128 file with a user password.

So today no revision 6 file reaches the parser. Changing `sniff.py` is outside this task's files.

Even with that change, the parser cannot report a skip. No interface carries one:

- `ParseResult.parse_status` is `ok`, `partial` or `no_text`;
- the child sends only `CHILD_CODES` = `ING_PARSE_FAILED` and `ING_UNSUPPORTED_FORMAT` (`parse_pool.py`);
- no catalogue code means "skipped, encrypted";
- ING-022 makes `encrypted` a skip reason of discovery.

The dispatch said to stop rather than invent an interface, so this half is not done. Options for
the coordinator:

1. **A child code for the skip.** Add one, for example `ING_FILE_ENCRYPTED` (a spec 03 ING-352 row
   and `codes.py`), to `CHILD_CODES`. The PDF parser raises it when PDFium reports a password
   error (`FPDF_GetLastError() == FPDF_ERR_PASSWORD`), and Task 29 records the document as skipped
   `encrypted`. `sniff.py` then gives `pdf` for revision 6. Recommended: the smallest change, and
   it keeps the skip a skip.
2. **A skip field in `ParseResult`** (`skip_reason`). This changes the block model's JSON shape (U6).
3. **Leave it.** Revision 6 owner-only PDFs stay skipped `encrypted`, as `sniff.py`'s test pins
   today.

Until then a user-password PDF that reaches the parser fails `ING_PARSE_FAILED`, which is a
failure, not a skip. Only revision 6 or other cases sniff cannot check could reach it, and today
sniff stops those first.

## 8. Deviations and assumptions

Each reading below is a `[CAL]` or wording reading inside the spec, written in the module
docstring.

1. **"Vertical gap" (ING-114 (1)).** Read as the advance from one line's box bottom to the next
   line's, compared with 1.5 times the previous line's loose box height. The white space between
   boxes would join paragraphs set one blank line apart: with Helvetica 12 pt the space is 15.4 pt
   against a 13.4 pt line, under 1.5. With the advance reading, a double-spaced document splits
   each line into its own paragraph. A line that moves up (a new column) starts a new block.
   Lines never join across pages.
2. **Hyphen rule (ING-114 (2)).** Taken literally: a hyphen before a capital stays and the lines
   join with a space (`Self- Driving`). PDFium itself joins a hyphenated line to the next without
   a break and marks the hyphen (`FPDFText_IsHyphen`), so the parser breaks lines by geometry and
   writes the marked hyphen as `-`.
3. **Running headers (ING-114 (3)).**
   - A line is in the zone when its box's middle is.
   - The text is matched with white space collapsed, digits included, so a "Page 3" footer is
     not repeated text and stays.
   - The count is per page, over all pages, pages without a text layer included.
   - The setting off keeps everything.
4. **Outline (ING-114 (4)).**
   - An entry with no top applies from the top of its page.
   - A block is after an entry when its first line's bottom is not above the entry's top.
   - With an outline, no line becomes a `heading` block.
   - A block before every entry has `heading_path` null.
5. **Font-size headings (ING-114 (5)).**
   - Sizes are compared to 0.1 pt.
   - The body size is the size with the most non-white-space characters, the smaller on a tie.
   - A size smaller than the fourth distinct heading size is level 4.
   - Consecutive heading lines of one level that pass the join rule form one heading.
   - A heading block's `heading_path` includes itself. Its section's paragraphs have the same
     path, so the chunker's heading-plus-first-atom chunk has one path.
6. **No text layer (ING-115, ING-153).**
   - Characters are counted without white space.
   - An unread page's few characters are dropped.
   - The unread-page count travels as the warning `no_text_layer_pages=<n>`, the same
     `key=value` form as the text parser's `decode_replaced`. Task 27 and 30 read it for the run
     report.
   - `no_text` is given when pages were unread and nothing was read at all; `partial` when pages
     were unread and some text was read.
   - A PDF with no image and no characters is `ok` with empty text: by ING-115's rule it has a
     text layer.
7. **Metadata.**
   - Info is read by PDFium: the eight standard keys, so custom Info keys are not read. XMP is
     read by `pypdf` from every `rdf:Description`, not only `rdf:about=""`.
   - Title: Info, else XMP `dc:title`. Author: Info, else the `dc:creator` names joined by `; `.
     ING-170 names only the Info fields.
   - `found_in` is the metadata key: `CreationDate`, `ModDate`, `xmp:CreateDate`,
     `xmp:ModifyDate`. `raw_text` is the string as found, so Info dates stay in PDF form
     (`D:20240115103000Z`, `D:...+01'00'`). **Task 25 (metadata) must parse that form**: a hand-off
     to check at U15/U16.
   - Properties keep the Info keys by name and the XMP ones as `xmp:<qualified name>`.
8. **Capabilities** are the format table's (`has_page`, `has_regions`, `has_headings`) for every
   document, so they do not vary per file.
9. **Hidden content (ING-095)** names HTML and Word only. The PDF parser drops nothing as hidden;
   text drawn invisibly (render mode 3) is read.
10. **Figures.** `figures_extract` (ING-150) is not in this task's requirements, so no figure
    blocks are made.

## 9. Commands run (Python 3.13.18, macOS)

| Command | Result |
|---|---|
| `uv run ruff check` and `uv run ruff format --check` on the three files | passed; already formatted |
| `uv run pytest tests/ingest/parsers/test_pdf.py -n 0 -q -p no:randomly` | 16 passed in 0.41 s; slowest call 0.21 s (the `slow` pool test) |
| `uv run pytest --suite pipeline -q` | exit 0, 1,065 passed in 31.8 s (an earlier run had one failure in `test_office.py`, Task 18's work in progress, since passing) |
| `uv run pytest --serial --suite pipeline -q` | exit 0, 3 passed |
| `uv run pytest --suite docs -q` | exit 0, 696 passed |
| `uv run pytest tests/tools/test_supply_chain.py tests/tools/test_timing_scan.py -q` | exit 0, 152 passed |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report was written) | exit 0, 167 passed |

Only the `pipeline`, `docs` and named tools suites were run, not the whole tree, because Tasks 18,
25 and 37 work in parallel in the same tree. Python 3.12 was not run (the coordinator's check).

## 10. CH rows

None: no plan, spec or kickoff text was changed. Option 1 of section 7 would need a spec 03 row
(ING-352's code list), an ING-022 clause and a `codes.py` entry.
