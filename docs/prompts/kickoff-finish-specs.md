# Kickoff: finish the specification

Use this prompt to resume or complete the RetrellysRAG specification from a cold
start. It records what is done, what remains, and the brief for each remaining
file.

## How to use it

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md` and the end of
   `docs/decisions/decision-log.md`.
2. List `docs/specs/`. A file that exists is drafted. Compare with the table
   below to see what remains.
3. Dispatch the `spec-writer` agent for each remaining file, **two at a time at
   most**, in the wave order below. Give each agent the brief from this file. The
   agent reads `docs/prompts/agent-spec-writer.md` itself.
4. After each draft: read the agent's final message, settle its open points
   (add shared definitions to the master spec; never let two specs define the
   same thing), fix stale cross-references, and commit.
5. When all files exist, run the review pass at the end of this file.

## State (keep this table current; last updated 2026-11-15 21:00, after the spec 05 and 13 drafts)

Two usage limits interrupted this work. After a limit: an agent that was
stopped is resumed with a message (it keeps its context); in a new session,
dispatch again any file below that is marked dispatched and does not exist.
An agent can hang through a limit without a failure notice and still show as
running. If one has written no file 30 minutes after the limit reset and has
not answered a message, stop it and dispatch again.

Update this table every time a sub-agent finishes, then commit.

| File | State | Follow-up still owed |
|---|---|---|
| `00-master-spec.md` | Written. Update it whenever a draft finds a shared definition missing. | none |
| `01-data-model-and-provenance.md` | Drafted and revised (552 lines). Fields added for spec 03: `processing_fingerprint`, `parse_status`, `doc_properties`, `scope_hints`, ledger event `reprocessed`, artifact kind `figure_description`. Changed for spec 02: `parse_status` gains `no_text`; DAT-147 allows a short-lived orphaned vector; propagation step 8 states the cache rule. | Reviewer pass |
| `08-conflict-resolution.md` | Drafted and revised (490 lines). Names the `nli` default by reference to spec 09; open points 5 and 6 settled. | Reviewer pass |
| `03-ingestion.md` | Drafted and revised (528 lines, 141 requirements). | Reviewer pass |
| `02-storage.md` | Drafted (500 lines, 107 requirements). Meets every need in its brief (its section 21 lists them). Open points 2, 3 and 5 settled in specs 01 and 09. Those left need a test at M0 or M1 (1, 6, 8) or a later spec (4, 7, 9; see the pick-up list). | Reviewer pass |
| `04-retrieval-tiers.md` | Drafted on Opus (about 570 lines, 116 requirements). Seven of its nine open points settled across specs 00, 01, 02, 09 and 14: the `query_assist` role, index ids for indexable artifacts, communities as graph rows, the graph generation counter, `get_vectors`, the `llm_cache` tables, `source_hits`. Left: the switch key form (spec 12) and unmeasured defaults. | Reviewer pass |
| `09-models-and-providers.md` | Drafted and revised (120 requirements). The `nli` default is named in section 2.1 from research 08. Open points left are things only measurement or the owner can settle: `nli` CPU latency, host-delegated throughput, estimated GPU speeds, signing-key custody. | Reviewer pass |
| `14-evaluation-and-telemetry.md` | Drafted (514 lines, 98 requirements). Defines "significantly better" and "not significantly worse" once (section 6.4), which specs 09 and 06 cite. Reconciled with spec 02 (golden-query tables, `eval_records`, `evals/`, history keyed on `corpus_uid`) and the master spec (four identifiers, drafting under `synthesize`). Open points left: two owner questions below, and five that need real data or M1 work. | Reviewer pass |
| `07-corpora-and-subscriptions.md` | Drafted (561 lines, 97 requirements). Six open points settled across specs 00, 01, 02, 03 and 09 (settings writes by any process, `link_suggestions`, the embedder pick at first ingestion with the sizing tokenizer fixed at creation, `history_searchable` turned off). Left: an owner question on the trust cap (below) and unmeasured host behaviour. | Reviewer pass |
| `05-query-pipeline.md` | Drafted on Opus (490 lines, 90 requirements). Five open points settled across specs 00, 02, 04, 13 and 14: the `answer` object and steps run (MST-089), the `result_cache` table, `entities_for` (TIR-165), consent for spend inside a query (OPS-061 answers `authorize_query_spend`), the `tool`, `state` and `suppressed` log fields. Left: two owner questions below, the unverified licence of the stop-word list (check before bundling), untested thresholds. | Reviewer pass, which must check `found_by`, `ranked_by_tier` and the signal fields against spec 14 section 1.1 |
| `13-operations.md` | Drafted (476 lines, 117 requirements). Eight of eleven open points settled across specs 00, 01, 02, 03, 07, 09 and 14: relocation signalled through the epoch (STO-155), the `budget` pause reason, budget keys on rename and delete, folder sources identified by root name and relative path (ING-011, ING-014), a missing sizing tokenizer refuses ingestion, imported log rows marked `imported`, a sync never re-stores a purged original, an unusable embedder after import (MOD-159), `cancel_batch`. Left: the policy for exporting originals flagged as holding a secret (waits for spec 15), an owner question below, unmeasured figures. | When spec 15 lands, settle open point 1; reviewer pass |
| `06-escalation-and-diagnostics.md` | Drafted on Opus (473 lines, 94 requirements). Eight open points settled across specs 00, 02, 04, 05, 13 and 14: the `rec_` identifier and the term "trial", `esc_*` records in `eval_records`, pilot assets kept out of live queries (TIR-271), the T4 comparator on a T5 corpus (TIR-221), held-out fusion comparison (TIR-072), `would_fire` (QRY-073), `live_query_count` and `signal_history` (EVL-047), the `sources` filter for pilot runs (EVL-128), recommendations in `status` (OPS-224). Left: one owner question below, a milestone check for spec 16, unmeasured bars. | Reviewer pass |
| `10-mcp-api.md` | Dispatched 2026-11-15 on Opus with the brief below, a table of owner specs and their tools, and a line limit of 800. Spec 15 and spec 12 did not exist when it started. | If the file is missing in a new session, dispatch again on Opus. When it lands, commit, then settle its open points and check it covers all 44 catalog tools |
| `15-security-and-privacy.md` | Dispatched again at 21:15 with the brief below plus the needs specs 03, 04, 05, 07, 09, 13 and 14 place on it (see the pick-up list). The first agent hung after the usage limit (no file, no response in 2.5 hours after the reset) and was stopped. | If the file is missing in a new session, dispatch again. When it lands, commit, then settle its open points and spec 13 open point 1 |
| 11, 12, 16 | Not started. Next: 12 once 15 exists, 11 once 10 exists, 16 last, then the review pass. | Waves 7 and 8 below |

Things later files must pick up (already in the master spec unless noted):

- Spec 04 must provide the indexing entry point that spec 03 hands chunks to,
  index table-summary and figure-description artifacts, and use parent links for
  section spans.
- Spec 04 must reuse embeddings by content: before embedding a chunk, look for an
  existing vector with the same embedding-model fingerprint and the same
  index-text hash in the corpus. A moved or renamed file gets a new `source_id`
  and so new chunk identifiers (spec 03, ING-040); without this lookup its
  chunks would be embedded again. Spec 02 must store the index-text hash beside
  each vector.
- Spec 09 must check, when an embedder is switched, that existing chunks fit the
  new model's input limit (chunk sizing is fixed per corpus, MST-127), and must
  have the setup timing run measure the `nli` role (spec 08 open point).
- Spec 15 must list fetching a user-declared URL source as an approved network
  use, define the secret mask (`*` repeated to the same length), and say how
  originals flagged as containing a secret are handled in export and by
  `open_source`.
- Spec 13 must implement the `originals_purge` selection options and the restore
  action that spec 01 names, and note that a corpus-wide conflict audit job is a
  later addition (spec 08 open point).
- Spec 05 owns the query-shape rules for the `classify` role. The first release
  ships rules only, with an optional LLM classifier; a trained local classifier
  comes later (spec 09).
- Spec 15 must say that evidence returned to a cloud-hosted agent leaves the
  machine by the user's choice of agent, and that a `local_only` corpus is never
  sent by the plugin to any model it does not run locally, host-delegated work
  included (spec 09, MOD-030).
- Spec 07's `corpus_configure` must add and remove a `source` authority rule
  (CFL-111), which is how one source is tagged by hand. No separate tagging tool
  is added (spec 08 open point 5).
- Specs 07 and 12 must confirm that the corpus configuration layer is the
  `corpus_settings` table inside `corpus.db`, so it travels with export and
  snapshots, and must say which keys affect queries and so raise the index
  epoch when written (spec 02 open point 4, STO-151).
- Spec 07 defines the content of the registry tables `profiles` and
  `linked_groups`, and uses the registration, creation and deletion rules of
  STO-015 to STO-017. Spec 13 defines the content of `audit_events`,
  `spend_ledger`, `budgets` and `snapshots`, and builds on `copy_consistent`,
  `disk_usage`, `purge_originals`, `delete_space` and the check and repair
  primitives (spec 02 sections 16 and 17).
- Spec 05's result cache must be keyed on the index epoch, be deletable at any
  time, and be named among the `empty_tables` choices of STO-300 (spec 01
  section 9 step 8; spec 02 open point 7).
- Spec 12 must list the environment variable `RETRELLYSRAG_HOME` and the
  data-home resolution order (STO-011). Spec 11 must say how the host exposes
  the plugin's own data directory, which holds caches only (STO-019).
- Spec 10 uses `approval_id` (`ap_` + UUIDv7, master section 5) for pending
  approvals.
- Spec 05 must give spec 14 what its section 1.1 lists: per returned item
  `found_by` (every tier and stage whose own list held it) and
  `contributing_tier`; `ranked_by_tier` where a lower tier's list was already
  computed; each weak-result signal as name, raw value before fusion,
  orientation and fired flag (EVL-111); `run_query(corpus, query, overrides,
  origin)` and `retrieve(corpus, query, tier, local_only)`; and the stop-word
  list used to normalize query text (spec 14, section 3.2).
- Spec 16 must check two milestone placements against D-041: spec 06 puts
  `tier_set` and a basic `tier_status` in M2, ahead of the escalation engine
  in M3 (spec 06 open point 9), and spec 14 puts a minimal evaluation harness
  in M1 because D-036 says it ships in the first release.
- Spec 11's session-start hook shows what `status` returns: notices, pending
  approvals and pending tier recommendations (OPS-223, OPS-224). Its setup
  skill must say that under strict provenance no contradiction-detection model
  qualifies (research 08).
- Spec 12 fixes the spelling of switch keys. Switch names contain dots, so
  specs 04 and 07 write `tiers.switches."index.dense"` with a quoted key (spec
  04 open point 8).
- Spec 15 defines the cloud-permission prompt and the masking it applies; the
  value itself is stored per corpus in the registry by spec 07
  (`get_cloud_permission`), is machine-local, and resets to `unset` on import.
  Spec 15 also owns the check every LLM step makes before corpus text goes to
  a cloud provider (TIR-006).
- Spec 06 uses spec 04's hooks: `build_progress`, `build_subset` (pilots),
  `source_hits`, `contribution_counts`, `drop_asset` (TIR-270 to TIR-274), the
  graph diagnostics (TIR-190 to TIR-192) and `t0_eligible` (TIR-041).
- Spec 06 names the tier and comparator pair per corpus, reads
  `tier_contribution` (spec 14, 4.4) and `SignalValidation` (section 7), and
  uses the labels of EVL-096 without restating them. It must say what happens
  when the query log is off and there is no history (EVL-007).
- Spec 13: `export_corpus` leaves the query log out unless asked (EVL-014),
  carries golden queries by default (EVL-015), writes an audit entry for a log
  purge (EVL-011), and applies budgets and consent to paid evaluation runs.
- Spec 15: masking of free text an agent supplies before it is logged
  (EVL-018), the file permission of `logs/queries.db`, and the cloud
  permission for LLM-drafted golden queries and LLM judges (spec 14, section
  13).

## Research still owed

None. The `nli` research is done (`docs/research/08-nli-models.md`) and the
default is named in spec 09, section 2.1 and cited from spec 08 (CFL-034,
CFL-211, CFL-212). Its findings that later files must respect:

- No three-way NLI model has a publisher statement of commercially usable
  training data, so under the strict-provenance setting contradiction detection
  runs at level `free`. Spec 15 and the setup skill in spec 11 should say so.
- SNLI is share-alike and is not bundled as test data. Spec 14 must choose
  `nli` test data with that in mind.

## Questions for the project owner

Collect these and raise them when the specification is presented for review.

- Who holds the signing key for the community model catalog (spec 09)? Needed
  before the online catalog ships in M3.
- The copyright line in `NOTICE` reads "The RetrellysRAG authors". Confirm or
  replace.
- **Per-corpus escalation overrides "in either direction"** (spec 06 open
  point 6). D-010 allows a corpus to be made more or less automatic than the
  default. The master spec's escalation modes (`auto`, `advisory`, `manual`)
  only go as far as the default or less. Is a mode wanted that builds costly
  tiers without asking, within a budget, or is "more automatic" covered by
  standing budgets (spec 13)?
- **How folder and file sources are identified** (spec 03, ING-011, ING-014;
  spec 13 open point 4). The draft identified a file by its absolute path, so
  a corpus imported on another machine, or a folder that moved, would get new
  identifiers for every document and lose its derived artifacts. It now
  identifies a source by its root's name and its path relative to the root,
  and a root's path can change without changing identifiers. The cost: every
  folder and file root has a name, and a file under two roots belongs to the
  root declared first. Confirm.
- **Operations with no MCP tool** (spec 13 open point 9). The near-duplicate
  report, the audit trail, the spend report, cache clean-up, restoring an
  original and removing all data are CLI commands only, because the tool
  catalog has no tool for them. Should agents be able to run any of them?
- **What `deep` means** (spec 05 open point 5). At `deep` a deeper step still
  needs a weak-result signal to fire, so a deep query with strong results runs
  nothing extra unless the caller names steps. Confirm, or make `deep` always
  run the step the shape calls for.
- **Weak-result signals at T1** (spec 05 open point 6). The switch that turns
  signals on starts at T2, so a T1 corpus never goes deeper on its own; its
  raw values are still logged so the 100-query warm-up starts early. Confirm.
- **A new model role, `query_assist`** (master section 7; spec 04 open point
  1). The tier design needs short LLM calls inside a query: phrasings, hop
  queries, sub-queries, relevance tests, report ratings, follow-up questions.
  No existing role covered them. The alternatives were to run them under
  `summarize` (the low-volume model, which makes a community pass of 50
  relevance tests costly) or under `classify` (a stretch of its meaning). The
  drafts add the role and default it to the high-volume model, in line with
  D-035. Confirm, or name the role you would rather use.
- **Trust cap by layer** (spec 07, COR-122). The session and project layers
  can lower a corpus's trust tier but not raise it, so that a repository file
  or an injected instruction cannot steer conflict resolution. D-024 puts the
  trust tier on every layer without that limit. Confirm this reading.
- **Choices made in the spec 07 draft**, to confirm at review: the cloud
  permission is kept in the registry, so it is machine-local and resets to
  `unset` on import; access rules live in user configuration and are changed
  only through `config` or the CLI; a renamed corpus keeps its old name as an
  alias; a corpus belongs to at most one linked group.
- **Vectors at half precision in SQLite** (spec 02, STO-100). The default
  halves database size; the search file stays float32. Confirm, or make
  float32 the default.
- **Noise margin for "not significantly worse"** (spec 14, EVL-095 and open
  point 5). The draft uses 0.02. Showing that within 0.02 needs about 860 test
  queries at the assumed spread, so on an ordinary golden set the embedder
  swap check (MOD-158) will usually come back inconclusive and never swap. A
  margin of 0.05 needs about 140. Recommendation: 0.05 as the default.
- **Interleaving** (spec 14, section 4.3 and open point 1). It is the most
  sample-efficient way to compare two tiers, but it changes the list the
  caller receives on the sampled queries. No decision asks for it. The draft
  specifies it as an option that is off by default. Keep it that way, or
  remove it?
- The default `nli` model was trained on share-alike data (SNLI, CC BY-SA 4.0).
  Whether share-alike terms reach trained weights is a legal question the
  research could not settle (research 08, section 3). The catalog discloses it,
  as D-034 requires. Raise it with the legal review the IP register already
  recommends.

## Wave order

| Wave | Files | Why this order |
|---|---|---|
| 2 | 02 storage, 03 ingestion | Both build on 01. |
| 3 | 04 retrieval tiers, 09 models and providers | 04 needs 02 and 03; 09 is independent. |
| 4 | 05 query pipeline, 14 evaluation and telemetry | 05 needs 04; 14 needs only the master spec. |
| 5 | 06 escalation, 07 corpora and subscriptions | 06 needs 05 and 14. |
| 6 | 13 operations, 15 security and privacy | Need most earlier files. |
| 7 | 10 MCP API, 12 configuration | Compiled from every other file. |
| 8 | 11 plugin and CLI, 16 roadmap | 11 needs 10; 16 maps requirement IDs to milestones. |

Models: `spec-writer` runs on Sonnet at high effort. Override to Opus for 04, 05
and 06, which hold the core design, and for 10, which needs exactness.

## Briefs for the remaining files

Each brief lists the decisions implemented, the extra inputs, and the scope. Add
to every dispatch: "Follow docs/prompts/agent-spec-writer.md exactly. Read the
spec files already written that this file depends on. Aim for 500 lines or
fewer." Also add three things that have worked well: today's date; a table of
"needs other specs have already placed on this file", built from the pick-up
list above and from a search of the drafted specs for "spec NN"; and a
"Boundaries" section naming which specs are not written yet and what this file
must leave to them. Ask the agent to close its file with a "need, from, met
by" table, and to write the file to disk as soon as a full draft exists.

### 02 - storage (`STO`)

Decisions: D-005, D-025, D-029, D-031, the data-home layout in D-038, and the
storage side of D-016 and D-017.
Inputs: research 04 (sections 6, 7, 8.1, 8.5, 9, 10.3, 11, 12.1, 12.4, 12.5, 13,
14); specs 01, 03 (sections 9, 13, 14, 15, 22), 08 (section 12), 09 (sections 4,
10.3, 12, 15).

Scope: the data home (tree, default location per platform, a corpus registered
at another path); the registry database; the corpus database (connection
settings, transaction discipline, the table catalogue with keys and indexes,
citing spec 01 for logical fields); the keyword index (FTS5 settings, field
columns, code identifiers); embeddings in SQLite and the memory-mapped vector
file (layout, rebuild, append, deletion and compaction, replacement while
mapped on Windows, exact search with measured latency, a second file beside the
current one and the `retired` state, the `truncated` flag); the optional
approximate index; the originals store, figure crops and extracted text; the
index epoch; the job queue and worker lease (heartbeat, lapse, takeover steps,
file-lock library); multi-process rules; migrations; storage rules for the
query-log database; integrity checks and rebuilds; the point-in-time copy and
disk-usage primitives spec 13 uses; the storage `Protocol`s; size and speed
expectations; configuration keys under `data`; milestones (M0 foundation, M1
keyword and vector, M5 and M6 graph tables, M7 approximate index).

Needs already placed on this file, each to be met by a requirement:

| From | Need |
|---|---|
| Spec 01, open point 2 | Store the index epoch; remove chunks from all indexes atomically inside the change-propagation transaction; compact the vector file; give meaning to `storage_ref`. |
| Spec 03, section 22 | The table cell grid, figure crops, the dead-letter list across runs, the `processing_fingerprint` and `parse_status` columns. |
| Spec 04 | The index-text hash beside each vector, with a lookup by embedding-model fingerprint and index-text hash. |
| Spec 08, section 12 | Conflict observations (one corpus: its database; several: the registry), rulings (user scope: registry; corpus scope: corpus database), the pair-verdict cache. |
| Spec 09 | Work items leasable by any server process (MOD-020); a vector file built beside the old one and the `retired` state (MOD-152, MOD-156); the `truncated` flag (MOD-154); the weight cache and catalog files. |
| Master spec | MST-142 (summaries apart from graph nodes and edges); MST-133 (pending approvals). |

Boundary: where a table's content belongs to a spec not yet written (04, 07,
13, 14, 15), spec 02 says which database holds it and the storage rules, and
does not invent that spec's fields. Spec 02 owns no tool.

### 04 - retrieval tiers (`TIR`)

Decisions: D-011, D-012, D-022, D-042, and the tier parts of D-033.
Inputs: research 01 (sections 2, 4, 5, 6); research 03 (embedding and reranking
measurements); research 04 (sections 6 to 8, the measured numbers); specs 01, 02, 03.

Scope:
1. For each tier T0 to T5: what is built, the build procedure as numbered steps,
   the retrieval procedure, the cost class, the lazy and eager variants, the
   fingerprint that marks an asset stale, how it updates incrementally, what is
   logged.
2. T0: on-the-fly keyword scoring over chunk text, return of whole sections or
   documents within the caller's token budget, the size limit of about 200k
   tokens.
3. T1: keyword search with field weights; dense search with the `embed` role;
   index text (MST-064); fusion (reciprocal rank fusion by default, convex
   combination once calibrated, with the evidence for each); candidate counts;
   parent expansion; lazy embedding backfill with coverage reported in results.
4. T2: reranking of the top candidates with the `rerank` role (candidate count
   by hardware profile), multi-phrasing fusion, and the scores it hands to the
   query pipeline for weak-result signals.
5. T3: the context-prefix contract (inputs, output length, storage as a derived
   artifact, re-indexing of index text afterwards), prompt caching and batch use
   for API providers, the host-delegated path, the lazy promotion rule
   (documents queries keep hitting), eager mode, staleness rules; iterative
   retrieval with a hop budget.
6. T4: entity recognition with the `ner` role and no LLM; entity normalization
   and alias merging; the passage / sentence / entity graph; code identifiers as
   ordinary entities; the graph walk (seed selection, Personalized PageRank
   settings, measured latency); community detection with the Constant Potts
   Model and resolution set to graph density; the budgeted community pass
   (sub-queries, ranking communities by their best chunks, LLM relevance tests
   under a budget, best-first with deepening, map then reduce, discard any point
   without a citation); background build; diagnostics for a degenerate graph.
7. T5: the extraction contract (entities with name, type and grounded
   description; relations with source, target, predicate, description and
   strength); optional gleaning; tolerant parsing (MST-042); entity merging
   (blocking, adjudication, union-find, incremental one-sided comparison);
   relation-aware graph walk; community reports (written on first use, cached,
   identity is the hash of level and sorted members, wiped and never edited when
   members or a member's description change, orphan collection); global search
   (dynamic selection of reports, map-reduce, cite-or-discard); follow-up
   sub-questions (no recursion); per-region lazy extraction; eager mode with
   batch; summaries stored apart from the graph (MST-142).
8. A table mapping each capability switch to the procedure it enables.
9. Configuration keys under `tiers`.
10. Milestones: T0 and T1 in M1, T2 in M2, T3 in M4, T4 in M5, T5 in M6.

### 05 - query pipeline (`QRY`)

Decisions: D-003, D-015 (retrieval weight), D-032, D-036 (level 1), D-040
(explain mode, exact-match cache), and the answer-mode part of D-023.
Inputs: research 05 (sections 1, 6.1, 6.3); research 01 (section 4); research 02
(sections 6 and 7.2); research 06 (output limits); specs 01, 04, 08.

Scope:
1. The stages in order: resolve subscriptions, type the query shape, retrieve
   per corpus, fuse across corpora, rerank together, check for weak results, run
   deeper steps, handle conflicts (spec 08), verify citations (spec 01), package.
2. Shape typing: sources in priority order (the calling agent's hint; rules
   plus the `classify` role; an optional LLM classifier), the concrete rules per
   shape, confidence, and the published accuracy range.
3. Depth: exactly which stages run at `fast`, `auto` and `deep`; the per-query
   budget for paid steps.
4. Cross-corpus fusion: rank-based with retrieval weights (state the clamp
   range), the per-corpus candidate floor, the relevance bar for final results,
   one query embedding per distinct embedding model, joint reranking.
5. Weak-result signals: definitions, the keep-only-if-predictive gate, cold
   start before about 100 logged queries, and how the confidence level and its
   reasons are computed.
6. Deeper steps: the rule (the shape calls for it and at least one weak-result
   signal agrees), the shape-to-step table, free versus paid, fusing and
   reranking the added candidates, recording which tier contributed each item,
   and the `deeper` list.
7. Linked groups at query time (entities from one corpus seed the graph walk in
   the others; spec 07 defines the groups).
8. Packaging: compact and expanded forms, token budget, paging, parent
   expansion, near-duplicate collapse, notices, the untrusted-content envelope.
9. The tools `search`, `expand`, `related`.
10. Answer mode: with an API provider, synthesis by the `synthesize` role with
    citations (note that the Anthropic citations feature cannot be combined with
    structured outputs); cite-by-label for other providers; dropping or flagging
    unsupported statements; abstaining; presenting conflicts. With no API
    provider, the result is evidence plus instructions for the calling agent,
    which writes the answer. At T0, the whole corpus goes in the prompt.
11. The exact-match result cache (key, invalidation by index epoch) and the
    opt-in semantic cache.
12. Explain mode.
13. Latency targets per depth on the CPU baseline, and per-stage logging.
14. Degraded modes: no subscriptions, a partly built index, a missing model.

### 06 - escalation and diagnostics (`ESC`)

Decisions: D-010, D-036 (level 2), D-026, and the use of D-019's signals.
Inputs: research 05 (sections 2, 3, 6.2, 6.3); research 01 (section 4.2);
research 03 (cost and timing figures); specs 04, 05, 14.

Scope:
1. The per-corpus tier state machine: states (tier, pinned, on trial, in pilot),
   transitions, a promote bar higher than the demote bar, minimum time at a
   tier, cold start.
2. The three kinds of evidence. Demand: share of recent queries of the relevant
   shape that got weak results. Potential: a cheap probe per tier (reranking
   headroom for T2; chunks that depend on missing context for T3; entity
   density, cross-document overlap, degree statistics and community stability
   for T4 and T5), with the probe procedure as numbered steps and the mandatory
   wording that a probe shows a ceiling only. Proof: comparison with the tier
   below on sampled live queries and the golden set, with the statistical test
   and sample sizes.
3. The rule for each rung, including skipping a rung.
4. Trials for cheap tiers; pilots for costly tiers (which documents, size and
   cost caps, what is measured, the report).
5. The time and cost estimate, and the break-even query count.
6. Consent: what a recommendation contains, where it is shown, how it is
   approved or deferred, standing budgets (spec 13).
7. De-escalation: suppressing a tier that stops contributing, demoting cheap
   tiers, removing an index only on request.
8. Escalation modes and pinning.
9. The analysis report.
10. Re-validating each weak-result signal per corpus.
11. The decision math: rules plus a Beta-Binomial estimate; no learned router.
12. The tools `tier_status`, `tier_analyze`, `tier_set`, `tier_pin`.
13. One table of every threshold, each marked `[LIT]` or `[CAL]`.

### 07 - corpora and subscriptions (`COR`)

Decisions: D-015, D-024, D-032, D-040 (corpus cards, access rules), and the
per-corpus settings named in D-016 and D-039.
Inputs: research 02 (section 6); research 06; specs 01, 02.

Scope: corpus lifecycle (create, configure, rename, delete, register one stored
at another path); the inventory of per-corpus settings; corpus cards (contents,
cheap computation, refresh); subscription resolution order; the project file
`.retrellysrag.toml` with an example; named profiles; session overrides;
retrieval weight and trust tier; linked groups and the link advisor (entity
overlap with examples, names that look shared but appear in different contexts,
detection of cross-corpus demand, a preview before applying); access rules
(read-only, visible only to named profiles) and their limits; how the server
learns the project directory and which profile it serves; the tools
`corpus_list`, `corpus_info`, `corpus_create`, `corpus_configure`,
`corpus_delete`, `subscription_list`, `subscribe`, `unsubscribe`, `link_groups`.

### 09 - models and providers (`MOD`)

Decisions: D-004, D-023, D-028, D-033, D-034, D-035.
Inputs: research 03 (all); research 06 (section 3).

Scope: default model per role per hardware profile; the provider interface (the
Anthropic API through its native SDK with prompt caching and batch; any
OpenAI-compatible endpoint; local runtimes for the embedding, reranking,
contradiction and entity roles; host-delegated work through `work_next` and
`work_submit` with validation of what is submitted; none); credentials; hardware
detection and the timing run; adaptive embedder selection with its time budget
and the user's right to choose a heavier model after being told the cost; the
model catalog (fields including license and training-data note); discovery; the
opt-in online catalog; the model scout and its three gates; running a bake-off
(the tests themselves are in spec 14); switching (an LLM role at once; an
embedder by building beside the old index, checking, then swapping);
fingerprints; the provenance policy; rate limits, backoff and concurrency;
tolerant parsing of model output; the tools `model_list`, `model_bakeoff`,
`model_assign`, `work_next`, `work_submit`.

### 10 - MCP API (`API`)

Compiled from every other spec. For every tool in master spec section 11: exact
parameters, result shape, error codes, toolset, approval behaviour. Also:
resources (`kb://`), the server instructions text within the 4,096-character
limit, output-size limits, tool metadata flags, use of elicitation, pending
approvals, paging, and how the API is versioned.

