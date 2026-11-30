# M1 P1 Task 3: `numpy` (coordinator)

| | |
|---|---|
| Date | 2026-11-29 |
| Decision | D-107 (owner, stop 1): `numpy` accepted with the runtime libraries its wheels bundle |

## What changed

| File | Change |
|---|---|
| `docs/decisions/decision-log.md` | D-107, D-108, D-109 (committed with the specs they touch, c5e581b) |
| `supply-chain/register.toml` | `[numpy]` entry from `docs/research/supply-chain/2026-11-numpy-register.md` (release history read 2026-11-29), added before the dependency |
| `pyproject.toml` | `numpy>=2.5,<3` in the runtime dependencies; `exclude-newer` moved to `2026-11-22T00:00:00Z` |
| `plugin/runtime/pyproject.toml` | `exclude-newer` moved to the same date |
| `supply-chain/README.md` | `Lock refresh date: 2026-11-29` |
| `uv.lock`, `plugin/runtime/uv.lock` | `numpy` 2.5.5 (uploaded 2026-11-15) added to both; no other pin changed |
| `NOTICE` | "Third-party components of dependencies", naming `numpy`'s bundled OpenBLAS, LAPACK and GCC Fortran runtime (D-107) |
| `tests/test_project.py` | See the deviation below |

## Deviations

| Deviation | Reason |
|---|---|
| The locks were not refreshed with `--upgrade` (README step 2) | Adding one dependency is not a refresh of every pin; `uv lock` without `--upgrade` kept every existing release, and the cutoff rule of SEC-303 still holds for all of them. The refresh date and cutoff moved so `numpy` 2.5.5 falls inside it |
| The runtime lock needed `uv lock --project plugin/runtime --refresh-package retrellysrag` | The first-party wheel keeps version `0.1.0.dev0`, so uv reused its cached metadata and did not see the new dependency (the limit the README describes); the wheel was rebuilt first with `uv build --wheel --out-dir plugin/runtime/wheels` |
| `tests/test_project.py::test_managed_python_312_or_313__MST_051` changed (not in Task 3's files) | It asserted the literal cutoff `2026-11-13T00:00:00Z`, so any lock refresh broke it. It now asserts the rule: `exclude-newer` is the README's refresh date less 7 days at midnight UTC. Checked: it passes with the real date and fails when the README date is changed by one day |

## Checks

| Check | Result |
|---|---|
| `tools/supply_chain/licence_scan.py` | 0 failures in 40 distributions |
| `tools/supply_chain/register_check.py` | 0 problems |
| `tools/supply_chain/lock_checks.py` | 0 problems in 35 locked packages |
| `import numpy` | 2.5.5 in `.venv` |
| Advisory audit | Not run locally (it queries OSV); CI runs it on push |
