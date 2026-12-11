# Review of the P2 parser packages (SEC-302): licences, history, native bundles, grammar wheels

Date of research: 2026-12-10. Web only. Nothing was installed or downloaded, no wheel was opened, and no benchmark was run.

Corrected 2026-12-10: section 11 item 2 said that "FreeType and zstd-style dual offers" include GPLv2; only FreeType offers that alternative. Its option (c) stated `pypdf`'s weaker layout data as fact; it is unverified inference.

Claim labels: **[P]** verified from a primary source (PyPI JSON or provenance endpoint, the project's repository, its own licence or build files, the vendor's documentation); **[S]** taken from a secondary source (deps.dev, which mirrors PyPI dates; a search summary; a mailing-list post); **[U]** unverified. "Inference" marks my reading.

Method note. Pages were read through a fetch tool that summarises long pages, so quoted file contents are the tool's reading, not a byte-exact copy. Version lists and dates come from `api.deps.dev` (Google; **[S]**, derived from PyPI) and were checked against PyPI's own per-version JSON (**[P]**) for the selected release of each package. Attestations were read from `pypi.org/integrity/<project>/<version>/<file>/provenance` (404 means no attestation for that file; the control `cryptography` 50.0.2 returned a provenance object). A search that found nothing is not proof of absence.

## 1. The question

For the 19 packages of the plan's "New dependencies" table, the 14 grammar wheels of spec 03 section 12, and everything they bring in, what are the licences, bundled native components, publishing routes and release histories, which release would `uv lock` take, and what needs an owner decision before Task 5 adds them?

## 2. Conclusion

- **No sign of a compromised, hijacked or malicious release** was found for any of the 53 packages reviewed (section 6). Evidence is thin where stated: exact-name checks and version histories, not a full read of every changelog.
- **Six findings need the owner** (section 11, "Needs the owner"). The main ones: (1) `regex` (via `dateparser`) is `Apache-2.0 AND CNRI-Python`, and CNRI-Python is not on the allow-list; (2) the `pypdfium2` and `Pillow` wheels bundle libraries under licences outside the allow-list (FreeType licence, IJG, libpng, libtiff, Unicode-3.0, AGG notice, Boost, Old MIT); none is copyleft; (3) `pypdfium2`'s `License` field is not an SPDX expression and it has no classifier, so the licence scan as written reports it `unknown` and fails (inference from reading the scan code); (4) the cutoff in `pyproject.toml` (2026-11-22) selects `lxml` 6.1.3, which has known High advisories fixed in 6.2.0 and 6.2.1; (5) `tokenizers` pulls the Hugging Face Hub client stack (with a Rust download client) into the base install for a function we will not call; (6) the plan's dependency table is wrong in places (see section 3).
- **`py3langid` does not use pickle** from 0.4.0: its loader calls `np.load(..., allow_pickle=False)` on an xz-compressed `.npz`. Versions up to 0.3.0 shipped pickled models, so the dependency needs the floor `>=0.4.0` (section 8). This is not an SEC-110 conflict.
- **All 14 grammar wheels exist for all four platforms on 3.12 and 3.13** (stable-ABI wheels). The SQL and Kotlin wheels exist: `tree-sitter-sql` and `tree-sitter-kotlin`. ING-117's list does not change (section 7).
- **The only package found to fetch data at first use is the Hugging Face stack**, and only if a function such as `Tokenizer.from_pretrained` is called. Keep it off with `HF_HUB_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1` in the scrubbed environment and by loading only with `Tokenizer.from_file` (section 9).

## 3. The real dependency set, from current metadata

`requires_dist` was read from PyPI's per-version JSON of the selected release (**[P]**). Packages already in `uv.lock` are marked; their versions are read from `uv.lock`.

| Brought in by | Runtime dependencies (markers noted) |
|---|---|
| `pypdfium2` | none |
| `pypdf` | `typing_extensions` only for Python below 3.11 (not installed on 3.12 or 3.13) |
| `python-docx` | `lxml`, `typing_extensions` (locked 4.16.0) |
| `python-pptx` | `Pillow`, `XlsxWriter`, `lxml`, `typing-extensions` |
| `openpyxl` | `et-xmlfile` |
| `beautifulsoup4` | `soupsieve`, `typing-extensions` |
| `markdown-it-py` | `mdurl` |
| `python-frontmatter` | `pyyaml` |
| `python-oxmsg` | `click` (locked 8.5.1), `olefile`, `typing_extensions` |
| `nbformat` | `fastjsonschema`, `jsonschema` (locked 4.26.0, with `attrs` 26.1.0, `jsonschema-specifications` 2025.9.1, `referencing` 0.37.0, `rpds-py` 2026.9.1), `jupyter-core`, `traitlets` |
| `jupyter-core` | `platformdirs`, `traitlets`; no `pywin32` appeared in the core list the tool returned (**[U]**; `pywin32` 312 is locked anyway) |
| `py3langid` | `numpy` (locked 2.5.5) |
| `dateparser` | `python-dateutil`, `pytz`, `regex`, `tzlocal`; extras `calendars`, `langdetect` not installed |
| `python-dateutil` 4.0.0 | `tzdata` (no `six` since 4.0.0) |
| `tzlocal` | `tzdata` on Windows only |
| `tokenizers` | `huggingface-hub` (`>=0.16.4,<3.0`) |
| `huggingface-hub` 2.4.0 | `click`, `filelock` (locked 4.2.10), `fsspec`, `hf-xet` (x86_64, amd64, arm64, aarch64 machines), `httpx2` (locked 2.16.0), `packaging` (locked 26.3), `pyyaml`, `tqdm`, `typing-extensions`; `tomli` only below Python 3.11 |
| `tqdm` | `colorama` on Windows (locked 0.4.6) |
| `ruamel.yaml` | none (`ruamel.yaml.clib` and `ruamel.yaml.clibz` are extras only) |
| `tree-sitter`, grammar wheels, `charset-normalizer`, `puremagic`, `XlsxWriter`, `et-xmlfile`, `soupsieve`, `mdurl`, `olefile`, `fastjsonschema`, `traitlets`, `platformdirs`, `pytz`, `tzdata`, `fsspec`, `hf-xet`, `regex`, `Pillow`, `PyYAML` | none at the base level |

Corrections to the plan's "New dependencies" table (**[P]** from the metadata above):

- **`certifi` and `requests` are not brought in.** `huggingface-hub` 2.x uses `httpx2` (already locked, with `truststore`), not `requests`. The note on `tokenizers` should list `huggingface-hub`, `hf-xet`, `fsspec`, `tqdm`, `click`, `pyyaml`, `httpx2` (locked). The MPL-2.0 approval for `certifi` is not needed here; `tqdm` (MPL-2.0 AND MIT) is, and it is on the approved list.
- **`six` is not brought in** (python-dateutil 4.0.0 dropped it).
- **`ruamel.yaml.clib` is not installed** (extras only) and should leave the native list.
- `tzdata` is a new transitive package (via python-dateutil 4.0.0).
- The count of new packages: 19 direct, 14 grammar wheels, and 20 transitive not yet locked (`Pillow`, `XlsxWriter`, `et-xmlfile`, `soupsieve`, `mdurl`, `PyYAML`, `olefile`, `fastjsonschema`, `jupyter-core`, `traitlets`, `platformdirs`, `regex`, `python-dateutil`, `pytz`, `tzlocal`, `tzdata`, `huggingface-hub`, `hf-xet`, `fsspec`, `tqdm`) plus `lxml`.

## 4. The release `uv lock` takes, and what each package is

The cutoff in `pyproject.toml` is `exclude-newer = "2026-11-22T00:00:00Z"` (read **[P]**). The lock refresh rule (supply-chain README) sets the cutoff to the refresh date minus 7 days; Task 5 sets the new date. The column "if cutoff 2026-12-03" is the pick if Task 5 refreshes on 2026-12-10 (dates from deps.dev **[S]**; the metadata of those later releases was not read, except where noted). Pre-releases are not taken by uv by default (for example `tokenizers` 1.0.0rc5 and `lxml` 7.0.0b1 are skipped).

Columns: native = the wheel contains compiled code. "mac arm64 313" is the size in bytes of the wheel for CPython 3.13 on macOS arm64 (the pure-Python wheel where there is one). "Attest." = PyPI attestation on the selected release's file (Trusted Publishing), read from the provenance endpoint.

### 4.1 Direct dependencies

