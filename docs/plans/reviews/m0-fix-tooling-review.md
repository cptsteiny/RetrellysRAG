# Re-review: M0 review fix unit "tooling, launcher, CI and the plan map" (commit 6ba329c)

Reviewer: adversarial, read-only. Scope: Tasks 1 to 4, 26, 27 and the Requirement map; findings R4-F1 to F14 and
R3-F4, F9, F12, F13, F18, F19, F20. Probe scripts were run from `tests/_review_fix_tooling/` (deleted afterwards);
no project file was changed. Real uv 0.13.9 was used offline for the launcher check only. The live advisory audit and
the end-to-end launcher test were not run. I ran `tests/tools`, `tests/plugin`, `tests/docs` and
`tests/test_milestone_scope.py` (221 passed; the two expected spec 02 failures only).

Counts: 0 blockers, 1 major, 4 minor, 1 unverified (6 findings). The blocker R4-F1 is fixed (see "Checked and sound").

---

## FT-F1 The CI workflow check still accepts a workflow that disables a gate

- **Severity:** major (R4-F3 was "the test passes with every gate disabled"; most routes are closed, four remain)
- **Status:** confirmed at parser level (probe called `workflow_problems` on mutated copies of `ci.yml`). That GitHub then skips the gate was not run on a runner.
- **Requirement:** RDM-104 ("CI fails on ..."), RDM-105 ("CI runs it"), SEC-300, SEC-304; R4-F3, R3-F20.
- **Where:** `tests/tools/test_ci_workflow.py:158-197` (`workflow_problems`): it forbids `if` and `continue-on-error` on jobs and steps, matches the `run` lines exactly, and checks the matrix. It looks at no other key of a step, a job or the workflow.
- **Scenario:** Each of these edits leaves `workflow_problems(...) == []`:
  1. `shell: echo {0}` added to the "Advisory audit" step. GitHub's custom-shell form runs `echo <script path>`, so the exact `run:` line is never executed and the step is green.
  2. `env: PYTEST_ADDOPTS: --collect-only` (or `-k nomatch --co`) on the "Tests" step, on the job, or at the top of the file. The `run:` line is unchanged and the suite is only collected.
  3. `push: branches: [never-used]` or `pull_request: types: [closed]`. The check on triggers only tests that the keys `push` and `pull_request` exist, so CI stops running on ordinary pushes and pull requests.
  4. `defaults.run.shell` changed, a job `container`, `needs`, `timeout-minutes: 1`, and a `runs-on: [self-hosted]` for the supply-chain job were also accepted (these are less direct: some make the job fail or wait rather than skip).
- **Evidence:** the twelve mutations I tried (step shell, step env, step working-directory, push branches, pull_request types, job timeout, job env, defaults shell, needs, top-level env, container, self-hosted) were all `ACCEPTED`. The 14 mutations in `_mutations()` do not include any of them.
- **Suggested fix:** Allow only a fixed set of keys per step (`name`, `uses`, `run`, and `with`/`env` only where the expected workflow has them), per job and per workflow, and require `on.push` and `on.pull_request` to be empty. Reject any other key, so a new bypass key fails closed.

## FT-F2 The first-party exemption is wider than the documented one

- **Severity:** minor
- **Status:** confirmed (probe)
- **Requirement:** SEC-300 ("pinned ... with hashes"), PLG-032; R4-F5, R4-F7. `supply-chain/README.md` says the exception is the wheel "found through `find-links = ["wheels"]` and recorded by path only".
- **Where:** `tools/supply_chain/_sc_common.py:35-40` (`is_first_party_wheel`: name `retrellysrag` plus `source.registry == "wheels"`), used by `lock_checks.py:213`, `:232`, `:277`, `:346`, and by the audit and licence scan through `registry_packages`.
- **Scenario:** The exempt entry is skipped by the hash, source, cutoff and root-comparison checks whatever its artifacts are. A runtime lock whose `retrellysrag` entry holds `wheels = [{ url = "https://evil.example/retrellysrag-0.1.0.dev0-py3-none-any.whl" }]`, a `sdist` with an off-host URL, or `{ path = "../../../tmp/retrellysrag-...whl" }` passes `check_lock`, `check_runtime_matches_root` and `check_runtime_project`. uv would not write that for a find-links directory, but the tool exists to catch hand edits and a changed index.
- **Evidence:** probe on a copy of the real runtime lock: baseline `[]`; evil URL wheel `[]`; path outside `wheels/` `[]`; evil sdist `[]`; an extra dependency edge to a package that is in no lock `[]`.
- **Suggested fix:** Make the exemption structural: the entry must have no `sdist`, every wheel must be `{path}` only with a bare file name (no `/`, `..`, `url` or `hash`), and its dependencies must resolve to packages of the lock.

