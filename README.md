# RetrellysRAG

**Work in progress.** RetrellysRAG is under active development and has no release yet. It
is not yet usable, and its interfaces and data formats may change. The [roadmap](#roadmap)
below shows what is built and what comes next; [WORKFLOW.md](WORKFLOW.md) explains how the
work proceeds.

A retrieval plugin for AI agents that is designed to scale its own complexity to the job.

A small project gets fast keyword-plus-embedding search and may never need more. A
large, highly interconnected body of documents with hard questions can climb, tier
by tier, to knowledge-graph retrieval. RetrellysRAG is designed to measure the
corpus and the queries made against it, and to move up only when the evidence says a
higher tier would help and, for costly tiers, only when you agree.

## What it is designed to do

These are the planned capabilities. The roadmap below shows which are built.

- **Six retrieval tiers**, from no index at all up to an LLM-built knowledge
  graph. New corpora will start at Tier 1. Lazy variants will defer expensive work
  until queries show it is needed.
- **Subscribable corpora.** Many separate corpora on one machine. Each agent will
  query only the ones it subscribes to, with a retrieval weight and a trust level
  for each.
- **Full attribution.** Every result will trace to its source: file, version hash,
  page, lines, heading path, and where the format allows, the region on the page.
- **Conflict handling.** Disagreements between sources will be detected, typed, and
  resolved by explainable policy, with the losing claims kept visible.
- **Built-in ingestion** for common document formats and source code, with
  tables, figures and scanned pages as optional toggles.
- **Model evaluation.** Compare candidate models for every role on your own
  hardware and documents, and adopt new ones without waiting for a release.

It is designed to run locally as a Python MCP server, wrapped by a Claude Code
plugin, with a `retrellys` command-line tool.

## Roadmap

The work is organised spec first: the specification (`docs/specs/`) and its decisions are
written and agreed, then a plan per milestone, then the code, test first, with every test
tracing to a requirement. Spec 16 divides the build into milestones M0 to M7; each is complete
only when every requirement it covers has a passing test.

| Milestone | Name | What a user can do | Status |
|---|---|---|---|
| M0 | Foundation | Run the tests, start the worker loop and drive test-only tools through the command line and the MCP layer; nothing searches yet | complete |
| M1 | Tier 1 end to end (first usable release) | Install the plugin or CLI, create a corpus, ingest files, search with hybrid retrieval, open and verify citations, export, snapshot and restore | in progress |
| M2 | Precision and conflicts | Choose a tier, get reranked results, see conflicts with the preferred claim and why each loser lost | planned |
| M3 | Escalation and model evaluation | Read tier reports, let cheap tiers promote and demote on measured benefit, switch embedding models, run a bake-off | planned |
| M4 | Contextual tier | Enable T3 with an API provider or host-delegated work, ask `deep` questions, set spend caps | planned |
| M5 | Associative tier | Turn on T4, get graph-assisted results for multi-entity questions, declare linked groups | planned |
| M6 | Knowledge-graph tier | Enable T5 after consent and ask corpus-wide questions answered by cited map-reduce | planned |
| M7 | Rich ingestion and scale | Ingest scanned PDFs, tables, figures, URLs and git sources, watch folders, and use an approximate index for very large corpora | planned |

M1 is built in phases: P1 (the storage core) and I1 (the test and CI foundation, and this
repository's publication) are closed; P2 (ingestion) is next, and P3 to P7 follow.

## Install

There is no release yet, so there is nothing to install. The planned routes are the Python
package `retrellysrag` on PyPI, with its `retrellys` command, and the Claude Code plugin
marketplace served from this repository (D-047). `uv` will be a prerequisite.

## Documentation

| To find | Look in |
|---|---|
| The specification | [docs/specs/](docs/specs/), starting with [00-master-spec.md](docs/specs/00-master-spec.md) |
| Build order | [docs/specs/16-roadmap.md](docs/specs/16-roadmap.md) |
| Why things are the way they are | [docs/decisions/decision-log.md](docs/decisions/decision-log.md) |
| The evidence behind the design | [docs/research/](docs/research/) |
| How the documentation is organized | [docs/README.md](docs/README.md) |
| The development flow and what is next | [WORKFLOW.md](WORKFLOW.md) |
| How to take part | [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md) |
| How to report a vulnerability | [SECURITY.md](SECURITY.md) |

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

RetrellysRAG re-implements methods from published research. A screening of
intellectual-property risk is in
[docs/research/07-ip-and-patent-screening.md](docs/research/07-ip-and-patent-screening.md).
It is not legal advice; anyone distributing RetrellysRAG commercially should
obtain their own review.
