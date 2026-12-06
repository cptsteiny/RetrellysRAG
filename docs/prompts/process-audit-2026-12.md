# Audit: development skills, helpers and the end-to-end flow

| | |
|---|---|
| Date | 2026-12-05 |
| Question | Are there gaps in the project's skills, agents, rules and tools across the whole development flow, in particular at the move from one phase or milestone to the next? Do they all require documents to be updated in place? |
| Read | `CLAUDE.md`; `docs/README.md`; `.claude/skills/` (2 skills); `.claude/agents/` (6 agents); `.claude/rules/` (4 files); `.claude/settings.json`; `docs/prompts/` (standing briefs and kickoffs); `tools/`; the decision log's working agreements; spec headers and "Open points" sections; the M1 phase map, the P1 plan and the M1 kickoff; the coordinator's memory notes |
| Status | Report only. Nothing has been changed. Each recommendation waits for the owner |

## 1. Summary

- **No skill handles the move from one phase or milestone to the next.** Today it is a
  paragraph in each kickoff ("Close the phase") plus one step in `start-milestone`. M0's
  close (the audit, the reconciliation inventory, `m0-lessons.md`) was done by hand, with no
  procedure. Phases have no lessons step at all.
- **No skill sweeps open questions.** Open questions sit in at least six places: spec "Open
  points", plan "Open points", the phase map's owner sections, the kickoff's "Deferred
  findings", review-file audits and agent reports. Nothing collects them.
- **The rules say "append" in places where they should say "update in place".** The
  decision log is append-only by design, and that is right. But specs, plans and kickoffs
  have picked up the same habit: settled open points stay as history, plan status cells
  build up dated sentences, requirements carry inline histories, and follow-up
  requirements are filed by where they came from instead of by topic.
- **Some working rules live only in the coordinator's private memory**, not in the repo:
  keep the kickoff current, every deferral gets a milestone, gap closure at milestone close,
  approved plan steps need no new approval, no CI until the go-ahead. A session on another
  machine, or a sub-agent, never sees them.
- **Smaller gaps:**
  - The agent files name `m0-lessons.md` by its file name.
  - `spec-reviewer` cannot write its own report file.
  - The M1 kickoff's phase close says "push", which the current no-CI rule forbids.
  - It is unclear who approves a spec edit made during implementation.

## 2. What exists today

| Kind | Item | What it does | How it starts |
|---|---|---|---|
| Skill | `start-milestone` | Checks the specs, writes the plan (or phase map and phase plans), writes the kickoff, implements with reviews, runs the completion checks | By hand, at the start of a milestone and of each implementation session |
| Skill | `change-decision` | Adds a decision log entry and carries it through the specs | By hand, or when a finding touches a decision |
| Agent | `spec-writer`, `spec-reviewer` | Draft or revise one spec file; review one spec file | Dispatched by the coordinator |
| Agent | `plan-reviewer` | Reviews a plan or phase plan | Dispatched, before approval |
| Agent | `implementer`, `code-reviewer` | One task, test first; adversarial review of one review unit | Dispatched, during implementation |
| Agent | `researcher` | Sourced web research | Dispatched |
| Rules | `decisions.md`, `specs.md`, `python.md`, `testing.md` | Load automatically for matching paths | Automatic |
| Briefs | `agent-spec-writer.md`, `agent-spec-reviewer.md` | Standing briefs for the spec agents | Read by the agents |
| Kickoffs | `kickoff-*.md` | Start each session cold | Pasted by the owner |
| One-off records | `kickoff-owner-questions.md`, `review-pass-findings.md`, `macos-move-audit.md` | Records of past phases (owner questions, spec review pass, the move to macOS) | Not reusable as written |
| Tools | `spec_check.py`, `trace_check.py`, `tools/supply_chain/` | Requirement IDs and map ranges; untested IDs per milestone or phase; licences and the dependency register | By hand, and in CI |

Generic plugin skills (`superpowers:*`) are used inside these steps, for example
`writing-plans` inside `start-milestone`. None of them is project-specific.

