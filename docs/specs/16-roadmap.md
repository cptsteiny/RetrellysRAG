# 16 - Roadmap

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-16 |
| Implements decisions | D-007, D-036, D-041, D-043 |
| Requirement prefix | `RDM` |
| Depends on | 00 to 15 (every spec; this file only places their requirements) |

## 1. Purpose and how to read the map

This file orders the work. It says which milestone, M0 to M7 (D-041), delivers each
requirement of every spec, what a user can do at the end of each milestone, what it
depends on, how its completion is tested, and what could go wrong. It decides no
behaviour and changes no requirement. A placement follows the owner spec's own
milestone section; where two specs disagree, the dependency wins and the conflict is
listed under "Open points". There are no dates and no effort estimates: D-041 fixes
order, not a schedule.

The requirement map (section 11) is a table of ranges per prefix. Every requirement
ID falls in exactly one range, so a requirement added to a spec later is already
placed when its number lies inside the range of its section. A requirement that
applies to every milestone is placed where it first applies and is first tested. A
requirement an owner spec delivers in parts is placed where its first part arrives,
and the row's `What` says `parts`.

| ID | Requirement |
|---|---|
| RDM-001 | **Map completeness.** The script of section 11 reports no defined ID that falls in no range or in more than one, and no overlapping, reversed or missing range. It is run after every change to a spec. |
| RDM-002 | **Partition.** For each prefix the ranges run from 001 to 999 with no gap and no overlap, so no future ID can fall outside the map. |
| RDM-003 | **No behaviour.** This file adds no behaviour. Every placement that differs from an owner spec's milestone section, or that resolves a conflict between two, is listed under "Open points" with the reading followed. |
| RDM-004 | **No schedule.** This file holds no date of delivery and no effort figure. |
| RDM-005 | **Usable software.** Each milestone ends with software a stated kind of user can run (D-041). The plan for the milestone repeats that statement at its head. M0 is usable by developers only. |

## 2. Reading the milestone sections

Each section gives the goal, what a user can do, what it delivers by spec, what it
depends on, exit criteria (RDM-100 to RDM-172; RDM-100 and RDM-101 apply to every
milestone) and risks. A milestone is complete only when all its exit criteria pass (D-043).

## 3. M0 - Foundation

**Goal.** The skeleton every later milestone stands on: storage, jobs, configuration, the API layer, the command-line shell and the supply-chain checks.

**A user can** (a developer): `uv sync`, run `uv run pytest`, start the worker loop from a test or a Python entry point (the `retrellys worker` command is M1), and drive test-only tools through the command line and the MCP layer. Nothing searches yet.

**Delivers.** Spec 00: process model, jobs, errors, migrations, epoch, identifier derivation, platform rules, IP notice. Spec 01: conventions only (DAT-001 to DAT-004). Spec 02: data home, registry, base tables through `derived_artifacts`, migrations, jobs, lease, the worker loop, originals store, `copy_consistent`, query-log file rules. Spec 10: the API layer and conformance harness on test-only tools. Spec 11: CLI skeleton, launcher, `runtime/` lock, parity test. Spec 12: key registry, validation, default and user layers, `config.toml` read and write. Spec 15: hashed lock, licence scan, review register, advisory audit in CI.

**Depends on:** nothing.

| ID | Requirement |
|---|---|
| RDM-100 | **Completion rule (every milestone, D-043).** Every requirement the map places in a milestone has at least one passing test whose name carries its ID, and a check lists any ID of the milestone that no test names. The milestone is not complete until that list is empty. |
| RDM-101 | **No forward dependency.** A milestone's tests run and pass with every capability the map places in a later milestone absent or switched off. A requirement whose test needs a later capability is moved or split, and the move is recorded under "Open points" until the owner spec agrees. |
| RDM-102 | **Harness.** The API conformance tests (API-180 to API-182) and the command-line parity test (PLG-902) pass against test-only tools on Windows, macOS and Linux. |
| RDM-103 | **Crash recovery.** A test kills a worker holding the lease in the middle of a job. Another process takes the lease and finishes the job. At most the unit in progress is lost (STO-166, MST-092). |
| RDM-104 | **Supply chain.** CI fails on a dependency whose licence is outside the allow-list or that has a known advisory, and the install uses only the hashed lock (SEC-300 to SEC-304). |

| Risk | Reduced by |
|---|---|
| File-lock and mapped-file behaviour differs by operating system and is untested (spec 02 open point 6) | The M0 plan starts with the lease and counter-write tests on all three systems before other storage code |
| The TOML writer dependency is not yet confirmed (spec 12 open point 5) | The M0 plan confirms `tomlkit` and its licence before adding it |

## 4. M1 - Tier 1 end to end (first usable release)

**Goal.** A person or agent can add documents and get attributed, verified, conflict-free-of-surprise evidence back, with all the safety, approval and recovery machinery in place from the first day.

**A user can:** install the plugin or CLI, create a corpus, ingest folders and files of the base formats, search with hybrid retrieval at T1 (T0 is built and tested here but cannot be selected until `tier_set` arrives in M2), open and verify citations, subscribe to corpora, export, import, snapshot and restore, approve gated actions at a terminal, read `status` and `doctor`, give feedback, and run a golden-query comparison against the two baselines.

**Delivers.** Spec 01: chunks, file origin, originals, versions, dates, propagation, citations, verification, `open_source`, `verify_citation`. Spec 02: keyword index, embeddings and vector files, table cells, golden and eval tables, `pending_approvals`, `disk_usage`, the `[CAL]` benchmarks. Spec 03: the nine-step pipeline, sync and dry run, folder and file roots, all base formats, code grammars, secret scan, metadata, chunking, hand-off. Spec 04: retriever interface, index text, T0 `scan`, `lexical`, `dense`, `hybrid` with `rrf`, `expand`, embed job. Spec 05: stages at T0 and T1, shape rules, fusion, raw signals logged, packaging, paging, exact-match cache, explain, caller path of answer mode. Spec 07: lifecycle, four subscription layers, project file, profiles, weights and trust, access rules. Spec 09: `EmbeddingProvider`, built-in catalog, hardware detection, timing, download approval, fingerprints. Specs 10, 11, 12: server, the 13 `query` tools and the M1 `admin` tools, elicitation, resources, plugin, hook, four skills, commands, corpus and project layers, `config`. Spec 13: jobs, consent for `free`, `cpu-heavy` and destructive actions, approvals, audit, `status`, `doctor`, export, import, snapshots, originals purge, upgrades. Spec 14: query log, feedback, implicit signals, metrics, golden queries, `golden_run`, `eval_report`, `query_log`. Spec 15: envelope, injection check, secret scan, parser hardening, egress module, permissions, model-file safety, approvals, credentials, export gate.

**Depends on:** M0.

