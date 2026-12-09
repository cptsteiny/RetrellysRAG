---
name: close-phase
description: Close a phase of a phased RetrellysRAG milestone, or a whole milestone. Use at the end of every phase of a phased milestone and at the end of every milestone. Runs the completion checks, writes and applies the lessons, sweeps open questions, updates status in place, writes the next kickoff, commits and stops.
---

# Close a phase or a milestone

Run this in the session that finished the last task of the phase (or of the milestone).
It ends that session. The next step starts in a new session from the kickoff (CLAUDE.md
rule 2). Below, `M<N>` is the milestone and `P<K>` the phase; a single-plan milestone has
no phase.

**In place.** Living documents (specs, plans, phase maps, lessons files, kickoffs,
CLAUDE.md, `.claude/rules/*`, agent files, skills) are edited to say what is true now,
with no dated "update" paragraphs. Each change gets a row at the end of `docs/changes.md`
(`| CH | Date | Files | Change | Why |`); a reader who needs the reason finds `(CH-NNN)`
at the end of the sentence. Records (decision entries, `docs/changes.md`, review files,
agent reports, research) are only added to at the end. Never edit a decision entry: a
decision changes through the `change-decision` skill.

**Sub-agents** where they save time: at most four in flight, model and effort set
explicitly on each dispatch, each writing its output to a file in the repo and returning a
short summary. Example: an Opus agent at high effort reads every review file and report of
the phase and writes the collated lessons to `docs/plans/reports/m<N>-p<K>-lessons-draft.md`.

Keep the kickoff's state current as each step ends ("closing P<K>: steps 1 to 3 done"), so a
usage limit does not lose the close. Never `git stash`, `reset`, `checkout` or `clean`.

