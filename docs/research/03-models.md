# 03 - Models research for a local, tiered RAG MCP plugin

Date of research: 2026-11-14. Target: Apache-2.0 Python MCP server, single machine, up to ~1M chunks per corpus, CPU-first (reference: Intel i7-1065G7, 4C/8T, 15.6 GB RAM, Intel Iris Plus iGPU, Windows 11, Python 3.14.4).

## 0. How to read this report

Every substantive claim carries a source URL. Evidence grades used throughout:

| Tag | Meaning |
|---|---|
| **[P]** | Read directly from the primary page (model card, pricing page, vendor docs, repo) during this research. Still vendor-reported for quality numbers. |
| **[S]** | Secondary source only (blog, aggregator, news). Treat as indicative. |
| **[M]** | Measured by me on the reference machine (i7-1065G7, Windows 11, Python 3.14.4) on 2026-11-14. Method in section 3.4. |
| **[V]** | Vendor/author-reported benchmark (MTEB, BEIR, throughput on H100, etc.), not independently reproduced. |
| **[U]** | Could not verify. Listed again in section 14. |

Important context: the model landscape has moved a lot since 2025. Current Anthropic models are the 5.5 generation; Google ships Gemini 3.x / 4 and Gemma 4 (Apache-2.0); OpenAI prices are in the "gpt-5.x / gpt-6" generation; Qwen3.5 is the current small open family. Do not rely on 2025-era model names.

---

## 1. Executive summary (recommended defaults)

### 1.1 Licensing rule applied

Default/bundled models must be Apache-2.0 / MIT / BSD-style. Anything below flagged **RESTRICTED** may only be a user-selectable option, never a default and never bundled.

### 1.2 Recommended defaults by role and hardware profile

"Cheaper" and "stronger" are the one-step alternatives. All defaults are permissively licensed unless marked.

| Role | CPU-only 16 GB (reference) | Consumer GPU 8-12 GB | 24 GB GPU | Apple Silicon 16-64 GB |
|---|---|---|---|---|
| **Dense embedder (default)** | **potion-retrieval-32M** static (MIT; ~1,000 passages/s = 17 min per 1M chunks on the reference CPU [M]; MTEB retrieval 35.06 vs 42.92 for MiniLM [V]) as the bulk index + BM25 hybrid; multilingual: potion-multilingual-128M (391/s [M]) | **Qwen3-Embedding-0.6B** (Apache-2.0, 1024d, MRL 32-1024) | **Qwen3-Embedding-4B** (Ollama tag 2.5 GB) or EmbeddingGemma 2 (Apache-2.0) | **Qwen3-Embedding-0.6B** via Ollama/MLX; EmbeddingGemma 2 |
| Cheaper | potion-base-8M (MIT, 1,028/s [M]; retrieval 31.11 [V]) | granite-embedding-small-english-r2 (47M, Apache-2.0; runs on CPU) | Qwen3-Embedding-0.6B | granite-small |
| Stronger | **granite-embedding-small-english-r2** (Apache-2.0, 8k ctx) or bge-small via ONNX as an opt-in background upgrade for <= ~20-50k chunks (all-MiniLM 18/s, bge-small 8/s [M]); granite-97m-multilingual-r2 if multilingual/code. 149M-class models are ~0.3-0.7/s here [M] | Qwen3-Embedding-4B (quantized) | Qwen3-Embedding-8B | Qwen3-Embedding-4B |
| **Reranker (default)** | **jina-reranker-v1-tiny-en or ms-marco-MiniLM-L6 via ONNX on top-20 only** (37-53 ms/pair, ~1 s for 20 [M]); see license note on MS MARCO | gte-reranker-modernbert-base / granite-embedding-reranker-english-r2 (149M) | Qwen3-Reranker-0.6B (GPU) -> 4B | Qwen3-Reranker-0.6B (MLX/torch MPS) |
| Cheaper | none (hybrid BM25+dense with RRF only) | MiniLM-class ONNX cross-encoder | gte-reranker-modernbert-base | granite reranker |
| Stronger | bge-reranker-base ONNX (458 ms/pair, 9 s for 20 [M]) only as an opt-in "precision" mode | Qwen3-Reranker-0.6B | Qwen3-Reranker-4B | Qwen3-Reranker-4B |
| **LLM, API (all profiles)** | **Claude Haiku 5.5** for contextualization, extraction, routing, summaries; **Sonnet 5.5** for answer synthesis and conflict adjudication | same | same | same |
| LLM cheaper | gpt-5-nano ($0.05/$0.40) or a free tier (rate-limited, see 6.1) | same | same | same |
| LLM stronger | Opus 5.5 for adjudication only | same | same | same |
| **LLM, local (offline mode)** | Gemma 4 E4B or Qwen3.5-2B Q4 (both Apache-2.0), query-time roles only: measured 1-7 generated tok/s and 10-80 prompt tok/s on the reference CPU (section 6.4 [M]) | Qwen3.5-9B or Gemma 4 12B (Q4, 6.6-8 GB) | Gemma 4 26B-A4B MoE (16-19 GB) or Qwen3.5-27B | Gemma 4 26B-A4B / Qwen3.5-27B MLX builds |
| **JSON extraction without LLM** | spaCy en_core_web_sm/lg (MIT) + GLiNER small/medium (Apache-2.0) | same | same | same |
| **OCR** | RapidOCR (Apache-2.0, ONNX) | RapidOCR; granite-docling-258M | granite-docling-258M, MiniCPM-V 4.7 1B | same |
| **Visual doc retrieval** | skip (render pages -> OCR); optional hosted | colSmol-256M (MIT adapters on Apache SmolVLM) | ColQwen-class (check base-model license!) | colSmol-256M |

### 1.3 Headline numbers

- **LLM-per-chunk indexing with Claude Haiku 5.5** (800 in + 100 out): **$1.30 / $13 / $130** per 10k / 100k / 1M chunks sync, **half** with Batch. With a 5k-token cached document prefix: **$2.76 / $27.6 / $276** (cache-aware; section 8). Wall-clock at 1M chunks: ~6.7 h (Start tier) down to ~1.3 h (Scale tier) sync. See section 8 for assumptions.
- **Local embedding is slow on the reference CPU** [M]: small transformer embedders run at only ~8-18 passages/s (150-token passages, ONNX), i.e. **~15-35 hours for 1M chunks**; 149M-600M models run at 0.3-0.7 passages/s (weeks). Static embedders (potion) run ~1000 passages/s -> ~17 minutes per 1M. This is the single most important design finding: at 1M chunks, CPU-only indexing with a transformer embedder must be incremental/background, or use a static embedder first. Full table in section 3.4.
- **Local LLMs on the same CPU are not an indexing option** [M]: Qwen3.5-2B/4B and Gemma 4 E4B (Q4) give ~1-7 generated tokens/s and ~10-80 prompt tokens/s, i.e. 25-150 s per chunk call (section 6.4). Only a 24 GB GPU gets per-chunk local LLM calls near ~1 s each (estimate).
- **Storage at 1M chunks**: 384d fp32 = 1.54 GB, int8 = 0.38 GB, binary = 48 MB; 1024d fp32 = 4.1 GB (section 11).

### 1.4 Licensing traps (summary; details inline)

| Item | License | Why it matters |
|---|---|---|
| EmbeddingGemma **1** (embeddinggemma-300m) | **Gemma terms** (gated) [P] https://huggingface.co/google/embeddinggemma-300m | Restricted; EmbeddingGemma **2** is Apache-2.0 [P] https://huggingface.co/google/embeddinggemma-2 |
| jina-embeddings-v5-text-small / -nano, jina-reranker-v3, jina-colbert-v2, jina-reranker-v2 | **CC BY-NC 4.0** [P] https://huggingface.co/jinaai/jina-embeddings-v5-text-small , https://huggingface.co/jinaai/jina-embeddings-v5-text-nano , https://huggingface.co/jinaai/jina-reranker-v3 , https://qdrant.github.io/fastembed/examples/Supported_Models/ | Not usable as default; FastEmbed ships some of them in its list |
| GLiREL | **CC BY-NC-SA 4.0** [P] https://huggingface.co/jackboyla/glirel-large-v0 | No relation extraction default from it |
| ReLiK | **CC BY-NC-SA 4.0** (data and software per README) [P] https://github.com/SapienzaNLP/relik | Same |
| Liquid LFM2 / LFM2.5 / LFM3 | **LFM Open License v1.0**: commercial use only under US$10M annual revenue [P] https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct/blob/main/LICENSE | Not Apache-compatible as default |
| Surya OCR | Code Apache-2.0 but **weights restricted** (free for research/personal/startups under US$5M funding or revenue) [P] https://github.com/datalab-to/surya | Not a default |
| ColPali v1.3 | adapters MIT but **PaliGemma backbone is under Gemma terms** [P] https://huggingface.co/vidore/colpali-v1.3 | Restricted |
| ColQwen2.5 (v0.2) | adapters MIT but **backbone Qwen2.5-VL-3B under Qwen Research License** [P] https://huggingface.co/vidore/colqwen2.5-v0.2 | Restricted |
| cross-encoder/ms-marco-* | weights tagged Apache-2.0 but trained on **MS MARCO**; IBM states it excluded MS MARCO "due to its non-commercial license" [P] https://huggingface.co/ibm-granite/granite-embedding-english-r2 ; model card https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2 gives no training-data license | Gray area; treat as a risk to be cleared by counsel before bundling |
| Llama family | Llama community license (not researched in depth; not in current Ollama "new" lines) [U] | Restricted by policy |
| Qwen3.8-Max (2.4T) | custom Qwen3.8-Max license [S] https://www.eweek.com/news/alibaba-qwen3-8-27b-license-apac-china/ ; the 27B is Apache-2.0 [S] same | Irrelevant locally, but do not assume all Qwen3.8 are Apache |
| pymupdf / pymupdf4llm | AGPL (not researched; mentioned only because wheels resolve on 3.14) [U] | Avoid in an Apache-2.0 package |

Permissive and verified [P]: Qwen3-Embedding-0.6B (Apache-2.0), Qwen3-Reranker-0.6B (Apache-2.0), Granite embedding R2 family (Apache-2.0), gte-modernbert-base and gte-reranker-modernbert-base (Apache-2.0), nomic-embed-text-v1.5 / v2-moe (Apache-2.0), arctic-embed-s / m-v2.0 (Apache-2.0), mxbai-embed-large-v1 and mxbai-rerank-base-v2 (Apache-2.0), bge-m3 (MIT), bge-reranker-v2-m3 (Apache-2.0), potion models (MIT), Gemma 4 (Apache-2.0), Qwen3.5 (Apache-2.0), Ministral 3 (Apache-2.0), gpt-oss-20b (Apache-2.0), Phi-4-mini (MIT), Granite 4.0 (Apache-2.0), granite-docling (Apache-2.0), Florence-2 (MIT), moondream2 (Apache-2.0), MiniCPM-V (Apache-2.0), GLiNER and GLiNER2 (Apache-2.0), spaCy (MIT) and en_core_web_* (MIT).

---

## 2. Biggest surprises

