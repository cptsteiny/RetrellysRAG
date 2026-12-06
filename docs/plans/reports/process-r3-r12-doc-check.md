# Process R3 and R12: `tools/doc_check.py`

Owner-approved process work (audit `docs/prompts/process-audit-2026-12.md`, R3 and R12), built from the conventions section "Tool (R3, R12)". Not a plan task. Nothing committed.

## Files

| File | Change |
|---|---|
| `tools/doc_check.py` | New. Standard library only; `check`-style functions (`open_items`, `decision_problems`) and a `main`. Reads UTF-8, prints POSIX relative paths. |
| `tests/tools/test_doc_check.py` | New. 13 tests on planted temporary trees. |
| `docs/plans/2026-11-20-m0-foundation.md` | Requirement map rows RDM-220 and RDM-221 (task 2) added after RDM-210, at the coordinator's request. The map test requires a digit task cell (`cells[1].isdigit()`), so a note such as "process tooling, CH-003" does not fit; task 2 is the tools task, as for the other RDM tool rows. |
| `docs/specs/16-roadmap.md` | Rows RDM-220 and RDM-221 added after RDM-210 in section 13; "Last changed" is `2026-12-05 (CH-003)`. |

RDM-220 and RDM-221 were free (no match for `RDM-22x` or `RDM_22x` in docs, src, tests, tools or .claude). Both fall in `RDM | 180 | 999 | M0`; no map edit.

## Requirements covered by passing tests

- RDM-220: `test_numbered_and_table_open_points_are_listed`, `test_none_and_items_outside_the_heading_are_not_listed`, `test_open_point_text_is_cut_at_100_characters`, `test_deferred_rows_open_and_closed`, `test_deferred_outcome_column_found_by_its_header`, `test_open_items_exits_zero_on_an_empty_tree`, `test_command_line_exit_codes__RDM_220__RDM_221`.
- RDM-221: `test_header_naming_an_unknown_decision_fails`, `test_header_range_names_every_number_in_it`, `test_body_citation_missing_from_header_fails`, `test_citations_in_header_open_points_quotes_and_code_do_not_count`, `test_spec_without_a_header_row_is_a_problem`, `test_decisions_clean_tree_exits_zero`, and the command-line test.

## Red run

Against a stub `tools/doc_check.py` whose `main` returns 0 and prints nothing (a bare missing module only gave a collection error):

```
FAILED tests/tools/test_doc_check.py::test_numbered_and_table_open_points_are_listed__RDM_220
FAILED tests/tools/test_doc_check.py::test_open_point_text_is_cut_at_100_characters__RDM_220
FAILED tests/tools/test_doc_check.py::test_deferred_rows_open_and_closed__RDM_220
FAILED tests/tools/test_doc_check.py::test_deferred_outcome_column_found_by_its_header__RDM_220
FAILED tests/tools/test_doc_check.py::test_header_naming_an_unknown_decision_fails__RDM_221
FAILED tests/tools/test_doc_check.py::test_header_range_names_every_number_in_it__RDM_221
FAILED tests/tools/test_doc_check.py::test_body_citation_missing_from_header_fails__RDM_221
FAILED tests/tools/test_doc_check.py::test_spec_without_a_header_row_is_a_problem__RDM_221
FAILED tests/tools/test_doc_check.py::test_command_line_exit_codes__RDM_220__RDM_221
9 failed, 4 passed
(e.g. AssertionError: assert [] == ['docs/plans/...'] ; assert 0 == 1)
```