## 3. Gaps

| # | Gap | Evidence | Effect |
|---|---|---|---|
| G1 | No transition skill (phase or milestone close) | The kickoff's "Close the phase" section; `start-milestone` section 5 steps 5 and 6; M0 closed by hand (`m0-audit.md`, `m0-reconciliation-inventory.md`) | Each close is improvised. A phase that teaches something only reaches the next one if the coordinator happens to write it into a kickoff |
| G2 | No lessons step per phase | Lessons are written once per milestone (`m0-lessons.md`; the kickoff says "When P7 is done ... write M1's lessons file") | M1 has seven phases. Lessons from P1, such as the Windows flakes, test races, the tie rule and how REPLACE slipped past triggers, wait until P7 |
| G3 | No sweep of open questions | Open items are kept in spec and plan "Open points", phase map sections 7 and 8, kickoff "Deferred findings", review audits and report "Deviations". A rough count finds about 195 spec open points across 17 files: about 165 are marked settled but kept as history, and about 30 are still open | Nothing proves every question is answered, or that each answer reached every document it touches |
| G4 | No in-place rule for specs, plans and kickoffs | See section 4 | Documents read as a history of changes rather than the current truth, and they keep growing (spec 02 open points, the P1 plan's status cell, the 369-line kickoff) |
| G5 | Working rules only in private memory | Coordinator memory: keep the kickoff current; deferrals get a milestone; gap closure, not perfection; approved plan steps need no new approval; no CI until the go-ahead | Another machine or session misses them |
| G6 | Lessons file named by its file name | `implementer.md`, `code-reviewer.md`, `plan-reviewer.md` and `testing.md` all name `m0-lessons.md` | From M2 on, agents will miss the M1 lessons |
| G7 | `spec-reviewer` cannot write | Its tools are Read, Grep and Glob. `review-pass-findings.md` exists only because reports had to be copied by hand | Against CLAUDE.md ("every sub-agent writes its output to a file"); reports are lost at a session limit |
| G8 | Spec approval during implementation is unclear | `change-decision` step 5.3 says a spec changed in substance goes back to `in review`. In practice, spec edits during P1 (STO-347, the section 18 additions) stayed `approved`, after a spec-reviewer pass | The rule and the practice differ. Either is workable, but it should be written down |
| G9 | No fallback when CI is unavailable | The kickoff's phase close says "commit, push"; CLAUDE.md's checks assume CI | A close cannot follow its own procedure while CI is paused |
| G10 | Kickoffs do two jobs | The M1 kickoff is both the start-up brief and a running log: 369 lines, with stale rows such as "In flight (2026-12-02)" | Each fresh session reads history it does not need, and the kickoff itself breaks the in-place rule |
| G11 | No helper that lists open items | `spec_check.py` checks IDs only | The sweep in G3 has to be done by hand or by an agent reading 17 files |
| G12 | No check that a spec's "Implements decisions" list matches the log | Done by hand in `change-decision` step 5.1 | Small but easy to miss |

## 4. In-place updates: where documents append today

| Where | Pattern today | In-place form |
|---|---|---|
| Spec "Open points" | A settled point stays, marked "Settled ... The question as it stood: ..." (spec 02: 15 of 21 settled) | The answer moves into the body. The open point is removed, and the change log records it |
| Spec requirements | Inline history, for example "Known limit (accepted by the coordinator at review R7 on 2026-12-04, RF10c-F1; kept by the owner on 2026-12-05, D-110 ...)" | Current text only, ending with a short tag such as `(D-110; CH-042)` |
| Spec structure | Follow-up requirements grouped by origin (spec 02 section 19.1, "Follow-ups from the M0 review": STO-341 to STO-347) | Each requirement in the section of its topic (busy jobs in section 12, opens in section 4). The IDs stay the same |
| Plan status cell | Dated sentences pile up ("2026-11-30: aligned ... **Complete locally, 2026-12-05** ...") | One current status line, with history in the change log |
| Plan tasks | "The text below is the brief as written; the specs as reviewed govern" (P1 Task 1) | Either update the task text, or, for a finished plan, freeze it with one line saying so |
| Kickoff state | Every round's history kept in the tables | A short current state (what is done, what is next, what is open); history goes to the change log and the review files |
| Decision log | Append-only | **Keep as it is.** It is the log; superseding entries are correct |
| Review files, agent reports, research | Records, with audits appended | **Keep as they are.** They are records of an event, not living documents |

**Proposed mechanism.**
- Add one project change log, `docs/changes.md`, as a table: `CH-NNN`, date, files, what
  changed, why (a link to a decision, review finding or owner instruction).
- Living documents (specs, plans, phase maps, kickoffs, rules, agent files, skills) are
  edited in place to say what is true now.
- Where a reader needs to know why, a short annotation `(CH-NNN)` points to the log.
- Each spec header's "Last changed" also names the last `CH-NNN`.
- This replaces the prose histories. It does not replace the decision log: a decision
  still gets a `D-NNN` entry, and its `CH` row links to it.
- A one-time clean-up pass would bring the existing specs into this form. That pass is a
  documentation-only change, reviewed by `spec-reviewer`.

## 5. Recommendations

| # | Change | Closes |
|---|---|---|
| R1 | **New skill `close-phase`** for phases and milestones. Steps: (1) run the plan's completion checks; (2) collect lessons from the review audits, agent reports, fix rounds and failures of the phase, into `docs/plans/m<N>-lessons.md`, edited in place with a section per phase; (3) put each lesson where it takes effect (rules, agent files, a skill, the next plan's carry-forward, or a spec), with the target named per lesson; (4) run the open-question sweep (R2); (5) update the roadmap, phase map and plan status in place, with a `CH` row; (6) write the next kickoff (a planning kickoff, or an implementation kickoff when the next plan is already approved); (7) commit, tell the owner, and stop. At milestone close it also runs the milestone exit checks and records the milestone complete in spec 16 | G1, G2, G9 (with a stated CI step), G10 |
| R2 | **New skill `sweep-open-questions`**, run inside `close-phase` and also on its own. It lists every open item from the sources in G3, groups them as answered (and carried everywhere), answered but not carried, or unanswered. It carries the answered ones through in place. It brings the unanswered ones to the owner in groups, with options and a recommendation (the method of `kickoff-owner-questions.md`, made reusable) | G3 |
| R3 | **New tool `tools/open_items.py`**: lists unsettled open points in specs, plans and the phase map, and open rows of the kickoff's deferred list, with file and line. Test first, like the other tools | G11, and it supports R2 |
| R4 | **In-place rule** in CLAUDE.md "Writing documents", `docs/README.md` conventions, `.claude/rules/specs.md`, `agent-spec-writer.md`, `spec-writer.md`, `change-decision` (step 5) and `start-milestone`: living documents say what is true now; history goes to `docs/changes.md`; annotations are `(CH-NNN)`; the decision log, reviews, reports and research stay append-only records. Add a `.claude/rules/plans.md` for `docs/plans/**` and `docs/prompts/**` with the same rule | G4 |
| R5 | **One-time clean-up pass** (documentation only): move settled open points into the specs' bodies, refile spec 02 section 19.1 by topic, cut inline histories down to tags, and reset the P1 plan's status cell and the M1 kickoff to their current state. Done after R4, by `spec-writer` on Sonnet with `spec-reviewer` checks; requirement IDs unchanged | G4, G10 |
| R6 | **Split the kickoff in two**: a short kickoff (how to start, current state, next step, at most about 150 lines) and the change log for history. `close-phase` keeps the kickoff short | G10 |
| R7 | **Move the memory-only rules into the repo**: CLAUDE.md (keep the kickoff current; deferrals get a requirement and milestone; gap closure at close; approved plan steps need no new approval) and the decision log's working agreements (the CI rule once it is settled) | G5 |
| R8 | **Name lessons files by pattern**, not by file name: "every `docs/plans/m*-lessons.md`" in the three agent files and `testing.md` | G6 |
| R9 | **Give `spec-reviewer` the Write tool**, limited by its brief to its own report file under `docs/specs/reviews/` or `docs/plans/reviews/` | G7 |
| R10 | **Write down who approves a spec change made during implementation.** Recommended: a change the owner already agreed to (a decision) or a clarification within an approved decision stays `approved` after a `spec-reviewer` pass with no must-fix finding, and the owner is told. Anything else goes to `in review` and the owner. Put this in `change-decision` and the working agreements | G8 |
| R11 | **CI step with a fallback** in `close-phase`: if CI is available, the matrix must be green; if not, the close is recorded as "complete locally" and check 7 is carried in the kickoff until it runs. The shape of CI itself waits for the CI decision | G9 |
| R12 | **Small check in `spec_check.py`**: each spec header's "Implements decisions" names only real `D-NNN` entries, and each `D-NNN` a spec cites in its body appears in its header | G12 |

