# M1 P2 FB-U16b: PDF parser, parse-pool cause, revision 6 encrypted PDFs

| | |
|---|---|
| Batch | FB-U16b of review unit U16 (`docs/plans/reviews/m1-p2-u16.md`, audit): U16-F1, U16-F5 (a) and (b), U16-F7, U16-F8, U16-F9, U16-F11, and the coordinator's revision 6 decision (U11-F5, kickoff Task 17 row) |
| Requirements | ING-022, ING-103, ING-105, ING-112, ING-114, ING-352, DAT-003, SEC-092, D-112 |
| Outcome | Every item done; every new and changed test passes; 30 planted faults, each fails its test |
| Committed | No (the coordinator commits by path) |

## 1. Items and how each is met

| Item | What changed | Tests |
|---|---|---|
| U16-F1 rotated and offset pages | `pdf.py` reads every position in the displayed page's frame. `_Frame` comes from `page.get_bbox()` (the crop box within the media box) and `page.get_rotation()`. Each character box is moved to the box's lower-left corner and turned by `/Rotate` before the line rule. The join, zone and outline rules then use that frame. Outline tops use it too: `/XYZ` gives its user `y`, or its user `x` on a page turned 90 or 270 degrees; `/FitH` gives its `y` on 0 and 180 only; `/FitR` maps the whole rectangle. `page_width` and `page_height` are the displayed size. Each region is cut to `[0, page_width] x [0, page_height]` | `test_rotated_and_offset_pages_read_as_upright__ING_114__ING_112` (the review's exit test: `/Rotate` 90, 180 and 270, a box at `0 792`, at `-40 25`, and turned and offset together; two lines join into the upright file's paragraph with the upright regions; a repeated mid-page line is kept 8 times; a header and footer on 6 of 8 pages are dropped; every region inside its page), `test_text_outside_the_page_box_keeps_its_region_on_the_page__ING_112`, `test_outline_positions_on_rotated_and_offset_pages__ING_114` |
| U16-F5 (a) | Test only | `test_a_line_that_moves_up_starts_a_new_paragraph__ING_114` (two columns: the second column's first line is above the first column's last line) |
| U16-F5 (b) | Test only | `test_running_header_text_in_the_body_is_kept__ING_114` (a header on all 8 pages, its text also mid-page on the same pages: the 8 mid-page copies stay) |
| U16-F7 | `_read_xmp` treats a `NotImplementedError` whose message starts with one of `pypdf`'s "not supported" texts (`_PYPDF_UNSUPPORTED`: unsupported filter, `/Crypt` filter, security handler, `/SubFilter`, `V=`, `StmF`, `StrF` and `EFF` methods) as `xmp_unreadable`. Any other `NotImplementedError` propagates | `test_xmp_with_unsupported_filter_is_unreadable__DAT_003` (the probe's file: `/Subtype /XML` replaced by `/Filter /XYZQ`); `test_unlisted_not_implemented_error_is_not_swallowed__DAT_003`; the existing `ZeroDivisionError` test still passes |
| U16-F8 | `PdfParser.version` is `f"1+{importlib.metadata.version('pypdfium2')}"` (`PARSER_REVISION`, `_library_version`, as in `office.py`). The name stays `pdf` | `test_parser_module_imports_its_libraries_only_inside_parse__ING_103` (changed assertion: version `1+5.15.2` in this environment) |
| U16-F9 | The child now answers `{"ok": false, "code", "exception", "cause"}` through `parse_child.failure_of`. A `RagError` whose code is in `CHILD_CODES` sends its code and its `detail["cause"]` when that cause is in `parse_child.CHILD_CAUSES`; otherwise the cause is `exception`. Any other exception, including a `RagError` of another code, is `ING_PARSE_FAILED` with cause `exception`. The parent refuses an answer with no cause or an unlisted cause as `malformed_answer`, and raises `_child_error(format_id, code, name, cause)`. `InlineParseRunner` raises the same `_child_error(format_id, *failure_of(exc))`, so its detail equals the pool's. `CHILD_CODES` moved to `parse_child` (`parse_pool.CHILD_CODES` is the same object) | `test_child_answer_carries_only_a_listed_cause__ING_103`, `test_parent_refuses_an_answer_with_an_unlisted_cause__ING_103`, `test_parser_cause_crosses_the_child_boundary__ING_103__SEC_092` (`slow`: a zip bomb through a real child is `{"format_id": "docx", "cause": "archive_ratio", "exception": "RagError"}`, and an inline run gives an equal code and detail; also `not_a_zip`, FB-U16a's `table_too_large` (an `.xlsx` with values in `A1` and `XFD1048576`, coordinator's note 1), an unlisted cause as `exception`, a listed one through a fake, and a `FileNotFoundError` equal inline and in the child); `test:foreign_cause` added to `CRASHES` |
| U16-F11 | `ParsePool(..., timeout_s=PARSE_GENEROUS_TIMEOUT_S, ...)` in `test_pdf.py` | `grep -rn "timeout_s=[0-9]" tests/ingest` finds only `tests/ingest/test_discover.py` (git's timeouts) |
| Revision 6 encrypted PDFs | `codes.py` gains `ING_FILE_ENCRYPTED` (error, not retryable). Spec 03 ING-352 names it (CH-116). `CHILD_CODES` includes it. `pdf.py` `_open` raises it with cause `password_required` when `PdfiumError.err_code == FPDF_ERR_PASSWORD`; any other `PdfiumError` propagates as before. `sniff.py` gives `pdf` for a standard-handler revision 6 file, and `SNIFF_VERSION` is now 2. `cryptography` 50.0.2 is already in the environment (through `mcp[crypto]`), so nothing was installed; the tests use `importorskip`, as Task 17's do | `test_user_password_pdf_is_file_encrypted__ING_022` (revision 6 AES-256 and revision 3 RC4, in process and through `InlineParseRunner`; a damaged file is still not a `RagError`), `test_revision_6_pdfs_through_the_parse_child__ING_022__ING_103` (`slow`: user password gives `ING_FILE_ENCRYPTED` with detail `{format_id: pdf, cause: password_required, exception: RagError}`; owner password only parses), `test_pdf_revision_6_goes_to_the_parser__ING_022` (owner-only and user-password revision 6 both `pdf`; `SNIFF_VERSION >= 2`), `test_spec_parse_is_not_vacuous__ING_352` (25 codes, the new one not retryable), `test_every_ingest_code_has_message_retryable_hint__ING_352` |

## 2. Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/pdf.py` | Page frame (`_Frame`, `_frame`); frame-mapped boxes, sizes and destination tops; regions cut to the page; `ING_FILE_ENCRYPTED` on PDFium's password error (`_open`); `NotImplementedError` allow-list; version with the library's |
| `src/retrellysrag/ingest/parse_child.py` | `CHILD_CODES` (with `ING_FILE_ENCRYPTED`), `CHILD_CAUSES`, `failure_of`; the answer carries `cause` |
| `src/retrellysrag/ingest/parse_pool.py` | `_decode` requires a listed `cause`; `_child_error`; `InlineParseRunner` gives the pool's code and detail; docstring |
| `src/retrellysrag/ingest/sniff.py` | Revision 6 gives `pdf`; `SNIFF_VERSION = 2`; docstring |
| `src/retrellysrag/ingest/codes.py` | `ING_FILE_ENCRYPTED` |
| `tests/support/pdf_builder.py` | `Page.rotate` and `Page.origin`: the media box is placed and the content drawn through a `cm` matrix from the displayed frame to user space, and outline destinations are written in user space (`_dest`). `PAGE_WIDTH` and `PAGE_HEIGHT` are exported. An upright page at `0 0` is written byte for byte as before |
| `tests/support/parse_fakes.py` | `test:foreign_cause` and `test:rag_cause`. `test:foreign_code` and `test:bad_name` now forge a valid `cause`, so each is still malformed for its own reason only (planted faults F9-parent-code and F9-parent-name) |
| `tests/ingest/parsers/test_pdf.py` | 9 new tests; the version assertion; the pool timeout constant |
| `tests/ingest/test_parse_pool.py` | 3 new tests; `test:foreign_cause` in `CRASHES` |
| `tests/ingest/test_formats.py` | The revision 6 clause of `test_pdf_encryption_the_check_cannot_read_is_encrypted__ING_022` (revision 6 owner-only gives `encrypted`) is replaced by `test_pdf_revision_6_goes_to_the_parser__ING_022`, which asserts the reverse, per the coordinator's decision |
| `tests/ingest/test_codes.py` | 25 codes; `ING_FILE_ENCRYPTED` not retryable |
| `docs/specs/03-ingestion.md` | ING-352 names `ING_FILE_ENCRYPTED`; "Last changed" is CH-116 |
| `docs/changes.md` | CH-116 |

## 3. Red runs

All new tests were run on the code before the fix, in the main tree.

`uv run pytest tests/ingest/parsers/test_pdf.py -n 0 -q -p no:randomly` gave **7 failed, 18 passed**:

```
test_parser_module_imports_its_libraries_only_inside_parse__ING_103
    AssertionError: assert ('pdf', '1') == ('pdf', '1+5.15.2')
test_rotated_and_offset_pages_read_as_upright__ING_114__ING_112
    AssertionError: (90, (0.0, 0.0))  assert ['f', 'i', 'r...'t', 'l', ...] == ['first line ...ar in detail']
test_text_outside_the_page_box_keeps_its_region_on_the_page__ING_112
    assert 709.4239501953125 <= 612.0   (region x1 against page_width)
test_outline_positions_on_rotated_and_offset_pages__ING_114
    AssertionError: (90, (0.0, 0.0))  {'A': ('Chapter',), ...}  (one block per character)
test_xmp_with_unsupported_filter_is_unreadable__DAT_003
    NotImplementedError: Unsupported filter /XYZQ
test_user_password_pdf_is_file_encrypted__ING_022
    pypdfium2._helpers.misc.PdfiumError: Failed to load document (PDFium: Incorrect password error).
test_revision_6_pdfs_through_the_parse_child__ING_022__ING_103
    AssertionError: assert 'ING_PARSE_FAILED' == 'ING_FILE_ENCRYPTED'
```

Three tests passed on the old code, as expected:

- The column test and the header-in-body test guard planted faults U16-F5 (a) and (b) on code that was already right. Section 4 shows them red on those faults.
- `test_unlisted_not_implemented_error_is_not_swallowed__DAT_003` guards the widening of the new catch (F7-widen).

`uv run pytest tests/ingest/test_parse_pool.py tests/ingest/test_codes.py tests/ingest/test_formats.py -q -n 0 -p no:randomly -k "cause or ING_352 or revision_6"` was run after the spec edit and before the code. It gave **5 failed, 3 passed**:

```
test_child_answer_carries_only_a_listed_cause__ING_103
    assert ({'code', 'exception', 'ok'} == {'cause', 'co...eption', 'ok'}
test_parent_refuses_an_answer_with_an_unlisted_cause__ING_103
    ValueError: an error answer with fields or a code a child may not send
test_parser_cause_crosses_the_child_boundary__ING_103__SEC_092
    Differing items: {'cause': 'exception'} != {'cause': 'archive_ratio'}
test_every_ingest_code_has_message_retryable_hint__ING_352
    Extra items in the right set: 'ING_FILE_ENCRYPTED'
test_pdf_revision_6_goes_to_the_parser__ING_022
    assert <SkipReason.E...: 'encrypted'> == 'pdf'
```

The same 13 tests also failed against the old code in a scratch worktree at `4a74445`, with only the test files and spec copied in. A fourteenth failure there is an artifact of the method: `test_malformed_pdf_fails_in_the_parse_child...` failed with `KeyError: 'exception'`. The production child runs `python -I -m`, so it imports the main tree's installed package, which already sent `cause`; the worktree's old parent then refused the answer. Every child-side planted fault below therefore runs through the fakes file, which puts its own tree's `src` first.

Offset boxes on the old code were checked in the same worktree with a probe: a box at `0 792` kept the mid-page note 0 times of 8; a box at `-40 25` placed every region 40 pt left of the upright one.

## 4. Planted faults

Each fault is a one-line change to `src/`. Each was run alone in a scratch worktree at `4a74445`, with this batch's files copied in and the file restored after each run. Both rounds ran in fresh, uniquely named worktrees under this agent's own scratch path, each removed afterwards: the first at `4a74445`, the second at `62d90bc` (FB-U16a committed). The second round repeated all 29 faults below (29 failed) and added F9-table. The command, from the worktree, was `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <main>/.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q <test>`. The worktree's `retrellysrag` was checked to be the one imported. With the unchanged batch code the selected tests passed (43 passed). **30 of 30 faults failed their test** (exit 1, "1 failed").

| # | Fault (file: change) | Test that fails |
|---|---|---|
| F1-rot | `pdf.py`: `_Frame(..., page.get_rotation() % 360)` to `..., 0)` | rotated and offset pages |
| F1-origin | `pdf.py`: `_Frame(left, bottom, ...)` to `_Frame(0.0, 0.0, ...)` | rotated and offset pages |
| F1-box | `pdf.py`: `box = frame.box(...)` to the raw `(rect.left, rect.bottom, rect.right, rect.top)` | rotated and offset pages |
| F1-size | `pdf.py`: `width, height = frame.size` to `frame.width, frame.height` (unrotated) | rotated and offset pages |
| F1-clamp | `pdf.py`: `return min(max(value, 0.0), size)` to `return value` | text outside the page box |
| F1-dest-xyz | `pdf.py`: `if self.rotation % 180:` to `if False:` in `_Frame.top` | outline on rotated and offset pages |
| F1-dest-fith | `pdf.py`: `return frame.top(None, float(pos[0]))` to `return float(pos[0])` | outline on rotated and offset pages |
| F1-dest-fitr | `pdf.py`: `return frame.box(...)[3]` to `return float(pos[3])` | outline on rotated and offset pages |
| F5a | `pdf.py`: `return 0 < advance < ...` to `return advance < ...` (the review's fault a) | a line that moves up |
| F5b | `pdf.py`: `if not (_in_zone(line, page) and _key(...) in repeated)` to `if not (_key(...) in repeated)` (the review's fault b) | header text in the body is kept |
| F7-catch | `pdf.py`: the listed `NotImplementedError` re-raised in place of `return {}, False` | XMP with unsupported filter |
| F7-widen | `pdf.py`: `if str(exc).startswith(_PYPDF_UNSUPPORTED):` to `if True:` | unlisted `NotImplementedError` not swallowed |
| F8 | `pdf.py`: version factory to `"1"` | imports-only-inside-parse (version assertion) |
| ENC-never | `pdf.py`: password check to `if False:` | user-password PDF is `ING_FILE_ENCRYPTED` |
| ENC-always | `pdf.py`: password check to `if True:` (every PDFium error encrypted) | user-password PDF (its damaged-file clause) |
| ENC-code | `parse_child.py`: `ING_FILE_ENCRYPTED` dropped from `CHILD_CODES` | revision 6 through the parse child |
| ENC-catalogue | `codes.py`: the code renamed `ING_FILE_ENCRYPTEX` | `test_every_ingest_code_has_message_retryable_hint__ING_352` |
| S-r6 | `sniff.py`: revision 6 `return False` to `return True` | revision 6 goes to the parser |
| S-version | `sniff.py`: `SNIFF_VERSION = 2` to `1` | revision 6 goes to the parser |
| F9-child-unlisted | `parse_child.py`: the `cause in CHILD_CAUSES` condition removed | child answer carries only a listed cause |
| F9-child-unlisted-pool | the same fault | cause crosses the child boundary (the parent refuses the free-text cause) |
| F9-child-drop | `parse_child.py`: `listed = "exception"` | cause crosses the child boundary |
| F9-child-code | `parse_child.py`: `exc.code in CHILD_CODES` condition removed | child answer carries only a listed cause |
| F9-parent-cause | `parse_pool.py`: `cause not in parse_child.CHILD_CAUSES` removed | parent refuses an unlisted cause |
| F9-parent-cause-child | the same fault | crash and malformed answer (`test:foreign_cause`) |
| F9-parent-code | `parse_pool.py`: `or code not in CHILD_CODES` removed | crash and malformed answer (`test:foreign_code`, with its new valid cause) |
| F9-parent-name | `parse_pool.py`: `or not _TYPE_NAME.fullmatch(name)` removed | crash and malformed answer (`test:bad_name`, with its new valid cause) |
| F9-pool-detail | `parse_pool.py`: `_child_error(format_id, *answer)` with the cause forced to `exception` | cause crosses the child boundary |
| F9-inline | `parse_pool.py`: `InlineParseRunner` back to `_failed(format_id, "exception", ...)` | cause crosses the child boundary (inline detail differs) |
| F9-table | `parse_child.py`: `"table_too_large",` removed from `CHILD_CAUSES` | cause crosses the child boundary: `{'cause': 'exception'} != {'cause': 'table_too_large'}` (the test passed before the fault in the same worktree) |

The review recorded faults (a) and (b) as surviving the old tests (`16 passed`). F5a and F5b above are those same one-line faults, and the new tests kill them.

## 5. Guards and branches added

| Guard or branch (failure it handles) | Test | Mutant it fails on |
|---|---|---|
| Rotation in the frame (text along y on a turned page) | rotated and offset pages | F1-rot |
| Box origin in the frame (every line "in the top zone" on an offset box) | rotated and offset pages | F1-origin |
| Character boxes mapped before the line rule | rotated and offset pages | F1-box |
| Displayed page size (90 and 270 swap) | rotated and offset pages | F1-size |
| Region cut to the page (text past the box edge) | text outside the page box | F1-clamp |
| Destination top on turned pages from `x` | outline on rotated and offset pages | F1-dest-xyz |
| `/FitH` top mapped | outline on rotated and offset pages | F1-dest-fith |
| `/FitR` rectangle mapped | outline on rotated and offset pages | F1-dest-fitr |
| `pypdf` "not supported" is `xmp_unreadable` | XMP with unsupported filter | F7-catch |
| Any other `NotImplementedError` propagates | unlisted `NotImplementedError` | F7-widen |
| PDFium password error is `ING_FILE_ENCRYPTED`, other PDFium errors are not | user-password PDF | ENC-never, ENC-always |
| Child sends a cause only from the list | child answer test, boundary test | F9-child-unlisted, F9-child-unlisted-pool |
| A code outside `CHILD_CODES` crosses as `ING_PARSE_FAILED` | child answer test | F9-child-code |
| Parent refuses an unlisted cause | parent refusal test, `CRASHES` | F9-parent-cause, F9-parent-cause-child |

Error classes at the boundaries this batch touches:

| Error | Class | Test |
|---|---|---|
| PDFium `FPDF_ERR_PASSWORD` | `ING_FILE_ENCRYPTED`, cause `password_required`; a skip, not retried (Task 29 records it `encrypted`) | user-password PDF, revision 6 through the child |
| Any other `PdfiumError` (format, file) | propagates; the boundary makes it `ING_PARSE_FAILED`, cause `exception`; fail, not retried | malformed-PDF tests (both) |
| `pypdf` `PyPdfError`, `DependencyError`, listed `NotImplementedError` | XMP null, `xmp_unreadable` | unreadable XMP, unsupported filter |
| Any other error while reading XMP | propagates (the document fails) | `ZeroDivisionError` and unlisted `NotImplementedError` tests |
| A parser's `RagError` with a code in `CHILD_CODES` | that code; its cause when listed, else `exception` | child answer, boundary |
| A `RagError` with another code, or any other exception | `ING_PARSE_FAILED`, cause `exception`, its type name | child answer, boundary |

## 6. Commands run (Python 3.13.18, macOS)

| Command | Result |
|---|---|
| `uv run ruff format` and `uv run ruff check` on the 11 code and test files | exit 0; 2 files reformatted, then "All checks passed!" |
| `uv run pytest --suite docs --suite config --suite pipeline -q` (after the spec edit, before the code) | 10 failed: the 9 new red tests and one FB-U16a test in progress (`test_overlapping_spans_and_merges_count_against_the_limit__ING_103`, not this batch's) |
| `uv run pytest --suite pipeline --suite docs --suite config -q` (after the code) | 2,228 passed |
| `uv run pytest -q` (the whole tree, parallel) | exit 0, 3,514 passed in 85 s |
| `uv run pytest --serial -q` | exit 0, 9 passed |
| `uv run pytest --suite pipeline -q` (after `table_too_large` joined `CHILD_CAUSES`) | exit 0, 1,287 passed |
| `uv run pytest --suite pipeline --suite docs --suite config -q` (last run, at `62d90bc`, after the `table_too_large` case) | exit 1: 35 failed, 2,228 passed. All 35 are in Task 19's untracked test-first files `tests/ingest/parsers/test_html.py` (24) and `test_xml.py` (11), which fail with `ING_UNSUPPORTED_FORMAT` because their parsers do not exist yet. Not this batch's. With those two files deselected: exit 0, 2,228 passed |
| `--durations` over the new tests (`-n 0`) | slowest call 0.88 s (`CRASHES`, already `slow`); the two new child-starting tests (`test_parser_cause_crosses_...`, `test_revision_6_pdfs_through_...`) are marked `slow` and take 0.64 s (with the `.xlsx` case) and 0.22 s; every unmarked new test is under 0.1 s |
| `uv run pytest tests/docs/test_publishable.py -n 0` (after this report) | see section 10 |

Other agents (FB-U16a, Task 19, Task 22) were working in the tree. The whole-tree run (before Task 19's test files appeared) passed with the others' files present. Python 3.12 was not run; that is the coordinator's check.

## 7. Deviations and assumptions

1. **"Three cells on one baseline" (U16-F5 a) cannot be built.** PDFium joins text on one baseline into one line, whatever the content order or the gap. A probe gave `'Alpha cell Beta cell Gamma cell'` for cells drawn right to left and `'Alpha cell Far cell'` for a 900 pt gap. So the parser never sees two lines at the same height in a row, and the cells cannot become separate paragraphs. Cells on one baseline therefore stay one paragraph, which ING-146 allows ("tables are read as paragraphs"). The two-column test kills the review's fault (a), `advance < limit`. A narrower fault, `0 <= advance`, which changes only the exactly-level case, cannot be told apart by any PDF PDFium reads.
2. **The frame for regions (ING-112, spec 01 2.3).** ING-112 says region coordinates "keep their origin and unit, never converted". Regions keep `bottom-left` and `pt`. Their numbers are given in the displayed page's frame, relative to the page box, rather than in raw user space, and `page_width` and `page_height` give that frame's size. This is one of the two options the review offered ("keep regions in user space ... or record the mapping, so a region always lies inside its stated page size"); the dispatch chose the displayed orientation. On an upright page whose box starts at `0 0` (every earlier fixture) nothing changes.
3. **Text outside the page box** is still read; only its region is cut to the page. Dropping such text, which a viewer hides, would be a new hidden-content rule, and ING-095 has none for PDF.
4. **Outline tops on turned pages.** On a page turned 90 or 270 degrees, a `/FitH` or `/FitBH` top is a user-space `y` and so names no displayed height there; the entry then applies from its page's top. An `/XYZ` with no left behaves the same way. `/FitV` was never read and still is not.
5. **`ING_FILE_ENCRYPTED` only for `FPDF_ERR_PASSWORD`**, as the dispatch says. `FPDF_ERR_SECURITY` (a security scheme PDFium does not support) stays `ING_PARSE_FAILED`. Sniffing still skips those handlers as `encrypted` before any parse, so this is reached only by a file sniffing cannot read.
6. **The cause list lives in `parse_child.CHILD_CAUSES`, not in each parser.** It holds the causes the parsers raise today: Office and SEC-092 (`archive_total_size`, `archive_ratio`, `archive_member_name`, `not_a_zip`, `malformed_xml`, `missing_part`, and FB-U16a's `table_too_large`, which crosses a real child in the boundary test), PDF (`password_required`), and Task 20's RTF, JSON and YAML causes (`not_rtf`, `malformed_rtf`, `malformed_json`, `malformed_yaml`, `too_deep`). **Hand-off:** a parser that adds a cause adds it to the list, or the cause crosses as `exception`. That is safe, but loses the cause. No scan enforces this. A scan of `_failed("<literal>")` calls would miss the `archive_{reason}` f-string, so I did not add one.
7. **Other detail keys do not cross.** `structured.py` puts `line` and `column` in `ING_PARSE_FAILED`'s detail. Through the pool, and now inline as well, the detail is `{format_id, cause, exception}` only. Its tests call the parser directly, so none changed.
8. **A child's `RagError` with a code outside `CHILD_CODES`** used to cross as that code, and the parent then refused it as `malformed_answer`. It is now `ING_PARSE_FAILED` with cause `exception`, as `InlineParseRunner` already gave. The forged-answer tests still cover the parent's check.
9. **`exception` in the detail of a crossed `RagError`** stays `"RagError"`, so the detail's shape is the same for every child exception.
10. **A scratch worktree that was not mine.** I first ran `git worktree add` at a fixed scratch path that already held another agent's worktree (detached at `02d5a29`, holding FB-U15's and Task 20's work). The add failed, and I copied six of this batch's test files over that worktree's copies before I noticed. Neither FB-U15 nor Task 20 touches those six files, so I restored each one in that worktree to its committed content with `git show HEAD:<path> > <path>`. Afterwards its `git status` showed only its own changes. All later runs used a new worktree of my own in a fresh `mktemp` directory, which is removed. The other agent's worktree has since been removed by its owner.

## 8. Behaviour for the spec

Proposed wording for spec 03, for the spec-writer pass. Only the ING-352 code row was changed in this batch (CH-116).

- **ING-114, a new clause (0) before (1):** "(0) Every position (character boxes, outline destinations) is read in the page as displayed: relative to the page box (the crop box within the media box) and turned by the page's `/Rotate`, origin bottom-left, unit `pt`. Rules (1) to (5) read lines in that frame, so the top and bottom zones of (3) are the displayed page's."
- **ING-112, appended:** "A PDF region is a line box in the displayed page's frame (ING-114 (0)), cut to the page; `page_width` and `page_height` are the displayed page's size (the box's, swapped for a page turned 90 or 270 degrees), so every region lies within `[0, page_width] x [0, page_height]`."
- **Section 8.3 or ING-105, the parser version:** "A base parser's version is its own revision and the installed version of the library it reads with, `<revision>+<library version>` (the PDF parser `1+<pypdfium2 version>`, the Office parsers `1+<python-docx, python-pptx or openpyxl version>`), so a library update marks the versions it read `stale_processing` (ING-045)."
- **ING-103, appended:** "A parser failure crosses the child boundary as its code (`ING_PARSE_FAILED`, `ING_UNSUPPORTED_FORMAT` or `ING_FILE_ENCRYPTED`) with `detail` `{format_id, cause, exception}`. `cause` is the parser's own cause when it is on the fixed list of parser causes (for example `archive_ratio`, `not_a_zip`, `malformed_xml`, `password_required`), else `exception`. No free text and no other detail key crosses."
- **ING-022 / ING-116, a clarification:** "A PDF whose encryption sniffing cannot check (revision 6) is handed to the PDF parser. The parser opens it with the empty user password, so a file with only an owner password is parsed. One that needs a user password raises `ING_FILE_ENCRYPTED` and is recorded as skipped `encrypted`."
- **DAT-003 or section 10.1, for the XMP note:** "An XMP stream `pypdf` cannot decode (a filter or security handler it does not support) leaves the XMP fields null with the warning `xmp_unreadable`."

## 9. CH rows

| CH | Files | Change | Why |
|---|---|---|---|
| CH-116 (written) | `docs/specs/03-ingestion.md` (ING-352) | Adds `ING_FILE_ENCRYPTED`: an encrypted file whose text cannot be read without a password; a parser raises it, it crosses the parse child's boundary, and the document is recorded as skipped `encrypted` (ING-022) | U11-F5 and the coordinator's revision 6 decision in U16's audit; FB-U16b |

Spec 03's status was left `approved`. The change carries the coordinator's decision. Whether it needs a `spec-reviewer` pass, or the owner's word, is the coordinator's call (`.claude/rules/specs.md`).

## 10. Not done, and hand-offs

- Nothing in the batch is left undone.
- Task 29 records `ING_FILE_ENCRYPTED` as skipped `encrypted` (the dispatch gives it that).
- Task 28 and Task 31 store `SNIFF_VERSION`. Its rise to 2 re-sniffs every stored file once, by design (ING-031, U11-R4).
- Section 7, item 6: a new parser cause must join `CHILD_CAUSES`.
- The `tests/docs/test_publishable.py` run after this report: exit 0 (recorded in the reply to the coordinator).
