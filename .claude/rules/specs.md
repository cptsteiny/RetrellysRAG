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
- When you change a spec file: update "Last changed" in its header, and check the
  files that depend on it (see the diagram in `docs/specs/README.md`).
- When a spec file's status changes, update the table in `docs/specs/README.md`.
- No placeholders. Unsettled points go in the file's "Open points" section.
