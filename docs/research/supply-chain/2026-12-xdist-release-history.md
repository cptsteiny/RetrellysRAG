# Release-history review: pytest-xdist and execnet (SEC-302)

Access date for every URL below: 2026-12-06. Research was web-only; nothing was installed or downloaded. Labels: **[P]** verified from a primary source (PyPI JSON or page, the project's repository, its documentation); **[S]** secondary; **[U]** unverified.

## 1. The question

Which version of `pytest-xdist` and of `execnet` (its only runtime dependency) is the newest released before the lock's `exclude-newer` cutoff, and do their licence, maintainers, publishing route, yanks, advisories, install behaviour, size, dependencies and (for xdist) `-n 0` and worker-count behaviour allow adding them as dev dependencies?

Cutoff: `exclude-newer = "2026-11-22T00:00:00Z"` in `pyproject.toml`, `[tool.uv]`. Locked pytest: 9.2.0 (`uv.lock`).

## 2. Conclusion

- **Versions: pytest-xdist 3.8.0 (uploaded 2025-07-01) and execnet 2.1.2 (uploaded 2025-11-12).** Both are the latest releases on PyPI; no release of either exists after the cutoff. **[P]** ([xdist JSON](https://pypi.org/pypi/pytest-xdist/json), [execnet JSON](https://pypi.org/pypi/execnet/json))
- **Licence: MIT for both**, no custom terms, no bundled binary code (pure-Python `py3-none-any` wheels).
- **Publishing: both use Trusted Publishing with PyPI attestations** (GitHub Actions, workflow `deploy.yml`, environment `deploy`).
- **No advisories, no yanks of the chosen versions, no compromise found.**
- **pytest compatibility: xdist needs `pytest>=7.0.0`; the lock has 9.2.0. Satisfied.** execnet needs nothing at runtime.
- **`-n 0` with `--dist worksteal` runs in-process, with no workers.** xdist 3.8.0 sets `dist = "no"` and `tx = []` when `numprocesses == 0`, so no `DSession` is created.
- **Concerns (minor):** 3.8.0 is 17 months old; the newest xdist's Python classifiers stop at 3.13 (project uses 3.12 and 3.13: fine; 3.14 not listed, **[P]**). The xdist wheel has no `License ::` classifier (licence is in `license_expression`). Maintenance is by a pytest-dev organisation with no single-person route. The PyPI project page summary said 3.6.1 was also yanked; the JSON and changelog say it was not (section 5.1).

## 3. Summary table

| Item | pytest-xdist | execnet |
|---|---|---|
| Chosen version | 3.8.0 | 2.1.2 |
| Uploaded | 2025-07-01 13:30 UTC | 2025-11-12 09:56 UTC |
| Newer release exists | No | No |
| Licence (PyPI `license_expression`) | MIT | MIT |
| Licence file | MIT, "Copyright (c) 2010 Holger Krekel and contributors" | MIT text (copyright line not shown by the fetch tool) |
| Wheel | `pytest_xdist-3.8.0-py3-none-any.whl`, 46,396 bytes | `execnet-2.1.2-py3-none-any.whl`, 40,708 bytes |
| Sdist | 88,069 bytes | 166,622 bytes |
| Runs code at install | No (wheel; install is wheels-only, SEC-300) | No (same) |
| Own dependencies | `execnet>=2.1`, `pytest>=7.0.0`; extras only: `testing` (filelock), `psutil` (`psutil>=3.0`), `setproctitle` | None (extra `testing`: hatch, pre-commit, pytest, tox) |
| Requires Python | >=3.9 | >=3.8 |
| Publishing | Trusted Publishing, attestation, `pytest-dev/pytest-xdist`, `deploy.yml`, env `deploy` | Same pattern, `pytest-dev/execnet`, `deploy.yml`, env `deploy` |
| PyPI owners | Organisation pytest-dev: The_Compiler, anatoly, flub, hpk, pfctdayelise, ronny | hpk, nicoddemus, ronny (no organisation shown) |
| Yanked | 3.6.0 only ("fatal regression when combined with pytest-cov") | None in the 12 newest releases read |
| GitHub advisories | None published | None published |
| OpenSSF malicious-packages entry | None (directory 404) | None (directory 404) |

## 4. Findings by package

### 4.1 pytest-xdist 3.8.0

- **Release and cutoff.** The JSON lists 3.8.0 (2025-07-01) as the newest; 3.7.0 (2025-05-26) precedes it. No release after 3.8.0. **[P]** ([JSON](https://pypi.org/pypi/pytest-xdist/json))
- **Licence.** `license_expression` MIT, `license` field empty, licence file `LICENSE`. Repository `LICENSE` is MIT, "Copyright (c) 2010 Holger Krekel and contributors". `pyproject.toml` declares `license = "MIT"` and has no licence classifier. **[P]** ([JSON](https://pypi.org/pypi/pytest-xdist/json), [LICENSE](https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/LICENSE), [pyproject](https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/pyproject.toml)). The change to a PEP 639 SPDX identifier is in the 3.7.0 changelog ([changelog](https://pytest-xdist.readthedocs.io/en/stable/changelog.html)).
- **Maintainers.** Organisation pytest-dev; owners The_Compiler, anatoly, flub, hpk, pfctdayelise, ronny. Author line "holger krekel and contributors". **[P]** ([JSON](https://pypi.org/pypi/pytest-xdist/json), [project page](https://pypi.org/project/pytest-xdist/))
- **Publishing.** The project page says both files were uploaded through Trusted Publishing with attestations. The wheel's provenance object shows publisher GitHub, repository `pytest-dev/pytest-xdist`, workflow `deploy.yml`, environment `deploy`, predicate PyPI publish v1, DSSE entry in the transparency log. **[P]** ([provenance](https://pypi.org/integrity/pytest-xdist/3.8.0/pytest_xdist-3.8.0-py3-none-any.whl/provenance), [page](https://pypi.org/project/pytest-xdist/)). The sdist's provenance object was not fetched separately; the page statement covers both files. **[S-level for the sdist]**.
- **Yanks.** 3.6.0 (2024-04-19) yanked: "fatal regression when combined with pytest-cov"; fixed in 3.6.1 (a deadlock with execnet's `main_thread_only` execmodel). Not a security yank. **[P]** ([JSON](https://pypi.org/pypi/pytest-xdist/json), [changelog](https://pytest-xdist.readthedocs.io/en/stable/changelog.html)). 3.8.0 is not yanked.
- **Advisories.** The repository shows "There aren't any published security advisories" ([advisories](https://github.com/pytest-dev/pytest-xdist/security/advisories)). **[P]** The changelog for 3.6.0 to 3.8.0 describes no security fix. **[P]** OSV was not queried (its API needs POST; the fetch tool received HTTP 405, [api.osv.dev](https://api.osv.dev/v1/query)). A search that returns nothing is not evidence of absence.
- **Compromise.** `osv/malicious/pypi/pytest-xdist` in the OpenSSF malicious-packages repository returns 404 ([check](https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/pytest-xdist)). **[P]** for that repository state on that day; it lags reports. No general web search was run this time.
- **Install-time code.** Wheel `py3-none-any` (pure Python): no install script. Build backend is `setuptools.build_meta` (with `setuptools-scm`), which matters only for the sdist, which the project's wheels-only install (SEC-300) never builds. **[P]** ([pyproject](https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/pyproject.toml))
- **Size.** Wheel 46,396 bytes; sdist 88,069 bytes. **[P]**
- **Dependencies.** `execnet>=2.1`, `pytest>=7.0.0`. Optional extras are not installed by default. **[P]** ([JSON](https://pypi.org/pypi/pytest-xdist/json)). The locked pytest 9.2.0 satisfies `>=7.0.0`. **[P]** (`uv.lock`). **[U]** Whether xdist 3.8.0 works without warnings on pytest 9.2.0: its classifiers list Python 3.9 to 3.13, but I did not find a statement of tested pytest versions. Task 6's measurement will show it.

#### `-n 0` with `--dist worksteal` (3.8.0 source, `src/xdist/plugin.py`)

Read from the source ([plugin.py](https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/src/xdist/plugin.py)); the fetch tool summarised the code and quoted only short lines, so the logic below is a summary of the code, not a copy. **[P]** for source, summarised.

- `pytest_cmdline_main` (`tryfirst`): if `numprocesses` is truthy it sets `dist` to `load` only when `dist == "no"`, caps by `--maxprocesses`, and sets `tx = ["popen"] * numprocesses`. If `numprocesses == 0` it sets `config.option.dist = "no"` and `config.option.tx = []`. This happens whatever `--dist` was given, so `--dist worksteal` is overwritten with `no`.
- `_is_distribution_mode(config)` returns `dist != "no" and bool(tx)`. With `-n 0` both conditions fail, so `pytest_configure` creates no `DSession`: **tests run in the one main pytest process, with no worker processes.**
- The `--dist` option default is `"no"`. Without `-n`, the same path leaves xdist inactive.
- `--pdb` is no longer an error with `-n0` since 3.6.0 (#937, changelog). With `-n >0` and `--pdb`, xdist raises `UsageError` ("--pdb is incompatible with distributing tests; try using -n0 or -nauto").
- Docs: with xdist disabled (`-n0` for example), `worker_id` is `"master"` ([how-to](https://pytest-xdist.readthedocs.io/en/stable/how-to.html)). **[P]**
- `worksteal` was introduced in 3.2.0; 3.2.1 fixed a hang; 3.7.0 made the steal command atomic ([changelog](https://pytest-xdist.readthedocs.io/en/stable/changelog.html)). **[P]**
- **[U]** Behaviour confirmed by running: not done (no installs allowed). Task 6 should confirm with a planted test that `os.getpid()` is the same in `-n 0 --dist worksteal` and that `worker_id == "master"`.

#### `pytest_xdist_auto_num_workers` hook and `PYTEST_XDIST_AUTO_NUM_WORKERS`

- Applies to `-n auto` and `-n logical` only; `parse_numprocesses` accepts `auto`, `logical` or an integer. An explicit `-n 4` or `-n 0` ignores the hook and the variable. **[P]** (source, same file)
- Hook order of precedence in 3.8.0: (1) `PYTEST_XDIST_AUTO_NUM_WORKERS` if it parses as an integer (a non-numeric value gives a warning and is ignored); (2) `psutil.cpu_count(logical=...)` if psutil is installed (`logical=False` for `auto`, `True` for `logical`); (3) `os.sched_getaffinity(0)` where available; (4) `os.cpu_count()` or `multiprocessing.cpu_count()` (a special case returns 2 when `TRAVIS == "true"`); (5) 1 if undeterminable. **[P]** (source summary)
- `pytest_cmdline_main` calls `config.hook.pytest_xdist_auto_num_workers(config=config)`. It is a `firstresult` hook in xdist's `newhooks.py` per general knowledge; **[U]** (I did not read `newhooks.py`), so whether a project plugin or `conftest.py` implementation overrides xdist's default must be confirmed in Task 6/7 before relying on it. The conftest must be loaded early enough: the hook is called in `pytest_cmdline_main`, so a root `conftest.py` is loaded by then, but this is **[U]**.
- The variable was added in 3.0.2 (#792); 3.2.0 made xdist's own tests pass with it set (#870) ([changelog](https://pytest-xdist.readthedocs.io/en/stable/changelog.html)). **[P]**
- The how-to docs page fetched did not mention the variable or the hook ([how-to](https://pytest-xdist.readthedocs.io/en/stable/how-to.html)); other doc pages were not read. Not finding it there is not proof it is undocumented.

### 4.2 execnet 2.1.2

- **Release.** 2.1.2 (2025-11-12) is the newest; 2.1.1 (2024-04-08) precedes it. None after the cutoff. **[P]** ([JSON](https://pypi.org/pypi/execnet/json))
- **Licence.** `license_expression` MIT, `license` field empty, file `LICENSE`. The repository `LICENSE` text is MIT; the fetch tool did not show the copyright line ([LICENSE](https://raw.githubusercontent.com/pytest-dev/execnet/v2.1.2/LICENSE)). **[P]** for MIT; copyright holder **[U]**.
- **Maintainers.** PyPI owners hpk, nicoddemus, ronny; author "holger krekel and others"; repository under the `pytest-dev` organisation. **[P]** ([JSON](https://pypi.org/pypi/execnet/json)). PyPI shows no organisation for the project.
- **Publishing.** Wheel provenance: GitHub, `pytest-dev/execnet`, `deploy.yml`, environment `deploy`, PyPI publish attestation v1. **[P]** ([provenance](https://pypi.org/integrity/execnet/2.1.2/execnet-2.1.2-py3-none-any.whl/provenance)). The sdist's provenance was not fetched. The project page's file table could not be read (the page returned an error to the fetch tool). **[U]** for sdist attestation.
- **Yanks.** None among the 12 newest releases (2.1.2 back to 1.6.1). Older releases were not read. **[P]** for what was read.
- **Advisories.** None published on the repository ([advisories](https://github.com/pytest-dev/execnet/security/advisories)). OpenSSF malicious-packages directory: 404 ([check](https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/execnet)). Same limits as above.
- **Install-time code and size.** Pure-Python wheel, 40,708 bytes; sdist 166,622 bytes. No runtime dependencies (all `requires_dist` entries are in the `testing` extra). **[P]**
- **Note on what execnet does.** execnet starts and talks to Python subprocesses (xdist uses its `popen` gateway). This is the intended design, not a defect; it matters for the project's process-launch guard (MST-020) in test code only if the scan covers site-packages, which it should not. **[U]** the scan's scope was not read.

## 5. Discrepancies and cross-checks

1. **3.6.1 yank.** The fetch tool's summary of the xdist project page said "Version 3.6.0 was yanked ... Its replacement, 3.6.1, was also yanked." The JSON for the whole project (3.6.1 `yanked: false`) and the per-release JSON (`yanked: false` for the release and both files) and the changelog all say 3.6.1 is not yanked ([3.6.1 JSON](https://pypi.org/pypi/pytest-xdist/3.6.1/json)). I take the JSON as primary and treat the page summary as a mistake by the summarising tool. It does not affect the chosen version, 3.8.0.
2. A search of the xdist repository's advisories and of the malicious-packages directory returning nothing is not evidence of absence.
3. No fetched page contained text addressed to an AI assistant.

## 6. Recommendation

Add `pytest-xdist` 3.8.0 as a dev dependency; `execnet` 2.1.2 follows as its transitive dependency. Both pass the licence, publishing-route and advisory checks. Task 6 should (a) pin by the lock (the wheel hashes), (b) confirm by a planted test that `-n 0 --dist worksteal` runs in-process, and (c) confirm that a project implementation of `pytest_xdist_auto_num_workers` (or the environment variable) caps `-n auto`, if Task 7 depends on it. Prefer an explicit integer `-n` or the variable over the hook if (c) fails.

## 7. What could not be verified

1. OSV was not queried directly (POST API gave HTTP 405); only the GitHub advisory pages and the malicious-packages directory were read.
2. The xdist sdist's and execnet's sdist attestation; the execnet project page's file table; the execnet copyright line.
3. Whether the hook is `firstresult` and loaded early enough for a `conftest.py` implementation to take effect (section 4.1).
4. Behaviour of 3.8.0 with pytest 9.2.0 (declared `>=7.0.0` only; not run).
5. No broad web search for compromise reports for these two names was run; only the malicious-packages directory check.
6. Yanks older than the 12 newest releases of execnet; full xdist history beyond the 12 newest (the changelog mentions 3.6.0 only).
7. The how-to documentation page did not cover the environment variable or hook; the source file was the authority, read through a summarising tool, so short quotes only.

## 8. Register fields (ready to paste into `supply-chain/register.toml`)

`size_bytes` is the wheel, as named in the lock for the pure-Python wheel. `reviewed` is the date of this report.

```toml
[pytest-xdist]
licence = "MIT"
maintainer = "pytest-dev organisation"
release_history_checked = true
runs_code_at_install = false
size_bytes = 46396
reviewed = 2026-12-06
note = "3.8.0 (uploaded 2025-07-01), Trusted Publishing with attestations; evidence in docs/research/supply-chain/2026-12-xdist-release-history.md. Needs execnet>=2.1 and pytest>=7.0.0. 3.6.0 was yanked (regression with pytest-cov). No advisories found."

[execnet]
licence = "MIT"
maintainer = "pytest-dev organisation (repository); three individual PyPI owner accounts"
release_history_checked = true
runs_code_at_install = false
size_bytes = 40708
reviewed = 2026-12-06
note = "2.1.2 (uploaded 2025-11-12), Trusted Publishing with attestations on the wheel; transitive dependency of pytest-xdist, no runtime dependencies of its own. Evidence in docs/research/supply-chain/2026-12-xdist-release-history.md. No yanks among the 12 newest releases; no advisories found."
```

Set `release_history_checked = true` only after the coordinator has checked this report (plan: "Task 3 is checked by the coordinator").

## 9. Sources

- https://pypi.org/pypi/pytest-xdist/json
- https://pypi.org/pypi/pytest-xdist/3.6.1/json
- https://pypi.org/project/pytest-xdist/
- https://pypi.org/integrity/pytest-xdist/3.8.0/pytest_xdist-3.8.0-py3-none-any.whl/provenance
- https://pypi.org/pypi/execnet/json
- https://pypi.org/pypi/execnet/2.1.2/json
- https://pypi.org/integrity/execnet/2.1.2/execnet-2.1.2-py3-none-any.whl/provenance
- https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/src/xdist/plugin.py
- https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/pyproject.toml
- https://raw.githubusercontent.com/pytest-dev/pytest-xdist/v3.8.0/LICENSE
- https://raw.githubusercontent.com/pytest-dev/execnet/v2.1.2/LICENSE
- https://pytest-xdist.readthedocs.io/en/stable/changelog.html
- https://pytest-xdist.readthedocs.io/en/stable/how-to.html
- https://github.com/pytest-dev/pytest-xdist/security/advisories
- https://github.com/pytest-dev/execnet/security/advisories
- https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/pytest-xdist
- https://github.com/ossf/malicious-packages/tree/main/osv/malicious/pypi/execnet
- https://api.osv.dev/v1/query (HTTP 405)
