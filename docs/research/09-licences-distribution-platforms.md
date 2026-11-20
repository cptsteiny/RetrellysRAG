# 09. Licences, distribution and platforms

Date of research: 2026-11-20. Web only; nothing installed or downloaded.

Claim labels: **[V]** verified from a primary source (licence text, official docs, PyPI metadata of the package itself). **[S]** taken from a secondary source (aggregator, search summary). **[U]** unverified.

Not legal advice. Licence positions below are reported with sources.

## 1. The question

What licence, packaging, distribution and CI-cost facts does an Apache-2.0 Python MCP server shipped as a Claude Code plugin need to settle before it fixes its dependency allow-list, install path and CI matrix?

## 2. Conclusions first

1. Depending on an unmodified MPL-2.0 package that the user installs from PyPI creates **no obligation** for the project. The MPL only bites on distribution. A frozen bundle or installer that contains MPL files triggers section 3.2 (tell recipients where the source is), and the project's own code stays under terms of its choice (section 3.3). [V]
2. The base install pulls **two MPL-2.0 packages** (`certifi`, `tqdm`) and several other licences outside the current allow-list: `Pillow` (MIT-CMU), `cffi` (MIT-0), and `numpy` (a composite that includes 0BSD, Zlib, CC0-1.0). The licence scan needs an allow-list for SPDX expressions, not just a list of names. [V]
3. `anthropic` and `openai` now depend on **`httpx2`** (BSD-3-Clause, maintained by Pydantic Services), not on `httpx`. `httpx2` uses `truststore`, not `certifi`. So the plan's `httpx` line is no longer what those SDKs install. [V]
4. Creative Commons says the BY and SA conditions are triggered **only when works or adaptations are publicly shared**. It does not say whether a model is an adaptation. A party that never shares the weights is outside the SA trigger on CC's reading. [V, with the gap noted]
5. Claude Code does **not document** installing or bundling `uv` or Python for plugin MCP servers. The plugin must document `uv` as a prerequisite or check for it. [V that the docs are silent; see limits]
6. The highest minimum macOS for an arm64 wheel in the set is **macOS 14** (`onnxruntime` 1.32.0). All other arm64 wheels need macOS 11. [V]
7. For a **private** repo, standard GitHub-hosted ubuntu and windows runners are **2 vCPU / 8 GB**, not 4 / 16. 4-core runners are "larger runners", billed per minute, on Team and Enterprise Cloud only. [V]

## 3. Section 1: MPL-2.0 obligations

Sources: Mozilla MPL-2.0 text https://www.mozilla.org/en-US/MPL/2.0/ [V]; Mozilla FAQ https://www.mozilla.org/en-US/MPL/2.0/FAQ/ [V].

| Scenario | What applies | Obligation for the project |
|---|---|---|
| User runs `pip`/`uv` and installs the unmodified package from PyPI; the project only lists it as a dependency | Nothing. FAQ Q5: "The MPL only creates obligations for you if you want to distribute the software outside your organization." | None. A `pyproject.toml` or lock file that names the package is not distribution of it. |
| Project vendors or modifies the package | 3.1 (source form, must stay MPL, tell recipients how to get it), plus Modifications stay MPL (FAQ Q9) | Out of scope here. Do not do this. |
| Project ships a frozen bundle, installer, container or wheel-with-vendored-copy that contains the package | 3.2 Executable Form: make the Source Code Form available and tell recipients how to get it, at no more than cost of distribution. 3.4: do not remove or alter licence notices | Ship the MPL text and a notice, and a URL to the exact source (PyPI sdist or upstream tag). FAQ Q8 says unmodified source can be pointed to. FAQ Q26 says online availability is the norm. |
| Project's own code combined with the MPL package | 3.3 Larger Work: "You may create and distribute a Larger Work under terms of Your choice", while still complying with the MPL for the Covered Software. Definition 1.7: a work that combines Covered Software with other material "in a separate file or files" | None for own files. FAQ Q11: new files with no MPL code are not Modifications, so they need not be MPL. The project can keep Apache-2.0. |

Section notes:

- **3.1** governs distribution of Source Code Form only. It applies if source files of the MPL package are shipped, for example in a vendored copy or an sdist. [V]
- **3.2** governs Executable Form. A PyInstaller-style bundle that includes `certifi` or `tqdm` is a distribution of those files. [V for the section text. That a frozen bundle counts as Executable Form of the package is my reading, labelled [U].]
- **3.3** is the only section that mentions the depending project's code, and it leaves that code free. The Secondary Licence clause (GPL/LGPL combination) does not matter for an Apache-2.0 project. FAQ Q14. [V]
- Obligation for the depending project's own code: **none**, unless the project modifies an MPL file. [V]
- Whether Apache-2.0 and MPL-2.0 are "compatible" in the Apache Software Foundation's sense was not checked. [U]