Not recommended: a separate skill for resuming after a session limit (the kickoff's
"Session limits and stalls" section works), or more agents (the six cover the work).

## 6. The flow, with the hand-invoked skills (current, and with R1 and R2)

```
Spec work (one-off; done for M0..M7)
  spec-writer / spec-reviewer agents -> owner questions -> owner approves the specs

For each milestone:
  [new session] start-milestone   (planning session)
      check the specs are approved
      phased?  phase map + P1 plan        (owner approves both)
      single?  plan                       (owner approves)
      plan-reviewer -> fixes
      write the kickoff               -> STOP
  For each phase K:
    [new session, from the kickoff] start-milestone section 5  (implementation session)
        waves of implementer agents (at most 4)
        code-reviewer per review unit -> coordinator audit -> fix / defer / ask owner
        change-decision  (whenever a finding touches a decision, or the owner wants one)
        sweep-open-questions  (on its own, whenever useful)          [R2, new]
    [same session] close-phase                                        [R1, new]
        completion checks (+ CI, or "complete locally")
        lessons for phase K -> m<N>-lessons.md -> carried to rules/agents/next plan
        sweep-open-questions
        documents updated in place, with a CH row each
        next kickoff written              -> STOP
    Phase K+1's plan: drafted during phase K (allowed), or in a planning session
      started by close-phase's kickoff; coordinator approves after plan-reviewer
  Last phase: close-phase also runs the milestone exit checks and records the
  milestone complete in spec 16 -> kickoff for the next milestone's planning session
```

