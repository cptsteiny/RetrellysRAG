# 09 - Models and providers

| | |
|---|---|
| Status | in review |
| Last changed | 2026-11-20 |
| Implements decisions | D-004, D-009, D-010, D-023, D-028, D-032, D-033, D-034, D-035, D-038, D-039, D-045, D-046, D-048, D-053, D-056; D-063, D-065 |
| Requirement prefix | `MOD` |
| Depends on | 00 (master), 01 (generator record), 02 (job queue, vector files, `activate_space`), 03 (sizing tokenizer), 04 (what tiers do with a role), 06 (estimates for tier changes), 08 (`nli`, `judge`), 10 (tool schemas, `Estimate`), 12 (configuration), 13 (consent, budgets, jobs), 14 (bake-off tests), 15 (model-file safety, privacy, network policy) |

## 1. Purpose

This subsystem decides which model fills each role (master spec section 7) and how
the plugin reaches it. It owns the provider interface, host-delegated work, the model
catalog, ways of finding new models, the gates and bake-off that let a new model be
adopted, model switching, the provenance policy, and the price and speed data used
for estimates. It does not decide what a tier does with a model (spec 04) or what a
bake-off measures (spec 14).

`[LIT]` marks a figure supported by `docs/research/` (cited as research NN, section X;
"reference CPU" is the i7-1065G7, 4 cores, 16 GB, no GPU). `[CAL]` marks a starting
value to calibrate.

## 2. Roles and default models

Profiles are those of MST-052: `cpu`, `gpu-small`, `gpu-large`, `apple`. Research 03
calls them `cpu16`, `gpu12`, `gpu24`, `apple`.

### 2.1 Local roles

| Role | Position | `cpu` | `gpu-small` | `gpu-large` | `apple` |
|---|---|---|---|---|---|
| `embed` | Default (first candidate; floor is always the static model) | potion-retrieval-32M (static, MIT); multilingual corpora potion-multilingual-128M | Qwen3-Embedding-0.6B | Qwen3-Embedding-4B | Qwen3-Embedding-0.6B |
| | Cheaper | potion-base-8M | granite-embedding-small-english-r2 | Qwen3-Embedding-0.6B | granite-embedding-small-english-r2 |
| | Stronger | granite-embedding-small-english-r2 (int8 ONNX, background, up to about 20-50k chunks) | Qwen3-Embedding-4B (quantized) | Qwen3-Embedding-8B | Qwen3-Embedding-4B |
| `rerank` | Default | jina-reranker-v1-tiny-en (ONNX, top 20 only) | gte-reranker-modernbert-base or granite-embedding-reranker-english-r2 | Qwen3-Reranker-0.6B | Qwen3-Reranker-0.6B |
| | Cheaper | none (hybrid fusion only) | jina-reranker-v1-tiny-en (ONNX) | gte-reranker-modernbert-base | granite-embedding-reranker-english-r2 |
| | Stronger | bge-reranker-base (ONNX, opt-in precision mode) | Qwen3-Reranker-0.6B | Qwen3-Reranker-4B | Qwen3-Reranker-4B |
| `ner` | Default, cheaper, stronger | spaCy `en_core_web_lg` / `en_core_web_sm` / GLiNER medium, on every profile | | | |
| `nli` | Default | `cross-encoder/nli-deberta-v3-xsmall` (ONNX int8; Apache-2.0; three-way output), on every profile | | | |
| | Cheaper | none (spec 08 runs at detection level `free`, CFL-033), on every profile | | | |
| | Stronger | `cross-encoder/nli-deberta-v3-base` (same licence and training data), suited to the GPU profiles; on `cpu` it is expected to fail spec 08's time check | | | |
| `classify` | Default | Rules only in the first release (spec 05 owns them); optional LLM (2.2). A trained local classifier comes later, once enough labelled queries exist. | | | |

Basis: research 03, sections 1.2, 3.4, 5.2, 5.3, 9. On the reference CPU, static
embedders run about 1,000 chunks/s, small ONNX transformers 8 to 18, 149M-class models
0.3 to 0.7 `[LIT: research 03, 3.4]`; MiniLM-class ONNX cross-encoders take 37 to 83 ms
per pair, 149M-class rerankers about 760 ms `[LIT: research 03, 5.2]`; `en_core_web_lg`
runs at 10,014 words/s `[LIT: research 03, 9]`. GLiNER CPU speed is unmeasured, so the
timing run (section 6) measures it. `ms-marco-MiniLM-L6` (37 ms per pair) is a catalog
alternative to jina-reranker-v1-tiny-en (53 ms); its training data is a trap (section 11).

Basis for `nli`: research 08. The default has published MNLI-mismatched accuracy of
87.77 `[LIT: research 08, 2.1]` and ships an 87 MB int8 ONNX build. It was trained on
SNLI (CC BY-SA 4.0) and MNLI, with no ANLI; its publisher makes no statement on
commercial use of that data, so it is not `documented_commercial_ok` and is not
available under `strict` (MOD-173). No source reports a CPU latency for any NLI model.
The estimate for 40 sentence pairs on the reference CPU is 0.7 to 1.1 s in int8 and
1.8 to 2.8 s in fp32 `[CAL]`, scaled from the reranker measurements (research 08,
section 4); the timing run measures the real figure (MOD-063). The stronger model is
estimated at 4 to 6 times slower `[CAL]`. Two-way fact-checking models are not
candidates for this role: they cannot tell a contradiction from an unrelated pair
(research 08, section 5).

Licences and training data of the defaults (D-034), as far as the research goes. The
Apache-2.0 weights licence is verified for Qwen3-Embedding-0.6B (research 03, 3.1) and
Qwen3-Reranker 0.6B, 4B and 8B (research 03, 5.1). For Qwen3-Embedding-4B and -8B,
which the `gpu-large` and `gpu-small` columns name, it was read from the model
hub's metadata for each model (`license: apache-2.0`) on 2026-11-18. For training data, only IBM
documents the Granite embedding models as built on permissively licensed data
(research 03, 3.1). The training data of the Granite rerankers, the potion models, the
Qwen3 models and jina-reranker-v1-tiny-en is `unknown` (research 03, 5.3 for the
last), so these
defaults are not eligible under `strict` (MOD-173, MOD-175). `ms-marco-*` is not a
default anywhere (section 11).

### 2.2 LLM roles

| Role | Default (provider `anthropic`) | Cheaper | Stronger |
|---|---|---|---|
| `prefix`, `extract`, `classify` (LLM option), `query_assist`, `vision` | Claude Haiku 5.5 (`claude-haiku-5-5`) | gpt-5-nano ($0.05 / $0.40 per million tokens) or a free tier | None given by research; a bake-off decides |
| `summarize`, `synthesize`, `judge`, `eval_judge` | Claude Sonnet 5.5 (`claude-sonnet-5-5`) | Claude Haiku 5.5 (not for `eval_judge`) | Claude Opus 5.5 (research names it for adjudication only) `[LIT: research 03, 1.2]` |

Local LLM option, query-time roles first (research 03, 1.2, 6.4): `cpu` Gemma 4 E4B or
Qwen3.5-2B (Q4); `gpu-small` Qwen3.5-9B or Gemma 4 12B; `gpu-large` Gemma 4 26B-A4B
or Qwen3.5-27B; `apple` Gemma 4 26B-A4B or Qwen3.5-27B (MLX builds).

| ID | Requirement |
|---|---|
| MOD-001 | Role assignment is data (MST-023): `models.assign.<role>` names a provider and a model; the catalog (section 8) describes the model. Scope follows MST-076: the user-level assignment is the default, `embed` is also recorded on each corpus, and any role may be overridden for one corpus. Defaults come from 2.1 and 2.2 for the detected profile and are starting values that a bake-off can revise (D-028, D-035). |
| MOD-002 | The default provider for an LLM role is `anthropic` if a credential resolves (section 5), otherwise `none`. Host-delegated work is never the silent default: at setup the user picks per role between `anthropic`, `openai_compatible`, `host_delegated` (for the roles of MOD-034) and `none` (D-023). The key `models.default_provider` (`auto` by default, which is the rule above) names another provider kind for every LLM role that has no explicit assignment; the plugin's setup option sets it for its sessions through `RETRELLYSRAG_DEFAULT_PROVIDER` (PLG-053). When no provider of the named kind is configured, the role has provider `none` and a notice says so (MST-102). |
| MOD-003 | A role whose assignment is `none`, or whose model is missing, degrades to the LLM-free behaviour of its tier and says so in `notices` (MST-102). It is never an error. |
| MOD-004 | On the `cpu` profile the plugin states plainly that `prefix` and `extract` have **no workable local option**: per 800-token-in, 100-token-out call a 2B model (Qwen3.5-2B) takes 24 to 52 s, which is 2.8 to 6 days per 10k chunks, and a 4B model (Qwen3.5-4B) takes 80 to 150 s, which is about 9 to 17 days per 10k chunks `[LIT: research 03, 6.4, 7.4]`. `summarize`, `judge` and `synthesize` are possible locally only for offline use at minutes per call (1 to 7 generated tokens/s, 10 to 80 prompt tokens/s `[LIT: research 03, 6.4]`). `vision` has no measured local CPU figure and is treated as having no workable option (research 03, section 14 item 7). `classify` through a local LLM works for short prompts. `embed`, `rerank`, `ner` and (subject to the timing run) `nli` are workable locally. |
| MOD-005 | A bulk run of an LLM role (more than `models.work.volume_warn_items` items) against a local model on the `cpu` profile is a `cpu-heavy` operation (master 6.3, MOD-188): the user is told its estimated wall-clock time from the timing run (MOD-066) before it starts, with a recommendation to use an API provider, and may defer it. It starts unless deferred (open point 5). |
| MOD-006 | `eval_judge` is never the same model as the model under test. If the default equals it, the first of Sonnet 5.5 and Opus 5.5 that differs is used. |

## 3. The provider interface

Each kind of work has one Python `Protocol` (MST-040). Callers use only these
protocols and the dataclasses they return (MST-041).

| Protocol | Methods (inputs, output) | Roles served |
|---|---|---|
| `EmbeddingProvider` | `embed(texts, kind)` with `kind` in `query`, `document`; returns float32 matrix and token counts. `info()` returns dimensions, input limit, fingerprint. | `embed` |
| `RerankProvider` | `rerank(query, passages)` returns one score per passage. | `rerank` |
| `ClassifyProvider` | `classify(items, task)`: `task` is `nli` (pairs to label and score), `ner` (text to entity spans), or `shape` (query to shape). | `nli`, `ner`, `classify` |
| `TextProvider` | `generate(request)`: system, messages, output schema or none, max tokens, cache hints; returns text, parsed object, usage (input, output, cached tokens), cost. `submit_batch(requests)`, `poll_batch(id)` and `cancel_batch(id)` where supported. | `prefix`, `extract`, `summarize`, `judge`, `synthesize`, `eval_judge`, `classify`, `query_assist` |
| `VisionProvider` | `describe(images, prompt, schema)`: as `generate` with image inputs. | `vision` |

| Provider kind | Protocols it can back | Notes |
|---|---|---|
| `anthropic` | `TextProvider`, `VisionProvider` | Native Anthropic SDK. Prompt caching and the Batch API (half price, asynchronous) are used. |
| `openai_compatible` | `TextProvider`, `VisionProvider`, `EmbeddingProvider` | Base URL, key and model. Covers Ollama, a llama.cpp `llama-server`, OpenRouter, Groq, Cerebras, Mistral, DeepSeek, Gemini's OpenAI endpoint and OpenAI. Embeddings need a `/v1/embeddings` endpoint. |
| `local` | `EmbeddingProvider`, `RerankProvider`, `ClassifyProvider` | In-process runtimes: model2vec, ONNX Runtime (loaded through `fastembed` where it lists the model, otherwise through `onnxruntime` with `tokenizers`; MOD-252), sentence-transformers, spaCy, GLiNER. |
| `host_delegated` | `TextProvider` (asynchronous only), for the roles of MOD-034 | Section 4. |
| `none` | all | Every call raises `ModelUnavailable`, which callers turn into the MOD-003 degradation. |