| ID | Requirement |
|---|---|
| RDM-110 | **First use.** On a clean machine of 4 cores, 16 GB and no GPU, for each operating system, a person installs, creates a corpus, ingests a fixture folder holding one file of every base format, and `search` returns attributed evidence inside the envelope as soon as the ingest job has finished, with no further build step (MST-001). |
| RDM-111 | **Change and recovery.** Editing an ingested file and running `sync` leaves the old text out of results, and `verify_citation` on an old citation returns `stale` (DAT-171). Killing an ingest job and restarting resumes with at most one document lost (ING-291). |
| RDM-112 | **Move.** A corpus exported and imported into a fresh data home answers a fixed query set with the same ranked sources (DAT-256). A snapshot restore returns a corpus to its earlier state. |
| RDM-113 | **Harness in the first release (D-036).** A golden run over a 30-query set writes a report with the two baselines (EVL-150), and every query of RDM-110 to RDM-112 appears in the log with `found_by` set. |
| RDM-114 | **Measured, not assumed.** Every `[CAL]` figure of spec 02 has a benchmark result recorded beside it (STO-340), and the first-start build time and the elicitation timeout are measured (spec 10 open point 17, spec 11 open point 5). |

| Risk | Reduced by |
|---|---|
| M1 is the largest milestone, most of all requirements | The plan orders work as pipeline, index, query, tools, plugin, and each step ends with its tests green |
| Distribution (package index, name, marketplace) is undecided (owner question 22) | Settled before the M1 plan is approved; the plan's last task is the release build (SEC-306) |
| First start builds an environment and may exceed the host's server timeout | Measured at M1 (RDM-114); the fallback is the `retrellys setup` prebuild step |
| Contentless FTS5 and the counter write behave differently on the bundled SQLite (spec 02 open points 1 and 6) | Tests named by the M0 and M1 plans run first; STO-093 falls back to an external-content table |
| Windows access-list check has no method for every locale (SEC-221) | Method chosen in the M1 plan; `doctor` reports the check as unverified rather than passing |

## 5. M2 - Precision and conflicts

**Goal.** Results are reranked and conflicting sources are resolved and shown, with no LLM and no spend.

**A user can:** set a corpus to T0, T1 or T2, get reranked results, see conflicts with the preferred claim and why each loser lost, save rulings, set authority classes, ask `as_of` questions, and read the near-duplicate report.

**Delivers.** Specs 04, 05: T2 `rerank`, caller phrasings, joint rerank, confidence with cold-start firing, deeper steps `sub_queries`, `parent_expand`, `date_aware`, `source_diversity`. Spec 06: `tier_status` (basic) and `tier_set` for T0 to T2. Spec 08: everything except the LLM judge (duplicates, scope, free rules, local detection with `nli`, cascade, dates, authority, trust, rulings and tools). Spec 09: `RerankProvider`, `nli`, timing, strict-provenance policy, gates 1 and 2 at download. Specs 07, 13, 14, 15: stored corpus cards, near-duplicate report, `kind = configs`, `nli` and `rerank` role tests, strict-provenance notice. Specs 10, 11: tools and the `conflict-resolution` skill.

**Depends on:** M1.

| ID | Requirement |
|---|---|
| RDM-120 | **Conflict end to end.** A fixture with a superseded document and its replacement returns conflict `K1` with the newer one preferred and the older one kept, labelled with its reason (CFL-181). A saved ruling applies to the next query and lapses when a member's text changes (CFL-143). |
| RDM-121 | **T2 proves itself.** `eval_run` with `kind = configs` compares T1 and T2 on a golden set and returns one comparison label (EVL-096). |
| RDM-122 | **No spend.** A test over every M2 code path records zero provider calls and no ledger entry; `tier_set` to T2 asks approval once (ESC-022). |

| Risk | Reduced by |
|---|---|
| No CPU latency is published for the `nli` model (CFL-034, MOD open point 1) | Timing run measures it (MOD-063); slow machines fall back to rule-only detection (CFL-033) |
| The `nli` default has share-alike training data (owner question 14) | The catalog discloses it (D-034); legal review is already recommended in the IP register |

## 6. M3 - Escalation and model evaluation

**Goal.** The system decides when a corpus should climb a tier, from evidence, and a user can try and adopt new models safely.

**A user can:** read `tier_analyze` reports, pin a tier, let cheap tiers promote and demote on measured benefit, switch the embedding model beside the old index, run a bake-off, scout for models, and read evaluation reports with intervals.

**Delivers.** Spec 06: the engine (state, demand, probe `rerank_headroom`, proof, decision math, T2 trials, demotion, suppression, modes, pin, review job, `tier_analyze`, `tier_pin`, `leave_t0`). Spec 14: shadow comparison, `tier_contribution`, interleaving option, signal validation, kinds `tiers`, `signals`, `check_indexes`, template-drafted golden queries, reduced bake-off. Spec 09: catalog layers, discovery, community catalog, scout, all gates, bake-off, `model_list`, `model_bakeoff`, `model_assign`, adaptive pick, backfill, side-by-side re-embedding. Specs 04, 05: `fusion_calibrate`, `convex`, percentile firing, validation gate (QRY-075), shadow hand-off, semantic cache option. Specs 13, 15: import with `reembed`, catalog signature, custom-code allow-list. Spec 11: tier and model commands, three skills, subagent `model-scout`.

**Depends on:** M2, and M1's query log.

| ID | Requirement |
|---|---|
| RDM-130 | **Trial and demotion.** Replaying 100 logged queries on a fixture corpus produces the same promote, keep or demote decision on every run (ESC-061), and a demotion keeps the built assets (ESC-012). |
| RDM-131 | **Shadow is invisible.** A caller gets a byte-identical package whether or not a shadow comparison ran (EVL-041). |
| RDM-132 | **Embedder swap.** A swap builds the new index beside the old one, checks it on test queries, and activates only on approval; cancelling before activation removes the new file (MOD-152, MOD-156). |
| RDM-133 | **Scouted models are drafts.** A scouted draft cannot be assigned until it passes the gates (MOD-113), and a gate failure blocks assignment with a stated reason (MOD-130). |

| Risk | Reduced by |
|---|---|
| No published end-to-end validation of escalation rules (research 05, 6.3) | Every bar is `[CAL]`; cold start uses fixed settings until about 100 logged queries; decisions are pure functions that can be replayed |
| The signing key for the community catalog has no owner (owner question 1) | The online catalog stays off by default (MOD-105); bundled catalog still works |
| Agents may rarely call `feedback`, leaving shadow outcomes weak (spec 14 open point 4) | M1 reports the observed rate; reports state the evidence weight |
| The 0.02 noise margin makes most swaps inconclusive (owner question 11) | Owner decides before the M3 plan; the plan reports the sample size needed |

## 7. M4 - Contextual tier

**Goal.** LLM work becomes possible: paid and host-delegated, behind consent, budgets and the cloud permission.

