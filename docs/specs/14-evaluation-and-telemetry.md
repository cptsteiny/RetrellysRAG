# 14 - Evaluation and telemetry

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-16 |
| Implements decisions | D-018, D-019, D-028 (test side), D-036 (measurements only), D-039 (as applied to evaluation), D-041 |
| Requirement prefix | `EVL` |
| Depends on | 00 (master), 01 (identifiers, re-anchoring), 02 (storage rules for `logs/queries.db`), 05 (stages, weak-result signals), 06 (consumer of 4.4 and section 7), 07 (corpus deletion), 08 (conflict resolution records), 09 (bake-off orchestration), 12 (configuration), 13 (export, audit, budgets), 15 (cloud permission, secret masking) |

## 1. Purpose

This subsystem records what queries were asked and what came back, collects four kinds of quality signal, and measures whether a configuration, a tier or a model is better than another. It owns the query log, the `feedback` tool, golden queries, the metrics and their statistics, shadow comparison, the test of each model role, and the reports. It decides nothing: spec 06 decides escalation from the measurements given here, and spec 09 decides model switches from the labels given here.

`[LIT]` marks a figure supported by `docs/research/` (cited as research NN, section X). `[CAL]` marks a starting value to calibrate. A sample-size figure is derived by the formula cited and is `[LIT]` in its formula and `[CAL]` in the assumed spread.

### 1.1 Interfaces this spec needs from other specs

