# M1 P2 fix batch FB-U2 (review unit U2, Task 5: parser dependencies)

Status: done, uncommitted. Review: `docs/plans/reviews/m1-p2-u2-dependencies.md` (Audit section). Decision:
D-119 (supersedes D-118). Not run, by instruction: the advisory audit, the full parallel and
serial runs, Python 3.12 (the coordinator runs them). Other agents' files in the tree
(storage, security, ingest) were not touched.

**One item for the owner or coordinator (found in item 1, not in the dispatch):** `hf-xet` 1.8.0's SBOM
lists the ICU4X crates (`icu_*`, `tinystr`, `yoke`, `zerofrom`, `zerotrie`, `zerovec` and their data
crates, 18 components) and `unicode-ident` under **Unicode-3.0**. Unlike `tokenizers`' `unicode-ident`
(item 6, build-time only), the ICU4X crates are runtime code (`url` -> `idna` -> `icu_*`). Unicode-3.0
is not on SEC-301's allow-list; D-116 accepted it for `pypdfium2`'s ICU only, and D-119 names only
`colored` and `option-ext`. I did not stop (the batch is independent of it), recorded the fact in the
`hf-xet` register entry (neutral wording, no claim of approval) and left NOTICE naming only the MPL
crates. SEC-301 says such a wheel "is added only by an owner decision"; a Unicode-3.0 decision (likely
the same acceptance as D-116) and a NOTICE line are needed before a release.

## Per finding

