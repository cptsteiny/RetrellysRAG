# 05 - Query pipeline

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-15 |
| Implements decisions | D-003, D-015 (retrieval weight), D-032 (fan-out, rank fusion, joint reranking, linked groups at query time), D-036 level 1, D-040 (explain mode, exact-match result cache), D-023 (answer mode); observes D-010, D-039, D-042 |
| Requirement prefix | `QRY` |
| Depends on | `00-master-spec.md`, `01-data-model-and-provenance.md`, `02-storage.md`, `04-retrieval-tiers.md`, `07-corpora-and-subscriptions.md`, `08-conflict-resolution.md`, `09-models-and-providers.md`, `14-evaluation-and-telemetry.md`; interfaces to 06, 10, 12, 13, 15 (section 16) |

## 1. Purpose

This subsystem answers one query. It resolves the agent's corpora, types the query's shape, runs each corpus's base retrieval, fuses the corpora by rank, reranks them together, checks whether the results look weak, runs deeper steps when the shape calls for them and a weak-result signal agrees, hands the evidence to conflict resolution and citation verification, and packages the result. In answer mode it also has an answer written, or tells the calling agent how to write one. It owns the tools `search`, `expand` and `related`, the result cache and explain mode. It decides no tier change (spec 06) and builds no index (spec 04). The evidence package shape and the shared vocabularies are master spec section 8; this file says how they are filled.

## 2. The pipeline

### 2.1 Request

| Field | Meaning | Default |
|---|---|---|
| `query` | Question text, at most `query.max_query_chars` | required |
| `corpora` | Restrict to these subscribed corpora | all resolved |
| `depth` | `fast`, `auto`, `deep` (master 8.4) | `query.depth` (project file may set `fast` or `auto`) |
| `mode` | `evidence`, `answer` | `evidence` |
| `shape` | Caller's shape hint (master 8.4) | none |
| `phrasings` | Caller-written alternative phrasings | empty |
| `as_of`, `resolution`, `detection` | MST-200; spec 08 10.1; per-call `conflicts.detection` (CFL-166) | none, `conflicts.resolution`, corpus value |
| `token_budget`, `result_size` | Package size limits (MST-085) | `query.token_budget`, `query.result_size` |
| `form`, `explain` | `compact` or `expanded`; trace on or off | `compact`, false |
| `budget_usd` | Per-query allowance for paid steps (section 5.2) | by depth |
| `steps` | Deeper steps the caller names explicitly (section 7.4) | empty |
| `cursor`, `task` | Next page; agent task label for the log (EVL-002) | none |

### 2.2 Stages in order

| # | Stage (telemetry name) | Does | Cost class |
|---|---|---|---|
| 1 | `resolve` | `resolve_subscriptions(context)` (spec 07, COR-114), apply `corpora`, access `see` (spec 07 section 13); read each corpus's tier and switches from spec 06 | `free` |
| 2 | `snapshot` | Per corpus, open a read transaction and read the index epoch and graph generation (STO-052, STO-152) | `free` |
| 3 | `cache` | Exact-match lookup (section 12) | `free` |
| 4 | `shape` | Shape typing (section 4) | `free`; `paid` with the LLM classifier |
| 5 | `embed_query` | One embedding per distinct `active` embedding fingerprint among the corpora, for the query, each phrasing and each sub-query (D-032) | `free` |
| 6 | spec 04 retriever names | Per corpus, the base pipeline: `scan` at T0, else `hybrid` (TIR, section 2.2); caller phrasings through `multi_phrasing` at `auto` and `deep` | `free` |
| 7 | `fuse` | Cross-corpus rank fusion with retrieval weights and the per-corpus floor (section 6) | `free` |
| 8 | `rerank` | Joint rerank of the pool (TIR-093) | `free` |
| 9 | `signals` | Weak-result signals and their firing (section 7) | `free` |
| 10 | `deeper` | Deeper steps; their candidates fused and reranked with the base results (section 8) | per step |
| 11 | `relevance` | Relevance bar, final order, parent expansion (TIR-080) | `free` |
| 12 | `conflict.*` | `analyze(items, context)` (spec 08) | per spec 08 |
| 13 | `verify` | Citation verification (spec 01 section 11) | `free` |
| 14 | `package`, `synthesize` | Package (section 10); answer (section 11) | `free`; `paid` for synthesis |
| 15 | after response | Log record, cache write, shadow hand-off (section 15) | `free` |

| ID | Requirement |
|---|---|
| QRY-001 | Stages run in the order of 2.2. Each stage emits one MST-110 event per corpus it touches, with the stage name above, `query_id`, tier, enabling switch, model, tokens, cost, latency, cache status, outcome and reason code. |
| QRY-002 | A stage runs on a corpus only when that corpus's switches allow it and the asset exists (MST-074, TIR-004). No stage reads a corpus outside the resolved set. |
| QRY-003 | Merge, never replace (MST-012): a deeper step adds a ranked list that is fused with the running list; no step removes a base candidate. Candidates leave only through the relevance bar (QRY-064) or near-duplicate collapse (QRY-123). |
| QRY-004 | Base retrieval of each corpus runs inside one read transaction (STO-052). Later stages that read the corpus open another. If the epoch read later differs, the package records the later epoch with `epoch_changed: true` (expanded) and the result is not cached (QRY-182). |
| QRY-005 | An abstaining stage or corpus (MST-013) does not stop the query. When no candidate passes the relevance bar in any corpus, the package has `evidence: []` and `confidence.level = none`. This is a result, not an error. |
| QRY-006 | A query stops starting new stages at `query.max_ms` (60,000 `[CAL]`, below the two-minute point at which Claude Code moves a tool call to the background, research 06 section 2). Skipped steps become `deeper` entries and notice `QRY_TIME_LIMIT` is added. |
| QRY-007 | Corpora are retrieved concurrently, at most `query.parallel_corpora` (4 `[CAL]`) at once. Fusion waits for all of them. |

## 3. Query normalization and the stop-word list

| ID | Requirement |
|---|---|
| QRY-010 | **Normalized text** (spec 14 section 3.2, golden ids): Unicode NFKC, lower case, split on non-alphanumeric characters, stop words removed, no stemming. **Cache text** (section 12): NFKC, trimmed, internal whitespace collapsed, case kept. |
| QRY-011 | The stop-word list is the Snowball English list (BSD-3-Clause) bundled as `query/stopwords_en.txt` with a version number. `query.normalize.stopwords_extra` adds words. The list is used for normalization only, never for keyword search (spec 04 builds its own expression) or shape rules. Queries in other languages get no stop-word removal. |
| QRY-012 | An empty query after trimming returns `QRY_EMPTY_QUERY`; one longer than `query.max_query_chars` (2,000 `[CAL]`) returns `QRY_QUERY_TOO_LONG`. |

## 4. Query shape

### 4.1 Sources, in priority order

| Source (`shape.source`, EVL vocabulary) | When used | Confidence |
|---|---|---|
| `hint` | The caller passed `shape` | 1.0 |
| `rules` | Always computed; used when no hint | 4.3 |
| `classifier` | Later releases: a local model assigned to `classify` (`ClassifyProvider` task `shape`, MOD-003). Its result replaces the rules' when its confidence is higher | the model's |
| `llm` | `classify` assigned to a `TextProvider`, rule confidence below `query.shape.llm_below` (0.5 `[CAL]`), and the query may spend (5.2) | the model's, capped at 0.9 `[CAL]` |