| From | Interface |
|---|---|
| 05 | Per query: the ordered stage list with timings (MST-110), shape and its source, weak-result signals as `(name, raw value, fired)`, confidence, per-item `found_by` (the tiers and stages whose own candidate list held the item), and `ranked_by_tier` (each lower tier's own ranked list, where the pipeline already computed it). `run_query(corpus, query, overrides, origin)` runs one query under a named configuration for evaluation and returns the same data. |
| 04, 05 | `retrieve(corpus, query, tier, local_only)` runs the retrieval of a named tier and returns a ranked list of `chunk_id`. |
| 06 | Names the tier pair `(T, comparator)` for each corpus and consumes `tier_contribution` (4.4) and `SignalValidation` (section 7). |
| 08 | Writes one resolution record per conflict per query (spec 08, 12.3). |
| 09 | `model_bakeoff` calls `run_role_test(role, candidate, test_set)` (section 8) and stores the result in the bake-off report (MOD-144). |
| 13 | `export_corpus` excludes the log (EVL-014). Budgets, the audit trail and job accounting. |
| 15 | Secret masking of free text, the per-corpus cloud permission, file permissions of `logs/queries.db`. |

## 2. The query log

The log is the file `logs/queries.db` under the data home. Spec 02 defines how it is opened and written. This section defines the logical records.

### 2.1 Records

| Record | Fields |
|---|---|
| `query` (one per `query_id`) | `query_id`; `started_at`, `total_ms`; `origin` (`live`, `eval`, `shadow`, `imported`); `tool` (`search`, `related` or `expand`, so the three can be told apart); agent attribution (2.2); `query_text` (masked, EVL-018); parameters: `depth`, `mode`, `as_of`, `resolution`, token budget; `corpora` (list of `corpus_uid` with the `corpus_id` at query time, tier at query time, index epoch, retrieval weight; history is keyed on `corpus_uid` so it survives a rename, STO-270); `shape` (value, `source` = `hint`, `rules`, `classifier` or `llm`, confidence); `tier_path` (ordered tiers that ran, per corpus); `confidence` (level, reasons); `cache_status`; `cost` (tokens in, tokens out, USD, per stage); `outcome` (`ok`, `abstained`, `error`) and error code; notice codes; `deeper` options offered. |
| `query_stage` | One per telemetry event (MST-110): `query_id`, `seq`, `offset_ms` from query start, stage name, corpus, tier, enabling switch, model and provider, tokens in and out, cost, `latency_ms`, cache status, outcome, reason code. |
| `query_signal` | One per weak-result signal computed: `query_id`, corpus, `name`, raw `value`, `percentile` against the corpus's history when known, `fired`, and the `state` and `suppressed` values spec 05 assigns (QRY section 7). Names and meaning belong to spec 05. |
| `query_result` | One per returned evidence item: `query_id`, `label` (`E1`...), `rank`, `corpus_uid`, the item id of QRY-094 (`chunk_id`, or `artifact_id` for a base-list artifact; both null for a `point`), `source_id`, `source_version_id`, `kind`, `found_by`, `contributing_tier`, per-stage rank, `verification`. Identifiers only. |
| `query_conflict` | Spec 08, 12.3, one per (`query_id`, `conflict_id`), with `type`, `candidate_type`, `type_confidence`, `mode`, `as_of`, `outcome`, `preferred`, `members_detail` (roles, loss reasons and the values compared; hashes and addresses, no passage text), `trace`, `rulings_applied`, `confidence`. |
| `feedback`, `implicit_event`, `shadow_run` | Sections 3.1, 3.2 and 4.1. |
| `daily_rollup` | Per day, corpus, agent: query count, abstentions, signal firing counts, feedback counts by answer, shadow outcomes, mean cost and latency. No text. |

### 2.2 Requirements

| ID | Requirement |
|---|---|
| EVL-001 | Every query (including a cache hit, an error and an abstention) writes one `query` record, its `query_stage` rows, `query_signal` rows, `query_result` rows and `query_conflict` rows. Fields not yet known stay null. Spec 05 hands the record over through `log_query(record)` after the response is written (QRY-210), and offers a query for shadow comparison through `maybe_shadow(query_id, ranked_by_tier)` (QRY-211, section 4). |
| EVL-002 | Attribution holds `agent.name` and `agent.version` from the MCP initialize handshake, `agent.session` (the `session_id` of master section 5, created when the server process starts), an optional `agent.task` label the caller supplies, and `agent.label` when `evaluation.log.agent_label` is set. A query from the CLI has `agent.name = cli`. No operating-system user name, machine name or path is recorded. |
| EVL-003 | The record is written after the response is built. A write failure never fails or delays the query. It raises the notice `EVL_LOG_WRITE_FAILED` once per session. A process that exits loses at most the records of queries in flight. |
| EVL-004 | `query_result` stores `found_by` and `contributing_tier` for every item from the first release, so the contribution of a tier can be computed from history later. |
| EVL-005 | A query run for evaluation has `origin = eval`; a shadow run has `origin = shadow`; a row brought in by an import (spec 13, OPS-138) has `origin = imported`. Only `origin = live` queries count toward history percentiles, cold-start counts (D-036), query-mix shares and implicit signals. |
| EVL-006 | Retention: `query`, `query_stage`, `query_signal`, `query_result`, `query_conflict`, `feedback`, `implicit_event` and `shadow_run` rows older than `evaluation.log.retention_days` (90 `[CAL]`) are deleted by a sweep that runs at server start and once a day in the process holding the worker lease. `daily_rollup` rows are kept `evaluation.log.rollup_retention_days` (365 `[CAL]`). The 90-day window covers the rolling windows of 100 queries and 14 days that research 05 (3.3) proposes. |
| EVL-007 | With `evaluation.log.enabled = false` nothing is written, `feedback` returns `EVL_LOG_DISABLED`, and `status` says that escalation has no query history. A query record holds enough (text, parameters, `as_of`, corpora) to replay the query against the current index; a replay is an `eval` query and never changes the original record. |
| EVL-008 | The log is local. Nothing in it is sent off the machine (MST-111). No tool sends log rows to a provider. A logged query reaches a provider only as a golden-query test item, under EVL-173. |

### 2.3 Purge, export, deletion and what is never logged

| ID | Requirement |
|---|---|
| EVL-010 | `query_log` with `action = purge` needs approval on every call (master spec section 11). It takes one or more scopes: `before` (a date), `corpus`, `agent`, `query_ids`, or `all`. A call with no scope is `EVL_PURGE_SCOPE_REQUIRED`. `mode = delete` (default) removes the rows. `mode = redact_text` sets `query_text`, feedback notes and `missing` text to null and keeps every other field. Both modes end with the checkpoint of STO-272, so that removed text does not stay in the write-ahead log; the result carries `wal_pending` when a reader blocked the checkpoint. |
| EVL-011 | Purge removes `daily_rollup` rows only when the scope is `all` or `include_rollups` is true. It never removes golden queries, including ones mined from purged queries (5.2). It writes one audit entry (spec 13) with the scope and counts and no query text. |
| EVL-013 | When a corpus is deleted, spec 07 calls purge for that corpus. A `query` that searched only that corpus is deleted. For a query that also searched other corpora, only the `query_result`, `query_conflict` and `shadow_run` rows of the deleted corpus are removed. |
| EVL-014 | The query log is a user-level store (D-025), not part of a corpus database, a snapshot or an export. `export_corpus` (spec 13) never includes log rows by default. If spec 13 offers an explicit `include_query_log` option, the export holds only rows whose searched corpora are all in the export, with the `agent` fields removed, and says the log was included. |
| EVL-015 | An export includes the corpus's golden queries by default (EVL-073). It does not include evaluation reports unless asked. |
| EVL-017 | The log never holds: text of evidence items, document text or quotes, prompts and responses of any model, embedding vectors, credential values (MOD-043), file system paths, or the operating-system user or machine name. Source identity is the `source_id`. |
| EVL-018 | Free text that an agent supplies (`query_text`, a feedback note, a `missing` description) is passed through spec 15's secret masking before it is stored. A masked span is replaced by a mask of the same length. The masking cannot be switched off. `logs/queries.db` is created readable only by the current user, using spec 15's rule for files in the data home. |

## 3. Quality signals from agents

### 3.1 The `feedback` tool (D-019, signal 1)

An agent reports, after using a result, which evidence it used and whether the result was enough. Inputs: `query_id` (required); `sufficient` (required: `yes`, `partly` or `no`); `used` (evidence labels `E1`... relied on, may be empty); `missing` (optional, at most 300 characters `[CAL]`: what was not found); `note` (optional, at most 500 characters `[CAL]`).

| ID | Requirement |
|---|---|
| EVL-020 | A `feedback` call writes one `feedback` row: `query_id`, agent attribution (taken from the connection, not from the input), time, `sufficient`, `used` as labels and, resolved through the query's `query_result` rows, as `chunk_id`, `missing`, `note`. |
| EVL-021 | An unknown `query_id` is `EVL_UNKNOWN_QUERY`. A label not in that query's package is `EVL_UNKNOWN_EVIDENCE` and the whole call is refused. A call after `evaluation.feedback_window_h` (24 `[CAL]`) hours is `EVL_FEEDBACK_WINDOW_CLOSED`. |
| EVL-022 | Feedback is append-only. A second call for the same `query_id` and agent session is stored with `supersedes` pointing to the first, and the latest row counts. |
| EVL-023 | `feedback` needs no approval, is in the `query` toolset, returns `recorded` and the number of items it matched, and makes no model call. It has cost class `free`. |
| EVL-024 | Each agent has a `feedback_rate`: queries with feedback divided by live queries, over the last 100 live queries `[CAL]`. It is stored in `daily_rollup` and used by EVL-033. |

### 3.2 Implicit signals (D-019, signal 2)

The server cannot see the agent's text. It sees tool calls. An **engagement** is a call to `expand`, `related`, `open_source` or `verify_citation` that names an evidence item or address from a package, or a `feedback.used` entry. All definitions apply to `origin = live` queries by one agent session. Texts are normalized before comparison: Unicode NFKC, lower case, split on non-alphanumeric characters, stop words removed (spec 05 owns the list), no stemming.

| Signal (`implicit_event.kind`) | Exact definition | Reads as | Reliability |
|---|---|---|---|
| `reformulation` | Query B follows query A in the same agent session, starts within `evaluation.signals.requery_window_s` (90 `[CAL]`; research 05 6.1 suggests 60 to 120 s) of A's response, shares at least one corpus with A, has different normalized text, and either token-set Jaccard of content words is at least 0.5 `[CAL]` (research 05, Q5) or query-embedding cosine is at least 0.85 `[CAL]` when both embeddings exist. Recorded on A as `requeried_by = B`. | A's result may not have sufficed | Weak. Agents also re-query to explore. Read against the agent's own base rate (EVL-032). |
| `exact_repeat` | As `reformulation` but normalized text is equal and the parameters are equal. | Retry or host replay | Not a quality signal. Recorded, excluded from every label. |
| `deeper_request` | B follows A within the engagement window with equal normalized text and a higher `depth`, or the agent runs an option listed in A's `deeper`. | The agent wanted more than A gave | Moderate. It is an explicit act, but says nothing about the top item. |
| `page_request` | A call that passes A's `next_cursor`. | The first page was not enough, or the agent is thorough | Weak. |
| `expand_item` | `expand` or `related` on an item of A. | Interest in that item | Moderate as a positive for the item. Says nothing about sufficiency. |
| `engaged` | Any other engagement with an item of A within `evaluation.signals.engagement_window_s` (600 `[CAL]`). | The item was used | Moderate as a positive for the item. |
| `never_engaged` | A had at least one item and, when the engagement window closes, no engagement and no `feedback` exists for A. | The package was ignored | Weak, and only when EVL-033 holds. |
| `uncited` (per item) | A `feedback` exists for A and the item's label is not in `used`. | The item was returned and not used | Strong for that item, because the agent said so. Sparse. |
| `settled` | Window closed, A has an engagement, and none of `reformulation`, `deeper_request` or `page_request`. | The result probably sufficed | Weak positive. |

| ID | Requirement |
|---|---|
| EVL-030 | Each signal is computed by one pure function of the log's rows, so a test can feed rows and check output. Events are appended to `implicit_event` when the condition is first met or, for `never_engaged`, `settled` and `uncited`, when the engagement window closes. |
| EVL-031 | A pair of queries with equal normalized text and equal parameters is an `exact_repeat` and never a `reformulation`. A query matching more than one earlier query is attached to the most recent one. |
| EVL-032 | A rate of any signal is reported with its denominator, a Wilson interval (6.4), the same agent's rate over the previous 100 live queries and over the retention window, and a per-agent breakdown. Rates are not pooled across agents without that breakdown, because habits differ (research 05, 5.3). |
| EVL-033 | `never_engaged` and `settled` are reported as `unobservable` for an agent whose `feedback_rate` is below `evaluation.signals.min_feedback_rate` (0.2 `[CAL]`) and which made no engagement calls in the last 100 queries. |
| EVL-034 | No implicit signal alone triggers or retains a costly action (MST-015). Implicit labels are kept apart from golden and feedback labels in every report (7.1). |

## 4. Tier comparison (D-019, signal 4)

### 4.1 Shadow comparison

On a sample of live queries the tier below is also run, to see what the higher tier added. The comparator for a corpus at tier T is named by spec 06. T0 and T1 have no comparator.

| ID | Requirement |
|---|---|
| EVL-040 | **Sampling.** A live query on a corpus whose tier has a comparator is sampled when `uint(SHA-256(query_id)[0:4]) mod 10000 < sample_rate * 10000`, where `sample_rate` is `evaluation.shadow.sample_rate` (0.05 `[CAL]`; research 05 3.3 caps shadow sampling at 5 to 10 %). The choice is deterministic for a `query_id`. At most `evaluation.shadow.max_per_day` (200 `[CAL]`) shadow runs start per corpus per day. Cache hits, `eval` queries and `shadow` queries are not sampled. |
| EVL-041 | **Never changes the result.** The package returned to the caller is byte-identical with shadow sampling on or off, apart from `query_id`. The shadow run starts after the response is written, runs at background priority, one at a time per process, and is dropped when it exceeds `evaluation.shadow.timeout_ms` (5000 `[CAL]`) or when another is running. A failure writes `shadow_run.status = failed` and no notice. |
| EVL-042 | **Cost class `free`.** A shadow run uses only local computation. If the comparator needs a paid or delegated call at query time, the run is skipped with reason `shadow_needs_paid`. `evaluation.shadow.allow_paid` (false) lets a corpus opt in, and the run then obeys spec 13 budgets and consent. |
| EVL-043 | The comparator ranking is taken from `ranked_by_tier` when spec 05 already computed it, which costs nothing; otherwise from `retrieve(corpus, query, comparator, local_only = true)`. A `shadow_run` row records: `query_id`, corpus, tier, comparator, source of the comparator list, both ranked lists as `chunk_id` to rank 20, `jaccard_top5`, `changed_top5` (the top-5 sets differ), `tier_only_top10` (chunk identifiers in the tier's top 10 and not in the comparator's top 10), latency of each, and `outcome` (4.2). Outcome is null until the engagement window closes. |

### 4.2 Crediting the tier that contributed

An item's `found_by` says which tiers retrieved it. The shadow outcome of one sampled query is set when the engagement window closes, using `used` from feedback if it exists, else engagement events.

| Outcome | Definition |
|---|---|
| `higher_helped` | At least one used or engaged item is in `tier_only_top10`. |
| `no_gain` | `changed_top5` is true, at least one item was used or engaged, and none is in `tier_only_top10`. |
| `uninformative` | `changed_top5` is false, or no item was used or engaged, or the signal is `unobservable` (EVL-033). |

| ID | Requirement |
|---|---|
| EVL-044 | The outcome is a function of the stored `shadow_run` and the log's feedback and engagement rows, and is recomputed when a late feedback arrives within its window. Every shadow result is shown with the note that it counts agent behaviour and not correctness: an item used is not proven right. |
| EVL-045 | **Marginal contribution** of tier T over a window is: used or engaged items every one of whose `found_by` stages was introduced at tier T (none at a lower tier), divided by all used or engaged items, over queries where T's stages ran. **Firing rate** is queries where T's stages ran divided by live queries on the corpus. Both come from the `query_result` and `query_stage` rows, not from shadow runs. |
| EVL-046 | `source_hits(corpus, since)` returns, per `source_id`, the number of distinct live queries in which an item of that source was returned for the corpus, and how many of those had an item of the source used or engaged. It is computed from `query_result` rows. With the log disabled it returns `unavailable`, and lazy promotion (spec 04, TIR-120) does not run. |
| EVL-047 | `live_query_count(corpus, since)` returns the number of `origin = live` queries logged for the corpus. `signal_history(corpus, signal, size)` returns the raw values of that signal for the corpus's most recent live queries, newest first. Spec 05 uses both for the cold start and the percentile rule (QRY section 7), and spec 06 for demand. Both return `unavailable` with the log disabled. |

### 4.3 Interleaving

Research 05 (3.2) finds team-draft interleaving the most sample-efficient online comparison, with the 145 times figure measured on web-search clicks and not transferable to agent citations. It has to change the list the caller receives, so it cannot be shadow sampling.

| ID | Requirement |
|---|---|
| EVL-050 | Interleaving is off. `evaluation.shadow.interleave` (false) turns it on for a corpus, and `evaluation.shadow.interleave_rate` (0.05 `[CAL]`) sets the share of queries. |
| EVL-051 | For an interleaved query: each round a fair coin decides which of the tier's list and the comparator's list picks first; each picks its highest-ranked item not yet in the result; every item is tagged with its team; rounds continue to the result size. The log keeps the tags. An engaged or used item credits its team. A query is a tie when no item was engaged or when engaged items were picked by both teams equally often. |
| EVL-052 | While on, every interleaved package carries the notice `EVL_INTERLEAVE_ACTIVE` (once per session), because that package is not the tier's own result. The outcome is `team_win_tier`, `team_win_comparator` or `tie`, tested by the two-sided exact sign test on non-tied queries. |

### 4.4 The interface spec 06 consumes

`tier_contribution(corpus, tier, since = None, level = 0.95, by_shape = false)` returns statistics and no decision. `switch_contribution(corpus, switch, since = None)` returns `fired_n`, `numerator` and `denominator` of the marginal contribution of EVL-045 with "stages introduced at tier T" read as "stages of this switch" (used by ESC-120).

| Field | Meaning |
|---|---|
| `corpus_id`, `tier`, `comparator`, `window` (from, to, index epochs covered) | Scope. |
| `fired_n`, `fired_rate`, `marginal_contribution` (value, interval, numerator, denominator) | EVL-045. |
| `shadow`: `n_runs`, `n_informative`, the counts `n_higher_helped` and `n_no_gain`, `help_rate` (= `higher_helped` / (`higher_helped` + `no_gain`)), its Wilson interval at `level`, `changed_top5_rate`, `n_interleaved` and its win rate with interval | Section 4.1 to 4.3. |
| `golden`: `run_id`, `metric`, `n`, `delta` (tier minus comparator), interval at `level`, `label` (6.4), `mde`, `origin_mix`, `judge_status` | Latest golden comparison for this pair on the current index epoch, or null. |
| `cost`: added latency p50 and p95, added CPU time, added USD per query | From stage events. |
| `sufficient`: `shadow` (n_informative at least `evaluation.shadow.min_informative`, 30 `[CAL]`; research 05, 3.3 gives 30 to 50), `golden` (n at least `evaluation.stats.min_queries`) | Flags only. |
| `by_shape` | Each field above per query shape, with its own `n`. A query is counted once, under its primary shape. |

| ID | Requirement |
|---|---|
| EVL-053 | `tier_contribution` returns the same values for the same log rows and parameters. It returns sample sizes and intervals even when `sufficient` is false, and never withholds a number. This subsystem sets no promotion or demotion threshold, hysteresis or dwell time; those are spec 06's. |

## 5. Golden queries (D-019, signal 3)

### 5.1 Record

A golden query is stored in the corpus database, in tables spec 02 defines.

| Field | Meaning |
|---|---|
| `golden_id` | `gq_` + 20 hex: SHA-256 of `corpus_uid` and the normalized query text. Adding the same question twice is a no-op (MST-061). |
| `query` | Text, masked as in EVL-018. |
| `shape` | One of the query-shape vocabulary, or null. |
| `answerable` | True, or false for a query whose answer is not in the corpus. |
| `gold` | For an answerable query, one or more entries: `source_id`; `content_hash` of the version when labelled; `span` (character start and end in that version's extracted text) and `quote`, or null for a document-level entry; `grade` (1 relevant, 2 best). |
| `reference_answer` | Optional text, used by the answer metrics (6.3). |
| `origin` | `user`, `mined` or `drafted`, with detail: for `mined` the `query_id` and label source (`feedback`); for `drafted` the `method` (`llm` or `template`), generator fingerprint, seed `chunk_id` values and leakage scores. |
| `review` | `confirmed` (a person checked it) or `unreviewed`. User-written queries are `confirmed`. |
| `status` | `active`, `needs_review`, `stale`, `orphaned`, `retired` (5.4). |
| `created_at`, `confirmed_at`, `rebound_from` | History. |

### 5.2 The three ways to make one

| Method | How | Label strength |
|---|---|---|
| `user` | The person writes the question and picks the answering sources or passages in `golden_add`. | Highest. |
| `mined` | A logged live query with a `feedback` of `sufficient = yes` and non-empty `used`. Gold is the used items at document level, grade 1. | Weak and circular: the gold items were found by the system being tested. |
| `drafted` | Section 5.3. | Medium. A model or a template wrote it, a person may confirm it. |

| ID | Requirement |
|---|---|
| EVL-060 | Mining takes only queries with `feedback` (`evaluation.golden.mine_requires_feedback` true). Implicit signals alone never create gold. Queries whose normalized token-set Jaccard to an existing golden query is at least 0.8 `[CAL]` are skipped. Mined queries start `unreviewed`. The query text is copied into the golden table, so purging the log keeps it (EVL-011). |
| EVL-061 | Every report that uses golden queries shows the count by `origin`, by `review` state, by `answerable` and by `shape`. A comparison whose queries are all `mined` carries the flag `circular`. |
| EVL-062 | A golden set must hold at least 10 % unanswerable queries (`evaluation.golden.min_unanswerable_share`, 0.10 `[LIT]`; research 05, 4.2 gives 10 to 20 %). Below that, abstention metrics are `not_measured` and the report warns. |
| EVL-063 | `golden_add` with `method = review` marks a query `confirmed`, edits it, or retires it. Reports compute every metric on all active queries and again on `confirmed` queries only, when at least `evaluation.stats.min_queries` are confirmed. |

### 5.3 Drafting a set from the corpus

| ID | Requirement |
|---|---|
| EVL-064 | **Seed selection.** Draft from chunks sampled with a fixed seed, stratified by source, one chunk per query, at most `evaluation.golden.max_per_source` (5 `[CAL]`) per source, skipping chunks under `evaluation.golden.min_chunk_tokens` (40 `[CAL]`), and members of a duplicate group other than the first. The default size is `evaluation.golden.draft_count` (100 `[CAL]`; research 05 6.4 gives 50 to 150). |
| EVL-065 | **LLM method.** The model assigned to `synthesize` writes one question per seed chunk that the chunk alone answers, in different words from the chunk, plus a short reference answer. The prompt carries the chunk inside the untrusted-content envelope. The drafter is never the model graded by the same run's `eval_judge` (EVL-140). |
| EVL-066 | **Leakage filter (vocabulary).** A draft is rejected if (a) content-word overlap, the share of the question's content words (normalized as in 3.2) that also occur in the seed chunk's text, heading path or source title, exceeds `evaluation.golden.leak_overlap_max` (0.5 `[CAL]`; research 05, 4.2 proposes about 50 %), or (b) it shares a run of `evaluation.golden.leak_ngram_max` (6 `[CAL]`) consecutive normalized tokens with the chunk, or (c) it contains the source's file name or title. A rejected seed is drafted once more with the rejection reason in the prompt; a second rejection drops the seed. The report gives the rejection rate by reason. |
| EVL-067 | **Multi-entity drafts.** Where an entity tagger is available, a draft may pair two chunks of different sources that share an entity. The question is rejected if it contains the shared (bridge) entity string (research 05, 4.2). Both chunks become gold. |
| EVL-068 | **Unanswerable drafts.** The target share is `evaluation.golden.unanswerable_share` (0.15 `[CAL]`). An unanswerable question is made by changing the key entity of an answerable draft to one that does not exist, then kept only if no chunk in the corpus's top 10 for the question, by keyword search and by dense search, contains the new entity string. |
| EVL-069 | **Gold for a drafted question** is the seed chunk's span (`quote` and offsets) plus any chunk in its duplicate group, matched at document level by default. A drafted question starts `unreviewed`. |
| EVL-070 | **Template method.** When no LLM is allowed or available (cloud permission `local_only` without a local `synthesize` model, or no provider), drafts come from templates: a heading becomes "what is <heading>" and a rare noun phrase of a chunk becomes a question about it. The phrase and heading must not appear verbatim in the seed chunk's own title. Template drafts have `method = template`, no reference answer, and carry the warning `lexical_bias` in reports. |
| EVL-071 | **Lexical flattery check.** A report on a set holding at least `evaluation.stats.min_queries` drafted queries includes the baselines `bm25_only` and `dense_only` and shows `lexical_bias_index` = hit@10 of `bm25_only` minus hit@10 of `dense_only`, for drafted queries and, when at least 30 `[CAL]` exist, for user-written ones, so a flattered keyword score is visible (research 05, 4.2). |

### 5.4 Keeping a golden query valid, storage and export

A gold entry is tied to the content hash of the version it was labelled against (spec 01). Validity is checked at the start of every `eval_run` and after a sync that changed any source named by a gold entry.

| Case | Action |
|---|---|
| Entry with a `quote`; the source's current version has the same hash | `valid`. |
| Entry with a `quote`; a newer version exists | Re-anchor `quote` in the current version with spec 01's re-anchoring (`query.verification.reanchor_min_similarity`). Found: rebind to the new hash and offsets, keep `rebound_from`, `valid`. Not found: the entry is `stale`. |
| Document-level entry; the source's current hash differs | The entry stays and is scored. The query gets `needs_review`, and the report counts these as `changed_since_labelled`. |
| The source was removed or expired | The entry is `orphaned`. |
| A query with no valid entry | `stale` or `orphaned`, excluded from scoring, counted in the report, and the notice `EVL_GOLDEN_STALE` is raised once per session. |
| An unanswerable query | Stays valid. If an `eval_run` finds a chunk added or changed since the query was confirmed in its top 10, the query becomes `needs_review` and is left out of that run's abstention score. |

| ID | Requirement |
|---|---|
| EVL-072 | Validity checks make no model call and never rewrite a user's `quote`; a rebound stores the old values in `rebound_from`. A query with some stale entries and at least one valid one is scored on the valid ones and flagged `partial_gold`. |
| EVL-073 | Golden queries live in the corpus database, so a snapshot, export or deletion of the corpus carries or removes them with it. |
| EVL-074 | `golden_add` with `method = import` and the CLI read and write golden queries as JSON Lines, one record per line with the fields of 5.1. Import skips records whose `golden_id` exists, re-checks validity (5.4) and reports counts. Imported records keep their `origin`. |

## 6. Metrics and statistics

Implemented directly. No evaluation framework is a dependency (research 05, 4.1). The repository's tests may cross-check against `ir_measures` or `pytrec_eval` as a development-only oracle.

### 6.1 Matching

| ID | Requirement |
|---|---|
| EVL-080 | **Document level (default).** A returned item matches a gold entry when its `source_id` equals the entry's. The ranked list is collapsed to its first occurrence of each source, and a rank is the position in the collapsed list. |
| EVL-081 | **Chunk level.** For a gold entry with a span, a returned chunk matches when its placement in the same source version overlaps the span by at least half the shorter of the two lengths `[CAL]`. Gold is a set (research 05, 4.2): any matching chunk counts, and the numerator of recall counts each gold entry at most once. |
| EVL-082 | Evaluation requests a ranked list of `evaluation.eval_result_size` (20 `[CAL]`) items before token-budget truncation. |

### 6.2 Retrieval and ranking metrics (answerable queries)

For a query with relevant set R (grades g), ranked list L of unique units:

| Metric | Definition |
|---|---|
| `hit@k` | 1 if any of the first k units is in R, else 0. |
| `recall@k` | Number of relevant units among the first k, divided by the number of relevant units in R. |
| `mrr@10` | `1 / rank` of the first relevant unit within 10, else 0. |
| `ndcg@10` | `DCG / IDCG`, with `DCG = Σ g_i / log2(i + 1)` over the first 10 ranks and IDCG the same sum over R sorted by grade. Linear gain, because grades are 0 to 2. |
| `ap@20` | Sum over k up to 20 of precision at k times `rel_k` (1 if the unit at k is relevant), divided by the smaller of 20 and the number of relevant units. |

| ID | Requirement |
|---|---|
| EVL-083 | Headline metrics are `hit@10`, `recall@10`, `mrr@10` and `ndcg@10`. `hit@5`, `hit@20`, `recall@5`, `recall@20`, `ap@20` are also reported (research 05, 4.5). Prefix quality (8.2) uses `recall@20`. |
| EVL-084 | The primary metric of a comparison is stated in the report before any result is shown. The default for a retrieval comparison is `ndcg@10` at document level. Per-query values are stored with the run, so any interval or test can be recomputed. |

### 6.3 Abstention, citation and answer metrics

| Group | Metric | Definition |
|---|---|---|
| Abstention | `abstain_recall` | Unanswerable queries with `confidence.level = none`, divided by unanswerable queries. `flag_recall` also counts `weak`. |
| | `false_abstain_rate` | Answerable queries with level `none`, divided by answerable queries. |
| | `calibration` | `hit@10` of answerable queries per confidence level, with Wilson intervals. A well-behaved system has `strong` above `weak` above `none`. |
| | `confidence_auc` | Area under the ROC curve (Mann-Whitney U) of an ordinal score (`strong` = 2, `weak` = 1, `none` = 0) against `hit@10` of answerable queries, with a bootstrap interval. |
| Citation | `quote_integrity` | Items whose quote equals the stored extracted text at its offsets (spec 01, DAT-198), divided by items returned. Expected 1.0; any lower value is a defect. |
| | `used_rate`, `uncited_rate`, `never_engaged_rate` | From 3.2, with denominators. |
| | `phantom_use` | Feedback `used` labels not in the package. Always zero, as EVL-021 refuses them; counted for the audit. |
| | `cite_precision`, `cite_recall` (answer mode) | The answer is split into sentences. `cite_precision` is the share of citations whose evidence entails the sentence it supports; `cite_recall` is the share of sentences entailed by their own cited evidence. Entailment is judged by the `nli` model on sentence pairs (free), or by `eval_judge` when chosen (research 05, 4.5; ALCE-style). |
| Answer | `correct` | `eval_judge` grade of the answer against `reference_answer`: 2 correct, 1 partly, 0 wrong. Reported as the share graded 2, and the mean. |
| | `faithfulness` | Share of answer sentences entailed by at least one returned evidence item. |
| | `abstain_correct` | On unanswerable queries, share of answers that decline to answer. |

### 6.4 Intervals and significance

| ID | Requirement |
|---|---|
| EVL-090 | **Proportions** (`hit@k`, abstention rates, accuracy, help rate) use the Wilson interval at level `1 - alpha`, with `alpha` = `evaluation.stats.alpha` (0.05 `[LIT]`, the conventional level). |
| EVL-091 | **Means** (`recall@k`, `mrr@10`, `ndcg@10`, `ap@20`, grades) use the percentile bootstrap over queries: draw `evaluation.stats.bootstrap_resamples` (10,000 `[CAL]`) samples of n queries with replacement, take the mean of each, and report the `alpha/2` and `1 - alpha/2` quantiles. The random seed is the first 8 bytes of SHA-256 of the `run_id`, so a report can be reproduced. |
| EVL-092 | **Paired comparison.** To compare configuration C with baseline B on a metric, form `d_i = x_C,i - x_B,i` for each query i scored in both, with the same queries, the same index epoch and the same result size. `Dbar` is the mean of d. The interval `[L, U]` is the paired percentile bootstrap of EVL-091 applied to d. When a bake-off or run compares k candidates with the baseline, `alpha` is replaced by `alpha / k` (Bonferroni). |
| EVL-093 | For a per-query binary outcome the exact two-sided sign test on the discordant pairs is also reported. |
| EVL-094 | **Minimum sample.** With fewer than `evaluation.stats.min_queries` (30 `[CAL]`) scored queries no interval is shown for a mean, and a comparison's label is `inconclusive`. |
| EVL-095 | A noise margin `delta` is the largest difference that is treated as no difference. `evaluation.stats.noise_margin` (0.02 `[CAL]`, in units of the metric on a 0 to 1 scale) is the default, and 8.2 may set another for a role. |

**The exact meanings** (spec 09, MOD-145 and MOD-158; spec 06 must use these definitions and not restate them). For C against B with paired interval `[L, U]` computed under EVL-092 and EVL-094:

| Phrase | Meaning |
|---|---|
| **significantly better** | `L > 0`: the interval lies wholly above zero. |
| **significantly worse** | `U < 0`: the interval lies wholly below zero. |
| **not significantly worse** | `L > -delta` (non-inferiority). The two phrases are not complements. A loss that is real but smaller than `delta` is both significantly worse and not significantly worse, and the second is the one used for a decision. A comparison with too few queries, or an interval so wide that `L <= -delta`, is not "not significantly worse", whatever the sample size. |
| **tie** | `L > -delta` and `U < delta`. The two are within the noise margin of each other. |

| ID | Requirement |
|---|---|
| EVL-096 | Every comparison carries one label: `better` (significantly better); `tie`; `not_worse` (not significantly worse, neither of the first two); `worse` (significantly worse and not "not significantly worse"); or `inconclusive`. |
| EVL-097 | Spec 09 and spec 06 read only the label and the numbers `Dbar`, `L`, `U`, `n`, `delta`. "Significantly better" in MOD-145 means label `better`. "Not significantly worse" in MOD-145 and MOD-158 means label `better`, `tie` or `not_worse`. |
| EVL-098 | A result whose primary metric depends on a judge that is not validated (EVL-145) has its label capped at `inconclusive`. |
| EVL-099 | The noise margin that spec 09 (section 7, step 6) asks for is `delta` for role `embed` (8.2). Two embedders tie when the `tie` predicate holds for their paired interval, even if the label is `better`; the smaller then wins. |

The non-inferiority rule exists because "fails to show worse" with no sample-size condition would pass every comparison made on five queries.

## 7. Validation of weak-result signals

Spec 05 defines the signals (research 05, section 1) and spec 06 decides which to keep. This section defines how predictive value is measured (D-036: every signal is validated against the corpus's own results). Research 05 (1.1, 6.1) cites the AUC bar of 0.65 as a practitioner heuristic from one article, and the signals as hypotheses.

### 7.1 Labels

**`golden`** (best): bad is an answerable query with `hit@10 = 0`, good is `hit@10 = 1`. Queries run with `origin = eval` store the same `query_signal` rows as live queries. **`feedback`**: bad is `sufficient = no`, good is `yes`, `partly` is excluded; sparse, and per-agent bias is shown. **`implicit`** (weak): bad is `reformulation` or `deeper_request`, good is `settled`; reported on its own, never merged with the other two.

### 7.2 Procedure and record

For each signal name present on at least `evaluation.signal_validation.min_each_class` (20 `[CAL]`) bad and as many good labelled queries:

1. Take the raw `value` of the signal (not its `fired` flag) for each labelled query.
2. Orient the signal so that a higher value should mean bad. The orientation is given by spec 05 with the signal; if absent, both are tried and the better is reported with `orientation_fitted = true`.
3. AUC = P(value of a random bad query > value of a random good one) + half the ties (Mann-Whitney U). Interval: percentile bootstrap of EVL-091.
4. For the bottom decile of the corpus's own live history (research 05, Q2), report `precision_at_decile` (bad share among queries whose value falls in that decile) and `lift` = that share divided by the bad share overall.
5. Write a `SignalValidation`: `corpus_id`, `signal`, `label_source`, `n_bad`, `n_good`, `auc`, interval, `orientation`, `precision_at_decile`, `lift`, `validated`, `index_epoch_range`, `chunk_count_at_validation`, `embed_fingerprint`, `computed_at`. It is stored in the corpus database (`eval_records`, spec 02 section 5).

| ID | Requirement |
|---|---|
| EVL-110 | `validated` is true when `auc >= evaluation.signal_validation.min_auc` (0.65 `[LIT]`, research 05 1.1 and 6.1, as a practitioner heuristic) and the interval's lower bound is above 0.5. With too few labels `validated` is null and the record says `insufficient_data`; it is never false for lack of data. |
| EVL-111 | Rank-based signals: a signal computed from a fused list that kept only ranks (RRF) has no score information (research 05, 1.1). Spec 05 must give the raw score before fusion; a signal without a raw value is reported as `no_raw_value`. |
| EVL-112 | `SignalValidation` records are keyed to a corpus state. A record is `stale` when the chunk count has changed by more than `evaluation.signal_validation.material_change_pct` (20 `[CAL]`) from `chunk_count_at_validation`, or the `embed` fingerprint, the fusion switch or the reranker fingerprint has changed. Spec 06 reads `stale`; this spec does not trigger anything. |
| EVL-113 | `eval_run` with `kind = signals` runs the golden queries (and, when asked, replays mined ones) under the corpus's current configuration, stores signal values, and writes the `SignalValidation` records. Feedback and implicit validation are recomputed from the log on request without a run. The output is statistics only: this spec decides no threshold for a signal and no escalation. |

## 8. The test of each model role

Spec 09 runs the bake-off and asks this section for the test set and the quality figure of a role. A role test is one function: `run_role_test(role, candidate, test_set)` returns per-item scores and the primary metric (which spec 09 compares under 6.4).

### 8.1 Test data

Bundled test data is small and licensed so the Apache-2.0 distribution stays clean (research 05, 4.4).

| Bundled set | Content | Licence | Roles |
|---|---|---|---|
| `scifact-subset` | Claims with evidence and the abstracts they cite | Claims CC BY 4.0, abstracts ODC-By 1.0, attribution manifest shipped | `embed`, `rerank`, `nli` (supports, refutes, no evidence mapped to entailment, contradiction, neutral) |
| `fx-retrieval`, `fx-nli`, `fx-ner`, `fx-shape` | About 50 queries over about 100 passages; about 90 sentence pairs, 30 per class (negation, numbers, versions, unrelated); about 50 sentences with entity spans; about 200 queries labelled with the six shapes | Apache-2.0, authored in the repository | `embed` and `rerank`; `nli`; `ner`; `classify` |
| `fx-prefix`, `fx-extract`, `fx-summarize`, `fx-vision` | About 40 context-dependent short documents with questions; about 40 chunks with entity and relation labels; about 20 passage clusters with key facts; about 30 generated charts and diagrams with fact lists | Apache-2.0, authored | `prefix`; `extract`; `summarize`; `vision` |
| `fx-conflict`, `fx-answer`, `fx-judgecheck` | About 50 passage pairs with conflict type and preferred claim; about 50 questions with passages and reference answers (10 unanswerable); about 60 human-graded answers | Apache-2.0, authored | `judge`; `synthesize`; judge validation (section 9) |

About 50 items per role follows research 05, 4.4 and 6.4. `scifact-subset` is the only third-party data bundled.

| ID | Requirement |
|---|---|
| EVL-120 | No data under a share-alike, non-commercial, no-derivatives, gated, unknown or unverified licence is bundled (research 05, 4.4). Datasets that are **not bundled** are listed in a manifest with licence, source and size: MS MARCO (non-commercial), ContractNLI (CC BY-NC-SA 4.0), ANLI (CC BY-NC 4.0), SNLI (CC BY-SA 4.0), Few-NERD (CC BY-SA 4.0), HotpotQA, ArguAna and SCIDOCS (CC BY-SA 4.0), MultiNLI (mixed), LLM-AggreFact (CC BY-ND 4.0, gated, evaluation only), MuSiQue (CC BY 4.0, but its Wikipedia passages are not cleared, research 05 4.4). Sets with no licence stated or an unverified one (FiQA, NFCorpus, CoNLL-2003, WikiANN, RAGTruth, ALCE data) are not offered. |
| EVL-121 | A listed set can be fetched on the user's request. The fetch needs separate approval that shows licence, size and source, and an entry in `evaluation.datasets.acknowledged` naming the dataset and its licence. A fetch is a network call and follows spec 15's network policy. The set is used on the user's machine only and never redistributed. `mteb` and `beir` may be user-installed extras that fetch such sets; the plugin does not depend on them. |
| EVL-122 | The three kinds of test data (bundled, golden queries of the corpus, queries drafted from the corpus) are tagged on every item. A report gives the result for each kind and, where all three exist, the pooled result. A role test with only bundled data is labelled `generic`: it does not show that a model suits this corpus. |

### 8.2 Per role

"Minimum sample" is the size at which a usable result is expected `[CAL]`. EVL-094's floor of 30 applies to every role. `delta` is the noise margin of EVL-095 unless a row sets its own.

| Role | What is measured | Test data | Primary metric | Minimum sample |
|---|---|---|---|---|
| `embed` | Dense retrieval over a test collection (the gold sources plus distractors, at most `evaluation.bakeoff.collection_max_chunks`, 20,000 `[CAL]`, MOD-146), not the whole corpus. Also query latency and chunks per second (spec 09). | `fx-retrieval`, `scifact-subset`, the corpus's golden queries, drafted queries | `ndcg@10`, document level; `delta` 0.02 | 100 queries |
| `rerank` | Reordering of the same pool for every candidate: the top 20 of the corpus's fused list (research 05, 6.4). A candidate `none` (no rerank) is always included, so headroom shows. | As `embed` | `ndcg@10` of the reranked list; `mrr@10` | 100 queries |
| `nli` | Three-way label on sentence pairs, the way spec 08 uses it (sentences scored, maximum contradiction probability over pairs; research 08 section 5 and 6). Two-way models are scored on entailed versus not entailed and cannot separate contradiction from neutral, so they are marked `two_way`. A second slice scores long passages split into sentences against truncation, because strong consistency models do not always detect conflicts and long input hurts (research 08, section 5). Also `ms_per_pair`. | `fx-nli`, `scifact-subset`, pairs drafted from the corpus (a sentence, a rewritten contradiction, a paraphrase, an unrelated sentence) | Contradiction-class F1 at spec 08's contradiction threshold; macro-F1 and unrelated-pair false alarm rate also reported | 30 pairs per class |
| `ner` | Span-level micro F1 by exact match after normalization, ignoring type (the T4 graph keys on strings) and also by type. | `fx-ner`; corpus sentences annotated by the user, or silver labels from a stronger model, flagged `silver` | Micro F1, untyped | 50 sentences and 200 spans |
| `classify` | Query-shape accuracy of the rules, a local classifier or an LLM. | `fx-shape`; golden queries with `shape`; mined queries a person labelled | Macro F1 over shapes; confusion between `lookup` and `multi_entity` reported (research 05, 6.4) | 150 queries, 15 per shape. A shape with fewer is left out of the mean and listed |
| `query_assist` | Relevance tests the way spec 04 uses them: a query and a passage, relevant or not, scored against gold relevance. Phrasings and sub-queries are scored by their end-to-end effect on retrieval, with a candidate `none` (original query only) always included. Also cost and latency per call. | `fx-retrieval`; golden queries with chunk-level gold | F1 of the relevance test; change in `recall@20` for phrasings | 100 query and passage pairs; 50 queries |
| `prefix` | End-to-end effect: retrieve on the test collection built with the candidate's prefixes and on one built without (candidate `none`), then compare. Also prefix validity rate (MOD-024) and cost per chunk (research 05, 6.4; the effect is stated as a change in the top-20 failure rate). | `fx-prefix`; golden queries with chunk-level gold | `recall@20` at chunk level; `delta` 0.02 | 100 queries; the collection is at most 2,000 chunks `[CAL]` because each costs a call |
| `extract` | Entity F1 and relation F1 (head, relation, tail normalized, exact or span overlap of at least 0.5 `[CAL]`), grounding rate (every entity has a supporting span, MOD-024), parse failure rate. | `fx-extract`; 30 to 50 chunks of the corpus labelled by the user (research 05, 6.4) | Micro F1 over entities and relations | 30 chunks |
| `summarize` | Key-fact coverage of a community report (share of reference facts stated, graded by the judge), unsupported-claim rate (claims not entailed by member passages). | `fx-summarize`; clusters from the corpus with facts drafted by another model, flagged `silver` | Key-fact coverage, with the unsupported-claim rate as a stated limit | 20 clusters |
| `judge` | Conflict type macro F1 and preferred-claim accuracy on pairs with a known type; rate of `unresolved` where a ruling exists. | `fx-conflict`; the corpus's saved rulings, which are human labels (spec 08) | Preferred-claim accuracy; type macro F1 | 50 pairs, 10 per type shown |
| `synthesize` | Answer mode: `correct`, `faithfulness`, `cite_precision`, `cite_recall`, `abstain_correct` (6.3), on the evidence that retrieval returns. | `fx-answer`; golden queries with `reference_answer` | Share of answers graded `correct` | 50 queries, including 10 unanswerable |
| `vision` | Figure descriptions: key-fact coverage and hallucination rate (statements not in the fact list), graded by the judge on text facts, not on the image. | `fx-vision`; corpus figures with facts the user confirmed | Key-fact coverage, with the hallucination rate as a stated limit | 20 figures |

| ID | Requirement |
|---|---|
| EVL-124 | A role test runs the same items for every candidate and for the current model, in the same order, with one seed. A candidate's failure on an item (parse failure, timeout, refusal) scores zero, is counted and reported, and is never dropped from the denominator. |
| EVL-126 | The role test returns the data spec 09 needs for MOD-144: per-candidate primary metric with interval, the paired label against the current model (6.4), secondary metrics, `n`, and the `generic` or `corpus` tag (EVL-122). |
| EVL-128 | **Pilot comparison** (spec 06, ESC-092). `eval_run` accepts a `sources` filter that restricts the test queries to those whose gold lies in the named sources and the test collection to those sources. For the `prefix` test it reuses prefixes already built for those sources instead of generating them, so a pilot is measured on what it built. |
| EVL-127 | **Index check** (MOD-152 step 4). `eval_run` with `kind = check_indexes` runs the corpus's test queries on two vector indexes of the same corpus. The test queries are the active golden queries, `confirmed` first; with none, drafted ones (5.3), by the template method when an LLM is not allowed. It reports `ndcg@10`, `recall@10`, `hit@10`, query latency and disk for each, the paired label of the new index against the old, and the counts by query origin. |

### 8.3 A reduced bake-off (MOD-133)

A user may limit a bake-off by time. The job then uses `n = floor(limit / (candidates × seconds per item))` items per candidate, drawn at random with a fixed seed and stratified by origin and shape.

| ID | Requirement |
|---|---|
| EVL-130 | A reduced bake-off states the loss of power: it reports `n`, the full-size `n`, and the **minimum detectable difference** `MDE = (z_(1-alpha/2k) + z_(0.80)) × sd_d / sqrt(n)`, where `sd_d` is the observed spread of per-query differences (the assumed 0.3 `[CAL]` before any is observed), `k` the number of candidates, and 0.80 the power. |
| EVL-131 | Halving `n` raises the MDE by `sqrt(2)`, about 41 %. The report shows the MDE for the run and the `n` that would reach `delta` (section 11). |
| EVL-132 | Below the role's minimum sample (8.2) the bake-off still completes, because gate 3 may be satisfied by a reduced run (MOD-133). The report carries `EVL_UNDERPOWERED`. Labels follow EVL-096, so an interval too wide to exclude a loss of `delta` gives `inconclusive` and MOD-145 reads "keep the current model". A reduced run cannot show that a candidate is not worse unless its interval is narrow enough. |

MDE at power 0.80, `alpha` 0.05, `sd_d` 0.3 `[CAL]`, one candidate: n = 25, 0.17; n = 50, 0.12; n = 100, 0.084; n = 200, 0.059. With four candidates (`alpha/4`) the factor 2.80 becomes 3.34: n = 50, 0.14; n = 100, 0.10.

## 9. Judge hygiene

Any metric graded by a model (`correct`, key-fact coverage, hallucination, `cite_*` when `eval_judge` is chosen) follows these rules. Research 05 (4.3) finds LLM judges track system rankings overall and are weakest at the top.

| ID | Requirement |
|---|---|
| EVL-140 | The judge is the model assigned to `eval_judge`. It is never the model under test (MOD-006), and never the model that drafted the test items being graded. If the assignment equals either, MOD-006's substitution applies, and the report names the judge used. When the judge and a candidate are from the same provider family, the report carries `EVL_JUDGE_SAME_FAMILY`. |
| EVL-141 | **Blinding.** The judge receives each candidate's output under a random label per item. Model names, fingerprints and provider names are not in its input. |
| EVL-142 | **Order.** When two outputs are compared, their positions are randomized per item with the run's seed. With `evaluation.judge.both_orders` (true `[CAL]`) each pair is judged in both orders and a verdict counts only if both agree. A disagreement scores a tie. |
| EVL-143 | **Rubric.** The rubric, grading scale and prompt are text files in the repository with a version. Their SHA-256 (`rubric_sha256`) is recorded in every report. The judge runs at temperature 0, with structured output validated as in MOD-195. |
| EVL-144 | **Check against humans.** A `judge_validation` record per (judge fingerprint, rubric hash) holds the judge's agreement on `fx-judgecheck` and any user-graded items: accuracy, and Cohen's kappa with a bootstrap interval, over at least `evaluation.judge.min_check_items` (50 `[LIT]`; research 05 4.3 gives 50 to 100) items. The judge is `validated` when the lower bound of kappa is at least `evaluation.judge.min_kappa` (0.6 `[CAL]`). The check runs once per pair and is repeated when either changes. |
| EVL-145 | A result graded by a judge that is not `validated` has `judge_status = unvalidated` and its label is capped at `inconclusive` (EVL-098), unless the user sets `evaluation.judge.accept_unvalidated`. The result then shows the label it would have had as `label_if_accepted`. Reference answers are labelled as such and kept separate from the outputs under test. |

## 10. Reports

| ID | Requirement |
|---|---|
| EVL-150 | A run report holds: `run_id` (`ev_` + UUIDv7), kind (`golden_run`, `configs`, `tiers`, `signals`, `check_indexes`), corpus, start and end, plugin version, the index epoch, and a `reproducibility` block (seed, resamples, configuration hash, rubric hash, model fingerprints, tokenizer). |
| EVL-151 | It describes the test set: counts by origin, review state, answerability and shape; stale and excluded queries and why; `changed_since_labelled`; `partial_gold`; the share of drafted queries and their rejection rates. |
| EVL-152 | Per configuration: every metric of 6.2 and 6.3 that applies, with intervals, overall and per shape; the baselines `bm25_only` and `dense_only`; latency p50 and p95, CPU time, tokens and cost. |
| EVL-153 | Per comparison: primary metric, `Dbar`, `[L, U]`, `n`, `delta`, the label, `mde`, the sign test, and the number of queries needed to resolve `delta` at the observed `sd_d` (section 11). |
| EVL-154 | Warnings, each with a code: `EVL_UNDERPOWERED`, `circular`, `lexical_bias`, `judge_unvalidated`, `unreviewed_share_high` (more than 50 % `[CAL]` unreviewed), `unanswerable_share_low`, `golden_stale`. |
| EVL-155 | A run is stored as JSON (authoritative) with a Markdown summary at `<corpus dir>/evals/<run_id>.json` and `.md`. A bake-off report is stored by spec 09 under `<data home>/models/bakeoffs/` (MOD-144); its quality block is the content of EVL-126. |
| EVL-156 | A report is never overwritten; re-running creates a new `run_id`. Reports are kept until the user deletes them, hold golden query text and no log rows, and are not exported by default (EVL-015). `eval_report` can regenerate a summary from the stored per-query values without running any query or model. |

## 11. Sample-size guidance

Queries needed to detect a mean paired difference `delta` with power 0.80 at two-sided `alpha` 0.05: `n = (1.96 + 0.84)^2 × sd_d^2 / delta^2 = 7.85 × sd_d^2 / delta^2` (research 05, 3.2). The formula is `[LIT]`. The spread `sd_d` of per-query differences is not measured; research 05 assumes 0.3, and the three values are `[CAL]`. Round up.

| `delta` (metric points on 0 to 1) | `sd_d` = 0.2 `[CAL]` | `sd_d` = 0.3 `[CAL]` | `sd_d` = 0.4 `[CAL]` |
|---|---|---|---|
| 0.02 | 785 | 1,767 | 3,140 |
| 0.05 | 126 | 283 | 503 |
| 0.10 | 32 | 71 | 126 |
| 0.15 | 14 | 32 | 56 |

Informative-pair comparisons (win rate among queries where the two differ, exact sign test, power 0.80, `alpha` 0.05; research 05, 3.2): `n = ((1.96 × 0.5 + 0.84 × sqrt(w(1-w))) / (w - 0.5))^2`. If half the queries are ties, double the queries to get that many informative ones (research 05, 3.2).

| True win rate `w` | 0.70 | 0.65 | 0.60 | 0.55 |
|---|---|---|---|---|
| Informative queries needed `[LIT]` | 47 | 85 | 194 | 782 |

Half-width of the Wilson 95 % interval for a proportion near 0.8 `[LIT]` (research 05, 3.2): n = 50, 11 points; n = 100, 8; n = 300, 4.5.

| ID | Requirement |
|---|---|
| EVL-160 | `eval_report` shows these tables and recomputes the first with the observed `sd_d` of the run. A golden set under 100 queries carries the note that it can resolve only differences of about 10 points or more (research 05, 3.2). |

## 12. Tools

All five are in the `admin` toolset except `feedback`. Spec 10 gives the schemas. Errors have `code`, `message`, `retryable`, `hint` (MST-100). Notices (MST-201), each once per session: `EVL_LOG_WRITE_FAILED`, `EVL_GOLDEN_STALE`, `EVL_INTERLEAVE_ACTIVE`, `EVL_UNDERPOWERED`, `EVL_JUDGE_SAME_FAMILY`.

**`feedback`** (query toolset, no approval). Section 3.1. Errors: `EVL_UNKNOWN_QUERY`, `EVL_UNKNOWN_EVIDENCE`, `EVL_FEEDBACK_WINDOW_CLOSED`, `EVL_LOG_DISABLED`.

**`eval_run`** (no approval; a paid run asks for consent). Starts a background job (D-026) and returns `job_id`, after returning an estimate. Inputs: `corpus`; `kind` (`golden_run`, `configs`, `tiers`, `signals`, `check_indexes`); `configurations` (a list whose entries each name a tier, a set of switch overrides, or an index identifier; `check_indexes` takes two index entries); `test_set` (origins to include, `confirmed_only`, `max_queries`, `seed`); `baselines` (default true); `use_judge`; `estimate_only`. The estimate lists queries, per-query model calls, tokens, USD and time per cost class. A run that makes no model call and no heavy build is `free`; a judge or LLM-drafted data makes it `paid` (EVL-170). A configuration that needs an index that does not exist is reported `not_available` with what is missing (MST-074 forbids exceeding the corpus's tier). Evaluation queries bypass the result cache, have `origin = eval`, and do not trigger shadow runs or conflict-ruling proposals. Errors: `COR_CORPUS_NOT_FOUND`, `EVL_NO_TEST_QUERIES` (with the offer to draft), `EVL_CLOUD_NOT_PERMITTED`, `EVL_CONSENT_DECLINED`, `EVL_JUDGE_UNAVAILABLE`, `EVL_CONFIG_INVALID`.

**`eval_report`** (no approval, read only). Inputs: `view` (`run`, `runs`, `tiers`, `signals`, `golden`, `judge`, `log_summary`), `corpus`, `run_id`, `level`, `by_shape`. `tiers` returns `tier_contribution` (4.4) for each tier of the corpus; `signals` returns `SignalValidation` records; `golden` the composition and validity of the golden set; `log_summary` counts, signal rates (EVL-032) per agent, feedback rate and size. Output: the report (section 10). Errors: `EVL_RUN_NOT_FOUND`, `COR_CORPUS_NOT_FOUND`.

**`golden_add`** (no approval; drafting or judging with a provider is `paid` and asks consent). Inputs: `corpus`; `method` (`user`, `mine`, `draft`, `review`, `import`); for `user`: `query`, `answerable`, `gold` entries (addresses, or source plus quote), `shape`, `reference_answer`; for `mine`: `since`, `max`; for `draft`: `count`, `draft_method` (`llm` or `template`), `unanswerable_share`, `estimate_only`; for `review`: `golden_id`, `action` (`confirm`, `edit`, `retire`), where `edit` takes its new values from the `user` fields; for `import`: a file. Output: counts added, skipped (with reasons), rejected by the leakage filter, and the estimate for `draft`. Errors: `COR_CORPUS_NOT_FOUND`, `EVL_GOLDEN_INVALID`, `EVL_CLOUD_NOT_PERMITTED`, `EVL_CONSENT_DECLINED`.

**`query_log`** (no approval; purge needs approval on every call). `action`: `view` (filters: time, corpus, agent, `query_id`, shape, outcome, has feedback; paged), `stats` (counts and size), `export` (a local JSON Lines file the user names, with masked text, never to a provider), `purge` (EVL-010). Output rows hold what 2.1 lists. Errors: `EVL_PURGE_SCOPE_REQUIRED`, `EVL_APPROVAL_DECLINED`, `EVL_UNKNOWN_QUERY`. On a host with no approval mechanism, purge returns a pending approval (MST-133) and deletes nothing.
## 13. Privacy and cost

| ID | Requirement |
|---|---|
| EVL-170 | Evaluation has the cost classes of master spec 6.3. Computing metrics, intervals, signal rates, validity checks, template-drafted sets, shadow runs and local-model role tests is `free` (a large embedding rebuild for a test collection is `cpu-heavy`). Drafting by an LLM provider, a judge on a provider, and a role test of a paid candidate are `paid`: `eval_run`, `golden_add` and `model_bakeoff` show an estimate (items, tokens, USD, time, from spec 09's `estimate`) and wait for consent through elicitation, and spec 13's budget check applies. A host-delegated judge is `delegated`. |
| EVL-171 | A run is stopped when its spend passes `models.bakeoff.overrun_factor` (1.2 `[CAL]`) times its estimate (MOD-141), keeps the results so far and labels them partial. |
| EVL-172 | Nothing in the log or an evaluation leaves the machine (MST-111), except text sent to a provider the user configured under EVL-173. Datasets are fetched only under EVL-121. No telemetry about evaluation is sent anywhere. |
| EVL-173 | Before any call that carries text from a corpus to a cloud provider, the corpus's cloud permission (master spec 8.4, spec 15) is checked for every corpus whose text is in the call. This covers drafted questions, a judge's inputs (query, passages and candidate outputs), and a cloud candidate in a role test. `unset` triggers the D-039 prompt. `local_only` refuses the call with `EVL_CLOUD_NOT_PERMITTED`, and the work proceeds with local models, or with the template method for drafts, or not at all. |
| EVL-174 | A cloud permission of `allow` never extends to the query log: log rows are never sent to a provider. A mined golden query is sent only as a test item, under EVL-173. |
| EVL-175 | Evaluation of a `local_only` corpus can run in full with local models. `eval_judge` for that corpus must then be a local model; if none is assigned, judged metrics are `not_measured` and say why. |
## 14. Configuration keys

Spec 12 compiles these. The root is `evaluation` (master spec section 10).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `evaluation.log.enabled` | bool | true | EVL-007. |
| `evaluation.log.retention_days`, `.rollup_retention_days` | int | 90, 365 `[CAL]` | EVL-006. |
| `evaluation.log.agent_label` | text | empty | Fixed label for this server's agent (EVL-002). |
| `evaluation.feedback_window_h` | int | 24 `[CAL]` | EVL-021. |
| `evaluation.signals.requery_window_s`, `.engagement_window_s` | int | 90, 600 `[CAL]` | Windows of 3.2. |
| `evaluation.signals.requery_jaccard`, `.requery_cosine` | float | 0.5, 0.85 `[CAL]` | `reformulation` similarity rule. |
| `evaluation.signals.min_feedback_rate` | float | 0.2 `[CAL]` | EVL-033. |
| `evaluation.shadow.sample_rate` | float | 0.05 `[CAL]` | EVL-040. 0 turns shadow off. |
| `evaluation.shadow.max_per_day`, `.timeout_ms` | int | 200, 5000 `[CAL]` | EVL-040, EVL-041. |
| `evaluation.shadow.allow_paid` | bool | false | EVL-042. |
| `evaluation.shadow.min_informative` | int | 30 `[CAL]` | `sufficient` flag, 4.4. |
| `evaluation.shadow.interleave`, `.interleave_rate` | bool, float | false, 0.05 `[CAL]` | EVL-050. |
| `evaluation.golden.draft_count`, `.max_per_source`, `.min_chunk_tokens` | int | 100, 5, 40 `[CAL]` | EVL-064. |
| `evaluation.golden.unanswerable_share` | float | 0.15 `[CAL]` | EVL-068. |
| `evaluation.golden.min_unanswerable_share` | float | 0.10 `[LIT]` | EVL-062. |
| `evaluation.golden.leak_overlap_max`, `.leak_ngram_max` | float, int | 0.5, 6 `[CAL]` | EVL-066. |
| `evaluation.golden.mine_requires_feedback` | bool | true | EVL-060. |
| `evaluation.stats.alpha` | float | 0.05 `[LIT]` | EVL-090. |
| `evaluation.stats.bootstrap_resamples`, `.min_queries` | int | 10000, 30 `[CAL]` | EVL-091, EVL-094. |
| `evaluation.stats.noise_margin` | float | 0.02 `[CAL]` | EVL-095. |
| `evaluation.eval_result_size`, `.bakeoff.collection_max_chunks` | int | 20, 20000 `[CAL]` | EVL-082; `embed` test collection. |
| `evaluation.signal_validation.min_auc` | float | 0.65 `[LIT]` | EVL-110. |
| `evaluation.signal_validation.min_each_class`, `.material_change_pct` | int | 20, 20 `[CAL]` | 7.2; EVL-112. |
| `evaluation.judge.both_orders` | bool | true `[CAL]` | EVL-142. |
| `evaluation.judge.min_check_items` | int | 50 `[LIT]` | EVL-144. |
| `evaluation.judge.min_kappa` | float | 0.6 `[CAL]` | EVL-144. |
| `evaluation.judge.accept_unvalidated`, `evaluation.datasets.acknowledged` | bool, list | false, empty | EVL-145, EVL-121. User config only. |

## 15. Milestones (D-041)

Each part goes in the earliest milestone that needs it.

| Milestone | Delivered | Why then |
|---|---|---|
| M1 | The query log with attribution, retention, purge, export exclusion and masking (section 2), with `found_by`; `feedback`; the implicit signals (3.2); the metrics and intervals module (6, no dependency); user-written and mined golden queries with validity checks (5.1, 5.2, 5.4); `eval_run` with `kind = golden_run` for one configuration with the two baselines; `eval_report` (`run`, `golden`, `log_summary`); `query_log`; `golden_add` with `user`, `mine`, `review`, `import`. | D-036 says the harness ships in the first release. The cold start needs about 100 logged queries before M3 can calibrate, and no log means no history. `found_by` must be recorded from the start for contribution analysis later. |
| M2 | `query_conflict` rows (CFL-062); `eval_run` with `kind = configs` to compare two configurations of one corpus (reranking on and off); the `nli` role test and the `rerank` role test. | T2 and conflict resolution arrive here, and T2 has to show it helps. |
| M3 | Shadow comparison, `tier_contribution`, interleaving option, `SignalValidation`, `eval_run` kinds `tiers`, `signals` and `check_indexes`; template-drafted golden queries; role tests for `embed` and `classify` and the reduced bake-off; sample-size guidance in reports. | The escalation engine (spec 06) and the bake-off (spec 09, M3) are consumers. The embedding swap check needs test queries when there are no golden ones. |
| M4 | LLM-drafted golden queries; the judge, its hygiene and `judge_validation`; role tests for `prefix`, `synthesize` and `judge`; citation and answer metrics. | Needs the text providers (spec 09, M4). |
| Later | `ner` with T4 (M5); `extract` and `summarize` with T5 (M6); `vision` with rich ingestion (M7). | Each follows its role. |

## Open points

1. **Interleaving versus "never changes the result".** Interleaving (4.3) gives the most sample-efficient comparison but returns a mixed list to the caller. It is off by default and specified as separate from shadow sampling. The project owner should confirm whether it is wanted at all, since it softens MST-012 (merge, never replace) for the sampled queries.
2. **MuSiQue.** Its own licence is CC BY 4.0, but whether its Wikipedia passages are share-alike was not verified (research 05, 4.4). It is listed as not bundled until checked.
3. **Spread of per-query differences.** `sd_d` of 0.2 to 0.4 is assumed, not measured (research 05, 3.2). The tables and the reduced bake-off's MDE will be revised from the first real runs.
4. **Sparse feedback.** Whether agents will call `feedback` often enough to make the `help_rate` of shadow runs informative is unknown. If `feedback_rate` stays low, shadow outcomes rest on engagement events, which are weaker. The first release should report the observed rate.
5. **Noise margin.** The 0.02 margin (EVL-095) is a starting value, and every role uses it until calibrated. Showing non-inferiority within 0.02 needs an interval half-width under 0.02, which is about 860 queries at `sd_d` 0.3 (1.96 × 0.3 / 0.02, squared), fewer when the two candidates behave alike (small `sd_d`). On a small golden set most candidates will therefore be `inconclusive`, and the embedder swap check (MOD-158) will often not pass without a larger test set. The owner may prefer a wider margin (for example 0.05) as the default.
6. **Drafter role.** Settled: there is no separate role. Drafting uses the model assigned to `synthesize`, and master spec section 7 now says so.
7. **Unanswerable queries and added content.** The check in 5.4 flags an unanswerable query only when an `eval_run` finds new content in its top 10. A query can become answerable in a way the retriever does not surface.
8. **Fixtures.** The `fx-` sets are specified by size and content, not yet written. They are authored in the milestone that first uses each.
9. **Identifiers.** Settled: `golden_id`, `run_id`, `bakeoff_id` and `session_id` are now in the master spec's identifier table (section 5).
