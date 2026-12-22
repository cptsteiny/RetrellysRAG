# M1 P2 fix batch FB-U16g: report

Task: FB-U16g, review unit U16 (Office parsers), from `docs/plans/reviews/m1-p2-u16.md`, "Re-review
of FB-U16f" (U16-X1 to X5) and "Audit of the re-review of FB-U16f" (owner, 2026-12-20: count
namespace declarations and comments as nodes, count only the parts the libraries build, a node
budget of about 1.5 million `[CAL]` checked against the parse process's memory limit, page figures
for Word's own markup). Requirements: ING-103, SEC-092 (intent), SEC-091, ING-100. Nothing
committed. Python 3.13.18 locally; the test files also run on 3.12.

## Files

| File | Change |
|---|---|
| `src/retrellysrag/ingest/parsers/office.py` | `_events` gains `declarations` (`start-ns` events, each charged); `_built_types` reads each library's `PartFactory.part_type_for` for the content types it maps to an XML part class; `_content_types` reads `[Content_Types].xml` (overrides and defaults, lowered, the last of each kept); `_built_by_library` decides per member; `_count_parts` counts only the members the library builds, and counts declarations as nodes; `_checked_core` takes the built set; `MAX_LIBRARY_NODES` 1,500,000 with its comment; module docstring; `PARSER_REVISION` "8" |
| `tests/ingest/parsers/test_office.py` | The caps test's oracle is now the library itself (`_library_members`: the parts it loads as XML parts, `[Content_Types].xml` and the relationships members), its node edits go to a part the library builds, and three rows are new; namespace probes; the V4 probes resized to the new budget; the counted-set test; the X4 test; the binary-member test moved to a member counted as built; version test "8"; a stale step count in a docstring |
| `tests/ingest/parsers/test_office_work.py` | `_charges` reads the `steps` keyword, folds a unary sign, reads a bool as its integer; `_built_types` added to `LIBRARY_ENTRY_POINTS`; docstring; planted forms |

## Items handed over

| Item | How met | Test |
|---|---|---|
| U16-X1, owner (1): declarations counted | `_count_parts` streams with `start-ns` events; each declaration is a node (and a charged step) | `test_office_library_work_is_bounded_by_its_charge__ING_103__SEC_092[docx_namespace_declarations, pptx_namespace_declarations]` (1,000 elements x 2,000 declarations, 651 KB and 642 KB; 3 million declarations is over the 1.5 million budget, so files under the review's 256 KB cannot reach it), `test_office_package_caps_are_counted_before_a_library_opens_it__ING_103[nodes_a_namespace_declaration-docx, -pptx]` |
| U16-X2, owner (1): comments and PIs counted | Already counted; now tested at the boundary | `...caps...[nodes_a_comment-*, nodes_a_processing_instruction-*]`; fault G1 fails all four |
| U16-X3 (b), owner (2): only the parts the libraries build | See "The counted set" | `test_office_only_parts_the_library_builds_are_counted__ING_103[docx_part_kept_as_bytes, pptx_xml_in_a_part_class_kept_as_bytes, docx_part_built_by_its_override, docx_part_built_by_its_extension, docx_part_built_by_its_last_override]` |
| Owner (3): budget about 1.5 million, calibrated | 1,500,000 kept; measured below, the worst passing shape 393 MiB against a limit of 512 MiB plus the input | the caps test at the boundary; the probes |
| Owner (4), U16-X3: page figures in Word's markup | Table below | measurements (scratch files, not committed) |
| U16-X4 | Test | `test_xlsx_text_after_entities_is_charged_for_its_copy__ING_103`; fault G4 fails it |
| U16-X5 | `charge(-1)`, `charge(steps=0)`, `charge(False)` refused | `test_scan_finds_a_planted_uncharged_loop__ING_103[charge_of_minus_one, charge_of_keyword_zero, charge_of_false]`; accepted: `test_scan_accepts_each_charged_form__ING_103[charge_of_keyword_steps]` |
| `PARSER_REVISION` | "7" to "8": failure behaviour changes (declarations counted, parts kept as bytes no longer counted, the budget doubled) | `test_office_parsers_declare_name_and_version_from_the_library__ING_100` |

## The counted set (owner (2): how it is determined)

The libraries build a part into a tree only when they load it and its class is an XML part:
`python-docx` and `python-pptx` choose the class with `PartFactory.part_type_for[content_type]`
(python-docx's `part_class_selector` only turns an image relationship's part into a byte part), and
read the content type from `[Content_Types].xml`: the override of the part name, compared without
case, else the default of its extension; both fill a dict in order, so the last entry of a name or
an extension wins. They also parse `[Content_Types].xml` and the relationships member of the
package and of every part they load. `_count_parts` counts:

- `[Content_Types].xml`;
- every member whose name ends in `.rels` (a superset of the relationships members the loader
  reads: it reads one for every part it loads, a byte part included);
- every member whose content type, looked up as the libraries look it up, is one that
  `_built_types` returns: the keys of the library's own `PartFactory.part_type_for` whose class
  is a subclass of its `XmlPart`. The registry is read from the installed library, so a new
  version's registrations follow it.

It does not walk relationships: a part of a built type that no relationship names is counted though
the library never loads it, so the count is a superset of what is built. Honest packages hold no
such parts. A member the library keeps as bytes is not read at all. Under this rule
`python-docx`'s template costs 23,664 nodes (the review counted 47,274 under the old rule; its
`stylesWithEffects.xml`, theme, font table and custom XML are not built). Word's built types are
the document, styles, numbering, settings, comments, headers, footers and core properties;
PowerPoint's every presentation part (slides, layouts, masters, notes, charts) but its images and
video.