## 4. Section 2: Transitive licences of the base install

Method: each package's PyPI JSON metadata (`license` and `license_expression` fields, classifiers where those are empty), fetched 2026-11-20 at `https://pypi.org/pypi/<package>/json`. Versions are the latest at that date. All labelled [V] for the declared licence unless noted. "Declared" means the metadata says it; I did not read each licence file.

Dependency trees for Python 3.12 and 3.13. Extras are excluded. Markers noted.

Allow-list today: MIT, Apache-2.0, BSD, ISC, PSF, CC0.

| Package | Version | Required by | Licence as declared | Flag |
|---|---|---|---|---|
| anthropic | 2.11.0 | base | Apache-2.0 | ok |
| openai | 3.57.0 | base | Apache-2.0 | ok |
| httpx2 | 2.16.2 | anthropic, openai, huggingface-hub | BSD-3-Clause | ok. Not `httpx`. |
| httpx (as listed in the plan) | 0.28.1 | not pulled by the SDKs above. Pulled by anything that still depends on it | BSD-3-Clause | ok. Its dependency `certifi` is MPL (see below). |
| httpcore2 | 2.16.2 | httpx2 | BSD-3-Clause | ok |
| h11 | 0.16.0 | httpcore2 | MIT | ok |
| truststore | 0.10.5 | httpx2, httpcore2 | MIT | ok |
| anyio | 4.16.0 | anthropic, openai, httpx2 | MIT | ok |
| idna | 3.20 | anyio, httpx2, requests | BSD-3-Clause | ok |
| sniffio | 1.3.1 | anthropic, openai | `MIT OR Apache-2.0` | ok (both permissive) |
| typing-extensions | 4.16.0 | many | PSF-2.0 | ok (PSF) |
| jiter | 0.19.0 | anthropic, openai | MIT (classifier, `license_expression` MIT per page) | ok |
| docstring-parser | 0.18.0 | anthropic | MIT | ok |
| opentelemetry-api | 1.45.2 | anthropic | Apache-2.0 | ok. Only dependency: typing-extensions. |
| pydantic | 2.14.4 | anthropic, openai | MIT (from repo `pyproject.toml`, main branch; PyPI page text did not show it) | ok |
| pydantic-core | 2.46.4 (see limits) | pydantic | MIT | ok |
| annotated-types | 0.8.0 | pydantic | MIT | ok |
| typing-inspection | 0.4.5 | pydantic | MIT | ok |
| model2vec | 0.10.0 | base | MIT | ok |
| jinja2 | 3.1.6 | model2vec | classifier "BSD License" only | ok. Licence field empty. |
| markupsafe | 3.0.4 | jinja2 | BSD-3-Clause | ok |
| joblib | 1.6.0 | model2vec | BSD-3-Clause | ok |
| cloudpickle | not fetched | joblib | not checked | [U] |
| safetensors | 0.8.0 | model2vec | classifier "Apache Software License" only | ok. Licence field empty. |
| tokenizers | 0.23.3 | base, fastembed, model2vec | classifier "Apache Software License" only | ok. Licence field empty. |
| huggingface-hub | 2.4.0 | tokenizers, fastembed, model2vec | Apache-2.0 | ok |
| hf-xet | 1.8.0 | huggingface-hub | Apache-2.0 | ok |
| click | 8.5.1 | huggingface-hub | BSD-3-Clause | ok. Metadata showed no Windows `colorama` dependency. [U] |
| filelock | 4.2.12 | huggingface-hub | MIT | ok |
| fsspec | 2026.9.0 | huggingface-hub | BSD-3-Clause | ok |
| packaging | 26.3 | huggingface-hub, onnxruntime | `Apache-2.0 OR BSD-2-Clause` | ok (dual, both permissive) |
| pyyaml | 6.0.3 | huggingface-hub | MIT | ok |
| **tqdm** | 4.70.1 | fastembed, model2vec, huggingface-hub | **`MPL-2.0 AND MIT`** | **FLAG: MPL-2.0** |
| fastembed | 0.9.1 | base | Apache-2.0 (licence files LICENSE, NOTICE) | ok |
| onnxruntime | 1.32.0 | base, fastembed | MIT | ok |
| flatbuffers | 25.12.19 | onnxruntime | "Apache 2.0" (free text) | ok. Not an SPDX string; scanner must normalise. |
| protobuf | 7.36.2 | onnxruntime | "3-Clause BSD License" (free text) | ok. Not an SPDX string. |
| numpy | 2.5.5 | fastembed, model2vec, onnxruntime | **`BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`** | **FLAG: 0BSD and Zlib are outside the list.** Both are permissive. |
| requests | 2.34.2 | fastembed | Apache-2.0 | ok |
| charset-normalizer | 3.5.2 | requests | MIT | ok |
| urllib3 | 2.8.0 | requests | MIT | ok |
| **certifi** | 2026.10.23 | requests (via fastembed) | **MPL-2.0** | **FLAG: MPL-2.0** |
| loguru | 0.8.0 | fastembed | classifier "MIT License" only | ok |
| colorama | 0.4.6 | loguru (Windows) | classifier "BSD License" | ok |
| win32-setctime | 1.2.1 | loguru (Windows) | MIT | ok |
| **pillow** | 13.0.0 | fastembed | **`MIT-CMU`** (SPDX; earlier called HPND) | **FLAG: MIT-CMU.** Permissive but not on the list. |
| mmh3 | 5.3.1 | fastembed | MIT | ok |
| py-rust-stemmers | 0.1.8 | fastembed | MIT (README; metadata `license` field empty, LICENSE file listed) | ok |
| keyring (later) | 25.7.0 | base later | MIT | ok |
| jaraco.classes | 3.4.0 | keyring | classifier "MIT License" only | ok |
| jaraco.functools | 4.6.0 | keyring | MIT | ok |
| jaraco.context | 6.1.2 | keyring | MIT | ok. `backports.tarfile` only on Python < 3.12, so not needed. |
| more-itertools | 11.2.1 | jaraco.* | MIT | ok |
| SecretStorage | 3.5.0 | keyring (Linux) | BSD-3-Clause | ok |
| jeepney | 0.9.0 | keyring, SecretStorage (Linux) | MIT | ok |
| pywin32-ctypes | 0.2.3 | keyring (Windows) | BSD-3-Clause | ok |
| cryptography (later) | 50.0.2 | base later; SecretStorage | `Apache-2.0 OR BSD-3-Clause` | ok (dual, both permissive) |
| **cffi** | 2.1.1 | cryptography | **`MIT-0`** | **FLAG: MIT-0.** Permissive, no attribution needed, not on the list. |
| pycparser | 3.12 | cffi | BSD-3-Clause | ok |

