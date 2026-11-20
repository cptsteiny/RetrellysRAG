# 08 - Conflict resolution

| | |
|---|---|
| Status | in review |
| Last changed | 2026-11-20 |
| Implements decisions | D-013, D-014, D-015 (trust tier half), D-021, D-032 and D-034 (conflict-related parts); observes D-010, D-017, D-018, D-039, D-040; D-081 |
| Requirement prefix | `CFL` |
| Depends on | 00 (master), 01 (data model: dates, hashes), 02 (storage), 03 (ingestion: authority and scope hints), 05 (query pipeline), 07 (subscriptions), 09 (models: `nli`, `judge`, catalog), 11 (CLI approval), 13 (audit, budgets, export), 14 (query log), 15 (envelope, privacy) |

## 1. Purpose

When two retrieved passages disagree, the calling agent needs to know that they disagree, which one to lean on, and why. This subsystem finds disagreements in the top evidence of a query, classifies them, applies a fixed cascade of deterministic policies, and reports the outcome in the evidence package. It runs outside any LLM unless the user opts in (MST-017). In the default mode losing claims stay in the package, labelled with why they lost. When the system is unsure it shows everything and picks nothing.

Research basis: newest-wins is right for one conflict type only; knowing the type helps, but the best automatic type predictor reached 65.3%; LLMs over-weight recency and ignore reliability labels (research 02, sections 1, 2, 4.1, 4.2). Hence: classify, act only above a confidence threshold, resolve in code, keep the losers visible.

Vocabularies used here (conflict type, trust tier, resolution, `as_of`, notice shape, scope qualifier and `scope_hints`) are defined in master section 8.4 and are not redefined. Out of scope: provenance and date extraction (spec 01), retrieval weight and ranking (spec 05), subscriptions (spec 07), answer synthesis (spec 05), any claim graph.

### 1.1 Interfaces and dependencies

| With | Interface |
|---|---|
| Spec 05 (calls this spec) | `analyze(items, context)`. `items`: the evidence items about to be returned (chunk ids, ranks, corpus, subscription trust tier). `context`: `query_id`, query text, `resolution`, `as_of`, per-call `conflicts.detection`, consent state, and the query's remaining `Budget` (the judge spends from the per-query ceiling through `authorize_query_spend` and reports each spend back, QRY-045). Returns conflict records, a per-item `conflicts` list, the duplicate groups of 3.1 (spec 05 collapses copies with them, QRY-123) and notices. Spec 05 also calls `choose_document_date` (CFL-102) for `doc_date` and for `as_of` version selection (DAT-078, QRY-054). |
| Spec 01 | Supplies chunk `text_sha256`, source versions, `authority_class` (on the source), and every date candidate with `kind`, `value` and a `confidence` from 0 to 1. This spec depends on that 0 to 1 scale; spec 03 owns how extractors set it. |
| Spec 03 | Populates `scope_hints` (MST-202). Calls this spec's authority-rule evaluator (section 8) in its metadata step. |
| Spec 02 | Stores user-scoped rulings in the user-level registry, corpus-scoped rulings in the corpus database, conflict observations and pair verdicts in the corpus database (single-corpus) or the registry (cross-corpus). |
| Spec 09 | Supplies the `nli` and `judge` roles, the setup timing run, consent and privacy checks, host-delegated work items, and a model catalog that records a training-data note per model (this spec does not define that field). |
| Spec 11 | Provides `retrellys approve <id>` (MST-133). |
| Spec 13 | Audit trail, spend budgets, export and import of corpus rulings. |

## 2. The pipeline

Five stages run after retrieval, fusion and reranking, on the top evidence only.

