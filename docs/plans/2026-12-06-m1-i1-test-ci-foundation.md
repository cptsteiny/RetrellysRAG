# M1 interim phase I1 Implementation Plan: Test and CI foundation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. In this repository the `implementer` agent carries one task, test first; the coordinator reviews, commits and keeps the kickoff current (`start-milestone` section 5).

| | |
|---|---|
| Status | Approved by the coordinator after plan review (`docs/plans/reviews/m1-i1-plan-review.md`); content agreed by the owner (D-111 to D-113); starts after P1's close (CH-012) |
| Milestone | M1 - Tier 1 end to end (spec 16 section 4), interim phase I1 of `docs/plans/2026-11-29-m1-phases.md` |
| Written | 2026-12-06 |
| Requirement IDs | 6: RDM-222 to RDM-227, the I1 rows of the phase map, section 4 |
| Phase exit | Section "Completion checks" below; the phase map's section 1 rules |
| Source | `docs/prompts/test-and-ci-audit-2026-12.md` and its four reports in `docs/plans/reports/` (`test-audit-storage-concurrency.md`, `test-audit-storage-data.md`, `test-audit-non-storage.md`, `public-readiness-audit.md`) |

**A user can** (M1, spec 16 section 4): install the plugin or CLI, create a corpus, ingest
folders and files of the base formats, search with hybrid retrieval at T1, open and verify
citations, subscribe to corpora, export, import, snapshot and restore, approve gated actions
at a terminal, read `status` and `doctor`, give feedback, and run a golden-query comparison
against the two baselines. I1 adds nothing a user sees; it makes the rest of M1 faster and
safer to build.

**Goal.** By I1's close the full suite runs on parallel workers in a few minutes on the
coordinator's machine instead of about 21 (both Python versions, serial), split into six
capability suites; the weak tests the audit found are fixed; the repository is public with
a clean history, a work-in-progress notice and a roadmap; CI runs the full matrix on every
code push at no cost; and the process documents say how each of these is used.

## Global constraints

| Constraint | Detail |
|---|---|
| Test first, for refactors too | A test that is merged, sped up or rewritten must still fail when its requirement is broken. For every changed test the task records, in its report, the planted fault (a one-line change to `src/`) that the new test fails on, run in a scratch worktree (`git worktree add --detach <dir> HEAD`), never with `git stash` |
| No requirement loses its test | The trace check of M0 and M1 P1 stays `untested: 0` after every task |
| Production code does not change for speed | Timings reach tests through the configuration keys and constructor arguments that exist today. A task that finds it needs a production hook stops and asks the coordinator |
| Owner steps | Every step marked **owner** in Tasks 4 and 5 is done with the owner present, after a plain statement of what it does |
| Shared tree | Never `git stash`, `git checkout -- <path>`, `git reset` or `git clean`, except the one `git reset --keep` of Task 4 step 13, which the owner permits at that step (CLAUDE.md rule 9). Never pipe a test run into `tail` without printing its exit status |
| Pushes | None until Task 4 publishes the repository, except Task 4 step 2's push of the original history to the private archive; after publication, at check-ins only (D-112) |
| Privacy | No personal names, email addresses or local user paths in committed files (CLAUDE.md rule 10; RDM-226 enforces it from Task 2). Tools that need the owner's name or address read it from git configuration at run time and never print it |
| In place | Living documents are edited in place, each change with a `CH-NNN` row in `docs/changes.md` (CLAUDE.md, "Writing documents") |

## Owner points

| Point | Answer |
|---|---|
| Go public now (D-111) | Yes (2026-12-06) |
| History | Rewrite into a new public repository; the private one stays as the archive (2026-12-06) |
| `fed.txt` and the Docling copies | Delete from the repository, keep a copy in an archive outside it (2026-12-06) |
| The interim phase | Yes, between P1's close and P2 (2026-12-06) |
| pytest-xdist | Yes, after the release-history review (D-113; 2026-12-06) |
| README | A work-in-progress notice and a roadmap outline (2026-12-06; RDM-227) |
| Author identity on rewritten commits | The GitHub account name only, with its noreply address, on every rewritten and future commit (2026-12-06) |
| Repository names | The private repository is renamed `RetrellysRAG-private-archive`; the public one is created as `RetrellysRAG`, so PLG-160's marketplace name stays plain (2026-12-06) |
| Archive location | A directory beside the repository, `../RetrellysRAG-archive/`, not tracked by git (2026-12-06) |
| NOTICE's patent paragraph | May be published as it stands (2026-12-06) |
| `git-filter-repo` | Approved: run once through `uvx`, pinned to a stated version, a few MB in uv's cache (2026-12-06) |
| Still done with the owner present | Task 4's review of `.claude/settings.json`, the archive push, the repository rename and creation, the push, making the repository public, and the reset of step 13: each is confirmed at its step (D-111) |

## Choices this plan makes

1. **Suites by directory, plus one marker.** One table in `tests/conftest.py` maps each test
   directory to its suite. Inside `tests/storage` the `process` marker splits
   `storage-process` from `storage-core`. A collection hook assigns each item its suite, so
   `--suite` is a filter and a new directory fails collection until the table names it
   (RDM-222). A reviewer's probe directories `tests/_review_*` are outside the table: a
   plain run never collects them, and the reviewer runs its probes by naming that path. The
   mechanism is chosen after checking that pytest still runs a path named on the command
   line when an ignore rule matches it (CH-014).
2. **The serial pass is a selection.** `serial` cuts across suites. `uv run pytest` leaves
   `serial` tests out; `uv run pytest --serial` selects only them. `--serial` forces an
   in-process run: a `tryfirst` `pytest_cmdline_main` hook in `tests/conftest.py` sets
   `numprocesses = 0` and `dist = "no"` before xdist reads them, and a test checks that the
   serial tests then run in the main process (`worker_id == "master"`). A pass whose
   selection leaves no test exits 0, so both passes can pass for every suite. `-n 0` is the
   debugging route; `-p no:xdist` is not supported while `addopts` holds `-n` (RDM-223).
   `--suite`, `--serial` and `--run-manual` are registered by `tests/suite_options.py`, which
   `addopts` loads with `-p` (and `pythonpath` makes importable), so pytest knows them before
   it parses the command line; otherwise `--suite docs` takes `docs` for the root's `docs/`
   directory (CH-026).
3. **Work stealing, at most 8 workers.** `-n auto --dist worksteal` in `addopts`; a
   `pytest_xdist_auto_num_workers` hook (marked `optionalhook=True`) returns
   `min(logical cores, 8)` `[CAL]`, so a 4-vCPU runner with 2 physical cores gets 4 workers;
   `-n logical` gets every logical core, and `PYTEST_XDIST_AUTO_NUM_WORKERS` wins when it is
   set, `0` (in process) included (CH-026). The
   audits suggested `--dist loadgroup` with a group for the lapse-bound tests; work stealing
   is chosen because a few long tests dominate the wall time. The risk is contention on 4
   vCPU runners: Task 8 runs the lease files at `-n 16` on the coordinator's machine as a
   contention test, and Task 16's three matrix runs are the gate. If lease tests flake there,
   the fallback is `loadgroup` for those files, recorded as a deviation.