| Package | Pick at 2026-11-22 (uploaded) | If cutoff 2026-12-03 | Licence (PyPI field / classifier) | Native? | mac arm64 313 (bytes) | Maintainer (PyPI owners) | Attest. |
|---|---|---|---|---|---|---|---|
| pypdfium2 | 5.15.2 (2026-11-09) | same | `License`: "BSD-3-Clause, Apache-2.0, dependency licenses"; no expression, no classifier | Yes (PDFium) | 3,710,813 (`py3-none-macosx_13_0_arm64`) | pypdfium2-team; one owner account (mara004) | Yes, GitHub `pypdfium2-team/pypdfium2`, `main.yaml`, env `release` |
| pypdf | 7.1.1 (2026-11-18) | 7.2.0 (2026-11-26) | `BSD-3-Clause` (expression) | No | 421,026 | py-pdf; owners Martin.Thoma, mfenniak, stefan6419846 | Yes, `py-pdf/pypdf`, `publish-to-pypi.yaml`, env `pypi` |
| python-docx | 1.2.0 (2025-06-16) | same | MIT; classifier MIT | No | 252,987 | owner scanny (individual) | No (404) |
| python-pptx | 1.0.2 (2024-08-07) | same | MIT; classifier MIT | No | 472,788 | owner scanny | No (404) |
| openpyxl | 3.1.5 (2024-06-28) | same | MIT; classifier MIT | No | 250,910 | owners CharlieX, eric.gazoni; source on foss.heptapod.net | No (404) |
| beautifulsoup4 | 4.15.0 (2026-06-07) | same | "MIT License"; classifier MIT | No | 109,924 | owner leonard (individual) | No (404) |
| lxml | 6.1.3 (2026-09-02) | 6.2.1 (2026-11-29) | `BSD-3-Clause`; no classifier | Yes | 8,590,357 (`cp313 macosx_10_13_universal2`; no arm64-only wheel) | lxml dev team; owners faassen, scoder | No (404 on the 6.1.3 universal2 wheel) |
| markdown-it-py | 4.3.0 (2026-11-10) | same | classifier MIT (no field) | No | 96,951 | owner cjsewell; repo under executablebooks | Yes, `executablebooks/markdown-it-py`, `tests.yml`, env `pypi` |
| python-frontmatter | 1.3.0 (2026-05-20) | same | expression `MIT` | No | 10,562 | owner eyeseast (individual) | No (404) |
| striprtf | 0.0.35 (2026-10-24) | same | expression `BSD-3-Clause`; classifier BSD | No | 8,448 | owner joshy (individual) | No (404) |
| python-oxmsg | 0.0.2 (2025-02-03) | same | MIT; classifier MIT | No | 31,455 | owner scanny | No (404) |
| nbformat | 5.11.1 (2026-08-17) | same | "BSD 3-Clause License" text; classifier BSD | No | 79,849 | jupyter org; nine owners | No (404) |
| ruamel.yaml | 0.19.1 (2026-01-02) | same | MIT; classifier MIT | No (C speed-ups are extras) | 118,102 | owner anthon (individual); hosted on SourceForge | No (404) |
| tree-sitter | 0.26.1 (2026-11-09) | 0.27.0 (2026-11-23) | classifier MIT (no field) | Yes | 142,067 (`cp313 macosx_11_0_arm64`) | owners maxbrunsfeld, patrickthomson | No (404) |
| charset-normalizer | 3.5.2 (2026-09-30) | 3.5.3 (2026-11-23) | `MIT` field | Yes (compiled wheel; pure wheel not read) | 366,626 (`cp313 macosx_10_13_universal2`) | owner Ousret; repo under jawah | Yes, `jawah/charset_normalizer`, `cd.yml`, env `pypi` |
| puremagic | 2.3.0 (2026-11-16) | same | expression `MIT`; requires Python >=3.12 | No | 73,366 | owner cdgriffith (individual) | Yes, `cdgriffith/puremagic`, `pythonpublish.yml`, env `pypi` |
| py3langid | 0.4.0 (2026-09-02) | same | expression `BSD-3-Clause` | No (ships a model) | 4,600,605 | owner adbar (individual) | No (404) |
| dateparser | 1.5.1 (2026-11-17) | same | expression `BSD-3-Clause` | No | 376,770 | scrapinghub (Zyte); six owners | Yes, `scrapinghub/dateparser`, `publish.yml` |
| tokenizers | 0.23.3 (2026-10-09) | same | classifier Apache Software License (no field); repo `Cargo.toml` says Apache-2.0 | Yes (Rust) | 3,101,381 (`cp310-abi3 macosx_11_0_arm64`) | Hugging Face; owners ArthurZucker, danieldk | Yes, `huggingface/tokenizers`, `python-release.yml`, env `release` |

All values **[P]** (PyPI per-version JSON and provenance endpoints) except the later-cutoff picks (**[S]**, deps.dev).

### 4.2 Transitive packages not yet locked

| Package | Pick at 2026-11-22 (uploaded) | Licence | Native? | mac arm64 313 (bytes) | Maintainer | Attest. |
|---|---|---|---|---|---|---|
| Pillow | 13.0.0 (2026-10-16) | expression `MIT-CMU` (on the allow-list) | Yes | 4,852,187 | owners aclark, hugovk, radarhere, wiredfool | Yes, `python-pillow/Pillow`, `wheels.yml`, env `release-pypi` |
| XlsxWriter | 3.3.3 (2026-11-20); 3.3.5 on 2026-11-29 | `BSD-2-Clause` | No | 191,291 | owner jmcnamara | No |
| et-xmlfile | 2.0.0 (2024-10-25) | MIT | No | 18,059 | owner CharlieX | No |
| soupsieve | 4.1.3 (2026-11-20); 4.1.4 on 2026-12-01 | `MIT`; requires Python >=3.11.5 | No | 59,792 | owner facelessuser | Yes, `facelessuser/soupsieve`, `deploy.yml`, env `pypi` |
| mdurl | 0.1.2 (2022-08-14) | MIT classifier | No | 9,979 | owner hukkin | No |
| PyYAML | 6.0.4 (2026-11-20) | MIT | Yes (LibYAML 0.2.6 built in) | 179,961 | owners ingy, nitzmahone, tinita | No |
| olefile | 0.47 (2023-12-01) | field "BSD"; classifier BSD | No | 114,565 | owner decalage | No |
| fastjsonschema | 2.22.3 (2026-11-01) | BSD-3-Clause field, classifier BSD | No | 28,442 | owner horejsek | No |
| jupyter-core | 5.9.1 (2025-10-16) | expression `BSD-3-Clause` | No | 29,032 | jupyter org | No |
| traitlets | 5.16.1 (2026-08-03) | "BSD 3-Clause License"; classifier BSD | No | 86,211 | jupyter org | No |
| platformdirs | 4.14.8 (2026-11-20); 4.14.9 on 2026-11-27 | expression `MIT`; requires Python >=3.11 | No | 94,267 | tox org | Yes, `tox-dev/platformdirs`, `release.yaml`, env `release` |
| regex | 2026.11.19 (2026-11-18); 2026.11.30 on 2026-11-30 | expression `Apache-2.0 AND CNRI-Python` | Yes | 294,869 (`cp313 macosx_11_0_arm64`) | owner mrabarnett (individual) | No |
| python-dateutil | 4.0.0 (2026-11-01) | expression `BSD-3-Clause`; requires Python >=3.11 | No | 92,853 | owners jarondl, pganssle, tpievila; maintainer `dateutilbot` | Yes, `dateutil/dateutil`, `publish.yml`, env `release` |
| pytz | 2026.6 (2026-10-29) | MIT | No | 506,321 | owner stub | Yes, `stub42/pytz`, `publish.yml` |
| tzlocal | 5.4.5 (2026-10-22) | expression `MIT` | No | 18,215 | owners agronholm, regebro | No |
| tzdata | 2026.6 (2026-10-28) | Apache-2.0 | No | 348,210 | `python` org; owners pganssle, stanfromireland | Yes, `python/tzdata`, `publish.yml`, env `release` |
| huggingface-hub | 2.4.0 (2026-10-29); 2.5.0 on 2026-11-26 | Apache-2.0 (field and classifier) | No | 857,021 | Hugging Face; five owners | Yes, `huggingface/huggingface_hub`, `release.yml`, env `pypi` |
| hf-xet | 1.8.0 (2026-10-30); 1.8.2 on 2026-12-08 | expression `Apache-2.0` | Yes (Rust) | 3,600,947 (`cp38-abi3 macosx_11_0_arm64`) | Hugging Face; five owners | Yes, `huggingface/xet-core`, `release.yml`, env `release` |
| fsspec | 2026.6.0 (2026-06-16) | expression `BSD-3-Clause` | No | 203,949 | owners mdurant, tomaugspurger | No |
| tqdm | 4.70.1 (2026-09-11) | `MPL-2.0 AND MIT` (on `mpl_approved`) | No | 80,199 | owners casper.dcl, tqdm | Yes, `tqdm/tqdm`, `test.yml`, env `pypi` |

Sources: PyPI per-version JSON `https://pypi.org/pypi/<name>/<version>/json` and provenance endpoints (**[P]**); later-cutoff picks from deps.dev (**[S]**).

