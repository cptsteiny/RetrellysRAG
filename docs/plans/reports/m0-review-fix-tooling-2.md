# M0 review fix unit "tooling": second fix round (FT-F1 to FT-F6)

Re-review: `docs/plans/reviews/m0-fix-tooling-review.md`. Each finding got a failing test first
(confirmed failing on the old code), then the smallest fix. Nothing was committed. `uv lock`,
`uv sync`, `uv add`, the live advisory audit and the end-to-end launcher test were not run.

## Per finding

| Finding | Test (fails on old code) | Fix |
|---|---|---|
| FT-F1 major | `test_ci_workflow_check_refuses_a_bypassed_gate__RDM_104__RDM_105` gained 26 mutated workflows (`_key_mutations`): step `shell` (echo and bash), step `env` (`PYTEST_ADDOPTS`), step `working-directory`, step `with` on a run step, `push` `branches` and `paths`, `pull_request` `types`, `workflow_dispatch` inputs, an extra trigger, job `timeout-minutes`, `needs`, `container`, `permissions`, `runs-on: [self-hosted]`, job env with `PYTEST_ADDOPTS`, an unknown name or `UV_PYTHON` removed, top env `PYTEST_ADDOPTS`, `defaults` shell and working-directory, an unknown top-level key, widened `permissions`, `max-parallel`, `fail-fast` removed, an unknown step key. 26 failed before the fix; the real workflow still passes. | `workflow_problems` in `tests/tools/test_ci_workflow.py` now allows a fixed key set at each level: top `name, on, permissions, defaults, env, jobs`; job `name, runs-on, strategy, env, steps`; test-job strategy `fail-fast` (must be false) and `matrix`; step `name, uses, run, with`. Triggers are limited to `push`, `pull_request`, `workflow_dispatch` and must be empty. `permissions`, `defaults`, the top env and each job env must equal the real values exactly (`UV_PYTHON_PREFERENCE`, `PYTHONUTF8`, `UV_PYTHON`), so `PYTEST_ADDOPTS` or any other name fails. The supply-chain job must run on `ubuntu-latest` with no strategy. |
| FT-F2 | `test_first_party_exemption_needs_a_relative_wheels_path_and_no_sdist__SEC_300__PLG_032` (11 cases: off-host URL, URL with hash, `../` path, absolute path, subdirectory, backslash path, non-wheel file, no wheels, mixed path and URL, sdist with off-host URL, sdist by path) and `test_first_party_exemption_refuses_another_registry_or_name__SEC_300`. Each must be reported by `check_hashes`, `check_sources` or `check_runtime_matches_root`. 11 failed before. | `is_first_party_wheel` in `tools/supply_chain/_sc_common.py` is structural: name in `FIRST_PARTY_PACKAGES`, `source == {registry = "wheels"}`, no `sdist`, at least one wheel, every wheel `{path}` only, a bare `*.whl` file name with no `/`, `\`, `..`. A non-conforming entry is checked as an ordinary package and fails. I did not add the reviewer's "dependency edges resolve to lock packages" part (not in the task). |
| FT-F4 | `test_runtime_never_installs_or_execs_fetched_code__SEC_305`: 22 new violation files; `test_runtime_scan_allows_legitimate_code__SEC_305` gained literal `sys.path +=`, `.extend`, reads of `sys.path`, `re` alias, `model.eval()`, `subprocess` alias with a non-install command. Run against the old scanner (from git HEAD), 19 of the 37 violation files were missed; the new one finds all 37. | `scan_runtime_code_loading` in `tests/tools/test_supply_chain.py` resolves import aliases (`import_aliases`, `qualified`) and matches the resolved name. New: `from runpy import ...`, `import runpy [as r]` (the import itself), aliased `run_path`/`run_module`, aliased `import_module` and importlib loaders, `sys.path.extend`, `sys.path += ...`, slice assignment and plain assignment to `sys.path` (computed values only; literal lists stay allowed), aliased `sys`/`from sys import path`, `site.addsitedir` (also aliased), `builtins.exec/eval/__import__`, aliased `subprocess` calls with pip or install. |
| FT-F5 | `test_map_row_check_finds_planted_errors__RDM_203` gained 10 rows: skipped, xfail, run-time `pytest.skip`, nested function, module-level helper, method of a `Test*` class (must pass), method helper, name defined twice, module with a skipping `pytestmark`, a file pytest does not collect. | `tools/trace_check.py`: the walk in `_collect` is split into `_tests` (collectable tests with skip state), plus `pytest_files` and `collectable_tests`; behaviour of the trace check is unchanged (still `untested: 2`, STO-197 and STO-198). `map_row_problems` in `tests/docs/test_roadmap_rules.py` now uses them. A map target may be `file::name` or `file::Class::method`. The real map still has 0 bad rows. |
| FT-F3 | none (documentation) | `supply-chain/README.md`: states that the exemption is structural, that `plugin/runtime/wheels/` is git-ignored (a clean checkout has no wheel and `--locked` fails until `uv build --wheel --out-dir plugin/runtime/wheels` is run), and that the version stays `0.1.0.dev0`, so a persistent environment keeps the wheel it first installed until the version changes. The deferral itself (a requirement, milestone and exit test) is untouched; it awaits the owner. |
| FT-F6 | Offline probes, uv 0.13.9, in a scratch project under the scratchpad (a hand-built local `fpkg` wheel, the same `[tool.uv]` as the runtime project, `--offline`, scratch cache and venv, no download) | Launcher unchanged. Results below. |

## FT-F6 results

`--no-config` is not safe here, so it is not added.

| Probe | Result |
|---|---|
| default config, `find-links = ["wheels"]` in `[tool.uv]` | resolves, installs, lock records `registry = "wheels"` |
| same with `--no-config` | fails: `fpkg was not found in the cache` (the project's `find-links` is dropped, so the first-party wheel cannot be found). `--no-config` does drop `[tool.uv]` settings |
| `--locked --no-config`, with or without `UV_FIND_LINKS` | fails (`needs to be updated`, or the unsatisfiable error): it would break the launcher |
| `--locked`, default config, `UV_FIND_LINKS` pointing at a decoy directory holding a same-name same-version wheel with different content, fresh venv | the lock is accepted unchanged and the project's wheel is installed (`X = 1`, not the decoy). The recorded path wins |
| `--locked`, `UV_CONFIG_FILE` with a decoy `find-links` | fails (`lockfile needs to be updated`): fails closed |
| unlocked (no `--locked`) run with `UV_FIND_LINKS` | the decoy wins and the lock is rewritten (the launcher always passes `--locked`, so this is not reachable) |

So the earlier reason (`--no-config` ignores `[tool.uv]`) is confirmed, and `UV_FIND_LINKS` and
`UV_CONFIG_FILE` do not substitute a wheel under `--locked` in this probe. Not covered: a decoy
wheel placed inside `plugin/runtime/wheels/` itself (the git-ignored directory; same trust as the
checkout), and uv versions other than 0.13.9.

## Commands and results

| Command | Result |
|---|---|
| `uv run pytest -q tests/tools tests/plugin` | exit 0, 235 passed, 1 deselected (the end-to-end launcher test, marked manual) |
| `uv run ruff check` | exit 0, all checks passed |
| `uv run ruff format --check` | exit 0, 189 files already formatted |
| `uv run pytest -q tests/docs` (extra) | 22 passed, 2 failed: `test_m0_plan_maps_exactly_the_m0_ids__RDM_203` and `test_m0_order_of_work__RDM_210`, the known spec 02 (in review) failures, unrelated to this change |
| `uv run python tools/trace_check.py --milestone M0` (extra) | `untested: 2` (STO-197, STO-198), as before |

## Deviations and assumptions

- FT-F5 required editing `tests/docs/test_roadmap_rules.py`, outside the directories listed for
  this task. The finding names that file, so I changed it, and only `map_row_problems`, its
  planted-error test and the imports.
- `tools/trace_check.py` was refactored (no behaviour change) to share the test-collection rule.
  `pytest_files` is not named `test_*` so pytest does not collect it from the importing module.
- The CI check allows `with` only on `uses` steps and does not constrain its keys (the real
  workflow has none). A `with:` on `actions/checkout` such as `ref:` would pass. Say so if it
  should be refused too.
- `UV_PYTHON` job env is compared as a string (`${{ matrix.python }}` and `"3.13"`).
- The SEC-305 scan flags any `import runpy`, even without a call, as the reviewer suggested.
- The existing README "Lock refresh date" and the lock were not touched.
