# 01 - RAG Algorithm Survey for a Tiered / Escalating Local Retrieval Plugin

Research date: 2026-11-14. Scope: retrieval, indexing and query-time algorithms from lexical search through knowledge-graph RAG, evaluated for a local MCP-server plugin that starts every corpus at the cheapest tier and escalates only when corpus and query complexity justify it.

## 0. How to read this document

Evidence tags used on claims:

- **[V]** Verified this session by fetching the primary source (paper abstract/HTML, official docs, GitHub repo or API, Hugging Face model card). The URL is next to the claim.
- **[S]** Taken from a secondary source (blog, aggregator, search-result summary, vendor page) or a vendor's own self-reported benchmark. Treat as directional.
- **[U]** Unverified: from background knowledge or not confirmed against a primary source. Collected again in section 9.

Caveat on method: many arXiv pages were read at abstract level only (the fetch tool summarises pages). Where I only saw an abstract, I say so and do not quote numbers the abstract did not contain. Licenses were read from the GitHub API (SPDX field) or from the LICENSE/README file, and model licenses from Hugging Face model-card metadata, all on 2026-11-14.

---

## 1. Executive findings (read this first)

1. **Strong hybrid + rerank is the baseline to beat, and graph methods mostly do not beat it on simple questions.** GraphRAG-Bench (ICLR 2026) reports reranked vanilla RAG at 60.92 fact-retrieval accuracy vs 49.29 for Microsoft GraphRAG, 51.65 for LazyGraphRAG, 49.25 for RAPTOR and 58.62 for LightRAG on its novel corpus; only HippoRAG 2 matched it (60.14) [V] https://arxiv.org/html/2506.05690v3. The independent Han et al. study finds RAG better on single-hop and detail questions and GraphRAG better on multi-hop [V] https://arxiv.org/html/2502.11371v2.
2. **Graph methods win on a specific slice**: complex reasoning (HippoRAG 2 53.38 vs RAG 42.93), contextual summarization (MS-GraphRAG 64.40, HippoRAG 2 64.10 vs RAG 51.30) on the novel corpus [V] https://arxiv.org/html/2506.05690v3, and multi-hop QA (MultiHop-RAG accuracy: Community-GraphRAG local 71.17 and HippoRAG 2 69.87 vs RAG 65.77 with a 70B model) [V] https://arxiv.org/html/2502.11371v2. Note: when RAG is given the same token budget as GraphRAG it reaches 71.01 on MultiHop-RAG, nearly equal to GraphRAG's 71.17 [V] same source. A good part of "graph gain" is just "more context".
3. **Complementarity is the real finding.** On MultiHop-RAG 13.6% of queries are answered correctly only by GraphRAG and 11.6% only by RAG; routing (Selection) gained +1.1% over the best single method but running both and merging (Integration) gained +6.4% (77.62 vs ~71) [V] https://arxiv.org/html/2502.11371v2. This supports an escalate-and-merge design rather than replace-and-hope.
4. **Lazy graph variants are the most important design idea for this plugin.** LazyGraphRAG: indexing cost "identical to vector RAG and 0.1% of full GraphRAG", comparable global-query quality to GraphRAG Global Search at more than 700x lower query cost [V] https://www.microsoft.com/en-us/research/blog/lazygraphrag/. But: it is **not documented in the open-source GraphRAG query modes** (local/global/drift/basic only) [V] https://microsoft.github.io/graphrag/query/overview/ and its published benchmark is Microsoft's own (5,590 AP news articles, 100 synthetic queries, LLM-judged) [V] same blog. We would have to re-implement it from the blog description.
5. **LLM-free graph construction is now credible** (LinearRAG: zero index tokens, 249.78 s vs 1,147 s for HippoRAG 2 and 4,933 s for LightRAG on 2Wiki, and best accuracy on its four benchmarks [V] https://arxiv.org/html/2510.10114v4), **but LinearRAG's code is GPL-3.0** [V] https://api.github.com/repos/DEEP-PolyU/LinearRAG (SPDX GPL-3.0). We should re-implement the published idea (spaCy NER + sentence/passage/entity tri-graph + PPR) rather than depend on the code.
6. **Microsoft GraphRAG is in maintenance mode** ("won't be accepting new PRs or implementing new features"; bug and CVE fixes only), though v3.3.0 shipped 2026-10-08 [V] https://github.com/microsoft/graphrag (README) and https://api.github.com/repos/microsoft/graphrag/releases. Do not build on it as a long-term core dependency.
7. **For coding/assistant agents, index-free agentic search is a legitimate Tier 0.** Reports say Claude Code abandoned an early vector-DB approach for grep/glob/read agentic search, while Cursor still combines semantic and grep [S] https://www.mindstudio.ai/blog/is-rag-dead-what-ai-coding-agents-use-instead and https://www.morphllm.com/agentic-search (a vendor that sells semantic search; treat with caution). Anthropic itself says a knowledge base under ~200,000 tokens (~500 pages) can simply be put in the prompt [V] https://www.anthropic.com/engineering/contextual-retrieval.
8. **Licensing traps are real and concentrated in model weights**: SPLADE code and weights are CC BY-NC-SA 4.0 [V] https://github.com/naver/splade and https://huggingface.co/api/models/naver/splade-v3; jina-reranker-v2, jina-embeddings-v3 and jina-colbert-v2 are CC BY-NC 4.0 [V] Hugging Face API; PathRAG has no license file [V] GitHub API/contents listing; FalkorDB is SSPLv1 [V] https://raw.githubusercontent.com/FalkorDB/FalkorDB/master/README.md. Section 7 has the full table.

---

## 2. Algorithm survey

Format per entry: **How** / **Index cost** vs **Query cost** / **Helps** / **Weak** / **Incremental** / **Lazy** / **Impl + license** / **IP** / **Maturity**.

### 2.1 Lexical and learned sparse

#### BM25 / BM25F
- **How:** Probabilistic term-weighting (TF saturation, IDF, length normalisation). BM25F extends it by weighting fields (title, headings, body, path) [U for BM25F original paper; background knowledge].
- **Index cost:** No model; tokenise and build inverted index. **Query cost:** milliseconds, no model call.
- **Helps:** Exact identifiers, error strings, function names, rare terms, out-of-domain text. BEIR found BM25 "a strong baseline", hard to beat zero-shot; re-ranking and late interaction score best on average but are expensive; dense/sparse retrievers are efficient but often underperform [V] https://arxiv.org/abs/2104.08663.
- **Weak:** Vocabulary mismatch (no synonyms/paraphrase).
- **Incremental:** Yes. SQLite FTS5 supports INSERT/UPDATE/DELETE with incremental b-tree merges [V] https://sqlite.org/fts5.html. FTS5 `bm25()` accepts per-column weights, which gives a BM25F-like field boost (whether it is exactly BM25F was not verified) [V for weights, U for equivalence] same URL. BM25S (pure Python+NumPy) shows no documented incremental add; build is one pass [V] https://github.com/xhluca/bm25s.
- **Lazy:** Not applicable; already near-free.
- **Impl + license:** SQLite FTS5 (public domain) [U license, widely known]; tantivy MIT [V] https://api.github.com/repos/quickwit-oss/tantivy; BM25S MIT (claims ~100-400x faster than rank_bm25 single-threaded, roughly parity with Elasticsearch on MS MARCO) [V] https://github.com/xhluca/bm25s; Pyserini/Lucene Apache-2.0 [V] https://api.github.com/repos/castorini/pyserini.
- **IP:** None known. **Maturity:** Production-proven, universal.

#### Learned sparse retrieval (SPLADE and successors)
- **How:** A masked-LM head produces sparse term-expansion weights, indexed in an inverted index. Newer "inference-free" variants (OpenSearch neural sparse) encode only documents, with a lookup table for queries [V] https://arxiv.org/pdf/2411.04403 (via search summary; abstract-level) and https://opensearch.org/blog/neural-sparse-models-are-now-available-in-hugging-face-sentence-transformers/.
- **Index cost:** One transformer forward pass per chunk (GPU/CPU embedding-class cost). **Query cost:** SPLADE needs a query encoder pass; inference-free variants avoid it.
- **Helps:** Vocabulary mismatch while keeping lexical precision. OpenSearch reports BEIR-13 nDCG@10 of 51.7 (v3-distill, 67M params) and 54.6 (v3-gte, 137M) [S, model-card numbers via search result] https://opensearch.org/blog/neural-sparse-models-are-now-available-in-hugging-face-sentence-transformers/.
- **Weak:** Index size and posting-list length; extra model dependency; most strong checkpoints are non-commercial.
- **Incremental:** Yes (inverted index append). **Lazy:** Could encode on first query touching a shard, but low value.
- **License (important):** `naver/splade` repo and `naver/splade-v3` weights are **CC BY-NC-SA 4.0** [V] https://raw.githubusercontent.com/naver/splade/main/README.md, https://huggingface.co/api/models/naver/splade-v3. OpenSearch `opensearch-neural-sparse-encoding-doc-v3-distill` is **Apache-2.0** [V] https://huggingface.co/api/models/opensearch-project/opensearch-neural-sparse-encoding-doc-v3-distill (the v3-gte model card could not be read; unverified). BGE-M3 emits sparse weights too and is MIT [V] https://huggingface.co/api/models/BAAI/bge-m3.
- **IP:** Flag NC-SA for SPLADE; no patents found (not exhaustively searched) [U].
- **Maturity:** Widely used in research and search engines; moderate adoption in app-level RAG.

### 2.2 Dense retrieval, hybrid fusion

#### Dense single-vector retrieval
- **How:** Bi-encoder embeds chunk and query; nearest-neighbour search (HNSW/flat).
- **Index cost:** One embedding forward pass per chunk. **Query:** one query embedding + ANN lookup.
- **Helps:** Paraphrase and semantic match. **Weak:** Weak on rare tokens/identifiers, domain shift (see BEIR above), chunk context loss.
- **Incremental:** Yes (append/delete vectors), as long as the embedding model is unchanged. **Lazy:** embed on first access is possible but harms first-query latency.
- **Local-friendly permissive models [V] via Hugging Face API:** `BAAI/bge-m3` MIT, `Qwen/Qwen3-Embedding-0.6B` Apache-2.0, `nomic-ai/nomic-embed-text-v1.5` Apache-2.0, `Alibaba-NLP/gte-modernbert-base` Apache-2.0, `jinaai/jina-embeddings-v2-base-code` Apache-2.0. **Avoid for permissive-only:** `jinaai/jina-embeddings-v3` CC BY-NC-4.0; `google/embeddinggemma-300m` uses the custom Gemma license (not OSI; read terms) [V] https://huggingface.co/api/models/jinaai/jina-embeddings-v3, https://huggingface.co/api/models/google/embeddinggemma-300m.
- **Vector stores (local):** sqlite-vec Apache-2.0, LanceDB Apache-2.0, Qdrant Apache-2.0, Chroma Apache-2.0 [V] GitHub API (sqlite-vec, lancedb, qdrant, chroma). pgvector and Weaviate returned NOASSERTION from the API (custom/BSD-style; not verified).
- **Maturity:** Production-proven.

#### Hybrid fusion: RRF, convex combination, score normalisation
- **How:** Run lexical + dense, merge. RRF scores `sum 1/(k+rank)`; commonly k=60 [S] https://tianpan.co/blog/2026-04-12-hybrid-search-production-bm25-dense-embeddings (k=60 was fixed in a 2009 pilot, not tuned; original paper not fetched [U]). Convex combination (CC) normalises scores and mixes with one weight.
- **Cost:** Negligible. **Helps:** All query types; it is the cheapest quality gain after BM25 itself.
- **Evidence:** Bruch et al. find RRF "sensitive to its parameters", CC outperforms RRF in- and out-of-domain, CC is sample-efficient (needs few labelled queries to tune one weight) and is largely insensitive to the normalisation choice [V] https://arxiv.org/abs/2210.11934. A 2026 preprint on graph+vector fusion reports calibrated fusion gives no paired advantage over RRF on MuSiQue/2Wiki in its v4 revision [S, from arXiv comments only] https://arxiv.org/abs/2603.28886.
- **Practical reading:** RRF is the robust zero-config default; switch to CC once you have even ~tens of labelled queries (the plugin can derive implicit labels from agent behaviour [U idea]).
- **Weak:** Fusion cannot recover documents neither retriever surfaces. **Incremental/Lazy:** n/a. **License/IP:** pure algorithm, no IP concern. **Maturity:** Production standard.

### 2.3 Reranking

#### Cross-encoder rerankers
- **How:** Joint (query, passage) transformer scoring over top-N candidates.
- **Cost:** No index cost. Query cost = N forward passes (N~20-100); LightRAG's own docs say reranking typically adds ~1-2 s [V] https://github.com/HKUDS/LightRAG.
- **Helps:** Precision on single-hop and mixed queries. In BEIR the best zero-shot averages came from re-ranking and late interaction, at higher compute [V] https://arxiv.org/abs/2104.08663. GraphRAG-Bench's strongest baseline was "RAG (w/ rerank)" [V] https://arxiv.org/html/2506.05690v3.
- **Weak:** One single-author 2026 preprint claims cross-encoder reranking can hurt multi-hop bridge-passage retrieval (the abstract page did not confirm this; flagged) [U] https://arxiv.org/abs/2603.28886. Latency on CPU.
- **Incremental/Lazy:** Stateless; inherently lazy.
- **License [V] Hugging Face API:** `BAAI/bge-reranker-v2-m3` Apache-2.0, `Qwen/Qwen3-Reranker-0.6B` Apache-2.0, `mixedbread-ai/mxbai-rerank-base-v2` Apache-2.0; **`jinaai/jina-reranker-v2-base-multilingual` CC BY-NC-4.0 (avoid)**. Library `AnswerDotAI/rerankers` Apache-2.0 [V] GitHub API.
- **Maturity:** Production-proven.

#### Late interaction: ColBERT / ColBERTv2 / PLAID / ColPali
- **How:** Per-token embeddings; MaxSim between query tokens and document tokens. ColBERTv2 adds residual compression; PLAID adds centroid-interaction pruning.
- **Index cost:** One forward pass per chunk, but stores many vectors per chunk. Multi-vector models can need ~10x the storage of single-vector; ColBERTv2 claims a 6-10x cut [V] https://arxiv.org/abs/2112.01488. **Query:** PLAID cuts latency up to 7x on GPU and 45x on CPU with no quality loss, tens of ms on GPU and tens to a few hundred ms on CPU up to 140M passages [V] https://arxiv.org/abs/2205.09707.
- **Helps:** Fine-grained matching, out-of-domain generalisation, ranked among the best BEIR zero-shot results [V] https://arxiv.org/abs/2104.08663.
- **Weak:** Storage, engineering complexity, fewer permissive checkpoints; PLAID-style indexes are mostly build-once.
- **Incremental:** Limited in the original ColBERT stack [U]; PyLate (MIT) and RAGatouille (Apache-2.0) are friendlier wrappers [V] GitHub API.
- **License [V]:** ColBERT code MIT, `colbert-ir/colbertv2.0` MIT, `answerdotai/answerai-colbert-small-v1` Apache-2.0, `lightonai/GTE-ModernColBERT-v1` Apache-2.0; **`jinaai/jina-colbert-v2` CC BY-NC-4.0**.
- **ColPali (visual documents):** embeds page images with a VLM into multi-vector form, scored by late interaction; introduces ViDoRe benchmark; claims simpler/faster than OCR-based pipelines (no figures in abstract) [V abstract] https://arxiv.org/abs/2407.01449. Code MIT; `vidore/colpali-v1.3` MIT, `colqwen2-v1.0` Apache-2.0 [V] GitHub API / HF API. Relevance to a coding-agent plugin is low unless the corpus is PDFs/slides; it needs a GPU-class VLM.
- **Maturity:** ColBERT: proven in research, niche in production. ColPali: growing, still specialised.

#### LLM listwise reranking (RankGPT, RankZephyr)
- **How:** An LLM reorders a window of candidates (window 20, stride 10 sliding passes) [S] https://arxiv.org/pdf/2312.02724. RankZephyr is a 7B open model reported to rival GPT-4-based listwise reranking [S abstract-level] same URL; weights `castorini/rank_zephyr_7b_v1_full` MIT [V] HF API.
- **Cost:** Multiple LLM calls per query; 7B local models are slow on CPU.
- **Helps:** Hard, reasoning-heavy relevance. **Weak:** Latency, cost, global order approximate across windows [S] https://www.zeroentropy.dev/concepts/listwise-reranking/.
- **Lazy:** Query-time only. **Maturity:** Research-to-niche production. Treat as an optional late tier, not default.

### 2.4 Chunk-level enhancements

#### Anthropic Contextual Retrieval
- **How:** An LLM writes a short (~50-100 token) situating context for every chunk using the full document, prepended before embedding and BM25 indexing.
- **Index cost:** One LLM call per chunk; about **$1.02 per million document tokens** one-time with prompt caching (assuming 800-token chunks, 8k-token documents, 50-token instructions, 100 tokens of context per chunk) [V] https://www.anthropic.com/engineering/contextual-retrieval. **Query cost:** unchanged (it may add reranking).
- **Helps (benchmark: top-20 failure rate, baseline 5.7%):** contextual embeddings 3.7% (35% fewer failures); + contextual BM25 2.9% (49%); + reranking 1.9% (67%) [V] same URL. Anthropic's own evaluation, not independent; tested Gemini and Voyage embeddings and a Cohere reranker [V] same.
- **Independent comparison:** Merola and Singh find contextual retrieval gives better coherence and retrieval quality than late chunking but costs more compute; final answer quality differences were small [S] https://arxiv.org/abs/2504.19754 (summary-level).
- **Weak:** Re-contextualisation needed when the source document changes; cost scales with corpus; with local small LLMs, quality of the prefix varies (the preprint reports a ~20GB VRAM need for local contextualisation) [S].
- **Incremental:** Per-document: re-run for changed documents only. **Lazy:** Yes, feasible: contextualise only chunks that get retrieved or that belong to documents with frequent misses (not published; design idea [U]). A zero-LLM approximation is prepending title, heading path, file path to each chunk (cheap and structure-aware [U], same spirit as cAST below).
- **Impl:** No official library; technique is a published blog + cookbook. **IP:** open technique; no patent known [U]. **Maturity:** Widely adopted pattern.

#### Late chunking
- **How:** Encode the whole document with a long-context embedding model first, then pool token embeddings per chunk, so each chunk vector carries document context [V] https://arxiv.org/abs/2409.04701. No extra training needed.
- **Cost:** Needs a long-context embedder; no LLM calls. Cheaper than Contextual Retrieval but with weaker and model/dataset-dependent gains [S] https://arxiv.org/abs/2504.19754.
- **Weak:** Requires model support and long context (memory), only helps the dense side (not BM25).
- **Impl:** `jina-ai/late-chunking` Apache-2.0 [V] GitHub API (last push 2024-12). **Maturity:** Experimental/early.

#### Parent-document, small-to-big, sentence-window, hierarchical / auto-merging
- **How:** Index small units (sentences or small chunks) for matching, return a larger parent (surrounding window or merged parent chunk) for generation. Auto-merging replaces siblings with the parent when enough children are retrieved [S] https://nvidia.github.io/GenerativeAIExamples/latest/notebooks/04_llamaindex_hier_node_parser.html.
- **Cost:** Near zero extra index cost (more rows); no LLM. **Helps:** Precision of match vs completeness of context.
- **Evidence:** Thin. One 2025 clinical paper reports auto-merging 79.5 vs sentence-window 74.5 on one task [S] https://arxiv.org/pdf/2503.17933; practitioner claims only [S]. Merge thresholds need tuning [S] https://genai4a11.github.io/concepts/parent-child-chunking.html.
- **Incremental:** Yes. **Impl:** LlamaIndex (MIT) [V] GitHub API. **Maturity:** Common, cheap, low-risk.

#### Proposition chunking
- **How:** LLM rewrites passages into atomic, self-contained propositions; index propositions [V abstract] https://arxiv.org/abs/2312.06648. Claims proposition indexing outperforms passage-level for dense retrieval (qualitative in abstract).
- **Cost:** One LLM (or a distilled "Propositionizer") pass over all text; high index cost, index grows several times. **Weak:** Loses discourse; code and structured text do not decompose well [U].
- **Verdict:** Costly for modest gains; use only for dense factoid corpora. **Maturity:** Research.

#### Semantic chunking
- **How:** Embed sentences, split at similarity drops or cluster.
- **Evidence against:** Qu, Tu, Bao conclude the computational cost is not justified by consistent gains; fixed-size chunking often matched or beat it on realistic datasets [S] https://arxiv.org/html/2410.13070v1 (the authors' company Vectara posted the same conclusion).
- **Verdict:** Overhyped. Prefer structure-aware splitting (headings, AST).
- **Code corpora:** cAST (AST-based recursive split-and-merge) reports +4.3 Recall@5 on RepoEval and +2.67 Pass@1 on SWE-bench [V abstract] https://arxiv.org/abs/2506.15655.

### 2.5 Query-side techniques

| Technique | How (one line) | Cost | Evidence | Notes |
|---|---|---|---|---|
| Query rewriting / expansion | LLM rewrites to fit retrieval (resolve pronouns, add keywords) | 1 LLM call/query | Standard practice [U] | Cheap, high value for agent-issued conversational queries |
| HyDE | LLM writes a hypothetical answer; embed that [V] https://arxiv.org/abs/2212.10496 | 1 LLM call + embed | Paper claims big gains over Contriever (unsupervised) and parity with fine-tuned retrievers; no numbers in abstract. Gains over strong modern supervised embedders are unverified [U] | Risk: hallucinated drift; mostly helps weak embedders |
| Multi-query / RAG-Fusion | Generate N query variants, retrieve each, merge with RRF [V] https://arxiv.org/abs/2402.03367 | N retrievals + 1 LLM call | Author's manual evaluation only; admits answers "strayed off topic" when generated queries were weak; no baselines [V] | Cheap recall boost; unproven vs plain hybrid |
| Decomposition | Split a complex question into sub-questions | 1+ LLM calls | Underpins IRCoT/Adaptive-RAG | Good for multi-hop |
| Step-back | Ask a more abstract question first [V] https://arxiv.org/abs/2310.06117 | 1 LLM call | PaLM-2L: MMLU physics +7%, chemistry +11%, TimeQA +27%, MuSiQue +7% (abstract; baselines not shown) | Mostly a reasoning prompt, retrieval benefit modest [U] |
| IRCoT | Interleave retrieval with chain-of-thought steps [V] https://arxiv.org/abs/2212.10509 | Several LLM+retrieval rounds | Up to +21 retrieval, +15 QA points (GPT-3, HotpotQA/2Wiki/MuSiQue/IIRC); gains also on Flan-T5-large | In the Han et al. study IRCoT lifted RAG on NQ (68.18 to 71.11) but not HotpotQA (63.88 to 63.81) [V] https://arxiv.org/html/2502.11371v2 |
| FLARE | Generate next sentence as query when token confidence is low [V] https://arxiv.org/abs/2305.06983 | Multiple LLM calls during generation | "Superior or competitive" on 4 long-form tasks | Needs token-probability access; poor fit for API/MCP setting [U] |

All of these are query-time only (inherently lazy), need no index change, and carry no IP concern (published algorithms). Implement via prompts; no particular library needed.

### 2.6 Corrective / reflective / adaptive

- **CRAG:** A lightweight retrieval evaluator scores retrieved documents and triggers different actions, including web search and a decompose-then-recompose filter [V abstract] https://arxiv.org/abs/2401.15884. The evaluator is a fine-tuned model [U, paper body not read]. Cost: evaluator pass per query + optional web call. Use the idea (a relevance gate that escalates), not necessarily the model.
- **Self-RAG:** Trains an LM to emit "reflection tokens" to decide when to retrieve and critique passages and its own output; reports gains over ChatGPT and retrieval-augmented Llama2-chat at 7B/13B [V abstract] https://arxiv.org/abs/2310.11511. Requires a specially trained model, so it is a poor fit for a plugin serving arbitrary agent LLMs. Repo `AkariAsai/self-rag` MIT, last push 2024-05 [V] GitHub API. Maturity: research.
- **Adaptive-RAG:** A small classifier predicts query complexity and routes to no-retrieval, single-step, or iterative retrieval, improving efficiency and accuracy [V abstract] https://arxiv.org/abs/2403.14403. Repo Apache-2.0 (last push 2024-05) [V]. **This is the closest published precedent to the tiered/escalating design**, applied at query level.
- **Long-context vs RAG routing (Self-Route):** With sufficient resources long-context outperforms RAG on average but RAG costs far less; Self-Route lets the model decide which path to use and approaches LC quality at lower cost [V abstract] https://arxiv.org/abs/2407.16833.
- **Agentic / iterative retrieval loops:** The agent issues repeated searches, reads and refines. Search-R1 trains an LLM by RL to issue multiple searches during reasoning, reporting +41% (Qwen2.5-7B) and +20% (Qwen2.5-3B) over RAG baselines across seven QA sets (relative vs absolute unspecified) [V abstract] https://arxiv.org/abs/2503.09516. In our plugin the *calling agent already is* the loop; the server's job is to expose cheap tools (search, expand, read neighbors) and make each call cheap.

### 2.7 Hierarchical summarization indexes

#### RAPTOR
- **How:** Recursively embed, cluster, and LLM-summarise chunks bottom-up into a tree; retrieve across levels [V] https://arxiv.org/abs/2401.18059. With GPT-4, claims +20% absolute accuracy on QuALITY (long-document QA).
- **Index cost:** LLM summarisation call per cluster at every level (roughly proportional to corpus size; exact calls not published in what I read). LinearRAG measured 12.8x and 15.1x slower than itself at 5M/10M tokens [V] https://arxiv.org/html/2510.10114v4.
- **Helps:** Single long document comprehension, summarisation across a long narrative. In GraphRAG-Bench it was weak at fact retrieval (49.25) and complex reasoning (38.59) but best-tier on creative-generation faithfulness (70.85) [V] https://arxiv.org/html/2506.05690v3.
- **Weak:** Tree is rebuilt when corpus changes; summaries of code add little. **Incremental:** `add_documents` exists in the README but whether it incrementally updates the tree could not be established [U] https://github.com/parthsarthi03/raptor.
- **Lazy:** Feasible: build summary nodes only for hot clusters or on request [U design idea].
- **Impl:** `parthsarthi03/raptor` MIT, last push 2024-09 [V] GitHub API (stale). **Maturity:** Widely cited, modest production use.

#### Tree-of-contents / PageIndex-style
- **How:** Build a table-of-contents tree per document (layout extraction, no LLM for the tree itself; an LLM summarises nodes) and let an LLM navigate it at query time ("vectorless") [S, vendor repo] https://github.com/VectifyAI/PageIndex.
- **Cost (vendor-reported):** ~$0.001/page at index time; 98.7% on FinanceBench vs ~50% for vector RAG. These are self-reported and unverified [S]. Good fit for long structured documents (reports, specs); query cost is multiple LLM calls.
- **License:** MIT [V] GitHub API. Incremental updates not documented. Maturity: young, high attention (40k stars), evidence is vendor-only.

### 2.8 Graph-based RAG

Common structure: (a) extract entities (and sometimes relations) per chunk, (b) build a graph, (c) retrieve via neighbourhoods, community summaries, or Personalized PageRank (PPR).

#### Microsoft GraphRAG (standard index; local, global, DRIFT)
- **How:** LLM extracts entities, relationships and optional claims per text unit, summarises them, runs hierarchical Leiden community detection, and LLM-writes community reports. Local search combines graph data with text chunks; Global search map-reduces over community reports; DRIFT starts from community reports, generates follow-up questions and refines them with local search; Basic search is plain vector RAG [V] https://arxiv.org/abs/2404.16130, https://microsoft.github.io/graphrag/query/overview/, https://microsoft.github.io/graphrag/query/drift_search/.
- **Index cost:** LLM calls for every text unit plus every community; the project's own docs estimate graph extraction is roughly 75% of indexing cost [V] https://microsoft.github.io/graphrag/index/methods/. Paper evaluated ~1M-token corpora [V] abstract.
- **Query cost:** Local is moderate (average ~38.7k tokens/query in GraphRAG-Bench), Global is very expensive (~331k tokens/query) [V] https://arxiv.org/html/2506.05690v3. DRIFT adds iterative cost with a tracked budget; no figures published [V] drift docs.
- **Helps:** Global sensemaking ("main themes across the corpus"): paper reports substantial wins on comprehensiveness and diversity vs conventional RAG [V abstract]. Multi-hop (MultiHop-RAG local 71.17 vs RAG 65.77 at 70B) [V] https://arxiv.org/html/2502.11371v2.
- **Weak:** Global search "hallucinates" on unanswerable queries (null-query accuracy 19.27 vs 96.01 for RAG at 8B); loses fine detail; single-hop and NovelQA detail questions worse than RAG (NovelQA 8B: RAG 57.12 vs Community Local 53.03) [V] same Han et al. source. LLM-as-judge position bias affects the original comparisons [V] same.
- **Incremental:** `graphrag update` command with `standard-update`/`fast-update` methods writes to `update_output`; how much work is reused is not documented [V] https://microsoft.github.io/graphrag/cli/.
- **Lazy / cheap variants:** "Fast" index method replaces LLM entity/relation extraction with NLP noun-phrase extraction and text-unit co-occurrence, skips summarisation and claims; the LLM still writes community reports; recommends 50-100 token chunks; produces a noisier graph [V] https://microsoft.github.io/graphrag/index/methods/. LazyGraphRAG below.
- **Impl + license:** `microsoft/graphrag` MIT; v3.3.0 on 2026-10-08; README states "largely in maintenance mode" [V] https://github.com/microsoft/graphrag. 
- **IP:** MIT license; I found no patent filing in a web search, but that search only returned tutorial pages and cannot be treated as a freedom-to-operate check [U] (search: Microsoft GraphRAG patent). The concept is openly published (arXiv 2404.16130).
- **Maturity:** Most-adopted graph RAG (36.6k stars [V] GitHub API); but maintenance mode and costly.

#### LazyGraphRAG
- **How:** Index: NLP noun-phrase extraction builds a concept co-occurrence graph and hierarchical communities from graph statistics; no LLM summarisation. Query: an LLM expands the query into 3-5 subqueries; ranks chunks by embedding similarity and communities by their top chunks; spends a "relevance test budget" with LLM relevance tests in best-first breadth-first order, recursing into sub-communities (iterative deepening); then map (extract claims from relevant chunks' concept subgraph) and reduce (answer) [V] https://www.microsoft.com/en-us/research/blog/lazygraphrag/.
- **Index cost:** Same as vector RAG, 0.1% of full GraphRAG [V] same. **Query cost:** tunable via relevance-test budget; ~vector-RAG cost at low budget; 700x cheaper than GraphRAG Global for comparable quality; at 4% of GraphRAG global cost significantly outperforms all competitors on local and global queries (Microsoft's AP-news benchmark, 100 queries, LLM-judged) [V] same.
- **Independent view:** In GraphRAG-Bench (novel corpus, GPT-4o-mini) Lazy-GraphRAG scored 51.65 fact retrieval (RAG 60.92), 49.22 complex reasoning (RAG 42.93), 58.29 summarisation (RAG 51.30) [V] https://arxiv.org/html/2506.05690v3. So it helps on reasoning/summarisation and loses on fact retrieval versus reranked RAG there.
- **Incremental:** Index is cheap to extend by construction (co-occurrence counts), but communities must be recomputed [U inference]. **Lazy:** it *is* the lazy variant.
- **Impl:** Not found in the open-source GraphRAG query modes (local/global/drift/basic) [V] https://microsoft.github.io/graphrag/query/overview/. Microsoft says it was integrated into Microsoft Discovery and Azure Local (public preview, editor's note 2025-06-06) [V] blog. Earlier statements that it would land in the open library were not confirmed as shipped [S] https://www.marktechpost.com/2024/11/26/microsoft-ai-introduces-lazygraphrag-a-new-ai-approach-to-graph-enabled-rag-that-needs-no-prior-summarization-of-source-data/. Re-implementation from the published description is required.
- **IP:** Algorithm described in a public blog (no paper found [U]); possible patent coverage not checked [U]. Re-implementation risk should be reviewed.
- **Maturity:** Productised inside Microsoft services; no reference OSS.

#### LightRAG
- **How:** LLM extracts entities and relations per chunk into a graph with key-value descriptions; dual-level retrieval (low-level entity-centric, high-level thematic/relation-centric) combined with vectors [V] https://arxiv.org/abs/2410.05779 (EMNLP 2025 per repo).
- **Index cost:** LLM call(s) per chunk. A competing paper measured 4,933 s and ~35.5M prompt + ~51.2M completion tokens on the 2Wiki corpus vs 249.78 s and 0 tokens for LinearRAG; treat as a rival's measurement [V] https://arxiv.org/html/2510.10114v4. **Query cost:** very high in GraphRAG-Bench: ~100.8k tokens/query vs 879 for vanilla RAG [V] https://arxiv.org/html/2506.05690v3.
- **Helps:** Mixed. GraphRAG-Bench: 58.62 fact retrieval (RAG 60.92), 49.07 complex reasoning (RAG 42.93), 48.85 summarisation (RAG 51.30); strong on creative-generation faithfulness [V] same.
- **Incremental:** Yes: incremental insert and (since 2025-08) document deletion with automatic knowledge-graph regeneration; query modes local/global/hybrid/naive/mix, optional reranker; storage backends include Postgres, Neo4j, Qdrant, Milvus, MongoDB, OpenSearch, Memgraph [V] https://github.com/HKUDS/LightRAG.
- **License:** MIT [V]. Very active (v1.5.7 on 2026-09-02, pushes through 2026-11-14, 40.7k stars) [V] GitHub API.
- **Lazy:** Not natively; one could skip entity extraction for cold chunks [U idea].
- **Maturity:** Widely adopted, rapidly changing API.

#### HippoRAG and HippoRAG 2
- **How:** LLM OpenIE extracts entities/triples; build a KG linking phrase nodes (HippoRAG 2 adds passage nodes and contextualisation); at query time identify query entities, run Personalized PageRank over the graph, rank passages; HippoRAG 2 adds an LLM triple-filtering step [V] https://arxiv.org/abs/2405.14831, https://arxiv.org/abs/2502.14802.
- **Index cost:** One LLM OpenIE pass per passage. On 2Wiki: 1,147 s and ~4.98M prompt + ~1.22M completion tokens for HippoRAG 2 (LinearRAG's measurement) [V] https://arxiv.org/html/2510.10114v4. **Query cost:** low: ~1,008 tokens/query vs 879 for vanilla RAG [V] https://arxiv.org/html/2506.05690v3. HippoRAG v1 claims retrieval 10-30x cheaper and 6-13x faster than IRCoT at comparable or better multi-hop quality [V abstract].
- **Helps:** Multi-hop and associativity. HippoRAG 2 claims +7% over the best embedding model on associative memory tasks and no loss on factual recall [V abstract] https://arxiv.org/abs/2502.14802. In GraphRAG-Bench it was the only graph method matching RAG on fact retrieval (60.14 vs 60.92) while beating it on complex reasoning (53.38 vs 42.93) and summarisation (64.10 vs 51.30) [V].
- **Weak:** KG omits many entities (a KG-only retriever covered only ~65% of answer entities in Han et al.; HippoRAG 2 is robust because it integrates passages) [V] https://arxiv.org/html/2502.11371v2; OpenIE quality depends on the LLM.
- **Incremental:** Yes; repo's MCP server `index` adds passages (skipping duplicates) and `delete` removes by text or source_id; persisted indexes are tied to model and config, so changing embedding/LLM requires re-indexing [V] https://github.com/OSU-NLP-Group/HippoRAG.
- **Lazy:** Could defer OpenIE to first retrieval hit (design idea [U]); LinearRAG is an LLM-free variant of the same idea.
- **License:** MIT [V] GitHub API; active (push 2026-10-06). **Maturity:** Best-evidenced graph retriever; ICML 2025.

#### nano-graphrag, fast-graphrag
- **nano-graphrag:** ~1,100-line hackable reimplementation of GraphRAG with local/global/naive modes; MIT; content keyed by MD5 so duplicates are skipped on insert, but communities and reports are recomputed on every insert; global search uses top-K communities rather than full map-reduce [V] https://github.com/gusye1234/nano-graphrag. Last push 2026-01-27 (slow maintenance) [V] GitHub API.
- **fast-graphrag:** MIT; uses PPR for retrieval (citing HippoRAG), supports incremental inserts and checkpointing; README claims $0.08 vs $0.48 for GraphRAG on one book (vendor, single dataset) [S] https://github.com/circlemind-ai/fast-graphrag. Last push 2025-11-01 [V] GitHub API. In GraphRAG-Bench: 56.95 fact, 48.55 complex, 56.41 summarisation at ~4.2k tokens/query [V] https://arxiv.org/html/2506.05690v3.
- **Verdict:** Good reference code for a minimal graph tier; neither is a heavy dependency.

#### PathRAG
- **How:** Flow-based pruning of an LLM-built graph to key relational paths between retrieved nodes, passed as ordered paths [S] https://arxiv.org/pdf/2502.14902.
- **Evidence:** 57.09% average win rate vs LightRAG and 59.93% vs GraphRAG in v2, LLM-judged on the authors' benchmarks (v1 claimed 58.46%/60.44%) [S] https://arxiv.org/html/2502.14902v2. Not in GraphRAG-Bench.
- **License:** **The repository has no license file** (GitHub API reports no license; contents list shows none) [V] https://api.github.com/repos/BUPT-GAMMA/PathRAG/contents. Under default copyright this means "all rights reserved": do not copy code. **Maturity:** Research-only.

#### KAG (Ant Group)
- **How:** Builds a schema-aware knowledge graph on OpenSPG with "mutual indexing" between graph and chunks and logical-form-guided hybrid reasoning (planning, retrieval, numeric calculation operators); "Lightweight Build" claims 89% lower knowledge-construction token cost [V README claims] https://github.com/OpenSPG/KAG.
- **Cost/infra:** Docker Compose product mode with OpenSPG services; Python 3.10+. Heavy for a local single-machine plugin.
- **License:** Apache-2.0; v0.8.0 (2025-06-27); last push 2026-01-28 [V]. **Maturity:** Industrial (finance/gov domains) but heavyweight, mostly Chinese-language ecosystem [U].

#### GFM-RAG / G-reasoner (graph foundation models)
- **How:** A pretrained GNN retriever (checkpoints 8M and 34M params) runs over a KG index; can be zero-shot or fine-tuned [V] https://github.com/RManLuo/gfm-rag.
- **Cost:** Needs CUDA 12 and Python 3.12; KG construction uses NER/entity linking (README does not say whether an LLM is required) [V]. Fine-tuning requires labelled query-document pairs.
- **License:** Apache-2.0; active (push 2026-09-08) [V]. **Maturity:** Research with released code. GPU requirement conflicts with a lightweight local plugin.

#### LinearRAG and other 2025-2026 lightweight graph RAG
- **LinearRAG (ICLR 2026):** "Tri-Graph" of passages, sentences and entities connected by containment edges (two sparse matrices); spaCy NER for entities, no relation extraction, no LLM tokens at index time; retrieval activates entities through sentence-level semantic bridging with pruning threshold, then PPR over passage-entity graph [V] https://arxiv.org/html/2510.10114v4. Results (Contain-Acc / GPT-Acc): HotpotQA 64.30/66.50 (HippoRAG 2 62.90/64.30), 2Wiki 70.20/63.70, MuSiQue 33.90/37.00 (HippoRAG 2 31.00/35.00) [V]. Incremental updates feasible in principle (segment, NER, add edges) but no experiment reported [V]. Slower retrieval than RAPTOR/E2GraphRAG acknowledged. **License GPL-3.0** [V] GitHub API; re-implement the idea or isolate behind a process boundary after legal review.
- **E2GraphRAG:** Builds a summary tree and entity graph with spaCy; claims up to 10x faster indexing than GraphRAG and 100x retrieval speedup over LightRAG; still uses an LLM for the summary tree [S] https://arxiv.org/html/2505.24226v4. Official repo license not confirmed (a one-star unofficial repo is MIT) [U].
- **KET-RAG:** LLM builds a KG skeleton only over key chunks; claims >10x lower indexing cost than GraphRAG at comparable/superior retrieval [S] https://fugumt.com/fugumt/paper_check/2502.09304v2_enmode. License unchecked [U].
- **TERAG, NodeRAG, EHRAG, TIGRAG, NoLLMRAG, HyperGraphRAG:** Several 2025-2026 preprints pursue non-LLM or minimal-LLM graph construction (TERAG: few LLM prompts + non-LLM graph [S] https://arxiv.org/pdf/2509.18667v1; TIGRAG: token co-occurrence graph + neural reranking + iterative entity-driven loop, abstract has no numbers [V abstract] https://arxiv.org/abs/2606.30093; EHRAG: lightweight hypergraph [S] https://arxiv.org/pdf/2604.17458; NoLLMRAG: anonymous ICLR submission under review, claims unvetted [S] search summary). All are preprint-level; none independently replicated that I could find.
- **Convergence pattern:** The cheap end of graph RAG is converging on (1) NER or noun-phrase entities, (2) chunk/sentence-entity bipartite graph, (3) PPR or spreading activation, (4) fused with dense/BM25 results. This is the best candidate for the plugin's first graph tier.

#### LLM-free graph construction and entity linking
- **How:** spaCy NER or noun-phrase extraction (spaCy MIT [V] raw LICENSE), co-occurrence within sentence/chunk windows, optional embedding-based entity alias merging, hierarchical community detection from graph statistics (Leiden). For code, language-aware symbol graphs (imports, definitions, calls) are an LLM-free analogue [U design idea].
- **Cost:** CPU-only, linear in corpus. **Weak:** Noisy entity sets, no relation semantics, entity-linking errors cascade. Microsoft's own Fast method gives a "noisier, less useful outside GraphRAG" graph [V] https://microsoft.github.io/graphrag/index/methods/.
- **Incremental:** Yes (append nodes/edges; community re-detection periodic). **Libraries:** networkx BSD-3 [V] LICENSE; Leiden implementations (graspologic, leidenalg, igraph) licenses not re-checked [U].

#### Personalized PageRank (PPR)
- **How:** Random walk with restart from seed entities/passages; scores passages by proximity in the graph. Core of HippoRAG, fast-graphrag, LinearRAG.
- **Cost:** Sparse matrix iteration; milliseconds to low seconds for graphs of 10^5-10^6 nodes [U]. No LLM. **Weak:** Seed selection quality; hub nodes need damping; graph density matters (GraphRAG-Bench: density correlates with retrieval quality; HippoRAG 2 had the densest graph, average degree 8.75-13.31, vs 1.48-1.82 for MS-GraphRAG) [V] https://arxiv.org/html/2506.05690v3.
- **Incremental:** Yes (recompute walk). **Impl:** networkx/scipy (BSD). **Maturity:** Classic, well understood.

### 2.9 Other notable 2025-2026 approaches

#### Cache-augmented generation (CAG) and long-context stuffing
- **How:** Preload the whole corpus into the model context / KV cache; no retrieval [V] https://arxiv.org/abs/2412.15605. Works only if the corpus fits; the reference README concedes degradation with very long contexts [S] https://github.com/SpeedReach/CAG.
- **Evidence:** Long-context beats RAG on average given enough resources but RAG costs far less [V] https://arxiv.org/abs/2407.16833. Chroma's 2025 "context rot" report: performance becomes less reliable as input grows even on simple tasks, across 18 LLMs [S] https://trychroma.com/research/context-rot (summaries via search; report not fully read).
- **Incremental:** Cache must be rebuilt on change [S] https://dev.co/ai/rag/cag. Anthropic's rule of thumb: under ~200k tokens just include everything [V] https://www.anthropic.com/engineering/contextual-retrieval.
- **Role in tiers:** Tier 0 for tiny corpora, via the calling agent's own context and prompt caching, not something the MCP server implements.

#### Index-free agentic search
- **How:** The agent explores with grep/glob/read and iterates; no index to maintain. Reportedly Claude Code replaced an early vector DB with this, and the claimed reasons are staleness, setup/invalidation burden, and security of a second copy of code; downsides are higher token use and latency [S] https://www.mindstudio.ai/blog/is-rag-dead-what-ai-coding-agents-use-instead. One summary reports agentic keyword retrieval at 94.5% of RAG faithfulness on one test and beating RAG by 6 points on FinanceBench (30.40% vs 24.24%) [S, small, single-benchmark]. Cursor reportedly finds semantic + grep combined best [S] https://www.morphllm.com/agentic-search (vendor).
- **Implication:** For code corpora, Tier 1 should be hybrid lexical+semantic search exposed as agent tools, not a replacement for the agent's own exploration.

#### Memory-style RAG (agent memory)
- **Mem0:** Extracts, consolidates and retrieves key facts from conversations; on LOCOMO reports 26% relative gain on LLM-judge metric vs OpenAI memory, 91% lower p95 latency and >90% token savings vs full-context (abstract, self-reported) [V] https://arxiv.org/abs/2504.19413. Apache-2.0, 69k stars [V] GitHub API.
- **Zep / Graphiti:** Temporally-aware knowledge graph with bi-temporal edges and automatic fact invalidation; reports 94.8% on DMR (vs 93.4% MemGPT) and up to 18.5% better LongMemEval with 90% lower latency (self-reported) [V abstract] https://arxiv.org/abs/2501.13956. Graphiti: Apache-2.0, needs Neo4j, FalkorDB or Neptune; many LLM calls per ingested episode; ingestion needs capable models for structured output [V] https://github.com/getzep/graphiti. Best fit for the **temporal** query type, but heavy infrastructure.
- **Cognee:** Apache-2.0, 33k stars [V] GitHub API (not otherwise evaluated).
- **Maturity:** Fast-moving; benchmarks are vendor-authored.

#### Query-time agentic RL retrieval
- Search-R1 (see 2.6): training-time technique; not directly deployable inside the plugin.

---

## 3. Master comparison table

(Approximate; "LLM" = LLM calls. Numbers only where verified above.)

| Technique | Index-time LLM | Index compute | Query LLM | Best for | Incremental | Lazy variant | License of best ref impl |
|---|---|---|---|---|---|---|---|
| BM25 / FTS5 | none | trivial | none | identifiers, exact terms | yes | n/a | public domain / MIT / Apache |
| Learned sparse | none | 1 encoder pass/chunk | 0-1 encoder | vocabulary mismatch | yes | no | **NC-SA (SPLADE)**; Apache (OpenSearch doc-v3) |
| Dense | none | 1 embed/chunk | none | paraphrase | yes | partial | many Apache/MIT |
| Hybrid RRF/CC | none | none | none | all | n/a | n/a | n/a |
| Cross-encoder rerank | none | none | N passes | precision | n/a | inherent | Apache (BGE, Qwen3, mxbai) |
| ColBERT / PLAID | none | 1 pass + big storage | none | out-of-domain | limited [U] | no | MIT / Apache |
| LLM listwise rerank | none | none | several calls | hard relevance | n/a | inherent | MIT (RankZephyr) |
| Contextual Retrieval | 1 call/chunk (~$1.02/M tokens) | + embed | none | cross-chunk ambiguity | per-doc | feasible | technique only |
| Late chunking | none | long-context embed | none | cross-chunk ambiguity (dense) | per-doc | no | Apache |
| Parent/sentence-window | none | + rows | none | context completeness | yes | n/a | MIT (LlamaIndex) |
| Proposition chunking | LLM pass over all text | high | none | dense factoid | per-doc | no | n/a |
| HyDE / multi-query / decomposition / step-back | none | none | 1+ calls | recall, multi-hop | n/a | inherent | n/a |
| IRCoT / FLARE | none | none | many rounds | multi-hop / long-form | n/a | inherent | n/a |
| CRAG / Adaptive-RAG | none | small classifier | gate or router | routing / robustness | n/a | inherent | Apache (Adaptive-RAG) |
| Self-RAG | fine-tune LM | training | none beyond LM | research | n/a | no | MIT |
| RAPTOR | LLM per cluster per level | embed | none | long-doc summary | unclear | feasible | MIT (stale) |
| PageIndex | LLM per node | low | multi-call navigation | long structured docs | undocumented | inherent | MIT |
| MS GraphRAG standard | LLM per chunk + community | high | local ~39k tok; global ~331k tok | global sensemaking | `update` cmd | Fast mode | MIT (maintenance) |
| LazyGraphRAG | none (NLP only) | NLP | many relevance tests (budgeted) | global + local, cheap | by construction | is lazy | no OSS reference |
| LightRAG | LLM per chunk | high | ~101k tok/query | mixed | yes + delete | no | MIT |
| HippoRAG 2 | OpenIE per passage | high | ~1k tok/query + filter | multi-hop | yes | partial | MIT |
| nano/fast-graphrag | LLM per chunk | med | low-med | hackable minimal | yes | no | MIT |
| LinearRAG | none | NER, linear | none | multi-hop, cheap | in principle | is lazy-ish | **GPL-3.0** |
| PathRAG | LLM per chunk | high | path prompts | research | n/a | no | **none** |
| KAG | LLM (lightweight mode cuts 89%) | high + Docker | logical-form solver | schema-rich domains | yes [U] | no | Apache-2.0 |
| GFM-RAG | NER/EL (+LLM?) | GPU | GNN pass | zero-shot graph retrieval | rebuild graph [U] | no | Apache-2.0 |
| Graphiti/Zep | LLM per episode | graph DB | hybrid | temporal / memory | yes | no | Apache-2.0 |
| Mem0 | LLM per message | low | low | conversational memory | yes | no | Apache-2.0 |

---

## 4. When graph RAG does NOT beat strong hybrid + rerank, and what predicts that it will

### 4.1 Honest negative evidence

1. **Simple / single-hop fact retrieval:** Reranked RAG is best or tied. GraphRAG-Bench's own guidance: basic RAG's "straightforward retrieval method is sufficient" and graph processing can add noise to simple queries [V] https://arxiv.org/html/2506.05690v3. In the same table, fact-retrieval accuracy: RAG 60.92, HippoRAG 2 60.14, LightRAG 58.62, Fast-GraphRAG 56.95, LazyGraphRAG 51.65, MS-GraphRAG 49.29, RAPTOR 49.25 (novel corpus, GPT-4o-mini).
2. **Medical (tight-structure) corpus:** RAG reranked scored 64.73 fact retrieval and 65.75 summarisation; MS-GraphRAG collapsed to 38.63 on fact retrieval [V] same source.
3. **Natural Questions / HotpotQA in Han et al.:** RAG F1 64.78/60.04 (8B) vs Community-Local 63.01/61.66 and HippoRAG 2 61.03/63.01; KG-only GraphRAG 34.28 and 25.02. Graph methods roughly tie or lose on NQ and gain a point or two on HotpotQA [V] https://arxiv.org/html/2502.11371v2.
4. **Token parity erases much of the multi-hop win:** RAG with a matched context budget scored 71.01 vs Community-GraphRAG 71.17 on MultiHop-RAG [V] same.
5. **Summarisation/detail:** GraphRAG returns entity/relation structure that lacks the detail of source text; ROUGE-2 on QMSum 6.32 (RAG) vs 5.64 (Community Local) and 3.23 (Global) at 8B [V] same.
6. **Unanswerable queries:** Global search failed on null questions (19.27 vs RAG 96.01); Integration of both dropped null accuracy to 50.17 [V] same. Any escalation design needs an abstain path.
7. **Prior-work summary cited by GraphRAG-Bench:** up to 13.4% lower accuracy on NQ and 16.6% lower on time-sensitive queries vs vanilla RAG (citing Han et al.) [V as cited in] https://arxiv.org/html/2506.05690v3.
8. **KG coverage gaps:** only ~65.8% (HotpotQA) and ~65.5% (NQ) of answer entities appear in the constructed KG [V] https://arxiv.org/html/2502.11371v2.
9. **Graph construction model quality is not monotone:** GPT-4o vs GPT-4o-mini graph builder: MultiHop-RAG 70B improved 71.17 to 75.08 but 8B went 69.01 to 68.74 [V] same.
10. **Cost:** Han et al. construction cost per corpus (time units unspecified): RAG 135 vs KG-GraphRAG 7,702 vs Community-GraphRAG 5,560 on MultiHop-RAG [V] same.
11. **Evidence caveat:** The benchmarks are Wikipedia, news, novels and guidelines; none are code repositories or personal agent notes. Applicability to the plugin's actual corpora is **unproven** (my assessment).

### 4.2 What predicts that graph methods pay off

Consolidated from the evidence above (inference marked where mine):

- **Query type:** multi-hop / bridging (answer needs facts from 2+ passages joined by an entity), global "themes across the corpus" questions, and contextual summarisation. Not single-hop lookups [V] https://arxiv.org/html/2506.05690v3, https://arxiv.org/html/2502.11371v2.
- **Corpus entity density / interconnectedness:** GraphRAG-Bench finds graph-structure density strongly correlates with retrieval quality [V abstract-level via search summary https://iclr.cc/virtual/2026/poster/10007992]; entity/relation density per corpus ranged from 170.6/73.2 (UltraDomain) to 39.3/12.7 (HotpotQA) to 10.1/3.82 (MultiHop-RAG) [V] https://arxiv.org/html/2506.05690v3. Practical proxy for the plugin: ratio of distinct linked entities per chunk and fraction of entities occurring in 2+ documents (my inference).
- **Corpus size:** GraphRAG-Bench reports GraphRAG performance is stable as corpus grows whereas standard RAG degrades on complex reasoning [S via search summary] https://aitopics.org/doc/arxivorg:24EE30A6 (abstract-level; numbers not verified).
- **Heterogeneous documents with entity aliasing** (the same thing named differently across files): entity linking adds value only here (my inference).
- **Complementarity:** Because 13.6% of queries are solved only by GraphRAG, an additional graph tier increases coverage even where it does not win on average [V] Han et al.; hence "merge, don't replace".
- **Recommended evidence-based router signals:** query classified as multi-hop/global (Adaptive-RAG style [V] https://arxiv.org/abs/2403.14403), first-tier retrieval low-confidence (rerank score gap), agent re-querying the same topic repeatedly [U design], corpus size beyond what fits in the prompt (~200k tokens [V] Anthropic).

---

## 5. Candidate tier ladders

Design rules supported by the evidence: (a) every tier must degrade gracefully to the one below (RAG remains the strongest single method on simple queries); (b) escalation merges results (Integration beat Selection) rather than replacing; (c) cheap deferred work beats eager work until usage proves the need.

### Ladder A - "Retrieval-quality ladder" (conservative; mostly non-graph until the end)

| Tier | Contents | Index-time cost | Compose within tier | Boundary to next |
|---|---|---|---|---|
| T0 | Index-free: agent grep/glob/read, or whole corpus in prompt if < ~200k tokens | none | agent loop | corpus > prompt budget or repeated agent miss/re-query |
| T1 | BM25 (FTS5 with field weights) + small local dense embedder, RRF fusion; structure-aware chunks (heading/AST) with zero-LLM heading-path prefix | CPU embeddings | RRF -> CC when labels exist; parent-document/sentence-window expansion | measurable first-stage misses (low rerank margin, agent re-asks) |
| T2 | + cross-encoder rerank (local), query rewrite / multi-query, small-to-big | none extra | rewrite+multi-query+rerank compose freely | recall failures that rerank cannot fix (vocabulary/context loss) |
| T3 | + index-time enrichment: Contextual Retrieval (LLM per chunk, cached) and/or learned sparse / late interaction; Adaptive-RAG-style router; IRCoT-style iteration for multi-hop | LLM per chunk (~$1/M tokens with caching) | enrichment composes with everything below | multi-hop/global query share high AND entity density high |
| T4 | + LLM-free entity graph (NER, tri-graph, PPR) fused with T3 results | CPU only | graph score fused by RRF with T3 | still failing multi-hop or need corpus-wide synthesis |
| T5 | + eager LLM graph (HippoRAG 2-class OpenIE) and RAPTOR/community summaries for global queries | LLM per passage + clusters | selection + integration of RAG and graph answers | n/a |

Evidence for the ordering: BM25 strong baseline and rerank/late-interaction best-in-class but pricey [V] BEIR; Contextual Retrieval stack 5.7% to 1.9% [V]; LLM-free graph reaches HippoRAG-2-level multi-hop accuracy at zero index tokens [V] LinearRAG; HippoRAG 2 is the only eager graph method not losing on fact retrieval [V] GraphRAG-Bench.

### Ladder B - "Lazy-graph ladder" (defer all LLM work to query time as long as possible)

| Tier | Contents | Notes |
|---|---|---|
| L0 | As T0 above | |
| L1 | BM25 + dense + RRF, structure-aware chunks | |
| L2 | + cross-encoder rerank + query-side LLM techniques (rewrite, multi-query, decomposition) | all query-time |
| L3 | + LLM-free concept graph (noun phrases/NER co-occurrence, communities from graph statistics) built in the background | LazyGraphRAG-style index [V] blog; no LLM |
| L4 | Lazy graph query: LLM relevance testing with a budget, best-first over chunks and communities, iterative deepening, map-reduce on a concept subgraph | budget is the cost dial; ~vector-RAG cost at low budget [V] blog. Needs re-implementation. |
| L5 | Query-driven materialisation: persist LLM outputs (contextual prefixes, entity extractions, community summaries) only for regions queries touch repeatedly; promote to eager extraction for hot regions | not published as such; design extension [U] |
| L6 | Full eager LLM graph (LightRAG/HippoRAG 2/GraphRAG) only for hot, dense, interconnected corpora | |

Boundaries: L3 is bounded by CPU; L4 is the first tier with a recurring LLM bill; L5 converts query spend into index assets. Evidence: LazyGraphRAG cost claims [V], but GraphRAG-Bench shows Lazy-GraphRAG under-performing reranked RAG on fact retrieval (51.65 vs 60.92) [V], so L4 must be invoked only for complex/global queries and fused with L2 results.

### Ladder C - "Agentic / memory ladder" (for coding and assistant agents; index-light)

| Tier | Contents |
|---|---|
| A0 | Agent-native tools only: grep, glob, read, prompt-cached context |
| A1 | Server-side lexical index (FTS5/BM25 with path/symbol fields) as a fast tool |
| A2 | + local embeddings and hybrid fusion, AST-aware chunking (cAST) [V] |
| A3 | + rerank, small-to-big "expand" tool, and a "relevance gate" (CRAG idea) that reports retrieval confidence to the agent so the agent decides to re-query |
| A4 | + LLM-free symbol/entity graph (imports, definitions, references, shared entities) with PPR exposed as a "related to" tool |
| A5 | + memory layer for durable facts and temporal change (Mem0 / Graphiti-style, LLM per memory write) and optional community summaries for "what are the main themes" queries |

Evidence: coding agents reportedly do well with agentic search and hybrid lexical+semantic [S]; temporal queries are where Graphiti-class memory has its (self-reported) edge [V abstract]; cAST gains [V abstract]. This ladder moves the router *into the agent* so the server stays simple.

### What composes inside a tier vs what defines a boundary

- **Composes freely (additive, cheap, stateless):** hybrid fusion, rerank, query rewrite/multi-query/step-back, parent-document expansion, heading-path prefixes, relevance gates.
- **Tier boundaries (change the index or add recurring cost):** (1) adding a second index type (dense, then sparse/late-interaction); (2) per-chunk LLM enrichment (Contextual Retrieval, propositions); (3) entity graph without LLM; (4) LLM-built graph or hierarchical summaries; (5) global-query machinery (communities + map-reduce); (6) memory/temporal graph.
- **Recommended escalation triggers (design proposal, mine):** corpus tokens vs prompt budget; fraction of queries classified multi-hop/global; first-stage failure signals; entity density; document churn (high churn favors lazy over eager); cumulative query spend on a region (to justify promotion).

---

## 6. Quality-per-cost ranking and what is overhyped

### Best quality per cost (highest first)
1. **BM25/FTS5 + dense + RRF** - near-free, solid baseline; BM25 robust [V] BEIR.
2. **Cross-encoder rerank** (Apache-2.0 models available) - the strongest cheap precision lever; best baseline in GraphRAG-Bench [V].
3. **Structure-aware chunking with heading/path prefixes and parent/small-to-big expansion** - near-zero cost, supported by AST-chunking results [V cAST].
4. **Query rewriting / multi-query / decomposition** - only query-time LLM cost; benefit largest for multi-hop (IRCoT up to +15 QA points [V abstract]).
5. **Contextual Retrieval** - $1.02/M tokens for 35-67% fewer failed retrievals (Anthropic's data) [V]; best LLM-at-index-time buy.
6. **LLM-free graph + PPR (LinearRAG-class)** - zero index tokens, strong multi-hop [V]; still a preprint-to-ICLR-level evidence base on QA benchmarks.
7. **HippoRAG 2** - best-evidenced LLM-built graph; query cost near vector RAG [V]; index cost real.
8. **LazyGraphRAG-style lazy graph queries** - highly attractive economics per Microsoft [V] but vendor benchmark and no OSS reference.

### Overhyped relative to evidence
- **Semantic chunking** - cost not justified [V Qu et al.].
- **Eager LLM-built GraphRAG for general queries** - loses to reranked RAG on fact retrieval and detail; Global search ~331k tokens/query [V].
- **LightRAG's query cost** - ~101k tokens/query in an independent benchmark despite "simple and fast" positioning [V] (the repo is nonetheless popular and well maintained).
- **PathRAG** - LLM-judged win rates only, no license [V/S].
- **Self-RAG** - requires a special fine-tuned model; stale repo [V].
- **HyDE / RAG-Fusion / FLARE as universal upgrades** - evidence is paper-specific or manual; verify on our own eval before enabling [V abstracts, U for modern baselines].
- **PageIndex** - 98.7% FinanceBench is vendor-reported on one domain [S].
- **Memory-system benchmarks (Mem0, Zep)** - authors' own comparisons, and they disagree with each other on LOCOMO/DMR baselines [S] (not verified further).
- **RAPTOR for factoid QA** - weak (49.25 fact retrieval) [V]; good only for narrative summarisation.
- **"CAG kills RAG"** - only applies when the corpus fits in context; context rot and cost argue against stuffing large contexts [V/S].

---

## 7. IP and license register

| Item | License | Status / flag | Source |
|---|---|---|---|
| microsoft/graphrag | MIT | OK; maintenance mode | https://api.github.com/repos/microsoft/graphrag |
| HKUDS/LightRAG | MIT | OK | GitHub API |
| OSU-NLP-Group/HippoRAG | MIT | OK | GitHub API |
| gusye1234/nano-graphrag, circlemind-ai/fast-graphrag | MIT | OK | GitHub API |
| OpenSPG/KAG, RManLuo/gfm-rag | Apache-2.0 | OK; heavy infra | GitHub API |
| parthsarthi03/raptor | MIT | OK; stale since 2024-09 | GitHub API |
| VectifyAI/PageIndex | MIT | OK | GitHub API |
| getzep/graphiti, mem0ai/mem0, topoteretes/cognee | Apache-2.0 | OK | GitHub API |
| stanford-futuredata/ColBERT, illuin-tech/colpali, lightonai/pylate | MIT | OK | GitHub API |
| AnswerDotAI/RAGatouille, rerankers; jina-ai/late-chunking | Apache-2.0 | OK | GitHub API |
| AkariAsai/self-rag | MIT | OK; stale | GitHub API |
| starsuzi/Adaptive-RAG | Apache-2.0 | OK; stale | GitHub API |
| **DEEP-PolyU/LinearRAG** | **GPL-3.0** | **Copyleft: do not link/copy into a permissive plugin; re-implement idea** | https://api.github.com/repos/DEEP-PolyU/LinearRAG |
| **BUPT-GAMMA/PathRAG** | **no license file** | **All rights reserved by default; do not copy** | https://api.github.com/repos/BUPT-GAMMA/PathRAG/contents |
| **naver/splade code and `naver/splade-v3` weights** | **CC BY-NC-SA 4.0** | **Non-commercial + share-alike** | https://raw.githubusercontent.com/naver/splade/main/README.md ; https://huggingface.co/api/models/naver/splade-v3 |
| **jina-reranker-v2-base-multilingual, jina-embeddings-v3, jina-colbert-v2** | **CC BY-NC-4.0** | **Non-commercial** | Hugging Face API |
| google/embeddinggemma-300m | Gemma license | Custom terms, not OSI | HF API |
| BAAI/bge-m3 (MIT); bge-reranker-v2-m3, Qwen3-Embedding/Reranker, mxbai-rerank-base-v2, nomic-embed-text-v1.5, gte-modernbert-base (Apache-2.0); answerai-colbert-small-v1, GTE-ModernColBERT-v1 (Apache-2.0); colbertv2.0 (MIT); opensearch doc-v3-distill (Apache-2.0) | permissive | OK | HF API |
| vidore/colpali-v1.3 (MIT), colqwen2-v1.0 (Apache-2.0) | permissive | OK (base-model terms not re-examined) | HF API |
| neo4j-graphrag-python | Apache-2.0 plus PSF-licensed parts | OK (API reported NOASSERTION) | https://raw.githubusercontent.com/neo4j/neo4j-graphrag-python/main/LICENSE.txt |
| **FalkorDB (graph DB)** | **SSPLv1** | **Not OSI open source; avoid bundling** | https://raw.githubusercontent.com/FalkorDB/FalkorDB/master/README.md |
| Memgraph | BSL 1.1 / Enterprise licence | **Source-available, not permissive** | https://raw.githubusercontent.com/memgraph/memgraph/master/LICENSE |
| Neo4j server | mixed; Community Edition believed GPLv3 | **Unverified; treat as copyleft** [U] | https://raw.githubusercontent.com/neo4j/neo4j/dev/LICENSE.txt (only points to NOTICE) |
| Kuzu | MIT | OK; reported deprecated by Graphiti ("no longer maintained") | https://raw.githubusercontent.com/kuzudb/kuzu/master/LICENSE ; https://github.com/getzep/graphiti |
| networkx (BSD-3), spaCy (MIT), tantivy (MIT), sqlite-vec / LanceDB / Qdrant / Chroma (Apache-2.0), BM25S (MIT), Pyserini (Apache-2.0) | permissive | OK | GitHub API / LICENSE |

**Patents:** I found no patent claims on GraphRAG, LightRAG, HippoRAG, RAPTOR, ColBERT, Contextual Retrieval or LazyGraphRAG, but the only search I ran (Microsoft GraphRAG) returned tutorial pages and no patent database results. **No patent search was performed on the others. This is not a freedom-to-operate opinion.** If shipping commercially, commission a proper patent search, with first priority on LazyGraphRAG (described only in a blog, possibly patent-pending; unverified) and Microsoft-originated methods. MIT/Apache licenses carry implicit (MIT) or explicit (Apache-2.0) patent terms for the licensed code but do not cover independent re-implementations of the described method.

**AGPL/GPL:** No AGPL found among the surveyed retrieval libraries. GPL-3.0: LinearRAG. Neo4j Community GPLv3 unverified.

---

## 8. Recommendations for the design

1. **Ship Ladder A as the default skeleton with Ladder B's lazy graph as the first graph step**, and keep Ladder C's agent-as-router ideas: expose retrieval confidence and "expand/neighbor/related" tools so the calling agent drives escalation.
2. **Make graph tiers merge, not replace:** fuse graph-derived candidates with hybrid+rerank results (RRF) and keep an abstain/low-confidence signal (global search failed null queries at 19.27 vs 96.01) [V].
3. **Build the LLM-free entity graph in the background once the corpus passes a size threshold**; make the PPR/spreading-activation step a cheap query-time option. Re-implement from the paper (NER + passage/sentence/entity edges) to avoid GPL.
4. **Treat LLM index-time spend as promotable per region** (contextual prefixes, extraction, summaries) driven by actual query hits (design proposal [U]).
5. **Build an in-plugin evaluation harness first** (golden queries over the user's own corpora: single-hop, multi-hop, global, temporal). Published benchmarks do not cover code or personal agent notes, and several "wins" are LLM-judged.
6. **Avoid for the permissive baseline:** SPLADE weights/code, jina models, FalkorDB, GPL LinearRAG code, unlicensed PathRAG.

---

## 9. Claims I could not verify from a primary source

- Whether LazyGraphRAG has ever been released as open-source code; it is not in the GraphRAG v3.3.0 query modes documented at https://microsoft.github.io/graphrag/query/overview/. Earlier "will be integrated into the OSS library" statements are secondary [S].
- Whether any patent or patent application covers GraphRAG, LazyGraphRAG, HippoRAG, RAPTOR, Contextual Retrieval, ColBERT/PLAID or LightRAG (not searched beyond one web query; no result).
- Whether RAPTOR supports true incremental tree updates (README shows `add_documents` but behaviour unclear).
- Incremental update support for ColBERT/PLAID indexes, KAG, GFM-RAG, PageIndex, RAGatouille (not established from docs read).
- BM25F equivalence of SQLite FTS5 per-column weights.
- RRF's original k=60 provenance (only a secondary source); original Cormack et al. 2009 paper not fetched.
- OpenSearch `v3-gte` model license (model card could not be read); BEIR numbers for OpenSearch models are from search-result summaries.
- CRAG's evaluator being a fine-tuned T5 and Self-RAG's training details beyond the abstract (paper bodies not read).
- HyDE/step-back/RAG-Fusion benefit over modern strong embedders and rerankers (abstract-level evidence only).
- The claim that cross-encoder reranking can hurt multi-hop bridge retrieval (single preprint; abstract page did not confirm).
- "Claude Code replaced its vector DB with agentic search" and the date (May 2025): secondary sources only [S].
- Chroma "context rot" report details (18 models, failure patterns): from search summaries, report not fully read.
- Neo4j Community Edition being GPLv3 (LICENSE file only points to NOTICE).
- E2GraphRAG, KET-RAG, TERAG, NodeRAG, EHRAG, TIGRAG, NoLLMRAG performance and license claims (preprint abstracts or summaries only; no independent replication found).
- Mem0/Zep/PageIndex benchmark numbers: vendor- or author-reported only.
- GraphRAG-Bench claim that GraphRAG performance is stable as corpus size grows while standard RAG degrades (from the paper's abstract-level summary, numbers not seen).
- All query-latency estimates for PPR on 10^5-10^6-node graphs (my estimate, no benchmark cited).
- Exact number of LLM calls per chunk for HippoRAG OpenIE, GraphRAG standard indexing, and RAPTOR (not published in sources read).

## 10. Source index (primary sources fetched)

- Anthropic Contextual Retrieval: https://www.anthropic.com/engineering/contextual-retrieval
- LazyGraphRAG blog: https://www.microsoft.com/en-us/research/blog/lazygraphrag/
- GraphRAG paper: https://arxiv.org/abs/2404.16130 ; docs: https://microsoft.github.io/graphrag/ ; repo: https://github.com/microsoft/graphrag
- GraphRAG-Bench (When to use graphs in RAG): https://arxiv.org/abs/2506.05690 and https://arxiv.org/html/2506.05690v3
- RAG vs GraphRAG (Han et al.): https://arxiv.org/html/2502.11371v2
- LinearRAG: https://arxiv.org/html/2510.10114v4 ; https://github.com/DEEP-PolyU/LinearRAG
- HippoRAG: https://arxiv.org/abs/2405.14831 ; HippoRAG 2: https://arxiv.org/abs/2502.14802 ; https://github.com/OSU-NLP-Group/HippoRAG
- LightRAG: https://arxiv.org/abs/2410.05779 ; https://github.com/HKUDS/LightRAG
- RAPTOR: https://arxiv.org/abs/2401.18059 ; PathRAG: https://arxiv.org/pdf/2502.14902 ; KAG: https://github.com/OpenSPG/KAG ; GFM-RAG: https://github.com/RManLuo/gfm-rag
- nano-graphrag: https://github.com/gusye1234/nano-graphrag ; fast-graphrag: https://github.com/circlemind-ai/fast-graphrag
- Late chunking: https://arxiv.org/abs/2409.04701 ; chunking comparison: https://arxiv.org/abs/2504.19754 ; semantic chunking: https://arxiv.org/html/2410.13070v1 ; propositions: https://arxiv.org/abs/2312.06648 ; cAST: https://arxiv.org/abs/2506.15655
- BEIR: https://arxiv.org/abs/2104.08663 ; fusion: https://arxiv.org/abs/2210.11934 ; PLAID: https://arxiv.org/abs/2205.09707 ; ColBERTv2: https://arxiv.org/abs/2112.01488 ; ColPali: https://arxiv.org/abs/2407.01449 ; RankZephyr: https://arxiv.org/pdf/2312.02724
- HyDE: https://arxiv.org/abs/2212.10496 ; IRCoT: https://arxiv.org/abs/2212.10509 ; FLARE: https://arxiv.org/abs/2305.06983 ; Step-back: https://arxiv.org/abs/2310.06117 ; RAG-Fusion: https://arxiv.org/abs/2402.03367
- CRAG: https://arxiv.org/abs/2401.15884 ; Self-RAG: https://arxiv.org/abs/2310.11511 ; Adaptive-RAG: https://arxiv.org/abs/2403.14403 ; Search-R1: https://arxiv.org/abs/2503.09516 ; Self-Route: https://arxiv.org/abs/2407.16833
- CAG: https://arxiv.org/abs/2412.15605 ; Mem0: https://arxiv.org/abs/2504.19413 ; Zep/Graphiti: https://arxiv.org/abs/2501.13956 ; https://github.com/getzep/graphiti ; PageIndex: https://github.com/VectifyAI/PageIndex
- SQLite FTS5: https://sqlite.org/fts5.html ; BM25S: https://github.com/xhluca/bm25s
- License data: GitHub REST API (`api.github.com/repos/...`) and Hugging Face API (`huggingface.co/api/models/...`), queried 2026-11-14.
