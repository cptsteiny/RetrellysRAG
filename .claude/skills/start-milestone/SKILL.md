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
   - end with the checks that prove the milestone is complete.
4. Ask the user to review and approve the plan.

## 4. Write the kickoff prompt

Save `docs/prompts/kickoff-m<N>-<slug>.md`. It must let a fresh session start
cold: what the milestone delivers, the plan file to follow, the spec files to
read, the rules in `CLAUDE.md` that bite hardest, how to dispatch tasks (the
`implementer` agent, at most four in flight where dependencies allow), and how to report progress.

## 5. Implement

1. Work through the plan task by task. Dispatch the `implementer` agent for each
   task, or implement directly for small ones.
2. After each task: run the full test suite and lint, then commit locally.
3. When every task is done, run the plan's completion checks. Report to the user
   which requirement IDs have passing tests and which do not. A milestone is
   complete only when all of them pass.
4. Record the milestone as complete in `docs/specs/16-roadmap.md`.
