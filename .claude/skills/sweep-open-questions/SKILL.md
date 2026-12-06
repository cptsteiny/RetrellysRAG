---
name: sweep-open-questions
description: Find every open question in RetrellysRAG's specs, plans, kickoffs, review files and agent reports; carry through those already answered, settle the coordinator's own, and bring the rest to the owner in groups with options and a recommendation. Use inside close-phase, or on its own whenever open items may have piled up or an answer may not have reached every document.
---

# Sweep the open questions

Name the scope first: a phase (`M<N> P<K>`), a milestone close, or the current milestone
mid-phase. The inventory is a record:
`docs/plans/reviews/m<N>-<p<K> or close>-open-questions.md`. If it already exists, add a new
dated section at its end.

**In place.** Living documents (specs, plans, phase maps, lessons files, kickoffs,
CLAUDE.md, `.claude/rules/*`, agent files, skills) are edited to say what is true now. Each
change gets a row at the end of `docs/changes.md` (`| CH | Date | Files | Change | Why |`),
and `(CH-NNN)` or `(D-NNN)` ends a sentence whose reason a reader needs. Records (decision
entries, `docs/changes.md`, review files, agent reports, research) keep their old text and
citations; the CH row resolves them. Never edit a decision entry.

**Sub-agents** where the sources are many: at most four in flight, model and effort set
explicitly, each writing to a file. Example: a Sonnet agent at medium effort reads the
milestone's review audits and reports and writes candidate rows to the inventory file;
`spec-writer` carries a large answer into a spec; `spec-reviewer` checks a spec change.

## 1. Inventory

1. Run `uv run python tools/doc_check.py open-items`. It prints `path:line: kind: text`
   for spec and plan "Open points" (`open-point`) and for kickoff "Deferred findings" rows
   that are not closed (`deferred`).
2. Read the sources the tool cannot see:
   - the audits of this milestone's review files (`docs/plans/reviews/m<N>-*.md`) with the
     outcome "defer", or "ask the owner" with no answer yet;
   - the "Deviations" and "Not done" sections of this milestone's agent reports
     (`docs/plans/reports/m<N>-*.md`);
   - the phase map's owner sections (questions asked of the owner);
   - questions asked of the owner in the kickoff.
3. One row per item. Merge the same question found in several places into one row that
   lists every source.

## 2. Classify each item

| Class | Meaning |
|---|---|
| (a) | Answered and carried everywhere |
| (b) | Answered but not carried: a decision or an owner answer exists, but a spec, plan, kickoff or code comment still treats it as open |
| (c) | Unanswered, and the coordinator's to settle within the approved specs and decisions |
| (d) | Unanswered, and the owner's to settle: a decision, a trade-off, or anything touching scope, safety or cost |

Look for answers in the decision log, `docs/changes.md`, owner answers in the kickoff and
the phase map, and the code. An item whose answer would change an approved spec in
substance outside an existing decision is (d). When unsure between (c) and (d), it is (d).

Write the inventory: a header (date, scope, sources read), then
`| Q | Sources | Item | Class | Outcome |`, numbered Q-1 onward. Commit it.

## 3. Carry (b) through, in place

1. Move the answer into the body (requirement or design text) of every living document that
   still treats it as open, and into code comments that do.
2. Remove the open point. Its number is not reused; a gap in the numbering is normal.
3. Change living citations of it ("spec NN open point M") to the requirement or section that
   now holds the answer. Search `docs/`, `.claude/`, `src/` and `tests/` for them.
4. Add a CH row: the question, and how it was settled. A spec's header "Last changed" reads
   `<date> (CH-NNN)`.
5. An answer that is a decision not yet logged goes through the `change-decision` skill.
   Requirement IDs never change.

## 4. Settle (c)

Settle each the same way as step 3, and write the answer and its CH row in the inventory's
outcome. A deferral settled here gets a requirement ID, a milestone and an exit test.

Spec changes in steps 3 to 5 follow the approval rule: a change the owner already agreed
to (a decision), or a clarification inside an approved decision, stays `approved` after a
`spec-reviewer` pass with no must-fix finding left, and the owner is told. Any other change
in substance goes to `in review` for the owner. Wording-only edits need neither.

## 5. Bring (d) to the owner

1. **Prepare each question.** Read the cited text as it is now: the question as first
   written is a lead, not the truth. Check facts yourself (CLAUDE.md rule 4); research is
   web-only, through the `researcher` agent, and nothing is installed or downloaded. List
   two to four options, each with what it changes and costs, including "keep the current
   reading" where there is one. Recommend one, with the reasons, the main risk and how sure
   you are.
2. **Group** related questions, at most four per group, ordered by the earliest milestone
   they affect. In the chat, give each group one paragraph on what it is about and why it
   matters now, then each question in plain words.
3. **Ask** with AskUserQuestion where it fits: at most four questions per call, two to four
   options each, the recommended option first with "(Recommended)" in its label. The dialog
   may hide the chat, so each question names its topic and stake.
4. **Record each answer as it comes**: add it at the end of the inventory and commit, so a
   usage limit never loses one. A decision goes through `change-decision` (its steps 4 to
   6; the owner's answer replaces its wait). A plain fact needs no entry: update its file.
5. **Carry it through** as in step 3.
6. The owner may stop at any point. Unanswered items stay open, each with an ID (an open
   point or a requirement) and a milestone, and are listed in the kickoff's open items.
   Each group of owner questions ends at a check-in (CH-011): answers committed and the
   kickoff current, so the owner may compact the context or stop before the next group.

## 6. Check

1. Re-run `uv run python tools/doc_check.py open-items`. What remains should be only
   unanswered (d) items and placed deferrals.
2. Run `uv run python tools/doc_check.py decisions` (exit 0), `uv run python
   tools/spec_check.py` and `uv run pytest -q tests/docs`. Print each exit status.
3. Add a result section at the end of the inventory: the count per class, the items settled
   or carried with their CH rows, and what is still open with IDs and milestones. Commit.
4. Report the counts per class and anything still open. Inside `close-phase`, return to its
   step 4.
