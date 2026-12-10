# Kickoff: milestone M1 (Tier 1 end to end), built in phases

Use this prompt to start a new session cold. M1 is the first usable release: a person or
agent adds documents and gets attributed, verified evidence back, with the safety,
approval and recovery machinery in place (spec 16 section 4). It holds 1,018 requirement
IDs, given to seven phases and the interim phase I1 (test and CI foundation, between P1 and
P2; D-112) by the phase map `docs/plans/2026-11-29-m1-phases.md`. M0 is complete.

**Session setting.** The next session implements I1: Opus at **medium** effort (CLAUDE.md).
Closes, planning and spec work run at high effort.

## Authority (from the owner)

Granted without asking again:

- Every task, wave, review and fix of an approved phase plan, sub-agents and local commits
  included. Pushes happen at check-ins (CLAUDE.md rule 9; D-111, D-112).
- Writing the plans of P2 to P7, and approving each once the `plan-reviewer` finds no
  must-fix issue and it stays inside the approved specs and decisions; tell the owner.
- Low-risk deviations in the spirit of M1 (reorder, split or merge tasks; redesign a test
  that still verifies its requirement; helper code; a defect fixed on the way; a task moved
  when a dependency demands it), each recorded in the task report.
- Spec clarifications of behaviour chosen while building, without changing a decision:
  `spec-writer`, `spec-reviewer`, a CH row, and tell the owner.
- Placing deferred work in a later milestone with its own requirement ID.

Come to the owner only for:

1. **Ask first** (rule 8), stating time and disk: model or dataset downloads, the floor
   embedder included; benchmarks (STO-340, RDM-114); installs outside the uv environment,
   the plugin into a host included; the steps of I1's Tasks 4 and 5 marked **owner** (the
   history rewrite, the repositories, the push, the settings; D-111) and the release build
   (SEC-306); manual runs on the owner's or a rented machine (RDM-110, spec 02 open point 10).
2. **Decisions:** a conflict with a decision-log entry (`change-decision`), a licence outside
   SEC-301's allow-list, a blocker, a finding that risks data loss or safety (rule 11).
3. **A material departure** from an approved plan: a requirement dropped or postponed, a
   public interface other phases rely on, a change of scope.
4. **Truly blocked:** what you tried, the options, your recommendation.

## Start here

1. Read `CLAUDE.md`, `docs/README.md`, `docs/specs/README.md`, `docs/changes.md`, the whole
   decision log (D-001 to D-113 and the working agreements; the next entry is D-114), every
   `docs/plans/m*-lessons.md`, and `.claude/rules/`.
