# Kickoff: implement milestone M0 (Foundation)

> **Closed.** M0 is complete (2026-11-29, commit 21814c3) and reconciled. Lessons and the carry-forward list: `docs/plans/m0-lessons.md`. The next kickoff is `docs/prompts/kickoff-m1-tier1-end-to-end.md`.

Use this prompt to start a new session. The specification is approved (17 files),
and the M0 plan was approved by the owner on 2026-11-20 together with decisions
D-101 and D-102. This session, and the ones after it, implement the plan task by
task, test first, until every M0 requirement has a passing test (CLAUDE.md rules 2
and 3). The state table at the end says where work stands. Update it after every
task.

## Start here

1. Read `CLAUDE.md`, `docs/README.md` and the whole of
   `docs/decisions/decision-log.md` (D-001 to D-102; the next entry is D-103).
2. Read the plan, `docs/plans/2026-11-20-m0-foundation.md`, in full: its global
   constraints, choices, dependency table, file structure and execution order
   bind every task.
3. Run `git status`, `git log --oneline -10`, `uv --version`, and, once Task 1 is
   done, `uv run pytest -q` and `uv run python tools/trace_check.py --milestone M0
   --report-only`.
4. Find the first task in the state table that is not `done`, and tell the owner
   in a few lines what it delivers and what it needs approved, if anything.

## What M0 delivers

**A user can** (a developer): `uv sync`, run `uv run pytest`, start the worker loop
from a test or a Python entry point (the `retrellys worker` command is M1), and
drive test-only tools through the command line and the MCP layer. Nothing searches
yet.

The plan's 28 tasks build: the project and its repository checks (spec map, trace,
licences, advisories, lock, CI); errors, notices and identifiers; the OS lock and
platform probes; configuration (key registry, user layer, process settings); storage
(paths, SQLite connections and migrations, base schemas, registry and corpus store,
epoch, originals, jobs, the worker lease, `cpu-heavy` slots, the worker loop,
maintenance and copy, the Protocols); the MCP tool layer and its conformance
harness on test-only tools; the CLI skeleton with terminal approval; the plugin
launcher and `runtime/` lock. M0 holds 219 requirement IDs, each mapped to a task
and a named test in the plan's "Requirement map". The exit tests are RDM-100 to
RDM-105.

## Specs to read per task

Each task names its requirement IDs. Look each one up in `docs/specs/` before
writing its test. The owner sections are:

| Area | Spec sections |
|---|---|
| Shared definitions, identifiers (D-101 encoding), jobs, errors, catalog | 00: 3, 5, 9, 11, 12, 13 |
| Conventions | 01: DAT-001 to DAT-004; sections 2 to 4 and 8.1 for the base table fields |
| Storage | 02: 1 to 5, 10 to 18, 20, 21 |
| Tool layer | 10: 3, 4, 7, 10, 18, 19 |
| CLI and launcher | 11: 3, 4, 11, 12, 13 |
| Configuration | 12: 2 to 6, 11 to 13 |
| Supply chain | 15: 19 (SEC-300 to SEC-305), 22 |
| Placement and exit criteria | 16: 3, 11 |

## Decisions of the planning session

| Decision | Effect on M0 |
|---|---|
| D-101 | Derived identifiers: SHA-256 over the UTF-8 compact JSON array `[kind, fields...]` (master section 5; plan Task 6). The golden values in Task 6's test fix it for good |
| D-102 (a) | The registry table `pending_approvals` is created in M0; a gated CLI command without a terminal inserts a real row (PLG-905 part A). STO-032's rules and `retrellys approve` stay M1 |
| D-102 (b) | STO-235: the server, worker loop and CLI raise their open-file soft limit at start (plan Task 20) |
| D-072 in API-111 and CFG-057 | The toolsets `query`, `admin` and `work` are accepted; `work` lists no tool until M4 |

## How to work

- **Dispatch.** Use the `implementer` agent for one task at a time, giving it the
  plan file and the task number. At most four agents in flight (owner, 2026-11-20),
  for tasks whose dependencies are done and whose files do not overlap; the plan's
  "Execution order" gives the dependency waves. Task 7 runs before every other
  storage task.
  A small task may be implemented directly.
- **Test first.** Every test name carries its requirement IDs (`__STO_166`); the
  trace check reads them. A test the plan marks `xfail(strict=True)` waiting for a
  later task is unmarked by that task.
