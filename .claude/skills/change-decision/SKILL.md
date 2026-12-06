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

Every document below is a living document: edit it in place so it says what is true
now. No dated updates, addenda or "as amended" notes (CLAUDE.md, "Writing documents").

1. Update every spec file the decision affects, in place. Where a reader needs the
   reason, end the sentence or requirement with `(D-NNN)`. Set the header's "Last
   changed" to `<date> (CH-NNN)` and update its "Implements decisions" list.
2. If a requirement is withdrawn, mark it withdrawn and keep its ID. Never reuse
   an ID.
3. **Approval.** An approved spec changed to carry the decision stays `approved`
   once a `spec-reviewer` pass finds no must-fix issue left; tell the user. Any
   other change in substance made along the way (beyond the decision, or beyond a
   clarification inside it) sets the spec to `in review` in `docs/specs/README.md`
   until the user approves it. Wording-only edits need neither (decision log,
   working agreements).
4. If the decision settles an open point, move the answer into the body and remove
   the point. The other points keep their numbers; a removed number is never reused.
   Change any living document or code comment that cites the removed point to cite
   the requirement or section that now holds the answer.
5. If a plan or kickoff is affected, edit the tasks or state that change in place
   and list them for the user.
6. Add one row to `docs/changes.md`: the next `CH-NNN`, today's date, the files
   changed, what changed (and, for a settled open point, the question and its
   answer), and "D-NNN" as the reason.
7. Commit the log entry, the `docs/changes.md` row and the document changes
   together.

## 6. Report

Tell the user: the new entry number, the CH row, the files changed, and anything
that now needs their review.