**A user can:** configure an API provider, enable T3 for a corpus (lazy by default), run host-delegated work through the enrichment subagent, use `deep` queries and answer mode, set spend caps, and answer the first-need cloud question per corpus.

**Delivers.** Spec 09: `anthropic` and `openai_compatible` providers, credentials, Batch API, structured output, estimates, `work_next`, `work_submit`. Spec 13: spend ledger, caps, reservation, per-query ceiling, standing budgets, paid and delegated consent. Spec 15: cloud permission flow and `check_cloud`, `privacy.cloud_policy`. Spec 04: T3 prefixes, `lazy_promotion`, LLM phrasings, `iterative`, query-time LLM cache. Specs 05, 08: paid steps, LLM classifier, synthesis, LLM judge. Spec 06: `context_dependence` probe, pilots, money estimates, break-even, costly demotion. Specs 07, 14: card summary, LLM-drafted golden queries, the judge, role tests for `prefix`, `synthesize`, `judge`. Spec 11: `budget`, `privacy set`, `work` commands, subagents `enrichment-worker` and `eval-judge`.

**Depends on:** M3 (engine, bake-off, catalog) and M1 (approvals, audit).

| ID | Requirement |
|---|---|
| RDM-140 | **No unconsented spend.** A test over every call path shows that no call reaches a provider without a recorded consent or a covering standing budget, and none carries corpus text to a cloud provider unless that corpus's permission is `allow` (SEC-170, OPS-030). |
| RDM-141 | **Ledger agrees.** For each finished paid job the ledger sum equals the run report's cost within the stated tolerance, and `doctor` flags a difference (OPS-064). |
| RDM-142 | **Delegated work.** The enrichment subagent processes a fixture batch through `work_next` and `work_submit`; an invalid result is rejected and issued again (MOD-025). |
| RDM-143 | **Answers cite.** In answer mode a sentence that cites no supplied label is dropped (QRY-167, QRY-168). |

| Risk | Reduced by |
|---|---|
| Corpus text reaches a cloud provider without permission | RDM-140; the check precedes cost consent (SEC-179); `local_only` refuses at the provider layer |
| Runaway spend | Reservation before approval, hard limits, per-query ceiling, overrun factor (OPS-033, OPS-057, OPS-061) |
| Host-delegated throughput and subagent behaviour are unmeasured (spec 09 open point 2) | Lease and batch defaults are `[CAL]`; volume warning (MOD-029); measured in the M4 plan |
| Malformed model output | One retry, then the dead-letter list (MST-042) |

## 8. M5 - Associative tier

**Goal.** Add the LLM-free entity graph and the budgeted community pass, and let users link corpora deliberately.

**A user can:** turn on T4 (lazy build in the background), get graph-assisted results for multi-entity questions, see graph diagnostics, and declare linked groups with a preview and helper reports.

**Delivers.** Spec 04: T4 graph build, walk, communities, community pass, diagnostics, `ner` switch rebuild. Spec 02: `graph_nodes`, `graph_edges`, graph generation (STO-154). Spec 05: `graph_walk`, `community_pass`, `search_with_links`, graph lists in `related`. Spec 06: `entity_structure` probe, T4 trials, rung skipping to `T4 (custom)`. Specs 07, 10, 11: linked groups, advisor, `link_groups`, `link` command, `linking` skill. Spec 09: `ner` role.

**Depends on:** M4 (the pass uses `query_assist`) and M3 (trials and proof need the engine).

| ID | Requirement |
|---|---|
| RDM-150 | **Merge, never replace.** On a fixture with planted multi-entity questions, walk results are added to and reranked with T1 and T2 results, and no T1 or T2 candidate is dropped by the graph (MST-012). |
| RDM-151 | **Unlinked means unlinked.** Two corpora sharing entity names return no cross-seeds until a group is applied, and applying one needs a preview and approval (COR-200, COR-230, COR-235). |
| RDM-152 | **Rungs.** A corpus can move to `T4 (custom)` without T3 and back, with each change audited (ESC-072, ESC-004). |

| Risk | Reduced by |
|---|---|
| Tagger speed and memory at 1M chunks are unmeasured (spec 04 open point 9) | Lazy build, `cpu-heavy` estimate from the timing run, graph projection kept per process and dropped on generation change |
| The community pass is rated medium for IP (D-042) | Individually switchable (`query.community_pass`); register notice shipped (MST-140) |

## 9. M6 - Knowledge-graph tier

**Goal.** Add LLM-extracted entities and relations, community reports and global search.

**A user can:** enable T5 for a corpus after consent, ask corpus-wide questions answered by cited map-reduce, and get follow-up sub-questions for compound queries.

**Delivers.** Spec 04: T5 extraction, merging, relation-aware walk, reports, `global_search`, follow-ups. Spec 05: `global_search`, `follow_ups`. Spec 06: `graph_structure` probe, T5 pilots. Specs 02, 09: graph additions; `extract` and `summarize` roles.

**Depends on:** M5 (graph), M4 (providers, ledger, consent).

| ID | Requirement |
|---|---|
| RDM-160 | **Reports are cached and wiped, never edited.** A report written on first use is reused until its community's membership changes, then its key changes and the old one is collected (TIR-233, TIR-234). |
| RDM-161 | **Cite or discard.** A global-search finding without a valid citation in its input is dropped (TIR-230). |
| RDM-162 | **No recursion.** A follow-up's results never create further follow-ups (TIR-246). |

| Risk | Reduced by |
|---|---|
| The T5 combination is rated elevated for IP (D-042; pending application) | Switches `summaries.community_reports` and `query.global_search` stay individually off-able; notice and legal-review advice in the register (MST-140) |
| Extraction cost per chunk | Lazy extraction only for regions queries keep hitting; pilot before a full build; break-even shown |

## 10. M7 - Rich ingestion and scale

**Goal.** Read what the base parsers cannot, fetch from URLs and git, keep corpora current without asking, and support very large corpora.

**A user can:** ingest scanned PDFs, tables from layout analysis, figures and formulas, URL and git sources, more code languages, enable folder watching and scheduled refresh, and add an approximate index for very large corpora.

**Delivers.** Spec 03: layout analysis, OCR, figures, formulas, `[codepack]` and `[sentences]` extras, URL and git connectors, folder watching, scheduled refresh. Specs 00, 01, 02: figure chunks (MST-065), URL and version-control origin (DAT-034, DAT-035), `figures` and crops, the approximate index. Spec 09: `vision` role. Spec 15: URL-source purpose in the egress gate, rule sets recalibrated.

**Depends on:** M1 (ingestion), M4 (vision calls through providers and budgets).

| ID | Requirement |
|---|---|
| RDM-170 | **Scanned page.** A scanned PDF yields extracted text with page citations that verify (DAT-210). |
| RDM-171 | **URL and git.** A declared URL is fetched only through the egress module, a second sync sends a conditional request, and a denied host fails with the network error (ING-076, SEC-147). |
| RDM-172 | **Scale.** On a corpus of about 1M chunks, exact search latency is recorded against STO-122, and an approximate index passes its recall check before use (STO-132). |