- **After each task:** `uv run pytest`, `uv run ruff check`, `uv run ruff format
  --check`, then commit locally with the message `M0 task N: <name>`. Update the
  state table below in the same commit.
- **Stop and report** when a task contradicts a spec or the decision log, needs a
  dependency the plan does not name, or a dependency fails the licence scan. A
  conflict with the log goes to the owner through the `change-decision` skill.
- **Sub-agent output.** Every agent writes its output to a file in the repository
  and returns a short summary.
- **Review (owner, 2026-11-21).** M0's tasks were built before the review cycle of
  CLAUDE.md rule 11 existed, so M0 gets one adversarial review at the end, in four
  parts (R1 storage concurrency, R2 API/approval/config, R3 test quality, R4
  supply chain and launcher), written to `docs/plans/reviews/m0-r*.md`. The
  coordinator audits each finding and records the outcome in the review file and
  in the state table below. From M1 on, each review unit is reviewed before the
  next connected unit starts (the `start-milestone` skill, section 5).

## Ask the owner first (CLAUDE.md rule 8)

**Standing approval, 2026-11-20.** The owner approved every step this kickoff and
the plan already lay out, so the items in the table below no longer need a
separate question; run them and report what ran (time, disk, network). Deviations
from the plan are approved too when they are logical, not inherently risky and in
the spirit of M0; record each one in the state table. Still stop for: a conflict
with the decision log or a spec, a dependency the plan does not name or one that
fails the licence scan, anything destructive, and steps that need the owner's own
hands (`gh auth login`).

| When | Item | Size or effect |
|---|---|---|
| Task 1 | `uv python install 3.12`; `uv lock` (PyPI metadata); `uv sync` | About 100 MB; about 80 MB in `.venv` plus uv's cache (report the measured figure) |
| Task 3 | Running `advisory_audit.py` live | Sends locked package names and versions to `api.osv.dev` |
| Task 4 | `gh auth login`, creating the private remote, every push (D-044) | None |
| Task 26 | The end-to-end launcher test outside CI | Builds a second environment in a temporary directory, about the size of `.venv` |
| Task 28 | Real-Mac sync-folder checks; APFS `checkpoint_fullfsync` measurement; 30,000-row STO-233 run | Each about a minute or less, under 100 MB, removed after |

No model, dataset or benchmark beyond these is needed in M0.

## Rules that bite hardest

- Decisions are binding (rule 1). The plan follows them; if code needs otherwise,
  stop.
- No dependency the plan does not name; the licence scan of Task 3 is the gate.
  MPL-2.0 passes only for `certifi` and `tqdm` (D-045).
- Every process test uses the `data_home` fixture, whose path has a space and a
  non-ASCII character (macOS audit T5).
- No personal names, email addresses or local user paths in committed files.
- Commit locally; never push, force, reset or delete branches without asking.

## Reporting progress