The test oracle is independent of this rule: `_library_members` opens the package with the library
and lists the parts it loaded as `XmlPart` instances, with `[Content_Types].xml` and the
relationships members of the package and of each loaded part. The caps test lowers each cap to the
oracle's count and requires the package to parse at it and fail one node over.

## Red runs (step 1)

Scratch worktree at HEAD (`<scratchpad>/fb-u16g-wt`, `git worktree add --detach`, HEAD's
`office.py`, the new test files copied in; `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt>
.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 4 -q --tb=line -rfp ...`).

1. Caps, probes, scans and the new tests, 25 selected: **16 failed, 9 passed**. Failed: the ten
   `nodes_*` caps rows (HEAD counts every member, so the package is already over a budget set to
   the built parts' count: `RagError` at `office.py:361`; the namespace rows also because HEAD
   counts no declaration); the probes `docx_namespace_declarations` `overrun ... 'rss':
   107708416, 'seconds': 0.363` and `pptx_namespace_declarations` `'rss': 108642304`; the three
   X5 scan forms (`assert []`); the X4 test (its fixture: `archive_ratio`, fixed by padding). The
   nine that passed: the members and relationships rows (unchanged guards), the binary-member test,
   the accepted keyword form, and the three resized V4 probes (HEAD's 750,000 budget refuses them
   too; their red run is at 4b80c43, FB-U16f's report).
2. After padding, at HEAD: the X4 test passes (HEAD has the charge; its power is fault G4); the
   first counted-set test fails (`RagError` at `office.py:361`).
3. The parametrized counted-set test at HEAD: **4 failed** (`RagError` at `office.py:361`, each
   in the at-budget parse of the unchanged package, for the reason above). The fifth case
   (`docx_part_built_by_its_last_override`) was added later; its power is fault S7.

## Guards and planted faults

Scratch worktree at HEAD with my three files copied in; baseline `240 passed`, then `244 passed`
after the last case was added. Each fault applied alone to `office.py` and restored; `pytest -p
no:randomly -p no:cacheprovider -n 4 -q --tb=line -rf <both files> -k <expr>`; the caps-related
expression is `package_caps or only_parts_the_library or repeated or namespace_declarations or
two_million or many_attributes or after_a_binary or counted_before`. Every fault fails (exit 1).
Worktree removed after each session.

| # | Fault | Result |
|---|---|---|
| G1 | comments and PIs not counted (`nodes += event in ("start", "start-ns")`), the review's fault | 4 failed: `nodes_a_comment-*`, `nodes_a_processing_instruction-*`, `DID NOT RAISE` |
| G4 | `_node_text`'s copy charge replaced by `pass`, the review's fault | 1 failed: `assert 1000 >= (640000 // 64)` |
| N1 | `_events(..., declarations=False)` in `_count_parts` | 12 failed (all ten `nodes_*` rows and both namespace probes) |
| N2 | declarations not counted (`nodes += event != "start-ns"`) | 12 failed (as N1) |
| S1 | every member counted (`if False:` for the built check) | 14 failed, all five counted-set cases among them |
| S2 | relationships members not counted | 15 failed (relationships rows, repeated-Id tests and probe, `nodes_*` rows) |
| S3 | `[Content_Types].xml` not counted | 10 failed (`nodes_*` rows) |
| S4 | overrides ignored | 20 failed |
| S5 | extension defaults ignored | 1 failed: `[docx_part_built_by_its_extension]` (it survived until that case was added) |
| S6 | XML part class filter off (`if True`) | 1 failed: `[pptx_xml_in_a_part_class_kept_as_bytes]` (it survived until that case was added) |
| S7 | the first content type of a name kept (`setdefault`) | 1 failed: `[docx_part_built_by_its_last_override]` (also first run in the working tree on my own file and restored, then repeated in the worktree) |
| V1 | revision "7" | 1 failed: `'7+1.2.0' == '8+1.2.0'` |

The X5 scan forms' red run is red run 1; the real module passes both scans.

Error classes: no new boundary and no new cause. Over the node budget, `document_too_large`.

## Measurements

One laptop, each file parsed once in a fresh process after a warm-up parse; time of the parse and
resident growth polled every 5 ms, in MiB. "Answer budget" means the parse ran inside
`output_budget(ANSWER_LIMIT_BYTES)` (64 MiB), as the parse child runs it. The parse process's limit
is its memory at the request plus 512 MiB (`PARSE_MEMORY_BYTES`) plus the input.

**Calibration: Word files just under the budget (1,488,000 to 1,490,000 counted nodes).**

| Shape | File | Outcome | Time | Peak |
|---|---|---|---|---|
| empty elements | 161 KB | parses | 1.72 s | 199 MiB |
| elements of three attributes | 144 KB | parses | 0.54 s | 313 MiB |
| elements of 2,000 namespace declarations | 488 KB | parses | 0.86 s | 199 MiB |
| comments | 182 KB | parses | 0.95 s | 223 MiB |
| processing instructions | 140 KB | parses | 0.93 s | 194 MiB |
| 488,778 paragraphs of 1 character, answer budget | 267 KB | `answer_too_large` | 3.13 s | 357 MiB |
| the same without the answer budget | | parses | 6.17 s | 517 MiB |
| 488,778 paragraphs of 32 characters, answer budget | 475 KB | `answer_too_large` | 3.02 s | 408 MiB |
| the same without the answer budget | | parses | 5.78 s | 606 MiB |
| 133,300 paragraphs (the most the answer allows, about 488 bytes of JSON a block) and attributes for the rest, answer budget | 179 KB | parses | 2.79 s | **393 MiB** |
| 488,778 paragraphs of 64 characters (31 million characters) | 691 KB | `document_too_large` (characters) after the tree was built | 3.79 s | 539 MiB |
| 488,778 paragraphs of 640 characters (the text term) | 4.5 MB | `document_too_large` after the tree was built | 1.68 s | 1,330 MiB |

The worst shape that parses in the child is the mixed one, 393 MiB, under 512 MiB plus its input.
The last two rows are the text the budget does not count. Their text is past
`MAX_DOCUMENT_CHARS` anyway, so the outcome is `document_too_large` either way; in the pool, the
memory limit ends the parse first, with the same cause (owner, 2026-12-20: the limit bounds the text
term).

**Honest Word files in Word's own markup (U16-X3's method).** Paragraphs carry `w14:paraId`,
`w14:textId` and three `w:rsid*` attributes, a `w:pPr` with spacing and justification; runs carry
`w:rsidR` and `xml:space`; prose pages are about 500 words (five paragraphs of six runs and two
`w:proofErr` pairs); table pages are 40 rows by 7 columns of figures, each cell with `w:tcW` and a
right-justified paragraph, each row with `w:trPr`, the table with `w:tblLook`. Base package 23,664
nodes.

