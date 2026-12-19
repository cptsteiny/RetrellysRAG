# M1 P2 FB-U17c: the per-document output budget, and U17-S2 to S5

| | |
|---|---|
| Batch | FB-U17c of `docs/plans/2026-12-10-m1-p2-ingestion.md` (Tasks 19 and 20), from `docs/plans/reviews/m1-p2-u17.md`, sections "Re-review of FB-U17b" and "Audit of the re-review of FB-U17b" |
| Scope | U17-S1 (owner's decision: an output budget charged as blocks are made), U17-S2, U17-S3, U17-S4, U17-S5 |
| Result | S1 to S5 done, tests passing on Python 3.13 and 3.12. 14 new tests, 4 changed tests (cases added). Nothing committed |
| New findings | N1 (Markdown's library tokens grow about 250 times the input, outside the output budget), N2 (Office's `replace` sites hold a block twice while the budget is open), N3 (a container of parts that were never charged is walked in full). See "New findings" |

## Items from the audit and how each was met

| Item | What changed | Tests |
|---|---|---|
| U17-S1, owner's decision | One central mechanism in `ingest/blocks.py`. While `output_budget(limit)` is open, every object of the block model (`Region`, `TableCell`, `TableGrid`, `Figure`, `RawDate`, `Block`, `ParseResult`) is charged in `__post_init__`, so every parser is covered without editing it: Office, PDF and code included. The charge is the object's exact size in the answer's JSON (`json_size`: escapes, UTF-8, every repeated field such as a heading path, `native.columns` or `native.spine_item` on each block that holds it). Parts still charged on their own (a table's cells, a block's grid, a result's blocks) are taken in rather than charged again, so each object in the answer counts once for each place it appears. A dropped object gives its charge back in `__del__`. `superseded(old, **changes)` gives it back before the replacement is made. Past the limit the object is not made: `RagError` `ING_PARSE_FAILED`, cause `answer_too_large`. The budget then stays passed, so every later charge fails too. `parse_child.run_request` opens the budget at `ANSWER_LIMIT_BYTES` around `parser.parse` and raises `answer_too_large` when the budget was passed, even if the parser caught the error | `test_csv_tables_off_wide_header_is_bounded__ING_103__ING_131` (the 64 KB probe at the real 64 MiB cap), `test_heading_path_repeats_are_charged_as_blocks_are_made__ING_103` (HTML; Markdown's failure), `test_epub_member_name_repeats_are_charged_as_blocks_are_made__ING_103`, `test_csv_tables_on_dense_grid_is_charged_as_cells_are_made__ING_103`, `test_budget_counts_what_the_parser_keeps_not_what_it_dropped__ING_103`, `test_budget_failure_holds_when_a_parser_swallows_it__ING_103`, `test_superseded_block_is_not_charged_twice__ING_103`, `test_shared_parts_are_charged_once_for_each_place_they_appear__ING_103`, `test_html_blocks_are_charged_once_as_they_are_built__ING_103`, `test_rtf_flagged_paragraph_is_charged_once__ING_103` |
| U17-S1, the final encoding | `blocks.encode_json(result, limit, head, tail)` writes the answer one block and then one result field at a time. For each piece it first counts the exact size (`_field_size`, never built) against the room left, and only then builds that piece with `json.dumps(_plain(piece))`. No `to_json` copy of the whole result exists. `parse_child._encode_answer(result)` wraps it with `{"ok": true, "result": ` and `}`. The output is the same bytes as one `json.dumps` of `to_json`, and a non-JSON value raises the same exception type as before | `test_answer_under_the_cap_is_byte_identical_to_the_old_encoding__ING_103` (13 parsers' documents, and 60 random results with every field set: bytes equal to the old encoding; `json_size` equals the encoded length; the budget's count after a parse equals the result's size), `test_answer_that_is_not_json_fails_as_before__ING_103`; the three FB-U17b tests in the file still pass |
| U17-S4 | Each string's escaped size is counted before it is built: `_text_size` adds 1 byte for each `"`, `\`, `\n`, `\r`, `\t`, `\b` and `\f`, and 5 for each other control character, with UTF-8 counted in 1 MiB slices for non-ASCII text | `test_control_characters_are_counted_escaped_before_they_are_built__ING_103` (the reviewer's 9.5 MiB `\x01` file: `answer_too_large`, traced peak 19 MiB, under 96; it was 188 MiB before); `test_encoder_counts_an_escaped_string_before_building_it__ING_103` (a result made outside the budget whose text, or whose one block, holds 12 MiB of `\x01`: refused with under 8 MiB traced) |
| `ANSWER_LIMIT_BYTES` once | Defined in `parse_child`. `parse_pool` now sets `ANSWER_LIMIT_BYTES = parse_child.ANSWER_LIMIT_BYTES` (it already imports the child module, so this adds no cycle) | `test_child_answer_bound_is_the_pools_and_holds_memory_at_it__ING_103` (unchanged; it checks they are equal) |
| U17-S2 | Tests only. `TOKENIZER_REFUSED` gains `</script/>` and `</style/>` followed by a bomb (S-f, S-h, the two N1 bypass faults). `TOKENIZER_READ` gains the reviewer's S-e, S-m, S-g and S-s probe pages, each with `<p>kept</p>` first. The CSS comment test gains `display:none; /*/ display:block` (S-o: an open comment hides the rest). Every page is checked against libxml2 by the test's existing preconditions | `test_html_prescan_follows_the_tokenizer_states__ING_103`, `test_html_unterminated_css_comment_is_linear__ING_103__ING_095` (changed) |
| U17-S3 | In `rtf._drop_hidden`, `\binN` matches in lower case only (`word == "bin"`), as RTF and `_balanced` read it. Inside hidden text that is not an ignorable destination, the control word and its N data characters are dropped with the run, and the data counts as the run's text. Elsewhere the data is kept as before | `test_rtf_bin_data_is_skipped_in_hidden_and_visible_text__ING_095` (changed: the reviewer's probe (a) gives no `SECRET`, `hidden_dropped=1` and the paragraph flagged; probe (b), balanced form `{\rtf1 A {\v\BIN1 } SECRET B\par}`, reads `SECRET B` with no warning) |
| U17-S5 | `html._LENGTH` accepts an exponent (`e`, an optional sign, digits). `_PX_PER` adds `in` 96, `pc` 16, `cm` 96/2.54, `mm` 96/25.4 and `q` 96/101.6, and states `pt` as 96/72. Other units, such as `%`, `vw` and `ch`, are still read as visible | `test_html_offscreen_is_left_or_top_of_an_absolute_or_fixed_box__ING_095` (changed: 20 cases added on both sides of the limit for each unit and exponent form, plus `vw`) |

