# Process audit R5, group c: clean-up of specs 04, 05, 06, 07 and 14

CH-006. Files: `docs/specs/04-retrieval-tiers.md`, `05-query-pipeline.md`, `06-escalation-and-diagnostics.md`, `07-corpora-and-subscriptions.md`, `14-evaluation-and-telemetry.md`. Every requirement keeps its ID and meaning. No status changed, no row of a requirement, configuration or error table touched, no `[LIT]` or `[CAL]` marker changed.

## Open points removed

| Spec | No. | Question | Answer now lives in |
|---|---|---|---|
| 04 | 1 | Query-time LLM role | master section 7 (`query_assist`); TIR-016, TIR-101, 7.3, 8.5, 9.5, TIR-245 |
| 04 | 2 | Indexing derived artifacts | TIR-029 (STO-096, STO-108, STO-109) |
| 04 | 3 | Communities as graph rows | 8.1 graph tables (`community` node kind), TIR-201 |
| 04 | 4 | Graph generation | TIR-142, TIR-275 |
| 04 | 5 | Reading stored vectors | section 15 needs table (`get_vectors`, STO-106) |
| 04 | 6 | Query-time LLM cache table | TIR-276 |
| 04 | 7 | Source hits | TIR-272, section 15 (EVL-046) |
| 04 | 8 | Switch keys in configuration | section 14 (`tiers.switches."<switch>"`, CFG-041) |
| 04 | 10 | `artifact_id` for several items of one chunk | TIR-201 (master section 5) |
| 04 | 11 | Consent for eager hand-offs | TIR-122, TIR-203 (D-098) |
| 05 | 1 | `answer` and step reporting in the package | QRY-124, QRY-160 (MST-089) |
| 05 | 2 | `result_cache` table | QRY-180, QRY-184 |
| 05 | 3 | Entities of chosen passages | QRY-111 (TIR-165) |
| 05 | 4 | Consent for query-time spend | QRY-040, QRY-041 (OPS-061) |
| 05 | 5 | Deep without a weak signal | 8.1 (carried), QRY-097 (D-078) |
| 05 | 6 | Signals off at T1 | QRY-080 (D-079, D-081) |
| 05 | 7 | Spec 14 record fields | QRY-210 (carried) |
| 05 | 10 | Floor without rerank | QRY-055 (D-081) |
| 05 | 12 | Judge spend and the step allowance | QRY-045 (D-081) |
| 06 | 1 | Where escalation records live | 3.1 (carried) |
| 06 | 2 | Recommendation identifier | section 10 record table (master identifier table) |
| 06 | 3 | Pilot builds while the switch is off | ESC-091 (carried), TIR-271 |
| 06 | 4 | Comparators for tiers that change the index | ESC-050 (carried), ESC-092 |
| 06 | 5 | Fusion comparison on the calibration set | ESC-075 (carried), TIR-072 |
| 06 | 6 | "Overrides in either direction" | ESC-113 (carried), D-091 |
| 06 | 7 | Signals at T1 | 5.1 rule (b) (`would_fire`, QRY-073) |
| 06 | 8 | Spec 14 interfaces | ESC-051, ESC-053, section 2 |
| 06 | 9 | `tier_set` in M2 | ESC-184, section 20 |
| 06 | 11 | Recommendations in `status` | ESC-111 |
| 06 | 12 | Changes needed in other specs | section 2, ESC-003, ESC-120 |
| 06 | 13 | Evidence in a trial at 5 % sampling | ESC-083 (carried, D-084) |
| 06 | 14 | What a lazy approval leaves undone | ESC-118 (D-094) |
| 07 | 1 | Settings writes by any process | COR-062, COR-302 |
| 07 | 2 | New registry table | section 4, COR-210, COR-240 (`link_suggestions`) |
| 07 | 3 | Configuration root for corpus-level keys | section 15 intro (carried) |
| 07 | 4 | Embedder pick with no size | 3.2 step 3, COR-010 |
| 07 | 5 | `history_searchable` turned off | section 5 table (DAT-074) |
| 07 | 6 | Switch key names | section 15 intro (carried, CFG-041) |
| 07 | 7 | High-trust cap | COR-122 (D-066), COR-096 |
| 07 | 8 | Session identifier form | section 7 agent identity row (master section 5) |
| 07 | 10 | Bad weight or tier in a stored layer | COR-120, COR-091 (D-068) |
| 07 | 11 | Hidden corpus's id through `corpus_create` | 3.2 step 1 (carried, D-068) |
| 14 | 1 | Interleaving versus "never changes the result" | EVL-050 (carried, D-083) |
| 14 | 5 | Noise margin | EVL-095 (D-082) |
| 14 | 6 | Drafter role | EVL-065 |
| 14 | 9 | Identifiers | 5.1 `golden_id`; master section 5 |
| 14 | 10 | Fetching a listed dataset | EVL-121 (D-074) |
| 14 | 11 | Overrun of an evaluation run | EVL-171 (D-085) |
| 14 | 12 | Judge determinism on the host | EVL-143, EVL-144 (D-086) |

Open points kept (unsettled): 04 nos. 9, 12, 13, 14; 05 nos. 8, 9, 11; 06 no. 10; 07 no. 9; 14 nos. 2, 3, 4, 7, 8. Each states only the current question. Each file's section begins "Numbers ... were used; they are not reused." Spec 05 no. 8 lost its dated "checked on" sentence. Spec 04 no. 13 lost its review-finding reference.

## Carried

