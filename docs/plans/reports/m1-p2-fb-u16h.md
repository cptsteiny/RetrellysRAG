# M1 P2 fix batch FB-U16h: report

Task: FB-U16h, review unit U16 (Office parsers), from `docs/plans/reviews/m1-p2-u16.md`, "Re-review
of FB-U16g" (U16-Y1 to Y4) and its audit (owner, 2026-12-21: refuse any DOCTYPE in every Office
member, found by a bounded scan of each member's bytes before `libxml2` reads it, `malformed_xml`;
V9's kept-text case becomes a refusal; the X4 test rebuilt without a DTD). Requirements: SEC-091,
ING-103, SEC-092 (intent), ING-100. Nothing committed. Python 3.13.18 locally; the test files also
run on 3.12.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | `_check_prolog` and `_Prolog` (the DOCTYPE scan), `_ascii`, `_SIGNATURES`, `_PROLOG_CHUNK`, `_MAX_DECLARATION`; `_opened` (each member scanned, then opened for `libxml2`), used by `_read_part`, `_content_types` and `_count_parts`; `_PackageCount` (the node and relationship count, shared by `[Content_Types].xml` and the other members); `_content_types` counts its nodes as it reads them and keeps only entries that name a member or a member's extension; a counted member the streaming reader cannot read now fails `malformed_xml`; `_node_text` removed (`element.text` again); `_extension`, `_lowered`; module docstring; `PARSER_REVISION` "9" |
| `tests/ingest/parsers/test_office.py` | New tests below; `test_entities_in_office_parts_are_inert__SEC_091` now requires `malformed_xml`; `SLOW_CASE_SECONDS` and `_bounded_in_child(..., seconds=)`; removed `test_xlsx_text_after_an_unexpanded_entity_is_kept__SEC_091` (V9, reversed by the owner), `test_xlsx_text_after_entities_is_charged_for_its_copy__ING_103` (rebuilt) and `test_office_parts_after_a_binary_member_are_counted__ING_103` (replaced, see "Found while fixing"); version test "9" |
| `tests/ingest/parsers/test_office_work.py` | Unchanged since FB-U16g's content (it was copied into the worktrees for the fault runs) |

The test list was compared with HEAD's after two of my edits deleted code by mistake (a splice
took out the counted-set cases and their test with the test it replaced; restored from HEAD
and re-edited): the differences are exactly the three removals above and the six new tests.

## Items handed over

| Item | How met | Test |
|---|---|---|
| U16-Y1, owner: refuse any DOCTYPE | `_check_prolog` reads each member's prolog before `libxml2` opens it (design below); any `<!` that does not open a comment, in any case, fails `malformed_xml` | `test_doctype_is_refused_in_every_member__SEC_091` (12 members: `[Content_Types].xml` and relationships parts of Word, PowerPoint and Excel, the Word body, core properties, a slide layout, the workbook, styles), with the library never opened |
| Encodings, BOMs, comments and PIs first, case | Encoding found as XML 1.0 appendix F and `libxml2` find it; one test case per branch, each both ways (the honest member parses, the same with a DOCTYPE is refused) | `test_doctype_is_refused_in_every_encoding_before_libxml2_reads_it__SEC_091[utf8, utf8_bom, utf16le_bom, utf16be_bom, utf16le_declared, utf16be_declared, utf32le_declared, utf32be_declared, latin1_declared, comment_and_pi_first, comment_across_chunks]`; `test_prologs_the_scan_cannot_read_as_ascii_markup_are_refused__SEC_091[utf7_declared, unknown_declared_encoding, doctype_in_lower_case, cdata_before_the_root, text_before_the_root]`; `test_prolog_scan_refuses_a_start_it_cannot_read__SEC_091[utf32le_bom, utf32be_bom, ebcdic]` |
| Y1 exit tests | Probes inside the watchdog | `test_office_library_work_is_bounded_by_its_charge__ING_103__SEC_092[docx_entity_references, xlsx_entity_references, docx_dtd_declarations]` (93 KB, 62 KB, 434 KB) |
| The review's three files, refused cheaply in a fresh process | Measured (below): 0.001 to 0.04 s, at most 12.5 MiB | measurements |
| V9 becomes a refusal | The kept-text test removed; `_node_text` removed (no entity reference can exist without a DTD); a DOCTYPE in the shared strings or a sheet is refused | the encoding test (sheet), `test_entities_in_office_parts_are_inert__SEC_091` |
| X4 rebuilt without a DTD | The copy left in that reader is the join of a string's runs | `test_xlsx_rich_string_join_is_charged_for_its_copy__ING_103` (fault G5) |
| U16-Y2 | `SLOW_CASE_SECONDS` (8 s) for the two two-million-element probes; memory bound kept | ten runs on the efficiency cores (below); fault C6 overruns the memory bound |
| U16-Y3 | Two rows, override and extension default in capitals | `test_office_only_parts_the_library_builds_are_counted__ING_103[docx_part_built_by_its_override_in_capitals, docx_part_built_by_its_extension_in_capitals]` (fault L3) |
| U16-Y4 | `[Content_Types].xml` counted as it is read (`_PackageCount`), and only entries naming a member or a member's extension kept | `...[docx_content_types_overrides]` (600,000 overrides, 1.6 MB); faults C1, C2 |
| `PARSER_REVISION` | "8" to "9": failure behaviour changes (DOCTYPE refused, unreadable counted members refused) and output on a file with a DTD | the version test |

