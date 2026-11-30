# RetrellysRAG documentation map

Everything about the design and development of RetrellysRAG lives under `docs/`.
This file says what goes where and the conventions each kind of document follows.

## Tree

```
docs/
├── README.md                  this file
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
│   └── 16-roadmap.md
├── plans/                     how to build it (a plan per milestone, or a phase map and phase plans)
├── prompts/                   kickoff prompts for sessions and sub-agents
├── research/                  research reports (inputs to the specs)
├── decisions/
│   └── decision-log.md        every settled decision, append-only
└── reference/                 material supplied by the project owner
```

## What each directory is for

| Directory | Holds | Written when |
|---|---|---|
| `specs/` | The specification: requirements and design, one file per subsystem under a master spec. | During design; revised when a decision changes. |
| `plans/` | Implementation plans. Each covers one roadmap milestone and cites the requirement IDs it implements. | Before starting a milestone. |
| `prompts/` | Kickoff prompts that start a development session or brief a sub-agent, so work can resume cold. | Alongside each plan, and whenever a repeatable task needs a standing brief. |
| `research/` | Sourced research reports. Specs cite these for evidence. | Before or during design. Not edited afterwards except to correct errors. |
| `decisions/` | The decision log. | Each time a design decision is settled. |
| `reference/` | Outside material such as earlier designs. Informative only, never binding. | When supplied. |

## Conventions

**The master spec owns anything shared.** The glossary, identifier formats, the
evidence-package shape and the configuration namespace are defined once in
`specs/00-master-spec.md`. Subsystem specs refer to those definitions and never
redefine them.

**Every requirement has an ID.** The form is a three-letter subsystem prefix and a
number, for example `ING-012`. The prefixes are listed in `specs/README.md`.
Implementation plans and tests cite these IDs. An ID is never reused; a withdrawn
requirement keeps its ID and is marked withdrawn.

**Each spec file starts with a header** giving its status (`draft` or `approved`),
the date it was last changed, and the decision-log entries it implements.

**The decision log is append-only.** A changed decision gets a new entry that names
the entry it supersedes. Specs must agree with the log.

**File names.**

| Kind | Pattern | Example |
|---|---|---|
| Spec | `NN-topic.md` | `03-ingestion.md` |
| Plan | `YYYY-MM-DD-m<N>-<slug>.md` | `2026-12-01-m1-hybrid-foundation.md` |
| Phase map of a large milestone | `YYYY-MM-DD-m<N>-phases.md` | `2026-12-01-m1-phases.md` |
| Phase plan | `YYYY-MM-DD-m<N>-p<K>-<slug>.md` | `2026-12-01-m1-p1-storage-core.md` |
| Milestone lessons and carry-forward | `m<N>-lessons.md` (in `plans/`) | `m0-lessons.md` |
| Kickoff prompt | `kickoff-m<N>-<slug>.md` | `kickoff-m1-hybrid-foundation.md` |
| Standing sub-agent prompt | `agent-<purpose>.md` | `agent-spec-reviewer.md` |
| Research report | `NN-topic.md` | `01-rag-algorithms.md` |

**Order of work for any milestone:** spec approved, then plan written and approved,
then kickoff prompt written, then implementation, which starts in a new session from the
kickoff prompt. The planning session ends when the kickoff prompt is written. A phased
milestone repeats this at each phase.