| Risk | Reduced by |
|---|---|
| Licence traps (AGPL layout and PDF libraries; ING-122) | Licence scan in CI (SEC-301); extras are optional installs |
| Layout analysis is large and slow on CPU (research 04) | Per-corpus toggle, page cap (ING-124), estimates before the job |
| Server-side request forgery through URL sources | Private and loopback addresses refused (SEC-144); no credentials sent (ING-075) |

## 11. Requirement map

One row per range. `Milestone` is `M0` to `M7` or `not planned`. `parts` means the owner spec delivers the requirement in parts and the row follows the first part.

| Prefix | From | To | Milestone | What |
|---|---|---|---|---|
| MST | 001 | 002 | M1 | searchable at once; tier presets |
| MST | 003 | 003 | M3 | automatic escalation |
| MST | 004 | 005 | M1 | subscriptions; attribution |
| MST | 006 | 006 | M2 | conflict resolution |
| MST | 007 | 014 | M1 | ingestion, lazy default, admin, chunk universe, abstain |
| MST | 015 | 016 | M3 | no single costly trigger; tier must prove |
| MST | 017 | 017 | M2 | resolve outside the model |
| MST | 018 | 019 | M1 | provenance; SQLite truth |
| MST | 020 | 020 | M0 | no daemon |
| MST | 021 | 021 | M1 | local first |
| MST | 022 | 022 | M0 | permissive dependencies |
| MST | 023 | 025 | M1 | models are data; measurable; CPU baseline |
| MST | 026 | 029 | M0 | thresholds labelled |
| MST | 030 | 030 | M1 | one server per host |
| MST | 031 | 033 | M0 | readers, worker lease, durable jobs |
| MST | 034 | 039 | M1 | worker command; no blocking call |
| MST | 040 | 041 | M0 | protocols; wrapper rules |
| MST | 042 | 042 | M4 | LLM output tolerance |
| MST | 043 | 051 | M0 | platforms; Python |
| MST | 052 | 059 | M1 | hardware profiles |
| MST | 060 | 062 | M0 | hashes; derived identifiers |
| MST | 063 | 064 | M1 | chunk placement; two texts |
| MST | 065 | 065 | M7 | figure chunk |
| MST | 066 | 070 | M1 | table summary; tier per corpus |
| MST | 071 | 072 | M2 | cumulative presets; custom tier |
| MST | 073 | 073 | M3 | recommender speaks in tiers |
| MST | 074 | 089 | M1 | tier limits; roles; evidence package |
| MST | 090 | 093 | M0 | job fields, states, checkpoints |
| MST | 094 | 099 | M1 | transient job |
| MST | 100 | 101 | M0 | error contract |
| MST | 102 | 119 | M1 | degrade; telemetry |
| MST | 120 | 120 | M0 | migrations |
| MST | 121 | 122 | M1 | fingerprints; versioning |
| MST | 123 | 123 | M0 | index epoch |
| MST | 124 | 139 | M1 | secret mask; processing fingerprint; tool rules |
| MST | 140 | 141 | M0 | IP notice; descriptive names |
| MST | 142 | 142 | M4 | LLM text stored as artifacts |
| MST | 143 | 199 | M0 | no embedding training |
| MST | 200 | 200 | M2 | `as_of` |
| MST | 201 | 999 | M1 | notices; scope qualifier; content notice |
| DAT | 001 | 009 | M0 | data conventions |
| DAT | 010 | 033 | M1 | chunks; file origin |
| DAT | 034 | 035 | M7 | URL and git origin |
| DAT | 036 | 077 | M1 | originals; versions; dates |
| DAT | 078 | 079 | M2 | `as_of` version choice |
| DAT | 080 | 999 | M1 | coordinates, propagation, citation, verification, tools |
| STO | 001 | 031 | M0 | data home; registry |
| STO | 032 | 032 | M1 | pending approvals table |
| STO | 033 | 072 | M0 | connections; base tables |
| STO | 073 | 074 | M1 | embeddings table |
| STO | 075 | 075 | M0 | text compression |
| STO | 076 | 076 | M2 | conflict tables |
| STO | 077 | 089 | M0 | table rules |
| STO | 090 | 123 | M1 | keyword index; embeddings; vector files |
| STO | 124 | 124 | M3 | activate or retire a space |
| STO | 125 | 129 | M1 | search fallback |
| STO | 130 | 139 | M7 | approximate index |
| STO | 140 | 144 | M0 | originals store |
| STO | 145 | 145 | M7 | figure crops |
| STO | 146 | 152 | M0 | epoch |
| STO | 153 | 153 | M1 | processes notice epoch (parts) |
| STO | 154 | 154 | M5 | graph generation |
| STO | 155 | 159 | M1 | relocation |
| STO | 160 | 168 | M0 | jobs |
| STO | 169 | 169 | M4 | work items |
| STO | 170 | 281 | M0 | lease; multi-process; migrations; query-log db; checks |
| STO | 282 | 284 | M1 | orphan collection; index rebuilds |
| STO | 285 | 300 | M0 | repair; copy primitive |
| STO | 301 | 319 | M1 | disk usage; counts |
| STO | 320 | 320 | M0 | Protocols (parts) |
| STO | 321 | 999 | M1 | benchmarks |
| ING | 001 | 003 | M1 | pipeline |
| ING | 004 | 004 | M7 | cache of model-made outputs |
| ING | 005 | 069 | M1 | roots; ignore; sync; acquisition |
| ING | 070 | 089 | M7 | URL and git sources |
| ING | 090 | 122 | M1 | secret scan; parsers |
| ING | 123 | 129 | M7 | layout extra |
| ING | 130 | 132 | M1 | toggles |
| ING | 133 | 133 | M7 | figure description job |
| ING | 134 | 149 | M1 | toggles; tables |
| ING | 150 | 152 | M7 | figures; OCR |
| ING | 153 | 153 | M1 | no OCR in base |
| ING | 154 | 159 | M7 | formulas |
| ING | 160 | 311 | M1 | metadata; chunking; code; hand-off; jobs |
| ING | 312 | 329 | M7 | watching; scheduled refresh |
| ING | 330 | 999 | M1 | limits; tools |
| TIR | 001 | 005 | M1 | retriever interface |
| TIR | 006 | 007 | M4 | cloud check; consent route |
| TIR | 008 | 008 | M1 | vocabularies |
| TIR | 009 | 009 | M4 | budget conversion |
| TIR | 010 | 010 | M1 | no `embed` |
| TIR | 011 | 011 | M2 | no `rerank` |
| TIR | 012 | 012 | M4 | no `prefix` |
| TIR | 013 | 014 | M5 | no `ner` or `summarize` |
| TIR | 015 | 015 | M6 | no `extract` |
| TIR | 016 | 020 | M4 | no `query_assist`; LLM artifact validity |
| TIR | 021 | 070 | M1 | indexing; T0; keyword; dense; embed job; `rrf` |
| TIR | 071 | 073 | M3 | `convex`; calibration |
| TIR | 074 | 089 | M1 | hybrid; parent expansion |
| TIR | 090 | 100 | M2 | rerank; multi-phrasing (parts) |
| TIR | 101 | 101 | M4 | LLM phrasings |
| TIR | 102 | 104 | M2 | rerank limits |
| TIR | 105 | 109 | M1 | `RetrievalStats` (parts) |
| TIR | 110 | 139 | M4 | prefixes; lazy; iterative |
| TIR | 140 | 199 | M5 | graph |
| TIR | 200 | 230 | M6 | extraction; reports |
| TIR | 231 | 231 | M5 | community key |
| TIR | 232 | 259 | M6 | reports; global; follow-ups |
| TIR | 260 | 269 | M4 | work items |
| TIR | 270 | 270 | M1 | build progress |
| TIR | 271 | 271 | M4 | subset build |
| TIR | 272 | 273 | M3 | source hits; contribution |
| TIR | 274 | 274 | M4 | drop asset |
| TIR | 275 | 275 | M1 | memory held (parts) |
| TIR | 276 | 279 | M4 | caches |
| TIR | 280 | 280 | M0 | descriptive names |
| TIR | 281 | 281 | M4 | LLM text stored apart |
| TIR | 282 | 282 | M0 | no training |
| TIR | 283 | 999 | M5 | switchable community features |
| QRY | 001 | 021 | M1 | stages; normalization; shape rules |
| QRY | 022 | 022 | M4 | LLM classifier |
| QRY | 023 | 040 | M1 | shape result; spend allowance at zero (parts) |
| QRY | 041 | 049 | M4 | paid steps |
| QRY | 050 | 053 | M1 | embed once; fusion; weight clamp |
| QRY | 054 | 054 | M2 | `as_of` selection |
| QRY | 055 | 055 | M2 | pool and floor (exist only with a rerank) |
| QRY | 056 | 058 | M2 | joint rerank |
| QRY | 059 | 072 | M1 | relevance bar; raw signals |
| QRY | 073 | 074 | M2 | firing rule |
| QRY | 075 | 075 | M3 | validation gate |
| QRY | 076 | 077 | M2 | signal corroborates shape |
| QRY | 078 | 078 | M1 | confidence level (parts) |
| QRY | 079 | 079 | M2 | confidence reasons |
| QRY | 080 | 089 | M1 | signals off at T1 |
| QRY | 090 | 092 | M2 | deeper steps |
| QRY | 093 | 096 | M1 | `found_by`; `ranked_by_tier`; `deeper` |
| QRY | 097 | 109 | M2 | named steps |
| QRY | 110 | 119 | M5 | linked groups |
| QRY | 120 | 122 | M1 | packaging; paging |
| QRY | 123 | 123 | M2 | near-duplicate collapse |
| QRY | 124 | 127 | M1 | forms; envelope; content notice |
| QRY | 128 | 128 | M2 | `strict` and `withheld` |
| QRY | 129 | 161 | M1 | session; caller answer path |
| QRY | 162 | 179 | M4 | synthesis |
| QRY | 180 | 185 | M1 | exact-match cache |
| QRY | 186 | 189 | M3 | semantic cache |
| QRY | 190 | 210 | M1 | explain; latency; degraded; log hand-off |
| QRY | 211 | 211 | M3 | shadow hand-off |
| QRY | 212 | 999 | M1 | `run_query`; `retrieve` |
| ESC | 001 | 002 | M3 | record; `tier_state` |
| ESC | 003 | 004 | M2 | tier write route; audit of changes |
| ESC | 005 | 019 | M3 | transitions |
| ESC | 020 | 020 | M4 | T3 and T5 consent |
| ESC | 021 | 021 | M3 | leave T0 |
| ESC | 022 | 022 | M2 | `tier_set` cost rule |
| ESC | 023 | 044 | M3 | demand; probes |
| ESC | 045 | 045 | M5 | graph diagnostics shown |
| ESC | 046 | 071 | M3 | proof; decision math; rungs |
| ESC | 072 | 072 | M5 | skipping T3 |
| ESC | 073 | 080 | M3 | rungs; fusion; T2 trial start |
| ESC | 081 | 081 | M5 | T4 trial with notice |
| ESC | 082 | 089 | M3 | trial evaluation and outcome |
| ESC | 090 | 099 | M4 | pilots |
| ESC | 100 | 100 | M3 | estimates (parts: time in M3, money in M4) |
| ESC | 101 | 109 | M4 | recurring cost; break-even |
| ESC | 110 | 112 | M3 | recommendations |
| ESC | 113 | 113 | M4 | budgets never cover tier change |
| ESC | 114 | 116 | M3 | recommendation lifecycle |
| ESC | 117 | 119 | M4 | approved full build |
| ESC | 120 | 120 | M3 | suppression |
| ESC | 121 | 121 | M4 | iterative retrieval measured |
| ESC | 122 | 123 | M3 | retest; cheap demotion |
| ESC | 124 | 129 | M4 | costly demotion; drop assets |
| ESC | 130 | 179 | M3 | modes; pin; re-validation; cold start; report; review |
| ESC | 180 | 182 | M2 | `tier_set` (parts) |
| ESC | 183 | 183 | M3 | notice codes |
| ESC | 184 | 184 | M2 | tiers the installed version does not offer |
| ESC | 185 | 999 | M3 | later additions |
| COR | 001 | 049 | M1 | lifecycle; registry; settings; cards live part |
| COR | 050 | 050 | M5 | linked group membership |
| COR | 051 | 062 | M1 | registry writes; settings |
| COR | 063 | 063 | M2 | consent keys (parts: refusal in M2, completion through elicitation in M4) |
| COR | 064 | 065 | M1 | permission not imported; audit |
| COR | 066 | 066 | M2 | authority rules |
| COR | 067 | 079 | M1 | other settings |
| COR | 080 | 083 | M2 | stored cards |
| COR | 084 | 084 | M1 | live card part |
| COR | 085 | 086 | M2 | card text; empty card |
| COR | 087 | 087 | M4 | card summary |
| COR | 088 | 199 | M1 | project file; context; resolver; profiles; weight and trust |
| COR | 200 | 249 | M5 | linked groups; advisor |
| COR | 250 | 999 | M1 | access; tools; failure |
| CFL | 001 | 005 | M2 | pipeline |
| CFL | 006 | 006 | M1 | empty conflicts until M2 |
| CFL | 007 | 039 | M2 | duplicates; scope; free rules; local detection |
| CFL | 040 | 059 | M4 | LLM judge |
| CFL | 060 | 060 | M2 | type assignment |
| CFL | 061 | 061 | M4 | judge type confidence |
| CFL | 062 | 999 | M2 | cascade; dates; authority; rulings; reporting |
| MOD | 001 | 001 | M1 | role assignment |
| MOD | 002 | 002 | M4 | default LLM provider |
| MOD | 003 | 003 | M1 | role degrades |
| MOD | 004 | 013 | M4 | LLM cost notes; provider layer |
| MOD | 014 | 014 | M1 | embedding prefixes |
| MOD | 015 | 015 | M2 | local rerank |
| MOD | 016 | 049 | M4 | work items; credentials |
| MOD | 050 | 062 | M1 | detection; timing |
| MOD | 063 | 063 | M2 | `nli` timing |
| MOD | 064 | 071 | M1 | estimates; embedder pick floor |
| MOD | 072 | 072 | M3 | pick records |
| MOD | 073 | 073 | M2 | strict candidates |
| MOD | 074 | 089 | M1 | static floor; tokenizer |
| MOD | 090 | 090 | M3 | catalog precedence |
| MOD | 091 | 092 | M1 | catalog fields |
| MOD | 093 | 093 | M3 | gates need verified fields |
| MOD | 094 | 099 | M1 | catalog loader |
| MOD | 100 | 129 | M3 | discovery; community catalog; scout |
| MOD | 130 | 132 | M2 | gates 1 and 2 at download |
| MOD | 133 | 169 | M3 | gate 3; bake-off; switching |
| MOD | 170 | 179 | M2 | provenance policy |
| MOD | 180 | 189 | M1 | downloads; safe formats |
| MOD | 190 | 192 | M4 | concurrency; retries |
| MOD | 193 | 193 | M1 | embedding batches |
| MOD | 194 | 239 | M4 | Batch API; parsing; estimates |
| MOD | 240 | 249 | M1 | fingerprints |
| MOD | 250 | 251 | M0 | pinned Python; no in-process llama |
| MOD | 252 | 252 | M1 | packaging |
| MOD | 253 | 999 | M0 | permissive licences |
| API | 001 | 009 | M1 | server; initialize |
| API | 010 | 049 | M0 | tool rules; results; errors |
| API | 050 | 069 | M1 | output size; envelope marks |
| API | 070 | 070 | M0 | cursor codec |
| API | 071 | 098 | M1 | paging; jobs; flags; elicitation |
| API | 099 | 099 | M4 | cloud-permission prompt |
| API | 100 | 101 | M1 | pending approvals |
| API | 102 | 102 | M4 | consent keys without elicitation |
| API | 103 | 110 | M1 | query toolset |
| API | 111 | 112 | M0 | toolset filter |
| API | 113 | 179 | M1 | access; resources; instructions; versioning |
| API | 180 | 182 | M0 | schema, result, error tests |
| API | 183 | 999 | M1 | remaining conformance; tool blocks |
| PLG | 001 | 031 | M1 | principles; manifest; entry |
| PLG | 032 | 033 | M0 | launcher; runtime lock |
| PLG | 034 | 084 | M1 | setup prompts; skills; sentences |
| PLG | 085 | 085 | M2 | strict-provenance sentence |
| PLG | 086 | 099 | M1 | sentences |
| PLG | 100 | 109 | M4 | enrichment worker |
| PLG | 110 | 119 | M3 | model scout |
| PLG | 120 | 139 | M4 | evaluation judge |
| PLG | 140 | 193 | M1 | hook; packaging; other hosts |
| PLG | 194 | 194 | M4 | delegated work off Claude Code |
| PLG | 195 | 199 | M1 | other hosts |
| PLG | 200 | 204 | M0 | command rules |
| PLG | 205 | 212 | M1 | audit parity; `ingest`; `search` |
| PLG | 213 | 213 | M3 | `models assign` |
| PLG | 214 | 214 | M5 | `link apply` |
| PLG | 215 | 267 | M1 | `approve`; `worker`; `doctor`; `profile` (parts) |
| PLG | 268 | 268 | M4 | `privacy set` |
| PLG | 269 | 271 | M1 | `secrets test`; `config set`; `setup` |
| PLG | 272 | 272 | M3 | `models update` |
| PLG | 273 | 299 | M1 | command details |
| PLG | 300 | 300 | M0 | exit codes |
| PLG | 301 | 309 | M1 | `doctor` exit |
| PLG | 310 | 311 | M0 | output; errors |
| PLG | 312 | 312 | M1 | envelope on output |
| PLG | 313 | 319 | M0 | terminal approval |
| PLG | 320 | 324 | M1 | following jobs; access override |
| PLG | 325 | 325 | M0 | help text |
| PLG | 326 | 901 | M1 | conformance |
| PLG | 902 | 902 | M0 | parity test |
| PLG | 903 | 903 | M4 | subagent test |
| PLG | 904 | 904 | M1 | hook test |
| PLG | 905 | 906 | M0 | approval; output tests |
| PLG | 907 | 999 | M1 | job; worker; removal tests |
| CFG | 001 | 002 | M0 | layers |
| CFG | 003 | 006 | M1 | corpus, project, per-call layers |
| CFG | 007 | 014 | M0 | merging; derived default |
| CFG | 015 | 029 | M1 | settings fingerprint; per-call |
| CFG | 030 | 034 | M0 | `config.toml` |
| CFG | 035 | 039 | M1 | corpus and project files |
| CFG | 040 | 061 | M0 | key syntax; writing; variables; inventory |
| CFG | 062 | 099 | M1 | toolset arguments |
| CFG | 100 | 104 | M0 | validation |
| CFG | 105 | 105 | M1 | pre-approved tool names |
| CFG | 106 | 113 | M0 | loading |
| CFG | 114 | 119 | M1 | project file; loose permissions |
| CFG | 120 | 122 | M0 | write validation |
| CFG | 123 | 349 | M1 | secret scan of values; explain; writers; `config` tool |
| CFG | 350 | 351 | M0 | failure behaviour |
| CFG | 352 | 352 | M1 | bad corpus setting |
| CFG | 353 | 899 | M0 | resolver limits; notices |
| CFG | 900 | 999 | M1 | conformance |
| OPS | 001 | 032 | M1 | tables; jobs; consent |
| OPS | 033 | 033 | M4 | overrun factor |
| OPS | 034 | 035 | M1 | destructive confirmation; deferral |
| OPS | 036 | 038 | M4 | standing budgets |
| OPS | 039 | 039 | M1 | budgets and pre-approval set by a person (parts) |
| OPS | 040 | 079 | M4 | ledger; caps; per-query ceiling |
| OPS | 080 | 179 | M1 | approvals; audit; export; import; snapshots |
| OPS | 180 | 189 | M2 | near-duplicate report |
| OPS | 190 | 223 | M1 | originals; disk; `status` |
| OPS | 224 | 224 | M3 | recommendations in `status` |
| OPS | 225 | 279 | M1 | `doctor`; upgrades; removal (parts) |
| OPS | 280 | 280 | not planned | corpus-wide conflict audit |
| OPS | 281 | 999 | M1 | no paid operation before M4 |
| EVL | 001 | 039 | M1 | log; privacy; feedback; implicit signals |
| EVL | 040 | 059 | M3 | shadow; interleaving |
| EVL | 060 | 063 | M1 | golden queries |
| EVL | 064 | 064 | M3 | seed selection |
| EVL | 065 | 069 | M4 | LLM drafting |
| EVL | 070 | 071 | M3 | template drafting |
| EVL | 072 | 097 | M1 | validity; matching; metrics; intervals |
| EVL | 098 | 098 | M4 | judge-dependent result |
| EVL | 099 | 109 | M1 | noise margin |
| EVL | 110 | 119 | M3 | signal validation |
| EVL | 120 | 126 | M2 | test data; `nli` and `rerank` role tests |
| EVL | 127 | 127 | M3 | index check |
| EVL | 128 | 129 | M4 | pilot comparison |
| EVL | 130 | 139 | M3 | reduced bake-off |
| EVL | 140 | 149 | M4 | judge |
| EVL | 150 | 159 | M1 | run reports |
| EVL | 160 | 169 | M3 | sample-size guidance |
| EVL | 170 | 170 | M1 | cost classes |
| EVL | 171 | 171 | M4 | overrun stop |
| EVL | 172 | 172 | M1 | nothing leaves the machine |
| EVL | 173 | 999 | M4 | cloud use in evaluation |
| SEC | 001 | 111 | M1 | principles; envelope; injection; secrets; parsers; flagged originals |
| SEC | 112 | 112 | M1 | custom-code refusal (parts: the allow-list path is M3) |
| SEC | 113 | 123 | M1 | model files; hashes |
| SEC | 124 | 125 | M3 | catalog signature |
| SEC | 126 | 169 | M1 | egress; offline |
| SEC | 170 | 176 | M4 | cloud permission flow |
| SEC | 177 | 177 | M1 | permission not exported |
| SEC | 178 | 180 | M4 | cloud policy |
| SEC | 181 | 181 | M1 | skill sentence |
| SEC | 182 | 182 | M4 | never-cloud advice |
| SEC | 183 | 299 | M1 | approvals; credentials; data at rest; export gate |
| SEC | 300 | 305 | M0 | supply chain |
| SEC | 306 | 329 | M1 | release build; poisoning guidance |
| SEC | 330 | 999 | M2 | strict provenance |
| RDM | 001 | 109 | M0 | rules; completion rule; M0 exit |
| RDM | 110 | 119 | M1 | M1 exit |
| RDM | 120 | 129 | M2 | M2 exit |
| RDM | 130 | 139 | M3 | M3 exit |
| RDM | 140 | 149 | M4 | M4 exit |
| RDM | 150 | 159 | M5 | M5 exit |
| RDM | 160 | 169 | M6 | M6 exit |
| RDM | 170 | 179 | M7 | M7 exit |
| RDM | 180 | 999 | M0 | rules for changing; order of work |

