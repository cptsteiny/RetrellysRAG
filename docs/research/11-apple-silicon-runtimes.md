# 11 - Runtimes for the `apple` profile (first release)

Date of research: 2026-11-20. Web only; nothing installed, downloaded or run.
Labels: **[V]** verified from a primary source (repo, model card, PyPI, official docs); **[S]** secondary (blog, search summary, community page); **[U]** unverified.

## 1. The question

Which runtime should the `apple` profile (Apple Silicon, macOS 14+, 16-64 GB) use in the first release to run Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B (or the Granite R2 alternatives), given a wheels-only base install of `onnxruntime` and `model2vec` with `torch` as an optional extra?

## 2. Conclusion first

- **Ship ONNX Runtime CPU on the `apple` profile in the first release.** The wheel is 22.5 MB, MIT, with macOS 14+ arm64 wheels for Python 3.12 and 3.13 [V]. ONNX builds of both Qwen3 models exist, with Apache-2.0 licence on the reranker card [V].
- **Qwen3 0.6B ONNX is heavy.** The embedder fp32 is about 2.4 GB, int8 614 MB, q4 914 MB [V]. The reranker has only q4 (995 MB) and a "quantized" file (1.22 GB) [V]. For the reranker, scoring works but needs a custom yes/no-logit code path (not a standard cross-encoder) [V].
- **No published throughput exists for Qwen3-0.6B on ONNX Runtime CPU or CoreML EP on M-series** (searches found none; absence of results is not proof of absence) [U]. The first release must measure it before locking defaults.
- **The CoreML EP is in the standard PyPI wheel** [V], but I found no evidence it accelerates decoder-style transformers with dynamic shapes, and the docs warn dynamic shapes hurt performance [V]. Treat it as an experiment, not a default.
- **MLX is the fastest-looking Apple path but `mlx-embeddings` is GPL-3.0** [V], so it cannot be bundled in an Apache-2.0 project; only an optional extra is possible. The core `mlx` package is MIT [V], and Qwen3 reranker/embedder MLX weights exist [V/S].
- **torch MPS** is workable (torch 2.15.0, 138.6 MB macOS arm64 wheel [V]) as the optional `torch` extra, with no Qwen3-specific MPS benchmark found [U].
- Cost of deferring Apple GPU acceleration: slower indexing with the 0.6B models, and mitigated by the model2vec static embedder for bulk indexing plus the Granite/small cheaper options on CPU (see section 8).

## 3. ONNX builds of the Qwen3 models

### 3.1 Qwen3-Embedding-0.6B

