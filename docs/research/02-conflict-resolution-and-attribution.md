# Research 02: Conflict resolution between retrieved sources, and attribution / traceability

Date of research: 2026-11-14. Audience: design of a local, multi-corpus RAG MCP server (Apache-2.0, Python, CPU-only baseline, default output = attributed evidence package with conflicts flagged; see `docs/decisions/decision-log.md`, D-003, D-004, D-009, D-010).

## 0. How to read this report

- Every substantive claim has a URL next to it. Claims I read from a primary source (arXiv abstract or HTML page, ACL/AAAI page, GitHub README or LICENSE file, RFC, W3C spec, vendor docs) are stated plainly.
- `[SEARCH-SUMMARY]` means I only saw the claim in a search-result summary of the paper, not on the paper itself. Treat as probable, not confirmed.
- `[UNVERIFIED]` means I could not confirm it from a primary source. These are collected in section 10.
- `[INFERENCE]` means it is my engineering judgment or estimate, not something a source says.
- Patent status: I did not run a systematic freedom-to-operate search. Where I looked, results are given. "No patent found" means only that my limited search surfaced none. See section 9.
- Several 2026 arXiv papers are cited (IDs 26xx.xxxxx). Most are weeks to months old, un-peer-reviewed, and self-reported. I read their abstracts only.

---

## 1. Executive summary

### Topic A (conflict resolution)