| ID | Requirement |
|---|---|
| MOD-010 | The provider layer is written in-house: one adapter over the native Anthropic SDK and one generic OpenAI-compatible adapter. There is no dependency on a third-party provider-abstraction library (D-035). Every adapter call path takes the `CloudDecision` of spec 15 and raises when it is missing (SEC-170); document-bearing request builders carry no tool definitions (SEC-180). |
| MOD-011 | Reasons, each cited: (a) Anthropic's OpenAI-compatibility layer drops prompt caching, ignores `strict` for tools, and is described by Anthropic as not production-ready, so Claude needs the native SDK (research 03, 10.1); (b) LiteLLM had malicious PyPI releases on 2026-03-24 (1.82.7 and 1.82.8) and has a heavy dependency tree, which is unacceptable in a tool that holds API keys (research 03, 2 item 7, 10.1); (c) a library that wraps provider SDKs adds a layer to audit for little gain over two thin adapters (research 03, 10.1). |
| MOD-012 | The Anthropic adapter sets cache breakpoints on the system prompt and any document prefix shared by several calls, uses the Batch API when a job is eager and asynchronous, and records cached-read and cache-write tokens in usage. A cache write is requested only when at least two calls are expected to reuse the prefix within the 5-minute lifetime, because a write costs 1.25 times the base input price `[LIT: research 03, 7.3 notes]`. |
| MOD-013 | Adapters return `Usage` (input, output, cached-read, cache-write tokens), `latency_ms`, the model string the provider reported, and a cost computed from the catalog price (section 14). Every call emits a telemetry event (MST-110). |
| MOD-014 | An `EmbeddingProvider` applies the catalog entry's query or document prefix, pooling and normalization itself. Callers pass raw text and `kind`. |
| MOD-015 | The `rerank` role is local-only in the first release. A `rerank` assignment to a non-local provider is rejected. `RerankProvider` is a protocol, so an API reranker can be added later without changing callers. |

## 4. Host-delegated work

Host-delegated work (D-023) lets the user's own agent session do LLM work with its
Claude subscription and no API key. The server never calls the model. It hands out
**work items**; a plugin subagent in the session produces outputs and returns them;
the server validates every one.

**Terms constraint.** Anthropic does not allow third-party tools to use claude.ai
login or its rate limits for the tool's own calls. A subscription may be used only
when Claude Code itself does the work (research 06, section 3). Therefore the server
makes no background call on the user's subscription. Work happens only inside a
session that is open, by a subagent that session runs, and only while that session
calls `work_next` and `work_submit`.

### 4.1 Work item

| Field | Meaning |
|---|---|
| `item_id` | `wi_` + 20 hex: SHA-256 of `job_id`, role and the sorted input ids. Stable across re-issue. |
| `job_id`, `corpus`, `role` | The owning job, corpus and role. The roles that may be delegated are those of MOD-034. |
| `inputs` | The texts to work on, each with its `chunk_id` or `artifact_id` and `text_sha256`, inside the untrusted-content envelope (spec 15); for `eval_judge`, a `unit_id` and `text_sha256` in place of the chunk or artifact id (EVL-176). Texts only: an item carries no image. |
| `instructions`, `prompt_sha256` | The prompt for the role, and the hash of its template (MOD-198). |
| `rejection_reasons` | The reasons of the last rejection of this item, empty on first issue (MOD-025). |
| `output_schema` | The exact shape required, as a JSON schema. |
| `limits` | `max_output_chars` and, per field, maximum lengths and counts. |
| `state` | `pending`, `leased`, `accepted`, `dead`. |
| `attempt` | Rejections so far. `lease_expiries`: lapsed leases so far. |
| `lease_token`, `lease_expires_at` | Set while `leased`. |

| ID | Requirement |
|---|---|
| MOD-020 | Work items are rows in the corpus database linked to the owning job (spec 02 holds the schema). Any server process may lease and accept items by transaction; the worker lease (MST-032) is needed only to enqueue and to run the follow-on steps that use accepted outputs. |
| MOD-021 | `work_next` returns one batch of up to `models.work.batch_items` items (20 `[CAL]`; hard maximum `models.work.max_batch_items`, 50 `[CAL]`) chosen oldest first, with a `batch_id` (`wb_` + UUIDv7, master section 5), a `lease_token` and `lease_expires_at`. A batch holds one role and one corpus. When the call names no `role` or `corpus`, the role and corpus of the oldest pending item (across all jobs, in jobs whose approval is recorded, MOD-028) are used, and the batch is filled from them. It returns an empty batch with the pending count when nothing is waiting. |
| MOD-022 | A lease lasts `models.work.lease_s` (900 s `[CAL]`). While leased, an item is not given to any other caller. When the lease expires, a sweep run on every `work_next` and every `job_status` returns the item to `pending` and adds one to `lease_expiries`. |
| MOD-023 | An item whose `lease_expiries` reaches `models.work.max_lease_expiries` (3 `[CAL]`) goes to the dead-letter list with reason `lease_expired`. |
| MOD-024 | `work_submit` takes `batch_id`, `lease_token` and one result per item. It validates each item independently: (1) **shape**: the result parses and matches `output_schema`; (2) **grounding**: every span, quote or entity the result states appears in the supplied input text, and for `extract` every entity and relation carries a supporting span inside one input chunk; a `prefix` must not be empty and must not reproduce more than `models.work.prefix_max_overlap_pct` (50 `[CAL]`) of the chunk text; (3) **length**: within `limits`. Accepted items become derived artifacts through the normal path (spec 01) with `generator_kind = llm`, `provider = host_delegated`, `model` = the constant `host_delegated`, and the model name the subagent passes as `reported_model` in `model_version`, with `parameters.model_self_reported = true` (spec 01 has no `reported_model` field). Neither is hashed (MOD-242). For `eval_judge` items it checks shape and length only, not grounding (EVL-176). |
| MOD-025 | A rejected item returns to `pending` with `attempt` + 1 and the rejection reasons attached to its next issue, so the subagent can correct it. After `models.work.max_attempts` rejections (2 `[CAL]`, one retry as MST-042) the item goes to the dead-letter list with its reasons. One bad item never fails the batch or the job. |
| MOD-026 | Submission is idempotent. Re-submitting an item already `accepted` returns `already_accepted` and changes nothing. Submitting after the lease expired is accepted if the item is still `pending` (not re-issued); if it has been re-issued under a new lease the submission for that item is refused with `lease_superseded`. Items in one submission are processed independently. |
| MOD-027 | Progress is reported by `work_next`, `work_submit` and `job_status`: counts of `pending`, `leased`, `accepted`, `dead` for the job, the share complete, and a time estimate from the observed accept rate. |
| MOD-028 | A job whose role is host-delegated has cost class `delegated` (master spec section 6.3). Its estimate (items, batches, expected time) is shown and approved before the first item is issued. |
| MOD-029 | When `pending` items exceed `models.work.volume_warn_items` (500 `[CAL]`), the plan notice recommends an API provider, since the path needs a live session, runs at the speed of one subagent, consumes the session's rate limits and gets no batch discount. Work submitted by `host_delegated` for a role that is queried synchronously (`judge`) is queued, and the query does not wait (CFL-045). |
| MOD-030 | A `local_only` corpus (D-039) is never sent to any model the plugin does not run locally. Host-delegated work counts as the plugin sending it, because the subagent's model is a cloud model. Before any item is issued for a corpus, its cloud permission is checked as for an API provider (MST-021): `local_only` corpora get no work items, and `unset` triggers the D-039 prompt. |
| MOD-031 | Items are enqueued lazily, only for what the tier's lazy rules call for (spec 04). Host-delegated work is a poor fit for bulk eager runs: such a run is refused with a hint to choose an API provider or a local model, unless the user confirms after seeing the time estimate. |
| MOD-032 | Item inputs are untrusted document text. The instructions say so, and a result is never executed or followed. A result that contains tool-call syntax or markup outside the schema fails shape validation. |
| MOD-033 | Dead-lettered items appear in the job's run report (MST-093) with reasons, and the corpus keeps working without their artifacts. |
| MOD-034 | Roles by delegation. `prefix`, `extract` and `summarize` may be assigned to `host_delegated`; spec 04 section 10 defines their items. `judge` may be, only as queued work that no query awaits (MOD-029, CFL-045; spec 08 defines the item). `eval_judge` may be (EVL-170; spec 14 defines the item). `classify`, `query_assist` and `synthesize` are query-time roles and may not (QRY-043, TIR-181; spec 05 handles `synthesize` by returning the evidence to the caller). `vision` may not be delegated in the first release, because an item carries text only (open point 7). An assignment of a role to `host_delegated` that this requirement does not allow is rejected with a notice, and the role keeps its previous provider. |

## 5. Credentials