| ID | Requirement |
|---|---|
| QRY-020 | The first release ships the rules only (spec 09, section 2.1). The LLM classifier arrives with text providers (M4). No learned router chooses among retrieval steps (D-036); the shape only opens the possibility of a deeper step (section 8). |
| QRY-021 | Rules are computed and logged for every query, including hinted ones, so the hint's agreement with the rules can be measured. |
| QRY-022 | The LLM classifier receives the query text and the shape definitions only, never document text. When every searched corpus has cloud permission `local_only`, it uses only a local provider. Its output `{shape, confidence}` is parsed under MOD-195; a failure leaves the rule result in place. A call of about 300 input and 20 output tokens costs about $0.00004 on the Haiku default (derived from the `[LIT]` prices of MOD-222). |
| QRY-023 | Published accuracy of query-type classifiers ranges from 54.52% (a three-class T5-large classifier) to 93.2% in-distribution (TF-IDF with a linear model), with the low end expected on a user's own queries `[LIT]` (research 05, section 1.4). The plugin claims no accuracy of its own; spec 14 measures it per corpus (`classify` role test, macro F1). Explain mode states this range. |

### 4.2 Features

An **entity mention** in the query is any of: a double- or back-quoted phrase; a capitalized run of two or more words not at sentence start; an all-capitals token of two or more letters; an identifier with `_`, a dot between letters, or an inner capital (`camelCase`); a match of a query n-gram (up to 4 tokens) in the entity-name map of a searched corpus where the T4 graph exists (spec 04, TIR-164). A **date expression** is an ISO date or year-month, a month name with a year, a year from 1900 to 2099, or `Q1` to `Q4` with a year.

### 4.3 Rules

Each rule adds its weight to one shape when it matches. All weights and all counts in the table (title length, number of entity mentions) are `[CAL]`; research 05 (section 1.4) lists these feature kinds without values.

| Shape | Rule | Weight |
|---|---|---|
| `whole_document` | W1: a `kb://` address, or a file name ending in a known extension (`.md`, `.txt`, `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.html`, `.ipynb`, source-code extensions of spec 03) | 0.6 |
| | W2: `(whole|entire|full|complete) (document|file|report|paper|spec|chapter|section)`, or `(summari[sz]e|summary of|outline|walk me through) (this|the|that) (document|file|report|paper|spec|chapter|section)` | 0.9 |
| | W3: the normalized query contains the normalized title (3 tokens or more) of a current source in a searched corpus | 0.6 |
| `global` | G1: `(main|key|common|recurring|overall|major) (themes|topics|issues|findings|points|trends|risks|decisions)` | 0.9 |
| | G2: `(across|throughout|in) (all|every|the whole) (documents|files|notes|sources|docs|corpus|repository|codebase)` | 0.8 |
| | G3: starts with `list`, `enumerate`, `give an overview`, `what are all`, `how many`, and W1 to W3 do not match | 0.6 |
| `temporal` | T1: a date expression | 0.6 |
| | T2: `latest`, `newest`, `most recent`, `current`, `as of`, `since`, `before`, `after`, `until`, `last (week|month|quarter|year)`, `changed`, `history of`, `when (did|was|were)` | 0.6 |
| | T3: `as_of` passed | 0.9 |
| `comparative` | C1: `compare`, `comparison`, `versus`, `vs`, `difference(s) between`, `differ`, `contrast`, `pros and cons`, `trade-off(s)`, `similarities`, `better than`, `worse than` | 0.7 |
| | C2: C1 and two or more entity mentions | 0.9 |
| `multi_entity` | M1: two or more entity mentions and one of `and`, `between`, `relationship`, `related`, `connect`, `link`, `both`, `affect`, `depend`, `interact`, `cause` | 0.7 |
| | M2: three or more entity mentions, or a wh-word followed later by a relative clause (`that`, `which`, `who`, `whose`) holding a different entity mention | 0.7 |

**Scoring.** A shape's score is its highest matched weight plus 0.05 for each further matched rule of that shape, at most 0.95 `[CAL]`. The primary shape is the highest score; ties go in the order `whole_document`, `comparative`, `global`, `multi_entity`, `temporal`. With no match the shape is `lookup` at confidence 0.5 `[CAL]`. Otherwise confidence is `s1 - 0.5 * s2`, at least 0.3 `[CAL]`, where `s2` is the runner-up score; `multi_entity` is not counted as runner-up of `comparative`, and `temporal` is not counted as runner-up of any shape scoring 0.6 or more, because each is implied by or combines with the other. **Secondary shapes** (`also`) are the other shapes scoring 0.6 or more.

| ID | Requirement |
|---|---|
| QRY-025 | The result is `ShapeResult {shape, source, confidence, also, rules_matched, compound, date_range}`. Each rule above has a fixture query in `fx-shape` (spec 14) that matches it and one that does not. |
| QRY-026 | **Compound** (TIR-245): the shape is `multi_entity` or `comparative` and the query has two or more question marks, or two or more clauses each led by a wh-word and joined by `and` or `;`, or three or more entity mentions. |
| QRY-027 | `date_range` is extracted whenever T1 or T2 matches: an exact date or year gives that period; `since X` gives X to today; `before X` gives open to X; `latest`, `current`, `newest` give `recent` with no bound. It feeds the `date_aware` step only (8.2), never `as_of`. |

## 5. Depth and the per-query budget

### 5.1 What runs at each depth

| Stage or step | `fast` | `auto` (default) | `deep` |
|---|---|---|---|
| Shape rules | yes | yes | yes |
| LLM classifier | no | only with `budget_usd` | yes, within budget |
| Base retrieval, fusion, relevance bar | yes | yes | yes |
| Caller phrasings (`multi_phrasing`) | no | yes | yes |
| Joint rerank | no | yes | yes |
| Signals computed and logged | yes | yes | yes |
| Signals open deeper steps | no | yes | yes |
| Free deeper steps (rule of 8.1) | no | the first available step of the shape's row | every available step of the row, in order |
| Paid deeper steps | no | only with `budget_usd` | yes, within budget |
| Conflict detection level | `free` (CFL-166) | corpus or call value | corpus or call value |
| Verification, packaging | yes | yes | yes |

### 5.2 Spend allowance

| ID | Requirement |
|---|---|
| QRY-040 | The **spend allowance** of a query is: `fast`, 0; `auto`, the caller's `budget_usd` or else `query.budget.auto_usd` (0 `[CAL]`); `deep`, the caller's `budget_usd` or else `query.budget.deep_usd` (0.05 `[CAL]`). A caller value is clamped to `query.budget.max_usd` (0.50 `[CAL]`). LLM calls are also capped at `query.budget.max_llm_calls` (60 `[CAL]`) and paid steps at `query.budget.paid_max_ms` (30,000 `[CAL]`). Answer-mode synthesis has its own allowance (QRY-162). |
| QRY-041 | Before each paid step this file computes the step's worst-case cost with spec 09's `estimate` (MOD-222) and calls spec 13's `authorize_query_spend(context, corpora, usd)`. The step runs only when the estimate fits the remaining allowance and spec 13 answers `allowed`. Spec 04's retrievers also refuse on their own `Budget` (TIR-005); this file passes the remaining allowance as `Budget.max_usd` and `max_llm_calls`. |
| QRY-042 | When the allowance or spec 13's cap is exhausted, the step does not run, a `deeper` entry names it with `needs: budget` and its estimate, and notice `QRY_BUDGET_EXHAUSTED` is added. Spent amounts are reported to spec 13 per corpus and role after each step. |
| QRY-043 | A paid step never waits for host-delegated work (MOD-029, TIR-181). A role assigned to `host_delegated` counts as unavailable for query-time steps. |
| QRY-044 | Paid steps that send a corpus's text to a cloud provider check that corpus's cloud permission through spec 15 first (TIR-006); a refused or `unset` permission skips the step with notice `QRY_CLOUD_NOT_PERMITTED` and a `deeper` entry. |