## The DOCTYPE scan

`_opened(archive, name, work)` opens the member once for `_check_prolog`, then again for
`libxml2`. The scan reads the member from its start in 64 KiB chunks (`_PROLOG_CHUNK`), decoded as
`libxml2` would decode it:

- a byte order mark, which is skipped: UTF-8, UTF-16 BE or LE;
- with no mark, UTF-32 BE or LE found by `00 00 00 3C` or `3C 00 00 00`, and UTF-16 BE or LE by `00 3C 00 3F` or `3C 00 3F 00`;
- anything else is read byte for byte as an encoding that writes markup as ASCII.

It then reads up to the root element's start tag, passing white space, the XML declaration (at
most 1,024 characters, `_MAX_DECLARATION`), comments and processing instructions. A comment or PI
end split across two chunks is found: two characters are carried over.

It refuses, `malformed_xml`:
- any other `<!`: a DOCTYPE, whatever its case, or CDATA;
- a first character that is not `<`: not XML, or an encoding it does not know;
- an undecodable byte;
- on an ASCII-read member, a declared encoding that is unknown to Python or does not both write and read ASCII as ASCII.

Measured on this `libxml2` (2.14.6): it decodes UTF-7 declared on ASCII bytes and builds the DTD in
it, and Python's UTF-7 codec writes `<!DOCTYPE` as itself. So the check also requires every
ASCII byte to decode to itself, which UTF-7's `+` breaks. EBCDIC is unsupported here. `libxml2`'s
streaming reader does not read UTF-32 with a byte order mark, but its `fromstring`, which the
libraries use, does: such a member's first byte is not `<`, so the scan refuses it.

Bounded: the scan stops at the root element's start, a step is charged for each token and each
chunk, and a step for every 64 characters read. Members nobody parses (parts the libraries keep as
bytes, Excel parts the parser does not read) are not scanned: no `libxml2` reads them.

## Found while fixing: a counted member the streaming reader cannot read was skipped

`_count_parts` ended a counted member's count at its first syntax error and went on (FB-U16f's F1
behaviour). `python-docx` parses a member with `fromstring`, which reads forms the streaming
`iterparse` does not: a Word body in UTF-32 with a byte order mark is refused by `iterparse` and
built by `python-docx`. At HEAD, a 200,000-element body in that form opened in python-docx with
no node counted. Now a counted member the streaming reader cannot read fails `malformed_xml`
before the library opens the package. That form is also refused by the scan's first-character
rule, so the two guards cover each other. The old F1 test is replaced by
`test_office_counted_member_the_streaming_reader_cannot_read_is_refused__ING_103[docx_body_in_utf32, docx_member_not_well_formed, pptx_member_not_well_formed]`.
The first case is red at HEAD by its outcome (the body parses); the other two pin the new
refusal (fault F1x). Behaviour change: a package holding an XML-typed member that is not
well-formed is refused even when no relationship names it. Honest packages hold none.

