---
paths:
  - "docs/specs/**"
---

# Editing specification files

The full rules are in `docs/prompts/agent-spec-writer.md`. The ones that are
easiest to break:

- `docs/specs/00-master-spec.md` owns every shared definition: glossary,
  identifiers, tiers, capability switch names, model roles, the evidence package,
  configuration roots, the tool catalog. A subsystem spec adds detail and refers
  back. It never redefines.
- Every testable statement is a requirement with an ID: the file's prefix plus a
  three-digit number. IDs are never reused or renumbered once a plan cites them.
- Every threshold or default number is marked `[LIT]` with its source or `[CAL]`.
- A spec must agree with `docs/decisions/decision-log.md`. If a change needs a
  different decision, stop and use the `change-decision` skill.
- **Edit in place.** A spec says what is true now. Never add a dated update, an
  addendum, an "as amended" note or a "Settled ... the question as it stood"
  paragraph, and no inline history in a requirement. Each change gets a row in
  `docs/changes.md`; where a reader needs the reason, end the sentence or row with
  `(CH-NNN)` or `(D-NNN)`. No dates, reviewer names or narrative in the text.
- When you change a spec file: set "Last changed" in its header to
  `<date> (CH-NNN)`, and check the files that depend on it (see the diagram in
  `docs/specs/README.md`).
- When a spec file's status changes, update the table in `docs/specs/README.md`.
- No placeholders. Unsettled points go in the file's "Open points" section.
- **Open points.** When one is settled, its answer goes into the body and the point
  is removed. The others keep their numbers; a removed number is never reused. The
  CH row records the question and the answer. A living document or code comment
  that cites the removed point is changed to cite the requirement or section that
  holds the answer; records keep their old citations.
- A requirement that moves to the section of its topic keeps its ID.
- **Approval of a change during implementation.** It stays `approved` when it
  carries a decision the owner agreed to, or clarifies something inside an approved
  decision, after a `spec-reviewer` pass with no must-fix finding left; tell the
  owner. Any other change in substance sets the status to `in review` until the
  owner approves it. Wording-only edits need neither.