## 6. Cross-corpus fusion and joint reranking

| ID | Requirement |
|---|---|
| QRY-050 | **Embedding once per model.** The query, phrasings and sub-queries are embedded once per distinct `active` embedding fingerprint among the searched corpora (D-032), batched, and passed as `RetrievalRequest.query_vectors`. Vectors are kept in process memory, keyed by fingerprint and cache text, for `query.session.vector_ttl_s` (600 `[CAL]`). |
| QRY-051 | **Per-corpus request.** Each corpus gets `k` = `tiers.t1.fused_k`, the `as_of` version set (QRY-054), the remaining spend allowance, the caller's phrasings and, at T0, `token_budget` = the query's token budget. |
| QRY-052 | **Rank fusion** (never raw score, D-032). Each corpus contributes its ranked base list. An item at rank `r` (from 1) in corpus `c` scores `1 / (k + 1 + (r - 1) / w_c)`, with `k` = `tiers.t1.rrf_k` (60 `[LIT]`, research 01 section 2.2) and `w_c` the applied retrieval weight. Scaling the rank rather than multiplying the score keeps a weight of 2 from lifting a corpus's 60th result above another's first, the drowning pitfall (research 02, section 6.3, pitfall 1). |
| QRY-053 | **Weight clamp.** The applied weight is the subscription's `retrieval_weight` clamped to `query.fusion.weight_min` and `query.fusion.weight_max` (0.5 and 2.0 `[CAL]`, the range research 02 section 6.3 suggests). The stored value is unchanged (COR-120); the expanded form shows requested and applied weight. The trust tier is never read by any stage of this file (CFL-116). |
| QRY-054 | **`as_of`.** Per corpus, the allowed version set holds, per source, the newest retained version whose date chosen by spec 08 (`choose_document_date`, CFL-102) is on or before `as_of`, else its `ingested_at` with `date_basis = ingested_at` (DAT-078). It is computed once per (corpus, epoch, `as_of`) and kept in process memory. Without searchable history the current versions are filtered and the DAT-079 notice is added. |
| QRY-055 | **Candidate pool and floor.** The pool for reranking is the top `tiers.t2.rerank_n` (by hardware profile, TIR-090) of the fused list, plus, for each corpus with any candidate, its best candidates until it has at least `query.fusion.min_per_corpus` (3 `[CAL]`) in the pool. When corpora times the floor exceeds the pool size, the floor becomes `max(1, floor(pool / corpora))`. The floor applies to the pool only, never to final results (D-032). |
| QRY-056 | **Joint rerank** (from T2). The pool's candidates of corpora with `rerank.enabled` are scored together by spec 04's `rerank` stage (TIR-090 to TIR-093). Reranked candidates are reordered among the positions they held in the fused list; candidates of corpora without reranking keep their positions. |
| QRY-057 | Among reranked candidates the final key is the rerank logit plus `ln(w_c)`, so the weight multiplies the odds by at most 2 `[CAL]` (research 02, section 6.3: rerank the union to get comparable scores, then apply the weight). |
| QRY-058 | When corpora use different `rerank` fingerprints (a per-corpus override, MST-076), each fingerprint group is reranked separately and the groups' reranked orders are merged by QRY-052 with notice `QRY_RERANK_SPLIT`. |
| QRY-059 | With one corpus, fusion is the identity and only the floor and rerank apply. |

**Relevance bar** (D-032: final results must clear it).

| ID | Requirement |
|---|---|
| QRY-064 | A candidate is kept when one holds: (a) it was reranked and its rerank probability is at least `query.relevance.min_rerank_prob` (0.05 `[CAL]`; reranker scores are uncalibrated, research 05 section 1.2); (b) it was not reranked and it was found by both keyword and dense search; (c) not reranked, keyword only, with `bm25` at least `query.relevance.bm25_ratio` (0.3 `[CAL]`) of the corpus's top `bm25` for the query; (d) not reranked, dense only, with cosine at least `query.relevance.dense_ratio` (0.8 `[CAL]`) of the corpus's top cosine; (e) a T0 span with `bm25` meeting (c); (f) from `graph_walk` within its top `query.relevance.walk_top` (10 `[CAL]`); (g) a `derived` candidate that survived cite-or-discard (TIR-180, TIR-240). |
| QRY-065 | Candidates added by the floor that fail the bar are dropped. The final order is the reranked or fused order of the kept candidates. |

## 7. Weak-result signals and confidence

### 7.1 Signals

All values come from `RetrievalStats` (TIR-105) and candidate scores, per corpus, before cross-corpus fusion (EVL-111). No signal uses a fused score.

| Name | Raw value | Basis | Higher is worse |
|---|---|---|---|
| `top_rerank` | Highest rerank probability among the corpus's candidates | joint rerank | false |
| `rerank_gap` | First minus second rerank probability | joint rerank | false |
| `rerank_top5_mean` | Mean rerank probability of the corpus's top 5 | joint rerank | false |
| `top_dense` | Highest dense cosine | dense list | false |
| `dense_gap` | First minus second dense cosine | dense list | false |
| `dense_spread` | Standard deviation of the 10 highest dense cosines among candidates (research 05, section 1.2, `dense_variance`) | dense list | null (spec 14 fits it) |
| `top_bm25` | Highest `bm25`, 0 when the keyword list is empty | keyword list or T0 scan | false |
| `lex_dense_overlap` | Share of shared chunks in the keyword and dense top 10 | both lists | false |
| `requery` | 1 when this query is a `reformulation` of an earlier query of the session (spec 14 section 3.2 definition and keys), else 0 | session | true |
| `deeper_request` | 1 when an earlier query of the session within `evaluation.signals.requery_window_s` has equal normalized text and a lower depth, or the caller names a step from its `deeper` list, or an `expand` at level 2 or 3 was made on one of its items; else 0 | session | true |

| ID | Requirement |
|---|---|
| QRY-070 | Each signal yields `SignalValue {corpus, name, raw, basis, higher_is_worse, percentile, threshold, state, fired, suppressed}`. `signal_definitions()` returns the table above, so spec 14 reads the orientation (EVL section 7.2, step 2). |
| QRY-071 | Raw values are computed and logged for every query on every corpus, whatever the depth or switch (spec 14 needs history before a corpus reaches T2). With `query.weak_result_signals` off for a corpus, its signals have `state = off`, never fire and do not affect confidence. |
| QRY-072 | The session keeps in process memory its last `query.session.recent_queries` (20 `[CAL]`) queries (normalized text, parameters, time, corpora, item ids) for `requery` and `deeper_request`. Nothing of it is written to disk by this file. |

### 7.2 Firing

| State | When | A signal fires when |
|---|---|---|
| `cold` | Fewer than `query.signals.cold_start_queries` (100 `[LIT]`, D-036 and research 05 section 6.3) live queries are logged for the corpus (spec 14 `live_query_count`) | Fixed conservative rules: `top_rerank` below `query.signals.cold_top_rerank` (0.10 `[CAL]`); `top_bm25` equal to 0 and `top_dense` absent; `requery` or `deeper_request` equal to 1. No other signal fires. |
| `percentile` | Past cold start | Its value lies in the worst `query.signals.fire_percentile` (10% `[CAL]`; research 05 section 6.1 proposes the bottom decile) of the corpus's last `query.signals.history_size` (1,000 `[CAL]`) live values (spec 14 `signal_history`), oriented by `higher_is_worse`. A signal with orientation null fires only after spec 14 has fitted one. Behaviour signals fire at 1. |
| `suppressed` | Spec 06 reports the signal's validation as `validated = false` and not stale (EVL-110, EVL-112) | Never. It is still computed and logged, with `suppressed = not_predictive`. |