### 11.1 The check

| ID | Requirement |
|---|---|
| RDM-006 | The script below, run from the repository root, reports every defined ID that falls in no range or in more than one, every range with `From` above `To`, every overlap and every gap in the 001 to 999 cover, and then prints the number of requirements per milestone. Run on an unchanged map it reports nothing but the counts. |

```powershell
$defs = @{}
foreach ($f in Get-ChildItem docs/specs/[0-9]*.md) {
  Select-String -Path $f.FullName -Pattern '^\|\s*([A-Z]{3})-(\d{3})\s*\|' | ForEach-Object {
    $g = $_.Matches[0].Groups
    $defs["$($g[1].Value)-$($g[2].Value)"] = @($g[1].Value, [int]$g[2].Value) } }
$ranges = @()
Select-String -Path docs/specs/16-roadmap.md -Pattern '^\|\s*([A-Z]{3})\s*\|\s*(\d{3})\s*\|\s*(\d{3})\s*\|\s*(M[0-7]|not planned)\s*\|' | ForEach-Object {
  $g = $_.Matches[0].Groups
  $ranges += [pscustomobject]@{ Prefix = $g[1].Value; From = [int]$g[2].Value; To = [int]$g[3].Value; Milestone = $g[4].Value } }
$problems = @()
foreach ($id in ($defs.Keys | Sort-Object)) {
  $p = $defs[$id][0]; $n = $defs[$id][1]
  $hits = @($ranges | Where-Object { $_.Prefix -eq $p -and $n -ge $_.From -and $n -le $_.To })
  if ($hits.Count -ne 1) { $problems += "$id is in $($hits.Count) ranges" } }
foreach ($grp in ($ranges | Group-Object Prefix)) {
  $s = @($grp.Group | Sort-Object From)
  if ($s[0].From -ne 1) { $problems += "$($grp.Name) does not start at 001" }
  if ($s[-1].To -ne 999) { $problems += "$($grp.Name) does not end at 999" }
  for ($i = 0; $i -lt $s.Count; $i++) {
    if ($s[$i].From -gt $s[$i].To) { $problems += "$($grp.Name) $($s[$i].From)-$($s[$i].To) is reversed" }
    if ($i -gt 0 -and $s[$i].From -le $s[$i-1].To) { $problems += "$($grp.Name) overlaps at $($s[$i].From)" }
    if ($i -gt 0 -and $s[$i].From -gt $s[$i-1].To + 1) { $problems += "$($grp.Name) has a gap before $($s[$i].From)" } } }
"Defined: $($defs.Count); ranges: $($ranges.Count); problems: $($problems.Count)"
$problems
$placed = foreach ($id in $defs.Keys) {
  $p = $defs[$id][0]; $n = $defs[$id][1]
  $r = @($ranges | Where-Object { $_.Prefix -eq $p -and $n -ge $_.From -and $n -le $_.To })
  if ($r.Count -eq 1) { $r[0].Milestone } }
$placed | Group-Object | Sort-Object Name | ForEach-Object { "$($_.Name): $($_.Count)" }
```

