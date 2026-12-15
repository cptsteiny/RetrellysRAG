# 04 - Retrieval tiers

| | |
|---|---|
| Status | approved |
| Last changed | 2026-12-14 (CH-099) |
| Implements decisions | D-011, D-012, D-022, D-042; tier parts of D-033 (adaptive embedder, backfill); observes D-006, D-010, D-020, D-032, D-036, D-039; D-058 (a denied `embed` job is cancelled with its marks kept, TIR-063), D-092 (the consent of a `cpu-heavy` `embed` job, 5.3); D-098 |
| Requirement prefix | `TIR` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`, `02-storage.md`, `03-ingestion.md`, `09-models-and-providers.md`; interfaces to 05, 06, 07, 08, 13, 14, 15 (section 15) |

## 1. Purpose

This subsystem builds what each tier needs and retrieves from it. For T0 to T5 it defines the assets built, the build jobs, the retrieval procedures, cost classes, lazy and eager variants, staleness and incremental update, and logging. It exposes one retriever per capability. It does not decide which retrievers run for a query, fuse across corpora or package results (spec 05), change a corpus's tier or run probes and pilots (spec 06), define linked groups (spec 07) or budgets (spec 13). It owns no tool. Tiers, switches, roles and cost classes are those of master spec sections 6 and 7. Research basis: research 01 (sections 2, 4, 5, 6), 03 (sections 3.4, 5.2, 7, 9), 04 (sections 6 to 8), 07.

## 2. Common contracts

### 2.1 Retriever interface

Each retriever implements the `Retriever` `Protocol` (MST-040): `name`, `tier`, `switch`, `available(corpus)`, `cost_class(request)`, `retrieve(request) -> RetrieverResult`.

| Structure | Fields |
|---|---|
| `RetrievalRequest` | `corpus_uid`; `query` (text); `phrasings` (list, may be empty); `query_vectors` (model fingerprint to vector; spec 05 embeds once per model, D-032); `seeds` (list of `Seed`); `k` (candidates wanted); `budget` (`Budget`); `filters` (resolved by storage into an allowed `chunk_seq` set, STO-095; the entry `source_versions` holds the allowed `source_version_id` set that spec 05 passes with `as_of`, QRY-051); `as_of` (MST-200); `explain` (bool) |
| `Seed` | `name`, `type` (optional), `weight`, `origin_corpus` (null for this corpus; another corpus only inside a linked group, spec 07) |
| `Budget` | `max_llm_calls`, `max_usd`, `max_ms` (TIR-094), `token_budget` (output size for spans); finite values only; 0 forbids that spend (TIR-009) |
| `Candidate` | `unit` (`chunk`, `section`, `document`, `artifact`, `point`); `chunk_id` or `artifact_id` (neither for a `point`); for spans, `source_version_id`, `chunk_ids` in order and `tokens`; for `artifact` and `point`: `derived_kind` (the artifact kind, or `community_point` or `global_point`), `text` (the statement of a `point`), `grounding` (cited `chunk_id`s with character ranges, MST-080) and `verification` (`valid` or `stale`, DAT-164); `scores` (stage name to value); `rank`; `tier`; `switch`; `retriever` |
| `RetrieverResult` | `candidates`; `abstained` and `abstain_reason` (TIR-008); `stats` (`RetrievalStats`, 6.3); `coverage` (asset name to share built); `cost` (input, output and cached tokens, USD, ms); `notices` (MST-201); `deeper` (entries with the QRY-095 fields `step`, `corpus`, `tier`, `reason`, `needs` and an estimate, MST-084) |

| ID | Requirement |
|---|---|
| TIR-001 | Every retriever returns candidates referencing only chunks that are indexed (DAT-012) under the request's `as_of` and filters, and only artifacts with status `valid`; a `stale` artifact is returned only when `query.stale_derived = flag`, with `verification = stale` (DAT-164); a tombstoned artifact is never returned. A figure chunk with no caption and no valid `figure_description` artifact is never returned (MST-065). |
| TIR-002 | Every candidate carries the tier and switch that produced it and the score of every stage it passed, so spec 05 can report the contributing tier (D-036) and explain mode can show stages (MST-024). |
| TIR-003 | A retriever never returns more than `k` candidates, except `scan` when the whole corpus fits the budget (TIR-040), and never fails a query: an error inside it becomes an empty, `abstained` result with reason `error` and a notice (MST-013, MST-102). |
| TIR-004 | A retriever runs only when the corpus's switches allow it (MST-074). `available` reports `false` with a reason code of TIR-008 when its switch is off, its asset is not built, or its model is missing. |
| TIR-005 | A retriever whose `cost_class` is `paid` or `delegated` makes no LLM call unless `budget` allows it; it computes its worst-case cost first and refuses when that exceeds the budget, adding a `deeper` entry with reason `budget` instead (MST-014). Jobs are not governed by `Budget`; they go through `request_consent` (TIR-007). |
| TIR-006 | Before a query-time step sends corpus text to a cloud provider, the retriever calls spec 15's `check_cloud` for the corpus (text-bearing call). On `refused` or `skipped_unset` the step is skipped with notice `TIR_CLOUD_NOT_PERMITTED` and a `deeper` entry with reason `permission`; a `local_only` corpus uses a local model if the role is assigned to one, else degrades (TIR-012 to TIR-016). For a job, the same check is step 2 of spec 13's consent procedure (TIR-007) and is not repeated. All document text sent to a model is wrapped in the untrusted-content envelope (MST-086). |
| TIR-007 | A job of TIR-028 whose cost class is `paid`, `delegated` or `cpu-heavy` starts only through spec 13's `request_consent` (section 4, OPS-030) with `operation` = the job name, `corpus`, `cost_class`, the job's estimate and the `origin` and `mode` of the table below; the job carries the returned `consent_ref`. On `pending` the job is enqueued `paused` with `needs_consent` (STO-160), waiting on a pending approval of kind `consent` (OPS-088, OPS-089; for a `cpu-heavy` job from M1, CH-055), and lazy work adds notice `TIR_LAZY_WORK_PENDING`; on `refused` nothing is enqueued and the role behaves as "not permitted" (TIR-012, TIR-014 to TIR-016). A standing budget covers only `mode = lazy` (OPS-037, OPS-038). Query-time steps do not use `request_consent`; they are checked by QRY-041 and OPS-061. This file defines no other consent path. |
| TIR-008 | **Vocabularies.** Abstain reasons: `error`, `no_match`, `no_seed`, `none_relevant`. Availability reasons (TIR-004): `switch_off`, `asset_unbuilt`, `role_missing`, `permission` (the four QRY-095 reasons used here) and `no_communities`. Notice codes are those of the table below (MST-201). |
| TIR-009 | A `Budget` holds finite numbers. Spec 05 builds it from the query's spend allowance (QRY-040) reduced by spec 13's ceilings (OPS-061); a ceiling of 0 means no ceiling (OPS-053) and is skipped, never taken as the minimum. A `max_usd` or `max_llm_calls` of 0 then forbids LLM calls, and a retriever never reads 0 as "no cap". A test builds a `Budget` from allowance 0.05 and ceiling 0 and expects 0.05, and from 0.05 and ceiling 0.02 and expects 0.02. |

| Trigger | `origin` | `mode` |
|---|---|---|
| `lazy_promotion` enqueues `prefix`, `extract`, `community_reports` or `graph_update` (TIR-120, TIR-152, TIR-203, TIR-232) | `lazy_promotion` | `lazy` |
| Regeneration of a stale or tombstoned artifact (TIR-123, TIR-233) | `regeneration` | the switch's mode, `lazy` or `eager` |
| A switch set `eager` or a tier change: one job over every unit lacking the asset (TIR-122, TIR-203, TIR-232) | `user_call`, or `escalation` when spec 06 asked | `eager` |
| Ingestion names a job for added chunks under an `eager` switch (TIR-026) | `ingestion_handoff` | `eager` |
| `graph_rebuild` after a `ner` switch (TIR-153) | `user_call` | `one_off` |
| `build_subset` (TIR-271) | `escalation` | `one_off` |
| The `embed` job written at the end of an ingestion run (5.3, ING-251) | `ingestion_handoff` | `eager` |
| The `embed` job written at the end of a `prefix` job that marked chunks (5.3, TIR-125), or by an `embed` job for the work outside its bound (5.3, step 1) | `system` | `one_off` |
| The `embed` job written when `index.dense` turns on (5.3, TIR-028) | `user_call`, or `escalation` when spec 06 asked | `eager` |

| Notice code | Raised by |
|---|---|
| `TIR_DENSE_UNAVAILABLE`, `TIR_RERANK_UNAVAILABLE`, `TIR_PREFIX_UNAVAILABLE`, `TIR_NER_UNAVAILABLE` | TIR-010 to TIR-013 |
| `TIR_SUMMARIZE_UNAVAILABLE`, `TIR_EXTRACT_UNAVAILABLE`, `TIR_QUERY_ASSIST_UNAVAILABLE` | TIR-014 to TIR-016 |
| `TIR_CLOUD_NOT_PERMITTED` | TIR-006 |
| `TIR_TIME_BUDGET` | TIR-094 |
| `TIR_RERANK_PARTIAL` | TIR-092 |
| `TIR_DENSE_PARTIAL` | TIR-057 |
| `TIR_EMBED_QUEUED` | TIR-061 |
| `TIR_FUSION_UNCALIBRATED` | TIR-073 |
| `TIR_T0_OVER_LIMIT` | TIR-041 |
| `TIR_LAZY_WORK_PENDING` | TIR-007, TIR-121 |
| `TIR_GRAPH_REBUILDING` | TIR-153 |
| `TIR_COMMUNITIES_TIMEOUT` | TIR-174 |
| `TIR_GRAPH_DEGENERATE` | TIR-191 |

### 2.2 Retrievers and switches

| Retriever | Switch | Tier | Procedure | Cost class |
|---|---|---|---|---|
| `scan` | none: runs when `index.lexical` and `index.dense` are both off | T0 | 4 | `free` |
| `lexical` | `index.lexical` | T1 | 5.1 | `free` |
| `dense` | `index.dense` | T1 | 5.2 | `free` |
| `hybrid` | `retrieve.fusion` | T1 | 5.4 | `free` |
| `expand` (span primitive) | `retrieve.parent_expansion` | T1 | 5.5 | `free` |
| `rerank` (stage over any pool) | `rerank.enabled` | T2 | 6.1 | `free` |
| `multi_phrasing` | `query.multi_phrasing` | T2 | 6.2 | `free`; `paid` when phrasings are LLM-written |
| context prefixes (index asset) | `enrich.context_prefix` | T3 | 7.1 | `paid` or `delegated` (build); `cpu-heavy` with a local `prefix` model |
| `iterative` | `query.iterative` | T3 | 7.3 | `free`; `paid` with LLM hop queries |
| entity graph (index asset) | `graph.entities` | T4 | 8.1, 8.2 | `cpu-heavy` (build) |
| `graph_walk` | `graph.walk` | T4 | 8.3 | `free` |
| communities (index asset) | `graph.communities` | T4 | 8.4 | `cpu-heavy` (build) |
| `community_pass` | `query.community_pass` | T4 | 8.5 | `paid`; `free` with the rerank gate |
| LLM extraction (index asset) | `graph.llm_extraction` | T5 | 9.1 | `paid` or `delegated` (build); `cpu-heavy` with a local `extract` model |
| entity merging (index asset) | `graph.entity_merging` | T5 | 9.2 | `free`; `paid` for adjudication |
| `graph_walk` with relations | `graph.walk` with T5 graph | T5 | 9.3 | `free` |
| community reports (artifacts) | `summaries.community_reports` | T5 | 9.4 | `paid` or `delegated`; `cpu-heavy` with a local `summarize` model |
| `global_search` | `query.global_search` | T5 | 9.5 | `paid` |
| `follow_ups` | `query.follow_ups` | T5 | 9.6 | `paid` |

The base pipeline that always runs (D-036) is `scan` for a T0 corpus and `hybrid` for any other corpus; the one rerank is spec 05's joint stage (QRY-056). Every other retriever adds candidates that spec 05 fuses with the base results (MST-012). The T2 switch `query.weak_result_signals` is owned by spec 05; this file only supplies the scores it reads (TIR-105).

### 2.3 Degradation (MOD-003)

| ID | Requirement |
|---|---|
| TIR-010 | `embed` none or missing: `dense` is unavailable, `hybrid` returns the lexical list alone, and the result carries notice `TIR_DENSE_UNAVAILABLE`. |
| TIR-011 | `rerank` none or missing: the fused order stands, `rerank` scores are absent and the notice `TIR_RERANK_UNAVAILABLE` is added (MOD-173). |
| TIR-012 | `prefix` none, missing or not permitted: no prefixes are written; index text has no prefix line; T3 queries run as T2 plus LLM-free iterative retrieval, with notice `TIR_PREFIX_UNAVAILABLE`. |
| TIR-013 | `ner` none or missing: no new graph rows are built (notice `TIR_NER_UNAVAILABLE`). An existing graph keeps serving; query seeds then come from name lookup only (8.3, seed steps 2 to 4). |
| TIR-014 | `summarize` none, missing or not permitted: the community pass uses the rerank gate (TIR-186); global search returns the best-matching valid reports as `artifact` candidates without map-reduce; no report is written. Each case adds notice `TIR_SUMMARIZE_UNAVAILABLE`. |
| TIR-015 | `extract` none, missing or not permitted: no LLM extraction; the T5 graph stays at its T4 content and merging adjudication is skipped. Each case adds notice `TIR_EXTRACT_UNAVAILABLE`. |
| TIR-016 | `query_assist` none, missing or not permitted: no phrasings are written, so `multi_phrasing` uses the caller's phrasings or the original query alone; iterative retrieval uses bridge terms; the community pass takes the query and its phrasings as sub-queries and uses the rerank gate (TIR-186); global search selects reports in match order without ratings; `follow_ups` is unavailable. Each case adds notice `TIR_QUERY_ASSIST_UNAVAILABLE`. |

### 2.4 Asset fingerprints and staleness (MST-121)

| Asset | Fingerprint recorded | Stale when | Update |
|---|---|---|---|
| Keyword row | Index text fields (STO-093) | Index text changes: the chunk's `index_header` changes (a commit or reprocess places the kept chunk with a new header), or its context prefix becomes `valid` or leaves `valid` | Row replaced by the lease holder: in the transaction that makes the change, or, for a prefix accepted from a work item, in the owning job's follow-on step (TIR-063, TIR-125) |
| Vector | Model fingerprint (MOD-240) and `index_text_sha256` (STO-102) | Either differs from the current one | The chunk is marked for re-embedding in each space in the transaction that changes it (TIR-063); the embed job replaces the row and deletes the mark. With `index.dense` off the vector is orphaned instead, and the chunk wants a vector when dense is turned on again (TIR-025) |
| Context prefix | `input_fingerprint` (spec 01) | A support or context chunk is lost (DAT-141) | Regenerated by lazy or eager rules (TIR-123) |
| Graph rows of a chunk | `graph_fp` (TIR-154) | `graph_fp` differs | Rebuilt per chunk batch (TIR-153) |
| Communities | Graph generation, resolution rule version, seed | Recomputed by TIR-174 | Replaced as a whole |
| T5 entity and relation artifacts | `input_fingerprint` | Chunk lost | Re-extracted by lazy or eager rules |
| Community report | Community key (TIR-231) and `input_fingerprint` | Key no longer exists, or a member artifact changes | New report on next use; the old one is tombstoned then when a member changed (TIR-233), and after the grace period when its key vanished (TIR-234) |
| Fusion weight `alpha` | Calibration set hash, embedding fingerprint | Embedding model changes | Recalibrated; `rrf` used meanwhile |

**Where a change of index text is detected.** By the write that changes it, never by a scan. A chunk kept across a commit or reprocess keeps its `chunk_id` (the index header is not part of it, master section 5), and its stored `index_header` takes the value of the latest commit or reprocess that places it (spec 01, section 2.3 and section 9, step 1; spec 02, STO-093, updates it in place and the keyword row follows). That commit or reprocess compares the stored and the incoming header of each chunk it keeps and passes those that differ to `index_changes` in `changed` (2.5). A change of a context prefix's status passes its support chunk the same way, in a transaction of the lease holder (TIR-125). The embed job never rebuilds and hashes the index text of every indexed chunk to find stale vectors.

| ID | Requirement |
|---|---|
| TIR-020 | An LLM-written artifact stays valid when the model or prompt template assigned to its role changes (MST-121, MOD-151). `build_progress` (TIR-270) reports counts per generator so the user can request regeneration. |
| TIR-021 | Stale assets are never mixed into results: a stale prefix is absent from index text, a vector of another model is never scored (MOD-155), and a stale artifact is returned only when `query.stale_derived = flag`, flagged `stale` (DAT-164, TIR-001). |

### 2.5 Indexing entry point (ING-250 to ING-254)

`index_changes(txn, corpus, added, removed, artifacts_added, artifacts_removed, changed=()) -> IndexDelta`, called by ingestion inside its document transaction, and by the lease holder's transaction that carries a context prefix's change of status to its chunk (TIR-125). `added` is a list of (`chunk_id`, index header). `changed` is a list of (`chunk_id`, index header) for chunks that stay indexed while their index text changes: a new `index_header` (2.4) or a context prefix that became or left `valid`. `IndexDelta` lists chunks wanting a vector, chunks marked for re-embedding in the same transaction (`reembed`, TIR-063 and 5.3), counts, and the job names to enqueue after commit or at the end of the run (`jobs`, TIR-026, ING-251).

| ID | Requirement |
|---|---|
| TIR-025 | `index_changes` makes no model call, reads no file and opens no transaction of its own. Inside `txn` it: builds index text for added chunks (TIR-027) and artifacts (TIR-029, TIR-204, TIR-235); writes keyword rows when `index.lexical` is on (STO-093), through `KeywordIndex.add` and `remove`, which also apply each change to the new tables while a keyword rebuild runs (STO-283); orphans vectors of removed chunks (STO-103); removes their graph rows (`GraphStore.remove_for_chunks`, DAT-072). For each `changed` chunk that is indexed it replaces the keyword row with one built from the new index text, through `KeywordIndex.remove` then `add` so the STO-283 dual writes follow, and, when `index.dense` is on, marks it for re-embedding in every space of the corpus, whatever its `state` (`mark_reembed`, spec 02 section 5, Re-embed marks) and lists it in `IndexDelta.reembed`, without orphaning its vector (TIR-063). When `index.dense` is off it marks and lists nothing and orphans the chunk's vectors in every space instead (STO-103), so the chunk counts as wanting a vector (STO-105) and the `embed` job that the write step of 5.3 writes when dense is turned on again (TIR-028) embeds its current index text; a vector of the old text is never served again (CH-045). |
| TIR-026 | `IndexDelta.jobs` names, for each switch in `eager` mode, the job of TIR-028 for the added chunks; it always names `embed` when `index.dense` is on and a chunk wants a vector. A chunk listed in `reembed` adds no name: its mark (TIR-063) is taken up by an `embed` job of the space, which the write step of 5.3 writes at the end of the run when none is present, so a delta whose only reason is `reembed` names no `embed`. Every named `embed` is written by that step at the end of the run (ING-251), never by the document transaction. Lazy switches name nothing (ING-251). |
| TIR-027 | **Index text** (MST-064) is these lines, each omitted when empty, joined by `\n`: (1) heading path joined by ` > ` (empty for a code chunk, ING-244); (2) the index header as spec 03 supplies it, which for code holds the repository-relative path, symbol path and enclosing signature (ING-241, ING-244) and for a table the repeated header rows (ING-142); (3) the valid context prefix (with more than one `valid` prefix, the one with the earliest `generated_at`, then the lowest `artifact_id`, TIR-125); then an empty line and the chunk's `text`. With an empty heading path, no index header and no prefix, the index text is the chunk's `text` alone, with no leading empty line. `index_text_sha256` is the SHA-256 of its UTF-8 bytes. The keyword fields are line 1 (`heading`), line 2 (`header`), line 3 (`prefix`), `text` (`body`) and the split identifiers (`ident`, STO-092). |
| TIR-028 | Each job below is a job (MST-090) with a cost class, an estimate before it runs, checkpoints per unit (MST-092) and a run report (MST-093). Priority is `background` unless the switch is `eager`, which uses `normal`; ingestion outranks all of them (STO-165). When `index.lexical` turns on (a corpus leaving T0, ESC-021), the switch change enqueues spec 02's `rebuild_keyword_index` (STO-283) at `normal` priority to build the keyword rows, unless such a job is already `queued`, `running` or `paused`; a rebuild in progress then starts over, because a change of `index.lexical` discards its progress row (STO-283); when `index.dense` turns on, the process that writes the switch runs the write step of 5.3 for each `active` or `building` space, after the switch commits, so one `embed` job covers the chunks wanting a vector and the marked ones; a `cpu-heavy` one asks with `origin = user_call` (or `escalation` when spec 06 asked) and `mode = eager` (TIR-007). When `index.dense` is off no `embed` job is written (5.3). |

| Job | Unit | Cost class |
|---|---|---|
| `embed` | A batch of `tiers.t1.embed_write_batch` chunks and indexable artifacts | `free`; `cpu-heavy` (TIR-061), from an estimate over the chunks wanting a vector and the marked chunks of its space within its bound, each chunk once (5.3, the write step) |
| `rebuild_keyword_index` (spec 02) | A batch of chunks | `free` |
| `prefix` | One document version | `paid`, `delegated`, or `cpu-heavy` with a local model (TIR-114) |
| `graph_update` | A batch of `tiers.t4.build_batch` chunks | `cpu-heavy` |
| `graph_rebuild` | A batch of chunks | `cpu-heavy` |
| `graph_communities` | The corpus graph | `cpu-heavy` |
| `extract` | One document version | `paid`, `delegated`, or `cpu-heavy` with a local model (TIR-202) |
| `entity_merge` | A batch of new entities | `free`; `paid` for adjudication |
| `community_reports` | One community | `paid`, `delegated`, or `cpu-heavy` with a local model |
| `fusion_calibrate` | The labelled set | `free` |
| `lazy_promotion` | One check | `free` |
| TIR-029 | `table_summary` and `figure_description` artifacts are indexed with index text = heading path of the grounding chunk's placement in the current version, then the artifact text. They are returned only as `artifact` candidates (`derived`, DAT-144). Their keyword rows and vectors are stored under index ids like a chunk's (STO-096, STO-108). |

### 2.6 Logging

| ID | Requirement |
|---|---|
| TIR-030 | Each retriever stage emits one MST-110 event with stage name (the retriever names of 2.2, plus `relevance_test`, `map`, `reduce`, `hop`), tier, switch, model and provider, tokens, cost, latency, candidates in and out, cache status, outcome and reason code. |
| TIR-031 | Each build job records per unit: chunks processed, reused, skipped, failed; model calls and tokens; time; and at the end coverage before and after. |

## 3. Section spans

Sections come from placement links (spec 03, section 11, step 10): a chunk with null `parent_chunk_id` heads a section; the section is that chunk plus every placement in the same version whose parent is it, in `ordinal` order. For a table, the parent is the table's first row-group chunk.

| ID | Requirement |
|---|---|
| TIR-035 | `section_span(chunk_id, version, level)` returns level 1, the innermost section; level 2, the contiguous run of placements whose heading path starts with the section's heading path minus its last entry; level 3, the whole version. Each span lists `chunk_ids`, character range and `tokens` (sum of `token_count`). |
| TIR-036 | `neighbour_span(chunk_id, version, n)` returns the chunk with up to `n` chunks before and after it through `prev` and `next` links, never crossing a section boundary. |

## 4. T0 Direct

**Builds** nothing beyond chunks (ING-200). **Size limit:** a corpus fits T0 when its indexed tokens, summed by the sizing tokenizer, are at most `tiers.t0.max_corpus_tokens` (200,000 `[LIT]`, research 01, section 1 item 7: a knowledge base under about 200,000 tokens can go in the prompt).

**Scan procedure.**
1. Tokenize the query as `unicode61` with `_` kept (STO-090), lowercase, and add identifier sub-tokens (STO-092).
2. For each indexed chunk in the allowed set, score BM25 (k1 1.2, b 0.75, as FTS5 fixes them `[LIT]`, research 04, section 7.1) over `heading`, `header` and `body` with the T1 field weights. Term statistics are computed once per index epoch and kept in memory.
3. Score each section as its best chunk, each document as its best section.
4. Walk sections best first. If the section's document has at most `tiers.t0.whole_document_max_tokens` tokens and is not yet included, take the whole document; otherwise take the section, or, when it exceeds the remaining budget, its best chunk with neighbours (TIR-036) cut to fit. Stop when `token_budget` is used.
5. If no chunk matched any term, abstain with reason `no_match`.

| ID | Requirement |
|---|---|
| TIR-040 | `scan` returns `section` and `document` candidates within `token_budget`, best first. When the whole corpus fits the budget it returns every document, best first, so spec 05 can put the corpus in the prompt (D-022). |
| TIR-041 | `t0_eligible(corpus)` returns true only when the corpus is within the size limit. A T0 corpus that grows beyond it still scans and carries notice `TIR_T0_OVER_LIMIT` with its size; spec 06 acts on it. |
| TIR-042 | `scan` reads only `chunks` and placements and writes nothing. Lazy and eager do not apply. Scan of a 200,000-token corpus completes in under 100 ms on the reference CPU `[CAL]`. |

## 5. T1 Hybrid

### 5.1 Keyword search

| ID | Requirement |
|---|---|
| TIR-050 | Field weights for `bm25(chunk_fts, heading, header, prefix, body, ident)` are `tiers.t1.field_weights`: heading 2.0 `[CAL]`, header 1.0 `[CAL]`, prefix 1.0 `[CAL]`, body 1.0, ident 0.5 `[LIT]`. The ident weight follows the measured identifier experiment, where original identifiers stay in the main column and the split column is weighted 0.5 against 1.0 (research 04, section 7.2). FTS5's per-column weights approximate field weighting; equivalence to BM25F is unverified (research 01, section 2.1). |
| TIR-051 | The query becomes an FTS5 expression of OR-joined, double-quoted terms (quotes inside a term doubled); a phrase the caller quoted stays a phrase; each identifier adds its sub-tokens restricted to `ident`. At most `tiers.t1.max_query_terms` (32 `[CAL]`) terms are kept, rarest first. No user-written query syntax is parsed into separate lexical and semantic parts (research 07, item 2). |
| TIR-052 | `lexical` returns the top `tiers.t1.lexical_k` (50 `[CAL]`) index entries (TIR-053) with score `bm25` (sign flipped so higher is better) and its rank. On a corpus of 37,000 chunks the median query takes at most 5 ms `[CAL]` on the reference CPU (measured under 1 ms `[LIT]`, research 04, section 7.2); at 1M chunks 50 ms or less `[CAL]` (STO section 19). |
| TIR-053 | The base lists (`lexical`, `dense`) search chunks and the `table_summary` and `figure_description` artifacts (TIR-029), which join them as `artifact` candidates; `lexical_k` and `dense_k` count both together. `entity`, `relation` and `community_report` artifacts are left out of the allowed set and are searched only by TIR-220 and 9.5. |

### 5.2 Dense search

| ID | Requirement |
|---|---|
| TIR-055 | `dense` searches the corpus's `active` space only (STO-101), over the index entries of TIR-053, with `search_dense(fingerprint, vector, tiers.t1.dense_k, allowed)`, `dense_k` 50 `[CAL]`. It uses the query vector from the request, or embeds the query with `kind = query` when none is given (MOD-014). Scores are the dot product of the L2-normalized query vector with float32 of the stored value, equal to cosine similarity up to float16 rounding, because stored vectors are L2-normalized (STO-100). |
| TIR-056 | Exact dense search over 1M vectors of 384 dimensions takes at most 200 ms median from a warm mapped file on the reference CPU `[CAL]` (measured 81 ms median `[LIT]`, research 04, section 6.2). Embedding one query with a static model takes at most 1 s median `[CAL]`; research 03, section 3.4 gives only an estimate ("well under a second"), not a measurement. |
| TIR-057 | When fewer than all indexed chunks have a vector, `dense` searches those that do, `coverage.dense` carries the share embedded (STO-105) and the result carries notice `TIR_DENSE_PARTIAL` once per session (MST-083, ING-253). |

### 5.3 The embed job (lazy backfill)

T1 lazy (default): keyword search is live at commit; the embed job backfills at background priority (D-022). T1 eager: `tiers.t1.embed_priority = normal` runs the job at ingestion priority.

1. Select chunks and indexable artifacts of the job's space (`fingerprint`, TIR-062) inside the job's `bound` (Bounded jobs, below): those wanting a vector (STO-105) whose `chunk_seq`, or `artifact_seq` for an artifact, is at most the bound's, and the chunks marked in that space with a `mark_seq` at most the bound's (`marked`, spec 02 section 5). Take at most `tiers.t1.embed_write_batch` (256 `[CAL]`) and at most the job's **allowance**, `bound.count` less the ids it has taken so far. Each batch's checkpoint detail lists the ids it took and those whose vector was refused, each refused id with the `max_mark_seq()` read in that transaction (STO-162), and the ids taken are counted from those details across every run of the job; an id taken again, because step 5 left it out, counts again. A chunk appears once in a batch, whether it wants a vector, is marked, or both. A chunk whose vector this job refused (STO-100) and that has not been marked since, or that the job's `skip` holds out, is not taken by it. Order: from M3, when `source_hits` is available (TIR-272), those of sources with recent query hits before others; then those wanting a vector before marked ones, as they are not dense-findable at all; then by index id. A marked chunk that is no longer indexed is not embedded, and its mark is deleted (`unmark`) in step 5's transaction. When the allowance is used up or the selection is empty, the job runs the write step below, passing as `skip` the entries of the ids it refused and of its own `skip`, less every id that is no longer held out, then finishes `succeeded`. A crash between the two repeats the write step, which writes no second job while the first is `queued` or `paused`.
2. Build index text and its hash per chunk. Within the batch, chunks with the same hash share one embedding.
3. For each hash call `find_vector(fingerprint, hash)` (STO-102); on a hit, `copy_vector` and skip the model.
4. Embed the rest with `kind = document` in model batches of 32 (16 for torch) `[CAL]`, the settings of the benchmark (research 03, section 3.4; MOD-193), truncating as MOD-154 requires.
5. In one transaction write the rows (with `index_text_sha256` and `truncated`), the checkpoint and the epoch raise (STO-104). Each row written, embedded or copied (step 3), and each vector refused as unstorable (STO-100), deletes the chunk's mark in the space in that transaction (STO-102, STO-109). Before writing, the transaction rebuilds each batch chunk's index-text hash from the rows it reads (TIR-027) and leaves out a chunk whose hash differs from the one embedded: the change that made it differ marked it (TIR-063), so the mark stays and a later batch, within the same bound because the mark keeps its `mark_seq`, embeds the new text. That can happen only when another job of the corpus runs beside this one (`data.worker.max_running_jobs` above 1, STO-161). Then append to the vector file (STO-111).

**Re-embed marks.** A chunk whose index text changes while it stays indexed keeps its vector, which goes on serving (STO-109), and gets one durable mark in each space of the corpus (`reembed_marks`, spec 02 section 5), written in the transaction that makes the change (TIR-063). An `embed` job of the space selects marked chunks inside its bound with the wanting ones (step 1) and deletes each mark when it replaces or refuses that chunk's vector (step 5). Marks are not job parameters: a cancelled or failed `embed` job leaves the marks it did not reach for the next `embed` job of the space.

**Bounded jobs.** An `embed` job does only the work it was classed and, when needed, consented for (master 6.3, D-092, OPS-032; CH-056, CH-057). Its parameters hold `fingerprint`, `skip` and `bound`. `skip`, usually empty, lists pairs of an index id whose vector an earlier `embed` job refused (STO-100) and the `max_mark_seq()` read in the transaction that refused it; an id is **held out** by `skip` while it has an entry there and no mark in the space above that entry's `mark_seq`, so an id whose index text changed after the refusal, which marks it again (TIR-063), is taken and counted again (CH-058). `bound` is the object `{chunk_seq, artifact_seq, mark_seq, count}` read in one read transaction when the job was written (the write step, step 1): the chunks repository's `max_chunk_seq()` (spec 02 section 18), `corpus_meta.artifact_seq_high`, `max_mark_seq()`, and the count of distinct index ids within those three, not held out by `skip`, that want a vector or are marked in the space, on which its estimate rests. Index ids and `mark_seq` only grow (STO-108, spec 02 section 5), so later chunks and later marks fall outside the bound. The job takes at most `count` index ids in all (step 1), so it calls the model for at most `count` ids, whatever else comes to want a vector inside the bound after it was written (a chunk indexed again under its old `chunk_seq`, DAT-012, or one whose vector was orphaned while `index.dense` was off). Such work, and the work outside the bound, waits for the next job, which the write step classes, estimates and asks consent for on its own. Work another job does first only shrinks a job's set. With `data.worker.max_running_jobs` above 1, two `embed` jobs of a space can run at once over overlapping bounds. That is safe: a chunk one of them embeds leaves the other's selection, step 5's hash check keeps a vector of stale text out, neither does more than its own bound, and when both embed one chunk the later `add` replaces the earlier row (STO-109).

**The write step.** Every `embed` job is written by this step (CH-056). It runs only while `index.dense` is on, for each space whose `state` is `active` or `building`, at these points: at the end of an ingestion run (ING-251); from M4, at the end of a `prefix` job that marked chunks (TIR-125); in an `embed` job whose allowance is used up or whose selection is empty (step 1 above), with that job's `skip`; and when `index.dense` is turned on (TIR-028), in the process that writes the setting. Only the step run by an `embed` job passes a `skip`: the ids it holds out are left out of the count and of the new job's selection, so a vector that is always refused (STO-100) starts no chain of jobs; an id marked again after its refusal is taken by the next job of the chain, and the next step run by any other caller retries them all (STO-109). A cancelled or failed `embed` job, a denied consent, a restore and an import write none; the next ingestion run's step does, and until then `status` and `corpus_info` show the wanting and marked counts (STO-105, ING-253).

1. **Read.** If an `embed` job of the space is `queued` or `paused` and has no `cancel` pending, write nothing: it is present. A `running` job is not counted, since its bound cannot take newer work. Otherwise read, in one read transaction, the bound's three limits and `count`, the distinct index ids within them, not held out by `skip`, that want a vector or are marked in the space, each id once, so the estimate is the count of exactly that bound. With a count of 0, write nothing. Fix the new job's `job_id` (STO-160).
2. **Estimate.** The count times the space's stored time per chunk (MOD-064, through MOD-066's `estimate`); with no stored timing, MOD-066's estimate, with its `basis` shown. The class is `free` when the estimate is at most 5 minutes `[CAL]`, otherwise `cpu-heavy` (TIR-061).
3. **Consent.** A `cpu-heavy` job calls `request_consent` before it is written (TIR-007, D-092), outside any transaction, naming the `job_id`, with the estimate and the `origin` and `mode` of TIR-007's table. A request made by a job handler (the end of an ingestion run, of a `prefix` job or of an `embed` job) has no elicitation channel and takes step 7 (MST-133); a request from a tool call, when `index.dense` is turned on, may be answered by elicitation (step 6). `request_consent` records any approval and writes no job (spec 13, section 4, step 7). The answer is `approved_told` (an estimate within `budgets.consent.cpu_heavy_ask_minutes`), `approved` (a person accepted by elicitation), `pending` with an `approval_id`, or `refused`; on `refused` nothing is written and the work waits.
4. **Write.** One write transaction, fenced when the caller is the lease holder, checks step 1's presence again and writes the job through `enqueue_in` (STO-160) with `fingerprint`, `bound`, `skip`, the class, the estimate, the priority of TIR-028 and the `job_id`. A `free` job, an `approved_told` one and an `approved` one are `queued`, with the answer's `consent_ref` when it has one. A `pending` one is written with `needs_consent`, `wait_for = 'cost'` and the `approval_id`. The caller's run report or result carries the notice `TIR_EMBED_QUEUED` for `approved_told`, with the estimate, its `basis` and the hint that `job_cancel` with `pause` defers the job (OPS-035, MST-014), or `OPS_APPROVAL_PENDING` with the `approval_id` and the estimate for `pending`. A run resumed after a crash repeats the step and writes no second job while the first is `queued` or `paused`; with `data.worker.max_running_jobs` above 1 the first may already be `running`, and the repeat then writes a second, bounded job, which is safe (Bounded jobs).
5. **Present after all.** When step 4's check finds a job present, it writes none, and the caller sets a pending request of step 3 `failed` with `job_gone` (OPS-089, STO-032). A caller that stops between steps 3 and 4 leaves a pending request whose job does not exist; acting on it ends it `failed` with `job_gone` (OPS-089), and the next write step asks again, beside that request.
6. **Decided in between.** After step 4 commits a `pending` job, the caller reads its request once more. A person may have decided it between steps 3 and 4, when its job did not exist yet. If it was denied, the caller cancels the job (`settle_consent` with `denied`, STO-160; D-058). If it is no longer `pending` for another reason (an approval that found no job ended it `failed` with `job_gone`, OPS-089), the caller clears the job's `approval_id` (`settle_consent` with `cleared`), and the job waits as after an expiry: `resume` asks again (OPS-017, OPS-089 table; CH-057).

| ID | Requirement |
|---|---|
| TIR-060 | Embedding reuse: a chunk whose index-text hash already has a vector for the fingerprint in the corpus, orphans included, gets a copy and no model call (STO-102, STO-103). A test moves a file and checks that no chunk of it is embedded again. |
| TIR-061 | The job's cost class is `free`, or `cpu-heavy` when its estimate exceeds 5 minutes `[CAL]` (ING-251), and a `cpu-heavy` job starts only through TIR-007. The estimate counts the distinct chunks and artifacts within the job's bound, not held out by its `skip`, that want a vector or are marked in its space, each once, times the space's stored time per chunk (MOD-064, through MOD-066's `estimate`); with no stored timing it is MOD-066's estimate with its `basis` shown (5.3, the write step, step 2). The job takes at most `bound.count` index ids, the count its estimate rests on, and none outside its bound, so its class, estimate and any consent cover what it does (5.3, Bounded jobs; OPS-032; CH-057). A `cpu-heavy` job written `queued` after `approved_told` adds the notice `TIR_EMBED_QUEUED` to the run report or result of its writer, with the estimate, its `basis` and the `pause` hint; one written `paused` adds `OPS_APPROVAL_PENDING` with the `approval_id` (5.3, the write step, step 4). It yields to ingestion (STO-165). |
| TIR-062 | The job takes a `fingerprint` parameter, which is the corpus's assigned embedder from M1, so the same job fills a `building` space for an embedder switch or backfill (MOD-152 step 3, D-033) at background priority from M3. Queries use only the `active` space meanwhile. |
| TIR-063 | When an indexed chunk's index text changes (its `index_header` changed by a commit or reprocess, or a context prefix became or left `valid`, 2.4), the transaction that makes the change, or for a prefix accepted from a work item the holder's follow-on step (TIR-125), passes the chunk to `index_changes` in `changed`, which marks it for re-embedding and lists it in `IndexDelta.reembed` (TIR-025); a vector whose `index_text_sha256` differs is stale (2.4). **Durability.** The mark is a `reembed_marks` row for each space of the corpus, whatever its `state` (spec 02 section 5, Re-embed marks; a `retired` space keeps its marks for a rollback or `reopen_space`, STO-124), written in that same transaction, so no window remains between the change and its record (CH-045). A chunk already marked keeps its one mark. With no space yet (no embedder assigned) nothing is marked: the chunk has no vector and wants one (STO-105). **Consumption.** An `embed` job of the space re-embeds the marked chunks within its bound with the wanting ones, each chunk once (5.3, step 1), reusing vectors by hash as usual (TIR-060), and deletes each mark in the transaction that replaces the vector (STO-109; 5.3, step 5); the write step of 5.3 writes that job at the end of the run when none is `queued` or `paused`. A cancelled or failed `embed` job leaves the marks it did not reach, and the next `embed` job of the space takes them up. The old vector keeps serving until it is replaced (STO-109), so the chunk stays dense-findable meanwhile, with one exception: when the model's new vector for it is refused as unstorable (STO-100), the chunk's row in that space is orphaned and its mark deleted in the same call, so the chunk is not dense-findable in that space until it is embedded again; it is then counted as wanting a vector (STO-105), the next embed run retries it, and keyword search still finds it. With `index.dense` off nothing is marked and the chunk's vectors are orphaned instead (TIR-025). Tests: a change to a kept chunk's header in a new version makes a keyword search find it by the new header and not the old one, puts it in `reembed` with no `embed` named for it, leaves its old vector not orphaned and writes its mark, which commits with the version and is absent when the document transaction rolls back; a second change to the same chunk before it is re-embedded leaves one mark; with no embedder assigned the change marks nothing; a process killed after the commit and before the end of its run leaves the mark, and the next `embed` job of the space re-embeds the chunk from its new index text, after which the chunk's vector has the new hash and the mark is gone; an `embed` job cancelled before it reaches a marked chunk leaves the mark, and the next `embed` job re-embeds the chunk; at the end of a run whose wanting chunks alone would be estimated at most 5 minutes by the stored timing, wanting plus marked chunks estimated at most 5 minutes give a `free`, `queued` end-of-run job, and estimated between 5 and 30 minutes (the default of `budgets.consent.cpu_heavy_ask_minutes`) a `cpu-heavy`, `queued` job with its estimate and `TIR_EMBED_QUEUED` in the run report, and estimated over 30 minutes, on a host without elicitation, a `cpu-heavy` job `paused` with `pause_reason = consent`, `wait_for = cost` and the `approval_id` of a pending approval of kind `consent`, whose approval with `retrellys approve` makes it `queued` and whose denial cancels it with its marks kept (D-058, CH-055); a chunk both wanting a vector and marked is counted once in the estimate and embedded once; no end-of-run job is written while an `embed` job of the space is `queued` or `paused`, and one is written while the only `embed` job is `running` or has a `cancel` pending; a job made pending whose write step's re-check finds a job present writes none and leaves its request `failed` with `job_gone`; chunks committed and marks written after a job was written are not embedded by it, which writes the next job for them when its selection is empty and then finishes `succeeded` with them still wanting or marked (CH-056); a `free` job written for N chunks, after which N + M chunks inside its bound come to want a vector (indexed again under their old `chunk_seq`, with `data.vectors.reuse_grace_hours = 0`), calls the model for at most N ids and writes a next job whose estimate counts the rest (CH-057); with a model fake that always returns a non-finite vector for one chunk, the job calls the model for that chunk once, finishes `succeeded` with it wanting a vector, and writes no next job when nothing else remains, and with one later chunk outside its bound it writes exactly one next job, whose `skip` lists the refused chunk and which does not take it, while the next ingestion run's write step counts it again; a refused chunk whose index text changes while such a chain runs is taken and re-embedded by the next job of the chain (CH-058); the write step run by an `embed` job, or by an ingestion run, on a host that supports elicitation, records a pending approval and never elicits; a request approved after step 3 and before step 4 commits leaves the job `paused` with no `approval_id`, and `resume` asks again, while a request denied there leaves the job `cancelled`; with `data.worker.max_running_jobs = 2` and two `embed` jobs of one space running at once over overlapping bounds, every chunk ends with one live vector of its current index text and no mark, and neither job embeds a chunk outside its own bound; with `index.dense` off the same change marks nothing and orphans the chunk's vectors in every space, the end of the run writes no `embed` job, and after dense is turned on again the write step writes one job, under which the chunk counts as wanting a vector and gets one built from its new index text. |

### 5.4 Fusion

Evidence: RRF is the robust zero-configuration default; convex combination outperforms RRF in and out of domain, is insensitive to the normalization choice and needs only tens of labelled queries to tune its one weight (research 01, section 2.2, citing Bruch et al.).

| ID | Requirement |
|---|---|
| TIR-070 | `rrf`: score = sum over lists of `w / (k + rank)`, ranks from 1, `k` = `tiers.t1.rrf_k` (60 `[CAL]`: the conventional value, fixed in a 2009 pilot and not tuned, known to research 01, section 2.2 only from a secondary blog source), list weights `tiers.t1.rrf_weights` (1.0 each `[CAL]`). A candidate absent from a list gets nothing from it. |
| TIR-071 | `convex`: each list's scores are min-max normalized over that list; score = `alpha * dense + (1 - alpha) * lexical`, a missing score counting as 0. `alpha` is the calibrated value of TIR-072. |
| TIR-072 | `fusion_calibrate` (`free`) runs when the corpus has at least `tiers.t1.convex_min_labels` (20 `[CAL]`) labelled queries (golden queries and feedback, spec 14). It grid-searches `alpha` from 0 to 1 in steps of `tiers.t1.alpha_step` (0.05 `[CAL]`), keeps the value with the best nDCG@10, and records it with the calibration set hash, embedding fingerprint, the RRF score on the same set and the date. It calibrates on half the labelled queries, chosen by a hash of each query's identifier, and also records nDCG@10 for `convex` and `rrf` on the other half, which is the figure spec 06 compares (ESC-075). |
| TIR-073 | With `retrieve.fusion = convex` and no valid calibration (none yet, or the embedding fingerprint changed), `hybrid` uses `rrf` and adds notice `TIR_FUSION_UNCALIBRATED`. Which value the switch holds is set by the user or spec 06. |
| TIR-074 | `hybrid` returns the top `tiers.t1.fused_k` (50 `[CAL]`) with `bm25`, `dense` and `fused` scores and each list's rank. With only one list available it returns that list. |

### 5.5 Parent expansion

| ID | Requirement |
|---|---|
| TIR-080 | With `retrieve.parent_expansion` on, `expand` turns chunk candidates into spans: when at least `tiers.t1.merge_min_siblings` (2 `[CAL]`) candidates share a level-1 section and the section is at most `tiers.t1.section_max_tokens` (1,500 `[CAL]`), they become one `section` candidate scored as its best member; a lone chunk becomes a neighbour span (TIR-036, `n` = `tiers.t1.neighbour_window`, 1 `[CAL]`) when budget allows. Evidence for merging is thin (research 01, section 2.4), hence `[CAL]`. |
| TIR-081 | Spec 05's `expand` tool calls `section_span` with levels 1 to 3 on request; spans respect `token_budget`, cutting at chunk boundaries. |

## 6. T2 Precision

T2 builds nothing (no lazy or eager variant).

### 6.1 Reranking

| ID | Requirement |
|---|---|
| TIR-090 | `rerank(query, candidates, n)` scores the first `n` candidates of any pool with the `rerank` role, passing each candidate's index text (a span's chunks joined), cut to the model's input limit. `n` is `tiers.t2.rerank_n` by hardware profile: `cpu` 20 `[LIT]` (research 03, section 5.3: top 20; the CPU default jina-reranker-v1-tiny-en took 2.7 s for 50 pairs, about 1.1 s for 20 by extrapolation, and ms-marco-MiniLM-L-6-v2 about 0.75 s for 20, section 5.2), `gpu-small` 50, `gpu-large` 100, `apple` 50 `[CAL]`. |
| TIR-091 | Reranked candidates are ordered by rerank score; candidates beyond `n` follow in their prior order with `rerank` absent. Scores are recorded raw and as a sigmoid probability. |
| TIR-092 | Reranking stops at `tiers.t2.rerank_time_budget_ms` (2,000 `[CAL]`): scored candidates keep their scores, the rest are marked `rerank_skipped`, and notice `TIR_RERANK_PARTIAL` says so. |
| TIR-093 | The stage is stateless and applies to any pool, so spec 05 can rerank candidates of several corpora together on one scale (D-032). |
| TIR-094 | `Budget.max_ms` bounds a retriever's query-time work. When it is spent the retriever starts no further step, returns what it has, and adds notice `TIR_TIME_BUDGET` and a `deeper` entry with reason `time`. The rerank limit of TIR-092 applies as well; the smaller of the two wins. |

### 6.2 Multi-phrasing

| ID | Requirement |
|---|---|
| TIR-100 | `multi_phrasing` runs `hybrid` for the query and each phrasing (at most `tiers.t2.max_phrasings`, 4 `[CAL]`) and fuses the lists by RRF with weight `tiers.t2.original_weight` (2.0 `[CAL]`) for the original and 1.0 for each phrasing. It does not rerank: the one rerank of the pool is spec 05's joint rerank, scored against the original query (QRY-056, D-032). The original is weighted up because generated phrasings can stray off topic (research 01, section 2.5). |
| TIR-101 | Phrasings come from the request. When none are given and the budget allows an LLM call, the `query_assist` role writes `tiers.t2.llm_phrasings` (3 `[CAL]`) phrasings in one call; otherwise the retriever runs the original only. |

### 6.3 Scores for weak-result signals

| ID | Requirement |
|---|---|
| TIR-105 | `RetrievalStats` carries, per corpus and query, these fields (null when the list is absent or too short): `bm25_top`, `bm25_second`; `dense_top`, `dense_second` (cosine); `dense_spread` (standard deviation of the 10 highest dense cosines, spec 05 section 7.1); `lex_dense_overlap` (chunks in both top-10 lists divided by the length of the shorter of the two lists, at most 10; null when either list is empty); `fused_top`, `fused_second`; `rerank_top`, `rerank_second` (probabilities) and `rerank_top5_mean`; `lexical_count`, `dense_count`, `fused_count`; `dense_coverage`. The lexical, dense and fused fields are delivered in M1 and the rerank fields in M2. The fields are always computed, whatever `query.weak_result_signals` is (QRY-071). Spec 05 turns them into weak-result signals and confidence; this file sets no thresholds on them. No retriever fills the rerank fields: spec 05 computes them from the joint rerank (QRY-077). |

## 7. T3 Contextual

### 7.1 Context-prefix contract

| Item | Contract |
|---|---|
| Inputs | The chunk's `text` and heading path; the document title; the document's extracted text when it is at most `tiers.t3.doc_context_max_tokens` (8,000 `[CAL]`, the document size in the published cost example, research 01, section 2.4), otherwise the outline of headings plus the chunk's level-2 span cut to that size |
| Instructions | Write one short plain-text paragraph that situates the chunk in the document for search: what it is about, which part of the document, names it refers to. Do not answer questions, add facts, or copy the chunk |
| Output | `prefix`: one paragraph, at most `tiers.t3.prefix_max_tokens` (100 `[LIT]`, research 01, section 2.4: 50 to 100 tokens), no markup |
| Stored as | Artifact kind `context_prefix`, generator `llm`; `support` link to the chunk; `context` links to every other chunk shown (DAT-141) |
| Afterwards | The lease holder replaces the chunk's keyword row and marks the chunk for re-embedding in each space (STO-093, TIR-063, TIR-125): in the transaction that writes the prefix when the holder writes it, and in the owning `prefix` job's follow-on step after an acceptance from a work item, never in the accepting transaction (STO-053, STO-169) |

| ID | Requirement |
|---|---|
| TIR-110 | Every prefix, whatever the provider, is validated by the checks of MOD-024 (which spec 09 applies to `work_submit`) and by the length and markup rules of 7.1: non-empty, within length, no more of the chunk text reproduced than the MOD-024 limit, no markup. A failure is retried once with the reason, then dead-lettered (MST-042); the chunk keeps an empty prefix. |
| TIR-111 | A prefix is used in index text only while its artifact is `valid`. |
| TIR-112 | API path: chunks of one document are sent consecutively with the document as a cached prefix block when at least two chunks share it (MOD-012); eager runs use the Batch API (MOD-194). For 10,000 chunks with a 5,000-token cached document on Haiku 5.5, the estimate function returns $2.76 synchronous and $1.38 with Batch, each within 5% `[CAL]` (research 03, section 7.3 derives these figures from list prices `[LIT]`). |
| TIR-113 | Host-delegated path: one work item per chunk (section 10), items of one document issued together. Results are accepted only after validation (MOD-024, TIR-110). |
| TIR-114 | The `prefix` job's unit is one document version; its estimate (MOD-222, MOD-223) is shown before it runs; its cost class is `paid` or `delegated`, or `cpu-heavy` when the `prefix` role is a local model (MST-014, spec 06 section 4). |

### 7.2 Lazy and eager

Region-hit rule (shared with T5): a source **is hit** by a query when one of its chunks was among the evidence returned for the corpus. Counts come from the query log through spec 14 (TIR-272).

| ID | Requirement |
|---|---|
| TIR-120 | Lazy (default, D-022): the `lazy_promotion` job (`free`, every `tiers.lazy.check_minutes`, 60 `[CAL]`, while a lazy switch is on and queries were logged) selects sources hit by at least `tiers.lazy.promote_min_queries` (3 `[CAL]`) distinct queries within `tiers.lazy.window_days` (30 `[CAL]`) whose chunks lack a valid prefix, and enqueues a `prefix` job for them through `request_consent` with `origin = lazy_promotion`, `mode = lazy` (TIR-007), at most `tiers.lazy.max_chunks_per_day` (2,000 `[CAL]`) chunks per day. |
| TIR-121 | A lazy job runs without asking only when `request_consent` answers `approved` through a standing budget for the corpus (OPS-037). Otherwise the request answers `pending`: the job is enqueued `paused` for consent (STO-160, OPS-030) with its estimate and the notice `TIR_LAZY_WORK_PENDING`. |
| TIR-122 | Eager: `enrich.context_prefix = eager` enqueues one `prefix` job over every chunk without a valid prefix through `request_consent` with `mode = eager` (TIR-007), which shows the estimate and asks every time (OPS-038); ingestion then names `prefix` for added chunks (TIR-026) with `origin = ingestion_handoff`, which a standing budget may cover (OPS-037, D-098). |
| TIR-123 | Staleness: a prefix is tombstoned when its own chunk is lost and becomes `stale` when a context chunk is lost (spec 01, section 9, step 6), which happens whenever the document changes. A stale or tombstoned prefix leaves index text at once (TIR-111; its keyword row by TIR-125) and is regenerated by the same lazy or eager rule, through `request_consent` with `origin = regeneration` (TIR-007); regeneration creates a new artifact (DAT-165). |
| TIR-124 | Switching `enrich.context_prefix` off removes prefixes from index text (keyword rows replaced, re-embed queued) and keeps the artifacts; switching it on again restores them without model calls. |
| TIR-125 | A prefix's change of status reaches its chunk's keyword row through a write of the lease holder. When a `context_prefix` becomes `valid` (written, or regenerated under DAT-165, including one that replaces an older prefix) or leaves `valid` (staled or tombstoned by propagation, TIR-123, or tombstoned because a regenerated prefix replaces it), and its support chunk stays indexed, a transaction of the holder passes the chunk to `index_changes` in `changed` (2.5): the keyword row is rewritten with the prefix line of the now-valid prefix, or without one, and the chunk is marked for re-embedding (TIR-063). **Which transaction.** (a) A change the holder makes itself, in propagation (spec 01, section 9, step 6) or in its `prefix` job from an API result, passes the chunk in that same transaction; a prefix the holder writes tombstones the prefix it replaces (DAT-165) in that same transaction, so only case (b) can leave a chunk with more than one `valid` prefix. (b) A prefix accepted from a host-delegated work item (TIR-113) is written by the accepting transaction, which any process may run and which writes only what STO-169 lists: the artifact, its links, the item state and the epoch raise (a `context_prefix` has no keyword row of its own, STO-096). Accepting a prefix does not widen STO-053. The keyword-row rewrite, the re-embed mark and the tombstoning of the prefix the accepted one replaces are the follow-on step of the owning `prefix` job (MOD-020), which the holder runs after the acceptance as a fenced unit (STO-162, STO-197). **How the holder learns of it.** The acceptance leaves the item `accepted` (STO-169), and that state is the mark. At each of its units the owning job takes its `accepted` items whose follow-on step has no checkpoint yet (unit key `follow:<item_id>`), applies them in that unit's transaction, which also marks their chunks for re-embedding (TIR-063), and at its end runs the write step of 5.3, which writes an `embed` job when none is `queued` or `paused`; it does not succeed while such an item remains, but a cancel (STO-164) or a failure, including the crash limit (STO-166), still ends it (what then becomes of such items is open point 14). Until the follow-on step nothing rewrites the chunk's keyword row or marks its vector for the accepted prefix; only a keyword rebuild unit (STO-283) or the embed job that builds the chunk's index text meanwhile uses the prefixes then `valid`. A chunk then holding more than one `valid` prefix (the accepted one and the one it replaces) has its index text built from the one with the earliest `generated_at`, then the lowest `artifact_id` (TIR-027). Either way the follow-on step's rewrite leaves the row matching the prefix that stays `valid`. A test gives a chunk a valid prefix and checks that the prefix's words find it; commits a version that drops the prefix's context chunk and checks that they no longer find it and that the chunk is in `reembed`; then regenerates the prefix and checks that the new prefix's words find it. A second test accepts a delegated prefix in a process that is not the holder and checks that the accepting transaction leaves the chunk's keyword row unchanged and marks nothing for re-embedding, and that after the holder's next unit of the owning job the prefix's words find the chunk and the chunk is in `reembed`. First implemented in M4, the first milestone that writes prefixes; M1's `changed` mechanism (TIR-025) is what it uses. |

### 7.3 Iterative retrieval (`query.iterative`)

Up to `tiers.t3.hop_budget` (2 `[CAL]`) hops after the first retrieval.

1. Take the top 3 `[CAL]` candidates of the previous round.
2. **Bridge terms** (LLM-free): entities linked to those chunks in the entity graph if it exists, else their highest-IDF terms; drop terms already in the query; keep `tiers.t3.hop_bridge_terms` (5 `[CAL]`).
3. Next query: the original query plus the bridge terms. With an LLM budget and the `query_assist` role assigned, the model is instead given the question and the top passages and returns either `enough` or one next query.
4. Run the base pipeline for it; fuse the hop's list into the running list by RRF with weight `tiers.t3.hop_decay` (0.5 `[CAL]`) raised to the hop number.
5. Stop when the hop adds no new candidate to the top 10, the model returns `enough`, or the hop or cost budget is spent.

| ID | Requirement |
|---|---|
| TIR-130 | `iterative` returns the fused list with each candidate's first hop and hop scores; in LLM-free mode its cost class is `free`. |
| TIR-131 | Hop budgets are `[CAL]`: iteration lifted retrieval on one benchmark and not another (research 01, section 2.5, IRCoT in the Han et al. study). Spec 06 measures its contribution per corpus. |

## 8. T4 Associative

### 8.1 Entities and the graph

| Item | Rule |
|---|---|
| Sentences | Split each chunk's `text` with the `ner` model's sentence segmentation, else with the splitter named by `ingest.chunk.sentence_splitter` (spec 03, section 11, step 6); the splitter's name and version are part of `graph_fp` (TIR-154) |
| Recognition | `ner` role (spec 09: spaCy `en_core_web_lg` by default) on chunk `text` only, never on index text or prefixes. Kept types: `tiers.t4.entity_types` (default `PERSON`, `ORG`, `GPE`, `LOC`, `FAC`, `NORP`, `PRODUCT`, `EVENT`, `WORK_OF_ART`, `LAW`, `LANGUAGE` `[CAL]`); numeric and date types are dropped |
| Code identifiers | Ordinary entities of type `IDENT` (D-022): in code chunks, the parts of `symbol_path` and identifiers of at least `tiers.t4.ident_min_len` (3) characters; in prose chunks, back-quoted, snake_case and camelCase tokens. Identifiers in more than `tiers.t4.ident_max_df_share` (1% `[CAL]`) of chunks are dropped. No symbol, call or import graph (D-006) |
| Normalization | NFKC, case-fold, collapse whitespace, strip a leading article, a trailing possessive and surrounding punctuation; `entity_id` per master spec section 5 from the normalized name and type |
| Alias merging (no LLM) | Same type and either: acronym of a multi-word name within one document (`World Health Organization`, `WHO`); or Jaro-Winkler similarity (standard definition, prefix scale 0.1 and prefix length at most 4, implemented in this project with no dependency) at least `tiers.t4.alias_jw` (0.95 `[CAL]`) for names of 6 or more characters. Stored as `same_as` edges to the most-mentioned member; the projection collapses each group to one node. Reversible: no node is deleted |

**Graph tables** (spec 02 defines them; this file defines their meaning).

| `node_kind` | `ref` | `body_json` |
|---|---|---|
| `passage` | `chunk_seq` | `graph_fp` |
| `sentence` | `chunk_seq:ordinal` (text, so each sentence has its own key) | `ordinal`, `char_start`, `char_end` within the chunk text |
| `entity` | `entity_id` | `name` (most frequent surface form), `type`, `sources` (`ner`, `ident`, `llm`), `merge_round` (T5) |
| `community` | community key (TIR-231) | `level`, `parent_key`, `size`, `label` (top member names, algorithmic), `resolution`, `detected_at` |

| `edge_kind` | `src` to `dst` | `weight` | `chunk_seq` / `artifact_id` |
|---|---|---|---|
| `has_sentence` | passage to sentence | 1 | the chunk / null |
| `mentions` | sentence to entity | mentions in the sentence | the chunk / null |
| `same_as` | entity to canonical entity | confidence 0 to 1 | null / null |
| `member_of` | entity to community | 1 | null / null |
| `child_of` | community to parent community | 1 | null / null |
| `relation` (M6) | entity to entity | strength / 10 (TIR-200) | the chunk / the `relation` artifact |

| ID | Requirement |
|---|---|
| TIR-140 | Graph tables hold identifiers, kinds, names, types, weights and offsets only. No LLM-written description, report or answer is stored in `graph_nodes` or `graph_edges` (MST-142); LLM text lives in artifacts referenced by `artifact_id`. |
| TIR-141 | Every edge derived from a chunk records its `chunk_seq`, so removing the chunk removes its passage and sentence nodes and their edges in the propagation transaction (DAT-072). An entity left with no `mentions` edge is deleted by the next `graph_update`. |
| TIR-142 | Every transaction that changes graph tables raises the corpus's graph generation (STO-154) and the index epoch. |

### 8.2 Build and incremental update

| ID | Requirement |
|---|---|
| TIR-150 | `graph_update` processes indexed chunks with no passage node or a different `graph_fp`, in batches of `tiers.t4.build_batch` (512 `[CAL]`) chunks per transaction: sentences, recognition, identifiers, normalization, node and edge upserts (a passage keyed by `chunk_seq`, a sentence by `chunk_seq:ordinal`, an entity by `entity_id`), checkpoint. It then runs alias merging for entities added in the run. |
| TIR-151 | Cost class `cpu-heavy`. The estimate comes from the timing run's `words_per_s` (MOD-062). On the reference CPU `en_core_web_lg` processes at least 5,000 words/s `[CAL]` (measured 10,014 words/s `[LIT]`, research 03, section 9), so a 100,000-chunk corpus of 350-token chunks builds in at most 90 minutes `[CAL]` (about 44 minutes derived from the measurement). GLiNER is unmeasured; its estimate is labelled `unmeasured` (MOD-065). |
| TIR-152 | Lazy (default, D-022): when `graph.entities` turns `lazy`, one `graph_update` is enqueued at background priority. Afterwards ingestion enqueues nothing, and each `lazy_promotion` check (TIR-120; for this job it runs whether or not queries were logged) enqueues one `graph_update` when indexed chunks lack a current passage node and none is queued, through `request_consent` with `origin = lazy_promotion`, `mode = lazy` (TIR-007). Eager: ingestion names `graph_update` for added chunks (TIR-026) and the first build runs at normal priority. In both, retrieval uses the built part and reports `coverage.graph`. |
| TIR-153 | A `ner` model switch (MOD-157) changes `graph_fp`, so every passage is stale: a `graph_rebuild` job (`cpu-heavy`, estimate first) rebuilds chunk batches in place; the walk keeps serving with notice `TIR_GRAPH_REBUILDING` and its share done; communities are recomputed at the end. |
| TIR-154 | `graph_fp` is the SHA-256 of: the `ner` model fingerprint; the name and version of the sentence splitter that runs (spec 03, section 11 step 6: `builtin` while a chosen `pysbd` is not installed; CH-099); the entity rules version (an integer constant in the code, raised in any release that changes normalization, identifier or kept-type code); and the values of `tiers.t4.entity_types`, `tiers.t4.ident_min_len` and `tiers.t4.ident_max_df_share`. The table below lists every `tiers.*` key that changes what an asset holds, and what it marks stale (MST-121); a key not listed changes no stored asset. |

| Key | Marks stale | Then |
|---|---|---|
| `tiers.t4.entity_types`, `.ident_min_len`, `.ident_max_df_share` | All passages (`graph_fp`) | `graph_rebuild` (TIR-153) |
| `tiers.t4.alias_jw` | Alias groups | The next `graph_update` re-runs alias merging over all entities; no recognition |
| `tiers.t4.resolution_factor`, `.split_min_members`, `.max_levels` | Communities | The next `graph_communities` run (TIR-174) |
| `tiers.t5.merge.*` | Merge decisions | The next `entity_merge` unsets every `merge_round` and compares again; adjudication results come from the TIR-276 cache |
| `tiers.t3.*`, `tiers.t5.entity_types`, `.max_entities`, `.max_relations`, `.gleaning_rounds`, `.predicate_max_words` | Nothing | Apply to later queries or later generation only; an LLM-written artifact stays valid (TIR-020) |

### 8.3 Graph walk (`graph.walk`)

**Projection.** An undirected weighted sparse matrix (CSR, float32) over passage nodes and canonical entity nodes: passage-entity weight `(1 + ln mentions) * ln(N_passages / df)`; T5 adds relation edges (TIR-220). Entities in more than `tiers.t4.hub_max_df_share` (5% `[CAL]`) of passages are left out (hub damping, research 01, section 2.8).

**Seeds.**
1. Run `ner` and identifier extraction on the query; normalize.
2. Look up every query n-gram of up to `tiers.t4.seed_ngram_max` (4 `[CAL]`) tokens in the in-memory map of normalized entity names (alias groups collapsed).
3. Add `Seed`s from the request, including those from linked corpora (spec 07), matched the same way.
4. Add the top `tiers.t4.passage_seed_k` (5 `[CAL]`) passages of the base pipeline with weight `tiers.t4.passage_seed_weight` (0.05 `[CAL]`) times their fused score (as in HippoRAG 2, passages join phrase nodes as seeds).
5. Entity seed weight is its IDF, normalized to sum 1 with the passage seeds. No seed: abstain with reason `no_seed`.

| ID | Requirement |
|---|---|
| TIR-160 | Personalized PageRank by power iteration, damping `tiers.t4.ppr_damping` 0.85 `[CAL]`, tolerance `tiers.t4.ppr_tol` 1e-6 `[CAL]`, at most 50 `[CAL]` iterations, dangling mass returned to the seed vector. These are the settings of the research 04, section 8.4 benchmark (17 iterations to tolerance), not evidence that they are the best values. |
| TIR-161 | Seeds are found without an LLM. Graph queries are never generated by an LLM (research 07, item 8, design-around). |
| TIR-162 | `graph_walk` returns the top `tiers.t4.walk_k` (30 `[CAL]`) passages in the allowed set with score `ppr`, and in explain mode the seeds and the top bridging entities. |
| TIR-163 | At 1M nodes and 10M edges one walk takes at most 1.5 s median on the reference CPU `[CAL]` (measured 840 ms, 1.49 s at 30M edges `[LIT]`, research 04, section 8.4) and building the CSR from arrays at most 2 s `[CAL]` (measured 1.0 s, 3.6 s at 30M edges `[LIT]`); reading the edges from SQLite is extra and unmeasured. The projection peaks at no more than 400 MB `[CAL]` (measured 300 MB peak `[LIT]`; the steady 100 MB figure is an arithmetic estimate, research 04, section 8.5). |
| TIR-164 | The projection, the entity-name map and community membership are kept in process memory per corpus and rebuilt when the graph generation changes (TIR-275). |
| TIR-165 | Two read operations serve other specs from that in-memory view. `entity_names(corpus, limit)` returns the canonical entities of a corpus with name, type and mention count, most mentioned first; the link advisor uses it (spec 07). `entities_for(corpus, chunk_ids)` returns the canonical entities mentioned in the given chunks; spec 05 uses it to pass a linked group's entities as seeds to the other members (QRY-111). Both return nothing, with a reason, when the corpus has no graph. |

### 8.4 Communities (`graph.communities`)

| ID | Requirement |
|---|---|
| TIR-170 | Detection runs on the entity co-occurrence graph (canonical entities; weight = sentences in which both are mentioned), not on chunks `[LIT]` (research 04, section 8.3: run Leiden on an entity-level graph). |
| TIR-171 | Algorithm: Leiden with the Constant Potts Model through `graspologic-native` (MIT, `use_modularity = False`, fixed seed, one trial) `[LIT]` (research 04, sections 8.2, 8.3: 100,000 nodes and 996,000 edges in 15 s and 256 MB, measured on a planted-partition graph at resolution 0.01; the time at the density-based resolution of TIR-172 is unmeasured, so the time budget of TIR-174 governs). Fallback: NetworkX `leiden_communities` (BSD-3, CPM is its default), about ten times slower `[LIT]`, under the same time budget. `leidenalg`, `python-igraph` and `cdlib` (GPL or GPL-wrapping) are never bundled (research 07, item 11). |
| TIR-172 | Resolution = `tiers.t4.resolution_factor` (1.0 `[CAL]`) times the density of the graph being partitioned, `2E / (N (N - 1))` (D-022; in CPM the resolution is a density threshold, research 04, section 8.3). |
| TIR-173 | Hierarchy: level 0 partitions the whole graph; a community with more than `tiers.t4.split_min_members` (200 `[CAL]`) members is partitioned again at its own density, up to `tiers.t4.max_levels` (3 `[CAL]`). Community key per TIR-231, which is delivered with this milestone (M5). |
| TIR-174 | `graph_communities` (`cpu-heavy`) runs after a full build, meaning a `graph_update` run after which no indexed chunk lacks a current passage node; with a partial graph (a lazy build in progress or a pilot) it runs only when started by `build_subset` (TIR-271), on the built part. Afterwards it runs when entity nodes added or removed since the last run exceed `tiers.t4.recompute_change_share` (10% `[CAL]`). It stops at `tiers.t4.community_time_budget_s` (900 `[CAL]`), keeps the previous communities and adds notice `TIR_COMMUNITIES_TIMEOUT`. New communities replace old ones in one transaction. |
| TIR-175 | The partition step is a pure function `partition_communities(edges, seed, resolution_factor)`: it takes an entity co-occurrence edge list `(entity, entity, weight)`, a seed and a factor, and returns each entity's community per level with the sizes. It reads no database and calls no model. 8.4 uses it on the corpus graph; spec 06's `entity_structure` probe calls it on the sample graph with two seeds and computes `stability` from the two results. |

### 8.5 Budgeted community pass (`query.community_pass`)

For corpus-wide questions (as in LazyGraphRAG; research 01, section 2.8). Rated medium IP risk and kept by the owner (D-042).

1. **Sub-queries:** the `query_assist` role writes 3 to 5 sub-queries `[LIT]` (research 01, section 2.8); without an LLM, the query and its phrasings.
2. **Chunk ranking:** run the base pipeline per sub-query; fuse by RRF; keep `tiers.t4.pass_chunks` (100 `[CAL]`).
3. **Community ranking:** map each chunk to the finest communities of its entities; score a community as the sum of its best 3 `[CAL]` chunk scores.
4. **Relevance tests, best first:** pop the best community; test its best `tiers.t4.pass_chunks_per_community` (3 `[CAL]`) untested chunks, one `query_assist` call and one budget unit per chunk, each returning `relevant` true or false and a score 0 to 10. A community with a relevant chunk pushes its child communities with its score (deepening); after `tiers.t4.pass_zero_streak` (3 `[CAL]`) communities in a row without one at a level, that level stops expanding.
5. Stop when `tiers.t4.pass_test_budget` (50 `[CAL]`) tests or the cost budget are spent, or the queue is empty.
6. **Map:** relevant chunks (at most `tiers.t4.map_max_chunks`, 30 `[CAL]`), in batches of at most `tiers.t4.map_batch_tokens` (8,000 `[CAL]`) tokens, go to the `summarize` role, which returns points, each citing chunk ids and an exact quote.
7. **Reduce:** only in answer mode or on request, `summarize` merges and ranks the points.
8. **Cite or discard:** a point survives only if each cited chunk was in its input and each quote occurs in that chunk's `text` after whitespace normalization.

| ID | Requirement |
|---|---|
| TIR-180 | `community_pass` returns the relevant chunks as candidates (score `relevance`) and the surviving points as candidates of unit `point` with `derived_kind = community_point`, `text` the point's statement and `grounding` the cited spans (QRY-064 g). If no chunk is relevant or no point survives, it abstains with reason `none_relevant`. |
| TIR-181 | Before the first test it computes worst-case cost (all tests plus map calls) and refuses when that exceeds the request budget (TIR-005). Query-time steps use API or local providers only; host-delegated work is never awaited by a query (MOD-029). |
| TIR-182 | Results of relevance tests, map calls and sub-query generation are cached by exact input hash (TIR-276), never by query similarity (research 07, items 12, 16). |
| TIR-186 | `tiers.t4.relevance_gate`: `llm` (default, D-042) or `rerank`, which replaces step 4's tests with `rerank` probabilities at or above `tiers.t4.rerank_gate_prob` (0.5 `[CAL]`) and skips steps 6 and 7. This bar belongs to the gate; it is not spec 05's relevance bar (0.05, QRY-064 a), which filters the final list. `rerank` is also the degraded path (TIR-014, TIR-016) and the design-around research 07 (item 9) names. |
| TIR-187 | The pass runs only when the graph has communities; otherwise it is unavailable with reason `no_communities`. |

### 8.6 Diagnostics

| ID | Requirement |
|---|---|
| TIR-190 | After each `graph_update` and `graph_communities`, `graph_diagnostics(corpus)` records: nodes and edges per kind; mean entities per chunk; share of chunks with no entity; share of entities in two or more sources; largest connected component share; mention share held by the top 1% of entities; community count, size distribution and share of singletons. |
| TIR-191 | The graph is flagged degenerate, with notice `TIR_GRAPH_DEGENERATE` naming the flags, when: `sparse` (under `min_entities_per_chunk`, 0.5, or over `max_empty_chunk_share`, 50%, of chunks with none); `fragmented` (largest component under `min_largest_component_share`, 20%, of entities); `hub_dominated` (the top `hub_entity_share`, 1%, of entities hold over `hub_mention_share`, 50%, of mentions); `one_community` (largest level-0 community over `max_level0_share`, 50%, of entities); `all_singletons` (over `max_singleton_share`, 80%, of communities of size 1). The keys sit under `tiers.t4.diagnostics.`; all thresholds `[CAL]`. |
| TIR-192 | Diagnostics are measurements, never a prediction (master spec section 1.2). A test checks that the `graph_diagnostics` record holds only counts, shares and the flag list, and that the `TIR_GRAPH_DEGENERATE` message states measured values and contains no forecast wording (such as "will help" or "should improve"). |

## 9. T5 Knowledge graph

### 9.1 Extraction (`graph.llm_extraction`, `extract` role)

| Item | Contract |
|---|---|
| Inputs | Chunk `text`, heading path, document title, entity type list `tiers.t5.entity_types` (default `person`, `organization`, `location`, `product`, `event`, `concept`, `technology`, `document`, `identifier` `[CAL]`) |
| Entities | Up to `tiers.t5.max_entities` (20 `[CAL]`): `name`, `type` (from the list), `description` (at most 300 characters `[CAL]`, only what the chunk says), `evidence` (exact quote from the chunk) |
| Relations | Up to `tiers.t5.max_relations` (30 `[CAL]`): `source`, `target` (names from the entity list), `predicate` (at most `tiers.t5.predicate_max_words`, 5 `[CAL]`, words), `description` (at most 300 characters), `strength` (integer 1 to 10), `evidence` (exact quote) |
| Gleaning | Optional, `tiers.t5.gleaning_rounds` (0 `[CAL]`): the model is shown its output and asked for missed items, as in GraphRAG; each round is one more call |

| ID | Requirement |
|---|---|
| TIR-200 | Parsing follows MOD-195 (MST-042). Beyond shape, each entity and relation is checked separately: evidence occurs in the chunk text after whitespace normalization; the entity name occurs in the chunk or its evidence, case-insensitively; relation ends name listed entities; lengths within limits. Failing items are dropped and counted; the rest are accepted. |
| TIR-201 | Each accepted entity becomes or joins an `entity` node (`sources` gains `llm`), a `mentions` edge from the sentence holding its evidence, and an artifact of kind `entity` (text = description; `support` link to the chunk with the evidence span). Each relation becomes a `relation` edge with weight strength / 10 and an artifact of kind `relation` (text = source, predicate, target and description; `support` link with span). Several entities or relations come from one chunk and one generator, so each artifact carries an `item_key` in its `parameters`: the `entity_id` for an entity, and the SHA-256 of source `entity_id`, normalized predicate and target `entity_id` for a relation. `item_key` is part of the derivation of `artifact_id` (master spec section 5), so two items of one chunk never share an id (DAT-146, DAT-165). |
| TIR-202 | The `extract` job's unit is one document version. Estimate per MOD-222 with 900 input and 400 output tokens per chunk `[CAL]` until measured; cost class `paid` or `delegated`. |
| TIR-203 | Lazy (default): `lazy_promotion` applies the region-hit rule of TIR-120 to sources with chunks not yet extracted and enqueues `extract` for them through `request_consent` with `origin = lazy_promotion`, `mode = lazy` (TIR-007), under TIR-121. Eager: one job over every unextracted chunk through `request_consent` with `mode = eager` after the estimate, using the Batch API (MOD-194); ingestion then names `extract` for added chunks with `origin = ingestion_handoff`, which a standing budget may cover (OPS-037, D-098). Regeneration uses `origin = regeneration`. |
| TIR-204 | Index text of T5 artifacts (STO-096, STO-108): for `entity`, line 1 `name (type)` then the description; for `relation`, line 1 `source predicate target` then the description; the keyword fields are `heading` = line 1 and `body` = the rest, the others empty. When an artifact becomes `valid`, the accepting code calls `index_changes` with `artifacts_added` in the same transaction (TIR-025), which writes the keyword row; its vector is written by the `embed` job, which TIR-026 names (TIR-053 excludes these rows from the base lists). The row is removed when the artifact becomes `stale` or `tombstoned` (STO-096). |

### 9.2 Entity merging (`graph.entity_merging`)

1. **Blocking:** candidate pairs are new entities against all entities of a compatible type that share a name token present in under `block_token_df_share` (1%) of entity names, or an acronym key, or are among the `block_nearest_k` (5) nearest by cosine of the `embed` vectors of name plus description (at least `block_min_cosine`, 0.85). At most `block_max_pairs` (50) pairs per entity.
2. **Score:** Jaro-Winkler (as in 8.1) of normalized names, description cosine, Jaccard of neighbour entities.
3. **Decide:** merge when Jaro-Winkler is at least `accept_jw` (0.97) with equal types; reject when it is under `reject_jw` (0.6) and cosine under `reject_cosine` (0.7); otherwise adjudicate. All eight keys sit under `tiers.t5.merge.`, and all values are `[CAL]`.
4. **Adjudicate:** the `extract` role labels pairs in batches of `adjudicate_batch` (10 `[CAL]`, the eighth key), each `same`, `different` or `unsure`, from names, types and descriptions; only `same` merges. Without an LLM the middle band is not merged.
5. **Union-find** over merge decisions; the canonical member is the one with most mentions (ties: smallest `entity_id`). Stored as `same_as` edges.

| ID | Requirement |
|---|---|
| TIR-210 | Comparison is incremental and one-sided: each run compares only entities whose `merge_round` is unset against all others, then sets it. Pairs of already-compared entities are never compared again. |
| TIR-211 | When a merged entity loses all mentions, union-find is recomputed from the remaining `same_as` edges. Merging never deletes a node and never rewrites an artifact. |

### 9.3 Relation-aware walk

| ID | Requirement |
|---|---|
| TIR-220 | With T5 data the projection adds entity-entity edges weighted by the sum of relation strengths times `tiers.t5.relation_weight` (1.0 `[CAL]`). Seeds add the entities whose `entity` artifacts best match the query (keyword and dense over artifact index text, STO-108). The walk returns passages and, for the top relations between seed and reached entities, `relation` artifacts as `derived` candidates grounded in their chunk. |
| TIR-221 | When a query runs with `graph.llm_extraction` off on a corpus that holds T5 data (the T4 comparator of a T5 corpus, spec 06), the projection leaves out relation edges and entities whose only source is `llm`, so the walk is the one a T4 corpus would give. |

### 9.4 Community reports (`summaries.community_reports`, `summarize` role)

| Item | Contract |
|---|---|
| Inputs | Member names and types; their best `entity` descriptions and the `relation` artifacts inside the community; member-mentioning chunks ranked by mentions; for a parent community, valid child reports in place of members; total at most `tiers.t5.report_input_max_tokens` (8,000 `[CAL]`) |
| Output | `title`; `summary` (at most 150 words `[CAL]`); `findings`, each a `statement` with `citations` (chunk id and exact quote); `rating` 0 to 10 for importance |
| Stored as | Artifact kind `community_report`; `support` links to cited chunks with spans; `member` links to member `entity` artifacts; `context` links to other inputs; `parameters.community_key` |

| ID | Requirement |
|---|---|
| TIR-230 | Cite or discard: a finding without a valid citation (cited chunk in the input, quote found) is dropped; a report with no finding left is not stored and its community is marked `unreportable` for that generation. |
| TIR-231 | A community's **key** is the SHA-256 of its level and its sorted canonical member `entity_id`s. A report is found by key. The key is delivered in M5, with the `community` node (TIR-173); reports that use it are M6. |
| TIR-232 | Lazy (default): a report is written on first use by global search, within that query's budget (a query-time step, TIR-007), or else by a background `community_reports` job enqueued through `request_consent` with `origin = lazy_promotion`, `mode = lazy`, under TIR-121, the query listing the missing report under `deeper`. Eager: one job writes reports for every community through `request_consent` with `mode = eager` after the estimate, Batch API used. |
| TIR-233 | Reports are never edited. When membership changes the key changes and the old report is no longer found. When a member artifact changes, propagation stales the report (spec 01, section 9): it is not used as map input, and DAT-164 returns it only flagged `stale` when `query.stale_derived = flag`; the next use writes a new one and tombstones the old (DAT-165). |
| TIR-234 | Orphan collection: a report whose key is absent from the current communities for `tiers.t5.report_orphan_grace_days` (7 `[CAL]`) is tombstoned. Report artifacts and their links may be deleted at any time by `purge_summary_caches` (TIR-276); nothing depends on them. |
| TIR-235 | Index text of a `community_report` (STO-096, STO-108): line 1 the `title`, then the `summary` and the finding statements one per line; `heading` = line 1, `body` = the rest. The keyword row and vector follow TIR-204; these rows are searched only by 9.5 (TIR-053). |

### 9.5 Global search (`query.global_search`)

1. **Select:** candidate reports are those matching the query (keyword and dense over report index text) and those of communities of entities in the base results' top 10. Starting at level 0, the `query_assist` role rates each candidate 0 to 10; children of communities rated at least `tiers.t5.select_min_rating` (5 `[CAL]`) are rated next; at most `tiers.t5.global_max_reports` (30 `[CAL]`) are selected. Missing reports are written on the way within budget (TIR-232).
2. **Map:** per batch of reports up to `tiers.t5.map_batch_tokens` (8,000 `[CAL]`) tokens, `summarize` returns points with an importance 0 to 100, each citing findings of the reports given.
3. **Reduce:** points sorted by importance up to `tiers.t5.reduce_max_tokens` (8,000 `[CAL]`); in answer mode `summarize` merges them.
4. **Cite or discard:** a point survives only when it resolves, through the cited findings, to at least one valid chunk citation.

| ID | Requirement |
|---|---|
| TIR-240 | `global_search` returns surviving points as candidates of unit `point` with `derived_kind = global_point`, `text` the point's statement and `grounding` chunk spans (QRY-064 g), and the reports used as `artifact` candidates. With no surviving point it abstains (`none_relevant`): global search over summaries answered unanswerable questions correctly 19% of the time against 96% for plain retrieval, in the 8B-model result of Han et al. `[LIT]` (research 01, section 4.1). |
| TIR-241 | Report selection is driven by the query and the base results; it is not a three-way router choosing between local, community and global modes (research 07, items 10 and 13). `global_search` takes no mode or route parameter, and a test that fixes the query, phrasings and base results and varies every other request field gets the same selection. Spec 05 merges its candidates with the base results (MST-012). |

### 9.6 Follow-up sub-questions (`query.follow_ups`)

| ID | Requirement |
|---|---|
| TIR-245 | For a query spec 05 marks compound, the `query_assist` role reads the question and the top base results and writes at most `tiers.t5.follow_ups_max` (3 `[CAL]`) follow-up sub-questions (as in DRIFT). Each runs once through the base pipeline and `graph_walk`; results are fused by RRF with weight `tiers.t5.follow_up_weight` (0.5 `[CAL]`) and labelled `follow_ups`. |
| TIR-246 | No recursion: a follow-up's results never produce further follow-ups. |

## 10. Host-delegated work items (spec 09, section 4)

Spec 09 owns the protocol; this table owns content. Inputs carry `chunk_id` or `artifact_id` and `text_sha256` (MOD-024). Query-time steps are never delegated.

| Role | Item | Instructions | Output shape | Validation beyond MOD-024 |
|---|---|---|---|---|
| `prefix` | One chunk with the 7.1 inputs | 7.1 | `prefix` (string) | TIR-110 |
| `extract` | One chunk with the 9.1 inputs; or up to `tiers.t5.merge.adjudicate_batch` merge pairs | 9.1; or 9.2 step 4 | `entities`, `relations` as 9.1; or per pair `label` (`same`, `different`, `unsure`) | TIR-200; labels from the list only |
| `summarize` | One community with the 9.4 inputs | 9.4 | `title`, `summary`, `findings` (`statement`, `citations` of `chunk_id` and `quote`), `rating` | TIR-230 |

| ID | Requirement |
|---|---|
| TIR-260 | Work items are created only by the jobs of TIR-114, TIR-203, 9.2 and TIR-232, after `request_consent` has approved the job (TIR-007, MOD-028); an accepted item goes through the same acceptance path as an API result. Every prompt builder of this file (7.1, 9.1, 9.2, 9.4 and the query-time steps) follows SEC-043: a chunk for which `llm_excluded(native_flags)` is true (SEC-043) is not placed in a prompt; the skip is counted with reason `injection_suspected`. |

## 11. Hooks for escalation (spec 06)

| ID | Requirement |
|---|---|
| TIR-270 | `build_progress(corpus)` returns per asset (keyword, dense per space, prefixes, graph, communities, extraction, reports): units built, units wanted, share, running and queued jobs with estimates, counts by generator (TIR-020), and the last diagnostics (TIR-190). |
| TIR-271 | `build_subset(corpus, switch, source_ids, budget)` builds one asset for named sources only (a pilot) as the switch's normal job restricted to those sources, with its estimate first; retrievers then use the built part and report coverage. While the switch is off, what a pilot built is not used by live queries (MST-074). It is used by evaluation runs that turn the switch on for the run through `run_query` overrides (spec 05) and by spec 14's test-collection comparisons, and it is kept when the switch is later turned on, so the full build skips it. `lazy_promotion` runs only for a switch in `lazy` mode, so it never extends a pilot. |
| TIR-272 | `source_hits(corpus, since)` reads, through spec 14 (EVL-046), the distinct queries per source in which the source was hit (7.2). With the query log off there are no hit counts and lazy promotion does not run. |
| TIR-273 | `contribution_counts(corpus, since)` aggregates from the query log (spec 14) the evidence items each retriever and tier contributed, using the labels of TIR-002. |
| TIR-274 | `drop_asset(corpus, switch)` removes an asset only on request (D-036): keyword rows, a space (STO-107), prefixes from index text, graph rows, communities, or report caches; artifacts are tombstoned, not edited. Each drop writes the audit event `asset.drop` (OPS-097). |

## 12. Process memory and caches

| ID | Requirement |
|---|---|
| TIR-275 | Per corpus a process may keep: T0 term statistics, the graph projection, entity-name map and community membership (TIR-164), the report key map, and the fusion calibration. On an index-epoch change (STO-153) it drops all of them except the graph-derived ones, which it drops only when the graph generation changed (STO-154). |
| TIR-276 | This file owns two caches: community reports (artifacts, TIR-234) and the query-time LLM cache (sub-queries, phrasings, relevance tests, map points, hop queries), keyed by SHA-256 of prompt hash, model fingerprint, normalized query and input text hashes, kept `tiers.cache.ttl_days` (30 `[CAL]`) in the `llm_cache` table, with the text hash of every input chunk in `llm_cache_inputs` (spec 02, section 5). Both may be deleted at any time with nothing depending on them; entries whose inputs include a lost chunk are deleted by propagation (spec 01, section 9, step 8). |

## 13. Intellectual property (D-042, master spec section 12)

| ID | Requirement |
|---|---|
| TIR-280 | Retriever, job, switch, notice and configuration names are descriptive. Published methods (GraphRAG, LazyGraphRAG, HippoRAG, LinearRAG, Contextual Retrieval, DRIFT, IRCoT, RAG-Fusion) appear only as references in documentation. A test lists every registered retriever, job, switch, notice and configuration name and fails when one contains the name of a published method of this row (case-insensitive). |
| TIR-281 | LLM-written text (prefixes, descriptions, reports, points) is stored only as derived artifacts or in the TIR-276 cache, never in graph tables, and no LLM answer is written back into the graph (TIR-140; research 07, item 12). |
| TIR-282 | No word2vec-style model is trained in the project (MST-143). The entity graph is a re-implementation from published papers; no GPL code (LinearRAG, `leidenalg`, `python-igraph`) is copied or bundled. A licence check over the lock file finds none of `leidenalg`, `python-igraph`, `cdlib`, `graph-tool`, and a source scan finds no import of a word-vector training library and no training call. |
| TIR-283 | `query.community_pass`, `summaries.community_reports` and `query.global_search` are independent: with any one off, nothing it governs runs or is written, and the others still work where their inputs exist. |

## 14. Configuration keys

Switch values live under `tiers.switches` by canonical name; the tier preset is `tiers.tier` (default `T1`). The one switch held elsewhere is `conflicts.detection`, a `conflicts` key (spec 08; CFG-041). The tuning keys below are user-level defaults and may also be set for one corpus through `corpus_configure` (spec 07, section 5), because `[CAL]` values are calibrated per corpus (MST-026). Spec 12 compiles these.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `tiers.tier` | text | `T1` | Tier preset (MST-070). |
| `tiers.switches."<switch>"` | per switch | from preset | Switch values (master 6.2). |
| `tiers.t0.max_corpus_tokens` | int | 200000 `[LIT]` | T0 size limit. |
| `tiers.t0.whole_document_max_tokens` | int | 4000 `[CAL]` | Whole-document return limit. |
| `tiers.t1.field_weights` | table | heading 2.0, header 1.0, prefix 1.0, body 1.0, ident 0.5 | TIR-050. |
| `tiers.t1.max_query_terms` | int | 32 `[CAL]` | TIR-051. |
| `tiers.t1.lexical_k`, `.dense_k`, `.fused_k` | int | 50, 50, 50 `[CAL]` | Candidate counts. |
| `tiers.t1.rrf_k`, `.rrf_weights` | int, table | 60, 1.0 each `[CAL]` | TIR-070. |
| `tiers.t1.convex_alpha` | float | written by calibration | TIR-071. |
| `tiers.t1.convex_min_labels`, `.alpha_step` | int, float | 20, 0.05 `[CAL]` | TIR-072. |
| `tiers.t1.embed_write_batch` | int | 256 `[CAL]` | Embed job batch per transaction (STO-104). |
| `tiers.t1.embed_priority` | text | `background` | `background` or `normal`. |
| `tiers.t1.merge_min_siblings`, `.section_max_tokens`, `.neighbour_window` | int | 2, 1500, 1 `[CAL]` | TIR-080. |
| `tiers.t2.rerank_n` | table | cpu 20 `[LIT]`; gpu-small 50, gpu-large 100, apple 50 `[CAL]` | TIR-090. |
| `tiers.t2.rerank_time_budget_ms` | int | 2000 `[CAL]` | TIR-092. |
| `tiers.t2.max_phrasings`, `.llm_phrasings`, `.original_weight` | int, int, float | 4, 3, 2.0 `[CAL]` | 6.2. |
| `tiers.t3.doc_context_max_tokens` | int | 8000 `[CAL]` | 7.1. |
| `tiers.t3.prefix_max_tokens` | int | 100 `[LIT]` | 7.1. |
| `tiers.t3.hop_budget`, `.hop_bridge_terms`, `.hop_decay` | int, int, float | 2, 5, 0.5 `[CAL]` | 7.3. |
| `tiers.lazy.check_minutes`, `.promote_min_queries`, `.window_days`, `.max_chunks_per_day` | int | 60, 3, 30, 2000 `[CAL]` | TIR-120, TIR-203. |
| `tiers.t4.entity_types` | list | 8.1 | Kept NER types. |
| `tiers.t4.ident_min_len`, `.ident_max_df_share` | int, float | 3, 0.01 `[CAL]` | Identifier entities. |
| `tiers.t4.alias_jw` | float | 0.95 `[CAL]` | LLM-free alias rule. |
| `tiers.t4.build_batch` | int | 512 `[CAL]` | TIR-150. |
| `tiers.t4.hub_max_df_share` | float | 0.05 `[CAL]` | Hub damping. |
| `tiers.t4.passage_seed_k`, `.passage_seed_weight` | int, float | 5, 0.05 `[CAL]` | Passage seeds. |
| `tiers.t4.seed_ngram_max` | int | 4 `[CAL]` | 8.3, seed step 2. |
| `tiers.t4.ppr_damping`, `.ppr_tol`, `.ppr_max_iter` | float, float, int | 0.85, 1e-6, 50 `[CAL]` | TIR-160. |
| `tiers.t4.walk_k` | int | 30 `[CAL]` | TIR-162. |
| `tiers.t4.resolution_factor`, `.split_min_members`, `.max_levels` | float, int, int | 1.0, 200, 3 `[CAL]` | TIR-172, TIR-173. |
| `tiers.t4.recompute_change_share`, `.community_time_budget_s` | float, int | 0.1, 900 `[CAL]` | TIR-174. |
| `tiers.t4.relevance_gate` | text | `llm` | `llm` or `rerank` (TIR-186). |
| `tiers.t4.pass_chunks`, `.pass_chunks_per_community`, `.pass_zero_streak`, `.pass_test_budget`, `.map_max_chunks` | int | 100, 3, 3, 50, 30 `[CAL]` | 8.5. |
| `tiers.t4.rerank_gate_prob` | float | 0.5 `[CAL]` | TIR-186. |
| `tiers.t4.map_batch_tokens` | int | 8000 `[CAL]` | 8.5 step 6. |
| `tiers.t4.diagnostics.min_entities_per_chunk`, `.max_empty_chunk_share`, `.min_largest_component_share`, `.hub_entity_share`, `.hub_mention_share`, `.max_level0_share`, `.max_singleton_share` | float | 0.5, 0.5, 0.2, 0.01, 0.5, 0.5, 0.8 `[CAL]` | TIR-191. |
| `tiers.t5.entity_types` | list | 9.1 | Extraction types. |
| `tiers.t5.max_entities`, `.max_relations`, `.gleaning_rounds`, `.predicate_max_words` | int | 20, 30, 0, 5 `[CAL]` | 9.1. |
| `tiers.t5.merge.block_token_df_share`, `.block_nearest_k`, `.block_min_cosine`, `.block_max_pairs` | float, int, float, int | 0.01, 5, 0.85, 50 `[CAL]` | 9.2 step 1. |
| `tiers.t5.merge.accept_jw`, `.reject_jw`, `.reject_cosine`, `.adjudicate_batch` | float, float, float, int | 0.97, 0.6, 0.7, 10 `[CAL]` | 9.2 steps 3 and 4. |
| `tiers.t5.relation_weight` | float | 1.0 `[CAL]` | TIR-220. |
| `tiers.t5.report_input_max_tokens`, `.report_orphan_grace_days` | int | 8000, 7 `[CAL]` | 9.4. |
| `tiers.t5.select_min_rating`, `.global_max_reports`, `.reduce_max_tokens`, `.map_batch_tokens` | int | 5, 30, 8000, 8000 `[CAL]` | 9.5. |
| `tiers.t5.follow_ups_max`, `.follow_up_weight` | int, float | 3, 0.5 `[CAL]` | TIR-245. |
| `tiers.cache.ttl_days` | int | 30 `[CAL]` | TIR-276. |

## 15. Milestones and needs from other specs

| Milestone | Delivers |
|---|---|
| M1 | Sections 2 to 5 except calibration: retriever interface, vocabularies (TIR-008), indexing entry point, index text, section spans, T0 `scan`, `lexical`, `dense`, `hybrid` with `rrf`, `expand`, the embed job with reuse and coverage and its `fingerprint` parameter (TIR-062), `RetrievalStats` lexical, dense and fused fields (TIR-105; spec 05 logs raw signals from M1); the `changed` input, keyword row replacement and the re-embed mark for a changed index header, written in the committing transaction and taken up by an `embed` job of the space, the bounded `embed` job and the write step that classes it by its wanting and marked chunks, and the orphaning with `index.dense` off (TIR-025, TIR-061, TIR-063, 5.3); TIR-007 for `free` and `cpu-heavy` jobs (the embed job can be `cpu-heavy`, TIR-061) |
| M2 | T2: `rerank`, `multi_phrasing` with caller phrasings only, the `RetrievalStats` rerank fields, `max_ms` (TIR-094). M2 has no LLM and no spend, so TIR-101 is not here |
| M3 | `fusion_calibrate` and `convex` (needs spec 14 labels); backfill of a stronger embedder through the embed job into a `building` space (MOD-152, TIR-062); `source_hits` (TIR-272, delivered with EVL-046) and the embed job's use of it (5.3 step 1) |
| M4 | T3: TIR-007 for `paid` and `delegated` jobs, budget conversion (TIR-009), prefixes (API and host-delegated), a prefix's change of status reaching its keyword row (TIR-125), `lazy_promotion`, LLM phrasings (TIR-101), `iterative`, the query-time LLM cache |
| M5 | T4: graph build, walk, communities with the community key (TIR-231, TIR-173), `partition_communities` (TIR-175), community pass, diagnostics, `ner` switch rebuild, stale-key rules (TIR-154) |
| M6 | T5: extraction, merging, relation-aware walk, reports (using the M5 key), global search, follow-ups |

| Need | From | Met by |
|---|---|---|
| Indexing entry point inside the commit transaction with added and removed ids | Spec 03, ING-250 | TIR-025 |
| Indexing of `table_summary` and `figure_description` artifacts | ING-252, ING-145 | TIR-029; storage in STO-096, STO-108 |
| Index text from heading path, index header, prefix, text | ING-252, MST-064 | TIR-027 |
| Section spans from `parent_chunk_id` | Spec 03, section 22 | Section 3, TIR-035, TIR-080 |
| Job names enqueued when a switch is `eager` | ING-251 | TIR-026, TIR-028 |
| Reuse embeddings through `find_vector` and `copy_vector` | STO-102, STO-103 | TIR-060, 5.3 step 3 |
| Embed job batch size | STO-104 | TIR-028, `tiers.t1.embed_write_batch` |
| A durable re-embed mark per chunk and space, written in the caller's transaction and deleted when the vector is replaced; the highest `mark_seq` and the highest `chunk_seq`; a job checked for and written in one transaction, with a given `job_id` and its consent fields; a written job's consent wait settled by compare-and-set | Spec 02 section 5 (`reembed_marks`, `max_mark_seq`), section 18 (`max_chunk_seq`), STO-109; STO-160 (`enqueue_in`, the consent fields, `settle_consent`) | TIR-063; 5.3, Re-embed marks, Bounded jobs and the write step |
| Field weights for the five keyword columns, with evidence for `ident` | Spec 02, section 6 | TIR-050 |
| Meaning of `graph_nodes` and `graph_edges`, M6 additions | Spec 02, section 5 | Section 8.1, TIR-201, TIR-210 |
| Summary caches deletable with nothing depending on them | STO-300; DAT section 9 step 8 | TIR-234, TIR-276 |
| What a process keeps per corpus and drops on epoch change | STO-153, STO-154 | TIR-275 |
| Scores are cosine up to float16 rounding because vectors are normalized | STO-100 | TIR-055 |
| Rule for rebuilding the graph on a `ner` switch | MOD-157 | TIR-153 |
| Content of host-delegated work items and their validation | Spec 09, section 4 | Section 10, TIR-110, TIR-200, TIR-230 |
| Behaviour when a role is `none` or missing | MOD-003 | TIR-010 to TIR-015 |
| Stored vectors per chunk for the evidence-pair cosine test | Spec 08, section 4.2 | TIR-055; read through `get_vectors` (STO-106) |

## Open points

Numbers 1 to 8, 10, 11, 13, 15 and 16 were used; they are not reused.

9. **Unmeasured values.** The defaults for the community pass (test budget, chunks per community, zero streak) have no published value in the research. The research describes the method only from Microsoft's blog. Also unmeasured: GLiNER speed, the time to read graph edges from SQLite, NER time at 1M chunks (derived only), extraction token counts, the time of community detection at the density-based resolution, and whether reranking on index text rather than `text` changes quality. Each is `[CAL]` until measured.
12. **Dependents of a replaced or rewritten artifact (M5/M6).** When regeneration tombstones an artifact through `replaces`, or rewrites one in place (DAT-165), nothing re-checks the artifacts that link to it, such as a `relation` with a link to an `entity` artifact or a `community_report` with `member` links. By spec 01, section 9, step 6 such a dependent may have lost its only live input, and after an in-place rewrite its recorded input fingerprint no longer matches (DAT-145). Spec 01, section 9 runs only when a source version changes, and TIR-233 covers only a community report, lazily. Options: run spec 01, section 9, steps 5 to 7 seeded from the replaced or rewritten artifacts in the lease holder's transaction that tombstones or rewrites them (for an accepted work item, the follow-on step, as TIR-125 does; the accepting transaction stays as STO-053 allows); or state that dependents are checked lazily through DAT-145's fingerprint when read. To settle in the plan of the first milestone that writes an artifact linking another artifact (M5 planning checks; M6 at the latest), with spec 01, which owns section 9.
14. **A delegated `prefix` job's follow-on steps (M4).** Owner: M4 planning, with spec 09. TIR-125 puts the follow-on step of an accepted prefix in a unit of the owning job, which does not succeed while an accepted item has none. Three questions remain. (a) Scheduling: how that job is claimed again soon after an acceptance while its other items are still out. Requeuing the job from the accepting transaction is one option, but STO-053 does not list that write today, so it would need STO-053 to name it; the other is spec 09's delegated-job lifecycle claiming the job on a schedule. (b) A job that is cancelled (STO-164) or fails, including at the crash limit (STO-166), while some accepted items have no `follow:<item_id>` checkpoint: what becomes of those items. (c) Whether an item can still be accepted after its job is final. Options for (b) and (c): the cancel or failure runs the pending follow-on units in the same fenced write; acceptance is refused once the job is final; or the next lease start, or the next `prefix` job of the corpus, applies accepted items that have no follow-on checkpoint.