**Check-ins** (CH-011). The close has two, where the context may be compacted or a new
session started from the kickoff: after step 2 (lessons applied and committed) and after
step 3 (the sweep's inventory and answers committed). At each, commit, update the
kickoff's "Resume here" line, and tell the owner "Check-in reached: safe to compact".

## 1. Completion checks

1. Run every check in the plan's "Completion checks" section, including both Pythons
   (`uv run pytest`, `uv run pytest --serial`, `uv run --isolated --python 3.12 pytest`)
   and `uv run ruff check`. Print each exit status.
2. Phase trace: `uv run python tools/trace_check.py --milestone M<N> --phase P<K>
   --phase-map <phase map>` reports `untested: 0`. At a milestone close, run it without
   `--phase` and `--phase-map`, and run the milestone's exit criteria from spec 16.
3. Every deferred finding in the kickoff is fixed, or placed with a requirement ID, a
   milestone and an exit test. Reword minutiae, fix in-scope material gaps, roll the rest
   forward with IDs (gap closure, not perfection).
4. CI, read after the closing push (section 6, step 2), not before it. The full matrix
   (Windows, macOS, Linux; Python 3.12 and 3.13) is green on the closing commit. A close
   commits documents, so `ci.yml` is skipped by its `paths-ignore` when the push changes
   only documents (RDM-225), and GitHub may skip it for a push of more than 300 changed
   files. Whenever `ci.yml` did not run on the closing commit
   (`gh run list --workflow ci.yml --commit <closing commit>` shows no run), start it by
   hand (`gh workflow run ci.yml --ref main`), confirm the run is on the closing commit
   and wait for it. The time-budget report (`tools/test_budget.py`, RDM-224) for that run
   is filed with the phase's reports.

A failing check is fixed test first, or brought to the owner; the close stops there.

## 2. Lessons

1. **Collate** from the phase's evidence:
   - review files `docs/plans/reviews/m<N>-p<K>-*.md` and their audits;
   - agent reports `docs/plans/reports/m<N>-p<K>-*.md`: deviations, red runs, fix rounds;
   - failed runs and flakes, including those only CI showed;
   - the suite-time trend: the parallel and serial run times from the budget report,
     against the previous phase's;
   - session-limit or process trouble (stopped agents, permission waits, shared-tree races);
   - corrections the owner made during the phase.
2. **Write** them into `docs/plans/m<N>-lessons.md`, edited in place, one section per
   phase (create the file on the first phase, shaped like the earlier lessons files). Use
   the same table: `| Pattern (evidence) | Rule now in force | Where |`. A lesson that
   repeats an earlier phase's sharpens that row; it does not add a second one. At a
   milestone close, add the carry-forward checklist for the next milestone (`| Item |
   Source | Placement |`).
3. **Name the target** of each lesson, where it takes effect:

   | Target | For |
   |---|---|
   | `.claude/rules/*` | How code or tests are written, for every task |
   | An agent file in `.claude/agents/` | What one kind of agent must do or report |
   | A skill | A coordinator procedure |
   | CLAUDE.md | A rule for every session |
   | The next phase plan's carry-forward | Work that belongs to a later phase, with its ID |
   | A spec | Product behaviour. Through `change-decision`, or the approval rule below |

4. **Apply** each lesson in its target now, in place, and add CH rows whose "Why" cites
   the lessons file section.
5. **Drop** a lesson with no target, and say so to the owner: it would change nothing that
   happens next, and its evidence already lives in the review files.

Spec changes made here follow the approval rule: a change the owner already agreed to (a
decision), or a clarification inside an approved decision, stays `approved` after a
`spec-reviewer` pass with no must-fix finding left, and the owner is told. Any other change
in substance goes to `in review` for the owner. Wording-only edits need neither.

## 3. Sweep the open questions

Run the `sweep-open-questions` skill for this phase (or for the milestone close). Its
inventory goes to `docs/plans/reviews/m<N>-p<K>-open-questions.md` (or
`m<N>-close-open-questions.md`).

## 4. Status, in place

1. The plan's status line and the phase map's row for the phase: one current line each,
   such as `complete (CH-NNN)`, with no dated history. A finished
   plan is frozen: its task text is not reworded; one line under the status says it is
   finished and the specs govern.
2. Update the README's roadmap to match (RDM-227): a milestone's status there is
   `complete` only when its section in `docs/specs/16-roadmap.md` says so. At a
   milestone close: record the milestone complete in `docs/specs/16-roadmap.md`, with
   its header's "Last changed" set to `<date> (CH-NNN)`.
3. Add the CH row.

## 5. The next kickoff

1. Rewrite the milestone's kickoff (`docs/prompts/kickoff-m<N>-<slug>.md`) in place for
   the next step:
   - an **implementation** session, if the next phase plan is already approved by its rule
     (the owner approves the phase map with the first phase plan; the coordinator approves
     a later phase plan once its plan review has no must-fix finding left and it stays
     inside the approved specs and decisions);
   - otherwise a **planning** session for the next phase plan.
2. At a milestone close, write the next milestone's planning kickoff
   (`docs/prompts/kickoff-m<N+1>-<slug>.md`, which starts with `start-milestone`). The
   finished kickoff gets one last edit saying the milestone is closed and naming the new
   kickoff; from then on it is a record.
3. Keep the kickoff short and current, at most about 150 lines:
   - how to start (files to read, `git status`, the skill to run);
   - the state: what is done, what is next, what is open;
   - the next step;
   - the open items: a hosted run still to come, placed deferrals, open questions with
     their IDs and milestones, questions waiting for the owner;
   - the check-ins of the next phase plan, with a "Resume here" line (none yet for a
     planning session: the plan sets them).
   History lives in `docs/changes.md` and the review files, not in the kickoff.
4. When the current kickoff's file changes (a new milestone), update the kickoff link and
   the paste line in section 1 of `WORKFLOW.md`, in place (CH-011).
5. State the model and effort the owner runs the coordinator at for that session type
   (CLAUDE.md): Opus at high effort for planning, Opus at medium effort for implementation.

## 6. Commit, tell the owner, stop

1. Run `uv run python tools/spec_check.py`, `uv run python tools/doc_check.py decisions`
   and `uv run pytest -q --suite docs --suite config --suite pipeline`; each exits 0.
2. Commit locally: the lessons file, the changes carried into their targets, the status
   lines, the kickoff and the CH rows. Push at the close's last check-in (rule 9). Then
   meet step 1, check 4: confirm that `ci.yml` ran on the closing commit, start it by hand
   if it did not, and read the matrix's result.
3. Tell the owner, in a few lines:
   - what closed, and the hosted matrix's result on the closing commit;
   - each lesson and where it went, and how many were dropped for having no target;
   - the open questions brought to them, the answers, and what stays open (IDs, milestones);
   - that the next step starts in a new session from the kickoff (its path), at the
     model and effort it names.
4. Stop. Do not start the next phase, or its planning, in this session.
