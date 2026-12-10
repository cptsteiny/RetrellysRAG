---
name: start-milestone
description: Start work on a roadmap milestone (M0 to M7) for RetrellysRAG. Use when the user asks to begin, plan or kick off a milestone. Checks the specs are approved, writes the implementation plan, writes the kickoff prompt, and only then allows implementation.
---

# Start a milestone

Work on a milestone follows a fixed order: specs approved, plan approved, kickoff
prompt written, implementation. Do not skip a step.

**Planning and implementation are separate sessions** (owner, 2026-11-29). The session
that writes and gets approval for a plan ends by writing or updating the kickoff prompt
(section 4) and stops: it does not start implementation, not even a small task, however
broad the authority the plan or an earlier kickoff gives. Implementation starts in a new
session that reads the kickoff prompt cold. For a phased milestone the same holds at each
phase: when a phase plan is approved, the kickoff is updated for that phase and its
implementation starts in a new session. Planning finishes first, including the spec
clarifications the plan names and their review, so the new session starts with code.

**Documents are edited in place.** Specs, the roadmap, plans, phase maps, lessons
files and the kickoff are living documents: every step below that changes one
rewrites it to say what is true now, adds a row to `docs/changes.md`, and ends a
sentence with `(CH-NNN)` or `(D-NNN)` where a reader needs the reason. No dated
updates or status cells that pile up (CLAUDE.md, "Writing documents"). Steps in an
approved plan or kickoff, and low-risk deviations within their spirit, need no new
approval.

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
   (at most four at a time; each writes its report under `docs/specs/reviews/`),
   fix the must-fix findings in place with a CH row, and ask the user to approve.
3. Do not continue until the user has approved the specs.

## 3. Write the implementation plan

1. Use the `superpowers:writing-plans` skill if it is available.
2. **Size it.** Count the milestone's requirements with
   `uv run python tools/trace_check.py --milestone M<N> --report-only`. A milestone
   of more than about 300 is planned in phases (owner, 2026-11-29): first a phase
   map `docs/plans/YYYY-MM-DD-m<N>-phases.md` that gives every requirement of the
   milestone to exactly one phase, in dependency order, then one plan per phase,
   `docs/plans/YYYY-MM-DD-m<N>-p<K>-<slug>.md`. Plan phase K+1 while phase K is
   implemented.
3. Otherwise save one plan as `docs/plans/YYYY-MM-DD-m<N>-<slug>.md`.
4. Every plan (or phase plan) must:
   - list every requirement ID it delivers, and for each one name the task that
     implements it and the test that verifies it (one task number per row);
   - check placement clause by clause: a clause that needs later work is marked
     `parts` in spec 16 with its milestone, not left inside a whole-range row;
   - break the work into tasks small enough for one sub-agent each, and group the
     tasks into **waves** of at most four that can run in parallel: tasks in a wave
     touch disjoint files and depend only on earlier waves;
   - name each task's suggested model and effort (Opus at high effort for
     concurrency, crash safety, security and public interfaces; Sonnet for clear,
     contained work; Haiku for mechanical edits). These are suggestions: the
     coordinator decides at dispatch (CLAUDE.md, sub-agents);
   - put the test before the code in every task, and name the capability suites each
     task's inner loop runs (`uv run pytest --suite <name>`; D-112);
   - state, for every boundary that catches errors, which error means retry,
     pause, fail or halt;
   - name every new dependency with its licence and its register entry (the
     release-history review comes before the dependency is added, SEC-302);
   - mark every download, benchmark, install outside uv, public-repository change
     and release step "ask the owner first";
   - carry the items of every earlier `docs/plans/m*-lessons.md` that belong to it;
   - group the tasks into **review units** (one task, or a set of connected
     tasks that share an interface or a risk), each with the focus its review
     should press hardest (concurrency, safety, platform, spec conformance);
   - group the waves into **segments**, each ending at a numbered **check-in** (C1,
     C2, ...): a point where every sub-agent has finished, every unit's review is
     audited, all work is committed and the kickoff is current, so the context can be
     compacted or a new session started without losing anything. A segment is what
     one session does comfortably: about two waves with their reviews and fixes
     `[CAL]`; a long fix cycle gets its own check-in. List the check-ins in the
     execution order (CH-011);
   - end with the checks that prove the milestone (or phase) complete.
5. Dispatch the `plan-reviewer` agent on the plan, fix its must-fix findings in
   the plan text itself, and record the review file.
6. Approval: the owner approves a single plan, and the phase map with the first
   phase plan. A later phase plan is approved by the coordinator once its plan
   review has no must-fix finding left and it stays inside the approved specs and
   decisions; tell the owner, who can stop it (decision log, working agreements).

## 4. Write the kickoff prompt