2. Read the phase map (section 1 rules for every phase; sections 5 and 5.1 list clauses a
   phase must test) and the I1 plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md`
   with the audit it works from, `docs/prompts/test-and-ci-audit-2026-12.md`. The P1 plan
   is finished and frozen.
3. Read `start-milestone` section 5 (implementation, review units, check-ins).
4. Run `git status`, `git log --oneline -15`, `uv run pytest -q` (about ten minutes, serial,
   until I1 makes the suite parallel) and `uv run python tools/doc_check.py open-items`.
   Tell the owner in a few lines what this session will do, then do it.

## How sessions follow each other

Planning, implementation and each close are separate sessions (CLAUDE.md rule 2). An
implementation session builds a phase wave by wave with a `code-reviewer` pass per review
unit and hands its end to `close-phase`; a close commits, rewrites this prompt for the next
step and stops. After P7, `close-phase` runs M1's exit checks (RDM-100, RDM-101, RDM-110 to
RDM-114) and records M1 in spec 16.

## Rules that bite hardest

- Decisions are binding (rule 1). Spec, then plan, then code, each in its own session.
- Test first (rule 3): the report quotes the red run; a test of existing code fails on the
  old code in a scratch worktree, never with `git stash`.
- A new dependency: licence checked (rule 5), register entry with its release history read
  first (`register_check.py`). A lock change moves cutoff and refresh date together.
- Tests never download a model or call a paid API: fakes behind the protocols.
- Shared tree: never `git stash`, `checkout -- <path>`, `reset` or `clean`; tasks of one
  wave touch disjoint files.
- Living documents are edited in place with a CH row. No personal names, emails or local
  paths in committed files (rule 10). Spec 16 holds no dates (RDM-004).

## Sub-agents: model and effort

At most four in flight; each writes its output to a file and returns a short summary.
Choose type, model and effort by the work, quality first, and set model and effort on
every dispatch. A concurrency, crash-safety, data-loss or security finding that is not
clear-cut at this session's effort goes to a high-effort agent before you decide.

| Work | Agent | Starting point |
|---|---|---|
| A task of a plan; a review fix | `implementer` | The plan's model table: Opus high for storage, concurrency, crash safety, security and public interfaces (extra-high for lease, fence and recovery); Sonnet for contained work |
| Unit review | `code-reviewer` | The plan's review-units table |
| Phase plan detail; plan review | `general-purpose`; `plan-reviewer` | Opus, high |
| Spec change or clarification | `spec-writer`, then `spec-reviewer` | Opus, high |
| Licence and release-history check | `researcher` | Sonnet, high (web only) |

## Session limits and stalls

After a usage limit, the next session reads this prompt and `git status` and re-dispatches a
stopped task from its report and the files on disk (within one session, SendMessage). Tell
the owner at once of an agent waiting on a permission prompt. Never claim an agent's result
before its notification arrives. Update the state below after every sub-agent, and commit.

## State

| Phase | Status |
|---|---|
| P1 Storage and records | Closed, complete locally (CH-016): 91 requirements, reviews R1 to R12 closed, checks 1 to 6 pass on macOS with Python 3.13 and 3.12; lessons in `docs/plans/m1-lessons.md` (CH-014); open questions swept (`docs/plans/reviews/m1-p1-open-questions.md`, CH-015); check 7 (CI) closed by I1 Task 16: the full matrix passed three times in a row on `f9e7f5f` (CH-038) |
| I1 Test and CI foundation | Tasks done, completion checks pass (C4); to close with `close-phase`. Plan `docs/plans/2026-12-06-m1-i1-test-ci-foundation.md` (16 tasks, check-ins C1 to C4; D-111 to D-113). Wave 1 done: Task 1 (CH-017), Task 2 (RDM-226, RDM-227, CH-018), Task 3 (xdist 3.8.0, execnet 2.1.2); U1 closed after two fix rounds (CH-019, CH-020). Wave 2 done: Task 4 (history rewritten, hashes remapped CH-021, evidence `docs/plans/reports/m1-i1-publication.md`, rewrite check `docs/plans/reviews/m1-i1-rewrite-check.md`; repository public) and Task 5 (all seven settings read back as set; templates, `CODEOWNERS` and Dependabot version updates declined until contributions open). C1 reached. Wave 3 done: Task 6 (pytest-xdist 3.8.0 and execnet 2.1.2 in the dev group; baseline `docs/plans/reports/i1-parallel-baseline.md`: serial 635 s, `-n 12` 91 s, no parallel-only failures). Wave 4: Task 7 done (suites, `-n auto` default capped at 8, `--serial`, skip and process guards, `tools/test_budget.py`; CH-025; report `docs/plans/reports/m1-i1-task-07.md`; 51 tests over budget, input to Tasks 8 to 12); U2 reviewed (`docs/plans/reviews/m1-i1-u2-suites-parallel.md`: 1 must-fix, 7 should-fix, 3 nits, fixed in FB-U2, CH-026; the re-review's four small findings fixed, CH-027; U2 closed). C2 reached; its CI run is green on all six jobs, with the serial pass on each, and the runners have 4 logical cores on Linux and Windows and 3 on macOS, so `-n auto` gives 4 and 3 workers (U2-F6 closed, CH-028). Wave 5: Task 11 done (template databases behind `make_registry`, `make_env`, `open_db`; storage-data audit items; report `docs/plans/reports/m1-i1-task-11.md`; storage-core 29.9 s to 21.3 s); U4a closed (`docs/plans/reviews/m1-i1-u4a-template-db.md`: 0 must-fix, 1 should-fix fixed, 3 nits fixed, 5 accepted); Task 8 done (`tests/support/timing.py`, `lease_kit.py`, timing scan with a `PENDING` set of 12 files for Tasks 9 to 13; lease files reworked, 41 planted faults; report `docs/plans/reports/m1-i1-task-08.md`); U3a reviewed (`docs/plans/reviews/m1-i1-u3a-timings-lease.md`: 1 must-fix, 5 should-fix, 3 nits; FB-U3a done, `f6c7177`, report `docs/plans/reports/m1-i1-fb-u3a.md`; re-review: all fixed, 1 minor accepted; U3a closed). Wave 6 done: Task 9 done (`68cfb17`, report `docs/plans/reports/m1-i1-task-09.md`; worker files 53.7 s to 23 s); `PENDING` emptied by the coordinator; full suite 1,994 passed in 71.6 s, budget report in the baseline file; U3b reviewed (`docs/plans/reviews/m1-i1-u3b-process-tests.md`: 0 must-fix, 2 should-fix, 3 nits; FB-U3b done, `06be523`, report `docs/plans/reports/m1-i1-fb-u3b.md`, with a new STO-155 test; re-review: all fixed, one minor fixed directly; U3b closed). Wave 7: Task 15 done (`8095323`, report `docs/plans/reports/m1-i1-task-15.md`, CH-030 to CH-033; the paused-CI working agreement edited in place; the CI memory note narrowed to the local remotes); Task 14 done (`dc42e4f`, report `docs/plans/reports/m1-i1-task-14.md`; `docs.yml` new, `ci.yml` gains `paths-ignore`, concurrency, 30 min limits, uv cache and the Linux 3.13 budget step; I1 untested 0; open until a hosted run: path filters, cancel, cache, the 300 s budget). U5 reviewed (`docs/plans/reviews/m1-i1-u5-ci-process.md`: 0 must-fix, 4 should-fix, 4 nits; F1 to F4 and F6 in fix batch FB-U5, F5 and F8 accepted, F7 covered by F3; FB-U5 done, `14c4ae5`, report `docs/plans/reports/m1-i1-fb-u5.md`, RDM-225 (2) names the `docs`, `config` and `pipeline` suites, CH-034 and CH-035; re-review: 3 nits, fixed `994e869`; check-in side of F7 in `start-milestone`, CH-036; spec review of RDM-225 (2) `docs/specs/reviews/16-roadmap-rdm-225-suites.md`: 1 must-fix, 3 should-fix, fixed `8d2abb5`, CH-037, spec 16 stays approved; U5 closed). Wave 8: Task 16 in progress: locally the full suite passes on 3.13 and 3.12 (2,096, about 79 s and 77 s) and `--serial` on both (7); trace checks I1, P1 and M0 untested 0; `PENDING` empty; pushed `8d2abb5`, Docs run 48460717555 green; CI run 48460717496: every test passed on all six jobs, but the new budget step (RDM-224) failed on Linux 3.13 with 3 unmarked tests over 2.0 s; they and a fourth pytest-child test are marked `slow` (`7716c82`; the local full run plus serial pass the budget, 80.1 s); the three-in-a-row count starts at `7716c82`. On `7716c82`: run 48472791919 green on all seven jobs; hand runs 48473558283 and 48474251627 failed: the budget step on Linux 3.13 (two more unmarked child-process tests at 2.04 s and 2.14 s; every unmarked test at 1.5 s or more on CI now marked `slow`, `6c4226a`), and in run 48474251627 Windows 3.12 (474 s, loaded) `test_released_row_takeover_also_retries_the_lock__STO_342__STO_343`: child B ended with `STO_DB_BUSY` at takeover step 5 beside the stalled owner; cause: the test kit suspended the stalled owner inside a heartbeat write, so it held the registry write lock for B's whole busy budget (STO-055 makes the `STO_DB_BUSY` correct); reproduced locally with injected delays (133.6 s, the CI trace); fixed test-side, `0a84fc9` (`suspend_outside_writes` in `tests/support/procs.py`, used by the lease kit and `VecChild`; report `docs/plans/reports/m1-i1-task-16-win-busy.md`); new test marked `slow`. Open for I1's open-question sweep: a process stopped inside its heartbeat write blocks every registry write until it resumes or dies; spec 02 does not name it. Push run 48479552714 on `cc714e7`: the takeover test passed on both Windows jobs, but the new kit test's psutil `stopped` check read `[True, False]` on Windows (psutil infers the status from thread wait reasons); that check now runs on POSIX only, the behaviour checks on every system (`901db0a`). On `901db0a`: runs 48480602771 (push) and 48481297394 green; run 48482078613 failed on Windows 3.12 in `test_cap_is_read_when_the_loop_starts__STO_347` (run 1 alone reached the 1 s cap under load); reproduced with an injected delay, fixed test-side, the cap-reread mutant still fails (`e44fdcc`). Push run 48483289713 on `e44fdcc` failed on Windows 3.13: `test_disk_full_pause_backs_off_and_honours_a_yield__STO_288__STO_191`, a wall-clock upper bound across slow worker passes (gap 3.42 s against 2.75 polls); reproduced with injected slow passes; this test and the STO-343, STO-194, STO-055 and STO-163 upper bounds are now pass-based, each red under its injection before and green after, mutants failing; the other bounds kept with reasons; STO-347's first-requeue test accepts the cap reached after run 1 (reproduced); every pytest-child test in `tests/tools/test_test_suites.py` marked `slow` (`2c7ee2b`, report `docs/plans/reports/m1-i1-task-16-pass-bounds.md`). Watch: `test_multiprocess.py:68` (`max_ms <= 100`), not failed yet. Full matrix green three times in a row on `f9e7f5f` (48488295842, 48489174963, 48490085197); P1 check 7 closed (`ee53119`, CH-038). Completion checks 1 to 6 pass. Check 8: 51 WEAK and VANITY items, 36 fixed, 14 removed, 1 stays: `tests/docs/test_policy.py::test_ip_notice_present__MST_140`, a requirement on the text of two documents (reason in its docstring). Check 9: the seven settings read back live; every public-readiness item has a disposition; `.claude/settings.json` reviewed by the coordinator (permission rules only, nothing private; owner told). Report `docs/plans/reports/m1-i1-completion-reconciliation.md`. Check 7: every review closed; FB-U1b-R1 to R4 fixed (`56b48b2`, report `docs/plans/reports/m1-i1-fb-u1b-r.md`), third-round re-review: 2 minor, F1 accepted (safe-direction false positives), F2 fixed (`623aa9a`); U1 closed. Final local run on `623aa9a`: 2,136 passed on 3.13 (75 s) and 3.12 (71 s), serial pass 7 on both, budget 0 over, trace checks I1, P1 and M0 untested 0, spec and decisions checks clean. CI run 48494276395 on `9ce4045`: every test passed, the budget step failed (the whole-tree publishable scan at 2.35 s after the new patterns); each path pattern now skips text without its needle (0.51 s locally, wrong-needle mutants fail). CI run 48495575713 on `80cba3c`: the budget step passed; Windows 3.13 failed `test_a_busy_run_is_not_idle_time__STO_055__STO_191[busy]` (with slow passes the hold ended before the idle exit, which R7-F2 allows); reproduced with slow passes injected, fixed test-side, the idle-time mutant still fails. CI run 48496941947 on `1ba5cf2` green on all seven jobs (budget 0 over, 116.0 s). C4 reached. The check-in's hand-started run 48497913529 on `81dbefe` (documents only) failed on macOS 3.13: `test_readers_not_blocked_by_holder__STO_230` read 291.55 ms against its own 100 ms bound (STO-230 states no time); in progress: the test holds a write transaction open and requires every read to finish while the lock is held, no wall-clock bound (report `docs/plans/reports/m1-i1-task-16-sto-230.md`). C4 stands when CI on that fix is green. The count restarts at the next push. C3 reached: CI run 48351822156 green on all six jobs (1,996 tests; Windows 1,990 and 6 skipped; serial pass 8 on each), after three test-side fixes for loaded Windows runners (STO-342 stamp, the notice warning count, STO-191 counted in passes), each reproduced first. The Windows and Linux open items (the kit's disk I/O retry, DAT-077, Task 13's Windows branches, the console test, `_run_inline`, the read-only `-shm` test) ran green there. Task 13 done (`269d9fb`, report `docs/plans/reports/m1-i1-task-13.md`; M0 map rows CFG-041 and CFG-904 renamed, CH-029; follow-up `c23ed37` ran the unrun planted faults, about 75, and strengthened four tests; the DAT-077 flake came from an MST-061 test leaking the process-wide `uuid7` clock state, now restored, and the order assertion is back; U4b reviewed (`docs/plans/reviews/m1-i1-u4b-non-storage.md`: 2 must-fix, 3 should-fix, 4 nits; FB-U4b done, `4e893ca`, report `docs/plans/reports/m1-i1-fb-u4b.md`; re-review: no new findings; U4b closed; open until Windows CI: the console test and `_run_inline`); open until CI: DAT-077 on Windows and Linux, and the Windows branches Task 13 added); Task 12 done (`2a46067`, report `docs/plans/reports/m1-i1-task-12.md`; helpers moved to `tests/support/rebuild_kit.py`; open for the coordinator after wave 6: `LeaseEnv` onto `make_corpus`, `SLOT_POLL_S` in `timing.py`, six lease-start tests over 2 s under load); Task 10 done (`6ed86f3`, report `docs/plans/reports/m1-i1-task-10.md`; new STO-001 rebuild test; for U3b: the P1 plan's STO-198 step text names a test whose heartbeat clause moved to `test_purge_renews_a_stale_heartbeat_before_moving__STO_198__STO_143`, and the kill test does not check WAL recovery). Open: FB-U3a's disk I/O retry in the lease kit is unrun on Windows until the next CI run. Full suite 2,033 passed in 102 s |
| P2 to P7 | Not started; no plan written |

Each P1 task's report is in `docs/plans/reports/m1-p1-*.md`; each review's findings and
outcomes are in its file under `docs/plans/reviews/m1-p1-*.md`; the history of this prompt
is in `docs/changes.md`.

## What is open

The repository is public; `main` tracks the remote `public`. CI runs on every code push; push at check-ins only (D-112). Never push `private-main` or to the remote `archive`, which hold the private history. The repository's own git identity is the account name and its noreply address; a privacy scan reads the owner's identity with `git config --global`.

First CI run on the public repository (workflow_dispatch, commit `5ba8b15`): supply chain and trace passed (0.3 min); Linux 3.12 and 3.13 passed (10 and 10.5 min); macOS 3.12 and 3.13 passed (12.5 and 13 min); Windows 3.12 and 3.13 failed (16 min each) on three Windows-only test faults, fixed in CH-022. The C1 push's run (commit `8d560f1`) passed on every job: Linux 10.5 and 11.5 min, macOS 12.5 min, Windows 17 and 18 min (CH-023).

| Item | ID | Placed in | Exit test |
|---|---|---|---|

Placed deferrals from P1. Each is a clause of an existing requirement; phase map section 5.1
names it and `docs/plans/reviews/m1-p1-open-questions.md` (Q-3 to Q-22) states its exit
test. The plan of the named phase takes it in.

| Finding | Requirement | Phase |
|---|---|---|
| R9-F9: the expiry pass visits unchanged sources too | DAT-077 | P2 |
| DAT-104: ingestion computes `line_count` with `line_count_of` | DAT-104 | P2 |
| A re-embed list lost between commit and enqueue; a header change while `index.dense` is off | Spec 04 open point 13 | P2 planning |
| R7-N3: only `_WriteWatch` calls `set_authorizer` (source scan); re-install cost at most 10% | STO-348 | P2; cost in P7 |
| R3-F5: a derived change of `index.lexical` discards a keyword rebuild | STO-283 | P3 |
| FB2-F3: a per-key order for each restrictive key | CFG-116, CFG-118 | P3 |
| FB-12: history-off jobs per switch; `ctx.now` and `history_searchable` read together | DAT-074 | P3 |
| Snapshot-taking writers | STO-014 | P3 |
| FB3-F2: the embed job raises the `embeddings` epoch on rejected-only batches | STO-104 | P4 |
| FB7-R4-2: a coded error and hint on a damaged keyword index | MST-100 | P4 |
| Task 23: the result cache drops on `on_relocated` too | STO-153 | P4 |
| RF14-N1: a retried relocation's `previous_path` repair under a new lease | STO-155 | P5 |
| R12-F3b: a `cancel` at a requeue keeps the worker's run report | MST-093 | P5 |
| R10-F1: the server follows a relocation | STO-155 | P6 |
| Task 6: tool writers pass their snapshot to the cross-key check | CFG-103 | P6 |
| `check_corpus_write` class and scope checks (step 4) | CFG-251 | P6 |
| FB6-N1: a server-side holder frees `worker.lock` on a found loss | STO-195 | P6 |
| TIR-125: the follow-on steps of a delegated `prefix` job | Spec 04 open point 14 | M4 planning |
| R9-F5: dependents of a replaced or rewritten artifact | Spec 04 open point 12 | M5 planning, M6 at the latest |

Closed at P1's close: FB7-R3-2 (by the FB-13b fix), R10-N5 (STO-282 names `tmp/purge-*`),
PR-25 (RDM-102 reworded), spec 16's settled open points and spec 15 section 21's
cross-references (all CH-015). No question waits for the owner.

## Check-ins

A check-in is a safe point to compact (`/compact`) or start a new session from this
prompt: no sub-agent in flight, every review audited, all committed (and pushed, from C1 on),
"Resume here" current; the coordinator tells the owner (CH-011). I1's check-ins: C1 after
wave 2 (repository public, first CI run recorded); C2 after wave 4 and U2 (parallel suite);
C3 after wave 6, U3b and U4b; C4 after wave 8 (completion checks; points to I1's close).

**Resume here:** closing I1 (`close-phase`): steps 1 (local checks pass on 3.13 and 3.12, serial, ruff, trace I1, P1, M0 untested 0, supply-chain checks) and 2 (lessons, CH-039) done; next step 3, the open-question sweep (inventory draft `docs/plans/reviews/m1-i1-open-questions.md`); CI on the closing commit is read after the closing push. Open for its open-question sweep: a process stopped inside its heartbeat write blocks every registry write until it resumes or dies (spec 02 does not name it; `docs/plans/reports/m1-i1-task-16-win-busy.md`); the lessons take the CI-only failures of Task 16 (`docs/plans/reports/i1-parallel-baseline.md`, "At Task 16").

## The next step

1. Close I1 with `close-phase` in a new session (Opus, high): every task of the I1 plan is
   done and its completion checks pass (C4).
2. Then plan P2 in its own session (Opus, high; `start-milestone` section 3; the phase map's
   section 3). It takes the P2 rows above.
