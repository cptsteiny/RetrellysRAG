# M0 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the `implementer` agent runs one task; at most four are in flight (CLAUDE.md; raised from two by the owner on 2026-11-20).

| | |
|---|---|
| Status | approved by the owner, 2026-11-20; **complete**, 2026-11-29 (commit 21814c3). Kept as the approved record: counts and text below are as approved, except the requirement map, which was kept current. As built: 222 IDs (STO-197 to STO-199 added by the M0 review). Outcomes: `docs/plans/reviews/m0-audit.md`; lessons and carry-forward: `docs/plans/m0-lessons.md` |
| Milestone | M0 - Foundation (spec 16 section 3) |
| Written | 2026-11-20 |
| Requirement IDs | 219 (spec 16 section 11, rows placed in M0; STO-235 added by D-102) |
| Exit criteria | RDM-100 to RDM-105 |

**A user can** (a developer): `uv sync`, run `uv run pytest`, start the worker loop from a test or a Python entry point (the `retrellys worker` command is M1), and drive test-only tools through the command line and the MCP layer. Nothing searches yet.

**Goal:** Build the skeleton every later milestone stands on: storage (data home, registry, base corpus tables, migrations, originals, epoch), jobs and the worker lease with the worker loop, layered configuration (default and user layers), the MCP tool layer and its conformance harness on test-only tools, the CLI skeleton with terminal approval, the plugin launcher and `runtime/` lock, and the supply-chain, spec and trace checks.

**Architecture:** One Python package `retrellysrag` under `src/`, laid out as master spec section 3.3. Storage is the only subpackage that opens a database or file of the data home and exposes `Protocol`s whose defaults are SQLite and plain files. The MCP server and the CLI both call one engine facade (`engine/`), which validates parameters against tool specs, applies approval, and wraps results and errors in the envelope of spec 10. No production tool exists in M0: every tool-layer test runs against test-only tools defined under `tests/support/`. Repository checks (spec map, trace, licences, advisories, lock) are standard-library scripts under `tools/`, not part of the package.

**Tech Stack:** Python 3.12 and 3.13 (uv-managed), stdlib `sqlite3`, `tomllib`, `argparse`; `mcp` (MCP SDK), `filelock`, `psutil`, `tomlkit`; `pytest`, `pytest-timeout`, `ruff`, `jsonschema`, `pywinpty` (Windows only) for development; GitHub Actions on Windows, macOS and Linux.

**Spec:** `docs/specs/16-roadmap.md` section 3 and the M0 rows of section 11; the owner sections are spec 00 (sections 3, 5, 9, 11, 12), 01 (DAT-001 to DAT-004), 02 (sections 1 to 5, 10 to 18, 20, 21), 10 (sections 3, 4, 7, 10, 18, 19), 11 (sections 3, 4, 11, 12, 13), 12 (sections 2 to 6, 11 to 13), 15 (section 19 SEC-300 to SEC-305). Read the decision log (D-001 to D-100) before any task; it wins over every line below.

## Global Constraints

- Python `requires-python = ">=3.12,<3.14"`, uv-managed only (`[tool.uv] python-preference = "only-managed"`), never the system Python (MST-051, CLAUDE.md rule 7).
- SQLite 3.43 or later with FTS5 and `RETURNING`; otherwise `STO_SQLITE_UNSUITABLE` (STO-002).
- Licence allow-list: MIT, MIT-0, MIT-CMU, Apache-2.0, BSD-2-Clause, BSD-3-Clause, 0BSD, ISC, PSF-2.0, Zlib, CC0-1.0; MPL-2.0 only for `certifi` and `tqdm`; deny list of ING-122 plus `leidenalg`, `python-igraph`, `cdlib`, `graph-tool` (TIR-282) and `litellm` (SEC-302) (D-045, SEC-301).
- A locked release younger than 7 days is not adopted (SEC-303). Lock date 2026-11-20 gives `exclude-newer = "2026-11-13T00:00:00Z"`.
- Hashes are SHA-256 lowercase hex (MST-060). Timestamps are UTC, `YYYY-MM-DDTHH:MM:SS.sssZ` (DAT-004, spec 10 section 3.2).
- Every error has `code`, `message` (at most 300 characters, no document text, query text, path or secret), `retryable`, `hint` (MST-100, API-034). Codes start with a prefix of master section 13 (MST-101).
- Every test function name carries each requirement ID it verifies, written with an underscore (`STO-166` becomes `STO_166`) after a double underscore: `test_crash_recovery__STO_166__MST_092` (CLAUDE.md rule 3, RDM-100).
- No dependency is added that this plan does not name. Each named one is checked by the licence scan of Task 3 before it stays (CLAUDE.md rule 5).
- Every test that starts a process, a launcher or a worker uses a data home whose path contains a space and a non-ASCII character (macOS audit T5): the fixture `data_home` gives `<tmp>/data home é/`.
- No log line holds document text, query text or a secret (STO-289, CFG-354). No committed file holds a personal name, an email address or a local user path (CLAUDE.md rule 10).
- Nothing in `src/` downloads, installs, `exec`s or `eval`s code (SEC-305).

## Review Focus

The inputs below are implied by the specs but no requirement names them. Each has a test in the owning task.

1. **A data home path with spaces and non-ASCII characters** on every system: every storage, worker, CLI and launcher test uses the `data_home` fixture (Global Constraints); Task 11 adds a path-check test on a name in NFD form on macOS.
2. **A `config.toml` saved with a byte-order mark or CRLF line endings** (a Windows editor): read without error and rewritten with the same line endings (Task 9, `test_crlf_and_bom_file_round_trips__CFG_046`).
3. **A CLI `--<name>-file` that is not UTF-8 JSON, or is empty**: exit 2 with `PLG_USAGE`, nothing run (Task 24, `test_bad_json_file_is_usage_error__PLG_204`).
4. **Disk full while an original is written**: the temporary file is removed, no `originals` row is written, `STO_DISK_FULL` is raised (Task 15, `test_disk_full_during_put__STO_288__STO_140`).
5. **A process killed between two migration scripts**: the database stays at the last applied version with its backup, and the next write-open finishes the rest (Task 12, `test_kill_between_scripts_resumes__STO_253`).

---

## Owner points settled at approval (2026-11-20)

| # | Point | Settled |
|---|---|---|
| 1 | PLG-905 part A must record a pending approval, but `pending_approvals` was an M1 table | D-102 (a): the table is created in the M0 registry migration; its rules (STO-032) and `retrellys approve` stay M1. Tasks 13, 14, 22, 25 |
| 2 | API-111 and CFG-057 refused the toolset `work` that D-072 added | Specs 10 and 12 corrected to accept `query`, `admin` and `work`. Tasks 10, 23 |
| 3 | The macOS open-file limit (audit T3) had no requirement | D-102 (b): STO-235 added to spec 02 section 13 (M0). Task 20 |
| 4 | The byte encoding of derived identifiers | D-101, stated in master section 5. Task 6 |

## Choices this plan makes

These are implementation choices within the specs. None changes a requirement.

| Choice | Reason |
|---|---|
| Build backend `uv_build` (MIT OR Apache-2.0), `src/` layout | uv's own backend, no extra tool |
| CLI on stdlib `argparse`, generated from tool specs | No dependency; flags follow PLG-202 mechanically |
| Wheels-only option is uv's `--no-build` (PLG-032 asks the plan to name it) | Refuses every source build |
| Human output in M0: the result object without `notices`, as 2-space indented JSON on standard output; notices and errors on standard error per PLG-311 | Spec 11 defines no human layout for test tools; each M1 command defines its own |
| Test-only tools live in `tests/support/fixture_tools.py`; the production catalog is empty in M0 | No test code ships in the package; CFG-050 forbids a variable that would switch them on |
| The CLI and the MCP layer take the catalog as an argument; tests pass the fixture catalog, `tests/support/cli_entry.py` runs the CLI with it in a subprocess | Same code path as production |
| Repository checks are stdlib scripts under `tools/`, run with `uv run python tools/<script>.py` | Not shipped; run in CI and by tests |
| Policy files under `supply-chain/`: `policy.toml` (allow, deny, MPL list) and `register.toml` (SEC-302) | One place beside the scan, as SEC-301 asks |
| Advisory audit queries the OSV API (`api.osv.dev`) from a stdlib script | Severity and fixed versions in one source; no extra tool in the lock |
| The macOS durability fix (audit T2): `fcntl.F_FULLFSYNC` for originals and `PRAGMA checkpoint_fullfsync = ON` on macOS | `os.fsync` does not flush the drive cache on macOS |

## New dependencies (licences checked on PyPI, 2026-11-20)

| Package | Group | Licence (PyPI metadata) | Why | Note |
|---|---|---|---|---|
| `mcp` (2.x) | runtime | MIT | MCP protocol for the tool layer (spec 10) | Pulls `mcp-types`, `httpx2`, `jsonschema`, `pydantic`, `pyjwt[crypto]`, `opentelemetry-api`, `python-multipart`, `sse-starlette`, `starlette`, `uvicorn`, `anyio`, `typing-extensions`, `typing-inspection`, `pywin32` (Windows). Each is scanned in Task 3; expected licences MIT, BSD-3-Clause, Apache-2.0, PSF-2.0 |
| `filelock` (4.x) | runtime | MIT (`license_expression`) | OS lock for the lease, slots, migration and config writes (STO-193, research 04 section 9.4) | 4.2.12 is younger than 7 days; the lock takes the newest release before the cutoff. Fallback named by spec 02: `portalocker` (BSD-3-Clause) |
| `psutil` | runtime | BSD-3-Clause | `disk_partitions` for STO-013; process suspend in tests | |
| `tomlkit` | runtime | MIT (`license_expression`) | Comment-preserving `config.toml` writes (CFG-046; spec 12 open point 5 confirmed) | |
| `pytest` | dev | MIT | Tests | |
| `pytest-timeout` | dev | MIT | Bounds multi-process tests | 2.5.0 is yanked; 2.4.0 |
| `jsonschema` | dev (also runtime through `mcp`) | MIT | Result schemas of API-181 | |
| `ruff` | dev | MIT | Lint and format | 0.17.6 is younger than 7 days |
| `pywinpty` (Windows only) | dev | MIT (classifier) | Pseudo-terminal test of PLG-905 on Windows | |
| `uv_build` | build | MIT OR Apache-2.0 | Build backend | |

Install footprint, estimated before measuring: about 80 MB in `.venv` plus about the same in uv's cache. Task 1 measures it with a resolution that downloads nothing but metadata and asks the owner before `uv sync`.

## File structure

```
pyproject.toml, uv.lock, .python-version          Task 1
src/retrellysrag/
  __init__.py                                     __version__ = "0.1.0.dev0"
  model/   errors.py, notices.py, ids.py, timefmt.py, records.py, codes_shared.py
  config/  keys.py, registry.py, keys_m0.py, userfile.py, resolver.py, service.py, process.py, codes.py
  storage/ __init__.py (Protocols, re-exports), protocols.py, codes.py, oslock.py, durable.py,
           paths.py, sqlite.py, migrate.py, migrations/{corpus,registry,querylog}/0001_base.sql,
           registry.py, corpus.py, originals.py, jobs.py, lease.py, slots.py, worker.py,
           maintenance.py, copy.py, querylog.py, limits.py, __main__ (worker entry: worker.py main)
  security/ files.py                              private_dir, private_file (SEC-220 seam)
  engine/  facade.py, session.py, approval.py
  mcp/     toolspec.py, schema.py, validate.py, envelope.py, cursor.py, catalog.py, server.py, codes.py, __main__.py
  cli/     main.py, parser.py, output.py, terminal.py, commands.py, codes.py
plugin/bin/retrellys, plugin/bin/_data_home.py, plugin/runtime/pyproject.toml, plugin/runtime/uv.lock
tools/spec_check.py, tools/trace_check.py, tools/supply_chain/{licence_scan,register_check,lock_checks,advisory_audit}.py
supply-chain/policy.toml, supply-chain/register.toml, supply-chain/README.md
.github/workflows/ci.yml
NOTICE (IP summary added)
tests/conftest.py, tests/support/{fixture_tools,cli_entry,worker_entry,procs,job_kinds,lease_holder}.py
tests/{model,config,storage,platform,api,cli,plugin,tools,docs}/...
```

## Execution order

Tasks run in number order, except these pairs, which touch disjoint files and may run as two implementers at once: (2, 3), (5, 6), (8, 11), (15, 16), and (23, 24) once 22 is done. Task 7 runs before any other storage task (spec 16 section 3, risk 1).

**Owner, 2026-11-20:** up to four implementers may run at once, for tasks whose inputs are done and whose files do not overlap. From Task 18 on the waves are: (18, 20, 21, 26) once 17 is done; then (19, 22) once 18 and 21 are; then (23, 24) once 22 is; then 25 once 24 is; then 27; then 28. Task 19 removes the `xfail` marks of Tasks 9 and 18 as before.

---

## Phase A - Project and repository checks

### Task 1: Project skeleton

**Files:**
- Create: `pyproject.toml`, `.python-version` (`3.13`), `src/retrellysrag/__init__.py`, an empty `__init__.py` in each subpackage of the file structure, `tests/conftest.py`, `tests/test_project.py`
- Modify: `.gitignore` (add `plugin/runtime/wheels/`, `.retrellys-test/`)

**Interfaces:**
- Produces: package `retrellysrag` with `__version__: str = "0.1.0.dev0"`; console script `retrellys = "retrellysrag.cli.main:entry"`; pytest markers `slow`, `network`, `manual`, `completion`, `probe`; option `--run-manual`; fixture `data_home(tmp_path) -> Path` (creates nothing inside; path `<tmp>/data home é`); `addopts = "-m 'not completion and not manual and not network'"`.

