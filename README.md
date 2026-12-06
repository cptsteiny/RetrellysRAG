# RetrellysRAG

A retrieval plugin for AI agents that scales its own complexity to the job.

A small project gets fast keyword-plus-embedding search and may never need more. A
large, highly interconnected body of documents with hard questions can climb, tier
by tier, to knowledge-graph retrieval. RetrellysRAG measures the corpus and the
queries made against it, and moves up only when the evidence says a higher tier
would help and, for costly tiers, only when you agree.

## What it does

- **Six retrieval tiers**, from no index at all up to an LLM-built knowledge
  graph. New corpora start at Tier 1. Lazy variants defer expensive work until
  queries show it is needed.
- **Subscribable corpora.** Keep many separate corpora on one machine. Each agent
  queries only the ones it subscribes to, with a retrieval weight and a trust
  level for each.
- **Full attribution.** Every result traces to its source: file, version hash,
  page, lines, heading path, and where the format allows, the region on the page.
- **Conflict handling.** Disagreements between sources are detected, typed, and
  resolved by explainable policy, with the losing claims kept visible.
- **Built-in ingestion** for common document formats and source code, with
  tables, figures and scanned pages as optional toggles.
- **Model evaluation.** Compare candidate models for every role on your own
  hardware and documents, and adopt new ones without waiting for a release.

It runs locally as a Python MCP server, wrapped by a Claude Code plugin, with a
`retrellys` command-line tool.

## Status

In development. Milestone M0 (foundation) is complete and M1 is in progress; the roadmap
holds each milestone's status. How the work proceeds, and what comes next:
[WORKFLOW.md](WORKFLOW.md).

| To find | Look in |
|---|---|
| The specification | [docs/specs/](docs/specs/), starting with [00-master-spec.md](docs/specs/00-master-spec.md) |
| Build order | [docs/specs/16-roadmap.md](docs/specs/16-roadmap.md) |
| Why things are the way they are | [docs/decisions/decision-log.md](docs/decisions/decision-log.md) |
| The evidence behind the design | [docs/research/](docs/research/) |
| How the documentation is organized | [docs/README.md](docs/README.md) |
| The development flow and what is next | [WORKFLOW.md](WORKFLOW.md) |

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

RetrellysRAG re-implements methods from published research. A screening of
intellectual-property risk is in
[docs/research/07-ip-and-patent-screening.md](docs/research/07-ip-and-patent-screening.md).
It is not legal advice; anyone distributing RetrellysRAG commercially should
obtain their own review.