| Shape | Nodes a page | Pages at 1,500,000 | Just under (parse, answer budget) | Just over |
|---|---|---|---|---|
| styled prose (paragraph style, no run formatting) | 235 | **6,282** | 6,200 pages, 5.8 MB: parses, 1.66 s, 406 MiB | 6,350: refused, 0.45 s, 0.5 MiB |
| directly formatted prose (`w:rFonts`, `w:sz`, `w:szCs`, `w:lang` on every run) | 555 | **2,660** | 2,600, 2.6 MB: parses, 1.41 s, 343 MiB | 2,700: refused, 0.43 s |
| dense tables | 6,483 | **227** | 220, 2.8 MB: parses, 1.52 s, 334 MiB | 235: refused, 0.41 s |
| dense tables with run sizes | 7,883 | **187** | 180, 2.3 MB: parses, 1.46 s, 321 MiB | 195: refused, 0.45 s |

My markup gives a little more per table page than the reviewer's (6,483 against 5,270). So at the
new budget a Word file of about 190 to 230 pages of dense tables fails `document_too_large` whole.
Prose fails at 2,700 to 6,300 pages. Every honest file at the budget stays under the memory limit.

**Probes after the fix (untraced).** Word and PowerPoint, 2,000,000 empty elements (205 KB, 195
KB): refused in 0.73 s, 1.6 to 1.9 MiB. 500,000 elements of three attributes (184 KB): refused in
0.28 s. Namespace declarations (651 KB, 642 KB): refused in 0.47 s, 65 MiB; the streaming pass
holds that much, under the probe's 100 MB bound. The review's 252 MB and 1,062 MB parses are
refused the same way. On a runner twice as slow these stay under the 2 s bound, with the least
margin for the two-million-element probes (about 1.5 s).