Sources for the table: each row's data came from `https://pypi.org/pypi/<package>/json`, for example https://pypi.org/pypi/fastembed/json, https://pypi.org/pypi/tqdm/json, https://pypi.org/pypi/certifi/json, https://pypi.org/pypi/pillow/json, https://pypi.org/pypi/numpy/json, https://pypi.org/pypi/cffi/json, https://pypi.org/pypi/httpx2/json, https://pypi.org/pypi/anthropic/json, https://pypi.org/pypi/openai/json, https://pypi.org/pypi/model2vec/json, https://pypi.org/pypi/keyring/json. Pydantic's licence is from https://raw.githubusercontent.com/pydantic/pydantic/main/pyproject.toml. Dependency edges come from each package's `requires_dist`. [V]

Findings on the flags:

- **MPL-2.0 (certifi, tqdm):** Section 3 applies. In a user-installed setup there is no obligation. If a frozen bundle is ever shipped, section 3.2 applies to both. Mozilla's FAQ does not forbid mixing MPL files with Apache-2.0 files in one distribution. [V]
- **MIT-CMU (Pillow):** permissive. Reaches the base install only via `fastembed`. Not copyleft. [V for the declared licence. The text itself was not read, [U].]
- **MIT-0 (cffi):** permissive, "MIT No Attribution". Reaches the install via `cryptography`. [V for declaration]
- **numpy composite:** the expression ANDs five licences. All are permissive on their face. Which bundled components carry which licence was not mapped beyond the `license_files` names. [V for expression, U for mapping]
- **Dual licences (cryptography, packaging, sniffio):** `OR`. Elect the permissive option. A scanner must treat `A OR B` as passing if either side passes, and `A AND B` as passing only if both do.
- **Classifier-only packages (tokenizers, safetensors, jinja2, jaraco.classes, loguru, colorama):** the licence is only in classifiers. A scanner that reads only `license_expression` will report "unknown". These are the packages most likely to break a naive scan.
- **Licence expression versus the file:** For `tokenizers`, `safetensors` and `py-rust-stemmers` I did not open the licence files in the repository. [U]
- **Model weights:** none are bundled. The plan says the user downloads them. Model licences are covered in `03-models.md`, not here.