1. **"Newest wins" is the right default for exactly one conflict type** (outdated vs current) and only when you know the two claims are about the same thing in the same scope. The literature treats "freshness" as one of several types with different desired behaviors; applying recency to the others is wrong. Google's taxonomy has five types (no conflict, complementary, conflicting opinions, freshness, misinformation), each with its own expected behavior (https://arxiv.org/html/2506.08500). A 2026 EMNLP paper lists six in-context conflict types: factual, inferential, temporal, granularity, perspective, ambiguity (https://arxiv.org/abs/2609.03148).
2. **Type classification is worth more than any single resolver.** Giving the model the gold conflict type improved expected-behavior adherence by about 24 points on average, but automatic type prediction topped out at 65.3% accuracy (https://arxiv.org/html/2506.08500). Design consequence: classify, but act on the label only above a confidence threshold, else fall back to surface-all.
3. **LLMs are not reliable arbiters on their own, and they over-weight recency.** Every LLM reranker tested promoted passages given newer injected dates, and date-only edits flipped more than 25% of pairwise preferences for LLaMA3-8B (https://arxiv.org/abs/2509.11353, details via search summary). Another 2026 study finds models follow recency more consistently than explicit reliability cues (https://arxiv.org/abs/2608.20116). So: do resolution deterministically outside the LLM, and pass the agent the resolved status plus provenance rather than raw dates and "credibility labels".
4. **Credibility/authority priors work, but mostly when injected deterministically or trained in.** Credibility-aware Generation needed fine-tuning to use credibility labels (https://arxiv.org/abs/2404.06809); a fact-checking study found adding source credibility significantly helps conflict resolution (https://arxiv.org/abs/2505.17762); reliability-aware RAG with weighted majority vote beat baselines under heterogeneous source reliability (https://arxiv.org/abs/2410.22954).
5. **Classical truth discovery (TruthFinder, CRH, LTM, KBT) assumes many sources making many overlapping claims.** A small local corpus rarely satisfies that. The survey says most methods start from uniform weights, so early behavior resembles voting (https://ar5iv.labs.arxiv.org/html/1505.02463). Transferable parts: source-reliability as a latent variable with priors, and copy/dependence discounting. Not transferable: unsupervised reliability estimation from tiny overlap.
6. **Consensus (majority vote, self-consistency, debate) is a corroboration signal, not a resolver.** Misinformation imbalance hurts all methods; MADAM-RAG degrades less but only reaches 34.4 EM on RAMDocs with Llama3.3-70B (https://arxiv.org/html/2504.13079). In personal/team corpora, duplicated and copied documents make "majority" meaningless unless duplicates are collapsed first.
7. **Non-resolution (surface every claim with provenance) is a first-class policy, not a failure.** It is the correct behavior for opinions and ambiguity per the taxonomies, and it matches D-003 (the calling agent writes the answer).
8. **Persisted human rulings are cheap, auditable, and have real precedent** (Wikidata ranks: preferred / normal / deprecated, with deprecated statements kept rather than deleted; https://www.wikidata.org/wiki/Help:Ranking).
9. **Per-corpus weights:** useful, but two distinct knobs. A *ranking bias* weight (federated-search lineage: CORI merging, weighted RRF) and a *conflict-resolution prior* (trust tier). Mixing them is the main pitfall. Section 6.

### Topic B (attribution)

1. In evidence-package mode, citations can be **exact by construction** (quote = byte-exact substring of stored extracted text; locator = offsets, page, bbox). The hard part is not generating citations but keeping locators valid across re-extraction, re-chunking, and source change.
2. Chunk-level provenance that existing parsers already give: Docling's `ProvenanceItem` has `page_no`, `bbox`, `charspan`, and `DocumentOrigin` has `mimetype`, `binary_hash`, `filename`, `uri` (primary source code, section 7). Unstructured gives `page_number`, `coordinates`, `parent_id`, `last_modified` (https://docs.unstructured.io/open-source/concepts/document-elements).
3. For synthesis mode: Anthropic's Citations API gives sentence-level `char_location` / `page_location` / `content_block_location` / `search_result_location`, with `cited_text` not counted toward output tokens, but it is incompatible with structured outputs (https://platform.claude.com/docs/en/build-with-claude/citations). Post-hoc checks are needed because citation correctness is not citation faithfulness: up to 57% of citations lacked faithfulness in one study (https://arxiv.org/abs/2412.18004).
4. Derived artifacts (summaries, RAPTOR nodes, KG entities, community reports) need an explicit derivation graph (PROV-style `wasDerivedFrom`) with input hashes. Real GraphRAG implementations get this wrong: Microsoft GraphRAG 3.2.0's incremental update ignored removed documents, leaving their text units, entities, relationships, and community reports retrievable (https://github.com/microsoft/graphrag/issues/2590).
5. Verifiable citations: W3C Web Annotation selectors (TextQuoteSelector with prefix/suffix + TextPositionSelector + State) are the established pattern for locators that survive document change (https://www.w3.org/TR/annotation-model/). Hash naming via RFC 6920 `ni:` URIs (https://www.rfc-editor.org/rfc/rfc6920). RFC 5147 `char=`/`line=` fragments only define `length` and `md5` integrity checks (https://www.rfc-editor.org/rfc/rfc5147).

### Biggest surprises

- LLMs treat dates as relevance signals; recency preference beats explicit reliability labels (sources above).
- A published, widely used GraphRAG release silently failed to delete removed documents (issue 2590).
- The best published conflict-type predictor was only 65.3% accurate.
- A 2026 paper (EvoTrustRAG) reframes the question from "which fact to trust" to "why do these conflict" (evolution vs manipulation vs unresolved), and chooses among keep-both-as-timeline, separate-as-suspect, or leave-visible (https://arxiv.org/abs/2608.07933). That is the same shape as the pluggable framework below.
- Several popular small NLI checkpoints carry licensing ambiguity from their training data (ANLI is CC BY-NC; section 9).

---

## 2. Taxonomies of conflict

| Source | Types | Notes |
|---|---|---|
| Xu et al. 2024, "Knowledge Conflicts for LLMs: A Survey" | context-memory, inter-context, intra-memory | Coarse; only inter-context is our concern. https://arxiv.org/abs/2403.08319 |
| ConflictBank (Su et al. 2024) | causes: misinformation, temporal discrepancies, semantic divergences; 7,453,853 claim-evidence pairs, 553,117 QA pairs | Benchmark; abstract does not state findings. https://arxiv.org/abs/2408.12076 |
| Wang et al. 2023, "Resolving Knowledge Conflicts in LLMs" | desiderata: identify that a conflict exists, pinpoint the conflicting segments, give distinct answers/viewpoints | Finding: models detect existence but struggle to pinpoint the conflicting knowledge. https://arxiv.org/abs/2310.00935 (summary via search; abstract-level) |
| RAMDocs / MADAM-RAG (Wang et al., COLM 2025) | ambiguity, misinformation, noise (jointly) | RAMDocs: 500 queries, avg 5.53 docs: 3.84 supporting, 0.61 misinformation, 1.08 noise. https://arxiv.org/html/2504.13079 |
| DRAGged into Conflicts (Cattan et al., Google, 2025) | no conflict; complementary information; conflicting opinions/research outcomes; freshness (outdated); misinformation | Each has an expected behavior (direct answer; consolidate; present debate neutrally; prioritize up-to-date; disregard false source). 458 queries (161/115/115/62/5). https://arxiv.org/html/2506.08500 . Dataset repo is Apache-2.0 and archived: https://github.com/google-research-datasets/rag_conflicts |
| ContextConflict (Yang et al., EMNLP 2026) | factual, inferential, temporal, granularity, perspective, ambiguity | 5,781 samples, nine LLMs; consistent bias toward earlier evidence. https://arxiv.org/abs/2609.03148 |
| Gokul et al. 2025 (context validators) | pairwise and conditional (triplet) contradictions | With 20 docs there are 190 pairs; exhaustive checking is impractical. https://arxiv.org/abs/2504.00180 (via search summary) |
| EvoTrustRAG (2026) | origin attribution: legitimate knowledge evolution, malicious manipulation, unresolved uncertainty | https://arxiv.org/abs/2608.07933 |
| ConflictScore / ConflictBench (2026) | ambiguity, contradiction, divergent opinions | Metric for whether a response acknowledges conflicts. https://arxiv.org/abs/2606.26437 |
| Astute RAG (Wang et al., ACL 2025) | context-memory conflict plus imperfect retrieval | Focus is parametric vs retrieved; limited relevance to inter-document conflicts. https://arxiv.org/abs/2410.07176 |
| CARE (Choi et al., EMNLP 2025) | context-memory conflict | Needs trained context assessor and soft prompts; not applicable to a plugin using a hosted LLM. https://arxiv.org/abs/2508.15253 [SEARCH-SUMMARY] |
| FaithfulRAG (ACL 2025), TruthfulRAG (AAAI 2026) | context-memory, fact-level | Fact-level conflict modeling between model's own facts and context; TruthfulRAG builds KG triples and uses entropy. https://arxiv.org/html/2506.08938v2 and https://arxiv.org/html/2511.10375v1 [SEARCH-SUMMARY] |

### Proposed working taxonomy for the design (my synthesis, [INFERENCE])

Collapsing the above into the types that actually change what the system should do:

| ID | Type | Signature | Desired behavior |
|---|---|---|---|
| C0 | None / complementary | Same facts, or compatible partial answers | No flag. Consolidate. |
| C1 | Outdated vs current (supersession) | Same subject/scope, different values, different validity time | Prefer current; keep and label the superseded one. |
| C2 | Scope / context / granularity difference | Different version, jurisdiction, environment, population, level of detail | Not a real conflict. Show both with their scope qualifiers. |
| C3 | Genuine opinion / perspective | Subjective or contested | Surface all viewpoints with provenance. |
| C4 | Ambiguous query | Several valid referents | Return one answer per referent. |
| C5 | Error / misinformation / noise | One source is likely wrong | Down-rank by authority/corroboration; still show if material. |
| C6 | Unresolvable factual conflict | Same scope, same authority, same date | Surface all; flag. |
| C7 | Intra-document inconsistency | Contradiction within one source | Flag to the source owner; ContraDoc studies this (https://arxiv.org/abs/2311.09182, via search summary). |

C2 deserves emphasis: in a multi-corpus local setting (several products, versions, projects), many apparent conflicts are scope differences. Granularity and perspective are explicit types in ContextConflict (https://arxiv.org/abs/2609.03148), and "complementary information" in DRAGged covers underspecified queries (https://arxiv.org/html/2506.08500).

---

## 3. Detection stage

### 3.1 Options

| Method | How it works | Cost | Evidence | Failure modes | IP/license |
|---|---|---|---|---|---|
| NLI cross-encoder on chunk (or sentence) pairs | Pairwise entail/neutral/contradict labels | O(n^2) pairs; small encoder per pair. A DeBERTa-v3-base cross-encoder is about 0.2B parameters, Apache-2.0, 92.38% SNLI test / 90.04% MNLI-mm (https://huggingface.co/cross-encoder/nli-deberta-v3-base). CPU latency per pair: [UNVERIFIED], my guess tens of ms. | Used in ALCE-style attribution scoring via TRUE T5-11B (https://arxiv.org/pdf/2305.14627). | Trained on sentence-level pairs; chunk-level and numeric/temporal contradictions are weak [INFERENCE]. Contradiction needs same-subject alignment first. "Neutral" is the usual answer for scope differences, so it will miss C2 vs C1 distinctions. | Model license Apache-2.0 for the cross-encoder. MoritzLaurer DeBERTa-v3-large is MIT (https://huggingface.co/MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli), but ANLI (one of its training sets) is CC BY-NC 4.0 (https://raw.githubusercontent.com/facebookresearch/anli/main/LICENSE). Whether that taints the weights is a legal question I did not resolve. [UNVERIFIED] |
| LLM judge over a set of chunks | Prompt LLM to list contradictions, type them, and name the conflicting documents (Gokul "context validator") | 1 call per candidate group; tokens grow with chunk sizes | Gokul et al.: hard even for frontier models; larger is better; chain-of-thought helps some models, hurts others (https://arxiv.org/abs/2504.00180, via search summary). Wang et al. found models detect existence but struggle to pinpoint (https://arxiv.org/abs/2310.00935). DRAGged: explicit prompting to reason about conflicts noticeably improves responses (https://arxiv.org/abs/2506.08500). | 65.3% type accuracy for best model; position bias toward earlier evidence (https://arxiv.org/abs/2609.03148). | None (technique). |
| Two-stage detector (cheap classifier then LLM only for uncertain) | Embedding MLP first, LLM refines | ConflictRAG reports 62% lower API cost, 90.8% accuracy, 88.7% F1 (abstract, self-reported). https://arxiv.org/abs/2605.17301 | Single 6-page IEEE SMC 2026 submission; unreviewed. | Unknown generalization. | Code status [UNVERIFIED]. |
| Claim decomposition + verification (FActScore / SAFE style) | Split text into atomic facts, verify each against evidence | FActScore: roughly $1 per 100 sentences with ChatGPT per README (https://github.com/shmsw25/FActScore). SAFE: multi-step search-augmented evaluation (https://github.com/google-deepmind/long-form-factuality). | Used as *evaluation* of single outputs, not for cross-document conflict. ConflictScore reuses the idea: atomic claims labeled against each grounding document (https://arxiv.org/abs/2606.26437). ArbGraph builds atomic-claim evidence graph with support/contradiction edges (https://arxiv.org/abs/2604.18362). | Expensive at ingest scale; atomic decomposition may drop qualifiers (scope!) that distinguish C2 from C1 [INFERENCE]. | FActScore MIT; SAFE code Apache-2.0, data CC-BY 4.0 (links above). |
| Semantic-equivalence answer clustering | Sample answers (or take answers from each chunk), cluster by bidirectional entailment (semantic entropy) | O(N^2) NLI checks for N answers (https://arxiv.org/pdf/2302.09664) | Kuhn et al., ICLR 2023. Also the mechanism behind Astute RAG's "consistent vs conflicting groups" idea (see section 4.4). | Needs a stable "answer" notion; poor for open-ended chunks. | Technique unencumbered as far as I found; patent search not done. |
| Knowledge-graph triple comparison | Extract (s,p,o,qualifiers), flag same (s,p) with different o | One extraction LLM call per chunk at ingest; Graphiti does contradiction checks with an LLM at ingest (https://arxiv.org/html/2501.13956) | TruthfulRAG uses triples plus entropy [SEARCH-SUMMARY] | Entity resolution errors cause false conflicts; heavy ingest cost. | Graphiti Apache-2.0 (https://github.com/getzep/graphiti). |
| Metadata-only detection (same source lineage) | Same path/URI with new content hash => new version supersedes old | Free | Not a published method; engineering identity rule [INFERENCE] | Misses copies stored under new paths. | n/a |

### 3.2 Recommended detection pipeline (cost-aware, CPU-first)

[INFERENCE, assembled from the sources above]

1. **Version-lineage rule (free):** a new `source_version` of the same source replaces the old one in default retrieval. No conflict machinery.
2. **Candidate pairing (cheap):** among the final top-k results only, pair chunks that (a) come from different sources, (b) have high embedding similarity or share extracted entities/numbers. Cap pairs per query (for k=10, at most 45 pairs; Gokul's 190-pair example shows why a cap matters: https://arxiv.org/abs/2504.00180).
3. **Pair scoring:** NLI cross-encoder (CPU-feasible), plus rule checks for numeric/date mismatches on aligned entities.
4. **Escalation (consent per D-010):** LLM judge on flagged groups only, returning {conflict yes/no, conflicting spans, type, scope qualifiers}. ConflictRAG's two-stage design is the nearest published precedent (62% claimed cost saving).
5. **Cache** the pair verdicts keyed by (chunk_hash_a, chunk_hash_b, detector_version) so repeated queries cost nothing and invalidation is automatic when content changes.

---

## 4. Resolution approaches (per approach: how it works, cost, evidence, failure modes, implementation notes, IP)

### 4.1 Temporal approaches (newest-wins and its better variants)

**How it works.** Rank or filter by a time attribute. Variants: (a) hard "newest wins" among conflicting claims; (b) recency prior mixed into retrieval score; (c) temporal-constraint extraction from the query ("as of 2023") with filtering and reranking; (d) supersession/versioning links; (e) bi-temporal fact graph.

**Evidence.**
- TempRALM adds a temporal score to the RALM retriever's ranking without re-pretraining or index replacement; reports up to 74% improvement over Atlas (https://arxiv.org/abs/2401.13222, search summary; author-reported).
- TimeR4 (EMNLP 2024): retrieve-rewrite-retrieve-rerank for temporal KG QA, converting implicit time references to explicit constraints; reported +47.8% and +22.5% relative gains on two datasets (https://aclanthology.org/2024.emnlp-main.394, search summary). It is for temporal knowledge graphs, not document corpora.
- MRAG (training-free): splits the question into content and temporal constraint, retrieves and summarizes, then hybrid semantic-temporal ranking; introduces TempRAGEval (https://arxiv.org/abs/2412.15540, abstract via search summary).
- Outdated content measurably degrades RAG: HOH benchmark (https://arxiv.org/pdf/2503.04800), Temporal Wiki / Unified Clark (https://arxiv.org/html/2506.07270), ChronoQA (https://arxiv.org/pdf/2508.12282). All via a search summary; I did not read them.
- An arXiv preprint claims plain RAG serves superseded values 15-40% of the time and that a deterministic supersession layer fixes this (https://arxiv.org/html/2606.26511v1). Un-reviewed and promotes its own method. [UNVERIFIED]
- Zep/Graphiti: bi-temporal edges with four timestamps: `t_created`, `t_expired` (transaction timeline T') and `t_valid`, `t_invalid` (event timeline T). On contradiction, an LLM compares new edges to related existing edges and sets the old edge's `t_invalid` to the new edge's `t_valid`; superseded edges are kept. (https://arxiv.org/html/2501.13956). Reported DMR 94.8% vs 93.4% (MemGPT) and up to 18.5% accuracy gain on LongMemEval (https://arxiv.org/abs/2501.13956).
- Bi-temporal theory (actual/valid time vs record/transaction time; corrections vs real changes): https://martinfowler.com/articles/bitemporal-history.html .
- The LLM itself is recency-biased: all seven LLM rerankers promoted newer-dated passages; larger models reduce but do not eliminate it (https://arxiv.org/abs/2509.11353, via search summary). Models also follow recency more than stated reliability (https://arxiv.org/abs/2608.20116). ContextConflict finds a bias to *earlier* evidence in context-ordering (https://arxiv.org/abs/2609.03148). Net: position and date both bias the generator; do not leave this to the prompt.

**Cost.** Date extraction: zero LLM calls if metadata/regex; one LLM call per document if LLM-extracted. Supersession detection by LLM: Zep-style one call per candidate edge. Retrieval-time recency prior: free.

**Failure modes.**
1. *Date is not the validity time.* File mtime changes on copy/checkout [INFERENCE]; a PDF `ModDate` changes on re-save; a document's "date" is often authoring date, not the as-of date of its claims.
2. *Newer is not about the same thing.* Newer doc on a different version/scope does not supersede.
3. *Newer is wrong.* Newest-wins amplifies a new error; EvoTrustRAG explicitly separates legitimate evolution from manipulation (https://arxiv.org/abs/2608.07933), and CLEAR only lets newer evidence override when it is sufficiently credible, on-topic, and explains why the competing view is weaker (https://arxiv.org/abs/2609.16301).
4. *Dates inside content* ("as of 2021") confuse naive extraction.
5. *Backfilled/republished* documents get a new date without new content.

**Implementation notes.**
- Store **date candidates with method and confidence**, not one date: explicit in-content date, format metadata (PDF Info/XMP, OOXML core properties), version string, filename pattern, VCS commit date, file mtime, ingest time. Choose an `effective_date` by a fixed precedence, record which candidate won. [INFERENCE]
- Separate three clocks: `authored_at` (document), `valid_from/valid_to` (claim, optional, when extractable), `ingested_at` (record time). This is the bi-temporal split above.
- Support `as_of=<date>` queries; Graphiti and bi-temporal designs make that natural.
- Date extraction tools: htmldate (Apache-2.0 since v1.8.0, was GPLv3+ before; self-reported 1,000-page evaluation: fast mode precision 0.924, recall 0.929) (https://github.com/adbar/htmldate); HeidelTime is GPL-3.0, so optional extra only (https://github.com/HeidelTime/heideltime). dateparser licence not checked [UNVERIFIED].

**IP.** All temporal techniques above are published ideas. Graphiti is Apache-2.0 and needs Neo4j 5.26, FalkorDB 1.1.2, or Neptune (Kuzu listed as deprecated) (https://github.com/getzep/graphiti), which conflicts with D-005's embedded-storage goal; borrow the schema, do not depend on it. Patent search: none done for temporal ranking.

### 4.2 Credibility-aware and source-reliability approaches

**How it works.** Attach a credibility signal per source/document and make it influence generation or selection.

- **Credibility-aware Generation (CAG)** (EMNLP 2024): credibility from relevance, temporal validity, and source authority; training data built by labeling contexts and having an LLM write credibility-guided explanations; supports customized credibility definitions (https://arxiv.org/abs/2404.06809). Repo MIT, labels are high/medium/low placed before each document; released models are LLaMA-based 7B/13B and Mistral 7B (https://github.com/panruotong/CAG). Model-weight licenses inherit from LLaMA/Mistral [UNVERIFIED]. Requires fine-tuned models, so it does not apply to a hosted-LLM plugin; the *input schema* (labelled credibility tiers) is the useful idea.
- **CONFACT / fact-checking under conflicting evidence** (IJCAI 2025): vanilla RAG is vulnerable when evidence differs in source credibility; incorporating media background (credibility) at retrieval and generation stages significantly helps (https://arxiv.org/abs/2505.17762). Dataset on GitHub (zoeyyes/CONFACT), license not checked [UNVERIFIED].
- **RA-RAG (EMNLP 2025)**: estimates each source's reliability by cross-checking across sources, retrieves from top-k reliable and relevant sources, aggregates with weighted majority voting; repo MIT (https://arxiv.org/abs/2410.22954, https://github.com/ml-postech/RA-RAG). This is truth discovery inside RAG.
- **ConflictRAG** scores sources on authority, recency, relevance, specificity, consistency with an Entropy-TOPSIS multi-criteria scheme, claims +7.1% source-selection accuracy over manual heuristics (https://arxiv.org/abs/2605.17301; details of the five criteria came via a search summary of the full paper and are unverified). It flags that the "consistency" criterion can bias toward an incorrect majority.
- **What convinces models** (Wan et al., ACL 2024): relevance dominates; stylistic cues humans use (scientific references, neutral tone) matter much less (https://arxiv.org/html/2402.11782v2, via search summary). So a model will not infer credibility from style; give it an explicit signal or resolve upstream.
- **Source-prior weighting** in the truth-discovery literature is the same idea as hyperparameters/priors on source weights (https://ar5iv.labs.arxiv.org/html/1505.02463).
- **PROV-CRED (SEMANTiCS 2026 poster):** proposes recording enrichment method, producing model, and benchmark performance as queryable PROV-O properties of each triple, so credibility can be method-grounded (https://ceur-ws.org/Vol-4293/paper67.pdf). Useful for deciding how much to trust LLM-extracted derived artifacts versus parsed raw text.

**Cost.** Static tiers: zero. Learned reliability (RA-RAG): several LLM calls per query over many sources [UNVERIFIED exact count].

**Failure modes.** Credibility labels in the prompt are often not followed (recency wins, https://arxiv.org/abs/2608.20116); a trusted corpus can be stale or wrong; credibility defined per source is too coarse (one wiki has authoritative and junk pages); circularity if credibility is estimated from consensus.

**Implementation.** Make trust a first-class, typed, per-document attribute (`authority_class`, optional numeric `trust`), set by corpus config and overridable by document-type rules and per-doc frontmatter; apply it deterministically in the resolver; expose in output so the agent sees *why* a claim won. Do not rely on in-prompt labels alone.

### 4.3 Classical truth discovery (data-fusion literature)

| Method | Core idea | Source |
|---|---|---|
| TruthFinder (Yin, Han, Yu; KDD 2007, TKDE 2008) | Iteratively compute fact confidence and website trustworthiness from each other; assumes source consistency and independence; "implication" lets similar values support each other | https://bvbvf1.bib-bvb.de/vufind/PrimoRecord/cdi_ieee_primary_4415269 ; details via survey https://ar5iv.labs.arxiv.org/html/1505.02463 |
| Dawid-Skene (1979) | EM estimation of per-observer confusion matrices without ground truth; sensitive to initialization, needs multiple trials | https://econpapers.repec.org/RePEc:bla:jorssc:v:28:y:1979:i:1:p:20-28 ; Crowd-Kit implementation note https://toloka.ai/docs/crowd-kit/reference/crowdkit.aggregation.classification.dawid_skene.DawidSkene |
| CRH (Li et al., SIGMOD 2014) | Minimize overall reliability-weighted deviation between truths and observations; any loss function per data type; joint optimization of truths and weights | https://cse.buffalo.edu/~jing/doc/sigmod14_crh.pdf (via search summary, DOI 10.1145/2588555.2610509) |
| Latent Truth Model (Zhao et al., VLDB 2012) | Bayesian network; each source has sensitivity and specificity; handles multi-valued attributes; collapsed Gibbs sampling; supports priors and an online variant | https://arxiv.org/pdf/1203.0058 |
| Knowledge-Based Trust (Dong et al., VLDB 2015) | Multi-layer probabilistic model separating factual errors from extraction errors; applied to 2.8B extracted facts and 119M pages | https://arxiv.org/abs/1502.03519 |
| Survey | Methods mostly assume structured data, one observation per source per object, independent objects, single truth; start from uniform weights; sources with few claims have unreliable reliability estimates (CATD gives confidence intervals); copy detection can fail when copying from a good source | https://ar5iv.labs.arxiv.org/html/1505.02463 |

**Do they transfer to small local corpora?** Mostly no, as complete algorithms. [INFERENCE grounded in the survey's assumptions]
- They need many overlapping claims across many sources. A typical local corpus has few sources per fact, and the sources are frequently *versions or copies of each other*.
- Source dependence breaks independence: forks, copied sections, generated docs, quoted emails.
- Text claims are not structured values: you must first extract (s, p, o) triples, adding ingest cost and error (KBT explicitly models extraction error).
- Useful pieces to keep: (1) priors on source reliability (user-set tiers act as the prior; Dawid-Skene-style EM could refine them only after enough adjudicated disagreements accumulate); (2) copy/dependence discounting (collapse near-duplicates before counting); (3) multi-valued truth awareness (LTM) so "two valid answers" is not penalized.
- RA-RAG is the one published bridge into LLM RAG: weighted majority voting with reliability estimated across sources; keep as an optional strategy for corpora with many independent sources (https://arxiv.org/abs/2410.22954).

**Cost.** TruthFinder/CRH/LTM themselves are cheap once claims are extracted (iterative numeric updates, Gibbs sampling linear in data per the LTM paper). The extraction step dominates.

**IP.** All are published academic methods. KBT: I found no KBT patent; I found a *different* Google patent family "Search result ranking based on trust" (US7603350B1, US8352467B1, US8818995B1; granted 2009 onward; about trust of entities who labeled documents) (https://patents.google.com/patent/US7603350B1 ; https://patents.justia.com/patent/7603350). Whether it reads on source-trust weighting in a local tool is a legal question; expiry status not checked [UNVERIFIED]. Flag for counsel if source-trust-based ranking ships.

### 4.4 Consensus methods

| Method | How | Cost | Evidence | Failure modes | IP |
|---|---|---|---|---|---|
| Majority vote over documents/answers | Count supporting documents per answer | Near zero after answer extraction | RA-RAG weighted majority (https://arxiv.org/abs/2410.22954) | Duplicates and copies inflate counts; misinformation majority wins; RAMDocs shows misinformation hurts all methods (~46% drop for concatenated-prompt and Astute RAG baselines) (https://arxiv.org/html/2504.13079) | none known |
| Self-consistency (Wang et al.) | Sample diverse reasoning paths, pick the most frequent answer | N times generation cost; gains reported +17.9% GSM8K, +6.4% StrategyQA (https://arxiv.org/abs/2203.11171) | Designed for reasoning paths from one model, not conflicting evidence. Does not separate "model unsure" from "sources disagree" | Google Brain paper; no patent search [UNVERIFIED] |
| Universal self-consistency | LLM picks the most consistent answer among samples | About 3x tokens of other RAG methods per Astute RAG's comparison (https://arxiv.org/html/2410.07176) | | |
| Multi-agent debate (Du et al., 2023) | Instances debate across rounds | Many calls; paper gives no cost figure (https://arxiv.org/abs/2305.14325) | Improves factuality/reasoning generally | Cost; can converge on shared error | |
| MADAM-RAG (COLM 2025) | One agent per document, up to 3 debate rounds (early stop when no one changes; most converge in 1-2), aggregator shuffles and decides, handling ambiguity + misinformation + noise | 3,186 in / 1,547 out tokens per example vs 823/126 for plain prompting; latency not reported | Llama3.3-70B EM: FaithEval 43.1, AmbigDocs 58.2, RAMDocs 34.4 vs concatenated prompt 27.3 / 54.2 / 32.6 and Astute RAG 37.1 / 46.8 / 31.8 (https://arxiv.org/html/2504.13079) | Still weak on RAMDocs, degrades with imbalance; per-document agent cost scales with k | Code MIT (https://github.com/HanNight/RAMDocs) |
| Astute RAG (ACL 2025) | (1) elicit internal-knowledge passages, (2) iteratively consolidate with source awareness, (3) answer by reliability. About t+1 LLM calls; default 2 calls (my derivation from algorithm in the paper). Claims <5% extra cost, >11% gain over RAG baseline | Claude 3.5 Sonnet 61.7 overall vs standard RAG 55.5; worst-case (all retrieved negative) is the only method near No-RAG; ~80% correct on conflicting subset; source-awareness ablation only 59.2 vs 58.6 (https://arxiv.org/html/2410.07176) | Depends on strong LLMs; focuses on parametric-vs-retrieved conflict; the *source-aware* piece contributes little by its own ablation | No public code license found [UNVERIFIED] |
| Semantic-equivalence clustering | See 3.1 | | | | |

**Takeaway.** Consensus is best used as a *corroboration feature* (after near-duplicate collapse, count independent sources), feeding the resolver and the output, not as the sole decider.

### 4.5 Non-resolution: surface all conflicting claims with provenance

- This is the expected behavior for conflicting opinions and complementary information (https://arxiv.org/html/2506.08500) and for ambiguous queries (RAMDocs requires returning all valid answers; https://arxiv.org/abs/2504.13079).
- Wang et al. frame "provide distinct answers or viewpoints" as a desideratum (https://arxiv.org/abs/2310.00935).
- ConflictScore proposes measuring whether a response acknowledges conflicts, with CS-C (share of claims that have conflicts) and CS-R (balance of supporting vs contradicting evidence) (https://arxiv.org/abs/2606.26437). Useful as *evaluation* of the plugin's synthesis mode.
- Cost: zero LLM calls; shifts work to the consumer agent; requires compact conflict presentation to avoid token bloat.
- Failure mode: agent ignores or arbitrarily picks; so the evidence package must carry a recommended default (`suggested_resolution`) plus the evidence, with the policy that produced it.

### 4.6 Authority hierarchies

- No ML paper needed; the legal analogy is exact. Three classic conflict rules: lex superior (higher-ranking norm prevails), lex posterior (later norm prevails, usually same rank), lex specialis (more specific prevails); they interact (specific earlier can beat general later) (https://www.europeanfutures.ed.ac.uk/resolving-norm-conflicts-in-eu-law/ ; https://fol.ius.bg.ac.rs/?p=418 ). This supports an **ordered cascade**: authority first, then specificity/scope, then recency. [INFERENCE: applying the legal analogy to documents]
- Practical encoding: `authority_class` ordering configured per corpus or globally, for example `signed_spec > approved_policy > design_doc > ticket > meeting_notes > chat`. Document class assigned by path rules, frontmatter, or file type; users override.
- Failure modes: stale high-authority docs (a signed spec from 2019 vs a newer approved amendment: needs both authority and "supersedes" links); misclassification; authority ties.
- Cost: zero LLM calls.
- IP: none.

### 4.7 Human-in-the-loop adjudication with persisted rulings

- Precedent: Wikidata ranks. Preferred (current/consensus), Normal, Deprecated (known-erroneous or outdated, kept with a "reason for deprecated rank" qualifier so nobody re-adds it; queries skip deprecated unless asked). Correct historical values should not be deprecated; use start/end time qualifiers. Disputes belong on a discussion page; a "disputed by" qualifier exists (https://www.wikidata.org/wiki/Help:Ranking).
- Design for the plugin ([INFERENCE]): a `ruling` is keyed on a *conflict fingerprint* (set of claim ids or chunk content hashes plus the subject/question signature), stores the decision (prefer A / both valid under scopes / deprecate B / A supersedes B), author, timestamp, rationale, and an *expiry rule* (re-open if any member chunk's content hash changes). Apply to later queries before any automated policy.
- Failure modes: rulings go stale when sources change (hence hash-bound), rulings over-generalize if keyed on topic rather than claims, per-user rulings conflict with shared ones (use scopes: user, corpus, global; narrowest wins).
- Cost: zero at query time; one human decision per distinct conflict.
- Surfaces in output as `rulings_applied[]`.

### 4.8 Newer 2026 work worth tracking (all self-reported abstracts)

| Paper | Idea | Relevance |
|---|---|---|
| ArbGraph (Apr 2026) | Atomic claims into evidence graph with support/contradiction edges; iterative arbitration propagating credibility via claim intensity before generation | Long-form synthesis mode (https://arxiv.org/abs/2604.18362) |
| ConflictRAG (May 2026) | Detect (two-stage), classify, resolve via Entropy-TOPSIS credibility; CARS metric | Closest published analog to the framework below (https://arxiv.org/abs/2605.17301) |
| EvoTrustRAG (Aug 2026) | Conflict-origin attribution (evolution vs manipulation vs unresolved); outputs: keep earlier+later as temporal knowledge, isolate suspect, or leave visible; 81.4% avg accuracy; attribution macro-F1 72.2 to 79.1; attack error 31.2% to 16.0% | Maps to C1 vs C5 vs C6 (https://arxiv.org/abs/2608.07933) |
| CLEAR (Sep 2026) | Three answer pathways (parametric, local corpus, dynamic retrieval), aggregation verifier, override guard, challenge audit, targeted follow-up search | Guarded newest-wins (https://arxiv.org/abs/2609.16301) |
| ConflictScore / ConflictBench (Jun 2026) | Metric and benchmark for conflict acknowledgment | Evaluation (https://arxiv.org/abs/2606.26437) |
| Text vs numbers (Aug 2026) | Models follow recency more than explicit reliability cues | Argues for external resolution (https://arxiv.org/abs/2608.20116) |
| ContextConflict (Sep 2026) | Six types; activation steering mitigates earlier-evidence bias (needs model internals, so not for hosted LLMs) | Taxonomy (https://arxiv.org/abs/2609.03148) |
| PURPOSE (Aug 2026) | Poisoning attacks on conflict resolution | Security: resolvers are attack surface (https://arxiv.org/pdf/2608.04756, abstract not read) [UNVERIFIED] |

---

## 5. Synthesis: a pluggable conflict-handling framework

### 5.1 Pipeline

```
retrieve (per subscribed corpus) -> fuse/rerank -> top-k evidence
   |
   v
[1] SCOPE & LINEAGE NORMALIZATION   (free)
    - drop superseded source_versions (same source, new hash)
    - attach scope qualifiers (version, product, jurisdiction, as_of)
    - collapse near-duplicates (copy discount)
   |
   v
[2] DETECTION                        (cheap -> costly, gated)
    candidate pairs -> NLI/rules -> (optional, consented) LLM judge
   |
   v
[3] CLASSIFICATION                   (type + confidence)
    C0 none | C1 outdated | C2 scope | C3 opinion | C4 ambiguity | C5 error | C6 unresolved
   |
   v
[4] RESOLUTION POLICY CASCADE        (per type; configurable)
    persisted ruling -> scope split -> authority -> supersession/recency
    -> corroboration -> (optional LLM adjudication) -> surface-all
   |
   v
[5] OUTPUT: evidence package with conflict records, policy trace, rulings applied
```

### 5.2 Policy menu and fit to conflict type

| Policy | Needs | LLM calls | Best for | Do not use for |
|---|---|---|---|---|
| `newest_wins` (effective_date, scoped) | Reliable dates, same subject+scope | 0 | C1 | C2, C3, C4; low-confidence dates |
| `authority_weighted` (document class / trust tier) | Class assignment | 0 | C5, C1 when authority differs, C6 tie-break | Opinion conflicts where each side is a legitimate authority |
| `consensus` (independent-source count after dedup) | Claim alignment, dedup | 0-1 | C5 corroboration | Small corpora, copied content |
| `scope_split` (present each under its qualifiers) | Qualifier extraction | 0-1 | C2 | |
| `llm_adjudicate` | Strong LLM, consent (D-010) | 1 per conflict group | C6, ambiguous C1 vs C5 | Cheap default; models are recency/position biased |
| `surface_all` | none | 0 | C3, C4, C6, anything below confidence threshold | Cases where an agent needs one answer and an authority exists |
| `persisted_ruling` | stored decision | 0 | Any recurring conflict | Rulings whose member hashes changed |

### 5.3 Is cascade or weighted combination supported by evidence?

- **Weighted multi-criteria:** ConflictRAG reports its Entropy-TOPSIS weighting improves source-selection accuracy by 7.1% over manual heuristics, and RA-RAG weights votes by reliability (https://arxiv.org/abs/2605.17301 ; https://arxiv.org/abs/2410.22954). Both are single-paper, self-reported results.
- **Type-first, then behavior:** Strong evidence that conflict type matters (+24 points with oracle type; taxonomy-aware prompts +5.5, pipeline prompts +9) (https://arxiv.org/html/2506.08500).
- **Guarded / staged decisions:** CLEAR's override guard and EvoTrustRAG's three-way output are staged rules, not scalar weights (https://arxiv.org/abs/2609.16301 ; https://arxiv.org/abs/2608.07933).
- **Legal norm-conflict practice** is an ordered rule set with interactions (see 4.6).
- **I found no head-to-head study of cascade vs weighted combination in document RAG.** Recommendation (judgment, [INFERENCE]): use an ordered, auditable cascade as the primary mechanism (each step can explain itself in the output), and allow a scalar combined score only as the *final tie-breaker* among candidates that survive earlier steps. Reasons: debuggability, user-expressible precedence ("specs beat notes"), and avoiding silent trade-offs between authority and recency.

### 5.4 What to make configurable, and where

| Setting | Per corpus | Per query | Per user |
|---|---|---|---|
| Default resolution policy per conflict type | yes (a changelog corpus: `newest_wins`; a spec corpus: `authority`; a chat-log corpus: `surface_all`) | override (`resolution=surface_all\|auto\|strict`) | default preference |
| Authority class mapping / trust tier | yes (declare doc classes and ordering) | rarely | user trust ranking of corpora |
| Date source precedence | yes (e.g., trust frontmatter over mtime) | `as_of` date | no |
| Detection level (off / NLI / LLM judge) | default level | per-call; LLM level requires consent per D-010 | budget limit |
| Conflict-type confidence threshold below which `surface_all` applies | yes | override | no |
| Rulings | corpus-scoped | none | user-scoped (narrowest wins) |
| Retrieval-ranking weight (not trust) | no | yes | yes (subscription-level) |

Rationale: semantics of "newer" or "authoritative" are properties of the *corpus* (the corpus owner knows which docs are specs), while "as of when" and "show me everything" are *query* intent, and "which sources I trust" and "my rulings" are *user* judgments. [INFERENCE]

### 5.5 Build order (cheapest-first)

1. Source-version supersession + date candidates + `as_of`. Zero LLM.
2. Authority classes + `surface_all` conflict flagging via NLI on capped candidate pairs.
3. Persisted rulings keyed by content hash.
4. Scope extraction and `scope_split`.
5. Optional LLM judge/adjudication (consent-gated).
6. Optional claim graph (ArbGraph-style) for synthesis mode.

---

## 6. Per-corpus weighting in multi-corpus search

### 6.1 Federated-search background (verified from Shokouhi & Si survey, which I extracted locally)

Source: Shokouhi and Si, "Federated Search," Foundations and Trends in IR 5(1), 2011 (https://khoury.northeastern.edu/home/vip/teach/IRcourse/IR_surveys/FnTIR_2011.pdf ; landing page https://www.nowpublishers.com/article/Details/INR-010).

- The main task in result merging is computing **comparable scores** for documents from different collections.
- **CORI** (Callan, Lu, Croft, SIGIR 1995; collection selection as inference network, https://ir.webis.de/anthology/1995.sigirconf_conference-95.4) also provides a merging formula: normalized document score D' and normalized collection score C' combine as `(D' + 0.4 * D' * C') / 1.4`. The survey says these constants are heuristic and "strongly limit" performance because they do not adapt to queries and collections. So CORI is literally a **collection weight used as a ranking bias**.
- **SSL** (Si and Callan) trains a regression to map collection-specific scores to comparable scores using overlap documents between a sample index and results; needs at least three overlap documents to train per the survey.
- **Round-robin** assumes similar effectiveness and similar numbers of relevant documents; **CombSUM/CombMNZ** reward documents returned by multiple collections and degrade when overlap is none or negligible (to round-robin, as the survey notes).
- Collection selection methods (CORI, ReDDE, size-based, etc.) choose *which* collections to query. For a local plugin with a handful of subscribed corpora, querying all is cheap, so selection is mostly irrelevant; merging and weighting are what matter.
- **RRF** (Cormack, Clarke, Buettcher, SIGIR 2009): sum of `1/(k+rank)` over lists, k=60 default; rank-only so no score normalization (https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf , content via a search summary https://ir.webis.de/anthology/2009.sigirconf_conference-2009.146/).
- **Weighted RRF** exists in production: Elasticsearch adds a per-retriever `weight` multiplying `1/(rank + rank_constant)`, with non-negative weights (https://www.elastic.co/search-labs/blog/weighted-reciprocal-rank-fusion-rrf). Not verified for OpenSearch, Qdrant, LangChain.
- RAG-era federated work: FeB4RAG (16 BEIR sub-collections, 790 chatbot-style requests; https://arxiv.org/abs/2402.11891) and RAGRoute (lightweight neural source selection; up to 89.70% source-selection recall, 80.65% less retrieval communication, 52.50% lower latency; https://arxiv.org/html/2502.19280, search summary). A mapping study notes simple merging is the baseline and that the recall-vs-latency balance in source selection is open (https://www.alphaxiv.org/overview/2505.18906v1, search summary).

### 6.2 Two different uses of a corpus weight

| | A. Weight as ranking bias | B. Weight as conflict-resolution prior |
|---|---|---|
| Question it answers | Which corpus's results should rank higher / get more slots? | When two retrieved claims disagree, which should win? |
| Mechanism | Weighted RRF, CORI-style score blending, per-corpus quotas | Authority/trust tier in the resolver cascade |
| Applies when | Always, at fusion time | Only when a conflict is detected |
| Affects what the agent sees? | Yes: changes the set and order | No (if done right): it changes the *suggested* resolution, while all conflicting evidence remains visible |
| Typical scale | Multiplicative factor around 1.0, bounded | Ordinal tiers |
| Evidence | Federated search literature; Elastic weighted RRF | CONFACT, RA-RAG, CAG, ConflictRAG (section 4.2) |

### 6.3 Is there merit in letting the subscribing agent mark a corpus as more important or trustworthy?

Yes for both, with guardrails. [INFERENCE grounded in the sources above]

**Pitfalls of A (ranking bias):**
1. *Drowning the only correct answer.* A boosted corpus fills top-k with plausible but wrong or merely generic hits; the right answer from the unboosted corpus falls out of the window. Mitigation: bounded multipliers, and a **coverage floor** (each subscribed corpus contributes at least m results to the candidate pool before final cut, or a per-corpus minimum when its best hit exceeds a relevance threshold).
2. *Incomparable scores.* Scores from corpora with different embedding models, index stats, or lengths cannot be multiplied meaningfully (the survey's central merging problem). Use rank-based fusion, or rerank the union with one cross-encoder to get comparable scores, then apply the weight.
3. *Heuristic constants don't generalize.* CORI's 0.4 is an example per the survey. Expose few knobs; ship with weight 1.0 and tune on evaluation queries.
4. *RRF discards score magnitude*, so a weak top-1 in a boosted corpus still gets rank-1 credit. [INFERENCE] Add a relevance floor.
5. *Weights set once and forgotten.* Log them in the output (`corpus_weight_applied`) so results are explainable.
6. *Size effects.* Large corpora dominate raw hit counts; rank-based fusion plus per-corpus normalization helps.

**Pitfalls of B (trust prior):**
1. *Trusted but stale or wrong.* Corpus-level trust is too coarse; combine with document class and date.
2. *Suppressing the only correct answer.* A trust prior must never **delete** the lower-trust claim, only reorder/mark it; keep it visible with `superseded_by` or `overruled_by` plus reason. CLEAR's override guard is the same idea in reverse (newer needs to earn the override) (https://arxiv.org/abs/2609.16301).
3. *Circularity.* If trust is also estimated from consensus (truth discovery), a trusted corpus that copies others inflates its own reliability. Keep user-asserted trust and learned reliability as separate fields.
4. *Models ignore labels.* Explicit reliability cues lose to recency in an LLM (https://arxiv.org/abs/2608.20116). Resolve outside the LLM.
5. *Security.* A high-trust corpus that accepts untrusted input becomes a poisoning vector; conflict-resolution layers are themselves attacked (EvoTrustRAG reports error under coordinated attack of 31.2% for the strongest baseline; PURPOSE paper targets this, abstract unread) (https://arxiv.org/abs/2608.07933).
6. *Conflating "important" with "trustworthy".* An important corpus (what I want ranked first) may be low-trust (draft notes). Offer two separate parameters.

**Recommendation:** two fields on each subscription: `retrieval_weight` (float, default 1.0, clamped e.g. 0.5 to 2.0, used only in fusion, with a coverage floor) and `trust_tier` (ordinal, used only in the resolver and surfaced in output). Do not derive one from the other.

---

## 7. Topic B: attribution and traceability

### 7.1 Chunk-level provenance metadata: what parsers already provide

| Field | Source of truth | Evidence |
|---|---|---|
| Document id, path/URI, filename, mimetype | `DocumentOrigin`: `mimetype`, `binary_hash` (Uint64 in Docling, i.e., a weak hash), `filename`, optional `uri` (https, file, s3) | https://raw.githubusercontent.com/docling-project/docling-core/main/docling_core/types/doc/common/origin.py |
| Page number, bounding box, character span | `ProvenanceItem`: `page_no`, `bbox`, `charspan`; described as "a lightweight pointer back into the original document" for PDF/HTML/docx/pptx | https://raw.githubusercontent.com/docling-project/docling-core/main/docling_core/types/doc/common/reference.py |
| Section heading path, items per chunk | Docling chunk meta carries `doc_items`, `headings`, `origin` | https://raw.githubusercontent.com/docling-project/docling-core/main/docling_core/transforms/chunker/hierarchical_chunker.py |
| Hierarchy by JSON pointers | DoclingDocument items reference parents/children through JSON pointers; tables as `TableItem` | https://docling-project.github.io/docling/concepts/docling_document/ |
| `page_number`, `coordinates` (points with y increasing downward, system with layout width/height), `parent_id`, `last_modified`, `text_as_html` for tables | Unstructured element metadata; `element_id` default is SHA-256 of text, position, page number, filename | https://docs.unstructured.io/open-source/concepts/document-elements |
| Node relationships and chunk-in-document offsets | LlamaIndex: Documents carry `metadata` and `relationships`; nodes inherit metadata. I could not confirm `start_char_idx` or relationship names from the fetched page. [UNVERIFIED] | https://developers.llamaindex.ai/python/framework/module_guides/loading/documents_and_nodes/ |
| GraphRAG tables | `documents` (title, text, `creation_date`, `text_unit_ids`), `text_units` (`document_id`), `entities`/`relationships` (`text_unit_ids`), `communities` (`entity_ids`, `relationship_ids`, `text_unit_ids`), `community_reports`, optional covariates with `text_unit_id` | https://microsoft.github.io/graphrag/index/outputs/ |

Licenses: docling-core MIT (https://github.com/docling-project/docling-core), docling MIT (https://raw.githubusercontent.com/docling-project/docling/main/LICENSE), Unstructured Apache-2.0 (https://raw.githubusercontent.com/Unstructured-IO/unstructured/main/LICENSE.md), pdfplumber MIT and pdfminer.six MIT (license files at raw.githubusercontent.com/jsvine/pdfplumber/stable/LICENSE.txt and raw.githubusercontent.com/pdfminer/pdfminer.six/master/LICENSE), **PyMuPDF is AGPL-3.0** (https://raw.githubusercontent.com/pymupdf/PyMuPDF/main/COPYING) so it can only be an optional user-installed extra under D-009. HeidelTime is GPL-3.0.

Observations:
- Docling's `binary_hash` is a 64-bit unsigned integer: fine for change detection, **not** a proof of integrity. Store a full SHA-256 yourself. [INFERENCE]
- Offsets in `charspan` refer to the extracted text of that item, not the raw bytes. Keep the extracted text you computed offsets against (see data model).
- Line numbers are the natural locator for source code (D-006) and plain text; RFC 5147 defines `line=` and `char=` for text/plain, positions zero-based, line ends count as one character (https://www.rfc-editor.org/rfc/rfc5147).
- PDF coordinates: RFC 8118 `page=` starts at 1, and its `viewrect`/`highlight` coordinates are in 1/72 inch from the upper-left (https://www.rfc-editor.org/rfc/rfc8118). Docling's `BoundingBox` has a `coord_origin`; store origin explicitly because PDF native space is bottom-left [INFERENCE from general PDF knowledge].
- Scanned PDFs: Anthropic's Citations explicitly does not support image-only PDFs (https://platform.claude.com/docs/en/build-with-claude/citations); OCR word boxes would be needed for your own locators. OCR engine choice and license not researched here.

### 7.2 Span-level citation techniques

| Technique | How it works | Cost | Strength | Weakness | License/IP |
|---|---|---|---|---|---|
| **Anthropic Citations API** | Pass documents with `citations: {enabled: true}`; plain text and PDF are auto-chunked into sentences; custom-content documents use your blocks as-is; response text blocks carry `citations` of type `char_location` (`start_char_index` 0-indexed, `end_char_index` exclusive), `page_location`, `content_block_location`; `cited_text` is parsed and not counted toward output tokens; citations are "guaranteed to contain valid pointers to the provided documents"; streaming via `citations_delta` | Slight input-token increase for system prompt additions and chunking | Valid pointers by construction; no quote-generation tokens | **Cannot be combined with structured outputs (400 error)**; image-only PDFs not citable; `title` length-limited, `context` field suggested for metadata; vendor-specific | Hosted API; no local IP issue. All active models listed support it (https://platform.claude.com/docs/en/build-with-claude/citations) |
| **Search result blocks** | Return RAG results as `search_result` blocks (`source`, `title`, `content[]` of text, `citations.enabled`); the `source` can be any stable string, e.g. `kb://article-1234`; response cites with `search_result_location` (`source`, `title`, `search_result_index`, `start_block_index`, `end_block_index`, `cited_text`); text only, no images; all results in a request must share the same citation setting | Same | Natural fit for an MCP retrieval tool returning evidence | Whether an MCP tool result from a third-party host can carry `search_result` blocks through the host to the API is **not verified**; MCP tool results define text, image, audio, `resource_link`, embedded resource, plus `structuredContent` (https://modelcontextprotocol.io/specification/2025-06-18/server/tools). [UNVERIFIED] | (https://platform.claude.com/docs/en/build-with-claude/search-results) |
| **Quote-extraction then answer** | Ask the model to quote relevant passages in tags first, then answer from the quotes (Anthropic prompting guidance: "ground responses in quotes") | Extra output tokens | Works with any model; quotes can be verified as substrings | Quotes can be paraphrased or fabricated, so verify | Prompting guidance (https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) |
| **Fine-tuned/constrained citation models** | LongCite: SFT on 44.6k long-context QA with sentence-level citations (CoF pipeline: 128-token chunk citations, then sentence extraction); 8B and 9B models; reported SOTA on its own LongBench-Cite, surpassing GPT-4o (author claim) (https://arxiv.org/abs/2409.02897, via search summary). SelfCite: reward from context ablation (necessity = probability drop when the cited text is removed; sufficiency = probability holds when only cited text kept), used for best-of-N and preference optimization; up to +5.3 citation F1 on LongBench-Cite (https://arxiv.org/abs/2502.09604, via search summary) | Training cost; best-of-N inference multiplies calls | Strong when you can train | Not applicable to a hosted-LLM plugin | Code on GitHub (THUDM/LongCite; facebookresearch/SelfCite); licenses not checked [UNVERIFIED] |
| **Post-hoc attribution with NLI / retrofit** | RARR: generate verification queries, retrieve evidence, edit the output, produce an attribution report; NLI proxy for AIS (https://arxiv.org/abs/2210.08726 , via search summary). ALCE-style scoring uses TRUE T5-11B to test whether concatenated cited passages entail each statement | NLI per statement-citation; T5-11B is heavy for CPU | Model-agnostic | NLI limits; "partial support" is undetectable | RARR code at github.com/anthonywchen/rarr, license not checked [UNVERIFIED] |
| **ContextCite** | Randomly ablate context sources (sentences by default); fit a sparse linear (Lasso) surrogate predicting the response's logit-scaled probability from the ablation vector; weights are attributions. 32 ablations already match or beat attention, gradient norm, similarity, and leave-one-out baselines on TyDi QA, HotpotQA, CNN/DailyMail with Llama-3-8B and Phi-3-mini (https://arxiv.org/html/2409.00729) | One model inference per ablation (32 to 256) | Measures *causal* reliance, helps with faithfulness | Needs logprobs and many forward passes; unsuitable per-query for hosted LLMs | Repo license MIT (https://raw.githubusercontent.com/MadryLab/context-cite/main/LICENSE) |

**Why post-hoc verification matters.** "Correctness is not Faithfulness in RAG Attributions": a citation can support a statement yet not have been used by the model; up to 57% of citations lacked faithfulness (post-rationalization) (https://arxiv.org/abs/2412.18004, via search summary). A cheap deterministic check (is each `cited_text` a substring of the stored chunk? does the cited chunk id belong to this retrieval result?) catches fabricated quotes but not post-rationalization. ContextCite-style ablation addresses faithfulness at higher cost.

**Implication for D-003.** In *evidence mode* the plugin does not write the answer, so its citations (chunk-to-source locators) are deterministic and verifiable; the unfaithful-citation risk moves to the calling agent. Provide stable evidence IDs and exact quotes so the agent can cite them, and ship a `verify_citation` tool. In *synthesis mode*, prefer the Citations API with chunks as custom-content documents or `search_result` blocks, plus substring verification; because citations and structured outputs are incompatible, do not request JSON-schema output on the same call.

### 7.3 Evaluating attribution quality

- **ALCE** (Gao et al., EMNLP 2023): fluency, correctness, citation quality. **Citation recall** for a statement is 1 iff it has at least one citation and an NLI model says the concatenated cited passages entail the statement; **citation precision** counts, for each citation, whether it is relevant (it is not required to be minimal); NLI is TRUE T5-11B (SNLI, MNLI, Fever, SciTail, PAWS, VitaminC); human agreement: Cohen's kappa 0.698 (recall) and 0.525 (precision), accuracy 85.1% and 77.6% against human labels; known limitation: cannot detect partial support, so precision is underestimated; even the best models lacked complete citation support about 50% of the time on ELI5 (https://arxiv.org/pdf/2305.14627 ; https://arxiv.org/abs/2305.14627). Repo MIT (https://github.com/princeton-nlp/ALCE).
- **AIS** (Rashkin et al.): "Attributable to Identified Sources" human evaluation framework with a two-stage annotation process (https://arxiv.org/abs/2112.12870). **AutoAIS** is the NLI-automated version; ALCE states its NLI evaluation follows the AIS framework.
- For your plugin: build a small gold set (queries with known supporting spans) to score *retrieval-level* provenance: **span recall** (does the returned locator cover the gold span), **quote exactness** (substring check, should be 100%), **locator resolvability** (percent of citations that still resolve after re-index), **stale-citation detection rate**. [INFERENCE]
- ConflictScore for conflict acknowledgment in synthesis mode (https://arxiv.org/abs/2606.26437).

### 7.4 Lineage through derived artifacts

**The problem.** A retrieved item may be a summary, a RAPTOR node, a KG entity/relation, or a community report. Its text is not a quote of any source. Citing it as if it were source text is a provenance error.

**Evidence from implementations.**
- RAPTOR builds a tree by recursively embedding, clustering, and summarizing chunks; retrieval draws on multiple abstraction levels (https://arxiv.org/abs/2401.18059, MIT repo https://raw.githubusercontent.com/parthsarthi03/raptor/master/LICENSE.txt). The paper abstract does not say whether it retrieves leaves, summaries, or both [UNVERIFIED]; in any case each summary node must record its child nodes and recursively its leaf chunks.
- Microsoft GraphRAG keeps lineage in tables via `text_unit_ids` on entities, relationships, communities, covariates, and `document_id` on text units; community reports are tied to communities (https://microsoft.github.io/graphrag/index/outputs/). Repo MIT (https://github.com/microsoft/graphrag). It keeps IDs but, as the delete bug shows, lineage was not used to propagate removals.
- LightRAG: README mentions citation support for "source attribution and enhanced document traceability" (March 2025) and config limits `MAX_FILE_PATHS` and `MAX_SOURCE_IDS_PER_RELATION` bounding how many files/chunks an entity or relation links to (so lineage is *truncated*, which weakens exact traceability); MIT (https://github.com/HKUDS/LightRAG).
- Graphiti: episodes are the raw, non-lossy source; entities and facts are extracted from episodes; bidirectional indices connect semantic edges to source episodes "so a fact can be traced back for citation"; the paper says these links were not evaluated (https://arxiv.org/html/2501.13956).
- FalkorDB GraphRAG SDK: per-document provenance, prune only entities no other document still cites (https://docs.falkordb.com/graphrag/incremental-updates , via search summary).

**W3C PROV.** PROV-O (Recommendation, 30 April 2013): `Entity`, `Activity`, `Agent`; `used`, `wasGeneratedBy`, `wasDerivedFrom` (with sub-properties `wasRevisionOf`, `wasQuotedFrom`, `hadPrimarySource`), `wasAttributedTo`, `generatedAtTime`, `invalidatedAtTime` (https://www.w3.org/TR/prov-o/). PROV does not infer transitivity, so multi-hop lineage queries need custom logic (https://www.utwente.nl/en/eemcs/fois2024/resources/papers/dibowski-full-traceability-and-provenance-for-knowledge-graphs.pdf, via search summary). PROV-CRED proposes extending PROV-O with enrichment method and producing-model reliability, since PROV-O records that derivation happened but not how reliably (https://ceur-ws.org/Vol-4293/paper67.pdf). No practical RAG-specific PROV scheme from an authoritative source was found; TrustGraph reportedly stores extraction provenance as PROV-O triples (https://trustgraph.ai/guides/key-concepts/ontologies-and-context-graphs/, vendor page, [UNVERIFIED]).

**Recommended scheme (adopt PROV semantics, not RDF tooling).** Implement PROV concepts in relational tables: every derived artifact is a PROV `Entity` generated by an `Activity` (summarize, extract, cluster) using specified input entities with their hashes, performed by an `Agent` (model + version + prompt hash). Do not take an RDF dependency; map to PROV-O at export only. [INFERENCE]

**Retrieval-time rule.** If a hit is a derived artifact, the evidence item must (a) say `kind: derived`, (b) include `grounding[]`: the base chunks (with exact quotes and locators) that support it, expanded transitively to leaf raw chunks, and (c) mark whether the derived text itself, or only its grounding, may be quoted. A derived-only citation should never be presented as source text.

### 7.5 Propagation on change

**What goes wrong in practice.**
- GraphRAG 3.2.0: `graphrag update` computed removed documents but did not use them; removed documents' text units, entities, relationships, and community reports stayed retrievable; the LLM cache kept responses derived from removed documents even after a full re-index; each update stored a backup copy of the previous index including removed documents; status open; a proposed branch only adds warnings (https://github.com/microsoft/graphrag/issues/2590).
- RAGFlow PR #7151: removing one document could discard the rest of the graph due to mishandled `source_id` (https://github.com/infiniflow/ragflow/pull/7151, via search summary).
- FalkorDB notes that delete-and-re-extract breaks references to unchanged entities that get re-created, and that old-version entities persist and pollute retrieval; suggests hashing document versions (https://www.falkordb.com/reference/graphrag-incremental-knowledge-graph-indexing/ , via search summary).
- LightRAG added "Document Deletion with automatic KG regeneration" (Aug 2025), reusing the LLM cache from indexing to rebuild affected entities/relations faster (https://github.com/HKUDS/LightRAG).

**Design.** [INFERENCE, informed by the failures above]
1. **Every derived artifact stores `input_fingerprint`** = hash over sorted `(input_id, input_content_hash)` plus generator config (model, prompt hash, parameters). It is recomputed cheaply to test staleness.
2. **`derivation_edge` table** (artifact -> input, with input hash at derivation time) supports both directions: forward (what does this depend on) and reverse (what depends on this chunk). Reverse closure uses a recursive CTE.
3. **On source update:** compute new `source_version` and new chunks; chunk identities are content-addressed so unchanged chunks keep ids and do not invalidate anything. For changed/removed chunks, traverse reverse edges, mark dependent artifacts `stale` (not deleted), enqueue regeneration. Retrieval may exclude `stale` or return them flagged.
4. **On source delete:** tombstone the `source_version`; for each dependent artifact, remove the deleted chunk from its support set. If other support remains, mark `stale` and regenerate lazily (an entity cited by two documents survives the deletion of one); if none remains, tombstone it. This is the FalkorDB "prune only entities no other document cites" rule.
5. **Purge caches that embed old content:** LLM response caches, query-result caches, embedding rows, ANN index entries, full-text rows. Key result caches on a per-corpus `index_epoch`. The GraphRAG issue shows the LLM cache is a leak.
6. **Delete must be provable:** a post-delete audit query (no chunk, artifact, cache row, or index entry references the removed `source_version`) should be a test in the project's test suite.
7. **Bound lineage fan-out carefully:** LightRAG's caps on sources per entity/relation (config names above) trade exactness for size. Store full lineage in a table and cap only what is shown in the output.
8. **Cost control:** regeneration of summaries/KG items is the expensive part; surface an estimate and require consent per D-010.

### 7.6 Verifiable citations

**Locators that survive change: W3C Web Annotation.** Use multiple selectors per citation: `TextQuoteSelector` (`exact`, `prefix`, `suffix`), `TextPositionSelector` (`start` inclusive, `end` exclusive; the spec warns edits shift these, recommending a State), `FragmentSelector` (with `conformsTo` such as PDF page fragments), `RangeSelector`, and `State` (`TimeState` with `sourceDate`, `HttpRequestState`); `refinedBy` chains; W3C Recommendation 23 February 2017 (https://www.w3.org/TR/annotation-model/).

**Deep links.**
- Plain text: RFC 5147 `#char=100,200` or `#line=10,20`, with optional `length=` and `md5=` integrity parameters only (SHA-256 is not defined there; clients must ignore other integrity types) (https://www.rfc-editor.org/rfc/rfc5147).
- PDF: `#page=N`, `nameddest=`, `search="..."`, `highlight=`, `viewrect=` (RFC 8118, informational, ISO 32000-2 governs) (https://www.rfc-editor.org/rfc/rfc8118). Viewer support varies [UNVERIFIED].
- HTML: text fragments `#:~:text=[prefix-,]start[,end][,-suffix]`; WICG draft, not a W3C standard; a failed match falls back to the element-id fragment or plain page link, so stale links degrade gracefully (https://wicg.github.io/scroll-to-text-fragment/).
- Local files: a `file://` URI plus fragment; because arbitrary local viewers do not interpret these, also return the structured locator so the agent or a UI can open and highlight.

**Content hashes.** Name content by hash with RFC 6920 `ni:///sha-256;<base64url>`; a truncated `sha-256-128` exists but must not be treated as identical to the full name (https://www.rfc-editor.org/rfc/rfc6920).

**Stale-citation detection (verification algorithm).** [INFERENCE]
1. Resolve citation -> `source_version_id`, `content_hash`, `locator`.
2. Check the source's current state: cheap pre-check by size/mtime, then full hash if changed.
3. Same hash: status `verified`; additionally check `quote` equals `extracted_text[start:end]` from the stored extracted text.
4. Different hash: status `source_changed`; try to re-anchor: search new extracted text for `exact` using `prefix`/`suffix` (fuzzy matching, e.g., diff-match-patch, Apache-2.0: https://raw.githubusercontent.com/google/diff-match-patch/master/LICENSE); report `re_anchored` with new offsets, or `quote_not_found`.
5. Source missing: `source_missing`.
6. Return `checked_at`.
The Web Annotation model's multi-selector + State pattern is exactly this approach to drift (https://www.w3.org/TR/annotation-model/). I did not verify how the Hypothesis annotation tool implements fuzzy anchoring (site not reachable during research). [UNVERIFIED]

---

## 8. Recommended provenance data model and citation output format

### 8.1 Entities and relationships

Storage-agnostic (embedded SQLite or DuckDB is consistent with D-005; schema is relational with content-addressed ids). [INFERENCE]

```
corpus(corpus_id, name, config_json, retrieval_defaults, authority_rules_json, created_at)

source(source_id, corpus_id, uri, uri_kind[file|http|git|...], canonical_path,
       mimetype, title, doc_class, authority_class, first_seen_at, status[active|deleted])

source_version(source_version_id, source_id,
       content_sha256,               -- full-strength hash of raw bytes (ni: URI derivable)
       size_bytes, fs_mtime, vcs_ref[nullable commit/etag],
       ingested_at, superseded_at, status[current|superseded|deleted],
       parser_name, parser_version, extracted_text_sha256,
       date_effective, date_effective_method, date_candidates_json,
       page_count)

extracted_text(source_version_id, text_blob_or_path)     -- the exact text offsets refer to

chunk(chunk_id,                      -- sha256(source_version_id, char_start, char_end, chunker_version)
      source_version_id, ordinal,
      text, text_sha256,
      char_start, char_end,          -- offsets into extracted_text (end exclusive)
      line_start, line_end,          -- 1-based, inclusive
      page_start, page_end,
      heading_path_json,             -- ["3 Design", "3.2 Auth"]
      block_type[paragraph|code|table|figure|list|heading],
      table_id, figure_id, cell_range,
      parent_chunk_id, prev_chunk_id, next_chunk_id,
      chunker_name, chunker_version)

chunk_region(chunk_id, page_no, x0, y0, x1, y1, coord_origin, unit)  -- PDF/image regions, 1..n per chunk

derived_artifact(artifact_id, kind[summary|raptor_node|kg_entity|kg_relation|community_report|claim],
      corpus_id, text, text_sha256,
      generator_json{model, model_version, prompt_sha256, params},
      input_fingerprint, status[valid|stale|tombstoned],
      generated_at, invalidated_at)

derivation_edge(artifact_id, input_type[chunk|artifact], input_id,
      input_hash_at_derivation, role, support_char_start, support_char_end)

claim(claim_id, chunk_id, char_start, char_end,
      subject, predicate, object, qualifiers_json(scope),
      valid_from, valid_to,          -- world time, nullable
      asserted_at,                   -- record time (= ingest)
      extractor_json)

conflict(conflict_id, member_claim_ids, member_chunk_hashes, type, type_confidence,
      detector_json, status[open|resolved|ruled], detected_at, index_epoch)

resolution(conflict_id, policy, winner_claim_id, rationale, trace_json, created_at)

ruling(ruling_id, scope[user|corpus|global], scope_id, conflict_fingerprint,
      decision_json, rationale, author, created_at, expires_on_hash_change BOOL, status)

subscription(agent_or_user_id, corpus_id, retrieval_weight, trust_tier, policy_overrides_json)
corpus_epoch(corpus_id, index_epoch, updated_at)
```

Relationships: `corpus 1-n source 1-n source_version 1-1 extracted_text; source_version 1-n chunk 1-n chunk_region`; `derived_artifact n-n (chunk|artifact)` via `derivation_edge`; `claim n-1 chunk`; `conflict n-n claim`; `ruling` matched by `conflict_fingerprint`. This mirrors PROV: `source_version` and `chunk` are Entities; ingestion/extraction/summarization are Activities recorded in `parser_*`, `chunker_*`, `generator_json`; the agent is the model/user. Bi-temporal columns: record time (`ingested_at`, `superseded_at`) vs world time (`valid_from/to`, `date_effective`), as in Graphiti and Fowler's bitemporal pattern.

Design notes:
- Chunk ids are content-addressed, so re-ingesting an unchanged document is a no-op and unchanged chunks never cascade invalidation.
- Offsets are relative to `extracted_text`; keep it (compressed) so quotes are always reproducible. Keep a mapping from extracted-text offsets to page/bbox via `chunk_region` (Docling's `ProvenanceItem` shape).
- Full SHA-256 at source-version level; Docling's 64-bit `binary_hash` is not sufficient on its own.

### 8.2 Citation output format for an API returning evidence to an AI agent

Principles: compact by default; exact `quote`; multiple locators; hash and version; self-verifying; derivation visible; conflicts first-class; optional drop-in as Anthropic `search_result` blocks. Returned as MCP `structuredContent` with a text mirror (MCP recommends also returning serialized JSON in a TextContent block for backward compatibility) (https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

```json
{
  "query_id": "q_01H...",
  "index_epoch": {"corpusA": 142, "corpusB": 37},
  "as_of": null,
  "evidence": [
    {
      "id": "E1",
      "cite": "[E1]",
      "kind": "source_text",
      "quote": "Tokens expire after 15 minutes.",
      "context_before": "...", "context_after": "...",
      "source": {
        "corpus": "specs",
        "source_id": "src_8f3a",
        "title": "Auth Service Spec",
        "uri": "file:///repo/docs/auth-spec.pdf",
        "kb_uri": "kb://specs/src_8f3a@ni:sha-256;UyaQ...#page=12",
        "version": {
          "source_version_id": "sv_19c2",
          "content_hash": "ni:///sha-256;UyaQ...",
          "ingested_at": "2026-11-10T09:12:00Z",
          "source_modified_at": "2026-11-09T17:40:00Z",
          "doc_date": {"value": "2026-10-30", "method": "frontmatter", "confidence": 0.95}
        },
        "authority_class": "signed_spec"
      },
      "locator": {
        "text_quote": {"exact": "Tokens expire after 15 minutes.", "prefix": "3.2 Sessions. ", "suffix": " Refresh tokens"},
        "text_position": {"basis": "extracted_text", "start": 40213, "end": 40245},
        "lines": {"start": 311, "end": 311},
        "page": {"start": 12, "end": 12},
        "regions": [{"page": 12, "bbox": [72.0, 410.2, 360.5, 424.8], "origin": "top-left", "unit": "pt"}],
        "heading_path": ["3 Design", "3.2 Sessions"],
        "table_id": null, "figure_id": null
      },
      "retrieval": {"rank": 1, "score": 0.83, "method": "hybrid+rerank",
                    "corpus_weight_applied": 1.0},
      "verification": {"status": "verified", "checked_at": "2026-11-14T10:01:00Z"},
      "conflict_refs": ["K1"]
    },
    {
      "id": "E4",
      "kind": "derived",
      "derived_kind": "community_report",
      "text": "Summary: ...",
      "generator": {"model": "claude-...", "prompt_sha256": "...", "generated_at": "..."},
      "status": "valid",
      "grounding": [
        {"evidence_id": "E7", "quote": "...", "locator": {"...": "..."}, "source": {"...": "..."}}
      ],
      "citable_as_source_text": false
    }
  ],
  "conflicts": [
    {
      "id": "K1",
      "type": "outdated_vs_current",
      "type_confidence": 0.78,
      "members": ["E1", "E3"],
      "suggested_resolution": {
        "policy": "authority_then_recency",
        "preferred": "E1",
        "superseded": ["E3"],
        "reason": "E1 is a signed_spec dated 2026-10-30; E3 is meeting_notes dated 2026-02-02",
        "trace": ["scope_match", "authority_differs", "recency_confirms"]
      },
      "ruling_applied": null,
      "all_claims_preserved": true
    }
  ],
  "rulings_applied": [],
  "corpora_searched": [{"corpus": "specs", "weight": 1.0}, {"corpus": "notes", "weight": 1.0}]
}
```

Notes:
- `kb_uri` format uses the `ni:` hash name from RFC 6920 (https://www.rfc-editor.org/rfc/rfc6920) and a fragment (`#page=`/`#char=`/`#line=`) from RFC 8118/5147. Keep it stable and parseable; it can be the `source` string of an Anthropic `search_result` block ("any stable string works", https://platform.claude.com/docs/en/build-with-claude/search-results).
- Provide a short `cite` label (`[E1]`) that the agent can reuse in prose; instruct the agent through the tool description to cite by label. `verify_citation(id|locator)` and `open_source(locator)` should be separate tools.
- Return a **compact** form by default (id, quote, source title, page/lines, hash short form) and an expanded form on request, since token cost matters to agent callers.
- For Anthropic Citations/`search_result` use, content is text only; bboxes and hashes must travel in your own structured payload (the API's citation fields are `source`, `title`, indices, `cited_text`).

### 8.3 Policy for what the plugin guarantees

1. Every returned evidence item has `source_version`, `content_hash`, and a `locator` with at least one of char offsets, lines, or page.
2. `quote == extracted_text[start:end]` for `source_text` items (tested).
3. Derived items always list `grounding[]` to raw chunks.
4. `verification.status` is computed at query time for returned items (cheap stat + hash on changed files), not only at ingest.
5. Deleted/superseded sources never appear as current evidence; superseded versions appear only with `as_of` or flagged inside a conflict.

---

## 9. IP and license summary

| Item | Role | License / status | Link |
|---|---|---|---|
| Graphiti (Zep) | Bi-temporal KG engine | Apache-2.0; requires Neo4j/FalkorDB/Neptune; OpenAI default | https://github.com/getzep/graphiti |
| MADAM-RAG / RAMDocs | Debate method, dataset | MIT | https://github.com/HanNight/RAMDocs |
| DRAGged conflicts dataset | Eval data | Apache-2.0, archived | https://github.com/google-research-datasets/rag_conflicts |
| CAG | Credibility-aware generation | Code MIT; model weights are LLaMA/Mistral derivatives, license unverified | https://github.com/panruotong/CAG |
| RA-RAG | Reliability-aware RAG | MIT | https://github.com/ml-postech/RA-RAG |
| FaithfulRAG | Fact-level conflict | **No license stated in repo** | https://github.com/DeepLearnXMU/Faithful-RAG |
| Astute RAG | Method | No public code license found | https://arxiv.org/abs/2410.07176 |
| FActScore | Atomic fact scoring | MIT | https://github.com/shmsw25/FActScore |
| SAFE / LongFact | Fact verification | Code Apache-2.0, data CC-BY 4.0 | https://github.com/google-deepmind/long-form-factuality |
| ALCE | Citation eval | MIT | https://github.com/princeton-nlp/ALCE |
| ContextCite | Attribution | MIT | https://raw.githubusercontent.com/MadryLab/context-cite/main/LICENSE |
| RAPTOR | Tree summaries | MIT | https://raw.githubusercontent.com/parthsarthi03/raptor/master/LICENSE.txt |
| Microsoft GraphRAG | KG RAG | MIT | https://github.com/microsoft/graphrag |
| LightRAG | KG RAG | MIT | https://github.com/HKUDS/LightRAG |
| Docling / docling-core | Parser and provenance model | MIT | https://github.com/docling-project/docling-core |
| Unstructured | Parser | Apache-2.0 | https://raw.githubusercontent.com/Unstructured-IO/unstructured/main/LICENSE.md |
| pdfplumber, pdfminer.six | PDF text and boxes | MIT | see 7.1 |
| PyMuPDF | PDF | **AGPL-3.0**; optional extra only | https://raw.githubusercontent.com/pymupdf/PyMuPDF/main/COPYING |
| htmldate | Date extraction | Apache-2.0 (GPLv3+ before v1.8.0) | https://github.com/adbar/htmldate |
| HeidelTime | Temporal tagger | **GPL-3.0**; optional extra only | https://github.com/HeidelTime/heideltime |
| diff-match-patch | Fuzzy re-anchoring | Apache-2.0 | https://raw.githubusercontent.com/google/diff-match-patch/master/LICENSE |
| cross-encoder/nli-deberta-v3-base | NLI | Apache-2.0 (model card); training-data terms not checked | https://huggingface.co/cross-encoder/nli-deberta-v3-base |
| MoritzLaurer DeBERTa-v3-large NLI | NLI | MIT (model card); trained partly on ANLI (CC BY-NC 4.0), so risk unresolved | https://huggingface.co/MoritzLaurer/DeBERTa-v3-large-mnli-fever-anli-ling-wanli |
| Bespoke-MiniCheck-7B | Fact-check model | **CC BY-NC 4.0**, do not bundle; MiniCheck code reportedly Apache-2.0 (third-party index only) | https://huggingface.co/bespokelabs/Bespoke-MiniCheck-7B |
| Anthropic Citations / search results | Hosted API features | Vendor API terms | https://platform.claude.com/docs/en/build-with-claude/citations |
| W3C PROV-O, Web Annotation | Specs | W3C Recommendations (document-use rules apply; no separate license stated on fetched pages) | https://www.w3.org/TR/prov-o/ , https://www.w3.org/TR/annotation-model/ |
| RFC 5147, 6920, 8118 | Fragment/hash/PDF specs | IETF standards-track (5147, 6920 Proposed Standard) / informational (8118) | links above |

**Patents.** The academic algorithms (TruthFinder, CRH, LTM, Dawid-Skene, KBT, self-consistency, debate, RRF, CORI, NLI detection, semantic entropy, RAPTOR, GraphRAG, Graphiti's approach) are published; I found no patent on them, but this is **not a freedom-to-operate opinion**. Items surfaced that need counsel if relevant:
- Google "Search result ranking based on trust" family (US7603350B1 granted 2009-10-13, plus US8352467B1, US8818995B1, US10268641B1), about adjusting retrieval scores using trust of entities that labeled documents (https://patents.google.com/patent/US7603350B1 ; https://patents.justia.com/patent/7603350). Expiry not checked.
- WO2025085566A1, Thomson Reuters, PCT application, "Retrieval-augmented content generation for legal research", mentions source-authority and recency adjustments to relevance; page lists status "Ceased" (Google's assumption); claims not read (https://patents.google.com/patent/WO2025085566A1/en).
- A USPTO result on "incremental clustering for enterprise knowledge graph" surfaced in a search about incremental KG updates; not examined (https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/11194840). [UNVERIFIED relevance]

---

## 10. Claims not verified from a primary source (consolidated)

1. TempRALM numbers (74%; 32% in IEEE CAI 2025 version): seen only in search summary of arXiv 2401.13222 and SJSU listing.
2. TimeR4 gains (+47.8%, +22.5%) and its reranker details: search summary of the EMNLP paper.
3. MRAG details and TempRAGEval: abstract-level via search summary.
4. HOH, Temporal Wiki/Unified Clark, ChronoQA, RARE, real-world drift benchmark: seen only as search-result summaries.
5. The "RAG serves superseded values 15-40%" preprint (arXiv 2606.26511): un-reviewed; I did not read it.
6. CARE, FaithfulRAG, TruthfulRAG internals and numbers: search summaries only; TruthfulRAG benchmark numbers unchecked.
7. Gokul et al. 2025 findings (CoT effect, model-size effect): search summary.
8. Wang et al. 2023 knowledge-conflict desiderata: search summary of abstract.
9. ConflictRAG's five scoring criteria and the "consistency may bias toward majority" caveat: from a search snippet of the full paper; abstract confirms only the two-stage detector, 62% API-cost cut, 90.8% accuracy, 88.7% F1, Entropy-TOPSIS, +7.1% source selection.
10. Wan et al. (ACL 2024) "relevance dominates style" details: search summary.
11. Fang et al. recency-bias numbers (25% flips, 29.55%, 4.78 years, 95 positions): search summary of arXiv 2509.11353.
12. LongCite and SelfCite numbers and mechanics: search summaries; repo licenses not checked.
13. RARR attribution figures (35.4% to 43.4%): third-party summary; code license unchecked.
14. RA-RAG's "high correlation of estimated and actual reliability on political claims": third-party review; exact LLM-call counts per query not stated.
15. TruthFinder/CRH/LTM details come from the survey and search summaries; I could not extract the PDFs of the primary papers. Dawid-Skene details from bibliographic records and Crowd-Kit docs.
16. RAGRoute figures, FeB4RAG findings, federated RAG mapping study: abstract/search summary only.
17. FalkorDB incremental-update behavior and RAGFlow PR #7151: search summaries; I read GraphRAG issue 2590 directly.
18. LlamaIndex `start_char_idx`, relationship types, `ref_doc_id` refresh behavior: the fetched page did not cover them.
19. Whether MCP hosts (including Claude Code) pass `search_result` content blocks from third-party MCP tool results into the model API so native citations work: not verified.
20. Viewer support for PDF fragment parameters and text fragments across local viewers: not verified.
21. CPU latency of NLI cross-encoders per pair: my estimate only.
22. License of dateparser, CONFACT dataset, CAG model weights, LongCite/SelfCite/RARR repos, OCR engine choice: not checked.
23. Training-data licensing effect on NLI checkpoints (ANLI CC BY-NC): legal effect not determined.
24. Expiry/scope of the Google trust-ranking patent family and relevance of US 11194840: not examined.
25. Hypothesis annotation tool's fuzzy anchoring implementation: site unreachable.
26. PURPOSE (arXiv 2608.04756) content: abstract not read.
27. Number of LLM calls per query for RA-RAG, ArbGraph, EvoTrustRAG: not stated in abstracts.
28. Docling's `binary_hash` hashing algorithm beyond "Uint64 binary hash": not examined.

---

## 11. Source index (primary documents read)

- Knowledge Conflicts survey: https://arxiv.org/abs/2403.08319
- ConflictBank: https://arxiv.org/abs/2408.12076
- RAMDocs / MADAM-RAG: https://arxiv.org/abs/2504.13079 , https://arxiv.org/html/2504.13079
- Astute RAG: https://arxiv.org/abs/2410.07176 , https://arxiv.org/html/2410.07176
- DRAGged into Conflicts: https://arxiv.org/abs/2506.08500 , https://arxiv.org/html/2506.08500
- Credibility-aware Generation: https://arxiv.org/abs/2404.06809
- CONFACT: https://arxiv.org/abs/2505.17762
- RA-RAG: https://arxiv.org/abs/2410.22954
- ConflictRAG: https://arxiv.org/abs/2605.17301 ; ArbGraph: https://arxiv.org/abs/2604.18362 ; EvoTrustRAG: https://arxiv.org/abs/2608.07933 ; ConflictScore: https://arxiv.org/abs/2606.26437 ; ContextConflict: https://arxiv.org/abs/2609.03148 ; CLEAR: https://arxiv.org/abs/2609.16301 ; Text vs numbers: https://arxiv.org/abs/2608.20116
- Zep / Graphiti: https://arxiv.org/abs/2501.13956 , https://arxiv.org/html/2501.13956 , https://github.com/getzep/graphiti
- Truth discovery survey: https://ar5iv.labs.arxiv.org/html/1505.02463 ; LTM: https://arxiv.org/pdf/1203.0058 ; KBT: https://arxiv.org/abs/1502.03519
- Self-consistency: https://arxiv.org/abs/2203.11171 ; Debate: https://arxiv.org/abs/2305.14325
- Federated search survey (local text extraction): https://khoury.northeastern.edu/home/vip/teach/IRcourse/IR_surveys/FnTIR_2011.pdf ; weighted RRF: https://www.elastic.co/search-labs/blog/weighted-reciprocal-rank-fusion-rrf
- Anthropic Citations: https://platform.claude.com/docs/en/build-with-claude/citations ; Search results: https://platform.claude.com/docs/en/build-with-claude/search-results
- ALCE (full text read): https://arxiv.org/pdf/2305.14627 ; AIS: https://arxiv.org/abs/2112.12870 ; ContextCite: https://arxiv.org/html/2409.00729
- W3C Web Annotation: https://www.w3.org/TR/annotation-model/ ; PROV-O: https://www.w3.org/TR/prov-o/
- RFC 5147: https://www.rfc-editor.org/rfc/rfc5147 ; RFC 6920: https://www.rfc-editor.org/rfc/rfc6920 ; RFC 8118: https://www.rfc-editor.org/rfc/rfc8118 ; Text fragments: https://wicg.github.io/scroll-to-text-fragment/
- Docling-core source files (read directly): see 7.1 links. GraphRAG outputs: https://microsoft.github.io/graphrag/index/outputs/ ; GraphRAG issue: https://github.com/microsoft/graphrag/issues/2590
- MCP tools spec: https://modelcontextprotocol.io/specification/2025-06-18/server/tools
- Wikidata ranks: https://www.wikidata.org/wiki/Help:Ranking ; Fowler bitemporal: https://martinfowler.com/articles/bitemporal-history.html
