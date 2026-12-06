# Process change R1, R2 and R11: the `close-phase` and `sweep-open-questions` skills

Source: `docs/prompts/process-audit-2026-12.md` (R1, R2, R11, section 6), owner-approved
2026-12-05, with the conventions for in-place revision agreed the same day. Nothing committed.

## Files

| File | What it is |
|---|---|
| `.claude/skills/close-phase/SKILL.md` (new, 134 lines) | Phase and milestone close: completion checks with the CI fallback, lessons, the sweep, status in place, the next kickoff, commit and stop |
| `.claude/skills/sweep-open-questions/SKILL.md` (new, 108 lines) | Inventory of open items, four classes, carrying answers through in place, owner questions in groups, checks |

## What each skill does

**`close-phase`** (R1, R11; closes G1, G2, G9, G10 with R6):
1. Completion checks: the plan's checks on both Pythons and lint; the phase trace
   (`trace_check.py --milestone M<N> --phase P<K> --phase-map <map>`), or the milestone trace
   and spec 16's exit criteria; every deferred finding fixed or placed with an ID, a milestone
   and an exit test; CI green, or "complete locally" with the CI check carried in the kickoff
   and no push or CI run while CI is paused.
2. Lessons: collated from review audits, agent reports, failed runs and flakes, process
   trouble and owner corrections into `docs/plans/m<N>-lessons.md` (one section per phase, the
   m0 table shape); each names its target (rules, an agent file, a skill, CLAUDE.md, the next
   plan's carry-forward, or a spec) and is applied there with CH rows; a lesson with no target
   is dropped, with the reason stated. A milestone close adds the carry-forward checklist.
3. Runs `sweep-open-questions`.
4. Status lines in place (plan, phase map row, spec 16 at a milestone close); a finished plan
   is frozen with one line.
5. Rewrites the kickoff in place for the next step (implementation if the next phase plan is
   approved by its rule, otherwise planning; at a milestone close, the next milestone's
   planning kickoff), short and current, with the coordinator's model and effort.
6. Runs the doc checks, commits locally, tells the owner, stops.

**`sweep-open-questions`** (R2; closes G3 with R3's tool):
1. Inventory from `doc_check.py open-items` plus the sources it cannot see (review audits with
   "defer", report "Deviations" and "Not done", the phase map's owner sections, kickoff owner
   questions), written to `docs/plans/reviews/m<N>-<p<K> or close>-open-questions.md`.
2. Classes (a) to (d); unsure between (c) and (d) means (d).
3. (b) carried through in place: answer into the body, open point removed (number not reused),
   living citations moved to the requirement, CH row; decisions through `change-decision`.
4. (c) settled the same way, recorded in the inventory.
5. (d) to the owner in groups of at most four, two to four options and a recommendation, via
   AskUserQuestion; each answer recorded and committed as it comes; unanswered items keep an ID
   and a milestone.
6. Re-runs `open-items`, `doc_check.py decisions`, `spec_check.py`, `pytest -q tests/docs`;
   reports counts per class.

Both state the in-place rules, never edit decision entries, set model and effort on every
sub-agent and have each write to a file, and carry the R10 approval rule for spec changes.

## Points for the coordinator

- Both skills depend on `tools/doc_check.py` (R3, R12) and `docs/changes.md`, neither of which
  existed when this was written. They name them as the conventions define them.
- `start-milestone` section 5 steps 5 and 6 and the M1 kickoff's "Close the phase" section
  still describe the close themselves ("commit, push"). They should point to `close-phase`;
  those files were outside this task.
- The lessons draft an agent may write goes to `docs/plans/reports/m<N>-p<K>-lessons-draft.md`
  (a record), as an example in `close-phase`.

## Proposed CH-002 row

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-002 | 2026-12-05 | `.claude/skills/close-phase/SKILL.md`, `.claude/skills/sweep-open-questions/SKILL.md` | New skills: `close-phase` (completion checks with a "complete locally" fallback while CI is paused, per-phase lessons applied to their targets, the open-question sweep, status in place, the next kickoff, commit and stop) and `sweep-open-questions` (inventory of open items, classes (a) to (d), answers carried through in place, owner questions in groups with options and a recommendation) | Owner, 2026-12-05: process audit `docs/prompts/process-audit-2026-12.md` R1, R2, R11 |
