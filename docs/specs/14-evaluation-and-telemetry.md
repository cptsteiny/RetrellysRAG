# 14 - Evaluation and telemetry

| | |
|---|---|
| Status | in review |
| Last changed | 2026-11-19 |
| Implements decisions | D-018, D-019, D-028 (test side), D-036 (measurements only), D-039 (as applied to evaluation), D-041 |
| Requirement prefix | `EVL` |
| Depends on | 00 (master), 01 (identifiers, re-anchoring), 02 (storage rules for `logs/queries.db`), 05 (stages, weak-result signals), 06 (consumer of 4.4 and section 7), 07 (corpus deletion), 08 (conflict resolution records), 09 (bake-off orchestration), 12 (configuration), 13 (export, audit, budgets), 15 (cloud permission, secret masking) |

## 1. Purpose

This subsystem records what queries were asked and what came back, collects four kinds of quality signal, and measures whether a configuration, a tier or a model is better than another. It owns the query log, the `feedback` tool, golden queries, the metrics and their statistics, shadow comparison, the test of each model role, and the reports. It decides nothing: spec 06 decides escalation from the measurements given here, and spec 09 decides model switches from the labels given here.

`[LIT]` marks a figure supported by `docs/research/` (cited as research NN, section X). `[CAL]` marks a starting value to calibrate. A sample-size figure is derived by the formula cited and is `[LIT]` in its formula and `[CAL]` in the assumed spread.

### 1.1 Interfaces this spec needs from other specs

