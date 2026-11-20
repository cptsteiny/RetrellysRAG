# RetrellysRAG specification index

The specification is one master spec plus one file per subsystem. Read
`00-master-spec.md` first: it defines everything shared (glossary, identifiers,
capability switches, the evidence package, configuration roots, the tool catalog).
Subsystem specs refer to those definitions and do not redefine them.

## Files and status

| File | Subsystem | Requirement prefix | Status |
|---|---|---|---|
| `00-master-spec.md` | Purpose, principles, architecture, shared contracts | `MST` | in review |
| `01-data-model-and-provenance.md` | Entities, identifiers, provenance, citations | `DAT` | in review |
| `02-storage.md` | Corpus database, vector files, registry, jobs, migrations | `STO` | in review |
| `03-ingestion.md` | Sources, parsing, special objects, chunking, sync | `ING` | in review |
| `04-retrieval-tiers.md` | T0–T5 algorithms, lazy and eager variants | `TIR` | in review |
| `05-query-pipeline.md` | Per-query routing, cross-corpus fusion, evidence package, answer mode | `QRY` | in review |
| `06-escalation-and-diagnostics.md` | Signals, probes, tier promotion and demotion, consent | `ESC` | in review |
| `07-corpora-and-subscriptions.md` | Corpus lifecycle, subscriptions, weights, linked groups, access rules | `COR` | in review |
| `08-conflict-resolution.md` | Detection, classification, policy cascade, rulings | `CFL` | in review |
| `09-models-and-providers.md` | Roles, providers, catalog, discovery, scout, switching | `MOD` | in review |
| `10-mcp-api.md` | Tools, resources, toolsets, server instructions | `API` | in review |
| `11-plugin-and-cli.md` | Claude Code plugin wrapper and the command-line interface | `PLG` | in review |
| `12-configuration.md` | Layers, keys, defaults, explain | `CFG` | in review |
| `13-operations.md` | Jobs, export and import, snapshots, audit trail, budgets, housekeeping | `OPS` | in review |
| `14-evaluation-and-telemetry.md` | Query log, quality signals, golden-query harness, bake-off tests | `EVL` | in review |
| `15-security-and-privacy.md` | Threats, untrusted content, secrets, model safety, cloud privacy | `SEC` | in review |
| `16-roadmap.md` | Milestones M0–M7 and what each delivers | `RDM` | in review |

Status values: `not started`, `draft`, `in review`, `approved`.

## How the files relate

```
                      00 master spec
                           |
   +-----------+-----------+-----------+-----------+
   |           |           |           |           |
01 data     02 storage  09 models   12 config   15 security
   |           |           |
03 ingestion --+-----------+
   |
04 retrieval tiers
   |
05 query pipeline ---- 08 conflict resolution
   |                   07 corpora and subscriptions
06 escalation ------- 14 evaluation and telemetry
   |
10 MCP API ---- 11 plugin and CLI ---- 13 operations
   |
16 roadmap
```

## Traceability

Each spec file's header lists the decision-log entries it implements
(`docs/decisions/decision-log.md`). Each requirement has an ID with the file's
prefix. Implementation plans in `docs/plans/` cite requirement IDs.