## Red runs (step 1)

Scratch worktree at HEAD (`<scratchpad>/fb-u16h-wt`, `git worktree add --detach`), HEAD's
`office.py`, the new test files copied in; `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 4 -q --tb=line -rfp ...`.

1. DOCTYPE, prolog, probes, capitals, X4, two-million, 38 selected: **29 failed, 9 passed**.
   - 24 `DID NOT RAISE RagError`: the 11 encoding forms and the 12 members, each parsed at HEAD with the DTD built, plus `prolog[utf7_declared]`.
   - The SEC-091 entity test failed: HEAD parsed the files.
   - Four probes overran the watchdog: `'rss': 109395968, 'seconds': 0.060`, `105807872, 0.074`, `105168896, 0.056` (the three DTD probes) and `104988672, 2.94` (the content-types probe).
   - The nine that passed are guards on behaviour HEAD already had, shown by faults: the two capitals rows (L3), the X4 unit (G5), `prolog[unknown_declared_encoding, text_before_the_root, doctype_in_lower_case, cdata_before_the_root]` (`libxml2` refuses these itself), and the two-million probes (their red run is at 4b80c43).
2. The unreadable-member and unknown-start tests, at HEAD: **6 failed**. Three `DID NOT RAISE RagError`: the UTF-32 body parsed with the library opened, and the two not-well-formed members were skipped. Three `AttributeError` (no `_check_prolog`: API only; their behaviour is fault D3).

## Planted faults