| Spec | Where | Text added |
|---|---|---|
| 05 | 8.1 (end of the rule) | "Depth `deep` permits steps but does not force one: with no signal fired, a `deep` query runs no step unless the caller names it (QRY-097) and lists the available steps in `deeper` (D-078)." |
| 05 | QRY-210 | "`tool` (`search`, `related` or `expand`)" added to the record fields handed to spec 14. |
| 06 | 3.1 intro | "spec 02 accepts the kinds `esc_state`, `esc_probe`, `esc_decision`, `esc_recommendation`, `esc_pilot` and `esc_analysis`" |
| 06 | ESC-050 | "A T5 corpus's T4 comparator runs without LLM-extracted entities and relation edges (TIR-221). Live shadow comparison is limited for T3, because the live index keeps no text without prefixes; the pilot's paired comparison (ESC-092) gives the proof." |
| 06 | ESC-091 | "What a pilot built is used by evaluation runs and test-collection comparisons, not by live queries, while the switch is off, and it is kept when the switch is turned on (TIR-271)." |
| 06 | ESC-075 | "and reads the figures that `fusion_calibrate` reports for both methods on the half of the labelled queries it did not calibrate on (TIR-072)." |
| 06 | ESC-113 | "and no mode promotes a costly tier without asking: a standing budget for lazy work after approval and a manual `tier_set` are the more-automatic direction (D-010, D-091)." |
| 06 | ESC-083 | The open-point reference became "the sampling rate is revisited after M3's first calibration (D-084)". |
| 07 | 3.2 step 1 | "The existing ids include those of corpora hidden by an access rule: the call answers `COR_ID_EXISTS`, which reveals that the id is taken, because access rules guard against mistakes and are not a security boundary (D-068, API-124)." |
| 07 | section 15 intro | "...names `subscriptions` as the root that covers them. The tier and switch keys keep the forms `tiers.tier` and `tiers.switches."<switch>"` in every file (CFG-041)." |
| 14 | EVL-050 | "It is the one opt-in exception to MST-012's rule that evaluation never changes a result (D-083)." |

Small wording changes with no new content: citations to removed open points replaced by requirement IDs (spec 04 TIR-201; spec 06 3.1, ESC-003, ESC-092, ESC-120, section 10, section 21; spec 05 QRY-055, QRY-080). Citations of other specs' open points replaced by requirement IDs (spec 04 section 15 row; spec 05 section 20 row; spec 07 section 5 intro and section 17 rows).

## Decision headers

Added to "Implements decisions" (the body cites them): spec 05 D-013, D-022, D-041; spec 06 D-022; spec 07 D-036; spec 14 D-025, D-026. Decision header problems cannot be listed by tool here; this follows from reading each body's citations (`D-NNN` list per file) against its header, "D-a to D-b" expanded.

## Citations elsewhere

Living documents that cite a removed open point:

| File:line | Cites | Should cite |
|---|---|---|
| `docs/specs/02-storage.md:625` | "Spec 06, open point 1" | ESC section 3.1 (`eval_records` kinds) |
| `docs/specs/16-roadmap.md:736` | "Spec 06 open point 9" | ESC-184 and ESC section 20 |

Records that keep their old citations (not to edit): `docs/prompts/kickoff-owner-questions.md`, `docs/prompts/review-pass-findings.md`, `docs/plans/reviews/*`, `docs/plans/reports/*`. The kickoff and code citations of spec 04 open points 12, 13 and 14 stay valid: those points remain. Spec 16's own open points 9 to 14 (cited in spec 05 and spec 07) are not mine and were left as they are.

## Other notes

- Spec 05 QRY-064 and spec 14 "Open points" point 2 are unchanged; both are still unsettled.
- Spec 04 open point 1 said "subject to the owner's confirmation". `query_assist` is in the master spec and the decision log (line 104) and in spec 09, so I treated it as settled.
- Spec 05 section 19: the M1 and M2 rows end with `|; QRY-077 for ...` after the closing pipe, so the QRY-077 note sits outside the table. It is the existing text; reported, not fixed.
- Spec 06 section 18 row "Interleaving: minimum non-tied queries" ends with `| ESC-055 || Trial coverage; ...`: two rows are joined on one line. This is a threshold table, so I did not touch it. It looks like a missing line break.

## Checks

The shell tool was not available in this session, so none of the six commands could be run. Please run them:

- `uv run python tools/spec_check.py`
- `uv run python tools/doc_check.py decisions`
- `uv run python tools/doc_check.py open-items | grep -E "04-retr|05-query|06-esc|07-corp|14-eval"`: expect only the kept open points listed above (open-items reports every numbered open point, settled or not, so the expected lines are 04 nos. 9, 12, 13, 14; 05 nos. 8, 9, 11; 06 no. 10; 07 no. 9; 14 nos. 2, 3, 4, 7, 8).
- `uv run pytest -q tests/docs tests/tools tests/model tests/config tests/test_milestone_scope.py`
- `uv run python tools/trace_check.py --milestone M0`
- `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md`

In place of the checks I read each edited file around its edits and grepped for dates, review IDs, `now`, "settled" and "open point" in all five files.

## Proposed CH row

| CH-006 | 2026-12-05 | `docs/specs/04-retrieval-tiers.md`, `05-query-pipeline.md`, `06-escalation-and-diagnostics.md`, `07-corpora-and-subscriptions.md`, `14-evaluation-and-telemetry.md` | One-time in-place clean-up: settled open points removed with their answers carried into the body where missing (05: `deep` permits but does not force a step, D-078, and the `tool` field of the log record; 06: record kinds, comparator limits, pilot assets, fusion figures, no automatic costly promotion, D-091; 07: a hidden id through `corpus_create` answers `COR_ID_EXISTS`, D-068, and the key forms; 14: interleaving as the one opt-in exception to MST-012, D-083); inline review and open-point citations replaced by requirement IDs; decision headers completed; "Last changed" set | owner, 2026-12-05; process audit R5 |
