# M0 Task 3: Supply-chain checks - report

Status: complete, not committed (the coordinator commits).

## Files created

- `tools/supply_chain/`: `_sc_common.py` (shared helpers: name normalisation, TOML load, default paths),
  `licence_scan.py`, `register_check.py`, `lock_checks.py`, `advisory_audit.py`. Standard library only; no `tools/__init__.py`.
- `supply-chain/`: `policy.toml`, `register.toml`, `README.md` (checks, refresh procedure, how the lists change).
- `tests/tools/test_supply_chain.py` (licence, register, advisory, `src/` ast scans) and `tests/tools/test_lock_checks.py` (lock).
- `tests/tools/fixtures/`: `lock_small.toml`, `lock_sdist_only.toml`, `lock_no_hash.toml`, `lock_late_upload.toml`,
  `pyproject_two_deps.toml`, `pyproject_builds_allowed.toml`, `register_small.toml`, `register_incomplete.toml`,
  `osv_*.json` (six OSV records). No `specs_*` names, no `__init__.py`.

## Tests and IDs (95 tests; whole suite 125 passed)

SEC-300 (hashes, wheels, no-build), SEC-301 (31 licence cases, policy lists, environment), SEC-302 (register, typed fields),
SEC-303 (cutoff, lock option, README procedure), SEC-304 (audit: HIGH+fix fails, HIGH no fix warns, MODERATE passes, CVSS 7.5
fails, CVSS maths, pagination, default fetch, `main`), SEC-305 (ast scan, plus violating and legitimate fixture code),
MST-022 (installed environment passes), MST-050 (macOS minimum <= 14.0; win/linux/mac wheels for every runtime package),
MST-143 (ast scan), MOD-250 (wheels for cp312 and cp313 on each system; wheel-tag and marker unit tests), MOD-251 (lock and
`llama_cpp` import scan), MOD-253 (runtime closure passes the licence scan), TIR-282 (lock and deny list), ING-122 (deny list).

The `src/` scans first assert that `src/` holds modules (no vacuous pass), and tmp-dir fixture code that violates each rule
makes them fail.

## Commands and results

- `uv run pytest -q`: 125 passed.
- `uv run ruff check`: all checks passed. `uv run ruff format --check`: 45 files already formatted.
- `licence_scan.py`: exit 0, "0 failures in 39 distributions". `register_check.py`: exit 0, "0 problems".
- `lock_checks.py`: exit 0, "0 problems in 42 locked packages"; macOS minimum for runtime wheels on Apple Silicon is 11.0.
- `advisory_audit.py` (live, run once with owner pre-approval): exit 0, "queried 42 packages, 0 advisories, 0 blocking".
  I also ran one extra query for `pyyaml==5.3` (a known old release) to prove the live path finds advisories (it returned
  GHSA-6757-jp84-gxfx CRITICAL, fix 5.3.1). Only package names and versions were sent.

## Notes on judgement calls and deviations

1. **Packages for other systems.** `colorama`, `httpx2-jsfetch`, `pywin32`, `pywinpty` are locked but not installed here, so
   `scan_environment` cannot read them. The script prints them as "locked but not installed on this system" and exits 0; the
   scan on Windows (CI, Task 4) covers `colorama`, `pywin32`, `pywinpty`. `httpx2-jsfetch` is reached only through
   `sys_platform == 'emscripten'`, so no supported system ever installs it. I could not read their licences offline (uv cache
   holds no metadata text), and did not fetch PyPI. Open for the owner/coordinator to confirm (expected PSF-2.0 for pywin32,
   BSD-3-Clause for colorama, MIT for pywinpty).
2. **`release_history_checked = false` in every register entry.** I have not reviewed the release histories, and will not assert it.
   The check requires the field to be present and boolean, not true. The owner should review before the M1 plan (SEC-302 says
   by then). The register header says so. The plan text said `reviewed = 2026-11-20`, which is kept (review of licence,
   maintainer and size was done that day).
3. **`uv_build` and the transitive packages have no register entry.** The check covers `project.dependencies`, optional extras and
   dependency groups, not `[build-system]` (uv_build is not in the lock and its size cannot be read offline). SEC-302's extra
   names (`cryptography`, `keyring`, `lxml`) are not direct dependencies yet; `cryptography` is locked only through `mcp`.
4. **Severity gaps in the audit.** An advisory with neither a severity word nor a CVSS v3 vector (including CVSS v4-only) is
   reported as `WARN severity unknown` and does not fail; scoring CVSS v4 needs lookup tables not worth adding. README states it.
5. **Deny list** additionally names `marker-pdf`, `surya-ocr`, `mineru` (ING-122 lists their weights or terms, not a package name),
   a judgement call; `llama-cpp-python` is on it for MOD-251.
6. **macOS minimum rule.** For each package and Python the lowest-minimum compatible wheel counts; macOS 10.x tags count as 11.0
   on Apple Silicon; `py3-none-any` counts as none. Markers are evaluated per system so `pywin32` is only required on Windows.
7. **Test order.** Tests were written before the scripts, but I wrote the scripts before running the suite, so the "fails for the
   right reason" run was not observed as a separate step (the modules did not exist; first run gave 5 real failures, fixed:
   two bugs in my tests (a wrong expected CVSS score of 3.2, should be 3.3; a fixture package name mismatch), README missing,
   and `tomllib.dumps` not existing).
8. `fetch(url, payload)` treats an empty payload as GET and a non-empty one as POST (fits the `Callable[[str, dict], dict]` signature).

## Open issues

- Licences of the four uninstalled locked packages (item 1) and the `release_history_checked` review (item 2) need the owner.
- Task 4 must run `licence_scan.py` on Windows with the dev group installed, so the Windows-only packages get scanned.
- Task 2 runs concurrently; I touched none of its files.