4. **Test timings are whole seconds.** `data.worker.heartbeat_s`, `lapse_s` and
   `election_poll_s` are integer keys (spec 12), and CFG-103 needs the lapse to be at least
   three heartbeats, so the test values are heartbeat 1 s, lapse 3 s, election poll 1 s;
   the worker's `idle_exit_s` argument takes 0.5 s `[CAL]`. `tests/support/timing.py` holds
   these values, the fixture that writes them into a test's configuration, and named invalid
   values for the validation tests of CFG-103. The speed comes from parallel runs, tick
   counts and merged tests, not from shorter lapses. Float timing keys would be a spec 12 and
   decision change, brought to the owner only if Task 6's and Task 8's measurements show
   lapse waits still dominate.
5. **Negative checks count ticks, not seconds.** "X does not happen" waits until the worker
   or heartbeat has run N more ticks (a counter the test can read), then asserts. No fixed
   `sleep` is an assertion's only evidence.
6. **One template database per worker, with its own identity on each copy.** A
   session-scoped fixture migrates a registry and a corpus database once per worker.
   Per-test fixtures copy the files, then write the copy's identity rows (`corpus_uid`,
   `corpus_id`, `created_at`) and a registry row with the copy's own path, so two corpora of
   one test never share an identity. Tests of the migration runner keep migrating from
   scratch.
7. **The RDM-102 skip guard is a report hook.** `pytest_runtest_logreport` records every
   skipped report of a test under `tests/cli`, `tests/api/conformance` or `tests/support`
   (it runs on the xdist controller too); `pytest_sessionfinish` sets a failing exit status
   and names each. This sees marker skips, `pytest.skip()` in a test body, `importorskip`
   and skips raised by fixtures or by a harness directory's `conftest.py`; the recording hooks
   sit on a plugin object registered in `pytest_configure`, because a conftest's own hooks
   are filtered by path (CH-026). It replaces the nested pytest run that
   `test_harness_platforms.py` held; that file lives in `tests/support`, so the harness suite
   `interfaces` holds it (RDM-222, CH-026). No `manual` test may live under those paths.
8. **Budget on the call phase.** `junit_duration_report = "call"` in
   `[tool.pytest.ini_options]`. A hook appends each test's suite and markers to
   `item.user_properties`, which the JUnit file carries as properties.
9. **Two workflows.** `ci.yml` (code: the full matrix) uses `paths-ignore`; `docs.yml`
   (documents only: one Linux job) uses `paths`. A push touching both runs both. No new
   third-party action; `setup-uv`'s own cache with `cache-dependency-glob: uv.lock`.
10. **The history rewrite runs in a fresh clone, after the original is archived.** The
    private repository receives every local commit first, and a local backup branch keeps
    them. Commit hashes cited under `docs/` are remapped in one commit on the new history.
    The new repository is created private, configured, pushed, checked, and only then made
    public.

## New dependencies

| Package | Licence | Group | Register | Review |
|---|---|---|---|---|
| `pytest-xdist` | MIT | dev | `supply-chain/register.toml` entry, every field filled (Task 6) | Task 3 (SEC-302) |
| `execnet` (required by pytest-xdist) | MIT | dev (transitive) | An entry with every field filled, as D-113 requires, although `register_check.py` checks only direct dependencies | Task 3 |

`git-filter-repo` is a tool, not a dependency: it runs once through `uvx`, pinned, in
Task 4, asked first (phase map section 7), and nothing of it enters the lock.

## File structure