- [ ] **Step 1: Write the failing test** `tests/test_project.py::test_managed_python_312_or_313__MST_051`: reads `pyproject.toml` with `tomllib`; asserts `project.requires-python == ">=3.12,<3.14"`, `tool.uv.python-preference == "only-managed"`, `tool.uv.exclude-newer == "2026-11-13T00:00:00Z"`, `tool.uv.no-build is True`; asserts `sys.version_info[:2] in {(3, 12), (3, 13)}`.
- [ ] **Step 2: Ask the owner** to approve, in one question: `uv python install 3.12` (about 100 MB, to test both Pythons, MST-051); resolving the lock (`uv lock`, which fetches package metadata from PyPI); and `uv sync` of the M0 dependency set (estimated about 80 MB in `.venv` plus about the same in uv's cache). After `uv lock`, report the number of locked packages and the total size of the wheels it names for this system before syncing.
- [ ] **Step 3: Write `pyproject.toml`**: `[build-system] requires = ["uv_build>=0.13,<0.14"]`, `build-backend = "uv_build"`; `dependencies = ["mcp>=2.3,<3", "filelock>=4,<5", "psutil>=7,<8", "tomlkit>=0.13,<1"]`; `[dependency-groups] dev = ["pytest>=9", "pytest-timeout>=2.4", "ruff>=0.15", "jsonschema>=4.20", "pywinpty>=3; sys_platform == 'win32'"]`; `[tool.uv] python-preference = "only-managed"`, `exclude-newer`, `no-build = true`; ruff `line-length = 100`, `target-version = "py312"`, `select = ["E", "F", "I", "UP", "B"]`; pytest `testpaths = ["tests"]`, `timeout = 120`, the markers and `addopts` above. `license = "Apache-2.0"`.
- [ ] **Step 4: After approval run** `uv python install 3.12`, `uv lock` (report the measurement), then `uv sync --locked`. If uv refuses to build the project itself under `no-build`, remove `no-build` from `[tool.uv]`, keep it out of the test, and record that CI installs with `uv sync --locked --no-install-project --no-build` followed by `uv sync --locked` (Task 4). Report which form worked.
- [ ] **Step 5: Run** `uv run pytest tests/test_project.py -v` (PASS) and `uv run --python 3.12 pytest tests/test_project.py -v` (PASS); `uv run ruff check` and `uv run ruff format --check`.
- [ ] **Step 6: Commit** `git add pyproject.toml uv.lock .python-version .gitignore src tests && git commit -m "M0 task 1: project skeleton"`.

### Task 2: Spec map check and trace check

**Files:**
- Create: `tools/spec_check.py`, `tools/trace_check.py`, `tests/tools/test_spec_check.py`, `tests/tools/test_trace_check.py`, `tests/docs/test_roadmap_rules.py`, `tests/docs/roadmap_snapshot.json`, `tests/tools/fixtures/specs_*` (small fixture spec trees)

**Interfaces:**
- Produces: `tools/spec_check.py`: `check(spec_dir: Path) -> SpecReport` with `defined: dict[str, tuple[str, int]]`, `duplicates`, `undefined`, `ranges: list[MapRange]`, `problems: list[str]`, `per_milestone: dict[str, int]`; `main(argv) -> int` printing exactly the lines of the RDM-006 script. `milestone_ids(spec_dir, milestone) -> set[str]`.
- Produces: `tools/trace_check.py`: `named_ids(tests_dir: Path) -> set[str]` (IDs found in test function names as `XXX_NNN`, in docstrings as `XXX-NNN`, and in `pytest.mark.req("XXX-NNN")`); `main(["--milestone", "M0"]) -> int` printing each untested ID of the milestone, one per line, sorted, then `untested: <n>`; exit 1 when `n > 0`, unless `--report-only` is given, which prints the same and exits 0 (used by CI while the milestone is in progress). Run as `uv run python tools/trace_check.py --milestone M0`.

- [ ] **Step 1: Write the failing tests.**
  - `test_spec_check_passes_on_repository__RDM_001`: `check(Path("docs/specs"))` has no duplicates, no undefined, no problems; `per_milestone["M0"] == len(milestone_ids(..., "M0"))`.
  - `test_every_prefix_partitions_001_to_999__RDM_002`: on the repository every prefix starts at 001 and ends at 999; on a fixture map with a gap at 050, `problems` contains `"XXX has a gap before 050"`.
  - `test_spec_check_reports_each_problem_kind__RDM_006`: fixture trees each give one of: duplicate ID, undefined reference, reversed range, overlap, gap; `main` exits 1 for each and 0 for the clean fixture; output matches the script's line formats.
  - `test_every_defined_id_is_placed__RDM_200`: no line of `problems` says `is in 0 ranges`.
  - `test_trace_check_finds_names_docstrings_markers__RDM_105`: on a fixture `tests/` tree, an ID in a function name, one in a docstring and one in a marker are found; an ID only in a comment is not; `main` prints the missing IDs and exits 1; with all named it prints `untested: 0` and exits 0.
  - `test_parts_rows_listed_in_open_points__RDM_003`: every map row whose `What` contains `parts` names IDs that appear in spec 16 open point 6.
  - `test_roadmap_has_no_dates_or_effort__RDM_004`: sections 3 to 10 of spec 16 contain no `YYYY-MM-DD` date and no effort unit (`person-days`, `weeks of work`, `hours of work`, `effort`).
  - `test_m0_plan_head_repeats_user_can__RDM_005`: the first 20 lines of `docs/plans/*-m0-foundation.md` contain spec 16's M0 "A user can" sentence verbatim.
  - `test_user_can_and_exit_criteria_match_snapshot__RDM_201`: SHA-256 of each milestone's "A user can" paragraph and exit-criteria rows equals `roadmap_snapshot.json`. A change fails until the snapshot is updated in a commit whose message records the owner's agreement.
  - `test_milestones_are_m0_to_m7__RDM_202`: the milestone headings of spec 16 are exactly M0 to M7 (D-041).
  - `test_m0_plan_maps_exactly_the_m0_ids__RDM_203`: the IDs in the first column of this plan's "Requirement map" table equal `milestone_ids("M0")`, and every row names a task and a test.
  - `test_m0_order_of_work__RDM_210`: every spec in `docs/specs/README.md` is `approved`; this plan's header says `approved`; `docs/prompts/kickoff-m0-foundation.md` exists. (This test fails until the plan is approved and the kickoff written, which happens before Task 1 runs.)
- [ ] **Step 2: Run** `uv run pytest tests/tools tests/docs -v`; expect failures (modules missing).
- [ ] **Step 3: Implement** `spec_check.py` as the RDM-006 script refactored into `check` and `main` with identical output, and `trace_check.py` with `ast` for names, docstrings and `pytest.mark.req` calls.
- [ ] **Step 4: Run** the tests (PASS) and `uv run python tools/spec_check.py` (prints `M0: 219`).
- [ ] **Step 5: Commit.**

### Task 3: Supply-chain checks

**Files:**
- Create: `tools/supply_chain/licence_scan.py`, `register_check.py`, `lock_checks.py`, `advisory_audit.py`; `supply-chain/policy.toml`, `supply-chain/register.toml`, `supply-chain/README.md`; `tests/tools/test_supply_chain.py`, `tests/tools/test_lock_checks.py`, `tests/tools/fixtures/` (lock, metadata and OSV fixtures)

**Interfaces:**
- Produces: `licence_scan.evaluate(expression: str | None, classifiers: list[str], name: str, policy: Policy) -> Verdict(ok: bool, reason: str)`; `scan_environment(policy) -> list[Finding]` (reads `importlib.metadata` of every installed distribution: `License-Expression`, else `License` when it is an SPDX expression, else `License ::` classifiers); `main() -> int`.
- Produces: `register_check.main() -> int` (every direct dependency in `pyproject.toml`, runtime and dev, has a `register.toml` entry with `licence`, `maintainer`, `release_history_checked`, `runs_code_at_install`, `size_bytes`, `reviewed`).
- Produces: `lock_checks.py`: `runtime_closure(lock: dict) -> set[str]` (packages reachable from the project's non-dev dependencies); `check_hashes(lock)`, `check_wheels(lock, pythons=("cp312", "cp313"), systems=("win_amd64", "macosx_arm64", "manylinux_x86_64"))`, `macos_minimum(lock) -> tuple[int, int]` (highest `macosx_<maj>_<min>_arm64` minimum among the wheels uv would pick, `py3-none-any` counting as no minimum), `check_cutoff(lock, exclude_newer)` (every `upload-time` at or before it); `main() -> int`.
- Produces: `advisory_audit.audit(packages: list[tuple[str, str]], fetch: Callable[[str, dict], dict]) -> list[Advisory]` and `main() -> int`; fails on an advisory whose severity is `HIGH` or `CRITICAL` (OSV `database_specific.severity`, else CVSS base score at least 7.0) and that has a fixed version above the locked one. `fetch` defaults to an HTTPS POST to `https://api.osv.dev/v1/querybatch` and GET `/v1/vulns/<id>`.

- [ ] **Step 1: Write the failing tests.**
  - `test_licence_rules__SEC_301`: table-driven over `evaluate`: `MIT` ok; `GPL-3.0-only` fails; `MIT OR GPL-3.0-only` ok; `MIT AND GPL-3.0-only` fails; `MPL-2.0` fails for `foo` and passes for `certifi`; `MPL-2.0 AND MIT` passes for `tqdm`; no expression with classifier `License :: OSI Approved :: MIT License` ok; no expression and no classifier fails with reason `unknown`; a denied name (`pymupdf`, `leidenalg`, `litellm`) fails whatever its licence.
  - `test_environment_passes_licence_scan__MST_022`: `scan_environment(load_policy())` returns no failure for the installed environment.
  - `test_runtime_closure_permissive__MOD_253`: every package of `runtime_closure(uv.lock)` that is installed passes `evaluate`.
  - `test_register_covers_direct_dependencies__SEC_302`: `register_check.main()` returns 0; with a fixture `pyproject.toml` that adds `foo`, it returns 1 and names `foo`.
  - `test_lock_hashes_and_wheels_only__SEC_300`: every non-project package in `uv.lock` has a hash on each artifact and at least one wheel; a fixture lock with an sdist-only package fails; `pyproject.toml` (or the CI install, per Task 1 Step 4) refuses builds.
  - `test_lock_respects_seven_day_cutoff__SEC_303`: `check_cutoff(uv.lock, exclude_newer)` passes: every `upload-time` in the lock is at or before `exclude-newer`; a fixture lock with a later upload fails. `supply-chain/README.md` states the refresh procedure: set `exclude-newer` to the refresh date minus 7 days, then `uv lock --upgrade`.
  - `test_advisory_audit__SEC_304`: with a fake `fetch`: a HIGH advisory with a fix fails; a HIGH advisory with no fix passes with a warning line; a MODERATE one with a fix passes; a CVSS 7.5 vector without `severity` fails.
  - `test_wheels_for_312_313_each_system__MOD_250`: `check_wheels(uv.lock)` passes for every runtime package.
  - `test_locked_wheels_cover_supported_systems__MST_050`: `macos_minimum(uv.lock) <= (14, 0)`; Windows `win_amd64` and Linux `manylinux` wheels exist for every runtime package.
  - `test_no_gpl_graph_package__TIR_282`: no name of `leidenalg`, `python-igraph`, `cdlib`, `graph-tool` in `uv.lock`.
  - `test_no_word_vector_training__MST_143`: an `ast` scan of `src/` finds no import of `gensim`, `fasttext` or `glove` and no call named `train`, `build_vocab` or `Word2Vec`.
  - `test_no_inprocess_llama__MOD_251`: `llama-cpp-python` is not in `uv.lock` and no module of `src/` imports `llama_cpp`.
  - `test_runtime_never_installs_or_execs_fetched_code__SEC_305`: an `ast` scan of `src/` finds no `exec`, `eval`, `compile` of non-literal text, `__import__`, `importlib.import_module` outside `retrellysrag/engine/` entry-point loading, no `subprocess` call whose arguments contain `pip` or `install`, and no `trust_remote_code=True`.
- [ ] **Step 2: Write `policy.toml`** (`allow`, `deny`, `[mpl_approved] certifi`, `tqdm` with the D-045 conditions as text) and `register.toml` with one entry per direct dependency of Task 1 (licence from the table above; `runs_code_at_install = false` for wheels; `reviewed = 2026-11-20`).
- [ ] **Step 3: Run** the tests; expect failures; implement; run until PASS.
- [ ] **Step 4: Run each script** by hand: `uv run python tools/supply_chain/licence_scan.py`, `register_check.py`, `lock_checks.py` (exit 0). Run `advisory_audit.py` only after asking the owner (it sends the package names and versions of the lock to `api.osv.dev`; no personal data). If a transitive package fails the licence scan, stop and report it; a licence outside the allow-list is an owner decision (SEC-302).
- [ ] **Step 5: Commit.**

### Task 4: Continuous integration workflow

**Files:**
- Create: `.github/workflows/ci.yml`, `tests/tools/test_ci_workflow.py`

**Interfaces:**
- Consumes: the commands of Tasks 2 and 3.
- Produces: jobs `test` (matrix `os: [ubuntu-latest, windows-latest, macos-latest]` by `python: ["3.12", "3.13"]`) and `supply-chain` (ubuntu, Python 3.13).

- [ ] **Step 1: Write the failing test** `test_ci_runs_locked_install_and_supply_chain_gates__RDM_104`: the workflow text (read as text; no YAML dependency) contains `uv sync --locked`, `--no-build` (or the fallback pair of Task 1 Step 4), `uv run pytest`, `tools/supply_chain/licence_scan.py`, `register_check.py`, `lock_checks.py`, `advisory_audit.py`, `tools/spec_check.py`, `tools/trace_check.py --milestone M0`, the three operating systems and both Pythons; no step has `continue-on-error: true`.
- [ ] **Step 2: Write `ci.yml`.** Steps of `test`: checkout; `astral-sh/setup-uv` pinned by commit hash; `uv python install ${{ matrix.python }}`; locked wheels-only install; `uv run ruff check`; `uv run ruff format --check`; `uv run pytest -m "not manual"` (network tests included); a step that prints CPU count and memory (audit T6; D-049 says these runners test function, not speed). Steps of `supply-chain`: install; licence scan; register check; lock checks; advisory audit; spec check; trace check for M0 (`continue-on-error` is not used; while M0 is in progress the trace step runs with `--report-only`, an option of `trace_check.py` that prints and exits 0; Task 28 removes it).
- [ ] **Step 3: Run** `uv run pytest tests/tools/test_ci_workflow.py -v` (PASS). Commit.
- [ ] **Step 4: Ask the owner** before any of: `gh auth login`, creating the private repository (D-044), the first push. On approval, push and confirm the workflow runs on all six combinations. Every later push is asked for again.

## Phase B - Shared model

### Task 5: Errors and notices

**Files:**
- Create: `src/retrellysrag/model/errors.py`, `model/notices.py`, `model/codes_shared.py`, `storage/codes.py`, `config/codes.py`, `mcp/codes.py`, `cli/codes.py`; `tests/model/test_errors.py`, `tests/model/test_notices.py`

**Interfaces:**
- Produces:
  ```python
  PREFIXES: frozenset[str]  # MST DAT STO ING TIR QRY ESC COR CFL MOD API PLG CFG OPS EVL SEC RDM
  @dataclass(frozen=True)
  class ErrorDef: code: str; kind: Literal["error", "notice"]; retryable: bool; hint: str; message: str
  class RagError(Exception):
      code: str; message: str; retryable: bool; hint: str; detail: dict[str, object]
      def to_wire(self) -> dict  # {"code","message","retryable","hint"} plus "detail" when not empty
  def raise_error(code: str, *, detail: dict | None = None, **fmt: object) -> NoReturn
  def make_error(code: str, *, detail: dict | None = None, **fmt: object) -> RagError
  def catalog() -> Mapping[str, ErrorDef]   # merged from every codes module; duplicate code is an import error
  @dataclass(frozen=True)
  class Notice: code: str; message: str; corpus: str | None = None; key_extra: str | None = None
      def to_wire(self) -> dict          # code, message, corpus only when not None; never key_extra
      def key(self) -> tuple[str, str | None, str | None]
  def make_notice(code: str, *, corpus: str | None = None, key_extra: str | None = None, **fmt) -> Notice
  class NoticeLog:                       # one per session
      def admit(self, notices: Iterable[Notice]) -> list[Notice]   # drops keys already admitted
  ```
- The M0 codes: every code of the spec 02 table (STO-287), `CFG_FILE_INVALID`, `CFG_KEY_IGNORED`, `CFG_ENV_INVALID`, `CFG_KEY_UNKNOWN`, `CFG_VALUE_INVALID`, `CFG_KEY_NOT_WRITABLE`, `CFG_WRITE_BUSY`, `CFG_WRITE_FAILED`, `API_INVALID_PARAMETER`, `API_UNKNOWN_PARAMETER`, `API_TOOL_NOT_ENABLED`, `API_INTERNAL_ERROR`, `API_CURSOR_INVALID`, `PLG_USAGE`, `OPS_APPROVAL_NEEDS_TERMINAL`, `OPS_CONSENT_DECLINED`, `COR_CORPUS_NOT_FOUND`, `COR_ID_INVALID`, `COR_ID_EXISTS`, `COR_CORPUS_READ_ONLY`. Hints come from the owner's table where one exists (spec 02 section 16, spec 10 section 9 and 11, spec 12 sections 6 and 11); otherwise the hint names the next call or command (API-034).

- [ ] **Step 1: Write the failing tests.**
  - `test_errors_have_four_fields__MST_100`: for every `ErrorDef` of kind `error`, `make_error(code).to_wire()` has non-empty `code`, `message`, `hint` and a bool `retryable`.
  - `test_codes_namespaced_by_prefix__MST_101`: every code matches `^(PREFIX)_[A-Z0-9_]+$` with a prefix in `PREFIXES`.
  - `test_storage_codes_match_spec_table__STO_287`: parse the code table of spec 02 section 16; the catalog's `STO_*` codes equal it, each with the same kind, `retryable` and hint text.
  - `test_catalog_messages_short_and_pathless__API_034`: every message template is at most 300 characters after formatting with sample values, and contains no `/`, `\\`, `~` or drive-letter pattern.
  - `test_notice_wire_form__MST_201`: `Notice("STO_NO_WORKER", "m", "c1").to_wire() == {"code": ..., "message": ..., "corpus": "c1"}`; without corpus the key is absent; `key_extra` never appears.
  - `test_notice_once_per_session__MST_083`: one `NoticeLog` admits (`STO_NO_WORKER`, `c1`) once over two calls, admits (`STO_NO_WORKER`, `c2`) separately; a new `NoticeLog` admits it again.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 6: Identifiers, hashes and timestamps

**Files:**
- Create: `src/retrellysrag/model/ids.py`, `model/timefmt.py`, `tests/model/test_ids.py`

**Interfaces:**
- Produces:
  ```python
  def sha256_hex(data: bytes) -> str
  def canonical_json(value: object) -> str  # json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
  def derive(kind: str, *parts: object, length: int) -> str   # sha256_hex(canonical_json([kind, *parts]).encode("utf-8"))[:length]
  def source_id(corpus_uid: str, canonical_uri: str) -> str                    # "src_" + derive("source", ..., length=20)
  def source_version_id(source_id: str, content_sha256: str) -> str            # "sv_" + 20
  def chunk_id(source_id: str, text_sha256: str, heading_path: Sequence[str], chunker_version: str, occurrence: int) -> str  # "ch_" + 24
  def artifact_id(kind: str, input_ids: Iterable[str], generator_fingerprint: str, item_key: str | None) -> str  # "ar_" + 24, inputs sorted
  def entity_id(corpus_uid: str, normalized_name: str, entity_type: str) -> str  # "en_" + 20
  def conflict_id(text_sha256s: Iterable[str]) -> str     # "cf_" + 20, sorted
  def golden_id(corpus_uid: str, normalized_query: str) -> str   # "gq_" + 20
  def item_id(job_id: str, role: str, input_ids: Iterable[str]) -> str   # "wi_" + 20, sorted
  def uuid7(now_ms: int | None = None) -> uuid.UUID        # RFC 9562 version 7, monotonic within a process
  def new_id(prefix: Literal["job", "q", "rl", "ev", "bk", "ses", "ap", "sn", "rec", "wk", "wb"]) -> str  # f"{prefix}_{uuid7()}"
  ID_PATTERNS: Mapping[str, re.Pattern]   # one per identifier of master section 5
  # timefmt.py
  def utc_now() -> str                     # "YYYY-MM-DDTHH:MM:SS.sssZ"
  def to_utc_text(dt: datetime) -> str; def parse_utc_text(text: str) -> datetime
  ```
  The kind tags are `source`, `source_version`, `chunk`, `artifact`, `entity`, `conflict`, `golden`, `work_item` (D-101, master section 5).

- [ ] **Step 1: Write the failing tests.**
  - `test_hashes_are_lowercase_sha256_hex__MST_060`: `sha256_hex(b"abc")` equals the known digest, 64 lowercase hex characters.
  - `test_content_ids_are_deterministic__MST_061`: each derive function gives the same value twice; golden values for fixed inputs are written in the test (computed once by hand from the formula above, so a change of encoding fails the test).
  - `test_chunk_id_ignores_version_and_position__MST_062`: `chunk_id` takes no version or ordinal parameter (`inspect.signature`); same text, heading path, chunker and occurrence give the same id; a different heading path or occurrence gives another.
  - `test_identifier_forms_match_master__DAT_001`: parse the identifier table of master section 5; for each row, a generated id matches its form (prefix, 20 or 24 hex, or UUIDv7 text) and `ID_PATTERNS` holds exactly those identifiers.
  - `test_timestamps_utc_iso8601__DAT_004`: `utc_now()` matches `^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$`; a non-UTC datetime is converted; round trip through `parse_utc_text`.
  - `test_uuid7_version_and_order__MST_061`: version 7, variant RFC 4122, strictly increasing over 10,000 calls in one millisecond.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

## Phase C - Platform probes first

### Task 7: OS lock, durable writes and platform probes

Spec 16 section 3 asks the plan to start with the lock and counter-write tests on all three systems before other storage code (spec 02 open points 6 and 10 (b), (d), (e)).

**Files:**
- Create: `src/retrellysrag/storage/oslock.py`, `storage/durable.py`, `tests/platform/test_locks.py`, `tests/platform/test_durable.py`, `tests/platform/test_counter_probe.py`, `tests/support/procs.py`

**Interfaces:**
- Produces:
  ```python
  class OsLock:   # wraps filelock's OS-level class (FileLock), never SoftFileLock (STO-193 a)
      def __init__(self, path: Path, *, thread_local: bool = False) -> None   # one object per path per process (STO-193 c)
      def try_acquire(self) -> bool          # timeout 0
      def acquire(self, timeout_s: float) -> bool
      def release(self) -> None              # ignores a failed removal of the file (STO-193 d)
      @property
      def held(self) -> bool
  def lock_for(path: Path) -> OsLock         # process-wide registry of OsLock objects keyed by resolved path
  def long_path(path: Path) -> str           # Windows: "\\\\?\\" + absolute path; elsewhere str(path) (STO-014)
  # durable.py
  def fsync_file(fd: int) -> None            # macOS: fcntl(fd, F_FULLFSYNC), falling back to os.fsync on EINVAL; else os.fsync
  def fsync_dir(path: Path) -> None          # POSIX: open O_RDONLY, fsync, close; Windows: no-op
  def replace_with_retry(src: Path, dst: Path) -> None   # STO-140 file retry rule: PermissionError/sharing violation retried up to 5 times, random 50-200 ms
  ```
- `tests/support/procs.py`: `run_py(code_module: str, *args: str, env: dict | None = None) -> subprocess.Popen` starting `sys.executable -m tests.support.<module>` with the repository root on `PYTHONPATH`.

- [ ] **Step 1: Write the failing tests.**
  - `test_three_process_lock_race__STO_193`: three processes loop 200 times acquire, append `pid,enter` and `pid,exit` lines to a shared log, release; the log never shows two `enter` without an `exit` between.
  - `test_closing_other_handle_keeps_lock__STO_193`: process A holds the lock, opens and closes another handle to the same file; process B's `try_acquire` still returns False.
  - `test_lock_file_left_and_thread_shared__STO_193`: after release the file still exists or its removal failure is ignored; a lock acquired in one thread is released from another.
  - `test_lock_released_when_holder_dies__STO_193`: a holder killed with `kill()` frees the lock within 1 s.
  - `test_extended_length_path__STO_014`: on Windows, a directory path longer than 260 characters under `tmp_path`: `sqlite3.connect(long_path(p / "x.db"))` creates and reads a table and `OsLock(Path(long_path(p / "w.lock")))` locks; elsewhere `long_path(p) == str(p)`.
  - `test_full_fsync_on_macos__STO_140`: on macOS, `fsync_file` calls `fcntl.fcntl(fd, fcntl.F_FULLFSYNC)` (spy); elsewhere `os.fsync`.
  - `test_replace_retries_sharing_errors__STO_140`: a `dst` held open without delete sharing on Windows (opened through `msvcrt`-backed `open` in a second process) makes the first `os.replace` fail and the retry succeed after the holder closes; on POSIX, a patched `os.replace` raising `PermissionError` twice then succeeding is retried.
  - `test_counter_write_visible_atomically_probe__STO_111` (marker `probe`; platform groundwork for M1, spec 02 open point 6): a writer process rewrites a 32-byte block with four equal 64-bit counters 100,000 times with ordinary file I/O; a reader process maps the file read-only (`mmap`) and checks the four counters are always equal. The test records the result and fails on a torn read.
- [ ] **Step 2: Run** the tests; expect failures; implement; run until PASS on macOS. CI (Task 4) runs them on Windows and Linux; a failure there is reported to the owner before Task 12 starts.
- [ ] **Step 3: Commit.**

## Phase D - Configuration

### Task 8: Key syntax and key registry

**Files:**
- Create: `src/retrellysrag/config/keys.py`, `config/registry.py`, `config/keys_m0.py`, `tests/config/test_keys.py`, `tests/config/test_registry.py`, `tests/support/test_keys.py` (test-only key specs)

**Interfaces:**
- Produces:
  ```python
  # keys.py
  def parse_key(text: str) -> tuple[str, ...]          # TOML key grammar: bare segments and "quoted" segments
  def canonical_key(segments: Sequence[str]) -> str     # quotes a segment only when it holds "." or a character outside A-Za-z0-9_-
  def toml_get(doc: Mapping, segments) -> object; def toml_set(doc: MutableMapping, segments, value) -> None
  def to_json_value(value: object) -> object; def from_json_value(value: object, type_: KeyType) -> object  # CFG-042
  # registry.py
  KeyType = Literal["bool", "int", "number", "text", "enum", "date", "list", "table"]
  Layer = Literal["default", "user", "corpus", "project", "call"]
  @dataclass(frozen=True)
  class Derived: rule: str; compute: Callable[["ResolveContext"], object]
  @dataclass(frozen=True)
  class KeySpec:
      key: str                       # canonical form; a pattern holds <role>, <switch>, <name>, ...
      type: KeyType
      default: object | Derived
      basis: Literal["LIT", "CAL", "none"]   # MST-026; "none" only for non-numeric defaults
      layers: frozenset[Layer]       # always includes "default"
      klass: Literal["A", "B", "S", "T", "F", "L", "P", "V"]
      aq: bool
      takes_effect: Literal["connection", "job", "restart", "call"]
      enum: tuple[str, ...] | None = None
      minimum: float | None = None; maximum: float | None = None
      item_type: KeyType | None = None
      layer_values: Mapping[Layer, tuple[object, ...]] | None = None
      restrictive: bool = False; held_value: object | None = None
      validator: Callable[[object, "EffectiveView"], str | None] | None = None
      owner: str = ""                # requirement or spec section naming the key
  class KeyRegistry:
      def __init__(self, specs: Iterable[KeySpec]) -> None
      def lookup(self, key: str) -> KeySpec | None          # matches patterns; checks placeholders (CFG-043)
      def validate(self, key: str, value: object, layer: Layer) -> object   # returns the normalized value or raises RagError CFG_KEY_UNKNOWN / CFG_VALUE_INVALID / CFG_KEY_NOT_WRITABLE
      def keys(self) -> list[KeySpec]
      def suggestions(self, key: str, n: int = 3) -> list[str]
  def default_registry() -> KeyRegistry     # the M0 keys of keys_m0.py
  ```
- The M0 key set (`keys_m0.py`, spec 12 section 5.1 and spec 02 section 20; all `U`, class `A`, `aq = n` except as noted): `data.home` (text, class L, layer user only at the default location), `data.allow_unsafe_paths` (bool false), `data.sqlite.synchronous` (enum `NORMAL`,`FULL`), `data.sqlite.busy_timeout_ms` (30000 LIT), `data.sqlite.read_txn_max_s` (number 2), `data.sqlite.wal_truncate_bytes` (268435456), `data.text.compression_level` (6, range 0 to 9 from zlib), `data.tmp.max_age_hours` (24), `data.worker.heartbeat_s` (10), `.lapse_s` (60), `.election_poll_s` (30), `.max_running_jobs` (1), `.max_cpu_heavy_jobs` (1), `.max_crash_resumes` (3), `data.jobs.retention_days` (30), `data.migrations.keep_backups` (2), `data.check.sample_pct` (5, 0 to 100), `data.querylog.busy_timeout_ms` (250). `takes_effect`: `data.sqlite.*` and `data.querylog.busy_timeout_ms` `connection`; `data.text.*` `job`; `data.worker.*` `restart`; the rest `call` (CFG-007 table).
- Test-only keys (`tests/support/test_keys.py`): `test.scalar` (int 5 CAL), `test.list` (list of text), `test.table.<name>` (table of int), `test.derived` (int, `Derived` doubling `test.scalar`), `test.restrictive` (bool, restrictive, held value true), `test.user_only` (layers default and user only), `test.role.<role>` (placeholder check against the roles of master section 7), `test.enum` (enum `a`,`b`).

- [ ] **Step 1: Write the failing tests.**
  - `test_key_quoting__CFG_040`: `canonical_key(("tiers", "switches", "index.dense")) == 'tiers.switches."index.dense"'`; `parse_key` of that returns the three segments; a segment with a space is quoted with TOML escapes.
  - `test_switch_keys_form__CFG_041`: for every switch of master section 6.2 except `conflicts.detection` the key is `tiers.switches."<switch>"`.
  - `test_value_types__CFG_042`: `5.0` accepted for an int key and stored as `5`; `"2026-11-20"` for a date key; `None` refused; a TOML local date round-trips.
  - `test_case_and_placeholders__CFG_043`: `Test.scalar` is unknown; `test.role.embed` known; `test.role.nonsense` is `CFG_KEY_UNKNOWN`.
  - `test_switch_names_round_trip__CFG_904`: each switch name of master 6.2 (parsed from the spec file) round-trips TOML text to segments to JSON key to canonical form unchanged.
  - `test_registry_records_fields__CFG_100`: every M0 `KeySpec` has type, default, layers, class, `takes_effect`; restrictive keys have a held value.
  - `test_strict_types__CFG_101`: table-driven: `"5"` for int, `5.5` for int, `True` for number, `[1]` for list of text, `"c"` for enum `a`,`b` are all `CFG_VALUE_INVALID` with `detail.expected`.
  - `test_default_ranges__CFG_102`: `-1` for a count, `101` for `data.check.sample_pct`, `float("inf")` for a number are invalid.
  - `test_cross_key_rule_on_effective_values__CFG_103`: a test-only validator requiring `test.scalar <= test.table.max` is evaluated on the values the write would produce.
  - `test_placeholder_segments_checked__CFG_104`: unknown role refused at write; `<corpus_id>` patterns are not registered in M0.
  - `test_allowed_layers__CFG_002`: `test.user_only` refused for layer `corpus` with `CFG_KEY_NOT_WRITABLE`; `layer_values` narrows a layer.
  - `test_derived_default__CFG_014`: with no layer value, `test.derived` resolves to twice `test.scalar` and `source == "derived"`.
  - `test_registry_matches_spec_12__CFG_905`: parse the rows of spec 12 section 5.1, expand the `.a, .b` shorthand; the registry's keys equal the M0 set above; for each, type, default, layers and class equal the row; every LIT and CAL default parses in its type.
  - `test_spec_02_keys_present_in_spec_12__CFG_060`: every key of spec 02 section 20 in the M0 set is in spec 12 section 5.1 with the same type and default.
  - `test_owner_table_decides__CFG_061`: for each M0 key, the registry's `owner` cites a spec 02 or spec 12 section and the default equals the owner's table value.
  - `test_validation_table__CFG_906`: wrong type, out of range, unknown enum value and bad placeholder for one key of each class present in M0 (A and L, plus test keys); each returns the right code of CFG-121, and no layer changes.
  - `test_numeric_defaults_are_labelled__MST_026`: every M0 key whose default is a number has `basis` `LIT` or `CAL`, and `LIT` only where spec 12 marks `[LIT]`.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 9: User layer, resolver and writes

**Files:**
- Create: `src/retrellysrag/config/userfile.py`, `config/resolver.py`, `config/service.py`, `tests/config/test_userfile.py`, `tests/config/test_resolver.py`, `tests/config/test_takes_effect.py`

**Interfaces:**
- Consumes: `KeyRegistry` (Task 8), `OsLock` (Task 7), `NoticeLog`, `make_notice` (Task 5).
- Produces:
  ```python
  @dataclass(frozen=True)
  class LoadedLayer: values: Mapping[str, object]; ignored: tuple[IgnoredKey, ...]; unknown: Mapping[str, object]; parse_ok: bool
  @dataclass(frozen=True)
  class IgnoredKey: key: str; layer: Layer; reason: Literal["unknown", "wrong_layer", "invalid_value"]
  def load_user_file(path: Path, registry: KeyRegistry) -> LoadedLayer   # tomllib; BOM tolerated; never executed
  class ConfigSnapshot:
      def get(self, key: str) -> object
      def source(self, key: str) -> Layer | Literal["derived"]
      def held(self, key: str) -> bool
  @dataclass(frozen=True)
  class WriteResult: key: str; layer: Layer; old: object | None; new: object | None; notes: tuple[str, ...]
  class ConfigService:
      def __init__(self, config_path: Path | None, registry: KeyRegistry, notices: NoticeLog, *, data_home_known: bool = True) -> None
      def snapshot(self) -> ConfigSnapshot          # one stat per call; re-reads on size or mtime change (CFG-353)
      def write_user(self, key: str, value: object, *, actor: str) -> WriteResult
      def unset_user(self, key: str, *, actor: str) -> WriteResult
      def pending_notices(self) -> list[Notice]     # CFG_FILE_INVALID, CFG_KEY_IGNORED, admitted once per session
  ```
  `write_user` follows CFG-045: lock `config.toml.lock` in the data home (5 s), re-read, apply one change with `tomlkit`, write `config.toml.<random>.tmp` in the same directory, flush, `fsync_file`, `os.replace`. The note for `takes_effect` `job` is `"takes effect at the next job"`, for `restart` `"takes effect at the next start of the server, worker or command"` (CFG-008).

- [ ] **Step 1: Write the failing tests.**
  - `test_most_specific_layer_wins__CFG_001`: default 5, user 7 gives 7 from `user`; no stored null: `unset` returns 5.
  - `test_default_and_user_layer_order__CFG_900` (M0 part): the same key in the default and user layers gives the user value; removing it gives the default.
  - `test_merge_rules__CFG_901` (tests CFG-010 to CFG-013): scalar replaced; `test.list` replaced whole; `test.table.a` set in user while default has `a` and `b` gives the user `a` and the default `b`; `unset` returns the lower layer and writes no default into the file.
  - `test_merge_scalar_list_table_unset__CFG_010__CFG_011__CFG_012__CFG_013`: the four cases above, one assertion each.
  - `test_file_read_never_executed__CFG_030`: a file that is valid TOML with a string holding Python code is read as text; a missing file is an empty layer; no file is created by reading.
  - `test_server_rewrites_only_on_write__CFG_031`: after 100 snapshots the file's bytes and mtime are unchanged.
  - `test_no_credential_written__CFG_032`: the M0 registry has no credential key; `write_user` of an unknown key holding `"sk-ant-..."` text is refused as `CFG_KEY_UNKNOWN` and the message holds no part of the value.
  - `test_write_locks_and_replaces_atomically__CFG_045`: the lock file is used (spy); a failure injected after the temporary write leaves the old bytes.
  - `test_write_preserves_comments_order_unknown__CFG_046`: a file with comments, a custom key order and `future.key = 1` keeps all three after a write to `data.tmp.max_age_hours`.
  - `test_crlf_and_bom_file_round_trips__CFG_046`: a file with a UTF-8 BOM and CRLF line endings loads, and a write keeps CRLF.
  - `test_unparseable_result_refused__CFG_047`: a write while the file does not parse raises `CFG_FILE_INVALID` and writes nothing.
  - `test_unknown_keys_retained__CFG_111`: an unknown key survives a write and is listed in `LoadedLayer.unknown`.
  - `test_file_writes_conformance__CFG_911`: comments and unknown keys survive; a process killed between temporary file and rename leaves the old file (subprocess killed at a patched hook); two processes writing different keys at once both land.
  - `test_bad_key_falls_back_with_notice__CFG_110`: unknown, wrong-layer (`data.home` in a redirected home, see Task 10) and invalid values are ignored with `CFG_KEY_IGNORED` carrying key, layer, reason and no value; the default applies.
  - `test_unparseable_file__CFG_112`: non-restrictive keys take defaults; `test.restrictive` takes its held value; notice `CFG_FILE_INVALID`.
  - `test_unparseable_default_location_file__CFG_113`: covered with Task 10's `resolve_process_settings`; here `ConfigService(None, ..., data_home_known=False).snapshot()` raises `CFG_FILE_INVALID` with `retryable` false and the hint of CFG-113.
  - `test_unreadable_file_is_unparseable__CFG_351`: a file without read permission (POSIX `chmod 000`; Windows: skip with reason "no portable deny-read in tests") behaves as CFG-112; a missing file is no error.
  - `test_broken_files_conformance__CFG_912`: the three cases of CFG-912 in one test.
  - `test_config_problem_never_fails_a_call__CFG_350`: a snapshot with every M0 key invalid in the file still returns values for every key.
  - `test_warm_resolution_one_stat__CFG_353`: patch `os.stat` to count calls; 1,000 `snapshot().get` calls with no change make 1,000 stats and one read; mean time under 5 ms; no socket is opened (patched `socket.socket` raises).
  - `test_load_logging__CFG_354`: caplog has the count per layer at info, each ignored key at warning with key, layer, reason, and no value; a write logs key, scope, actor, outcome at info.
  - `test_cfg_notices_once_per_cause__CFG_355`: two snapshots of the same broken file admit `CFG_FILE_INVALID` once.
  - `test_every_writer_validates__CFG_120`: an invalid `write_user` leaves the file byte-identical.
  - `test_write_error_codes__CFG_121`: unknown key gives `CFG_KEY_UNKNOWN` with up to 3 `detail.suggestions` (`data.tmp.max_age_hour` suggests `data.tmp.max_age_hours`); invalid value `CFG_VALUE_INVALID` with `detail.expected`; `data.home` from `write_user` gives `CFG_KEY_NOT_WRITABLE`; none retryable.
  - `test_other_process_sees_change__CFG_007`: process B's snapshot sees a value written by process A at the next snapshot.
  - `test_write_notes_take_effect__CFG_008`: writing `data.text.compression_level` returns the `job` note; `data.worker.lapse_s` the `restart` note; `data.allow_unsafe_paths` no note.
  - `test_takes_effect_points__CFG_919`: `data.sqlite.busy_timeout_ms` written while a connection is open: that connection keeps its value, a new one gets the new value (needs Task 12; this test is written here and marked `xfail(strict=True, reason="Task 12")` until then, and Task 12 removes the mark); `data.worker.heartbeat_s` written while a worker loop runs is not used by it (needs Task 19, same handling); `data.text.compression_level` written while a job runs is used only by the next job.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 10: Process settings and the data home

**Files:**
- Create: `src/retrellysrag/config/process.py`, `tests/config/test_process.py`

**Interfaces:**
- Produces:
  ```python
  ALLOWED_VARIABLES: frozenset[str]  # RETRELLYSRAG_HOME, _TOOLSETS, _OFFLINE, _PROJECT_DIR, _PROFILE, _DEFAULT_PROVIDER, _PLUGIN_DATA, _FORMAT
  @dataclass(frozen=True)
  class ProcessSettings:
      data_home: Path | None                 # None: CFG-113
      data_home_source: Literal["argument", "environment", "redirect", "default"]
      default_config_path: Path
      toolsets: frozenset[str]               # server only; CLI: all
      offline: bool
      output: Literal["human", "json"] | None   # CLI only
      plugin_data: Path | None
      profile: str | None; project_dir: Path | None    # passed through; used from M1
      notices: tuple[Notice, ...]
  def default_data_home(platform: str, env: Mapping[str, str], home: Path) -> Path   # STO-010
  def resolve_process_settings(args: Mapping[str, object], env: Mapping[str, str], *, role: Literal["server", "cli"],
                               platform: str | None = None, home: Path | None = None) -> ProcessSettings
  class UsageError(RagError)   # code PLG_USAGE
  ```
  Toolset names accepted: `query`, `admin`, `work` (D-072, API-111). An empty variable is unset (CFG-051). `RETRELLYSRAG_OFFLINE`: `1`, `true`, `yes` any case are true; unset, empty, `0`, `false`, `no` no effect; anything else true with `CFG_ENV_INVALID` naming the variable and never the value (CFG-052). `role="cli"` never reads `RETRELLYSRAG_TOOLSETS` and never reads `CLAUDE_PLUGIN_OPTION_*`; `role="server"` never reads `RETRELLYSRAG_FORMAT` (CFG-055).

- [ ] **Step 1: Write the failing tests.**
  - `test_default_data_home_per_platform__STO_010`: `win32` with `LOCALAPPDATA` gives `<it>\retrellysrag`; `darwin` gives `<home>/Library/Application Support/retrellysrag`; `linux` with `XDG_DATA_HOME` gives `<it>/retrellysrag`, without it `<home>/.local/share/retrellysrag`.
  - `test_data_home_resolution_order__STO_011`: argument over variable over redirect over default, one case each, with `data_home_source` set.
  - `test_redirect_read_only_at_default_location__CFG_053`: a `data.home` in the redirected home's `config.toml` is ignored with `CFG_KEY_IGNORED` reason `wrong_layer`; redirects do not chain.
  - `test_variable_set_is_closed__CFG_050`: an `ast` scan of `src/` finds every `os.environ` / `os.getenv` read; each literal name is in `ALLOWED_VARIABLES` or in the credential list of CFG-050 (none in M0); no non-literal read.
  - `test_precedence_and_empty_variables__CFG_051`: argument over variable over file over default for the data home; an empty `RETRELLYSRAG_HOME` counts as unset.
  - `test_offline_any_source_never_loosened__CFG_052`: argument true wins over variable `0`; variable `banana` is true with `CFG_ENV_INVALID`; empty is no effect.
  - `test_cli_settings__CFG_055`: `role="cli"` with `CLAUDE_PLUGIN_OPTION_DATA_HOME` set ignores it; `RETRELLYSRAG_TOOLSETS` ignored; `RETRELLYSRAG_FORMAT=json` gives `output="json"`.
  - `test_invalid_process_settings__CFG_057`: `--toolsets query,bogus` raises `UsageError` (server); `RETRELLYSRAG_FORMAT=xml` is ignored with `CFG_ENV_INVALID` and `output` falls to the default.
  - `test_arguments_and_variables__CFG_903` (M0 part): the data home, toolsets, offline (argument and variable) and output rows of spec 12 section 4.
  - `test_toolsets_from_argument_variable_default__API_111`: `--toolsets query,admin` gives both; else the variable; else `{"query"}`; `work` accepted.
  - `test_unparseable_default_config_without_override__CFG_113`: an unparseable `config.toml` at the default location and no argument or variable gives `data_home is None` and creates nothing in that directory.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

## Phase E - Storage

### Task 11: Path checks, cache directory and private creation

**Files:**
- Create: `src/retrellysrag/storage/paths.py`, `src/retrellysrag/security/files.py`, `tests/storage/test_paths.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class PathCheck: ok: bool; error_code: str | None; notices: tuple[Notice, ...]; fs_type: str | None
  KNOWN_LOCAL_FS: frozenset[str]   # apfs hfs ntfs refs ext4 xfs btrfs zfs tmpfs + names confirmed by the M0 CI runs
  NETWORK_FS_MARKERS: tuple[str, ...]   # nfs cifs smbfs afpfs webdav sshfs 9p; any name containing "fuse"
  SYNC_FOLDER_NAMES: frozenset[str]     # OneDrive, Dropbox, Google Drive, iCloudDrive, Mobile Documents, Box
  def fs_type(path: Path) -> str | None       # psutil.disk_partitions(all=True), longest mountpoint prefix of the resolved path
  def check_path(path: Path, *, allow_unsafe: bool, platform: str | None = None, home: Path | None = None) -> PathCheck
  def is_dataless(path: Path) -> bool         # macOS: os.stat(path).st_flags & 0x40000000 (SF_DATALESS); else False
  def cache_dir(settings: ProcessSettings) -> Path   # settings.plugin_data if set, else <data home>/cache (STO-019, PLG-033)
  # security/files.py (SEC-220 modes arrive in M1; M0 only creates)
  def private_dir(path: Path) -> Path         # mkdir(parents=True, exist_ok=True)
  def private_file(path: Path) -> Path        # create empty if absent, exclusive
  ```

- [ ] **Step 1: Write the failing tests.**
  - `test_network_and_sync_paths_refused__STO_013`: with `fs_type` patched: `nfs`, `cifs`, `smbfs`, `afpfs`, `webdav`, `sshfs`, `fuse.sshfs`, `9p` give `STO_PATH_NETWORK`; a UNC path `\\server\share\x` on `win32` gives `STO_PATH_NETWORK`; a path with a component in `SYNC_FOLDER_NAMES` gives `STO_PATH_SYNCED`, lifted by `allow_unsafe=True`; a symlink into a sync folder is resolved first and refused; each hint says the check is a heuristic.
  - `test_macos_sync_rules__STO_012`: on `darwin` with a fake home: under `Library/CloudStorage/` or `Library/Mobile Documents/` refused `STO_PATH_SYNCED`; under `Desktop` or `Documents` notice `STO_PATH_MAYBE_SYNCED`; a dataless database file (patched `st_flags`) refused; an unknown fs type gives the notice on every system; `allow_unsafe` silences the notice and lifts the refusals.
  - `test_unsupported_folders_refused_or_warned__STO_234`: the data home and a corpus directory are both checked at creation, registration and open (spy in Task 14 tests this path end to end; here `check_path` is called by `ensure_data_home`).
  - `test_this_system_temp_is_known_local__STO_012`: `fs_type(tmp_path)` on this runner is in `KNOWN_LOCAL_FS`; the test prints the name so CI logs record each system's names (spec 02 open point 10 (a)).
  - `test_nfd_path_on_macos__STO_013` (Review Focus 1): a directory named in NFD form under `tmp_path` passes the check and resolves to an existing path.
  - `test_cache_dir_holds_caches_only__STO_019`: `cache_dir` is `RETRELLYSRAG_PLUGIN_DATA` when set, else `<data home>/cache`; an `ast` scan of `storage/` and `config/` finds no write under `cache_dir` other than through a function named in a short allow-list (none in M0 besides directory creation).
  - `test_real_macos_cloud_folders__STO_012` (marker `manual`, run with `--run-manual` on the owner's Mac after asking): for each existing directory under `~/Library/CloudStorage/` and `~/Library/Mobile Documents/`, `check_path` refuses; prints `fs_type` of each; reads directory names only.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 12: SQLite connections and the migration runner

**Files:**
- Create: `src/retrellysrag/storage/sqlite.py`, `storage/migrate.py`, `tests/storage/test_sqlite.py`, `tests/storage/test_migrate.py`, `tests/storage/fixtures/migrations_*`

**Interfaces:**
- Consumes: `OsLock` (7), `fsync_file` (7), `ConfigSnapshot` (9), `private_file` (11), errors (5).
- Produces:
  ```python
  DbKind = Literal["corpus", "registry", "querylog"]
  APPLICATION_ID: Mapping[DbKind, int] = {"corpus": 0x52545243, "registry": 0x52545247, "querylog": 0x5254524C}
  def check_sqlite() -> None                   # STO_SQLITE_UNSUITABLE below 3.43 or without FTS5 or RETURNING
  def connect(path: Path, kind: DbKind, *, mode: Literal["read", "write"], cfg: ConfigSnapshot) -> sqlite3.Connection
      # the settings table of spec 02 section 4: WAL, synchronous, busy_timeout, foreign_keys ON, wal_autocheckpoint 1000,
      # journal_size_limit 64 MiB, cache_size -65536, query_only ON for read, secure_delete FAST (ON for querylog);
      # on macOS also PRAGMA checkpoint_fullfsync = ON (audit T2). isolation_level=None (explicit BEGIN).
  @contextmanager
  def write_txn(conn, *, name: str, bound_s: float = 1.0, expected_version: int) -> Iterator[sqlite3.Connection]
      # BEGIN IMMEDIATE; checks user_version (STO-056); retry on SQLITE_BUSY after timeout 3x with 50-250 ms (STO-055);
      # logs a warning with `name` when it commits later than bound_s (STO-051); maps SQLITE_FULL/ENOSPC to STO_DISK_FULL and
      # SQLITE_CORRUPT/NOTADB to STO_DB_CORRUPT (STO-288); never deletes -wal or -shm
  @contextmanager
  def read_txn(conn, *, query_id: str | None = None, bound_s: float) -> Iterator[sqlite3.Connection]   # BEGIN DEFERRED; warning on overrun (STO-052)
  def nowait_write(conn, sql: str, params: Sequence) -> bool   # busy_timeout 0 for the statement; False on SQLITE_BUSY (STO-055)
  # migrate.py
  @dataclass(frozen=True)
  class Migration: version: int; name: str; path: Path; sha256: str; additive: bool; rebuilds_fts: bool | None
  class Migrator:
      def __init__(self, kind: DbKind, scripts_dir: Path | None = None) -> None   # default: package storage/migrations/<kind>
      def known(self) -> list[Migration]
      def current_version(self, path: Path) -> int
      def open_for_write(self, path: Path, cfg: ConfigSnapshot, *, backup_dir: Path) -> sqlite3.Connection   # STO-250 to STO-253
      def open_for_read(self, path: Path, cfg: ConfigSnapshot) -> tuple[sqlite3.Connection, list[Notice]]     # never migrates; STO-252
  ```
  Script header lines (first lines of each `.sql`): `-- additive: true|false`, and for a script touching `chunk_fts`: `-- rebuilds: chunk_fts|none` (STO-255). `min_compatible_version` is written in the same transaction (`corpus_meta`, `registry_meta`, `querylog_meta` key `min_compatible_version`).

- [ ] **Step 1: Write the failing tests.**
  - `test_sqlite_version_and_features_checked__STO_002`: `check_sqlite()` passes on this interpreter; with `sqlite3.sqlite_version_info` patched to `(3, 40, 0)` it raises `STO_SQLITE_UNSUITABLE` naming `3.40.0` with the MST-051 hint.
  - `test_connection_settings_applied__STO_050`: for each kind, the pragmas read back equal the table; `query_only` on read connections; `secure_delete` 2 (FAST) for corpus and registry, 1 for querylog; on macOS `checkpoint_fullfsync` 1.
  - `test_write_transaction_rules__STO_051`: a write in `read_txn` fails at once; a slow write logs a warning naming the statement; `write_txn` uses `BEGIN IMMEDIATE`.
  - `test_read_snapshot_and_bound__STO_052`: two SELECTs in one `read_txn` see the same snapshot while another connection commits; overrunning `bound_s` logs a warning with the query id and does not abort.
  - `test_busy_retry_and_nowait__STO_055`: with another connection holding the write lock and `busy_timeout` 50 ms, `write_txn` retries 3 times and raises `STO_DB_BUSY` (retryable); `-wal` and `-shm` still exist; `nowait_write` returns False immediately.
  - `test_write_checks_schema_version__STO_056`: `expected_version` lower than `user_version` raises `STO_SCHEMA_TOO_NEW`.
  - `test_disk_full_and_corrupt__STO_288`: a patched execute raising `sqlite3.OperationalError("database or disk is full")` rolls back and raises `STO_DISK_FULL`; a file of random bytes raises `STO_DB_CORRUPT` and is unchanged afterwards.
  - `test_storage_error_logging__STO_289`: `STO_DB_BUSY` logs at warning, `STO_DB_CORRUPT`, `STO_DISK_FULL`, `STO_MIGRATION_FAILED` at error; no record holds the SQL parameters.
  - `test_foreign_file_refused_empty_initialized__STO_250`: a database with another `application_id`, or none and a table, raises `STO_NOT_OUR_DB` and its bytes are unchanged; an empty file is initialized.
  - `test_numbered_scripts_and_schema_migrations__STO_251`: fixture scripts 0001 and 0002 apply in order; `user_version == 2`; `schema_migrations` holds both with SHA-256 of each script; a script whose recorded hash differs from the file raises `STO_MIGRATION_FAILED` (an applied script is never edited).
  - `test_newer_database_readonly_or_refused__STO_252`: `user_version` 3 with code knowing 2: `min_compatible_version` 2 opens read-only with `STO_SCHEMA_NEWER_READONLY`; 3 is refused with `STO_SCHEMA_TOO_NEW` (not retryable); nothing written in either case.
  - `test_migration_lock_space_backup_and_failure__STO_253`: two processes open for write at once; one migrates, the other waits on `migrate.lock` and finds the version current; free space patched below 1.2 times the size gives `STO_MIGRATION_NO_SPACE` (retryable); the backup `corpus.db.v1.bak` exists after migrating; only the newest `keep_backups` copies stay; a failing script leaves `user_version` at the last good number, raises `STO_MIGRATION_FAILED` naming it, and keeps the backup; a read-only open never migrates.
  - `test_kill_between_scripts_resumes__STO_253` (Review Focus 5): a subprocess migrating fixture scripts 0001 to 0003 is killed after 0002 commits (hook file); the database is at 2 with its backup; the next open for write finishes 0003.
  - `test_virtual_table_migration_declares_rebuild__STO_255`: a script touching `chunk_fts` without a `-- rebuilds:` header is refused by `known()`; with `rebuilds: chunk_fts` the runner returns a request to enqueue the rebuild and runs nothing in the opening transaction.
  - `test_forward_only_numbered_with_backup__MST_120`: no down scripts exist in `storage/migrations/`; numbering starts at 0001 with no gap; a write-open takes a backup before the first script.
  - Remove the `xfail` mark of `test_takes_effect_points__CFG_919` for the connection case.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 13: Base schemas and the query-log rules

**Files:**
- Create: `src/retrellysrag/storage/migrations/corpus/0001_base.sql`, `.../registry/0001_base.sql`, `.../querylog/0001_base.sql`, `storage/querylog.py`, `storage/texts.py`, `tests/storage/test_schema.py`, `tests/storage/test_querylog.py`

**Interfaces:**
- Produces corpus tables (spec 02 section 5 with spec 01 sections 2 to 4 and 8.1 fields, M0 set of section 21): `corpus_meta`, `index_epoch` (row `id = 1`, `epoch = 1`, `graph_generation = 0`), `sources`, `source_versions`, `extracted_texts` (`text_z` BLOB, `compression` `zlib`), `originals` (`has_secret`; no `ref_count` column), `ledger_events` (with `BEFORE UPDATE` and `BEFORE DELETE` triggers that `RAISE(ABORT, 'ledger_events is append-only')`), `origin_records`, `date_candidates`, `chunks` (`chunk_seq INTEGER PRIMARY KEY AUTOINCREMENT`), `chunk_placements` (without rowid), `chunk_regions`, `derived_artifacts` (`artifact_seq` unique), `derivation_links`, `jobs` (columns of spec 02 section 12), `job_checkpoints`, `run_reports`, `dead_letters`, `schema_migrations`, with every index the catalogue names. Registry: `registry_meta`, `corpora`, `worker_leases`, `pending_approvals` (columns of spec 02 section 3; D-102), `schema_migrations`. Query log: `querylog_meta`, `schema_migrations` only (spec 14 owns its tables), created with `auto_vacuum = INCREMENTAL`.
- Produces:
  ```python
  # texts.py
  def compress_text(text: str, level: int) -> bytes; def decompress_text(blob: bytes) -> str
  def ref_count(conn, content_sha256: str) -> int      # COUNT(*) of source_versions with original_state='stored' (STO-072)
  def placement_mismatches(conn, *, sample_pct: int | None) -> list[tuple[str, int]]   # DAT-010 check used by STO-281
  # querylog.py
  class QueryLogWriter:
      def __init__(self, path: Path, cfg: ConfigSnapshot) -> None
      def write_batch(self, sql: str, rows: Sequence[Sequence[object]]) -> bool   # one transaction; busy_timeout data.querylog.busy_timeout_ms; retry once; else drop and count
      dropped: int
  def purge_and_truncate(conn, delete_sql: str, params) -> PurgeResult   # DELETE/UPDATE, incremental_vacuum, wal_checkpoint(TRUNCATE); wal_pending when blocked (STO-272)
  ```

- [ ] **Step 1: Write the failing tests.**
  - `test_each_migration_has_upgrade_test__STO_257`: for each `0001` script, building the empty database, applying it and inserting one representative row per table passes `PRAGMA integrity_check` and `foreign_key_check`; a test helper `assert_migration_tested(kind, version)` is called for every known migration (a later migration without a test fails this test).
  - `test_ledger_rejects_update_delete__STO_071`: `UPDATE` and `DELETE` on `ledger_events` raise `sqlite3.IntegrityError` with the trigger message.
  - `test_ref_count_computed__STO_072`: two versions sharing a hash, one `stored` and one `purged`, give `ref_count == 1`; `originals` has no `ref_count` column.
  - `test_text_compressed_and_placements_match__STO_075`: text stored through `compress_text` at `data.text.compression_level`; a fixture source with two versions and three placements passes `placement_mismatches` with an empty list; a corrupted placement offset is reported.
  - `test_rows_reach_one_corpus_uid__DAT_002`: every table of the corpus schema either is `corpus_meta` (holding `corpus_uid`) or has no column referencing another database; no column named `corpus_uid` other than in `corpus_meta`; `sources.source_id` is derived with the corpus's uid (Task 6 function) in the fixture.
  - `test_unknown_values_stored_as_null__DAT_003`: inserting a source version with `language` and `page_count` left out stores `NULL` (never `''` or `0`); the schema has no `DEFAULT ''` or `DEFAULT 0` on a field spec 01 marks nullable. (The parser-fixture half of DAT-003 applies from M1, when parsers exist.)
  - `test_querylog_outside_corpus_no_fk__STO_270`: `logs/queries.db` is created under the data home, not under `corpora/`; its schema has no foreign key; `foreign_keys` pragma has nothing to check across files.
  - `test_buffered_write_retry_then_drop__STO_271`: with another connection holding the write lock, `write_batch` waits about 250 ms, retries once, returns False and `dropped == 1`; it never raises.
  - `test_purge_vacuums_and_truncates__STO_272`: after `purge_and_truncate`, the deleted marker text is absent from the database file and the `-wal` file is empty; with a reader holding a snapshot the result says `wal_pending`.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 14: Registry, corpus store and index epoch

**Files:**
- Create: `src/retrellysrag/storage/registry.py`, `storage/corpus.py`, `src/retrellysrag/model/records.py`, `tests/storage/test_registry.py`, `tests/storage/test_corpus_store.py`, `tests/storage/test_epoch.py`

**Interfaces:**
- Produces (`model/records.py`): `CorpusRecord(corpus_uid, corpus_id, path, location_kind, state, created_at, registered_at)`, `CorpusMeta(corpus_uid, corpus_id, schema_version, min_compatible_version, created_at)`, `EpochState(epoch, changed_at, last_reason, graph_generation)`, `RediscoverReport(registered, duplicate_uid, id_clash, lost_external)`, `DeleteReport(corpus_uid, bytes_freed)`; all frozen dataclasses.
- Produces:
  ```python
  class SqliteRegistry:   # implements Registry
      def __init__(self, settings: ProcessSettings, cfg: ConfigService) -> None   # ensures the data home (check_path, private_dir), opens registry.db through the Migrator
      data_home: Path
      def list_corpora(self) -> list[CorpusRecord]; def get_corpus(self, corpus_id_or_uid: str) -> CorpusRecord  # COR_CORPUS_NOT_FOUND
      def create_corpus(self, corpus_id: str) -> CorpusRecord      # STO-017; directory corpora/<corpus_id>
      def register(self, path: Path, *, as_id: str | None = None) -> CorpusRecord   # STO-015
      def delete_corpus(self, corpus_uid: str) -> DeleteReport     # STO-017
      def set_state(self, corpus_uid: str, state: Literal["active", "deleting", "missing"]) -> None
      def rediscover_corpora(self) -> RediscoverReport             # STO-033
      def corpus_dir(self, corpus_uid: str) -> Path; def readonly(self) -> bool
      def record_pending_approval(self, *, kind: Literal["tool_call", "consent", "cloud_permission", "download"], tool: str,
                                  parameters: dict, summary: str, requested_by: str) -> str   # inserts state 'pending', returns new_id("ap"); implements ApprovalStore (Task 22); STO-032's rules arrive in M1
  class SqliteCorpusStore:   # implements CorpusStore
      @classmethod
      def open(cls, record: CorpusRecord, mode: Literal["read", "write"], cfg: ConfigService) -> "SqliteCorpusStore"
      def read(self, *, query_id: str | None = None) -> ContextManager[ReadTxn]
      def write(self, *, name: str, lease: "LeaseToken | None" = None, content: bool = False) -> ContextManager[WriteTxn]   # content=True requires a held lease (Task 17)
      def meta(self) -> CorpusMeta
      def epoch(self, txn: ReadTxn | WriteTxn | None = None) -> EpochState
      def bump_epoch(self, txn: WriteTxn, reason: str) -> int      # once per transaction; later calls in the same txn return the same number
      def set_epoch_above(self, txn: WriteTxn, old_epoch: int) -> int   # restore and import: max(current, old_epoch) + 1, reason "restore" (STO-150)
  ```
  `WriteTxn` records whether a statement wrote a query-visible table (`sources`, `source_versions`, `extracted_texts`, `chunks`, `chunk_placements`, `chunk_regions`, `derived_artifacts`, `derivation_links`); committing such a transaction without `bump_epoch` raises `RuntimeError("visible change without epoch raise")` and rolls back (MST-123, STO-151).
  `ReadTxn` and `WriteTxn` are thin wrappers with `execute(sql, params)`, `query(sql, params) -> list[tuple]`, internal to `storage`. Corpus id form and reserved words (`all`, `default`, `none`) give `COR_ID_INVALID`; a taken id `COR_ID_EXISTS`.

- [ ] **Step 1: Write the failing tests.**
  - `test_create_and_delete_corpus__STO_017`: create makes the directory and `corpus.db` with `corpus_meta`, then the row (a failure injected before the row leaves an unregistered directory, never a row without a directory); creation goes through `private_dir`/`private_file` (spies); delete sets `deleting`, removes the directory (retrying a locked file), then deletes the row and the `worker_leases` row in one transaction; `check_data_home` (Task 20) is not called here.
  - `test_register_external_corpus__STO_015`: registering a directory holding our `corpus.db` adds `location_kind = external` and writes nothing into it (directory checksum unchanged); a uid already registered gives `STO_CORPUS_DUPLICATE_UID`; a taken id gives `COR_ID_EXISTS` unless `as_id` is a free id, written to the registry only; no file in a corpus directory holds an absolute path (scan every text column of `corpus.db` for the directory path).
  - `test_missing_path_marks_missing__STO_016`: a registered path removed: `get_corpus` sets `missing` and returns notice `STO_CORPUS_PATH_MISSING`; the row is not removed; a directory named differently from the id opens through the row's path.
  - `test_registry_write_bound_and_json_check__STO_030`: a registry write over 100 ms logs a warning naming the statement; a `body_json` that is not valid JSON raises before commit.
  - `test_rediscover_corpora__STO_033`: delete `registry.db`; `rediscover_corpora` re-registers both home corpora; an external one is listed as lost; a copy of a registered corpus is `duplicate_uid`; a different corpus with a taken id is `id_clash`.
  - `test_readonly_registry__STO_034`: with `registry.db` read-only (POSIX mode 0444; Windows file attribute read-only), reads work and `create_corpus` and `record_pending_approval` raise `STO_REGISTRY_READONLY`.
  - `test_change_and_epoch_commit_together__STO_060`: a write transaction inserting a source and calling `bump_epoch`, then raising, leaves neither; without the exception both commit.
  - `test_epoch_starts_at_one_only_increases__STO_150`: a new corpus has epoch 1; ten bumps give 11; there is no API that lowers it; `set_epoch_above(old)` (the primitive spec 13 calls at restore) sets `max(current, old) + 1`.
  - `test_bump_epoch_in_same_transaction__STO_151`: `bump_epoch` inside `write()` updates `changed_at` and `last_reason`; two bumps in one transaction raise it once with the first reason; outside a write transaction it raises `TypeError`; debug log holds `corpus_uid`, epoch and reason.
  - `test_reader_sees_snapshot_epoch__STO_152`: a `read()` that reads the epoch, then another process bumps it, still sees the old epoch inside the same transaction.
  - `test_visible_change_raises_epoch__MST_123`: a write transaction inserting a source, a version, its extracted text and a chunk with a placement, with `bump_epoch("document")`, raises the epoch by one; the same inserts without `bump_epoch` raise `RuntimeError` and commit nothing; a job-row write needs no raise and leaves the epoch unchanged.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 15: Originals store

**Files:**
- Create: `src/retrellysrag/storage/originals.py`, `tests/storage/test_originals.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True) class PutResult: content_sha256: str; size_bytes: int; existed: bool; storage_ref: str
  @dataclass(frozen=True) class OriginalRecord: content_sha256: str; size_bytes: int; has_secret: bool; storage_ref: str
  @dataclass(frozen=True) class PurgeReport: purged: tuple[str, ...]; failed: tuple[str, ...]; bytes_freed: int
  class DirOriginalsStore:   # implements OriginalsStore
      def __init__(self, store: SqliteCorpusStore, corpus_dir: Path) -> None
      def put(self, stream: BinaryIO) -> PutResult      # tmp/<uuid>.tmp while hashing; fsync_file; replace_with_retry into originals/<aa>/<sha>; fsync_dir
      def open(self, content_sha256: str) -> BinaryIO; def exists(self, content_sha256: str) -> bool
      def record(self, txn: WriteTxn, put: PutResult, *, source_version_id: str, has_secret: bool) -> None  # row + original_state='stored' after the file exists (STO-061)
      def purge(self, content_hashes: Iterable[str]) -> PurgeReport     # STO-143
      def list(self, *, exclude_secret: bool) -> list[OriginalRecord]  # STO-142
      def usage(self) -> int
  ```

- [ ] **Step 1: Write the failing tests.**
  - `test_object_named_by_sha256_hex__STO_003`: `put(b"abc")` gives `originals/ba/ba7816bf...` and `storage_ref` is that relative path.
  - `test_put_atomic_and_retry__STO_140`: a crash injected after the temporary write and before `replace` leaves no file under the final name; a second `put` of the same bytes keeps the existing object and reports `existed`; the retry rule of Task 7 is used.
  - `test_disk_full_during_put__STO_288__STO_140` (Review Focus 4): an `OSError(ENOSPC)` from `write` removes the temporary file, writes no row and raises `STO_DISK_FULL`.
  - `test_file_before_reference__STO_061`: `record` refuses a `PutResult` whose file does not exist; `purge` deletes the file first and the row after; a crash between leaves at worst an unreferenced file.
  - `test_secret_flag_and_listing__STO_142`: two versions sharing an object, one flagged: `has_secret` is true; `list(exclude_secret=True)` omits it.
  - `test_purge_originals__STO_143`: purge deletes files, then in one transaction deletes rows, sets `original_state = 'purged'`, writes `original_purged` ledger events with `bytes_freed`, removes empty fan-out directories; a file that fails to delete (patched) keeps its row; `origin_records`, `extracted_texts` and `chunks` row counts are unchanged.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 16: Job queue

**Files:**
- Create: `src/retrellysrag/storage/jobs.py`, `tests/storage/test_jobs.py`

**Interfaces:**
- Consumes: `SqliteCorpusStore` (14), `LeaseToken` (defined here as a dataclass; Task 17 issues it).
- Produces:
  ```python
  CostClass = Literal["free", "cpu-heavy", "paid", "delegated"]
  JobState = Literal["queued", "running", "paused", "succeeded", "failed", "cancelled"]
  @dataclass(frozen=True) class LeaseToken: corpus_uid: str; holder_id: str; generation: int
  @dataclass(frozen=True) class JobRecord:
      job_id: str; kind: str; corpus_uid: str; parameters: dict; cost_class: CostClass; state: JobState
      progress: dict | None; estimate: dict | None; result: dict | None; dead_letter_count: int
      priority: int; not_before: str | None; control: str; pause_reason: str | None
      lease_holder: str | None; lease_generation: int | None; attempts: int; crash_resumes: int
      created_at: str; started_at: str | None; finished_at: str | None; error_code: str | None
  class LeaseLost(Exception): ...
  class SqliteJobQueue:   # implements JobQueue (without work items)
      def __init__(self, store: SqliteCorpusStore, cfg: ConfigService) -> None
      def enqueue(self, kind: str, parameters: dict, cost_class: CostClass, *, priority: int = 0, estimate: dict | None = None,
                  not_before: str | None = None, needs_consent: bool = False, requested_by: str | None = None) -> JobRecord
      def claim_next(self, lease: LeaseToken, *, skip_cpu_heavy: bool = False) -> JobRecord | None
      def checkpoint(self, lease: LeaseToken, job_id: str, unit_key: str, progress: dict,
                     apply: Callable[[WriteTxn], None], *, epoch_reason: str | None = None) -> None   # raises LeaseLost
      def done_units(self, job_id: str) -> set[str]
      def control_requested(self, job_id: str) -> Literal["none", "pause", "cancel"]
      def set_control(self, job_id: str, control: Literal["pause", "cancel"]) -> JobRecord
      def resume(self, job_id: str) -> JobRecord
      def should_preempt(self, lease: LeaseToken, job: JobRecord) -> bool
      def requeue(self, lease: LeaseToken, job_id: str) -> None                       # preemption and release
      def finish(self, lease: LeaseToken, job_id: str, state: Literal["succeeded", "failed", "cancelled", "paused"], *,
                 result: dict | None, report: dict, error_code: str | None = None, pause_reason: str | None = None) -> None
      def requeue_orphaned(self, lease: LeaseToken) -> list[str]                      # STO-166; returns jobs moved
      def record_failure(self, lease: LeaseToken, *, kind: Literal["document", "work_item", "artifact"], subject: str, step: str,
                         error_code: str, message: str, job_id: str, source_id: str | None = None,
                         source_version_id: str | None = None) -> None
      def resolve_subject(self, lease: LeaseToken, kind: str, subject: str) -> None
      def get(self, job_id: str) -> JobRecord; def list(self, *, states: Iterable[JobState] | None = None) -> list[JobRecord]
      def purge_finished(self, older_than: str) -> int
  ```
  Every write that carries a lease checks `state='running' AND lease_generation=?` and raises `LeaseLost` on zero rows. The run report has `counts` (per stage), `timings`, `tokens`, `cost_usd`, `peak_memory_bytes` (`resource.getrusage` on POSIX, `psutil.Process().memory_info().peak_wset` on Windows, else null) and `dead_letters` (MST-093).

- [ ] **Step 1: Write the failing tests.**
  - `test_job_record_fields__MST_090`: an enqueued job's record has every MST-090 field; `dead_letter_count` is computed from `dead_letters`.
  - `test_job_states__MST_091`: the `jobs.state` column has a CHECK of exactly the six states.
  - `test_enqueue__STO_160`: returns a `job_` id at once in one transaction; `needs_consent=True` gives `paused` with `pause_reason='consent'`; `resume` makes it `queued`.
  - `test_claim_order_and_limit__STO_161`: priority then creation order; `not_before` in the future is skipped; `attempts` increments; with one `running` job, a second claim returns None (`max_running_jobs` 1).
  - `test_checkpoint_fenced_and_idempotent__STO_162`: a checkpoint with a stale generation raises `LeaseLost` and rolls back the unit's data; a repeated `unit_key` changes nothing; on success the checkpoints are deleted, on failure kept.
  - `test_checkpoint_per_unit__MST_092`: after units `a`, `b` commit and the job is cancelled during `c`, `done_units == {"a", "b"}`.
  - `test_pause_cancel_resume__STO_164`: a queued job paused or cancelled at once; a running job keeps running until `control_requested` is read at its next checkpoint; a finished job never changes state (`set_control` on it raises).
  - `test_preemption__STO_165`: a queued job of higher priority makes `should_preempt` true at a checkpoint; `requeue` sets `queued` without touching `crash_resumes`.
  - `test_crash_recovery_requeue_and_loop_limit__STO_166`: `requeue_orphaned` with generation 2 moves a `running` job of generation 1 to `queued` and adds 1 to `crash_resumes`; at `max_crash_resumes` 3 it becomes `failed` with `STO_JOB_CRASH_LOOP`.
  - `test_dead_letters_upsert_and_resolve__STO_167`: a repeat failure of the same (`kind`, `subject`, `step`) updates `attempts`, `message`, `last_seen_at`; `resolve_subject` sets `resolved`.
  - `test_run_report_and_retention__STO_168`: the run report is written in the transaction that sets the final state; `purge_finished` deletes succeeded jobs older than 30 days and failed ones older than 60.
  - `test_final_state_writes_run_report__MST_093`: the report holds the five MST-093 parts.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 17: Worker lease

**Files:**
- Create: `src/retrellysrag/storage/lease.py`, `tests/storage/test_lease.py`, `tests/support/lease_holder.py` (subprocess helper)

**Interfaces:**
- Consumes: `OsLock`, `lock_for` (7), `SqliteRegistry` (14), `SqliteJobQueue` (16), `ConfigService` (9).
- Produces:
  ```python
  @dataclass(frozen=True) class AcquireResult: state: Literal["held", "acquired", "held_elsewhere"]; token: LeaseToken | None
  @dataclass(frozen=True) class LeaseStatus: corpus_uid: str; holder_id: str | None; generation: int; heartbeat_age_s: float | None; notices: tuple[Notice, ...]
  class WorkerLease:   # implements WorkerLease; one per process
      def __init__(self, registry: SqliteRegistry, cfg: ConfigService, *, holder_kind: Literal["server", "worker"]) -> None
      holder_id: str     # new_id("wk")
      def try_acquire(self, corpus_uid: str, *, request_yield: bool = False) -> AcquireResult   # steps 1 to 6 of spec 02 section 12
      def release(self, token: LeaseToken) -> None
      def status(self, corpus_uid: str) -> LeaseStatus       # STO_NO_WORKER when no row, null holder or lapsed heartbeat
      def request_yield(self, corpus_uid: str) -> None
      def yield_requested(self, token: LeaseToken) -> bool
      def lost(self, token: LeaseToken) -> bool              # heartbeat found the lease taken
      def on_acquire: list[Callable[[LeaseToken], None]]     # step 6 hooks: requeue_orphaned, collect_tmp (Task 20), checkpoint
  ```
  The heartbeat thread runs every `data.worker.heartbeat_s`; values of `data.worker.*` are read once at construction (`takes_effect` `restart`). `SqliteCorpusStore.write(content=True, lease=token)` verifies `token` is held by this process and not lost (STO-053, STO-190).

- [ ] **Step 1: Write the failing tests.** All use `heartbeat_s=1`, `lapse_s=3`, `election_poll_s=2` written to the test data home's `config.toml`.
  - `test_acquire_procedure__STO_190`: no row: acquired with generation `1 + max(jobs.lease_generation)`; released row (null holder): acquired with generation + 1; a second `WorkerLease` in another process gets `held_elsewhere`; same process gets `held`.
  - `test_one_holder_per_corpus_takeover_on_exit_or_lapse__MST_032`: holder process exits (killed): another acquires at once (step 3, `holds_os_lock = 1`); holder suspended (`psutil.Process.suspend`): another acquires after `lapse_s` (step 5, `holds_os_lock = 0`).
  - `test_readers_need_no_lease_writes_use_wal__MST_031`: three reader processes read while the holder writes; `journal_mode` is `wal`; no reader takes a lease.
  - `test_content_writes_need_lease__STO_053`: `write(content=True)` without a token raises; with a token from another process's lease raises; job enqueue and control, registry rows and `nowait_write` work without the lease.
  - `test_three_process_race__STO_193`: three processes loop `try_acquire`, record holding intervals by registry generation and wall time, `release`, re-acquire for 20 s; no two intervals overlap; `worker.lock` is never opened for reading (spy on `open` in each process: only `OsLock` touches it).
  - `test_status_heartbeat_age_and_no_worker__STO_194`: `status` gives the holder and a heartbeat age under 2 s; after release `STO_NO_WORKER`; with a lapsed heartbeat `STO_NO_WORKER`; a `running` job stays `running` after its holder dies until a new holder recovers it.
  - `test_stalled_holder_writes_nothing_after_takeover__STO_195`: holder A (subprocess) claims a two-unit job and sleeps mid-unit; the test suspends A; B acquires after the lapse, recovers and finishes the job; the test resumes A; A's next checkpoint raises `LeaseLost`, its heartbeat stops; checksums of `jobs`, `job_checkpoints`, `run_reports` and content tables equal those after B finished.
  - `test_generation_never_repeats__STO_196`: A (gen 1) stalled; B takes over (gen 2) and exits cleanly; C acquires gen 3; A's checkpoint with gen 1 changes no row; the `worker_leases` row survives every release.
  - `test_lease_and_storage_logging__STO_289`: caplog shows acquired (corpus, holder, generation), released, taken over (old and new generation), yielded at info; lost lease at warning.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 18: Machine-wide limit on `cpu-heavy` jobs

**Files:**
- Create: `src/retrellysrag/storage/slots.py`, `tests/storage/test_slots.py`

**Interfaces:**
- Produces:
  ```python
  class CpuHeavySlots:
      def __init__(self, data_home: Path, cfg: ConfigService) -> None     # locks/cpu-heavy-<n>.lock, n in 0..max-1
      def try_take(self) -> int | None                                    # first free slot, no wait (same OsLock rules)
      def release(self, slot: int) -> None
  ```
  The worker (Task 19) takes a slot before claiming a `cpu-heavy` job (`claim_next(skip_cpu_heavy=True)` when none is free) and releases it when the job leaves `running`; `JobQueue.get` adds notice `STO_CPU_HEAVY_WAIT` to a queued `cpu-heavy` job while no slot is free.

- [ ] **Step 1: Write the failing test** `test_cpu_heavy_limit_across_corpora__STO_163`: two corpora, each with a queued `cpu-heavy` test job of 5 units of 1 s; two worker processes (Task 19's entry, so this test is written now and marked `xfail(strict=True, reason="Task 19")` until Task 19 removes it); only one job is `running` at a time; the other carries `STO_CPU_HEAVY_WAIT`; a `free` job on the waiting corpus runs meanwhile; killing the running process lets the other job start within `election_poll_s`. A unit test without processes checks `try_take` returns None when the one slot is held by another process.
- [ ] **Step 2: Run, implement, run, commit.**

### Task 19: Worker loop, crash recovery and multi-process rules

**Files:**
- Create: `src/retrellysrag/storage/worker.py`, `tests/storage/test_worker.py`, `tests/storage/test_multiprocess.py`, `tests/support/worker_entry.py`, `tests/support/job_kinds.py`

**Interfaces:**
- Consumes: Tasks 14, 16, 17, 18.
- Produces:
  ```python
  @dataclass(frozen=True)
  class JobContext:
      job: JobRecord; lease: LeaseToken; queue: SqliteJobQueue; store: SqliteCorpusStore
      def done(self, unit_key: str) -> bool
      def checkpoint(self, unit_key: str, progress: dict, apply: Callable[[WriteTxn], None], *, epoch_reason: str | None = None) -> None
      def stop_requested(self) -> bool     # control, yield, preemption, lease lost
  @dataclass(frozen=True) class JobOutcome: state: Literal["succeeded", "failed"]; result: dict | None; report: dict; error_code: str | None = None
  JobHandler = Callable[[JobContext], JobOutcome]
  @dataclass(frozen=True) class WorkerExit: reason: Literal["idle", "stopped"]; jobs_run: int
  def run_worker(settings: ProcessSettings, *, kinds: Mapping[str, JobHandler], corpora: Sequence[str] | None = None,
                 idle_exit_s: float | None = 300.0, request_yield: bool = False, stop: threading.Event | None = None) -> WorkerExit
  def main(argv: Sequence[str] | None = None) -> int    # python -m retrellysrag.storage.worker --data-home D [--corpus ID]... [--idle-exit S|never] [--yield]
  ```
  M0 ships no production job kind; `main` runs with an empty kind table and exits idle. Test kinds (`tests/support/job_kinds.py`): `count_units` (parameters `units`, `sleep_s`; each unit appends `<unit_key>` to `<data home>/tmp/<job_id>.exec` before working, then checkpoints) and `crash_after` (calls `os._exit(1)` at a given unit). After each job the holder runs `wal_checkpoint(PASSIVE)`; at idle and at release `wal_checkpoint(TRUNCATE)`, retried at the next tick when blocked; also when the WAL exceeds `data.sqlite.wal_truncate_bytes` (STO-231).

- [ ] **Step 1: Write the failing tests.**
  - `test_crash_recovery_kill_mid_job__RDM_103__STO_166__MST_092`: worker process 1 runs `count_units` (10 units, 0.3 s); the test kills it (`kill()`) after 3 checkpoints; worker process 2 takes the lease, recovers (`crash_resumes == 1`), skips done units and finishes; every unit key has exactly one checkpoint; the `.exec` file shows at most one unit executed twice.
  - `test_job_survives_every_process_exit__MST_033`: enqueue from one process, exit every process; the job is `queued`; a worker started later runs it to `succeeded`.
  - `test_worker_loop_competes_yields_and_idles__STO_191`: `run_worker(idle_exit_s=1)` with no job exits `idle` and releases; with jobs on two corpora it takes both leases; `corpora=["a"]` competes only for `a`; `request_yield=True` makes the current holder release at its next checkpoint and that holder does not re-acquire for `2 * election_poll_s`; the run report matches an in-process run.
  - `test_wal_checkpoints__STO_231`: after a job the WAL holds no committed frames beyond the passive checkpoint; at release the `-wal` file is 0 bytes; with a reader holding a snapshot the TRUNCATE is retried at the next tick and succeeds after the reader ends.
  - `test_no_daemon_or_detached_process__MST_020`: an `ast` scan of `src/` finds no `os.fork`, `daemon=True` thread other than the heartbeat thread, `subprocess` with `start_new_session`, `creationflags` with `DETACHED_PROCESS`, or `os.setsid`; `run_worker` returns when idle.
  - `test_readers_not_blocked_by_holder__STO_230`: a holder runs a long write job; three reader processes complete 100 read transactions each without waiting longer than 100 ms.
  - `test_concurrent_registry_and_job_writers__STO_233`: 3 writer processes (registry rows, job enqueues and control) and 3 readers, 300 rows each: all rows present, zero errors; prints the time so CI logs record each system (the 30,000-row form of research 04 is a benchmark run only with the owner's permission, Task 28).
  - Remove the `xfail` marks of Tasks 9 (worker case of CFG-919) and 18.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 20: Maintenance, copy, protocols and the open-file limit

**Files:**
- Create: `src/retrellysrag/storage/maintenance.py`, `storage/copy.py`, `storage/protocols.py`, `storage/limits.py`, `src/retrellysrag/storage/__init__.py` (re-exports), `tests/storage/test_maintenance.py`, `tests/storage/test_copy.py`, `tests/storage/test_protocols.py`, `tests/storage/contracts/` (contract suites)

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True) class Finding: name: str; count: int; examples: tuple[str, ...]
  @dataclass(frozen=True) class CheckReport: level: str; ok: bool; findings: tuple[Finding, ...]
  @dataclass(frozen=True) class CollectReport: files: int; bytes: int; paths: tuple[str, ...]   # paths relative to the data home
  class Maintenance:
      def __init__(self, registry: SqliteRegistry, cfg: ConfigService) -> None
      def collect_tmp(self, *, apply: bool = False) -> CollectReport                   # STO-279
      def check_data_home(self) -> CheckReport                                         # STO-280
      def check_corpus(self, corpus_uid: str, level: Literal["quick", "full"]) -> CheckReport   # STO-281, items that exist in M0
  @dataclass(frozen=True) class CopyOptions: empty_tables: tuple[str, ...] = (); reset_runtime_state: bool = False
  @dataclass(frozen=True) class CopyResult: index_epoch: int; size_bytes: int; seconds: float
  def copy_consistent(store: SqliteCorpusStore, dest: Path, options: CopyOptions) -> CopyResult   # VACUUM INTO; dest must not exist
  def raise_open_file_limit() -> tuple[int, int]     # STO-235. POSIX: soft limit raised to the hard limit, capped by kern.maxfilesperproc on macOS; warning on refusal; returns (old, new); Windows: no-op
  # protocols.py: typing.Protocol classes Registry, CorpusStore, OriginalsStore, JobQueue, WorkerLease, Maintenance, Migrator
  ```
  `retrellysrag.storage` re-exports the Protocols and the default implementations; callers import only from it. `check_corpus` `full` in M0 covers: `quick_check`/`integrity_check`, `application_id`, schema version, `foreign_key_check`, item 1 (placements against text), item 4 (chunks with no retained placement), item 6 (originals rows and files), item 9 (`running` jobs with no live lease); items 2, 3, 5, 7, 8 arrive with their tables (spec 02 section 21).

- [ ] **Step 1: Write the failing tests.**
  - `test_collect_tmp__STO_279`: files older than 24 h in `<data home>/tmp/`, a corpus `tmp/`, and `*.tmp` under `vectors/` are listed by a dry run and deleted by `apply=True`; younger files and other files stay; the report has files and bytes.
  - `test_check_data_home__STO_280`: reports a registered path that is gone, a `corpus.db` whose uid differs from the row, an unregistered directory under `corpora/` (never deleted), a leftover `*.tmp`, and each database's `application_id` and `user_version`.
  - `test_check_corpus_quick_and_full__STO_281`: quick on a healthy corpus is ok; full finds a seeded placement mismatch, an orphan chunk, an `originals` row without a file and a file without a row, and a `running` job with no lease; at most 20 examples per finding.
  - `test_repair_invents_nothing__STO_286`: a deleted `extracted_texts` row is reported as damage with the hint to restore a snapshot; no primitive writes a base-table row (row counts of base tables unchanged after `collect_tmp(apply=True)` and checks).
  - `test_deleting_derived_files_loses_nothing__STO_001`: after deleting `<data home>/tmp/`, `<data home>/cache/` and each corpus `tmp/`, `check_data_home` and `check_corpus(full)` are ok and every table's row count is unchanged.
  - `test_copy_consistent__STO_300`: copying while another process writes gives a copy that passes `integrity_check`, whose epoch equals the one returned; an existing `dest` is refused; `empty_tables=("dead_letters",)` empties it; `reset_runtime_state` sets `running` jobs `queued` and deletes `job_checkpoints`; no vector file is copied.
  - `test_only_storage_opens_databases__STO_004`: an `ast` scan finds `sqlite3`, `mmap` and `numpy.memmap` imported only under `retrellysrag/storage/`, and no module outside `storage` opens a path under `corpora/` or `originals/`.
  - `test_storage_defaults_satisfy_protocols__MST_040`: each default class is an instance of its `runtime_checkable` Protocol, and each Protocol's contract suite in `tests/storage/contracts/` passes against the default.
  - `test_protocol_returns_are_model_dataclasses__MST_041`: every public method's return annotation in `protocols.py` is a dataclass of `retrellysrag.model` (or a container of them, `None`, or a builtin scalar), never `sqlite3.Row` or a third-party type.
  - `test_protocols_live_in_storage_with_contract_suites__STO_320`: `retrellysrag.storage.__all__` holds the seven M0 Protocols; each has a contract suite module.
  - `test_open_file_limit_raised__STO_235` (D-102): on POSIX, after `raise_open_file_limit()` the soft limit is at least `min(hard, 4096)`; a soft limit lowered to 256 in a subprocess is raised; on Windows the call returns without error. The worker entry and the CLI entry call it at start.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

## Phase F - The API layer

### Task 21: Tool specs, input schemas and parameter validation

**Files:**
- Create: `src/retrellysrag/mcp/toolspec.py`, `mcp/schema.py`, `mcp/validate.py`, `mcp/catalog.py`, `tests/support/fixture_tools.py`, `tests/api/test_toolspec.py`, `tests/api/test_validate.py`

**Interfaces:**
- Produces:
  ```python
  ParamType = Literal["string", "integer", "number", "boolean", "enum", "list", "object", "date", "timestamp", "corpus_ref", "slug", "cursor"]
  @dataclass(frozen=True)
  class ConfigDefault: key: str                      # default named by a configuration key (API-014)
  @dataclass(frozen=True)
  class ParamSpec:
      name: str; type: ParamType; required: Literal["yes", "no", "one of", "per action"]
      default: object | ConfigDefault | None = None
      enum: tuple[str, ...] | None = None; minimum: float | None = None; maximum: float | None = None
      item_type: ParamType | None = None; max_length: int | None = None; max_items: int | None = None
      group: str | None = None                       # members of a "/" group share a group name
      actions: tuple[str, ...] | None = None         # "per action": required for these values of `action`
      owner_code: str | None = None                  # API-018: schema typed loosely, owner returns this code
      owner_check: Callable[[object], bool] | None = None
  @dataclass(frozen=True)
  class ToolSpec:
      name: str; toolset: Literal["query", "admin", "work"]; owner: str
      params: tuple[ParamSpec, ...]; handler: Callable[[dict, "HandlerContext"], dict]
      gate: Literal["never", "every_call", "actions"] = "never"; gated_actions: tuple[str, ...] = ()
      read_only: bool = False; destructive: bool = False
      names_corpus: bool = False; paged: bool = False
      result_schema: dict = field(default_factory=dict)     # JSON Schema of the tool's own fields (API-181)
      error_codes: tuple[str, ...] = ()                     # the tool block's codes (added to API-033)
      summary: Callable[[dict], str] | None = None          # approval screen text for gated tools
  class Catalog:
      def __init__(self, tools: Iterable[ToolSpec]) -> None
      def get(self, name: str) -> ToolSpec | None; def all(self) -> list[ToolSpec]
      def enabled(self, toolsets: frozenset[str]) -> list[ToolSpec]
  PRODUCTION_CATALOG: Catalog    # empty in M0
  def input_schema(tool: ToolSpec) -> dict       # API-011: type object, properties, required, additionalProperties false
  def validate_params(tool: ToolSpec, raw: Mapping[str, object] | None, cfg: ConfigSnapshot | None) -> dict  # API-012 to API-017
  ```
- Fixture catalog (`tests/support/fixture_tools.py`, `FIXTURE_CATALOG`, `FIXTURE_COMMANDS`):

  | Tool | Set | Parameters | Behaviour |
  |---|---|---|---|
  | `t_echo` | query | `text` string yes; `count` integer no 3, 1 to 10; `age_hours` integer no, default key `data.tmp.max_age_hours`; `flag` boolean no false; `mode` enum `a`,`b` no `a`; `tags` list of string no; `options` object no; `day` date no; `left`/`right` string one of (group); `slug` string no, owner-checked `COR_ID_INVALID` with the `Slug` rule; `corpus` corpus_ref no; `notice` boolean no false | Returns `{"echo": <validated params>}`; with `notice` adds `STO_NO_WORKER` for `corpus` |
  | `t_page` | query | `limit` integer no 10, 1 to 50; `cursor` cursor no | 25 fixed rows; returns `{"rows": [...], "next_cursor": ...}` |
  | `t_act` | admin | `action` enum `get`,`put` yes; `value` string per action (`put`) | Returns `{"action": ..., "value": ...}` |
  | `t_gate` | admin | `target` string yes; `dry_run` boolean no false | Gate `every_call`; writes `<data home>/tmp/<target>.done`; dry run writes nothing |
  | `t_fail` | admin | `code` string yes; `crash` boolean no false | Raises `make_error(code)`; `crash` raises `RuntimeError` |
  | `t_work` | work | none | Returns `{}` |

- [ ] **Step 1: Write the failing tests.**
  - `test_names_snake_case_and_enums__API_010`: every fixture tool and parameter name matches `^[a-z][a-z0-9_]*$`; `validate_params` rejects a parameter `Text` as unknown.
  - `test_input_schema_generated_from_table__API_011`: `input_schema(t_echo)` equals a hand-written expected dict in the test (names, JSON types, required list holds `text` only, defaults, enum, minimum and maximum, `additionalProperties: false`; `slug` plain string; `left` and `right` plain strings).
  - `test_unknown_parameter__API_012`: `{"text": "x", "left": "l", "bogus": 1}` gives `API_UNKNOWN_PARAMETER` with `detail.parameter == "bogus"`; the handler is not called.
  - `test_invalid_parameter__API_013`: missing `text`, `count="3"`, `count=11`, `mode="c"`, both `left` and `right` each give `API_INVALID_PARAMETER` with `detail.parameter` and `detail.expected`; `slug="Bad Slug"` gives `COR_ID_INVALID` instead.
  - `test_null_is_absent_and_server_defaults__API_014`: `count=None` gives 3; `age_hours` absent gives the effective `data.tmp.max_age_hours` (24, or the user layer's value when set).
  - `test_groups_and_per_action__API_015`: one of `left`/`right` required; `t_act` `put` without `value` invalid, `get` with `value` invalid.
  - `test_default_length_limits__API_016`: a 4,097-character string and a 1,001-item list are invalid.
  - `test_validation_order__API_017`: a call with an unknown parameter and an unknown corpus returns `API_UNKNOWN_PARAMETER` and its message names no corpus.
  - `test_owner_checked_parameters__API_018`: `slug` is typed as a plain string in the schema with no pattern; the owner's code is returned for a bad value.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 22: Engine facade, result envelope, notices and cursors

**Files:**
- Create: `src/retrellysrag/engine/facade.py`, `engine/session.py`, `engine/approval.py`, `src/retrellysrag/mcp/envelope.py`, `mcp/cursor.py`, `tests/api/test_envelope.py`, `tests/api/test_cursor.py`, `tests/api/test_engine.py`

**Interfaces:**
- Consumes: Tasks 5, 9, 10, 14, 21.
- Produces:
  ```python
  @dataclass
  class Session: session_id: str; notices: NoticeLog         # new_id("ses") at creation (API-005 arrives in M1)
  class ApprovalStore(Protocol):
      def record_pending_approval(self, *, kind: str, tool: str, parameters: dict, summary: str, requested_by: str) -> str   # SqliteRegistry implements it
  class Confirmer(Protocol):
      def available(self) -> bool
      def confirm(self, screen: str) -> bool
  @dataclass(frozen=True)
  class CallContext: session: Session; actor: Literal["mcp", "cli"]; confirmer: Confirmer | None = None
  @dataclass(frozen=True)
  class HandlerContext: engine: "Engine"; call: CallContext; cfg: ConfigSnapshot | None; notices: list[Notice]
  @dataclass(frozen=True)
  class Outcome: ok: bool; result: dict | None; error: RagError | None; notices: tuple[Notice, ...]
  class Engine:
      def __init__(self, catalog: Catalog, settings: ProcessSettings, *, approvals: ApprovalStore | None = None,
                   registry_factory: Callable[[], SqliteRegistry] | None = None) -> None
      def call(self, tool: str, params: Mapping[str, object] | None, ctx: CallContext) -> Outcome
      @property
      def registry(self) -> SqliteRegistry | None
  def outcome_to_wire(outcome: Outcome, session: Session) -> tuple[bool, str]   # (is_error, compact JSON); notices admitted through session.notices
  # cursor.py
  def encode_cursor(tool: str, params: Mapping[str, object], position: object) -> str
  def decode_cursor(cursor: str, tool: str, params: Mapping[str, object]) -> object   # API_CURSOR_INVALID on any mismatch
  ```
  `Engine.call` order: data home known (else `CFG_FILE_INVALID`, CFG-113); tool exists (else `API_INTERNAL_ERROR`, the MCP layer answers unknown tools itself); `validate_params`; corpus resolution for `corpus_ref` parameters through the registry (`COR_CORPUS_NOT_FOUND`); gate: when the tool is gated and the call is not a dry run, ask `confirmer` if `available()` (decline gives `OPS_CONSENT_DECLINED`), else `approvals.record_pending_approval(kind="tool_call", ..., requested_by=ctx.actor)` (the engine's `approvals` defaults to its registry) and fail with `OPS_APPROVAL_NEEDS_TERMINAL` carrying `detail.approval_id` and the hint "run `retrellys approve <id>` in a terminal" (PLG-313; MCP pending results are M1); handler; any other exception gives `API_INTERNAL_ERROR` (retryable false) logged at error. The engine holds no CLI or MCP logic (PLG-001).

  Cursor bytes: `b"\x01" + tool.encode() + b"\x00" + params_hash16.encode() + b"\x00" + canonical_json(position).encode()`, base64url without padding, where `params_hash16 = sha256_hex(canonical_json(params without "cursor"))[:16]`; at most 512 characters.

- [ ] **Step 1: Write the failing tests.**
  - `test_success_is_one_compact_text_block__API_030`: `outcome_to_wire` of a `t_echo` success is `(False, text)` with no newline or indentation in `text`, parsing to one object.
  - `test_reserved_fields__API_031`: every result has `notices` (possibly empty); `t_page` has `next_cursor` (null on the last page); no reserved name is used for a tool field.
  - `test_failure_envelope__API_032`: `t_fail` with `STO_DB_BUSY` gives `(True, text)` parsing to `{"error": {...}, "notices": [...]}` with the four fields; `detail` present only when set.
  - `test_common_codes_available_to_every_tool__API_033`: for each fixture tool, `t_fail`-style injection of `API_INTERNAL_ERROR`, `STO_DB_BUSY`, `STO_DISK_FULL`, `STO_DB_CORRUPT`, `STO_REGISTRY_READONLY` through a patched handler produces a valid failure with the catalog's `retryable`; a `corpus_ref` naming no corpus gives `COR_CORPUS_NOT_FOUND`; `t_page` with a foreign cursor `API_CURSOR_INVALID`.
  - `test_messages_plain_and_bounded__API_034`: every failure produced by the fixture calls has a message of at most 300 characters with no path, query text or value of `text`.
  - `test_internal_error_keeps_serving__API_033`: `t_fail crash=true` gives `API_INTERNAL_ERROR` and the next call succeeds.
  - `test_notice_key_once_per_session_across_tools__API_036`: `t_echo notice=true corpus=c1` twice and `t_page` emitting the same notice: one appearance; corpus `c2`: another; a synthetic `CFL_RULING_LAPSED` with two different `key_extra` values gives two; `API_DEPRECATED` keyed by item name.
  - `test_cursor_round_trip_and_mismatch__API_070`: encode then decode returns the position; another tool, other parameters, a flipped byte, a wrong version byte or a 513-character string give `API_CURSOR_INVALID`; paging `t_page` with `limit` 10 returns 25 rows exactly once.
  - `test_gated_call_without_confirmer_records_pending__PLG_313`: `t_gate` without a confirmer (actor `cli`) inserts one `pending_approvals` row with `kind = 'tool_call'`, `state = 'pending'`, `requested_by = 'cli'`, writes no `.done` file and fails with `OPS_APPROVAL_NEEDS_TERMINAL` and `detail.approval_id` matching `^ap_`; with a confirmer answering yes it writes the file; answering no gives `OPS_CONSENT_DECLINED`; `dry_run=true` asks nothing and records nothing.
  - `test_no_data_home_every_tool_fails__CFG_113`: an engine with `settings.data_home is None` returns `CFG_FILE_INVALID` for every fixture tool.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 23: MCP server, toolsets and the conformance harness

**Files:**
- Create: `src/retrellysrag/mcp/server.py`, `mcp/__main__.py`, `tests/api/conformance/test_harness.py`, `tests/api/test_server.py`, `tests/api/conformance/expected_schemas.py`

**Interfaces:**
- Consumes: Tasks 21 and 22; the `mcp` SDK.
- Produces:
  ```python
  def build_server(engine: Engine, toolsets: frozenset[str], session: Session) -> "mcp lowlevel Server"
      # registers its own handlers for tools/list and tools/call (not the SDK's validating decorators):
      # tools/list -> only enabled tools, each with name, description, inputSchema; capabilities tools.listChanged false
      # tools/call of a name not in the catalog -> JSON-RPC error -32602 (API-035)
      # tools/call of a catalog tool not enabled -> API_TOOL_NOT_ENABLED result (API-112)
      # otherwise engine.call(...) -> CallToolResult(isError, [TextContent(text)])
  def main(argv: Sequence[str] | None = None) -> int     # python -m retrellysrag.mcp [--toolsets ...] [--data-home ...]
      # resolve_process_settings(role="server"); UsageError -> message on stderr, nothing on stdout, exit 2; else serve stdio
  ```
  First step of the task: confirm that the locked `mcp` 2.x release provides a low-level server whose request handlers can be replaced, a stdio transport, and an in-memory client and server pair for tests; name the three entry points in the task report. If any is missing, stop and report before writing code.

- [ ] **Step 1: Write the failing tests** (scripted client over the SDK's in-memory pair, fixture catalog).
  - `test_toolset_filter__API_112`: default toolsets list `t_echo` and `t_page` only; `admin` adds `t_act`, `t_gate`, `t_fail`; `work` adds `t_work`; a call of `t_act` by default returns `API_TOOL_NOT_ENABLED` with the hint naming `admin` and the CLI.
  - `test_unknown_toolset_exits_2__API_111`: `python -m retrellysrag.mcp --toolsets bogus` and `RETRELLYSRAG_TOOLSETS=bogus` each exit 2, write `PLG_USAGE` to stderr and nothing to stdout; `--toolsets query,admin,work` starts and answers `tools/list` (then the test closes stdin).
  - `test_protocol_faults_are_jsonrpc_errors__API_035`: calling `no_such_tool` returns a JSON-RPC error with code -32602, not a tool result.
  - `test_schema_conformance__API_180`: for each fixture tool, the listed `inputSchema` equals `expected_schemas.py`; one valid call per parameter passes; an unknown parameter gives `API_UNKNOWN_PARAMETER`; a wrong type gives `API_INVALID_PARAMETER`.
  - `test_result_conformance__API_181`: every fixture call's result validates with `jsonschema` against the tool's `result_schema` plus the reserved fields; has `notices`; is one compact text block.
  - `test_error_conformance__API_182`: every code in each fixture tool's `error_codes`, `COR_ID_INVALID` through `slug`, `COR_CORPUS_NOT_FOUND` through `corpus`, and `COR_CORPUS_READ_ONLY`, `STO_DB_BUSY`, `STO_DISK_FULL`, `STO_DB_CORRUPT` through `t_fail` injection are provoked; each has the four MST-100 fields, the catalog's `retryable` and `isError` true.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

## Phase G - CLI and launcher

### Task 24: CLI skeleton, output and exit codes

**Files:**
- Create: `src/retrellysrag/cli/main.py`, `cli/parser.py`, `cli/output.py`, `cli/commands.py`, `tests/support/cli_entry.py`, `tests/cli/test_parser.py`, `tests/cli/test_output.py`, `tests/cli/test_parity.py`, `tests/cli/test_placement.py`

**Interfaces:**
- Consumes: Tasks 10, 21, 22.
- Produces:
  ```python
  @dataclass(frozen=True) class CommandSpec: tool: str; words: tuple[str, ...]; positionals: tuple[str, ...] = ()
  PRODUCTION_COMMANDS: tuple[CommandSpec, ...] = ()          # empty in M0
  GLOBAL_FLAGS: tuple[str, ...]  # --data-home --profile --project-dir --offline --output --json --override-access --no-color --quiet --debug
  FORBIDDEN_FLAGS = ("yes", "assume-yes", "force-approve", "non-interactive")
  def build_parser(catalog: Catalog, commands: Sequence[CommandSpec]) -> argparse.ArgumentParser
  def main(argv: Sequence[str] | None = None, *, catalog: Catalog = PRODUCTION_CATALOG,
           commands: Sequence[CommandSpec] = PRODUCTION_COMMANDS, env: Mapping[str, str] | None = None,
           stdin=None, stdout=None, stderr=None, confirmer: Confirmer | None = None,
           approvals: ApprovalStore | None = None) -> int
  def entry() -> None   # console script: raise_open_file_limit(); sys.exit(main())
  EXIT = {"ok": 0, "error": 1, "usage": 2, "approval": 3, "retryable": 4, "job_failed": 5}
  ```
  Flags follow PLG-202: `--x` and `--no-x` for booleans (`argparse.BooleanOptionalAction`); list flags repeat or take one comma-separated value; object parameters take `--<name>-file <path>` (`-` reads standard input); enum values are not choices in the parser (the engine checks, PLG-204). Unknown flags, missing positionals and malformed JSON files raise `UsageError` (exit 2). Exit code from an error: `retryable` true gives 4; `OPS_APPROVAL_NEEDS_TERMINAL`, `OPS_CONSENT_DECLINED` give 3; `PLG_USAGE` 2; else 1. `--json` writes exactly one object; human form per "Choices this plan makes". `--help` first line of each tool command is `Tool \`<tool>\` (spec 10 section 12)`; for test tools `Tool \`<tool>\``. Fixture commands: `test echo <text>`, `test page`, `test act <action>`, `test gate <target>`, `test fail <code>`, `test work`. `tests/support/cli_entry.py` calls `main(sys.argv[1:], catalog=FIXTURE_CATALOG, commands=FIXTURE_COMMANDS)`; pending approvals go to the data home's registry (D-102).

- [ ] **Step 1: Write the failing tests** (in-process `main(...)` with `FIXTURE_CATALOG` and captured streams, plus one subprocess run through `cli_entry.py` per exit code).
  - `test_command_for_every_tool_and_no_other__PLG_200`: with the production catalog the command table equals the production catalog (both empty in M0); with the fixture catalog the command set equals the tool set.
  - `test_cli_ignores_toolsets__PLG_201`: `RETRELLYSRAG_TOOLSETS=query` does not hide `test act`.
  - `test_flag_forms__PLG_202`: `--flag` and `--no-flag`; `--tags a --tags b` and `--tags a,b` both give `["a","b"]`; `--options-file f.json` and `--options-file -` with standard input; no global flag equals a parameter name.
  - `test_absent_flag_not_sent__PLG_203`: `test echo hi --left x` sends only `text` and `left` (spy on `Engine.call`).
  - `test_engine_checks_groups_cli_checks_syntax__PLG_204`: `--left a --right b` reaches the engine and returns `API_INVALID_PARAMETER` exit 1; an unknown flag gives exit 2 with `PLG_USAGE`.
  - `test_bad_json_file_is_usage_error__PLG_204` (Review Focus 3): a non-UTF-8 file, an empty file and invalid JSON each exit 2 with `PLG_USAGE`; the engine is not called.
  - `test_exit_codes__PLG_300`: success 0; `test fail STO_DB_CORRUPT` 1; unknown flag 2; `test gate t` with no terminal 3; `test fail STO_DB_BUSY` 4.
  - `test_output_modes__PLG_310`: with standard output not a terminal the default is plain human form; `--json` writes exactly one JSON object and nothing else to stdout; `RETRELLYSRAG_FORMAT=json` does the same; diagnostics go to stderr.
  - `test_error_and_notice_lines__PLG_311`: human failure prints `error <CODE>: <message>`, `hint: <hint>`, `retryable: yes|no` to stderr; a notice prints `notice <CODE>: <message>`; JSON form carries the four fields.
  - `test_help_names_tool__PLG_325`: the first line of `test echo --help` names `t_echo`; help holds no corpus name of the test data home.
  - `test_parity__PLG_902`: for each fixture command, its flags (from parser introspection, positionals included) equal the tool's parameter names hyphenated, plus the global flags; no forbidden flag exists anywhere.
  - `test_output_and_exit_codes_part_a__PLG_906`: `--json` stdout of each fixture command equals `outcome_to_wire` for the same call in a fresh session; codes 0 to 4 provoked; an error shows the four MST-100 fields.
  - `test_conformance_parts_placed_by_milestone__PLG_912`: test names under `tests/` contain `PLG_905` and `PLG_906` only with part A (no `part_b` or `part_c` in M0); the M0 parts need only the CLI skeleton (they import nothing from a later-milestone module).
  - `test_cli_never_reads_plugin_options__CFG_055`: running `cli_entry` with `CLAUDE_PLUGIN_OPTION_DATA_HOME=<other>` uses the default or `RETRELLYSRAG_HOME`, never `<other>`.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 25: Approval at a terminal

**Files:**
- Create: `src/retrellysrag/cli/terminal.py`, `tests/cli/test_approval.py`

**Interfaces:**
- Produces:
  ```python
  class TerminalConfirmer:   # implements Confirmer
      def __init__(self, stdin, stdout) -> None
      def available(self) -> bool           # stdin.isatty() and stdout.isatty()
      def confirm(self, screen: str) -> bool   # prints the screen, asks "Approve? [y/N] " on the terminal device
                                               # (/dev/tty on POSIX, CONIN$/CONOUT$ on Windows); True only for "y" or "yes", any case
  def approval_screen(tool: ToolSpec, params: dict, corpus: str | None) -> str
      # first line "RetrellysRAG asks for approval: <tool> <action> on <corpus>" (API-095 form), then tool.summary(params)
  ```
  The CLI passes a `TerminalConfirmer` to the engine. There is no flag, variable or file that answers yes (PLG-313, SEC-197).

- [ ] **Step 1: Write the failing tests.**
  - `test_gated_without_terminal_records_pending__PLG_905` (part A): `cli_entry test gate t1` with pipes: exit 3; stderr names `OPS_APPROVAL_NEEDS_TERMINAL`, the `ap_` id and "run `retrellys approve <id>` in a terminal"; `registry.db` holds one `pending_approvals` row for `t_gate` with `requested_by = 'cli'` and `state = 'pending'`; no `.done` file.
  - `test_gated_at_pseudo_terminal_answer_y_runs__PLG_905` (part A): spawn `cli_entry test gate t2` under a pseudo-terminal (`pty.fork` on POSIX; `winpty.PtyProcess` on Windows); read until `Approve? [y/N]`; send `y`; exit 0 and the `.done` file exists. Sending `n` exits 3 with `OPS_CONSENT_DECLINED` and writes nothing.
  - `test_no_yes_flag_and_dry_run_asks_nothing__PLG_313`: `test gate t3 --yes` exits 2; `test gate t3 --dry-run` exits 0 with no prompt and no pending entry; the screen's first line has the API-095 form.
- [ ] **Step 2: Run, implement, run (PASS), commit.**

### Task 26: Plugin launcher and the `runtime/` lock

**Files:**
- Create: `plugin/bin/retrellys` (POSIX shell, mode 0755), `plugin/bin/_data_home.py`, `plugin/runtime/pyproject.toml`, `plugin/runtime/uv.lock`, `tests/plugin/test_launcher.py`, `tests/plugin/fake_uv.py`

**Interfaces:**
- Produces: the launcher behaviour below, and `_data_home.py` (stdlib only, run with `python -I`) printing the data home by STO-010 and STO-011 without the argument (variable, redirect, default).
  ```sh
  # plugin/bin/retrellys (outline; the implementer writes the script)
  # 1. find uv: `command -v uv`, then $XDG_BIN_HOME/uv, $HOME/.local/bin/uv, $HOME/.cargo/bin/uv,
  #    /opt/homebrew/bin/uv, /usr/local/bin/uv (each also as uv.exe under Git Bash on Windows) (audit T4);
  #    none found: one line on stderr naming https://docs.astral.sh/uv/ and exit 1 (PLG-161's wording is M1)
  # 2. environment directory: $RETRELLYSRAG_PLUGIN_DATA/venv, else $CLAUDE_PLUGIN_DATA/venv (empty counts as unset),
  #    else "<data home>/cache/venv" with <data home> from
  #    `uv run --no-project --managed-python --python ">=3.12,<3.14" python -I "$here/_data_home.py"`
  #    (the PLG-037 environment record arrives in M1)
  # 3. export UV_PROJECT_ENVIRONMENT; exec "$uv" run --locked --managed-python --no-build --project "$plugin/runtime" retrellys "$@"
  ```
  `plugin/runtime/pyproject.toml`: `[project] name = "retrellysrag-runtime"`, `requires-python = ">=3.12,<3.14"`, `dependencies = ["retrellysrag==0.1.0.dev0"]`, `[project.optional-dependencies]` with exactly the package's extras (none in M0), `[tool.uv] package = false`, `exclude-newer` as the root project, `[tool.uv.sources] retrellysrag = { path = "../..", editable = false }`. If uv refuses to build the path source under `--no-build`, use the fallback: `retrellysrag` comes from a wheel built by `uv build --wheel --out-dir plugin/runtime/wheels` (git-ignored) found through `[tool.uv] find-links = ["wheels"]`; the launcher test builds it first. M1 replaces the source with the PyPI release (D-047).

- [ ] **Step 1: Write the failing tests** (the fake uv is a Python script installed as `uv` in a fake home's `.local/bin`, recording its argv and `UV_PROJECT_ENVIRONMENT` to a file; tests run the launcher with `bash`, PATH `/usr/bin:/bin` plus the Python of the test for `_data_home.py` through the fake uv; on Windows through Git Bash).
  - `test_launcher_command_line__PLG_032`: argv recorded is `run --locked --managed-python --no-build --project <plugin>/runtime retrellys mcp --toolsets query`; arguments with spaces pass through intact; `runtime/pyproject.toml` requires exactly `retrellysrag==<package version>` and `>=3.12,<3.14`; its extras equal the package's; `runtime/uv.lock` exists with hashes.
  - `test_launcher_finds_uv_on_minimal_path__PLG_032` (audit T4): with PATH lacking uv and uv in `<fake home>/.local/bin`, the launcher runs it; with no uv anywhere it exits 1 with one line on stderr and nothing on stdout.
  - `test_launcher_environment_directory__PLG_033`: `RETRELLYSRAG_PLUGIN_DATA=<dir with space>` gives `<dir>/venv`; only `CLAUDE_PLUGIN_DATA` gives its `venv`; an empty `RETRELLYSRAG_PLUGIN_DATA` falls through; neither gives `<data home>/cache/venv` where `RETRELLYSRAG_HOME` sets the data home, or the redirect in the default `config.toml`; `_data_home.py` agrees with `resolve_process_settings(role="cli")` for each case.
  - `test_launcher_end_to_end__PLG_032__PLG_033` (markers `slow`, `network`; CI only, or locally after asking the owner: builds a real environment of about the size of the root `.venv` in `tmp_path`): with the real uv, `bin/retrellys --help` exits 0 and the environment is under `RETRELLYSRAG_PLUGIN_DATA/venv`.
- [ ] **Step 2:** `uv lock --project plugin/runtime` to create `plugin/runtime/uv.lock`; run, implement, run (PASS), commit.

## Phase H - Cross-cutting checks and completion

### Task 27: Policy, placement and harness checks

**Files:**
- Create: `tests/docs/test_policy.py`, `tests/test_milestone_scope.py`, `tests/test_harness_platforms.py`
- Modify: `NOTICE` (add the IP summary)

- [ ] **Step 1: Write the failing tests.**
  - `test_ip_notice_present__MST_140`: `docs/research/07-ip-and-patent-screening.md` exists; `NOTICE` contains `US20250131289A1`, the three switch names `summaries.community_reports`, `query.global_search`, `query.community_pass`, the words "not legal advice" and "legal review".
  - `test_feature_names_descriptive__MST_141` and `test_registered_names_avoid_published_method_names__TIR_280`: every registered name (catalog tools, error and notice codes, configuration keys, job kinds of `worker.py`, Protocol names) contains none of GraphRAG, LazyGraphRAG, HippoRAG, LinearRAG, Contextual Retrieval, DRIFT, IRCoT, RAG-Fusion (case-insensitive, ignoring `-`, `_` and spaces).
  - `test_no_capability_of_a_later_milestone__RDM_101`: the production catalog holds no tool whose milestone in spec 10 section 10 is later than M0 (it is empty); the configuration registry holds only the M0 key set; the suite runs with no package extra installed (`importlib.metadata` shows none of the PLG-163 extras' packages).
  - `test_harness_runs_unskipped_on_this_system__RDM_102`: runs `pytest tests/api/conformance tests/cli -q -rs` in a subprocess and asserts it passes with zero skipped tests on this system (CI runs it on Windows, macOS and Linux).
- [ ] **Step 2:** Edit `NOTICE` with the master section 12 summary; run (PASS); commit.

### Task 28: Completion checks (RDM-100 to RDM-105)

- [ ] **Step 1: Write** `tests/test_completion.py::test_trace_check_m0_empty__RDM_100` (marker `completion`): runs `tools/trace_check.py --milestone M0` and asserts exit 0 and `untested: 0`.
- [ ] **Step 2: Run the local checks**, each must pass:
  - `uv run pytest` (default markers) and `uv run --python 3.12 pytest`
  - `uv run pytest -m completion`
  - `uv run ruff check` and `uv run ruff format --check`
  - `uv run python tools/spec_check.py` (no problem; `M0: 219`)
  - `uv run python tools/trace_check.py --milestone M0` (`untested: 0`)
  - `uv run python tools/supply_chain/licence_scan.py`, `register_check.py`, `lock_checks.py`
- [ ] **Step 3: Ask the owner** before each of these, stating time and disk: (a) the real-Mac checks `uv run pytest -m manual --run-manual` (STO-012 on real sync folders, D-052; under a minute, no disk); (b) the APFS commit-cost measurement with and without `checkpoint_fullfsync` (audit T2; about a minute, under 100 MB in `tmp`, removed after); (c) the 30,000-row multi-process run of STO-233 on the Mac (about 15 s, under 50 MB, removed after); (d) the advisory audit (network, package names only).
- [ ] **Step 4: Remove `--report-only`** from the CI trace step; ask the owner to push; confirm CI is green on all six combinations: harness (RDM-102), crash recovery (RDM-103), supply chain (RDM-104), trace (RDM-105), every test (RDM-100), no later capability (RDM-101).
- [ ] **Step 5: Record results** (spec changes need the owner's agreement, CLAUDE.md rule 1): spec 02 open point 10 (a) to (e) with the file-system names, path, lock, sharing-error and fsync findings from CI and the Mac; spec 02 open point 6 with the counter probe result; the macOS figure beside STO-233 if measured; `KNOWN_LOCAL_FS` additions. Run the spec check.
- [ ] **Step 6: Report** to the owner every M0 requirement ID with its passing test (the trace output) and mark M0 complete in `docs/specs/16-roadmap.md` (start-milestone step 5.4). Update `docs/prompts/kickoff-m0-foundation.md`'s state table. Commit.

---

## Requirement map

Every ID the map of spec 16 section 11 places in M0, with the task that implements it and the test that verifies it. Test paths are under `tests/`.

| ID | Task | Test |
|---|---|---|
| MST-020 | 19 | storage/test_worker.py::test_no_daemon_or_detached_process__MST_020 |
| MST-022 | 3 | tools/test_supply_chain.py::test_environment_passes_licence_scan__MST_022 |
| MST-026 | 8 | config/test_registry.py::test_numeric_defaults_are_labelled__MST_026 |
| MST-031 | 17 | storage/test_lease.py::test_readers_need_no_lease_writes_use_wal__MST_031 |
| MST-032 | 17 | storage/test_lease.py::test_one_holder_per_corpus_takeover_on_exit_or_lapse__MST_032 |
| MST-033 | 19 | storage/test_worker.py::test_job_survives_every_process_exit__MST_033 |
| MST-040 | 20 | storage/test_protocols.py::test_storage_defaults_satisfy_protocols__MST_040 |
| MST-041 | 20 | storage/test_protocols.py::test_protocol_returns_are_model_dataclasses__MST_041 |
| MST-050 | 3 | tools/test_lock_checks.py::test_locked_wheels_cover_supported_systems__MST_050 |
| MST-051 | 1 | test_project.py::test_managed_python_312_or_313__MST_051 |
| MST-060 | 6 | model/test_ids.py::test_hashes_are_lowercase_sha256_hex__MST_060 |
| MST-061 | 6 | model/test_ids.py::test_content_ids_are_deterministic__MST_061 |
| MST-062 | 6 | model/test_ids.py::test_chunk_id_ignores_version_and_position__MST_062 |
| MST-083 | 5 | model/test_notices.py::test_notice_once_per_session__MST_083 |
| MST-090 | 16 | storage/test_jobs.py::test_job_record_fields__MST_090 |
| MST-091 | 16 | storage/test_jobs.py::test_job_states__MST_091 |
| MST-092 | 16 | storage/test_jobs.py::test_checkpoint_per_unit__MST_092 |
| MST-093 | 16 | storage/test_jobs.py::test_final_state_writes_run_report__MST_093 |
| MST-100 | 5 | model/test_errors.py::test_errors_have_four_fields__MST_100 |
| MST-101 | 5 | model/test_errors.py::test_codes_namespaced_by_prefix__MST_101 |
| MST-120 | 12 | storage/test_migrate.py::test_forward_only_numbered_with_backup__MST_120 |
| MST-123 | 14 | storage/test_epoch.py::test_visible_change_raises_epoch__MST_123 |
| MST-140 | 27 | docs/test_policy.py::test_ip_notice_present__MST_140 |
| MST-141 | 27 | docs/test_policy.py::test_feature_names_descriptive__MST_141 |
| MST-143 | 3 | tools/test_supply_chain.py::test_no_word_vector_training__MST_143 |
| MST-201 | 5 | model/test_notices.py::test_notice_wire_form__MST_201 |
| DAT-001 | 6 | model/test_ids.py::test_identifier_forms_match_master__DAT_001 |
| DAT-002 | 13 | storage/test_schema.py::test_rows_reach_one_corpus_uid__DAT_002 |
| DAT-003 | 13 | storage/test_schema.py::test_unknown_values_stored_as_null__DAT_003 |
| DAT-004 | 6 | model/test_ids.py::test_timestamps_utc_iso8601__DAT_004 |
| STO-001 | 20 | storage/test_maintenance.py::test_deleting_derived_files_loses_nothing__STO_001 |
| STO-002 | 12 | storage/test_sqlite.py::test_sqlite_version_and_features_checked__STO_002 |
| STO-003 | 15 | storage/test_originals.py::test_object_named_by_sha256_hex__STO_003 |
| STO-004 | 20 | storage/test_protocols.py::test_only_storage_opens_databases__STO_004 |
| STO-010 | 10 | config/test_process.py::test_default_data_home_per_platform__STO_010 |
| STO-011 | 10 | config/test_process.py::test_data_home_resolution_order__STO_011 |
| STO-012 | 11 | storage/test_paths.py::test_macos_sync_rules__STO_012 |
| STO-013 | 11 | storage/test_paths.py::test_network_fs_types_refused__STO_013 |
| STO-014 | 7 | platform/test_locks.py::test_extended_length_path__STO_014 |
| STO-015 | 14 | storage/test_registry.py::test_register_external_corpus__STO_015 |
| STO-016 | 14 | storage/test_registry.py::test_missing_path_marks_missing__STO_016 |
| STO-017 | 14 | storage/test_registry.py::test_create_and_delete_corpus__STO_017 |
| STO-019 | 11 | storage/test_paths.py::test_cache_dir_holds_caches_only__STO_019 |
| STO-030 | 14 | storage/test_registry.py::test_registry_write_bound_and_json_check__STO_030 |
| STO-033 | 14 | storage/test_registry.py::test_rediscover_corpora__STO_033 |
| STO-034 | 14 | storage/test_registry.py::test_readonly_registry__STO_034 |
| STO-050 | 12 | storage/test_sqlite.py::test_connection_settings_applied__STO_050 |
| STO-051 | 12 | storage/test_sqlite.py::test_write_transaction_rules__STO_051 |
| STO-052 | 12 | storage/test_sqlite.py::test_read_snapshot_and_bound__STO_052 |
| STO-053 | 17 | storage/test_lease.py::test_content_writes_need_lease__STO_053 |
| STO-055 | 12 | storage/test_sqlite.py::test_busy_retry_and_nowait__STO_055 |
| STO-056 | 12 | storage/test_sqlite.py::test_write_checks_schema_version__STO_056 |
| STO-060 | 14 | storage/test_corpus_store.py::test_change_and_epoch_commit_together__STO_060 |
| STO-061 | 15 | storage/test_originals.py::test_file_before_reference__STO_061 |
| STO-071 | 13 | storage/test_schema.py::test_ledger_rejects_update_delete__STO_071 |
| STO-072 | 13 | storage/test_schema.py::test_ref_count_computed__STO_072 |
| STO-075 | 13 | storage/test_schema.py::test_text_compressed_and_placements_match__STO_075 |
| STO-140 | 15 | storage/test_originals.py::test_put_atomic_and_retry__STO_140 |
| STO-142 | 15 | storage/test_originals.py::test_secret_flag_and_listing__STO_142 |
| STO-143 | 15 | storage/test_originals.py::test_purge_originals__STO_143 |
| STO-150 | 14 | storage/test_epoch.py::test_epoch_starts_at_one_only_increases__STO_150 |
| STO-151 | 14 | storage/test_epoch.py::test_bump_epoch_in_same_transaction__STO_151 |
| STO-152 | 14 | storage/test_epoch.py::test_reader_sees_snapshot_epoch__STO_152 |
| STO-160 | 16 | storage/test_jobs.py::test_enqueue__STO_160 |
| STO-161 | 16 | storage/test_jobs.py::test_claim_order_and_limit__STO_161 |
| STO-162 | 16 | storage/test_jobs.py::test_checkpoint_fenced_and_idempotent__STO_162 |
| STO-163 | 18 | storage/test_slots.py::test_cpu_heavy_limit_across_corpora__STO_163 |
| STO-164 | 16 | storage/test_jobs.py::test_pause_cancel_resume__STO_164 |
| STO-165 | 16 | storage/test_jobs.py::test_preemption__STO_165 |
| STO-166 | 16 | storage/test_jobs.py::test_crash_recovery_requeue_and_loop_limit__STO_166 |
| STO-167 | 16 | storage/test_jobs.py::test_dead_letters_upsert_and_resolve__STO_167 |
| STO-168 | 16 | storage/test_jobs.py::test_run_report_and_retention__STO_168 |
| STO-190 | 17 | storage/test_lease.py::test_acquire_procedure__STO_190 |
| STO-191 | 19 | storage/test_worker.py::test_worker_loop_competes_yields_and_idles__STO_191 |
| STO-193 | 17 | storage/test_lease.py::test_three_process_race__STO_193 |
| STO-194 | 17 | storage/test_lease.py::test_status_heartbeat_age_and_no_worker__STO_194 |
| STO-195 | 17 | storage/test_lease.py::test_stalled_holder_writes_nothing_after_takeover__STO_195 |
| STO-196 | 17 | storage/test_lease.py::test_generation_never_repeats__STO_196 |
| STO-197 | 16 | storage/test_corpus_store.py::test_fence_is_checked_inside_the_write_transaction__STO_197 |
| STO-198 | 17 | storage/test_lease.py::test_lapsed_holder_renews_before_a_content_write__STO_198 |
| STO-199 | 9 | config/test_lapse_rule.py::test_write_breaking_the_rule_refused__STO_199 |
| STO-230 | 19 | storage/test_multiprocess.py::test_readers_not_blocked_by_holder__STO_230 |
| STO-231 | 19 | storage/test_worker.py::test_wal_checkpoint_after_each_job_at_idle_and_release__STO_231 |
| STO-233 | 19 | storage/test_multiprocess.py::test_concurrent_registry_and_job_writers__STO_233 |
| STO-234 | 11 | storage/test_paths.py::test_unsupported_folders_refused_or_warned__STO_234 |
| STO-235 | 20 | storage/test_maintenance.py::test_open_file_limit_raised__STO_235 |
| STO-250 | 12 | storage/test_migrate.py::test_foreign_file_refused_empty_initialized__STO_250 |
| STO-251 | 12 | storage/test_migrate.py::test_numbered_scripts_and_schema_migrations__STO_251 |
| STO-252 | 12 | storage/test_migrate.py::test_newer_database_readonly_or_refused__STO_252 |
| STO-253 | 12 | storage/test_migrate.py::test_migration_lock_space_backup_and_failure__STO_253 |
| STO-255 | 12 | storage/test_migrate.py::test_virtual_table_migration_declares_rebuild__STO_255 |
| STO-257 | 13 | storage/test_schema.py::test_each_migration_has_upgrade_test__STO_257 |
| STO-270 | 13 | storage/test_querylog.py::test_querylog_outside_corpus_no_fk__STO_270 |
| STO-271 | 13 | storage/test_querylog.py::test_buffered_write_retry_then_drop__STO_271 |
| STO-272 | 13 | storage/test_querylog.py::test_purge_vacuums_and_truncates__STO_272 |
| STO-279 | 20 | storage/test_maintenance.py::test_collect_tmp__STO_279 |
| STO-280 | 20 | storage/test_maintenance.py::test_check_data_home__STO_280 |
| STO-281 | 20 | storage/test_maintenance.py::test_check_corpus_quick_and_full__STO_281 |
| STO-286 | 20 | storage/test_maintenance.py::test_repair_invents_nothing__STO_286 |
| STO-287 | 5 | model/test_errors.py::test_storage_codes_match_spec_table__STO_287 |
| STO-288 | 12 | storage/test_sqlite.py::test_disk_full_rolls_back__STO_288 |
| STO-289 | 17 | storage/test_lease.py::test_lease_and_storage_logging__STO_289 |
| STO-300 | 20 | storage/test_copy.py::test_copy_consistent__STO_300 |
| STO-320 | 20 | storage/test_protocols.py::test_protocols_live_in_storage_with_contract_suites__STO_320 |
| TIR-280 | 27 | docs/test_policy.py::test_registered_names_avoid_published_method_names__TIR_280 |
| TIR-282 | 3 | tools/test_supply_chain.py::test_no_gpl_graph_package__TIR_282 |
| MOD-250 | 3 | tools/test_lock_checks.py::test_wheels_for_312_313_each_system__MOD_250 |
| MOD-251 | 3 | tools/test_supply_chain.py::test_no_inprocess_llama__MOD_251 |
| MOD-253 | 3 | tools/test_lock_checks.py::test_runtime_closure_permissive__MOD_253 |
| API-010 | 21 | api/test_toolspec.py::test_names_snake_case_and_enums__API_010 |
| API-011 | 21 | api/test_toolspec.py::test_input_schema_generated_from_table__API_011 |
| API-012 | 21 | api/test_validate.py::test_unknown_parameter__API_012 |
| API-013 | 21 | api/test_validate.py::test_invalid_parameter__API_013 |
| API-014 | 21 | api/test_validate.py::test_null_is_absent_and_server_defaults__API_014 |
| API-015 | 21 | api/test_validate.py::test_one_of_group__API_015 |
| API-016 | 21 | api/test_validate.py::test_default_length_limits__API_016 |
| API-017 | 21 | api/test_validate.py::test_validation_order__API_017 |
| API-018 | 21 | api/test_validate.py::test_owner_checked_parameters__API_018 |
| API-030 | 22 | api/test_envelope.py::test_success_is_one_compact_text_block__API_030 |
| API-031 | 22 | api/test_envelope.py::test_reserved_fields__API_031 |
| API-032 | 22 | api/test_envelope.py::test_failure_envelope__API_032 |
| API-033 | 22 | api/test_envelope.py::test_common_codes_available_to_every_tool__API_033 |
| API-034 | 22 | api/test_envelope.py::test_messages_plain_and_bounded__API_034 |
| API-035 | 23 | api/test_server.py::test_protocol_faults_are_jsonrpc_errors__API_035 |
| API-036 | 22 | api/test_envelope.py::test_notice_key_once_per_session_across_tools__API_036 |
| API-070 | 22 | api/test_cursor.py::test_cursor_bytes_and_round_trip__API_070 |
| API-111 | 23 | api/test_server.py::test_unknown_toolset_exits_2__API_111 |
| API-112 | 23 | api/test_server.py::test_toolset_filter__API_112 |
| API-180 | 23 | api/conformance/test_harness.py::test_schema_conformance__API_180 |
| API-181 | 23 | api/conformance/test_harness.py::test_result_conformance__API_181 |
| API-182 | 23 | api/conformance/test_harness.py::test_error_conformance__API_182 |
| PLG-032 | 26 | plugin/test_launcher.py::test_launcher_command_line__PLG_032 |
| PLG-033 | 26 | plugin/test_launcher.py::test_launcher_environment_directory__PLG_033 |
| PLG-200 | 24 | cli/test_parser.py::test_command_for_every_tool_and_no_other__PLG_200 |
| PLG-201 | 24 | cli/test_parser.py::test_cli_ignores_toolsets__PLG_201 |
| PLG-202 | 24 | cli/test_parser.py::test_flag_forms__PLG_202 |
| PLG-203 | 24 | cli/test_parser.py::test_absent_flag_not_sent__PLG_203 |
| PLG-204 | 24 | cli/test_parser.py::test_engine_checks_groups_cli_checks_syntax__PLG_204 |
| PLG-300 | 24 | cli/test_output.py::test_exit_codes__PLG_300 |
| PLG-310 | 24 | cli/test_output.py::test_output_modes__PLG_310 |
| PLG-311 | 24 | cli/test_output.py::test_error_and_notice_lines__PLG_311 |
| PLG-313 | 25 | cli/test_approval.py::test_no_yes_flag_and_dry_run_asks_nothing__PLG_313 |
| PLG-325 | 24 | cli/test_output.py::test_help_names_tool__PLG_325 |
| PLG-902 | 24 | cli/test_parity.py::test_parity__PLG_902 |
| PLG-905 | 25 | cli/test_approval.py::test_gated_at_pseudo_terminal_answer_y_runs__PLG_905 |
| PLG-906 | 24 | cli/test_output.py::test_output_and_exit_codes_part_a__PLG_906 |
| PLG-912 | 24 | cli/test_placement.py::test_conformance_parts_placed_by_milestone__PLG_912 |
| CFG-001 | 9 | config/test_resolver.py::test_most_specific_layer_wins__CFG_001 |
| CFG-002 | 8 | config/test_registry.py::test_allowed_layers__CFG_002 |
| CFG-007 | 9 | config/test_resolver.py::test_other_process_sees_change__CFG_007 |
| CFG-008 | 9 | config/test_userfile.py::test_write_notes_take_effect__CFG_008 |
| CFG-010 | 9 | config/test_resolver.py::test_merge_scalar_list_table_unset__CFG_010__CFG_011__CFG_012__CFG_013 |
| CFG-011 | 9 | config/test_resolver.py::test_merge_scalar_list_table_unset__CFG_010__CFG_011__CFG_012__CFG_013 |
| CFG-012 | 9 | config/test_resolver.py::test_merge_scalar_list_table_unset__CFG_010__CFG_011__CFG_012__CFG_013 |
| CFG-013 | 9 | config/test_resolver.py::test_merge_scalar_list_table_unset__CFG_010__CFG_011__CFG_012__CFG_013 |
| CFG-014 | 8 | config/test_registry.py::test_derived_default__CFG_014 |
| CFG-030 | 9 | config/test_userfile.py::test_file_read_never_executed__CFG_030 |
| CFG-031 | 9 | config/test_userfile.py::test_server_rewrites_only_on_write__CFG_031 |
| CFG-032 | 9 | config/test_userfile.py::test_no_credential_written__CFG_032 |
| CFG-040 | 8 | config/test_keys.py::test_key_quoting__CFG_040 |
| CFG-041 | 8 | config/test_keys.py::test_switch_names_round_trip__CFG_904__CFG_041 |
| CFG-042 | 8 | config/test_registry.py::test_value_types__CFG_042 |
| CFG-043 | 8 | config/test_registry.py::test_case_and_placeholders__CFG_043 |
| CFG-045 | 9 | config/test_userfile.py::test_write_locks_and_replaces_atomically__CFG_045 |
| CFG-046 | 9 | config/test_userfile.py::test_write_preserves_comments_order_unknown__CFG_046 |
| CFG-047 | 9 | config/test_userfile.py::test_unparseable_result_refused__CFG_047 |
| CFG-050 | 10 | config/test_process.py::test_variable_set_is_closed__CFG_050 |
| CFG-051 | 10 | config/test_process.py::test_precedence_and_empty_variables__CFG_051 |
| CFG-052 | 10 | config/test_process.py::test_offline_any_source_never_loosened__CFG_052 |
| CFG-053 | 10 | config/test_process.py::test_redirect_read_only_at_default_location__CFG_053 |
| CFG-055 | 10 | config/test_process.py::test_cli_settings__CFG_055 |
| CFG-057 | 10 | config/test_process.py::test_invalid_process_settings__CFG_057 |
| CFG-060 | 8 | config/test_registry.py::test_spec_02_keys_present_in_spec_12__CFG_060 |
| CFG-061 | 8 | config/test_registry.py::test_owner_table_decides__CFG_061 |
| CFG-100 | 8 | config/test_registry.py::test_registry_records_fields__CFG_100 |
| CFG-101 | 8 | config/test_registry.py::test_strict_types__CFG_101 |
| CFG-102 | 8 | config/test_registry.py::test_default_ranges__CFG_102 |
| CFG-103 | 8 | config/test_registry.py::test_cross_key_rule_on_effective_values__CFG_103 |
| CFG-104 | 8 | config/test_registry.py::test_placeholder_segments_checked__CFG_104 |
| CFG-110 | 9 | config/test_resolver.py::test_bad_key_falls_back_with_notice__CFG_110 |
| CFG-111 | 9 | config/test_userfile.py::test_unknown_keys_retained__CFG_111 |
| CFG-112 | 9 | config/test_resolver.py::test_unparseable_file__CFG_112 |
| CFG-113 | 10 | config/test_process.py::test_unparseable_default_config_without_override__CFG_113 |
| CFG-120 | 9 | config/test_userfile.py::test_every_writer_validates__CFG_120 |
| CFG-121 | 9 | config/test_userfile.py::test_write_error_codes__CFG_121 |
| CFG-350 | 9 | config/test_resolver.py::test_config_problem_never_fails_a_call__CFG_350 |
| CFG-351 | 9 | config/test_resolver.py::test_unreadable_file_is_unparseable__CFG_351 |
| CFG-353 | 9 | config/test_resolver.py::test_warm_resolution_one_stat__CFG_353 |
| CFG-354 | 9 | config/test_resolver.py::test_load_logging__CFG_354 |
| CFG-355 | 9 | config/test_resolver.py::test_cfg_notices_once_per_cause__CFG_355 |
| CFG-900 | 9 | config/test_resolver.py::test_default_and_user_layer_order__CFG_900 |
| CFG-901 | 9 | config/test_resolver.py::test_merge_rules__CFG_901 |
| CFG-903 | 10 | config/test_process.py::test_arguments_and_variables__CFG_903 |
| CFG-904 | 8 | config/test_keys.py::test_switch_names_round_trip__CFG_904__CFG_041 |
| CFG-905 | 8 | config/test_registry.py::test_registry_matches_spec_12__CFG_905 |
| CFG-906 | 8 | config/test_registry.py::test_validation_table__CFG_906 |
| CFG-911 | 9 | config/test_userfile.py::test_file_writes_conformance__CFG_911 |
| CFG-912 | 9 | config/test_resolver.py::test_broken_files_conformance__CFG_912 |
| CFG-919 | 9 | config/test_takes_effect.py::test_takes_effect_points__CFG_919 |
| SEC-300 | 3 | tools/test_lock_checks.py::test_lock_hashes_and_wheels_only__SEC_300 |
| SEC-301 | 3 | tools/test_supply_chain.py::test_licence_rules__SEC_301 |
| SEC-302 | 3 | tools/test_supply_chain.py::test_register_covers_direct_dependencies__SEC_302 |
| SEC-303 | 3 | tools/test_lock_checks.py::test_lock_respects_seven_day_cutoff__SEC_303 |
| SEC-304 | 3 | tools/test_supply_chain.py::test_advisory_audit__SEC_304 |
| SEC-305 | 3 | tools/test_supply_chain.py::test_runtime_never_installs_or_execs_fetched_code__SEC_305 |
| RDM-001 | 2 | tools/test_spec_check.py::test_spec_check_passes_on_repository__RDM_001 |
| RDM-002 | 2 | tools/test_spec_check.py::test_every_prefix_partitions_001_to_999__RDM_002 |
| RDM-003 | 2 | docs/test_roadmap_rules.py::test_parts_rows_listed_in_section_11_2__RDM_003 |
| RDM-004 | 2 | docs/test_roadmap_rules.py::test_roadmap_has_no_dates_or_effort__RDM_004 |
| RDM-005 | 2 | docs/test_roadmap_rules.py::test_m0_plan_head_repeats_user_can__RDM_005 |
| RDM-006 | 2 | tools/test_spec_check.py::test_spec_check_reports_each_problem_kind__RDM_006 |
| RDM-100 | 28 | test_completion.py::test_trace_check_m0_empty__RDM_100 |
| RDM-101 | 27 | test_milestone_scope.py::test_no_capability_of_a_later_milestone__RDM_101 |
| RDM-102 | 27 | support/test_harness_platforms.py::test_harness_runs_unskipped_on_this_system__RDM_102 |
| RDM-103 | 19 | storage/test_worker.py::test_crash_recovery_kill_mid_job__RDM_103__STO_166__MST_092 |
| RDM-104 | 4 | tools/test_ci_workflow.py::test_ci_runs_locked_install_and_supply_chain_gates__RDM_104 |
| RDM-105 | 2 | tools/test_trace_check.py::test_trace_check_finds_names_docstrings_markers__RDM_105 |
| RDM-200 | 2 | tools/test_spec_check.py::test_every_defined_id_is_placed__RDM_200 |
| RDM-201 | 2 | docs/test_roadmap_rules.py::test_user_can_and_exit_criteria_match_snapshot__RDM_201 |
| RDM-202 | 2 | docs/test_roadmap_rules.py::test_milestones_are_m0_to_m7__RDM_202 |
| RDM-203 | 2 | docs/test_roadmap_rules.py::test_m0_plan_maps_exactly_the_m0_ids__RDM_203 |
| RDM-210 | 2 | docs/test_roadmap_rules.py::test_m0_order_of_work__RDM_210 |
| RDM-220 | 2 | tools/test_doc_check.py::test_deferred_rows_open_and_closed__RDM_220 |
| RDM-221 | 2 | tools/test_doc_check.py::test_body_citation_missing_from_header_fails__RDM_221 |

## macOS audit items and spec 02 open point 10

| Item | Where | Test |
|---|---|---|
| T2 durability, `F_FULLFSYNC`, `checkpoint_fullfsync` | Tasks 7, 12, 15; measurement Task 28 (3 b) | `test_full_fsync_on_macos__STO_140`, `test_connection_settings_applied__STO_050` |
| T3 open-file limit | Task 20 (D-102) | `test_open_file_limit_raised__STO_235` |
| T4 finding `uv` from a minimal PATH | Task 26 | `test_launcher_finds_uv_on_minimal_path__PLG_032` |
| T5 spaces in paths | Global Constraints, `data_home` fixture | every process test |
| T6 runner size | Task 4 (logged; D-049) | CI log |
| Open point 10 (a) type and folder names, dataless files | Task 11; real Mac Task 28 (3 a) | `test_this_system_temp_is_known_local__STO_012`, `test_real_macos_cloud_folders__STO_012` |
| Open point 10 (b) `\\?\` paths | Task 7 | `test_extended_length_path__STO_014` |
| Open point 10 (c) sharing errors on `os.replace` | Task 7 | `test_replace_retries_sharing_errors__STO_140` |
| Open point 10 (d) lock behaviours | Tasks 7, 17 | the `__STO_193` tests |
| Open point 10 (e) `fsync` on macOS, directory fsync | Tasks 7, 15 | `test_full_fsync_on_macos__STO_140`, `test_put_atomic_and_retry__STO_140` |
| Open point 6 counter write | Task 7 | `test_counter_write_visible_atomically_probe__STO_111` |

## Completion checks (RDM-100 to RDM-105)

M0 is complete when all of these hold, on CI for Windows, macOS and Linux with Python 3.12 and 3.13:

1. **RDM-100:** `uv run python tools/trace_check.py --milestone M0` prints `untested: 0`, and `uv run pytest` passes.
2. **RDM-101:** `test_no_capability_of_a_later_milestone__RDM_101` passes with no extra installed.
3. **RDM-102:** the API conformance tests (API-180 to API-182), the parity test (PLG-902) and part A of PLG-905 and PLG-906 pass, unskipped, on all three systems.
4. **RDM-103:** `test_crash_recovery_kill_mid_job__RDM_103__STO_166__MST_092` passes on all three systems.
5. **RDM-104:** the CI `supply-chain` job passes; the install step uses `uv sync --locked` wheels-only; the licence scan, register check, lock checks and advisory audit each exit 0.
6. **RDM-105:** the trace check runs in CI for M0 without `--report-only` and exits 0.
7. The spec check reports no problem; the owner has the results of Task 28 Step 5 and has agreed to any spec change they need.