### 11 - plugin and CLI (`PLG`)

Decisions: D-001, D-038. Inputs: research 06; spec 10.

Scope: the plugin manifest; the MCP server entry; setup prompts; each skill with
its purpose and outline (usage, setup, ingestion, escalation review, conflict
resolution, model bake-off and scout, golden set and tier comparison, linking
corpora, administration); the subagents (enrichment worker, model scout,
evaluation judge); the session-start hook; packaging and installation; setup on
other MCP hosts; the full `retrellys` command tree, including `approve`,
`worker`, `mcp` and `doctor`.

Needs already placed on spec 11 (put them in the dispatch as a needs table):

| From | Need |
|---|---|
| Spec 13, sections 1, 6, 13, 15 | Syntax for the CLI-only operations: `approve` (OPS-081: interactive terminal only, no flag that approves without a person), `doctor`, `clean`, `audit`, `budget`, `duplicates`, `originals restore`, `uninstall-data` (OPS-263). |
| Spec 13, OPS-223, OPS-224; spec 06, ESC-111; spec 07, section 12.2; spec 03, ING-311 | The session-start hook calls `status` brief and shows notices, pending approvals, pending tier recommendations and the open link-suggestion count; `status` itself runs the cheap staleness check. |
| Spec 02, STO-191 | `retrellys worker` with `--idle-exit` and `yield`. |
| Spec 02, STO-019 and open point 9 | How the host exposes the plugin's own data directory (caches only). |
| Spec 02, STO-011 | The `--data-home` argument and the setup prompt that writes the data-home redirect. |
| Spec 07, section 7 and 10 | How the agent's MCP configuration selects a profile (server argument or environment variable); `retrellys profile` commands. |
| Spec 09, MOD-110 and section 9.3 | The scout skill (open web research by the agent; drafts through `model_assign` with `action = draft`). |
| Spec 09, section 4 | The enrichment-worker subagent that runs `work_next` and `work_submit`. |
| Spec 14, section 9 | The blinded evaluation-judge subagent. |
| Research 08 | The setup skill says that under strict provenance no contradiction-detection model qualifies, so conflict detection is rule-only. |

