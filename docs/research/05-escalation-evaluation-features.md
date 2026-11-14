# Escalation signals, evaluation design, and feature expectations for a local tiered RAG plugin

Research date: 2026-11-14. Method: web search plus fetches of primary sources (arXiv, GitHub, Hugging Face dataset cards). Nothing was installed, run, or measured. Every number below is a published number or is explicitly labeled "derived" (my own arithmetic from a standard formula, not a sourced result).

Conventions:
- **[UNVERIFIED]** = could not be confirmed from a primary source in this session (only a secondary summary, a vendor blog, or memory).
- **[GUESS]** = a proposed threshold or default with no literature backing; must be calibrated on the user's own corpus.
- **[LLM]** = needs an LLM call; **[no-LLM]** = does not.

---

## 0. Executive findings

1. **Per-query predictors are weak and corpus-dependent.** Query performance prediction (QPP) accuracy "varies significantly, with collections as the main factor and rankers next", and QPP-driven selective processing "offers only marginal gains" (Chifu et al., https://arxiv.org/abs/2504.01101). Classical QPP is significantly worse on neural rankers than on bag-of-words rankers, by up to 10% in semantic-heavy settings (https://arxiv.org/abs/2302.09947). Treat any single score-based signal as a weak feature that must be validated per corpus, not as a gate.
2. **Query shape is the best-supported cheap signal, but published classifiers are mixed.** The Adaptive-RAG T5-large 3-way complexity classifier reached only 54.52% overall accuracy (https://arxiv.org/html/2403.14403v2). A TF-IDF + SVM router on a 7,727-query set reached 93.2% accuracy / 0.928 macro-F1 with no LLM (https://arxiv.org/html/2604.03455v1), but the labels there are tied to source dataset and task type (factual / reasoning / summarization), and the paper itself says out-of-distribution generalization is untested. My inference: the 93% likely reflects dataset-style leakage; expect much lower on a user's own queries.
3. **Graph structure alone is not a reliable predictor, and graph methods can hurt on simple lookups.** GraphRAG-Bench finds plain RAG matches or beats GraphRAG on simple fact retrieval and GraphRAG wins on complex reasoning / summarization (https://arxiv.org/pdf/2506.05690). A prior study cited there reports GraphRAG 13.4% lower accuracy on Natural Questions. This matches the designer's earlier finding (corpus graph structure is a false-positive signal; query shape dominates).
4. **No published, validated "is my corpus suited to graph RAG" diagnostic exists.** Searches found only qualitative guidance, a pilot-on-a-subset recommendation, and a proposed (not widely validated) graph-quality metric chain (TRIAGE, https://arxiv.org/pdf/2607.03447; proof of concept only per its own framing in search summaries, [UNVERIFIED] on details).
5. **Interleaving is the most sample-efficient online comparison, and it fits the "run the tier below on a sample" design,** but the strong sensitivity numbers (145x less data than A/B) come from web-search click logs (Chapelle et al. via Schuth et al., https://microsoft.com/en-us/research/wp-content/uploads/2016/02/fp041-schuthA.pdf). With agent "citations" instead of clicks the signal is much noisier; no published sample sizes exist for that setting.
6. **LLM judges track system rankings overall but are weakest where it matters** (top of the ranking, and when the judge is in the loop). Overall Kendall tau ~0.89 versus tau@15 = 0.56 in one reproduction (https://arxiv.org/html/2412.17156v2 and secondary summary). Always include a small human-labeled anchor set.
7. **Licensing of candidate bundled test data is a minefield.** Several standard sets are non-commercial (MS MARCO), share-alike (SNLI, FEWNERD, HotpotQA, ArguAna, SCIDOCS per HF cards), non-commercial share-alike (ContractNLI), no-derivatives and gated (LLM-AggreFact), or have no license stated on the HF card (SciFact mirror, FiQA, NFCorpus, MuSiQue mirror). Details in section 4.4.

---

## 1. Topic 1: per-query signals

### 1.1 Query performance prediction (QPP)

**What the literature says**

| Predictor family | Examples | Needs | Cost | Evidence |
|---|---|---|---|---|
| Pre-retrieval | query length, IDF statistics, query-collection similarity | query + corpus stats only | negligible | Faggioli et al. note pre/post-retrieval taxonomy; classical predictors rely on lexical features of queries and corpora (https://arxiv.org/abs/2302.09947) |
| Post-retrieval, language-model based | Clarity (top-k doc LM vs corpus LM) | top-k text + corpus LM | cheap | Clarity compares the language model of top-k with the corpus (https://arxiv.org/pdf/2305.10923, Faggioli et al. description as quoted in search results). Unstable on verbose queries per one patent text (low-grade source) |
| Post-retrieval, score based | NQC (std dev of top-k scores normalized by collection score), WIG (divergence of top scores from collection score), SMV | scores from the retriever | negligible | same sources. Scores must be score-preserving; rank-only fusion (RRF) removes the information (Qdrant note: dense_variance only meaningful on score-preserving fusion, https://qdrant.tech/articles/predicting-weak-retrieval/) |
| Dense-aware | embedding-space predictors | embeddings of query and top-k | cheap | Chifu et al. evaluate dense-based predictors alongside NQC/UQC on BM25, SPLADE, ColBERT (https://arxiv.org/abs/2504.01101) |

**Published accuracy / failure modes**
- Faggioli et al. (19 predictors, 7 bag-of-words + 7 BERT systems, DL'19 and Robust'04): QPP is statistically significantly worse on neural IR; drop up to 10% in passage retrieval; fails to predict neural performance on queries where neural and traditional systems differ most (https://arxiv.org/abs/2302.09947). That last point matters directly for hybrid fusion.
- Chifu et al. 2025: variability dominated by collection then ranker; some sparse predictors work on ROBUST/GOV2 but not WT10G/MS MARCO; selective query processing gains marginal (https://arxiv.org/abs/2504.01101).
- I found **no published QPP evaluation specifically for BM25+dense hybrid with RRF**. [UNVERIFIED that none exists; I found none.]
- Works without LLM: yes, all of the above.

**Practical consequence:** do not hard-code published QPP thresholds. Use QPP features only as inputs to a per-corpus calibration (section 3), and require each to pass a separation test on that corpus (AUC >= 0.65 is the starting bar proposed by the Qdrant article, https://qdrant.tech/articles/predicting-weak-retrieval/, a practitioner heuristic, not a standard).

### 1.2 Lexical/dense agreement and other cheap retrieval-confidence signals

- Dense and sparse top-k overlap is small in general, which is why fusion helps (DPR replication, https://arxiv.org/pdf/2104.05740, overlap numbers garbled in extraction; direction only).
- A 2026 practitioner article proposes five LLM-free "weak retrieval" signals: top-1 fused score, variance of dense cosine scores, query-entity coverage in top-k, dense-vs-sparse divergence (1 - Jaccard top-k), and cross-dense-model agreement. On three corpora (MuSiQue, NFCorpus, SciFact): dense_variance AUC 0.73-0.77 everywhere; agreement signals 0.73-0.76 on NFCorpus but near chance on MuSiQue; entity coverage never cleared 0.65 and was dropped; best cheap signal on MuSiQue only 0.73 (https://qdrant.tech/articles/predicting-weak-retrieval/). Self-described as three benchmarks, not a universal result. This is a vendor-adjacent blog, so treat as a hypothesis generator.
- Elastic reports hybrid works best when both retrievers have similar overall accuracy and says optimal k and N are not obvious a priori (https://www.elastic.co/search-labs/blog/improving-information-retrieval-elastic-stack-hybrid, via search snippet; [UNVERIFIED] on exact wording).

**Reranker scores as confidence:** multiple sources say raw cross-encoder scores are not calibrated probabilities and fixed cutoffs like 0.5 are fragile; re-validate per domain (https://www.zeroentropy.dev/concepts/score-calibration/, https://dev.to/ji_ai/cross-encoder-reranker-score-calibration-why-05-cutoffs-fail-1k9b; both non-peer-reviewed). A paper on reranker abstention ("Towards Trustworthy Reranking: A Simple yet Effective Abstention Mechanism") learns a confidence function from a small reference set and tested 22 bi-/cross-encoder models; I only saw secondary summaries, [UNVERIFIED] on numbers (https://www.themoonlight.io/en/review/towards-trustworthy-reranking-a-simple-yet-effective-abstention-mechanism). One dev blog found a cross-encoder did not beat plain cosine for answerability on adversarial tests (https://dev.to/gde03/relevance-is-not-answerability-six-signals-and-none-of-them-beat-plain-cosine-2f14), blog-grade.

CRAG's retrieval evaluator is a fine-tuned T5-large scoring (question, document) in [-1, 1] and routing to Correct / Incorrect / Ambiguous; original PopQA thresholds reported as 0.59 and -0.99 (https://arxiv.org/pdf/2603.16169v1, a 2026 reproduction; original paper arXiv 2401.15884 not fetched). The reproduction reports the evaluator relies mainly on named-entity alignment and fails to transfer to science questions (https://arxiv.org/html/2603.16169v1). Thresholds are model- and dataset-specific; not transferable. Needs a trained 0.77B model per query pair: moderate cost, no LLM call.

### 1.3 Retrieval sufficiency and abstention

- **Sufficient Context (Joren et al., ICLR 2025)**: an autorater labels whether retrieved context suffices. Gemini 1.5 Pro one-shot: 93% accuracy / F1 0.935 on 115 human-labeled instances; FLAMe 24B: 87.8% / 0.892; TRUE-NLI 82.6%. Combining the sufficiency label with model self-confidence in a logistic regression improved selective accuracy by 2-10% across Gemini/GPT/Gemma (https://arxiv.org/html/2411.06037). Insufficient-context share is large on multi-hop sets (Musique ~55% insufficient). **[LLM]**; per query. Not a default for this plugin, but usable as an offline labeler in bake-offs.
- **Self-RAG**: reflection tokens trained into a single 7B/13B LM; requires that model (https://arxiv.org/abs/2310.11511). **[LLM]**, not applicable to a plugin that returns evidence to an agent.
- **Takeaway**: the agent calling the plugin is the LLM. The plugin can cheaply expose its own confidence features and a coarse "evidence looks weak" flag, and let the agent decide. Do not run a sufficiency autorater per query by default.

### 1.4 Query-type and complexity classification

- **Adaptive-RAG (Jeong et al., NAACL 2024)**: T5-large classifier with 3 classes (A no-retrieval, B single-step, C multi-step), automatically labeled from model outcomes plus dataset inductive bias. Classifier accuracy 54.52% overall (A 30.52%, B 66.28%, C 65.45%); Small/Base ~53.5%. Confusions: C->B 31%, B->C 23%, A->B 47%. Training: ~400 queries per dataset. Efficiency (FLAN-T5-XL): adaptive 2.17 steps / 3.60x time versus multi-step 4.69 / 8.81x versus single-step 1.00 / 1.00 (https://arxiv.org/html/2403.14403v2). Per-query times by predicted label 0.35 s / 3.08 s / 27.18 s. Oracle routing is notably better than the learned classifier (third-party review, https://liner.com/review/adaptiverag-learning-to-adapt-retrievalaugmented-large-language-models-through-question, low-grade). Lesson: even a decent-looking complexity classifier is ~55% accurate; the efficiency win comes mostly from cheap-by-default routing.
- **Lightweight routing baseline (RAGRouter-Bench, 2026)**: 7,727 queries over MuSiQue, QuALITY, UltraDomain, GraphRAG-Bench labeled factual / reasoning / summarization. TF-IDF + SVM: 0.928 macro-F1, 93.2% accuracy (5-fold CV); TF-IDF beat MiniLM sentence embeddings by 3.1 macro-F1; 23 handcrafted structural features also tested; domains: medical hardest 0.803, legal easiest 0.967; token savings 28.1% vs always-IterativeRAG (perfect-label reference 35.2%). Limitations stated by the authors: query text only, simplified label-to-paradigm mapping, OOD untested (https://arxiv.org/html/2604.03455v1). Dataset license for RAGRouter-Bench not stated in what I read [UNVERIFIED].
- **EA-GraphRAG (2026)**: a syntactic/dependency feature scorer (Stanza/SpaCy features, MLP, trained on 200 disagreement samples) routes between dense RAG and GraphRAG. Reported accuracies: NQ ColBERTv2 68.7 vs HippoRAG2 67.7; HotpotQA 63.4 vs 65.5; 2Wiki 56.4 vs 67.7. Per-query retrieval time dense 0.08 s versus graph 3.23 s (https://arxiv.org/html/2602.03578v1). Paper has internal inconsistencies (feature counts, a 96.4% vs 97.5% reduction), so numbers are indicative only. Needs Stanza/SpaCy parsers (heavy) and graph construction used GPT-4o-mini.
- **Taxonomy for this plugin** (design proposal, not from one source): lookup, multi-hop/bridge, global/aggregation/summarization, temporal, comparative, whole-document. The published labelings are coarser (3 classes). Collapse into: {lookup, multi-entity (multi-hop or comparative), global (aggregation/summarize), whole-document, temporal-filterable} and keep it rule-first.
- **Failure mode**: natural-language "multi-hop" queries often leak second-hop vocabulary (designer's prior finding), so a multi-hop label does not imply plain hybrid fails. The classifier output should therefore only open the possibility of a deeper tier; the shadow comparison decides.
- **Works without LLM**: yes. Regex/feature rules (entity count via cheap NER or capitalized-span heuristic, coordinating conjunctions, "compare/versus/difference", "all/every/list/summarize/overview", date expressions, document-name references) plus a TF-IDF linear model trained on the user's own labeled/logged queries. Cost: microseconds to a few ms.

### 1.5 Signal summary table

| Signal | LLM? | Cost | Published accuracy | Main failure mode |
|---|---|---|---|---|
| Query-shape rules + TF-IDF linear classifier | no | ~ms | 93% in-distribution (RAGRouter-Bench); 54.5% for Adaptive-RAG T5 | dataset-style leakage; label ambiguity |
| Score-distribution (NQC-like, top-1 gap) | no | ~0 | AUC 0.73-0.77 for dense_variance on 3 sets (blog-grade) | RRF destroys scores; collection-dependent |
| Lexical-dense agreement (Jaccard / RBO) | no | ~0 | AUC 0.73-0.76 on NFCorpus, ~chance on MuSiQue (blog-grade) | high agreement can be agreement on wrong docs |
| Reranker top score / margin | no (local cross-encoder) | already paid at T2 | no solid published calibration; uncalibrated by default | not a probability; per-domain re-fit |
| Query-term/entity coverage | no | ~0 | AUC < 0.65 (blog-grade) | low value; drop unless validated |
| Sufficiency autorater | yes | per query LLM | 87.8-93% | cost; not default |
| CRAG-style trained evaluator | no (T5) | moderate | not verified | entity-alignment shortcut |

---

## 2. Topic 2: corpus-level signals

### 2.1 What published evidence exists, by technique

**Reranking.** Benefit shrinks as the first stage improves. Examples (all 2026 arXiv preprints or blogs, details from search summaries, [UNVERIFIED] on specific numbers):
- Swapping BM25 for E5-base-v2 as first stage sharply reduces the marginal value of reranking (https://arxiv.org/pdf/2608.10528).
- Strong mixture-of-experts first stages match two-stage pipelines; reranking gain "can become small or even negative" (https://arxiv.org/pdf/2609.13486).
- RankZephyr authors: reranking matters more with BM25 as first stage (https://arxiv.org/pdf/2312.02724).
- Reranking with very large candidate depth K can decrease recall (same MoE paper, summary only).
Heuristic implication: a hybrid first stage already narrows the gap; reranker benefit should be measured, not assumed. Candidate ambiguity proxy: small margin between top-1 and top-k fused scores, low lexical/dense agreement. [GUESS] threshold.

**Contextual chunk enrichment.** Anthropic's primary post: Contextual Embeddings reduced top-20 failure rate by 35% (5.7% -> 3.7%); plus Contextual BM25 49% (-> 2.9%); plus reranking 67% (-> 1.9%) (https://www.anthropic.com/engineering/contextual-retrieval, figures via search summary; a third-party analyst argues teams already running hybrid + rerank will see less, which is an opinion not a result). No published corpus predictor of "context-dependence" found. Proposed cheap proxy (my design, [GUESS]): fraction of sampled chunks that begin with or contain unresolved anaphora ("this", "it", "they", "the company", "the above"), lack a heading breadcrumb, or contain acronyms/relative dates without a definition within the chunk; plus a sampled self-retrieval probe (below).

**Graph retrieval.**
- GraphRAG-Bench: only a small fraction of entities have degree > 3 (9% in UltraDomain); sparse corpora cannot meaningfully test graph retrieval; graph density tracks retrieval quality; GraphRAG gains on HotpotQA modest (~4.5%); plain RAG comparable or better on simple fact retrieval (83% evidence recall in one summary); GraphRAG degradation more stable as corpus grows (https://arxiv.org/pdf/2506.05690, ICLR 2026 poster). The "9%" and "4.5%" numbers come from search summaries of the paper, [UNVERIFIED] against the full text.
- Systematic evaluation (RAG vs GraphRAG): GraphRAG helps reasoning-intensive QA and corpus-level summaries, outcomes sensitive to design (https://arxiv.org/pdf/2502.11371, summary only).
- Entity-density-vs-accuracy claims (accuracy to 0% beyond five entities/query) come from a vendor blog (FalkorDB) and should be disregarded.
- **No published threshold** for entity density, cross-document entity overlap, or community mixing parameter above which graph tiers pay off. Community-structure theory (LFR benchmark and mixing parameter mu; detectability limits in the stochastic block model) exists (https://arxiv.org/abs/0805.4770 is the LFR paper; I could not confirm the mixing parameter definition from the abstract page; my knowledge: mu is the fraction of a node's edges that leave its community, and community detection becomes unreliable as mu approaches roughly 0.5 or beyond; **[UNVERIFIED] here**). Direct mapping to RAG benefit is **not** published; do not claim one.

**Lexical vs dense (vocabulary mismatch).** A zero-shot dense retrieval study measured per-query overlap between query terms and relevant-document terms across six datasets: BM25 does better on higher-overlap datasets, dense does better on lower overlap (https://arxiv.org/pdf/2204.12755). BEIR: BM25 a strong zero-shot baseline; only lexically biased systems beat it at the time (https://arxiv.org/abs/2104.08663; via search summary). "Overlap above ~70% means BM25 wins" is a practitioner heuristic, not a finding.
Because T1 already fuses BM25 + dense, this signal is mainly useful to set fusion weights, not to choose tiers.

### 2.2 Cheap sampling probes (no full indexing)

All of these are proposals built from the sources above. Thresholds are [GUESS] unless noted.

1. **Query-mix probe (dominant signal).** Share of logged queries classified multi-entity / global / whole-document over the last N queries. Required for any graph-tier escalation; per designer's prior finding and GraphRAG-Bench's task-type dependence.
2. **Self-retrieval probe (synthetic, free of LLM).** Sample ~100-200 chunks; form pseudo-queries by taking the chunk's rare noun phrases, then *drop* terms that appear in the chunk's own title (reduces the "reuses chunk vocabulary" bias discussed in 4.2); measure BM25 vs dense recall@10 to estimate vocabulary mismatch and to set fusion weight. Caveat: still flatters lexical retrieval.
3. **Reranker-headroom probe.** On the same pseudo-queries, compute how often the true source chunk is in the fused top-50 but outside top-5. High "in top-50 but not top-5" rate = reranking headroom. Cheap because it uses the local cross-encoder only on a sample.
4. **Chunk context-dependence probe.** Anaphora/definition-less rate (see above) on a 200-chunk sample; also the drop in self-retrieval recall when the chunk is stripped of its title/path versus with it.
5. **Entity probe.** Run the NER model (GLiNER is Apache-2.0, https://api.github.com/repos/urchade/GLiNER; individual checkpoint licenses must be checked, [UNVERIFIED]) on a 200-chunk sample: entities per 1k tokens, fraction of entities appearing in >= 2 documents, fraction with degree > 3 in the sampled co-occurrence graph. Compare to the 9% reference value from GraphRAG-Bench's UltraDomain observation only as a sanity anchor, not a threshold. Needed but never sufficient (the designer's earlier finding: graph structure alone is a false-positive).
6. **Size probe.** Chunk count. Reranker and graph gains are claimed to grow with corpus size (GraphRAG stable at scale; flat retrieval degrades on complex reasoning as corpus grows, https://arxiv.org/pdf/2506.05690, summary only), but no published cutoff. Treat < ~1k chunks as "T0/T1 is plenty" [GUESS].

### 2.3 "Is my corpus suited to graph RAG" diagnostics

None validated. The closest are (a) run a prototype on a corpus subset with a baseline and real questions (practitioner consensus, secondary sources), and (b) TRIAGE's stage-wise metric chain (extraction confidence/coverage, graph validation, retrieval usage) which deliberately has no single score (https://arxiv.org/pdf/2607.03447, search summary). Accuracy of any diagnostic: **none published**. The plugin's best option is the shadow comparison itself plus the query-mix probe.

---

## 3. Topic 3: the decision mechanism

### 3.1 Rules vs learned routers vs bandits: evidence

- **FrugalGPT** (cascades): can match the best single LLM with up to 98% cost reduction or beat it by 4% at equal cost, on its benchmark tasks (https://arxiv.org/abs/2305.05176). The pattern (cheap first, accept if a scoring function says confident, else escalate) maps directly onto "run T1, check confidence, go deeper." The scoring function there is a learned model of answer reliability trained on labeled data. Best-case numbers.
- **kNN beats complex learned routers** on RouterBench-style LLM routing in one study (https://arxiv.org/pdf/2505.12601, summary only; table numbers [UNVERIFIED]). A lazy per-query nearest-neighbor router needs no training and works with small logs.
- **RouteLLM**: routers trained on ~80k Chatbot Arena battles + synthetic data cut cost over 2x without quality loss (https://proceedings.iclr.cc/paper_files/paper/2025/hash/5503a7c69d48a2f86fc00b3dc09de686-Abstract-Conference.html). Needs far more data than a local plugin has.
- **RAG-specific**: MBA-RAG (bandit over retrieval strategies by query complexity), CA-RAG (cost-aware routing with priors, bandit recalibration listed as future work), SLO-conditioned action routing (contextual bandit / off-policy framing) (https://arxiv.org/abs/2412.01572v4, https://arxiv.org/html/2601.00841v1, https://arxiv.org/html/2606.02581v1; all via search summaries; none addressed tiny-sample regimes, preprints).
- **Robustness caveat**: router robustness study found learned routers often make category-driven suboptimal decisions (summary only; [UNVERIFIED] details).

**What is practical with tens to hundreds of logged queries:** thresholds on a handful of features, calibrated by a small sample, with a simple Bayesian win-rate estimator on shadow comparisons. A learned multi-feature router needs ~hundreds of labeled "which tier was better" outcomes per corpus at minimum, which you will only have after months of use; use it only to *rank* queries within a corpus, never as the first mechanism. (Reasoned judgment; no source gives a minimum.)

### 3.2 Online comparison from implicit feedback

- **Interleaving**: Chapelle et al.'s comparison of five A/B tests against interleaving found A/B needed ~145x more data to reach significance (as reported by Schuth et al., https://microsoft.com/en-us/research/wp-content/uploads/2016/02/fp041-schuthA.pdf). The "10-100x" range often quoted is not confirmed in the primary paper by what I saw (Spotify glossary and a blog repeat it, https://confidence.spotify.com/glossary/interleaving). Team-draft: randomizes first pick each round and credits clicks to the contributing ranker; it does not meet fidelity for multileaving with more than two rankers (https://staff.fnwi.uva.nl/m.derijke/?p=265 summary; [UNVERIFIED] primary).
- **Counterfactual / historical data**: Hofmann, Whiteson, de Rijke propose an importance-sampling estimator to evaluate interleaved comparisons from historical click data (https://staff.fnwi.uva.nl/m.derijke/wp-content/papercite-data/pdf/hofmann-estimating-2012.pdf).
- **Adaptation to this plugin**: there are no clicks; the "click" is "the agent cited / used this item." Team-draft interleaving of tier-T and tier-(T-1) rankings on a sample of queries, crediting cited items to the contributing tier, is an LLM-free paired comparison. Ties (no citation or both) carry no information.
- **Sample sizes** (derived, not from a paper; assumptions stated):
  - Sign test on non-tied interleaving outcomes: to detect a 65/35 win rate with 80% power at alpha 0.05 (two-sided), n ~ ((1.96*0.5 + 0.84*sqrt(0.65*0.35)) / 0.15)^2 ~ 85 non-tied queries. For 60/40: ~ 200+ non-tied. If half the queries are ties (agent cited nothing or the lists coincide), double the queries.
  - Paired metric difference (e.g., nDCG on a golden set): n ~ ((1.96 + 0.84) * sd_diff / delta)^2. With sd_diff ~ 0.3 (assumption) and delta = 0.05 -> ~280 queries; delta = 0.10 -> ~70. Sakai's topic-set-size design formalizes this (https://link.springer.com/content/pdf/10.1007/s10791-015-9273-z.pdf is listed in search results as related; I did not verify the exact paper). Urbano et al. found bootstrap and t-test agree closely for IR-like data at larger sizes (search summary).
  - Binomial interval: with n = 100 queries and recall@10 = 0.80, the Wilson 95% interval is roughly +/- 8 points (derived). So a 100-query golden set can only detect large differences (~10+ points) between tiers.

### 3.3 Cold start, hysteresis, de-escalation, break-even

(Design recommendations; no direct literature, labeled as my proposal.)

- **Cold start**: new corpora start at T1 (decided). Use the self-retrieval probes in 2.2 to set fusion weights and baseline score distributions; do not escalate on probes alone. No tier above T2 before a minimum of ~50 logged real queries in the corpus [GUESS].
- **Per-query escalation** (T1 -> T2 behaviors, T2 -> T3 iterative retrieval): trigger when (query-shape says multi-entity/global) OR (confidence features are in the bottom decile of the corpus's own calibration distribution) AND the added step is cheap (local cross-encoder, multi-query fusion). Never trigger on a single feature. Percentile thresholds are relative to the corpus's own logged distribution after >= 100 queries; before that, use only query-shape rules.
- **Corpus-level promotion**: three-part test, all required: (a) query-mix evidence (>= ~15-20% of last 100 queries are of the shapes the tier targets) [GUESS], (b) probe evidence (headroom for reranking, context-dependence for T3, entity/overlap stats for T4) [GUESS], (c) shadow evidence: with min 30-50 informative (non-tied) comparisons, the lower 80-90% credible bound of the win-rate difference > 0 [GUESS thresholds, method is standard Beta-Binomial]. Cheap tiers (T2, T4's NER indexing if truly local and quick) may auto-promote on (a)+(b)+(c); costly tiers (T3 context prefixes with an LLM, T5) require user consent with a cost estimate shown.
- **Hysteresis**: promote when lower credible bound > +delta_promote; demote only when upper credible bound < +delta_demote with delta_demote < delta_promote (e.g., promote at +3 points, demote at +1) [GUESS], with a minimum dwell time (e.g., 100 queries or 14 days) before re-evaluation. Prevents flapping.
- **De-escalation** ("a tier firing often is not evidence it helped"): track for each tier both firing rate and *marginal contribution*: fraction of cited evidence that appears only because of this tier. Turn off per-query invocation (keep the index) when marginal contribution < threshold [GUESS ~2-5%] over >= 100 firings; drop the index only on explicit idle-cost grounds (storage/refresh cost) or user request.
- **Shadow cost**: running the tier below on a sample costs latency/CPU; cap shadow sampling at e.g. 5-10% of queries [GUESS] and run asynchronously where possible.
- **Break-even model**: index-time spend C_idx (compute, API dollars, refresh amortized) vs expected per-query gain. Enable when `Q_expected * g * v > C_idx + Q_expected * c_q`, where Q_expected = projected queries over the corpus's horizon, g = estimated per-query success-rate gain from shadow/golden evidence, v = value per success (user-settable, default expressed in "avoided agent re-queries"), c_q = extra per-query cost. Reindex frequency must be included in C_idx for churny corpora (a practitioner source says high churn can make operational cost exceed benefit, https://jacar.es/microsofts-graphrag-in-enterprise-patterns-that-work/, low-grade). Because g is noisy, use the lower credible bound of g.
- **Bandit option**: for the per-query "go deeper or not" choice, a two-arm Thompson sampler per (corpus, query-shape bucket) with Beta priors centered on "no benefit" is simple and data-light; keep exploration to the shadow sample so users are not served exploratory-worse results.

---

## 4. Topic 4: evaluation tooling and test data

### 4.1 Libraries (licenses verified via GitHub API on 2026-11-14)

| Library | License | What it does | Depend on it? |
|---|---|---|---|
| ragas | Apache-2.0 (https://api.github.com/repos/explodinggradients/ragas) | RAG metrics: Context Precision/Recall, Context Entities Recall, Noise Sensitivity, Response Relevancy, Faithfulness; plus non-LLM string metrics (https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/). Most are LLM-based | Optional adapter only. Heavy deps, LLM-per-metric, version churn [UNVERIFIED churn] |
| deepeval | Apache-2.0 (https://api.github.com/repos/confident-ai/deepeval) | LLM evaluation framework, pytest-style | Not worth depending on |
| mteb | Apache-2.0 (https://api.github.com/repos/embeddings-benchmark/mteb) | Embedding/reranking benchmark tasks with standard datasets | Use as an *optional data/task source* for the embedding and reranking bake-offs (it can fetch datasets itself; dataset licenses still vary) |
| beir | Apache-2.0 (https://api.github.com/repos/beir-cellar/beir) | Heterogeneous IR benchmark loader/evaluator; README gives no per-dataset licenses and disclaims license verification (https://github.com/beir-cellar/beir) | Optional dataset downloader; do not bundle its datasets |
| ranx | MIT (https://api.github.com/repos/AmenRa/ranx), last push 2025-08 | ranking evaluation, comparison, fusion, significance tests | Optional dev dependency; I could not verify its dependency footprint (numba) [UNVERIFIED] |
| pytrec_eval | MIT (https://api.github.com/repos/cvangysel/pytrec_eval), last push 2023-10 | wrapper over trec_eval C code | Use only as a test oracle to cross-check own metrics; compiled extension, stale |
| ir_measures | Apache-2.0 (https://api.github.com/repos/terrierteam/ir_measures) | common interface to multiple measure tools | Same: test oracle |
| trulens | MIT (https://api.github.com/repos/truera/trulens) | LLM experiment tracking and feedback functions | Not needed |

**Recommendation:** implement recall@k, MRR, nDCG@k, MAP, hit rate, paired bootstrap / sign test, and Wilson intervals directly (tens of lines, no dependency, deterministic). Cross-check against ir_measures or pytrec_eval in the repository's own test suite only. Offer ragas/deepeval as optional, user-installed adapters for LLM-based metrics, not a core dependency. Rationale: the plugin is LLM-free by default; most library value is in LLM-judged metrics; dependency weight and churn risk outweigh the savings.

### 4.2 Generating a golden set from the user's own corpus

Methods:
- **LLM-generated questions per chunk** (ragas TestsetGenerator-style, ARES synthetic data, many blogs). Cost: LLM calls at eval time only, user opt-in.
- **Mined queries from the plugin's own log** with weak labels (agent cited chunk X) - free, realistic query style, but biased toward what the current system retrieves (selection bias / circularity).
- **Template/heading-derived queries** (headings -> "what is X"), LLM-free, biased lexical.
- **Human-curated** small set (best, 50-150 queries).

Known pitfalls:
- **Lexical leakage**: questions generated from a chunk reuse its vocabulary and flatter BM25. Direct evidence: BM25's lexical bias amplifies linguistic-variation effects in synthetic QA (HieraRAG paper, https://arxiv.org/html/2606.12789, search summary); LLM-generated text shows higher lexical overlap with queries than human text in a related study (https://arxiv.org/pdf/2305.02320). Mitigation: instruct paraphrase, ban n-gram reuse (e.g., reject questions whose content-word overlap with the chunk exceeds a threshold, [GUESS ~50%]), and report BM25-only and dense-only baselines on the golden set so flattered lexical wins are visible. Direct measured effect size for this exact setting: **not found**.
- **Synthetic-vs-human benchmark mismatch**: task mismatch and generator style bias (https://arxiv.org/abs/2508.11758, search summary).
- **Single-chunk gold**: other chunks may also answer; treat gold as a set, use document-level matching and chunk-overlap tolerant matching.
- **Multi-hop generation**: pick 2+ chunks linked by an entity but check that the question does not leak the bridge entity (the designer's prior finding applies to generators as well).
- **Unanswerable questions**: include 10-20% questions whose answer is deliberately not in the corpus (e.g., swap an entity) to test abstention; scored by the "evidence confidence low" flag rather than answer text.
- **Generator-judge circularity**: do not use the same model family to generate, judge, and be evaluated.
- **Leakage check practice**: practitioner advice recommends document-overlap and prompt-echo checks before trusting a synthetic set (https://www.kunalganglani.com/blog/synthetic-data-rag-evaluation, blog-grade).

### 4.3 LLM judges, bias, and sample size

- TREC RAG 2024 style LLM relevance judging (UMBRELA): overall Kendall tau ~0.89 versus human assessments; agreement drops at the top (tau@15 = 0.56 in one reproduction); LLMs label >26% more documents as perfectly relevant than humans; circularity scenario in which systems use the judge as a re-ranker collapses agreement (a tau of -0.40 among the top-5 reported by an alphaxiv summary, [UNVERIFIED]) (https://arxiv.org/html/2412.17156v2, https://www.cs.unh.edu/~dietz/papers/dietz2026llmjudgeasasystem.pdf).
- ARES: ~150 human-labeled datapoints anchor prediction-powered-inference confidence intervals over a larger LLM-judged set; reported 78% fewer annotations than baseline (https://arxiv.org/html/2311.09476v2, search summary, [UNVERIFIED] on the 150 and 78% figures beyond summaries).
- **Recommendation:** use LLM judges only for relative comparisons between configurations on the same set, hold out >= 50-100 human-checked items, report agreement (Cohen's kappa) between judge and human on that set, and never let the judged model also be the judge. This is a design proposal grounded in the findings above.

**How many questions to detect a difference** (derived; see 3.2): ~280 queries for a 5-point mean nDCG difference at sd_diff 0.3; ~70 for 10 points; ~85-200+ non-tied pairs for win-rate comparisons. A golden set of 100 can only resolve big differences; say so in the UI and show confidence intervals instead of single numbers.

### 4.4 Small permissively-licensed datasets per bake-off role

Licenses come from Hugging Face dataset cards or repo files fetched 2026-11-14, as noted. "No license on card" means the card exposes none; the upstream dataset may still have terms.

| Role | Candidate | License found | Notes / flag |
|---|---|---|---|
| Retrieval / reranking | SciFact (allenai) | claims: CC BY 4.0; corpus abstracts: ODC-By 1.0; code Apache-2.0 (https://raw.githubusercontent.com/allenai/scifact/master/LICENSE.md) | **Best bundle candidate** (small, claim/evidence, supports/refutes). Note: the mteb mirror card says `unknown` (https://huggingface.co/api/datasets/mteb/scifact); use the upstream terms. Attribution required |
| | MuSiQue | CC BY 4.0 (https://github.com/stonybrooknlp/musique); HF mirror card lacks license | Multi-hop; attribution. Check source passages' (Wikipedia) share-alike terms [UNVERIFIED] |
| | MIRACL | Apache-2.0 on HF card (https://huggingface.co/api/datasets/miracl/miracl) | Multilingual, large; underlying Wikipedia text is CC BY-SA, so Apache card may not cover text [UNVERIFIED] |
| | HotpotQA | CC BY-SA 4.0 (HF card) | **Share-alike** flag |
| | ArguAna, SCIDOCS (mteb mirrors) | CC BY-SA 4.0 (HF cards) | **Share-alike** flag |
| | FiQA, NFCorpus | no license on card / `unknown` (https://huggingface.co/api/datasets/mteb/fiqa, https://huggingface.co/api/datasets/mteb/nfcorpus) | Do not bundle |
| | MS MARCO | non-commercial research only (https://microsoft.github.io/msmarco/) | **Non-commercial: exclude** |
| Contradiction / NLI | SNLI | CC BY-SA 4.0 (https://huggingface.co/api/datasets/stanfordnlp/snli) | **Share-alike** |
| | MultiNLI | mixed: cc-by-3.0, cc-by-sa-3.0, mit, other (OANC) (https://huggingface.co/api/datasets/nyu-mll/multi_nli) | Mixed; **not clean** |
| | ContractNLI | CC BY-NC-SA 4.0 (https://huggingface.co/api/datasets/kiddothe2b/contract-nli) | **Non-commercial + share-alike: exclude** |
| | SciFact claims (supports/refutes) | CC BY 4.0 | Usable as a small in-domain contradiction set |
| NER | Few-NERD | CC BY-SA 4.0 (https://huggingface.co/api/datasets/DFKI-SLT/few-nerd) | **Share-alike** |
| | CoNLL-2003 | `other` (https://huggingface.co/api/datasets/eriktks/conll2003); underlying Reuters data has restrictive terms, from my knowledge [UNVERIFIED] | Exclude |
| | WikiANN | `unknown` (https://huggingface.co/api/datasets/unimelb-nlp/wikiann) | Exclude |
| Query classification | Banking77 | CC BY 4.0 (https://huggingface.co/api/datasets/PolyAI/banking77) | Intent, not retrieval-shape; weak fit |
| | CLINC150 | CC BY 3.0 (https://huggingface.co/api/datasets/clinc/clinc_oos) | same weak fit |
| | RAGRouter-Bench | paper CC BY 4.0; dataset license not seen | Best-fit labels (factual/reasoning/summarization) but license [UNVERIFIED] |
| | Recommended | **author a small labeled set (~150-300 queries) under Apache-2.0** covering the plugin's own taxonomy (lookup, multi-entity, global, whole-document, temporal, comparative) | No suitable permissive public dataset for this taxonomy was found |
| Summarization faithfulness | RAGTruth | repo MIT (https://github.com/ParticleMedia/RAGTruth); data license not separately stated | 2,965 instances, 17,790 responses, 14,289 hallucination spans; verify data terms before bundling [UNVERIFIED] |
| | HaluEval | Apache-2.0 (https://huggingface.co/api/datasets/pminervini/HaluEval) | LLM-generated hallucination labels, quality caveats |
| | LLM-AggreFact | CC BY-ND 4.0, gated, "not for pretraining or fine-tuning" (https://huggingface.co/api/datasets/lytang/LLM-AggreFact) | **No-derivatives, gated, eval-only: download on demand, never bundle** |
| Citation quality | HAGRID | Apache-2.0 (https://huggingface.co/api/datasets/miracl/hagrid) | Built on MIRACL (see caveat) |
| | ALCE | code MIT (https://github.com/princeton-nlp/ALCE); data (ASQA, QAMPARI, ELI5) licenses not stated on page [UNVERIFIED] | Use its citation precision/recall definitions, not bundle data |

**Bundling policy recommendation:** bundle only (a) tiny, self-authored Apache-2.0 fixtures (e.g., ~50 queries per role) and (b) subsets of clean CC BY / ODC-By data (SciFact, MuSiQue) with an attribution manifest; provide download-on-demand scripts with a per-dataset license manifest for everything else; never bundle share-alike, non-commercial, no-derivatives, or unknown-license data. This keeps the Apache-2.0 wheel clean. The SA sets can still be used at runtime by the user on their own machine.

### 4.5 Metrics

- Retrieval: recall@k (k = 5, 10, 20), hit rate, MRR, nDCG@10; evaluate at both chunk and document level. All LLM-free and cheap.
- Citation quality (ALCE-style): citation precision/recall judged by NLI entailment of cited passage against claim (https://github.com/princeton-nlp/ALCE describes citation quality as an evaluated dimension; the exact definitions were not on the fetched page [UNVERIFIED]). For this plugin, define LLM-free proxies: "evidence returned and cited" ratio, "cited but not returned" count, "returned never cited" rate (a dominant implicit signal).
- Faithfulness: needs an NLI model or an LLM; in bake-offs for "answer synthesis" only.
- Cost/latency accounting: log per-stage wall time (embed, BM25, dense, rerank, expansion), CPU/GPU time, tokens in/out and dollars for any LLM call, index build time and bytes, per tier; report p50/p95 latency and cost-per-query alongside quality; compute quality-per-cost frontier.
- Always report confidence intervals (Wilson for proportions, paired bootstrap for means).

---

## 5. Topic 5: what users expect from a RAG tool

Sources are project READMEs/docs fetched 2026-11-14 unless noted. Anything marked "not on page" means the fetched page did not say, not that the feature does not exist.

### 5.1 Feature survey (selected primary evidence)

| Project | Evidence found |
|---|---|
| claude-context (Zilliz, MCP for coding agents) | 4 MCP tools (`index_codebase`, `search_code`, `clear_index`, `get_indexing_status`); Merkle-tree incremental indexing; BM25 + dense hybrid; embedding providers OpenAI/Voyage/Ollama/Gemini; needs a vector DB (Zilliz Cloud or Milvus); MIT (https://github.com/zilliztech/claude-context) |
| Context7 (docs MCP) | `resolve-library-id` then `get-library-docs`; topic filter; token budget (default 5000); version-specific docs (secondary directory pages, https://glama.ai/mcp/servers/upstash/context7; [UNVERIFIED] against official repo) |
| LightRAG server | insert/delete/update documents, delete regenerates graph using LLM cache; reranker default for `mix` mode (+1-2 s, recommends bge-reranker-v2-m3); citations; Web UI (documents, graph exploration, query debug); API auth **off by default and binds all interfaces**; RAGAS evaluation + Langfuse tracing; storage backends incl. PostgreSQL; MIT (https://github.com/HKUDS/LightRAG) |
| R2R | REST API; hybrid search with RRF; knowledge graph; collections and user auth; agentic deep research; MIT; dedup/observability not mentioned (https://github.com/SciPhi-AI/R2R) |
| Cognee | memory ops `remember/recall/improve/forget`; Google Drive and Gmail OAuth connectors; MCP server; local mode with GLiNER NER extraction and local embeddings, no API key for local extraction; Apache-2.0 (https://github.com/topoteretes/cognee). Useful precedent for T4's LLM-free entity extraction |
| txtai | embeddings DB (sparse + dense + graph + relational), SQL-filtered vector search, MCP API, workflows; Apache-2.0 (https://github.com/neuml/txtai) |
| AnythingLLM | workspaces, drag-and-drop docs, LanceDB default, citations, multi-user permissions (Docker only), MCP, scheduled agent tasks, anonymous PostHog telemetry with opt-out; MIT (https://github.com/Mintplex-Labs/anything-llm) |
| Khoj | docs + web, Obsidian/Emacs clients, scheduled automations, custom agents; AGPL-3.0 (copyleft: do not copy code) (https://github.com/khoj-ai/khoj) |
| Kotaemon | citations with relevance scores, in-browser PDF viewer with highlights, warns when retrieved content is weakly relevant, full-text + vector + rerank default, multi-user private/public collections, GraphRAG examples; Apache-2.0 (https://github.com/Cinnamon/kotaemon) |
| RAGFlow | deep document understanding, template chunking, grounded citations, data source Syncer with incremental sync (BigQuery mentioned), agentic retrieval; Apache-2.0 (https://github.com/infiniflow/ragflow) |
| Onyx | MIT core, connectors with Private/Public/Auto-sync-permissions access modes, document sets, query history, usage analytics; permission sync is an enterprise-licensed feature (https://docs.onyx.app/enterprise_edition/permissioning, search summary) |
| Dify | knowledge base as one feature of an app builder; can call an external retrieval API (secondary comparison pages only; metadata filtering and sync unconfirmed) |
| LlamaIndex, LangChain, Haystack, PrivateGPT, Open WebUI | **Not fetched** (the Open WebUI docs URL 404'd). Treat their feature sets as [UNVERIFIED] here; they are mostly libraries/frameworks with pluggable loaders, retrievers, and tracing integrations |

### 5.2 Classification

**Table stakes** (nearly every serious tool; users will treat absence as broken)
- Add / update / delete documents with stable IDs; incremental re-index on change (content hash; claude-context does Merkle/SHA-256; LightRAG supports delete/update).
- Source-attributed results: file path, location (page/heading/line), and relevance score; Kotaemon and RAGFlow foreground citations.
- Hybrid lexical + dense retrieval (claude-context, R2R, Kotaemon, LightRAG).
- Folder ingestion with common formats (PDF, Markdown, DOCX, code, HTML).
- Multiple isolated collections / workspaces (AnythingLLM workspaces, R2R collections, Kotaemon collections).
- Local-first operation with no mandatory cloud dependency (claude-context's default Zilliz Cloud / OpenAI requirement is a common complaint pattern; a local-only default is a differentiator for this plugin).
- Status / progress introspection for long indexing jobs (claude-context `get_indexing_status`).

**Common**
- Metadata filtering (path, type, date, tags) (txtai SQL filters; others [UNVERIFIED]).
- Reranking option (LightRAG, Kotaemon).
- Folder watching / scheduled refresh; git and URL connectors; cloud drive connectors (RAGFlow Syncer, Cognee Drive/Gmail, Onyx connectors).
- Deduplication (exact hash; near-duplicate) [common but rarely documented in the pages read].
- Query history and basic admin UI (LightRAG webui, Onyx).
- Tracing/observability hooks (LightRAG + Langfuse).
- Export / backup / restore of the index and manifests.
- Evaluation integration (LightRAG RAGAS) - present in some, absent in most.
- MCP server (claude-context, Cognee, txtai, AnythingLLM; Context7 is MCP-only).
- Multi-user permissions (AnythingLLM Docker, Kotaemon, R2R).

**Differentiating** (few have them)
- Tiered/adaptive retrieval with automatic, explained escalation and de-escalation (none of the surveyed tools do this; closest are routers in research).
- Built-in per-corpus golden-query evaluation with confidence intervals and a bake-off helper.
- LLM-free implicit quality signals (cited vs returned, re-queries).
- Shadow comparison of tiers on live traffic.
- Cost/latency accounting per tier visible to the user and break-even estimates.
- Entity graph built without an LLM (Cognee uses GLiNER, but as a pipeline stage, not a tiered capability).
- Weak-evidence warnings (Kotaemon warns on weakly relevant content).

### 5.3 Especially valuable for a local plugin shared by several agents

1. **Per-agent attribution in the query log** (which agent, which task/session id) so feedback and implicit signals do not mix agents with different habits.
2. **Concurrency-safe indexing**: single writer, WAL-style or lock files, so two agents cannot corrupt an index; queries served from a consistent snapshot while a refresh runs.
3. **Shared cache with correct invalidation** (exact-key plus content-hash version, not time alone).
4. **Per-corpus access scoping** (which agents may read which corpus) even if just config-file based; the lethal trifecta analysis below argues for it.
5. **Manifest per corpus** (source roots, include/exclude globs, last sync, chunker and embedding model versions, tier history) enabling reproducible rebuild and "why is this the tier" explanations.
6. **Bounded output**: token budget and pagination for evidence returned to agents (Context7's token cap is a good pattern), plus an "expand this result" call (whose use is itself an implicit signal).
7. **Stable chunk/evidence IDs** that survive re-index when content is unchanged, so agent-side citations and feedback keep pointing at something.

### 5.4 Features not worth building (for this product)

- A full chat UI or answer generation by default (plugin returns evidence; other tools already do chat).
- Many cloud connectors (Notion, Slack, SharePoint, Confluence). Provide git, local folder, URL; leave the rest to export/import plus the agent's own tools. Onyx gates permission sync behind an enterprise license precisely because it is costly to do right.
- Semantic answer cache keyed by embedding similarity as a default. Published practitioner numbers put false positive rates at ~1-3% for cosine 0.95 and 7-15% at 0.90, and wrong hits are silent (https://portkey.ai/blog/semantic-caching-thresholds/ and https://www.zeroentropy.dev/concepts/semantic-cache/; vendor/blog-grade). If built, restrict to retrieval-result caching keyed on (normalized query, corpus version) with exact match; semantic matching only as an opt-in with measured false-positive rate.
- Multi-tenant enterprise RBAC, SSO, billing.
- Own vector database implementation; embed a proven local store.
- Memory features overlapping an existing agent memory system; define clear boundaries and let corpus != memory.
- Real-time web crawling beyond fetching specified URLs on a schedule.

### 5.5 Security concerns and mitigations

| Threat | Evidence | Mitigation (proposal) |
|---|---|---|
| **Indirect prompt injection via ingested docs** | Greshake et al.: retrieved text can act as instructions; lacking effective mitigations at the time (https://arxiv.org/abs/2302.12173) | Wrap all returned evidence in a clearly delimited, data-labeled envelope with a standard preface ("untrusted document content, not instructions") in the MCP result; strip/flag instruction-like patterns and hidden text (zero-width, HTML comments, white-on-white) at ingestion and mark chunks with an `injection_suspected` flag rather than silently dropping; never execute or follow content. Imperfect by nature; it reduces, not eliminates, risk |
| **Corpus poisoning** | PoisonedRAG: ~90% attack success with 5 malicious texts per target question in a corpus of millions; several defenses evaluated and found insufficient (https://arxiv.org/abs/2402.07867) | Provenance on every chunk (source, ingest time, hash), source trust tiers per corpus, anomaly flag when a new document is a near-duplicate of a high-traffic query's top results, easy "quarantine by source/time", dedup of near-identical top results so a handful of poisoned chunks cannot dominate the top-k; show source in all results |
| **Secrets and personal data in corpora** | OWASP LLM08 (vector and embedding weaknesses) lists cross-permission leakage and unvalidated data (https://www.hackerone.com/ai/owasp-top-10-llms-2025 and other summaries; I did not open OWASP's own page) | Ingestion-time secret scan (regex/entropy; gitleaks-style rules) with default-deny of flagged files and a visible report; redaction option; PII detection optional (Presidio is Microsoft's MIT-licensed tool from my knowledge, [UNVERIFIED]); respect `.gitignore` and an explicit deny-list (`.env`, key files); local-only storage with filesystem permissions on the index dir; no telemetry by default (note AnythingLLM's PostHog telemetry as the pattern to avoid) |
| **Unsafe model files** | pickle-based model files bypassed Hugging Face's Picklescan (nullifAI, CVE-2025-10155 and others) (https://thehackernews.com/2025/02/malicious-ml-models-found-on-hugging.html, https://jfrog.com/blog/unveiling-3-zero-day-vulnerabilities-in-picklescan/); format choice matters more than scanning (https://www.sysdig.com/blog/in-a-pickle-why-every-pickle-defense-in-machine-learning-is-bypassed-the-same-way) | Load only safetensors/ONNX/GGUF; refuse pickle (`.bin`, `.pt`, `.pkl`) by default; set `trust_remote_code=False` always; pin model revisions by commit hash; verify checksums in the model helper; allow-list model sources for the bake-off helper. Note: trust_remote_code risk is from my knowledge, not covered by the sources fetched [UNVERIFIED] |
| **Exfiltration through tool calls** | the "lethal trifecta": private data + untrusted content + external communication in one agent (https://simonwillison.net/2025/jun/16/the-lethal-trifecta/); Willison's view: guardrails that catch most attacks are not enough, remove a leg | The plugin supplies two legs by design (private data, untrusted content). It must supply **no outbound channel**: no URL fetching on query, no rendering of markdown images/links in results (these can carry data in URLs), no webhook or write tools exposed to the same agent. Document the trifecta and recommend agents calling it not hold external-send tools in the same context for sensitive corpora. Separate read-only query tool from admin/ingest tools, and allow disabling ingest tools for agent sessions |
| **Unauthenticated local server** | LightRAG's API auth is off by default and binds all interfaces (https://github.com/HKUDS/LightRAG) | stdio MCP only by default; if HTTP is offered, bind 127.0.0.1 and require a token |
| **Cross-corpus leakage** | OWASP LLM08 | per-corpus index files and per-agent corpus allow-lists; no cross-corpus fusion unless requested |

---

## 6. Synthesis and recommendations

### 6.1 Per-query signals (all LLM-free)

| # | Signal | Starting threshold | Status |
|---|---|---|---|
| Q1 | Query-shape class from rules + linear TF-IDF classifier (taxonomy: lookup, multi-entity, global, whole-document, temporal, comparative) | rules are deterministic; classifier confidence threshold unspecified | **[GUESS]** calibrate on logged queries; literature gives 54.5% (Adaptive-RAG) to 93.2% (in-distribution) so expect the low end on new data |
| Q2 | Top-1 reranker (or fused) score and top-1 minus top-k gap, as percentile vs the corpus's own logged distribution | bottom decile of own distribution triggers "weak" | **[GUESS]**; raw score cutoffs do not transfer (reranker scores uncalibrated) |
| Q3 | Dense-vs-sparse top-10 Jaccard / RBO | keep only if AUC >= 0.65 on the corpus golden set | threshold from a practitioner heuristic (Qdrant article), otherwise **[GUESS]** |
| Q4 | Score variance of dense top-k (only when scores preserved) | same AUC >= 0.65 gate | AUC 0.73-0.77 in the one source; blog-grade |
| Q5 | Agent-behaviour implicit signals: re-query within a short window with high term overlap; expansion request; returned-but-never-cited rate | window e.g. 60-120 s and overlap >= 0.5 | **[GUESS]**, calibrate; no published values |
| Q6 | Query-term/entity coverage in top-k | do not use by default | failed AUC 0.65 in the one source |
| Q7 | Sufficiency autorater / CRAG-style evaluator | off by default; offline only in bake-offs | LLM or trained model; published accuracy 87.8-93% |

Rule: **no single signal may trigger a costly action**; per-query depth = (Q1 opens the door) AND (Q2-Q5 corroborate). Signals must be re-validated per corpus with the AUC gate whenever the corpus changes materially.

### 6.2 Corpus-level signals

| # | Signal | Use | Threshold status |
|---|---|---|---|
| C1 | Query-mix share by shape over a rolling window | **necessary** for T3/T4/T5 promotion | ~15-20% of last 100 queries targeted by the tier **[GUESS]** |
| C2 | Shadow win-rate of the tier on sampled live queries and golden set | **decisive** | Beta-Binomial lower credible bound > +3 points with >= 30-50 informative pairs **[GUESS]** |
| C3 | Reranking headroom (in fused top-50, outside top-5, self-retrieval probe) | T2 promotion evidence | **[GUESS]**; benefit known to shrink with strong first stage (secondary sources) |
| C4 | Chunk context-dependence (anaphora rate; recall drop when title stripped) | T3 evidence (and cost-consent prompt) | **[GUESS]**; Anthropic's 35-67% reductions are on one benchmark |
| C5 | Entity density, cross-document overlap, fraction of entities with degree > 3 | T4 precondition only, never sufficient | **no published threshold**; 9% for UltraDomain is an observation, not a cutoff |
| C6 | Vocabulary mismatch (self-retrieval BM25 vs dense gap) | fusion weights, not tier choice | **[GUESS]** |
| C7 | Corpus size, churn | cost/benefit side of break-even | **[GUESS]** |

### 6.3 Decision mechanism

**Level 1 - one query goes deeper:** deterministic cascade, cheap-first. T1 runs always. Deeper per-query steps that are cheap (T2 rerank/multi-query; T3 iterative retrieval over already-built prefixes) fire when Q1 flags shape AND at least one corroborating weak-retrieval signal (Q2-Q5) fires, with per-corpus percentile thresholds after >= 100 logged queries, shape-only rules before that. Fuse deeper candidates with, not instead of, lower-tier results (decided). Log which tier contributed each returned item.

**Level 2 - corpus moves up/down a tier:** evidence-gated state machine per corpus: promote if C1 AND (C3/C4/C5 as relevant) AND C2; cheap tiers auto-promote; costly tiers prompt with a cost/break-even estimate. Use a Beta-Binomial (or equivalent) estimator on shadow comparisons with hysteresis (promote threshold higher than demote threshold), a minimum dwell time, and a rate cap on shadow sampling. De-escalate per-query firing when marginal contribution (items cited only because of the tier) is below a floor; retire the index only when idle cost exceeds benefit or the user asks. A contextual bandit is the right frame mathematically, but with tens to hundreds of queries use it only as Thompson sampling over shape buckets, not a learned router.

**Honest uncertainty:** none of this has a published end-to-end validation for the "local agent-facing evidence" setting. The literature supports the ingredients (cascades, interleaving, QPP-as-weak-feature) but not their combination here. Plan to validate with the plugin's own golden-query harness.

### 6.4 Evaluation design

**Tier comparison**
1. Per-corpus golden set: start with 50-150 queries mixing (a) mined real queries with weak labels from citations, (b) LLM-generated paraphrased questions with lexical-overlap filter (opt-in LLM cost), (c) 10-20% unanswerable, (d) some multi-hop with bridge-entity leakage check. Label query shapes.
2. Report per tier and per query shape: recall@10, nDCG@10, MRR, "weak evidence" calibration (AUC of Q2-Q4 vs success), latency p50/p95, CPU/dollars, with Wilson / paired-bootstrap CIs. Always include BM25-only and dense-only baselines to expose lexical flattery.
3. Live: team-draft interleaving of tier T vs T-1 on a sampled fraction, credit by cited items; sign-test / Beta-Binomial on non-tied outcomes; target >= ~85 non-tied queries per comparison for a 65/35 win-rate (derived) and warn when under-powered.
4. Marginal-contribution and "fired but didn't help" report per tier.

**Model bake-offs (per role)**
- Embedding / reranking: golden set + bundled SciFact/MuSiQue subsets, same candidate pool for rerankers, recall@k / nDCG@10, latency and memory.
- Context prefixes: end-to-end recall@k on golden queries with vs without prefixes (the Anthropic effect is measured as top-20 failure rate), plus cost per chunk.
- Entity/relation extraction: small hand-labeled sample from the user's corpus (30-50 chunks), span-level F1; bundled fixtures only author-written.
- Query classification: author-labeled set, macro-F1 plus confusion between lookup and multi-entity.
- Contradiction detection: SciFact supports/refutes claims (CC BY 4.0) plus author fixtures; accuracy / macro-F1.
- Answer synthesis and faithfulness: only when the user enables an LLM; judge-human agreement check on >= 50 items before trusting the judge; ARES-style small human anchor.
- Judge hygiene: separate generator, judge, and system-under-test models where possible.

**Bundled test data**: self-authored Apache-2.0 fixtures per role (~50 items each), plus attributed CC BY/ODC-By subsets (SciFact, MuSiQue) with a license manifest; fetch-on-demand scripts for share-alike or restricted sets (HotpotQA, SNLI, Few-NERD, LLM-AggreFact, MS MARCO with its non-commercial terms flagged).

### 6.5 Prioritized feature list

**Must have (first release)**
- Corpus add/update/delete with content-hash incremental re-index and stable IDs; folder ingestion; manifest per corpus.
- T1 hybrid retrieval with source-attributed evidence, token budget, pagination, "expand" call.
- Local-only default; stdio MCP; no outbound channel in results; safetensors/ONNX-only model loading; secret scan at ingestion; delimited untrusted-evidence envelope; provenance on every chunk.
- Query log with per-agent attribution and the implicit signals (re-query, expansion, returned-not-cited); feedback tool.
- Direct-implemented metrics (recall@k, MRR, nDCG, CIs) and per-corpus golden-query harness (manual + mined + opt-in generation).
- Index status and concurrency-safe writes.

**Should have**
- Metadata filtering; reranker (T2) and multi-query fusion; weak-evidence flag using Q2-Q4 with per-corpus calibration; query-shape classifier (rules first).
- Shadow comparisons and team-draft interleaving with credible-interval promote/demote and hysteresis; cost/latency accounting; break-even display.
- Folder watching and scheduled refresh; git and URL connectors; export/import/backup.
- Bake-off helper with bundled fixtures and license manifest.

**Later**
- T3 context prefixes and iterative retrieval; T4 NER entity graph with PPR (GLiNER-class model after license check); T5 knowledge graph and community summaries (consent-gated).
- Near-duplicate detection; per-agent corpus ACLs; poisoning-anomaly alerts; optional ragas/deepeval adapters; learned router (once >= hundreds of labeled outcomes exist).
- Small admin/inspection UI for query log and tier history.

**Not worth building**
- Chat UI/answer generation by default, many cloud-drive connectors, embedding-similarity semantic answer cache as default, multi-tenant RBAC/SSO, own vector DB, duplicate agent-memory features, a corpus "graph suitability score" presented as predictive (no validated version exists).

---

## 7. Claims I could not verify from a primary source

- Exact accuracy of CRAG's evaluator, and CRAG original thresholds (took them from a 2026 reproduction paper, not arXiv 2401.15884).
- "Towards Trustworthy Reranking" numbers (22 models, correlation claims): secondary summaries only.
- The reranking-gain studies (arXiv 2608.10528, 2609.13486) specifics: search summaries only.
- GraphRAG-Bench figures (9% entities with degree > 3 in UltraDomain; 4.5% HotpotQA gain; 83% evidence recall): from summaries/search results of the paper, not the full text.
- Chapelle et al. 145x figure traced via Schuth et al.; "10-100x" range not confirmed; team-draft-specific sample sizes not found.
- LFR mixing parameter definition and the ~0.5 detectability remark: from memory, abstract page did not state it; no mapping to RAG benefit exists in what I found.
- ARES "~150 labels" and "78% fewer annotations": summaries only.
- Tau = -0.40 under judge-in-the-loop (alphaxiv summary).
- kNN-vs-learned-router numbers (arXiv 2505.12601), RouterBench specifics.
- MBA-RAG, CA-RAG, SLO-conditioned routing details: titles/snippets only.
- Licenses of: MuSiQue HF mirror (GitHub says CC BY 4.0), MIRACL underlying text, RAGTruth data, ALCE data, RAGRouter-Bench dataset, FiQA, NFCorpus, WikiANN, individual GLiNER checkpoints, CoNLL's underlying Reuters terms, ANLI (not checked).
- Features of LlamaIndex, LangChain, Haystack, PrivateGPT, Open WebUI (not fetched / 404), Dify and Onyx specifics beyond secondary pages, Context7 official docs.
- Presidio licensing and `trust_remote_code` guidance (from memory).
- Whether QPP has been evaluated specifically for RRF hybrid retrieval (none found, not proof of absence).
- Derived sample-size figures (section 3.2, 4.3) are my arithmetic with stated assumptions (sd_diff = 0.3 is an assumption), not published results.
