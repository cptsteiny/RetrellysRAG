# 06 - Escalation and diagnostics

| | |
|---|---|
| Status | draft |
| Last changed | 2026-11-16 |
| Implements decisions | D-010, D-036 level 2, D-026 (tier builds as jobs with consent), D-019 (use of the quality signals), D-011 and D-012 (escalation side: the recommender speaks in tiers; a rung may be skipped); observes D-039, D-040, D-041 |
| Requirement prefix | `ESC` |
| Depends on | `00-master-spec.md`, `02-storage.md`, `04-retrieval-tiers.md`, `05-query-pipeline.md`, `07-corpora-and-subscriptions.md`, `09-models-and-providers.md`, `13-operations.md`, `14-evaluation-and-telemetry.md`; interfaces to 10, 11, 12, 15 |

## 1. Purpose

This subsystem decides, per corpus, which tier the corpus sits at. It gathers three kinds of evidence (demand from the query log, potential from cheap probes, proof from comparison with the tier below), moves cheap tiers on its own and asks the user before costly ones, runs trials and pilots, takes tiers back down when they stop helping, keeps the weak-result signals honest, and reports all of it. It owns the tools `tier_status`, `tier_analyze`, `tier_set` and `tier_pin`.

It decides only. Spec 04 builds and retrieves, spec 05 runs queries, spec 14 measures, spec 13 asks for consent, counts money and keeps the audit trail. Every such call below is an interface. Tiers, switches and cost classes are master spec section 6; the escalation-mode vocabulary is master 8.4. Research basis: research 05 (sections 2, 3, 6.2, 6.3), research 01 (section 4.2), research 03 (section 7).

## 2. Interfaces

| Direction | Interface | Owner |
|---|---|---|
| Calls | `build_progress`, `build_subset`, `source_hits`, `contribution_counts`, `drop_asset` (TIR-270 to TIR-274); `graph_diagnostics` records (TIR-190, TIR-191); `t0_eligible` (TIR-041); the job estimate of each build job (TIR-028) | 04 |
| Calls | `run_query`, `retrieve` (QRY-212, QRY-213); `signal_definitions` (QRY-070) | 05 |
| Calls | `tier_contribution` (4.4), `SignalValidation` records (section 7), `eval_run` kinds `tiers`, `configs`, `signals`, `live_query_count`, `signal_history`, the `query`, `query_signal`, `implicit_event` and `feedback` rows | 14 |
| Calls | `request_consent` (section 4), `request_auto_snapshot` (section 10), the audit writer (section 7), budget headroom (OPS-055) | 13 |
| Calls | `estimate(role, items, tokens_in, tokens_out, mode)` (section 14); role assignment and availability (MOD-003, MOD-004) | 09 |
| Calls | `get_cloud_permission(corpus)` (COR-064); settings writes to `corpus_settings` (COR-061) | 07 |
| Offers | `tier_state(corpus)`, `signal_trust(corpus, signal)`, `escalation_notices(corpus)` | to 05 |
| Offers | `comparator(corpus)` | to 14 |
| Offers | `pending_recommendations(corpora)` | to 13 (`status`), 11 (session hook) |

## 3. The per-corpus tier state

### 3.1 Record

The tier, its switches and the pin are corpus settings (spec 07, section 5: `tiers.tier`, `tiers.switches."<name>"`, `tiers.pin`, `escalation.*`). The rest is an escalation record kept in the corpus database (`eval_records`, kind `esc_state`, open point 1).

| Field | Meaning |
|---|---|
| `tier`, `switches`, `label` | Configured preset and switches; label `T<n>` or `T<n> (custom)` (MST-072) |
| `effective_switches`, `suppressed` | Switches spec 05 may use: configured switches minus `suppressed` (section 11) |
| `phase` | `settled`, `on_trial` (cheap tier under test, section 7), `in_pilot` (costly tier built for a subset, section 8) |
| `pinned`, `pin_tier` | Pin state (section 12) |
| `mode` | `auto`, `advisory`, `manual` (master 8.4) |
| `entered_at`, `queries_at_entry` | When the current tier was entered and the corpus's live-query count then |
| `previous` | Tier label and switches before the latest change; the default comparator |
| `trial`, `pilot` | Trial or pilot record, or null |
| `open_recommendation` | `recommendation_id`, or null |
| `declined` | Per target tier: declined at, evidence fingerprint |
| `history_state` | `ok`, `cold` (under the cold-start count), `no_log` (query log off) |
| `last_review_at`, `next_review_at` | Review schedule (section 16) |

| ID | Requirement |
|---|---|
| ESC-001 | Each corpus has exactly one escalation record. It is created with the corpus at `T1`, `settled`, unpinned, mode `auto` (master 6.1, D-011). |
| ESC-002 | `tier_state(corpus)` returns `tier`, `label`, `effective_switches`, `suppressed`, `phase`, `pinned`, `mode` and the built share of each asset (`build_progress`). Spec 05 reads it at stage 1 (QRY stage `resolve`). |
| ESC-003 | Every write of `tiers.tier`, `tiers.switches.*` or `tiers.pin` by this file goes through spec 07's settings transaction (COR-061), which raises the index epoch for keys that affect queries (MST-123), and writes the escalation record in the same transaction. |
| ESC-004 | Every change of tier, switches, suppression, phase or pin writes one audit event through spec 13: `tier.set` (including automatic changes, suppression and demotion, with `detail.change` = `promote`, `trial_start`, `trial_end`, `demote`, `suppress`, `unsuppress`, `pilot_start`, `pilot_end`, `fusion`), `tier.pin`, or `asset.drop`. The actor is the calling agent, `cli`, or `system:escalation`. |
| ESC-005 | At most one trial or pilot runs per corpus at a time. |

### 3.2 Transitions

| From | Event | To | Authority |
|---|---|---|---|
| `T<n>` settled | Cheap rung rule holds (section 6), mode `auto`, not pinned, dwell over | `T<m>` on trial | Automatic; `cpu-heavy` builds go through `request_consent` and are told (OPS step 1) |
| `T<n>` settled | Costly rung rule holds before proof | Recommendation `pilot` | Consent |
| `T<n>` settled | Pilot consent given | `T<n>` in pilot | Consent recorded |
| `T<n>` in pilot | Pilot report: proof holds | Recommendation `promote` | Engine |
| `T<n>` in pilot | Pilot report: proof absent or against | `T<n>` settled, report kept | Engine |
| Any | Recommendation `promote` approved | `T<m>` settled | Consent (section 10) |
| `T<m>` on trial | Proof holds at the promote bar | `T<m>` settled | Automatic |
| `T<m>` on trial | Proof below the demote bar, dwell over | `previous` settled | Automatic (cheap tiers only) |
| `T<m>` on trial | `escalation.trial.max_days` pass with neither | `T<m>` settled, `unproven` | Automatic |
| Cheap `T<m>` settled | Proof below the demote bar, dwell over | `previous` settled | Automatic |
| Costly `T<m>` settled | Proof below the demote bar | Steps suppressed; recommendation `demote` | Consent |
| Any | `tier_set` by a person | Requested tier, settled | Approval each call (MST-131) |