### 12 - configuration (`CFG`)

Compiled from every other spec: every key with type, default and meaning; the
layers and how they combine; file locations and formats; environment variables;
validation; `config explain`; which keys a project file may not set; the
`config` tool.

Inputs: every spec's configuration-key table (02 section 20, 03 section 20, 04
section 14, 05, 06, 07 section 15, 08 section 14, 09 section 18, 13, 14 section
14, 15). Needs already placed on spec 12:

| From | Need |
|---|---|
| Specs 04 and 07 | The spelling of switch keys. Switch names contain dots, so the drafts use `tiers.switches."index.dense"` with quoted keys. |
| Spec 02, STO-011 | The environment variable `RETRELLYSRAG_HOME` and the data-home resolution order. |
| Spec 02, open point 4; spec 07, section 5 | The corpus layer is the `corpus_settings` table inside `corpus.db`; which keys affect queries and so raise the index epoch when written (STO-151). |
| Master MST-134; spec 13, OPS-039; spec 07, section 9 | Keys a project file, a per-call parameter or a tool call may not set: approvals, budgets, the custom-code allow-list, access rules, credentials. |
| Spec 07, section 15 | Profiles and linked groups live in the registry, and `config explain` shows them read-only. |
| Spec 13, OPS-039 | `config` writes need approval on every call. |
| Spec 10 | The `config` tool's parameters as spec 10 drafted them from the catalog. |