| ID | Requirement |
|---|---|
| QRY-075 | **Keep-only-if-predictive gate.** A signal shown not predictive on the corpus's own labels never fires. A signal with no validation yet (`null`, `insufficient_data`) or a `stale` one follows the `cold` or `percentile` rule. Spec 06 owns when validation is rerun; this file reads `signal_trust(corpus, signal)` from spec 06 at each query. |
| QRY-076 | No signal triggers anything on its own. A signal only corroborates a shape (8.1, MST-015). |

### 7.3 Confidence

| ID | Requirement |
|---|---|
| QRY-078 | `confidence.level` (MST-081): `none` when no candidate passes the relevance bar; `weak` when any reason below holds; `strong` otherwise. |
| QRY-079 | Reasons (codes in `confidence.reasons`): `low_score` (`top_rerank` or `top_dense` fires when re-evaluated on the final list's top item with the same state and threshold); `small_gap` (`rerank_gap` or `dense_gap` fires on the final list); `low_agreement` (`lex_dense_overlap` fired for the corpus of the top item); `requery`; `deeper_request`; `few_results` (fewer than `query.confidence.min_items`, 2 `[CAL]`, items pass the bar); `partial_index` (a contributing corpus has dense coverage below `query.confidence.min_coverage`, 0.5 `[CAL]`); `deeper_not_run` (the shape's step did not run for budget, time, tier or permission while a signal fired). A base weakness repaired by a deeper step (the final top item clears the threshold) gives no `low_score` reason; explain mode records it as `repaired_by`. |
| QRY-080 | With signals off for every contributing corpus, the level is `strong` or `none` only, and the expanded form says `signals: off`. |

## 8. Deeper steps

### 8.1 The rule

A deeper step runs on a corpus when all hold: (1) the depth allows it (5.1); (2) the shape (primary, or `temporal` in `also` for `date_aware`) lists it in 8.2; (3) at least one signal of that corpus fired, or a query-level behaviour signal fired; (4) the corpus's switches and assets allow it (QRY-002); (5) for a paid step, QRY-041 to QRY-044 allow it.

### 8.2 Shape to step (cheapest first in each row)

| Shape | Steps | Implemented by | Cost class |
|---|---|---|---|
| `lookup` | `multi_phrasing` | spec 04 `multi_phrasing` with `query_assist` phrasings; caller phrasings already ran in stage 6, so this step exists only in its paid form | `paid` |
| `multi_entity` | `graph_walk`, `iterative`, `follow_ups` | spec 04: walk (T4, free; relation-aware at T5); iterative with bridge terms (free) or LLM hop queries (paid); follow-ups only when compound (T5, paid) | `free`, `free` / `paid`, `paid` |
| `global` | `source_diversity`, `community_pass`, `global_search` | this file (below); spec 04 community pass with the rerank gate (free) or LLM tests (paid, TIR-186); spec 04 global search (T5, paid) | `free`, `free` / `paid`, `paid` |
| `whole_document` | `parent_expand` | spec 04 `section_span` (TIR-035): level 3 when W1 or W3 matched, else level 2, for the top `query.deeper.expand_items` (2 `[CAL]`) items | `free` |
| `temporal` | `date_aware` | this file (below) | `free` |
| `comparative` | `sub_queries`, `follow_ups` | spec 04 `multi_phrasing` given rule-split sub-queries (free) or `query_assist` sub-queries (paid); follow-ups when compound | `free` / `paid`, `paid` |

**`source_diversity`.** Raise the corpus's `k` to twice `tiers.t1.fused_k` and keep at most `query.deeper.per_source_max` (2 `[CAL]`) candidates per source, so a corpus-wide question sees many documents. **`date_aware`.** From the pool, a list ordered by match to `date_range` (inside the range first, then by distance; for `recent`, newest first) using spec 08's chosen date; undated items are left out of this list only. **Rule-split sub-queries.** For `compare A and B (in|on|for) X` or `A vs B`: one sub-query per entity mention, each with the remaining non-entity content words; at most `tiers.t2.max_phrasings`.

| ID | Requirement |
|---|---|
| QRY-090 | Steps run in row order. At `auto` only the first available step of the row runs; at `deep` every available step runs while time and spend allow. A step that is unavailable (switch off, asset unbuilt, role missing) is skipped and listed in `deeper` with what it needs. |
| QRY-091 | Each step's ranked list is fused into the corpus's running list by RRF with the base list weighted `query.deeper.base_weight` (1.0 `[CAL]`) and the step's list `query.deeper.step_weight` (1.0 `[CAL]`); then QRY-052 to QRY-057 run again. Candidates already reranked keep their scores; only new ones are scored, within the rerank time budget (TIR-092). |
| QRY-092 | The shape picks the step; nothing selects among "local", "community" and "global" modes (master section 12; research 07, items 10 and 13). Graph-based steps add candidates to the base results like any other step (TIR-241). |
| QRY-093 | **`found_by`.** Every item records each (tier, stage) whose own candidate list held it, with its rank there: `lexical`, `dense`, `hybrid`, `scan`, `multi_phrasing`, `rerank`, each deeper step, and `bridge` for linked seeds. **`contributing_tier`** is the lowest tier among its `found_by` stages, so an item found by base search and by the walk is credited to T1 (EVL-045). |
| QRY-094 | **`ranked_by_tier`.** Per corpus, the top 20 `chunk_id`s (the depth spec 14 stores, EVL-043) of each list the pipeline computed anyway: T0 or T1 (the base list before rerank), T2 (after joint rerank, before deeper steps), and after each higher tier's steps were fused. No list is computed only for this purpose. |
| QRY-095 | **`deeper`** (MST-084) lists, best first and at most `query.deeper.max_listed` (5 `[CAL]`), the steps of the shape's row that did not run: `step`, `corpus`, `tier`, `reason` (`depth`, `budget`, `signals_strong`, `switch_off`, `asset_unbuilt`, `tier`, `permission`, `time`, `role_missing`), `needs` (`depth: deep`, `budget_usd`, `tier: T<n>`, `provider`), and an estimate of cost and time. Entries that retrievers return (TIR-005) are merged. |

### 8.3 Steps the caller names

| ID | Requirement |
|---|---|
| QRY-097 | `steps` names deeper steps from the 8.2 vocabulary. A named step runs without conditions (2) and (3) of 8.1, still under (1), (4) and (5); it is the caller's explicit choice, like a manual escalation (D-010), and is logged as `deeper_request`. An unknown name returns `QRY_STEP_UNKNOWN`. |

## 9. Linked groups at query time

