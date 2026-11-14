# RetrellysRAG specification index

The specification is one master spec plus one file per subsystem. Read
`00-master-spec.md` first: it defines everything shared (glossary, identifiers,
capability switches, the evidence package, configuration roots, the tool catalog).
Subsystem specs refer to those definitions and do not redefine them.

## Files and status

| File | Subsystem | Requirement prefix | Status |
|---|---|---|---|
| `00-master-spec.md` | Purpose, principles, architecture, shared contracts | `MST` | not started |
| `01-data-model-and-provenance.md` | Entities, identifiers, provenance, citations | `DAT` | not started |
| `02-storage.md` | Corpus database, vector files, registry, jobs, migrations | `STO` | not started |
| `03-ingestion.md` | Sources, parsing, special objects, chunking, sync | `ING` | not started |
| `04-retrieval-tiers.md` | T0–T5 algorithms, lazy and eager variants | `TIR` | not started |
| `05-query-pipeline.md` | Per-query routing, cross-corpus fusion, evidence package, answer mode | `QRY` | not started |
| `06-escalation-and-diagnostics.md` | Signals, probes, tier promotion and demotion, consent | `ESC` | not started |
| `07-corpora-and-subscriptions.md` | Corpus lifecycle, subscriptions, weights, linked groups, access rules | `COR` | not started |
| `08-conflict-resolution.md` | Detection, classification, policy cascade, rulings | `CFL` | not started |
| `09-models-and-providers.md` | Roles, providers, catalog, discovery, scout, switching | `MOD` | not started |
| `10-mcp-api.md` | Tools, resources, toolsets, server instructions | `API` | not started |
| `11-plugin-and-cli.md` | Claude Code plugin wrapper and the command-line interface | `PLG` | not started |
| `12-configuration.md` | Layers, keys, defaults, explain | `CFG` | not started |
| `13-operations.md` | Jobs, export and import, snapshots, audit trail, budgets, housekeeping | `OPS` | not started |
| `14-evaluation-and-telemetry.md` | Query log, quality signals, golden-query harness, bake-off tests | `EVL` | not started |
| `15-security-and-privacy.md` | Threats, untrusted content, secrets, model safety, cloud privacy | `SEC` | not started |
| `16-roadmap.md` | Milestones M0–M7 and what each delivers | `RDM` | not started |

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
