# Review: supply chain strict (commit 5ba30fd)

Scope: the three owner rules of 2026-11-21 (SEC-301, SEC-304, D-045). No blockers. Two minor
findings and one unverified-impact note. Probe tests were run and deleted.

## strict-F1

| Field | Content |
|---|---|
| ID | strict-F1 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-301 (rule 2: a locked package no CI system installs fails unless reviewed) |
| Where | `tools/supply_chain/licence_scan.py` `installed_by_no_ci_system`; `tools/supply_chain/_sc_markers.py` `ci_installed`, `_is_root` |
| Scenario | `plugin/runtime/uv.lock` has a `virtual` root (`retrellysrag-runtime`). `ci_installed` treats it as a CI root and the results of both locks are unioned. A package that only the runtime lock names (a future M1 runtime dependency) is "reached" and needs no `[licence_unscanned]` entry. No CI job syncs that lock, so nothing scans its licence: the scan reads only the root-lock environment, and the "locked but not installed" line says it is "scanned where they install". |
| Evidence | Probe: a lock with a `virtual` root depending on a registry package `zzz` returns `zzz` in `ci_installed`. Today the runtime lock holds no runtime-only package (checked: runtime-only set is empty), so nothing fails now. |
| Suggested fix | Compute reachability per lock against the lock CI syncs (the root `uv.lock`) only, and treat a package present only in another lock as unscanned. Or add the runtime lock to CI and scan it. |

## strict-F2

| Field | Content |
|---|---|
| ID | strict-F2 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-301 (rule 3: free-text License that contradicts the classifiers is unknown) |
| Where | `tools/supply_chain/licence_scan.py` `_FAMILIES`, `text_contradiction` |
| Scenario | A package with an MIT classifier and `License: EUPL-1.2`, `Eclipse Public License 2.0`, `CDDL-1.0` or `Elastic License 2.0` passes. Probe verdicts were `ok=True` for all four; `GPL-3.0` correctly failed. Only the listed families are compared; the other copyleft and restricted licences are not. |
| Evidence | Probe via `evaluate(None, [MIT classifier], ..., licence_text=...)`. The module documents a fixed family list, so this is a coverage gap, not a regression. |
| Suggested fix | Add EPL, CDDL, EUPL, OSL, Elastic and similar to the families, or treat any text that names a recognisable licence token and no classifier-family match as unknown. |

## strict-F3

| Field | Content |
|---|---|
| ID | strict-F3 |
| Severity | minor |
| Status | confirmed (probe) |
| Requirement | SEC-304 ("reviewed, unexpired" ignore entry) |
| Where | `tools/supply_chain/advisory_audit.py` `load_ignores` |
| Scenario | An entry with `expires` earlier than `reviewed`, or `reviewed` in the future, loads without error (probe printed `reviewed=2030-01-01, expires=2020-01-01`). An `expires` of 9999-12-31 is a permanent ignore. Not a bypass of the required fields, but the "unexpired review" intent is weak. |
| Suggested fix | Reject `expires < reviewed` and `reviewed > today`; optionally cap the span (for example 90 days) `[CAL]`. |

## Checked and sound

* Rule 1: unscored (no label, no CVSS v3, CVSS v4 only) with a fix blocks; ignore applies only to the same package and id, only to unscored, only through the expiry day (`today <= expires`); an expired entry prints a note; missing or malformed fields (non-table entry, blank text, datetime or time value, bad date) exit 2; a labelled or scored high or critical advisory is never ignorable. The inverted old test and the new tests fail on the previous code (no `[advisory_ignore]` support, no `ignored` field).
* Rule 2: `_sc_markers` was probed for and/or precedence, parentheses, `in` and `not in`, both quote styles, `extra`, patch 0 and 99, and rejects unknown variables, `~=`, `===`, `.*` versions, pre-release versions, trailing garbage, missing operands, an empty marker (all `MarkerError`, treated as false and printed). Roots, `dependencies` plus the `dev` group, no extras or other groups, matches `uv sync --locked --no-build`; no `default-groups` is set in `pyproject.toml`. Runner values (linux x86_64, win32 AMD64, darwin arm64) and Python 3.12 and 3.13 match `ci.yml`; a test keeps the matrix equal. Fail-closed is real: an unreadable or false marker only makes a package need a reviewed entry.
* Both real locks: only `httpx2-jsfetch` is unreached and it has a reviewed entry; no unreadable marker.
* Rule 3: text is consulted only without an SPDX expression; `MIT License` against an MIT classifier passes; `LGPL` and `AGPL` do not trigger the `gpl` family; no classifier leaves the existing unknown path.
* `uv run pytest -q tests/tools`: 271 passed. `licence_scan.py` on the real locks: exit 0, 0 failures. The live audit was not run.