| ID | Requirement |
|---|---|
| QRY-110 | For each group from `groups_for(resolved)` (COR-201) with two or more members present, when `graph_walk` runs in one member under 8.1, it runs in every present member whose graph is built. |
| QRY-111 | **Cross seeds.** For members A and B with `bridge_allowed(A, B)` true (COR-200), the entities of A found for this query (its query-entity matches plus the entities of its top `query.links.seed_passages`, 5 `[CAL]`, base passages, through spec 04's `entities_for(corpus, chunk_ids)`) minus `excluded_names` are passed to B's walk as `Seed` with `origin_corpus = A` and weight `query.links.seed_weight` (0.5 `[CAL]`) times their weight in A. A's own walk uses B's seeds the same way. |
| QRY-112 | Bridging changes seeds only. No candidate moves between corpora and no graph is joined. Items reached through a cross seed carry `bridge` in `found_by`; explain mode lists `bridged_seeds` with their origin corpus. |
| QRY-113 | `search_with_links(query, resolved, groups_override)` (called by spec 07, helper 4) runs one query with `origin = eval`, the result cache bypassed and the groups replaced, runs `graph_walk` in every present member with a graph regardless of signals, and returns the ranked lists, `bridged_seeds`, confidence and per-item `found_by`. It makes no paid call. |

## 10. Packaging

### 10.1 Steps

1. Take the final list. Drop items that break DAT-250 or DAT-252 (logged at error). Drop `stale` artifacts unless `query.stale_derived = flag` (DAT-164); tombstoned artifacts never appear.
2. With `retrieve.parent_expansion` on, apply spec 04's `expand` (TIR-080).
3. Take the next `result_size` plus `query.package.slack` (4 `[CAL]`) items, at most `conflicts.top_n`, and call `analyze(items, context)` (spec 08), passing for a later page the earlier pages' items too (CFL-001).
4. Collapse near-duplicates with the duplicate groups `analyze` returns (CFL-010 to CFL-013): only the representative is an item; its expanded form lists the copies' addresses.
5. Build each item's citation fields from spec 01 (section 10): label, `kind`, `text` (DAT-198), `source`, `where`, `doc_date` (spec 08's chosen date), `conflicts`; derived items with `derived_kind` and `grounding` (DAT-196).
6. Run verification (spec 01, section 11) for the distinct source versions of the page.
7. Add items best first while the token count fits `token_budget`. An item that does not fit is cut at a sentence boundary when at least `query.package.min_item_tokens` (80 `[CAL]`) remain, with `truncated: true`; otherwise packaging stops and sets `next_cursor`.
8. Fill `corpora` (contributed counts), `conflicts`, `confidence`, `notices`, `deeper`. Wrap document text (QRY-126).

| ID | Requirement |
|---|---|
| QRY-120 | Defaults: `query.result_size` 8 `[CAL]`, `query.token_budget` 4,000 `[CAL]` (MST-085). A caller budget above `query.max_token_budget` (9,000 `[CAL]`) is clamped, keeping a package under the 10,000-token warning of Claude Code tool results `[LIT]` (research 06, section 2). |
| QRY-121 | Token counts of chunk text use the stored `token_count` (sizing tokenizer); every other field is counted at 4 characters per token `[CAL]`. |
| QRY-122 | Labels `E1`... are unique within a query across pages (DAT-191). `next_cursor` is opaque and encodes `query_id`, offset and the cache key; a later page is served from the result cache entry (section 12). If the entry is gone or an epoch changed, the call returns `QRY_CURSOR_EXPIRED` with the hint to run the query again. |
| QRY-123 | Near-duplicate collapse uses only spec 08's groups. This file defines no second method. |
| QRY-124 | The compact form carries only master 8.1 fields. The expanded form adds, per item, `retrieval` (`rank`, scores per stage, `found_by`, `contributing_tier`, weight requested and applied) beside spec 01's fields, and at package level a `query` block (shape, source, confidence, `also`, depth, mode, steps run per corpus, signals, spend, cache status, latency), each corpus's index epoch (MST-088), and `ranked_by_tier`. |
| QRY-125 | Notices from every subsystem are merged; each (`code`, `corpus`) appears once per session (MST-083, MST-201). Spec 06's pending recommendations for searched corpora come from `escalation_notices(corpus)`. |
| QRY-126 | Every string taken from document content that the package returns (item `text`, `title`, `heading_path` entries, grounding text, `withheld` quotes) goes through spec 15's untrusted-content envelope (MST-086). Spec 15 decides the wrapping form. |

## 11. Answer mode

### 11.1 Choosing the path

| Condition | Result |
|---|---|
| `confidence.level = none` | Abstain without a model call: `answer.status = insufficient`. |
| `synthesize` is `none`, missing, or `host_delegated` | **Caller writes the answer**: evidence plus `answer.status = delegated_to_caller` and `answer.instructions`. |
| Any evidence item's corpus has cloud permission other than `allow` and the `synthesize` provider is a cloud provider | Caller writes the answer, notice `QRY_CLOUD_NOT_PERMITTED` (D-039; spec 15 runs the first-need prompt for `unset` where the host can ask). |
| The estimate exceeds the synthesis allowance or spec 13 refuses | Caller writes the answer, notice `QRY_BUDGET_EXHAUSTED`. |
| Otherwise | Synthesis by the `synthesize` role (11.2). |

| ID | Requirement |
|---|---|
| QRY-160 | `answer` is an object added to the package in answer mode: `status` (`answered`, `partial`, `insufficient`, `delegated_to_caller`), `text`, `sentences` (each with `text`, `cites` as evidence labels, `supported`), `dropped` (count and reasons), `conflicts_presented`, `model` fingerprint, `cost`, and for the caller path `instructions`. |
| QRY-161 | `instructions` is a fixed, versioned template (hash recorded) with no document text: answer only from the evidence; cite a label after every sentence; when a conflict has a `preferred` claim, state it and mention the other with its reason; when it has none, present both; when confidence is `weak`, say what is uncertain; when the evidence does not answer the question, say so. |
| QRY-162 | Synthesis allowance: `query.answer.max_usd` (0.10 `[CAL]`), separate from the step allowance and authorized through QRY-041. A typical call of about 4,400 input and 600 output tokens costs about $0.015 on Sonnet 5.5 at $2 / $10 per million tokens (derived from `[LIT]` prices, research 03 section 6.1). |
| QRY-163 | Synthesis input: the top `query.answer.max_items` (12 `[CAL]`) items within `query.answer.max_input_tokens` (12,000 `[CAL]`), each labelled, inside the envelope; the query; the conflict records with resolved status, preferred label and reason, and no raw dates or trust tiers (CFL-182). The returned package contains every item the answer cites, then fills to the token budget. |

### 11.2 Synthesis and checking