## 12. Not planned

| Requirement | Reason |
|---|---|
| OPS-280, the corpus-wide conflict audit job | `conflict_list` shows only conflicts that queries have met (spec 08 open point 2). The audit is a later addition: it is in no milestone and in no first release, and when added it goes through the consent procedure with an estimate. It is kept in the map as `not planned` so that it is not dropped. |

Ideas with no requirement yet are not in the map: team-shared rulings (spec 08 open
point 3), paraphrased near-duplicates (spec 08 open point 4), a poisoning flag (spec 15
open point 10). Each needs a decision and a requirement before it can be placed.

## 13. Rules for changing the roadmap

| ID | Requirement |
|---|---|
| RDM-200 | A requirement added to a spec gets its place in the map in the same piece of work. If its number lies in an existing range the map already places it, and the author checks that the range's milestone is the right one; otherwise the range is split. The script of section 11.1 passes before the work is committed. |
| RDM-201 | Moving a requirement between milestones needs the project owner's agreement only when it changes what a milestone delivers to users, that is, a sentence under "A user can" or an exit criterion. Any other move is made by editing the map and the owner spec's milestone section together, and is recorded in the commit message. |
| RDM-202 | Splitting a milestone, merging two, or adding one needs a new decision-log entry that supersedes D-041. |
| RDM-203 | A plan in `docs/plans/` cites the rows of the map for its milestone and implements no requirement placed in another milestone. A requirement the plan finds it cannot test without a later capability is reported under RDM-101. |
| RDM-210 | **Order of work.** For every milestone the order is the one in `docs/README.md` (D-043): specs approved; plan written and approved; kickoff prompt written; then implementation, test first, each test naming the requirement ID it verifies. The plan starts from the map rows, the "A user can" sentence and the exit criteria of its section. |

