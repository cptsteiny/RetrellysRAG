# M0 supply-chain checks made strict (owner decision of 2026-11-21)

Review items: R4-F10 (a, c), R4-F11 (a, c). Requirements: SEC-300, SEC-301, SEC-304, PLG-168.
Test first: `tests/tools/test_supply_chain_strict.py` was written and run red (import error, then
18 assertion failures) before any code changed.

## Files

Created: `tools/supply_chain/_sc_markers.py`, `tests/tools/test_supply_chain_strict.py`.
Changed: `tools/supply_chain/advisory_audit.py`, `licence_scan.py`, `lock_checks.py` (note text
only), `_sc_common.py` (policy helpers, PLG-168 comment), `supply-chain/policy.toml`,
`supply-chain/README.md`, `tests/tools/test_supply_chain.py` (one test renamed and inverted:
`test_advisory_audit_unscored_with_a_fix_fails__SEC_304`).

## What each check does now

1. **Unscored advisories (R4-F10 a, c).** `Advisory.blocking` is true for an unscored one
   (UNKNOWN: no label, no CVSS v3 score, CVSS v4-only included) with a fixed version above the
   locked one, unless `[advisory_ignore]` names it. Entry: key = advisory id; fields `package`,
   `reason`, `reviewed`, `expires` (all required; `expires` is the last day it applies, so an
   entry applies through that day). An expired entry is printed as a note and no longer applies.
   An incomplete entry exits 2. The real `policy.toml` has an empty `[advisory_ignore]`. A fix
   recorded only as a `versions` list or a `GIT` range (no ECOSYSTEM/SEMVER range for the
   package) sets `fix_unknown`; the line is `WARN ... fix status unknown` for high, critical or
   unscored advisories and never fails. The final line says WARN lines need a human.
2. **Unscanned packages (R4-F11 a).** `_sc_markers.py` holds the rule, documented in its docstring
   and in the README: CI system = the matrix (3 runners x Python 3.12/3.13, patch tried at 0 and
   99; a test keeps the lists equal to `ci.yml`); roots = the lock's own `virtual`/`editable`
   projects; edges followed when their PEP 508 marker is true; the root contributes
   `dependencies` and the `dev` group only (what `uv sync --locked --no-build` installs), not
   extras or other groups; `extra = [...]` on an edge pulls in the target's optional
   dependencies; an unreadable marker counts as false (fail closed) and is printed. Locked
   registry packages reached by no system, over both locks, fail unless `[licence_unscanned]`
   (key = package; `reason`, `reviewed`; optional `licence`, checked against `allow`) names them.
   Stale entries are a note, not a failure. `httpx2-jsfetch` is entered.
3. **Contradicting licence text (R4-F11 c).** With no `License-Expression`, a free-text `License`
   that names a licence family (GPL, LGPL, AGPL, MPL, Apache, MIT, BSD, ISC, PSF, zlib, CC0,
   proprietary or non-commercial, source-available) that no licence classifier names gives
   `unknown: ...` and fails. `MIT License` against an MIT classifier, and text naming nothing
   known, pass.
4. **PLG-168.** The `lock_checks.py` note for the first-party wheel, the `_sc_common.py` comment
   and the README cite PLG-168; `test_first_party_exception_cites_plg_168__SEC_300__PLG_168`
   checks the printed note.

## Commands and results

* `uv run pytest -q tests/tools`: 271 passed.
* `uv run ruff check tools tests/tools`: all checks passed. `uv run ruff format --check tools
  tests/tools`: 26 files already formatted. (A bare `uv run ruff check` currently reports 2
  errors in `tests/storage/test_sqlite.py`, another agent's uncommitted work; not touched.)
* `licence_scan.py` exit 0 (0 failures in 39 distributions, 1 package no CI system installs, it
  being the reviewed `httpx2-jsfetch`); `register_check.py` exit 0; `lock_checks.py` exit 0
  (note cites PLG-168). `advisory_audit.py` was not run live; `main([])` runs against the real
  locks and real policy with a fake fetch inside the tests.
* `trace_check.py --milestone M0` reports 2 untested requirements, STO-197 and STO-198, which
  belong to the storage work in the tree, not to this change.
* The full `uv run pytest` was started and timed out in the foreground; only `tests/tools` is
  claimed.

## Assumptions and deviations

* The ignore list covers unscored advisories only. A labelled or scored high or critical advisory
  with a fix fails whatever the list says; the owner's decision named only the unscored case.
* The lock records no licence metadata, so the `httpx2-jsfetch` entry stands in: its reason says
  the licence was not read offline, and no `licence` is recorded. A human should read it and add
  `licence`.
* The unscanned rule is lock-based and runs on every system and in every job that runs
  `licence_scan.py`, not only in the supply-chain job, because the answer does not depend on the
  system. `ci.yml` is unchanged.
* `CI_GROUPS = ("dev",)` assumes uv's default group set. CI extras (R4-F11 e) are not synced, so
  a package reached only through an extra would need an entry; M0 has none.
* Not done (outside the dispatch): R4-F11 b and d (nameless distributions were already fixed in
  an earlier unit; git and path packages in `locked_names` are unchanged).