## The `[CAL]` value

| Constant | Value | Reason |
|---|---|---|
| `MAX_LIBRARY_NODES` | 1,500,000 (was 750,000) | The owner's figure. Kept, not lowered: at the budget every node shape (194 to 313 MiB) and the worst shape that passes in the child (393 MiB) are under the limit of 512 MiB plus the input, with about 120 MiB to spare, and honest Word files at the budget take 321 to 406 MiB. Measured on one Mac; resident memory per node on Linux's allocator and the Windows commit charge may differ, so the margin is the calibration's uncertainty |

## Commands and results

- `uv run ruff check` on the three files: `All checks passed!`. `uv run ruff format --check`: `3 files already formatted`.
- `timeout 900 uv run pytest -n 4 -q -p no:randomly tests/ingest/parsers/test_office.py tests/ingest/parsers/test_office_work.py tests/ingest/test_child_causes.py`: `259 passed`.
- `timeout 1200 uv run --isolated --python 3.12 pytest -q` on the same three files: `259 passed`.
- `timeout 1500 uv run pytest -q --suite pipeline`: `1869 passed`.
- `--durations` (`-n 0`, before the last case was added): every test over 1 s is a probe marked `slow`; the two-million-element probes take 5.7 s per test (building the file, the untraced parse, then the traced pass), and the namespace probes 2.9 s.
- Collected in the two Office files: 244 tests.
- Full parallel and `--serial` runs of the whole tree: not run, because other agents work in parallel.
- `timeout 300 uv run pytest tests/docs/test_publishable.py -n 0 -q`: `167 passed`, run after this report was written.

## Deviations and assumptions

1. **The namespace probes are over 256 KB.** The review sized them at 300 elements under 256 KB
   for the 750,000 budget. At 1,500,000 the probe needs about 750 such elements, so it has 1,000
   and is bounded at 1 MB.
2. **The V4 probes are renamed and resized** (`docx_two_million_empty_elements`,
   `pptx_two_million_empty_elements`, 500,000 attribute elements, bounded at 256 KB): a million
   elements is now under the budget and parses.
3. **The counted set is a superset**, with no relationship walk: a part of a built type that no
   relationship names, and a relationships member of a part never loaded, are counted.
4. **The text of a tree is not counted.** The owner put that term on the parse process's memory
   limit. In-process with no limit, a text-heavy file past `MAX_DOCUMENT_CHARS` reached 1,330 MiB
   before its refusal.
5. **Last content-type entry wins**, as both libraries read it (python-docx's `_add_override`,
   python-pptx's dict). The first version kept the first and could have left a built part
   uncounted. Found while writing this report and fixed, with case S7.
6. **Measured on one Mac.** The 120 MiB margin at the budget is the calibration's room for other
   platforms' allocators.

## Draft spec 03 wording (ING-103, parse limits; replaces FB-U16f's node sentence)

"Before `python-docx` or `python-pptx` opens a package it is counted:
- a package of more than `MAX_PACKAGE_PARTS` members (10,000 `[CAL]`) fails `document_too_large`;
- so does one stating more than `MAX_RELATIONSHIPS` relationships (20,000 `[CAL]`);
- so does one whose members the library builds into trees hold more than `MAX_LIBRARY_NODES` nodes (1,500,000 `[CAL]`).

The built members are `[Content_Types].xml`, every relationships part, and each part whose content type the library's part factory maps to an XML part class. A node is an element, an attribute, a namespace declaration, a comment or a processing instruction. These refusals come before any part is built into a tree; a relationships part that states one `Id` twice fails `malformed_xml`. The text of the trees is bounded by the parse process's memory limit, not by the count. At the budget a Word file of about 190 to 230 pages of dense tables, about 2,700 pages of directly formatted prose or about 6,300 pages of styled prose fails `document_too_large` whole; at the budget a parse takes at most about 410 MiB."

Proposed CH row (for the spec pass; no plan, spec or kickoff text edited): `docs/specs/03-ingestion.md`
| Parse limits: the node budget 1,500,000 counting namespace declarations, comments and processing
instructions, over the members the libraries build; page figures | U16-X1, U16-X3 (owner,
2026-12-20, `docs/plans/reviews/m1-p2-u16.md`), FB-U16g.

## Not done

- Whole-tree parallel and serial runs (other agents in flight).
- Spec text: drafted above.
