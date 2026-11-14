---
name: change-decision
description: Change or add a design decision for RetrellysRAG and carry it through the specs. Use when a spec, plan or implementation finding conflicts with the decision log, when the user wants to revisit a choice, or when a new design question needs settling.
---

# Change or add a decision

The decision log (`docs/decisions/decision-log.md`) is binding and append-only.
Specs, plans and code follow it. This is how a decision changes.

## 1. State the question

Write down, for the user:

- what is currently decided, quoting the entry (`D-NNN`), or that nothing is;
- what prompted the question (a finding, a conflict, a new requirement);
- which spec files, plans and code depend on the current decision.

## 2. Gather evidence if needed

If the choice turns on facts you do not have, check them. Read the relevant file
in `docs/research/` first. For new facts, dispatch the `researcher` agent. Do not
run benchmarks or install anything without asking the user first.

## 3. Bring options to the user

Present two to four options with their trade-offs. Lead with the one you
recommend and say why. Include "keep the current decision" when one exists. Wait
for the user's choice. Do not proceed on your own judgment.

## 4. Record it

Add a new entry at the end of the decision table:

- the next `D-NNN` number and today's date;
- the decision, starting with "Supersedes D-NNN." when it replaces one;
- the alternatives considered;
- the rationale.

Never edit or delete the older entry.

## 5. Carry it through

1. Update every spec file the decision affects. Update "Last changed" and the
   "Implements decisions" list in each header.
2. If a requirement is withdrawn, mark it withdrawn and keep its ID. Never reuse
   an ID.
3. If an approved spec changed in substance, set its status back to `in review`
   in `docs/specs/README.md` and tell the user.
4. If a plan in `docs/plans/` is affected, list the tasks that change.
5. Commit the log entry and the spec changes together.

## 6. Report

Tell the user: the new entry number, the files changed, and anything that now
needs their review.