| Finding | Change | Red run | Planted fault (scratch worktree of HEAD, my files overlaid; `.venv/bin/python -m pytest -n 0 tests/tools/test_supply_chain.py tests/tools/test_lock_checks.py`) |
|---|---|---|---|
| D-119 (item 1) | `exclude-dependencies` removed from both `pyproject.toml`; `uv lock` and `uv lock --project plugin/runtime` (no `--upgrade`, cutoff unchanged): each lock gains only `hf-xet` 1.8.0 (7 wheels, sdist) and its marker-guarded edge from `huggingface-hub`, and loses `[manifest] excludes`. `uv sync --locked --no-build` installed it. `test_hf_xet_overridden_out_of_both_locks__SEC_301` and `test_hub_clients_import_without_hf_xet__SEC_301` removed (D-118's claim is gone); replaced by `test_hf_xet_is_locked_in_both_locks_with_its_crates_named__SEC_301` (neither project excludes or overrides it, neither lock records an exclusion, both hold it, each `[mpl_bundled]` wheel is locked). `policy.toml` gains `[mpl_bundled.colored]` and `[mpl_bundled.option-ext]` (`wheel`, `licence`, `condition`); `licence_scan.py` loads them (`Policy.mpl_bundled`, `PolicyError` per missing field); register entry `[hf-xet]` (release history read on deps.dev: 52 versions, none deprecated; owners from PyPI); NOTICE bullet; README section replaces the exclusion section. `test_no_model_hub_import_in_src__ING_121` stays (nothing imports a hub). | `test_policy_lists_match_the_specs...` (`AttributeError: 'Policy' object has no attribute 'mpl_bundled'`), `test_incomplete_mpl_bundled_entry_is_a_policy_error__SEC_301` (`KeyError: 'mpl_bundled'`), `test_bundled_components_in_register_and_notice__SEC_301`, `test_hf_xet_is_locked_in_both_locks_with_its_crates_named__SEC_301` (no `mpl_bundled`). The first two are API-new; behaviour red is the planted faults. | `colored` added to `mpl_approved`: fails `test_policy_lists_match_the_specs...` and `test_a_bundled_crate_name_does_not_approve_a_python_package__SEC_301`. `[mpl_bundled.option-ext]` renamed: fails the policy and incomplete-entry tests. Loader without field validation: fails `test_incomplete_mpl_bundled_entry...`. Loader ignoring the table: fails 2. Root `pyproject.toml` with `exclude-dependencies = ["hf-xet"]`, runtime one with a marker `override-dependencies`, runtime lock with `[manifest] excludes`, root lock package renamed: each fails `test_hf_xet_is_locked_in_both_locks...` (the last also 6 lock-check tests). `colored` removed from the hf-xet NOTICE bullet, `option-ext` from its register note: each fails `test_bundled_components_in_register_and_notice__SEC_301`. |
| U2-F2 | `check_first_party_requirements` in `lock_checks.py`, called by `check_runtime_project` (so `main` runs it): the `retrellysrag` package's `dependencies` in the runtime lock equal the root `[project] dependencies` by name and by whether a marker exists (uv normalises marker text). Message names the missing and extra packages and the rebuild commands. README step 2 says so. | `test_runtime_lock_package_requires_what_the_root_project_requires__PLG_168` on HEAD's `lock_checks.py`: `AssertionError: []` / `assert 0 == 1` (the planted stale lock, four packages removed from the package list and from `retrellysrag`'s requirements, produced no problem). | Call removed: fails the test. `locked == wanted` replaced by `True`, by `locked >= wanted`, by `locked <= wanted`: each fails it. Marker ignored (`False`): fails it. |
| U2-F3 (D-112) | The test matches whole component names (not preceded or followed by a letter, digit, `_` or `-`), components as list items outside parentheses, licence and decision words (`terms`) as whole words anywhere. The planted removal now edits the real register and NOTICE text (`_drop_item`) and runs the real `_missing`; two explicit edits of the real register text (the `PDFium (BSD-3-Clause), ` item and the `zlib` item) are asserted to be reported. `libXau`, `libXdmcp` (Pillow), `musl`, `pdfium-binaries` (pypdfium2) and `colored`, `option-ext` (hf-xet) added. | The new test red on HEAD data: `assert ['musl', 'pdfium-binaries'] == []` (register entry of pypdfium2), and NOTICE lacks libXau. | **The HEAD test passes on both removals** (`test_bundled_components_in_register_and_notice__SEC_301` from `git show HEAD:`, 1 passed each): register without `PDFium (BSD-3-Clause), `; register with `simdutf (MIT), zlib, brotli` changed to `simdutf (MIT), brotli`. **The new test fails on both** (1 failed each). Also fails on: NOTICE without `libXau`/`libXdmcp`, without `musl`, without `pdfium-binaries`. Helper faults: `_mask` returning the text (no parenthesis masking) and the whole-name pattern replaced by a substring: each fails the test. |
| U2-F4 | NOTICE: Pillow bullet names libXau and libXdmcp; pypdfium2 bullet and register entry name `musl` (MIT, musllinux build) and `pdfium-binaries` (MIT). | as F3 | as F3 |
| U2-F5 | NOTICE and register: "Wheels read for the GCC runtime: macOS (arm64, x86_64), Windows (amd64, arm64) and the x86_64 and aarch64 wheels of manylinux_2_17 and musllinux_1_2. Not read: the other locked wheels (android, i686, armv7l, ppc64le, s390x, riscv64, win32, wasm; no supported platform installs them)", the other musllinux wheels "very likely bundle the same runtime". The test requires both sentences in both texts. | as F3 | The `Not read:` sentence replaced in NOTICE, and in the register: each fails the test. |
| U2-F6 | Verified build-time only (below); recorded in the `tokenizers` register note. No runtime Unicode-3.0 in `tokenizers`. | n/a (evidence, no code) | n/a |
| U2-F7 | No change (below). | n/a | n/a |

### U2-F6 evidence

Read from the installed `tokenizers` 0.23.3 SBOM (`sboms/tokenizers-python.cyclonedx.json`, 127
crates), its dependency graph, not from memory. `unicode-ident` 1.0.24 has dependents `proc-macro2`
and `syn` (2.0.119, 3.0.4) only; their dependents are `quote`, the helper libraries (`darling_core`,
`derive_builder_core`, `pyo3-macros-backend`) and nine crates that are proc-macros by their nature
(`pyo3-macros`, `serde_derive`, `thiserror-impl`, `tokio-macros`, `futures-macro`, `monostate-impl`,
`derive_builder_macro`, `darling_macro`, `defmt-macros`). With those nine removed from the graph,
`unicode-ident`, `proc-macro2`, `syn` and `quote` are not reachable from the library root (script run
over the SBOM, result `False`). A proc-macro crate runs inside the compiler and is not linked into the
library. Limits: the SBOM does not flag proc-macro crates, so the nine names are my identification
(well known, not read from each `Cargo.toml`); `scope` is `required` for every crate. The same script on
`hf-xet`'s SBOM gives the same result for its `unicode-ident`; the ICU4X crates there are a separate
matter (top of this report).

### U2-F7: a minimum uv version

With the exclusion gone, the `[tool.uv]` settings left are `python-preference`, `exclude-newer`,
`no-build` (root) and `package`, `find-links` (runtime): none is recent. No `required-version` is set and
no test added. Not verified: which uv first writes `revision = 5` of `uv.lock` (present since M0), and what an older
uv does with it; I ran no older uv. PLG-161 states no minimum uv.

## Files changed

`pyproject.toml`, `plugin/runtime/pyproject.toml`, `uv.lock`, `plugin/runtime/uv.lock`,
`supply-chain/register.toml`, `supply-chain/policy.toml`, `supply-chain/README.md`, `NOTICE`,
`tools/supply_chain/licence_scan.py`, `tools/supply_chain/lock_checks.py`,
`tests/tools/test_supply_chain.py`, `tests/tools/test_lock_checks.py`.

## Design choices to check

* **`[mpl_bundled]`, not `[mpl_approved]`.** `colored` is also a PyPI package name; an entry in
  `mpl_approved` would approve an MPL-2.0 package of that name through the scan. The scan reads
  `hf-xet`'s own declared licence (`License-Expression: Apache-2.0`) and needs no entry, so the new
  table is a record (read, validated, tied to the locks, the register and NOTICE by tests), and the
  name-collision test fails if a crate name reaches `mpl_approved`. SEC-301 says the crates are "on that
  list too"; the list is the policy file's MPL handling, in a table of its own. If the coordinator wants
  one table, the cost is the collision above.
* **`hf-xet` register entry** is new (the package is transitive, so SEC-302 does not require it); it is
  where SEC-301 puts bundled components. `release_history_checked = true` rests on deps.dev's version list
  (52 versions, none deprecated) and PyPI's owner list; I did not read the OpenSSF malicious-packages
  repository for the exact name, and the entry does not claim it. `size_bytes` 3600947 is the macOS arm64
  wheel in the lock.
* **First-party requirement check compares names and marker presence only**, not specifiers (the lock
  does not hold them) and not extras (the package has none).

## Commands run and results

* `uv lock`; `uv lock --project plugin/runtime`; `uv sync --locked --no-build` (once, after the lock):
  hf-xet added to both locks, installed.
* `uv run pytest tests/tools -q`: 459 passed. `uv run pytest --suite docs -q`: 652 passed.
  `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed.
* `uv run python tools/supply_chain/lock_checks.py`, `register_check.py`, `licence_scan.py`: exit 0 each
  (0 problems in 98 root and 90 runtime packages, register 0 problems, licence scan 0 failures).
* `uv run ruff check tests/tools tools/supply_chain`: passed; `ruff format --check`: 30 files formatted.
* Not run: advisory audit, full parallel and serial runs, Python 3.12 (coordinator).

## Proposed CH rows

| Files | Change | Why |
|---|---|---|
| `pyproject.toml`, `plugin/runtime/pyproject.toml`, both `uv.lock`, `supply-chain/policy.toml` (`[mpl_bundled]`), `supply-chain/register.toml` (`hf-xet`, notes), `supply-chain/README.md`, `NOTICE`, `tools/supply_chain/licence_scan.py`, `lock_checks.py` | `hf-xet` back in both locks; its MPL-2.0 crates named in policy, register and NOTICE; the runtime lock's first-party requirements are checked against `[project] dependencies`; bundled-component test matches whole names; NOTICE adds libXau, libXdmcp, musl, pdfium-binaries and the wheels read for the GCC runtime | D-119; U2-F2 to U2-F6 (`docs/plans/reviews/m1-p2-u2-dependencies.md`) |

---

# Round 2: D-120 (bundled permissive licences), uncommitted

Files changed this round: `supply-chain/register.toml`, `NOTICE`, `tests/tools/test_supply_chain.py`
(no `src/` or `tools/` code). Round 1's commit is 44e1058.

## Two things for the owner (not accepted by D-120; I named neither in NOTICE)

1. **`tree-sitter` 0.27.0 (direct, runtime) compiles in ICU-derived UTF headers under Unicode-DFS-2016.**
   Upstream's `lib/src/unicode/LICENSE` at tag v0.27.0 opens "COPYRIGHT AND PERMISSION NOTICE (ICU 58 and
   later)", "Copyright 1991-2019 Unicode, Inc." (the Unicode-DFS-2016 text, with the ICU licence among its
   third-party notices). The wheel carries only the MIT `LICENSE`, so this was read from upstream by web
   fetch (a summarising fetch, not byte-exact), not from the wheel. Unicode-DFS-2016 is not in D-120's list;
   it is a different text from Unicode-3.0. Of the 14 grammar wheels I read the `RECORD` of four (python, sql,
   cpp, kotlin): generated parser, `binding.c`, queries and the MIT `LICENSE`, no third-party component; the
   other ten were not read.
2. **`ruff` 0.17.5 (dev group, root lock only, not in the runtime lock, never in a bundle)** has crates
   under MPL-2.0 (`colored`, `option-ext`, `version-ranges`), WTFPL (`terminfo`) and Unicode-DFS-2016
   (`ruff_unicode_names2`), runtime-linked in its binary. Recorded as fact in the `ruff` register note; it
   matters only if the wheel is ever shipped.

## What I read, per locked wheel that carries a native library

Method: the CycloneDX SBOMs in the installed wheels' `dist-info/sboms/` (macOS arm64, Python 3.13); each
component's licence expression evaluated against the allow-list, then against the allow-list plus D-120's four
licences; run-time reachability from the SBOM's dependency graph with the crates that depend on `proc-macro2`,
`syn` or `quote` cut out (a proc-macro crate is not linked). Limits: only the installed platform's wheel was
read; the SBOM does not flag proc-macro crates, so "build-time only" is the graph reading, not a read of each
`Cargo.toml`; `scope: excluded` components (all `target-lexicon`, Apache-2.0 WITH LLVM-exception) are not
shipped and are not named.

| Wheel (in the runtime lock) | Read | Result | Where recorded |
|---|---|---|---|
| `hf-xet` 1.8.0 | SBOM, 243 crates | 18 crates under Unicode-3.0 (ICU4X; three are proc-macros), `colored` and `option-ext` (MPL-2.0, D-119); `unicode-ident` build-time only; every other crate on the allow-list or with an allowed OR side (Unlicense OR MIT, Apache-2.0 OR BSL-1.0 OR MIT, `aws-lc-sys` ISC and others) | register note names all 18; NOTICE bullet names all 18 |
| `pydantic-core` 2.50.4 (via `pydantic`, via `mcp`) | SBOM, 101 crates | 19 ICU4X crates (v1.5) under Unicode-3.0, 4 of them proc-macros; `unicode-ident` 1.0.12 is Unicode-DFS-2016 (not in D-120) but build-time only, so it is not in the library | **new register entry** (release history from deps.dev: 165 versions, none deprecated); new NOTICE bullet |
| `cryptography` 50.0.2 (via `mcp` -> PyJWT `crypto`) | Rust SBOM (39 crates) and `sboms/sbom.json` | links OpenSSL 4.0.3 statically (allow-list licence, Apache-2.0: the SBOM gives no licence; upstream `LICENSE.txt` at tag openssl-4.0.3 read by web fetch); no Rust crate outside the allow-list is linked | `cryptography` register note (its entry stays `planned`); new NOTICE bullet. Other platforms' SBOMs not read |
| `tokenizers` 0.23.3 | SBOM, 127 crates | nothing to name: runtime crates are all on the allow-list or have an allowed OR side; `unicode-ident` build-time only (U2-F6) | `tokenizers` register note |
| `rpds-py` 2026.9.1 (via `jsonschema`, `referencing`) | SBOM, 17 crates | nothing to name: `unicode-ident` build-time only, `target-lexicon` excluded | this report only (no register entry exists; none added) |
| `tree-sitter` 0.27.0 and 4 of 14 grammars | wheel contents, dist-info licences, upstream `lib/src/unicode/LICENSE` | see owner item 1 | not recorded (owner decision first) |
| `pypdfium2`, `Pillow`, `numpy`, `lxml`, `regex` | earlier decisions D-107, D-108, D-115 to D-117 | unchanged | unchanged |
| `cffi`, `psutil`, `PyYAML`, `pywin32` | not read this round | allow-list package licences; their bundled native libraries (for example libffi in cffi's wheels) are under allow-list licences and are outside the four licences you named; not named in NOTICE | none |

## Per item

1. **hf-xet**: register note now lists the 18 crates by name and says which are proc-macros, that
   `unicode-ident` is build-time and `target-lexicon` excluded, and that no other licence is outside the
   allow-list; NOTICE names the 18 under D-120 beside the D-119 MPL crates.
2. **Other wheels**: table above; new `[pydantic-core]` register entry, new NOTICE bullets `pydantic-core` and
   `cryptography`, notes on `tokenizers`, `cryptography` (replacing "bundled version and Rust crates' licences
   were not verified") and `ruff`.
3. **Tests** (`tests/tools/test_supply_chain.py`):
   * `BUNDLED_COMPONENTS` and `BUNDLED_TERMS` gain `hf-xet` (the 18 crates, `Unicode-3.0`, `D-120`),
     `pydantic-core` (the 19 crates) and `cryptography` (`OpenSSL`, `Apache-2.0`, `D-120`). Whole-name matching
     treats `_` and `-` as part of a name, so `yoke` is not satisfied by `yoke-derive`, nor `icu_normalizer` by
     `icu_normalizer_data`. The existing planted removal (every occurrence of each component, in register and in
     NOTICE, against the real `_missing`) runs for all of them; an explicit edit of the real text drops the
     `yoke` item of the `hf-xet` and `pydantic-core` register and NOTICE text and expects `['yoke']`.
   * New `test_wheel_sbom_components_are_named_in_register_and_notice__SEC_301`: reads the SBOMs of the
     installed wheels that are in the runtime lock; every component whose only licence is Unicode-3.0 must be
     named (whole name) in its wheel's register entry and NOTICE bullet, and every MPL-2.0 one must also be in
     `policy.mpl_bundled` for that wheel. It asserts that `hf-xet` and `pydantic-core` SBOMs were found (so it
     cannot pass on an empty read), and plants a pure Unicode-3.0 crate, a name that only starts a named one
     (`yoke-derives`), an unnamed MPL-2.0 crate, a named MPL crate under the wrong wheel, and a compound
     `unicode-ident` expression that must not be flagged. Limit (in its docstring): single plain licences only,
     the installed platform's SBOM only.

## Red run

New tests against the committed 44e1058 register and NOTICE (scratch worktree, new test file overlaid,
`-k "bundled or sbom"`): `test_bundled_components_in_register_and_notice__SEC_301` fails with `AssertionError:
register entry of hf-xet` (`assert ['icu_collect...es_data', ...] == []`, 19 items), and
`test_wheel_sbom_components_are_named_in_register_and_notice__SEC_301` fails with `KeyError: 'pydantic-core'`
(no register entry). 2 failed, 2 passed.

## Planted faults (scratch worktree of HEAD with this round's files overlaid; `.venv/bin/python -m pytest -n 0 tests/tools/test_supply_chain.py`; base: 105 passed)

| Fault | Result |
|---|---|
| hf-xet register: the `yoke` item removed (`yoke-derive` stays) | bundled-components and SBOM tests fail |
| hf-xet NOTICE: `zerotrie` removed; `potential_utf` removed | each fails both |
| pydantic-core NOTICE: `icu_locid_transform_data` removed; the bullet renamed | each fails both |
| pydantic-core register: `icu_provider_macros` removed in its one list but not in the later "proc-macros" sentence | **passes** (the name is still in the entry); removed everywhere: both fail |
| cryptography NOTICE: `OpenSSL` removed | bundled-components test fails (the SBOM test does not read OpenSSL, which has no licence in its SBOM) |
| cryptography register: `OpenSSL` removed everywhere | bundled-components test fails |
| hf-xet register: "named by D-120" reworded without `D-120` | bundled-components test fails (the term check) |

## Commands

`uv run pytest tests/tools -q`: 460 passed; `uv run pytest --suite docs -q`: 653 passed;
`tests/docs/test_publishable.py -n 0`: 167 passed; `lock_checks.py`, `register_check.py`, `licence_scan.py`:
exit 0; `ruff check` and `ruff format --check` clean. Not run: the full runs, Python 3.12, the advisory audit.

## Incident (no effect on the result)

My first mutation script of this round failed to `cd` into the scratch worktree and so applied its edits to
`NOTICE` and `supply-chain/register.toml` in the working tree, and ran the tests there. I restored both
files from the scratch worktree's copies, taken before any mutation, and checked them byte for byte
against the pre-mutation versions; the final test runs above are after the restore. No other file was touched.

## Proposed CH row

| Files | Change | Why |
|---|---|---|
| `supply-chain/register.toml` (`hf-xet`, `pydantic-core`, `cryptography`, `tokenizers`, `ruff`), `NOTICE`, `tests/tools/test_supply_chain.py` | The ICU4X crates under Unicode-3.0 in `hf-xet` and `pydantic-core` and the OpenSSL of `cryptography` are named in their register entries and NOTICE; the bundled-components test covers them and reads the wheels' SBOMs | D-120 |

---

# Round 3: D-121 (tree-sitter's ICU-derived headers; the other 10 grammar wheels), uncommitted

Files changed this round: `supply-chain/register.toml`, `NOTICE`, `tests/tools/test_supply_chain.py`.
Round 2 is committed (364e831).

## What I read

* **`tree-sitter` 0.27.0.** Upstream tag v0.27.0, `lib/src/unicode/` (directory listing and `LICENSE`, both by
  web fetch, which summarises): the files are `ICU_SHA`, `LICENSE`, `README.md`, `ptypes.h`, `umachine.h`,
  `urename.h`, `utf.h`, `utf8.h`, `utf16.h`. `LICENSE` opens with the ICU 58 and later notice (Unicode-DFS-2016)
  and then carries ICU's whole third-party list (the older ICU licence, word-break dictionary data, the time
  zone database, Google double-conversion); none of that data is among the six headers, so only the notice
  applies to what is compiled. The wheel's own dist-info holds only the MIT `LICENSE`. That the headers reach
  the binary rests on upstream's source (the lexer decodes UTF-8 and UTF-16 with them); I did not read it out of
  the compiled library (`strings` on the installed binary found no ICU or Unicode text).
* **The 10 grammar wheels not read before** (bash, c, c-sharp, go, java, javascript, php, ruby, rust,
  typescript), macOS arm64 wheels as installed: each `RECORD` lists only the dist-info files, `__init__.py`
  and `__init__.pyi`, `py.typed`, `binding.c`, `_binding.abi3.so` and query files (`*.scm`); each `LICENSE` is
  the MIT text; `binding.c` of all 14 grammars includes `Python.h` and nothing else. **No third-party
  component in any of them, so nothing under D-120 or D-121 to name and nothing outside them (no stop).**
  The other four (python, sql, cpp, kotlin) were read in round 2 to the same result. Limit: the `.so` files
  were not read, and only the macOS wheels; a grammar's compiled `parser.c` and scanner come from its own
  repository and are not in the wheel as source.

## Changes

* `[tree-sitter]` register note names the six headers (`ptypes.h`, `umachine.h`, `urename.h`, `utf.h`,
  `utf8.h`, `utf16.h`), their licence (Unicode-DFS-2016, ICU 58 and later), D-121, the licence-text duty of a
  release bundle, and the limit above; NOTICE has a `tree-sitter` bullet.
* Each of the 14 grammar register notes records the read (RECORD, licence, `binding.c`; "no third-party
  component bundled").
* Tests:
  * `BUNDLED_COMPONENTS` and `BUNDLED_TERMS` gain `tree-sitter` (`ICU`, the six header names;
    `Unicode-DFS-2016`, `D-121`). Whole-name matching keeps `utf.h`, `utf8.h` and `utf16.h` distinct; the
    existing planted removal (every occurrence of each name, in register and in NOTICE, against the real
    `_missing`) covers them. Names are written outside parentheses, which the check masks.
  * New `test_grammar_wheels_bundle_no_third_party_component__SEC_301`: for each of the 14 installed grammar
    wheels, every file of the wheel matches the allowed set (`grammar_wheel_extras`), the licence is the MIT
    text, `binding.c` includes `Python.h` alone, and its register note says it was read. It asserts all 14 were
    found (cannot pass on an empty read) and plants a vendored `utf8.h` and a stray `libicu.so` in a file list.
    Limit (docstring): the compiled library's contents are not read.

## Red run

New tests against the committed round-2 tree (scratch worktree `fbu2r3wt`, new test file overlaid):
`test_bundled_components_in_register_and_notice__SEC_301` fails with `NOTICE has no entry for tree-sitter`;
`test_grammar_wheels_bundle_no_third_party_component__SEC_301` fails with `AssertionError: tree-sitter-sql`
(`'no third-party component bundled'` is not in its note). 2 failed, 2 passed.

## Planted faults

Scratch worktree of HEAD with this round's files overlaid; `pwd` and the repository top level were checked
before every mutation (the script exits when they are not the worktree's); base 106 passed;
`.venv/bin/python -m pytest -n 0 tests/tools/test_supply_chain.py`.

| Fault | Result |
|---|---|
| register note: `utf8.h` renamed everywhere | bundled-components test fails |
| NOTICE: `umachine.h` renamed; ` utf.h,` removed (`utf8.h`, `utf16.h` stay) | each fails the test |
| NOTICE `tree-sitter` bullet renamed | fails |
| register: "named by D-121" reworded; `Unicode-DFS-2016` altered everywhere; `ICU` altered everywhere | each fails |
| a grammar note's "no third-party component bundled" reworded | grammar test fails |

The main tree was not touched by any mutation (checked with `git status`).

## Commands

`uv run pytest tests/tools -q`: 461 passed. `uv run pytest --suite docs -q`: 654 passed.
`lock_checks.py`, `register_check.py`, `licence_scan.py`: exit 0. `ruff check` and `ruff format --check`
clean. `tests/docs/test_publishable.py`: run after this file was written (below). Not run: the full runs,
Python 3.12, the advisory audit.

## Proposed CH row

| Files | Change | Why |
|---|---|---|
| `supply-chain/register.toml` (`tree-sitter` and the 14 grammar entries), `NOTICE`, `tests/tools/test_supply_chain.py` | `tree-sitter`'s ICU-derived UTF headers (Unicode-DFS-2016) named in its register entry and NOTICE; the 14 grammar wheels recorded as read with no third-party component; tests cover both | D-121 |

---

# Round 4: FBU2-F1 to F5 against the invariant, uncommitted

Review: `docs/plans/reviews/m1-p2-u2-dependencies.md`, "Re-review FB-U2" and "Audit of the
re-review" (the invariant and its case list). Decisions: D-120 to D-123 (CH-075). Files changed this
round: `tests/tools/test_supply_chain.py`, `tests/tools/test_lock_checks.py`,
`tools/supply_chain/lock_checks.py`, `supply-chain/register.toml` (new `[pywin32]` entry), `NOTICE`
(new `pywin32` bullet). Not changed: the locks, `.venv`, `policy.toml`, `licence_scan.py`, any spec.
Other agents' files (config, model, security, ingest) were not touched.

## Stop item for the owner (FBU2-F2: a pywin32 file outside D-120 to D-123)

Read from the `pywin32` 312 cp313 win_amd64 wheel (downloaded from PyPI, hash checked against the
lock, read as a zip; nothing run): besides `adodbapi` (LGPL-2.1) and `scintilla.dll` (the Scintilla
licence), two files of the wheel carry notices that are neither on the allow-list nor covered by D-120
to D-123:

| File | Notice |
|---|---|
| `pythonwin/pywin/framework/stdin.py` (Pythonwin's interactive-window helper) | a short permissive notice of its author: permission to copy, use, modify, sell and distribute, provided the copyright notice appears in all copies; no warranty |
| `win32comext/axscript/demos/client/wsh/registry.pys` (a demo script) | a Microsoft sample-code notice: a royalty-free right to use, modify, reproduce and distribute, provided Microsoft has no warranty, obligations or liability |

Both are permissive and ask for no source or copyleft terms; neither is a native library or a crate,
and the project never imports either. As told, I did not accept or name them: the `pywin32` register
note records them as with the owner, and NOTICE does not name them. Options: (a) accept them under
D-120's terms as a permissive notice (one line in a new decision; name them in the register entry and
NOTICE); (b) treat per-file notices of a package's own source files as part of that package (not a
"bundled component"), recorded in the register entry only; (c) investigate excluding `pywin32` (D-122
rejected that). Recommendation: (b), since D-120's subject is a native library or a compiled crate,
with (a) as the fallback if the owner reads "component" widely. The rest of round 4 does not depend on
the answer.

Other per-file notices read in the wheel, all on the allow-list: the `isapi` package and one COM demo
(the MIT-CMU notice form, holder name aside), a COM demo (BSD-3-Clause), a file adapted from
`pywin32-ctypes` (BSD-3-Clause), `win32timezone` (under pywin32's terms), the GitHub syntax stylesheet
in the HTML help (MIT); licence files: `win32`, `com`, `pythonwin` (BSD-3-Clause), the MAPI stub
library (MIT), Pythonwin's IDLE code (the PSF licence stack: PSF, BeOpen, CNRI, CWI; PSF and
CNRI-Python are on the allow-list, the two older parts belong to the same CPython licence stack that
SEC-301's "PSF" names). The `isapi/README.txt` licence file holds no licence text. Not read: the win32
and win_arm64 wheels and the cp312 wheel.

## The invariant, case by case

| Case (audit) | Where it is met | Test (and planted fault it fails on, below) |
|---|---|---|
| A crate under GPL, LGPL, WTFPL, no licence, `MIT AND GPL`, each failing | `bundled_licence_problems` evaluates every SBOM component's expression (several licence entries read as AND; `OR` takes the best side, `AND` the worst, `WITH` is one identifier); anything not on the allow-list, not one of D-120/D-121's licences, not an MPL-2.0 crate in `mpl_bundled` for that wheel and not a decided licence of that component fails, as does no licence, a licence name without an SPDX id, or an unparsable expression | `test_bundled_licence_cases__SEC_301[gpl, lgpl, wtfpl, no-licence, licence-name-only, mit-and-gpl, gpl-or-lgpl, gpl-with-exception, apache-with-other-exception, unparsable, several-entries-one-gpl, mpl-not-in-mpl-bundled, excluded-scope-gpl, decided-licence-elsewhere]` |
| Unicode-DFS-2016, BSL-1.0 and the others of D-120 and D-121 named or failing | `NAMED_LICENCES` (Unicode-3.0, Unicode-DFS-2016, BSL-1.0, Unlicense, Apache-2.0 WITH LLVM-exception), each checked to appear in SEC-301's row; such a component must be named (whole name, outside parentheses) in its wheel's register entry and NOTICE bullet, and the text must carry the licence id that made it named; an allowed side of an `OR` passes unnamed | `[<licence>-unnamed]` fail and `[<licence>-named]` pass for all five; `[unicode-and-mit-unnamed]`, `[allowed-side-of-or]`, `[bsl-or-mit]`, `[allow-list-crate]`; `test_bundled_licence_graph_and_decisions__SEC_301` (name without its licence fails); `test_wheel_sbom_components_are_named_in_register_and_notice__SEC_301` (real SBOMs, SEC-301 row) |
| Every runtime Rust wheel with its SBOM required | `RUST_WHEELS` = `hf-xet`, `pydantic-core`, `tokenizers`, `cryptography`, `rpds-py`; each must be in the runtime lock, installed and carry a non-empty SBOM; any installed runtime wheel whose `WHEEL` generator is maturin and that the set does not list fails ("any other the lock holds") | `test_every_runtime_rust_wheel_carries_an_sbom__SEC_301` (plants: each wheel's SBOM emptied, each wheel uninstalled, a new maturin wheel, `rpds-py` gone from the lock) |
| Grammar wheels with the Windows `.pyd` and the POSIX `.so` names | `GRAMMAR_WHEEL_FILES` allows `_binding(?:\.[\w.-]+)?\.(?:so|pyd)` | `test_grammar_wheels_bundle_no_third_party_component__SEC_301`: clean list now holds `_binding.abi3.so`, `_binding.pyd`, `_binding.cp313-win_amd64.pyd` and a backslash path; `_binding.dll` and `_other.pyd` stay extras |
| `pywin32`'s `adodbapi` and Scintilla named | `[pywin32]` register entry and NOTICE bullet (D-122): `adodbapi` (LGPL-2.1, source offer), `scintilla.dll` (the Scintilla licence); `pywin32` has no SBOM, so its licence files are pinned: `PYWIN32_LICENCE_FILES` (the eight files under `dist-info/licenses`, each with a marker of its text, at version 312) | `test_bundled_components_in_register_and_notice__SEC_301` (`pywin32` components `adodbapi`, `scintilla.dll`; terms `LGPL-2.1`, `Scintilla licence`, `source offer`, `D-122`; the planted removal of each item against the real text); `test_pywin32_bundled_licences_are_the_ones_read__SEC_301` (on Windows the installed wheel's licence files; everywhere the planted new file, changed text, dropped file, new version) |
| An extra on a root dependency caught | `check_first_party_requirements` compares (name, extras normalised per PEP 685, marker presence); the message shows `name[extras]` | `test_first_party_requirements_compare_extras__PLG_168`: root `mcp[cli]` against a plain lock, a lock `mcp[cli]` against a plain root, different extras, same extras in another order, case and separator (pass), extra with a marker |
| Earlier cases kept | whole-name matching; `[mpl_bundled]` not approving a PyPI name; the `hf-xet` MPL crates; the GCC runtime; planted removals on the real text; and the old SBOM test's clause that `colored` under another wheel is not covered | E1 to E6 below; `colored` under `pydantic-core` in `test_bundled_licence_graph_and_decisions__SEC_301` |

Beyond the case list, the new check also covers what the SBOMs actually hold: `scope: excluded`
components (not named, but their licence must still be accepted); `unicode-ident` (`BUILD_TIME_CRATES`)
is unnamed only while the SBOM's graph does not reach it from the root once `proc-macro2`, `syn`,
`quote` and every crate depending on them are cut, and its licence must still be accepted; Pillow's
D-116 libraries in its SBOM (`DECIDED_COMPONENTS`: FreeType `FTL`, libjpeg-turbo `IJG`, libtiff
`libtiff`, libxcb and libXau `X11`, each only for `pillow`); components with no licence in the SBOM but
read by hand (`READ_LICENCES`: OpenSSL 4.0.3 in `cryptography`'s `sbom.json` as Apache-2.0; libXau
1.0.9-3.el8 in Pillow's Linux `auditwheel` SBOM as X11; another version fails); Pillow's FriBiDi and
libimagequant (`NOT_IN_WHEEL`: pass while no wheel file name shows them); the wheel itself in
`auditwheel`'s SBOM (skipped; the licence scan reads it).

### What was read on the other platforms

The test reads the SBOMs of the wheels installed where it runs, so CI's Windows and Linux jobs read
their own wheels. To know before CI does, I downloaded (from the lock's URLs, sha256 checked, read as
zips, deleted afterwards; about 80 MB) the win_amd64, manylinux x86_64 and manylinux aarch64 wheels of
`hf-xet`, `pydantic-core`, `tokenizers`, `cryptography`, `rpds-py`, Pillow, `cffi`, PyYAML, the
`pywin32` win_amd64 wheel, and the manylinux x86_64 wheel of every other runtime package with native
code (charset-normalizer, lxml, numpy, psutil, pypdfium2, regex, tree-sitter and the 14 grammars). Run
over those (scratch script, `bundled_licence_problems` and `pywin32_licence_problems` from the test
module): 0 problems on each platform; the maturin-built wheels are exactly the five. Findings: the
only SBOM beyond the macOS set is Pillow's Linux `auditwheel.cdx.json` (libXau with no licence, now in
`READ_LICENCES`); `hf-xet`'s and `tokenizers`' Windows SBOMs add Windows crates under MIT or Apache-2.0;
`cffi` (MIT-0, libffi linked in) and PyYAML (MIT) carry no other licence file. Not read: the cp312 wheels
(CI runs 3.12 too; the abi3 wheels are the same file, the others very likely carry the same crate set),
macOS x86_64, and the Windows wheels of the packages without an SBOM other than `pywin32`, `cffi` and
PyYAML.

### D-123

Checked against D-123: every component outside the allow-list that the SBOMs and licence files show is
named (hf-xet's MPL and ICU4X crates, pydantic-core's ICU4X crates, tree-sitter's headers, Pillow's and
pypdfium2's D-116 lists, and now `pywin32`'s two), except the two pywin32 files of the stop item. Nothing
already named was removed (OpenSSL, an allow-list component, stays in `cryptography`'s bullet), and no
allow-list crate was added.

## Red run

Run before the code and data changes, after the test changes (`uv run pytest -n 0 -q
tests/tools/test_supply_chain.py tests/tools/test_lock_checks.py`): 3 failed, 198 passed.

* `test_bundled_components_in_register_and_notice__SEC_301`: `KeyError: 'pywin32'` (no register entry).
* `test_grammar_wheels_bundle_no_third_party_component__SEC_301`: `AssertionError: assert
  ['tree_sitter..._binding.pyd'] == []` (2 items: `_binding.pyd` and its backslash form).
* `test_first_party_requirements_compare_extras__PLG_168`: `ValueError: not enough values to unpack
  (expected 1, got 0)` at the root `mcp[cli]` case (HEAD's check returned no problem).

The SBOM and Rust-wheel tests passed on the real data from the start (the data were right; the gap was
the check). Behaviour red for FBU2-F3: the round's case list run through HEAD's `sbom_naming_problems`
(scratch worktree of HEAD, the new test module loaded beside it): it returns `[]` for 18 of the 22
cases that must fail (all but the unnamed Unicode-3.0, the prefix name and the two MPL cases). For the
Rust-wheel requirement, HEAD's test asserted only `{"hf-xet", "pydantic-core"} <= set(sboms)`, so a
missing `tokenizers`, `cryptography` or `rpds-py` SBOM passed it (read, not run).

## Planted faults

Scratch worktree of HEAD (`git worktree add --detach`), this round's five files copied in before each
fault and restored from `git show HEAD:` after it; the script checks `pwd` and the repository top level
before every mutation and stops if they are not the worktree's; command `.venv/bin/python -m pytest -n 0
-q tests/tools/test_supply_chain.py tests/tools/test_lock_checks.py`; baseline 201 passed. The faults in
the test file change the check itself (the SBOM, Rust-wheel, pywin32 and grammar checks live there, as
the earlier rounds' did).

| Fault | Result |
|---|---|
| F1a: grammar pattern back to `_binding\.[\w.-]+\.(?:so\|pyd)` | grammar test fails |
| F1b: any extension after `_binding` | grammar test fails (`_binding.dll`) |
| F2a: NOTICE `bundle adodbapi (LGPL-2.1),` loses the name, `adodbapi` kept in the source-offer sentence | **passes** (the name is still in the bullet, outside parentheses; same limit as round 2's `icu_provider_macros`) |
| F2a2: `adodbapi` removed from every place in the NOTICE bullet | bundled-components test fails |
| F2b: register `scintilla.dll` renamed `scintilla` | bundled-components test fails |
| F2c: NOTICE drops "a source offer" | bundled-components test fails |
| F2d: NOTICE `pywin32` bullet no longer a bullet | bundled-components test fails |
| F2e: unread pywin32 licence files ignored | pywin32 test fails |
| F2f: pywin32 licence text no longer compared | pywin32 test fails |
| F3g: `OR` takes the worst side | real-SBOM test and `[allowed-side-of-or]`, `[bsl-or-mit]` fail |
| F3h: `AND` takes the best part | `[mit-and-gpl]`, `[several-entries-one-gpl]`, `[unicode-and-mit-unnamed]`, graph test fail |
| F3i: `scope: excluded` skips the licence check | `[excluded-scope-gpl]` fails |
| F3j: D-120/D-121 licences treated as allow-list | the five `-unnamed` cases, `[prefix-of-a-named-crate]`, `[unicode-and-mit-unnamed]`, graph test fail |
| F3k: build-time crate skipped without the graph | graph test fails |
| F3l: `READ_LICENCES` at any version | graph test fails |
| F3m: `DECIDED_COMPONENTS` for any wheel | `[decided-licence-elsewhere]`, graph test fail |
| F3n: no licence read as MIT | `[no-licence]`, graph test fail |
| F3o: a licence name without an id read as MIT | `[licence-name-only]` fails |
| F3p: `mpl_bundled` for any wheel | graph test fails |
| F3q: NOTICE drops `zerotrie` (hf-xet) | bundled-components and real-SBOM tests fail; HEAD's two tests (from git) against the same NOTICE: both fail too |
| F3r: the licence term no longer required with the name | graph test fails (it passed before the "name without its licence" assertion was added; added, re-run) |
| F3s: `WITH` ignored (base identifier only) | `[Apache-2.0 WITH LLVM-exception-unnamed]`, `[apache-with-other-exception]` fail |
| F3t: unparsable expression skipped | `[unparsable]` fails |
| F3u: `NOT_IN_WHEEL` file check off | graph test fails |
| F3v: every component skipped as "the wheel itself" | 22 cases and the graph test fail |
| F3w: the wheel-itself skip removed | graph test fails |
| Rw: SBOM component count not checked | Rust-wheel test fails |
| Rx: maturin wheels not listed not checked | Rust-wheel test fails |
| Ry: "installed" not checked | Rust-wheel test fails |
| F5a: extras ignored | extras test fails |
| F5b: extras not normalised | extras test fails |
| F5c: root extras not parsed | extras test fails |
| F5d: lock extras not read | extras test fails |
| F5e: root marker dropped | extras test and U2-F2's test fail |
| E1: hf-xet NOTICE loses the `yoke` item (`yoke-derive` stays) | bundled-components and real-SBOM tests fail |
| E2: `colored` added to `[mpl_approved]` | policy-list test and `test_a_bundled_crate_name_does_not_approve_a_python_package__SEC_301` fail |
| E3: NOTICE drops `colored` | bundled-components and real-SBOM tests fail |
| E4: pypdfium2 NOTICE "Not read:" reworded | bundled-components test fails |
| E5: register drops the `PDFium (BSD-3-Clause), ` item | bundled-components test fails |
| E6: a grammar note's "no third-party component bundled" reworded | grammar test fails |

Incident (no effect on results): E2 edits `policy.toml`, which my restore list did not yet hold, so E3
to E6 first ran with E2 still planted (each showed E2's two failures in addition). I restored
`policy.toml` from `git show HEAD:`, added it to the restore list and re-ran E3 to E6; the table shows
the clean runs. The F-series ran before E2. The main tree was never mutated (`git status` checked).

## Guards added

| Guard | Test | Mutant it fails on |
|---|---|---|
| Accepted-licence evaluation per component (`_licence_verdict`, `bundled_licence_problems`) | `test_bundled_licence_cases__SEC_301` | F3g, F3h, F3i, F3j, F3n, F3o, F3s, F3t, F3v |
| Naming with the licence id | graph test, cases `-unnamed` | F3j, F3r |
| Build-time only by the graph | graph test | F3k |
| Decided and read licences bound to wheel (and version) | graph test, `[decided-licence-elsewhere]` | F3l, F3m, F3p |
| Not-in-wheel only while no file shows it | graph test | F3u |
| Rust wheels' SBOMs required, unknown maturin wheel | Rust-wheel test | Rw, Rx, Ry |
| pywin32 licence files pinned | pywin32 test | F2e, F2f |
| Grammar `.pyd` | grammar test | F1a, F1b |
| Extras compared | extras test | F5a to F5e |

## Clauses of the rewritten SBOM test

`test_wheel_sbom_components_are_named_in_register_and_notice__SEC_301` keeps its name; its old helper
`sbom_naming_problems` is replaced by `bundled_licence_problems`. Each old clause and where it is now:
SBOMs of `hf-xet` and `pydantic-core` found (same test); real SBOMs give no problem (same test); a pure
Unicode-3.0 crate unnamed fails (`[Unicode-3.0-unnamed]`); a name that only extends a named one does
not count (`[prefix-of-a-named-crate]`); an unnamed MPL-2.0 crate fails (`[mpl-not-in-mpl-bundled]`,
`[mpl-in-mpl-bundled-unnamed]`); a named `mpl_bundled` crate passes (`[mpl-in-mpl-bundled-named]`); the
compound `unicode-ident` is not flagged (now: only while build-time by the graph, graph test); `colored`
under another wheel fails (graph test). HEAD's test was run against F3q and fails on it, as the new
one does.

## Commands and results (Python 3.13, `.venv`)

* `uv run pytest tests/tools -q`: 497 passed.
* `uv run pytest --suite docs -q`: 690 passed.
* `uv run python tools/supply_chain/lock_checks.py`: exit 0 (0 problems in 90 locked packages);
  `register_check.py`: exit 0 (0 problems); `licence_scan.py`: exit 0 (0 failures in 95 distributions
  and 1 package no CI system installs).
* `uv run ruff check tests/tools tools/supply_chain`: passed; `uv run ruff format --check`: 30 files
  formatted.
* New tests' call times: at most 0.19 s each (`--durations`).
* `uv run pytest tests/docs/test_publishable.py -n 0`: run after this report was written (reply).
* Not run, as other agents work in the tree: the full parallel and serial runs and Python 3.12 (the
  coordinator runs them). The advisory audit was not run (network; no dependency changed).

## Deviations and assumptions

* **The stop item** above: the rest of the round was finished, as it does not depend on the answer.
* **Checks in the test file.** The SBOM, Rust-wheel and pywin32 checks are test helpers, as the round 2
  and 3 checks were; no script in `tools/supply_chain/` runs them, so they run in CI through pytest only.
* **Several licence entries on one component** are read as AND (CycloneDX does not say; the stricter
  reading). Pillow's `libjpeg / libjpeg-turbo` (`IJG`, `BSD-3-Clause`) passes because `IJG` is decided for
  it under D-116.
* **D-116 libraries by licence id.** `DECIDED_COMPONENTS` maps Pillow's SBOM entries to the licence ids
  its SBOM gives (`FTL`, `IJG`, `libtiff`, `X11`), read as the licences D-116 accepted ("FreeType
  License", "IJG", "libtiff licence", "X11 licences" in the register entry).
* **`scope: excluded` and build-time crates** are not named (D-123 names bundled components; neither is
  in the library), but their licence must still be accepted. The build-time reading rests on the cut of
  the proc-macro toolchain (a runtime crate that depends on `syn` would be cut too); only names in
  `BUILD_TIME_CRATES` get it.
* **pywin32 register entry.** New (the package is transitive; SEC-301 puts bundled components there).
  `release_history_checked = true` rests on PyPI's release list (20 releases with files since 301, none
  yanked) and an OSV query (one advisory, fixed in 301; no malicious-package entry); `licence = "PSF-2.0"`
  from the `License: PSF` field and classifier; `size_bytes` the cp313 win_amd64 wheel, as `pywinpty`'s is.
* **Downloads.** About 80 MB of wheels from PyPI to the session scratch directory, read as zips, removed.
  Not a model or dataset, and nothing installed.

## Proposed CH row

| Files | Change | Why |
|---|---|---|
| `supply-chain/register.toml` (`pywin32`), `NOTICE` (`pywin32`), `tools/supply_chain/lock_checks.py`, `tests/tools/test_supply_chain.py`, `tests/tools/test_lock_checks.py` | `pywin32`'s `adodbapi` and `scintilla.dll` named; every SBOM component's licence of the installed runtime wheels is evaluated against the allow-list, D-120 to D-122 and the decided components; each runtime Rust wheel's SBOM is required; `pywin32`'s licence files are pinned; the grammar-wheel check accepts Windows `_binding.pyd`; the first-party requirement check compares extras | D-122, D-123; FBU2-F1 to F5 (`docs/plans/reviews/m1-p2-u2-dependencies.md`) |

## Round 5

Task: FB-U2 round 5, R4-F1 to R4-F4 as the audit of the re-review of round 4 states
(`docs/plans/reviews/m1-p2-u2-dependencies.md`), plus S2 of
`docs/specs/reviews/p2-impl-ch066-ch078.md` (second pass: ING-246's wheel matrix). Files changed:
`tests/tools/test_supply_chain.py`, `supply-chain/register.toml`, `supply-chain/policy.toml`,
`NOTICE`. No download; only installed files under `.venv` were read. Python 3.13.

### Licence files read (R4-F1)

Runtime wheels with compiled code and no SBOM, found by the installed files (`.so`, `.pyd`,
`.dylib`, `.dll`) and no `sboms/` entry: `numpy`, `lxml`, `psutil`, `cffi`, `PyYAML`, `regex`,
`charset-normalizer`, `tree-sitter`, and, read by their own tests, `pywin32`, `pypdfium2` (licence
override names its version) and the 14 grammar wheels (their test reads every installed wheel's file
list and `LICENSE`). Licence files of the eight read now, each at the version the runtime lock
holds:

| Wheel | Version | What the licence files show |
|---|---|---|
| numpy | 2.5.5 | 17 files: BSD-3-Clause, 0BSD, MIT, Zlib, CC0-1.0, Highway (Apache-2.0 or BSD-3-Clause), numpy/random (NCSA or BSD-3-Clause), and the GCC runtime text (D-107). Nothing outside the allow-list and D-107 |
| lxml | 6.2.1 | BSD-3-Clause; PSF code; zlib, libiconv (LGPL-2.1, D-108), libxml2, libxslt, libexslt (MIT). `LICENSES.txt` names `test.py` (GPL) of the source distribution; the wheel holds no `test.py` |
| psutil | 7.2.2 | BSD-3-Clause |
| regex | 2026.12.2 | Apache-2.0 and CNRI-Python (D-115) |
| charset-normalizer | 3.5.3 | MIT |
| tree-sitter | 0.27.0 | MIT |
| cffi | 2.1.1 | MIT-0 (libffi is MIT) |
| PyYAML | 6.0.4 | MIT |

No licence outside the allow-list and D-107, D-108, D-115 to D-124, so no stop item.

Where it is recorded: `licence_files_read = "<version>"` in the register entry of `numpy`, `lxml`,
`psutil`, `regex`, `charset-normalizer` and `tree-sitter` (a sentence in each note says what was
read; `psutil` had no note). `cffi` and `PyYAML` are transitive and have no register entry, and an
entry needs `release_history_checked = true`, which I could not honestly set without reading their
release history (no network): their versions are in a new `[licence_files_read]` table of
`supply-chain/policy.toml`, read by the test only (`load_policy` ignores unknown tables). The test
refuses a wheel recorded in both places.

Test `test_licence_files_of_wheels_without_an_sbom_are_read_at_the_locked_version__SEC_301`
(helper `licence_files_read_problems`): each of the eight is recorded, locked, and locked at exactly
the recorded version (two versions fail); a record for a wheel outside the set fails; an installed
runtime wheel with compiled code and no SBOM that nothing reads fails (a new native wheel in a
refresh). It runs on the wheels installed on each CI system.

### Red run (before any fix)

`uv run pytest -n 0 -q tests/tools/test_supply_chain.py -k "named_like_its_wheel or
allow_list_component_is_not_named or record_the_wheels_read or licence_files_of_wheels"`: 4 failed.

* `test_a_component_named_like_its_wheel_is_checked__SEC_301`: `assert []` for a GPL crate named
  `hf-xet` in `hf-xet`'s SBOM (behaviour: the name skip let it through).
* `test_an_allow_list_component_is_not_named_in_notice__SEC_301`: `assert '- cryptography
  (Apache-2.0 OR BSD-3-Clause), ... OpenSSL (Apache-2.0) statically. Decision D-120.' == ''`.
* `test_register_notes_record_the_wheels_read_on_each_platform__SEC_302`: `'Only the macOS arm64
  wheel was read' not in ...` failed.
* `test_licence_files_of_wheels_without_an_sbom_are_read_at_the_locked_version__SEC_301`: 8 problems,
  first `cffi: no licence_files_read version recorded`.

The grammar-matrix test (below) passes on the real locks from the start; its red is the planted
removal of a wheel from the real lock (G1, G1b).

### The fixes

* R4-F2: `_is_root` skips a component only when its `bom-ref` or `purl` equals the SBOM's
  `metadata.component`; the name skip is gone. The real SBOMs still pass: the `tokenizers` and
  `hf-xet` crates (Apache-2.0) are now checked. The auditwheel case of the graph test now gives
  the SBOM its root. Limit: the shape of Pillow's Linux `auditwheel.cdx.json` (whether its root is
  also listed in `components`, and with which `bom-ref` or `purl`) was not read this round; if the
  Linux root is listed with neither the root's `bom-ref` nor its `purl`, the Linux CI job reports it
  as "no licence" and the match key needs widening. This is CI evidence to read on the first push.
* R4-F3: the NOTICE `cryptography` bullet is removed (D-123); the test tables
  `BUNDLED_COMPONENTS` and `BUNDLED_TERMS` lose `cryptography`; `READ_LICENCES` keeps OpenSSL 4.0.3
  (the SBOM has no licence for it). The register note keeps what was read and now says NOTICE does
  not name it (D-123). New test `test_an_allow_list_component_is_not_named_in_notice__SEC_301`.
* R4-F4: the `cryptography` note lists the platforms read (macOS arm64, win_amd64, manylinux x86_64
  and aarch64, all cp311-abi3) and those not read; the Pillow note records the Linux
  `auditwheel.cdx.json` and its libXau 1.0.9-3.el8 (read as X11), the platforms read and not read.
  Test `test_register_notes_record_the_wheels_read_on_each_platform__SEC_302`. The statements come
  from round 4's reading (above, "What was read on the other platforms"); I did not re-read those
  wheels (no download).

### ING-246 wheel matrix (coordinator's addition)

`test_every_grammar_has_a_locked_wheel_for_each_platform_and_python__ING_246` (runtime lock and
root lock): for each of the 14 grammar wheels (15 grammars: TSX is in `tree-sitter-typescript`),
the lock holds a wheel for Windows x64 (`win_amd64`), macOS arm64 (`macosx_*_arm64` or
`universal2`), Linux x64 (`manylinux*_x86_64`) and Linux arm64 (`manylinux*_aarch64`; `musllinux`
does not count) on Python 3.12 and 3.13 (`cpXY-abi3` counts for every version from X.Y, `py3-none`
for all, `cp312-cp312` and `cp313-cp313` for their own). Helper `grammar_wheel_gaps(lock_text)`.
Planted in the test: for each platform, `tree-sitter-go`'s wheel lines for that platform removed
from a copy of the lock text (exactly that platform's two gaps reported); a lock of cp313-only
wheels (every platform lacks 3.12); helper cases for abi3, cp311, py3, musllinux and macOS x86_64.

### Planted faults (scratch worktree of HEAD, unique name, removed after)

The four changed files copied in, the two locks restored from `git show HEAD:` after each fault;
command `.venv/bin/python -m pytest -n 0 -q tests/tools/test_supply_chain.py -k <the test>`;
baseline 147 passed. Each row: the fault, then the result.

| Fault | Result |
|---|---|
| F1a: runtime lock `numpy` 2.5.5 to 2.5.6 | licence-files test fails |
| F1b: `lxml`'s `licence_files_read` removed | licence-files test fails |
| F1c: `cffi` removed from the policy table | licence-files test fails |
| F1d: helper ignores the locked version | licence-files test fails (its planted bump, per wheel) |
| F1e: helper ignores a native wheel nobody reads | licence-files test fails |
| F1f: helper allows a second locked version | licence-files test fails |
| F2: root skip also by name | named-like-its-wheel test fails |
| F2b: any component named like the wheel skipped | named-like-its-wheel test fails |
| F2c: nothing skipped | named-like-its-wheel and graph tests fail (the auditwheel root) |
| F3: NOTICE `cryptography` bullet restored | NOTICE test fails |
| F3b: register note says "accepted and named under D-120" | NOTICE test fails |
| F4a: `cryptography` note back to "only macOS arm64" | notes test fails |
| F4b: Pillow note loses `auditwheel.cdx.json` | notes test fails (the first version of the check passed this fault, since the word `auditwheel` was in the note twice; the check now requires the file name) |
| F4c: Pillow note loses its "Not read" sentence | notes test fails |
| G1: real runtime lock, `tree_sitter_go` win_amd64 wheel removed | matrix test fails (`[runtime]`) |
| G1b: real root lock, `tree_sitter_kotlin` macOS arm64 wheel removed | matrix test fails (`[root]`) |
| G2: abi3 wheel counts for its own Python only | matrix test fails (both) |
| G3: musllinux counted as Linux x64 | matrix test fails (both) |
| G4: platform ignored | matrix test fails (both) |
| G5: Python version ignored | passed at first (the grammar wheels are abi3); the cp313-only lock case was added, now the matrix test fails (both) |

Changed tests: `test_bundled_components_in_register_and_notice__SEC_301` loses the
`cryptography` rows (D-123); the test no longer checks a clause that D-123 removed, and the other
packages' clauses keep their faults (the earlier rounds' F3q, E1 to E6 are unchanged in code).
`test_bundled_licence_graph_and_decisions__SEC_301`'s auditwheel case now has a root (F2c fails it).

### Commands and results (Python 3.13)

* `uv run pytest tests/tools`: 503 passed (497 before, plus 6: four new tests and the matrix test
  with two parameters).
* `uv run python tools/supply_chain/lock_checks.py`, `register_check.py`, `licence_scan.py`: exit 0
  each (0 problems in 90 locked packages; register 0 problems; 0 failures in 95 distributions and 1
  package no CI system installs).
* `uv run ruff check tests/tools tools/supply_chain`: passed; `uv run ruff format --check`: 30 files
  formatted (the new tests were reformatted once).
* `uv run pytest tests/docs/test_publishable.py -n 0`: 167 passed.
* Not run: the full parallel and serial runs and Python 3.12 (another agent works in the tree; the
  coordinator runs them). New tests run in under 0.4 s each.

### Deviations and assumptions

* **"Every runtime wheel with no SBOM"** read as the wheels with compiled code (the audit's list),
  not the roughly 70 pure-Python wheels, which bundle no compiled library. A pure-Python wheel that
  vendors another package's code is not covered; the licence scan reads its declared licence.
* **Where the version is recorded.** A register field for wheels with an entry; `policy.toml`
  `[licence_files_read]` for `cffi` and `PyYAML` (no register entry, see above). The register's own
  checks do not know the new field.
* **Grammars, `pypdfium2`, `pywin32`** are not in the set; each is read by another test (named above).
* **Linux auditwheel root**: see R4-F2 above; unread this round, CI evidence needed.
* **The `-derive` crates** of the R4-F3 minor text were not touched (the audit names OpenSSL only).

### Proposed CH row

| Files | Change | Why |
|---|---|---|
| `supply-chain/register.toml`, `supply-chain/policy.toml`, `NOTICE`, `tests/tools/test_supply_chain.py` | `licence_files_read` version per runtime wheel with compiled code and no SBOM, compared with the runtime lock; only the SBOM root is skipped in the licence check; the `cryptography` bullet leaves NOTICE (OpenSSL, Apache-2.0); the `cryptography` and Pillow notes record the platforms read; a test that each grammar wheel has a locked wheel for each supported platform and Python | R4-F1 to R4-F4 (`docs/plans/reviews/m1-p2-u2-dependencies.md`), D-123; ING-246 (S2 of `docs/specs/reviews/p2-impl-ch066-ch078.md`) |
