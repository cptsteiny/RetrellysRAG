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
