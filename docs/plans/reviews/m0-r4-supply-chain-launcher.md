# Review R4: supply chain, launcher, CI and repository checks (M0 Tasks 1 to 4, 26, 27)

Reviewer: adversarial, read-only. Probes were run from a scratch directory under `tests/_review_r4/`
(deleted afterwards). No project file was changed. The live advisory audit and the end-to-end
launcher test were not run. Real `uv` 0.13.9 was used only for offline commands that touch no project
file (`uv run --offline ...`, `uv python find`).

Counts: 1 blocker, 7 major, 6 minor (14 findings; R4-F13 is partly and R4-F14 wholly unverified).

Severity key: blocker = wrong behaviour or a gate that can be bypassed; major = requirement not met or
not really tested; minor = real, low impact.

---

## R4-F1 The launcher fails when `UV_PYTHON_PREFERENCE` is set and no plugin variable is present

- **Severity:** blocker
- **Status:** confirmed (real uv, offline)
- **Requirement:** PLG-033 and D-100 (a command run through the Bash tool has neither plugin variable and must fall back to `<data home>/cache/venv`); PLG-032 (the launcher must work with a user's uv settings); the launcher's own comment, lines 65-66.
- **Where:** `plugin/bin/retrellys:59-60` (data-home call) against `plugin/bin/retrellys:67` (the `unset`).
- **Scenario:** The user, or CI, has `UV_PYTHON_PREFERENCE=only-managed` (or `system`) in the environment. `.github/workflows/ci.yml:16` sets exactly that for every job. An agent runs `retrellys doctor` through the Bash tool, so neither `RETRELLYSRAG_PLUGIN_DATA` nor `CLAUDE_PLUGIN_DATA` is set. The launcher takes the `else` branch and runs `uv run --no-project --managed-python --python ">=3.12,<3.14" python -I _data_home.py` at line 59, before the `unset UV_PYTHON_PREFERENCE` at line 67. uv refuses `--managed-python` together with the variable. The substitution is empty and the launcher exits 1 with a raw uv error, not the one-line message the design promises.
- **Evidence:** A probe ran the real launcher with a wrapper `uv` that runs the real uv (offline) for `--no-project` calls and stops at the final call. Without the variable: exit 0 and the final call is reached with `UV_PROJECT_ENVIRONMENT=<data home>/cache/venv`. With `UV_PYTHON_PREFERENCE=only-managed`: exit 1, stderr `error: the argument '--managed-python' cannot be used with '--python-preference'`. `UV_NO_MANAGED_PYTHON=1` does not conflict (checked), so only the preference variable matters. Test gap: `test_launcher_clears_conflicting_python_preference__PLG_032` (`tests/plugin/test_launcher.py:136`) passes `RETRELLYSRAG_PLUGIN_DATA`, so it never reaches line 59. The fake uv (`tests/plugin/fake_uv.py`) does not enforce the conflict. No test runs the data-home branch with the variable set.
- **Suggested fix:** Move the `unset UV_PYTHON_PREFERENCE UV_NO_MANAGED_PYTHON` above the data-home call. Add a test that sets the variable and takes the data-home branch, with a fake uv that exits non-zero when `UV_PYTHON_PREFERENCE` is set together with `--managed-python`.

## R4-F2 A user's `UV_PYTHON` (a path) makes the launcher run the system Python

- **Severity:** major (the invariant is broken, but only when the user sets `UV_PYTHON` to a system interpreter)
- **Status:** confirmed (real uv, offline)
- **Requirement:** PLG-032 "so uv uses a managed interpreter and never the system Python (MST-051, MOD-250)"; CLAUDE.md rule 7.
- **Where:** `plugin/bin/retrellys:70`. The final call passes `--managed-python` but no `--python`, and the launcher clears only `UV_PYTHON_PREFERENCE` and `UV_NO_MANAGED_PYTHON`.
- **Scenario:** `UV_PYTHON=/usr/bin/python3` (or any system 3.12 or 3.13) is in the user's environment. `--managed-python` does not override an explicit interpreter path, so uv builds the plugin environment on the system Python.
- **Evidence:** `UV_PYTHON=/usr/bin/python3 uv run --offline --no-project --managed-python python -c 'import sys;print(sys.executable)'` printed `/Library/Developer/CommandLineTools/usr/bin/python3`. The same call with `--python '>=3.12,<3.14'` (as the launcher already does at line 59) printed the managed `cpython-3.13` interpreter. With `--project plugin/runtime` and `UV_PYTHON` set, uv reports `Using CPython 3.9.6 interpreter at: /Library/Developer/CommandLineTools/usr/bin/python3` and rejects it only because 3.9 is below `requires-python`. A system 3.12 would be accepted. No test sets `UV_PYTHON`.
- **Suggested fix:** Add `--python ">=3.12,<3.14"` to the final `exec` (a command-line option beats `UV_PYTHON`) or `unset UV_PYTHON`. Add a test with `UV_PYTHON` set.

## R4-F3 The CI workflow test passes with every gate disabled

- **Severity:** major
- **Status:** confirmed
- **Requirement:** RDM-104 "CI fails on a dependency whose licence is outside the allow-list or that has a known advisory, and the install uses only the hashed lock"; SEC-300, SEC-304; RDM-100 and RDM-105 ("CI runs it for the milestone being completed").
- **Where:** `tests/tools/test_ci_workflow.py:10-36` (substring checks on the raw file text). `.github/workflows/ci.yml` itself is sound today (see "Checked and sound").
- **Scenario:** Someone comments out a gate, appends `|| true`, adds `if: false`, adds `--report-only` to the trace check, or drops two of the three operating systems and leaves their names in a comment. The test still passes and CI stops enforcing the gate.
- **Evidence:** The probe copied `ci.yml`, applied each change, and called the real test function on it. All of these passed: advisory audit commented out; `advisory_audit.py || true`; `if: false` on "Lock checks"; matrix reduced to `[ubuntu-latest]` with the other names in a comment; trace check with `--report-only`. `continue-on-error` is the only bypass the test looks for.
- **Suggested fix:** Parse the YAML. For each gate, assert a `run` step in the `supply-chain` job whose command is exactly the expected one, with no `if`, no `continue-on-error` and no `||`. Assert that the matrix `os` and `python` lists equal the expected lists, and that the licence scan and tests run in the matrix job. Assert that no step uses `--report-only`.

## R4-F4 The runtime lock users actually install from is outside every supply-chain check

- **Severity:** major
- **Status:** confirmed
- **Requirement:** SEC-300, SEC-301, SEC-303, SEC-304 ("the locked set"); RDM-104; PLG-032 ("`uv.lock` holds hashes ... `uv.lock` locks [the extras]"); MOD-253.
- **Where:** `plugin/runtime/uv.lock`; `.github/workflows/ci.yml:78-91` (no `--lock plugin/runtime/uv.lock` anywhere); `supply-chain/README.md` refresh procedure (steps 1-5 never mention it); `tests/plugin/test_launcher.py:181-200`.
- **Scenario:** The root lock is refreshed with a new cutoff and `uv lock --upgrade`. The runtime lock is not, because the procedure does not say so. Or the package version is bumped in both `pyproject.toml` files and the runtime lock is left stale. Every check stays green. The audit never sees the runtime versions. A user's first `uv run --locked` then fails with a stale-lock error.
- **Evidence:** `lock_checks.py --lock plugin/runtime/uv.lock --pyproject plugin/runtime/pyproject.toml` crashes with `ValueError: not enough values to unpack` in `_wheel_tags` (line 311) on the first-party path wheel, so it cannot be pointed at that lock. `check_hashes(runtime_lock)` reports the unhashed first-party wheel. `advisory_audit.locked_packages` and `licence_scan.locked_names` read only the root lock. Today the third-party versions in the two locks are identical (probe: the only difference is `retrellysrag-runtime`), so nothing is wrong yet. The launcher test checks only that third-party packages have hashes and a wheel. It does not check the `[options] exclude-newer` of the runtime lock, upload times against the cutoff, the deny list, that the lock's `requires-dist` matches `runtime/pyproject.toml`, or that the versions equal the root lock's.
- **Suggested fix:** Make the lock tools skip or handle `source = {registry = "wheels"}` and run them on both locks in CI. Add a test that the third-party `(name, version, hashes)` sets of the two locks are equal, or a CI step `uv lock --check --project plugin/runtime`. Add the runtime lock to the README refresh procedure.

## R4-F5 The first-party wheel in the runtime lock has no hash, so `--locked` protects nothing for it

- **Severity:** major (requirement not met; recorded only in the plan, a report and code comments)
- **Status:** confirmed
- **Requirement:** PLG-032 "`uv.lock` holds hashes"; SEC-300 "Runtime dependencies are pinned in `uv.lock` with hashes".
- **Where:** `plugin/runtime/uv.lock:422-435` (`source = { registry = "wheels" }`, `wheels = [{ path = "retrellysrag-0.1.0.dev0-py3-none-any.whl" }]`); `plugin/runtime/pyproject.toml:18-22`; `tests/plugin/test_launcher.py:189-200`, which excludes `retrellysrag` from the hash test; `.gitignore:32`.
- **Scenario:** Any wheel named `retrellysrag-0.1.0.dev0-py3-none-any.whl` in `plugin/runtime/wheels/` is installed, whatever its content. `--locked` cannot tell. The directory is git-ignored, so a clean checkout has no wheel and `uv run --locked` fails with `Failed to read --find-links directory` (observed with the real uv). The version stays `0.1.0.dev0` through M0, so a persistent `${CLAUDE_PLUGIN_DATA}/venv` keeps the first-built copy and does not pick up a rebuilt wheel. The test itself notes the same-version cache problem (test_launcher.py:529-531).
- **Evidence:** the lock lines above; `lock_checks.check_hashes(runtime_lock)` returns `['retrellysrag 0.1.0.dev0: artifact wheel has no valid sha256 hash']`; the test named `test_runtime_lock_exists_with_hashes__PLG_032` filters out `retrellysrag` before it asserts hashes. The deviation is in `docs/plans/reports/m0-task-26.md` and a comment, not in spec 11's open points.
- **Suggested fix:** Record the M0 deviation under spec 11's open points (or an owner decision) with the milestone that removes it (M1, PyPI release with hashes). Either hash the wheel in the lock (a `--find-links` wheel with a hash if uv supports it) or make CI build it and compare its sha256 with a value kept in the repository. Rename the test or state the exception in its name.

## R4-F6 SEC-303 is not enforced: an artifact without `upload-time` and any cutoff value pass

- **Severity:** major
- **Status:** confirmed
- **Requirement:** SEC-303 "A release younger than 7 days is not adopted (a lock-time cutoff)"; the module docstring of `lock_checks.py` ("no upload is newer than `exclude-newer`").
- **Where:** `tools/supply_chain/lock_checks.py:284-285` (`if uploaded and parse_time(uploaded) > cutoff`); `lock_checks.py:293-300`; `tests/tools/test_lock_checks.py:119-130`.
- **Scenario:** (a) A registry package whose artifacts carry no `upload-time` (an index that does not report it, an older lock format) is never compared with the cutoff, and nothing says so. (b) A refresh sets `exclude-newer` to today, or to a future date, in both `pyproject.toml` and the lock. `check_cutoff_option` only compares the two, and `check_cutoff` compares uploads with whatever the value is. The 7-day rule then holds only in the README text.
- **Evidence:** Probe: `check_cutoff` on a wheel without `upload-time` returned `[]`. `check_cutoff_option` with `2099-01-01T00:00:00Z` in both places returned `[]`. All 260 artifacts of the root lock currently have `upload-time`, so the gap is latent. The test hard-codes the string `"2026-11-13T00:00:00Z"`. A legitimate later refresh would fail it, and a bad cutoff written into the test as well would pass it.
- **Suggested fix:** In `check_cutoff`, report a registry artifact with no `upload-time`. Add a check that the cutoff is at most the current UTC time minus 7 days (CI runs later than the refresh, so it holds for any honest lock). Drop the literal from the test and assert the relation to the current time instead.

## R4-F7 `check_hashes` accepts a lock that takes packages from any registry

- **Severity:** major
- **Status:** confirmed
- **Requirement:** SEC-300 and SEC-302 (the supply-chain gate and the review of what is installed); RDM-104. SEC-300 does not name the index, so whether to require PyPI is an owner call.
- **Where:** `tools/supply_chain/lock_checks.py:247` (`"registry" not in package.get("source", {})`).
- **Scenario:** A developer refreshes the lock with `UV_EXTRA_INDEX_URL` or `UV_INDEX` pointing at another index. This is the dependency-confusion route. uv records `source = { registry = "https://other.example/simple" }` with hashes and upload times. Every lock check, the licence scan and the audit pass, because the audit queries OSV with the name and version as if it were the PyPI release.
- **Evidence:** Probe: a package with `registry = "https://evil.example/simple"`, a valid hash and an old upload time gave `check_hashes == []`, `check_has_wheels == []`, `check_cutoff == []`. Both current locks use `https://pypi.org/simple` (42 packages) and, in the runtime lock only, the one `registry = "wheels"` entry.
- **Suggested fix:** Require `source.registry == "https://pypi.org/simple"` (with a named exception for the M0 `wheels` entry) and artifact URLs on `files.pythonhosted.org`.

## R4-F8 The trace check credits tests that are skipped, helper functions, nested functions and negated mentions

- **Severity:** major
- **Status:** confirmed
- **Requirement:** RDM-100 "at least one **passing** test whose name carries its ID"; RDM-105; CLAUDE.md rule 3.
- **Where:** `tools/trace_check.py:43-59` (all `ast.walk` function names and all docstrings are credited); `tools/trace_check.py:34-40` (the marker test needs `pytest.mark.req` spelled out).
- **Scenario:** A test is marked `@pytest.mark.skip` or `xfail` (or `pytest.skip()` runs first), or the ID sits in a helper such as `def helper__SEC_304()`, in a function nested inside a test, in a module docstring that lists IDs, or in a docstring saying "does not cover SEC-200". The ID counts as named. `uv run pytest` reports no failure. The completion rule is satisfied with no real test.
- **Evidence:** Probe `named_ids()` on a synthetic tree returned `SEC-300, SEC-301` (module docstring), `SEC-302` (skipped test), `SEC-303` (xfail test), `SEC-304` (non-test helper), `SEC-305` (nested function) and `SEC-200` ("does NOT cover" docstring). `@mark.req("SEC-100")` with `from pytest import mark` was not counted (fails closed, harmless). The existing tests only prove that comments do not count (`tests/tools/test_trace_check.py:25`). I also ran a stricter scan over the real repository. All 219 M0 IDs have a credit from a module-level or class-level `test*` function in a `test_*.py` file, and none depends only on a skip or xfail decorator, so no M0 result changes today. The probe flagged a few IDs whose tests carry `slow` (so they do run in CI) or whose module has a `skipif(bash is None)` guard (bash exists on every CI system).
- **Suggested fix:** Credit only functions named `test*` at module level or in a `Test*` class, in `test_*.py` files. Skip tests carrying `skip` or unconditional `xfail`. Credit docstrings only of those functions. Report separately the IDs whose only tests are skipped under the CI marker set.

## R4-F9 The advisory audit can pass when the database reply is malformed, and its network failure path is untested

- **Severity:** minor
- **Status:** confirmed (offline, with a fake fetch)
- **Requirement:** SEC-304.
- **Where:** `tools/supply_chain/advisory_audit.py:199` (`zip(chunk, reply.get("results", []), strict=False)`); `advisory_audit.py:252-255`; `tests/tools/test_supply_chain.py` (no test of the `OSError` branch).
- **Scenario:** The service, or a proxy in front of it, answers HTTP 200 with a body that is not the expected one: `{}`, `{"results": []}`, or an error object `{"code": 3, "message": "bad"}`. The batch loop pairs nothing, so no package gets any vulnerability id, and the run exits 0.
- **Evidence:** Probe: `audit([("pyyaml","5.3"),("x","1")], fetch)` with a fetch that returns `{"results": []}` gave `[]`. `main([...], fetch=lambda u, p: {"code": 3, "message": "bad"})` printed `queried 42 packages, 0 advisories, 0 blocking` and returned 0. Transport failures do fail closed: `OSError` (which includes `URLError` and `HTTPError`) returns 2, and an HTML or invalid JSON body raises and exits 1. But no test covers the exit code 2 path.
- **Suggested fix:** Require `len(results) == len(chunk)`, otherwise raise. Test the return value 2 for an `OSError` from the fetch.

## R4-F10 Advisory severity logic lets unscored, label-conflicting and non-range advisories through

- **Severity:** minor (SEC-304 asks for "high-severity ... with a fix available", and README documents the unscored case, so this is an owner decision)
- **Status:** confirmed
- **Requirement:** SEC-304.
- **Where:** `advisory_audit.py:149-163` (`_severity`), `:166-184` (`_fixed_version`), `:135` (`blocking`).
- **Scenario:** (a) An advisory with no severity label and no CVSS v3 vector (PyPA `PYSEC-` records often have none, and records with only CVSS v4 are not scored) is a WARN line, never a failure, however serious. (b) `database_specific.severity` always wins over a conflicting CVSS v3 score. (c) A critical advisory whose fix is recorded only in a `GIT` range, or only as a `versions` list, has no fixed version and is a WARN.
- **Evidence:** Probe: an unscored advisory with a fixed version gave `WARN ... severity unknown` and `blocking=False`; a CVSS_V4-only record gave the same; a record with label `LOW` and a CVSS vector worth 9.8 gave `INFO ... LOW`; a `CRITICAL` record with a `GIT` range fix gave `WARN ... no fix available`. The audit never fails on a WARN, and CI prints it into the log only.
- **Suggested fix:** Use the higher of label and score. Decide with the owner whether an unscored advisory with a fix should fail or need an explicit, reviewed ignore entry. Say in the CI step output that WARN lines need a human.

## R4-F11 Licence scan coverage gaps

- **Severity:** minor
- **Status:** confirmed, except item (e), which is forward-looking (unverified)
- **Requirement:** SEC-301 ("CI scans the lock"), MST-022, ING-121.
- **Where:** `tools/supply_chain/licence_scan.py:274-284`, `:198-201`, `:310-315`; `.github/workflows/ci.yml:40,78`.
- **Scenario and evidence:**
  - (a) The scan reads installed distributions, not the lock. A package the lock names that no CI job installs is never scanned. `httpx2-jsfetch` is reached only through `sys_platform == 'emscripten'` (uv.lock:182), so none of the six matrix legs installs it. It is printed under "locked but not installed", the scan exits 0 and no check ever reads its licence. The open question in `docs/plans/reports/m0-task-03.md` (item 1) about the four uninstalled packages was never answered for this one.
  - (b) A distribution with no `Name` is skipped without a message (probe: `scan_environment` returned `[]`). The first of two same-named distributions hides the second (line 277).
  - (c) A free-text `License` field is ignored when classifiers exist. A package with `License: GPL` and the classifier `License :: OSI Approved :: MIT License` passes (probe).
  - (d) `locked_names` lists only registry sources, so a git or path package is not even named (it is separately refused by `check_hashes`).
  - (e) CI runs `uv sync --locked --no-build` without extras. The package has none in M0, but PLG-032 and SEC-300 say extras are locked. Their packages will never be installed in CI unless the sync changes.
- **Suggested fix:** Fail when a locked package is installed on none of the CI legs, or read the licence of unscanned packages from the lock-recorded wheel metadata. Report nameless distributions as failures. Sync with `--all-extras` once an extra exists. Treat a `License` text that contradicts the classifiers as unknown.

## R4-F12 The review register accepts "not reviewed" for every entry

- **Severity:** minor (documented, owner-pending)
- **Status:** confirmed
- **Requirement:** SEC-302 ("release history checked for compromise"; "No package with a known compromised release is bundled without a recorded review").
- **Where:** `tools/supply_chain/register_check.py:24-26,54-56` (a boolean is enough, either value); `supply-chain/register.toml` (all 10 entries have `release_history_checked = false`; none is `true`).
- **Scenario:** The only SEC-302 control that has no automated stand-in is the release-history review. The check passes whatever it says, so a new dependency can be added with `false`, and the gate stays green. `[build-system].requires` (`uv_build`) is not in the register either (documented in the Task 3 report, item 3).
- **Evidence:** `register_check.py` returns 0 on the repository. No test asserts a policy for `false`.
- **Suggested fix:** Keep CI green, but print each `false` entry as a warning line and add a milestone gate, for example in the M1 plan's entry checklist, that fails on any `false` (per `deferred-work-needs-a-milestone`).

## R4-F13 Other uv variables are passed through the launcher and can switch off `--locked`

- **Severity:** minor
- **Status:** `UV_NO_SYNC` confirmed with real uv, offline; the others unverified
- **Requirement:** PLG-032 ("`--locked`"), SEC-300.
- **Where:** `plugin/bin/retrellys:65-70`.
- **Scenario:** `UV_NO_SYNC=1` (or `UV_FROZEN`, `UV_FIND_LINKS`, `UV_INDEX_URL` and user or directory `uv.toml` files, since no `--no-config` is passed) is in the user's environment.
- **Evidence:** `UV_NO_SYNC=1 uv run --offline --locked --managed-python --no-build --project plugin/runtime python -c ...` created an empty environment and ran the command with no lock check and no install. `UV_FROZEN=1` is overridden by `--locked` with a warning. The effect for `UV_NO_SYNC` is a failure to find `retrellys` rather than an unverified install, so the impact is low. `UV_FIND_LINKS` and `UV_INDEX_URL` were not run through uv. (`--locked` still compares hashes recorded in the lock, so they change where files come from, not what is accepted.) `unverified` for those.
- **Suggested fix:** Unset `UV_NO_SYNC` and `UV_FROZEN` in the launcher, and consider `--no-config` so a user or directory `uv.toml` cannot change the run. Add a test with each.

## R4-F14 In CI the end-to-end launcher test is selected with the default 120 s timeout

- **Severity:** minor
- **Status:** unverified (not run, by instruction)
- **Requirement:** PLG-032, PLG-033; RDM-102 and RDM-104 (CI is the gate).
- **Where:** `.github/workflows/ci.yml:56` (`pytest -m "not manual"`); `pyproject.toml:48-49` (`timeout = 120`, `addopts = "-m 'not completion and not manual and not network'"`); `tests/plugin/test_launcher.py:503-544` (no `@pytest.mark.timeout`).
- **Scenario:** The command-line `-m` replaces the `-m` in `addopts`, so the `network` and `completion` tests run in all six matrix legs. `test_launcher_end_to_end__PLG_032__PLG_033` runs `uv build`, a fresh uv cache (`UV_CACHE_DIR` in `tmp_path`) and a full environment install, with its own subprocess timeouts of 600 s and 1800 s. The 120 s pytest-timeout fires first on a slow runner, and all six legs go red.
- **Evidence:** Probe tests marked `network` and `completion` ran under `-m "not manual"` and were deselected under the default options. Other long tests carry `@pytest.mark.timeout(90..600)`; this one does not. Whether 120 s is enough on a hosted runner was not measured.
- **Suggested fix:** Give the test `@pytest.mark.timeout(1800)` (or select it by name in one job) and say in the CI file that `-m "not manual"` is meant to include network tests.

---

## Checked and sound

- **Launcher quoting.** A probe sent `a'b`, `q"r`, `$HOME`, `` `id` ``, `back\slash`, `-n`, `--`, `-e`, `*`, a newline, `\n` and `$(echo hi)`. The fake uv recorded each as a separate, unchanged argument. `exec ... "$@"` is correct. Paths with spaces and non-ASCII characters are quoted. The exit code of uv is passed through.
- **uv discovery on a minimal PATH** (`/usr/bin:/bin`): found in `~/.local/bin`, `~/.cargo/bin`, `XDG_BIN_HOME` and `uv.exe`; PATH wins; the no-uv case prints one stderr line with the URL and exits 1.
- **`_data_home.py`** is standard library only, run with `python -I`, and agrees with `resolve_process_settings` on 13 cases including BOM, empty variable, relative XDG and an unreadable file. Its stdout is raw bytes.
- **Environment directory order** (`RETRELLYSRAG_PLUGIN_DATA`, then `CLAUDE_PLUGIN_DATA`, empty counts as unset, then the data-home cache) is implemented and tested, and an inherited `UV_PROJECT_ENVIRONMENT` is overridden.
- **Spec check vs the spec 16 script.** The tool matches the script on six fixtures and on the real specs by comparing stdout and exit status against the script extracted from the spec at test time. A change to the script in the spec makes the test compare the new text.
- **Lock checks.** `check_hashes` rejects a missing or malformed hash (also upper-case hex) and non-registry sources (git, path); `check_has_wheels` rejects an sdist-only package; `check_no_build` and the cutoff boundary are tested with failing fixtures; the wheel tag, marker and macOS minimum logic is unit-tested. The real lock passes (0 problems in 42 packages; macOS 11.0). A package with an sdist and wheels passes by design, because `no-build` and `--no-build` refuse the sdist.
- **Licence rules.** Expression parsing follows SPDX precedence (`AND` over `OR`), handles parentheses, case and `WITH` (a `WITH` clause is refused, a safe over-reject), refuses `LicenseRef-*` outside an `OR` with an allowed side, refuses `MPL-2.0` except for `certifi` and `tqdm`, refuses a package with no expression and no classifier, refuses mixed classifiers, and applies the deny list by normalised name. D-045 part 2 is as implemented.
- **CVSS v3 scoring and `Roundup`** match the specification for the tested vectors; pagination and the fixed-version rule (above the locked version, per package name) are tested.
- **`ci.yml` as written** has no `continue-on-error`, no `|| true`, no `if:` on a step, and no `--report-only`. The explicit `shell: bash` makes GitHub add `-eo pipefail`. Actions are pinned by 40-character commit hash (the hash-to-tag match was not checked: no network). `permissions: contents: read`. The matrix is 3 systems by 2 Pythons with `--locked --no-build`.
- **Trace result today.** Every one of the 219 M0 IDs is named by a collectable `test*` function; none depends on a skip, an xfail or a docstring alone.
- **Privacy rule 10:** no personal name, email address or local path in `tools/`, `supply-chain/`, `plugin/`, `.github/`, `pyproject.toml`, `NOTICE` or the tests of this scope.
- **Not checked:** the action commit hashes against upstream tags; the real advisory database; Windows Git Bash behaviour of the launcher; the end-to-end launcher test.