### 13 - operations (`OPS`)

Decisions: D-026, D-040 (snapshots, audit trail, spend budgets, near-duplicate
report), and the purge part of D-016.
Inputs: research 04 (section 10); specs 01, 02.

Scope: job status and cancellation; the export bundle (format, manifest,
embedding fingerprint) and import (including re-embedding when the target uses a
different model); snapshots and restore; the audit trail; the spend ledger and
budgets; the near-duplicate report; purging originals; disk-usage reporting;
`status` and `doctor`; upgrades; removing data; pending approvals; the tools
`status`, `job_status`, `job_cancel`, `export_corpus`, `import_corpus`,
`snapshot`, `originals_purge`.

### 14 - evaluation and telemetry (`EVL`)

Decisions: D-018, D-019, and the test side of D-028.
Inputs: research 05 (sections 3.2, 4, 6.4).

Scope: the query log (contents, retention, purge, per-agent attribution); the
feedback tool; implicit signals with exact definitions; golden queries (manual,
mined from the log, LLM-drafted with a filter against vocabulary leakage, a
share of unanswerable questions); metrics implemented directly with confidence
intervals; tier comparison (shadow sampling, interleaving, crediting the
contributing tier); the bake-off test for each role with bundled test data and
its licenses; judge hygiene; reports; sample-size guidance; the tools
`feedback`, `eval_run`, `eval_report`, `golden_add`, `query_log`.