| ID | Requirement |
|---|---|
| ESC-010 | **Hysteresis.** The promote bar is higher than the demote bar (`escalation.proof.promote_min_help` > `escalation.proof.demote_max_help`, section 5.3). A tier whose proof lies between the bars keeps its phase. |
| ESC-011 | **Dwell.** After any tier change, including a manual one and a demotion, no automatic tier change and no new trial or pilot starts until `escalation.dwell.min_days` (14 `[CAL]`) days have passed or `escalation.dwell.min_queries` (100 `[CAL]`) live queries have been logged, whichever is first (research 05, 3.3 proposes 100 queries or 14 days). Suppression (section 11) is not bound by dwell. |
| ESC-012 | A demotion turns the tier's switches off and keeps every built asset. Assets are removed only through `tier_set` with `drop_assets` (ESC-125). |
| ESC-013 | A transition that is not in the table is refused by the state machine and logged at error. A test drives every row. |

## 4. How a corpus reaches each tier

Master 6.1 fixes the route; this file adds when it fires.

| Tier | Route (master 6.1) | Cost class of the change | What this file does in mode `auto` |
|---|---|---|---|
| T0 | User choice only | `free` | Never moves a corpus to T0. Reports `t0_eligible` in the analysis (info only). |
| T1 | Default | `free`, or `cpu-heavy` for the embed job (TIR-061) | Recommends leaving T0 when the T0 corpus is over its limit (ESC-021). |
| T2 | Automatic | `free` | Starts a trial (section 7). |
| T3 | Consent | `paid` or `delegated`; `cpu-heavy` with a local `prefix` model | Recommends a pilot, then the promotion (section 8). |
| T4 | Automatic, with notice | `cpu-heavy` | Starts a trial with notice and an estimate the user may defer. |
| T5 | Consent | `paid` or `delegated` | As T3. |

| ID | Requirement |
|---|---|
| ESC-020 | T3 and T5 always need the user's consent, even when their role is assigned to a local model and the work is `cpu-heavy`, because master 6.1 names them consent tiers. The estimate then shows time, not money. |
| ESC-021 | When `t0_eligible(corpus)` is false for a T0 corpus (TIR-041), the review creates a recommendation of kind `leave_t0` to `T1`, with the T1 embed estimate (time only: the units and `time_s` of ESC-100), in modes `auto` and `advisory` and also when the corpus is pinned. In `manual` only spec 04's notice `TIR_T0_OVER_LIMIT` appears. This file never changes a T0 corpus's tier itself. |
| ESC-022 | A tier change requested with `tier_set` follows the same cost rule: the change's cost class is the highest cost class of the jobs it enqueues, and consent follows section 10. |

## 5. Evidence

### 5.1 Demand (necessary)

Demand is the share of recent live queries of the tier's shapes that got weak results on this corpus.

| Target | Shapes counted (`escalation.demand.shapes`) |
|---|---|
| T2 | all six |
| T3 | `lookup`, `multi_entity`, `comparative` |
| T4, T5 | `multi_entity`, `comparative`, `global` (research 01, 4.2: graph methods pay off on multi-hop and global questions, not single-hop lookups) |

A logged live query **was weak for corpus c** when any holds: (a) a `query_signal` row of c has `fired = true`; (b) for a row of c logged with the signal switch off, its raw value fires under spec 05's rule of 7.2 applied as if the switch were on (cold rule or percentile); (c) the query has an `implicit_event` `reformulation` or `deeper_request`; (d) its `feedback` has `sufficient` `no` or `partly`; (e) its outcome for c was abstained. Signals for which `signal_trust` is `false` are ignored in (a) and (b).