## FT-F3 R4-F5 is stated honestly in the README, but the deferral has no home and the limit is not fully stated

- **Severity:** minor
- **Status:** confirmed (grep of the specs, roadmap and plan)
- **Requirement:** PLG-032 and SEC-300 as written (unconditional "holds hashes"); the project rule "a deferral gets its own requirement, milestone and exit test" (memory `deferred-work-needs-a-milestone`); D-047.
- **Where:** `supply-chain/README.md` ("Limit of the runtime lock in M0 (owner decision pending)"); `tools/supply_chain/_sc_common.py:25-31`; `docs/specs/11-plugin-and-cli.md` PLG-032 (unchanged); `docs/specs/16-roadmap.md` and the plan (no mention of `FIRST_PARTY_PACKAGES`, `find-links` or an unhashed wheel).
- **Scenario:** The README says "M1 replaces the wheel with the PyPI release (D-047) ... and the exception is then removed". D-047 says the package is published on PyPI; it does not say the runtime lock moves to it in M1. No M1 requirement, plan item or test fails if the exception stays, so the "limit" can outlive M1. PLG-032 and SEC-300 still read as met. The README also leaves out two facts the earlier review recorded (R4-F5): `plugin/runtime/wheels/` is git-ignored, so a clean checkout has no wheel and `--locked` fails; and the version stays `0.1.0.dev0`, so a persistent venv keeps the first-built wheel.
- **Evidence:** `grep` for `FIRST_PARTY`, `first-party wheel`, `find-links`, `unhashed` over the roadmap, spec 11 and the plan finds nothing; only the README, the tool and tests carry the exception. The narrow wording itself ("names that one package ... refuses any other unhashed or non-PyPI package") is accurate (but see FT-F2). The note printed on every `lock_checks.py` run is honest.
- **Suggested fix:** Record the exception under spec 11's open points (or a decision) with an M1 requirement and an exit test that `FIRST_PARTY_PACKAGES` is empty and the runtime lock has no `registry = "wheels"` entry; add the two missing facts to the README paragraph.

## FT-F4 The SEC-305 scan still misses easy variants of the constructs R3-F13 named

- **Severity:** minor
- **Status:** confirmed (probe on `scan_runtime_code_loading`)
- **Requirement:** SEC-305 ("never `exec`s or imports code fetched from the network or the data home"); R3-F13.
- **Where:** `tests/tools/test_supply_chain.py:458-477` (`_loads_code_from_path`) and `:480-517`.
- **Scenario:** The scan matches by call name and, for `run_path`/`run_module`, requires the receiver to be the bare name `runpy`; for `sys.path` it recognises only `insert` and `append`. Not found: `from runpy import run_path; run_path(p)`, `import runpy as r; r.run_path(p)`, `sys.path.extend([...])`, `sys.path += [...]`, `sys.path[0:0] = [...]`, `site.addsitedir(home)`, `from importlib import import_module as im; im(n)` outside `engine/`, `builtins.exec(s)`. Found: the exact forms the review listed, `exec_module`, `SourceFileLoader`, pip through `sys.executable`.
- **Evidence:** probe output, eight `MISSED` and three `FOUND` of eleven variants.
- **Suggested fix:** Resolve import aliases (`from X import y as z`) before matching, treat `sys.path` mutation by any method, augmented assignment or slice assignment as a path change, and flag any import of `runpy`, `site.addsitedir` and `builtins` outside a short allow-list.

## FT-F5 The plan-map check accepts a skipped test, a helper and a nested function