## 5. Section 3: Share-alike data and model weights

Primary source: Creative Commons, "Using CC-licensed Works for AI Training", https://creativecommons.org/using-cc-licensed-works-for-ai-training-2/ (PDF mirror: https://creativecommons.org/wp-content/uploads/2025/05/Using-CC-licensed-Works-for-AI-Training.pdf). [V]

What CC says:

- ShareAlike: CC BY-SA and BY-NC-SA "require that adaptations be shared under the same license." [V]
- "If AI models or outputs are based on ShareAlike content and they will be shared publicly," following the condition "would require AI developers to use the same CC license as the original works." [V]
- Step 2 ("When Do CC License Conditions Apply?"): the BY and SA conditions and the ND restriction "are triggered only when works or adaptations of works are publicly shared." NonCommercial differs: it "applies to all uses requiring permission under copyright." [V]
- "CC licenses apply only when copyright permission is required." If a copyright exception or limitation applies (for example text-and-data-mining), the licence terms do not apply. [V]
- Whether a model is an "Adapted Material" or derivative work: the page does not state a conclusion. A search summary says CC's 2025 document is cautious and that, in some analyses, neither the model nor its outputs are derivative works of training data. [S: search summary of the same document. I did not read that passage myself. Treat as [U].]
- Whether a modification is an "adaptation" for CC purposes "depends primarily on the applicable copyright law", per CC's FAQ https://creativecommons.org/faq/ [S: search summary only; page not opened.]
- The earlier CC post https://creativecommons.org/2021/03/04/should-cc-licensed-content-be-used-to-train-ai-it-depends/ says there is "no consensus" on whether using works as training input is an exercise of an exclusive right, and that CC's position is that training should generally be non-infringing where access was lawful. It does not address the model-as-derivative question. [V]
- A law-review analysis argues a model is most likely a derivative work. [S: search summary only; not opened. Treat as [U].]