| From | Interface |
|---|---|
| 05 | Per query: the ordered stage list with timings (MST-110), shape and its source, weak-result signals as `(name, raw value, fired)`, confidence, per-item `found_by` (the tiers and stages whose own candidate list held the item), and `ranked_by_tier` (each lower tier's own ranked list, where the pipeline already computed it). `run_query(corpus, query, overrides, origin)` runs one query under a named configuration for evaluation and returns the same data. Spec 05 also evaluates the `requery` signal when a query runs, with both arms of the `reformulation` rule (3.2), and stores it in `query_signal` with the id of the earlier query; and it calls `interleave_merge` (EVL-054) when it builds the list for an interleaved query. |
| 04, 05 | `retrieve(corpus, query, tier, local_only)` runs the retrieval of a named tier and returns a ranked list of item ids (QRY-094, QRY-213). |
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
| `query` (one per `query_id`) | `query_id`; `started_at`, `total_ms`; `origin` (`live`, `eval`, `shadow`, `imported`); `tool` (`search`, `related` or `expand`, so the three can be told apart); agent attribution (2.2); `query_text` (masked, EVL-018); parameters: `depth`, `mode`, `as_of`, `resolution`, token budget, `steps`, `phrasings`, `detection`, `result_size`; `corpora` (list of `corpus_uid` with the `corpus_id` at query time, tier at query time, index epoch, retrieval weight; history is keyed on `corpus_uid` so it survives a rename, STO-270); `shape` (value, `source` = `hint`, `rules`, `classifier` or `llm`, confidence); `tier_path` (ordered tiers that ran, per corpus); `confidence` (level, reasons); `cache_status`; `cost` (tokens in, tokens out, USD, per stage); `outcome` (`ok`; `abstained`, a result with `evidence: []` and `confidence.level = none`, QRY-005; `error`) and error code; notice codes; `deeper` options offered; `notice_version` and `notice_sha256` of the `content_notice` sent (SEC-015). |
| `query_stage` | One per telemetry event (MST-110): `query_id`, `seq`, `offset_ms` from query start, stage name, corpus, tier, enabling switch, model and provider, tokens in and out, cost, `latency_ms`, cache status, outcome, reason code. |
| `query_signal` | One per weak-result signal computed: `query_id`, corpus, `name`, raw `value`, `percentile` against the corpus's history when known, `fired`, the `state` and `suppressed` values spec 05 assigns (QRY section 7), and `detail`, a small map that spec 05 fills for `requery` (`earlier_query_id`, `jaccard`, `cosine` or null, `arm`). Names and meaning belong to spec 05. |
| `query_result` | One per returned evidence item: `query_id`, `label` (`E1`...), `rank`, `corpus_uid`, the item id of QRY-094 (`chunk_id`, or `artifact_id` for a base-list artifact; both null for a `point`), `source_id`, `source_version_id`, `kind`, `found_by`, `contributing_tier`, per-stage rank, `verification`. Identifiers only. |
| `query_conflict` | Spec 08, 12.3, one per (`query_id`, `conflict_id`), with `type`, `candidate_type`, `type_confidence`, `mode`, `as_of`, `outcome`, `preferred`, `members_detail` (roles, loss reasons and the values compared; hashes and addresses, no passage text), `trace`, `rulings_applied`, `confidence`. |
| `feedback` | `feedback_id`; `query_id`; agent attribution; `at`; `sufficient`; `used` (labels and item ids); `missing`; `note`; `supersedes` (3.1). |
| `implicit_event` | `event_id`; `query_id` (the query the event is about); `kind` (3.2); `at`; `related_query_id` (B, for `reformulation`, `exact_repeat`, `deeper_request` and `page_request`; else null); `item_id` and `label` (for `expand_item`, `engaged` and `uncited`; else null); agent attribution; `superseded_by` (EVL-030). |
| `shadow_run` | `query_id`; corpus; tier; comparator; `status` (`pending`, `done`, `failed`, `dropped` with reason `timeout` or `busy`, `skipped` with reason `daily_cap` or `shadow_needs_paid`); the fields of EVL-043; `outcome` (4.2). |
| `daily_rollup` | Per day, corpus and agent key (EVL-002): live query count, abstentions, signal firing counts, feedback counts by answer, `feedback_rate` (EVL-024, as at the end of the day), shadow outcomes, mean cost and latency. No text. |

### 2.2 Requirements

| ID | Requirement |
|---|---|
| EVL-001 | Every query (including a cache hit, an error and an abstention) writes one `query` record, its `query_stage` rows, `query_signal` rows, `query_result` rows and `query_conflict` rows. Fields not yet known stay null. Spec 05 hands the record over through `log_query(record)` after the response is written (QRY-210), and offers a query for shadow comparison through `maybe_shadow(query_id, ranked_by_tier)` (QRY-211, section 4). |
| EVL-002 | Attribution holds `agent.name` and `agent.version` from the MCP initialize handshake, `agent.session` (the `session_id` of master section 5, created when the server process starts), an optional `agent.task` label the caller supplies, and `agent.label` when `evaluation.log.agent_label` is set. A query from the CLI has `agent.name = cli`. No operating-system user name, machine name or path is recorded. The **agent key** is (`agent.name`, `agent.label` or empty). `agent.version` is recorded but is not part of the key, so an upgrade does not reset an agent's history. Every "per agent" figure in this spec is per agent key. |
| EVL-003 | The record is written after the response is built. A write failure never fails or delays the query. It raises the notice `EVL_LOG_WRITE_FAILED` once per session. A process that exits loses at most the records of queries in flight. |
| EVL-004 | `query_result` stores `found_by` and `contributing_tier` for every item from the first release, so the contribution of a tier can be computed from history later. |
| EVL-005 | A query run for evaluation has `origin = eval`; a shadow run has `origin = shadow`; a row brought in by an import (spec 13, OPS-138) has `origin = imported`. Only `origin = live` queries count toward history percentiles, cold-start counts (D-036), query-mix shares and implicit signals. |
| EVL-006 | Retention: `query`, `query_stage`, `query_signal`, `query_result`, `query_conflict`, `feedback`, `implicit_event` and `shadow_run` rows older than `evaluation.log.retention_days` (90 `[CAL]`) are deleted by a sweep that runs at server start and once a day in every server process. The sweep is one write transaction and idempotent, so concurrent sweeps are safe (STO-271); the worker lease of MST-032 is per corpus and is not used for the one log file. The sweep writes the `daily_rollup` rows of a day before it deletes that day's `query` rows, and ends with the vacuum and truncating checkpoint of STO-272. `daily_rollup` rows are kept `evaluation.log.rollup_retention_days` (365 `[CAL]`). The 90-day window covers the rolling windows of 100 queries and 14 days that research 05 (3.3) proposes. |
| EVL-007 | With `evaluation.log.enabled = false` nothing is written, `feedback` returns `EVL_LOG_DISABLED`, and `status` says that escalation has no query history. `query_log` with `view`, `stats` or `export` still reads existing rows, and returns `EVL_LOG_DISABLED` only when the log is disabled and holds none; `purge` always works. A query record holds enough (text; the parameters `depth`, `mode`, `as_of`, `resolution`, token budget, `steps`, `phrasings`, `detection` and `result_size`; corpora) to replay the query against the current index; a replay is an `eval` query and never changes the original record. |
| EVL-008 | The log is local. Nothing in it is sent off the machine (MST-111). No tool sends log rows to a provider. A logged query reaches a provider only as a golden-query test item, under EVL-173. |

### 2.3 Purge, export, deletion and what is never logged

| ID | Requirement |
|---|---|
| EVL-010 | `query_log` with `action = purge` needs approval on every call (master spec section 11). It takes one or more scopes: `before` (a date), `corpus`, `agent`, `query_ids`, or `all`. A call with no scope is `EVL_PURGE_SCOPE_REQUIRED`. `mode = delete` (default) removes the rows. `mode = redact_text` sets `query_text`, feedback notes and `missing` text to null and keeps every other field. Both modes end with the checkpoint of STO-272, so that removed text does not stay in the write-ahead log; the result carries `wal_pending` when a reader blocked the checkpoint. |
| EVL-011 | Purge removes `daily_rollup` rows only when the scope is `all` or `include_rollups` is true. It never removes golden queries, including ones mined from purged queries (5.2). It writes one audit entry (spec 13) with the scope and counts and no query text. |
| EVL-013 | When a corpus is deleted, spec 07 calls purge for that corpus (COR-042). That internal call does not need EVL-010's per-call approval, because the deletion's own destructive confirmation (OPS-034) covers it; it writes the audit entry of EVL-011 and ends with the checkpoint of STO-272. A `query` that searched only that corpus is deleted with all its rows (`query_stage`, `query_signal`, `query_result`, `query_conflict`, `feedback`, `implicit_event`, `shadow_run`). For a query that also searched other corpora, the rows of the deleted corpus are removed from `query_stage`, `query_signal`, `query_result`, `query_conflict` and `shadow_run`; the `used` entries of its `feedback` and the `item_id` of its `implicit_event` rows that name an item of the deleted corpus are set to null; and the corpus's entries in `corpora` and `tier_path` are removed. `daily_rollup` rows of the corpus are removed. |
| EVL-014 | The query log is a user-level store (D-025), not part of a corpus database, a snapshot or an export. `export_corpus` (spec 13) never includes log rows by default. Spec 13 offers an explicit `include_query_log` option: the export then holds only rows whose searched corpora are all in the export, with the `agent` fields removed, and the manifest says the log was included. |
| EVL-015 | An export includes the corpus's golden queries by default (EVL-073). It does not include evaluation reports unless asked. |
| EVL-017 | The log never holds: text of evidence items, document text or quotes, prompts and responses of any model, embedding vectors, credential values (MOD-043), file system paths, or the operating-system user or machine name. Source identity is the `source_id`. |
| EVL-018 | Free text that an agent supplies (`query_text`, a feedback note, a `missing` description) is passed through spec 15's secret masking before it is stored. A masked span is replaced by a mask of the same length. The masking cannot be switched off. `agent.task` (at most 100 characters, API-071), `agent.name`, `agent.label` and `agent.version` (at most `evaluation.log.attribution_max_chars`, 64 `[CAL]`) are agent-supplied text too: each is masked and then cut at its limit before it is stored. `logs/queries.db` is created readable only by the current user, using spec 15's rule for files in the data home. |

## 3. Quality signals from agents

### 3.1 The `feedback` tool (D-019, signal 1)

An agent reports, after using a result, which evidence it used and whether the result was enough. Inputs: `query_id` (required); `sufficient` (required: `yes`, `partly` or `no`); `used` (evidence labels `E1`... relied on, may be empty); `missing` (optional, at most 300 characters `[CAL]`: what was not found); `note` (optional, at most 500 characters `[CAL]`).

| ID | Requirement |
|---|---|
| EVL-020 | A `feedback` call writes one `feedback` row: `query_id`, agent attribution (taken from the connection, not from the input), time, `sufficient`, `used` as labels and, resolved through the query's `query_result` rows, as item ids (QRY-094; a `point` item has none), `missing`, `note`. |
| EVL-021 | An unknown `query_id` is `EVL_UNKNOWN_QUERY`. A label not in that query's package is `EVL_UNKNOWN_EVIDENCE` and the whole call is refused. A call after `evaluation.feedback_window_h` (24 `[CAL]`) hours is `EVL_FEEDBACK_WINDOW_CLOSED`. |
| EVL-022 | Feedback is append-only. A second call for the same `query_id` and agent session is stored with `supersedes` pointing to the first, and the latest row counts. |
| EVL-023 | `feedback` needs no approval, is in the `query` toolset, returns `recorded` and the number of items it matched, and makes no model call. It has cost class `free`. |
| EVL-024 | Each agent key has a `feedback_rate`: queries with feedback divided by live queries, over the last `evaluation.stats.window_queries` (100 `[CAL]`) live queries. It is stored in `daily_rollup` (2.1) and used by EVL-033. |

### 3.2 Implicit signals (D-019, signal 2)

The server cannot see the agent's text. It sees tool calls. An **engagement** is a call to `expand`, `related`, `open_source` or `verify_citation` that names an evidence item or address from a package, or a `feedback.used` entry. All definitions apply to `origin = live` queries by one agent session. Texts are normalized before comparison: Unicode NFKC, lower case, split on non-alphanumeric characters, stop words removed (spec 05 owns the list), no stemming.

| Signal (`implicit_event.kind`) | Exact definition | Reads as | Reliability |
|---|---|---|---|
| `reformulation` | Query B follows query A in the same agent session, starts within `evaluation.signals.requery_window_s` (90 `[CAL]`; research 05 6.1 suggests 60 to 120 s) of A's response, shares at least one corpus with A, has different normalized text, and either token-set Jaccard of content words is at least `evaluation.signals.requery_jaccard` (0.5 `[CAL]`; research 05, Q5 marks it a guess) or query-embedding cosine is at least `evaluation.signals.requery_cosine` (0.85 `[CAL]`) when both vectors are still held in memory (QRY-072). Vectors are never logged (EVL-017), so spec 05 evaluates both arms when B runs, as its `requery` signal, and stores it in B's `query_signal` row with `detail.earlier_query_id` = A. The event on A, `requeried_by = B`, is written from that row (EVL-030). | A's result may not have sufficed | Weak. Agents also re-query to explore. Read against the agent's own base rate (EVL-032). |
| `exact_repeat` | As `reformulation` but normalized text is equal and the parameters are equal. | Retry or host replay | Not a quality signal. Recorded, excluded from every label. |
| `deeper_request` | B follows A within the engagement window with equal normalized text and a higher `depth`, or the agent runs an option listed in A's `deeper`. | The agent wanted more than A gave | Moderate. It is an explicit act, but says nothing about the top item. |
| `page_request` | A call that passes A's `next_cursor`. | The first page was not enough, or the agent is thorough | Weak. |
| `expand_item` | `expand` or `related` on an item of A. | Interest in that item | Moderate as a positive for the item. Says nothing about sufficiency. |
| `engaged` | Any other engagement with an item of A within `evaluation.signals.engagement_window_s` (600 `[CAL]`). | The item was used | Moderate as a positive for the item. |
| `never_engaged` | A had at least one item and, when the engagement window closes, no engagement and no `feedback` exists for A. A `feedback` that arrives later, within `evaluation.feedback_window_h`, replaces the event (EVL-030). | The package was ignored | Weak, and only when EVL-033 holds. |
| `uncited` (per item) | A `feedback` exists for A and the item's label is not in `used`. | The item was returned and not used | Strong for that item, because the agent said so. Sparse. |
| `settled` | Window closed, A has an engagement, and none of `reformulation`, `deeper_request` or `page_request`. | The result probably sufficed | Weak positive. |

| ID | Requirement |
|---|---|
| EVL-030 | Each signal is computed by one pure function of the log's rows (`query`, `query_signal` including the `detail` of the `requery` row, `query_result`, `feedback`, `implicit_event`), so a test can feed rows and check output. The function reads no vector. When a `requery` row is absent (an imported or replayed record), only the Jaccard arm is computed, from the query texts. Events are appended to `implicit_event` when the condition is first met or, for `never_engaged`, `settled` and `uncited`, when the engagement window closes. A `feedback` that arrives after the window closes, within `evaluation.feedback_window_h`, recomputes those three: the old event gets `superseded_by` and a new one is appended, as EVL-044 does for shadow outcomes. |
| EVL-031 | A pair of queries with equal normalized text and equal parameters is an `exact_repeat` and never a `reformulation`. A query matching more than one earlier query is attached to the most recent one. |
| EVL-032 | A rate of any signal is reported with its denominator, a Wilson interval (6.4), the same agent key's rate over the previous `evaluation.stats.window_queries` (100 `[CAL]`) live queries and over the retention window, and a per-agent breakdown. Rates are not pooled across agents without that breakdown, because habits differ (research 05, 5.3). |
| EVL-033 | `never_engaged` and `settled` are reported as `unobservable` for an agent whose `feedback_rate` is below `evaluation.signals.min_feedback_rate` (0.2 `[CAL]`) and which made no engagement calls in its last `evaluation.stats.window_queries` queries. |
| EVL-034 | No implicit signal alone triggers or retains a costly action (MST-015). Implicit labels are kept apart from golden and feedback labels in every report (7.1). |

## 4. Tier comparison (D-019, signal 4)

### 4.1 Shadow comparison

On a sample of live queries the tier below is also run, to see what the higher tier added. The comparator for a corpus at tier T is named by spec 06. T0 and T1 have no comparator.

| ID | Requirement |
|---|---|
| EVL-040 | **Sampling.** A live query on a corpus whose tier has a comparator is sampled when `uint(SHA-256(UTF-8 of query_id)[0:4], big-endian) mod 10000 < sample_rate * 10000`, where `sample_rate` is `evaluation.shadow.sample_rate` (0.05 `[CAL]`; research 05 3.3 caps shadow sampling at 5 to 10 %). The choice is deterministic for a `query_id`. At most `evaluation.shadow.max_per_day` (200 `[CAL]`) shadow runs start per corpus per day. Cache hits, `eval` queries and `shadow` queries are not sampled. |
| EVL-041 | **Never changes the result.** The package returned to the caller is byte-identical with shadow sampling on or off, apart from `query_id`. The shadow run starts after the response is written, runs at background priority, one at a time per process, and is dropped (`status = dropped`, reason `timeout` or `busy`) when it exceeds `evaluation.shadow.timeout_ms` (5000 `[CAL]`) or when another is running. A failure writes `shadow_run.status = failed` and no notice. |
| EVL-042 | **Cost class `free`.** A shadow run uses only local computation. If the comparator needs a paid or delegated call at query time, the run is skipped with reason `shadow_needs_paid`. `evaluation.shadow.allow_paid` (false) lets a corpus opt in, and the run then obeys spec 13 budgets and consent. |
| EVL-043 | The comparator ranking is taken from `ranked_by_tier` when spec 05 already computed it, which costs nothing; otherwise from `retrieve(corpus, query, comparator, local_only = true)`. A `shadow_run` row records: `query_id`, corpus, tier, comparator, source of the comparator list, both ranked lists as item ids (QRY-094) to rank 20, `jaccard_top5`, `changed_top5` (the top-5 sets differ), `tier_only_top10` (item ids in the tier's top 10 and not in the comparator's top 10), latency of each, `status` (2.1) and `outcome` (4.2). Outcome is null until the engagement window closes. |

### 4.2 Crediting the tier that contributed

An item's `found_by` says which tiers retrieved it. The shadow outcome of one sampled query is set when the engagement window closes, using `used` from feedback if it exists, else engagement events. The outcomes are tested in this order and the first that holds is the outcome, so each query has exactly one:

| Order | Outcome | Definition |
|---|---|---|
| 1 | `uninformative` | The agent is `unobservable` (EVL-033), or no item was used or engaged. |
| 2 | `higher_helped` | At least one used or engaged item is in `tier_only_top10`, whether or not `changed_top5` is true. |
| 3 | `no_gain` | `changed_top5` is true, and at least one item was used or engaged, and none is in `tier_only_top10`. |
| 4 | `uninformative` | Everything else (`changed_top5` is false and no used or engaged item is in `tier_only_top10`). |

`n_informative` is the number of sampled queries with outcome `higher_helped` or `no_gain`.

| ID | Requirement |
|---|---|
| EVL-044 | The outcome is a function of the stored `shadow_run` and the log's feedback and engagement rows, and is recomputed when a late feedback arrives within its window. Every shadow result is shown with the note that it counts agent behaviour and not correctness: an item used is not proven right. |
| EVL-045 | **Marginal contribution** of tier T over a window is: used or engaged items every one of whose `found_by` stages was introduced at tier T (none at a lower tier), divided by all used or engaged items, over queries where T's stages ran. **Firing rate** is queries where T's stages ran divided by live queries on the corpus. Both come from the `query_result` and `query_stage` rows, not from shadow runs. The interval of `marginal_contribution` is the query-cluster bootstrap of EVL-101: items cluster by query, so the unit is the query and the numerator and denominator are recomputed on each resample. |
| EVL-046 | `source_hits(corpus, since)` returns, per `source_id`, the number of distinct live queries in which an item of that source was returned for the corpus, and how many of those had an item of the source used or engaged. It is computed from `query_result` rows. With the log disabled it returns `unavailable`, and lazy promotion (spec 04, TIR-120) does not run. |
| EVL-047 | `live_query_count(corpus, since)` returns the number of `origin = live` queries logged for the corpus: the `query` rows, plus the live query counts of the `daily_rollup` rows for days older than the oldest remaining `query` row, so the retention sweep (EVL-006) does not send a quiet corpus back to cold start while its rollups last. `signal_history(corpus, signal, size)` returns the raw values of that signal for the corpus's most recent live queries, newest first. Spec 05 uses both for the cold start and the percentile rule (QRY section 7), and spec 06 for demand. Both return `unavailable` with the log disabled. |

### 4.3 Interleaving

Research 05 (3.2) finds team-draft interleaving the most sample-efficient online comparison, with the 145 times figure measured on web-search clicks and not transferable to agent citations. It has to change the list the caller receives, so it cannot be shadow sampling.

| ID | Requirement |
|---|---|
| EVL-050 | Interleaving is off. `evaluation.shadow.interleave` (false) turns it on for a corpus, and `evaluation.shadow.interleave_rate` (0.05 `[CAL]`) sets the share of queries. |
| EVL-051 | For an interleaved query: each round a fair coin (the low bit of a draw of EVL-100, purpose `interleave`, key `query_id`) decides which of the tier's list and the comparator's list picks first; each picks its highest-ranked item not yet in the result; every item is tagged with its team; rounds continue to the result size. The log keeps the tags. An engaged or used item credits its team. A query is a tie when no item was engaged or when engaged items were picked by both teams equally often. |
| EVL-052 | While on, every interleaved package carries the notice `EVL_INTERLEAVE_ACTIVE` (once per session), because that package is not the tier's own result. The outcome is `team_win_tier`, `team_win_comparator` or `tie`, tested by the two-sided exact sign test on non-tied queries (EVL-102) at `evaluation.stats.alpha`. |
| EVL-054 | **Hook for spec 05.** This spec offers `interleave_plan(query_id, corpus)`, which returns true when the query is sampled (a draw of EVL-100, purpose `interleave_sample`, key `query_id`, below `evaluation.shadow.interleave_rate`; never for `eval`, `shadow` or cache-hit queries), and `interleave_merge(query_id, tier_list, comparator_list, size)`, which returns the merged list as (item id, team) pairs by EVL-051. Spec 05 calls them only when the comparator list is in `ranked_by_tier` (QRY-094), so interleaving costs no extra retrieval, and it uses the merged list as the corpus's ranked list before packaging. |

### 4.4 The interface spec 06 consumes

`tier_contribution(corpus, tier, since = None, level = 0.95, by_shape = false)` returns statistics and no decision. `switch_contribution(corpus, switch, since = None)` returns `fired_n`, `numerator` and `denominator` of the marginal contribution of EVL-045 with "stages introduced at tier T" read as "stages of this switch" (used by ESC-120).

| Field | Meaning |
|---|---|
| `corpus_id`, `tier`, `comparator`, `window` (from, to, index epochs covered) | Scope. |
| `fired_n`, `fired_rate`, `marginal_contribution` (value, interval, numerator, denominator) | EVL-045. |
| `shadow`: `n_runs`, `n_informative` (4.2), the counts `n_higher_helped` and `n_no_gain`, `help_rate` (= `n_higher_helped` / `n_informative`), its Wilson interval at `level`, `changed_top5_rate` | Section 4.1 and 4.2. |
| `interleave`: `n_interleaved`, `n_team_win_tier`, `n_team_win_comparator`, `n_tie` (spec 06 reads these three, ESC-053), the win rate `n_team_win_tier` / (`n_team_win_tier` + `n_team_win_comparator`) with its Wilson interval, and the sign-test p-value (EVL-102) | Section 4.3. Null when interleaving is off. |
| `golden`: `run_id`, `metric`, `n`, `delta` (tier minus comparator), interval at `level`, `label` (6.4), `mde`, `origin_mix`, `judge_status` | Latest golden comparison for this pair on the current index epoch, or null. |
| `cost`: added latency p50 and p95, added CPU time, added USD per query | From stage events. |
| `sufficient`: `shadow` (n_informative at least `evaluation.shadow.min_informative`, 30 `[CAL]`; research 05, 3.3 gives 30 to 50), `golden` (n at least `evaluation.stats.min_queries`) | Flags only. |
| `by_shape` | Each field above per query shape, with its own `n`. A query is counted once, under its primary shape. |

| ID | Requirement |
|---|---|
| EVL-053 | `tier_contribution` returns the same values for the same log rows and parameters. It returns sample sizes and intervals even when `sufficient` is false. The one interval it withholds is `golden.delta` below `evaluation.stats.min_queries` scored queries (EVL-094): `n`, `delta` and the label `inconclusive` are still returned. This subsystem sets no promotion or demotion threshold, hysteresis or dwell time; those are spec 06's. |

## 5. Golden queries (D-019, signal 3)

### 5.1 Record

A golden query is stored in the corpus database, in tables spec 02 defines.

| Field | Meaning |
|---|---|
| `golden_id` | `gq_` + 20 hex: SHA-256 of `corpus_uid`, a NUL byte and the query text after Unicode NFKC, lower casing and collapsing runs of white space to one space. It does not use the stop-word normalization of 3.2, so two different questions never collide for that reason. Adding the same question twice is a no-op (MST-061). |
| `query` | Text, masked as in EVL-018. |
| `shape` | One of the query-shape vocabulary, or null. |
| `answerable` | True, or false for a query whose answer is not in the corpus. |
| `gold` | For an answerable query, one or more entries: `source_id`; `content_sha256` of the version when labelled; `span` (character start and end in that version's extracted text), `quote`, and `prefix` and `suffix` (the characters around the quote, `ingest.locator.affix_chars`, spec 01 DAT-110, which re-anchoring uses), or null for a document-level entry; `grade` (1 relevant, 2 best); `state` (`valid`, `stale` or `orphaned`, 5.4; spec 02 stores it per entry). |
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
| EVL-060 | Mining takes only queries with `feedback` (`evaluation.golden.mine_requires_feedback`; only `true` is accepted, and `false` is refused when configuration is read). Implicit signals alone never create gold. Queries whose normalized token-set Jaccard to an existing golden query is at least `evaluation.golden.dedup_jaccard` (0.8 `[CAL]`) are skipped. Mined queries start `unreviewed`. The query text is copied into the golden table, so purging the log keeps it (EVL-011). |
| EVL-061 | Every report that uses golden queries shows the count by `origin`, by `review` state, by `answerable` and by `shape`. A comparison whose queries are all `mined` carries the warning `EVL_CIRCULAR`. |
| EVL-062 | A golden set must hold at least 10 % unanswerable queries (`evaluation.golden.min_unanswerable_share`, 0.10 `[CAL]`; research 05, 4.2 advises 10 to 20 % and offers no measurement). Below that, abstention metrics are `not_measured` and the report carries `EVL_UNANSWERABLE_SHARE_LOW`. |
| EVL-063 | `golden_add` with `method = review` marks a query `confirmed`, edits it, or retires it. Reports compute every metric on all active queries and again on `confirmed` queries only, when at least `evaluation.stats.min_queries` are confirmed. |

### 5.3 Drafting a set from the corpus

| ID | Requirement |
|---|---|
| EVL-064 | **Seed selection.** Draft from chunks one per query, skipping chunks under `evaluation.golden.min_chunk_tokens` (40 `[CAL]`) and members of a duplicate group other than the first. Selection is the stratified draw of EVL-103 with strata = `source_id`, at most `evaluation.golden.max_per_source` (5 `[CAL]`) per source, and the seed key of EVL-100 with purpose `draft` and key `corpus_uid` plus the number of drafted golden queries the corpus already holds (retired ones included), so a repeat call draws new chunks. The default size is `evaluation.golden.draft_count` (100 `[CAL]`; research 05 6.4 gives 50 to 150). |
| EVL-065 | **LLM method.** The model assigned to `synthesize` writes one question per seed chunk that the chunk alone answers, in different words from the chunk, plus a short reference answer. The prompt carries the chunk inside the untrusted-content envelope. The drafter is never the model graded by the same run's `eval_judge` (EVL-140). |
| EVL-066 | **Leakage filter (vocabulary), for LLM drafts.** It does not apply to template drafts (EVL-070), whose questions are built from the heading and a phrase of the chunk by design; they carry `EVL_LEXICAL_BIAS` instead. An LLM draft is rejected if (a) content-word overlap, the share of the question's content words (normalized as in 3.2) that also occur in the seed chunk's text, heading path or source title, exceeds `evaluation.golden.leak_overlap_max` (0.5 `[CAL]`; research 05, 4.2 proposes about 50 %), or (b) it shares a run of `evaluation.golden.leak_ngram_max` (6 `[CAL]`) consecutive normalized tokens with the chunk, or (c) it contains the source's file name or title. A rejected seed is drafted once more with the rejection reason in the prompt; a second rejection drops the seed. The report gives the rejection rate by reason. |
| EVL-067 | **Multi-entity drafts.** Where a model is assigned to the `ner` role (otherwise there are none), a draft may pair two seed chunks of different sources whose entity sets, tagged by that model and compared after NFKC and lower casing, share at least one entity string. Pairs are taken in the order of a shuffle by EVL-103 (purpose `draft_pair`). The question is rejected if it contains the shared (bridge) entity string (research 05, 4.2). Both chunks become gold. |
| EVL-068 | **Unanswerable drafts.** The target share is `evaluation.golden.unanswerable_share` (0.15 `[CAL]`). It applies to LLM and template drafts alike. An unanswerable question is made from an answerable draft by replacing its key entity (the model's named key entity for an LLM draft, the phrase of EVL-070 for a template draft) with a pseudo-word phrase: each token of four or more characters has its characters permuted by a Fisher-Yates shuffle (EVL-103, purpose `unanswerable`, key the `golden_id` of the source draft), and a permutation equal to the original is shuffled again. It is kept only if no chunk in the corpus's top 10 for the question, by keyword search and by dense search, contains the new entity string. |
| EVL-069 | **Gold for a drafted question** is the seed chunk's span (`quote` and offsets) plus any chunk in its duplicate group, matched at document level by default. A drafted question starts `unreviewed`. |
| EVL-070 | **Template method.** When no LLM is allowed or available (cloud permission `local_only` without a local `synthesize` model, or no provider), drafts come from templates: a heading becomes "what is <heading>" and the **key phrase** of a chunk becomes a question about it. The key phrase is the run of 2 to 4 `[CAL]` consecutive content words (stop words as in 3.2) of the chunk with the highest sum of inverse document frequency over the corpus's chunks, ties broken by earlier position. The phrase and heading must not appear verbatim in the seed chunk's own title. Template drafts have `method = template`, no reference answer, and carry the warning `EVL_LEXICAL_BIAS` in reports. |
| EVL-071 | **Lexical flattery check.** A report on a set holding at least `evaluation.stats.min_queries` drafted queries includes the baselines `bm25_only` and `dense_only` and shows `lexical_bias_index` = hit@10 of `bm25_only` minus hit@10 of `dense_only`, for drafted queries and, when at least `evaluation.golden.lexical_bias_min_user` (30 `[CAL]`) exist, for user-written ones, so a flattered keyword score is visible (research 05, 4.2). |

### 5.4 Keeping a golden query valid, storage and export

A gold entry is tied to the `content_sha256` of the version it was labelled against (spec 01). Validity is checked at the start of every `eval_run` and after a sync that changed any source named by a gold entry.

| Case | Action |
|---|---|
| Entry with a `quote`; the source's current version has the same hash | `valid`. |
| Entry with a `quote`; a newer version exists | Re-anchor `quote` in the current version with spec 01's re-anchoring, which uses the entry's `prefix` and `suffix` (`query.verification.reanchor_min_similarity`). Found: rebind to the new hash, offsets, `prefix` and `suffix`, keep `rebound_from`, `valid`. Not found: the entry is `stale`. |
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
| EVL-081 | **Chunk level.** For a gold entry with a span, a returned chunk matches when its placement in the same source version overlaps the span by at least `evaluation.matching.span_overlap_min` (0.5 `[CAL]`) of the shorter of the two lengths. Gold is a set (research 05, 4.2): any matching chunk counts, and the numerator of recall counts each gold entry at most once. The unit of the metrics is the gold entry: a chunk that matches only entries already matched higher in the list is removed from the list before ranks are taken, as EVL-080 collapses sources, so `ndcg@10` and `ap@20` never count one entry twice. |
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
| EVL-090 | **Proportions** (`hit@k`, abstention rates, accuracy, help rate) use the Wilson interval at level `1 - alpha`, with `alpha` = `evaluation.stats.alpha` (0.05 `[CAL]`, the conventional level; no source in research 05 fixes it), when each unit is one query (EVL-102). A proportion over items that cluster by query (`used_rate`, `uncited_rate`, `never_engaged_rate`) uses the query-cluster bootstrap of EVL-101. |
| EVL-091 | **Means** (`recall@k`, `mrr@10`, `ndcg@10`, `ap@20`, grades) use the percentile bootstrap over queries (EVL-101): draw `evaluation.stats.bootstrap_resamples` (10,000 `[CAL]`) samples of n queries with replacement, take the mean of each, and report the `alpha/2` and `1 - alpha/2` quantiles by the method of EVL-101. The generator and seed are those of EVL-100, so a report can be reproduced. |
| EVL-092 | **Paired comparison.** To compare configuration C with baseline B on a metric, form `d_i = x_C,i - x_B,i` for each query i scored in both, with the same queries, the same index epoch and the same result size. `Dbar` is the mean of d. The interval `[L, U]` is the paired percentile bootstrap of EVL-091 applied to d. When a bake-off or run compares k candidates with the baseline, `alpha` is replaced by `alpha / k` (Bonferroni), for the intervals and for the sign test of EVL-093. |
| EVL-093 | For a per-query binary outcome the exact two-sided sign test on the discordant pairs (EVL-102) is also reported, with its p-value and the level it is compared with. |
| EVL-094 | **Minimum sample.** With fewer than `evaluation.stats.min_queries` (30 `[CAL]`) scored queries no interval is shown for a mean or for a paired difference (`golden.delta`, 4.4), and a comparison's label is `inconclusive`. |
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

**Replay.** Every statistic below gives one answer for the same rows and parameters.

| ID | Requirement |
|---|---|
| EVL-100 | **Generator and seed.** Every random choice in this spec uses one generator: SHA-256 in counter mode. For a seed key `K`, draw number `j` (from 0) is the first 8 bytes, read as a big-endian unsigned integer, of SHA-256(`K` followed by `j` as 8 big-endian bytes). An integer in `[0, m)` is the draw modulo `m` (the bias is below 2^-40 for `m` up to 10^6). `K` is the SHA-256 of the UTF-8 string `retrellys-v1`, a NUL byte, the purpose name, a NUL byte and the key string. For a run (`eval_run`, a role test, a bake-off) the key string is its `run_id` or `bakeoff_id`, or the caller's `test_set.seed` when given. For a computation from the log with no run (`tier_contribution`, the `signals` view of feedback and implicit labels, `log_summary`) it is `corpus_uid`, the statistic name, `level`, and the first and last `query_id` of the rows used, in order of `started_at` then `query_id`, joined by NUL bytes. The report records the key string (EVL-150). |
| EVL-101 | **Bootstrap.** The resampling unit is the query. A resample draws `n` queries with replacement (draw modulo `n`, in order) and recomputes the statistic. Where items or pairs belong to queries (marginal contribution, item rates, several gold entries), the unit is still the query, never the item, and a ratio is the sum of numerators over the sum of denominators of the resampled queries. A signal's AUC (7.2) uses a stratified resample: the `n_bad` bad and `n_good` good labelled (query, corpus) pairs are drawn separately, each with replacement. A resample whose statistic is undefined (a zero denominator) is dropped and the next draw is used; when more than half of the resamples are undefined the interval is null. **Quantile method:** sort the `B` statistics ascending; the lower bound is the value at 1-based rank `ceil(B × alpha/2)` and the upper bound the value at rank `ceil(B × (1 − alpha/2))`, with no interpolation (for `B` = 10,000 and `alpha` = 0.05: ranks 250 and 9,750). |
| EVL-102 | **p-values and proportions.** Wilson interval for `k` of `n`, `p = k/n`, `z` the standard normal quantile at `1 − alpha/2` (1.95996 for 0.05): centre `(p + z²/2n) / (1 + z²/n)`, half-width `z × sqrt(p(1−p)/n + z²/4n²) / (1 + z²/n)`; null when `n` = 0. **Exact sign test:** over `n` non-tied units (discordant pairs, or non-tied interleaved queries), with `a` and `b` the counts of the two sides and `m = min(a, b)`, the two-sided p-value is `min(1, 2 × Σ_(i=0..m) C(n, i) / 2^n)`; it is 1 when `n` = 0. The test is significant when p is below the level (`alpha`, or `alpha / k` under EVL-092). For a binary outcome a discordant pair is a query where exactly one of C and B succeeded, and `a` counts those where C did. **AUC** is `P(bad > good) + 0.5 × P(equal)` over all (bad, good) pairs. |
| EVL-103 | **Shuffle and stratified draw.** A shuffle sorts its items by identifier, then runs Fisher-Yates from the end: for `i` from `n − 1` down to 1, swap item `i` with item `draw mod (i + 1)`. A stratified draw of size `N` over strata with a cap `c` per stratum shuffles each stratum, fixes one shuffled order of the strata, and takes the first element of every stratum in that order, then the second, and so on, until `N` elements are taken or every stratum is exhausted or at its cap. A proportional draw (8.3) gives each stratum `floor(N × share)` elements, hands the remaining slots to the strata with the largest remainders (ties by stratum identifier), and takes that many from the stratum's shuffled list. |

## 7. Validation of weak-result signals

Spec 05 defines the signals (research 05, section 1) and spec 06 decides which to keep. This section defines how predictive value is measured (D-036: every signal is validated against the corpus's own results). Research 05 (1.1, 6.1) cites the AUC bar of 0.65 as a practitioner heuristic from one article, and the signals as hypotheses.

### 7.1 Labels

**`golden`** (best): bad is an answerable query with `hit@10 = 0`, good is `hit@10 = 1`. Queries run with `origin = eval` store the same `query_signal` rows as live queries. **`feedback`**: bad is `sufficient = no`, good is `yes`, `partly` is excluded; sparse, and per-agent bias is shown. **`implicit`** (weak): bad is `reformulation` or `deeper_request`, good is `settled`; reported on its own, never merged with the other two. The signals `requery` and `deeper_request` are never validated against these implicit labels, because each signal is the label (circular); they are validated against `golden` and `feedback` labels only.

### 7.2 Procedure and record

For each signal name present on at least `evaluation.signal_validation.min_each_class` (20 `[CAL]`) bad and as many good labelled queries:

1. Take the raw `value` of the signal (not its `fired` flag) for each labelled query.
2. Orient the signal so that a higher value should mean bad. The orientation is given by spec 05 with the signal; if absent, both are tried and the better is reported with `orientation_fitted = true`.
3. AUC = P(value of a random bad query > value of a random good one) + half the ties (Mann-Whitney U, EVL-102). Interval: the stratified percentile bootstrap of EVL-101.
4. For the worst `query.signals.fire_percentile` (spec 05, 0.10 `[CAL]`) of the corpus's own live history after orientation (research 05, Q2), report `precision_at_decile` (bad share among queries whose value falls in that worst fraction) and `lift` = that share divided by the bad share overall.
5. Write a `SignalValidation`: `corpus_id`, `signal`, `label_source`, `n_bad`, `n_good`, `auc`, interval, `orientation`, `precision_at_decile`, `lift`, `validated`, `index_epoch_range`, `chunk_count_at_validation`, `embed_fingerprint`, `computed_at`. It is stored in the corpus database (`eval_records`, spec 02 section 5).

| ID | Requirement |
|---|---|
| EVL-110 | `validated` is true when `auc >= evaluation.signal_validation.min_auc` (0.65 `[CAL]`: research 05 1.1 calls it a practitioner heuristic from one article, not a standard, and 6.1 marks it a guess) and the interval's lower bound is above 0.5. With too few labels `validated` is null and the record says `insufficient_data`; it is never false for lack of data. |
| EVL-111 | Rank-based signals: a signal computed from a fused list that kept only ranks (RRF) has no score information (research 05, 1.1). Spec 05 must give the raw score before fusion; a signal without a raw value is reported as `no_raw_value`. |
| EVL-112 | `SignalValidation` records are keyed to a corpus state. A record is `stale` when the chunk count has changed by more than `evaluation.signal_validation.material_change_pct` (20 `[CAL]`) from `chunk_count_at_validation`, or the `embed` fingerprint, the fusion switch or the reranker fingerprint has changed. Spec 06 reads `stale`; this spec does not trigger anything. |
| EVL-113 | `eval_run` with `kind = signals` runs the golden queries (and, when asked, replays mined ones) under the corpus's current configuration, stores signal values, and writes the `SignalValidation` records; its bootstrap key is the run's (EVL-100). Feedback and implicit validation are recomputed from the log on request without a run, with the log-only key of EVL-100. The output is statistics only: this spec decides no threshold for a signal and no escalation. |

## 8. The test of each model role

Spec 09 runs the bake-off and asks this section for the test set and the quality figure of a role. A role test is one function: `run_role_test(role, candidate, test_set)` returns per-item scores and the primary metric (which spec 09 compares under 6.4).

### 8.1 Test data

Bundled test data is small and licensed so the Apache-2.0 distribution stays clean (research 05, 4.4).

| Bundled set | Content | Licence | Roles |
|---|---|---|---|
| `scifact-subset` | Claims with evidence and the abstracts they cite | Claims CC BY 4.0, abstracts ODC-By 1.0, attribution manifest shipped | `embed`, `rerank`, `nli` (supports, refutes, no evidence mapped to entailment, contradiction, neutral) |
| `fx-retrieval`, `fx-nli`, `fx-ner`, `fx-shape` | About 50 queries over about 100 passages; about 90 sentence pairs, 30 per label (entailment, contradiction, neutral), the contradictions spread over negation, numbers and versions and the neutral pairs including unrelated sentences; about 50 sentences with entity spans; about 200 queries labelled with the six shapes | Apache-2.0, authored in the repository | `embed` and `rerank`; `nli`; `ner`; `classify` |
| `fx-prefix`, `fx-extract`, `fx-summarize`, `fx-vision` | About 40 context-dependent short documents with questions; about 40 chunks with entity and relation labels; about 20 passage clusters with key facts; about 30 generated charts and diagrams with fact lists | Apache-2.0, authored | `prefix`; `extract`; `summarize`; `vision` |
| `fx-conflict`, `fx-answer`, `fx-judgecheck` | About 50 passage pairs with conflict type and preferred claim; about 50 questions with passages and reference answers (10 unanswerable); about 60 human-graded answers | Apache-2.0, authored | `judge`; `synthesize`; judge validation (section 9) |

About 50 items per role follows research 05, 4.4 and 6.4. `scifact-subset` is the only third-party data bundled.

| ID | Requirement |
|---|---|
| EVL-120 | No data under a share-alike, non-commercial, no-derivatives, gated, unknown or unverified licence is bundled (research 05, 4.4). Datasets that are **not bundled** are listed in a manifest with licence, source and size: MS MARCO (non-commercial), ContractNLI (CC BY-NC-SA 4.0), ANLI (CC BY-NC 4.0), SNLI (CC BY-SA 4.0), Few-NERD (CC BY-SA 4.0), HotpotQA, ArguAna and SCIDOCS (CC BY-SA 4.0), MultiNLI (mixed), LLM-AggreFact (CC BY-ND 4.0, gated, evaluation only), MuSiQue (CC BY 4.0, but its Wikipedia passages are not cleared, research 05 4.4). Sets with no licence stated or an unverified one (FiQA, NFCorpus, CoNLL-2003, WikiANN, RAGTruth, ALCE data) are not offered. |
| EVL-121 | A listed set can be fetched on the user's request, by the command that open point 10 names. The order is: (1) the user's entry in `evaluation.datasets.acknowledged` naming the dataset and its licence is read, and a set without one is refused before anything is shown; (2) the separate approval, which shows licence, size and source, is asked; (3) only on approval is the set fetched. The fetch is made only through `security.net.open("dataset", url)` (SEC-140, hosts `privacy.network.hosts.dataset`), and the manifest of EVL-120 is read from the file that open point 10 names. The set is used on the user's machine only and never redistributed. `mteb` and `beir` may be user-installed extras that read sets the user placed on disk; they do not fetch, because their own network code would bypass SEC-140 (the server runs offline for libraries, SEC-121). The plugin does not depend on them. |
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
| `prefix` | End-to-end effect: retrieve on the test collection built with the candidate's prefixes and on one built without (candidate `none`), then compare. Also prefix validity rate (MOD-024) and cost per chunk (research 05, 6.4; the effect is stated as a change in the top-20 failure rate). | `fx-prefix`; golden queries with chunk-level gold | `recall@20` at chunk level; `delta` 0.02 | 100 queries; the collection is at most `evaluation.bakeoff.prefix_collection_max_chunks` (2,000 `[CAL]`) chunks because each costs a call |
| `extract` | Entity F1 and relation F1 (head, relation, tail normalized, exact or span overlap of at least 0.5 `[CAL]`), grounding rate (every entity has a supporting span, MOD-024), parse failure rate. | `fx-extract`; 30 to 50 chunks of the corpus labelled by the user (research 05, 6.4) | Micro F1 over entities and relations | 30 chunks |
| `summarize` | Key-fact coverage of a community report (share of reference facts stated, graded by the judge), unsupported-claim rate (claims not entailed by member passages). | `fx-summarize`; clusters from the corpus with facts drafted by another model, flagged `silver` | Key-fact coverage, with the unsupported-claim rate as a stated limit | 20 clusters |
| `judge` | Conflict type macro F1 and preferred-claim accuracy on pairs with a known type; rate of `unresolved` where a ruling exists. | `fx-conflict`; the corpus's saved rulings, which are human labels (spec 08) | Preferred-claim accuracy; type macro F1 | 50 pairs, 10 per type shown |
| `synthesize` | Answer mode: `correct`, `faithfulness`, `cite_precision`, `cite_recall`, `abstain_correct` (6.3), on the evidence that retrieval returns. | `fx-answer`; golden queries with `reference_answer` | Share of answers graded `correct` | 50 queries, including 10 unanswerable |
| `vision` | Figure descriptions: key-fact coverage and hallucination rate (statements not in the fact list), graded by the judge on text facts, not on the image. | `fx-vision`; corpus figures with facts the user confirmed | Key-fact coverage, with the hallucination rate as a stated limit | 20 figures |

| ID | Requirement |
|---|---|
| EVL-124 | A role test runs the same items for every candidate and for the current model, in the same order, with one seed (the run's key of EVL-100). A candidate's failure on an item (parse failure, timeout, refusal) scores zero, is counted and reported, and is never dropped from the denominator. |
| EVL-126 | The role test returns the data spec 09 needs for MOD-144: per-candidate primary metric with interval, the paired label against the current model (6.4), secondary metrics, `n`, and the `generic` or `corpus` tag (EVL-122). |
| EVL-128 | **Pilot comparison** (spec 06, ESC-092). `eval_run` accepts a `sources` filter (a list of `source_id`; section 12) that restricts the test queries to those whose gold lies in the named sources and the test collection to those sources. For the `prefix` test it reuses prefixes already built for those sources instead of generating them, so a pilot is measured on what it built. |
| EVL-127 | **Index check** (MOD-152 step 4). `eval_run` with `kind = check_indexes` runs the corpus's test queries on two vector indexes of the same corpus. The test queries are the active golden queries, `confirmed` first; with none, drafted ones (5.3), by the template method when an LLM is not allowed. It reports `ndcg@10`, `recall@10`, `hit@10`, query latency and disk for each, the paired label of the new index against the old, and the counts by query origin. |

### 8.3 A reduced bake-off (MOD-133)

A user may limit a bake-off by time. The job then uses `n = floor(limit / (candidates × seconds per item))` items per candidate, drawn by the proportional stratified draw of EVL-103, strata = (origin, shape), with the bake-off's key of EVL-100.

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
| EVL-142 | **Order.** When two outputs are compared, their positions are randomized per item (a draw of EVL-100, purpose `order`, the run's key, per item id). With `evaluation.judge.both_orders` (true `[CAL]`) each pair is judged in both orders and a verdict counts only if both agree. A disagreement scores a tie. |
| EVL-143 | **Rubric.** The rubric, grading scale and prompt are text files in the repository with a version. Their SHA-256 (`rubric_sha256`) is recorded in every report. A judge on a provider or a local model runs at temperature 0 and its structured output is validated as in MOD-195. A host-delegated judge's temperature cannot be set, so its output is not assumed to repeat: its item is validated as MOD-024 does (shape and length), and EVL-142's both-order rule always applies to it. |
| EVL-144 | **Check against humans.** A `judge_validation` record per (judge identity, rubric hash) holds the judge's agreement on `fx-judgecheck` and any user-graded items: accuracy, and Cohen's kappa with a bootstrap interval (EVL-101, resampling items), over at least `evaluation.judge.min_check_items` (50 `[CAL]`; research 05 4.3 calls 50 to 100 a design proposal) items. The judge identity is its model fingerprint; for a host-delegated judge, whose fingerprint is the constant `host_delegated` (MOD-024), it is the pair (`host_delegated`, the `reported_model` the subagent states), flagged `self_reported`. The judge is `validated` when the lower bound of kappa is at least `evaluation.judge.min_kappa` (0.6 `[CAL]`). The check runs once per pair and is repeated when either changes. |
| EVL-145 | A result graded by a judge that is not `validated` has `judge_status = unvalidated` and its label is capped at `inconclusive` (EVL-098), unless the user sets `evaluation.judge.accept_unvalidated`. The result then shows the label it would have had as `label_if_accepted`. Reference answers are labelled as such and kept separate from the outputs under test. |

## 10. Reports

| ID | Requirement |
|---|---|
| EVL-150 | A run report holds: `run_id` (`ev_` + UUIDv7), kind (`golden_run`, `configs`, `tiers`, `signals`, `check_indexes`), corpus, start and end, plugin version, the index epoch, and a `reproducibility` block (seed key string of EVL-100, resamples, configuration hash, rubric hash, model fingerprints, tokenizer). |
| EVL-151 | It describes the test set: counts by origin, review state, answerability and shape; stale and excluded queries and why; `changed_since_labelled`; `partial_gold`; the share of drafted queries and their rejection rates. |
| EVL-152 | Per configuration: every metric of 6.2 and 6.3 that applies, with intervals, overall and per shape; the baselines `bm25_only` and `dense_only`; latency p50 and p95, CPU time, tokens and cost. |
| EVL-153 | Per comparison: primary metric, `Dbar`, `[L, U]`, `n`, `delta`, the label, `mde`, the sign test, and the number of queries needed to resolve `delta` at the observed `sd_d` (section 11). |
| EVL-154 | Warnings, each with a code of the form `EVL_*`: `EVL_UNDERPOWERED`, `EVL_CIRCULAR`, `EVL_LEXICAL_BIAS`, `EVL_JUDGE_UNVALIDATED`, `EVL_UNREVIEWED_SHARE_HIGH` (more than `evaluation.golden.unreviewed_warn_share`, 0.5 `[CAL]`, of the queries unreviewed), `EVL_UNANSWERABLE_SHARE_LOW`, and `EVL_GOLDEN_STALE` (the notice of 5.4, shown in the report as well). |
| EVL-155 | A run is stored as JSON (authoritative) with a Markdown summary at `<corpus dir>/evals/<run_id>.json` and `.md`. A bake-off report is stored by spec 09 under `<data home>/models/bakeoffs/` (MOD-144); its quality block is the content of EVL-126. |
| EVL-156 | A report is never overwritten; re-running creates a new `run_id`. Reports are kept until the user deletes them, hold golden query text and no log rows, and are not exported by default (EVL-015). `eval_report` can regenerate a summary from the stored per-query values without running any query or model. |

## 11. Sample-size guidance

Queries needed to detect a mean paired difference `delta` with power 0.80 at two-sided `alpha` 0.05: `n = (z_(0.975) + z_(0.80))^2 × sd_d^2 / delta^2` with `z_(0.975)` = 1.96 and `z_(0.80)` = 0.8416, so `(1.96 + 0.8416)^2` = 7.849 (research 05, 3.2 rounds `z_(0.80)` to 0.84). The formula is `[LIT]`. The spread `sd_d` of per-query differences is not measured; research 05 assumes 0.3, and the three values are `[CAL]`. Round up.

| `delta` (metric points on 0 to 1) | `sd_d` = 0.2 `[CAL]` | `sd_d` = 0.3 `[CAL]` | `sd_d` = 0.4 `[CAL]` |
|---|---|---|---|
| 0.02 | 785 | 1,767 | 3,140 |
| 0.05 | 126 | 283 | 503 |
| 0.10 | 32 | 71 | 126 |
| 0.15 | 14 | 32 | 56 |

Informative-pair comparisons (win rate among queries where the two differ, exact sign test, power 0.80, `alpha` 0.05; research 05, 3.2): `n = ((1.96 × 0.5 + 0.8416 × sqrt(w(1-w))) / (w - 0.5))^2`, rounded up. If half the queries are ties, double the queries to get that many informative ones (research 05, 3.2).

| True win rate `w` | 0.70 | 0.65 | 0.60 | 0.55 |
|---|---|---|---|---|
| Informative queries needed `[LIT]` | 47 | 85 | 194 | 783 |

Half-width of the Wilson 95 % interval for a proportion near 0.8 `[LIT]` (research 05, 3.2): n = 50, 11 points; n = 100, 8; n = 300, 4.5.

| ID | Requirement |
|---|---|
| EVL-160 | `eval_report` shows these tables and recomputes the first with the observed `sd_d` of the run. A golden set under 100 queries carries the note that it can resolve only differences of about 10 points or more (research 05, 3.2). |

## 12. Tools

All five are in the `admin` toolset except `feedback`. Spec 10 gives the schemas. Errors have `code`, `message`, `retryable`, `hint` (MST-100). Notices (MST-201), each once per session: `EVL_LOG_WRITE_FAILED`, `EVL_GOLDEN_STALE`, `EVL_INTERLEAVE_ACTIVE`, `EVL_UNDERPOWERED`, `EVL_JUDGE_SAME_FAMILY`.

**`feedback`** (query toolset, no approval). Section 3.1. Errors: `EVL_UNKNOWN_QUERY`, `EVL_UNKNOWN_EVIDENCE`, `EVL_FEEDBACK_WINDOW_CLOSED`, `EVL_LOG_DISABLED`.

**`eval_run`** (no approval; a paid run asks for consent). Starts a background job (D-026) and returns `job_id`, after returning an estimate. Inputs: `corpus`; `kind` (`golden_run`, `configs`, `tiers`, `signals`, `check_indexes`); `configurations` (a list whose entries each name a tier, a set of switch overrides, or an index identifier; `check_indexes` takes two index entries); `test_set` (origins to include, `confirmed_only`, `max_queries`, `seed`); `sources` (optional list of `source_id`, EVL-128); `baselines` (default true); `use_judge`; `estimate_only`. The estimate lists queries, per-query model calls, tokens, USD and time per cost class. A run that makes no model call and no heavy build is `free`; a judge or LLM-drafted data makes it `paid` or `delegated` (EVL-170). A configuration that needs an index that does not exist is reported `not_available` with what is missing (MST-074 forbids exceeding the corpus's tier). Evaluation queries bypass the result cache, have `origin = eval`, and do not trigger shadow runs or conflict-ruling proposals. Errors: `COR_CORPUS_NOT_FOUND`; `EVL_NO_TEST_QUERIES` (the corpus has no active valid golden query for the chosen `test_set`, and for `check_indexes` template drafting (EVL-127) also yields none; the error offers `golden_add` with `draft`); `SEC_CLOUD_NOT_PERMITTED` (EVL-173; spec 15, SEC-172); `EVL_CONSENT_DECLINED`; `OPS_BUDGET_EXCEEDED` (spec 13); `EVL_JUDGE_UNAVAILABLE` (`use_judge` is true and no `eval_judge` model may be used for any corpus of the run: none assigned, or the substitution of MOD-006 finds none, or EVL-175 excludes it; when only some corpora are excluded the run goes on and their judged metrics are `not_measured`); `EVL_CONFIG_INVALID` (an entry naming an unknown tier, switch or index; an entry with more than one of `tier`, `switches`, `index`; `check_indexes` without exactly two entries; a `sources` entry that is not a source of the corpus; API-018).

**`eval_report`** (no approval, read only). Inputs: `view` (`run`, `runs`, `tiers`, `signals`, `golden`, `judge`, `log_summary`), `corpus`, `run_id`, `level`, `by_shape`. `tiers` returns `tier_contribution` (4.4) for each tier of the corpus; `signals` returns `SignalValidation` records; `golden` the composition and validity of the golden set; `log_summary` counts, signal rates (EVL-032) per agent, feedback rate and size. Output: the report (section 10). Errors: `EVL_RUN_NOT_FOUND`, `COR_CORPUS_NOT_FOUND`.

**`golden_add`** (no approval; drafting or judging with a provider is `paid` and asks consent). Inputs: `corpus`; `method` (`user`, `mine`, `draft`, `review`, `import`); for `user`: `query`, `answerable`, `gold` entries (addresses, or source plus quote), `shape`, `reference_answer`; for `mine`: `since`, `max`; for `draft`: `count`, `draft_method` (`llm` or `template`), `unanswerable_share`, `estimate_only`; for `review`: `golden_id`, `action` (`confirm`, `edit`, `retire`), where `edit` takes its new values from the `user` fields; for `import`: a file. Output: counts added, skipped (with reasons), rejected by the leakage filter, and the estimate for `draft`. Errors: `COR_CORPUS_NOT_FOUND`, `EVL_GOLDEN_INVALID` (a `gold` address that does not resolve to a current source of the corpus; a `quote` not found in its text; an unknown `golden_id`; an import line that fails EVL-074; API-018), `SEC_CLOUD_NOT_PERMITTED` (EVL-173), `EVL_CONSENT_DECLINED`, `OPS_BUDGET_EXCEEDED`.

**`query_log`** (no approval; purge needs approval on every call). `action`: `view` (filters: time, corpus, agent, `query_id`, shape, outcome, has feedback; paged), `stats` (counts and size), `export` (a local JSON Lines file the user names, with masked text, never to a provider), `purge` (EVL-010). Output rows hold what 2.1 lists. Errors: `EVL_PURGE_SCOPE_REQUIRED`, `EVL_APPROVAL_DECLINED`, `EVL_UNKNOWN_QUERY`, `EVL_LOG_DISABLED` (EVL-007). On a host with no approval mechanism, purge returns a pending approval (MST-133) and deletes nothing.

## 13. Privacy and cost

| ID | Requirement |
|---|---|
| EVL-170 | Evaluation has the cost classes of master spec 6.3. Computing metrics, intervals, signal rates, validity checks, template-drafted sets and shadow runs is `free`. A local model used as judge, drafter or role-test candidate is `free` when the run is expected to take under 5 minutes and `cpu-heavy` otherwise, as is a large embedding rebuild for a test collection (master spec 6.3, MOD-188); it is never `paid`. Drafting by an LLM provider, a judge on a provider, and a role test of a paid candidate are `paid`: `eval_run`, `golden_add` and `model_bakeoff` show an estimate (items, tokens, USD, time, from spec 09's `estimate`) and wait for consent through elicitation, and spec 13's budget check applies. A host-delegated judge or drafter is `delegated`. `eval_run` calls `request_consent` with `origin = evaluation`, and `golden_add` drafting with `origin = golden_draft`, both with `mode = one_off` (OPS-020). |
| EVL-171 | A `paid` or `delegated` evaluation run is stopped at its next checkpoint when its spend passes `models.bakeoff.overrun_factor` (1.2 `[CAL]`, spec 09) times the approved measure: the expected USD for a `paid` run, the approved item count for a `delegated` one (OPS-033). It keeps the results so far and labels the report `partial`, with the queries scored and not scored; a later run asks for consent afresh. A bake-off is not stopped: it pauses and asks again (MOD-141, OPS-033). |
| EVL-172 | Nothing in the log or an evaluation leaves the machine (MST-111), except text sent to a provider the user configured under EVL-173. Datasets are fetched only under EVL-121. No telemetry about evaluation is sent anywhere. |
| EVL-173 | Before any call or work item that carries text from a corpus to a cloud provider or to host-delegated work (both are cloud, MOD-030, SEC-173, spec 15 9.1), spec 15's `check_cloud` is called for every corpus whose text is in it, per corpus (9.2 step 9). This covers drafted questions, a judge's inputs (query, passages and candidate outputs), and a cloud or host-delegated candidate in a role test fed corpus text. A role test fed only bundled sets is not governed (spec 15 9.1). The answer decides: `allowed` goes ahead for that corpus; `refused` (`local_only`, `policy_never`, `unreadable`) sends nothing and no work item is issued for that corpus, and the work proceeds with local models, or the template method for drafts, or not at all (the report names the corpus and says `cloud_not_permitted`); `pending` and `skipped_unset` leave the unit unsent. An action the caller asked for by name that cannot run without the call (`golden_add` with `draft_method = llm`, `eval_run` with `use_judge` on a cloud or delegated judge) returns `SEC_CLOUD_NOT_PERMITTED` with the `reason` of SEC-172 (`unset_pending` for `pending` and `skipped_unset`); a running job pauses with `pause_reason = consent` as spec 15 9.2 step 6 says. |
| EVL-174 | A cloud permission of `allow` never extends to the query log: log rows are never sent to a provider. A mined golden query is sent only as a test item, under EVL-173. |
| EVL-175 | Evaluation of a `local_only` corpus can run in full with local models. `eval_judge` for that corpus must then be a local model (a host-delegated one counts as cloud, EVL-173); if none is assigned, its judged metrics are `not_measured` and say why, and `EVL_JUDGE_UNAVAILABLE` is raised only as section 12 says. |
| EVL-176 | **The `eval_judge` work item** (MOD-034, PLG-120). It has the fields of spec 09 section 4.1, with these values. `inputs`: the blinded query, the evidence passages and the candidate output, each under the random per-item label of EVL-141 as its `unit_id` and with the `text_sha256` of the text supplied (a candidate output has no `chunk_id`; spec 09 must allow `unit_id` for this role). `instructions` and `prompt_sha256`: the rubric, the grading scale and the prompt of EVL-143 (`prompt_sha256` equals the `rubric_sha256` of the report). `output_schema`: one grade from the scale and a rationale of at most `limits.max_output_chars`. Items arrive in the randomized order and with the randomized positions of EVL-142. A submitted result is validated as MOD-024 does, by shape and length only: there is no grounding check, because a grade quotes nothing. No model name, fingerprint or provider is in the item (EVL-141). |
## 14. Configuration keys

Spec 12 compiles these. The root is `evaluation` (master spec section 10).

| Key | Type | Default | Meaning |
|---|---|---|---|
| `evaluation.log.enabled` | bool | true | EVL-007. |
| `evaluation.log.retention_days`, `.rollup_retention_days` | int | 90, 365 `[CAL]` | EVL-006. |
| `evaluation.log.agent_label` | text | empty | Fixed label for this server's agent (EVL-002). |
| `evaluation.log.attribution_max_chars` | int | 64 `[CAL]` | Longest stored `agent.name`, `.label` and `.version` (EVL-018). |
| `evaluation.feedback_window_h` | int | 24 `[CAL]` | EVL-021. |
| `evaluation.signals.requery_window_s`, `.engagement_window_s` | int | 90, 600 `[CAL]` | Windows of 3.2. |
| `evaluation.signals.requery_jaccard`, `.requery_cosine` | float | 0.5, 0.85 `[CAL]` | `reformulation` similarity rule. |
| `evaluation.signals.min_feedback_rate` | float | 0.2 `[CAL]` | EVL-033. |
| `evaluation.shadow.sample_rate` | float | 0.05 `[CAL]` | EVL-040. 0 turns shadow off. |
| `evaluation.shadow.max_per_day`, `.timeout_ms` | int | 200, 5000 `[CAL]` | EVL-040, EVL-041. |
| `evaluation.shadow.allow_paid` | bool | false | EVL-042. |
| `evaluation.shadow.min_informative` | int | 30 `[CAL]` | `sufficient` flag, 4.4. |
| `evaluation.shadow.interleave`, `.interleave_rate` | bool, float | false, 0.05 `[CAL]` | EVL-050, EVL-054. |
| `evaluation.golden.draft_count`, `.max_per_source`, `.min_chunk_tokens` | int | 100, 5, 40 `[CAL]` | EVL-064. |
| `evaluation.golden.unanswerable_share` | float | 0.15 `[CAL]` | EVL-068. |
| `evaluation.golden.min_unanswerable_share` | float | 0.10 `[CAL]` | EVL-062. |
| `evaluation.golden.leak_overlap_max`, `.leak_ngram_max` | float, int | 0.5, 6 `[CAL]` | EVL-066. |
| `evaluation.golden.mine_requires_feedback` | bool | true (only `true` accepted) | EVL-060. |
| `evaluation.golden.dedup_jaccard` | float | 0.8 `[CAL]` | EVL-060. |
| `evaluation.golden.lexical_bias_min_user` | int | 30 `[CAL]` | EVL-071. |
| `evaluation.golden.unreviewed_warn_share` | float | 0.5 `[CAL]` | EVL-154. |
| `evaluation.matching.span_overlap_min` | float | 0.5 `[CAL]` | EVL-081. |
| `evaluation.stats.window_queries` | int | 100 `[CAL]` | EVL-024, EVL-032, EVL-033. |
| `evaluation.stats.alpha` | float | 0.05 `[CAL]` | EVL-090. |
| `evaluation.stats.bootstrap_resamples`, `.min_queries` | int | 10000, 30 `[CAL]` | EVL-091, EVL-094. |
| `evaluation.stats.noise_margin` | float | 0.02 `[CAL]` | EVL-095. |
| `evaluation.eval_result_size`, `.bakeoff.collection_max_chunks` | int | 20, 20000 `[CAL]` | EVL-082; `embed` test collection. |
| `evaluation.bakeoff.prefix_collection_max_chunks` | int | 2000 `[CAL]` | `prefix` test collection (8.2). |
| `evaluation.signal_validation.min_auc` | float | 0.65 `[CAL]` | EVL-110. |
| `evaluation.signal_validation.min_each_class`, `.material_change_pct` | int | 20, 20 `[CAL]` | 7.2; EVL-112. |
| `evaluation.judge.both_orders` | bool | true `[CAL]` | EVL-142. |
| `evaluation.judge.min_check_items` | int | 50 `[CAL]` | EVL-144. |
| `evaluation.judge.min_kappa` | float | 0.6 `[CAL]` | EVL-144. |
| `evaluation.judge.accept_unvalidated`, `evaluation.datasets.acknowledged` | bool, list | false, empty | EVL-145, EVL-121. User config only. |

## 15. Milestones (D-041)

Each part goes in the earliest milestone that needs it.

| Milestone | Delivered | Why then |
|---|---|---|
| M1 | The query log with attribution, retention, purge, export exclusion and masking (section 2), with `found_by`; `feedback`; the implicit signals (3.2); the metrics and intervals module with its replayable statistics (6, EVL-100 to EVL-103; no dependency); user-written and mined golden queries with validity checks (5.1, 5.2, 5.4); `eval_run` with `kind = golden_run` for one configuration with the two baselines; `eval_report` (`run`, `golden`, `log_summary`); `query_log`; `golden_add` with `user`, `mine`, `review`, `import`. | D-036 says the harness ships in the first release. The cold start needs about 100 logged queries before M3 can calibrate, and no log means no history. `found_by` must be recorded from the start for contribution analysis later. |
| M2 | `live_query_count` and `signal_history` (EVL-047), which spec 05's cold-start and percentile rules need at M2 (QRY-073, QRY-074); `query_conflict` rows (CFL-062); `eval_run` with `kind = configs` to compare two configurations of one corpus (reranking on and off); the `nli` role test and the `rerank` role test. | T2 and conflict resolution arrive here, and T2 has to show it helps. |
| M3 | Shadow comparison, `tier_contribution`, `source_hits` (EVL-046; TIR-272), the interleaving option and its hook (EVL-054), `SignalValidation`, `eval_run` kinds `tiers`, `signals` and `check_indexes`; template-drafted golden queries (EVL-064, EVL-068, EVL-069, EVL-070, EVL-071; EVL-065 to EVL-067 are M4); role tests for `embed` and `classify` and the reduced bake-off; sample-size guidance in reports. | The escalation engine (spec 06) and the bake-off (spec 09, M3) are consumers. The embedding swap check needs test queries when there are no golden ones. |
| M4 | LLM-drafted golden queries (EVL-065 to EVL-067); the judge, its work item (EVL-176), its hygiene and `judge_validation`; the pilot comparison and its `sources` filter (EVL-128); the cloud check for evaluation (EVL-173) and the overrun stop (EVL-171); role tests for `prefix`, `synthesize` and `judge`; citation and answer metrics. | Needs the text providers (spec 09, M4). |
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
10. **Fetching a listed dataset.** EVL-121 needs a command that fetches a listed set and a file that holds the manifest of EVL-120, and neither is defined. The master spec's tool catalog has no tool for it. Options: (a) a CLI command in spec 11 only, with the manifest shipped in the plugin next to `security/endpoints.toml`; (b) an `eval_run`-style admin tool. Recommendation: (a), because a fetch is a rare, person-present act and the catalog should not grow for it. Spec 11 and spec 15 would then name the command and the file.
11. **Overrun of an evaluation run.** EVL-171 stops a run and labels it partial (OPS-033), while a bake-off pauses and asks again (MOD-141). Both are on disk as written. A person who wants the run finished must start a new one, which asks for consent afresh and repeats the work already done unless checkpoints are reused. Pausing, as for a bake-off, would avoid that; the owner may prefer one rule for both.
12. **Judge determinism on the host.** A host-delegated judge's temperature cannot be set (EVL-143). EVL-142's both-order rule limits the effect, and the judge is identified by its self-reported model name (EVL-144). Whether a self-reported name is trustworthy enough to key `judge_validation` is unproven.
