# Process audit R5 and R6: the M1 kickoff, the P1 plan and the phase map in place

| | |
|---|---|
| Date | 2026-12-06 |
| Source | `docs/prompts/process-audit-2026-12.md`, R5 (plan status, kickoff) and R6 (short kickoff) |
| Files changed | `docs/prompts/kickoff-m1-tier1-end-to-end.md`, `docs/plans/2026-11-29-m1-p1-storage-core.md`, `docs/plans/2026-11-29-m1-phases.md` |
| Not committed | As briefed |

## 1. Kickoff (369 lines to 159)

Rewritten in place. Sections: purpose and session setting; authority; start here; how
sessions follow each other (with a Close row pointing to `close-phase`); rules that bite
hardest; sub-agents; session limits; state; what is open (with "Deferred findings");
the next step. Length is 159 lines, of which 25 are the deferred table.

### Removed, and where its history lives

| Removed | History now in |
|---|---|
| "Planning remainder before wave 1" (done) and its SR-finding table | `docs/plans/reviews/m1-p1-spec-clarifications-review.md` (SR-1 to SR-30, "Re-review" RR-1 to RR-19) |
| "Implement the phase" (wave procedure, push after each wave) | `start-milestone` section 5; the push step now waits for the owner's CI go-ahead (rule 9) |
| "Close the phase" | `close-phase` skill (Close row of the sessions table; the next step) |
| State rows for M0, Stage A and the planning remainder | `docs/changes.md`; commit history; `m1-p1-plan-review.md`, `m1-p1-plan-review-2.md` |
| "P1 tasks" table (25 rows) | `docs/plans/reports/m1-p1-task-NN.md` per task; commits in `git log` |
| "Reviews" table (16 rows) | Each review file `docs/plans/reviews/m1-p1-r<N>-*.md`, its "Audit" and re-review sections; the plan, spec and Task 1 reviews in their files |
| "Progress reports" section | Folded into "Session limits and stalls" (keep the state current, commit) |
| 49 of the 70 rows of "Deferred findings" (closed or stale) | The review files and fix-batch reports named in each row (FB-1 to FB-14 under `docs/plans/reports/m1-p1-fb-*.md`; the spec clarification under `m1-p1-spec-clarification-*.md`; `m1-p1-sto-db-readonly.md`; `m1-p1-sto-347.md`) |
| Kickoff authority "pushing to the private remote" | Replaced by "pushing waits for the owner's CI go-ahead" |
| Start-up figures "1,138 tests", "87 of 90 untested" | Stale; dropped |

### Deferred rows closed and dropped, with the evidence checked

| Row | Why it is closed |
|---|---|
| CI red since 931d564; R1-F6; R1-F4; FB-13a `has_rows`/`live_ids`; `valid_context_prefix`; FB-1; FB-2/3/4; FB-7; R7; R8; R9; FB-9; FB-13; CI 47041552283 | Outcome already "Fixed", "Done" or closed |
| R1-F5; R7-F2 | Settled (FB-13a; D-110). RF10c-F1 stays a known limit under D-110 |
| R1-F7, R2-F5, R3-F4, R3-F6, R4-F7, R5-F7, R8-F7, FB-3 points, FB5-N1, RF11-N3, FB-5 open part, S9 | End-of-P1 spec clarification committed (a664130) and FB-13b; checked in spec 02 (section 5 `embeddings_live`, STO-094, STO-100, STO-121, STO-342, section 14 report-only reads) and spec 04 (TIR-063) |
| R1-F8, R2-F2, R4-F8, FB4-F2, R11-N4, FB9-N1, FB9-N3, R5-F6, R5-F8, Task 8 deviations 1, 2, 8, 9 | Handled by Tasks 11, 18, 20, 21 (`m1-p1-task-18.md` item 16, `m1-p1-task-21.md` items 1 and 6) and checked by R8, R9, R10 |
| FB3-F1 (recreate `embeddings_live`) | Now stated in spec 02 section 5, the `embeddings` row |
| Task 19 report (index text changes keep the old vector) | FB-13a fixed the `reembed` listing (R9-F1/F2/F7); TIR-063 (P4) states staleness for the embed job |
| Task 23: read-only `registry.db` | STO_DB_READONLY fix (`m1-p1-sto-db-readonly.md`) |
| Task 23: idle store on another thread (Windows) | R10-N3, fixed in FB-14 (re-review in `m1-p1-r10-rebuild-notice-usage.md`) |
| RF11-N1; STO_DB_READONLY paths; CI flakes STO-163, STO-193; CI 47142512846 | FB-13b, 9c4774a, FB-11; their Windows proof is folded into the check-7 row |
| DAT-104 fixture at `tests/storage/test_schema.py` | FB-13a (`line_count_of`) |
| "End-of-P1 spec clarification" (two rows); "In flight (2026-12-02)"; "CI paused" | Done, stale, or moved to "What is open" |

## 2. Open items carried (22 rows; `doc_check.py open-items` lists exactly these)

