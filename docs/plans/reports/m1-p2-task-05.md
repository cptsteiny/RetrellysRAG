# M1 P2 Task 5: add the parser dependencies

Status: done, uncommitted. The first pass stopped at two bundled-component findings; the
owner answered them (D-117, D-118) and the task is finished. Not run: the advisory audit
(network; the coordinator runs it) and the full parallel and serial runs on Python 3.13 and
3.12 (the coordinator runs them). Task 4, 8 and 11 files in the tree are theirs.

## 1. The two stop findings and how they were met

| Finding | Answer | How met | Test |
|---|---|---|---|
| `pypdfium2` 5.15.2: the musllinux wheels (x86_64, aarch64) bundle `libgcc_s` and `libstdc++` (GPL-3.0 WITH GCC-exception-3.1) in `pypdfium2.libs/`; the manylinux wheels link the system `libgcc_s.so.1`; Windows and macOS wheels use none | D-117: accepted; name it with the platforms in the register entry and NOTICE | `register.toml` `[pypdfium2]` note and the `pypdfium2` bullet of NOTICE each say it in one sentence ("The musllinux wheels ... also bundle the GCC runtime libgcc_s and libstdc++ ...", D-117) | `test_bundled_components_in_register_and_notice__SEC_301` (lists extended with `libgcc_s`, `libstdc++`, `GCC-exception-3.1`, `musllinux`, and a sentence check `musllinux.{0,150}bundle.{0,100}libgcc_s.{0,30}libstdc\+\+` so a bare mention of the manylinux link does not satisfy it) |
| `hf-xet` 1.8.0 holds two MPL-2.0 crates (`colored`, `option-ext`) | D-118: never installed | `[tool.uv] exclude-dependencies = ["hf-xet"]` in both `pyproject.toml` files; both locks re-resolved, neither holds the package; `uv sync` removed it from `.venv` | `test_hf_xet_overridden_out_of_both_locks__SEC_301`, `test_hub_clients_import_without_hf_xet__SEC_301` (`hf_xet` has no import spec; `tokenizers` 0.23.3 and `huggingface_hub` 2.6.0 import) |