A party that does not distribute the weights: by CC's own reading the SA condition is triggered only on public sharing, so a party that keeps weights private and shares neither the model nor its outputs does not trigger it. That is CC's position, not a court holding. [V for CC's text]

What this means for the project:

- The project does not redistribute weights, so on CC's reading it triggers no SA condition from weights it never shares.
- It could still be affected if it ships **outputs** or a **derived index** built from SA data, or if a model it recommends carries an SA-style weights licence. That belongs in `03-models.md`. [U]

## 6. Section 4: Claude Code plugin distribution

Sources: https://code.claude.com/docs/en/plugins/publish.md, https://code.claude.com/docs/en/plugin-marketplaces, https://code.claude.com/docs/en/plugins-reference (the manifest reference), https://code.claude.com/docs/en/mcp. All [V], fetched 2026-11-20.

Publishing:

- A marketplace is a git repo (or other host) with `.claude-plugin/marketplace.json`. Required: `name`, `owner`, `plugins` array. Each plugin entry needs `name` and `source`. Sources: relative path, `github`, `git-subdir`, `url`, `archive` (zip), `npm`, `command`. [V]
- Once the file is in the repo "the plugin is published, with no submission form". A private repo gives a private marketplace. [V]
- Users: `claude plugin marketplace add owner/repo` then `claude plugin install name@marketplace`. In a session: `/plugin marketplace add ...` and `/plugin install name --marketplace owner/repo` (v2.1.275 or later). One shell command: `claude plugin install name --marketplace owner/repo` (v2.1.292 or later). [V]
- Official marketplace: `claude-plugins-official` is reserved for Anthropic. It "doesn't take submissions through the directory portal"; ask an Anthropic partner contact. [V]
- Anthropic's directory (https://claude.ai/directory): submit from https://claude.ai/directory/manage. It needs a paid claude.ai plan and a GitHub repo. [V]
- Plugin names starting `claude-`, `anthropic-`, `anthropics-` or `cc-plugin-` fail validation; `claude`, `anthropic`, `claude-code` are reserved; a whole-word `claude` elsewhere is a warning. [V] Check the plugin name against this.
- Versioning: if `version` is set in `plugin.json`, users keep the old copy until it changes. Omit it for commit-SHA versioning. [V]
- `claude plugin validate --strict` is the check to run in CI. [V]

Does Claude Code install, bundle or expect `uv` or Python?

- The pages above say nothing about installing or requiring `uv`, Python or Node. They show commands that call `npx` and `python`, nothing more. [V that these pages are silent; the full MCP page was truncated after 100,000 characters, so a note in the unread part is possible, [U].]
- Plugin MCP servers are launched from `.mcp.json` or inline `mcpServers` with `command`, `args`, `env`. `${CLAUDE_PLUGIN_ROOT}` (install dir, changes on update), `${CLAUDE_PLUGIN_DATA}` (persistent, "for installed dependencies such as node_modules", survives updates) and `${CLAUDE_PROJECT_DIR}` are substituted. [V]
- Claude Code can also extract `.mcpb` or `.dxt` bundles as a plugin's MCP server. This is a way to ship a self-contained server. What an `.mcpb` Python bundle needs for a runtime was not checked. [U]
- Example of the pattern in the wild: a Gerrit MCP server ships as a plugin whose `.mcp.json` launches with `uv run` through `${CLAUDE_PLUGIN_ROOT}`, so `uv` is a user prerequisite. [S: search summary of https://gerrit.googlesource.com/gerrit-mcp-server/+/1b89f2d847025e79f106ad5ec9d27d063f5faa60/docs/claude-code.md; page not opened.]
- `uv` downloads Python automatically by default: "By default, uv will automatically download Python versions if they cannot be found on the system." Setting `python-downloads` to `manual` turns it off. https://docs.astral.sh/uv/concepts/python-versions/ [V]
- `uvx` runs a tool in a temporary isolated environment. https://docs.astral.sh/uv/guides/tools/ [V]
- A missing `uvx` typically fails as "not found" or ENOENT at MCP start. [S: search summary, e.g. https://docs.getdbt.com/faqs/dbt-mcp/troubleshooting/mcp-troubleshoot-uvx]

How other Python MCP servers tell users to run them:

| Server | Instruction | Licence | Source |
|---|---|---|---|
| `mcp-server-git` (modelcontextprotocol/servers) | Preferred: `uvx mcp-server-git` with `"command": "uvx"`. Alternative: `pip install mcp-server-git` then `python -m mcp_server_git`. Also Docker. | MIT | https://raw.githubusercontent.com/modelcontextprotocol/servers/main/src/git/README.md [V] |
| dbt MCP | `uvx`, with a troubleshooting page for "can't find the uvx executable" | not checked | https://docs.getdbt.com/faqs/dbt-mcp/troubleshooting/mcp-troubleshoot-uvx [S] |

Only one server's README was read in full. `pipx` was not seen in any source I opened. [U for how widespread `pipx` is]

## 7. Section 5: Wheel coverage

Method: wheel filenames in each release's PyPI JSON `urls` list, fetched 2026-11-20. [V] Platforms: macOS arm64, Linux x86_64, Linux aarch64, Windows x64 (`win_amd64`); CPython 3.12 and 3.13 (regular builds, not free-threaded).

| Package | Version | Python tag | macOS arm64 tag | Linux x86_64 / aarch64 | Windows x64 | Verdict |
|---|---|---|---|---|---|---|
| onnxruntime | 1.32.0 | cp312, cp313 | **macosx_14_0_arm64** (only arm64 tag) | manylinux_2_28 both | win_amd64 | Covered. Requires Python >= 3.11. No macOS x86_64 wheel in the cp312/cp313 list. |
| tokenizers | 0.23.3 | cp310-abi3 | macosx_11_0_arm64 | manylinux_2_17 both | win_amd64 | Covered via stable ABI. No cp312 or cp313 wheel needed. |
| model2vec | 0.10.0 | py3-none-any | none needed | none needed | none needed | Pure Python. Its native deps are numpy, tokenizers, safetensors. |
| fastembed | 0.9.1 | py3-none-any | none needed | none needed | none needed | Pure Python. |
| py-rust-stemmers | 0.1.8 | cp312, cp313 | macosx_11_0_arm64 | manylinux_2_17 both | win_amd64 | Covered |
| mmh3 | 5.3.1 | cp312, cp313 | macosx_11_0_arm64 (also 10_13_universal2) | manylinux_2_17 / 2_28 both | win_amd64 | Covered |
| numpy | 2.5.5 | cp312, cp313 | macosx_11_0_arm64 and macosx_14_0_arm64 | manylinux_2_27/2_28 both | win_amd64 | Covered. Floor is 11.0; the 14_0 wheel is an alternative. Requires Python >= 3.12. |
| cryptography | 50.0.2 | cp311-abi3 and cp39-abi3 (also cp315 abi3.abi3t) | macosx_11_0_arm64 | manylinux 2_17 / 2_28 / 2_34 both | win_amd64 | Covered via stable ABI |
| jiter | 0.19.0 | cp312, cp313 | macosx_11_0_arm64 | manylinux_2_17 both | win_amd64 | Covered |
| pydantic-core | 2.46.4 (see limits) | cp312, cp313 | macosx_11_0_arm64 | manylinux_2_17 both | win_amd64 | Covered |
| hf-xet | 1.8.0 | cp38-abi3 | macosx_11_0_arm64 | manylinux_2_17 / 2_28 | win_amd64 | Covered (pulled by huggingface-hub) |

Highest minimum macOS across the set: **macOS 14.0** (`onnxruntime` 1.32.0). Everything else: macOS 11.0. [V]

Other findings:

- Highest manylinux baseline on the Linux wheels listed: glibc 2.28 (`onnxruntime`, and `numpy` at 2_27/2_28). `cryptography` offers 2_17 builds as well. [V]
- `fastembed` 0.9.1 requires `onnxruntime` with exclusions: `!=1.20.0, !=1.24.0, !=1.24.1` and `>1.21.0` on Python 3.13. So the resolver may pick an older `onnxruntime` than 1.32.0 if a platform lacks a wheel. [V for the pins]
- An older `onnxruntime` may support a lower macOS floor (my recollection is macosx_13_0_arm64). Not verified for any specific version. [U]
- Intel Macs: the cp312/cp313 `onnxruntime` 1.32.0 list shows arm64 only, so Intel macOS would need an older release or no support. Not in scope, noted. [V for list; U for what pip would then choose]
- Compiled packages in the tree that I did not check: `safetensors`, `pyyaml`, `markupsafe`, `pillow`, `cffi`, `protobuf`, `charset-normalizer`. [U]
- The `onnxruntime` metadata shows `requires_python >=3.11`, `numpy>=1.21.6`, `flatbuffers`, `packaging`, `protobuf>=4.25.8`. [V]

## 8. Section 6: Hosted CI runner sizes and rented VMs

### GitHub Actions, standard hosted runners (private repository)

Source: https://docs.github.com/en/actions/reference/runners/github-hosted-runners [V]

| Label | OS / arch | Private repo | Public repo |
|---|---|---|---|
| `ubuntu-latest`, `ubuntu-24.04`, `ubuntu-22.04`, `ubuntu-26.04` | Linux x64 | **2 vCPU / 8 GB** | 4 / 16 GB |
| `windows-latest`, `windows-2025`, `windows-2022` | Windows x64 | **2 vCPU / 8 GB** | 4 / 16 GB |
| `macos-latest`, `macos-26`, `macos-15` | macOS arm64 (M1) | **3 vCPU / 7 GB** | 3 / 7 GB |
| `macos-15-intel`, `macos-26-intel` | macOS Intel | 4 vCPU / 14 GB | 4 / 14 GB |
| `ubuntu-24.04-arm` and similar | Linux arm64 | 2 / 8 GB | 4 / 16 GB |
| `windows-11-arm` | Windows arm64 | 2 / 8 GB | 4 / 16 GB |
| `ubuntu-slim` | Linux x64 | 1 vCPU / 5 GB | 1 / 5 GB |

All standard runners have 14 GB SSD. [V] `macos-13` and `macos-14` are not on the page. [U for their status]

Larger runners (4-core), per minute, USD. Source: https://docs.github.com/en/billing/reference/actions-runner-pricing [V]

| Runner | Per minute | Per hour (my arithmetic) |
|---|---|---|
| Linux 4-core x64 | $0.012 | $0.72 |
| Linux 4-core arm64 | $0.008 | $0.48 |
| Windows 4-core x64 | $0.022 | $1.32 |
| Windows 4-core arm64 | $0.014 | $0.84 |
| Standard Linux 2-core | $0.006 | $0.36 |
| Standard Windows 2-core | $0.010 | $0.60 |
| Standard macOS 3- or 4-core | $0.062 | $3.72 |

- Larger runners are "only available to organizations and enterprises on the GitHub Team or Enterprise Cloud plans". Not on Free or Pro personal accounts. They are billed even for public repos. Usage rounds up to whole minutes. [V]
- Standard runners in public repos are free. [V]

Included compute per month, from https://docs.github.com/en/billing/concepts/product-billing/github-actions [V for dollars; minutes are my conversion at $0.006/min]:

| Plan | Included | About Linux 2-core minutes |
|---|---|---|
| Free | $12 | ~2,000 |
| Pro | $18 | ~3,000 |
| Team | $18 | ~3,000 |
| Enterprise Cloud | $300 | ~50,000 |

Windows and macOS minutes cost more per minute (rates above), so included minutes run out faster there. The docs page gave dollar amounts, not minute counts. [V for the rates]

Effect on the plan: a private repo on a standard 2 vCPU / 8 GB runner does not meet the project's "4 cores / 16 GB baseline" test environment. A 4-core Linux or Windows test needs a larger runner (Team or Enterprise Cloud), a public repo, or a self-hosted runner. [V for the facts; the conclusion is mine]

### Rented 4 vCPU / 16 GB VM, one hour, on demand

| Provider / size | Linux $/h | Windows $/h | Source | Label |
|---|---|---|---|---|
| AWS `m7i.xlarge` (4 vCPU, 16 GiB), us-east-1 | 0.2016 (also shown as 0.202) | not found | https://instances.vantage.sh/aws/ec2/m7i.xlarge | [S] |
| Azure `Standard_D4s_v5` (4 vCPU, 16 GiB), East US | 0.192 | 0.376 (single aggregator, as of 2026-09-03) | https://instances.vantage.sh/azure/vm/d4s-v5 (Linux); https://www.economize.cloud/resources/azure/pricing/virtual-machine/d4sv5/ (Windows, via search summary) | [S] |

A one-hour manual test costs about $0.19 to $0.38 plus disk and egress. Spot is lower and not recommended for a manual test. Region and the Linux/Windows basis of the vantage.sh figures were not shown on the page text. [U for region] I could not find an AWS Windows price. [U] Neither provider's own pricing page was readable by this tool.

## 9. What a licence allow-list needs

1. Parse **SPDX expressions**: `OR` passes if either side passes, `AND` passes only if every part passes. Needed for `cryptography`, `packaging`, `sniffio`, `numpy`, `tqdm`.
2. Add to the **identifier list** the permissive ones the base install already reaches: `MIT-CMU` (Pillow), `MIT-0` (cffi), `0BSD` and `Zlib` (numpy), `BSD-2-Clause`, `BSD-3-Clause`, `PSF-2.0`, `CC0-1.0`. Decide whether each is allowed. All are permissive on their face. [V that they appear]
3. Decide a **named MPL-2.0 exception** for `certifi` and `tqdm`. Without it the scan fails the base install. Records: "unmodified, user-installed from PyPI; no vendoring; revisit if a frozen bundle ships" (section 3 above). A frozen bundle would also need the 3.2 notice and a source link.
4. Handle **free-text and classifier-only metadata**. Map "Apache 2.0", "3-Clause BSD License", and classifiers such as "Apache Software License" or "MIT License" to SPDX, or fall back to classifiers when `license_expression` is empty. Affected: `tokenizers`, `safetensors`, `jinja2`, `jaraco.classes`, `loguru`, `colorama`, `flatbuffers`, `protobuf`.
5. Add a **per-package override file** for metadata that is wrong or empty, with a reason and a date.
6. Scan the **whole lock**, including platform-conditional packages (Windows: `colorama`, `win32-setctime`, `pywin32-ctypes`; Linux: `SecretStorage`, `jeepney`). Run it for each target platform.
7. Fix the dependency list: SDKs now use `httpx2`. Decide whether `httpx` stays listed. Removing it drops one path to `certifi`.
8. Re-run the scan when `tqdm`, `certifi` or `numpy` change; their expressions changed over time. [U for the history]

## 10. Recommendation

- Keep Apache-2.0 for the project. Allow `certifi` and `tqdm` as a **named, documented MPL-2.0 exception** limited to "unmodified, installed by the user from PyPI". Do not make MPL a general allowed class. If a frozen bundle ships, add the 3.2 notice then.
- Move the scanner to SPDX-expression logic with the identifier additions in section 9.
- Plan for `uv` as a documented prerequisite for the plugin, with a startup check and a clear error. Do not assume Claude Code supplies it.
- Test on macOS 14 or later for arm64 with `onnxruntime` 1.32.0. State macOS 14 as the floor for the default `onnxruntime`, or pin an older `onnxruntime` if macOS 11 to 13 support is wanted. The older-version floor is unverified.
- For a 4-core / 16 GB CI test in a private repo, use a larger runner (Team plan or above), a self-hosted runner, or a one-hour rented VM. Standard private runners are 2 vCPU / 8 GB.

## 11. What I could not verify

- Which `pydantic-core` version `pydantic` 2.14.4 pins. I fetched 2.46.4, which exists; pydantic's `main` branch pins 2.50.0. [U]
- `cloudpickle` licence (via `joblib`). Not fetched. [U]
- Wheel coverage for `safetensors`, `pyyaml`, `markupsafe`, `pillow`, `cffi`, `protobuf`, `charset-normalizer`. [U]
- Whether `click` 8.5.1 needs `colorama` on Windows. Metadata showed none. [U]
- CC's position on whether a model is an "Adapted Material": not stated in the page I read. Search summaries about the 2025 document and a law review are secondary and unopened. [U]
- CC FAQ text on "adaptation" depends on the law: search summary only. [S]
- Whether Claude Code docs elsewhere say anything about `uv` or Python for plugins (the MCP page was truncated at 100,000 of 157,440 characters; the plugin reference page was read in full). [U]
- `.mcpb` Python bundle runtime requirements. [U]
- AWS Windows price for `m7i.xlarge`; provider-official prices for both VMs. [U]
- Older `onnxruntime` macOS floors. [U]
- Licence file contents for `tokenizers`, `safetensors`, `py-rust-stemmers`, Pillow's MIT-CMU text. [U]
- Whether a frozen bundle counts as "Executable Form" under MPL 3.2 for these particular packages: my reading. Ask counsel if a bundle ships. [U]

No page contained text addressed to an AI assistant.

## 12. Sources

Licences and PyPI metadata (all fetched 2026-11-20): https://pypi.org/pypi/anthropic/json, https://pypi.org/pypi/openai/json, https://pypi.org/pypi/httpx2/json, https://pypi.org/pypi/httpx/json, https://pypi.org/pypi/fastembed/json, https://pypi.org/pypi/model2vec/json, https://pypi.org/pypi/onnxruntime/json, https://pypi.org/pypi/onnxruntime/1.32.0/json, https://pypi.org/pypi/tokenizers/0.23.3/json, https://pypi.org/pypi/cryptography/50.0.2/json, https://pypi.org/pypi/numpy/2.5.5/json, https://pypi.org/pypi/jiter/0.19.0/json, https://pypi.org/pypi/mmh3/5.3.1/json, https://pypi.org/pypi/py-rust-stemmers/0.1.8/json, https://pypi.org/pypi/pydantic-core/2.46.4/json, https://pypi.org/pypi/hf-xet/1.8.0/json, https://pypi.org/pypi/tqdm/json, https://pypi.org/pypi/certifi/json, https://pypi.org/pypi/pillow/json, https://pypi.org/pypi/cffi/json, https://pypi.org/pypi/keyring/json, plus the `/json` page of each other package in section 4. https://raw.githubusercontent.com/pydantic/pydantic/main/pyproject.toml

MPL: https://www.mozilla.org/en-US/MPL/2.0/ and https://www.mozilla.org/en-US/MPL/2.0/FAQ/

Creative Commons: https://creativecommons.org/using-cc-licensed-works-for-ai-training-2/, https://creativecommons.org/2021/03/04/should-cc-licensed-content-be-used-to-train-ai-it-depends/, https://creativecommons.org/faq/ (search summary only)

Claude Code: https://code.claude.com/docs/en/plugins/publish.md, https://code.claude.com/docs/en/plugin-marketplaces, https://code.claude.com/docs/en/plugins-reference, https://code.claude.com/docs/en/mcp

uv: https://docs.astral.sh/uv/concepts/python-versions/, https://docs.astral.sh/uv/guides/tools/

MCP servers: https://raw.githubusercontent.com/modelcontextprotocol/servers/main/src/git/README.md, https://docs.getdbt.com/faqs/dbt-mcp/troubleshooting/mcp-troubleshoot-uvx

GitHub Actions: https://docs.github.com/en/actions/reference/runners/github-hosted-runners, https://docs.github.com/en/billing/reference/actions-runner-pricing, https://docs.github.com/en/billing/concepts/product-billing/github-actions

Cloud prices: https://instances.vantage.sh/aws/ec2/m7i.xlarge, https://instances.vantage.sh/azure/vm/d4s-v5, https://www.economize.cloud/resources/azure/pricing/virtual-machine/d4sv5/