| ID | Requirement |
|---|---|
| ESC-030 | Window: the last `escalation.demand.window_queries` (100 `[CAL]`; research 05, 3.3) live queries that searched the corpus, within `escalation.demand.window_days` (30 `[CAL]`). Only `origin = live` rows count (EVL-005). |
| ESC-031 | Demand for target T reports: `n` (queries in the window), `shape_share` (queries whose primary shape or an `also` shape is in T's set, over `n`), `weak_in_shape` (of those, the share that was weak), each with a Wilson interval (EVL-090), and the count per shape. |
| ESC-032 | Demand **holds** when `shape_share` is at least `escalation.demand.min_shape_share` (0.15 `[CAL]`; research 05, 3.3 proposes 15 to 20 %), `weak_in_shape` is at least `escalation.demand.min_weak_share` (0.25 `[CAL]`), and at least `escalation.demand.min_weak_queries` (10 `[CAL]`) weak queries of those shapes exist. For T2, `shape_share` is 1 by definition. |
| ESC-033 | Demand is necessary for every promotion and every recommendation to promote. It is never sufficient (D-036). |

### 5.2 Potential (precondition, a ceiling only)

A probe is a cheap measurement of how much room a tier has to help. Each probe gives several measures; they are never combined into one score (master 1.2).

| Probe (`kind`) | Target | Measures | Bar (all must hold) |
|---|---|---|---|
| `rerank_headroom` | T2 | `headroom`: share of pseudo-queries whose source chunk is in the fused top 50 and outside the top 5 (research 05, 2.2 item 3); `recovered`: of those, the share the `rerank` model moves into the top 5 | `headroom` at least 0.15 `[CAL]` |
| `context_dependence` | T3 | `dependent_share`: sampled chunks whose text starts with or holds an unresolved reference (`this`, `it`, `they`, `the above`, a definite noun phrase not defined in the chunk), an acronym not expanded in the chunk, or a relative date; `heading_drop`: fall in self-retrieval `hit@10` when the heading path is removed from the pseudo-query's target (research 05, 2.2 item 4) | `dependent_share` at least 0.20 `[CAL]` |
| `entity_structure` | T4 | Over the `ner` output on the sample: entities per chunk; `cross_doc_share` (entities in two or more sources); `degree3_share` (entities with more than 3 co-occurring entities); `stability` (normalized mutual information of two community partitions of the sample's co-occurrence graph run with different seeds) (research 05, 2.2 item 5; research 01, 4.2) | entities per chunk at least 0.5, `cross_doc_share` at least 0.10, `degree3_share` at least 0.05, `stability` at least 0.5, all `[CAL]` |
| `graph_structure` | T5 | The latest `graph_diagnostics` of the built T4 graph (TIR-190) and its degenerate flags (TIR-191); `stability` on the full entity graph; the T4 walk's marginal contribution (EVL-045) | No degenerate flag; `stability` at least 0.5 `[CAL]`; the walk's marginal contribution above `escalation.suppress.max_marginal` |

**Probe procedure.**

1. Sample `escalation.probe.sample_chunks` (200 `[CAL]`; research 05, 2.2 proposes 100 to 200) indexed chunks, stratified by source, at most 5 `[CAL]` per source, with the seed SHA-256 of `corpus_uid`, probe kind and index epoch.
2. For self-retrieval probes, make one pseudo-query per chunk from its `escalation.probe.pseudo_terms` (5 `[CAL]`) highest-IDF terms, dropping terms that appear in the chunk's heading path or source title (research 05, 2.2 item 2).
3. Measure through the owning interfaces only: `retrieve(corpus, query, tier, local_only = true)` for ranked lists, spec 04's `rerank` stage for `recovered`, the `ner` role for entities, spec 04's `partition_communities` (TIR-175) on the sample graph. No LLM call is made.
4. Compute each measure with a Wilson interval where it is a proportion.
5. Store a `ProbeResult` (`eval_records`, kind `esc_probe`): `kind`, `target`, `n`, measures with intervals, bars, `meets_bar`, `ceiling_note`, index epoch, chunk count, model fingerprints used, `computed_at`, duration.
6. Mark the result stale when the chunk count changes by more than 20 % `[CAL]`, a model fingerprint used changes, or it is older than `escalation.probe.max_age_days` (90 `[CAL]`).

| ID | Requirement |
|---|---|
| ESC-040 | A probe runs as a job of kind `tier_probe`, `free` when its estimate is under 5 minutes `[CAL]` and `cpu-heavy` otherwise (master 6.3). On the `cpu` profile the `rerank_headroom` probe reranks 200 pools of 20 in about 220 s (1.1 s per 20 pairs `[LIT]`, research 03, section 5.2; derived). |
| ESC-041 | **Ceiling wording.** Every output that shows a probe result (tool result, notice, recommendation, report) carries `ceiling_note`, verbatim: "This measures how much room the tier has to help on this corpus. It is a ceiling, not a prediction: only a comparison on real queries shows whether the tier helps." |
| ESC-042 | Potential is a precondition, never sufficient (D-036). No probe result alone starts a trial, a pilot or a recommendation. |
| ESC-043 | A probe whose role has no model (`rerank` for T2, `ner` for T4) is not run; its result is `unavailable` with the role named, and the rung is unavailable (ESC-073). For T2, `headroom` is still computed without `rerank`, `recovered` is null. |
| ESC-044 | The probe bars have no published support: research 05 (2.1, 6.2) finds no validated threshold for any corpus-level graph or context measure, and the 9 % degree figure of one benchmark is an observation, not a cutoff. Every bar is `[CAL]`. |
| ESC-045 | Graph diagnostics (TIR-190, TIR-191) are shown as measurements under the ceiling wording, never as a prediction (TIR-192). |

### 5.3 Proof (decisive)

Proof compares the tier with its comparator, on sampled live queries (spec 14, section 4) and on the golden set (spec 14, sections 5 and 6).

| ID | Requirement |
|---|---|
| ESC-050 | `comparator(corpus)` returns, for a corpus at `T2` or above, `previous` when it is a lower tier, else the highest preset below the current tier intersected with built assets, with skipped rungs left out (section 6). For T0 and T1 it returns none (spec 14, 4.1). During a pilot the comparator is the corpus's current tier. |
| ESC-051 | **Shadow evidence.** From `tier_contribution(corpus, tier, since = entered_at, level = escalation.proof.credible_level, by_shape = true)`, the counts are `h` = `higher_helped` and `g` = `no_gain` (derived as `help_rate` times `n_informative`, and its complement), taken over queries of the tier's demand shapes (5.1). Shadow evidence exists only when `sufficient.shadow` is true (EVL-053; `evaluation.shadow.min_informative`, 30 `[CAL]`). |
| ESC-052 | **Golden evidence.** The latest golden comparison of the pair on the current index epoch (`tier_contribution.golden`, or an `eval_run` of kind `tiers` this file starts, ESC-054) gives a label of EVL-096. This file reads the label and `Dbar`, `L`, `U`, `n`, `delta` only (EVL-097) and does not restate their meaning. |
| ESC-053 | **Interleaving evidence**, when spec 14's option is on (EVL-050): team wins `w_t` and comparator wins `w_c` over non-tied queries. |
| ESC-054 | When the corpus has at least `evaluation.stats.min_queries` active golden queries and no golden comparison of the pair on the current epoch, the review starts `eval_run(kind = tiers, configurations = [tier, comparator], test_set = confirmed first)`. The run is `free` (local only); a run that would need a paid call is not started. |
| ESC-055 | **Verdict.** `proven` when at least one source passes its promote bar and none passes its demote bar; `disproven` when at least one passes its demote bar and none its promote bar; `conflicting` when both happen (treated as `unproven` and reported); `unproven` otherwise. Bars, with posteriors of 5.4: shadow promote: lower bound of the help rate at least `escalation.proof.promote_min_help` (0.10 `[CAL]`); shadow demote: upper bound below `escalation.proof.demote_max_help` (0.05 `[CAL]`); golden promote: label `better`; golden demote: label `worse`; interleaving promote: lower bound of the team win rate above 0.5; interleaving demote: upper bound below 0.5. |
| ESC-056 | For a costly tier, golden `tie` and `not_worse` count as no proof, and a promotion needs golden `better` from the pilot (section 8). For a cheap tier on trial, golden `tie` or `not_worse` is neither proof nor disproof. |
| ESC-057 | Every proof shown says that shadow outcomes count agent behaviour, not correctness (EVL-044), and states `n`, the interval and the source of each number. |

### 5.4 Decision math

Rules plus one Beta-Binomial estimate. No learned router, no bandit exploration on live results: with tens to hundreds of logged queries a learned multi-feature router lacks data (research 05, 3.1).

| ID | Requirement |
|---|---|
| ESC-060 | Help rate posterior: `Beta(a0 + h, b0 + g)` with `a0` = `b0` = `escalation.proof.prior` (1 `[CAL]`, uniform). Interleaving: `Beta(a0 + w_t, b0 + w_c)`. Lower bound = the `1 - level` quantile, upper bound = the `level` quantile, `level` = `escalation.proof.credible_level` (0.90 `[CAL]`; research 05, 3.3 proposes 80 to 90 %). Quantiles come from the regularized incomplete beta function, implemented directly (no new dependency). |
| ESC-061 | Every decision is a pure function of stored records and effective configuration. The same inputs give the same decision; a test replays recorded inputs and checks the outcome. |
| ESC-062 | No model is trained, fitted or updated by this file. The only fitted quantities are spec 05's percentile thresholds and spec 04's fusion weight, which their owners compute. |
| ESC-063 | Each decision writes an `eval_records` row, kind `esc_decision`: corpus, rule, inputs (demand, probe ids, proof numbers), configuration hash, outcome, and the recommendation or job it produced. |

## 6. Rules per rung

| Rung | Demand | Potential | Proof | Path | Unavailable when |
|---|---|---|---|---|---|
| T1 to T2 | 5.1, all shapes | `rerank_headroom` | On trial | Trial (`auto`) | No `rerank` model |
| T2 to T3 | 5.1, T3 shapes | `context_dependence` | Pilot | Pilot, then consent | No usable `prefix` model or provider; cloud permission `local_only` with no local `prefix` model; on `cpu` with only a local model (MOD-004) |
| T2 or T3 to T4 | 5.1, T4 shapes | `entity_structure` | On trial | Trial with notice | No `ner` model |
| T4 to T5 | 5.1, T5 shapes | `graph_structure` | Pilot | Pilot, then consent | No usable `extract` model or provider; as T3 for permission and `cpu`; T4 not settled |

| ID | Requirement |
|---|---|
| ESC-070 | A rung is considered only when the corpus is settled, not pinned, its dwell is over, no trial, pilot or open recommendation exists for it, and no decline cooldown applies (ESC-114). Rungs above T2 also need the cold start to be over (ESC-150). |
| ESC-071 | The review considers rungs from the lowest upward and acts on the lowest rung whose demand and potential hold. |
| ESC-072 | **Skipping T3** (D-012). When T3 is unavailable, declined, or its demand or potential does not hold, and the T4 rung holds from T2, the target is `T4 (custom)`: the T4 preset with `enrich.context_prefix` off. The skipped rung's free switch (`query.iterative`, LLM-free with bridge terms, TIR-130) is turned on with T4. The recommendation or notice names the skipped rung and why. |
| ESC-073 | **Skipping T2** happens only when no `rerank` model exists: higher targets are then `T<n> (custom)` with `rerank.enabled` off, and the analysis names the missing role and its setup step (spec 09). T4 is never skipped on the way to T5, because the T5 probe reads the built T4 graph. |
| ESC-074 | A rung that is unavailable is reported with its reason (`role_missing`, `cloud_local_only`, `no_workable_local_model`, `cold_start`, `no_history`, `declined`, `pinned`, `mode`) and never produces a recommendation. |
| ESC-075 | **Fusion** (TIR-073). After spec 04's `fusion_calibrate` records a valid calibration, the review starts `eval_run(kind = configs)` comparing `retrieve.fusion` `convex` with `rrf` on the golden set. On label `better` it sets `convex` in mode `auto` (a `free` change, audit `detail.change = fusion`, notice `ESC_FUSION_CHANGED`), or recommends it in `advisory`. It sets `rrf` back when a later comparison labels `convex` `worse`. Spec 04 falls back to `rrf` on its own when the calibration lapses (TIR-073). |

## 7. Trials (cheap tiers)

| ID | Requirement |
|---|---|
| ESC-080 | **Start.** In mode `auto`, when the T2 or T4 rung holds: write `phase = on_trial`, the target tier and switches (asset switches `lazy`, D-022), `previous`, and a `trial` record (`target`, `started_at`, `queries_at_start`, `switches_turned_on`, `job_ids`, `evaluations`, `outcome`), in one settings transaction (ESC-003). |
| ESC-081 | A T4 trial calls `request_consent(operation = graph_update, cost_class = cpu-heavy, origin = escalation, mode = lazy, estimate)` before its build is enqueued. The answer `approved_told` starts it; the result carries notice `ESC_TIER_TRIAL_STARTED` with the estimate (TIR-151) and the hint that `job_cancel` with `pause` defers it (OPS-035). |
| ESC-082 | **Evaluation.** At each review the trial's proof (5.3) is computed over queries since `started_at`, counting only queries on which the tier's asset coverage was at least `escalation.trial.min_coverage` (0.8 `[CAL]`), read from `build_progress`. |
| ESC-083 | **Outcome.** `proven` at the promote bar: `settled` (notice `ESC_TIER_SETTLED`). `disproven` after dwell: demote to `previous` (notice `ESC_TIER_DEMOTED`, assets kept). After `escalation.trial.max_days` (30 `[CAL]`) with neither: `settled` with `unproven = true`, and section 11 keeps watching. |
| ESC-084 | A trial changes what live queries return. This is acceptable only because the tier is cheap and its candidates are fused with lower-tier results (MST-012). A trial never starts for a costly tier. |

## 8. Pilots (costly tiers)

A pilot builds the costly asset only for the sources queries keep hitting, to measure benefit before a full build (master glossary).

**Selecting the sources.**

1. Read `source_hits(corpus, since = now - escalation.demand.window_days)`.
2. Keep sources hit by at least `escalation.pilot.min_hits` (3 `[CAL]`) distinct live queries, ordering first by hits from weak queries of the target's shapes, then by all hits.
3. Add sources in that order while the chunk total stays within `escalation.pilot.max_chunks` (2,000 `[CAL]`, the size of spec 14's `prefix` test collection) and `escalation.pilot.max_share` (0.20 `[CAL]`) of the corpus's indexed chunks, and the expected cost within `escalation.pilot.max_usd` (2.00 `[CAL]`).
4. If fewer than `escalation.pilot.min_sources` (5 `[CAL]`) sources qualify, no pilot is proposed; the analysis says the queries are too spread out.

At the default caps a T3 pilot of 2,000 chunks costs about $0.55 synchronous on Haiku 5.5 with a cached document prefix `[LIT]` (research 03, 7.3; derived), and a T5 pilot about $0.58 at 900 input and 400 output tokens per chunk (TIR-202; derived).

| ID | Requirement |
|---|---|
| ESC-090 | A pilot is proposed as a recommendation of kind `pilot` (section 10) with the selected sources, their chunk count, the pilot estimate, and the full-build estimate. It starts only on consent. |
| ESC-091 | On consent the pilot calls `build_subset(corpus, switch, source_ids, budget)` (TIR-271) for each asset switch of the target, with `budget` = the approved estimate, and sets `phase = in_pilot`. The corpus's tier and switches do not change; `lazy_promotion` does not extend the pilot (open point 3). |
| ESC-092 | **Measured.** (a) A paired comparison: `eval_run(kind = tiers, configurations = [target, comparator])` on golden and mined queries whose gold sources are in the pilot set, plus template-drafted queries from those sources (free, EVL-070) when fewer than `evaluation.stats.min_queries` exist; primary metric `hit@10` at document level, stated before the run (EVL-084). For T3 the comparison uses spec 14's method for the `prefix` role (a test collection of the pilot sources with and without prefixes, EVL section 8.2), with the pilot's prefixes reused. (b) A replay, as `run_query` with `origin = eval`, of the window's weak live queries of the target's shapes that hit pilot sources, under target and comparator: the share whose top 5 changed and the share whose confidence rose from `weak` or `none` to `strong`. (c) Actual spend and time per chunk against the estimate. (d) Added query latency p50 and p95. |
| ESC-093 | The pilot ends when its build finishes and the comparison has run, or after `escalation.pilot.max_days` (14 `[CAL]`). Its spend is held to OPS-033 (pause and ask again past 1.2 times the estimate). |
| ESC-094 | **Pilot report** (`eval_records`, kind `esc_pilot`): sources and chunks piloted, coverage, spend actual against estimate, time, test-set composition by origin (with `circular` and `lexical_bias` flags from spec 14), the comparison's label and numbers, the replay shares, added latency, the refined full-build estimate, break-even (section 9), and the verdict `proven` (label `better`), `not_proven` (`tie`, `not_worse`, `worse`) or `inconclusive`. |
| ESC-095 | `proven` creates a recommendation of kind `promote`. `not_proven` and `inconclusive` create none; the analysis offers: add golden queries, a larger pilot (new consent), or a manual `tier_set`. |
| ESC-096 | Pilot assets are paid artifacts and are kept whatever the verdict. They are removed only by `tier_set` with `drop_assets` (ESC-125). |

## 9. Estimate and break-even

| ID | Requirement |
|---|---|
| ESC-100 | The estimate of a tier change lists, per asset switch the target turns on, spec 04's job estimate (which calls spec 09's `estimate`): units, `time_s` low and expected, `cost_usd` low and expected, `basis`, `price_as_of`, `price_stale`. It shows **lazy** (the pilot sources plus sources hit in the demand window) and **eager** (every chunk without the asset), lazy first (D-022). |
| ESC-101 | Recurring cost: monthly refresh = chunks changed per month over the last 90 days (from spec 01's ledger events through spec 14's counts) times the per-chunk cost; added cost per query of the tier's paid query steps at depth `deep`; added latency p50 and p95 from the trial, the pilot or stage events. |
| ESC-102 | **Break-even query count.** `Q* = C_build / (g * v - c_q)`, where `C_build` is the expected lazy build cost, `g` the lower bound `L` of the pilot's paired `hit@10` difference (0 when `L <= 0`), `v` = `escalation.breakeven.value_per_success_usd` (0.02 `[CAL]`, one avoided agent re-query), and `c_q` the added cost per query (research 05, 3.3 gives the model and recommends the lower credible bound of the gain). |
| ESC-103 | Days to break even = `C_build / (rate * (g * v - c_q) - refresh_per_day)`, with `rate` the corpus's live queries per day over the demand window. When the denominator is zero or negative, the report says "does not break even at current use" and gives no number. |
| ESC-104 | Every estimate and break-even figure is shown with its basis and with the note that `v` is a user-set value, not a measurement. |

## 10. Recommendations and consent

**Recommendation record** (`eval_records`, kind `esc_recommendation`).

| Field | Meaning |
|---|---|
| `recommendation_id` | `rec_` + UUIDv7 (open point 2) |
| `kind` | `pilot`, `promote`, `demote`, `leave_t0`, `fusion` (advisory mode), `unsuppress` (advisory mode) |
| `from`, `to` | Tier labels and switches; `skipped` rungs with reasons |
| `evidence` | Demand (5.1), probe results with `ceiling_note`, proof (verdict, sources, numbers) |
| `estimate`, `break_even` | Section 9; for `pilot`, both the pilot and the full-build estimate |
| `alternatives` | For example: stay; skip the rung; lazy or eager; a larger pilot |
| `state` | `open`, `approved`, `declined`, `deferred`, `expired`, `superseded`, `applied` |
| `created_at`, `expires_at`, `consent_ref`, `approval_id` | Lifecycle |

| ID | Requirement |
|---|---|
| ESC-110 | A recommendation is created only by the review, from demand plus potential (`pilot`), demand plus potential plus proof (`promote`), proof (`demote`), or the T0 limit (`leave_t0`). A costly promotion therefore always has demand, potential, proof and consent behind it (MST-015, MST-016). |
| ESC-111 | **Where it is shown.** `escalation_notices(corpus)` returns notice `ESC_TIER_RECOMMENDED` (corpus, kind, from, to, cost range, `recommendation_id`, and how to answer), which spec 05 merges into a query's `notices` once per session (MST-083, QRY-125). `tier_status` and `tier_analyze` show it in full. `pending_recommendations` gives it to spec 13's `status` and spec 11's session hook. |
| ESC-112 | **How it is answered.** `tier_set` with `recommendation` (an id) applies it. The call goes through `request_consent` with `origin = escalation`, the operation and cost class of the jobs it enqueues, `mode` `lazy` or `eager`, and the recommendation's estimate. The elicitation screen shows OPS-031's fields plus the demand, the probe results with the ceiling wording, the proof, and the break-even. |
| ESC-113 | A standing budget never covers a tier change or a pilot (OPS-038): this file never sets `origin` to a value OPS-037 accepts. Later lazy work of an approved tier (TIR-121) falls under spec 13's rules, and the approval screen says so. |
| ESC-114 | `accept` sets `approved`, then `applied` when the settings are written and jobs enqueued. `decline` sets `declined`; the same target is not recommended again for `escalation.recommend.decline_cooldown_days` (30 `[CAL]`) unless a new pilot is proven. `cancel` sets `deferred`; the recommendation stays open. |
| ESC-115 | On a host that cannot answer (no elicitation and no per-tool approval), `request_consent` records a pending approval (OPS step 7; MST-133) and the recommendation keeps `approval_id`. It is applied when a person runs `retrellys approve <id>` (OPS-081). |
| ESC-116 | An open recommendation expires after `escalation.recommend.ttl_days` (30 `[CAL]`), or is `superseded` when a new review produces a different one for the corpus. Expiry and supersession are logged; the next review recomputes from fresh evidence. |
| ESC-117 | An approved full build enqueues the asset jobs of spec 04 with the `consent_ref`; the tier and switches are written when the jobs are enqueued, and retrievers use the built part as it grows (TIR-152, TIR-057). |

## 11. De-escalation

| ID | Requirement |
|---|---|
| ESC-120 | **Suppression** (a tier that stops contributing stops firing). For each query-time switch above T1 (`query.multi_phrasing`, `query.iterative`, `graph.walk`, `query.community_pass`, `query.global_search`, `query.follow_ups`), the review reads its firing count and marginal contribution from `contribution_counts` and `tier_contribution` (EVL-045). When it fired on at least `escalation.suppress.min_firings` (100 `[CAL]`) queries and the Wilson upper bound of its marginal contribution is below `escalation.suppress.max_marginal` (0.02 `[CAL]`; research 05, 3.3 proposes 2 to 5 %), it is added to `suppressed`: spec 05 stops running it, its index stays, and notice `ESC_STEP_SUPPRESSED` is raised. |
| ESC-121 | **Iterative retrieval** (TIR-131) is measured per corpus by ESC-120 and reported separately in the analysis, by shape. |
| ESC-122 | A suppressed switch is retested every `escalation.suppress.retest_days` (30 `[CAL]`) and when the chunk count changes by more than 20 % `[CAL]`: `eval_run(kind = configs)` with the switch on and off on the golden set. Label `better` removes it from `suppressed`. With too few golden queries it is lifted for one window of `escalation.suppress.min_firings` firings and judged again. |
| ESC-123 | **Cheap tiers** (T2, T4, and switches turned on with them) are demoted automatically in mode `auto` when their proof is `disproven` and the dwell is over (section 3.2). |
| ESC-124 | **Costly tiers** (T3, T5) are never demoted automatically. When `disproven`, their query-time switches are suppressed under ESC-120 and a recommendation of kind `demote` states what demotion changes (prefixes leave index text and a re-embed job runs, TIR-124) and what is kept. |
| ESC-125 | **Removing an index** happens only on request: `tier_set` with `drop_assets = true`. Before dropping an asset holding paid artifacts it calls `request_auto_snapshot(corpus, before_drop_asset)` (spec 13, section 10), then `drop_asset(corpus, switch)` (TIR-274) per asset, and writes `asset.drop`. |

## 12. Escalation modes and pinning

| Behaviour | `auto` (default) | `advisory` | `manual` |
|---|---|---|---|
| Reviews, measurements, probes | Yes | Yes | Measurements only; probes on request |
| Cheap promotion (trial) | Automatic | Recommendation | None |
| Costly pilot and promotion | Recommendation | Recommendation | None |
| Cheap demotion, suppression, fusion | Automatic | Recommendation | None |
| Notices | Yes | Yes | None |
| `tier_set`, `tier_analyze` | Available | Available | Available |

| ID | Requirement |
|---|---|
| ESC-130 | `escalation.mode` is a corpus setting written by `corpus_configure` (spec 07, section 5). `manual` keeps logging and measurement so that a later switch to `auto` has history. |
| ESC-131 | A changed mode applies at the next review. On a switch to `manual` or `advisory`, a running trial is settled at its tier with `unproven` noted, and a running pilot completes and reports; in `manual` it creates no recommendation. |
| ESC-132 | **Pin.** `tiers.pin` holds a tier label or nothing. A pinned corpus gets no automatic change of tier, switches, suppression or fusion, and no recommendation except `leave_t0`. Measurement and `tier_analyze` continue. |
| ESC-133 | Pinning while on trial settles the trial tier; pinning while in pilot cancels the pilot's queued jobs and stops a running one at its next checkpoint (OPS-015); built assets stay. |
| ESC-134 | `tier_set` on a pinned corpus is refused with `ESC_TIER_PINNED` unless `repin = true`, which moves the pin to the new tier. |

## 13. Re-validating weak-result signals

Spec 14 computes `SignalValidation` (EVL section 7); spec 05 uses a signal only once it is validated (QRY-075). This file schedules the validation and decides whether a signal is kept.

| ID | Requirement |
|---|---|
| ESC-140 | **Schedule.** The review starts `eval_run(kind = signals)` (free) for a corpus when: the cold start has just ended; a record is `stale` (EVL-112); `escalation.signals.revalidate_days` (30 `[CAL]`) have passed since the last run; or the golden set has grown by 20 `[CAL]` active queries. Feedback and implicit validations are recomputed from the log at each review, without a run (EVL-113). |
| ESC-141 | **Decision.** `signal_trust(corpus, signal)` returns: `validated` when the newest non-stale record from `golden` labels, else from `feedback` labels, has `validated = true`; `false` when that record has `validated = false`; `stale` when the newest record is stale; `null` when none exists or all say `insufficient_data`. `golden` outranks `feedback`. An `implicit`-label record alone never yields `validated` or `false` (EVL-034). |
| ESC-142 | A signal held `false` is retested on the same schedule and returns to use when a later record says `validated`. Each change of trust writes an `esc_decision` row and notice `ESC_SIGNAL_SUPPRESSED` or `ESC_SIGNAL_RESTORED` once per session. |
| ESC-143 | Signals with `signal_trust = false` are left out of demand (5.1). |

## 14. Cold start and missing history

| ID | Requirement |
|---|---|
| ESC-150 | **Cold start** (D-036). Until the corpus has `query.signals.cold_start_queries` (100 `[LIT]`, D-036; research 05, 6.3) live queries (spec 14 `live_query_count`), `history_state = cold`: demand uses spec 05's fixed cold rules; no rung above T2 is considered; percentile-based decisions are not made. |
| ESC-151 | A T2 trial may start during the cold start once at least `escalation.cold_start.t2_min_queries` (30 `[CAL]`) live queries exist and the T2 rung holds. Research 05 (3.3) proposes no tier above T2 before about 50 queries and allows T2 earlier. |
| ESC-152 | **Query log off** (EVL-007). With `evaluation.log.enabled = false`, `history_state = no_log`: no demand, no shadow evidence, no feedback or implicit signal validation and no source hits exist, so no automatic change and no recommendation is made except `leave_t0`. The tier stays. `tier_analyze` runs probes and golden comparisons, and states that demand cannot be measured. `tier_set` stays available. `tier_status` carries notice `ESC_NO_HISTORY`. |
| ESC-153 | A corpus imported with log rows of `origin = imported` (EVL-005) starts cold: imported rows never count toward the cold-start count or demand. |

## 15. The analysis report

`tier_analyze` produces it; it is stored as `eval_records` kind `esc_analysis` and as JSON and Markdown at `<corpus dir>/evals/esc_<UUIDv7>.json` and `.md`.

| Section | Content |
|---|---|
| State | Tier, label, switches, suppressed, phase, pin, mode, `history_state` with live-query count against the cold-start count, dwell remaining |
| Demand | Per target: 5.1 figures with intervals and per-shape counts |
| Potential | Every probe result with bars, `meets_bar`, staleness and the ceiling wording |
| Contribution | Current tier against its comparator: `tier_contribution` (shadow, golden, interleaving) with posteriors; per query-time switch: firing rate and marginal contribution, iterative retrieval by shape (TIR-131) |
| Graph | The latest diagnostics and degenerate flags (TIR-190, TIR-191), as measurements |
| Signals | Each `SignalValidation` with `signal_trust`, next scheduled run |
| Options | Per rung: available or the reason not; estimate (lazy and eager), break-even; skipped rungs |
| Recommendation | The open one, or why none |
| History | Tier changes, trials, pilots and recommendations with dates and outcomes |
| T0 | `t0_eligible` and corpus tokens |

| ID | Requirement |
|---|---|
| ESC-160 | The report makes no model call and no paid call. A refresh that runs probes or golden comparisons is a job (D-026); the tool returns the latest stored report at once with the `job_id` of the refresh. |
| ESC-161 | Every number has its `n` and interval where one exists; every probe has the ceiling wording; every golden figure carries spec 14's warnings (`circular`, `lexical_bias`, `EVL_UNDERPOWERED`). |
| ESC-162 | The report is never overwritten; reports follow EVL-156 retention and are not exported by default. |

## 16. The review job and logging

| ID | Requirement |
|---|---|
| ESC-170 | `escalation_review` (`free`) runs per corpus in the lease holder at background priority, every `escalation.review.interval_hours` (24 `[CAL]`) and after every `escalation.review.every_queries` (100 `[CAL]`) new live queries. Steps: update `history_state`; signal schedule (13); trial or pilot evaluation (7, 8); suppression and demotion (11); fusion (ESC-075); T0 limit (ESC-021); rungs (6); expire recommendations. |
| ESC-171 | A review that fails is logged at error and retried at the next interval; it never changes state partly: each decision is applied in its own settings transaction. |
| ESC-172 | Each review emits one MST-110 event (stage `escalation_review`, corpus, tier, outcome, latency, reason code) and its `esc_decision` rows. No query text is written by this file. |

## 17. Tools

All four are in the `admin` toolset (master section 11). Spec 10 writes schemas. Errors carry `code`, `message`, `retryable`, `hint` (MST-100). Access: reads need `see`; writes need `write_settings` (spec 07, section 13).

**`tier_status`** (no approval). Inputs: `corpus` (optional; default every visible corpus), `detail` (`brief`, `full`). Output per corpus: label, effective switches, `suppressed`, phase, pin, mode, `history_state` and live-query count, dwell remaining, the open recommendation (summary), trial or pilot progress (`build_progress`), `next_review_at`; `full` adds the latest decision rows. Errors: `COR_CORPUS_NOT_FOUND`.

**`tier_analyze`** (no approval). Inputs: `corpus`; `refresh` (`none` default, `probes`, `all`); `targets` (tiers, default all above the current); `estimate_only` (return only the `Options` section of the report). Output: the report (section 15) and, for a refresh, `job_id`. A probe whose role has no model is reported in the report as `unavailable`, not as an error (MST-102). Errors: `COR_CORPUS_NOT_FOUND`.

**`tier_set`** (approval each call). Inputs: `corpus`; `tier` (`T0` to `T5`) or `switches` (map of master 6.2 names), or `recommendation` (id); `pilot` (bool: build a pilot of the target only); `eager` (bool, default false); `drop_assets` (bool, default false); `repin` (bool); `dry_run` (bool: return what would change and the estimate). Output: old and new label and switches, jobs enqueued with estimates, `consent_ref` or `approval_id`, notices. Errors: `COR_CORPUS_NOT_FOUND`, `COR_CORPUS_READ_ONLY`, `ESC_TIER_PINNED`, `ESC_TIER_INVALID` (unknown tier or switch name or value, or one the installed version does not offer, ESC-184), `ESC_RECOMMENDATION_NOT_FOUND`, `ESC_RECOMMENDATION_CLOSED`, `ESC_ROLE_UNAVAILABLE` (the target needs a role with no model; hint names the setup step), `ESC_T0_TOO_LARGE` (setting T0 on a corpus over the limit; allowed with `force`, which keeps the TIR-041 notice), `OPS_CONSENT_DECLINED`, `OPS_BUDGET_EXCEEDED`, the spec 15 cloud-permission error.

**`tier_pin`** (no approval). Inputs: `corpus`, `action` (`pin`, `unpin`), `tier` (optional, default the current tier; a different tier is refused with `ESC_PIN_NOT_CURRENT`, use `tier_set` with `repin`). Output: the state. Errors: `COR_CORPUS_NOT_FOUND`, `COR_CORPUS_READ_ONLY`, `ESC_PIN_NOT_CURRENT`.

| ID | Requirement |
|---|---|
| ESC-180 | `tier_set` writes `tiers.tier` and `tiers.switches.*` (spec 07, section 5); `tier_pin` writes `tiers.pin`. No other tool writes them (COR-060). |
| ESC-181 | A manual `tier_set` is the user's explicit choice (D-010: manual escalation always available). It needs no demand, potential or proof, and is never refused for lack of evidence; its consent follows ESC-112 for the jobs it enqueues. It ends any trial or pilot, closes the open recommendation as `superseded`, and starts a dwell. |
| ESC-182 | `tier_set` with `dry_run` enqueues nothing, writes nothing, and needs no approval beyond the tool's own. |
| ESC-183 | Notice codes (MST-201), each once per session: `ESC_TIER_RECOMMENDED`, `ESC_TIER_TRIAL_STARTED`, `ESC_TIER_SETTLED`, `ESC_TIER_DEMOTED`, `ESC_STEP_SUPPRESSED`, `ESC_SIGNAL_SUPPRESSED`, `ESC_SIGNAL_RESTORED`, `ESC_FUSION_CHANGED`, `ESC_NO_HISTORY`. Error codes: those of this section. |
| ESC-184 | A build offers the tiers and switches whose milestone it includes (spec 16). `tier_set`, with or without `dry_run`, that names a tier or switch the installed version does not offer is refused with `ESC_TIER_INVALID`, and the message says so. No recommendation targets such a tier. |

## 18. Thresholds

Every threshold of this file. `[LIT]` cites its source; `[CAL]` is a starting value to calibrate per corpus.

| Threshold | Value | Label | Where |
|---|---|---|---|
| Cold-start live queries (spec 05's key) | 100 | `[LIT]` D-036; research 05, 6.3 | ESC-150 |
| Live queries before a cold T2 trial | 30 | `[CAL]` | ESC-151 |
| Dwell: days or live queries, first reached | 14, 100 | `[CAL]` research 05, 3.3 proposal | ESC-011 |
| Demand window: queries, days | 100, 30 | `[CAL]` research 05, 3.3 | ESC-030 |
| Demand: shape share, weak share, weak count | 0.15, 0.25, 10 | `[CAL]` (shape share: research 05, 3.3 proposes 15 to 20 %) | ESC-032 |
| Probe sample, per-source cap, pseudo-query terms | 200, 5, 5 | `[CAL]` research 05, 2.2 | 5.2 |
| Probe staleness: chunk change, age | 20 %, 90 days | `[CAL]` | 5.2 step 6 |
| Probe job turns `cpu-heavy` above | 5 min | `[CAL]` master 6.3 | ESC-040 |
| Rerank pool time on `cpu` | 1.1 s per 20 pairs | `[LIT]` research 03, 5.2 | ESC-040 |
| T2 headroom | 0.15 | `[CAL]` | 5.2 |
| T3 dependent share | 0.20 | `[CAL]` | 5.2 |
| T4 entities per chunk, cross-doc share, degree-3 share, stability | 0.5, 0.10, 0.05, 0.5 | `[CAL]` (no published threshold, research 05, 2.1) | 5.2 |
| T5 stability | 0.5 | `[CAL]` | 5.2 |
| Shadow informative minimum (spec 14's key) | 30 | `[CAL]` research 05, 3.3 | ESC-051 |
| Beta prior `a0`, `b0` | 1, 1 | `[CAL]` | ESC-060 |
| Credible level | 0.90 | `[CAL]` research 05, 3.3 proposes 80 to 90 % | ESC-060 |
| Promote bar on help rate (lower bound) | 0.10 | `[CAL]` | ESC-055 |
| Demote bar on help rate (upper bound) | 0.05 | `[CAL]` | ESC-055 |
| Interleaving bar on win rate | 0.5 | `[LIT]` null of the sign test, research 05, 3.2 | ESC-055 |
| Trial coverage; trial maximum | 0.8; 30 days | `[CAL]` | ESC-082, ESC-083 |
| Pilot: min hits, min sources, max chunks, max share, max USD, max days | 3, 5, 2,000, 0.20, 2.00, 14 | `[CAL]` | Section 8 |
| Pilot cost of 2,000 chunks (T3, Haiku 5.5, cached) | about $0.55 | `[LIT]` research 03, 7.3 (derived) | Section 8 |
| Value per success | $0.02 | `[CAL]` | ESC-102 |
| Suppression: min firings, marginal ceiling | 100, 0.02 | `[CAL]` research 05, 3.3 proposes 2 to 5 % over 100 firings | ESC-120 |
| Suppression retest: days, chunk change | 30, 20 % | `[CAL]` | ESC-122 |
| Recommendation lifetime; decline cooldown | 30, 30 days | `[CAL]` | ESC-114, ESC-116 |
| Signal revalidation: days, new golden queries | 30, 20 | `[CAL]` | ESC-140 |
| Review: hours, new live queries | 24, 100 | `[CAL]` | ESC-170 |

## 19. Configuration keys

Under `escalation` (master section 10) unless stated. All may be set per corpus (spec 07, section 5). Spec 12 compiles them.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `escalation.mode` | enum | `auto` | Section 12. |
| `escalation.cold_start.t2_min_queries` | int | 30 | ESC-151. |
| `escalation.dwell.min_days`, `.min_queries` | int | 14, 100 | ESC-011. |
| `escalation.demand.window_queries`, `.window_days` | int | 100, 30 | ESC-030. |
| `escalation.demand.min_shape_share`, `.min_weak_share` | float | 0.15, 0.25 | ESC-032. |
| `escalation.demand.min_weak_queries` | int | 10 | ESC-032. |
| `escalation.demand.shapes` | table | 5.1 | Shapes per target tier. |
| `escalation.probe.sample_chunks`, `.per_source_max`, `.pseudo_terms` | int | 200, 5, 5 | 5.2. |
| `escalation.probe.max_age_days`, `.stale_change_pct` | int | 90, 20 | 5.2 step 6. |
| `escalation.probe.bars` | table | 5.2 values | Probe bars per target. |
| `escalation.proof.prior` | float | 1.0 | ESC-060. |
| `escalation.proof.credible_level` | float | 0.90 | ESC-060. |
| `escalation.proof.promote_min_help`, `.demote_max_help` | float | 0.10, 0.05 | ESC-055. |
| `escalation.trial.min_coverage`, `.max_days` | float, int | 0.8, 30 | Section 7. |
| `escalation.pilot.min_hits`, `.min_sources`, `.max_chunks` | int | 3, 5, 2000 | Section 8. |
| `escalation.pilot.max_share`, `.max_usd` | float | 0.20, 2.00 | Section 8. |
| `escalation.pilot.max_days` | int | 14 | ESC-093. |
| `escalation.breakeven.value_per_success_usd` | float | 0.02 | ESC-102. |
| `escalation.suppress.min_firings`, `.retest_days`, `.retest_change_pct` | int | 100, 30, 20 | ESC-120, ESC-122. |
| `escalation.suppress.max_marginal` | float | 0.02 | ESC-120. |
| `escalation.recommend.ttl_days`, `.decline_cooldown_days` | int | 30, 30 | ESC-114, ESC-116. |
| `escalation.signals.revalidate_days`, `.revalidate_new_golden` | int | 30, 20 | ESC-140. |
| `escalation.review.interval_hours`, `.every_queries` | int | 24, 100 | ESC-170. |

Keys owned elsewhere and read here: `tiers.tier`, `tiers.switches.*` (04, written here), `tiers.pin` (07 inventory, owned here), `query.signals.cold_start_queries` (05), `evaluation.shadow.*`, `evaluation.stats.*`, `evaluation.log.enabled` (14), `budgets.*` (13).

## 20. Milestones (D-041)

| Milestone | Delivers | Why then |
|---|---|---|
| M2 | `tier_status` (basic) and `tier_set` for T0 to T2 without recommendations | T2 arrives in M2 and spec 07 lets only `tier_set` write `tiers.tier` |
| M3 | The engine: state record and transitions, demand, the `rerank_headroom` probe, proof and decision math, T2 trials, cheap demotion, suppression, modes and pin, `comparator`, `tier_state`, `signal_trust`, `escalation_notices`, signal schedule, fusion (ESC-075), `leave_t0`, recommendations with consent for `free` and `cpu-heavy` changes and their time estimates (the units and `time_s` of ESC-100), the review job, `tier_analyze`, `tier_pin` | D-041: the escalation engine. Spec 14 delivers shadow, `tier_contribution` and `SignalValidation` in M3 |
| M4 | `context_dependence` probe, pilots, paid and delegated consent, estimates in money (the cost fields of ESC-100; ESC-101 to ESC-104), break-even, costly demotion recommendations, `drop_assets` with the snapshot | T3 and spec 13's paid consent and ledger arrive in M4 |
| M5 | `entity_structure` probe, T4 trials with notice, graph diagnostics in the report, rung skipping to `T4 (custom)` | T4 arrives in M5 |
| M6 | `graph_structure` probe and T5 pilots | T5 arrives in M6 |

## 21. Needs from other specs, and how they are met

| Need | From | Met by |
|---|---|---|
| Name the tier and comparator per corpus; consume `tier_contribution`; read EVL-096 labels without restating them | Spec 14, 1.1 and 4.4 | ESC-050, ESC-051, ESC-052, ESC-055 |
| Read `SignalValidation` including `stale`; schedule re-validation; decide whether a signal is kept | Spec 14, section 7 | ESC-140 to ESC-143 |
| Behaviour with the query log off | EVL-007 | ESC-152 |
| Signal schedule and decision; what the cold start means for tier decisions | Spec 05 (QRY-075) | ESC-140, ESC-141, ESC-150, ESC-151; `signal_trust` |
| `tier_state`, `signal_trust`, `escalation_notices` | Spec 05, section 20 | ESC-002, ESC-141, ESC-111 |
| Use spec 04's hooks only; graph diagnostics as measurements; act on the T0 limit | Spec 04, section 11; TIR-041, TIR-190 to TIR-192 | Section 2; ESC-045, ESC-091, ESC-120, ESC-125, ESC-021 |
| Who sets `retrieve.fusion` to `convex`, and when | TIR-073 | ESC-075 |
| Contribution of iterative retrieval measured per corpus | TIR-131 | ESC-120, ESC-121 |
| Tier builds through `request_consent` with origin `escalation`; standing budgets never cover a tier change; unanswerable recommendation becomes a pending approval | Spec 13, section 4 | ESC-081, ESC-112, ESC-113, ESC-115 |
| Audit event per tier change; snapshot before a risky drop | Spec 13, sections 7 and 10 | ESC-004, ESC-125 |
| Tier, switches, mode and pin are corpus settings; `tier_set` and `tier_pin` write them | Spec 07, section 5 | ESC-003, ESC-130, ESC-180 |
| Route to each tier | Master 6.1 | Section 4, ESC-020 to ESC-022 |
| Pending recommendation in a query's notices once per session | MST-083 | ESC-111 |

## Open points

1. **Where the escalation records live.** Settled: spec 02's `eval_records` accepts the kinds `esc_state`, `esc_probe`, `esc_decision`, `esc_recommendation`, `esc_pilot` and `esc_analysis`, named by this file.
2. **Recommendation identifier.** Settled: `rec_` + UUIDv7 is in the master spec's identifier table.
3. **Pilot builds while the switch is off.** Settled by TIR-271: what a pilot built is used by evaluation runs and test-collection comparisons, not by live queries, while the switch is off; it is kept when the switch is turned on; `lazy_promotion` never extends a pilot.
4. **Comparators for tiers that change the index.** Settled as far as the specs go: spec 14 runs the `prefix` test on pilot sources and reuses built prefixes (EVL-128), and spec 04 leaves LLM-extracted entities and relation edges out of a walk run with `graph.llm_extraction` off (TIR-221). Live shadow comparison stays limited for T3, because the live index keeps no text without prefixes.
5. **Fusion comparison on the calibration set.** Settled: `fusion_calibrate` calibrates on half the labelled queries and reports both methods on the other half (TIR-072), which is what ESC-075 compares.
6. **"Overrides in either direction" (D-010).** Master 8.4 offers `auto`, `advisory` and `manual`, all as automatic or less. The more-automatic direction is read here as the standing budget for lazy work after a tier is approved (spec 13) and the manual `tier_set`. If the owner wants a mode that promotes costly tiers without asking, it needs a new decision, since OPS-038 forbids it.
7. **Signals at T1.** Settled: spec 05 exposes its firing rule as `would_fire`, callable on logged values (QRY-073).
8. **Spec 14 interfaces not yet named there.** Settled: `tier_contribution` returns the counts `n_higher_helped` and `n_no_gain`; `live_query_count` and `signal_history` are defined (EVL-047); `eval_run` accepts a `sources` filter (EVL-128).
9. **`tier_set` in M2.** Settled: spec 16 places `tier_set` and a basic `tier_status` in M2 with T2, ahead of the engine in M3, and ESC-184 says what `tier_set` does for a tier the installed version does not offer.
10. **Unmeasured values.** Every bar, window, prior and cap here is a starting value: research 05 (6.3) says no end-to-end validation of this kind of decision exists. The probes' cost on large corpora and the time of a T4 trial build beyond the derived NER figure (TIR-151) are unmeasured.
11. **Recommendations in `status`.** Settled for spec 13: `status` lists pending recommendations (OPS-224). Spec 11's session hook must show them.