**Deviation from the dispatch (D-118's mechanism).** The dispatch and D-118 say
`override-dependencies` with a marker no platform meets. I tried it first
(`override-dependencies = ["hf-xet; sys_platform == 'never'"]`, in both files, and re-locked):
uv honoured it in both projects (it recorded `overrides = [...]` in each lock's manifest and
tagged the dependency with the marker) but **kept the `hf-xet` package, with its wheels and
hashes, in both locks**, so "neither lock holds it" was false. `exclude-dependencies` (uv 0.13)
removes the package entirely (each lock records `excludes = ["hf-xet"]`). I used that. D-118's
text and the dispatch name the other mechanism: the coordinator should correct D-118's
parenthesis (a record: corrections allowed) and check SEC-301's "overridden out of both locks"
wording, which still reads true. `supply-chain/README.md` now says so.

## 2. Cutoff and picks

* `exclude-newer = "2026-12-05T00:00:00Z"` in both `pyproject.toml` files; `Lock refresh date:
  2026-12-12` in `supply-chain/README.md` (cutoff = refresh date minus 7 days; after 2026-11-30,
  so `lxml` 6.2.1 is eligible). `lock_checks.py`: 0 problems on both locks.
* **Deviation:** `uv lock` without `--upgrade`: every package already locked keeps its release
  (the root lock's removed lines are the old cutoff and `packaging` 26.3). New packages resolve
  at the new cutoff; `packaging` 26.3 to 26.4 alone, because `huggingface-hub` needs it and the
  runtime lock otherwise resolved 26.4 against the root lock's 26.3 (`lock_checks.py` compares
  them). README step 2 says `--upgrade`; a full upgrade would move `mcp`, `numpy` and the rest.
* 52 packages added to the root lock: 19 direct, 14 grammar wheels, 19 transitive (Task 2's 53
  without `hf-xet`). Runtime lock: the same releases and hashes (`lock_checks.py` compares).
* Picks against Task 2's section 4: the same except `regex` 2026.12.2 (Task 2: 2026.11.30),
  `huggingface-hub` 2.6.0 (2.5.0) and `fsspec` 2026.9.0 (2026.6.0), all released before the
  cutoff and read in section 5; no pick changes a package or its dependency set. Pillow
  13.0.0, `pypdf` 7.2.0, `lxml` 6.2.1, `tree-sitter` 0.27.0, `charset-normalizer` 3.5.3,
  `XlsxWriter` 3.3.5, `soupsieve` 4.1.4, `platformdirs` 4.14.9 as in Task 2's later-cutoff column.

New packages and licences (from the installed metadata): beautifulsoup4 4.15.0 MIT,
charset-normalizer 3.5.3 MIT, dateparser 1.5.1 BSD-3-Clause, et-xmlfile 2.0.0 MIT,
fastjsonschema 2.22.3 BSD-3-Clause, fsspec 2026.9.0 BSD-3-Clause, huggingface-hub 2.6.0
Apache-2.0, jupyter-core 5.9.1 BSD-3-Clause, lxml 6.2.1 BSD-3-Clause (libiconv, D-108),
markdown-it-py 4.3.0 MIT, mdurl 0.1.2 MIT, nbformat 5.11.1 BSD-3-Clause, olefile 0.47 BSD,
openpyxl 3.1.5 MIT, pillow 13.0.0 MIT-CMU, platformdirs 4.14.9 MIT, puremagic 2.3.0 MIT,
py3langid 0.4.0 BSD-3-Clause, pypdf 7.2.0 BSD-3-Clause, pypdfium2 5.15.2 (no expression;
reviewed override), python-dateutil 4.0.0 BSD-3-Clause, python-docx 1.2.0 MIT,
python-frontmatter 1.3.0 MIT, python-oxmsg 0.0.2 MIT, python-pptx 1.0.2 MIT, pytz 2026.6 MIT,
pyyaml 6.0.4 MIT, regex 2026.12.2 Apache-2.0 AND CNRI-Python (D-115), ruamel-yaml 0.19.1 MIT,
soupsieve 4.1.4 MIT, striprtf 0.0.35 BSD-3-Clause, tokenizers 0.23.3 (Apache classifier), tqdm
4.70.1 MPL-2.0 AND MIT (approved list), traitlets 5.16.1 BSD-3-Clause, tree-sitter 0.27.0 MIT,
the 14 grammar wheels (bash 0.25.1, c 0.24.2, c-sharp 0.24.0, cpp 0.23.4, go 0.25.0, java
0.23.5, javascript 0.25.0, kotlin 1.1.0, php 0.25.2, python 0.25.0, ruby 0.23.1, rust 0.24.2,
sql 0.3.13, typescript 0.23.2) MIT, tzdata 2026.6 Apache-2.0, tzlocal 5.4.5 MIT, xlsxwriter
3.3.5 BSD-2-Clause. No `six`, `certifi`, `requests`, `ruamel.yaml.clib`.

## 3. Bundled components read, and the GCC-runtime check per platform wheel

Read with a small script over the downloaded wheels (hashes checked against `uv.lock`; ELF
dependency lists, PE import names, `otool -L`, zip member names; nothing executed) and the
wheels' own licence files and SBOMs.

| `pypdfium2` 5.15.2 wheel | GCC runtime |
|---|---|
| macosx_13_0_arm64, macosx_13_0_x86_64 | none (AppKit, CoreGraphics, CoreFoundation, Foundation, `libSystem`) |
| win_amd64, win_arm64 | none (ADVAPI32, GDI32, GDIPLUS, KERNEL32, USER32) |
| manylinux_2_17 x86_64, aarch64 | links the system `libgcc_s.so.1`; none bundled |
| musllinux_1_2 x86_64, aarch64 | bundles `libgcc_s-<hash>.so.1` and `libstdc++-<hash>.so.6.0.33` in `pypdfium2.libs/` (D-117) |
| android, i686, armv7l, ppc64le, s390x, riscv64, win32, wasm (locked) | not read (not supported platforms) |

* `pypdfium2`'s `BUILD_LICENSES` (in every wheel, read in full in the installed one): the 19
  components of the register entry, plus `pdfium-binaries` (MIT), `musl` (MIT), the Android
  and V8 XFA build variants (BSD, MIT), libunwind, and the GCC runtime text. Mentions of GPL in
  `icu.txt` are autoconf build scripts under the GCC-style exception, not code in the library;
  those in `freetype.txt` (GPLv2 alternative, FTL chosen), `dragonbox-Apache2-LLVM.txt` and
  `llvm-libc.txt` (the LLVM exception's GPLv2 clause) are licence text, not components. No
  other copyleft component.
* Pillow 13.0.0: LICENSE has one section per library (AOM, Brotli, bzip2, dav1d, FreeType,
  HarfBuzz, lcms2, libavif, libjpeg, liblzma, libpng, libtiff, libwebp, libyuv, OpenJPEG, Raqm,
  Tcl/Tk, libXau, libxcb, libXdmcp, zlib, zstd); liblzma is public domain (the GPL and LGPL
  parts belong to xz's tools and scripts, not the library); zstd is BSD. Its SBOM marks
  FriBiDi (LGPL-2.1-or-later) and libimagequant (GPL-3.0-or-later) optional; neither is in the
  macOS or Linux wheel (`PIL/.dylibs` and `pillow.libs` read). The Linux wheels link the system
  `libgcc_s` and `libstdc++` dynamically; nothing is bundled.
* `tokenizers` 0.23.3: SBOM of 127 Rust crates, all permissive, no MPL, GPL or LGPL; Linux
  wheels link the system `libgcc_s` and `libstdc++`. `hf-xet`: out (D-118).
* `lxml` 6.2.1 manylinux: libc, libm, librt, libpthread only. `regex`, `PyYAML`,
  `charset-normalizer`, `tree-sitter` and the 14 grammar wheels (x86_64; the first five of
  those and Pillow, lxml, tokenizers also aarch64): no GCC runtime.
* Not read: the Windows and macOS builds of the non-pypdfium2 packages (no GCC runtime exists
  there), the Rust crate licence texts (only SBOM expressions), the 11 other `pypdfium2` wheels.
* Inspected wheels (7 `pypdfium2`, 31 Linux, about 65 MB) were downloaded into the scratchpad
  and **deleted** when this report was written, with the extracted `libpdfium.dylib` copy.

## 4. Release-history reading of `regex`, `huggingface-hub`, `fsspec` (SEC-302)

Written into their register entries. Sources: deps.dev version lists (**[S]**), PyPI owner
fields, the OpenSSF malicious-packages repository (exact names `regex`, `huggingface-hub`,
`fsspec`: 404, no entry), `mrab-regex` `LICENSE.txt` (read; the 404 check and the licence read
were done by web fetch, which summarises, so quotes are not byte-exact). Attestations of these
three were not read (`huggingface-hub` 2.4.0 was attested in Task 2).

* `regex` 2026.12.2 (uploaded 2026-12-02), one owner (`mrabarnett`), releases on 2026-11-09,
  11-15, 11-18, 11-19, 11-23 to 11-25, 11-30, 12-02 (then 12-06, 12-08, 12-10 after the
  cutoff), none deprecated; licence `Apache-2.0 AND CNRI-Python`.
* `huggingface-hub` 2.6.0 (2026-12-04): 2.2.0 (10-08), 2.3.0 (10-23), 2.4.0 (10-29), 2.5.0
  (11-26), 2.6.0 (12-04), 2.7.0 (12-10, after the cutoff); each preceded by a release candidate
  hours earlier; none deprecated; author Hugging Face.
* `fsspec` 2026.9.0 (2026-09-18): about monthly since 2025.5.1, none deprecated, two 2022
  releases yanked for bugs, owners `mdurant` and `tomaugspurger`
  throughout.
* No sign of compromise in any of the three. Depth is the version list and the owner field,
  not a changelog read; the lock hashes and the 7-day cutoff are the controls.

## 5. Files changed

`pyproject.toml` (33 runtime dependencies with floors, cutoff, `exclude-dependencies`);
`plugin/runtime/pyproject.toml` (cutoff, `exclude-dependencies`); `uv.lock`,
`plugin/runtime/uv.lock`; `supply-chain/README.md` (refresh date, the runtime-lock note, the
exclusion and override sections); `supply-chain/policy.toml` (`CNRI-Python`,
`[licence_override.pypdfium2]`); `supply-chain/register.toml` (37 entries: 33 direct, `lxml`
without `planned`, plus `pillow`, `regex`, `huggingface-hub`, `fsspec`; `pypdfium2`'s `licence`
is the bare expression, since `test_register_licences_pass_the_policy__SEC_302__SEC_301` feeds
the field to the scan); `NOTICE` (`lxml`, `regex`, `pypdfium2`, Pillow); `tools/supply_chain/licence_scan.py`
(`Override`, `Policy.overrides`, `evaluate(..., version=)`); `tests/tools/test_supply_chain.py`;
`tests/tools/test_lock_checks.py` (outside the file list: the one other caller of `evaluate`
that reads an installed distribution; it passes `version` and the `License` text);
`docs/specs/03-ingestion.md` (section 12 sentence, open point 1 removed, `Last changed`
CH-066); `docs/changes.md` (CH-066). The runtime wheel `plugin/runtime/wheels/` (git-ignored)
was rebuilt with `uv build --wheel --out-dir plugin/runtime/wheels`, then `uv lock --project
plugin/runtime --upgrade-package retrellysrag` (plain `uv lock` answered "Existing uv.lock
satisfies workspace requirements" and left the lock stale).

**Deviation:** `plugin/runtime/pyproject.toml` gets the cutoff and the exclusion only; the plan
says to add every runtime package to both files, but the runtime project depends only on the
first-party wheel and `check_runtime_project` holds its requirements to that pin, so the
packages reach the runtime lock through the rebuilt wheel, as `numpy` did in P1.

## 6. Tests and the red run

Red run of step 1 (`uv run pytest tests/tools/test_supply_chain.py -n 0`, before code): 28
failed, 73 passed. Behaviour red: `test_licence_rules__SEC_301[... CNRI-Python ...]` (2) with
`CNRI-Python is not on the allow-list`; `test_policy_lists_match_the_specs__...` (set lacks
`CNRI-Python`); `test_parser_packages_pass_licence_scan__ING_121` (`installed and scanned`);
`test_parser_dependencies_are_declared_with_their_floors__ING_121` (`assert 'pypdfium2' in {...}`);
`test_bundled_components_in_register_and_notice__SEC_301` (`assert ''`: no NOTICE entry);
`test_lxml_register_entry_is_no_longer_planned__SEC_302` (`assert 'planned' not in {...}`);
15 `test_grammar_wheels_load__ING_121[...]` and `test_language_model_loads_without_pickle__ING_121`
(`ModuleNotFoundError`); `test_every_grammar_wheel_is_in_the_register_and_the_lock__ING_121`
(`AssertionError: tree-sitter-python`). The override tests failed on `Policy.overrides` (new
API); their behaviour is shown red by the planted faults below. The hf-xet tests, written
second, were red before the exclusion: `test_hf_xet_overridden_out_of_both_locks__SEC_301`
(`assert ['no override...holds hf-xet'] == []`) and `test_hub_clients_import_without_hf_xet__SEC_301`
(`hf_xet` had an import spec). Passing at the red run, being new test-side code (the planted
faults prove them): `test_no_model_hub_import_in_src__ING_121`,
`test_no_unlisted_licence_in_locked_parser_packages__ING_122`,
`test_planted_pathspec_in_a_lock_fails_the_scan__ING_122`.

New or changed tests, all in `tests/tools/test_supply_chain.py` unless noted:
`test_parser_packages_pass_licence_scan__ING_121` (52 packages scanned and ok),
`test_parser_dependencies_are_declared_with_their_floors__ING_121`,
`test_no_unlisted_licence_in_locked_parser_packages__ING_122`,
`test_planted_pathspec_in_a_lock_fails_the_scan__ING_122`,
`test_licence_override_applies_only_to_its_package_and_version__SEC_301`,
`test_licence_override_reaches_the_environment_scan__SEC_301`,
`test_incomplete_licence_override_is_a_policy_error__SEC_301`,
`test_bundled_components_in_register_and_notice__SEC_301`,
`test_lxml_register_entry_is_no_longer_planned__SEC_302`, `test_grammar_wheels_load__ING_121`
(16 parametrised: all 15 grammars, `tsx` from `tree-sitter-typescript`, both PHP grammars, each
in the locked `tree-sitter` 0.27.0 with its ABI in range and a parser accepting it),
`test_every_grammar_wheel_is_in_the_register_and_the_lock__ING_121`,
`test_language_model_loads_without_pickle__ING_121`, `test_no_model_hub_import_in_src__ING_121`
(AST scan with planted files and a documented limit: a name built at run time passes),
`test_hf_xet_overridden_out_of_both_locks__SEC_301`, `test_hub_clients_import_without_hf_xet__SEC_301`;
changed: `test_licence_rules__SEC_301` (3 CNRI cases),
`test_policy_lists_match_the_specs__SEC_301__ING_122__TIR_282__SEC_302` (`CNRI-Python`),
and `tests/tools/test_lock_checks.py::test_runtime_closure_permissive__MOD_253` (passes the
version). All fast (slowest 0.21 s), unmarked.

## 7. Guard, test and mutant table (planted faults)

Run in scratch worktrees of HEAD with my files overlaid (`git worktree add --detach`, removed
afterwards), the main-tree interpreter, `pytest -n 0 -q tests/tools/test_supply_chain.py [files]
-k <selector>`. Each mutant is one change to the file named; "fails" names the test.

| # | Guard or branch | Mutant | Fails |
|---|---|---|---|
| F1 | override only at the named version | `if version != override.version:` to `if False:` | `test_licence_override_applies_only_to_its_package_and_version__SEC_301`, `test_licence_override_reaches_the_environment_scan__SEC_301` |
| F2 | override expression checked against `allow` | the override's tree verdict set to no reasons | the first of these (a `GPL-3.0-only` override accepted) |
| F3 | the scan passes `dist.version` | `version=None` | `test_licence_override_reaches_the_environment_scan__SEC_301` |
| F4 | an override never outranks a real expression | override checked before the expression | `test_licence_override_applies_only_to_its_package_and_version__SEC_301` |
| F5 | an override applies only to its own package | `overrides.get(name)` to the first override of any name | same |
| F6 | `CNRI-Python` in `allow` (D-115) | line removed from `policy.toml` | `test_licence_rules__SEC_301[...CNRI...]` (2), `test_policy_lists_match_the_specs__...`, `test_parser_packages_pass_licence_scan__ING_121` |
| F7 | the deny list wins over an override | deny check skipped for a name with an override | `test_licence_override_applies_only_to_its_package_and_version__SEC_301` |
| F8, F9 | hub scan sees `from huggingface_hub import` and a `from_pretrained` attribute | each branch disabled in the test's scan | `test_no_model_hub_import_in_src__ING_121` |
| R1 | `lxml` register entry names libiconv | "bundled libiconv (LGPL-2.1)," removed | `test_bundled_components_in_register_and_notice__SEC_301` |
| R2, R2b | D-117 sentence in NOTICE and in the register | `libgcc_s and` removed from the bundling sentence (the manylinux "links the system libgcc_s" mention remains) | same (fails only through the sentence check) |
| R3 | NOTICE names `regex`'s CNRI part | "CNRI Python 1.6 licence" to "CNRI licence" | same |
| R4 | NOTICE has a `lxml` entry | bullet renamed | same |
| R5 | register names musllinux with the runtime | "musllinux wheels" to "linux-musl wheels" | same |
| R6 | `lxml` is no longer `planned` | `planned = true` put back | `test_lxml_register_entry_is_no_longer_planned__SEC_302`, `test_register_covers_direct_dependencies__SEC_302` |
| R7 | every grammar wheel has an entry | `[tree-sitter-kotlin]` renamed | `test_every_grammar_wheel_is_in_the_register_and_the_lock__ING_121`, `test_register_covers_direct_dependencies__SEC_302` |
| R8, R8b | both projects exclude `hf-xet` | `exclude-dependencies` removed from the runtime, then the root, `pyproject.toml` | `test_hf_xet_overridden_out_of_both_locks__SEC_301` |
| R8c | the lock records the exclusion | `excludes = ["hf-xet"]` removed from `uv.lock` | same |
| R9 | the override names the locked version | `version = "5.15.2"` to `"5.15.1"` | `test_parser_packages_pass_licence_scan__ING_121`, `test_licence_override_applies_only_to_its_package_and_version__SEC_301` |
| R10, R11 | floors of `py3langid` and `lxml` | `>=0.3.0`, `>=6.1` | `test_parser_dependencies_are_declared_with_their_floors__ING_121` |

The first run of R2 and R3 passed (a bare mention elsewhere in the same entry satisfied the
component list); the sentence check and the `Python 1.6` component were added and both then
fail. Not mutated: `test_language_model_loads_without_pickle__ING_121` (the fault is an older
`py3langid` whose model is a pickle; R10 covers the floor that excludes it) and
`test_hub_clients_import_without_hf_xet__SEC_301`'s import half (needs an uninstalled
`tokenizers`); the `hf_xet` half failed before the exclusion (red run).

Error classes: the task adds no boundary that catches errors; `load_policy` raises
`PolicyError` for an incomplete `[licence_override]` entry (tested per field), which `main`
maps to exit 2 as for `[licence_unscanned]`.

Other callers of `evaluate` (step 6): `tests/tools/test_lock_checks.py` (fixed), the
`tests/tools/test_supply_chain_strict.py` calls (fixed names, no override involved; pass),
`licence_scan.main` (via `scan_environment`), `check_unscanned` (no version; an override does not
apply to a `[licence_unscanned]` package, by design).

## 8. Commands and results

* `uv lock`, `uv lock --upgrade-package packaging`, `uv build --wheel --out-dir
  plugin/runtime/wheels`, `uv lock --project plugin/runtime --upgrade-package retrellysrag`,
  `uv sync` (removed `hf-xet` from `.venv`); `uv lock --check` clean for both.
* `uv run python tools/supply_chain/lock_checks.py`: exit 0, "0 problems in 97 locked packages" (root lock) and "0 problems in 89 locked packages" (runtime lock). `register_check.py`: exit 0, "register: 0 problems". `licence_scan.py`: exit 0,
  "0 failures in 94 distributions and 1 packages no CI system installs".
* `uv run ruff check tools/supply_chain tests/tools` and `ruff format --check`: clean.
* `uv run pytest --suite docs --suite config -q`: 858 passed (includes `tests/tools`, the
  spec-parsing tests after the spec 03 edit). `uv run pytest --suite pipeline -q`: 344 passed.
  `uv run pytest tests/tools/test_supply_chain.py -n 0`: 103 passed.
  `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed (after the last file).
* Not run: the advisory audit (network), `uv run pytest` and `--serial` on Python 3.13, and 3.12
  (the coordinator runs them at the review unit).
* For the coordinator: `uv run python tools/supply_chain/advisory_audit.py` (lock now holds
  `lxml` 6.2.1, `pypdf` 7.2.0 and 52 new packages).

## 9. Requirement IDs covered

SEC-301 (override, CNRI, deny wins, bundled components in the register and NOTICE, `hf-xet`
excluded), SEC-302 (33 direct entries, `lxml` not planned, three release histories), ING-121
(52 packages scanned, 15 grammars load, language model without pickle, no hub import, floors),
ING-122 (`pathspec` still refused, no deny-list package in either lock), D-115, D-116, D-117,
D-118.

## 10. Deviations and assumptions, and items for the coordinator

1. `exclude-dependencies`, not `override-dependencies` (section 1): **D-118's wording needs a
   correction** (record, error correction allowed).
2. `uv lock` without `--upgrade`, `packaging` upgraded alone (section 2).
3. Runtime `pyproject.toml`: cutoff and exclusion only (section 5).
4. `tests/tools/test_lock_checks.py` edited (a caller of `evaluate`).
5. Refresh date 2026-12-12 and cutoff 2026-12-05 (the plan asks only for a cutoff on or after
   2026-11-30).
6. Floors: `>=<pick major.minor>,<next major>` (0.x: `<1`, `<0.1` for `striprtf` and
   `python-oxmsg`, `<0.20` for `ruamel.yaml`, `<0.24` for `tokenizers`); the plan names only
   `py3langid` and `lxml`.
7. Register entries other than the three new readings follow Task 2's section 13 with the
   locked version, upload date and wheel size substituted; where the locked release differs
   from the one Task 2 read (`pypdf`, `lxml`, `tree-sitter`, `charset-normalizer`) the note
   says the attestation of the later release was not re-read. Sizes are the macOS arm64 cp313
   wheel (`lxml`, `charset-normalizer`: the universal2 wheel; pure packages: the one wheel).
8. `ruamel.yaml`'s register key is quoted (`["ruamel.yaml"]`) because a bare dotted key is a
   nested table in TOML; the check normalises it to `ruamel-yaml`.
9. **Plan text citing the removed open point** (`docs/plans/2026-12-10-m1-p2-ingestion.md`,
   "New dependencies" table row for `tree-sitter` and Task 5's last test bullet) still says
   "spec 03 open point 1"; it should cite section 12 (rules in `.claude/rules/specs.md`). It is
   not in my file list; the coordinator changes it. The same plan text says "override
   `hf-xet`" (Task 5, second bullet): reads true.
10. Spec 03 edit: the spec stays `approved` by the rule for clarifications inside an approved
    decision; no `spec-reviewer` pass was run (the coordinator decides).

## 11. CH rows

CH-066 appended to `docs/changes.md`: `docs/specs/03-ingestion.md` (section 12, open points):
section 12 states the grammar wheel coverage, open point 1 removed and its answer; why: Task 2's
matrix, `test_grammar_wheels_load__ING_121`, this report. Proposed, not written: a correction row
for D-118's mechanism (item 1).
