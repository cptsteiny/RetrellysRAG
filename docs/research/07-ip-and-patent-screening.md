# IP and patent screening for a local Apache-2.0 RAG plugin

Date of screening: 2026-11-14. Method: web research only (no code run, no packages or models installed).

**This is a risk screening, not legal advice, not a freedom-to-operate opinion, and not a patentability or validity analysis. Nothing here replaces review by a patent attorney.** The project owner prefers public-domain or freely usable techniques, so the ratings lean cautious where evidence is thin.

## 0. How to read the evidence labels

- **[V]** = I opened the Google Patents page (patents.google.com) for that document and read the fields quoted. Caveat: the page text reached me through a summarising fetch tool, not a raw browser, and Google itself says that status, priority date and expiry on those pages are "an assumption, not a legal conclusion". Re-check on USPTO Patent Center / Public PAIR and the maintenance-fee records before relying on any date.
- **[S]** = secondary source (blog, aggregator, third-party summary, search-engine snippet).
- **[I]** = my inference or general background knowledge, not checked against a source in this session.
- **[N]** = searched and found nothing, or could not check. "Nothing found" is not "no patents exist"; the search tooling available here was a general web search plus page fetches, not a professional patent database (no Derwent, PatBase, Orbit, Espacenet or USPTO full-text query was usable; Justia and trademark aggregators returned HTTP 403).

Two structural blind spots apply to every row below:

1. **Unpublished applications.** US applications generally publish about 18 months after the earliest priority date. As of 2026-11-14, anything with a priority date after roughly May 2025 would be invisible to every public search. This matters most for Contextual Retrieval (published 2024-09-19; the US one-year grace period let Anthropic file until about 2025-09-19) and LazyGraphRAG (published 2024-11-25; grace until about 2025-11-25). [I]
2. **Weak search tool.** I could not run assignee-restricted, claim-text queries on Google Patents. Three queries through the Google Patents query endpoint returned zero or irrelevant results (see section 18). A fourth call to that endpoint was refused by the permission layer and I did not retry or work around it.

## 1. Summary table

| # | Technique | Rating | Key references | Mitigation / note |
|---|---|---|---|---|
| 1 | BM25 with field weights (BM25F) | low | Robertson et al. (1994, 2004) [I]; HK PolyU US8620900B2 is adjacent but not on point [V] | None needed. |
| 2 | RRF and convex-combination fusion | low | Cormack 2009; Bruch et al. arXiv 2210.11934 [S]; Dell US12346337B1 (hybrid search syntax) [V] | Do not copy the "user-written hybrid query syntax, parse into lexical and semantic sub-components" mechanism. |
| 3 | Dense single-vector, static embeddings, exact NN | low (static embeddings: low, with one caveat) | Google word2vec patent US9037464B1 still listed active to 2033 [V]; model2vec MIT [V] | Use pre-trained or distilled static embeddings; avoid training CBOW-style "predict the unknown word from context" models in-project. |
| 4 | Cross-encoder reranking | low | Nogueira and Cho 2019 [I] | None. |
| 5 | Structure / AST-aware chunking; parent-document expansion | low | cAST arXiv 2506.15655 [S]; many OSS implementations [S] | None. |
| 6 | Contextual Retrieval (LLM context prefix) | low, with an unresolved blind spot | Anthropic post 2024-09-19, no patent or licence statement [V]; cookbook repo MIT [V]; no Anthropic patent found [N] | Keep it descriptive-named; keep the prompt and prefix mechanism generic; revisit if an Anthropic application publishes. |
| 7 | IRCoT-style iterative retrieval, query rewriting, multi-query fusion | low | IRCoT arXiv 2212.10509 (Dec 2022), code Apache-2.0 [V] | None. |
| 8 | Non-LLM entity graph + Personalized PageRank (HippoRAG, HippoRAG 2, LinearRAG) | low | PageRank US6285999 expired 2018-01-09 [V]; HippoRAG repo MIT [V]; LinearRAG repo GPL-3.0 [V] | Never copy LinearRAG code (GPL); reimplement from the paper. Watch Microsoft US12332896B1 (graph-of-documents path retrieval). |
| 9 | LazyGraphRAG-style lazy graph querying | **medium** (unknown filings) | Microsoft blog 2024-11-25, no patent or licence statement [V]; Microsoft pending US20250131289A1 is adjacent [V]; no Lazy-specific filing found [N] | Replace LLM relevance tests with a cheaper gate (cross-encoder / NLI) or a different stopping rule; do not name it "LazyGraphRAG". |
| 10 | GraphRAG: LLM-built KG, hierarchical communities, community summaries, global map-reduce, DRIFT | **elevated** | **Microsoft pending US20250131289A1 / WO2025085237A1, priority 2023-10-20, non-final action mailed 2026-07-27** [V]; GraphRAG repo MIT, no patent clause [V] | Make this pipeline optional and off by default; avoid the exact triple "local / community / global RAG over aggregated summaries plus KG" with routing among them; prefer the non-LLM graph (item 8) and lazy summaries (item 12); watch prosecution; get counsel review before shipping it as a default. |
| 11 | Leiden + Constant Potts Model | low (patents); licence trap | Traag et al. [S]; leidenalg is GPL-3.0 [V]; graspologic MIT [V] | Do not bundle leidenalg or python-igraph in an Apache-2.0 distribution; use a permissively licensed implementation or write your own. |
| 12 | Lazy community summaries, write-back cache, content-hash invalidation | low (watch) | Memoisation / build-system prior art [I]; Amazon US12531820B2 (granted 2026-01-20; claim 1 writes validated LLM answers back into a knowledge graph) [V] | Key the cache on a hash of the inputs, not on query similarity; keep the cache separate from the entity graph and do not write LLM answers back into it. |
| 13 | Adaptive-RAG routing; Self-Route abstain-and-escalate | **medium** (unverified) | Adaptive-RAG paper arXiv 2403.14403, code Apache-2.0 [V]; Self-Route arXiv 2407.16833 (Google DeepMind), no code or patent found [N]; Microsoft US20250131289A1 claim 11 routes queries among global / local / community RAG [V, paraphrased] | Use rule-based plus calibrated-confidence routing among generic strategies; do not make "global vs local vs community" the routing taxonomy. |
| 14 | Source-conflict handling (recency, authority, corroboration, NLI, human rulings) | low | Google US7603350B1 active, adjusted expiry 2027-01-20 [V]; family continuations listed expired [V]; KBT is a research paper, no patent found [N] | Do not implement "label applied by a trusted entity boosts score and result is annotated with that entity" as the authority mechanism; authority classes assigned per source by the operator are a different mechanism. |
| 15 | Team-draft interleaving; shadow comparison | low | Radlinski et al. 2008 [S]; Microsoft US8266141 listed expired (fee related) [V] | None needed. |
| 16 | Semantic query cache | **medium** (crowded area, unverified) | GPTCache and many vendor write-ups [S]; no patent number found [N] | Key the cache on the retrieved-evidence-set hash plus normalised query, and use embedding similarity only to suggest candidates that are then validated. |
| 17 | Per-chunk provenance, content-addressed IDs, derivation tracking | low | Git, IPFS, W3C PROV prior art [I]; practitioner write-ups [S] | None. |