1. **The CPU is the bottleneck, not the model choice.** Measured on the reference i7-1065G7: even 33-47M-parameter embedders manage single-digit-to-low-double-digit passages/s (section 3.4 [M]). The plugin must treat transformer embedding at 100k-1M chunks as a long-running background job with resumable checkpoints, and offer a static-embedding fast path.
2. **EmbeddingGemma 2 flipped to Apache-2.0** (v1 was Gemma-terms) and is multimodal (740M total; text-only path 270M) [P] https://huggingface.co/google/embeddinggemma-2 .
3. **Gemma 4 is Apache-2.0** (April 2026) after earlier restrictive Gemma terms [P] https://ai.google.dev/gemma/docs/core/model_card_4 .
4. **Voyage open-sourced a small model**: voyage-4-nano (Apache-2.0, 2048d default with MRL down to 256) [P] https://huggingface.co/voyageai/voyage-4-nano .
5. **Haiku 5.5 is cheap enough that prompt caching barely pays for per-chunk contextualization** at 800 input tokens (section 8): caching a 5k prefix at $0.10/M input saves ~56% but absolute amounts are small.
6. **Anthropic's OpenAI-SDK compatibility layer drops prompt caching** and ignores `strict` for tools; use the native Anthropic SDK for the Claude provider [P] https://platform.claude.com/docs/en/api/openai-sdk .
7. **LiteLLM had a malicious PyPI release (1.82.7 and 1.82.8, 2026-03-24)** [S] https://www.netspi.com/blog/executive-blog/ai-ml-pentesting/litellm-supply-chain-compromise/ , https://bleepingcomputer.com/news/security/popular-litellm-pypi-package-compromised-in-teampcp-supply-chain-attack . Relevant to the dependency choice for a tool that holds API keys.
8. **Free-tier numbers are mostly not published anymore** (Gemini free limits are only visible in the AI Studio console) [P] https://aistudio.google.com/docs/rate-limits ; so any "free tier will index my corpus" design is fragile.
9. **llama-cpp-python has no prebuilt wheel for Python 3.14 on Windows** (`pip --only-binary=:all:` finds none; an sdist build would need a C++ toolchain) [M]; use Ollama or a bundled llama.cpp `llama-server` binary (official Windows CPU/CUDA/Vulkan/OpenVINO zips exist, b12381 [P] https://github.com/ggml-org/llama.cpp/releases/tag/b12381) instead.
10. **Mistral Small 4, Ministral 3 and gpt-oss-20b are all Apache-2.0** [P] https://docs.mistral.ai/getting-started/models/models_overview/ , https://huggingface.co/openai/gpt-oss-20b : there is now a deep pool of permissive local LLMs.

---

## 3. Local embedding models

### 3.1 Comparison table (CPU-suitable and next-step-up)

Scores are vendor-reported [V] and come from different benchmark versions: do NOT compare across columns of different benchmark names. "MTEB-v2 Retr." = MTEB(eng, v2) retrieval; "BEIR" = BEIR 15-dataset NDCG@10 as reported by the model card; "MMTEB" = MTEB multilingual v2.

| Model | License | Params | Dim (MRL?) | Max tok | Multilingual | Code | Reported retrieval-style scores | Source |
|---|---|---|---|---|---|---|---|---|
| all-MiniLM-L6-v2 | Apache-2.0 | ~23M | 384 (no) | 256 | EN | weak | MTEB retrieval 41.66 (HF quantization blog) [V] | https://qdrant.github.io/fastembed/examples/Supported_Models/ , https://huggingface.co/blog/embedding-quantization |
| bge-small-en-v1.5 | MIT | 33M | 384 (no) | 512 | EN | weak | MTEB-v2 Retr.(10) 53.9; CoIR 45.8 [V] | https://huggingface.co/ibm-granite/granite-embedding-small-english-r2 |
| arctic-embed-s | Apache-2.0 | 33M | 384 | 512 | EN | - | MTEB retrieval 51.98 [V] | https://huggingface.co/Snowflake/snowflake-arctic-embed-s |
| **granite-embedding-small-english-r2** | **Apache-2.0** | 47M | 384 (no) | **8192** | EN | CoIR 53.8 | BEIR 50.9; MTEB-v2 61.1; MTRAG 48.1; MLDR 39.8 [V] | https://huggingface.co/ibm-granite/granite-embedding-small-english-r2 |
| **granite-embedding-english-r2** | Apache-2.0 | 149M | 768 | 8192 | EN | CoIR 55.3 | BEIR 53.1; MTEB-v2 62.8; MTRAG 56.7 [V] | https://huggingface.co/ibm-granite/granite-embedding-english-r2 |
| **granite-embedding-97m-multilingual-r2** | Apache-2.0 | 97M | 384 (**no MRL**) | **32768** | 52 enhanced langs (200+ pretrain) | MTEB Code v1 60.4 | MTEB ML Retr.(18) 60.3; Retr. eng v2 50.1 [V]; ONNX + OpenVINO int8 shipped (quantized ONNX 98 MB) | https://huggingface.co/ibm-granite/granite-embedding-97m-multilingual-r2 , https://huggingface.co/blog/ibm-granite/granite-embedding-multilingual-r2 |
| granite-embedding-311m-multilingual-r2 | Apache-2.0 | 311M | 768 (MRL 768/512/384/256/128) | 32768 | 52 | Code 63.8 | ML Retr. 65.2; eng v2 52.6 [V] | https://huggingface.co/ibm-granite/granite-embedding-311m-multilingual-r2 |
| nomic-embed-text-v1.5 | Apache-2.0 | ~137M | 768 (MRL to 64) | 8192 | EN | - | MTEB 62.28@768, 59.34@128, 56.10@64 (overall avg) [V]; needs `trust_remote_code` today | https://huggingface.co/nomic-ai/nomic-embed-text-v1.5 |
| nomic-embed-text-v2-moe | Apache-2.0 | 475M (305M active) | 768 (MRL to 256) | **512** | ~100 | - | BEIR 52.86; MIRACL 65.80 [V] | https://huggingface.co/nomic-ai/nomic-embed-text-v2-moe |
| gte-modernbert-base | Apache-2.0 | 149M | 768 | 8192 | EN | **CoIR 79.31** (20-task avg) | BEIR/MTEB retr. 55.33 [V] | https://huggingface.co/Alibaba-NLP/gte-modernbert-base |
| mxbai-embed-large-v1 | Apache-2.0 | 335M | 1024 (MRL, binary) | 512 | EN | - | MTEB retrieval 54.39 (avg 64.68) [V] | https://huggingface.co/mixedbread-ai/mxbai-embed-large-v1 |
| arctic-embed-m-v2.0 | Apache-2.0 | 305M (113M non-embedding) | 768 (MRL 256) | 8192 | 74 langs | - | MTEB-R 55.4@768, 54.4@256 [S: from card summary] | https://huggingface.co/Snowflake/snowflake-arctic-embed-m-v2.0 , https://arxiv.org/html/2412.04506v2 |
| bge-m3 | MIT | ~568M [U on card] | 1024 | 8192 | 100+ | - | dense+sparse+ColBERT; scores only in images on card | https://huggingface.co/BAAI/bge-m3 |
| **Qwen3-Embedding-0.6B** | **Apache-2.0** | 0.6B (28 layers) | 1024 (MRL 32-1024) | 32K | 100+ incl. code langs | MTEB-Code not on card | MMTEB 64.33 (Retr. 64.64); MTEB-eng-v2 70.70 (Retr. 61.83) [V] | https://huggingface.co/Qwen/Qwen3-Embedding-0.6B |
| EmbeddingGemma **2** | Apache-2.0 | 740M total / ~270M text | 768 (MRL 512/256/128) | 8192 | 100+ | **MTEB Code v1 78.68** | MMTEB v2 61.36; Eng v2 68.46 [V] | https://huggingface.co/google/embeddinggemma-2 |
| EmbeddingGemma 1 | **Gemma terms** | 300M | 768 (MRL) | 2048 | 100+ | Code 68.76 | MMTEB v2 61.15; Eng v2 69.67; QAT Q4_0 69.31 [V] | https://huggingface.co/google/embeddinggemma-300m |
| harrier-oss-v1-270m | MIT | 270M | 640 | 32768 | 94 | - | MMTEB v2 66.5 (0.6b: 69.0) [V] | https://huggingface.co/microsoft/harrier-oss-v1-270m |
| voyage-4-nano | Apache-2.0 | ~340M (180M non-emb + 160M emb) | 2048 (MRL 1024/512/256; int8/binary QAT) | 32K | multi | - | no scores on card | https://huggingface.co/voyageai/voyage-4-nano |
| CodeRankEmbed | MIT | 137M | n/s | 8192 | code | CSN 77.9 MRR; CoIR 60.1 | [V] | https://huggingface.co/nomic-ai/CodeRankEmbed |
| **potion-base-8M** (static) | MIT | 7.6M | 256 | n/a | EN | - | MTEB avg 51.08; **retrieval 31.11** [V] | https://huggingface.co/minishlab/potion-base-8M |
| potion-retrieval-32M (static) | MIT | 32M | 512 | n/a | EN | - | scores not on page [U] | https://github.com/MinishLab/model2vec |
| potion-multilingual-128M | MIT | 128M | 256 [M] | n/a | multi | - | scores not on page [U] | https://github.com/MinishLab/model2vec |
| jina-embeddings-v5-text-small / nano | **CC BY-NC 4.0** | 677M / 239M | 1024 / 768 | 32K / 8K | 119+ | nano code 71.2 [V, via IBM blog] | MTEB-eng-v2 71.7 / 71.0 | https://huggingface.co/jinaai/jina-embeddings-v5-text-small , https://huggingface.co/jinaai/jina-embeddings-v5-text-nano |

Observations (author's synthesis):

- **Granite R2 is the best fit for the "transformer quality tier" on CPU and the cleanest-licensed choice overall**: Apache-2.0, trained only on permissively licensed data ("we do not use MS-MARCO ... due to its non-commercial license") [P] https://huggingface.co/ibm-granite/granite-embedding-english-r2 , 8k-32k context, ONNX/OpenVINO int8 artifacts shipped (97M multilingual), and strong code/long-doc numbers for its size. Its measured CPU speed in plain torch fp32 is only 1.5-3 passages/s [M], so the int8 ONNX/OpenVINO path is mandatory on CPU.
- **Qwen3-Embedding-0.6B is the quality default where a GPU or Apple Silicon is present**, with 32K context, MRL, instruction-aware prompts, and code-language coverage. On this CPU it ran at 0.3 passages/s in torch fp32 [M], so it is not a CPU-only default.
- **Static models trade quality for ~100x speed.** potion-base-8M reaches 91.96% of all-MiniLM-L6-v2's *average* MTEB score but only 31.11 retrieval nDCG vs ~41.7 for MiniLM [V] https://huggingface.co/minishlab/potion-base-8M . Use as a first-pass index, as a cheap hybrid component, or when the corpus is huge.
- **MTEB-v2 / BEIR numbers are not comparable across vendors** (different subsets, versions). The only apples-to-apples tables in the research are IBM's own (granite card) and Qwen's own. Treat ranking within 2 points as noise.
- **Run your own eval**: the plugin ships an `eval_*` capability in the surrounding tool chain; use domain data before locking a default.

### 3.2 Runtimes, quantization, and wheels

| Runtime | Role | Notes | Source |
|---|---|---|---|
| sentence-transformers 6.3.0 | torch / ONNX / OpenVINO backends in one API | supports `backend="onnx"` and `"openvino"`; requires transformers >= 5 for some features; torch 2.15 CPU wheel installs on Py3.14 Windows [M] | https://sbert.net/docs/sentence_transformer/usage/efficiency.html |
| FastEmbed 0.9.1 (ONNX Runtime) | lightest dependency set, built-in int8/Q variants, also rerankers, sparse (BM25/SPLADE) and ColBERT | installs on Py3.14 Windows [M]; its supported-model list is dated (no Granite R2 / Qwen3 / EmbeddingGemma) [P] https://qdrant.github.io/fastembed/examples/Supported_Models/ | same |
| onnxruntime 1.32.0 | CPU runtime | MIT, Python 3.11-3.14 wheels incl. Windows x64 and ARM64 [P] https://pypi.org/project/onnxruntime/ | |
| OpenVINO 2026.4.1 | Intel CPU/iGPU optimization | wheel installs on Py3.14 [M]; Granite R2 multilingual ships an OpenVINO int8 build [P] https://huggingface.co/ibm-granite/granite-embedding-97m-multilingual-r2 ; Intel int8 gives up to 4x over bf16 on Xeon with <1.6% retrieval loss [V] https://huggingface.co/blog/intel-fast-embedding ; llama.cpp also ships a Windows OpenVINO build (b12381) [P] https://github.com/ggml-org/llama.cpp/releases/tag/b12381 | |
| model2vec 0.10.0 | static embeddings | numpy-only core; installs on Py3.14 [M] https://github.com/MinishLab/model2vec | |
| Ollama / llama.cpp | GGUF embedders (Qwen3-Embedding 0.6b = 639 MB, 4b = 2.5 GB, 8b = 4.7 GB) | https://ollama.com/library/qwen3-embedding ; embedding endpoint is OpenAI-compatible `/v1/embeddings` (string or array input; `dimensions` supported) [P] https://docs.ollama.com/api/openai-compatibility | |
| llama-cpp-python | in-process llama.cpp | **No Python 3.14 wheel resolves** [M]; avoid; use `llama-server` / Ollama | |

Dry-run `pip install --only-binary=:all:` results on Python 3.14.4 / Windows x64 [M]: resolved: onnxruntime 1.32.0, fastembed 0.9.1, torch 2.15.0, sentence-transformers 6.3.0, model2vec 0.10.0, openvino 2026.4.1, spacy 3.8.18, gliner 0.2.30, rapidocr 3.10.0 / rapidocr-onnxruntime 1.2.3, flashrank 0.2.10, faiss-cpu 1.16.0, usearch 2.26.6, sqlite-vec 0.1.9, lancedb 0.41.0, any-llm-sdk 1.50.0, litellm 1.109.1, anthropic 2.8.0, openai 3.51.0, ollama 0.6.3, psutil 7.2.2, py-cpuinfo 9.0.0, nvidia-ml-py, pylate, colpali-engine, bm25s, gguf, onnxruntime-genai 0.19.0. **No wheel**: llama-cpp-python, hnswlib, paddlepaddle. python-doctr resolves but pulls TensorFlow-class dependencies (heavy). spaCy 3.8.18 declares Python 3.10-3.15 support [P] https://pypi.org/project/spacy/ .

### 3.3 Quantized variants

- EmbeddingGemma 1 QAT checkpoints lose ~0.3 points (Q4_0 English v2 69.31 vs 69.67 full precision) [V] https://huggingface.co/google/embeddinggemma-300m ; activations do not support fp16 (use fp32/bf16).
- FastEmbed ships `nomic-embed-text-v1.5-Q` (0.13 GB) [P] https://qdrant.github.io/fastembed/examples/Supported_Models/ .
- Granite 97M multilingual: 195 MB safetensors vs 98 MB quantized ONNX [V] https://huggingface.co/blog/ibm-granite/granite-embedding-multilingual-r2 .
- Intel static int8 (Optimum Intel/IPEX) retrieval loss: BGE-small -0.58%, base -1.55%, large -1.53% [V] https://huggingface.co/blog/intel-fast-embedding .
- Vespa: CPU INT8 inference 2.7-3.4x faster retaining 94-98% quality; GPU INT8 4-5x slower than fp32 [V] https://blog.vespa.ai/embedding-tradeoffs-quantified/ . Practical implication: **use int8 on CPU, fp16/bf16 on GPU**.

### 3.4 Measured CPU throughput on the reference machine [M]

**Setup [M]**: Intel Core i7-1065G7 (4C/8T, 1.3 GHz base), 15.6 GB RAM, Windows 11, Python 3.14.4 in a fresh venv, torch 2.15.0+cpu, sentence-transformers 6.3.0, fastembed 0.9.1, onnxruntime 1.32.0, model2vec 0.10.0. 4 threads. Workload: synthetic English passages of 95-125 words (~130-170 tokens), batch 32 (FastEmbed) / 16 (sentence-transformers), warm-up of 8 passages excluded, one timed pass (n = 16-256 passages depending on model speed). Script: scratchpad `bench_embed.py` (not shipped).

**Caveats that matter**: (1) this is a normal, in-use Windows desktop (Creative Cloud helpers, a VPN client, VS Code, Chrome, plus one unrelated CPU-hungry Python process were running), so numbers are conservative and noisy (same-model repeat runs of llama.cpp varied 2x); (2) single run per model, no confidence intervals; (3) torch fp32 vs ONNX (fp32 or int8 depending on the model, see table) are different code paths (sentence-transformers' `onnx`/`openvino` backends failed to load without the optional `optimum` packages, so no int8/OpenVINO number was obtained for Granite) [M]; (4) real chunks are often 300-512 tokens, which would cost roughly 2-3x more time per chunk than these 150-token passages; (5) no retrieval-quality evaluation was performed.

| Model (runtime) | Passages/s [M] | 10k chunks | 100k chunks | 1M chunks |
|---|---|---|---|---|
| potion-base-8M (model2vec, 256d) | 1,028 | <1 min | 2 min | **16 min** |
| potion-retrieval-32M (model2vec, 512d) | 996 | <1 min | 2 min | **17 min** |
| potion-multilingual-128M (model2vec, 256d) | 391 | <1 min | 4 min | **43 min** |
| all-MiniLM-L6-v2 (FastEmbed ONNX fp32, 384d) | 18.3 | 9 min | 1.5 h | **15 h** |
| bge-small-en-v1.5 (FastEmbed ONNX, **int8-quantized** Qdrant `-onnx-Q` export, 384d) | 8.0 | 21 min | 3.5 h | **35 h** |
| arctic-embed-s (FastEmbed ONNX fp32, 384d) | 8.2 | 20 min | 3.4 h | **34 h** |
| nomic-embed-text-v1.5-Q (FastEmbed ONNX int8, 768d) | 6.0 | 28 min | 4.6 h | **46 h** |
| bge-base-en-v1.5 (FastEmbed ONNX, **int8-quantized** `-onnx-Q` export, 768d) | 3.0 | 56 min | 9.3 h | **3.9 d** |
| granite-embedding-small-english-r2 (torch fp32, 384d) | 3.1 | 54 min | 9.0 h | **3.7 d** |
| granite-embedding-97m-multilingual-r2 (torch fp32, 384d) | 1.5 | 1.9 h | 19 h | **7.7 d** |
| granite-embedding-english-r2 149M (torch fp32, 768d) | 0.7 | 4.0 h | 40 h | **16 d** |
| gte-modernbert-base 149M (torch fp32, 768d) | 0.3 | 9.3 h | 3.9 d | **39 d** |
| Qwen3-Embedding-0.6B (torch fp32, 1024d) | 0.3 | 9.3 h | 3.9 d | **39 d** |

Reading the table:

- **Static embeddings are ~50-100x faster than the cheapest transformer on this CPU**; potion-retrieval-32M reaches 81.7% of all-MiniLM-L6-v2's MTEB retrieval score (35.06 vs 42.92) [V] https://huggingface.co/minishlab/potion-retrieval-32M ; potion-multilingual-128M scores retrieval 37.86 on MTEB (above LaBSE's 33.17) [V] https://huggingface.co/minishlab/potion-multilingual-128M .
- **FastEmbed/ONNX beat torch fp32** at comparable size (bge-small int8 ONNX 8.0/s and arctic-s fp32 ONNX 8.2/s vs granite-small torch 3.1/s; the models differ, so this is suggestive, not controlled). Note that int8 (bge-small) was not faster than fp32 (arctic-s, same size) on this CPU, so I could not confirm the 2.7-3.4x int8 speedup Vespa reports for other CPUs [V]. The FastEmbed cache shows that its default bge-small/bge-base downloads are the quantized `-onnx-Q` builds. Granite-small has not been measured via ONNX; by parameter count (47M vs 33M) it should land near bge-small's ~5-8/s, which is an **estimate [U]**.
- **The Qwen3-Embedding-0.6B / ModernBERT-149M class is GPU/Apple territory**: ~0.3-0.7 passages/s on this CPU.
- Query-time embedding of one short query is cheap for every model here (well under a second [estimate from the throughput above]); the bottleneck is document-side indexing.
- **Design consequence (author's synthesis)**: a CPU-only profile should default to a **static embedder for the bulk index** (done in minutes) with BM25 hybrid, and offer a transformer embedder as an opt-in background "quality upgrade" for corpora up to ~20-50k chunks (a few hours) or for a hot subset of documents. Vectors from different models cannot share an index, so keep one index per embedder and record the model id, dimension and truncation in index metadata.

---

## 4. API embedding models (optional upgrades)

All prices per 1M tokens, retrieved 2026-11-14.

| Provider / model | Price | Free tier | Dims | Context | Notes | Source |
|---|---|---|---|---|---|---|
| Voyage voyage-4-lite | $0.02 | 200M tokens | 1024 default; 256/512/2048 | 32K | int8/uint8/binary output dtypes | [P] https://docs.voyageai.com/docs/pricing , https://docs.voyageai.com/docs/embeddings |
| Voyage voyage-4 | $0.06 | 200M | same | 32K | general | same |
| Voyage voyage-4-large | $0.12 | 200M | same | 32K | best quality | same |
| Voyage voyage-code-4 | $0.12 | 200M | same | 32K | code-specialized | same |
| Voyage voyage-context-4 | $0.12 | 200M | - | - | **contextualized chunk embeddings**: each chunk encoded in context of its document; no separate LLM step; Voyage claims +6.76% over Anthropic-style contextual retrieval (voyage-context-3 era) [V] | [P] pricing; [S] https://www.mongodb.com/docs/voyageai/models/contextualized-chunk-embeddings/ |
| Voyage voyage-finance-2 / law-2 | $0.12 | 50M | 1024 | 32K / 16K | domain | [P] |
| OpenAI text-embedding-3-small | $0.02 | no (free usage tier up to $100/month limit in allowed regions [S] https://benchlm.ai/md/free-tier.md) | 1536 [U on page] | 8191 [U] | | [P] https://developers.openai.com/api/docs/pricing |
| OpenAI text-embedding-3-large | $0.13 | | 3072 | | | same |
| Google gemini-embedding-2 (text) | $0.20 std / $0.10 batch | **standard-tier embeddings free of charge** (data used to improve products) | 128-3072 (MRL, default 3072) | 8192 | multimodal (image, audio, video, PDF); task prefixes in prompt text | [P] https://aistudio.google.com/docs/pricing , https://aistudio.google.com/docs/embeddings |
| Google gemini-embedding-001 | $0.15 | free std tier | 128-3072 (default 3072) | 2048 | text-only, `task_type` param; incompatible with embedding-2 space | same |
| Cohere Embed 4 | $0.12 text [S] https://developer.puter.com/tutorials/cohere-api-pricing/ ; Embed 5 Pro $0.12 / Fast $0.08 [S] https://www.eesel.ai/blog/cohere-embed-5-pricing | trial key (limits not published) [P] https://cohere.com/pricing | | | **Cohere's own pricing page lists no embed price** [P]; treat as [U] | |
| Cohere Rerank | $2.00 (Rerank 4 Fast) / $2.50 (Pro) per 1,000 searches [S] https://developer.puter.com/tutorials/cohere-api-pricing/ | | | | current models are `rerank-v5.0-pro/fast` [P] https://docs.cohere.com/docs/rerank-overview ; v5 price [U] | |
| Mistral mistral-embed / codestral-embed | price not on Mistral docs page [U] | free mode (reported 1B tokens/month; unverified, page 404 on fetch) [S] | | | Premier (non-open) models [P] https://docs.mistral.ai/getting-started/models/models_overview/ | |
| Jina v5 embeddings | ~$0.02 (nano) - $0.05 (small) per 1M via Eden AI resale [S] https://www.edenai.co/expert-models/jina-embeddings-v5-text-nano ; 10M free tokens per new key [S, conflicting: 1M for reranker per Jina contact page] https://www.activepieces.com/blog/jina-ai-api-pricing-token-costs-limits-2026 | | 1024/768 | 32K | **weights are CC BY-NC**; API use is a different (commercial) arrangement [U] | |

Cost at 1M chunks (~300 tokens/chunk = 300M tokens, assumption): voyage-4-lite $6 (free within 200M free tokens covers 2/3), voyage-4 $18, gemini-embedding-2 $60 (std) or free tier, OpenAI small $6, large $39. [calc from prices above]

Recommendation: optional upgrades = **voyage-4-lite or voyage-4** (cheapest quality, 200M free tokens, int8/binary output natively), **Gemini embedding-2** (free standard tier but data used for product improvement), and **voyage-context-4** when the user does not want a per-chunk LLM contextualization pass.

---

## 5. Rerankers

### 5.1 Local candidates

| Model | License | Params | Max len | Quality evidence [V] | Source |
|---|---|---|---|---|---|
| cross-encoder/ms-marco-MiniLM-L6-v2 | Apache-2.0 tag, MS MARCO training-data caveat | 22.7M | 512 | NDCG@10 TREC-DL19 74.30; MRR@10 MSMARCO-dev 39.01; 1800 docs/s on V100 | [P] https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2 |
| ms-marco-MiniLM-L12-v2 | same caveat | 33M | 512 | BEIR avg 53.2 (IBM table, top-20 from granite retriever) | [P] https://huggingface.co/ibm-granite/granite-embedding-reranker-english-r2 |
| jina-reranker-v1-tiny-en / turbo-en | Apache-2.0 (v1 tiny/turbo) | small | 8K | listed in FastEmbed | [P] https://qdrant.github.io/fastembed/examples/Supported_Models/ |
| bge-reranker-base | MIT | 278M | 512 | BEIR 53.0 (IBM table) | same + IBM table |
| bge-reranker-v2-m3 | Apache-2.0 | 0.6B | 512 used | MTEB-R 57.03, MMTEB-R 58.36 (Qwen table) | [P] https://huggingface.co/BAAI/bge-reranker-v2-m3 |
| **gte-reranker-modernbert-base** | Apache-2.0 | 149M | 8192 | BEIR 56.19-56.73 (page inconsistent); LoCo 90.68; CoIR 79.99 | [P] https://huggingface.co/Alibaba-NLP/gte-reranker-modernbert-base |
| **granite-embedding-reranker-english-r2** | Apache-2.0 | 149M | 8192 | BEIR 55.8, MLDR 45.8, MIRACL 55.2 (top-20 from granite-embedding-english-r2) | [P] https://huggingface.co/ibm-granite/granite-embedding-reranker-english-r2 |
| mxbai-rerank-base-v2 | Apache-2.0 | 0.5B | n/s | BEIR 55.57, code 31.73, latency 0.67 s on A100 | [P] https://huggingface.co/mixedbread-ai/mxbai-rerank-base-v2 |
| **Qwen3-Reranker-0.6B** | Apache-2.0 | 0.6B | 32K | MTEB-R 65.80, MMTEB-R 66.36, MLDR 67.28, **MTEB-Code 73.42** | [P] https://huggingface.co/Qwen/Qwen3-Reranker-0.6B |
| Qwen3-Reranker-4B / 8B | Apache-2.0 | 4B/8B | 32K | MTEB-R 69.76 / 69.02 | same |
| jina-reranker-v3 | **CC BY-NC 4.0** | 0.6B | 131K | BEIR 61.94 | [P] https://huggingface.co/jinaai/jina-reranker-v3 |
| answerai-colbert-small-v1 (late interaction) | Apache-2.0 | 33M | - | 96d tokens | [P] FastEmbed list |
| mxbai-edge-colbert-v0-32m | Apache-2.0 | 31.9M | 32K docs | BEIR avg 0.521; 64d/token; ONNX | [P] https://huggingface.co/mixedbread-ai/mxbai-edge-colbert-v0-32m |
| LateOn (LightOn) | Apache-2.0 | 149M | - | BEIR 57.22; 128d | [P] https://huggingface.co/lightonai/LateOn |

Caveat: the Qwen3-Reranker table scores rerankers on candidates retrieved by Qwen3-Embedding-0.6B and the IBM table on candidates from Granite retrievers; they are different evaluation setups, so the BEIR-vs-MTEB-R figures are not directly comparable.

### 5.2 Measured CPU latency (50 candidates, ~150-token passages)

Same machine, same caveats as 3.4 [M]. 50 (query, passage) pairs, passage ~110 words, 4 threads, one timed run after a 4-pair warm-up. Script: scratchpad `bench_rerank.py` (not shipped).

| Reranker (runtime) | Params | 50 pairs | ms/pair | 20 pairs (extrapolated) |
|---|---|---|---|---|
| ms-marco-MiniLM-L-6-v2 (FastEmbed ONNX, Xenova export) | 22.7M | 1.9 s | 37 | ~0.75 s |
| jina-reranker-v1-tiny-en (FastEmbed ONNX) | ~33M [U] | 2.7 s | 53 | ~1.1 s |
| ms-marco-MiniLM-L-12-v2 (FastEmbed ONNX) | 33M | 4.2 s | 83 | ~1.7 s |
| ms-marco-MiniLM-L6-v2 (sentence-transformers torch fp32) | 22.7M | 6.9 s | 137 | ~2.7 s |
| bge-reranker-base (FastEmbed ONNX) | 278M | 22.9 s | 458 | ~9.2 s |
| granite-embedding-reranker-english-r2 (torch fp32) | 149M | 38.0 s | 760 | ~15 s |
| gte-reranker-modernbert-base (torch fp32) | 149M | 38.3 s | 765 | ~15 s |
| Qwen3-Reranker-0.6B | 0.6B | not run; expect >100 s per 50 pairs on this CPU [estimate, U] | | |

Takeaways: **only the MiniLM-class ONNX cross-encoders are interactive on this CPU** (about 1-2 s for 20-50 candidates). The 149M ModernBERT rerankers (the best Apache-clean quality in 5.1) need 15+ s for 20 candidates in torch fp32 here, which is unusable for interactive search without int8 ONNX/OpenVINO (not measured). On GPU/Apple Silicon they are fine.

### 5.3 Recommendation

- A reranker is a **latency-sensitive query-time step**: reranking 50 candidates takes 2-4 s with a MiniLM-class ONNX model and ~38 s with a 149M ModernBERT cross-encoder in torch fp32 on the reference CPU [M]; use **top-20**, run it only when the query router asks for precision, or skip it on CPU-only and rely on hybrid BM25+dense (+RRF).
- Default when a rerank is requested on CPU: **jina-reranker-v1-tiny-en (Apache-2.0, 53 ms/pair [M])**, which avoids the MS MARCO training-data question that hangs over ms-marco-MiniLM (37 ms/pair [M]); I did not verify jina-v1-tiny's own training-data licensing [U]. Default on GPU/Apple: **Qwen3-Reranker-0.6B** (code-capable, 32K, +~8 points MTEB-R over bge-reranker-v2-m3 in Qwen's table [V]).
- Late-interaction (ColBERT) models at 1M chunks cost 10-20 GB of storage (section 11); only worthwhile as a rerank stage over stored token vectors for small corpora.

### 5.4 API rerankers

| Provider | Price | Notes | Source |
|---|---|---|---|
| Voyage rerank-3 / rerank-2.5 | $0.05 / 1M tokens; lite $0.02; 200M free tokens (page contradicts itself on which models are covered) | token-priced, not per search | [P] https://docs.voyageai.com/docs/pricing |
| Cohere Rerank 4/5 | ~$2.00-2.50 per 1,000 searches (search = 1 query + up to 100 docs; >500-token docs counted in chunks) | [S] price; [P] unit definition https://cohere.com/pricing | https://developer.puter.com/tutorials/cohere-api-pricing/ |
| Jina reranker v3.5 | ~$0.05/1M [S] https://www.llmreference.com/provider/jina-ai/jina-reranker-v3.5 | open weights are CC BY-NC | [U] |

Rough cost: reranking 50 x 300-token candidates per query = 15k tokens = $0.00075 at Voyage's $0.05/M.

---

## 6. LLMs for pipeline roles

### 6.1 API options (prices per 1M tokens; Anthropic prices as given by the task)

| Model | Input | Cached input | Output | Batch | Free tier | Source |
|---|---|---|---|---|---|---|
| **Claude Haiku 5.5** | $0.10 | $0.01 read (<=100K prompt); write 1.25x (5 min) / 2x (1 h) | $0.50 | -50%, stacks with caching | none | [P] https://platform.claude.com/docs/en/build-with-claude/prompt-caching |
| Claude Sonnet 5.5 | $2 | | $10 | -50% | none | task statement |
| Claude Opus 5.5 | $4 | | $20 | -50% | none | task statement |
| OpenAI gpt-5-nano | $0.05 | $0.005 | $0.40 | -50% ($0.025/$0.20) | free usage tier in some regions [S] | [P] https://developers.openai.com/api/docs/pricing |
| OpenAI gpt-6-luna | $0.10 | $0.01 | $0.50 | -50% | | same |
| OpenAI gpt-5.4-nano | $0.20 | $0.02 | $1.25 | -50% | | same |
| Gemini 3.1 Flash-Lite | $0.25 | $0.025 | $1.50 | -50% | **free** standard tier | [P] https://aistudio.google.com/docs/pricing |
| Gemini 3.5 Flash-Lite | $0.30 | $0.03 | $2.50 | -50% | **free** | same |
| Gemini 3.8 / 3.6 Flash | $0.75 (to 2026-12-31, then $1.50) | $0.075 | $3.75 (then $7.50) | -50% | **free** | same |
| Gemini 4 Hydrogen | $1.50 | $0.075 | $7.50 | -50% | **free** | same |
| DeepSeek `deepseek-flash` (V4.1-Flash) | $0.30 peak / $0.15 off-peak (cache miss) | $0.006 / $0.003 | $1.20 / $0.60 | n/a; off-peak = 50% | none published | [P] https://api-docs.deepseek.com/quick_start/pricing |
| Mistral Small 4 (Apache-2.0 open weights) | $0.15 | | $0.60 (batch half) [S] | | "free mode" (reported 1B tokens/month, 1 req/s, requires opt-in to data training) [S] | [S] https://anotherwrapper.com/llm-pricing/mistral-small-latest , https://mintlify.com/cheahjs/free-llm-api-resources/providers/free/mistral-plateforme ; [P] license https://docs.mistral.ai/getting-started/models/models_overview/ |

Free-tier capacity (all fragile; providers can change without notice):

| Provider | Published limit | Verdict for indexing | Source |
|---|---|---|---|
| Google AI Studio free tier | **per-model free limits are not published on docs pages**, only in the AI Studio console [P] https://aistudio.google.com/docs/rate-limits ; a third-party guide says ~500 RPD for 3.5 Flash-Lite [S, single source] https://www.scriptbyai.com/gemini-api-free-tier-limits/ | At 500 RPD, 10k chunks = 20 days; not viable beyond ~10k chunks; free-tier content is used to improve Google products [P] https://aistudio.google.com/docs/pricing | |
| OpenRouter `:free` models | 20 RPM; 50 RPD (<10 credits purchased), 1000 RPD (>=10) [P] https://openrouter.ai/docs/api-reference/limits | 1000 RPD -> 10k chunks in 10 days | |
| Groq | free plan limits only in account settings; Developer-plan table: qwen3.8-27b and gpt-oss 30 RPM / 1K RPD / 8K TPM / 200K TPD [P] https://console.groq.com/docs/rate-limits | 200K TPD / ~900 tok per call = ~220 calls/day | |
| Cerebras | $5 trial credit that expires after 30 days; gpt-oss-120b 5 RPM / 1M TPD (while on credits); qwen-3.8-27b 300 RPM [P] https://inference-docs.cerebras.ai/support/rate-limits | 1M TPD / 900 = ~1,100 calls/day, trial-only | |
| Mistral free mode | reported 1B tokens/month, 1 RPS [S] (help-center page 404 on fetch; docs say limits appear only in the admin console) | best raw capacity if true: ~1.1M calls/month at 900 tokens, 1 RPS = max 86,400/day -> 1M calls ~11.6 days [calc] | [S] https://mintlify.com/cheahjs/free-llm-api-resources/providers/free/mistral-plateforme |
| OpenAI "free usage tier" | $100/month usage limit in allowed geographies [S] https://benchlm.ai/md/free-tier.md | not a real free tier for this | |

**Best free-tier API for bulk indexing (author's judgment): Mistral free mode (if the reported 1B tokens/month holds) > Gemini free tier (quality good, volume unpublished) > OpenRouter free with $10 credit.** None is dependable for 100k+ chunks; use them as "try before you pay" for <=10k chunks.

Structured-output reliability (API side): Anthropic offers native structured outputs (JSON-schema constrained) and warns the OpenAI-compat layer ignores `strict` [P] https://platform.claude.com/docs/en/api/openai-sdk ; OpenAI/Gemini/DeepSeek/Mistral/Groq all expose JSON modes (DeepSeek: JSON Output yes [P] https://api-docs.deepseek.com/quick_start/pricing ). No independent schema-compliance rates were found for any of them [U].

### 6.2 Role-to-model mapping (API)

| Role | Default | Rationale |
|---|---|---|
| Chunk contextualization (50-100-token blurb per chunk) | Haiku 5.5, Batch + caching of the document prefix | Anthropic reported 35% fewer failed retrievals (contextual embeddings), 49% (+ contextual BM25), 67% (+ reranking) [V] https://www.anthropic.com/news/contextual-retrieval |
| Entity/relation extraction (JSON) | Haiku 5.5 with structured outputs; local: Qwen3.5-4B/9B with Ollama `format` schema | cheap, schema-constrained |
| Summarization (collection/section summaries) | Haiku 5.5 | |
| Query classification/routing | Haiku 5.5 (or local Qwen3.5-2B for latency) | small prompts |
| Conflict adjudication | Sonnet 5.5 (Opus 5.5 optional) | reasoning over contradictory passages |
| Answer synthesis with citations | Sonnet 5.5 + Citations API | native citations |

### 6.3 Local open-weight LLMs

| Model | License | Params | Ollama tag size | Notes | Source |
|---|---|---|---|---|---|
| **Qwen3.5** (0.8B, 2B, 4B, 9B, 27B, 35B, 122B) | **Apache-2.0** (4B card) | 4B (card) | 2b 2.7-3.1 GB; 4b 3.3-4.0 GB; 9b 6.6-7.6 GB; 27b 17-20 GB | 256K ctx, vision, **thinking on by default** (disable with `enable_thinking: False`), tool calling; IFEval 89.8 on 4B [V] | [P] https://huggingface.co/Qwen/Qwen3.5-4B , https://ollama.com/library/qwen3.5 |
| **Gemma 4** E2B (2.3B eff), E4B (4.5B eff), 12B, 26B-A4B MoE (3.8B active), 31B | **Apache-2.0** | | e2b 4.6-7.5 GB, e4b 6.6-9.5 GB, 12b 7.7-8.0 GB, 26b 16-19 GB, 31b 19-20 GB | 128K (E) / 256K ctx, text+image(+audio); native tool use; MMLU-Pro 69.4 (E4B), 77.2 (12B), 82.6 (26B-A4B) [V] | [P] https://ai.google.dev/gemma/docs/core/model_card_4 , https://ollama.com/library/gemma4 |
| Granite 4.0 H-Tiny (7B total / 1B active, Mamba2 hybrid) | Apache-2.0 | | | 128K ctx; tool-calling JSON; Ollama lists Granite 4.1 and **4.2** (3b/8b/30b) newer [P] https://ollama.com/library ; 4.2 license not individually verified [U] | [P] https://huggingface.co/ibm-granite/granite-4.0-h-tiny |
| Ministral 3 (3B / 8B / 14B) | Apache-2.0 | 8.4B+0.4B vision | | 256K ctx; native function calling and JSON; "fits 12 GB VRAM in FP8" | [P] https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512 |
| gpt-oss-20b | Apache-2.0 | 21B / 3.6B active | | runs within 16 GB, MXFP4; structured outputs listed | [P] https://huggingface.co/openai/gpt-oss-20b |
| Phi-4-mini | MIT | 3.8B | | 128K ctx; function-calling format but "sometimes hallucinates function names or URLs" | [P] https://huggingface.co/microsoft/Phi-4-mini-instruct |
| SmolLM2/3 | Apache-2.0 (SmolLM2 per Ollama listing) [U for SmolLM3] | | | | [P] https://ollama.com/library |
| LFM2.5-1.2B / LFM3 | **LFM Open License (<$10M revenue)** | 1.17B | | 239 tok/s decode on an unspecified AMD CPU (vendor claim) | [P] https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct |
| Qwen3.8-27B | Apache-2.0 [S] | 27B | 18 GB (Q4_K_M) [S] | released 2026-08-14 | [S] https://www.eweek.com/news/alibaba-qwen3-8-27b-license-apac-china/ |
| Llama 3.x | Llama community license | | | flagged restricted | |

**Structured output**: Ollama's `format` parameter accepts a JSON schema and the OpenAI-compatible `response_format` [P] https://docs.ollama.com/capabilities/structured-outputs ; docs recommend also putting the schema in the prompt, temperature 0, and validating in code. Ollama does not document whether decoding is grammar-constrained [P same] -> always validate and retry. No measured schema-compliance rates for any small model were found [U].

**Qwen3.5 caveat**: thinking is the default; for extraction/routing throughput, set `enable_thinking: False` (otherwise most generated tokens are hidden reasoning) [P] https://huggingface.co/Qwen/Qwen3.5-4B .

### 6.4 Realistic local tokens/second per hardware profile

**CPU-only 16 GB profile, measured [M]**: llama.cpp build b12381 (official Windows CPU x64 zip; it auto-loaded the `ggml-cpu-icelake` backend for this CPU), `llama-bench -p 800 -n 64 -t 4`, Q4_K_M GGUFs from unsloth (Qwen3.5-2B, Qwen3.5-4B, Gemma 4 E4B). Prompt processing ("pp800") and token generation ("tg64"), tokens/s. Same loaded-desktop caveat as 3.4; repeat runs of the same model differ 2x, so ranges are shown.

| Model (Q4_K_M) | File size | pp800 (tok/s) | tg64 (tok/s) | Per call: 800 in + 100 out |
|---|---|---|---|---|
| Qwen3.5-2B | 1.18 GiB | 33 (loaded run) to 77 +/- 5 (cleaner run) | 3.6 to 7.3 | 24-52 s |
| Gemma 4 E4B (4.5B effective, 8B with embeddings [P] model card) | 4.63 GiB | 40.7 +/- 0.2 | 5.6 +/- 0.7 | ~38 s |
| Qwen3.5-4B | 2.54 GiB | 11 to 16 +/- 5 | 1.3 to 3.2 (+/- 2.9) | 80-150 s |

Findings: (1) a 2B-4B model on this 4-core laptop CPU generates **~1-7 tokens/s** and processes prompts at **~10-80 tokens/s**, i.e. 25-150 s per chunk-contextualization call; (2) Gemma 4 E4B (8B with embeddings) ran as fast as or faster than the smaller Qwen3.5-2B in this build, which suggests the Qwen3.5 hybrid architecture is not well optimized on CPU in this llama.cpp version (author's inference from the numbers, not verified); (3) the practical use for CPU-only is **interactive query-time roles** (routing, short extraction), not per-chunk indexing. Qwen3.5 should be run with thinking disabled (section 6.3).

Expected (not measured) for the other three profiles. The formula used for latency: `seconds per call = 800 / pp + 100 / tg`. Inputs below mix secondary-source decode speeds with my own prefill assumptions, hence "estimate":

| Profile | Model | tg (tok/s) | pp (tok/s) | Basis | s/call |
|---|---|---|---|---|---|
| GPU 8-12 GB (RTX 3060 12 GB class) | Qwen3.5-9B Q4 (6.6-7.6 GB) | ~40 | ~2,000 | tg: bandwidth-bound estimate (360 GB/s / ~5.5 GB x ~0.6) [U, author's arithmetic]; pp assumed | ~2.9 |
| 24 GB GPU (RTX 3090/4090) | Gemma 4 26B-A4B MoE Q4 (16-19 GB) | 128 | ~3,000 | tg 128 tok/s on a 3090 [S] https://insiderllm.com/pdfs/wicked-fast-gemma-4-26b-a4b-vs-qwen-3-6-27b-rtx-3090.pdf ; pp assumed | ~1.0 |
| Apple Silicon 16-64 GB (M4-class) | Qwen3.5-4B Q4 | ~35 | ~400 | tg 35 tok/s on Mac mini M4 32 GB [S] https://www.techplained.com/qwen-3-5-apple-silicon ; pp assumed | ~4.9 |

Other reference points from secondary sources (not validated by me):

| Profile | Datapoint | Source |
|---|---|---|
| Apple M3 Ultra | Qwen3.5-9B Q4_K_M: 1010 tok/s prompt processing, 77.8 tok/s generation under llama.cpp; Ollama matches within 0.1 tok/s; MLX path 90-107 tok/s generation [S] | https://insiderllm.com/guides/qwen35-mac-mlx-vs-ollama/ (summary via search; exact table not re-verified) |
| RTX 3060 12 GB | Gemma 4 26B-A4B Q4_K_M ~22-32 tok/s with CPU offload; prefill ~365 tok/s [S, blogs disagree: another says 12-18] | https://specpicks.com/reviews/qwen36-35b-a3b-vs-gemma4-26b-a4b-12gb-rtx-3060-2026 |
| RTX 3090 Ti | Qwen3.5-9B UD-Q4_K_XL ~119 tok/s [S] | https://benchmarklist.com/benchmarks/localmaxxing/ |
| Laptop CPU-only (AMD, 32 GB LPDDR5) | Gemma 4 26B ~10.5 tok/s [S, one user] | https://dev.to/carryologist/model-showdown-round-3-ditching-ollama-in-favor-of-llamacpp-5g8n |

These are blog-grade figures. The MoE advantage is real in principle (3.8B active parameters for Gemma 4 26B-A4B [P] https://ai.google.dev/gemma/docs/core/model_card_4) but memory residency still needs 16-19 GB.

Reference points from secondary sources (not validated by me), for the other profiles:

| Profile | Datapoint | Source |
|---|---|---|
| Apple M3 Ultra | Qwen3.5-9B Q4_K_M: 1010 tok/s prompt processing, 77.8 tok/s generation under llama.cpp; Ollama matches within 0.1 tok/s; MLX path 90-107 tok/s generation [S] | https://insiderllm.com/guides/qwen35-mac-mlx-vs-ollama/ (summary via search; exact table not re-verified) |
| Apple Mac mini M4 32 GB | Qwen3.5-4B Q4_K_M ~35 tok/s decode [S] | https://www.techplained.com/qwen-3-5-apple-silicon |
| RTX 3060 12 GB | Gemma 4 26B-A4B Q4_K_M ~22-32 tok/s with CPU offload; prefill ~365 tok/s [S, blogs disagree: another says 12-18] | https://specpicks.com/reviews/qwen36-35b-a3b-vs-gemma4-26b-a4b-12gb-rtx-3060-2026 |
| RTX 3090 24 GB | Gemma 4 26B-A4B Q4_K_XL 128 tok/s vs Qwen3.6-27B Q4_K_M 41 tok/s [S] | https://insiderllm.com/pdfs/wicked-fast-gemma-4-26b-a4b-vs-qwen-3-6-27b-rtx-3090.pdf |
| RTX 3090 Ti | Qwen3.5-9B UD-Q4_K_XL ~119 tok/s [S] | https://benchmarklist.com/benchmarks/localmaxxing/ |
| Laptop CPU-only (AMD, 32 GB LPDDR5) | Gemma 4 26B ~10.5 tok/s [S, one user] | https://dev.to/carryologist/model-showdown-round-3-ditching-ollama-in-favor-of-llamacpp-5g8n |

These are blog-grade figures. The MoE advantage is real in principle (3.8B active parameters for Gemma 4 26B-A4B [P] model card) but memory residency still needs 16-19 GB.

---

## 7. Cost table for LLM-heavy indexing

### 7.1 Assumptions (explicit)

- One LLM call per chunk. Variant A: 800 input + 100 output tokens, no caching. Variant B: same plus a **5,000-token document prefix cached**; 5,000-token documents split into ~6 chunks of ~800 tokens, so 1 cache write + 5 cache reads per document (cache write amortized over 6 calls).
- Prices exactly as in section 6.1. Cache write 1.25x base (5 minute TTL) and read 0.1x for Claude [P] https://platform.claude.com/docs/en/build-with-claude/prompt-caching . For non-Anthropic providers cache-write premium is assumed zero (implicit caching), which is an **assumption**.
- Wall-clock for Anthropic from the documented per-minute limits for Haiku 5.5 [P] https://platform.claude.com/docs/en/api/rate-limits : Start 4,000 RPM / 2M ITPM / 400K OTPM; Build 10,000 / 5M / 1M; Scale 13,000 / 10M / 2M. ITPM counts only uncached input and cache writes. Ramp limits can throttle a cold start of a bulk job. Batch API has no ramp limit, up to 100,000 requests per batch and 200K-500K requests in queue depending on tier [P]; "most batches complete within 1 hour", batches expire after 24 hours, and requests expiring are not billed [P] https://platform.claude.com/docs/en/build-with-claude/batch-processing .
- Free-tier wall-clock uses the published or reported daily limits in 6.1 and is flagged accordingly.
- Local wall-clock uses [M] numbers from section 6.4 where measured, and is labelled estimate otherwise. Local cost is $0 marginal (electricity ignored).

### 7.2 Variant A (800 in + 100 out, no cache): dollars

| Model | 10k | 100k | 1M | with Batch (-50%) 1M |
|---|---|---|---|---|
| **Claude Haiku 5.5** | $1.30 | $13.00 | $130.00 | $65.00 |
| gpt-5-nano | $0.80 | $8.00 | $80.00 | $40.00 |
| gpt-6-luna | $1.30 | $13.00 | $130.00 | $65.00 |
| Gemini 3.1 Flash-Lite | $3.50 | $35.00 | $350.00 | $175.00 |
| Gemini 3.5 Flash-Lite | $4.90 | $49.00 | $490.00 | $245.00 |
| DeepSeek flash (peak / off-peak) | $3.60 / $1.80 | $36 / $18 | $360 / $180 | n/a (off-peak is the discount) |
| Mistral Small 4 [S price] | $1.80 | $18.00 | $180.00 | $90.00 |
| **Best free tier** (Mistral free mode, if 1B tok/month and 1 RPS hold [S]) | $0 | $0 | $0 | n/a |
| Local on any profile | $0 | $0 | $0 | n/a |

### 7.3 Variant B (5k cached prefix + 800 in + 100 out): dollars

| Model | 10k | 100k | 1M | same without cache (1M) |
|---|---|---|---|---|
| **Claude Haiku 5.5** (sync) | $2.76 | $27.58 | $275.83 | $630 |
| Claude Haiku 5.5 (Batch + cache) | $1.38 | $13.79 | $137.92 | $315 |
| gpt-5-nano | $1.43 | $14.25 | $142.50 | $330 |
| gpt-6-luna | $2.55 | $25.50 | $255.00 | $630 |
| Gemini 3.1 Flash-Lite | $6.62 | $66.25 | $662.50 | $1,600 |
| DeepSeek flash (peak / off-peak) | $6.35 / $3.18 | $63.5 / $31.8 | $635 / $318 | $1,860 / $930 |
| Free tier / local | $0 | $0 | $0 | |

Notes: Caching on Haiku 5.5 cuts the uncached 5.8k-token call from $630 to $276 per 1M calls (-56%); the absolute amounts are modest because the base input price is only $0.10/M. For one 5k doc with only a few chunks, a cache write at 1.25x is a net loss unless >=2 calls hit the same prefix within the 5-minute TTL.

### 7.4 Wall-clock

| Executor | 10k | 100k | 1M | Basis |
|---|---|---|---|---|
| Haiku 5.5 sync, Start tier, Variant A | ~4 min | ~40 min | ~6.7 h | min(RPM 4000, ITPM 2M/800=2,500/min, OTPM 400K/100=4,000/min) [calc from P limits] |
| Haiku 5.5 sync, Build tier, A | ~2 min | ~16 min | ~2.7 h | 6,250 calls/min |
| Haiku 5.5 sync, Scale tier, A | ~1 min | ~8 min | ~1.3 h | 12,500 calls/min |
| Haiku 5.5 sync, Start / Build / Scale, **Variant B** | 8 / 3 / 2 min | 82 / 33 / 16 min | 13.6 / 5.4 / 2.7 h | ITPM counts 800 + 5000/6 = 1,633 uncached/write tokens per call |
| Haiku 5.5 **Batch** | typically <1 h per batch (max 24 h, then expires unbilled) [P] | same; 100k requests per batch max | 10 batches of 100k; queue limit 200K-500K by tier, so submit in waves | not constrained by ITPM/OTPM; ramp limits do not apply [P] https://platform.claude.com/docs/en/api/rate-limits |
| Best free tier (500 RPD Gemini, [S]) | 20 days | 200 days | 5.5 years | not viable |
| Best free tier (Mistral 1 RPS, [S, unverified]) | 2.8 h | 28 h | 11.6 days | RPS cap |
| **Local CPU-only 16 GB** (Qwen3.5-2B, measured) | 2.8-6 days | 28-60 days | 280-600 days | [M] 24-52 s/call, sequential |
| Local CPU-only (Gemma 4 E4B, measured) | 4.3 days | 43 days | 434 days | [M] 37.5 s/call |
| Local GPU 8-12 GB (9B Q4) | ~8 h | ~3.4 days | ~34 days | estimate, 2.9 s/call, sequential |
| Local 24 GB GPU (Gemma 4 26B-A4B) | ~2.9 h | ~29 h | ~12 days | estimate, 1.0 s/call |
| Local Apple Silicon (M4-class, 4B) | ~13.5 h | ~5.6 days | ~56 days | estimate, 4.9 s/call |

### 7.5 Local wall-clock details

Sequential single-stream latency from section 6.4: `800/pp + 100/tg`. With the 5k-token cached prefix (llama.cpp reusing the KV prefix across the ~6 chunks of one document), per-call cost becomes `(5000/6 + 800)/pp + 100/tg`; without KV reuse it is `5800/pp + 100/tg`.

| Profile | Variant B with prefix reuse: 10k / 100k / 1M | Variant B without reuse (s/call) |
|---|---|---|
| CPU Qwen3.5-2B [M] | 4.0 d / 40 d / 404 d (34.9 s/call) | 89 |
| CPU Gemma 4 E4B [M] | 6.7 d / 67 d / 671 d (58 s/call) | 160 |
| GPU 12 GB, 9B [estimate] | 9.2 h / 3.8 d / 38 d | 5.4 |
| GPU 24 GB, 26B-A4B [estimate] | 3.7 h / 37 h / 15 d | 2.7 |
| Apple M4-class, 4B [estimate] | 19 h / 8 d / 80 d | 17.4 |

Concurrency: a llama.cpp/Ollama server with several parallel slots increases GPU throughput (assumed up to ~3-4x on GPUs; not measured) but gives little on a 4-core CPU where the model is already bandwidth/compute-bound. **Conclusion: per-chunk LLM calls at 100k-1M chunks are not practical on any local profile below a 24 GB GPU; local LLMs are for query-time roles, small corpora (<=10k chunks), or a selective subset of chunks. At 1M chunks, Haiku 5.5 on Batch ($65, typically <1 h per batch up to 24 h [P] https://platform.claude.com/docs/en/build-with-claude/batch-processing) beats every local profile on both time and effort.**

---

## 8. Vision and document models (optional ingestion)

### 8.1 Hosted vision cost per image

| Provider | Token rule | Cost for a 1000x1000 image | Source |
|---|---|---|---|
| Claude (all current models) | ceil(w/28) x ceil(h/28) visual tokens; standard tier max 1,568 tokens (1,568 px long edge); Claude 4.7+ high-res max 4,784 tokens | **1,296 tokens = $0.13 per 1,000 images at Haiku 5.5 ($0.10/M)**; 2000x1500 = 1,564 (std) / 3,888 (high-res) tokens | [P] https://platform.claude.com/docs/en/build-with-claude/vision |
| Gemini | 258 tokens if both sides <=384 px; else 768x768 tiles at 258 tokens each (crop unit = floor(min(w,h)/1.5)) | 960x540 = 6 tiles = 1,548 tokens; at Flash-Lite 3.1 $0.25/M ~ $0.39 per 1,000 images | [P] https://aistudio.google.com/docs/image-understanding |
| Mistral OCR 4.1 | $4 per 1,000 pages ($2 batch); $5 per 1,000 annotated pages | | [S] https://www.activepieces.com/blog/mistral-ocr-pricing-2026-cost-per-1000-pages (Mistral docs page lists no prices) |

### 8.2 Local VLMs and document models

| Model | License | Size | What it does | CPU feasibility | Source |
|---|---|---|---|---|---|
| **granite-docling-258M** | **Apache-2.0** | 258M (SigLIP2 + 165M Granite LLM) | page -> DocTags (tables TEDS 0.97, equations, code, layout); OCR edit distance 0.45 | card gives no CPU numbers [P]; 258M should be feasible but seconds-per-page on CPU is unverified [U] | [P] https://huggingface.co/ibm-granite/granite-docling-258M |
| SmolDocling-256M-preview | (card returned 401 on fetch) [U] | 256M | predecessor; granite-docling is better on every card metric | | https://huggingface.co/ibm-granite/granite-docling-258M |
| Florence-2-base | MIT | 0.23B | OCR, captioning, detection; needs `trust_remote_code` | CPU OK for small images [U] | [P] https://huggingface.co/microsoft/Florence-2-base |
| moondream2 | Apache-2.0 | 2B | captioning, VQA, detection; "latest is Moondream 3 (Preview)" | | [P] https://huggingface.co/vikhyatk/moondream2 |
| MiniCPM-V 4.7 (1B and 35B-A3B MoE) | Apache-2.0 (code and weights) | 1B / 35B-A3B | general VLM; **GGUF weights support CPU inference**; MiniCPM-OCR suite announced 2026-10-28 | llama.cpp guide exists; no CPU benchmarks on page | [P] https://github.com/OpenBMB/MiniCPM-V |
| Qwen3.5 (any size >=2B) / Gemma 4 / Ministral 3 | Apache-2.0 | | natively multimodal; OCRBench 85.0 for Qwen3.5-4B [V] | | [P] model cards above |
| PaddleOCR-VL (0.9B) | Apache-2.0 [S, mirror] | 0.9B | document parsing VLM | install guidance is GPU-oriented; CPU unconfirmed [U] | [S] https://cnb.cool/ai-models/PaddlePaddle/PaddleOCR-VL |
| Surya 2.5 | code Apache-2.0; **weights restricted** (<$5M funding/revenue free) | | 4.5 pages/s on H100; ~0.2 pages/s on M4 Max via llama.cpp Metal | not CPU-friendly | [P] https://github.com/datalab-to/surya |

### 8.3 OCR engines

| Engine | License | CPU speed evidence | Notes | Source |
|---|---|---|---|---|
| **RapidOCR** (ONNX Runtime / OpenVINO) | Apache-2.0 code; PaddleOCR-derived models Apache-2.0 | ~0.21 s for an 800x600 invoice on Apple-M CPU [S, Codesota March 2026] | `pip install rapidocr onnxruntime`; wheels resolve on Py3.14 Windows [M]; struggled with word spacing [S] | [P] https://github.com/RapidAI/RapidOCR ; [S] https://codesota.com/ocr/best-for-python |
| Tesseract 5 | Apache-2.0 [S] | ~0.16 s same test; 671 ms median on SROIE receipts [S] | separate system binary; `pytesseract` wheel only a wrapper | [S] https://www.llamaindex.ai/blog/best-ocr-libraries-for-developers , https://imagetotable.ai/de/references/traditional-ocr-vs-document-parsing-vlm |
| PaddleOCR | Apache-2.0 [S] | 297 ms median (SROIE), 4.85 s on the Codesota invoice [S, conflicting] | **paddlepaddle has no Py3.14 wheel** [M] | same |
| EasyOCR | Apache-2.0 [S] | 414 ms median / 0.66 s [S] | torch-based | same |
| docTR | Apache-2.0 [S] | 109 ms median, best accuracy among classic engines in one vendor test [S] | pulls heavy deps [M] | https://imagetotable.ai/de/references/traditional-ocr-vs-document-parsing-vlm |
| Surya | see above | 2.7 s per page (Surya2, CPU) [S] | weights restricted | |

All OCR speed numbers are from vendor/blog tests with different images and hardware [S]; none were measured on the reference machine.

**Recommendation**: default OCR = **RapidOCR** (Apache-2.0, ONNX, no torch). Optional layout/table/formula conversion = **granite-docling-258M** (Apache-2.0). Hosted fallback = Haiku 5.5 vision at ~$0.13 per 1,000 1000x1000 images, or Mistral OCR at $4 per 1,000 pages [S].

### 8.4 Visual document retrievers (ColPali family)

| Model | License | Notes | Source |
|---|---|---|---|
| ColPali v1.3 | adapters MIT; **PaliGemma/Gemma backbone terms** | 3B | [P] https://huggingface.co/vidore/colpali-v1.3 |
| ColQwen2.5 v0.2 | adapters MIT; **Qwen2.5-VL-3B under Qwen Research License** | 3B | [P] https://huggingface.co/vidore/colqwen2.5-v0.2 |
| colSmol-256M | adapters MIT on SmolVLM-256M (Apache) | smallest; English-centric; embeddings differ between sentence-transformers config and colpali-engine | [P] https://huggingface.co/vidore/colSmol-256M |
| ColQwen3.5-4.5B-v3 (community) | license not stated in results [U] | #3 on ViDoRe v3 at release, #6 by 2026-04-20 | [S] https://huggingface.co/athrael-soju/colqwen3.5-4.5B-v3 |
| Nemotron ColEmbed V2 8B | license [U] | #1 ViDoRe V3 avg NDCG@10 63.42 (2026-02-03) | [S] https://arxiv.org/html/2602.03992v1 |
| EmbeddingGemma 2 | Apache-2.0 | embeds text+images in one space: MMEB-v2 VisDoc 67.84 [V] | [P] https://huggingface.co/google/embeddinggemma-2 |
| Gemini Embedding 2 (API) | n/a | PDF pages (<=6/request) and images embedded into the same space as text | [P] https://aistudio.google.com/docs/embeddings |

Storage warning: a multi-vector page index is ~10-20 GB at 1M items even for small token dims (section 11). For a CPU-only plugin, **OCR-then-text is the default; visual retrieval is an opt-in GPU/API feature**. EmbeddingGemma 2 or Gemini Embedding 2 give a single-vector multimodal path that avoids multi-vector storage.

---

## 9. Entity recognition without an LLM

| Tool | License | Size | Quality evidence | CPU throughput | Source |
|---|---|---|---|---|---|
| spaCy 3.8.18 + en_core_web_sm | MIT (lib and model) | 12 MB | NER F 84.33 [V] | not listed for sm | [P] https://pypi.org/project/spacy/ , https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0 |
| en_core_web_lg | MIT | | NER 85.5 (OntoNotes dev) | **10,014 words/s CPU** | [P] https://spacy.io/usage/facts-figures |
| en_core_web_trf | MIT | 436 MB | NER 89.8-89.93 | 684 words/s CPU (3,768 GPU) | [P] same + https://github.com/explosion/spacy-models/releases/tag/en_core_web_trf-3.8.0 |
| **GLiNER** (gliner_small-v2.5, gliner_medium-v2.1 209M) | **Apache-2.0** | ~0.2B | zero-shot arbitrary labels; "optimized to run on CPUs" (no figures) | [U] | [P] https://github.com/urchade/GLiNER , https://huggingface.co/urchade/gliner_medium-v2.1 |
| GLiNER2 (fastino) | Apache-2.0 | 205M | NER + classification + structured extraction (`extract_json`) + relations; "CPU first" claim | [U] | [P] https://huggingface.co/fastino/gliner2-base-v1 |
| GLiNER multitask (knowledgator) | Apache-2.0 | n/s | NER, relation extraction (label form "Microsoft <> founder"), summarization, QA | [U] | [P] https://huggingface.co/knowledgator/gliner-multitask-large-v0.5 |
| GLiNER RelEx / bi-encoder variants | Apache-2.0 (repo) | | listed in repo | [U] | [P] https://github.com/urchade/GLiNER |
| GLiREL | **CC BY-NC-SA 4.0** | n/s | none on card | [U] | [P] https://huggingface.co/jackboyla/glirel-large-v0 |
| ReLiK | **CC BY-NC-SA 4.0** | | | timings on RTX 4090 only | [P] https://github.com/SapienzaNLP/relik |

Recommendation: **spaCy `sm`/`lg` for fast typed NER (PERSON/ORG/GPE) as the always-on pass, GLiNER small/medium (or GLiNER2) for domain labels, and an LLM (Haiku 5.5 with structured outputs) only for relations.** No permissive, CPU-proven relation extractor was found: GLiNER2/multitask can do relation extraction but no accuracy or CPU numbers were located [U]; GLiREL and ReLiK are non-commercial.

---

## 10. Provider abstraction and hardware detection

### 10.1 Provider layer options

| Option | License | Pros | Cons | Source |
|---|---|---|---|---|
| **Native Anthropic SDK + OpenAI-compatible HTTP client (own thin adapter)** | MIT / Apache-style SDK licenses | full Claude features (caching, Citations, Batch, structured outputs, thinking); one OpenAI-compatible adapter covers Ollama, vLLM, llama-server, OpenRouter, Groq, Cerebras, Mistral, DeepSeek, Gemini's OpenAI endpoint | you maintain 2 adapters | [P] https://platform.claude.com/docs/en/api/openai-sdk (compat layer limits), https://docs.ollama.com/api/openai-compatibility |
| Anthropic's OpenAI-SDK compat layer | | one client for all | **no prompt caching, `strict` ignored, no file/audio inputs, `json_object` rejected (only `json_schema` strict)**; Anthropic says it is "not considered a long-term or production-ready solution for most use cases" | [P] same |
| **any-llm (Mozilla AI)** | Apache-2.0 [P] https://github.com/mozilla-ai/any-llm | uses official provider SDKs, no proxy; Python 3.11+; installs on Py3.14 [M] (any-llm-sdk 1.50.0) | embeddings and structured-output coverage not described on the repo page [U]; smaller community (2.3k stars at crawl) | [P] |
| LiteLLM | license text not shown on the fetched page [U] (commonly MIT with a separate commercial license for some features) | 100+ providers, embeddings and rerank endpoints (Cohere, Voyage, Jina, Ollama...) | **PyPI supply-chain compromise 2026-03-24 (1.82.7/1.82.8)**; heavy dependency tree (aiohttp, tiktoken, boto3...) | [P] https://github.com/BerriAI/litellm ; [S] https://www.netspi.com/blog/executive-blog/ai-ml-pentesting/litellm-supply-chain-compromise/ |
| Ollama Python/HTTP API | MIT [U] | local embeddings + chat + structured `format`; OpenAI-compatible `/v1/chat/completions`, `/v1/embeddings`, `/v1/responses` (stateless) | cloud API lacks structured outputs; `tool_choice` not supported | [P] https://docs.ollama.com/api/openai-compatibility , https://docs.ollama.com/capabilities/structured-outputs |

**Recommendation**: define a small internal `LLMProvider` / `EmbeddingProvider` / `Reranker` protocol; ship two real adapters: (1) **native Anthropic SDK** (default), (2) **generic OpenAI-compatible** (base_url + key + model) that covers Ollama/llama.cpp server/Gemini/OpenAI/Groq/Cerebras/Mistral/DeepSeek/OpenRouter. Offer any-llm as an optional extra. Avoid hard-depending on LiteLLM in a tool that stores API keys. (Author's recommendation, based on the sources above.)

### 10.2 Hardware detection (design guidance)

| Signal | How | Notes |
|---|---|---|
| RAM, cores | `psutil.virtual_memory()`, `os.cpu_count()` | psutil 7.2.2 wheel on Py3.14 Windows [M] |
| CPU ISA (AVX2, AVX-512, VNNI, AMX) | `py-cpuinfo` flags | decides int8 ONNX vs fp32; llama.cpp ships per-ISA CPU backends (haswell, icelake, alderlake, cascadelake... DLLs in b12381) [M] |
| NVIDIA GPU + VRAM | `nvidia-ml-py` (pynvml) or `nvidia-smi --query-gpu=name,memory.total` without importing torch | avoids pulling torch just to probe |
| Apple Silicon | `platform.machine() == "arm64"` and `platform.system() == "Darwin"`; unified memory size from `psutil` | MLX build tags exist in Ollama (qwen3.5:*-mlx, gemma4:*-mlx) [P] https://ollama.com/library/qwen3.5 |
| ONNX Runtime providers | `onnxruntime.get_available_providers()` | CUDA/DirectML/CoreML presence |
| Installed local servers | probe `http://localhost:11434/api/tags` (Ollama) and `/api/ps` | reuses user's Ollama models instead of downloading |
| Intel iGPU (reference machine) | OpenVINO `Core().available_devices` | OpenVINO 2026.4.1 wheel installs on Py3.14 [M]; iGPU speedup for this machine not measured [U] |

Profile mapping (author's design): `cpu16` (RAM<=16 GB, no GPU), `gpu12` (VRAM 8-12 GB), `gpu24` (VRAM >=20 GB), `apple` (arm64 Darwin, unified RAM 16-64 GB). Choose int8 ONNX for CPU; bf16/fp16 for GPU; MLX/Ollama for Apple. A per-profile **benchmark-on-first-run** (e.g., embed 64 sample passages) is cheap and gives a measured ETA instead of a guessed one; given the 10-35 hour estimates at 1M chunks, showing a real ETA matters.

---

## 11. Storage implications at 1M chunks

### 11.1 Bytes per vector and totals (computed)

| Dim | fp32 | fp16 | int8 | binary (1 bit/dim) |
|---|---|---|---|---|
| 256 | 1.02 GB | 0.51 GB | 0.26 GB | 32 MB |
| 384 | 1.54 GB | 0.77 GB | 0.38 GB | 48 MB |
| 768 | 3.07 GB | 1.54 GB | 0.77 GB | 96 MB |
| 1024 | 4.10 GB | 2.05 GB | 1.02 GB | 128 MB |
| 1536 | 6.14 GB | 3.07 GB | 1.54 GB | 192 MB |
| 3072 | 12.29 GB | 6.14 GB | 3.07 GB | 384 MB |

Plus index overhead: HNSW (M=16) roughly 128-200 bytes per vector for links (author's estimate [U]) i.e. ~0.13-0.2 GB per 1M. Multi-vector (ColBERT-style) at ~180 tokens/chunk x 128 d: ~23 GB int8 / ~46 GB fp16; at 64 d (mxbai-edge-colbert) ~11.5 GB int8 [calc].

At 1M chunks and 16 GB of RAM, **384d int8 (0.38 GB) or 768d int8 (0.77 GB) fits comfortably in memory; 1024d fp32 (4.1 GB) fits but leaves less headroom**; binary + int8 rescoring pipelines reduce memory to ~100-130 MB (binary) with disk-resident int8.

### 11.2 Reported quality loss

| Technique | Reported effect | Source |
|---|---|---|
| int8 scalar quantization (mxbai-embed-large-v1) | ~97% of fp32 retrieval (52.79 vs 54.39); ~99% with rescoring (4-5x multiplier); 3.7x mean CPU speedup | [V] https://huggingface.co/blog/embedding-quantization |
| binary (mxbai-large) | 96.45% with rescoring (92.5% without); 24.8x mean speedup, 32x smaller | same |
| binary on weaker/low-dim models | e5-base-v2 74.8%; nomic-v1.5 87.7%; all-MiniLM-L6 93.8% (noisy) | same |
| binary on GTE-ModernBERT | 98% (0.670 vs 0.685 nDCG@10) in Vespa test; E5-small-v2 87% | [V] https://blog.vespa.ai/embedding-tradeoffs-quantified/ |
| Matryoshka truncation, general | 98.37% retained at 8.3% of dimensions (MRL model) vs 96.46% (non-MRL) | [V] https://huggingface.co/blog/matryoshka |
| nomic-embed-text-v1.5 MRL | MTEB 62.28 @768 -> 61.04 @256 -> 59.34 @128 -> 56.10 @64 | [V] https://huggingface.co/nomic-ai/nomic-embed-text-v1.5 |
| EmbeddingGemma 1 MRL | MTEB Eng v2 69.67 @768, 69.18 @512, 68.37 @256, 66.66 @128 | [V] https://huggingface.co/google/embeddinggemma-300m |
| Granite 311M-ML MRL | code score 63.8 @768 -> 63.4 @256 -> 62.3 @128 | [V] https://huggingface.co/blog/ibm-granite/granite-embedding-multilingual-r2 |
| arctic-embed-m-v2.0 | MTEB-R 55.4 @768 -> 54.4 @256 (~1.8% drop) | [V/S] https://huggingface.co/Snowflake/snowflake-arctic-embed-m-v2.0 |
| Hybrid lexical+dense | +3-5 points nDCG@10 average over semantic-only | [V] https://blog.vespa.ai/embedding-tradeoffs-quantified/ |

Practical default: **store int8 (rescore with fp32 top-k only for tiny corpora), truncate MRL models to 256-512 dims, binary + int8 rescoring for the 1M tier.** Models without MRL (Granite small, 97M multilingual, MiniLM, bge-small) can only be compressed by quantization, not truncation; the 97M multilingual card explicitly shows no Matryoshka support [P] https://huggingface.co/ibm-granite/granite-embedding-97m-multilingual-r2 .

---

## 12. Vendor-reported vs independently measured

| Claim | Status |
|---|---|
| All MTEB / BEIR / CoIR / MMTEB / ViDoRe figures in the tables | **Vendor-reported [V]**; none reproduced here. Granite R2 and Qwen3 tables compare themselves with competitors using their own harness |
| H100 throughput (Granite 2,534 docs/s etc.) | Vendor-reported on GPU; says nothing about CPU |
| Intel Xeon 4x int8 speedup, <1.6% retrieval loss | Vendor-reported (Intel) |
| Vespa binary/int8 numbers | Third-party engineering blog (Vespa), self-run; closest to independent |
| HF embedding-quantization table | Authors (HF/mixedbread) self-run |
| Anthropic contextual retrieval 35/49/67% | Vendor-reported, Claude 3 Haiku era |
| Voyage claim of +6.76% vs contextual retrieval | Vendor-reported |
| OCR speed rankings (Codesota, imagetotable.ai) | Third-party blogs; one is a vendor product page; conflicting |
| llama.cpp tok/s on 3060/3090/M-series | Community blogs [S]; mutually inconsistent |
| **Python 3.14 / Windows wheel availability** | **Measured [M]** (`pip --dry-run --only-binary=:all:`) |
| **CPU embedding / rerank / LLM throughput on i7-1065G7** | **Measured [M]** under some background CPU load (see 3.4 caveat) |
| Prices (Anthropic given; Voyage, Gemini, OpenAI, DeepSeek) | Read from vendor pricing pages [P] on 2026-11-14 |
| Cohere, Jina, Mistral (small, embed, OCR) prices | Secondary only [S] |

---

## 13. Design implications (synthesis)

1. **Tiered embedding strategy**: static model (potion) can index 1M chunks in ~17 minutes on the reference CPU [M], giving immediate keyword-ish semantic search; a transformer embedder (Granite small/97M) refines in the background and is resumable. Re-ranking is optional and query-time only.
2. **Contextualization is the only LLM-heavy indexing step worth defaulting on**, and at Haiku 5.5 prices it is ~$130 per 1M chunks (or ~$65 on Batch). Because the Anthropic tool chain supports Batch + caching, make it an explicit opt-in with a cost preview.
3. **Make quantization a first-class index parameter** (int8 default, binary+rescore for the 1M tier) and **store the MRL-truncation dimension in the index metadata**.
4. **Do not bundle any model**; download on first use with a license check against an allowlist (Apache-2.0, MIT, BSD) and surface a warning for user-selected restricted models (CC BY-NC, Gemma terms, Llama, Qwen Research, LFM Open, Surya weights).
5. **Use native SDK for Claude** (caching, Citations, Batch, structured outputs) and one OpenAI-compatible adapter for everything else; skip LiteLLM as a hard dependency.
6. **Avoid dependencies without Py3.14 wheels** (llama-cpp-python, hnswlib, paddlepaddle); prefer ONNX Runtime, FastEmbed-style loaders, `usearch`/`faiss-cpu`/`sqlite-vec`/`lancedb` which do resolve [M].

---

## 14. Claims I could not verify

1. Gemini free-tier per-model limits (not published on docs pages; "500 RPD for 3.5 Flash-Lite" is a single third-party guide).
2. Mistral free mode "1 billion tokens/month, 1 RPS" (secondary; Mistral help-center page returned 404; docs say limits shown only in the console).
3. Mistral Small 4 prices ($0.15/$0.60), mistral-embed and codestral-embed prices, Mistral OCR 4.1 price ($4/$2 per 1,000 pages): all secondary.
4. Cohere Embed 4/5 and Rerank prices (Cohere's pricing page lists none); Jina API prices and free token amounts (aggregator sources conflict: 10M vs 1M).
5. Whether Ollama's `format` JSON schema is grammar-constrained decoding (docs do not say).
6. Schema-compliance rates for any small local model or any API model (nothing independent found).
7. CPU latency for granite-docling-258M, Florence-2, PaddleOCR-VL, MiniCPM-V 1B.
8. License of Granite 4.1/4.2, SmolLM3, ColQwen3.5-4.5B-v3, Nemotron ColEmbed V2, SmolDocling (401), and the Llama license position (not researched in depth).
9. Whether MS MARCO-trained cross-encoders (ms-marco-MiniLM) are safe to redistribute in a commercial setting; whether gte-reranker-modernbert / bge-reranker-v2-m3 avoid MS MARCO.
10. bge-m3 parameter count (not on card; widely reported ~568M but not verified), voyage-4 family quality scores (none on the nano card).
11. HNSW per-vector link overhead (estimate) and Anthropic Batch completion-time guarantee (not re-read in this pass).
12. Arctic-embed-m-v2.0 MTEB-R 55.4/54.4: from a search-engine summary of the card and arXiv paper (0.554/0.549), not read from the card text directly.
13. Third-party tokens/second for Apple Silicon and discrete GPUs (blog-grade, inconsistent); my GPU/Apple wall-clock estimates in 6.4/7.5 combine those with assumed prefill speeds.
13b. My own CPU measurements are single-run on a loaded desktop (llama.cpp repeat runs varied 2x); int8/OpenVINO paths for Granite and any Qwen3-Reranker CPU latency were not measured; "Qwen3.5 is poorly optimized on CPU in llama.cpp b12381" is an inference from Gemma 4 E4B outrunning Qwen3.5-2B, not verified.
14. Existence of a CPU-proven, permissively licensed relation extractor (not found).
15. OpenVINO iGPU speedups on the reference machine (not measured).

---

## 15. Installed / downloaded on this machine (for cleanup)

Nothing below has been deleted by this report. Exception, disclosed honestly: **before** the coordinator's wrap-up message I had already deleted three directories of my own, `scratchpad\ggufs` (~9 GB of GGUF weights: Qwen3.5-2B, Qwen3.5-4B, Gemma 4 E4B Q4_K_M), `scratchpad\hf_home` (the isolated Hugging Face cache holding the potion, Granite, gte-modernbert, Qwen3-Embedding and cross-encoder torch weights) and `scratchpad\llama_bin` (the llama.cpp b12381 Windows CPU zip and extracted binaries, ~25 MB zip). Those no longer exist. No other downloads or installs were started after the wrap-up request.

Scratchpad root: `C:\Users\<user>\AppData\Local\Temp\claude\<id>\b10670c3-58fc-4e7c-ba09-f125f51742b9\scratchpad\` (shared with other sessions; only the items named here are mine).

| Item | Full path | Approx. size | Notes |
|---|---|---|---|
| Virtual environment (Python 3.14.4) with fastembed 0.9.1, model2vec 0.10.0, sentence-transformers 6.3.0, torch 2.15.0+cpu, onnxruntime 1.32.0, openvino 2026.4.1, flashrank 0.2.10 and dependencies | `...\scratchpad\venv_dir\v314\` (parent `venv_dir\`) | ~1.37 GB | mine; safe to delete |
| FastEmbed model cache (bge-reranker-base 1.08 GB, bge-base-en-v1.5-onnx-Q 208 MB, nomic-embed-text-v1.5 132 MB, arctic-embed-s 128 MB, jina-reranker-v1-tiny-en 128 MB, ms-marco-MiniLM-L-12 128 MB, ms-marco-MiniLM-L-6 87 MB, all-MiniLM-L6-v2-onnx 87 MB, bge-small-en-v1.5-onnx-Q 64 MB) | `C:\Users\<user>\AppData\Local\Temp\fastembed_cache\` | ~2.0 GB | all entries are timestamped inside my run window, so mine; the directory could be shared if another session also uses FastEmbed |
| pip download cache | `C:\Users\<user>\AppData\Local\pip\cache\` | ~1.4 GB | shared with other pip users/sessions; mine in part (torch, openvino, onnxruntime, etc.) |
| Benchmark scripts and outputs | `...\scratchpad\bench_embed.py`, `bench_rerank.py`, `costs.py`, `local_wc.py`, `run_all.sh`, `results.jsonl`, `run.log`, `pip1.log`, `pip1.err`, `llama_Qwen3.5-2B-Q4_K_M.json`, `llama_Qwen3.5-4B-Q4_K_M.json`, `llama_gemma-4-E4B-it-Q4_K_M.json` | <0.1 MB total | mine; `results.jsonl` and the three `llama_*.json` hold the raw measurements quoted in sections 3.4, 5.2, 6.4 |
| Tool-result dumps written by the harness (WebFetch/PDF) | `C:\Users\<user>\.claude\projects\c--Users-<user>-AIAgents-RetrellysRAG\b10670c3-58fc-4e7c-ba09-f125f51742b9\tool-results\` | small (a few MB; includes one 2.7 MB PDF) | harness-managed |
| Not mine (do not delete on my account) | `C:\Users\<user>\.cache\huggingface\` (~871 MB; mostly dated before this session plus docling models from another session), other scratchpad venvs (`v3.12`, `v3.13`, `v314`, `vdoc`, `vts`) and `bench_*` files from other sessions | | pre-existing or other sessions |

Model weights downloaded and since deleted (inside `hf_home`): potion-base-8M, potion-retrieval-32M, potion-multilingual-128M, granite-embedding-small-english-r2, granite-embedding-97m-multilingual-r2, granite-embedding-english-r2, gte-modernbert-base, Qwen3-Embedding-0.6B, ms-marco-MiniLM-L6-v2 cross-encoder, gte-reranker-modernbert-base, granite-embedding-reranker-english-r2.

Correction recorded during wrap-up: in sections 3.4 the bge-small and bge-base FastEmbed runs used FastEmbed's default quantized (int8) ONNX exports, not fp32; the tables now say so.
