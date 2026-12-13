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