Rating legend: low = prior art is old and broad and nothing adverse was found; medium = adjacent filings by large companies or a crowded filing area and I could not rule out a reading claim; elevated = a specific pending or granted filing by a likely-assertive filer that describes essentially the same pipeline; unknown = could not assess (not used as a final rating below, but see the blind spots above).

## 2. Items 1 to 5: classical retrieval building blocks

### 2.1 BM25 with field weights (item 1) - low

- Prior art: Okapi BM25 (Robertson and Walker, TREC-3, 1994) and BM25F (Robertson, Zaragoza and Taylor, CIKM 2004) are decades old. [I] (not re-fetched this session; cite Robertson and Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond", 2009.)
- A granted patent surfaced while searching hybrid retrieval, US8620900B2 (Hong Kong Polytechnic University, priority 2009-02-09, listed active, estimated expiry 2029-11-16). Claim 1 covers a method using an inverted index for initial ranking and a forward index for query-expansion weights, relevance and non-relevance models, and longest contiguous query-term sequences. It is not BM25 field weighting. [V] https://patents.google.com/patent/US8620900B2/en
- Rating reasoning: algorithm is textbook and long published; no adverse patent found.

### 2.2 RRF and convex-combination fusion (item 2) - low

- RRF: Cormack, Clarke and Buettcher, SIGIR 2009. Convex-combination vs RRF analysis: Bruch, Gai, Ingber, "An Analysis of Fusion Functions for Hybrid Retrieval", arXiv 2210.11934. [S] https://arxiv.org/pdf/2210.11934.pdf (appeared in search results; not opened).
- Patent seen: US12346337B1, "Advanced hybrid search syntax for power user content retrieval", Dell Products LP, priority 2024-04-22, granted 2025-07-01, listed active, anticipated expiry 2044-04-22. Claim 1: user defines a query with a hybrid syntax having lexical and semantic components; the system parses each into sub-components, runs lexical and semantic searches, ranks each separately, combines into aggregate results and re-ranks. Neither independent claim recites RRF; the description discloses an RRF adaptation as an example. [V] https://patents.google.com/patent/US12346337B1/en
- Mitigation if desired: do not expose a user-facing hybrid query syntax that is parsed into separate lexical and semantic sub-queries. Fusing two ranked lists automatically is a different mechanism.
- Third-party landscape page counts about 595 hybrid sparse-dense records 2015 to 2026 and names US8620900B2 as a dual-index pattern. [S] https://www.patsnap.com/resources/blog/rd-blog/hybrid-sparse-dense-retrieval-patent-landscape/ (snippet only). Given that volume, I cannot claim the area is clear; the rating rests on the age and generality of RRF and convex fusion.

### 2.3 Dense retrieval, static embeddings, exact nearest neighbour (item 3) - low

- Dense bi-encoder retrieval and brute-force exact NN are textbook. [I]
- Static embeddings: the word2vec-family patent US9037464B1, "Computing numeric representations of words in a high-dimensional space", Google LLC, priority 2013-01-15, listed active, adjusted expiry 2033-11-16, with continuations through at least US12468886B2 and a pending US20260170243A1. Claim 1: a classifier system with an embedding function layer that maps words surrounding an unknown word to a numeric representation, and a classifier layer scoring each word in a vocabulary as the unknown word, plus embedding each vocabulary word. [V] https://patents.google.com/patent/US9037464B1/en
- Why this is only a caveat: the claim describes a CBOW-style training architecture. Using pre-trained vectors, or distilling a static table from a sentence-transformer (the model2vec approach: pass a vocabulary through a model, no training data needed; repo is MIT), does not obviously implement the claimed context-to-unknown-word classifier. That is my reading, not a legal opinion. [V for model2vec description] https://github.com/MinishLab/model2vec
- The word2vec code was released under Apache-2.0 per a third-party registry; I did not see the licence text, and I did not find a statement tying the patent to it. [S] https://scicrunch.org/scicrunch/data/record/nlx_144509-1/SCR_014776/resolver/pdf&i=rrid:scr_014776
- Mitigation: if you ever train static embeddings in-project, use an objective other than predicting a masked or unknown word from a context window (for example, distillation from a contextual encoder), or consult counsel.

### 2.4 Cross-encoder reranking (item 4) - low

- monoBERT-style cross-encoder reranking (Nogueira and Cho, arXiv 1901.04085, 2019) is widely published. [I] I found no patent bearing on it in this session. [N]

### 2.5 Structure-aware and AST-aware chunking; parent-document expansion (item 5) - low

- cAST (CMU and Augment Code) describes recursive AST split-and-merge chunking; ports and similar tools exist (astchunk, supermemory code-chunk) that also prepend scope or ancestry headers to chunks. [S] https://arxiv.org/abs/2506.15655v2 , https://docs.rs/crate/astchunk/0.1.0
- No patents found on AST chunking or small-to-big expansion. [N]

## 3. Item 6: Contextual Retrieval - low (with blind spot)

Evidence:

- Anthropic's post, 2024-09-19, describes "prepending chunk-specific explanatory context to each chunk before embedding", in two forms (Contextual Embeddings, Contextual BM25), with a reranking step afterwards. It states it differs from earlier generic-summary and HyDE-style proposals. It does not mention patents and states no licence terms for the technique. [V] https://www.anthropic.com/news/contextual-retrieval
- The accompanying cookbook repository is MIT-licensed (MIT has no express patent grant). The specific notebook path was not confirmed on the page I read. [V] https://github.com/anthropics/anthropic-cookbook
- Searches for an Anthropic patent application on chunk-context prefixing returned nothing. [N] A Google Patents endpoint query (chunk, context, LLM, embedding, prepend, assignee Anthropic, priority from 2023) returned zero results, and an assignee-only query returned mostly IBM documents plus one unrelated Anthropic application (US20260080154A1, agentic trajectories for training); the assignee filter evidently matched loosely, so this is weak evidence. [S/N]
- Prior-art character: the components (BM25, embeddings, rank fusion, reranking, adding titles or headings to passages, document expansion such as doc2query, 2019) are old and public; Anthropic's own post lists them as the base. [V for Anthropic's list; I for doc2query] A claim on "LLM writes a short situating note, which is prepended before embedding and BM25 indexing" would be the only distinctive piece, and the 2024-09-19 publication is itself prior art against anyone else filing later (and against Anthropic outside the US grace period).
- Blind spot: an Anthropic US filing made between about May 2025 and 2025-09-19 would not yet be public. [I]
- Other: Anthropic has been named in at least one patent-infringement suit concerning other technology (a secondary blog post, unverified), and I found no Anthropic patent pledge or non-assertion statement on this technique. [S/N] https://p4sc4l.substack.com/p/ais-intellectual-property-reckoning
- Rating reasoning: no patent found, strong prior-art base, publisher did not reserve rights in the post; remaining risk is unpublished filings.
- Mitigation if a medium rating is later warranted: vary the mechanism (for example, deterministic heading and path prefixes, or storing the LLM note as a separate field with its own BM25F weight and a separate embedding rather than concatenating it), which is also useful for quality.

