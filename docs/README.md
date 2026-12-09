# RetrellysRAG documentation map

Everything about the design and development of RetrellysRAG lives under `docs/`.
This file says what goes where and the conventions each kind of document follows.

## Tree

```
docs/
├── README.md                  this file
├── changes.md                 the changes log: history of every living document
├── specs/                     what to build (the specification)
│   ├── README.md              index of spec files with a status for each
│   ├── 00-master-spec.md      purpose, scope, principles, architecture,
│   │                          glossary, cross-cutting contracts
│   ├── 01-data-model-and-provenance.md
│   ├── 02-storage.md
│   ├── 03-ingestion.md
│   ├── 04-retrieval-tiers.md
│   ├── 05-query-pipeline.md
│   ├── 06-escalation-and-diagnostics.md
│   ├── 07-corpora-and-subscriptions.md
│   ├── 08-conflict-resolution.md
│   ├── 09-models-and-providers.md
│   ├── 10-mcp-api.md
│   ├── 11-plugin-and-cli.md
│   ├── 12-configuration.md
│   ├── 13-operations.md
│   ├── 14-evaluation-and-telemetry.md
│   ├── 15-security-and-privacy.md
│   ├── 16-roadmap.md
│   └── reviews/               spec review reports, one per review
├── plans/                     how to build it (a plan per milestone, or a phase map and phase plans)
├── prompts/                   kickoff prompts for sessions and sub-agents
├── research/                  research reports (inputs to the specs)
└── decisions/
    └── decision-log.md        every settled decision, append-only
```

## What each directory is for

| Directory | Holds | Written when |
|---|---|---|
| `specs/` | The specification: requirements and design, one file per subsystem under a master spec. | During design; revised when a decision changes. |
| `plans/` | Implementation plans. Each covers one roadmap milestone and cites the requirement IDs it implements. | Before starting a milestone. |
| `prompts/` | Kickoff prompts that start a development session or brief a sub-agent, so work can resume cold. | Alongside each plan, and whenever a repeatable task needs a standing brief. |
| `research/` | Sourced research reports. Specs cite these for evidence. | Before or during design. Not edited afterwards except to correct errors. |
| `decisions/` | The decision log. | Each time a design decision is settled. |
| `changes.md` | The changes log: one `CH-NNN` row per change to a living document. | With every such change. |

## Conventions

**The master spec owns anything shared.** The glossary, identifier formats, the
evidence-package shape and the configuration namespace are defined once in
`specs/00-master-spec.md`. Subsystem specs refer to those definitions and never
redefine them.

**Every requirement has an ID.** The form is a three-letter subsystem prefix and a
number, for example `ING-012`. The prefixes are listed in `specs/README.md`.
Implementation plans and tests cite these IDs. An ID is never reused; a withdrawn
requirement keeps its ID and is marked withdrawn.

**Each spec file starts with a header** giving its status (`draft`, `in review` or
`approved`), Last changed `<date> (CH-NNN)`, and the decision-log entries it
implements.

**The decision log is append-only.** A changed decision gets a new entry that names
the entry it supersedes. Specs must agree with the log. Its "Working agreements" list
is the exception: it is living and edited in place.

**Living documents and records.**

| Kind | Files | How they change |
|---|---|---|
| Living | Specs and `specs/README.md`; plans and phase maps; lessons files (`plans/m*-lessons.md`); kickoffs; standing briefs `prompts/agent-*.md`; `CLAUDE.md`; this file; `.claude/rules/`, `.claude/agents/`, `.claude/skills/`; the decision log's "Working agreements" | Edited in place to say what is true now |
| Record | Decision-log entries; `changes.md`; review files (`plans/reviews/`, `specs/reviews/`); agent reports (`plans/reports/`); research; finished one-off records in `prompts/` (owner questions, review-pass findings, audits, finished kickoffs) | Added to at the end only (a review's audit goes after its findings); edited only to correct an error |

**In-place revision.** A living document never gains a dated "update", an addendum,
an "as amended" note, a "Settled ... the question as it stood" paragraph, or a status
cell that piles up dated sentences. Its text is rewritten to the current truth, and
the history goes to `changes.md`.

**The changes log.** `changes.md` is a table `| CH | Date | Files | Change | Why |`.
Rows are numbered `CH-NNN` in order, added at the end and never edited. "Why" names
the cause: a `D-NNN`, a review finding ID with its review file, or "owner, <date>". A
decision still gets its own `D-NNN` entry, and its CH row cites it.

**Annotations.** Where a reader of a living document needs to know why something is
as it is, the sentence or row ends with `(CH-NNN)`, or `(D-NNN)` when a decision is
the reason. No dates, reviewer names or narrative inside the text.

**Open points.**

| Rule | Detail |
|---|---|
| Settling | The answer goes into the body (requirements or design) and the point is removed from "Open points". The CH row records the question and how it was settled |
| Numbering | Open points keep their numbers. A removed number is never reused; a gap is normal |
| Citations | A living document or code comment that cites a removed point is changed to cite the requirement or section that now holds the answer. Records keep their old citations; the CH row resolves them |

**Test runs name a suite.** The test suite is split into six capability suites
(`docs`, `config`, `storage-core`, `storage-process`, `interfaces`, `pipeline`; spec 16,
RDM-222). A document that tells an agent or a person to run tests names the suite
(`uv run pytest --suite docs`) or the full parallel run (`uv run pytest`), and the
`serial` pass (`uv run pytest --serial`) where the whole suite is meant (D-112).

**Requirement IDs never change**, even when a requirement moves to the section of its
topic.

**A spec change during implementation** stays `approved` when it carries a decision
the owner agreed to, or clarifies something inside an approved decision, after a
`spec-reviewer` pass with no must-fix finding left; the owner is told. Any other
change in substance sets the spec to `in review` until the owner approves it.
Wording-only edits need neither.

**File names.**

| Kind | Pattern | Example |
|---|---|---|
| Spec | `NN-topic.md` | `03-ingestion.md` |
| Plan | `YYYY-MM-DD-m<N>-<slug>.md` | `2026-12-01-m1-hybrid-foundation.md` |
| Phase map of a large milestone | `YYYY-MM-DD-m<N>-phases.md` | `2026-12-01-m1-phases.md` |
| Phase plan | `YYYY-MM-DD-m<N>-p<K>-<slug>.md` | `2026-12-01-m1-p1-storage-core.md` |
| Milestone lessons and carry-forward (one per milestone, a section per phase; cite them as every `plans/m*-lessons.md`) | `m<N>-lessons.md` (in `plans/`) | `m0-lessons.md` |
| Spec review report | `<spec stem>-<date>.md` (in `specs/reviews/`) | `02-storage-2026-12-05.md` |
| Kickoff prompt | `kickoff-m<N>-<slug>.md` | `kickoff-m1-hybrid-foundation.md` |
| Standing sub-agent prompt | `agent-<purpose>.md` | `agent-spec-reviewer.md` |
| Research report | `NN-topic.md` | `01-rag-algorithms.md` |

**Order of work for any milestone:** spec approved, then plan written and approved,
then kickoff prompt written, then implementation, which starts in a new session from the
kickoff prompt. The planning session ends when the kickoff prompt is written. A phased
milestone repeats this at each phase.