The 4 that passed on the stub are negative cases (nothing listed, exit 0). Each was shown able to fail by mutating the real code in a scratch copy: dropping the "None." filter, dropping the level-2 restriction (after adding a `### Open points` case to the test), and dropping the header / Open points / block-quote exclusions each turned its test red. `test_open_items_exits_zero_on_an_empty_tree` only pins the exit code on an empty tree.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/tools/test_doc_check.py` | 13 passed, exit 0 |
| `uv run --isolated --python 3.12 pytest -q tests/tools/test_doc_check.py` | 13 passed, exit 0 |
| `uv run pytest -q tests/tools tests/docs` | before the plan rows: 1 failed, 332 passed, exit 1; after: **333 passed, exit 0** |
| `uv run ruff check tools/doc_check.py tests/tools/test_doc_check.py` | All checks passed, exit 0 |
| `uv run ruff format --check tools/doc_check.py tests/tools/test_doc_check.py` | 2 files already formatted, exit 0 |
| `uv run python tools/spec_check.py` | Defined 1886, undefined 0, problems 0, M0: 224, exit 0 |
| `uv run python tools/trace_check.py --milestone M0` | `untested: 0`, exit 0 |

The failure before the plan rows: `tests/docs/test_roadmap_rules.py::test_m0_plan_maps_exactly_the_m0_ids__RDM_203` — the M0 plan's "Requirement map" must list exactly the M0 IDs, and RDM-220 and RDM-221 are now M0 IDs. The coordinator then asked me to add the rows; added for `docs/plans/2026-11-20-m0-foundation.md`, after the RDM-210 row (task column: 2, the tools task, as for the other RDM tool rows; the coordinator decides):

```
| RDM-220 | 2 | tools/test_doc_check.py::test_deferred_rows_open_and_closed__RDM_220 |
| RDM-221 | 2 | tools/test_doc_check.py::test_body_citation_missing_from_header_fails__RDM_221 |
```

Both names are real, collectable, unskipped and carry their ID, so `test_m0_plan_map_rows_name_real_tests_with_their_id__RDM_203` will pass with them. The RDM-201 snapshot test still passes (section 13 is not part of the snapshot).

## Real data

`uv run python tools/doc_check.py open-items`: exit 0, **269 lines: 208 `open-point`, 61 `deferred`**.

| File | Items |
|---|---|
| specs 00..16 | 00: 3, 01: 2, 02: 21, 03: 3, 04: 14, 05: 12, 06: 14, 07: 11, 08: 9, 09: 9, 10: 19, 11: 19, 12: 17, 13: 13, 14: 12, 15: 13, 16: 15 (206) |
| `docs/plans/2026-11-29-m1-phases.md` | 2 |
| `docs/prompts/kickoff-m0-foundation.md` | 4 deferred |
| `docs/prompts/kickoff-m1-tier1-end-to-end.md` | 57 deferred (of 69 rows) |

155 of the 269 lines contain "Settled": these are settled open points kept as history. The conventions list every item that is not "None.", so they are listed; the R5 clean-up removes them, after which the count should fall to roughly the 50 truly open points.

`uv run python tools/doc_check.py decisions`: exit 1, **33 problems, all "body cites D-NNN, which the header does not name"; no header names an unknown decision.**

| Location | Decision | Context | Verdict |
|---|---|---|---|
| `docs/specs/01-data-model-and-provenance.md:259` | D-030 | "decisions D-030, D-037" for `text_quote` | real gap (header omits it) |
| `docs/specs/01-data-model-and-provenance.md:310` | D-101 | bytes "written in D-101's form" | real gap |
| `docs/specs/02-storage.md:67` | D-024 | `profiles` table | real gap (observes) |
| `docs/specs/02-storage.md:187` | D-022 | bm25 weights | real gap (observes) |
| `docs/specs/03-ingestion.md:225` | D-038 | no automatic downloads | real gap (observes) |
| `docs/specs/03-ingestion.md:261` | D-010 | consent | real gap (observes) |
| `docs/specs/03-ingestion.md:383` | D-022 | ING-253 half-embedded corpus | real gap |
| `docs/specs/03-ingestion.md:450` | D-033 | embedding throughput | real gap (observes) |
| `docs/specs/03-ingestion.md:515` | D-041 | milestones section | real gap (observes) |
| `docs/specs/05-query-pipeline.md:318` | D-022 | QRY-170 T0 | real gap |
| `docs/specs/05-query-pipeline.md:342` | D-013 | semantic cache keeps conflicts | real gap (observes) |
| `docs/specs/05-query-pipeline.md:453` | D-041 | "## 19. Milestones (D-041)" | real gap (observes) |
| `docs/specs/06-escalation-and-diagnostics.md:210` | D-022 | lazy asset switches | real gap |
| `docs/specs/07-corpora-and-subscriptions.md:549` | D-036 | calibration from real use | real gap (observes) |
| `docs/specs/08-conflict-resolution.md:470` | D-028 | CFL-213 `nli` weights | real gap |
| `docs/specs/08-conflict-resolution.md:484` | D-041 | milestones | real gap (observes) |
| `docs/specs/09-models-and-providers.md:235` | D-022 | lazy start | real gap |
| `docs/specs/09-models-and-providers.md:360` | D-026 | MOD-140 background job | real gap (observes) |
| `docs/specs/09-models-and-providers.md:582` | D-041 | "## 19. Milestones (D-041)" | real gap (observes) |
| `docs/specs/11-plugin-and-cli.md:45` | D-009 | PLG-011 licence | real gap (observes) |
| `docs/specs/13-operations.md:66` | D-003 | paid step in a query | real gap |
| `docs/specs/13-operations.md:66` | D-036 | same line | real gap |
| `docs/specs/13-operations.md:123` | D-023 | OPS-052 host-delegated work | real gap |
| `docs/specs/13-operations.md:410` | D-025 | OPS-263 uninstall | real gap |
| `docs/specs/14-evaluation-and-telemetry.md:67` | D-025 | EVL-014 user-level store | real gap |
| `docs/specs/14-evaluation-and-telemetry.md:462` | D-026 | `eval_run` background job | real gap (observes) |
| `docs/specs/15-security-and-privacy.md:432` | D-074 | `.dataset` purpose | real gap |
| `docs/specs/15-security-and-privacy.md:484` | D-041 | "## 22. Milestones (D-041)" | real gap (observes) |
| `docs/specs/16-roadmap.md:113` | D-034 | risk row | real gap (observes) |
| `docs/specs/16-roadmap.md:113` | D-046 | risk row | real gap (observes) |
| `docs/specs/16-roadmap.md:138` | D-082 | risk row, 0.05 margin | real gap (observes) |
| `docs/specs/16-roadmap.md:183` | D-042 | risk row, community pass | real gap (observes) |
| `docs/specs/16-roadmap.md:310` | D-110 | map row STO-347 | real gap (newest decision not added to the header) |

All 33 are body citations in requirement rows, design text, risk tables or "Milestones (D-041)" headings, not in quoted history or open points; none is a false positive of the rule's stated exclusions. Most are decisions the spec relies on but another spec implements, so the fix is to add them to the header's "observes" list. No tightening was needed: the exclusions (header, Open points, block quotes, code blocks) were already in the first version. Spec headers were not edited. One "problem per decision per spec" is printed, at its first body citation.

## Deviations and assumptions

1. **"Open points" heading.** Conventions: "under a '## Open points' heading". The tool matches a level-2 heading whose title is "Open points", optionally preceded by a section number, case-insensitive, because spec 09 uses `## 20. Open points`. A `### Open points` is not matched. The section runs to the next heading of level 2 or higher; headings inside code fences are ignored.
2. **Open point items.** A numbered item is a line starting `N.` or `N)` with no indentation; continuation lines and nested lists are not items. A table item is any data row of a table in the section (header and separator rows excluded). "None." as a numbered item's text, or as a cell of a row, is skipped; a paragraph "None." is not an item.
3. **Kickoffs** are `docs/prompts/kickoff-*.md`, all of them, including finished ones (the M0 kickoff yields 4). The "Deferred findings" heading may be at any level. The outcome column is the column headed "Outcome"; with no such header, the last column. The closed words match case-insensitively at the start, with optional `**` or `__`, and as whole words ("Done" not "Doneness"). Conventions name them capitalised; case-insensitive avoids listing "done, abc123" as open.
4. **Text column** is the first 100 characters of the stripped source line (the whole row for a table).
5. **"A quoted history" (conventions, RDM-221)** is read as a Markdown block quote (`>` lines); code blocks are also excluded. The header is everything before the first level-2 heading, so a decision in the title or another header row does not count as a body citation. Ranges `D-a to D-b` in the header are expanded.
6. **A spec with no "Implements decisions" row** is itself a problem (`path:1`). Only `docs/specs/[0-9]*.md` are checked (README excluded), as `spec_check.py` does.
7. **Exit status 2** when `--root` has no `docs/` directory, or (for `decisions`) no decision log or no specs, with a message on stderr. Conventions state only 0 and 1.
8. Neither command prints a summary line; the conventions specify only the item and problem lines.

## Not done

- `docs/changes.md` (coordinator adds CH-003).
- The whole suite was not run (other agents in the tree); `tests/tools` and `tests/docs` were.

## Proposed CH-003 row

```
| CH-003 | 2026-12-05 | `tools/doc_check.py`, `tests/tools/test_doc_check.py`, `docs/specs/16-roadmap.md`, `docs/plans/2026-11-20-m0-foundation.md` | New tool `doc_check.py`: `open-items` lists open points and open deferred findings with file and line (RDM-220); `decisions` checks each spec's "Implements decisions" header against the decision log and the spec's body citations (RDM-221). Spec 16 gains RDM-220 and RDM-221 in the M0 range RDM 180-999; the M0 plan's map gains their rows. | Process audit R3 and R12 (`docs/prompts/process-audit-2026-12.md`); owner, 2026-12-05 |
```
