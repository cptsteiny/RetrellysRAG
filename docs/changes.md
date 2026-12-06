# Changes log

The history of every living document: specs, plans, phase maps, lessons files,
kickoffs, standing briefs, `CLAUDE.md`, `docs/README.md` and the files under
`.claude/`. Those documents are edited in place to say what is true now; this log
says what changed, when and why. A living document points here with `(CH-NNN)`
where a reader needs the reason. Conventions: `docs/README.md`.

This file is a record. Rows are numbered in order and added at the end. A row is
never edited, except to correct an error.

| Column | Holds |
|---|---|
| CH | `CH-NNN`, the next number in order |
| Date | The date of the change |
| Files | The files changed |
| Change | What changed, in a sentence or two. For a settled open point: the question and how it was settled |
| Why | The cause: a `D-NNN`, a review finding ID with its review file, or "owner, <date>" |

A design decision still gets its own `D-NNN` entry in the decision log; its CH row
cites it.

| CH | Date | Files | Change | Why |
|---|---|---|---|---|
| CH-001 | 2026-12-05 | `CLAUDE.md`; `docs/README.md`; `docs/changes.md` (new); `docs/decisions/decision-log.md` (working agreements only); `.claude/rules/specs.md`; `.claude/rules/plans.md` (new); `.claude/rules/testing.md`; `.claude/skills/change-decision/SKILL.md`; `.claude/skills/start-milestone/SKILL.md`; `.claude/agents/spec-writer.md`, `spec-reviewer.md`, `implementer.md`, `code-reviewer.md`, `plan-reviewer.md`, `researcher.md`; `docs/prompts/agent-spec-writer.md`; `docs/prompts/agent-spec-reviewer.md` | Process change of the December audit. R4: living documents are edited in place, history goes to this log, annotations are `(CH-NNN)` or `(D-NNN)`, settled open points move into the body and their numbers are not reused, spec headers read Last changed `<date> (CH-NNN)`. R7: the working rules kept only in private memory move into `CLAUDE.md` and the working agreements (kickoff kept current, every deferral gets a requirement, milestone and exit test, gap closure at a close, approved plan steps need no new approval, the CI rule with "complete locally"). R8: lessons files are named by the pattern `docs/plans/m*-lessons.md`. R9: `spec-reviewer` writes its own report, default `docs/specs/reviews/<spec stem>-<date>.md`. R10: a spec change during implementation stays `approved` when it carries an agreed decision or clarifies one, after a `spec-reviewer` pass with no must-fix finding; any other change in substance goes to `in review` | owner, 2026-12-05; `docs/prompts/process-audit-2026-12.md` |
| CH-002 | 2026-12-05 | `.claude/skills/close-phase/SKILL.md`, `.claude/skills/sweep-open-questions/SKILL.md` | New skills: `close-phase` (completion checks with a "complete locally" fallback while CI is paused, per-phase lessons applied to their targets, the open-question sweep, status in place, the next kickoff, commit and stop) and `sweep-open-questions` (inventory of open items, classes (a) to (d), answers carried through in place, owner questions in groups with options and a recommendation) | Owner, 2026-12-05: process audit `docs/prompts/process-audit-2026-12.md` R1, R2, R11 |
| CH-003 | 2026-12-05 | `tools/doc_check.py`, `tests/tools/test_doc_check.py`, `docs/specs/16-roadmap.md`, `docs/plans/2026-11-20-m0-foundation.md` | New tool `doc_check.py`: `open-items` lists open points and open deferred findings with file and line (RDM-220); `decisions` checks each spec's "Implements decisions" header against the decision log and the spec's body citations (RDM-221). Spec 16 gains RDM-220 and RDM-221 in the M0 range RDM 180-999; the M0 plan's map gains their rows. | Process audit R3 and R12 (`docs/prompts/process-audit-2026-12.md`); owner, 2026-12-05 |
