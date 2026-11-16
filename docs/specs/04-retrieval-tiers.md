# 04 - Retrieval tiers

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-16 |
| Implements decisions | D-011, D-012, D-022, D-042; tier parts of D-033 (adaptive embedder, backfill) |
| Requirement prefix | `TIR` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`, `02-storage.md`, `03-ingestion.md`, `09-models-and-providers.md`; interfaces to 05, 06, 07, 08, 13, 14, 15 (section 15) |

## 1. Purpose

This subsystem builds what each tier needs and retrieves from it. For T0 to T5 it defines the assets built, the build jobs, the retrieval procedures, cost classes, lazy and eager variants, staleness and incremental update, and logging. It exposes one retriever per capability. It does not decide which retrievers run for a query, fuse across corpora or package results (spec 05), change a corpus's tier or run probes and pilots (spec 06), define linked groups (spec 07) or budgets (spec 13). It owns no tool. Tiers, switches, roles and cost classes are those of master spec sections 6 and 7. Research basis: research 01 (sections 2, 4, 5, 6), 03 (sections 3.4, 5.2, 7, 9), 04 (sections 6 to 8), 07.

## 2. Common contracts

### 2.1 Retriever interface

Each retriever implements the `Retriever` `Protocol` (MST-040): `name`, `tier`, `switch`, `available(corpus)`, `cost_class(request)`, `retrieve(request) -> RetrieverResult`.

| Structure | Fields |
|---|---|
| `RetrievalRequest` | `corpus_uid`; `query` (text); `phrasings` (list, may be empty); `query_vectors` (model fingerprint to vector; spec 05 embeds once per model, D-032); `seeds` (list of `Seed`); `k` (candidates wanted); `budget` (`Budget`); `filters` (resolved by storage into an allowed `chunk_seq` set, STO-095); `as_of` (MST-200); `explain` (bool) |
| `Seed` | `name`, `type` (optional), `weight`, `origin_corpus` (null for this corpus; another corpus only inside a linked group, spec 07) |
| `Budget` | `max_llm_calls`, `max_usd`, `max_ms`, `token_budget` (output size for spans); zero LLM values forbid LLM calls |
| `Candidate` | `unit` (`chunk`, `section`, `document`, `artifact`); `chunk_id` or `artifact_id`; for spans, `source_version_id`, `chunk_ids` in order and `tokens`; `scores` (stage name to value); `rank`; `tier`; `switch`; `retriever` |
| `RetrieverResult` | `candidates`; `abstained` and `abstain_reason`; `stats` (`RetrievalStats`, 6.3); `coverage` (asset name to share built); `cost` (input, output and cached tokens, USD, ms); `notices` (MST-201); `deeper` (steps not run and what each needs, MST-084) |

| ID | Requirement |
|---|---|
| TIR-001 | Every retriever returns candidates referencing only chunks that are indexed (DAT-012) under the request's `as_of` and filters, and only artifacts with status `valid`. |
| TIR-002 | Every candidate carries the tier and switch that produced it and the score of every stage it passed, so spec 05 can report the contributing tier (D-036) and explain mode can show stages (MST-024). |
| TIR-003 | A retriever never returns more than `k` candidates and never fails a query: an error inside it becomes an empty, `abstained` result with reason `error` and a notice (MST-013, MST-102). |
| TIR-004 | A retriever runs only when the corpus's switches allow it (MST-074). `available` reports `false` with a reason code when its switch is off, its asset is not built, or its model is missing. |
| TIR-005 | A retriever whose `cost_class` is `paid` or `delegated` makes no LLM call unless `budget` allows it; it computes its worst-case cost first and refuses when that exceeds the budget, adding a `deeper` entry instead (MST-014). |
| TIR-006 | Before any LLM step sends corpus text to a cloud provider, the retriever or job checks the corpus's cloud permission through spec 15. `local_only` uses a local model if one is assigned, else degrades (TIR-012); `unset` pauses an index job for the D-039 prompt and skips a query-time step with a notice. All document text sent to a model is wrapped in the untrusted-content envelope (MST-086). |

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
| context prefixes (index asset) | `enrich.context_prefix` | T3 | 7.1 | `paid` or `delegated` (build) |
| `iterative` | `query.iterative` | T3 | 7.3 | `free`; `paid` with LLM hop queries |
| entity graph (index asset) | `graph.entities` | T4 | 8.1, 8.2 | `cpu-heavy` (build) |
| `graph_walk` | `graph.walk` | T4 | 8.3 | `free` |
| communities (index asset) | `graph.communities` | T4 | 8.4 | `cpu-heavy` (build) |
| `community_pass` | `query.community_pass` | T4 | 8.5 | `paid`; `free` with the rerank gate |
| LLM extraction (index asset) | `graph.llm_extraction` | T5 | 9.1 | `paid` or `delegated` (build) |
| entity merging (index asset) | `graph.entity_merging` | T5 | 9.2 | `free`; `paid` for adjudication |
| `graph_walk` with relations | `graph.walk` with T5 graph | T5 | 9.3 | `free` |
| community reports (artifacts) | `summaries.community_reports` | T5 | 9.4 | `paid` or `delegated` |
| `global_search` | `query.global_search` | T5 | 9.5 | `paid` |
| `follow_ups` | `query.follow_ups` | T5 | 9.6 | `paid` |

The base pipeline that always runs (D-036) is `scan` for a T0 corpus and `hybrid` followed by `rerank` when `rerank.enabled` is on for any other corpus. Every other retriever adds candidates that spec 05 fuses with the base results (MST-012).

### 2.3 Degradation (MOD-003)

| ID | Requirement |
|---|---|
| TIR-010 | `embed` none or missing: `dense` is unavailable, `hybrid` returns the lexical list alone, and the result carries notice `TIR_DENSE_UNAVAILABLE`. |
| TIR-011 | `rerank` none or missing: the fused order stands, `rerank` scores are absent and the notice `TIR_RERANK_UNAVAILABLE` is added (MOD-173). |
| TIR-012 | `prefix` none, missing or not permitted: no prefixes are written; index text has no prefix line; T3 queries run as T2 plus LLM-free iterative retrieval, with notice `TIR_PREFIX_UNAVAILABLE`. |
| TIR-013 | `ner` none or missing: no new graph rows are built (notice `TIR_NER_UNAVAILABLE`). An existing graph keeps serving; query seeds then come from name lookup only (8.3, seed steps 2 to 4). |
| TIR-014 | `summarize` none, missing or not permitted: the community pass uses the rerank gate (TIR-186); global search returns the best-matching valid reports as `derived` candidates without map-reduce; no report is written. Each case adds a notice. |
| TIR-015 | `extract` none, missing or not permitted: no LLM extraction; the T5 graph stays at its T4 content and merging adjudication is skipped. |
| TIR-016 | `query_assist` none, missing or not permitted: no phrasings are written, so `multi_phrasing` uses the caller's phrasings or the original query alone; iterative retrieval uses bridge terms; the community pass takes the query and its phrasings as sub-queries and uses the rerank gate (TIR-186); global search selects reports in match order without ratings; `follow_ups` is unavailable. Each case adds a notice. |

### 2.4 Asset fingerprints and staleness (MST-121)

| Asset | Fingerprint recorded | Stale when | Update |
|---|---|---|---|
| Keyword row | Index text fields (STO-093) | Index text changes (prefix written or dropped) | Row replaced in the same transaction |
| Vector | Model fingerprint (MOD-240) and `index_text_sha256` (STO-102) | Either differs from the current one | Embed job replaces the row (TIR-063) |
| Context prefix | `input_fingerprint` (spec 01) | A support or context chunk is lost (DAT-141) | Regenerated by lazy or eager rules (TIR-123) |
| Graph rows of a chunk | `graph_fp`: `ner` model fingerprint, sentence splitter version, entity rules version | `graph_fp` differs | Rebuilt per chunk batch (TIR-153) |
| Communities | Graph generation, resolution rule version, seed | Recomputed by TIR-174 | Replaced as a whole |
| T5 entity and relation artifacts | `input_fingerprint` | Chunk lost | Re-extracted by lazy or eager rules |
| Community report | Community key (TIR-231) and `input_fingerprint` | Key no longer exists, or a member artifact changes | New report on next use; old one tombstoned |
| Fusion weight `alpha` | Calibration set hash, embedding fingerprint | Embedding model changes | Recalibrated; `rrf` used meanwhile |

| ID | Requirement |
|---|---|
| TIR-020 | An LLM-written artifact stays valid when the model or prompt template assigned to its role changes (MST-121, MOD-151). `build_progress` (TIR-270) reports counts per generator so the user can request regeneration. |
| TIR-021 | Stale assets are never mixed into results: a stale prefix is absent from index text, a vector of another model is never scored (MOD-155), and stale artifacts are not returned (DAT-164). |

### 2.5 Indexing entry point (ING-250 to ING-254)

`index_changes(txn, corpus, added, removed, artifacts_added, artifacts_removed) -> IndexDelta`, called by ingestion inside its document transaction. `added` is a list of (`chunk_id`, index header). `IndexDelta` lists chunks wanting a vector, counts, and the job names to enqueue after commit.

| ID | Requirement |
|---|---|
| TIR-025 | `index_changes` makes no model call, reads no file and opens no transaction of its own. Inside `txn` it: builds index text (TIR-027) for added chunks and artifacts; writes keyword rows when `index.lexical` is on (STO-093); orphans vectors of removed chunks (STO-103); removes their graph rows (`GraphStore.remove_for_chunks`, DAT-072). |
| TIR-026 | `IndexDelta.jobs` names, for each switch in `eager` mode, the job of TIR-028 for the added chunks; it always names `embed` when `index.dense` is on and a chunk wants a vector. Lazy switches name nothing (ING-251). |
| TIR-027 | **Index text** (MST-064) is these lines, each omitted when empty, joined by `\n`: (1) heading path joined by ` > `; for a code chunk with an empty heading path, the repository-relative path, then ` :: ` and `symbol_path` when present (ING-244); (2) the index header (ING-241, ING-142); (3) the valid context prefix; then an empty line and the chunk's `text`. `index_text_sha256` is the SHA-256 of its UTF-8 bytes. The keyword fields are line 1 (`heading`), line 2 (`header`), line 3 (`prefix`), `text` (`body`) and the split identifiers (`ident`, STO-092). |
| TIR-028 | Job names: `embed`, `prefix`, `graph_update`, `graph_rebuild`, `graph_communities`, `extract`, `entity_merge`, `community_reports`, `fusion_calibrate`, `lazy_promotion`. Each is a job (MST-090) with a cost class, an estimate before it runs, checkpoints per unit (MST-092) and a run report (MST-093). |
| TIR-029 | `table_summary` and `figure_description` artifacts are indexed with index text = heading path of the grounding chunk's placement in the current version, then the artifact text. They are returned only as `artifact` candidates (`derived`, DAT-144). Their keyword rows and vectors are stored under index ids like a chunk's (STO-096, STO-108). |

### 2.6 Logging

| ID | Requirement |
|---|---|
| TIR-030 | Each retriever stage emits one MST-110 event with stage name (the retriever names of 2.2, plus `relevance_test`, `map`, `reduce`, `hop`), tier, switch, model and provider, tokens, cost, latency, candidates in and out, cache status and reason code. |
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
| TIR-052 | `lexical` returns the top `tiers.t1.lexical_k` (50 `[CAL]`) chunks with score `bm25` (sign flipped so higher is better) and its rank. A query on a corpus of 37,000 chunks answers in under 1 ms `[LIT]` (research 04, section 7.2); at 1M chunks in 50 ms or less `[CAL]` (STO section 19). |

### 5.2 Dense search

| ID | Requirement |
|---|---|
| TIR-055 | `dense` searches the corpus's `active` space only (STO-101) with `search_dense(fingerprint, vector, tiers.t1.dense_k, allowed)`, `dense_k` 50 `[CAL]`. It uses the query vector from the request, or embeds the query with `kind = query` when none is given (MOD-014). Scores are cosine similarity, because stored vectors are L2-normalized (STO-100). |
| TIR-056 | Exact dense search over 1M vectors of 384 dimensions takes 81 ms median from a warm mapped file `[LIT]` (research 04, section 6.2); query embedding with a static model is well under a second `[LIT]` (research 03, section 3.4). |
| TIR-057 | When fewer than all indexed chunks have a vector, `dense` searches those that do, `coverage.dense` carries the share embedded (STO-105) and the result carries notice `TIR_DENSE_PARTIAL` once per session (MST-083, ING-253). |

### 5.3 The embed job (lazy backfill)

T1 lazy (default): keyword search is live at commit; the embed job backfills at background priority (D-022). T1 eager: `tiers.t1.embed_priority = normal` runs the job at ingestion priority.

1. Select up to `tiers.t1.embed_write_batch` (256 `[CAL]`) chunks: listed re-embed requests first (TIR-063), then chunks wanting a vector (STO-105), chunks of sources with recent query hits (TIR-272) before others, then by `chunk_seq`.
2. Build index text and its hash per chunk. Within the batch, chunks with the same hash share one embedding.
3. For each hash call `find_vector(fingerprint, hash)` (STO-102); on a hit, `copy_vector` and skip the model.
4. Embed the rest with `kind = document` in model batches of 32 (16 for torch) `[LIT]` (research 03, section 3.4; MOD-193), truncating as MOD-154 requires.
5. In one transaction write the rows (with `index_text_sha256` and `truncated`), the checkpoint and the epoch raise (STO-104). Then append to the vector file (STO-111).

| ID | Requirement |
|---|---|
| TIR-060 | Embedding reuse: a chunk whose index-text hash already has a vector for the fingerprint in the corpus, orphans included, gets a copy and no model call (STO-102, STO-103). A test moves a file and checks that no chunk of it is embedded again. |
| TIR-061 | The job's cost class is `free`, or `cpu-heavy` when its estimate (MOD-064) exceeds 5 minutes `[CAL]` (ING-251). It yields to ingestion (STO-165). |
| TIR-062 | The job takes a `fingerprint` parameter, so the same job fills a `building` space for an embedder switch or backfill (MOD-152 step 3, D-033) at background priority. Queries use only the `active` space meanwhile. |
| TIR-063 | When a chunk's index text changes (a prefix written or dropped), the same transaction adds the chunk to a re-embed list of the `embed` job. Its old vector keeps serving until the job replaces the row, so the chunk stays findable. |

### 5.4 Fusion

Evidence: RRF is the robust zero-configuration default; convex combination outperforms RRF in and out of domain, is insensitive to the normalization choice and needs only tens of labelled queries to tune its one weight (research 01, section 2.2, citing Bruch et al.).

| ID | Requirement |
|---|---|
| TIR-070 | `rrf`: score = sum over lists of `w / (k + rank)`, ranks from 1, `k` = `tiers.t1.rrf_k` (60 `[LIT]`, research 01, section 2.2: the conventional value, fixed in 2009 and never tuned), list weights `tiers.t1.rrf_weights` (1.0 each `[CAL]`). A candidate absent from a list gets nothing from it. |
| TIR-071 | `convex`: each list's scores are min-max normalized over that list; score = `alpha * dense + (1 - alpha) * lexical`, a missing score counting as 0. `alpha` is the calibrated value of TIR-072. |
| TIR-072 | `fusion_calibrate` (`free`) runs when the corpus has at least `tiers.t1.convex_min_labels` (20 `[CAL]`) labelled queries (golden queries and feedback, spec 14). It grid-searches `alpha` from 0 to 1 in steps of 0.05, keeps the value with the best nDCG@10, and records it with the calibration set hash, embedding fingerprint, the RRF score on the same set and the date. It calibrates on half the labelled queries, chosen by a hash of each query's identifier, and also records nDCG@10 for `convex` and `rrf` on the other half, which is the figure spec 06 compares (ESC-075). |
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
| TIR-090 | `rerank(query, candidates, n)` scores the first `n` candidates of any pool with the `rerank` role, passing each candidate's index text (a span's chunks joined), cut to the model's input limit. `n` is `tiers.t2.rerank_n` by hardware profile: `cpu` 20 `[LIT]` (research 03, section 5.3: top 20; a MiniLM-class ONNX model takes about 1.1 s for 20 pairs, section 5.2), `gpu-small` 50, `gpu-large` 100, `apple` 50 `[CAL]`. |
| TIR-091 | Reranked candidates are ordered by rerank score; candidates beyond `n` follow in their prior order with `rerank` absent. Scores are recorded raw and as a sigmoid probability. |
| TIR-092 | Reranking stops at `tiers.t2.rerank_time_budget_ms` (2,000 `[CAL]`): scored candidates keep their scores, the rest are marked `rerank_skipped`, and a notice says so. |
| TIR-093 | The stage is stateless and applies to any pool, so spec 05 can rerank candidates of several corpora together on one scale (D-032). |

### 6.2 Multi-phrasing

| ID | Requirement |
|---|---|
| TIR-100 | `multi_phrasing` runs `hybrid` for the query and each phrasing (at most `tiers.t2.max_phrasings`, 4 `[CAL]`) and fuses the lists by RRF with weight `tiers.t2.original_weight` (2.0 `[CAL]`) for the original and 1.0 for each phrasing, then reranks against the original query when `rerank.enabled` is on. The original is weighted up because generated phrasings can stray off topic (research 01, section 2.5). |
| TIR-101 | Phrasings come from the request. When none are given and the budget allows an LLM call, the `query_assist` role writes `tiers.t2.llm_phrasings` (3 `[CAL]`) phrasings in one call; otherwise the retriever runs the original only. |

### 6.3 Scores for weak-result signals

| ID | Requirement |
|---|---|
| TIR-105 | `RetrievalStats` carries, per corpus and query: top and second `bm25`; top and second `dense` cosine; overlap of the lexical and dense top 10 (share of shared chunks); top and second `fused`; top and second rerank probability and the mean of the top 5; candidates per list; dense coverage. Spec 05 turns these into weak-result signals and confidence; this file sets no thresholds on them. |

## 7. T3 Contextual

### 7.1 Context-prefix contract

| Item | Contract |
|---|---|
| Inputs | The chunk's `text` and heading path; the document title; the document's extracted text when it is at most `tiers.t3.doc_context_max_tokens` (8,000 `[CAL]`, the document size in the published cost example, research 01, section 2.4), otherwise the outline of headings plus the chunk's level-2 span cut to that size |
| Instructions | Write one short plain-text paragraph that situates the chunk in the document for search: what it is about, which part of the document, names it refers to. Do not answer questions, add facts, or copy the chunk |
| Output | `prefix`: one paragraph, at most `tiers.t3.prefix_max_tokens` (100 `[LIT]`, research 01, section 2.4: 50 to 100 tokens), no markup |
| Stored as | Artifact kind `context_prefix`, generator `llm`; `support` link to the chunk; `context` links to every other chunk shown (DAT-141) |
| Afterwards | Keyword row replaced in the accepting transaction (STO-093); chunk added to the re-embed list (TIR-063) |

| ID | Requirement |
|---|---|
| TIR-110 | Every prefix is validated as MOD-024 requires for all providers: non-empty, within length, no more than 50% `[CAL]` of the chunk text reproduced, no markup. A failure is retried once with the reason, then dead-lettered (MST-042); the chunk keeps an empty prefix. |
| TIR-111 | A prefix is used in index text only while its artifact is `valid`. |
| TIR-112 | API path: chunks of one document are sent consecutively with the document as a cached prefix block when at least two chunks share it (MOD-012); eager runs use the Batch API (MOD-194). Cost per 10,000 chunks with a 5,000-token cached document: $2.76 synchronous, $1.38 with Batch on Haiku 5.5 `[LIT]` (research 03, section 7.3). |
| TIR-113 | Host-delegated path: one work item per chunk (section 10), items of one document issued together. Results are accepted only after validation (MOD-024, TIR-110). |
| TIR-114 | The `prefix` job's unit is one document version; its estimate (MOD-222, MOD-223) is shown before it runs; it is `paid` or `delegated` (MST-014). |

### 7.2 Lazy and eager

Region-hit rule (shared with T5): a source **is hit** by a query when one of its chunks was among the evidence returned for the corpus. Counts come from the query log through spec 14 (TIR-272).

| ID | Requirement |
|---|---|
| TIR-120 | Lazy (default, D-022): the `lazy_promotion` job (`free`, every `tiers.lazy.check_minutes`, 60 `[CAL]`, while a lazy switch is on and queries were logged) selects sources hit by at least `tiers.lazy.promote_min_queries` (3 `[CAL]`) distinct queries within `tiers.lazy.window_days` (30 `[CAL]`) whose chunks lack a valid prefix, and enqueues a `prefix` job for them, at most `tiers.lazy.max_chunks_per_day` (2,000 `[CAL]`) chunks per day. |
| TIR-121 | A lazy job runs without asking only within a standing budget for the corpus (spec 13). Otherwise it is enqueued `paused` for consent (STO-160) with its estimate and the notice `TIR_LAZY_WORK_PENDING`. |
| TIR-122 | Eager: `enrich.context_prefix = eager` enqueues one `prefix` job over every chunk without a valid prefix, after showing its estimate; ingestion then names `prefix` for added chunks (TIR-026). |
| TIR-123 | Staleness: a prefix is tombstoned when its own chunk is lost and becomes `stale` when a context chunk is lost (spec 01, section 9, step 6), which happens whenever the document changes. A stale or tombstoned prefix leaves index text at once (TIR-111) and is regenerated by the same lazy or eager rule; regeneration creates a new artifact (DAT-165). |
| TIR-124 | Switching `enrich.context_prefix` off removes prefixes from index text (keyword rows replaced, re-embed queued) and keeps the artifacts; switching it on again restores them without model calls. |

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
| Sentences | Split each chunk's `text` with the `ner` model's sentence segmentation, else the built-in splitter (spec 03, section 11, step 6) |
| Recognition | `ner` role (spec 09: spaCy `en_core_web_lg` by default) on chunk `text` only, never on index text or prefixes. Kept types: `tiers.t4.entity_types` (default `PERSON`, `ORG`, `GPE`, `LOC`, `FAC`, `NORP`, `PRODUCT`, `EVENT`, `WORK_OF_ART`, `LAW`, `LANGUAGE` `[CAL]`); numeric and date types are dropped |
| Code identifiers | Ordinary entities of type `IDENT` (D-022): in code chunks, the parts of `symbol_path` and identifiers of at least `tiers.t4.ident_min_len` (3) characters; in prose chunks, back-quoted, snake_case and camelCase tokens. Identifiers in more than `tiers.t4.ident_max_df_share` (1% `[CAL]`) of chunks are dropped. No symbol, call or import graph (D-006) |
| Normalization | NFKC, case-fold, collapse whitespace, strip a leading article, a trailing possessive and surrounding punctuation; `entity_id` per master spec section 5 from the normalized name and type |
| Alias merging (no LLM) | Same type and either: acronym of a multi-word name within one document (`World Health Organization`, `WHO`); or Jaro-Winkler similarity at least `tiers.t4.alias_jw` (0.95 `[CAL]`) for names of 6 or more characters. Stored as `same_as` edges to the most-mentioned member; the projection collapses each group to one node. Reversible: no node is deleted |

**Graph tables** (spec 02 defines them; this file defines their meaning).

| `node_kind` | `ref` | `body_json` |
|---|---|---|
| `passage` | `chunk_seq` | `graph_fp` |
| `sentence` | `chunk_seq` | `ordinal`, `char_start`, `char_end` within the chunk text |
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
| TIR-150 | `graph_update` processes indexed chunks with no passage node or a different `graph_fp`, in batches of `tiers.t4.build_batch` (512 `[CAL]`) chunks per transaction: sentences, recognition, identifiers, normalization, node and edge upserts, checkpoint. It then runs alias merging for entities added in the run. |
| TIR-151 | Cost class `cpu-heavy`. Estimate from the timing run's `words_per_s` (MOD-062); `en_core_web_lg` runs at 10,014 words/s `[LIT]` (research 03, section 9), about 38 chunks/s at 350 tokens, so about 44 minutes per 100,000 chunks (derived). GLiNER is unmeasured; its estimate is labelled `unmeasured` (MOD-065). |
| TIR-152 | Lazy (default, D-022): when `graph.entities` turns `lazy`, one `graph_update` is enqueued at background priority; afterwards ingestion enqueues nothing and the worker runs `graph_update` at idle when unbuilt chunks exist. Eager: ingestion names `graph_update` for added chunks (TIR-026) and the first build runs at normal priority. In both, retrieval uses the built part and reports `coverage.graph`. |
| TIR-153 | A `ner` model switch (MOD-157) changes `graph_fp`, so every passage is stale: a `graph_rebuild` job (`cpu-heavy`, estimate first) rebuilds chunk batches in place; the walk keeps serving with notice `TIR_GRAPH_REBUILDING` and its share done; communities are recomputed at the end. |

### 8.3 Graph walk (`graph.walk`)

**Projection.** An undirected weighted sparse matrix (CSR, float32) over passage nodes and canonical entity nodes: passage-entity weight `(1 + ln mentions) * ln(N_passages / df)`; T5 adds relation edges (TIR-220). Entities in more than `tiers.t4.hub_max_df_share` (5% `[CAL]`) of passages are left out (hub damping, research 01, section 2.8).

**Seeds.**
1. Run `ner` and identifier extraction on the query; normalize.
2. Look up every query n-gram of up to 4 tokens in the in-memory map of normalized entity names (alias groups collapsed).
3. Add `Seed`s from the request, including those from linked corpora (spec 07), matched the same way.
4. Add the top `tiers.t4.passage_seed_k` (5 `[CAL]`) passages of the base pipeline with weight `tiers.t4.passage_seed_weight` (0.05 `[CAL]`) times their fused score (as in HippoRAG 2, passages join phrase nodes as seeds).
5. Entity seed weight is its IDF, normalized to sum 1 with the passage seeds. No seed: abstain with reason `no_seed`.

| ID | Requirement |
|---|---|
| TIR-160 | Personalized PageRank by power iteration, damping `tiers.t4.ppr_damping` 0.85 `[LIT]`, tolerance `tiers.t4.ppr_tol` 1e-6 `[LIT]`, at most 50 `[CAL]` iterations, dangling mass returned to the seed vector `[LIT]` (research 04, section 8.4). |
| TIR-161 | Seeds are found without an LLM. Graph queries are never generated by an LLM (research 07, item 8, design-around). |
| TIR-162 | `graph_walk` returns the top `tiers.t4.walk_k` (30 `[CAL]`) passages in the allowed set with score `ppr`, and in explain mode the seeds and the top bridging entities. |
| TIR-163 | Latency: at 1M nodes and 10M edges one walk took 840 ms (1.49 s at 30M edges) and building the CSR from arrays 1.0 s (3.6 s) `[LIT]` (research 04, section 8.4); reading the edges from SQLite is extra and unmeasured. The projection costs about 300 MB at peak and 100 MB steady at 10M edges `[LIT]` (research 04, section 8.5). |
| TIR-164 | The projection, the entity-name map and community membership are kept in process memory per corpus and rebuilt when the graph generation changes (TIR-275). |
| TIR-165 | Two read operations serve other specs from that in-memory view. `entity_names(corpus, limit)` returns the canonical entities of a corpus with name, type and mention count, most mentioned first; the link advisor uses it (spec 07). `entities_for(corpus, chunk_ids)` returns the canonical entities mentioned in the given chunks; spec 05 uses it to pass a linked group's entities as seeds to the other members (QRY-111). Both return nothing, with a reason, when the corpus has no graph. |

### 8.4 Communities (`graph.communities`)

| ID | Requirement |
|---|---|
| TIR-170 | Detection runs on the entity co-occurrence graph (canonical entities; weight = sentences in which both are mentioned), not on chunks `[LIT]` (research 04, section 8.3: run Leiden on an entity-level graph). |
| TIR-171 | Algorithm: Leiden with the Constant Potts Model through `graspologic-native` (MIT, `use_modularity = False`, fixed seed, one trial) `[LIT]` (research 04, sections 8.2, 8.3: 100,000 nodes and 996,000 edges in 15 s and 256 MB). Fallback: NetworkX `leiden_communities` (BSD-3, CPM is its default), about ten times slower `[LIT]`, under the same time budget. `leidenalg`, `python-igraph` and `cdlib` (GPL or GPL-wrapping) are never bundled (research 07, item 11). |
| TIR-172 | Resolution = `tiers.t4.resolution_factor` (1.0 `[CAL]`) times the density of the graph being partitioned, `2E / (N (N - 1))` (D-022; in CPM the resolution is a density threshold, research 04, section 8.3). |
| TIR-173 | Hierarchy: level 0 partitions the whole graph; a community with more than `tiers.t4.split_min_members` (200 `[CAL]`) members is partitioned again at its own density, up to `tiers.t4.max_levels` (3 `[CAL]`). Community key per TIR-231. |
| TIR-174 | `graph_communities` (`cpu-heavy`) runs after a full build, and afterwards when entity nodes added or removed since the last run exceed `tiers.t4.recompute_change_share` (10% `[CAL]`). It stops at `tiers.t4.community_time_budget_s` (900 `[CAL]`), keeps the previous communities and adds notice `TIR_COMMUNITIES_TIMEOUT`. New communities replace old ones in one transaction. |

### 8.5 Budgeted community pass (`query.community_pass`)

For corpus-wide questions (as in LazyGraphRAG; research 01, section 2.8). Rated medium IP risk and kept by the owner (D-042).

1. **Sub-queries:** the `query_assist` role writes 3 to 5 sub-queries `[LIT]` (research 01, section 2.8); without an LLM, the query and its phrasings.
2. **Chunk ranking:** run the base pipeline per sub-query; fuse by RRF; keep `tiers.t4.pass_chunks` (100 `[CAL]`).
3. **Community ranking:** map each chunk to the finest communities of its entities; score a community as the sum of its best 3 `[CAL]` chunk scores.
4. **Relevance tests, best first:** pop the best community; test its best `tiers.t4.pass_chunks_per_community` (3 `[CAL]`) untested chunks, one `query_assist` call and one budget unit per chunk, each returning `relevant` true or false and a score 0 to 10. A community with a relevant chunk pushes its child communities with its score (deepening); after `tiers.t4.pass_zero_streak` (3 `[CAL]`) communities in a row without one at a level, that level stops expanding.
5. Stop when `tiers.t4.pass_test_budget` (50 `[CAL]`) tests or the cost budget are spent, or the queue is empty.
6. **Map:** relevant chunks (at most `tiers.t4.map_max_chunks`, 30 `[CAL]`), in batches of at most 8,000 `[CAL]` tokens, go to the `summarize` role, which returns points, each citing chunk ids and an exact quote.
7. **Reduce:** only in answer mode or on request, `summarize` merges and ranks the points.
8. **Cite or discard:** a point survives only if each cited chunk was in its input and each quote occurs in that chunk's `text` after whitespace normalization.

| ID | Requirement |
|---|---|
| TIR-180 | `community_pass` returns the relevant chunks as candidates (score `relevance`) and the surviving points as transient `derived` items whose grounding is the cited spans. If no chunk is relevant or no point survives, it abstains with reason `none_relevant`. |
| TIR-181 | Before the first test it computes worst-case cost (all tests plus map calls) and refuses when that exceeds the request budget (TIR-005). Query-time steps use API or local providers only; host-delegated work is never awaited by a query (MOD-029). |
| TIR-182 | Results of relevance tests, map calls and sub-query generation are cached by exact input hash (TIR-276), never by query similarity (research 07, items 12, 16). |
| TIR-186 | `tiers.t4.relevance_gate`: `llm` (default, D-042) or `rerank`, which replaces step 4's tests with `rerank` probabilities at or above 0.5 `[CAL]` and skips steps 6 and 7. `rerank` is also the degraded path (TIR-014) and the design-around research 07 (item 9) names. |
| TIR-187 | The pass runs only when the graph has communities; otherwise it is unavailable with reason `no_communities`. |

### 8.6 Diagnostics

| ID | Requirement |
|---|---|
| TIR-190 | After each `graph_update` and `graph_communities`, `graph_diagnostics(corpus)` records: nodes and edges per kind; mean entities per chunk; share of chunks with no entity; share of entities in two or more sources; largest connected component share; mention share held by the top 1% of entities; community count, size distribution and share of singletons. |
| TIR-191 | The graph is flagged degenerate, with notice `TIR_GRAPH_DEGENERATE` naming the flags, when: `sparse` (under 0.5 entities per chunk or over 50% of chunks with none); `fragmented` (largest component under 20% of entities); `hub_dominated` (top 1% hold over 50% of mentions); `one_community` (largest level-0 community over 50% of entities); `all_singletons` (over 80% of communities of size 1). All thresholds `[CAL]`. |
| TIR-192 | Diagnostics are measurements shown to spec 06 and the user, never a prediction that the graph will help (master spec section 1.2). |

## 9. T5 Knowledge graph

### 9.1 Extraction (`graph.llm_extraction`, `extract` role)

| Item | Contract |
|---|---|
| Inputs | Chunk `text`, heading path, document title, entity type list `tiers.t5.entity_types` (default `person`, `organization`, `location`, `product`, `event`, `concept`, `technology`, `document`, `identifier` `[CAL]`) |
| Entities | Up to `tiers.t5.max_entities` (20 `[CAL]`): `name`, `type` (from the list), `description` (at most 300 characters `[CAL]`, only what the chunk says), `evidence` (exact quote from the chunk) |
| Relations | Up to `tiers.t5.max_relations` (30 `[CAL]`): `source`, `target` (names from the entity list), `predicate` (at most 5 words), `description` (at most 300 characters), `strength` (integer 1 to 10), `evidence` (exact quote) |
| Gleaning | Optional, `tiers.t5.gleaning_rounds` (0 `[CAL]`): the model is shown its output and asked for missed items, as in GraphRAG; each round is one more call |

| ID | Requirement |
|---|---|
| TIR-200 | Parsing follows MOD-195 (MST-042). Beyond shape, each entity and relation is checked separately: evidence occurs in the chunk text after whitespace normalization; the entity name occurs in the chunk or its evidence, case-insensitively; relation ends name listed entities; lengths within limits. Failing items are dropped and counted; the rest are accepted. |
| TIR-201 | Each accepted entity becomes or joins an `entity` node (`sources` gains `llm`), a `mentions` edge from the sentence holding its evidence, and an artifact of kind `entity` (text = description; `support` link to the chunk with the evidence span). Each relation becomes a `relation` edge with weight strength / 10 and an artifact of kind `relation` (text = source, predicate, target and description; `support` link with span). |
| TIR-202 | The `extract` job's unit is one document version. Estimate per MOD-222 with 900 input and 400 output tokens per chunk `[CAL]` until measured; cost class `paid` or `delegated`. |
| TIR-203 | Lazy (default): `lazy_promotion` applies the region-hit rule of TIR-120 to sources with chunks not yet extracted and enqueues `extract` for them, under TIR-121. Eager: one job over every unextracted chunk after the estimate, using the Batch API (MOD-194); ingestion then names `extract` for added chunks. |

### 9.2 Entity merging (`graph.entity_merging`)

1. **Blocking:** candidate pairs are new entities against all entities of a compatible type that share a name token present in under 1% `[CAL]` of entity names, or an acronym key, or are among the 5 `[CAL]` nearest by cosine of the `embed` vectors of name plus description (at least 0.85 `[CAL]`). At most 50 `[CAL]` pairs per entity.
2. **Score:** Jaro-Winkler of normalized names, description cosine, Jaccard of neighbour entities.
3. **Decide:** merge when Jaro-Winkler is at least 0.97 with equal types; reject when it is under 0.6 and cosine under 0.7 (all `[CAL]`); otherwise adjudicate.
4. **Adjudicate:** the `extract` role labels batched pairs `same`, `different` or `unsure` from names, types and descriptions; only `same` merges. Without an LLM the middle band is not merged.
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
| TIR-231 | A community's **key** is the SHA-256 of its level and its sorted canonical member `entity_id`s. A report is found by key. |
| TIR-232 | Lazy (default): a report is written on first use by global search, within that query's budget, or else by a background `community_reports` job enqueued under TIR-121, the query listing the missing report under `deeper`. Eager: one job writes reports for every community after the estimate, Batch API used. |
| TIR-233 | Reports are never edited. When membership changes the key changes and the old report is no longer found. When a member artifact changes, propagation stales the report (spec 01, section 9) and it is not used (DAT-164); the next use writes a new one and tombstones the old (DAT-165). |
| TIR-234 | Orphan collection: a report whose key is absent from the current communities for `tiers.t5.report_orphan_grace_days` (7 `[CAL]`) is tombstoned. Report artifacts and their links may be deleted at any time by `purge_summary_caches` (TIR-276); nothing depends on them. |

### 9.5 Global search (`query.global_search`)

1. **Select:** candidate reports are those matching the query (keyword and dense over report index text) and those of communities of entities in the base results' top 10. Starting at level 0, the `query_assist` role rates each candidate 0 to 10; children of communities rated at least `tiers.t5.select_min_rating` (5 `[CAL]`) are rated next; at most `tiers.t5.global_max_reports` (30 `[CAL]`) are selected. Missing reports are written on the way within budget (TIR-232).
2. **Map:** per batch of reports up to 8,000 `[CAL]` tokens, `summarize` returns points with an importance 0 to 100, each citing findings of the reports given.
3. **Reduce:** points sorted by importance up to `tiers.t5.reduce_max_tokens` (8,000 `[CAL]`); in answer mode `summarize` merges them.
4. **Cite or discard:** a point survives only when it resolves, through the cited findings, to at least one valid chunk citation.

| ID | Requirement |
|---|---|
| TIR-240 | `global_search` returns surviving points as `derived` candidates grounded in chunk spans, and the reports used as `artifact` candidates. With no surviving point it abstains (`none_relevant`): global search over summaries answered unanswerable questions correctly 19% of the time against 96% for plain retrieval `[LIT]` (research 01, section 4.1). |
| TIR-241 | Report selection is driven by the query and the base results; it is not a three-way router choosing between local, community and global modes (research 07, items 10 and 13). Spec 05 merges its candidates with the base results (MST-012). |

### 9.6 Follow-up sub-questions (`query.follow_ups`)

| ID | Requirement |
|---|---|
| TIR-245 | For a query spec 05 marks compound, the `query_assist` role reads the question and the top base results and writes at most `tiers.t5.follow_ups_max` (3 `[CAL]`) follow-up sub-questions (as in DRIFT). Each runs once through the base pipeline and `graph_walk`; results are fused by RRF with weight 0.5 `[CAL]` and labelled `follow_ups`. |
| TIR-246 | No recursion: a follow-up's results never produce further follow-ups. |

## 10. Host-delegated work items (spec 09, section 4)

Spec 09 owns the protocol; this table owns content. Inputs carry `chunk_id` or `artifact_id` and `text_sha256` (MOD-024). Query-time steps are never delegated.

| Role | Item | Instructions | Output shape | Validation beyond MOD-024 |
|---|---|---|---|---|
| `prefix` | One chunk with the 7.1 inputs | 7.1 | `prefix` (string) | TIR-110 |
| `extract` | One chunk with the 9.1 inputs; or up to 10 `[CAL]` merge pairs | 9.1; or 9.2 step 4 | `entities`, `relations` as 9.1; or per pair `label` (`same`, `different`, `unsure`) | TIR-200; labels from the list only |
| `summarize` | One community with the 9.4 inputs | 9.4 | `title`, `summary`, `findings` (`statement`, `citations` of `chunk_id` and `quote`), `rating` | TIR-230 |

| ID | Requirement |
|---|---|
| TIR-260 | Work items are created only by the jobs of TIR-114, TIR-203, 9.2 and TIR-232, after consent for `delegated` work (MOD-028); an accepted item goes through the same acceptance path as an API result. |

## 11. Hooks for escalation (spec 06)

| ID | Requirement |
|---|---|
| TIR-270 | `build_progress(corpus)` returns per asset (keyword, dense per space, prefixes, graph, communities, extraction, reports): units built, units wanted, share, running and queued jobs with estimates, counts by generator (TIR-020), and the last diagnostics (TIR-190). |
| TIR-271 | `build_subset(corpus, switch, source_ids, budget)` builds one asset for named sources only (a pilot) as the switch's normal job restricted to those sources, with its estimate first; retrievers then use the built part and report coverage. While the switch is off, what a pilot built is not used by live queries (MST-074). It is used by evaluation runs that turn the switch on for the run through `run_query` overrides (spec 05) and by spec 14's test-collection comparisons, and it is kept when the switch is later turned on, so the full build skips it. `lazy_promotion` runs only for a switch in `lazy` mode, so it never extends a pilot. |
| TIR-272 | `source_hits(corpus, since)` reads, through spec 14 (EVL-046), the distinct queries per source in which the source was hit (7.2). With the query log off there are no hit counts and lazy promotion does not run. |
| TIR-273 | `contribution_counts(corpus, since)` aggregates from the query log (spec 14) the evidence items each retriever and tier contributed, using the labels of TIR-002. |
| TIR-274 | `drop_asset(corpus, switch)` removes an asset only on request (D-036): keyword rows, a space (STO-107), prefixes from index text, graph rows, communities, or report caches; artifacts are tombstoned, not edited. |

## 12. Process memory and caches

| ID | Requirement |
|---|---|
| TIR-275 | Per corpus a process may keep: T0 term statistics, the graph projection, entity-name map and community membership (TIR-164), the report key map, and the fusion calibration. On an index-epoch change (STO-153) it drops all of them except the graph-derived ones, which it drops only when the graph generation changed (STO-154). |
| TIR-276 | This file owns two caches: community reports (artifacts, TIR-234) and the query-time LLM cache (sub-queries, phrasings, relevance tests, map points, hop queries), keyed by SHA-256 of prompt hash, model fingerprint, normalized query and input text hashes, kept `tiers.cache.ttl_days` (30 `[CAL]`) in the `llm_cache` table, with the text hash of every input chunk in `llm_cache_inputs` (spec 02, section 5). Both may be deleted at any time with nothing depending on them; entries whose inputs include a lost chunk are deleted by propagation (spec 01, section 9, step 8). |

## 13. Intellectual property (D-042, master spec section 12)

| ID | Requirement |
|---|---|
| TIR-280 | Retriever, job, switch, notice and configuration names are descriptive. Published methods (GraphRAG, LazyGraphRAG, HippoRAG, LinearRAG, Contextual Retrieval, DRIFT, IRCoT, RAG-Fusion) appear only as references in documentation. |
| TIR-281 | LLM-written text (prefixes, descriptions, reports, points) is stored only as derived artifacts or in the TIR-276 cache, never in graph tables, and no LLM answer is written back into the graph (TIR-140; research 07, item 12). |
| TIR-282 | No word2vec-style model is trained in the project (MST-143). The entity graph is a re-implementation from published papers; no GPL code (LinearRAG, `leidenalg`, `python-igraph`) is copied or bundled. |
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
| `tiers.t1.rrf_k`, `.rrf_weights` | int, table | 60 `[LIT]`; 1.0 each `[CAL]` | TIR-070. |
| `tiers.t1.convex_alpha` | float | written by calibration | TIR-071. |
| `tiers.t1.convex_min_labels` | int | 20 `[CAL]` | TIR-072. |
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
| `tiers.t4.ppr_damping`, `.ppr_tol`, `.ppr_max_iter` | float, float, int | 0.85, 1e-6 `[LIT]`; 50 `[CAL]` | TIR-160. |
| `tiers.t4.walk_k` | int | 30 `[CAL]` | TIR-162. |
| `tiers.t4.resolution_factor`, `.split_min_members`, `.max_levels` | float, int, int | 1.0, 200, 3 `[CAL]` | TIR-172, TIR-173. |
| `tiers.t4.recompute_change_share`, `.community_time_budget_s` | float, int | 0.1, 900 `[CAL]` | TIR-174. |
| `tiers.t4.relevance_gate` | text | `llm` | `llm` or `rerank` (TIR-186). |
| `tiers.t4.pass_chunks`, `.pass_chunks_per_community`, `.pass_zero_streak`, `.pass_test_budget`, `.map_max_chunks` | int | 100, 3, 3, 50, 30 `[CAL]` | 8.5. |
| `tiers.t4.diagnostics.*` | float | TIR-191 values `[CAL]` | Degenerate-graph flags. |
| `tiers.t5.entity_types` | list | 9.1 | Extraction types. |
| `tiers.t5.max_entities`, `.max_relations`, `.gleaning_rounds` | int | 20, 30, 0 `[CAL]` | 9.1. |
| `tiers.t5.merge.*` | float, int | 9.2 values `[CAL]` | Blocking and decision bands. |
| `tiers.t5.relation_weight` | float | 1.0 `[CAL]` | TIR-220. |
| `tiers.t5.report_input_max_tokens`, `.report_orphan_grace_days` | int | 8000, 7 `[CAL]` | 9.4. |
| `tiers.t5.select_min_rating`, `.global_max_reports`, `.reduce_max_tokens` | int | 5, 30, 8000 `[CAL]` | 9.5. |
| `tiers.t5.follow_ups_max` | int | 3 `[CAL]` | TIR-245. |
| `tiers.cache.ttl_days` | int | 30 `[CAL]` | TIR-276. |

## 15. Milestones and needs from other specs

| Milestone | Delivers |
|---|---|
| M1 | Sections 2 to 5 except calibration: retriever interface, indexing entry point, index text, section spans, T0 `scan`, `lexical`, `dense`, `hybrid` with `rrf`, `expand`, the embed job with reuse and coverage |
| M2 | T2: `rerank`, `multi_phrasing` with caller phrasings, `RetrievalStats` |
| M3 | `fusion_calibrate` and `convex` (needs spec 14 labels); backfill of a stronger embedder through the embed job (MOD-152) |
| M4 | T3: prefixes (API and host-delegated), `lazy_promotion`, LLM phrasings, `iterative`, the query-time LLM cache |
| M5 | T4: graph build, walk, communities, community pass, diagnostics, `ner` switch rebuild |
| M6 | T5: extraction, merging, relation-aware walk, reports, global search, follow-ups |

| Need | From | Met by |
|---|---|---|
| Indexing entry point inside the commit transaction with added and removed ids | Spec 03, ING-250 | TIR-025 |
| Indexing of `table_summary` and `figure_description` artifacts | ING-252, ING-145 | TIR-029; storage in STO-096, STO-108 |
| Index text from heading path, index header, prefix, text | ING-252, MST-064 | TIR-027 |
| Section spans from `parent_chunk_id` | Spec 03, section 22 | Section 3, TIR-035, TIR-080 |
| Job names enqueued when a switch is `eager` | ING-251 | TIR-026, TIR-028 |
| Reuse embeddings through `find_vector` and `copy_vector` | STO-102, STO-103 | TIR-060, 5.3 step 3 |
| Embed job batch size | STO-104 | TIR-028, `tiers.t1.embed_write_batch` |
| Field weights for the five keyword columns, with evidence for `ident` | Spec 02, section 6 | TIR-050 |
| Meaning of `graph_nodes` and `graph_edges`, M6 additions | Spec 02, section 5 | Section 8.1, TIR-201, TIR-210 |
| Summary caches deletable with nothing depending on them | STO open point 7; DAT section 9 step 8 | TIR-234, TIR-276 |
| What a process keeps per corpus and drops on epoch change | STO-153, STO-154 | TIR-275 |
| Scores are cosine because vectors are normalized | STO-100 | TIR-055 |
| Rule for rebuilding the graph on a `ner` switch | MOD-157 | TIR-153 |
| Content of host-delegated work items and their validation | Spec 09, section 4 | Section 10, TIR-110, TIR-200, TIR-230 |
| Behaviour when a role is `none` or missing | MOD-003 | TIR-010 to TIR-015 |
| Stored vectors per chunk for the evidence-pair cosine test | Spec 08, section 4.2 | TIR-055; read through `get_vectors` (STO-106) |

## Open points

1. **Query-time LLM role.** Settled, subject to the owner's confirmation: the master spec (section 7) now has the role `query_assist` for phrasings (TIR-101), hop queries (7.3), sub-queries and relevance tests (8.5), report selection ratings (9.5) and follow-ups (TIR-245). Spec 09 defaults it to the high-volume model. Map and reduce steps stay with `summarize`.
2. **Indexing derived artifacts.** Settled: spec 02 keys keyword rows and vectors by an index id that covers indexable artifacts (STO-096, STO-108), and `add` replaces an existing row (STO-109).
3. **Communities are graph rows, not `community` artifacts.** Settled: the master glossary and spec 01 no longer list `community` as an artifact kind. `entity` and `relation` artifacts hold only T5 LLM descriptions, and spec 02 lets `graph_nodes.ref` hold a community key.
4. **Graph generation.** Settled: spec 02 keeps `graph_generation` beside the index epoch (STO-154), and STO-153 keeps a projection whose generation is unchanged.
5. **Reading stored vectors.** Settled: `get_vectors` (STO-106).
6. **Query-time LLM cache table.** Settled: `llm_cache` and `llm_cache_inputs` (spec 02, section 5).
7. **Source hits.** Settled: spec 14 provides `source_hits` (EVL-046).
8. **Switch keys in configuration.** Settled: CFG-041 keeps the quoted form `tiers.switches."<switch>"`, for example `tiers.switches."index.dense"`.
9. **Unmeasured values.** The defaults for the community pass (test budget, chunks per community, zero streak) have no published value in the research. The research describes the method only from Microsoft's blog. Also unmeasured: GLiNER speed, the time to read graph edges from SQLite, NER time at 1M chunks (derived only), extraction token counts, and whether reranking on index text rather than `text` changes quality. Each is `[CAL]` until measured.