| ID | Requirement |
|---|---|
| QRY-165 | **Anthropic provider.** Evidence is sent as search-result blocks (`source` = the item's address, `title`, `content` = item text) with citations enabled; each citation's `search_result_index` maps to a label. Structured output is not requested on this call, because the citations feature cannot be combined with structured outputs (research 02, section 7.2). The first line of the reply is `STATUS: answered`, `partial` or `insufficient`; parsing tolerates its absence (MST-042) and then reads `answered`. |
| QRY-166 | **Other providers** (`openai_compatible`, local): cite by label with structured output (MOD-196): `{status, sentences: [{text, cites: [label], quotes: [text]}]}`, validated under MOD-195. |
| QRY-167 | **Check.** A sentence is supported when it cites at least one label given in the input and each quote (the API's cited text, or the model's `quotes`) occurs in the cited item's text after whitespace normalization. With `query.answer.check = nli` and a usable `nli` model, it must also have P(entailment) at least 0.5 `[CAL]` against a sentence of a cited item, within `query.answer.check_ms` (2,000 `[CAL]`). |
| QRY-168 | Unsupported sentences are dropped under `query.answer.unsupported = drop` (default) or kept with `supported: false` under `flag`. When no supported sentence remains, `status` becomes `insufficient` and `text` says the subscribed corpora do not contain enough evidence. |
| QRY-169 | **Conflicts.** For each conflict with members among the cited items and no preferred claim, if the answer cites only one side, a fixed sentence is appended: "Sources disagree on this point; see K<n>." `conflicts_presented` lists every conflict whose members the answer cites. |
| QRY-170 | **T0, whole corpus in the prompt** (D-022). When every searched corpus is T0, their total tokens fit `tiers.t0.max_corpus_tokens` (200,000 `[LIT]`, research 01 section 1 item 7) and the `synthesize` model's context limit (catalog) less 8,000 `[CAL]` tokens, and the estimate fits the synthesis allowance, the synthesis input is every document from `scan` (TIR-040), with the corpus block as a cached prefix (MOD-012). Otherwise T0 corpora contribute their scan results as in evidence mode. About 200,000 input tokens cost $0.40 uncached on Sonnet 5.5 (derived from `[LIT]` prices), above the default allowance, so this path needs a caller `budget_usd`. |
| QRY-171 | The answer text is model output derived from document text. It is returned inside the envelope with `generated: true`, and is never presented as source text. |

## 12. Caches

### 12.1 Exact-match result cache (D-040)

**Key**: SHA-256 of canonical JSON of: cache text; `depth`, `mode`, `shape` hint, `phrasings`, `as_of`, `resolution`, `detection`, `steps`, the spend allowance and synthesis allowance; the resolver `fingerprint` (COR-114); per searched corpus its `corpus_uid`, index epoch and graph generation; the hash of every effective `query.*`, `conflicts.*` and `tiers.*` value not stored in a corpus; the fingerprints of the roles `embed`, `rerank`, `nli`, `classify`, `query_assist`, `synthesize`; the plugin version. Token budget, form, cursor and `task` are not in the key.

**Value**: the final ranked list with scores, `found_by`, `ranked_by_tier`, signals, shape, confidence, conflict records, `deeper`, the answer object and costs. Not stored: verification (recomputed), notices, labels beyond the cached pages, `query_id`.

| ID | Requirement |
|---|---|
| QRY-180 | **Where.** Two levels. (1) A process-memory LRU of `query.cache.memory_entries` (256 `[CAL]`). (2) A table `result_cache` (`cache_key`, `home_epoch`, `epochs_json`, `created_at`, `last_used_at`, `value_z`) in the `corpus.db` of the searched corpus with the smallest `corpus_uid`, written by a no-wait write (STO-055) from any process. The table holds identifiers, scores and the answer text; never query text. |
| QRY-181 | **Hit.** A hit gets a new `query_id`, re-runs verification (DAT-210, a stat per source version), makes no model call, rebuilds the package for the requested form and budget, and is logged with `cache_status = hit` (EVL-001). Hits are not shadow-sampled (EVL-040). |
| QRY-182 | **Not cached:** errors; `origin` `eval` or `shadow` (which also bypass reads); `explain = true` (the trace must describe a real run, so it bypasses reads too); queries whose epoch changed during the run (QRY-004); queries that hit `QRY_TIME_LIMIT`. |
| QRY-183 | **Invalidation.** Entries never match after any searched corpus's epoch changes, since the epoch is in the key. On an epoch change a process drops its memory entries for that corpus (STO-153). The lease holder's housekeeping deletes rows whose `home_epoch` is below the current epoch, older than `query.cache.ttl_hours` (24 `[CAL]`), or beyond `query.cache.max_rows` (2,000 `[CAL]`), least recently used first. |
| QRY-184 | Nothing depends on the cache. Any row or the whole table may be deleted at any time. `result_cache` is always among the `empty_tables` of a copy (STO-300): snapshots and exports never carry it, because an entry may hold answer text drawn from other corpora. `query.cache.enabled = false` turns both levels off. |

### 12.2 Semantic cache (opt-in)

| ID | Requirement |
|---|---|
| QRY-186 | Off by default (D-040; medium IP risk, D-042, research 07 item 16). With `query.cache.semantic = true`, after base retrieval an entry whose key equals this query's key apart from cache text is a candidate when its query vector, for the same embedding fingerprint, has cosine at least `query.cache.semantic_min_cosine` (0.95 `[CAL]`). It is served only when the Jaccard of the two base top-10 `chunk_id` sets is at least `query.cache.semantic_min_overlap` (0.8 `[CAL]`), following research 07's mitigation: similarity only nominates, evidence overlap decides. |
| QRY-187 | A semantic hit skips deeper steps, conflict analysis and synthesis, carries notice `QRY_SEMANTIC_CACHE_HIT`, and in the expanded form `cache.similar_to` (the earlier `query_id`) and both measures. Its entries and vectors live in process memory only. |

## 13. Explain mode (D-040)

| ID | Requirement |
|---|---|
| QRY-190 | `explain = true` returns the expanded form plus a `trace`: stages in order with latency, model, tokens, cost and cache status; the shape decision (source, rules matched with weights, scores, confidence, the accuracy range of QRY-023); per corpus the tier, switches, epoch and retrievers run with candidate counts; fusion with weights requested and applied and floor additions; rerank pool, `n` and skipped; every `SignalValue`; per deeper step whether each condition of 8.1 held, whether it ran and why not; per item `found_by` with ranks and scores and the components of its final key; spec 08's policy trace; verification reasons; `bridged_seeds`. |
| QRY-191 | Explain makes no extra retrieval or model call; it records what the run did. Package and trace together stay under 10,000 tokens `[LIT]` (research 06, section 2): per-item detail beyond the top 5 is dropped first, then the trace is cut with `trace_truncated: true`. |

## 14. Latency and logging

Reference: the CPU baseline (4 cores, 16 GB, no GPU), one corpus of 100,000 chunks, static 384-dimension embedder, warm caches, no answer mode.

| Depth | p50 | p95 | Basis |
|---|---|---|---|
| `fast` | 0.3 s `[CAL]` | 0.8 s `[CAL]` | keyword under 50 ms at 1M chunks `[CAL]` (TIR-052); exact dense 81 ms at 1M `[LIT]` (TIR-056) |
| `auto` at T2 | 2.0 s `[CAL]` | 5.0 s `[CAL]` | rerank of 20 pairs about 1.1 s `[LIT]` (research 03, section 5.2); NLI estimated 0.7 to 1.1 s (CFL-034) |
| `deep`, free steps | 3.5 s `[CAL]` | 8.0 s `[CAL]` | one walk 840 ms at 1M nodes `[LIT]` (TIR-163) |
| `deep`, paid steps | n/a | `query.budget.paid_max_ms` plus the above | provider latency |

| ID | Requirement |
|---|---|
| QRY-195 | A benchmark test on the reference machine reports these percentiles per release; a breach is reported, not a failure, until the targets are calibrated. Each additional corpus adds no more than its own base retrieval time, since corpora run concurrently (QRY-007). |
| QRY-196 | Per-stage events (QRY-001) carry `offset_ms` from query start so spec 14 can rebuild the timeline (`query_stage`). |

## 15. Interfaces offered to evaluation and the log

| ID | Requirement |
|---|---|
| QRY-210 | **Log hand-off.** After the response is written, every query (including cache hits, errors and abstentions) passes spec 14's `log_query(record)` a record with: `query_id`, origin, attribution, masked text (spec 14 masks), parameters, corpora with tier, epoch and applied weight, `ShapeResult`, tier path per corpus, confidence, cache status, cost per stage, outcome and error code, notice codes, `deeper`, every `SignalValue`, and per item label, rank, ids, `kind`, `found_by`, `contributing_tier`, per-stage ranks and verification, plus `ranked_by_tier` and spec 08's resolution records. A failure to log never fails the query (EVL-003). |
| QRY-211 | **Shadow hand-off.** Only after the response is written does this file call spec 14's `maybe_shadow(query_id, ranked_by_tier)`. The shadow run never changes the response (EVL-041). |
| QRY-212 | `run_query(corpus, query, overrides, origin)` runs one query on one corpus with `origin` `eval` or `shadow`, the cache bypassed, no shadow sampling, a separate notice session and no ruling proposals. `overrides` may set tier preset or switches (only to what the corpus has built; otherwise `not_available` naming what is missing, MST-074), `depth`, `mode`, `steps`, `as_of`, `resolution`, `local_only`, and `result_size` (default `evaluation.eval_result_size`, before token truncation, EVL-082). It returns `QueryRun`: the package, the ranked list, stages with timings, `ShapeResult`, signals, confidence, `found_by`, `ranked_by_tier` and cost, and writes the log record with that origin. |
| QRY-213 | `retrieve(corpus, query, tier, local_only)` runs the base pipeline and the 8.1 rule with the switches of `tier`'s preset intersected with what is built, at depth `auto`; `local_only = true` forbids paid and delegated steps and any cloud call. It runs no conflict analysis, verification or packaging, writes no `query` record, emits stage events under the caller's `query_id`, and returns the top 20 `chunk_id`s with latency. |

## 16. Tools

All three are in the `query` toolset with no approval (master section 11). Spec 10 writes schemas. Errors carry `code`, `message`, `retryable`, `hint` (MST-100).

**`search`.** Inputs: the fields of 2.1. Output: the evidence package (compact or expanded), with `answer` in answer mode and `trace` with `explain`. Errors: `QRY_NO_SUBSCRIPTIONS` (no entries after resolution, COR-111, COR-400; the hint lists skipped entries and the calls `corpus_list` and `subscribe`), `QRY_EMPTY_QUERY`, `QRY_QUERY_TOO_LONG`, `QRY_CORPUS_NOT_SUBSCRIBED` (also for a hidden corpus, COR-300), `QRY_INVALID_PARAMETER`, `QRY_STEP_UNKNOWN`, `QRY_CURSOR_EXPIRED`, `QRY_ALL_CORPORA_FAILED` (retryable). `_meta["anthropic/alwaysLoad"]` is true (MST-132).

**`expand`.** Returns a larger span around an item. Inputs: `evidence_id` (label in the session's latest package, or `query_id` plus label) or `address`; `level` (1 section, 2 enclosing section, 3 whole document; default 1) or `neighbours` (n chunks either side); `token_budget`. It calls `section_span` or `neighbour_span` (TIR-035, TIR-036, TIR-081) on the item's cited version, cuts at chunk boundaries to the budget, verifies, and returns one evidence item with `span_level` and `truncated`. For a `derived` item it returns its grounding spans. Errors: `QRY_EVIDENCE_NOT_FOUND` (also when the corpus is not visible), `DAT_TEXT_EXPIRED`.

**`related`.** Returns items related to one item. Inputs: `evidence_id` or `address`; `k` (5 `[CAL]`); `scope` (`same_source`, `corpus`, `subscribed`; default `subscribed`). Procedure: seeds are the item's chunk; lists are (a) dense neighbours of its stored vector (`get_vectors`, STO-106) in each in-scope corpus with the same embedding fingerprint, (b) a keyword query of its 8 `[CAL]` highest-IDF terms in every in-scope corpus, (c) `graph_walk` seeded by its passage where a graph is built; fused by QRY-052, the item and its duplicates excluded, at most 2 `[CAL]` per source, relevance bar applied. Output: a package with its own `query_id`, logged with `origin = live`. Cost class `free`. Errors: `QRY_EVIDENCE_NOT_FOUND`.

| ID | Requirement |
|---|---|
| QRY-140 | The session keeps its last `query.session.packages_kept` (20 `[CAL]`) packages in process memory so `expand`, `related`, `verify_citation` and `feedback` can resolve labels. A label older than that returns `QRY_EVIDENCE_NOT_FOUND` with the hint to pass an address. |
| QRY-141 | `expand` and `related` check access `read` (spec 07) on the item's corpus and are engagements for spec 14 (section 3.2). |

## 17. Degraded modes

| Situation | Behaviour |
|---|---|
| No subscriptions, or every entry skipped | `QRY_NO_SUBSCRIPTIONS` as an error; logged with outcome `error` (EVL-001). |
| A corpus fails (database error, busy past retries, missing file) | That corpus abstains with reason `error`; notice `QRY_CORPUS_FAILED` names it; others continue. All failed: `QRY_ALL_CORPORA_FAILED`. |
| Index partly built | Dense covers only embedded chunks (TIR-057); `partial_index` reason (QRY-079); graph steps use the built part and report coverage (TIR-152). |
| `embed` missing | Keyword only (TIR-010); dense signals absent; QRY-064 (b) and (d) cannot apply. |
| `rerank` missing | No joint rerank (TIR-011); rerank signals absent, so `low_score` uses `top_dense`. |
| `query_assist` missing or not permitted | Paid variants unavailable (TIR-016); free variants run; `deeper` entries `needs: provider`. |
| `classify` LLM missing | Rules only. |
| `synthesize` missing | Answer mode returns evidence and instructions (11.1). |
| `nli` missing | Spec 08 falls back (CFL-033); answer check uses citations only. |
| Registry read-only | Resolver uses its last read (COR-051). |

| ID | Requirement |
|---|---|
| QRY-200 | No degraded case is an error except the two named above. Each adds its notice once per session (MST-102). |
| QRY-201 | Notice codes of this file (MST-201): `QRY_TIME_LIMIT`, `QRY_BUDGET_EXHAUSTED`, `QRY_CLOUD_NOT_PERMITTED`, `QRY_RERANK_SPLIT`, `QRY_SEMANTIC_CACHE_HIT`, `QRY_CORPUS_FAILED`. Error codes: those of section 16. |

## 18. Configuration keys

All under `query` (master section 10) unless stated. Spec 12 compiles them.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `query.depth` | enum | `auto` | Default depth. |
| `query.max_query_chars`, `.max_ms`, `.parallel_corpora` | int | 2000, 60000, 4 `[CAL]` | QRY-012, QRY-006, QRY-007. |
| `query.normalize.stopwords_extra` | list | empty | QRY-011. |
| `query.shape.llm_below` | float | 0.5 `[CAL]` | LLM classifier trigger. |
| `query.shape.rules` | table | 4.3 | Rule weights. |
| `query.budget.auto_usd`, `.deep_usd`, `.max_usd` | float | 0, 0.05, 0.50 `[CAL]` | QRY-040. |
| `query.budget.max_llm_calls`, `.paid_max_ms` | int | 60, 30000 `[CAL]` | QRY-040. |
| `query.fusion.weight_min`, `.weight_max` | float | 0.5, 2.0 `[CAL]` | QRY-053. |
| `query.fusion.min_per_corpus` | int | 3 `[CAL]` | QRY-055. |
| `query.relevance.min_rerank_prob`, `.bm25_ratio`, `.dense_ratio` | float | 0.05, 0.3, 0.8 `[CAL]` | QRY-064. |
| `query.relevance.walk_top` | int | 10 `[CAL]` | QRY-064. |
| `query.signals.cold_start_queries` | int | 100 `[LIT]` | 7.2. |
| `query.signals.cold_top_rerank`, `.fire_percentile` | float | 0.10, 0.10 `[CAL]` | 7.2. |
| `query.signals.history_size` | int | 1000 `[CAL]` | 7.2. |
| `query.confidence.min_items`, `.min_coverage` | int, float | 2, 0.5 `[CAL]` | QRY-079. |
| `query.deeper.base_weight`, `.step_weight` | float | 1.0, 1.0 `[CAL]` | QRY-091. |
| `query.deeper.expand_items`, `.per_source_max`, `.max_listed` | int | 2, 2, 5 `[CAL]` | 8.2, QRY-095. |
| `query.links.seed_passages`, `.seed_weight` | int, float | 5, 0.5 `[CAL]` | QRY-111. |
| `query.result_size`, `.token_budget`, `.max_token_budget` | int | 8, 4000, 9000 `[CAL]` | QRY-120. |
| `query.package.slack`, `.min_item_tokens` | int | 4, 80 `[CAL]` | 10.1. |
| `query.answer.max_usd` | float | 0.10 `[CAL]` | QRY-162. |
| `query.answer.max_items`, `.max_input_tokens` | int | 12, 12000 `[CAL]` | QRY-163. |
| `query.answer.check`, `.unsupported` | enum | `citations`, `drop` | QRY-167, QRY-168. |
| `query.answer.check_ms` | int | 2000 `[CAL]` | QRY-167. |
| `query.cache.enabled` | bool | true | QRY-184. |
| `query.cache.memory_entries`, `.ttl_hours`, `.max_rows` | int | 256, 24, 2000 `[CAL]` | 12.1. |
| `query.cache.semantic` | bool | false | QRY-186. |
| `query.cache.semantic_min_cosine`, `.semantic_min_overlap` | float | 0.95, 0.8 `[CAL]` | QRY-186. |
| `query.session.recent_queries`, `.packages_kept`, `.vector_ttl_s` | int | 20, 20, 600 `[CAL]` | QRY-072, QRY-140, QRY-050. |

Keys read from other specs: `tiers.*` (04), `conflicts.top_n` and `conflicts.resolution` (08), `query.stale_derived` and `query.verification.*` (01), `evaluation.signals.*` and `evaluation.eval_result_size` (14).

## 19. Milestones (D-041)

| Milestone | Delivers |
|---|---|
| M1 | Stages 1 to 7, 11, 13 to 15 for T0 and T1; shape rules; normalization and stop words; spend allowance at zero; QRY-052 fusion, floor and the unreranked relevance bar; raw signals logged (`top_dense`, `dense_gap`, `dense_spread`, `top_bm25`, `lex_dense_overlap`, behaviour); packaging, paging, envelope; `search`, `expand`, `related` without the graph; answer mode's caller path; exact-match cache; explain; `run_query` and `retrieve` at T1; degraded modes |
| M2 | Joint rerank and rerank signals; caller phrasings in stage 6; confidence with cold-start firing; deeper steps `sub_queries` (rule split), `parent_expand`, `date_aware`, `source_diversity`; spec 08 integration |
| M3 | Percentile firing, the validation gate (QRY-075), shadow hand-off, semantic cache option |
| M4 | Paid steps and the spend allowance; LLM classifier; LLM phrasings and sub-queries; `iterative`; synthesis (11.2) |
| M5 | `graph_walk`, `community_pass`, linked groups, `search_with_links`, graph lists in `related` |
| M6 | `global_search`, `follow_ups` |

## 20. Needs from other specs, and how they are met

| Need | From | Met by |
|---|---|---|
| Per item `found_by` and `contributing_tier`; `ranked_by_tier`; each signal as name, raw value, orientation, fired | Spec 14, section 1.1 | QRY-093, QRY-094, QRY-070, 7.1 |
| Raw score from before fusion for signals on fused lists | EVL-111 | 7.1 (no fused score used) |
| `run_query(corpus, query, overrides, origin)` and `retrieve(corpus, query, tier, local_only)` | Spec 14, section 1.1 | QRY-212, QRY-213 |
| Every query, including cache hits, errors and abstentions, logged with `origin` | EVL-001, EVL-005 | QRY-210, QRY-212 |
| Stop-word list for normalization | Spec 14, section 3.2 | QRY-010, QRY-011 |
| Shadow starts after the response and never changes it | EVL-041 | QRY-211 |
| Call `analyze(items, context)`; read chosen date for `doc_date` and `as_of` selection | Spec 08, section 1.1; DAT-078 | 10.1 steps 3 and 5, QRY-054 |
| Near-duplicate collapse defined once in spec 08 | Spec 08, section 3.1 | QRY-123, 10.1 step 4 |
| Trust tier never affects ranking | CFL-116 | QRY-053 |
| Which retrievers run, with requests, fusion with base results, joint rerank | Spec 04, section 2 | QRY-051, QRY-052, QRY-056, QRY-090, QRY-091 |
| `RetrievalStats` turned into signals, thresholds here | TIR-105 | 7.1, 7.2 |
| When a query is compound | TIR-245 | QRY-026 |
| T0 scan within the token budget; `expand` calls `section_span` | TIR-040, TIR-081 | QRY-051, QRY-170, section 16 `expand` |
| Subscriptions from the resolver; access before retrieval; linked seeds | Spec 07 (COR-114, COR-200, COR-201) | Stage 1, QRY-110 to QRY-112 |
| Weight applied after the clamp reported | COR-117, COR-120 | QRY-053, QRY-124 |
| `search_with_links(query, resolved, groups_override)` | Spec 07, helper 4 | QRY-113 |
| Result cache keyed on every corpus's epoch, deletable, no dependents, emptied in copies, location stated | Spec 02, open point 7, STO-300, STO-153 | QRY-180 to QRY-184 |
| Citations from spec 01 fields, verified at query time; stale derived items | Spec 01, sections 10 and 11; DAT-164 | 10.1 steps 1, 5, 6; QRY-181 |
| `classify` rules owned here; LLM option | Spec 09, section 2.1 | Section 4 |

**Interfaces this file needs from specs not yet written.** Spec 06: `tier_state(corpus)` (tier label, switches, built assets), `signal_trust(corpus, signal)` (validated, false, null, stale), `escalation_notices(corpus)`. Spec 13: `authorize_query_spend(context, corpora, usd)` and spend reporting per corpus and role. Spec 15: the envelope function, the cloud-permission check with its first-need prompt. Spec 10: schemas for 2.1 and section 16. Spec 12: the keys of section 18.

## Open points

1. **`answer` and step reporting in the master package.** Master section 8 has no `answer` field and no compact field saying which steps ran (D-036 asks the response to report what ran). This file adds `answer` in answer mode (QRY-160) and puts steps run in the expanded `query` block (QRY-124). The master spec should add both definitions, and say whether a compact per-corpus `steps` list is wanted.
2. **`result_cache` table.** Spec 02 must add `result_cache` (QRY-180) to its table catalogue, list it in the default `empty_tables` of STO-300, and allow its no-wait writes under STO-053. Storing an entry for a multi-corpus query in one corpus's database is a choice; a separate cache database under the cache directory (STO-019) is the alternative if spec 02 prefers not to add a fourth database kind.
3. **Entities of chosen passages.** Linked seeds (QRY-111) need `entities_for(corpus, chunk_ids)` from spec 04, which offers only `entity_names(corpus, limit)`.
4. **Consent for query-time spend.** D-036 says query-time spend needs `deep` or a per-query budget; D-010 says paid calls need consent unless covered by a standing budget. This file treats `deep`, `budget_usd` and answer mode as the request and asks spec 13 (`authorize_query_spend`) to decide whether that counts as consent or needs a prompt.
5. **Deep without a weak signal.** D-036 requires a fired signal for every deeper step, so `deep` on a query with strong results runs nothing more and lists the steps under `deeper` (`signals_strong`). The caller can still name them in `steps` (QRY-097). The owner should confirm this reading.
6. **Signals off at T1.** `query.weak_result_signals` is a T2 switch, so a T1 corpus never opens a deeper step automatically and its confidence is `strong` or `none` (QRY-080), although raw values are logged (QRY-071) so the cold-start count starts early.
7. **Spec 14 record fields.** `related` queries need a way to be told apart in the log (a `tool` parameter), and `query_signal` has no `state` or `suppressed` field; spec 14 should add them or this file's values go only into explain traces.
8. **Stop-word list.** The Snowball list's licence (BSD-3-Clause) and word count were not checked against a primary source while drafting; check before bundling. There is no list for other languages.
9. **Unmeasured values.** Every shape-rule weight, the relevance bar, the clamp range, the floor, the percentile and cold-start thresholds, the semantic-cache thresholds and the latency targets are starting values with no published figure for this setting (research 05, section 6.3: no end-to-end validation exists). Search-result blocks passing through MCP hosts are not used by this file; synthesis calls the provider directly, where the citations feature is documented.