Same worktree, my three files copied in; baselines `277 passed`, `274 passed` and then `282
passed` as tests were added. Each fault applied alone (L3 is two edits, as the review's) and
restored. The `-k` for the scan faults was `doctype or prologs or entities_in_office or
entity_references or dtd_declarations or start_it_cannot or streaming_reader_cannot`. Every fault
fails (exit 1). Worktree removed.

| # | Fault | Result |
|---|---|---|
| D1 | the scan removed (`_check_prolog` not called) | 28 failed |
| D2 | `<!` other than a comment accepted | 27 failed |
| D3 | a first character other than `<` accepted | 3 failed: `start[utf32le_bom, utf32be_bom, ebcdic]` (it survived the end-to-end cases, where this `libxml2` refuses those starts itself, so it got a direct test) |
| D4 | declared encoding not checked | 1 failed: `prolog[utf7_declared]` |
| D5 | the ASCII read-back clause removed | 1 failed: `prolog[utf7_declared]` |
| D6 | the comment branch removed | 2 failed: `comment_and_pi_first`, `comment_across_chunks` |
| D7 | a processing instruction read as the root | 16 failed |
| D8 | no carry-over between chunks | 28 failed |
| E1 to E7 | each signature removed: UTF-32 BE, UTF-32 LE, UTF-8 BOM, UTF-16 BE BOM, UTF-16 LE BOM, UTF-16 BE, UTF-16 LE | 1 failed each: its own encoding form (the honest member refused, or the DOCTYPE missed) |
| F1x | an unreadable counted member skipped again (`continue`) | 2 failed: `unreadable[docx_member_not_well_formed, pptx_member_not_well_formed]` |
| L3 | both lowerings removed (Y3) | 2 failed: the two capitals rows |
| C1 | `[Content_Types].xml` not counted | 11 failed (the `nodes_*` caps rows) |
| C2 | every content-types entry kept | 1 failed: `probe[docx_content_types_overrides]` `'rss': 104955904` |
| G5 | the join charge of `_Rich.content` removed | 1 failed: `assert 1000 >= (640000 // 64)` |
| N2 | namespace declarations not counted | 12 failed (the ten `nodes_*` rows and both namespace probes) |
| C6 | the node budget removed (Y2's mutant for the two-million probes) | 2 failed: both probes, `'rss': 111181824, 'seconds': 1.043`, the memory bound inside the 8 s time bound. The audit names N2 here, but N2 stops counting only namespace declarations, which these files do not hold: under N2 they pass, and N2 fails the namespace probes and the node rows instead |
| V1 | revision "8" | 1 failed: `'8+1.2.0' == '9+1.2.0'` |

Error classes: no new boundary, no new cause. A refused prolog and an unreadable counted member
are `malformed_xml`; over a budget `document_too_large`; both on `CHILD_CAUSES`.

## Measurements

One laptop, each file parsed once in a fresh process after a warm-up parse, inside the parse
child's 64 MiB answer budget; time of the parse, resident growth polled every 5 ms, in MiB. Before =
HEAD's `office.py` (the scratch worktree), after = the working tree.

| File (bytes) | Before | After |
|---|---|---|
| The review's Word file, `&e;x` x 3,000,000 (206,041) | 2.13 s, 810 MiB, parses | 0.001 s, 0.2 MiB, `malformed_xml` |
| The review's Excel file, the same in a sheet (174,501) | 0.66 s, 782 MiB, parses | 0.04 s, 12.5 MiB, `malformed_xml` |
| The review's 300,000 `ATTLIST` (828,228) | 0.69 s, 355 MiB, parses | 0.001 s, 0.1 MiB, `malformed_xml` |
| Probe: Word, 1,000,000 references (93,074) | 0.72 s, 273 MiB | 0.001 s, `malformed_xml` |
| Probe: Excel, 1,000,000 references (61,558) | 0.20 s, 261 MiB | 0.04 s, 12.8 MiB, `malformed_xml` |
| Probe: 150,000 `ATTLIST` (433,992) | 0.31 s, 176 MiB | 0.001 s, `malformed_xml` |
| `[Content_Types].xml`, 600,000 overrides (1,571,202), the probe | 1.27 s, 57 MiB (105 MiB in the test's child), `document_too_large` | 0.62 s, 0.9 MiB, `document_too_large` |
| `[Content_Types].xml`, 3,000,000 overrides (7,700,000), the review's | 5.21 s, 403 MiB, `document_too_large` | 0.62 s, 0.7 MiB, `document_too_large` |

Honest documents, the same outputs before and after:

| File | Before | After |
|---|---|---|
| Word 3,000 paragraphs of four formatted runs | 0.23 s, 39.5 MiB, 490,736 steps | 0.24 s, 39.6 MiB, 493,071 steps |
| PowerPoint 200 slides (839 members) | 0.084 s, 9.1 MiB, 56,115 steps | 0.093 s, 9.2 MiB, 73,932 steps (the scan's first chunk of each member) |
| Word 220 pages of dense tables in Word's markup | 1.52 s, 334 MiB | 1.53 s, 334 MiB |
| Excel ten sheets of 5,000 x 10 | 3.91 s, 191 MiB | 3.82 s, 191 MiB |
| Excel 40,000 x 26 | 7.05 s, `answer_too_large` | 6.81 s, `answer_too_large` (the child's 64 MiB answer budget, the same at HEAD; not this batch) |

## The `[CAL]` values

| Constant | Value | Reason |
|---|---|---|
| `_PROLOG_CHUNK` | 65,536 | What the scan reads at a time: one read for any real member's prolog (tens of bytes), and a bounded buffer for a long one |
| `_MAX_DECLARATION` | 1,024 | The longest XML declaration read; a real one is about 55 characters. A longer one is refused |

## Commands and results

- `uv run ruff check` on the three files: `All checks passed!`. `uv run ruff format --check`: `3 files already formatted`.
- `timeout 900 uv run pytest -n 4 -q -p no:randomly tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py tests/ingest/test_child_causes.py`: `297 passed`.
- `timeout 1200 uv run --isolated --python 3.12 pytest -q` on the same three files: `297 passed`.
- Collected in the two Office files: 282 tests.
- `timeout 1500 uv run pytest -q --suite pipeline`: `1918 passed`.
- Y2's exit test: `taskpolicy -b timeout 600 .venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q tests/ingest/parsers/test_office.py -k two_million`, ten runs on the efficiency cores with the final code: `2 passed` each, 28 to 32 s a run (a first set of ten, run while the scan's code was still changing, also passed). The untraced parse there is about 1.6 to 2.1 s (the review's figure), against the 8 s bound.
- Full parallel and `--serial` runs of the whole tree: not run, because other agents work in parallel.
- `timeout 300 uv run pytest tests/docs/test_publishable.py -n 0 -q`: `167 passed`, run after this report was written.

## Deviations and assumptions

1. **"Every Office member" read as every member a parser reads.** That is every member the
   parser or a library reads: all a Word or PowerPoint library builds (the counted set,
   `[Content_Types].xml` and every relationships part included), and every Excel part the parser
   reads. A member nobody parses is not scanned, since no `libxml2` reads its DTD.
2. **Declared encodings refused** when they are unknown to Python or do not read and write ASCII
   as ASCII (UTF-7, the ISO-2022 family), even with no DOCTYPE. Office writes UTF-8 or UTF-16.
3. **UTF-32 with a byte order mark is refused** by the scan's first-character rule rather than
   decoded: the streaming reader cannot read it anyway.
4. **A counted member the streaming reader cannot read is refused** ("Found while fixing"). This
   replaces FB-U16f's F1 behaviour, so its test is replaced.
5. **`_node_text` removed** and V9's test removed (the owner reversed V9); the X4 test now covers
   the join copy left in that reader.
6. **Y4 beyond the audit's text:** besides counting entries as they are read, only entries naming
   a member (or a member's extension) are kept. Counting alone left 500,000 entries in the dicts
   before the budget (fault C2 overruns 100 MB).
7. **Y4's committed probe has 600,000 overrides,** not the review's 3,000,000: building a 7.7 MB
   file in the test process costs about 150 MB of string. The 3,000,000 file is in the
   measurements.

## Draft spec wording (spec text not edited)

- **SEC-091** (or ING-103's parse limits): "An Office member a parser or a library reads holds no
  DTD. Its prolog is scanned before `libxml2` reads it, decoded as `libxml2` would decode it (a byte
  order mark, UTF-16 or UTF-32 found by the first characters, a declared encoding). Before the root
  element only white space, the XML declaration, comments and processing instructions are allowed.
  A DOCTYPE (in any case), any other declaration, a prolog that does not start with `<`, and a
  declared encoding that does not read and write ASCII as ASCII fail `malformed_xml`. Without a DTD
  every entity is predefined or a character reference."
- **ING-103**, replacing FB-U16g's node sentence:

  "Before `python-docx` or `python-pptx` opens a package it is counted:
  - a package of more than `MAX_PACKAGE_PARTS` members (10,000 `[CAL]`) fails `document_too_large`;
  - so does one stating more than `MAX_RELATIONSHIPS` relationships (20,000 `[CAL]`);
  - so does one whose members the library builds into trees hold more than `MAX_LIBRARY_NODES` nodes (1,500,000 `[CAL]`), counted as they are read, `[Content_Types].xml`'s entries included.

  The built members are `[Content_Types].xml`, every relationships part, and each part whose content type the library's part factory maps to an XML part class. Every node is counted: with no DTD, the elements, attributes, namespace declarations, comments and processing instructions are all the nodes a tree holds. A counted member the streaming reader cannot read fails `malformed_xml`. The text of the trees is bounded by the parse process's memory limit. At the budget a Word file of about 190 to 230 pages of dense tables, about 2,700 pages of directly formatted prose or about 6,300 pages of styled prose fails `document_too_large` whole; at the budget a parse takes at most about 410 MiB."

Proposed CH row (for the spec pass): `docs/specs/15-security-and-privacy.md` and `docs/specs/03-ingestion.md` |
SEC-091: no DTD in an Office member, the prolog scan; ING-103: every node counted, content-types
entries counted as read, unreadable counted members refused | U16-Y1, U16-Y4 (owner, 2026-12-21,
`docs/plans/reviews/m1-p2-u16.md`), FB-U16h.

## Not done

- Whole-tree parallel and serial runs, because other agents work in parallel.
- Spec text: drafted above.
