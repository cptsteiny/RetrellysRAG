# Register review evidence: licence, maintainer and release history (SEC-302)

Access date for every URL below: 2026-11-29. Research was web-only; nothing was installed or downloaded.

## 1. The question

For the nine direct dependencies in `supply-chain/register.toml` and the three SEC-302 named future dependencies (`cryptography`, `keyring`, `lxml`), what do each package's own PyPI page and source repository say about licence, maintainer and publishing route, and is there any sign of a compromised, hijacked or malicious release of the real package?

Claim labels used below: **[P]** verified from a primary source (PyPI page or JSON, the package's repository, the OpenSSL site); **[S]** taken from a secondary source (news, vendor blog); **[U]** unverified.

Note on method: PyPI JSON pages (`pypi.org/pypi/<name>/json`) and project pages were read through a fetch tool that summarises long pages; for the very large JSON files (lxml, cryptography, ruff, psutil) only the first 100,000 characters were read, so full yank lists for those could not be read from the JSON. Nothing the summaries said depends on the yank lists except where stated.

## 2. Conclusion

- **Licences.** All twelve packages state a licence on the allow-list on their own PyPI page: MIT (mcp, filelock, tomlkit, pytest, pytest-timeout, jsonschema, ruff, pywinpty, keyring), BSD-3-Clause (psutil, lxml), and `Apache-2.0 OR BSD-3-Clause` (cryptography, an SPDX expression of allow-listed licences). No package-level licence needs an owner decision.
- **One item for the owner on licensing: lxml.** The lxml binary wheels bundle libiconv under **LGPL-2.1** (lxml's own `LICENSES.txt`), besides libxml2/libxslt (MIT) and zlib (zlib). lxml itself is BSD-3-Clause. The allow-list is about the declared licence, and LGPL code inside a wheel is not copyleft on lxml's own code, but it is a copyleft component that ships inside a bundled dependency. This is a custom-terms case that the policy does not obviously cover; the owner should decide (section 5, lxml; section 7).
- **Compromise.** No compromised, hijacked, quarantined or malicious release of the real package was found for any of the twelve. The searches are listed in section 4; absence of results is not proof of absence.
- **Publishing route.** Four packages publish from GitHub Actions with PyPI attestations: mcp, filelock, pytest, jsonschema, plus cryptography (five in total, counting cryptography). Seven do not have attestations on the current release: psutil, tomlkit, pytest-timeout, ruff (Trusted Publishing is on, attestations are not), pywinpty, keyring, lxml (sdist confirmed absent; wheels not checked).
- **Two register discrepancies** to correct when the owner marks the entries: pywinpty's maintainer is an individual , not the `spyder-ide` organisation; and `cryptography` 50.0.2 is already in `uv.lock` as a transitive dependency.

## 3. Summary table

"Allow-list verdict" is on the package's declared licence. "Attestations" refers to the current release on PyPI.

| Package | Locked / current version | Licence (PyPI) | Allow-list verdict | Maintainer / org | Compromise found | Attestations | Main sources |
|---|---|---|---|---|---|---|---|
| mcp | 2.3.0 / 2.3.0 | MIT (classifier; `license` field "MIT") | Pass | Model Context Protocol, a Series of LF Projects, LLC; repo `modelcontextprotocol/python-sdk` | No | Yes, Trusted Publishing, GitHub Actions `publish-pypi.yml` | [mcp JSON](https://pypi.org/pypi/mcp/json), [mcp files](https://pypi.org/project/mcp/#files) |
| filelock | 4.2.10 / 4.3.2 | MIT (`license_expression`) | Pass | tox-dev organisation (repo); PyPI contact an individual | No | Yes, GitHub Actions `release.yaml` | [JSON](https://pypi.org/pypi/filelock/json), [files](https://pypi.org/project/filelock/#files) |
| psutil | 7.2.2 / 7.2.2 | BSD-3-Clause (`license` field; no classifier) | Pass | An individual (repository under the maintainer's own account) | No | No (no provenance, no Trusted Publishing) | [JSON](https://pypi.org/pypi/psutil/json), [files](https://pypi.org/project/psutil/#files) |
| tomlkit | 0.15.2 / 0.15.3 | MIT (`license_expression`) | Pass | python-poetry organisation (PyPI owner group "poetry") | No | No (uploaded with the `poetry` tool) | [JSON](https://pypi.org/pypi/tomlkit/json), [files](https://pypi.org/project/tomlkit/#files) |
| pytest | 9.2.0 / 9.2.0 | MIT (`license_expression`) | Pass | pytest-dev organisation | No | Yes, GitHub Actions `deploy.yml` | [JSON](https://pypi.org/pypi/pytest/json), [files](https://pypi.org/project/pytest/#files) |
| pytest-timeout | 2.4.0 / 2.4.0 (2.5.0 yanked) | MIT (`license` field and classifier) | Pass | pytest-dev organisation (repo) | No | No | [JSON](https://pypi.org/pypi/pytest-timeout/json), [files](https://pypi.org/project/pytest-timeout/#files) |
| jsonschema | 4.26.0 / 4.26.0 | MIT (`license_expression`) | Pass | python-jsonschema organisation; author an individual | No | Yes, GitHub Actions `ci.yml` | [JSON](https://pypi.org/pypi/jsonschema/json), [files](https://pypi.org/project/jsonschema/#files) |
| ruff | 0.17.5 / 0.17.6 | MIT (`license_expression`) | Pass | Astral Software Inc. | No | Trusted Publishing yes; no attestations | [JSON](https://pypi.org/pypi/ruff/json), [files](https://pypi.org/project/ruff/#files) |
| pywinpty | 3.1.2 / 3.1.2 | MIT (classifier) | Pass | An individual; no PyPI organisation | No | No | [JSON](https://pypi.org/pypi/pywinpty/json), [files](https://pypi.org/project/pywinpty/#files) |
| cryptography | 50.0.2 (transitive, in lock) / 50.0.2 | `Apache-2.0 OR BSD-3-Clause` (`license_expression`) | Pass (SPDX expression of allow-listed licences) | PyCA (organisation `pyca` on PyPI) | No | Yes, Trusted Publishing, GitHub Actions `pypi-publish.yml`, sdist provenance fetched | [JSON](https://pypi.org/pypi/cryptography/json), [files](https://pypi.org/project/cryptography/#files) |
| keyring | not in lock / 25.7.0 | MIT (`license_expression`) | Pass | Individual: an individual; original author an earlier individual | No | No | [JSON](https://pypi.org/pypi/keyring/json), [files](https://pypi.org/project/keyring/#files) |
| lxml | not in lock / 6.2.1 | BSD-3-Clause (`license` field; no classifier) | Pass for lxml; **wheels bundle LGPL-2.1 libiconv: owner decision** | lxml dev team; two individual PyPI owner accounts | No | sdist: no (404 on provenance). Wheels: not checked | [JSON](https://pypi.org/pypi/lxml/json), [LICENSES.txt](https://raw.githubusercontent.com/lxml/lxml/HEAD/LICENSES.txt) |

## 4. What was searched for compromise

Same set for all twelve unless noted. Every item is a search that was run on 2026-11-29.

1. **OpenSSF malicious-packages repository** (the source for OSV `MAL-` entries). Directory `osv/malicious/pypi/<name>` fetched for each of the twelve exact names: all returned HTTP 404 (no entry). Control: `litellm`, known compromised, returned its entry `MAL-2026-2144.json` ([control](https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/litellm)). **[P]** for the repository state on that day. Limits: the repository lags reports, and does not cover GitHub's own malware advisories.
2. **GitHub Advisory Database, malware filter**, searched for `psutil` only: returned one unrelated advisory (`pylogxo`) ([search](https://github.com/advisories?query=type%3Amalware+ecosystem%3Apip+psutil)). Not run for the other eleven names.
3. **PyPI blog**, front page and page 2 (2025-09 to 2026-11): the only package-level incident reports are LiteLLM/Telnyx (2026-04-02), and earlier phishing campaigns with no packages named. None names our packages ([page 1](https://blog.pypi.org/), [page 2](https://blog.pypi.org/pages/2/), [LiteLLM/Telnyx report](https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/)). **[P]**
4. **General web searches** (five queries, covering: PyPI hijack/account takeover 2026; ruff/Astral compromise; mcp compromise or typosquat; pytest compromise or typosquat; lxml/cryptography hijack; psutil/filelock/tomlkit/jsonschema hijack; keyring/pywinpty malicious). No report of a malicious release of any of the twelve. **[S]**, and a search that finds nothing is not proof.
5. **Named 2026 incidents read, none involving our packages** (context only): litellm 1.82.7 and 1.82.8 (2026-03-24), telnyx, durabletask 1.4.1 to 1.4.3 (2026-05-19), lightning 2.6.2 and 2.6.3 (2026-04-30), mrmustard 0.7.4, xinference 2.6.0 to 2.6.2, elementary-data 0.23.3, the "Hades" campaign of 19 packages ([list checked](https://thehackernews.com/2026/06/hades-pypi-attack-19-packages-poisoned.html), **[S]**), typosquats of MCP libraries (openai-mcp, instructor-mcp, mcpsever; **[S]**, via the search result summaries). The durabletask malware installs `cryptography` as a helper; that is use, not compromise of `cryptography` ([StepSecurity](https://stepsecurity.io/blog/microsofts-durabletask-pypi-package-compromised-in-supply-chain-attack), **[S]**, from a search summary).
6. **Repository security advisory pages** read for ordinary vulnerabilities (not compromise): see each package section.
7. **PyPI yanked releases** read from the JSON summaries where visible: all yanks seen are packaging errors, not security (see per package). Full yank lists for lxml, cryptography, ruff, psutil, keyring and others were not fully readable.

Not done: querying `api.osv.dev` directly (needs POST), `osv.dev` list pages (script-rendered), and PyPI's per-release "quarantined" status (no public listing found). The project's own `advisory_audit.py` queries OSV; running it needs the owner's approval per the M0 plan.

## 5. Per-package evidence

### mcp (2.3.0)

- Licence: PyPI shows MIT (classifier `License :: OSI Approved :: MIT License`, licence file `LICENSE`) ([JSON](https://pypi.org/pypi/mcp/json)). Repository `LICENSE`: MIT, "Copyright (c) 2024 Anthropic, PBC" ([LICENSE](https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/HEAD/LICENSE)). **[P]** Pure Python wheel, so no bundled binary code.
- Maintainer: author "Model Context Protocol, a Series of LF Projects, LLC."; three individual PyPI owner accounts and a further individual maintainer ([JSON](https://pypi.org/pypi/mcp/json)). **[P]**
- Publishing: 2.3.0 uploaded 2026-10-02, both files with provenance and Trusted Publishing, from `modelcontextprotocol/python-sdk`, workflow `.github/workflows/publish-pypi.yml` ([files](https://pypi.org/project/mcp/#files)). **[P]**
- Compromise: none found (section 4 items 1 to 4). Typosquats of MCP-related names exist ([secondary](https://osv.dev/vulnerability/MAL-2026-6384), **[S]**); they are different package names.
- Advisories (context): many ordinary advisories since mid-2026, for example GHSA-84m7-p3x7-pcfv and GHSA-fmmv-w9g8-j3gc (High, 2026-09-30), GHSA-w4fh-qvv9-3v23 (Moderate, 2026-10-05) ([advisories](https://github.com/modelcontextprotocol/python-sdk/security/advisories)). Patched versions not read. **[P]** for existence.
- Note: JSON listed 1.30.0 (2026-09-07) as latest 1.x and 2.3.0 as current; a 2.x major with a breaking API is in the lock.

### filelock (locked 4.2.10, current 4.3.2)

- Licence: `license_expression` MIT; licence file `LICENSE` ([JSON](https://pypi.org/pypi/filelock/json)). Repository `LICENSE`: MIT, "Copyright (c) 2025 its author and contributors" ([LICENSE](https://raw.githubusercontent.com/tox-dev/filelock/HEAD/LICENSE)). **[P]**
- Maintainer: repository organisation `tox-dev`; PyPI lists a maintainer contact an individual. The PyPI summary did not show an ownership block. **[P]**
- Publishing: 4.3.2 (2026-11-27) has provenance, Trusted Publishing, GitHub Actions `.github/workflows/release.yaml` in `tox-dev/filelock` ([files](https://pypi.org/project/filelock/#files)). **[P]**
- Yanked: 3.15.0 "broken release", 3.15.2 "breaks virtualenv" (packaging errors) ([JSON](https://pypi.org/pypi/filelock/json)). **[P]** (post-3.25 yanks not readable.)
- Compromise: none found.
- Advisories (context): ten advisories published 2026-11-22, mostly Low/Moderate Windows lock-handling issues ([advisories](https://github.com/tox-dev/filelock/security/advisories)). The two read name 4.2.12 as the only affected version, patched in 4.3.0 ([GHSA-fmp2-7mgr-gp5h](https://github.com/tox-dev/filelock/security/advisories/GHSA-fmp2-7mgr-gp5h)); the lock has 4.2.10. The other eight were not read. **[P]** for what was read.

### psutil (7.2.2)

- Licence: `license` field "BSD-3-Clause", no `License ::` classifier, no `license_expression` ([JSON](https://pypi.org/pypi/psutil/json)). Repository `LICENSE`: BSD 3-Clause, "Copyright (c) 2009, its individual authors"; no other third-party licence text in that file ([LICENSE](https://raw.githubusercontent.com/giampaolo/psutil/HEAD/LICENSE)). **[P]** The register's maintainer "psutil project" is loose: the author on PyPI is an individual, an individual, and the repo is under his account.
- Publishing: 7.2.2 uploaded 2026-01-28, no provenance, no Trusted Publishing ([files](https://pypi.org/project/psutil/#files)); provenance endpoint for the sdist returns 404 ([check](https://pypi.org/integrity/psutil/7.2.2/psutil-7.2.2.tar.gz/provenance)). **[P]** A single-maintainer, token-based upload route is the weakest publishing posture among the twelve; it is a risk factor, not evidence of compromise.
- Yanked: none visible in the readable part (0.1.0 to 1.0.0) ([JSON](https://pypi.org/pypi/psutil/json)).
- Compromise: none found.
- Advisories: none published ([advisories](https://github.com/giampaolo/psutil/security/advisories)). **[P]**

### tomlkit (locked 0.15.2, current 0.15.3)

- Licence: `license_expression` MIT ([JSON](https://pypi.org/pypi/tomlkit/json)); repository `LICENSE` MIT, "Copyright (c) 2018 its individual author" ([LICENSE](https://raw.githubusercontent.com/python-poetry/tomlkit/HEAD/LICENSE)). **[P]**
- Maintainer: repository `python-poetry/tomlkit`; PyPI ownership shows a maintainer role for `neersighted` under the `poetry` organisation ([JSON](https://pypi.org/pypi/tomlkit/json)). **[P]**
- Publishing: 0.15.3 uploaded 2026-11-24 with the `poetry` tool, no provenance, no Trusted Publishing ([files](https://pypi.org/project/tomlkit/#files)). **[P]**
- Yanked: none, all releases 0.1.0 to 0.15.3 ([JSON](https://pypi.org/pypi/tomlkit/json)). **[P]**
- Compromise: none found.

### pytest (9.2.0)

- Licence: `license_expression` MIT ([JSON](https://pypi.org/pypi/pytest/json)); repository `LICENSE` MIT, "Copyright (c) 2004 Holger Krekel and others" ([LICENSE](https://raw.githubusercontent.com/pytest-dev/pytest/HEAD/LICENSE)). **[P]**
- Maintainer: pytest-dev organisation (repo `pytest-dev/pytest`).
- Publishing: 9.2.0 uploaded 2026-10-27 with provenance, Trusted Publishing, GitHub Actions `.github/workflows/deploy.yml` ([files](https://pypi.org/project/pytest/#files)). **[P]**
- Compromise: none found. Advisories: none published ([advisories](https://github.com/pytest-dev/pytest/security/advisories)). **[P]**

### pytest-timeout (2.4.0)

- Licence: `license` "MIT", classifiers `License :: DFSG approved` and `License :: OSI Approved :: MIT License` ([JSON](https://pypi.org/pypi/pytest-timeout/json)); repository `LICENSE` MIT, "Copyright (C) 2012, 2014 an individual" ([LICENSE](https://raw.githubusercontent.com/pytest-dev/pytest-timeout/HEAD/LICENSE)). **[P]**
- Maintainer: repository `pytest-dev/pytest-timeout`; PyPI author an individual. **[P]**
- Publishing: 2.4.0 uploaded 2025-05-05, no provenance, no Trusted Publishing ([files](https://pypi.org/project/pytest-timeout/#files)). **[P]**
- Yanked: 2.0.0 "Broke python 2 installs"; 2.5.0 (2026-08-16) "accidental breaking change (probably)". Neither is a security yank. This is why 2.4.0 is the current stable. **[P]**
- Compromise: none found. The 2.5.0 yank is worth one look by a human (a release yanked in August 2026 for an unexplained "accidental" change) but the stated reason is not security-related and no source links it to compromise. **[U]** whether the change was benign beyond the stated reason; I did not read the 2.5.0 diff.

### jsonschema (4.26.0)

- Licence: `license_expression` MIT, licence file `COPYING` ([JSON](https://pypi.org/pypi/jsonschema/json)); repository `COPYING` MIT, "Copyright (c) 2013 an individual" ([COPYING](https://raw.githubusercontent.com/python-jsonschema/jsonschema/HEAD/COPYING)). **[P]**
- Maintainer: python-jsonschema organisation; author an individual. **[P]**
- Publishing: 4.26.0 uploaded 2026-01-07 with provenance, Trusted Publishing, GitHub Actions `.github/workflows/ci.yml` ([files](https://pypi.org/project/jsonschema/#files)). **[P]**
- Yanked: 4.0.0 "Improper python_requires declaration" (packaging). **[P]**
- Compromise: none found.

### ruff (locked 0.17.5, current 0.17.6)

- Licence: `license_expression` MIT, licence file `LICENSE` ([JSON](https://pypi.org/pypi/ruff/json)); repository `LICENSE` is MIT, "its author, 2022", followed by third-party notices for autoflake, autotyping, Flake8, flake8-eradicate, flake8-pyi, flake8-simplify, isort, pygrep-hooks, pycodestyle (Expat), pydocstyle, Pyflakes, Pyright, pyupgrade, rome/tools, RustPython, rust-analyzer/text-size. The summary reported all as MIT-style, with no Apache, BSD, GPL or MPL text; the Pyflakes and text-size blocks did not name their licence in the summary ([LICENSE](https://raw.githubusercontent.com/astral-sh/ruff/HEAD/LICENSE)). **[P]** for the file. **[U]** for licences of the Rust crates compiled into the binary wheel: the file above is the project's notice, and I did not read a crate-level licence report. Ruff is a dev-only tool and is not bundled in the shipped package.
- Maintainer: Astral Software Inc.; PyPI owners `crmarsh`, `sarasklenka`, `zanie`; `astral-bot` is a maintainer ([JSON](https://pypi.org/pypi/ruff/json)). **[P]**
- Publishing: 0.17.6 uploaded 2026-11-19; each file says "Uploaded using Trusted Publishing: Yes", but no provenance attestations. Astral's own post says attestations are not uploaded to PyPI yet because of identity incompatibilities, and describes an isolated release environment with two-person approval, and 2FA for organisation members ([files](https://pypi.org/project/ruff/#files), [Astral, 2026-04-08](https://astral.sh/blog/open-source-security-at-astral)). **[P]**
- Compromise: none found. The Hades article mentions ruff only as a tool that blocked a different compromise ([article](https://thehackernews.com/2026/06/hades-pypi-attack-19-packages-poisoned.html), **[S]**). Advisories: none published ([advisories](https://github.com/astral-sh/ruff/security/advisories)). **[P]**

### pywinpty (3.1.2)

- Licence: classifier `License :: OSI Approved :: MIT License`; no `license` or `license_expression` set; licence file `LICENSE.txt` ([JSON](https://pypi.org/pypi/pywinpty/json)). Repository `LICENSE.txt`: MIT, "Copyright (c) 2017 Spyder IDE" ([LICENSE.txt](https://raw.githubusercontent.com/andfoy/pywinpty/HEAD/LICENSE.txt)). **[P]** The wheel contains a compiled Rust extension; the licences of Rust crates inside it were not read. **[U]**
- Maintainer: an individual author; PyPI shows **no organisation**, sole owner an individual account; repository under that individual's account ([JSON](https://pypi.org/pypi/pywinpty/json)). The register says "spyder-ide organisation"; the copyright line says "Spyder IDE" but PyPI ownership and the repo URL are an individual. **[P]** Register should say the individual owner.
- Publishing: 3.1.2 uploaded 2026-10-28, no provenance, no Trusted Publishing ([files](https://pypi.org/project/pywinpty/#files)). **[P]** Single-owner, token-based route, Windows-only install.
- Yanked: 1.0.0 and 1.0.0_dev0, packaging reasons (the readable part of the list). **[P]**
- Compromise: none found.

### cryptography (50.0.2; in `uv.lock` already, not yet a direct dependency)

- Licence: `license_expression` `Apache-2.0 OR BSD-3-Clause`, files `LICENSE`, `LICENSE.APACHE`, `LICENSE.BSD` ([JSON](https://pypi.org/pypi/cryptography/json)); `pyproject.toml` has `license = "Apache-2.0 OR BSD-3-Clause"`; repository `LICENSE` says "made available under the terms of either of the licenses found in LICENSE.APACHE or LICENSE.BSD" ([LICENSE](https://raw.githubusercontent.com/pyca/cryptography/HEAD/LICENSE), [pyproject](https://raw.githubusercontent.com/pyca/cryptography/HEAD/pyproject.toml)). **[P]** Verdict: pass.
- Bundled code: the wheels statically link OpenSSL ([installation docs](https://cryptography.io/en/latest/installation/)). **[P]** OpenSSL 3.0 and later are Apache-2.0; OpenSSL 1.1.1 and earlier are under the dual OpenSSL/SSLeay licence ([OpenSSL licence page](https://openssl-library.org/source/license/index.html)). **[P]** The docs page does not say which OpenSSL version the 50.0.2 wheels contain, so whether the wheels carry Apache-2.0 only is **[U]**; given the docs list OpenSSL 3.0 to 4.0 as tested and the advisories below, 3.x or later is likely but not verified. The Rust crates compiled into the extension are also not licence-checked here. **[U]** Runtime dependencies: `cffi` and `pycparser` (both already in the lock) ([pyproject](https://raw.githubusercontent.com/pyca/cryptography/HEAD/pyproject.toml)). **[P]**
- Maintainer: organisation `pyca` (Python Cryptographic Authority), owner `reaperhulk` ([JSON](https://pypi.org/pypi/cryptography/json)). **[P]**
- Publishing: 50.0.2 uploaded 2026-09-30, all 59 files with provenance, Trusted Publishing, `pyca/cryptography`, `.github/workflows/pypi-publish.yml` ([files](https://pypi.org/project/cryptography/#files)); the sdist provenance object was fetched and shows the same repository and workflow ([provenance](https://pypi.org/integrity/cryptography/50.0.2/cryptography-50.0.2.tar.gz/provenance)). **[P]**
- Compromise: none found. A 2024 Veracode piece on a "Python crypto library updated to steal private keys" is about a different package, `aiocpa` ([Veracode](https://www.veracode.com/blog/python-crypto-library-updated-to-steal-private-keys/)). **[P]**
- Advisories (context, ordinary vulnerabilities): GHSA-537c-gmf6-5ccf (2026-06-09, Moderate) "Vulnerable OpenSSL included in cryptography wheels", patched in 48.0.1; GHSA-g6cj-pr64-35w5 (2026-07-31, Moderate, PKCS#7 oracle); GHSA-r6ph-v2qm-q3c2 (2026-02-10, High, SECT curve subgroup validation) ([advisories](https://github.com/pyca/cryptography/security/advisories), [GHSA-537c-gmf6-5ccf](https://github.com/pyca/cryptography/security/advisories/GHSA-537c-gmf6-5ccf)). The lock's 50.0.2 is newer than the patched version for the one read. **[P]**

### keyring (25.7.0; not yet a dependency)

- Licence: `license_expression` MIT, licence file listed as `LICENSE`; no licence classifier ([JSON](https://pypi.org/pypi/keyring/json)). The repository `pyproject.toml` has `license = "MIT"` and uses the build requirement `coherent.licensed` ([pyproject](https://raw.githubusercontent.com/jaraco/keyring/main/pyproject.toml)). **The repository root has no `LICENSE` file** (22 root entries read through the GitHub contents API: none is a licence file; the GitHub page shows no licence) ([contents](https://api.github.com/repos/jaraco/keyring/contents/), [repo](https://github.com/jaraco/keyring)). So the licence text exists only in built distributions (apparently generated at build time by `coherent.licensed`), and the licence "read from the package's own page" is the PyPI metadata plus the `pyproject.toml` field. **[P]** for these observations; **[U]** for the mechanism (I did not open the sdist or the plugin). Verdict: MIT, pass; recommend the owner be aware that no licence file is in the source tree.
- Dependencies (from `pyproject.toml`): `pywin32-ctypes` (Windows), `SecretStorage` and `jeepney` (Linux), `importlib_metadata` (Python below 3.12), `jaraco.classes`, `jaraco.functools`, `jaraco.context` ([pyproject](https://raw.githubusercontent.com/jaraco/keyring/main/pyproject.toml)). **[P]** for the list. Their licences were **not** checked here; from general knowledge they are permissive (jaraco packages MIT, importlib_metadata Apache-2.0, pywin32-ctypes and SecretStorage BSD-3-Clause, jeepney MIT) but that is **[U]**. The M0 licence scan should check them once keyring is in the lock.
- Maintainer: individual, an individual, sole PyPI owner, no organisation; original author an earlier individual ([JSON](https://pypi.org/pypi/keyring/json)). **[P]** The repository has a `SECURITY.md` pointing to GitHub advisories and Tidelift ([SECURITY.md](https://raw.githubusercontent.com/jaraco/keyring/main/SECURITY.md)). The repo also contains an `AGENTS.md`; I did not read it, and nothing was acted on.
- Publishing: 25.7.0 uploaded 2025-11-16, no provenance, no Trusted Publishing ([files](https://pypi.org/project/keyring/#files)); sdist provenance 404 ([check](https://pypi.org/integrity/keyring/25.7.0/keyring-25.7.0.tar.gz/provenance)). **[P]**
- Compromise: none found. Advisories: none published ([advisories](https://github.com/jaraco/keyring/security/advisories)). **[P]**

### lxml (6.2.1; not yet a dependency)

- Licence: PyPI `license` "BSD-3-Clause", no classifier; licence files `LICENSE.txt` and `LICENSES.txt` ([JSON](https://pypi.org/pypi/lxml/json)). Repository `LICENSE.txt`: BSD 3-Clause, "Copyright (c) 2004 Infrae" ([LICENSE.txt](https://raw.githubusercontent.com/lxml/lxml/HEAD/LICENSE.txt)). **[P]** Verdict for lxml itself: pass.
- **Bundled third-party code.** `LICENSES.txt` states that the officially distributed binary wheels include bundled zlib, iconv, libxml2, libxslt and libexslt, "linked, used and distributed under their following respective licenses": zlib (zlib licence), **iconv (LGPL 2.1)**, libxml2 (MIT), libxslt (MIT), libexslt (MIT) ([LICENSES.txt](https://raw.githubusercontent.com/lxml/lxml/HEAD/LICENSES.txt)). **[P]** The same file lists other items with other licences that live in the source repository, not necessarily in wheels: `test.py` GPL (Shuttleworth Foundation), ISO Schematron material and `RNG2Schtrn.xsl`/`XSD2Schtrn.xsl` described as unlicensed, difflib and CPython `xml.etree` PSF-2.0, `lxml.html`/`cssselect` BSD. **[P]** for the file text; **[U]** which of these ship in the wheel. The installation page does not say which libxml2/libxslt versions are in the wheels, and says Windows wheels may lag ([installation](https://lxml.de/installation.html)). **[P]** A secondary source says recent Windows wheels bundle libiconv 1.17 (search summary, **[S]**), and I could not tell which platforms' wheels (macOS, Windows, Linux) contain libiconv. **[U]**
- Flag: **LGPL-2.1 libiconv inside the wheel.** Not on the allow-list; not a licence of lxml. Owner decision needed (options in section 7).
- Maintainer: "lxml dev team"; two individual PyPI owner accounts, no organisation; source `github.com/lxml/lxml` ([JSON](https://pypi.org/pypi/lxml/json)). **[P]**
- Publishing: the project page was blocked by a bot challenge, so the wheel table could not be read. The sdist provenance endpoint for 6.2.1 returns 404 ([check](https://pypi.org/integrity/lxml/6.2.1/lxml-6.2.1.tar.gz/provenance)), so the sdist has no attestation. **[P]** A search summary says the 6.1.3 sdist page showed "without provenance" (**[S]**). Wheel attestations, Trusted Publishing status: **[U]**.
- Compromise: none found (section 4).
- Advisories (context, ordinary vulnerabilities, high relevance to SEC-091 XML parsing): six GHSA entries, four published 2026-11-27: heap double-free in `XMLPullParser`/`iterparse` (GHSA-27mw-m39x-fm32, High, affected 6.1.3, patched 6.2.0), use-after-free (GHSA-59qx-3jjv-x996, High), libxml2 XPath memory corruption in bundled wheels (GHSA-p8vp-2pg3-qf7w, Moderate, patched 6.2.0), CDATA out-of-bounds read (GHSA-23p9-v872-36p9, Moderate); plus an XXE advisory with default `iterparse()` and `ETCompatXMLParser()` (GHSA-vfmq-68hx-4jfw, High, 2026-04-18) ([advisories](https://github.com/lxml/lxml/security/advisories), [GHSA-27mw](https://github.com/lxml/lxml/security/advisories/GHSA-27mw-m39x-fm32), [GHSA-p8vp](https://github.com/lxml/lxml/security/advisories/GHSA-p8vp-2pg3-qf7w)). Patched versions for the other three were not read. **[P]** for what was read. Planning note: SEC-303's 7-day cutoff means any release after 2026-11-22 cannot be locked yet.

## 6. Control and cross-check notes

- The `.../provenance` endpoint returned a provenance object for cryptography 50.0.2 (control) and 404 for psutil, keyring and lxml sdists, matching what the project pages said for psutil and keyring. I treat 404 as "no attestation for that file".
- All PyPI project pages were read for current versions; several packages are newer than the lock (filelock 4.3.2 vs 4.2.10, tomlkit 0.15.3 vs 0.15.2, ruff 0.17.6 vs 0.17.5). The register describes a package and not a version, so this does not change a verdict.
- No fetched page contained text addressed to an AI assistant. The keyring repository listing includes a file called `AGENTS.md`; it was not opened and nothing from it was used.

## 7. Recommendation

1. Treat the nine register entries as supported by this evidence for licence and maintainer. The owner can set `release_history_checked = true` after reading this file; this report does not change the register. Entries to correct first: pywinpty maintainer (individual an individual account); psutil maintainer (individual, an individual).
2. For `cryptography` and `keyring`: add entries (licence pass). For keyring, note that the licence text is not in the source repository and its dependencies need the lock-time licence scan.
3. For `lxml`: the owner decides on the bundled LGPL-2.1 libiconv before the M1 plan is approved. Options: (a) accept the bundled LGPL code with a recorded note and ship the licence texts (lxml wheels do this by including `LICENSES.txt`); (b) make lxml an optional extra; (c) use a stdlib XML route with `defusedxml`-style limits instead (not researched here: SEC-091's requirements decide whether that is viable). I did not research (c). Recommend (a) or (b) only after confirming which wheels contain libiconv (open point 1), because on Linux the manylinux wheels may use the system C library's iconv (unverified).
4. Weak publishing routes (no attestations): psutil, tomlkit, pytest-timeout, ruff, pywinpty, keyring, lxml. None is a finding by itself. The lock hashes (SEC-300) and the 7-day cutoff (SEC-303) are the controls.

## 8. Open points (could not settle)

1. **Which lxml wheels contain libiconv**, and whether the libiconv is linked statically or dynamically on each platform. Needs the wheel contents or lxml's build script. **[U]**
2. **lxml wheel attestations / Trusted Publishing**: project page blocked by a bot challenge; only the sdist was checked.
3. **OpenSSL version in cryptography 50.0.2 wheels** and the licences of the Rust crates in the cryptography, ruff and pywinpty wheels. **[U]**
4. **Licences of keyring's dependencies** (not read). **[U]**
5. **Patched versions** for eight filelock advisories, three lxml advisories and the mcp advisories were not read.
6. **Full yank lists** for lxml, cryptography, ruff, psutil, keyring, mcp (JSON truncated).
7. **No direct OSV query** (POST API and script-rendered pages could not be fetched); GitHub malware-advisory search was run for `psutil` only.
8. **pytest-timeout 2.5.0 yank** (2026-08-16): reason stated as an accidental breaking change; not examined further.
9. The pywinpty copyright line names "Spyder IDE" while PyPI shows an individual owner; whether there is any organisational control of the project is **[U]**.
10. The spec row for SEC-302 also names `tomlkit` (covered here) and the file path is `docs/specs/15-security-and-privacy.md`, not `15-security.md`.

## 9. Sources

PyPI project pages and JSON (all accessed 2026-11-29):
- https://pypi.org/pypi/mcp/json, https://pypi.org/project/mcp/#files
- https://pypi.org/pypi/filelock/json, https://pypi.org/project/filelock/#files
- https://pypi.org/pypi/psutil/json, https://pypi.org/project/psutil/#files, https://pypi.org/integrity/psutil/7.2.2/psutil-7.2.2.tar.gz/provenance
- https://pypi.org/pypi/tomlkit/json, https://pypi.org/project/tomlkit/#files
- https://pypi.org/pypi/pytest/json, https://pypi.org/project/pytest/#files
- https://pypi.org/pypi/pytest-timeout/json, https://pypi.org/project/pytest-timeout/#files
- https://pypi.org/pypi/jsonschema/json, https://pypi.org/project/jsonschema/#files
- https://pypi.org/pypi/ruff/json, https://pypi.org/project/ruff/#files
- https://pypi.org/pypi/pywinpty/json, https://pypi.org/project/pywinpty/#files
- https://pypi.org/pypi/cryptography/json, https://pypi.org/project/cryptography/#files, https://pypi.org/integrity/cryptography/50.0.2/cryptography-50.0.2.tar.gz/provenance
- https://pypi.org/pypi/keyring/json, https://pypi.org/project/keyring/#files, https://pypi.org/integrity/keyring/25.7.0/keyring-25.7.0.tar.gz/provenance
- https://pypi.org/pypi/lxml/json, https://pypi.org/integrity/lxml/6.2.1/lxml-6.2.1.tar.gz/provenance

Repository licence files and metadata:
- https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/HEAD/LICENSE
- https://raw.githubusercontent.com/tox-dev/filelock/HEAD/LICENSE
- https://raw.githubusercontent.com/giampaolo/psutil/HEAD/LICENSE
- https://raw.githubusercontent.com/python-poetry/tomlkit/HEAD/LICENSE
- https://raw.githubusercontent.com/pytest-dev/pytest/HEAD/LICENSE
- https://raw.githubusercontent.com/pytest-dev/pytest-timeout/HEAD/LICENSE
- https://raw.githubusercontent.com/python-jsonschema/jsonschema/HEAD/COPYING
- https://raw.githubusercontent.com/astral-sh/ruff/HEAD/LICENSE
- https://raw.githubusercontent.com/andfoy/pywinpty/HEAD/LICENSE.txt
- https://raw.githubusercontent.com/pyca/cryptography/HEAD/LICENSE, https://raw.githubusercontent.com/pyca/cryptography/HEAD/pyproject.toml
- https://raw.githubusercontent.com/jaraco/keyring/main/pyproject.toml, https://api.github.com/repos/jaraco/keyring/contents/, https://github.com/jaraco/keyring, https://raw.githubusercontent.com/jaraco/keyring/main/SECURITY.md
- https://raw.githubusercontent.com/lxml/lxml/HEAD/LICENSE.txt, https://raw.githubusercontent.com/lxml/lxml/HEAD/LICENSES.txt, https://lxml.de/installation.html
- https://cryptography.io/en/latest/installation/, https://openssl-library.org/source/license/index.html

Compromise and advisory searches:
- https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/ (per-package subdirectories `<name>` for the twelve names; control `litellm`)
- https://github.com/advisories?query=type%3Amalware+ecosystem%3Apip+psutil
- https://blog.pypi.org/, https://blog.pypi.org/pages/2/, https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/
- https://thehackernews.com/2026/06/hades-pypi-attack-19-packages-poisoned.html
- https://stepsecurity.io/blog/microsofts-durabletask-pypi-package-compromised-in-supply-chain-attack
- https://osv.dev/vulnerability/MAL-2026-6384
- https://www.veracode.com/blog/python-crypto-library-updated-to-steal-private-keys/
- https://astral.sh/blog/open-source-security-at-astral
- https://github.com/modelcontextprotocol/python-sdk/security/advisories, https://github.com/tox-dev/filelock/security/advisories, https://github.com/tox-dev/filelock/security/advisories/GHSA-fmp2-7mgr-gp5h, https://github.com/pytest-dev/pytest/security/advisories, https://github.com/giampaolo/psutil/security/advisories, https://github.com/astral-sh/ruff/security/advisories, https://github.com/jaraco/keyring/security/advisories, https://github.com/pyca/cryptography/security/advisories, https://github.com/pyca/cryptography/security/advisories/GHSA-537c-gmf6-5ccf, https://github.com/lxml/lxml/security/advisories, https://github.com/lxml/lxml/security/advisories/GHSA-27mw-m39x-fm32, https://github.com/lxml/lxml/security/advisories/GHSA-p8vp-2pg3-qf7w