| ID | Requirement |
|---|---|
| CFL-001 | The pipeline runs once per query on the items spec 05 is about to return, limited to the first `conflicts.top_n` (12 `[CAL]`, so a first page's `result_size` plus slack is covered; D-081). On a continued query (cursor), spec 05 passes the new page's items with the earlier ones, and a conflict is reported on the page where its last member appears. |
| CFL-002 | No stage calls an LLM unless `conflicts.detection` is `llm` with consent (4.3) or `conflicts.adjudication` is on. |
| CFL-003 | The pipeline never removes an evidence item and never changes ranks, with two exceptions. A near-duplicate copy is listed under its representative and is not an item of its own (CFL-011, CFL-012; spec 05 does the collapse, QRY-123). And `resolution = strict` withholds losing claims from the ranked list (section 10). |
| CFL-004 | Each stage emits one telemetry event (MST-110) named `conflict.normalize`, `conflict.detect`, `conflict.classify`, `conflict.resolve`, `conflict.report`, with level, pair counts, outcome and reason code. |
| CFL-005 | At level `free` with 10 items the whole pipeline adds under 100 ms at p95 on the reference CPU `[CAL]`. |
| CFL-006 | Until milestone M2 ships, the package carries `conflicts: []` and no item carries conflict labels. |

**Stage 1, normalize.** (1) Build one claim per item (12.1). (2) Mark claims from kept history (D-017) with role `historical`; they are never preferred unless `as_of` selects them. (3) Collapse near-duplicates (3.1). (4) Attach scope qualifiers (3.2). (5) Choose each claim's effective date (section 7); look up authority class and trust tier.

**Stage 2, detect.** (1) Select candidate pairs, capped at `conflicts.pair_cap` (4.2). (2) Apply the free rules (4.1). (3) At level `local` or higher with a usable `nli` model, score pairs (4.2). (4) At level `llm` with consent, send flagged and uncertain groups to the judge (4.3). (5) Merge pair verdicts into conflicts as connected components of pairs whose verdict is `contradiction` or `supersession`; pairs in agreement are kept as corroboration.

**Stage 3, classify.** (1) Run the type rules in order (5.1); the first match names the type. A conflict with more than two members is typed pair by pair (CFL-063). (2) If the judge returned a type with confidence at least the rule's, use the judge's (CFL-061). (3) Record `type`, `type_confidence`, `candidate_type`. (4) If `type_confidence` is below `conflicts.min_confidence`, set `type` to `unresolved` and keep the original in `candidate_type` (10.2).

**Stage 4, resolve.** (1) Read `resolution` (section 10); for `show_all` skip to step 5. (2) Take the policies enabled for the type (6.3), in cascade order. (3) Run each on the surviving members; it decides, narrows or abstains (6.1). (4) Stop at the first policy that leaves one survivor or returns `split` (CFL-071); if several remain, apply the tie-breaker (6.4) or set no preferred claim. (5) Give each member a role and loss reason; write the trace.

**Stage 5, report.** Build the conflict records (section 11), label items with `K` labels, persist the observation (12.2), add notices.

## 3. Normalization

### 3.1 Near-duplicate collapse

| ID | Requirement |
|---|---|
| CFL-010 | Two claims are duplicates when their normalized text (lowercase, collapsed whitespace, punctuation stripped) is identical, or the Jaccard overlap of their 5-word shingles (5 `[CAL]`) is at least `conflicts.duplicate_jaccard` (0.85 `[CAL]`), or one's shingles are contained in the other's at least `conflicts.duplicate_containment` (0.90 `[CAL]`). The check runs across corpora. |
| CFL-011 | Duplicates form a group. The representative is the member with the highest authority rank, then the earliest confident effective date, then the best retrieval rank. Only the representative takes part in pair selection. |
| CFL-012 | A group counts as one source for corroboration (6.2). Every copy stays listed: its address appears in the representative's `copies` and in `members_detail`. |
| CFL-013 | Collapse never merges claims from the same source version or with different scope qualifiers. |

### 3.2 Scope qualifiers

A scope qualifier says where a claim is true, so that a version 1 statement and a version 2 statement are not reported as a conflict (research 02, section 2, type C2). Keys are `conflicts.scope_keys`: `project`, `product`, `version`, `as_of` (a claim's validity date, distinct from the document date), `environment`, `platform`, `jurisdiction`; users may add labels (MST-202).

| ID | Requirement |
|---|---|
| CFL-015 | Qualifiers are obtained without an LLM, in this order of confidence: (1) the source version's `scope_hints` from spec 03 (ING-181: document metadata, path rules, version-control tag), 0.9; (2) the chunk's heading path, 0.8; (3) regex and word-list matches over the text of top-evidence items only (versions, "as of <date>", production/staging, operating systems), 0.6; (4) `conflicts.scope_defaults`, 0.5. The four confidences are `[CAL]` and are set by `conflicts.scope_origin_confidence`. |
| CFL-016 | Each qualifier of a claim is held as value, origin and confidence. The origins are `metadata`, `path` and `vcs` (the three that spec 03 records on `scope_hints`, ING-181), `heading`, `text` and `default`. Origin `query` exists only on qualifiers of the query context (CFL-017). |
| CFL-017 | A qualifier the query states (for example a version number) enters the query context with origin `query`. It is used by the scope-split policy and never attached to claims. |
| CFL-018 | Two claims differ in scope when at least one key is present on both with confidence at least `conflicts.scope_min_confidence` (0.6 `[CAL]`) and the values are incompatible. Versions are compatible when one is a prefix of the other (`1.4`, `1.4.2`). A key missing on one side is not a difference; the trace records `scope_unknown`. |
| CFL-019 | Qualifier extraction is a pure function of its inputs and calls no model. The work is divided, not repeated: spec 03 extracts the document-level qualifiers at ingestion and stores them as `scope_hints` (ING-181); the pipeline reads those and adds the heading, text and default qualifiers at query time (CFL-015). No qualifier is computed in both places. |

## 4. Detection

`conflicts.detection` (master section 6.2) has three levels: default `free` at T0 and T1, `local` from T2 (D-014); a caller may override it per call (10.1). Version supersession and near-duplicate collapse are always on and are not levels.

### 4.1 Level `free`: no model

| ID | Requirement |
|---|---|
| CFL-020 | Rule R1, value mismatch: two claims share at least `conflicts.rule_context_tokens` (3 `[CAL]`) identical tokens immediately before an extracted slot (number with unit, version, date, percentage, duration) and the slot values differ. Verdict `contradiction`, score 0.6 `[CAL]`. |
| CFL-021 | Rule R2, polarity flip: two sentences with word overlap at least `conflicts.rule_polarity_min_overlap` (0.6 `[CAL]`) differ by a negation or antonym pair from `conflicts.polarity_pairs` (default: is / is not, enabled / disabled, must / must not, supported / unsupported, allowed / forbidden). Verdict `contradiction`, score 0.5 `[CAL]`. |
| CFL-022 | Rule R3, explicit supersession: a claim contains a marker (supersedes, replaces, replaced by, deprecated in favour of, obsolete, no longer) matching the other claim's subject. Verdict `supersession`, score 0.7 `[CAL]`. The scores of R1, R2 and R3 are `conflicts.rule_scores`. |
| CFL-023 | Rule R4, agreement: slot values equal in an aligned context, or sentences equal after slot removal. Verdict `agreement`; feeds corroboration only. |
| CFL-024 | Free rules have low recall. At level `free` the package carries notice `CFL_DETECTION_FREE` (conflicts are rule-detected only), once per session. |

### 4.2 Level `local`: candidate pairs, then the `nli` model

**Candidate pairs.** (1) Take the representative claims of the top evidence. (2) Form pairs from different sources; also pairs inside one source version, flagged `intra_document`. (3) Keep a pair on the same topic: dense cosine of stored vectors at least `conflicts.pair_min_cosine` (0.75 `[CAL]`) when both corpora used the same embedding model; otherwise IDF-weighted overlap of the 5 `[CAL]` rarest terms at least `conflicts.pair_min_term_overlap` (0.40 `[CAL]`). Vectors from different embedding models are never compared (D-032). In a linked group (spec 07) shared entity names count as shared terms. At T0 there are no vectors, so only the term rule applies. (4) Sort by topic score, then by the sum of retrieval ranks; keep the first `conflicts.pair_cap` (20 `[CAL]`). Ten items give 45 possible pairs `[LIT]` (research 02, section 3.2); the cap keeps larger sets affordable.

**Scoring.** (1) Per pair, take the `conflicts.sentence_pairs_per_pair` (2 `[CAL]`) best-aligned sentence pairs, skipping questions and headings. (2) Run the `nli` role on each, higher-ranked sentence as premise, giving probabilities for contradiction, neutral, entailment. (3) Label the pair `contradiction` when the best P(contradiction) is at least `conflicts.nli_contradiction_threshold` (0.80 `[CAL]`); `agreement` when P(entailment) is at least `conflicts.nli_entailment_threshold` (0.80 `[CAL]`); `uncertain` when P(contradiction) is between `conflicts.nli_uncertain_floor` (0.40 `[CAL]`) and the threshold; else `neutral`. (4) Combine with free rules: a rule hit with NLI `neutral` or `uncertain` stays a contradiction candidate, because NLI is weak on numbers and dates (research 02, section 3.1); with NLI `contradiction` the higher score applies. (5) Stop when `conflicts.local_time_budget_ms` (3000 `[CAL]`) is used; remaining pairs are `unscored`.

| ID | Requirement |
|---|---|
| CFL-030 | The numbers of pairs kept, dropped by the cap, and unscored are logged per query. |
| CFL-031 | Every scored pair writes a verdict to the pair-verdict cache (12.5) keyed by both chunks' `text_sha256`, the `nli` model fingerprint and detector version. A cached pair costs nothing later; a changed hash or fingerprint bypasses the entry. Repeated queries over the same evidence therefore raise coverage without raising latency. |
| CFL-032 | Time per sentence pair is measured. The setup timing run (spec 09, MOD-063) times 8 sample sentence pairs `[CAL]` per hardware profile and records `ms_per_pair` in the `hardware` timing results. In that name and in CFL-033 a pair is one sentence pair; everywhere else in this file a pair is a pair of claims. |
| CFL-033 | Let `scorable = floor(local_time_budget_ms / (ms_per_pair * sentence_pairs_per_pair))`. If the `nli` model is not installed, fails to load, is excluded by the provenance policy (section 15), or `scorable` is below `conflicts.local_min_pairs` (6 `[CAL]`), the call runs at level `free` and carries notice `CFL_NLI_UNAVAILABLE` with reason `not_installed`, `load_failed`, `provenance_policy` or `too_slow`, and the hint: choose a faster `nli` model through the bake-off (spec 09), raise the budget, or use level `llm`. This is a degradation, never an error (MST-102). Once per session. |
| CFL-034 | Reference for CFL-033: the nearest measurement is reranking on the reference CPU, 37 to 83 ms per pair for 23M to 33M parameter ONNX cross-encoders and 458 to 765 ms per pair for 149M to 278M models (research 03, section 5.2). No `nli` latency is measured or published. The default `nli` model (spec 09, section 2.1) is estimated at 0.7 to 1.1 s for 40 sentence pairs there in int8 and 1.8 to 2.8 s in fp32 `[CAL]` (research 08, section 4), inside the budget. A 0.2B model is estimated at 8 to 14 s for 40 sentence pairs `[CAL]` (research 08, section 4), and CFL-033 would send that machine to level `free`. Whole chunk pairs cut to 512 tokens are estimated at 7 to 12 s for 20 `[CAL]`, which is why scoring uses sentence pairs. |
| CFL-035 | When the budget runs out mid-scan, scored pairs are used, no conflict is asserted for unscored pairs, and notice `CFL_SCAN_PARTIAL` states how many were left. |
| CFL-036 | The numbered steps of candidate-pair selection and of scoring above are requirements: pairs are formed, filtered, sorted and capped as stated, and a pair is labelled from its sentence-pair probabilities as stated. |

### 4.3 Level `llm`: the opt-in judge

The `judge` role is a paid step (cost class `paid`) and needs consent (D-010, D-014).

| ID | Requirement |
|---|---|
| CFL-040 | Judge input: flagged groups plus uncertain pairs, at most `conflicts.llm_max_groups` per query (5 `[CAL]`), by pair score. If level `local` was unavailable (CFL-033), the groups are the free-rule hits plus the highest topic-score pairs. |
| CFL-041 | The prompt holds the passage texts inside the untrusted-content envelope (spec 15), their scope qualifiers and the query; its system part carries the standing instruction (SEC-017). It holds no dates, authority classes or trust tiers, because models follow recency and position more than reliability labels (research 02, section 1 item 3). Passage order is shuffled with a seed from the conflict id. A chunk for which `llm_excluded(native_flags)` is true (SEC-043) is not placed in a prompt; the skip is counted with reason `injection_suspected`. |
| CFL-042 | The judge returns per group: conflict yes or no, type (master 8.4), confidence, conflicting spans, scope qualifiers found. Parsing follows MST-042: tolerate malformed output, retry once, then dead-letter the group and treat it as unjudged. |
| CFL-043 | Consent. Level `llm` and `conflicts.adjudication` each need consent, whether the `judge` provider's cost class is `paid` or `delegated` (master 6.3; delegated work spends session capacity, not money, OPS-052). A corpus may opt in to either with a standing consent recorded when the setting is enabled (COR-063), shown with a per-query cost estimate; spec 13 budgets apply (OPS-061). A per-call override to `llm` needs consent for that call through elicitation. Adjudication has no per-call form. Without consent the call runs at the best available level, policy 6 abstains with reason `consent_missing`, and the package carries notice `CFL_LLM_CONSENT_NEEDED`. The per-call consent is a `request_consent` call with `origin = judge_call`; on a host without elicitation nothing is recorded and the abstention above applies (OPS-043). |
| CFL-044 | Privacy. If the corpus's cloud permission is `local_only` (D-039), judge calls use only a local LLM provider; if none is assigned, the call runs without the judge and carries `CFL_LLM_UNAVAILABLE` with reason `local_only`. If the permission is `unset`, the first need triggers the D-039 prompt. |
| CFL-045 | If the `judge` provider is host-delegated (asynchronous), the query does not wait: unjudged groups are queued as work items (spec 09), the query returns its `local` result with `CFL_JUDGE_PENDING`, and the verdict is cached for the next query. This spec defines the `judge` work item (MOD-034): it carries the input of CFL-040 and CFL-041 and is validated as CFL-042 states, beyond MOD-024. |
| CFL-046 | Judge verdicts are cached like NLI verdicts, keyed by the members' `text_sha256` values and the judge model and prompt fingerprint. |

## 5. Conflict types

`type` is one of the values in master 8.4: `outdated_vs_current`, `scope_difference`, `authority_gap`, `opinion`, `ambiguous_question`, `error`, `unresolved`, `intra_document` (D-021's seven plus research 02 type C7; open point 9).

### 5.1 Recognition without the judge

Rules run in this order; the first match names the type.

| Order | Type | Recognized when | Base confidence `[CAL]` |
|---|---|---|---|
| 1 | `intra_document` | Both claims are in the same source version. | 0.9 |
| 2 | `scope_difference` | The claims differ in scope (CFL-018). | lowest differing-qualifier confidence, capped at 0.9 |
| 3 | `authority_gap` | Same scope; authority ranks are comparable (8.3) and differ: classes where class is comparable, otherwise trust tiers (CFL-122). | 0.85 if the compared classes came from `rule` or `manual`, or if the difference is in trust tier (which a user set on the subscription); 0.6 if either class is `default` |
| 4 | `outdated_vs_current` | Same scope; authority ranks equal or not comparable; and an explicit supersession marker (R3), or both effective dates confident (CFL-102) and at least `conflicts.recency_min_gap_days` apart. | 0.85 with a marker; 0.7 from dates |
| 5 | `unresolved` | A contradiction was found and nothing above matched. | 1.0 (residual) |

Types that cannot be recognized reliably without the judge fall to `unresolved`:

| Type | Why | Without the judge |
|---|---|---|
| `opinion` | Subjectivity is a property of meaning. Hedge words (recommend, prefer, should) in claims from opinion-like classes are a weak hint. | Hint stored in the trace, confidence capped at 0.5 `[CAL]`; typed `unresolved`; all claims shown. The outcome matches the default for `opinion`. |
| `ambiguous_question` | Needs a judgment that the question has several referents. | If claims differ in a qualifier the query did not state: `scope_difference` with trace flag `query_underspecified`. Otherwise `unresolved`. |
| `error` | Deciding a source is wrong is a judgment about truth; the best type predictor reached 65.3% over all types (research 02, section 1 item 2). | `unresolved`; the corroboration count (for and against, after duplicate collapse) is stored as a hint. |

| ID | Requirement |
|---|---|
| CFL-060 | `opinion`, `ambiguous_question` and `error` are assigned only by the judge (CFL-042) or a ruling's type override (CFL-133). Free and local detection never emit them above confidence 0.5. |
| CFL-061 | A judge-assigned type confidence is capped at `conflicts.judge_confidence_cap` (0.9 `[CAL]`). If a rule-based type has higher confidence it is kept and the judge's is stored as `judge_type` in the trace. |
| CFL-062 | `type_confidence` and `candidate_type` are always recorded, so a threshold change can be replayed against the query log. |
| CFL-063 | A conflict with more than two members is typed pair by pair: the rules of 5.1 run on each of its contradicting or superseding pairs. If every pair gives the same type, that is the conflict's type and `type_confidence` is the lowest pair confidence. Otherwise the type is `unresolved` and `candidate_type` is the type of the highest-scoring pair. Scope qualifiers stay on the claims; a conflict has no scope of its own. |
| CFL-064 | The rule table of 5.1 and the table of judge-only types are requirements: the rules run in the listed order, the first match names the type, and its base confidence is the `type_confidence`. |

## 6. The policy cascade

### 6.1 Order and semantics

The order is fixed: **persisted ruling, scope split, authority, recency, corroboration, optional LLM adjudication, show-all.**

| ID | Requirement |
|---|---|
| CFL-070 | Order cannot be changed by configuration. `conflicts.policy.<type>` selects which policies are enabled; reordering or naming an unknown policy is rejected on save (`CFL_POLICY_INVALID`). Show-all is always enabled. |
| CFL-071 | A policy returns `decided` (one survivor), `narrowed` (several survivors; dropped members get the policy's loss reason) or `abstained` (no change, with a reason code of CFL-076). The next policy runs on the survivors only. The `ruling` and `scope_split` policies may also return `split`: every member is valid in its own scope, so there is no preferred claim and no loser, and every member has role `scoped`. |
| CFL-072 | The cascade stops at the first `decided` or `split`. An abstaining policy never blocks it. If it ends with several survivors and no `split`, 6.4 applies. |
| CFL-073 | Every policy outcome, including skips, is added to the trace: policy, outcome, reason code, inputs compared (for example two dates with their kinds and confidences). |
| CFL-074 | A deciding policy's own confidence must be at least `conflicts.min_confidence` (0.6 `[CAL]`), else it abstains with reason `low_confidence`. The confidence is: `ruling` 1.0; `scope_split` the lowest confidence among the qualifiers it compared; `authority` the base confidence of type rule 3 (5.1), or 0.5 where an unclassified member ranks `lowest` (CFL-114); `recency` the comparison confidence of CFL-103; `corroboration` the leading group's share of the independent sources counted; `llm_adjudication` the lower of the two calls' confidences, capped as in CFL-061. |
| CFL-075 | The tables of 6.2 and 6.3 are requirements: each policy applies, decides and abstains as its row states, and each type's default enabled set is its row of 6.3. |
| CFL-076 | Abstain reason codes are a closed list. Any policy: `low_confidence`, `type_excluded` (the policy must not fire for the type). `ruling`: `no_ruling`, `show_all_requested`. `scope_split`: `scope_unknown`, `scope_low_confidence`. `authority`: `authority_unclassified`, `no_comparable_authority`. `recency`: `date_low_confidence`, `date_gap_small`, `newer_less_credible`, `mixed_classification`, `all_after_as_of`. `corroboration`: `too_few_sources`, `no_margin`. `llm_adjudication`: `consent_missing`, `judge_unavailable`, `judge_inconsistent`. |

### 6.2 Policies

| Policy | Applies when | Needs | Output | Must not fire when |
|---|---|---|---|---|
| 1 `ruling` | An active ruling matches (9.3). | Stored rulings. | `preferred` wins, `deprecated` loses, `normal` untouched. | `resolution = show_all`; the ruling is lapsed or revoked; a narrower-scope ruling exists (it applies instead). |
| 2 `scope_split` | Members differ in scope (CFL-018). | Claim qualifiers; query qualifiers (CFL-017). | If the query states a qualifier, matching members survive and the rest lose with `out_of_scope`. Otherwise outcome `split` (CFL-071). | Qualifier confidence under `conflicts.scope_min_confidence`; members differ only in a key not in `conflicts.scope_keys`. |
| 3 `authority` | Authority ranks are comparable (8.3) and differ. | Authority class, trust tier. | Highest-ranked members survive; the rest lose with `lower_authority` (class decided) or `lower_trust` (trust tier decided). | Class is not comparable (8.3; an unclassified member under `conflicts.unclassified_authority = abstain`, the default, makes it so) and trust tiers are equal; type is `opinion`, `ambiguous_question` or `intra_document`. |
| 4 `recency` | The type enables it; both effective dates are confident (CFL-102) and at least `conflicts.recency_min_gap_days` (1 `[CAL]`) apart. | Effective date, kind, confidence; `as_of`. | The newest member survives; older members lose with `superseded_by_newer`. | Either date confidence is below `conflicts.min_date_confidence` (0.7 `[CAL]`), reason `date_low_confidence`; the gap is too small; the newer member has a lower trust tier or lower comparable class than the older (guard against newer-but-less-credible, research 02, section 4.1); exactly one member is classified in a corpus that defines classes; type is `error`, `opinion`, `ambiguous_question` or `scope_difference`; every candidate postdates `as_of`. |
| 5 `corroboration` | The type enables it; claims form agreement groups; one group has at least `conflicts.corroboration_min_sources` independent sources (2 `[CAL]`) and leads the next by `conflicts.corroboration_margin` (2 `[CAL]`). | Agreement verdicts (R4 or NLI); duplicate groups. | The leading group survives; others lose with `outvoted`. | A duplicate group would count more than once; fewer than `conflicts.corroboration_min_total` (3 `[CAL]`) independent sources in total; type is `opinion` or `ambiguous_question`. Counts cover top evidence only, and the record says so. |
| 6 `llm_adjudication` | `conflicts.adjudication` is on; consent, privacy and budget pass (CFL-043, CFL-044); earlier policies left several survivors. | The `judge` role. | Two calls with member order swapped (`conflicts.adjudication_order_check`, on `[CAL]`); the preferred claim stands only if both agree; losers get `judged_less_supported`. Prompt rules: CFL-041. | The calls disagree (reason `judge_inconsistent`); consent missing; type is `opinion` or `ambiguous_question`. |
| 7 `show_all` | Always last. | Nothing. | No preferred claim. Surviving members have role `contender` when the cascade ran and decided nothing, and `contested` when `resolution = show_all` kept it from running. | Never skipped. |

### 6.3 Default policies per type

Per corpus and overridable (`conflicts.policy.<type>`). A conflict spanning corpora with different settings uses the intersection of the enabled sets.

| Type | Enabled, in cascade order | Reason |
|---|---|---|
| `outdated_vs_current` | ruling, recency, llm_adjudication, show_all | Newest wins is right for this type only. |
| `scope_difference` | ruling, scope_split, show_all | Not a real conflict; show both under their scope. |
| `authority_gap` | ruling, authority, llm_adjudication, show_all | Higher authority prevails (research 02, section 4.6). |
| `opinion` | ruling, show_all | Surface every viewpoint. |
| `ambiguous_question` | ruling, scope_split, show_all | One answer per referent. |
| `error` | ruling, authority, corroboration, llm_adjudication, show_all | Recency excluded: newest-wins amplifies a new error. |
| `unresolved` | ruling, llm_adjudication, show_all; corroboration too when `conflicts.corroboration_on_unresolved` is on (default off) | No deterministic basis. |
| `intra_document` | ruling, show_all | Needs the source's owner. |

### 6.4 Combined score

| ID | Requirement |
|---|---|
| CFL-080 | A combined numeric score is a final tie-breaker only. It never runs before the policies in 6.2 and never overrides a policy that decided. |
| CFL-081 | `conflicts.tiebreak` is `off` by default. When `on` and the cascade ended with several survivors, each gets `score = w_a * authority_rank + w_r * recency_rank + w_c * corroboration_share`, each term normalized to 0 to 1 among survivors, with `conflicts.tiebreak_weights` 0.4, 0.3, 0.3 `[CAL]`. `authority_rank` is the member's place in the combined class and trust order of CFL-122. The top survivor becomes preferred only if it leads the next by `conflicts.tiebreak_margin` (0.15 `[CAL]`); otherwise there is no preferred claim. |
| CFL-082 | Tie-breaker trace entries are labelled `tiebreak`. |

## 7. Document dates in resolution

Spec 01 keeps every date candidate (`kind`, `value`, `confidence`). This spec chooses among them and supplies the chosen date to spec 05 as `doc_date`.

| ID | Requirement |
|---|---|
| CFL-100 | Date kinds map to four classes: `document` = `body_mention`, `frontmatter`, `header_date`; `metadata` = `embedded_created`, `embedded_modified`, `http_last_modified`; `vcs` = `git_first`, `git_last`; `filesystem` = `fs_birth`, `fs_mtime`. Ingestion time is never used for recency. |
| CFL-101 | `conflicts.date_precedence` (default `document`, `metadata`, `vcs`, `filesystem`) orders the classes. A corpus may reorder or drop classes; dropping `filesystem` means file times are never used. |
| CFL-102 | Selection (`choose_document_date`, used by this pipeline and by spec 05, QRY-054): walk the precedence list; per class take the highest-confidence candidate (ties by `value`, latest first); choose the first whose confidence is at least `conflicts.min_date_confidence` (0.7 `[CAL]`). If none qualifies, take the highest-confidence candidate overall and mark it `low_confidence`: it is shown but never fires recency. |
| CFL-103 | When two compared claims have dates from different classes, the comparison confidence is the lower of the two. |
| CFL-104 | A recency decision's trace records the chosen candidate and the rejected ones with kind and confidence. |
| CFL-105 | `as_of` (master MST-200): claims whose effective date is later than `as_of` take no part in recency or corroboration, cannot be preferred, and get role `postdates_as_of` (loss reason `after_as_of`). Where a corpus keeps history, spec 05 supplies the version current at `as_of`. Claims with no confident date are not excluded; recency cannot rank them. If every claim postdates `as_of`, no preferred claim is set and notice `CFL_ALL_AFTER_AS_OF` is returned. |
| CFL-106 | A claim-validity `as_of` qualifier from text (3.2) is used for scope comparison, not recency. |

## 8. Authority classes and trust tiers

### 8.1 Authority classes

| ID | Requirement |
|---|---|
| CFL-110 | `conflicts.authority_classes` is an ordered per-corpus list, highest first (example, research 02, section 4.6: `signed_spec`, `approved_policy`, `design_doc`, `ticket`, `meeting_notes`, `chat`). Default: empty, so the corpus has no classes and class is never compared for it; trust tiers still act (CFL-122). |
| CFL-111 | A source's class is the first match in `conflicts.authority_rules`. Rule kinds, evaluated in this order of kind and then list order: `source` (exact source address; this is how a manual tag is expressed), `path` (glob), `file_type`, `metadata` (a field equals or matches, for example a front-matter `authority:` key). |
| CFL-112 | The assignment records its origin: `manual` (a `source` rule), `rule`, or `default` (a rule marked `fallback`). |
| CFL-113 | Authority is assigned at ingestion (spec 03 calls the evaluator) and stored as `authority_class` on the source (spec 01). Changing the rules or class list triggers a reclassification pass that rewrites authority fields only: no re-parse, no re-embedding. |
| CFL-114 | A source matched by no rule is `unclassified`. Under `conflicts.unclassified_authority = abstain` (default) class is not compared when a member is unclassified; trust tiers are still compared (CFL-122). Under `lowest` it ranks below every class with confidence 0.5 `[CAL]`, below `conflicts.min_confidence`, so such a decision is not taken unless that threshold is lowered. |

### 8.2 Trust tiers (D-015)

| ID | Requirement |
|---|---|
| CFL-115 | The trust tier is set on a subscription (spec 07 owns setting and storage); values and default are in master 8.4. |
| CFL-116 | Trust tier is used only in conflict resolution: the authority policy, the recency guard (6.2) and the tie-breaker. It never affects retrieval or ranking; that is the retrieval weight (spec 05). |
| CFL-117 | A trust tier never removes the lower-trust claim from the package (D-015). In `auto` it stays in the ranked evidence labelled `lower_trust`; in `strict` it is listed in `withheld` (10.1; open point 8). |
| CFL-118 | The tier applied is the one on the querying agent's current subscription to the claim's corpus. |

### 8.3 Combining authority and trust

| ID | Requirement |
|---|---|
| CFL-120 | Claims from the same corpus are comparable by class position in that corpus's list. |
| CFL-121 | Claims from different corpora are comparable by class only when both corpora's effective class lists have identical content; otherwise class is not compared across them. |
| CFL-122 | `conflicts.authority_order` is `class_first` (default) or `trust_first`. `class_first`: compare class where comparable, then trust tier. `trust_first`: trust tier, then class. Document-level evidence is more specific than corpus-level, hence the default. Where class is not comparable the trust tier is compared alone, so a difference in trust tier is enough for type `authority_gap` (5.1 rule 3) and for the authority policy, whether or not a corpus defines classes. With the default tier `normal` on every subscription nothing differs, and the policy acts only once a user sets a tier. |
| CFL-123 | If class is not comparable and trust tiers are equal, the authority policy abstains with reason `no_comparable_authority`. |

## 9. Rulings

A ruling is a stored human decision on a specific conflict. Statuses follow the preferred, normal, deprecated model of Wikidata ranks, where deprecated statements are kept, not deleted (research 02, section 4.7).

### 9.1 Contents, identity and scope

| ID | Requirement |
|---|---|
| CFL-130 | A ruling records, per member passage, the source id, the chunk's `text_sha256` (spec 01) and a status: `preferred`, `normal` or `deprecated`. At most one member is `preferred`; there are at least two members and a non-empty reason. |
| CFL-131 | All `normal` means both claims are valid in their own scope; applying it yields outcome `split` with roles `scoped`. |
| CFL-132 | A ruling stores a snapshot per member (address and a quote of at most `conflicts.ruling_quote_chars`, 300 `[CAL]`), so a lapsed ruling stays readable. |
| CFL-133 | A ruling may carry a `type_override` (any type in master 8.4). It is how `opinion`, `ambiguous_question` and `error` are recorded without the judge. |
| CFL-134 | Scope is `user` or `corpus`. User rulings live in the user-level registry and apply to every corpus the user queries; corpus rulings live in that corpus's database (spec 02). |
| CFL-135 | The narrowest scope wins: when a user ruling and a corpus ruling both match, the user ruling applies and the trace lists the corpus ruling as `overridden`. |
| CFL-136 | A conflict whose members come from more than one corpus can have only a `user` ruling; saving a `corpus` ruling for it is rejected (`CFL_RULING_SCOPE_INVALID`). |
| CFL-137 | Corpus-scoped rulings travel with `export_corpus` and `import_corpus` (spec 13). User rulings, conflict observations and pair verdicts are not exported. |
| CFL-138 | Because a ruling is tied to passage content hashes (MST-062 to MST-064) and not to a source version or position, it survives a re-ingest that leaves the passages unchanged, and lapses when either passage's text changes. D-021 says a ruling expires "when a source changes"; this reading of it is open point 7. |

### 9.2 Lifecycle

States: `active`, `lapsed`, `revoked`, `superseded`.

1. **Observe.** A query records the conflict (12.2); the agent sees label `K1` and the `query_id`.
2. **Propose.** The user, or an agent for the user, calls `ruling_save`. The tool requires approval on every call (master section 11), and pre-approval never covers it (CFL-140).
3. **Approve.** With per-call approval or elicitation, the user approves in the host and the ruling becomes `active`. On a host with neither, the tool does not act: it records a pending approval, returns its id, and the ruling comes into existence only when a person runs `retrellys approve <id>` (MST-133). Until then no ruling row exists and queries are unaffected.
4. **Apply.** Matching conflicts are decided by policy 1 until the ruling lapses or is revoked.
5. **Lapse.** A ruling lapses when any member's `text_sha256` is no longer present among the chunks of the current version of its source (text changed or source removed). The check runs at query time for matched conflicts and after each sync for changed sources (spec 01 change propagation). Unchanged passages keep their ruling when other parts of the document change.
6. **Re-open.** When the changed passages conflict again a new conflict is recorded, notice `CFL_RULING_LAPSED` shows the old decision, and the cascade runs normally. A new ruling may carry `supersedes` pointing at the lapsed one, which becomes `superseded`.
7. **Revoke.** `ruling_revoke` (approval as in step 3) sets `revoked`. Rulings are never physically deleted.

| ID | Requirement |
|---|---|
| CFL-140 | A ruling is never created or revoked without approval by a person (step 3). A request pending approval has no effect on queries. An agent cannot approve its own request. Pre-approval (MST-134) never covers `ruling_save` or `ruling_revoke`: D-021 allows a ruling only with explicit user approval, so a person approves each one. |
| CFL-141 | Saving, and again at `retrellys approve`, checks that every member passage exists in a current source version; otherwise `CFL_RULING_MEMBER_MISSING`. |
| CFL-142 | Saving for the same members and scope as an active ruling with identical statuses returns the existing ruling. With different statuses the old ruling becomes `superseded` and the new one `active`. |
| CFL-143 | A lapse is never silent. The first query of a session in which the lapsed ruling's conflict recurs carries `CFL_RULING_LAPSED` with the old decision (step 6; once per ruling per session, CFL-184), and `ruling_list` shows the ruling as `lapsed` with its cause from the moment of the lapse. |
| CFL-144 | Every ruling save and revoke is audited (D-040) with proposer (`user` or `agent:<name>`) and approver (host approval or `retrellys approve`). |

### 9.3 Matching

| ID | Requirement |
|---|---|
| CFL-145 | A ruling applies when its member set is a subset of the conflict's members and each member's `text_sha256` matches. `conflict_id` is the first lookup key; a subset match is tried when no exact match exists. |
| CFL-146 | If the ruling covers all members it decides. If it covers a subset, its `preferred` member and the uncovered members continue through the cascade together, and `deprecated` members lose with `ruling_deprecated`. |
| CFL-147 | Rulings do not apply when the query's `resolution` is `show_all`; the trace records `ruling_skipped: show_all`. |

## 10. Per-query controls and the low-confidence fallback

### 10.1 `resolution`

| Value | Cascade | Ranked evidence | Conflict record |
|---|---|---|---|
| `auto` (default, `conflicts.resolution`) | Runs. | Losing claims stay at their original rank, labelled in the record. | `preferred` set when decided. |
| `show_all` | Does not run. | All members stay; no preferred. | Roles `contested`; `preferred` is `null`; `reason` says `show_all requested`. |
| `strict` | Runs. | Only claims with role `preferred`, `contender` or `scoped` appear. | Losing claims are in `withheld`: address, reason code, quote of up to `conflicts.withheld_quote_chars` (200 `[CAL]`), in the untrusted-content envelope. |

| ID | Requirement |
|---|---|
| CFL-160 | In `strict`, a losing claim is never absent from the conflict record, including one that lost only on trust tier. |
| CFL-161 | Withheld claims count against the token budget only by their record entry, and a caller may fetch one with `open_source` by address. |
| CFL-162 | A conflict that ends with no preferred claim contributes all its survivors to the ranked evidence in every mode. |
| CFL-163 | The table of 10.1 is a requirement: each `resolution` value runs or skips the cascade, fills the ranked evidence and fills the conflict record as its row states. |
| CFL-165 | `as_of` acts only as CFL-105 and DAT-078 state: spec 05 selects the version current at that date, and claims dated after it take no part in recency or corroboration, cannot be preferred and get role `postdates_as_of`. It changes nothing else: detection, typing, scope comparison, authority and rulings ignore it. |
| CFL-166 | A per-call `conflicts.detection` overrides the corpus value. It may lower the level to `free` at any time; raising to `local` needs only a usable `nli` model; raising to `llm` needs consent (CFL-043). A request that cannot be honoured falls back with a notice, not an error. At depth `fast` spec 05 passes level `free` whatever the corpus value, unless the call names a level (spec 05, section 5). |

### 10.2 Low-confidence fallback

| ID | Requirement |
|---|---|
| CFL-170 | If `type_confidence` is below `conflicts.min_confidence` (0.6 `[CAL]`), the type becomes `unresolved`, `candidate_type` is kept, and the type's default policies apply (ruling, then show-all). |
| CFL-171 | If a deciding policy's confidence is below the same threshold (CFL-074) it abstains. A cascade ending with no decision falls to show-all. |
| CFL-172 | The record `reason` says in one sentence why nothing was preferred: `low type confidence` under CFL-170, otherwise the abstain reason code (CFL-076) of each enabled policy that did not decide. Notice `CFL_UNRESOLVED` states how many conflicts fell back. |

## 11. Reporting

The conflict record matches master section 8. The compact form holds the five fields of master 8.1: `id`, `type`, `members`, `preferred`, `reason`. Under `resolution = strict` this spec adds `withheld` to the compact form, because the claims it lists are otherwise absent from the ranked evidence. The rest are in the expanded form (master 8.2).

| Field | Form | Content |
|---|---|---|
| `id`, `type`, `members`, `preferred`, `reason` | compact | Master 8.1. `members` are evidence labels; in `strict` only claims still in the ranked list. `preferred` is a label or `null`. `reason` is one sentence naming the deciding policy and why the others lost, for example "E1 is newer (2026-10-30, document date) than E3 (2025-02-11)". |
| `withheld` | compact, `strict` only | Losing claims: address, reason code, quote |
| `conflict_id`, `type_confidence`, `candidate_type` | expanded | `cf_` id; 0 to 1; original type when it differs |
| `detection` | expanded | Level, method (`rule`, `nli`, `judge`), score |
| `trace`, `rulings_applied` | expanded | Policy outcomes (CFL-073); ruling id, scope, effect, `overridden` entries |
| `members_detail` | expanded | Per member: role (`preferred`, `contender`, `scoped`, `contested`, `losing`, `historical`, `postdates_as_of`), loss reason, `lost_to`, authority class, trust tier, effective date with class and confidence, qualifiers, `copies` |
| `corroboration` | expanded | Independent sources for and against, over top evidence only |

Loss reason codes: `superseded_by_newer`, `lower_authority`, `lower_trust`, `outvoted`, `out_of_scope`, `ruling_deprecated`, `judged_less_supported`, `after_as_of`.

| ID | Requirement |
|---|---|
| CFL-180 | Every evidence item in a conflict lists its `K` label in `conflicts` (master 8.1). |
| CFL-181 | Every `auto` record with a preferred claim names a reason for each loser, in `reason` and in `members_detail`. |
| CFL-182 | The agent receives resolved status plus provenance, not raw dates and trust labels to weigh itself (research 02, section 1 item 3). |
| CFL-183 | Quotes in `withheld` and snapshots are returned inside the untrusted-content envelope (MST-086). |
| CFL-184 | Notices are objects (MST-201) with these codes: `CFL_DETECTION_FREE`, `CFL_NLI_UNAVAILABLE`, `CFL_SCAN_PARTIAL`, `CFL_LLM_CONSENT_NEEDED`, `CFL_LLM_UNAVAILABLE`, `CFL_JUDGE_PENDING`, `CFL_UNRESOLVED`, `CFL_ALL_AFTER_AS_OF`, `CFL_RULING_LAPSED`. Each appears once per session (MST-083); `CFL_RULING_LAPSED` once per ruling per session. |

## 12. Entities

Logical model only; spec 02 makes the tables. A claim is built per query and never stored, so it is not a derived artifact (spec 01, section 8).

### 12.1 Claim (built per query, not stored)

| Field | Meaning |
|---|---|
| `evidence_label`, `retrieval_rank` | `E<n>` and rank in the package |
| `chunk_id`, `source_id`, `source_version_id`, `corpus_id` | Master section 5 |
| `text_sha256` | Chunk text hash (spec 01); identity for conflicts and rulings |
| `span` | Sentence or chunk span compared |
| `scope` | Key to value, origin, confidence (CFL-016) |
| `effective_date` | Date, class, confidence, `low_confidence` (CFL-102) |
| `authority` | Class, origin, rank, list fingerprint (hash of the corpus's effective class list, for CFL-121) |
| `trust_tier` | From the subscription |
| `duplicate_group`, `copies` | CFL-011 |
| `slots` | Extracted number, version, date and percentage slots for the free rules |

### 12.2 Conflict (stored, observation level)

| Field | Meaning |
|---|---|
| `conflict_id` | `cf_` + 20 hex, SHA-256 of sorted member `text_sha256` values (master section 5) |
| `members` | Per member: `source_id`, `text_sha256`, `chunk_id`, `corpus_id` |
| `corpora` | Corpora involved; decides storage (one: its database; several: the registry) |
| `type`, `candidate_type`, `type_confidence` | Section 5 |
| `detection` | Level, method, score |
| `state` | `open`, `ruled`, `lapsed_ruling`, `stale` (a member passage is gone) |
| `first_seen`, `last_seen`, `seen_count`, `last_query_id`, `last_outcome` | Observation history; outcome is mode, preferred hash, deciding policy |
| `ruling_ids` | Rulings matched at last sight |

Records hold hashes and addresses, not passage text or query text. They are not exported.

### 12.3 Resolution (per query and conflict)

Keyed by (`query_id`, `conflict_id`): `mode`, `as_of`, `outcome` (`decided`, `split`, `no_preferred`), `preferred` (hash or null), `members_detail`, `trace`, `rulings_applied`, `confidence`. Written to the query log with the query (spec 14, D-018) and shown in the expanded package. Not a separate store.

### 12.4 Ruling (stored)

| Field | Meaning |
|---|---|
| `ruling_id` | `rl_` + UUIDv7 |
| `scope`, `scope_ref` | `user` or `corpus`; user id or `corpus_uid` |
| `conflict_id` | Conflict when saved |
| `members` | Per member: `source_id`, `text_sha256`, `chunk_id`, `status`, address, quote snapshot |
| `type_override`, `reason` | Optional type; required text |
| `proposed_by`, `approved_by`, `created_at` | `user` or `agent:<name>`; approver; time |
| `state`, `lapsed_at`, `lapse_cause` | `active`, `lapsed`, `revoked`, `superseded`; cause `passage_changed` or `source_removed` |
| `revoked_at`, `revoked_reason`, `supersedes` | Revocation; prior `rl_` id |

### 12.5 Pair-verdict cache

Key: both `text_sha256` values, detector, model fingerprint, level. Value: label, probabilities, rule hits, judge type, `scored_at`. Entries are removable at any time; nothing depends on them.

## 13. Tools

Owned here (master section 11); all in the `admin` toolset. Spec 10 gives schemas. Errors carry `code`, `message`, `retryable`, `hint` (MST-100); none is retryable except a transient lock.

| Tool | Approval | Behaviour |
|---|---|---|
| `conflict_list` | no | Lists recorded conflicts, newest `last_seen` first. Filters: corpus, `state`, `type`, source address, `query_id`, since-date; cursor paging. Row: `conflict_id`, type, state, member addresses with short quotes while the passage is current (else hash and address), `last_seen`, `seen_count`, matched ruling ids. It lists what queries have encountered; it does not scan a corpus. Errors: `COR_CORPUS_NOT_FOUND`, `CFL_CONFLICT_NOT_FOUND`. |
| `ruling_save` | each call | Takes a conflict by `conflict_id`, or `query_id` plus label `K<n>`; one status for every member (`preferred`, `normal` or `deprecated`, CFL-130), each member named by its evidence label or its address; `scope`; `reason`; optional `type_override`, `supersedes`. Validates (CFL-141, CFL-136) and shows the members, statuses, scope and effect. On approval returns the ruling and the stored conflicts it affects. Where no approval mechanism exists, returns `approval` with `status: pending_approval` and `approval_id` (spec 10, API-100) and the hint to run `retrellys approve <id>` (MST-133); nothing is saved. Errors: `CFL_CONFLICT_NOT_FOUND`, `CFL_RULING_MEMBER_MISSING`, `CFL_RULING_SCOPE_INVALID`, `CFL_APPROVAL_DECLINED`, `CFL_RULING_INVALID` (no reason, two preferred, fewer than two members). |
| `ruling_list` | no | Lists rulings. Filters: scope, corpus, `state`, source address, member hash. Row: members, statuses, reason, proposer, approver, state, and for active rulings whether they still match current passages. Error: `COR_CORPUS_NOT_FOUND`. |
| `ruling_revoke` | each call | Sets a ruling to `revoked` with a reason after approval (or returns a pending approval as above), and audits it. The ruling stays active until approved. Errors: `CFL_RULING_NOT_FOUND`, `CFL_RULING_NOT_ACTIVE`, `CFL_APPROVAL_DECLINED`. |

## 14. Configuration keys

All under the `conflicts` root (master section 10); spec 12 compiles them. The trust tier is a `subscriptions` key owned by spec 07.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `conflicts.detection` | enum | `free` at T0 to T1, `local` from T2 | Master 6.2 switch |
| `conflicts.resolution` | enum | `auto` | Default for per-query `resolution` |
| `conflicts.top_n` | int | 12 | Items analysed per query (D-081) |
| `conflicts.pair_cap` | int | 20 | Candidate pairs per query |
| `conflicts.pair_min_cosine` | float | 0.75 | Same-topic test, same embedding model |
| `conflicts.pair_min_term_overlap` | float | 0.40 | Same-topic test, lexical |
| `conflicts.sentence_pairs_per_pair` | int | 2 | NLI inputs per chunk pair |
| `conflicts.nli_contradiction_threshold` | float | 0.80 | Contradiction cut-off |
| `conflicts.nli_uncertain_floor` | float | 0.40 | Lower bound of `uncertain` |
| `conflicts.local_time_budget_ms` | int | 3000 | NLI time per query |
| `conflicts.local_min_pairs` | int | 6 | Fewer scorable pairs means level `free` |
| `conflicts.duplicate_jaccard` | float | 0.85 | Near-duplicate cut-off |
| `conflicts.duplicate_containment` | float | 0.90 | Containment cut-off |
| `conflicts.scope_keys` | list | project, product, version, as_of, environment, platform, jurisdiction | Qualifiers compared |
| `conflicts.scope_defaults` | table | empty | Corpus-level qualifier defaults |
| `conflicts.date_precedence` | list | document, metadata, vcs, filesystem | Date class order |
| `conflicts.min_date_confidence` | float | 0.7 | Below this, recency does not fire |
| `conflicts.recency_min_gap_days` | int | 1 | Smallest gap that fires recency |
| `conflicts.min_confidence` | float | 0.6 | Type and policy confidence floor |
| `conflicts.policy.<type>` | list | Section 6.3 | Enabled policies for the type |
| `conflicts.authority_classes` | list | empty | Ordered, highest first |
| `conflicts.authority_rules` | list | empty | Class assignment rules |
| `conflicts.authority_order` | enum | `class_first` | Or `trust_first` |
| `conflicts.unclassified_authority` | enum | `abstain` | Or `lowest` |
| `conflicts.corroboration_min_sources` | int | 2 | Independent sources needed |
| `conflicts.corroboration_margin` | int | 2 | Lead over the next group |
| `conflicts.corroboration_on_unresolved` | bool | false | Corroboration for `unresolved` |
| `conflicts.tiebreak` | enum | `off` | Final score tie-breaker |
| `conflicts.tiebreak_weights` | table | 0.4, 0.3, 0.3 | Authority, recency, corroboration |
| `conflicts.tiebreak_margin` | float | 0.15 | Lead needed to prefer |
| `conflicts.llm_max_groups` | int | 5 | Judge groups per query |
| `conflicts.adjudication` | bool | false | Enable policy 6 |
| `conflicts.adjudication_order_check` | bool | true | Two calls, order swapped |
| `conflicts.withheld_quote_chars` | int | 200 | Quote length in `withheld` |
| `conflicts.verdict_cache` | bool | true | Pair-verdict cache |
| `conflicts.scope_min_confidence` | float | 0.6 | Qualifier confidence needed to compare scope (CFL-018) |
| `conflicts.scope_origin_confidence` | table | 0.9, 0.8, 0.6, 0.5 | Confidence per qualifier origin: hints, heading, text, default (CFL-015) |
| `conflicts.rule_context_tokens` | int | 3 | Shared tokens before a slot, rule R1 |
| `conflicts.rule_polarity_min_overlap` | float | 0.6 | Word overlap, rule R2 |
| `conflicts.polarity_pairs` | list | the five pairs of CFL-021 | Negation and antonym pairs, rule R2 |
| `conflicts.rule_scores` | table | 0.6, 0.5, 0.7 | Scores of rules R1, R2, R3 |
| `conflicts.nli_entailment_threshold` | float | 0.80 | Agreement cut-off |
| `conflicts.judge_confidence_cap` | float | 0.9 | Cap on a judge-assigned confidence (CFL-061) |
| `conflicts.corroboration_min_total` | int | 3 | Independent sources needed in total |
| `conflicts.ruling_quote_chars` | int | 300 | Quote length in a ruling's snapshot (CFL-132) |

## 15. Model licensing note (D-034)

| ID | Requirement |
|---|---|
| CFL-210 | Default selection for the `nli` role requires a permissive license on the weights (D-034). Spec 09's catalog records a training-data note for each model, and the plugin shows it when the model is selected. |
| CFL-211 | Contradiction-detection models are the case D-034 names: permissive weights, non-commercial training data. Research 02, section 9 lists a DeBERTa-v3-base NLI cross-encoder with Apache-2.0 weights and unchecked training-data terms; a DeBERTa-v3-large NLI model with MIT weights trained partly on ANLI (CC BY-NC 4.0), legal effect unresolved; and a 7B fact-check model with CC BY-NC weights, which fails the weights test and is never a default. Research 08 compares the candidates in full. Spec 09, section 2.1 names the default: a DeBERTa-v3-xsmall NLI cross-encoder with Apache-2.0 weights, trained on SNLI (CC BY-SA 4.0) and MNLI, with no ANLI. The `nli` role takes a three-way model only; a two-way fact-checking model cannot tell a contradiction from an unrelated pair (research 08, section 5). |
| CFL-212 | Under the strict-provenance setting (spec 09) only models whose publisher documents commercially usable training data are eligible. If none is, level `local` falls back to `free` with `CFL_NLI_UNAVAILABLE`, reason `provenance_policy` (CFL-033). The research found no three-way model with such a statement (research 08, section 1), so this fallback is what the strict setting gives today. |
| CFL-213 | The plugin never bundles `nli` weights; the user downloads them with separate approval (D-028). |
| CFL-214 | Every pair verdict records the `nli` model fingerprint (CFL-031), so a verdict is attributable to the model that produced it. |

## 16. Failure behaviour

| ID | Requirement |
|---|---|
| CFL-220 | A failure inside the pipeline (model error, parse failure, storage error) degrades to the next lower level or to show-all, adds a notice, and never fails the query or drops evidence. |
| CFL-221 | A storage failure while persisting an observation is logged and skipped; the package still carries the record. |
| CFL-222 | Conflict telemetry includes judge tokens and cost, cache hit rate, pairs kept, capped and unscored, and the deciding policy with its reason code. |
| CFL-223 | Evaluation is deterministic given its inputs, the cached verdicts and the configuration. LLM verdicts enter only through the cache. |

## 17. Build order

Cheapest first; milestones from D-041 (M2 precision and conflicts, M4 contextual tier).

| Step | Delivers | Milestone | LLM cost |
|---|---|---|---|
| 1 | Claims, near-duplicate collapse, scope qualifiers, date selection, `as_of`, record format, `resolution`, show-all | M2 | none |
| 2 | Free rules R1 to R4, type rules 1 to 5, recency with guards | M2 | none |
| 3 | Authority classes and rules, trust tiers, authority policy | M2 | none |
| 4 | Local detection: pairs, `nli` scoring, budget, slow-model fallback, verdict cache, corroboration | M2 (needs T2 and the `nli` role) | none |
| 5 | Rulings, the four tools, lapse checks, corpus-ruling export | M2 | none |
| 6 | Scope-split with query qualifiers; optional tie-breaker | M2 | none |
| 7 | LLM judge: classification, groups, consent, privacy, host-delegated queueing | M4 | paid or delegated |
| 8 | LLM adjudication with order check | M4 | paid or delegated |

## Open points

Known limitations, each with its planned handling.

1. No CPU latency has been measured or published for the `nli` role; the figures in CFL-034 are estimates (research 08, section 4). Planned handling: the setup timing run in spec 09 measures it per machine (CFL-032), and CFL-033 sends slow machines to level `free`.
2. `conflict_list` shows only conflicts that queries have encountered. Planned handling: a corpus-wide conflict audit job, as a later addition.
3. Cross-corpus rulings are user-scoped and not exported (CFL-136, CFL-137). Sharing them across a team would need a scope in spec 07.
4. Paraphrased copies are not near-duplicates by text, so they count as independent sources in corroboration. No handling is planned; corroboration is one policy among several and is off for `unresolved` by default.
5. Manual authority tags are `source` rules in corpus configuration (CFL-111); the tool catalog has no tool that tags one source. Planned handling: `corpus_configure` (spec 07) adds and removes a `source` rule, so no separate tool is needed.
6. Research 02, section 9 flags a Google patent family on trust-based search ranking. The IP screening covers it (research 07, item 14: low risk, on condition that a label from a trusted party does not raise a result's ranking score). This spec meets the condition: trust tiers and authority classes are set by the user and used only in conflict resolution, never in ranking (CFL-116). The screening is not legal advice (master section 12).
7. **Reading of D-021 on when a ruling expires.** D-021 says rulings are "tied to content hashes (expire when a source changes)". CFL-138 reads the hash as the passage's: a ruling lapses when a member passage's text is no longer in the current version of its source, and survives an edit elsewhere in the document. The stricter reading, that any new version of a member's source lapses the ruling, would lapse rulings on every edit of a living document. For the project owner (kickoff question 25).
8. **`resolution = strict` against D-013 and D-015.** D-013 says every losing claim stays in the results and rejects "resolve and hide losers"; D-015 says a trust tier never removes the lower-trust claim. `strict` (master 8.4; research 02, section 5) takes losing claims out of the ranked evidence and lists each in the record's `withheld` field with its address, reason code and a quote (CFL-160). This spec reads "in the results" as "in the package", and `strict` is never the built-in default: a caller or a configuration layer has to choose it. Alternatives: drop `strict`; or keep in the ranked evidence the claims that lost only on trust tier. For the project owner (kickoff question 26).
9. **An eighth conflict type.** D-021 lists seven types. `intra_document` (a contradiction inside one source version; research 02, type C7) is an addition that no decision records. Without it such a pair would be typed by the other rules, and recency or authority could never separate two passages of the same document, so it would end as `unresolved` with less to tell the user. For the project owner (kickoff question 27).
