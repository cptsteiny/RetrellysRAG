# Report: process change, policy files (audit R4, R7, R8, R9, R10)

Date: 2026-12-05. Source: `docs/prompts/process-audit-2026-12.md`. Changes row: CH-001
in `docs/changes.md`. Nothing committed.

## Files changed

| File | What it says now |
|---|---|
| `CLAUDE.md` | Table row for `docs/changes.md`. Rule 2: approved plan or kickoff steps, and low-risk deviations in their spirit, need no new approval; the kickoff is short and current, updated after every sub-agent, then committed. Rule 9: the CI rule (no push or CI while paused; a close is "complete locally"; the CI check stays open in the kickoff). Rule 11: every deferral gets a requirement ID, milestone and exit test; gap closure at a close via `close-phase`. A "Skills" line naming `start-milestone`, `change-decision`, `close-phase`, `sweep-open-questions`. "Writing documents": living versus record, in place, `CH-NNN` rows, `(CH-NNN)`/`(D-NNN)` annotations, pointer to `docs/README.md`. Net growth 22 lines |
| `docs/README.md` | Tree gains `changes.md` and `specs/reviews/`; directory table gains `changes.md`. Spec header: status `draft`, `in review` or `approved`, Last changed `<date> (CH-NNN)`. Working agreements are living. New conventions: living-versus-record table; in-place revision; the changes log; annotations; open points (settling, numbering, citations); requirement IDs never change; R10 approval. File names: lessons files by pattern, one per milestone with a section per phase; spec review report `<spec stem>-<date>.md` |
| `docs/changes.md` (new) | Purpose, column table, CH-001. CH-002 and CH-003 left to the other agents |
| `docs/decisions/decision-log.md` | Working agreements only: three "From 2026-12-05 (owner)" bullets for in-place revision with `docs/changes.md`, R10 (pointing to `change-decision` step 5.3), and the CI rule. No decision entry touched |
| `.claude/rules/specs.md` | In-place rule; header Last changed `<date> (CH-NNN)`; open-point handling; IDs kept when moved; R10 approval |
| `.claude/rules/plans.md` (new) | Paths `docs/plans/**`, `docs/prompts/**`, `.claude/**`, `CLAUDE.md`. Living-versus-record table for those files; the in-place rule; plan status one line, finished plan frozen; kickoff short and current; plan open points; lessons by pattern |
| `.claude/rules/testing.md` | Reads with every `docs/plans/m*-lessons.md` |
| `.claude/skills/change-decision/SKILL.md` | Step 5 edits in place with `(D-NNN)`, header `<date> (CH-NNN)`; 5.3 is R10's approval rule; 5.4 open points; 5.5 plans and kickoffs in place; 5.6 adds the CH row; 5.7 commits all together. Report names the CH row |
| `.claude/skills/start-milestone/SKILL.md` | Opening paragraph: documents in place with CH rows and annotations; approved steps need no new approval. Spec-review reports under `docs/specs/reviews/`. Plans carry every earlier `m*-lessons.md`. Section 4: kickoff short and current, no history. Deferral gets ID, milestone, exit test. Section 5: keep kickoff current; steps 5 and 6 replaced by a hand-off to `close-phase` |
| `.claude/agents/spec-writer.md`, `docs/prompts/agent-spec-writer.md` | In place, annotations, header `<date> (CH-NNN)` (CH from the dispatch, else next free), open-point handling; the writer does not edit `docs/changes.md` and proposes the CH row and lists files citing removed open points in its final message |
| `.claude/agents/spec-reviewer.md`, `docs/prompts/agent-spec-reviewer.md` | Write tool added; writes only its report (default `docs/specs/reviews/<spec stem>-<date>.md`); new in-place check (no dated history, settled points removed, numbers not reused, Last changed carries a CH); short summary reply |
| `.claude/agents/implementer.md` | Lessons by pattern; plan, spec or kickoff text edited only in place; proposed CH rows in the report |
| `.claude/agents/code-reviewer.md` | Lessons by pattern; flags a living document changed by appending |
| `.claude/agents/plan-reviewer.md` | Lessons by pattern; carry-forward from every earlier lessons file; "In place" must-fix row |
| `.claude/agents/researcher.md` | Research is a record; a correction is made in place with a "Corrected <date>: ..." line at the end |

`docs/specs/reviews/` is not created; it appears with the first report.

## Checks

- `uv run pytest -q tests/docs`: exit 1, 27 passed, 1 failed:
  `test_m0_plan_maps_exactly_the_m0_ids__RDM_203`. It fails because RDM-220 and
  RDM-221 are in spec 16's M0 range (another agent's uncommitted edit to
  `docs/specs/16-roadmap.md`) but not yet in the M0 plan's map. None of the files above
  is read by these tests.
- `uv run python tools/spec_check.py`: exit 0 (1886 defined, 0 undefined, 0 range
  problems).
