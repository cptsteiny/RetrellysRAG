# M1 P2 review unit U2: the parser dependencies (Task 5)

Reviewer: `code-reviewer`. Commit under review: d3bb3a5 (plan
`docs/plans/2026-12-10-m1-p2-ingestion.md`, Task 5; report `docs/plans/reports/m1-p2-task-05.md`).
Standard: SEC-300 to SEC-304, ING-121, ING-122, PLG-162, PLG-168; D-045, D-107, D-108, D-115 to
D-118, D-112.

Counts: 0 blocker, 3 major, 4 minor (3 of them unverified).

## U2-F1: D-118's exclusion does not reach the standalone install of PLG-162

| Field | Content |
|---|---|
| ID | U2-F1 |
| Severity | major (touches a decision: goes to the owner) |
| Status | confirmed (exact reasoning from the installed metadata) |
| Requirement | D-118 ("`hf-xet` is never installed"), SEC-301, PLG-162 (M1, row `PLG 140-193`) |
| Where | `pyproject.toml:75`, `plugin/runtime/pyproject.toml:19`; `docs/specs/11-plugin-and-cli.md:266` |
| Scenario | A user follows PLG-162: `uv tool install retrellysrag --python 3.13` on Windows x64, macOS arm64 or Linux x64/arm64. `[tool.uv] exclude-dependencies` is a setting of the uv project; it is not in the built wheel's metadata and a tool install does not read it. The wheel requires `tokenizers`, whose metadata requires `huggingface-hub>=0.16.4,<3.0`, whose 2.6.0 metadata reads `Requires-Dist: hf-xet<2.0.0,>=1.8.0; platform_machine == "x86_64" or ... "AMD64" or "arm64" or ... "aarch64"`. Every supported machine meets that marker, so `hf-xet` and its MPL-2.0 crates are installed. |
| Evidence | `Requires-Dist` lines read from the installed `huggingface_hub` and the cached `tokenizers` 0.23.3 `METADATA`. An offline `uv pip compile` could not resolve (no index in the cache), so the resolution itself was not run. `uv tool install --help` lists `--excludes <EXCLUDES>` (a requirements file), which the documented command does not pass. The test `test_hf_xet_overridden_out_of_both_locks__SEC_301` checks only the two locks, which is what D-118 says, but the decision's title and SEC-301 ("is never installed") are broader. |
| Suggested fix | Bring to the owner: either PLG-162 gives the standalone command an exclusion (`--excludes` with a shipped file, or the release documents it), or D-118 and SEC-301 say "never locked" and accept the tool install. |

## U2-F2: a stale runtime lock passes every check

| Field | Content |
|---|---|
| ID | U2-F2 |
| Severity | major |
| Status | confirmed (probe) |
| Requirement | Plan Task 5 step 1 ("the runtime lock holds the same releases and hashes"), PLG-032, PLG-168, SEC-300 |
| Where | `tools/supply_chain/lock_checks.py:496` (`check_runtime_matches_root`), `tools/supply_chain/lock_checks.py:528` (`check_runtime_project`) |
| Scenario | The task's deviation relies on the git-ignored first-party wheel being rebuilt before `uv lock --project plugin/runtime --upgrade-package retrellysrag` (report, section 5). The next change to `[project] dependencies` that skips the rebuild leaves the runtime lock without the new packages. `check_runtime_matches_root` compares only runtime-lock packages against the root lock (one direction) and `check_runtime_project` compares only the runtime pyproject's single pin, so nothing compares the runtime lock's `retrellysrag` dependency list with the root `pyproject.toml`. Plugin users then start a server without a parser package. |
| Evidence | Probe (read-only, in memory): a copy of `plugin/runtime/uv.lock` with `tokenizers`, `huggingface-hub`, `fsspec` and `tree-sitter-kotlin` removed, from the package list and from `retrellysrag`'s dependencies: `check_runtime_matches_root` -> `[]`, `check_runtime_project` -> `[]`, `check_lock` -> `[]`. The Task 5 tests touch the runtime lock only for `lxml`, `py3langid`, `pypdfium2` and `hf-xet`. Today the lock is right: the root dependency names equal `retrellysrag`'s dependencies in the runtime lock (probe: no difference either way). |
| Suggested fix | Add to `lock_checks.py` a check that the first-party package's `dependencies` in the runtime lock equal the root `[project] dependencies` (names, and markers if any), with a test that plants the removal above. |

## U2-F3: the bundled-component test passes with a component removed

| Field | Content |
|---|---|
| ID | U2-F3 |
| Severity | major (D-112: a test that passes with its requirement broken) |
| Status | confirmed (probe in a scratch worktree) |
| Requirement | SEC-301 (register and NOTICE name each bundled component), D-116, D-112 |
| Where | `tests/tools/test_supply_chain.py:1055` (`BUNDLED_COMPONENTS`), `:1090` (`_missing`), `:1103` and `:1105` (the in-test "planted removal") |
| Scenario | `_missing` is a case-folded substring test. (a) `PDFium` is found inside `pypdfium2`, so the register entry of `pypdfium2` may lose `PDFium (BSD-3-Clause)` and the test still passes. (b) `zlib` is found in libjpeg-turbo's `(IJG, BSD-3-Clause, zlib)`, so the `zlib` item may go. (c) The in-test planted removal deletes every occurrence with `re.sub` and then asks `_missing` whether it is gone, which is always true: it tests the helper, not a realistic removal of one list item. (d) The list omits `libXau` and `libXdmcp`, which the Pillow register entry names and Pillow's LICENSE has sections for (see U2-F4). |
| Evidence | Scratch worktree of HEAD, `pytest -n 0 tests/tools/test_supply_chain.py -k bundled_components`: register note edited from `BUILD_LICENSES: PDFium (BSD-3-Clause), abseil` to `BUILD_LICENSES: abseil` (the entry then names PDFium nowhere as a word): 1 passed. Edited `simdutf (MIT), zlib, brotli` to `simdutf (MIT), brotli`: 1 passed. A word-boundary count over all lists found `PDFium` as a word once in the register but five times as a substring. |
| Suggested fix | Match components on word boundaries (`(?<![A-Za-z0-9])name(?![A-Za-z0-9])`) or as list items `name (licence)`; replace the tautological self-check with a planted edit of the real text that removes one item; add `libXau` and `libXdmcp` to Pillow's list. |

