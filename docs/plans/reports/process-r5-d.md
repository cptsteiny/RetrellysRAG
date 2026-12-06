# Process audit R5, group d: specs 10, 11, 12, 13, 16 (CH-007)

Documentation only. No requirement ID, meaning, key-table row, error-code table,
map range or `[LIT]`/`[CAL]` mark changed. Headers read `2026-12-05 (CH-007)`.

## Open points removed

| Spec | No. | Question in a few words | Where the answer lives now |
|---|---|---|---|
| 10 | 1 | Conditional approval and the flag | API-091 (D-055) |
| 10 | 2 | The flag as approval | API-098 |
| 10 | 3 | Pre-approval | API-098, API-091 |
| 10 | 4 | Deletion without approval | API-091 (D-055) |
| 10 | 5 | Loose owner descriptions | Section 12 parameter tables (API-011) |
| 10 | 6 | One tool, unrelated actions | API-091 (D-056) |
| 10 | 7 | `original_path` | `open_source` block, API-131 |
| 10 | 8 | Resources serve text only | API-131 |
| 10 | 9 | `verification` in two forms | Section 6 type table (`verification_detail`) |
| 10 | 10 | Host-delegated work and toolsets | API-110 (D-072) |
| 10 | 12, 13 | Not-found codes; access actions | Section 12 error lists, section 10 index, API-120 |
| 10 | 15 | Spec 12 and spec 16 | `config` block, section 19 |
| 10 | 16 | Structured output | API-030 |
| 10 | 18 | Hidden id through `corpus_create` | API-124 (D-068 (b)) |
| 10 | 19 | Approval requests per agent | API-004 (D-057) |
| 10 | 11, 14 | Trimmed to the current question, kept | Open points 11, 14 |
| 11 | 2 | Hook event and output | PLG-140 |
| 11 | 3 | Enabling `admin` | PLG-054 (D-072) |
| 11 | 4 | Envelope on the CLI | PLG-312, PLG-148 |
| 11 | 6 | Scout approvals | PLG-112 (D-056) |
| 11 | 7 | Delegated judging | PLG-120 |
| 11 | 8 | Distribution | PLG-160, PLG-161 (D-047) |
| 11 | 9 | Extra names | PLG-163 |
| 11 | 11 | `models update` without opt-in | PLG-272 |
| 11 | 12 | Hosts without `bin/` | PLG-014 (D-001) |
| 11 | 13 | Group with no preview | PLG-214 |
| 11 | 14 | Launcher without plugin data | PLG-037 (D-100) |
| 11 | 15 | `work_submit` and the model name | PLG-102 |
| 11 | 16 | Terminal limits | PLG-312 (D-061) |
| 11 | 19 | Setup prompts and slash commands | PLG-010 (D-073) |
| 11 | 1, 18 | Settled halves dropped; the open question kept | Open points 1, 18 |
| 12 | 1 to 4, 6, 7, 8, 10 to 17 | Settled | CFG-041, CFG-014, section 5.2 note, CFG-050, CFG-015, section 5.4, CFG-203 to CFG-205, CFG-119, CFG-004 |
| 12 | 5 | TOML writer dependency | CFG-046 |
| 13 | 1 to 9, 11 to 13 | Settled | OPS-034, OPS-088, OPS-107, OPS-161, OPS-260, OPS-134, OPS-136, OPS-138, OPS-193, OPS-135, OPS-016, OPS-089; section 1 (D-071) |
| 16 | 1, 2 | Export gate and custom-code milestones | Section 14, row "Spec 15 section 22" |
| 16 | 3, 4, 5 | `tier_set` above top tier; T0 selection; `RetrievalStats` | ESC-184 (M2 text), D-093, M1 Delivers |
| 16 | 8 | Owner questions that change milestone content | None remain; dropped |
| 16 | 9, 10, 14 | Stand-ins, ING-180, COR-087 | D-095 (M1, M2, M6 text and map rows) |

Kept, with history trimmed: spec 10 points 11, 14, 17; spec 11 points 1, 5, 10,
17, 18; spec 12 point 9; spec 13 point 10; spec 16 points 6, 7, 11, 12, 13, 15.
Spec 16 points 6 and 7 are the RDM-003 list of parts placements, which
`tests/docs/test_roadmap_rules.py` reads as item 6 up to item 7.

## Carried

- Spec 11, PLG-112. The text said each `model_assign` call needs approval and that a
  scout run asks for every draft. That contradicted D-056, so it now reads: "the
  approval that `assign` and `download` need ... A `draft` call needs no approval,
  because it assigns, downloads and spends nothing (D-056, API-091), so a scout run
  asks the user only for downloads and assignments, which the subagent never calls."
- Spec 12, section 5.2, a note under the table (no row changed): "Thread keys:
  `hardware.search_threads` governs vector search (spec 02); `hardware.threads` and
  `hardware.background_threads` govern model inference (MOD-054)."
- Spec 12, CFG-046: "The writer is `tomlkit` (MIT, pure Python, supports Python 3.12
  and 3.13; MST-022)." It was "the candidate ... the M0 plan confirms it". `tomlkit` is
  in `pyproject.toml`.
- Spec 10, API-003: "Revision 2025-06-18 is the one revision this file cites for
  protocol facts, and elicitation first appears in it. Facts about Claude Code cite
  research 06, section 2, which names no MCP revision."
