# 12. Catalog signing, terminal detection, SDK environment variables, ingestion-time poisoning flags

Date of research: 2026-11-20. Web only; nothing installed, downloaded or run.
Labels: **[V]** verified from a primary source (official docs, source code, paper, PyPI metadata); **[S]** taken from a secondary source (blog, issue, search summary); **[U]** unverified.
Note: the fetch tool summarises pages with a small model, so "verified" means read from the primary page through that summary, not byte-checked.
No page contained instructions addressed to an AI assistant.

---

## 1. Release and catalog signing for a one-maintainer project

**Question.** What is a minimal, safe way for one maintainer to publish wheels to PyPI from GitHub Actions and to sign a TOML model catalog that clients verify offline?

### 1.1 Conclusion

- Use PyPI Trusted Publishing for wheels. It needs no long-lived secret. Attestations come with it at no extra effort.
- Sign the catalog with a separate Ed25519 key (minisign format or raw Ed25519). Keep it offline, not in GitHub Actions. Ship at least two trusted public keys in the client (current plus a pre-generated, offline backup) and put an expiry and a monotonic version in the signed payload.
- Trusted Publishing and attestations do not protect the catalog. They cover only files uploaded to PyPI.

### 1.2 (a) PyPI trusted publishing and PEP 740 attestations

| Claim | Label | Source |
|---|---|---|
| GitHub Actions issues a short-lived OIDC token. PyPI checks it against the publisher configured for the project and returns a project-scoped API token that expires after 15 minutes. No manual API token is needed; the only manual step is configuring the publisher on PyPI. | V | https://docs.pypi.org/trusted-publishers/ |
| What it protects against: theft of a long-lived upload token, which stays usable until someone notices. It does not address other secrets in CI. | V | same |
| Attestations (PEP 740) bind each wheel/sdist digest to a publishing identity. Accepted identities are Trusted Publishers (GitHub Actions, GitLab CI/CD, Google Cloud). At most two attestations per file (SLSA Provenance, PyPI Publish). | V | https://docs.pypi.org/attestations/ |
| Signing is keyless: an ephemeral keypair, a Fulcio certificate bound to the OIDC identity, entries in transparency logs; the private key is discarded. PyPI requires inclusion proofs before treating an attestation as verified. | V | https://docs.pypi.org/attestations/security-model/ |
| An attestation proves where a file came from and that it was not changed after the build. It does not prove the code is benign. A compromised workflow or repository still produces valid attestations. A change of publishing identity between releases is detectable. | V | https://docs.pypi.org/attestations/security-model/ |
| Attestations are on by default when publishing with the PyPA GitHub publish action via Trusted Publishing (default since 29 Oct 2024). | S | https://blog.pypi.org/posts/2024-11-14-pypi-now-supports-digital-attestations/ (seen via search summary) |
| Trusted Publishing is not a substitute for limiting who can trigger the publish workflow. | S/V | security-model page above |
| PEP 458 (TUF for PyPI) has status Accepted. I found no 2025/2026 source on whether PyPI serves TUF metadata. | V (status) / U (deployment) | https://peps.python.org/pep-0458/ |

Practical settings for one maintainer (my recommendation, standard practice, not from one source): a dedicated `release` GitHub environment on the publisher entry, required reviewer = the maintainer, 2FA on GitHub and PyPI, publish job separate from build job, tags protected.

### 1.3 (b) Signing a data file verified offline with an embedded public key