| Row | Target |
|---|---|
| P1 check 7 (CI), with the STO-163/STO-193 Windows proof and R10's give-up-path re-check (708b753) | P1 close, after the owner's go-ahead |
| PR-25 (RDM-102 and PLG-912 `parts`) | Next spec 16 change |
| R3-F5; FB2-F3; FB7-R3-2 | P3 |
| FB3-F2 | The embed job, P4 in the phase map (the R6 audit said "P3 embed job"; the phase map puts the embed job in P4) |
| FB7-R4-2; Task 23 result cache on `on_relocated` | P4 planning |
| R9-F9; DAT-104 ingestion part; spec 04 open point 13 (both cases) | P2 planning |
| RF14-N1 | P5 (OPS-161, OPS-162) |
| Task 6 CFG-103 snapshot; spec 12 CFG-251 step 4 checks; FB6-N1; R10-F1 server part; FB-12 history-off | P6 |
| R10-N5 follow-up (STO-282 wording on `tmp/purge-*`; not yet in STO-282) | Next spec 02 change |
| TIR-125 with spec 04 open point 14 | M4 planning |
| R9-F5 (spec 04 open point 12) | M5 planning, M6 at the latest |
| R12-F3b (MST-093) | End of M1 (P7) |
| R7-N3 (re-prepare cost) | **No home**: the review said "P8 performance", which M1 does not have. Flagged for P1's close |

Also open, outside the table: the owner's CI-strategy question. Most rows still lack a
requirement ID and an exit test; the kickoff's next step tells `close-phase` to place them
(CLAUDE.md rule 11).

## 3. P1 plan

- Status: one line, "Complete locally on macOS, Python 3.13 and 3.12; check 7 (CI) waits
  for the owner; reviews R1 to R12 closed; 91 requirements (STO-347 added by D-110) (CH-009)".
- Requirement IDs: "91: the P1 rows of the phase map, section 4, STO-347 included (D-110); ...".
- Task 1's frozen-plan note kept as it is (one line).
- Citations of removed spec 02 open points repointed outside the frozen task text: the
  "Spec" reading list (points 1, 12, 14, 17 to STO-094, STO-342, STO-343, STO-253; points
  6 and 8 kept), Review Focus 1 (point 1 to section 6, STO-094), Choices rows 1 to 4 and
  their intro (points 1, 14 (a), 14 (b), 17 to STO-094, STO-343, STO-253), Task 7 step 2
  (point 10 (c) crash part to STO-341). Task 1's heading, table and commit message keep
  their old citations under the frozen note. Points 6 (a), 6 (b) and 8 still exist and stay.
- Not changed: the "Owner points for stop 1" section, the Goal's "six follow-ups", and Task
  25 step 3 ("push and watch CI"): frozen plan text; `close-phase` adds the frozen line.

## 4. Phase map

- Line 78: "19.1 (STO-341 to STO-347)" becomes "STO-341 to STO-347 (sections 2, 4, 11, 12
  and 15; CH-009)".
- "Requirement IDs" without dates: 1,011 (checked: the section 4 rows sum to 1,011; P1 91).
- "Progress": one current line, P1 complete locally with the CI check waiting, P2 next and
  its plan not written (no `m1-p2-*` file exists).
- P5 "From P1": the stale "requeued without bound" replaced by the STO-347 busy cap (D-110).
- Other open-point citations checked and still live: spec 02 points 10, 13, 15; spec 10
  point 17; spec 11 point 5; the map's own point 2.
- Noticed, not changed: the map's open point 1 says P3 holds 232 IDs; the rows sum to 236.
  Section 8 (owner questions at stop 1) is settled history and could be cut at P1's close.

## 5. Checks

| Check | Result |
|---|---|
| `uv run pytest -q tests/docs tests/tools tests/test_milestone_scope.py` | 335 passed, exit 0 |
| `uv run python tools/trace_check.py --milestone M1 --phase P1 --phase-map docs/plans/2026-11-29-m1-phases.md` | `untested: 0`, exit 0 |
| `uv run python tools/doc_check.py open-items` | exit 0; 22 `deferred` lines from the M1 kickoff, the 22 rows of section 2 |
| `uv run python tools/spec_check.py` | exit 0 |

## 6. Proposed CH row

| CH-009 | 2026-12-06 | `docs/prompts/kickoff-m1-tier1-end-to-end.md`, `docs/plans/2026-11-29-m1-p1-storage-core.md`, `docs/plans/2026-11-29-m1-phases.md` | M1 kickoff rewritten short and current (369 to 159 lines): per-task and per-review tables, the done planning remainder, the wave procedure and "Close the phase" removed (the last replaced by the `close-phase` skill); pushing waits for the CI go-ahead; 49 of 70 deferred rows dropped as closed or stale, 22 open rows kept with targets, including CI check 7 and R7-N3 flagged with no home. P1 plan: one-line status (complete locally, check 7 waiting, R1 to R12 closed, 91 requirements), current requirement count, citations of removed spec 02 open points 1, 10 (c), 12, 14 and 17 repointed to STO-094, STO-341, STO-342, STO-343 and STO-253 outside the frozen task text. Phase map: spec 02 "19.1" repointed to sections 2, 4, 11, 12 and 15; one-line progress; dates cut from the requirement count; P5's busy-job note follows STO-347 | owner, 2026-12-05; process audit R5, R6 (`docs/prompts/process-audit-2026-12.md`); D-110 |