Repo: `onnx-community/Qwen3-Embedding-0.6B-ONNX` (https://huggingface.co/onnx-community/Qwen3-Embedding-0.6B-ONNX). The card's usage is Transformers.js, with `pooling: "last_token"`, normalize, and a one-sentence instruction on queries only [V]. The card shows `fp32`, `fp16`, `q8` dtype options [V]. It states no licence in the text I could read; the model is derived from Apache-2.0 Qwen3-Embedding-0.6B [S - licence of the base not re-fetched here, 03-models.md covers it]. Check the repo metadata before bundling.

Files in `onnx/` (https://huggingface.co/onnx-community/Qwen3-Embedding-0.6B-ONNX/tree/main/onnx) [V]:

| File | Size |
|---|---|
| model.onnx + model.onnx_data (fp32) | 307 MB + 2.09 GB |
| model_fp16.onnx + _data | 584 kB + 1.2 GB |
| model_int8 / model_quantized / model_uint8 | 614 MB each |
| model_q4 | 914 MB |
| model_q4f16 | 567 MB |
| model_bnb4 | 887 MB |

Other exports exist: `janni-t/qwen3-embedding-0.6b-tei-onnx` and a Microsoft "generic-cpu" ONNX on the Azure catalog (https://ai.azure.com/catalog/models/qwen3-embedding-0.6b-generic-cpu) [S, listed in search results, not opened]. No official Qwen ONNX repo was found [U]. FastEmbed's supported list was already noted as dated (no Qwen3) in 03-models.md; I did not re-check it [U].

### 3.2 Qwen3-Reranker-0.6B

Repo: `onnx-community/Qwen3-Reranker-0.6B-ONNX` (https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX) [V]. Licence Apache-2.0. It is a causal LM, not a classifier. Score = softmax over the "yes" and "no" logits at the last token position of a chat-formatted prompt; the example reads `output.logits` of shape (batch, seq, vocab) and slices the last position. The page has no Python example (JavaScript only) [V]. Files in `onnx/` (https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX/tree/main/onnx) [V]: `model_q4.onnx` 995 MB and `model_quantized.onnx` 1.22 GB. An fp16 file was deleted in a recent commit [V]; no fp32 file is listed.

Usability: scoring is usable with onnxruntime plus a tokenizer and custom prompt code. The full-vocab logits output (about 151k wide) is wasteful at every position. A third-party export `n24q02m/Qwen3-Reranker-0.6B-ONNX` has a "YesNo" variant keeping only the two logits (token ids no=2152, yes=9693) (https://b-61j.pages.dev/n24q02m/Qwen3-Reranker-0.6B-ONNX) [S, not opened; licence unverified]. Another: `shawnw3i/Qwen3-Reranker-0.6B-ONNX` [U]. The prompt template must be reproduced exactly [V for the MLX card, same applies by design].

Neither model is a drop-in for a standard cross-encoder runtime path; the plugin needs a dedicated "LM-yes/no reranker" adapter.

## 4. ONNX Runtime on macOS arm64

- **Wheel:** onnxruntime 1.32.0; `cp312` and `cp313` `macosx_14_0_arm64` wheels, 22.5 MB each [V] https://pypi.org/project/onnxruntime/#files. MIT (listed in 03-models.md [V]).
- **CoreML EP in the wheel:** the official docs say official macOS Python wheels include CoreML [V] https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html. The community `onnxruntime-silicon` project says the official wheel now covers it [S] https://github.com/cansik/onnxruntime-silicon.
- **CoreML options** [V, same doc]: `ModelFormat` NeuralNetwork (default) or MLProgram; `MLComputeUnits` ALL / CPUOnly / CPUAndNeuralEngine / CPUAndGPU; `RequireStaticInputShapes` default 0 (dynamic allowed, "may hurt performance"); `AllowLowPrecisionAccumulationOnGPU` (fp16 accumulation); `ModelCacheDirectory` (compiled model cache; no change detection). Constraints: MatMul/Gemm need constant weights in some cases, Slice parameters must be constant, pooling/Conv only 2D, Pow only float32.
- **Fit for these models:** Qwen3-0.6B is a decoder with RoPE, GQA and dynamic sequence length; quantised ops (MatMulNBits for q4, DynamicQuantizeLinear for int8) are not documented as CoreML-supported, so those graphs would fall back to CPU in pieces [U - inferred, not tested]. Apple's forums say that with flexible shapes only the default shape runs on the Neural Engine [S] https://developer.apple.com/forums/thread/724930. ORT offers `ProfileComputePlan` to see per-op placement [S].
- **Throughput:** I found no published numbers for 0.6B or ~150M embedders/rerankers on ORT CPU or CoreML EP on M1-M4 [U]. The only Intel reference in this project is 03-models.md section 3.4 (Intel i7: 149M-600M models at 0.3-0.7 passages/s). Apple Silicon CPU should be several times faster, but that is an estimate, not a measurement [U].
- Related finding: Apple Core AI exports exist (e.g. https://huggingface.co/coreai-community/Qwen3-Embedding-0.6B-CoreAI); one self-reported M4 Max GPU figure is about 25 ms per 256-token embedding (fixed-length padding) [S] https://huggingface.co/mlboydaisuke/Qwen3-Embedding-0.6B-CoreAI. It needs Apple's framework, not ORT, and a recent macOS; not pursued.

## 5. torch with MPS

- **Current torch:** 2.15.0, released 2026-10-28; macOS arm64 wheels for cp312 and cp313, `macosx_14_0_arm64`, **138.6 MB** each [V] https://pypi.org/project/torch/. Licence: BSD-style SPDX expression (BSD-3, Apache-2.0, MIT etc.), permissive [V]. Torch adds the transformers/sentence-transformers stack on top (not sized here).
- **sentence-transformers 6.3.0** supports torch, ONNX and OpenVINO backends [S, from 03-models.md] https://sbert.net/docs/sentence_transformer/usage/efficiency.html. `device="mps"` is a standard device string; I did not fetch a page confirming Qwen3 ops all run on MPS [U].
- **Published throughput:** none found for Qwen3-Embedding-0.6B on MPS vs CPU [U]. A 2026 paper (Bekko Embedding, https://arxiv.org/pdf/2607.25180) benchmarks other embedders on M4 Max MPS and says PyTorch CPU kernels were weak for ModernBERT-style models and results vary by torch version [S]. A community post says MPS wins at small batch but loses with variable-length batches unless bucketed by token count [S] https://dev.to/newtorob/your-gpu-probably-isnt-helping-your-retrieval-system-2c0n. A paper reports silent wrong results for very large matmuls on MPS (beyond 32-bit index range) [S] https://arxiv.org/pdf/2609.22991 - not a risk at embedding batch sizes, but shows MPS is less mature than CUDA.
- Stability: no first-hand stability evidence beyond the above [U].

## 6. MLX

- **`mlx`** 0.32.4 (2026-10-14), MIT, Python >= 3.10, wheels for cp310-cp315, macOS arm64 only, minimum macOS 14.0 (also 15.0 and 26.0 tags); wheels under 1 MB each (the size listed is for the thin Python wheels; the Metal backend may ship in a separate package, not checked) [V] https://pypi.org/project/mlx/.
- **`mlx-embeddings`** 0.1.0 (2026-03-24), **GPL-3.0** [V] https://pypi.org/project/mlx-embeddings/ and https://github.com/Blaizzy/mlx-embeddings. Lists Qwen3 embedding models and Qwen3-VL embedding/reranking; 454 stars, 19 open issues, no GitHub releases [V]. **Copyleft: optional extra only, and arguably should not be linked at all** (a subprocess or user-installed plug-in is the safer pattern; legal review is outside this report).
- **Weights:** many community MLX conversions of Qwen3-Embedding-0.6B (4/6/8-bit, bf16) exist, e.g. https://huggingface.co/TiGa-RCE/Qwen3-Embedding-0.6B-MLX-Q8 [S]. One conversion (oQ6) reports failing its own fidelity gate while Q8 passed [S] - quantisation quality needs checking per checkpoint. Reranker: `mlx-community/Qwen3-Reranker-0.6B-4bit`, Apache-2.0, 331-335 MB, loaded via `mlx_lm.load` with the yes/no softmax recipe (https://huggingface.co/mlx-community/Qwen3-Reranker-0.6B-4bit) [V]. `mlx-lm` licence not checked [U].
- **Throughput:** a GitHub MLX Qwen3 embedding server claims 44,000+ tokens/s for 0.6B, no methodology (https://github.com/jakedahn/qwen3-embeddings-mlx) [S, low trust]. A community benchmark gives about 2,017 prompt tokens/s at 1k context for a 4-bit DWQ build on an M4 (10-core GPU, 24 GB) (https://omlx.ai/benchmarks/xdtcoero) [S]. The two disagree by about 20x; metrics differ.
- Maturity: fast-moving; embedding support in the MLX ecosystem depends on a GPL package or hand-written code. Writing our own MLX Qwen3 forward pass using `mlx-lm` (if permissive) is possible but is new code to maintain [U].

## 7. Other options

| Option | Licence | Notes | Source |
|---|---|---|---|
| llama.cpp via `llama-cpp-python` 0.3.37 (2026-11-15) | MIT [V] | PyPI has only an sdist; Metal wheels come from a project index and list Python 3.10-3.12 only (no 3.13), or require a source build with a compiler [V]. Fails the wheels-only rule. | https://pypi.org/project/llama-cpp-python/ |
| Qwen3-Embedding-0.6B GGUF (official) | Apache-2.0 [V] | Q8_0 639 MB, F16 1.2 GB; use `--pooling last`; llama-server `--embedding` | https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF |
| Ollama | MIT [V] | External server, user-installed. `qwen3-embedding:0.6b` tag 639 MB, 32K ctx [V]; licence of the tag not shown on the page [U]. Reranking via Ollama not found [U]. Good as an opt-in "bring your own server" backend (uses Metal). | https://github.com/ollama/ollama, https://ollama.com/library/qwen3-embedding |
| Apple Core AI exports | varies | New Apple framework; community exports only [S]; skip | https://huggingface.co/coreai-community/Qwen3-Embedding-0.6B-CoreAI |

## 8. Comparison

| Runtime | Install size | Licence | Embedder / reranker | Expected speed on Apple Silicon | Maturity | Risk |
|---|---|---|---|---|---|---|
| ORT CPU (base) | 22.5 MB wheel + 0.6-1.2 GB model | MIT | Yes / yes with custom yes-no adapter | CPU class; unmeasured for Qwen3-0.6B [U] | High (runtime), medium (exports) | Heavy fp32/int8 models may be slow; reranker needs custom code; q4 CPU speed unknown |
| ORT + CoreML EP | same wheel | MIT | Possibly | Unknown; dynamic shapes and quantised ops likely partition to CPU [U] | Low for LLM-style graphs | May be slower than CPU; compile-time cost; needs per-op profiling |
| torch + MPS (extra) | ~139 MB torch + transformers etc. | BSD-style | Yes / yes (CrossEncoder or manual yes/no) | GPU class [S] | Medium-high | Variable-length batches; op fallbacks; no Qwen3 benchmark; larger install |
| MLX (`mlx` + weights) | small wheel + 0.3-0.65 GB | MIT (`mlx`) | Yes / yes | GPU class, best claims [S, unreliable] | Medium, fast-moving | Needs own glue code; `mlx-embeddings` is GPL-3.0 |
| llama.cpp (Python binding) | source build or non-PyPI wheel | MIT; GGUF Apache-2.0 | Embedder yes; reranker via yes/no logits unverified [U] | GPU class (Metal) | High (llama.cpp) | Breaks wheels-only; no 3.13 wheel |
| Ollama (external) | none in repo | MIT | Embedder yes; reranker unverified | GPU class | High | User must install and run a server |

## 9. Recommendation

1. **First release: `apple` profile = ONNX Runtime CPU, same code path as other profiles.** No new base dependency, wheel is 22.5 MB, works on 3.12 and 3.13, MIT.
2. **Defaults per profile stay tentative until measured.** Because no Qwen3-0.6B throughput on M-series CPU is published, the first task is a measured benchmark (needs user approval: roughly 3-4 GB of downloads for the int8/q4 files, about an hour). If int8 Qwen3-0.6B is too slow for bulk indexing, make the `apple` default the Granite small R2 embedder via ONNX (the cheaper option already drafted) for bulk and Qwen3-0.6B as the opt-in precision mode. Use the model2vec static embedder for the fast first pass, as in 03-models.md.
3. **Reranker:** support Qwen3-Reranker-0.6B ONNX (q4, Apache-2.0) through a dedicated yes/no-logit adapter, rerank top-20 only; otherwise granite-embedding-reranker-english-r2. Prefer a "YesNo"-trimmed export if one with a clear licence appears.
4. **Defer Apple GPU acceleration** (MPS, MLX, CoreML EP) to a post-release optional extra. Treat `torch` MPS as the first extra to add: permissive licence, same sentence-transformers API, one extra to document. Treat MLX as a later extra, using `mlx` (MIT) with our own thin glue, never `mlx-embeddings` (GPL-3.0). Offer Ollama as an opt-in external-server backend.
5. **Cost of deferring:** no GPU speed-up on Apple Silicon in v1. Practical effect: bulk indexing with a 0.6B embedder on CPU is slower (magnitude unknown until measured), softened by the static-embedder first pass and by background upgrading. Users with big corpora can switch on the torch extra or an Ollama server.
6. **CoreML EP:** expose it only as an experimental provider option after a benchmark with `ProfileComputePlan`; do not default to it.

## 10. What I could not verify

- Any published throughput for Qwen3-Embedding-0.6B or Qwen3-Reranker-0.6B on ORT CPU, ORT CoreML EP, or torch MPS on M1-M4 (searches returned none; this is not proof none exists).
- Whether onnxruntime's CoreML EP supports the op set of the quantised Qwen3 graphs (inferred only).
- The licence field of the `onnx-community` Qwen3-Embedding ONNX repo (not shown on the page I could read); licences of the `n24q02m`, `shawnw3i`, `janni-t` and Microsoft ONNX variants.
- File sizes and presence of an fp32 reranker ONNX (not listed in the repo).
- Whether FastEmbed now lists Qwen3 models (not re-checked).
- sentence-transformers' current MPS handling and op coverage for Qwen3 (no primary source fetched).
- `mlx-lm` licence and whether `mlx` ships Metal kernels in a separate package or wheel.
- llama.cpp reranking with the Qwen3 reranker, and Ollama's licence/reranker support for these tags.
- The reliability of the MLX throughput figures (44,000 tokens/s vs 2,017 tokens/s differ by about 20x with different metrics).
- No injected instructions to an AI assistant were seen in fetched pages.

## 11. Sources

- https://huggingface.co/onnx-community/Qwen3-Embedding-0.6B-ONNX (and /tree/main/onnx)
- https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX (and /tree/main/onnx)
- https://b-61j.pages.dev/n24q02m/Qwen3-Reranker-0.6B-ONNX
- https://ai.azure.com/catalog/models/qwen3-embedding-0.6b-generic-cpu
- https://pypi.org/project/onnxruntime/
- https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html
- https://github.com/cansik/onnxruntime-silicon
- https://developer.apple.com/forums/thread/724930
- https://pypi.org/project/torch/
- https://sbert.net/docs/sentence_transformer/usage/efficiency.html
- https://arxiv.org/pdf/2607.25180
- https://arxiv.org/pdf/2609.22991
- https://dev.to/newtorob/your-gpu-probably-isnt-helping-your-retrieval-system-2c0n
- https://pypi.org/project/mlx/
- https://pypi.org/project/mlx-embeddings/
- https://github.com/Blaizzy/mlx-embeddings
- https://huggingface.co/mlx-community/Qwen3-Reranker-0.6B-4bit
- https://huggingface.co/TiGa-RCE/Qwen3-Embedding-0.6B-MLX-Q8
- https://github.com/jakedahn/qwen3-embeddings-mlx
- https://omlx.ai/benchmarks/xdtcoero
- https://huggingface.co/mlboydaisuke/Qwen3-Embedding-0.6B-CoreAI
- https://huggingface.co/coreai-community/Qwen3-Embedding-0.6B-CoreAI
- https://pypi.org/project/llama-cpp-python/
- https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF
- https://github.com/ollama/ollama
- https://ollama.com/library/qwen3-embedding
