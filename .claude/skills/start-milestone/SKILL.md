---
name: start-milestone
description: Start work on a roadmap milestone (M0 to M7) for RetrellysRAG. Use when the user asks to begin, plan or kick off a milestone. Checks the specs are approved, writes the implementation plan, writes the kickoff prompt, and only then allows implementation.
---

# Start a milestone

Work on a milestone follows a fixed order: specs approved, plan approved, kickoff
prompt written, implementation. Do not skip a step.

## 1. Confirm the milestone and its scope

1. Read `docs/specs/16-roadmap.md` and find the milestone. Note the requirement
   IDs it delivers and the milestones it depends on.
2. Confirm every milestone it depends on is complete. If one is not, tell the
   user and stop.

## 2. Confirm the specs are approved

1. Read `docs/specs/README.md`. Every spec file that owns a requirement in this
   milestone must have status `approved`.
2. If any is still `draft` or `in review`, list them and ask the user whether to
   review them now. To review, dispatch the `spec-reviewer` agent on each file
   (at most four at a time), fix the must-fix findings, and ask the user to
   approve.
3. Do not continue until the user has approved the specs.

## 3. Write the implementation plan

1. Use the `superpowers:writing-plans` skill if it is available.
2. Save the plan as `docs/plans/YYYY-MM-DD-m<N>-<slug>.md`.
3. The plan must:
   - list every requirement ID the milestone delivers, and for each one name the
     task that implements it and the test that verifies it;
   - break the work into tasks small enough for one sub-agent each;
   - put the test before the code in every task;
   - name every new dependency with its license;
   - group the tasks into **review units** (one task, or a set of connected
     tasks that share an interface or a risk), each with the focus its review
     should press hardest (concurrency, safety, platform, spec conformance);
   - end with the checks that prove the milestone is complete.
4. Ask the user to review and approve the plan.

## 4. Write the kickoff prompt

Save `docs/prompts/kickoff-m<N>-<slug>.md`. It must let a fresh session start
cold: what the milestone delivers, the plan file to follow, the spec files to
read, the rules in `CLAUDE.md` that bite hardest, how to dispatch tasks (the
`implementer` agent, at most four in flight where dependencies allow), the review
units and the review cycle of section 5, and how to report progress. Its state
table has one row per task, one per review, and a "Deferred findings" list.

## 5. Implement

1. Work through the plan task by task. Dispatch the `implementer` agent for each
   task, or implement directly for small ones. Choose each agent's model and
   effort to fit the task.
2. After each task: run the full test suite and lint, then commit locally.
3. **Review each unit before the next connected unit starts.** When every task of
   a review unit is committed, dispatch the `code-reviewer` agent on it. Choose its
   model and effort to fit the review (Opus at high effort for concurrency, crash
   safety, security or a public interface; Sonnet for simpler units). Give it the
   unit's tasks, commits and the plan's focus for that unit. Independent units may
   be reviewed while later, unconnected work proceeds; a unit that later work
   builds on is reviewed first.
4. **Audit every finding yourself.** Re-check the evidence against the spec and
   the code; drop what does not hold, and say why in the review file. For each
   confirmed finding decide one of:

   | Outcome | When | How |
   |---|---|---|
   | Fix now, directly | Small, clear fix | Test that fails first, then the fix; commit as `<milestone> review <unit>: <finding>` |
   | Fix now, by sub-agent | Larger fix | Dispatch the `implementer` with the finding; review its fix again (a short review is enough for a small fix) |
   | Defer to the end of the milestone | Real, does not block connected work | Add to the kickoff's "Deferred findings" list; fix before the completion checks |
   | Defer to a later milestone | Belongs with later work | Give it a requirement and a milestone (spec change with the user's agreement), so it cannot be forgotten |
   | Stop and ask the user | Blocker, data loss, safety, or anything that touches a decision or needs a spec change | Stop the connected work and bring the finding, options and a recommendation |

   Record each outcome in the review file's "Audit" section and in the kickoff's
   state table.
5. When every task is done and every deferred finding is fixed or placed in a
   later milestone, run the plan's completion checks. Report to the user which
   requirement IDs have passing tests and which do not, and the review outcomes.
   A milestone is complete only when all of them pass.
6. Record the milestone as complete in `docs/specs/16-roadmap.md`.