At the end of each session, tell the owner: tasks finished, requirement IDs now
covered by passing tests (the trace check's count), anything blocked and why, and
the next task. When Task 28 is done, report every M0 ID with its test, and mark M0
complete in `docs/specs/16-roadmap.md` (start-milestone step 5.4).

## The spec checks

After any change to a spec, save the script of spec 16 section 11.1 to a scratch
file and run it from the repository root with
`uv run --no-project --python 3.13 <file>` (from Task 2 on, `uv run python
tools/spec_check.py` prints the same). Last result, 2026-11-20: 1,871 IDs, no
duplicates, `undefined: 0`; 392 ranges, `problems: 0`; M0 219, M1 1,002.

## State

| Step | Status |
|---|---|
| Plan approved | done, 2026-11-20 (D-101, D-102) |
| Task 1 Project skeleton | done, 2026-11-20. 43 locked packages; `.venv` 58 MB, uv cache 70 MB; Python 3.12.16 added (3.13.18 was present). `no-build = true` in `[tool.uv]` works (uv still builds the project itself), so CI needs no fallback pair. Deviations: ruff excludes `docs/` (raw research scripts); run 3.12 locally with `uv run --isolated --python 3.12 pytest`, because plain `--python 3.12` rebuilds `.venv` |
| Task 2 Spec map check and trace check | done, 2026-11-20. `spec_check.py` prints `M0: 219`, `problems: 0`, and a test holds its output identical to the spec 16 section 11.1 script; trace check `untested: 205` with Tasks 1 and 2 in. `conftest.py` registers a `req` marker. Refresh the RDM-201 snapshot (after owner agreement) with `uv run python tests/docs/test_roadmap_rules.py --update-snapshot`. Report: `docs/plans/reports/m0-task-02.md` |
| Task 3 Supply-chain checks | done, 2026-11-20. Licence scan 39 distributions, 0 failures; register 0 problems; lock checks 0 problems (macOS minimum 11.0); live advisory audit 42 packages, 0 advisories. Follow-ups: (1) every `register.toml` entry has `release_history_checked = false`; the review is owed before the M1 plan is approved (SEC-302); (2) closed by Task 4: the Windows CI scan passes them. Report: `docs/plans/reports/m0-task-03.md` |
| Task 4 CI workflow (remote and push asked for) | done, 2026-11-20. Private remote `origin` created with `gh` (already logged in); first run green on all six test jobs and the supply-chain job. Runners: Linux and Windows 2 CPUs, 8 GB; macOS 5 CPUs, 15 GB (function only, D-049). Windows installs and licence-scans `pywin32`, `pywinpty`, `colorama` (closes Task 3 follow-up 2). Deviations: `setup-uv` pinned to v10.3.3 (v10.4.0 younger than 7 days); a per-system licence scan in each test job |
| Task 5 Errors and notices | done, 2026-11-20. Each subpackage's `codes.py` exports `CODES`; `catalog()` merges them (duplicate or bad prefix is an `ImportError`). Deviation: `ErrorDef.also_notice` for `CFG_FILE_INVALID` (notice in CFG-112, error in CFG-113). Hints for API_, CFG_, COR_, OPS_ codes and `PLG_USAGE` written by the implementer (no owner table). For Task 22: add `API_DEPRECATED` (its API-036 test needs it), and `OPS_APPROVAL_PENDING` and `CFG_SETTING_HELD` where a task needs them. Report: `docs/plans/reports/m0-task-05.md` |
| Task 6 Identifiers, hashes and timestamps | done, 2026-11-20. D-101 encoding with fixed goldens (non-ASCII and heading-path cases); `src_` golden re-computed independently by the coordinator. `uuid7` monotonic and thread-safe. Report: `docs/plans/reports/m0-task-06.md` |
| Task 7 OS lock, durable writes, platform probes | done on macOS, 2026-11-20; CI green on Windows, macOS and Linux (run after commit 747b906). CI has a step that prints each probe's measurement per system for Task 28 step 5. CI counter-probe results (run after 7d75f9b; torn reads of all reads): Linux 1,013 of 71,733 and 1,750 of 83,924; Windows 800 of 102,561 and 453 of 122,170; macOS 1,153 of 165,688 and 820 of 132,763; no word regression or out-of-range value anywhere. Torn reads occur on all three systems. CI temp file-system names: `apfs` (macOS), `ntfs` (Windows), `ext4` (Linux), all already in `KNOWN_LOCAL_FS`. Counter probe: a 32-byte write of four 64-bit counters is **not** seen atomically by an mmap reader on macOS arm64 (about 0.5 % torn reads; each 8-byte counter always whole). Deviation: the probe records the torn count instead of failing on it. For Task 28 step 5 (owner agreement): note in spec 02 open point 6 and STO-111 that the M1 reader must not assume the four counters come from one write. `filelock` lower bound raised to 4.2 (`preserve_lock_file`). `tests/__init__.py` and `tests/support/__init__.py` added. Report: `docs/plans/reports/m0-task-07.md` |
| Task 8 Key syntax and key registry | done, 2026-11-20. Registry matches spec 12 section 5.1 and spec 02 section 20 (parsed by `tests/support/spec_tables.py`). For Task 9: `KeyRegistry.default_for(key, ctx)` gives value and source; `validate(..., view=)` sees the values a write would produce (CFG-103); `data.home`'s default is derived as None (the process resolver supplies the path). Extra test keys `test.date`, `test.narrow`; cross-key rule on `test.table.limits`. Report: `docs/plans/reports/m0-task-08.md` |
| Task 9 User layer, resolver and writes | done, 2026-11-20 (resumed after a session limit). CFG-919 split into three tests: the job part passes; `test_takes_effect_connection__CFG_919` (strict xfail, Task 12 removes it) and `test_takes_effect_restart_worker__CFG_919` (strict xfail; its body ends in an explicit failure, so Task 19 writes the real worker check). For Task 10: pass `wrong_layer_keys={"data.home"}` to `ConfigService`/`load_user_file` when the data home is a redirect. Deviation: `write_user` applies spec 12 section 8 class rules (L and T keys only from `cli`; F and V never; P unset by `cli` only). Open: CFG-116's "stricter of held and another layer's value" not generic in M0. Report: `docs/plans/reports/m0-task-09.md` |
| Task 10 Process settings and the data home | done, 2026-11-20. `ProcessSettings` satisfies `CacheSettings`; `wrong_layer_keys` is `{"data.home"}` unless the home is the default (CFG-053). Added fields: `default_provider` (passed through until M1), `config_path`. The CFG-050 scan allows a bare `os.environ` only as an argument to `resolve_process_settings` or `dict(...)`; a later task that passes the environment elsewhere (subprocess `env=`) extends `_WHOLE_ENV_CALLS` in the test on purpose. Open: a relative `data.home` is taken as written (no spec rule). Report: `docs/plans/reports/m0-task-10.md` |
| Task 11 Path checks, cache directory, private creation | done, 2026-11-20. Manual run on this Mac (pre-approved): `CloudStorage` empty; every folder under `Mobile Documents` refused `STO_PATH_SYNCED` with fs type `apfs`, so the path rule, not the fs type, catches iCloud (as D-052 expected). Deviations: refusal messages end "This check is a heuristic and can be wrong." (hints stay word for word as spec 02); `ensure_data_home` lives in `paths.py`, Task 14 calls it; `cache_dir` takes a structural `CacheSettings`. For Task 28 step 5: sync names match exactly, so `OneDrive - <org>` folders are not caught (propose a prefix rule); add CI fs-type names to `KNOWN_LOCAL_FS`. Report: `docs/plans/reports/m0-task-11.md` |
| Task 12 SQLite connections and migration runner | done, 2026-11-20. SQLite 3.53.1 (uv Python 3.13.18). CFG-919 connection xfail removed. For Task 13: each `0001` script creates `schema_migrations(version, name, script_sha256, applied_at, app_version)` and `<kind>_meta(key, value)`; the runner writes both in the script's transaction and reads `-- additive:` / `-- rebuilds:` headers. Deviations: `STO_SQLITE_UNSUITABLE` and `STO_MIGRATION_FAILED` messages name the version and script (hints unchanged); no backup of a fresh (version 0) database; script hashes ignore CRLF vs LF; a thread lock beside `OsLock` in the migrator. Coordinator change: `write_txn` refuses any `user_version` other than the expected one, as STO-056 says ("equals"); for Task 28 step 5: the code name `STO_SCHEMA_TOO_NEW` does not fit the lower case (propose a wording note). APFS `checkpoint_fullfsync` cost still to measure (Task 28). CI green on all systems after the Windows fixes (Task 10 XDG/TOML test, Task 12 post-kill open). CI on Windows (Python 3.12, once): the first open after killing a migrating process failed with `disk I/O error`; the test now retries that open for up to 5 s. For Task 28 step 5: whether the production open path needs the same short retry after a crash on Windows (spec 02 open point 10 (c)). Report: `docs/plans/reports/m0-task-12.md` |
| Task 13 Base schemas and query-log rules | done, 2026-11-20. Corpus `0001`: the spec 02 section 21 M0 set (no `chunk_fts`; it is M1); registry: `registry_meta`, `corpora`, `worker_leases`, `pending_approvals` (D-102), `schema_migrations`; query log: meta and migrations only, `auto_vacuum = INCREMENTAL`. Wheel ships the `.sql` scripts. Deviations: foreign keys only where spec 02 names them; `json_valid` checks on JSON columns; the query-log writer does its own `BEGIN IMMEDIATE`. Notes for later: M4 must allocate `artifact_seq` (STO-108); a comment containing `chunk_fts` makes the runner demand a `-- rebuilds:` header. Open: first query-log open after an upgrade can wait up to 60 s on `migrate.lock`. Report: `docs/plans/reports/m0-task-13.md` |
| Task 14 Registry, corpus store and index epoch | done, 2026-11-20. For Task 17: `corpus.py` defines `LeaseToken` (Protocol: `corpus_uid`, `holder_id`, `generation`), `LeaseLost` and `set_lease_verifier(fn)`; `write(content=True, lease=tok)` raises `LeaseLost` unless the installed verifier accepts the token. Task 17 installs the verifier and reuses `LeaseLost`. `delete_corpus` removes the directory of an external corpus too: that is STO-017 and COR-041 `mode = delete`; the safe `mode = unregister` arrives with `corpus_delete` in M1 (approval on every call, never pre-approvable, D-054). Deviations: STO-033 `lost_external` lists registered external corpora whose directory is gone (a wiped registry cannot know them); epoch check reads statement text plus `total_changes` (trigger-only writes not seen; none in M0); `create_corpus` refuses a leftover directory with `COR_ID_EXISTS`. Report: `docs/plans/reports/m0-task-14.md` |
| Task 15 Originals store | done, 2026-11-20. `purge` is a content write: it takes `lease=` and raises `LeaseLost` before deleting anything; Task 20's `OriginalsStore` Protocol carries that keyword. `record` runs in the caller's transaction (caller bumps the epoch; writes no `original_stored` event, DAT-073 is the caller's). For Task 28 step 5 (owner agreement): (1) `purge` raises the epoch with reason `originals`, which STO-151's table lacks (add a row); (2) STO-061 ("removed after the transaction that stops referencing") conflicts with STO-143 (files first); the code follows STO-143, a crash between leaves a row whose file is gone and a re-run finishes it; align STO-061. `bytes_freed` counted once per object in the report. Report: `docs/plans/reports/m0-task-15.md` |
| Task 16 Job queue | done, 2026-11-20. Reuses `LeaseLost` and satisfies corpus.py's `LeaseToken`; `checkpoint` runs `apply` in a lease-checked content write with the fenced progress, checkpoint row and epoch raise. `finish` keeps `lease_holder`/`lease_generation` (Task 17's `1 + max(jobs.lease_generation)`). Decisions: cancelling a paused job takes effect at once (D-058 over STO-164's wording; for Task 28 step 5, align STO-164); `purge_finished(older_than)` deletes succeeded and cancelled before it, failed before it minus `retention_days` (spec 13 to confirm); `JobFinal`, `JobNotFound` are plain exceptions the engine maps (spec 13 names `JOB_FINAL`, `JOB_NOT_FOUND`). Notes for Tasks 17 and 19 in the report: `docs/plans/reports/m0-task-16.md` |
| Task 17 Worker lease | done, 2026-11-20. Installs the corpus.py lease verifier; issues jobs.py's `LeaseToken`. Deviations accepted: the verifier also re-reads the registry row when its last look is older than 0.5 s (a resumed stale holder cannot write content for a beat after a takeover); heartbeat starts before the step 6 hooks; `on_release` hooks and `release(token, yielded=)` added. For Task 19: one `WorkerLease` per process; add `requeue_orphaned` to `on_acquire` and requeue plus `wal_checkpoint(TRUNCATE)` to `on_release`; at checkpoints test `yield_requested` then `release(yielded=True)` and do not re-acquire for `2 * election_poll_s` (not yet built); treat `LeaseLost` or `lost(token)` as stop; queue and store belong to the thread calling `try_acquire`. For Task 28 step 5: after a step-5 takeover from a stalled holder and a clean exit of the successor, nobody acquires until the stalled process dies or notices (follows spec 02 section 12; propose a note). Suite now about 56 s (lease waits). Report: `docs/plans/reports/m0-task-17.md` |
| Task 18 `cpu-heavy` slots | done, 2026-11-21. `CpuHeavySlots` over `locks/cpu-heavy-<n>.lock` (`try_take`, `release`, `available`); `SqliteJobQueue(..., slots=)` adds `STO_CPU_HEAVY_WAIT` in `get`. The two-worker test is `xfail(strict=True, reason="Task 19")`. For Task 19: one `CpuHeavySlots` per process passed as `slots=`; `try_take()` before claiming, `claim_next(token, skip_cpu_heavy=True)` when None, release at once if the claim is not `cpu-heavy`, and when the job leaves `running`; supply `tests/support/worker_entry.py` (`--data-home --corpus --idle-exit`) and the `count_units` kind. Report: `docs/plans/reports/m0-task-18.md` |
| Task 19 Worker loop and multi-process rules | done, 2026-11-21. `run_worker`/`main` wire the lease hooks (`requeue_orphaned`, `collect_tmp_hook`; on release the requeue and `wal_checkpoint(TRUNCATE)` with `busy_timeout = 0`), the yield quiet time, one `CpuHeavySlots` per process and `raise_open_file_limit()`. Added `JobStopped` (raised by `ctx.checkpoint` after a unit when the job must stop) and a `kinds=` keyword on `main`. The xfail marks of CFG-919 (worker case, now a real check) and STO-163 are removed; a test bug in the STO-163 poll fixed. Choices: the lease is kept while idle and released on exit or yield; a job whose kind has no handler fails without an error code (no catalogue entry; for M1). `worker.py` uses `store._connection()` (no public method; for Task 28 or M1). Risks: STO-230's 100 ms bound on a loaded 2-CPU runner; Windows `SIGBREAK` not handled. Report: `docs/plans/reports/m0-task-19.md` |
| Task 20 Maintenance, copy, Protocols, open-file limit | done, 2026-11-21. Seven Protocols with contract suites; `retrellysrag.storage` exports lazily (PEP 562, static imports); default classes sharing a Protocol's name are `DefaultWorkerLease`, `DefaultMaintenance`, `DefaultMigrator`. For Tasks 19, 23, 24: call `raise_open_file_limit()` once at start; Task 19 wires `lease.on_acquire.append(maintenance.collect_tmp_hook)`. Deviations accepted: the MST-041 test also allows storage's own result dataclasses and `ReadTxn`/`WriteTxn` (no third-party type is returned, which is MST-041's aim; the plan's test said model dataclasses only); `Migrator` Protocol leaves out the two open methods (they return `sqlite3.Connection`); `Finding.hint` added for STO-286; STO-281 item 1 checks every placement at `full` (spec wording ambiguous; for Task 28 step 5). Report: `docs/plans/reports/m0-task-20.md` |
| Task 21 Tool specs, schemas, validation | done, 2026-11-21. `HandlerContext` is a string annotation for Task 22. `validate_schema` and `check_owner_params` are exported so Task 22 can resolve corpora between them (API-017 order: unknown/invalid parameters, then access, then owner checks). For Task 22: supply `mcp/cursor.py` (`encode_cursor`, `decode_cursor`; `fixture_tools._page` imports them lazily), `HandlerContext`, the gate, `corpus_ref` resolution, and `result_schema` for fixture tools if API-181 needs it (empty now). `FIXTURE_COMMANDS` maps a command path to (tool, positional); Task 24 may reshape it. Report: `docs/plans/reports/m0-task-21.md` |
| Task 22 Engine facade, envelope, notices, cursors | done, 2026-11-21. `API_DEPRECATED` added (handlers emit it in M0; automatic on first use is M1). Fixture tools carry `result_schema`. For Tasks 23 and 24: `Engine(catalog, settings, approvals=None, registry_factory=None).call(tool, params, CallContext(session, "mcp"|"cli", confirmer))` returns an `Outcome`; `outcome_to_wire(outcome, session)` gives `(is_error, compact_json)`, which is also the CLI's `--json` text; Task 23 answers unknown tools (-32602) and disabled toolsets before the engine; without an available confirmer the engine records the pending approval and returns `OPS_APPROVAL_NEEDS_TERMINAL` with `detail.approval_id`. Registry and config service are created lazily. Left for M1: pre-approval, elicitation and the MCP pending result, access rules beyond existence. Report: `docs/plans/reports/m0-task-22.md` |
| Task 23 MCP server, toolsets, conformance harness | done, 2026-11-21. `mcp` 2.3.0 entry points: `mcp.server.lowlevel.Server` (`on_list_tools`, `on_call_tool`, `add_request_handler`), `mcp.server.stdio.stdio_server()`, `mcp.Client(server)` (in memory) or `Client(StdioServerParameters(...))`. `main(argv, *, catalog=PRODUCTION_CATALOG, env=None)` calls `raise_open_file_limit()` first; `tests/support/mcp_entry.py` runs the fixture catalog over stdio. Engine calls run on the event-loop thread. Tool descriptions are a stub (M1 adds descriptions, flags, instructions, resources). The unknown-method test uses the client's private `_dispatcher.send_raw_request` (no public way; revisit on an SDK upgrade). Report: `docs/plans/reports/m0-task-23.md` |
| Task 24 CLI skeleton, output, exit codes | done, 2026-11-21. `FIXTURE_COMMANDS` is now a tuple of `CommandSpec`. `entry()` calls `raise_open_file_limit()`. The launcher end-to-end test passed (pre-approved run; environment 30 MB, warm cache) and its xfail mark is removed. `--override-access` is accepted and ignored until M1 (COR-304). For Task 25: `confirmer` defaults to None; build `TerminalConfirmer` inside `main`. Report: `docs/plans/reports/m0-task-24.md` |
| Task 25 Approval at a terminal | done, 2026-11-21 on macOS; Windows pseudo-terminal path written, confirmed by CI only. `TerminalConfirmer` reads the answer from the terminal device (`/dev/tty`; `CONIN$`/`CONOUT$` on Windows) and falls back to the streams when it cannot open it. `terminal.approval_screen` wraps the engine's. `--yes`, `-y`, `--force-approve` exit 2; `--dry-run` asks and records nothing. Report: `docs/plans/reports/m0-task-25.md` |
| Task 26 Plugin launcher and `runtime/` lock | done, 2026-11-21 (ran in the four-agent wave). The plan's fallback was needed: uv locks the path source but refuses to build it under `--no-build`, so `plugin/runtime` finds our wheel through `find-links = ["wheels"]` (built by `uv build --wheel --out-dir plugin/runtime/wheels`, git-ignored; recorded by path, no hash; third-party packages keep hashes). `_data_home.py` agrees with `resolve_process_settings(role="cli")` on 13 cases. The end-to-end test is written and deselected; run it after Task 24 (CLI entry). M1 caveat: `uv lock --check` of the runtime needs the wheel built first. Report: `docs/plans/reports/m0-task-26.md` |
| Task 27 Policy, placement and harness checks | done, 2026-11-21. NOTICE carries the master section 12 IP summary. Name scans cover production and fixture tools, codes, keys, test-only job kinds (no production kind in M0) and Protocol names; each scan fails on a planted name. Nothing under `tests/api/conformance` or `tests/cli` skips on any system (CI Windows skips are elsewhere: directory fsync, open-file limit, executable bit, CFG-351). Trace check `untested: 0`. Report: `docs/plans/reports/m0-task-27.md` |
| Task 28 Completion checks (RDM-100 to RDM-105) | steps 1 to 4 done, 2026-11-21. Local: full suite on 3.12 and 3.13 (822 passed each), completion test, ruff, spec check (`M0: 219`, `problems: 0`), trace check `untested: 0`, licence, register and lock checks all exit 0. Pre-approved runs: real-Mac sync folders (106 under `Mobile Documents` refused, `CloudStorage` empty); live advisory audit (42 packages, 0 advisories); STO-233 at 30,000 rows per writer (3 writers, 90,000 rows, 3 readers, 77.6 s, zero errors); APFS `checkpoint_fullfsync` (WAL checkpoint p50 about 8.5 ms on versus 0.7 ms off; commit times unchanged; 16 MB in scratch, removed). CI without `--report-only` green on all six test jobs and the supply-chain job (run after c30288d). Step 5 (spec notes) waits for the owner; step 6 (mark M0 complete) after it. |
| Review R1 storage concurrency (Opus, extra-high effort) | done, 2026-11-21: 2 blocker, 3 major, 7 minor (`docs/plans/reviews/m0-r1-storage-concurrency.md`) |
| Review R2 API, approval, CLI, configuration (Opus, high) | done, 2026-11-21: 3 major, 6 minor; no approval bypass found (`m0-r2-api-approval-config.md`) |
| Review R3 test quality (Opus, high) | done, 2026-11-21: 72 IDs sampled, 8 major, 12 minor (`m0-r3-test-quality.md`) |
| Review R4 supply chain, launcher, CI (Sonnet, high) | done, 2026-11-21: 1 blocker, 7 major, 6 minor (`m0-r4-supply-chain-launcher.md`) |
| Audit of review findings | done, 2026-11-21 (`docs/plans/reviews/m0-audit.md`). Owner decisions: corpus-side lease fence; D-103; spec notes agreed. Spec 02 revision (spec-writer, Opus) running, then spec review and owner re-approval |
| Fix unit: API, CLI, configuration (implementer, Opus) | done, 92b24bd (12 of 13 reproduced; R2-F9 Windows-only, CI green). Re-review (Opus): 0 blocker, 1 major (FIXAPI-F1, latent: restrictive table and derived keys), 4 minor (`m0-fix-api-review.md`). FIXAPI-F1 to F3 fixes running (implementer, Opus); F4 (API-112 text vs D-072) and F5 (PLG-300 exit 130) go to the owner |
| Fix unit: tooling, launcher, CI, plan map (implementer, Sonnet) | done, 6ba329c; re-review (Sonnet): 0 blocker, 1 major, 4 minor (`m0-fix-tooling-review.md`); all six fixed in c6fd627. R4-F5 (first-party wheel without a hash), R4-F10, R4-F11 go to the owner |
| Spec 02 revision | e3e8421, spec review: 6 must-fix, 15 should-fix (`m0-spec02-review.md`); second revision 43c9ec3 with specs 12, 13, 16 carried along and STO-341 to STO-343 (M1 follow-ups); specs 02, 12, 13, 16 in review. Second-pass spec review running (Sonnet) |
| Owner decisions, 2026-11-21 | Specs 02, 12, 13, 16 re-approved with the spec writer's three additions (321777e); API-112 names `work`; PLG-300 lists exit 130; first-party runtime wheel stays the named exception until M1 (PLG-168); supply chain made strict: unscored advisories with a fix fail without a reviewed ignore entry, locked packages no CI leg installs fail without a reviewed list, a licence text that contradicts the classifiers is unknown (tooling implementer to start when a slot is free). Third-pass spec check running |
| Fix unit: storage S1 (lease fence, jobs, worker, corpus store; implementer, Opus extra-high) | done, 732c71f. Re-review: 2 major, 2 minor (`m0-fix-storage-s1-review.md`), fixed by an implementer, 92bdb8a. Second re-review: 1 major, 3 minor (`m0-fix-storage-s1-review-2.md`), fixed by the coordinator test first, 21814c3 (corruption in a handler halts the corpus; an unwritten disk pause is not requeued at release; no checkpoint after a halt; MST-020 scan covers multiprocessing pools and managers, `concurrent.futures.process`, `asyncio.subprocess`). CI green on all seven jobs |
| Fix unit: storage S2 (migrations, SQLite, STO-199, STO-287 hint; implementer, Opus high) | done, 74be76b. Supply-chain strict fixes cbafa55 (strict-F1 to F3). Plan-map rows for STO-197 to STO-199 added. Re-review (Opus): 0 blocker, 0 major, 3 minor (`m0-fix-storage-s2-review.md`); all three fixed by the coordinator, test first, ec3f6aa: quick check fails only on damage (F1); cross-key rules checked on the file a write or unset would produce, before the lock and under it (F2, F3). Note: S1 edits `0001_base.sql`; accepted because no database outside tests exists before the first release |
| Task 28 step 5: spec notes (ten items, owner agreement) | agreed by the owner, 2026-11-21; carried into spec 02 by the revision above |
| M0 complete | done, 2026-11-29 (21814c3). Full suite on 3.13 and 3.12: 1116 passed each; completion, ruff, spec check (M0: 222), trace check (`untested: 0`), supply-chain scripts pass; CI green. Roadmap and audit updated. Owed before the M1 plan: R4-F12, R3-F7 |

### Deferred findings

Findings deferred to the end of M0 or to a later milestone, with their outcome.

| Finding | Outcome |
|---|---|
| R4-F12, R3-F7: register release histories unreviewed; `cryptography`, `keyring`, `lxml` entries missing | Owed before the M1 plan is approved (SEC-302) |
| R3-F5, R3-F6: DAT-003 producer clause; STO-255 rebuild job and lexical unavailability | Placed in parts (spec 16); M1 tests them |
| Spec 02 open points 10 (c), 12, 14 | M1 requirements STO-341 to STO-343 (spec 16 range STO 341-349) |
| R4-F5: first-party runtime wheel without a hash | M1 requirement PLG-168 |