New sessions start at three points: (1) a planning session from a planning kickoff;
(2) an implementation session from an implementation kickoff; (3) after a session limit,
from the same kickoff, resuming stopped agents with SendMessage. Every session ends by
updating the kickoff and stopping.

## 7. Suggested order, if approved

1. R4 and R7 first: they set the rules the rest are written under.
2. R1, R2 and R3 together: the skills and their helper tool.
3. R8, R9, R10 and R12: small edits.
4. R5 and R6: the clean-up pass, then run `close-phase` for the first time on P1 itself,
   after the CI decision (R11).

## 8. Outcome (added 2026-12-06)

The owner approved every recommendation on 2026-12-05, and asked that every existing skill that edits documents carry the in-place rule. All of it was carried out, as `docs/changes.md` CH-001 to CH-010 record:
- **R4, R7 to R10:** CH-001.
- **R1, R2, R11:** CH-002.
- **R3 and R12:** CH-003.
- **R5, the spec clean-up:** CH-004 to CH-008, reviewed in `docs/specs/reviews/inplace-cleanup-2026-12-06.md`, with fixes in CH-010.
- **R6, the M1 kickoff:** CH-009.

R12 lives in `tools/doc_check.py`, not `spec_check.py`, because spec 16 section 11.1 fixes that script's text. Running `close-phase` on P1 waits for the owner's CI decision.