### 15 - security and privacy (`SEC`)

Decisions: D-039, and the security posture in D-038.
Inputs: research 05 (section 5.5); research 06.

Scope: the threat model and what is out of scope; the untrusted-content
envelope; instructions hidden in documents; secret detection rules and masking
(MST-124, MST-125); model-file safety; network policy; the per-corpus cloud
permission and the ask-on-first-need flow; originals that contain secrets;
approvals (MST-131 to MST-134); what access rules do and do not protect against;
data at rest; query-log privacy; export hygiene; dependency supply chain;
poisoned corpora.

### 16 - roadmap (`RDM`)

Decision: D-041. Compiled from every other spec: for each milestone M0 to M7,
what it delivers, the requirement IDs it covers, what it depends on, its exit
criteria, and its risks. Every requirement ID in every spec must appear in
exactly one milestone.

Inputs: the milestone section of every spec (each has one, mostly at its end).
Where two specs place related requirements in different milestones, the
dependency wins and the conflict goes in "Open points". Checks it must make:
spec 06 puts `tier_set` and a basic `tier_status` in M2, ahead of the engine in
M3; spec 14 puts a minimal evaluation harness in M1 because D-036 says it ships
in the first release; spec 13 puts no paid operation before M4 (OPS-281); spec
13's corpus-wide conflict audit (OPS-280) is in no milestone and must be listed
as "not planned", not dropped. With about 1,500 requirements the file cannot
list each ID in prose: use ID ranges per spec per milestone, and give the
mechanical check that every ID falls in exactly one range.

## Review pass, after all files exist

1. Mechanical checks: every requirement ID is unique; every `MST-` reference in
   a subsystem spec exists in the master spec; every tool in the master catalog
   is specified in its owner spec and in spec 10; every configuration key appears
   in spec 12; no placeholder words.
2. Dispatch the `spec-reviewer` agent on each file, two at a time. Fix the
   must-fix findings.
3. Set each file's status to `in review` in `docs/specs/README.md`. Commit.
4. Ask the user to review. On approval, set status to `approved`.
5. Then use the `start-milestone` skill for M0.