## The invariant, case by case

The values come from a fresh process per probe through `parse_child._answer`: resident-set growth sampled every 2 ms first, then the traced peak (script `measure.py` in the session's scratch folder). "Before" means HEAD (f56fc90 plus later commits, which leave these files unchanged), run in a scratch worktree.

| Probe | Cap | Before: traced / RSS growth | After: traced / RSS growth | Test bound |
|---|---|---|---|---|
| CSV, tables off, 16,000 one-letter names and 16,000 records (64,000 bytes) | 64 MiB | 4,185 MiB RSS in 25 s (re-review); the test hit the 120 s timeout inside `to_json` | 107 MiB / 113 MiB, 0.2 s | traced under 3 x cap, RSS under 4 x cap + 32 MiB |
| HTML: 100,000-character `<h1>` and 40,000 paragraphs | 8 MiB | 75 / 98 MiB | 1 / 18 MiB | same rule (the test uses a 4 MiB cap: 72 MiB traced before) |
| EPUB: 30,000-character member name and 40,000 paragraphs | 8 MiB | 74 / 94 MiB | 3 / 16 MiB | same rule (the test uses a 4 MiB cap: 71 MiB before) |
| CSV, tables on, dense: 300 columns with 20-character names, 300 records of empty fields | 4 MiB | 43 / 49 MiB | 9 / 14 MiB | same rule |
| Text: 9.5 MiB of `\x01` (U17-S4) | 64 MiB | 188 / 184 MiB | 19 / 13 MiB | traced under 96 MiB |

The CSV probe at the real cap uses 107 MiB, not the "under 64 MiB" of the reviewer's suggested exit test. A record block's `columns` list holds 8 bytes of pointer for each name, while the name costs 5 bytes of JSON (`"a", `). So the memory a charge covers is up to about 1.6 to 3 times the charge. That is the "small multiple" of the owner's invariant, and the tests bound it at 3 times the cap (traced).

Ordinary documents cost about the same as before. Best of three runs through `_answer`, before and after: a 2.3 MB SQL file 0.37 and 0.42 s; a 1.2 MB HTML page with 5,000 tables 0.64 and 0.81 s; a 0.9 MB Markdown file 0.71 and 0.77 s; a 7.4 MB text file 1.04 and 1.19 s; a 1.8 MB CSV of 100,000 rows (`answer_too_large` both times) 5.39 and 1.47 s.

## Error classes at the new boundaries

| Boundary | Error | Class |
|---|---|---|
| A charge past the budget (`blocks._charge`) | `RagError` `ING_PARSE_FAILED`, `answer_too_large` (on `CHILD_CAUSES`) | Fail the document, not retried (the pool's existing row for `answer_too_large`) |
| A parser that swallowed that error | `run_request` raises the same error | Fail |
| The encoder, a piece past the limit | the same error | Fail |
| The encoder, a value that is not JSON | `ValueError`, or `UnicodeEncodeError` for a lone surrogate, as before | `exception`, fail (unchanged) |
| A size estimate of a value `to_json` refuses | none: counted as 0, or approximated for an integer past Python's digit limit, so a charge never raises anything but `answer_too_large` | the encoder raises later, as before |

## Files changed

- `src/retrellysrag/ingest/blocks.py`: the budget (`OutputBudget`, `output_budget`, `_charge`, `_refund`, `superseded`), the sizes (`json_size` and helpers), the encoder (`encode_json`), `__post_init__` and `__del__` on the seven classes, and the module docstring.
- `src/retrellysrag/ingest/parse_child.py`: the budget in `run_request`, `_encode_answer` through `encode_json`, the docstring and the `ANSWER_LIMIT_BYTES` comment.
- `src/retrellysrag/ingest/parse_pool.py`: the `ANSWER_LIMIT_BYTES` line only.
- `src/retrellysrag/ingest/parsers/html.py`: S5 units and exponent, docstring, `superseded` in `Builder.add` and `Builder.vanished`, revision.
- `src/retrellysrag/ingest/parsers/rtf.py`: S3, docstring, `superseded` in `_flagged`, revision.
- Tests: `tests/ingest/test_parse_child.py` (12 new tests), `tests/ingest/parsers/test_html.py` (1 new test, 3 changed), `tests/ingest/parsers/test_rtf.py` (1 new test, 1 changed).
- No spec, plan, kickoff or `docs/changes.md` edit, so no CH row is proposed.

## Parser revisions (ING-105)

| Parser | Revision | Why |
|---|---|---|
| `html` | 3 to 4 | S5: more off-screen boxes are dropped and counted |
| `epub` | 3.1 to 4.1 | follows `html.PARSER_REVISION` (no edit to `epub.py`) |
| `rtf` | 3 to 4 | S3: hidden `\binN` data dropped and counted; `\BIN` read as an unknown word |

The budget and the encoder change no successful output (byte-identical), so no other revision changes.

## Requirement IDs covered by passing tests

ING-103 (the answer bound as an output budget, the encoder), ING-131 (the CSV probe with tables off), ING-095 (S3, S5, S-o). The trace names are in the test names above.

## Red runs

The new tests in the main tree, against HEAD's source (before any `src/` edit):

```
test_heading_path_repeats_are_charged_as_blocks_are_made__ING_103      AssertionError: 76 MiB traced, cap 8 MiB
test_epub_member_name_repeats_...                                       AssertionError: assert {...'archive_ratio'} == {...'answer_too_large'}
                                                                        (the fixture compressed too well; after the fix to the fixture: 77 MiB traced, cap 8 MiB)
test_csv_tables_on_dense_grid_is_charged_as_cells_are_made__ING_103    AssertionError: 117 MiB traced, cap 8 MiB
test_control_characters_are_counted_escaped_before_they_are_built      AssertionError: 188 MiB traced
test_encoder_counts_an_escaped_string_before_building_it               AssertionError: 144 MiB traced
test_budget_failure_holds_when_a_parser_swallows_it                    AttributeError: ... no attribute 'output_budget'
test_answer_under_the_cap_is_byte_identical_...                        AttributeError: ... no attribute 'output_budget'
test_superseded_block_..., test_shared_parts_...                       AttributeError: ... no attribute 'output_budget'
9 failed, 5 passed, 1 deselected
test_csv_tables_off_wide_header_is_bounded__ING_103__ING_131           Failed: Timeout (>120.0s) from pytest-timeout, in blocks.py:176 (`to_json`)
```

The final test files in a scratch worktree of HEAD's source (`red-final`): 13 failed, 65 passed. The scaled probes failed at the 4 MiB caps (72, 71 and 43 MiB traced), S4 at 188 and 144 MiB, the swallowing parser with `{'ok': True ...}`, the off-screen test on the new cases, and the RTF test on `'A SECRET B\n'`. The other four (`byte_identical`, `superseded`, `shared_parts`, `charged_once` in HTML and RTF) failed only with `AttributeError` on the new API. Their behaviour red is in the planted faults below: B1, B2, B5, B5h, B5r and B8 to B11.

The S2 tests pass on HEAD by design (the guards exist); their red is the planted faults. S3 and S5, against HEAD's `rtf.py` and `html.py`:

```
test_rtf_bin_data_is_skipped_...   AssertionError: assert ('A SECRET B\n' is not None and 'SECRET' not in 'A SECRET B\n'
test_html_offscreen_is_left_...    AssertionError: ... At index 15 diff: 'M26' != 'M29'; Left contains 12 more items
2 failed, 2 passed, 58 deselected
```

Two tests pass on HEAD by construction: `test_budget_counts_what_the_parser_keeps_not_what_it_dropped__ING_103` (HEAD has no budget, so nothing is held back) and `test_answer_that_is_not_json_fails_as_before__ING_103` (HEAD is the reference). Their red is the planted faults B1 and B16.

## Guards and branches, with test and mutant

| Guard (named failure) | Test | Mutant it fails on |
|---|---|---|
| Charge as each block is made (S1) | `heading_path_repeats`, `epub_member` | B13, B14 |
| Charge as each cell is made (dense table, tables on) | `dense_grid` | B12, B14 |
| A dropped object gives its charge back | `keeps_not_what`, `byte_identical` | B1 |
| Parts taken in, not charged twice | `byte_identical`, `shared_parts` | B2 |
| A swallowed trip still fails the request | `swallows` | B3 |
| A passed budget stays passed | `swallows` | B4 |
| A failed charge charges nothing | `swallows` | B15 |
| `superseded` gives the old charge back first | `superseded`; HTML and RTF `charged_once` | B5, B5h, B5r |
| Each field counted before it is built (S4) | `escaped_string_before` | B6 |
| Each block counted before it is built (S4) | `escaped_string_before` | B7 |
| Escapes counted (S4) | `control_characters`, `escaped_string_before`, `byte_identical` | B8, B10 |
| UTF-8 bytes, not characters | `byte_identical` | B9 |
| The list-of-text fast count | `byte_identical` | B11 |
| The encoder keeps `to_json`'s checks | `not_json` | B16 |
| Pre-scan: `/` ends a raw-text end tag's name (N1 bypass) | `tokenizer_states` | S-f, S-h |
| Pre-scan tokenizer states | `tokenizer_states` | S-e, S-m, S-g, S-s |
| An open CSS comment hides the rest | `css_comment` | S-o |
| Hidden `\binN` data dropped and counted; `bin` in lower case only | `bin_data` | S3a, S3b |
| Off-screen units and exponent | `offscreen_is` | S5a to S5f |

## Planted faults

Each fault ran in a scratch worktree of HEAD (`git worktree add --detach <scratch>/fb-u17c-wt HEAD`), with this batch's five source files and three test files copied in. The worktree's `retrellysrag` was the one imported, and the baseline passed (79 passed in the three files). One textual edit was made at a time and restored by the script. The command, from `<wt>`, was `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<wt>/src:<wt> <repo>/.venv/bin/python -m pytest -p no:randomly -p no:cacheprovider -n 0 -q --tb=line <test file> -k <selector>` with a 300 s limit. B16 ran the same way in a second worktree (`fb-u17c-wt2`). Both worktrees are removed.

| Fault (one-line change) | File | Test file, `-k` | Result |
|---|---|---|---|
| B1 `_refund` never refunds (`if False:`) | `blocks.py` | `test_parse_child.py`, `keeps_not_what or byte_identical` | 2 failed (`AssertionError: html`: the count is over the result) |
| B2 a pending part is not taken in | `blocks.py` | same, `byte_identical or shared_parts` | 2 failed |
| B3 `run_request` ignores a passed budget | `parse_child.py` | `swallows` | 1 failed (`{'ok': True ...}`) |
| B4 no sticky trip in `_charge` | `blocks.py` | `swallows` | 1 failed (DID NOT RAISE) |
| B15 a failed charge stays counted | `blocks.py` | `swallows` | 1 failed (`1049047 < 1048576`) |
| B5 `superseded` keeps the old charge | `blocks.py` | `superseded` | 1 failed (`RagError` at the tight budget) |
| B5h `Builder.add` back to `replace` | `html.py` | `test_html.py`, `charged_once` | 1 failed (`RagError`) |
| B5r `_flagged` back to `replace` | `rtf.py` | `test_rtf.py`, `charged_once` | 1 failed (`RagError`) |
| B6 result field not counted before it is built | `blocks.py` | `escaped_string_before` | 1 failed (144 MiB traced) |
| B7 block not counted before it is built | `blocks.py` | same | 1 failed (162 MiB traced) |
| B8 escapes not counted | `blocks.py` | `byte_identical or control_characters or escaped_string_before` | 3 failed |
| B9 UTF-8 counted as characters | `blocks.py` | `byte_identical` | 1 failed |
| B10 a control character's escape counted as 2 bytes, not 6 | `blocks.py` | `byte_identical or control_characters or escaped_string_before` | 3 failed |
| B11 the list-of-text count at 3 bytes a name | `blocks.py` | `byte_identical` | 1 failed |
| B12 `TableCell.__post_init__` charges nothing | `blocks.py` | `dense_grid` | 1 failed (13 MiB traced, cap 4) |
| B13 `Block.__post_init__` charges nothing | `blocks.py` | `heading_path_repeats or epub_member` | 2 failed (24 MiB traced, cap 4), 27.9 s. At a cap of 8 MiB, an earlier form of these tests passed under this fault, so both now use 4 MiB |
| B14 no budget in the child (`output_budget(2**62)`) | `parse_child.py` | `heading_path_repeats or epub_member or dense_grid` | 3 failed |
| B16 blocks written with `dataclasses.asdict`, without `_plain`'s checks | `blocks.py` | `not_json` | 1 failed (`{1: 'x'}` accepted) |
| S-f `_DELIMITERS` without `/` | `safe_lxml.py` | `test_html.py`, `tokenizer_states` | 1 failed (DID NOT RAISE) |
| S-h `_RAW_END` lookahead without `/` | `safe_lxml.py` | same | 1 failed (DID NOT RAISE) |
| S-e `escaped, pos = True, at + 4` | `safe_lxml.py` | same | 1 failed (`RagError` on a read page) |
| S-m `-->` ends only a single escape | `safe_lxml.py` | same | 1 failed |
| S-g `plaintext` body read as markup (`continue`) | `safe_lxml.py` | same | 1 failed |
| S-s form feed not white space | `safe_lxml.py` | same | 1 failed |
| S-o comment end searched from `start + 1` | `html.py` | `css_comment` | 1 failed (`S7` read) |
| S3a hidden `\bin` data kept (`if False:`) | `rtf.py` | `test_rtf.py`, `bin_data` | 1 failed (`'A SECRET B\n'`) |
| S3b `bin` matched in any case | `rtf.py` | same | 1 failed (`'A \n'`) |
| S5a no exponent | `html.py` | `test_html.py`, `offscreen_is` | 1 failed |
| S5b `cm` at 1 px | `html.py` | same | 1 failed |
| S5c `q` at a millimetre | `html.py` | same | 1 failed |
| S5d `pc` at 12 px | `html.py` | same | 1 failed |
| S5e `in` not in the table | `html.py` | same | 1 failed (`KeyError: 'in'`) |
| S5f `mm` at 1 px | `html.py` | same | 1 failed |

## Commands run (Python 3.13 unless stated)

| Command | Result |
|---|---|
| `uv run ruff check` on the 8 files | All checks passed (exit 0) |
| `uv run ruff format --check` on the 8 files | 8 files already formatted (exit 0) |
| `uv run ruff check src/retrellysrag/ingest/ tests/ingest/` | All checks passed (exit 0), at the time it ran |
| `uv run pytest --suite pipeline -q` | 5 failed, 1687 passed (exit 1). All five failures are in `tests/ingest/parsers/test_office.py` and `test_office_work.py`, which FB-U16e is editing along with `office.py` (uncommitted, not mine). With HEAD's `office.py` and Office tests plus this batch's source, those two files pass: 130 passed in a scratch worktree |
| `uv run pytest --serial --suite pipeline -q` | 4 passed, 3937 deselected |
| `uv run --isolated --python 3.12 pytest -q -p no:randomly` on `test_parse_child.py`, `test_html.py`, `test_rtf.py`, `test_epub.py`, `test_csv.py`, `test_parse_pool.py`, `test_child_causes.py` | 171 passed (exit 0) |
| `uv run pytest -n 0 tests/ingest/test_parse_child.py --durations` | 15 passed in 2.5 s; slowest 0.72 s (`dense_grid`), none over 1 s, so no new `slow` marker |
| `uv run pytest tests/docs/test_publishable.py -n 0 -q` (after this file was written) | 167 passed |
| `uv run pytest --suite docs -q` (after this file was written) | 696 passed (exit 0) |

Other agents work in this tree, so I did not run the whole tree (`uv run pytest`).

## New findings

| ID | Finding | Action |
|---|---|---|
| N1 | **Markdown's library tokens grow about 250 times the input, before any block.** `markdown-it` builds every token first: 40,000 paragraphs of `x` (a 220 KB body) take 54 MiB traced in `MarkdownIt.parse`. At that rate a 10 MB file of short paragraphs needs about 2.5 GB, and ING-020's 100 MiB file about 25 GB (macOS sets the child no memory limit; Linux and Windows fail it at 2 GiB as `exception`). The output budget cannot see this memory: it is the input's, not the answer's. The same probe at HEAD: 76 MiB | Not fixed (outside the budget's reach and this batch's scope). It breaks the owner's invariant for Markdown, so it goes to the coordinator. Options: bound the token count (or the paragraph count) before `parse`, or parse in sections. The scaled test checks only Markdown's failure |
| N2 | **Office holds a block twice while the budget is open.** `office.py` (at HEAD) replaces blocks with `dataclasses.replace` while the old one is still alive: `Builder.add` (`replace(block, native=native)`, line 479), `Builder.vanished` (486) and the table text pass (`blocks[at] = replace(blocks[at], text=text)`, 586). For that moment both are charged. A document with one table block over about half the 64 MiB cap can then fail `answer_too_large` although its answer fits. HTML and RTF had the same pattern and now use `blocks.superseded` | For the owner of `office.py` (FB-U16e): use `blocks.superseded` at those three sites. A test of the form of `test_html_blocks_are_charged_once_as_they_are_built__ING_103` would fail on each |
| N3 | A container whose parts were never charged on their own is charged by walking them in full. This happens for parts made outside the budget, or parts taken into an object that was dropped while they lived on (the known limit in the `blocks.py` docstring). Under fault B13 a `ParseResult` of 40,000 uncharged blocks, each with a 100 KB heading, took 28 s to measure. In production every part is charged as it is made, so this is not reached | Note |
| N4 | The resident-set bound in the tests is sampled in the test process: memory freed by earlier tests can be reused, so the growth reads low. The traced bound is the strict one; the RSS bound catches the C libraries' memory, and failed on HEAD under B14 | Note |

## Deviations and assumptions

1. **Refunds.** The owner's decision says each block is "charged ... at the moment the parser makes the block". I also give a dropped object's charge back (`__del__`, `superseded`), so the budget counts what is alive. Without refunds, HTML (every block is made, then `replace`d with its `native`) would count every block twice and fail documents whose answer is half the cap. The count after a parse equals the result's encoded size (`byte_identical` checks this for 13 parsers). The memory a charge covers is what is alive, which is what the invariant needs.
2. **Every object of the model, not only blocks.** Cells, grids, regions, figures, dates and the result are charged too ("any other per-block field"). A dense CSV with tables on builds its cells before its first block, and a charge on blocks alone would come after that memory. Parts are taken in, not charged twice.
3. **The bound in the S1 test** is "traced under 3 times the cap" (107 MiB measured), not the reviewer's "under 64 MiB" (see "The invariant"). The owner's invariant asks for "a small multiple of the 64 MiB cap".
4. **The final encoding copies one block at a time.** It counts a piece's exact size first, then builds that one piece with `json.dumps(_plain(piece))` (the C encoder) and writes it. The brief forbids "a to_json copy of every block before counting". This keeps at most one piece's copy, which is never larger than the room left, and is faster than FB-U17b's pure-Python `iterencode`.
5. **The budget's limit is `ANSWER_LIMIT_BYTES` for the result alone.** The answer's 24-byte wrapper is counted by the encoder, which still checks the exact total.
6. **`run_request` holds the budget around `parser.parse` only.** The warnings of the parser choice are added after it closes. So `InlineParseRunner`, which calls `run_request`, is bounded the same way.
7. **S3 applies to hidden text outside ignorable destinations.** Inside a `\*` or picture group the data is kept as before: the library drops that group, and the walker already treats its tokens as ignorable.
8. **S5: `pt` is now written 96/72** (the same value as 4/3). `-750pt` is exactly 1,000 px and hides, as the rule's "at or below" says.
9. The S2 pages for S-e and S-m put the bomb inside one attribute's value, so "kept" is checked in the text and libxml2's reading is checked by the test's existing precondition (one attribute, no bomb).

## Proposed for spec pass 2 (no spec edited here)

- **ING-103, the answer bound** (replacing FB-U17b's wording): "A parse child charges every block, cell and other part of the result to one output budget of `ANSWER_LIMIT_BYTES` (64 MiB `[CAL]`) as the parser makes it. The charge is the part's size in the answer's JSON, repeated fields included (heading path, column names, member name, `native`). A part taken into another is counted once for each place it appears, and a dropped part gives its charge back. Past the budget the document fails `ING_PARSE_FAILED`, cause `answer_too_large`, before more is built, even when the parser catches the error. The answer is then written one block at a time, each piece's size, escapes included, counted before it is built. A parse's memory for its output therefore stays within a small multiple of the cap for every parser and setting."
- **ING-095 / ING-333, the off-screen rule**: "after unit conversion" means `px`; `cm`, `mm`, `q`, `in`, `pt` and `pc` at CSS's 96 px to the inch; `em` and `rem` at 16 px; a bare number as pixels; a number may have an exponent. Other units (`%`, viewport and font-relative units other than `em` and `rem`) are read, and ING-333 names them as a limit.
- **Spec 03 section 8.3, RTF row**: hidden text includes the data of a `\binN` inside it; control words are case-sensitive.
- N1 (Markdown token memory) needs a requirement of its own if the coordinator defers it.

## Not completed

- Nothing in scope is left.
- N1 and N2 are outside this batch's files or scope, and go to the coordinator.
