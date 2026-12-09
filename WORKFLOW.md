# Workflow: the owner's manual

How RetrellysRAG gets built, step by step, and what to do next. Keep this page open when
you start a session. It is a living document: it says what is true now (CH-011).

## 1. What is next right now

Open the **current kickoff**:
[docs/prompts/kickoff-m1-tier1-end-to-end.md](docs/prompts/kickoff-m1-tier1-end-to-end.md).

- Its **"Resume here"** line says where work stands.
- Its **"The next step"** section says what the next session does.
- Its **"What is open"** section lists anything waiting for you.

To start a session, open a new chat in this folder and paste:

> Read docs/prompts/kickoff-m1-tier1-end-to-end.md and follow it.

Use the model and effort the kickoff names (section 3 below).

## 2. The flow

```mermaid
flowchart TD
    A[Specs written and approved by you] --> B
    subgraph M["Each milestone M0 to M7"]
        B["PLANNING session<br/>/start-milestone<br/>phase map + phase plan, plan review"] --> C{Who approves?}
        C -->|"first plan or phase map"| D[You approve]
        C -->|"later phase plan, no must-fix"| E[Coordinator approves, tells you]
        D --> F[Kickoff updated. Session stops]
        E --> F
        F --> G["IMPLEMENTATION session<br/>from the kickoff"]
        G --> H["Segment: about two waves<br/>tasks, then a review per unit, then fixes"]
        H --> I(["CHECK-IN<br/>safe to /compact or start a new session"])
        I -->|more segments| H
        I -->|all tasks done| J["CLOSE session<br/>/close-phase"]
        J --> K["Checks, hosted matrix green<br/>lessons, then check-in"]
        K --> L["/sweep-open-questions<br/>your questions in groups, then check-in"]
        L --> N[Next kickoff written. Session stops]
        N -->|next phase| B
        N -.->|"M1: interim phase I1, test and CI foundation, between P1 and P2"| B
    end
    N -->|last phase of the milestone| O[Milestone recorded complete in spec 16]
    O -->|next milestone| B
    G -.->|"a finding touches a decision"| P["/change-decision<br/>you choose an option"]
    P -.-> G
```

The same flow, in short:

```
PLANNING ──► (approval) ──► IMPLEMENTATION ──► segment ─► CHECK-IN ─┐
   ▲                         (new session)        ▲                 │
   │                                              └── more work ◄───┤
   │                                                                ▼
   └──── next phase or milestone ◄── CLOSE (/close-phase) ◄── all tasks done
```

## 3. Session types

Each session type starts fresh from the kickoff, and ends by updating the kickoff and stopping.

| Session | Starts with | Coordinator runs on | It ends when |
|---|---|---|---|
| Planning | The kickoff says "plan P<K>" (`/start-milestone`) | Opus, high effort | The plan is approved and the kickoff is updated for implementation |
| Implementation | The kickoff says "implement P<K>" | Opus, medium effort | Every task is done and reviewed; then it runs `/close-phase` |
| Close | `/close-phase` (often in the implementation session) | Opus, high effort | The lessons are applied, the open questions are swept and the next kickoff is written |
| Decision | `/change-decision` whenever a choice is needed | Same as the session it is in | The decision is logged and the specs are updated |

## 4. Check-ins: when it is safe to compact

A **check-in** is a planned stopping point. At a check-in no sub-agent is running,
every review has been audited, everything is committed and the kickoff is current.
Each plan marks check-ins about two waves apart. A close has two of its own.

When the coordinator says **"Check-in reached: safe to compact"**, you can:

| You want to | Do this |
|---|---|
| Keep going in this chat | Nothing. Or type `/compact` first if the chat is long |
| Stop for now | Close the chat. Later, start a new one from the kickoff (section 1) |
| Change course | Say so. Nothing is half-done at a check-in |

If a session stops by surprise (a usage limit), start a new chat. Paste the kickoff line
and add: "We hit the session limit. Resume, including any sub-agents." The work on disk
and the kickoff are enough to continue.

## 5. Tests, CI and pushes

| Question | Answer (D-112) |
|---|---|
| Run the whole suite | `uv run pytest` (parallel; leaves out `serial` tests), then `uv run pytest --serial` |
| Run one part while working | `uv run pytest --suite docs` (also `config`, `storage-core`, `storage-process`, `interfaces`, `pipeline`) |
| Run on Python 3.12 | `uv run --isolated --python 3.12 pytest` |
| Debug one test | `uv run pytest -n 0 tests/path/test_file.py::test_name` |
| When CI runs | On every push that changes code: the full matrix (Windows, macOS, Linux; Python 3.12 and 3.13). When only documents change: one short Linux job. It can also be started by hand |
| When work is pushed | At check-ins, not after every commit |

## 6. What needs you

| You decide | When it comes up |
|---|---|
| Design choices and decision changes | `/change-decision`: you get two to four options with a recommendation |
| The phase map and each milestone's first plan | At the end of a planning session |
| Open questions only you can answer | In groups of up to four, during `/sweep-open-questions` |
| Downloads, benchmarks, installs outside uv | The coordinator asks first and states the time and disk needed |
| A release, a change to the repository's settings, any push other than main at a check-in | Only when you say go |
| A spec change that is not already a decision you made | Its status goes to "in review" until you approve it |

## 7. Commands you can type

| Command | Use it to |
|---|---|
| `/start-milestone` | Plan a milestone or phase, or implement an approved plan |
| `/close-phase` | Close a phase or milestone: checks, lessons, open questions, next kickoff |
| `/sweep-open-questions` | Collect every open question and settle it, at any time |
| `/change-decision` | Change or add a design decision |
| `/compact` | Shrink the chat's context, best done at a check-in |

## 8. Where things live

| Looking for | Open |
|---|---|
| What is next | The current kickoff (section 1) |
| What gets built, and in which milestone | [docs/specs/16-roadmap.md](docs/specs/16-roadmap.md) |
| Why something is the way it is | [docs/decisions/decision-log.md](docs/decisions/decision-log.md) |
| What changed in a document, and why | [docs/changes.md](docs/changes.md) |
| The rules every session follows | [CLAUDE.md](CLAUDE.md) |
| How documents are written and kept | [docs/README.md](docs/README.md) |
| Plans, reviews and agent reports | [docs/plans/](docs/plans/) |
| Lessons from earlier milestones | `docs/plans/m*-lessons.md` |