| ID | Requirement |
|---|---|
| MOD-040 | A provider's `providers.<name>.credential_ref` is a reference, never a key. Forms: `env:<VARIABLE>` and `keyring:<service>/<name>`. For `anthropic` an empty reference means "use the SDK's own resolution" (MOD-041). |
| MOD-041 | The `anthropic` adapter constructs the Anthropic SDK's default client, so the SDK's own credential resolution applies: an API key in the environment, an auth token, or an Anthropic CLI login profile (`ant auth login`, D-023). The plugin does not read or parse a login profile itself. The plugin adds one source: the key collected by its setup prompt and stored in the operating system's credential store (Windows Credential Manager, macOS Keychain, Secret Service), which it passes to the client when no explicit reference is set and the SDK's resolution finds nothing. An explicit `credential_ref` always wins. |
| MOD-042 | The setup prompt stores a typed key in the credential store only. It is never echoed and never written to any file. |
| MOD-043 | A credential value never appears in project files, user config, logs, run reports, telemetry, exports, snapshots, error messages or `config` output. A project file (`.retrellysrag.toml`) that contains a key-like value for a `providers` entry is rejected on load with `MOD_CREDENTIAL_IN_PROJECT_FILE`. Spec 15 defines redaction. |
| MOD-044 | A rejected credential (HTTP 401 or 403) is not retried. The job fails with `MOD_AUTH_FAILED` (`retryable` false, hint: re-run setup). |
| MOD-045 | A missing credential makes the provider unavailable (MOD-003), not an error at startup. |
| MOD-046 | **Endpoints and SDK variables** (D-063). Both adapters pass the endpoint explicitly to the SDK client: `providers.<name>.base_url`, or the built-in default for the provider kind, so `ANTHROPIC_BASE_URL` and `OPENAI_BASE_URL` have no effect; they pass no header from `ANTHROPIC_CUSTOM_HEADERS` or `OPENAI_CUSTOM_HEADERS`. Variables that still take effect (research 12, section 3, anthropic 2.11.0 and openai 3.57.0): the credentials `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and the SDK's credential-discovery variables for an Anthropic login profile (MOD-041); `OPENAI_API_KEY`, `OPENAI_ORG_ID` and `OPENAI_PROJECT_ID` for the `openai_compatible` kind when no `credential_ref` is set; the SDKs' log-level variables; and the standard proxy variables the HTTP client honours. A test sets each base-URL and custom-header variable and checks that no request goes to that host or carries that header. |

## 6. Hardware detection and the timing run

### 6.1 Detection

| ID | Requirement |
|---|---|
| MOD-050 | Detection records: physical and logical cores and RAM (`psutil`); CPU instruction flags such as AVX2, AVX-512, VNNI (`py-cpuinfo`); NVIDIA GPU name and VRAM from `nvidia-ml-py` or `nvidia-smi`, without importing torch; Apple Silicon from `platform.machine() == "arm64"` on Darwin, with unified memory from `psutil`; ONNX Runtime execution providers; free disk space at the model cache. All from research 03, section 10.2. |
| MOD-051 | Profile mapping follows MST-052: Apple Silicon is `apple`; an NVIDIA GPU with 20 GB or more of VRAM `[CAL]` is `gpu-large`; 8 GB `[CAL]` up to 20 GB is `gpu-small`; everything else, including an Intel or AMD integrated GPU and a GPU under 8 GB, is `cpu`. The two boundaries are starting values that follow the research's profiles (12 GB and 24 GB cards, research 03, 6.4). `hardware.profile` overrides the detected value. |
| MOD-052 | Detection results go under `hardware.detected` and the profile under `hardware.profile`. Detection runs at setup and again when the hardware fingerprint (CPU model, core count, RAM, GPU name and VRAM) changes. |
| MOD-053 | On `cpu` and `apple`, runtimes are chosen in this order: model2vec for static models, ONNX Runtime on the CPU for transformers (int8 where the catalog lists such a build), torch only for a model with no ONNX export, flagged `slow_runtime` in the catalog (research 03, 3.4: torch fp32 Granite-small 3.1 chunks/s against 8 to 18 for ONNX models). On `apple` this holds until the Apple GPU path of MOD-055 (M3) is installed (D-053). On the GPU profiles, bf16 or fp16 is used. |
| MOD-055 | **Apple GPU acceleration (M3; D-053).** On `apple`, when the `torch` extra (MOD-252) is installed, `embed` and `rerank` models with a torch path can run on the Apple GPU (the MPS device) in fp16. The timing run (MOD-060) then times each such candidate on both ONNX Runtime on the CPU and the Apple GPU and records the faster runtime with the result; the adaptive pick (section 7) and the bake-off (section 10.2) use the faster one and report both. When the timing run on ONNX alone finds the profile's default candidate over the time budget, `status` recommends installing the `torch` extra, with its download size. MLX and ONNX Runtime's CoreML execution provider are not used (research 11: the ready-made MLX embedding package is GPL-3.0, and CoreML's coverage of these graphs is unverified). A test with the extra installed on the macOS runner checks that a timing result names the runtime and that the pick follows the faster one. |
| MOD-054 | Threads: `hardware.threads` (0 means physical cores `[CAL]`; the research measured only 4 threads on 4 physical cores, research 03, 3.4). Background jobs use `hardware.background_threads` (0 means physical cores minus one, minimum one `[CAL]`). Both govern model inference; vector search has its own key, `hardware.search_threads` (spec 02). |

### 6.2 Timing run

The timing run measures each candidate local model on this machine and stores the
result, so every later estimate uses a measured rate (research 03, 10.2).

| Measure | Workload | Result stored |
|---|---|---|
| `embed` | `models.timing.embed_passages` (64 `[LIT: research 03, 10.2]`) passages of about 150 tokens `[LIT: research 03, 3.4]` after 8 warm-up passages `[LIT: research 03, 3.4]`; also one short query | `chunks_per_s` at 150 tokens, `query_ms` |
| `rerank` | One fixed query against 20 fixed passages of about 110 words after 4 warm-up pairs `[LIT: research 03, 5.2]` | `rerank_20_ms`, `ms_per_pair` |
| `nli` | `models.timing.nli_pairs` (8 `[CAL]`) fixed pairs of two sentences of about 25 words each `[CAL]` (CFL-032) | `ms_per_pair` (read by spec 08, CFL-033) |
| `ner` | One fixed text of `models.timing.ner_words` (5,000 `[CAL]`) words | `words_per_s` |
| local LLM (if a local `openai_compatible` provider is assigned) | One call of 800 input and 100 output tokens `[LIT: research 03, 7.1]` | `prompt_tok_per_s`, `gen_tok_per_s` |

| ID | Requirement |
|---|---|
| MOD-060 | The timing run is a job (cost class `cpu-heavy`, MOD-188), run at setup, on request, and after each download (MOD-187). It times only models whose weights are already on disk after an approved download (section 12). It never downloads. A candidate that is not on disk is listed as `not_timed`. On a first run nothing is on disk: the run records the hardware detection only, and the timing of the first model happens after its download (MOD-187). |
| MOD-061 | Each measure runs `models.timing.repeats` (3 `[CAL]`) times and the median is kept. If the highest and lowest differ by more than `models.timing.noisy_pct` (30 `[CAL]`) the result is flagged `noisy` (the research saw a 2x spread on a loaded desktop, research 03, 3.4). A single measure is stopped after `models.timing.max_measure_s` (60 `[CAL]`) and recorded as `lower_bound`. |
| MOD-062 | Results are stored under `hardware.timings.<role>.<model_fingerprint>` with threads used, profile, time, plugin version and flags. They are reused until the hardware fingerprint changes, the model fingerprint changes, or `hardware.timing_max_age_days` (90 `[CAL]`) pass, when `MOD_TIMING_STALE` is raised once per session and the run is offered again. |
| MOD-063 | The timing run measures the `nli` role as soon as an `nli` model is downloaded, so that spec 08's `conflicts.local_time_budget_ms` check (CFL-032, CFL-033) has a measured `ms_per_pair`. |
| MOD-064 | Rates scale to a corpus by token length: expected seconds for a corpus = chunks times the corpus's median chunk tokens divided by 150, divided by `chunks_per_s`. The research expects real chunks of 300 to 512 tokens to cost about 2 to 3 times as much as 150-token passages, but did not measure it (research 03, 3.4 caveat 4); the linear scaling is a `[CAL]` starting value that the timing run of a real corpus calibrates. |
| MOD-065 | For a model with no timing, estimates use the nearest timed model of the same runtime, scaled by parameter count and labelled `extrapolated`. A model with neither is labelled `unmeasured`, and the plugin offers to time it. |
| MOD-066 | **`estimate(role, items, tokens_in, tokens_out, mode, cache = none)`** is the one function that specs 04, 06 and 13 call. It returns the `Estimate` of spec 10: `items`, `tokens_in`, `tokens_out`, `time_s` and `cost_usd` each as `{low, expected}`, `basis`, `price_as_of`, `price_stale`. `mode` is `local` (an in-process model, or a server the user runs; cost 0), `sync` (API calls made now), `batch` (Batch API) or `delegated` (host-delegated work; cost 0 in money, MOD-028). `expected` is computed from the counts given (cost by MOD-222 and MOD-226, time by MOD-064 for `embed`, by `ms_per_pair` for `rerank` and `nli`, by `words_per_s` for `ner`, and for a local LLM by `tokens_in / prompt_tok_per_s + tokens_out / gen_tok_per_s` per item, one call at a time). `low` is `expected` times (1 minus `models.estimate.low_pct` / 100), with `low_pct` 20 `[CAL]`. `basis` is the least certain source used, from most to least certain: `measured` (a timing result of this machine), `observed_rate` (the accept rate of the job so far, delegated work), `catalog_price`, `extrapolated`, `unmeasured` (MOD-065). A role whose assignment is `none` returns zeros. |

## 7. Adaptive embedder selection

Decision D-033. The static embedder is the floor on every profile.

**Algorithm `pick_embedder(corpus)`**

1. **Size the corpus.** Take the chunk count `N` and median chunk tokens `L` from the corpus (spec 03). Before chunking finishes, estimate `N` as discovered bytes divided by `models.embed.est_chars_per_token` (4 `[CAL]`) divided by `models.embed.est_chunk_tokens` (350 `[CAL]`), with `L` = 350.
2. **Collect candidates.** Catalog entries (section 8) with role `embed` that: pass the provenance policy (section 11); have a runtime available for the pinned Python (section 16); fit memory (`memory_bytes` under `models.fit.ram_share_pct`, 60 `[CAL]`, of total RAM, or of VRAM for a GPU runtime; the same test as gate 1); and are on disk. Entries not on disk are not timed and are listed under "available with download".
3. **Rate each candidate.** `rate = chunks_per_s * 150 / L` from the timing results (MOD-064).
4. **Estimate time.** `T = N / rate * models.embed.write_overhead` (1.1 `[CAL]`, 10% for index writes).
5. **Filter by budget.** Feasible if `T` is at most `models.embed.time_budget_minutes` (30 `[CAL]`; D-033).
6. **Order by strength.** Order feasible candidates by (a) the result of the latest bake-off for role `embed` on this machine (spec 14 quality), if any; otherwise (b) the catalog `strength_rank`. Candidates within the bake-off's noise margin tie (EVL-099), and the smaller wins.
7. **Pick.** The top feasible candidate. If none is feasible, the floor: the static embedder (multilingual variant if more than `models.embed.multilingual_share_pct`, 10 `[CAL]`, of the corpus is non-English). Under a strict-provenance setting with no eligible candidate, see MOD-073.
8. **Start lazily.** Keyword search is live at once and embeddings backfill with coverage shown (D-022). Record the pick, `T`, and the rejected candidates with reasons in the corpus's model record.
9. **Offer a backfill.** If an infeasible candidate would finish within `models.embed.backfill_budget_hours` (8 `[CAL]`) and is stronger than the pick, state its time and its cost class (`cpu-heavy`: the user is told beforehand and may defer). Then act on `models.embed.backfill`: `off` does nothing; `ask` (default) builds nothing until the user agrees, then builds and asks again when the new index is ready; `upgrade` is the user's advance approval ("start fast, upgrade in the background"), builds a low-priority index beside the current one (section 10.3) and swaps automatically once the check passes (MOD-158, open point 6).

| ID | Requirement |
|---|---|
| MOD-075 | The sizing tokenizer (MST-127) is fixed when the corpus is created and does not wait for the pick. It is the tokenizer named by `ingest.chunk.tokenizer`, whose default is that of the profile's default embedder (section 2.1). When the pick later differs, chunk boundaries do not change (MOD-153) and the notice of ING-006 applies. If that tokenizer's file is not on disk at creation, the corpus is created with the `chars4` counter (spec 03, section 11) and says so. |
| MOD-070 | `pick_embedder` runs when the corpus is first sized: at creation if `corpus_create` was given a size hint, otherwise after the discover step of the corpus's first ingestion and before any chunk is embedded. It runs again when the timing results or catalog change enough to alter the pick. The pick only applies to a corpus with no embedder assigned. A backfilled model replaces the assigned one only through section 10.3: the check must pass and the swap needs approval, which `models.embed.backfill = upgrade` gives in advance (MOD-158). |
| MOD-071 | The user can choose any embedder in the catalog for a corpus, however heavy. The plugin states the expected indexing time (`N / rate`), the query-embedding latency (`query_ms`), the disk size of the new vectors (N times dimensions times bytes) and the download size, then proceeds on approval. It never refuses on speed (D-033, MST-025). It may say a choice is slower than the budget and by how much. |
| MOD-072 | Every pick records why: the budget, each candidate's `T`, and the reason each was excluded. `model_list` and `corpus_info` show it. |
| MOD-073 | Under `models.provenance = strict`, candidates are limited to eligible models. If none is feasible within the budget, the fastest eligible one is picked and its time is stated. If no eligible embedder exists, `index.dense` is off for the corpus with a notice and the corpus runs keyword-only. |
| MOD-074 | The static floor is used even when a torch-only or untimed candidate would be stronger: an untimed model is never picked automatically. |
| MOD-076 | **First-run pick (M1).** When `pick_embedder` runs and no `embed` model is on disk, the floor is picked without a timing and its time `T` is recorded as `unmeasured`. The floor needs no budget test (D-033). Its download is requested by MOD-186. Once the floor is on disk its timing runs (MOD-187), `T` is filled in, and `pick_embedder` runs again (MOD-070). Candidates not on disk are listed "available with download". |
| MOD-077 | **Offer to time a stronger candidate (M1).** After the floor is timed, the plugin records one pending download approval (MST-133) for the profile's `embed` Default of section 2.1 when that is not the floor, otherwise for its Stronger, provided the entry has a runtime here and fits memory (algorithm step 2). The approval screen is that of MOD-180 and says the model will be timed after download. Approving downloads it, times it (MOD-187) and lets `pick_embedder` choose again; declining leaves it `not_timed` and the floor in use. The offer is not repeated unless the profile changes or the user asks. Until the model is timed it is never picked (MOD-074). |

## 8. The model catalog

The catalog is data (D-028, MST-023): TOML files, one `[[model]]` table per entry.

| Layer | Location | Writable by |
|---|---|---|
| Built-in | Shipped with the plugin, read-only | Plugin release |
| Community | `<data home>/models/catalog/community.toml` | Download (section 9.2) |
| User | `<data home>/models/catalog/user.toml` | The user, or `model_assign` when it adds an entry |
| Scout drafts | `<data home>/models/catalog/drafts.toml` | The scout (section 9.3). Never assignable. |

| ID | Requirement |
|---|---|
| MOD-090 | Precedence, highest first: user, community, built-in. An entry is identified by `key` = `<provider_kind>:<model_id>`. A higher layer's entry replaces a lower layer's entry of the same key as a whole, unless it sets `extends = true`, when only the fields it lists replace the lower ones. A community entry never replaces the safety fields of a built-in entry, whatever it sets: `files`, `file_format`, `safe_format`, `requires_custom_code`, `weights_license`, `license_class`, `training_data_note` and `training_data_class` (SEC-125, MOD-107). A difference in those fields is ignored and reported by `model_list`. Fields a user sets are marked `user` in `field_status`. |
| MOD-091 | Every entry has the fields below. The `Required` column says when a field must be present: `all` (every entry), `local` (entries whose provider kind is `local`, or `openai_compatible` serving a local model), `embed`, `api` (provider kind `anthropic`, or `openai_compatible` serving a priced API), `no`. A missing required field makes the entry unusable, and `model_list` names the entry and the field (MOD-094). |
| MOD-092 | `field_status` holds, for each fact field, a record `{status, source, checked_on}` where `status` is one of `verified` (read from the publisher's primary page or measured; `source` and `checked_on` are required), `reported` (a vendor claim not independently checked; `source` named), `unconfirmed` (drafted by the scout or found by discovery, not checked), `user` (asserted by the user), or `contradicted` (a check found it false: the smoke test of gate 2, or the file check at download, SEC-110). |
| MOD-093 | Gates (section 10) require every field they depend on to be `verified`, `reported`, `user` or measured. An `unconfirmed` field blocks the gate that needs it and the report names the field. |
| MOD-094 | The catalog loader validates each entry against the field table, reports errors per entry, and skips a bad entry without failing the load. |

| Field | Type | Required | Meaning |
|---|---|---|---|
| `key`, `provider_kind`, `model_id`, `display_name`, `family` | text | all | Identity. `model_id` is the exact string used to call or load the model, for example `claude-haiku-5-5`. |
| `roles` | list of roles | all | Roles it can fill. |
| `dimensions`, `mrl_dimensions` | int, list | `dimensions` embed; `mrl_dimensions` no | Embedding output size and the truncations the model supports. |
| `max_input_tokens` | int | all | Input limit. For an LLM, the context window. |
| `query_prefix`, `document_prefix` | text | no (empty when absent) | Strings added before queries and documents. |
| `pooling`, `normalize` | enum, bool | embed | `mean`, `cls`, `last_token`, `none`; whether the provider L2-normalizes the model's output. Storage normalizes every stored vector and every query vector whatever this says (STO-100), so dense scores are always cosine similarity. |
| `tokenizer` | text | embed | Tokenizer identifier (used as the corpus sizing tokenizer, MST-127). |
| `runtime`, `quantization` | text | local | For example `model2vec`, `onnx`, `torch`, `ollama`; `fp32`, `int8`, `q4_k_m`. |
| `files` | list | local | Each: `name`, `format`, `sha256`, `size_bytes`; and `revision` (commit hash). |
| `file_format`, `safe_format` | enum, bool | local | `safetensors`, `onnx`, `gguf`, `model2vec`, `spacy-package`, `pickle`. `safe_format` is true for every value except `pickle`; `spacy-package` is accepted only in a built-in entry of the spaCy project (SEC-116). It is computed from the downloaded files, not trusted (SEC-110). |
| `requires_custom_code` | bool | local | Needs downloaded code to load (spec 15). |
| `weights_license`, `license_class` | text, enum | all | SPDX or name; `permissive`, `restricted`, `unknown`. |
| `training_data_note`, `training_data_class` | text, enum | `training_data_class` all; note no | What the publisher says about training data; `documented_commercial_ok`, `non_commercial_or_unclear`, `unknown`. Shown when the model is selected (D-034, CFL-210). |
| `size_on_disk_bytes`, `memory_bytes` | int | local | Download size, expected resident size. |
| `languages`, `code_capable` | list, bool | no | Languages, code ability. |
| `price` | record | api | API models: input, output, cached-read, cache-write per million tokens, `batch_discount`, `as_of`, `source`; and `long_prompt` (a prompt-length threshold in tokens and the four prices above it) when the vendor prices long prompts higher, which `estimate` applies per request. |
| `supports` | list | api | `structured_output`, `prompt_caching`, `batch`, `vision`, `thinking_toggle`. |
| `strength_rank` | int | no (an entry without it is never picked automatically) | Curated order within a role for adaptive selection; lower is stronger. |
| `reported_scores` | list | no | Vendor-reported benchmark figures with benchmark name and source. Never compared across benchmarks (research 03, 3.1). |
| `learned_from` | record | all | `how` (`builtin`, `discovery`, `community`, `scout`, `user`), `url`, `date`. |
| `field_status` | map | all | Field name to the record of MOD-092. |
| `gates` | record | no | Result and date of each gate (section 10) per model fingerprint. |

## 9. Finding models

### 9.1 Live discovery

| ID | Requirement |
|---|---|
| MOD-100 | `model_list` with `refresh` asks each configured provider what it offers: the models endpoint of an Anthropic or OpenAI-compatible provider; for Ollama, `/api/tags` and `/api/ps` (research 03, 10.2). Discovery calls only configured providers (MST-021). |
| MOD-101 | A discovered model absent from the catalog is listed with `field_status` `unconfirmed` and cannot be assigned until it has a catalog entry that passes the gates. For an LLM role the user may complete a minimal entry: `roles`, `max_input_tokens`, `price`. |
| MOD-102 | An unreachable provider yields a notice, not an error, and the other providers are still listed. |

### 9.2 Community catalog

| ID | Requirement |
|---|---|
| MOD-105 | The community catalog is off by default. `models.catalog.community_enabled` turns it on with the user's consent. Updates are fetched only on request (`retrellys models update`) or when `community_enabled` is on and `models.catalog.check_days` (30 `[CAL]`) have passed. A request made with the setting off asks the person at the terminal, fetches once and leaves the setting off (PLG-272). A plain GET of one file and one manifest from the project repository. The request carries no corpus, query, identifier or system information beyond what HTTP needs, and a generic client name (spec 15 network policy). |
| MOD-106 | The manifest lists the catalog's SHA-256 and an Ed25519 signature made with the project's release key. The public keys ship with the plugin in `security/release_keys.toml`, which may hold a current and a next key and a revocation list. The manifest has a `serial`: the plugin keeps the highest serial it has accepted and rejects a lower one. A catalog whose hash or signature fails, or whose serial is lower (reason `rollback`), is discarded with `MOD_CATALOG_SIGNATURE_INVALID`, and the previous file is kept (SEC-124). Custody and rotation follow MOD-108. A failed check raises `MOD_CATALOG_SIGNATURE_INVALID` with its reason, including `rollback` and `revoked_key` (SEC-124). |
| MOD-107 | A community entry never changes `field_status` of a user field, and never assigns a model. It only adds knowledge. Entries whose `license_class` is not `permissive` are still listed, flagged. |
| MOD-108 | **Catalog key custody and rotation** (D-065). The catalog is signed by hand by the project maintainer with an Ed25519 key kept offline; the key is never stored in CI or in the repository. An offline backup key exists, and `security/release_keys.toml` ships both public keys. The signed manifest carries `version` and `expires_at`; a manifest past `expires_at` is treated as absent (the previous file is kept, notice `MOD_CATALOG_EXPIRED`). Rotation ships the next public key in a release before it signs anything; a compromised key goes on the revocation list in the next release, and the backup key signs from then on. |

### 9.3 Model scout

The scout finds new families and vendors. It runs only when the user asks, and asks
permission at each run.

| ID | Requirement |
|---|---|
| MOD-110 | Two parts. **Open research**: the scout skill (spec 11) has the agent search the web, read model cards and write draft entries through `model_assign` with `action = draft`. **Hub queries**: the plugin queries public model hubs through their search API with filters only (task, licence, size, sort by downloads); it sends no corpus, query or user data and downloads no weights. Hub hosts are on the network allow-list (spec 15). |
| MOD-111 | A draft entry has every field the scout could read, `learned_from.how = scout`, the source URL, and `field_status = unconfirmed` for everything it did not read from the publisher's primary page. Facts that matter most are set explicitly: licence, training-data note, safe file format, prefixes, dimensions, input limit. A draft with an unknown licence has `license_class = unknown`. |
| MOD-112 | A run produces at most `models.scout.max_drafts` drafts (20 `[CAL]`). A draft is kept in `drafts.toml` until the user promotes it to `user.toml` or discards it. Promotion does not change statuses. |
| MOD-113 | The scout only proposes. A draft cannot be assigned until its fields are confirmed and it has passed the three gates. |

## 10. Gates, bake-off and switching

### 10.1 The three gates

A model that is not a built-in entry, or any model whose `gates` record does not match
its current fingerprint, needs all three gates before it can be assigned (D-028).
Gate 1 has two kinds of check. The **machine-independent** checks are `license_class`,
`training_data_class`, `safe_format` and `requires_custom_code`. The
**machine-dependent** checks are runtime, disk space and memory. The project runs the
machine-independent checks of gate 1 and gate 3 for each built-in entry before the
release that ships it, and the entry carries that result as pre-cleared. That is the
gate run by the project, not a waiver (MOD-133). On the user's machine a built-in
entry still runs the machine-dependent checks of gate 1 (before download and at each
selection) and gate 2 (once after download); the `training_data_class` check is also
made at each selection, because it depends on `models.provenance`.

| Gate | Checks | Result |
|---|---|---|
| 1 Licence and hardware fit | `license_class`; `training_data_class` under the provenance setting (section 11); `safe_format` and `requires_custom_code` (spec 15); runtime available; disk space for the files; memory (`memory_bytes`) against RAM or VRAM | `pass`, `warn` (restricted licence or unclear training data, memory above `models.fit.ram_share_pct`, 60 `[CAL]`, of total RAM or VRAM), `fail` |
| 2 Smoke test | Loads the model with the safe loader and confirms what the entry claims. `embed`: output size equals `dimensions`; norms within 1e-3 of 1 if `normalize`; the same text twice gives cosine 0.9999 or more; a text at `max_input_tokens` embeds; five fixed related pairs score above five unrelated ones, with and without the prefixes. `rerank`: five fixed relevant passages outscore irrelevant ones. `nli`: three fixed pairs (contradiction, entailment, neutral) get the expected labels. `ner`: the fixed sentence yields its entities. LLM roles: three fixed calls return valid output for a fixed schema, at least two of three | `pass` or `fail`; a falsified field is set `contradicted` |
| 3 Bake-off | Section 10.2 against the current model for the role | Report and recommendation |

| ID | Requirement |
|---|---|
| MOD-130 | Gate 1 `fail` blocks assignment for: unknown licence class; `requires_custom_code` not on `models.custom_code_allowlist` (D-028); an unsafe file format; a model larger than total RAM or VRAM. A restricted licence is `warn`: the user may record an override in `models.licence_overrides` after the plugin shows the licence name and training-data note. The override is not available under `strict` provenance (section 11). |
| MOD-131 | Gate 2 runs only on a model that is on disk and passed gate 1. Gate 1 runs before download on the entry's claims and again after download on the files actually fetched (extension and magic bytes, SEC-110); a falsified field is set `contradicted` and gate 1 fails. A failed check names the field and its claimed and measured values. The user can correct the entry and rerun. |
| MOD-132 | Gates are recorded per model fingerprint (section 15). A new fingerprint clears the record. The fingerprint covers only what MOD-240 lists, so a catalog revision, a community update or a user edit that changes only other fields (name, price, `strength_rank`, `reported_scores`, `learned_from`, `field_status`, sizes, `supports`) leaves the fingerprint and the record unchanged and forces no bake-off. A new fingerprint on a built-in entry clears the machine-dependent checks and gate 2 only; the pre-clearance of the project's own run (section 10.1) travels with the entry of the release that ships the new fingerprint. |
| MOD-133 | There is no waiver of a gate. Gate 3 can be satisfied by a reduced bake-off sized by the user's time limit (spec 14 states the loss of statistical power). |

### 10.2 Running a bake-off

`model_bakeoff` is orchestration. Spec 14 owns the test sets, metrics and significance
rules for each role.

| ID | Requirement |
|---|---|
| MOD-140 | A bake-off is a background job (D-026) for one role. Candidates: the current model plus up to `models.bakeoff.max_candidates` (4 `[CAL]`) others, by default the cheaper and stronger alternatives from section 2 and any catalog model that passed gates 1 and 2. |
| MOD-141 | Before it starts, the tool returns an estimate per candidate: items, time (timing run for local models, rate limits for API models), tokens and cost, and peak memory for local models. A paid bake-off needs consent through elicitation, and the budget check of spec 13 applies; the cost class of a bake-off is in MOD-188. When its spend passes `models.bakeoff.overrun_factor` (1.2 `[CAL]`) times the estimate, the job pauses at the next checkpoint with `pause_reason = consent` and asks again with the updated estimate (OPS-033). |
| MOD-142 | For each candidate the job loads or connects, runs the spec 14 test set for the role (bundled sets, the corpus's golden queries, and test queries drafted from the corpus where the corpus is named), and records quality as spec 14 defines it, speed, cost, peak resident memory (`psutil`), parse-failure rate and dead-letter count. |
| MOD-143 | The job checkpoints per candidate and per test batch (MST-092). A failed candidate is recorded and the others continue. Corpus text goes to a cloud candidate only if the corpus's cloud permission allows it (MST-021, D-039). |
| MOD-144 | The report is stored under `<data home>/models/bakeoffs/<bakeoff_id>.json` and shown by `model_list`. It lists each candidate's quality with its interval (from spec 14), speed, cost per 1,000 items, memory, and failures. |
| MOD-145 | Recommendation rule: candidate C is recommended over the current model if spec 14 marks C's quality significantly better; or C is not significantly worse (both phrases as defined by EVL-096 and EVL-097) and is at least `models.bakeoff.speed_margin_pct` (30% `[CAL]`) faster or cheaper. Otherwise the report says "keep the current model". A candidate that fails a provenance or licence gate is never recommended. The recommendation never applies itself. |
| MOD-146 | An embedder bake-off embeds the test collection, not the whole corpus. The corpus-level check happens during the switch (10.3). |

### 10.3 Switching models

| ID | Requirement |
|---|---|
| MOD-150 | A switch is recommend, then approve (D-028). `model_assign` is gated per action (D-056): `assign`, `embed_switch_start`, `embed_switch_confirm`, `rollback` and `download` need approval; `draft`, `gate` and `embed_switch_cancel` do not. |
| MOD-151 | **LLM role.** On approval the new assignment applies at once to future calls. Existing derived artifacts stay valid (MST-121), keep their generator record (spec 01) and are not regenerated. No artifact status changes. `corpus_info` reports how many artifacts of the role were made by a model other than the current one, and a job to regenerate them is offered, with an estimate, but runs only if asked. |
| MOD-152 | **Embedder switch**, steps: (1) *Fit check*. Count chunks whose index text, as tokenized by the new model's tokenizer, exceeds its `max_input_tokens`, and say how many and what share. (2) *Estimate* time, disk and cost (MOD-066). The build is `cpu-heavy` for a local embedder: the user is told with the estimate and may defer it (master 6.3). It is `paid` for an API embedder, with consent as spec 13 section 4. (3) *Build* a new vector file for the new model beside the old one (`build_beside`, spec 02), checkpointed, at background priority. Queries keep using the old index. Chunks indexed while the build runs are embedded into the new space as well, so that coverage can complete. (4) *Check*: run the corpus's test queries (golden queries, or drafted ones, spec 14) on both indexes and report quality, latency and disk for each. (5) *Swap* only when the check has passed and on approval (MOD-158): call `activate_space(fingerprint)` (STO-124). It fails with `STO_SPACE_INCOMPLETE` unless every `indexed` chunk has a non-orphan row, embedded or `truncated`; on success one transaction sets the corpus's `embed` assignment, retires the old space and raises the index epoch (MST-123). The plugin calls it only when `coverage` (STO-105) shows no chunk missing. If chunks arrive between that check and the call, the error is not a failure: the swap waits for the embed job to cover them and the call is repeated, and an approval already given stays valid. (6) The old space is kept, marked `retired`, until removed on request (spec 13 reports its size; `delete_space`, STO-107). Rollback is MOD-160. |
| MOD-153 | Chunk boundaries and identifiers do not change on an embedder switch, because the sizing tokenizer is fixed per corpus (MST-127, ING-006). |
| MOD-154 | Chunks that exceed the new model's input limit are embedded from their first `max_input_tokens` tokens and flagged by the `truncated` column of their `embeddings` row (STO-105). The plugin states the count in step 1 and again in the check report, raises `MOD_EMBED_TRUNCATION` if the truncated share of chunks passes `models.embed.truncation_warn_pct` (5% `[CAL]`) and not otherwise, and recommends a model with a larger limit. It proceeds if the user approves; it does not refuse. Queries longer than the limit are truncated the same way. |
| MOD-155 | During step 3 the plugin never mixes vectors of two models in one index (MST-121). Cross-corpus queries embed the query once per distinct embedding model in use (D-032). |
| MOD-156 | Cancelling a switch before step 5 deletes the new vector file on request and changes nothing else. A crash resumes from the last checkpoint. |
| MOD-157 | A switch of a non-embedding local model (`rerank`, `nli`, `ner`) applies on approval. Pair verdicts cached by spec 08 are keyed by model fingerprint (CFL-031) and are bypassed, not deleted. A `ner` switch marks the T4 entity graph for rebuild by spec 04's rules. |
| MOD-159 | **Unusable embedder.** When a corpus's assigned embedder cannot be loaded on this machine (an imported corpus whose model is not installed, OPS-135), dense search is unavailable for it (TIR-010) and there is no working old index to compare against. The plugin offers two ways out: download the model, or pick a replacement (MOD-070) and build its space. In the second case the comparison of step 4 is skipped and reported as skipped, and the swap still needs approval. |
| MOD-158 | An embedder swap always needs both the check of step 4 to pass and approval. The check passes when spec 14 reports the new index not significantly worse than the old (EVL-097) on the corpus's test queries, with no query-embedding failures. Approval may be given in advance: with `models.embed.backfill = upgrade` the swap runs automatically when the check passes and `activate_space` accepts the coverage (MOD-152 step 5), and is recorded in the audit trail as approved in advance (open point 6). Otherwise the plugin asks when the new index is ready. A failed check never swaps; the plugin reports it and asks what to do. |
| MOD-160 | **Rollback.** While a retired space exists, `model_assign` with `action = rollback` calls `activate_space` on it (STO-124); nothing is rebuilt. If that returns `STO_SPACE_INCOMPLETE` (chunks were indexed after the space was retired), the plugin says how many chunks have no row, and offers an embed job under the old model's fingerprint that completes the coverage (STO-118; the old model must be on disk, else MOD-159 applies), after which the call is repeated. The job is `cpu-heavy` (MOD-188). Rollback needs approval (MOD-150). |

## 11. Provenance policy

Decision D-034. The plugin never bundles weights; the user downloads them.

| ID | Requirement |
|---|---|
| MOD-170 | `models.provenance` is `disclose` (default) or `strict`. |
| MOD-171 | Under `disclose`, default and adaptive selection consider only entries whose `license_class` is `permissive` (Apache-2.0, MIT, BSD or similar, MST-022). The user may choose others after the gate 1 warning (MOD-130). |
| MOD-172 | Whenever a model is selected, assigned, or offered for download, the plugin shows its `training_data_note` and `training_data_class`. An entry with `unknown` says so. |
| MOD-173 | Under `strict`, only entries with `training_data_class = documented_commercial_ok` can be selected or assigned, including by the user. Roles with no eligible model fall back as in MOD-003; `rerank` falls back to hybrid fusion alone and `nli` to level `free` (CFL-212). |
| MOD-174 | `training_data_class` is `documented_commercial_ok` only when the entry's `training_data_note` cites a publisher statement and its status is `verified`. Models are never inferred to be clean. |
| MOD-175 | When `strict` is set, or a profile is changed under it, the plugin lists every role that loses its default model, with the fallback for each: `embed` the fastest eligible model or, with none, keyword-only retrieval (MOD-073); `rerank` hybrid fusion alone; `nli` level `free` (CFL-212); `ner` no entity graph from T4 until an eligible model exists. Expect a CPU-only machine to lose its default reranker and `nli` model, since the small candidates have permissive weights but training data that is non-commercial, share-alike or undocumented (D-034; research 08, section 1). The plugin says this before the setting takes effect and proceeds on approval. |

Licence and training-data traps found by the research (research 03, 1.4; research 05,
4.4; CFL-211). The built-in catalog marks each:

| Item | Trap |
|---|---|
| EmbeddingGemma 1 (embeddinggemma-300m) | Gemma terms; EmbeddingGemma 2 is Apache-2.0. |
| jina-embeddings-v5-text-small and -nano, jina-reranker-v2 and v3, jina-colbert-v2 | CC BY-NC 4.0. FastEmbed lists some of them. |
| GLiREL, ReLiK | CC BY-NC-SA 4.0. No relation-extraction default comes from them. |
| Liquid LFM2 and later; Surya OCR weights | LFM Open License (commercial use only under US$10M annual revenue); Surya code is Apache-2.0 but its weights are restricted. |
| ColPali v1.3, ColQwen2.5 | Adapters MIT, but the base model is under Gemma terms or the Qwen Research License. |
| `cross-encoder/ms-marco-*` | Weights tagged Apache-2.0, trained on MS MARCO, which is non-commercial. IBM states it excluded MS MARCO for that reason from Granite. Needs counsel's review before it is a default. |
| NLI models | Permissive weights but training data such as ANLI (CC BY-NC 4.0); a 7B fact-check model has CC BY-NC weights (CFL-211). The default's own data (SNLI) is share-alike. Some small models with Apache-2.0 or MIT weights were trained on a dataset tagged CC BY-NC 4.0, or distilled from a teacher trained on ANLI (research 08, 2.2 and 3). |
| Llama family; Qwen3.8-Max | Llama community licence, restricted by policy; Qwen3.8-Max has a custom licence while the 27B is Apache-2.0, so a family does not share one licence. |
| jina-reranker-v1-tiny-en | Apache-2.0 weights; its own training-data terms were not verified (research 03, 5.3). |
| Test data | MS MARCO, ContractNLI, SNLI (share-alike) and Few-NERD (share-alike) are not bundled, nor is any other set under non-commercial or share-alike terms (research 05, 4.4; spec 14). |

## 12. Downloading models

| ID | Requirement |
|---|---|
| MOD-180 | A download is a separate approval for each model, never bundled with another approval (D-028). The prompt shows: model name, source URL and revision, file list, total size, free disk space, weights licence, training-data note, file format, and whether it needs custom code. Approval goes through elicitation, or a pending approval (MST-133). Declining is `MOD_DOWNLOAD_DECLINED` with `retryable` false. A download and an assignment write the audit events `model.download` and `model.assign` (OPS-097). |
| MOD-181 | Weights are cached under `models.cache_dir` (default `<data home>/models/weights/<key>/<revision>/`), user-level so every agent host shares them. Downloads are resumable and written to a temporary name, then renamed after the hash check. |
| MOD-182 | Revisions are pinned by commit hash. Each file's SHA-256 is checked against the catalog. If the catalog has none, the hash computed on first download is stored with `hash_unpinned` and a notice, and any later change is `MOD_HASH_MISMATCH`. |
| MOD-183 | Only safe formats load: safetensors, ONNX, GGUF, model2vec, and the language packages spec 15 allows. Pickle-based files (`.bin`, `.pt`, `.pkl`) are refused. `trust_remote_code` is always false. A model that needs custom code is refused unless the user listed it in `models.custom_code_allowlist` (D-028). Spec 15 owns the rules and the checks. |
| MOD-184 | After download the model loads with network access to model hubs disabled (offline flags set), and works with no network. A model served by Ollama or another server the user runs is fetched by that server, not the plugin. |
| MOD-185 | The plugin makes no model-hub call except an approved download and the scout's hub queries (MOD-110). |
| MOD-186 | **First-use download (M1).** The first operation that needs a role whose model is not on disk requests that model's download, with the approval of MOD-180 (D-028 (6)), as a pending approval or by elicitation (MST-133). The operations are: the embed step of an ingest job or an embed backfill (the floor embedder, and the sizing tokenizer's file, MOD-075); a `search` that needs a query embedding; from M2, a `rerank` step and an `nli` check. Work that does not need the model goes on: keyword indexing and keyword search are never held back (D-022). The job that needs the model is `paused` with `pause_reason = consent` until the approval is given (spec 13 section 4, step 7); a search with no embedder runs keyword-only and says so (MOD-003). A model declined in a session is not requested again in that session. `model_assign` with `action = download` is an explicit request, from M3; `setup` starts no download (PLG-271). The waiting job has `wait_for = download` and the pending approval has kind `download`; a denial cancels the waiting jobs with reason `download_declined` (OPS-089). |
| MOD-187 | **Timing after download.** When a download has finished and the hash check has passed, the timing run (MOD-060) measures that model, and its result is stored (MOD-062), before the model is used for a pick, an estimate or a conflict check. For an `nli` model this is MOD-063. The first-run order is therefore: download approved, download, timing, pick (MOD-076, MOD-070). |
| MOD-188 | **Cost class of each operation of this spec** (master 6.3). A class decides the consent of the operation, never its download approval: a download keeps the separate per-model approval of MOD-180 whatever its class. Each consent request names its `origin` and `mode` (OPS-020): gate 2 `model_gate`, a bake-off `bakeoff`, a switch build, rollback job, timing run or local bulk run `user_call` (or `system` when the plugin starts it), all `one_off`. |

| Operation | Class | Note |
|---|---|---|
| Hardware detection; catalog read; `model_list`, with or without `refresh`; community catalog fetch; scout hub queries; gate 1; `estimate_only` | `free` | No tokens and short. |
| Model download | `free`, plus the approval of MOD-180 | |
| Timing run | `cpu-heavy` | Its estimate is the upper bound of the measure caps (MOD-061). |
| Gate 2 for a local model | `free` | Seconds. |
| Gate 2 for an API LLM role | `paid` | Three calls (section 10.1); estimate and consent as OPS section 4. |
| Embedder switch build (MOD-152), embed backfill (MOD-070 step 9), rollback coverage job (MOD-160) | `cpu-heavy` for a local embedder; `paid` for an API embedder | Told with the estimate, may defer. The swap itself is a separate approval (MOD-158). |
| Bake-off (MOD-140) | The highest class among its candidates: `cpu-heavy` (local), `paid` (API), `delegated` (host-delegated judge) | A paid or delegated bake-off always asks and no standing budget covers it (OPS-038). A local one is told and deferrable. |
| Bulk run of an LLM role on a local model (MOD-005) | `cpu-heavy` | |
| Bulk or lazy run on an API provider | `paid` | |
| Host-delegated work (MOD-028) | `delegated` | |

## 13. Calling behaviour

| ID | Requirement |
|---|---|
| MOD-190 | Concurrency per provider: `providers.<name>.max_concurrency`. Defaults `[CAL]`: `anthropic` 8, `openai_compatible` 4 (1 when the base URL is loopback, since a CPU server is already saturated, research 03, 7.5), `local` 1 model call at a time with the runtime's own threads. |
| MOD-191 | Rate limits and transient errors (HTTP 429, 529, 5xx, connection reset, timeout) are retried with exponential backoff: base `models.calls.backoff_base_s` (1 s `[CAL]`), factor 2, full jitter, cap `models.calls.backoff_cap_s` (60 s `[CAL]`), at most `models.calls.max_retries` (5 `[CAL]`). A `retry-after` header sets the minimum wait. After the limit the unit is recorded as failed for the job's retry policy, not dropped. Other 4xx errors are not retried. Sustained 429s halve the provider's concurrency for the rest of the job. |
| MOD-192 | Timeouts `[CAL]`: connect `models.calls.timeout_connect_s` 10 s; read `models.calls.timeout_read_s` 120 s for API text; `models.calls.timeout_embed_s` 60 s for embedding requests; `models.calls.timeout_local_llm_s` 600 s for a local LLM on the `cpu` profile (measured 24 to 150 s per call, research 03, 6.4). |
| MOD-193 | Embedding batches: local runtimes use batch `models.embed.batch_local` 32 (`models.embed.batch_torch` 16 for torch) `[CAL]`, the settings of the research benchmark, not shown to be best (research 03, 3.4; spec 04 section 5.3 step 4 marks it `[CAL]` too), with texts sorted by length; API embedding requests use up to `models.embed.batch_api` 64 inputs `[CAL]`. Embedding checkpoints after every batch written (MST-092). |
| MOD-194 | Eager bulk work on `anthropic` uses the Batch API: batches of at most 10,000 requests `[CAL]` (the API accepts 100,000 `[LIT: research 03, 7.1]`), polled every 60 s `[CAL]`, each request keyed by its work-unit id. Results unpack to the same path as synchronous calls. A request that expires is not billed and is resubmitted once (batches expire after 24 h, typically finish within an hour `[LIT: research 03, 7.1]`). Lazy and interactive work uses synchronous calls. An open batch can be cancelled (`cancel_batch`): requests already finished keep their results and usage, which are recorded and billed; the rest return to pending (OPS-016). |
| MOD-195 | **Parsing.** Every parse of model output strips code fences and surrounding prose, takes the first JSON value, validates it against the schema, and coerces numeric strings. On failure the call is retried once with the validation error appended. On a second failure the unit goes to the dead-letter list and the job continues (MST-042). The record holds role, input ids, error, and the response truncated to `models.calls.record_chars` (2,000 `[CAL]`) characters. |
| MOD-196 | **Structured output by provider kind.** `anthropic`: native structured outputs with the JSON schema (research 03, 6.1), plus validation. `openai_compatible`: `response_format` of type `json_schema` (Ollama's `format` parameter), the schema repeated in the prompt, temperature 0, and always validated, because Ollama does not document grammar-constrained decoding (research 03, 6.3). For Qwen3.5, thinking is turned off (`enable_thinking: false`). `host_delegated`: the schema travels in the work item and is validated on submit. Compatibility with `strict` is not assumed on any OpenAI-compatible server. |
| MOD-197 | The OpenAI-compatible adapter never sends `strict`-dependent features to a server that has not shown support in discovery or the smoke test. A server that rejects `json_schema` is retried once with plain JSON mode and the schema in the prompt, and the downgrade is recorded on the provider. |
| MOD-198 | Every call's prompt template is identified by a SHA-256 stored as `prompt_sha256` in the generator record (spec 01). Calls on documents use the untrusted-content envelope (spec 15). A chunk for which `llm_excluded(native_flags)` is true (SEC-043) is not placed in a prompt; the skip is counted with reason `injection_suspected`. |
| MOD-199 | A provider is unreachable for a job when one call has used all `models.calls.max_retries` retries of MOD-191 on a connection-class failure (timeout, connection reset, 5xx or 529). The plugin then emits `MOD_PROVIDER_UNREACHABLE` as a notice once per job and degrades as MOD-003 for calls made outside a job. A job that cannot proceed pauses with its checkpoint and the reason `provider_unreachable` (MST-091) and is retried when the user resumes it. |

## 14. Cost and time estimates

Specs 04, 06 and 13 call `estimate(role, items, tokens_in, tokens_out, mode)`, with an
optional `cache` argument; MOD-066 defines it, and this section defines the cost side.

| Output field | Meaning |
|---|---|
| `cost_usd` | `{low, expected}`; zero for `local`, `delegated` and `none`. |
| `time_s` | `{low, expected}`. Wall-clock: from the timing run for local models, from published rate limits for API models (MOD-223), from the accept rate for host-delegated work (MOD-226). |
| `basis` | `measured`, `observed_rate`, `catalog_price`, `extrapolated`, `unmeasured` (MOD-066). |
| `price_as_of`, `price_stale` | Date of the price used and whether it is stale. |

| ID | Requirement |
|---|---|
| MOD-220 | Prices live in the catalog `price` record (section 8). The built-in prices of Claude Haiku 5.5 and gpt-5-nano were read from the vendors' own pages (the prompt-caching page and the OpenAI pricing page) on 2026-11-14 `[LIT: research 03, 6.1]`; those of Claude Sonnet 5.5 and Claude Opus 5.5 from Anthropic's pricing page on 2026-11-18. All are `verified`. Per million tokens: Sonnet 5.5 $2 input, $2.50 five-minute cache write, $0.10 cached read, $10 output; Opus 5.5 $4, $5, $0.20, $20 (their cached read is 0.05 times input, not 0.1); Haiku 5.5 $0.10, $0.125, $0.01, $0.50 up to a prompt of 100,000 tokens and $0.50, $0.625, $0.05, $2.50 above it (`long_prompt`); the Batch API halves input and output for all three. A community catalog update (section 9.2) or a user entry may replace any price. The plugin does not scrape prices. |
| MOD-221 | A price older than `models.price_stale_days` (90 `[CAL]`) is stale. Estimates using it carry `price_stale`, show the date, and raise `expected` cost by `models.estimate.stale_widen_pct` (25 `[CAL]`), leaving `low` unchanged. `MOD_PRICE_STALE` is a notice once per session. A stale price never blocks an operation. |
| MOD-222 | Cost: `items * (tokens_in * price_in + tokens_out * price_out) / 1e6`, plus the cache term of MOD-226 when `cache` is given, with the `batch_discount` applied in `batch` mode. Without counts, `models.estimate.default_tokens_in` (800) input and `models.estimate.default_tokens_out` (100) output tokens per chunk `[LIT: research 03, 7.1]`. |
| MOD-223 | API wall-clock is the lowest of requests per minute, input tokens per minute divided by tokens in, and output tokens per minute divided by tokens out, for the account's tier `[LIT: research 03, 7.1]`; input tokens per minute count only uncached tokens and cache writes. The tier is unknown to the plugin, so the Start tier (4,000 requests, 2M input and 400K output tokens per minute) is assumed and labelled. In `batch` mode `expected` is 3,600 s per wave of `models.calls.batch_queue_requests` (200,000 `[LIT: research 03, 7.1]`, the lowest queue depth) requests, because most batches finish within one hour `[LIT: research 03, 7.1]`; the screen adds "at most 24 h". |
| MOD-224 | An estimate for a local model with no timing is labelled `extrapolated` or `unmeasured` (MOD-065). |
| MOD-225 | An LLM-role operation never starts without its estimate having been computed and passed to the consent path (MST-014; spec 06, spec 13). |
| MOD-226 | **Cache inputs and delegated work.** `cache` is `{prefix_tokens, calls_per_prefix}`. When `calls_per_prefix` is 2 or more, the cache term is, per prefix, one write at the cache-write price and `calls_per_prefix - 1` reads at the cached-read price, over `prefix_tokens`, for `items / calls_per_prefix` prefixes; `tokens_in` then excludes the prefix. With fewer than 2 calls per prefix there is no cache term (MOD-012). Check, from research 03, 7.3: Haiku 5.5, 10,000 chunks, 800 in, 100 out, `prefix_tokens` 5,000, `calls_per_prefix` 6 gives $1.30 for the base calls plus 1,666.7 prefixes at $0.000875 (one write at 1.25 times $0.10 and five reads at $0.01 per million tokens) which is $1.46, a total of $2.76 synchronous and $1.38 in `batch` mode (TIR-112). In `delegated` mode `cost_usd` is zero and `time_s.expected` is `items` divided by the accept rate of the job so far, `basis = observed_rate`; before any item is accepted the rate is `models.work.assumed_items_per_min` (10 `[CAL]`; unmeasured, open point 2) and `basis = unmeasured`. |

Headline figures, one LLM call per chunk, Claude Haiku 5.5 ($0.10 input, $0.01 cached
read, $0.50 output per million tokens; Batch half price)
`[LIT: research 03, 7.2 to 7.4]`:

| Case | 10k chunks | 100k chunks | 1M chunks |
|---|---|---|---|
| 800 in, 100 out: synchronous / Batch | $1.30 / $0.65 | $13.00 / $6.50 | $130.00 / $65.00 |
| With a 5,000-token cached document prefix: synchronous / Batch | $2.76 / $1.38 | $27.58 / $13.79 | $275.83 / $137.92 |
| Synchronous wall-clock, Start tier | about 4 min | about 40 min | about 6.7 h |
| Local, `cpu` profile (Qwen3.5-2B, measured) | 2.8 to 6 days | 28 to 60 days | 280 to 600 days |

Other prices in the built-in catalog (per million input / output tokens): gpt-5-nano
$0.05 / $0.40 `[LIT: research 03, 6.1]`; Sonnet 5.5 $2 / $10 and Opus 5.5 $4 / $20
`[LIT: Anthropic pricing page, read 2026-11-18]` (MOD-220).

## 15. Fingerprints

| ID | Requirement |
|---|---|
| MOD-240 | The **model fingerprint** (master spec section 4) is the first 16 hex of SHA-256 over canonical JSON of: `provider_kind`, `model_id`, weights `revision` or the sha256 of each file, `runtime` and `quantization`, `query_prefix`, `document_prefix`, `pooling`, `normalize`, the dimensions in use (after any MRL truncation), and the input limit in use. |
| MOD-241 | An embedding index asset records the model fingerprint (MST-121). A different fingerprint marks the vectors stale and a new vector file is needed; vectors are never mixed. Changing only the serving endpoint for identical files and settings leaves the fingerprint unchanged. |
| MOD-242 | For an LLM role the generator record's fingerprint (spec 01) hashes `model_id`, the prompt template hash, and sampling parameters. The model string a provider returns is stored as `model_version` in the generator record, not hashed, so a provider's alias update does not mark every artifact stale. For host-delegated work the `model_id` hashed is the constant `host_delegated`; the name the subagent reports is self-reported, stored in `model_version` and never hashed (MOD-024), so artifact ids do not change when the session's model does. |
| MOD-243 | Cached verdicts (CFL-031, CFL-046) and gate and timing records are keyed by the model fingerprint. |
| MOD-244 | `model_list` and `corpus_info` show each assigned model's fingerprint. |

## 16. Python and packaging constraints

| ID | Requirement |
|---|---|
| MOD-250 | The plugin pins a uv-managed Python 3.12 or 3.13 (MST-051, D-035). Reason: several ML packages lack wheels for 3.14 on Windows. The research found no wheel for llama-cpp-python, hnswlib and paddlepaddle on 3.14, and python-doctr resolves only by pulling a TensorFlow-class dependency tree (research 03, 3.2). Packages the research resolved on 3.14 (onnxruntime, fastembed, torch, sentence-transformers, model2vec, openvino, spaCy, GLiNER, anthropic, openai, psutil, py-cpuinfo) are expected to have at least equal coverage on 3.12 and 3.13; a continuous-integration step verifies this with wheels-only installs on each supported operating system. |
| MOD-251 | In-process llama.cpp bindings are not used. Local GGUF models are served by Ollama or a `llama-server` binary that the user runs, and reached through the OpenAI-compatible adapter (research 03, 2 item 9). |
| MOD-252 | Packaging: the base install holds the Anthropic and OpenAI SDKs, `model2vec`, `onnxruntime`, `tokenizers` and `fastembed` (the ONNX loader for the models it lists, research 03, 3.2), `keyring` (the operating system credential store, MOD-041; added at M4) and `cryptography` (Ed25519 verification, MOD-106; added at M3). Their licences, read from the package index on 2026-11-18: `fastembed` Apache-2.0, `keyring` MIT, `cryptography` Apache-2.0 or BSD-3-Clause. `fastembed` requires `tqdm` (MPL-2.0 and MIT) and, through `requests`, `certifi` (MPL-2.0); both are on the owner-approved list of D-045. The SDKs use `httpx2` (BSD-3-Clause), not `httpx` (research 09). On macOS the base install needs Apple Silicon and macOS 14 or later, the minimum of the `onnxruntime` arm64 wheels (D-048; research 09, section 5). The licence of every package in the lock, transitive ones included, is checked before the M1 plan is approved (D-009). Heavier runtimes are extras the user installs: `torch` (torch with sentence-transformers), `ner` (spaCy and GLiNER) and `openvino`. A missing extra is a missing capability (MST-102), named in the notice with the install command. |
| MOD-253 | Every bundled dependency is MIT, Apache-2.0, BSD or similar (MST-022). |

## 17. The tools

Spec 10 turns these into schemas. All five are in the `admin` toolset. `model_assign` and `model_bakeoff` are delivered at M3 and the work tools at M4. Before M3 a download is requested by first use (MOD-186) and `embed` is assigned with `retrellys config set models.assign.embed.provider` and `.model` (scope corpus) at a terminal, which writes the corpus's `embed_assignment` (MOD-001, CFG-037, CFG-261; the `config` tool does not write class T keys, spec 12 section 8).

**`model_list`.** Lists models and their state. Inputs: `role` (optional), `view` (`assigned`, `catalog`, `discovered`, `drafts`, `bakeoffs`, `all`; default `assigned`), `corpus` (optional, for per-corpus assignment and the adaptive pick record), `refresh` (run live discovery). Output per model: key, roles, layer, installed, sizes, `license_class`, training-data note and class, field statuses that are not verified, gate results, timing results, fingerprint, assigned roles, price and `price_stale`. Also reports hardware profile and timing age. Errors: `MOD_UNKNOWN_ROLE`.

**`model_bakeoff`.** Starts a bake-off job (10.2). Inputs: `role`, `candidates` (catalog keys; default per MOD-140), `corpus` (optional), `estimate_only`, `time_limit_minutes` (optional, reduced bake-off). Output: estimate per candidate, then `job_id`. A paid run asks consent. Errors: `MOD_GATE_FAILED` (a candidate has not passed gates 1 and 2; the response lists them, and gate runs are offered), `MOD_DOWNLOAD_DECLINED`, `MOD_UNKNOWN_ROLE`, budget errors from spec 13.

**`model_assign`.** Gated per action (MOD-150, D-056). Inputs: `role`, `model` (catalog key), `provider`, `scope` (`user` or a corpus), `action`. Actions: `assign` (LLM-role or non-embedding apply, MOD-151, MOD-157); `embed_switch_start` (steps 1 to 4 of MOD-152, returns `job_id` and the fit-check result); `embed_switch_confirm` (step 5); `embed_switch_cancel`; `rollback` (MOD-160); `draft` (the scout stores a draft; `entry` holds the catalog entry fields of section 8); `download` (approved download, section 12); `gate` (run gate 1 or 2, chosen by `gate`). The result carries the provenance note, estimates, and what changes. Errors: `MOD_GATE_FAILED`, `MOD_LICENCE_BLOCKED`, `MOD_CUSTOM_CODE_REFUSED`, `MOD_PROVENANCE_BLOCKED`, `MOD_DOWNLOAD_DECLINED`, `MOD_HASH_MISMATCH`, `MOD_MODEL_NOT_INSTALLED`.

**`work_next`.** Inputs: `role` (optional), `corpus` (optional; when neither is given the oldest pending item decides both, MOD-021), `max_items` (optional, capped by MOD-021). Output: a batch (`batch_id`, `lease_token`, `lease_expires_at`, items as in 4.1) or an empty batch, plus progress (MOD-027). No approval is needed: the job's estimate was approved when it was created (MOD-028). Errors: `MOD_WORK_DISABLED` (no job uses `host_delegated`).

**`work_submit`.** Inputs: `batch_id`, `lease_token`, `results` (one per item: `item_id`, the output object), and optionally `reported_model` (MOD-024). Output per item: `accepted`, `already_accepted`, `rejected` with reasons and whether it will be re-issued, `dead`, or `refused` (MOD-026, with `MOD_LEASE_SUPERSEDED`); plus progress. Errors: `MOD_BATCH_UNKNOWN`, `MOD_LEASE_EXPIRED` (whole batch lapsed and re-issued), `MOD_LEASE_SUPERSEDED` (per item).

| Error or notice code | Meaning | `retryable` |
|---|---|---|
| `MOD_AUTH_FAILED`, `MOD_MODEL_NOT_INSTALLED` | Credential rejected; weights not on disk | no |
| `MOD_PROVIDER_UNREACHABLE` | Provider down after retries | yes |
| `MOD_GATE_FAILED`, `MOD_LICENCE_BLOCKED`, `MOD_PROVENANCE_BLOCKED`, `MOD_CUSTOM_CODE_REFUSED` | A gate or policy blocked the model | no |
| `MOD_CATALOG_SIGNATURE_INVALID`, `MOD_HASH_MISMATCH`, `MOD_CREDENTIAL_IN_PROJECT_FILE` | Integrity check failed; a project file holds a key | no |
| `MOD_CATALOG_EXPIRED` | notice: the community catalog's signed data is past `expires_at`; the previous file is kept (MOD-108) | no |
| `MOD_BATCH_UNKNOWN`, `MOD_LEASE_EXPIRED`, `MOD_LEASE_SUPERSEDED`, `MOD_WORK_DISABLED` | Work-protocol errors | no |
| `MOD_TIMING_STALE`, `MOD_PRICE_STALE`, `MOD_EMBED_TRUNCATION` | Notices (MST-201) | not applicable |

## 18. Configuration keys

Spec 12 compiles these.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `hardware.profile` | text | `auto` | `auto`, `cpu`, `gpu-small`, `gpu-large`, `apple`. |
| `hardware.detected`, `hardware.timings` | table | written by plugin | Detection results (MOD-052); timing results (MOD-062). |
| `hardware.threads`, `hardware.background_threads` | int | 0, 0 | Threads for foreground and background work; 0 means physical cores, and physical cores minus one for background (MOD-054). |
| `hardware.timing_max_age_days` | int | 90 `[CAL]` | Age after which timings are stale. |
| `providers.<name>.kind` | text | unset | `anthropic`, `openai_compatible`, `local`, `host_delegated`, `none` (`none` is a value, not the default). |
| `providers.<name>.base_url` | text | none | For `openai_compatible`. |
| `providers.<name>.credential_ref` | text | none | A reference (MOD-040). |
| `providers.<name>.max_concurrency` | int | per MOD-190 | Concurrent calls. |
| `models.assign.<role>.provider`, `.model` | text | per section 2 | Role assignment; the corpus layer may override `embed` and other roles. |
| `models.default_provider` | text | `auto` | Provider kind for LLM roles with no explicit assignment: `auto` (MOD-002), `anthropic`, `openai_compatible`, `host_delegated`, `none`. |
| `models.provenance` | text | `disclose` | `disclose` or `strict`. |
| `models.licence_overrides` | list | empty | Catalog keys the user accepted despite a restricted licence. |
| `models.custom_code_allowlist` | list | empty | Catalog keys allowed to run custom code. User config only. |
| `models.cache_dir` | text | `<data home>/models/weights` | Weight cache. |
| `models.embed.time_budget_minutes` | int | 30 `[CAL]` | Adaptive budget (D-033). |
| `models.embed.backfill` | text | `ask` | `off`, `ask`, `upgrade` (advance approval to swap once the check passes, MOD-158). |
| `models.embed.backfill_budget_hours` | int | 8 `[CAL]` | Longest backfill offered. |
| `models.embed.truncation_warn_pct` | int | 5 `[CAL]` | Share of truncated chunks that raises a notice. |
| `models.catalog.community_enabled` | bool | false | Opt-in community catalog. |
| `models.catalog.check_days` | int | 30 `[CAL]` | Interval between update checks when enabled. |
| `models.scout.max_drafts` | int | 20 `[CAL]` | Drafts per run. |
| `models.bakeoff.max_candidates`, `.overrun_factor`, `.speed_margin_pct` | int, float, int | 4, 1.2, 30 `[CAL]` | MOD-140, MOD-141, MOD-145. |
| `models.price_stale_days` | int | 90 `[CAL]` | MOD-221. |
| `models.calls.max_retries`, `.timeout_read_s` | int | 5, 120 `[CAL]` | MOD-191, MOD-192. |
| `models.calls.batch_requests`, `.batch_poll_s` | int | 10000, 60 `[CAL]` | Requests per Batch API batch; poll interval (MOD-194). |
| `models.work.batch_items`, `.max_batch_items` | int | 20, 50 `[CAL]` | MOD-021. |
| `models.work.lease_s`, `.max_lease_expiries`, `.max_attempts` | int | 900, 3, 2 `[CAL]` | MOD-022, MOD-023, MOD-025. |
| `models.work.volume_warn_items` | int | 500 `[CAL]` | MOD-029. |
| `models.work.prefix_max_overlap_pct`, `.assumed_items_per_min` | int | 50, 10 `[CAL]` | Largest share of the chunk a `prefix` may reproduce (MOD-024); items per minute assumed before any is accepted (MOD-226). |
| `models.fit.ram_share_pct` | int | 60 `[CAL]` | Share of total RAM or VRAM a model may use before gate 1 warns and `pick_embedder` excludes it (MOD-070, gate 1). |
| `models.embed.batch_local`, `.batch_torch`, `.batch_api` | int | 32, 16, 64 `[CAL]` | Embedding batch sizes (MOD-193). |
| `models.embed.write_overhead`, `.multilingual_share_pct` | number, int | 1.1, 10 `[CAL]` | Index-write allowance and non-English share that selects the multilingual floor (section 7, steps 4 and 7). |
| `models.embed.est_chars_per_token`, `.est_chunk_tokens` | int | 4, 350 `[CAL]` | Size estimate before chunking (section 7, step 1). |
| `models.timing.repeats`, `.noisy_pct`, `.max_measure_s` | int | 3, 30, 60 `[CAL]` | MOD-061. |
| `models.timing.embed_passages`, `.nli_pairs`, `.ner_words` | int | 64 `[LIT]`, 8, 5000 `[CAL]` | Workload sizes of the timing run (section 6.2). |
| `models.calls.timeout_connect_s`, `.timeout_embed_s`, `.timeout_local_llm_s` | int | 10, 60, 600 `[CAL]` | MOD-192. |
| `models.calls.backoff_base_s`, `.backoff_cap_s`, `.record_chars` | int | 1, 60, 2000 `[CAL]` | MOD-191, MOD-195. |
| `models.calls.batch_queue_requests` | int | 200000 `[LIT]` | Requests per Batch API wave in time estimates (MOD-223). |
| `models.estimate.low_pct`, `.stale_widen_pct` | int | 20, 25 `[CAL]` | MOD-066, MOD-221. |
| `models.estimate.default_tokens_in`, `.default_tokens_out` | int | 800, 100 `[LIT]` | Tokens per chunk when the caller gives none (MOD-222). |

## 19. Milestones (D-041)

| Milestone | What this spec delivers |
|---|---|
| M1 | `EmbeddingProvider` and `local` kind (model2vec, ONNX); the built-in catalog file read-only; role assignment for `embed`; hardware detection; the timing run for `embed`; first-use download approval and timing after download (MOD-186, MOD-187), the first-run pick and one offer to time a stronger candidate (MOD-076, MOD-077), the weight cache; fingerprints; `estimate` for local models (MOD-066); cost classes (MOD-188). Default is the static embedder; the adaptive pick is a fixed floor until M3, apart from the offer of MOD-077. |
| M2 | `RerankProvider`, `ClassifyProvider` for `nli`; timing run extended to `rerank` and `nli` (MOD-063); gate 1 and 2 checks at download; provenance policy; the `nli` default of section 2.1, confirmed by the timing run and a bake-off (open point 1). |
| M3 | Catalog layers, live discovery, community catalog, scout, gates, bake-off, `model_list`, `model_bakeoff`, `model_assign`, adaptive selection with backfill and side-by-side re-embedding (sections 7, 9, 10); Apple GPU acceleration through the `torch` extra (MOD-055, D-053). |
| M4 | `anthropic` and `openai_compatible` text providers, credentials (MOD-040 to MOD-045, so no key is stored before M4), Batch API, structured output, cost estimates and price handling (MOD-220 to MOD-226); host-delegated work with `work_next` and `work_submit`. |
| Later | `ner` with T4 (M5); `extract` and `summarize` with T5 (M6); `vision` with rich ingestion (M7). |

## 20. Open points

1. **`nli` CPU latency and input limit.** The default is named in section 2.1 from research 08, but no source reports a CPU latency for any NLI model, so the figures in section 2.1 are estimates. The research also could not confirm the default's maximum input length (512 tokens assumed) or that its int8 build runs on the reference CPU. The timing run (MOD-063) and the M2 bake-off settle all three. Share-alike training data (SNLI): settled by D-046. The model stays the default, the catalog's training-data note discloses it (MOD-172), and the legal question goes to the review recommended before commercial distribution.
2. **Host-delegated throughput.** Items per minute for a subagent are unmeasured, so the lease, batch and warning defaults are `[CAL]`. The model name a subagent reports is self-reported and the server cannot verify it.
3. **Estimated speeds.** Speeds for the `gpu-small`, `gpu-large` and `apple` profiles, for ONNX or OpenVINO Granite R2, for Qwen3-Reranker on CPU and for GLiNER are estimates or unmeasured (research 03, 14; research 11 found no published Apple speed for the 0.6B Qwen3 models), so the defaults in 2.1 for those are starting values until the timing run measures them. On `apple` they run on ONNX Runtime on the CPU until M3 (D-053): community ONNX builds exist (Qwen3-Embedding-0.6B in fp32, fp16, int8 and q4; Qwen3-Reranker-0.6B in q4 only), and Qwen3-Reranker scores by the yes/no logits of a causal model, so it needs its own scoring adapter, specified in the M2 plan with the `rerank` role. Measuring them on the development Mac needs the owner's approval first (about 3 to 4 GB of downloads). `strength_rank` is curated because vendor scores are not comparable across benchmarks (research 03, 3.1).
4. **Signing key custody.** Settled by D-065: MOD-108.
5. **Start of a long local bulk run.** Master 6.3 gives a local run the class `cpu-heavy`: the user is told and may defer, and no approval is asked (MOD-005, MOD-188). A local bulk run on the `cpu` profile can take days (MOD-004). Options: (a) keep master 6.3, start unless deferred; (b) add to master 6.3 a rule that a `cpu-heavy` estimate above a stated time asks first; (c) refuse local bulk runs on `cpu`. Recommendation: (b), because (a) can start a multi-day run unasked and (c) refuses what D-033 says not to refuse. It needs a master spec change.
6. **Automatic swap under `models.embed.backfill = upgrade`.** D-028 (5) says an embedding switch swaps on approval; MOD-158 treats the `upgrade` setting, written by a person, as an approval in advance, recorded in the audit trail, and swaps when the check passes. Options: (a) keep this reading; (b) remove `upgrade`, so every swap asks; (c) keep `upgrade` for the build only, and the swap becomes a pending approval. Recommendation: (a), since D-033 expects a swap "once complete" and the person approved it in a written setting, but it is the owner's reading of D-028 to confirm.
7. **Vision through host-delegated work.** A work item carries text only (spec 10 `work_next` has no image field), so `vision` cannot be delegated (MOD-034). Options: add an image reference to the item in spec 10, or leave `vision` to API and local providers. Recommendation: leave it, since figure descriptions are off by default and D-023 aims host-delegated work at small lazy text jobs.
8. **Facts to check.** Settled on 2026-11-18: the Qwen3-Embedding-4B and -8B licence (section 2.1), the licences of `fastembed`, `keyring` and `cryptography` (MOD-252) and the Sonnet 5.5 and Opus 5.5 prices (MOD-220). `tqdm` and `certifi` are allowed by D-045; research 09 (2026-11-20) lists the transitive licences of the base install, and the lock's are checked again in the M1 plan.
9. **Rollback and a retired space.** Settled: STO-118 now lets `reopen_space` set the retired space back to `building`, the coverage job of MOD-160 appends the missing rows, and `activate_space` runs unchanged (STO-124).
