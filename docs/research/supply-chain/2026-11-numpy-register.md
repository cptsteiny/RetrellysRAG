# Register review evidence: numpy (SEC-302)

Access date for every URL below: 2026-11-29. Research was web-only; nothing was installed or downloaded. Same method and claim labels as `2026-11-register-release-history.md`: **[P]** verified from a primary source (PyPI page or JSON, the package's repositories, the OpenSSF repository); **[S]** taken from a secondary source; **[U]** unverified.

## 1. The question

Does the real `numpy` package, at the newest release older than seven days on 2026-11-29, pass the project's licence allow-list (including what its wheels bundle), come from a trustworthy publishing route, and show no sign of a compromised or malicious release, so that it can be added to `supply-chain/register.toml`?

## 2. Conclusion

- **Version.** numpy **2.5.5**, uploaded 2026-11-15 (14 days old). It is also the newest release on PyPI, so the seven-day cutoff (SEC-303) does not change the choice. [P] ([PyPI page](https://pypi.org/project/numpy/), [JSON](https://pypi.org/pypi/numpy/2.5.5/json), [release feed](https://pypi.org/rss/project/numpy/releases.xml))
- **Declared licence.** PyPI `license_expression` is `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`. Every identifier is on the allow-list. [P] ([JSON](https://pypi.org/pypi/numpy/2.5.5/json)) Pass.
- **Flagged bundled component: yes, one.** The binary wheels (Linux, Windows, macOS OpenBLAS builds) carry the **GCC runtime library (libgfortran) under `GPL-3.0-or-later WITH GCC-exception-3.1`**, which is not on the allow-list. [P] for the wheel licence files in the release repository ([Linux](https://raw.githubusercontent.com/numpy/numpy-release/main/tools/wheels/LICENSE_linux.txt), [Windows](https://raw.githubusercontent.com/numpy/numpy-release/main/tools/wheels/LICENSE_win32.txt), [macOS](https://raw.githubusercontent.com/numpy/numpy-release/main/tools/wheels/LICENSE_osx.txt)). The same files list OpenBLAS (BSD-3-Clause) and its bundled LAPACK (`BSD-3-Clause-Open-MPI`, not on the allow-list either, but a permissive BSD-style licence). The Accelerate build on macOS 14+ uses Apple's system framework and does not bundle OpenBLAS. [P] for the build choice ([cibuildwheel.toml](https://raw.githubusercontent.com/numpy/numpy-release/main/cibuildwheel.toml), [wheels.yml](https://raw.githubusercontent.com/numpy/numpy-release/main/.github/workflows/wheels.yml)).
- **Same kind of question as lxml's libiconv?** Yes in kind, milder in degree. Both are a component inside a binary wheel whose licence is not on the allow-list and is not the package's own licence. They differ in that libiconv is plain LGPL-2.1, while libgfortran is GPL-3.0-or-later with the GCC Runtime Library Exception 3.1, whose text grants "permission to propagate a work of Target Code formed by combining the Runtime Library with Independent Modules" (quoted from the wheel licence file, [Linux](https://raw.githubusercontent.com/numpy/numpy-release/main/tools/wheels/LICENSE_linux.txt), [P]). Whether the exception's "eligible compilation process" condition holds for numpy's build is a legal reading I did not make. **[U]** The owner should decide both questions the same way, as a bundled-runtime-with-exception policy, rather than one by one. The numpy wheels ship the licence text (a release check requires the text "This binary distribution of ... also bundles the following software" in `LICENSE.txt` in `dist-info/licenses`, [check_license.py](https://raw.githubusercontent.com/numpy/numpy-release/main/tools/wheels/check_license.py), [P]).
- **Libquadmath (LGPL).** The current Linux wheel licence file does not mention libquadmath, libgcc as a separate item, or any LGPL component, as read through a summarising fetch tool. [P] for the file, with the tool's limit. I did not read the wheel's contents. **[U]** whether the built wheels contain no libquadmath.
- **Publishing.** Trusted Publishing with attestations on all 66 files of 2.5.5, from the separate repository `numpy/numpy-release`, workflow `.github/workflows/wheels.yml`, environment `pypi`. [P]
- **Compromise.** No compromised, hijacked, quarantined or malicious release of the real `numpy` found. A typosquat, `nhmpy`, copied numpy 2.4.6 and was malicious (context only). [P] for the OpenSSF 404, [S] for the typosquat.
- **Advisories.** None published for numpy on GitHub, none in the PyPI `vulnerabilities` field for 2.5.5. [P]
- **Wheels.** numpy 2.5.5 wheels exist for all four platforms on Python 3.12 and 3.13. Size of the CPython 3.13 macOS arm64 wheel: **5,508,218 bytes** (`macosx_14_0_arm64`) or **10,744,599 bytes** (`macosx_11_0_arm64`); two wheels exist, see section 4. [P]

## 3. Findings in detail

### 3.1 Licence

| Item | Finding | Label and source |
|---|---|---|
| PyPI `license_expression` (2.5.5) | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`; `license` field null; no `License ::` classifiers | [P] [JSON](https://pypi.org/pypi/numpy/2.5.5/json) |
| Main licence | BSD 3-clause text, "NumPy Developers", 2005 to 2026 | [P] [LICENSE.txt](https://raw.githubusercontent.com/numpy/numpy/main/LICENSE.txt) |
| Licence files in the distribution | 17 files: the main `LICENSE.txt`, plus per-directory files for libdivide, pythoncapi-compat, highway, dragon4, x86-simd-sort, SVML, pocketfft, lapack_lite, `numpy/ma`, and the `numpy/random` generators | [P] [JSON](https://pypi.org/pypi/numpy/2.5.5/json) |
| Root of the main repository | Only `LICENSE.txt`; no `LICENSES_bundled.txt` exists (the listing shows none, and the raw URL returns 404) | [P] [contents](https://api.github.com/repos/numpy/numpy/contents/) |
| Mapping of the 17 files to the five SPDX ids | Not checked file by file. Some of the 17 (for example highway, x86-simd-sort, SVML, libdivide) have licences I did not read; the expression on PyPI claims they are covered by the five ids | **[U]** |

Third-party code compiled into the wheels (from the three wheel licence files; the release repository's `LICENSE.txt` itself carries only the main text, [LICENSE.txt](https://raw.githubusercontent.com/numpy/numpy-release/main/LICENSE.txt), [P]):

| Component | Licence | Platforms | On allow-list? | Label and source |
|---|---|---|---|---|
| OpenBLAS (shipped as `libscipy_openblas*`) | BSD-3-Clause | Linux, Windows, macOS `11_0` wheel and Intel macOS; not the macOS 14+ arm64 Accelerate wheel | Yes | [P] wheel licence files above |
| LAPACK inside OpenBLAS | `BSD-3-Clause-Open-MPI` | same | **No**, an identifier not on the list; permissive BSD-style | [P] same |
| GCC runtime library (libgfortran) | `GPL-3.0-or-later WITH GCC-exception-3.1` | Linux (x86-64 and aarch64), Windows, macOS OpenBLAS wheel | **No**, flagged | [P] same |
| Apple Accelerate | Apple system framework; linked, not bundled | macOS 14+ arm64 `macosx_14_0` wheel | Not a bundled component; terms not read | [P] for build choice, **[U]** for Apple's terms |

The Linux file names only the GCC runtime as a GPL-family item; the Windows and macOS files name the same three entries. [P]

### 3.2 Maintainer and publishing route

- Owner: the `numpy` organisation on PyPI (`/org/numpy/`); three individual maintainer accounts are listed; author string "Travis E. Oliphant et al."; maintainer contact the NumPy developers' mailing list. [P] ([PyPI page](https://pypi.org/project/numpy/))
- Source repository `numpy/numpy`; wheels are built in a separate repository, `numpy/numpy-release`, by `.github/workflows/wheels.yml` with cibuildwheel pinned to a commit SHA, actions pinned to commit SHAs, and a PyPI publish job that runs only on manual dispatch and requires the release commit to be an exact tag. Environment approval rules live in GitHub settings and could not be read. [P] for the workflow, **[U]** for the reviewer rules ([wheels.yml](https://raw.githubusercontent.com/numpy/numpy-release/main/.github/workflows/wheels.yml))
- PyPI says all 66 files of 2.5.5 have provenance, uploaded with Trusted Publishing, repository `numpy/numpy-release`. [P] ([PyPI page](https://pypi.org/project/numpy/))
- I read the attestation endpoint directly for three wheels (cp313 macOS 14 arm64, cp313 manylinux x86-64, cp313 win_amd64): each shows publisher GitHub, repository `numpy/numpy-release`, workflow `wheels.yml`, environment `pypi`. The files page shows the sdist with Trusted Publishing "Yes" and the same repository and workflow. [P] ([macOS](https://pypi.org/integrity/numpy/2.5.5/numpy-2.5.5-cp313-cp313-macosx_14_0_arm64.whl/provenance), [Linux](https://pypi.org/integrity/numpy/2.5.5/numpy-2.5.5-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl/provenance), [Windows](https://pypi.org/integrity/numpy/2.5.5/numpy-2.5.5-cp313-cp313-win_amd64.whl/provenance), [files](https://pypi.org/project/numpy/2.5.5/#files))
- Runs code at install: wheels-only, no install hooks in a wheel; the `requires_dist` is empty (no dependencies). [P] ([JSON](https://pypi.org/pypi/numpy/2.5.5/json))
- The repository `SECURITY.md` points to Tidelift for reports and says nothing on release signing. [P] ([security page](https://github.com/numpy/numpy/security))

### 3.3 Release history and compromise search

Same search set as the earlier review. Every item was run on 2026-11-29.

1. **OpenSSF malicious-packages, `osv/malicious/pypi/numpy`:** HTTP 404, no entry. Control: `osv/malicious/pypi/litellm` returns `MAL-2026-2144.json`, so the path scheme works. [P] for the repository state that day; the repository lags reports ([numpy path](https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/numpy), [control](https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/litellm)).
2. **Web search "numpy PyPI package compromised malicious release supply chain attack":** no report that the `numpy` package was compromised. Results are the LiteLLM/Telnyx incident ([PyPI blog](https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/)) and a numpy typosquat (below). [S]; a search that finds nothing is not proof.
3. **Release cadence, from the PyPI feed:** 2.4.0 (2025-12-20), 2.4.1 (2026-01-10), 2.4.2 (2026-01-31), 2.4.3 (2026-03-09), 2.4.4 (2026-03-29), 2.4.5 (2026-05-15), 2.4.6 (2026-05-18), 2.5.0rc1 (2026-06-02), 2.5.0 (2026-06-21), 2.5.1 (2026-07-04), 2.5.2 (2026-08-09), 2.5.3 (2026-09-06), 2.5.4 (2026-10-10), 2.5.5 (2026-11-15). Regular, no unusual gaps or out-of-pattern uploads. [P] ([feed](https://pypi.org/rss/project/numpy/releases.xml)) Whether each file was built from the matching tag was not checked. **[U]**
4. **Yanked releases.** Verified: **numpy 2.4.0** is yanked on PyPI with reason "Backward compatibility bug", all 72 files, uploaded 2025-12-20; 2.4.1 followed three weeks later. A packaging or compatibility yank, not security. [P] ([2.4.0 JSON](https://pypi.org/pypi/numpy/2.4.0/json)) 2.5.5 is not yanked. [P] The full yank list for the older 1.x and 2.x series was **not** read: the full JSON is 3.7 million characters and the simple index is 587,000; I read only the first 100,000 characters of each, which cover versions up to about 1.12. **[U]** for every other release.
5. **Typosquat (context only): `nhmpy`.** OSV `MAL-2026-5302`, published 2026-06-08, affected versions "2.*, 2.4.6, 2.4.7". Its metadata copies numpy's author and maintainer and links numpy.org; its contents are a verbatim copy of numpy 2.4.6; another reporter says it is published from a compromised account and runs an obfuscated JavaScript infostealer at Python startup, linked to a "Mini Shai Hulud" campaign. [S] ([OSV](https://osv.dev/vulnerability/MAL-2026-5302), [bad-packages](https://bad-packages.kam193.eu/pypi/package/nhmpy)) This is a different package name; the real `numpy` is not involved. The risk for the project is a mistyped name in `pyproject.toml`; the hashed lock from the real name controls it.
6. **GitHub malware advisory search for numpy:** not run. **PyPI quarantine status:** no public listing found. **Direct OSV POST query:** not possible with the fetch tool.

### 3.4 Advisories

- GitHub Security Advisories for `numpy/numpy`: "There aren't any published security advisories." [P] ([advisories](https://github.com/numpy/numpy/security/advisories))
- PyPI JSON for 2.5.5: top-level `vulnerabilities` is an empty list. [P] ([JSON](https://pypi.org/pypi/numpy/2.5.5/json))
- Older CVEs cited by secondary sources (CVE-2021-34141, -33430, -41495, -41496; -41495 is marked disputed in NVD data): not read in detail, years old, and not about 2.5.x. [S] ([search summary of vendor advisories](https://db.gcve.eu/vuln/CVE-2021-41495))
- CVE-2025-71355 (published 2026-06-30) names numpy only because the vulnerable product is Picklescan, which misses numpy's `runstring` as an unsafe pickle global; it is not a numpy flaw. [P] ([INCIBE](https://www.incibe.es/en/incibe-cert/early-warning/vulnerabilities/cve-2025-71355))
- Note for SEC-091/related work: numpy `.npy` files with pickled object arrays are loaded only when `allow_pickle=True`; memory-mapping float32 arrays does not need it. This is general knowledge, not from this research. **[U]**

## 4. Wheels for our platforms (numpy 2.5.5, `requires_python >=3.12`)

All files uploaded 2026-11-15, none yanked. Sizes in bytes from the release JSON. [P] ([JSON](https://pypi.org/pypi/numpy/2.5.5/json))

| Platform | cp312 wheel | bytes | cp313 wheel | bytes |
|---|---|---|---|---|
| Windows x86-64 | `win_amd64` | 12,580,189 | `win_amd64` | 12,573,354 |
| Linux x86-64 | `manylinux_2_27_x86_64.manylinux_2_28_x86_64` | 15,720,599 | same tag | 15,713,899 |
| Linux aarch64 | `manylinux_2_27_aarch64.manylinux_2_28_aarch64` | 15,284,117 | same tag | 15,278,148 |
| macOS arm64, OpenBLAS | `macosx_11_0_arm64` | 10,749,920 | `macosx_11_0_arm64` | 10,744,599 |
| macOS arm64, Accelerate (macOS 14+) | `macosx_14_0_arm64` | 5,513,680 | `macosx_14_0_arm64` | 5,508,218 |

- Yes, numpy 2.x wheels exist for every target platform on both Python versions. [P]
- Two arm64 macOS wheels exist for each Python version. Both are valid on macOS 14+. Which one `uv` records or installs is **[U]**; my reading is that uv prefers the more specific, higher OS tag (`macosx_14_0`), but I did not check. The register field reads "as named in uv.lock", so the value must be set after the lock exists, from whichever wheel the lock selects for macOS arm64. Proposed value below is the 14.0 wheel; the alternative is in a comment.
- Manylinux wheels need glibc 2.28 or newer (tag `manylinux_2_28`). [P] (tag text)

## 5. Recommendation

1. **Add numpy 2.5.5** as a dependency. The declared licence passes, publishing is the strongest tier (Trusted Publishing, attestations, separate release repository with pinned actions), no malicious release of the real package was found, and wheels exist for every platform.
2. **Owner decision on the bundled GCC runtime (libgfortran, GPL-3.0-or-later WITH GCC-exception-3.1) and LAPACK (`BSD-3-Clause-Open-MPI`).** Decide it together with lxml's libiconv: a rule such as "a wheel may carry a runtime library under the GCC Runtime Library Exception, with the licence text shipped" would settle numpy; lxml's LGPL-2.1 libiconv is a separate, stricter case. Adding `BSD-3-Clause-Open-MPI` to `allow` is an owner decision under the policy file. Do not decide this in the register note.
3. **Keep the scan honest.** The `licence_scan.py` tool reads the declared expression, which for numpy lists only allow-listed ids and omits the bundled libraries. If the scan is meant to read wheel contents, it will flag libgfortran; if it reads metadata only, it will not. Check which before the milestone relies on it. **[U]** (I did not read `licence_scan.py`.)
4. **Pin by exact name.** `nhmpy` shows a name-confusion attack on numpy's identity; the register entry and lock hold the real name.
5. Mark `release_history_checked = true` only with the open points in section 6 accepted: the older yank list was not read, and no direct OSV query ran.

## 6. What could not be verified

1. Yank status of every numpy release except 2.4.0 and 2.5.5 (the JSON and simple index were too large to read in full). **[U]**
2. Whether the built wheels contain libquadmath or any LGPL component: only the licence text files were read, through a summarising tool, and no wheel was opened. **[U]**
3. The legal effect of the GCC Runtime Library Exception for this project's distribution. **[U]**
4. Licences of the 17 distribution licence files beyond what PyPI's SPDX expression asserts. **[U]**
5. The reviewer and approval rules on the `pypi` GitHub environment of `numpy/numpy-release`. **[U]**
6. Which of the two macOS arm64 wheels `uv` selects. **[U]**
7. Apple's terms for the Accelerate framework. **[U]**
8. Direct OSV query and GitHub malware-advisory search for `numpy`. Not run.
9. Whether `licence_scan.py` reads wheel contents or only metadata. **[U]**
10. No fetched page contained text addressed to an AI assistant.

## 7. Proposed register entry

```toml
[numpy]
licence = "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0"
maintainer = "NumPy organisation on PyPI (three individual maintainer accounts); wheels built and published from the numpy/numpy-release repository"
release_history_checked = true
runs_code_at_install = false
planned = true
# size_bytes: macOS arm64, CPython 3.13, the macosx_14_0_arm64 (Accelerate) wheel.
# The macosx_11_0_arm64 (OpenBLAS) wheel is 10744599 bytes. Set this from the wheel uv.lock names.
size_bytes = 5508218
reviewed = 2026-11-29
note = "2.5.5 (uploaded 2026-11-15), Trusted Publishing with attestations. Wheels bundle OpenBLAS (BSD-3-Clause), LAPACK (BSD-3-Clause-Open-MPI) and the GCC runtime library libgfortran (GPL-3.0-or-later WITH GCC-exception-3.1); the macOS 14+ arm64 wheel uses Apple Accelerate instead. Owner decision on the bundled GCC runtime, with lxml's libiconv. 2.4.0 was yanked for a compatibility bug. A numpy typosquat, nhmpy, was malicious (MAL-2026-5302)."
```

Remove `planned = true` when numpy is added to `pyproject.toml`; a planned entry may omit `size_bytes`, a direct dependency must carry it.

## 8. Sources

PyPI (all accessed 2026-11-29):
- https://pypi.org/project/numpy/ , https://pypi.org/project/numpy/2.5.5/#files
- https://pypi.org/pypi/numpy/2.5.5/json , https://pypi.org/pypi/numpy/json , https://pypi.org/pypi/numpy/2.4.0/json
- https://pypi.org/rss/project/numpy/releases.xml , https://pypi.org/simple/numpy/
- https://pypi.org/integrity/numpy/2.5.5/numpy-2.5.5-cp313-cp313-macosx_14_0_arm64.whl/provenance
- https://pypi.org/integrity/numpy/2.5.5/numpy-2.5.5-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl/provenance
- https://pypi.org/integrity/numpy/2.5.5/numpy-2.5.5-cp313-cp313-win_amd64.whl/provenance

Repositories:
- https://raw.githubusercontent.com/numpy/numpy/main/LICENSE.txt , https://api.github.com/repos/numpy/numpy/contents/ , https://raw.githubusercontent.com/numpy/numpy/main/LICENSES_bundled.txt (404)
- https://github.com/numpy/numpy/security , https://github.com/numpy/numpy/security/advisories
- https://raw.githubusercontent.com/numpy/numpy-release/main/LICENSE.txt
- https://raw.githubusercontent.com/numpy/numpy-release/main/tools/wheels/LICENSE_linux.txt , LICENSE_win32.txt , LICENSE_osx.txt , check_license.py (same directory)
- https://raw.githubusercontent.com/numpy/numpy-release/main/cibuildwheel.toml , https://raw.githubusercontent.com/numpy/numpy-release/main/.github/workflows/wheels.yml

Compromise and advisory searches:
- https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/numpy (404), https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/litellm (control)
- https://blog.pypi.org/posts/2026-04-02-incident-report-litellm-telnyx-supply-chain-attack/
- https://osv.dev/vulnerability/MAL-2026-5302 , https://bad-packages.kam193.eu/pypi/package/nhmpy
- https://www.incibe.es/en/incibe-cert/early-warning/vulnerabilities/cve-2025-71355
- https://db.gcve.eu/vuln/CVE-2021-41495
- Earlier review for method: `docs/research/supply-chain/2026-11-register-release-history.md`