## 14. Checks made

| Check | Result |
|---|---|
| Spec 06: `tier_set` and basic `tier_status` in M2 | Workable. Only `tier_set` may write `tiers.tier` (COR-060), T2 arrives in M2, the settings transaction (COR-061) and the audit writer exist from M1, and T0 to T2 are `free`. M2 ESC requirements: ESC-003, ESC-004, ESC-022, ESC-180 to ESC-182. The record, `tier_state`, notices and everything else wait for M3. For T3 to T5 the M2 `tier_set` refuses with `ESC_TIER_INVALID` (ESC-184). |
| Spec 14: minimal harness in M1 (D-036) | Confirmed. M1 holds the log, `found_by`, feedback, implicit signals, metrics, user-written and mined golden queries, `golden_run` with two baselines, `eval_report`, `query_log` (RDM-113). |
| Spec 13: no paid operation before M4 | Confirmed, and no other spec places one earlier: providers, paid steps, prefixes, the judge, LLM-drafted queries, the card summary and the cloud flow are all M4; vision is M7. `eval_run`, `golden_add` and `model_bakeoff` exist from M1 and M3 with a gated paid branch that cannot run until M4, where OPS-030 refuses a paid job. The `model-scout` subagent (M3) is the agent's own research, not server-issued delegated work. |
| Spec 10 section 19: M1 for spec 01's tools and for `config` | Confirmed. Spec 01 names no milestone; `open_source` and `verify_citation` serve every search result (DAT-210), so they are M1. Spec 12 section 13 puts the `config` tool and `config explain` in M1. |
| Spec 15 section 22 | Confirmed: envelope, secret scan, egress and offline switch, permissions in M1; model-file safety with the first download in M1 (spec 09 M1 has the first download); the cloud flow in M4. Two readings are listed under Open points. |
| Specs 07 and 11 | Confirmed: `link_groups` and the `linking` skill in M5 (specs 07, 10, 11 agree); `budget` and `privacy set` in M4 (spec 11; spec 13 ledger and spec 15 flow are M4). |
| Tool catalog against spec 10's index and owner specs | All 44 tools agree. `model_assign` is M3 although the `embed` assignment is M1: M1 assigns by `config` (MOD-001), which is not a conflict. |

