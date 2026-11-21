# Supply-chain policy

This directory holds the files the supply-chain checks read (spec 15 section 19, SEC-300 to
SEC-305). The checks are standard-library scripts under `tools/supply_chain/`; CI runs them
(M0 plan, Task 4) and so can you.

| File | Holds | Checked by |
|---|---|---|
| `policy.toml` | The licence allow-list, the deny list and the owner-approved MPL-2.0 packages (SEC-301, D-045) | `licence_scan.py`, `lock_checks.py` |
| `register.toml` | One review entry per direct dependency (SEC-302) | `register_check.py` |
| `../uv.lock` | Every runtime and dev package, pinned with hashes (SEC-300) | `lock_checks.py`, `advisory_audit.py`, `licence_scan.py` |
| `../plugin/runtime/uv.lock` | The locked set users install from through the launcher (PLG-032) | the same three scripts; `lock_checks.py` also compares it with the root lock |

## Running the checks

```
uv run python tools/supply_chain/licence_scan.py     # SEC-301, MST-022, MOD-253
uv run python tools/supply_chain/register_check.py   # SEC-302
uv run python tools/supply_chain/lock_checks.py      # SEC-300, SEC-303, MOD-250, MST-050
uv run python tools/supply_chain/advisory_audit.py   # SEC-304 (needs network)
```

Each prints its problems and a summary line, and exits 1 when there is a problem.

* `licence_scan.py` reads the installed distributions only. A package the lock names for
  another operating system (`pywin32`, `colorama`, `pywinpty`) is not installed on this
  system; the script lists it and the scan on the system that installs it covers it, which is
  why CI runs on Windows, macOS and Linux.
* `advisory_audit.py` sends the names and versions of the locked packages (nothing else) to
  `api.osv.dev`. It fails on a high or critical advisory with a fixed version above the
  locked one. It only warns when a high advisory has no fix, and when an advisory carries no
  severity word and no CVSS v3 vector (CVSS v4 vectors are not scored); read those by hand.
  The audit is also not run by the test suite, which uses a fake database.

## Refreshing the lock (SEC-303)

The locks are updated by a deliberate refresh, never as a side effect. A release younger than
7 days is not adopted, so a compromised release has time to be found.

Lock refresh date: 2026-11-20

The line above records the date of the last refresh. `lock_checks.py` reads it and fails when
`exclude-newer` is less than 7 days before it (or before today, if the date is wrong), when an
artifact has no `upload-time`, or when an upload is newer than `exclude-newer`. Change the date
in the same commit as the lock.

1. Set `exclude-newer` in `[tool.uv]` of `pyproject.toml` and of `plugin/runtime/pyproject.toml`
   to the refresh date minus 7 days (midnight UTC, for example `2026-11-13T00:00:00Z` for a
   refresh on 2026-11-20), and update the `Lock refresh date` line above.
2. Run `uv lock --upgrade`, then `uv lock --project plugin/runtime --upgrade`. The runtime lock
   must hold the same releases and hashes as the root lock; `lock_checks.py` compares them.
   Build the first-party wheel first when its version changed (see the limit below).
3. Run the four scripts above and `uv run pytest`. A new package needs a licence the policy
   allows; one that does not is an owner decision, and the allow-list is not widened to
   make a check pass.
4. Add a `register.toml` entry for each new direct dependency.
5. Commit both `pyproject.toml` files and both `uv.lock` files together.

Limit of the runtime lock in M0 (owner decision pending): the first-party wheel
`retrellysrag` is found through `find-links = ["wheels"]` and uv records it by path only, with
no hash. `--locked` therefore does not pin its content. `lock_checks.py` names that one package
as the exception and refuses any other unhashed or non-PyPI package. The exception is
structural: the entry must have `source = { registry = "wheels" }`, no sdist, and wheels recorded
as `{ path = "<file name>.whl" }` only (no URL, no hash, no directory part, no `..`); any other
form is checked as an ordinary package and fails. M1 replaces the wheel with the PyPI release
(D-047), which carries hashes, and the exception is then removed from `FIRST_PARTY_PACKAGES` in
`tools/supply_chain/_sc_common.py`.

Two more facts about this wheel. `plugin/runtime/wheels/` is git-ignored, so a clean checkout has
no wheel until `uv build --wheel --out-dir plugin/runtime/wheels` is run, and `--locked` fails
until then. The package version stays `0.1.0.dev0` between builds, so a persistent runtime
environment keeps the wheel it first installed until the version changes: after rebuilding the
wheel, bump the version (and refresh both locks) or remove the environment.

The install is wheels-only: `[tool.uv] no-build = true` makes uv refuse a source build
(SEC-300, PLG-032), and `lock_checks.py` fails when a package has no wheel.

## Adding to the lists

* A licence identifier on the allow-list, or an MPL-2.0 package on `mpl_approved`, is an
  owner decision recorded in the decision log (D-045).
* The deny list holds package names that fail whatever licence they declare (ING-122,
  TIR-282, SEC-302, MOD-251).