- Spec 13: section 1 gains "get no tool (D-071)"; OPS-016 names `cancel_batch`
  (MOD-194); OPS-135 names the two choices of MOD-159.
- Spec 16, section 14, row "Spec 15 section 22": now states the export gate
  (SEC-290 to SEC-294) in M1, the custom-code refusal (SEC-111, SEC-112 `parts`) in M1,
  the allow-list path in M3.

## Other edits

- Inline history cut: spec 11 PLG-168 "(owner, 2026-11-21, from review R4-F5)" is now
  "(CH-007)"; spec 16 M0 status line lost "Owed before the M1 plan is approved: R4-F12
  and R3-F7"; "follow-ups from the M0 review and reconciliation" became "storage
  hardening" (M1 Delivers and the `STO 341-349` map row text); spec 13 lost "added here"
  and "(open point N)" tags; spec 16 lost the M0 risk row on the unconfirmed TOML writer.
- Header decisions added: spec 11 D-009; spec 13 D-003, D-023, D-025, D-036; spec 16
  D-034, D-042, D-046, D-082, D-110.
- Map rows touched in the `What` column only: `ING 180` and `COR 087` now cite D-095
  instead of removed open points 10 and 14; `STO 341-349` wording. No range, milestone
  or `parts` word changed.
- Dangling cross-spec citations in my files fixed: spec 10 cites CFL-111 and D-071;
  spec 11 cites STO-019, D-072, SEC section 9.2 step 8, SEC-023; spec 12 cites STO-151,
  CFG-015; spec 13 cites DAT-222; spec 16 cites SEC-320, ESC-184, spec 10 section 19.

## Citations elsewhere

Nothing outside my files cites a removed open point of specs 10, 11, 12 or 13, except:

| File:line | Cites | Should cite |
|---|---|---|
| `docs/specs/15-security-and-privacy.md:506` | "Spec 13, section 4 step 2, open point 1" | SEC-102, OPS-034, OPS-107 |
| `docs/specs/05-query-pipeline.md:466` | "spec 16 open point 9" | D-095 (c) |
| `docs/specs/07-corpora-and-subscriptions.md:567` | "spec 16 open point 14" | D-095 (a) |
| `docs/plans/2026-11-20-m0-foundation.md:82` | "spec 12 open point 5 confirmed" | CFG-046 (already cited there) |

Records that keep their old citations: `docs/prompts/kickoff-owner-questions.md`,
`docs/prompts/kickoff-finish-specs.md`, `docs/plans/reviews/*`, `docs/plans/reports/*`.

## Other notes

- RDM-141 still reads "to be stated by OPS-064; open point 15". It is an exit-criterion
  row hashed by `tests/docs/roadmap_snapshot.json` (RDM-201), so I did not edit it.
  OPS-064 now states the tolerance and spec 12 compiles the key, so spec 16 open point 15
  is kept as a one-line statement. When the owner next refreshes the snapshot, rewrite
  RDM-141 to "key `budgets.ledger.tolerance_usd`, OPS-064" and remove point 15.
- Spec 13 and spec 16 cite spec 08 open points 2, 3 and 4 and spec 16 cites spec 02
  open point 6, spec 04 point 9, spec 09 points 1 and 2, spec 14 point 4; all still
  exist at the time of writing. Another group may remove them.
- Spec 10 API-090 and spec 11 PLG-011, PLG-070 and section 7 keep "read/checked
  2026-11-14/16". They date a cited source (a `[LIT]` basis), not a change, so I left
  them.

## Checks

I had no shell tool in this session, so none of the commands could be run. They are
unrun, not failed:

- `uv run python tools/spec_check.py`
- `uv run python tools/doc_check.py decisions`
- `uv run python tools/doc_check.py open-items | grep <my files>`
- `uv run pytest -q tests/docs tests/tools tests/model tests/config tests/test_milestone_scope.py`
- `uv run python tools/trace_check.py --milestone M0`
- `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md`

Checked by reading instead:

- Decision header: every `D-NNN` cited in the body of each of my five files is named
  in its header, and every header ID is in the log.
- Open items: each of my files keeps only unsettled points, or restated placements in
  spec 16.
- Requirement IDs, map ranges, RDM rows 1xx (snapshot), the section 11.1 script and the
  key tables are unchanged.
- Spec 16 point 6 still sits before an item 7, which the roadmap-rules test needs.

The coordinator should run the six commands before committing.

## Proposed CH row

| CH-007 | 2026-12-05 | `docs/specs/10-mcp-api.md`, `11-plugin-and-cli.md`, `12-configuration.md`, `13-operations.md`, `16-roadmap.md` | Settled open points moved into the body and removed (spec 10: 1 to 10, 12, 13, 15, 16, 18, 19; spec 11: 2 to 4, 6 to 9, 11 to 16, 19; spec 12: 1 to 8, 10 to 17; spec 13: 1 to 9, 11 to 13; spec 16: 1 to 5, 8 to 10, 14). Carries: PLG-112 (`draft` needs no approval, D-056), CFG-046 (`tomlkit` confirmed), a thread-key note in spec 12 section 5.2, API-003 (MCP revision), OPS-016 and OPS-135 (cited answers), spec 16 section 14 (spec 15 milestones). Inline histories cut; decision headers completed (spec 11 D-009; spec 13 D-003, D-023, D-025, D-036; spec 16 D-034, D-042, D-046, D-082, D-110). | owner, 2026-12-05; process audit R5 |