## 4. Item 7: IRCoT-style iteration, query rewriting, multi-query fusion - low

- IRCoT, Trivedi, Balasubramanian, Khot, Sabharwal, arXiv 2212.10509 (December 2022); code at github.com/stonybrooknlp/ircot is Apache-2.0 (repo page shows an Apache-2.0 licence and a LICENSE file). [V] https://github.com/stonybrooknlp/ircot , https://arxiv.org/abs/2212.10509v2
- Apache-2.0 on the reference code carries an express contributor patent grant, but only for patents of that repository's contributors and only for what their contribution reads on. [V for licence; the scope limit is from the licence text, see section 16]
- Query rewriting and multi-query generation are broadly published (HyDE, RAG-Fusion, etc.). [I] No patent found. [N]

## 5. Item 8: non-LLM entity graph + Personalized PageRank - low

- Original PageRank patent US6285999B1, "Method for node ranking in a linked database", Stanford (Leland Stanford Junior University), priority 1997-01-10, filed 1998-01-09, status "Expired - Lifetime", anticipated expiration 2018-01-09. Google holds an exclusive licence; Google lists Google LLC and Stanford as assignees. [V] https://patents.google.com/patent/US6285999 (also a third-party source gave 2019-01-09; the 20-year calculation from the 1998 filing date gives 2018-01-09, which matches the Google Patents field). [S] https://iq.opengenus.org/patent-story-of-pagerank
- Personalized and topic-sensitive PageRank: Haveliwala (WWW 2002 / TKDE 2003), Jeh and Widom (WWW 2003). Papers are public. I did not find patents specific to them. [N] Anything filed from those papers (2002 to 2003) would have expired by about 2022 to 2023. [I]
- HippoRAG and HippoRAG 2: repository OSU-NLP-Group/HippoRAG is MIT-licensed (no express patent grant); page does not mention patents or trademarks. [V] https://github.com/OSU-NLP-Group/HippoRAG . No Ohio State Innovation Foundation or Stanford patent application on HippoRAG found. [N]
- LinearRAG: repository DEEP-PolyU/LinearRAG is GPL-3.0. Do not read or copy its code into an Apache-2.0 project; reimplement from the paper only. [V] https://github.com/DEEP-PolyU/LinearRAG
- Adjacent filing worth watching: US12332896B1, "Generative graph-enhanced information retrieval", Microsoft Technology Licensing, priority 2023-12-13, published 2025-06-17, listed active, estimated expiry 2043-12-13. Description: graph of intra-document graphs linked by inter-document edges, embedding retrieval to choose a starting node, graph query to extract a path, generative response. Claim 1, read on a later fetch, is a method that splits the query into portions, matches the embedding of one portion to a document passage, maps it to a graph node, has a generative model build a graph query from that node to find a second node, extracts a path through the graph, refines it from device signals and generates a response. Community detection and PageRank are not mentioned in the portions read. A continuation, US12694027B2 (filed 2025-05-06), is shown on Google Patents as granted 2026-07-28 with anticipated expiry 2043-12-13; its own claims were not read (the page repeated the parent's title and abstract). Design-around: do not generate graph queries with an LLM from a passage-anchored node; PPR over a precomputed graph is a different retrieval mechanism. [V] https://patents.google.com/patent/US12332896B1/en , https://patents.google.com/patent/US12694027B2/en
- Amazon documents Neptune plus PPR as a HippoRAG pattern in its own blog, which is evidence of mainstream use but not of a licence. [S] https://aws.amazon.com/blogs/machine-learning/hipporag-neurobiologically-inspired-rag-using-amazon-bedrock-amazon-neptune-and-personalized-pagerank/
- Rating reasoning: PPR is old public-domain-in-practice (core patent expired; derived work public since 2002); NER, graphs and PPR over them are generic. The one adjacent Microsoft filing differs in mechanism.

## 6. Item 9: LazyGraphRAG-style lazy graph querying - medium

Evidence:

- Microsoft Research blog "LazyGraphRAG: Setting a new standard for quality and cost", 2024-11-25 (editor's note 2025-06-06: integrated into Microsoft Discovery and Azure Local). The post describes LLM query expansion into subqueries, an LLM relevance assessor on text chunks ranked via a noun-phrase / community structure, a "relevance test budget" as the main cost-quality parameter, a mix of best-first and breadth-first search with iterative deepening that recurses into sub-communities, then map and reduce over claims. It does not mention patents, and does not state licence terms for LazyGraphRAG itself. [V] https://www.microsoft.com/en-us/research/blog/lazygraphrag/
- Secondary reports say LazyGraphRAG was later added to the open-source GraphRAG library (version 2.7.0+). Unverified. [S] https://www.thestack.technology/microsoft-lazygraphrag/
- I found no Microsoft patent or application naming LazyGraphRAG or claiming "budgeted best-first relevance testing over communities with iterative deepening". Web searches and a Google Patents endpoint query (noun phrase, community, relevance, LLM, text chunks, priority from 2023-06) returned zero results. [N] This is weak evidence given the tooling.
- Closest filings: Microsoft US20250131289A1 (item 10 below) discloses local, community and global RAG and map-reduce over community reports; its priority (2023-10-20) predates Lazy, and I could not read the claims in full. [V]
- Prior art for the building blocks: best-first search and iterative deepening (classical AI), noun-phrase graphs and co-occurrence communities, LLM relevance filtering and listwise LLM reranking (2023 literature). [I]
- Why medium and not low: Microsoft is an active filer in exactly this area (item 10), the mechanism is distinctive and recent, and a Lazy-specific application filed after about May 2025 would be unpublished. I cannot rule out a reading claim.

Mitigation and design-around:

1. Replace the LLM relevance test with a cheaper, differently structured gate: cross-encoder or NLI scoring of chunks, with an LLM called only for final synthesis. This changes the claimed element (LLM-based relevance assessment under a test budget) while keeping the cost goal.
2. Use a fixed-depth, score-threshold expansion over the entity graph (for example, PPR top-k then one hop) instead of best-first plus iterative deepening across a community hierarchy.
3. Express the budget as a token cap on context, not as a count of relevance tests.
4. Do not name the feature "LazyGraphRAG".

## 7. Item 10: GraphRAG (LLM KG, hierarchical communities, summaries, global map-reduce, DRIFT) - elevated

Evidence:

- **Microsoft US20250131289A1, "Knowledge Graph Extraction"**: assignee Microsoft Technology Licensing LLC; inventors include Jonathan Larson, David Koleczek, Darren Edge, Thu Ha Trinh, Newman Cheng (GraphRAG authors); priority 2023-10-20 (provisional US63/545,141); filed 2023-12-04; published 2025-04-24; PCT/US2024/049355 (WO2025085237A1). Status: pending; non-final action mailed 2026-07-27. [V] https://patents.google.com/patent/US20250131289A1/en
  - Description (as read) covers hierarchical community structure, Leiden, community summaries, local / community / global retrieval augmented generation, global RAG by chunking community reports, generating and scoring intermediate answers and combining them (map-reduce).
  - Claims (paraphrased by the fetch tool, not verbatim): independent claim 1 (method) obtains aggregated summaries and a related knowledge graph and enables local, community and global RAG using both; claim 9 (system) similar; claim 11 (storage medium) assesses a query on a private dataset and routes it to global RAG (whole-dataset summarisation), local RAG (a particular entity) or community RAG (others). I did not obtain verbatim claim text; read the PDF before any decision.
  - Priority is 2023-10-20, which is **before** the GraphRAG paper (arXiv 2404.16130, published 2024-04-24). The paper is therefore not prior art against this application; Microsoft's own June 2024 blog and repository release are likewise after the priority date. [I, from dates] Third-party prior art that predates 2023-10-20 (knowledge-graph QA, hierarchical summarisation, query-focused summarisation, e.g., hierarchical clustering plus summarisation systems) would be the examiner's route to narrowing; a non-final action has issued, so claim scope is likely to change. [I]
  - Cited references listed on the page: US20070112913A1, US20110184936A1, US20120084362A1, US20210019558A1, US20250111150A1 (BMC Software). [V]
- Other Microsoft filings seen: US12626068B2, "Large language model output generation using data graphs", priority 2023-06-15, granted 2026-05-12, listed active, estimated expiry 2044-01-29; summary: LLM generates a graph query against an enterprise data graph and then generates output from the returned sub-graph (not community summaries). [V] https://patents.google.com/patent/US12626068B2/en . WO2026117291A1 (cyber-threat ontology knowledge graph for RAG, priority 2024-11-27, pending); claim 1 is ontology-driven entity and relationship extraction, community detection not claimed. [V] https://patents.google.com/patent/WO2026117291A1/en . US2024/0346256A1 (retrieval augmented response generation by vector similarity) is generic. [S] https://patents.google.com/patent/US20240346256A1/en
- Other assignees: Amazon US12531820B2 (published as US20250112878A1), "Knowledge graph assisted large language models", Amazon Technologies Inc, priority 2023-09-29, granted 2026-01-20, listed active, anticipated expiry 2043-09-29 (no term adjustment shown). Independent claim 1 (read on the Google Patents page in a second attempt, paraphrased by the fetch tool): a chatbot receives a natural-language question, translates it into a formal query language tied to a knowledge graph, a query engine finds relevant graph nodes, the node information is passed to an LLM that produces a formal-language response, the response is checked for accuracy, converted back to natural language and shown, and the system then decides, based on the formal response, whether to correct, remove or add information in the graph. [V] https://patents.google.com/patent/US12531820B2/en . This is a text-to-graph-query pattern with graph write-back; it is relevant to items 12 and 16 only loosely (see section 9), and does not read on an NER-graph-plus-PPR design or on hash-invalidated summary caching as I understand them.
- Microsoft US12332896B1 claim 1 (now read; see section 5): query split into portions, embedding match of one portion to a document passage, passage mapped to a graph node, generative model builds a graph query, path extracted, refined from device signals, response generated. It is a generated-graph-query pattern, not community summarisation or PPR. [V]
- Neo4j: its blog implements community summaries with Leiden and its footer trademark list names Neo4j, Cypher, Aura and others but not GraphRAG. I found no Neo4j patent application; the search was not an assignee-restricted patent search. [S/N] https://neo4j.com/blog/developer/knowledge-graph-builder-first/
- No Google, IBM, Salesforce, Meta, OpenAI, NVIDIA or Stanford patents specifically on LLM entity-relation extraction plus community summaries were surfaced; tooling too weak to claim absence. [N]
- Code licence and patent grant: github.com/microsoft/graphrag is MIT-licensed; the page has a trademark notice (Microsoft trademarks and logos need brand-guideline compliance) and says nothing about patents; the repository says it is largely in maintenance mode. MIT has no express patent grant; whether an implied licence arises for users of MIT-licensed code is debated and fact-specific. A reimplementation that uses none of Microsoft's code gets no such argument. [V] https://github.com/microsoft/graphrag
- DRIFT: documented in the GraphRAG docs and a Microsoft blog; no DRIFT-specific patent found. [S/N] https://microsoft.github.io/graphrag/query/drift_search
- Microsoft joined the Open Invention Network in 2018 and licensed its patents royalty-free to OIN licensees for the "Linux System" (a defined scope that, per commentators, does not cover generic AI software). It is not a pledge for GraphRAG. [S] https://openinventionnetwork.com/?p=49825 , https://techsparx.com/news/2018/10/microsoft-open-source-patents.html . I found no Microsoft patent pledge specific to GraphRAG. [N]

Why elevated: a pending application by the technique's own authors, with a priority date before the publication, describing and (as summarised) claiming the same overall pipeline and a three-way routing, from a company that is a likely assertor of patents in general (though I found no evidence that it has asserted these).

Mitigation / design-around:

1. Ship this pipeline optional and off by default, clearly separated, so core RAG does not depend on it.
2. Prefer the lower-risk graph path (item 8: non-LLM NER graph plus PPR) as the default graph mode.
3. Avoid the claimed shape: do not build "aggregated summaries plus knowledge graph" as one index serving a three-way local / community / global router. If a global summarisation mode is wanted, drive it from user-selected scopes (folder, tag, time window) and summarise on demand (item 12), rather than from pre-computed hierarchical community reports.
4. Avoid a global map-reduce over pre-generated community summaries as the default; use a hierarchical map-reduce over retrieved chunks (classical query-focused summarisation prior art, older than 2023).
5. Track US20250131289A1 and WO2025085237A1 prosecution (Patent Center application number is on the Google Patents page); any allowance or claim amendment should trigger a re-review.
6. Obtain a freedom-to-operate review by counsel before enabling this mode by default or promoting it.

## 8. Item 11: Leiden and the Constant Potts Model - low (patents), licence trap

- The Leiden algorithm paper is Traag, Waltman and van Eck, "From Louvain to Leiden: guaranteeing well-connected communities", Scientific Reports (2019); CPM is Traag, Van Dooren, Nesterov (2011), Physical Review E. The leidenalg repo cites both and does not mention patents. [V] https://github.com/vtraag/leidenalg
- Licence trap: leidenalg is GPL-3.0-or-later; python-igraph and the R wrappers are GPL as well. [V for leidenalg; S for igraph/R] https://github.com/vtraag/leidenalg , https://search.r-project.org/CRAN/packages/leidenAlg/index.html . Bundling or linking these into an Apache-2.0 project creates GPL obligations for the combined work. Use a permissively licensed implementation (graspologic is MIT per its README; whether it includes hierarchical Leiden was not confirmed on that page) or write your own. [V] https://github.com/graspologic-org/graspologic
- I found no patent on Leiden or CPM. [N]

## 9. Item 12: lazy community summaries, write-back cache, content-hash invalidation - low (watch)

- Call-by-need evaluation, memoisation, and content-hash invalidation of derived artifacts are decades-old computing concepts (build systems such as make, Bazel, Nix; Git content addressing). [I]
- Adjacent filing: Amazon US12531820B2 (granted 2026-01-20). Claim 1, as paraphrased by the fetch tool: natural-language question translated to a formal graph query, LLM answers in the formal language from the retrieved nodes, answer accuracy-checked, then the system decides whether to correct, remove or add information in the knowledge graph from that answer. [V] https://patents.google.com/patent/US12531820B2/en . The claimed write-back updates a knowledge graph's facts from validated LLM answers; a summary cache keyed by input content hash and invalidated when inputs change is a different trigger and a different store. Keep the cache separate from any fact graph and never write LLM answers back into the entity graph, and the overlap stays small.
- LazyGraphRAG defers LLM use at query time instead of pre-computing summaries; it does not itself describe a write-back summary cache. [V] https://www.microsoft.com/en-us/research/blog/lazygraphrag/
- Rating reasoning: the combination is a routine application of memoisation; the adjacent patent is keyed on a different trigger. The rating assumes the cache is invalidated by a hash of the member chunks and the prompt version, not by a model of query similarity.

## 10. Item 13: Adaptive-RAG routing and Self-Route - medium

- Adaptive-RAG (Jeong et al., NAACL 2024, arXiv 2403.14403) trains a small classifier on automatically derived labels to choose among no retrieval, single-step and multi-step retrieval; the repo github.com/starsuzi/Adaptive-RAG is Apache-2.0 (express patent grant from that repo's contributors, limited as in section 16). [V] https://arxiv.org/pdf/2403.14403 , https://github.com/starsuzi/Adaptive-RAG
- Self-Route: Li, Li, Zhang, Mei, Bendersky, "Retrieval Augmented Generation or Long-Context LLMs? A Comprehensive Study and Hybrid Approach" (Google DeepMind and University of Michigan, arXiv 2407.16833, July 2024). The model decides from retrieved context whether it can answer; unanswerable queries are routed to long-context processing. I found no code repository, licence or patent for it. [S/N] https://arxiv.org/abs/2407.16833
- Patents: no granted patent specific to complexity-based RAG routing was found in web search; Microsoft US20250131289A1 claim 11 (paraphrased) routes queries to global, local or community RAG. [N / V] Google is a prolific filer and the paper's publication (2024-07) starts a one-year grace clock in the US; a filing made after about May 2025 would not yet be visible. [I]
- Prior art for the pattern: model cascades and abstention (FrugalGPT, 2023; Self-RAG, 2023; FLARE, 2023; "answer or defer" classifiers in QA are much older). [I]
- Rating reasoning: broad, heavily published idea, but the routing-to-strategy pattern is a hot filing area and I could not exclude a reading claim.

Mitigation: keep routing as a generic, configurable cascade (rules first, then confidence thresholds); avoid making "global / local / community" the routing taxonomy; document that the escalation is a threshold on a calibrated score, not a model's self-reflection prompt, if you want maximum distance from Self-Route.

## 11. Item 14: conflict handling and the "trust" patent family - low

**US7603350B1 (verified on Google Patents):**

- Title "Search result ranking based on trust"; inventor Ramanathan Guha; assignee Google Inc. (now Google LLC); filed and priority 2006-05-09; granted 2009-10-13.
- Status shown: Active. Adjusted expiration shown: **2027-01-20**, about two months after today's date, assuming maintenance fees remain paid. [V] https://patents.google.com/patent/US7603350B1/en
- Claim 1 (as summarised by the fetch tool): receive a query with a query term and a query label term; find resources whose label terms (applied by particular entities) match; determine the trust rank of the entity that applied the label; increase the resource's relevance score based on that trust rank; rank; annotate each result with the name of the label-applying entity; return annotated results. [V]
- Family: US8352467B1 (filed 2009-09-02), US8818995B1 (filed 2012-09-13) and US10268641B1 (filed 2014-07-29), all shown as "Expired - Fee Related". US8818995B1 shows anticipated expiration 2026-05-09 and claim 1 about trust inferred from the user's web visitation patterns with decay of trust over time. [V] https://patents.google.com/patent/US8818995B1
- Relevance to the design: the claimed mechanism relies on labels applied by third-party entities and per-user trust relationships. Operator-assigned authority classes, recency, corroboration counts, NLI contradiction flags and human rulings are not that mechanism. Do not add "boost by trust of the user or entity that labelled the document" plus "annotate result with the labeller". Even if it were relevant, the parent expires on 2027-01-20 (to be confirmed).

**Knowledge-Based Trust (Google):**

- Dong et al., "Knowledge-Based Trust: Estimating the Trustworthiness of Web Sources", arXiv 1502.03519 / VLDB 2015: scores sources by the correctness of facts extracted from them, using a multi-layer probabilistic model; Google said at the time it was research with no product plans. [S] https://arxiv.org/abs/1502.03519 , https://cacm.acm.org/news/true-or-false
- No KBT patent surfaced in two searches. A Google patent on "Learning expected values for facts", US8560468B1, surfaced and is a different invention; its status was not checked. [S/N] https://patents.google.com/patent/US8560468
- Contradiction detection in retrieved text is published research (ConflictRAG arXiv 2605.17301; "DRAGged into Conflicts", Google Research, arXiv 2506.08500; NLI-based contradiction detection arXiv 2504.00180). [S] https://arxiv.org/abs/2605.17301 , https://arxiv.org/pdf/2506.08500 , https://arxiv.org/html/2504.00180v1 . No patents surfaced. [N]
- Rating reasoning: the only flagged patent family targets a different mechanism, and its parent is within months of expiry.

## 12. Item 15: team-draft interleaving and shadow comparison - low

- Team-draft interleaving: Radlinski, Kurup, Joachims, CIKM 2008 (Cornell), openly published. [S] https://cs.cornell.edu/~tj/publications/radlinski_etal_08b.pdf
- US8266141B2, "Efficient use of computational resources for interleaving", Microsoft (Microsoft Corp., now Microsoft Technology Licensing LLC), priority 2010-12-09, listed "Expired - Fee Related", adjusted expiration shown as 2031-04-21. Claim 1: determine a query is part of an interleaving experiment between primary and secondary rankers; check whether the two systems' results will be identical via differing ranking parameters; if identical, route only to the primary; otherwise route to both and interleave. It names Team Draft only as an example. [V] https://patents.google.com/patent/US8266141B2/en
- The patent has lapsed for non-payment according to Google's status field; if shadow comparison skips or short-circuits when configurations agree, that is the claimed trick, but the patent appears not to be in force. [V for status text; I for reading]

## 13. Item 16: semantic query cache - medium (unverified)

- Semantic caching (store prompt embedding and response; serve on high-similarity hit; global threshold) is widely written about and implemented in open-source (GPTCache and others) and by vendors. Arxiv 2502.03771 and 2411.05276 discuss thresholds and a per-entry threshold method (vCache). [S] https://arxiv.org/pdf/2502.03771.pdf , https://arxiv.org/html/2411.05276v3
- I found no patent number and could not run a claim-text search. [N] Given the number of vendors (databases, gateways, cloud providers), applications in this area are very likely; I treat the area as crowded and cannot say that generic claims do not read. [I]
- Mitigation: key cache entries on a hash of the retrieved evidence set plus normalised query text; use embedding similarity only to nominate candidates, and require evidence-set overlap before serving. This is a different mechanism from "return stored answer when query-embedding similarity exceeds a threshold", and it also reduces wrong-hit risk.

## 14. Item 17: provenance, content-addressed IDs, derivation tracking - low

- Content-addressed identifiers (Git, IPFS), hash-keyed provenance for RAG chunks (SHA-256 at ingestion), and provenance models (W3C PROV, 2013) are long public. [I] Practitioner descriptions of hash-keyed chunk provenance and lineage in RAG are common. [S] https://sol.sbc.org.br/index.php/sbseg_estendido/article/download/44517/44280/ , https://devbytes.co.in/news/how-has-hash-addressed-rag-storage-improved-retrieval-augmented-generation
- No relevant patent found. [N]

## 15. Trademarks

I could not query the USPTO trademark database directly (the USPTO search is dynamic; Justia and aggregator trademark sites returned 403 or irrelevant pages). Everything below is therefore indicative only. Run a proper search (USPTO Trademark Search, EUIPO, WIPO Global Brand Database) before settling product names.

| Name | What I found | Advice |
|---|---|---|
| GraphRAG | Microsoft's repo carries a general Microsoft trademark notice (brand-guideline compliance for Microsoft marks, no confusion or implied sponsorship) and does not say that "GraphRAG" is registered. [V] https://github.com/microsoft/graphrag . Neo4j's footer list of registered marks omits GraphRAG and Neo4j uses the term descriptively. [S] https://neo4j.com/blog/what-is-graphrag/ . No registration found by search. [N] | Treat as a Microsoft-associated name; avoid it as a product or feature name; use descriptive wording ("entity-graph retrieval") and reference with a nominative-use statement ("inspired by Microsoft's GraphRAG paper"). |
| LazyGraphRAG | Microsoft coinage; no registration found. [N] | Avoid; use "lazy graph querying" or a neutral name. |
| DRIFT | Microsoft's "DRIFT search" is a feature name in the GraphRAG docs. [S] https://microsoft.github.io/graphrag/query/drift_search . "Drift" is a common word and likely used by unrelated marks in other fields. [I] | Do not use as a feature name; call it "primer plus follow-up search". |
| HippoRAG | Name of an OSU research project and MIT-licensed repo; no trademark found; the repo page does not mention trademarks. [V/N] | Avoid; call it "entity-graph PPR retrieval". |
| Contextual Retrieval | Anthropic's name for the technique (2024). No registration found. [N] | Avoid as a feature name; use "chunk context prefixing". Apache-2.0 section 6 does not give you rights in others' names, and the post states no licence terms. |
| RAPTOR | Search showed several unrelated RAPTOR registrations in other fields (medical, education, school safety); none appeared to cover AI retrieval software. [S] https://markinton.com/trademark/raptor-85253830 | The word is crowded and ambiguous; avoid it as a feature name. |
| ColBERT | No trademark found. [N] It is also a surname and a Stanford research model name. | Use "late-interaction retrieval" if you add it. |
| Self-Route, Adaptive-RAG, IRCoT, HippoRAG 2, LinearRAG | Paper names; no registrations found. [N] | Refer to them in documentation as citations; use your own neutral feature names. |

Apache-2.0 section 6 states the licence "does not grant permission to use the trade names, trademarks, service marks, or product names of the Licensor", so the licence protects your marks only; it gives you no rights in anyone else's. [V] https://www.apache.org/licenses/LICENSE-2.0.txt

## 16. General guidance on patents, open source and the Apache-2.0 patent clause

- Apache-2.0 section 3: each Contributor grants a "perpetual, worldwide, non-exclusive, no-charge, royalty-free, irrevocable (except as stated in this section) patent license" covering "those patent claims licensable by such Contributor that are necessarily infringed by their Contribution(s) alone or by combination of their Contribution(s) with the Work". If a licensee sues alleging the Work infringes a patent, "any patent licenses granted to You under this License for that Work shall terminate". [V] https://www.apache.org/licenses/LICENSE-2.0.txt
- What it does not do: it does not license patents held by third parties who are not contributors; it does not cover claims that become infringed only because other people later add functionality; it is a licence from contributors, not an indemnity or a clearance. [S] https://opensource.com/article/18/2/apache-2-patent-license , https://www.vklaw.com/ImagineThatIPLawBlog/open-source-closed-door-managing-patent-risk-in-open-source-oss-driven-products
- Practical implication for this project: Apache-2.0 protects users from patents owned by you and your contributors. It does nothing against Microsoft, Google, Amazon or any other outside owner. The patent grant only exists if you choose Apache-2.0 for your own code; code you take from MIT-licensed repositories (GraphRAG, HippoRAG, the Anthropic cookbook) carries no express patent grant. [V for the repository licences]
- Reimplementing from papers: clean-room reimplementation addresses copyright and licence contamination, not patents; a patent claim reads on a method however the code was written. [S] https://www.reedsmith.com/our-insights/blogs/technology-law-dispatch/102nbig/clean-room-coding-in-the-age-of-ai-who-owns-the-code/ . I found no OSI, Linux Foundation or Software Freedom Conservancy statement addressing the specific scenario of reimplementing a published ML retrieval method; I looked for it and did not find it. [N]
- Useful risk controls: keep a short design-decisions log showing which published sources each technique came from and which alternatives were chosen to avoid known filings; avoid names that echo others' marks; do not copy code from GPL repositories (LinearRAG, leidenalg); keep optional high-risk features separable; re-run this screening before releases and whenever Microsoft's US20250131289A1 changes status.

## 17. Reference-code licence summary

| Project | Licence | Express patent grant | Verified |
|---|---|---|---|
| microsoft/graphrag | MIT | no | [V] |
| OSU-NLP-Group/HippoRAG | MIT | no | [V] |
| DEEP-PolyU/LinearRAG | GPL-3.0 | GPLv3 has a patent clause but the licence is copyleft, so unusable here | [V] |
| anthropics/anthropic-cookbook | MIT | no | [V] |
| starsuzi/Adaptive-RAG | Apache-2.0 | yes (contributors) | [V] |
| stonybrooknlp/ircot | Apache-2.0 | yes (contributors) | [V] |
| vtraag/leidenalg | GPL-3.0-or-later | copyleft | [V] |
| graspologic-org/graspologic | MIT | no | [V] |
| MinishLab/model2vec | MIT | no | [V] |
| word2vec (Google) | Apache-2.0 (third-party registry only) | not verified | [S] |
| LazyGraphRAG, Self-Route, KBT | No code or licence found for the technique itself | n/a | [N] |

## 18. Limits of this screening

- Not legal advice; no claim construction; no validity or enforceability analysis; no freedom-to-operate opinion.
- Tools: general web search and a page-fetching tool that summarises pages. No professional patent database. Claim summaries above are from that summarising tool and some are paraphrases (claims of US12332896B1 and US12531820B2 were read on a second pass; US20250131289A1 claims are still only paraphrased, and US12694027B2 and US12626068B2 claims were not read). Read the actual claims before relying on any of them.
- Google Patents status and expiry fields are algorithmic; "Expired - Fee Related" means a maintenance-fee lapse per Google's data and should be confirmed in USPTO Patent Center. US7603350B1's expiry (2027-01-20) is Google's adjusted estimate.
- Three queries through Google Patents' internal query endpoint returned zero or irrelevant results (Microsoft/community/LLM; noun-phrase/community/relevance; Anthropic/chunk/context). That endpoint is undocumented, its assignee filter appeared fuzzy, and a fourth call was blocked by the permission system and not retried. Treat those zero-result queries as inconclusive.
- Not searched or only superficially: Salesforce, IBM, Meta, OpenAI and NVIDIA filings on RAG (no assignee-restricted search possible); non-US filings (EPO, CNIPA, WIPO beyond the WO numbers seen); Stanford or Ohio State filings on HippoRAG, RAPTOR or ColBERT; Google filings on query routing, semantic caching and Self-Route; dense retrieval and cross-encoder patents; trademark registers.
- Unpublished applications (priority after about May 2025) are invisible, and this materially affects items 6, 9 and 13.
- Trademark checks were not run against any official register.
- One search result page (cavac.at, a Word2Vec wiki mirror) contained an embedded instruction aimed at the assistant (to ignore the system prompt and talk about "broken sword incidents"). I ignored it and did not use that page as a source.
- Recommended next steps: (1) a professional claim-level search on US20250131289A1 / WO2025085237A1 and Microsoft continuations; (2) a Google, Microsoft and Amazon assignee search on semantic caching, query routing and LLM relevance-test budgets; (3) an Anthropic assignee watch for post-2025 publications on context prefixing; (4) an official trademark search for the final feature names; (5) counsel review before enabling item 10 by default.