- **Severity:** minor (no row is wrong today; the guard is weaker than its test name says)
- **Status:** confirmed (probe)
- **Requirement:** RDM-203 ("names a real test"), RDM-100; R3-F4.
- **Where:** `tests/docs/test_roadmap_rules.py:190-218` (`map_row_problems`): `ast.walk` collects every function in the file and only checks that the name contains the ID.
- **Scenario:** A map row pointing at `x/test_a.py::helper__MST_003`, at a function nested inside a test, or at a test under `@pytest.mark.skip` returns no problem. The trace check (R4-F8) is strict about the same things, the map check is not.
- **Evidence:** probe with a file holding a skipped `test_a__MST_001`, a nested `inner__MST_002` and a module-level `helper__MST_003`: `map_row_problems` returned `[]` for all three rows. An independent check of all 219 current rows (module-level `test*` function or `Test*` method, defined once, not skipped by `trace_check`'s own rules, ID in the name, file collected by pytest) found 0 bad rows, so the 19 corrected rows are right and no other row is wrong.
- **Suggested fix:** Reuse `trace_check`'s notion of a collectable, unskipped test in `map_row_problems`, and add the three planted cases to `test_map_row_check_finds_planted_errors__RDM_203`.

## FT-F6 The reason given for not adding `--no-config` is itself unverified

- **Severity:** minor
- **Status:** unverified
- **Requirement:** PLG-032 ("`--locked`"), SEC-300; R4-F13.
- **Where:** `plugin/bin/retrellys:53-58`; `docs/plans/reports/m0-review-fix-tooling.md` (R4-F13 row).
- **Scenario:** The report says `--no-config` would also ignore `[tool.uv]` of the runtime `pyproject.toml`, so a user's or directory's `uv.toml`, `UV_CONFIG_FILE`, `UV_FIND_LINKS`, `UV_INDEX_URL`, `UV_ENV_FILE` and `UV_NO_PROJECT` still reach uv. With the first-party wheel recorded without a hash (FT-F3), `UV_FIND_LINKS` can add a second directory that holds a wheel of the same name and version.
- **Evidence:** not run. `uv run --help` (0.13.9) lists these as `[env: ...]` variables, so they are real inputs.
- **What would settle it:** an offline run of `uv run --offline --locked --no-config --project plugin/runtime ...` against a scratch copy of the runtime project, to see whether `no-build`, `find-links` and `exclude-newer` are still honoured, and one with `UV_FIND_LINKS` pointing at a decoy directory.

---

## Per-finding verdict on the fixed items

| Finding | Fixed? | Does the new test fail on the old code? |
|---|---|---|
| R4-F1 (blocker) | Yes. Real uv, offline, with a wrapper that stops at the final call: with `UV_PYTHON_PREFERENCE=only-managed` and no plugin variable the data-home call now succeeds and the final call is reached with the cache venv. | Yes. The fake now refuses `--managed-python` with the preference set, and the old `unset` came after the data-home call, so `returncode != 0`. |
| R4-F2, R4-F13 (`UV_PYTHON`, `UV_NO_SYNC`, `UV_FROZEN`) | Yes, both branches; checked with real uv: none of the variables reach either call. | Yes. The test asserts the recorded `UV_*` set of every call is a subset of `{UV_PROJECT_ENVIRONMENT}`, so removing any one name from the `unset` fails it. |
| R4-F3, R3-F20 | Mostly (FT-F1). | Yes for the 14 mutations. |
| R4-F4 | Yes: both locks under the lock checks, the licence scan and the audit; the runtime lock is compared with the root lock and with `plugin/runtime/pyproject.toml`. | Yes (the tool crashed on the runtime lock before). |
| R4-F5 | Documented, narrowly in name but not in structure (FT-F2) and not tracked (FT-F3). | n/a |
| R4-F6, R3-F12 | Yes. A missing `upload-time`, a cutoff within 7 days of the earlier of the README date and now, and a future date are refused; the test no longer holds the literal. | Yes. |
| R4-F7 | Yes (`check_sources`: registry and file host). | Yes. |
| R4-F8, R3-F9 | Yes. Only module-level and `Test*` `test*` functions of `test_*.py` or `*_test.py`, skips and unconditional `xfail` excluded. | Yes. |
| R4-F9 | Yes (reply shape, `ValueError` becomes exit 2; `OSError` exit 2 is tested). | Yes. |
| R4-F10 (a, b) | Yes; (c) and the unscored case remain owner decisions, and the audit prints that WARN lines need a human. | Yes. |
| R4-F11 (b) | Yes; (a), (c), (d), (e) are owner decisions, listed in the implementer's report. | Yes. |
| R4-F12 | Printed, never silent; no gate. No requirement or milestone holds the "all true before M1" gate (same pattern as FT-F3, noted, not counted). | Yes. |
| R4-F14 | Yes: `@pytest.mark.timeout(3600)` and a test that the mark is >= 2400. | Yes. |
| R3-F13 | Partly (FT-F4). | Yes for the listed forms. |
| R3-F18 | Yes (months, quarters, number words, sprints; planted phrases tested). | Yes. |
| R3-F19 | Yes (explicit `M0_KEYS`, planted `data.keyword.*`, `data.vectors.*`, `data.ann.*`). The list is hard-coded: a legitimate new M0 `data.*` key must be added to it. | Yes. |
| R3-F4 | Yes, all 19 rows (see FT-F5 for the guard's limit). | Yes. |

## Checked and sound

- **Launcher `unset` line.** POSIX `unset` of an unset name returns 0, so the line cannot fail under `sh`, `dash`, `bash` or Git Bash. It sits before the first uv call. Argument quoting is unchanged by the commit (`"$@"`, quoted `$here`, `$plugin`); `UV_PROJECT_ENVIRONMENT=$venv` is an assignment and is not word-split. `UV_PYTHON_INSTALL_DIR`, `UV_OFFLINE` and similar user variables still pass through, which is intended.
- **Fake uv versus real uv.** The conflict the fake enforces (`--managed-python` with `UV_PYTHON_PREFERENCE`) is the one real uv 0.13.9 enforces (observed through the wrapper run).
- **CI test parser on the real file.** It reads `ci.yml` (comments dropped, quoted scalars, flow lists, nested mappings, `- key:` items), fails closed on block scalars, flow mappings, anchors, quoted keys and continuation lines (an assertion, or an error in the check), asserts no duplicate key, and handles CRLF (`read_text`). The real workflow passes; nothing in it is OS specific. `||`, `--report-only`, `exit 0`, `set +e`, `continue-on-error`, `if:` and unpinned actions are all rejected; commented-out steps are gone after parsing.
- **Trace check against the real tree.** `trace_check.py --milestone M0` prints `untested: 2` with exactly STO-197 and STO-198 and nothing else. Excluding `manual`-marked tests (deselected in CI by `-m "not manual"`) changes nothing. No ID with a real collectable test counts as untested.
- **SEC-303 on the real locks.** Both locks have `exclude-newer 2026-11-13T00:00:00Z`, README date 2026-11-20; 0 problems in 42 and 34 packages. The cutoff rule holds for any honest later refresh (no literal, no time bomb: the limit is `min(README date, now) - 7 days`). The runtime lock matches the root lock in version and hashes, and `requires-dist` matches `plugin/runtime/pyproject.toml`.
- **Licence scan on this machine:** 0 failures in 39 distributions; the "locked but not installed" note lists `colorama`, `httpx2-jsfetch`, `pywin32`, `pywinpty` (R4-F11 (a) stays an owner call, as the report says).
- **Plan map.** Independent AST check of all 219 rows: each names a module-level `test*` function (or a `Test*` method), defined once, not skipped, carrying the row's ID in its name, in a file pytest collects. The two spec 02 failures (`test_m0_plan_maps_exactly_the_m0_ids__RDM_203`, `test_m0_order_of_work__RDM_210`) are only the in-review spec; their logic is right.
- **Advisory audit.** Wrong-shaped replies (`{}`, `{"results": []}`, an error object) now exit 2; the first page and every follow-up page are checked per chunk; severity is the higher of label and score and `severity_of_score` returns only keys of `_RANK`.
- **Privacy rule 10:** no personal name, email or local path in the files of this unit.
- **Not checked:** the end-to-end launcher test on the CI legs (it now runs on all six, with a 3600 s timeout); the live advisory database; the action commit hashes against upstream tags; Git Bash behaviour on Windows.