Already in `uv.lock`, no new review beyond this cross-check: `click` 8.5.1, `filelock` 4.2.10, `packaging` 26.3, `typing-extensions` 4.16.0, `numpy` 2.5.5, `jsonschema` 4.26.0, `attrs` 26.1.0, `jsonschema-specifications` 2025.9.1, `referencing` 0.37.0, `rpds-py` 2026.9.1 (native, Rust), `pywin32` 312, `colorama` 0.4.6, `httpx2` 2.16.0, `truststore` (**[P]**, read from `uv.lock`). Their licences are checked by the existing licence scan in CI (not re-read here). `jsonschema`, `filelock` and `numpy` have register entries from M0.

### 4.3 Wheel coverage for the three platforms

Verified file lists (**[P]**): `pypdfium2` (py3-none wheels for win_amd64, manylinux x86_64 and aarch64, macosx_13_0_arm64), `tree-sitter` (cp312 and cp313 for all four platforms), `tokenizers` and `hf-xet` (abi3 wheels for win_amd64, manylinux x86_64 and aarch64, macOS arm64), `lxml` 6.1.3 (cp313 for all four), `Pillow` 13.0.0 (cp313 for all four), `PyYAML` 6.0.4 (cp313 for all four), `regex` 2026.11.19 (cp313 for all four). The cp312 wheels of `lxml`, `Pillow`, `PyYAML`, `regex`, `charset-normalizer` and the non-macOS wheels of `charset-normalizer` were not read (**[U]**); `[tool.uv] no-build = true` and `lock_checks.py` make a missing wheel fail the lock.

## 5. Licences of the packages themselves