## 15. Need, from, met by

| Need | From | Met by |
|---|---|---|
| Every requirement in exactly one milestone | Brief; D-041 | Section 11, RDM-001, RDM-002, RDM-006 |
| `tier_set` and basic `tier_status` in M2 | Spec 06 open point 9 | Section 14; map rows `ESC` 003 to 004, 022, 180 to 182 |
| Minimal harness in M1; nothing paid before M4 | Spec 14, D-036; OPS-281 | Section 14; RDM-113, RDM-140 |
| Corpus-wide conflict audit as `not planned` | OPS-280 | Section 12; map row `OPS` 280 |
| M1 for spec 01 tools and `config`; every catalog tool's milestone | Spec 10 open point 15, section 10 | Section 14 |
| Spec 15's milestone rows; M5 linking; M4 `budget` and `privacy set` | Spec 15 section 22; specs 07, 11 | Section 14; Open points 1, 2; rows `PLG` 214, 268 |

## Open points

1. **Export gate milestone.** Settled: spec 15 section 22 now puts the export gate (SEC-290 to SEC-294) in M1 with `export_corpus`, as specs 13 and 10 do.
2. **Custom-code refusal.** Settled: spec 15 section 22 puts the refusal of a model that needs custom code in M1 (SEC-111 and the refusal of SEC-112) and the allow-list path in M3. SEC-112 is placed in M1 and marked `parts`.
3. **`tier_set` above the milestone's top tier.** Settled: ESC-184 refuses a tier or switch the installed version does not offer with `ESC_TIER_INVALID`.
4. **T0 cannot be selected in M1.** Spec 04 delivers the T0 retriever in M1, a new corpus is T1 (COR-010) and only `tier_set` (M2) writes `tiers.tier`. The map keeps this: T0 is tested through the engine in M1 and reachable by users in M2. The alternative, a tier parameter on `corpus_create`, would let the first release offer T0. For the project owner (kickoff question 30).
5. **`RetrievalStats` milestone.** Settled: spec 04 section 15 and TIR-105 deliver the lexical, dense and fused fields in M1 and the rerank fields in M2. TIR-101 (LLM phrasings) is M4 and TIR-231 (community key) M5 in the map, as spec 04 now says.
6. **`worker` command and parts.** Settled: M0 delivers the worker loop (spec 02), which tests and a Python entry point start; the `retrellys worker` command that wraps it is spec 11's and arrives in M1, where MST-034 is placed. Requirements delivered in parts and placed at the first part: STO-151, STO-153, STO-320, COR-063, COR-084, TIR-062, TIR-090 to TIR-100, TIR-105, TIR-275, QRY-040, QRY-078, ESC-100, ESC-180 to ESC-182, OPS-039, OPS-261, SEC-112, PLG-265. A second part of each is exercised by its later milestone's exit criteria, not by a second placement.
7. **Estimates in M3.** Settled: ESC-100 is delivered in parts. Its time estimate (units and `time_s`, from spec 09's `estimate`, MOD-064) arrives in M3 with `leave_t0` and the `free` and `cpu-heavy` recommendations; its cost fields and ESC-101 to ESC-104 arrive in M4. Spec 06 section 20 says so.
8. **Owner questions that change milestone content:** 1 (signing key, M3), 11 (noise margin, M3), 12 (interleaving, M3: if removed, EVL-050 to EVL-053 leave the map), 17 (toolset for delegated work, M4), 20 (poisoning flag, not planned until decided), 22 (distribution, M1), 28 (whether T4 waits for consent, M5), 30 (T0 in the first release, M1). The map follows the drafts until the owner decides.