| Path | Task | What |
|---|---|---|
| `../RetrellysRAG-archive/` (outside the repository) | 1 | Copies of the removed files |
| `docs/research/benchmarks/` | 1 | `fed.txt`, `docdoc.py`, `b_base.py` and scratch logs with harness paths removed; `README.md` names the sources |
| `docs/plans/reviews/m1-p1-r11-originals-purge.md`, `docs/plans/reports/public-readiness-audit.md` | 1 | Checked for personal data (corrected in CH-012); any other finding corrected |
| `tests/docs/test_publishable.py` | 2 | RDM-226, RDM-227 |
| `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `README.md` | 2 | Community files; README notice, roadmap and install sections |
| `docs/research/supply-chain/2026-12-xdist-release-history.md` | 3 | SEC-302 review |
| `docs/plans/reports/m1-i1-publication.md` | 4 | The rewrite's evidence (no personal strings) |
| `pyproject.toml`, `uv.lock`, `supply-chain/register.toml` | 6, 7 | Dependency (6); `addopts`, markers, `junit_duration_report` (7) |
| `docs/plans/reports/i1-parallel-baseline.md` | 6, 7, 11, 16 | Serial and parallel measurements |
| `tests/suite_options.py` (new), `tests/conftest.py` | 7 | The `--suite`, `--serial` and `--run-manual` options, loaded by `-p` (CH-026); suite table, serial selection, worker cap, skip and process guards, JUnit properties |
| `tools/test_budget.py`, `tests/tools/test_test_budget.py`, `tests/tools/test_test_suites.py` | 7 | RDM-222 to RDM-224 |
| `tests/support/test_harness_platforms.py` (moved from `tests/`, CH-026), `tests/support/planted.py` (new) | 7 | Nested run replaced by the guard's planted-file tests; planted projects |
| `.github/workflows/ci.yml` | 7 (minimum), 14 | Task 7: the serial pass, probes at `-n 0`; Task 14: RDM-225 in full |
| `tests/support/timing.py`, `tests/support/lease_kit.py`, `tests/tools/test_timing_scan.py` | 8 (the coordinator empties its `PENDING` set after wave 6) | Test timings; lease helper kit; the RDM-224 (1) scan |
| Lease test files | 8 | `test_lease.py`, `test_lease_os_lock_retry.py`, `test_lease_released_at.py`, `test_lease_lost_mutex.py`, `test_lease_start_checks.py` |
| `tests/support/db_fixtures.py`, `store_fixtures.py`, `maint_fixtures.py`, `schema_fixtures.py`, `tests/storage/conftest.py` (new), and the storage data files | 11 | Template database; the audit's storage-data items except Task 12's files |
| Worker test files | 9 | `test_worker.py`, `test_worker_relocation.py`, `test_epoch_guard_m1.py`, `test_busy_cap.py`, `test_jobs.py`, `test_multiprocess.py` |
| Crash and maintenance test files | 10 | `test_reopen_after_crash.py`, `test_purge_superseded_holder.py`, `test_copy.py`, `test_maintenance.py`, `test_querylog_no_wait.py`, `test_db_readonly.py` |
| `test_vecfile.py`, `test_rebuild.py`, `test_slots.py` | 12 | Process and heavy-data storage files |
| Everything under `tests/` outside `tests/storage`, except Task 7's files, `tests/tools/test_timing_scan.py` and `tests/support/` (other than `test_keys.py` and `spec_tables.py`) | 13 | The audit's non-storage items |
| `.github/workflows/docs.yml` (new), `tests/tools/test_ci_workflow.py` | 14 | RDM-225 |
| `CLAUDE.md`, `.claude/rules/testing.md`, `.claude/agents/*.md`, `docs/prompts/agent-*.md`, `.claude/skills/*/SKILL.md`, `WORKFLOW.md`, `docs/README.md`, decision-log working agreements | 15 | Process documents (D-112) |

## Error boundaries

I1 adds no product code, so no product error boundary changes.

| Tool or hook | Condition | Result |
|---|---|---|
| `tools/test_budget.py` | An unmarked test over the per-test budget, or the parallel run's wall time over `--total-limit` | Exit 1, each offender named |
| `tools/test_budget.py` | A JUnit file missing or unreadable | Exit 2, with the reason |
| `tools/test_budget.py` | Within budget | Exit 0, totals printed |
| Collection hook | A test file under a directory the suite table does not name | Collection error naming the file |
| Report hook | A skip under the RDM-102 paths | Session fails, naming each test |
| Process helpers | A storage test starts a process or worker loop without the `process` marker | The helper raises, naming the test |

## Carry-forward

P1's close runs first and writes P1's lessons. Before wave 1 the coordinator reads every
`docs/plans/m*-lessons.md` file and edits this plan in place for any item that belongs here.

| Lesson | Where it applies here |
|---|---|
| A test written after the code passed with the requirement broken (M0) | Global constraint "test first, for refactors too" |
| Windows launcher processes, `NtCreateFile` and the first open after a kill (testing rules, "Three systems") | Tasks 8 to 12 keep the tree-wide stop helpers; Task 16 runs the matrix three times |
| A spec edit can break mapping tests for everyone (testing rules, "Shared tree") | Task 15: a spec edit runs the `docs`, `config` and `pipeline` suites locally, since tests there parse spec tables |
| Long phases needed several compactions (P1) | Four check-ins, about two waves apart |

## Execution order and waves

At most four tasks in flight. A task starts when the tasks and reviews its row names are
done.

| Wave | Tasks | Depends on | Notes |
|---|---|---|---|
| 1 | 1 (clean tree), 2 (publishable guard, community files, README), 3 (xdist review) | P1 closed; owner points of Task 1 | Disjoint files |
| 2 | 4 (history rewrite and publication), 5 (repository settings, inside Task 4's order) | 1, 2, U1 | Coordinator with the owner; commit freeze from Task 4 step 4 to step 13 |
| — | **Check-in C1** | | The repository is public; CI runs on its free runners |
| 3 | 6 (add pytest-xdist, measure) | 3, C1 | Baseline before any test change; about 35 minutes of runs |
| 4 | 7 (suites, parallel default, serial pass, budget tool, minimum `ci.yml` change) | 6 | |
| — | **Check-in C2** | U2 reviewed | The suite runs in parallel; suites selectable; CI runs the serial pass |
| 5 | 8 (timings, scan, lease files), 11 (template database, storage data) | 7, U2 | Disjoint files; Task 8's measurement runs start after Task 11's commit |
| 6 | 9 (worker files), 10 (crash and maintenance files), 12 (vecfile, rebuild, slots), 13 (non-storage) | 8, U3a; 12 and 13 also 11, U4a | Four tasks, disjoint files |
| — | **Check-in C3** | U3b, U4b reviewed | Speed and value work done |
| 7 | 14 (CI workflows), 15 (process documents) | C3 | |
| 8 | 16 (phase completion) | 14, 15, U5 | |
| — | **Check-in C4** | | I1 closes with `close-phase` in a new session |

## Check-ins

| Check-in | After | State at the check-in |
|---|---|---|
| C1 | Wave 2 | The public repository holds the rewritten history; the working tree tracks it; the settings read back as set; the first CI run is recorded in the kickoff |
| C2 | Wave 4 and U2 | `uv run pytest` runs in parallel; `--suite` and `--serial` work; CI runs the serial pass; baseline and new timings recorded |
| C3 | Wave 6, U3b and U4b | Every audited file worked through; the coordinator's commit has emptied the timing scan's `PENDING` set; the budget tool's report on the coordinator's machine filed |
| C4 | Wave 8 | Completion checks done; the kickoff points to I1's close |

At each check-in no agent is running, every review is audited, everything is committed and
pushed (from C1 on), and the kickoff's "Resume here" line is current (`start-milestone`
section 5, step 6).

## Suggested model and effort per task

Suggestions; the coordinator decides at dispatch (CLAUDE.md, sub-agents).

| Task | Agent | Model, effort | Why |
|---|---|---|---|
| 1 | implementer | Sonnet, medium | Mechanical, with care for references |
| 2 | implementer | Sonnet, high | A guard that must fail on planted files; public-facing text |
| 3 | researcher | Sonnet, medium | Web review of two packages |
| 4 | coordinator | Opus, high | Irreversible outward steps; verification |
| 5 | owner, with the coordinator | — | Repository settings are the owner's |
| 6 | implementer | Sonnet, medium | Dependency add and measurement |
| 7 | implementer | Opus, high | pytest and xdist hooks; a partition that must be exact |
| 8 | implementer | Opus, high | Lease and process timing; the base for 9, 10, 12, 13 |
| 9 | implementer | Opus, high | Worker-loop timing and busy rules |
| 10 | implementer | Opus, high | Crash and purge tests; STO-001 |
| 11 | implementer | Sonnet, high | Fixture work and contained value fixes |
| 12 | implementer | Opus, high | Process tests in vector files and rebuilds |
| 13 | implementer | Sonnet, high | Contained value and cost fixes |
| 14 | implementer | Sonnet, high | Workflow files and their test |
| 15 | implementer | Sonnet, high | Documents, in place |
| 16 | coordinator | Opus, medium | Checks and records |

## Review units

| Unit | Tasks | Reviewer, model | Focus | Before |
|---|---|---|---|---|
| U1 Publication readiness | 1, 2 | code-reviewer, Opus high | RDM-226 fails on each planted kind (each path form, dashed paths included, email, size, removed file); RDM-227 fails on each planted README and community-file fault; nothing private left in the tree; the notice, roadmap and community text accurate about the project's state | Task 4 |
| Rewrite check | 4 (steps 5 to 7) | code-reviewer, Opus high | The clone and its evidence: identities, the blob and message scan, tree equality, removed paths, the remap list. Writes to `docs/plans/reviews/m1-i1-rewrite-check.md` in the clone | Task 4 step 9 |
| U2 Suites and parallel run | 6, 7 | code-reviewer, Opus high | The suite partition is exact; parallel plus serial runs run each test once; `--serial` runs in-process; the worker cap; the skip guard fails on each planted kind of skip, in parallel and serial runs; the budget tool's exit codes and call-phase times; the minimum `ci.yml` change keeps `-m "not manual"` | Wave 5 |
| U3a Timings and lease kit | 8 | code-reviewer, Opus high | The timing fixture and scan; the lease kit; each changed lease test fails on its planted fault; the `-n 16` contention run | Wave 6 |
| U4a Template database | 11 | code-reviewer, Sonnet high | Copies cannot share state or identity; the planted fault (identity not rewritten) fails; storage-data value fixes | Wave 6 |
| U3b Process tests | 9, 10, 12 | code-reviewer, Opus high | Each merged or sped-up test fails on its planted fault (the reviewer re-runs at least one per file); no fixed sleep as the only evidence; the storage-process suite passes 5 times in a row in parallel; STO-001's new test | Wave 7 |
| U4b Non-storage tests | 13 | code-reviewer, Sonnet high | Weak tests fixed, each with its planted fault; parse caching cannot hide a file a test writes within the session; at least one real launch kept per entry point | Wave 7 |
| U5 CI and process | 14, 15 | code-reviewer, Opus high | RDM-225 clause by clause, workflow security (permissions, pinning, no `pull_request_target`); the documents agree with D-112 and each other; in-place rule followed | Task 16 |

Task 3 is checked by the coordinator; Task 5 by reading each setting back.

## Tasks

### Task 1: Clean the tree for publication

The owner points are settled (section "Owner points").

**Files:** `docs/research/benchmarks/` (`fed.txt`, `docdoc.py`, `b_base.py` and scratch
logs removed; `README.md`); the two records named in "File structure"; `docs/research/*.md`
(read); `docs/changes.md`.

- [ ] Step 1: Copy the three files to `../RetrellysRAG-archive/research-benchmarks/`
  (created if missing; never added to git). Confirm the copies by size and SHA-256.
- [ ] Step 2: `git rm` the three files. In `docs/research/benchmarks/README.md` list each with
  its source (Shokouhi and Si, *Federated Search*, Foundations and Trends in Information
  Retrieval 5(1), 2011, DOI 10.1561/1500000010; Docling, MIT, with the upstream repository
  and the version read from the copy's header) and say it is kept outside the repository.
  Check that no benchmark log or script needs them except to re-run a benchmark; say so.
- [ ] Step 3: Remove scratch logs in `docs/research/benchmarks/` that hold harness session
  paths or are empty (for example `run.log`, `pip1.err`, `bench_us1m.log`), after checking
  that no document cites them; list each in the report.
- [ ] Step 4: Scan the tree for personal data with the patterns of Task 2 (local user paths
  in every form, dashed paths included, and email addresses) and for the owner's name,
  address and username read from git configuration at run time (never written to a file or
  printed). Correct any finding; records are corrected as errors. The two records corrected
  in CH-012 are checked again.
- [ ] Step 5: Skim `docs/research/*.md` for long verbatim quotations of third-party text (more
  than a short passage with its source); shorten any found to a quotation with its source,
  listing each in the report.
- [ ] Step 6: Add a `CH-NNN` row. Run `uv run pytest -q tests/docs tests/tools` and the spec
  check. Commit.

**Done when:** the removed files are gone from the tree and present in the archive, and the
scan finds nothing.

### Task 2: Publishable-tree guard, community files and README (RDM-226, RDM-227)

**Files:** `tests/docs/test_publishable.py` (new); `SECURITY.md`, `CONTRIBUTING.md`,
`CODE_OF_CONDUCT.md` (new); `README.md`.

- [ ] Step 1 (tests first), in `tests/docs/test_publishable.py`. The scanner is a function in
  the test module. Its allow-lists live beside it, each entry with a comment saying why;
  each allowed third-party address names its file.
  - `test_tracked_files_are_publishable__RDM_226`: the scanner over `git ls-files` finds
    nothing.
  - `test_publishable_scan_finds_planted_files__RDM_226`: in a temporary git repository,
    one planted file per kind is reported: `/Users/<name>/`, `/home/<name>/`,
    `C:\Users\<name>\`, the dashed forms `-Users-<name>-` and `--Users-<name>-`, a personal
    address, a 2 MB file, and each removed path of D-111; an allowed placeholder, a noreply
    address and an `example.com` address are not.
  - `test_community_files_and_readme__RDM_227`: the three files exist; `SECURITY.md` links
    to `/security/advisories/new` of the repository; the README's first paragraph after the
    title contains "Work in progress" and says there is no release yet; the README's
    "Roadmap" table has one row per milestone of spec 16 sections 3 to 10, in order, with
    the ID and name as in the heading, a non-empty summary, and the status rule of RDM-227
    (read from spec 16 by the test). The notice check sits behind one named constant,
    `README_NOTICE_REQUIRED = True`; P7's SEC-306 task sets it to `False` when it replaces
    the notice (phase map section 3, P7).
  - `test_readme_and_community_checks_find_planted_faults__RDM_227`: planted copies (a
    missing file, a `SECURITY.md` without the link, the notice moved below the roadmap, a
    missing, extra or reordered milestone row, a wrong status) each fail.
- [ ] Step 2: Show each test red first (on the current tree or a planted copy). The green
  run of `test_tracked_files_are_publishable__RDM_226` comes after Task 1's commit, which
  removes the files it would find; the coordinator adds the `docs/changes.md` row for the
  README and community files.
- [ ] Step 3: `SECURITY.md`: supported versions (none released yet); report privately
  through the repository's private advisory form (link); what to include; a response
  expectation of 14 days `[CAL]`. `CONTRIBUTING.md`: the project is built spec-first by its
  owner with AI agents; issues and discussion are welcome; code contributions are not
  accepted before the first release; how the documentation is organised (`docs/README.md`);
  the licence (Apache-2.0, inbound equals outbound). `CODE_OF_CONDUCT.md`: Contributor
  Covenant 2.1 with its attribution (CC BY 4.0), reports through GitHub's reporting tools,
  not a personal address.
- [ ] Step 4: `README.md`, in this layout, which the test parses:
  1. the title line;
  2. a first paragraph starting "**Work in progress.**": under active development, no
     release yet, not yet usable; interfaces and data formats may change; links to the
     roadmap section and `WORKFLOW.md`;
  3. the existing introduction, shortened if needed;
  4. `## Roadmap`: one paragraph on how the work is organised (specs, then plans, then
     test-first code; milestones M0 to M7 of spec 16), then a table
     `| Milestone | Name | What a user can do | Status |` with one row per milestone, the
     summary shortened from spec 16's "A user can" sentence; then one paragraph naming M1's
     phases (P1, I1, P2 to P7) and the current one;
  5. `## Install`: no release yet; the planned route (PyPI `retrellysrag`, the plugin
     marketplace; D-047).
- [ ] Step 5: Run the docs suite and ruff. Commit.

**Done when:** the four tests pass on the tree and the planted faults fail.

### Task 3: Release-history review of pytest-xdist and execnet (SEC-302)

**Files:** `docs/research/supply-chain/2026-12-xdist-release-history.md` (new).

- [ ] Step 1: Web only, 30 minutes. For each package: the newest version released before
  the lock's `exclude-newer` date (`pyproject.toml`, `[tool.uv]`), its licence on PyPI, the
  maintainers, the publishing route (Trusted Publishing, attestations), yanked releases,
  known advisories, whether it runs code at install, the wheel size, its own dependencies,
  and, for xdist, how `-n 0` with `--dist worksteal` behaves in that version (in-process or
  not). Follow the format of `docs/research/supply-chain/2026-11-register-release-history.md`.
- [ ] Step 2: End with the register fields for each package. No install, no download.

### Task 4: History rewrite and publication (D-111)

Coordinator with the owner. The rewrite runs in a scratch directory outside the working
tree. **Commit freeze:** from step 1 to step 13 nothing is committed in the working tree;
answers and evidence go to `<scratch>/evidence.md`, written without any personal string.

- [ ] Step 1 (**owner**): review `.claude/settings.json` together for anything private;
  record the pinned `git-filter-repo` version in the evidence (the run is approved).
- [ ] Step 2 (**owner's go-ahead**): the clone point is the current `main`, the commit after
  U1's audit and the kickoff update; record its hash. Archive it: `git branch private-main
  main`; push `main` to the private repository (its CI is blocked by billing, harmless);
  check `git rev-list --count origin/main..private-main` is 0.
- [ ] Step 3: in the working tree, `git remote rename origin archive`; confirm with
  `git remote -v`. From here, nothing is pushed from the working tree until step 13.
- [ ] Step 4: `git clone --no-local <working tree> <scratch>/rewrite` at the clone point; in
  the clone set local
  `user.name` and `user.email` to the account name and its noreply address.
- [ ] Step 5: write, in the scratch directory only, a mailmap (current author and committer
  to the account name and its noreply address) and a replace-text file covering the owner's email address, full
  name and username in every form (`/Users/<u>/`, `-Users-<u>-`, `--Users-<u>-`, bare),
  each read from git configuration and the system at run time. Run
  `uvx git-filter-repo==<version> --invert-paths --path docs/research/benchmarks/fed.txt --path docs/research/benchmarks/docdoc.py --path docs/research/benchmarks/b_base.py --mailmap <file> --replace-text <file>`.
  Keep `.git/filter-repo/commit-map`. filter-repo also rewrites abbreviated hashes in commit
  messages; leave those alone.
- [ ] Step 6: remap cited hashes. A script in the scratch directory finds every 7- to
  40-character hexadecimal token in tracked files under `docs/` at the new tip that is a
  unique prefix of an old commit hash, and replaces it with the new hash's prefix of the
  same length, lengthened until `git rev-parse --disambiguate` finds one object in the new
  repository. Files outside `docs/` are not touched (`tests/tools/test_doc_check.py` holds a
  hash as fixture data). It prints every change. Commit in the clone (with the clone's
  identity): "Commit hashes remapped to the public history (CH-NNN)", with the `CH-NNN`
  row. Check: every token that resolved before resolves now; the count matches the audit's
  97 tokens or the difference is explained.
- [ ] Step 7: verify, with each command's output summarised in the evidence:
  - `git log --all -- <each removed path>` prints nothing;
  - `git log --all --format='%an|%ae|%cn|%ce' | sort -u` shows only the account name and its noreply address;
  - every blob (`git rev-list --objects --all`, `git cat-file`) and every commit message
    holds none of the owner's strings (read at run time) and passes Task 2's scanner;
  - the tree of the clone's tip before the remap commit equals the working tree's
    clone-point tree (Task 1 already removed the files);
  - the commit count equals the original's plus one (the remap commit), checked before the
    evidence commit; the final count is the original's plus three (remap, evidence, rewrite
    check);
  - `uv run pytest -q tests/docs tests/tools` passes in the clone.
  Copy the evidence into `docs/plans/reports/m1-i1-publication.md` in the clone and commit it.
- [ ] Step 8: the rewrite check (review units). A `code-reviewer` (Opus, high) checks the
  clone and the evidence and writes `docs/plans/reviews/m1-i1-rewrite-check.md` in the
  clone; the coordinator audits it there and commits. Re-run step 7's identity and blob
  checks on the final tip.
- [ ] Step 9 (**owner**): rename the private repository (recommended
  `RetrellysRAG-private-archive`); `git remote set-url archive <its new URL>` in the working
  tree; create the new repository **private** under the chosen name, empty (no README or
  licence generated). The coordinator may run the `gh` commands with the owner's go-ahead.
- [ ] Step 10: Task 5's settings on the new repository, read back.
- [ ] Step 11 (**owner's go-ahead**): push the clone's `main` to the new repository. Clone it
  back into a second scratch directory and re-run step 7's identity and blob checks there.
- [ ] Step 12 (**owner's go-ahead**): make the new repository public; turn on, at once, any
  Task 5 setting the account offers only for public repositories, and read it back. Start
  the first CI run with `gh workflow run ci.yml` (making a repository public starts none) and
  watch it;
  record each job's result and time (to the kickoff after step 13). Failures are triaged
  like review findings.
- [ ] Step 13 (**owner's permission for the reset, rule 9**): switch the working tree. Check
  `git status --porcelain` is empty and `git rev-list --count <clone point>..main` is 0.
  `git remote add public <URL>`; `git fetch public`; `git reset --keep public/main` (refuses
  to drop local changes). Check that the tree of `private-main` equals the tree of the public
  commit before the remap commit. Set local `user.name` to the account name and `user.email` to its noreply address. `git branch --set-upstream-to=public/main
  main`, so pushes at check-ins go to `public`. Keep `private-main` and the `archive`
  remote.
- [ ] Step 14: end the freeze. Update the kickoff (CI back; pushes at check-ins; the run
  times) and memory, commit, push at C1.

**Done when:** the public repository holds the rewritten history, the working tree tracks
it, and the first CI run is recorded.

### Task 5: Repository settings (owner)

- [ ] On the new repository, before the push (Task 4 step 10), the owner turns on (the
  coordinator gives the exact settings path or `gh api` call for each): private
  vulnerability reporting; secret scanning and push protection; Dependabot alerts (not
  version-update pull requests); a ruleset on `main` that blocks force-pushes and deletion;
  approval for workflow runs from outside contributors; the default `GITHUB_TOKEN`
  permission read-only; "require actions pinned to a full-length commit SHA" if the account
  offers it.
- [ ] The coordinator reads each setting back with `gh api` (GET) and records it. A setting
  the account offers only for public repositories is turned on in Task 4 step 12, right
  after the repository is made public.
- [ ] Items of the public-readiness audit not done in I1, with their disposition in the
  kickoff: issue and pull-request templates and `CODEOWNERS` declined until contributions
  open (CONTRIBUTING says so); Dependabot version updates declined (the lock is managed by
  hand under SEC-302).

### Task 6: Add pytest-xdist and measure the baseline (D-113)

**Files:** `pyproject.toml` (`[dependency-groups] dev`), `uv.lock`,
`supply-chain/register.toml`, `docs/plans/reports/i1-parallel-baseline.md` (new).

- [ ] Step 1: Add `pytest-xdist` to the dev group at the version Task 3 reviewed; `uv lock`;
  `uv sync`. Add both register entries. Run the licence scan, register check and lock checks.
- [ ] Step 2: Measure on the unchanged suite, Python 3.13, each run with `--junitxml`
  (about 35 minutes in all; tell the owner when it starts): serial once; `-n 4`, `-n 8` and
  `-n 12` three times each with `--dist worksteal`. Record wall time, failures and each test
  that failed only in parallel (with its error). Run a planted hanging test with `-n 2` and
  pytest-timeout's 120 s, and record that the run ends with a failure, not a stuck worker;
  set `--max-worker-restart` if needed. Fix nothing here; the failures are Task 7's input.
- [ ] Step 3: Commit (dependency and report together).

### Task 7: Suites, parallel default, serial pass and the budget tool (RDM-222 to RDM-224)

**Files:** `tests/conftest.py`, `pyproject.toml` (`[tool.pytest.ini_options]`),
`tools/test_budget.py` (new), `tests/tools/test_test_suites.py` (new),
`tests/tools/test_test_budget.py` (new), `tests/test_harness_platforms.py`,
`.github/workflows/ci.yml` (minimum change), and the `process` and `serial` marker lines on
existing tests across `tests/`.

- [ ] Step 1 (tests first). In `tests/tools/test_test_suites.py`, each nested run in a
  temporary project with an explicit `-n 0` or `-n 2`:
  - `test_every_test_is_in_exactly_one_suite__RDM_222` (marked `serial`: it collects the
    whole tree): every collected item of the real tree has one of the six suites.
  - `test_suite_option_selects_exactly_its_tests__RDM_222`: planted files per directory;
    each `--suite` and a repeated `--suite` select exactly their tests.
  - `test_unknown_directory_fails_collection__RDM_222`.
  - `test_review_probe_directory_is_not_collected__RDM_222`: a planted
    `tests/_review_x/test_p.py` is not collected by a plain run and runs when its path is
    named (CH-014).
  - `test_parallel_and_serial_runs_cover_every_test_once__RDM_223`: IDs of a `-n 2` run plus
    IDs of `--serial` equal a plain collection, no duplicates, `--suite` applying to both.
  - `test_serial_runs_in_process__RDM_223`: under `--serial` each test sees
    `worker_id == "master"` and no `PYTEST_XDIST_WORKER`; `-n 0` without `--serial` runs
    in-process with `serial` tests still left out.
  - `test_worker_count_is_capped__RDM_223`: for faked core counts 2, 4, 8 and 16 the hook
    returns 2, 4, 8 and 8; `PYTEST_XDIST_AUTO_NUM_WORKERS` is honoured.
  - `test_skip_guard_fails_on_each_kind_of_skip__RDM_102`: under each of the three RDM-102
    paths, a marker skip, `pytest.skip()` in a body and a skip raised by a fixture each fail
    the session, in a `-n 2` run and in a `--serial` run.
  - `test_junit_properties_carry_suite_and_markers__RDM_224`: a `-n 2 --junitxml` run of a
    planted project; the properties read back.
  In `tests/tools/test_test_budget.py`:
  - `test_budget_flags_unmarked_slow_tests__RDM_224`: planted JUnit files: an unmarked 3 s
    test fails; a `slow` 3 s test passes; the wall-time limit fails; no `--total-limit`
    makes no wall-time check; a missing or malformed file exits 2; two files (parallel and
    serial) are read together, the limit applying to the first only.
  - `test_budget_prints_suite_totals__RDM_224`: totals per suite and the ten slowest tests
    per suite.
  - `test_budget_counts_the_call_phase__RDM_224`: end to end, a planted test with a 3 s
    fixture and a fast body is not flagged; a 3 s body is.
- [ ] Step 2: Implement in `tests/conftest.py`: the suite table (choice 1); `--suite` and
  `--serial` (choice 2); the worker cap (choice 3); the skip guard (choice 7), whose
  planted-skip tests replace the nested run in `tests/test_harness_platforms.py` (the RDM-102
  test keeps its ID); the JUnit properties (choice 8). In `pyproject.toml`: `addopts` gains
  `-n auto --dist worksteal` (keeping its `-m` expression); markers `process` and `serial`;
  `junit_duration_report = "call"`.
- [ ] Step 3: Implement `tools/test_budget.py` (section "Error boundaries"), per-test budget
  2.0 s `[CAL]`.
- [ ] Step 4: Mark tests. `process`: every test under `tests/storage` that starts a process
  or runs a lease heartbeat or worker loop (the concurrency audit's list, completed with
  `grep` for the process helpers); make the process helpers raise when the requesting item
  lacks `process` (error boundaries), with a planted-file test. `serial`: the RDM-223 kinds:
  the pseudo-terminal tests of `cli/test_approval.py`, bounds under 1 s
  (`test_multiprocess.py` `max_ms <= 100`, `took < 0.5` in the data files), whole-tree tests
  (completion, trace, suites); and each test that failed only in parallel in Task 6 unless its
  fix is trivial and done here. Fix the known risks: the `threading.active_count()` equality
  in `test_notice` (a baseline taken in the test) and the environment-dependent assertion in
  `test_paths` (relative to the probe's result).
- [ ] Step 5: Minimum `ci.yml` change, so CI between C2 and C4 runs what the check-ins
  claim: the test step becomes `uv run pytest -m "not manual" --junitxml=junit.xml` then
  `uv run pytest -m "not manual" --serial --junitxml=junit-serial.xml`; the probe step
  `uv run pytest -m probe -s -q -n 0`. Update `tests/tools/test_ci_workflow.py` where it pins
  the old command.
- [ ] Step 6: Run `uv run pytest` and `uv run pytest --serial` three times each, and both on
  3.12 once; record times in the baseline report ("After Task 7"). Run the budget tool and
  record its list of over-budget tests (expected to fail now; Tasks 8 to 13 bring it to
  zero). Commit.

### Task 8: Test timings, the timing scan and the lease files

**Files:** `tests/support/timing.py`, `tests/support/lease_kit.py`,
`tests/tools/test_timing_scan.py` (new); the five lease files.

- [ ] Step 1: `tests/support/timing.py` (choice 4) and `tests/support/lease_kit.py` (the
  child-process and environment helpers now copied across the lease files, with tree-wide
  stop from `tests/support/procs.py`).
- [ ] Step 2 (test first): `test_timings_come_from_the_fixture__RDM_224` in
  `tests/tools/test_timing_scan.py`: an AST scan of `tests/` fails when a test sets
  `data.worker.heartbeat_s`, `lapse_s` or `election_poll_s`, or passes `idle_exit_s`, as a
  literal number outside `tests/support/timing.py`; a planted file of each form fails. A
  `PENDING` set in the test names the files not yet converted. No task edits it: the scan
  also has a function that reports the offenders of given files, and each of Tasks 9 to 13
  runs it on its own files and reports zero. The coordinator empties `PENDING` in one commit
  after wave 6, before C3; completion check 1 requires it empty. Validation tests use the
  named invalid values of `timing.py`.
- [ ] Step 3: Every non-KEEP item and cost item of the concurrency audit's sections for these
  files: fold the three near-duplicates of `test_lease_os_lock_retry.py` (:615, :670, :807);
  shorten the two 10-heartbeat waits; fold the "newer than lapse" test of
  `test_lease_released_at.py` (:344) into its takeover test; replace each fixed negative wait
  with a tick count (choice 5). Record the planted fault for every changed test.
- [ ] Step 4: Every test of these files uses the timing fixture and the kit. Run the five
  files ten times at `-n 8` and twice at `-n 16` (the contention run), and on 3.12 once;
  zero failures. Run the budget tool on them: no unmarked test over budget, `slow` only where
  the report justifies it. The lease files are not in `PENDING` from the start. These
  measurement runs start after Task 11's commit, so a helper change in progress cannot
  disturb them (the lease files use the database helpers Task 11 changes). Commit.

### Task 9: Worker files

**Files:** `test_worker.py`, `test_worker_relocation.py`, `test_epoch_guard_m1.py`,
`test_busy_cap.py`, `test_jobs.py`, `test_multiprocess.py`.

- [ ] As Task 8 steps 3 and 4: every non-KEEP item and cost item of the concurrency audit's
  sections for these files. Notable: `idle_exit_s=10` in `test_epoch_guard_m1.py` (:601,
  :1419) and the about 25 tests that run the worker loop there; the merge candidates of
  `test_worker.py` and `test_jobs.py`; the WEAK config-constant test at
  `test_busy_cap.py:385`; the two busy-budget tests of 18 and 19 s (count requeues, not
  seconds).

### Task 10: Crash and maintenance files

**Files:** `test_reopen_after_crash.py`, `test_purge_superseded_holder.py`, `test_copy.py`,
`test_maintenance.py`, `test_querylog_no_wait.py`, `test_db_readonly.py`.

- [ ] As Task 8 steps 3 and 4. Notable:
  - **STO-001** (`test_maintenance.py:336`): a test that deletes every derived file a corpus
    has (vector files, ANN files if any exist in M1, `tmp`, `cache`), runs the rebuild the
    spec names, and asserts the corpus answers the same keyword and vector lookups as before
    and the tables are unchanged. Planted fault: a rebuild that skips one derived kind.
  - The VANITY helper test at `test_reopen_after_crash.py:825` becomes a support self-test
    without a requirement ID, or is deleted.
  - The catalogue-literal test at `test_querylog_no_wait.py:459` and the sibling-rule test
    at `test_db_readonly.py:232`.
  - `test_copy.py`: events replace the sleeps used as synchronisation.

### Task 11: Template database and the storage data files

**Files:** `tests/support/db_fixtures.py`, `store_fixtures.py`, `maint_fixtures.py`,
`schema_fixtures.py`, `tests/storage/conftest.py` (new), and the storage data files of
`docs/plans/reports/test-audit-storage-data.md` except `test_vecfile.py`, `test_rebuild.py`
and `test_slots.py`.

- [ ] Step 1 (test first): the template (choice 6) behind `make_registry` (`store_fixtures.py`),
  `make_env` (`maint_fixtures.py`) and `open_db` (`schema_fixtures.py`). Tests: two copies
  are independent (a write in one is not seen in the other); the template is at the head
  migration; two corpora made in one test have distinct UIDs and ids; the registry row
  holds the copy's path. Planted fault: identity not rewritten; the test fails.
- [ ] Step 2: every non-KEEP item of the storage-data audit's sections for these files,
  including `test_documents.py:243`, `test_artifacts.py:656`, `test_embeddings.py:533`,
  `test_protocols.py:361`, the VANITY `test_usage.py:291`, `test_paths.py:282/382/451`,
  `test_corpus_store.py:185`, `test_schema.py:376`, the constant-against-constant tests in
  `test_paths`, the spy-only STO-234 tests, the two stand-in wiring tests in `test_notice`,
  the SEC-220 trio without a mode check, the three `write_with_read_txn_refused` tests (one
  parametrized test), and the parametrized cases that each build a corpus (one corpus per
  module where the cases only read). Planted fault per changed test.
- [ ] Step 3: measure the storage-core suite before and after; record in the baseline
  report. Commit.

### Task 12: Vector-file, rebuild and slot files

**Files:** `test_vecfile.py`, `test_rebuild.py`, `test_slots.py`.

- [ ] As Task 8 steps 3 and 4, with Task 11's template, for every non-KEEP and cost item of
  both storage audits' sections for these files. Notable: the six lease-process tests in
  `test_vecfile.py`; STO-122's 100,000 single-row inserts and STO-121's 750 table reads
  (cache the matrix per stage); the fixed sleeps of 2 and 3 s and the `idle_exit_s` of 1 to
  3 s in about seven `test_rebuild.py` tests; the duplicate holder-process tests of
  `test_slots.py`.

### Task 13: Tests outside storage

**Files:** everything under `tests/` outside `tests/storage`, except Task 7's files,
`tests/tools/test_timing_scan.py` and `tests/support/` (other than `test_keys.py` and
`spec_tables.py`).

- [ ] Every non-KEEP item and cost item of the non-storage audit's sections
  (`docs/plans/reports/test-audit-non-storage.md`), including:
  - process launches in `api/test_server.py`, `cli/test_approval.py`, `cli/test_output.py`
    reduced where the in-process `run_main` covers the same behaviour, keeping at least one
    real launch per entry point (PLG-902, RDM-102);
  - repository-wide parses (specs, plans, the test tree, `src`) cached at session scope in
    one helper; `licence_scan`, `lock_checks`, `register_check` and `scan_environment` each
    run once per session through a fixture;
  - the WEAK items `test_readme_names_plg_168`, `test_m0_order_of_work`,
    `test_milestones_are_m0_to_m7` (check the rule, not the current text, or delete where
    another test checks the rule), `test_repository_policy_lists_the_emscripten_package`,
    `test_entry_raises_the_open_file_limit`,
    `test_real_platform_defaults_are_used_when_not_passed`, `test_registry_factory_is_used`,
    `api/test_toolspec.py:25`, the CLI and PLG-912 items, the CFG-100, CFG-057, CFG-030,
    DAT-165, TIR-026, API-034, STO-140, STO-014, STO-111, PLG-032 and SEC-303 items, and the
    RDM-100 sorted-order test; `test_ip_notice_present__MST_140` stays (MST-140 is a
    requirement on the text), recorded with its reason;
  - `tests/support/test_keys.py` renamed so pytest does not collect it; the three copies of
    `M0_KEYS` become one;
  - the timing literals of `tests/config/test_lapse_rule.py`, `test_userfile.py`,
    `test_registry.py`, `test_takes_effect.py` and `tests/ingest/test_propagate.py` moved to
    the timing fixture or its named invalid values, checked with the scan's per-file
    function (the coordinator updates `PENDING` after wave 6);
  - ingest, tiers and corpus-layer tests use Task 11's template where they migrate a corpus.
  Planted fault per changed test. Commit.

### Task 14: CI workflows (RDM-225)

**Files:** `.github/workflows/ci.yml`, `.github/workflows/docs.yml` (new),
`tests/tools/test_ci_workflow.py`.

- [ ] Step 1 (test first): `test_ci_triggers_and_limits__RDM_225` reads both files and checks
  each clause: (1) `ci.yml` on push and pull request with `paths-ignore` for the documents
  of RDM-225, a matrix of three systems by two versions running lint, format, licence scan,
  `uv run pytest -m "not manual"`, `--serial`, the probes at `-n 0`, and the supply-chain
  and trace job; (2) `docs.yml` with `paths` for the same documents and one Linux job with
  lint, `--suite docs --suite config --suite pipeline`, spec check, `doc_check.py decisions`
  and the trace check; (3) a `concurrency` group per workflow, branch and event with `cancel-in-progress: true`; (4)
  `timeout-minutes` 30 `[CAL]` on every job; (5) `workflow_dispatch` on `ci.yml`; (6)
  `setup-uv` with `enable-cache: true` and `cache-dependency-glob: uv.lock`; (7)
  `permissions: contents: read` at the top, every `uses:` pinned by a 40-character SHA, no
  `pull_request_target`, checked for every file in `.github/workflows/`. Also the budget step on Linux 3.13 reading `junit.xml` and
  `junit-serial.xml` with `--total-limit 300`. Planted copies missing each clause fail.
  Extend the file's YAML-subset parser for `paths-ignore` lists and `concurrency`
  expressions, and the per-action `with:` allow-list (M0 carry-forward R-25) for
  `enable-cache` and `cache-dependency-glob`. Keep `test_supply_chain_strict.py` passing.
- [ ] Step 2: edit the workflows; actions stay pinned with the existing SHAs.
- [ ] Step 3: commit. The coordinator pushes at C4.

### Task 15: Process documents (D-112)

**Files:** as in "File structure"; one `CH-NNN` row per document group.

- [ ] `CLAUDE.md`: Commands table (one line per suite, the parallel full run, `--serial`,
  3.12; `-n 0` for debugging); rule 3 gains "a test that would pass with its requirement
  broken does not count"; rule 9: CI runs on every code push, pushes at check-ins, commits
  use the noreply address; "Where things are" drops `docs/reference/` (it does not exist).
- [ ] `.claude/rules/testing.md`: a section "Speed and parallel safety" (the timing fixture
  and scan, ticks for negative checks, `process` and `serial`, the 2 s budget, no
  process-wide state, the lease kit, the template database); "Three systems" says CI runs
  them on every code push; "Test first, and prove it" gains the planted-fault record for
  changed tests; "Shared tree": a spec edit runs the `docs`, `config` and `pipeline` suites.
- [ ] `implementer` agent and `docs/prompts/agent-implementer.md`: inner loop on the task's
  suites; before hand-back the full parallel run and `--serial` on 3.13, not 3.12; markers
  for new tests.
- [ ] `code-reviewer` agent and its brief: test value (name the planted fault each new or
  changed test fails on) and test cost (fixed sleeps, unmarked slow tests, process-wide
  state).
- [ ] `spec-writer` and `spec-reviewer` briefs: their read-only test command adds `config`
  and `pipeline` suites to `docs`.
- [ ] `start-milestone`: section 3, a plan names each task's suites; section 5, one parallel
  full run per wave, 3.12 and `--serial` at review units and check-ins, pushes at check-ins.
- [ ] `close-phase`: the completion checks include the hosted matrix green on the closing
  commit and the budget report (RDM-224) filed; lessons include the suite-time trend; the
  status step updates the README's roadmap (RDM-227).
- [ ] `plan-reviewer`: a must-fix row, "a task adding process or lease tests names its suite
  and uses the timing fixture".
- [ ] Decision-log working agreements: the paused-CI agreement replaced by D-112's practice
  (CI on every code push, pushes at check-ins).
- [ ] `WORKFLOW.md`: commands for suites; when CI runs; pushes at check-ins; I1 in the chart.
- [ ] `docs/README.md`: the conventions point to the suites where they mention test runs.
- [ ] Memory: the "no CI until go-ahead" entry removed (the rule is in `CLAUDE.md`).

### Task 16: Phase completion

- [ ] Run the completion checks below and record each result in the kickoff.
- [ ] Push at C4; run the full matrix by hand (`workflow_dispatch`) twice more, so it passes
  three times in a row; record each job's time in the baseline report.
- [ ] Record P1's check 7 as closed by these runs in the P1 plan's status line, the phase
  map and the kickoff (CH row).
- [ ] Update the kickoff for I1's close (`close-phase`, new session) and stop.

## Requirement map

| ID | Task | Test |
|---|---|---|
| RDM-222 | 7 | tools/test_test_suites.py::test_every_test_is_in_exactly_one_suite__RDM_222 |
| RDM-223 | 7 | tools/test_test_suites.py::test_parallel_and_serial_runs_cover_every_test_once__RDM_223 |
| RDM-224 | 7 | tools/test_test_budget.py::test_budget_flags_unmarked_slow_tests__RDM_224 |
| RDM-225 | 14 | tools/test_ci_workflow.py::test_ci_triggers_and_limits__RDM_225 |
| RDM-226 | 2 | docs/test_publishable.py::test_tracked_files_are_publishable__RDM_226 |
| RDM-227 | 2 | docs/test_publishable.py::test_community_files_and_readme__RDM_227 |

RDM-224 (1) is also tested by `tools/test_timing_scan.py::test_timings_come_from_the_fixture__RDM_224`
(Task 8), and (3) by the call-phase and properties tests of Task 7.

## Completion checks

I1 is complete when all of these hold:

1. `uv run python tools/trace_check.py --milestone M1 --phase I1 --phase-map docs/plans/2026-11-29-m1-phases.md`
   prints `untested: 0`; the same for `--phase P1`; `--milestone M0` prints `untested: 0`.
   The timing scan's `PENDING` list is empty.
2. The phase-plan map check passes for this plan (every row names a collectable test
   carrying its ID).
3. `uv run pytest` and `uv run pytest --serial` pass on Python 3.13 and 3.12; `uv run ruff
   check` and `uv run ruff format --check` pass; the spec check and `doc_check.py decisions`
   report no problem.
4. The budget tool passes on the CI Linux 3.13 job (RDM-224 (2) and (4)); the coordinator's
   local full run on 3.13 (parallel plus serial) is recorded, target 4 minutes `[CAL]`.
5. The licence scan, register check and lock checks pass with pytest-xdist in the lock.
6. The full matrix passes three times in a row on the public repository (Task 16); P1's
   check 7 is recorded as closed.
7. Every review unit is reviewed, every finding fixed, deferred with a place, or brought to
   the owner; the kickoff records each outcome.
8. Every WEAK and VANITY item of the three test audits is fixed, removed, or listed in the
   kickoff with the reason it stays.
9. The repository settings of Task 5 read back as set; the public-readiness audit's items
   each have a disposition.

## Open points

None.
