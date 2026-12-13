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