Key-format facts (minisign, [V] from https://jedisct1.github.io/minisign/):

- Public key = algorithm `Ed` + 8-byte random key ID + Ed25519 public key. Signatures carry the key ID.
- Default is the pre-hashed `ED` variant (BLAKE2b-512 of the file); the legacy `Ed` variant is to be removed; new implementations must use the hashed format.
- The signature file has a "trusted comment" covered by a global signature. The page suggests putting a file name, timestamp or version number there to stop downgrades.
- The secret key is encrypted with scrypt and a password.
- The page gives no rotation guidance and states no license. Licence of the minisign tool itself: **[U]** (not read; check the repository before depending on the tool). Verification can be done with any Ed25519 library (for example PyNaCl or `cryptography`, both permissive), so the client need not bundle minisign.

How others handle key custody and rotation:

| Project / system | Practice | Label | Source |
|---|---|---|---|
| TUF (as used by RSTUF) | Root keys kept offline; a threshold of root keys (example: 5 keys, threshold 2). | S | https://repository-service-tuf.readthedocs.io/en/stable/guide/general/keys.html |
| TUF (Foundries.io docs) | A rotation signs the new root with the previous root key, so the handover is verifiable. Losing the offline root means no future key updates are possible. | S | https://docs.foundries.io/88/reference-manual/security/offline-keys.html |
| python-tuf example | "Highly recommended" to require a threshold of multiple keys for root metadata. | S | https://sources.debian.org/src/python-tuf/6.0.0-2/examples/manual_repo/basic_repo.py |
| Debian APT | The new public key ships next to the old one in a keyring package (overlap); archive signing keys expire regularly (about three years); stable releases are signed by two keys; `Signed-By` limits which keys may sign a repository. | S | https://wiki.debian.org/DebianRepository/UseThirdParty , https://ftp-master.debian.org/keys.html |
| Sigstore (PyPI attestations) | No long-lived signing key; trust rests on OIDC identity plus public logs. | V | https://docs.pypi.org/attestations/security-model/ |

I could not verify how Homebrew or rustup verify their artefacts from a primary source in this session. Do not cite them.

**Where the private key lives** (comparison for one maintainer):

| Option | Protects against | Weakness | Fit |
|---|---|---|---|
| Hardware key (YubiKey-type) holding the key | Malware copying the key | Ed25519 support varies by device and tool; **[U]** for minisign/hardware integration | Best if the maintainer already owns one |
| Encrypted minisign key file, offline machine or encrypted volume, password in a password manager, offline backup copy | Remote theft; CI compromise | Loss of both copies = loss of the key; human error | Good, simple |
| GitHub Actions secret | Convenience | A compromised workflow, dependency or PR-triggered job can sign anything. Makes the catalog exactly as safe as the CI. | Not recommended for the catalog key |
| Cloud KMS | Key never leaves HSM | Cost, vendor account, still needs credentials in CI (OIDC federation avoids a static secret) | Overkill for one person; **[U]** on current pricing |
| Sigstore keyless for the catalog (cosign-style bundle with a GitHub OIDC identity) | No key to lose | Client needs Sigstore trust root and a verifier library; offline verification needs a bundle plus a trusted root; **[U]** on how small the client dependency is | Possible later; heavier than Ed25519 |

**Rotation and recovery scheme that works with an embedded key** (design proposal, derived from the practices above; not copied from one project):

1. The client ships a keyring of N public keys (suggest 2): a **signing key** and a **backup key**, each with an `expires` date. The backup private key is generated at the same time, stored offline in a different place, and never used for routine signing.
2. The catalog payload (inside the signed bytes) includes `version` (monotonic integer), `issued_at`, `expires_at` (suggest 90 days to a year; **[CAL]**), and optionally `trusted_keys` for the next release. The client rejects a lower `version` than it last saw (anti-rollback) and a stale `expires_at` (anti-freeze, as TUF does).
3. Routine rotation: ship the new public key in a client release while the old key is still valid; sign the catalog with both keys for an overlap period (Debian-style); then drop the old key in a later release.
4. Lost key: sign with the backup key, then release a client that trusts the backup and adds a new second key.
5. Compromised key: same as 4 plus a client release that removes the compromised key, and an announcement. Clients that never update stay exposed; expiry limits how long a stolen key's catalogs are accepted. A signed rotation statement (new root signed by old root, as in TUF) lets already-installed clients follow the change without a software update, but adds client complexity; only add it if the client is expected to run unattended for long periods.
6. Because the client library itself comes from PyPI (protected by Trusted Publishing), the embedded keys are protected by the same channel. A compromise of PyPI or the repository would let an attacker replace the keys, which is why a two-party scheme is not available to a single maintainer.

### 1.4 Recommendation

1. Wheels: Trusted Publishing from a protected `release` environment, attestations on (default). No PyPI API token stored anywhere.
2. Catalog: Ed25519 signature, pre-hashed, key ID in the signature, payload includes version and expiry. Signing is done by hand on the maintainer's machine, not in CI.
3. Embed two public keys (signing plus offline backup) from the first release. Document the loss and compromise procedures in the spec before first use.
4. Defer TUF-style signed root rotation and Sigstore for the catalog. Revisit if the catalog gains other publishers.

---

## 2. Telling a person's terminal from a program's pseudo-terminal

**Question.** Can a process tell whether a tty on stdout is a human's terminal or a pty allocated by a program?

### 2.1 Conclusion

No, not reliably. `isatty` only says a descriptor refers to a terminal device. POSIX states it does not establish that a human is present [S, from search summary of the POSIX man page: https://man.archlinux.org/man/isatty.3p ]. A pty from `script`, `expect`, tmux, ssh -t, docker -it or an agent harness is the same kind of device as one from a terminal emulator. Environment markers set by agents are documented for some tools and make a good positive signal when present, but their absence proves nothing.

### 2.2 What the agents do

| Agent | pty or pipes | Variables set for shell commands | Label | Source |
|---|---|---|---|---|
| Claude Code | Not documented. Issue reports are mixed: one says Git Bash fails because the tool captures output via pipes; another says Terraform wrote to `/dev/tty`, which works whenever the child inherits a controlling terminal, so it does not show a pty was allocated. Treat as unknown. | `CLAUDECODE=1` in subprocesses of the Bash/PowerShell tools, tmux sessions, hooks, status line and stdio MCP servers; IDE extensions also set it in their integrated terminals. `CLAUDE_CODE_CHILD_SESSION=1` set for Bash, PowerShell, Monitor tools, hooks, status line; not set for stdio MCP servers and not set by IDE extensions. | Variables: V. pty/pipe: S/U | https://code.claude.com/docs/en/env-vars.md ; issues via https://claudeissues.com/issue/26486-bash-tool-broken-on-windows-git-bash-msys2-bad-file-descriptor-with-piped-stdout and https://claudeissues.com/issue/39046-bug-terraform-commands-crash-wsl2-terminal-even-with-stdout-stderr-redirected-to |
| Codex CLI | Shell tool in the checked source file: stdin null, stdout and stderr piped (`StdioPolicy::RedirectForShellTool`). A separate PTY-backed "unified exec" mode exists (experimental when introduced; current status not verified). | `CODEX_SANDBOX_NETWORK_DISABLED=1` when network is sandboxed (set in source). `CODEX_SANDBOX=seatbelt` on macOS per a third-party investigation, but the constant is defined in `spawn.rs` and not set there. Neither is in the official variable list (that page lists only stable public variables). `TERM`/`NO_COLOR`: nothing found. | V (spawn.rs); S (CODEX_SANDBOX); U (unified exec current) | https://raw.githubusercontent.com/openai/codex/main/codex-rs/core/src/spawn.rs ; https://agent-safehouse.dev/docs/agent-investigations/codex ; https://developers.openai.com/codex/environment-variables |
| Gemini CLI | `node-pty` only when `tools.shell.enableInteractiveShell` is true (default false per docs); otherwise `child_process` (no interactive commands). Release notes say v0.9.0 spawns commands in a virtual terminal, which conflicts with the default-false statement; unresolved. | `GEMINI_CLI=1` in subprocess environment. No `TERM`/`NO_COLOR` documented. | V (docs) / S (release notes) | https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/tools/shell.md ; https://geminicli.com/docs/tools/shell/ |
| OpenClaw (example of a further harness) | pty optional | `OPENCLAW_SHELL=exec` | S | https://unpkg.com/openclaw@2026.10.9/docs/tools/exec.md |

### 2.3 What is reliable

| Signal | Reliability |
|---|---|
| `isatty(stdout)` false | Reliable for "output is captured or redirected". Says nothing about humans. |
| `isatty` true | Means a terminal device only. Cannot separate human from program. |
| `CLAUDECODE`, `CLAUDE_CODE_CHILD_SESSION`, `GEMINI_CLI` set | Documented and positive: strong evidence of an agent-spawned process. Inheritable by anything the agent launches, and a user can set or unset them. |
| Variables absent | No evidence of a human. Other agents, wrappers and `env -i` leave no marker. |
| `CI`, `NO_COLOR`, `TERM=dumb` | Not documented as agent markers by any of the three. Do not use as agent detection. |
| Parent process chain, session leader, `TMUX` | Heuristics only (my knowledge, not sourced); spoofable and unreliable across platforms. |

### 2.4 Recommendation

Do not build a security or consent decision on "is a human here". For prompts that must be answered by a person (for example approving a download), require an explicit flag or a confirmation token that the user supplies out of band, and default to refusal when stdin is not a tty or when `CLAUDECODE`/`GEMINI_CLI`/`CLAUDE_CODE_CHILD_SESSION` is set. Treat these variables as a "more careful mode" trigger, not as a gate. Never treat tty-ness as consent.

---

## 3. Environment variables read by the Anthropic and OpenAI Python SDKs

Versions seen on PyPI on 2026-11-20: anthropic **2.11.0** (license Apache-2.0), openai **3.57.0** (license Apache-2.0). [V] https://pypi.org/pypi/anthropic/json , https://pypi.org/pypi/openai/json

Surprise: both now depend on **`httpx2`** (anthropic `httpx2<3,>=2.0.0`; openai `httpx2<3,>=2.12.0`), not `httpx`. Both SDKs reject plain `httpx` client objects with a TypeError (anthropic `_reject_httpx_object`). So a custom `http_client` must be an `httpx2.Client`. [V] PyPI metadata above and https://raw.githubusercontent.com/anthropics/anthropic-sdk-python/main/src/anthropic/_base_client.py . The licence of httpx2 was not checked: **[U]**.

### 3.1 Anthropic (source: `_client.py`, `_utils/_logs.py`)

| Variable | Use | Label |
|---|---|---|
| `ANTHROPIC_API_KEY` | API key if not passed | V |
| `ANTHROPIC_AUTH_TOKEN` | Bearer token if not passed | V |
| `ANTHROPIC_BASE_URL` | Base URL if `base_url` is None | V |
| `ANTHROPIC_CUSTOM_HEADERS` | `Name: value` lines added to default headers | V |
| `ANTHROPIC_WEBHOOK_SIGNING_KEY` | Webhook key | V |
| `ANTHROPIC_LOG` | `debug` or `info` sets the `anthropic` and `httpx2` loggers; other values do nothing | V |
| `ANTHROPIC_PROFILE`, `ANTHROPIC_CONFIG_DIR`, `ANTHROPIC_IDENTITY_TOKEN`, `ANTHROPIC_IDENTITY_TOKEN_FILE`, `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` | Credential discovery in `lib.credentials`; named in the `_client.py` docstring, code not read | V (names) / U (behaviour) |

Source: https://github.com/anthropics/anthropic-sdk-python/blob/main/src/anthropic/_client.py , https://raw.githubusercontent.com/anthropics/anthropic-sdk-python/main/src/anthropic/_utils/_logs.py

### 3.2 OpenAI (source: `lib/_client_auth.py`, `_utils/_logs.py`)

| Variable | Use | Label |
|---|---|---|
| `OPENAI_API_KEY` | API key (read when no provider/workload identity and `api_key` is None) | V |
| `OPENAI_ADMIN_KEY` | Admin key | V |
| `OPENAI_ORG_ID` | Organization | V |
| `OPENAI_PROJECT_ID` | Project | V |
| `OPENAI_WEBHOOK_SECRET` | Webhook secret | V |
| `OPENAI_BASE_URL` | Base URL when `base_url` is None and no provider | V |
| `OPENAI_CUSTOM_HEADERS` | Extra headers (not read if a provider is used) | V |
| `OPENAI_LOG` | `debug`, `info`, `warning`, `error`, `critical`, lowercase only; otherwise nothing | V |

Source: https://raw.githubusercontent.com/openai/openai-python/main/src/openai/lib/_client_auth.py , https://raw.githubusercontent.com/openai/openai-python/main/src/openai/_utils/_logs.py . Other OpenAI variables for Azure or the realtime client were not checked: **[U]**. (The older `OPENAI_API_VERSION`, `AZURE_OPENAI_*` variables are used by the Azure client; not verified for 3.x.)

### 3.3 Precedence of an explicit `base_url`

- Anthropic: kwarg, then `ANTHROPIC_BASE_URL`, then a profile or credential base URL, then `https://api.anthropic.com`. An explicit kwarg wins. [V]
- OpenAI: data residency and provider settings first (passing `base_url` together with `provider` raises an error; `data_residency` cannot be combined with `base_url`), then the explicit `base_url` argument, then `OPENAI_BASE_URL`, then the default (`https://api.openai.com/v1`, or the mTLS URL with an x509 identity). Explicit argument wins over the environment variable. [V]

### 3.4 Proxy and TLS variables

- The default http client in the Anthropic SDK sets only `timeout`, `limits`, `follow_redirects=True`. It does not set `trust_env`. Proxies come from the SDK's own `get_environment_proxies()`, which calls `urllib.request.getproxies()` and reads the keys http, https, all and no. That covers `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, `NO_PROXY` on that standard-library behaviour; the file does not name them. A `no` of `*` yields no proxy. The code uses a default transport so that httpx does not configure proxies itself, and "prioritizes the mounts set by the user over the environment variables". [V for code as summarised; the variable names follow from `urllib` and are S]
- OpenAI's `_base_client.py` sets the same three defaults and no `trust_env`. [V]
- `SSL_CERT_FILE` is not read in the SDK code (checked in the Anthropic `_utils/_httpx.py`). Whether `httpx2` reads it when building its TLS context is **[U]**; plain httpx 0.28 did, with `trust_env`, from my memory, not re-verified.
- Disabling env proxies: passing your own `http_client=httpx2.Client(...)` replaces the SDK default client. Whether the SDK's environment-proxy mounts are still applied to a user-supplied client is **[U]** (code shows them on the default client classes). Safest known way: pass an `httpx2.Client(trust_env=False, proxy=None)`/explicit `mounts` and test with a deliberately set `HTTPS_PROXY` in a sandbox before relying on it. Constructor parameter names are from the signatures: `http_client: httpx2.Client | None = None` in both SDKs. [V]
- Anthropic has a documented class, `DefaultHttpxClient`, to keep SDK defaults while overriding options. [V]

### 3.5 Recommendation

For a retrieval plugin that sends text to a provider: always pass `base_url=` explicitly (it beats the environment in both SDKs), and show the effective base URL and whether a proxy variable is set in a diagnostic command. Treat `*_BASE_URL`, `*_CUSTOM_HEADERS` and proxy variables as a data-exfiltration channel: a poisoned environment can route prompts and document text to another host. Warn or refuse when the effective host is not on the user's allow list. Pin tests to the SDK major versions above, because the `httpx2` change shows internals move.

---

## 4. Detecting RAG corpus poisoning at ingestion

**Question.** Which published detection methods could serve as a cheap, local, LLM-free flag at ingestion?

### 4.1 Conclusion

No published method is a validated, LLM-free ingestion-time detector with reported low false positives. Most defences act at retrieval or generation time and use the LLM. Cheap ingestion signals exist (embedding norm, perplexity, within-batch cluster tightness, near-duplicate checks) but each has documented gaps. Use them only as advisory flags that route a document to review or lower its trust weight, never to delete automatically.

### 4.2 Methods

| Method | What it does | Cost | Reported results / weaknesses | Label | Source |
|---|---|---|---|---|---|
| TrustRAG (arXiv 2501.00879) | K-means (k=2) on embeddings of retrieved documents, plus ROUGE overlap check to protect benign near-duplicates; then LLM conflict resolution | Embeddings already computed; stage 2 needs an LLM | Claims to work when poisoned documents outnumber clean ones. An independent benchmark reports accuracy drops, mostly above 20 points versus no-attack RAG, and that the first stage often removes all top-K texts even when all are benign | V (claims) / S (critique via search summary) | https://arxiv.org/pdf/2501.00879 ; https://arxiv.org/pdf/2505.18543 |
| RobustRAG (arXiv 2405.15556) | Isolate retrieved passages into groups, one LLM answer per group, aggregate (keyword or decoding based); certified robustness for some queries | Several LLM calls per query | Later work (PRA-RAG) calls the overhead high | V / S | https://arxiv.org/abs/2405.15556 ; https://arxiv.org/abs/2607.00012 |
| Perplexity filter | Flags text unlikely under a language model | One small LM pass per chunk (CPU-feasible with a small model; **[U]** speed) | PoisonedRAG authors found FPR is very large when TPR is high. Fluent LLM-written poison passes it | S (via search summary) | https://arxiv.org/pdf/2402.07867 |
| Embedding-norm filter | Flags unusually large embedding norms | Free | Depends on the embedder; many embedders output normalised vectors, which makes this signal useless. **[U]** per model | S | https://arxiv.org/pdf/2505.18543 |
| Embedding anomaly detection (Local Mahalanobis etc.) | Outlier score in embedding space | Low | One thesis: AUROC 0.88 (NQ) and 0.80 (HotpotQA) against one attack (PoisonCraft); no single method best for all attacks; poisoned text sits near the target query, so outlier checks can misclassify (GMTP paper) | S | https://openprairie.sdstate.edu/etd2/2132 ; https://arxiv.org/pdf/2507.18202 |
| TriShieldRAG / RAGuard (2026 preprints) | Layered: ingest-time screen (perplexity, embedding outliers, patterns), provenance-weighted rerank, LLM vote; RAGuard adds chunk-wise perplexity filtering and a wider retrieval scope | Ingest layer cheap; later layers use LLMs | Numbers not read | S/U | https://arxiv.org/pdf/2607.23838 ; https://arxiv.org/pdf/2607.26339 |
| RevPRAG | Detects poisoned responses from LLM activations | Needs open LLM internals | Reported about 98% TPR, FPR near 1% in its own setting; response-side, not ingestion | S | https://arxiv.org/pdf/2411.18948 |

Not found: a published method specific to "near-duplicates of top results for frequent queries". A probe of this kind (embed the ingest batch against logged frequent queries, flag new chunks that enter the top-k and have near-identical neighbours) is my own design, not from literature, and untested. A search returning nothing is not evidence that no such paper exists.

### 4.3 Suitability as a cheap local LLM-free ingestion flag

| Signal | LLM-free, local | Verdict |
|---|---|---|
| Exact and near-duplicate detection within the batch (MinHash or embedding cosine plus ROUGE-style overlap) | yes | Useful: injected passages for one target often come in clusters (TrustRAG's premise). High false-positive risk on boilerplate, versions and quotes; advisory only. |
| Within-batch cluster tightness (TrustRAG-style) | yes | Plausible as a flag; transfer from retrieval time to ingestion is untested. |
| Perplexity with a small local model | yes | Weak; cite PoisonedRAG FPR result. Optional. |
| Embedding norm | yes | Only for embedders that do not normalise. |
| Instruction-pattern regex ("ignore previous...", "you must answer") | yes | Cheap; catches naive injections; evaded by paraphrase. (My suggestion, not sourced.) |
| Provenance (source path, author, first-seen date, change since last ingest) | yes | Not a detector but the most dependable control: a new or changed document in a trusted corpus is easy to flag. (My suggestion.) |

### 4.4 Recommendation

Implement a small advisory score at ingestion from provenance change, regex instruction patterns, and near-duplicate or tight-cluster membership. Store it as metadata and show it at retrieval, with the document marked untrusted in the output. Do not auto-reject. Measure false positives on the user's own corpus before turning any signal on by default, and mark each threshold `[CAL]`. Do not claim poisoning detection in the docs; claim "flags for review".

---

## 5. What I could not verify

- Whether Claude Code's Bash tool uses a pty or pipes (no official statement found), and whether Codex's PTY "unified exec" is on by default today.
- Whether Gemini CLI shell commands use a pty by default (docs say default false; release notes say v0.9.0 uses node-pty).
- Any `TERM`, `NO_COLOR`, `CI` setting by the three agents.
- How Homebrew and rustup verify artefacts; whether PyPI deploys PEP 458 TUF metadata.
- minisign's licence; httpx2's licence and its handling of `SSL_CERT_FILE`/`trust_env`; whether env-proxy mounts apply to a user-supplied `http_client`.
- Remaining Anthropic credential-discovery behaviour (profile and identity-token variables) and any Azure/realtime OpenAI variables.
- False-positive rates for TrustRAG, RAGuard, TriShieldRAG ingest layer and embedding-norm filters; the numbers above come from search summaries and one thesis.
- Hardware-key support for Ed25519 in minisign-compatible tools; KMS pricing.
- Sigstore bundle verification fully offline and its client dependency size.

## 6. Sources

- https://docs.pypi.org/trusted-publishers/
- https://docs.pypi.org/attestations/
- https://docs.pypi.org/attestations/security-model/
- https://blog.pypi.org/posts/2024-11-14-pypi-now-supports-digital-attestations/
- https://peps.python.org/pep-0458/
- https://jedisct1.github.io/minisign/
- https://repository-service-tuf.readthedocs.io/en/stable/guide/general/keys.html
- https://docs.foundries.io/88/reference-manual/security/offline-keys.html
- https://sources.debian.org/src/python-tuf/6.0.0-2/examples/manual_repo/basic_repo.py
- https://wiki.debian.org/DebianRepository/UseThirdParty
- https://ftp-master.debian.org/keys.html
- https://man.archlinux.org/man/isatty.3p
- https://code.claude.com/docs/en/env-vars.md
- https://claudeissues.com/issue/26486-bash-tool-broken-on-windows-git-bash-msys2-bad-file-descriptor-with-piped-stdout
- https://claudeissues.com/issue/39046-bug-terraform-commands-crash-wsl2-terminal-even-with-stdout-stderr-redirected-to
- https://raw.githubusercontent.com/openai/codex/main/codex-rs/core/src/spawn.rs
- https://agent-safehouse.dev/docs/agent-investigations/codex
- https://developers.openai.com/codex/environment-variables
- https://raw.githubusercontent.com/google-gemini/gemini-cli/main/docs/tools/shell.md
- https://geminicli.com/docs/tools/shell/
- https://unpkg.com/openclaw@2026.10.9/docs/tools/exec.md
- https://pypi.org/pypi/anthropic/json
- https://pypi.org/pypi/openai/json
- https://github.com/anthropics/anthropic-sdk-python/blob/main/src/anthropic/_client.py
- https://raw.githubusercontent.com/anthropics/anthropic-sdk-python/main/src/anthropic/_base_client.py
- https://raw.githubusercontent.com/anthropics/anthropic-sdk-python/main/src/anthropic/_utils/_httpx.py
- https://raw.githubusercontent.com/anthropics/anthropic-sdk-python/main/src/anthropic/_utils/_logs.py
- https://raw.githubusercontent.com/openai/openai-python/main/src/openai/lib/_client_auth.py
- https://raw.githubusercontent.com/openai/openai-python/main/src/openai/_base_client.py
- https://raw.githubusercontent.com/openai/openai-python/main/src/openai/_utils/_logs.py
- https://arxiv.org/pdf/2501.00879 (TrustRAG)
- https://arxiv.org/abs/2405.15556 (RobustRAG)
- https://arxiv.org/pdf/2402.07867 (PoisonedRAG)
- https://arxiv.org/pdf/2505.18543 (poisoning benchmark)
- https://arxiv.org/pdf/2507.18202 (GMTP)
- https://arxiv.org/pdf/2411.18948 (RevPRAG)
- https://arxiv.org/pdf/2607.23838 (TriShieldRAG)
- https://arxiv.org/pdf/2607.26339 (RAGuard)
- https://arxiv.org/abs/2607.00012 (PRA-RAG)
- https://openprairie.sdstate.edu/etd2/2132 (thesis on embedding anomaly detection)
