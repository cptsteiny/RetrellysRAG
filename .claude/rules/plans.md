---
paths:
  - "docs/plans/**"
  - "docs/prompts/**"
  - ".claude/**"
  - "CLAUDE.md"
---

# Editing plans, prompts and project instructions

Full conventions: `docs/README.md`, "Conventions".

## Living or record

| Kind | Files | How they change |
|---|---|---|
| Living | Plans and phase maps (`docs/plans/*.md`); lessons files (every `docs/plans/m*-lessons.md`: one per milestone, a section per phase); kickoffs in use; standing briefs `docs/prompts/agent-*.md`; `CLAUDE.md`; `.claude/rules/`, `.claude/agents/`, `.claude/skills/` | Edited in place to say what is true now |
| Record | Review files `docs/plans/reviews/*` (an audit goes after the findings); agent reports `docs/plans/reports/*`; finished one-off records in `docs/prompts/` (owner questions, review-pass findings, audits, finished kickoffs) | Added to at the end only; edited only to correct an error |

## The in-place rule

- A living document says what is true now. Never add a dated update, an addendum,
  an "as amended" note, or a status cell that piles up dated sentences. Rewrite the
  text to the current truth.
- Each change gets a row in `docs/changes.md` (`| CH | Date | Files | Change | Why |`,
  next number, added at the end). "Why" names a `D-NNN`, a review finding ID with
  its review file, or "owner, <date>".
- Where a reader needs the reason, end the sentence or row with `(CH-NNN)`, or
  `(D-NNN)` when a decision is the reason. No dates, reviewer names or narrative in
  the text.
- A plan's status is one current line. A finished plan is frozen with one line
  saying so; its task text is not reworded after the fact.
- A kickoff is short and current: what is done, what is next, what is open. History
  goes to `docs/changes.md` and the review files.
- Open points in a plan follow the spec rule: a settled one moves into the body and
  is removed; the others keep their numbers, and a removed number is never reused.
- Refer to lessons files by pattern, "every `docs/plans/m*-lessons.md`", never by
  one file name.