## U2-F4: NOTICE leaves out Pillow's libXau and libXdmcp

| Field | Content |
|---|---|
| ID | U2-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | D-116 ("NOTICE names each as a third-party component of a dependency"), SEC-301 |
| Where | `NOTICE:66` to `NOTICE:71` (the Pillow bullet) |
| Scenario | The Pillow 13.0.0 macOS arm64 wheel bundles `PIL/.dylibs/libXau.6.dylib` beside `libxcb`; Pillow's LICENSE has separate `XAU`, `XCB` and `XDMCP` sections. The register entry (`supply-chain/register.toml`, `[pillow]`) names "libxcb, libXau and libXdmcp (X11 licences)"; NOTICE names only "libxcb (X11)". A release bundle built from NOTICE would leave two components out. Lesser, same kind: `pypdfium2`'s BUILD_LICENSES also carries `pbin_musl/musl.txt` (MIT, the musl build) and `pdfium-binaries.txt` (MIT, the build's patches), named in neither file. |
| Evidence | Directory listing of the cached Pillow wheel and its `licenses/LICENSE` section headings; `grep -i "xau\|xdmcp" NOTICE` finds nothing. |
| Suggested fix | Add libXau and libXdmcp to the Pillow bullet (and to the test, U2-F3); name musl (musllinux wheels) and pdfium-binaries in the `pypdfium2` entry and bullet, or record why they are not components. |

## U2-F5: the GCC-runtime statement covers locked wheels nobody read

| Field | Content |
|---|---|
| ID | U2-F5 |
| Severity | minor |
| Status | unverified |
| Requirement | D-116 ("components ... not read ... are read when the dependency is added"), D-117, SEC-301 |
| Where | `NOTICE:62` to `NOTICE:65`; `supply-chain/register.toml`, `[pypdfium2]` note |
| Scenario | The lock holds 22 `pypdfium2` wheels, among them `musllinux_1_2` for i686, armv7l, ppc64le, riscv64 and s390x, and `manylinux` for armv7l, i686, ppc64le, s390x and riscv64. The report read only the x86_64 and aarch64 Linux wheels. NOTICE says the musllinux wheels "(x86_64 and aarch64)" bundle the GCC runtime and that "its manylinux wheels link the system libgcc_s", as if of all of them. The other musllinux wheels very likely bundle the same `libgcc_s` and `libstdc++` (the licence directory is `cibw_musl`, shared by all). None of these platforms is supported, so no supported install is affected. |
| Evidence | Wheel list from `uv.lock`; report section 3 ("not read"). Not settled: reading the zip directory of `musllinux_1_2_i686` needs a download. |
| Suggested fix | Read one more musllinux wheel's member list, or reword NOTICE and the register to "the musllinux wheels (read: x86_64 and aarch64; the others for unsupported platforms not read)". |

## U2-F6: a crate under Unicode-3.0 in `tokenizers` with no decision

| Field | Content |
|---|---|
| ID | U2-F6 |
| Severity | minor |
| Status | unverified |
| Requirement | SEC-301 (a wheel that bundles code under a licence outside the allow-list needs an owner decision), D-116 (which accepted Unicode License V3 for ICU in `pypdfium2` only) |
| Where | `supply-chain/register.toml`, `[tokenizers]` note ("permissive licences only (..., Unicode-3.0)") |
| Scenario | The `tokenizers` 0.23.3 SBOM lists `unicode-ident` 1.0.24 as `(MIT OR Apache-2.0) AND Unicode-3.0` with scope `required`. Unicode-3.0 is not on SEC-301's allow-list; it was owner-decided for ICU, not here. `unicode-ident` is normally a compile-time dependency of `proc-macro2`, in which case it is not in the binary and nothing is needed. (`ryu`, `Apache-2.0 OR BSL-1.0`, passes on its first side; `target-lexicon`, `Apache-2.0 WITH LLVM-exception`, is scope `excluded`.) |
| Evidence | The cached wheel's `sboms/tokenizers-python.cyclonedx.json`. Whether the crate reaches the binary was not checked. |
| Suggested fix | Record in the register that `unicode-ident` is build-time only (from the crate graph), or bring it to the owner as D-116 did for ICU. |

## U2-F7: no uv floor for `exclude-dependencies`

| Field | Content |
|---|---|
| ID | U2-F7 |
| Severity | minor |
| Status | unverified |
| Requirement | PLG-036, PLG-161 (the user's own uv), D-118 |
| Where | `plugin/runtime/pyproject.toml:19`; `plugin/bin/retrellys:74` (`uv run --locked ... --project "$plugin/runtime"`) |
| Scenario | `exclude-dependencies` and the lock's `[manifest] excludes` are uv 0.13 features (report, section 1). The launcher runs whatever uv the user has, and neither `pyproject.toml` sets `[tool.uv] required-version`. With an older uv the outcome is unknown: the start fails with a lock-mismatch error that does not name the cause, or the field is ignored. |
| Evidence | Reasoning only; no older uv was run. |
| Suggested fix | Set `required-version = ">=0.13"` in both `[tool.uv]` tables (the error then names the version), or run the launcher once with the oldest uv the docs allow. |

## Deviations judged

| Deviation | Judgement |
|---|---|
| `exclude-dependencies` in place of `override-dependencies` (D-118 corrected in place, CH-067) | Sound: the report shows the override left `hf-xet` with its hashes in both locks. Neither lock holds `hf-xet`; both record `excludes = ["hf-xet"]`. The in-place edit of D-118 uses the error-correction allowance for records (`docs/README.md`, conventions); CLAUDE.md rule 1 reads "never edit an existing entry", so the coordinator should make sure the owner has seen the corrected entry. See U2-F1 for what the mechanism does not reach. |
| `uv lock` without `--upgrade` | Acceptable: no unreviewed upgrade of existing packages, and `packaging` 26.3 to 26.4 alone (uploaded 2026-11-23). The README's step 2 still says `--upgrade` and nothing records that this refresh was partial; worth one line in the README or the CH row. |
| Runtime `pyproject.toml` gets only cutoff and exclusion | Consistent with `check_runtime_project`, which allows only the first-party pin; the runtime lock does hold all 33 direct packages and their closure (probe). The gap is that nothing would catch a stale one (U2-F2). PLG-168's hash exception is unchanged and reported by `lock_checks.py`. |
| `tests/tools/test_lock_checks.py` edit | Sound: `evaluate` now gets `version` and the `License` text, which makes `test_runtime_closure_permissive__MOD_253` stricter, not weaker. |
| Release histories of `regex` 2026.12.2, `huggingface-hub` 2.6.0, `fsspec` 2026.9.0 | Not contradicted: the lock's upload times (2026-12-02, within the cutoff, 2026-09-18) match the register; PyPI shows the single owner `mrabarnett` for `regex`. These are transitive packages, beyond SEC-302's direct-entry rule. |

## Checked and found sound

- `licence_scan.evaluate` and `_override_verdict`: deny first; a real expression never replaced;
  the override only at the exact version, checked against `allow` (MPL rule included); `version`
  passed by `scan_environment`; an incomplete entry is a `PolicyError` per field.
- Planted faults run in a scratch worktree (removed afterwards): F3 (`version=None` in
  `scan_environment`) fails 4 tests including `test_licence_override_reaches_the_environment_scan__SEC_301`;
  R8 (runtime `exclude-dependencies` removed) fails `test_hf_xet_overridden_out_of_both_locks__SEC_301`.
  The report's table names tests that exist.
- `CNRI-Python` in `allow` and in SEC-301's list; the policy-list test updated.
- Both locks: 52 new packages in the root lock and the same releases and hashes in the runtime
  lock (`lock_checks.py`: 0 problems, 89 packages); no deny-list name in either lock; `hf-xet` in
  neither.
- `hf_xet` is imported only lazily on Hub transfer paths of `huggingface_hub`; importing
  `tokenizers` does not import `huggingface_hub`; `Tokenizer.from_file` needs neither. No code
  path the project uses needs `hf-xet`.
- The hub scan of `src/` (imports, `from_pretrained`, literal dynamic imports, `getattr`) with
  planted files and its documented limit.
- Floors: `py3langid>=0.4.0,<0.5`, `lxml>=6.2.1,<7`; cutoff 2026-12-05 and refresh date 2026-12-12
  moved together, 7 days apart.
- All 14 grammar wheels are `abi3` with Windows x64, macOS arm64 and Linux x64 and aarch64 wheels
  in the lock (spec 03 section 12, CH-066).
- Pillow's Windows wheels: built with `--no-imagequant`; the FriBiDi licence is skipped as not in
  the wheel (Pillow's `wheels.yml`); the macOS wheel holds neither.
- Scripts: `lock_checks.py`, `register_check.py`, `licence_scan.py` all exit 0;
  `uv run pytest tests/tools`: 457 passed.
- Living documents (plan, spec 03, spec 15, spec 16, kickoff) edited in place with CH-066 and
  CH-067 rows.

## Audit

| Finding | Outcome |
|---|---|
| U2-F1 | Confirmed (tool and pip installs do not read `[tool.uv]`). Brought to the owner: `hf-xet` accepted with its MPL-2.0 crates named in NOTICE (D-119, superseding D-118; CH-070). The exclusion and its test are removed in FB-U2 |
| U2-F2 | Confirmed. Fix now, FB-U2: a check that the runtime lock's `retrellysrag` dependencies equal the root `[project] dependencies` |
| U2-F3 | Confirmed (D-112). Fix now, FB-U2: whole-name matching, the planted removal run against the real check, libXau and libXdmcp in the list |
| U2-F4 | Confirmed. Fix now, FB-U2 |
| U2-F5 | Fix now, FB-U2: NOTICE states which wheels were read |
| U2-F6 | To verify in FB-U2 (build-time only, from the SBOM scope or the crate graph); a runtime Unicode-3.0 component goes to the owner |
| U2-F7 | Fix now, FB-U2: a minimum uv version where `exclude-dependencies` was relied on is moot after D-119; check whether any other `[tool.uv]` setting needs one |
| Correction of D-118 in place (CH-067) | Told to the owner; D-118 is now superseded by D-119 |

## Re-review FB-U2

Reviewer: `code-reviewer`. Commits under review: 44e1058 (round 1), 364e831 (round 2), 0257ff0
(round 3); report `docs/plans/reports/m1-p2-fb-u2.md`. Standard: SEC-301 as now worded, PLG-168,
D-119, D-120, D-121, D-112. Planted faults ran in a scratch worktree of 0257ff0 (top level checked
before each mutation, file restored from `git show HEAD:` after each); probes ran there only and
the worktree is removed.

Counts: 0 blocker, 4 major, 1 minor. Two of the majors touch a decision and go to the owner
(FBU2-F2, FBU2-F4).

### FBU2-F1: the grammar-wheel test fails on Windows

| Field | Content |
|---|---|
| ID | FBU2-F1 |
| Severity | major |
| Status | confirmed (probe and an installed Windows copy of the same release) |
| Requirement | SEC-301, D-121; D-112 (CI runs Windows on 3.12 and 3.13) |
| Where | `tests/tools/test_supply_chain.py:1342` (`GRAMMAR_WHEEL_FILES`) |
| Scenario | On Windows a grammar wheel built with `py_limited_api` installs its extension as `tree_sitter_<lang>/_binding.pyd`: setuptools' `get_abi3_suffix` returns the plain `.pyd` suffix there, where Unix gets `.abi3.so`. The pattern `_binding\.[\w.-]+\.(?:so\|pyd)` needs a middle part, so `_binding.pyd` does not match, `grammar_wheel_extras` returns it and `test_grammar_wheels_bundle_no_third_party_component__SEC_301` fails for all 14 grammars on both Windows jobs. The commit is not pushed yet, so CI has not shown it. |
| Evidence | Probe: `grammar_wheel_extras([... "tree_sitter_python/_binding.pyd", ...]) == ["tree_sitter_python/_binding.pyd"]` passed. The RECORD of an installed Windows copy of `tree-sitter-python` 0.25.0 (the locked version, `cp313-win_amd64`) lists `tree_sitter_python/_binding.pyd`; the `tree-sitter` runtime there is `_binding.cp313-win_amd64.pyd`. |
| Suggested fix | Allow `_binding(?:\.[\w.-]+)?\.(?:so\|pyd)` and add `tree_sitter_go/_binding.pyd` to the test's planted clean list, so a Windows name is checked on every system. |

### FBU2-F2: `pywin32` bundles LGPL-2.1 code and Scintilla with no decision

| Field | Content |
|---|---|
| ID | FBU2-F2 |
| Severity | major (touches D-120 and SEC-301: goes to the owner) |
| Status | confirmed (licence files of an installed copy of the locked release; the wheel's hash was not compared) |
| Requirement | SEC-301 ("A dependency whose wheel bundles a runtime library under any other licence is added only by an owner decision"), D-120 ("A bundled component under a copyleft licence ... still comes to the owner") |
| Where | `plugin/runtime/uv.lock` (`pywin32` 312, required by `mcp` with `sys_platform == 'win32'`); `supply-chain/register.toml` (no entry); `NOTICE` (no bullet); report round 2, table row "`cffi`, `psutil`, `PyYAML`, `pywin32`" |
| Scenario | A Windows install, and a Windows release bundle (SEC-306), carries `pywin32` 312. Its `METADATA` reads `License: PSF`, so the licence scan passes it, but the wheel holds `adodbapi/` (21 files) under LGPL-2.1 (`licenses/adodbapi/license.txt` is the LGPL-2.1 text) and `pythonwin/scintilla.dll` under the Scintilla licence (a permissive notice that is on neither SEC-301's allow-list nor D-120's list). Neither is named anywhere, and no decision covers them. The round-2 report says these four packages' bundled libraries are under allow-list licences, without having read them. The package has been in the lock since M0, so this is not new in FB-U2, but it is the case D-120 sends to the owner. |
| Evidence | `pywin32-312.dist-info/RECORD` and `licenses/` of an installed `cp313-win_amd64` copy: `adodbapi/license.txt` (LGPL-2.1), `pythonwin/Scintilla/License.txt` ("License for Scintilla and SciTE"), `pythonwin/License.txt`, `win32/License.txt`, `com/License.txt` (BSD-style), `pythonwin/pywin/idle/LICENSE.txt` (PSF), `MAPIStubLibrary/LICENSE` (MIT); DLLs `scintilla.dll`, `PyISAPI_loader.dll`, `perfmondata.dll`, `pythoncom313.dll`, `pywintypes313.dll`. No `mfc140u.dll`. `cffi` and `PyYAML` on macOS link no separate library (`otool -L`); their Linux and Windows wheels were not read. |
| Suggested fix | Bring to the owner: accept `pywin32` with `adodbapi` (LGPL-2.1, unmodified Python source, which carries its own source) and Scintilla named in a register entry and NOTICE, or keep it out of the runtime on Windows; read the Linux and Windows wheels of `cffi` and `PyYAML` for bundled `libffi` and `libyaml`. |

### FBU2-F3: the SBOM test sees only Unicode-3.0 and MPL-2.0

| Field | Content |
|---|---|
| ID | FBU2-F3 |
| Severity | major (D-112: the test passes with the clause it is named for broken) |
| Status | confirmed (probe) |
| Requirement | SEC-301 (bundled component under any other licence needs an owner decision), D-120, D-121 |
| Where | `tests/tools/test_supply_chain.py:1260` (`sbom_naming_problems`), `:1307` (the presence assertion) |
| Scenario | The licence scan reads only a wheel's declared licence, so this test is the only check that reads bundled licences. It flags a component only when its single licence is exactly `Unicode-3.0` or `MPL-2.0`. A lock refresh that brings an `hf-xet`, `tokenizers` or `pydantic-core` release with a crate under GPL-3.0, LGPL-2.1, WTFPL, an `AND` with a copyleft part, or a pure Unicode-DFS-2016, BSL-1.0 or Unlicense crate (which D-120 and D-121 require to be named) passes every check. Only `hf-xet` and `pydantic-core` must have an SBOM; `tokenizers`, `cryptography` and `rpds-py` may lose theirs unnoticed. |
| Evidence | Probe: `sbom_naming_problems` on an `hf-xet` SBOM holding pure `GPL-3.0-only`, `WTFPL`, `LGPL-2.1-or-later`, `Unicode-DFS-2016`, `BSL-1.0`, `MIT AND GPL-2.0-only` and licence-less crates returns `[]`. Today's SBOMs hold nothing of that kind in a runtime wheel (every component of the eight installed SBOMs evaluated: the only licences outside the allow-list are the named Unicode-3.0 and MPL-2.0 crates, build-time `unicode-ident`, `scope: excluded` `target-lexicon`, Pillow's D-116 libraries and `ruff`'s dev-only crates). |
| Suggested fix | Evaluate every component's expression against the allow-list: pass it, require D-120/D-121 licences to be named, require an MPL-2.0 one in `mpl_bundled`, and fail anything else unless the wheel's register entry names it with a decision (Pillow's D-116 libraries; build-time crates listed by name). Assert an SBOM for each runtime Rust wheel that ships one. |

### FBU2-F4: D-120 and SEC-301 as worded ask to name allow-list components too

| Field | Content |
|---|---|
| ID | FBU2-F4 |
| Severity | major (a decision's wording against its implementation: goes to the owner) |
| Status | confirmed (exact reading) |
| Requirement | D-120 ("A component bundled inside a dependency's wheel ... under a permissive licence that is not copyleft is accepted without a decision of its own: the licences of SEC-301's allow-list and Unicode-3.0, ... Its dependency's register entry names the component and its licence, NOTICE names it"); SEC-301 (same clause) |
| Where | `NOTICE` (third-party list); `supply-chain/register.toml` (`hf-xet`, `tokenizers`, `pydantic-core`, `rpds-py` has no entry) |
| Scenario | Read as written, every bundled component under an allow-list licence must be named: about 220 more crates of `hf-xet`, the 127 of `tokenizers` with Oniguruma and esaxx-rs, `pydantic-core`'s other crates, `cryptography`'s and `rpds-py`'s crates, statically linked `libyaml` and `libffi` where present. FB-U2 names only the components outside the allow-list (the report reads the owner's request that way), while the older D-116 entries (`pypdfium2`, Pillow) do name their allow-list libraries. A release built to SEC-301's text would differ from one built to NOTICE. |
| Evidence | D-120 and SEC-301 text above; NOTICE has no `tokenizers` or `rpds-py` bullet and the `hf-xet` bullet names 20 of 243 SBOM components. |
| Suggested fix | Ask the owner which is meant; if only components outside the allow-list, change D-120 by a new entry and reword SEC-301; if all, generate the lists from the SBOMs. Either way a release bundle still carries the bundled licence texts. |

### FBU2-F5: the first-party requirement check ignores extras

| Field | Content |
|---|---|
| ID | FBU2-F5 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | PLG-168, U2-F2 |
| Where | `tools/supply_chain/lock_checks.py:528` (`check_first_party_requirements`), `:548` |
| Scenario | A root dependency gains an extra (`mcp[cli]`) and the wheel is not rebuilt: the runtime lock's `retrellysrag` still requires plain `mcp` and lacks the extra's packages. Names and marker presence match, so the check passes, and `check_runtime_matches_root` compares only runtime to root. No root dependency uses an extra today. |
| Evidence | Probe: the real runtime lock against the root `pyproject.toml` with `mcp>=2.3,<3` changed to `mcp[cli]>=2.3,<3` gives `[]`. |
| Suggested fix | Compare the requirement's extras with the lock dependency's `extra` list as well, with a planted case. |

### Fixes of U2-F2 to U2-F7 judged

| Finding | Judgement |
|---|---|
| U2-F2 | Fixed. The new test fails on d3bb3a5's `lock_checks.py` (`AssertionError: []`, `assert 0 == 1`) and on each planted fault: the call from `check_runtime_project` removed, `locked == wanted` made `locked >= wanted`, the marker flag forced `False` (each: 1 failed, assertion, not an error). Gap: FBU2-F5. |
| U2-F3 | Fixed. Substring matching restored in `_name_spans`: the bundled-components test fails. The explicit PDFium and zlib edits run on the real register text. |
| U2-F4 | Fixed. `libXau` removed from NOTICE: the test fails. |
| U2-F5 | Fixed. The "Not read:" sentence reworded in NOTICE: the test fails. |
| U2-F6 | Settled as build-time only; the graph reading is stated with its limit. Agreed: `unicode-ident` appears only with `proc-macro2` and `syn` dependents in the installed SBOMs. |
| U2-F7 | Moot after D-119; agreed. |
| `[mpl_bundled]` | Sound. The scan never reads it; `colored` and `option-ext` as packages still fail as MPL-2.0 (test). Planted: the loader merging `mpl_bundled` into `mpl_approved` fails 2 tests; dropping field validation fails the incomplete-entry test; removing `[mpl_bundled.option-ext]` from `policy.toml` fails 3 (SBOM, hf-xet, policy tests). |

### Checked and found sound

- Both locks against d3bb3a5: only `[manifest] excludes` removed, `hf-xet` 1.8.0 added (sdist and 8 wheels, upload 2026-10-30, before the cutoff) and its marker edge from `huggingface-hub`; nothing else changed. Both `pyproject.toml` lose only the exclusion and its comment.
- NOTICE and `register.toml` after round 2's in-tree incident: the round-2 diff holds exactly the five register changes (`ruff`, `cryptography`, `tokenizers`, `pydantic-core`, `hf-xet`) and the three NOTICE additions the report names; round 3 adds only the `tree-sitter` bullet and the `tree-sitter` and 14 grammar notes. Nothing else moved.
- Every component NOTICE names carries a licence that the allow-list, D-107, D-108, D-115 to D-117 or D-119 to D-121 accept. In the eight installed SBOMs no runtime component outside those lists was found (FBU2-F3 evidence); `ruff`'s MPL-2.0, WTFPL and Unicode-DFS-2016 crates are dev-only, recorded under D-121.
- The SBOM test fails on a missing or empty `hf-xet` or `pydantic-core` SBOM (`_sbom_components` returns no components, so the presence assertion fails).
- The grammar test reads all 14 installed grammar wheels and fails when one is missing; on macOS and Linux its file pattern matches (FBU2-F1 is Windows only).
- `hf-xet`'s aarch64 Linux wheel needs glibc 2.28, one above `numpy` and Pillow (2.27); no spec states a glibc floor.
- `uv run pytest tests/tools`: 461 passed; `lock_checks.py`, `register_check.py`, `licence_scan.py`: exit 0 each.

## Audit of the re-review

| Finding | Outcome |
|---|---|
| FBU2-F1 | Confirmed (Windows installs `_binding.pyd`). Fix now, FB-U2 round 4 |
| FBU2-F2 | Brought to the owner: `adodbapi` (LGPL-2.1) accepted as libiconv was, the Scintilla licence joins D-120's list (D-122; CH-075). Round 4 names both in `pywin32`'s register entry and NOTICE |
| FBU2-F3 | Confirmed (D-112). Fix now, round 4 |
| FBU2-F4 | Brought to the owner: only components outside the allow-list are named (D-123; CH-075) |
| FBU2-F5 | Confirmed. Fix now, round 4 |

This re-review of the third round found new major findings, so "two rounds, then stop" applies: round 4 is written against this invariant. **Invariant:** every component bundled in a locked runtime wheel, on every supported platform, has a licence the allow-list, D-120 to D-123 or an owner decision accepts; each one outside the allow-list is named in its dependency's register entry and in NOTICE; the tests fail when a wheel's SBOM or licence files show any other licence, when a runtime Rust wheel's SBOM is missing, and when a named component is dropped. **Cases:** a crate under any licence not accepted (GPL, LGPL, WTFPL, no licence, `MIT AND GPL`), each failing; Unicode-DFS-2016, BSL-1.0 and the others of D-120 and D-121 named or failing; every runtime Rust wheel (`hf-xet`, `pydantic-core`, `tokenizers`, `cryptography`, `rpds-py`) with its SBOM required; the grammar wheels with the Windows `.pyd` and the POSIX `.so` names; `pywin32`'s `adodbapi` and Scintilla named; an extra on a root dependency caught by `check_first_party_requirements`; the earlier cases kept (whole-name matching, `[mpl_bundled]` not approving a PyPI name, the `hf-xet` MPL crates, the GCC runtime, the planted removals against the real text).

## Re-review of round 4

Reviewer: `code-reviewer`. Commit under review: 8ba2067 (FB-U2 round 4; report
`docs/plans/reports/m1-p2-fb-u2.md`, "Round 4"). Standard: the invariant and case list of "Audit
of the re-review" above, SEC-301, D-116 to D-124, D-112. Planted faults ran in a scratch worktree
of HEAD (the top level checked before each mutation, each file restored from `git show HEAD:`
after it, `git status` clean at the end, worktree removed). Command per fault: the venv's
`python -m pytest -n 0 -q tests/tools/test_supply_chain.py` (or `tests/tools/test_lock_checks.py`
for the extras faults); baseline 201 passed. Nothing was downloaded; only installed files under
`.venv` were read.

Counts: 1 must-fix, 1 should-fix, 2 minor.

### Must-fix

#### R4-F1: the licence files of a wheel without an SBOM are read only for `pywin32`

| Field | Content |
|---|---|
| ID | R4-F1 |
| Severity | major (must-fix) |
| Status | confirmed (exact reasoning; search of `tests/` and `tools/`) |
| Requirement | The invariant: "the tests fail when a wheel's SBOM or licence files show any other licence", for "every component bundled in a locked runtime wheel"; SEC-301 (a wheel that bundles a runtime library under any other licence needs an owner decision); D-107, D-108, D-116; D-112 |
| Where | `tests/tools/test_supply_chain.py:1672` (`pywin32_licence_problems`, the only reader of `*.dist-info/licenses`), `:1345` (`bundled_licence_problems`, SBOMs only); no version pin for `numpy`, `lxml`, `psutil`, `cffi`, `PyYAML`, `regex`, `charset-normalizer` or `tree-sitter` in `tools/supply_chain/` or the tests |
| Scenario | A lock refresh (README step 2, `uv lock --upgrade`) brings `numpy` 2.6 whose Linux and Windows wheels add a library in `numpy.libs` with its licence under `numpy-2.6.dist-info/licenses/` (numpy 2.5.5 already ships 17 licence files there, and its GCC runtime is why D-107 exists), or an `lxml` that links a new library. `licence_scan` reads only the package's declared expression; `bundled_licence_problems` reads only SBOMs, which these wheels do not carry; the `pywin32` and grammar tests cover only those wheels; `pypdfium2` alone is pinned (its licence override names its version). Every check passes, so a component under a licence no decision accepts enters the runtime lock unreviewed. The case list named `pywin32` only, but the invariant's "licence files" clause covers every runtime wheel without an SBOM. |
| Evidence | `grep` of `tests/` and `tools/` for `dist-info`, `licenses` and the locked versions (`2.5.5`, `6.2.1`, `7.2.2`, `0.27.0`) finds only the `pywin32` and grammar readers and the `lxml` floor check (a `>=` floor, not a pin). Installed licence files: `numpy-2.5.5.dist-info/licenses` (17 files), `lxml-6.2.1.dist-info/licenses` (`LICENSE.txt`, `LICENSES.txt`), `pypdfium2-5.15.2.dist-info/licenses` (38 files, pinned through the override). |
| Suggested fix | Generalise the `pywin32` pin without downloads: a table of the runtime wheels with compiled code and no SBOM (`numpy`, `lxml`, `psutil`, `cffi`, `PyYAML`, `regex`, `charset-normalizer`, `tree-sitter`, `pywin32`) with the version whose licence files were read, compared with the runtime lock (platform-independent), so a new version fails until its wheels are read again; plant a version bump for each. Or defer with its own ID if the coordinator judges it outside the case list. |

### Should-fix

#### R4-F2: a crate named like its wheel is never licence-checked

| Field | Content |
|---|---|
| ID | R4-F2 |
| Severity | minor (should-fix) |
| Status | confirmed (probe) |
| Requirement | The invariant ("the tests fail when a wheel's SBOM ... show any other licence"); SEC-301 |
| Where | `tests/tools/test_supply_chain.py:1394` (`if licence_scan.normalize_name(name) == wheel: continue`) |
| Scenario | The skip is meant for the wheel's own entry in `auditwheel`'s Linux SBOM, but it matches by normalised name in every SBOM. The macOS SBOMs hold the Rust crate `tokenizers` 0.23.2 in `tokenizers` and `hf-xet` 1.8.0 in `hf-xet`; both are skipped. A refresh in which such a crate's licence changes, or whose SBOM lists the crate under a copyleft expression, passes. Low impact today: both are the project's own code, under the same licence as the Python package the licence scan reads. |
| Evidence | Probe (scratch worktree, the test module imported): a `GPL-3.0-only` crate named `tokenizers`, `hf_xet`, `pydantic_core` or `rpds_py` (purl `pkg:cargo/...`) in its own wheel's SBOM: `bundled_licence_problems` returns `[]` for each. |
| Suggested fix | Skip only the component whose purl is `pkg:pypi/<wheel>` (or that has no licence and the wheel's own name and version), and add the GPL `pkg:cargo` case to `BUNDLED_LICENCE_CASES`. |

### Minor

#### R4-F3: `cryptography`'s OpenSSL is named under D-120 against D-123

| Field | Content |
|---|---|
| ID | R4-F3 |
| Severity | minor |
| Status | confirmed (exact reading) |
| Requirement | D-123 ("named ... only when its licence is outside SEC-301's allow-list ... A bundled component under an allow-list licence is not named one by one"); D-120 |
| Where | `NOTICE` (the `cryptography` bullet: "link OpenSSL (Apache-2.0) statically. Decision D-120."); `supply-chain/register.toml` (`[cryptography]` note, "accepted and named under D-120"); `tests/tools/test_supply_chain.py:1117` and `:1132` (`"cryptography": ["OpenSSL"]`, terms `Apache-2.0`, `D-120`) |
| Scenario | OpenSSL 4.0.3 is Apache-2.0 (`READ_LICENCES` maps it to an allow-list licence, so `bundled_licence_problems` rightly does not require it named), yet NOTICE names it and cites D-120 as if a decision accepted it, and the bundled-components test requires both. Whoever applies D-123 and removes the bullet fails the test. Lesser, same kind: NOTICE names `hf-xet`'s and `pydantic-core`'s proc-macro crates (`yoke-derive`, `zerofrom-derive`, `zerovec-derive`), which the `hf-xet` register note says are not linked, so not bundled. |
| Evidence | D-123 text; NOTICE lines 93 to 94; the test tables. |
| Suggested fix | Drop the `cryptography` bullet and its test row (or keep a register sentence without "named under D-120"); state in NOTICE that the `-derive` crates are build-time, or drop them, with the test lists to match. |

#### R4-F4: register notes do not record round 4's reading of other platforms' wheels

| Field | Content |
|---|---|
| ID | R4-F4 |
| Severity | minor |
| Status | confirmed |
| Requirement | SEC-302 (the register records what was reviewed), D-116 ("components ... not read ... are read") |
| Where | `supply-chain/register.toml`, `[cryptography]` note ("Only the macOS arm64 wheel was read; the SBOMs of the other platforms' wheels were not."); `[pillow]` note (no mention of the Linux `auditwheel` SBOM or of libXau 1.0.9-3.el8 read as X11, which `READ_LICENCES` says rests on the register) |
| Scenario | Round 4 read the win_amd64 and manylinux wheels of `cryptography` and Pillow (report, "What was read on the other platforms"); the register still says the opposite for `cryptography` and is silent for Pillow, so the next reviewer re-reads or trusts the wrong statement. |
| Evidence | The two notes; the report section named. |
| Suggested fix | Edit both notes in place to say which wheels were read in round 4 and what they showed. |

### Case list, case by case

| Case | Test | Planted fault (one line) and result |
|---|---|---|
| A crate under GPL, LGPL, WTFPL, no licence, `MIT AND GPL`, each failing | `test_bundled_licence_cases__SEC_301` | P1: an unknown identifier read as `allow`: 12 failed (`gpl`, `lgpl`, `wtfpl`, `mit-and-gpl`, `several-entries-one-gpl`, `gpl-with-exception`, ...). P19: no licence read as MIT: `[no-licence]` and the graph test fail. P9: `OR` and `AND` swapped: 7 failed, the real-SBOM test among them. P11: `scope: excluded` skips the licence: `[excluded-scope-gpl]` fails |
| Unicode-DFS-2016, BSL-1.0 and the others of D-120 and D-121 named or failing | same, `-unnamed` cases; graph test | P14: a `name` outcome passes unnamed: 9 failed. P16: NOTICE drops `option-ext`: bundled-components and real-SBOM tests fail |
| Every runtime Rust wheel with its SBOM required | `test_every_runtime_rust_wheel_carries_an_sbom__SEC_301` | P2: empty SBOM not checked: fails. P22: an unlisted maturin wheel ignored: fails. P23: `cryptography` dropped from `RUST_WHEELS`: fails (its `WHEEL` generator is maturin 1.14.1) |
| Grammar wheels with Windows `.pyd` and POSIX `.so` | `test_grammar_wheels_bundle_no_third_party_component__SEC_301` | P3: the old pattern: fails |
| `pywin32`'s `adodbapi` and Scintilla named | `test_bundled_components_in_register_and_notice__SEC_301`, `test_pywin32_bundled_licences_are_the_ones_read__SEC_301` | P4: NOTICE `scintilla.dll` renamed: fails. P13: NOTICE drops `D-122`: fails. P24: register loses `adodbapi` in both places: fails. P12, P20, P21: version, text and unread-file checks off: each fails. P5 (the report's F2a): NOTICE list item `adodbapi (LGPL-2.1)` reworded to "LGPL-2.1 code", the name kept in the source-offer sentence: **passes**, the accepted gap, confirmed |
| An extra on a root dependency caught | `test_first_party_requirements_compare_extras__PLG_168` | P6: `_extras` returns empty: fails. P15: lock key `extras` for `extra`: fails. P25: root extras not parsed: fails. (Each fails at the unpack of an empty problem list: the check returned nothing, a behaviour failure.) uv writes `extra = [...]` on a lock dependency (`pyjwt`'s `crypto` under `mcp`), the key the check reads |
| Earlier cases kept | bundled-components, policy and `mpl_bundled` tests | P7: substring matching: bundled-components and `[prefix-of-a-named-crate]` fail. P8: NOTICE's GCC runtime item reworded: fails. P10: `mpl_bundled` for any wheel: graph test fails. E2: `colored` in `[mpl_approved]`: 2 fail. E5: register drops the `PDFium (BSD-3-Clause), ` item: fails |

### Checked and found sound

- Platforms: CI is `ubuntu-latest`, `windows-latest`, `macos-latest` on 3.12 and 3.13 (`.github/workflows/ci.yml`). `hf-xet`'s marker holds on all three runners, so `RUST_WHEELS` are installed everywhere; `pywin32` and `colorama`, `tzdata` are the only Windows-marked runtime packages, and `pywinpty` (maturin) is in the dev group, outside `_installed_runtime_wheels`. The `pywin32` test asserts presence on Windows and absence elsewhere, reading installed files only. `PackagePath.read_text` defaults to UTF-8 on 3.12 and 3.13, so the grammar test's `LICENSE` read is safe on Windows.
- No test downloads or opens a network connection: the new tests read `importlib.metadata`, the locks, the register, NOTICE and SPDX text only.
- `lock_checks.check_first_party_requirements`: PEP 685 normalisation, extras from `extra`, root extras parsed after the name; `lock_checks.py`'s other checks unchanged.
- Register `[pywin32]` and NOTICE agree with D-122 (`adodbapi` LGPL-2.1 with a source offer, `scintilla.dll` under the Scintilla licence) and, after b70a813, with D-124 for the two per-file notices. SEC-301's row lists every `NAMED_LICENCES` entry and the Scintilla licence (asserted by the real-SBOM test).
- `uv run pytest tests/tools`: 497 passed.
- Not verified here (would need downloads): the cp312 wheels on any system, and the Windows and Linux SBOMs of the five Rust wheels; the report says the cp313 win_amd64 and manylinux wheels were read with 0 problems. The first CI run of this commit settles it.
- Observation, not a finding: round 4's implementer downloaded about 80 MB of wheels to read them (report, "Downloads"); CLAUDE.md rule 8 names models and datasets, so this was within the rule's letter, but the coordinator may want such reads asked for first.

## Audit of the re-review of round 4

Every case of the list holds except the accepted F2a gap. R4-F1 is a clause of the written invariant ("licence files") that round 4 applied to `pywin32` only; it is fixed against the same invariant in a fifth round scoped to the four findings below, with no new mechanism: a pin, a root check and two text corrections.

| Finding | Outcome |
|---|---|
| R4-F1 | Fix now (FB-U2 round 5): each runtime wheel with no SBOM (`numpy`, `lxml`, `psutil`, `cffi`, `PyYAML`, `regex`, `charset-normalizer`, `tree-sitter`, and any other the lock holds) records in its register entry the version whose licence files were read; a test compares it with the runtime lock, so a refresh that moves the version fails until the files are read again. No download in a test |
| R4-F2 | Fix now (round 5): the "wheel itself" skip applies only to the SBOM's root component (`metadata.component`), not to any component of that name |
| R4-F3 | Fix now (round 5): OpenSSL in `cryptography` is Apache-2.0, on the allow-list; by D-123 it is not named in NOTICE, and the test stops requiring it |
| R4-F4 | Fix now (round 5): the `cryptography` and `Pillow` register notes record what was read (platforms, the Linux auditwheel SBOM) |
| F2a | Accepted: the source-offer sentence still names `adodbapi` |

## Audit of round 5

Round 5 fixes R4-F1 to R4-F4 and adds the ING-246 lock test (S2 of `docs/specs/reviews/p2-impl-ch066-ch078.md`); 20 planted faults each fail a test. Checked by the coordinator: `tests/tools` 503 passed, the three supply-chain tools exit 0. Accepted deviations: "a wheel with no SBOM" is read as one with compiled code (a pure-Python wheel bundles no native library); `cffi` and `PyYAML`, which have no register entry, record their read version in `policy.toml`'s `[licence_files_read]`. Left as CI evidence: the shape of `Pillow`'s Linux auditwheel SBOM root. The unit is closed.