Save `docs/prompts/kickoff-m<N>-<slug>.md` (for a phased milestone, one kickoff for
the milestone that is updated in place as phases complete). A kickoff is short and
current. It must let a fresh session start cold: what the milestone delivers, the
plan file to follow, the spec files to read, the rules in `CLAUDE.md` that bite
hardest, how to dispatch tasks (the `implementer` agent, at most four in flight where
dependencies allow), the review units and the review cycle of section 5, and how to
report progress, and the plan's check-ins with the next one marked. Its state says what
is done, what is next and what is open: one row
per task and per review in their current state, and a "Deferred findings" list. It
holds no history: past rounds live in `docs/changes.md` and the review files.

Then stop the session and tell the user the kickoff prompt is ready for a new session.
The kickoff's own instructions say the same: a session started from it implements; it
ends a phase by updating the kickoff, and the next phase starts in a new session.

## 5. Implement

1. Work through the plan task by task. Dispatch the `implementer` agent for each
   task, or implement directly for small ones. Choose each agent's model and
   effort to fit the task. A fix batch in flight owns its files like a wave task: a
   task that needs one of them waits for the batch's commit, or takes the batch's
   work into its own dispatch. A task the coordinator or the owner does itself gets a
   report file like an agent's, with what it read back (settings, reviews done).
2. After each task (or each wave of parallel tasks): run lint and one parallel full
   run (`uv run pytest`) yourself, not one per task, then commit each task's files
   locally, by path (`git commit -- <paths>`), with its own message: agents share one
   index. At each review unit and check-in also run
   `uv run pytest --serial` and the full run on Python 3.12
   (`uv run --isolated --python 3.12 pytest`) (D-112).
3. **Review each unit before the next connected unit starts.** When every task of
   a review unit is committed, dispatch the `code-reviewer` agent on it. Choose its
   model and effort to fit the review (Opus at high effort for concurrency, crash
   safety, security or a public interface; Sonnet for simpler units), and set both
   explicitly on the dispatch. Give it the
   unit's tasks, commits and the plan's focus for that unit. Independent units may
   be reviewed while later, unconnected work proceeds; a unit that later work
   builds on is reviewed first.
4. **Audit every finding yourself.** Re-check the evidence against the spec and
   the code; drop what does not hold, and say why in the review file. When a
   finding about concurrency, crash safety, data loss or security is not
   clear-cut at this session's effort (implementation sessions run at medium),
   have a high-effort agent verify it first. For each confirmed finding decide one
   of:

   | Outcome | When | How |
   |---|---|---|
   | Fix now, directly | Small, clear fix | Test that fails first, then the fix; commit as `<milestone> review <unit>: <finding>` |
   | Fix now, by sub-agent | Larger fix | Dispatch the `implementer` with the finding; review its fix again (a short review is enough for a small fix) |
   | Defer to the end of the milestone | Real, does not block connected work | Add to the kickoff's "Deferred findings" list; fix before the completion checks |
   | Defer to a later milestone | Belongs with later work | Give it a requirement ID, a milestone and an exit test (spec change with the user's agreement), so it cannot be forgotten |
   | Stop and ask the user | Blocker, data loss, safety, or anything that touches a decision or needs a spec change | Stop the connected work and bring the finding, options and a recommendation |

   **Two rounds, then stop.** When the re-review of a second fix round on one
   mechanism finds a new must-fix, dispatch no third patch. Write down the invariant
   the mechanism must keep and every case it must hold, including each case an
   earlier round broke; fix against that list, or bring the trade-off to the owner.

   Record each outcome in the review file's "Audit" section (added at its end) and
   in the kickoff's state, updated in place.
5. Keep the kickoff current: after every sub-agent completes, update its state and
   commit.
6. **At each check-in** (section 3; CH-011):
   - dispatch nothing new; let every agent in flight finish and handle its report;
   - commit, push (pushes happen at check-ins, D-112) and update the kickoff's state and
     its "Resume here" line (the next segment and its first step);
   - check that `ci.yml` ran on the pushed commit; when it did not (a push of documents
     only, or one too large for its path filter), start it by hand with
     `gh workflow run ci.yml --ref main` and record the run in the kickoff (CH-036);
   - tell the owner in a few lines: "Check-in C<n> reached: <what the segment
     delivered>; next: <segment>. Safe to compact now (`/compact`), or to start a new
     session from the kickoff." Then carry on unless the owner says otherwise.
   - Also stop at an unplanned check-in when the session has run long (several
     compactions, or a long fix cycle), or before work that needs the owner.
7. When every task of the phase or milestone is done and every deferred finding is
   fixed or placed in a later milestone, hand the end to the `close-phase` skill.
   It runs the completion checks (and, at a milestone's end, the exit checks),
   writes the lessons into `docs/plans/m<N>-lessons.md`, sweeps the open questions,
   records the status in place (a milestone complete in `docs/specs/16-roadmap.md`),
   writes the next kickoff, commits and stops.