Every package's own licence is on the allow-list except `regex` (CNRI-Python part). `tqdm` is MPL-2.0 AND MIT and is on the approved list with its conditions. `Pillow` is `MIT-CMU` (allowed). No GPL, LGPL or AGPL package-level licence was found. The two classifier-only packages (`tokenizers`: Apache Software License; `markdown-it-py`, `tree-sitter`: MIT) pass the scan through `CLASSIFIER_IDS` (read in `tools/supply_chain/licence_scan.py`, **[P]**). `olefile`'s field is "BSD" with the generic BSD classifier, which the scan reads as BSD-3-Clause (Inference; olefile's own text was not read, **[U]**).

Not mentioned elsewhere: the `lxml` repository's `LICENSES.txt` also lists a GPL test script and unlicensed Schematron files that live in the source tree, not necessarily the wheel (**[P]** from `docs/research/supply-chain/2026-11-register-release-history.md`; wheel contents **[U]**).

## 6. Release history: compromise, hijack, typosquat

What was done, for the 19 direct packages, the 20 transitive ones and 3 of the 14 grammar wheels (`tree-sitter-python`, `-sql`, `-kotlin`); the other 11 grammar names were not checked in the malicious-packages repository.

1. **OpenSSF malicious-packages repository**: `osv/malicious/pypi/<name>` fetched for each name; 404 (no entry) for all of them. Control: `litellm` returned `MAL-2026-2144.json`. **[P]** for the repository state on 2026-12-10. This checks the real names only, not look-alike names. The repository lags reports.
2. **Version lists with dates** for every package (deps.dev, **[S]**). Read for gaps, bursts after dormancy, and withdrawn releases.
3. **Bursts and withdrawn releases read against the project's own notes** (all **[P]** unless marked):
   - `python-dateutil` 3.0.0 (2026-10-21) and 4.0.0 (2026-11-01) after 2.9.0.post0 (2024-03-01). Release notes (GitHub releases page) say both were published by pganssle; 3.0.0 moved to Trusted Publishing and `tzdata`; 4.0.0 needs Python 3.11 and drops `six`; the PyPI maintainer `dateutilbot` appears nowhere in the notes, but both files carry attestations from `dateutil/dateutil` `publish.yml`, so the publisher is the project's own workflow. The majors are breaking (stricter `isoparse`; DST-gap behaviour), which matters for `dateparser`'s compatibility (section 12), not for safety.
   - `PyYAML` 6.0.4 (2026-11-20) after 6.0.3 (2025-09-25): published by nitzmahone with a signed commit; adds Python 3.15, fixes exponential merge-key expansion, rebuilds wheels with LibYAML 0.2.6. No attestation on the wheel (PyYAML does not publish them).
   - `soupsieve` 3.0 and 3.0.1 are yanked (they need Python 3.11.5 for possessive quantifiers; 3.0.2 sets that floor), then 4.0 on 2026-11-03 with breaking selector behaviour (`template` and `iframe` contents no longer part of the document), 4.1.x to 4.1.4 by 2026-12-01. One owner (facelessuser); attested.
   - `pypdf` 7.0.0 to 7.3.1 (seven releases in five weeks, 2026-11-06 to 2026-12-08): changelog shows resource-limit hardening (no CVE ids stated). Attested.
   - `markdown-it-py` 4.1.0 and 4.2.0 (May 2026) and 4.3.0 (2026-11-10) after 4.0.0 (2025-08-11): changelog shows features and two security fixes in 4.3.0 (quadratic inline parsing). Attested.
   - `python-frontmatter` 1.1.0 (January), 1.2.0 (2026-05-17), 1.3.0 (2026-05-20) after 1.0.1 (2023): all published by eyeseast; type annotations, uv migration. No maintainer change visible. No attestation.
   - `striprtf` 0.0.30 to 0.0.35 (April to October 2026) after 0.0.29: all by joshy; 0.0.34 is a Dependabot bump of a dev dependency. No attestation.
   - `tzlocal` 5.4.1 (2026-06-16) is deprecated as a "Mistaken release" (packaging error, replaced by 5.4.2 the same day).
   - `mdurl` 0.0.1 is yanked (2021, earliest release); `tzdata` 1.2016.5a1 is yanked; `beautifulsoup4` 4.13.0 is deprecated. Not security events.
4. **Generic web searches** (two, for typosquats of the direct names and for 2026 compromises of `tree-sitter`, `tokenizers`, `huggingface-hub`, `dateutil`, `pyyaml`): no report naming any of our packages. The 2026 incidents they returned (LiteLLM and Telnyx in March, Xinference in April, durabletask in May, the "Hades" campaign in June, a Microsoft Agent Framework quarantine in November) involve other packages. **[S]**. A Veracode write-up of a 2024 typosquat campaign names `pillow` look-alikes (20 variations, **[S]**); that is a warning about look-alike names, not a compromise of `Pillow`.
5. **deps.dev advisories**: the `lxml` 6.1.3 and `pypdf` 7.1.1 pages listed no advisory keys, yet `lxml` has known GHSA entries (item below), so deps.dev's advisory data is not reliable here. Advisories were not read package by package; SEC-304's `advisory_audit.py` (OSV) is the check, once the lock exists.
6. **`lxml` advisories** (relevant to the pick): per `lxml`'s own `CHANGES.txt`, 6.1.3 (2026-09-02) fixed external parameter entity parsing; 6.2.0 (2026-11-27) fixed GHSA-23p9-v872-36p9 (CDATA heap exposure), GHSA-59qx-3jjv-x996 (a non-well-formed entity crashes `iterparse()` with default settings) and GHSA-27mw-m39x-fm32 (memory corruption in the pull parsers); 6.2.1 (2026-11-29) fixes regressions and more edge cases. **[P]** (`https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/CHANGES.txt`). The earlier register research rated GHSA-27mw and GHSA-59qx High with 6.2.0 as the fix (`docs/research/supply-chain/2026-11-register-release-history.md`, **[P]**).
7. **Single-owner and unattested projects** are listed in section 4; none is a finding by itself. The lock hashes (SEC-300) and the 7-day cutoff (SEC-303) are the controls. Projects with a single individual owner and no attestation: `python-docx`, `python-pptx`, `python-oxmsg`, `python-frontmatter`, `striprtf`, `py3langid`, `ruamel.yaml`, `regex`, `XlsxWriter`, `olefile`, and 12 of the 14 grammar wheels (owner `amaanq`, section 7).
8. **Staleness** (informational): `openpyxl` 3.1.5 (2024-06), `python-pptx` 1.0.2 (2024-08), `python-oxmsg` 0.0.2 (2025-02), `olefile` 0.47 (2023-12), `et-xmlfile` 2.0.0 (2024-10), `mdurl` 0.1.2 (2022-08) have had no release for 6 months or more. No archive notice was looked for.

## 7. Spec 03 open point 1: the grammar wheels

Every wheel below is a stable-ABI wheel (`cp39-abi3` or `cp310-abi3`), which installs on CPython 3.12 and 3.13 on every platform listed. All file lists read from PyPI per-version JSON (**[P]**). Package licence is the PyPI `License` field: `MIT` for all 14; ten also carry the MIT classifier. No wheel has an attestation (404 on the provenance endpoint for one file of each; the Simple API listed `provenance: null` for all 71 files of `tree-sitter-python`).

| PyPI name (version, uploaded) | Windows x64 | macOS arm64 | Linux x64 | Linux arm64 | Python 3.12 / 3.13 | mac arm64 wheel (bytes) | Owner |
|---|---|---|---|---|---|---|---|
| `tree-sitter-python` 0.25.0 (2025-09-11) | yes | yes | yes | yes | yes / yes | 76,691 | amaanq (per sibling pages; not shown on this one) |
| `tree-sitter-javascript` 0.25.0 (2025-09-01) | yes | yes | yes | yes | yes / yes | 66,440 | listed authors Brunsfeld, Qureshi |
| `tree-sitter-typescript` 0.23.2 (2024-11-11) | yes | yes | yes | yes | yes / yes | 302,008 | amaanq |
| `tree-sitter-java` 0.23.5 (2024-12-21) | yes | yes | yes | yes | yes / yes | 62,288 | amaanq |
| `tree-sitter-c` 0.24.2 (2026-04-22) | yes | yes | yes | yes | yes / yes | 86,213 | Brunsfeld, Qureshi |
| `tree-sitter-cpp` 0.23.4 (2024-11-11) | yes | yes | yes | yes | yes / yes | 315,513 | Brunsfeld, Qureshi |
| `tree-sitter-c-sharp` 0.24.0 (2026-11-18) | yes | yes | yes | yes | yes / yes | 479,142 | amaanq |
| `tree-sitter-go` 0.25.0 (2025-08-29) | yes | yes | yes | yes | yes / yes | 48,674 | amaanq |
| `tree-sitter-rust` 0.24.2 (2026-03-27) | yes | yes | yes | yes | yes / yes | 136,812 | amaanq |
| `tree-sitter-ruby` 0.23.1 (2024-11-11) | yes | yes | yes | yes | yes / yes | 195,069 | amaanq |
| `tree-sitter-php` 0.25.2 (2026-11-19) | yes | yes | yes | yes | yes / yes | 233,270 | Brunsfeld, Qureshi |
| `tree-sitter-bash` 0.25.1 (2025-12-02) | yes | yes | yes | yes | yes / yes | 202,659 | Brunsfeld, Qureshi |
| `tree-sitter-sql` 0.3.13 (2026-11-10) | yes | yes | yes | yes | yes / yes | 1,052,361 | author "derek stride"; repository `derekstride/tree-sitter-sql` |
| `tree-sitter-kotlin` 1.1.0 (2025-01-09) | yes | yes | yes | yes | yes / yes | 337,016 | amaanq; repository `tree-sitter-grammars/tree-sitter-kotlin` |

Platform tags: Windows x64 `win_amd64`; macOS arm64 `macosx_11_0_arm64`; Linux x64 `manylinux2014/2_17/2_28 x86_64`; Linux arm64 `manylinux2014/2_17/2_28 aarch64`. Windows arm64 and musllinux wheels also exist (musllinux aarch64 only for some) and are not needed.

- **No grammar lacks a wheel for any of the four platforms.** ING-117's list does not change. Ruby, PHP and Kotlin (the three the spec could not verify) all have wheels, so open point 1 can be settled.
- **SQL grammar:** `tree-sitter-sql`. **Kotlin grammar:** `tree-sitter-kotlin`.
- **TSX** is not a separate package in the spec's 14 names; `tree-sitter-typescript` is expected to carry both the TypeScript and TSX grammars, and `tree-sitter-php` both PHP variants (**[U]**: from general knowledge, not read in a source this session). Task 5's test should load `tsx` from `tree-sitter-typescript`.
- **ABI match between grammar and `tree-sitter`** was not verified: the grammars declare `tree-sitter~=0.22` to `~=0.25` only under an optional `core` extra; the Python binding at the pick is 0.26.1 (0.27.0 later). Whether each grammar's language ABI loads in 0.26.1 is **[U]**; Task 5 or the code-parser task needs one loading test per grammar.
- **Provenance concerns:** 12 of 14 grammar packages are owned by one individual account and none has attestations. All were uploaded recently or long ago without a gap that suggests a takeover; `tree-sitter-c` (2026-04-22) and `tree-sitter-c-sharp` (2026-11-18) are the recent ones. The 7-day cutoff covers `c-sharp` (4 days before the cutoff) and `php` (3 days) only barely at 2026-11-22.
- The bundled native code in each grammar wheel is the generated `parser.c` (and a scanner, where there is one), licensed as the grammar (MIT per each PyPI field); the C runtime of `tree-sitter` itself is in the `tree-sitter` wheel (MIT classifier). I did not read the wheel contents or each upstream `LICENSE` file (**[U]**). Inference.

## 8. `py3langid` and pickle (SEC-110's intent)

**It does not load pickle at the pick.** At tag `v0.4.0`, `py3langid/modelio.py` decompresses `data/model.npz.xz` with `lzma` and opens it with `np.load(tmp, allow_pickle=False)` (**[P]**: `https://raw.githubusercontent.com/adbar/py3langid/v0.4.0/py3langid/modelio.py`; the file says "npz inside LZMA, no pickle"). The project's `HISTORY.rst` says 0.4.0 made npz plus LZMA the only supported format and removed pickle support (**[P]**), and the current `master` rejects a pickle model by checking the zip magic bytes. Before 0.4.0 the models were pickles, so a floor `py3langid>=0.4.0` matters. The wheel's own contents were not opened (**[U]**). The 4.6 MB wheel size matches a bundled model.

No conflict with SEC-110, so this is not on the owner list. Task 5 should pin `>=0.4.0,<0.5`, and a test may assert that `np.load` is called with `allow_pickle=False` or that the packaged model starts with the zip magic bytes.

## 9. Does anything download at import or first use?

| Package | Finding | Label |
|---|---|---|
| `tokenizers` | Importing the module does not download. `Tokenizer.from_pretrained` is implemented by calling Python `huggingface_hub.hf_hub_download` (`bindings/python/src/tokenizer.rs` at tag v0.23.3); no Rust `http` feature is used. `Tokenizer.from_file` needs no network. | **[P]** for `from_pretrained`; import-time behaviour of the compiled module **[U]** (the Python `__init__` has no network code) |
| `huggingface-hub` (2.x) | Reads environment variables at import. `HF_HUB_OFFLINE=1`: no HTTP calls to the Hub, `HfApi` raises. `HF_HUB_DISABLE_TELEMETRY=1` (or `DO_NOT_TRACK`): disables usage telemetry and the transfer-performance reports `hf_xet` sends. `HF_HUB_DISABLE_XET=1` disables `hf-xet`. The update check applies to the `hf` command-line tool only (`HF_HUB_DISABLE_UPDATE_CHECK=1`). | **[P]** (docs) |
| `hf-xet` | Compiled client for Hub transfers; used only through `huggingface_hub` downloads and uploads. | **[S]**: from the docs above; its own import behaviour **[U]** |
| `pypdfium2` | Wheels bundle PDFium; the README describes network access only at setup time when building from source (the sdist), not at runtime. We install wheels only (`no-build = true`). | **[P]** (README) |
| `py3langid` | Model ships in the wheel; no download in the loader code read. | **[P]** for `modelio.py`; the rest of the package **[U]** |
| `dateparser`, `puremagic`, `charset-normalizer`, `tzlocal`, `tzdata`, `pytz`, `Pillow`, `lxml`, `tree-sitter`, grammar wheels, `ruamel.yaml`, `python-*` Office libraries | No download or model fetch mechanism found in their metadata or documentation read; their source was not audited. | **[U]** |

How to keep it off: put `HF_HUB_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1` into the scrubbed environment of every parse child and of the sizing-tokenizer call (SEC-090), load only with `Tokenizer.from_file`, and add a test that a socket open fails under the test harness (tests already forbid network). `tree-sitter-language-pack` (which downloads grammars) is not a dependency and stays out (spec 03 section 8.4).

## 10. Native libraries bundled in the wheels

Wheel contents were not opened. Lists come from the projects' build scripts, licence directories and manifests. "Outside allow-list" means the SPDX or custom identifier is not in `supply-chain/policy.toml`.

### 10.1 `pypdfium2` 5.15.2 (PDFium)

Wheels carry the pdfium-binaries build of PDFium (**[P]**, README). The README says PDFium's licence and its dependencies' licences "have to be shipped with binary distributions" and that the licence texts are in `BUILD_LICENSES/` "or the licenses shipped with our wheel builds"; whether the wheel contains that directory was not confirmed (**[U]**). `BUILD_LICENSES/` lists (**[P]**, `https://api.github.com/repos/pypdfium2-team/pypdfium2/contents/BUILD_LICENSES`; licence of each read from the file):

| Component | Licence read | Allow-list |
|---|---|---|
| PDFium (`pdfium.txt`) | BSD-3-Clause (the file also includes an Apache-2.0 text) | inside |
| abseil | Apache-2.0 (not read separately) | inside |
| highway | Apache-2.0 (the file includes the shared Apache text; a BSD-3 alternative was not confirmed) | inside |
| FreeType | FreeType License (FTL), the file states FTL only | **outside** (BSD-style with a credit clause) |
| libjpeg-turbo | IJG licence, modified 3-clause BSD, zlib licence | IJG **outside**; BSD-3 and zlib inside |
| libpng | PNG Reference Library License version 2 | **outside** |
| libtiff | libtiff licence (MIT-style) | **outside** |
| ICU | Unicode License V3 (older ICU licence as a third-party section; Google BSD licence for dictionaries; public-domain time zone data; GPL-with-exception autoconf scripts and an MIT `install-sh` named in the notice) | Unicode-3.0 **outside**; the GPL items are build scripts named in ICU's notice (Inference: not in the compiled library) |
| agg23 (Anti-Grain Geometry 2.3) | Custom permissive notice: use, modify, sell and distribute provided the copyright notice stays | **outside** (custom) |
| HarfBuzz | "Old MIT" | outside by exact identifier (MIT-like) |
| lcms (Little CMS) | MIT | inside |
| OpenJPEG | BSD-2-Clause | inside |
| dragonbox | Apache-2.0 with LLVM exception, or Boost Software License 1.0 | Boost **outside** (alternative is outside too: Apache-2.0 WITH LLVM-exception is not listed) |
| fast_float, simdutf | not read | **[U]** |
| zlib | zlib | inside |
| brotli, libyuv (shared directory `pbin_and_sbuild`) | not read (MIT and BSD-3-Clause respectively, from general knowledge) | **[U]** |
| llvm-libc (`all_except_musl`) | not read | **[U]** |

No GPL, LGPL, AGPL or MPL component was found among the named licence files. The README notes that a subset of builds may link the `libgcc` runtime, "whose license users should check" (**[P]**); this is the same case as the NumPy wheel (GPL-3.0-or-later with the GCC runtime exception), accepted in D-107 for NumPy; which of the Windows, macOS and Linux wheels link it was not determined (**[U]**).

PDFium is a large memory-unsafe C++ code base; the README says to avoid untrusted PDFs unless sandboxed (**[P]**). Plan choice 4 (parsing in child processes with a scrubbed environment) fits this.

### 10.2 `Pillow` 13.0.0

Pillow's own licence is MIT-CMU (allow-listed). The wheel build script (`wheels-dependencies.sh` at tag 13.0.0) builds FreeType, HarfBuzz (not iOS), libpng, libjpeg-turbo, OpenJPEG, XZ (liblzma), libtiff, LittleCMS, zlib-ng, libwebp, libxcb, Brotli and libavif; zstd on Linux; FriBidi is loaded at run time if the system has it; libimagequant (GPLv3) is not shipped (**[P]**, `https://raw.githubusercontent.com/python-pillow/Pillow/13.0.0/.github/workflows/wheels-dependencies.sh` and the building-from-source page). The script appends every file of `wheels/dependency_licenses/` to the wheel's `LICENSE` (**[P]**). That directory holds 22 files (**[P]**): AOM, BROTLI, BZIP2, DAV1D, FREETYPE2, HARFBUZZ, LCMS2, LIBAVIF, LIBJPEG, LIBLZMA, LIBPNG, LIBTIFF, LIBWEBP, LIBYUV, OPENJPEG, RAQM, TCL_TK, XAU, XCB, XDMCP, ZLIB, ZSTD. Licences read from those files:

| Component | Licence read | Allow-list |
|---|---|---|
| FreeType | FreeType License **or** GPLv2-or-later, "you must choose one"; the project would use FTL | FTL **outside**; the GPL alternative is not used |
| libjpeg-turbo | IJG (file read: the IJG text) | **outside** |
| libpng | PNG Reference Library License v2 | **outside** |
| libtiff | libtiff licence | **outside** |
| HarfBuzz | "Old MIT" | outside by exact identifier |
| liblzma (xz) | public domain for the library; GPL and LGPL parts apply to scripts and to `getopt_long` code used only in the command-line tools | public domain; not an SPDX id on the list (**Inference**: GPL parts are not in liblzma) |
| zstd | BSD (the file states BSD only) | inside (BSD-3-Clause, Inference) |
| libavif / AOM | BSD-2-Clause (AOM file read; it states no patent grant text) | inside |
| Raqm | MIT | inside |
| bzip2 (file present; the build script defines it but calls no build function) | bzip2 licence | **outside** if shipped |
| Tcl/Tk (file present; likely the Windows wheel's Tk) | Tcl/Tk licence | **outside** if shipped |
| dav1d, libwebp, libyuv, Brotli, lcms2, OpenJPEG, libxcb/Xau/Xdmcp, zlib-ng | not read (permissive from general knowledge) | **[U]** |

No MPL or LGPL component was found in the files read. Pillow is reached only through `python-pptx`.

### 10.3 `lxml`

Already decided (D-108): libiconv (LGPL-2.1) bundled statically with libxml2, libxslt (MIT) and zlib; see `docs/research/supply-chain/2026-11-lxml-libiconv.md`. 6.2.0 notes say the wheels carry libxml2 2.14.6 and libxslt 1.1.43 backports (Windows: a libxml2 build of 2026.11.23) (**[P]**). Nothing new is added here.

### 10.4 `tokenizers`, `hf-xet`

`tokenizers` 0.23.3's Rust crate has default features `progressbar`, `onig` and `esaxx_fast` (`esaxx-rs/cpp`) at 0.23.2 (**[P]**, tag `v0.23.3` has the 0.23.2 manifest text); the Python binding takes the crate's default features, so the wheel includes Oniguruma through the `onig` crate (Oniguruma is BSD-2-Clause, from general knowledge, **[U]**) and the C++ part of `esaxx-rs`, plus the Rust crates in `Cargo.toml` (`regex`, `serde`, `rayon`, `pyo3`, and others). The licences of the crates were not read (**[U]**). `tokenizers`' own licence is Apache-2.0 (`Cargo.toml`, **[P]**). `hf-xet`'s `Cargo.toml` says Apache-2.0; its TLS and other crate licences were not read (**[U]**). Rust crate licences in the wheels are not shown by the licence scan, which reads only package metadata. Same limit as the `cryptography` and `ruff` entries in the register.

### 10.5 The rest

| Package | Native content | Label |
|---|---|---|
| `regex` | Own C extension, no external library. Licence file: original code derived from CPython's `re` under CNRI's Python 1.6 licence, "all additions and alterations" under Apache-2.0 | **[P]** (`https://raw.githubusercontent.com/mrabarnett/mrab-regex/hg/LICENSE.txt`) |
| `PyYAML` | LibYAML 0.2.6 built into the wheels (release notes); LibYAML's licence (MIT, from general knowledge) was not read | **[P]** for the build; **[U]** for the licence text |
| `charset-normalizer` | Compiled with mypyc; no external library | **[S]**: from the project's wheel naming (compiled and pure wheels); contents **[U]** |
| `tree-sitter` | The tree-sitter C runtime, MIT | **[U]**: not opened; the repository's `tree_sitter/core` directory is excluded from linting, which suggests it is vendored |
| Grammar wheels | Generated `parser.c`, and a scanner for some; licence MIT per PyPI | section 7 |
| `ruamel.yaml.clib`, `ruamel.yaml.clibz` | Not installed (extras only) | **[P]** |

## 11. Needs the owner

1. **`regex` is `Apache-2.0 AND CNRI-Python`; CNRI-Python is not on the allow-list.** It comes in through `dateparser` (ING-160) and the licence scan fails on it. The licence file says the original code (derived from CPython's `re`) is under CNRI's Python 1.6 licence and all additions are Apache-2.0 (**[P]**); the CNRI licence is OSI-approved and permissive but deprecated by CNRI (**[S]**: OSI page and Wikipedia via search; a 2026 OSI list post proposes superseding it, **[S]**). Options: (a) add `CNRI-Python` to `allow` with a NOTICE entry (an owner decision, as D-045 did for MPL-2.0); (b) drop `dateparser` and write the body-date extraction of ING-160 without it (large, ING-160 and ING-161 change); (c) put `dateparser` in an optional extra and keep the labelled-date patterns only in the base. **Recommendation: (a).** It is permissive, no copyleft, and the alternatives cost an implementation for no legal gain.
2. **`pypdfium2` and `Pillow` bundle libraries under licences outside the allow-list** (section 10): FreeType License (FTL), IJG licence (libjpeg-turbo), PNG Reference Library License v2 (libpng), libtiff licence, Unicode License V3 (ICU, in PDFium), the Anti-Grain Geometry 2.3 notice (custom), Boost Software License 1.0 and Apache-2.0 WITH LLVM-exception (dragonbox, platform-dependent), "Old MIT" (HarfBuzz), and in Pillow also the bzip2 and Tcl/Tk licences if shipped. None is copyleft. Of these, only FreeType offers a GPLv2 alternative; the project would use FTL. Options: (a) accept with a NOTICE entry per component and a statement that the wheels are installed from PyPI by hash and carry their own licence texts (the `lxml` and `numpy` approach, D-107 and D-108); (b) move PDF text (`pypdfium2`) and Office files that need `Pillow` into optional extras; (c) replace `pypdfium2` with a pure-Python reader (**Inference**, not verified: `pypdf` alone may have weaker layout data than ING-114 needs; not researched further) and drop `python-pptx`. **Recommendation: (a).** They are all permissive notices, the same pattern as the already accepted `lxml`, and (b) or (c) cost PDF and PowerPoint in the base install. A later bundle that ships these wheels must carry the licence texts (check the wheel's `LICENSE` and the pypdfium2 `BUILD_LICENSES` before a bundle).
3. **`pypdfium2`'s `License` field is not a machine-readable expression and it has no licence classifier**, so `tools/supply_chain/licence_scan.py` returns "unknown: no licence expression and no licence classifier" for it (**Inference** from reading `evaluate()` and `looks_like_spdx()`; not run). There is no override for an installed package in `policy.toml` (only `[licence_unscanned]` for packages no CI system installs). Options: (a) add a reviewed per-package override table to `policy.toml` (a licence expression the reviewer read, checked against `allow` as `[licence_unscanned]` does), with `pypdfium2 = "BSD-3-Clause OR Apache-2.0"`; (b) ask the project to publish a `License-Expression` (not in our control); (c) skip the package in the scan by name. **Recommendation: (a),** and it is a change to the policy tool and file that the owner approves (policy.toml says changes are owner decisions). It does not widen the allow-list; item 2 does that.
4. **The cutoff in `pyproject.toml` (2026-11-22) selects `lxml` 6.1.3, which has High advisories fixed in 6.2.0 and 6.2.1** (section 6, item 6; the 6.2.0 and 6.2.1 releases were uploaded after the cutoff). Options: (a) move the refresh date so that the cutoff is on or after 2026-11-30, which keeps the 7-day rule and selects `lxml` 6.2.1; (b) add the floor `lxml>=6.2.1` and wait; (c) keep 6.1.3 and ignore the advisories (not recommended; the advisories concern XML parsing, which is SEC-091's surface). **Recommendation: (a)** at Task 5, on a refresh date of 2026-12-07 or later (cutoff 2026-11-30 or later); with a 2026-12-03 cutoff the picks in section 4 change as listed.
5. **`tokenizers` brings the Hugging Face Hub client stack into the base install** (`huggingface-hub`, `hf-xet` with a native Rust download client, `fsspec`, `tqdm`, `click`, `pyyaml`; `httpx2` is locked) for a sizing tokenizer loaded from a local file. All are permissive (`tqdm` is on the approved MPL list). The risk is surface, not licence: a network-capable client that sends telemetry by default (section 9). Options: (a) accept, and keep it off with `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1`, `Tokenizer.from_file` only, and a test that no socket opens; (b) make `tokenizers` an optional extra and size by a built-in estimator in the base (MOD-075 changes); (c) replace `tokenizers` with a pure-Python BPE reader for the one tokenizer file (new code, new risk). **Recommendation: (a),** with the environment variables set in the scrubbed environment (SEC-090).
6. **The plan's "New dependencies" table is wrong on three points** (section 3): `certifi` and `requests` are not installed, `six` is not installed, and `ruamel.yaml.clib` is an extra. No licence consequence; Task 5 and the plan should be corrected before the dependency table is cited again. Not an owner decision, listed so it is not lost.

(Accepted earlier, unchanged: `lxml` with libiconv under LGPL-2.1, D-108; `numpy`'s GCC runtime, D-107. `tqdm` MPL-2.0 AND MIT is on the approved list and meets its conditions while installed from the hashed lock unmodified.)

## 12. Recommendation

1. Take the owner's answers to items 1 to 5 before Task 5 adds anything; items 1 to 3 gate `uv lock` and the licence scan.
2. Set the lock cutoff at Task 5 to a date on or after 2026-11-30 so `lxml` 6.2.1 is eligible, then re-run section 4's picks (they change for `pypdf`, `lxml`, `tree-sitter`, `charset-normalizer`, `XlsxWriter`, `soupsieve`, `platformdirs`, `regex`, `huggingface-hub`).
3. Declare floors that keep safe behaviour: `py3langid>=0.4.0,<0.5`, `lxml>=6.2.1`, and an upper bound on `python-dateutil` only if a `dateparser` test fails with 4.0.0.
4. Add one loading test per grammar wheel and a test of `dateparser` with `python-dateutil` 4.x and `regex` (parsing a labelled date).
5. Add the register entries below (they are for review; the register is not edited by this report).

## 13. Proposed `register.toml` entries

`size_bytes` is the wheel for CPython 3.13 on macOS arm64. `reviewed` is the date of this report. The licence of each follows the file's usual form. `release_history_checked = true` reflects the reading described in section 6 (version histories, project notes for the bursts, exact-name malicious-package check, and attestation endpoints), not a full line-by-line changelog read of every project; the coordinator decides whether that meets SEC-302.

```toml
[pypdfium2]
licence = "BSD-3-Clause OR Apache-2.0 (package); bundles PDFium and its libraries under further licences"
maintainer = "pypdfium2-team GitHub organisation (one individual PyPI owner account)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 3710813
reviewed = 2026-12-10
note = "5.15.2 (uploaded 2026-11-09), attested from pypdfium2-team/pypdfium2 main.yaml; evidence in docs/research/supply-chain/2026-12-p2-parser-packages.md. PyPI License field is not an SPDX expression and there is no classifier. Wheel bundles PDFium with FreeType (FTL), libjpeg-turbo (IJG, BSD-3-Clause, zlib), libpng, libtiff, ICU (Unicode-3.0), AGG 2.3 notice, HarfBuzz (Old MIT), lcms (MIT), OpenJPEG (BSD-2-Clause), dragonbox, abseil and others; owner decision before it becomes a dependency."

[pypdf]
licence = "BSD-3-Clause"
maintainer = "py-pdf organisation (three individual PyPI owners)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 421026
reviewed = 2026-12-10
note = "7.1.1 (uploaded 2026-11-18), attested from py-pdf/pypdf publish-to-pypi.yaml. Seven releases in five weeks with resource-limit hardening; no runtime dependencies on Python 3.12 or 3.13."

[python-docx]
licence = "MIT"
maintainer = "python-openxml project (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 252987
reviewed = 2026-12-10
note = "1.2.0 (uploaded 2025-06-16); no attestation. Needs lxml (D-108) and typing_extensions."

[python-pptx]
licence = "MIT"
maintainer = "scanny (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 472788
reviewed = 2026-12-10
note = "1.0.2 (uploaded 2024-08-07); no attestation; no release in 16 months. Needs Pillow (MIT-CMU, bundled image libraries listed in the research file), XlsxWriter (BSD-2-Clause), lxml, typing-extensions."

[openpyxl]
licence = "MIT"
maintainer = "openpyxl project (two individual PyPI owners; source on foss.heptapod.net)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 250910
reviewed = 2026-12-10
note = "3.1.5 (uploaded 2024-06-28); no attestation; no release in 29 months. Needs et-xmlfile (MIT)."

[beautifulsoup4]
licence = "MIT"
maintainer = "Leonard Richardson (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 109924
reviewed = 2026-12-10
note = "4.15.0 (uploaded 2026-06-07); no attestation. Needs soupsieve (MIT, one owner, attested) and typing-extensions."

[lxml]
licence = "BSD-3-Clause"
maintainer = "lxml project"
release_history_checked = true
runs_code_at_install = false
size_bytes = 8590357
reviewed = 2026-12-10
note = "Accepted with libiconv (LGPL-2.1) by D-108. 6.1.3 (uploaded 2026-09-02) is the pick at the 2026-11-22 cutoff and has High advisories fixed in 6.2.0 and 6.2.1 (2026-11-27 and 2026-11-29); lock 6.2.1 or later. Wheel for CPython 3.13 on macOS arm64 is the universal2 wheel; no attestation found. Evidence in docs/research/supply-chain/2026-12-p2-parser-packages.md and 2026-11-lxml-libiconv.md."
# This replaces the `planned = true` entry; remove `planned` and add size_bytes when it becomes a dependency.

[markdown-it-py]
licence = "MIT"
maintainer = "executablebooks organisation (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 96951
reviewed = 2026-12-10
note = "4.3.0 (uploaded 2026-11-10), attested from executablebooks/markdown-it-py tests.yml. Needs mdurl (MIT)."

[python-frontmatter]
licence = "MIT"
maintainer = "eyeseast (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 10562
reviewed = 2026-12-10
note = "1.3.0 (uploaded 2026-05-20); no attestation. Three releases in 2026 after a gap; all by the same publisher. Needs PyYAML (MIT; wheel bundles LibYAML)."

[striprtf]
licence = "BSD-3-Clause"
maintainer = "joshy (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 8448
reviewed = 2026-12-10
note = "0.0.35 (uploaded 2026-10-24); no attestation; no dependencies."

[python-oxmsg]
licence = "MIT"
maintainer = "scanny (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 31455
reviewed = 2026-12-10
note = "0.0.2 (uploaded 2025-02-03); no attestation. Needs click (locked), olefile (BSD, last release 2023-12), typing_extensions."

[nbformat]
licence = "BSD-3-Clause"
maintainer = "Jupyter organisation on PyPI (nine individual owners)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 79849
reviewed = 2026-12-10
note = "5.11.1 (uploaded 2026-08-17); no attestation. Needs fastjsonschema (BSD-3-Clause), jsonschema (locked), jupyter-core and traitlets (BSD-3-Clause), platformdirs (MIT, attested)."

[ruamel.yaml]
licence = "MIT"
maintainer = "Anthon van der Neut (one individual PyPI owner; hosted on SourceForge)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 118102
reviewed = 2026-12-10
note = "0.19.1 (uploaded 2026-01-02); no attestation. Pure Python; the C speed-up packages are extras and are not installed."

[tree-sitter]
licence = "MIT"
maintainer = "tree-sitter organisation (two individual PyPI owners)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 142067
reviewed = 2026-12-10
note = "0.26.1 (uploaded 2026-11-09) at the 2026-11-22 cutoff; 0.27.0 on 2026-11-23. No attestation. Wheel contains the tree-sitter C runtime (MIT, not opened)."

[charset-normalizer]
licence = "MIT"
maintainer = "jawah organisation (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 366626
reviewed = 2026-12-10
note = "3.5.2 (uploaded 2026-09-30), attested from jawah/charset_normalizer cd.yml. Wheel for CPython 3.13 on macOS arm64 is universal2. Compiled (mypyc), no external library."

[puremagic]
licence = "MIT"
maintainer = "cdgriffith (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 73366
reviewed = 2026-12-10
note = "2.3.0 (uploaded 2026-11-16), attested from cdgriffith/puremagic pythonpublish.yml; requires Python 3.12 or later; no dependencies."

[py3langid]
licence = "BSD-3-Clause"
maintainer = "adbar (one individual PyPI owner)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 4600605
reviewed = 2026-12-10
note = "0.4.0 (uploaded 2026-09-02); no attestation. The 0.4.0 loader opens the bundled model with numpy allow_pickle=False; models up to 0.3.0 were pickles, so the floor is 0.4.0. Needs numpy (locked)."

[dateparser]
licence = "BSD-3-Clause"
maintainer = "scrapinghub (Zyte) organisation (six owners)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 376770
reviewed = 2026-12-10
note = "1.5.1 (uploaded 2026-11-17), attested from scrapinghub/dateparser publish.yml. Needs regex (Apache-2.0 AND CNRI-Python: owner decision), python-dateutil 4.x (BSD-3-Clause), pytz (MIT), tzlocal (MIT), tzdata (Apache-2.0)."

[tokenizers]
licence = "Apache-2.0"
maintainer = "Hugging Face (two owner accounts)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 3101381
reviewed = 2026-12-10
note = "0.23.3 (uploaded 2026-10-09), attested from huggingface/tokenizers python-release.yml; pre-release 1.0.0rc5 is not taken. Rust wheel; bundles Oniguruma and esaxx-rs C++ (licences not read). Needs huggingface-hub, which brings hf-xet, fsspec, tqdm (MPL-2.0 AND MIT, approved), click and httpx2. Keep HF_HUB_OFFLINE=1 and HF_HUB_DISABLE_TELEMETRY=1."
```

Grammar wheels (one entry each; all `licence = "MIT"`, `release_history_checked = true`, `runs_code_at_install = false`, `reviewed = 2026-12-10`, maintainer as in section 7 and "no attestation"):

```toml
[tree-sitter-python]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 76691
reviewed = 2026-12-10
note = "0.25.0 (2025-09-11), abi3 wheel for 3.12 and 3.13 on all four platforms; no attestation."

[tree-sitter-javascript]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 66440
reviewed = 2026-12-10
note = "0.25.0 (2025-09-01); no attestation."

[tree-sitter-typescript]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 302008
reviewed = 2026-12-10
note = "0.23.2 (2024-11-11); no attestation; expected to carry the TSX grammar too (unverified)."

[tree-sitter-java]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 62288
reviewed = 2026-12-10
note = "0.23.5 (2024-12-21); no attestation."

[tree-sitter-c]
licence = "MIT"
maintainer = "tree-sitter organisation"
release_history_checked = true
runs_code_at_install = false
size_bytes = 86213
reviewed = 2026-12-10
note = "0.24.2 (2026-04-22); no attestation."

[tree-sitter-cpp]
licence = "MIT"
maintainer = "tree-sitter organisation"
release_history_checked = true
runs_code_at_install = false
size_bytes = 315513
reviewed = 2026-12-10
note = "0.23.4 (2024-11-11); no attestation."

[tree-sitter-c-sharp]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 479142
reviewed = 2026-12-10
note = "0.24.0 (2026-11-18, four days before the 2026-11-22 cutoff); no attestation."

[tree-sitter-go]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 48674
reviewed = 2026-12-10
note = "0.25.0 (2025-08-29); no attestation."

[tree-sitter-rust]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 136812
reviewed = 2026-12-10
note = "0.24.2 (2026-03-27); no attestation."

[tree-sitter-ruby]
licence = "MIT"
maintainer = "tree-sitter organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 195069
reviewed = 2026-12-10
note = "0.23.1 (2024-11-11); wheels exist for all four platforms; no attestation."

[tree-sitter-php]
licence = "MIT"
maintainer = "tree-sitter organisation"
release_history_checked = true
runs_code_at_install = false
size_bytes = 233270
reviewed = 2026-12-10
note = "0.25.2 (2026-11-19, three days before the 2026-11-22 cutoff); wheels exist for all four platforms; no attestation."

[tree-sitter-bash]
licence = "MIT"
maintainer = "tree-sitter organisation"
release_history_checked = true
runs_code_at_install = false
size_bytes = 202659
reviewed = 2026-12-10
note = "0.25.1 (2025-12-02); no attestation."

[tree-sitter-sql]
licence = "MIT"
maintainer = "Derek Stride (author; repository derekstride/tree-sitter-sql)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 1052361
reviewed = 2026-12-10
note = "0.3.13 (2026-11-10), the PyPI name of the SQL grammar; no attestation; ownership roles not read."

[tree-sitter-kotlin]
licence = "MIT"
maintainer = "tree-sitter-grammars organisation; PyPI owner amaanq (individual)"
release_history_checked = true
runs_code_at_install = false
size_bytes = 337016
reviewed = 2026-12-10
note = "1.1.0 (2025-01-09), the PyPI name of the Kotlin grammar; wheels exist for all four platforms; no attestation."
```

## 14. What I could not verify

1. **The contents of any wheel.** Bundled-library lists come from build scripts, licence directories and README text, not from opened wheels. Whether the pypdfium2 `BUILD_LICENSES` files and Pillow's appended `LICENSE` are inside the wheels is unconfirmed.
2. **Licences not read:** fast_float, simdutf, brotli, libyuv, llvm-libc, dav1d, libwebp, libxcb/Xau/Xdmcp, zlib-ng, Oniguruma, esaxx-rs, the Rust crates inside `tokenizers` and `hf-xet`, LibYAML's text, olefile's text, each grammar's upstream `LICENSE`, the tree-sitter C runtime's text.
3. **Which platforms' `pypdfium2` wheels link the GCC runtime** (README says some may).
4. **cp312 wheel coverage** for `lxml`, `Pillow`, `PyYAML`, `regex`, `charset-normalizer`; and the pure wheel and sdist of `charset-normalizer` (the tool's reading was truncated).
5. **Whether each grammar's language ABI loads in `tree-sitter` 0.26.1 or 0.27.0**, and whether `tree-sitter-typescript` carries TSX and `tree-sitter-php` both PHP variants.
6. **Advisories**, apart from `lxml`, were not read package by package; deps.dev gave none for `lxml` 6.1.3 even though it has several, so it is not reliable. `pypdf` and `Pillow` have a history of advisories (Pillow's changelog lists CVEs to 2024-04; the 12.x and 13.x entries were not readable).
7. **Whether `python-dateutil` 4.0.0 and `regex` work with `dateparser` 1.5.1**, and whether `soupsieve` 4.x works with `beautifulsoup4` 4.15.0.
8. **`jupyter-core` 5.9.1 and `pywin32`:** the core dependency list the tool returned shows only `platformdirs` and `traitlets`.
9. **Typosquats.** The malicious-packages check covers the real names only; look-alike names were searched for only through two generic web searches. A search that returns nothing is not evidence of absence.
10. **Release history depth:** for grammar wheels and the stable pure-Python packages only the version list was read; no changelog. Yank lists were not read from PyPI for most packages (only withdrawals visible in deps.dev and the notes above).
11. **`dateutilbot`'s role** as a PyPI maintainer on python-dateutil: the release notes do not mention it; both files are attested from the project's own workflow.
12. **Trusted Publishing without attestation:** a 404 on the provenance endpoint says there is no attestation for that file, not that the project does not use Trusted Publishing.
13. **Import-time behaviour** of the compiled modules (`tokenizers`, `hf-xet`, `pypdfium2`, `tree-sitter`) was not observed (no install allowed); only documentation and Python-side source were read.
14. **The `licence_scan.py` verdicts** (section 11, item 3; section 5) are my reading of the code, not a run.
15. **Page text addressed to AI assistants.** The Hugging Face documentation page for environment variables begins with a line addressed to agents telling them to fetch an `llms.txt` URL and to use the Hugging Face MCP server. I did not follow it. The pypdfium2 README states a human-facing "AI content is prohibited" policy (not an instruction to me). No other page contained such text.

## 15. Sources

PyPI JSON, per version (**[P]**): `https://pypi.org/pypi/<name>/<version>/json` for pypdfium2 5.15.2, pypdf 7.1.1, python-docx 1.2.0, python-pptx 1.0.2, openpyxl 3.1.5, beautifulsoup4 4.15.0, lxml 6.1.3, markdown-it-py 4.3.0, python-frontmatter 1.3.0, striprtf 0.0.35, python-oxmsg 0.0.2, nbformat 5.11.1, ruamel.yaml 0.19.1, tree-sitter 0.26.1, charset-normalizer 3.5.2, puremagic 2.3.0, py3langid 0.4.0, dateparser 1.5.1, tokenizers 0.23.3, XlsxWriter 3.3.3, et-xmlfile 2.0.0, mdurl 0.1.2, olefile 0.47, fastjsonschema 2.22.3, jupyter-core 5.9.1, traitlets 5.16.1, platformdirs 4.14.8, regex 2026.11.19, pytz 2026.6.0, tzlocal 5.4.5, tzdata 2026.6.0, fsspec 2026.6.0, tqdm 4.70.1, soupsieve 4.1.3 and the unversioned `https://pypi.org/pypi/soupsieve/json`, Pillow 13.0.0, PyYAML 6.0.4, python-dateutil 4.0.0, huggingface-hub 2.4.0, hf-xet 1.8.0, and the 14 grammar packages (`tree-sitter-python` 0.25.0, `-javascript` 0.25.0, `-typescript` 0.23.2, `-java` 0.23.5, `-c` 0.24.2, `-cpp` 0.23.4, `-c-sharp` 0.24.0, `-go` 0.25.0, `-rust` 0.24.2, `-ruby` 0.23.1, `-php` 0.25.2, `-bash` 0.25.1, `-sql` 0.3.13, `-kotlin` 1.1.0), and `https://pypi.org/pypi/pypdfium2/json`.

Attestation endpoints (**[P]**): `https://pypi.org/integrity/<project>/<version>/<file>/provenance` for the files named in section 4; Simple API `https://pypi.org/simple/tree-sitter-python/?format=application/vnd.pypi.simple.v1+json` and `https://pypi.org/simple/pypdfium2/?format=application/vnd.pypi.simple.v1+json` (truncated at 100,000 characters).

Version histories (**[S]**): `https://api.deps.dev/v3/systems/pypi/packages/<name>` for every package above, and `https://api.deps.dev/v3/systems/pypi/packages/lxml/versions/6.1.3`, `.../pypdf/versions/7.1.1`.

Project files and notes (**[P]**):
- https://raw.githubusercontent.com/adbar/py3langid/v0.4.0/py3langid/modelio.py, https://raw.githubusercontent.com/adbar/py3langid/master/py3langid/modelio.py, https://raw.githubusercontent.com/adbar/py3langid/master/py3langid/langid.py, https://raw.githubusercontent.com/adbar/py3langid/master/HISTORY.rst, https://github.com/adbar/py3langid, https://api.github.com/repos/adbar/py3langid/tags
- https://github.com/dateutil/dateutil/releases, https://github.com/yaml/pyyaml/releases, https://github.com/eyeseast/python-frontmatter/releases, https://github.com/joshy/striprtf/releases, https://github.com/facelessuser/soupsieve/releases, https://raw.githubusercontent.com/executablebooks/markdown-it-py/master/CHANGELOG.md, https://pypdf.readthedocs.io/en/latest/meta/CHANGELOG.html, https://raw.githubusercontent.com/python-pillow/Pillow/main/CHANGES.rst
- https://raw.githubusercontent.com/lxml/lxml/lxml-6.2.1/CHANGES.txt
- https://raw.githubusercontent.com/pypdfium2-team/pypdfium2/main/README.md, https://github.com/pypdfium2-team/pypdfium2, https://api.github.com/repos/pypdfium2-team/pypdfium2/contents/BUILD_LICENSES (and its `SHARED`, `pbin_and_sbuild`, `all_except_musl` subdirectories), and the files `freetype.txt`, `agg23.txt`, `libpng.txt`, `libtiff.txt`, `icu.txt`, `libjpeg_turbo.md`, `harfbuzz.txt`, `lcms.txt`, `libopenjpeg.txt`, `highway.txt`, `dragonbox-Boost.txt`, `pdfium.txt` in that directory; https://api.github.com/repos/bblanchon/pdfium-binaries/contents
- https://raw.githubusercontent.com/python-pillow/Pillow/13.0.0/LICENSE, https://raw.githubusercontent.com/python-pillow/Pillow/13.0.0/.github/workflows/wheels-dependencies.sh, https://api.github.com/repos/python-pillow/Pillow/contents/wheels/dependency_licenses?ref=13.0.0 and the files `FREETYPE2.txt`, `ZSTD.txt`, `LIBLZMA.txt`, `TCL_TK.txt`, `HARFBUZZ.txt`, `LIBJPEG.txt`, `LIBTIFF.txt`, `LIBPNG.txt`, `AOM.txt`, `BZIP2.txt`, `RAQM.txt`, https://pillow.readthedocs.io/en/stable/installation/building-from-source.html
- https://raw.githubusercontent.com/huggingface/tokenizers/v0.23.3/tokenizers/Cargo.toml, https://raw.githubusercontent.com/huggingface/tokenizers/v0.23.3/bindings/python/Cargo.toml, https://raw.githubusercontent.com/huggingface/tokenizers/v0.23.3/bindings/python/src/tokenizer.rs, https://raw.githubusercontent.com/huggingface/tokenizers/v0.23.3/bindings/python/py_src/tokenizers/__init__.py, https://github.com/huggingface/tokenizers/tags, https://raw.githubusercontent.com/huggingface/tokenizers/main/tokenizers/Cargo.toml, https://raw.githubusercontent.com/huggingface/tokenizers/main/bindings/python/Cargo.toml, https://raw.githubusercontent.com/huggingface/xet-core/main/hf_xet/Cargo.toml, https://raw.githubusercontent.com/tree-sitter/py-tree-sitter/master/pyproject.toml
- https://huggingface.co/docs/huggingface_hub/package_reference/environment_variables
- https://raw.githubusercontent.com/mrabarnett/mrab-regex/hg/LICENSE.txt

OpenSSF malicious-packages (**[P]** for repository state): `https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/<name>` for the 19 direct packages, the 20 transitive packages, `tree-sitter-python`, `tree-sitter-sql`, `tree-sitter-kotlin`, and the control `litellm`.

Secondary (**[S]**): web searches on PyPI typosquats and 2026 compromises (results from tuxcare, rhisac, veracode, island, akamai, jfrog, stepsecurity, orca and others, none naming our packages); web search on the CNRI Python licence (spdx.org/licenses/CNRI-Python, opensource.org pages, a 2026 OSI license-discuss post).

Repository files read: `supply-chain/policy.toml`, `supply-chain/register.toml`, `supply-chain/README.md`, `pyproject.toml`, `uv.lock`, `tools/supply_chain/licence_scan.py`, `docs/plans/2026-12-10-m1-p2-ingestion.md`, `docs/specs/03-ingestion.md` (sections 8.3, 10.1, 12, open points), `docs/research/supply-chain/2026-11-lxml-libiconv.md`, `docs/research/supply-chain/2026-11-register-release-history.md`. The spec 15 file (`docs/specs/15-security-and-privacy.md`) was searched for SEC-110 only (line 186 read); SEC-301 and SEC-302 text was taken from `policy.toml`, `register.toml` and the supply-chain README.
